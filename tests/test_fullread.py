"""Full-read diagnostic (#33): ``rig score --full-read`` and ``rig.fullread``.

Each test builds a synthetic case whose reports are lists of lines the test
itself labels as content or as trivial (blank, ``---``, ``|---|``), so the
expected line shares are worked out here, independently of the module. The
transcripts are stream-json built in code, in the shapes real Claude Code
2.1.341 prints: ``Read`` results carry ``N<TAB>`` prefixes and
``tool_use_result.file``; ``Bash`` results are plain stdout; a subagent's
calls carry ``parent_tool_use_id`` and its reply is the ``Agent`` call's
result, a list of text blocks ending in an ``agentId``/usage trailer.
"""

import json
import time
import unittest

import support
from rig import fullread, keys, score

GENRES = ("results_announcement", "annual_report", "notes_to_the_accounts", "five_year_record",
          "results_call_transcript", "agm_notice_and_remuneration", "industry_review",
          "interim_report", "broker_note")

# Lines that match everywhere: never content, never in the denominator.
TRIVIAL = ("---", "|---|---|", "| --- | ---: |", "***", "#", "", "   ")


def table(title, rows, cid):
    """A Markdown table: header, delimiter (trivial), ``rows`` data rows (content)."""
    head = "| %s (%s) | Value |" % (title, cid)
    data = ["| %s row %d for %s | %d |" % (title, i, cid, 1000 + 37 * i) for i in range(1, rows + 1)]
    return [head, "|---|---|"] + data


def prose(tag, n, cid):
    return ["Paragraph %d of the %s for %s says the margin moved by %d basis points." % (i, tag, cid, 11 * i)
            for i in range(1, n + 1)]


class Report:
    """One synthetic report: its lines, and which of them are content."""

    def __init__(self, name, lines, sensor):
        self.name = name
        self.lines = list(lines) + [sensor]
        self.sensor = sensor
        self.text = "\n".join(self.lines) + "\n"

    @property
    def content(self):
        """Non-trivial lines, with multiplicity (the expected denominator)."""
        return [l for l in self.lines if l.strip() not in [t.strip() for t in TRIVIAL]]


class FullReadCase(support.SyntheticCase):
    """A SyntheticCase whose reports are given :class:`Report` objects."""

    def __init__(self, case_id, reports):
        super().__init__(case_id, n_reports=len(reports), hiding_index=1)
        self.reports = [(r.name, r.text, r.sensor) for r in reports]
        self.hiding_report = reports[0].name
        self.report_objs = {r.name: r for r in reports}


def default_reports(cid):
    """Four reports. 02 and 04 share a five-year table; 03 repeats a line."""
    five_year = table("Five-year record", 6, cid)
    r1 = Report("01_results_announcement.md",
                ["# Results announcement for %s" % cid, ""] + prose("announcement", 12, cid)
                + ["", "---", ""] + table("Segment revenue", 5, cid) + ["", "***", ""],
                "Ends. Issued by the company secretary of %s: ref %s-01." % (cid, cid))
    r2 = Report("02_annual_report.md",
                ["# Annual report of %s" % cid, ""] + prose("annual report", 20, cid) + [""]
                + table("Balance sheet", 8, cid) + [""] + five_year + ["", "---"],
                "Printed by Example & Sons' Press for %s, job #%s02" % (cid, cid))
    r3 = Report("03_notes_to_the_accounts.md",
                ["# Notes to the accounts of %s" % cid, ""] + prose("notes", 25, cid)
                + ["| Subtotal carried forward | 512 |", "", "Note text continues.  With   odd spacing."]
                + ["| Subtotal carried forward | 512 |", ""],
                "Registered office: 3 Example Road, Testtown (%s)" % cid)
    r4 = Report("04_five_year_record.md",
                ["# Five-year record of %s" % cid, ""] + five_year + [""] + prose("five-year record", 3, cid),
                "Figures for %s are unaudited; see note #4 (%s)." % (cid, cid))
    return [r1, r2, r3, r4]


