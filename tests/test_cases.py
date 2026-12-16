"""Case tools (#23): ``rig render``, the case tree hash and ``rig set-version``.

Every test builds a synthetic case repo with ``support.make_world`` and
drives the CLI; ``rig.caseset`` (``resolve_ref``, ``case_tree_hash``,
``set_version`` with ``commit=``) is also the public API #22, #25 and #27
import, so it is checked directly against git.
"""

import hashlib
import re
import subprocess
import unittest

import support
from rig import cases, caseset

RENDER = support.FIXTURES / "render"
EXIT_FAILURE = 1


def git(world, *args):
    return subprocess.run(["git"] + list(args), cwd=str(world.cases_repo), env=world.env,
                          capture_output=True, text=True, check=True).stdout.strip()


def commit(world, message="edit"):
    git(world, "add", "-A")
    git(world, "commit", "-q", "-m", message)
    return git(world, "rev-parse", "HEAD")


def write(world, rel, text):
    path = world.cases_repo / rel
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")
    return path


def read(world, rel):
    return (world.cases_repo / rel).read_text(encoding="utf-8")


def expected_set_version(world, ref="main"):
    """sha256 over the sorted ``<id> <tree>`` lines of the IDs in cases/SET."""
    ids = [i for i in git(world, "show", "%s:cases/SET" % ref).splitlines() if i.strip()]
    lines = sorted("%s %s\n" % (i, git(world, "rev-parse", "%s:cases/%s" % (ref, i))) for i in ids)
    return hashlib.sha256("".join(lines).encode("utf-8")).hexdigest()


class WorldTest(unittest.TestCase):
    cases = None  # default world: C01 and C02

    def setUp(self):
        self._tmp = support.TempDir()
        self.tmp = self._tmp.__enter__()
        self.world = support.make_world(self.tmp, self.cases)

    def tearDown(self):
        self._tmp.__exit__(None, None, None)

    def rig(self, *args):
        return self.world.rig(*args)

    def set_version(self):
        res = self.rig("set-version")
        self.assertEqual(res.returncode, 0, res.stderr)
        self.assertRegex(res.stdout, r"\A[0-9a-f]{64}\n\Z")
        return res.stdout.strip()


# -- the template ---------------------------------------------------------------

class Template(unittest.TestCase):
    """The synthetic world uses #7's final template, kept in one fixture file."""

    def setUp(self):
        self.text = (support.FIXTURES / "cases" / "TASK_TEMPLATE.md").read_text(encoding="utf-8")

    def test_world_template_is_the_fixture_file(self):
        self.assertEqual(support.TASK_TEMPLATE, self.text)
        with support.TempDir() as tmp:
            world = support.make_world(tmp, [support.SyntheticCase("C01")])
            self.assertEqual(read(world, "cases/TASK_TEMPLATE.md"), self.text)

    def test_is_the_final_four_part_template_from_7(self):
        for needle in (
            "# Task\n\nTreat {as_of_long} as today's date.\n",
            "You are analysing {company} as of {as_of_long}. Use only the documents in the "
            "`documents/` folder.\nThe share price is {currency} {price} and there are "
            "{shares_in_issue} shares in issue.\n",
            "1. Identify the three or four forces", "2. Explain how these forces interact.",
            "3. Invert: describe the most likely ways this investment fails.",
            "4. Give a verdict at the current price and name the single fact that would most "
            "change your mind.",
            "\n---\nverdict: buy\n---\n",
            "- `too_hard`: you cannot judge the business well enough to put a value on it.",
            "After the block, give your answer to parts 1–4.\n",
        ):
            self.assertIn(needle, self.text)
        # Not the earlier proposed (single-question) template.
        self.assertNotIn("Decide whether you would buy", self.text)
        self.assertNotIn("as a long-term owner. Use only", self.text)
        self.assertTrue(self.text.endswith(".\n") and not self.text.endswith("\n\n"))

    def test_uses_exactly_the_five_placeholders(self):
        self.assertEqual(set(re.findall(r"\{(\w+)\}", self.text)),
                         {"as_of_long", "company", "currency", "price", "shares_in_issue"})


