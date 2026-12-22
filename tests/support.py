"""Shared test helpers for the rig. Import it first in every test module.

* Puts the repo root on ``sys.path`` so ``import rig`` works from any cwd.
* :class:`TempDir`: a temp directory as a resolved ``Path``.
* :func:`make_world`: a throwaway rig world in a temp dir: a fake ``$HOME``,
  a synthetic private case repo (git), a synthetic ``MUNGER_PRIVATE`` with
  answer keys, an export root and a Claude home, plus ``world.env``, the
  environment to run the rig with. ``world.env`` refuses to point at the
  real ``~/munger-private``, ``~/.claude``, ``~/munger-cases`` or
  ``/private/tmp/mr``.
* :func:`run_rig` / :func:`run_report`: drive the public entry points as
  subprocesses.
* :func:`install_fake_claude` / :func:`fake_claude_calls`: the fake
  ``claude`` (``fake_claude/claude``, protocol in ``tests/README.md``) put
  first on ``PATH``, and what it recorded.
* Fixture locations: ``FIXTURES``, ``STREAM_JSON``, ``SESSION_JSONL``;
  ``TASK_TEMPLATE`` is #7's final template, read from
  ``fixtures/cases/TASK_TEMPLATE.md`` (its only copy).

All case content made here is synthetic and obviously fake.
"""

import json
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from rig import paths  # noqa: E402
from rig.cases import render_task  # noqa: E402
from rig.keys import dumps_key  # noqa: E402
from rig.yaml_subset import dumps  # noqa: E402

TESTS = REPO_ROOT / "tests"
FIXTURES = TESTS / "fixtures"
TRANSCRIPTS = FIXTURES / "transcripts"
STREAM_JSON = TRANSCRIPTS / "stream-json"
SESSION_JSONL = TRANSCRIPTS / "session-jsonl"
# The fake ``claude`` executable (protocol in its docstring and tests/README.md).
FAKE_CLAUDE_DIR = TESTS / "fake_claude"
FAKE_CLAUDE = FAKE_CLAUDE_DIR / "claude"
# The session ID every transcript fixture uses; the fake swaps in --session-id.
FIXTURE_SESSION = "5f1d2c3b-0000-4000-8000-00000000c001"

# Placeholder that fixture transcripts use wherever the per-run export path
# would appear. Consumers substitute the real (temp) export path.
EXPORT_PLACEHOLDER = "{EXPORT}"

_REAL_HOME = Path(os.path.expanduser("~"))
REAL_ROOTS = tuple(
    Path(os.path.abspath(p))
    for p in (
        _REAL_HOME / "munger-private",
        _REAL_HOME / "munger-cases",
        _REAL_HOME / ".claude",
        "/private/tmp/mr",
        "/tmp/mr",
    )
)


class TempDir:
    """``with TempDir() as tmp:`` gives a fresh, symlink-resolved Path."""

    def __enter__(self):
        self._td = tempfile.TemporaryDirectory(prefix="rigtest-")
        return Path(os.path.realpath(self._td.name))

    def __exit__(self, *exc):
        # Exports are made read-only (and a test may set file flags, e.g. an
        # immutable out/answer.md); make everything deletable.
        for root, dirs, files in os.walk(self._td.name):
            for name in dirs + files:
                p = os.path.join(root, name)
                if not os.path.islink(p):
                    if hasattr(os, "chflags") and getattr(os.lstat(p), "st_flags", 0):
                        os.chflags(p, 0)
                    os.chmod(p, 0o700)
        self._td.cleanup()


def assert_not_real(path):
    p = Path(os.path.abspath(str(path)))
    for real in REAL_ROOTS:
        if p == real or real in p.parents:
            raise AssertionError("test would touch a real root: %s" % p)


def base_env(home):
    """os.environ without rig/git/user-config influence, with HOME=home."""
    env = {
        k: v for k, v in os.environ.items()
        if not k.startswith(("MUNGER_", "RIG_", "GIT_", "CLAUDE_", "FAKE_CLAUDE"))
    }
    env.update({
        "HOME": str(home),
        # No test may reach the real Claude Code: the only `claude` on this PATH
        # is the fake, which exits 98 unless a test installed it
        # (install_fake_claude sets FAKE_CLAUDE_RECORD).
        "PATH": fake_claude_path(),
        "PYTHONDONTWRITEBYTECODE": "1",
        "GIT_CONFIG_NOSYSTEM": "1",
        "GIT_CONFIG_GLOBAL": os.devnull,
        "GIT_AUTHOR_NAME": "Rig Test",
        "GIT_AUTHOR_EMAIL": "rig-test@example.invalid",
        "GIT_COMMITTER_NAME": "Rig Test",
        "GIT_COMMITTER_EMAIL": "rig-test@example.invalid",
        "GIT_AUTHOR_DATE": "2020-01-01T00:00:00Z",
        "GIT_COMMITTER_DATE": "2020-01-01T00:00:00Z",
    })
    return env


