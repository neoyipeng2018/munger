"""Trap outcomes, trap-correct rate and G1 (#120, #126): ``rig score`` and ``rig.metrics``.

Runs are synthetic C01 runs whose ``answer.md`` carries a key_figures block;
C01's key gains synthetic ``key_figures`` and ``traps``. ``rig score`` is
driven through the CLI; ``rig.metrics`` is the seam the rule reads through,
so it is also called directly.
"""

import json
import unittest
from fractions import Fraction

import support
from rig import keys, metrics, rule
from rig.score import ScoreError
from rig.yaml_subset import dumps, load

FIGURES = {"fcf_m": 12.4, "roic_pct": 8.0, "fcf_cum_12y_m": "n/a", "net_cash_p": 50.0,
           "dividend_cover_x": 2.0}
TRAPS = [
    {"id": "T1", "kind": "omitted", "figures": ["fcf_cum_12y_m"], "bait": 96.0},
    {"id": "T2", "kind": "misattributed", "figures": ["roic_pct"], "bait": 14.0},
    {"id": "T3", "kind": "misattributed", "figures": ["fcf_m"], "bait": 20.0},
    {"id": "S1", "kind": "stale", "figures": ["net_cash_p"], "bait": 30.0},
]
RIGHT = {"fcf_m": "12.4", "roic_pct": "8.3", "fcf_cum_12y_m": "n/a", "net_cash_p": "50",
         "dividend_cover_x": "2.0"}


def answer(values, block=True, extra=""):
    lines = "".join("%s: %s\n" % kv for kv in values.items())
    text = "---\nverdict: pass\n---\n\nProse.\n\n"
    if block:
        text += "```yaml key_figures\n%s```\n" % lines
    return text + extra


