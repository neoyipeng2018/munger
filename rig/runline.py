"""The run line: how ``claude`` is invoked for every run, on every branch (#26).

Rig constants, so a branch can't change them. Sources: #13 (clean baseline:
``--setting-sources project``, ``--strict-mcp-config``,
``CLAUDE_CODE_DISABLE_AUTO_MEMORY=1``, the normal login, **no**
``CLAUDE_CONFIG_DIR``), #17 (the tool list in both ``--tools`` and
``--allowedTools``, ``--permission-mode dontAsk``, **no**
``--no-session-persistence``), #18 (the sandbox ``--settings`` string and the
``--disallowedTools`` list, kept verbatim in ``SANDBOX_SETTINGS_18`` and
``DISALLOWED_TOOLS_18``) and #20 (model, effort, max turns, hook events,
session ID, stream-json, the prompt).

Additions on top of #18, from #26's comments (each per run, because it names
this run's export):

1. ``--disallowedTools`` gains ``Edit``/``Write`` deny rules on the export's
   ``.claude/**``, ``CLAUDE.md`` and ``AGENTS.md`` (:data:`HARNESS_DENY`). The
   file tools are not sandboxed, and hooks run outside the sandbox, so an
   edited harness file would run unconfined. (The exporter also makes them
   read-only; these rules hold even if the modes are changed.)
2. The sandbox ``denyRead`` gains the export root, and ``allowRead`` names
   this run's export only. Up to 3 runs share the root; without this a run's
   Bash could list and read the others' exports (other cases, their sensors).
3. ``chmod`` and ``chflags`` are denied: ``Bash(chmod *)`` and
   ``Bash(chflags *)`` in ``--disallowedTools`` (:data:`BASH_DENY`), and the
   sandbox ``denyWrite`` names the export's read-only paths
   (:data:`SANDBOX_DENY_WRITE`). The permission rules only match a command
   that starts with the word; the sandbox write denial is what stops a mode
   or flag change from ``python3`` or ``/bin/chmod`` (macOS treats both as
   writes).

4. ``permissions.blockReadsOutsideWorkingDirectories`` and
   ``blockWritesOutsideWorkingDirectories`` (:data:`PERMISSIONS`). Additions
   2 and 3 bind only Bash; the file tools are not sandboxed, and bare
   ``Read``/``Write``/``Edit`` in ``--allowedTools`` pre-approve every path
   outside ``/Users``. These keep the file tools in the export.

Note: Claude Code matches file writes against ``Edit(...)`` rules only; a
``Write(path)`` rule is accepted but never matches (docs: permissions, "Write(path)
... rules don't match"). The ``Write(...)`` rules are kept because #18's list is
verbatim; the ``Edit(...)`` rules are the ones that bind the Write tool.

The other two comment additions are pre-run checks, in ``rig/runner.py``: no
parent folder of the export holds a ``CLAUDE.md`` or ``.claude/``, and the
export root is a real folder owned by the user and not writable by group or
others.

Env: the parent's environment minus the rig's roots (``MUNGER_*``, so an
addition can't find the private root by name), minus every inherited
Claude Code variable (``CLAUDE*``: ``CLAUDECODE`` and ``CLAUDE_CODE_*`` from a
parent Claude Code session, ``CLAUDE_CONFIG_DIR``; and ``AI_AGENT``), minus
the API variables (``ANTHROPIC_*``) and the other run-shaping variables in
:data:`ENV_DROP`, plus :data:`ENV` and ``RIG_ADDITION_LOG``
(``<export root>/<hex>.addition-log.jsonl``, which names neither the private
root nor anything inside the export). The login is the normal one Claude
Code stores (#13), not one passed in a variable. Stdin is ``/dev/null``;
cwd is the export.

Research tool (#159): when a case has an extra corpus, the run line adds
``--mcp-config`` (one stdio server, ``research``, started by Claude Code
outside the sandbox as ``/usr/bin/python3 -I rig/research_server.py
<corpus folder>``) and ``mcp__research__research`` to ``--allowedTools``
(``--tools`` is built-ins only and stays the same). ``--strict-mcp-config`` stays,
so that is the only server. The corpus folder is a copy in the run directory
(under ``/Users``, so the sandbox hides it from ``Read`` and ``Bash``); it is never in the
export. Without a corpus the line is unchanged.

This is one of the RUNNER_VERSION files (see rig/version.py): any change to
it changes the runner version.
"""

