"""Pre-registration locks and the private ledger (#40, #20 stories 4-6).

``rig lock prereg <exp>`` / ``rig lock freeze <exp>``, run inside the public
repo (or with ``--repo``), lock ``experiments/<exp>/PREREG.md`` or
``FREEZE.md``:

1. the file exists in the working copy and is tracked;
2. its **commit** is the last commit on the experiment branch
   (``refs/heads/<branch>``, the branch ``rig init`` names) that touched it,
   and the committed bytes equal the working copy's;
3. ``origin`` (its URL after ``insteadOf``) must not be a local path or a
   ``file:`` URL; ``git fetch origin <branch>`` (and ``main`` for PREREG);
   the commit must be an ancestor of ``origin/<branch>`` (**pushed**), and
   the file at ``origin/<branch>`` must equal it too (nothing later on the
   remote changed it);
4. PREREG only: ``experiment.parse_prereg`` reads ``## Parameters``, whose
   ``experiment`` and ``branch`` must name this experiment and ``baseline``
   must be ``main`` (``experiment.BASELINE_BRANCH``), and neither
   ``case_set_version`` nor the ``## Run line`` section may still be
   ``rule.PENDING_MARK``. Only those fields are checked: free text may say
   "PENDING". PREREG also pins ``baseline_commit``, the commit of
   ``refs/heads/main``, which must be an ancestor of ``origin/main``
   (pushed): the baseline arm's harness. FREEZE only: the PREREG lock must
   exist, and ``rig/freeze.py``'s ``check_lockable`` must accept the file
   (#45): its ``## Parameters`` parse (``experiment.parse_freeze``), the
   frozen n is not below PREREG's, every listed baseline run is a collected,
   valid baseline run (its own ones under the locked PREREG), no baseline
   run is unfinished or unclassified, and the freeze recomputed from the runs equals the file
   (so a hand-written FREEZE.md can't open the treatment early or leave
   ``run-arm`` stuck); the treatment pin is checked too. The check holds the
   rig's run lock (``rig/runlock.py``), so no run is in flight meanwhile;
5. ``{file, commit, sha256, ts, branch, remote_url}`` (PREREG adds
   ``baseline_commit`` and ``case_set_version``; FREEZE adds ``cases``,
   ``treatment_commit`` and ``treatment_harness_hash``) goes into
   ``$MUNGER_PRIVATE/ledger.json`` (``paths.ledger_file``) under
   ``experiments.<exp>.prereg|freeze``, written atomically (temp file in the
   same folder, rename, fsync of the folder) under an ``flock`` on
   ``paths.ledger_lock_file``. Re-locking identical content is a no-op (the
   first entry stays); different content is refused.

``run_lock_hashes(experiment, arm, repo, env, commit)`` is the runner's
gate (#20 stories 4-6); ``commit`` is the run's harness commit. With
``experiment=None`` (``rig run``, selftest) nothing is gated and
every value is ``None`` (an ``arm`` without an experiment is refused: it
would skip the gate). ``experiment="shakedown"`` (:data:`SHAKEDOWN`, ``rig
shakedown``, #36) is not gated either, but only as a plain-``main`` run: no
``arm``, and ``commit`` must be on the pushed ``main``,
``refs/remotes/origin/main`` (that commit or an ancestor; a local check, no
network), not merely on a local ``main``, so no shakedown record carries an
addition's harness. Otherwise ``arm`` must be ``baseline`` or
``treatment``; a lock is **in force** when the ledger holds it, and then
both the working-copy file and the file at ``refs/heads/<branch>`` (a local
check: no network) must match its sha256. A baseline needs the PREREG lock
and must run on exactly ``baseline_commit``; a treatment needs PREREG and
FREEZE and must run on a commit of the experiment branch that is not
``baseline_commit`` or an ancestor of it (not ``main``'s harness), whose
harness hash (``collect.harness_hash``) is the ``treatment_harness_hash``
FREEZE pinned (#45: the treatment harness can't change once the baseline
has been seen) and is not ``baseline_commit``'s harness hash. The
result, ``{"prereg_sha256", "freeze_sha256", "baseline_commit"}`` (``None``
when not in force), is the record's ``lock_hashes``. After the export, the
runner calls ``check_case_set_version``: the run's case-set version must be
PREREG's.

``read_locked(experiment, which, repo, env)`` returns the bytes of a locked
PREREG.md or FREEZE.md after the same two checks, or raises. #41 and the
reporters read the two files only through it.

This is one of the RUNNER_VERSION files (rig/version.py): the runner imports
it. It imports only ``rig/paths.py`` at module level; the lock command's
PREREG parsing and FREEZE checks (``rig/experiment.py``, ``rig/freeze.py``,
``rig/runlock.py``: not run-path modules) are imported inside it, and the
gate's harness hash (``rig/collect.py``, a RUNNER_FILES module) inside the
gate.
"""

