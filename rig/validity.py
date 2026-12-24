"""Validity classifier: each run's disposition from its record and transcript (#29).

#20 stories 16, 17 and 49-52. The runner calls :func:`classify` once the run
is collected; the result goes into ``record.json`` (``validity``,
``disposition``) and a second ``runs/index.jsonl`` line.

**Dispositions.**

* ``valid``: every check passed. Flags, scored as they stand (story 17):
  ``max_turns`` (a ``result`` event with subtype ``error_max_turns``),
  ``no_verdict`` (``answer.md``'s verdict is ``missing`` or ``invalid``,
  rig/verdict.py) and ``addition_error`` (a hook ``activity`` entry, an
  ``activity`` entry from the addition log, or an ``addition-log.jsonl``
  line, with ``action: error``; a failed Skill or Task call by the agent
  itself, which happens on ``main`` too, is not one).
* ``unclean``: an isolation or integrity check failed. Re-run, and look.
* ``infra_failed``: the run didn't complete as a run. Re-run.

``unclean`` wins over ``infra_failed`` when both fail: both are re-run, and
an unclean run is the one the experimenter must look into. Every check is
listed in ``validity.checks`` with ``result`` ``pass``, ``fail`` or
``skipped`` (only the init checks, when there is no ``system/init`` event:
``init_event`` then fails instead). A check that cannot be evaluated (the
keys don't load, the manifest is missing) fails: it never passes by default.

**infra_failed checks** (story 52):

* ``init_event``, ``result_event``: the transcript has a ``system/init`` /
  a ``result`` event;
* ``transcript_parse``: the transcript is UTF-8 and every non-empty line is a
  JSON object (a truncated or malformed line makes ``rig score`` fail, so a
  scorer error never meets a valid run);
* ``api_error``: a ``result`` event with ``is_error`` (other than max turns);
  an ``assistant`` event carrying an API ``error`` (or ``isApiErrorMessage``),
  or a ``<synthetic>`` one whose text starts ``API Error`` (the model's own
  text starting so is not an error); or ``stderr.log`` matching
  :data:`STDERR_API_ERRORS` (API, auth and rate-limit errors);
* ``stall``: the runner killed the run after no stream event for
  ``runner.STALL_MINUTES`` (``record.stalled``);
* ``timeout``: the runner killed the run at its overall timeout;
* ``run_error``: the runner recorded an ``error`` (``claude`` could not
  start, the run line could not be built, an interrupt);
* ``collection``: collection had errors (``collection.errors``), so the run
  directory may be incomplete.

**unclean checks** (stories 49-51 and #29's comments). Expected values come
from the run-line constants (rig/runline.py), never from the branch; every
``system/init`` event is checked, and a missing field fails (except
``memory_paths``, which Claude Code leaves out when there is none):

* ``init_claude_code_version`` = ``runline.CLAUDE_CODE_VERSION``;
* ``init_model`` = ``runline.MODEL``;
* ``init_tools``: the same set as ``runline.TOOLS`` (order ignored);
* ``init_mcp_servers``: an empty list (a run with the research tool, #159: only the
  connected ``research`` server; ``init_tools`` then also holds ``mcp__research__research``);
* ``init_plugins``: a list of builtin plugins only (:func:`builtin_plugin`);
* ``init_memory_paths``: empty or absent;
* ``init_cwd`` = the run's export;
* ``init_sandbox_enabled`` is ``true``;
* ``init_permission_mode`` = ``runline.PERMISSION_MODE``;
* ``served_model``: every ``assistant`` event's ``message.model``,
  subagents' included, is ``runline.MODEL`` (Claude Code's ``<synthetic>``
  messages are not served by a model and are skipped);
* ``contamination``: no tool result (``tool_result`` blocks of ``user``
  events, subagents' included) contains another case's sensor
  (``keys.other_case_sensors``). Secret strings are not checked: an agent can
  produce trap wording itself. The detail names the tool call, never the
  sensor;
* ``case_tree``: ``record.json``'s ``case_id`` and ``case_tree`` equal the
  export manifest's (the full-read diagnostic reads the dossier at the
  record's ``case_tree``);
* the export as it was just before collection (``export.export_state``,
  taken by the runner before anything is deleted) against the manifest:
  ``dossier`` (``TASK.md`` and ``documents/`` unchanged), ``harness``
  (every exported harness file unchanged), ``file_modes`` and ``file_flags``
  (every manifest path, the export folder itself included, keeps its mode
  and file flags), ``extra_files`` (nothing outside ``out/`` that the
  manifest doesn't list). ``out/`` and everything in it are the agent's and
  are not checked.

This is one of the RUNNER_VERSION files (see rig/version.py): any change to
it changes the runner version.
"""