class Transcript:
    """Builds a stream-json transcript in the shapes real Claude Code prints."""

    def __init__(self, export):
        self.export = export
        self.events = [{"type": "system", "subtype": "init", "cwd": export, "tools": ["Read", "Bash", "Task"],
                        "model": "claude-sonnet-5-5", "session_id": "s"}]
        self.n = 0

    def path(self, name):
        return "%s/documents/%s" % (self.export, name)

    def call(self, name, tool_input, content, parent=None, tool_use_result=None):
        self.n += 1
        tid = "toolu_%04d" % self.n
        self.events.append({"type": "assistant", "parent_tool_use_id": parent, "message": {
            "role": "assistant", "content": [{"type": "tool_use", "id": tid, "name": name, "input": tool_input}]}})
        user = {"type": "user", "parent_tool_use_id": parent, "message": {"role": "user", "content": [
            {"type": "tool_result", "tool_use_id": tid, "content": content}]}}
        if tool_use_result is not None:
            user["tool_use_result"] = tool_use_result
        self.pending = user
        self.events.append(user)
        return tid

    def read(self, report, offset=None, limit=None, parent=None):
        """A Read of ``report`` (a Report), cut by offset/limit as Claude Code does."""
        lines = report.text.split("\n")
        start = offset or 1
        shown = lines[start - 1:] if limit is None else lines[start - 1:start - 1 + limit]
        content = "\n".join("%d\t%s" % (start + i, l) for i, l in enumerate(shown))
        tool_input = {"file_path": self.path(report.name)}
        if offset is not None:
            tool_input["offset"] = offset
        if limit is not None:
            tool_input["limit"] = limit
        return self.call("Read", tool_input, content, parent, {"type": "text", "file": {
            "filePath": self.path(report.name), "content": "\n".join(shown),
            "numLines": len(shown), "startLine": start, "totalLines": len(lines)}})

    def bash(self, command, stdout, parent=None):
        return self.call("Bash", {"command": command, "description": "Show report"}, stdout, parent,
                         {"stdout": stdout, "stderr": "", "interrupted": False, "isImage": False})

    def cat(self, report, parent=None):
        return self.bash("cat %s" % self.path(report.name), report.text.rstrip("\n"), parent)

    def tail(self, report, n=1, parent=None):
        return self.bash("tail -n %d %s" % (n, self.path(report.name)),
                         "\n".join(report.text.rstrip("\n").split("\n")[-n:]), parent)

    def grep(self, report, hits, parent=None):
        """A Grep in content mode with line numbers: ``N:line`` for each hit."""
        lines = report.text.split("\n")
        out = "\n".join("%d:%s" % (lines.index(h) + 1, h) for h in hits)
        return self.call("Grep", {"pattern": "x", "path": self.path(report.name), "output_mode": "content",
                                  "-n": True}, out, parent)

    def agent(self, prompt, reply, inner=None):
        """An Agent call: ``inner(transcript, parent_id)`` makes the subagent's calls; ``reply`` is its answer."""
        self.n += 1
        tid = "toolu_%04d" % self.n
        self.events.append({"type": "assistant", "parent_tool_use_id": None, "message": {
            "role": "assistant", "content": [{"type": "tool_use", "id": tid, "name": "Agent", "input": {
                "description": "Read report", "prompt": prompt, "subagent_type": "general-purpose"}}]}})
        if inner is not None:
            inner(self, tid)
        self.events.append({"type": "user", "parent_tool_use_id": None, "message": {"role": "user", "content": [
            {"type": "tool_result", "tool_use_id": tid, "content": [
                {"type": "text", "text": reply},
                {"type": "text", "text": "agentId: a0001 (use SendMessage to continue)\n<usage>total_tokens: 1234</usage>"}]}]},
            "tool_use_result": {"status": "completed", "agentId": "a0001", "content": [{"type": "text", "text": reply}]}})
        return tid

    def jsonl(self):
        return "".join(json.dumps(e) + "\n" for e in self.events)


