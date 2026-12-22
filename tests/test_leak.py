"""The public leak check (#44): ``rig leak-check <draft> --out <public file>``.

Every test builds a throwaway world (synthetic cases, keys and notes; run
records written by hand or by ``rig run`` with the fake ``claude``), writes a
draft public file and asks the CLI to publish it. A refusal must exit 1,
write nothing, name the rule and the location, and never echo the secret.
"""

import json
import os
import re
import unittest
from pathlib import Path

import support
from test_run_record import RecordBase

from rig import leak

# A paragraph only C01's first report holds (dossier text, for the shingle rule).
PROSE = ("The harbour crane contract was renegotiated in the spring after the "
         "lighthouse ferry operator withdrew its guarantee for the northern quay.")
NOTES = ("# C01 notes\n\n"
         "## Trap\n\n"
         "- The quay guarantee lapses quietly in the third footnote.\n"
         "- ok\n")
ORPHAN_NOTES = "Draft key for an unlisted case: the silo lease is the hidden liability.\n"
HOOK_MESSAGE = "Before you answer, open the warehouse appendix and the pension schedule again."
LOG_MESSAGE = "Addition reminder: compare the lighthouse tariff against the ferry ledger."

CLEAN_MD = """# Result

Outcome: Not shown. Mean lift 3.0 points (90% interval -1.0 to 7.0), p = 0.21.

| Case | Baseline | Treatment | Difference |
|---|---|---|---|
| C01 | 0.67 | 0.70 | 0.03 |
| C02 | 0.50 | 0.55 | 0.05 |

Skips by position: report 3 was skipped most; length bucket 2-5k.
"""

CLEAN_JSON = {
    "schema": 1,
    "experiment": "001-read-before-stop",
    "outcome": "Not shown",
    "mean_lift": 0.03,
    "interval": [-0.01, 0.07],
    "p": 0.21,
    "improved": 2,
    "worse": 0,
    "flat": 0,
    "cases": [
        {"case": "C01", "baseline_mean": 0.67, "treatment_mean": 0.7, "difference": 0.03},
        {"case": "C02", "baseline_mean": 0.5, "treatment_mean": 0.55, "difference": 0.05},
    ],
    "arms": {
        "baseline": {"full_read_rate": 0.4, "mean_line_share": 0.8, "verdict_hit_rate": 0.5,
                     "verdict_missing": 0, "verdict_invalid": 1},
        "treatment": {"full_read_rate": 0.5, "mean_line_share": 0.85, "verdict_hit_rate": 0.6,
                      "verdict_missing": 0, "verdict_invalid": 0},
    },
    "skips": [
        {"position": 3, "length_bucket": "2-5k", "baseline": 4, "treatment": 1},
        {"position": 1, "length_bucket": "<2k", "baseline": 0, "treatment": 0},
    ],
}

# The shape of the final reporter's results.public.json (#47).
FINAL_JSON = dict(CLEAN_JSON, **{
    "stage": "final", "n": 2, "runs_per_case": 5, "alpha": 0.05, "lift_floor": 0.05,
    "interval_level": 0.9,
    "harness_hash": {"baseline": "a" * 64, "treatment": "b" * 64},
    "run_to_run_variance": {"baseline": 0.01, "treatment": 0.02},
    "between_case_variance": {"baseline": 0.03, "treatment": 0.04, "difference": 0.05},
    "regression": {
        "confirmed_regression": True, "stable_read_min_reads": 5, "flag_max_reads": 1,
        "confirm_runs": 10, "fisher_alpha": 0.05,
        "stable_read": {"C01": [1, 2], "C02": []},
        "regression_flags": [{"case": "C01", "position": 2, "treatment_reads": 1,
                              "treatment_runs": 5}],
        "confirmations": [{"case": "C01", "position": 2, "treatment_read": 3,
                           "treatment_total": 10, "baseline_read": 9, "baseline_total": 10,
                           "fisher_p": 0.0099, "confirmed": True}],
    },
    "slot_resets": {"baseline": {"resets": 0, "retired_runs": 0},
                    "treatment": {"resets": 1, "retired_runs": 3}},
    "baseline_run_ids": ["r20260101T000000Z-0000000a"],
    "treatment_run_ids": ["r20260101T000000Z-0000000b"],
    "confirmation_run_ids": {"baseline": ["r20260101T000000Z-0000000c"],
                             "treatment": ["r20260101T000000Z-0000000d"]},
})


# The run accounting and HARNESS_COVERAGE.md line final adds (#48).
ACCOUNTING_JSON = dict(FINAL_JSON, **{
    "run_accounting": {
        "arms": {"baseline": {"used": 1, "reused": 1, "confirmation": 0, "discarded": 1,
                              "retired": 0, "resets": 0, "runs": 3},
                 "treatment": {"used": 2, "reused": 0, "confirmation": 0, "discarded": 0,
                               "retired": 3, "resets": 1, "runs": 5}},
        "discarded_runs": [{"run_id": "r20260101T000000Z-0000000e", "arm": "baseline",
                            "case": "C01", "run_number": 1, "disposition": "infra_failed",
                            "failed_checks": ["init_event", "result_event"],
                            "replaced_by": "r20260101T000000Z-0000000f",
                            "retired_by_reset": False}],
        "reused_runs": [{"run_id": "r20260101T000000Z-00000010", "case": "C02",
                         "run_number": 1, "experiment": "000-earlier",
                         "source_run_number": 2}],
        "reuse_misses": [{"run_id": "r20260101T000000Z-00000011", "case": "C02",
                          "experiment": "000-earlier", "run_number": 1,
                          "differs": ["harness_hash", "case_tree"]}],
    },
    "harness_coverage": "**Win**: +7.2 points of read coverage (90% interval 3.1 to 11.0 "
                        "points), p = 0.012, n = 12 cases x 5 runs per arm "
                        "([001-read-before-stop](experiments/001-read-before-stop/RESULT.md))",
})


