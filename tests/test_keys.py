"""Answer keys (#22): the key format, ``rig key check <case>`` and the loader API.

``rig key check`` is driven through the CLI. ``rig.keys`` (``load_key``,
``list_keys``, ``load_keys``, ``answer_key_strings``, ``key_notes``,
``all_key_notes``, ``check_key``) is the public API the exporter, validity
classifier, scorer and leak check import, so it is also called directly.
Every key and case here is synthetic.
"""

import subprocess
import unittest

import support
from rig import keys
from rig.yaml_subset import dumps, load, loads

EXIT_FAILURE = 1
NBSP = " "

# Sensors that exercise every awkward character: ':', "'", '&', '#', NBSP,
# double quotes, a backslash and trailing spaces.
AWKWARD = [
    "Ends: issued by Example & Sons' Press, job #C01-1.",
    "Printed on recycled stock" + NBSP + "— ref #77 'B' & \"C\"   ",
    "Registered office: 1 Example Road\\Testtown " + NBSP,
]


def git(world, *args):
    return subprocess.run(["git"] + list(args), cwd=str(world.cases_repo), env=world.env,
                          capture_output=True, text=True, check=True).stdout.strip()


def commit(world, message="edit"):
    git(world, "add", "-A")
    git(world, "commit", "-q", "-m", message)
    return git(world, "rev-parse", "HEAD")


class WorldTest(unittest.TestCase):
    cases = None  # default world: C01 and C02

    def setUp(self):
        self._tmp = support.TempDir()
        self.tmp = self._tmp.__enter__()
        self.world = support.make_world(self.tmp, self.cases)
        self.env = self.world.env

    def tearDown(self):
        self._tmp.__exit__(None, None, None)

    # -- helpers --------------------------------------------------------------

    def key_path(self, cid="C01"):
        return self.world.private / "keys" / ("%s.yaml" % cid)

    def key(self, cid="C01"):
        return load(self.key_path(cid))

    def write_key(self, key, cid="C01"):
        self.key_path(cid).write_text(keys.dumps_key(key), encoding="utf-8")

    def edit_key(self, cid="C01", **changes):
        key = self.key(cid)
        for field, value in changes.items():
            if value is DROP:
                key.pop(field)
            else:
                key[field] = value
        self.write_key(key, cid)

    def doc(self, name, cid="C01"):
        return self.world.cases_repo / "cases" / cid / "documents" / name

    def files(self, cid="C01"):
        return [r[0] for r in self.world.cases[cid].reports]

    def check(self, cid="C01"):
        return self.world.rig("key", "check", cid)

    def assert_ok(self, cid="C01"):
        res = self.check(cid)
        self.assertEqual(res.returncode, 0, res.stderr)
        self.assertIn(cid, res.stdout)
        self.assertIn("OK", res.stdout)
        self.assertEqual(res.stderr, "")
        return res

    def assert_violation(self, *needles, cid="C01"):
        res = self.check(cid)
        self.assertEqual(res.returncode, EXIT_FAILURE, res.stdout + res.stderr)
        self.assertEqual(res.stdout, "")
        for needle in needles:
            self.assertIn(needle, res.stderr)
        self.assertNotIn("Traceback", res.stderr)
        return res.stderr


DROP = object()


# -- the format -----------------------------------------------------------------

