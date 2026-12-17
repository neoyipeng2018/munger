"""RESULT.md's run accounting and the HARNESS_COVERAGE.md line (#48; #20
stories 29-31), written by ``experiment_report.py final <exp>``.

Every test runs real arms (``rig run-arm``), ``confirm`` and ``final``
against the fake ``claude``, as test_final.py does, and checks the
accounting against the run records on disk: every run of the experiment is
used, reused, a confirmation run, discarded (with the run that replaced it
and the failed checks) or retired by a slot reset, and the counts add up.
"""

import json
import re
import unittest

from test_confirm import READ_12, CONFIRM
from test_final import WIN_TREAT, FinalWorld
from test_freeze import RESULT, marker
from test_lock import ADDITION, EXP
from test_reuse import SECOND, ReuseWorld
from test_run_arm import INFRA

from rig import index, validity

HUMAN = ("Interpretation", "Next step", "Merge line", "Kept-addition tag")
GENERATED = re.compile(r"(?ms)^(<!-- generated: ([a-z-]+) -->\r?\n).*?^(<!-- /generated: \2 -->)\r?$")


def outside(text):
    """``text`` with every generated section's body taken out: what a person wrote."""
    return GENERATED.sub(r"\1\3", text)


def section(text, name):
    m = re.search(r"(?ms)^<!-- generated: %s -->\n(.*?)^<!-- /generated: %s -->$"
                  % (re.escape(name), re.escape(name)), text)
    return None if m is None else m.group(1)


class AccountingWorld(FinalWorld):
    def own_records(self, name=EXP):
        return [r for r in self.records() if r["experiment"] == name]

    def expected_discards(self, name=EXP, retired=()):
        """The discarded runs as the records give them, in the public shape."""
        recs = self.own_records(name)
        replaced_by = {r["replaces_run_id"]: r["run_id"] for r in recs if r.get("replaces_run_id")}
        order = {rid: i for i, rid in enumerate(index.latest(self.env))}
        out = []
        for r in sorted(recs, key=lambda r: (("baseline", "treatment").index(r["arm"]),
                                             r["case_id"], r["run_number"], order[r["run_id"]])):
            if r["disposition"] == "valid":
                continue
            out.append({"run_id": r["run_id"], "arm": r["arm"], "case": r["case_id"],
                        "run_number": r["run_number"], "disposition": r["disposition"],
                        "failed_checks": validity.failed_checks(r["validity"]),
                        "replaced_by": replaced_by.get(r["run_id"]),
                        "retired_by_reset": r["run_id"] in retired})
        return out


