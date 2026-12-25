"""Cost and addition activity: the final stage's diagnostics (#50; #20 stories
27 and 73).

``final.compute`` calls :func:`compute` with its result; the stage then
publishes :func:`render` (RESULT.md's ``cost-activity`` section) and
:func:`public` (``results.public.json``'s ``cost_activity``), and keeps
:func:`private` in ``results.json``. Nothing here knows which addition a
branch carries: it reads the run records' ``telemetry`` and ``activity``
(rig/telemetry.py), the transcripts and the answer keys.

**Which runs.** Cost, tokens, turns and the activity counts are over the main
runs only (run numbers 1..``runs_per_case`` of every case, reused baseline
runs included), so both arms are counted over the same cases and run
numbers. The zero-firings check reads every scored run (confirmation runs
too).

**Cost per run** (from ``record.json``'s ``telemetry``): ``cost_usd`` (the
last result's ``total_cost_usd``; ``null`` without a result event), ``turns``,
and the four token counts summed over ``models`` (subagents included). Per
arm: the total, mean and median of each over the runs that have it, and
``runs_without_cost``. ``served_effort`` per arm: every distinct effort the
runs' sessions show.

**Firings** per arm: the activity entries counted by ``mechanism``,
``event``, ``action`` and ``source`` (``stream`` or ``addition_log``, kept
apart because a hook's firing and the line it logged describe one firing).
Skill and subagent calls are the agent's own tool calls, in both arms.

**The treatment's mechanism** (story 73) is what the treatment arm shows of
harness code running: the signature of every activity entry that is a hook
(``mechanism: hook``) or comes from the addition log, over the treatment's
scored runs. Skill and subagent calls are left out: the agent can make them
in either arm (``Skill`` and ``Task`` are in the fixed tool list), so a
baseline call is not a sign the addition ran there. **Check:** the
baseline arm's scored runs have no entry with one of those signatures, or
:func:`compute` raises :class:`CostActivityError` and the stage writes
nothing: a baseline firing means the arms were not what was pre-registered.
A treatment that shows no such entry has nothing to check; the section says
so (an addition that is only text, a skill or a subagent can't be checked
this way).

**Named hooks** (#149). A signature is ``(mechanism, event)``, or
``(mechanism, event, hook)`` for an addition-log line whose raw line names
its hook (003's grounding hook writes ``"hook": "grounding"``;
read-before-stop, kept on main since 001, writes no ``hook``).
``telemetry.parse`` drops ``hook``, so :func:`with_hook_names` reads it back
from the run's ``addition-log.jsonl``: the activity's addition-log entries
are that file's JSON-object lines in order (telemetry's own reader), matched
by position only if every line's ``mechanism`` and ``event`` agree; else the
names are unknown. The stream never names a hook. **Shared kinds** (#164): when the
treatment's logs show any named line, the ``(mechanism, event)`` of its read,
unnamed lines, of any event kind: the treatment's own hooks name themselves,
so the unnamed lines are another hook, taken as one both harnesses carry
(experiment 004's treatment adds named PreToolUse, SubagentStop and
SessionStart hooks beside main's kept unnamed Stop hook). The unnamed
signature of a shared kind (stream firings included) is left out of the
mechanism, so main's kept hook firing in the baseline is no refusal; a
baseline unnamed log line of a kind the treatment names but has no unnamed line of still refuses, as
does a baseline line whose name could not be read, and a shared kind's
stream firings beyond its unnamed log lines (a hook that fired without
logging). The named signature stays in, so a baseline line naming the
treatment's hook still refuses. Without any named line nothing changes: a
treatment that logs only unnamed lines (001) keeps today's
``(mechanism, event)`` signatures, so a baseline Stop hook still refuses.
Limits: a hook main keeps that logs nothing is not recognised as shared (the
check refuses); a treatment hook that logs unnamed lines beside named ones is
taken as shared and not checked.

**Named hooks the baseline's harness carries** (#187). A baseline that is
``main`` with an earlier experiment's named hooks (006's baseline carries
004's inverter hooks) fires them in both arms, by design. Which named hooks
are the baseline's own is read from the harness files at the two commits the
experiment records (``baseline_commit`` and the treatment's commit), never
from what an arm's logs happen to hold (:func:`shared_hooks`, ``git ls-tree``
and ``git cat-file`` on ``.claude``). A **shared script** is a Python file
under ``.claude`` that a hook ``command`` in the baseline's
``settings.json`` (or ``settings.local.json``) names by its path, whose
source has the string literal ``"hook"`` (it names its log lines), and that
the treatment's commit holds byte for byte (same blob) under the same hook
entries (event, matcher and the whole hook object). A **shared name** is a
string literal of a shared script that is a plain identifier (letters,
digits, ``_``) and that no harness file the treatment adds or changes also
carries: as a word anywhere in the file's text, whatever its type (so a
preformatted log line, a ``bytes`` literal or a shell script count), or as
a string literal of a changed ``.py`` file. A log line can only name
itself with a string its script holds, so the literals are a superset of the
script's names (every other identifier literal of the script is shared too,
which matters only if a line were to name itself so); a name the script
builds at run time is not found, and is not shared. In both arms a line
naming a shared name is set aside (``shared_named``), and so are the stream
firings of the events a shared script is wired to (``shared_stream``): the
stream never names a hook. For ``PreToolUse`` (``UNCOUNTED_EVENTS``) they
are set aside whatever their number: 004's PreToolUse hooks fire on every
tool call and log only some. For every other event the count rule holds per
baseline run: its stream firings must not exceed the run's lines naming a
shared name for that event (004's SessionStart and SubagentStop hooks log
every firing); more is a hook that fired without logging, and refuses.
Whether a script logs every firing cannot be read from the harness, so
``UNCOUNTED_EVENTS`` is a constant here: a shared hook on another event
that does not log every firing refuses. Everything else is checked as before: a named
hook only the treatment's harness carries, a hook whose script or wiring
differs between the commits, a baseline log line of a shared-stream kind
with no name or an unreadable one, and all of #149/#164's refusals. A
shared-stream kind of which the treatment also logs unnamed or unreadable
lines keeps #164's rule. If the harness cannot be read (no git, a commit
this clone lacks, a ``settings.json`` or hook script that does not parse),
nothing is shared and the check is the one above; a refusal then says why.
The harness is read only when some scored run logged a named line. Limits: a
treatment hook that fires in the baseline on PreToolUse without logging a
line is not seen; nor is a changed file that builds a shared name at run
time; a shared hook that is not a Python script named by path in
``settings.json`` is not recognised (the check refuses). Wirings the check
cannot see, each of which lets treatment-only code log under a shared name:
a second entry that reaches a shared script by a relative path or through a
wrapper; hooks in an agent's frontmatter; a hook script outside ``.claude``;
a new script that imports a shared one and logs through it.

**What the firings named** (story 27). An entry's ``items`` are matched to
the run's reports by file name (the item's last path component equal to a
key report's ``file``); other items are only counted. Per run, each report
named is taken at its first naming. Its **timing** is the entry's
``turn_index``; an addition-log line without one borrows it from the stream
entry of the same ``(mechanism, event)`` in the same place in order, if the
run has exactly as many stream entries of that kind as log lines (a hook's
firing and the line it logged); otherwise the timing is unknown.

**Read afterwards, and how.** A tool result comes *after* a firing at turn
``t`` when its call was made in a main-agent message numbered above ``t``
(a subagent's calls take the message of the ``Task`` call that started it).
The named report was **read afterwards** if its sensor is in one of those
results (the scorer's rule), and **read in full afterwards** if those
results, attributed per tool call as the full-read diagnostic does
(rig/fullread.py), cover all its content lines. **How**: the tool of the
first such result holding the sensor (``subagent`` for a subagent's results).

**Public text.** No activity ``message``, no item text and no report name is
published: reports appear only as positions (1-based, in answer-key order),
cases as opaque IDs. Event, tool and effort names are published only if they
look like identifiers (else ``other``); mechanisms, actions and sources
outside the telemetry's own values are ``other``. An event name is
published only if Claude Code itself reported it (a stream entry's event in
some scored run): an addition-log line's event is whatever the hook wrote.
A hook name is published (``hook``, only on a named signature) only if it
looks like an identifier, else ``other``; ``shared_unnamed`` (the shared
kinds) appears only when there is one, so 001's output is unchanged;
``shared_named`` and ``shared_stream`` (#187) likewise, so 004's is.
``baseline_firings`` is ``null`` when there was no mechanism to check.

Not a RUNNER_FILES module: the run path never imports it.
"""

