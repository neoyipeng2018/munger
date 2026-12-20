# Two Stop hooks together in Claude Code

Research for issue #111. The question: how does a second Stop hook (experiment 003's grounding check) behave next to the existing `.claude/hooks/read_before_stop.py`?

Sources:
- **[H]** Hooks reference, https://code.claude.com/docs/en/hooks (fetched 2026-12-20 as `hooks.md`)
- **[G]** Hooks guide, https://code.claude.com/docs/en/hooks-guide
- **[E]** Env vars, https://code.claude.com/docs/en/env-vars
- **[C]** Changelog, https://github.com/anthropics/claude-code/blob/main/CHANGELOG.md
- **[X]** Experiments on the installed CLI, **v2.1.341**, run with `claude -p --model sonnet --effort low` in a throwaway project with two command Stop hooks, A and B, each in its own matcher group. Five runs cost about $0.33 in total. The harness is described at the end.

## Short answer

1. **Order:** all matching Stop hooks run **in parallel**. It makes no difference whether they share a matcher group or sit in separate ones, because Stop has no matcher. Claude Code waits for all of them before it decides. [H, X]
2. **Both block:** neither hook wins. **Every blocking reason is delivered.** Each one is written to the transcript as its own `user` entry, and the model gets all of them in a single follow-up turn. [X]
3. **`continue: false` from any hook beats a block from any other hook.** The turn ends. [H, X]
4. **`stop_hook_active` is shared, not per-hook.** After *any* hook blocks, it is `true` for *every* hook on the next firing, including hooks that never blocked. [H, X]
5. **The block cap is global.** At most 8 consecutive continuations in total, counted across all Stop hooks. A tool call resets the count. `CLAUDE_CODE_STOP_HOOK_BLOCK_CAP` changes the limit. [H, G, E, X]
6. **Final answer text:** use `last_assistant_message`. It holds **only the last text message**: what came after the final tool call, or the reply to the previous block. It is not the whole turn's prose. The transcript may lag at Stop time. [H, X]
7. **Timeouts:** the default for a command hook is 600 s. A hook that times out is killed, its output is discarded, and it counts as "no decision", so the stop is allowed. [H, X]

## Details

### Execution order and matcher groups

- "When an event fires, its matching hooks run in parallel." [H, Hook handler fields] Identical handlers defined in several settings files run once. [H]
- Stop has "no matcher support | always fires on every occurrence". [H, Matcher patterns] So splitting the hooks into separate matcher groups, or putting both in one group's `hooks` array, does not change the behaviour.
- [X] t1: A and B each slept 2 s. Their recorded start times were identical to the millisecond, and the next model turn started only after both had finished. The order of the `hookErrors` entries follows the order in the config (A first), not the order of completion.

### When both hooks block

- The docs only define precedence for PreToolUse (`deny > defer > ask > allow`) and PreModelSwitch. They say nothing about combining Stop blocks. [H, G "Combine results from multiple hooks"]
- [X] t1: both A and B returned `{"decision":"block","reason":...}`. In the transcript:
  - there were two separate `user` entries with `isMeta: true` and the content `"Stop hook feedback:\n<reason A>"` and `"Stop hook feedback:\n<reason B>"`, plus one `hook_blocking_error` attachment per hook;
  - there was one `system` entry with `subtype: "stop_hook_summary"` and `hookErrors: [reasonA, reasonB]`;
  - the model received one message with both reasons joined, `Stop hook blocking error from command: "<cmd A>": <reason A>\n\nStop hook blocking error from command: "<cmd B>": <reason B>`, and answered both ("A1\n\nB1").
- A block from either hook triggers one continuation. On the next firing both hooks run again, and each one decides independently.
- A block via exit 2 has its stderr written as `"Stop hook feedback:\n[<command>]: <stderr>\n"`, with the command in brackets as a prefix. A JSON `reason` is written without that prefix. [X t4]
- A hook that fails without blocking (exit 1) does not stop the other hook's block from taking effect. It shows up as `"Failed with non-blocking status code: ..."` in `hookErrors`, with its index in `failedHookErrorIndexes`. [X t5]

### `continue: false` versus block

- "on events such as `Stop` and `SubagentStop`, the field [`continue: false`] takes precedence over exit code 2, so Claude or the subagent ends its turn." [H, Exit code 2]
- [X] t4: A blocked via exit 2 while B returned `{"continue": false, "stopReason": ...}`. The turn ended with `preventedContinuation: true`. A's feedback was **still written to the transcript** as a `user` entry, but the model never answered it. `claude -p`'s `result` was `""`.

### `stop_hook_active` and per-hook block counters

