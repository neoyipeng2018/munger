"""Case tools (#23): render ``TASK.md`` and check it against a fresh render.

The private case repo (``MUNGER_CASES``) holds ``cases/<case_id>/{case.yaml,
TASK.md, documents/}``, ``cases/TASK_TEMPLATE.md`` and ``cases/SET``.

``TASK.md`` is rendered from ``case.yaml`` and ``cases/TASK_TEMPLATE.md``
and committed, so the case's tree hash covers exactly what the agent sees.
Formatting follows the #10 prototype's ``render_task``: the as-of date as
``3 July 2014`` (no zero padding, English month names whatever the locale),
shares in issue with comma thousands separators, and company, currency and
price inserted verbatim. Each placeholder is replaced in one pass, so a value
is never itself treated as a placeholder; a placeholder the template uses but
the rig doesn't know is an error.

Public API: :func:`parse_case_yaml`, :func:`render_task`, :func:`render`,
:func:`check` and :class:`CaseError` (the same class as
``rig.caseset.CaseError``).

Case tree hashes and the case-set version live in ``rig/caseset.py``, which
the run path imports. The run path never renders, so this module is not a
RUNNER_VERSION file and editing the renderer keeps baselines.
"""

import datetime
import difflib
import re

from rig import paths
from rig.caseset import (CaseError, case_tree_hash, check_case_id, corpus_tree_hash, read_at,
                          resolve_ref)
from rig.yaml_subset import YamlSubsetError, loads

FIELDS = ("company", "as_of", "price", "currency", "shares_in_issue")
PLACEHOLDERS = ("as_of_long", "company", "currency", "price", "shares_in_issue")

MONTHS = ("January", "February", "March", "April", "May", "June", "July", "August",
          "September", "October", "November", "December")

# ASCII digits only: ``\d`` would also accept e.g. full-width or Arabic-Indic digits.
_ISO_DATE_RE = re.compile(r"[0-9]{4}-[0-9]{2}-[0-9]{2}\Z")
_PRICE_RE = re.compile(r"(?:[0-9]+|[0-9]{1,3}(?:,[0-9]{3})+)(?:\.[0-9]+)?\Z")
_PLACEHOLDER_RE = re.compile(r"\{(\w+)\}")


# -- case.yaml and the template ----------------------------------------------------

def _validate(case, source):
    if not isinstance(case, dict):
        raise CaseError("%s: expected a mapping of %s" % (source, ", ".join(FIELDS)))
    problems = []
    for name in FIELDS:
        if name not in case:
            problems.append("%s: missing" % name)
    for name in sorted(set(case) - set(FIELDS)):
        problems.append("%s: unknown field (allowed: %s)" % (name, ", ".join(FIELDS)))

    def text(name):
        value = case.get(name)
        if name in case and (not isinstance(value, str) or not value.strip()):
            problems.append("%s: must be a non-empty string, got %r" % (name, value))
            return None
        return value

    text("company")
    text("currency")
    as_of = text("as_of")
    if as_of is not None and "as_of" in case:
        try:
            if not _ISO_DATE_RE.match(as_of):
                raise ValueError
            datetime.date(int(as_of[:4]), int(as_of[5:7]), int(as_of[8:]))
        except ValueError:
            problems.append("as_of: must be an ISO date YYYY-MM-DD, got %r" % as_of)
    if "price" in case:
        price = case["price"]
        if not isinstance(price, str):
            problems.append("price: must be a quoted string (e.g. price: '82.50') so it renders "
                            "exactly as written, got %r" % (price,))
        elif not _PRICE_RE.match(price):
            problems.append("price: must be a number like '82.50' or '1,250.00', got %r" % price)
    if "shares_in_issue" in case:
        shares = case["shares_in_issue"]
        if isinstance(shares, bool) or not isinstance(shares, int) or shares <= 0:
            problems.append("shares_in_issue: must be a positive integer, got %r" % (shares,))
    if problems:
        raise CaseError("%s: %s" % (source, "; ".join(problems)))
    return case


def parse_case_yaml(text, source="case.yaml"):
    """Parse and validate ``case.yaml`` text; returns the field mapping."""
    try:
        case = loads(text, source=source)
    except YamlSubsetError as exc:
        raise CaseError(str(exc))
    return _validate(case, source)


def long_date(iso):
    """``2014-07-03`` -> ``3 July 2014``."""
    d = datetime.date(int(iso[:4]), int(iso[5:7]), int(iso[8:]))
    return "%d %s %d" % (d.day, MONTHS[d.month - 1], d.year)


CORPUS_OLD = "Use only the documents in the `documents/` folder."
CORPUS_NEW = ("Use only the documents in the `documents/` folder and what the `research` tool "
              "returns. The `research` tool searches outside publications (filings by other "
              "companies, regulators' notices, trade press) dated on or before today's date; "
              "give it a plain-language query.")