class OwnRuns(AccountingWorld):
    # C02 is flagged (the treatment reads 01 in 1 of its 2 runs): 10
    # confirmation runs per side (test_confirm.FlagNotConfirmed's).
    BASE = {"C02": [READ_12, READ_12] + [READ_12] * 9 + [[2]]}
    TREAT = {"C02": [READ_12, [2]] + [READ_12] * 7 + [[2]] * 3}

    def test_every_run_is_accounted_for_and_human_prose_survives_regeneration(self):
        self.experiment(cases=6, runs=2)
        # The baseline arm's first run fails (infra_failed) and is re-run.
        self.install_reads(self.BASE, self.TREAT, sequence=[INFRA])
        self.ok_arm("baseline")
        self.freeze(6)
        # The treatment's first three slots are given up and reset.
        self.install(reads=None, treatment_file=ADDITION, sequence=None, **INFRA)
        self.failed_arm("treatment", "no valid run after 3 attempts")
        for case in ("C01", "C02", "C03"):
            res = self.rig("run-arm", EXP, "treatment", "--reset-slot", case, "1",
                           "--reason", "outage on the private host name")
            self.assertEqual(res.returncode, 0, res.stdout + res.stderr)
        self.install_reads(self.BASE, self.TREAT, exit=None)
        self.ok_arm("treatment")
        self.ok_confirm()
        res = self.ok_final()

        pub = self.public()
        acc = pub["run_accounting"]
        retired = {rid for e in self.final_results()["slot_resets"]["treatment"]
                   for rid in e["retired_run_ids"]}
        self.assertEqual(len(retired), 9)
        self.assertEqual(acc["arms"], {
            "baseline": {"used": 12, "reused": 0, "confirmation": CONFIRM, "discarded": 1,
                         "retired": 0, "resets": 0, "runs": 12 + CONFIRM + 1},
            "treatment": {"used": 12, "reused": 0, "confirmation": CONFIRM, "discarded": 0,
                          "retired": 9, "resets": 3, "runs": 12 + CONFIRM + 9}})
        # Every run of the experiment is counted once.
        self.assertEqual(sum(a["runs"] for a in acc["arms"].values()), len(self.own_records()))
        # The discarded runs, as the records give them: why, and what replaced them.
        self.assertEqual(acc["discarded_runs"], self.expected_discards(retired=retired))
        (base,) = [d for d in acc["discarded_runs"] if d["arm"] == "baseline"]
        self.assertEqual(base["disposition"], "infra_failed")
        self.assertTrue(base["failed_checks"])
        self.assertIsNotNone(base["replaced_by"])
        self.assertIn(base["replaced_by"], pub["baseline_run_ids"])
        # A retired chain: each attempt replaced by the next; the last by none (the reset).
        chains = [d for d in acc["discarded_runs"] if d["retired_by_reset"]]
        self.assertEqual(sorted(d["case"] for d in chains), ["C01"] * 3 + ["C02"] * 3 + ["C03"] * 3)
        self.assertEqual(sum(d["replaced_by"] is None for d in chains), 3)
        self.assertEqual((acc["reused_runs"], acc["reuse_misses"]), ([], []))
        self.assertEqual(acc["arms"]["treatment"]["resets"], pub["slot_resets"]["treatment"]["resets"])

        text = self.result_md()
        body = section(text, "run-accounting")
        self.assertIsNotNone(body)
        self.assertIn("| Baseline | 12 | 0 | %d | 1 | 0 | 0 | %d |" % (CONFIRM, 13 + CONFIRM),
                      body)
        self.assertIn("| Treatment | 12 | 0 | %d | 0 | 9 | 3 | %d |" % (CONFIRM, 21 + CONFIRM),
                      body)
        self.assertIn(base["run_id"], body)
        self.assertIn(base["replaced_by"], body)
        self.assertNotIn("outage", text, "a reset's reason stays private")

        # The HARNESS_COVERAGE.md line: printed, published and in RESULT.md.
        line = pub["harness_coverage"]
        self.assertIn("HARNESS_COVERAGE.md Result column: %s" % line, res.stdout)
        self.assertIn(line, section(text, "harness-coverage"))
        self.assertTrue(line.startswith("**%s**" % pub["outcome"]), line)
        self.assertIn("n = 6 cases x 2 runs per arm", line)
        self.assertIn("90% interval", line)
        self.assertIn("experiments/%s/RESULT.md" % EXP, line)
        self.assertIn("3 treatment slot resets", line)
        self.assertNotIn("|", line, "it goes in a table cell")

        # The human sections are scaffolded empty on the first write.
        for title in HUMAN:
            self.assertIn("## %s\n\n_To be written._\n" % title, text)

        # Regenerate twice, with a person's edits in between: everything
        # outside the generated sections is kept byte for byte, and the
        # generated sections are rewritten.
        path = self.repo / RESULT
        edited = (text.replace("## Interpretation\n\n_To be written._",
                               "## Interpretation\n\nIt read more.  \nTrailing spaces kept.")
                  .replace(body, "tampered\n") + "\nA closing note.\n")
        path.write_text(edited, encoding="utf-8")
        self.ok_final()
        once = self.result_md()
        self.assertEqual(outside(once), outside(edited))
        self.assertEqual(section(once, "run-accounting"), body)
        edited = once.replace("## Next step\n\n_To be written._",
                              "## Next step\n\nTry the skill.")
        path.write_text(edited, encoding="utf-8")
        self.ok_final()
        twice = self.result_md()
        self.assertEqual(outside(twice), outside(edited))
        self.assertIn("It read more.  \nTrailing spaces kept.", twice)
        self.assertIn("Try the skill.", twice)
        self.assertEqual(twice.replace("Try the skill.", "_To be written._", 1), once)
        self.assertEqual(self.public(), pub)


