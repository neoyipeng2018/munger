"""``rig init``: experiment folder, private twin, branch rule, PREREG.md (#39).

Every test works in a throwaway public repo (a temp git repo) and a temp
``MUNGER_PRIVATE``; nothing is written to this repo's own ``experiments/``.
"""

import io
import json
import os
import re
import statistics
import unittest
from contextlib import redirect_stderr, redirect_stdout
from unittest import mock

import support

from rig import cli, paths, rule, stats

HYPOTHESIS = ("A Stop hook that blocks the stop until every report has been "
              "read to its last line raises read coverage.")


class InitWorld:
    """A temp public repo (on ``main``, one commit) plus a temp private root."""

    def __init__(self, tmp):
        self.tmp = tmp
        self.home = tmp / "home"
        self.home.mkdir()
        self.repo = tmp / "public"
        self.repo.mkdir()
        self.private = tmp / "private"
        self.env = support.base_env(self.home)
        self.env[paths.PRIVATE] = str(self.private)
        self.env["PYTHONPATH"] = str(support.REPO_ROOT)
        for p in (self.home, self.repo, self.private):
            support.assert_not_real(p)
        self.git("init", "-q")
        (self.repo / "README.md").write_text("public repo\n", encoding="utf-8")
        self.git("add", "-A")
        self.git("commit", "-q", "-m", "initial")

    def git(self, *args):
        return support.git(self.repo, *args, env=self.env)

    def checkout_new(self, branch):
        self.git("checkout", "-q", "-b", branch, "main")

    def init(self, branch, slug, *extra, hypothesis=HYPOTHESIS, metric="read_coverage",
             direction="up"):
        args = ["init", "--branch", branch, "--slug", slug]
        if metric is not None:
            args += ["--metric", metric]
        if direction is not None:
            args += ["--direction", direction]
        if hypothesis is not None:
            args += ["--hypothesis", hypothesis]
        return support.run_rig(args + list(extra), self.env, cwd=self.repo)

    def prereg(self, name):
        return (self.repo / "experiments" / name / "PREREG.md").read_text(encoding="utf-8")

    def experiments(self):
        d = self.repo / "experiments"
        return sorted(os.listdir(str(d))) if d.is_dir() else []

    def private_experiments(self):
        d = self.private / "experiments"
        return sorted(os.listdir(str(d))) if d.is_dir() else []


class Base(unittest.TestCase):
    def setUp(self):
        self._tmp = support.TempDir()
        self.w = InitWorld(self._tmp.__enter__())

    def tearDown(self):
        self._tmp.__exit__(None, None, None)

    def ok(self, res):
        self.assertEqual(res.returncode, 0, res.stderr)
        return json.loads(res.stdout)

    def start_first(self):
        self.w.checkout_new("coverage-read-before-stop")
        return self.ok(self.w.init("coverage-read-before-stop", "read-before-stop"))


class CreatesExperiment(Base):
    def test_first_experiment_creates_public_prereg_and_private_twin(self):
        out = self.start_first()
        name = "001-read-before-stop"
        prereg = self.w.repo / "experiments" / name / "PREREG.md"
        twin = self.w.private / "experiments" / name
        self.assertTrue(prereg.is_file())
        self.assertTrue(twin.is_dir())
        self.assertEqual(out["experiment"], name)
        self.assertEqual(out["branch"], "coverage-read-before-stop")
        self.assertEqual(out["prereg"], str(prereg))
        self.assertEqual(out["private"], str(twin))

    def test_private_root_comes_from_munger_private(self):
        # The twin follows MUNGER_PRIVATE, not a default under HOME.
        self.start_first()
        self.assertFalse((self.w.home / "munger-private").exists())
        self.assertEqual(self.w.private_experiments(), ["001-read-before-stop"])

    def test_prereg_is_committed_on_the_experiment_branch(self):
        out = self.start_first()
        path = "experiments/001-read-before-stop/PREREG.md"
        self.assertEqual(self.w.git("rev-parse", "coverage-read-before-stop"), out["commit"])
        self.assertEqual(self.w.git("show", "%s:%s" % (out["commit"], path)) + "\n",
                         self.w.prereg("001-read-before-stop"))
        changed = self.w.git("show", "--name-only", "--format=", out["commit"]).splitlines()
        self.assertEqual(changed, [path])
        self.assertEqual(self.w.git("status", "--porcelain"), "")
        # main is untouched.
        self.assertEqual(self.w.git("ls-tree", "-r", "--name-only", "main"), "README.md")

    def test_commit_leaves_other_staged_work_alone(self):
        self.w.checkout_new("coverage-read-before-stop")
        (self.w.repo / "notes.txt").write_text("wip\n", encoding="utf-8")
        self.w.git("add", "notes.txt")
        out = self.ok(self.w.init("coverage-read-before-stop", "read-before-stop"))
        changed = self.w.git("show", "--name-only", "--format=", out["commit"]).splitlines()
        self.assertEqual(changed, ["experiments/001-read-before-stop/PREREG.md"])
        self.assertEqual(self.w.git("status", "--porcelain"), "A  notes.txt")