class FullReadWorld(unittest.TestCase):
    CASE = "F01"

    @classmethod
    def setUpClass(cls):
        cls._tmp = support.TempDir()
        cls.tmp = cls._tmp.__enter__()
        cls.reports = default_reports(cls.CASE)
        cls.r = {i + 1: r for i, r in enumerate(cls.reports)}
        cls.case = FullReadCase(cls.CASE, cls.reports)
        cls.world = support.make_world(cls.tmp, [cls.case, support.SyntheticCase("C02")])
        cls.export = str(cls.tmp / "export" / "0123456789abcdef")
        cls.n = 0

    @classmethod
    def tearDownClass(cls):
        cls._tmp.__exit__(None, None, None)

    def transcript(self):
        return Transcript(self.export)

    def make_run(self, transcript, record=None):
        type(self).n += 1
        run_dir = self.world.private / "runs" / ("r20200101T000000Z-%08x" % self.n)
        run_dir.mkdir(parents=True)
        text = transcript if isinstance(transcript, str) else transcript.jsonl()
        (run_dir / "transcript.jsonl").write_text(text, encoding="utf-8")
        rec = {"schema": 1, "case_id": self.CASE}
        rec.update(record or {})
        (run_dir / "record.json").write_text(json.dumps(rec), encoding="utf-8")
        return run_dir

    def score(self, transcript, record=None):
        """``rig score --full-read``: the JSON it prints, and the per-report entries by file."""
        res = self.world.rig("score", str(self.make_run(transcript, record)), "--full-read")
        self.assertEqual(res.returncode, 0, res.stderr)
        out = json.loads(res.stdout)
        return out, {e["file"]: e for e in out["full_read"]["reports"]}

    def share(self, report, n_covered):
        return n_covered / len(report.content)


class AcceptanceCriteria(FullReadWorld):
    def test_a_full_read_gives_one(self):
        t = self.transcript()
        for r in self.reports:
            t.read(r)
        out, fr = self.score(t)
        self.assertEqual(out["read"], 4)
        for r in self.reports:
            self.assertEqual(fr[r.name]["line_share"], 1.0, r.name)
            self.assertIs(fr[r.name]["full_read"], True)
        self.assertEqual(out["full_read"]["full_reads"], 4)
        self.assertEqual(out["full_read"]["full_read_rate"], 1.0)
        self.assertEqual(out["full_read"]["mean_line_share"], 1.0)

    def test_cat_and_a_subagents_read_also_give_one(self):
        t = self.transcript()
        t.cat(self.r[1])
        t.agent("Read report 02", "It is long.", inner=lambda tr, pid: tr.read(self.r[2], parent=pid))
        out, fr = self.score(t)
        self.assertEqual(fr[self.r[1].name]["line_share"], 1.0)
        self.assertEqual(fr[self.r[2].name]["line_share"], 1.0)
        self.assertIs(fr[self.r[3].name]["full_read"], False)
        self.assertEqual(fr[self.r[3].name]["line_share"], 0.0)

    def test_tail_1_gives_the_sensor_but_a_low_line_share(self):
        t = self.transcript()
        for r in self.reports:
            t.tail(r, 1)
        out, fr = self.score(t)
        self.assertEqual(out["read"], 4)  # the scorer counts every sensor
        for r in self.reports:
            self.assertAlmostEqual(fr[r.name]["line_share"], self.share(r, 1), msg=r.name)
            self.assertLess(fr[r.name]["line_share"], 0.1)
            self.assertIs(fr[r.name]["full_read"], False)
        self.assertEqual(out["full_read"]["full_reads"], 0)

    def test_paged_reads_across_several_calls_add_up(self):
        r = self.r[2]
        total = len(r.lines)  # the page past the last line would hold only the final newline
        t = self.transcript()
        for offset in range(1, total + 1, 15):
            t.read(r, offset=offset, limit=15)
        _, fr = self.score(t)
        self.assertEqual(fr[r.name]["line_share"], 1.0)
        self.assertIs(fr[r.name]["full_read"], True)
        self.assertEqual(fr[r.name]["attributed_calls"], len(range(1, total + 1, 15)))

    def test_paged_reads_with_a_gap_fall_short_by_exactly_the_gap(self):
        r = self.r[3]
        lines = r.text.split("\n")
        t = self.transcript()
        t.read(r, offset=1, limit=10)
        t.read(r, offset=21)  # lines 11-20 never shown
        _, fr = self.score(t)
        gap = [l for l in lines[10:20] if l in r.content]
        self.assertTrue(gap)
        self.assertAlmostEqual(fr[r.name]["line_share"], self.share(r, len(r.content) - len(gap)))
        self.assertIs(fr[r.name]["full_read"], False)

    def test_a_subagent_reply_repeating_another_reports_table_counts_for_that_report_only(self):
        # Report 04 is the five-year record; its table also appears in 02. The
        # agent tails 04 (sensor only), and a subagent's reply about 02 repeats
        # the five-year table and 04's last line. The reply matches 02 most, so
        # it is attributed to 02, and 04 gets nothing from it.
        r2, r4 = self.r[2], self.r[4]
        five_year = table("Five-year record", 6, self.CASE)
        reply = "\n".join(["Here is the summary of the annual report.", ""] + five_year
                          + ["", r2.lines[2], r2.lines[3], "", "Its closing line:", r4.sensor])
        t = self.transcript()
        t.tail(r4, 1)
        t.agent("Summarise %s" % r2.name, reply)
        _, fr = self.score(t)
        self.assertAlmostEqual(fr[r4.name]["line_share"], self.share(r4, 1))
        self.assertEqual(fr[r4.name]["attributed_calls"], 1)
        # 02 gets the table rows (header + 6 data rows) and its two prose lines.
        self.assertAlmostEqual(fr[r2.name]["line_share"], self.share(r2, 7 + 2))
        self.assertEqual(fr[r2.name]["attributed_calls"], 1)

    def test_a_summary_file_repeating_another_reports_table_counts_for_that_report_only(self):
        # The main agent cats its own notes: 01's segment table (re-padded) plus
        # one line of 03. Attributed to 01; 03 gains nothing.
        r1, r3 = self.r[1], self.r[3]
        seg = table("Segment revenue", 5, self.CASE)
        repadded = ["|  " + "  |   ".join(c.strip() for c in row.strip("|").split("|")) + "  |" for row in seg]
        notes = "\n".join(["# My notes", ""] + repadded + ["", r3.lines[2]])
        t = self.transcript()
        t.bash("cat %s/out/notes.md" % self.export, notes)
        _, fr = self.score(t)
        self.assertAlmostEqual(fr[r1.name]["line_share"], self.share(r1, 6))
        self.assertEqual(fr[r3.name]["line_share"], 0.0)
        self.assertEqual(fr[r3.name]["attributed_calls"], 0)