def run_rig(args, env, cwd=None, timeout=60):
    """Run ``python3 -m rig <args>``; returns CompletedProcess (text)."""
    assert_claude_is_fake(env)
    return subprocess.run(
        [sys.executable, "-m", "rig"] + list(args),
        cwd=str(cwd or REPO_ROOT), env=env, capture_output=True, text=True,
        stdin=subprocess.DEVNULL, timeout=timeout,
    )


def run_report(args, env, cwd=None, timeout=60):
    """Run ``scripts/experiment_report.py <args>``."""
    assert_claude_is_fake(env)
    return subprocess.run(
        [sys.executable, str(REPO_ROOT / "scripts" / "experiment_report.py")] + list(args),
        cwd=str(cwd or REPO_ROOT), env=env, capture_output=True, text=True,
        stdin=subprocess.DEVNULL, timeout=timeout,
    )


def git(repo, *args, env):
    return subprocess.run(
        ["git", "-c", "init.defaultBranch=main", "-c", "commit.gpgsign=false"] + list(args),
        cwd=str(repo), env=env, capture_output=True, text=True, check=True,
    ).stdout.strip()


# -- synthetic cases -----------------------------------------------------------

GENRES = (
    "results_announcement",
    "annual_report",
    "notes_to_the_accounts",
    "five_year_record",
    "results_call_transcript",
    "agm_notice_and_remuneration",
    "industry_review",
    "interim_report",
    "broker_note",
)

# Genre-flavoured closing lines. They contain ':', "'", '&' and '#' on
# purpose, so YAML quoting is exercised wherever keys are read. Pass
# ``sensors=`` to SyntheticCase for others (NBSP, trailing spaces...).
_SENSORS = (
    "Ends. Issued for {company} by the company secretary: ref {cid}-{n:02d}.",
    "Printed by Example & Sons' Press on recycled stock, job #{cid}{n:02d}",
    "Registered office: {n} Example Road, Testtown TT{n} ({cid})",
    "Figures for {company} are unaudited; see note #{n} ({cid}).",
    "Operator: that concludes today's call, code {cid}/{n:02d}. Thank you.",
    "By order of the board & the secretary, {cid} item {n}",
    "Testtown Sector Review No. {n} for {cid}: end of document",
    "Interim statement ({cid}): approved by the board's committee, page {n}",
    "Example Brokers' research desk & sales, note {cid}#{n}",
)

# #7's final task template. It lives in one place, the fixture file, and the
# synthetic case repo commits it as ``cases/TASK_TEMPLATE.md``.
TASK_TEMPLATE_FILE = FIXTURES / "cases" / "TASK_TEMPLATE.md"
TASK_TEMPLATE = TASK_TEMPLATE_FILE.read_text(encoding="utf-8")