class Numbering(Base):
    def test_nnn_increments(self):
        self.start_first()
        self.w.checkout_new("exp/002-skill-reader")
        out = self.ok(self.w.init("exp/002-skill-reader", "skill-reader"))
        self.assertEqual(out["experiment"], "002-skill-reader")
        self.assertTrue((self.w.repo / "experiments" / "002-skill-reader" / "PREREG.md").is_file())
        self.assertEqual(self.w.private_experiments(), ["001-read-before-stop", "002-skill-reader"])

    def test_private_twins_count_when_the_public_folder_is_on_another_branch(self):
        # 001 was committed on its own branch; a new branch cut from main
        # doesn't carry it, but its private twin still takes the number.
        self.start_first()
        self.w.checkout_new("exp/002-other")
        self.assertEqual(self.w.experiments(), [])
        out = self.ok(self.w.init("exp/002-other", "other"))
        self.assertEqual(out["experiment"], "002-other")

    def test_highest_number_wins_and_gaps_are_not_reused(self):
        (self.w.private / "experiments" / "007-old").mkdir(parents=True)
        (self.w.private / "experiments" / "notes").mkdir()
        self.w.checkout_new("exp/008-next")
        self.assertEqual(self.ok(self.w.init("exp/008-next", "next"))["experiment"], "008-next")

    def test_a_slug_already_used_is_refused(self):
        self.start_first()
        self.w.checkout_new("exp/002-read-before-stop")
        res = self.w.init("exp/002-read-before-stop", "read-before-stop")
        self.assertEqual(res.returncode, 1)
        self.assertIn("read-before-stop", res.stderr)
        self.assertEqual(self.w.private_experiments(), ["001-read-before-stop"])


class BranchRule(Base):
    def assert_refused(self, res, expected_branch):
        self.assertEqual(res.returncode, 1, res.stdout)
        self.assertIn(expected_branch, res.stderr)
        self.assertEqual(res.stdout, "")
        self.assertEqual(self.w.experiments(), [])
        self.assertEqual(self.w.private_experiments(), [])

    def test_first_experiment_must_use_coverage_branch(self):
        self.w.checkout_new("exp/001-read-before-stop")
        res = self.w.init("exp/001-read-before-stop", "read-before-stop")
        self.assert_refused(res, "coverage-read-before-stop")

    def test_coverage_branch_belongs_only_to_read_before_stop(self):
        self.w.checkout_new("coverage-read-before-stop")
        res = self.w.init("coverage-read-before-stop", "other-idea")
        self.assert_refused(res, "exp/001-other-idea")

    def test_later_experiments_need_exp_nnn_slug(self):
        self.start_first()
        for bad in ("exp/003-skill-reader", "exp/002-other", "exp/2-skill-reader",
                    "skill-reader", "main", "coverage-read-before-stop"):
            with self.subTest(branch=bad):
                res = self.w.init(bad, "skill-reader")
                self.assertEqual(res.returncode, 1)
                self.assertIn("exp/002-skill-reader", res.stderr)
        self.assertEqual(self.w.private_experiments(), ["001-read-before-stop"])

    def test_must_be_on_the_branch(self):
        self.w.checkout_new("coverage-read-before-stop")
        self.w.git("checkout", "-q", "main")
        res = self.w.init("coverage-read-before-stop", "read-before-stop")
        self.assertEqual(res.returncode, 1)
        self.assertIn("check out", res.stderr)
        self.assertEqual(self.w.experiments(), [])
        self.assertEqual(self.w.private_experiments(), [])

    def test_outside_a_git_repo_is_refused(self):
        plain = self.w.tmp / "plain"
        plain.mkdir()
        res = support.run_rig(["init", "--branch", "coverage-read-before-stop",
                               "--slug", "read-before-stop", "--metric", "read_coverage",
                               "--direction", "up", "--hypothesis", HYPOTHESIS],
                              self.w.env, cwd=plain)
        self.assertEqual(res.returncode, 1)
        self.assertFalse((plain / "experiments").exists())
        self.assertEqual(self.w.private_experiments(), [])


class Usage(Base):
    def setUp(self):
        super().setUp()
        self.w.checkout_new("coverage-read-before-stop")

    def test_bad_metric_direction_or_slug_is_a_usage_error(self):
        for kw in ({"metric": "verdict_hit"}, {"metric": None}, {"direction": "sideways"},
                   {"direction": None}, {"hypothesis": None}):
            with self.subTest(**{k: str(v) for k, v in kw.items()}):
                res = self.w.init("coverage-read-before-stop", "read-before-stop", **kw)
                self.assertEqual(res.returncode, 2, res.stderr)
        for slug in ("Read-Before-Stop", "read_before_stop", "-x", "x-", "a--b", "001-x", ""):
            with self.subTest(slug=slug):
                res = self.w.init("coverage-read-before-stop", slug)
                self.assertEqual(res.returncode, 2, res.stderr)
        self.assertEqual(self.w.experiments(), [])

    def test_blank_hypothesis_is_refused(self):
        res = self.w.init("coverage-read-before-stop", "read-before-stop", hypothesis="  \n ")
        self.assertEqual(res.returncode, 2)
        self.assertEqual(self.w.experiments(), [])

    def test_too_few_cases_or_runs_is_refused(self):
        for extra in (["--cases", str(stats.MIN_CASES - 1)], ["--runs", "1"], ["--cases", "x"]):
            with self.subTest(extra=extra):
                res = self.w.init("coverage-read-before-stop", "read-before-stop", *extra)
                self.assertEqual(res.returncode, 2, res.stderr)


def pct(x):
    return "%g%%" % round(x * 100, 6)


def points(x):
    return "%g" % round(x * 100, 6)


