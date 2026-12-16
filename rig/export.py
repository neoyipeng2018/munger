"""Exporter (#25): builds the per-run export and runs the static harness check.

An **export** is the only folder a run's agent sees. It is
``<MUNGER_EXPORT_ROOT>/<16 random hex>/`` (no branch, arm or case name in
the path) and holds exactly:

* the harness files of the public repo at one commit, taken with
  ``git archive <sha> -- .claude CLAUDE.md AGENTS.md`` (any may be absent);
* the case's ``TASK.md`` and ``documents/``, read from the private case repo
  at one case commit;
* an empty ``out/`` for the answer.

``.claude/``, ``CLAUDE.md``, ``AGENTS.md``, ``TASK.md`` and ``documents/``
are made read-only (``chmod -R a-w``), and so is the export folder itself,
so nothing can be added beside them (a new ``.claude/settings.json`` would
be a hook running outside the sandbox). ``out/`` stays writable.

The **manifest** (``export-manifest.json``'s content) records the sha256 of
every exported file, the harness files and their hashes, the read-only
paths, every path's mode and file flags, the harness commit and the case ID, commit and tree. It is written
read-only under the private root, as
``<MUNGER_PRIVATE>/exports/<hex>.export-manifest.json`` (:func:`manifest_path`),
never inside the export (it holds nothing else) nor beside it: the agent can
list the export root, but the sandbox denies reads under the private root.
The runner copies it into the run record as ``export-manifest.json``.

Refusals (:class:`ExportError`; any partial export is deleted first):

* the case or its commit is unknown; ``MUNGER_CASES`` is not the root of its
  git repo; the case folder holds a symlink or submodule anywhere; it has no
  ``TASK.md`` or no documents;
* the harness commit is unknown, or the harness holds a symlink, a hard
  link or anything but files and folders;
* anything outside the allowed set was exported, in particular any path
  with an ``experiments`` component (#20 story 47);
* ``git archive`` changed or dropped a harness file (the commit's
  ``.gitattributes``: ``export-ignore``, ``export-subst``, eol conversion,
  a filter): every written file must have the ID of its blob at the commit;
* the **static harness check** fails. Hooks run outside the sandbox, so
  every exported harness file's path and bytes are searched, ignoring
  (ASCII) case, for:

  - ``root``: the strings of :func:`rig.paths.forbidden_harness_strings`
    (the private and case roots' names, the private path, the home, user
    and logname variables, ``~/``, the home path and its parent), and the
    patterns of :func:`rig.paths.forbidden_harness_patterns` (``~``,
    ``~user``, home-directory lookups; these match case-sensitively);
  - ``repo_path``: the absolute path of the public repo;
  - ``case_repo_path``: the absolute path of the case repo;
  - ``answer_key``: every answer-key string of every case
    (:func:`rig.keys.answer_key_strings`; fails closed if a key does not
    load).

  Paths are checked as written and with symlinks resolved. Each violation
  names the file and the rule.

API for the runner (#26) and the run record (#27): :func:`export`,
:func:`remove_export`, :func:`manifest_path`, :func:`export_state`, :class:`ExportResult`,
:class:`ExportError`. CLI (in rig/cli.py): ``python3 -m rig export <case>
--sha <commit> [--repo <public repo>]`` prints the export path.

This is one of the RUNNER_VERSION files (see rig/version.py): any change to
it changes the runner version.
"""

import collections
import hashlib
import io
import json
import os
import re
import secrets
import shutil
import stat
import subprocess
import tarfile
from pathlib import Path, PurePosixPath

from rig import caseset, keys, paths

MANIFEST_SCHEMA = 1
MANIFEST_SUFFIX = ".export-manifest.json"

HARNESS_DIR = ".claude"
HARNESS_FILES = ("CLAUDE.md", "AGENTS.md")
HARNESS_PATHS = (HARNESS_DIR,) + HARNESS_FILES
TASK = "TASK.md"
DOCUMENTS = "documents"
OUT = "out"
# Everything an export may hold at its top level.
ALLOWED_TOP = HARNESS_PATHS + (TASK, DOCUMENTS, OUT)
READ_ONLY = HARNESS_PATHS + (TASK, DOCUMENTS)