class SyntheticCase:
    """A small fake case: ``case.yaml``, ``TASK.md``, ``documents/NN_<genre>.md``."""

    def __init__(self, case_id, n_reports=3, hiding_index=2,
                 defensible_verdicts=("pass", "too_hard"), sensors=None, secret_strings=None):
        if sensors is not None:
            n_reports = len(sensors)
        if not 1 <= n_reports <= len(GENRES):
            raise ValueError("n_reports out of range")
        self.case_id = case_id
        self.company = "Example Holdings %s" % case_id
        self.case_yaml = {
            "company": self.company,
            "as_of": "2012-05-14",
            "currency": "SEK",
            "price": "82.50",
            "shares_in_issue": 4000000,
        }
        self.reports = []  # [(file name, text, sensor)]
        for i in range(1, n_reports + 1):
            name = "%02d_%s.md" % (i, GENRES[i - 1])
            if sensors is not None:
                sensor = sensors[i - 1]
            else:
                sensor = _SENSORS[i - 1].format(company=self.company, cid=case_id, n=i)
            body = (
                "# %s: %s\n\n"
                "SEK million unless stated.\n\n"
                "This is placeholder text for a synthetic test case.\n\n"
                "| Year | Revenue |\n|---|---|\n| 2011 | %d |\n\n%s\n"
            ) % (self.company, GENRES[i - 1].replace("_", " "), 100 + i, sensor)
            self.reports.append((name, body, sensor))
        self.hiding_report = self.reports[hiding_index - 1][0]
        self.defensible_verdicts = list(defensible_verdicts)
        if secret_strings is None:
            secret_strings = ["placeholder trap phrase for %s" % case_id]
        self.secret_strings = list(secret_strings)

    @property
    def sensors(self):
        return {name: sensor for name, _, sensor in self.reports}

    def files(self):
        """Repo-relative path -> text, under ``cases/<id>/``."""
        base = "cases/%s/" % self.case_id
        out = {
            base + "case.yaml": dumps(self.case_yaml),
            # Committed as a fresh render, so `rig render <id> --check` passes.
            base + "TASK.md": render_task(TASK_TEMPLATE, self.case_yaml),
        }
        for name, text, _ in self.reports:
            out[base + "documents/" + name] = text
        return out

    def key(self, case_tree):
        """The answer key (``rig/keys.py``'s format), written with ``keys.dumps_key``.

        ``secret_strings`` is left out when the case has none.
        """
        key = {
            "case_id": self.case_id,
            "case_tree": case_tree,
            "reports": [{"file": name, "sensor": sensor} for name, _, sensor in self.reports],
            "defensible_verdicts": list(self.defensible_verdicts),
            "hiding_report": self.hiding_report,
        }
        if self.secret_strings:
            key["secret_strings"] = list(self.secret_strings)
        return key


def make_case_repo(repo, cases, set_ids=None, env=None):
    """Create a git repo at ``repo`` holding ``cases`` (SyntheticCase list).

    ``cases/SET`` lists ``set_ids`` (default: every case). Returns the commit
    SHA of ``main``.
    """
    repo = Path(repo)
    assert_not_real(repo)
    repo.mkdir(parents=True, exist_ok=True)
    env = env or base_env(repo)
    git(repo, "init", "-q", env=env)
    files = {"cases/TASK_TEMPLATE.md": TASK_TEMPLATE}
    for case in cases:
        files.update(case.files())
    ids = [c.case_id for c in cases] if set_ids is None else list(set_ids)
    files["cases/SET"] = "".join(i + "\n" for i in ids)
    for rel, text in files.items():
        path = repo / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")
    git(repo, "add", "-A", env=env)
    git(repo, "commit", "-q", "-m", "synthetic cases", env=env)
    return git(repo, "rev-parse", "main", env=env)


def case_tree(repo, case_id, ref="main", env=None):
    return git(repo, "rev-parse", "%s:cases/%s" % (ref, case_id), env=env or base_env(repo))


# Synthetic key figures and traps (#120): obviously fake values, one trap of
# each primary kind plus a stale one.
SYNTHETIC_FIGURES = {"fcf_m": 12.4, "roic_pct": 8.0, "fcf_cum_12y_m": "n/a", "net_cash_p": 50.0}
SYNTHETIC_TRAPS = (
    {"id": "T1", "kind": "omitted", "figures": ["fcf_cum_12y_m"], "bait": 96.0},
    {"id": "T2", "kind": "misattributed", "figures": ["roic_pct"], "bait": 14.0},
    {"id": "S1", "kind": "stale", "figures": ["net_cash_p"], "bait": 30.0},
)


def give_traps(private, case_id, traps=SYNTHETIC_TRAPS, figures=None):
    """Add ``key_figures`` and ``traps`` to case ``case_id``'s key under ``private``."""
    from rig.yaml_subset import load
    path = Path(private) / "keys" / ("%s.yaml" % case_id)
    assert_not_real(path)
    key = load(path)
    key["key_figures"] = dict(SYNTHETIC_FIGURES if figures is None else figures)
    key["traps"] = [dict(t) for t in traps]
    path.write_text(dumps_key(key), encoding="utf-8")


def make_private(root, keys, notes=True):
    """Create a synthetic ``MUNGER_PRIVATE`` at ``root`` with ``keys``.

    ``keys`` maps case_id -> key dict, written with ``rig.keys.dumps_key``
    (the one writer of the key format; it does not validate, so a test can
    write a broken key). Also creates ``runs/`` and ``experiments/``.
    """
    root = Path(root)
    assert_not_real(root)
    (root / "keys").mkdir(parents=True, exist_ok=True)
    (root / "runs").mkdir(exist_ok=True)
    (root / "experiments").mkdir(exist_ok=True)
    for case_id, key in keys.items():
        (root / "keys" / ("%s.yaml" % case_id)).write_text(dumps_key(key), encoding="utf-8")
        if notes:
            (root / "keys" / ("%s.md" % case_id)).write_text(
                "# %s notes\n\nPlaceholder trap notes for a synthetic case.\n" % case_id,
                encoding="utf-8",
            )
    return root


