"""Root overrides (rig/paths.py), observed through ``python3 -m rig paths``."""

import json
import re
import unittest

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

    def test_no_other_source_file_hard_codes_a_root(self):
        offenders = []
        sources = list((support.REPO_ROOT / "rig").rglob("*.py")) + list((support.REPO_ROOT / "scripts").rglob("*.py"))
        self.assertTrue(sources)
        for path in sources:
            if path == support.REPO_ROOT / "rig" / "paths.py":
                continue
            for no, line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
                if self.FORBIDDEN.search(line):
                    offenders.append("%s:%d: %s" % (path.relative_to(support.REPO_ROOT), no, line.strip()))
        self.assertEqual(offenders, [])


if __name__ == "__main__":
    unittest.main()