- "`stop_hook_active` is `true` when Claude Code is already continuing as a result of a stop hook." [H, Stop input]
- [X] t1, t2, t5: after a block by A *or* B, both hooks saw `stop_hook_active: true` on the next firing. In t5, A had only ever errored and never blocked, and it still saw `true`. So the flag tells a hook "some Stop hook blocked last time", not "I blocked". The guide's advice to exit early when it is `true` [G, "Stop hook hits the block cap"] would therefore make each of our hooks stand down because of the *other* hook. Neither of our hooks should use it as its own counter.
- **Global cap:** "after stop hooks have continued the turn eight times in a row, Claude Code overrides the next block and ends the turn. The count of consecutive continuations resets each time Claude calls a tool." [H, Stop input] `CLAUDE_CODE_STOP_HOOK_BLOCK_CAP`, default 8, where `0` disables the cap. [E] The cap was added in v2.1.143. [C]
- [X] t2: with `CLAUDE_CODE_STOP_HOOK_BLOCK_CAP=3`, A blocked on even firings and B on odd ones, and each would have blocked forever. The turn ended after 3 continuations in total (A, B, A). So the cap counts continuations across all hooks, not per hook. The 4th block (B's) was overridden, with the system message `"A hook blocked the turn from ending 4 consecutive times—overriding and ending turn. ..."`. Two side effects:
  - The overridden block's `"Stop hook feedback:\n..."` entry **is still written to the transcript**, even though the model never saw it.
  - `claude -p`'s `result` was `""`, not the last assistant text.
- `read_before_stop.py` counts its own earlier blocks by searching transcript `user` entries for `REASON_PREFIX`. Each hook's reason gets its own entry, so that count is not affected when the other hook's reason is delivered in the same turn. It *does* count a block that was overridden by the cap, or that was swallowed by another hook's `continue: false`, as one of its 3.

### Accessing the final answer text

- Stop input includes `last_assistant_message`: "the text content of Claude's final response". Docs: "use this field rather than reading `transcript_path`: the transcript file isn't guaranteed to include the final message at Stop time on all versions." Also: "The transcript file is written asynchronously and may lag the in-memory conversation." [H, Stop input; Common input fields] The field was added in v2.1.47 [C]. v2.1.339 fixed "Stop hooks receiving an earlier turn's reply in `last_assistant_message` when a turn ended with no text" [C], and the installed version is newer than that.
- Keys observed on v2.1.341 [X]: `background_tasks, cwd, effort, hook_event_name, last_assistant_message, permission_mode, prompt_id, session_crons, session_id, stop_hook_active, transcript_path`.
- **Scope [X t5]:** in a turn of the form `"BEFORE TOOL."` → Bash call → `"AFTER TOOL."`, `last_assistant_message` was only `"AFTER TOOL."`. After a block, it holds the model's *reply to the block* (for example `"B1"`), not the original answer. That reply is also what `claude -p` returns as `result`.
- If structured output (`--json-schema`) is used, "the turn ends. Your `Stop` hook runs, but it can't keep Claude working." [H, Stop decision control]

### Timeouts

- Defaults: `command` 600 s, `prompt` 30 s, `agent` 60 s. There is no Stop-specific override. "When a `command` ... hook reaches its timeout, Claude Code cancels it and discards its output ... On most events, a timed-out hook renders no decision." [H, Timeouts]
- [X] t3: B was configured with `timeout: 3`, slept 8 s and would then have blocked. It was killed at about 3.05 s, wrote nothing, and the stop was allowed. A timed-out blocking hook therefore fails open, silently. Because the hooks run in parallel, Stop latency is the slowest hook's run time, capped at its timeout.
- Exit 2 on Stop with blank stdout and stderr containing "No such file" or "can't open" is treated as a missing script, a non-blocking error. [H, Exit code output]

### SubagentStop

- Hooks configured as `Stop` do **not** fire for subagents. Subagents fire `SubagentStop`, which has its own input: `stop_hook_active`, `agent_id`, `agent_type`, `agent_transcript_path`, `last_assistant_message`. Here `transcript_path` is the main session's transcript. [H, SubagentStop input] A `Stop` hook declared in a subagent's frontmatter is converted to `SubagentStop`. [H]
- SubagentStop matches on agent type. A hook with no matcher also fires for internal agents (prompt suggestions, `/btw`), whose `agent_type` is empty. [H]
- Blocking works the same way (`decision: "block"`/`reason` or `additionalContext`). The same block cap applies (the env var covers "Stop or SubagentStop"). [H, E]
- **Version caveat:** with `SubagentHandback`, the docs say `last_assistant_message` holds the subagent's closing text, not the delivered report. [H] But changelog **v2.1.353**, newer than the installed v2.1.341, says: "Fixed `SubagentStop` hooks being unable to block a subagent that reports through `SubagentHandback` ...; `last_assistant_message` now holds that report." [C] On the installed version, a SubagentStop grounding check on a handback subagent may be unable to block, and may see the wrong text.

## Implications for the second hook (experiment 003)

- Read the answer from `last_assistant_message`, not from the transcript. Remember that after any block, from either hook, that field holds only the reply to the block. If the agent's reply to read-before-stop's block is "Reading those now..." and the agent then makes tool calls, the next firing sees the new final text, which is fine. But if the reply is a short text-only acknowledgement, the grounding hook will check that instead of the verdict.
- Keep your own block counter, as `read_before_stop.py` does, under a distinct reason prefix. Do not rely on `stop_hook_active`, because the other hook sets it too.
- The two hooks share the 8-continuation budget. Tool calls reset it, and both hooks usually cause tool calls (reading), so the global cap only bites when the agent keeps answering with text alone.
- When the cap overrides a block, or when any hook returns `continue: false`, `claude -p` returns `result: ""`. A rig that takes the verdict from `result` would record an empty answer.
- Make sure the grounding hook finishes well within its `timeout`. A timeout silently allows the stop.

## Harness (for reproduction)

`/tmp/twostop/.claude/settings.json` had two Stop matcher groups, each with one command hook: `python3 .../h.py A` and `python3 .../h.py B`. `h.py` logs its input keys, `stop_hook_active` and `last_assistant_message` to a JSONL file, sleeps `SLEEP_<name>` seconds, and then, depending on environment variables, blocks via JSON (up to `LIMIT_<name>` times, or on alternate firings), blocks via exit 2, returns `continue:false`, or exits 1. Runs: t1 both block; t2 alternating blocks with cap=3; t3 timeout; t4 exit-2 block plus `continue:false`; t5 exit-1 error plus block, with a tool call in the turn.
