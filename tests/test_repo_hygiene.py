"""Repo-wide rules: no harness files on main, no case content or keys, README."""

import re
import subprocess
import unittest

import support


def tracked_files():
    try:
        out = subprocess.run(["git", "ls-files", "-z"], cwd=str(support.REPO_ROOT),
                             capture_output=True, check=True).stdout
    except (OSError, subprocess.CalledProcessError):
        return None
    return [p for p in out.decode("utf-8").split("\0") if p]


class Hygiene(unittest.TestCase):
    def setUp(self):
        self.files = tracked_files()
        if self.files is None:
            self.skipTest("not a git checkout")

    def test_no_harness_files(self):
        bad = [f for f in self.files
               if f.startswith(".claude/") or f.split("/")[-1] in ("CLAUDE.md", "AGENTS.md")]
        self.assertEqual(bad, [])

    def test_no_case_repo_or_key_files_are_committed(self):
        # Cases and keys live only in private repos; tests build synthetic ones at run time.
        bad = [f for f in self.files
               if re.search(r"(^|/)(cases|keys)/", f) or f.endswith(("case.yaml", "TASK.md", "TASK_TEMPLATE.md"))]
        self.assertEqual(bad, [])


class Readme(unittest.TestCase):
    def test_rig_readme_states_the_conventions(self):
        text = (support.REPO_ROOT / "rig" / "README.md").read_text(encoding="utf-8")
        for needle in ("standard library", "python3 -m unittest discover -s tests",
                       "python3 -m rig", "experiment_report.py", "RUNNER_VERSION",
                       ".claude/", "CLAUDE.md", "AGENTS.md", "MUNGER_PRIVATE", "MUNGER_CASES",
                       "MUNGER_CASES_REF", "MUNGER_EXPORT_ROOT", "MUNGER_CLAUDE_HOME",
                       "PyYAML", "tests/fixtures"):
            self.assertIn(needle, text)


if __name__ == "__main__":
    unittest.main()
