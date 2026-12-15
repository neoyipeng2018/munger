# Does the clean-baseline recipe keep user config out of runs?

Resolves issue #13 (map: #2). Claude Code 2.1.341, macOS, 2026-12-15, signed in with a claude.ai subscription. Scripts: `research/clean-baseline-canary/`. The raw `stream-json` logs are in `~/munger-private/smoke/issue-13/`; they stay out of the repo because they list the account's connectors and plugins.

## Method

Temporary canaries were planted at user level: `~/.claude/CLAUDE.md`, `~/.claude/rules/`, a skill in `~/.claude/skills/`, an agent in `~/.claude/agents/`, and a `SessionStart` hook in `~/.claude/settings.json`. Each one asks the model to end its answer with a distinct token, or names itself in the `system/init` event. The account's own enabled plugins, claude.ai-synced plugins and claude.ai connectors served as natural canaries. Each run started from `env -i` (a clean environment) in a scratch git repo. The same prompt asked the model to list the tokens it had been told to end with, plus its skills and agents. The canaries were removed and `settings.json` was restored afterwards.

## Results

| Run | Flags | User canaries | Project canaries | Connectors / user plugins | Auto memory |
|---|---|---|---|---|---|
| A, control | `--model sonnet --effort medium` only | **all fired** (MD, rule, hook, skill; agent listed) | n/a | **all loaded** (claude.ai connectors, synced plugins, enabled plugins) | on |
| B | `--setting-sources project --strict-mcp-config --allowedTools … --permission-mode dontAsk` + `CLAUDE_CODE_DISABLE_AUTO_MEMORY=1` | **none** (the hook did not run) | n/a | **none** | off (`memory_paths` absent) |
| D | B + project CLAUDE.md / skill / agent / SessionStart hook | none | **all loaded and fired** | none | off |
| E | D + `--tools "Read,Write,Glob,Grep"` | none | MD and hook fired. The skill cannot fire (no `Skill` tool) | none | off |
| Full recipe | adds a fresh `CLAUDE_CONFIG_DIR` | **not run**: `Not logged in · Please run /login` (`api_error: no_credential`) | | | |

## Answer

- **User-level config is excluded by `--setting-sources project` + `--strict-mcp-config` alone**, with no `CLAUDE_CONFIG_DIR`. That covers user CLAUDE.md, rules, skills, agents, hooks, enabled and claude.ai-synced plugins, and claude.ai connectors. The extension-point research expected only `CLAUDE_CONFIG_DIR` to do this; on 2.1.341 it is not needed.
- **A fresh `CLAUDE_CONFIG_DIR` breaks subscription auth.** It would need `ANTHROPIC_API_KEY` or `CLAUDE_CODE_OAUTH_TOKEN` from `claude setup-token`. It is redundant, so drop it from the recipe.
- **Project config still loads** under these flags: CLAUDE.md, skills, agents, and `.claude/settings.json` hooks in an untrusted folder in `-p`. The harness under test reaches the run.
- **`--allowedTools` does not narrow the tool list.** Bash, Edit, WebSearch, Task, Skill and the rest stay in context; `dontAsk` only denies calls that aren't pre-approved. `--tools` narrows it. It also removes `Skill`/`Task`, which silently disables any skill or subagent addition.
- **Still present and identical on every branch:** bundled skills and builtin plugins (`cc-plugin-*`). They are not a confound between branches, but they are in context. `disableBundledSkills` could strip them.
- The `system/init` event is sufficient telemetry to assert cleanliness: check `mcp_servers == []`, the plugin list (builtins only), skills and agents (bundled plus project only), and the absence of `memory_paths`.

## Recommended run line

```bash
CLAUDE_CODE_DISABLE_AUTO_MEMORY=1 \
claude -p "$(cat TASK.md)" \
  --model sonnet --effort medium \
  --setting-sources project \
  --strict-mcp-config \
  --tools "<fixed rig tool list>" --allowedTools "<same list>" \
  --permission-mode dontAsk \
  --no-session-persistence \
  --output-format stream-json --verbose < /dev/null > run.jsonl
```

Pass `< /dev/null`, or `-p` waits 3 s for stdin. Have the rig assert on the init event and refuse to score a run that shows a user-level skill, agent, plugin, MCP server or memory path.
