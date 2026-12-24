"""Case versions (#23): case tree hashes and the case-set version, read at a commit.

The private case repo (``MUNGER_CASES``) holds ``cases/<case_id>/``,
``cases/TASK_TEMPLATE.md`` and ``cases/SET``. Everything here is read from
git at one commit; the working copy is ignored.

* :func:`resolve_ref` is the full commit SHA ``MUNGER_CASES_REF`` names.
* :func:`case_tree_hash` is the git tree hash of ``cases/<id>`` at that
  commit.
* :func:`set_ids` are the case IDs in ``cases/SET``, in file order.
* :func:`set_version` is the sha256 of the sorted lines ``<id> <tree>\\n``,
  one per ID in ``cases/SET``.
* :func:`read_at`, :func:`read_bytes_at` and :func:`tree_entries` read files
  and their modes at a commit (``rig check --ref``, #24).

Each takes ``commit=``: a full commit SHA, normally from :func:`resolve_ref`.
Without it, each call resolves ``MUNGER_CASES_REF`` afresh, so a ref that
moves between calls gives answers from different commits. The exporter and
the run record (#25, #27) resolve once and pass the same ``commit=`` to
every call, so the export, the tree hash and the set version agree.

The run path imports this module (the runner records the case tree hash and
the case-set version; the key loader checks ``case_tree``), so it is one of
the RUNNER_VERSION files. The ``TASK.md`` renderer lives in ``rig/cases.py``,
which is not.
"""

import hashlib
import re
import subprocess

from rig import paths

CASE_ID_RE = re.compile(r"[A-Za-z0-9][A-Za-z0-9_-]*\Z")
_SHA_RE = re.compile(r"(?:[0-9a-f]{40}|[0-9a-f]{64})\Z")


class CaseError(Exception):
    """A case, the case set or the case repo is missing or malformed."""


def check_case_id(case_id):
    if not isinstance(case_id, str) or not CASE_ID_RE.match(case_id):
        raise CaseError("invalid case ID %r (letters, digits, '_' and '-'; "
                        "starting with a letter or digit)" % (case_id,))
    return case_id


# -- git access at a commit -----------------------------------------------------------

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


def _rev_parse_commit(name, env):
    return _git(["rev-parse", "--verify", "--quiet", "--end-of-options", name + "^{commit}"],
                env).decode("ascii").strip()


def resolve_ref(env=None):
    """The full commit SHA that ``MUNGER_CASES_REF`` names."""
    ref = paths.cases_ref(env)
    try:
        return _rev_parse_commit(ref, env)
    except CaseError:
        raise CaseError("%s=%r is not a commit in the case repo %s" % (
            paths.CASES_REF, ref, paths.cases_repo(env)))


def _pinned(commit, env):
    """``commit`` checked to be a full commit SHA in the case repo, or the resolved ref."""
    if commit is None:
        return resolve_ref(env)
    if not isinstance(commit, str) or not _SHA_RE.match(commit):
        raise CaseError("commit must be a full lowercase commit SHA (from resolve_ref), got %r"
                        % (commit,))
    try:
        if _rev_parse_commit(commit, env) == commit:
            return commit
    except CaseError:
        pass
    raise CaseError("%s is not a commit in the case repo %s" % (commit, paths.cases_repo(env)))


def _case_trees(commit, env):
    """``{case_id: tree}`` for every directory directly under ``cases/`` at ``commit``."""
    rel = paths.cases_repo_path(paths.cases_dir(env), env)
    raw = _git(["ls-tree", "-z", "--full-tree", commit, "--", rel + "/"], env)
    try:
        out = raw.decode("utf-8")
    except UnicodeDecodeError as exc:
        raise CaseError("a path under %s at %s is not valid UTF-8 (%s)" % (rel, commit, exc))
    trees = {}
    for entry in filter(None, out.split("\0")):
        meta, path = entry.split("\t", 1)
        _mode, kind, sha = meta.split()
        if kind == "tree":
            trees[path.rsplit("/", 1)[-1]] = sha
    return trees


def read_bytes_at(commit, path, env=None):
    """The bytes of ``path`` (a path in the case repo) at ``commit``, or None if absent."""
    rel = paths.cases_repo_path(path, env)
    try:
        return _git(["cat-file", "blob", "%s:%s" % (commit, rel)], env)
    except CaseError:
        return None


