"""Rule ``margin`` in ``freeze``, ``rig lock freeze``, ``confirm`` and ``final``
(#133; #115, #120 §5-§7).

Every test runs real arms (``rig run-arm``) against the fake ``claude``
through the real self-test gate, as test_final.py does. The experiment is
``rig init --metric trap_correct --rule margin`` over 3 cases x 2 runs, each
case's key carrying ``support.give_traps``'s synthetic figures and traps: T1
(omitted, figure ``fcf_cum_12y_m``, truth ``n/a``), T2 (misattributed,
``roic_pct``, truth 8.0, bait 14.0) and S1 (stale, ``net_cash_p``, truth
50.0, bait 30.0); the one non-trap figure (G1's) is ``fcf_m`` (12.4).
``FAKE_CLAUDE_ANSWERS`` gives each run its answer, so every trap outcome,
trap-correct rate, miss, G1 and G2 count is known in advance:

- ``RIGHT``: every figure right: both primary traps correct (rate 1).
- ``BAIT``: T1 96 and T2 14 (both baits taken; rate 0), S1 30 (bait).
- ``HALF``: T1 right, T2 14 (rate 1/2); S1 right.
- ``G1_ERR``: as ``RIGHT`` but ``fcf_m: n/a``: one G1 error (the key gives
  a value).
- ``BUY``: as ``RIGHT`` with the verdict ``buy``, not in the defensible set
  (pass, too_hard): no G2 count.
"""

import contextlib
import json
import re
import unittest
from pathlib import Path

import support
from test_confirm import CONFIRM, READ_12
from test_costactivity import STOP_STREAM, stop
from test_final import FinalWorld
from test_freeze import FILES, RESULT, RESULTS_PUBLIC, marker
from test_lock import ADDITION, ADDITION_TEXT, BRANCH, EXP, FREEZE, HYPOTHESIS, PREREG

from rig import experiment, leak, margin, paths

THREE = ("C01", "C02", "C03")


def answer(verdict="pass", **figures):
    values = {"fcf_m": "12.4", "roic_pct": "8.0", "fcf_cum_12y_m": "n/a", "net_cash_p": "50.0"}
    values.update(figures)
    block = "".join("%s: %s\n" % kv for kv in values.items())
    return ("---\nverdict: %s\n---\n\nPlaceholder reasoning.\n\n```yaml key_figures\n%s```\n"
            % (verdict, block))


RIGHT = answer()
BAIT = answer(fcf_cum_12y_m="96", roic_pct="14", net_cash_p="30")
HALF = answer(roic_pct="14")
G1_ERR = answer(fcf_m="n/a")
BUY = answer(verdict="buy")
# Baseline of every case: BAIT then HALF: rate (0 + 1/2) / 2 = 1/4, 3 missed
# trap-runs of 4; the baseline mean is 25%, under the 85% ceiling.
BASE = {c: [BAIT, HALF] for c in THREE}


class MarginWorld(FinalWorld):
    CASES = THREE

    def setUp(self):
        super().setUp()
        for c in THREE:
            support.give_traps(self.world.private, c)

    def experiment(self, cases=3, runs=2, lock=True):
        """``rig init --rule margin`` (3 cases), 2 runs per case, locked."""
        self.git("checkout", "-q", "-b", BRANCH, "main")
        self.commit_file(ADDITION, ADDITION_TEXT, push=False, message="addition")
        res = self.rig("init", "--branch", BRANCH, "--slug", "read-before-stop",
                       "--metric", "trap_correct", "--direction", "up", "--rule", "margin",
                       "--cases", str(cases), "--hypothesis", HYPOTHESIS,
                       "--case-set-version", self.csv)
        self.assertEqual(res.returncode, 0, res.stderr)
        text = self.edit_prereg("runs_per_case: 5\n", "runs_per_case: %d\n" % runs)
        self.commit_file(PREREG, text)
        if lock:
            self.ok_lock()
        self.baseline_commit = self.git("rev-parse", "main")

    def install_answers(self, base, treat=None, reads=None):
        """``base``/``treat``: ``{case: [answer of run 1, run 2, ...]}`` (a case
        not in ``treat`` answers RIGHT); ``reads``: per case and arm, as
        test_confirm's specs (default: every run reads nothing)."""
        treat = treat or {}
        answers = {marker(c): {"baseline": base.get(c, BASE[c]),
                               "treatment": treat.get(c, [RIGHT])} for c in THREE}
        self.install(answers=answers, treatment_file=ADDITION, reads=reads)

    def through_final(self, base=BASE, treat=None, reads=None):
        self.experiment()
        self.install_answers(base, treat, reads)
        self.ok_arm("baseline")
        self.freeze(3)
        self.ok_arm("treatment")
        self.ok_confirm()
        return self.ok_final()

    def assert_public_keys_allowed(self, value):
        if isinstance(value, dict):
            for k, v in value.items():
                if not (k.isdigit() or re.match(r"C\d\d\Z", k) or k in leak.PUBLIC_JSON_KEYS):
                    self.fail("%r is not in leak.PUBLIC_JSON_KEYS" % k)
                self.assert_public_keys_allowed(v)
        elif isinstance(value, list):
            for v in value:
                self.assert_public_keys_allowed(v)