class Reused(ReuseWorld, AccountingWorld):
    # 002's baseline reuses run 1 of C01-C05 from 001. 001's C06 run now
    # records another effort (a hand-appended index line): a miss, so 002
    # runs C06 run 1 itself.

    def test_reused_runs_and_reuse_misses_are_accounted_for(self):
        self.install(reads={marker(c): {"baseline": [READ_12], "treatment": [[1, 2, 3]]}
                            for c in ("C01", "C02", "C03", "C04", "C05", "C06")},
                     treatment_file=ADDITION)
        first = self.first_baseline(cases=6, runs=1)
        missed = first[("C06", 1)]
        self.append_index(dict(index.latest(self.env)[missed], requested_effort="low"))
        self.on_main("docs/NOTES.md", "a docs-only change: not part of the harness\n")
        self.second(cases=6, runs=2)
        self.ok_arm2("baseline")
        self.freeze_second(6)
        self.ok_arm2("treatment")
        self.assertEqual(self.report("confirm", SECOND).returncode, 0)
        res = self.report("final", SECOND)
        self.assertEqual(res.returncode, 0, res.stdout + res.stderr)
        pub = json.loads((self.repo / "experiments" / SECOND / "results.public.json")
                         .read_text(encoding="utf-8"))
        acc = pub["run_accounting"]
        self.assertEqual(acc["arms"], {
            "baseline": {"used": 7, "reused": 5, "confirmation": 0, "discarded": 0,
                         "retired": 0, "resets": 0, "runs": 12},
            "treatment": {"used": 12, "reused": 0, "confirmation": 0, "discarded": 0,
                          "retired": 0, "resets": 0, "runs": 12}})
        self.assertEqual(acc["reused_runs"], [
            {"run_id": first[(c, 1)], "case": c, "run_number": 1,
             "experiment": "001-read-before-stop", "source_run_number": 1}
            for c in ("C01", "C02", "C03", "C04", "C05")])
        self.assertEqual(acc["reuse_misses"], [
            {"run_id": missed, "case": "C06", "experiment": "001-read-before-stop",
             "run_number": 1, "differs": ["requested_effort"]}])
        self.assertEqual(acc["discarded_runs"], [])

        text = (self.repo / "experiments" / SECOND / "RESULT.md").read_text(encoding="utf-8")
        body = section(text, "run-accounting")
        self.assertIn("| Baseline | 7 | 5 | 0 | 0 | 0 | 0 | 12 |", body)
        self.assertIn("| %s | C01 | 1 | 001-read-before-stop | 1 |" % first[("C01", 1)], body)
        self.assertIn("| %s | C06 | 001-read-before-stop | 1 | requested_effort |" % missed, body)
        # The differing values (here an effort; for a case tree, a hash) stay private.
        self.assertNotIn('"low"', json.dumps(pub))
        self.assertIn("**Win**", pub["harness_coverage"])
        self.assertIn("HARNESS_COVERAGE.md Result column: ", res.stdout)


class HumanEdits(AccountingWorld):
    def test_crlf_prose_is_kept_byte_for_byte(self):
        # A RESULT.md saved with Windows line endings: regenerating must not
        # turn the person's CRLF prose into LF.
        self.through_confirm(treat=WIN_TREAT)
        self.ok_final()
        path = self.repo / RESULT
        crlf = (self.result_md().replace("## Interpretation\n\n_To be written._",
                                         "## Interpretation\n\nWritten on Windows.")
                .replace("\n", "\r\n"))
        path.write_bytes(crlf.encode("utf-8"))
        self.ok_final()
        after = path.read_bytes().decode("utf-8")
        self.assertEqual(outside(after), outside(crlf))
        self.assertIn("Written on Windows.\r\n", after)
        self.assertIsNone(re.search(r"[^\r]\n", after), "the file stays CRLF throughout")
        self.assertEqual(self.public()["run_accounting"]["arms"]["treatment"]["used"], 12)

    def test_markers_quoted_in_a_code_block_are_refused_not_overwritten(self):
        # A RESULT.md from before #48 (no run-accounting section) whose prose
        # quotes the section's markers in a code block: final must not take
        # the quote for the section and overwrite what the person wrote.
        self.through_confirm(treat=WIN_TREAT)
        self.ok_final()
        path = self.repo / RESULT
        text = self.result_md()
        real = re.search(r"(?ms)^<!-- generated: run-accounting -->\n.*?"
                         r"^<!-- /generated: run-accounting -->\n", text).group(0)
        quoted = ("## Interpretation\n\nThe rig fills this in:\n\n```\n"
                  "<!-- generated: run-accounting -->\n(the counts per arm)\n"
                  "<!-- /generated: run-accounting -->\n```")
        edited = text.replace(real, "").replace("## Interpretation\n\n_To be written._", quoted)
        path.write_text(edited, encoding="utf-8")
        before = path.read_bytes()
        self.refused_final("code block")
        self.assertEqual(path.read_bytes(), before)


if __name__ == "__main__":
    unittest.main()
