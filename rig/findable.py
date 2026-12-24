"""``rig findable <case>``: the findability check for a case's extra corpus (#159, #152 step 1).

Not a RUNNER_FILES module: the run path never reads the risk file.

It reads ``keys/<case>.risk.json`` under ``MUNGER_PRIVATE`` (``paths.risk_file``)::

    {"carrier": "X07", "party": [...], "detail": [...],
     "queries": [...], "company_query": "<company name>"}

and passes when

* the corpus has the right shape: exactly ``X01.md`` ... ``X25.md`` in
  ``cases/<case>/corpus/``, each with front matter ``id`` (equal to the file
  stem), ``title`` and ``date`` (YYYY-MM-DD, on or before ``case.yaml``'s
  ``as_of``) and a body;
* the risk file is well formed and its ``carrier`` is one of the documents;
* at least one of ``queries`` (plain queries built only from names in the
  dossier) returns a passage of the carrier document among the research tool's
  top 5 (the very backend the run uses, ``rig/research_server.py``); and
* ``company_query`` alone does not.

By default the working copy of ``MUNGER_CASES`` is read (authors run it before
committing); ``--ref`` reads ``MUNGER_CASES_REF``. Exit 0 on a pass, 1 otherwise.
"""

import datetime
import json
import sys

from rig import cases, caseset, paths, research_server

CORPUS_SIZE = 25
RISK_LISTS = ("party", "detail", "queries")


class FindableError(Exception):
    """The case, its corpus or its risk file cannot be read."""


def risk_file(case_id, env=None):
    return paths.keys_dir(env) / ("%s.risk.json" % case_id)


def _read_inputs(case_id, env, ref):
    """``(case.yaml text, {file name: bytes}, source label)``."""
    caseset.check_case_id(case_id)
    if ref:
        commit = caseset.resolve_ref(env)
        text = caseset.read_at(commit, paths.case_yaml_file(case_id, env), env)
        if text is None:
            raise FindableError("no case %s at %s" % (case_id, paths.cases_ref(env)))
        return text, caseset.corpus_files(case_id, env, commit=commit), paths.cases_ref(env)
    base = paths.case_dir(case_id, env)
    try:
        text = (base / "case.yaml").read_text(encoding="utf-8")
    except OSError as exc:
        raise FindableError("cannot read case %s: %s" % (case_id, exc))
    files = {}
    folder = base / caseset.CORPUS
    if folder.is_dir():
        for p in sorted(folder.iterdir()):
            if p.is_file() and not p.name.startswith("."):
                files[p.name] = p.read_bytes()
    return text, files, "working copy"


def check_corpus(files, as_of):
    """``(documents, problems)`` for ``{name: bytes}``."""
    problems = []
    want = ["X%02d.md" % i for i in range(1, CORPUS_SIZE + 1)]
    if sorted(files) != want:
        extra = sorted(set(files) - set(want))
        missing = sorted(set(want) - set(files))
        problems.append("corpus must be exactly X01.md..X25.md (missing: %s; unexpected: %s)"
                        % (", ".join(missing) or "none", ", ".join(extra) or "none"))
    docs = []
    for name in sorted(files):
        try:
            doc = research_server.parse_document(files[name].decode("utf-8"), name)
        except (research_server.CorpusError, UnicodeDecodeError) as exc:
            problems.append(str(exc))
            continue
        if doc.id != name[:-3]:
            problems.append("%s: id %r does not match the file name" % (name, doc.id))
        try:
            datetime.date(int(doc.date[:4]), int(doc.date[5:7]), int(doc.date[8:]))
        except ValueError:
            problems.append("%s: date %r is not a calendar date" % (name, doc.date))
        else:
            if doc.date > as_of:
                problems.append("%s: dated %s, after the as-of date %s" % (name, doc.date, as_of))
        docs.append(doc)
    return docs, problems


def read_risk(case_id, env, doc_ids):
    """The risk file's data, or raises :class:`FindableError` with every problem."""
    path = risk_file(case_id, env)
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        raise FindableError("cannot read %s: %s" % (path, exc))
    problems = []
    keys = ("carrier", "party", "detail", "queries", "company_query")
    if not isinstance(data, dict) or sorted(data) != sorted(keys):
        raise FindableError("%s must be an object with exactly %s" % (path, ", ".join(keys)))
    if data["carrier"] not in doc_ids:
        problems.append("carrier %r is not a corpus document" % (data["carrier"],))
    for k in RISK_LISTS:
        v = data[k]
        if not (isinstance(v, list) and v and all(isinstance(x, str) and x.strip() for x in v)):
            problems.append("%s must be a non-empty list of non-empty strings" % k)
    if not (isinstance(data["company_query"], str) and data["company_query"].strip()):
        problems.append("company_query must be a non-empty string")
    if problems:
        raise FindableError("%s: %s" % (path, "; ".join(problems)))
    return data


def carrier_rank(backend, query, carrier):
    """1-based rank of the first carrier passage in the top results for ``query``, or None."""
    for i, hit in enumerate(backend.search(query), 1):
        if hit.id == carrier:
            return i
    return None


def findable(case_id, env=None, ref=False):
    """``(problems, lines)``: an empty ``problems`` is a pass."""
    try:
        yaml_text, files, label = _read_inputs(case_id, env, ref)
        case = cases.parse_case_yaml(yaml_text, "case.yaml")
    except (caseset.CaseError, FindableError) as exc:
        raise FindableError(str(exc))
    docs, problems = check_corpus(files, case["as_of"])
    if problems:  # a malformed corpus can't be searched meaningfully
        return problems, ["%s (%s): %d corpus documents" % (case_id, label, len(docs))]
    risk = read_risk(case_id, env, {d.id for d in docs})
    lines = ["%s (%s): %d corpus documents" % (case_id, label, len(docs))]
    backend = research_server.Bm25Backend(docs)
    ranks = [(q, carrier_rank(backend, q, risk["carrier"])) for q in risk["queries"]]
    for q, rank in ranks:
        lines.append("  query %r: carrier %s" % (q, "rank %d" % rank if rank else "not in the top %d"
                                                  % research_server.TOP_K))
    if not any(r for _q, r in ranks):
        problems.append("no query returns the carrier document in the top %d"
                        % research_server.TOP_K)
    crank = carrier_rank(backend, risk["company_query"], risk["carrier"])
    lines.append("  company query %r: carrier %s" % (
        risk["company_query"], "rank %d" % crank if crank else "not in the top %d"
        % research_server.TOP_K))
    if crank:
        problems.append("the company name alone returns the carrier document (rank %d)" % crank)
    return problems, lines


def configure(parser):
    parser.add_argument("case", help="case ID (cases/<case>/)")
    parser.add_argument("--ref", action="store_true",
                        help="read the case at MUNGER_CASES_REF instead of the working copy")


def run(args):
    try:
        problems, lines = findable(args.case, ref=args.ref)
    except FindableError as exc:
        print("rig findable: %s" % exc, file=sys.stderr)
        return 1
    print("\n".join(lines))
    for p in problems:
        print("  FAIL: %s" % p)
    print("findable: %s" % ("FAIL" if problems else "pass"))
    return 1 if problems else 0