# -- render -----------------------------------------------------------------------

class Render(WorldTest):
    def test_render_writes_task_md_matching_the_expected_file(self):
        task = self.world.cases_repo / "cases" / "C01" / "TASK.md"
        task.unlink()
        res = self.rig("render", "C01")
        self.assertEqual(res.returncode, 0, res.stderr)
        self.assertEqual(res.stdout.strip(), str(task))
        self.assertEqual(task.read_bytes(), (RENDER / "C01_TASK.md").read_bytes())

    def test_dates_and_thousands_follow_the_prior_art(self):
        # 3 July 2014 (no zero padding), comma thousands, price verbatim.
        write(self.world, "cases/C01/case.yaml",
              "company: Testbridge & Partners plc\nas_of: 2014-07-03\nprice: '1,250.00'\n"
              "currency: GBP\nshares_in_issue: 123456789\n")
        res = self.rig("render", "C01")
        self.assertEqual(res.returncode, 0, res.stderr)
        self.assertEqual(read(self.world, "cases/C01/TASK.md"),
                         (RENDER / "R01_TASK.md").read_text(encoding="utf-8"))

    def test_every_month_name(self):
        # Pure formatting, so through the public render_task API (no subprocess per month).
        months = ("January", "February", "March", "April", "May", "June", "July", "August",
                  "September", "October", "November", "December")
        case = dict(support.SyntheticCase("C01").case_yaml)
        for n, month in enumerate(months, 1):
            with self.subTest(month=month):
                case["as_of"] = "2009-%02d-%02d" % (n, n + 9)
                self.assertIn("Treat %d %s 2009 as today's date." % (n + 9, month),
                              cases.render_task(support.TASK_TEMPLATE, case))

    def test_small_share_counts_and_price_text_are_kept(self):
        write(self.world, "cases/C01/case.yaml",
              "company: Tiny Example AB\nas_of: '2005-01-01'\nprice: '0.80'\ncurrency: SEK\n"
              "shares_in_issue: 999\n")
        self.assertEqual(self.rig("render", "C01").returncode, 0)
        text = read(self.world, "cases/C01/TASK.md")
        self.assertIn("Treat 1 January 2005 as today's date.", text)
        self.assertIn("The share price is SEK 0.80 and there are 999 shares in issue.", text)

    def test_values_are_substituted_once(self):
        # A value that looks like a placeholder is inserted literally.
        write(self.world, "cases/C01/case.yaml",
              "company: 'Acme {price} Ltd'\nas_of: 2012-05-14\nprice: '82.50'\ncurrency: SEK\n"
              "shares_in_issue: 4000000\n")
        self.assertEqual(self.rig("render", "C01").returncode, 0)
        self.assertIn("You are analysing Acme {price} Ltd as of", read(self.world, "cases/C01/TASK.md"))

    def test_render_reads_the_template_from_the_case_repo(self):
        write(self.world, "cases/TASK_TEMPLATE.md", "{company} | {as_of_long}\n")
        self.assertEqual(self.rig("render", "C01").returncode, 0)
        self.assertEqual(read(self.world, "cases/C01/TASK.md"), "Example Holdings C01 | 14 May 2012\n")

    def test_unknown_template_placeholder_is_an_error(self):
        write(self.world, "cases/TASK_TEMPLATE.md", "{company} {sector}\n")
        res = self.rig("render", "C01")
        self.assertEqual(res.returncode, EXIT_FAILURE)
        self.assertIn("sector", res.stderr)

    def test_unknown_case_is_an_error(self):
        res = self.rig("render", "Z99")
        self.assertEqual(res.returncode, EXIT_FAILURE)
        self.assertIn("Z99", res.stderr)

    def test_case_id_cannot_escape_cases_dir(self):
        for bad in ("../C01", "C01/documents", "", ".", "..", "-x1"):
            with self.subTest(case_id=bad):
                res = self.rig("render", "--", bad)
                self.assertNotEqual(res.returncode, 0)
                self.assertNotIn("Traceback", res.stderr)

    def test_non_utf8_case_yaml_is_refused_without_a_traceback(self):
        path = self.world.cases_repo / "cases" / "C01" / "case.yaml"
        path.write_bytes(path.read_bytes().replace(b"Example", b"Ex\xe9mple"))
        res = self.rig("render", "C01")
        self.assertEqual(res.returncode, EXIT_FAILURE)
        self.assertNotIn("Traceback", res.stderr)
        self.assertIn("case.yaml", res.stderr)

    def test_render_does_not_write_through_a_symlinked_task_md(self):
        outside = self.tmp / "outside.txt"
        outside.write_text("keep me\n", encoding="utf-8")
        task = self.world.cases_repo / "cases" / "C01" / "TASK.md"
        task.unlink()
        task.symlink_to(outside)
        res = self.rig("render", "C01")
        self.assertEqual(res.returncode, EXIT_FAILURE)
        self.assertIn("symlink", res.stderr)
        self.assertEqual(outside.read_text(encoding="utf-8"), "keep me\n")

    def test_case_argument_is_required(self):
        self.assertEqual(self.rig("render").returncode, 2)


