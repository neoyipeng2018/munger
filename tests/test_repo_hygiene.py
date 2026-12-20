"""Repo-wide rules: no harness files on main except kept additions, no case content or keys, README."""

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


def current_branch():
    res = subprocess.run(["git", "symbolic-ref", "-q", "--short", "HEAD"],
                         cwd=str(support.REPO_ROOT), capture_output=True, text=True)
    return res.stdout.strip() if res.returncode == 0 else None


def experiment_arm(branch):
    """An experiment's treatment branch (``coverage-*``, as #16 and the read-plan
    arm are named, or ``exp/NNN-<slug>``, rig init's rule): it carries a
    harness by design and is never merged unless it wins (#106)."""
    return bool(branch) and (branch.startswith("coverage-") or branch.startswith("exp/"))


def harness_branch(branch):
    """A branch that may carry harness files: an experiment arm, or a
    ``hook/*`` branch where a harness addition is built and piloted before an
    experiment arm is made from it (#122). Neither is merged to main unless
    the addition is kept."""
    return experiment_arm(branch) or (bool(branch) and branch.startswith("hook/"))


def case_or_key_files(files):
    """Tracked paths that look like real case content or answer keys.

    Synthetic fixtures under ``tests/fixtures/`` are allowed. Elsewhere, any
    ``cases/`` or ``keys/`` directory, and any file named exactly ``TASK.md``,
    ``TASK_TEMPLATE.md`` or ``case.yaml``, is refused.
    """
    bad = []
    for f in files:
        if f.startswith("tests/fixtures/"):
            continue
        if re.search(r"(^|/)(cases|keys)/", f) or f.split("/")[-1] in ("TASK.md", "TASK_TEMPLATE.md", "case.yaml"):
            bad.append(f)
    return bad


# Harness files merged into main as kept additions (HARNESS_COVERAGE.md, rule 3).
KEPT_HARNESS_FILES = {
    ".claude/settings.json",                  # experiment 001, read-before-stop (#106)
    ".claude/hooks/read_before_stop.py",
}


class Hygiene(unittest.TestCase):
    def setUp(self):
        self.files = tracked_files()
        if self.files is None:
            self.skipTest("not a git checkout")

    def test_no_harness_files(self):
        if harness_branch(current_branch()):
            self.skipTest("an experiment arm or hook branch carries its harness")
        bad = [f for f in self.files
               if (f.startswith(".claude/") and f not in KEPT_HARNESS_FILES)
               or f.split("/")[-1] in ("CLAUDE.md", "AGENTS.md")]
        self.assertEqual(bad, [])

    def test_kept_additions_are_the_only_harness_files_allowed(self):
        files = sorted(KEPT_HARNESS_FILES) + [".claude/hooks/other.py", "CLAUDE.md"]
        bad = [f for f in files
               if (f.startswith(".claude/") and f not in KEPT_HARNESS_FILES)
               or f.split("/")[-1] in ("CLAUDE.md", "AGENTS.md")]
        self.assertEqual(bad, [".claude/hooks/other.py", "CLAUDE.md"])

    def test_only_experiment_arms_may_carry_a_harness(self):
        for branch in ("coverage-read-before-stop", "coverage-read-plan", "exp/002-read-plan"):
            self.assertTrue(experiment_arm(branch), branch)
        for branch in ("main", "rig/106-scale", "hook/35-read-before-stop", None, "",
                       "experiments", "my-coverage-fix"):
            self.assertFalse(experiment_arm(branch), branch)

    def test_hook_branches_may_carry_a_harness_too(self):
        for branch in ("hook/35-read-before-stop", "hook/122-grounding", "exp/002-read-plan"):
            self.assertTrue(harness_branch(branch), branch)
        for branch in ("main", "rig/106-scale", "my-hook/x", None, ""):
            self.assertFalse(harness_branch(branch), branch)

    def test_no_case_repo_or_key_files_are_committed(self):
        # Cases and keys live only in private repos; tests build synthetic ones at run time.
        self.assertEqual(case_or_key_files(self.files), [])


class CaseOrKeyRule(unittest.TestCase):
    """The rule itself: real-looking case or key files outside tests/fixtures/."""

    def test_flags_case_and_key_files_at_repo_level(self):
        for path in ("cases/C01/documents/01_results_announcement.md", "cases/SET",
                     "cases/TASK_TEMPLATE.md", "keys/C01.yaml", "keys/C01.md",
                     "TASK.md", "case.yaml", "experiments/001-x/TASK.md", "rig/cases/C01/case.yaml",
                     "scripts/keys/C01.yaml", "tests/TASK.md", "tests/cases/C01/case.yaml"):
            with self.subTest(path=path):
                self.assertEqual(case_or_key_files([path]), [path])

    def test_allows_synthetic_fixtures_and_unrelated_names(self):
        for path in ("tests/fixtures/cases/C01/case.yaml", "tests/fixtures/cases/C01/TASK.md",
                     "tests/fixtures/cases/C01/documents/01_results_announcement.md",
                     "tests/fixtures/cases/TASK_TEMPLATE.md", "tests/fixtures/render/expected_TASK.md",
                     "tests/fixtures/keys/C01.yaml", "rig/keys.py", "rig/case_tools.py", "CONTEXT.md"):
            with self.subTest(path=path):
                self.assertEqual(case_or_key_files([path]), [])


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