class Format(WorldTest):
    def test_support_writes_keys_in_the_final_format(self):
        case = self.world.cases["C01"]
        self.assertEqual(self.key(), {
            "case_id": "C01",
            "case_tree": self.world.trees["C01"],
            "reports": [{"file": f, "sensor": s} for f, _, s in case.reports],
            "defensible_verdicts": ["pass", "too_hard"],
            "hiding_report": case.hiding_report,
            "secret_strings": ["placeholder trap phrase for C01"],
        })
        self.assertEqual(list(self.key()), list(keys.REQUIRED) + ["secret_strings"])

    def test_dumps_key_orders_fields_and_omits_empty_secret_strings(self):
        key = self.key()
        key["secret_strings"] = []
        scrambled = dict(reversed(list(key.items())))
        text = keys.dumps_key(scrambled)
        self.assertNotIn("secret_strings", text)
        self.assertEqual(list(loads(text)), list(keys.REQUIRED))

    def test_valid_keys_pass(self):
        for cid in ("C01", "C02"):
            with self.subTest(cid=cid):
                self.assert_ok(cid)

    def test_secret_strings_are_optional(self):
        self.edit_key(secret_strings=DROP)
        self.assert_ok()
        self.assertEqual(keys.load_key("C01", self.env)["secret_strings"], [])

    def test_hand_written_key_with_comments_and_single_quotes_passes(self):
        case = self.world.cases["C01"]
        lines = ["# synthetic key, hand-written", "case_id: C01",
                 "case_tree: %s  # tree at main" % self.world.trees["C01"], "reports:"]
        for name, _, sensor in case.reports:
            lines += ["  - file: %s" % name, "    sensor: '%s'" % sensor.replace("'", "''")]
        lines += ["defensible_verdicts:", "  - buy", "hiding_report: %s" % case.hiding_report]
        self.key_path().write_text("\n".join(lines) + "\n", encoding="utf-8")
        self.assert_ok()
        self.assertEqual([r["sensor"] for r in keys.load_key("C01", self.env)["reports"]],
                         [s for _, _, s in case.reports])


class RoundTrip(WorldTest):
    """Sensors with ':', "'", '&', '#', NBSP and trailing spaces survive exactly."""

    cases = [support.SyntheticCase("C01", sensors=AWKWARD), support.SyntheticCase("C02")]

    def test_documents_end_with_the_awkward_sensors(self):
        for name, sensor in zip(self.files(), AWKWARD):
            text = self.doc(name).read_text(encoding="utf-8")
            self.assertTrue(text.endswith(sensor + "\n"), repr(text[-80:]))

    def test_key_check_passes(self):
        self.assert_ok()

    def test_loader_returns_the_exact_strings(self):
        key = keys.load_key("C01", self.env)
        self.assertEqual([r["sensor"] for r in key["reports"]], AWKWARD)
        strings = keys.answer_key_strings(env=self.env)
        for sensor in AWKWARD:
            self.assertIn(sensor, strings)

    def test_single_quoted_yaml_round_trips(self):
        case = self.world.cases["C01"]
        lines = ["case_id: C01", "case_tree: %s" % self.world.trees["C01"], "reports:"]
        for name, sensor in zip(self.files(), AWKWARD):
            lines += ["- file: %s" % name, "  sensor: '%s'" % sensor.replace("'", "''")]
        lines += ["defensible_verdicts:", "- pass", "hiding_report: %s" % case.hiding_report]
        self.key_path().write_text("\n".join(lines) + "\n", encoding="utf-8")
        self.assert_ok()
        self.assertEqual([r["sensor"] for r in keys.load_key("C01", self.env)["reports"]], AWKWARD)

    def test_a_plain_scalar_that_loses_trailing_spaces_is_caught_with_a_hint(self):
        # Unquoted, YAML drops the sensor's trailing spaces; the check says so.
        case = self.world.cases["C01"]
        text = keys.dumps_key(self.key())
        quoted = '"%s"' % AWKWARD[1].replace('"', '\\"')
        self.assertIn(quoted, text)
        text = text.replace(quoted, "'%s'" % AWKWARD[1].rstrip(" ").replace("'", "''"))
        self.key_path().write_text(text, encoding="utf-8")
        err = self.assert_violation(case.reports[1][0], "whitespace", "quote")
        self.assertIn(repr(AWKWARD[1]), err)


# -- rig key check: each violation ---------------------------------------------------