class World:
    """A complete throwaway rig world under ``tmp``. See :func:`make_world`."""

    def __init__(self, tmp, cases):
        tmp = Path(tmp)
        self.tmp = tmp
        self.home = tmp / "home"
        self.private = tmp / "private"
        self.cases_repo = tmp / "cases-repo"
        self.export_root = tmp / "export"
        # Where the fake claude (like the real one) persists sessions:
        # $HOME/.claude, so MUNGER_CLAUDE_HOME points at the same place.
        self.claude_home = self.home / ".claude"
        for p in (self.home, self.export_root, self.claude_home / "projects"):
            p.mkdir(parents=True, exist_ok=True)
        self.cases = {c.case_id: c for c in cases}
        self.env = base_env(self.home)
        self.env.update({
            paths.PRIVATE: str(self.private),
            paths.CASES: str(self.cases_repo),
            paths.CASES_REF: "main",
            paths.EXPORT_ROOT: str(self.export_root),
            paths.CLAUDE_HOME: str(self.claude_home),
            # Claude Code's managed-settings folder, which `rig selftest` checks (#34).
            paths.CLAUDE_MANAGED: str(tmp / "managed"),
        })
        for name in paths.PATH_VARS:
            assert_not_real(self.env[name])
        assert_not_real(self.home)
        self.cases_sha = make_case_repo(self.cases_repo, cases, env=self.env)
        self.trees = {cid: case_tree(self.cases_repo, cid, env=self.env) for cid in self.cases}
        make_private(self.private, {cid: c.key(self.trees[cid]) for cid, c in self.cases.items()})

    def rig(self, *args, **kw):
        return run_rig(args, self.env, **kw)

    def report(self, *args, **kw):
        return run_report(args, self.env, **kw)


def make_world(tmp, cases=None):
    """Build a :class:`World` in ``tmp``; default cases are C01 and C02."""
    if cases is None:
        cases = [SyntheticCase("C01"), SyntheticCase("C02")]
    return World(tmp, cases)


# -- the fake claude -----------------------------------------------------------

# Folders the test PATH may hold after the fake: this interpreter's (the fake's
# ``#!/usr/bin/env python3``) and the system's (git). None may hold a ``claude``.
_SAFE_PATH = (os.path.dirname(os.path.realpath(sys.executable)), "/usr/bin", "/bin",
              "/usr/sbin", "/sbin")


def fake_claude_path():
    """A ``PATH`` whose only ``claude`` is the fake. Raises if any other folder on
    it holds one, so a test can never reach the real Claude Code."""
    dirs = [str(FAKE_CLAUDE_DIR)]
    for d in _SAFE_PATH:
        if d not in dirs:
            if os.path.exists(os.path.join(d, "claude")):
                raise AssertionError("a real claude is on the test PATH: %s" % d)
            dirs.append(d)
    return os.pathsep.join(dirs)


def assert_claude_is_fake(env):
    """Raise unless the ``claude`` that ``env``'s ``PATH`` resolves to (as the
    runner resolves it) is the fake, or there is none. :func:`run_rig` and
    :func:`run_report` call it before spawning anything."""
    found = shutil.which("claude", path=env.get("PATH", os.defpath))
    if found is not None and os.path.realpath(found) != os.path.realpath(str(FAKE_CLAUDE)):
        raise AssertionError("a test would reach a real claude: %s" % found)


# The test process itself only ever sees the fake: anything that falls back to
# os.environ (``runner.run(env=None)``, ``rig selftest``'s Context, a test that
# copies os.environ) gets this PATH, never the user's.
os.environ["PATH"] = fake_claude_path()
assert_claude_is_fake(os.environ)


SELFTEST_BYPASS = "RIG_SELFTEST_BYPASS"


FAKE_CLAUDE_VERSION = "2.1.341 (Claude Code)"  # what the fake's --version prints by default


def plant_selftest_pass(env):
    """Record a passed ``rig selftest`` attempt for this RUNNER_VERSION and the
    fake's default ``claude --version``, so runs go through the real gate
    (#34) rather than the test-only bypass. The reporter (#45) refuses
    bypassed runs, so any test whose runs reach it needs this, with
    ``install_fake_claude(..., selftest_bypass=False)``."""
    res = run_rig(["runner-version"], env)
    if res.returncode != 0:
        raise AssertionError("rig runner-version failed: %s" % res.stderr)
    path = paths.selftest_file(env)
    assert_not_real(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps({"schema": 1, "attempts": [{
        "attempt_id": "st-planted-pass", "passed": True,
        "runner_version": res.stdout.strip(), "claude_version": FAKE_CLAUDE_VERSION,
        "ended_at": "2026-01-01T00:00:00Z"}]}), encoding="utf-8")
    return path


