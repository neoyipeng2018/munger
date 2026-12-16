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
TS = re.compile(r"\A\d{4}-\d\d-\d\dT\d\d:\d\d:\d\dZ\Z")
NULL_HASHES = {"prereg_sha256": None, "freeze_sha256": None}


def sha256(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


class LockWorld(unittest.TestCase):
    """A rig world plus a public repo (``main``) with a bare ``origin``."""

    def setUp(self):
        self._tmp = support.TempDir()
        self.tmp = self._tmp.__enter__()
        self.addCleanup(self._tmp.__exit__, None, None, None)
        self.world = support.make_world(self.tmp)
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
        self.git("remote", "add", "origin", str(self.remote))
        self.git("push", "-q", "-u", "origin", "main")
        self.ledger = self.world.private / "ledger.json"

    # -- helpers ---------------------------------------------------------------

    def git_in(self, repo, *args):
        return support.git(repo, *args, env=self.env)

    def git(self, *args):
        return self.git_in(self.repo, *args)

    def rig(self, *args):
        return support.run_rig(list(args), self.env, cwd=self.repo)

    def init(self, hypothesis=HYPOTHESIS, case_set_version=CSV, push=True):
        self.git("checkout", "-q", "-b", BRANCH, "main")
        extra = ["--case-set-version", case_set_version] if case_set_version else []
        res = self.rig("init", "--branch", BRANCH, "--slug", "read-before-stop",
                       "--metric", "read_coverage", "--direction", "up",
                       "--hypothesis", hypothesis, *extra)
        self.assertEqual(res.returncode, 0, res.stderr)
        if push:
            self.push()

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
        self.assertEqual(set(entry), {"file", "commit", "sha256", "ts"})
        self.assertEqual(entry["file"], PREREG)
        self.assertEqual(entry["commit"], self.git("rev-parse", BRANCH))
        self.assertEqual(entry["sha256"], sha256(self.repo / PREREG))
        self.assertRegex(entry["ts"], TS)
        self.assertEqual(out["sha256"], entry["sha256"])
        self.assertEqual(self.ledger_data()["schema"], 1)
        # The ledger lives under MUNGER_PRIVATE, never under HOME's default.
        self.assertFalse((self.world.home / "munger-private").exists())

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


class LockFreeze(LockWorld):
    def test_freeze_needs_the_prereg_lock_first(self):
        self.init()
        self.commit_file(FREEZE, FREEZE_TEXT)
        self.refused(self.lock("freeze"), "PREREG")
        self.assertFalse(self.ledger.exists())

    def test_freeze_is_locked_beside_the_prereg(self):
        self.init()
        self.ok_lock()
        commit = self.commit_file(FREEZE, FREEZE_TEXT)
        self.ok_lock("freeze")
        entry = self.entry("freeze")
        self.assertEqual(entry["file"], FREEZE)
        self.assertEqual(entry["commit"], commit)
        self.assertEqual(entry["sha256"], sha256(self.repo / FREEZE))
        self.assertIn("prereg", self.ledger_data()["experiments"][EXP])

    def test_unpushed_freeze_is_refused(self):
        self.init()
        self.ok_lock()
        self.commit_file(FREEZE, FREEZE_TEXT, push=False)
        self.refused(self.lock("freeze"), "not pushed")
        self.assertNotIn("freeze", self.ledger_data()["experiments"][EXP])


class RunGate(LockWorld):
    """``runner.run(..., experiment=, arm=)`` enforces the locks."""

    def run_arm(self, arm, branch="main", **kw):
        from rig import runner
        return runner.run("C01", branch, repo=str(self.repo), env=self.env,
                          experiment=EXP, arm=arm, **kw)

    def refused_run(self, arm, *needles, branch="main"):
        from rig import runner
        with self.assertRaises(runner.RunError) as cm:
            self.run_arm(arm, branch=branch)
        for needle in needles:
            self.assertIn(needle, str(cm.exception))
        self.assertEqual(support.fake_claude_calls(self.record), [], "claude must not run")
        runs = self.world.private / "runs"
        left = [p for p in os.listdir(str(runs)) if p != "index.jsonl"] if runs.is_dir() else []
        self.assertEqual(left, [], "a refused run leaves no run directory")
        self.assertEqual(os.listdir(str(self.world.export_root)), [], "no export is left")

    def record_of(self, res):
        self.assertEqual(res.errors, [])
        return json.loads((res.run_dir / "record.json").read_text(encoding="utf-8"))

    def lock_freeze(self):
        self.commit_file(FREEZE, FREEZE_TEXT)
        self.ok_lock("freeze")

    def test_baseline_without_a_prereg_lock_is_refused(self):
        self.init()
        self.refused_run("baseline", "rig lock prereg")

    def test_matching_prereg_lock_allows_baseline_and_stamps_its_hash(self):
        self.init()
        self.ok_lock()
        res = self.run_arm("baseline", run_number=2)
        rec = self.record_of(res)
        self.assertEqual(rec["lock_hashes"], {"prereg_sha256": self.entry()["sha256"],
                                              "freeze_sha256": None})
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
                                              "freeze_sha256": self.entry("freeze")["sha256"]})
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