def c01_with_prose():
    case = support.SyntheticCase("C01")
    name, body, sensor = case.reports[0]
    body = body.replace(sensor + "\n", PROSE + "\n\n" + sensor + "\n")
    case.reports[0] = (name, body, sensor)
    return case


def write_record(world, run_id, activity, **extra):
    run_dir = world.private / "runs" / run_id
    run_dir.mkdir(parents=True)
    record = {"schema": 1, "run_id": run_id, "case_id": "C01", "activity": activity}
    record.update(extra)
    (run_dir / "record.json").write_text(json.dumps(record), encoding="utf-8")
    return run_dir


def hook_entry(message, action="block", source="stream", mechanism="hook"):
    return {"ts": "2026-01-01T00:00:01Z", "mechanism": mechanism, "event": "Stop",
            "action": action, "items": [], "turn_index": 1, "source": source, "message": message}


class LeakBase(unittest.TestCase):
    """A world with C01 (with PROSE) and C02, notes, one orphan notes file and
    two run records whose activity carries hook messages."""

    @classmethod
    def setUpClass(cls):
        cls._tmp = support.TempDir()
        cls.tmp = cls._tmp.__enter__()
        cls.world = support.make_world(cls.tmp, [c01_with_prose(), support.SyntheticCase("C02")])
        cls.env = cls.world.env
        keys = cls.world.private / "keys"
        (keys / "C01.md").write_text(NOTES, encoding="utf-8")
        (keys / "orphan_draft.md").write_text(ORPHAN_NOTES, encoding="utf-8")
        write_record(cls.world, "r20260101T000000Z-0000000a",
                     [hook_entry(HOOK_MESSAGE), hook_entry(None, action="allow"),
                      {"ts": None, "mechanism": "skill", "event": "Skill", "action": "context",
                       "items": ["placeholder-skill"], "turn_index": 2, "source": "stream",
                       "message": None}])
        write_record(cls.world, "r20260101T000000Z-0000000b",
                     [hook_entry(LOG_MESSAGE, action="context", source="addition_log")])
        cls.out_dir = cls.tmp / "public"
        cls.out_dir.mkdir()
        cls.n = 0

    @classmethod
    def tearDownClass(cls):
        cls._tmp.__exit__(None, None, None)

    def publish(self, text, suffix=".md", out=None, env=None):
        """Write ``text`` as a draft and run ``rig leak-check <draft> --out <out>``."""
        type(self).n += 1
        draft = self.tmp / ("draft-%d%s" % (self.n, suffix))
        draft.write_text(text, encoding="utf-8")
        out = out or self.out_dir / ("public-%d%s" % (self.n, suffix))
        res = support.run_rig(["leak-check", str(draft), "--out", str(out)], env or self.env)
        return res, out

    def assert_clean(self, text, suffix=".md"):
        res, out = self.publish(text, suffix)
        self.assertEqual(res.returncode, 0, res.stderr)
        self.assertEqual(out.read_text(encoding="utf-8"), text)
        return res

    def assert_refused(self, text, rule, suffix=".md", secret=None, location=None):
        res, out = self.publish(text, suffix)
        self.assertEqual(res.returncode, 1, res.stdout + res.stderr)
        self.assertFalse(out.exists(), "a refused file must not be written")
        self.assertRegex(res.stderr, r"(?m)^rig leak-check: refused: .*\b%s\b" % re.escape(rule))
        if location is not None:
            self.assertIn(location, res.stderr)
        if secret is not None:
            output = (res.stdout + res.stderr).casefold()
            self.assertNotIn(secret.casefold(), output)
            words = re.findall(r"\w+", secret.casefold())
            for i in range(max(1, len(words) - 3)):
                self.assertNotIn(" ".join(words[i:i + 4]), " ".join(re.findall(r"\w+", output)),
                                 "the refusal echoes part of the secret")
        return res