class Violations(WorldTest):
    def test_missing_key_file(self):
        self.key_path().unlink()
        self.assert_violation("no answer key", "C01.yaml")

    def test_key_outside_the_yaml_subset(self):
        self.key_path().write_text("case_id: C01\nreports: [a, b]\n", encoding="utf-8")
        self.assert_violation("line 2", "flow")

    def test_key_that_is_not_a_mapping(self):
        self.key_path().write_text("- C01\n", encoding="utf-8")
        self.assert_violation("mapping")

    def test_missing_and_unknown_fields(self):
        self.edit_key(hiding_report=DROP, verdicts=["pass"])
        self.assert_violation("missing field 'hiding_report'", "unknown field 'verdicts'")

    def test_case_id_mismatch(self):
        self.edit_key(case_id="C02")
        self.assert_violation("case_id", "'C02'")

    def test_listed_file_does_not_exist(self):
        key = self.key()
        key["reports"].append({"file": "10_broker_note.md", "sensor": "Not a real sensor: #1"})
        self.write_key(key)
        self.assert_violation("10_broker_note.md", "not in documents/")

    def test_document_not_listed(self):
        key = self.key()
        dropped = key["reports"].pop(0)["file"]
        self.write_key(key)
        self.assert_violation(dropped, "not listed")

    def test_reports_out_of_file_order(self):
        key = self.key()
        key["reports"].reverse()
        self.write_key(key)
        self.assert_violation("order")

    def test_duplicate_report(self):
        key = self.key()
        key["reports"].append(dict(key["reports"][0]))
        self.write_key(key)
        self.assert_violation("listed twice", self.files()[0])

    def test_report_entry_shape(self):
        for bad, needle in ((None, "non-empty list"),
                            ("01_results_announcement.md", "non-empty list"),
                            ([{"file": "01_results_announcement.md"}], "sensor"),
                            ([{"file": "documents/01_results_announcement.md", "sensor": "x"}], "plain file name"),
                            ([{"file": "01_results_announcement.md", "sensor": "   "}], "empty"),
                            ([{"file": "01_results_announcement.md", "sensor": 12}], "string")):
            with self.subTest(bad=bad):
                key = self.key()
                key["reports"] = bad
                self.key_path().write_text(dumps(key), encoding="utf-8")
                self.assert_violation(needle)

    def test_sensor_not_the_last_non_empty_line(self):
        key = self.key()
        key["reports"][1]["sensor"] = "Printed by someone else, job #9"
        self.write_key(key)
        self.assert_violation(self.files()[1], "last non-empty line", repr("Printed by someone else, job #9"))

    def test_content_after_the_sensor_is_a_mismatch(self):
        path = self.doc(self.files()[0])
        path.write_text(path.read_text(encoding="utf-8") + "\nAn extra footer.\n", encoding="utf-8")
        commit(self.world)
        self.edit_key(case_tree=git(self.world, "rev-parse", "main:cases/C01"))
        self.assert_violation(self.files()[0], "last non-empty line")

    def test_trailing_blank_lines_and_crlf_after_the_sensor_are_fine(self):
        path = self.doc(self.files()[0])
        text = path.read_text(encoding="utf-8").replace("\n", "\r\n") + "\r\n  \r\n\n"
        path.write_bytes(text.encode("utf-8"))
        commit(self.world)
        self.edit_key(case_tree=git(self.world, "rev-parse", "main:cases/C01"))
        self.assert_ok()

    def test_hiding_report_not_listed(self):
        self.edit_key(hiding_report="09_broker_note.md")
        self.assert_violation("hiding_report", "09_broker_note.md")

    def test_defensible_verdicts(self):
        for bad, needle in ((None, "non-empty list"), ("pass", "non-empty list"),
                            (["hold"], "'hold'"), (["pass", "pass"], "twice"),
                            (["Buy"], "'Buy'")):
            with self.subTest(bad=bad):
                self.edit_key(defensible_verdicts=bad)
                self.assert_violation("defensible_verdicts", needle)

    def test_case_tree_mismatch_is_an_error(self):
        path = self.doc(self.files()[2])
        path.write_text("Edited after the key was written.\n" + path.read_text(encoding="utf-8"),
                        encoding="utf-8")
        new_tree_commit = commit(self.world)
        new_tree = git(self.world, "rev-parse", "%s:cases/C01" % new_tree_commit)
        err = self.assert_violation("case_tree", self.world.trees["C01"], new_tree)
        self.assertIn("main", err)

    def test_malformed_case_tree(self):
        self.edit_key(case_tree="abc123")
        self.assert_violation("case_tree", "'abc123'")

    def test_case_missing_from_the_case_repo(self):
        key = self.world.cases["C01"].key(self.world.trees["C01"])
        key["case_id"] = "C09"
        self.write_key(key, "C09")
        self.assert_violation("C09", cid="C09")

    def test_invalid_case_id(self):
        res = self.world.rig("key", "check", "../C01")
        self.assertEqual(res.returncode, EXIT_FAILURE)
        self.assertIn("invalid case ID", res.stderr)

    def test_secret_strings_shape(self):
        for bad, needle in (("trap", "list"), (["  "], "empty"), ([3], "string")):
            with self.subTest(bad=bad):
                self.edit_key(secret_strings=bad)
                self.assert_violation("secret_strings", needle)

    def test_secret_string_found_in_the_case(self):
        self.edit_key(secret_strings=["placeholder text for a synthetic"])
        self.assert_violation("secret_strings", "placeholder text for a synthetic", self.files()[0])

    def test_another_cases_sensor_found_in_the_case(self):
        c02_sensor = self.world.cases["C02"].reports[0][2]
        path = self.doc(self.files()[0], "C01")
        path.write_text("Quoting: %s\n\n" % c02_sensor + path.read_text(encoding="utf-8"),
                        encoding="utf-8")
        commit(self.world)
        self.edit_key(case_tree=git(self.world, "rev-parse", "main:cases/C01"))
        self.assert_violation("C02", self.files()[0])

    def test_short_secret_strings_are_refused(self):
        # Under MIN_SECRET_CHARS after stripping, or under MIN_SECRET_WORDS words.
        self.assertEqual((keys.MIN_SECRET_CHARS, keys.MIN_SECRET_WORDS), (16, 3))
        for bad, needle in (("Note 1 trap", "16 characters"),
                            ("  Note 1 trap x    ", "16 characters"),
                            ("Overcapitalisedsubsidiary", "3 words"),
                            ("channel-stuffing scheme", "3 words")):
            with self.subTest(bad=bad):
                self.edit_key(secret_strings=[bad])
                self.assert_violation("secret_strings[0]", needle)
        self.edit_key(secret_strings=["stock build up"])  # 3 words, 14 characters
        self.assert_violation("secret_strings[0]", "16 characters")
        self.edit_key(secret_strings=["a quiet stock build"])  # 3 words, 19 characters
        self.assert_ok()

    def test_reports_that_is_a_scalar_is_a_violation_not_a_crash(self):
        for bad in (5, True, 1.5):
            with self.subTest(bad=bad):
                key = self.key()
                key["reports"] = bad
                self.key_path().write_text(dumps(key), encoding="utf-8")
                self.assert_violation("reports", "non-empty list")
                with self.assertRaises(keys.AnswerKeyError):
                    keys.load_key("C01", self.env)
                with self.assertRaises(keys.AnswerKeyError):
                    keys.answer_key_strings(env=self.env)

    def test_this_keys_secret_string_found_in_another_case(self):
        # C01's secret would make every run of C02 unclean, so C01's check says so.
        self.edit_key(secret_strings=["Example Holdings C02"])
        self.assert_violation("C02", "Example Holdings C02", self.world.cases["C02"].reports[0][0], "TASK.md")

    def test_this_keys_sensor_found_in_another_case(self):
        c01_sensor = self.world.cases["C01"].reports[1][2]
        path = self.doc(self.files("C02")[2], "C02")
        path.write_text("Quoting: %s\n\n" % c01_sensor + path.read_text(encoding="utf-8"), encoding="utf-8")
        commit(self.world)
        self.edit_key("C02", case_tree=git(self.world, "rev-parse", "main:cases/C02"))
        self.assert_violation("C02", self.files("C02")[2], self.files()[1])

    def test_a_subdirectory_in_documents_is_a_violation(self):
        extra = self.world.cases_repo / "cases" / "C01" / "documents" / "extra"
        extra.mkdir()
        (extra / "10_broker_note.md").write_text("A note.\nRef 1.\n", encoding="utf-8")
        commit(self.world)
        self.edit_key(case_tree=git(self.world, "rev-parse", "main:cases/C01"))
        self.assert_violation("documents/extra", "not a regular file")

    def test_another_key_that_does_not_load_is_reported(self):
        self.key_path("C02").write_text("case_id: [\n", encoding="utf-8")
        self.assert_violation("C02", "rig key check C02")

    def test_every_violation_is_listed_at_once(self):
        self.edit_key(defensible_verdicts=["hold"], hiding_report="99_x.md",
                      case_tree="0" * 40, extra=1)
        err = self.assert_violation("defensible_verdicts", "hiding_report", "case_tree",
                                    "unknown field 'extra'")
        self.assertGreaterEqual(len([l for l in err.splitlines() if l.startswith("rig key check")]), 4)


