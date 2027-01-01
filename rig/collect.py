"""Run collection and the core run record (#27).

After ``claude`` exits (or is killed), :func:`collect` gathers everything the
run left into its run directory ``$MUNGER_PRIVATE/runs/<run_id>/`` and
cleans up, in this order:

1. ``out/answer.md`` -> ``answer.md`` (only a regular file; a symlink the
   agent left is never followed), then ``out/working.md`` -> ``working.md``
   the same way (the working ledger experiment 003's hook asks for, #121;
   ``absent`` in most runs), then ``out/postmortem.md`` -> ``postmortem.md``
   and ``out/responses.md`` -> ``responses.md`` (experiment 004's inverter
   and the main agent's responses, #160; ``absent`` otherwise), then
   ``out/paymap.md`` -> ``paymap.md`` and ``out/paychecks.md`` ->
   ``paychecks.md`` (experiment 006's incentives subagent and the main
   agent's checks, #181; ``absent`` otherwise), then ``out/valuation.md`` ->
   ``valuation.md`` (experiment 007's deterministic valuation calculator
   output; ``absent`` otherwise), then ``out/moatmap.md`` -> ``moatmap.md``
   and ``out/moatchecks.md`` -> ``moatchecks.md`` (experiment 008's moat
   subagent and the main agent's checks; ``absent`` otherwise);
2. ``ExportResult.manifest`` -> ``export-manifest.json`` (the same bytes the
   exporter wrote under the private root);
3. the persisted session -> ``session/``: ``<session_id>.jsonl`` and the
   session's folder (``subagents/``, and ``tool-results/`` if any) from
   ``paths.claude_project_dir(export)``, and anything else in that project
   folder -> ``session/project/``, copied **before** the purge;
4. ``claude purge <export> --yes`` (:func:`rig.runline.purge_argv`): deletes
   the run's project (transcripts, its entry in Claude Code's global config, history
   lines) so no later run sees it; one purge at a time (a lock file under the
   private root), as each rewrites the shared global config. Docs: code.claude.com/docs/en/claude-directory
   ("Clear local data") and /cli-reference: ``claude purge [path]`` deletes one
   project's local state, ``-y``/``--yes`` skips the confirmation, and it exits
   1 if no state matches the path. There is no per-session purge; each run has
   its own project (the export path), so purging the project purges the run;
5. ``<export root>/<hex>.addition-log.jsonl`` -> ``addition-log.jsonl``
   (``export.remove_export`` deletes it, so this comes first);
6. ``export.remove_export``, which clears user file flags (e.g. an immutable
   ``out/answer.md``) before deleting. Skipped (an error) if the answer, the
   working ledger, the postmortem, the responses, the pay map, the paychecks,
   the valuation report, the moat map, the moatchecks or the addition log
   could not be copied, as the export holds the only copy.

Every other step is attempted even if an earlier one failed. A failure is never
silent: it is listed in ``record.json``'s ``collection.errors`` and the
runner exits 1 naming it.

Then :func:`core_fields` fills the record from the transcript (Claude Code
version, the verbatim ``system/init`` event, the served models) and
:func:`append_index` appends one summary line to ``runs/index.jsonl``.

**No scores** are ever written here: the scorer recomputes them from the
transcript every time (#20).

This is one of the RUNNER_VERSION files (see rig/version.py): any change to
it changes the runner version.
"""

import fcntl
import hashlib
import json
import os
import shutil
import stat
import subprocess

from rig import export, paths, runline, telemetry

