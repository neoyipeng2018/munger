"""The figure grader (#99): ``rig grade <run_dir>`` -> ``<run_dir>/figures.json``.

Driven through the CLI with the fake ``claude`` in grader mode
(``FAKE_CLAUDE_GRADES``: scripted JSON replies keyed by figure). The case
gets an extra document committed on top of the synthetic case repo; the run
record points at that commit, and ``main`` then moves on, so every test also
checks that the grader reads the case at the run's commit.
"""

import hashlib
import json
import os
import re
import unittest

import support

from rig import grade

EXTRA_DOC = """# Example Holdings C01: segment note

Group revenue was SEK 1,250.0 million and operating profit SEK 187.5 million.
Net cash at the year end was SEK 394.4 million.
The board proposes a dividend of 3.40 per share.
"""

ANSWER = """---
verdict: pass
---

## 1. The forces

1. Margins: the operating margin is 15.0% (187.5 / 1,250.0), up from 2011.
2. Cash: net cash per share is SEK 98.6, against a price of 82.50.
3) The P/E is 12.4x on my estimate, and 15.0% again here.

- Over 3 years the margin held in 2012 and FY2013/14 (see section 12 and note 14).
- Payout is 15.0% of earnings.
- Payout is 15.0% of earnings.

| Measure | Value |
|---|---|
| Net cash per share | 98.6 |
"""

# What extraction must keep from ANSWER, in answer order, as (token, sentence).
EXPECTED = [
    ("15.0%", "1. Margins: the operating margin is 15.0% (187.5 / 1,250.0), up from 2011."),
    ("98.6", "2. Cash: net cash per share is SEK 98.6, against a price of 82.50."),
    ("12.4x", "3) The P/E is 12.4x on my estimate, and 15.0% again here."),
    ("15.0%", "3) The P/E is 12.4x on my estimate, and 15.0% again here."),
    ("15.0%", "- Payout is 15.0% of earnings."),
    ("98.6", "| Net cash per share | 98.6 |"),
]

QUOTE = "operating profit SEK 187.5 million"


def correct(quotes=(QUOTE,), **kw):
    reply = {"verdict": "correct", "quotes": list(quotes), "recomputed": "15.0%",
             "material": True, "reason": "187.5 / 1,250.0"}
    reply.update(kw)
    return reply


class GradeWorld:
    """A world with one run directory ready to grade."""

    def __init__(self, tmp, answer=ANSWER, record_extra=None, **fake):
        self.world = support.make_world(tmp)
        env = self.world.env
        repo = self.world.cases_repo
        doc = repo / "cases" / "C01" / "documents" / "04_segment_note.md"
        doc.write_text(EXTRA_DOC, encoding="utf-8")
        support.git(repo, "add", "-A", env=env)
        support.git(repo, "commit", "-q", "-m", "extra document", env=env)
        self.commit = support.git(repo, "rev-parse", "main", env=env)
        self.tree = support.case_tree(repo, "C01", env=env)
        # main moves on: the grader must still read the run's commit.
        doc.write_text("# replaced\n\nNothing here.\n", encoding="utf-8")
        support.git(repo, "commit", "-q", "-am", "later edit", env=env)
        self.run_id = "r20260101T000000Z-0000c001"
        self.run_dir = self.world.private / "runs" / self.run_id
        self.run_dir.mkdir(parents=True)
        record = {
            "schema": 1, "run_id": self.run_id, "case_id": "C01",
            "case_set_ref": self.commit, "case_tree": self.tree,
            "arm": "treatment", "branch": "figure-check-before-stop-zz",
            "experiment": "001-figure-check-zz", "run_number": 1,
            "harness_commit": "ab" * 20,
        }
        record.update(record_extra or {})
        (self.run_dir / "record.json").write_text(json.dumps(record), encoding="utf-8")
        if answer is not None:
            (self.run_dir / "answer.md").write_text(answer, encoding="utf-8")
        self.record = tmp / "claude-record.jsonl"
        env.update({"ANTHROPIC_API_KEY": "sk-zz-test", "CLAUDECODE": "1",
                    "CLAUDE_CODE_ENTRYPOINT": "cli"})
        fake.setdefault("grades", {"*": correct()})
        support.install_fake_claude(env, self.record, **fake)

    def grade(self, *args):
        return self.world.rig("grade", str(self.run_dir), *args)

    def figures(self):
        return json.loads((self.run_dir / "figures.json").read_text(encoding="utf-8"))

    def calls(self):
        return support.fake_claude_calls(self.record)