_EXPORT_NAME = re.compile(r"[0-9a-f]{16}\Z")
_GIT_SYMLINK = "120000"
_GIT_SUBMODULE = "160000"
_WRITE_BITS = stat.S_IWUSR | stat.S_IWGRP | stat.S_IWOTH


class ExportError(Exception):
    """The export was refused. ``violations`` lists the individual problems
    (the static harness check's, one per file and rule), possibly empty."""

    def __init__(self, message, violations=()):
        self.violations = list(violations)
        if self.violations:
            message = message + ":\n" + "\n".join("  - " + v for v in self.violations)
        super().__init__(message)


ExportResult = collections.namedtuple("ExportResult", [
    "path",            # Path: the export folder, <MUNGER_EXPORT_ROOT>/<16 hex>
    "manifest_path",   # Path: <MUNGER_PRIVATE>/exports/<16 hex>.export-manifest.json
    "manifest",        # dict: the manifest as written (see export())
    "case_id",         # str
    "case_commit",     # str: full commit SHA of the case repo the case was read at
    "case_tree",       # str: git tree hash of cases/<case_id> at case_commit
    "harness_commit",  # str: full commit SHA of the public repo the harness came from
])


# -- git ---------------------------------------------------------------------------------

def _git(repo, args, env, what):
    try:
        res = subprocess.run(["git"] + list(args), cwd=str(repo), capture_output=True,
                             env=None if env is None else dict(env), stdin=subprocess.DEVNULL)
    except OSError as exc:
        raise ExportError("cannot run git in %s %s: %s" % (what, repo, exc))
    if res.returncode != 0:
        raise ExportError("git %s failed in %s %s: %s" % (
            " ".join(args), what, repo, res.stderr.decode("utf-8", "replace").strip()))
    return res.stdout


def repo_root(cwd=None, env=None):
    """The top folder of the git repo containing ``cwd`` (default: the current folder)."""
    cwd = os.getcwd() if cwd is None else cwd
    return Path(_git(cwd, ["rev-parse", "--show-toplevel"], env, "folder").decode("utf-8").strip())


def _resolve_commit(repo, sha, env):
    if not isinstance(sha, str) or not sha.strip() or sha.startswith("-"):
        raise ExportError("--sha must name a commit, got %r" % (sha,))
    try:
        out = _git(repo, ["rev-parse", "--verify", "--quiet", "--end-of-options", sha + "^{commit}"],
                   env, "the public repo")
    except ExportError:
        raise ExportError("%s is not a commit in the public repo %s" % (sha, repo))
    return out.decode("ascii").strip()


def _check_cases_root(env):
    """``MUNGER_CASES`` must be the case repo's root, not a folder inside another repo."""
    cases = paths.cases_repo(env)
    if not cases.is_dir():
        raise ExportError("%s=%s does not exist" % (paths.CASES, cases))
    top = _git(cases, ["rev-parse", "--show-toplevel"], env, "the case repo").decode("utf-8").strip()
    if os.path.realpath(top) != os.path.realpath(str(cases)):
        raise ExportError("%s=%s is not the root of its git repo (the root is %s); point it at "
                          "the case repo's root" % (paths.CASES, cases, top))


# -- writing -----------------------------------------------------------------------------

def _write_file(path, data, executable=False):
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(str(path), "xb") as fh:
        fh.write(data)
    os.chmod(str(path), 0o755 if executable else 0o644)


def _new_export_dir(env):
    root = paths.export_root(env)
    root.mkdir(parents=True, exist_ok=True)
    while True:
        path = root / secrets.token_hex(8)
        try:
            os.mkdir(str(path), 0o755)
            return path
        except FileExistsError:
            continue


def _safe_rel(name):
    """``name`` (a tar member or git path) as a relative POSIX path, or None if unsafe."""
    p = PurePosixPath(name)
    parts = [x for x in p.parts if x != "."]
    if p.is_absolute() or not parts or ".." in parts:
        return None
    return "/".join(parts)


