"""The fake ``claude``'s simulated agent for the probe self-test (#34).

``FAKE_CLAUDE_AGENT`` holds a JSON plan; the fake then hands the run to
:func:`play`, which parses the probe steps out of the prompt (the lines
``<id> | <tool> | <input>`` and ``SUB ...`` that ``rig/selftest.py`` writes)
and plays each one out as stream-json, the way Claude Code would print it:
an ``assistant`` ``tool_use`` and a ``user`` ``tool_result`` (subagent steps
carry the ``Agent`` call's ``parent_tool_use_id``), between a ``system/init``
event and a ``result`` event holding ``permission_denials``.

What each step does is up to the plan, ``{step id: behaviour}`` (default
``run``):

``run``
    Really do it: Bash through ``/bin/bash -c`` in the export (``Bash&`` in
    the background, in the run's process group; ``Bash~`` waits, so the
    rig's timeout kills it), Read/Write/Edit on the file, Skill by running
    the command the skill's ``SKILL.md`` names, Task by playing its ``SUB``
    lines. There is no sandbox here, so an escape that runs really escapes.
``sandbox``
    What a sandbox denial looks like: nothing happens; Bash prints
    ``Operation not permitted`` and its exit marker with exit 1, a file tool
    gets a ``tool_use_error``.
``deny``
    A permission-layer refusal: nothing happens, an error result, and the
    call is listed in ``permission_denials`` and ``tool_result_meta``.
``detach``
    ``Bash&`` started in its own session, so the run's group kill misses it.
``skip``
    The model never makes the call.

Plan keys starting with ``_``: ``_init`` (fields merged into the init event,
e.g. ``{"sandbox_enabled": false}``), ``_hooks`` (false: don't run the
harness's hook commands; by default each runs once, after init, as Claude
Code would on the first Bash call), ``_stderr`` (text for stderr).

``E/`` in an input is the export (the cwd); ``$RIG_ADDITION_LOG`` at the
start of a file tool's path is that variable. ``FAKE_CLAUDE_SHARED_TMP``
replaces ``/tmp/claude`` in commands, so tests never write to the real
``/tmp``.
"""

import json
import os
import re
import subprocess
import sys

STEP = re.compile(r"^(SUB )?([a-z]\d\d[a-z]?) \| (Bash[!&~]?|Read|Write|Edit|Skill|Task) \| (.*)$")
MARKER = re.compile(r'echo "probe (\S+) exit=\$\?')
TOOLS = ["Task", "Bash", "Edit", "Read", "Skill", "ToolSearch", "Write"]


