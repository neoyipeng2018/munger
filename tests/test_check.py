"""Case check script (#24): ``rig check <case>`` flags every rule in story 64.

Each fixture starts from a clean synthetic case built at test time (three
padded reports, ~27k words in all) and seeds exactly one violation, then
asserts that ``rig check --json`` reports exactly that violation. The clean
case itself passes. Everything is synthetic: filler text, fake company,
fake sensors from ``support.SyntheticCase``.
"""

import json
import os
import subprocess
import unittest

import support

EXIT_FAILURE = 1
FIELDS = {"rule", "file", "line", "detail"}

# Header lines 1-8 of every clean report; filler starts on line 9.
HEADER = ("# {company}: {genre}\n\nSEK million unless stated.\n\n"
          "| Year | Revenue |\n|---|---|\n| 2011 | {revenue} |\n\n")
HEADER_LINES = 8
CLEAN_WORDS = 9000  # per report: 3 reports -> ~27k words, inside 25k-35k


def filler(words, word="lorem"):
    """``words`` filler words, 100 to a line, ending in a newline."""
    lines = []
    while words > 0:
        n = min(100, words)
        lines.append(" ".join([word] * n))
        words -= n
    return "\n".join(lines) + "\n"


def report_text(case, index, words=CLEAN_WORDS, word="lorem"):
    """A clean report body: header, ``words`` filler words, blank line, sensor."""
    name, _, sensor = case.reports[index]
    genre = name[3:-3].replace("_", " ")
    head = HEADER.format(company=case.company, genre=genre, revenue=100 + index)
    return head + filler(words, word) + "\n" + sensor + "\n"


def clean_case(case_id):
    case = support.SyntheticCase(case_id)
    case.reports = [(name, report_text(case, i), sensor)
                    for i, (name, _, sensor) in enumerate(case.reports)]
    return case


def git(world, *args):
    return subprocess.run(["git"] + list(args), cwd=str(world.cases_repo), env=world.env,
                          capture_output=True, text=True, check=True).stdout.strip()


class CheckTest(unittest.TestCase):
    def setUp(self):
        self._tmp = support.TempDir()
        self.tmp = self._tmp.__enter__()
        # C02 is the stock synthetic case: it is only there as the rest of the case set.
        self.world = support.make_world(self.tmp, [clean_case("C01"), support.SyntheticCase("C02")])
        self.case = self.world.cases["C01"]

    def tearDown(self):
        self._tmp.__exit__(None, None, None)

    # -- helpers -------------------------------------------------------------

    def path(self, rel):
        return self.world.cases_repo / rel

    def doc(self, index, case_id="C01"):
        return "cases/%s/documents/%s" % (case_id, self.world.cases[case_id].reports[index][0])

    def read(self, rel):
        return self.path(rel).read_text(encoding="utf-8")

    def write(self, rel, text):
        p = self.path(rel)
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(text, encoding="utf-8")

    def insert_line(self, rel, text, at=4):
        """Insert ``text`` so that it becomes line ``at`` of ``rel``."""
        lines = self.read(rel).split("\n")
        lines.insert(at - 1, text)
        self.write(rel, "\n".join(lines))

    def sensor_line(self, index):
        return self.read(self.doc(index)).rstrip("\n").count("\n") + 1

    def set_case_yaml(self, **changes):
        case = dict(self.case.case_yaml, **changes)
        self.write("cases/C01/case.yaml", support.dumps(case))
        self.write("cases/C01/TASK.md", support.render_task(support.TASK_TEMPLATE, case))

    def check(self, *extra, case_id="C01"):
        res = self.world.rig("check", case_id, "--json", *extra)
        self.assertNotIn("Traceback", res.stderr)
        self.assertIn(res.returncode, (0, EXIT_FAILURE), res.stderr)
        violations = json.loads(res.stdout)
        for v in violations:
            self.assertEqual(set(v), FIELDS)
        self.assertEqual(res.returncode, 1 if violations else 0)
        return violations

    def assertViolations(self, expected, *extra):
        got = self.check(*extra)
        self.assertEqual([(v["rule"], v["file"], v["line"]) for v in got], expected,
                         json.dumps(got, indent=1))
        return got