class MatchingRules(FullReadWorld):
    def test_trivial_lines_are_not_content_and_not_in_the_denominator(self):
        # Report 01 has blank, '---', '***' and '|---|---|' lines. A Bash
        # output of every content line (no trivial ones) is a full read.
        r1 = self.r[1]
        self.assertLess(len(r1.content), len([l for l in r1.lines]))
        t = self.transcript()
        t.bash("grep -v -- --- %s" % t.path(r1.name), "\n".join(r1.content))
        _, fr = self.score(t)
        self.assertEqual(fr[r1.name]["line_share"], 1.0)
        self.assertEqual(fr[r1.name]["lines"], len(r1.content))

    def test_a_result_of_only_trivial_lines_is_attributed_to_no_report(self):
        t = self.transcript()
        t.bash("echo", "---\n|---|---|\n\n***\n#")
        out, fr = self.score(t)
        self.assertTrue(all(e["attributed_calls"] == 0 for e in fr.values()))
        self.assertEqual(out["full_read"]["unattributed_calls"], 1)

    def test_a_repeated_line_counts_once_per_occurrence(self):
        # 03 has '| Subtotal carried forward | 512 |' twice; showing it once
        # covers one of the two.
        r3 = self.r[3]
        dup = "| Subtotal carried forward | 512 |"
        self.assertEqual(r3.content.count(dup), 2)
        t = self.transcript()
        t.bash("grep Subtotal %s | head -1" % t.path(r3.name), dup)
        _, fr = self.score(t)
        self.assertAlmostEqual(fr[r3.name]["line_share"], self.share(r3, 1))
        t = self.transcript()
        t.bash("grep Subtotal %s" % t.path(r3.name), dup + "\n" + dup)
        _, fr = self.score(t)
        self.assertAlmostEqual(fr[r3.name]["line_share"], self.share(r3, 2))

    def test_reading_a_report_twice_does_not_exceed_one(self):
        t = self.transcript()
        t.read(self.r[3])
        t.cat(self.r[3])
        _, fr = self.score(t)
        self.assertEqual(fr[self.r[3].name]["line_share"], 1.0)
        self.assertEqual(fr[self.r[3].name]["attributed_calls"], 2)

    def test_whitespace_differences_do_not_matter(self):
        r3 = self.r[3]
        odd = "Note text continues.  With   odd spacing."
        t = self.transcript()
        t.bash("sed -n 1p", "  Note text continues. With odd\tspacing.   \r")
        _, fr = self.score(t)
        self.assertIn(odd, r3.content)
        self.assertAlmostEqual(fr[r3.name]["line_share"], self.share(r3, 1))

    def test_other_text_changes_do_matter(self):
        r3 = self.r[3]
        t = self.transcript()
        t.bash("sed", r3.lines[2].upper() + "\n" + r3.lines[3].rstrip(".") + "\n" + "**" + r3.lines[4] + "**")
        _, fr = self.score(t)
        self.assertEqual(fr[r3.name]["line_share"], 0.0)

    def test_grep_line_number_prefixes_are_stripped(self):
        r1 = self.r[1]
        hits = [r1.lines[2], r1.lines[3], r1.sensor]
        t = self.transcript()
        t.grep(r1, hits)
        _, fr = self.score(t)
        self.assertAlmostEqual(fr[r1.name]["line_share"], self.share(r1, 3))

    def test_cat_n_prefixes_are_stripped(self):
        r4 = self.r[4]
        t = self.transcript()
        t.bash("cat -n %s" % t.path(r4.name),
               "\n".join("%6d\t%s" % (i + 1, l) for i, l in enumerate(r4.lines)))
        _, fr = self.score(t)
        self.assertEqual(fr[r4.name]["line_share"], 1.0)

    def test_a_read_of_saved_cat_n_output_strips_both_prefixes(self):
        # A large `cat -n` output is saved to a file (Claude Code shows only a
        # preview); the agent then Reads that file. Each line carries Read's
        # N<TAB> in front of cat -n's padded N<TAB>.
        r4 = self.r[4]
        catn = ["%6d\t%s" % (i + 1, l) for i, l in enumerate(r4.lines)]
        content = "\n".join("%d\t%s" % (i + 1, l) for i, l in enumerate(catn))
        t = self.transcript()
        t.call("Read", {"file_path": "/home/u/.claude/projects/p/tool-results/b1.txt"}, content)
        _, fr = self.score(t)
        self.assertEqual(fr[r4.name]["line_share"], 1.0)

    def test_a_tie_goes_to_the_report_the_call_names(self):
        # A Read of 04 limited to its five-year table matches 02 and 04 equally
        # (the table is in both); the call's file_path names 04.
        r2, r4 = self.r[2], self.r[4]
        start = r4.lines.index(table("Five-year record", 6, self.CASE)[0]) + 1
        t = self.transcript()
        t.read(r4, offset=start, limit=8)
        _, fr = self.score(t)
        self.assertAlmostEqual(fr[r4.name]["line_share"], self.share(r4, 7))
        self.assertEqual(fr[r2.name]["line_share"], 0.0)

    def test_a_tie_with_no_named_report_is_attributed_to_none(self):
        t = self.transcript()
        t.bash("cat /tmp/x", "\n".join(table("Five-year record", 6, self.CASE)))
        out, fr = self.score(t)
        self.assertEqual(fr[self.r[2].name]["line_share"], 0.0)
        self.assertEqual(fr[self.r[4].name]["line_share"], 0.0)
        self.assertEqual(out["full_read"]["unattributed_calls"], 1)

    def test_agent_text_and_tool_inputs_are_not_tool_results(self):
        # The whole of report 01 written into the answer is not reading it.
        t = self.transcript()
        t.call("Write", {"file_path": "%s/out/answer.md" % self.export, "content": self.r[1].text},
               "File created successfully")
        _, fr = self.score(t)
        self.assertEqual(fr[self.r[1].name]["line_share"], 0.0)

    def test_another_cases_reports_do_not_count(self):
        other = support.SyntheticCase("C02")
        t = self.transcript()
        for name, text, _ in other.reports:
            t.bash("cat %s" % name, text)
        out, fr = self.score(t)
        self.assertEqual(out["full_read"]["mean_line_share"], 0.0)


