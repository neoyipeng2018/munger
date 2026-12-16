"""Verdict parsing and the defensible-verdict hit (#32; #20 stories 25, 58).

``rig.verdict.parse_verdict`` is the public parser the scorer, reporter and
shakedown use, so the format cases call it directly. ``rig score`` is driven
through the CLI for the end-to-end fields ``verdict`` and ``verdict_hit``.
Synthetic case C01's defensible set is ``pass``, ``too_hard``.
"""

import json
import os
import time
import unittest

import support
from rig import score, verdict
from rig.verdict import parse_verdict

BODY = "\n## 1. Forces\n\nThe verdict: buy would be wrong here.\n"


def answer(*block_lines, body=BODY):
    return "---\n" + "".join(l + "\n" for l in block_lines) + "---\n" + body


class ValidAnswers(unittest.TestCase):
    def test_each_value(self):
        for value in ("buy", "pass", "too_hard"):
            with self.subTest(value=value):
                self.assertEqual(parse_verdict(answer("verdict: " + value)), value)

    def test_extra_keys_are_ignored(self):
        text = answer("confidence: high", "verdict: pass", "fact: 'the lease renewal'")
        self.assertEqual(parse_verdict(text), "pass")

    def test_block_with_nothing_after_it(self):
        self.assertEqual(parse_verdict("---\nverdict: buy\n---"), "buy")

    def test_values_constant(self):
        self.assertEqual(verdict.VERDICTS, ("buy", "pass", "too_hard"))


class Missing(unittest.TestCase):
    def test_no_block(self):
        self.assertEqual(parse_verdict("verdict: buy\n\nI would buy.\n"), "missing")

    def test_empty_text(self):
        self.assertEqual(parse_verdict(""), "missing")

    def test_block_not_on_line_one(self):
        for prefix in ("\n", "# Answer\n\n", " \n"):
            with self.subTest(prefix=prefix):
                self.assertEqual(parse_verdict(prefix + answer("verdict: buy")), "missing")

    def test_indented_opening_fence(self):
        self.assertEqual(parse_verdict(" ---\nverdict: buy\n---\n"), "missing")

    def test_no_verdict_key(self):
        self.assertEqual(parse_verdict(answer("confidence: high")), "missing")

    def test_empty_block(self):
        self.assertEqual(parse_verdict("---\n---\nverdict: buy\n"), "missing")

    def test_unclosed_block(self):
        self.assertEqual(parse_verdict("---\nverdict: buy\n\nMy answer.\n"), "missing")

    def test_verdict_only_after_the_block_never_digs_into_prose(self):
        text = answer("confidence: high", body="\nverdict: buy\n\nI would buy.\n")
        self.assertEqual(parse_verdict(text), "missing")

    def test_indented_verdict_is_not_a_top_level_key(self):
        self.assertEqual(parse_verdict(answer("answer:", "  verdict: buy")), "missing")

    def test_similar_key_names_do_not_count(self):
        for line in ("verdicts: buy", "my_verdict: buy", "Verdict: buy", "verdict : buy"):
            with self.subTest(line=line):
                self.assertEqual(parse_verdict(answer(line)), "missing")


class Invalid(unittest.TestCase):
    def test_value_outside_the_set(self):
        for value in ("hold", "need_more_information", "buy, pass", "too hard", "buy!"):
            with self.subTest(value=value):
                self.assertEqual(parse_verdict(answer("verdict: " + value)), "invalid")

    def test_empty_value(self):
        for line in ("verdict:", "verdict: ", "verdict: ''"):
            with self.subTest(line=line):
                self.assertEqual(parse_verdict(answer(line)), "invalid")

    def test_upper_or_mixed_case_is_invalid(self):
        for value in ("BUY", "Pass", "Too_Hard"):
            with self.subTest(value=value):
                self.assertEqual(parse_verdict(answer("verdict: " + value)), "invalid")

    def test_two_verdict_keys_are_invalid(self):
        self.assertEqual(parse_verdict(answer("verdict: buy", "verdict: pass")), "invalid")
        self.assertEqual(parse_verdict(answer("verdict: buy", "verdict: buy")), "invalid")

    def test_flow_or_block_values_are_invalid(self):
        for line in ("verdict: [buy]", "verdict: {buy}", "verdict: |", "verdict: buy pass"):
            with self.subTest(line=line):
                self.assertEqual(parse_verdict(answer(line)), "invalid")

    def test_mismatched_quotes_are_invalid(self):
        for value in ("'buy\"", "'buy", "buy'", "\"buy"):
            with self.subTest(value=value):
                self.assertEqual(parse_verdict(answer("verdict: " + value)), "invalid")