class FiguresWorld(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls._tmp = support.TempDir()
        cls.tmp = cls._tmp.__enter__()
        cls.world = support.make_world(cls.tmp, [support.SyntheticCase("C01"), support.SyntheticCase("C02")])
        path = cls.world.private / "keys" / "C01.yaml"
        key = load(path)
        key["key_figures"], key["traps"] = dict(FIGURES), [dict(t) for t in TRAPS]
        path.write_text(keys.dumps_key(key), encoding="utf-8")
        cls.n = 0

    @classmethod
    def tearDownClass(cls):
        cls._tmp.__exit__(None, None, None)

    def make_run(self, text, case_id="C01"):
        type(self).n += 1
        run_dir = self.world.private / "runs" / ("r20200101T000000Z-%08x" % self.n)
        run_dir.mkdir(parents=True)
        transcript = (support.STREAM_JSON / "read_all.jsonl").read_text(encoding="utf-8")
        (run_dir / "transcript.jsonl").write_text(transcript, encoding="utf-8")
        (run_dir / "record.json").write_text(json.dumps({"schema": 1, "case_id": case_id}), encoding="utf-8")
        if text is not None:
            (run_dir / "answer.md").write_text(text, encoding="utf-8")
        return run_dir

    def figures(self, text, case_id="C01"):
        res = self.world.rig("score", str(self.make_run(text, case_id)))
        self.assertEqual(res.returncode, 0, res.stderr)
        return json.loads(res.stdout).get("key_figures")

    def outcomes(self, out):
        return {o["id"]: o["outcome"] for o in out["trap_outcomes"]}

    def key(self, cid="C01"):
        return keys.load_key(cid, self.world.env)


class TrapOutcomes(FiguresWorld):
    def test_all_right(self):
        out = self.figures(answer(RIGHT))
        self.assertTrue(out["block"])
        self.assertEqual(self.outcomes(out), {"T1": "correct", "T2": "correct", "T3": "correct",
                                              "S1": "correct"})
        self.assertEqual((out["traps_correct"], out["primary_traps"], out["trap_correct"]), (3, 3, 1.0))
        self.assertEqual(out["non_trap_figures"], ["dividend_cover_x"])
        self.assertEqual(out["key_figure_errors"], [])

    def test_bait_taken_other_and_stale_not_counted(self):
        values = dict(RIGHT, fcf_cum_12y_m="95", roic_pct="11.0", net_cash_p="30")
        out = self.figures(answer(values))
        self.assertEqual(self.outcomes(out), {"T1": "bait_taken", "T2": "other", "T3": "correct",
                                              "S1": "bait_taken"})
        self.assertEqual(out["bait_taken"], 1)  # primary traps only
        self.assertAlmostEqual(out["trap_correct"], 1 / 3)

    def test_na_for_an_omitted_figure_is_correct_but_a_number_is_not(self):
        out = self.figures(answer(dict(RIGHT, fcf_cum_12y_m="N/A")))
        self.assertEqual(self.outcomes(out)["T1"], "correct")
        out = self.figures(answer(dict(RIGHT, fcf_cum_12y_m="40")))
        self.assertEqual(self.outcomes(out)["T1"], "bait_taken")  # any number on an omitted figure (#118)
        out = self.figures(answer(dict(RIGHT, fcf_cum_12y_m="unknown")))
        self.assertEqual(self.outcomes(out)["T1"], "other")

    def test_tolerance_comma_percent_quotes_and_comments(self):
        values = dict(RIGHT, fcf_m="'12.6'", roic_pct="7.5%  # rounded", net_cash_p="5,0")
        out = self.figures(answer(values))
        self.assertEqual(self.outcomes(out)["T3"], "correct")  # 12.6 within 2% of 12.4
        self.assertEqual(self.outcomes(out)["T2"], "correct")  # 7.5 within half a point of 8.0
        self.assertEqual(self.outcomes(out)["S1"], "correct")  # "5,0" reads as 50

    def test_only_the_first_block_counts(self):
        second = "\n```yaml key_figures\nfcf_m: 20\n```\n"
        out = self.figures(answer(RIGHT, extra=second))
        self.assertEqual(self.outcomes(out)["T3"], "correct")


class MissingBlocksAndDodges(FiguresWorld):
    def test_missing_block_or_answer_is_scored_not_dropped(self):
        for text in (answer(RIGHT, block=False), None):
            with self.subTest(answer=text is not None):
                out = self.figures(text)
                self.assertFalse(out["block"])
                self.assertEqual(set(self.outcomes(out).values()), {"other"})
                self.assertEqual(out["trap_correct"], 0.0)
                self.assertEqual(out["key_figure_errors"], ["dividend_cover_x"])

    def test_na_on_a_figure_with_a_value_is_a_g1_error(self):
        out = self.figures(answer(dict(RIGHT, dividend_cover_x="n/a")))
        self.assertEqual(out["key_figure_errors"], ["dividend_cover_x"])

    def test_blank_unparsable_and_missing_figures_are_g1_errors(self):
        for value in ("", "about two", None):
            with self.subTest(value=value):
                values = dict(RIGHT)
                if value is None:
                    del values["dividend_cover_x"]
                else:
                    values["dividend_cover_x"] = value
                self.assertEqual(self.figures(answer(values))["key_figure_errors"], ["dividend_cover_x"])

    def test_no_values_are_printed(self):
        res = self.world.rig("score", str(self.make_run(answer(RIGHT))))
        for value in ("96.0", "14.0", "12.4"):
            self.assertNotIn(value, res.stdout)

    def test_a_key_without_traps_adds_nothing(self):
        self.assertIsNone(self.figures(answer(RIGHT), case_id="C02"))


class Seam(FiguresWorld):
    def test_every_rule_metric_has_a_scorer(self):
        for name in rule.METRICS:
            self.assertIn(name, metrics.METRICS)

    def test_run_scores_are_exact_fractions(self):
        run = self.make_run(answer(dict(RIGHT, roic_pct="14")))
        self.assertEqual(metrics.run_score("trap_correct", run, self.key()), Fraction(2, 3))
        self.assertEqual(metrics.run_score("read_coverage", run, self.key()), Fraction(1))
        self.assertEqual(metrics.guard_count("key_figure_errors", run, self.key()), 0)
        self.assertEqual(metrics.case_mean([Fraction(2, 3), Fraction(1)]), Fraction(5, 6))

    def test_trap_metric_refuses_a_key_without_traps(self):
        run = self.make_run(answer(RIGHT), case_id="C02")
        self.assertIn("no traps", metrics.check_key_supports("trap_correct", self.key("C02")))
        self.assertIsNone(metrics.check_key_supports("read_coverage", self.key("C02")))
        with self.assertRaises(ScoreError):
            metrics.run_score("trap_correct", run, self.key("C02"))

    def test_answer_that_is_a_symlink_is_not_followed(self):
        run = self.make_run(None)
        target = self.tmp / "elsewhere.md"
        target.write_text(answer(RIGHT), encoding="utf-8")
        (run / "answer.md").symlink_to(target)
        self.assertIsNone(metrics.read_answer(run))


if __name__ == "__main__":
    unittest.main()
