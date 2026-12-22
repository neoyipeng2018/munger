# What can a Claude Code subagent's tool list and hooks enforce?

Research for issue #142 (map: #140, experiment 004, inversion). The design: a fresh-context "inverter" subagent writes a failure postmortem before the main agent writes `out/answer.md`. A SubagentStop hook rejects weak postmortems. A PreToolUse hook gates the memo.

Sources:
- **[SA]** Subagents, https://code.claude.com/docs/en/sub-agents (fetched 2026-12-22)
- **[H]** Hooks reference, https://code.claude.com/docs/en/hooks
- **[TR]** Tools reference, https://code.claude.com/docs/en/tools-reference ("Glob tool behavior")
- **[S]** Settings, https://code.claude.com/docs/en/settings ("Lists merge instead of overriding", relative sandbox paths)
- **[P]** Probes on the installed CLI, **Claude Code 2.1.341**, in a throwaway folder that was never trusted. Three `claude -p --model haiku` runs, about $0.02 in total. They used the rig's run-line flags: `--setting-sources project --strict-mcp-config --tools Read,Bash,Edit,Write,Skill,Task,ToolSearch --allowedTools <same> --permission-mode dontAsk`. They also used a `--settings` string with the sandbox on and both `blockRead/WritesOutsideWorkingDirectories` flags. Hook scripts logged their stdin. The setup is described at the end.

Each fact below is tagged with its source: docs, probe, or both.

## Short answer

1. **Tool list.** It works per tool and cannot restrict paths. A tool that is not listed is truly absent: Bash, Agent (nested subagents), MCP tools and Glob. A listed Read can read any file the session can read, including `out/`. The subagent frontmatter has no `permissions` field. Settings deny rules apply to the main agent and to every subagent alike. Hiding a file from the inverter therefore needs a **PreToolUse hook keyed on `agent_type`**. That is mechanical enforcement, not a prompt, but it is not the tool list. Probed: with this hook the inverter's Read of `out/working.md` was denied, and its Read of `documents/` worked.
2. **SubagentStop.** The hook gets `agent_type`, `agent_id`, `agent_transcript_path`, `last_assistant_message` and `stop_hook_active`. A `matcher: "inverter"` limits it to that agent. `decision: "block"` with a `reason` sends the reason to the **subagent**, which keeps working and can revise. Blocks share the global Stop/SubagentStop cap of 8 consecutive continuations. A tool call resets the count.
3. **PreToolUse on the memo.** The hook matches the tool (`Write|Edit`), and the script checks `tool_input.file_path`. A `permissionDecision: "deny"` reason reaches the main agent as the tool result. `agent_type`/`agent_id` are absent for the main agent and present inside a subagent. A Bash write is not seen by a Write/Edit hook. A project-settings **sandbox `denyWrite` on `./out/answer.md`** blocks it. That list merges with the rig's `--settings` list. Probed: `echo >`, `cp`, `mv`, `ln -s` and `python3 open(...,"w")` were all denied.
4. **Forcing the order.** This works. Gate every way of writing `out/postmortem.md`: the hook denies Write/Edit unless `agent_type == "inverter"`, and sandbox `denyWrite` blocks Bash. Then the file's existence proves the inverter wrote it. The memo gate only has to check that the file exists. Probed end to end.
5. **Rig fit.** Everything above works under the rig's run line, with no trust. Project settings hooks run in an untrusted `-p` folder. **Frontmatter hooks in `.claude/agents/*.md` do not**, so every hook must live in `.claude/settings.json`. The inverter's tools must also be in the rig's `--allowedTools`, otherwise `dontAsk` denies them.

## Details

### 1. Tool list

- `tools` lists whole tools. "If both are set, `disallowedTools` is applied first, then `tools` is resolved against the remaining pool." "An entry with a specifier, such as `Bash(git push *)`, still removes the whole tool" [SA, Restrict which tools]. There is no path form. The frontmatter fields are `description, tools, disallowedTools, model, permissionMode, mcpServers, hooks, maxTurns, autoCompactWindow, skills, initialPrompt, memory, effort, background, omitClaudeMd, isolation` [SA]. None of them scopes paths. Path rules (`Read(//...)` in `permissions.deny`) are session-wide: "The rule applies to the main conversation and to subagents" [SA]. **Docs.**
- An unlisted tool is absent. With `tools: Read, Write`, the inverter said it had only Read and Write. It made no Bash, Glob or Agent call [P run 1]. The docs agree: omitting `Agent` means no nested subagents [SA, nesting], and MCP tools come in only if listed (`mcp__server__*`) [SA]. **Both.** (The rig also uses `--strict-mcp-config`, so no MCP servers load anyway.)
- **Glob/Grep exception.** A subagent that lists `Glob` or `Grep` and not `Bash` gets those tools even when the session's `--tools` leaves them out [TR, SA]. Under the rig's `dontAsk` they are then denied, because they are not in `--allowedTools`. The probe returned "Permission to use Glob has been denied" [P run 2]. **Both.** So the inverter's tools should be a subset of the rig's `TOOLS`. `Read, Write` is enough.
- `Task` in the rig's `--tools` is the old name of `Agent`. `system/init` lists `Task`, but the call and the hooks show `tool_name: "Agent"` [P]. Hook matchers should use `Agent`.
- **What a tool list cannot hide.**
  - Any file the session can read, if the inverter has Read. This includes `out/working.md` and the main agent's draft.
  - The delegation prompt, which the main agent writes. It can paste its thesis into it.
  - CLAUDE.md/AGENTS.md, which load into the subagent unless `omitClaudeMd: true` [SA, What loads at startup].
