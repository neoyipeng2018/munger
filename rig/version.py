"""RUNNER_VERSION: a hash of the rig source that decides how a run executes.

It is computed from the files below, never bumped by hand. Baseline reuse
keys on it, so it must change whenever run execution could change, and must
not change for edits that cannot affect a run (the reporter, the scorer, the
case tools, docs, tests).

Definition: sha256 over the files in ``RUNNER_FILES``, taken in sorted order
of their repo-relative POSIX paths; for each file the hash is fed
``<path> NUL <byte length> NUL <raw bytes>``. The result is the full hex
digest. A missing file is an error rather than being skipped.

To add a file that affects run execution, add it to ``RUNNER_FILES`` (this
itself changes the version, as it should).
"""

import hashlib
from pathlib import Path

# Repo-relative paths: exporter, runner, run-line constants, validity.
RUNNER_FILES = (
    "rig/export.py",
    "rig/runner.py",
    "rig/runline.py",
    "rig/validity.py",
)

REPO_ROOT = Path(__file__).resolve().parent.parent


def runner_version(repo_root=None):
    root = Path(repo_root) if repo_root is not None else REPO_ROOT
    digest = hashlib.sha256()
    for rel in sorted(RUNNER_FILES):
        path = root / rel
        if not path.is_file():
            raise FileNotFoundError("RUNNER_VERSION file missing: %s" % path)
        data = path.read_bytes()
        digest.update(rel.encode("utf-8") + b"\0" + str(len(data)).encode("ascii") + b"\0")
        digest.update(data)
    return digest.hexdigest()


def __getattr__(name):
    # ``from rig.version import RUNNER_VERSION`` computes it from the files on
    # disk at that moment, so it can never be stale or hand-edited.
    if name == "RUNNER_VERSION":
        return runner_version()
    raise AttributeError(name)