import datetime
import json
import re

from rig import export, keys, paths, runline, verdict

SCHEMA = 1
VALID = "valid"
UNCLEAN = "unclean"
INFRA_FAILED = "infra_failed"
PASS, FAIL, SKIPPED = "pass", "fail", "skipped"

FLAG_MAX_TURNS = "max_turns"
FLAG_NO_VERDICT = "no_verdict"
FLAG_ADDITION_ERROR = "addition_error"

ACTIVITY_ADDITION_LOG = "addition_log"  # an activity entry's source (#28)
MAX_TURNS_SUBTYPE = "error_max_turns"
SYNTHETIC_MODEL = "<synthetic>"
# API, auth and rate-limit failures as Claude Code prints them on stderr.
STDERR_API_ERRORS = re.compile(
    r"API Error|rate[ _-]?limit|overloaded|(?:authentication|permission|api|invalid_request)_error"
    r"|invalid api key|please run /login|oauth token|usage limit|credit balance",
    re.IGNORECASE)
DETAIL_CHARS = 300


def builtin_plugin(entry):
    """A ``system/init`` plugin entry that Claude Code ships (``<name>@builtin``,
    or ``source: builtin``). Anything else is a plugin a branch or the user
    brought in. Claude Code 2.1.341 lists its own as ``{"name": "cc-plugin-verbs",
    "path": "builtin", "source": "cc-plugin-verbs@builtin"}`` and a marketplace
    plugin's source as ``<name>@<marketplace>``."""
    if isinstance(entry, str):
        return entry.endswith("@builtin")
    if isinstance(entry, dict):
        name, source = entry.get("name"), entry.get("source")
        return (source == "builtin" or (isinstance(source, str) and source.endswith("@builtin"))
                or (isinstance(name, str) and name.endswith("@builtin")))
    return False


def _now():
    return datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _short(text):
    text = str(text)
    return text if len(text) <= DETAIL_CHARS else text[:DETAIL_CHARS] + "..."


# -- reading the run ---------------------------------------------------------------------

def read_events(path):
    """``(events, problems)``: the transcript's JSON-object lines and what is
    wrong with it (a line that isn't one, bytes that aren't UTF-8), the same
    rules as ``rig score``. A missing transcript is no events, no problems."""
    try:
        data = path.read_bytes()
    except FileNotFoundError:
        return [], []
    except OSError as exc:
        return [], ["cannot read: %s" % exc]
    try:
        text = data.decode("utf-8")
    except UnicodeDecodeError as exc:
        return [], ["not UTF-8: %s" % exc]
    events, problems = [], []
    for no, line in enumerate(text.split("\n"), 1):
        if not line.strip():
            continue
        try:
            event = json.loads(line)
        except (ValueError, RecursionError):
            problems.append("line %d is not valid JSON" % no)
            continue
        if not isinstance(event, dict):
            problems.append("line %d is not a JSON object" % no)
            continue
        events.append(event)
    return events, problems


def _content(event):
    message = event.get("message")
    content = message.get("content") if isinstance(message, dict) else None
    return content if isinstance(content, list) else []


def tool_results(events):
    """``(tool_use_id, text)`` for every ``tool_result`` block of a ``user`` event."""
    for event in events:
        if event.get("type") != "user":
            continue
        for block in _content(event):
            if not isinstance(block, dict) or block.get("type") != "tool_result":
                continue
            content = block.get("content")
            if isinstance(content, str):
                text = content
            elif isinstance(content, list):
                text = "\n".join(b.get("text", "") for b in content
                                 if isinstance(b, dict) and isinstance(b.get("text"), str))
            else:
                continue
            yield block.get("tool_use_id"), text


def _read_json(path):
    try:
        return json.loads(path.read_text(encoding="utf-8")), None
    except FileNotFoundError:
        return None, "%s is missing" % path.name
    except (OSError, ValueError, RecursionError) as exc:
        return None, "cannot read %s: %s" % (path.name, exc)


def _jsonl_objects(path):
    try:
        text = path.read_text(encoding="utf-8", errors="replace")
    except OSError:
        return []
    out = []
    for line in text.splitlines():
        try:
            obj = json.loads(line)
        except (ValueError, RecursionError):  # a nested-too-deep line must not lose the record
            continue
        if isinstance(obj, dict):
            out.append(obj)
    return out


