"""Telemetry and the activity list of a run record (#28).

:func:`parse` reads a collected run directory and returns ``(telemetry,
activity)`` for ``record.json``. Everything comes from the run's stream-json
transcript (``transcript.jsonl``), except ``served_effort`` (the persisted
session, ``session/``) and the addition-log entries of ``activity``
(``addition-log.jsonl``). Nothing here knows which addition a branch carries:
hooks, skills and subagents are read through Claude Code's own event shapes
only, so the rig stays addition-agnostic.

Shapes checked against real Claude Code 2.1.341 ``-p --output-format
stream-json --verbose --include-hook-events`` transcripts:

* One API message can arrive as several ``assistant`` events (one per content
  block; tool calls run as they stream), all with the same ``message.id`` and
  the same ``message.usage``. Per-message sums count each ``message.id`` once.
* ``message.usage.output_tokens`` on an ``assistant`` event is a snapshot
  taken mid-message, far below the final count; input and cache tokens are
  final. Subagent events carry ``parent_tool_use_id``, but a subagent's last
  message (its reply) is not streamed.
* A ``result`` event has ``num_turns``, ``usage`` (the main agent's tokens:
  input and cache tokens equal the sum over the main agent's streamed
  messages), ``modelUsage`` (per model, subagents included, with
  ``costUSD``; cumulative over the run, as ``model_usage_since_last_result``
  holds the increment), ``total_cost_usd`` (the sum of ``costUSD``) and
  ``permission_denials`` (``tool_name``, ``tool_use_id``, ``tool_input``;
  subagents' and file-tool denials included).
* ``system``/``permission_denied`` events exist for some denials only (not for
  the file tools'); each tool result has ``tool_result_meta`` with a
  ``permission_decision`` (``reject`` on a denial).
* ``system``/``hook_started`` and ``hook_response`` (``hook_id``,
  ``hook_event``, ``output``/``stdout``, ``stderr``, ``exit_code``,
  ``outcome``, ``written_at``) appear only with ``--include-hook-events``;
  SessionStart's come before ``system/init``.
* The subagent tool is ``Task`` in ``system/init`` and in ``--tools``, but
  the model calls it ``Agent``; a skill is a ``Skill`` call with
  ``input.skill``, answered ``Launching skill: <name>``.
* The stream carries no effort (``system/init`` has only
  ``per_turn_effort_active``). The persisted session's ``assistant`` entries
  carry ``effort``, the effort Claude Code sent with that request.

**telemetry** (an object):

``results``
    number of ``result`` events.
``turns``
    ``num_turns`` summed over every ``result`` event (background subagents
    can end a run with more than one).
``models``
    ``{model: {input_tokens, output_tokens, cache_read_input_tokens,
    cache_creation_input_tokens, cost_usd}}`` from the **last** result's
    cumulative ``modelUsage`` (subagents included); ``{}`` without a result.
``total_cost_usd``
    the last result's ``total_cost_usd`` (``null`` without one).
``wall_seconds``
    seconds from the transcript's first to its last event timestamp
    (``timestamp`` or ``written_at``); ``null`` if it has none. The runner's
    own clock is the record's top-level ``wall_seconds``.
``tool_calls``
    ``{tool: count}`` over every ``tool_use`` block, subagents' included,
    each tool-use ID once. ``Agent`` is counted as ``Task``, the name in the
    run line's tool list.
``permission_denials``
    ``[{tool_use_id, tool_name, reason, in_subagent}]``, each denied call
    once, in order of first appearance, from every result's
    ``permission_denials``, the ``permission_denied`` events and the
    ``reject`` decisions in ``tool_result_meta``. ``reason`` is Claude Code's
    ``reason_type`` (``rule``, ``mode``, ``subcommandResults``, ...) or
    ``null``.
``subagents_started``
    subagents that started: the distinct ``task_id`` of the stream's
    ``system``/``task_started`` events with ``task_type`` ``local_agent``; if
    the stream has none, the ``Task``/``Agent`` calls that were neither
    denied nor answered with an error.
``skills_invoked``
    ``{skill: count}`` over ``Skill`` calls that were not denied.
``served_effort``
    every distinct ``effort`` on the persisted session's ``assistant``
    entries (``session/*.jsonl``, then ``session/subagents/*.jsonl``), in
    order of first appearance; ``null`` if there are none. It is the effort
    Claude Code sent with each request; no API response echoes it.
``warnings``
    cross-check mismatches, malformed addition-log lines and truncated
    activity messages, one message each (see :func:`_cross_check`); ``[]`` if
    all is well.

**activity** (a list, stream entries in stream order, then the addition
log's in file order). Each entry is ``{ts, mechanism, event, action, items,
turn_index, source, message}``:

* ``mechanism``: ``hook``, ``skill`` or ``subagent``.
* ``event``: the hook event (``Stop``, ``PreToolUse``, ...); ``Skill`` or
  ``Task`` for a skill or subagent call.
* ``action``: for a hook, ``block``, ``allow``, ``deny``, ``context`` or
  ``error`` (:func:`hook_action`), or ``no_response`` if it started and
  never answered (e.g. still running when the run ended). For a skill or
  subagent call: ``context`` once its result came back, ``deny`` if denied,
  ``tool_error`` if its result was an error, ``no_response`` if it never
  answered. **Only hook entries and addition-log lines carry ``error``**:
  it means the addition's own code failed (#29's ``addition_error``), while
  a skill or subagent call is the agent's tool call, whose failure is
  ``tool_error``.
* ``items``: what the firing named: the skill's name, the subagent type;
  ``[]`` for a hook seen in the stream (an addition names its items in the
  addition log).
* ``turn_index``: how many main-agent API messages had begun when it fired
  (0 before the first).
* ``ts``: the event's ``timestamp``/``written_at`` as written.
* ``source``: ``stream`` or ``addition_log``, so a hook firing and the line
  it logged are not counted twice.
* ``message``: what a hook told the model: its JSON ``reason``,
  ``hookSpecificOutput.permissionDecisionReason`` or ``stopReason``, or its
  stderr on exit 2; for an addition-log line, the line's ``message`` if it is
  a string; ``null`` otherwise (and for skill and subagent calls). At most
  ``MESSAGE_LIMIT`` (4096) characters; a longer one is cut there and a
  warning says so.

A hook event without a ``hook_id`` is paired with the oldest unanswered
``hook_started`` without one for the same hook (``hook_event`` and
``hook_name``), so one firing is one entry.

Addition log (``$RIG_ADDITION_LOG``, copied to ``addition-log.jsonl``): one
JSON object per line, with any of ``ts``, ``mechanism``, ``event``,
``action``, ``items``, ``turn_index``, ``message``; missing ones become ``null`` (``[]``
for ``items``, ``hook`` for ``mechanism``: only a hook runs outside the
sandbox, where the log is). Values are kept as written; an action outside
``ACTIONS`` (a hook's five), a mechanism outside ``MECHANISMS``, a line that
is not a JSON object, non-list ``items`` or a non-string ``message`` is a
warning.

This is one of the RUNNER_VERSION files (see rig/version.py): any change to
it changes the runner version.
"""

