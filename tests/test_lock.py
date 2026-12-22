"""Pre-registration ledger and PREREG/FREEZE locks (#40).

``rig lock prereg|freeze <exp>`` checks the file is committed and pushed
(after a fetch, its commit is an ancestor of ``origin/<branch>`` and the
committed bytes equal the working copy) and records ``{file, commit,
sha256, ts}`` in ``$MUNGER_PRIVATE/ledger.json``. ``runner.run(...,
experiment=, arm=)`` refuses baseline runs without a matching PREREG lock
and treatment runs without matching PREREG and FREEZE locks, and stamps the
hashes in force into ``record.json``'s ``lock_hashes``.

Every test works in a throwaway world: a temp public repo whose ``origin`` is
a local bare repo, a temp private root and the fake ``claude``.
"""

import hashlib
import json
import os
import re
import unittest
from pathlib import Path

import support

from rig import paths

EXP = "001-read-before-stop"
BRANCH = "coverage-read-before-stop"
PREREG = "experiments/%s/PREREG.md" % EXP
FREEZE = "experiments/%s/FREEZE.md" % EXP
CSV = "csv-0123456789abcdef"
HYPOTHESIS = ("A Stop hook that blocks the stop until every report has been read to its "
              "last line raises read coverage.")
FREEZE_TEXT = "# FREEZE: %s\n\nFrozen n: 10 cases x 5 runs.\n" % EXP
ANSWER = "---\nverdict: pass\n---\n\nPlaceholder reasoning.\n"
SIX = ("C01", "C02", "C03", "C04", "C05", "C06")  # enough for the power re-check's minimum n
TS = re.compile(r"\A\d{4}-\d\d-\d\dT\d\d:\d\d:\d\dZ\Z")
# The harness change every test experiment branch makes (rig init's helper).
ADDITION = ".claude/skills/addition/SKILL.md"
ADDITION_TEXT = "# Addition\n\nThe harness change under test.\n"
NULL_HASHES = {"prereg_sha256": None, "freeze_sha256": None, "baseline_commit": None}