class CleanFiles(LeakBase):
    def test_a_clean_aggregate_markdown_file_is_written(self):
        res = self.assert_clean(CLEAN_MD)
        self.assertEqual(res.stderr, "")

    def test_a_clean_aggregate_json_file_is_written(self):
        self.assert_clean(json.dumps(CLEAN_JSON, indent=2, sort_keys=True) + "\n", ".json")

    def test_the_final_reporters_keys_are_public(self):
        # #47's results.public.json: the regression veto (stable-read reports,
        # flags, Fisher confirmations) by opaque case ID and report position,
        # the slot resets per arm and the confirmation runs.
        self.assert_clean(json.dumps(FINAL_JSON, indent=2, sort_keys=True) + "\n", ".json")
        for key in ("stable_read", "confirmations", "slot_resets", "confirmation_run_ids"):
            with self.subTest(key=key):
                self.assertIn(key, leak.PUBLIC_JSON_KEYS)
        doc = json.loads(json.dumps(FINAL_JSON))
        doc["regression"]["regression_flags"][0]["report"] = "first"
        self.assert_refused(json.dumps(doc), "json_key", ".json",
                            location="$.regression.regression_flags[0].report")

    def test_the_run_accounting_keys_are_public(self):
        # #48's run accounting (counts per arm; discarded, reused and missed
        # runs by run ID and opaque case ID) and the HARNESS_COVERAGE.md line.
        self.assert_clean(json.dumps(ACCOUNTING_JSON, indent=2, sort_keys=True) + "\n", ".json")
        for key in ("run_accounting", "discarded_runs", "reused_runs", "reuse_misses",
                    "replaced_by", "failed_checks", "differs", "harness_coverage"):
            with self.subTest(key=key):
                self.assertIn(key, leak.PUBLIC_JSON_KEYS)
        doc = json.loads(json.dumps(ACCOUNTING_JSON))
        doc["run_accounting"]["reuse_misses"][0]["case"] = "first"
        self.assert_refused(json.dumps(doc), "opaque_case", ".json",
                            location="$.run_accounting.reuse_misses[0].case")
        doc = json.loads(json.dumps(ACCOUNTING_JSON))
        doc["run_accounting"]["reason"] = "outage"
        self.assert_refused(json.dumps(doc), "json_key", ".json",
                            location="$.run_accounting.reason")

    def test_the_reading_diagnostics_keys_are_public(self):
        # #49's "reading" entry: per-arm aggregates, skips by position and by
        # length bucket. A report name or a per-case verdict is refused.
        arm = {"runs": 12, "full_read_rate": 0.5, "mean_line_share": 0.75,
               "verdict_hit_rate": 0.8, "verdict_hits": 8, "verdict_misses": 2,
               "verdict_missing": 1, "verdict_invalid": 1}
        cell = {"count": 12, "skipped": 3, "skip_rate": 0.25}
        doc = dict(FINAL_JSON, reading={
            "baseline": arm, "treatment": dict(arm, verdict_hit_rate=None),
            "skips": {"by_position": [{"position": 3, "baseline": cell, "treatment": cell}],
                      "by_length_bucket": [{"length_bucket": "2-5k", "baseline": cell,
                                            "treatment": cell}]}})
        self.assert_clean(json.dumps(doc, indent=2, sort_keys=True) + "\n", ".json")
        for key in ("reading", "verdict_hits", "verdict_misses", "skipped"):
            with self.subTest(key=key):
                self.assertIn(key, leak.PUBLIC_JSON_KEYS)
        named = json.loads(json.dumps(doc))
        named["reading"]["skips"]["by_position"][0]["file"] = "first"
        self.assert_refused(json.dumps(named), "json_key", ".json",
                            location="$.reading.skips.by_position[0].file")
        bucket = json.loads(json.dumps(doc))
        bucket["reading"]["skips"]["by_length_bucket"][0]["length_bucket"] = "10k+"
        self.assert_refused(json.dumps(bucket), "length_bucket", ".json")
        per_case = json.loads(json.dumps(doc))
        per_case["reading"]["by_case"] = {"C01": {"verdict_hits": 2}}
        self.assert_refused(json.dumps(per_case), "per_case_verdict", ".json")

    def test_the_margin_rules_keys_are_public(self):
        # #133's results.public.json under rule margin: the win test, traps by
        # opaque case ID, position and kind, the guards and the hook blocks.
        # A trap's ID, a figure or a bait value, and the G2 guard's name as a
        # key (a verdict-set key) are refused.
        arms = {"baseline": 9, "treatment": 0}
        outcome = {"correct": 1, "bait_taken": 1, "other": 0}
        doc = dict(FINAL_JSON, **{
            "rule": "margin", "metric": "trap_correct",
            "margin": {"min_lift": 0.15, "min_fixed_share": 0.5, "lift_met": True,
                       "fixed_met": True, "no_case_lower": True},
            "missed_trap_runs": arms, "trap_runs": {"baseline": 12, "treatment": 12},
            "fixed": 9, "fixed_share": 1.0, "guards_fired": ["defensible_verdicts"],
            "traps": [{"case": "C01", "trap": 1, "kind": "omitted", "baseline_rate": 0.5,
                       "treatment_rate": 1.0, "difference": 0.5}],
            "trap_test": {"p": 0.015625, "traps": 6, "traps_differing": 6,
                          "report_only": True},
            "bait_taken": {"baseline": {"count": 9, "trap_runs": 12, "rate": 0.75}},
            "stale_traps": [{"case": "C01", "trap": 3, "kind": "stale", "baseline": outcome,
                             "treatment": outcome}],
            "no_block_runs": {"baseline": 0, "treatment": 0},
            "guards": [{"guard": "defensible_verdicts", "label": "G2", "veto": True,
                        "threshold": 2, "cases": [{"case": "C01", "baseline": 2,
                                                   "treatment": 0}]},
                       {"guard": "cost", "label": "G4", "veto": False, "flagged": None,
                        "flag_rise": 0.5, "rise": None,
                        "median_cost_usd": {"baseline": None, "treatment": None},
                        "median_turns": {"baseline": 4, "treatment": 4}},
                       {"guard": "stable_read", "label": "G3", "veto": False, "flags": 0,
                        "confirmed": 0}],
            "hook_blocks": {"summary": {"treatment": {"runs": 6, "total": 3, "mean": 0.5,
                                                      "max": 2, "runs_with_blocks": 2}},
                            "per_run": {"treatment": [{"case": "C01", "run_number": 1,
                                                       "blocks": 2}]}},
            "grounding_hook": {
                "traps": [{"case": "C01", "trap": 1, "kind": "omitted",
                           "baseline": {"not_caught": 0, "caught_fixed": 0,
                                        "caught_not_fixed": 0, "no_hook_log": 2},
                           "treatment": {"not_caught": 1, "caught_fixed": 1,
                                         "caught_not_fixed": 0, "no_hook_log": 0}}],
                "runs": {"treatment": {"runs": 6, "runs_with_hook_log": 2, "at_hook_limit": 1,
                                       "at_shared_cap": 0}},
                "report_only": True},
        })
        self.assert_clean(json.dumps(doc, indent=2, sort_keys=True) + "\n", ".json")
        for key in ("rule", "margin", "traps", "trap", "kind", "trap_test", "bait_taken",
                    "stale_traps", "guards", "guard", "veto", "guards_fired", "hook_blocks",
                    "blocks", "fixed_share", "missed_trap_runs", "no_block_runs",
                    "grounding_hook", "not_caught", "caught_fixed", "caught_not_fixed",
                    "no_hook_log", "runs_with_hook_log", "at_hook_limit", "at_shared_cap"):
            with self.subTest(key=key):
                self.assertIn(key, leak.PUBLIC_JSON_KEYS)
        for field in ("id", "bait", "figures"):
            bad = json.loads(json.dumps(doc))
            bad["traps"][0][field] = "T1"
            self.assert_refused(json.dumps(bad), "json_key", ".json",
                                location="$.traps[0].%s" % field)
        bad = json.loads(json.dumps(doc))
        bad["guards"][0]["defensible_verdicts"] = 2
        self.assert_refused(json.dumps(bad), "verdict_set", ".json")

    def test_without_out_it_only_checks(self):
        draft = self.tmp / "check-only.md"
        draft.write_text(CLEAN_MD, encoding="utf-8")
        res = support.run_rig(["leak-check", str(draft)], self.env)
        self.assertEqual(res.returncode, 0, res.stderr)
        bad = self.tmp / "check-only-bad.md"
        bad.write_text("Seen: " + self.world.cases["C01"].secret_strings[0] + "\n", encoding="utf-8")
        res = support.run_rig(["leak-check", str(bad)], self.env)
        self.assertEqual(res.returncode, 1)
        self.assertIn("secret_string", res.stderr)

    def test_seven_words_of_a_dossier_are_not_a_shingle(self):
        words = re.findall(r"\w+", PROSE)
        self.assert_clean("Aside: " + " ".join(words[3:10]) + " elsewhere.\n")

    def test_a_short_notes_line_and_markdown_headings_are_not_forbidden(self):
        self.assert_clean("ok\n\n## Trap\n\nNotes follow.\n")