PURGE_TIMEOUT_SECONDS = 300
# Under the private root: serialises purges across parallel runs (see _purge).
PURGE_LOCK = "purge.lock"
SESSION_DIR = "session"
# In session/: the rest of the project folder (anything but the session's own
# transcript and folder), which the purge would otherwise lose.
PROJECT_REST = "project"
EXPORT_MANIFEST = "export-manifest.json"
# The pathspec the harness hash is taken over (#8): the files export.py exports.
HARNESS_PATHSPEC = export.HARNESS_PATHS
# Fields of a runs/index.jsonl line, in order (#27).
# Plus ``collection_ok``: true if collection (and writing record.json) had no errors.
INDEX_FIELDS = ("run_id", "experiment", "arm", "run_number", "replaces_run_id",
                "replaces_reason",
                "case_id", "case_tree", "case_set_version", "branch", "harness_commit",
                "harness_hash", "runner_version", "requested_model", "requested_effort",
                "claude_code_version", "exit_code", "timed_out", "disposition",
                "selftest_bypassed", "selftest_probe")


class CollectError(Exception):
    """A pre-run record field could not be computed."""


# -- record fields -------------------------------------------------------------------------

def harness_hash(repo, commit, env=None):
    """sha256 of ``git ls-tree -r <commit> -- .claude CLAUDE.md AGENTS.md`` (#8, #20).

    Part of the reuse key (#42), so it must not depend on the user's git
    config: ``core.quotePath`` (how a non-ASCII path is printed) is pinned to
    git's default, and paths are printed from the repo root (the cwd)."""
    res = subprocess.run(["git", "-c", "core.quotePath=true", "ls-tree", "-r", commit, "--"]
                         + list(HARNESS_PATHSPEC),
                         cwd=str(repo), capture_output=True, stdin=subprocess.DEVNULL,
                         env=None if env is None else dict(env))
    if res.returncode != 0:
        raise CollectError("git ls-tree %s failed: %s"
                           % (commit, res.stderr.decode("utf-8", "replace").strip()))
    return hashlib.sha256(res.stdout).hexdigest()


def read_transcript(path):
    """``(system_init, served_models, unparsed_lines)`` from a stream-json transcript.

    ``system_init`` is the first ``type: system, subtype: init`` event,
    verbatim (or None); ``served_models`` every distinct ``message.model`` of
    an ``assistant`` event, subagents' included, in order of first
    appearance; ``unparsed_lines`` counts non-empty lines that are not a JSON
    object (e.g. a line cut by a kill).
    """
    init, models, bad = None, [], 0
    try:
        fh = open(str(path), "rb")
    except FileNotFoundError:
        return None, [], 0
    with fh:
        for raw in fh:
            if not raw.strip():
                continue
            try:
                event = json.loads(raw.decode("utf-8"))
            except (UnicodeDecodeError, ValueError, RecursionError):
                # RecursionError: a line nested too deep to parse; never lose the record.
                bad += 1
                continue
            if not isinstance(event, dict):
                bad += 1
                continue
            if init is None and event.get("type") == "system" and event.get("subtype") == "init":
                init = event
            elif event.get("type") == "assistant":
                message = event.get("message")
                model = message.get("model") if isinstance(message, dict) else None
                if isinstance(model, str) and model not in models:
                    models.append(model)
    return init, models, bad


def core_fields(run_dir):
    """The fields read from the run's transcript (and, for ``telemetry`` and
    ``activity``, its session copy and addition log: rig/telemetry.py, #28)."""
    init, models, bad = read_transcript(paths.run_transcript_file(run_dir))
    version = init.get("claude_code_version") if isinstance(init, dict) else None
    tel, activity = telemetry.parse(run_dir)
    return {
        "system_init": init,
        "claude_code_version": version if isinstance(version, str) else None,
        "served_models": models,
        "transcript_unparsed_lines": bad,
        "telemetry": tel,
        "activity": activity,
    }


def index_line(record):
    line = {k: record.get(k) for k in INDEX_FIELDS}
    collection = record.get("collection")
    line["collection_ok"] = isinstance(collection, dict) and not collection.get("errors")
    return line


def append_index(record, env=None):
    """Append one summary line for ``record`` to ``runs/index.jsonl`` (locked)."""
    index = paths.runs_index(env)
    index.parent.mkdir(parents=True, exist_ok=True)
    line = json.dumps(index_line(record), sort_keys=True) + "\n"
    with open(str(index), "a", encoding="utf-8") as fh:
        fcntl.flock(fh, fcntl.LOCK_EX)
        fh.write(line)
        fh.flush()
        os.fsync(fh.fileno())


