"""Scorer (#31): ``rig score <run_dir>`` and the in-process API in ``rig.score``.

Every scenario is a hand-written stream-json fixture of synthetic case C01
(``tests/fixtures/transcripts/stream-json/``), scored against C01's synthetic
key in a throwaway world. ``rig score`` is driven through the CLI;
``rig.score.score_transcript`` / ``score_run`` / ``case_score`` are the
public API the reporter, shakedown and diagnostics import, so they are also
called directly.
"""

import json
import os
import unittest

import support
from rig import keys, score

EXIT_FAILURE = 1
REPORTS = ("01_results_announcement.md", "02_annual_report.md", "03_notes_to_the_accounts.md")


def snapshot(directory):
    """Every path under ``directory`` with its size and mtime."""
    out = {}
    for root, dirs, files in os.walk(str(directory)):
        for name in dirs + files:
            p = os.path.join(root, name)
            st = os.lstat(p)
            out[os.path.relpath(p, str(directory))] = (st.st_size, st.st_mtime_ns)
    return out


class ScoreWorld(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls._tmp = support.TempDir()
        cls.tmp = cls._tmp.__enter__()
        cls.world = support.make_world(cls.tmp, [support.SyntheticCase("C01"), support.SyntheticCase("C02")])
        cls.export = str(cls.tmp / "export" / "0123456789abcdef")
        cls.n = 0

    @classmethod
    def tearDownClass(cls):
        cls._tmp.__exit__(None, None, None)

    def make_run(self, scenario=None, record=True, case_id="C01", transcript_text=None):
        """A run directory under the world's ``runs/`` holding ``scenario``'s transcript."""
        type(self).n += 1
        run_dir = self.world.private / "runs" / ("r20200101T000000Z-%08x" % self.n)
        run_dir.mkdir(parents=True)
        if transcript_text is None and scenario is not None:
            transcript_text = (support.STREAM_JSON / ("%s.jsonl" % scenario)).read_text(encoding="utf-8")
            transcript_text = transcript_text.replace(support.EXPORT_PLACEHOLDER, self.export)
        if transcript_text is not None:
            (run_dir / "transcript.jsonl").write_text(transcript_text, encoding="utf-8")
        if record:
            (run_dir / "record.json").write_text(json.dumps({"schema": 1, "case_id": case_id}), encoding="utf-8")
        return run_dir

    def score_cli(self, run_dir, *extra):
        res = self.world.rig("score", str(run_dir), *extra)
        self.assertEqual(res.returncode, 0, res.stderr)
        return json.loads(res.stdout)

    def fails(self, run_dir, *extra):
        res = self.world.rig("score", str(run_dir), *extra)
        self.assertEqual(res.returncode, EXIT_FAILURE, res.stdout + res.stderr)
        self.assertEqual(res.stdout, "")
        return res.stderr


class ReadCoverage(ScoreWorld):
    def test_read_cat_and_subagent_results_count(self):
        out = self.score_cli(self.make_run("read_all"))
        self.assertEqual(out["case_id"], "C01")
        self.assertEqual(out["reports_read"], list(REPORTS))
        self.assertEqual(out["reports_unread"], [])
        self.assertEqual((out["read"], out["total"]), (3, 3))
        self.assertEqual(out["read_coverage"], 1.0)

    def test_truncated_read_and_grep_without_the_sensor_do_not_count(self):
        # 01 read in full; 02 Read with limit=5; 03 only grepped for other lines.
        out = self.score_cli(self.make_run("read_partial"))
        self.assertEqual(out["reports_read"], [REPORTS[0]])
        self.assertEqual(out["reports_unread"], [REPORTS[1], REPORTS[2]])
        self.assertEqual((out["read"], out["total"]), (1, 3))
        self.assertAlmostEqual(out["read_coverage"], 1 / 3)

    def test_offset_and_limit_short_of_the_last_line_and_the_token_cap_do_not_count(self):
        # 01: offset 3, limit 5. 02: cut by the Read token cap (truncatedByTokenCap,
        # no marker in the text). 03: read from an offset to its end, which counts.
        out = self.score_cli(self.make_run("truncated"))
        self.assertEqual(out["reports_read"], [REPORTS[2]])
        self.assertEqual(out["reports_unread"], [REPORTS[0], REPORTS[1]])

    def test_sensor_only_in_the_agents_own_text_does_not_count(self):
        # Every sensor appears in assistant text, thinking, a Write input, the
        # answer and the result event, but in no tool result.
        text = (support.STREAM_JSON / "own_text.jsonl").read_text(encoding="utf-8")
        case = self.world.cases["C01"]
        for sensor in case.sensors.values():
            self.assertIn(json.dumps(sensor)[1:-1], text)
        out = self.score_cli(self.make_run("own_text"))
        self.assertEqual(out["reports_read"], [])
        self.assertEqual(out["reports_unread"], list(REPORTS))
        self.assertEqual(out["read_coverage"], 0.0)

    def test_persisted_output_counts_only_what_the_tool_result_shows(self):
        # Pins the current behaviour (#52 decides what to do): a `cat` whose
        # output Claude Code persisted to a file shows only a preview, so the
        # sensor is not in the tool result, even though the event's
        # tool_use_result carries the full stdout. A `tail -n 1` shows it.
        out = self.score_cli(self.make_run("persisted"))
        self.assertEqual(out["reports_read"], [REPORTS[1]])
        self.assertEqual(out["reports_unread"], [REPORTS[0], REPORTS[2]])

    def test_tool_result_as_a_list_of_text_blocks_counts(self):
        sensor = self.world.cases["C01"].sensors[REPORTS[0]]
        events = [
            {"type": "assistant", "message": {"role": "assistant", "content": [
                {"type": "tool_use", "id": "toolu_x", "name": "Read", "input": {"file_path": "x"}}]},
             "parent_tool_use_id": None},
            {"type": "user", "message": {"role": "user", "content": [
                {"type": "tool_result", "tool_use_id": "toolu_x",
                 "content": [{"type": "text", "text": "preamble"}, {"type": "text", "text": "11\t" + sensor}]}]},
             "parent_tool_use_id": None},
        ]
        text = "".join(json.dumps(e) + "\n" for e in events)
        out = self.score_cli(self.make_run(transcript_text=text))
        self.assertEqual(out["reports_read"], [REPORTS[0]])

    def test_another_cases_sensor_does_not_count_for_this_case(self):
        # The read_all transcript scored as C02: none of C02's sensors appear.
        out = self.score_cli(self.make_run("read_all", case_id="C02"))
        self.assertEqual(out["case_id"], "C02")
        self.assertEqual(out["read"], 0)
        self.assertEqual(out["total"], 3)

    def test_output_names_reports_but_never_sensors(self):
        res = self.world.rig("score", str(self.make_run("read_all")))
        for sensor in self.world.cases["C01"].sensors.values():
            self.assertNotIn(sensor, res.stdout)
            self.assertNotIn(json.dumps(sensor), res.stdout)


class RunDirectory(ScoreWorld):
    def test_writes_nothing_into_the_run_directory(self):
        run_dir = self.make_run("read_all")
        before = snapshot(run_dir)
        self.score_cli(run_dir)
        self.score_cli(run_dir, "--case", "C01")
        self.assertEqual(snapshot(run_dir), before)

    def test_case_from_the_flag_when_there_is_no_record(self):
        run_dir = self.make_run("read_partial", record=False)
        out = self.score_cli(run_dir, "--case", "C01")
        self.assertEqual((out["case_id"], out["read"]), ("C01", 1))

    def test_no_record_and_no_flag_fails(self):
        stderr = self.fails(self.make_run("read_all", record=False))
        self.assertIn("--case", stderr)

    def test_flag_disagreeing_with_the_record_fails(self):
        stderr = self.fails(self.make_run("read_all"), "--case", "C02")
        self.assertIn("C01", stderr)
        self.assertIn("C02", stderr)

    def test_flag_agreeing_with_the_record_is_fine(self):
        self.assertEqual(self.score_cli(self.make_run("read_all"), "--case", "C01")["read"], 3)

    def test_missing_transcript_fails(self):
        self.assertIn("transcript.jsonl", self.fails(self.make_run(None)))

    def test_missing_run_directory_fails(self):
        self.fails(self.tmp / "no-such-run")

    def test_malformed_transcript_line_fails_naming_the_line(self):
        good = (support.STREAM_JSON / "read_all.jsonl").read_text(encoding="utf-8").splitlines(True)
        text = "".join(good[:3]) + '{"type": "user", "message": \n' + "".join(good[3:])
        self.assertIn(":4", self.fails(self.make_run(transcript_text=text)))

    def test_blank_lines_are_ignored(self):
        text = (support.STREAM_JSON / "read_all.jsonl").read_text(encoding="utf-8").replace("\n", "\n\n")
        self.assertEqual(self.score_cli(self.make_run(transcript_text=text))["read"], 3)

    def test_case_without_a_key_fails(self):
        self.assertIn("Z09", self.fails(self.make_run("read_all", case_id="Z09")))

    def test_record_without_a_case_id_fails(self):
        run_dir = self.make_run("read_all", record=False)
        (run_dir / "record.json").write_text(json.dumps({"schema": 1}), encoding="utf-8")
        self.assertIn("case_id", self.fails(run_dir))

    def test_valid_json_with_odd_tool_use_ids_scores_instead_of_crashing(self):
        # Ids are strings in real stream-json; a list or object id is malformed
        # but valid JSON. It must not crash the scorer with a traceback.
        sensor = self.world.cases["C01"].sensors[REPORTS[0]]
        events = [
            {"type": "assistant", "message": {"role": "assistant", "content": [
                {"type": "tool_use", "id": ["toolu_x"], "name": "Read", "input": {}}]}},
            {"type": "user", "message": {"role": "user", "content": [
                {"type": "tool_result", "tool_use_id": {"id": "toolu_x"}, "content": "11\t" + sensor}]}},
        ]
        text = "".join(json.dumps(e) + "\n" for e in events)
        out = self.score_cli(self.make_run(transcript_text=text))
        self.assertEqual(out["reports_read"], [REPORTS[0]])

    def test_too_deeply_nested_line_fails_naming_the_line(self):
        good = (support.STREAM_JSON / "read_all.jsonl").read_text(encoding="utf-8")
        text = good + "[" * 100000 + "]" * 100000 + "\n"
        line = len(good.splitlines()) + 1
        stderr = self.fails(self.make_run(transcript_text=text))
        self.assertIn(":%d" % line, stderr)
        self.assertNotIn("Traceback", stderr)

    def test_needs_a_run_directory(self):
        self.assertEqual(self.world.rig("score").returncode, 2)


class InProcessApi(ScoreWorld):
    def test_score_run_matches_the_cli(self):
        for scenario in ("read_all", "read_partial", "truncated", "own_text", "persisted"):
            with self.subTest(scenario=scenario):
                run_dir = self.make_run(scenario)
                self.assertEqual(score.score_run(run_dir, env=self.world.env), self.score_cli(run_dir))

    def test_score_transcript_against_a_key(self):
        key = keys.load_key("C01", self.world.env)
        events = support.read_jsonl(support.STREAM_JSON / "read_partial.jsonl", export=self.export)
        self.assertEqual(score.score_transcript(events, key), {
            "case_id": "C01",
            "reports_read": [REPORTS[0]],
            "reports_unread": [REPORTS[1], REPORTS[2]],
            "read": 1,
            "total": 3,
            "read_coverage": 1 / 3,
        })

    def test_tool_results_cover_main_and_subagent_calls(self):
        events = support.read_jsonl(support.STREAM_JSON / "read_all.jsonl", export=self.export)
        results = score.tool_results(events)
        self.assertEqual([r.tool_use_id for r in results], ["toolu_01", "toolu_02", "toolu_04", "toolu_03", "toolu_05"])
        self.assertEqual([r.tool_name for r in results], ["Read", "Bash", "Read", "Agent", "Write"])
        self.assertEqual([r.parent_tool_use_id for r in results], [None, None, "toolu_03", None, None])
        self.assertEqual(results[3].text, "Summary: the notes report revenue of 103.")


class CaseScore(unittest.TestCase):
    def test_mean_of_run_scores_with_equal_weights(self):
        self.assertAlmostEqual(score.case_score([1.0, 0.5, 0.0, 2 / 3, 1 / 3]), 0.5)
        self.assertEqual(score.case_score([0.75]), 0.75)

    def test_no_gates(self):
        # A zero run is averaged in like any other; nothing is dropped or capped.
        self.assertAlmostEqual(score.case_score([0.0, 0.0, 0.0, 0.0, 1.0]), 0.2)

    def test_refuses_no_runs_or_out_of_range_scores(self):
        for bad in ([], [1.5], [-0.1], [0.5, float("nan")], [True]):
            with self.subTest(bad=bad):
                with self.assertRaises(ValueError):
                    score.case_score(bad)

    def test_accepts_any_iterable(self):
        self.assertAlmostEqual(score.case_score(x / 4 for x in range(5)), 0.5)


if __name__ == "__main__":
    unittest.main()