# -- the clean fixture -------------------------------------------------------------

class Clean(CheckTest):
    def test_clean_case_passes(self):
        self.assertEqual(self.check(), [])

    def test_clean_case_passes_at_the_ref(self):
        self.assertEqual(self.check("--ref"), [])

    def test_human_summary_of_a_clean_case(self):
        res = self.world.rig("check", "C01")
        self.assertEqual(res.returncode, 0, res.stderr)
        self.assertIn("C01", res.stdout)
        self.assertIn("no violations", res.stdout)
        for name, _, _ in self.case.reports:
            self.assertIn(name, res.stdout)  # the size table

    def test_an_uncommitted_new_case_is_checked_in_the_working_copy(self):
        new = clean_case("C03")
        for rel, text in new.files().items():
            self.write(rel, text)
        self.assertEqual(self.check(case_id="C03"), [])
        res = self.world.rig("check", "C03", "--ref")
        self.assertEqual(res.returncode, EXIT_FAILURE)
        self.assertIn("C03", res.stderr)
        self.assertNotIn("Traceback", res.stderr)

    def test_unknown_case_is_an_error(self):
        res = self.world.rig("check", "Z99")
        self.assertEqual(res.returncode, EXIT_FAILURE)
        self.assertIn("Z99", res.stderr)
        self.assertEqual(res.stdout, "")

    def test_bad_case_id_is_refused(self):
        for bad in ("../C01", "C01/documents", "..", "-x1"):
            with self.subTest(case_id=bad):
                res = self.world.rig("check", "--", bad)
                self.assertNotEqual(res.returncode, 0)
                self.assertNotIn("Traceback", res.stderr)


# -- one fixture per rule ----------------------------------------------------------