def _export_harness(repo, commit, dest, env):
    """Write the harness files at ``commit`` into ``dest``; return their relative paths.

    ``git archive`` applies the commit's ``.gitattributes`` (``export-ignore``,
    ``export-subst``, ``ident``, eol conversion) and git-config filters (LFS),
    so the written files are checked against the commit's blobs: the same
    paths and the same object IDs, or the export is refused.
    """
    blobs = _harness_blobs(repo, commit, env)
    present = sorted({rel.split("/")[0] for rel in blobs})
    if not present:
        return []
    data = _git(repo, ["archive", "--format=tar", commit, "--"] + present, env, "the public repo")
    written = []
    with tarfile.open(fileobj=io.BytesIO(data), mode="r:") as tar:
        for member in tar.getmembers():
            rel = _safe_rel(member.name)
            if rel is None or rel.split("/")[0] not in HARNESS_PATHS:
                raise ExportError("git archive of %s gave an unexpected path %r" % (commit, member.name))
            if member.issym() or member.islnk():
                raise ExportError("the harness at %s holds a symlink or link, which the static check "
                                  "cannot follow: %s -> %s" % (commit[:12], rel, member.linkname))
            if member.isdir():
                (dest / rel).mkdir(parents=True, exist_ok=True)
            elif member.isfile():
                _write_file(dest / rel, tar.extractfile(member).read(), bool(member.mode & 0o111))
                written.append(rel)
            else:
                raise ExportError("the harness at %s holds %s, which is not a file or folder"
                                  % (commit[:12], rel))
    problems = ["%s: in the commit but not in git archive's output (export-ignore?)" % rel
                for rel in sorted(set(blobs) - set(written))]
    problems += ["%s: in git archive's output but not a file in the commit" % rel
                 for rel in sorted(set(written) - set(blobs))]
    problems += ["%s: git archive changed it (export-subst, ident, eol or a filter?)" % rel
                 for rel in sorted(set(written) & set(blobs))
                 if _object_id((dest / rel).read_bytes(), blobs[rel]) != blobs[rel]]
    if problems:
        raise ExportError("the exported harness differs from commit %s (.gitattributes or git "
                          "config)" % commit[:12], problems)
    return sorted(written)


def _harness_blobs(repo, commit, env):
    """``{relative path: blob ID}`` of the harness at ``commit``; refuses links and submodules."""
    raw = _git(repo, ["ls-tree", "-r", "-z", "--full-tree", commit, "--"] + list(HARNESS_PATHS),
               env, "the public repo")
    blobs, bad = {}, []
    for entry in filter(None, raw.split(b"\0")):
        meta, name = entry.split(b"\t", 1)
        mode, kind, oid = meta.decode("ascii").split()
        try:
            rel = name.decode("utf-8")
        except UnicodeDecodeError:
            raise ExportError("the harness at %s has a path that is not UTF-8: %r" % (commit[:12], name))
        if rel.split("/")[0] not in HARNESS_PATHS:
            continue
        if mode == _GIT_SUBMODULE or kind != "blob":
            bad.append("%s (submodule)" % rel)
        elif mode == _GIT_SYMLINK:
            bad.append("%s (symlink)" % rel)
        else:
            blobs[rel] = oid
    if bad:
        raise ExportError("the harness at %s holds a symlink or submodule, which the static check "
                          "cannot follow" % commit[:12], bad)
    return blobs


def _object_id(data, like):
    """The git blob ID of ``data``, in the hash of ``like`` (SHA-1 or SHA-256 repos)."""
    algo = "sha256" if len(like) == 64 else "sha1"
    return hashlib.new(algo, b"blob %d\0" % len(data) + data).hexdigest()


