"""The research tool (#159): an extra corpus served through an MCP server.

Covers the server module (``rig/research_server.py``: parsing, passages, BM25,
the stdio protocol run as the run line runs it), the run line's wiring, the
runner (the corpus is copied into the run directory, never into the export;
the run record says so and carries the corpus hash), ``rig check`` and the
exporter on cases with a corpus, and ``rig findable``. Synthetic text only.
No real Claude Code is started: the live wiring is proven by hand
(rig/README.md, "Research tool").
"""

import json
import subprocess
import unittest
from pathlib import Path
from unittest import mock

import support

from rig import cases, caseset, experiment, rule, research_server, runline, runner

from test_run import RunBase

SERVER = research_server.__file__


def doc_text(doc_id, title, date, body):
    return "---\nid: %s\ntitle: %s\ndate: %s\n---\n\n%s\n" % (doc_id, title, date, body)


def background(i):
    return ("Background piece %d about shipping volumes, harbour dues and seasonal freight "
            "rates in the northern region.\n\nA second paragraph of filler for piece %d." % (i, i))


CARRIER = ("The Glimmerfold Authority announced a levy on fertiliser blends sold by "
           "distributors in the northern region, effective next year.\n\n"
           "Distributors must register by the first of March.")


def corpus_files(carrier_id="X07", carrier_text=CARRIER, date="2012-01-01", n=25):
    out = {}
    for i in range(1, n + 1):
        doc_id = "X%02d" % i
        body = carrier_text if doc_id == carrier_id else background(i)
        out["%s.md" % doc_id] = doc_text(doc_id, "Piece %d" % i, date, body)
    return out


class CorpusCase(support.SyntheticCase):
    """A synthetic case with an extra corpus (``cases/<id>/corpus/X01.md`` ...)."""

    def __init__(self, case_id, corpus=None, **kw):
        super().__init__(case_id, **kw)
        self.corpus = corpus if corpus is not None else corpus_files()

    def files(self):
        out = super().files()
        out["cases/%s/TASK.md" % self.case_id] = cases.render_task(
            support.TASK_TEMPLATE, self.case_yaml, corpus=True)
        for name, text in self.corpus.items():
            out["cases/%s/corpus/%s" % (self.case_id, name)] = text
        return out


class Parsing(unittest.TestCase):
    def test_document(self):
        d = research_server.parse_document(doc_text("X01", "A: title", "2012-01-02", "Body."))
        self.assertEqual((d.id, d.title, d.date, d.body), ("X01", "A: title", "2012-01-02", "Body."))

    def test_front_matter_errors(self):
        bad = ["no front matter\n", "---\nid: X01\ntitle: t\n", "---\nid: X01\ntitle: t\n---\nb\n",
               "---\nid: X01\ntitle: t\ndate: 2012-1-2\n---\nb\n",
               "---\nid: X01\ntitle: t\ndate: 2012-01-02\nextra: 1\n---\nb\n",
               "---\nid: X01\ntitle: t\ndate: 2012-01-02\n---\n\n"]
        for text in bad:
            with self.assertRaises(research_server.CorpusError, msg=text):
                research_server.parse_document(text)

    def test_passages_pack_paragraphs_up_to_about_200_words(self):
        para = " ".join(["w"] * 120)
        got = research_server.passages("\n\n".join([para, para, para]))
        self.assertEqual([len(p.split()) for p in got], [120, 120, 120])
        short = "\n\n".join(["a b c"] * 4)
        self.assertEqual(research_server.passages(short), [short])
        long = " ".join(["x"] * 500)
        self.assertEqual(research_server.passages(long), [long])

    def test_load_corpus_needs_matching_ids(self):
        with support.TempDir() as tmp:
            (tmp / "X01.md").write_text(doc_text("X02", "t", "2012-01-01", "b"), encoding="utf-8")
            with self.assertRaises(research_server.CorpusError):
                research_server.load_corpus(tmp)


def docs_for(files):
    return [research_server.parse_document(t, n) for n, t in sorted(files.items())]


