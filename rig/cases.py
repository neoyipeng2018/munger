"""Case tools (#23): render ``TASK.md``, case tree hashes, the case-set version.

The private case repo (``MUNGER_CASES``) holds ``cases/<case_id>/{case.yaml,
TASK.md, documents/}``, ``cases/TASK_TEMPLATE.md`` and ``cases/SET``.

* ``TASK.md`` is rendered from ``case.yaml`` and ``cases/TASK_TEMPLATE.md``
  and committed, so the case's tree hash covers exactly what the agent sees.
  Formatting follows the #10 prototype's ``render_task``: the as-of date as
  ``3 July 2014`` (no zero padding, English month names whatever the locale),
  shares in issue with comma thousands separators, and company, currency and
  price inserted verbatim. Each placeholder is replaced in one pass, so a value
  is never itself treated as a placeholder; a placeholder the template uses
  but the rig doesn't know is an error.
* :func:`case_tree_hash` is the git tree hash of ``cases/<id>`` at
  ``MUNGER_CASES_REF`` (the working copy is ignored).
* :func:`set_version` is the sha256 of the sorted lines ``<id> <tree>\\n``,
  one per ID in ``cases/SET``, all read at ``MUNGER_CASES_REF``.

Public API: :func:`case_tree_hash`, :func:`set_version`, :func:`set_ids`,
:func:`parse_case_yaml`, :func:`render_task`, :func:`render`, :func:`check`
and :class:`CaseError`.

The run path imports this module (the runner records the case tree hash and
the case-set version; the key loader checks ``case_tree``), so it is one of
the RUNNER_VERSION files.
"""

import datetime
import difflib
import hashlib
import re
import subprocess

from rig import paths
from rig.yaml_subset import YamlSubsetError, loads

FIELDS = ("company", "as_of", "price", "currency", "shares_in_issue")
PLACEHOLDERS = ("as_of_long", "company", "currency", "price", "shares_in_issue")

MONTHS = ("January", "February", "March", "April", "May", "June", "July", "August",
          "September", "October", "November", "December")

CASE_ID_RE = re.compile(r"[A-Za-z0-9][A-Za-z0-9_-]*\Z")
# ASCII digits only: ``\d`` would also accept e.g. full-width or Arabic-Indic digits.
_ISO_DATE_RE = re.compile(r"[0-9]{4}-[0-9]{2}-[0-9]{2}\Z")
_PRICE_RE = re.compile(r"(?:[0-9]+|[0-9]{1,3}(?:,[0-9]{3})+)(?:\.[0-9]+)?\Z")
_PLACEHOLDER_RE = re.compile(r"\{(\w+)\}")


class CaseError(Exception):
    """A case, the case set or the case repo is missing or malformed."""


def check_case_id(case_id):
    if not isinstance(case_id, str) or not CASE_ID_RE.match(case_id):
        raise CaseError("invalid case ID %r (letters, digits, '_' and '-'; "
                        "starting with a letter or digit)" % (case_id,))
    return case_id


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


def render_task(template, case, source="case.yaml", template_source="TASK_TEMPLATE.md"):
    """Fill ``template`` from the ``case.yaml`` mapping ``case``."""
    case = _validate(case, source)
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


# -- git access at the pinned ref ----------------------------------------------------

def _git(args, env):
    repo = paths.cases_repo(env)
    try:
        res = subprocess.run(["git"] + list(args), cwd=str(repo), capture_output=True,
                             env=None if env is None else dict(env), stdin=subprocess.DEVNULL)
    except OSError as exc:
        raise CaseError("cannot run git in the case repo %s: %s" % (repo, exc))
    if res.returncode != 0:
        raise CaseError("git %s failed in %s: %s" % (
            " ".join(args), repo, res.stderr.decode("utf-8", "replace").strip()))
    return res.stdout


def _commit(env):
    """The commit ``MUNGER_CASES_REF`` names, as a full SHA."""
    ref = paths.cases_ref(env)
    try:
        return _git(["rev-parse", "--verify", "--quiet", "--end-of-options", ref + "^{commit}"],
                    env).decode("ascii").strip()
    except CaseError:
        raise CaseError("%s=%r is not a commit in the case repo %s" % (
            paths.CASES_REF, ref, paths.cases_repo(env)))