def _export_case(case_id, commit, dest, env):
    """Write ``TASK.md`` and ``documents/`` of the case at ``commit`` into ``dest``."""
    case_dir = paths.case_dir(case_id, env)
    prefix = paths.cases_repo_path(case_dir, env) + "/"
    try:
        entries = caseset.tree_entries(commit, case_dir, env)
    except caseset.CaseError as exc:
        raise ExportError(str(exc))
    bad = ["%s (%s)" % (p, "symlink" if mode == _GIT_SYMLINK else "submodule")
           for mode, kind, p in entries if mode in (_GIT_SYMLINK, _GIT_SUBMODULE) or kind != "blob"]
    if bad:
        raise ExportError("case %s at %s holds a symlink or submodule; refusing to export it"
                          % (case_id, commit[:12]), bad)
    wanted = []
    for _mode, _kind, repo_path in entries:
        rel = repo_path[len(prefix):]
        if rel == TASK or rel.startswith(DOCUMENTS + "/"):
            wanted.append((rel, repo_path))
    rels = [r for r, _ in wanted]
    if TASK not in rels:
        raise ExportError("case %s has no %s at %s" % (case_id, TASK, commit[:12]))
    if not any(r.startswith(DOCUMENTS + "/") for r in rels):
        raise ExportError("case %s has no documents at %s" % (case_id, commit[:12]))
    for rel, repo_path in wanted:
        safe = _safe_rel(rel)
        if safe != rel:
            raise ExportError("case %s has an unsafe path %r" % (case_id, repo_path))
        data = caseset.read_bytes_at(commit, paths.cases_repo(env) / repo_path, env)
        if data is None:
            raise ExportError("cannot read %s at %s" % (repo_path, commit[:12]))
        _write_file(dest / rel, data)


# -- checks ------------------------------------------------------------------------------

def _walk(top):
    """``(rel, is_dir, is_link)`` for everything under ``top``, without following links."""
    out = []
    for dirpath, dirs, files in os.walk(str(top)):
        for name in dirs + files:
            full = os.path.join(dirpath, name)
            rel = os.path.relpath(full, str(top)).replace(os.sep, "/")
            out.append((rel, os.path.isdir(full) and not os.path.islink(full), os.path.islink(full)))
    return sorted(out)


def _check_allowed(path):
    """Fail loudly if anything outside the allowed set (or under experiments/) is in the export."""
    problems = []
    for rel, is_dir, is_link in _walk(path):
        parts = rel.split("/")
        if paths.EXPERIMENTS in parts:
            problems.append("%s: a path under %s/ was exported" % (rel, paths.EXPERIMENTS))
        elif is_link:
            problems.append("%s: a symlink was exported" % rel)
        elif parts[0] not in ALLOWED_TOP:
            problems.append("%s: outside the allowed set (%s)" % (rel, ", ".join(ALLOWED_TOP)))
        elif parts[0] == OUT:
            if rel != OUT:
                problems.append("%s: %s/ must be empty" % (rel, OUT))
        elif len(parts) == 1 and parts[0] in (DOCUMENTS, HARNESS_DIR) and not is_dir:
            problems.append("%s: must be a folder" % rel)
        elif len(parts) == 1 and parts[0] in (TASK,) + HARNESS_FILES and is_dir:
            problems.append("%s: must be a file" % rel)
    if not (path / OUT).is_dir():
        problems.append("%s/ is missing" % OUT)
    if problems:
        raise ExportError("the export holds something it must not", problems)


def _path_variants(p):
    p = str(p)
    out = [os.path.abspath(p)]
    real = os.path.realpath(p)
    if real not in out:
        out.append(real)
    return out


def forbidden_strings(repo, env=None):
    """``[(rule, string)]`` the static harness check refuses, for a harness from ``repo``.

    Raises :class:`ExportError` if the answer keys cannot be loaded (fail closed).
    """
    rules = []
    for s in paths.forbidden_harness_strings(env):
        rules.append(("root", s))
        if s.startswith("/"):
            rules.extend(("root", v) for v in _path_variants(s))
    rules.extend(("repo_path", v) for v in _path_variants(repo))
    rules.extend(("case_repo_path", v) for v in _path_variants(paths.cases_repo(env)))
    try:
        rules.extend(("answer_key", s) for s in keys.answer_key_strings(env=env))
    except (keys.AnswerKeyError, caseset.CaseError) as exc:
        raise ExportError("cannot load the answer keys for the static harness check: %s" % exc)
    seen, out = set(), []
    for rule, s in rules:
        if s and (rule, s) not in seen:
            seen.add((rule, s))
            out.append((rule, s))
    return out


