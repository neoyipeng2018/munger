"""Runner: ``rig run <case> --branch <branch>`` exports a case and invokes ``claude`` (#26).

Steps, each refusing (:class:`RunError`, nothing invoked) on failure:

1. resolve the harness commit, once: either ``--branch <branch>``, which
   must be a local branch (``refs/heads/<branch>``) of the public repo, or
   ``--commit <sha>``, a full 40-hex lowercase commit SHA in it (#41 runs the
   baseline on ``main``'s commit at lock time, whatever ``main`` is now).
   Exactly one of the two. The record keeps ``branch`` (``null`` with
   ``--commit``) and ``harness_commit``;
2. **export-root check**: ``MUNGER_EXPORT_ROOT`` must not be under a folder
   #18 denies (``/Users``: the file tools could not read the dossier, since
   no rule re-opens a deny); then (created ``0755`` if missing) it must be a
   real folder, not a symlink, with no symlink on its path, owned
   by the current user and not writable by group or others. Otherwise
   another user could plant files beside the exports or swap one;
3. **parent-folder check**: no folder from the export root up to ``/`` holds
   a ``CLAUDE.md``, ``CLAUDE.local.md`` or ``.claude`` (Claude Code loads
   ``CLAUDE.md`` from every parent folder of its cwd, whatever
   ``--setting-sources`` says);
   (then the **lock gate**, ``rig/lock.py`` (#40): an experiment run needs
   PREREG locked, and FREEZE too for a treatment, each matching its file,
   and the harness commit the arm's (``baseline_commit`` for a baseline);
   ``experiment=None`` is not gated);
4. find ``claude`` on ``PATH`` (checked first, before step 1), and check
   that ``claude --version`` reports ``runline.CLAUDE_CODE_VERSION`` (#29: any
   other version would make the run unclean, so it is refused unpaid);
4a. the **self-test gate** (#34, story 48): ``$MUNGER_PRIVATE/selftest.json``
   must hold a passing ``rig selftest`` attempt for this RUNNER_VERSION and
   this ``claude --version`` (the latest attempt for the pair decides). A
   test-only bypass, ``RIG_SELFTEST_BYPASS=1``, skips it, and the record says
   ``selftest_bypassed: true`` (the reporter must refuse such runs). The
   self-test's own probe runs pass ``selftest_probe=`` instead and are
   recorded with ``selftest_probe: true``;
5. export the case with the branch's harness (``rig/export.py``);
6. compute the record's fixed fields (#27): the case tree hash and case-set
   version at the export's one case commit (``commit=result.case_commit``),
   the harness hash and RUNNER_VERSION (the export is deleted on failure);
   an experiment run's case-set version must be PREREG's (#40);
6a. **private-root check**, only for a case with an extra corpus (#159, #170): the
   private root, symlinks followed, must be under a folder the run line
   denies (``/Users``). The corpus is copied into the run directory, and
   that denial is all that hides the copy from the agent;
7. create the run directory ``$MUNGER_PRIVATE/runs/<run_id>/``, ``run_id =
   r<UTC yyyymmddTHHMMSSZ>-<8 hex>`` (#20's format).

Then it runs the run line (``rig/runline.py``) with cwd = the export, stdin
= ``/dev/null``, stdout to ``transcript.jsonl`` and stderr to ``stderr.log``,
in its own process group. A run still going after ``timeout`` seconds, or
whose transcript has not grown for ``STALL_MINUTES`` (a stall: no stream
event, #29), is killed, group and all. Whatever happened, the export's
state is read (``export.export_state``, for the integrity checks), then
``rig/collect.py`` collects the run (answer, export manifest, session,
addition log), purges the run's project with ``claude purge``, deletes the
export, fills ``record.json`` (schema 1, #27) and appends a line to
``runs/index.jsonl``. Last, ``rig/validity.py`` classifies the run (#29):
its ``validity`` and ``disposition`` go into ``record.json`` and a second
index line for the run.

RUNNER_VERSION is read with ``rig/version.py``, the one run-path import not
in ``RUNNER_FILES``: it is what hashes them.

This is one of the RUNNER_VERSION files (see rig/version.py): any change to
it changes the runner version.
"""

import collections
import datetime
import json
import os
import re
import secrets
import shutil
import signal
import stat
import subprocess
import time
import uuid
from pathlib import Path