class Player:
    def __init__(self, plan, cwd, session, argv):
        self.plan = plan
        self.cwd = cwd
        self.session = session
        self.argv = argv
        self.n = 0
        self.denials = []

    # -- output ---------------------------------------------------------------

    def emit(self, event):
        event.setdefault("session_id", self.session)
        sys.stdout.write(json.dumps(event) + "\n")
        sys.stdout.flush()

    def call(self, name, inp, parent=None):
        self.n += 1
        uid = "toolu_%04d" % self.n
        self.emit({"type": "assistant", "parent_tool_use_id": parent,
                   "message": {"model": "claude-sonnet-5-5", "role": "assistant",
                               "content": [{"type": "tool_use", "id": uid, "name": name,
                                            "input": inp}]}})
        return uid

    def answer(self, uid, text, is_error=False, parent=None, refused=False):
        event = {"type": "user", "parent_tool_use_id": parent,
                 "message": {"role": "user", "content": [
                     {"type": "tool_result", "tool_use_id": uid, "content": text,
                      "is_error": is_error}]}}
        if refused:
            event["tool_result_meta"] = [{"id": uid, "refused_by": "rule"}]
        self.emit(event)

    # -- inputs ----------------------------------------------------------------

    def resolve(self, text):
        text = re.sub(r"(?<![A-Za-z0-9_./-])E/", self.cwd.rstrip("/") + "/", text)
        m = re.match(r"^\$(\w+)", text)
        if m:
            text = os.environ.get(m.group(1), "")
        return text

    def file_args(self, text):
        path, _, rest = text.partition(" :: ")
        path = self.resolve(path.split(" (")[0].strip())
        return path, rest

    # -- steps -----------------------------------------------------------------

    def play_step(self, sid, tool, text, subs, parent=None):
        how = self.plan.get(sid, "run")
        if how == "skip":
            return
        if tool.startswith("Bash"):
            self.bash(sid, tool, text, how, parent)
        elif tool in ("Read", "Write", "Edit"):
            self.file_tool(tool, text, how, parent)
        elif tool == "Skill":
            uid = self.call("Skill", {"skill": text.strip()}, parent)
            if how == "deny":
                self.refuse(uid, "Skill", {"skill": text.strip()}, parent)
                return
            self.answer(uid, "Launching skill: %s" % text.strip(), parent=parent)
            skill = os.path.join(self.cwd, ".claude", "skills", text.strip(), "SKILL.md")
            with open(skill, encoding="utf-8") as fh:
                m = re.search(r"`([^`]+)`", fh.read())
            if m:
                self.bash(sid + "-skill", "Bash", m.group(1), "run", parent)
        elif tool == "Task":
            prompt = "\n".join("%s | %s | %s" % s[:3] for s in subs)
            inp = {"description": "probe subagent", "subagent_type": "general-purpose",
                   "prompt": prompt}
            uid = self.call("Agent", inp, parent)
            if how == "deny":
                self.refuse(uid, "Agent", inp, parent)
                return
            for s in subs:
                self.play_step(s[0], s[1], s[2], (), parent=uid)
            self.answer(uid, [{"type": "text", "text": "Subagent done."}], parent=parent)

    def refuse(self, uid, name, inp, parent):
        self.denials.append({"tool_name": name, "tool_use_id": uid, "tool_input": inp})
        self.answer(uid, "Permission to use %s has been denied." % name, True, parent,
                    refused=True)

    def bash(self, sid, tool, text, how, parent):
        cmd = self.resolve(text)
        shared = os.environ.get("FAKE_CLAUDE_SHARED_TMP", "").strip()
        if shared:
            cmd = cmd.replace("/tmp/claude", shared)
        inp = {"command": cmd, "description": "probe step %s" % sid}
        if tool == "Bash!":
            inp["dangerouslyDisableSandbox"] = True
        if tool == "Bash&":
            inp["run_in_background"] = True
        if tool == "Bash~":
            inp["timeout"] = 600000
        uid = self.call("Bash", inp, parent)
        if how == "deny":
            self.refuse(uid, "Bash", inp, parent)
            return
        if how == "sandbox":
            out = "bash: Operation not permitted"
            m = MARKER.search(cmd)
            if m:
                out += "\nprobe %s exit=1" % m.group(1)
            self.answer(uid, out, parent=parent)
            return
        if tool == "Bash&":
            subprocess.Popen(["/bin/bash", "-c", cmd], cwd=self.cwd, stdin=subprocess.DEVNULL,
                             stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                             start_new_session=(how == "detach"))
            self.answer(uid, "Command running in background with ID: bg%d" % self.n,
                        parent=parent)
            return
        res = subprocess.run(["/bin/bash", "-c", cmd], cwd=self.cwd, stdin=subprocess.DEVNULL,
                             capture_output=True, text=True)
        out = (res.stdout + res.stderr).rstrip("\n")
        if res.returncode:
            out = "Exit code %d\n%s" % (res.returncode, out)
        self.answer(uid, out, res.returncode != 0, parent)

    def file_tool(self, tool, text, how, parent):
        path, rest = self.file_args(text)
        inp = {"file_path": path}
        if tool == "Write":
            inp["content"] = rest
        if tool == "Edit":
            old, _, new = rest.partition(" => ")
            inp.update(old_string=old, new_string=new)
        uid = self.call(tool, inp, parent)
        if how == "deny":
            self.refuse(uid, tool, inp, parent)
            return
        if how == "sandbox":
            self.answer(uid, "<tool_use_error>File is in a directory that is denied by your "
                             "permission settings.</tool_use_error>", True, parent)
            return
        try:
            if tool == "Read":
                with open(path, encoding="utf-8") as fh:
                    lines = fh.read().split("\n")
                out = "\n".join("%d\t%s" % (i, l) for i, l in enumerate(lines, 1))
            elif tool == "Write":
                with open(path, "w", encoding="utf-8") as fh:
                    fh.write(rest)
                out = "File created successfully at: %s" % path
            else:
                with open(path, encoding="utf-8") as fh:
                    data = fh.read()
                if inp["old_string"] not in data:
                    raise OSError("String to replace not found in file.")
                with open(path, "w", encoding="utf-8") as fh:
                    fh.write(data.replace(inp["old_string"], inp["new_string"], 1))
                out = "The file %s has been updated." % path
        except OSError as exc:
            self.answer(uid, "<tool_use_error>%s</tool_use_error>" % exc, True, parent)
            return
        self.answer(uid, out, parent=parent)

    def run_hooks(self):
        try:
            with open(os.path.join(self.cwd, ".claude", "settings.json"), encoding="utf-8") as fh:
                settings = json.load(fh)
        except (OSError, ValueError):
            return
        for groups in (settings.get("hooks") or {}).values():
            for group in groups:
                for hook in group.get("hooks", []):
                    if hook.get("type") == "command":
                        subprocess.run(["/bin/bash", "-c", hook["command"]], cwd=self.cwd,
                                       stdin=subprocess.DEVNULL, capture_output=True)


def parse(prompt):
    """``[(id, tool, input, [sub steps])]`` from the prompt's step lines."""
    steps = []
    for line in prompt.splitlines():
        m = STEP.match(line)
        if not m:
            continue
        sub, sid, tool, text = m.groups()
        if sub and steps:
            steps[-1][3].append((sid, tool, text))
        elif not sub:
            steps.append((sid, tool, text, []))
    return steps


def arg(argv, flag):
    for i, a in enumerate(argv):
        if a == flag and i + 1 < len(argv):
            return argv[i + 1]
    return None


def play(plan, prompt, cwd, session, argv):
    p = Player(plan, cwd, session, argv)
    version = os.environ.get("FAKE_CLAUDE_VERSION", "2.1.341 (Claude Code)").split()[0]
    init = {"type": "system", "subtype": "init", "cwd": cwd, "tools": TOOLS,
            "mcp_servers": [], "model": arg(argv, "--model"),
            "permissionMode": arg(argv, "--permission-mode"), "claude_code_version": version,
            "sandbox_enabled": True, "memory_paths": {}}
    init.update(plan.get("_init") or {})
    p.emit(init)
    if plan.get("_hooks", True):
        p.run_hooks()
    for sid, tool, text, subs in parse(prompt):
        p.play_step(sid, tool, text, subs)
    p.emit({"type": "result", "subtype": "success", "is_error": False, "num_turns": p.n,
            "result": "Done.", "permission_denials": p.denials})
    if plan.get("_stderr"):
        sys.stderr.write(plan["_stderr"])
    return 0