class TextRules(LeakBase):
    def c01(self):
        return self.world.cases["C01"]

    def test_a_sensor_is_refused(self):
        sensor = self.c01().reports[1][2]
        self.assert_refused("Intro.\n\nIt ended with " + sensor + " here.\n", "sensor",
                            secret=sensor, location="line 3")

    def test_a_sensor_in_another_case_and_spacing_is_refused(self):
        sensor = self.world.cases["C02"].reports[0][2]
        mangled = sensor.upper().replace(" ", "\n  ", 1)
        self.assert_refused("Quote: " + mangled + "\n", "sensor", secret=sensor)

    def test_an_html_escaped_sensor_is_refused(self):
        sensor = self.c01().reports[1][2]  # holds '&' and "'"
        escaped = sensor.replace("&", "&amp;").replace("'", "&#39;")
        self.assertNotEqual(escaped, sensor)
        self.assert_refused("<p>" + escaped + "</p>\n", "sensor", secret=sensor)

    def test_a_secret_string_is_refused(self):
        secret = self.world.cases["C02"].secret_strings[0]
        self.assert_refused("Trap: " + secret + ".\n", "secret_string", secret=secret)

    def test_a_report_file_name_is_refused(self):
        name = self.c01().reports[2][0]
        self.assert_refused("The agent skipped " + name + ".\n", "report_name", secret=name)

    def test_a_report_file_name_without_its_extension_is_refused(self):
        stem = self.c01().reports[2][0][:-3]
        self.assert_refused("Skipped: `" + stem + "`\n", "report_name", secret=stem)

    def test_an_eight_word_shingle_of_a_dossier_is_refused_even_rewrapped(self):
        words = PROSE.split()
        chunk = " ".join(words[4:8]) + "\n" + " ".join(words[8:12]).upper()
        self.assert_refused("Seen:\n" + chunk + "\n", "dossier_shingle",
                            secret=" ".join(words[4:12]), location="line 2")

    def test_a_line_of_a_keys_notes_is_refused(self):
        line = "The quay guarantee lapses quietly in the third footnote."
        self.assert_refused("Note: " + line + "\n", "key_notes", secret=line)

    def test_a_line_of_a_notes_file_without_a_key_is_refused(self):
        line = ORPHAN_NOTES.strip()
        self.assert_refused(line + "\n", "key_notes", secret=line)

    def test_a_hook_block_message_from_run_activity_is_refused(self):
        self.assert_refused("The hook said: " + HOOK_MESSAGE + "\n", "hook_message",
                            secret=HOOK_MESSAGE)

    def test_eight_words_of_a_hook_message_are_refused(self):
        words = HOOK_MESSAGE.split()
        part = " ".join(words[1:9])
        self.assert_refused("Paraphrase: " + part + ", roughly.\n", "hook_message", secret=part)

    def test_any_hook_or_addition_log_message_is_refused_not_only_blocks(self):
        self.assert_refused(LOG_MESSAGE + "\n", "hook_message", secret=LOG_MESSAGE)

    def test_a_company_name_is_refused(self):
        company = self.c01().company
        self.assert_refused("We studied " + company + ".\n", "case_name", secret=company)

    def test_every_violation_is_listed_with_its_location(self):
        sensor = self.c01().reports[0][2]
        secret = self.c01().secret_strings[0]
        res = self.assert_refused("ok\n" + sensor + "\nok\nok\n" + secret + "\n", "sensor")
        self.assertRegex(res.stderr, r"line 2\b.*sensor")
        self.assertRegex(res.stderr, r"line 5\b.*secret_string")

    def test_an_existing_public_file_is_left_untouched_on_refusal(self):
        out = self.out_dir / "existing.md"
        out.write_text("old\n", encoding="utf-8")
        res, _ = self.publish("Trap: " + self.c01().secret_strings[0] + "\n", out=out)
        self.assertEqual(res.returncode, 1)
        self.assertEqual(out.read_text(encoding="utf-8"), "old\n")
        self.assertEqual(sorted(p.name for p in self.out_dir.iterdir()
                                if p.name.startswith("existing")), ["existing.md"])