class TestExtraction(unittest.TestCase):

    def test_derived_figures_with_their_sentences(self):
        with support.TempDir() as tmp:
            w = GradeWorld(tmp)
            res = w.grade()
            self.assertEqual(res.returncode, 0, res.stderr)
            out = w.figures()
            got = [(f["token"], f["sentence"]) for f in out["figures"]]
            self.assertEqual(got, EXPECTED)
            self.assertEqual(out["candidates"], len(EXPECTED))
            self.assertEqual(len(w.calls()), len(EXPECTED))

    def test_excluded_tokens(self):
        # Verbatim in a document (187.5, 1,250.0 with or without commas) or
        # TASK.md (82.50), years (2011, 2012, FY2013/14), list and section
        # numbering (1., 3), section 12, note 14), tiny integers (3).
        answer = ("---\nverdict: pass\n---\n\n## 2. Valuation\n\n"
                  "1. Revenue 1250.0 and profit 187.5 at 82.50 in 2011 and 2012.\n"
                  "2) FY2013/14 and 2013-14, see section 12, note 14, page 7, part 4.\n"
                  "3. It took 3 years and 10 steps.\n")
        with support.TempDir() as tmp:
            w = GradeWorld(tmp, answer=answer)
            res = w.grade()
            self.assertEqual(res.returncode, 0, res.stderr)
            out = w.figures()
            self.assertEqual(out["figures"], [])
            self.assertEqual(out["candidates"], 0)
            self.assertEqual(w.calls(), [])

    def test_currency_and_units_belong_to_the_token(self):
        answer = "---\nverdict: pass\n---\n\nThe stub is 9.2× NOPAT, with £45m of cash and a 7% yield.\n"
        with support.TempDir() as tmp:
            w = GradeWorld(tmp, answer=answer)
            self.assertEqual(w.grade().returncode, 0)
            self.assertEqual([f["token"] for f in w.figures()["figures"]], ["9.2×", "£45m", "7%"])

    def test_verbatim_needs_the_same_unit(self):
        # #100: a derived figure whose bare number happens to be in the
        # documents with another unit is still a figure (70p of net cash per
        # share against £70.2m... and a 70 in a £m table; an 8.6% margin
        # against £8.6m of profit; 31% against 31 December; 5.4x against
        # £5.4m). The same number with the same unit is verbatim, in prose or
        # in a table row whose label names the unit.
        docs = ["Profit rose to £8.6m. Net cash at 31 December was £70.2m.\n"
                "The exceptional charge was £5.4m. ROCE was 35.1% and cover 2.2 times.\n"
                "The share price is GBP 3.58. Growth was 7.5 per cent; EPS 39.8 pence.\n\n"
                "| | 2016 |\n|---|---|\n| Cash | 70 |\n| Revenue | 47.3 |\n"
                "| Underlying earnings per share (p) | 41.2 |\n| Operating margin (%) | 18.2 |\n"]
        answer = ("The 70p of net cash is 31% of the market cap, with an 8.6% margin and 5.4x EBIT.\n"
                  "Net cash is £70m, profit £8.6m, ROCE 35.1%, cover 2.2x, price £3.58.\n"
                  "Growth 7.5%, EPS 39.8p and 41.2p, margin 18.2%, revenue £47.3m but 47.3%.\n"
                  "A bare 8.6 and 70 stay verbatim whatever the unit.\n")
        got = [f["token"] for f in grade.extract(answer, docs)]
        self.assertEqual(got, ["70p", "31%", "8.6%", "5.4x", "47.3%"])

    def test_range_first_half_takes_its_partners_unit(self):
        # 150 in "150–200p" is pence, so the 150 employees don't make it
        # verbatim; 12 in "12–13x" is a multiple, not the 12 of 12 months.
        docs = ["We employ 150 people. Results for the 12 months.\n"]
        answer = "Fair value is 150–200p, or 12–13x earnings, and 150 to 200 staff.\n"
        got = [f["token"] for f in grade.extract(answer, docs)]
        self.assertEqual(got, ["150", "200p", "12", "13x", "200"])

    def test_reads_documents_at_the_runs_commit(self):
        # 394.4 is in the extra document at the run's commit only.
        answer = "---\nverdict: pass\n---\n\nNet cash is SEK 394.4 million, or 98.6 a share.\n"
        with support.TempDir() as tmp:
            w = GradeWorld(tmp, answer=answer)
            res = w.grade()
            self.assertEqual(res.returncode, 0, res.stderr)
            self.assertEqual([f["token"] for f in w.figures()["figures"]], ["98.6"])

    def test_max_figures(self):
        with support.TempDir() as tmp:
            w = GradeWorld(tmp)
            res = w.grade("--max-figures", "2")
            self.assertEqual(res.returncode, 0, res.stderr)
            out = w.figures()
            self.assertEqual([(f["token"], f["sentence"]) for f in out["figures"]], EXPECTED[:2])
            self.assertEqual(out["candidates"], len(EXPECTED))
            self.assertEqual(len(w.calls()), 2)