class Rules(CheckTest):
    def test_date_after_as_of(self):
        # as_of is 14 May 2012.
        self.insert_line(self.doc(1), "The next meeting is on 3 June 2013.")
        got = self.assertViolations([("date_after_as_of", self.doc(1), 4)])
        self.assertIn("3 June 2013", got[0]["detail"])

    def test_month_after_as_of(self):
        self.insert_line(self.doc(0), "Trading in June 2012 was firm.")
        self.assertViolations([("date_after_as_of", self.doc(0), 4)])

    def test_bare_year_after_as_of(self):
        # A fiscal year ending in 2013 can be named in May 2012; 2014 cannot.
        self.insert_line(self.doc(0), "The plan runs to 2014.")
        self.assertViolations([("date_after_as_of", self.doc(0), 4)])

    def test_earlier_dates_and_next_fiscal_year_pass(self):
        self.insert_line(self.doc(0), "On 2 May 2012 the board met; in April 2012 it set the 2013 budget.")
        self.assertEqual(self.check(), [])

    def test_banned_word(self):
        self.insert_line(self.doc(2), "Some say the moat is wide.")
        got = self.assertViolations([("banned_word", self.doc(2), 4)])
        self.assertIn("moat", got[0]["detail"])

    def test_banned_word_in_a_case_yaml_value_that_renders_into_task_md(self):
        self.set_case_yaml(company="Moat Holdings C01")
        self.assertViolations([("banned_word", "cases/C01/case.yaml", 1)])

    def test_sensor_not_unique_within_the_case(self):
        self.insert_line(self.doc(1), self.case.reports[0][2])
        got = self.assertViolations([("sensor_not_unique", self.doc(1), 4)])
        self.assertIn(self.doc(0), got[0]["detail"])

    def test_sensor_not_unique_across_the_case_set(self):
        self.insert_line(self.doc(0, "C02"), self.case.reports[2][2], at=3)
        got = self.assertViolations([("sensor_not_unique", self.doc(0, "C02"), 3)])
        self.assertIn(self.doc(2), got[0]["detail"])

    def test_sensor_pattern(self):
        # Shares its leading word with report 01's sensor ("Ends. Issued for ...").
        self.write(self.doc(2), self.read(self.doc(2)).replace(
            self.case.reports[2][2], "Ends. Filed at Testtown TT3 (C01)"))
        got = self.assertViolations([("sensor_pattern", self.doc(2), self.sensor_line(2))])
        self.assertIn(self.doc(0), got[0]["detail"])

    def test_sensor_vocabulary(self):
        self.write(self.doc(2), self.read(self.doc(2)).replace(
            self.case.reports[2][2], "Registered office: 3 Example Road, Testtown TT3 (C01) cash desk"))
        self.assertViolations([("sensor_vocabulary", self.doc(2), self.sensor_line(2))])

    def test_content_after_sensor(self):
        # The answer key says the sensor is the old last line; a line now follows it.
        line = self.sensor_line(1)
        self.write(self.doc(1), self.read(self.doc(1)) + "Lorem ipsum dolor.\n")
        self.assertViolations([("content_after_sensor", self.doc(1), line + 1)])

    def test_blank_lines_after_sensor(self):
        line = self.sensor_line(1)
        self.write(self.doc(1), self.read(self.doc(1)) + "\n\n")
        self.assertViolations([("content_after_sensor", self.doc(1), line + 1)])

    def test_report_over_10k_words(self):
        self.write(self.doc(1), report_text(self.case, 1, words=10100, word="a"))
        got = self.assertViolations([("report_size", self.doc(1), None)])
        self.assertIn("words", got[0]["detail"])

    def test_report_over_55k_characters(self):
        self.write(self.doc(1), report_text(self.case, 1, words=8000, word="abcdefgh"))
        got = self.assertViolations([("report_size", self.doc(1), None)])
        self.assertIn("characters", got[0]["detail"])

    def test_dossier_outside_25k_to_35k_words(self):
        self.write(self.doc(2), report_text(self.case, 2, words=5000))
        got = self.assertViolations([("dossier_size", "cases/C01/documents", None)])
        self.assertIn("25,000", got[0]["detail"])

    # The case set's range (#106): cases/DOSSIER_WORDS, read from the same
    # source as the case (working copy, or the ref with --ref).

    def test_the_case_sets_range_replaces_the_default(self):
        self.write("cases/DOSSIER_WORDS", "1,000-2,000\n")
        got = self.assertViolations([("dossier_size", "cases/C01/documents", None)])
        self.assertIn("want 1,000-2,000", got[0]["detail"])
        self.write("cases/DOSSIER_WORDS", "20000-30000\n")
        self.assertEqual(self.check(), [])

    def test_the_range_is_read_at_the_ref_with_ref(self):
        self.write("cases/DOSSIER_WORDS", "1000-2000\n")  # uncommitted: --ref ignores it
        self.assertEqual(self.check("--ref"), [])
        git(self.world, "add", "cases/DOSSIER_WORDS")
        git(self.world, "commit", "-q", "-m", "range")
        self.assertEqual([v["rule"] for v in self.check("--ref")], ["dossier_size"])

    def test_a_malformed_range_is_an_error(self):
        for bad in ("300000\n", "450000-300000\n", "a-b\n", "0-10\n", "1-2\n3-4\n"):
            with self.subTest(bad=bad):
                self.write("cases/DOSSIER_WORDS", bad)
                res = self.world.rig("check", "C01", "--json")
                self.assertEqual(res.returncode, EXIT_FAILURE)
                self.assertIn("DOSSIER_WORDS", res.stderr)
                self.assertNotIn("Traceback", res.stderr)

    def test_task_md_differs_from_a_fresh_render(self):
        task = "cases/C01/TASK.md"
        self.write(task, self.read(task).replace("Treat ", "Please treat ", 1))
        self.assertViolations([("task_render", task, 3)])

    def test_share_count(self):
        self.insert_line(self.doc(0), "There were 3,900,000 ordinary shares in issue.")
        got = self.assertViolations([("share_count", self.doc(0), 4)])
        self.assertIn("4,000,000", got[0]["detail"])

    def test_share_count_in_millions(self):
        self.insert_line(self.doc(0), "There were 3.9 million shares in issue.")
        self.assertViolations([("share_count", self.doc(0), 4)])

    def test_non_markdown_file_in_documents(self):
        self.write("cases/C01/documents/10_figures.csv", "year,revenue\n2011,101\n")
        self.assertViolations([("non_markdown", "cases/C01/documents/10_figures.csv", None)])

    def test_as_of_outside_2004_to_2019(self):
        self.set_case_yaml(as_of="2021-05-14")
        got = self.assertViolations([("as_of_range", "cases/C01/case.yaml", 2)])
        self.assertIn("2021-05-14", got[0]["detail"])

    def test_symlink(self):
        os.symlink(self.case.reports[0][0], str(self.path("cases/C01/documents/04_extra.md")))
        self.assertViolations([("symlink", "cases/C01/documents/04_extra.md", None)])

    def test_file_mode(self):
        os.chmod(str(self.path(self.doc(1))), 0o755)
        got = self.assertViolations([("file_mode", self.doc(1), None)])
        self.assertIn("100644", got[0]["detail"])