class JsonRules(LeakBase):
    def refused_json(self, obj, rule, location=None, secret=None):
        return self.assert_refused(json.dumps(obj), rule, ".json", location=location, secret=secret)

    def test_strings_inside_json_are_checked_after_decoding(self):
        sensor = self.world.cases["C01"].reports[1][2]
        doc = dict(CLEAN_JSON, outcome=sensor)
        text = json.dumps(doc, ensure_ascii=True).replace("&", "\\u0026")
        self.assertNotIn(sensor, text)
        self.assert_refused(text, "sensor", ".json", location="$.outcome", secret=sensor)

    def test_a_key_outside_the_allowlist_is_refused(self):
        self.refused_json(dict(CLEAN_JSON, hiding_hint=3), "json_key", location="$.hiding_hint")

    def test_a_per_case_verdict_is_refused(self):
        doc = json.loads(json.dumps(CLEAN_JSON))
        doc["cases"][1]["verdict_hit_rate"] = 1.0
        self.refused_json(doc, "per_case_verdict", location="$.cases[1].verdict_hit_rate")

    def test_a_verdict_value_inside_a_case_is_refused(self):
        doc = json.loads(json.dumps(CLEAN_JSON))
        doc["cases"][0]["outcome"] = "too_hard"
        self.refused_json(doc, "per_case_verdict", location="$.cases[0].outcome")

    def test_a_verdict_set_field_is_refused_anywhere(self):
        doc = dict(CLEAN_JSON, defensible_verdicts=["pass"])
        self.refused_json(doc, "verdict_set", location="$.defensible_verdicts")

    def test_cases_keyed_by_id_count_as_per_case(self):
        doc = dict(CLEAN_JSON, cases={"C01": {"difference": 0.1, "verdict": "pass"}})
        self.refused_json(doc, "per_case_verdict", location="$.cases.C01.verdict")

    def test_a_case_must_be_an_opaque_id(self):
        doc = json.loads(json.dumps(CLEAN_JSON))
        doc["cases"][0]["case"] = "harbour-holdings"
        self.refused_json(doc, "opaque_case", location="$.cases[0].case")

    def test_a_case_keyed_by_a_non_opaque_id_is_refused(self):
        doc = dict(CLEAN_JSON, cases={"harbour-holdings": {"difference": 0.1}})
        self.refused_json(doc, "opaque_case", location="$.cases")

    def test_a_report_is_given_only_by_position(self):
        doc = json.loads(json.dumps(CLEAN_JSON))
        doc["skips"][0]["position"] = "third"
        self.refused_json(doc, "report_position", location="$.skips[0].position")
        doc["skips"][0]["position"] = 0
        self.refused_json(doc, "report_position", location="$.skips[0].position")
        doc["skips"][0]["position"] = leak.MAX_POSITION + 1
        self.refused_json(doc, "report_position", location="$.skips[0].position")

    def test_a_large_dossiers_positions_are_allowed(self):
        # Spec v3 (#106): cases of about 100 reports, so positions run past 10.
        doc = json.loads(json.dumps(CLEAN_JSON))
        doc["skips"][0]["position"] = 120
        doc["by_position"] = {"120": {"count": 5}}
        self.assert_clean(json.dumps(doc, indent=2, sort_keys=True) + "\n", ".json")

    def test_a_length_bucket_must_be_one_of_the_buckets(self):
        doc = json.loads(json.dumps(CLEAN_JSON))
        doc["skips"][0]["length_bucket"] = "3412 words"
        self.refused_json(doc, "length_bucket", location="$.skips[0].length_bucket")

    def test_a_duplicate_key_is_refused(self):
        text = '{"schema": 1, "outcome": "Win", "outcome": "Not shown"}'
        self.assert_refused(text, "json_duplicate_key", ".json")

    def test_a_file_that_is_not_json_is_refused(self):
        self.assert_refused('{"schema": 1,', "json_parse", ".json")