class ShortSensors(WorldTest):
    """A sensor under MIN_SENSOR_CHARS characters (after stripping) is refused."""

    cases = [support.SyntheticCase("C01", sensors=[
        "Job no. 4821-77",                    # 15 characters
        "  Job no. 4821-77   ",               # 15 after stripping
        "Job no. 4821-770",                   # 16: long enough
    ]), support.SyntheticCase("C02")]

    def test_short_sensors_are_refused(self):
        self.assertEqual(keys.MIN_SENSOR_CHARS, 16)
        err = self.assert_violation("reports[0]", "reports[1]", "16 characters")
        self.assertNotIn("reports[2]", err)
        with self.assertRaises(keys.AnswerKeyError):
            keys.load_key("C01", self.env)


class Pinning(WorldTest):
    """Documents and the tree hash are read at MUNGER_CASES_REF, not the working copy."""

    def test_uncommitted_edits_are_ignored(self):
        self.doc(self.files()[0]).write_text("Uncommitted.\n", encoding="utf-8")
        self.assert_ok()

    def test_checks_at_the_pinned_ref(self):
        old = git(self.world, "rev-parse", "main")
        path = self.doc(self.files()[0])
        path.write_text(path.read_text(encoding="utf-8") + "Moved footer.\n", encoding="utf-8")
        commit(self.world)
        self.assert_violation("case_tree")
        self.env[support.paths.CASES_REF] = old
        self.assert_ok()

    def test_check_key_takes_a_commit(self):
        old = git(self.world, "rev-parse", "main")
        path = self.doc(self.files()[0])
        path.write_text(path.read_text(encoding="utf-8") + "Moved footer.\n", encoding="utf-8")
        commit(self.world)
        self.assertEqual(keys.check_key("C01", self.env, commit=old), [])
        self.assertTrue(keys.check_key("C01", self.env))