import ast
import collections
import json
import re
import statistics
import subprocess

from rig import fullread, paths, report, score, telemetry

ARMS = ("baseline", "treatment")
SECTION = "cost-activity"
TOKEN_FIELDS = ("input_tokens", "output_tokens", "cache_read_input_tokens",
                "cache_creation_input_tokens")
COST_FIELDS = ("cost_usd", "turns") + TOKEN_FIELDS
OTHER = "other"
SUBAGENT = "subagent"
SOURCES = ("stream", "addition_log")
ACTIONS = telemetry.ACTIONS + (telemetry.NO_RESPONSE, telemetry.TOOL_ERROR)
_NAME = re.compile(r"[A-Za-z][A-Za-z0-9_-]{0,63}\Z")
_WORD = re.compile(r"[A-Za-z0-9_]+")
_PLAIN_NAME = re.compile(r"[A-Za-z][A-Za-z0-9_]{0,63}\Z")  # a name _WORD can find whole
# Shared hooks' events whose stream firings are not counted against log lines: 004's
# PreToolUse hooks fire on every tool call and log only some (#187).
UNCOUNTED_EVENTS = ("PreToolUse",)
HARNESS_DIR = ".claude"
SETTINGS_FILES = (".claude/settings.json", ".claude/settings.local.json")
HOOK_KEY = "hook"  # the addition-log key a hook names itself with


class CostActivityError(report.ReportError):
    """The stage must not produce its outputs: exit 1."""


class HarnessError(Exception):
    """The harness files at a commit can't be read."""


# -- small helpers -----------------------------------------------------------------------

def _number(x):
    return isinstance(x, (int, float)) and not isinstance(x, bool)


def _int(x):
    return isinstance(x, int) and not isinstance(x, bool)


def _name(x):
    return x if isinstance(x, str) and _NAME.match(x) else OTHER


def _known(x, allowed):
    return x if x in allowed else OTHER


def _event(x, claude_events):
    """An event name for public text: one Claude Code itself reported (a
    stream entry's event, in some scored run) that looks like an identifier.
    An addition-log line's event is whatever the hook wrote, so it is
    published only if Claude Code reported the same name."""
    return _name(x) if isinstance(x, str) and x in claude_events else OTHER


def _claude_events(activities):
    return {e["event"] for act in activities for e in act
            if e.get("source") == "stream" and isinstance(e.get("event"), str)}


# -- cost --------------------------------------------------------------------------------

def run_cost(tel):
    """``{cost_usd, turns, <token fields>}`` of one run's ``telemetry``."""
    tel = tel if isinstance(tel, dict) else {}
    models = tel.get("models") if isinstance(tel.get("models"), dict) else {}
    out = {"cost_usd": tel.get("total_cost_usd") if _number(tel.get("total_cost_usd")) else None,
           "turns": tel.get("turns") if _int(tel.get("turns")) else None}
    for f in TOKEN_FIELDS:
        out[f] = sum(m[f] for m in models.values()
                     if isinstance(m, dict) and _number(m.get(f)))
    return out


def _cost_summary(rows):
    out = collections.OrderedDict([("runs", len(rows)), ("runs_without_cost",
                                                         sum(r["cost_usd"] is None for r in rows))])
    for stat in ("total", "mean", "median"):
        out[stat] = collections.OrderedDict()
    for f in COST_FIELDS:
        values = [r[f] for r in rows if r[f] is not None]
        out["total"][f] = sum(values) if values else None
        out["mean"][f] = statistics.mean(values) if values else None
        out["median"][f] = statistics.median(values) if values else None
    return out


