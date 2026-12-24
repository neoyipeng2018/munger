"""RUNNER_VERSION: a hash of the rig source that decides how a run executes.

It is computed from the files below, never bumped by hand. Baseline reuse
keys on it, so it must change whenever run execution could change, and must
not change for edits that cannot affect a run (the reporter, the scorer,
the case tools' TASK.md renderer in ``rig/cases.py``, docs, tests).

Definition: sha256 over the files in ``RUNNER_FILES``, taken in sorted order
of their repo-relative POSIX paths; for each file the hash is fed
``<path> NUL <byte length> NUL <bytes>``, where the bytes have CRLF
normalised to LF (so a ``core.autocrlf`` checkout gives the same version).
The result is the full hex digest. A missing file is an error rather than
being skipped.

Every rig module the run path imports (exporter, runner, run line,
collection and run record, validity, the PREREG/FREEZE lock gate, and what they use: roots, the YAML reader, the key loader, the verdict parser, the
case tree hash and case-set version) must be in ``RUNNER_FILES``. Adding a file changes the version, as it should.
The one exception is this module: the runner imports it to record the
version, but it is the hash, not part of what is hashed.
"""

import hashlib
from pathlib import Path

# Repo-relative paths: exporter, runner, run-line constants, collection and the
# run record (rig/collect.py, #27), its telemetry and activity (rig/telemetry.py,
# #28), validity (and the verdict parser it uses), the lock gate (rig/lock.py, #40),
# and the
# modules they import (roots, YAML reader, answer-key loader, and rig/caseset.py:
# the runner records the case tree hash and case-set version, and the key loader
# checks case_tree with case_tree_hash), and rig/research_server.py (the research tool's
# server, #159: it decides what the agent sees). Not rig/cases.py: the run path never
# renders TASK.md.
RUNNER_FILES = (
    "rig/export.py",
    "rig/runner.py",
    "rig/runline.py",
    "rig/validity.py",
    "rig/paths.py",
    "rig/yaml_subset.py",
    "rig/keys.py",
    "rig/caseset.py",
    "rig/collect.py",
    "rig/telemetry.py",
    "rig/verdict.py",
    "rig/lock.py",
    "rig/research_server.py",
)

REPO_ROOT = Path(__file__).resolve().parent.parent


def runner_version(repo_root=None):
    root = Path(repo_root) if repo_root is not None else REPO_ROOT
    digest = hashlib.sha256()
    for rel in sorted(RUNNER_FILES):
        path = root / rel
        if not path.is_file():
            raise FileNotFoundError("RUNNER_VERSION file missing: %s" % path)
        data = path.read_bytes().replace(b"\r\n", b"\n")
        digest.update(rel.encode("utf-8") + b"\0" + str(len(data)).encode("ascii") + b"\0")
        digest.update(data)
    return digest.hexdigest()


def __getattr__(name):
    # ``from rig.version import RUNNER_VERSION`` computes it from the files on
    # disk at that moment, so it can never be stale or hand-edited.
    if name == "RUNNER_VERSION":
        return runner_version()
    raise AttributeError(name)