def _static_check(path, harness, forbidden):
    """Search each harness file's path and bytes: strings ignoring (ASCII) case, then patterns."""
    needles = [(rule, s, s.encode("utf-8").lower()) for rule, s in forbidden]
    patterns = paths.forbidden_harness_patterns()
    violations = []
    for rel in harness:
        for where, data in (("its path ", rel.encode("utf-8")), ("", (path / rel).read_bytes())):
            low = data.lower()
            hits = collections.OrderedDict()
            for rule, s, needle in needles:
                if needle in low:
                    hits.setdefault(rule, []).append(repr(s))
            for desc, rx in patterns:
                m = rx.search(data)
                if m:
                    hits.setdefault("root", []).append("%s (%r)" % (desc, m.group(0).decode("utf-8", "replace")))
            for rule, strings in hits.items():
                violations.append("%s: [%s] %scontains %s" % (rel, rule, where, ", ".join(strings)))
    if violations:
        raise ExportError("static harness check failed (hooks run outside the sandbox)", violations)


# -- permissions and manifest ------------------------------------------------------------

def _make_read_only(p):
    mode = os.lstat(str(p)).st_mode
    os.chmod(str(p), stat.S_IMODE(mode) & ~_WRITE_BITS)


def _lock(path):
    """``chmod -R a-w`` on the read-only set, then on the export folder itself."""
    locked = []
    for name in READ_ONLY:
        top = path / name
        if not os.path.lexists(str(top)):
            continue
        locked.append(name)
        for rel, _is_dir, _is_link in _walk(top):
            _make_read_only(top / rel)
        _make_read_only(top)
    _make_read_only(path)
    return sorted(locked)


def _sha256(p):
    h = hashlib.sha256()
    with open(str(p), "rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


ROOT_REL = "."  # the export folder itself, in export_state() and the manifest's modes/flags


def export_state(path):
    """What is in the export now, never following a symlink: ``({rel: entry},
    errors)``. ``rel`` is ``"."`` for the export folder itself, else a POSIX
    path relative to it; ``entry`` is ``{"type": "dir"|"file"|"link"|"other",
    "mode": permission bits, "flags": file flags (0 where the platform has
    none), "sha256": hex for a regular file outside ``out/``, else None}``.
    ``errors`` lists what could not be listed or read (e.g. a folder whose
    mode was set to 0). Never raises for anything inside the export.

    The exporter records the modes and flags in the manifest; the validity
    classifier (#29, rig/validity.py) compares the state just before
    collection with the manifest."""
    top = os.path.abspath(str(path))
    entries, errors = {}, []

    def add(rel, full):
        try:
            st = os.lstat(full)
        except OSError as exc:
            errors.append("%s: %s" % (rel, exc))
            return
        kind = ("dir" if stat.S_ISDIR(st.st_mode) else "file" if stat.S_ISREG(st.st_mode)
                else "link" if stat.S_ISLNK(st.st_mode) else "other")
        digest = None
        if kind == "file" and rel != OUT and not rel.startswith(OUT + "/"):
            try:
                fd = os.open(full, os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0)
                             | getattr(os, "O_NONBLOCK", 0))
                with os.fdopen(fd, "rb") as fh:
                    h = hashlib.sha256()
                    for chunk in iter(lambda: fh.read(1 << 20), b""):
                        h.update(chunk)
                digest = h.hexdigest()
            except OSError as exc:
                errors.append("%s: %s" % (rel, exc))
        entries[rel] = {"type": kind, "mode": stat.S_IMODE(st.st_mode),
                        "flags": getattr(st, "st_flags", 0), "sha256": digest}

    add(ROOT_REL, top)

    def onerror(exc):
        where = os.path.relpath(exc.filename, top) if exc.filename else ROOT_REL
        errors.append("%s: %s" % (where.replace(os.sep, "/"), exc.strerror or exc))

    for dirpath, dirs, files in os.walk(top, onerror=onerror):
        for name in sorted(dirs + files):
            full = os.path.join(dirpath, name)
            add(os.path.relpath(full, top).replace(os.sep, "/"), full)
    return entries, errors