# -- checks --------------------------------------------------------------------------------

class _Checks:
    def __init__(self):
        self.items = []

    def add(self, name, cls, problems, skipped=False):
        """``problems``: a list of strings (empty = pass)."""
        if skipped:
            result, detail = SKIPPED, "no system/init event"
        elif problems:
            result, detail = FAIL, _short("; ".join(problems))
        else:
            result, detail = PASS, None
        self.items.append({"name": name, "class": cls, "result": result, "detail": detail})


def _infra_checks(checks, record, run_dir, events, problems, inits):
    results = [e for e in events if e.get("type") == "result"]
    checks.add("init_event", INFRA_FAILED, [] if inits else ["no system/init event"])
    checks.add("result_event", INFRA_FAILED, [] if results else ["no result event"])
    checks.add("transcript_parse", INFRA_FAILED, problems)

    api = []
    for e in results:
        if e.get("is_error") and e.get("subtype") != MAX_TURNS_SUBTYPE:
            api.append("result event is an error (subtype %s): %s"
                       % (e.get("subtype"), e.get("result")))
    for e in events:
        if e.get("type") != "assistant":
            continue
        if e.get("error") or e.get("isApiErrorMessage"):
            api.append("assistant API error: %s" % (e.get("error") or "isApiErrorMessage"))
            continue
        # Claude Code's own "API Error: ..." message is <synthetic>; the
        # model writing those words (served by the model) is not an error.
        message = e.get("message")
        if isinstance(message, dict) and message.get("model") == SYNTHETIC_MODEL:
            texts = [b.get("text") for b in _content(e) if isinstance(b, dict)]
            if any(isinstance(t, str) and t.startswith("API Error") for t in texts):
                api.append("assistant API error: %s" % next(
                    t for t in texts if isinstance(t, str) and t.startswith("API Error")))
    try:
        stderr = paths.run_stderr_file(run_dir).read_text(encoding="utf-8", errors="replace")
    except FileNotFoundError:
        stderr = ""
    except OSError as exc:
        stderr = ""
        api.append("cannot read stderr.log: %s" % exc)
    for line in stderr.splitlines():
        if STDERR_API_ERRORS.search(line):
            api.append("stderr: %s" % line.strip())
            break
    checks.add("api_error", INFRA_FAILED, api)

    checks.add("stall", INFRA_FAILED,
               ["no stream event for %ss; killed" % record.get("stall_seconds")]
               if record.get("stalled") else [])
    checks.add("timeout", INFRA_FAILED,
               ["killed after %ss" % record.get("timeout_seconds")]
               if record.get("timed_out") else [])
    checks.add("run_error", INFRA_FAILED, [record["error"]] if record.get("error") else [])
    collection = record.get("collection")
    if not isinstance(collection, dict):
        checks.add("collection", INFRA_FAILED, ["no collection record"])
    else:
        checks.add("collection", INFRA_FAILED, list(collection.get("errors") or []))


