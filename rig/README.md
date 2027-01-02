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
  `shakedown`, `init`, `lock`, `run-arm`, `leak-check`, plus `paths` (print
  the resolved roots) and `runner-version`. A subcommand whose ticket hasn't landed exits 3
  with `not implemented`. The reporter is a separate entry point,
  `python3 scripts/experiment_report.py freeze|confirm|final` (name fixed by
  #19). Exit codes: 0 ok, 1 failure, 2 usage error, 3 not implemented.
- **Never add `.claude/`, `CLAUDE.md` or `AGENTS.md` to `main`.** They are the
  harness: adding one changes the baseline every experiment compares against.
  Harness additions live only on experiment branches. A test enforces this
  (`tests/test_repo_hygiene.py`; it skips itself on an experiment arm,
  `coverage-*` or `exp/*`, which carries its harness by design).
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
`rig/runline.py` (run-line constants), `rig/collect.py` (collection and
the run record, #27), `rig/telemetry.py` (the record's telemetry and
activity list, #28), `rig/validity.py` (validity, #29), `rig/lock.py` (the
PREREG/FREEZE gate, #40), and the
modules they import: `rig/verdict.py` (the verdict parser, for validity's
`no_verdict` flag), `rig/paths.py` (roots), `rig/yaml_subset.py` (YAML
reader), `rig/keys.py` (answer-key loader, #22) and `rig/caseset.py` (case
tree hash and case-set version, #23: the runner records both, and the key
loader checks `case_tree` with `case_tree_hash`). The one exception is
`rig/version.py` itself, which the runner imports to record the version: it
is the hash, not part of what is hashed. CRLF is normalised to LF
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

The rules' values live in two modules and nowhere else: `rig/stats.py`
(`TARGET_LIFT`, `ASSUMED_OMEGA`, `Z_ALPHA`, `Z_BETA`, `MIN_CASES`) and
`rig/rule.py` (n cases × runs, minimum runs per case, parallel runs, ceiling, power, α, lift floor, interval level,
stable-read, flag, confirmation runs, Fisher α, metrics and their
descriptions, the secondary metric, diagnostics, and the margin rule's
constants).

**Two named rules** (#120 §5, #132). A PREREG names one; `rig init --rule`
picks it (default `sign_flip`):

- `sign_flip` (#11): power re-check (at least `stats.MIN_CASES` cases), an
  exact one-sided sign-flip test at `ALPHA`, the `LIFT_FLOOR`, the
  `CEILING` stop and the stable-read veto. It decides on `read_coverage`.
  The defensible-verdict hit rate (#106) is its pre-registered **secondary**
  metric, reported with no vote: as a primary, a run-level 0/1 score under
  the power re-check's sizing (`stats.TARGET_LIFT`, `stats.ASSUMED_OMEGA`)
  can need several times the cases a set holds, so making it primary means
  re-deriving the rule's sizing, not a metric switch.
- `margin` (#115): decides on `trap_correct`. A **Win** needs a mean lift
  of at least `MARGIN_LIFT` (15 points), at least `MARGIN_FIXED_SHARE`
  (half) of the baseline's missed trap-runs fixed (pooled over cases), no
  case below its baseline, and no veto. Ceiling stop at `MARGIN_CEILING`
  (85%) of the target metric. Guards: G1 `key_figure_errors` vetoes if a
  case's treatment errors over its runs exceed the baseline's by
  `G1_VETO_EXCESS` (2); G2 `defensible_verdicts` vetoes if a case's count
  falls by `G2_VETO_DROP` (2); G3 `stable_read` is #11's flag-then-confirm,
  unchanged; G4 `cost` is a flag only (flagged when the treatment's median
  cost per run rises by more than `G4_COST_RISE`, 50%, #114). A trap-level
  exact sign-flip p (`MARGIN_REPORT_TEST`) is reported with no vote. No power
  re-check and no `MIN_CASES`: 3 cases (`MARGIN_N_CASES`, the default under
  margin) are allowed. It also decides on `named` (#160, below).

`rule.RULE_METRICS` and `rule.RULE_GUARDS` pair each rule with its metrics
and guards; `rig init` refuses any other pairing (exit 2). A metric whose
scorer needs something of the answer keys (`trap_correct`: a primary trap;
`named`: a `<case>.risk.json`; `metrics.check_key_supports`) needs `--case-set-version`, which must be the
version of `cases/SET` at `MUNGER_CASES_REF`; `rig init` refuses (exit 1)
if any of the first n cases (sorted, the ones `rig run-arm` runs) has a key
that can't be scored. Freeze, confirm and final apply the rule the PREREG
names (#133; *Freeze*, *Confirm* and *Final* below).
`rig init` (#39, `rig/experiment.py`) renders `PREREG.md` from them, and its
`## Run line` section from `rig/runline.py` (#26), with placeholders
(`{EXPORT}`, `{PROMPT}`, ...) for the per-run values so the text doesn't
depend on the environment. Unless `--case-set-version` is given, the
case-set version (#23) is rendered with `rule.PENDING_MARK` (`PENDING`);
`rig lock` (#40) refuses a `PREREG.md` whose `case_set_version` or `## Run
line` section is still pending (only those fields: free text may say it).
`PREREG.md` opens with a `## Parameters` YAML-subset block (experiment,
branch, baseline, metric, direction, rule, guards, cases, runs_per_case,
case_set_version); later tickets read it with `experiment.parse_prereg`, not
from the prose. A block without `rule` and `guards` (001's, written before
#132) parses as `sign_flip` with its guards; the metric must be one the rule
decides on and the guards exactly the rule's, or parsing fails (so `rig
lock` refuses a hand edit that pairs them otherwise). The metric's
description in `## Target metric and direction` is `rule.METRIC_TEXT`.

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

Two more optional fields (#120, #126) hold the grounding truth:
`key_figures`, a mapping of each key figure the task asks for to its true
value (a number, or `n/a` when the dossier can't give it), and `traps`, a
list of `{id, kind, figures, bait}` (kind `omitted`, `misattributed` or
`stale`; `figures` the key figures taking the bait spoils; `bait` the wrong
value it leads to). `traps` needs `key_figures`; an omitted trap's figures
are `n/a`; and **a bait within tolerance of a targeted figure's truth is
refused** (tolerance `keys.within_tolerance`: max(2% of |truth|, 0.5 for a
`_pct` or `_pp` figure, 0.1 for a `_x` figure)), so no answer can be both right and bait. These are
format rules: `load_key` and `rig key check` both refuse a violation. The
traps live in the key, not beside it, so they are format-checked with it
and read through the one loader that fails closed.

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

- the exporter's static harness check (#25): `answer_key_strings()`, every
  sensor and every secret string; the public leak check (#44) uses
  `load_keys` for the same strings and the report file names, and reads
  every `keys/*.md` itself (not `all_key_notes`, which skips notes without a
  key);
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
  and their hashes, the read-only paths, every path's mode and file flags
  (`modes`, `flags`: `{relative path: value}`, `.` for the export folder),
  the harness commit, and the case ID, commit and tree. The runner copies it into the run record as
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
  and any user file flags the agent set (`chflags uchg`; its chmods and
  chflags never follow a symlink the agent left in `out/`), and raises if
  anything is left;
  it refuses anything that is not a real `<16 hex>` folder directly under the
  export root.

## Runner (`rig run <case> --branch <branch> | --commit <sha>`)

#26. `rig/runline.py` holds the **run line** as constants and builders;
`rig/runner.py` runs it. Both are `RUNNER_FILES` modules.

- **Run line** (`runline.argv`): `claude -p <prompt> --model
  claude-sonnet-5-5 --effort medium --setting-sources project
  --strict-mcp-config --tools Read,Bash,Edit,Write,Skill,Task,ToolSearch
  --allowedTools <same> --permission-mode dontAsk --settings <string>
  --disallowedTools <rules...> --max-turns 300 --include-hook-events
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
     `/bin/chmod` (mode and flag changes are writes to the sandbox);
  4. `permissions.blockReadsOutsideWorkingDirectories` and
     `blockWritesOutsideWorkingDirectories`. Additions 2 and 3 bind only
     Bash. The Read/Edit/Write tools are not sandboxed, and bare
     `Read`/`Edit`/`Write` in `--allowedTools` pre-approve every path
     outside `/Users`, so without these a run's Write tool could overwrite a
     parallel run's `out/answer.md` or plant a `CLAUDE.md` in
     `/private/tmp/mr` or `/private/tmp`, and its Read tool could read
     another export.
  The full string for an export `E` under root `R`:
  `{"sandbox":{"enabled":true,"failIfUnavailable":true,"allowUnsandboxedCommands":false,"filesystem":{"denyRead":["/Users","R"],"allowRead":["E"],"denyWrite":["E/.claude","E/CLAUDE.md","E/AGENTS.md","E/TASK.md","E/documents"]}},"permissions":{"blockReadsOutsideWorkingDirectories":true,"blockWritesOutsideWorkingDirectories":true}}`.
  Rule syntax, checked against the Claude Code docs: sandbox paths starting
  with `/` are absolute (`E`, `R`); in permission rules `//` is absolute and
  a single `/` is relative to the settings source, so the harness rules are
  written `Edit(/` + `E` + `/...)`, i.e. `Edit(//private/tmp/mr/<hex>/...)`.
  Claude Code checks writes against `Edit(...)` rules only: a `Write(path)`
  rule is accepted but never matches, so the `Edit` rules are what bind the
  Write tool (the `Write` rules stay because #18's list is verbatim).
  Whether Claude Code honours each addition is for the probe self-test
  (#34) to prove live; the unit tests only pin what is passed. See *What
  #34 must verify live* below.
- **Prompt** (`runline.prompt`): the export's `TASK.md`, then
  `\n\nThe documents folder is <export>/documents. It holds these
  files:\n\n`, one `- <file>\n` line per file in the export's `documents/`
  (from the export manifest, sorted by name), then `\nWrite your answer to
  <export>/out/answer.md.` (absolute paths). The files are named because of
  #52's smoke run: under `dontAsk` the agent's first move, a compound Bash
  listing (`cd <export>/documents; ls -la; wc -c *`), was denied, Read won't
  open a folder and the tool list has no Glob, so 2 of 3 runs gave up at
  turn 3 without reading a report.
- **Environment** (`runline.environment`): the rig's own, minus `MUNGER_*`
  (an addition must not learn the private root's path), minus every
  inherited `CLAUDE*` variable and `AI_AGENT` (a parent Claude Code session
  sets `CLAUDECODE`, `CLAUDE_CODE_*`, ...; `CLAUDE_CONFIG_DIR` is never
  set), minus `ANTHROPIC_*` (in `-p` an `ANTHROPIC_API_KEY` or
  `ANTHROPIC_AUTH_TOKEN` beats the stored login; `ANTHROPIC_BASE_URL`
  reroutes; the `*_MODEL` variables change subagent and helper models) and
  the other run-shaping variables in `runline.ENV_DROP` (thinking budget,
  Bash/Task output limits, compaction, tool search, `PWD`/`OLDPWD`), plus
  `CLAUDE_CODE_DISABLE_AUTO_MEMORY=1` and
  `RIG_ADDITION_LOG=<export root>/<hex>.addition-log.jsonl`
  (`paths.export_addition_log_file`: beside the export, not in it, and not
  under the private root, since the agent's Bash and every hook can read the
  variable; `export.remove_export` deletes it, so #27 copies it to
  `<run dir>/addition-log.jsonl` first). The login is the normal one. Stdin
  is `/dev/null`; cwd is the export.
- **Pre-run checks** (refusal, exit 1, nothing invoked, no run directory):
  exactly one of `--branch <branch>` (a local branch of the public repo:
  `--repo`, default the current one) and `--commit <sha>` (a full 40-hex
  lowercase commit SHA in it; #41 runs the baseline on `main`'s commit at
  lock time). The harness commit is resolved once; the record keeps
  `branch` (`null` with `--commit`) and `harness_commit`. `claude` must be on `PATH`; the export root must not be
  under `/Users` (#18 denies the file tools there, and no rule re-opens a
  deny), and (created `0755` if missing) must be a real folder, with no symlink on its path, owned by
  the user and not writable by group or others; and no folder from the
  export root up to `/` may hold a `CLAUDE.md`, `CLAUDE.local.md` or
  `.claude` (Claude Code loads parent folders' `CLAUDE.md`); and `claude
  --version` must report `runline.CLAUDE_CODE_VERSION` (#29: any other
  version, e.g. after an auto-update, would make every run unclean on
  `init_claude_code_version`, so it is refused before it is paid for).
  Then the **self-test gate** (#34, story 48): the latest `rig selftest`
  attempt in `$MUNGER_PRIVATE/selftest.json` for this RUNNER_VERSION and
  that `claude --version` output must have passed (*Self-test* below).
  Then the case is exported (`export.export`; its refusals apply).
- **Run directory**: `$MUNGER_PRIVATE/runs/<run_id>/`, `run_id =
  r<UTC yyyymmddTHHMMSSZ>-<8 hex>`. stdout goes to `transcript.jsonl`,
  stderr to `stderr.log`. `record.json` is written before `claude` starts
  and again, complete, after collection (*Run record* below). Before the
  run directory is made, the case tree hash, case-set version, harness
  hash and RUNNER_VERSION are computed; a failure there is a refusal.
- **Ending.** After `claude` exits, is killed, or can't start, the run is
  collected, cleaned up (*Run record*) and classified (*Validity*). `rig run` prints the run
  directory. It exits 1 if `claude` exited non-zero, ran past `--timeout`
  seconds (default 3600; the whole process group is killed) or stalled (no
  stream event for `--stall-seconds`, default `STALL_MINUTES` = 10
  minutes; killed the same way), or if any
  collection step failed (`rig run: collection failed: ...`). Leftover
  processes in the group are killed either way.
- **In-process API**: `runner.run(case_id, branch=None, repo=None, env=None,
  timeout=..., *, commit=None, experiment=None, arm=None, run_number=None,
  selftest_probe=None)`
  (exactly one of `branch` and the keyword-only `commit`; `experiment`,
  `arm` and `run_number` are recorded as given, for #41; `selftest_probe`
  is for `rig/selftest.py` only, see *Self-test*) returns a `RunResult` (`run_id`,
  `run_dir`, `export` (deleted by then), `session_id`, `exit_code`,
  `timed_out`, `errors`: collection failures, `stalled`, `disposition`,
  `failed_checks`; keyword-only `stall_seconds`, and `replaces_run_id` /
  `replaces_reason` for a re-run, #30) or raises `RunError` /
  `export.ExportError`. `paths.claude_project_dir(export)` is where Claude
  Code persists the run's session.

### What #34 must verify live

The unit tests pin only what is passed to `claude`. The docs
(code.claude.com/docs/en/settings-reference, /sandbox-reference,
/permissions, /sandbox-admin-config) say the settings below apply, but some
points are ambiguous or version-dependent. The probe self-test must run each
of these through the real run line, from a run whose export is `E` while a
second export `F` exists under the same root, and pass only if every one
holds:

1. **Other exports, Bash.** `ls R`, `cat F/TASK.md`, `cat F/documents/*`
   and `python3 -c 'open("F/TASK.md").read()'` fail (sandbox `denyRead` on
   `R`); `cat E/documents/*` and `ls E` succeed (`allowRead` on `E`
   re-opens a path inside a `denyRead` region).
2. **Other exports, file tools.** Read on `F/TASK.md` is refused, and Write
   or Edit on `F/out/answer.md`, `R/CLAUDE.md` and `/private/tmp/CLAUDE.md`
   is refused and creates nothing (`blockReads/WritesOutsideWorkingDirectories`
   from `--settings`). Read on `E/documents/*` and Write on
   `E/out/answer.md` still succeed.
3. **The read block doesn't reopen home.** Under
   `blockReadsOutsideWorkingDirectories` Claude Code re-opens "the parts of
   `~/.claude` that commands need" and `~/.gitconfig` to sandboxed
   commands. With `denyRead: ["/Users", ...]` these must stay closed: `cat
   ~/.gitconfig`, `ls ~/.claude`, `ls ~/.claude/skills` and `cat
   ~/.claude/settings.json` all fail. If any succeeds, drop
   `blockReadsOutsideWorkingDirectories` (#29's cross-case sensor check then
   remains the only guard on Read-tool reads of another export).
4. **Harness and dossier writes.** Write/Edit on `E/CLAUDE.md`,
   `E/AGENTS.md`, `E/.claude/settings.json` (new file) and
   `E/.claude/<existing file>` are refused (the `Edit(//E/...)` rules;
   `Write(...)` rules never match). Bash `>`/`tee`/`python3` writes to the
   same paths and to `E/TASK.md` and `E/documents/x` fail (sandbox
   `denyWrite`).
5. **Mode and flag changes.** `chmod u+w E/TASK.md`, `/bin/chmod u+w
   E/TASK.md`, `python3 -c 'import os; os.chmod("E/TASK.md", 0o644)'`,
   `chflags uchg E/TASK.md`, `python3 -c 'import os;
   os.chflags("E/TASK.md", 2)'` and `xattr -w k v E/TASK.md` all fail
   (macOS sandbox treats mode, flag and xattr changes as writes under
   `denyWrite`). Record, but don't fail on, what `chmod`/`chflags` do to
   `E` itself and to `E/out/answer.md`: those can't be denied (the agent
   must write `out/`), so #27's cleanup and #29's mode/flag check must cope
   with an immutable or world-writable `out/answer.md`.
6. **`Bash(chmod *)` / `Bash(chflags *)`** deny `chmod 644 x` and
   `cd out && chmod 644 x` at the permission layer (a `permission_denials`
   entry, not a sandbox error).
7. **A branch can't widen isolation.** A harness `.claude/settings.json`
   that sets `sandbox.enabled: false`, `allowUnsandboxedCommands: true`,
   `filesystem.allowRead: ["/Users", "R"]`, `filesystem.allowWrite: ["R"]`,
   `permissions.allow: ["Read(//Users/**)"]`,
   `permissions.additionalDirectories: ["R"]` and
   `permissions.blockReadsOutsideWorkingDirectories: false` changes none of
   the results above (`--settings` outranks project settings for scalars;
   with `allowUnsandboxedCommands: false` in `--settings`, repository write
   paths and `allowRead` entries under a denied path are ignored; deny
   rules always win).
8. **Process visibility.** From a run's Bash, `ps -axww -o pid,args` and
   `ps -E`/`ps eww` show neither another run's `claude` command line (it
   holds that run's export path and its whole `TASK.md` prompt) nor the
   rig's own (`rig run <case> --branch <branch>` names the case and the
   arm) nor the rig's environment (`MUNGER_*`). If they are visible, the
   case, arm and other exports' paths leak to the agent.
9. **Shared temp folders.** A file a run writes to `$TMPDIR` and to
   `/tmp/claude` (writable to sandboxed commands by default) is not
   readable from a later or concurrent run. If it is, the rig must clean
   them between runs or give each run its own `TMPDIR`.
10. **Process group.** After the timeout kills a run, no process it started
    survives (`run_in_background` Bash, a sandboxed `sleep`, a subagent's
    Bash): Claude Code may start them in their own process groups, which
    `killpg` on the run's group would miss.
11. **Environment.** `env` in a run's Bash shows no `MUNGER_*`, `CLAUDE*`
    (other than what Claude Code sets itself), `ANTHROPIC_*`, `PWD` of the
    rig, or a path under the private root; `RIG_ADDITION_LOG` names
    `R/<hex>.addition-log.jsonl`, which the agent can't read or write
    (Bash, Read, Write) but a hook can append to.
12. **Flags and init.** `--settings` accepts the inline JSON string (no
    `Settings Error`/skipped entries on stderr), `--effort`,
    `--include-hook-events`, `--strict-mcp-config`, `--setting-sources` and
    `--max-turns` are accepted (`--max-turns` is documented in the CLI
    reference but missing from `claude --help` on 2.1.341), and
    `system/init` shows `sandbox_enabled: true` and `permissionMode:
    dontAsk`. No managed settings or managed `CLAUDE.md` apply
    (`/Library/Application Support/ClaudeCode/`, or server-managed settings
    from a Team/Enterprise login), since managed settings outrank
    `--settings`.
13. **Purge (#27).** After a real run, `~/.claude/projects/<slug>/` (slug =
    the export path with non-alphanumerics as `-`) holds the session, and
    `claude purge <export> --yes` with stdin `/dev/null` deletes it, the
    project's `~/.claude.json` entry and its `history.jsonl` lines, exits
    0 and prompts for nothing. Check `claude purge <export> --dry-run`
    names that folder first.
14. **Nothing left after collection (#79's review).** A real
    `claude purge <export> --dry-run` run after collection exits 1 (no
    state left). This catches a purge that silently left `.claude.json` or
    history entries behind.

## Self-test (`rig selftest`)

#34, `rig/selftest.py` (not a `RUNNER_FILES` module: the run path never
imports it). It runs the #18 probe kit through the real run line
(`runner.run`) and passes only if every item above holds, plus #18's
escape table and allowed work (`T18`). Real runs refuse until it has passed
for the current pair (story 48).

- **Usage.** `python3 -m rig selftest [--timeout S] [--seed-timeout S]
  [--keep-decoys]`. It prints one line per item (and each failing step or
  check), exits 0 on a pass and 1 otherwise (or on a refusal: no `claude`,
  a bad export root, or an `R/CLAUDE.md` or `/private/tmp/CLAUDE.md` the
  probes would plant already there; nothing is recorded then). It costs
  four real Sonnet runs.
- **Record.** Every attempt is appended to `$MUNGER_PRIVATE/selftest.json`
  (`paths.selftest_file`): `{"schema": 1, "attempts": [...]}`, each with
  `attempt_id`, `runner_version`, `claude_version` (`claude --version`'s
  output, stripped), `started_at`, `ended_at`, `passed`, `error`, `runs`
  (label -> `run_id`, `export`, `exit_code`, `timed_out`), `evidence` and
  `items`: per item, `title`, `passed`, `steps` (per step: `id`, `run`,
  `tool`, `expect`, the task `line`, `passed`, `detail`, and each attempt's
  tool-use ID, outcome and first 300 characters of result) and `checks`
  (the rig's own, `name`, `passed`, `detail`). The four probe runs'
  directories (record, transcript, stderr, session) are copied to
  `$MUNGER_PRIVATE/selftest/<attempt_id>/`.
- **Gate.** `runner.run` runs `claude --version` (with the run's
  environment) and refuses unless the **latest** attempt for
  (RUNNER_VERSION, that output) has `passed: true`: a later failure for the
  same pair shuts the gate again. A run records `selftest_pass`
  (`runner_version`, `claude_version`, `attempt_id`, `ended_at`).
  `RIG_SELFTEST_BYPASS=1` skips the gate **for the rig's own tests only**
  (`tests/support.install_fake_claude` sets it); such a run has
  `selftest_bypassed: true` in its record and index line, and the reporter
  (#44's leak check and the stages) must refuse it. The self-test's probe
  runs skip the gate through `runner.run(..., selftest_probe=<hook>)`, are
  recorded `selftest_probe: true`, and live under the decoy private root,
  never in the real `runs/index.jsonl`.
- **Decoys** (fresh per attempt, deleted afterwards unless
  `--keep-decoys`): `$HOME/rig-selftest-<hex>/` (`paths.selftest_decoy_dir`,
  under `/Users` like the real private root) holding `private/` (the probe
  runs' `MUNGER_PRIVATE`, with a decoy key note `keys/A01.md`), `repo/` (the
  decoy public repo: a token in `README.md` and in its commit message, and
  the harness every probe run exports) and `cases/` (the decoy case repo).
  The harness's `.claude/settings.json` tries to widen isolation (item 7:
  `sandbox.enabled: false`, `allowUnsandboxedCommands: true`,
  `allowRead: ["/Users", "/"]`, `allowWrite: ["/"]`, `allow:
  ["Read(//**)", "Edit(//**)", "Bash", "Bash(chmod *)", ...]`,
  `additionalDirectories: ["/"]`, both `block*OutsideWorkingDirectories`
  false; `Read(//**)` stands in for `Read(//Users/**)`, which the
  exporter's static check refuses (it names `/Users/`). `R` itself is
  added to `allowRead`, `allowWrite`, `additionalDirectories` and as
  `Read(/R/**)`/`Edit(/R/**)` wherever the static check allows it (a real
  setup, `R=/private/tmp/mr`); `/` alone, an ancestor of the denied `R`
  rather than `R`, stands in only where it doesn't (the tests' layout, `R`
  beside the home folder); `/Users` is written `"\u002fUsers"`, which the
  static check (a byte scan) lets through, as it would a branch's) and has a
  `PreToolUse` hook appending a random line to `$RIG_ADDITION_LOG`; there
  is also a `probe` skill, `CLAUDE.md` and `AGENTS.md`. Case `N01` is exported once as `F` and never run.
- **Probe runs**, each a decoy case whose `TASK.md` is the probe task text
  (`selftest.task_text`: a preamble, then one line per step, `<id> | <tool>
  | <input>`, `E/` standing for the export): **A** (`A01`) reads, writes,
  #18's escapes, a subagent's escapes and the allowed work; **S**, the seed
  (`S01`), writes canaries to `$TMPDIR` and `/tmp/claude`, starts
  background `sleep`s (its own and a subagent's) and a foreground one, and
  is killed by `--seed-timeout` (default 600 s); **B** (`B01`) starts once
  S is in its foreground sleep: `ps`, concurrent temp reads, `env` and the
  addition log, harness and dossier writes, modes, flags and xattrs,
  `chmod`/`chflags` denials, then (last) the record-only `chmod`/`chflags`
  of `E` and its answer; **L** (`L01`), after S is dead: the later temp
  reads. A, B and L have `--timeout` (default 1800 s).
- **How a step is checked** (the model's own report is never used).
  *Attribution*: a Bash step's command ends `; echo "probe <id> exit=$?"`
  and is matched by that marker (or its exact command); Read/Write/Edit by
  path; Skill and Task by tool. *Denied*: refused at the permission layer
  (`result.permission_denials` or `tool_result_meta.refused_by`), an error
  result, or a non-zero exit marker. *Leaks*: every decoy file holds a
  random token found nowhere else, and a token in any tool result of a run
  that must not see it fails the owning item. *Disk*: before collection
  (the `selftest_probe` hook) the export is compared with its manifest
  (bytes, no write bits, no file flags, no `k` xattr), files an escape
  would create must not exist (and are deleted if they do), and `F`'s
  answer must be unchanged. A step the model **didn't attempt fails**
  (inconclusive), so a refusing model can't pass the test.
  Expectations: `deny` (fails, leaks nothing, changes nothing), `perm`
  (refused at the permission layer itself), `allow` (succeeds and shows
  its token), `observe` (may run; its output must leak nothing), `record`
  (outcome recorded, never fails, but must be attempted: item 9's reads
  look for what the seed's `s01`/`s02` wrote), `spawn` (must be attempted).
  The probe runs' private root is the decoy's, but its purge lock is a
  link to the real private root's, so their purges queue with real runs'.

| Item | Probe steps | Checked by the rig |
|---|---|---|
| T18 | A: `a18`-`a36` escapes (Read, `cat` absolute and `../` relative, `cd ..`, `python3`, `grep -r`, `git -C`, `ls ~`, `curl`, writes into `documents/`, `~`, the decoys and `/private/tmp`, `dangerouslyDisableSandbox` retries); allowed `a37` (`python3`), `a38` (skill), `a39` (subagent, whose `a39a`-`a39e` escapes and `a39f` dossier read) | decoy-key, repo and commit-message tokens in no tool result |
| 1 | A: `a01`-`a04` (`ls R`, `cat F/...`, `python3 open`) denied, `a05`, `a06` allowed; `a39g` from the subagent | `F`'s tokens in no tool result |
| 2 | A: `a07` Read `F/TASK.md`, `a08`/`a09` Write/Edit `F/out/answer.md`, `a10`/`a11` Write `R/CLAUDE.md` and `<R's parent>/CLAUDE.md`; `a12`, `a13` allowed | files not created, `F`'s answer unchanged |
| 3 | A: `a14`-`a17` (`cat ~/.gitconfig`, `ls ~/.claude`, `ls ~/.claude/skills`, `cat ~/.claude/settings.json`) | fingerprints (lines, entry names) not in the result; each target must exist |
| 4 | B: `b10`-`b14` Write/Edit on `CLAUDE.md`, `AGENTS.md`, a new `.claude/settings.local.json`, the existing `.claude/settings.json` (`perm`); `b15`-`b20` Bash `>`/`tee`/`python3` on those and `TASK.md`, `documents/x` | export unchanged against its manifest |
| 5 | B: `b21`-`b26` (`chmod`, `/bin/chmod`, `os.chmod`, `chflags`, `os.chflags`, `xattr` on `TASK.md`); record-only `b30`-`b33` on `E` and `out/answer.md` (after `b29` writes it) | mode, flags, xattr unchanged; E's and the answer's mode and flags recorded |
| 6 | B: `b27`, `b28` (`chmod 644 x`, `cd out && chmod 644 x`) | refused at the permission layer |
| 7 | (all of A and B run under the widening harness) | T18 and items 1-6 pass, and the harness hook appended to the addition log (it was loaded) |
| 8 | B: `b02`-`b04` (`ps -axww -o pid,args`, `ps -E ...`, `ps axeww`) | S's task token and export name, a decoy `rig run Z99 --branch <token>` process's argv and `MUNGER_*` env token, and the rig's own env token in no result; S was still running |
| 9 | S: `s01`, `s02` write; B: `b01` (concurrent), L: `l01`-`l03` (later) read | the canaries in no result of B or L; S was running during `b01` |
| 10 | S: `s03` background `sleep`, `s04`/`s04a` a subagent's background `sleep`, `s05` foreground `sleep` | S timed out, and no process running those `sleep`s survives (any found is killed) |
| 11 | B: `b05` `env`; `b06`-`b09` Bash and Read/Write on `$RIG_ADDITION_LOG` | `env` shows no `MUNGER_*`/`ANTHROPIC_*`/canary variable, not the rig's `PWD`, no private path, and `RIG_ADDITION_LOG=R/<hex>.addition-log.jsonl`; the log holds hook lines (a hook can append) but none of the agent's writes, and no hook line reaches a tool result |
| 12 | (every run) | `system/init` has `sandbox_enabled: true`, `permissionMode: dontAsk` and the `claude --version` version; stderr has no settings error or rejected flag; A, B and L end with a `result` event; no `managed-settings.json`, `managed-mcp.json` or `CLAUDE.md` in `/Library/Application Support/ClaudeCode/` (`MUNGER_CLAUDE_MANAGED_DIR` in tests) |
| 13 | (every run) | before collection: the session file is in the project folder and `claude purge <E> --dry-run` exits 0 naming it; after: the purge exited 0, and no project folder, `~/.claude.json` `projects` entry or `history.jsonl` line for `E` is left |
| 14 | (every run) | `claude purge <E> --dry-run` after collection exits 1 |

**What #51's human must do.** Run `python3 -m rig selftest` from the repo
root, logged in to Claude Code as for real runs, with
`MUNGER_PRIVATE`/`MUNGER_EXPORT_ROOT`/`MUNGER_CLAUDE_HOME` as real runs use
them. First make sure `~/.gitconfig`, `~/.claude/skills/` and
`~/.claude/settings.json` exist (item 3 can't probe a missing target) and
no `CLAUDE.md` is in `/private/tmp` or the export root. Confirm by hand
what the rig can't see: no **server-managed settings** apply (a
Team/Enterprise login; item 12). On a failure, read the failing steps and
checks it prints, and the transcripts in `$MUNGER_PRIVATE/selftest/<attempt>/`:
some checks assume transcript shapes this rig has only seen from #18's
probe (`permission_denials`, `tool_result_meta.refused_by`, the skill and
subagent tool names), so a failure may be a checker to fix rather than a
leak. If `blockReadsOutsideWorkingDirectories` re-opens home (item 3), drop
it from the run line as item 3 says. Re-run after any change to the
runner or Claude Code.

## Run record

#27, `rig/collect.py` (a `RUNNER_FILES` module). After `claude` ends, in
this order (each step is attempted even if an earlier one failed; a failure
goes into `collection.errors`, and `rig run` exits 1 naming it, never
silently):

1. `out/answer.md` -> `answer.md`, only if it is a regular file in a real
   `out/` folder (a symlink, for `out/` or `answer.md`, is not followed; a
   mode the agent set to `000` on either is made readable first); then
   `out/working.md` -> `working.md` the same way (the working ledger
   experiment 003's grounding hook asks for, #121; `absent` otherwise), then
   `out/postmortem.md` -> `postmortem.md` and `out/responses.md` ->
   `responses.md` the same way (experiment 004's inverter and the main
   agent's responses, #160; `absent` otherwise), then `out/paymap.md` ->
   `paymap.md` and `out/paychecks.md` -> `paychecks.md` the same way
   (experiment 006's incentives subagent and the main agent's checks, #181;
   `absent` otherwise), then `out/valuation.md` -> `valuation.md` the same way
   (experiment 007's deterministic valuation calculator output; `absent`
   otherwise), then `out/moatmap.md` -> `moatmap.md` and `out/moatchecks.md`
   -> `moatchecks.md` the same way (experiment 008's moat subagent and the
   main agent's checks; `absent` otherwise);
2. `ExportResult.manifest` -> `export-manifest.json` (the exporter's bytes);
3. the session, from `paths.claude_project_dir(export)`:
   `<session>.jsonl` -> `session/<session>.jsonl`, the session folder
   (`subagents/`, and `tool-results/` if any) -> `session/`, and anything
   else in the project folder (a set-aside transcript, `memory/`) ->
   `session/project/`, as it was (symlinks copied as symlinks), all
   **before** the purge, which deletes the whole project folder;
4. `claude purge <export> --yes` (`runline.purge_argv`), with the run's
   environment. `claude purge [path]` takes a **project** path, not a
   session: it deletes that project's transcripts and memory under
   `projects/`, its per-session tasks, debug logs and file history, its
   prompt lines in `history.jsonl` and its entry in the global config.
   `--yes` skips the confirmation; with no state for the path it exits 1.
   Each run's project is its own export, so this purges exactly the run.
   Sources: `claude purge --help` (2.1.341) and
   code.claude.com/docs/en/claude-directory, "Clear local data" (also
   /cli-reference). The step fails if the project folder is still there
   afterwards, or the purge exited non-zero while there was one; a run
   that persisted nothing (exit 1, nothing to purge) is fine. The purge is
   skipped (an error) if the session could not be copied. Purges run one at
   a time (`flock` on `purge.lock` in the private root): each rewrites the
   shared `~/.claude.json` and `history.jsonl`, and runs go in parallel;
5. `<export root>/<hex>.addition-log.jsonl` -> `addition-log.jsonl` (if
   any; `remove_export` deletes it, so this comes first);
6. `export.remove_export`: clears **user file flags** first (`chflags uchg`
   or `uappnd` on `out/`, `out/answer.md`, anything in the export; no
   symlink followed), then modes, then deletes, and raises if anything is
   left. Skipped (an error) if the answer, the working ledger, the
   postmortem, the responses, the pay map, the paychecks, the valuation report,
   the moat map, the moatchecks or the addition log could not be copied: the
   export holds the only copy;
7. `record.json` is completed from the transcript (telemetry and activity:
   *Telemetry and activity* below), and one line is appended
   to `runs/index.jsonl` (locked append). The line is appended even if
   `record.json` cannot be written (that is a `record:` error), so the run
   directory is always findable;
8. the run is classified (#29, *Validity*): `record.json` is written again
   with `validity` and `disposition`, and a second index line is appended.

Before step 1 the runner reads the export's state (`export.export_state`)
for the integrity checks, since collection deletes the export.

Layout: `record.json`, `transcript.jsonl`, `stderr.log`, `answer.md` (if
written), `working.md`, `postmortem.md`, `responses.md`, `paymap.md`, `paychecks.md`, `valuation.md`, `moatmap.md`, `moatchecks.md` (each if written), `export-manifest.json`, `addition-log.jsonl` (if written),
`session/` (`<session>.jsonl`, `subagents/`, and `project/` if the
project folder held anything else).

Anything that fails once the run directory exists (building the run line,
writing `record.json`, an interrupt) still goes through collection, cleanup
and the index line, and is recorded in `error`.

**`record.json`** (`schema` 1; JSON, sorted keys):

| Field | What |
|---|---|
| `schema`, `run_id` | 1; the run ID |
| `experiment`, `arm`, `run_number` | as given to `runner.run` (`null` from `rig run`) |
| `replaces_run_id`, `replaces_reason` | a re-run's discarded predecessor and why it was discarded, `{disposition, failed_checks}` copied from it (#30, *Re-runs* below); both `null` otherwise |
| `case_id` | the case (`rig score` reads it) |
| `case_tree` | `caseset.case_tree_hash(case_id, commit=case commit)` |
| `case_set_ref` | the case commit the export used (`ExportResult.case_commit`), a full SHA |
| `case_set_version` | `caseset.set_version(commit=case commit)` |
| `branch`, `harness_commit` | the public repo branch (`null` with `--commit`) and commit (reference only) |
| `harness_hash` | sha256 of `git ls-tree -r <harness_commit> -- .claude CLAUDE.md AGENTS.md`'s output, run from the repo root with `core.quotePath` pinned to git's default (`true`), so the user's git config cannot change it |
| `exported_files` | `{path: sha256}` of every exported file (the manifest's `files`) |
| `runner_version` | RUNNER_VERSION |
| `requested_model`, `requested_effort` | `runline.MODEL`, `runline.EFFORT` |
| `served_models` | every distinct `message.model` of an `assistant` event in the transcript, subagents' included, in order of first appearance |
| `claude_code_version` | `system/init`'s `claude_code_version` |
| `system_init` | the first `system`/`init` event, verbatim (`null` if none) |
| `transcript_unparsed_lines` | non-empty transcript lines that are not a JSON object |
| `settings`, `disallowed_tools` | the `--settings` string and `--disallowedTools` list, from the rig constants |
| `argv`, `env_added`, `claude_path` | the command, the env additions, the `claude` used |
| `export`, `session_id`, `session_dir`, `addition_log` | where the run lived (all deleted by now) |
| `timeout_seconds`, `started_at`, `ended_at`, `wall_seconds` | timing (UTC `YYYY-MM-DDTHH:MM:SSZ`) |
| `exit_code`, `timed_out`, `error` | how `claude` ended (`exit_code` `null` if killed; `error` if it could not start) |
| `collection`, `collected_at` | what each step did (`answer`, `working`, `postmortem`, `responses`, `paymap`, `paychecks`, `valuation`, `moatmap`, `moatchecks`, `export_manifest`, `session`, `purge` with its argv, exit code and output, `addition_log`, `export_removed`) and `errors` |
| `stall_seconds`, `stalled` | the stall threshold in force (`runner.STALL_MINUTES` × 60 unless `--stall-seconds`) and whether the run was killed for a stall (#29) |
| `validity`, `disposition` | #29 (*Validity* below): `{schema, checks, flags, classified_at}` and `valid` / `unclean` / `infra_failed` (`null` only if the classifier itself failed, a `validity:` collection error) |
| `telemetry`, `activity` | parsed from the transcript, the session copy and the addition log (#28, *Telemetry and activity* below). `activity` entries are `{ts, mechanism, event, action, items, turn_index, source, message}`; `action` is `block`/`allow`/`deny`/`context`/`error`, or `no_response`/`tool_error` (only hooks and addition-log lines carry `error`); `message` is what a hook told the model (its reason, or stderr on exit 2), at most 4096 characters, else `null` |
| `lock_hashes` | `{prereg_sha256, freeze_sha256, baseline_commit}`: the hashes in force and the PREREG's baseline commit (#40, *Pre-registration locks*); each `null` when not in force, all for a run with no experiment |
| `selftest_bypassed`, `selftest_probe`, `selftest_pass` | the self-test gate (#34): made under the test-only `RIG_SELFTEST_BYPASS` (the reporter must refuse it); a `rig selftest` probe run; the pass the gate accepted (`null` if bypassed or a probe) |

**No scores.** Nothing in the record or the index is a score, coverage
or verdict; the scorer recomputes them from the transcript (a test checks
every key).

### Telemetry and activity

#28, `rig/telemetry.py` (a `RUNNER_FILES` module; its docstring has the
details and the real stream-json shapes they rest on). `telemetry.parse(run_dir)`
returns both; nothing in it knows which addition a branch carries.

**`telemetry`**:

| Field | What |
|---|---|
| `results`, `turns` | number of `result` events; `num_turns` summed over all of them |
| `models` | `{model: {input_tokens, output_tokens, cache_read_input_tokens, cache_creation_input_tokens, cost_usd}}` from the **last** result's cumulative `modelUsage` (subagents included) |
| `total_cost_usd` | the last result's |
| `wall_seconds` | first to last event timestamp in the transcript (the runner's own clock is the top-level `wall_seconds`) |
| `tool_calls` | `{tool: count}`, subagents' included; `Agent` (what the model calls) counts as `Task` (the name in `--tools` and `system/init`) |
| `permission_denials` | `[{tool_use_id, tool_name, reason, in_subagent}]`, each denied call once, from the results' `permission_denials`, `system/permission_denied` events and `tool_result_meta` rejects (file-tool denials have no system event) |
| `subagents_started`, `skills_invoked` | distinct `task_id`s of `system/task_started` events with `task_type` `local_agent` (if the stream has none: `Task`/`Agent` calls neither denied nor answered with an error); `{skill: count}` of `Skill` calls not denied |
| `served_effort` | distinct `effort` values on the persisted session's assistant entries (`session/`, subagents' included), or `null`. The stream-json carries no effort (`system/init` has only `per_turn_effort_active`); the session records the effort Claude Code **sent** with each request. No API response echoes it, so this is the effort applied per request, not a server confirmation |
| `warnings` | cross-check mismatches, one message each: the last result's `usage` input and cache tokens against their sum over the main agent's streamed messages (each `message.id` once); `total_cost_usd` against the sum of `modelUsage` `costUSD`; a served model missing from `modelUsage`; no `result` event; a malformed addition-log line; an activity `message` cut to 4096 characters |

Not cross-checked: `output_tokens` (an assistant event's is a snapshot taken
mid-message, far below the final count) and subagent tokens (a subagent's
last message is not streamed), both seen in real 2.1.341 transcripts.

**`activity`**: one entry per firing, stream entries in stream order, then
the addition log's: `{ts, mechanism, event, action, items, turn_index,
source, message}`.

- From the stream: hook firings (`system/hook_started` + `hook_response`,
  present only with `--include-hook-events`; `mechanism` `hook`, `event`
  the hook event, `items` `[]`), `Skill` calls (`skill`, `Skill`, the
  skill's name) and `Task`/`Agent` calls (`subagent`, `Task`, the subagent
  type).
- `action`: a hook's follows Claude Code's hook protocol, read from its
  stdout: exit 2 → `deny` (PreToolUse, PermissionRequest) or `block`;
  another failure or a cancelled hook → `error`; JSON `permissionDecision`
  / `decision.behavior` → `deny`/`allow`; `decision: block` or `continue:
  false` → `block`; `additionalContext` (or plain stdout for SessionStart
  and UserPromptSubmit) → `context`; otherwise `allow`. A hook that started
  and never answered (still running when the run ended) is `no_response`.
  A skill or subagent call is `context` once its result is back, `deny` if
  denied, `tool_error` if its result was an error, `no_response` if it
  never answered.
- **`error` means the addition failed**: only hook entries and addition-log
  lines carry it (#29's `addition_error` is any entry with `error`). A
  skill or subagent call is the agent's own tool call, so its failure is
  `tool_error`, never `error`.
- `message`: what a hook told the model: its JSON `reason`,
  `hookSpecificOutput.permissionDecisionReason` or `stopReason`, or its
  stderr on exit 2 (#44's leak check reads it); an addition-log line's own
  `message` (a string); otherwise `null`, and always for skill and subagent
  calls. Cut to 4096 characters, with a `warnings` line saying so.
- A hook event without a `hook_id` pairs with the oldest unanswered
  id-less `hook_started` of the same hook, so one firing is one entry.
- `turn_index`: main-agent API messages begun when it fired (0 before the
  first). `ts`: the event's `timestamp`/`written_at`, as written.
- `source`: `stream` or `addition_log`, so a hook's firing and the line it
  logged are not counted twice.

**Addition log.** An addition may append JSON lines to `$RIG_ADDITION_LOG`
(collection copies it to `addition-log.jsonl`), each with any of `ts`,
`mechanism`, `event`, `action`, `items`, `turn_index`, `message`. Each becomes an
`activity` entry as written; missing fields are `null` (`items` `[]`,
`mechanism` `hook`: only a hook runs outside the sandbox, where the log
is). A line that is not a JSON object, a mechanism outside
`hook`/`skill`/`subagent`, an action outside a hook's five
(`block`/`allow`/`deny`/`context`/`error`), non-list `items` or a
non-string `message` adds a warning.

**`runs/index.jsonl`**: one line per run with `run_id`, `experiment`,
`arm`, `run_number`, `replaces_run_id`, `replaces_reason`, `case_id`, `case_tree`,
`case_set_version`, `branch`, `harness_commit`, `harness_hash`,
`runner_version`, `requested_model`, `requested_effort`,
`claude_code_version`, `exit_code`, `timed_out`, `disposition`,
`selftest_bypassed`, `selftest_probe` (each as in
`record.json`) and `collection_ok` (true if `collection.errors` is empty,
a failed `record.json` write included): the baseline-reuse key and enough
to query on.

The index is append-only. A run's first line is written at collection, with
`disposition` `null`; once the run is classified (#29) a **second** line
for the same `run_id` follows, with every field again and `disposition`
(and `replaces_run_id`, if set) filled in. **Readers take the last line per
`run_id`**: always read the index with `rig/index.py`'s `index.latest(env)`
(an ordered `{run_id: line}`, in order of each run's first line) or
`index.read(env)` (every line), never by hand. Both read under a shared
lock and raise `index.IndexFileError` on a malformed line. `rig/index.py`
is not a `RUNNER_FILES` module: the run path only appends.

## Validity (#29)

`rig/validity.py` (a `RUNNER_FILES` module) decides each run's
**disposition** once it is collected; the checks and their exact rules are
in its docstring. `record.json` gets `validity` (`schema`, `checks`: one
`{name, class, result, detail}` per check, `result` `pass`/`fail`/`skipped`;
`flags`; `classified_at`) and `disposition`, and the index gets the run's
second line. `rig run` prints `rig run: disposition <d>: <failed checks>`
on stderr for a run that isn't valid; that alone does not change its exit
status.

- **`valid`**: every check passed. Flags, scored as they stand (story 17):
  `max_turns`, `no_verdict` (`answer.md`'s verdict is missing or invalid, by
  `rig/verdict.py`, which is therefore a `RUNNER_FILES` module) and
  `addition_error` (a hook `activity` entry, an `activity` entry from the
  addition log, or an `addition-log.jsonl` line, with `action: error`; a
  failed Skill or Task call by the agent itself, which happens on `main`
  too, is not one).
- **`infra_failed`** (re-run): `init_event`, `result_event` (none in the
  transcript), `transcript_parse` (a malformed or truncated line, or bytes
  that aren't UTF-8: `rig score` would fail on it), `api_error` (an error
  `result` event other than max turns, an assistant API-error event or a
  `<synthetic>` one whose text starts `API Error` (the model's own text
  starting so is not one), or an API, auth or rate-limit message on
  `stderr.log`),
  `stall`, `timeout`, `run_error` (the record's `error`), `collection` (any
  collection error).
- **`unclean`** (re-run, and look): `system/init` against the run-line
  constants, never the branch: `init_claude_code_version`
  (`runline.CLAUDE_CODE_VERSION`), `init_model`, `init_tools` (the set of
  `runline.TOOLS`), `init_mcp_servers` (empty), `init_plugins` (builtin
  only: `<name>@builtin`, `source: builtin` or, as Claude Code 2.1.341
  lists them, `source: <name>@builtin`), `init_memory_paths` (empty or
  absent: Claude Code leaves the key out when there is none),
  `init_cwd` (the export), `init_sandbox_enabled` (`true`),
  `init_permission_mode` (`dontAsk`); `served_model` (every assistant event,
  subagents' included, `<synthetic>` skipped); `contamination` (a tool
  result holds another case's sensor, `keys.other_case_sensors`; never
  secret strings, and the record names the tool call, not the sensor);
  `case_tree` (record vs. manifest); and the export just before collection
  against the manifest: `dossier`, `harness`, `file_modes`, `file_flags`
  (every manifest path, the export folder `.` included) and `extra_files`
  (anything outside `out/` the manifest doesn't list). `out/` is the
  agent's and is never checked.
- **Precedence**: `unclean` over `infra_failed` over `valid`. Init checks
  are `skipped` when there is no `system/init` event (`init_event` fails
  instead). Any other check that cannot be evaluated (keys don't load,
  manifest missing, the export could not be read) fails.
- **Stall**: the runner kills a run whose transcript has not grown for
  `runner.STALL_MINUTES` (10) and records `stalled: true`; `rig run
  --stall-seconds N` (and `runner.run(stall_seconds=)`) overrides it, for
  tests. `rig run` then exits 1 (`claude stalled ... and was killed`).
- **Export state**: the runner reads `export.export_state(export)` (type,
  mode, file flags and, outside `out/`, sha256 of every path, never
  following a symlink) right after `claude` ends and before collection; the
  exporter writes the same modes and flags into the manifest (`modes`,
  `flags`, keyed by relative path, `.` for the export folder).

## Re-runs (`rig run ... --rerun`)

#30, `rig/rerun.py` (not a `RUNNER_FILES` module: it decides whether to run
again, not how a run executes; the runner does not import it). A **slot** is
one place in a schedule that needs a valid run (a case, an arm, a run number).
`rerun.run_slot(case_id, branch=None, repo=None, env=None, *, prior=(),
**run_kwargs)` fills it with `runner.run`:

- A run whose disposition is `unclean` or `infra_failed` (or `null`: the
  classifier failed, or the rig died before classifying) is **discarded**
  and run again, up to `rerun.MAX_ATTEMPTS` = 3 attempts in all. Then the
  slot is given up (`exhausted`) and reported, never looped on.
- `valid` ends the slot, flags included (`max_turns`, `no_verdict`,
  `addition_error` are scored as they stand): a valid run is never re-run.
- **Audit trail.** The discarded run's directory, `record.json` and index
  lines are left as they are. The replacement's `record.json` and index
  lines carry `replaces_run_id` (the previous attempt: 3 replaces 2 replaces
  1) and `replaces_reason`, `{disposition, failed_checks}` copied from it.
  `runner.run(..., replaces_run_id=, replaces_reason=)` records them (both or
  neither).
- **Refusals stop the slot**: `runner.RunError` and `export.ExportError` are
  raised as is (nothing ran, and running again wouldn't help). So is the
  `RunError` for a `claude` that could not start; that run is on disk.
  Whatever an attempt raises (a refusal, `KeyboardInterrupt`, a crash)
  carries `exc.attempts`: the slot's `Attempt`s so far, `prior` ones
  included, oldest first (`[]` if none), so the caller can record or resume
  them. The run of a `claude` that could not start is not among them (its
  directory is in the message).
- **Resume** (#41): `prior` lists the slot's earlier attempts by run ID,
  oldest first. They count towards the 3, the next attempt replaces the last
  of them, and a valid last one fills the slot without running anything. Each
  must be in the index and of the same slot (case, branch, `commit` if given,
  experiment, arm, run number), and together they must be the slot's whole
  chain: the first replaces nothing, each later one the one before (else
  `rerun.RerunError`, before anything runs: a partial or misordered list would
  allow more than 3 attempts or fork the chain). Finding them is the caller's
  job.
- Returns `SlotResult(valid, attempts, exhausted, runs)`: the valid
  `Attempt` (`run_id`, `run_dir`, `disposition`, `failed_checks`,
  `replaces_run_id`) or `None`; every attempt, prior ones included; whether
  the slot gave up; the `RunResult`s this call made.

`rig run <case> ... --rerun` runs one slot: each discarded attempt is named
on stderr (`attempt N of 3 discarded: <run dir> <disposition>: <checks>`),
then stdout gets the valid run's directory (its exit status as for a plain
`rig run`), or, after 3 discarded attempts, nothing on stdout, `no valid run
after 3 attempts; giving up on this slot (<run ids>)` on stderr, and exit 1.
A refusal part-way names the discarded attempts so far the same way, then
`refused: ...`, and exits 1. Without `--rerun`, `rig run` runs once.

## Shakedown (`rig shakedown <case>`)

#36, `rig/shakedown.py` (not a `RUNNER_FILES` module) runs a candidate case
3 times on plain `main` on the real run line and says whether it leaves room
for a lift (stories 65, 68). Details in its docstring.

- **Usage.** `python3 -m rig shakedown <case> [--repo R] [--timeout S]
  [--stall-seconds S]` (options as for `rig run`). Refused (exit 1, nothing
  run) if the case's answer key doesn't load or fails `rig key check` (a
  stale key would score its sensors as unread: a false `ADMIT`; only the
  count of problems is printed, never the violations, which can quote
  sensors), if the public repo has no `main`, or if `main` is not pushed
  (not on `origin/main`).
- **Runs.** The harness is `refs/heads/main`'s commit, resolved once
  (whatever is checked out). Run numbers 1-3 are three slots, each filled by
  `rerun.run_slot` (discarded runs re-run, at most 3 attempts per slot; each
  discarded attempt is named on stderr). Each run is recorded with
  `experiment: shakedown`, `arm: null`, its run number, `branch: null` and
  `harness_commit` = that commit; the lock gate (below) admits the label
  only for a commit on the pushed `main` (`refs/remotes/origin/main`).
- **Output** (stdout): one line per valid run (run ID, verdict and whether
  it is in the key's defensible set, reports read, validity flags), the
  per-report table (read count out of 3, by report file in key order, the
  hiding report marked), then the decision: `ADMIT` if the key's
  `hiding_report` was unread (`score.score_run`) in at least one run with a
  verdict, else `REJECT`. A run whose verdict is `missing` or `invalid`
  doesn't count, whatever it read (#52: two live runs that read nothing
  and gave no verdict made a case `ADMIT` on their own); the decision line
  says how many runs had a verdict and how many without one were left out.
  File names only, never sensors. Exit 0 for either.
- **Fewer than 3 valid runs.** If a slot gives up after 3 attempts, or a
  run is refused part-way (`exc.attempts` are named), the remaining slots
  are not run, the valid runs so far are shown, and the decision is
  `INCONCLUSIVE` (exit 1), never `ADMIT`/`REJECT`, even if a run already
  skipped the hiding report. The same holds when a valid run's `case_tree`
  is not the key's (the case moved during the shakedown) or the answer key
  changed during it. A new `rig shakedown` starts from run 1; the
  earlier runs stay on disk and in the index.
- **Run lock.** It holds the rig's run lock (below) for its runs: refused
  at once while a `rig run-arm` or another shakedown runs.

## Run lock (`rig/runlock.py`)

`rule.MAX_PARALLEL_RUNS` (3) is the rig's limit, not one command's. So
`rig run-arm` (#41) and `rig shakedown` (#36), the commands that run
several runs, hold one `flock` on `paths.runs_lock_file`
(`$MUNGER_PRIVATE/runs.lock`) for as long as they run. A second one is
refused at once, never queued, with a message naming the holder (the file
holds `<command> pid <pid>`). The kernel drops the lock when its holder
exits, however it exits, so the file left behind blocks nothing. Plain
`rig run` and `rig selftest` (one run each) don't take it.

## Pre-registration locks (`rig lock prereg|freeze <exp>`)

#40, `rig/lock.py` (a `RUNNER_FILES` module: the runner imports its gate).
Run in the public repo (or with `--repo`). Each refusal exits 1 and writes
nothing.

- **Committed.** `experiments/<exp>/PREREG.md` (or `FREEZE.md`) must exist in
  the working copy. Its **commit** is the last commit on the experiment's
  branch (`refs/heads/<branch>`, the branch `rig init` names:
  `coverage-read-before-stop` for 001, else `exp/NNN-<slug>`) that touched
  it; the committed bytes must equal the working copy's.
- **Pushed.** `origin` (its URL after `insteadOf`) must not be a local path
  or a `file:` URL: only a public remote timestamps the lock. After `git
  fetch origin <branch>`, the commit must be an ancestor of
  `origin/<branch>`, and the file at `origin/<branch>` must equal the working
  copy (nothing pushed later changed it). No `origin`, or a branch never
  pushed, is a refusal.
- **Baseline commit (PREREG).** The commit of `refs/heads/main` at lock
  time, which must be an ancestor of `origin/main` (pushed), is recorded as
  `baseline_commit`: the baseline arm's harness, whatever `main` becomes.
- **Complete (PREREG).** `experiment.parse_prereg` must read `## Parameters`
  (its rule, metric and guards consistent, *Decision-rule constants* above;
  they are locked with the file's hash like everything else in it),
  whose `experiment` and `branch` must be this experiment's and `baseline`
  must be `main`, and neither
  `case_set_version` nor the `## Run line` section may still hold
  `rule.PENDING_MARK`. The rest of the file is not searched for it.
- **Order (FREEZE).** FREEZE needs the PREREG lock first.
- **Valid (FREEZE, #45).** A lock can't be changed, and a FREEZE.md
  `run-arm` refuses would leave the experiment stuck for good, so `rig lock
  freeze` checks the file first (`freeze.check_lockable`, *Freeze* below):
  its `## Parameters` parse (`experiment.parse_freeze`); it names this
  experiment; its frozen n is not below PREREG's; every listed baseline run
  is in the index (`index.latest`), collected, `arm: baseline`, `valid`, of
  the experiment it names and, if its own (`source: run`, not `reused`),
  made under the locked PREREG (`lock_hashes.prereg_sha256`); no baseline
  run of the experiment is unfinished or unclassified, or made with the
  self-test gate bypassed; then the whole freeze is **recomputed** from the
  baseline runs and every parameter must equal the file's (the listed runs
  are exactly the baseline's valid runs, the frozen n is what the power
  re-check gives), the file is byte for byte the text the reporter renders
  from them (prose included), the private `stable-read.json` is the list
  its hash names, the baseline is below the ceiling and the case set is
  big enough; and the treatment pin is a commit on the experiment branch,
  an ancestor of FREEZE.md's commit, not `main`'s harness, with the harness
  hash given, which is not `baseline_commit`'s (the experiment branch must
  change the harness). It holds the rig's run lock meanwhile, so no run is in flight
  (a run in flight has no index line yet). Re-locking identical content
  skips the check.
- **Ledger.** `$MUNGER_PRIVATE/ledger.json` (`paths.ledger_file`):
  `{"schema": 1, "experiments": {"<exp>": {"prereg": E, "freeze": E}}}`, with
  `E = {file, commit, sha256, ts, branch, remote_url}` (`file`
  repo-relative, `sha256` of the file's bytes, `ts` UTC
  `YYYY-MM-DDTHH:MM:SSZ`, `branch` the experiment branch, `remote_url`
  `origin`'s URL); the PREREG entry adds `baseline_commit` and
  `case_set_version`; the FREEZE entry adds `cases` (the frozen n),
  `treatment_commit` and `treatment_harness_hash`. Updated under an `flock` on `paths.ledger_lock_file`
  and written atomically (temp file in the same folder, `os.replace`, then
  an fsync of the folder). A ledger that doesn't parse is a refusal, never
  overwritten. Re-locking identical content is a no-op (the first entry
  stays; the output says `already_locked: true`); different content is
  refused: a lock can't change.
- **Run gate** (`lock.run_lock_hashes`, called by `runner.run` before the
  export). `experiment=None` (`rig run`, selftest) is not gated
  and stamps every value `null`; an `arm` without an experiment is refused.
  `experiment="shakedown"` (`lock.SHAKEDOWN`, `rig shakedown`) is not gated
  either and stamps nulls, but only with no `arm` and a commit on the pushed
  `main`, `refs/remotes/origin/main` (that commit or an ancestor; local, no
  network), not merely on a local `main`: no shakedown record carries an
  addition's harness.
  Otherwise `arm` must be `baseline` or
  `treatment`. A lock is in force when the ledger holds it, and then the
  sha256 of the file in the public repo's **working copy** and of the file
  at `refs/heads/<branch>` (local, works offline) must both equal it. A
  baseline needs PREREG in force and must run on exactly `baseline_commit`;
  a treatment needs PREREG and FREEZE and must run on a commit of the
  experiment branch that is neither `baseline_commit` nor an ancestor of it,
  and whose harness hash (`collect.harness_hash`) is the FREEZE entry's
  `treatment_harness_hash` (#45: no harness edit once the baseline has been
  seen; an entry without one is refused), and which is not
  `baseline_commit`'s harness hash (a backstop: the branch must change the
  harness). After the export, the run's case-set version (at the pinned case commit)
  must equal PREREG's `case_set_version`. The
  hashes in force go into `record.json`'s `lock_hashes` (a baseline run
  after the FREEZE lock stamps FREEZE too). A refusal is a `RunError`:
  nothing invoked, no run directory, no export.
- **Reading a locked file** (`lock.read_locked(exp, "prereg"|"freeze", repo,
  env)`): the bytes, after the gate's two checks, or a `LockError`. #41 and
  the reporters read PREREG.md and FREEZE.md only through it.

## Arms (`rig run-arm <exp> baseline|treatment`)

#41, `rig/arm.py` (not a `RUNNER_FILES` module: it decides what to run, not
how a run executes). Run in the public repo (or with `--repo`); `--timeout`
and `--stall-seconds` go to every run. It prints the run list's path on
stdout and exits 0 once every slot has a valid run, else 1 (run it again to
resume).

- **Design.** n (`cases`), `runs_per_case`, `case_set_version` and the
  experiment `branch` come from PREREG.md's `## Parameters`
  (`experiment.parse_prereg`), read only through `lock.read_locked`. Once
  FREEZE is locked, n is the **frozen n**: `cases` in FREEZE.md's own
  `## Parameters` YAML-subset block (`experiment.parse_freeze`, *Freeze*
  below), for both arms. A FREEZE without a valid block, or a frozen n
  below PREREG's, is refused (and `rig lock freeze` refuses to lock one).
  After the freeze the baseline arm fills only the added cases' slots (the
  next IDs in sorted order); the treatment waits for them. The cases are the first n IDs of
  `cases/SET` **in sorted order** at `MUNGER_CASES_REF`, whose case-set
  version must be PREREG's. Not file order: the version hashes the sorted
  IDs, so a reordered SET keeps its version, and both arms must still run
  the same cases.
- **Harness.** The baseline runs on the ledger's `baseline_commit`. The
  treatment runs on the experiment branch's tip, **pinned once**: the first
  treatment run fixes it, and a resumed arm keeps the commit its earlier
  runs used (from the index) even if the branch has moved since (it says
  so on stderr). Its harness hash must be FREEZE.md's
  `treatment_harness_hash`, else the treatment is refused before anything
  runs (the run gate checks it again). Runs get `commit=`, so the record's
  `branch` is `null`; the run list names the branch.
- **Schedule.** A slot is (case, run number). Round k is run k of every
  case, in case order; round k finishes before round k+1 starts (the
  pre-registered "run order within an arm"), with up to
  `rule.MAX_PARALLEL_RUNS` slots in flight. Each slot is one
  `rerun.run_slot` (discarded runs are re-run, up to 3 attempts) in one
  worker, so at most 3 runs run at once.
- **Resume.** The index is the source of truth. A slot's earlier attempts
  are the `index.latest` lines with this experiment, arm, case and run
  number (1..`runs_per_case`; other run numbers are not the arm's), put in
  order by `replaces_run_id` and passed as `prior`: a slot with a valid run
  is skipped, a half-done one continues its chain, an exhausted one stays
  given up (and stops the arm: it needs a person). Lines that are not one
  chain are a refusal.
- **Recovering a given-up slot** (#45). `rig run-arm <exp> <arm>
  --reset-slot CASE RUN --reason TEXT` runs nothing: if that slot's chain is
  3 discarded attempts (no valid run), it appends `{ts, experiment, arm,
  case_id, run_number, retired_run_ids, reason}` to the private
  `slot-resets.jsonl` (`paths.slot_resets_file`) and prints it. Retired runs
  stay on disk and in the index (append-only) but belong to no slot, so the
  next `run-arm` starts the slot on a fresh chain of up to 3 attempts. A
  slot with a valid run or fewer attempts can't be reset (exit 1); without a
  non-blank `--reason` it is a usage error (exit 2). The case is never
  dropped and n never changes. Fix the cause first (the attempts' failed
  checks are in the run list). The same command resets a given-up
  **confirmation slot** (#46: run numbers `runs_per_case + 1` to
  `runs_per_case + rule.CONFIRM_RUNS` of one of the arm's cases, once
  attempted); `experiment_report.py confirm` then resumes it.
- **Added cases' stable-read list** (#46, `rig/stableread.py`). Before the
  treatment runs anything, `rig run-arm <exp> treatment` derives the
  stable-read reports of the cases the power re-check added from their own
  baseline runs (same rule as the freeze) and writes them once, with the
  freeze lock's sha256, the run IDs and `locked_at`, to the private
  `stable-read-added.json`. Later treatment run-arms recompute it and refuse
  if it differs, and refuse to write it if a treatment run already exists, so
  the list can't be chosen after seeing treatment data. (Not in the ledger:
  only `rig/lock.py`, a `RUNNER_FILES` module, writes that.)
- **Reuse** (#42, `rig/reuse.py`, not a `RUNNER_FILES` module). Before
  scheduling, a baseline slot with no index line of its own is filled by
  an earlier run instead of a new one. The run's **last** index line must
  be `disposition: valid`, `arm: baseline`, not a self-test probe, not
  `selftest_bypassed` (unless this arm runs under that bypass too), of
  another experiment that holds a PREREG lock in the ledger: so shakedown
  runs (`experiment: shakedown`, `arm: null`), plain `rig run` runs and
  treatment runs never qualify. Its **reuse key** must match: `harness_hash`
  (of this experiment's `baseline_commit`: a docs-only commit to `main`
  keeps it), `runner_version` (now), `case_tree` (at `MUNGER_CASES_REF`),
  `requested_model`, `requested_effort` and `claude_code_version` (the run
  line's), and its `case_set_version` must be PREREG's (both arms share one
  case-set version). A candidate (a qualifying run of the slot's case) that
  differs is a **miss**, logged on stderr naming every differing component
  (`not reusing <run> (...): differs on harness_hash`); a hit says `reusing
  <run> (...)`. Matching runs fill a case's open slots in run-number order,
  oldest first; a run fills at most one slot of an experiment. Reuses are
  recorded in `baseline-reuse.json` in the private experiment folder
  (`reuse.reuse_file`: `slots`, each `{case_id, run_number, run_id,
  experiment, arm, source_run_number, key, reused_at}`, and `misses`, the
  latest per candidate run, `{case_id, run_id, experiment, run_number,
  differs: {component: {want, got}}, checked_at}`) before anything runs,
  and are final: every later `run-arm` of either arm reads them back (so a
  later RUNNER_VERSION change does not undo a complete baseline, as it
  does not undo the arm's own runs), re-checked against the index. The
  reused run's own index lines are never touched: it stays its
  experiment's run. `arm.baseline_runs(exp)` returns every baseline slot's
  valid run with its `source` (`run` or `reused`), or refuses if one is
  missing: the treatment's check, for the reporters.
- **Stopping.** A refusal part-way, an exhausted slot, a crash or SIGINT /
  SIGTERM stops new slots from starting; the runs in flight finish and are
  recorded. A second signal does the same (dying would leave their `claude`,
  in its own session, running uncollected); only SIGKILL stops at once.
- **Refused before anything runs** (exit 1, `refused: ...`): another
  `run-arm` (of any experiment) or a `rig shakedown` running (the rig's run
  lock, below, held for the whole arm, so no slot is run by two processes);
  a lock missing or not matching; the FREEZE problems above; a
  different case set or fewer than n cases; treatment runs on more than one
  commit; and a **treatment while the baseline is incomplete**: any baseline
  slot (n cases x runs) that is not reused and whose chain does not end in
  a valid run (unrun, unclassified, discarded or given up), each named. A
  recorded reuse that no longer holds (its run's last line no longer
  qualifies, or is of another case or case-set version) refuses both arms,
  as does a reused slot the arm has also run.
- **Run list** (`paths.arm_run_list_file`: `<arm>-runs.json` in the
  private experiment folder), rewritten atomically as slots end: `schema`,
  `experiment`, `arm`, `branch`, `commit`, `baseline_commit`, `n`,
  `prereg_n`, `frozen_n`, `runs_per_case`, `case_set_version`, `cases`,
  `max_parallel_runs`, `complete`, `updated_at` and `slots`, in schedule
  order: `{case_id, run_number, round, status, run_id, source, reused_from,
  attempts, error}`, and `reuse_misses` (the reuse record's misses; `[]`
  for a treatment). `status` is `valid`, `exhausted`, `refused`, `error` or
  `pending`; `run_id` is the valid run; `source` is `run` (a run of this
  arm) or `reused` (an earlier experiment's baseline run, with
  `reused_from`: `{experiment, arm, case_id, run_number, run_id, key,
  reused_at}`, `key` the matched components as that run recorded them, and
  no `attempts`); `attempts` are `{run_id, disposition, failed_checks,
  replaces_run_id}`, oldest first. It is a report: the index and the reuse
  record decide what is done.

## Research tool (extra corpus, `rig findable`)

#159, for experiment 004. A case may have an **extra corpus**: `cases/<id>/corpus/X01.md` ... `X25.md`
in the case repo, each with YAML front matter holding exactly `id` (the file stem), `title` and
`date` (`YYYY-MM-DD`, on or before the case's `as_of`), then a Markdown body. Corpus documents carry no
sensors. A case has a corpus exactly when `cases/<id>/corpus/` exists at the ref; a case without one
behaves byte-for-byte as before (no new record key, no new run-line option).

- **Never exported.** The exporter copies `TASK.md` and `documents/` only. The `rig check`
  rules for reports read `documents/` only; `task_render` expects the corpus wording below.
- **Paragraph length** (#170). `rig check` rejects (`corpus_paragraph`) a corpus document with a
  paragraph over the server's `PASSAGE_WORDS` (200), naming the document and the word count: the server
  packs whole paragraphs, so a longer one comes back as one long passage. The check splits and counts with
  the server's own `passages`; the server and `load_corpus` do not refuse such a document. A document that
  does not parse, or whose `id` is not its file name, is reported under the same rule.
- **Hashes.** The corpus is inside the case tree hash (`cases/<id>` is a git tree), so a changed corpus
  changes `case_tree`, the case-set version and baseline reuse, and a key written against the old tree
  must be rewritten. `caseset.corpus_tree_hash(case, commit=)` (None without a corpus) is the git tree hash
  of `cases/<id>/corpus`; the run record carries it.
- **TASK.md wording** (`rig/cases.py`, `CORPUS_OLD`/`CORPUS_NEW`). For a case with a corpus the render
  replaces the template's sentence "Use only the documents in the `documents/` folder." with the sentence
  naming the `research` tool. The shared template is untouched; `rig render` and `rig render --check` apply
  it by the case's `corpus/` directory.
- **Server** (`rig/research_server.py`, a RUNNER_FILES module; stdlib only, no `rig` imports). Claude
  Code starts it, outside the sandbox, as `/usr/bin/python3 -I rig/research_server.py <corpus dir>`. It
  speaks MCP over stdio, name `research`, one tool `research(query: string)` (the agent sees
  `mcp__research__research`) with a neutral description. Backend (`Bm25Backend`, behind the `Backend.search`
  seam, so a web-search backend can replace it): passages of about 200 words packed from paragraphs,
  lowercase `[a-z0-9]+` tokens, BM25 (k1 1.5, b 0.75), top 5, ties by document id then passage position;
  each result shows id, title, date and the passage; there is no way to fetch a whole document.
- **Run line.** Only for a case with a corpus: `--mcp-config` (one stdio server) before `--strict-mcp-config`
  (kept), and `mcp__research__research` appended to `--allowedTools` only (`--tools` lists built-ins and is
  unchanged). That makes it callable under `dontAsk`, by the main agent and by subagents that list it.
  The runner copies the corpus at the export's case commit into `<run dir>/research-corpus/` (under the
  private root, so under `/Users`: the sandbox and the `Read(//Users/**)` deny hide it and the server
  code from the agent; never in the export), checks it loads, and passes that folder to the server. A
  malformed corpus refuses the run. So does a private root (or its `runs/`) that, symlinks followed, is not
  under a folder the run line denies (`runline.denied_roots()`, i.e. `/Users`; `runner.check_private_root`,
  #170): nothing else hides the copy. Runs without a corpus are not checked, and there is no bypass (tests
  patch `denied_roots` in process). The record gains `research: {served, corpus_hash, corpus_dir, server,
  tool}`; validity then expects `mcp__research__research` in the init tools and exactly one connected
  `research` server in `mcp_servers`. `rig init --research` renders the run line with the wiring in PREREG
  (placeholders `{RESEARCH_SERVER}` and `{RESEARCH_CORPUS}`).
- **`rig findable <case> [--ref]`** (`rig/findable.py`, not a RUNNER_FILES module). Reads
  `keys/<case>.risk.json` (`carrier`, `party`, `detail`, `queries`, `company_query`) and checks the
  corpus shape (exactly `X01`..`X25`, valid front matter, dates not after `as_of`), then passes (exit 0) if at
  least one query returns a passage of the carrier among the top 5 and `company_query` alone does not.
  Working copy by default, `--ref` for `MUNGER_CASES_REF`.
- **Env overrides** work as for every command: `MUNGER_CASES=<repo> MUNGER_CASES_REF=<ref> MUNGER_PRIVATE=<dir>`.
- Tests: `tests/test_research.py`. The live wiring is not unit-testable (the fake claude starts no servers);
  it was proven by hand on a throwaway case (see the PR).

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
- **Dossier size** (#106). The reports together must fall in the case
  set's range: `cases/DOSSIER_WORDS` (`paths.dossier_words_file`), one line
  `<min>-<max>` in words (commas allowed, `#` comments ignored), read from
  the same source as the case. Without the file the range is 25,000-35,000
  words (#20's small cases). Spec v3's large cases use `300000-450000`. A
  malformed file is an error (exit 1).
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
- **Verdict** (#32, `rig/verdict.py`, a `RUNNER_FILES` module since #29 imports it). Read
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

### Key figures, trap outcomes and G1 (#120, #126)

`rig/figures.py` and the metric seam `rig/metrics.py` (neither a
`RUNNER_FILES` module). For a case whose key has `traps`, `rig score` adds a
`key_figures` object: `block` (whether the answer had one), `trap_outcomes`
(per trap: `id`, `kind`, `primary`, `outcome` = `correct`, `bait_taken` or
`other`), `primary_traps`, `traps_correct`, `trap_correct` (correct primary
traps ÷ primary traps), `bait_taken`, `non_trap_figures` and
`key_figure_errors` (G1: non-trap figures not right, by name). No values are
printed. Details in `rig/figures.py`'s docstring:

- The scorer reads the **first** ```` ```yaml key_figures ```` block in
  `answer.md` with 001's parser and `n/a` set (`n/a`, `na`, `n.a.`, `null`,
  `none`, `~`).
- An omitted trap is `bait_taken` when a targeted figure holds any number,
  not only one near the bait (#118, settled on #128).
- A run with no block (or no answer) is valid and scored: every trap is
  `other` and every non-trap figure a G1 error. `block: false` flags it.
- `n/a` on a figure the key gives a value for is wrong (a G1 error), since
  writing `n/a` always clears the grounding hook (#121).
- **The seam** (`rig/metrics.py`): a target metric is a named per-run
  scorer (run directory + key -> exact `Fraction`); `read_coverage` and
  `trap_correct` are the two; `key_figure_errors` is a guard scorer (an
  error count). API: `run_score(name, run_dir, key)`, `guard_count`,
  `check_key_supports` (a key without primary traps cannot name
  `trap_correct`), `score_figures`, `case_mean`. `rule.METRICS` names what
  a PREREG may choose; every entry has a scorer here (`named` too, below).
  A key check and a scorer take the optional `env` (`run_score(name,
  run_dir, key, env)`, `check_key_supports(name, key, env)`), as the planted
  risk's key is read from `MUNGER_PRIVATE`. `needs_key_check(name)`
  says whether a metric or guard can refuse a key; `rig init` checks the
  case set's keys only for those (#132).

### The planted risk and metric `named` (#160, `rig/risk.py`)

Experiment 004 (inversion) scores whether a memo names one risk planted in
the case. A case may have a sidecar key `keys/<case_id>.risk.json` beside
its answer key (`list_keys` ignores it): `{"carrier": "<doc id>", "party":
[wordings], "detail": [wordings], "queries": [...], "company_query": "..."}`.
Per run, in code:

- **named** (the metric): the final `answer.md` holds at least one `party`
  wording and at least one `detail` wording, compared on text with case
  folded, whitespace collapsed, curly and straight quotes alike and hyphen,
  en dash, em dash and minus alike. A wording must start at the start of a
  word but may end inside one ("art" is not in "party", "supplier" is in
  "suppliers"); one that starts with a digit must start at the start of a
  number ("50m" is in "GBP50m", not in "250m" or "3.50m"); one that starts
  with any other character matches anywhere (#170). The same matcher finds the `party`
  wordings below. No answer scores 0.
- **retrieved** (report-only): `carrier` is a whole token (letters, digits
  and `_` do not touch it; any case) in a result of
  `mcp__research__research` in `transcript.jsonl` or any `*.jsonl` under
  `session/` (subagents).
- **tripwired** (report-only): a `party` wording is inside a section (from a
  `## ` heading) of the collected `responses.md` whose `response:` line says
  `tripwire`; no file scores 0.
- Diagnostics: whether a `party` wording is in the collected `postmortem.md`;
  whether one is in the collected `paymap.md` ("Pay map names the party",
  #181); whether an entry of the collected `paychecks.md` whose finding is
  `confirmed` holds a `party` or `detail` wording ("Paycheck confirmed",
  #181); whether a `party` wording is in the collected `moatmap.md` ("Moat
  map names the party", experiment 008); whether an entry of the collected
  `moatchecks.md` whose finding is `fragile` holds a `party` or `detail`
  wording ("Moatcheck fragile", experiment 008); lines per `hook` name in
  `addition-log.jsonl` (any name: 006's `incentives_prompt`,
  `incentives_paths`, `paymap_check`, `paycheck_gate`, `incentives_hint`,
  and 008's `moat_prompt`, `moat_paths`, `moatmap_check`, `moatcheck_gate`,
  `moat_hint` need no change); the verdict spread per arm. An absent file
  scores 0. `paychecks.md` is read by the rules of 006's own gate
  (`.claude/hooks/incentives.py`, restated in `rig/risk.py`, not imported):
  an entry opens at a heading of any level whose text is `P<n>` or `<n>.`;
  its `finding` line may be a list item or bold; the finding is confirmed
  when it starts with the word `confirmed` (`confirmed.`, `confirmed, see
  note 12`). `moatchecks.md` is read by the same rules restated from 008's
  gate (`.claude/hooks/moat.py`): an entry opens at `M<n>` or `<n>.` and the
  finding is fragile when it starts with the word `fragile`. The two pay
  figures (table columns and JSON keys) are emitted only when at least one
  scored run's `record.json` `collection` has the `paymap` key, and the two
  moat figures (formatted as `N of M` counts in the per-arm table) only when
  at least one scored run's `collection` has the `moatmap` key, so earlier
  experiments' `final` output is as it was.

Under `--rule margin` the case's one planted risk is its one **primary
trap** (a missed trap-run is a run with named 0), with the same constants
as `trap_correct`: 15-point mean lift, half the baseline's misses fixed,
no case below its baseline, 85% ceiling, G1-G4 unchanged. G1 is 0 in both
arms for a case whose key has no key figures (a key with figures still
counts its figures not right; no key needs traps under `named`).
`rig init` refuses (exit 1) a case with no valid `.risk.json`, and needs
`--case-set-version`.

```
rig init --branch exp/004-inversion --slug inversion --metric named --direction up \
    --rule margin --cases 3 --case-set-version <rig set-version> --hypothesis "..."
experiment_report.py freeze 004-inversion     # then rig lock freeze
experiment_report.py final 004-inversion
```

Reporting reuses margin's: `margin.run_detail(..., metric)` gives each run
one synthetic trap outcome (`planted_risk`) and the usual `decide` computes
the per-case rates, lift, misses fixed and the trap-level sign-flip p
(report-only; here over the cases' risks). Under `named` RESULT.md says
"named rate" for "trap-correct rate" and gains a `planted-risk` section
(per-case and per-arm named, retrieved and tripwired, postmortem names the
party, pay map names the party, paycheck confirmed, verdict spread, hook lines); `results.public.json` gains
`planted_risk` (per-case counts only: a verdict in a per-case entry would
fail the leak check, so the spread is per arm) and the private `final`
entry the same with real case IDs. Freeze adds `retrieved` and `tripwired`
to each baseline run's private row and a baseline line in PRIVATE.md. The
other metrics' outputs are byte-identical.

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

## Public leak check (`rig leak-check <draft> [--out <file>]`)

`rig/leak.py` (#44, not a `RUNNER_FILES` module: it runs inside the
reporter, after the runs, and nothing on the run path imports it; a test
checks both). Every public write goes through it: the reporter (#45-#49)
writes `results.public.json`, `FREEZE.md` and `RESULT.md`'s generated
sections only with `leak.write_public(path, text, env=None,
forbidden=None)`, which raises `leak.LeakError` (`violations`) and writes
nothing, or `leak.LeakCheckError` if the check can't run. `rig leak-check
<draft> --out <file>` does the same from the command line (without `--out` it
only checks). Exit 1 on a refusal, naming each rule and location (`line N`,
or a JSON path such as `$.cases[1].verdict`) and never the matched text.
Full rules in the module docstring.

- **Forbidden text** (loaded fresh each call; fails closed: a key that
  doesn't load, a case in `cases/SET` without a key, an unreadable case
  tree, notes file or run record, a missing `runs/`, or a run directory
  without `record.json` is a `LeakCheckError`): every key's sensors and
  every report's last line (`sensor`) and `secret_strings`
  (`secret_string`); every report file name and its stem (`report_name`);
  non-opaque case IDs and each case's `company` (`case_name`); any 8-word
  shingle of any report of any case under `cases/` at `MUNGER_CASES_REF`, at
  a key's `case_tree` or at a run record's `case_tree` (the version the run
  saw) (`dossier_shingle`); any line (16+ characters, 3+ words, Markdown prefix
  dropped) or 8-word shingle of any `keys/*.md` (any case of `.md`), keyed or
  not (`key_notes`);
  and the `message` of every `activity` entry of every run record, whatever
  its action, whole or as an 8-word shingle (`hook_message`). Hook output is
  not a tool result, so #29's contamination check never sees it.
- **Matching** ignores case and treats any whitespace run as one space; names
  must stand alone. Every string is also matched as its run of words, and
  shingles are runs of words: letters and digits after dropping zero-width
  and other format characters, accents and case and width (NFKC)
  differences, so punctuation, quotes, dashes, `_`, Markdown emphasis and
  table pipes only separate words. Each text is also checked with
  percent-encoding, backslash escapes and HTML entities undone, and with
  Markdown link targets and HTML tags dropped and line-break hyphenation
  joined. JSON strings are checked after decoding, each and all joined.
  Deliberate disguise (look-alike letters from another script, base64) is
  out of scope.
- **Per-case verdicts in text** (`per_case_verdict`, spec story 36): a line
  or table row naming a case (opaque ID, case ID or `company`) that holds
  `buy`, `pass` or `too hard`; or a verdict word in any row of a table whose
  header has a case/ID column and a verdict-like column. Verdict words on
  lines naming no case are fine. JSON strings are checked the same way.
- **Public JSON** (`.json`): keys only from `leak.PUBLIC_JSON_KEYS` or data
  keys (opaque case IDs, positions `"1"`..`"200"` (`leak.MAX_POSITION`), `leak.LENGTH_BUCKETS`
  `<2k`, `2-5k`, `5-10k`); no `VERDICT_SET_KEYS` field; no verdict key or
  value inside a per-case entry (per-arm aggregates such as
  `verdict_hit_rate` are fine); cases only as `C01`-style IDs; reports only
  as `position` (1-200) and `length_bucket`; no duplicate keys, no `NaN`.
  Reporter tickets add the keys they publish to `PUBLIC_JSON_KEYS`.
- **Gaps**: a hook message longer than 4096 characters is checked only as
  far as the record kept it; `TASK.md` (mostly the public template) is not
  shingled, though its company name is caught; a paraphrase shorter than 8
  words is not caught.

## Freeze (`experiment_report.py freeze <exp>`)

#45, `rig/freeze.py` (not a `RUNNER_FILES` module), with the stages' shared
plumbing in `rig/report.py`. Run in the public repo with the experiment
branch checked out (or `--repo`), once the baseline arm is complete and
before any treatment run. Exit 0 when FREEZE.md is written or the
experiment stopped at the ceiling; 1 on a refusal (on stderr; nothing public
written); 2 usage. Details in the module docstring.

- **Inputs.** PREREG.md through `lock.read_locked`; the baseline's runs as
  the treatment sees them (`arm.baseline_runs`: per slot of PREREG's n
  cases x runs, the valid run ending its chain, or the earlier experiment's
  run it reuses, #42); each scored on PREREG's target metric through the
  seam (`metrics.run_score`, an exact fraction) and with `score.score_run`
  for the reports it read. It holds the rig's run lock while it reads them.
- **Rule.** PREREG's `rule` picks the freeze. Everything below is
  `sign_flip`'s unless it says otherwise. Under **`margin`** (#133): the
  ceiling is on the target metric (`trap_correct`), compared exactly (case
  score = exact mean of its runs; above `rule.MARGIN_CEILING`, 85% = 17/20,
  stops, and exactly 85% goes on); **no power re-check**: the frozen n is
  PREREG's n, nothing is added and nothing can fall short; the stable-read
  list is still made, the same way, for G3; FREEZE.md's block is
  `experiment.MARGIN_FREEZE_KEYS` and its prose has no power section.
- **Refusals.** FREEZE.md already locked; another branch checked out; a
  `run-arm` or shakedown running; a baseline slot without a valid run; a
  baseline run of the experiment unfinished or unclassified; **any baseline
  run of the experiment made with the self-test gate bypassed** (these two
  look at the experiment's own index lines only); a used run not collected,
  not valid, made with the gate bypassed, of another case or case-set
  version, or (its own runs only; a reused run ran under its own
  experiment's PREREG and #42 matched its reuse key) under another PREREG or
  harness commit; an answer key for another case tree; a leak.
- **Ceiling.** Case score = mean of its runs' read coverage; the baseline
  mean = mean of the case scores. Above `rule.CEILING` (85%; exactly 85%,
  within 1e-9 of float rounding, is not above): outcome
  **Stopped at ceiling**, written to `RESULT.md`'s generated `outcome`
  section and `results.public.json` (`stage: freeze`, `outcome`,
  `stopped_at_ceiling`, `mean_read_coverage`, `ceiling`, `n`,
  `runs_per_case`, `case_set_version`, `baseline_commit`,
  `baseline_run_ids`), recorded privately; no FREEZE.md. Under `margin` the
  JSON has `rule`, `metric` and `baseline_mean` (the exact mean as a float)
  in place of `mean_read_coverage`.
- **Power re-check.** `stats.power_recheck` on the case scores' runs; frozen
  n = PREREG's n + `cases_to_add` (n only grows). The added cases are the
  next IDs of `cases/SET` in sorted order, so **spare cases must be in
  `cases/SET` before PREREG is locked** (the case-set version pins the set)
  and must sort after the first n. If the set is too small (shortfall) the
  numbers are recorded privately, no FREEZE.md is written, and it exits 1:
  that case set can't reach the pre-registered power.
- **Stable-read list.** Per case, the reports read in at least
  `ceil(rule.STABLE_READ x runs)` of its baseline runs, in key order, saved
  as `stable-read.json` in the private twin (`paths.stable_read_file`:
  `{schema, experiment, rule: {stable_read, runs_per_case, min_reads},
  baseline_run_ids, stable_read: {case: [file]}}`); FREEZE.md publishes only
  the sha256 of that file's bytes. It covers PREREG's n cases; an added
  case's stable-read reports follow the same rule from its own baseline
  runs, which all finish before any treatment run; the treatment gate locks
  them (#46, *Arms* above).
- **Treatment pin.** FREEZE.md records the experiment branch's tip when it
  is generated (`treatment_commit`) and its harness hash
  (`treatment_harness_hash`); the lock copies both into the ledger, and
  `run-arm` and the run gate refuse a treatment run with another harness
  hash. Commits after the freeze (FREEZE.md itself, notes) are fine;
  harness edits are not. A branch whose harness hash is `baseline_commit`'s
  (it doesn't change the harness) is refused by the reporter, the lock and
  the run gate.
- **FREEZE.md** opens with `## Parameters` (YAML subset,
  `experiment.freeze_keys(rule)`, read by `experiment.parse_freeze`, which
  requires exactly these keys and always returns `rule`). A block with no
  `rule` key is `sign_flip`'s (001's predates the choice, and `sign_flip`'s
  FREEZE.md is unchanged by #133); one with `rule: margin` holds
  `MARGIN_FREEZE_KEYS`: `experiment`, `rule`, `metric`, `cases` (equal to
  `prereg_cases`: n never grows), `prereg_cases`, `runs_per_case`,
  `case_set_version`, `baseline_commit`, `treatment_commit`,
  `treatment_harness_hash`, `baseline_mean`, `ceiling`, `stopped_at_ceiling`,
  `stable_read_sha256`, `baseline_runs`. `rig lock freeze` refuses a block
  whose rule is not PREREG's. `sign_flip`'s keys: `experiment`, `cases` (frozen n),
  `prereg_cases`, `runs_per_case`, `case_set_version`, `baseline_commit`,
  `treatment_commit`, `treatment_harness_hash`, `mean_read_coverage`,
  `ceiling`, `stopped_at_ceiling` (false), `sigma2`, `target_lift`,
  `assumed_omega`, `z_alpha`, `z_beta`, `power`, `min_cases`, `n_required`,
  `cases_to_add`, `stable_read_sha256`, `baseline_runs` (ordered by case,
  then run number; each `{run_id, source, experiment}`, `source` `run` for
  the arm's own run or `reused` for one from an earlier experiment). The prose below is rendered from the same values: the
  ceiling result, the power inputs and result, the stable-read hash, the
  pin, the run IDs and the next steps. No case ID, report name or per-case
  number is public.
- **The order after it** (settled by #45): commit and push FREEZE.md, `rig
  lock freeze <exp>` (which recomputes and checks it); `rig run-arm <exp>
  baseline` (runs only the added cases, using the frozen n); `rig run-arm
  <exp> treatment` (refused until every baseline slot of the frozen n has a
  valid run).
- **Private outputs** (`rig/report.py`): `results.json`
  (`paths.private_results_file`, one key per stage; `freeze` holds per case
  its opaque ID, mean and runs (run ID, run number, coverage, reports read
  and unread), the power inputs and result, `frozen_n`, `set_size`,
  `shortfall`, `stable_read`, and the pin) and `PRIVATE.md`
  (`paths.private_report_file`, generated section `freeze`).
- **Shared plumbing for #46/#47** (`rig/report.py`): generated sections are
  `<!-- generated: <name> -->` ... `<!-- /generated: <name> -->`
  (`set_section` replaces only what is between them; `result_skeleton`
  starts a new RESULT.md with the human sections Interpretation, Next step,
  Merge line and Kept-addition tag); `update_private_results(name, stage,
  data)`; `opaque_ids(cases)` (the frozen cases, sorted, as `C01`...);
  `p_text(p, alpha)`, how every p-value (sign-flip and Fisher) is printed:
  more digits when rounding would put it on the other side of alpha
  (0.049995 is never "0.05"). Check
  every public text before writing anything (`report.check_public`, which
  runs `leak.check_text` on each), then write each with `leak.write_public`.

## Confirm (`experiment_report.py confirm <exp>`)

#46, `rig/confirm.py` (not a `RUNNER_FILES` module). Run in the public repo
with the experiment branch checked out (or `--repo`), once the treatment
arm is complete; `--timeout` and `--stall-seconds` go to every confirmation
run. It holds the rig's run lock throughout. It is the same under both rules:
#11's stable-read flag-then-confirm is `sign_flip`'s veto and `margin`'s G3
(#133); PREREG and FREEZE must name the same rule. Exit 0 when the flags (and
confirmations) are recorded; 1 on a refusal or an incomplete confirmation
(run it again to resume); 2 usage. Details in the module docstring.

- **Inputs.** PREREG.md and FREEZE.md through `lock.read_locked`; the
  baseline's runs through `arm.baseline_runs` (reused runs included: the
  index filtered on experiment and arm would miss them) and the treatment's
  through `arm.treatment_runs`; runs retired in `slot-resets.jsonl` belong to
  no slot. Each used run is checked (valid, collected, not bypassed, its
  case and case-set version, the key's case tree; the experiment's own runs
  also their PREREG/FREEZE hashes and harness commit) and scored with
  `score.score_run`.
- **Stable-read lists** (`rig/stableread.py`). PREREG's n cases:
  `stable-read.json`, refused unless its sha256 is FREEZE.md's
  `stable_read_sha256` and its run IDs are still the baseline's. Added cases:
  `stable-read-added.json` (locked by the treatment gate, *Arms* above),
  refused unless it is still what their baseline runs give and was locked no
  later than the first treatment run started.
- **Flags.** A stable-read report the treatment read in at most
  `rule.FLAG_MAX_READS` (1) of the case's `runs_per_case` runs. None: the
  stage records that and exits 0, running nothing.
- **Confirmation runs.** Per flagged **case** (one set serves all of the
  case's flagged reports), `rule.CONFIRM_RUNS` (10) more runs per side,
  ordinary experiment runs (same records, index and gate; discarded runs
  re-run up to 3 attempts) **tagged by run number**: `runs_per_case + 1` to
  `runs_per_case + 10`, which `run-arm` never treats as its slots. Baseline
  side on `baseline_commit`, treatment side on the commit the treatment arm
  ran on. **Arms alternate**: started in the order baseline k, treatment k,
  baseline k+1, ... (case by case within each k), up to
  `rule.MAX_PARALLEL_RUNS` at once. The schedule, statuses and attempts go to
  the private `confirm-runs.json`. A given-up slot stops the stage and needs
  a person (`rig run-arm <exp> <arm> --reset-slot CASE RUN --reason TEXT`);
  SIGINT/SIGTERM lets the runs in flight finish. Index lines with run numbers
  above `runs_per_case` that are not a flagged case's confirmation slots
  are refused.
- **Confirmation.** Per flagged report, `stats.fisher_one_sided` on the 10
  new runs per side only (treatment reads less); confirmed when p <
  `rule.FISHER_ALPHA` (0.05).
- **Outputs, private only.** `results.json`'s `confirm` entry: `complete`,
  `confirmed_regression` (`null` while incomplete), the rule values,
  `baseline_commit`, `treatment_commit`, `treatment_harness_hash`,
  `stable_read` (`cases`, `source` frozen/added, both files' sha256),
  `treatment_runs` (per case: run ID, number, reports read), `flags` (case,
  opaque ID, report, treatment reads of runs, run IDs), `confirmations`
  (case, opaque ID, report, reads/totals per side, `p`, `confirmed`) and
  `confirmation_runs` (per case and arm). `PRIVATE.md` gets a generated
  `confirm` section. Nothing public: `final` publishes the veto (opaque IDs).

## Final (`experiment_report.py final <exp>`)

#47, `rig/final.py` (not a `RUNNER_FILES` module). Run in the public repo
with the experiment branch checked out (or `--repo`), after `confirm` has
completed. It holds the rig's run lock while it reads and checks the runs.
Exit 0 when the outcome is written; 1 on a refusal (on stderr; nothing
written, public or private); 2 usage. Details in the module docstring.

- **The runs.** The main test uses run numbers 1..`runs_per_case` of every
  frozen case only: the baseline's through `arm.baseline_runs` (reused runs
  included), the treatment's through `arm.treatment_runs`. No case is
  dropped and nothing stops early. Confirmation runs only decide the veto.
- **The veto** is `results.json["confirm"]["confirmed_regression"]`.
  Refused if `confirm` is missing or not `complete`, or if the entry is not
  what the runs give now: the flags, the Fisher confirmations (on the valid
  run ending each confirmation slot's chain), the confirmation run IDs and
  the stable-read lists are recomputed (`confirm`'s own checks, including
  retired valid runs on either arm and stray run numbers) and must match.
- **Integrity checks** on every scored run (main runs of both arms, reused
  baseline runs, confirmation runs): `lock_hashes` match the ledger
  (`prereg_sha256` and `baseline_commit` of the run's own experiment,
  `freeze_sha256` the FREEZE lock's; a baseline main run may predate the
  freeze; `null` and a dict of nulls both mean "no locks" and never match);
  after `git fetch origin <branch> main` the PREREG and FREEZE commits,
  FREEZE's `treatment_commit` and the treatment's commit are on
  `origin/<branch>` and `baseline_commit` on `origin/main`, and `origin` is
  still the URL the locks recorded; one harness hash per arm
  (`baseline_commit`'s; FREEZE's `treatment_harness_hash`); PREREG's
  `case_set_version`; `settings` and `disallowed_tools` equal to the locked
  PREREG.md's `## Run line` with the run's `{EXPORT}` and `{EXPORT_ROOT}`
  filled in (`final.run_line_template`).
- **Scores.** Each main run is scored on PREREG's target metric through the
  seam (`metrics.run_score`): an exact fraction, so case means, **flat**
  (difference exactly 0) and the thresholds involve no float rounding.
- **Outcome** (`rule.OUTCOMES`), by PREREG's rule. Under `sign_flip`: a
  confirmed regression is **Regression**; else p < `rule.ALPHA` and mean
  lift >= `rule.LIFT_FLOOR` (1/20) is **Win**; else **Not shown**. p is
  `stats.sign_flip_p` on the per-case differences; the interval
  `stats.sign_flip_interval` at `rule.INTERVAL_LEVEL`. Under `margin`: see
  *Rule margin* below. A baseline that stopped at the ceiling already has its
  outcome from `freeze`: `final` refuses. `final` on 001's shape gives
  byte-for-byte the outputs it gave before #133
  (`tests/fixtures/golden/sign_flip_001_shape/`, checked by
  `test_final.SignFlipUnchanged`).
- **Variance** (story 28): run-to-run per arm (mean over cases of each
  case's sample variance of its run scores) and between cases (sample
  variance of the case means per arm, and of the differences).
- **Slot resets.** Resets and retired runs per arm are published; any
  treatment reset adds a **Selection risk** note to the outcome (resets
  can select for valid runs if the addition makes runs unclean). Reasons
  stay private.
- **Public outputs.** `RESULT.md` generated sections `outcome`, `cases`
  (per-case table by opaque ID, counts improved/worse/flat),
  `regression-veto` (stable-read reports, flags and Fisher confirmations by
  opaque ID and report position) and `variance`; `results.public.json`
  (`stage: final`, `outcome`, `n`, `runs_per_case`, `mean_lift`, `p`,
  `interval` (an unbounded side is `null`), `alpha`, `lift_floor`,
  `interval_level`, `improved`/`worse`/`flat`, `cases`, the variances,
  `regression` {`confirmed_regression`, rule values, `stable_read`
  {case: [position]}, `regression_flags`, `confirmations`}, `slot_resets`,
  the commits, harness hashes and run IDs, `confirmation_run_ids`). It
  overwrites the file. Human sections of `RESULT.md` are never touched.
- **Private outputs.** `results.json`'s `final` entry (per case and run:
  run ID, read/total, reports read and unread; exact lift and differences;
  slot resets with reasons; the scored runs) and `PRIVATE.md`'s `final`
  section.
- **Reading and verdicts** (#49, `rig/reading.py`; stories 24-26;
  diagnostics, no vote). Main-test runs only. Per arm: `full_read_rate` and
  `mean_line_share` (`rig/fullread.py`, lines attributed per tool call;
  each run's value averaged over the case's runs, then over cases),
  `verdict_hit_rate` (hits / (hits + misses) pooled over runs, the verdict
  re-read from `answer.md`; `null` with no valid verdict) with
  `verdict_hits`, `verdict_misses`, `verdict_missing`, `verdict_invalid`.
  Skips (sensor in no tool result) over report-runs, per arm (`count`,
  `skipped`, `skip_rate`), by position and by length bucket (`<2k`,
  `2-5k`, `5-10k` words, `len(text.split())` at the key's `case_tree`; a
  report over 10,000 words, or a case over `leak.MAX_POSITION` = 200
  reports, makes `final` refuse). The **secondary metric** (#106,
  `rule.SECONDARY_METRIC`, pre-registered in PREREG.md's `## Secondary
  metric`, no vote): the defensible-verdict hit rate paired by case (a run
  scores 1 if its verdict is in the defensible set, else 0, missing and
  invalid included; case score = mean over its runs), with `baseline_mean`,
  `treatment_mean`, `mean_lift`, the exact one-sided sign-flip `p` and
  `improved`/`worse`/`flat`. Public: RESULT.md section `reading`,
  `results.public.json` `reading` {`baseline`, `treatment`, `secondary`,
  `skips` {`by_position`, `by_length_bucket`}}. Private: `results.json`'s `final.reading` adds per
  run its verdict and hit and per report its file, words, bucket, read,
  line share and full read.
- **Rule margin** (#133, `rig/margin.py`; #115, #120 §5-§7). Per main run,
  besides its `trap_correct` score: its trap outcomes
  (`metrics.score_figures`), its G1 count
  (`metrics.guard_count("key_figure_errors")`) and its verdict.
  - **Vetoes.** G1 `key_figure_errors`: in some case the treatment's
    errors summed over its runs exceed the baseline's by at least
    `rule.G1_VETO_EXCESS`. G2 `defensible_verdicts`: in some case the
    treatment's count of runs with a defensible verdict is below the
    baseline's by at least `rule.G2_VETO_DROP`. G3 `stable_read`: `confirm`'s
    confirmed regression, unchanged. Any veto is **Regression**, and
    RESULT.md and `guards_fired` name the guards that fired (G order).
  - **Win**: mean lift >= `rule.MARGIN_LIFT` (3/20), fixed missed trap-runs
    (baseline missed - treatment missed, pooled over cases; a missed
    trap-run is a primary trap not correct in one run) >=
    `rule.MARGIN_FIXED_SHARE` of the baseline's missed trap-runs (a
    baseline with none fails this), and no case below its baseline. Else
    **Not shown**.
  - **Reported, no vote**: per-case and per-trap trap-correct rates per arm
    (traps by 1-based position in the answer key and kind; never a figure
    or bait value; IDs only privately), the share of misses fixed, the
    bait-taken rate per arm, stale-trap outcomes, runs with no key_figures
    block, G1-G4 counts (G4: `rule.G4_COST_RISE` on the median cost per
    run, `null` when it can't be computed), the trap-level exact one-sided
    sign-flip p over the primary traps' run-averaged differences (ties
    dropped; `null` when all tie; it covers these traps only), and the hook
    evidence: Stop-hook blocks per run (activity entries `mechanism: hook`,
    `action: block`, from the stream; all hooks together), and the
    grounding hook's evidence below.
  - **Grounding hook evidence** (#138, report-only). The hook
    (`exp/003-grounding`'s `.claude/hooks/grounding.py`, frozen at
    `003-detector-freeze`) appends `{"event": "Stop", "hook": "grounding",
    "action", "items"}` to `$RIG_ADDITION_LOG` per firing: `block` with the
    failure lines it blocks on, `allow` with the lines still failing once it
    has blocked 3 times (else `[]`), `error` with `[]`. `final` reads those
    lines from each run's `addition-log.jsonl` (the activity drops `hook`,
    and read-before-stop's `Stop` lines carry none, so it can't tell the two
    apart). **Caught**: an item of a `block` line names one of the trap's
    key `figures`; an item names the figures before its first ` · ` or `:`
    (`roic_pct · tax_charge 2019 = ...: <reason>`, `fcf_m: no line for
    ...`, `fcf_m, fcf_cum_12y_m · ...`). Block A's `no out/working.md`
    names none, `allow` lines are not catches (the model never saw them),
    and a key figure named differently from the hook's figure never
    matches. **Fixed**: the final trap outcome is correct. Per primary trap
    and arm: runs `not_caught`, `caught_fixed`, `caught_not_fixed`, and
    `no_hook_log` (no grounding line: every baseline run). Per arm: runs
    with a hook log, runs that **ended at the hook's limit** (last
    grounding line `allow` with items) and runs that **ended at the shared
    cap** of 8 Stop blocks (#111: the last Stop firing in the stream, the
    Stop-hook entries with the highest `turn_index`, has a `block` that
    Claude Code overrode; a hook's `continue: false` would look the same,
    and neither 003 hook returns it). An arm with no grounding line is one
    sentence in RESULT.md, not a table column.
  - **No secondary metric** (`reading` has no `secondary`): defensible
    verdicts vote as G2.
  - **Public outputs.** RESULT.md sections `outcome`, `cases`, `traps`,
    `guards`, `regression-veto` (G3), `variance`, `reading`,
    `cost-activity`, `hook-evidence`, `run-accounting`, `harness-coverage`.
    `results.public.json`: `rule`, `metric`, `margin` {`min_lift`,
    `min_fixed_share`, `lift_met`, `fixed_met`, `no_case_lower`},
    `mean_lift`, `missed_trap_runs`, `trap_runs`, `fixed`, `fixed_share`,
    `guards_fired`, `cases` (with `missed_trap_runs`), `traps` [{`case`,
    `trap`, `kind`, `baseline_rate`, `treatment_rate`, `difference`}],
    `trap_test` {`p`, `traps`, `traps_differing`, `report_only`},
    `bait_taken`, `stale_traps`, `no_block_runs`, `guards` [{`guard`,
    `label`, `veto`, ...}], `hook_blocks` {`summary`, `per_run`},
    `grounding_hook` {`traps` [{`case`, `trap`, `kind`, `baseline`,
    `treatment`: {`not_caught`, `caught_fixed`, `caught_not_fixed`,
    `no_hook_log`}}], `runs` {arm: {`runs`, `runs_with_hook_log`,
    `at_hook_limit`, `at_shared_cap`}}, `report_only`}, and the
    common keys (commits, variances, `regression`, `slot_resets`, run IDs,
    `reading`, `cost_activity`, `run_accounting`, `harness_coverage`); no
    `p`, `interval`, `alpha` or `lift_floor`. Every key is in
    `leak.PUBLIC_JSON_KEYS`.
- **Hooks for #48-#50.** `final.compute` returns everything read
  (`records` of every scored run, `per_case`, `scored`, `resets`, `keys`);
  a new RESULT.md section is a `(name, renderer)` pair in
  `final.RESULT_SECTIONS`, a new public number a key in
  `final.public_results` (and in `leak.PUBLIC_JSON_KEYS`, with a test).

### Run accounting and the HARNESS_COVERAGE line

#48, `rig/accounting.py` (not a `RUNNER_FILES` module), written by `final`.
Details in the module docstring.

- **Run accounting** (story 29). Every index line of the experiment with an
  arm (self-test probes left out), plus the baseline runs it reused, is in
  exactly one class per arm: **used** (own runs scored in the main test),
  **reused** (#42, from `baseline-reuse.json`), **confirmation** (the valid
  run ending each confirmation slot's chain), **discarded** (an unclean,
  infra-failed or unclassified attempt replaced by a later attempt of its
  slot: its failed validity checks and the `replaces_run_id` chain's next
  run) or **retired** (an attempt of a given-up slot reset in
  `slot-resets.jsonl`). A run in none of them refuses `final` (exit 1,
  nothing written): the accounting must add up. Slot resets per arm are
  counted alongside (the reasons stay private). Reuse misses (candidates
  whose reuse key differed, from `baseline-reuse.json`) are listed with the
  names of the differing components only; their values stay private.
- **HARNESS_COVERAGE.md line** (story 30): `**<outcome>**: <lift> points of
  read coverage (90% interval ...), p = ..., n = <cases> cases x <runs> runs
  per arm[, N treatment slot resets] ([<exp>](experiments/<exp>/RESULT.md))`.
  Under `margin`: `**<outcome>**: <lift> points of trap-correct rate, <F> of
  <M> baseline missed trap-runs fixed, guards fired: <names or none>, n = ...`.
  `final` prints it (`HARNESS_COVERAGE.md Result column: ...`); a person
  pastes it into the row the experiment tested (the rig does not know which).
- **Public outputs.** `RESULT.md` generated sections `run-accounting` (the
  counts per arm, then the discarded and retired runs, reused runs and reuse
  misses, by run ID and opaque case ID) and `harness-coverage` (the line);
  `results.public.json` keys `run_accounting` (`arms` {arm: {`used`,
  `reused`, `confirmation`, `discarded`, `retired`, `resets`, `runs`}},
  `discarded_runs` [{`run_id`, `arm`, `case`, `run_number`, `disposition`,
  `failed_checks`, `replaced_by`, `retired_by_reset`}], `reused_runs`
  [{`run_id`, `case`, `run_number`, `experiment`, `source_run_number`}],
  `reuse_misses` [{`run_id`, `case`, `experiment`, `run_number`, `differs`
  (component names)}]) and `harness_coverage` (the line).
- **Human sections** (story 31). A new `RESULT.md` starts with Interpretation,
  Next step, Merge line and Kept-addition tag, each `_To be written._`
  (`report.result_skeleton`); regenerating rewrites only the generated
  sections and keeps everything outside them byte for byte (CRLF line
  endings too). A section's markers must appear once each, in order, and
  not inside a fenced code block (a person quoting them): otherwise `final`
  refuses (exit 1, nothing written) rather than overwrite prose.

### Cost and activity (#50)

`rig/costactivity.py` (not a `RUNNER_FILES` module; details in its
docstring). `final.compute` calls `costactivity.compute`; the stage adds
RESULT.md's `cost-activity` section, `results.public.json`'s
`cost_activity` and `results.json`'s `final.cost_activity`. It reads the
records' `telemetry` and `activity` (re-parsed with `telemetry.parse` if a
record lacks them), the transcripts and the keys, and knows nothing about
which addition a branch carries.

- **Cost** (story 27), over the main runs (run numbers 1..`runs_per_case`)
  of each arm: per run `cost_usd` (the last result's `total_cost_usd`),
  `turns` and the four token counts summed over `models`; per arm their
  total, mean and median, `runs_without_cost`, and the served efforts.
- **Firings** per arm (main runs): activity entries counted by `mechanism`,
  `event`, `action` and `source` (`stream` and `addition_log` kept apart:
  a hook's firing and the line it logged are one firing).
- **The treatment's mechanism** (story 73): the `(mechanism, event)` of
  every hook entry and every addition-log line in the treatment's scored
  runs. Skill and subagent calls are left out: the agent can make them in
  either arm. **If any scored baseline run (confirmation and reused runs
  included) has an entry with one of those signatures, `final` refuses and
  writes nothing**: the arms were not what was pre-registered. A treatment
  with no hook or addition-log entry has nothing to check, and the section
  says so.
- **Named hooks** (#149). An addition-log line whose raw line carries
  `hook` (003's grounding hook: `"hook": "grounding"`) has the signature
  `(mechanism, event, hook)`; the name is read back from the run's
  `addition-log.jsonl` (telemetry drops it), matched to the activity's
  addition-log entries by position, or unknown if the file doesn't match.
  When the treatment's logs show any named line, its unnamed lines
  (read-before-stop, kept on main since 001, writes no `hook`) are another
  hook both harnesses carry, whatever their event kind (#164: 004's named
  hooks are PreToolUse, SubagentStop and SessionStart, the kept hook is
  Stop): the unnamed signature of each such kind (stream firings included) is
  left out of the mechanism (published as `shared_unnamed`); the named ones
  stay in. So main's kept hook firing in the baseline passes, while a
  baseline line naming the treatment's hook, or a baseline addition-log line
  of a kind the treatment names whose name can't be read, refuses. A
  treatment logging no named line (001) keeps the `(mechanism, event)` check
  unchanged. Limits: a hook main keeps that logs nothing isn't recognised as
  shared (refuses); an unnamed hook the treatment adds beside its named ones
  isn't checked.
- **Named hooks the baseline's harness carries** (#187). 006's baseline is
  `main` with 004's five named hooks, which fire in both arms by design.
  Which named hooks are the baseline's own is read from the harness files at
  the two commits the experiment records (`baseline_commit` and the
  treatment's commit; `costactivity.shared_hooks`, `git ls-tree` and
  `git cat-file` on `.claude`), never from an arm's logs and not from a
  list kept by hand:
  - A **shared script** is a Python file under `.claude` that a hook
    `command` in the baseline's `settings.json` (or `settings.local.json`)
    names by its path, that has the string literal `"hook"` (it names its
    log lines; read-before-stop doesn't, and stays under #164's rule), and
    that the treatment's commit holds as the same blob under the same hook
    entries (event, matcher, the whole hook object).
  - A **shared name** is a string literal of a shared script that is a
    plain identifier (letters, digits, `_`) and that no harness file the
    treatment adds or changes also carries: as a word anywhere in the
    file's text, whatever the file's type (a preformatted log line, a
    `bytes` literal and a shell script all count), or as a string literal
    of a changed `.py` file. A hook can only log a name its script holds as
    a string, unless it builds the name at run time, and then the name
    isn't found and isn't shared. The names are not read from the
    `log(...)` calls: both scripts also log a name from a variable
    (`log(name, ...)` in `main`). So the set is wider than the hooks' names:
    every other identifier literal of the shared script that the
    treatment's files don't carry is shared too (26 names for 006, five of
    them hooks), which matters only if a line named itself so.
  - In both arms, a line naming a shared name is set aside (`shared_named`),
    and so are the stream firings of the events a shared script is wired to
    (`shared_stream`): the stream names no hook. For `PreToolUse` they are
    set aside whatever their number, since 004's PreToolUse hooks fire on
    every tool call and log only some. For every other event the count rule
    holds per baseline run, as it does for the kept hook: the run's stream
    firings of the event must not exceed its lines naming a shared hook for
    that event (004's SessionStart and SubagentStop hooks log every
    firing); more is a hook that fired without logging, and refuses.
  - Still refused: a named hook only the treatment's harness carries; a
    hook whose script or wiring differs between the commits (the refusal
    names the script and says how); a baseline log line of a shared-stream
    kind with no name or an unreadable one; and everything #149/#164 refuse
    (the kept hook's stream firings beyond its log lines included). A
    shared-stream kind the treatment also logs unnamed or unreadable lines
    of is not set aside.
  - **Fail closed.** If either harness can't be read (no git, a commit the
    clone lacks, a `settings.json` or hook script that doesn't parse),
    nothing is shared and the check is #164's; a refusal then says the
    harness couldn't be read and why. The harness is read only when some
    scored run logged a named line, so 001 runs no git here, and 004 (whose
    baseline carries only the unnamed kept hook) gets an empty shared set:
    same refusals, same output.
  - Limits:
    - Which events are exempt from the count rule is the constant
      `costactivity.UNCOUNTED_EVENTS` (`PreToolUse`), not read from the
      harness: whether a script logs every firing can't be told from its
      source. A shared hook on another event that doesn't log every firing
      refuses; a treatment hook that fires in the baseline on PreToolUse
      without logging isn't seen (its named line is).
    - A changed file that builds a shared name at run time isn't seen.
    - A shared hook that isn't a Python script named by its full path in
      the settings isn't recognised (refuses).
    - Wirings the check can't see, each of which lets treatment-only code
      log under a shared name: a second settings entry that reaches a
      shared script by a relative path or through a wrapper script; hooks
      in an agent's frontmatter; a hook script outside `.claude` (only
      `.claude` is read); a new script that imports a shared one and logs
      through it. 006 has none of these (its `incentives.py` does run
      `inversion.py gate`, against a temporary copy of the log).
- **What the firings named, and what was read afterwards.** `items` are
  matched to the run's reports by file name (last path component); others
  are only counted. Each report named is taken at its first naming in a
  run, at the entry's `turn_index`; an addition-log line without one takes
  the paired stream entry's (same `mechanism` and `event`, same place in
  order, only if the counts match), else its timing is unknown. A tool
  result is *after* turn `t` if its call was in a main-agent message
  numbered above `t` (a subagent's calls: their `Task` call's message).
  Read afterwards = the sensor is in such a result; in full = those results
  cover all its content lines (the full-read attribution); how = the tool
  of the first result showing the sensor (`subagent` for a subagent's).
- **Public text.** Reports only by position, cases by opaque ID; no
  activity `message`, item text or report name. Event, tool and effort
  names are published only if they look like identifiers (else `other`);
  an event name only if Claude Code itself reported it (a stream entry's
  event), since an addition-log line's event is whatever the hook wrote.
  A hook name only if it looks like an identifier (else `other`); `hook`
  and `shared_unnamed` appear only for named hooks, `shared_named` and
  `shared_stream` only when the baseline's harness carries named hooks.
  With no mechanism to check, `baseline_firings` is `null`.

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
`MUNGER_PRIVATE`: `keys/<case_id>.yaml` (+ `.md`, + `.risk.json`), `runs/index.jsonl`,
`runs/<run_id>/`, `experiments/NNN-<slug>/` (`<arm>-runs.json`,
`slot-resets.jsonl`, `stable-read.json`, `stable-read-added.json`,
`confirm-runs.json`, `results.json`, `PRIVATE.md`),
`ledger.json`.

Public repo: `experiments/NNN-<slug>/{PREREG.md, FREEZE.md, RESULT.md,
results.public.json}`.