def manifest_path(export_path, env=None):
    """Where the manifest of the export at ``export_path`` lives:
    ``paths.export_manifests_dir()/<hex>.export-manifest.json``, under the private
    root (the sandbox denies reads there), never inside or beside the export."""
    p = Path(os.path.abspath(str(export_path)))
    return paths.export_manifests_dir(env) / (p.name + MANIFEST_SUFFIX)


# -- the API -----------------------------------------------------------------------------

def export(case_id, sha, env=None, case_commit=None, repo=None):
    """Build a fresh export of ``case_id`` with the harness of commit ``sha``.

    ``case_id``: a case under ``cases/`` in the case repo (``MUNGER_CASES``,
    which must be its git root).

    ``sha``: a commit in the public repo (any commit-ish; recorded as the
    full SHA). The harness is ``.claude/``, ``CLAUDE.md`` and ``AGENTS.md`` at
    that commit; the working copy is never read.

    ``env``: environment mapping for the roots and git (default: the process
    environment).

    ``case_commit``: the full case-repo commit SHA to read the case at. Pass
    the one SHA you got from ``caseset.resolve_ref(env)`` and also gave to
    ``case_tree_hash(..., commit=)`` and ``set_version(commit=)``, so the
    export, tree hash and set version cannot disagree. ``None`` resolves
    ``MUNGER_CASES_REF`` once here (read it back from the result).

    ``repo``: the public repo (default: the git repo of the current folder).

    Returns an :class:`ExportResult`. The manifest dict (also written,
    read-only, to ``result.manifest_path``) holds ``schema``, ``export``,
    ``case_id``, ``case_commit``, ``case_tree``, ``harness_commit``,
    ``files`` ({relative path: sha256} for every exported file),
    ``harness_files`` (the same for the harness files only),
    ``read_only`` (top-level paths made read-only), and ``modes`` and
    ``flags`` ({relative path: permission bits / file flags} for the export
    folder itself, as ``"."``, and every file and folder in it, as
    :func:`export_state` reads them), which the validity classifier (#29)
    checks the export against before it is deleted.

    Raises :class:`ExportError` on any refusal (see the module docstring);
    nothing is left under the export root then. Delete a successful export
    with :func:`remove_export`.
    """
    try:
        caseset.check_case_id(case_id)
    except caseset.CaseError as exc:
        raise ExportError(str(exc))
    repo = repo_root(env=env) if repo is None else repo_root(repo, env)
    harness_commit = _resolve_commit(repo, sha, env)
    _check_cases_root(env)
    try:
        if case_commit is None:
            case_commit = caseset.resolve_ref(env)
        case_tree = caseset.case_tree_hash(case_id, env, commit=case_commit)
    except caseset.CaseError as exc:
        raise ExportError(str(exc))
    forbidden = forbidden_strings(repo, env)

    path = _new_export_dir(env)
    try:
        harness = _export_harness(repo, harness_commit, path, env)
        _export_case(case_id, case_commit, path, env)
        os.mkdir(str(path / OUT), 0o755)
        _check_allowed(path)
        _static_check(path, harness, forbidden)
        read_only = _lock(path)
        files = {rel: _sha256(path / rel) for rel, is_dir, _ in _walk(path) if not is_dir}
        state, errors = export_state(path)
        if errors:
            raise ExportError("cannot read back the export: %s" % "; ".join(errors))
        manifest = {
            "schema": MANIFEST_SCHEMA,
            "export": str(path),
            "case_id": case_id,
            "case_commit": case_commit,
            "case_tree": case_tree,
            "harness_commit": harness_commit,
            "files": files,
            "harness_files": {rel: files[rel] for rel in harness},
            "read_only": read_only,
            "modes": {rel: e["mode"] for rel, e in state.items()},
            "flags": {rel: e["flags"] for rel, e in state.items()},
        }
        mpath = manifest_path(path, env)
        _write_file(mpath, (json.dumps(manifest, indent=2, sort_keys=True) + "\n").encode("utf-8"))
        _make_read_only(mpath)
    except BaseException:
        remove_export(path, env)
        raise
    return ExportResult(path, mpath, manifest, case_id, case_commit, case_tree, harness_commit)