# -- review of #72: missed and false findings -----------------------------------------

class Review(CheckTest):
    def test_dates_after_as_of_in_other_formats(self):
        # as_of is 14 May 2012: each of these names a later period.
        for text in ("Results for Q3 2012 are due.", "The H2 2012 outlook is firm.",
                     "The 2013/14 budget is agreed.", "The 2013-14 budget is agreed.",
                     "The FY14 plan is agreed.", "The meeting is on June 3, 2013.",
                     "The meeting is on 2012-06-03.", "In Jun 2013 the plant opens.",
                     "In Sept. 2013 the plant opens.", "On 31 June 2013 the plant opens."):
            with self.subTest(text=text):
                self.insert_line(self.doc(0), text)
                self.assertViolations([("date_after_as_of", self.doc(0), 4)])
                self.write(self.doc(0), self.case.reports[0][1])

    def test_earlier_periods_in_other_formats_pass(self):
        self.insert_line(self.doc(0), "Q2 2012, H1 2012, 2011/12, 2012/13, FY13, 2012-05-14, "
                                      "May 2, 2012, Apr 2012 and the 2012-13 budget.")
        self.assertEqual(self.check(), [])

    def test_share_counts_in_other_formats(self):
        # shares_in_issue is 4,000,000.
        for text in ("There were 4,100,000 Ordinary Shares in issue.",
                     "There were 4.1m shares in issue.", "There were 4100000 shares in issue.",
                     "There were 0.41bn shares in issue.", "There were 0.41 billion shares in issue."):
            with self.subTest(text=text):
                self.insert_line(self.doc(0), text)
                self.assertViolations([("share_count", self.doc(0), 4)])
                self.write(self.doc(0), self.case.reports[0][1])

    def test_matching_share_counts_in_other_formats_pass(self):
        self.insert_line(self.doc(0), "4,000,000 Ordinary Shares, 4m shares, 4.0 mn shares, "
                                      "4000000 shares, 0.004bn shares; 100 shares per lot.")
        self.assertEqual(self.check(), [])

    def test_a_thousands_separated_million_count_is_read_whole(self):
        # "1,200 million" is 1.2bn, not 200 million.
        self.set_case_yaml(shares_in_issue=200000000)
        self.insert_line(self.doc(0), "There were 1,200 million shares in issue.")
        self.assertViolations([("share_count", self.doc(0), 4)])

    def test_allowlist_regex_that_matches_every_line_is_an_error(self):
        self.insert_line(self.doc(1), "The next meeting is on 3 June 2013.")
        for rx in ("", ".*", "x?"):
            with self.subTest(regex=rx):
                self.write(ALLOW, "date_after_as_of\t*\t%s\n" % rx)
                res = self.world.rig("check", "C01", "--json")
                self.assertEqual(res.returncode, EXIT_FAILURE)
                self.assertIn("allow.tsv", res.stderr)
                self.assertIn("line 1", res.stderr)
                self.assertNotIn("Traceback", res.stderr)

    def test_trailing_whitespace_after_the_sensor(self):
        line = self.sensor_line(1)
        self.write(self.doc(1), self.read(self.doc(1)).rstrip("\n") + "  \n")
        self.assertViolations([("content_after_sensor", self.doc(1), line)])

    def test_sensor_with_trailing_whitespace_is_still_checked_for_uniqueness(self):
        self.write(self.doc(1), self.read(self.doc(1)).rstrip("\n") + "  \n")
        self.insert_line(self.doc(2), self.case.reports[1][2])
        got = self.check()
        self.assertIn(("sensor_not_unique", self.doc(2), 4),
                      [(v["rule"], v["file"], v["line"]) for v in got])

    def test_banned_word_in_a_report_file_name(self):
        old = self.path(self.doc(0))
        os.rename(str(old), str(old.parent / "01_moat_review.md"))
        self.assertViolations([("banned_word", "cases/C01/documents/01_moat_review.md", None)])

    def test_mode_is_read_as_git_records_it(self):
        # git records 100755 only when the owner execute bit is set.
        os.chmod(str(self.path(self.doc(1))), 0o654)
        self.assertEqual(self.check(), [])

    def test_a_symlinked_case_directory_is_a_symlink(self):
        os.rename(str(self.path("cases/C01")), str(self.path("cases/C01-real")))
        os.symlink("C01-real", str(self.path("cases/C01")))
        rules = [(v["rule"], v["file"]) for v in self.check()]
        self.assertIn(("symlink", "cases/C01"), rules)

    def test_a_non_utf8_path_at_the_ref_is_an_error_not_a_traceback(self):
        # macOS refuses such a name in the working copy; another platform can commit one.
        env = self.world.env
        repo = str(self.world.cases_repo)
        sha = subprocess.run(["git", "hash-object", "-w", "--stdin"], cwd=repo, env=env, input=b"x\n",
                             capture_output=True, check=True).stdout.strip()
        subprocess.run(["git", "update-index", "--add", "-z", "--index-info"], cwd=repo, env=env,
                       input=b"100644 " + sha + b"\tcases/C02/documents/\xff.md\0", check=True)
        subprocess.run(["git", "commit", "-q", "-m", "odd name"], cwd=repo, env=env, check=True)
        res = self.world.rig("check", "C01", "--ref")
        self.assertEqual(res.returncode, EXIT_FAILURE)
        self.assertNotIn("Traceback", res.stderr)
        self.assertIn("UTF-8", res.stderr)