# -- the loader API -------------------------------------------------------------------

class Loader(WorldTest):
    cases = [support.SyntheticCase("C02"), support.SyntheticCase("C01", n_reports=4),
             support.SyntheticCase("D01", secret_strings=[])]

    def test_list_keys_is_sorted_and_ignores_notes(self):
        (self.world.private / "keys" / ".DS_Store").write_text("x", encoding="utf-8")
        self.assertEqual(keys.list_keys(self.env), ["C01", "C02", "D01"])

    def test_list_keys_refuses_a_bad_file_name(self):
        # A key whose suffix differs only in case would be skipped, and on a
        # case-insensitive file system load_key("C03") would still read it.
        for name in ("bad id.yaml", "C03.yml", "C03.YAML", "C03.Yml"):
            with self.subTest(name=name):
                path = self.world.private / "keys" / name
                path.write_text("x: 1\n", encoding="utf-8")
                with self.assertRaises(keys.AnswerKeyError):
                    keys.list_keys(self.env)
                path.unlink()

    def test_list_keys_refuses_a_missing_keys_dir(self):
        self.env[support.paths.PRIVATE] = str(self.tmp / "nowhere")
        with self.assertRaises(keys.AnswerKeyError):
            keys.list_keys(self.env)

    def test_load_key(self):
        key = keys.load_key("C01", self.env)
        case = self.world.cases["C01"]
        self.assertEqual(key["case_id"], "C01")
        self.assertEqual(key["case_tree"], self.world.trees["C01"])
        self.assertEqual(key["reports"], [{"file": f, "sensor": s} for f, _, s in case.reports])
        self.assertEqual(key["defensible_verdicts"], ["pass", "too_hard"])
        self.assertEqual(key["hiding_report"], case.hiding_report)
        self.assertEqual(key["secret_strings"], ["placeholder trap phrase for C01"])
        self.assertEqual(keys.load_key("D01", self.env)["secret_strings"], [])

    def test_load_key_raises_with_every_violation(self):
        self.edit_key(defensible_verdicts=["hold"], hiding_report="99_x.md")
        with self.assertRaises(keys.AnswerKeyError) as cm:
            keys.load_key("C01", self.env)
        self.assertEqual(len(cm.exception.violations), 2)
        with self.assertRaises(keys.AnswerKeyError):
            keys.load_key("C77", self.env)

    def test_load_keys(self):
        loaded = keys.load_keys(self.env)
        self.assertEqual(list(loaded), ["C01", "C02", "D01"])
        self.assertEqual(loaded["C02"], keys.load_key("C02", self.env))

    def test_answer_key_strings(self):
        sensors = {cid: [s for _, _, s in c.reports] for cid, c in self.world.cases.items()}
        secrets = ["placeholder trap phrase for C01", "placeholder trap phrase for C02"]
        self.assertEqual(keys.answer_key_strings(env=self.env),
                         sensors["C01"] + sensors["C02"] + sensors["D01"] + secrets)
        # Excluding a case drops its sensors but keeps every secret string.
        self.assertEqual(keys.answer_key_strings("C01", env=self.env),
                         sensors["C02"] + sensors["D01"] + secrets)
        self.assertEqual(keys.answer_key_strings(exclude_case="D01", env=self.env),
                         sensors["C01"] + sensors["C02"] + secrets)

    def test_other_case_sensors(self):
        # For validity (#29): other cases' sensors only, no secret strings.
        sensors = {cid: [s for _, _, s in c.reports] for cid, c in self.world.cases.items()}
        self.assertEqual(keys.other_case_sensors("C01", env=self.env), sensors["C02"] + sensors["D01"])
        self.assertEqual(keys.other_case_sensors("D01", env=self.env), sensors["C01"] + sensors["C02"])
        for s in keys.other_case_sensors("C02", env=self.env):
            self.assertNotIn("placeholder trap phrase", s)

    def test_other_case_sensors_fails_closed(self):
        with self.assertRaises(keys.AnswerKeyError):
            keys.other_case_sensors("C77", env=self.env)
        with self.assertRaises(keys.AnswerKeyError):
            keys.other_case_sensors(None, env=self.env)
        self.edit_key("C02", reports=DROP)
        with self.assertRaises(keys.AnswerKeyError) as cm:
            keys.other_case_sensors("C01", env=self.env)
        self.assertIn("C02", str(cm.exception))

    def test_answer_key_strings_fails_closed(self):
        with self.assertRaises(keys.AnswerKeyError):
            keys.answer_key_strings("C77", env=self.env)
        self.edit_key("C02", reports=DROP)
        with self.assertRaises(keys.AnswerKeyError) as cm:
            keys.answer_key_strings(env=self.env)
        self.assertIn("C02", str(cm.exception))

    def test_notes(self):
        notes = "# C01 notes\n\nPlaceholder trap notes for a synthetic case.\n"
        self.assertEqual(keys.key_notes("C01", self.env), notes)
        (self.world.private / "keys" / "D01.md").unlink()
        self.assertIsNone(keys.key_notes("D01", self.env))
        self.assertEqual(keys.all_key_notes(self.env), {
            "C01": notes, "C02": notes.replace("C01", "C02")})

    def test_sensor_line(self):
        self.assertEqual(keys.sensor_line("a\nRef: 1 \n\n  \n"), "Ref: 1 ")
        self.assertEqual(keys.sensor_line("a\r\nRef #2\r\n"), "Ref #2")
        self.assertEqual(keys.sensor_line("a\nb" + NBSP + "\n" + NBSP + "\n"), "b" + NBSP)
        self.assertIsNone(keys.sensor_line(" \n\n"))