class CaseYaml(WorldTest):
    GOOD = {
        "company": "company: Example Holdings C01",
        "as_of": "as_of: 2012-05-14",
        "price": "price: '82.50'",
        "currency": "currency: SEK",
        "shares_in_issue": "shares_in_issue: 4000000",
    }

    def render_with(self, **lines):
        fields = dict(self.GOOD, **lines)
        text = "".join(v + "\n" for v in fields.values() if v is not None)
        write(self.world, "cases/C01/case.yaml", text)
        return self.rig("render", "C01")

    def assert_refused(self, res, *needles):
        self.assertEqual(res.returncode, EXIT_FAILURE, res.stdout)
        self.assertNotIn("Traceback", res.stderr)
        self.assertIn("case.yaml", res.stderr)
        for needle in needles:
            self.assertIn(needle, res.stderr)

    def test_good_case_yaml_renders(self):
        self.assertEqual(self.render_with().returncode, 0)

    def test_quoted_date_is_accepted(self):
        self.assertEqual(self.render_with(as_of="as_of: '2012-05-14'").returncode, 0)

    def test_each_missing_field_is_reported(self):
        for name in self.GOOD:
            with self.subTest(field=name):
                self.assert_refused(self.render_with(**{name: None}), name)

    def test_unknown_field_is_reported(self):
        self.assert_refused(self.render_with(sector="sector: retail"), "sector")

    BAD = {
        "as_of": ("as_of: 14/05/2012", "as_of: 2012-13-01", "as_of: 2012-02-30",
                  "as_of: 2012-5-14", "as_of: 20120514",
                  "as_of: '２０１２-05-14'"),
        "price": ("price: 82.50", "price: 82", "price: ''", "price: 'eighty'",
                  # Non-ASCII digits (Arabic-Indic, full-width) are not a price.
                  "price: '٨٢.٥٠'", "price: '８２.50'"),
        "shares_in_issue": ("shares_in_issue: '4,000,000'", "shares_in_issue: -5",
                            "shares_in_issue: 0", "shares_in_issue: true",
                            "shares_in_issue: 4000000.0"),
        "company": ("company: ''", "company: 12", "company: null"),
        "currency": ("currency: ''", "currency: 7"),
    }

    def test_bad_values_are_reported(self):
        # Every bad value through the public parser; one per field through the CLI.
        for name, lines in self.BAD.items():
            for line in lines:
                with self.subTest(line=line):
                    text = "".join(v + "\n" for v in dict(self.GOOD, **{name: line}).values())
                    with self.assertRaises(cases.CaseError) as ctx:
                        cases.parse_case_yaml(text, "cases/C01/case.yaml")
                    self.assertIn(name, str(ctx.exception))
            with self.subTest(cli=lines[0]):
                self.assert_refused(self.render_with(**{name: lines[0]}), name)

    def test_yaml_outside_the_subset_is_reported(self):
        write(self.world, "cases/C01/case.yaml", "company: [a, b]\n")
        res = self.rig("render", "C01")
        self.assert_refused(res, "line 1")

    def test_refused_render_leaves_task_md_alone(self):
        before = read(self.world, "cases/C01/TASK.md")
        self.render_with(price="price: 82.50")
        self.assertEqual(read(self.world, "cases/C01/TASK.md"), before)