import json
import re
from datetime import datetime, timedelta, timezone
from pathlib import Path

from rig import paths

MECHANISMS = ("hook", "skill", "subagent")
# Actions an addition-log line may carry (a hook's).
ACTIONS = ("block", "allow", "deny", "context", "error")
# Stream-only actions: a hook or tool call that never answered, and a skill or
# subagent call answered with an error (never ``error``: see the docstring).
NO_RESPONSE = "no_response"
TOOL_ERROR = "tool_error"
MESSAGE_LIMIT = 4096
SUBAGENT_TOOL = "Task"
TOOL_ALIASES = {"Agent": SUBAGENT_TOOL}
SKILL_TOOL = "Skill"
# Fields cross-checked between the last result's ``usage`` and the main
# agent's streamed messages. Not output_tokens: the stream's are snapshots.
CHECKED_USAGE = ("input_tokens", "cache_read_input_tokens", "cache_creation_input_tokens")
MODEL_USAGE = (("input_tokens", "inputTokens"), ("output_tokens", "outputTokens"),
               ("cache_read_input_tokens", "cacheReadInputTokens"),
               ("cache_creation_input_tokens", "cacheCreationInputTokens"),
               ("cost_usd", "costUSD"))
COST_TOLERANCE = 1e-6
# Hook events whose exit 2 or deny decision refuses a tool call (not a stop).
PERMISSION_EVENTS = ("PreToolUse", "PermissionRequest")
# Hook events whose plain (non-JSON) stdout is added to the model's context.
PLAIN_STDOUT_CONTEXT = ("SessionStart", "UserPromptSubmit")
TS = re.compile(r"\A(\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d)(?:\.(\d+))?(Z|[+-]\d\d:\d\d)?\Z")


