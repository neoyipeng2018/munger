"""The rig CLI and the reporter entry point: subcommands exist, stubs refuse."""

import unittest

import support

RIG_SUBCOMMANDS = (
    "render", "check", "set-version", "key", "export", "run", "score",
    "selftest", "shakedown", "init", "lock", "run-arm", "leak-check",
)
REPORT_STAGES = ("freeze", "confirm", "final")
REPORT_STUBBED = ("final",)  # freeze landed in #45, confirm in #46
# Subcommands whose ticket has landed; every other one is still a stub.
IMPLEMENTED = ("render", "set-version", "key", "init", "check", "export", "score",
               "run", "lock", "selftest", "leak-check", "shakedown", "run-arm")
# #23, #22, #39, #24, #25, #31, #26, #40, #34, #44, #36, #41
STUBBED = tuple(n for n in RIG_SUBCOMMANDS if n not in IMPLEMENTED)
EXIT_NOT_IMPLEMENTED = 3


class RigCli(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls._tmp = support.TempDir()
        cls.tmp = cls._tmp.__enter__()
        cls.env = support.base_env(cls.tmp)

    @classmethod
    def tearDownClass(cls):
        cls._tmp.__exit__(None, None, None)

    def test_every_subcommand_is_registered_and_listed_in_help(self):
        res = support.run_rig(["--help"], self.env)
        self.assertEqual(res.returncode, 0, res.stderr)
        for name in RIG_SUBCOMMANDS:
            self.assertIn(name, res.stdout)

    def test_stubs_exit_non_zero_with_not_implemented(self):
        for name in STUBBED:
            for extra in ([], ["C01", "--sha", "abc123", "-x"]):
                with self.subTest(name=name, extra=extra):
                    res = support.run_rig([name] + extra, self.env)
                    self.assertEqual(res.returncode, EXIT_NOT_IMPLEMENTED)
                    self.assertIn("not implemented", res.stderr)
                    self.assertIn(name, res.stderr)
                    self.assertEqual(res.stdout, "")

    def test_stubs_refuse_with_not_implemented_when_options_come_first(self):
        # e.g. `rig export --sha <commit> <case>` or `rig run-arm --arm baseline`
        for name in STUBBED:
            with self.subTest(name=name):
                res = support.run_rig([name, "--sha", "abc123", "C01"], self.env)
                self.assertEqual(res.returncode, EXIT_NOT_IMPLEMENTED, res.stderr)
                self.assertIn("not implemented", res.stderr)

    def test_each_subcommand_has_help(self):
        for name in RIG_SUBCOMMANDS:
            with self.subTest(name=name):
                res = support.run_rig([name, "--help"], self.env)
                self.assertEqual(res.returncode, 0, res.stderr)

    def test_implemented_subcommands_are_not_stubs(self):
        for name in IMPLEMENTED:
            with self.subTest(name=name):
                res = support.run_rig([name, "C01", "--sha", "abc123", "-x"], self.env)
                self.assertEqual(res.returncode, 2, res.stderr)
                self.assertNotIn("not implemented", res.stderr)

    def test_unknown_or_missing_subcommand_is_a_usage_error(self):
        self.assertEqual(support.run_rig(["no-such-thing"], self.env).returncode, 2)
        self.assertEqual(support.run_rig([], self.env).returncode, 2)

    def test_runs_from_any_cwd_via_python_path(self):
        env = dict(self.env, PYTHONPATH=str(support.REPO_ROOT))
        res = support.run_rig(["paths"], env, cwd=self.tmp)
        self.assertEqual(res.returncode, 0, res.stderr)


class ReporterCli(unittest.TestCase):
    def test_stages_exist_and_stub_out(self):
        with support.TempDir() as tmp:
            env = support.base_env(tmp)
            res = support.run_report(["--help"], env, cwd=tmp)
            self.assertEqual(res.returncode, 0, res.stderr)
            for stage in REPORT_STAGES:
                self.assertIn(stage, res.stdout)
            for stage in REPORT_STUBBED:
                with self.subTest(stage=stage):
                    stub = support.run_report([stage, "001-read-before-stop"], env, cwd=tmp)
                    self.assertEqual(stub.returncode, EXIT_NOT_IMPLEMENTED)
                    self.assertIn("not implemented", stub.stderr)
                    self.assertIn(stage, stub.stderr)
                    opt_first = support.run_report([stage, "--dry-run", "001-read-before-stop"], env, cwd=tmp)
                    self.assertEqual(opt_first.returncode, EXIT_NOT_IMPLEMENTED, opt_first.stderr)
                    self.assertIn("not implemented", opt_first.stderr)
            self.assertEqual(support.run_report(["publish"], env, cwd=tmp).returncode, 2)

    def test_freeze_and_confirm_are_not_stubs(self):
        with support.TempDir() as tmp:
            env = support.base_env(tmp)
            for stage in ("freeze", "confirm"):
                with self.subTest(stage=stage):
                    res = support.run_report([stage, "001-read-before-stop", "--dry-run"], env,
                                             cwd=tmp)
                    self.assertEqual(res.returncode, 2, res.stderr)  # unknown option: usage error
                    res = support.run_report([stage], env, cwd=tmp)
                    self.assertEqual(res.returncode, 2, res.stderr)
                    res = support.run_report([stage, "001-read-before-stop"], env, cwd=tmp)
                    self.assertEqual(res.returncode, 1, res.stderr)  # not a git repository
                    self.assertIn("refused", res.stderr)
                    self.assertNotIn("not implemented", res.stderr)

    def test_confirm_refuses_a_non_positive_timeout(self):
        # As rig run-arm does: a zero or negative limit would kill every
        # confirmation run at once and give each slot up after 3 paid attempts.
        with support.TempDir() as tmp:
            env = support.base_env(tmp)
            for opt in ("--timeout", "--stall-seconds"):
                for value in ("0", "-5", "nan", "soon"):
                    with self.subTest(opt=opt, value=value):
                        res = support.run_report(["confirm", "001-read-before-stop", opt, value],
                                                 env, cwd=tmp)
                        self.assertEqual(res.returncode, 2, res.stderr)  # usage error
                        self.assertIn(opt, res.stderr)

    def test_reporter_is_named_as_fixed_by_19(self):
        self.assertTrue((support.REPO_ROOT / "scripts" / "experiment_report.py").is_file())


if __name__ == "__main__":
    unittest.main()