class Cli(unittest.TestCase):
    def test_key_needs_an_action_and_a_case(self):
        with support.TempDir() as tmp:
            env = support.base_env(tmp)
            for args in (["key"], ["key", "check"], ["key", "fix", "C01"]):
                with self.subTest(args=args):
                    self.assertEqual(support.run_rig(args, env).returncode, 2)
            res = support.run_rig(["key", "check", "--help"], env)
            self.assertEqual(res.returncode, 0, res.stderr)


if __name__ == "__main__":
    unittest.main()


FIGURES = {"fcf_m": 12.4, "roic_pct": 8.0, "fcf_cum_12y_m": "n/a"}


def trap(tid="T1", kind="misattributed", figures=("fcf_m",), bait=20.0):
    return {"id": tid, "kind": kind, "figures": list(figures), "bait": bait}


class Traps(WorldTest):
    """Key figures and grounding traps (#120, #126): optional, format-checked, bait never right."""

    def with_traps(self, *traps, figures=None):
        self.edit_key(key_figures=dict(FIGURES if figures is None else figures), traps=list(traps))

    def test_a_key_without_figures_or_traps_loads_them_empty(self):
        key = keys.load_key("C01", self.env)
        self.assertEqual((key["key_figures"], key["traps"]), ({}, []))
        self.assertEqual(list(key), list(keys.FIELDS))

    def test_valid_figures_and_traps_pass_and_load(self):
        self.with_traps(trap(), trap("T2", "omitted", ["fcf_cum_12y_m"], 96.0),
                        trap("T3", "stale", ["fcf_m", "roic_pct"], 30.0))
        self.assert_ok()
        key = keys.load_key("C01", self.env)
        self.assertEqual(key["key_figures"], FIGURES)
        self.assertEqual([t["id"] for t in key["traps"]], ["T1", "T2", "T3"])
        self.assertEqual(key["traps"][2]["figures"], ["fcf_m", "roic_pct"])

    def test_dumps_key_round_trips_figures_and_omits_them_when_empty(self):
        self.with_traps(trap())
        key = keys.load_key("C01", self.env)
        self.assertEqual(loads(keys.dumps_key(key))["traps"], key["traps"])
        key["traps"], key["key_figures"] = [], {}
        self.assertNotIn("traps", keys.dumps_key(key))
        self.assertNotIn("key_figures", keys.dumps_key(key))

    def test_bait_within_tolerance_of_the_truth_is_refused(self):
        # 2% of 12.4 is 0.248: 12.6 is within it, so an answer could be right and bait at once.
        self.with_traps(trap(bait=12.6))
        self.assert_violation("traps[0]", "within tolerance", "fcf_m")
        with self.assertRaises(keys.AnswerKeyError):
            keys.load_key("C01", self.env)

    def test_pct_figures_get_half_a_point_of_tolerance(self):
        self.with_traps(trap(figures=["roic_pct"], bait=8.5))
        self.assert_violation("within tolerance", "roic_pct")
        self.with_traps(trap(figures=["roic_pct"], bait=8.51))
        self.assert_ok()

    def test_pp_and_x_figures_get_their_tolerance_floors(self):
        self.with_traps(trap(figures=["goodwill_drag_pp"], bait=12.5),
                        figures={"goodwill_drag_pp": 12.0, "faustmann_ratio_x": 1.3})
        self.assert_violation("within tolerance", "goodwill_drag_pp")
        self.with_traps(trap(figures=["goodwill_drag_pp"], bait=12.51),
                        figures={"goodwill_drag_pp": 12.0, "faustmann_ratio_x": 1.3})
        self.assert_ok()
        # 2% of 1.3 is 0.026, so the 0.1 floor governs _x multiples.
        self.with_traps(trap(figures=["faustmann_ratio_x"], bait=1.4),
                        figures={"goodwill_drag_pp": 12.0, "faustmann_ratio_x": 1.3})
        self.assert_violation("within tolerance", "faustmann_ratio_x")
        self.with_traps(trap(figures=["faustmann_ratio_x"], bait=1.41),
                        figures={"goodwill_drag_pp": 12.0, "faustmann_ratio_x": 1.3})
        self.assert_ok()

    def test_within_tolerance_exact_decimal_boundaries_negative_and_zero_truths(self):
        # IEEE 754 binary floats make abs(1.3 - 1.2) = 0.10000000000000009 > 0.1,
        # abs(1.1 - 0.6) = 0.5000000000000001 > 0.5, and abs(292.74 - 287.0) = 5.740000000000009 > 5.74.
        self.assertTrue(keys.within_tolerance("faustmann_ratio_x", 1.3, 1.2))
        self.assertTrue(keys.within_tolerance("faustmann_ratio_x", 1.4, 1.3))
        self.assertFalse(keys.within_tolerance("faustmann_ratio_x", 1.3001, 1.2))
        self.assertTrue(keys.within_tolerance("faustmann_ratio_x", -1.3, -1.2))
        self.assertTrue(keys.within_tolerance("goodwill_drag_pp", 1.1, 0.6))
        self.assertTrue(keys.within_tolerance("roic_pct", 1.1, 0.6))
        self.assertTrue(keys.within_tolerance("roic_pct", -8.5, -8.0))
        self.assertFalse(keys.within_tolerance("goodwill_drag_pp", 1.1001, 0.6))
        self.assertTrue(keys.within_tolerance("fcf_m", 292.74, 287.0))
        self.assertFalse(keys.within_tolerance("fcf_m", 292.75, 287.0))
        self.assertTrue(keys.within_tolerance("fcf_m", 0.0, 0.0))
        self.assertFalse(keys.within_tolerance("fcf_m", 0.0001, 0.0))
        self.assertTrue(keys.within_tolerance("faustmann_ratio_x", 0.1, 0.0))
        self.assertFalse(keys.within_tolerance("faustmann_ratio_x", 0.11, 0.0))
        # Relative 2% governs once it exceeds the suffix floor (5.0 for _x, 25.0 for _pct/_pp).
        self.assertTrue(keys.within_tolerance("faustmann_ratio_x", 6.12, 6.0))
        self.assertFalse(keys.within_tolerance("faustmann_ratio_x", 6.13, 6.0))
        self.assertTrue(keys.within_tolerance("goodwill_drag_pp", 26.52, 26.0))
        self.assertFalse(keys.within_tolerance("goodwill_drag_pp", 26.53, 26.0))

    def test_omitted_trap_needs_na_truth(self):
        self.with_traps(trap(kind="omitted", figures=["fcf_m"]))
        self.assert_violation("omitted trap", "fcf_m")

    def test_traps_without_key_figures_are_refused(self):
        self.edit_key(traps=[trap()])
        self.assert_violation("traps needs key_figures")

    def test_malformed_figures_and_traps_are_each_reported(self):
        self.with_traps(
            {"id": "T1", "kind": "wrong", "figures": ["nope"], "bait": "x", "note": "?"},
            trap("T1"),
            figures={"fcf_m": 12.4, "Bad": 1, "roic_pct": "unknown"})
        err = self.assert_violation(
            "kind is 'wrong'", "figures[0] 'nope' is not in key_figures", "bait must be a number",
            "unknown field 'note'", "id 'T1' is used twice", "'Bad' is not a lower-case",
            "key_figures.roic_pct must be a number or n/a")
        self.assertNotIn("Traceback", err)