def parse(run_dir):
    """``(telemetry, activity)`` for the collected run in ``run_dir``."""
    run_dir = Path(run_dir)
    state = _Stream()
    for _n, event in _read_jsonl(paths.run_transcript_file(run_dir))[0]:
        state.feed(event)
    telemetry = state.telemetry()
    telemetry["served_effort"] = _served_effort(paths.run_session_dir(run_dir))
    activity = state.activity()
    logged, warnings = _addition_log(paths.run_addition_log_file(run_dir))
    activity.extend(logged)
    telemetry["warnings"].extend(warnings)
    return telemetry, activity


def hook_action(response):
    """The ``action`` of a ``hook_response`` event (Claude Code's hook protocol).

    Exit 2 blocks (``deny`` before a tool call or permission, ``block``
    otherwise); any other failure (non-zero exit, outcome ``error`` or
    ``cancelled``) is ``error``. On success the JSON output decides:
    ``permissionDecision`` / ``decision.behavior`` ``deny`` or ``allow``,
    ``decision: block`` (``deny`` before a tool call), ``continue: false``
    (``block``), ``additionalContext`` (``context``); plain stdout is context
    for SessionStart and UserPromptSubmit. Anything else lets things go on:
    ``allow``.
    """
    return _hook_outcome(response)[0]


def _hook_outcome(response):
    """``(action, message)`` of a ``hook_response`` event: see :func:`hook_action`;
    ``message`` is what the hook told the model (uncapped), or None."""
    action, data = _hook_decision(response)
    message = None
    if response.get("exit_code") == 2:
        message = response.get("stderr")
    elif isinstance(data, dict):
        specific = data.get("hookSpecificOutput")
        specific = specific if isinstance(specific, dict) else {}
        for said in (data.get("reason"), specific.get("permissionDecisionReason"),
                     data.get("stopReason")):
            if isinstance(said, str) and said:
                message = said
                break
    return action, message if isinstance(message, str) and message else None


def _hook_decision(response):
    """``(action, the parsed JSON stdout or None)``."""
    event = response.get("hook_event")
    code = response.get("exit_code")
    refusal = "deny" if event in PERMISSION_EVENTS else "block"
    if code == 2:
        return refusal, None
    if response.get("outcome") not in (None, "success") or code not in (None, 0):
        return "error", None
    # stdout, where Claude Code reads the JSON from; ``output`` (stdout and
    # stderr together) only if there is no stdout field.
    out = response.get("stdout")
    if not isinstance(out, str):
        out = response.get("output") if isinstance(response.get("output"), str) else ""
    try:
        data = json.loads(out) if out.strip() else None
    except (ValueError, RecursionError):
        data = None
    if not isinstance(data, dict):
        return ("context" if out.strip() and event in PLAIN_STDOUT_CONTEXT else "allow"), None
    specific = data.get("hookSpecificOutput")
    specific = specific if isinstance(specific, dict) else {}
    decision = specific.get("decision")
    behavior = decision.get("behavior") if isinstance(decision, dict) else None
    for said in (specific.get("permissionDecision"), behavior):
        if said in ("deny", "allow"):
            return said, data
    if data.get("decision") == "block":
        return refusal, data
    if data.get("decision") == "approve":
        return "allow", data
    if data.get("continue") is False:
        return "block", data
    if specific.get("additionalContext"):
        return "context", data
    return "allow", data


