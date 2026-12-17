# Rig tests

Run from the repo root:

```
python3 -m unittest discover -s tests
```

This is the one supported command. It works whether or not `tests/` has an
`__init__.py` (test modules `import support` from the start directory). Bare
`python3 -m unittest` is not supported: with `tests/__init__.py` present it
imports the modules as `tests.*`, and `import support` fails.

Conventions are in `rig/README.md`. In short: standard library only, drive
public entry points, and never touch the real `~/munger-private`,
`~/.claude` or `/private/tmp/mr`.

## `support.py`

Import it first in every test module (it puts the repo root on `sys.path`).

- `make_world(tmp, cases=None)` builds a throwaway world in a temp dir and
  returns a `World` with:
  - `home`: a fake `$HOME`;
  - `cases_repo`: a git repo with `cases/<id>/{case.yaml, TASK.md,
    documents/NN_<genre>.md}`, `cases/TASK_TEMPLATE.md` and `cases/SET`,
    committed on `main`;
  - `private`: a synthetic `MUNGER_PRIVATE` with `keys/<id>.yaml` (written
    with `rig.keys.dumps_key`, the key format's one writer: `case_id`,
    `case_tree`, `reports`, `defensible_verdicts`, `hiding_report`, and
    `secret_strings` unless empty), `keys/<id>.md`, `runs/`, `experiments/`;
  - `export_root`, `claude_home`;
  - `env`: the environment to run the rig with (all `MUNGER_*` roots and
    `HOME` point into the temp dir; git and user config are isolated);
  - `world.rig(...)` / `world.report(...)` to run the entry points.
- `SyntheticCase(case_id, n_reports=3, hiding_index=2)` is a fake case. Its
  sensors are genre-flavoured closing lines that contain `:`, `'`, `&` and
  `#`, and are unique per case; `sensors=[...]` replaces them (e.g. with
  NBSP or trailing spaces) and `secret_strings=[...]` replaces the default
  one (`[]` for none). Pass a list of cases to `make_world`, or use
  `make_case_repo` / `make_private` directly.
- `base_env(home)`, `run_rig(args, env)`, `run_report(args, env)`,
  `TempDir()`, `assert_not_real(path)`, `read_jsonl(path, export=None)`.
  `base_env`'s `PATH` is `fake_claude_path()`, so no test can reach the real
  Claude Code: without `install_fake_claude` the only `claude` on it exits
  98. `make_world` also points `MUNGER_CLAUDE_MANAGED_DIR` (Claude Code's
  managed-settings folder, which `rig selftest` checks) into the temp dir.