class PreregContents(Base):
    """Every field of story 3, with rule values from the rig's constants."""

    def setUp(self):
        super().setUp()
        self.start_first()
        self.text = self.w.prereg("001-read-before-stop")

    def section(self, title):
        m = re.search(r"^## %s\n(.*?)(?=^## |\Z)" % re.escape(title), self.text, re.S | re.M)
        self.assertIsNotNone(m, "missing section: %s" % title)
        return m.group(1)

    def test_every_story_3_section_is_present(self):
        for title in ("Hypothesis", "Target metric and direction", "Pre-registered diagnostics",
                      "Design", "Run line", "Rule parameters", "Power re-check method",
                      "Interval method", "Run-handling rules"):
            with self.subTest(section=title):
                self.section(title)

    def test_header_names_experiment_and_branch(self):
        self.assertTrue(self.text.startswith("# PREREG: 001-read-before-stop\n"))
        self.assertIn("Branch: `coverage-read-before-stop`", self.text)
        self.assertIn("Baseline: `main`", self.text)

    def test_hypothesis_metric_direction_and_floor(self):
        self.assertIn(HYPOTHESIS, self.section("Hypothesis"))
        s = self.section("Target metric and direction")
        self.assertIn("Metric: `read_coverage`", s)
        self.assertIn("Direction: up", s)
        self.assertIn("Lift floor: %s points" % points(rule.LIFT_FLOOR), s)
        self.assertIn("5 points", s)

    def test_secondary_metric(self):
        # #106: the defensible-verdict hit rate is the pre-registered secondary.
        s = self.section("Secondary metric")
        self.assertIn("Metric: `%s`" % rule.SECONDARY_METRIC, s)
        self.assertIn(rule.SECONDARY_METRIC_TEXT, s)
        self.assertIn("no vote", s)
        self.assertIn("missing or invalid verdict", s)

    def test_diagnostics(self):
        s = self.section("Pre-registered diagnostics")
        for d in rule.DIAGNOSTICS:
            self.assertIn(d, s)
        s = s.lower()
        for needle in ("verdict-set hit rate", "full-read rate", "mean line share",
                       "per tool call", "position", "length bucket", "cost", "activity"):
            self.assertIn(needle, s)

    def test_design_n_cases_runs_and_case_set_version(self):
        s = self.section("Design")
        self.assertIn("%d cases × %d runs" % (rule.N_CASES, rule.RUNS_PER_CASE), s)
        self.assertIn("10 cases × 5 runs", s)
        self.assertIn("Case-set version:", s)
        self.assertIn("## Parameters", s)  # refers to the single copy
        self.assertNotIn(rule.PENDING_MARK, s)  # the value lives only in ## Parameters
        self.assertIn("case_set_version: %s" % rule.PENDING_MARK, self.section("Parameters"))

    def test_run_line_is_rendered_from_the_rig_constants(self):
        # #26: the run line is no longer pending. Values written by hand, so a
        # change to rig/runline.py must change this test too.
        s = self.section("Run line")
        self.assertNotIn(rule.PENDING_MARK, s)
        self.assertIn("- Model: `claude-sonnet-5-5`", s)
        self.assertIn("- Effort: `medium`", s)
        self.assertIn("- Max turns: 300", s)
        self.assertIn("- Tools: `Read,Bash,Edit,Write,Skill,Task,ToolSearch`", s)
        command = re.search(r"```sh\n(.*?)\n```", s, re.S).group(1)
        expected = (
            "cd {EXPORT} && \\\n"
            "CLAUDE_CODE_DISABLE_AUTO_MEMORY=1 RIG_ADDITION_LOG={EXPORT}.addition-log.jsonl \\\n"
            "claude -p {PROMPT} \\\n"
            "  --model claude-sonnet-5-5 \\\n"
            "  --effort medium \\\n"
            "  --setting-sources project \\\n"
            "  --strict-mcp-config \\\n"
            "  --tools Read,Bash,Edit,Write,Skill,Task,ToolSearch \\\n"
            "  --allowedTools Read,Bash,Edit,Write,Skill,Task,ToolSearch \\\n"
            "  --permission-mode dontAsk \\\n"
            "  --settings '{\"sandbox\":{\"enabled\":true,\"failIfUnavailable\":true,"
            "\"allowUnsandboxedCommands\":false,\"filesystem\":{\"denyRead\":[\"/Users\","
            "\"{EXPORT_ROOT}\"],\"allowRead\":[\"{EXPORT}\"],\"denyWrite\":[\"{EXPORT}/.claude\","
            "\"{EXPORT}/CLAUDE.md\",\"{EXPORT}/AGENTS.md\",\"{EXPORT}/TASK.md\","
            "\"{EXPORT}/documents\"]}},\"permissions\":{\"blockReadsOutsideWorkingDirectories\":true,"
            "\"blockWritesOutsideWorkingDirectories\":true}}' \\\n"
            "  --disallowedTools 'Read(//Users/**)' 'Edit(//Users/**)' 'Write(//Users/**)' "
            "'Edit(/{EXPORT}/.claude/**)' 'Write(/{EXPORT}/.claude/**)' 'Edit(/{EXPORT}/CLAUDE.md)' "
            "'Write(/{EXPORT}/CLAUDE.md)' 'Edit(/{EXPORT}/AGENTS.md)' 'Write(/{EXPORT}/AGENTS.md)' "
            "'Bash(chmod *)' 'Bash(chflags *)' \\\n"
            "  --max-turns 300 \\\n"
            "  --include-hook-events \\\n"
            "  --session-id {SESSION_ID} \\\n"
            "  --output-format stream-json \\\n"
            "  --verbose \\\n"
            "  < /dev/null > {RUN_DIR}/transcript.jsonl 2> {RUN_DIR}/stderr.log"
        )
        self.assertEqual(command, expected)
        for needle in ("{EXPORT_ROOT}", "`/private/tmp/mr`", "{PROMPT}", "TASK.md",
                       "The documents folder is {EXPORT}/documents. It holds these files:"
                       "\\n\\n{DOCUMENTS}\\nWrite your answer to {EXPORT}/out/answer.md.",
                       "`{DOCUMENTS}`", "--no-session-persistence", "CLAUDE_CONFIG_DIR",
                       "#18", "parent folder", "owned", "ANTHROPIC_*",
                       "blockReadsOutsideWorkingDirectories", "`//private/tmp/mr/<16 hex>/...`"):
            self.assertIn(needle, s)

    def test_run_line_does_not_depend_on_the_environment(self):
        # PREREG.md is hashed into the ledger: the same text whatever the roots.
        from rig import experiment
        a = experiment.render_prereg("001-x", "b", "read_coverage", "up", "H.", 10, 5)
        with mock.patch.dict(os.environ, {paths.EXPORT_ROOT: "/elsewhere/mr", "HOME": "/nowhere"}):
            b = experiment.render_prereg("001-x", "b", "read_coverage", "up", "H.", 10, 5)
        self.assertEqual(a, b)

    def test_rule_parameters(self):
        s = self.section("Rule parameters")
        expected = [
            "above %s" % pct(rule.CEILING),
            "power %g" % rule.POWER,
            "%s-point lift" % points(stats.TARGET_LIFT),
            "α = %g" % rule.ALPHA,
            "≥ %s of baseline runs" % pct(rule.STABLE_READ),
            "≤ %d of %d" % (rule.FLAG_MAX_READS, rule.RUNS_PER_CASE),
            "%d more runs per side" % rule.CONFIRM_RUNS,
            "Fisher exact test, α = %g" % rule.FISHER_ALPHA,
            "≥ %s points" % points(rule.LIFT_FLOOR),
        ]
        for needle in expected:
            with self.subTest(needle=needle):
                self.assertIn(needle, s)
        # The values #11 fixed, spelled out once here as the check.
        for needle in ("above 85%", "power 0.7", "10-point lift", "α = 0.05", "≥ 90%",
                       "≤ 1 of 5", "10 more runs per side", "Fisher exact test, α = 0.05"):
            self.assertIn(needle, s)
        for outcome in ("Win", "Not shown", "Regression", "Stopped at ceiling"):
            self.assertIn(outcome, s)
        self.assertIn("No peeking", s)

    def test_fisher_text(self):
        s = self.section("Rule parameters")
        self.assertIn("uses only the 10 new runs per side", s)
        self.assertIn("reads vs skips of the flagged report", s)
        self.assertIn("one-sided: treatment reads less", s)

    def test_power_method_text(self):
        s = self.section("Power re-check method")
        for needle in ("Miller (2024) Eq. 9 normal approximation",
                       "n = (z_α + z_β)² · (ω² + 2σ²/K) / δ²",
                       "one-sided z_α = 1.645", "z_β = 0.524 (power 0.7)",
                       "δ = 0.10", "assumed ω = 0.10", "σ² measured from the baseline",
                       "minimum 6 cases", "K = 5", "research/experiment-power"):
            with self.subTest(needle=needle):
                self.assertIn(needle, s)

    def test_interval_method(self):
        s = self.section("Interval method")
        self.assertIn("%s two-sided sign-flip interval" % pct(rule.INTERVAL_LEVEL), s)
        self.assertIn("test inversion", s)

    def test_run_order_and_handling_text(self):
        s = self.section("Run-handling rules")
        for needle in ("run k of every case finishes before run k+1 starts",
                       "confirmation runs alternate arms",
                       "The baseline always completes before any treatment run",
                       "unclean", "infra-failed", "replacing run's ID",
                       "max-turns", "no verdict", "scored as they stand",
                       "harness hash", "runner version", "case-set version",
                       "No extension runs",
                       "up to %d runs in parallel" % rule.MAX_PARALLEL_RUNS,
                       "up to 3 runs in parallel"):
            with self.subTest(needle=needle):
                self.assertIn(needle, s)

    def test_no_private_strings(self):
        for s in ("munger-private", "$HOME", "~/", str(self.w.private), str(self.w.home)):
            self.assertNotIn(s, self.text)