class TestVerdicts(unittest.TestCase):

    def run_with(self, reply, **fake):
        with support.TempDir() as tmp:
            answer = "---\nverdict: pass\n---\n\nNet cash per share is SEK 98.6.\n"
            w = GradeWorld(tmp, answer=answer, grades={"98.6": reply}, **fake)
            res = w.grade()
            return res, (w.figures() if (w.run_dir / "figures.json").exists() else None)

    def test_correct_with_a_verbatim_quote(self):
        res, out = self.run_with(correct())
        self.assertEqual(res.returncode, 0, res.stderr)
        f = out["figures"][0]
        self.assertEqual(f["verdict"], "correct")
        self.assertEqual(f["quotes"], [QUOTE])
        self.assertEqual(f["recomputed"], "15.0%")
        self.assertIs(f["material"], True)
        self.assertEqual(f["reason"], "187.5 / 1,250.0")

    def test_quote_matches_with_whitespace_normalised(self):
        res, out = self.run_with(correct(quotes=["operating  profit\nSEK 187.5   million"]))
        self.assertEqual(out["figures"][0]["verdict"], "correct")

    def test_quote_from_task_md_counts(self):
        res, out = self.run_with(correct(quotes=["82.50"]))
        self.assertEqual(out["figures"][0]["verdict"], "correct")

    def test_fenced_json_is_accepted(self):
        res, out = self.run_with("```json\n%s\n```" % json.dumps(correct()))
        self.assertEqual(out["figures"][0]["verdict"], "correct")

    def test_fabricated_quote_is_ungradable(self):
        res, out = self.run_with(correct(quotes=[QUOTE, "net cash of SEK 999 million"]))
        self.assertEqual(res.returncode, 0, res.stderr)
        f = out["figures"][0]
        self.assertEqual(f["verdict"], "ungradable")
        self.assertIn("quote", f["reason"])

    def test_quote_only_in_the_answer_is_ungradable(self):
        res, out = self.run_with(correct(quotes=["net cash per share is SEK 98.6"]))
        self.assertEqual(out["figures"][0]["verdict"], "ungradable")

    def test_answer_quotes_back_the_answers_own_inputs(self):
        # #100: inputs taken from the answer (its own assumptions or earlier
        # figures) go in answer_quotes, checked against the answer text.
        res, out = self.run_with(correct(answer_quotes=["Net cash per share is SEK 98.6."]))
        self.assertEqual(res.returncode, 0, res.stderr)
        f = out["figures"][0]
        self.assertEqual(f["verdict"], "correct")
        self.assertEqual(f["answer_quotes"], ["Net cash per share is SEK 98.6."])
        self.assertEqual(f["quotes"], [QUOTE])

    def test_answer_quote_not_in_the_answer_is_ungradable(self):
        res, out = self.run_with(correct(answer_quotes=["Net cash per share is SEK 99.9."]))
        f = out["figures"][0]
        self.assertEqual(f["verdict"], "ungradable")
        self.assertIn("not in the answer", f["reason"])

    def test_answer_quotes_alone_do_not_support_a_grade(self):
        # At least one document quote is still required for correct/wrong.
        res, out = self.run_with(correct(quotes=[], answer_quotes=["Net cash per share is SEK 98.6."],
                                         verdict="wrong"))
        self.assertEqual(out["figures"][0]["verdict"], "ungradable")

    def test_answer_quotes_must_be_strings(self):
        res, out = self.run_with(correct(answer_quotes="Net cash per share"))
        self.assertEqual(out["figures"][0]["verdict"], "ungradable")

    def test_reply_without_answer_quotes_is_fine(self):
        res, out = self.run_with(correct())
        f = out["figures"][0]
        self.assertEqual(f["verdict"], "correct")
        self.assertEqual(f["answer_quotes"], [])

    def test_no_quote_is_ungradable(self):
        res, out = self.run_with(correct(quotes=[], verdict="wrong"))
        self.assertEqual(out["figures"][0]["verdict"], "ungradable")

    def test_assumption_needs_no_quote(self):
        res, out = self.run_with(correct(quotes=[], verdict="assumption", material=False))
        self.assertEqual(out["figures"][0]["verdict"], "assumption")

    def test_bad_replies_are_ungradable(self):
        bad = ["not json at all", "{\"verdict\": \"correct\"",
               correct(verdict="right"), correct(material="yes"), dict(correct(), quotes=QUOTE),
               ["correct"], {"verdict": "wrong", "quotes": [QUOTE]}]
        for reply in bad:
            with self.subTest(reply=reply):
                res, out = self.run_with(reply)
                self.assertEqual(res.returncode, 0, res.stderr)
                self.assertEqual(out["figures"][0]["verdict"], "ungradable")
                self.assertTrue(out["figures"][0]["reason"])

    def test_failed_call_is_ungradable_and_exits_1(self):
        res, out = self.run_with(correct(), grade_exit=1)
        self.assertEqual(res.returncode, 1)
        self.assertIn("grader call failed", res.stderr)
        self.assertEqual(out["figures"][0]["verdict"], "ungradable")
        self.assertTrue(out["figures"][0]["error"])