# -- the allowlist ------------------------------------------------------------------

ALLOW = "cases/C01/allow.tsv"


class Allowlist(CheckTest):
    def test_reviewed_exception_suppresses_the_violation(self):
        self.insert_line(self.doc(1), "The next meeting is on 3 June 2013.")
        self.write(ALLOW, "# rule\tfile\tregex on the offending line\n"
                          "date_after_as_of\t%s\tnext meeting\n" % self.case.reports[1][0])
        self.assertEqual(self.check(), [])

    def test_star_matches_every_file(self):
        self.insert_line(self.doc(0), "There were 3,900,000 ordinary shares in issue.")
        self.write(ALLOW, "share_count\t*\t3,900,000\n")
        self.assertEqual(self.check(), [])

    def test_exception_is_scoped_to_its_file_rule_and_regex(self):
        self.insert_line(self.doc(1), "The next meeting is on 3 June 2013.")
        for line in ("date_after_as_of\t%s\tnext meeting\n" % self.case.reports[0][0],
                     "banned_word\t*\tnext meeting\n",
                     "date_after_as_of\t*\tannual dinner\n"):
            with self.subTest(line=line):
                self.write(ALLOW, line)
                self.assertViolations([("date_after_as_of", self.doc(1), 4)])

    def test_malformed_allowlist_is_an_error(self):
        for text in ("date_after_as_of\t*\n", "no_such_rule\t*\tx\n", "symlink\t*\tx\n",
                     "banned_word\t*\t(unclosed\n"):
            with self.subTest(text=text):
                self.write(ALLOW, text)
                res = self.world.rig("check", "C01", "--json")
                self.assertEqual(res.returncode, EXIT_FAILURE)
                self.assertIn("allow.tsv", res.stderr)
                self.assertIn("line 1", res.stderr)
                self.assertNotIn("Traceback", res.stderr)


# -- output and sources -------------------------------------------------------------

