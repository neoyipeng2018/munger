"""Readers of ``runs/index.jsonl`` (#27, #29).

The index is append-only. ``rig/collect.py`` appends a line for a run when it
is first indexed (``disposition`` null), and the runner appends a **second**
line for the same ``run_id`` once the validity classifier (#29) has decided
its disposition (with ``replaces_run_id`` if set). A later step may append
more. The **last** line per ``run_id`` is the run's current entry: every
reader goes through :func:`latest`, never through the raw lines.

Not a RUNNER_FILES module: the run path only appends (rig/collect.py).
"""

import collections
import fcntl
import json

from rig import paths


class IndexFileError(Exception):
    """``runs/index.jsonl`` holds a line that is not a JSON object with a ``run_id``."""


def read(env=None):
    """Every line of ``runs/index.jsonl``, oldest first, as dicts (``[]`` if
    there is no index). Read under a shared lock, so a line being appended is
    never seen half-written. Raises :class:`IndexFileError` naming the line
    if one is malformed."""
    path = paths.runs_index(env)
    try:
        fh = open(str(path), encoding="utf-8")
    except FileNotFoundError:
        return []
    with fh:
        fcntl.flock(fh, fcntl.LOCK_SH)
        text = fh.read()
    out = []
    for no, line in enumerate(text.split("\n"), 1):
        if not line.strip():
            continue
        try:
            entry = json.loads(line)
        except ValueError as exc:
            raise IndexFileError("%s:%d: not valid JSON (%s)" % (path, no, exc))
        if not isinstance(entry, dict) or not isinstance(entry.get("run_id"), str):
            raise IndexFileError("%s:%d: not a JSON object with a run_id" % (path, no))
        out.append(entry)
    return out


def latest(env=None):
    """``{run_id: line}`` with the last line per ``run_id`` (an ordered dict,
    in order of each run's first line). Raises :class:`IndexFileError`."""
    out = collections.OrderedDict()
    for entry in read(env):
        out[entry["run_id"]] = entry
    return out