import contextlib
import datetime
import fcntl
import hashlib
import json
import os
import re
import subprocess
import sys
import tempfile

from rig import paths

LEDGER_SCHEMA = 1
REMOTE = "origin"
ARMS = ("baseline", "treatment")
# lock kind -> file name in experiments/<exp>/
FILES = {"prereg": "PREREG.md", "freeze": "FREEZE.md"}
ENTRY_KEYS = ("file", "commit", "sha256", "ts", "branch", "remote_url")
# The PREREG entry also pins the baseline arm's harness and the case set.
PREREG_KEYS = ENTRY_KEYS + ("baseline_commit", "case_set_version")
# The FREEZE entry also records the frozen n and pins the treatment harness (#45).
FREEZE_KEYS = ENTRY_KEYS + ("cases", "treatment_commit", "treatment_harness_hash")
BASELINE_BRANCH = "main"  # experiment.BASELINE_BRANCH; this module imports only paths
# A single path component: NNN-<slug>. rig init's stricter rule is checked by
# the lock command; the run gate only needs a safe folder name.
EXPERIMENT_RE = re.compile(r"\A\d{3}-[a-z0-9][a-z0-9-]*\Z")
RUN_LINE = "Run line"
# The experiment label of rig shakedown's runs (#36): never NNN-<slug>, so it
# can't collide with a real experiment, and ungated (plain main, no arm).
SHAKEDOWN = "shakedown"


class LockError(Exception):
    """A refusal: printed to stderr, exit 1 (the runner turns it into RunError)."""


# -- helpers -----------------------------------------------------------------------

def _check_experiment(experiment):
    if not isinstance(experiment, str) or not EXPERIMENT_RE.match(experiment):
        raise LockError("experiment must be NNN-<slug>, got %r" % (experiment,))


def _rel(experiment, kind):
    return "%s/%s/%s" % (paths.EXPERIMENTS, experiment, FILES[kind])


def _file(repo, experiment, kind):
    return paths.public_experiments_dir(repo) / experiment / FILES[kind]


def _sha256(data):
    return hashlib.sha256(data).hexdigest()


def _utc():
    return datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _git(repo, args, env, binary=False):
    res = subprocess.run(["git"] + list(args), cwd=str(repo), env=env,
                         capture_output=True, stdin=subprocess.DEVNULL)
    out = res.stdout if binary else res.stdout.decode("utf-8", "replace").strip()
    return res.returncode, out, res.stderr.decode("utf-8", "replace").strip()


def _git_ok(repo, args, env, what):
    code, out, err = _git(repo, args, env)
    if code != 0:
        raise LockError("%s: git %s failed: %s" % (what, " ".join(args), err))
    return out


def _is_local_url(url):
    """True for a path or ``file:`` URL: pushing there makes nothing public."""
    if url.lower().startswith("file:"):
        return True
    if "://" in url:
        return False
    # scp-like ``host:path`` has a colon before any slash; anything else is a path.
    return ":" not in url.split("/", 1)[0]


