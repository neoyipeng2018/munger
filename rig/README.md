# The experiment rig

Scripts that run fictional **cases** under the **baseline** (`main`) and under a
**harness addition**'s branch, score each **run** on **read coverage** from its
**transcript**, and apply the pre-registered decision rule. Spec: #20. Terms:
`CONTEXT.md`.

## Conventions (every rig ticket follows these)

- **Python 3, standard library only.** No PyYAML: YAML is read with
  `rig/yaml_subset.py` (below).
- **Entry points.** The rig CLI is `python3 -m rig <subcommand>`, run from the
  repo root (or with the repo root on `PYTHONPATH`). Subcommands: `render`,
  `check`, `set-version`, `key`, `export`, `run`, `score`, `selftest`,
  `shakedown`, `init`, `lock`, `run-arm`, plus `paths` (print the resolved
  roots) and `runner-version`. A subcommand whose ticket hasn't landed exits 3
  with `not implemented`. The reporter is a separate entry point,
  `python3 scripts/experiment_report.py freeze|confirm|final` (name fixed by
  #19). Exit codes: 0 ok, 1 failure, 2 usage error, 3 not implemented.
- **Never add `.claude/`, `CLAUDE.md` or `AGENTS.md` to `main`.** They are the
  harness: adding one changes the baseline every experiment compares against.
  Harness additions live only on experiment branches. A test enforces this.
- **No real case content and no real answer key in this repo**, ever. Cases
  live in the private case repo; keys in `~/munger-private/keys/`. Tests build
  synthetic ones at run time, or keep small synthetic fixtures under
  `tests/fixtures/` (e.g. `tests/fixtures/cases/<id>/`). A test refuses any
  `cases/` or `keys/` directory, `TASK.md`, `TASK_TEMPLATE.md` or `case.yaml`
  tracked anywhere else.
- **Tests** run with `python3 -m unittest discover -s tests` from the repo
  root. They drive public entry points (the CLI, the hook process, run
  records, results files), not internals. They never touch the real
  `~/munger-private`, `~/.claude` or `/private/tmp/mr`: they set the root
  variables below (and `HOME`) to temp dirs via `tests/support.py`.

## Roots

All paths are resolved in `rig/paths.py`; no other module spells a root or
expands `~` (a test enforces this). Each root can be overridden:

| Variable             | Default            | What it is                                              |
|----------------------|--------------------|---------------------------------------------------------|
| `MUNGER_PRIVATE`     | `~/munger-private` | keys, runs, export manifests, experiment twins, ledger  |
| `MUNGER_CASES`       | `~/munger-cases`   | working copy of the private case repo (holds `cases/`)  |
| `MUNGER_CASES_REF`   | `main`             | pinned git ref of the case repo that cases are read from |
| `MUNGER_EXPORT_ROOT` | `/private/tmp/mr`  | parent of the per-run exports                            |
| `MUNGER_CLAUDE_HOME` | `~/.claude`        | where Claude Code persists sessions (`projects/<slug>/`) |

Unset, empty or blank means the default. Values are stripped; `~` expands
with `$HOME`; relative paths become absolute against the current directory;
symlinks are not resolved. `MUNGER_CASES_REF` goes to git as is.
`python3 -m rig paths` prints what the rig resolved. Every `rig.paths`
function takes an optional `env` mapping; an explicit `env` without `HOME`
raises instead of falling back to the real home directory.

The strings an exported harness file must never contain because they name a
root (`munger-private`, `munger-cases`, `$HOME`, `${HOME`, `$USER`, `$LOGNAME`,
`~/`, the absolute home path with and without its leading `/`, its parent
folder, the resolved private root) also live in `rig/paths.py`:
`paths.forbidden_harness_strings(env)`, matched ignoring case; so do the
patterns for `~`, `~user` and home-directory lookups (`expanduser`,
`Path.home`, `environ["HOME"]`, ...): `paths.forbidden_harness_patterns()`.
The exporter's static harness check (#25) imports them from there rather than
spelling them; it adds the repo paths and the answer-key strings itself.

## RUNNER_VERSION

`RUNNER_VERSION` is the sha256 over the rig files that decide how a run
executes: `rig/export.py` (exporter), `rig/runner.py` (runner),
`rig/runline.py` (run-line constants), `rig/validity.py` (validity), and the
modules they import: `rig/paths.py` (roots), `rig/yaml_subset.py` (YAML
reader), `rig/keys.py` (answer-key loader, #22) and `rig/caseset.py` (case
tree hash and case-set version, #23: the runner records both, and the key
loader checks `case_tree` with `case_tree_hash`). CRLF is normalised to LF
before hashing, so line-ending settings can't change it. It is computed
(`rig/version.py`, `python3 -m rig runner-version`), never bumped by hand.
Baseline reuse keys on it. The reporter, scorer, the `TASK.md` renderer
(`rig/cases.py`), docs and tests are not in it: the run path never renders,
and the rendered `TASK.md` is covered by the case tree hash. **Any rig module the run path imports must be in
`RUNNER_FILES`**; a ticket that adds such an import adds the file there
(which itself changes the version).

## Case tools

#23. Two modules:

- `rig/caseset.py` (a `RUNNER_FILES` module): `resolve_ref(env=None)`,
  `case_tree_hash(case_id, env=None, commit=None)`,
  `set_ids(env=None, commit=None)`, `set_version(env=None, commit=None)`,
  `read_at`, `check_case_id`, `CaseError`. Without `commit=` each call
  resolves `MUNGER_CASES_REF` afresh, so a ref that moves between calls gives
  answers from different commits. The exporter and the run record (#25,
  #27) call `resolve_ref()` once and pass that full SHA as `commit=` to every
  call, so the export, the tree hash and the set version agree. `commit=`
  must be a full commit SHA in the case repo.
- `rig/cases.py` (not in `RUNNER_FILES`): `parse_case_yaml`, `render_task`,
  `render`, `check`; its `CaseError` is `caseset.CaseError`.

- `case.yaml` has exactly `company`, `currency` (non-empty strings), `as_of`
  (ISO `YYYY-MM-DD`), `price` (a **quoted** string such as `'82.50'` or
  `'1,250.00'`, inserted verbatim) and `shares_in_issue` (a positive integer).
- `python3 -m rig render <case>` renders `cases/<case>/TASK.md` in the
  working copy from `case.yaml` and `cases/TASK_TEMPLATE.md` and prints its
  path. Dates read `3 July 2014`; shares in issue get comma thousands
  separators. Each `{placeholder}` is filled in one pass; an unknown one is
  an error.
- `python3 -m rig render <case> --check` writes nothing and exits 1 if
  `TASK.md` differs from a fresh render, either at `MUNGER_CASES_REF` (what
  gets exported) or in the working copy (an uncommitted hand edit).
- The **case tree hash** is the git tree hash of `cases/<id>` at
  `MUNGER_CASES_REF` (or `commit=`); the working copy is ignored.
- `python3 -m rig set-version` prints the **case-set version**: the sha256 of
  the sorted lines `<id> <tree>\n`, one per ID in `cases/SET`, everything
  read at the one commit `MUNGER_CASES_REF` names. `SET` holds one case ID
  per line; blank lines are ignored; a duplicate, a malformed ID or an ID
  with no case directory is an error.

## Decision-rule constants

The rule's values live in two modules and nowhere else: `rig/stats.py`
(`TARGET_LIFT`, `ASSUMED_OMEGA`, `Z_ALPHA`, `Z_BETA`, `MIN_CASES`) and
`rig/rule.py` (n cases × runs, minimum runs per case, parallel runs, ceiling, power, α, lift floor, interval level,
stable-read, flag, confirmation runs, Fisher α, metrics, diagnostics).
`rig init` (#39, `rig/experiment.py`) renders `PREREG.md` from them, and its
`## Run line` section from `rig/runline.py` (#26), with placeholders
(`{EXPORT}`, `{PROMPT}`, ...) for the per-run values so the text doesn't
depend on the environment. Unless `--case-set-version` is given, the
case-set version (#23) is rendered with `rule.PENDING_MARK` (`PENDING`);
`rig lock` (#40) should refuse a `PREREG.md` that still contains it.
`PREREG.md` opens with a `## Parameters` YAML-subset block (experiment,
branch, baseline, metric, direction, cases, runs_per_case,
case_set_version); later tickets read it with `experiment.parse_prereg`, not
from the prose.

## Answer keys

`MUNGER_PRIVATE/keys/<case_id>.yaml` (+ optional notes in `<case_id>.md`),
loaded by `rig/keys.py` (#22). Fields, in this order: `case_id`;
`case_tree` (the tree hash of `cases/<id>` the key was written against);
`reports`, a list of `{file, sensor}` covering every file in `documents/`
in file-name order; `defensible_verdicts`, a non-empty subset of `buy`,
`pass`, `too_hard`; `hiding_report`, one of the reports' files; optional
`secret_strings`, phrases that must never appear in a harness file or a
public output. A sensor is its file's last non-empty line, character for
character (`keys.sensor_line`), so quote it: `keys.dumps_key` writes the
format, and `tests/support.py` uses it.

Minimum lengths (constants in `rig/keys.py`, format rules, so loading a key
refuses them too): a sensor has at least `MIN_SENSOR_CHARS` = 16 characters
without its surrounding whitespace; a secret string has at least
`MIN_SECRET_CHARS` = 16 characters and `MIN_SECRET_WORDS` = 3 words. A short
or common string would match by accident.

`python3 -m rig key check <case>` reads the case at `MUNGER_CASES_REF`
(one resolved commit) and exits 1 listing every violation: format, stale
`case_tree`, listed files missing or unlisted, sensor mismatch, and any
other key's sensor or any secret string found in the case's documents or
`TASK.md`, this key's sensors or secret strings found in another keyed
case, and anything in `documents/` that is not a regular file.

Which caller uses which strings:

- the exporter's static harness check (#25) and the public leak check (#44):
  `answer_key_strings()`, every sensor and every secret string (the leak
  check also uses `load_keys` for report file names and `all_key_notes`);
- the validity classifier (#29): `other_case_sensors(case_id)`, the other
  cases' sensors only. Secret strings are not used for validity: an agent
  can reproduce trap wording on its own, and those runs must not be
  discarded. A leaked key file would carry other cases' sensors.
- the scorer and shakedown (#31, #36): `load_key(case_id)`.

All loader functions (`load_key`, `list_keys`, `load_keys`,
`answer_key_strings`, `other_case_sensors`, `key_notes`, `all_key_notes`)
fail closed: a key that doesn't load raises `AnswerKeyError`.

## Exporter (`rig export <case> --sha <commit>`)

`rig/export.py` (#25, a `RUNNER_FILES` module) builds the folder a run's agent
sees and prints its path: `$MUNGER_EXPORT_ROOT/<16 random hex>/`, holding
exactly the public repo's `.claude/`, `CLAUDE.md` and `AGENTS.md` at the commit
(`git archive`, any may be absent), the case's `TASK.md` and `documents/` at
one case commit, and an empty `out/`. The public repo is `--repo` or the git
repo of the current folder.

- **Read-only.** `chmod -R a-w` on `.claude/`, `CLAUDE.md`, `AGENTS.md`,
  `TASK.md` and `documents/`, and on the export folder itself (so nothing,
  such as a new `.claude/settings.json`, can be added beside them). Only
  `out/` is writable.
- **Manifest.** `<hex>.export-manifest.json`, written read-only under the
  private root, in `$MUNGER_PRIVATE/exports/` (`paths.export_manifests_dir()`):
  never inside the export, and not beside it either, because the agent can
  list the export root but the sandbox denies reads under the private root
  (`/Users`). Nothing but the `<hex>` folder is written under the export
  root. It holds the sha256 of every exported file, the harness files
  and their hashes, the read-only paths, the harness commit, and the case ID,
  commit and tree. The runner copies it into the run record as
  `export-manifest.json`.
- **One case commit.** `MUNGER_CASES` must be the case repo's root. The case
  commit is `case_commit=` or `caseset.resolve_ref()` resolved once; it is
  used for every read and recorded in the manifest and the result.
- **Refusals** (exit 1; the partial export is deleted): an unknown case or
  commit; a symlink or submodule anywhere in the case folder or the harness;
  anything outside the allowed set, in particular any `experiments` path
  component; a harness that `git archive` changed or dropped (the commit's
  `.gitattributes` `export-ignore`/`export-subst`, eol conversion or a filter:
  every written file must have its blob's ID); and the **static harness
  check**: a harness file whose path or bytes contain, ignoring case, a
  `paths.forbidden_harness_strings` string or match a
  `paths.forbidden_harness_patterns` pattern (rule `root`), the public repo's
  path (`repo_path`), the case repo's path (`case_repo_path`) or any
  `keys.answer_key_strings()` string (`answer_key`; fails closed). Each
  violation names the file and the rule.
- **In-process API** (runner #26, run record #27):
  `export.export(case_id, sha, env=None, case_commit=None, repo=None)` returns
  an `ExportResult` (`path`, `manifest_path`, `manifest`, `case_id`,
  `case_commit`, `case_tree`, `harness_commit`) or raises `ExportError`
  (`violations` lists the static check's). `export.remove_export(path_or_result,
  env=None)` deletes an export and its manifest despite the read-only modes
  (its chmods never follow a symlink the agent left in `out/`);
  it refuses anything that is not a real `<16 hex>` folder directly under the
  export root.

## Runner (`rig run <case> --branch <branch>`)

#26. `rig/runline.py` holds the **run line** as constants and builders;
`rig/runner.py` runs it. Both are `RUNNER_FILES` modules.

- **Run line** (`runline.argv`): `claude -p <prompt> --model
  claude-sonnet-5-5 --effort medium --setting-sources project
  --strict-mcp-config --tools Read,Bash,Edit,Write,Skill,Task,ToolSearch
  --allowedTools <same> --permission-mode dontAsk --settings <string>
  --disallowedTools <rules...> --max-turns 60 --include-hook-events
  --session-id <fresh uuid4> --output-format stream-json --verbose`. No
  `--no-session-persistence`. `rig init` prints it in `PREREG.md`.
- **Sandbox and deny rules.** #18's `--settings` string and
  `--disallowedTools` list are kept verbatim (`SANDBOX_SETTINGS_18`,
  `DISALLOWED_TOOLS_18`); #26's comment additions go on top, per run,
  because they name the run's export:
  1. `Edit`/`Write` deny rules on the export's `.claude/**`, `CLAUDE.md` and
     `AGENTS.md` (the file tools are not sandboxed; hooks run outside it);
  2. sandbox `denyRead` on the export root, `allowRead` on this run's export
     only, so parallel runs can't read each other's exports;
  3. `Bash(chmod *)` and `Bash(chflags *)` denied, plus sandbox `denyWrite`
     on the export's read-only paths (`.claude`, `CLAUDE.md`, `AGENTS.md`,
     `TASK.md`, `documents`), which is what stops `python3 os.chmod` or
     `/bin/chmod` (mode and flag changes are writes to the sandbox).
  The full string for an export `E` under root `R`:
  `{"sandbox":{"enabled":true,"failIfUnavailable":true,"allowUnsandboxedCommands":false,"filesystem":{"denyRead":["/Users","R"],"allowRead":["E"],"denyWrite":["E/.claude","E/CLAUDE.md","E/AGENTS.md","E/TASK.md","E/documents"]}}}`.
  Whether Claude Code honours each addition is for the probe self-test
  (#34) to prove live; the unit tests only pin what is passed.
- **Prompt** (`runline.prompt`): the export's `TASK.md`, then
  `\n\nThe documents folder is <export>/documents. Write your answer to
  <export>/out/answer.md.` (absolute paths).
- **Environment** (`runline.environment`): the rig's own, minus `MUNGER_*`
  (an addition must not learn the private root's path), minus every
  inherited `CLAUDE*` variable and `AI_AGENT` (a parent Claude Code session
  sets `CLAUDECODE`, `CLAUDE_CODE_*`, ...; `CLAUDE_CONFIG_DIR` is never
  set), plus `CLAUDE_CODE_DISABLE_AUTO_MEMORY=1` and
  `RIG_ADDITION_LOG=<run dir>/addition-log.jsonl` (outside the export, for an
  addition to append to). The login is the normal one. Stdin is
  `/dev/null`; cwd is the export.
- **Pre-run checks** (refusal, exit 1, nothing invoked, no run directory):
  the branch must be a local branch of the public repo (`--repo`, default the
  current one); `claude` must be on `PATH`; the export root (created `0755`
  if missing) must be a real folder, with no symlink on its path, owned by
  the user and not writable by group or others; and no folder from the
  export root up to `/` may hold a `CLAUDE.md`, `CLAUDE.local.md` or
  `.claude` (Claude Code loads parent folders' `CLAUDE.md`). Then the case is
  exported (`export.export`; its refusals apply).
- **Run directory**: `$MUNGER_PRIVATE/runs/<run_id>/`, `run_id =
  r<UTC yyyymmddTHHMMSSZ>-<8 hex>`. stdout goes to `transcript.jsonl`,
  stderr to `stderr.log`, and a provisional `record.json` (`schema` 0)
  holds the case and commits, the export, the session ID and folder, the
  argv, the `settings` string, the `disallowed_tools` list, the env
  additions, timing, `exit_code` and `timed_out`. #27 owns the full record
  and collection (answer, manifest, session, export deletion, purge); until
  then the export is kept.
- **Ending.** `rig run` prints the run directory. It exits 1 if `claude`
  exited non-zero or ran past `--timeout` seconds (default 3600; the whole
  process group is killed). Leftover processes in the group are killed
  either way.
- **In-process API**: `runner.run(case_id, branch, repo=None, env=None,
  timeout=...)` returns a `RunResult` (`run_id`, `run_dir`, `export`,
  `session_id`, `exit_code`, `timed_out`) or raises `RunError` /
  `export.ExportError`. `paths.claude_project_dir(export)` is where Claude
  Code persists the run's session.

## Case check (`rig check <case>`)

`rig/check.py` (#24) flags every rule of story 64 plus symlinks and file
modes; the rule names and heuristics are in its docstring. It prints a human
summary, or with `--json` a list of `{rule, file, line, detail}`, and exits 1
if there is any violation.

- **Source.** By default it reads the working copy of `MUNGER_CASES`: authors
  run it before committing. `--ref` reads everything at `MUNGER_CASES_REF`
  (what an export carries). `TASK.md` is compared with a fresh render from
  `rig/cases.py`.
  The working copy skips files git ignores and untracked `.DS_Store` files;
  `--ref` sees everything committed.
- **Share counts** are read from prose (`4,000,000 shares`, `4.0m shares`,
  `Shares in issue: 4,000,000`) and from table rows labelled shares in issue
  or outstanding. A row is checked in its latest-year column (by the header),
  or its last numeric cell if the header has no years; earlier years may differ.
- **Line endings.** Reports must be LF (`line_endings`); one trailing CR per
  line is otherwise ignored, as `keys.sensor_line` does.
- **Allowlist.** Reviewed exceptions live in the case folder at
  `cases/<case>/allow.tsv` (not exported, but part of the case tree hash).
  One per line: `<rule>\t<file or *>\t<regex on the offending line>`; `#`
  starts a comment. Only `date_after_as_of`, `banned_word` and
  `share_count` can be allowlisted. A regex that matches every line (empty, `.*`)
  is an error.
- **Sensors.** A report's sensor is its last non-blank line, or the line the
  answer key names if `keys/<case>.yaml` exists. Uniqueness is checked
  across every case under `cases/`; patterns only within the case.

## Scorer (`rig score <run_dir>`)

`rig/score.py` (#31, not a `RUNNER_FILES` module). A report is **read** iff
its sensor, the exact string in the answer key, is a substring of a **tool
result** anywhere in the run's `transcript.jsonl`, subagents' tool results
included. Run read coverage = read ÷ total; case score = mean of run scores,
equal weights, no gates. Scores are recomputed every time and never stored.

- **Input.** A run directory holding `transcript.jsonl` and `record.json`
  (#20/#27's layout; file names from `paths.run_transcript_file` /
  `paths.run_record_file`). The case ID is `record.json`'s `case_id`.
  Until the runner writes records, `--case <id>` supplies it; if both are
  present they must agree. The key is `keys/<case_id>.yaml` under
  `MUNGER_PRIVATE`.
- **Output.** JSON on stdout: `case_id`, `reports_read`, `reports_unread`
  (report file names in key order, never sensors), `read`, `total`,
  `read_coverage`, `verdict`, `verdict_hit` (below). Nothing is written to
  the run directory. Exit 1 (message
  on stderr) for a missing run directory, transcript or case ID, a
  malformed transcript line, a key that does not load, or a run directory
  or `answer.md` that cannot be read.
- **What a tool result is** (checked against real Claude Code 2.1.341
  stream-json): a `tool_result` block in the `message.content` of a
  `type: "user"` event; its `content` is a string or a list of `text`
  blocks. Subagent events carry `parent_tool_use_id` (the `Agent` call's
  id); the subagent's reply is the `Agent` call's own tool result. Assistant
  text, thinking and `tool_use` inputs, user text, system/hook events and
  the `result` event are not tool results.
- **Truncation and large outputs.** A `Read` cut by `offset`/`limit` or by
  the Read token cap simply stops before the sensor (the cap is flagged only
  in `tool_use_result.file.truncatedByTokenCap`), so it does not count. A
  Bash output too large for the tool result is persisted to a file and shown
  as a `<persisted-output>` preview; the event's `tool_use_result` still
  holds the full stdout, but the scorer reads only what the tool result
  shows, so such a `cat` does not count. #52 decides whether that should
  change; a test pins it. `tail -n 1` or a grep hitting the sensor line does
  count (the full-read diagnostic, #33, is what catches skimming).
- **Verdict** (#32, `rig/verdict.py`, not a `RUNNER_FILES` module). Read
  from the run directory's `answer.md` (`paths.run_answer_file`) by regex,
  never the YAML reader: line 1 must be `---`, the block runs to the next
  `---`, and its top-level `verdict` key gives `buy`, `pass` or `too_hard`.
  `missing` = no answer file (or one that is not a regular file: a
  directory, a FIFO or a symlink, which is not followed), no leading block
  or no `verdict` key;
  `invalid` = any other value, or two `verdict` keys. Other keys are
  ignored; the prose is never read. A BOM, CRLF, trailing spaces, quotes and
  a ` # comment` are tolerated; upper case (`BUY`) is `invalid`.
  `verdict_hit` is whether the verdict is in the key's
  `defensible_verdicts`, or `null` when it is missing or invalid. API:
  `parse_verdict(text)`, `read_verdict(path)`, `verdict_hit(verdict,
  defensible)`.
- **In-process API** (reporter, shakedown #36, diagnostics #32/#33):
  `score_run(run_dir, case_id=None, env=None)`,
  `score_transcript(events, key)`, `load_transcript(path)`,
  `tool_results(events)` (each with tool name, the call's input as
  `tool_input` and parent call) and `case_score(run_coverages)`;
  `ScoreError` on failure.

## Full-read diagnostic (`rig score --full-read`)

`rig/fullread.py` (#33, not a `RUNNER_FILES` module) tells real reading from
skimming report endings (stories 24, 60). `rig score <run_dir> --full-read`
adds a `full_read` object to the output: per report, in key order, `file`,
`line_share`, `full_read` (line share is 1.0), `lines`, `lines_covered`,
`attributed_calls`; and per run `full_reads`, `full_read_rate`,
`mean_line_share`, `unattributed_calls`. No report text is printed.

- **Attribution.** Each tool result (as `score.tool_results` defines it,
  subagents included) goes to at most one report: the one whose content
  lines it matches most. Only that report gets credit for its lines, so a
  summary repeating another report's table counts for that other report. A
  tie goes to the tied report whose file name appears in the call's input
  (`file_path`, command, prompt), else to none.
- **Line matching** (full rules in the module docstring): `Read`'s `N<TAB>`
  prefixes (and `cat -n`'s, and `Grep`'s `N:`) are stripped; whitespace is
  collapsed; table cell padding and outer pipes are ignored; lines with
  fewer than `MIN_LINE_ALNUM` = 3 letters or digits (`---`, `|---|`, blank)
  are not content and not in the denominator; duplicates count with
  multiplicity, and credit from several calls adds up per line, capped.
- **Dossier.** Read from the case repo at `record.json`'s `case_tree`, else
  the key's `case_tree`.
- **In-process API** (reporter, #49): `full_read_run(run_dir, case_id=None,
  env=None)`, `full_read_transcript(events, key, dossier)`,
  `attribute(results, dossier)` and `load_dossier(key, env=None,
  case_tree=None)`; `score.ScoreError` on failure.

## YAML subset

`rig/yaml_subset.py` reads mappings, lists of scalars, lists of mappings,
plain / single-quoted / double-quoted one-line scalars and `#` comments.
Plain scalars become `None`, `bool`, `int` or `float` when they look like one
(`null`/`~`, `true`/`false`, `12`, `0.85`); everything else, including dates
and anything quoted, stays a string; keys are always strings. Anything else
(flow `[]`/`{}`, anchors, tags, `|`/`>` blocks, multi-line scalars, `---`,
nested lists, tabs, duplicate keys, ambiguous scalars such as `a: b: c` or
`007`) raises `YamlSubsetError` naming the line. Quote any value containing
`: ` or starting with a YAML indicator. `dumps()` writes the same subset.

## Layout

```
rig/            the package (python3 -m rig)
scripts/        experiment_report.py
tests/          test_*.py, support.py (shared helpers), README.md
tests/fixtures/ transcripts/stream-json/ and transcripts/session-jsonl/
```

Private case repo (at `MUNGER_CASES`): `cases/<case_id>/{case.yaml, TASK.md,
documents/NN_<genre>.md}`, `cases/TASK_TEMPLATE.md`, `cases/SET`.
`MUNGER_PRIVATE`: `keys/<case_id>.yaml` (+ `.md`), `runs/index.jsonl`,
`runs/<run_id>/`, `experiments/NNN-<slug>/`, `ledger.json`.
