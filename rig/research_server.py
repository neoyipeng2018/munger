"""The ``research`` MCP server: one tool, ``research(query)``, over a case's extra corpus.

Standard library only, and no ``rig`` imports, because Claude Code starts it
outside the run's sandbox as ``/usr/bin/python3 -I <this file> <corpus dir>``
(``rig/runline.py`` builds that ``--mcp-config``). It speaks MCP over stdio
(newline-delimited JSON-RPC 2.0): ``initialize``, ``tools/list``,
``tools/call``, ``ping``.

The corpus (#159, #152) is ``X01.md`` ... ``X25.md``. Each file starts with YAML
front matter holding exactly ``id``, ``title`` and ``date`` (YYYY-MM-DD), then a
Markdown body. :func:`load_corpus` reads and validates a folder of them.

Retrieval is deliberately small and deterministic:

* Passages: a document's body is split on blank lines (paragraphs); consecutive
  paragraphs are packed into a passage while it stays within
  :data:`PASSAGE_WORDS` words (a paragraph longer than that is a passage on its
  own). Passage position is its index within the document.
* Tokens: lowercase ``[a-z0-9]+`` runs.
* Score: BM25 (``K1`` 1.5, ``B`` 0.75, idf ``ln(1 + (N - n + 0.5) / (n + 0.5))``)
  summed over the query's distinct tokens, over passages (N = passages).
  Passages scoring 0 are never returned. Ties break on document id, then
  passage position. The top :data:`TOP_K` (5) are returned.
* Each result shows document id, title, date and the passage text. There is no
  way to fetch a whole document.

The backend sits behind :class:`Backend` (``search(query) -> [Hit]``), so a
web-search backend can replace :class:`Bm25Backend` later; :func:`main` picks
the backend in one place.

This is one of the RUNNER_VERSION files (rig/version.py): it decides what the
agent sees.
"""

import json
import math
import os
import re
import sys
from collections import Counter

SERVER_NAME = "research"
TOOL_NAME = "research"
TOOL_DESCRIPTION = ("Search outside publications (filings by other companies, regulators' "
                    "notices, trade press) dated on or before the as-of date. "
                    "Returns up to 5 passages.")
PROTOCOL_VERSION = "2024-11-05"

K1 = 1.5
B = 0.75
TOP_K = 5
PASSAGE_WORDS = 200

DOC_RE = re.compile(r"X\d{2}\.md\Z")
DATE_RE = re.compile(r"\d{4}-\d{2}-\d{2}\Z")
FRONT_KEYS = ("id", "title", "date")
_TOKEN_RE = re.compile(r"[a-z0-9]+")


class CorpusError(Exception):
    """The corpus folder or one of its documents is malformed."""


class Document:
    def __init__(self, doc_id, title, date, body):
        self.id, self.title, self.date, self.body = doc_id, title, date, body


class Hit:
    def __init__(self, doc_id, title, date, position, text, score):
        self.id, self.title, self.date = doc_id, title, date
        self.position, self.text, self.score = position, text, score


def tokens(text):
    return _TOKEN_RE.findall(text.lower())


def _unquote(value):
    value = value.strip()
    if len(value) >= 2 and value[0] == value[-1] and value[0] in "'\"":
        value = value[1:-1]
    return value


def parse_document(text, where="document"):
    """``Document`` from ``text``: front matter with exactly id, title, date, then a body."""
    text = text.replace("\r\n", "\n")
    lines = text.split("\n")
    if not lines or lines[0].strip() != "---":
        raise CorpusError("%s: must start with a '---' front matter line" % where)
    try:
        end = next(i for i in range(1, len(lines)) if lines[i].strip() == "---")
    except StopIteration:
        raise CorpusError("%s: front matter is not closed by '---'" % where)
    fields = {}
    for no, line in enumerate(lines[1:end], 2):
        if not line.strip():
            continue
        key, sep, value = line.partition(":")
        key = key.strip()
        if not sep or key not in FRONT_KEYS or key in fields:
            raise CorpusError("%s: line %d: front matter allows exactly id, title, date once "
                              "each (got %r)" % (where, no, line))
        fields[key] = _unquote(value)
    missing = [k for k in FRONT_KEYS if not fields.get(k)]
    if missing:
        raise CorpusError("%s: front matter lacks %s" % (where, ", ".join(missing)))
    if not DATE_RE.match(fields["date"]):
        raise CorpusError("%s: date %r is not YYYY-MM-DD" % (where, fields["date"]))
    body = "\n".join(lines[end + 1:]).strip()
    if not body:
        raise CorpusError("%s: empty body" % where)
    return Document(fields["id"], fields["title"], fields["date"], body)


def load_corpus(folder):
    """Every ``X<nn>.md`` in ``folder`` as a :class:`Document`, sorted by file name.
    The front matter ``id`` must equal the file stem."""
    names = sorted(n for n in os.listdir(str(folder)) if DOC_RE.match(n))
    docs = []
    for name in names:
        with open(os.path.join(str(folder), name), encoding="utf-8") as fh:
            doc = parse_document(fh.read(), name)
        if doc.id != name[:-3]:
            raise CorpusError("%s: id %r does not match the file name" % (name, doc.id))
        docs.append(doc)
    return docs


