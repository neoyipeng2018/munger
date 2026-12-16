"""Verdict parsing and the defensible-verdict hit (#32; #20 stories 25, 58).

An answer (``answer.md``, #7's format) opens with a YAML block::

    ---
    verdict: buy
    ---

:func:`parse_verdict` reads that block by regex (no YAML reader) and
returns one of ``buy``, ``pass``, ``too_hard``, ``missing`` or ``invalid``.
It never guesses from the prose after the block.

* ``missing``: no leading block (line 1 is not ``---``, or no closing
  ``---``), or no top-level ``verdict`` key in it. A missing file is
  ``missing`` too (:func:`read_verdict`).
* ``invalid``: a ``verdict`` key whose value is not exactly one of the
  three, or more than one ``verdict`` key.
* Other keys in the block are ignored.

Tolerated, because they don't change the YAML value: a UTF-8 BOM, CRLF line
endings, spaces or tabs at the end of any line or after ``verdict:``, a
single- or double-quoted value, and a trailing `` # comment``. Not
tolerated: upper or mixed case (``BUY`` is a different string), a block not
on line 1 (even after a blank line), an indented key, ``Verdict``, flow or
block values.

:func:`verdict_hit` compares a parsed verdict with the answer key's
``defensible_verdicts``: True or False, or None for ``missing``/``invalid``.

A RUNNER_FILES module (see rig/version.py): the validity classifier (#29,
rig/validity.py) imports it for the ``no_verdict`` flag, so any change to it
changes the runner version.
"""

import os
import re
import stat

VERDICTS = ("buy", "pass", "too_hard")
MISSING = "missing"
INVALID = "invalid"

_FENCE = re.compile(r"---[ \t]*\Z")
_KEY = re.compile(r"verdict:(?=[ \t]|\Z)(.*)\Z")
_COMMENT = re.compile(r"(?:\A|[ \t])#")  # search, then cut: a sub() backtracks quadratically
_QUOTED = re.compile(r"""(['"])(.*)\1\Z""")


def _value(raw):
    value = raw.strip(" \t")
    comment = _COMMENT.search(value)
    if comment:
        value = value[:comment.start()].rstrip(" \t")
    quoted = _QUOTED.match(value)
    if quoted:
        value = quoted.group(2)
    return value if value in VERDICTS else INVALID


def parse_verdict(text):
    """The verdict in an answer's leading YAML block (see the module docstring).

    Returns ``"buy"``, ``"pass"``, ``"too_hard"``, ``"missing"`` or
    ``"invalid"``.
    """
    if text.startswith("﻿"):
        text = text[1:]
    lines = text.replace("\r\n", "\n").split("\n")
    if not _FENCE.match(lines[0]):
        return MISSING
    for end in range(1, len(lines)):
        if _FENCE.match(lines[end]):
            break
    else:
        return MISSING
    found = [m.group(1) for m in (_KEY.match(line) for line in lines[1:end]) if m]
    if not found:
        return MISSING
    if len(found) > 1:
        return INVALID
    return _value(found[0])


def read_verdict(path):
    """:func:`parse_verdict` of the file at ``path``.

    ``missing`` if nothing is there or it is not a regular file: a
    directory, a FIFO (never opened, so it cannot block) or a symlink (not
    followed, so the score cannot depend on a file outside the run). A
    regular file that cannot be read raises :class:`OSError`: an answer that
    exists is not scored as missing.

    Bytes that are not UTF-8 are replaced rather than failing the run, so
    they only matter if they fall inside the block.
    """
    try:
        mode = os.lstat(str(path)).st_mode
    except (FileNotFoundError, NotADirectoryError):
        return MISSING
    if not stat.S_ISREG(mode):
        return MISSING
    with open(str(path), "rb") as fh:
        data = fh.read()
    return parse_verdict(data.decode("utf-8", errors="replace"))


def verdict_hit(verdict, defensible):
    """Whether ``verdict`` is in ``defensible`` (the key's ``defensible_verdicts``).

    None when the verdict is ``missing`` or ``invalid``: those are neither a
    hit nor a miss.
    """
    if verdict not in VERDICTS:
        return None
    return verdict in defensible