class Tolerated(unittest.TestCase):
    """Encoding noise that does not change the YAML value is tolerated."""

    def test_crlf(self):
        text = answer("confidence: high", "verdict: too_hard").replace("\n", "\r\n")
        self.assertEqual(parse_verdict(text), "too_hard")

    def test_bom(self):
        self.assertEqual(parse_verdict("﻿" + answer("verdict: pass")), "pass")

    def test_quoted_values(self):
        for value in ("'buy'", '"buy"'):
            with self.subTest(value=value):
                self.assertEqual(parse_verdict(answer("verdict: " + value)), "buy")

    def test_trailing_spaces_and_tabs(self):
        text = "--- \nverdict: pass \t\n---  \n" + BODY
        self.assertEqual(parse_verdict(text), "pass")

    def test_extra_space_after_the_colon(self):
        self.assertEqual(parse_verdict(answer("verdict:   buy")), "buy")

    def test_trailing_comment(self):
        self.assertEqual(parse_verdict(answer("verdict: pass  # at this price")), "pass")
        self.assertEqual(parse_verdict(answer("verdict: 'pass' # at this price")), "pass")

    def test_hash_without_a_space_is_part_of_the_value(self):
        self.assertEqual(parse_verdict(answer("verdict: pass#1")), "invalid")


class Hit(unittest.TestCase):
    def test_hit_against_the_defensible_set(self):
        self.assertIs(verdict.verdict_hit("pass", ["pass", "too_hard"]), True)
        self.assertIs(verdict.verdict_hit("buy", ["pass", "too_hard"]), False)

    def test_missing_or_invalid_is_null(self):
        self.assertIsNone(verdict.verdict_hit("missing", ["pass"]))
        self.assertIsNone(verdict.verdict_hit("invalid", ["pass"]))