def sha256(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


class LockWorld(unittest.TestCase):
    """A rig world plus a public repo (``main``) with a bare ``origin``."""

    CASES = None  # the world's synthetic cases (make_world's default if None)
    REPORTS = {}  # case ID -> its number of reports (default: SyntheticCase's 3)

    def setUp(self):
        self._tmp = support.TempDir()
        self.tmp = self._tmp.__enter__()
        self.addCleanup(self._tmp.__exit__, None, None, None)
        self.world = support.make_world(
            self.tmp, None if self.CASES is None else
            [support.SyntheticCase(c, **({"n_reports": self.REPORTS[c]} if c in self.REPORTS
                                         else {})) for c in self.CASES])
        self.env = self.world.env
        self.env["PYTHONPATH"] = str(support.REPO_ROOT)
        self.record = self.tmp / "fake-claude.jsonl"
        support.install_fake_claude(self.env, self.record, fixture="read_all")
        self.remote = self.tmp / "remote.git"
        self.repo = self.tmp / "public"
        for p in (self.remote, self.repo):
            p.mkdir()
            support.assert_not_real(p)
        self.git_in(self.remote, "init", "-q", "--bare")
        self.git("init", "-q")
        (self.repo / "README.md").write_text("# munger\n", encoding="utf-8")
        self.git("add", "-A")
        self.git("commit", "-q", "-m", "public")
        # rig lock refuses a local origin, so origin is an ssh:// URL whose
        # "ssh" (a shim) runs the git command locally against the bare repo.
        shim = self.tmp / "fake-ssh"
        shim.write_text('#!/bin/sh\n# fake-ssh <host> <command>\nexec sh -c "$2"\n',
                        encoding="utf-8")
        shim.chmod(0o755)
        self.env["GIT_SSH_COMMAND"] = str(shim)
        self.env["GIT_SSH_VARIANT"] = "simple"
        self.origin_url = "ssh://rig-test.invalid" + str(self.remote)
        self.git("remote", "add", "origin", self.origin_url)
        self.git("push", "-q", "-u", "origin", "main")
        self.ledger = self.world.private / "ledger.json"
        res = self.rig("set-version")
        self.assertEqual(res.returncode, 0, res.stderr)
        self.csv = res.stdout.strip()

    # -- helpers ---------------------------------------------------------------

    def git_in(self, repo, *args):
        return support.git(repo, *args, env=self.env)

    def git(self, *args):
        return self.git_in(self.repo, *args)

    def rig(self, *args):
        return support.run_rig(list(args), self.env, cwd=self.repo)

    def init(self, hypothesis=HYPOTHESIS, case_set_version="current", push=True, design=None):
        # "current": the case repo's real case-set version, so runs pass the gate.
        # design=(cases, runs) sets n and runs per case in PREREG's ## Parameters.
        if case_set_version == "current":
            case_set_version = self.csv
        self.git("checkout", "-q", "-b", BRANCH, "main")
        # The addition under test: the experiment branch changes the harness
        # (a treatment pin on main's harness is refused, #45).
        self.commit_file(ADDITION, ADDITION_TEXT, push=False, message="addition")
        extra =["--case-set-version", case_set_version] if case_set_version else []
        res = self.rig("init", "--branch", BRANCH, "--slug", "read-before-stop",
                       "--metric", "read_coverage", "--direction", "up",
                       "--hypothesis", hypothesis, *extra)
        self.assertEqual(res.returncode, 0, res.stderr)
        if design is not None:
            self.set_design(*design, push=False)
        if push:
            self.push()

    def set_design(self, cases, runs, push=True):
        """Set n and runs per case in PREREG.md's ## Parameters and commit."""
        text = self.edit_prereg("cases: 10\n", "cases: %d\n" % cases)
        text = text.replace("runs_per_case: 5\n", "runs_per_case: %d\n" % runs, 1)
        self.commit_file(PREREG, text, push=push)

    # -- the freeze (#45) ------------------------------------------------------

    def go_live(self, **fake):
        """Runs from here on pass the real self-test gate (a planted pass), not
        the bypass the reporter refuses; the fake replays ``own_text`` (no sensor
        in any tool result: valid for any case, coverage 0) unless ``fake`` says
        otherwise."""
        support.plant_selftest_pass(self.env)
        settings = dict(fixture="own_text", answer=ANSWER)
        settings.update(fake)
        support.install_fake_claude(self.env, self.record, selftest_bypass=False, **settings)

    def report(self, *args):
        return support.run_report(list(args), self.env, cwd=self.repo, timeout=600)

    def run_baseline(self):
        res = support.run_rig(["run-arm", EXP, "baseline"], self.env, cwd=self.repo, timeout=600)
        self.assertEqual(res.returncode, 0, res.stdout + res.stderr)
        return res

    def write_freeze(self):
        res = self.report("freeze", EXP)
        self.assertEqual(res.returncode, 0, res.stdout + res.stderr)
        return (self.repo / FREEZE).read_text(encoding="utf-8")

    def lock_freeze(self, baseline=True):
        """The baseline (unless already run), the reporter's FREEZE.md, committed,
        pushed and locked. PREREG must be locked, with a small design."""
        if baseline:
            self.go_live()
            self.run_baseline()
        self.write_freeze()
        commit = self.commit_file(FREEZE, (self.repo / FREEZE).read_text(encoding="utf-8"),
                                  message="FREEZE")
        self.ok_lock("freeze")
        return commit

    def push(self):
        self.git("push", "-q", "origin", BRANCH)

    def commit_file(self, rel, text, push=True, message="edit"):
        p = self.repo / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(text, encoding="utf-8")
        self.git("add", "--", rel)
        self.git("commit", "-q", "-m", message, "--", rel)
        if push:
            self.push()
        return self.git("rev-parse", "HEAD")

    def edit_prereg(self, old, new):
        p = self.repo / PREREG
        text = p.read_text(encoding="utf-8")
        self.assertIn(old, text)
        return text.replace(old, new, 1)

    def lock(self, which="prereg", exp=EXP):
        return self.rig("lock", which, exp)

    def ok_lock(self, which="prereg"):
        res = self.lock(which)
        self.assertEqual(res.returncode, 0, res.stdout + res.stderr)
        return json.loads(res.stdout)

    def refused(self, res, *needles):
        self.assertEqual(res.returncode, 1, res.stdout + res.stderr)
        for needle in needles:
            self.assertIn(needle, res.stderr)

    def ledger_data(self):
        return json.loads(self.ledger.read_text(encoding="utf-8"))

    def entry(self, which="prereg"):
        return self.ledger_data()["experiments"][EXP][which]


class LockPrereg(LockWorld):
    def test_writes_file_commit_sha256_and_ts_to_the_private_ledger(self):
        self.init()
        out = self.ok_lock()
        entry = self.entry()
        self.assertEqual(set(entry), {"file", "commit", "sha256", "ts", "branch", "remote_url",
                                      "baseline_commit", "case_set_version"})
        self.assertEqual(entry["file"], PREREG)
        self.assertEqual(entry["commit"], self.git("rev-parse", BRANCH))
        self.assertEqual(entry["branch"], BRANCH)
        self.assertEqual(entry["remote_url"], self.origin_url)
        # main's commit at lock time: the baseline arm's harness.
        self.assertEqual(entry["baseline_commit"], self.git("rev-parse", "main"))
        self.assertEqual(entry["case_set_version"], self.csv)
        self.assertEqual(entry["sha256"], sha256(self.repo / PREREG))
        self.assertRegex(entry["ts"], TS)
        self.assertEqual(out["sha256"], entry["sha256"])
        self.assertEqual(self.ledger_data()["schema"], 1)
        # The ledger lives under MUNGER_PRIVATE, never under HOME's default.
        self.assertFalse((self.world.home / "munger-private").exists())

    def test_unpushed_main_is_refused(self):
        # baseline_commit must be public too.
        self.init()
        self.git("checkout", "-q", "main")
        self.commit_file("docs.md", "later on main\n", push=False)
        self.git("checkout", "-q", BRANCH)
        self.refused(self.lock(), "main", "not pushed")
        self.assertFalse(self.ledger.exists())

    def test_local_origin_is_refused(self):
        self.init()
        for url in (str(self.remote), "file://" + str(self.remote), "../remote.git",
                    "remote.git"):
            self.git("remote", "set-url", "origin", url)
            self.refused(self.lock(), "origin", "local")
        self.assertFalse(self.ledger.exists())

    def test_origin_rewritten_to_a_local_path_is_refused(self):
        # insteadOf rewrites the URL git actually fetches from.
        self.init()
        self.git("config", "url.%s.insteadOf" % self.remote, "https://example.invalid/m.git")
        self.git("remote", "set-url", "origin", "https://example.invalid/m.git")
        self.refused(self.lock(), "local")

    def test_ledger_directory_is_fsynced_after_the_rename(self):
        import stat
        from unittest import mock
        from rig import lock
        self.init()
        synced = []
        real = os.fsync

        def fsync(fd):
            synced.append(stat.S_ISDIR(os.fstat(fd).st_mode))
            return real(fd)
        old = dict(os.environ)
        os.environ.clear()
        os.environ.update(self.env)
        try:
            with mock.patch("os.fsync", fsync):
                lock.lock("prereg", EXP, repo=str(self.repo), env=self.env)
        finally:
            os.environ.clear()
            os.environ.update(old)
        self.assertEqual(synced[-1:], [True], "the ledger's folder is fsynced last")

    def test_commit_is_the_last_one_that_touched_the_file(self):
        self.init()
        prereg_commit = self.git("rev-parse", BRANCH)
        self.commit_file("experiments/%s/notes.txt" % EXP, "unrelated\n")
        self.ok_lock()
        self.assertEqual(self.entry()["commit"], prereg_commit)

    def test_unpushed_commit_is_refused(self):
        self.init()
        self.commit_file(PREREG, self.edit_prereg("## Hypothesis\n", "## Hypothesis\n\nRevised.\n"),
                         push=False)
        self.refused(self.lock(), "not pushed")
        self.assertFalse(self.ledger.exists())

    def test_branch_never_pushed_is_refused(self):
        self.init(push=False)
        self.refused(self.lock(), "origin/%s" % BRANCH)
        self.assertFalse(self.ledger.exists())

    def test_uncommitted_edit_is_refused(self):
        self.init()
        (self.repo / PREREG).write_text(self.edit_prereg("## Hypothesis\n", "## Hypothesis\n\nX\n"),
                                        encoding="utf-8")
        self.refused(self.lock(), "working copy")
        self.assertFalse(self.ledger.exists())

    def test_uncommitted_file_is_refused(self):
        self.git("checkout", "-q", "-b", BRANCH, "main")
        p = self.repo / PREREG
        p.parent.mkdir(parents=True)
        p.write_text("# PREREG\n", encoding="utf-8")
        self.refused(self.lock(), "not committed")
        self.assertFalse(self.ledger.exists())

    def test_missing_file_is_refused(self):
        self.git("checkout", "-q", "-b", BRANCH, "main")
        self.refused(self.lock(), "PREREG.md")

    def test_remote_ahead_with_a_different_file_is_refused(self):
        # The commit is pushed, but origin has since changed the file: what is
        # public is not what would be locked.
        self.init()
        other = self.tmp / "other"
        self.git_in(self.tmp, "clone", "-q", "-b", BRANCH, str(self.remote), str(other))
        p = other / PREREG
        p.write_text(p.read_text(encoding="utf-8") + "\nAppended elsewhere.\n", encoding="utf-8")
        self.git_in(other, "commit", "-q", "-am", "elsewhere")
        self.git_in(other, "push", "-q", "origin", BRANCH)
        self.refused(self.lock(), "origin/%s" % BRANCH)
        self.assertFalse(self.ledger.exists())

    def test_no_origin_remote_is_refused(self):
        self.init(push=False)
        self.git("remote", "remove", "origin")
        self.refused(self.lock(), "origin")

    def test_pending_case_set_version_is_refused(self):
        self.init(case_set_version=None)
        self.refused(self.lock(), "case_set_version", "PENDING")
        self.assertFalse(self.ledger.exists())

    def test_pending_run_line_is_refused(self):
        self.init()
        text = (self.repo / PREREG).read_text(encoding="utf-8")
        text = re.sub(r"(?ms)^## Run line\n.*?(?=^## )",
                      "## Run line\n\nPENDING (#26): the run line.\n\n", text)
        self.commit_file(PREREG, text)
        self.refused(self.lock(), "Run line", "PENDING")
        self.assertFalse(self.ledger.exists())

    def test_missing_run_line_section_is_refused(self):
        self.init()
        text = (self.repo / PREREG).read_text(encoding="utf-8")
        text = re.sub(r"(?ms)^## Run line\n.*?(?=^## )", "", text)
        self.commit_file(PREREG, text)
        self.refused(self.lock(), "Run line")

    def test_pending_in_free_text_is_fine(self):
        # Only the pending fields are checked, not every PENDING in the file.
        self.init(hypothesis="Coverage of PENDING reports rises when a Stop hook blocks.")
        self.ok_lock()
        self.assertEqual(self.entry()["sha256"], sha256(self.repo / PREREG))

    def test_prereg_for_another_experiment_is_refused(self):
        self.init()
        text = self.edit_prereg('experiment: "%s"' % EXP, 'experiment: "002-other"')
        self.commit_file(PREREG, text)
        self.refused(self.lock(), "experiment")

    def test_relocking_identical_content_is_a_no_op(self):
        self.init()
        self.ok_lock()
        before = self.ledger.read_bytes()
        # An unrelated later commit doesn't change the locked file.
        self.commit_file("experiments/%s/notes.txt" % EXP, "later\n")
        out = self.ok_lock()
        self.assertTrue(out["already_locked"])
        self.assertEqual(self.ledger.read_bytes(), before)

    def test_relocking_different_content_is_refused(self):
        self.init()
        self.ok_lock()
        before = self.ledger.read_bytes()
        self.commit_file(PREREG, self.edit_prereg("## Hypothesis\n", "## Hypothesis\n\nRevised.\n"))
        self.refused(self.lock(), "already locked")
        self.assertEqual(self.ledger.read_bytes(), before)

    def test_other_ledger_entries_are_kept_and_no_temp_file_is_left(self):
        self.world.private.mkdir(parents=True, exist_ok=True)
        other = {"file": "experiments/009-x/PREREG.md", "commit": "a" * 40,
                 "sha256": "b" * 64, "ts": "2020-01-01T00:00:00Z"}
        self.ledger.write_text(json.dumps({"schema": 1, "experiments": {
            "009-x": {"prereg": other}}}), encoding="utf-8")
        self.init()
        self.ok_lock()
        self.assertEqual(self.ledger_data()["experiments"]["009-x"]["prereg"], other)
        leftovers = [n for n in os.listdir(str(self.world.private))
                     if n.startswith(".ledger") or n.endswith(".tmp")]
        self.assertEqual(leftovers, [])

    def test_malformed_ledger_is_refused_not_overwritten(self):
        self.world.private.mkdir(parents=True, exist_ok=True)
        self.ledger.write_text("{not json", encoding="utf-8")
        self.init()
        self.refused(self.lock(), "ledger")
        self.assertEqual(self.ledger.read_text(encoding="utf-8"), "{not json")

    def test_ledger_that_is_not_utf8_is_refused_not_overwritten(self):
        self.world.private.mkdir(parents=True, exist_ok=True)
        self.ledger.write_bytes(b"\xff\xfe{")
        self.init()
        res = self.lock()
        self.refused(res, "ledger")
        self.assertNotIn("Traceback", res.stderr)
        self.assertEqual(self.ledger.read_bytes(), b"\xff\xfe{")

    def test_prereg_naming_another_baseline_is_refused(self):
        # The baseline arm runs on main; a PREREG that names another baseline
        # would lock a plan the rig doesn't run.
        self.init()
        self.commit_file(PREREG, self.edit_prereg("baseline: main\n", "baseline: %s\n" % BRANCH))
        self.refused(self.lock(), "baseline")
        self.assertFalse(self.ledger.exists())

    def test_missing_repo_is_refused(self):
        res = support.run_rig(["lock", "prereg", EXP, "--repo", str(self.tmp / "missing")],
                              self.env)
        self.refused(res, "git repository")
        self.assertNotIn("Traceback", res.stderr)

    def test_bad_experiment_name_is_refused(self):
        self.init()
        self.refused(self.lock("prereg", "../001-read-before-stop"), "experiment")

    def test_usage(self):
        res = self.rig("lock")
        self.assertEqual(res.returncode, 2, res.stderr)
        res = self.rig("lock", "thaw", EXP)
        self.assertEqual(res.returncode, 2, res.stderr)


class MarginPrereg(LockWorld):
    """#132: a ``--rule margin`` PREREG locks like any other; its rule, metric
    and guards are locked with the file."""

    def setUp(self):
        super().setUp()
        for cid in ("C01", "C02"):
            support.give_traps(self.world.private, cid)

    def init_margin(self):
        self.git("checkout", "-q", "-b", BRANCH, "main")
        self.commit_file(ADDITION, ADDITION_TEXT, push=False, message="addition")
        res = self.rig("init", "--branch", BRANCH, "--slug", "read-before-stop",
                       "--metric", "trap_correct", "--direction", "up", "--rule", "margin",
                       "--cases", "2", "--hypothesis", HYPOTHESIS,
                       "--case-set-version", self.csv)
        self.assertEqual(res.returncode, 0, res.stderr)
        self.push()

    def test_margin_prereg_is_locked_with_its_rule(self):
        from rig import experiment, lock
        self.init_margin()
        self.ok_lock()
        self.assertEqual(self.entry()["sha256"], sha256(self.repo / PREREG))
        self.assertEqual(self.entry()["case_set_version"], self.csv)
        p = experiment.parse_prereg(
            lock.read_locked(EXP, "prereg", self.repo, self.env).decode("utf-8"))
        self.assertEqual((p["rule"], p["metric"], p["cases"]), ("margin", "trap_correct", 2))

    def test_prereg_whose_rule_and_metric_disagree_is_refused(self):
        self.init_margin()
        self.commit_file(PREREG, self.edit_prereg("rule: margin\n", "rule: sign_flip\n"))
        self.refused(self.lock(), "not decided by rule sign_flip")
        self.assertFalse(self.ledger.exists())

    def test_freeze_report_takes_a_margin_prereg(self):
        # #133: the freeze applies rule margin (test_margin.py); with no
        # baseline yet it refuses for that reason, not for the rule.
        self.init_margin()
        self.ok_lock()
        res = support.run_report(["freeze", EXP], self.env, cwd=self.repo)
        self.refused(res, "baseline of %s is incomplete" % EXP)
        self.assertNotIn("rule", res.stderr)
        self.assertFalse((self.repo / FREEZE).exists())


class LockFreeze(LockWorld):
    CASES = SIX

    def test_freeze_needs_the_prereg_lock_first(self):
        self.init()
        self.commit_file(FREEZE, FREEZE_TEXT)
        self.refused(self.lock("freeze"), "PREREG")
        self.assertFalse(self.ledger.exists())

    def test_freeze_is_locked_beside_the_prereg(self):
        self.init(design=(1, 2))
        self.ok_lock()
        commit = self.lock_freeze()
        entry = self.entry("freeze")
        self.assertEqual(entry["file"], FREEZE)
        self.assertEqual(entry["commit"], commit)
        self.assertEqual(set(entry), {"file", "commit", "sha256", "ts", "branch", "remote_url",
                                      "cases", "treatment_commit", "treatment_harness_hash"})
        self.assertEqual((entry["branch"], entry["remote_url"]), (BRANCH, self.origin_url))
        self.assertEqual(entry["sha256"], sha256(self.repo / FREEZE))
        self.assertEqual(entry["cases"], 6)  # 1 case, raised to the re-check's minimum
        self.assertEqual(entry["treatment_commit"], self.git("rev-parse", "%s~1" % BRANCH))
        self.assertIn("prereg", self.ledger_data()["experiments"][EXP])

    def test_unpushed_freeze_is_refused(self):
        self.init()
        self.ok_lock()
        self.commit_file(FREEZE, FREEZE_TEXT, push=False)
        self.refused(self.lock("freeze"), "not pushed")
        self.assertNotIn("freeze", self.ledger_data()["experiments"][EXP])


class RunGate(LockWorld):
    """``runner.run(..., experiment=, arm=)`` enforces the locks."""

    CASES = SIX

    def run_arm(self, arm, branch="main", **kw):
        from rig import runner
        return runner.run("C01", branch, repo=str(self.repo), env=self.env,
                          experiment=EXP, arm=arm, **kw)

    def run_dirs(self):
        runs = self.world.private / "runs"
        return sorted(p for p in os.listdir(str(runs)) if p != "index.jsonl") \
            if runs.is_dir() else []

    def refused_run(self, arm, *needles, branch="main"):
        from rig import runner
        calls, dirs = len(support.fake_claude_calls(self.record)), self.run_dirs()
        with self.assertRaises(runner.RunError) as cm:
            self.run_arm(arm, branch=branch)
        for needle in needles:
            self.assertIn(needle, str(cm.exception))
        self.assertEqual(len(support.fake_claude_calls(self.record)), calls,
                         "claude must not run")
        self.assertEqual(self.run_dirs(), dirs, "a refused run leaves no run directory")
        self.assertEqual(os.listdir(str(self.world.export_root)), [], "no export is left")

    def record_of(self, res):
        self.assertEqual(res.errors, [])
        return json.loads((res.run_dir / "record.json").read_text(encoding="utf-8"))

    def init(self, *args, **kw):
        # Small enough for a real baseline (1 case x 2 runs) before a freeze.
        kw.setdefault("design", (1, 2))
        super().init(*args, **kw)

    def test_baseline_without_a_prereg_lock_is_refused(self):
        self.init()
        self.refused_run("baseline", "rig lock prereg")

    def test_matching_prereg_lock_allows_baseline_and_stamps_its_hash(self):
        self.init()
        self.ok_lock()
        res = self.run_arm("baseline", run_number=2)
        rec = self.record_of(res)
        self.assertEqual(rec["lock_hashes"], {"prereg_sha256": self.entry()["sha256"],
                                              "freeze_sha256": None,
                                              "baseline_commit": self.git("rev-parse", "main")})
        self.assertEqual((rec["experiment"], rec["arm"], rec["run_number"]),
                         (EXP, "baseline", 2))
        self.assertEqual(len(support.fake_claude_calls(self.record)), 1)

    def test_prereg_edited_after_the_lock_refuses_the_baseline(self):
        self.init()
        self.ok_lock()
        (self.repo / PREREG).write_text(self.edit_prereg("## Hypothesis\n", "## Hypothesis\n\nX\n"),
                                        encoding="utf-8")
        self.refused_run("baseline", "PREREG.md", "does not match")

    def test_prereg_edited_and_committed_after_the_lock_refuses_the_baseline(self):
        self.init()
        self.ok_lock()
        self.commit_file(PREREG, self.edit_prereg("## Hypothesis\n", "## Hypothesis\n\nX\n"))
        self.refused_run("baseline", "does not match")

    def test_prereg_edited_on_the_branch_refuses_even_with_the_locked_working_copy(self):
        self.init()
        self.ok_lock()
        locked = (self.repo / PREREG).read_bytes()
        self.commit_file(PREREG, self.edit_prereg("runs_per_case: 2\n", "runs_per_case: 3\n"))
        (self.repo / PREREG).write_bytes(locked)
        self.refused_run("baseline", "refs/heads/%s" % BRANCH, "does not match")

    def test_freeze_edited_on_the_branch_refuses_the_treatment(self):
        self.init()
        self.ok_lock()
        self.lock_freeze()
        locked = (self.repo / FREEZE).read_bytes()
        self.commit_file(FREEZE, FREEZE_TEXT + "edited\n")
        (self.repo / FREEZE).write_bytes(locked)
        self.refused_run("treatment", "FREEZE.md", "does not match", branch=BRANCH)

    def test_baseline_must_run_on_the_locked_main_commit(self):
        self.init()
        self.ok_lock()
        # On the experiment branch: the treatment's harness, labelled baseline.
        self.refused_run("baseline", "baseline_commit", branch=BRANCH)
        # main moved on after the lock.
        self.git("checkout", "-q", "main")
        self.commit_file("docs.md", "later\n")
        self.git("checkout", "-q", BRANCH)
        self.refused_run("baseline", "baseline_commit", branch="main")
        # The locked commit itself runs, wherever main is now.
        from rig import runner
        res = runner.run("C01", repo=str(self.repo), env=self.env, experiment=EXP,
                         arm="baseline", commit=self.entry()["baseline_commit"])
        self.assertEqual(self.record_of(res)["harness_commit"], self.entry()["baseline_commit"])

    def test_treatment_must_run_on_the_experiment_branch_not_main(self):
        self.commit_file("docs.md", "on main\n", push=False)
        self.git("push", "-q", "origin", "main")
        older = self.git("rev-parse", "main~1")
        self.init()
        self.ok_lock()
        self.lock_freeze()
        calls = len(support.fake_claude_calls(self.record))  # the baseline's
        from rig import runner
        base = self.entry()["baseline_commit"]
        for commit in (base, older):
            with self.assertRaises(runner.RunError) as cm:
                runner.run("C01", repo=str(self.repo), env=self.env, experiment=EXP,
                           arm="treatment", commit=commit)
            self.assertIn("treatment", str(cm.exception))
        # A commit on another branch, not the experiment's.
        self.git("checkout", "-q", "-b", "elsewhere", BRANCH)
        other = self.commit_file("x.md", "x\n", push=False)
        self.git("checkout", "-q", BRANCH)
        self.refused_run_commit("treatment", other, "experiment branch")
        self.assertEqual(len(support.fake_claude_calls(self.record)), calls)

    def test_treatment_with_a_harness_changed_after_the_freeze_is_refused(self):
        self.init()
        self.ok_lock()
        self.lock_freeze()
        self.commit_file(".claude/settings.json", '{"hooks": {}}\n', message="harness edit")
        self.refused_run("treatment", "harness", "FREEZE.md pinned", branch=BRANCH)
        # A later commit that leaves the harness alone still runs.
        self.commit_file("experiments/%s/NOTES.md" % EXP, "notes\n")
        self.git("rm", "-q", "--", ".claude/settings.json")
        self.git("commit", "-q", "-m", "harness back")
        rec = self.record_of(self.run_arm("treatment", branch=BRANCH))
        self.assertEqual(rec["arm"], "treatment")

    def test_treatment_pinned_on_mains_harness_is_refused(self):
        # A backstop: rig lock freeze refuses such a pin, but a ledger entry
        # holding one must not let the baseline's harness run as the treatment.
        self.init()
        self.ok_lock()
        self.lock_freeze()
        self.git("rm", "-q", "--", ADDITION)
        self.git("commit", "-q", "-m", "addition gone")
        from rig import collect
        same = collect.harness_hash(self.repo, self.git("rev-parse", "HEAD"))
        self.assertEqual(same, collect.harness_hash(self.repo, self.entry()["baseline_commit"]))
        ledger = self.ledger_data()
        ledger["experiments"][EXP]["freeze"]["treatment_harness_hash"] = same
        self.ledger.write_text(json.dumps(ledger, indent=2, sort_keys=True) + "\n",
                               encoding="utf-8")
        self.refused_run("treatment", "doesn't change the harness", branch=BRANCH)

    def refused_run_commit(self, arm, commit, *needles):
        from rig import runner
        with self.assertRaises(runner.RunError) as cm:
            runner.run("C01", repo=str(self.repo), env=self.env, experiment=EXP, arm=arm,
                       commit=commit)
        for needle in needles:
            self.assertIn(needle, str(cm.exception))

    def test_case_set_version_other_than_the_preregistered_one_is_refused(self):
        self.init(case_set_version=CSV)
        self.ok_lock()
        self.refused_run("baseline", "case_set_version", CSV)

    def test_read_locked_returns_the_verified_bytes(self):
        from rig import lock
        self.init()
        self.ok_lock()
        data = lock.read_locked(EXP, "prereg", self.repo, self.env)
        self.assertEqual(data, (self.repo / PREREG).read_bytes())
        with self.assertRaises(lock.LockError):
            lock.read_locked(EXP, "freeze", self.repo, self.env)  # not locked
        (self.repo / PREREG).write_bytes(data + b"\nedit\n")
        with self.assertRaises(lock.LockError):
            lock.read_locked(EXP, "prereg", self.repo, self.env)
        (self.repo / PREREG).write_bytes(data)
        self.commit_file(PREREG, data.decode("utf-8") + "\nedit\n")
        (self.repo / PREREG).write_bytes(data)
        with self.assertRaises(lock.LockError):
            lock.read_locked(EXP, "prereg", self.repo, self.env)

    def test_missing_prereg_refuses_the_baseline(self):
        self.init()
        self.ok_lock()
        (self.repo / PREREG).unlink()
        self.refused_run("baseline", "PREREG.md")

    def test_treatment_without_freeze_is_refused(self):
        self.init()
        self.ok_lock()
        self.refused_run("treatment", "rig lock freeze", branch=BRANCH)

    def test_treatment_with_both_locks_runs_and_stamps_both(self):
        self.init()
        self.ok_lock()
        self.lock_freeze()
        rec = self.record_of(self.run_arm("treatment", branch=BRANCH))
        self.assertEqual(rec["lock_hashes"], {"prereg_sha256": self.entry()["sha256"],
                                              "freeze_sha256": self.entry("freeze")["sha256"],
                                              "baseline_commit": self.entry()["baseline_commit"]})
        self.assertEqual(rec["lock_hashes"]["freeze_sha256"], sha256(self.repo / FREEZE))

    def test_freeze_edited_after_the_lock_refuses_the_treatment(self):
        self.init()
        self.ok_lock()
        self.lock_freeze()
        (self.repo / FREEZE).write_text(FREEZE_TEXT + "edited\n", encoding="utf-8")
        self.refused_run("treatment", "FREEZE.md", "does not match", branch=BRANCH)

    def test_baseline_after_freeze_stamps_the_freeze_in_force(self):
        self.init()
        self.ok_lock()
        self.lock_freeze()
        rec = self.record_of(self.run_arm("baseline"))
        self.assertEqual(rec["lock_hashes"]["freeze_sha256"], self.entry("freeze")["sha256"])

    def test_unknown_or_missing_arm_is_refused(self):
        self.init()
        self.ok_lock()
        self.refused_run("control", "arm")
        self.refused_run(None, "arm")

    def test_runs_without_an_experiment_are_not_gated_and_stamp_nulls(self):
        from rig import runner
        res = runner.run("C01", "main", repo=str(self.repo), env=self.env)
        self.assertEqual(self.record_of(res)["lock_hashes"], NULL_HASHES)
        cli = support.run_rig(["run", "C01", "--branch", "main", "--repo", str(self.repo)],
                              self.env)
        self.assertEqual(cli.returncode, 0, cli.stderr)
        rec = json.loads((Path(cli.stdout.strip()) / "record.json").read_text(encoding="utf-8"))
        self.assertEqual(rec["lock_hashes"], NULL_HASHES)

    def test_malformed_ledger_refuses_experiment_runs(self):
        self.init()
        self.ok_lock()
        self.ledger.write_text("[]", encoding="utf-8")
        self.refused_run("baseline", "ledger")

    def test_ledger_that_is_not_utf8_refuses_experiment_runs(self):
        self.init()
        self.ok_lock()
        self.ledger.write_bytes(b"\xff\xfe{")
        self.refused_run("baseline", "ledger")

    def test_arm_without_an_experiment_is_refused(self):
        # A run labelled baseline or treatment must not skip the gate.
        from rig import runner
        with self.assertRaises(runner.RunError) as cm:
            runner.run("C01", "main", repo=str(self.repo), env=self.env, arm="baseline")
        self.assertIn("experiment", str(cm.exception))
        self.assertEqual(support.fake_claude_calls(self.record), [], "claude must not run")


if __name__ == "__main__":
    unittest.main()