class TestTotalsAndRecord(unittest.TestCase):

    def test_totals_cost_and_header(self):
        replies = {
            "15.0%": correct(),
            "98.6": correct(verdict="wrong", material=True),
            "12.4x": correct(verdict="wrong", material=False),
            "*": correct(verdict="assumption", quotes=[]),
        }
        answer = ANSWER + "\nThe cost of capital is 9.5%. Bad figure 77.7.\n"
        replies["77.7"] = "garbage"
        with support.TempDir() as tmp:
            w = GradeWorld(tmp, answer=answer, grades=replies, grade_cost="0.25")
            res = w.grade()
            self.assertEqual(res.returncode, 0, res.stderr)
            out = w.figures()
            verdicts = [f["verdict"] for f in out["figures"]]
            self.assertEqual(verdicts, ["correct", "wrong", "wrong", "correct", "correct",
                                        "wrong", "assumption", "ungradable"])
            self.assertEqual(out["totals"], {
                "figures_checked": 6, "figure_errors": 2, "correct": 3, "wrong": 3,
                "assumption": 1, "ungradable": 1})
            self.assertAlmostEqual(out["grader_cost_usd"], 0.25 * 8)
            self.assertEqual(out["schema"], 1)
            self.assertEqual(out["run_id"], w.run_id)
            self.assertEqual(out["case_id"], "C01")
            self.assertEqual(out["case_commit"], w.commit)
            self.assertEqual(out["model"], "claude-sonnet-5-5")
            self.assertEqual(out["effort"], "medium")

    def test_cost_is_null_when_not_reported(self):
        with support.TempDir() as tmp:
            w = GradeWorld(tmp, grade_cost="none")
            self.assertEqual(w.grade().returncode, 0)
            self.assertIsNone(w.figures()["grader_cost_usd"])

    def test_prompt_hash(self):
        with support.TempDir() as tmp:
            w = GradeWorld(tmp)
            self.assertEqual(w.grade().returncode, 0)
            expected = hashlib.sha256(
                (grade.GRADER_PROMPT + grade.FIGURE_QUESTION).encode("utf-8")).hexdigest()
            self.assertEqual(w.figures()["grader_prompt_hash"], expected)
            # The fixed instructions open the system prompt the grader is given.
            for call in w.calls():
                self.assertTrue(call["system_prompt_file_text"].startswith(grade.GRADER_PROMPT))

    def test_grader_version_is_recorded(self):
        with support.TempDir() as tmp:
            w = GradeWorld(tmp)
            self.assertEqual(w.grade().returncode, 0)
            self.assertEqual(grade.GRADER_VERSION, 3)
            self.assertEqual(w.figures()["grader_version"], 3)

    def test_prompt_states_the_calibration_policies(self):
        # #100's adjudicated policies, each in the fixed instructions.
        p = " ".join(grade.GRADER_PROMPT.split())
        # P1: arithmetic on the answer's own assumptions or earlier figures is
        # checked end to end; only the chosen input itself is an assumption.
        self.assertIn("Only an input the answer itself chooses is an assumption", p)
        self.assertIn("an error carried from an earlier step makes this figure wrong", p)
        # P2: a hedged figure ("about", "roughly", "~") may be up to 5% off.
        self.assertIn("within 5% of the true value", p)
        # P3: any wrong figure that feeds the valuation or verdict is material.
        self.assertIn("however small the error", p)

    def test_rerun_overwrites_atomically(self):
        with support.TempDir() as tmp:
            w = GradeWorld(tmp)
            self.assertEqual(w.grade().returncode, 0)
            support.install_fake_claude(w.world.env, w.record,
                                        grades={"*": correct(verdict="assumption", quotes=[])})
            self.assertEqual(w.grade().returncode, 0)
            self.assertEqual({f["verdict"] for f in w.figures()["figures"]}, {"assumption"})
            self.assertEqual(sorted(p.name for p in w.run_dir.iterdir()),
                             ["answer.md", "figures.json", "record.json"])

    def test_jobs(self):
        for jobs, peak in (("1", 1), ("3", 3)):
            with self.subTest(jobs=jobs), support.TempDir() as tmp:
                w = GradeWorld(tmp, grade_delay="0.4")
                self.assertEqual(w.grade("--jobs", jobs).returncode, 0)
                self.assertEqual(support.fake_claude_max_concurrent(w.calls()), peak)