import json
import re
import shlex
from pathlib import Path

from rig import paths

MODEL = "claude-sonnet-5-5"
EFFORT = "medium"
SETTING_SOURCES = "project"
TOOLS = ("Read", "Bash", "Edit", "Write", "Skill", "Task", "ToolSearch")
PERMISSION_MODE = "dontAsk"
# Sized for reading a whole large dossier (#106). The scale pilot's
# read-before-stop runs reported up to 138 turns (num_turns) under
# --max-turns 60 without an error_max_turns result: Claude Code 2.1.341 did
# not count them as one stretch (no stretch between a Stop-hook block and a
# compaction exceeded 60). 300 keeps full-dossier reading clear of the limit
# however it is counted.
MAX_TURNS = 300
OUTPUT_FORMAT = "stream-json"
# The Claude Code version every run must report in system/init (#29): the one
# the rig, its fixtures and the probe self-test (#34) were checked against.
# Bumping it is a run-line change (and so a RUNNER_VERSION change).
CLAUDE_CODE_VERSION = "2.1.341"

# #18's resolution, verbatim. Never edit these two; add to the lists below.
SANDBOX_SETTINGS_18 = ('{"sandbox":{"enabled":true,"failIfUnavailable":true,'
                       '"allowUnsandboxedCommands":false,"filesystem":{"denyRead":["/Users"]}}}')
DISALLOWED_TOOLS_18 = ("Read(//Users/**)", "Edit(//Users/**)", "Write(//Users/**)")

# #26 additions (see the module docstring).
HARNESS_DENY_TOOLS = ("Edit", "Write")
HARNESS_DENY = (".claude/**", "CLAUDE.md", "AGENTS.md")
BASH_DENY = ("Bash(chmod *)", "Bash(chflags *)")
SANDBOX_DENY_WRITE = (".claude", "CLAUDE.md", "AGENTS.md", "TASK.md", "documents")

# The Read/Edit/Write tools are not sandboxed (#18), and ``--allowedTools``
# names them bare, which pre-approves them on every path. These keys confine
# them to the working directory (the export), so a run can't read another
# export, write into a parallel run's ``out/``, or plant a ``CLAUDE.md`` in a
# parent folder of the exports. Claude Code >= 2.1.257 / 2.1.314.
PERMISSIONS = {"blockReadsOutsideWorkingDirectories": True,
               "blockWritesOutsideWorkingDirectories": True}

ENV = {"CLAUDE_CODE_DISABLE_AUTO_MEMORY": "1"}
ADDITION_LOG_VAR = "RIG_ADDITION_LOG"
# Inherited variables a run never sees: the rig's roots; every Claude Code
# variable (``CLAUDECODE``, ``CLAUDE_CODE_*``, ``CLAUDE_CONFIG_DIR``, ...), which
# a parent Claude Code session or the user's shell would otherwise pass on; and
# the API variables (``ANTHROPIC_*``: in ``-p`` an API key or token beats the
# stored login, a base URL reroutes, the ``*_MODEL`` ones change subagent and
# helper models; Bedrock/Vertex settings).
ENV_DROP_PREFIXES = ("MUNGER_", "CLAUDE", "ANTHROPIC_", "VERTEX_REGION_")
# Other variables Claude Code reads (code.claude.com/docs/en/env-vars) that would
# change how a run behaves or is scored (thinking budget, tool-output limits,
# compaction, tool search), plus the rig's own folder (``PWD``/``OLDPWD``: the
# public repo's path, which Popen's cwd doesn't reset).
ENV_DROP = ("AI_AGENT", "PWD", "OLDPWD",
            "AWS_BEARER_TOKEN_BEDROCK",
            "MAX_THINKING_TOKENS", "DISABLE_INTERLEAVED_THINKING",
            "BASH_DEFAULT_TIMEOUT_MS", "BASH_MAX_TIMEOUT_MS", "BASH_MAX_OUTPUT_LENGTH",
            "TASK_MAX_OUTPUT_LENGTH", "MAX_MCP_OUTPUT_TOKENS", "MAX_STRUCTURED_OUTPUT_RETRIES",
            "DISABLE_AUTO_COMPACT", "DISABLE_COMPACT",
            "ENABLE_TOOL_SEARCH", "ENABLE_CLAUDEAI_MCP_SERVERS", "SLASH_COMMAND_TOOL_CHAR_BUDGET",
            "API_TIMEOUT_MS", "USE_BUILTIN_RIPGREP")