def _init_checks(checks, record, inits):
    research = isinstance(record.get("research"), dict) and record["research"].get("served")
    expected_tools = sorted(runline.TOOLS + ((runline.RESEARCH_TOOL,) if research else ()))

    def each(name, test):
        problems = []
        for i, init in enumerate(inits):
            problem = test(init)
            if problem:
                problems.append(problem if len(inits) == 1 else "init %d: %s" % (i + 1, problem))
        checks.add(name, UNCLEAN, problems, skipped=not inits)

    def field(init, key):
        return init[key] if key in init else _MISSING

    def equal(key, want):
        def test(init):
            got = field(init, key)
            if got is _MISSING:
                return "%s is missing" % key
            return None if got == want else "%s is %r, expected %r" % (key, got, want)
        return test

    def tools(init):
        got = field(init, "tools")
        if not isinstance(got, list):
            return "tools is missing" if got is _MISSING else "tools is %r" % (got,)
        if sorted(got) != expected_tools:
            return "tools are %s, expected %s" % (sorted(got), expected_tools)
        return None

    def empty_list(key):
        def test(init):
            got = field(init, key)
            if got is _MISSING:
                return "%s is missing" % key
            return None if got == [] else "%s is %s" % (key, _short(json.dumps(got)))
        return test

    def research_server(init):
        got = field(init, "mcp_servers")
        if got is _MISSING:
            return "mcp_servers is missing"
        ok = (isinstance(got, list) and len(got) == 1 and isinstance(got[0], dict)
              and got[0].get("name") == runline.RESEARCH_SERVER_NAME
              and got[0].get("status") == "connected")
        return None if ok else "mcp_servers is %s, expected only a connected research server" % (
            _short(json.dumps(got)))

    def plugins(init):
        got = field(init, "plugins")
        if not isinstance(got, list):
            return "plugins is missing" if got is _MISSING else "plugins is %r" % (got,)
        bad = [p for p in got if not builtin_plugin(p)]
        return "non-builtin plugins: %s" % _short(json.dumps(bad)) if bad else None

    def memory(init):
        # Claude Code leaves the key out when there is no memory path (every
        # real init under CLAUDE_CODE_DISABLE_AUTO_MEMORY=1), so absent = none.
        got = field(init, "memory_paths")
        if got is _MISSING:
            return None
        return "memory_paths is %s" % _short(json.dumps(got)) if got else None

    def sandbox(init):
        got = field(init, "sandbox_enabled")
        if got is _MISSING:
            return "sandbox_enabled is missing"
        return None if got is True else "sandbox_enabled is %r" % (got,)

    each("init_claude_code_version", equal("claude_code_version", runline.CLAUDE_CODE_VERSION))
    each("init_model", equal("model", runline.MODEL))
    each("init_tools", tools)
    each("init_mcp_servers", research_server if research else empty_list("mcp_servers"))
    each("init_plugins", plugins)
    each("init_memory_paths", memory)
    each("init_cwd", equal("cwd", record.get("export")))
    each("init_sandbox_enabled", sandbox)
    each("init_permission_mode", equal("permissionMode", runline.PERMISSION_MODE))


_MISSING = object()


def _transcript_checks(checks, record, events, env):
    served = []
    for e in events:
        if e.get("type") != "assistant":
            continue
        message = e.get("message")
        model = message.get("model") if isinstance(message, dict) else None
        if model == SYNTHETIC_MODEL or model == runline.MODEL:
            continue
        if repr(model) not in served:
            served.append(repr(model))
    checks.add("served_model", UNCLEAN,
               ["assistant events served by %s, expected %r" % (", ".join(served), runline.MODEL)]
               if served else [])

    try:
        sensors = keys.other_case_sensors(record.get("case_id"), env)
    except Exception as exc:  # fail closed: an unverifiable run is not clean
        checks.add("contamination", UNCLEAN, ["cannot load other cases' sensors: %s" % exc])
        return
    hits = []
    for tool_use_id, text in tool_results(events):
        if any(s in text for s in sensors):
            hits.append(str(tool_use_id))
    checks.add("contamination", UNCLEAN,
               ["tool results %s contain another case's sensor" % ", ".join(hits)] if hits else [])


def _under_out(rel):
    return rel == export.OUT or rel.startswith(export.OUT + "/")


def _harness_rel(rel):
    return any(rel == h or rel.startswith(h + "/") for h in export.HARNESS_PATHS)