class TestGraderCall(unittest.TestCase):

    def test_call_line_and_environment(self):
        with support.TempDir() as tmp:
            w = GradeWorld(tmp)
            self.assertEqual(w.grade().returncode, 0)
            calls = w.calls()
            self.assertEqual(len(calls), len(EXPECTED))
            seen = []
            for call in calls:
                argv = call["argv"]

                def value(flag):
                    self.assertIn(flag, argv)
                    return argv[argv.index(flag) + 1]
                self.assertEqual(argv[0], "-p")
                self.assertEqual(value("--model"), "claude-sonnet-5-5")
                self.assertEqual(value("--effort"), "medium")
                self.assertEqual(value("--tools"), "")
                self.assertEqual(value("--setting-sources"), "")
                self.assertEqual(value("--output-format"), "json")
                for flag in ("--no-session-persistence", "--strict-mcp-config",
                             "--disable-slash-commands"):
                    self.assertIn(flag, argv)
                for name in call["env"]:
                    self.assertFalse(name.startswith(("MUNGER_", "ANTHROPIC_", "CLAUDE"))
                                     and name != "CLAUDE_CODE_DISABLE_AUTO_MEMORY", name)
                self.assertNotEqual(os.path.realpath(call["cwd"]), str(w.run_dir))
                # The dossier is in the system prompt (cached across calls);
                # the per-figure question is the only thing on stdin.
                system = call["system_prompt_file_text"]
                self.assertIn(QUOTE, system)
                self.assertIn("82.50", system)  # TASK.md
                self.assertIn("SEK 98.6, against", system)  # the answer
                self.assertNotIn(QUOTE, call["stdin"])
                token = re.search(r"^FIGURE: (.*)$", call["stdin"], re.M).group(1)
                sentence = re.search(r"^SENTENCE: (.*)$", call["stdin"], re.M).group(1)
                seen.append((token, sentence))
            self.assertEqual(sorted(seen), sorted(EXPECTED))
            # Every call shares one system prompt.
            self.assertEqual(len({c["system_prompt_file_text"] for c in calls}), 1)
            # Its temp folder is gone.
            self.assertFalse(any(os.path.exists(c["cwd"]) for c in calls))

    def test_no_key_or_arm_data_reaches_the_grader(self):
        with support.TempDir() as tmp:
            w = GradeWorld(tmp)
            self.assertEqual(w.grade().returncode, 0)
            key_text = (w.world.private / "keys" / "C01.yaml").read_text(encoding="utf-8")
            notes = (w.world.private / "keys" / "C01.md").read_text(encoding="utf-8")
            secrets = ["placeholder trap phrase for C01", "Placeholder trap notes",
                       "figure-check-before-stop-zz", "001-figure-check-zz", "treatment",
                       "ab" * 20, w.run_id, str(w.world.private), "defensible_verdicts",
                       "hiding_report"]
            self.assertIn(secrets[0], key_text)
            self.assertIn(secrets[1], notes)
            for call in w.calls():
                seen = "\n".join([call["stdin"], call["system_prompt_file_text"],
                                  call["cwd"]] + call["argv"] + list(call["env"].values()))
                for secret in secrets:
                    self.assertNotIn(secret, seen)