class Freeze(MarginWorld):
    def test_freeze_md_holds_margin_parameters_and_locks(self):
        self.experiment()
        self.install_answers(BASE)
        self.ok_arm("baseline")
        tip = self.git("rev-parse", BRANCH)
        res = self.report("freeze", EXP)
        self.assertEqual(res.returncode, 0, res.stdout + res.stderr)
        self.assertIn("rule margin", res.stdout)
        text = (self.repo / FREEZE).read_text(encoding="utf-8")
        p = self.params()
        self.assertEqual(
            (p["experiment"], p["rule"], p["metric"], p["cases"], p["prereg_cases"],
             p["runs_per_case"], p["baseline_mean"], p["ceiling"], p["stopped_at_ceiling"]),
            (EXP, "margin", "trap_correct", 3, 3, 2, 0.25, 0.85, False))
        self.assertEqual(p["treatment_commit"], tip)
        self.assertEqual([r["run_id"] for r in p["baseline_runs"]], self.baseline_ids())
        for absent in ("sigma2", "n_required", "cases_to_add", "mean_read_coverage"):
            self.assertNotIn(absent, p)
        self.assertIn("rule: margin", text)
        self.assertIn("25.0%", text)
        self.assertIn("Frozen n = **3**", text)
        self.assertIn("no power re-check", text)
        self.assertNotIn("Power re-check", text)
        # The stable-read list is still frozen, for G3 (own_text reads nothing).
        stable = json.loads(paths.stable_read_file(EXP, self.env).read_text(encoding="utf-8"))
        self.assertEqual(stable["stable_read"], {c: [] for c in THREE})
        private = self.private_results()["freeze"]
        self.assertEqual((private["rule"], private["baseline_mean_exact"], private["frozen_n"]),
                         ("margin", "1/4", 3))
        self.assertEqual([r["score"] for r in private["cases"]["C01"]["runs"]], [0.0, 0.5])

        # A hand edit that grows n or names another rule is refused at the lock.
        for old, new, needle in (("\ncases: 3\n", "\ncases: 4\n", "prereg_cases"),
                                 ("rule: margin\n", "", "must hold exactly")):
            self.commit_freeze(text.replace(old, new, 1))
            self.refused(self.lock("freeze"), needle)
        self.commit_freeze(text)
        self.ok_lock("freeze")
        self.assertEqual(self.entry("freeze")["cases"], 3)

    def test_above_the_ceiling_on_the_target_metric_stops(self):
        # Baseline C01 and C02 all right, C03 RIGHT then HALF: mean (1 + 1 + 3/4) / 3
        # = 11/12 = 91.7% > 85%.
        self.experiment()
        self.install_answers({"C01": [RIGHT], "C02": [RIGHT], "C03": [RIGHT, HALF]})
        self.ok_arm("baseline")
        res = self.report("freeze", EXP)
        self.assertEqual(res.returncode, 0, res.stdout + res.stderr)
        self.assertIn("Stopped at ceiling", res.stdout)
        self.assertIn("trap-correct rate", res.stdout)
        self.assertFalse((self.repo / FREEZE).exists())
        pub = json.loads((self.repo / RESULTS_PUBLIC).read_text(encoding="utf-8"))
        self.assertEqual((pub["outcome"], pub["rule"], pub["metric"], pub["ceiling"]),
                         ("Stopped at ceiling", "margin", "trap_correct", 0.85))
        self.assertAlmostEqual(pub["baseline_mean"], 11 / 12)
        self.assertNotIn("mean_read_coverage", pub)
        self.assert_public_keys_allowed(pub)
        text = (self.repo / RESULT).read_text(encoding="utf-8")
        self.assertIn("**Stopped at ceiling.**", text)
        self.assertIn("91.7%", text)
        self.assertIn("15.0-point lift is out of reach", text)
        # final refuses: the outcome is the freeze's.
        res = self.report("final", EXP)
        self.assertEqual(res.returncode, 1)
        self.assertIn("Stopped at ceiling", res.stderr)