- **Cheapest path-scoped option:** a PreToolUse hook in `.claude/settings.json` with matcher `Read|Write|Edit`. When `agent_type == "inverter"`, it denies any `file_path` outside `documents/` and `out/postmortem.md`. Probed: denied with "GATE-PATH" [P run 1]. The alternatives are worse:
  - An MCP or CLI tool would need inline `mcpServers` in the agent file. Those are skipped in untrusted `-p` [SA, inline server trust], and `.mcp.json` is blocked by `--strict-mcp-config`.
  - A copy of the dossier in a separate folder hides nothing while the inverter has Read.
- **Prompt leak, and a mechanical fix:** a PreToolUse hook on `Agent` can return `updatedInput` [H]. It can replace the main agent's `prompt` with a fixed one and force `run_in_background: false`. Probed: the main agent asked for "say BANANA" in the background. The subagent received the hook's fixed prompt and ran in the foreground [P run 3]. **Both.** The stream-json `tool_use` event still shows the original input, so log the rewrite from the hook. Add `omitClaudeMd: true` to keep the project CLAUDE.md out (docs only, needs v2.1.271+).

### 2. SubagentStop

- Input [H, SubagentStop input; P]: `agent_id, agent_transcript_path, agent_type, background_tasks, cwd, effort, hook_event_name, last_assistant_message, permission_mode, prompt_id, session_crons, session_id, stop_hook_active, transcript_path`. `transcript_path` is the main session's transcript. `agent_transcript_path` is `…/<session>/subagents/agent-<id>.jsonl`. **Both.**
- Matcher: the value is the agent's frontmatter `name` [SA, H]. A hook with `matcher: "inverter"` fired only for it. An unmatched hook also fires for internal agents whose `agent_type` is `""`, while a named matcher never matches `""` [H]. **Both** (no internal agent ran in the probe).
- Block: `{"decision":"block","reason":...}` "The subagent receives that text" [H]. Probed: the inverter got the reason, rewrote `out/postmortem.md`, and on the second firing `stop_hook_active` was `true` and `last_assistant_message` was its reply to the block ("REVISED-DONE …") [P run 1]. **Both.**
- Counting: `stop_hook_active` is shared across hooks, so a hook should not use it as its own counter (from #111). The 8-continuation cap counts Stop and SubagentStop blocks together, and `CLAUDE_CODE_STOP_HOOK_BLOCK_CAP` changes it. A tool call resets the count, and an inverter revising its file makes a Write call. Keep the hook's own counter, keyed on `agent_id`, in a file outside the agent's write reach.
- `last_assistant_message` is the closing text only. To judge the postmortem, read `out/postmortem.md` itself. Version caveat from #111: on 2.1.341 a subagent that reports through the `SubagentHandback` tool may not be blockable (fixed in 2.1.353). In these probes the `-p` inverter returned plain text (its report was wrapped as "[Subagent hand-back]", but no `SubagentHandback` tool call fired), and the block worked [P]. Pin the version.

### 3. PreToolUse on the memo

- The matcher sees only the tool name. Check the path in the script (`tool_input.file_path`; use `realpath`). A deny reason reaches the main agent as the tool result: `PreToolUse:Write hook error: GATE-ANSWER: …`. It also shows in `result.permission_denials` [P run 1]. **Both.**
- Caller: `agent_type`/`agent_id` are present when the call comes from inside a subagent and absent for the main agent (the rig uses no `--agent`) [H, common input fields; P]. **Both.**
- Bash: a Write/Edit hook never sees `echo > out/answer.md`. Parsing commands in a Bash hook is fragile. Instead, add `"sandbox": {"filesystem": {"denyWrite": ["./out/answer.md", "./out/postmortem.md"]}}` to the branch's `.claude/settings.json`. Relative sandbox paths anchor at the session's working directory, which is the export [S]. The lists merge with the rig's `--settings` [S]. Probed under a `--settings` whose `denyWrite` named only `.claude`: `echo >`, `cp`, `mv` onto the path, `ln -s` and `python3 open(...,"w")` were all "Operation not permitted" [P runs 1–2]. **Both.**
- The Write/Edit tools are not sandboxed, so the sandbox rule does not stop the hook-allowed Write. The inverter wrote `out/postmortem.md` and the main agent wrote `out/answer.md` after the gate opened [P run 1].

### 4. Forcing the order

- Nothing forces delegation [SA]. The memo gate does: the main agent's first Write to `out/answer.md` was denied with "run the inverter first". It then ran the inverter, and the Write succeeded [P run 1].
- Provenance:
  - The main agent's Write to `out/postmortem.md` was denied by the hook. Bash writes to it were denied by the sandbox [P].
  - So "the file exists" implies "the inverter wrote it". Write and Edit are the only other writing tools in the rig's list (NotebookEdit is not listed).
  - For a stronger audit, the gate can also scan `agent_transcript_path` files for the inverter's Write.
- Gaps the gate does not close:
  - The main agent can puppet the inverter through the prompt. The `updatedInput` rewrite closes this.
  - The inverter is spawned in the background by default. The gate still blocks the memo until the file exists, and the rewrite can force the foreground.
  - "Every serious failure mode is rebutted or tripwired" is a content check the hook script must do on `out/working.md` or the memo draft. That is a design question, not a platform limit.

### 5. Rig fit (#29, `rig/README.md`)

- Project settings hooks run in `-p` in an untrusted folder. Frontmatter hooks in a project agent file do not ("a `-p` session doesn't count as trusted") [SA]. Probed: a `PreToolUse` hook in `inverter.md` frontmatter never fired [P]. **Both.** Put every hook in `.claude/settings.json`.
- `dontAsk` plus `--allowedTools`: the subagent inherits the permission mode [SA], so any tool it has outside the allow list is denied (the Glob case) [P].
- The export's `.claude/` is read-only and the sandbox denies writes there. That does not matter: hooks run outside the sandbox and only read their scripts.
- State such as block counters and a provenance ledger must sit where the agent cannot write:
  - The Write tool is confined by `blockWritesOutsideWorkingDirectories`.
  - Bash is confined by the sandbox.
  - So beside the export works, as with `RIG_ADDITION_LOG`. With the provenance argument in section 4, a ledger is optional.
- Sandbox `denyWrite` from project settings merged with a `--settings` list [P]. Rig item 7 ("a branch can't widen isolation") is about widening. Narrowing by adding to a list is the documented merge behaviour [S].

## What breaks the design

- **The tool list cannot hide a specific file.** With Read, the inverter can read `out/working.md` or any draft. Hiding needs a PreToolUse path hook keyed on `agent_type` (probed to work), or keeping such files out of the export. If the owner's rule is "tool list only", the inverter cannot read the dossier through Read without also being able to read `out/`.
- **The delegation prompt is a leak channel that no tool list closes.** A PreToolUse `updatedInput` rewrite on `Agent` closes it (probed).
- **Agent-file hooks are dead in the rig.** Do not put the SubagentStop or gate hooks in `inverter.md`.

## Probe setup (for reproduction)

The scratch folder held `documents/dossier.md` (with a canary), `out/working.md` (with a canary), `.claude/agents/inverter.md` (`tools: Read, Write`, `model: haiku`, plus a frontmatter PreToolUse logger) and `.claude/agents/lister.md` (`tools: Read, Glob`). `.claude/settings.json` had:

- a PreToolUse `*` logger;
- a PreToolUse `Write|Edit|Read` gate. It allowed `out/postmortem.md` only for `agent_type == "inverter"`, allowed `out/answer.md` only for the main agent once the postmortem existed, and kept the inverter to `documents/`;
- a SubagentStart logger;
- a SubagentStop hook with `matcher: "inverter"` that blocked once with a reason, plus an unmatched logger;
- sandbox `denyWrite` on `./out/answer.md` and `./out/postmortem.md`.

Run 3 added a PreToolUse `Agent` hook returning `updatedInput`.

- **Run 1:** early memo Write, Bash memo write, main-agent postmortem Write, inverter (tool probes, `out/working.md` read, dossier read, postmortem write), memo Write.
- **Run 2:** Bash `cp`/`mv`/`ln -s`/python writes, then lister with Glob.
- **Run 3:** the prompt rewrite.