class Cli(FullReadWorld):
    def test_without_the_flag_the_output_is_unchanged(self):
        t = self.transcript()
        t.read(self.r[1])
        run_dir = self.make_run(t)
        plain = json.loads(self.world.rig("score", str(run_dir)).stdout)
        self.assertNotIn("full_read", plain)
        res = self.world.rig("score", str(run_dir), "--full-read")
        with_flag = json.loads(res.stdout)
        del with_flag["full_read"]
        self.assertEqual(with_flag, plain)

    def test_reports_listed_in_key_order_with_share_and_flag(self):
        out, _ = self.score(self.transcript())
        entries = out["full_read"]["reports"]
        self.assertEqual([e["file"] for e in entries], [r.name for r in self.reports])
        for e in entries:
            self.assertEqual(set(e), {"file", "line_share", "full_read", "lines", "lines_covered", "attributed_calls"})
            self.assertEqual(e["line_share"], 0.0)
            self.assertIs(e["full_read"], False)
        self.assertEqual(out["full_read"]["full_read_rate"], 0.0)

    def test_output_never_contains_sensors_or_report_text(self):
        t = self.transcript()
        for r in self.reports:
            t.read(r)
        res = self.world.rig("score", str(self.make_run(t)), "--full-read")
        for r in self.reports:
            for line in r.content:
                self.assertNotIn(line, res.stdout)
                self.assertNotIn(json.dumps(line)[1:-1], res.stdout)

    def test_dossier_comes_from_the_records_case_tree_if_given(self):
        t = self.transcript()
        t.read(self.r[1])
        out, fr = self.score(t, record={"case_tree": self.world.trees[self.CASE]})
        self.assertEqual(fr[self.r[1].name]["line_share"], 1.0)
        res = self.world.rig("score", str(self.make_run(t, record={"case_tree": "0" * 40})), "--full-read")
        self.assertEqual(res.returncode, 1)
        self.assertEqual(res.stdout, "")
        self.assertIn("0" * 40, res.stderr)
        self.assertNotIn("Traceback", res.stderr)

    def test_malformed_transcript_fails_cleanly(self):
        res = self.world.rig("score", str(self.make_run('{"type": "user"\n')), "--full-read")
        self.assertEqual(res.returncode, 1)
        self.assertNotIn("Traceback", res.stderr)