# -- the treatment's mechanism -------------------------------------------------------------

def signature(entry):
    """The signature of an activity entry that is harness code running (a hook,
    or an addition-log line); None for the agent's own skill and subagent
    calls. ``(mechanism, event)``, or ``(mechanism, event, hook)`` for an
    addition-log line whose raw line named its hook (``hook`` set by
    :func:`with_hook_names`)."""
    if not isinstance(entry, dict):
        return None
    mech, event = entry.get("mechanism"), entry.get("event")
    if mech != "hook" and entry.get("source") != "addition_log":
        return None
    sig = (mech if isinstance(mech, str) else None, event if isinstance(event, str) else None)
    hook = entry.get("hook")
    if entry.get("source") == "addition_log" and isinstance(hook, str):
        return sig + (hook,)
    return sig


def _sig_text(sig):
    text = "%s %s" % (sig[0] or "(no mechanism)", sig[1] or "(no event)")
    return text + (" (hook %s)" % sig[2] if len(sig) > 2 else "")


def _hook_name(value):
    """A raw line's ``hook``: None if absent or null, else a string (a
    non-string value as its JSON text, so it still names something)."""
    if value is None or isinstance(value, str):
        return value
    try:
        return json.dumps(value, sort_keys=True)
    except (TypeError, ValueError):
        return repr(value)


def with_hook_names(activity, log_path):
    """``activity`` with each addition-log entry given the ``hook`` its raw
    line in ``log_path`` (the run's ``addition-log.jsonl``) carries (None if
    the line has none). ``telemetry.parse`` drops that key; the entries are
    the file's JSON-object lines in order (telemetry's own reader), so they
    are matched by position, and only if every line's ``mechanism`` and
    ``event`` agree with its entry's. Otherwise (the file is missing or
    differs from the record) the entries are left without ``hook``: the
    name is unknown, which :func:`check_baseline` treats as possibly the
    treatment's."""
    # Only the raw log names a hook: a ``hook`` in the record itself is ignored.
    out = [{k: v for k, v in e.items() if k != "hook"} if "hook" in e else e
           for e in activity]
    logged = [i for i, e in enumerate(out) if e.get("source") == "addition_log"]
    if not logged:
        return out
    lines = [line for _n, line in telemetry._read_jsonl(log_path)[0]]
    if len(lines) != len(logged) or any(
            line.get("mechanism", "hook") != out[i].get("mechanism")
            or line.get("event") != out[i].get("event")
            for i, line in zip(logged, lines)):
        return out
    for i, line in zip(logged, lines):
        out[i] = dict(out[i], hook=_hook_name(line.get("hook")))
    return out


# -- the hooks the baseline's own harness carries (#187) ----------------------------------

def _git(repo, env, *args):
    try:
        res = subprocess.run(["git", "-c", "core.quotePath=false"] + list(args), cwd=str(repo),
                             capture_output=True, stdin=subprocess.DEVNULL,
                             env=None if env is None else dict(env))
    except OSError as exc:
        raise HarnessError("git could not be run: %s" % exc)
    if res.returncode != 0:
        raise HarnessError("git %s failed: %s" % (
            args[0], res.stderr.decode("utf-8", "replace").strip() or "exit %d" % res.returncode))
    return res.stdout


def _harness_files(repo, commit, env):
    """``{path: (blob id, bytes)}`` of the files under ``.claude`` at ``commit``."""
    if not isinstance(commit, str) or not re.match(r"[0-9a-fA-F]{7,64}\Z", commit):
        raise HarnessError("%r is not a commit id" % (commit,))
    # ``^{commit}``: a tree or blob id is not a harness commit.
    listing = _git(repo, env, "ls-tree", "-r", "-z", commit + "^{commit}", "--", HARNESS_DIR)
    out = {}
    for row in listing.decode("utf-8", "surrogateescape").split("\0"):
        if not row:
            continue
        meta, _tab, path = row.partition("\t")
        parts = meta.split()
        if len(parts) != 3 or not path:
            raise HarnessError("git ls-tree %s gave a line that can't be read" % commit)
        if parts[1] != "blob":  # a submodule: its files are not in this repository
            raise HarnessError("%s at %s is a %s, not a file" % (path, commit, parts[1]))
        out[path] = (parts[2], _git(repo, env, "cat-file", "blob", parts[2]))
    return out


def _wiring(files, commit):
    """``{path: {(event, hook entry as JSON)}}``: the harness files a hook
    ``command`` in the settings names by their path, with every entry that
    does (the event, the group's matcher and the whole hook object)."""
    out = collections.defaultdict(set)
    for settings in SETTINGS_FILES:
        if settings not in files:
            continue
        try:
            data = json.loads(files[settings][1].decode("utf-8"))
        except (ValueError, RecursionError) as exc:
            raise HarnessError("%s at %s is not JSON: %s" % (settings, commit, exc or
                                                             type(exc).__name__))
        hooks = data.get("hooks") if isinstance(data, dict) else None
        for event, groups in (hooks.items() if isinstance(hooks, dict) else ()):
            for group in (groups if isinstance(groups, list) else ()):
                entries = group.get("hooks") if isinstance(group, dict) else None
                for hook in (entries if isinstance(entries, list) else ()):
                    command = hook.get("command") if isinstance(hook, dict) else None
                    if not isinstance(command, str):
                        continue
                    entry = json.dumps({"matcher": group.get("matcher"), "hook": hook},
                                       sort_keys=True)
                    for path in files:
                        if path in command:
                            out[path].add((event, entry))
    return dict(out)


def _literals(path, data, commit):
    """Every string literal of a Python source: all a script can write as a
    ``hook`` name without building it at run time."""
    try:
        tree = ast.parse(data)
    except (SyntaxError, ValueError, RecursionError, MemoryError) as exc:
        raise HarnessError("%s at %s can't be parsed as Python: %s" % (path, commit, exc))
    return {n.value for n in ast.walk(tree)
            if isinstance(n, ast.Constant) and isinstance(n.value, str)}