# -- collection steps ------------------------------------------------------------------------

def _copy_regular(src, dst):
    """Copy ``src`` to ``dst`` if it is a regular file, never following a symlink.
    Returns ``"copied"``, ``"absent"`` or ``"not a regular file"``."""
    try:
        st = os.lstat(str(src))
    except FileNotFoundError:
        return "absent"
    if not stat.S_ISREG(st.st_mode):
        return "not a regular file"
    if not st.st_mode & stat.S_IRUSR:
        # The agent may chmod its own out/answer.md (0o000, perhaps then
        # immutable); it is ours to read.
        export.clear_user_flags(str(src))
        os.chmod(str(src), stat.S_IMODE(st.st_mode) | stat.S_IRUSR,
                 **({"follow_symlinks": False} if os.chmod in os.supports_follow_symlinks else {}))
    fd = os.open(str(src), os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0))
    with os.fdopen(fd, "rb") as fin, open(str(dst), "wb") as fout:
        shutil.copyfileobj(fin, fout)
    return "copied"


def _out_dir(exp):
    """The export's ``out/`` folder, made searchable, or a status string if it
    is absent or not a real folder."""
    out = exp / export.OUT
    try:
        st = os.lstat(str(out))
    except FileNotFoundError:
        return "absent"
    if not stat.S_ISDIR(st.st_mode):
        # The agent swapped out/ for a symlink (or a file): never follow it,
        # e.g. to a parallel run's out/ that the agent itself cannot read.
        return "not a regular file"
    if not st.st_mode & stat.S_IXUSR:
        # The agent may `chmod 0 out` (perhaps then make it immutable); the
        # answer inside is still ours to collect.
        export.clear_user_flags(str(out))
        os.chmod(str(out), stat.S_IMODE(st.st_mode) | stat.S_IXUSR,
                 **({"follow_symlinks": False} if os.chmod in os.supports_follow_symlinks else {}))
    return out


def _copy_answer(exp, run_dir):
    out = _out_dir(exp)
    if isinstance(out, str):
        return out
    return _copy_regular(out / "answer.md", paths.run_answer_file(run_dir))


def _copy_working(exp, run_dir):
    """``out/working.md``: the working ledger a harness addition may ask for (#121)."""
    out = _out_dir(exp)
    if isinstance(out, str):
        return out
    return _copy_regular(out / "working.md", paths.run_working_file(run_dir))


def _copy_postmortem(exp, run_dir):
    """``out/postmortem.md``: the inverter's failure modes (#160)."""
    out = _out_dir(exp)
    if isinstance(out, str):
        return out
    return _copy_regular(out / "postmortem.md", paths.run_postmortem_file(run_dir))


def _copy_responses(exp, run_dir):
    """``out/responses.md``: the main agent's response to each failure mode (#160)."""
    out = _out_dir(exp)
    if isinstance(out, str):
        return out
    return _copy_regular(out / "responses.md", paths.run_responses_file(run_dir))


def _copy_paymap(exp, run_dir):
    """``out/paymap.md``: the incentives subagent's pay map (#181)."""
    out = _out_dir(exp)
    if isinstance(out, str):
        return out
    return _copy_regular(out / "paymap.md", paths.run_paymap_file(run_dir))


def _copy_paychecks(exp, run_dir):
    """``out/paychecks.md``: the main agent's check of each pay-map item (#181)."""
    out = _out_dir(exp)
    if isinstance(out, str):
        return out
    return _copy_regular(out / "paychecks.md", paths.run_paychecks_file(run_dir))


def _copy_valuation(exp, run_dir):
    """``out/valuation.md``: the valuation calculator's output (experiment 007)."""
    out = _out_dir(exp)
    if isinstance(out, str):
        return out
    return _copy_regular(out / "valuation.md", paths.run_valuation_file(run_dir))