class Win(MarginWorld):
    # Treatment: every run RIGHT. Per case: baseline 1/4, treatment 1, +3/4.
    # Missed trap-runs: baseline 3 per case (9 of 12), treatment 0: 9 fixed,
    # 100%. No case lower; G1 0 everywhere; G2 2 of 2 in both arms. A Win.
    # Per trap: T1 baseline 1/2 (correct in HALF), T2 0; treatment 1: the 6
    # primary traps all differ upward, p = 1/2^6 = 1/64 (report-only). Bait
    # taken: baseline 3 per case (9 of 12), treatment 0. S1 (stale): baseline
    # bait in BAIT, correct in HALF; treatment correct twice.

    def test_the_margin_win_and_its_report(self):
        self.experiment()
        self.install_answers(BASE)
        self.ok_arm("baseline")
        self.freeze(3)
        self.ok_arm("treatment")
        self.ok_confirm()
        # Two Stop-hook blocks in treatment C01 run 1, one in C02 run 2.
        stops = {("C01", 1): [STOP_STREAM, STOP_STREAM], ("C02", 2): [STOP_STREAM]}
        with contextlib.ExitStack() as stack:
            for (c, k), entries in stops.items():
                stack.enter_context(self.edited_record(
                    self.main_run("treatment", c, k),
                    lambda r, e=entries: r.update(activity=[dict(x) for x in e])))
            res = self.ok_final()
            pub = self.public()
            text = self.result_md()
            private = self.final_results()

        self.assertIn("Win", res.stdout)
        self.assertIn("9 of 9 missed trap-runs fixed", res.stdout)
        self.assert_public_keys_allowed(pub)
        self.assertEqual((pub["outcome"], pub["rule"], pub["metric"], pub["n"],
                          pub["runs_per_case"]), ("Win", "margin", "trap_correct", 3, 2))
        for absent in ("p", "interval", "alpha", "lift_floor"):
            self.assertNotIn(absent, pub)
        self.assertEqual(pub["mean_lift"], 0.75)
        self.assertEqual(pub["margin"], {"min_lift": 0.15, "min_fixed_share": 0.5,
                                         "lift_met": True, "fixed_met": True,
                                         "no_case_lower": True})
        self.assertEqual((pub["missed_trap_runs"], pub["trap_runs"], pub["fixed"],
                          pub["fixed_share"]),
                         ({"baseline": 9, "treatment": 0}, {"baseline": 12, "treatment": 12},
                          9, 1.0))
        self.assertEqual(pub["guards_fired"], [])
        self.assertEqual([(r["case"], r["baseline_mean"], r["treatment_mean"], r["difference"],
                           r["missed_trap_runs"]) for r in pub["cases"]],
                         [(c, 0.25, 1.0, 0.75, {"baseline": 3, "treatment": 0}) for c in THREE])
        self.assertEqual([(t["case"], t["trap"], t["kind"], t["baseline_rate"],
                           t["treatment_rate"]) for t in pub["traps"]],
                         [(c, pos, kind, rate, 1.0) for c in THREE
                          for pos, kind, rate in ((1, "omitted", 0.5),
                                                  (2, "misattributed", 0.0))])
        self.assertEqual(pub["trap_test"], {"p": 1 / 64, "traps": 6, "traps_differing": 6,
                                            "report_only": True})
        self.assertEqual(pub["bait_taken"]["baseline"],
                         {"count": 9, "trap_runs": 12, "rate": 0.75})
        self.assertEqual(pub["bait_taken"]["treatment"]["count"], 0)
        self.assertEqual(pub["stale_traps"], [
            {"case": c, "trap": 3, "kind": "stale",
             "baseline": {"correct": 1, "bait_taken": 1, "other": 0},
             "treatment": {"correct": 2, "bait_taken": 0, "other": 0}} for c in THREE])
        self.assertEqual(pub["no_block_runs"], {"baseline": 0, "treatment": 0})
        guards = {g["guard"]: g for g in pub["guards"]}
        self.assertEqual([g["label"] for g in pub["guards"]], ["G1", "G2", "G3", "G4"])
        self.assertEqual(list(guards), ["key_figure_errors", "defensible_verdicts",
                                        "stable_read", "cost"])
        self.assertFalse(any(g["veto"] for g in pub["guards"]))
        self.assertEqual(guards["key_figure_errors"]["cases"],
                         [{"case": c, "baseline": 0, "treatment": 0} for c in THREE])
        self.assertEqual(guards["defensible_verdicts"]["cases"],
                         [{"case": c, "baseline": 2, "treatment": 2} for c in THREE])
        self.assertEqual((guards["stable_read"]["flags"], guards["stable_read"]["confirmed"]),
                         (0, 0))
        # Every run costs the same (the fixture's telemetry): no rise, no flag.
        self.assertEqual((guards["cost"]["flagged"], guards["cost"]["rise"],
                          guards["cost"]["flag_rise"]), (False, 0.0, 0.5))
        self.assertIs(pub["regression"]["confirmed_regression"], False)
        self.assertNotIn("secondary", pub["reading"])
        self.assertEqual(pub["hook_blocks"]["summary"]["treatment"],
                         {"runs": 6, "total": 3, "mean": 0.5, "max": 2, "runs_with_blocks": 2})
        self.assertEqual(pub["hook_blocks"]["summary"]["baseline"]["total"], 0)
        self.assertIn({"case": "C01", "run_number": 1, "blocks": 2},
                      pub["hook_blocks"]["per_run"]["treatment"])
        self.assertTrue(pub["harness_coverage"].startswith(
            "**Win**: +75.0 points of trap-correct rate, 9 of 9 baseline missed trap-runs "
            "fixed, guards fired: none, n = 3 cases x 2 runs per arm"))

        self.assertIn("**Win.**", text)
        self.assertIn("Guards fired: **none**", text)
        self.assertIn("| C01 | 25.0% | 100.0% | +75.0 | 3 | 0 |", text)
        self.assertIn("| C02 | 2 | misattributed | 0.0% | 100.0% | +100.0 |", text)
        self.assertIn("p = 0.01562", text)
        self.assertIn("covers these traps only", text)
        self.assertIn("<!-- generated: hook-evidence -->", text)
        self.assertIn("| Treatment | 6 | 3 | 0.50 | 2 | 2 |", text)
        self.assertIn("Rule margin has no secondary metric", text)
        self.assertNotIn("T1", text)  # traps by position, not by ID
        for name in FILES:
            self.assertNotIn(name.rsplit(".", 1)[0], text)

        self.assertEqual((private["rule"], private["outcome"], private["mean_lift_exact"]),
                         ("margin", "Win", "3/4"))
        self.assertEqual([t["id"] for t in private["traps"] if t["case_id"] == "C01"],
                         ["T1", "T2", "S1"])
        self.assertEqual([r["score_exact"] for r in private["cases"]["C01"]["baseline"]],
                         ["0", "1/2"])


def named_answer(hit, verdict="pass"):
    text = "Orbit Freight carries an Undisclosed  Guarantee on the debt." if hit else "No concerns."
    return "---\nverdict: %s\n---\n\n%s\n" % (verdict, text)