from rig import caseset, collect, export, lock, paths, research_server, runline, validity, version

RECORD_SCHEMA = 1  # #27's core record
# The self-test gate (#34). The bypass is for the rig's own tests only: a run
# made under it is marked ``selftest_bypassed: true`` and the reporter refuses it.
SELFTEST_BYPASS_VAR = "RIG_SELFTEST_BYPASS"
RUN_TIMEOUT_SECONDS = 3600
# A run with no stream event (no transcript growth) for this long is killed and
# classed infra_failed (#29, story 52). ``run(stall_seconds=)`` overrides it (tests).
STALL_MINUTES = 10
STALL_SECONDS = STALL_MINUTES * 60
POLL_SECONDS = 1.0
KILL_GRACE_SECONDS = 5
VERSION_TIMEOUT_SECONDS = 60
# Names Claude Code would load from a parent folder of its cwd.
PARENT_HARNESS = ("CLAUDE.md", "CLAUDE.local.md", ".claude")

RunResult = collections.namedtuple("RunResult", [
    "run_id",     # str
    "run_dir",    # Path: $MUNGER_PRIVATE/runs/<run_id>
    "export",     # export.ExportResult (collection deletes the export unless an error keeps it)
    "session_id",  # str
    "exit_code",  # int or None (killed)
    "timed_out",  # bool
    "errors",     # [str]: collection failures (rig/collect.py), empty if none
    "stalled",    # bool: killed after STALL_MINUTES with no stream event (#29)
    "disposition",  # "valid", "unclean", "infra_failed" (rig/validity.py), or None
    "failed_checks",  # [str]: the validity checks that failed
])


class RunError(Exception):
    """The run was refused before ``claude`` was invoked."""


# -- checks ------------------------------------------------------------------------------

def branch_commit(repo, branch, env=None):
    """The commit of local branch ``branch`` in ``repo``."""
    if not branch or branch.startswith("-"):
        raise RunError("--branch must name a branch, got %r" % (branch,))
    res = subprocess.run(["git", "rev-parse", "--verify", "--quiet", "--end-of-options",
                          "refs/heads/%s^{commit}" % branch],
                         cwd=str(repo), capture_output=True, text=True, stdin=subprocess.DEVNULL,
                         env=None if env is None else dict(env))
    if res.returncode != 0:
        raise RunError("%s is not a branch of the public repo %s" % (branch, repo))
    return res.stdout.strip()


_FULL_SHA = re.compile(r"\A[0-9a-f]{40}\Z")


def full_commit(repo, commit, env=None):
    """``commit`` itself, once checked to be a full SHA of a commit in ``repo``."""
    if not isinstance(commit, str) or not _FULL_SHA.match(commit):
        raise RunError("--commit must be a full 40-hex lowercase commit SHA, got %r" % (commit,))
    res = subprocess.run(["git", "rev-parse", "--verify", "--quiet", "--end-of-options",
                          "%s^{commit}" % commit],
                         cwd=str(repo), capture_output=True, text=True, stdin=subprocess.DEVNULL,
                         env=None if env is None else dict(env))
    if res.returncode != 0 or res.stdout.strip() != commit:
        raise RunError("%s is not a commit of the public repo %s" % (commit, repo))
    return commit


def _denied_root_of(path):
    """The folder the run line denies (``runline.denied_roots``) that ``path`` is or is
    under, or None. ``path`` is compared as written."""
    for denied in runline.denied_roots():
        if str(path) == denied or str(path).startswith(denied.rstrip("/") + "/"):
            return denied
    return None


def check_private_root(env=None):
    """Refuse unless the private root and its ``runs/`` (either may be a symlink), with
    symlinks followed, are under a folder the run line denies: a corpus copied there
    is otherwise readable by the agent. Only runs with a corpus need this."""
    for path in (paths.private_root(env), paths.runs_dir(env)):
        real = os.path.realpath(str(path))
        if _denied_root_of(real) is None:
            raise RunError("the case has an extra corpus, and its copy under the private root "
                           "would be readable by the agent: %s (really %s) is not under %s, "
                           "which the run line denies; point %s at a folder there"
                           % (path, real, " or ".join(runline.denied_roots()), paths.PRIVATE))


