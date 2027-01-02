"""Root overrides (rig/paths.py), observed through ``python3 -m rig paths``."""

import json
import re
import unittest
from pathlib import Path

import support

VARS = ("MUNGER_PRIVATE", "MUNGER_CASES", "MUNGER_CASES_REF", "MUNGER_EXPORT_ROOT", "MUNGER_CLAUDE_HOME")


def resolved(env, cwd=None):
    res = support.run_rig(["paths"], env, cwd=cwd)
    if res.returncode != 0:
        raise AssertionError(res.stderr)
    return json.loads(res.stdout)


class Roots(unittest.TestCase):
    def setUp(self):
        self._tmp = support.TempDir()
        self.tmp = self._tmp.__enter__()
        self.home = self.tmp / "home"
        self.home.mkdir()
        self.env = support.base_env(self.home)

    def tearDown(self):
        self._tmp.__exit__(None, None, None)

    def test_defaults_when_unset(self):
        # HOME is a temp dir, so "~" defaults resolve inside it; nothing is touched.
        self.assertEqual(resolved(self.env), {
            "MUNGER_PRIVATE": str(self.home / "munger-private"),
            "MUNGER_CASES": str(self.home / "munger-cases"),
            "MUNGER_CASES_REF": "main",
            "MUNGER_EXPORT_ROOT": "/private/tmp/mr",
            "MUNGER_CLAUDE_HOME": str(self.home / ".claude"),
        })

    def test_empty_or_blank_values_mean_default(self):
        env = dict(self.env, **{v: "" for v in VARS})
        env["MUNGER_EXPORT_ROOT"] = "   "
        self.assertEqual(resolved(env), resolved(self.env))

    def test_each_variable_overrides_its_root(self):
        overrides = {
            "MUNGER_PRIVATE": str(self.tmp / "p"),
            "MUNGER_CASES": str(self.tmp / "c"),
            "MUNGER_CASES_REF": "v1.2-cases",
            "MUNGER_EXPORT_ROOT": str(self.tmp / "e"),
            "MUNGER_CLAUDE_HOME": str(self.tmp / "h"),
        }
        for name, value in overrides.items():
            with self.subTest(name=name):
                got = resolved(dict(self.env, **{name: value}))
                self.assertEqual(got[name], value)
                for other in VARS:
                    if other != name:
                        self.assertEqual(got[other], resolved(self.env)[other])

    def test_tilde_relative_and_whitespace_handling(self):
        env = dict(self.env, MUNGER_PRIVATE="~/elsewhere", MUNGER_CASES="rel/cases",
                   MUNGER_EXPORT_ROOT="  %s/e  " % self.tmp, MUNGER_CASES_REF=" abc123 ",
                   PYTHONPATH=str(support.REPO_ROOT))
        got = resolved(env, cwd=self.tmp)
        self.assertEqual(got["MUNGER_PRIVATE"], str(self.home / "elsewhere"))
        self.assertEqual(got["MUNGER_CASES"], str(self.tmp / "rel" / "cases"))
        self.assertEqual(got["MUNGER_EXPORT_ROOT"], str(self.tmp / "e"))
        self.assertEqual(got["MUNGER_CASES_REF"], "abc123")

    def test_world_env_is_isolated(self):
        world = support.make_world(self.tmp / "w")
        got = resolved(world.env)
        for name in VARS:
            if name != "MUNGER_CASES_REF":
                self.assertTrue(got[name].startswith(str(self.tmp)), got[name])


class OneModuleOwnsThePaths(unittest.TestCase):
    """Nothing but rig/paths.py spells a root default or expands '~'."""

    FORBIDDEN = re.compile(
        r"munger-private|munger-cases|/private/tmp/mr|/tmp/mr\b|~/\.claude|expanduser|Path\.home|\$HOME"
        r"|[\"']MUNGER_(PRIVATE|CASES|CASES_REF|EXPORT_ROOT|CLAUDE_HOME)[\"']"
    )

    def offenders(self, rel, text):
        return ["%s:%d: %s" % (rel, no, line.strip())
                for no, line in enumerate(text.splitlines(), 1) if self.FORBIDDEN.search(line)]

    def test_no_other_source_file_hard_codes_a_root(self):
        offenders = []
        sources = list((support.REPO_ROOT / "rig").rglob("*.py")) + list((support.REPO_ROOT / "scripts").rglob("*.py"))
        self.assertTrue(sources)
        for path in sources:
            if path == support.REPO_ROOT / "rig" / "paths.py":
                continue
            offenders += self.offenders(path.relative_to(support.REPO_ROOT), path.read_text(encoding="utf-8"))
        self.assertEqual(offenders, [])

    def test_an_exporter_using_the_paths_helper_passes(self):
        # #25's static harness check gets its strings from rig.paths, so it
        # never has to spell them itself.
        exporter = (
            "from rig import paths\n"
            "def check_harness(files, env=None):\n"
            "    bad = paths.forbidden_harness_strings(env)\n"
            "    return [(f, s) for f, text in files.items() for s in bad if s in text]\n"
        )
        self.assertEqual(self.offenders("rig/export.py", exporter), [])
        self.assertTrue(self.offenders("rig/export.py", 'BAD = ["munger-private", "$HOME"]\n'))


class ExportManifestsDir(unittest.TestCase):
    def test_is_exports_under_the_private_root(self):
        from rig import paths
        env = {"HOME": "/Users/someone", "MUNGER_PRIVATE": "/elsewhere/priv"}
        self.assertEqual(paths.export_manifests_dir(env), Path("/elsewhere/priv/exports"))


class ForbiddenHarnessStrings(unittest.TestCase):
    """What #25's static harness check refuses, owned by rig/paths.py."""

    def test_names_private_home_and_home_path(self):
        from rig import paths
        env = {"HOME": "/Users/someone", "MUNGER_PRIVATE": "/elsewhere/priv"}
        got = paths.forbidden_harness_strings(env)
        for s in ("munger-private", "$HOME", "${HOME}", "~/", "/Users/someone", "/elsewhere/priv"):
            self.assertIn(s, got)
        self.assertEqual(len(got), len(set(got)))

    def test_process_env_is_used_when_no_env_is_given(self):
        # Pure computation: nothing on disk is read or written.
        from rig import paths
        self.assertIn("munger-private", paths.forbidden_harness_strings())


class ExplicitEnvWithoutHome(unittest.TestCase):
    """An explicit env mapping never falls back to the real home directory."""

    def test_raises_when_home_is_missing_or_blank(self):
        from rig import paths
        for env in ({}, {"HOME": ""}, {"HOME": "   "}):
            for fn in (paths.private_root, paths.cases_repo, paths.claude_home, paths.roots,
                       paths.forbidden_harness_strings):
                with self.subTest(env=env, fn=fn.__name__):
                    with self.assertRaises(ValueError) as ctx:
                        fn(env)
                    self.assertIn("HOME", str(ctx.exception))

    def test_works_with_home_set(self):
        from rig import paths
        self.assertEqual(str(paths.private_root({"HOME": "/h"})), "/h/munger-private")
        self.assertEqual(str(paths.export_root({})), "/private/tmp/mr")


class RunFiles(unittest.TestCase):
    def test_moat_run_files_live_in_run_dir(self):
        from rig import paths
        rd = Path("/tmp/run-001")
        self.assertEqual(paths.run_moatmap_file(rd), rd / "moatmap.md")
        self.assertEqual(paths.run_moatchecks_file(rd), rd / "moatchecks.md")


if __name__ == "__main__":
    unittest.main()