def shared_hooks(repo, baseline_commit, treatment_commit, env=None):
    """The named hooks the baseline's own harness carries, read from the
    harness files at the two commits (module docstring, #187):
    ``{"names", "events", "not_shared"}``. ``names``: the hook names a line
    of either arm may carry as a hook both harnesses hold; ``events``: the
    hook events those hooks' scripts are wired to; ``not_shared``: ``{name:
    why}`` for a literal of a baseline hook script that is not in ``names``
    (for a refusal's text). Raises :class:`HarnessError` if either harness
    can't be read."""
    base = _harness_files(repo, baseline_commit, env)
    treat = _harness_files(repo, treatment_commit, env)
    base_wired, treat_wired = _wiring(base, baseline_commit), _wiring(treat, treatment_commit)
    # What the treatment adds or changes: any name it carries may be its own. Every
    # word of the file's whole text, whatever its type (a preformatted log line, a
    # bytes literal, a shell script), and a changed script's string literals too (a
    # name spelt with escapes).
    own_literals, own_words = set(), set()
    for path in sorted(treat):
        if path in base and base[path][0] == treat[path][0]:
            continue
        own_words |= set(_WORD.findall(treat[path][1].decode("utf-8", "replace")))
        if path.endswith(".py"):
            own_literals |= _literals(path, treat[path][1], treatment_commit)
    names, events, not_shared = set(), set(), {}
    for path in sorted(base_wired):
        if not path.endswith(".py"):
            continue
        literals = {x for x in _literals(path, base[path][1], baseline_commit)
                    if _PLAIN_NAME.match(x)}
        if HOOK_KEY not in literals:
            continue  # it names no log line (read-before-stop): #164's rule covers it
        if path not in treat:
            why = "%s is not in the treatment's harness" % path
        elif treat[path][0] != base[path][0]:
            why = "%s differs between the baseline's and the treatment's commit" % path
        elif treat_wired.get(path) != base_wired[path]:
            why = "%s is wired differently in the treatment's settings" % path
        else:
            why = None
            events |= {event for event, _entry in base_wired[path]}
        for name in literals:
            if why is None and (name in own_literals or name in own_words):
                not_shared.setdefault(name, "a harness file the treatment adds or changes "
                                            "also carries the name")
            elif why is None:
                names.add(name)
            else:
                not_shared.setdefault(name, why)
    for name in names:
        not_shared.pop(name, None)
    return {"names": frozenset(names), "events": frozenset(events), "not_shared": not_shared}


# -- what a run's firings named, and what was read after ----------------------------------

def firing_turns(activity):
    """The turn of each activity entry (int or None): its ``turn_index``, or
    for an addition-log line without one, the paired stream entry's."""
    turns = [e.get("turn_index") if isinstance(e, dict) and _int(e.get("turn_index")) else None
             for e in activity]
    kinds = collections.defaultdict(lambda: {"stream": [], "addition_log": []})
    for i, e in enumerate(activity):
        if isinstance(e, dict) and e.get("source") in SOURCES:
            k = (e.get("mechanism"), e.get("event"))
            try:
                kinds[k][e["source"]].append(i)
            except TypeError:  # an unhashable value written into the log
                continue
    for k, by in kinds.items():
        if len(by["stream"]) != len(by["addition_log"]):
            continue
        for s, a in zip(by["stream"], by["addition_log"]):
            if turns[a] is None:
                turns[a] = turns[s]
    return turns


def call_turns(events):
    """``{tool_use_id: main-agent message number}``: the main-agent message
    (1-based, each ``message.id`` once, as telemetry counts ``turn_index``)
    that made the call; a subagent's calls take their ``Task`` call's."""
    main, seen, out = 0, set(), {}
    for ev in events:
        if not isinstance(ev, dict) or ev.get("type") != "assistant":
            continue
        msg = ev.get("message")
        if not isinstance(msg, dict):
            continue
        parent = ev.get("parent_tool_use_id")
        mid = msg.get("id")
        if parent is None and isinstance(mid, str) and mid not in seen:
            seen.add(mid)
            main += 1
        content = msg.get("content") if isinstance(msg.get("content"), list) else []
        for block in content:
            if (isinstance(block, dict) and block.get("type") == "tool_use"
                    and isinstance(block.get("id"), str) and block["id"] not in out):
                out[block["id"]] = main if parent is None else out.get(parent)
    return out


def _report_of(item, files):
    if not isinstance(item, str):
        return None
    base = item.replace("\\", "/").rstrip("/").rsplit("/", 1)[-1]
    return base if base in files else None


def _how(result):
    name = telemetry.TOOL_ALIASES.get(result.tool_name, result.tool_name)
    if result.parent_tool_use_id is not None or name == telemetry.SUBAGENT_TOOL:
        return SUBAGENT
    return name if isinstance(name, str) else OTHER