class _Stream:
    """Accumulates telemetry and activity over the transcript's events, in order."""

    def __init__(self):
        self.results = []
        self.tool_names = {}       # tool_use_id -> normalised name
        self.tool_parent = {}      # tool_use_id -> parent_tool_use_id
        self.main_messages = []    # main-agent message ids, in order
        self.main_usage = {}       # message id -> usage
        self.served = []           # models of assistant messages
        self.denials = {}          # tool_use_id -> denial (insertion order)
        self.errors = set()        # tool_use_ids whose result is an error
        self.answered = set()      # tool_use_ids with a result
        self.entries = []          # [entry, tool_use_id or None]
        self.hooks = {}            # hook_id -> entry (started, not yet answered)
        self.anon_hooks = []       # [(hook key, entry)] started without a hook_id, unanswered
        self.task_ids = []         # task_ids of subagents started (task_started)
        self.warnings = []         # truncated messages
        self.first_ts = self.last_ts = None

    def feed(self, event):
        if not isinstance(event, dict):
            return
        self._time(event)
        kind = event.get("type")
        if kind == "assistant":
            self._assistant(event)
        elif kind == "user":
            self._user(event)
        elif kind == "result":
            self.results.append(event)
            for d in _list(event.get("permission_denials")):
                if isinstance(d, dict):
                    self._deny(d.get("tool_use_id"), d.get("tool_name"), None)
        elif kind == "system":
            sub = event.get("subtype")
            if sub == "permission_denied":
                self._deny(event.get("tool_use_id"), event.get("tool_name"),
                           event.get("decision_reason_type"))
            elif sub in ("hook_started", "hook_response"):
                self._hook(event, sub)
            elif sub == "task_started" and event.get("task_type") == "local_agent":
                task = event.get("task_id")
                if isinstance(task, str) and task not in self.task_ids:
                    self.task_ids.append(task)

    def _time(self, event):
        t = _timestamp(event)
        when = _parse_ts(t)
        if when is None:
            return
        if self.first_ts is None or when < self.first_ts:
            self.first_ts = when
        if self.last_ts is None or when > self.last_ts:
            self.last_ts = when

    def _assistant(self, event):
        message = event.get("message")
        if not isinstance(message, dict):
            return
        parent = event.get("parent_tool_use_id")
        model = message.get("model")
        if isinstance(model, str) and model not in self.served:
            self.served.append(model)
        mid = message.get("id")
        if parent is None and isinstance(mid, str) and mid not in self.main_usage:
            self.main_messages.append(mid)
            self.main_usage[mid] = message.get("usage")
        for block in _list(message.get("content")):
            if not isinstance(block, dict) or block.get("type") != "tool_use":
                continue
            tid, name = block.get("id"), block.get("name")
            if not isinstance(tid, str) or not isinstance(name, str) or tid in self.tool_names:
                continue
            name = _tool_name(name)
            self.tool_names[tid] = name
            self.tool_parent[tid] = parent
            inp = block.get("input") if isinstance(block.get("input"), dict) else {}
            if name == SKILL_TOOL:
                self._entry("skill", SKILL_TOOL, _named(inp.get("skill")), event, tid)
            elif name == SUBAGENT_TOOL:
                self._entry("subagent", SUBAGENT_TOOL, _named(inp.get("subagent_type")), event, tid)

    def _user(self, event):
        message = event.get("message")
        content = message.get("content") if isinstance(message, dict) else None
        for block in _list(content):
            if isinstance(block, dict) and block.get("type") == "tool_result":
                tid = block.get("tool_use_id")
                if not isinstance(tid, str):
                    continue
                self.answered.add(tid)
                if block.get("is_error"):
                    self.errors.add(tid)
        for meta in _list(event.get("tool_result_meta")):
            if not isinstance(meta, dict):
                continue
            decision = meta.get("permission_decision")
            if isinstance(decision, dict) and decision.get("decision") == "reject":
                self._deny(meta.get("id"), None, decision.get("reason_type"))

    def _deny(self, tid, tool, reason):
        if not isinstance(tid, str):
            return
        d = self.denials.setdefault(tid, {"tool_use_id": tid, "tool_name": None, "reason": None})
        if d["tool_name"] is None and isinstance(tool, str):
            d["tool_name"] = _tool_name(tool)
        if d["reason"] is None and isinstance(reason, str):
            d["reason"] = reason

    def _hook(self, event, sub):
        hid = event.get("hook_id")
        hid = hid if isinstance(hid, str) else None
        key = (event.get("hook_event"), event.get("hook_name"))
        entry = None
        if sub == "hook_response":
            if hid is not None:
                entry = self.hooks.pop(hid, None)
            else:
                # Without an id: the oldest unanswered id-less start of this hook.
                for i, (k, _pending) in enumerate(self.anon_hooks):
                    if k == key:
                        entry = self.anon_hooks.pop(i)[1]
                        break
        if entry is None:
            # action None until a response comes (no_response if none does).
            entry = self._entry("hook", event.get("hook_event"), [], event, None)
        if sub == "hook_response":
            entry["action"], message = _hook_outcome(event)
            entry["event"] = event.get("hook_event", entry["event"])
            entry["message"] = _cap(message, "a %r hook" % (entry["event"],), self.warnings)
            entry["ts"] = _timestamp(event) or entry["ts"]
        elif hid is not None:
            self.hooks[hid] = entry
        else:
            self.anon_hooks.append((key, entry))

    def _entry(self, mechanism, name, items, event, tid):
        entry = {"ts": _timestamp(event), "mechanism": mechanism, "event": name, "action": None,
                 "items": items, "turn_index": len(self.main_messages), "source": "stream",
                 "message": None}
        self.entries.append((entry, tid))
        return entry

    def activity(self):
        out = []
        for entry, tid in self.entries:
            if tid is not None:
                entry["action"] = ("deny" if tid in self.denials
                                   else NO_RESPONSE if tid not in self.answered
                                   else TOOL_ERROR if tid in self.errors
                                   else "context")
            elif entry["action"] is None:
                entry["action"] = NO_RESPONSE  # a hook that started and never answered
            out.append(entry)
        return out

    def telemetry(self):
        last = self.results[-1] if self.results else {}
        calls = {}
        for name in self.tool_names.values():
            calls[name] = calls.get(name, 0) + 1
        skills, task_calls = {}, 0
        for entry, tid in self.entries:
            if tid is None or tid in self.denials:
                continue
            if entry["mechanism"] == "skill":
                for item in entry["items"]:
                    skills[item] = skills.get(item, 0) + 1
            elif tid not in self.errors:
                task_calls += 1
        subagents = len(self.task_ids) if self.task_ids else task_calls
        denials = []
        for tid, d in self.denials.items():
            d = dict(d)
            if d["tool_name"] is None:
                d["tool_name"] = self.tool_names.get(tid)
            d["in_subagent"] = self.tool_parent.get(tid) is not None
            denials.append(d)
        wall = None
        if self.first_ts is not None:
            wall = round((self.last_ts - self.first_ts).total_seconds(), 3)
        return {
            "results": len(self.results),
            "turns": sum(r["num_turns"] for r in self.results if _is_int(r.get("num_turns"))),
            "models": _models(last.get("modelUsage")),
            "total_cost_usd": _number(last.get("total_cost_usd")),
            "wall_seconds": wall,
            "tool_calls": calls,
            "permission_denials": denials,
            "subagents_started": subagents,
            "skills_invoked": skills,
            "served_effort": None,
            "warnings": self._cross_check(last) + self.warnings,
        }

    def _cross_check(self, last):
        """Warnings where the transcript disagrees with itself:

        * the last result's ``usage`` input and cache tokens against their sum
          over the main agent's streamed messages (each ``message.id`` once);
        * its ``total_cost_usd`` against the sum of ``modelUsage`` ``costUSD``;
        * a model that served an assistant message but is not in ``modelUsage``.
        """
        if not self.results:
            return ["no result event: turns, tokens and cost are unknown"]
        warnings = []
        usage = last.get("usage") if isinstance(last.get("usage"), dict) else {}
        for field in CHECKED_USAGE:
            streamed = sum(u.get(field, 0) for u in self.main_usage.values()
                           if isinstance(u, dict) and _is_int(u.get(field, 0)))
            reported = usage.get(field)
            if reported != streamed:
                warnings.append("usage cross-check: %s is %r in the last result but %d summed "
                                "over the main agent's messages" % (field, reported, streamed))
        model_usage = last.get("modelUsage") if isinstance(last.get("modelUsage"), dict) else {}
        costs = [m.get("costUSD") for m in model_usage.values() if isinstance(m, dict)]
        total = last.get("total_cost_usd")
        if not all(_number(c) is not None for c in costs) or _number(total) is None \
                or abs(sum(costs) - total) > COST_TOLERANCE:
            warnings.append("cost cross-check: total_cost_usd is %r in the last result but "
                            "modelUsage costUSD sums to %r" % (total, sum(c for c in costs
                                                                         if _number(c) is not None)))
        for model in self.served:
            if model not in model_usage:
                warnings.append("usage cross-check: model %s served messages but is not in the "
                                "last result's modelUsage" % model)
        return warnings