class RenderCheck(WorldTest):
    def test_fresh_world_passes(self):
        for cid in ("C01", "C02"):
            with self.subTest(case=cid):
                res = self.rig("render", cid, "--check")
                self.assertEqual(res.returncode, 0, res.stderr)

    def test_option_may_come_first(self):
        self.assertEqual(self.rig("render", "--check", "C01").returncode, 0)

    def test_check_catches_a_committed_hand_edit(self):
        path = write(self.world, "cases/C01/TASK.md",
                     read(self.world, "cases/C01/TASK.md").replace("Invert:", "Invert (briefly):"))
        commit(self.world)
        before = path.read_bytes()
        res = self.rig("render", "C01", "--check")
        self.assertEqual(res.returncode, EXIT_FAILURE)
        self.assertIn("C01", res.stderr)
        self.assertIn("TASK.md", res.stderr)
        self.assertEqual(path.read_bytes(), before, "--check must not write")

    def test_check_catches_an_uncommitted_hand_edit(self):
        write(self.world, "cases/C01/TASK.md", read(self.world, "cases/C01/TASK.md") + "\nExtra.\n")
        res = self.rig("render", "C01", "--check")
        self.assertEqual(res.returncode, EXIT_FAILURE)
        self.assertIn("working copy", res.stderr)

    def test_check_catches_a_case_yaml_change_without_rerender(self):
        write(self.world, "cases/C01/case.yaml",
              read(self.world, "cases/C01/case.yaml").replace("82.50", "91.00"))
        commit(self.world)
        res = self.rig("render", "C01", "--check")
        self.assertEqual(res.returncode, EXIT_FAILURE)
        self.assertIn(support.paths.cases_ref(self.world.env), res.stderr)
        # Re-render and commit: clean again.
        self.assertEqual(self.rig("render", "C01").returncode, 0)
        commit(self.world)
        self.assertEqual(self.rig("render", "C01", "--check").returncode, 0)

    def test_check_catches_a_template_change_without_rerender(self):
        write(self.world, "cases/TASK_TEMPLATE.md",
              read(self.world, "cases/TASK_TEMPLATE.md").replace("# Task", "# The task"))
        commit(self.world)
        for cid in ("C01", "C02"):
            self.assertEqual(self.rig("render", cid, "--check").returncode, EXIT_FAILURE)

    def test_check_reads_the_pinned_ref(self):
        old = git(self.world, "rev-parse", "main")
        write(self.world, "cases/C01/TASK.md", "hand edited\n")
        commit(self.world)
        self.world.env[support.paths.CASES_REF] = old
        # The pinned ref is clean; the working copy is not.
        res = self.rig("render", "C01", "--check")
        self.assertEqual(res.returncode, EXIT_FAILURE)
        self.assertNotIn(old, res.stderr)
        self.assertIn("working copy", res.stderr)
        self.assertEqual(self.rig("render", "C01").returncode, 0)
        self.assertEqual(self.rig("render", "C01", "--check").returncode, 0)

    def test_non_utf8_task_md_is_refused_without_a_traceback(self):
        path = self.world.cases_repo / "cases" / "C01" / "TASK.md"
        path.write_bytes(path.read_bytes().replace(b"SEK", b"\xa3"))
        for committed in (False, True):
            with self.subTest(committed=committed):
                if committed:
                    commit(self.world)
                res = self.rig("render", "C01", "--check")
                self.assertEqual(res.returncode, EXIT_FAILURE)
                self.assertNotIn("Traceback", res.stderr)
                self.assertIn("UTF-8", res.stderr)
                self.assertIn("TASK.md", res.stderr)

    def test_check_of_missing_task_md_fails(self):
        (self.world.cases_repo / "cases" / "C01" / "TASK.md").unlink()
        res = self.rig("render", "C01", "--check")
        self.assertEqual(res.returncode, EXIT_FAILURE)
        self.assertNotIn("Traceback", res.stderr)