class Retrieval(unittest.TestCase):
    def backend(self, files=None):
        return research_server.Bm25Backend(docs_for(files or corpus_files()))

    def test_finds_the_carrier_first(self):
        hits = self.backend().search("Glimmerfold levy fertiliser")
        self.assertEqual(hits[0].id, "X07")
        self.assertEqual((hits[0].title, hits[0].date), ("Piece 7", "2012-01-01"))

    def test_at_most_five_and_none_for_unknown_terms(self):
        b = self.backend()
        self.assertEqual(len(b.search("shipping")), 5)
        self.assertEqual(b.search("zzzzqqq"), [])
        self.assertEqual(research_server.format_hits([]), "No results.")

    def test_ties_break_on_document_id_then_position(self):
        files = {"X01.md": doc_text("X01", "a", "2012-01-01", "same words here"),
                 "X02.md": doc_text("X02", "b", "2012-01-01", "same words here"),
                 "X03.md": doc_text("X03", "c", "2012-01-01", "other text")}
        self.assertEqual([h.id for h in self.backend(files).search("same words")], ["X01", "X02"])

    def test_tokenisation_is_lowercase_alphanumeric(self):
        self.assertEqual(research_server.tokens("Glimmer-FOLD, Q3 2012!"),
                         ["glimmer", "fold", "q3", "2012"])

    def test_deterministic(self):
        a = [(h.id, h.position, h.score) for h in self.backend().search("harbour freight")]
        b = [(h.id, h.position, h.score) for h in self.backend().search("harbour freight")]
        self.assertEqual(a, b)

    def test_result_text_shows_id_title_date_and_passage(self):
        out = research_server.format_hits(self.backend().search("Glimmerfold"))
        self.assertTrue(out.startswith("[1] X07 | Piece 7 | 2012-01-01\nThe Glimmerfold Authority"))