def named_reports(activity, key, events=None, dossier=None):
    """What one run's activity named, and whether each named report was read
    afterwards.

    ``activity``: the record's list; ``key``: the case's answer key;
    ``events`` (parsed transcript) and ``dossier`` (``[(file, text)]``) are
    callables returning them, called only if a report was named with a known
    timing. Returns ``{"firings_naming_items", "items", "report_items",
    "other_items", "reports": [{file, position, turn, read_after,
    full_read_after, how}]}`` (``read_after``, ``full_read_after`` and
    ``how`` are None when the timing is unknown)."""
    files = [r["file"] for r in key["reports"]]
    turns = firing_turns(activity)
    out = {"firings_naming_items": 0, "items": 0, "report_items": 0, "other_items": 0,
           "reports": []}
    first = collections.OrderedDict()
    for entry, turn in zip(activity, turns):
        items = entry.get("items") if isinstance(entry, dict) else None
        if not isinstance(items, list) or not items:
            continue
        out["firings_naming_items"] += 1
        for item in items:
            out["items"] += 1
            f = _report_of(item, files)
            if f is None:
                out["other_items"] += 1
                continue
            out["report_items"] += 1
            first.setdefault(f, turn)
    if not first:
        return out
    known = [t for t in first.values() if t is not None]
    results = turns_of = texts = None
    if known:
        evs = events()
        results, turns_of = score.tool_results(evs), call_turns(evs)
        texts = dict(dossier())
    sensors = {r["file"]: r["sensor"] for r in key["reports"]}
    for f, turn in first.items():
        row = collections.OrderedDict([("file", f), ("position", files.index(f) + 1),
                                       ("turn", turn), ("read_after", None),
                                       ("full_read_after", None), ("how", None)])
        out["reports"].append(row)
        if turn is None:
            continue
        after = [r for r in results
                 if turns_of.get(r.tool_use_id) is not None and turns_of[r.tool_use_id] > turn]
        hits = [r for r in after if sensors[f] in r.text]
        row["read_after"] = bool(hits)
        row["how"] = _how(hits[0]) if hits else None
        want = fullread.content_lines(texts[f])
        seen = collections.Counter()
        for r, a in zip(after, fullread.attribute(after, [(g, texts[g]) for g in files])):
            if a.report == f:
                seen.update(fullread.result_lines(r))
        total = sum(want.values())
        row["full_read_after"] = bool(total) and sum(
            min(k, seen[line]) for line, k in want.items()) == total
    return out


# -- the stage's computation ----------------------------------------------------------------

def _record_parts(rid, record, env):
    """``(telemetry, activity)`` of a run: the record's, or re-parsed from the
    run directory if the record lacks them."""
    tel, act = record.get("telemetry"), record.get("activity")
    if not isinstance(tel, dict) or not isinstance(act, list):
        try:
            parsed = telemetry.parse(paths.run_dir(rid, env))
        except (OSError, ValueError) as exc:
            raise CostActivityError("run %s has no telemetry or activity in its record, and its "
                                    "transcript can't be parsed: %s" % (rid, exc))
        tel = tel if isinstance(tel, dict) else parsed[0]
        act = act if isinstance(act, list) else parsed[1]
    return tel, [e for e in act if isinstance(e, dict)]


def check_baseline(treatment, baseline, harness=None):
    """``(mechanism, firings, shared)`` for ``treatment`` and ``baseline``
    (each ``[(run_id, activity)]``, addition-log entries named by
    :func:`with_hook_names`); :func:`check_arms` has the rest.

    ``shared``: if the treatment's addition logs show any named line (a
    ``hook``), the kinds ``(mechanism, event)`` of its unnamed lines (read,
    with no ``hook``): the treatment's own hooks name themselves, so an
    unnamed line is another hook, taken as one both harnesses carry, of
    whatever event kind (#164; before, only a kind that also had a named hook
    of its own). Otherwise none (sorted). ``mechanism``: every signature the
    treatment's harness entries show, except the unnamed signature of a
    ``shared`` kind (sorted). ``firings``: the baseline's entries (``[(run_id,
    signature)]``) whose signature is in ``mechanism``, and its addition-log
    entries whose hook name could not be read (no ``hook`` key) of a kind the
    treatment names, which may be the treatment's hook; its named entries of
    such a kind under another hook name; and, per run, a shared kind's stream
    firings beyond its unnamed log lines (a hook that fired without logging).

    ``harness`` (:func:`shared_hooks`' result, or None: nothing is shared):
    lines naming one of its ``names`` are set aside in both arms before any of
    the above, and so are the stream firings of its ``events`` (#187)."""
    out = check_arms(treatment, baseline, harness)
    return out["mechanism"], out["firings"], out["shared"]


def check_arms(treatment, baseline, harness=None):
    """:func:`check_baseline` as ``{"mechanism", "firings", "shared",
    "shared_named", "shared_stream"}``. ``shared_named``: the signatures, in
    either arm, of lines naming a hook the baseline's harness carries
    (``harness["names"]``); ``shared_stream``: the ``(mechanism, event)`` of
    the treatment's stream firings set aside because such a hook's script is
    wired to that event (``harness["events"]``). Of those, only
    ``UNCOUNTED_EVENTS``' are set aside whatever their number: for any other
    event a baseline run's stream firings beyond its lines naming a shared
    hook for that event are firings (a hook that fired without logging). Both
    lists are empty without ``harness``, and then nothing differs from #164's
    check."""
    names = harness["names"] if harness else frozenset()
    events = harness["events"] if harness else frozenset()
    shown, unnamed, logged_kinds, carried = set(), set(), set(), set()
    for _rid, act in treatment:
        for e in act:
            s = signature(e)
            if s is None:
                continue
            if len(s) > 2 and s[2] in names:
                carried.add(s)  # a hook the baseline's own harness carries (#187)
                continue
            shown.add(s)
            if e.get("source") == "addition_log":
                if len(s) == 2:
                    logged_kinds.add(s)
                if "hook" in e and e["hook"] is None:
                    unnamed.add(s)
    named = {s[:2] for s in shown if len(s) > 2}
    # A treatment that names its hooks shows that unnamed lines are not its own: they
    # are main's kept hook, whatever event kind it is (#164). Without any named hook
    # (001) nothing tells the two apart.
    shared = set(unnamed) if named else set()
    # The stream never names a hook, and the baseline's own named hooks fire on these
    # events (most without logging), so their stream firings can't be told from the
    # treatment's (#187). A kind the treatment also logs unnamed or unreadable lines
    # of keeps the rules above.
    stream_shared = {s for s in shown if len(s) == 2 and s[0] == "hook" and s[1] in events
                     and s not in logged_kinds}
    mechanism = {s for s in shown if s not in shared and s not in stream_shared}
    firings = []
    for rid, act in baseline:
        streams, logged = collections.Counter(), collections.Counter()
        for e in act:
            s = signature(e)
            if s is None:
                continue
            if len(s) > 2 and s[2] in names:
                carried.add(s)
                logged[s[:2]] += 1  # counted against the kind's stream firings below
                continue
            if s in mechanism or (s in named and e.get("source") == "addition_log"
                                  and ("hook" not in e
                                       or (e["hook"] is None and s not in shared))):
                firings.append((rid, s))
            elif len(s) > 2 and s[:2] in named:
                # A named hook of a kind the treatment names, but not the treatment's:
                # neither main's unnamed hook nor the addition (review of #150).
                firings.append((rid, s))
            elif s in stream_shared and e.get("source") == "addition_log":
                # The baseline's hooks of this kind name their lines, so a line with no
                # name, or an unreadable one, is not theirs (#187).
                firings.append((rid, s))
            elif s in stream_shared:
                if s[1] not in UNCOUNTED_EVENTS:
                    streams[s] += 1
            elif s in shared:
                if e.get("source") == "stream":
                    streams[s] += 1
                elif e.get("source") == "addition_log":
                    logged[s] += 1
        for kind in sorted(streams, key=lambda k: tuple(str(x) for x in k)):
            # Main's kept hook logs every firing, so a shared kind's stream firings
            # beyond its unnamed log lines are a hook that fired without logging,
            # which may be the treatment's (review of #150). The same for the
            # baseline's named hooks, against the lines naming them, on every event
            # but UNCOUNTED_EVENTS (review of #188).
            firings.extend([(rid, kind)] * max(0, streams[kind] - logged[kind]))
    key = lambda s: tuple(str(x) for x in s)
    return {"mechanism": sorted(mechanism, key=key), "firings": firings,
            "shared": sorted(shared, key=key), "shared_named": sorted(carried, key=key),
            "shared_stream": sorted(stream_shared, key=key)}