# The document files are named (#52): under dontAsk a compound Bash listing
# (`cd .../documents; ls -la; wc -c *`) is denied, Read won't open a folder and
# TOOLS has no Glob, so 2 of 3 live smoke runs gave up without reading anything.
PROMPT_SUFFIX = ("\n\nThe documents folder is {export}/documents. It holds these files:\n\n"
                 "{documents}\nWrite your answer to {export}/out/answer.md.")

CLAUDE = "claude"

# The research tool (#159).
RESEARCH_SERVER_NAME = "research"
RESEARCH_TOOL = "mcp__research__research"
RESEARCH_PYTHON = "/usr/bin/python3"
RESEARCH_SERVER = str(Path(__file__).resolve().parent / "research_server.py")


def settings(export, export_root):
    """The ``--settings`` string: #18's, plus ``denyRead`` on the export root,
    ``allowRead`` for ``export`` only and ``denyWrite`` on its read-only paths.
    Compact JSON with #18's keys first, so it starts as #18's string does."""
    data = json.loads(SANDBOX_SETTINGS_18)
    fs = data["sandbox"]["filesystem"]
    fs["denyRead"].append(str(export_root))
    fs["allowRead"] = [str(export)]
    fs["denyWrite"] = ["%s/%s" % (export, p) for p in SANDBOX_DENY_WRITE]
    data["permissions"] = dict(PERMISSIONS)
    return json.dumps(data, separators=(",", ":"))


def denied_roots():
    """The folders #18 denies outright (``denyRead`` and ``//...`` deny rules):
    an export under one could not be read by the file tools, whatever else
    the settings say, since no rule re-opens a deny."""
    return tuple(json.loads(SANDBOX_SETTINGS_18)["sandbox"]["filesystem"]["denyRead"])


def disallowed_tools(export):
    """The ``--disallowedTools`` list: #18's, plus the harness and chmod/chflags rules.
    ``//`` starts an absolute path in a permission rule (``export`` begins with ``/``)."""
    rules = list(DISALLOWED_TOOLS_18)
    for target in HARNESS_DENY:
        rules.extend("%s(/%s/%s)" % (tool, export, target) for tool in HARNESS_DENY_TOOLS)
    rules.extend(BASH_DENY)
    return rules


def document_list(documents):
    """One ``- <file>`` line per document file name, sorted by name."""
    return "".join("- %s\n" % name for name in sorted(documents))


def prompt(task_text, export, documents):
    """``TASK.md``'s text, then the documents folder and its file names
    (``documents``: names under ``documents/``) and the answer file, as
    absolute paths."""
    return task_text + PROMPT_SUFFIX.format(export=export, documents=document_list(documents))


def mcp_config(corpus_dir, server=None):
    """The ``--mcp-config`` JSON: the ``research`` stdio server over ``corpus_dir``."""
    return json.dumps({"mcpServers": {RESEARCH_SERVER_NAME: {
        "type": "stdio", "command": RESEARCH_PYTHON,
        "args": ["-I", server or RESEARCH_SERVER, str(corpus_dir)]}}}, separators=(",", ":"))


