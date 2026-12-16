"""``rig export <case> --sha <commit>`` (#25): the per-run export and its static harness check.

Driven through the CLI, plus the in-process API the runner (#26) and the run
record (#27) call: ``rig.export.export`` and ``rig.export.remove_export``.
Harness files live only in temp git repos built here (never in this repo).
"""

import hashlib
import json
import os
import re
import stat
import subprocess
import unittest
from pathlib import Path

import support

from rig import caseset, export, paths

HEX16 = re.compile(r"[0-9a-f]{16}\Z")

SETTINGS = '{"hooks": {"Stop": [{"hooks": [{"type": "command", "command": "python3 .claude/hooks/stop.py"}]}]}}\n'
HOOK = "#!/usr/bin/env python3\nimport sys\nsys.exit(0)\n"
HARNESS = {
    ".claude/settings.json": SETTINGS,
    ".claude/hooks/stop.py": HOOK,
    "CLAUDE.md": "# Harness\n\nRead every document before answering.\n",
    "AGENTS.md": "# Agents\n\nNothing special.\n",
}
# Public-repo files that must never reach an export.
NOT_HARNESS = {
    "README.md": "# munger\n",
    "CONTEXT.md": "Cases are fictional; a report is read when its sensor shows up.\n",
    "experiments/001-read-before-stop/RESULT.md": "# Result\n",
    "rig/__init__.py": "",
}
CASE_FILES = ["TASK.md", "documents/01_results_announcement.md",
              "documents/02_annual_report.md", "documents/03_notes_to_the_accounts.md"]


def make_public_repo(root, files, executable=(), symlinks=None, env=None):
    """A git repo at ``root`` with ``files`` (rel -> text) committed; returns the commit SHA."""
    root = Path(root)
    support.assert_not_real(root)
    root.mkdir(parents=True, exist_ok=True)
    support.git(root, "init", "-q", env=env)
    for rel, text in files.items():
        p = root / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(text, encoding="utf-8")
        if rel in executable:
            p.chmod(0o755)
    for rel, target in (symlinks or {}).items():
        p = root / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        os.symlink(target, str(p))
    support.git(root, "add", "-A", env=env)
    support.git(root, "commit", "-q", "--allow-empty", "-m", "harness", env=env)
    return support.git(root, "rev-parse", "HEAD", env=env)


