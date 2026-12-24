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
kinds) appears only when there is one, so 001's output is unchanged.
``baseline_firings`` is ``null`` when there was no mechanism to check.

Not a RUNNER_FILES module: the run path never imports it.
"""

import collections
import json
import re
import statistics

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


class CostActivityError(report.ReportError):
    """The stage must not produce its outputs: exit 1."""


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


def check_baseline(treatment, baseline):
    """``(mechanism, firings, shared)`` for ``treatment`` and ``baseline``
    (each ``[(run_id, activity)]``, addition-log entries named by
    :func:`with_hook_names`).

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
    firings beyond its unnamed log lines (a hook that fired without logging)."""
    shown, unnamed = set(), set()
    for _rid, act in treatment:
        for e in act:
            s = signature(e)
            if s is None:
                continue
            shown.add(s)
            if e.get("source") == "addition_log" and "hook" in e and e["hook"] is None:
                unnamed.add(s)
    named = {s[:2] for s in shown if len(s) > 2}
    # A treatment that names its hooks shows that unnamed lines are not its own: they
    # are main's kept hook, whatever event kind it is (#164). Without any named hook
    # (001) nothing tells the two apart.
    shared = set(unnamed) if named else set()
    mechanism = {s for s in shown if s not in shared}
    firings = []
    for rid, act in baseline:
        streams, logged = collections.Counter(), collections.Counter()
        for e in act:
            s = signature(e)
            if s is None:
                continue
            if s in mechanism or (s in named and e.get("source") == "addition_log"
                                  and ("hook" not in e
                                       or (e["hook"] is None and s not in shared))):
                firings.append((rid, s))
            elif len(s) > 2 and s[:2] in named:
                # A named hook of a kind the treatment names, but not the treatment's:
                # neither main's unnamed hook nor the addition (review of #150).
                firings.append((rid, s))
            elif s in shared:
                if e.get("source") == "stream":
                    streams[s] += 1
                elif e.get("source") == "addition_log":
                    logged[s] += 1
        for kind in sorted(streams, key=lambda k: tuple(str(x) for x in k)):
            # Main's kept hook logs every firing, so a shared kind's stream firings
            # beyond its unnamed log lines are a hook that fired without logging,
            # which may be the treatment's (review of #150).
            firings.extend([(rid, kind)] * max(0, streams[kind] - logged[kind]))
    key = lambda s: tuple(str(x) for x in s)
    return sorted(mechanism, key=key), firings, sorted(shared, key=key)


def compute(result, env=None):
    """The diagnostics for ``final.compute``'s ``result``. Raises
    :class:`CostActivityError` if the baseline fired the treatment's mechanism."""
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
    mechanism, firings, shared = check_baseline(by_arm["treatment"], by_arm["baseline"])
    claude_events = _claude_events(act for a in ARMS for _rid, act in by_arm[a])
    if firings:
        runs = sorted({rid for rid, _ in firings})
        kinds = sorted({_sig_text(s) for _, s in firings})
        unread = sorted({_sig_text(s) for _, s in firings if s not in mechanism})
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
                "written)" % ", ".join(unread)))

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
    return {"mechanism": mechanism, "shared": shared, "runs": runs,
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