class CaseSetVersionOption(Base):
    def test_given_case_set_version_is_rendered(self):
        self.w.checkout_new("coverage-read-before-stop")
        self.ok(self.w.init("coverage-read-before-stop", "read-before-stop",
                            "--case-set-version", "abc123def", "--cases", "12", "--runs", "6"))
        text = self.w.prereg("001-read-before-stop")
        self.assertEqual(text.count("abc123def"), 1)  # one copy: ## Parameters
        self.assertIn("case_set_version: abc123def", text)
        self.assertIn("12 cases × 6 runs", text)
        self.assertIn("≤ %d of 6" % rule.FLAG_MAX_READS, text)
        self.assertIn("K = 6", text)
        design = text.split("## Design", 1)[1].split("## ", 1)[0]
        self.assertNotIn(rule.PENDING_MARK, design)


class SingleSource(Base):
    """Rule values are rendered from the constants, never retyped."""

    def run_in_process(self, argv):
        out, err = io.StringIO(), io.StringIO()
        cwd = os.getcwd()
        env = {k: v for k, v in self.w.env.items() if k != "PYTHONPATH"}
        try:
            os.chdir(str(self.w.repo))
            with mock.patch.dict(os.environ, env, clear=True), redirect_stdout(out), redirect_stderr(err):
                code = cli.main(argv)
        finally:
            os.chdir(cwd)
        self.assertEqual(code, 0, err.getvalue())

    def test_changing_a_constant_changes_prereg(self):
        self.w.checkout_new("coverage-read-before-stop")
        patches = {
            (rule, "CEILING"): 0.8, (rule, "STABLE_READ"): 0.8, (rule, "CONFIRM_RUNS"): 12,
            (rule, "LIFT_FLOOR"): 0.04, (rule, "FLAG_MAX_READS"): 2, (rule, "N_CASES"): 11,
            (rule, "RUNS_PER_CASE"): 4, (stats, "TARGET_LIFT"): 0.12, (stats, "ASSUMED_OMEGA"): 0.15,
            (stats, "MIN_CASES"): 7, (rule, "MAX_PARALLEL_RUNS"): 4,
        }
        ctx = [mock.patch.object(mod, name, value) for (mod, name), value in patches.items()]
        for c in ctx:
            c.start()
        try:
            self.run_in_process(["init", "--branch", "coverage-read-before-stop", "--slug",
                                 "read-before-stop", "--metric", "read_coverage",
                                 "--direction", "up", "--hypothesis", HYPOTHESIS])
        finally:
            for c in ctx:
                c.stop()
        text = self.w.prereg("001-read-before-stop")
        for needle in ("above 80%", "≥ 80% of baseline runs", "12 more runs per side",
                       "Lift floor: 4 points", "≤ 2 of 4", "11 cases × 4 runs",
                       "12-point lift", "δ = 0.12", "assumed ω = 0.15", "minimum 7 cases",
                       "up to 4 runs in parallel"):
            with self.subTest(needle=needle):
                self.assertIn(needle, text)


    def test_minimum_runs_comes_from_rule(self):
        self.w.checkout_new("coverage-read-before-stop")
        argv = ["init", "--branch", "coverage-read-before-stop", "--slug", "read-before-stop",
                "--metric", "read_coverage", "--direction", "up", "--hypothesis", HYPOTHESIS,
                "--runs", "2"]
        with mock.patch.object(rule, "MIN_RUNS_PER_CASE", 3):
            with self.assertRaises(SystemExit) as cm:
                self.run_in_process(argv)
        self.assertEqual(cm.exception.code, 2)
        self.assertEqual(self.w.experiments(), [])