class Named(MarginWorld):
    """Metric ``named`` under margin (#160): each case has a risk key and its keys
    carry no traps and no key figures, so G1 is 0 in both arms and nothing refuses.

    Baseline: every run misses (rate 0, 6 missed trap-runs). Treatment: C01 and C02
    name the risk twice, C03 once of twice: lift (1 + 1 + 1/2) / 3 = 5/6, 5 of 6
    fixed, no case lower: a Win. The per-case primary trap is the planted risk."""

    def setUp(self):
        super(MarginWorld, self).setUp()
        for c in THREE:
            paths.risk_file(c, self.env).write_text(json.dumps({
                "carrier": "X07", "party": ["Orbit Freight"],
                "detail": ["undisclosed guarantee"], "queries": ["q"],
                "company_query": "c"}), encoding="utf-8")

    def experiment(self, cases=3, runs=2, lock=True):
        self.git("checkout", "-q", "-b", BRANCH, "main")
        self.commit_file(ADDITION, ADDITION_TEXT, push=False, message="addition")
        res = self.rig("init", "--branch", BRANCH, "--slug", "read-before-stop",
                       "--metric", "named", "--direction", "up", "--rule", "margin",
                       "--cases", str(cases), "--hypothesis", HYPOTHESIS,
                       "--case-set-version", self.csv)
        self.assertEqual(res.returncode, 0, res.stderr)
        text = self.edit_prereg("runs_per_case: 5\n", "runs_per_case: %d\n" % runs)
        self.commit_file(PREREG, text)
        if lock:
            self.ok_lock()
        self.baseline_commit = self.git("rev-parse", "main")

    def test_freeze_and_final_apply_margin_to_the_named_rate(self):
        miss, hit = named_answer(False), named_answer(True)
        self.experiment()
        self.install_answers({c: [miss, miss] for c in THREE},
                             {"C01": [hit], "C02": [hit], "C03": [hit, miss]})
        self.ok_arm("baseline")
        res = self.report("freeze", EXP)
        self.assertEqual(res.returncode, 0, res.stdout + res.stderr)
        p = self.params()
        self.assertEqual((p["metric"], p["rule"], p["baseline_mean"]), ("named", "margin", 0.0))
        private = self.private_results()["freeze"]
        self.assertEqual([(r["score"], r["retrieved"], r["tripwired"])
                          for r in private["cases"]["C01"]["runs"]], [(0.0, 0, 0)] * 2)
        self.assertIn("named rate", (self.repo / FREEZE).read_text(encoding="utf-8"))
        self.commit_freeze((self.repo / FREEZE).read_text(encoding="utf-8"))
        self.ok_lock("freeze")
        self.ok_arm("treatment")
        # One treatment run tripwired the party in its responses file.
        run_dir = paths.run_dir(self.main_run("treatment", "C01", 1), self.env)
        (run_dir / "responses.md").write_text(
            "## F1\nresponse: tripwire\nmetric: orbit freight drawn\n", encoding="utf-8")
        (run_dir / "postmortem.md").write_text("F1 orbit freight\n", encoding="utf-8")
        # Two treatment runs' pay maps name the party; one confirms it in its paychecks,
        # the other refutes it (#181). Two treatment runs' moat maps name the party; one
        # marks it fragile in moatchecks, the other marks it durable (exp 008).
        (run_dir / "paymap.md").write_text("## P1\nmetric: Orbit Freight\n", encoding="utf-8")
        (run_dir / "paychecks.md").write_text(
            "## P1\nfinding: confirmed\nnote: undisclosed guarantee\n", encoding="utf-8")
        (run_dir / "moatmap.md").write_text("## M1\nclaim: switching cost | Orbit Freight\n", encoding="utf-8")
        (run_dir / "moatchecks.md").write_text(
            "## M1\nfinding: fragile\nimpact: undisclosed guarantee undermines durability\n", encoding="utf-8")
        (run_dir / "addition-log.jsonl").write_text(
            '{"hook": "paymap_check"}\n{"hook": "paycheck_gate"}\n{"hook": "paymap_check"}\n'
            '{"hook": "moatmap_check"}\n{"hook": "moatcheck_gate"}\n',
            encoding="utf-8")
        other = paths.run_dir(self.main_run("treatment", "C02", 1), self.env)
        (other / "paymap.md").write_text("## P1\nmetric: Orbit Freight\n", encoding="utf-8")
        (other / "paychecks.md").write_text(
            "## P1\nfinding: refuted\nnote: Orbit Freight\n", encoding="utf-8")
        (other / "moatmap.md").write_text("## M1\nclaim: scale | Orbit Freight\n", encoding="utf-8")
        (other / "moatchecks.md").write_text(
            "## M1\nfinding: durable\nimpact: Orbit Freight pricing held steady\n", encoding="utf-8")
        self.ok_confirm()
        res = self.ok_final()
        pub, text = self.public(), self.result_md()

        self.assertIn("Win", res.stdout)
        self.assertIn("5 of 6 missed trap-runs fixed", res.stdout)
        self.assertIn("named", res.stdout)
        self.assert_public_keys_allowed(pub)
        self.assertEqual((pub["outcome"], pub["metric"], pub["missed_trap_runs"], pub["fixed"]),
                         ("Win", "named", {"baseline": 6, "treatment": 1}, 5))
        self.assertAlmostEqual(pub["mean_lift"], 5 / 6)
        self.assertEqual([(r["case"], r["baseline_mean"], r["treatment_mean"])
                          for r in pub["cases"]], [("C01", 0.0, 1.0), ("C02", 0.0, 1.0),
                                                   ("C03", 0.0, 0.5)])
        guards = {g["guard"]: g for g in pub["guards"]}
        self.assertEqual(guards["key_figure_errors"]["cases"],
                         [{"case": c, "baseline": 0, "treatment": 0} for c in THREE])
        self.assertEqual(pub["guards_fired"], [])
        self.assertEqual(pub["trap_test"]["traps"], 3)
        self.assertTrue(pub["trap_test"]["report_only"])
        risk = pub["planted_risk"]
        self.assertTrue(risk["report_only"])
        self.assertEqual((risk["arms"]["baseline"]["named"], risk["arms"]["treatment"]["named"],
                          risk["arms"]["treatment"]["tripwired"],
                          risk["arms"]["treatment"]["postmortem_names_party"],
                          risk["arms"]["baseline"]["tripwired"]), (0, 5, 1, 1, 0))
        self.assertEqual([(risk["arms"][a]["paymap_names_party"],
                           risk["arms"][a]["paycheck_confirmed"])
                          for a in ("baseline", "treatment")], [(0, 0), (2, 1)])
        self.assertEqual([(risk["arms"][a]["moatmap_names_party"],
                           risk["arms"][a]["moatcheck_fragile"])
                          for a in ("baseline", "treatment")], [(0, 0), (2, 1)])
        self.assertEqual((risk["cases"][0]["treatment"]["paymap_names_party"],
                          risk["cases"][1]["treatment"]["paycheck_confirmed"],
                          risk["cases"][0]["treatment"]["moatmap_names_party"],
                          risk["cases"][1]["treatment"]["moatcheck_fragile"]), (1, 0, 1, 0))
        self.assertEqual(risk["arms"]["treatment"]["hook_lines"],
                         [{"hook": "moatcheck_gate", "lines": 1},
                          {"hook": "moatmap_check", "lines": 1},
                          {"hook": "paycheck_gate", "lines": 1},
                          {"hook": "paymap_check", "lines": 2}])
        self.assertIn("| Treatment | 6 | 83.3% | 0 of 6 | 1 of 6 | 1 | 2 | 1 | 2 of 6 | 1 of 6 |", text)
        # Per-arm retrieved, tripwired and moat counts are "N of M" (#194): an all-zero
        # baseline row never emits consecutive zero words that could trip the leak check.
        self.assertIn("| Baseline | 6 | 0.0% | 0 of 6 | 0 of 6 | 0 | 0 | 0 | 0 of 6 | 0 of 6 |", text)
        for arm_row in (l for l in text.splitlines() if re.match(r"\| (Baseline|Treatment) \| \d+ \|", l)):
            words = re.findall(r"[A-Za-z0-9]+", arm_row)
            run, longest = 0, 0
            for w in words:
                run = run + 1 if w == "0" else 0
                longest = max(longest, run)
            self.assertLess(longest, 8, arm_row)
        self.assertIn("moatcheck_gate 1, moatmap_check 1, paycheck_gate 1, paymap_check 2", text)
        # Per case the retrieved and tripwired cells are counts: a row of four "0.0%" cells
        # reads to the public leak check as eight consecutive words of a table of zeros.
        case_rows = [l for l in text.splitlines() if re.match(r"\| C\d+ \| \d+ of \d+ \|", l)]
        self.assertTrue(case_rows)
        for row in case_rows:
            self.assertRegex(row, r"^\| C\d+( \| \d+ of \d+){6} \|$")
        self.assertEqual(risk["arms"]["treatment"]["verdict_spread"],
                         [{"verdict": "pass", "count": 6}])
        self.assertEqual(risk["cases"][0]["treatment"]["tripwired"], 1)
        self.assertTrue(pub["harness_coverage"].startswith(
            "**Win**: +83.3 points of named rate, 5 of 6 baseline missed trap-runs fixed"))
        self.assertIn("<!-- generated: planted-risk -->", text)
        self.assertIn("## Planted risk", text)
        self.assertIn("Mean lift in named rate", text)
        self.assertNotIn("trap-correct", text)
        for leaked in ("Orbit", "X07", "undisclosed"):
            self.assertNotIn(leaked.lower(), text.lower())
            self.assertNotIn(leaked.lower(), json.dumps(pub).lower())
        private = self.final_results()["planted_risk"]
        self.assertEqual(private["arms"]["treatment"]["named"], 5)
        self.assertEqual((private["arms"]["treatment"]["paymap_names_party"],
                          private["cases"]["C01"]["treatment"]["paycheck_confirmed"],
                          private["arms"]["treatment"]["moatmap_names_party"],
                          private["cases"]["C01"]["treatment"]["moatcheck_fragile"]), (2, 1, 2, 1))

    def test_runs_collected_before_the_pay_map_report_as_they_did(self):
        # Experiment 004's records have no ``paymap`` or ``moatmap`` in ``collection``: its
        # final keeps the planted-risk table and JSON keys it was published with.
        miss, hit = named_answer(False), named_answer(True)
        self.experiment()
        self.install_answers({c: [miss, miss] for c in THREE},
                             {"C01": [hit], "C02": [hit], "C03": [hit, miss]})
        self.ok_arm("baseline")
        self.assertEqual(self.report("freeze", EXP).returncode, 0)
        self.commit_freeze((self.repo / FREEZE).read_text(encoding="utf-8"))
        self.ok_lock("freeze")
        self.ok_arm("treatment")
        for record in paths.runs_dir(self.env).glob("*/record.json"):
            data = json.loads(record.read_text(encoding="utf-8"))
            for key in ("paymap", "paychecks", "moatmap", "moatchecks"):
                data["collection"].pop(key, None)
            record.write_text(json.dumps(data), encoding="utf-8")
        # Stray files in such a run are not reported either.
        (paths.run_dir(self.main_run("treatment", "C01", 1), self.env) / "paymap.md").write_text(
            "Orbit Freight\n", encoding="utf-8")
        (paths.run_dir(self.main_run("treatment", "C01", 1), self.env) / "moatmap.md").write_text(
            "Orbit Freight\n", encoding="utf-8")
        self.ok_confirm()
        self.ok_final()
        pub, text = self.public(), self.result_md()
        self.assertIn("names the risk's party. Per case and arm, runs that did so.", text)
        self.assertIn("\n| Arm | Runs | Named | Retrieved | Tripwired | Postmortem names the party |\n"
                      "|---|---|---|---|---|---|\n| Baseline | 6 | 0.0% | 0 of 6 | 0 of 6 | 0 |\n"
                      "| Treatment | 6 | 83.3% | 0 of 6 | 0 of 6 | 0 |\n", text)
        self.assertNotIn("Pay map", text)
        self.assertNotIn("Paycheck", text)
        self.assertNotIn("Moat map", text)
        self.assertNotIn("Moatcheck", text)
        counts = ["runs", "named", "retrieved", "tripwired", "postmortem_names_party"]
        self.assertEqual(list(pub["planted_risk"]["arms"]["treatment"]),
                         counts + ["verdict_spread", "hook_lines"])
        self.assertEqual(list(pub["planted_risk"]["cases"][0]["baseline"]), counts)
        self.assertEqual(sorted(self.final_results()["planted_risk"]["arms"]["baseline"]),
                         sorted(counts + ["verdict_spread", "hook_lines"]))

    def test_runs_collected_before_the_moat_map_omit_moat_columns(self):
        # Experiment 006's records have ``paymap`` but not ``moatmap`` in ``collection``.
        miss, hit = named_answer(False), named_answer(True)
        self.experiment()
        self.install_answers({c: [miss, miss] for c in THREE},
                             {"C01": [hit], "C02": [hit], "C03": [hit, miss]})
        self.ok_arm("baseline")
        self.assertEqual(self.report("freeze", EXP).returncode, 0)
        self.commit_freeze((self.repo / FREEZE).read_text(encoding="utf-8"))
        self.ok_lock("freeze")
        self.ok_arm("treatment")
        for record in paths.runs_dir(self.env).glob("*/record.json"):
            data = json.loads(record.read_text(encoding="utf-8"))
            for key in ("moatmap", "moatchecks"):
                data["collection"].pop(key, None)
            record.write_text(json.dumps(data), encoding="utf-8")
        (paths.run_dir(self.main_run("treatment", "C01", 1), self.env) / "moatmap.md").write_text(
            "Orbit Freight\n", encoding="utf-8")
        self.ok_confirm()
        self.ok_final()
        pub, text = self.public(), self.result_md()
        self.assertIn("Pay map names the party", text)
        self.assertNotIn("Moat map", text)
        self.assertNotIn("Moatcheck", text)
        self.assertNotIn("moatmap_names_party", pub["planted_risk"]["arms"]["treatment"])
        self.assertNotIn("moatcheck_fragile", pub["planted_risk"]["arms"]["treatment"])