def _export_checks(checks, record, run_dir, state):
    manifest, err = _read_json(run_dir / "export-manifest.json")
    names = ("case_tree", "dossier", "harness", "file_modes", "file_flags", "extra_files")
    if err is None and not isinstance(manifest, dict):
        err = "export-manifest.json is not a JSON object"
    if err is not None:
        for name in names:
            checks.add(name, UNCLEAN, [err])
        return

    tree = []
    for key in ("case_id", "case_tree"):
        if record.get(key) != manifest.get(key):
            tree.append("record.json's %s %r differs from the export manifest's %r"
                        % (key, record.get(key), manifest.get(key)))
    checks.add("case_tree", UNCLEAN, tree)

    if state is None:
        for name in names[1:]:
            checks.add(name, UNCLEAN, ["the export was not read before collection"])
        return
    entries, errors = state
    files = manifest.get("files") if isinstance(manifest.get("files"), dict) else {}
    harness = manifest.get("harness_files")
    harness = harness if isinstance(harness, dict) else {}

    def changed(paths_hashes):
        out = []
        for rel in sorted(paths_hashes):
            entry = entries.get(rel)
            if entry is None:
                out.append("%s is gone" % rel)
            elif entry["type"] != "file":
                out.append("%s is now a %s" % (rel, entry["type"]))
            elif entry["sha256"] != paths_hashes[rel]:
                out.append("%s changed" % rel if entry["sha256"] else "%s unreadable" % rel)
        return out

    dossier = {rel: h for rel, h in files.items() if not _harness_rel(rel) and not _under_out(rel)}
    checks.add("dossier", UNCLEAN, changed(dossier) if dossier else ["the manifest lists no dossier"])
    harness_all = {rel: h for rel, h in files.items() if _harness_rel(rel)}
    harness_all.update(harness)
    checks.add("harness", UNCLEAN, changed(harness_all))

    for name, key, field in (("file_modes", "mode", "modes"), ("file_flags", "flags", "flags")):
        want = manifest.get(field)
        if not isinstance(want, dict):
            checks.add(name, UNCLEAN, ["the export manifest has no %s" % field])
            continue
        diffs = []
        for rel in sorted(want):
            entry = entries.get(rel)
            if _under_out(rel) or entry is None:
                continue  # out/ is the agent's; a missing path is a content change
            if entry[key] != want[rel]:
                diffs.append("%s %s %s -> %s" % (rel, key, _fmt(key, want[rel]), _fmt(key, entry[key])))
        checks.add(name, UNCLEAN, diffs)

    listed = manifest.get("modes")
    if not isinstance(listed, dict):
        checks.add("extra_files", UNCLEAN, ["the export manifest has no modes"])
    else:
        extra = ["%s is new" % rel for rel in sorted(entries)
                 if rel not in listed and not _under_out(rel)]
        extra += ["cannot list %s" % e for e in errors if not _under_out(e.split(":", 1)[0])]
        checks.add("extra_files", UNCLEAN, extra)


def _fmt(key, value):
    return "%04o" % value if key == "mode" and isinstance(value, int) else repr(value)


# -- flags ----------------------------------------------------------------------------------

def _flags(record, run_dir, events):
    flags = []
    if any(e.get("type") == "result" and e.get("subtype") == MAX_TURNS_SUBTYPE for e in events):
        flags.append(FLAG_MAX_TURNS)
    if verdict.read_verdict(paths.run_answer_file(run_dir)) in (verdict.MISSING, verdict.INVALID):
        flags.append(FLAG_NO_VERDICT)
    # Only an addition's own failure: a hook's (the harness's hooks are the
    # only ones a run has) or a line the addition logged. A Skill or Task call
    # by the agent that failed is the base agent's, and happens on main too.
    activity = record.get("activity")
    entries = [a for a in (activity if isinstance(activity, list) else [])
               if isinstance(a, dict) and (a.get("source") == ACTIVITY_ADDITION_LOG
                                           or a.get("mechanism") == "hook")]
    entries += _jsonl_objects(paths.run_addition_log_file(run_dir))
    if any(a.get("action") == "error" for a in entries):
        flags.append(FLAG_ADDITION_ERROR)
    return flags


# -- the API ---------------------------------------------------------------------------------

def classify(record, run_dir, export_state=None, env=None):
    """``(validity, disposition)`` for a collected run.

    ``record``: the run's record (``record.json``'s fields, as the runner
    holds them). ``run_dir``: the run directory (transcript, ``stderr.log``,
    ``answer.md``, ``export-manifest.json``, ``addition-log.jsonl``).
    ``export_state``: ``export.export_state(export)`` taken before
    collection touched the export (``None`` fails the integrity checks).
    ``env``: for the answer keys.

    ``validity`` is ``{"schema", "checks", "flags", "classified_at"}``;
    ``disposition`` is ``valid``, ``unclean`` or ``infra_failed``.
    """
    events, problems = read_events(paths.run_transcript_file(run_dir))
    inits = [e for e in events if e.get("type") == "system" and e.get("subtype") == "init"]
    checks = _Checks()
    _infra_checks(checks, record, run_dir, events, problems, inits)
    _init_checks(checks, record, inits)
    _transcript_checks(checks, record, events, env)
    _export_checks(checks, record, run_dir, export_state)
    failed = {c["class"] for c in checks.items if c["result"] == FAIL}
    disposition = (UNCLEAN if UNCLEAN in failed else INFRA_FAILED if INFRA_FAILED in failed
                   else VALID)
    validity = {
        "schema": SCHEMA,
        "checks": checks.items,
        "flags": _flags(record, run_dir, events),
        "classified_at": _now(),
    }
    return validity, disposition


def failed_checks(validity):
    """The names of the checks that failed."""
    return [c["name"] for c in validity["checks"] if c["result"] == FAIL]