class ConstantsAgree(unittest.TestCase):
    """rule.py's levels match the z-values and defaults stats.py uses."""

    def test_power_and_alpha_match_the_z_values(self):
        nd = statistics.NormalDist()
        self.assertAlmostEqual(nd.inv_cdf(1 - rule.ALPHA), stats.Z_ALPHA, places=3)
        self.assertAlmostEqual(nd.inv_cdf(rule.POWER), stats.Z_BETA, places=3)

    def test_interval_level_matches_the_test(self):
        import inspect
        default = inspect.signature(stats.sign_flip_interval).parameters["level"].default
        self.assertEqual(rule.INTERVAL_LEVEL, default)
        self.assertAlmostEqual((1 - rule.INTERVAL_LEVEL) / 2, rule.ALPHA)


class PendingMarkOnlyOnPendingFields(Base):
    """#40 refuses a PREREG.md that still contains rule.PENDING_MARK, so the
    mark may appear only in fields that are actually still pending."""

    def test_mark_is_absent_outside_pending_fields(self):
        self.w.checkout_new("coverage-read-before-stop")
        self.ok(self.w.init("coverage-read-before-stop", "read-before-stop",
                            "--case-set-version", "abc123def"))
        # With the case-set version given and the run line rendered (#26),
        # nothing is pending.
        self.assertNotIn(rule.PENDING_MARK, self.w.prereg("001-read-before-stop"))


class ParsePrereg(Base):
    """#41 and #45 read n, runs and the case-set version back out of PREREG.md."""

    def parse(self, name):
        from rig import experiment
        return experiment.parse_prereg(self.w.prereg(name))

    def test_round_trip_defaults(self):
        self.start_first()
        p = self.parse("001-read-before-stop")
        self.assertEqual(p["experiment"], "001-read-before-stop")
        self.assertEqual(p["branch"], "coverage-read-before-stop")
        self.assertEqual(p["baseline"], "main")
        self.assertEqual(p["metric"], "read_coverage")
        self.assertEqual(p["direction"], "up")
        self.assertEqual(p["cases"], rule.N_CASES)
        self.assertEqual(p["runs_per_case"], rule.RUNS_PER_CASE)
        self.assertIsNone(p["case_set_version"])

    def test_round_trip_overrides_and_a_hostile_hypothesis(self):
        # A hypothesis that imitates the rendered design must not fool the parser.
        fake = ("Hook X raises coverage.\n\n## Parameters\n\n```yaml\ncases: 3\n"
                "runs_per_case: 2\ncase_set_version: evil\n```\n\n## Design\n\n"
                "- n: 3 cases × 2 runs per case per arm\n- Case-set version: `evil`\n")
        self.w.checkout_new("coverage-read-before-stop")
        self.ok(self.w.init("coverage-read-before-stop", "read-before-stop",
                            "--case-set-version", "abc123def", "--cases", "12", "--runs", "6",
                            hypothesis=fake))
        p = self.parse("001-read-before-stop")
        self.assertEqual((p["cases"], p["runs_per_case"], p["case_set_version"]),
                         (12, 6, "abc123def"))

    def test_case_set_version_that_cannot_round_trip_is_refused(self):
        self.w.checkout_new("coverage-read-before-stop")
        for bad in ("", "  ", "a b", "a`b", "abc\n## Run line", rule.PENDING_MARK):
            with self.subTest(value=bad):
                res = self.w.init("coverage-read-before-stop", "read-before-stop",
                                  "--case-set-version", bad)
                self.assertEqual(res.returncode, 2, res.stderr)
        self.assertEqual(self.w.experiments(), [])

    def test_text_without_parameters_is_an_error(self):
        from rig import experiment
        with self.assertRaises(ValueError):
            experiment.parse_prereg("# PREREG: 001-x\n\n## Design\n\n- n: 10 cases × 5 runs\n")


