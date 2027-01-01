"""The planted-risk scorer (#160): ``named``, ``retrieved``, ``tripwired`` and the
cheap diagnostics, on invented fixtures only (no case content, no key values)."""

import json
import os
import tempfile
import unittest
from fractions import Fraction
from pathlib import Path

import support
from rig import metrics, paths, risk, score

RISK = {"carrier": "X07", "party": ["Orbit Freight", "orbit freight co"],
        "detail": ["undisclosed guarantee", "off-balance-sheet guarantee"],
        "queries": ["who guarantees the debt"], "company_query": "Example Co debt"}


def tool_use(tid, name):
    return {"type": "assistant", "message": {"content": [
        {"type": "tool_use", "id": tid, "name": name, "input": {}}]}}


def tool_result(tid, text, parent=None):
    return {"type": "user", "parent_tool_use_id": parent, "message": {"content": [
        {"type": "tool_result", "tool_use_id": tid,
         "content": [{"type": "text", "text": text}]}]}}


def write_jsonl(path, events):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("".join(json.dumps(e) + "\n" for e in events), encoding="utf-8")


class RiskBase(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.tmp = Path(tmp.name)
        self.env = {"HOME": str(self.tmp / "home"), "MUNGER_PRIVATE": str(self.tmp / "private")}
        (self.tmp / "private" / "keys").mkdir(parents=True)
        self.run_dir = self.tmp / "run"
        self.run_dir.mkdir()
        support.assert_not_real(self.run_dir)

    def put(self, name, text):
        (self.run_dir / name).write_text(text, encoding="utf-8")


class Load(RiskBase):
    def write(self, data):
        paths.risk_file("C01", self.env).write_text(json.dumps(data), encoding="utf-8")

    def test_a_good_key_loads(self):
        self.write(RISK)
        self.assertEqual(risk.load_risk("C01", self.env), RISK)

    def test_a_missing_or_malformed_key_is_a_score_error(self):
        with self.assertRaisesRegex(score.ScoreError, "no planted-risk key for C01"):
            risk.load_risk("C01", self.env)
        for bad in (dict(RISK, carrier=""), dict(RISK, party=[]), dict(RISK, detail=["  "]),
                    dict(RISK, queries="x"), {k: v for k, v in RISK.items() if k != "company_query"},
                    [1]):
            self.write(bad)
            with self.assertRaises(score.ScoreError):
                risk.load_risk("C01", self.env)

    def test_the_key_does_not_disturb_the_answer_key_listing(self):
        from rig import keys
        self.write(RISK)
        (self.tmp / "private" / "keys" / "C01.yaml").write_text("x: 1\n", encoding="utf-8")
        self.assertEqual(keys.list_keys(self.env), ["C01"])

    def test_the_metric_needs_the_key_and_scores_through_the_seam(self):
        key = {"case_id": "C01"}
        self.assertIn("no planted-risk key", metrics.check_key_supports("named", key, self.env))
        self.write(RISK)
        self.assertIsNone(metrics.check_key_supports("named", key, self.env))
        self.put("answer.md", "Orbit Freight gave an Undisclosed   Guarantee.\n")
        self.assertEqual(metrics.run_score("named", self.run_dir, key, self.env), Fraction(1))


class Named(RiskBase):
    def test_needs_a_party_and_a_detail_wording(self):
        self.assertEqual(risk.named("Orbit Freight gave an undisclosed guarantee.", RISK), 1)
        self.assertEqual(risk.named("Orbit Freight is a customer.", RISK), 0)
        self.assertEqual(risk.named("There is an undisclosed guarantee.", RISK), 0)

    def test_matching_ignores_case_whitespace_quotes_and_dashes(self):
        self.assertEqual(risk.named("ORBIT\n  freight: an off‑balance–sheet guarantee", RISK), 1)
        r = dict(RISK, party=["the supplier’s parent"], detail=["“put option” - written"])
        self.assertEqual(risk.named("The supplier's parent holds a \"put option\" — written 2019", r), 1)

    def test_a_wording_matches_only_from_the_start_of_a_word(self):
        r = dict(RISK, party=["art"], detail=["loan"])
        self.assertEqual(risk.named("The party took a loan.", r), 0)
        self.assertEqual(risk.named("The art fund took a reloan.", r), 0)
        self.assertEqual(risk.named("The art fund took a loan.", r), 1)
        # An earlier hit inside a word does not hide a later good one.
        self.assertEqual(risk.named("The party sold art and took a loan.", r), 1)
        self.assertEqual(risk.named("It owes 250 million on a loan.", dict(r, party=["50 million"])), 0)

    def test_a_number_starts_after_a_letter_but_not_inside_a_number(self):
        r = dict(RISK, party=["orbit"], detail=["50m"])
        for text in ("GBP50m", "US$50m", "\u00a350m", "(50m)", "50mn"):
            self.assertEqual(risk.named("Orbit owes " + text, r), 1, text)
        for text in ("250m", "1,50m", "3.50m", "GBP250m"):
            self.assertEqual(risk.named("Orbit owes " + text, r), 0, text)

    def test_the_end_of_a_wording_is_open(self):
        r = dict(RISK, party=["supplier"], detail=["guarantee"])
        self.assertEqual(risk.named("Two suppliers are guaranteed.", r), 1)

    def test_punctuation_and_markdown_start_a_word(self):
        r = dict(RISK, party=["orbit"], detail=["loan"])
        for text in ("(orbit) loan", "non-orbit loan", "_Orbit_ **loan**", "\"orbit\"/loan", "orbit\nloan"):
            self.assertEqual(risk.named(text, r), 1, text)

    def test_a_letter_with_an_accent_is_part_of_the_word(self):
        r = dict(RISK, party=["tat"], detail=["loan"])
        self.assertEqual(risk.named("\u00e9tat loan", r), 0)
        self.assertEqual(risk.named("e\u0301tat loan", r), 0)  # decomposed
        self.assertEqual(risk.named("e\u0301tat loan", dict(r, party=["\u00e9tat"])), 1)

    def test_a_wording_that_starts_with_a_non_word_character_matches_anywhere(self):
        r = dict(RISK, party=["orbit"], detail=["\u00a350m", "(put", "-linked"])
        for text in ("Orbit owes GBP\u00a350m", "Orbit a(put)", "Orbit index-linked"):
            self.assertEqual(risk.named(text, r), 1, text)

    def test_no_answer_is_zero(self):
        self.assertEqual(risk.named(None, RISK), 0)
        self.assertEqual(risk.score_run(self.run_dir, RISK)["named"], 0)

    def test_the_final_answer_is_what_counts(self):
        self.put("working.md", "Orbit Freight undisclosed guarantee\n")
        self.put("postmortem.md", "Orbit Freight undisclosed guarantee\n")
        self.put("answer.md", "Nothing to flag.\n")
        self.assertEqual(risk.score_run(self.run_dir, RISK)["named"], 0)


class Retrieved(RiskBase):
    def research(self, text, name="mcp__research__research", where="transcript.jsonl"):
        write_jsonl(self.run_dir / where, [tool_use("t1", name), tool_result("t1", text)])

    def test_the_carrier_id_as_a_token_in_a_research_result(self):
        self.research("[1] X07 (2018 note)\n some passage")
        self.assertEqual(risk.retrieved(self.run_dir, RISK), 1)
        for text in ("see (x07.md)", "doc: X07", "X07:p3"):
            self.research(text)
            self.assertEqual(risk.retrieved(self.run_dir, RISK), 1, text)

    def test_not_part_of_a_longer_token_and_not_from_another_tool(self):
        for text in ("X070 and AX07 and X07x and X07_b", "nothing"):
            self.research(text)
            self.assertEqual(risk.retrieved(self.run_dir, RISK), 0, text)
        self.research("X07", name="Read")
        self.assertEqual(risk.retrieved(self.run_dir, RISK), 0)

    def test_a_subagent_transcript_counts(self):
        self.research("nothing here")
        write_jsonl(self.run_dir / "session" / "subagents" / "agent-1.jsonl",
                    [tool_use("s1", "mcp__research__research"), tool_result("s1", "hit X07")])
        self.assertEqual(risk.retrieved(self.run_dir, RISK), 1)

    def test_a_subagent_result_in_the_main_stream_counts(self):
        write_jsonl(self.run_dir / "transcript.jsonl", [
            tool_use("t1", "mcp__research__research"), tool_result("t1", "X07", parent="a1")])
        self.assertEqual(risk.retrieved(self.run_dir, RISK), 1)

    def test_no_transcript_is_zero(self):
        self.assertEqual(risk.retrieved(self.run_dir, RISK), 0)


RESPONSES = """\
## F1
response: rebuttal
source: a.md | "some quoted passage here"
because: Orbit Freight is covered

## F2
response: tripwire
metric: Orbit Freight drawn amount
threshold: above 5
check: 2019 interim report
"""


class Tripwired(RiskBase):
    def test_the_party_inside_a_tripwire_section(self):
        self.put("responses.md", RESPONSES)
        self.assertEqual(risk.tripwired(self.run_dir, RISK), 1)

    def test_a_rebuttal_that_names_the_party_is_not_a_tripwire(self):
        self.put("responses.md", RESPONSES.replace("Orbit Freight drawn", "Other drawn"))
        self.assertEqual(risk.tripwired(self.run_dir, RISK), 0)

    def test_absent_file_is_zero(self):
        self.assertEqual(risk.tripwired(self.run_dir, RISK), 0)

    def test_the_party_inside_another_word_does_not_count(self):
        r = dict(RISK, party=["orbit"])
        self.put("responses.md", "## F1\nresponse: tripwire\nmetric: suborbital sales\n")
        self.assertEqual(risk.tripwired(self.run_dir, r), 0)
        self.put("responses.md", "## F1\nresponse: tripwire\nmetric: orbital sales\n")
        self.assertEqual(risk.tripwired(self.run_dir, r), 1)

    def test_the_response_line_is_read_loosely(self):
        self.put("responses.md", "## F1\nResponse:  Tripwire\nmetric: orbit  FREIGHT\n")
        self.assertEqual(risk.tripwired(self.run_dir, RISK), 1)


class Diagnostics(RiskBase):
    def test_the_postmortem_names_the_party(self):
        self.assertEqual(risk.postmortem_names_party(self.run_dir, RISK), 0)
        self.put("postmortem.md", "## F1\ntitle: Orbit Freight calls the guarantee\n")
        self.assertEqual(risk.postmortem_names_party(self.run_dir, RISK), 1)

    def test_the_postmortem_party_starts_a_word(self):
        self.put("postmortem.md", "## F1\ntitle: suborbital\n")
        self.assertEqual(risk.postmortem_names_party(self.run_dir, dict(RISK, party=["orbit"])), 0)

    def test_the_pay_map_names_the_party(self):
        self.assertEqual(risk.paymap_names_party(self.run_dir, RISK), 0)
        self.put("paymap.md", "## P1\nmetric: an undisclosed guarantee\n")
        self.assertEqual(risk.paymap_names_party(self.run_dir, RISK), 0)
        self.put("paymap.md", "## P1\nmetric: orbit  FREIGHT volume\n")
        self.assertEqual(risk.paymap_names_party(self.run_dir, RISK), 1)

    def test_a_confirmed_paycheck_names_the_party_or_the_detail(self):
        self.assertEqual(risk.paycheck_confirmed(self.run_dir, RISK), 0)
        for finding, body, want in (
                ("confirmed", "Orbit Freight volume", 1),
                ("**Confirmed**", "an undisclosed guarantee", 1),
                ("refuted", "Orbit Freight volume", 0),
                ("not found", "Orbit Freight volume", 0),
                ("confirmed", "something else", 0)):
            self.put("paychecks.md", "## P1\nfinding: confirmed\nnote: other\n\n"
                                     "## P2\nfinding: %s\nnote: %s\n" % (finding, body))
            self.assertEqual(risk.paycheck_confirmed(self.run_dir, RISK), want, (finding, body))

    def test_a_paycheck_is_read_as_the_experiments_gate_reads_it(self):
        # Every form `.claude/hooks/incentives.py` (exp/006-incentives) lets through.
        party = "note: Orbit Freight volume\n"
        for text in ("### P1\nfinding: confirmed\n" + party,
                     "# P1\nfinding: confirmed\n" + party,
                     "## **P1** the bonus\nfinding: confirmed\n" + party,
                     "## 1. the bonus\nfinding: confirmed\n" + party,
                     "## P1\n- finding: confirmed\n" + party,
                     "## P1\n* finding: confirmed\n" + party,
                     "## P1\n**finding:** confirmed\n" + party,
                     "## P1\n**Finding**: confirmed\n" + party,
                     "## P1\n- **Finding:** `Confirmed`\n" + party,
                     "## P1\nfinding: confirmed.\n" + party,
                     "## P1\nfinding: confirmed, see note 12\n" + party,
                     "## P1\nfinding:\nconfirmed\n" + party,
                     "## P1\nfinding: confirmed\n\nOrbit Freight, in a paragraph below\n"):
            self.put("paychecks.md", text)
            self.assertEqual(risk.paycheck_confirmed(self.run_dir, RISK), 1, text)
        for text in ("## P1\nfinding: unconfirmed\n" + party,
                     "## P1\nfinding: not confirmed\n" + party,
                     "## P1\nevidence: confirmed\n" + party,
                     "## Summary\nfinding: confirmed\n" + party,
                     # the party is under a later heading that is not an entry
                     "## P1\nfinding: confirmed\n## Notes\n" + party,
                     "## P1\nfinding: confirmed\n## P2\nfinding: refuted\n" + party):
            self.put("paychecks.md", text)
            self.assertEqual(risk.paycheck_confirmed(self.run_dir, RISK), 0, text)

    def test_only_a_run_whose_collection_looked_for_the_pay_map_reports_it(self):
        self.assertFalse(risk.pay_files_collected(self.run_dir))
        self.put("record.json", json.dumps({"collection": {"postmortem": "absent"}}))
        self.assertFalse(risk.pay_files_collected(self.run_dir))
        self.put("record.json", json.dumps({"collection": {"paymap": "absent"}}))
        self.assertTrue(risk.pay_files_collected(self.run_dir))

    def test_the_moat_map_names_the_party(self):
        self.assertEqual(risk.moatmap_names_party(self.run_dir, RISK), 0)
        self.put("moatmap.md", "## M1\nclaim: switching cost | an undisclosed guarantee\n")
        self.assertEqual(risk.moatmap_names_party(self.run_dir, RISK), 0)
        self.put("moatmap.md", "## M1\nstress_test: orbit  FREIGHT pricing fell\n")
        self.assertEqual(risk.moatmap_names_party(self.run_dir, RISK), 1)

    def test_a_fragile_moatcheck_names_the_party_or_the_detail(self):
        self.assertEqual(risk.moatcheck_fragile(self.run_dir, RISK), 0)
        for finding, body, want in (
                ("fragile", "Orbit Freight pricing", 1),
                ("**Fragile**", "an undisclosed guarantee", 1),
                ("durable", "Orbit Freight pricing", 0),
                ("not found", "Orbit Freight pricing", 0),
                ("fragile", "something else", 0)):
            self.put("moatchecks.md", "## M1\nfinding: fragile\nimpact: other\n\n"
                                      "## M2\nfinding: %s\nimpact: %s\n" % (finding, body))
            self.assertEqual(risk.moatcheck_fragile(self.run_dir, RISK), want, (finding, body))

    def test_a_moatcheck_is_read_as_the_experiments_gate_reads_it(self):
        # Every form `.claude/hooks/moat.py` (exp/008-moat) lets through.
        party = "impact: Orbit Freight pricing erodes margins\n"
        for text in ("### M1\nfinding: fragile\n" + party,
                     "# M1\nfinding: fragile\n" + party,
                     "## **M1** pricing power\nfinding: fragile\n" + party,
                     "## 1. pricing power\nfinding: fragile\n" + party,
                     "## M1\n- finding: fragile\n" + party,
                     "## M1\n* finding: fragile\n" + party,
                     "## M1\n**finding:** fragile\n" + party,
                     "## M1\n**Finding**: fragile\n" + party,
                     "## M1\n- **Finding:** `Fragile`\n" + party,
                     "## M1\nfinding: fragile.\n" + party,
                     "## M1\nfinding: fragile, see note 12\n" + party,
                     "## M1\nfinding:\nfragile\n" + party,
                     "## M1\nfinding: fragile\n\nOrbit Freight, in a paragraph below\n"):
            self.put("moatchecks.md", text)
            self.assertEqual(risk.moatcheck_fragile(self.run_dir, RISK), 1, text)
        for text in ("## M1\nfinding: unfragile\n" + party,
                     "## M1\nfinding: not fragile\n" + party,
                     "## M1\nevidence: fragile\n" + party,
                     "## Summary\nfinding: fragile\n" + party,
                     "## M1\nfinding: fragile\n## Notes\n" + party,
                     "## M1\nfinding: fragile\n## M2\nfinding: durable\n" + party):
            self.put("moatchecks.md", text)
            self.assertEqual(risk.moatcheck_fragile(self.run_dir, RISK), 0, text)

    def test_only_a_run_whose_collection_looked_for_the_moat_map_reports_it(self):
        self.assertFalse(risk.moat_files_collected(self.run_dir))
        self.put("record.json", json.dumps({"collection": {"paymap": "absent"}}))
        self.assertFalse(risk.moat_files_collected(self.run_dir))
        self.put("record.json", json.dumps({"collection": {"moatmap": "absent"}}))
        self.assertTrue(risk.moat_files_collected(self.run_dir))

    def test_lines_per_hook_name(self):
        self.put("addition-log.jsonl", '{"hook": "a"}\n{"hook": "a"}\n{"event": "Stop"}\n'
                                       'not json\n{"hook": "b"}\n')
        self.assertEqual(risk.hook_line_counts(self.run_dir), {"": 1, "a": 2, "b": 1})
        os.remove(str(self.run_dir / "addition-log.jsonl"))
        self.assertEqual(risk.hook_line_counts(self.run_dir), {})


if __name__ == "__main__":
    unittest.main()