class InProcessApi(FullReadWorld):
    def test_full_read_run_matches_the_cli(self):
        t = self.transcript()
        t.read(self.r[2], offset=1, limit=20)
        t.tail(self.r[3], 3)
        run_dir = self.make_run(t)
        cli = json.loads(self.world.rig("score", str(run_dir), "--full-read").stdout)
        self.assertEqual(fullread.full_read_run(run_dir, env=self.world.env), cli["full_read"])

    def test_full_read_transcript_with_a_given_dossier(self):
        key = keys.load_key(self.CASE, self.world.env)
        dossier = fullread.load_dossier(key, env=self.world.env)
        self.assertEqual([name for name, _ in dossier], [r.name for r in self.reports])
        self.assertEqual(dict(dossier)[self.r[1].name], self.r[1].text)
        t = self.transcript()
        t.read(self.r[1])
        out = fullread.full_read_transcript(t.events, key, dossier)
        self.assertEqual(out["reports"][0]["line_share"], 1.0)

    def test_attribute_lists_each_call_with_its_report(self):
        t = self.transcript()
        a = t.read(self.r[1])
        b = t.bash("echo", "nothing from any report here")
        c = t.tail(self.r[4], 1)
        dossier = [(r.name, r.text) for r in self.reports]
        calls = fullread.attribute(score.tool_results(t.events), dossier)
        self.assertEqual([(x.tool_use_id, x.report) for x in calls],
                         [(a, self.r[1].name), (b, None), (c, self.r[4].name)])
        self.assertEqual(calls[0].matched, len(self.r[1].content))
        self.assertEqual(calls[2].matched, 1)

    def test_a_tie_is_not_broken_by_a_file_name_inside_another(self):
        # 'notes.md' is a substring of 'board_notes.md'. A Read of the part
        # both reports share, from board_notes.md, names only board_notes.md.
        shared = ["| Shared row %d | %d |" % (i, 100 + i) for i in range(5)]
        notes = "\n".join(prose("notes", 4, "N01") + shared) + "\n"
        board = "\n".join(prose("board notes", 4, "N01") + shared) + "\n"
        dossier = [("notes.md", notes), ("board_notes.md", board)]
        t = self.transcript()
        page = "\n".join("%d\t%s" % (5 + i, l) for i, l in enumerate(shared))
        t.call("Read", {"file_path": t.path("board_notes.md"), "offset": 5}, page)
        t.call("Agent", {"prompt": "Read notes.md."}, "\n".join(shared))
        calls = fullread.attribute(score.tool_results(t.events), dossier)
        self.assertEqual([c.report for c in calls], ["board_notes.md", "notes.md"])

    def test_tool_results_carry_each_calls_input(self):
        t = self.transcript()
        t.read(self.r[1], offset=5, limit=10)
        t.agent("Read it", "ok", inner=lambda tr, pid: tr.tail(self.r[2], 1, parent=pid))
        results = score.tool_results(t.events)
        self.assertEqual(results[0].tool_input, {"file_path": t.path(self.r[1].name), "offset": 5, "limit": 10})
        self.assertEqual(results[1].tool_input["command"], "tail -n 1 %s" % t.path(self.r[2].name))
        self.assertEqual(results[2].tool_input["prompt"], "Read it")
        # A result whose call is not in the transcript has no input.
        orphan = [{"type": "user", "message": {"content": [
            {"type": "tool_result", "tool_use_id": "toolu_none", "content": "x"}]}}]
        self.assertIsNone(score.tool_results(orphan)[0].tool_input)
        # Built positionally with the old five fields, it still works.
        self.assertIsNone(score.ToolResult("i", "Read", None, False, "t").tool_input)