def check_export_root(env=None):
    """Create the export root if missing; refuse a symlinked, foreign or shared one."""
    root = paths.export_root(env)
    denied = _denied_root_of(root)
    if denied is not None:
        raise RunError("the export root %s is under %s, which the run line denies to the "
                       "file tools and the sandbox; point %s elsewhere (default %s)"
                       % (root, denied, paths.EXPORT_ROOT, paths.DEFAULTS[paths.EXPORT_ROOT]))
    if not os.path.lexists(str(root)):
        try:
            os.makedirs(str(root), 0o755)
        except OSError as exc:
            raise RunError("cannot create the export root %s: %s" % (root, exc))
    st = os.lstat(str(root))
    if stat.S_ISLNK(st.st_mode):
        raise RunError("the export root %s is a symlink; point %s at the real folder"
                       % (root, paths.EXPORT_ROOT))
    if not stat.S_ISDIR(st.st_mode):
        raise RunError("the export root %s is not a folder" % root)
    if os.path.realpath(str(root)) != str(root):
        raise RunError("the export root %s has a symlink on its path (it is %s); point %s at "
                       "the real path, so the run line's rules name it"
                       % (root, os.path.realpath(str(root)), paths.EXPORT_ROOT))
    if st.st_uid != os.getuid():
        raise RunError("the export root %s is owned by uid %d, not by this user (uid %d)"
                       % (root, st.st_uid, os.getuid()))
    if st.st_mode & (stat.S_IWGRP | stat.S_IWOTH):
        raise RunError("the export root %s is writable by group or others (mode %o); "
                       "chmod go-w it" % (root, stat.S_IMODE(st.st_mode)))
    return root


def check_parent_folders(root):
    """Refuse if the export root or any folder above it holds a Claude Code harness file."""
    found = []
    folder = Path(root)
    while True:
        for name in PARENT_HARNESS:
            p = folder / name
            if os.path.lexists(str(p)):
                found.append(str(p))
        if folder.parent == folder:
            break
        folder = folder.parent
    if found:
        raise RunError("a parent folder of the export holds a Claude Code harness file, which "
                       "every run would load: %s" % ", ".join(found))


def find_claude(env):
    path = shutil.which(runline.CLAUDE, path=env.get("PATH", os.defpath))
    if path is None:
        raise RunError("%s is not on PATH" % runline.CLAUDE)
    return path


# -- the self-test gate (#34) ---------------------------------------------------------------

def claude_version(claude, run_env):
    """``claude --version``'s output, stripped (e.g. ``2.1.341 (Claude Code)``)."""
    try:
        res = subprocess.run([claude, "--version"], cwd="/", env=run_env, stdin=subprocess.DEVNULL,
                             capture_output=True, text=True, timeout=VERSION_TIMEOUT_SECONDS)
    except (OSError, subprocess.TimeoutExpired) as exc:
        raise RunError("cannot run %s --version: %s" % (claude, exc))
    out = res.stdout.strip()
    if res.returncode != 0 or not out:
        raise RunError("%s --version exited %d: %s" % (claude, res.returncode,
                                                      (res.stderr or res.stdout).strip()[:500]))
    return out


def selftest_bypassed(parent_env):
    """Whether the test-only bypass variable is set (non-blank) in ``parent_env``."""
    return bool((parent_env.get(SELFTEST_BYPASS_VAR) or "").strip())


def latest_selftest(runner_version, claude_ver, env=None):
    """The latest attempt in ``selftest.json`` for this (RUNNER_VERSION,
    ``claude --version``) pair, or None. Raises :class:`RunError` if the file
    exists but cannot be read."""
    path = paths.selftest_file(env)
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except FileNotFoundError:
        return None
    except (OSError, ValueError) as exc:
        raise RunError("cannot read %s: %s" % (path, exc))
    attempts = data.get("attempts") if isinstance(data, dict) else None
    if not isinstance(attempts, list):
        raise RunError("%s has no attempts list" % path)
    found = None
    for attempt in attempts:
        if (isinstance(attempt, dict) and attempt.get("runner_version") == runner_version
                and attempt.get("claude_version") == claude_ver):
            found = attempt
    return found


