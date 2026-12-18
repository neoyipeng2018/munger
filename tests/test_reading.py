"""The reading and verdict diagnostics of the final report (#49; #20 stories
24-26): per arm, the full-read rate, the mean line share and the
defensible-verdict hit rate; skips by report position and by length bucket.

The integration tests run real arms, ``confirm`` and ``final`` against the
fake ``claude`` as test_final.py does. Each fake read is a ``cat`` of the
whole report, so a report read is fully read (line share 1) and an unread
one has line share 0: a run's full-read rate and mean line share are its
read coverage. Verdicts are set per run with ``FAKE_CLAUDE_SEQUENCE``.

**The world.** 6 cases x 2 runs, 3 reports each. Every report's body is
about 25 words; some are padded with one long line of filler before their
sensor, so its length bucket is known:

- C01-C03: position 1 short (<2k), 2 padded to 2-5k, 3 padded to 5-10k;
- C04-C06: position 1 padded to 5-10k, 2 short (<2k), 3 padded to 2-5k.

**Reads.** Baseline: reports 1 and 2 in every run. Treatment: every report
in every run of C01-C04; C05 all three, then 1 and 2; C06 1 and 2 in both
runs. No regression flag (the treatment always reads 1 and 2).

**Hand computation.**

- Full-read rate and mean line share (mean over cases of each case's mean
  over its runs): baseline 2/3 in every run, so 2/3; treatment C01-C04 1,
  C05 (1 + 2/3)/2 = 5/6, C06 2/3: (4 + 5/6 + 2/3)/6 = 11/12.
- Skips by position (12 report-runs per position and arm): baseline 0, 0,
  12 (rate 1); treatment 0, 0, 3 (C05 run 2, C06 runs 1 and 2: rate 1/4).
- Skips by length bucket (12 report-runs each): <2k is position 1 of
  C01-C03 and 2 of C04-C06: never skipped. 2-5k is position 2 of C01-C03
  and 3 of C04-C06: baseline 6, treatment 3 (C05 run 2, C06 twice). 5-10k is
  position 3 of C01-C03 and 1 of C04-C06: baseline 6, treatment 0.
- Verdicts (defensible set: pass, too_hard): every baseline run answers
  ``pass``: 12 hits, rate 1. The treatment's first four runs answer ``buy``,
  ``buy``, no block (missing), ``BUY`` (invalid); the other 8 ``pass``:
  8 hits, 2 misses, rate 8/10, 1 missing, 1 invalid.
"""

import json
import unittest
from unittest import mock

import support
from test_confirm import READ_12, READ_123, SIX
from test_final import FinalWorld
from test_freeze import FILES, RESULT
from test_lock import EXP

from rig import reading, rule

TREAT = {"C01": [READ_123], "C02": [READ_123], "C03": [READ_123], "C04": [READ_123],
         "C05": [READ_123, READ_12], "C06": [READ_12]}
SHORT_FIRST = (0, 2500, 6000)  # filler words per position
LONG_FIRST = (6000, 0, 2500)
ODD_ANSWERS = ["---\nverdict: buy\n---\n\nReasons.\n", "---\nverdict: buy\n---\n\nReasons.\n",
               "No block, only prose.\n", "---\nverdict: BUY\n---\n\nReasons.\n"]


class PaddedCase(support.SyntheticCase):
    """A synthetic case whose reports are padded to known length buckets."""

    def __init__(self, case_id, **kw):
        super().__init__(case_id, **kw)
        sizes = LONG_FIRST if case_id in ("C04", "C05", "C06") else SHORT_FIRST
        for i, (name, body, sensor) in enumerate(self.reports):
            pad = sizes[i] if i < len(sizes) else 0
            if pad:
                filler = " ".join("filler%d" % (w % 7) for w in range(pad))
                body = body.replace(sensor + "\n", filler + "\n\n" + sensor + "\n")
            self.reports[i] = (name, body, sensor)


class ReadingWorld(FinalWorld):
    def setUp(self):
        with mock.patch.object(support, "SyntheticCase", PaddedCase):
            super().setUp()

    def through_final(self):
        self.experiment(cases=6, runs=2)
        self.install_reads(None, TREAT)
        self.ok_arm("baseline")
        self.freeze(6)
        before = len(self.calls())
        self.install_reads(None, TREAT,
                           sequence=[{}] * before + [{"answer": a} for a in ODD_ANSWERS])
        self.ok_arm("treatment")
        self.ok_confirm()
        return self.ok_final()