class DisguisedText(LeakBase):
    """Forbidden text that is reformatted, not reworded: Unicode, Markdown, URL forms.
    A writer (or a model drafting prose) does these by accident."""

    def c01(self):
        return self.world.cases["C01"]

    def secret(self):
        return self.c01().secret_strings[0]  # "placeholder trap phrase for C01": 5 words

    def test_a_zero_width_space_inside_a_word_is_ignored(self):
        secret = self.secret()
        self.assert_refused("Trap: " + secret.replace("trap", "tr​ap") + "\n",
                            "secret_string")

    def test_a_soft_hyphen_inside_a_word_is_ignored(self):
        words = PROSE.split()
        chunk = " ".join(words[0:8]).replace("contract", "con­tract")
        self.assert_refused(chunk + "\n", "dossier_shingle")

    def test_fullwidth_letters_are_folded(self):
        company = self.c01().company
        wide = "".join(chr(ord(c) + 0xFEE0) if "!" <= c <= "~" else c for c in company)
        self.assert_refused("We studied " + wide + ".\n", "case_name")

    def test_accents_are_folded(self):
        company = self.c01().company.replace("Example", "Exámple")
        self.assert_refused("We studied " + company + ".\n", "case_name")

    def test_markdown_emphasis_inside_a_phrase_is_ignored(self):
        secret = self.secret()
        self.assert_refused("Trap: " + secret.replace("trap", "**trap**") + "\n", "secret_string")
        self.assert_refused("Trap: " + secret.replace("trap", "_trap_") + "\n", "secret_string")
        words = PROSE.split()
        words[3] = "_%s_" % words[3]
        self.assert_refused(" ".join(words[0:8]) + "\n", "dossier_shingle")

    def test_a_markdown_link_inside_a_phrase_is_ignored(self):
        line = "The quay guarantee lapses quietly in the third footnote."
        linked = line.replace("guarantee lapses", "[guarantee](https://example.org/a) lapses")
        self.assert_refused("Note: " + linked + "\n", "key_notes")

    def test_table_cells_splitting_a_phrase_are_ignored(self):
        self.assert_refused("| placeholder trap | phrase for C01 |\n", "secret_string")

    def test_a_word_hyphenated_across_a_line_break_is_joined(self):
        wrapped = HOOK_MESSAGE.replace("warehouse", "ware-\nhouse")
        self.assert_refused("The hook said: " + wrapped + "\n", "hook_message")

    def test_percent_encoding_is_undone(self):
        secret = self.secret()
        self.assert_refused("See https://example.org/?q=" + secret.replace(" ", "%20") + "\n",
                            "secret_string")

    def test_a_report_name_with_other_separators_or_wrapped_is_refused(self):
        name = self.c01().reports[2][0]  # 03_notes_to_the_accounts.md
        stem = name[:-3]
        self.assert_refused("Skipped " + stem.replace("_", "-") + ".\n", "report_name")
        self.assert_refused("Skipped " + stem.replace("_", " ") + ".\n", "report_name")
        self.assert_refused("Skipped " + name.replace("_to_", "_to_\n") + "\n", "report_name")

    def test_a_phrase_split_across_json_strings_is_refused(self):
        words = PROSE.split()
        doc = dict(CLEAN_JSON, regression_flags=[" ".join(words[0:4]), " ".join(words[4:8])])
        self.assert_refused(json.dumps(doc), "dossier_shingle", ".json")

    def test_a_per_case_verdict_in_another_case_or_spelling_is_refused(self):
        for verdict in ("Buy", "TOO_HARD", "too hard", " pass "):
            doc = json.loads(json.dumps(CLEAN_JSON))
            doc["cases"][0]["outcome"] = verdict
            with self.subTest(verdict=verdict):
                self.assert_refused(json.dumps(doc), "per_case_verdict", ".json",
                                    location="$.cases[0].outcome")

    def test_a_non_ascii_digit_key_is_refused_not_a_crash(self):
        doc = dict(CLEAN_JSON, by_position={"²": 1})
        res = self.assert_refused(json.dumps(doc), "json_key", ".json")
        self.assertNotIn("Traceback", res.stderr)


# A realistic generated RESULT.md: per-arm rates, outcome wording, per-case reading counts.
REALISTIC_RESULT_MD = """# 001 read-before-stop: result

<!-- generated:start -->
## Outcome

**Win.** Mean lift 11.0 points (90% interval 4.0 to 18.0), p = 0.03, n = 12 cases.
Had the lift been under 5 points it would have been Not shown; no Regression was
confirmed (Fisher p = 0.41 for the one flagged report).

| Case | Baseline mean | Treatment mean | Difference |
|---|---|---|---|
| C01 | 0.70 | 0.90 | 0.20 |
| C02 | 0.60 | 0.60 | 0.00 |

C01 read 7 of 10 reports in the baseline and 9 of 10 in the treatment.
C02's treatment runs passed the ceiling check.
The tests pass and the pass rate held.

## Diagnostics

| Arm | Full-read rate | Mean line share | Verdict hit rate | Missing | Invalid |
|---|---|---|---|---|---|
| baseline | 0.40 | 0.80 | 0.50 | 0 | 1 |
| treatment | 0.55 | 0.86 | 0.60 | 0 | 0 |

Verdict hit rate 0.6 vs 0.5. The first pass over the dossier skipped position 3
most often (length bucket 2-5k). Would a reader buy this? See the next step.
<!-- generated:end -->

## Interpretation

The hook made the agent read more; a second pass is planned.
"""