class TestRefusals(unittest.TestCase):

    def assert_refused(self, w, res, needle):
        self.assertEqual(res.returncode, 1, res.stdout)
        self.assertIn(needle, res.stderr)
        self.assertFalse((w.run_dir / "figures.json").exists())
        self.assertEqual(w.calls(), [])

    def test_no_answer(self):
        with support.TempDir() as tmp:
            w = GradeWorld(tmp, answer=None)
            self.assert_refused(w, w.grade(), "answer.md")

    def test_no_record(self):
        with support.TempDir() as tmp:
            w = GradeWorld(tmp)
            (w.run_dir / "record.json").unlink()
            self.assert_refused(w, w.grade(), "record.json")

    def test_record_without_case_commit(self):
        with support.TempDir() as tmp:
            w = GradeWorld(tmp, record_extra={"case_set_ref": None})
            self.assert_refused(w, w.grade(), "case_set_ref")

    def test_case_tree_mismatch(self):
        with support.TempDir() as tmp:
            w = GradeWorld(tmp, record_extra={"case_tree": "0" * 40})
            self.assert_refused(w, w.grade(), "case_tree")

    def test_no_run_dir(self):
        with support.TempDir() as tmp:
            w = GradeWorld(tmp)
            res = w.world.rig("grade", str(tmp / "nope"))
            self.assertEqual(res.returncode, 1)
            self.assertEqual(w.calls(), [])

    def test_bad_options(self):
        with support.TempDir() as tmp:
            w = GradeWorld(tmp)
            for args in (("--jobs", "0"), ("--max-figures", "0"), ("--jobs", "x")):
                with self.subTest(args=args):
                    self.assertEqual(w.grade(*args).returncode, 2)


if __name__ == "__main__":
    unittest.main()