def _is_ancestor(repo, commit, rev, env):
    """0 if ``commit`` is ``rev`` or an ancestor of it, 1 if not, else git's error code."""
    code, _, _ = _git(repo, ["merge-base", "--is-ancestor", commit, rev], env)
    return code


def _blob(repo, rev, rel, env):
    """The file's bytes at ``rev``, or None if it isn't there."""
    code, out, _ = _git(repo, ["cat-file", "blob", "%s:%s" % (rev, rel)], env, binary=True)
    return out if code == 0 else None


# -- the ledger --------------------------------------------------------------------

def read_ledger(env=None):
    """The ledger as a dict (an empty one if there is no file). Fails closed."""
    path = paths.ledger_file(env)
    try:
        text = path.read_text(encoding="utf-8")
    except FileNotFoundError:
        return {"schema": LEDGER_SCHEMA, "experiments": {}}
    except OSError as exc:
        raise LockError("cannot read the ledger %s: %s" % (path, exc))
    except UnicodeDecodeError as exc:
        raise LockError("the ledger %s is not UTF-8: %s" % (path, exc))
    try:
        data = json.loads(text)
    except ValueError as exc:
        raise LockError("the ledger %s is not valid JSON: %s" % (path, exc))
    if (not isinstance(data, dict) or data.get("schema") != LEDGER_SCHEMA
            or not isinstance(data.get("experiments"), dict)
            or not all(isinstance(v, dict) for v in data["experiments"].values())):
        raise LockError("the ledger %s is malformed (want {schema: %d, experiments: {...}})"
                        % (path, LEDGER_SCHEMA))
    return data


def _entry(ledger, experiment, kind):
    entry = ledger["experiments"].get(experiment, {}).get(kind)
    if entry is None:
        return None
    if not isinstance(entry, dict) or not isinstance(entry.get("sha256"), str):
        raise LockError("the ledger's %s lock for %s is malformed" % (kind, experiment))
    return entry


def _write_ledger(data, env):
    path = paths.ledger_file(env)
    fd, tmp = tempfile.mkstemp(dir=str(path.parent), prefix=".ledger.", suffix=".tmp")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as fh:
            json.dump(data, fh, indent=2, sort_keys=True)
            fh.write("\n")
            fh.flush()
            os.fsync(fh.fileno())
        os.replace(tmp, str(path))
    except BaseException:
        with contextlib.suppress(OSError):
            os.unlink(tmp)
        raise
    # The rename is durable only once the folder is.
    dfd = os.open(str(path.parent), os.O_RDONLY)
    try:
        os.fsync(dfd)
    finally:
        os.close(dfd)


@contextlib.contextmanager
def _ledger_locked(env):
    lock_path = paths.ledger_lock_file(env)
    lock_path.parent.mkdir(parents=True, exist_ok=True)
    with open(str(lock_path), "a") as fh:
        fcntl.flock(fh.fileno(), fcntl.LOCK_EX)
        try:
            yield
        finally:
            fcntl.flock(fh.fileno(), fcntl.LOCK_UN)


# -- PREREG completeness -----------------------------------------------------------

def _section(text, title):
    m = re.search(r"^## %s[ \t]*\n(.*?)(?=^## |\Z)" % re.escape(title), text, re.S | re.M)
    return m.group(1) if m else None


def check_prereg_complete(text, experiment, branch):
    """Refuse a PREREG.md whose pending fields are still pending, or that names
    another experiment or branch. Only the fields #39 leaves pending are read."""
    from rig import experiment as exp_mod, rule
    try:
        params = exp_mod.parse_prereg(text)
    except ValueError as exc:
        raise LockError(str(exc))
    if params["experiment"] != experiment:
        raise LockError("PREREG.md is for experiment %s, not %s"
                        % (params["experiment"], experiment))
    if params["branch"] != branch:
        raise LockError("PREREG.md names branch %s; experiment %s runs on %s"
                        % (params["branch"], experiment, branch))
    if params["baseline"] != exp_mod.BASELINE_BRANCH:
        raise LockError("PREREG.md names baseline %s; the baseline arm runs on %s"
                        % (params["baseline"], exp_mod.BASELINE_BRANCH))
    if params["case_set_version"] is None:
        raise LockError("PREREG.md case_set_version is still %s: fill it in (rig set-version), "
                        "commit and push" % rule.PENDING_MARK)
    run_line = _section(text, RUN_LINE)
    if run_line is None:
        raise LockError("PREREG.md has no ## %s section" % RUN_LINE)
    if not run_line.strip() or rule.PENDING_MARK in run_line:
        raise LockError("PREREG.md ## %s is still %s" % (RUN_LINE, rule.PENDING_MARK))
    return params