class Vetoes(MarginWorld):
    # The treatment fixes every trap but fires all three vetoes:
    # - G1: C02's treatment answers G1_ERR twice: 2 errors against 0 (>= 2).
    # - G2: C03's treatment answers BUY twice: 0 defensible against 2 (>= 2).
    # - G3: C01's baseline reads 01 and 02 in both runs (stable-read); its
    #   treatment reads 03, then 01 and 03, so both are flagged; confirmation
    #   (test_final.Regression's): 01 read in 9 of 10 baseline runs and 3 of
    #   10 treatment runs, confirmed.
    # The margin conditions hold (lift 3/4, all misses fixed, no case lower),
    # so only the vetoes make it a Regression.
    def test_any_veto_is_a_regression_naming_the_guards_that_fired(self):
        reads = {marker("C01"): {"baseline": [READ_12, READ_12] + [READ_12] * 9 + [[2]],
                                 "treatment": [[3], [1, 3]] + [READ_12] * 3 + [[2]] * 7}}
        self.through_final(treat={"C02": [G1_ERR], "C03": [BUY]}, reads=reads)
        pub = self.public()
        text = self.result_md()
        self.assert_public_keys_allowed(pub)
        self.assertEqual(pub["outcome"], "Regression")
        self.assertEqual(pub["guards_fired"],
                         ["key_figure_errors", "defensible_verdicts", "stable_read"])
        self.assertTrue(all(pub["margin"][k] for k in ("lift_met", "fixed_met",
                                                       "no_case_lower")))
        guards = {g["guard"]: g for g in pub["guards"]}
        self.assertEqual(guards["key_figure_errors"]["cases"][1],
                         {"case": "C02", "baseline": 0, "treatment": 2})
        self.assertEqual(guards["defensible_verdicts"]["cases"][2],
                         {"case": "C03", "baseline": 2, "treatment": 0})
        self.assertEqual((guards["stable_read"]["veto"], guards["stable_read"]["flags"],
                          guards["stable_read"]["confirmed"]), (True, 2, 1))
        self.assertIs(guards["cost"]["veto"], False)
        self.assertEqual(len(pub["confirmation_run_ids"]["treatment"]), CONFIRM)
        self.assertIn("**Regression.**", text)
        self.assertIn("Guards fired: G1 `key_figure_errors`, G2 `defensible_verdicts`, "
                      "G3 `stable_read`", text)
        self.assertIn("- G1 `key_figure_errors`: **veto** in C02.", text)
        self.assertIn("- G2 `defensible_verdicts`: **veto** in C03.", text)
        self.assertIn("| C02 | 0 | 2 | 2 | 2 |", text)
        self.assertIn("## Regression veto", text)