def render_task(template, case, source="case.yaml", template_source="TASK_TEMPLATE.md",
                corpus=False):
    """Fill ``template`` from the ``case.yaml`` mapping ``case``. ``corpus``: the case has
    an extra corpus (#159), so :data:`CORPUS_OLD` becomes :data:`CORPUS_NEW`."""
    case = _validate(case, source)
    if corpus:
        if template.count(CORPUS_OLD) != 1:
            raise CaseError("%s: must hold the sentence %r exactly once for a case with a corpus"
                            % (template_source, CORPUS_OLD))
        template = template.replace(CORPUS_OLD, CORPUS_NEW)
    values = {
        "as_of_long": long_date(case["as_of"]),
        "company": case["company"],
        "currency": case["currency"],
        "price": case["price"],
        "shares_in_issue": "{:,}".format(case["shares_in_issue"]),
    }
    unknown = sorted(set(_PLACEHOLDER_RE.findall(template)) - set(values))
    if unknown:
        raise CaseError("%s: unknown placeholder(s) %s (known: %s)" % (
            template_source, ", ".join("{%s}" % u for u in unknown),
            ", ".join("{%s}" % p for p in PLACEHOLDERS)))
    return _PLACEHOLDER_RE.sub(lambda m: values[m.group(1)], template)


# -- render and check -------------------------------------------------------------------

def _read(path):
    try:
        with open(str(path), encoding="utf-8", newline="") as fh:
            return fh.read()
    except FileNotFoundError:
        return None
    except UnicodeDecodeError as exc:
        raise CaseError("%s is not valid UTF-8 (%s)" % (path, exc))


def render(case_id, env=None):
    """Render ``TASK.md`` for ``case_id`` in the working copy; returns its path."""
    check_case_id(case_id)
    if not paths.case_dir(case_id, env).is_dir():
        raise CaseError("no case directory %s" % paths.case_dir(case_id, env))
    yaml_path, template_path = paths.case_yaml_file(case_id, env), paths.task_template_file(env)
    case_text, template = _read(yaml_path), _read(template_path)
    for path, text in ((yaml_path, case_text), (template_path, template)):
        if text is None:
            raise CaseError("missing %s" % path)
    case = parse_case_yaml(case_text, str(yaml_path))
    out = render_task(template, case, str(yaml_path), str(template_path),
                      corpus=(paths.case_dir(case_id, env) / "corpus").is_dir())
    task = paths.task_file(case_id, env)
    if task.is_symlink():
        raise CaseError("%s is a symlink; refusing to write through it" % task)
    with open(str(task), "w", encoding="utf-8", newline="\n") as fh:
        fh.write(out)
    return task


def _diff(current, fresh, label, where):
    lines = list(difflib.unified_diff(
        current.splitlines(True), fresh.splitlines(True),
        "%s (%s)" % (label, where), "%s (fresh render)" % label, n=1))
    if len(lines) > 20:
        lines = lines[:20] + ["... (%d more diff lines)\n" % (len(lines) - 20)]
    return "".join(l if l.endswith("\n") else l + "\n" for l in lines)


def check(case_id, env=None):
    """Compare ``TASK.md`` with a fresh render; returns a list of problems.

    Checked twice: at ``MUNGER_CASES_REF`` (what gets exported) and in the
    working copy (to catch an uncommitted hand edit). Nothing is written.
    """
    check_case_id(case_id)
    problems = []
    ref = paths.cases_ref(env)
    commit = resolve_ref(env)

    # At the pinned ref.
    case_tree_hash(case_id, env, commit=commit)
    files = [paths.case_yaml_file(case_id, env), paths.task_template_file(env),
             paths.task_file(case_id, env)]
    texts = [read_at(commit, f, env) for f in files]
    labels = ["%s:%s" % (ref, paths.cases_repo_path(f, env)) for f in files]
    absent = [l for l, t in zip(labels, texts) if t is None]
    if absent:
        problems.append("%s: missing at %s=%s: %s" % (case_id, paths.CASES_REF, ref, ", ".join(absent)))
    else:
        fresh = render_task(texts[1], parse_case_yaml(texts[0], labels[0]), labels[0], labels[1],
                            corpus=corpus_tree_hash(case_id, env, commit=commit) is not None)
        if fresh != texts[2]:
            problems.append("%s: %s differs from a fresh render of case.yaml and TASK_TEMPLATE.md "
                            "at %s (%s)\n%s" % (case_id, labels[2], ref, commit[:12],
                                                _diff(texts[2], fresh, labels[2], "committed")))

    # In the working copy.
    texts = [_read(f) for f in files]
    absent = [str(f) for f, t in zip(files, texts) if t is None]
    if absent:
        problems.append("%s: missing in the working copy: %s" % (case_id, ", ".join(absent)))
    else:
        fresh = render_task(texts[1], parse_case_yaml(texts[0], str(files[0])),
                            str(files[0]), str(files[1]),
                            corpus=(paths.case_dir(case_id, env) / "corpus").is_dir())
        if fresh != texts[2]:
            problems.append("%s: %s in the working copy differs from a fresh render; run "
                            "`python3 -m rig render %s`\n%s" % (case_id, files[2], case_id,
                                                               _diff(texts[2], fresh, str(files[2]), "working copy")))
    return problems