def argv(prompt_text, export, export_root, session_id, claude=CLAUDE, research_corpus=None):
    """The full command, ``claude`` first. ``research_corpus``: the corpus folder to
    serve through the research tool (:func:`mcp_config`), or None."""
    tools = ",".join(TOOLS)
    allowed = ",".join(TOOLS + (RESEARCH_TOOL,)) if research_corpus else tools
    mcp = ["--mcp-config", mcp_config(research_corpus)] if research_corpus else []
    return ([claude, "-p", prompt_text,
             "--model", MODEL,
             "--effort", EFFORT,
             "--setting-sources", SETTING_SOURCES] + mcp + [
             "--strict-mcp-config",
             "--tools", tools,
             "--allowedTools", allowed,
             "--permission-mode", PERMISSION_MODE,
             "--settings", settings(export, export_root),
             "--disallowedTools"] + disallowed_tools(export) +
            ["--max-turns", str(MAX_TURNS),
             "--include-hook-events",
             "--session-id", session_id,
             "--output-format", OUTPUT_FORMAT,
             "--verbose"])


def purge_argv(export, claude=CLAUDE):
    """``claude purge <export> --yes``: after collection (#27), delete the run's
    project state (its ``projects/<slug>/`` transcripts, global-config
    entry and history lines). ``claude purge [path]`` takes a project path,
    not a session; each run's project is its own export, so this purges
    exactly the run. ``--yes`` skips the confirmation prompt (stdin is
    ``/dev/null``). Docs: code.claude.com/docs/en/claude-directory, "Clear
    local data"; ``claude purge --help`` on 2.1.341."""
    return [claude, "purge", str(export), "--yes"]


def env_additions(addition_log):
    """What the run line adds to the environment."""
    out = dict(ENV)
    out[ADDITION_LOG_VAR] = str(addition_log)
    return out


def environment(parent, addition_log):
    """The run's environment: ``parent`` minus :data:`ENV_DROP_PREFIXES` and
    :data:`ENV_DROP`, plus :func:`env_additions`."""
    env = {k: v for k, v in parent.items()
           if not k.startswith(ENV_DROP_PREFIXES) and k not in ENV_DROP}
    env.update(env_additions(addition_log))
    return env


# -- the run line as text (PREREG.md) -------------------------------------------------

_PLAIN = re.compile(r"(\{[A-Z_]+\})?[\w@%+=:,./-]*\Z")


def _quote(token):
    return token if _PLAIN.match(token) else shlex.quote(token)


def command_text(research=False):
    """The run line as a shell command with placeholders for the per-run values:
    ``{EXPORT}`` (the export), ``{EXPORT_ROOT}``, ``{PROMPT}``, ``{SESSION_ID}``
    and ``{RUN_DIR}`` (the run directory). ``research``: the line as it is for a
    case with an extra corpus, with ``{RESEARCH_SERVER}`` and ``{RESEARCH_CORPUS}``."""
    run_dir = "{RUN_DIR}"
    parts = argv("{PROMPT}", "{EXPORT}", "{EXPORT_ROOT}", "{SESSION_ID}",
                 research_corpus="{RESEARCH_CORPUS}" if research else None)
    if research:
        parts = [p.replace(RESEARCH_SERVER, "{RESEARCH_SERVER}") for p in parts]
    env = env_additions(paths.export_addition_log_file("{EXPORT}"))
    lines = ["cd {EXPORT} &&",
             " ".join("%s=%s" % (k, _quote(v)) for k, v in env.items())]
    # One line per option with its values.
    current = " ".join(_quote(p) for p in parts[:3])
    rest = []
    for p in parts[3:]:
        if p.startswith("--"):
            rest.append([p])
        else:
            rest[-1].append(p)
    lines.append(current)
    lines.extend("  " + " ".join(_quote(p) for p in opt) for opt in rest)
    lines.append("  < /dev/null > %s 2> %s" % (paths.run_transcript_file(run_dir),
                                               paths.run_stderr_file(run_dir)))
    return " \\\n".join(lines)