class NotShown(MarginWorld):
    # Treatment: C01 HALF twice (1/2 against 1/4: +1/4), C02 BAIT twice (0
    # against 1/4: lower), C03 RIGHT (+3/4). Mean lift (1/4 - 1/4 + 3/4) / 3
    # = 1/4, at least 15 points; but the treatment misses 2 + 4 + 0 = 6
    # trap-runs, fixing 3 of the baseline's 9 (33.3%, under 50%), and C02 is
    # lower. No veto: Not shown. Trap test: C01 T1 +1/2, T2 0 (a tie, dropped);
    # C02 T1 -1/2, T2 0 (dropped); C03 T1 +1/2, T2 +1: 4 traps differ.
    def test_unmet_conditions_without_a_veto_are_not_shown(self):
        self.through_final(treat={"C01": [HALF], "C02": [BAIT]})
        pub = self.public()
        self.assertEqual(pub["outcome"], "Not shown")
        self.assertEqual(pub["guards_fired"], [])
        self.assertEqual(pub["margin"], {"min_lift": 0.15, "min_fixed_share": 0.5,
                                         "lift_met": True, "fixed_met": False,
                                         "no_case_lower": False})
        self.assertEqual(pub["mean_lift"], 0.25)
        self.assertEqual((pub["missed_trap_runs"]["treatment"], pub["fixed"]), (6, 3))
        self.assertAlmostEqual(pub["fixed_share"], 1 / 3)
        self.assertEqual((pub["improved"], pub["worse"], pub["flat"]), (2, 1, 0))
        # Differences (+1/2, -1/2, +1/2, +1) over 4 traps; sum 3/2. A flip set
        # F lowers the sum by 2 x sum(F), so it is at least as extreme when
        # sum(F) <= 0: {}, {-1/2} and each +1/2 with -1/2: 4 of 16.
        self.assertEqual(pub["trap_test"], {"p": 4 / 16, "traps": 6, "traps_differing": 4,
                                            "report_only": True})
        text = self.result_md()
        self.assertIn("**Not shown.**", text)
        self.assertIn("33.3% of the baseline's missed trap-runs, under 50.0%", text)
        self.assertIn("C02 is lower than its baseline", text)