def check_selftest(claude_ver, runner_version, env=None):
    """Refuse unless the latest self-test attempt for this pair passed
    (``claude_ver``: ``claude --version``'s stripped output). Returns the
    record's ``selftest_pass`` field."""
    attempt = latest_selftest(runner_version, claude_ver, env)
    if attempt is None:
        raise RunError("no rig selftest pass for RUNNER_VERSION %s and claude %r; run "
                       "`python3 -m rig selftest` first (#34, #51)"
                       % (runner_version, claude_ver))
    if attempt.get("passed") is not True:
        raise RunError("the latest rig selftest for RUNNER_VERSION %s and claude %r (attempt %s) "
                       "failed; fix isolation and re-run it"
                       % (runner_version, claude_ver, attempt.get("attempt_id")))
    return {"runner_version": runner_version, "claude_version": claude_ver,
            "attempt_id": attempt.get("attempt_id"), "ended_at": attempt.get("ended_at")}


def check_claude_version(claude, env):
    """Refuse unless ``claude --version`` reports ``runline.CLAUDE_CODE_VERSION``
    (#29). Any other version (an auto-update, say) would make every run
    unclean on ``init_claude_code_version``; this refuses before the run is
    paid for. The init check still catches an update between here and the run.
    Returns the output, stripped (the self-test gate's key, #34)."""
    try:
        res = subprocess.run([claude, "--version"], capture_output=True, text=True,
                             stdin=subprocess.DEVNULL, env=env, timeout=VERSION_TIMEOUT_SECONDS)
    except (OSError, subprocess.TimeoutExpired) as exc:
        raise RunError("cannot read the Claude Code version (%s --version): %s" % (claude, exc))
    words = res.stdout.split()
    if res.returncode != 0 or not words:
        raise RunError("cannot read the Claude Code version: %s --version exited %s: %s"
                       % (claude, res.returncode, (res.stderr or res.stdout).strip()[:200]))
    if words[0] != runline.CLAUDE_CODE_VERSION:
        raise RunError("Claude Code is %s, but the run line is pinned to %s "
                       "(runline.CLAUDE_CODE_VERSION); every run would be unclean"
                       % (words[0], runline.CLAUDE_CODE_VERSION))
    return res.stdout.strip()


# -- the run -----------------------------------------------------------------------------

def new_run_id(now=None):
    """``r<UTC yyyymmddTHHMMSSZ>-<8 hex>`` (#20)."""
    now = now or datetime.datetime.now(datetime.timezone.utc)
    return "r%s-%s" % (now.strftime("%Y%m%dT%H%M%SZ"), secrets.token_hex(4))


def _new_run_dir(env):
    runs = paths.runs_dir(env)
    runs.mkdir(parents=True, exist_ok=True)
    while True:
        run_id = new_run_id()
        d = paths.run_dir(run_id, env)
        try:
            d.mkdir()
            return run_id, d
        except FileExistsError:
            continue


def _setup_research(result, fixed, run_dir, env):
    """For a case with an extra corpus (#159): copy it, as of the export's case commit,
    into the run directory and check it loads. Returns the folder, or None for a
    case without a corpus. Raises :class:`RunError`."""
    if fixed["corpus_hash"] is None:
        return None
    dest = paths.run_research_corpus_dir(run_dir)
    try:
        files = caseset.corpus_files(result.case_id, env, commit=result.case_commit)
        dest.mkdir()
        for name, data in files.items():
            (dest / name).write_bytes(data)
        research_server.load_corpus(dest)
    except (caseset.CaseError, research_server.CorpusError, OSError) as exc:
        raise RunError("cannot serve the corpus of %s: %s" % (result.case_id, exc))
    return dest