def passages(body):
    """The body's passages (strings): paragraphs packed up to ~PASSAGE_WORDS words."""
    out, cur, count = [], [], 0
    for para in re.split(r"\n\s*\n", body):
        para = para.strip()
        if not para:
            continue
        n = len(para.split())
        if cur and count + n > PASSAGE_WORDS:
            out.append("\n\n".join(cur))
            cur, count = [], 0
        cur.append(para)
        count += n
    if cur:
        out.append("\n\n".join(cur))
    return out


class Backend:
    """The seam: ``search(query)`` returns up to ``TOP_K`` :class:`Hit`, best first."""

    def search(self, query):
        raise NotImplementedError


class Bm25Backend(Backend):
    def __init__(self, docs):
        self.items = []  # (doc, position, text, Counter, length)
        for doc in docs:
            for pos, text in enumerate(passages(doc.body)):
                toks = tokens(text)
                self.items.append((doc, pos, text, Counter(toks), len(toks)))
        n = len(self.items)
        self.n = n
        self.avg = (sum(it[4] for it in self.items) / n) if n else 0.0
        df = Counter()
        for it in self.items:
            df.update(it[3].keys())
        self.idf = {t: math.log(1 + (n - c + 0.5) / (c + 0.5)) for t, c in df.items()}

    def search(self, query):
        terms = sorted(set(tokens(query)))
        scored = []
        for doc, pos, text, tf, length in self.items:
            score = 0.0
            for t in terms:
                f = tf.get(t)
                if f:
                    norm = f + K1 * (1 - B + B * length / self.avg)
                    score += self.idf[t] * f * (K1 + 1) / norm
            score = round(score, 9)
            if score > 0:
                scored.append((-score, doc.id, pos, doc, text))
        scored.sort(key=lambda s: s[:3])
        return [Hit(d.id, d.title, d.date, pos, text, -neg)
                for neg, _id, pos, d, text in scored[:TOP_K]]


def format_hits(hits):
    if not hits:
        return "No results."
    return "\n\n".join("[%d] %s | %s | %s\n%s" % (i, h.id, h.title, h.date, h.text)
                       for i, h in enumerate(hits, 1))


# -- MCP over stdio -----------------------------------------------------------------------

def _tool():
    return {"name": TOOL_NAME, "description": TOOL_DESCRIPTION,
            "inputSchema": {"type": "object",
                            "properties": {"query": {"type": "string",
                                                     "description": "What to search for."}},
                            "required": ["query"]}}


def handle(request, backend):
    """The JSON-RPC response (dict) for ``request``, or None for a notification."""
    method = request.get("method")
    rid = request.get("id")
    if rid is None:
        return None
    if method == "initialize":
        result = {"protocolVersion": PROTOCOL_VERSION, "capabilities": {"tools": {}},
                  "serverInfo": {"name": SERVER_NAME, "version": "1"}}
    elif method == "ping":
        result = {}
    elif method == "tools/list":
        result = {"tools": [_tool()]}
    elif method == "tools/call":
        params = request.get("params")
        params = params if isinstance(params, dict) else {}
        arguments = params.get("arguments")
        query = arguments.get("query") if isinstance(arguments, dict) else None
        if params.get("name") != TOOL_NAME or not isinstance(query, str):
            result = {"content": [{"type": "text",
                                   "text": "research takes one string argument, query."}],
                      "isError": True}
        else:
            result = {"content": [{"type": "text", "text": format_hits(backend.search(query))}]}
    else:
        return {"jsonrpc": "2.0", "id": rid,
                "error": {"code": -32601, "message": "method not found: %s" % method}}
    return {"jsonrpc": "2.0", "id": rid, "result": result}


def serve(backend, stdin=None, stdout=None):
    stdin = stdin or sys.stdin
    stdout = stdout or sys.stdout
    for line in stdin:
        line = line.strip()
        if not line:
            continue
        try:
            request = json.loads(line)
            response = handle(request, backend) if isinstance(request, dict) else None
        except ValueError:
            response = {"jsonrpc": "2.0", "id": None,
                        "error": {"code": -32700, "message": "parse error"}}
        except Exception:  # a bad request must never end the server mid-run
            rid = request.get("id") if isinstance(request, dict) else None
            response = None if rid is None else {
                "jsonrpc": "2.0", "id": rid,
                "error": {"code": -32603, "message": "internal error"}}
        if response is not None:
            stdout.write(json.dumps(response) + "\n")
            stdout.flush()


def main(argv=None):
    argv = sys.argv[1:] if argv is None else argv
    if len(argv) != 1:
        print("usage: research_server.py <corpus folder>", file=sys.stderr)
        return 2
    try:
        backend = Bm25Backend(load_corpus(argv[0]))  # the one place a backend is chosen
    except (CorpusError, OSError) as exc:
        print("research server: %s" % exc, file=sys.stderr)
        return 1
    for stream in (sys.stdin, sys.stdout):  # undecodable bytes must not end the server
        try:
            stream.reconfigure(encoding="utf-8", errors="replace")
        except (AttributeError, ValueError):
            pass
    serve(backend)
    return 0


if __name__ == "__main__":
    sys.exit(main())