def _case_trees(commit, env):
    """``{case_id: tree}`` for every directory directly under ``cases/`` at ``commit``."""
    rel = paths.cases_repo_path(paths.cases_dir(env), env)
    out = _git(["ls-tree", "-z", "--full-tree", commit, "--", rel + "/"], env).decode("utf-8")
    trees = {}
    for entry in filter(None, out.split("\0")):
        meta, path = entry.split("\t", 1)
        _mode, kind, sha = meta.split()
        if kind == "tree":
            trees[path.rsplit("/", 1)[-1]] = sha
    return trees


def _show(commit, path, env):
    """The text of ``path`` (a case-repo path) at ``commit``, or None if absent."""
    rel = paths.cases_repo_path(path, env)
    try:
        data = _git(["cat-file", "blob", "%s:%s" % (commit, rel)], env)
    except CaseError:
        return None
    try:
        return data.decode("utf-8")
    except UnicodeDecodeError as exc:
        raise CaseError("%s:%s is not valid UTF-8 (%s)" % (paths.cases_ref(env), rel, exc))


def _tree_of(case_id, commit, env):
    check_case_id(case_id)
    trees = _case_trees(commit, env)
    if case_id not in trees:
        raise CaseError("no case %s at %s=%s (%s)" % (
            case_id, paths.CASES_REF, paths.cases_ref(env), commit[:12]))
    return trees[case_id]


def case_tree_hash(case_id, env=None):
    """Git tree hash of ``cases/<case_id>`` at ``MUNGER_CASES_REF``."""
    return _tree_of(case_id, _commit(env), env)


def _parse_set(text, source):
    ids = []
    for no, line in enumerate(text.splitlines(), 1):
        line = line.strip()
        if not line:
            continue
        if not CASE_ID_RE.match(line):
            raise CaseError("%s: line %d: %r is not a case ID" % (source, no, line))
        if line in ids:
            raise CaseError("%s: line %d: %s is listed twice" % (source, no, line))
        ids.append(line)
    if not ids:
        raise CaseError("%s lists no cases" % source)
    return ids


def set_ids(env=None):
    """The case IDs in ``cases/SET`` at ``MUNGER_CASES_REF``, in file order."""
    return _set_ids(_commit(env), env)


def _set_ids(commit, env):
    source = "%s:%s" % (paths.cases_ref(env), paths.cases_repo_path(paths.case_set_file(env), env))
    text = _show(commit, paths.case_set_file(env), env)
    if text is None:
        raise CaseError("%s does not exist" % source)
    return _parse_set(text, source)


def set_version(env=None):
    """sha256 over the sorted ``<id> <tree>\\n`` lines of the IDs in ``cases/SET``.

    Everything is read at one commit, the one ``MUNGER_CASES_REF`` names.
    """
    commit = _commit(env)
    ids = _set_ids(commit, env)
    trees = _case_trees(commit, env)
    missing = [i for i in ids if i not in trees]
    if missing:
        raise CaseError("cases/SET at %s=%s lists %s, which %s no case directory" % (
            paths.CASES_REF, paths.cases_ref(env), ", ".join(missing),
            "has" if len(missing) == 1 else "have"))
    lines = sorted("%s %s\n" % (i, trees[i]) for i in ids)
    return hashlib.sha256("".join(lines).encode("utf-8")).hexdigest()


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
    out = render_task(template, case, str(yaml_path), str(template_path))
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
    commit = _commit(env)

    # At the pinned ref.
    _tree_of(case_id, commit, env)
    files = [paths.case_yaml_file(case_id, env), paths.task_template_file(env),
             paths.task_file(case_id, env)]
    texts = [_show(commit, f, env) for f in files]
    labels = ["%s:%s" % (ref, paths.cases_repo_path(f, env)) for f in files]
    absent = [l for l, t in zip(labels, texts) if t is None]
    if absent:
        problems.append("%s: missing at %s=%s: %s" % (case_id, paths.CASES_REF, ref, ", ".join(absent)))
    else:
        fresh = render_task(texts[1], parse_case_yaml(texts[0], labels[0]), labels[0], labels[1])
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
                            str(files[0]), str(files[1]))
        if fresh != texts[2]:
            problems.append("%s: %s in the working copy differs from a fresh render; run "
                            "`python3 -m rig render %s`\n%s" % (case_id, files[2], case_id,
                                                               _diff(texts[2], fresh, str(files[2]), "working copy")))
    return problems