class Protocol(unittest.TestCase):
    """The server as the run line starts it: ``/usr/bin/python3 -I <server> <corpus>``."""

    def converse(self, folder, requests):
        proc = subprocess.run([runline.RESEARCH_PYTHON, "-I", SERVER, str(folder)],
                              input="".join(json.dumps(r) + "\n" for r in requests),
                              capture_output=True, text=True, timeout=60)
        self.assertEqual(proc.returncode, 0, proc.stderr)
        return [json.loads(line) for line in proc.stdout.splitlines()]

    def test_initialize_list_and_call(self):
        with support.TempDir() as tmp:
            for name, text in corpus_files().items():
                (tmp / name).write_text(text, encoding="utf-8")
            out = self.converse(tmp, [
                {"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {}},
                {"jsonrpc": "2.0", "method": "notifications/initialized"},
                {"jsonrpc": "2.0", "id": 2, "method": "tools/list"},
                {"jsonrpc": "2.0", "id": 3, "method": "tools/call",
                 "params": {"name": "research", "arguments": {"query": "Glimmerfold levy"}}},
                {"jsonrpc": "2.0", "id": 4, "method": "tools/call",
                 "params": {"name": "research", "arguments": {}}},
                {"jsonrpc": "2.0", "id": 5, "method": "nope"}])
        self.assertEqual([r["id"] for r in out], [1, 2, 3, 4, 5])
        self.assertEqual(out[0]["result"]["serverInfo"]["name"], "research")
        tools = out[1]["result"]["tools"]
        self.assertEqual([t["name"] for t in tools], ["research"])
        self.assertEqual(tools[0]["inputSchema"]["required"], ["query"])
        desc = tools[0]["description"].lower()
        for word in ("risk", "invert", "plant"):
            self.assertNotIn(word, desc)
        self.assertIn("X07 | Piece 7 | 2012-01-01", out[2]["result"]["content"][0]["text"])
        self.assertTrue(out[3]["result"]["isError"])
        self.assertEqual(out[4]["error"]["code"], -32601)

    def test_bad_input_does_not_end_the_server(self):
        with support.TempDir() as tmp:
            for name, text in corpus_files().items():
                (tmp / name).write_text(text, encoding="utf-8")
            proc = subprocess.run(
                [runline.RESEARCH_PYTHON, "-I", SERVER, str(tmp)], capture_output=True,
                input=(b"not json\n[1,2]\n\"str\"\n\xff\xfe\n"
                       b'{"jsonrpc":"2.0","id":1,"method":"tools/call","params":[1]}\n'
                       b'{"jsonrpc":"2.0","id":2,"method":"tools/call","params":{"arguments":"x"}}\n'
                       b'{"jsonrpc":"2.0","id":3,"method":"tools/call","params":{"name":"research",'
                       b'"arguments":{"query":["a"]}}}\n'
                       b'{"jsonrpc":"2.0","id":4,"method":"ping"}\n'), timeout=60)
        self.assertEqual(proc.returncode, 0, proc.stderr)
        out = [json.loads(line) for line in proc.stdout.decode().splitlines()]
        self.assertEqual(out[-1], {"jsonrpc": "2.0", "id": 4, "result": {}})
        for r in out[-4:-1]:
            self.assertTrue(r["result"]["isError"])

    def test_a_bad_corpus_stops_the_server(self):
        with support.TempDir() as tmp:
            (tmp / "X01.md").write_text("no front matter", encoding="utf-8")
            proc = subprocess.run([runline.RESEARCH_PYTHON, "-I", SERVER, str(tmp)],
                                  input="", capture_output=True, text=True, timeout=60)
        self.assertEqual(proc.returncode, 1)
        self.assertIn("front matter", proc.stderr)


class RunLineWiring(unittest.TestCase):
    def argv(self, corpus=None):
        return runline.argv("P", "/e/x", "/e", "sid", research_corpus=corpus)

    def test_without_a_corpus_nothing_changes(self):
        argv = self.argv()
        self.assertNotIn("--mcp-config", argv)
        self.assertEqual(argv[argv.index("--allowedTools") + 1], ",".join(runline.TOOLS))
        self.assertIn("--strict-mcp-config", argv)

    def test_with_a_corpus(self):
        argv = self.argv("/Users/u/private/runs/r1/research-corpus")
        self.assertIn("--strict-mcp-config", argv)
        cfg = json.loads(argv[argv.index("--mcp-config") + 1])
        server = cfg["mcpServers"]["research"]
        self.assertEqual(list(cfg["mcpServers"]), ["research"])
        self.assertEqual(server["command"], "/usr/bin/python3")
        self.assertEqual(server["args"][0], "-I")
        self.assertEqual(server["args"][2], "/Users/u/private/runs/r1/research-corpus")
        self.assertTrue(server["args"][1].endswith("rig/research_server.py"))
        self.assertEqual(argv[argv.index("--tools") + 1], ",".join(runline.TOOLS))
        self.assertEqual(argv[argv.index("--allowedTools") + 1],
                         ",".join(runline.TOOLS) + ",mcp__research__research")

    def test_text_for_the_prereg_has_placeholders(self):
        plain = runline.command_text()
        self.assertNotIn("mcp__research", plain)
        self.assertNotIn("--mcp-config", plain)
        text = runline.command_text(research=True)
        self.assertIn("{RESEARCH_SERVER}", text)
        self.assertIn("{RESEARCH_CORPUS}", text)
        self.assertIn("mcp__research__research", text)

    def test_prereg_shows_the_wiring_only_when_asked(self):
        args = ("001-x", "b", sorted(rule.METRIC_TEXT)[0], "up", "h", 3, 5)
        self.assertNotIn("mcp__research", experiment.render_prereg(*args, rule_name="sign_flip"))
        self.assertIn("{RESEARCH_CORPUS}",
                      experiment.render_prereg(*args, rule_name="sign_flip", research=True))


class Runner(RunBase):
    def setUp(self):
        super().setUp()
        # RunBase made a world with plain cases; use one with a corpus too.
        self.world = support.make_world(self.tmp / "w2", [support.SyntheticCase("C01"),
                                                          CorpusCase("C03")])
        self.env = self.world.env
        support.install_fake_claude(self.env, self.record)

    def deny(self, *folders):
        """The run line denies ``folders`` too, as it denies ``/Users`` for a real private root.
        In this process only: no variable or option lets a real run do this."""
        patcher = mock.patch.object(runline, "denied_roots",
                                    return_value=runline.denied_roots() + tuple(map(str, folders)))
        patcher.start()
        self.addCleanup(patcher.stop)

    def run_corpus_case(self):
        """Run C03 in this process, with the temp private root among the denied folders."""
        self.deny(self.world.private)
        return runner.run("C03", "main", repo=str(self.repo), env=self.env).run_dir

    def record_of(self, run_dir):
        return json.loads((run_dir / "record.json").read_text(encoding="utf-8"))

    def test_a_case_without_a_corpus_is_run_as_before(self):
        run_dir = self.ok_run(case="C01")
        rec = self.record_of(run_dir)
        self.assertNotIn("research", rec)
        self.assertNotIn("--mcp-config", rec["argv"])
        self.assertFalse((run_dir / "research-corpus").exists())

    def test_a_case_with_a_corpus_serves_it_from_the_run_directory(self):
        run_dir = self.run_corpus_case()
        rec = self.record_of(run_dir)
        corpus_dir = run_dir / "research-corpus"
        self.assertEqual(sorted(p.name for p in corpus_dir.iterdir()),
                         ["X%02d.md" % i for i in range(1, 26)])
        argv = rec["argv"]
        cfg = json.loads(argv[argv.index("--mcp-config") + 1])
        self.assertEqual(cfg["mcpServers"]["research"]["args"][2], str(corpus_dir))
        self.assertIn("mcp__research__research", argv[argv.index("--allowedTools") + 1])
        self.assertEqual(self.one_call()["argv"], argv[1:])
        want = support.git(self.world.cases_repo, "rev-parse", "main:cases/C03/corpus",
                           env=self.env)
        self.assertEqual(rec["research"]["corpus_hash"], want)
        self.assertTrue(rec["research"]["served"])
        # Never in the export, which holds TASK.md and documents/ only.
        self.assertNotIn(str(self.world.export_root), str(corpus_dir))
        for name in rec["exported_files"]:
            self.assertTrue(name.startswith("documents/") or name == "TASK.md", name)

    def test_the_corpus_is_part_of_the_case_tree_and_has_its_own_hash(self):
        first = self.record_of(self.run_corpus_case())
        repo = self.world.cases_repo
        p = repo / "cases/C03/corpus/X01.md"
        p.write_text(p.read_text(encoding="utf-8") + "\nOne more sentence.\n", encoding="utf-8")
        support.git(repo, "add", "-A", env=self.env)
        support.git(repo, "commit", "-q", "-m", "change corpus", env=self.env)
        second = self.record_of(self.run_corpus_case())
        self.assertNotEqual(first["research"]["corpus_hash"], second["research"]["corpus_hash"])
        self.assertNotEqual(first["case_tree"], second["case_tree"])

    def test_a_malformed_corpus_refuses_the_run(self):
        repo = self.world.cases_repo
        (repo / "cases/C03/corpus/X05.md").write_text("no front matter\n", encoding="utf-8")
        support.git(repo, "add", "-A", env=self.env)
        support.git(repo, "commit", "-q", "-m", "break corpus", env=self.env)
        with self.assertRaisesRegex(runner.RunError, "cannot serve the corpus"):
            self.run_corpus_case()
        self.assert_nothing_ran()

    def assert_nothing_ran(self):
        self.assertEqual(self.calls(), [])
        self.assertEqual(self.run_dirs(), [])
        self.assertEqual(self.exports(), [])

    def test_a_corpus_run_is_refused_when_the_private_root_is_not_denied(self):
        # The world's private root is a temp folder, which the real run line does not deny.
        # The self-test bypass install_fake_claude sets must not lift this.
        self.assertTrue(self.env[support.SELFTEST_BYPASS])
        self.assert_refused(self.rig_run(case="C03"), "private root", "/Users", "MUNGER_PRIVATE")
        self.assertEqual(self.exports(), [])

    def test_the_private_root_check_follows_symlinks(self):
        denied, outside = self.tmp / "denied", self.tmp / "outside"
        (denied / "private").mkdir(parents=True)
        outside.mkdir()
        (denied / "link-out").symlink_to(outside)
        (self.tmp / "link-in").symlink_to(denied / "private")
        self.deny(denied)

        def check(root):
            runner.check_private_root(dict(self.env, MUNGER_PRIVATE=str(root)))
        check(denied / "private")
        check(denied / "private" / "not-yet-created")
        check(self.tmp / "link-in")
        for root in (outside, denied / "link-out", denied / "link-out" / "sub",
                     self.tmp / "denied-sibling"):
            with self.assertRaises(runner.RunError, msg=str(root)):
                check(root)
        # The corpus copy goes in runs/: a link there leads out just the same.
        (denied / "private" / "runs").symlink_to(outside)
        with self.assertRaises(runner.RunError):
            check(denied / "private")

    def test_the_denied_folder_is_users(self):
        runner.check_private_root(dict(self.env, MUNGER_PRIVATE="/Users/no-such-user/private"))
        with self.assertRaises(runner.RunError):
            runner.check_private_root(dict(self.env, MUNGER_PRIVATE="/UsersX/private"))

    def test_validity_expects_the_research_server_in_init(self):
        # The fake's init lists no research server, so a research run is not clean.
        rec = self.record_of(self.run_corpus_case())
        self.assertIn("init_mcp_servers", json.dumps(rec["validity"]))
        self.assertIn("init_tools", json.dumps(rec["validity"]))


class CaseTools(unittest.TestCase):
    def setUp(self):
        self._tmp = support.TempDir()
        self.tmp = self._tmp.__enter__()
        self.addCleanup(self._tmp.__exit__, None, None, None)
        self.world = support.make_world(self.tmp, [CorpusCase("C01"), support.SyntheticCase("C02")])

    def test_check_passes_with_a_corpus(self):
        for extra in ((), ("--ref",)):
            res = self.world.rig("check", "C01", *extra)
            # Synthetic cases fail other rules (size, banned words); only the corpus-related ones matter.
            self.assertIn("violations", res.stdout)
            self.assertNotIn("task_render", res.stdout)
            self.assertNotIn("corpus", res.stdout)

    def corpus_violations(self, *extra):
        out = json.loads(self.world.rig("check", "C01", "--json", *extra).stdout)
        return [v for v in out if v["rule"] == "corpus_paragraph"]

    def test_check_rejects_a_corpus_paragraph_over_the_passage_size(self):
        limit = research_server.PASSAGE_WORDS
        rel = "cases/C01/corpus/X05.md"
        p = self.world.cases_repo / rel

        def write(*paras):
            p.write_text(doc_text("X05", "Piece 5", "2012-01-01", "\n\n".join(paras)),
                         encoding="utf-8")
        write("short one", "word " * limit, "short two")  # at the limit, amid others
        self.assertEqual(self.corpus_violations(), [])
        # Line breaks do not end a paragraph; the neighbours are not counted with it.
        write("short one", "word\n" * (limit + 1), "short two", "word " * (limit + 50))
        got = self.corpus_violations()
        self.assertEqual([v["file"] for v in got], [rel, rel])
        details = " ".join(v["detail"] for v in got)
        self.assertIn("%d words" % (limit + 1), details)
        self.assertIn("%d words" % (limit + 50), details)
        self.assertNotIn("word word", details)  # corpus text is never printed
        self.assertEqual(self.corpus_violations("--ref"), [])  # not committed
        support.git(self.world.cases_repo, "commit", "-qam", "long", env=self.world.env)
        self.assertEqual(self.corpus_violations("--ref"), got)

    def test_check_rejects_a_corpus_document_it_cannot_measure(self):
        rel = "cases/C01/corpus/X05.md"
        (self.world.cases_repo / rel).write_text("no front matter\n", encoding="utf-8")
        self.assertEqual([v["file"] for v in self.corpus_violations()], [rel])

    def test_check_rejects_an_id_that_is_not_the_file_name_and_prints_no_corpus_text(self):
        p = self.world.cases_repo / "cases/C01/corpus/X05.md"
        p.write_text(doc_text("X06", "Piece 5", "2012-01-01", "short"), encoding="utf-8")
        [got] = self.corpus_violations()
        self.assertIn("id does not match", got["detail"])
        p.write_text("---\nid: X05\nnotes: SECRET\n---\nshort\n", encoding="utf-8")
        [got] = self.corpus_violations()
        self.assertIn("cannot be parsed", got["detail"])
        self.assertNotIn("SECRET", got["detail"])

    def test_serving_still_accepts_a_long_paragraph(self):
        with support.TempDir() as tmp:
            (tmp / "X01.md").write_text(doc_text("X01", "T", "2012-01-01", "word " * 300),
                                        encoding="utf-8")
            self.assertEqual(len(research_server.load_corpus(tmp)), 1)

    def test_task_wording_changes_only_with_a_corpus(self):
        plain, with_corpus = support.TASK_TEMPLATE, cases.render_task(
            support.TASK_TEMPLATE, self.world.cases["C01"].case_yaml, corpus=True)
        self.assertIn(cases.CORPUS_NEW, with_corpus)
        self.assertNotIn(cases.CORPUS_OLD, with_corpus)
        self.assertIn(cases.CORPUS_OLD, plain)
        for extra in (("C01", "--check"), ("C02", "--check")):
            res = self.world.rig("render", *extra)
            self.assertEqual(res.returncode, 0, res.stderr)
        # A corpus case whose TASK.md still has the plain wording fails the check.
        p = self.world.cases_repo / "cases/C01/TASK.md"
        p.write_text(cases.render_task(support.TASK_TEMPLATE, self.world.cases["C01"].case_yaml),
                     encoding="utf-8")
        self.assertEqual(self.world.rig("render", "C01", "--check").returncode, 1)
        self.assertIn("task_render", self.world.rig("check", "C01", "--json").stdout)

    def test_corpus_helpers(self):
        self.assertEqual(len(caseset.corpus_files("C01", self.world.env)), 25)
        self.assertIsNotNone(caseset.corpus_tree_hash("C01", self.world.env))
        self.assertIsNone(caseset.corpus_tree_hash("C02", self.world.env))
        self.assertEqual(caseset.corpus_files("C02", self.world.env), {})

    def test_case_without_corpus_has_unchanged_tree_hash(self):
        want = support.case_tree(self.world.cases_repo, "C02", env=self.world.env)
        self.assertEqual(caseset.case_tree_hash("C02", self.world.env), want)

    def test_export_never_holds_the_corpus(self):
        files = Path(self.world.cases_repo / "cases/C01/corpus").iterdir()
        self.assertEqual(len(list(files)), 25)
        res = self.world.rig("export", "C01", "--sha", "HEAD")
        self.assertNotIn("X07", res.stdout)
        for p in self.world.export_root.rglob("*"):
            self.assertNotIn("corpus", p.relative_to(self.world.export_root).parts)
            self.assertNotRegex(p.name, r"^X\d\d\.md$")


class Findable(unittest.TestCase):
    RISK = {"carrier": "X07", "party": ["Glimmerfold Authority"], "detail": ["fertiliser levy"],
            "queries": ["Glimmerfold", "Glimmerfold levy"], "company_query": "Example Holdings C01"}

    def world_with(self, case, risk=RISK):
        tmp = support.TempDir()
        path = tmp.__enter__()
        self.addCleanup(tmp.__exit__, None, None, None)
        world = support.make_world(path, [case])
        if risk is not None:
            (world.private / "keys" / "C01.risk.json").write_text(json.dumps(risk), encoding="utf-8")
        return world

    def run_findable(self, world, *extra):
        return world.rig("findable", "C01", *extra)

    def test_pass(self):
        world = self.world_with(CorpusCase("C01"))
        for extra in ((), ("--ref",)):
            res = self.run_findable(world, *extra)
            self.assertEqual(res.returncode, 0, res.stdout + res.stderr)
            self.assertIn("findable: pass", res.stdout)

    def test_fails_when_no_query_finds_the_carrier(self):
        risk = dict(self.RISK, queries=["shipping volumes"])
        res = self.run_findable(self.world_with(CorpusCase("C01"), risk))
        self.assertEqual(res.returncode, 1)
        self.assertIn("no query returns the carrier", res.stdout)

    def test_fails_when_the_company_name_finds_it(self):
        carrier = CARRIER + "\n\nExample Holdings C01 is a named distributor."
        res = self.run_findable(self.world_with(CorpusCase("C01", corpus_files(carrier_text=carrier))))
        self.assertEqual(res.returncode, 1)
        self.assertIn("company name alone", res.stdout)

    def test_corpus_shape(self):
        for corpus, needle in ((corpus_files(n=24), "exactly X01.md..X25.md"),
                               (corpus_files(date="2013-01-01"), "after the as-of date")):
            res = self.run_findable(self.world_with(CorpusCase("C01", corpus)))
            self.assertEqual(res.returncode, 1, res.stdout)
            self.assertIn(needle, res.stdout + res.stderr)

    def test_no_corpus_or_no_risk_file(self):
        res = self.run_findable(self.world_with(support.SyntheticCase("C01")))
        self.assertEqual(res.returncode, 1)
        self.assertIn("exactly X01.md..X25.md", res.stdout + res.stderr)
        res = self.run_findable(self.world_with(CorpusCase("C01"), risk=None))
        self.assertEqual(res.returncode, 1)
        self.assertIn("risk.json", res.stderr)

    def test_bad_risk_file(self):
        res = self.run_findable(self.world_with(CorpusCase("C01"), dict(self.RISK, carrier="X99")))
        self.assertEqual(res.returncode, 1)
        self.assertIn("carrier", res.stderr)


if __name__ == "__main__":
    unittest.main()
