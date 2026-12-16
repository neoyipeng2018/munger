"""Pre-registration locks and the private ledger (#40, #20 stories 4-6).

``rig lock prereg <exp>`` / ``rig lock freeze <exp>``, run inside the public
repo (or with ``--repo``), lock ``experiments/<exp>/PREREG.md`` or
``FREEZE.md``:

1. the file exists in the working copy and is tracked;
2. its **commit** is the last commit on the experiment branch
   (``refs/heads/<branch>``, the branch ``rig init`` names) that touched it,
   and the committed bytes equal the working copy's;
3. ``git fetch origin <branch>``; the commit must be an ancestor of
   ``origin/<branch>`` (**pushed**), and the file at ``origin/<branch>`` must
   equal it too (nothing later on the remote changed it);
4. PREREG only: ``experiment.parse_prereg`` reads ``## Parameters``, whose
   ``experiment`` and ``branch`` must name this experiment and ``baseline``
   must be ``main`` (``experiment.BASELINE_BRANCH``), and neither
   ``case_set_version`` nor the ``## Run line`` section may still be
   ``rule.PENDING_MARK``. Only those fields are checked: free text may say
   "PENDING". FREEZE only: the PREREG lock must exist;
5. ``{file, commit, sha256, ts}`` goes into ``$MUNGER_PRIVATE/ledger.json``
   (``paths.ledger_file``) under ``experiments.<exp>.prereg|freeze``, written
   atomically (temp file in the same folder, then rename) under an ``flock``
   on ``paths.ledger_lock_file``. Re-locking identical content is a no-op
   (the first entry stays); different content is refused.

``run_lock_hashes(experiment, arm, repo, env)`` is the runner's gate (#20
stories 4-6). With ``experiment=None`` (``rig run``, shakedown, selftest)
nothing is gated and both hashes are ``None`` (an ``arm`` without an
experiment is refused: it would skip the gate). Otherwise ``arm`` must be
``baseline`` or ``treatment``; a lock is **in force** when the ledger holds
it, and then the working-copy file's sha256 must match it. A baseline needs
the PREREG lock; a treatment needs PREREG and FREEZE. The result,
``{"prereg_sha256", "freeze_sha256"}`` (``None`` when not in force), is the
record's ``lock_hashes``.

This is one of the RUNNER_VERSION files (rig/version.py): the runner imports
it. It imports only ``rig/paths.py`` at module level; the lock command's
PREREG parsing (``rig/experiment.py``, not a run-path module) is imported
inside it.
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
ENTRY_KEYS = ("file", "commit", "sha256", "ts")
# A single path component: NNN-<slug>. rig init's stricter rule is checked by
# the lock command; the run gate only needs a safe folder name.
EXPERIMENT_RE = re.compile(r"\A\d{3}-[a-z0-9][a-z0-9-]*\Z")
RUN_LINE = "Run line"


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

    code, url, _ = _git(root, ["remote", "get-url", REMOTE], git_env)
    if code != 0:
        raise LockError("the public repo has no %r remote to push the lock to" % REMOTE)
    tracking = "refs/remotes/%s/%s" % (REMOTE, branch)
    code, _, err = _git(root, ["fetch", "-q", REMOTE,
                               "+refs/heads/%s:%s" % (branch, tracking)], git_env)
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

    if kind == "prereg":
        try:
            text = data.decode("utf-8")
        except UnicodeDecodeError:
            raise LockError("%s is not UTF-8" % rel)
        check_prereg_complete(text, experiment, branch)

    digest = _sha256(data)
    with _ledger_locked(env):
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
        entry = {"file": rel, "commit": commit, "sha256": digest, "ts": _utc()}
        ledger["experiments"].setdefault(experiment, {})[kind] = entry
        try:
            _write_ledger(ledger, env)
        except OSError as exc:
            raise LockError("cannot write the ledger %s: %s" % (paths.ledger_file(env), exc))
    out = dict(entry)
    out.update(experiment=experiment, kind=kind, already_locked=False)
    return out


# -- the run gate ------------------------------------------------------------------

def run_lock_hashes(experiment, arm, repo, env=None):
    """The record's ``lock_hashes`` for a run, or LockError if it must not run."""
    if experiment is None:
        if arm is not None:
            raise LockError("arm %r needs an experiment: an arm's runs are gated by its locks"
                            % (arm,))
        return {"prereg_sha256": None, "freeze_sha256": None}
    _check_experiment(experiment)
    if arm not in ARMS:
        raise LockError("arm must be one of %s for an experiment run, got %r"
                        % (", ".join(ARMS), arm))
    ledger = read_ledger(env)
    in_force = {}
    for kind in FILES:
        entry = _entry(ledger, experiment, kind)
        if entry is None:
            in_force[kind] = None
            continue
        rel = _rel(experiment, kind)
        try:
            data = _file(repo, experiment, kind).read_bytes()
        except OSError as exc:
            raise LockError("%s is locked but cannot be read in %s: %s" % (rel, repo, exc))
        digest = _sha256(data)
        if digest != entry["sha256"]:
            raise LockError("%s does not match its lock: sha256 %s, locked %s (commit %s)"
                            % (rel, digest, entry["sha256"], entry.get("commit")))
        in_force[kind] = digest
    if in_force["prereg"] is None:
        raise LockError("experiment %s has no PREREG lock: rig lock prereg %s"
                        % (experiment, experiment))
    if arm == "treatment" and in_force["freeze"] is None:
        raise LockError("experiment %s has no FREEZE lock, so no treatment run: rig lock freeze %s"
                        % (experiment, experiment))
    return {"prereg_sha256": in_force["prereg"], "freeze_sha256": in_force["freeze"]}


# -- CLI ---------------------------------------------------------------------------

def run(args):
    try:
        out = lock(args.kind, args.experiment, repo=args.repo)
    except LockError as exc:
        print("rig lock: refused: %s" % exc, file=sys.stderr)
        return 1
    print(json.dumps(out, indent=2, sort_keys=True))
    return 0
