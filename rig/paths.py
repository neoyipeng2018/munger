"""The rig's roots and the paths derived from them. The only place they live.

Every root can be overridden by an environment variable, read at call time
(never cached at import), so tests can point the rig at temp directories:

==================== ===================== =====================================
Variable             Default               What it is
==================== ===================== =====================================
MUNGER_PRIVATE       ~/munger-private      keys, run records, private experiment
                                           twins, ledger
MUNGER_CASES         ~/munger-cases        working copy of the private case repo
                                           (holds ``cases/``)
MUNGER_CASES_REF     main                  pinned git ref cases are read from
MUNGER_EXPORT_ROOT   /private/tmp/mr       parent of per-run exports
MUNGER_CLAUDE_HOME   ~/.claude             where Claude Code persists sessions
                                           (``projects/<slug>/``)
==================== ===================== =====================================

Value handling: an unset, empty or all-whitespace variable means "use the
default". Surrounding whitespace is stripped. For the four path roots, a
leading ``~`` is expanded (with ``$HOME``) and a relative path is made
absolute against the current directory; symlinks are *not* resolved, so
``/private/tmp/mr`` stays as written. ``MUNGER_CASES_REF`` is passed to git
as is. Every function takes an optional ``env`` mapping (default: the process
environment); an explicit ``env`` without ``HOME`` raises ``ValueError`` when
``HOME`` is needed, rather than falling back to the real home directory.

``forbidden_harness_strings(env)`` gives the root-related strings #25's static
harness check refuses, so the exporter never spells them itself.

No other module may spell these defaults or call ``expanduser``; a test
enforces that.
"""

import os
import re
from pathlib import Path

PRIVATE = "MUNGER_PRIVATE"
CASES = "MUNGER_CASES"
CASES_REF = "MUNGER_CASES_REF"
EXPORT_ROOT = "MUNGER_EXPORT_ROOT"
CLAUDE_HOME = "MUNGER_CLAUDE_HOME"

DEFAULTS = {
    PRIVATE: "~/munger-private",
    CASES: "~/munger-cases",
    CASES_REF: "main",
    EXPORT_ROOT: "/private/tmp/mr",
    CLAUDE_HOME: "~/.claude",
}

PATH_VARS = (PRIVATE, CASES, EXPORT_ROOT, CLAUDE_HOME)

# Name of the experiments folder, both in the public repo and in the private
# root. Never exported into a run (#20 story 47).
EXPERIMENTS = "experiments"


def _raw(name, env):
    env = os.environ if env is None else env
    value = (env.get(name) or "").strip()
    return value or DEFAULTS[name]


def _home(env):
    """``$HOME`` from ``env``. An explicit ``env`` without it is an error (never
    the real home); only the process environment may fall back."""
    if env is None:
        return (os.environ.get("HOME") or "").strip() or os.path.expanduser("~")
    home = (env.get("HOME") or "").strip()
    if not home:
        raise ValueError("env has no HOME; set HOME explicitly (refusing to fall back to the real home)")
    return home


def _path(name, env):
    raw = _raw(name, env)
    if raw == "~" or raw.startswith("~/"):
        raw = _home(env) + raw[1:]
    return Path(os.path.abspath(raw))


# -- roots -------------------------------------------------------------------

def private_root(env=None):
    return _path(PRIVATE, env)


def cases_repo(env=None):
    return _path(CASES, env)


def cases_ref(env=None):
    return _raw(CASES_REF, env)


def export_root(env=None):
    return _path(EXPORT_ROOT, env)


def claude_home(env=None):
    return _path(CLAUDE_HOME, env)


def roots(env=None):
    """All five resolved values, keyed by variable name (paths as strings)."""
    return {
        PRIVATE: str(private_root(env)),
        CASES: str(cases_repo(env)),
        CASES_REF: cases_ref(env),
        EXPORT_ROOT: str(export_root(env)),
        CLAUDE_HOME: str(claude_home(env)),
    }