def _addition_log(path):
    """Activity entries and warnings from the run's copy of ``$RIG_ADDITION_LOG``."""
    lines, bad = _read_jsonl(path)
    warnings = ["addition log line %d is not a JSON object" % n for n in bad]
    entries = []
    for n, line in lines:
        items = line.get("items", [])
        if not isinstance(items, list):
            warnings.append("addition log line %d: items %r is not a list" % (n, items))
            items = [items]
        message = line.get("message")
        if message is not None and not isinstance(message, str):
            warnings.append("addition log line %d: message %r is not a string" % (n, message))
            message = None
        entry = {"ts": line.get("ts"), "mechanism": line.get("mechanism", "hook"),
                 "event": line.get("event"), "action": line.get("action"), "items": items,
                 "turn_index": line.get("turn_index"), "source": "addition_log",
                 "message": _cap(message, "addition log line %d" % n, warnings)}
        if entry["mechanism"] not in MECHANISMS:
            warnings.append("addition log line %d: mechanism %r is not one of %s"
                            % (n, entry["mechanism"], "/".join(MECHANISMS)))
        if entry["action"] not in ACTIONS:
            warnings.append("addition log line %d: action %r is not one of %s"
                            % (n, entry["action"], "/".join(ACTIONS)))
        entries.append(entry)
    return entries, warnings