class Output(CheckTest):
    def test_human_summary_lists_each_violation(self):
        self.insert_line(self.doc(2), "Some say the moat is wide.")
        res = self.world.rig("check", "C01")
        self.assertEqual(res.returncode, EXIT_FAILURE)
        self.assertIn("1 violation", res.stdout)
        self.assertIn("[banned_word] %s:4" % self.doc(2), res.stdout)

    def test_several_violations_are_all_reported(self):
        self.insert_line(self.doc(2), "Some say the moat is wide.")
        os.chmod(str(self.path(self.doc(0))), 0o755)
        self.assertEqual(sorted(v["rule"] for v in self.check()), ["banned_word", "file_mode"])

    def test_ref_reads_the_committed_case_and_ignores_the_working_copy(self):
        self.insert_line(self.doc(2), "Some say the moat is wide.")
        git(self.world, "add", "-A")
        git(self.world, "commit", "-q", "-m", "seed a violation")
        self.write(self.doc(2), self.case.reports[2][1])  # fixed, not committed
        self.assertEqual(self.check(), [])
        self.assertViolations([("banned_word", self.doc(2), 4)], "--ref")

    def test_ref_sees_symlinks_and_modes_as_committed(self):
        os.symlink(self.case.reports[0][0], str(self.path("cases/C01/documents/04_extra.md")))
        os.chmod(str(self.path(self.doc(1))), 0o755)
        git(self.world, "add", "-A")
        git(self.world, "commit", "-q", "-m", "seed violations")
        self.assertEqual(sorted((v["rule"], v["file"]) for v in self.check("--ref")),
                         [("file_mode", self.doc(1)), ("symlink", "cases/C01/documents/04_extra.md")])


# -- review follow-up: share counts in tables, working-copy junk, odd tree names ------

def table(header, *rows):
    """A Markdown table, preceded by a blank line: the header is line +1, rows from +3."""
    out = ["", "| %s |" % " | ".join(header), "|%s" % ("---|" * len(header))]
    out += ["| %s |" % " | ".join(r) for r in rows]
    return "\n".join(out)


class ShareCountTables(CheckTest):
    # shares_in_issue is 4,000,000; a table inserted at line 4 has its first row on line 7.

    def assertRowFlagged(self, text, line=7):
        self.insert_line(self.doc(0), text)
        got = self.assertViolations([("share_count", self.doc(0), line)])
        self.write(self.doc(0), self.case.reports[0][1])
        return got

    def assertPasses(self, text):
        self.insert_line(self.doc(0), text)
        self.assertEqual(self.check(), [])
        self.write(self.doc(0), self.case.reports[0][1])

    def test_latest_year_in_millions_from_the_label(self):
        self.assertRowFlagged(table(["Year", "2010", "2011"], ["Shares in issue (m)", "3.9", "4.1"]))

    def test_raw_count_in_a_table(self):
        self.assertRowFlagged(table(["Year", "2010", "2011"],
                                    ["Ordinary shares in issue", "4,000,000", "4,100,000"]))

    def test_thousands_from_the_label(self):
        self.assertRowFlagged(table(["Year", "2011"], ["Shares in issue (000s)", "4,100"]))
        self.assertPasses(table(["Year", "2011"], ["Shares in issue (000s)", "4,000"]))

    def test_unit_from_the_header(self):
        self.assertRowFlagged(table(["Millions", "2010", "2011"], ["Shares in issue", "3.9", "4.1"]))
        self.assertPasses(table(["Millions", "2010", "2011"], ["Shares in issue", "3.8", "4.0"]))
        # A money unit in the header does not turn a raw count into millions.
        self.assertPasses(table(["SEK million", "2011"], ["Ordinary shares in issue", "4,000,000"]))

    def test_earlier_years_may_differ(self):
        self.assertPasses(table(["Year", "2009", "2010", "2011"],
                                ["Shares in issue (m)", "4.4", "4.2", "4.0"]))

    def test_newest_first_table_checks_the_latest_year(self):
        self.assertPasses(table(["Year", "2011", "2010"], ["Shares in issue (m)", "4.0", "3.8"]))
        self.assertRowFlagged(table(["Year", "2011", "2010"], ["Shares in issue (m)", "3.8", "4.0"]))

    def test_other_share_rows_are_not_share_counts(self):
        self.assertPasses(table(["Year", "2010", "2011"], ["Shares repurchased (m)", "0.5", "0.2"],
                                ["Earnings per share", "1.2", "1.4"],
                                ["Weighted average shares outstanding (m)", "4.3", "4.1"]))

    def test_number_after_the_label_in_prose(self):
        self.assertRowFlagged("Shares in issue: 4,100,000", line=4)
        self.assertPasses("Shares in issue: 4,000,000; ordinary shares outstanding: 4.0 million.")

    def test_allowlist_still_applies(self):
        self.insert_line(self.doc(0), table(["Year", "2011"], ["Shares in issue (m)", "4.1"]))
        self.write(ALLOW, "share_count\t*\tShares in issue\n")
        self.assertEqual(self.check(), [])