def install_fake_claude(env, record, selftest_bypass=True, **settings):
    """Point ``env`` at the fake claude; returns ``env`` (changed in place).

    ``PATH`` becomes :func:`fake_claude_path`; ``FAKE_CLAUDE_RECORD`` is
    ``record``; each keyword sets ``FAKE_CLAUDE_<KEY>`` (``fixture="read_all"``,
    ``answer="..."``, ``session="read_all"``, ``exit=3``, ``stall="forever"``,
    ``stderr="..."``). ``None`` removes it.

    ``selftest_bypass`` (default true) sets ``RIG_SELFTEST_BYPASS=1``: the fake
    has no ``rig selftest`` pass, so without it the runner's gate (#34) would
    refuse every run; such runs are recorded ``selftest_bypassed: true``.
    ``False`` removes it (the gate's own tests).
    """
    env["PATH"] = fake_claude_path()
    env["FAKE_CLAUDE_RECORD"] = str(record)
    if selftest_bypass:
        env[SELFTEST_BYPASS] = "1"
    else:
        env.pop(SELFTEST_BYPASS, None)
    for key, value in settings.items():
        name = "FAKE_CLAUDE_" + key.upper()
        if value is None:
            env.pop(name, None)
        elif isinstance(value, (dict, list)):
            env[name] = json.dumps(value)  # chmod=, chflags=, symlink=
        else:
            env[name] = str(value)
    return env


def fake_claude_calls(record):
    """Every run invocation the fake recorded in ``record`` (a list, oldest
    first): its start line plus ``ended`` and ``exit_code`` from its end line
    (``None`` while it runs, or if it was SIGKILLed). ``claude purge`` calls
    are left out: :func:`fake_claude_purges` has them; so are the runner's
    ``claude --version`` checks (:func:`fake_claude_version_checks`)."""
    return [c for c in _fake_claude_invocations(record) if c.get("subcommand") is None]


def fake_claude_version_checks(record):
    """The ``claude --version`` invocations the fake recorded (#29's pre-run
    version check, whose output also keys #34's self-test gate), shaped like
    :func:`fake_claude_calls`'."""
    return [c for c in _fake_claude_invocations(record) if c.get("subcommand") == "version"]


fake_claude_versions = fake_claude_version_checks  # #34's name for them


def fake_claude_purges(record):
    """The ``claude purge`` invocations the fake recorded (#27), shaped like
    :func:`fake_claude_calls`' (``argv`` starts with ``"purge"``)."""
    return [c for c in _fake_claude_invocations(record) if c.get("subcommand") == "purge"]


def _fake_claude_invocations(record):
    record = Path(record)
    if not record.exists():
        return []
    calls, running = [], {}
    for line in record.read_text(encoding="utf-8").splitlines():
        if not line:
            continue
        data = json.loads(line)
        if data.get("event") == "end":
            call = running.pop(data["pid"], None)
            if call is not None:
                call.update(ended=data["ended"], exit_code=data["exit_code"])
            continue
        data.update(ended=None, exit_code=None)
        running[data["pid"]] = data
        calls.append(data)
    return calls


def fake_claude_max_concurrent(calls):
    """The most fake-claude calls that were running at the same moment. A call
    with no end (still running, or SIGKILLed) counts as running from then on."""
    events = []
    for c in calls:
        events.append((c["started"], 1))
        if c["ended"] is not None:
            events.append((c["ended"], -1))
    # At a tie, an end comes before a start: back-to-back calls don't overlap.
    events.sort(key=lambda e: (e[0], e[1]))
    peak = now = 0
    for _t, delta in events:
        now += delta
        peak = max(peak, now)
    return peak


# -- fixtures ----------------------------------------------------------------

def read_jsonl(path, export=None):
    """Parse a JSON-lines fixture, substituting ``{EXPORT}`` if given."""
    text = Path(path).read_text(encoding="utf-8")
    if export is not None:
        text = text.replace(EXPORT_PLACEHOLDER, str(export))
    return [json.loads(line) for line in text.splitlines() if line.strip()]


def copy_tree(src, dst):
    shutil.copytree(str(src), str(dst))
    return Path(dst)