def forbidden_harness_strings(env=None):
    """Strings no exported harness file may contain (#25's static check).

    Hooks run outside the sandbox, so a harness that names the private root
    or the home directory could reach them. Kept here so the exporter never
    spells a root itself: the literals ``munger-private`` and
    ``munger-cases``; ``$HOME``, ``${HOME}`` and ``${HOME`` (``${HOME:-x}``),
    likewise ``$USER`` and ``$LOGNAME``; ``~/``; the absolute home path, the
    same without its leading ``/`` (``cd / && cat Users/x``) and its parent
    folder (``/Users/``); and the resolved private root. The exporter matches
    them ignoring case (macOS file systems do). Answer-key strings come from
    the key loader; the repo paths from the exporter. See also
    :func:`forbidden_harness_patterns`.
    """
    home = os.path.abspath(_home(env))
    candidates = ["munger-private", "munger-cases", "$HOME", "${HOME}", "${HOME",
                  "$USER", "${USER", "$LOGNAME", "${LOGNAME", "~/", home, home.lstrip("/")]
    parent = os.path.dirname(home)
    if parent != os.path.dirname(parent):  # not the file-system root
        candidates.append(parent.rstrip("/") + "/")
    candidates.append(str(private_root(env)))
    out = []
    for s in candidates:
        if s and s not in out:
            out.append(s)
    return out


# Ways to reach the home directory without spelling it (bytes regexes, case-sensitive).
_HARNESS_PATTERNS = (
    ("a shell ~ or ~user", br"(?<![\w~])~(?:[A-Za-z_][\w.-]*)?(?=[\s/\"'`);|&:}\]]|\Z)"),
    ("a home-directory lookup",
     br"expanduser|Path\.home\b|\bhomedir\b|getpwuid|getpwnam|[\"']HOME[\"']|\bprintenv\b"),
)


def forbidden_harness_patterns():
    """``[(description, compiled bytes regex)]`` no exported harness file may match.

    Shell tilde expansion (``~``, ``~user``, ``$(echo ~)``) and the usual
    home-directory lookups (``expanduser``, ``Path.home``, ``homedir``,
    ``getpwuid``, ``environ["HOME"]``, ``printenv``). Not exhaustive: a
    determined obfuscator cannot be stopped statically.
    """
    return [(desc, re.compile(rx)) for desc, rx in _HARNESS_PATTERNS]


# -- derived paths (layout from spec #20) -------------------------------------

def keys_dir(env=None):
    return private_root(env) / "keys"


def key_file(case_id, env=None):
    return keys_dir(env) / ("%s.yaml" % case_id)


def key_notes_file(case_id, env=None):
    return keys_dir(env) / ("%s.md" % case_id)


def runs_dir(env=None):
    return private_root(env) / "runs"


def export_manifests_dir(env=None):
    """Where the exporter (#25) writes ``<hex>.export-manifest.json``: under the
    private root, which the run's sandbox cannot read, never under the export root."""
    return private_root(env) / "exports"


def runs_index(env=None):
    return runs_dir(env) / "index.jsonl"


def run_dir(run_id, env=None):
    return runs_dir(env) / run_id


def run_record_file(run_dir):
    """``record.json`` in a run directory (any path, e.g. one given to ``rig score``)."""
    return Path(run_dir) / "record.json"


def run_transcript_file(run_dir):
    """``transcript.jsonl`` (the run's stream-json, the score source) in a run directory."""
    return Path(run_dir) / "transcript.jsonl"


def run_answer_file(run_dir):
    """``answer.md`` (the agent's ``out/answer.md``, collected) in a run directory."""
    return Path(run_dir) / "answer.md"


def run_working_file(run_dir):
    """``working.md`` (the agent's ``out/working.md``, the working ledger, collected) in a run directory."""
    return Path(run_dir) / "working.md"


def run_postmortem_file(run_dir):
    """``postmortem.md`` (the inverter's ``out/postmortem.md``, collected) in a run directory."""
    return Path(run_dir) / "postmortem.md"


def run_responses_file(run_dir):
    """``responses.md`` (the agent's ``out/responses.md``, collected) in a run directory."""
    return Path(run_dir) / "responses.md"


def run_paymap_file(run_dir):
    """``paymap.md`` (the incentives subagent's ``out/paymap.md``, collected) in a run directory."""
    return Path(run_dir) / "paymap.md"


def run_paychecks_file(run_dir):
    """``paychecks.md`` (the agent's ``out/paychecks.md``, collected) in a run directory."""
    return Path(run_dir) / "paychecks.md"


def run_valuation_file(run_dir):
    """``valuation.md`` (the valuation calculator's ``out/valuation.md``, collected) in a run directory."""
    return Path(run_dir) / "valuation.md"