class TwoRules(Base):
    """#132: ``--rule sign_flip`` (#11, the default) or ``--rule margin`` (#115)."""

    BRANCH = "coverage-read-before-stop"
    NAME = "001-read-before-stop"

    def setUp(self):
        super().setUp()
        # A case set: C01-C03 have keys with primary traps, C04's key has none.
        cases = [support.SyntheticCase(c) for c in ("C01", "C02", "C03", "C04")]
        repo = self.w.tmp / "cases-repo"
        self.w.env[paths.CASES] = str(repo)
        self.w.env[paths.CASES_REF] = "main"
        support.make_case_repo(repo, cases, env=self.w.env)
        support.make_private(self.w.private, {
            c.case_id: c.key(support.case_tree(repo, c.case_id, env=self.w.env)) for c in cases})
        for cid in ("C01", "C02", "C03"):
            support.give_traps(self.w.private, cid)
        res = support.run_rig(["set-version"], self.w.env, cwd=self.w.repo)
        self.assertEqual(res.returncode, 0, res.stderr)
        self.csv = res.stdout.strip()
        self.w.checkout_new(self.BRANCH)

    def margin(self, *extra, csv=True):
        args = ["--rule", "margin"] + (["--case-set-version", self.csv] if csv else [])
        return self.w.init(self.BRANCH, "read-before-stop", *(args + list(extra)),
                           metric="trap_correct")

    def text(self):
        return self.w.prereg(self.NAME)

    def section(self, title):
        m = re.search(r"^## %s\n(.*?)(?=^## |\Z)" % re.escape(title), self.text(), re.S | re.M)
        self.assertIsNotNone(m, "missing section: %s" % title)
        return m.group(1)

    def parse(self):
        from rig import experiment
        return experiment.parse_prereg(self.text())

    def refused(self, res, code, *needles):
        self.assertEqual(res.returncode, code, res.stdout + res.stderr)
        self.assertNotIn("Traceback", res.stderr)
        for needle in needles:
            self.assertIn(needle, res.stderr)
        self.assertEqual(self.w.experiments(), [])
        self.assertEqual(self.w.private_experiments(), [])

    # -- margin ------------------------------------------------------------------

    def test_margin_with_three_cases_names_its_metric_rule_and_guards(self):
        self.ok(self.margin("--cases", "3"))
        p = self.parse()
        self.assertEqual((p["metric"], p["rule"], p["cases"], p["case_set_version"]),
                         ("trap_correct", "margin", 3, self.csv))
        self.assertEqual(p["guards"], list(rule.RULE_GUARDS["margin"]))
        self.assertEqual(p["guards"], ["key_figure_errors", "defensible_verdicts",
                                       "stable_read", "cost"])

    def named(self, *extra, csv=True):
        args = ["--rule", "margin"] + (["--case-set-version", self.csv] if csv else [])
        return self.w.init(self.BRANCH, "read-before-stop", *(args + list(extra)),
                           metric="named")

    def give_risk(self, *case_ids):
        for cid in case_ids:
            paths.risk_file(cid, self.w.env).write_text(json.dumps({
                "carrier": "X07", "party": ["Orbit Freight"], "detail": ["undisclosed guarantee"],
                "queries": ["q"], "company_query": "c"}), encoding="utf-8")

    def test_named_init_renders_and_locks_its_prereg(self):
        # C04's key has no traps and no key figures: named needs neither, only the risk key.
        self.give_risk("C01", "C02", "C03", "C04")
        self.ok(self.named("--cases", "4"))
        p = self.parse()
        self.assertEqual((p["metric"], p["rule"], p["cases"]), ("named", "margin", 4))
        self.assertEqual(p["guards"], list(rule.RULE_GUARDS["margin"]))
        self.assertIn(rule.METRIC_TEXT["named"], self.section("Target metric and direction"))
        for item in rule.NAMED_DIAGNOSTICS:
            self.assertIn(item, self.section("Pre-registered diagnostics"))
        self.assertIn("its G1 counts are 0", self.section("Guards"))
        self.assertIn("planted risk is its one primary trap", self.section("Rule parameters"))
        # The same constants as every margin PREREG.
        for needle in ("above 85%", "at least 15 points", "at least 50%"):
            self.assertIn(needle, self.section("Rule parameters"))

    def test_a_trap_metric_prereg_is_untouched_by_the_named_text(self):
        self.ok(self.margin("--cases", "3"))
        for needle in ("planted risk", "its G1 counts are 0"):
            self.assertNotIn(needle, self.text())

    def test_named_init_refuses_a_case_without_a_risk_key(self):
        self.give_risk("C01", "C03")
        self.refused(self.named("--cases", "3"), 1, "C02", "no planted-risk key")

    def test_named_needs_the_case_set_version(self):
        self.refused(self.named("--cases", "3", csv=False), 1, "--case-set-version")

    def test_named_under_sign_flip_is_a_usage_error(self):
        res = self.w.init(self.BRANCH, "read-before-stop", "--case-set-version", self.csv,
                          metric="named")
        self.refused(res, 2, "--rule margin")

    def test_margin_defaults_to_its_own_n(self):
        self.ok(self.margin())
        self.assertEqual(self.parse()["cases"], rule.MARGIN_N_CASES)
        self.assertIn("%d cases × %d runs" % (rule.MARGIN_N_CASES, rule.RUNS_PER_CASE),
                      self.section("Design"))

    def test_margin_prereg_registers_the_g4_cost_threshold(self):
        # Every number the analysis uses is pre-registered, the flag-only G4 included.
        self.ok(self.margin("--cases", "3"))
        g4 = [l for l in self.section("Guards").splitlines() if l.startswith("- G4")]
        self.assertEqual(len(g4), 1)
        self.assertIn("more than %g%% above the baseline's" % (rule.G4_COST_RISE * 100), g4[0])

    def test_margin_sections_render_its_constants(self):
        self.ok(self.margin("--cases", "3"))
        self.assertIn(rule.METRIC_TEXT["trap_correct"], self.section("Target metric and direction"))
        r = self.section("Rule parameters")
        for needle in ("Rule `margin`", "above %s" % pct(rule.MARGIN_CEILING),
                       "at least %s points" % points(rule.MARGIN_LIFT),
                       "at least %s of the baseline's missed trap-runs" % pct(rule.MARGIN_FIXED_SHARE),
                       "no case's treatment score is lower than its baseline score",
                       "no confirmation runs", "%d more runs per side" % rule.CONFIRM_RUNS,
                       "Fisher exact test, α = %g" % rule.FISHER_ALPHA,
                       "≤ %d of %d" % (rule.FLAG_MAX_READS, rule.RUNS_PER_CASE),
                       rule.MARGIN_REPORT_TEST, "no vote", "names the guards that fired"):
            with self.subTest(needle=needle):
                self.assertIn(needle, r)
        # #115's values, spelled out once here as the check.
        for needle in ("above 85%", "at least 15 points", "at least 50%", "5 of 5"):
            self.assertIn(needle, r)
        g = self.section("Guards")
        for needle in ("≥ %d" % rule.G1_VETO_EXCESS, "≥ %d" % rule.G2_VETO_DROP, "`n/a`",
                       "stale traps' figures included", "Flagged only, no veto", "≥ 2"):
            with self.subTest(needle=needle):
                self.assertIn(needle, g)
        d = self.section("Pre-registered diagnostics")
        for item in rule.MARGIN_DIAGNOSTICS:
            self.assertIn(item, d)
        self.assertIn("no power re-check", self.section("Design"))
        # sign_flip's sections are not rendered under margin.
        for title in ("Power re-check method", "Interval method", "Secondary metric"):
            self.assertNotRegex(self.text(), r"(?m)^## %s$" % re.escape(title))
        self.assertNotIn("Lift floor", self.text())

    def test_changing_a_margin_constant_changes_prereg(self):
        patches = {"MARGIN_CEILING": 0.8, "MARGIN_LIFT": 0.2, "MARGIN_FIXED_SHARE": 0.6,
                   "G1_VETO_EXCESS": 3, "G2_VETO_DROP": 4, "MARGIN_N_CASES": 2}
        argv = ["init", "--branch", self.BRANCH, "--slug", "read-before-stop", "--metric",
                "trap_correct", "--direction", "up", "--hypothesis", HYPOTHESIS, "--rule",
                "margin", "--case-set-version", self.csv]
        out, err = io.StringIO(), io.StringIO()
        cwd = os.getcwd()
        env = {k: v for k, v in self.w.env.items() if k != "PYTHONPATH"}
        try:
            os.chdir(str(self.w.repo))
            with mock.patch.dict(os.environ, env, clear=True), redirect_stdout(out), \
                    redirect_stderr(err), mock.patch.multiple(rule, **patches):
                code = cli.main(argv)
        finally:
            os.chdir(cwd)
        self.assertEqual(code, 0, err.getvalue())
        for needle in ("above 80%", "at least 20 points", "at least 60%",
                       "exceed the baseline's by ≥ 3", "below the baseline's by ≥ 4",
                       "2 cases × 5 runs"):
            with self.subTest(needle=needle):
                self.assertIn(needle, self.text())

    def test_a_case_whose_key_has_no_primary_trap_is_refused(self):
        # The first 4 cases (sorted) include C04, whose key has no traps.
        self.refused(self.margin("--cases", "4"), 1, "C04", "no traps")

    def test_a_key_with_only_a_stale_trap_is_refused(self):
        support.give_traps(self.w.private, "C02", traps=[support.SYNTHETIC_TRAPS[2]])
        self.refused(self.margin("--cases", "3"), 1, "C02", "no primary")

    def test_trap_metric_needs_the_case_set_version(self):
        self.refused(self.margin("--cases", "3", csv=False), 1, "--case-set-version")

    def test_case_set_version_must_be_the_case_sets(self):
        res = self.w.init(self.BRANCH, "read-before-stop", "--rule", "margin", "--cases", "3",
                          "--case-set-version", "abc123def", metric="trap_correct")
        self.refused(res, 1, "abc123def", self.csv)

    def test_more_cases_than_the_set_holds_is_refused(self):
        self.refused(self.margin("--cases", "5"), 1, "lists 4 cases")

    # -- pairing and n -------------------------------------------------------------

    def test_trap_metric_under_sign_flip_is_a_usage_error(self):
        res = self.w.init(self.BRANCH, "read-before-stop", "--case-set-version", self.csv,
                          metric="trap_correct")
        self.refused(res, 2, "--rule margin")

    def test_read_coverage_under_margin_is_a_usage_error(self):
        self.refused(self.w.init(self.BRANCH, "read-before-stop", "--rule", "margin"), 2,
                     "not decided by rule margin")

    def test_unknown_rule_is_a_usage_error(self):
        self.refused(self.w.init(self.BRANCH, "read-before-stop", "--rule", "bayes"), 2)

    def test_min_cases_applies_under_sign_flip_only(self):
        self.refused(self.w.init(self.BRANCH, "read-before-stop", "--rule", "sign_flip",
                                 "--cases", str(stats.MIN_CASES - 1)), 2, "sign_flip")

    def test_sign_flip_is_the_default_and_is_named(self):
        self.ok(self.w.init(self.BRANCH, "read-before-stop"))
        p = self.parse()
        self.assertEqual((p["metric"], p["rule"], p["guards"]),
                         ("read_coverage", "sign_flip", ["stable_read"]))
        self.assertIn("Rule `sign_flip`", self.section("Rule parameters"))
        self.assertIn(rule.METRIC_TEXT["read_coverage"], self.section("Target metric and direction"))