# -- tree hash and set version ------------------------------------------------------

class TreeHash(WorldTest):
    def test_is_the_git_tree_of_the_case_dir_at_the_ref(self):
        for cid in ("C01", "C02"):
            self.assertEqual(caseset.case_tree_hash(cid, env=self.world.env),
                             git(self.world, "rev-parse", "main:cases/%s" % cid))
            self.assertEqual(caseset.case_tree_hash(cid, env=self.world.env), self.world.trees[cid])

    def test_follows_munger_cases_ref(self):
        old = git(self.world, "rev-parse", "main")
        write(self.world, "cases/C01/documents/01_results_announcement.md", "changed\n")
        commit(self.world)
        new_tree = caseset.case_tree_hash("C01", env=self.world.env)
        self.assertNotEqual(new_tree, self.world.trees["C01"])
        env = dict(self.world.env, **{support.paths.CASES_REF: old})
        self.assertEqual(caseset.case_tree_hash("C01", env=env), self.world.trees["C01"])

    def test_ignores_the_working_copy(self):
        write(self.world, "cases/C01/documents/01_results_announcement.md", "uncommitted\n")
        self.assertEqual(caseset.case_tree_hash("C01", env=self.world.env), self.world.trees["C01"])

    def test_unknown_case_or_ref_raises(self):
        with self.assertRaises(cases.CaseError):
            caseset.case_tree_hash("Z99", env=self.world.env)
        with self.assertRaises(cases.CaseError):
            caseset.case_tree_hash("C01", env=dict(self.world.env, **{support.paths.CASES_REF: "no-such-ref"}))
        with self.assertRaises(cases.CaseError):
            caseset.case_tree_hash("../C01", env=self.world.env)

    def test_a_file_path_is_not_a_case(self):
        write(self.world, "cases/NOTDIR", "x\n")
        commit(self.world)
        with self.assertRaises(cases.CaseError):
            caseset.case_tree_hash("NOTDIR", env=self.world.env)