def _cap(message, what, warnings):
    """``message`` cut to ``MESSAGE_LIMIT`` characters; a cut is a warning."""
    if isinstance(message, str) and len(message) > MESSAGE_LIMIT:
        warnings.append("%s: message truncated from %d to %d characters"
                        % (what, len(message), MESSAGE_LIMIT))
        return message[:MESSAGE_LIMIT]
    return message


def _served_effort(session_dir):
    try:
        files = (sorted(session_dir.glob("*.jsonl"))
                 + sorted(session_dir.glob("subagents/*.jsonl")))
    except OSError:
        return None
    seen = []
    for f in files:
        for _n, entry in _read_jsonl(f)[0]:
            effort = entry.get("effort")
            if entry.get("type") == "assistant" and isinstance(effort, str) and effort not in seen:
                seen.append(effort)
    return seen or None


def _read_jsonl(path):
    """``([(line number, object)], [bad line numbers])``: each non-empty line that
    is a JSON object, and those that are not (e.g. a line cut by a kill). A
    missing file is empty."""
    good, bad = [], []
    try:
        fh = open(str(path), "rb")
    except OSError:
        return good, bad
    with fh:
        for n, raw in enumerate(fh, 1):
            if not raw.strip():
                continue
            try:
                obj = json.loads(raw.decode("utf-8"))
            except (UnicodeDecodeError, ValueError, RecursionError):
                obj = None
            if isinstance(obj, dict):
                good.append((n, obj))
            else:
                bad.append(n)
    return good, bad


def _models(model_usage):
    out = {}
    if not isinstance(model_usage, dict):
        return out
    for model, u in model_usage.items():
        if isinstance(u, dict):
            out[model] = {ours: u.get(theirs) for ours, theirs in MODEL_USAGE}
    return out


def _tool_name(name):
    return TOOL_ALIASES.get(name, name)


def _named(value):
    return [value] if isinstance(value, str) else []


def _list(value):
    return value if isinstance(value, list) else []


def _is_int(value):
    return isinstance(value, int) and not isinstance(value, bool)


def _number(value):
    return value if isinstance(value, (int, float)) and not isinstance(value, bool) else None


def _timestamp(event):
    for key in ("timestamp", "written_at"):
        if isinstance(event.get(key), str):
            return event[key]
    return None


def _parse_ts(text):
    m = TS.match(text) if isinstance(text, str) else None
    if not m:
        return None
    try:
        base = datetime.strptime(m.group(1), "%Y-%m-%dT%H:%M:%S")
    except ValueError:
        return None
    frac = float("0." + m.group(2)) if m.group(2) else 0.0
    zone = m.group(3)
    offset = timedelta(0)
    if zone and zone != "Z":
        sign = 1 if zone[0] == "+" else -1
        offset = sign * timedelta(hours=int(zone[1:3]), minutes=int(zone[4:6]))
    try:
        return (base - offset).replace(tzinfo=timezone.utc) + timedelta(seconds=frac)
    except OverflowError:
        return None