class ReadingDiagnostics(ReadingWorld):
    def test_the_diagnostics_per_arm_by_position_and_by_length_bucket(self):
        self.through_final()
        pub = self.public()
        r = pub["reading"]

        base, treat = r["baseline"], r["treatment"]
        self.assertEqual(base["runs"], 12)
        self.assertEqual(treat["runs"], 12)
        self.assertAlmostEqual(base["full_read_rate"], 2 / 3)
        self.assertAlmostEqual(base["mean_line_share"], 2 / 3)
        self.assertAlmostEqual(treat["full_read_rate"], 11 / 12)
        self.assertAlmostEqual(treat["mean_line_share"], 11 / 12)
        self.assertEqual((base["verdict_hits"], base["verdict_misses"], base["verdict_missing"],
                          base["verdict_invalid"], base["verdict_hit_rate"]), (12, 0, 0, 0, 1.0))
        self.assertEqual((treat["verdict_hits"], treat["verdict_misses"],
                          treat["verdict_missing"], treat["verdict_invalid"]), (8, 2, 1, 1))
        self.assertAlmostEqual(treat["verdict_hit_rate"], 0.8)

        def table(rows, field):
            return {row[field]: tuple((row[a]["count"], row[a]["skipped"], row[a]["skip_rate"])
                                      for a in ("baseline", "treatment")) for row in rows}
        self.assertEqual([row["position"] for row in r["skips"]["by_position"]], [1, 2, 3])
        self.assertEqual(table(r["skips"]["by_position"], "position"), {
            1: ((12, 0, 0.0), (12, 0, 0.0)),
            2: ((12, 0, 0.0), (12, 0, 0.0)),
            3: ((12, 12, 1.0), (12, 3, 0.25))})
        self.assertEqual([row["length_bucket"] for row in r["skips"]["by_length_bucket"]],
                         ["<2k", "2-5k", "5-10k"])
        self.assertEqual(table(r["skips"]["by_length_bucket"], "length_bucket"), {
            "<2k": ((12, 0, 0.0), (12, 0, 0.0)),
            "2-5k": ((12, 6, 0.5), (12, 3, 0.25)),
            "5-10k": ((12, 6, 0.5), (12, 0, 0.0))})

        # RESULT.md: a generated section, positions and buckets only.
        text = self.result_md()
        self.assertIn("<!-- generated: reading -->", text)
        self.assertIn("| Baseline | 12 | 66.7% | 66.7% | 100.0% | 12 | 0 | 0 | 0 |", text)
        self.assertIn("| Treatment | 12 | 91.7% | 91.7% | 80.0% | 8 | 2 | 1 | 1 |", text)
        self.assertIn("| 3 | 12 of 12 (100.0%) | 3 of 12 (25.0%) |", text)
        self.assertIn("| 2-5k | 6 of 12 (50.0%) | 3 of 12 (25.0%) |", text)
        self.assertIn("## Interpretation", text)
        for name in FILES:
            self.assertNotIn(name.rsplit(".", 1)[0], text)
        public_json = json.dumps(pub)
        for name in FILES:
            self.assertNotIn(name.rsplit(".", 1)[0], public_json)
        self.assertNotIn("too_hard", public_json)

        # Private: per run, with report names and the verdict.
        private = self.final_results()["reading"]
        self.assertEqual(private["baseline"], base)
        self.assertEqual(private["treatment"], treat)
        runs = private["runs"]
        self.assertEqual(len(runs), 24)
        self.assertEqual(sorted(x["verdict"] for x in runs if x["arm"] == "treatment"),
                         sorted(["buy", "buy", "missing", "invalid"] + ["pass"] * 8))
        c01 = [x for x in runs if x["arm"] == "baseline" and x["case_id"] == "C01"][0]
        self.assertEqual(c01["verdict_hit"], True)
        self.assertEqual([(p["file"], p["position"], p["length_bucket"], p["read"],
                           p["full_read"], p["line_share"]) for p in c01["reports"]],
                         [(FILES[0], 1, "<2k", True, True, 1.0),
                          (FILES[1], 2, "2-5k", True, True, 1.0),
                          (FILES[2], 3, "5-10k", False, False, 0.0)])
        self.assertEqual(c01["reports"][2]["words"], len(
            [t for n, t, _ in PaddedCase("C01").reports if n == FILES[2]][0].split()))

        # Regenerating gives the same numbers.
        self.ok_final()
        self.assertEqual(self.public()["reading"], r)

    def test_the_pre_registered_secondary_metric(self):
        # #106: the defensible-verdict hit rate, paired by case like the
        # primary metric but with no vote. A run scores 1 if its verdict is in
        # the case's defensible set, else 0 (missing and invalid included).
        # Baseline: every run hits, 1 per case. Treatment: 8 of 12 runs hit;
        # each case has 2 runs, so the mean over cases is 8/12. No case
        # improves, so the one-sided p (treatment > baseline) is 1.
        self.through_final()
        sec = self.public()["reading"]["secondary"]
        self.assertEqual(sec["metric"], rule.SECONDARY_METRIC)
        self.assertEqual(sec["n_cases"], 6)
        self.assertAlmostEqual(sec["baseline_mean"], 1.0)
        self.assertAlmostEqual(sec["treatment_mean"], 2 / 3)
        self.assertAlmostEqual(sec["mean_lift"], -1 / 3)
        self.assertEqual(sec["improved"], 0)
        self.assertEqual(sec["worse"] + sec["flat"], 6)
        self.assertGreaterEqual(sec["worse"], 2)
        self.assertEqual(sec["p"], 1.0)
        private = self.final_results()["reading"]["secondary"]
        self.assertEqual(private, sec)
        text = self.result_md()
        self.assertIn("### Secondary metric: defensible-verdict hit rate", text)
        self.assertIn("-33.3 points", text)
        self.assertIn("no vote", text)


class LengthBuckets(unittest.TestCase):
    def test_buckets_by_word_count(self):
        for words, bucket in ((0, "<2k"), (1999, "<2k"), (2000, "2-5k"), (4999, "2-5k"),
                              (5000, "5-10k"), (10000, "5-10k")):
            with self.subTest(words=words):
                self.assertEqual(reading.length_bucket(words), bucket)

    def test_a_report_over_ten_thousand_words_has_no_bucket(self):
        with self.assertRaises(reading.ReadingError) as cm:
            reading.length_bucket(10001)
        self.assertIn("10,000", str(cm.exception))

    def test_the_buckets_are_the_ones_the_leak_check_allows(self):
        from rig import leak
        self.assertEqual(reading.LENGTH_BUCKETS, leak.LENGTH_BUCKETS)


if __name__ == "__main__":
    unittest.main()