def run_moatmap_file(run_dir):
    """``moatmap.md`` (the moat subagent's ``out/moatmap.md``, collected) in a run directory."""
    return Path(run_dir) / "moatmap.md"


def run_moatchecks_file(run_dir):
    """``moatchecks.md`` (the agent's ``out/moatchecks.md``, collected) in a run directory."""
    return Path(run_dir) / "moatchecks.md"


def risk_file(case_id, env=None):
    """``<case_id>.risk.json``, a case's planted-risk key (#160), beside its answer key."""
    return keys_dir(env) / ("%s.risk.json" % case_id)


def run_stderr_file(run_dir):
    """``stderr.log`` (claude's stderr) in a run directory."""
    return Path(run_dir) / "stderr.log"


def run_addition_log_file(run_dir):
    """``addition-log.jsonl`` in a run directory: where collection (#27) copies
    the run's addition log (:func:`export_addition_log_file`) to."""
    return Path(run_dir) / "addition-log.jsonl"


def run_research_corpus_dir(run_dir):
    """``research-corpus/`` in a run directory (#159): the case's extra corpus as of
    the run's case commit, which the research server reads. Under the private root
    (so under ``/Users``, hidden from the run's Read and Bash), never in the export."""
    return Path(run_dir) / "research-corpus"


def run_session_dir(run_dir):
    """``session/`` in a run directory: the persisted session collection (#27)
    copied, ``<session>.jsonl`` and ``subagents/``."""
    return Path(run_dir) / "session"


def export_addition_log_file(export):
    """``<export root>/<hex>.addition-log.jsonl``: ``$RIG_ADDITION_LOG``, which an
    addition (a hook) may append to while the run is live. Beside the export,
    not in it, and not under the private root: the variable is visible to the
    agent's Bash and to hooks, so it must not name the private root. The
    sandbox denies reads of the export root and writes outside the export, and
    the file tools are blocked outside the export (rig/runline.py)."""
    return Path(str(export) + ".addition-log.jsonl")


def claude_project_slug(cwd):
    """The folder name Claude Code gives a session's project: the cwd with every
    character other than ``A-Z``, ``a-z``, ``0-9`` replaced by ``-``."""
    return re.sub(r"[^A-Za-z0-9]", "-", str(cwd))


def claude_project_dir(cwd, env=None):
    """``<MUNGER_CLAUDE_HOME>/projects/<slug>/``: where Claude Code persists the
    sessions of a run whose cwd is ``cwd`` (``<session>.jsonl``, ``<session>/subagents/``)."""
    return claude_projects_dir(env) / claude_project_slug(os.path.abspath(str(cwd)))


def private_experiments_dir(env=None):
    return private_root(env) / EXPERIMENTS


def private_experiment_dir(name, env=None):
    """The private twin of experiment ``NNN-<slug>``."""
    return private_experiments_dir(env) / name


def arm_run_list_file(name, arm, env=None):
    """``<arm>-runs.json`` in experiment ``name``'s private twin: the arm's run
    list, written by ``rig run-arm`` (#41, rig/arm.py)."""
    return private_experiment_dir(name, env) / ("%s-runs.json" % arm)


def slot_resets_file(name, env=None):
    """``slot-resets.jsonl`` in experiment ``name``'s private twin: the slots a
    person reset after they were given up (``rig run-arm --reset-slot``, #45)."""
    return private_experiment_dir(name, env) / "slot-resets.jsonl"


def private_results_file(name, env=None):
    """``results.json`` in experiment ``name``'s private twin: the reporter's
    private results, one key per stage (#45-#47)."""
    return private_experiment_dir(name, env) / "results.json"


def private_report_file(name, env=None):
    """``PRIVATE.md`` in experiment ``name``'s private twin: the reporter's
    private write-up, one generated section per stage (#45-#47)."""
    return private_experiment_dir(name, env) / "PRIVATE.md"


def stable_read_file(name, env=None):
    """``stable-read.json`` in experiment ``name``'s private twin: the frozen
    stable-read report list; FREEZE.md publishes only its sha256 (#45)."""
    return private_experiment_dir(name, env) / "stable-read.json"