class ParseRules(unittest.TestCase):
    """``parse_prereg`` reads the rule and guards, and defaults them for old PREREGs."""

    def render(self, **kw):
        from rig import experiment
        args = dict(name="003-x", branch="exp/003-x", metric="trap_correct", direction="up",
                    hypothesis="H.", cases=3, runs=5, case_set_version="abc", rule_name="margin")
        args.update(kw)
        return experiment.render_prereg(**args)

    def parse(self, text):
        from rig import experiment
        return experiment.parse_prereg(text)

    def test_experiment_001s_prereg_parses_as_sign_flip_on_read_coverage(self):
        text = (support.REPO_ROOT / "experiments" / "001-read-before-stop" / "PREREG.md").read_text(
            encoding="utf-8")
        self.assertNotIn("rule:", text)
        p = self.parse(text)
        self.assertEqual((p["rule"], p["metric"], p["guards"]),
                         ("sign_flip", "read_coverage", ["stable_read"]))

    def test_rule_metric_and_guards_must_agree(self):
        text = self.render()
        for old, new in (("rule: margin\n", "rule: bayes\n"),
                         ("rule: margin\n", "rule: sign_flip\n"),
                         ("metric: trap_correct\n", "metric: read_coverage\n"),
                         ("  - cost\n", ""),
                         ("rule: margin\n", "rule: 3\n"),
                         ("case_set_version: abc\n", "case_set_version: abc\nextra: 1\n")):
            with self.subTest(new=new):
                self.assertIn(old, text)
                with self.assertRaises(ValueError):
                    self.parse(text.replace(old, new, 1))

    def test_guards_without_a_rule_are_the_default_rules(self):
        text = self.render(metric="read_coverage", rule_name="sign_flip")
        p = self.parse(text.replace("rule: sign_flip\n", "", 1))
        self.assertEqual((p["rule"], p["guards"]), ("sign_flip", ["stable_read"]))


