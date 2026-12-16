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
  `Write` input and the `result` event (none counts);
- `persisted`: 01 `cat` whose output was persisted (`<persisted-output>`
  preview without the sensor; `tool_use_result` has the full stdout), 02's
  last line via `tail -n 1` (only 02 counts).