def tree_entries(commit, path, env=None):
    """Every non-tree entry under the directory ``path`` at ``commit``, recursively.

    A list of ``(mode, kind, repo_path)``: ``mode`` as git stores it
    (``100644``, ``100755``, ``120000`` for a symlink, ``160000`` for a
    submodule), ``kind`` ``blob`` or ``commit``, and the POSIX path in the
    case repo. Empty if ``path`` is absent at ``commit``.
    """
    rel = paths.cases_repo_path(path, env)
    raw = _git(["ls-tree", "-r", "-z", "--full-tree", commit, "--", rel + "/"], env)
    try:
        out = raw.decode("utf-8")
    except UnicodeDecodeError as exc:
        raise CaseError("a path under %s at %s is not valid UTF-8 (%s)" % (rel, commit, exc))
    entries = []
    for entry in filter(None, out.split("\0")):
        meta, repo_path = entry.split("\t", 1)
        mode, kind, _sha = meta.split()
        entries.append((mode, kind, repo_path))
    return entries


def read_at(commit, path, env=None):
    """The text of ``path`` (a path in the case repo) at ``commit``, or None if absent."""
    rel = paths.cases_repo_path(path, env)
    data = read_bytes_at(commit, path, env)
    if data is None:
        return None
    try:
        return data.decode("utf-8")
    except UnicodeDecodeError as exc:
        raise CaseError("%s:%s is not valid UTF-8 (%s)" % (paths.cases_ref(env), rel, exc))


def case_tree_hash(case_id, env=None, commit=None):
    """Git tree hash of ``cases/<case_id>`` at ``commit`` (default: ``MUNGER_CASES_REF``)."""
    check_case_id(case_id)
    commit = _pinned(commit, env)
    trees = _case_trees(commit, env)
    if case_id not in trees:
        raise CaseError("no case %s at %s=%s (%s)" % (
            case_id, paths.CASES_REF, paths.cases_ref(env), commit[:12]))
    return trees[case_id]


CORPUS = "corpus"


def corpus_tree_hash(case_id, env=None, commit=None):
    """Git tree hash of ``cases/<case_id>/corpus`` at ``commit``, or None if the case
    has no corpus (#159). The corpus is also inside :func:`case_tree_hash`."""
    check_case_id(case_id)
    commit = _pinned(commit, env)
    rel = paths.cases_repo_path(paths.case_dir(case_id, env), env) + "/" + CORPUS
    try:
        return _git(["rev-parse", "--verify", "--quiet", "--end-of-options",
                     "%s:%s" % (commit, rel)], env).decode("ascii").strip()
    except CaseError:
        return None


def corpus_files(case_id, env=None, commit=None):
    """``{file name: bytes}`` of ``cases/<case_id>/corpus/`` at ``commit`` (empty if none).
    Raises :class:`CaseError` for anything but regular files directly in the folder."""
    commit = _pinned(commit, env)
    base = paths.case_dir(case_id, env) / CORPUS
    prefix = paths.cases_repo_path(base, env) + "/"
    out = {}
    for mode, kind, repo_path in tree_entries(commit, base, env):
        name = repo_path[len(prefix):]
        if kind != "blob" or mode not in ("100644", "100755") or "/" in name:
            raise CaseError("corpus of %s holds %r, which is not a regular file directly in "
                            "corpus/" % (case_id, name))
        out[name] = read_bytes_at(commit, paths.cases_repo(env) / repo_path, env)
    return out


# -- the case set -----------------------------------------------------------------------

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


def _set_ids(commit, env):
    source = "%s:%s" % (paths.cases_ref(env), paths.cases_repo_path(paths.case_set_file(env), env))
    text = read_at(commit, paths.case_set_file(env), env)
    if text is None:
        raise CaseError("%s does not exist" % source)
    return _parse_set(text, source)


def set_ids(env=None, commit=None):
    """The case IDs in ``cases/SET`` at ``commit`` (default: ``MUNGER_CASES_REF``), in file order."""
    return _set_ids(_pinned(commit, env), env)


def set_version(env=None, commit=None):
    """sha256 over the sorted ``<id> <tree>\\n`` lines of the IDs in ``cases/SET``.

    Everything is read at one commit: ``commit``, or the one
    ``MUNGER_CASES_REF`` names.
    """
    commit = _pinned(commit, env)
    ids = _set_ids(commit, env)
    trees = _case_trees(commit, env)
    missing = [i for i in ids if i not in trees]
    if missing:
        raise CaseError("cases/SET at %s=%s lists %s, which %s no case directory" % (
            paths.CASES_REF, paths.cases_ref(env), ", ".join(missing),
            "has" if len(missing) == 1 else "have"))
    lines = sorted("%s %s\n" % (i, trees[i]) for i in ids)
    return hashlib.sha256("".join(lines).encode("utf-8")).hexdigest()