class ScoreOutput(unittest.TestCase):
    """``rig score`` gains ``verdict`` and ``verdict_hit`` (C01: pass, too_hard defensible)."""

    @classmethod
    def setUpClass(cls):
        cls._tmp = support.TempDir()
        cls.tmp = cls._tmp.__enter__()
        cls.world = support.make_world(cls.tmp, [support.SyntheticCase("C01")])
        cls.export = str(cls.tmp / "export" / "0123456789abcdef")
        cls.n = 0

    @classmethod
    def tearDownClass(cls):
        cls._tmp.__exit__(None, None, None)

    def make_run(self, answer_text=None, answer_bytes=None):
        type(self).n += 1
        run_dir = self.world.private / "runs" / ("r20200101T000000Z-%08x" % self.n)
        run_dir.mkdir(parents=True)
        text = (support.STREAM_JSON / "read_all.jsonl").read_text(encoding="utf-8")
        (run_dir / "transcript.jsonl").write_text(text.replace(support.EXPORT_PLACEHOLDER, self.export),
                                                  encoding="utf-8")
        (run_dir / "record.json").write_text(json.dumps({"schema": 1, "case_id": "C01"}), encoding="utf-8")
        if answer_text is not None:
            (run_dir / "answer.md").write_bytes(answer_text.encode("utf-8"))
        if answer_bytes is not None:
            (run_dir / "answer.md").write_bytes(answer_bytes)
        return run_dir

    def score_cli(self, run_dir):
        res = self.world.rig("score", str(run_dir))
        self.assertEqual(res.returncode, 0, res.stderr)
        return json.loads(res.stdout)

    def test_defensible_verdict_is_a_hit(self):
        out = self.score_cli(self.make_run(answer("verdict: pass")))
        self.assertEqual((out["verdict"], out["verdict_hit"]), ("pass", True))
        self.assertEqual(out["read_coverage"], 1.0)

    def test_indefensible_verdict_is_a_miss(self):
        out = self.score_cli(self.make_run(answer("verdict: buy")))
        self.assertEqual((out["verdict"], out["verdict_hit"]), ("buy", False))

    def test_missing_answer_file(self):
        out = self.score_cli(self.make_run())
        self.assertEqual(out["verdict"], "missing")
        self.assertIsNone(out["verdict_hit"])
        self.assertIn("verdict_hit", out)

    def test_answer_path_is_a_directory(self):
        run_dir = self.make_run()
        (run_dir / "answer.md").mkdir()
        out = self.score_cli(run_dir)
        self.assertEqual((out["verdict"], out["verdict_hit"]), ("missing", None))

    def test_invalid_verdict_is_null(self):
        out = self.score_cli(self.make_run(answer("verdict: hold")))
        self.assertEqual((out["verdict"], out["verdict_hit"]), ("invalid", None))

    def test_crlf_and_bom_on_disk(self):
        out = self.score_cli(self.make_run(answer_bytes=b"\xef\xbb\xbf---\r\nverdict: too_hard\r\n---\r\nx\r\n"))
        self.assertEqual((out["verdict"], out["verdict_hit"]), ("too_hard", True))

    def test_undecodable_bytes_outside_the_block_do_not_fail_the_run(self):
        out = self.score_cli(self.make_run(answer_bytes=b"---\nverdict: pass\n---\n\xff\xfe bad\n"))
        self.assertEqual((out["verdict"], out["verdict_hit"]), ("pass", True))

    def test_score_run_matches_the_cli(self):
        run_dir = self.make_run(answer("verdict: too_hard"))
        self.assertEqual(score.score_run(run_dir, env=self.world.env), self.score_cli(run_dir))

    def test_answer_file_is_not_written(self):
        run_dir = self.make_run()
        self.score_cli(run_dir)
        self.assertFalse((run_dir / "answer.md").exists())

    def test_fifo_answer_is_missing_and_does_not_block(self):
        run_dir = self.make_run()
        os.mkfifo(str(run_dir / "answer.md"))
        res = self.world.rig("score", str(run_dir), timeout=20)
        self.assertEqual(res.returncode, 0, res.stderr)
        out = json.loads(res.stdout)
        self.assertEqual((out["verdict"], out["verdict_hit"]), ("missing", None))

    def test_symlinked_answer_is_not_followed(self):
        outside = self.tmp / ("outside-%d.md" % self.n)
        outside.write_text(answer("verdict: pass"), encoding="utf-8")
        run_dir = self.make_run()
        os.symlink(str(outside), str(run_dir / "answer.md"))
        out = self.score_cli(run_dir)
        self.assertEqual((out["verdict"], out["verdict_hit"]), ("missing", None))

    @unittest.skipIf(os.geteuid() == 0, "root reads files regardless of mode")
    def test_unreadable_answer_fails_the_score_not_scored_missing(self):
        run_dir = self.make_run(answer("verdict: pass"))
        os.chmod(str(run_dir / "answer.md"), 0)
        try:
            res = self.world.rig("score", str(run_dir))
        finally:
            os.chmod(str(run_dir / "answer.md"), 0o644)
        self.assertEqual(res.returncode, 1, res.stdout)
        self.assertIn("answer.md", res.stderr)
        self.assertNotIn("Traceback", res.stderr)

    @unittest.skipIf(os.geteuid() == 0, "root reads directories regardless of mode")
    def test_unreadable_run_directory_fails_cleanly(self):
        run_dir = self.make_run(answer("verdict: pass"))
        os.chmod(str(run_dir), 0)
        try:
            res = self.world.rig("score", str(run_dir))
        finally:
            os.chmod(str(run_dir), 0o755)
        self.assertEqual(res.returncode, 1, res.stdout)
        self.assertIn("rig score:", res.stderr)
        self.assertNotIn("Traceback", res.stderr)


class AdversarialInput(unittest.TestCase):
    def test_long_whitespace_in_the_value_parses_in_linear_time(self):
        # The comment-stripping regex once backtracked quadratically: 50k spaces took ~15 s.
        text = answer("verdict: buy" + " " * 50000 + "x")
        start = time.monotonic()
        self.assertEqual(parse_verdict(text), "invalid")
        self.assertLess(time.monotonic() - start, 1.0)

    def test_comment_after_a_long_run_of_spaces_is_still_stripped(self):
        self.assertEqual(parse_verdict(answer("verdict: buy" + " \t" * 10000 + "# why")), "buy")


if __name__ == "__main__":
    unittest.main()