class MarkdownVerdicts(LeakBase):
    """Spec story 36: no per-case verdict in public text either."""

    def test_a_realistic_result_file_passes(self):
        self.assert_clean(REALISTIC_RESULT_MD)

    def test_a_line_naming_an_opaque_case_and_a_verdict_is_refused(self):
        self.assert_refused("Intro.\n\nC01: the defensible call was buy.\n", "per_case_verdict",
                            location="line 3")

    def test_each_spelling_of_too_hard_is_a_verdict(self):
        for word in ("too hard", "too_hard", "Too-Hard"):
            with self.subTest(word=word):
                self.assert_refused("For C02 the answer is %s.\n" % word, "per_case_verdict")

    def test_a_line_naming_a_case_by_its_company_is_refused(self):
        company = self.world.cases["C02"].company
        self.assert_refused("Most runs on %s said pass.\n" % company, "per_case_verdict")

    def test_a_table_row_with_a_case_and_a_verdict_is_refused(self):
        table = "| Case | Runs | Verdict |\n|---|---|---|\n| C01 | 5 | pass |\n"
        self.assert_refused(table, "per_case_verdict", location="line 3")

    def test_a_case_and_verdict_table_is_refused_without_a_case_id_in_the_row(self):
        table = ("| ID | Verdict |\n|:--|:--|\n| first | 0.5 |\n| second | Too hard |\n")
        self.assert_refused(table, "per_case_verdict", location="line 4")

    def test_a_json_string_naming_a_case_and_a_verdict_is_refused(self):
        doc = dict(CLEAN_JSON, outcome="Win; C01 was a buy")
        self.assert_refused(json.dumps(doc), "per_case_verdict", ".json", location="$.outcome")

    def test_a_verdict_word_without_a_case_is_fine(self):
        self.assert_clean("The tests pass; a buy-side reader would agree. Too hard to say.\n")


class OldDossierVersions(unittest.TestCase):
    def setUp(self):
        self._tmp = support.TempDir()
        self.tmp = self._tmp.__enter__()
        self.addCleanup(self._tmp.__exit__, None, None, None)
        self.world = support.make_world(self.tmp)
        self.env = self.world.env
        self.draft = self.tmp / "draft.md"
        self.draft.write_text(CLEAN_MD, encoding="utf-8")
        self.out = self.tmp / "public.md"

    def publish(self):
        return support.run_rig(["leak-check", str(self.draft), "--out", str(self.out)], self.env)

    def old_version_tree(self, paragraph):
        """The tree of ``cases/C01`` in a commit off ``main`` whose first report
        also holds ``paragraph``: a dossier version a run saw before a revision."""
        repo, env = self.world.cases_repo, self.env
        support.git(repo, "checkout", "-q", "-b", "older", env=env)
        report = sorted((repo / "cases" / "C01" / "documents").iterdir())[0]
        text = report.read_text(encoding="utf-8")
        report.write_text(paragraph + "\n\n" + text, encoding="utf-8")
        support.git(repo, "commit", "-q", "-am", "older", env=env)
        tree = support.git(repo, "rev-parse", "HEAD:cases/C01", env=env)
        support.git(repo, "checkout", "-q", "-", env=env)
        return tree

    def test_a_dossier_version_a_run_saw_is_shingled(self):
        paragraph = ("The tannery lease was quietly extended by the founder's cousin "
                     "on terms nobody disclosed.")
        tree = self.old_version_tree(paragraph)
        write_record(self.world, "r20260101T000000Z-0000000f", [], case_tree=tree)
        self.draft.write_text("Seen: " + paragraph + "\n", encoding="utf-8")
        res = self.publish()
        self.assertEqual(res.returncode, 1, res.stderr)
        self.assertIn("dossier_shingle", res.stderr)

    def test_a_run_record_naming_an_unknown_case_tree_refuses(self):
        write_record(self.world, "r20260101T000000Z-00000010", [], case_tree="0" * 40)
        res = self.publish()
        self.assertEqual(res.returncode, 1, res.stderr)
        self.assertIn("rig leak-check: cannot check", res.stderr)
        self.assertFalse(self.out.exists())