def _names_a_hook(by_arm):
    return any(len(signature(e) or ()) > 2 for a in ARMS for _rid, act in by_arm[a] for e in act)


def compute(result, env=None, repo=None):
    """The diagnostics for ``final.compute``'s ``result``. Raises
    :class:`CostActivityError` if the baseline fired the treatment's mechanism.
    ``repo``: the public repository, whose harness files at the result's
    ``baseline_commit`` and ``treatment_commit`` say which named hooks the
    baseline carries itself (#187); without it none is taken as shared."""
    records = result["records"]
    parts = {}

    def get(rid):
        if rid not in parts:
            tel, act = _record_parts(rid, records[rid], env)
            log = paths.run_addition_log_file(paths.run_dir(rid, env))
            parts[rid] = tel, with_hook_names(act, log)
        return parts[rid]

    by_arm = {a: [(r["run_id"], get(r["run_id"])[1]) for r in result["scored"] if r["arm"] == a]
              for a in ARMS}
    harness, unread_harness = None, None
    if _names_a_hook(by_arm):  # only named lines can be the baseline's own (#187)
        if repo is None:
            unread_harness = "no repository to read it from"
        else:
            try:
                harness = shared_hooks(repo, result.get("baseline_commit"),
                                       result.get("treatment_commit"), env)
            except HarnessError as exc:
                unread_harness = str(exc)
    checked = check_arms(by_arm["treatment"], by_arm["baseline"], harness)
    mechanism, firings, shared = checked["mechanism"], checked["firings"], checked["shared"]
    claude_events = _claude_events(act for a in ARMS for _rid, act in by_arm[a])
    if firings:
        runs = sorted({rid for rid, _ in firings})
        kinds = sorted({_sig_text(s) for _, s in firings})
        unread = sorted({_sig_text(s) for _, s in firings if s not in mechanism})
        if unread_harness is not None:
            # Fail closed: nothing was taken as a hook the baseline carries itself.
            note = (". No hook was counted as one the baseline's own harness carries, because "
                    "the harness files at the baseline's and the treatment's commit could not "
                    "be read (%s)" % unread_harness)
        else:
            why = collections.defaultdict(set)
            for _, s in firings:
                if harness and len(s) > 2 and s[2] in harness["not_shared"]:
                    why[harness["not_shared"][s[2]]].add(s[2])
            note = "" if not why else (
                ". The baseline's harness has a hook script with these names, but they are "
                "not counted as shared (%s)" % "; ".join(
                    "%s: %s" % (", ".join(sorted(why[w])), w) for w in sorted(why)))
        raise CostActivityError(
            "the baseline arm fired the treatment's mechanism (%s) %d time%s, in run%s %s: the "
            "arms are not what was pre-registered, so final writes no outcome. Find out how the "
            "baseline came to run it (its harness, or settings outside the run line) before "
            "anything else%s" % (
                ", ".join(kinds), len(firings), "" if len(firings) == 1 else "s",
                "" if len(runs) == 1 else "s", ", ".join(runs),
                "" if not unread else
                " (%s: addition-log lines whose hook name could not be read from the run's "
                "addition-log.jsonl, which the treatment's named hook of that kind may have "
                "written)" % ", ".join(unread)) + note)

    dossiers = {}
    runs = []
    for c in result["cases"]:
        key = result["keys"][c]
        for a in ARMS:
            for r in result["per_case"][c][a]:
                rid = r["run_id"]
                tel, act = get(rid)
                record = records[rid]
                run_dir = paths.run_dir(rid, env)

                def events(run_dir=run_dir):
                    try:
                        return score.load_transcript(paths.run_transcript_file(run_dir))
                    except score.ScoreError as exc:
                        raise CostActivityError(str(exc))

                def dossier(key=key, tree=record.get("case_tree")):
                    k = (key["case_id"], tree)
                    if k not in dossiers:
                        try:
                            dossiers[k] = fullread.load_dossier(key, env, tree)
                        except score.ScoreError as exc:
                            raise CostActivityError(str(exc))
                    return dossiers[k]

                effort = tel.get("served_effort")
                runs.append(collections.OrderedDict([
                    ("run_id", rid), ("arm", a), ("case_id", c),
                    ("opaque_id", result["opaque_ids"][c]), ("run_number", r["run_number"]),
                    ("cost", run_cost(tel)),
                    ("served_effort", [e for e in effort if isinstance(e, str)]
                     if isinstance(effort, list) else []),
                    ("firings", collections.Counter(
                        (_known(e.get("mechanism"), telemetry.MECHANISMS),
                         _event(e.get("event"), claude_events),
                         _known(e.get("action"), ACTIONS), _known(e.get("source"), SOURCES))
                        for e in act)),
                    ("named", named_reports(act, key, events, dossier)),
                ]))
    return {"mechanism": mechanism, "shared": shared,
            "shared_named": checked["shared_named"], "shared_stream": checked["shared_stream"],
            "runs": runs,
            "claude_events": sorted(claude_events),
            "runs_checked": {a: len(by_arm[a]) for a in ARMS}}