def _copy_moatmap(exp, run_dir):
    """``out/moatmap.md``: the moat subagent's moat map (experiment 008)."""
    out = _out_dir(exp)
    if isinstance(out, str):
        return out
    return _copy_regular(out / "moatmap.md", paths.run_moatmap_file(run_dir))


def _copy_moatchecks(exp, run_dir):
    """``out/moatchecks.md``: the main agent's check of each moat-map item (experiment 008)."""
    out = _out_dir(exp)
    if isinstance(out, str):
        return out
    return _copy_regular(out / "moatchecks.md", paths.run_moatchecks_file(run_dir))


def _write_manifest(result, run_dir):
    data = json.dumps(result.manifest, indent=2, sort_keys=True) + "\n"
    (run_dir / EXPORT_MANIFEST).write_text(data, encoding="utf-8")
    return True


def _copy_session(exp, session_id, run_dir, env):
    """Copy the run's whole project folder into ``session/``, as the purge
    deletes all of it: ``<session>.jsonl`` -> ``session/<session>.jsonl``, the
    session folder's contents (``subagents/``, ...) -> ``session/``, and
    anything else (a set-aside transcript, ``memory/``) ->
    ``session/project/``, as it was. Returns the copied files (relative to
    ``session/``) and what the project folder held."""
    project = paths.claude_project_dir(exp, env)
    dest = run_dir / SESSION_DIR
    dest.mkdir(exist_ok=True)
    entries = sorted(os.listdir(str(project))) if project.is_dir() else []
    main = project / (session_id + ".jsonl")
    _copy_regular(main, dest / main.name)
    folder = project / session_id
    if folder.is_dir() and not folder.is_symlink():
        for name in sorted(os.listdir(str(folder))):
            _copy_entry(folder / name, dest / name)
    rest = [name for name in entries if name not in (main.name, session_id)]
    if rest:
        (dest / PROJECT_REST).mkdir()
        for name in rest:
            _copy_entry(project / name, dest / PROJECT_REST / name)
    copied = []
    for root, _dirs, files in os.walk(str(dest)):
        for f in files:
            copied.append(os.path.relpath(os.path.join(root, f), str(dest)))
    return {"project_dir": str(project), "project_entries": entries, "files": sorted(copied)}


def _copy_entry(src, dst):
    """Copy a file, folder or symlink (as a symlink, never followed)."""
    if src.is_symlink():
        os.symlink(os.readlink(str(src)), str(dst))
    elif src.is_dir():
        shutil.copytree(str(src), str(dst), symlinks=True)
    elif src.is_file():
        shutil.copy2(str(src), str(dst))


def _purge(claude, exp, run_env, env):
    """``claude purge <export> --yes``; an error unless the project folder is gone."""
    project = paths.claude_project_dir(exp, env)
    existed = project.exists()
    argv = runline.purge_argv(str(exp), claude=claude)
    info = {"argv": argv, "exit_code": None, "output": ""}
    try:
        # One purge at a time: each rewrites Claude Code's shared global config and
        # history.jsonl (read, filter, write back), and up to 3 runs go in
        # parallel (#20), so two at once could undo one another's edits.
        with open(str(paths.private_root(env) / PURGE_LOCK), "a") as lock:
            fcntl.flock(lock, fcntl.LOCK_EX)
            res = subprocess.run(argv, cwd="/", env=run_env, stdin=subprocess.DEVNULL,
                                 capture_output=True, text=True, timeout=PURGE_TIMEOUT_SECONDS)
    except (OSError, subprocess.TimeoutExpired) as exc:
        return info, "claude purge failed to run: %s" % exc
    info["exit_code"] = res.returncode
    info["output"] = (res.stdout + res.stderr)[-4000:]
    if project.exists():
        return info, ("claude purge exited %d and left the run's project folder %s"
                      % (res.returncode, project))
    if res.returncode != 0 and existed:
        return info, "claude purge exited %d" % res.returncode
    return info, None