def runs_lock_file(env=None):
    """``runs.lock``: the rig's run lock (rig/runlock.py), the ``flock`` that
    keeps ``rig run-arm`` (#41) and ``rig shakedown`` (#36) from running at
    once, so ``rule.MAX_PARALLEL_RUNS`` is the rig's limit. It holds the
    holder's ``<command> pid <pid>``."""
    return private_root(env) / "runs.lock"


def public_experiments_dir(repo_root):
    """``experiments/`` in the public repo working copy at ``repo_root``."""
    return Path(os.path.abspath(str(repo_root))) / EXPERIMENTS


def ledger_file(env=None):
    """``ledger.json``: the PREREG/FREEZE locks (#40, rig/lock.py)."""
    return private_root(env) / "ledger.json"


def ledger_lock_file(env=None):
    """``ledger.lock``: the ``flock`` that serialises ledger updates (#40)."""
    return private_root(env) / "ledger.lock"


def cases_dir(env=None):
    """``cases/`` inside the case repo working copy (read via git at the ref)."""
    return cases_repo(env) / "cases"


def case_dir(case_id, env=None):
    """``cases/<case_id>/``: ``case.yaml``, ``TASK.md``, ``documents/``."""
    return cases_dir(env) / case_id


def documents_dir(case_id, env=None):
    """``cases/<case_id>/documents/``: the case's reports."""
    return case_dir(case_id, env) / "documents"


def case_yaml_file(case_id, env=None):
    return case_dir(case_id, env) / "case.yaml"


def task_file(case_id, env=None):
    return case_dir(case_id, env) / "TASK.md"


def task_template_file(env=None):
    return cases_dir(env) / "TASK_TEMPLATE.md"


def case_set_file(env=None):
    """``cases/SET``: the ordered case IDs of the case set."""
    return cases_dir(env) / "SET"


def dossier_words_file(env=None):
    """``cases/DOSSIER_WORDS``: the dossier-size range ``rig check`` applies (#106)."""
    return cases_dir(env) / "DOSSIER_WORDS"


def cases_repo_path(path, env=None):
    """``path`` (inside the case repo) as the POSIX path git uses for it at a ref."""
    return Path(path).relative_to(cases_repo(env)).as_posix()


def claude_projects_dir(env=None):
    return claude_home(env) / "projects"


# -- the probe self-test (#34) ---------------------------------------------------

# Overrides the folder of Claude Code's managed settings (tests point it at a
# temp dir). Not a rig root: ``roots()`` leaves it out.
CLAUDE_MANAGED = "MUNGER_CLAUDE_MANAGED_DIR"
CLAUDE_MANAGED_DEFAULT = "/Library/Application Support/ClaudeCode"


def home_dir(env=None):
    """``$HOME`` as an absolute path (an explicit ``env`` must hold it)."""
    return Path(os.path.abspath(_home(env)))


def selftest_file(env=None):
    """``selftest.json``: every ``rig selftest`` attempt, keyed by RUNNER_VERSION
    and ``claude --version``; the runner's gate reads the latest one for its pair."""
    return private_root(env) / "selftest.json"


def selftest_evidence_dir(attempt_id, env=None):
    """Where an attempt's probe runs (record, transcript, stderr) are kept."""
    return private_root(env) / "selftest" / attempt_id


def selftest_decoy_dir(name, env=None):
    """The self-test's decoy folder ``$HOME/<name>``: under the home folder, like
    the real private root and the public repo, so the run line's ``/Users``
    denials are what keep the agent out of it."""
    return home_dir(env) / name


def claude_global_config(env=None):
    """Claude Code's global config ``$HOME/.claude.json`` (its ``projects``
    entries are what ``claude purge`` removes)."""
    return home_dir(env) / ".claude.json"


def claude_history_file(env=None):
    """``<MUNGER_CLAUDE_HOME>/history.jsonl``: prompt history, one line per prompt
    with its ``project``; ``claude purge`` removes a project's lines."""
    return claude_home(env) / "history.jsonl"


def claude_managed_dir(env=None):
    """Claude Code's managed settings folder (managed settings outrank
    ``--settings``); ``MUNGER_CLAUDE_MANAGED_DIR`` overrides it."""
    env = os.environ if env is None else env
    value = (env.get(CLAUDE_MANAGED) or "").strip()
    return Path(os.path.abspath(value or CLAUDE_MANAGED_DEFAULT))