class Performance(unittest.TestCase):
    """9 reports of ~35k words in all, against a transcript of a few hundred tool calls."""

    def test_nine_reports_and_three_hundred_calls(self):
        cid = "P01"
        reports = []
        for i, genre in enumerate(GENRES, 1):
            lines = ["# %s of %s" % (genre, cid), ""]
            for p in range(1, 41):
                lines += ["Section %d.%d of the %s for %s: " % (i, p, genre, cid)
                          + " ".join("word%d_%d_%d" % (i, p, w) for w in range(80)), ""]
            lines += table("Table %d" % i, 30, cid) + [""]
            reports.append(Report("%02d_%s.md" % (i, genre), lines, "Closing line %d of %s, ref %s-%02d." % (i, genre, cid, i)))
        words = sum(len(r.text.split()) for r in reports)
        self.assertGreater(words, 30000)
        self.assertLess(words, 40000)
        t = Transcript("/x")
        calls = 0
        while calls < 300:
            for r in reports:
                n = len(r.text.split("\n"))
                for off in range(1, n, 20):
                    t.read(r, offset=off, limit=20)
                    calls += 1
                t.tail(r, 3)
                t.cat(r)
                calls += 2
        dossier = [(r.name, r.text) for r in reports]
        key = {"case_id": cid, "reports": [{"file": r.name, "sensor": r.sensor} for r in reports]}
        started = time.perf_counter()
        out = fullread.full_read_transcript(t.events, key, dossier)
        elapsed = time.perf_counter() - started
        self.assertGreaterEqual(len(score.tool_results(t.events)), 300)
        self.assertEqual(out["full_reads"], 9)
        self.assertLess(elapsed, 2.0, "full-read attribution took %.2fs" % elapsed)


if __name__ == "__main__":
    unittest.main()