class Reservation(Base):
    """The private twin reserves NNN; a failure leaves neither a commit nor a twin."""

    def test_unwritable_private_root_leaves_no_commit(self):
        self.w.checkout_new("coverage-read-before-stop")
        before = self.w.git("rev-parse", "HEAD")
        exps = self.w.private / "experiments"
        exps.mkdir(parents=True)
        os.chmod(str(exps), 0o500)
        try:
            res = self.w.init("coverage-read-before-stop", "read-before-stop")
        finally:
            os.chmod(str(exps), 0o700)
        self.assertEqual(res.returncode, 1, res.stderr)
        self.assertNotIn("Traceback", res.stderr)
        self.assertEqual(self.w.git("rev-parse", "HEAD"), before)
        self.assertEqual(self.w.git("status", "--porcelain"), "")
        self.assertEqual(self.w.experiments(), [])
        self.assertEqual(self.w.private_experiments(), [])

    def test_failed_commit_releases_the_number(self):
        # A pre-commit hook that rejects the commit: nothing is left behind.
        self.w.checkout_new("coverage-read-before-stop")
        hook = self.w.repo / ".git" / "hooks" / "pre-commit"
        hook.write_text("#!/bin/sh\nexit 1\n", encoding="utf-8")
        os.chmod(str(hook), 0o755)
        res = self.w.init("coverage-read-before-stop", "read-before-stop")
        self.assertEqual(res.returncode, 1, res.stderr)
        self.assertEqual(self.w.git("status", "--porcelain"), "")
        self.assertEqual(self.w.private_experiments(), [])
        self.assertFalse((self.w.repo / "experiments").exists())

    def test_number_taken_concurrently_is_refused(self):
        # Another `rig init` (e.g. in a second worktree) reserved 001 for a
        # different slug after this one scanned: it must not reuse 001.
        from rig import experiment
        self.w.checkout_new("coverage-read-before-stop")
        real_scan = experiment.existing_experiments

        def stale_scan(root, env=None):
            found = real_scan(root, env)
            (self.w.private / "experiments" / "001-other").mkdir(parents=True)
            return found

        env = {k: v for k, v in self.w.env.items() if k != "PYTHONPATH"}
        cwd = os.getcwd()
        try:
            os.chdir(str(self.w.repo))
            with mock.patch.dict(os.environ, env, clear=True), \
                    mock.patch.object(experiment, "existing_experiments", stale_scan):
                with self.assertRaises(experiment.InitError):
                    experiment.init("coverage-read-before-stop", "read-before-stop",
                                    "read_coverage", "up", HYPOTHESIS)
        finally:
            os.chdir(cwd)
        self.assertEqual(self.w.private_experiments(), ["001-other"])
        self.assertEqual(self.w.experiments(), [])


if __name__ == "__main__":
    unittest.main()
