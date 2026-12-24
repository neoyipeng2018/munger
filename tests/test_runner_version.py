"""RUNNER_VERSION is computed from the run-execution files and nothing else.

Each test copies the rig into a temp dir, edits a file there and asks the
copy for its version through ``python3 -m rig runner-version``.
"""

import re
import shutil
import unittest

import support
from rig.version import RUNNER_FILES


class RunnerVersion(unittest.TestCase):
    def setUp(self):
        self._tmp = support.TempDir()
        self.tmp = self._tmp.__enter__()
        self.copy = self.tmp / "repo"
        for part in ("rig", "scripts"):
            shutil.copytree(str(support.REPO_ROOT / part), str(self.copy / part),
                            ignore=shutil.ignore_patterns("__pycache__"))
        self.env = support.base_env(self.tmp)

    def tearDown(self):
        self._tmp.__exit__(None, None, None)

    def version(self):
        res = support.run_rig(["runner-version"], self.env, cwd=self.copy)
        self.assertEqual(res.returncode, 0, res.stderr)
        return res.stdout.strip()

    def append(self, rel, text="\n# edited\n"):
        with open(str(self.copy / rel), "a", encoding="utf-8") as fh:
            fh.write(text)

    def test_covers_exporter_runner_run_line_and_validity(self):
        self.assertEqual(
            sorted(RUNNER_FILES),
            ["rig/caseset.py", "rig/collect.py", "rig/export.py", "rig/keys.py", "rig/lock.py",
             "rig/paths.py", "rig/research_server.py", "rig/runline.py", "rig/runner.py",
             "rig/telemetry.py", "rig/validity.py", "rig/verdict.py", "rig/yaml_subset.py"],
        )

    def test_line_endings_do_not_change_it(self):
        # A checkout with core.autocrlf=true must give the same version.
        before = self.version()
        for rel in RUNNER_FILES:
            path = self.copy / rel
            path.write_bytes(path.read_bytes().replace(b"\r\n", b"\n").replace(b"\n", b"\r\n"))
        self.assertEqual(self.version(), before)

    def test_is_a_sha256_and_matches_the_real_repo(self):
        v = self.version()
        self.assertRegex(v, r"\A[0-9a-f]{64}\Z")
        res = support.run_rig(["runner-version"], self.env)
        self.assertEqual(res.stdout.strip(), v)

    def test_is_stable(self):
        self.assertEqual(self.version(), self.version())

    def test_changes_when_any_runner_file_changes(self):
        before = self.version()
        seen = {before}
        for rel in RUNNER_FILES:
            with self.subTest(file=rel):
                self.append(rel)
                after = self.version()
                self.assertNotIn(after, seen)
                seen.add(after)

    def test_changes_when_a_runner_file_is_renamed_content_unchanged(self):
        # Content alone is not enough: moving bytes between files must count.
        # Two runner files the CLI doesn't import at startup, so swapping them
        # can't break `rig runner-version` itself.
        a, b = "rig/export.py", "rig/runner.py"
        self.assertIn(a, RUNNER_FILES)
        self.assertIn(b, RUNNER_FILES)
        before = self.version()
        text_a = (self.copy / a).read_text(encoding="utf-8")
        text_b = (self.copy / b).read_text(encoding="utf-8")
        (self.copy / a).write_text(text_b, encoding="utf-8")
        (self.copy / b).write_text(text_a, encoding="utf-8")
        self.assertNotEqual(self.version(), before)

    def test_unchanged_by_the_reporter_and_other_rig_files(self):
        before = self.version()
        self.append("scripts/experiment_report.py")
        self.append("rig/cli.py")
        self.append("rig/version.py")
        (self.copy / "rig" / "README.md").write_text("changed\n", encoding="utf-8")
        (self.copy / "rig" / "scorer.py").write_text("# a new, non-runner module\n", encoding="utf-8")
        self.assertEqual(self.version(), before)

    def test_case_set_code_is_in_but_the_task_md_renderer_is_out(self):
        # The run path needs the tree hash and set version (rig/caseset.py);
        # it never renders TASK.md (rig/cases.py), so renderer edits keep baselines.
        before = self.version()
        self.append("rig/cases.py")
        self.assertEqual(self.version(), before)
        self.append("rig/caseset.py")
        self.assertNotEqual(self.version(), before)

    def test_missing_runner_file_is_an_error_not_a_silent_skip(self):
        (self.copy / RUNNER_FILES[0]).unlink()
        res = support.run_rig(["runner-version"], self.env, cwd=self.copy)
        self.assertNotEqual(res.returncode, 0)
        self.assertIn(RUNNER_FILES[0], res.stderr)

    def test_never_hand_bumped(self):
        # No literal 64-hex digest or version number assigned in the source.
        text = (support.REPO_ROOT / "rig" / "version.py").read_text(encoding="utf-8")
        self.assertIsNone(re.search(r"RUNNER_VERSION\s*=", text))
        self.assertIsNone(re.search(r"[0-9a-f]{64}", text))


if __name__ == "__main__":
    unittest.main()