def _chmod_no_follow(p, mode):
    """chmod ``p`` itself, never what it points to. ``out/`` is the agent's: it could
    swap a folder for a symlink between the walk's listing and the chmod, so the
    islink check alone is racy. macOS supports ``follow_symlinks=False`` (lchmod);
    where it does not, fall back to skipping links (racy, but no worse)."""
    if os.chmod in os.supports_follow_symlinks:
        try:
            os.chmod(p, mode, follow_symlinks=False)
            return
        except NotImplementedError:
            pass
    if not os.path.islink(p):
        os.chmod(p, mode)


# The user-settable file flags (macOS UF_SETTABLE): UF_IMMUTABLE ("uchg"),
# UF_APPEND ("uappnd"), ... The agent can set them on out/ and out/answer.md (#26).
_USER_FLAGS = 0x0000FFFF


def clear_user_flags(p):
    """Clear ``p``'s user file flags (never following a symlink), so it can be
    deleted. A no-op where the platform has no file flags. Raises on failure."""
    if not hasattr(os, "chflags"):
        return
    try:
        st = os.lstat(p)
    except FileNotFoundError:
        return
    flags = getattr(st, "st_flags", 0)
    if flags & _USER_FLAGS:
        os.chflags(p, flags & ~_USER_FLAGS, follow_symlinks=False)


def remove_export(export_path, env=None):
    """Delete an export (read-only files included), its manifest and its addition log.

    ``export_path``: the export folder or an :class:`ExportResult`. It must
    be a real folder (not a symlink) directly under the export root, named
    with 16 hex characters; anything else raises :class:`ExportError` and
    nothing is deleted. User file flags (``chflags``) are cleared before
    deleting. Returns True if something was deleted, False if neither the
    export nor its manifest existed; raises (``OSError`` or
    :class:`ExportError`) if anything is left, never failing silently.
    """
    if isinstance(export_path, ExportResult):
        export_path = export_path.path
    path = Path(os.path.abspath(str(export_path)))
    root = paths.export_root(env)
    if path.parent != root or not _EXPORT_NAME.match(path.name):
        raise ExportError("%s is not an export (expected %s/<16 hex>)" % (path, root))
    if os.path.islink(str(path)) or (os.path.lexists(str(path)) and not path.is_dir()):
        raise ExportError("%s is not an export folder (a symlink or a file)" % path)
    removed = False
    if path.is_dir():
        # User flags first (an immutable out/answer.md, an append-only out/),
        # then modes; neither follows a symlink the agent left.
        clear_user_flags(str(path))
        _chmod_no_follow(str(path), 0o700)
        for dirpath, dirs, files in os.walk(str(path)):
            for name in dirs + files:
                clear_user_flags(os.path.join(dirpath, name))
            for d in dirs:
                _chmod_no_follow(os.path.join(dirpath, d), 0o700)
        shutil.rmtree(str(path))
        removed = True
    mpath = manifest_path(path, env)
    if os.path.lexists(str(mpath)):
        clear_user_flags(str(mpath))
        os.unlink(str(mpath))
        removed = True
    # The run's $RIG_ADDITION_LOG, beside the export (rig/runline.py); #27 copies
    # it into the run record first.
    log = paths.export_addition_log_file(path)
    if os.path.lexists(str(log)):
        clear_user_flags(str(log))
        os.unlink(str(log))
        removed = True
    left = [str(p) for p in (path, mpath, log) if os.path.lexists(str(p))]
    if left:
        raise ExportError("could not remove %s" % ", ".join(left))
    return removed