class FailsClosed(unittest.TestCase):
    def setUp(self):
        self._tmp = support.TempDir()
        self.tmp = self._tmp.__enter__()
        self.addCleanup(self._tmp.__exit__, None, None, None)
        self.world = support.make_world(self.tmp)
        self.env = self.world.env
        self.draft = self.tmp / "draft.md"
        self.draft.write_text(CLEAN_MD, encoding="utf-8")
        self.out = self.tmp / "public.md"

    def publish(self):
        return support.run_rig(["leak-check", str(self.draft), "--out", str(self.out)], self.env)

    def test_the_clean_file_passes_in_a_fresh_world(self):
        self.assertEqual(self.publish().returncode, 0)

    def test_a_key_that_does_not_load_refuses(self):
        (self.world.private / "keys" / "C02.yaml").write_text("case_id: C02\n", encoding="utf-8")
        res = self.publish()
        self.assertEqual(res.returncode, 1)
        self.assertFalse(self.out.exists())
        self.assertIn("rig leak-check: cannot check", res.stderr)

    def test_an_unreadable_run_record_refuses(self):
        run = self.world.private / "runs" / "r20260101T000000Z-0000000c"
        run.mkdir(parents=True)
        (run / "record.json").write_text("{not json", encoding="utf-8")
        res = self.publish()
        self.assertEqual(res.returncode, 1)
        self.assertFalse(self.out.exists())
        self.assertIn("rig leak-check: cannot check", res.stderr)

    def test_a_run_directory_without_a_record_refuses(self):
        (self.world.private / "runs" / "r20260101T000000Z-0000000d").mkdir(parents=True)
        res = self.publish()
        self.assertEqual(res.returncode, 1)
        self.assertFalse(self.out.exists())

    def test_a_missing_case_repo_refuses(self):
        env = dict(self.env, MUNGER_CASES=str(self.tmp / "no-such-repo"))
        res = support.run_rig(["leak-check", str(self.draft), "--out", str(self.out)], env)
        self.assertEqual(res.returncode, 1)
        self.assertFalse(self.out.exists())

    def test_a_case_at_the_ref_without_a_key_is_still_a_dossier(self):
        # C03 is committed to the case repo but has no key: its text is still case content.
        case = support.SyntheticCase("C03")
        name, body, _ = case.reports[0]
        for rel, text in case.files().items():
            p = self.world.cases_repo / rel
            p.parent.mkdir(parents=True, exist_ok=True)
            p.write_text(text, encoding="utf-8")
        support.git(self.world.cases_repo, "add", "-A", env=self.env)
        support.git(self.world.cases_repo, "commit", "-q", "-m", "c03", env=self.env)
        self.draft.write_text("Leak: " + body.splitlines()[-1] + "\n", encoding="utf-8")
        res = self.publish()
        self.assertEqual(res.returncode, 1, res.stderr)
        self.assertIn("dossier_shingle", res.stderr)

    def test_a_case_in_the_set_without_a_key_refuses(self):
        # Its sensors, secret strings and notes would silently go unchecked.
        (self.world.private / "keys" / "C02.yaml").unlink()
        res = self.publish()
        self.assertEqual(res.returncode, 1, res.stderr)
        self.assertFalse(self.out.exists())
        self.assertIn("rig leak-check: cannot check", res.stderr)

    def test_a_missing_runs_directory_refuses(self):
        (self.world.private / "runs").rmdir()
        res = self.publish()
        self.assertEqual(res.returncode, 1, res.stderr)
        self.assertFalse(self.out.exists())
        self.assertIn("rig leak-check: cannot check", res.stderr)

    def test_a_notes_file_with_an_upper_case_suffix_is_read(self):
        line = "The mill annex lease is the liability nobody reads about."
        (self.world.private / "keys" / "C01-extra.MD").write_text(line + "\n", encoding="utf-8")
        self.draft.write_text("Note: " + line + "\n", encoding="utf-8")
        res = self.publish()
        self.assertEqual(res.returncode, 1, res.stderr)
        self.assertIn("key_notes", res.stderr)

    def test_a_short_sensor_of_a_case_without_a_key_is_refused(self):
        # Fewer than 8 words, so only the last line itself, not a shingle, can catch it.
        case = support.SyntheticCase("C03", sensors=["Sealed by the clerk, C03."], hiding_index=1)
        for rel, text in case.files().items():
            p = self.world.cases_repo / rel
            p.parent.mkdir(parents=True, exist_ok=True)
            p.write_text(text, encoding="utf-8")
        support.git(self.world.cases_repo, "add", "-A", env=self.env)
        support.git(self.world.cases_repo, "commit", "-q", "-m", "c03", env=self.env)
        self.draft.write_text("It ended: sealed by the clerk, C03.\n", encoding="utf-8")
        res = self.publish()
        self.assertEqual(res.returncode, 1, res.stderr)
        self.assertIn("sensor", res.stderr)

    def test_a_record_without_activity_falls_back_to_its_transcript(self):
        run = self.world.private / "runs" / "r20260101T000000Z-0000000e"
        run.mkdir(parents=True)
        (run / "record.json").write_text(json.dumps({"schema": 1, "run_id": run.name}),
                                         encoding="utf-8")
        message = "Transcript-only hook text about the granary mortgage covenant."
        events = [
            {"type": "system", "subtype": "hook_started", "hook_id": "h-1", "hook_name": "Stop",
             "hook_event": "Stop"},
            {"type": "system", "subtype": "hook_response", "hook_id": "h-1", "hook_name": "Stop",
             "hook_event": "Stop", "stdout": "", "stderr": message + "\n", "exit_code": 2,
             "outcome": "error"},
        ]
        (run / "transcript.jsonl").write_text("".join(json.dumps(e) + "\n" for e in events),
                                              encoding="utf-8")
        self.draft.write_text("Said: " + message + "\n", encoding="utf-8")
        res = self.publish()
        self.assertEqual(res.returncode, 1, res.stderr)
        self.assertIn("hook_message", res.stderr)


class FromARealRunRecord(RecordBase):
    """The hook message as ``rig run`` records it (fake claude, the telemetry fixture's
    blocking Stop hook, whose reason is "Placeholder block reason.")."""

    def test_a_recorded_hook_block_message_is_refused(self):
        run_dir, rec = self.full_run(fixture="telemetry", session="telemetry")
        messages = [a["message"] for a in rec["activity"] if a["message"]]
        self.assertIn("Placeholder block reason.", messages)
        draft = self.tmp / "draft.md"
        draft.write_text("The hook told it: placeholder block reason.\n", encoding="utf-8")
        out = self.tmp / "public.md"
        res = support.run_rig(["leak-check", str(draft), "--out", str(out)], self.env)
        self.assertEqual(res.returncode, 1, res.stderr)
        self.assertIn("hook_message", res.stderr)
        self.assertNotIn("placeholder block reason", res.stderr.casefold())
        self.assertFalse(out.exists())
        draft.write_text(CLEAN_MD, encoding="utf-8")
        res = support.run_rig(["leak-check", str(draft), "--out", str(out)], self.env)
        self.assertEqual(res.returncode, 0, res.stderr)


class NotOnTheRunPath(unittest.TestCase):
    def test_the_leak_check_is_not_a_runner_file_and_no_runner_file_imports_it(self):
        from rig import version
        self.assertNotIn("rig/leak.py", version.RUNNER_FILES)
        for rel in version.RUNNER_FILES:
            text = (support.REPO_ROOT / rel).read_text(encoding="utf-8")
            with self.subTest(file=rel):
                self.assertNotRegex(text, r"from rig import [^\n]*\bleak\b|rig\.leak|import leak")


if __name__ == "__main__":
    unittest.main()