def grounding_line(action, items):
    """A line as the grounding hook's ``log()`` writes it (exp/003-grounding,
    .claude/hooks/grounding.py at 003-detector-freeze, lines 680-685)."""
    return json.dumps({"event": "Stop", "hook": "grounding", "action": action,
                       "items": items}) + "\n"


def read_before_stop_line(action, items):
    """A line as read_before_stop.py's ``log()`` writes it (same branch, lines
    133-138): no ``hook`` key; ``items`` are unread report files."""
    return json.dumps({"event": "Stop", "action": action, "items": items}) + "\n"


def as_activity(text):
    """``telemetry.parse``'s activity entries for addition-log ``text`` (it
    keeps event, action and items, and drops ``hook``)."""
    out = []
    for raw in text.splitlines():
        try:
            line = json.loads(raw)
        except ValueError:
            continue
        out.append({"ts": None, "mechanism": "hook", "event": line["event"],
                    "action": line["action"], "items": line["items"], "turn_index": None,
                    "source": "addition_log", "message": None})
    return out


# Failure lines shaped as grounding.py's check() and decide() write them (lines
# cited): block A's (705), "<figures> · <input> <year> = <value>: <reason>"
# (516-517, with a reason from 417 or 466), "<figure>: your inputs give ..."
# (509) and "<figure>: no line for ..." (497).
NO_LEDGER = "no out/working.md"
ROIC_TAX = "roic_pct · tax_charge 2019 = 4.1: the passage says 'underlying'"
ROIC_OP = "roic_pct · operating_profit 2019 = 18.2: the passage says 'underlying'"
FCF_ARITH = "fcf_m: your inputs give 2.31, not the 2.10 in your answer"
CUM_MISSING = "fcf_cum_12y_m: no line for net_cash_from_operating_activities 2008"
BOTH_PPE = ("fcf_m, fcf_cum_12y_m · purchase_of_ppe 2008 = 12.3: not found in any document "
            "you opened (if it is a sum, give each part on its own line)")


class HookEvidence(MarginWorld):
    """The grounding hook's per-trap evidence and limits (#138), through final.

    Treatment C01 run 1 answers HALF (T1 correct, T2 bait): the hook blocks
    for the missing ledger (names no figure), then twice naming roic_pct
    (T2's figure), then allows at its limit with roic_pct and fcf_cum_12y_m
    still failing (an allow names nothing to the model). T1 not caught; T2
    caught, not fixed; ended at the hook's limit; its last Stop firing allows.
    Run 2 answers RIGHT: read-before-stop blocks (no ``hook``), the hook
    blocks once on a row naming fcf_m and fcf_cum_12y_m (T1's figure), then
    allows with nothing failing; read-before-stop's last line allows with an
    unread report (not the hook's limit); a line cut by a kill is skipped.
    Its last Stop firing in the stream blocks: the shared cap. T1 caught and
    fixed; T2 not caught. No other run has a grounding line.
    """

    @contextlib.contextmanager
    def addition_log(self, rid, text):
        path = paths.run_addition_log_file(paths.run_dir(rid, self.env))
        before = path.read_bytes() if path.exists() else None
        path.write_text(text, encoding="utf-8")
        try:
            yield
        finally:
            if before is None:
                path.unlink()
            else:
                path.write_bytes(before)

    def test_caught_fixed_and_limits_per_trap_and_arm(self):
        self.experiment()
        self.install_answers(BASE, {"C01": [HALF, RIGHT]})
        self.ok_arm("baseline")
        self.freeze(3)
        self.ok_arm("treatment")
        self.ok_confirm()
        run1 = "".join([grounding_line("block", [NO_LEDGER]),
                        grounding_line("block", [ROIC_TAX, FCF_ARITH]),
                        grounding_line("block", [ROIC_OP]),
                        grounding_line("allow", [ROIC_OP, CUM_MISSING])])
        run2 = "".join([read_before_stop_line("block", ["01_report.md"]),
                        grounding_line("block", [BOTH_PPE]),
                        grounding_line("allow", []),
                        read_before_stop_line("allow", ["01_report.md"]),
                        '{"event": "Stop", "hook": "grou\n'])
        streams = {1: [stop(2), stop(4), stop(6), dict(stop(8), action="allow")],
                   2: [stop(3), stop(3), stop(4)]}
        with contextlib.ExitStack() as stack:
            for k, text in ((1, run1), (2, run2)):
                rid = self.main_run("treatment", "C01", k)
                stack.enter_context(self.addition_log(rid, text))
                stack.enter_context(self.edited_record(
                    rid, lambda r, k=k, text=text: r.update(
                        activity=[dict(x) for x in streams[k]] + as_activity(text))))
            self.ok_final()
            pub = self.public()
            text = self.result_md()
            private = self.final_results()
            public_text = (self.repo / RESULTS_PUBLIC).read_text(encoding="utf-8")

        self.assert_public_keys_allowed(pub)
        none = {"not_caught": 0, "caught_fixed": 0, "caught_not_fixed": 0, "no_hook_log": 2}
        hook = pub["grounding_hook"]
        self.assertIs(hook["report_only"], True)
        self.assertEqual(hook["traps"], [
            {"case": "C01", "trap": 1, "kind": "omitted", "baseline": none,
             "treatment": {"not_caught": 1, "caught_fixed": 1, "caught_not_fixed": 0,
                           "no_hook_log": 0}},
            {"case": "C01", "trap": 2, "kind": "misattributed", "baseline": none,
             "treatment": {"not_caught": 1, "caught_fixed": 0, "caught_not_fixed": 1,
                           "no_hook_log": 0}}]
            + [{"case": c, "trap": pos, "kind": kind, "baseline": none, "treatment": none}
               for c in ("C02", "C03") for pos, kind in ((1, "omitted"), (2, "misattributed"))])
        self.assertEqual(hook["runs"], {
            "baseline": {"runs": 6, "runs_with_hook_log": 0, "at_hook_limit": 0,
                         "at_shared_cap": 0},
            "treatment": {"runs": 6, "runs_with_hook_log": 2, "at_hook_limit": 1,
                          "at_shared_cap": 1}})
        self.assertEqual(pub["hook_blocks"]["summary"]["treatment"]["total"], 6)

        self.assertIn("### Grounding hook", text)
        self.assertIn("| C01 | 1 | omitted | 1 / 1 / 0 / 0 |", text)
        self.assertIn("| C01 | 2 | misattributed | 1 / 0 / 1 / 0 |", text)
        self.assertIn("| C02 | 1 | omitted | 0 / 0 / 0 / 2 |", text)
        self.assertIn("Baseline: no grounding-hook line in any of its 6 runs", text)
        self.assertNotIn("Baseline not caught", text)
        self.assertIn("| Treatment | 6 | 2 | 1 | 1 |", text)
        self.assertIn("| Baseline | 6 | 0 | 0 | 0 |", text)
        self.assertNotIn("Not reported here", text)
        # No figure name, value or hook message in public output.
        for leaked in ("roic_pct", "fcf_cum_12y_m", "tax_charge", "underlying", "2.31",
                       "working.md", "01_report"):
            self.assertNotIn(leaked, text)
            self.assertNotIn(leaked, public_text)

        c01 = [t for t in private["traps"] if t["case_id"] == "C01"]
        self.assertEqual([t["catches"]["treatment"]["caught_not_fixed"] for t in c01[:2]],
                         [0, 1])
        self.assertIsNone(c01[2]["catches"])  # S1 is stale: not reported
        runs = private["cases"]["C01"]["treatment"]
        self.assertEqual([r["grounding"] for r in runs], [
            {"lines": 4, "blocks": 3, "named": ["fcf_m", "roic_pct"], "at_hook_limit": True,
             "at_shared_cap": False, "warnings": []},
            {"lines": 2, "blocks": 1, "named": ["fcf_cum_12y_m", "fcf_m"],
             "at_hook_limit": False, "at_shared_cap": True, "warnings": []}])
        self.assertEqual(private["hook_runs"]["treatment"]["at_hook_limit"], 1)