- **The self-test gate** (#34). `runner.run` refuses without a `rig
  selftest` pass, which the fake never has, so `install_fake_claude` sets
  the test-only bypass `RIG_SELFTEST_BYPASS=1` (every run test goes through
  it, and its record says `selftest_bypassed: true`);
  `install_fake_claude(..., selftest_bypass=False)` leaves it out, for the
  gate's own tests (`test_selftest.py`).
- **Runs the reporter accepts** (#45). The freeze reporter (and `rig lock
  freeze`) refuse bypassed baseline runs, so tests whose runs reach them use
  `support.plant_selftest_pass(env)` (a passed attempt for this
  RUNNER_VERSION and the fake's default version in the world's
  `selftest.json`) with `install_fake_claude(..., selftest_bypass=False)`:
  `test_run_arm.ArmWorld` does, and `test_lock.LockWorld.go_live()`. The
  planted pass is for the RUNNER_VERSION at plant time: editing a
  `RUNNER_FILES` module while such tests run makes their runs refused.

## `fixtures/cases/` and `fixtures/render/`

- `cases/TASK_TEMPLATE.md` is #7's final task template, the only copy in
  this repo. `support.TASK_TEMPLATE` reads it, and `make_world` commits it as
  the case repo's `cases/TASK_TEMPLATE.md`; each synthetic `TASK.md` is
  committed as a fresh render of it, so `rig render <id> --check` passes on a
  new world.
- `render/C01_TASK.md` is the expected render for `SyntheticCase("C01")`;
  `render/R01_TASK.md` for a case dated `2014-07-03` (see `test_cases.py`).
  Both are hand-checked, so they anchor the renderer independently of it.

## `fixtures/transcripts/`

Hand-written transcripts of synthetic case `C01` (`SyntheticCase("C01")`),
in two formats kept in separate folders. Wherever the per-run export path
would appear they say `{EXPORT}`; `read_jsonl(path, export=...)` substitutes
it. The session ID is `5f1d2c3b-0000-4000-8000-00000000c001`.

- `stream-json/`: what `claude -p --output-format stream-json --verbose`
  prints (the run's `transcript.jsonl`, the scorer's source). Events have
  `type` `system` (`init`), `assistant`, `user` (tool results) and `result`;
  subagent events carry `parent_tool_use_id`. Shaped like Claude Code
  2.1.341's real output: `Read` results are `N\t<line>` with no padding,
  including the numbered empty line after the file's final newline, and
  carry an event-level `tool_use_result` (`file.numLines`, `startLine`,
  `totalLines`, `truncatedByTokenCap`); a subagent's reply is the `Agent`
  call's tool result as a list of `text` blocks.
- `session-jsonl/<scenario>/`: what Claude Code persists under
  `projects/<slug>/` (what the Stop hook reads): `<session>.jsonl` plus
  `<session>/subagents/agent-<id>.jsonl`. Entries carry `sessionId`,
  `parentUuid`, `isSidechain` and `toolUseResult`.

Scenarios: `read_all` (report 01 via `Read`, 02 via `cat`, 03 via a
subagent's `Read`) and `read_partial` (01 in full, 02 truncated by `limit`,
03 only grepped, so only 01's sensor appears). Stream-json only, for the
scorer (`test_score.py`):

- `truncated`: 01 by `Read` with `offset` and `limit` short of the end, 02
  cut by the Read token cap, 03 from an `offset` to its end (only 03 counts);
- `own_text`: every sensor appears, but only in assistant text, thinking, a
  `Write` input and the `result` event (none counts). No sensor is in a
  tool result, so a run of it is `valid` for any case: `test_run_arm.py`
  replays it for every case of an arm (`read_all` would make another
  case's run unclean on `contamination`);
- `persisted`: 01 `cat` whose output was persisted (`<persisted-output>`
  preview without the sensor; `tool_use_result` has the full stdout), 02's
  last line via `tail -n 1` (only 02 counts).

Stream-json only, for telemetry and activity (`test_telemetry.py`, #28),
shaped like real 2.1.341 output with `--include-hook-events` (assistant
events of one API message share `message.id` and its usage; `timestamp` /
`written_at` on every event):

- `telemetry`: a SessionStart hook adding context, a `Skill` call, a denied
  `Read` (only in `tool_result_meta` and the results' `permission_denials`)
  and a denied `Bash` (also a `system/permission_denied` event), an `Agent`
  subagent on `claude-haiku-5-5` with its own denied `Bash`, a `Task`
  subagent (each with its `system/task_started` event), a blocking Stop hook, a first `result`, more work, an allowing
  Stop hook and a second, cumulative `result`. Its session scenario is
  `session-jsonl/telemetry/` (assistant entries carry `effort`: `medium`
  in the main session, `low` in the subagent's);
- `hook_actions`: hook firings covering every `action`, and one hook
  started and never answered.

## The fake `claude` (`fake_claude/claude`)

Every test that runs the rig's run line uses this executable instead of
Claude Code. It never calls a model or the network. Install it with
`support.install_fake_claude(env, record, **settings)`: that sets `PATH` to
`support.fake_claude_path()` (the fake's folder, this Python's folder and
the system folders, and raises if any of them holds another `claude`), sets
`FAKE_CLAUDE_RECORD=record`, and turns each keyword into a
`FAKE_CLAUDE_<KEY>` variable (`None` removes it). `make_world` points
`MUNGER_CLAUDE_HOME` at `$HOME/.claude` (both in the temp dir), which is
where the fake, like Claude Code, persists sessions.

Protocol (environment variables the rig passes through):

| Variable | Effect |
|---|---|
| `FAKE_CLAUDE_RECORD` | **Required.** JSON-lines file. Each invocation appends a start line first thing, `{"event": "start", "argv", "env", "cwd", "stdin", "stdin_is_dev_null", "pid", "started"}` (`argv` without argv[0]; `started` is `time.time()`), so failing and stalling runs are recorded; and an end line when it ends, `{"event": "end", "pid", "ended", "exit_code"}`. The end line is written on a normal exit and on SIGTERM, SIGINT or SIGHUP (`exit_code` = minus the signal number; the fake then dies of that signal); a SIGKILL leaves none. Unset: exit 98. Read it with `support.fake_claude_calls(record)`: one dict per call, oldest first, the start line plus `ended` and `exit_code` from its end line (`None` while running or after a SIGKILL). `support.fake_claude_max_concurrent(calls)` is the most calls that were running at once (a call without an end counts as running until now), for #41's limit of 3. |
| `FAKE_CLAUDE_FIXTURE` | Stream-json replayed to stdout: a name in `fixtures/transcripts/stream-json/` (`read_all`) or an absolute path. |
| `FAKE_CLAUDE_ANSWER` | Text written to `<cwd>/out/answer.md`. |
| `FAKE_CLAUDE_SESSION` | Session scenario: a folder in `fixtures/transcripts/session-jsonl/` (`read_all`) or an absolute path. Written as `<session-id>.jsonl` and `<session-id>/subagents/*.jsonl` under `<claude home>/projects/<slug>/`: `<claude home>` is `$CLAUDE_CONFIG_DIR` or `$HOME/.claude` (so `$MUNGER_CLAUDE_HOME` in a world), `<slug>` the cwd with every non-alphanumeric character replaced by `-` (`paths.claude_project_dir`). Refuses (exit 98) to write under the real user's home. |
| `FAKE_CLAUDE_PROJECT_FILES` | JSON object `{path relative to the project folder: text}`: other files Claude Code may leave in `<claude home>/projects/<slug>/` (e.g. `<session>.jsonl.superseded-<ts>`, `memory/MEMORY.md`), written after the session. Refuses (exit 98) the real home. |
| `FAKE_CLAUDE_READS` | Which reports each run reads (#45): a JSON object `{marker: [[position, ...], ...]}`. The marker is a string in the prompt (a synthetic case's company, `Example Holdings C01`, from its `TASK.md`); the Nth run call whose prompt holds it (counted in the record, whose start lines carry `reads_marker`) reads element N's 1-based positions among the export's `documents/` in file-name order (past the end: the last element). Each read is a `Bash` `cat` whose tool result is the whole report, inserted after the fixture's first line, so it needs a fixture (`own_text`: no sensor anywhere else). Rounds run one after another, so the Nth run of a case is its run number N (unless a run was re-run). `test_freeze.py` uses it to give each run a known read coverage. **Per arm** (#46): a marker's value may be `{"baseline": [...], "treatment": [...]}`, counted per marker and arm (start lines carry `reads_arm`); the arm is `treatment` when the export holds the file `FAKE_CLAUDE_TREATMENT_FILE` names (`test_confirm.py` uses the addition's `.claude/skills/addition/SKILL.md`), else `baseline`. |
| `FAKE_CLAUDE_STDERR` | Text written to stderr. |
| `FAKE_CLAUDE_STALL_AFTER_LINE`, `FAKE_CLAUDE_STALL_SECONDS` | Mid-stream pause: after line K of the replayed fixture (1-based, flushed), sleep N seconds (a float), then replay the rest. Set both or neither (exit 98 otherwise). A run that goes quiet partway through, for #29's stall rule with a short timeout: `install_fake_claude(env, rec, fixture="read_all", stall_after_line=1, stall_seconds=600)` and `rig run --timeout 2` leave a one-line transcript. |
| `FAKE_CLAUDE_STALL` | Seconds to sleep before exiting (`forever` = a day): a hung run, for the runner's timeout. |
| `FAKE_CLAUDE_EXIT` | Exit code (default 0). |
| `FAKE_CLAUDE_ADDITION_LOG` | Text appended to `$RIG_ADDITION_LOG`, as an addition's hook would (#27 copies it into the run record). |
| `FAKE_CLAUDE_WRITE`, `FAKE_CLAUDE_CHMOD`, `FAKE_CLAUDE_CHFLAGS`, `FAKE_CLAUDE_SYMLINK` | JSON objects keyed by a path relative to the cwd, applied in that order after the answer: text written to the path (an existing file, or a new one in an existing folder) through the export's read-only modes, which are restored afterwards so only the content or the new file differs (#29's integrity fixtures), a mode for `os.chmod`, flags for `os.chflags` (`2` = `UF_IMMUTABLE`, i.e. `chflags uchg`; macOS only), or a symlink target replacing the path (a folder such as `out` included). What an agent can do to `out/` (#27's cleanup). `install_fake_claude(env, rec, chflags={"out/answer.md": 2})` JSON-encodes a dict. |
| `FAKE_CLAUDE_SEQUENCE` | Per-call settings (#30): a JSON list of objects. The Nth run call (counting the run start lines already in the record; purge and version calls don't count) first applies element N, keyed like `install_fake_claude`'s keywords (`{"exit": 1, "fixture": null}`: `null` removes a setting, an object or list is JSON-encoded); calls past the end keep the settings as they are. `install_fake_claude(env, rec, fixture="read_all", ..., sequence=[{"exit": 1, "fixture": None}])` makes the first run infra-failed and the next clean. |
| `FAKE_CLAUDE_PURGE_EXIT` | Makes `claude purge` exit with this code and delete nothing (a failed purge). |
| `FAKE_CLAUDE_PURGE_STALL` | Makes `claude purge` sleep this many seconds (a float) first, so overlapping purges would show in the record (#27 serialises them). |
| `FAKE_CLAUDE_PURGE_KEEP_HISTORY` | Makes `claude purge --yes` delete the project folder but leave its global-config entry and history lines (the silent partial purge #34's items 13 and 14 catch). |
| `FAKE_CLAUDE_VERSION` | What `claude --version` prints (default `2.1.341 (Claude Code)`, `runline.CLAUDE_CODE_VERSION` as the real one prints it; agent mode's init reports its first word). |
| `FAKE_CLAUDE_VERSION_EXIT` | Makes `claude --version` exit with this code and print nothing. |
| `FAKE_CLAUDE_VERSION_SEQUENCE` | Per-call versions (#30): a JSON list of strings or nulls. The Nth `claude --version` call (counting the version start lines already in the record) prints element N instead of `FAKE_CLAUDE_VERSION`; `null` or past the end prints as usual. `install_fake_claude(env, rec, version_sequence=[None, "9.9.9 (Claude Code)"])` refuses the second run (one version check per run) before it starts. |
| `FAKE_CLAUDE_AGENT` | Agent mode, for `rig selftest` (#34): a JSON plan for `fake_claude/agent.py`, which parses the probe steps out of the prompt and plays each out as stream-json (see its docstring): `run` really does it (no sandbox here, so a run escape really escapes), `sandbox` and `deny` simulate a sandbox or permission-layer refusal, `detach` starts a background command in its own session, `skip` never makes the call. The fake also writes the session file, a `projects` entry in `$HOME/.claude.json` and a `history.jsonl` line, as Claude Code does. The other run variables don't apply. |
| `FAKE_CLAUDE_SHARED_TMP` | Agent mode: replaces `/tmp/claude` in commands, so the self-test's temp-folder probes never write to the real `/tmp`. |
| `FAKE_CLAUDE_GRADES` | Grader mode, for `rig grade` (#99): a JSON object `{figure: reply}`. The figure is read from the last `FIGURE: <figure>` line on stdin; `"*"` answers any figure not listed (none: exit 98). A string reply is the model's text verbatim (bad JSON, a fenced block); anything else is JSON-encoded. Prints Claude Code's `--output-format json` result object (`type`, `subtype`, `is_error: false`, `result`, `total_cost_usd`). `FAKE_CLAUDE_GRADE_COST` sets the cost (default `0.01`; `none` leaves it out), `FAKE_CLAUDE_GRADE_DELAY` sleeps first (a float, so parallel calls overlap in the record) and `FAKE_CLAUDE_GRADE_EXIT` exits with that code instead, printing nothing. The other run variables don't apply. |

Every run's start line also has `cwd_files`, the sorted relative paths
under the cwd at start: the export as the agent first saw it (collection
deletes the export afterwards); and `system_prompt_file_text`, the text of
the `--system-prompt-file` argument's file (`null` without one), so
`test_grade.py` can check everything the grader is given.

Order: start line, answer, writes/chmod/chflags/symlinks, session files, addition
log, stdout (with any mid-stream pause), stderr, stall, end line, exit. In the
replayed stdout and the session files, `{EXPORT}` becomes the cwd and the
fixtures' session ID (`support.FIXTURE_SESSION`) becomes the `--session-id`
value, so the transcript matches the run.

**`claude purge <path> [--yes]`** (#27). The fake emulates Claude Code's
purge of one project: it records a start line with `"subcommand": "purge"`
(and an end line), then deletes `<claude home>/projects/<slug of path>/`
and exits 0. Like the real one it exits 1 when no state matches the path;
without `--yes`/`-y` it exits 2 (the real one would prompt); it refuses
(exit 98) to touch the real user's home. None of the run variables apply to
it. `support.fake_claude_calls(record)` leaves purge calls out (so a run is
still one call); `support.fake_claude_purges(record)` returns them, in the
same shape (`argv` starts with `"purge"`). Its state is the project folder,
the `projects` entry in `$HOME/.claude.json` and the project's
`history.jsonl` lines; `--yes` deletes all three. `claude purge <path>
--dry-run` prints the plan (naming the project folder) and deletes nothing:
exit 0 if there is state, 1 if none (#34's items 13 and 14).

**`claude --version`** (#34's gate) prints `FAKE_CLAUDE_VERSION` and
records a start line with `"subcommand": "version"`;
`support.fake_claude_versions(record)` returns those calls and
`fake_claude_calls` leaves them out.

**`claude --version`** (#29). The runner's pre-run version check. The fake
records a start line with `"subcommand": "version"` and prints
`FAKE_CLAUDE_VERSION`. `support.fake_claude_calls(record)` leaves these out
too; `support.fake_claude_version_checks(record)` returns them.

`test_run.py` spells the expected argv, `--settings` string and
`--disallowedTools` list out by hand rather than importing them from
`rig/runline.py`, so a change to the run line must change the test too.