def _check_freeze(experiment, data, root, commit, env):
    """Refuse a FREEZE.md that would leave the experiment stuck or let the
    treatment run before (or apart from) the baseline it was computed from
    (``rig/freeze.py``'s ``check_lockable``). Returns the ledger entry's
    extra fields: the frozen n and the treatment pin."""
    from rig import freeze, report
    try:
        text = data.decode("utf-8")
    except UnicodeDecodeError:
        raise LockError("%s is not UTF-8" % _rel(experiment, "freeze"))
    try:
        params = freeze.check_lockable(experiment, text, root, commit, env)
    except report.ReportError as exc:
        raise LockError(str(exc))
    return {"cases": params["cases"], "treatment_commit": params["treatment_commit"],
            "treatment_harness_hash": params["treatment_harness_hash"]}


# -- rig lock ----------------------------------------------------------------------

def lock(kind, experiment, repo=None, env=None):
    """Lock ``experiments/<experiment>/<FILE>``; returns the ledger entry plus
    ``experiment``, ``kind`` and ``already_locked``. Raises LockError."""
    from rig import experiment as exp_mod
    if kind not in FILES:
        raise LockError("lock kind must be one of %s" % ", ".join(FILES))
    _check_experiment(experiment)
    m = exp_mod.NAME_RE.match(experiment)
    if not m or not exp_mod.SLUG_RE.match(m.group(2)):
        raise LockError("experiment must be NNN-<slug>, got %r" % experiment)
    git_env = dict(os.environ if env is None else env)
    cwd = os.getcwd() if repo is None else str(repo)
    try:
        code, root, _ = _git(cwd, ["rev-parse", "--show-toplevel"], git_env)
    except OSError:  # no such folder
        code = 1
    if code != 0:
        raise LockError("not inside a git repository: run rig lock in the public repo or pass --repo")
    branch = exp_mod.expected_branch(experiment)
    rel = _rel(experiment, kind)
    path = _file(root, experiment, kind)
    what = "%s (%s)" % (rel, kind)

    try:
        data = path.read_bytes()
    except FileNotFoundError:
        raise LockError("%s not found in the working copy %s" % (rel, root))
    except OSError as exc:
        raise LockError("cannot read %s: %s" % (rel, exc))

    code, _, _ = _git(root, ["rev-parse", "--verify", "-q", "refs/heads/%s^{commit}" % branch],
                      git_env)
    if code != 0:
        raise LockError("experiment %s runs on branch %s, which is not a local branch here"
                        % (experiment, branch))
    commit = _git_ok(root, ["log", "-1", "--format=%H", "refs/heads/%s" % branch, "--", rel],
                     git_env, what)
    if not commit or _blob(root, commit, rel, git_env) is None:
        raise LockError("%s is not committed on %s: commit and push it first" % (rel, branch))
    if _blob(root, commit, rel, git_env) != data:
        raise LockError("%s in the working copy differs from its last commit %s on %s: "
                        "commit (and push) it, or discard the edit" % (rel, commit[:12], branch))

    # get-url applies insteadOf: this is the URL git really fetches from.
    code, url, _ = _git(root, ["remote", "get-url", REMOTE], git_env)
    if code != 0:
        raise LockError("the public repo has no %r remote to push the lock to" % REMOTE)
    if _is_local_url(url):
        raise LockError("%s is a local path (%s): push the lock to the public remote, which "
                        "timestamps it" % (REMOTE, url))
    tracking = "refs/remotes/%s/%s" % (REMOTE, branch)
    refspecs = ["+refs/heads/%s:%s" % (branch, tracking)]
    base_tracking = "refs/remotes/%s/%s" % (REMOTE, BASELINE_BRANCH)
    if kind == "prereg":
        refspecs.append("+refs/heads/%s:%s" % (BASELINE_BRANCH, base_tracking))
    code, _, err = _git(root, ["fetch", "-q", REMOTE] + refspecs, git_env)
    if code != 0:
        raise LockError("cannot fetch %s/%s (has it been pushed?): %s" % (REMOTE, branch, err))
    code, _, _ = _git(root, ["merge-base", "--is-ancestor", commit, tracking], git_env)
    if code == 1:
        raise LockError("%s's commit %s is not pushed: it is not an ancestor of %s/%s; "
                        "git push %s %s" % (rel, commit[:12], REMOTE, branch, REMOTE, branch))
    if code != 0:
        raise LockError("cannot compare %s with %s/%s" % (commit[:12], REMOTE, branch))
    if _blob(root, tracking, rel, git_env) != data:
        raise LockError("%s at %s/%s differs from the working copy: the remote has changed it "
                        "since %s" % (rel, REMOTE, branch, commit[:12]))

    extra = {}
    if kind == "prereg":
        try:
            text = data.decode("utf-8")
        except UnicodeDecodeError:
            raise LockError("%s is not UTF-8" % rel)
        params = check_prereg_complete(text, experiment, branch)
        # The baseline arm's harness: main's commit now, which must be public.
        code, base, _ = _git(root, ["rev-parse", "--verify", "-q",
                                    "refs/heads/%s^{commit}" % BASELINE_BRANCH], git_env)
        if code != 0:
            raise LockError("the public repo has no local %s branch for the baseline"
                            % BASELINE_BRANCH)
        code = _is_ancestor(root, base, base_tracking, git_env)
        if code == 1:
            raise LockError("%s's commit %s is not pushed: it is not an ancestor of %s/%s; "
                            "git push %s %s" % (BASELINE_BRANCH, base[:12], REMOTE,
                                                BASELINE_BRANCH, REMOTE, BASELINE_BRANCH))
        if code != 0:
            raise LockError("cannot compare %s with %s/%s"
                            % (base[:12], REMOTE, BASELINE_BRANCH))
        extra = {"baseline_commit": base, "case_set_version": params["case_set_version"]}

    digest = _sha256(data)
    # FREEZE: no experiment or shakedown runs while the baseline is checked
    # (a run in flight has no index line yet).
    held = contextlib.ExitStack()
    if kind == "freeze":
        from rig import runlock
        try:
            held.enter_context(runlock.held("rig lock freeze %s" % experiment, env))
        except runlock.RunLockError as exc:
            raise LockError(str(exc))
    with held, _ledger_locked(env):
        ledger = read_ledger(env)
        if kind == "freeze" and _entry(ledger, experiment, "prereg") is None:
            raise LockError("lock PREREG.md before FREEZE.md: rig lock prereg %s" % experiment)
        existing = _entry(ledger, experiment, kind)
        if existing is not None:
            if existing["sha256"] != digest:
                raise LockError("%s is already locked with sha256 %s (commit %s); the file now "
                                "hashes to %s. A lock can't be changed"
                                % (rel, existing["sha256"], existing.get("commit"), digest))
            out = dict(existing)
            out.update(experiment=experiment, kind=kind, already_locked=True)
            return out
        if kind == "freeze":
            extra = _check_freeze(experiment, data, root, commit, env)
        entry = {"file": rel, "commit": commit, "sha256": digest, "ts": _utc(),
                 "branch": branch, "remote_url": url}
        entry.update(extra)
        ledger["experiments"].setdefault(experiment, {})[kind] = entry
        try:
            _write_ledger(ledger, env)
        except OSError as exc:
            raise LockError("cannot write the ledger %s: %s" % (paths.ledger_file(env), exc))
    out = dict(entry)
    out.update(experiment=experiment, kind=kind, already_locked=False)
    return out