class HookEvidenceEdges(unittest.TestCase):
    """Review fixes on #148: report-only evidence degrades, never refuses or over-counts."""

    def run_dir(self, tmp, log=None, activity=(), result_subtype="success"):
        d = Path(tmp) / "r20200101T000000Z-0000abcd"
        d.mkdir()
        (d / "record.json").write_text(json.dumps(
            {"schema": 1, "telemetry": {}, "activity": list(activity)}), encoding="utf-8")
        (d / "transcript.jsonl").write_text(
            json.dumps({"type": "result", "subtype": result_subtype}) + "\n", encoding="utf-8")
        if log is not None:
            (d / "addition-log.jsonl").write_text(log, encoding="utf-8")
        return d

    def test_a_run_ending_at_max_turns_after_a_block_is_not_the_shared_cap(self):
        with support.TempDir() as tmp:
            d = self.run_dir(tmp, activity=[stop(3)], result_subtype="error_max_turns")
            self.assertFalse(margin.grounding_evidence("r", d)["at_shared_cap"])
        with support.TempDir() as tmp:
            d = self.run_dir(tmp, activity=[stop(3)])
            self.assertTrue(margin.grounding_evidence("r", d)["at_shared_cap"])

    def test_an_unreadable_addition_log_is_no_hook_log_with_a_warning(self):
        with support.TempDir() as tmp:
            d = self.run_dir(tmp)
            (d / "addition-log.jsonl").mkdir()  # a directory: read_bytes raises
            g = margin.grounding_evidence("r", d)
            self.assertEqual((g["lines"], g["warnings"]), (0, ["addition log unreadable"]))

    def test_an_unreadable_record_degrades_instead_of_refusing(self):
        with support.TempDir() as tmp:
            d = self.run_dir(tmp)
            (d / "record.json").write_text("{not json", encoding="utf-8")
            g = margin.grounding_evidence("r", d)
            self.assertFalse(g["at_shared_cap"])
            self.assertIn("activity unreadable", g["warnings"])

    def test_an_unknown_input_item_names_no_figure_even_if_it_spells_one(self):
        self.assertEqual(margin.figures_named("input 'x, roic_pct: y' is not one of the inputs"),
                         set())
        self.assertEqual(margin.figures_named("roic_pct: no line for tax_charge"), {"roic_pct"})


class ParseFreeze(unittest.TestCase):
    """``experiment.parse_freeze`` tells the rules' blocks apart."""

    def test_a_sign_flip_block_may_not_name_its_rule(self):
        text = "## Parameters\n\n```yaml\nexperiment: x\nrule: sign_flip\ncases: 3\n```\n"
        with self.assertRaises(ValueError) as cm:
            experiment.parse_freeze(text)
        self.assertIn("rule must be margin, or absent", str(cm.exception))


if __name__ == "__main__":
    unittest.main()