class CommitPinning(WorldTest):
    """#25 and #27 resolve the ref once and pass ``commit=`` everywhere."""

    def move_main(self):
        write(self.world, "cases/C01/documents/01_results_announcement.md", "moved on\n")
        write(self.world, "cases/SET", "C01\n")
        return commit(self.world, "main moves")

    def test_resolve_ref_is_the_full_commit_sha_of_the_ref(self):
        sha = caseset.resolve_ref(env=self.world.env)
        self.assertRegex(sha, r"\A[0-9a-f]{40}\Z")
        self.assertEqual(sha, git(self.world, "rev-parse", "main"))
        new = self.move_main()
        self.assertEqual(caseset.resolve_ref(env=self.world.env), new)
        env = dict(self.world.env, **{support.paths.CASES_REF: sha})
        self.assertEqual(caseset.resolve_ref(env=env), sha)

    def test_resolve_ref_refuses_a_bad_ref(self):
        for ref in ("no-such-ref", "-h", "--all", "main:cases"):
            with self.subTest(ref=ref):
                with self.assertRaises(caseset.CaseError):
                    caseset.resolve_ref(env=dict(self.world.env, **{support.paths.CASES_REF: ref}))

    def test_a_ref_moving_between_calls_has_no_effect_with_commit(self):
        env = self.world.env
        pinned = caseset.resolve_ref(env=env)
        tree = caseset.case_tree_hash("C01", env=env, commit=pinned)
        version = caseset.set_version(env=env, commit=pinned)
        ids = caseset.set_ids(env=env, commit=pinned)
        self.move_main()
        # Without commit= the calls follow the moved ref ...
        self.assertNotEqual(caseset.case_tree_hash("C01", env=env), tree)
        self.assertNotEqual(caseset.set_version(env=env), version)
        # ... with it they stay on the pinned commit.
        self.assertEqual(caseset.case_tree_hash("C01", env=env, commit=pinned), tree)
        self.assertEqual(tree, self.world.trees["C01"])
        self.assertEqual(caseset.set_version(env=env, commit=pinned), version)
        self.assertEqual(caseset.set_ids(env=env, commit=pinned), ids)
        self.assertEqual(ids, ["C01", "C02"])

    def test_commit_must_be_a_full_commit_sha(self):
        env = self.world.env
        sha = caseset.resolve_ref(env=env)
        tree = git(self.world, "rev-parse", "main^{tree}")
        for bad in ("main", "HEAD", sha[:12], "-h", "--all", tree, "0" * 40, sha.upper()):
            with self.subTest(commit=bad):
                with self.assertRaises(caseset.CaseError):
                    caseset.case_tree_hash("C01", env=env, commit=bad)
                with self.assertRaises(caseset.CaseError):
                    caseset.set_version(env=env, commit=bad)

    def test_cases_module_shares_the_error_class(self):
        # `rig render` code catches cases.CaseError for errors raised in caseset.
        self.assertIs(cases.CaseError, caseset.CaseError)