# -- per-arm aggregates ----------------------------------------------------------------------

def _arm(ca, a):
    return [r for r in ca["runs"] if r["arm"] == a]


def _firings(rows):
    total = collections.Counter()
    for r in rows:
        total.update(r["firings"])
    return [collections.OrderedDict([("mechanism", m), ("event", e), ("action", x),
                                     ("source", s), ("count", n)])
            for (m, e, x, s), n in sorted(total.items())]


def _named(rows):
    out = collections.OrderedDict((k, 0) for k in (
        "firings_naming_items", "items", "report_items", "other_items", "named_reports",
        "read_after", "full_read_after", "not_read_after", "timing_unknown"))
    how = collections.Counter()
    pos = {}
    for r in rows:
        n = r["named"]
        for k in ("firings_naming_items", "items", "report_items", "other_items"):
            out[k] += n[k]
        for x in n["reports"]:
            out["named_reports"] += 1
            p = pos.setdefault(x["position"], collections.OrderedDict(
                [("named_reports", 0), ("read_after", 0), ("full_read_after", 0)]))
            p["named_reports"] += 1
            if x["read_after"] is None:
                out["timing_unknown"] += 1
            elif x["read_after"]:
                out["read_after"] += 1
                p["read_after"] += 1
                how[_name(x["how"])] += 1
            else:
                out["not_read_after"] += 1
            if x["full_read_after"]:
                out["full_read_after"] += 1
                p["full_read_after"] += 1
    out["read_how"] = [collections.OrderedDict([("tool", t), ("count", n)])
                       for t, n in sorted(how.items())]
    out["by_position"] = collections.OrderedDict((str(p), pos[p]) for p in sorted(pos))
    return out


def _efforts(rows):
    seen = []
    for r in rows:
        for e in r["served_effort"]:
            if _name(e) not in seen:
                seen.append(_name(e))
    return seen


# -- outputs --------------------------------------------------------------------------------

def public(result):
    """``results.public.json``'s ``cost_activity``: aggregates, opaque case
    IDs and report positions only."""
    ca = result["cost_activity"]
    events = set(ca["claude_events"])

    def kind(sig):
        out = collections.OrderedDict([("mechanism", _known(sig[0], telemetry.MECHANISMS)),
                                       ("event", _event(sig[1], events))])
        if len(sig) > 2:
            out["hook"] = _name(sig[2])
        return out

    check = collections.OrderedDict([
        ("checked", bool(ca["mechanism"])),
        ("treatment_mechanism", [kind(s) for s in ca["mechanism"]])])
    if ca.get("shared"):
        # Only when the treatment names its hook beside an unnamed one (#149).
        check["shared_unnamed"] = [kind(s) for s in ca["shared"]]
    for k in ("shared_named", "shared_stream"):
        # Only when the baseline's own harness carries named hooks (#187).
        if ca.get(k):
            check[k] = [kind(s) for s in ca[k]]
    # None when there was nothing to check: no count is claimed.
    check["baseline_firings"] = 0 if ca["mechanism"] else None
    check["runs_checked"] = collections.OrderedDict((a, ca["runs_checked"][a]) for a in ARMS)
    return collections.OrderedDict([
        ("cost", collections.OrderedDict((a, _cost_summary([r["cost"] for r in _arm(ca, a)]))
                                         for a in ARMS)),
        ("per_run", collections.OrderedDict(
            (a, [collections.OrderedDict([("case", r["opaque_id"]),
                                          ("run_number", r["run_number"])]
                                         + list(r["cost"].items())) for r in _arm(ca, a)])
            for a in ARMS)),
        ("served_effort", collections.OrderedDict((a, _efforts(_arm(ca, a))) for a in ARMS)),
        ("activity", collections.OrderedDict(
            (a, collections.OrderedDict([
                ("runs_with_firings", sum(bool(r["firings"]) for r in _arm(ca, a))),
                ("firings", _firings(_arm(ca, a)))])) for a in ARMS)),
        ("named", collections.OrderedDict((a, _named(_arm(ca, a))) for a in ARMS)),
        ("baseline_check", check),
    ])


def private(result):
    """The ``cost_activity`` part of results.json's ``final`` entry (real IDs
    and report names; never a hook message)."""
    ca = result["cost_activity"]
    return {
        "treatment_mechanism": [list(s) for s in ca["mechanism"]],
        **({"shared_unnamed": [list(s) for s in ca["shared"]]} if ca.get("shared") else {}),
        **{k: [list(s) for s in ca[k]] for k in ("shared_named", "shared_stream") if ca.get(k)},
        "runs_checked": ca["runs_checked"],
        "runs": [{"run_id": r["run_id"], "arm": r["arm"], "case_id": r["case_id"],
                  "run_number": r["run_number"], "cost": r["cost"],
                  "served_effort": r["served_effort"],
                  "firings": [{"mechanism": m, "event": e, "action": x, "source": s, "count": n}
                              for (m, e, x, s), n in sorted(r["firings"].items())],
                  "named": r["named"]} for r in ca["runs"]],
    }


def _usd(x):
    return "n/a" if x is None else "$%.4f" % x