# -- the run gate ------------------------------------------------------------------

def _verified(entry, experiment, kind, repo, env):
    """The locked file's bytes, once both the working copy and the file at
    ``refs/heads/<branch>`` match the lock's sha256. Raises LockError."""
    rel = _rel(experiment, kind)
    branch = entry.get("branch")
    if not isinstance(branch, str) or not branch:
        raise LockError("the ledger's %s lock for %s is malformed (no branch)" % (kind, experiment))
    try:
        data = _file(repo, experiment, kind).read_bytes()
    except OSError as exc:
        raise LockError("%s is locked but cannot be read in %s: %s" % (rel, repo, exc))
    digest = _sha256(data)
    if digest != entry["sha256"]:
        raise LockError("%s does not match its lock: sha256 %s, locked %s (commit %s)"
                        % (rel, digest, entry["sha256"], entry.get("commit")))
    git_env = dict(os.environ if env is None else env)
    ref = "refs/heads/%s" % branch
    committed = _blob(repo, ref, rel, git_env)
    if committed is None:
        raise LockError("%s is locked but is not on %s" % (rel, ref))
    if _sha256(committed) != entry["sha256"]:
        raise LockError("%s at %s does not match its lock: sha256 %s, locked %s (commit %s)"
                        % (rel, ref, _sha256(committed), entry["sha256"], entry.get("commit")))
    return data