def sha256(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def listing(root):
    """Every path under ``root``, relative, directories with a trailing '/'."""
    out = []
    for dirpath, dirs, files in os.walk(str(root)):
        rel = os.path.relpath(dirpath, str(root))
        for d in dirs:
            out.append(os.path.normpath(os.path.join(rel, d)) + "/")
        for f in files:
            out.append(os.path.normpath(os.path.join(rel, f)))
    return sorted(out)


def writable(path):
    return bool(os.lstat(str(path)).st_mode & 0o222)


class ExportBase(unittest.TestCase):
    harness = HARNESS
    executable = (".claude/hooks/stop.py",)

    def setUp(self):
        self._tmp = support.TempDir()
        self.tmp = self._tmp.__enter__()
        self.addCleanup(self._tmp.__exit__, None, None, None)
        self.world = support.make_world(self.tmp)
        self.env = self.world.env
        self.repo = self.tmp / "public"
        files = dict(NOT_HARNESS)
        files.update(self.harness)
        self.sha = make_public_repo(self.repo, files, self.executable, env=self.env)

    def rig_export(self, *extra, case="C01", sha=None, repo=None, env=None):
        args = ["export", case, "--sha=" + (sha or self.sha), "--repo", str(repo or self.repo)]
        return support.run_rig(args + list(extra), env or self.env)

    def exports(self):
        return sorted(os.listdir(str(self.world.export_root)))

    def manifests(self):
        mdir = self.world.private / "exports"
        return sorted(os.listdir(str(mdir))) if mdir.is_dir() else []

    def ok_export(self, **kw):
        res = self.rig_export(**kw)
        self.assertEqual(res.returncode, 0, res.stderr)
        return Path(res.stdout.strip())

    def harness_with(self, files, executable=(), symlinks=None):
        """A new commit in the public repo whose harness is ``files``; returns its SHA."""
        repo = self.tmp / ("public-%d" % len(list(self.tmp.glob("public-*"))))
        return repo, make_public_repo(repo, files, executable, symlinks, env=self.env)

    def assert_refused(self, res, *needles):
        self.assertEqual(res.returncode, 1, res.stdout + res.stderr)
        self.assertEqual(res.stdout, "")
        for needle in needles:
            self.assertIn(needle, res.stderr)
        self.assertEqual(self.exports(), [], "a refused export must be deleted")
        self.assertEqual(self.manifests(), [], "a refused export leaves no manifest")


class Location(ExportBase):
    def test_path_is_16_random_hex_under_the_export_root_and_printed(self):
        path = self.ok_export()
        self.assertEqual(path.parent, self.world.export_root)
        self.assertRegex(path.name, HEX16)
        self.assertTrue(path.is_dir())
        for hint in ("C01", "main", "baseline", "treatment"):
            self.assertNotIn(hint, path.name)

    def test_nothing_but_the_hex_folder_is_written_under_the_export_root(self):
        # The agent can list the export root (the sandbox only denies /Users):
        # no manifest, case ID or commit may sit beside its export.
        path = self.ok_export()
        self.assertEqual(self.exports(), [path.name])
        result = export.export("C02", self.sha, env=self.env, repo=self.repo)
        self.addCleanup(export.remove_export, result, self.env)
        self.assertEqual(self.exports(), sorted([path.name, result.path.name]))
        self.assertNotEqual(result.manifest_path.parent, self.world.export_root)
        self.assertNotIn(self.world.export_root, result.manifest_path.parents)

    def test_each_export_gets_a_fresh_path(self):
        a, b = self.ok_export(), self.ok_export()
        self.assertNotEqual(a, b)
        self.assertTrue(a.is_dir() and b.is_dir())

    def test_repo_defaults_to_the_git_repo_of_the_current_directory(self):
        env = dict(self.env, PYTHONPATH=str(support.REPO_ROOT))
        res = support.run_rig(["export", "C01", "--sha", self.sha], env, cwd=self.repo / "rig")
        self.assertEqual(res.returncode, 0, res.stderr)
        self.assertTrue((Path(res.stdout.strip()) / "CLAUDE.md").is_file())


class Contents(ExportBase):
    def test_exactly_the_harness_the_task_the_documents_and_an_empty_out(self):
        path = self.ok_export()
        expected = sorted(list(HARNESS) + CASE_FILES + [".claude/", ".claude/hooks/", "documents/", "out/"])
        self.assertEqual(listing(path), expected)

    def test_contents_match_the_commit_and_the_case(self):
        path = self.ok_export()
        for rel, text in HARNESS.items():
            self.assertEqual((path / rel).read_text(encoding="utf-8"), text)
        case = self.world.cases["C01"]
        for rel, text in case.files().items():
            short = rel[len("cases/C01/"):]
            if short in CASE_FILES:
                self.assertEqual((path / short).read_text(encoding="utf-8"), text)

    def test_hook_keeps_its_executable_bit(self):
        path = self.ok_export()
        self.assertTrue(os.stat(str(path / ".claude/hooks/stop.py")).st_mode & stat.S_IXUSR)

    def test_harness_is_taken_from_the_commit_not_the_working_copy(self):
        old = self.sha
        (self.repo / "CLAUDE.md").write_text("# changed later\n", encoding="utf-8")
        (self.repo / "AGENTS.md").unlink()
        support.git(self.repo, "commit", "-qam", "later", env=self.env)
        (self.repo / "CLAUDE.md").write_text("# uncommitted\n", encoding="utf-8")
        path = self.ok_export(sha=old)
        self.assertEqual((path / "CLAUDE.md").read_text(encoding="utf-8"), HARNESS["CLAUDE.md"])
        self.assertTrue((path / "AGENTS.md").is_file())

    def test_any_harness_file_may_be_absent(self):
        for harness in ({}, {"CLAUDE.md": "# only\n"}, {"AGENTS.md": "# only\n"},
                        {".claude/settings.json": "{}\n"}):
            with self.subTest(harness=sorted(harness)):
                repo, sha = self.harness_with(dict(NOT_HARNESS, **harness))
                path = self.ok_export(sha=sha, repo=repo)
                want = list(harness) + CASE_FILES + ["documents/", "out/"]
                if any(r.startswith(".claude/") for r in harness):
                    want.append(".claude/")
                self.assertEqual(listing(path), sorted(want))

    def test_other_cases_case_yaml_and_repo_files_are_not_exported(self):
        path = self.ok_export()
        names = listing(path)
        for absent in ("case.yaml", "README.md", "CONTEXT.md", "rig/", "experiments/", ".git/"):
            self.assertNotIn(absent, names)
        self.assertFalse(any("C02" in (path / n).read_text(encoding="utf-8")
                             for n in names if not n.endswith("/")))


class Experiments(ExportBase):
    def test_public_experiments_folder_is_never_exported(self):
        path = self.ok_export()
        self.assertFalse(any("experiments" in part for n in listing(path) for part in n.split("/")))

    def test_harness_holding_an_experiments_folder_is_refused_loudly(self):
        repo, sha = self.harness_with(dict(HARNESS, **{".claude/experiments/001-x/RESULT.md": "# r\n"}))
        res = self.rig_export(sha=sha, repo=repo)
        self.assert_refused(res, "experiments", ".claude/experiments/001-x/RESULT.md")


class Permissions(ExportBase):
    def test_dossier_task_and_harness_are_read_only_out_is_writable(self):
        path = self.ok_export()
        for rel in listing(path):
            p = path / rel.rstrip("/")
            with self.subTest(rel=rel):
                if rel == "out/":
                    self.assertTrue(writable(p))
                else:
                    self.assertFalse(writable(p), "%s is writable" % rel)
        self.assertFalse(writable(path), "the export's top folder must be read-only")
        (path / "out" / "answer.md").write_text("verdict: pass\n", encoding="utf-8")

    def test_read_only_files_cannot_be_changed_or_added_to(self):
        path = self.ok_export()
        if os.geteuid() == 0:
            self.skipTest("root ignores file modes")
        for target in (path / "TASK.md", path / "documents" / "01_results_announcement.md",
                       path / ".claude" / "settings.json", path / "CLAUDE.md",
                       path / ".claude" / "hooks" / "new.py", path / ".claude" / "settings.local.json",
                       path / "documents" / "99_new.md", path / "NEW.md"):
            with self.subTest(target=target.name):
                with self.assertRaises(PermissionError):
                    target.write_text("x", encoding="utf-8")


class Manifest(ExportBase):
    def load(self, path):
        mpath = export.manifest_path(path, self.env)
        # Under the private root (the sandbox denies reads there), not beside the export.
        self.assertEqual(mpath, self.world.private / "exports" / (path.name + ".export-manifest.json"))
        self.assertEqual(mpath, paths.export_manifests_dir(self.env) / mpath.name)
        self.assertNotIn(mpath.name, os.listdir(str(path)))
        self.assertFalse(writable(mpath))
        return json.loads(mpath.read_text(encoding="utf-8"))

    def test_sha256_of_every_exported_file(self):
        path = self.ok_export()
        m = self.load(path)
        files = [n for n in listing(path) if not n.endswith("/")]
        self.assertEqual(sorted(m["files"]), files)
        for rel, digest in m["files"].items():
            self.assertEqual(digest, sha256(path / rel), rel)

    def test_harness_files_and_read_only_set_are_recorded(self):
        m = self.load(self.ok_export())
        self.assertEqual(sorted(m["harness_files"]), sorted(HARNESS))
        for rel in HARNESS:
            self.assertEqual(m["harness_files"][rel], m["files"][rel])
        self.assertEqual(m["read_only"], [".claude", "AGENTS.md", "CLAUDE.md", "TASK.md", "documents"])

    def test_modes_and_flags_of_every_path_are_recorded(self):
        # #29 checks the export against these before it is deleted.
        path = self.ok_export()
        m = self.load(path)
        everything = ["."] + [n.rstrip("/") for n in listing(path)]
        self.assertEqual(sorted(m["modes"]), sorted(everything))
        self.assertEqual(sorted(m["flags"]), sorted(everything))
        for rel in everything:
            st = os.lstat(str(path / rel))
            self.assertEqual(m["modes"][rel], stat.S_IMODE(st.st_mode), rel)
            self.assertEqual(m["flags"][rel], getattr(st, "st_flags", 0), rel)
        self.assertEqual(m["modes"]["TASK.md"] & 0o222, 0)
        self.assertEqual(m["modes"]["."] & 0o222, 0)
        self.assertTrue(m["modes"]["out"] & 0o200)

    def test_commits_case_and_tree_are_recorded(self):
        path = self.ok_export()
        m = self.load(path)
        self.assertEqual(m["case_id"], "C01")
        self.assertEqual(m["harness_commit"], self.sha)
        self.assertEqual(m["case_commit"], self.world.cases_sha)
        self.assertEqual(m["case_tree"], self.world.trees["C01"])
        self.assertEqual(m["export"], str(path))

    def test_short_sha_and_branch_are_recorded_as_the_full_commit(self):
        m = self.load(self.ok_export(sha=self.sha[:10]))
        self.assertEqual(m["harness_commit"], self.sha)
        m = self.load(self.ok_export(sha="HEAD"))
        self.assertEqual(m["harness_commit"], self.sha)


class CaseCommit(ExportBase):
    """The case ref is resolved once; the export, the tree hash and the manifest agree."""

    def advance_case_repo(self):
        doc = self.world.cases_repo / "cases/C01/documents/01_results_announcement.md"
        doc.write_text("# moved on\n\nA later version of report one, ref C01-later-version.\n",
                       encoding="utf-8")
        support.git(self.world.cases_repo, "commit", "-qam", "later", env=self.env)
        return support.git(self.world.cases_repo, "rev-parse", "HEAD", env=self.env)

    def test_in_process_export_uses_the_given_case_commit_everywhere(self):
        old = self.world.cases_sha
        self.advance_case_repo()
        result = export.export("C01", self.sha, env=self.env, case_commit=old, repo=self.repo)
        self.addCleanup(export.remove_export, result.path, self.env)
        self.assertEqual(result.case_commit, old)
        self.assertEqual(result.case_tree, caseset.case_tree_hash("C01", self.env, commit=old))
        self.assertEqual(result.manifest["case_commit"], old)
        text = (result.path / "documents/01_results_announcement.md").read_text(encoding="utf-8")
        self.assertNotIn("moved on", text)

    def test_default_resolves_MUNGER_CASES_REF_once_and_records_it(self):
        new = self.advance_case_repo()
        result = export.export("C01", self.sha, env=self.env, repo=self.repo)
        self.addCleanup(export.remove_export, result.path, self.env)
        self.assertEqual(result.case_commit, new)
        self.assertEqual(result.harness_commit, self.sha)
        self.assertIn("moved on", (result.path / "documents/01_results_announcement.md").read_text(
            encoding="utf-8"))
        self.assertEqual(json.loads(result.manifest_path.read_text(encoding="utf-8")), result.manifest)

    def test_case_commit_must_be_a_full_commit_in_the_case_repo(self):
        for bad in (self.world.cases_sha[:12], "0" * 40, "main"):
            with self.subTest(bad=bad):
                with self.assertRaises(export.ExportError):
                    export.export("C01", self.sha, env=self.env, case_commit=bad, repo=self.repo)
                self.assertEqual(self.exports(), [])

    def test_cli_uses_the_pinned_ref(self):
        old = self.world.cases_sha
        self.advance_case_repo()
        support.git(self.world.cases_repo, "tag", "pinned", old, env=self.env)
        env = dict(self.env, **{paths.CASES_REF: "pinned"})
        path = self.ok_export(env=env)
        self.assertNotIn("moved on", (path / "documents/01_results_announcement.md").read_text(
            encoding="utf-8"))
        self.assertEqual(json.loads(export.manifest_path(path, env).read_text())["case_commit"], old)


class StaticHarnessCheck(ExportBase):
    """Each trigger refuses, names the file and the rule, and leaves no export behind."""

    def refuse(self, rel, text, rule):
        repo, sha = self.harness_with(dict(HARNESS, **{rel: text}))
        res = self.rig_export(sha=sha, repo=repo)
        self.assert_refused(res, rel, rule)
        self.assertNotIn(".export-manifest.json", " ".join(self.exports()))
        return res

    def test_private_root_name(self):
        self.refuse(".claude/hooks/stop.py", HOOK + "# see munger-private/keys\n", "root")

    def test_dollar_home_in_both_spellings(self):
        self.refuse(".claude/settings.json", '{"x": "$HOME/x"}\n', "root")
        self.refuse(".claude/settings.json", '{"x": "${HOME}/x"}\n', "root")

    def test_tilde_slash(self):
        self.refuse("CLAUDE.md", "Look in ~/notes first.\n", "root")

    def test_literal_home_path(self):
        self.refuse("AGENTS.md", "Read %s/notes.\n" % self.world.home, "root")

    def test_resolved_private_root(self):
        # The test world's private root has no "munger-private" in its name.
        self.assertNotIn("munger-private", str(self.world.private))
        self.refuse(".claude/hooks/stop.py", HOOK + "P = %r\n" % str(self.world.private), "root")

    def test_absolute_public_repo_path(self):
        repo = self.tmp / "public-0"
        self.refuse(".claude/hooks/stop.py", HOOK + "R = %r\n" % str(repo), "repo_path")

    def test_absolute_case_repo_path(self):
        self.refuse(".claude/hooks/stop.py", HOOK + "C = %r\n" % str(self.world.cases_repo),
                    "case_repo_path")

    def test_any_cases_sensor_and_any_secret_string(self):
        c01, c02 = self.world.cases["C01"], self.world.cases["C02"]
        for text in (c01.reports[0][2], c02.reports[2][2], c02.secret_strings[0]):
            with self.subTest(text=text):
                self.refuse(".claude/skills/x/SKILL.md", "# skill\n\n%s\n" % text, "answer_key")

    def test_every_violation_is_listed(self):
        repo, sha = self.harness_with({"CLAUDE.md": "~/x\n", "AGENTS.md": "munger-private\n"})
        res = self.rig_export(sha=sha, repo=repo)
        self.assert_refused(res, "CLAUDE.md", "AGENTS.md")

    def test_missing_answer_keys_fail_closed(self):
        os.rename(str(self.world.private / "keys"), str(self.world.private / "keys-gone"))
        self.assert_refused(self.rig_export(), "keys")

    def test_in_process_refusal_raises_with_violations(self):
        repo, sha = self.harness_with({"CLAUDE.md": "$HOME\n"})
        with self.assertRaises(export.ExportError) as ctx:
            export.export("C01", sha, env=self.env, repo=repo)
        self.assertTrue(ctx.exception.violations)
        self.assertIn("CLAUDE.md", ctx.exception.violations[0])
        self.assertEqual(self.exports(), [])


class Symlinks(ExportBase):
    def commit_case_symlink(self, rel, target):
        link = self.world.cases_repo / rel
        os.symlink(target, str(link))
        support.git(self.world.cases_repo, "add", "-A", env=self.env)
        support.git(self.world.cases_repo, "commit", "-qm", "link", env=self.env)

    def test_case_with_a_symlinked_document_is_refused(self):
        self.commit_case_symlink("cases/C01/documents/04_link.md", "../../C02/documents/01_results_announcement.md")
        self.assert_refused(self.rig_export(), "symlink", "cases/C01/documents/04_link.md")

    def test_case_with_a_symlink_anywhere_in_its_folder_is_refused(self):
        self.commit_case_symlink("cases/C01/notes.md", "/etc/hosts")
        self.assert_refused(self.rig_export(), "symlink", "cases/C01/notes.md")

    def test_harness_with_a_symlink_is_refused(self):
        repo, sha = self.harness_with(dict(HARNESS), symlinks={".claude/hooks/data": "/etc"})
        self.assert_refused(self.rig_export(sha=sha, repo=repo), "symlink", ".claude/hooks/data")


class Refusals(ExportBase):
    def test_unknown_commit_case_or_bad_id(self):
        self.assert_refused(self.rig_export(sha="0" * 40), "0" * 40)
        self.assert_refused(self.rig_export(sha="--upload-pack=x"))
        self.assert_refused(self.rig_export(case="C99"), "C99")
        self.assert_refused(self.rig_export(case="../C01"), "case ID")

    def test_case_without_task_or_documents(self):
        (self.world.cases_repo / "cases/C02/TASK.md").unlink()
        support.git(self.world.cases_repo, "commit", "-qam", "no task", env=self.env)
        self.assert_refused(self.rig_export(case="C02"), "TASK.md")

    def test_repo_that_is_not_a_git_repo(self):
        plain = self.tmp / "plain"
        plain.mkdir()
        self.assert_refused(self.rig_export(repo=plain))

    def test_MUNGER_CASES_must_be_the_case_repos_root(self):
        repo = self.world.cases_repo
        support.git(repo, "mv", "cases", "nested", env=self.env)
        (repo / "inner").mkdir()
        support.git(repo, "mv", "nested", "inner/cases", env=self.env)
        support.git(repo, "commit", "-qm", "nest", env=self.env)
        env = dict(self.env, **{paths.CASES: str(repo / "inner")})
        res = self.rig_export(env=env)
        self.assert_refused(res, paths.CASES, "root")

    def test_usage_errors(self):
        res = support.run_rig(["export", "C01"], self.env)
        self.assertEqual(res.returncode, 2)
        self.assertEqual(self.exports(), [])


class Cleanup(ExportBase):
    def test_remove_export_deletes_the_read_only_export_and_its_manifest(self):
        result = export.export("C01", self.sha, env=self.env, repo=self.repo)
        self.assertTrue(result.path.is_dir() and result.manifest_path.is_file())
        self.assertTrue(export.remove_export(result.path, self.env))
        self.assertEqual(self.exports(), [])
        self.assertEqual(self.manifests(), [])
        self.assertFalse(export.remove_export(result.path, self.env), "a second removal is a no-op")

    def test_remove_export_accepts_a_result_and_keeps_other_exports(self):
        a = export.export("C01", self.sha, env=self.env, repo=self.repo)
        b = export.export("C02", self.sha, env=self.env, repo=self.repo)
        export.remove_export(a, self.env)
        self.assertEqual(self.exports(), [b.path.name])
        self.assertEqual(self.manifests(), [b.manifest_path.name])
        export.remove_export(b, self.env)

    def test_remove_export_refuses_anything_but_an_export(self):
        result = export.export("C01", self.sha, env=self.env, repo=self.repo)
        self.addCleanup(export.remove_export, result.path, self.env)
        other = self.world.export_root / "notanexport"
        other.mkdir()
        link = self.world.export_root / ("ab" * 8)
        os.symlink(str(self.world.private), str(link))
        for bad in (self.world.export_root, other, self.world.private, link,
                    result.path / "documents", self.tmp / result.path.name):
            with self.subTest(bad=bad):
                with self.assertRaises(export.ExportError):
                    export.remove_export(bad, self.env)
        self.assertTrue((self.world.private / "keys").is_dir())
        self.assertTrue(result.path.is_dir())


class GitAttributes(ExportBase):
    """``git archive`` applies the commit's ``.gitattributes`` (and git config filters).
    The export must still hold exactly the harness blobs of the commit, or be refused."""

    def refused_with(self, files, *needles):
        repo, sha = self.harness_with(files, executable=self.executable)
        self.assert_refused(self.rig_export(sha=sha, repo=repo), *needles)

    def test_export_ignore_cannot_silently_drop_a_harness_file(self):
        self.refused_with(dict(HARNESS, **{".gitattributes": ".claude/hooks/stop.py export-ignore\n"}),
                          ".claude/hooks/stop.py")

    def test_export_subst_cannot_rewrite_a_harness_file(self):
        self.refused_with(dict(HARNESS, **{"CLAUDE.md": "Built from $Format:%H$ by $Format:%ae$\n",
                                           ".gitattributes": "CLAUDE.md export-subst\n"}), "CLAUDE.md")

    def test_eol_conversion_cannot_rewrite_a_harness_file(self):
        self.refused_with(dict(HARNESS, **{".gitattributes": "*.py text eol=crlf\n"}),
                          ".claude/hooks/stop.py")

    def test_submodule_in_the_harness_is_refused(self):
        repo, sha = self.harness_with(dict(HARNESS))
        support.git(repo, "update-index", "--add", "--cacheinfo", "160000,%s,.claude/vendor" % sha,
                    env=self.env)
        support.git(repo, "commit", "-qm", "submodule", env=self.env)
        sha = support.git(repo, "rev-parse", "HEAD", env=self.env)
        self.assert_refused(self.rig_export(sha=sha, repo=repo), "submodule", ".claude/vendor")


class StaticHarnessCheckVariants(ExportBase):
    """Spellings of the forbidden strings that a plain, case-sensitive search misses."""

    def refuse(self, rel, text, rule="root"):
        repo, sha = self.harness_with(dict(HARNESS, **{rel: text}), executable=self.executable)
        self.assert_refused(self.rig_export(sha=sha, repo=repo), rel, rule)

    def test_matching_ignores_case(self):
        # macOS file systems are case-insensitive: /USERS/X/Munger-Private opens the private root.
        c01 = self.world.cases["C01"]
        for text, rule in (("MUNGER-PRIVATE/keys", "root"), (str(self.world.home).upper(), "root"),
                           (str(self.world.cases_repo).upper(), "case_repo_path"),
                           (c01.reports[0][2].upper(), "answer_key")):
            with self.subTest(text=text):
                self.refuse(".claude/hooks/stop.py", HOOK + "X = %r\n" % text, rule)

    def test_file_names_are_checked_too(self):
        self.refuse(".claude/skills/munger-private/SKILL.md", "# a skill\n")
        self.refuse(".claude/skills/%s.md" % self.world.cases["C02"].secret_strings[0].replace("/", "_"),
                    "# a skill\n", "answer_key")

    def test_other_ways_to_reach_the_home_directory(self):
        home = str(self.world.home)
        for text in ('cat "${HOME:-/x}/f"', "cat /Users/$USER/x", "cat ${USER}/x", "ls $LOGNAME",
                     "cd ~%s && ls" % os.path.basename(home), "D=$(echo ~)", "cd ~ && ls",
                     "cd ~; ls", "p = Path.home() / 'x'", "os.path.expanduser('~x')",
                     "os.environ['HOME']", 'os.getenv("HOME")', "require('os').homedir()",
                     "cd / && cat %s/x" % home.lstrip("/"), "ls %s/" % os.path.dirname(home),
                     "ls ../munger-cases/cases"):
            with self.subTest(text=text):
                self.refuse(".claude/hooks/stop.py", HOOK + "# %s\n" % text)

    def test_ordinary_text_is_not_refused(self):
        text = ("# Harness\n\nApprox ~10% of reports; ~~struck~~ text; the home page;\n"
                "use a~b for ranges.\n")
        repo, sha = self.harness_with(dict(HARNESS, **{"CLAUDE.md": text}))
        res = self.rig_export(sha=sha, repo=repo)
        self.assertEqual(res.returncode, 0, res.stderr)


if __name__ == "__main__":
    unittest.main()