def _num(x, digits=1):
    return "n/a" if x is None else ("%.*f" % (digits, x))


def _kind_text(m):
    text = "%s %s" % (m["mechanism"], m["event"])
    return text + (" (hook %s)" % m["hook"] if "hook" in m else "")


def render(result):
    """RESULT.md's ``cost-activity`` section."""
    pub = public(result)
    cost = pub["cost"]
    lines = ["## Cost and activity", "",
             "Main runs only (run numbers 1 to %d of every case), from each run's telemetry."
             % result["runs_per_case"], "",
             "| Arm | Runs | Total cost | Mean cost | Median cost | Mean turns | "
             "Mean input tokens | Mean output tokens | Mean cache-read tokens | "
             "Mean cache-write tokens |", "|---|---|---|---|---|---|---|---|---|---|"]
    for a in ARMS:
        s = cost[a]
        lines.append("| %s | %d | %s | %s | %s | %s | %s | %s | %s | %s |" % (
            a, s["runs"], _usd(s["total"]["cost_usd"]), _usd(s["mean"]["cost_usd"]),
            _usd(s["median"]["cost_usd"]), _num(s["mean"]["turns"]),
            _num(s["mean"]["input_tokens"], 0), _num(s["mean"]["output_tokens"], 0),
            _num(s["mean"]["cache_read_input_tokens"], 0),
            _num(s["mean"]["cache_creation_input_tokens"], 0)))
    missing = [(a, cost[a]["runs_without_cost"]) for a in ARMS if cost[a]["runs_without_cost"]]
    if missing:
        lines += ["", "Runs without a cost (no result event): %s." % ", ".join(
            "%s %d" % m for m in missing)]
    lines += ["", "Served effort: %s." % "; ".join(
        "%s %s" % (a, ", ".join(pub["served_effort"][a]) or "not recorded") for a in ARMS)]
    lines += ["", "Per run (cost, turns):", "", "| Case | Run | Baseline | Treatment |",
              "|---|---|---|---|"]
    rows = {a: {(r["case"], r["run_number"]): r for r in pub["per_run"][a]} for a in ARMS}
    for k in sorted(set(rows["baseline"]) | set(rows["treatment"])):
        cells = []
        for a in ARMS:
            r = rows[a].get(k)
            cells.append("n/a" if r is None else "%s, %s turns" % (_usd(r["cost_usd"]),
                                                                  _num(r["turns"], 0)))
        lines.append("| %s | %d | %s | %s |" % (k[0], k[1], cells[0], cells[1]))

    lines += ["", "### Addition activity", "",
              "Firings by mechanism, event, action and source (`stream`: seen in the "
              "transcript; `addition_log`: logged by the addition, so one hook firing can "
              "appear once in each). Skill and subagent calls are the agent's own tool calls.",
              ""]
    for a in ARMS:
        act = pub["activity"][a]
        if not act["firings"]:
            lines.append("- %s: no firings." % a)
            continue
        lines.append("- %s (%d of %d runs with firings): %s." % (
            a, act["runs_with_firings"], cost[a]["runs"], "; ".join(
                "%s %s %s (%s) x%d" % (f["mechanism"], f["event"], f["action"], f["source"],
                                       f["count"]) for f in act["firings"])))
    check = pub["baseline_check"]
    lines.append("")
    if check["checked"]:
        lines.append("Baseline check: the treatment's mechanism (%s) fired 0 times in the "
                     "baseline's %d scored runs." % (", ".join(
                         _kind_text(m) for m in check["treatment_mechanism"]),
                         check["runs_checked"]["baseline"]))
        if check.get("shared_unnamed"):
            lines.append("")
            lines.append("Not counted as the treatment's: unnamed %s firings, in either arm. "
                         "The treatment's own hook of that kind names itself in the addition "
                         "log, so they are taken as another hook both harnesses carry." % (
                             " and ".join(_kind_text(m) for m in check["shared_unnamed"])))
        if check.get("shared_named") or check.get("shared_stream"):
            text = "Not counted as the treatment's: hooks the baseline's own harness carries, " \
                   "in either arm"
            if check.get("shared_named"):
                text += ": " + ", ".join(_kind_text(m) for m in check["shared_named"])
            if check.get("shared_stream"):
                text += "; and the transcript's %s firings, which name no hook" % " and ".join(
                    _kind_text(m) for m in check["shared_stream"])
            lines.append("")
            lines.append(text + ". They are read from the harness files at the baseline's and "
                         "the treatment's commit: the same hook script, wired the same way, "
                         "in both.")
    else:
        lines.append("Baseline check: the treatment showed no hook or addition-log firing, so "
                     "there is no mechanism to check the baseline for.")
    t = pub["named"]["treatment"]
    lines += ["", "### What the treatment's firings named", ""]
    if not t["items"]:
        lines.append("No firing named anything.")
        return "\n".join(lines)
    lines.append("Firings that named something: %d, naming %d items (%d reports, %d other). "
                 "Reports named (each at its first naming in a run): %d; read afterwards %d "
                 "(in full %d), not read afterwards %d, timing unknown %d." % (
                     t["firings_naming_items"], t["items"], t["report_items"],
                     t["other_items"], t["named_reports"], t["read_after"],
                     t["full_read_after"], t["not_read_after"], t["timing_unknown"]))
    if t["read_how"]:
        lines += ["", "How (the tool that first showed the sensor afterwards): %s." % ", ".join(
            "%s %d" % (h["tool"], h["count"]) for h in t["read_how"])]
    if t["by_position"]:
        lines += ["", "| Report position | Named | Read afterwards | Read in full afterwards |",
                  "|---|---|---|---|"]
        for p, x in t["by_position"].items():
            lines.append("| %s | %d | %d | %d |" % (p, x["named_reports"], x["read_after"],
                                                    x["full_read_after"]))
    b = pub["named"]["baseline"]
    if b["items"]:
        lines += ["", "The baseline's firings named %d items (%d reports)."
                  % (b["items"], b["report_items"])]
    return "\n".join(lines)
