"""Unified PreToolUse gate on out/answer.md.

    answer_gate.py <gate> [<gate> ...]

Runs each named gate module (from this directory's ``<gate>.py``) sequentially
in one isolated Python process on Write, Edit and NotebookEdit calls targeting
``out/answer.md`` (in any case spelling).

Each gate module exposes ``check_gate(event)`` returning one of:

- ``None`` or ``("allow", None)``: allow and continue to the next gate
- ``("allow", context)``: allow, collect ``context`` for ``additionalContext``,
  and continue to the next gate
- ``("deny", reason)``: deny immediately; later gates do not run, log nothing,
  and spend none of their denial limits

When all gates allow, any collected ``additionalContext`` strings are combined
into one ``allow`` response. If a gate raises an exception, it fails open for
that gate (stderr, an error line through the gate's own logger when available)
and remaining gates still run; if no later gate denies, the process exits 1
(non-blocking error).

Modules are loaded by explicit path via ``importlib.util.spec_from_file_location``
without modifying ``sys.path``, preserving ``python3 -I`` isolation.
"""

import importlib.util
import json
import os
import re
import sys

TOOLS = ("Write", "Edit", "NotebookEdit")
MODULE_NAME = re.compile(r"[A-Za-z_][A-Za-z0-9_]*\Z")


def resolve(project_dir, cwd, file_path):
    if not isinstance(file_path, str) or not file_path:
        return None
    base = cwd if isinstance(cwd, str) and cwd else project_dir
    return os.path.realpath(os.path.join(base, file_path))


def target(event, project_dir):
    """The file a tool call names, resolved, or None."""
    tool_input = event.get("tool_input")
    if not isinstance(tool_input, dict):
        return None
    names = [tool_input.get("file_path"), tool_input.get("notebook_path")]
    if event.get("tool_name") == "NotebookEdit":
        names.reverse()
    return resolve(project_dir, event.get("cwd"), names[0] or names[1])


def same_file(path, protected):
    """Case-insensitive path match for guarding out/answer.md."""
    return path is not None and path.casefold() == protected.casefold()


def is_answer_write(event, project_dir):
    if event.get("tool_name") not in TOOLS:
        return False
    root = os.path.realpath(project_dir)
    return same_file(target(event, project_dir), os.path.join(root, "out", "answer.md"))


def load_gate(hooks_dir, name):
    """Load ``<hooks_dir>/<name>.py`` without adding ``hooks_dir`` to ``sys.path``."""
    if not MODULE_NAME.match(name):
        raise ValueError("invalid gate module name: %r" % (name,))
    path = os.path.join(hooks_dir, name + ".py")
    if os.path.islink(path) or not os.path.isfile(path):
        raise FileNotFoundError("gate module not found: " + path)
    spec = importlib.util.spec_from_file_location("_answer_gate_" + name, path)
    if spec is None or spec.loader is None:
        raise ImportError("cannot load gate module: " + path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def emit_deny(reason):
    print(json.dumps({"hookSpecificOutput": {"hookEventName": "PreToolUse", "permissionDecision": "deny",
                                             "permissionDecisionReason": reason}}))


def emit_allow(context):
    print(json.dumps({"hookSpecificOutput": {"hookEventName": "PreToolUse", "permissionDecision": "allow",
                                             "additionalContext": context}}))


def log_gate_error(mod, name, exc):
    log_fn = getattr(mod, "log_or_warn", None) or getattr(mod, "log", None)
    gate_name = getattr(mod, "GATE_HOOK", name)
    if callable(log_fn):
        try:
            log_fn(gate_name, "PreToolUse", "error", [], error="%s: %s" % (type(exc).__name__, exc))
        except OSError:
            pass


def run_gates(event, names, hooks_dir):
    contexts = []
    errored = False
    for name in names:
        mod = None
        try:
            mod = load_gate(hooks_dir, name)
            decision = mod.check_gate(event)
        except Exception as exc:
            print("answer_gate %s: %s: %s" % (name, type(exc).__name__, exc), file=sys.stderr)
            if mod is not None:
                log_gate_error(mod, name, exc)
            errored = True
            continue
        if not decision:
            continue
        action, text = decision
        if action == "deny":
            emit_deny(text)
            return 0
        if action == "allow" and text:
            contexts.append(text)
    if errored:
        return 1
    if contexts:
        emit_allow("\n\n".join(contexts))
    return 0


def main(argv):
    if len(argv) < 2:
        print("usage: answer_gate.py <gate> [<gate> ...]", file=sys.stderr)
        return 1
    try:
        event = json.load(sys.stdin)
        if not isinstance(event, dict):
            raise TypeError("event must be a JSON object")
        project_dir = os.environ["CLAUDE_PROJECT_DIR"]
        if not is_answer_write(event, project_dir):
            return 0
    except Exception as exc:
        print("answer_gate: %s: %s" % (type(exc).__name__, exc), file=sys.stderr)
        return 1
    hooks_dir = os.path.dirname(os.path.abspath(__file__))
    return run_gates(event, argv[1:], hooks_dir)


if __name__ == "__main__":
    sys.exit(main(sys.argv))