def _utc():
    return datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _write_record(run_dir, record):
    tmp = paths.run_record_file(run_dir).with_suffix(".json.tmp")
    tmp.write_text(json.dumps(record, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    os.replace(str(tmp), str(paths.run_record_file(run_dir)))


def _kill_group(proc):
    for sig in (signal.SIGTERM, signal.SIGKILL):
        try:
            os.killpg(proc.pid, sig)
        except (ProcessLookupError, PermissionError):
            return
        try:
            proc.wait(KILL_GRACE_SECONDS)
            return
        except subprocess.TimeoutExpired:
            continue


def _wait(proc, transcript, timeout, stall_seconds):
    """Wait for ``proc``; returns None once it exits, ``"timeout"`` after
    ``timeout`` seconds, or ``"stall"`` once ``transcript`` (its stdout) has
    not grown for ``stall_seconds``: no stream event (#29)."""
    start = last = time.monotonic()
    size = 0
    poll = min(POLL_SECONDS, stall_seconds / 4.0, timeout / 4.0)
    while True:
        try:
            proc.wait(poll)
            return None
        except subprocess.TimeoutExpired:
            pass
        now = time.monotonic()
        try:
            current = os.stat(str(transcript)).st_size
        except OSError:
            current = size
        if current != size:
            size, last = current, now
        if now - start >= timeout:
            return "timeout"
        if now - last >= stall_seconds:
            return "stall"


def _export_state(result):
    """The export as the run left it, read before collection touches it (#29)."""
    try:
        return export.export_state(result.path)
    except Exception:  # the integrity checks then fail: never assumed clean
        return None


def _pre_run_fields(result, repo, env):
    """Record fields fixed before ``claude`` runs (#27): the case tree hash and
    case-set version at the export's one case commit, the harness hash and
    RUNNER_VERSION. Raises :class:`RunError`."""
    try:
        case_tree = caseset.case_tree_hash(result.case_id, env, commit=result.case_commit)
        set_version = caseset.set_version(env, commit=result.case_commit)
    except caseset.CaseError as exc:
        raise RunError("cannot version the case set at %s: %s" % (result.case_commit, exc))
    if case_tree != result.case_tree:
        raise RunError("case tree %s differs from the export's %s" % (case_tree, result.case_tree))
    try:
        harness = collect.harness_hash(repo, result.harness_commit, env)
    except collect.CollectError as exc:
        raise RunError(str(exc))
    try:
        runner_version = version.runner_version()
    except OSError as exc:
        raise RunError("cannot compute RUNNER_VERSION: %s" % exc)
    try:
        corpus_hash = caseset.corpus_tree_hash(result.case_id, env, commit=result.case_commit)
    except caseset.CaseError as exc:
        raise RunError("cannot hash the corpus of %s: %s" % (result.case_id, exc))
    return {
        "corpus_hash": corpus_hash,
        "case_tree": case_tree,
        "case_set_ref": result.case_commit,
        "case_set_version": set_version,
        "harness_hash": harness,
        "runner_version": runner_version,
    }


def run(case_id, branch=None, repo=None, env=None, timeout=RUN_TIMEOUT_SECONDS, *, commit=None,
        experiment=None, arm=None, run_number=None, stall_seconds=STALL_SECONDS,
        replaces_run_id=None, replaces_reason=None, selftest_probe=None):
    """Export ``case_id`` with the harness of ``branch`` (a local branch) or of
    ``commit`` (keyword-only, a full commit SHA) and run ``claude`` on it,
    then collect the run and clean up (rig/collect.py). Exactly one of
    ``branch`` and ``commit`` must be given. ``experiment``, ``arm`` and
    ``run_number`` are recorded as given (``None`` for a plain run). With an
    ``experiment``, ``arm`` must be ``baseline`` or ``treatment`` and the
    PREREG (and for a treatment, FREEZE) lock must match (rig/lock.py); the
    hashes in force go into the record's ``lock_hashes``.
    ``stall_seconds``: kill the run once its transcript has not grown for
    this long (default ``STALL_MINUTES``; tests pass a second or two).
    ``replaces_run_id`` and ``replaces_reason`` (both or neither) mark this
    run as the re-run of a discarded one (rig/rerun.py, #30): the discarded
    run's ID and why it was discarded, ``{"disposition", "failed_checks"}``,
    recorded as given.

    ``selftest_probe`` is for ``rig/selftest.py`` only: a callable given the
    :class:`export.ExportResult` after ``claude`` ends and before collection
    (the export still exists). A probe run skips the self-test gate (it is
    the self-test) and is recorded with ``selftest_probe: true``.

    Returns a :class:`RunResult` once ``claude`` has exited or been killed
    and the run is collected and classified; ``errors`` lists collection
    failures (empty if none), ``disposition`` and ``failed_checks`` the
    validity classifier's verdict on the run (rig/validity.py). Raises :class:`RunError` (or ``export.ExportError``) if the run
    was refused, in which case nothing was invoked and no run directory
    exists.
    """
    if (branch is None) == (commit is None):
        raise RunError("give exactly one of a branch and a commit, got branch=%r commit=%r"
                       % (branch, commit))
    for name, value in (("timeout", timeout), ("stall_seconds", stall_seconds)):
        if not isinstance(value, (int, float)) or isinstance(value, bool) or not value > 0:
            raise RunError("%s must be a positive number of seconds, got %r" % (name, value))
    if (replaces_run_id is None) != (replaces_reason is None):
        raise RunError("give both replaces_run_id and replaces_reason, or neither")
    parent_env = dict(os.environ if env is None else env)
    try:
        caseset.check_case_id(case_id)
    except caseset.CaseError as exc:
        raise RunError(str(exc))
    claude = find_claude(parent_env)
    repo = export.repo_root(env=env) if repo is None else export.repo_root(repo, env)
    commit = (branch_commit(repo, branch, env) if commit is None
              else full_commit(repo, commit, env))
    try:
        lock_hashes = lock.run_lock_hashes(experiment, arm, repo, env, commit=commit)
    except lock.LockError as exc:
        raise RunError(str(exc))
    root = check_export_root(env)
    check_parent_folders(root)
    claude_ver = check_claude_version(claude, parent_env)
    bypassed = selftest_probe is None and selftest_bypassed(parent_env)
    selftest_pass = None
    if selftest_probe is None and not bypassed:
        try:
            gate_version = version.runner_version()
        except OSError as exc:
            raise RunError("cannot compute RUNNER_VERSION: %s" % exc)
        selftest_pass = check_selftest(claude_ver, gate_version, env)

    result = export.export(case_id, commit, env=env, repo=repo)
    try:
        fixed = _pre_run_fields(result, repo, env)
        try:
            lock.check_case_set_version(experiment, fixed["case_set_version"], env)
        except lock.LockError as exc:
            raise RunError(str(exc))
        if fixed["corpus_hash"] is not None:
            check_private_root(env)
        run_id, run_dir = _new_run_dir(env)
        try:
            research_corpus = _setup_research(result, fixed, run_dir, env)
        except BaseException:
            shutil.rmtree(str(run_dir), ignore_errors=True)
            raise
    except BaseException:
        export.remove_export(result, env)
        raise
    # From here on the run directory exists: nothing that can raise runs
    # outside the try below, so whatever happens the run is collected,
    # cleaned up and indexed.
    exp = str(result.path)
    session_id = str(uuid.uuid4())
    addition_log = paths.export_addition_log_file(exp)
    # What collection's purge runs with if the run line could not be built.
    run_env = parent_env
    record = {
        "schema": RECORD_SCHEMA,
        "run_id": run_id,
        "experiment": experiment,
        "arm": arm,
        "run_number": run_number,
        "replaces_run_id": replaces_run_id,
        "replaces_reason": replaces_reason,
        "case_id": case_id,
        "case_tree": fixed["case_tree"],
        "case_set_ref": fixed["case_set_ref"],
        "case_set_version": fixed["case_set_version"],
        "branch": branch,
        "harness_commit": result.harness_commit,
        "harness_hash": fixed["harness_hash"],
        "exported_files": None,
        "runner_version": fixed["runner_version"],
        "requested_model": runline.MODEL,
        "requested_effort": runline.EFFORT,
        "served_models": [],
        "claude_code_version": None,
        "system_init": None,
        "transcript_unparsed_lines": 0,
        "settings": None,
        "disallowed_tools": None,
        "argv": None,
        "env_added": None,
        "claude_path": claude,
        "export": exp,
        "session_id": session_id,
        "session_dir": str(paths.claude_project_dir(exp, env)),
        "addition_log": str(addition_log),
        "timeout_seconds": timeout,
        "started_at": _utc(),
        "ended_at": None,
        "wall_seconds": None,
        "exit_code": None,
        "timed_out": False,
        "stall_seconds": stall_seconds,
        "stalled": False,
        "error": None,
        "collection": None,
        "collected_at": None,
        # Filled later: #29 (validity, disposition); telemetry and activity by
        # collect.core_fields after collection (#28).
        "validity": None,
        "disposition": None,
        "telemetry": None,
        "activity": None,
        "lock_hashes": lock_hashes,
        # The self-test gate (#34).
        "selftest_bypassed": bypassed,
        "selftest_probe": selftest_probe is not None,
        "selftest_pass": selftest_pass,
    }
    timed_out = stalled = False
    export_state = None
    start = time.monotonic()
    proc = None
    start_error = None
    failure = None
    try:
        task = (result.path / export.TASK).read_text(encoding="utf-8")
        prefix = export.DOCUMENTS + "/"
        prompt = runline.prompt(task, exp, [f[len(prefix):] for f in result.manifest["files"]
                                            if f.startswith(prefix)])
        argv = runline.argv(prompt, exp, str(root), session_id,
                            research_corpus=None if research_corpus is None
                            else str(research_corpus))
        run_env = runline.environment(parent_env, addition_log)
        record.update({
            "exported_files": dict(result.manifest["files"]),
            "settings": runline.settings(exp, str(root)),
            "disallowed_tools": runline.disallowed_tools(exp),
            "argv": argv,
            "env_added": runline.env_additions(addition_log),
        })
        if research_corpus is not None:
            record["research"] = {"served": True, "corpus_hash": fixed["corpus_hash"],
                                  "corpus_dir": str(research_corpus),
                                  "server": runline.RESEARCH_SERVER,
                                  "tool": runline.RESEARCH_TOOL}
        _write_record(run_dir, record)
        with open(str(paths.run_transcript_file(run_dir)), "wb") as out, \
                open(str(paths.run_stderr_file(run_dir)), "wb") as err:
            try:
                proc = subprocess.Popen([claude] + argv[1:], cwd=exp, env=run_env,
                                        stdin=subprocess.DEVNULL, stdout=out, stderr=err,
                                        start_new_session=True)
            except OSError as exc:
                start_error = "cannot start %s: %s" % (claude, exc)
            if proc is not None:
                try:
                    ended = _wait(proc, paths.run_transcript_file(run_dir), timeout,
                                  stall_seconds)
                    if ended is not None:
                        timed_out, stalled = ended == "timeout", ended == "stall"
                        _kill_group(proc)
                except BaseException:
                    _kill_group(proc)
                    raise
                # Nothing the run started (a background shell, a hook) outlives it.
                try:
                    os.killpg(proc.pid, signal.SIGKILL)
                except (ProcessLookupError, PermissionError):
                    pass
    except BaseException as exc:
        failure = "%s: %s" % (type(exc).__name__, exc)
        raise
    finally:
        record.update({
            "ended_at": _utc(),
            "wall_seconds": round(time.monotonic() - start, 3),
            "exit_code": None if (timed_out or stalled or proc is None) else proc.returncode,
            "timed_out": timed_out,
            "stalled": stalled,
            "error": start_error or failure,
        })
        # The export as the run left it, for the integrity checks (#29), read
        # before collection changes anything or deletes it.
        export_state = _export_state(result)
        if selftest_probe is not None:
            try:
                selftest_probe(result)
            except Exception as exc:  # the self-test records its own findings
                record["error"] = record["error"] or "selftest probe: %s: %s" % (
                    type(exc).__name__, exc)
        # Collect and clean up whatever happened, even on an interrupt.
        record["collection"] = collect.collect(result, run_dir, session_id, claude, run_env, env)
        record.update(collect.core_fields(run_dir))
        record["collected_at"] = _utc()
        _save_record(run_dir, record)
        # Always, so the run directory stays findable even without its record.
        # Its disposition is still null; the classified line follows.
        collect.append_index(record, env)
        _classify(record, run_dir, export_state, env)
    if start_error:
        raise RunError("%s (run directory %s)" % (start_error, run_dir))
    v = record["validity"]
    return RunResult(run_id, run_dir, result, session_id, record["exit_code"], timed_out,
                     list(record["collection"]["errors"]), stalled, record["disposition"],
                     validity.failed_checks(v) if v else [])


def _save_record(run_dir, record):
    try:
        _write_record(run_dir, record)
    except Exception as exc:
        record["collection"]["errors"].append("record: cannot write record.json: %s: %s"
                                              % (type(exc).__name__, exc))


def _classify(record, run_dir, export_state, env):
    """Decide the run's disposition (rig/validity.py, #29), write it into
    ``record.json`` and append the run's second ``runs/index.jsonl`` line.
    A classifier failure is a collection error: the disposition stays null
    and no second line is appended."""
    try:
        record["validity"], record["disposition"] = validity.classify(
            record, run_dir, export_state, env)
    except Exception as exc:
        record["collection"]["errors"].append("validity: %s: %s" % (type(exc).__name__, exc))
        _save_record(run_dir, record)
        return
    _save_record(run_dir, record)
    collect.append_index(record, env)