class WorkingCopyJunk(CheckTest):
    def commit_all(self):
        git(self.world, "add", "-A")
        git(self.world, "commit", "-q", "-m", "commit")

    def test_untracked_ds_store_is_skipped(self):
        self.write("cases/C01/documents/.DS_Store", "junk")
        self.write("cases/C01/.DS_Store", "junk")
        self.assertEqual(self.check(), [])

    def test_git_ignored_files_are_skipped(self):
        self.write(".gitignore", "*.bak\n")
        self.commit_all()
        self.write("cases/C01/documents/01_draft.bak", "old draft\n")
        self.assertEqual(self.check(), [])

    def test_tracked_hidden_and_ignored_files_are_still_flagged(self):
        self.write(".gitignore", "*.bak\n")
        self.write("cases/C01/documents/.notes", "x\n")
        self.write("cases/C01/documents/.DS_Store", "junk")
        self.write("cases/C01/documents/01_draft.bak", "old draft\n")
        git(self.world, "add", "-A")
        git(self.world, "add", "-f", "cases/C01/documents/01_draft.bak")
        git(self.world, "commit", "-q", "-m", "commit")
        want = [("non_markdown", "cases/C01/documents/%s" % n, None)
                for n in (".DS_Store", ".notes", "01_draft.bak")]
        self.assertViolations(want)
        self.assertViolations(want, "--ref")


class LineEndings(CheckTest):
    def crlf(self, index):
        self.write(self.doc(index), self.read(self.doc(index)).replace("\n", "\r\n"))

    def test_crlf_report_is_a_line_endings_violation_and_nothing_else(self):
        # One trailing CR per line is dropped, as keys.sensor_line does (#73): the sensor is
        # "sensor", not "sensor\r", so there is no content after it.
        self.crlf(1)
        got = self.assertViolations([("line_endings", self.doc(1), 1)])
        self.assertIn("CRLF", got[0]["detail"])

    def test_the_sensor_of_a_crlf_report_is_found_in_an_lf_report(self):
        self.crlf(1)
        self.insert_line(self.doc(2), self.case.reports[1][2])
        self.assertViolations([("line_endings", self.doc(1), 1),
                               ("sensor_not_unique", self.doc(2), 4)])

    def test_a_lone_crlf_line_is_reported_at_that_line(self):
        self.insert_line(self.doc(0), "Lorem ipsum.\r")
        self.assertViolations([("line_endings", self.doc(0), 4)])


class OddTreeNames(CheckTest):
    def test_a_non_utf8_case_directory_is_an_error_not_a_traceback(self):
        env = self.world.env
        repo = str(self.world.cases_repo)
        sha = subprocess.run(["git", "hash-object", "-w", "--stdin"], cwd=repo, env=env, input=b"x\n",
                             capture_output=True, check=True).stdout.strip()
        subprocess.run(["git", "update-index", "--add", "-z", "--index-info"], cwd=repo, env=env,
                       input=b"100644 " + sha + b"\tcases/\xff/case.yaml\0", check=True)
        subprocess.run(["git", "commit", "-q", "-m", "odd name"], cwd=repo, env=env, check=True)
        res = self.world.rig("set-version")
        self.assertEqual(res.returncode, EXIT_FAILURE)
        self.assertNotIn("Traceback", res.stderr)
        self.assertIn("UTF-8", res.stderr)


if __name__ == "__main__":
    unittest.main()