def read_locked(experiment, which, repo, env=None):
    """The bytes of locked ``PREREG.md`` (``which="prereg"``) or ``FREEZE.md``
    (``"freeze"``), verified against the ledger in the working copy and on the
    experiment branch. The one way to read them (#41, the reporters). Raises
    LockError if not locked or not matching."""
    _check_experiment(experiment)
    if which not in FILES:
        raise LockError("which must be one of %s, got %r" % (", ".join(FILES), which))
    entry = _entry(read_ledger(env), experiment, which)
    if entry is None:
        raise LockError("%s is not locked: rig lock %s %s" % (_rel(experiment, which), which,
                                                               experiment))
    return _verified(entry, experiment, which, repo, env)


def run_lock_hashes(experiment, arm, repo, env=None, commit=None):
    """The record's ``lock_hashes`` for a run on harness ``commit``, or
    LockError if it must not run."""
    if experiment is None:
        if arm is not None:
            raise LockError("arm %r needs an experiment: an arm's runs are gated by its locks"
                            % (arm,))
        return {"prereg_sha256": None, "freeze_sha256": None, "baseline_commit": None}
    if experiment == SHAKEDOWN:
        if arm is not None:
            raise LockError("a %s run has no arm, got %r" % (SHAKEDOWN, arm))
        if not isinstance(commit, str) or not commit:
            raise LockError("a %s run needs its harness commit, got %r" % (SHAKEDOWN, commit))
        git_env = dict(os.environ if env is None else env)
        # The pushed main (the remote-tracking ref, a local check: no
        # network), not refs/heads/main: a local main can hold anything, an
        # addition merged locally included.
        pushed = "refs/remotes/%s/%s" % (REMOTE, BASELINE_BRANCH)
        if _is_ancestor(repo, commit, pushed, git_env) != 0:
            raise LockError("a %s run must use %s's harness as pushed; %s is not on %s/%s "
                            "(git push %s %s, or check out what %s/%s holds)"
                            % (SHAKEDOWN, BASELINE_BRANCH, commit, REMOTE, BASELINE_BRANCH,
                               REMOTE, BASELINE_BRANCH, REMOTE, BASELINE_BRANCH))
        return {"prereg_sha256": None, "freeze_sha256": None, "baseline_commit": None}
    _check_experiment(experiment)
    if arm not in ARMS:
        raise LockError("arm must be one of %s for an experiment run, got %r"
                        % (", ".join(ARMS), arm))
    ledger = read_ledger(env)
    in_force = {}
    entries = {}
    for kind in FILES:
        entry = _entry(ledger, experiment, kind)
        entries[kind] = entry
        in_force[kind] = (None if entry is None
                          else _sha256(_verified(entry, experiment, kind, repo, env)))
    if in_force["prereg"] is None:
        raise LockError("experiment %s has no PREREG lock: rig lock prereg %s"
                        % (experiment, experiment))
    if arm == "treatment" and in_force["freeze"] is None:
        raise LockError("experiment %s has no FREEZE lock, so no treatment run: rig lock freeze %s"
                        % (experiment, experiment))
    base = entries["prereg"].get("baseline_commit")
    if not isinstance(base, str) or not base:
        raise LockError("the ledger's prereg lock for %s is malformed (no baseline_commit)"
                        % experiment)
    if not isinstance(commit, str) or not commit:
        raise LockError("an experiment run needs its harness commit, got %r" % (commit,))
    if arm == "baseline" and commit != base:
        raise LockError("a baseline run must use baseline_commit %s (%s at the PREREG lock), "
                        "not %s" % (base, BASELINE_BRANCH, commit))
    if arm == "treatment":
        git_env = dict(os.environ if env is None else env)
        ref = "refs/heads/%s" % entries["prereg"]["branch"]
        if _is_ancestor(repo, commit, ref, git_env) != 0:
            raise LockError("a treatment run must use a commit on the experiment branch %s; "
                            "%s is not on it" % (ref, commit))
        if _is_ancestor(repo, commit, base, git_env) == 0:
            raise LockError("a treatment run must not use %s's harness: %s is baseline_commit "
                            "%s or an ancestor of it" % (BASELINE_BRANCH, commit, base))
        # FREEZE.md pins the treatment harness (#45; recorded at rig lock freeze).
        pinned = entries["freeze"].get("treatment_harness_hash")
        if not isinstance(pinned, str) or not pinned:
            raise LockError("the ledger's freeze lock for %s is malformed (no "
                            "treatment_harness_hash)" % experiment)
        from rig import collect  # a RUNNER_FILES module; only treatment runs need it
        try:
            harness = collect.harness_hash(repo, commit, env)
        except collect.CollectError as exc:
            raise LockError(str(exc))
        if harness != pinned:
            raise LockError("a treatment run must use the harness FREEZE.md pinned (harness hash "
                            "%s, treatment_commit %s); %s has harness hash %s"
                            % (pinned, entries["freeze"].get("treatment_commit"), commit, harness))
        # A backstop to rig lock freeze: never the baseline's harness as the treatment.
        try:
            base_harness = collect.harness_hash(repo, base, env)
        except collect.CollectError as exc:
            raise LockError(str(exc))
        if harness == base_harness:
            raise LockError("a treatment run must not use the baseline's harness: the experiment "
                            "branch doesn't change the harness (%s has harness hash %s, the same "
                            "as baseline_commit %s)" % (commit, harness, base))
    return {"prereg_sha256": in_force["prereg"], "freeze_sha256": in_force["freeze"],
            "baseline_commit": base}


def check_case_set_version(experiment, case_set_version, env=None):
    """Refuse an experiment run whose case-set version (the runner's, at the
    pinned case commit) is not the one PREREG pre-registered."""
    if experiment is None or experiment == SHAKEDOWN:
        return
    entry = _entry(read_ledger(env), experiment, "prereg")
    locked = None if entry is None else entry.get("case_set_version")
    if locked is not None and case_set_version != locked:
        raise LockError("the run's case_set_version %s differs from PREREG's %s"
                        % (case_set_version, locked))


# -- CLI ---------------------------------------------------------------------------

def run(args):
    try:
        out = lock(args.kind, args.experiment, repo=args.repo)
    except LockError as exc:
        print("rig lock: refused: %s" % exc, file=sys.stderr)
        return 1
    print(json.dumps(out, indent=2, sort_keys=True))
    return 0