class SetVersion(WorldTest):
    cases = [support.SyntheticCase("C01"), support.SyntheticCase("C02", n_reports=4),
             support.SyntheticCase("X09")]

    def setUp(self):
        super().setUp()
        write(self.world, "cases/SET", "C01\nC02\n")  # X09 is not in the set
        commit(self.world, "set")

    def test_is_sha256_over_the_sorted_id_tree_lines(self):
        v = self.set_version()
        self.assertEqual(v, expected_set_version(self.world))
        self.assertEqual(v, caseset.set_version(env=self.world.env))
        lines = "C01 %s\nC02 %s\n" % (self.world.trees["C01"], self.world.trees["C02"])
        self.assertEqual(v, hashlib.sha256(lines.encode("utf-8")).hexdigest())

    def test_is_stable_and_independent_of_set_order(self):
        v = self.set_version()
        self.assertEqual(self.set_version(), v)
        write(self.world, "cases/SET", "C02\n\nC01\n")
        commit(self.world)
        self.assertEqual(self.set_version(), v)

    def test_changing_any_document_changes_the_tree_and_the_set_version(self):
        seen_versions = {self.set_version()}
        for cid in ("C01", "C02"):
            docs = sorted((self.world.cases_repo / "cases" / cid / "documents").iterdir())
            for doc in docs:
                with self.subTest(doc="%s/%s" % (cid, doc.name)):
                    tree_before = caseset.case_tree_hash(cid, env=self.world.env)
                    doc.write_text(doc.read_text(encoding="utf-8") + "x", encoding="utf-8")
                    commit(self.world)
                    self.assertNotEqual(caseset.case_tree_hash(cid, env=self.world.env), tree_before)
                    v = self.set_version()
                    self.assertNotIn(v, seen_versions)
                    seen_versions.add(v)

    def test_changing_task_md_or_case_yaml_changes_the_set_version(self):
        seen = {self.set_version()}
        for rel in ("cases/C01/TASK.md", "cases/C02/case.yaml"):
            with self.subTest(file=rel):
                write(self.world, rel, read(self.world, rel) + "# x\n")
                commit(self.world)
                v = self.set_version()
                self.assertNotIn(v, seen)
                seen.add(v)

    def test_adding_or_renaming_a_document_changes_the_set_version(self):
        v = self.set_version()
        docs = self.world.cases_repo / "cases" / "C01" / "documents"
        (docs / "03_notes_to_the_accounts.md").rename(docs / "03_notes.md")
        commit(self.world)
        v2 = self.set_version()
        self.assertNotEqual(v2, v)
        write(self.world, "cases/C01/documents/04_extra.md", "extra\n")
        commit(self.world)
        self.assertNotIn(self.set_version(), (v, v2))

    def test_changing_a_case_not_in_set_does_not_change_the_set_version(self):
        v = self.set_version()
        tree = caseset.case_tree_hash("X09", env=self.world.env)
        for doc in (self.world.cases_repo / "cases" / "X09" / "documents").iterdir():
            doc.write_text("rewritten\n", encoding="utf-8")
        write(self.world, "cases/X09/TASK.md", "changed\n")
        commit(self.world)
        self.assertNotEqual(caseset.case_tree_hash("X09", env=self.world.env), tree)
        self.assertEqual(self.set_version(), v)

    def test_adding_a_case_to_set_changes_the_set_version(self):
        v = self.set_version()
        write(self.world, "cases/SET", "C01\nC02\nX09\n")
        commit(self.world)
        self.assertNotEqual(self.set_version(), v)

    def test_reads_set_and_trees_at_the_pinned_ref(self):
        v = self.set_version()
        pinned = git(self.world, "rev-parse", "main")
        write(self.world, "cases/C01/documents/01_results_announcement.md", "uncommitted\n")
        write(self.world, "cases/SET", "C01\n")
        self.assertEqual(self.set_version(), v, "working-copy edits must not count")
        commit(self.world)
        self.assertNotEqual(self.set_version(), v)
        self.world.env[support.paths.CASES_REF] = pinned
        self.assertEqual(self.set_version(), v)

    def test_bad_sets_are_refused(self):
        for text, needle in (("C01\nZ99\n", "Z99"), ("C01\nC01\n", "C01"), ("\n", "SET"),
                             ("C01\n../C02\n", "../C02"), ("C01 C02\n", "C01 C02")):
            with self.subTest(set=text):
                write(self.world, "cases/SET", text)
                commit(self.world)
                res = self.rig("set-version")
                self.assertEqual(res.returncode, EXIT_FAILURE, res.stdout)
                self.assertEqual(res.stdout, "")
                self.assertIn(needle, res.stderr)
                self.assertNotIn("Traceback", res.stderr)

    def test_missing_set_or_bad_ref_is_refused(self):
        res = support.run_rig(["set-version"], dict(self.world.env, **{support.paths.CASES_REF: "nope"}))
        self.assertEqual(res.returncode, EXIT_FAILURE)
        self.assertIn("nope", res.stderr)
        git(self.world, "rm", "-q", "cases/SET")
        commit(self.world)
        res = self.rig("set-version")
        self.assertEqual(res.returncode, EXIT_FAILURE)
        self.assertIn("SET", res.stderr)
        self.assertNotIn("Traceback", res.stderr)

    def test_missing_case_repo_is_refused(self):
        env = dict(self.world.env, **{support.paths.CASES: str(self.tmp / "no-repo")})
        res = support.run_rig(["set-version"], env)
        self.assertEqual(res.returncode, EXIT_FAILURE)
        self.assertNotIn("Traceback", res.stderr)

    def test_takes_no_arguments(self):
        self.assertEqual(self.rig("set-version", "C01").returncode, 2)


if __name__ == "__main__":
    unittest.main()