def _copy_addition_log(exp, run_dir):
    return _copy_regular(paths.export_addition_log_file(exp), paths.run_addition_log_file(run_dir))


def collect(result, run_dir, session_id, claude, run_env, env=None):
    """Collect the run into ``run_dir`` and clean up (steps in the module docstring).

    Returns the record's ``collection`` object: what each step did and
    ``errors``, one message per failed step (empty if all went well).
    """
    exp = result.path
    out = {"answer": None, "working": None, "postmortem": None, "responses": None,
           "paymap": None, "paychecks": None, "valuation": None,
           "moatmap": None, "moatchecks": None,
           "export_manifest": False, "session": None, "purge": None,
           "addition_log": None, "export_removed": False, "errors": []}

    def step(name, fn):
        try:
            return fn()
        except Exception as exc:  # recorded and reported, never swallowed
            out["errors"].append("%s: %s: %s" % (name, type(exc).__name__, exc))
            return None

    out["answer"] = step("answer", lambda: _copy_answer(exp, run_dir))
    out["working"] = step("working", lambda: _copy_working(exp, run_dir))
    out["postmortem"] = step("postmortem", lambda: _copy_postmortem(exp, run_dir))
    out["responses"] = step("responses", lambda: _copy_responses(exp, run_dir))
    out["paymap"] = step("paymap", lambda: _copy_paymap(exp, run_dir))
    out["paychecks"] = step("paychecks", lambda: _copy_paychecks(exp, run_dir))
    out["valuation"] = step("valuation", lambda: _copy_valuation(exp, run_dir))
    out["moatmap"] = step("moatmap", lambda: _copy_moatmap(exp, run_dir))
    out["moatchecks"] = step("moatchecks", lambda: _copy_moatchecks(exp, run_dir))
    out["export_manifest"] = bool(step("export_manifest", lambda: _write_manifest(result, run_dir)))
    out["session"] = step("session", lambda: _copy_session(exp, session_id, run_dir, env))
    if out["session"] is not None:
        # Purge only once the session is safely copied.
        purge = step("purge", lambda: _purge(claude, exp, run_env, env))
        if purge is not None:
            out["purge"], err = purge
            if err:
                out["errors"].append("purge: %s" % err)
    else:
        out["errors"].append("purge: skipped, the session was not copied")
    out["addition_log"] = step("addition_log", lambda: _copy_addition_log(exp, run_dir))
    if out["answer"] is None:
        # The export holds the only copy of out/answer.md.
        out["errors"].append("export_removed: skipped, the answer was not copied")
    elif out["working"] is None:
        out["errors"].append("export_removed: skipped, the working ledger was not copied")
    elif out["postmortem"] is None:
        out["errors"].append("export_removed: skipped, the postmortem was not copied")
    elif out["responses"] is None:
        out["errors"].append("export_removed: skipped, the responses file was not copied")
    elif out["paymap"] is None:
        out["errors"].append("export_removed: skipped, the pay map was not copied")
    elif out["paychecks"] is None:
        out["errors"].append("export_removed: skipped, the paychecks file was not copied")
    elif out["valuation"] is None:
        out["errors"].append("export_removed: skipped, the valuation report was not copied")
    elif out["moatmap"] is None:
        out["errors"].append("export_removed: skipped, the moat map was not copied")
    elif out["moatchecks"] is None:
        out["errors"].append("export_removed: skipped, the moatchecks file was not copied")
    elif out["addition_log"] is None:
        out["errors"].append("export_removed: skipped, the addition log was not copied")
    else:
        step("export_removed", lambda: export.remove_export(result, env))
        gone = not os.path.lexists(str(exp)) and not os.path.lexists(str(result.manifest_path))
        if not gone and not any(e.startswith("export_removed") for e in out["errors"]):
            out["errors"].append("export_removed: %s is still there" % exp)
        out["export_removed"] = gone
    return out
