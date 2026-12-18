"""Shared plumbing for the experiment reporter's stages (#45 freeze, #46
confirm, #47 final): where each output lives, generated sections, the
private results file and the opaque case IDs.

**Outputs.** Public, in the public repo's ``experiments/<exp>/`` and only
through ``leak.write_public``: ``FREEZE.md``, ``RESULT.md``'s generated
sections and ``results.public.json``. Private, in the private twin
(``paths.private_experiment_dir``): ``results.json`` (one key per stage,
:func:`update_private_results`) and ``PRIVATE.md`` (one generated section
per stage).

**Generated sections** (spec story 31). A Markdown file mixes generated
sections with prose a person wrote. A generated section runs from
``<!-- generated: <name> -->`` to ``<!-- /generated: <name> -->`` (each on a
line of its own); :func:`set_section` replaces what is between the two and
leaves everything else alone, so regenerating numbers never touches the
prose. A file that does not exist yet starts from :func:`result_skeleton`
(``RESULT.md``) or a bare title (``PRIVATE.md``); a section the file lacks is
added at the end.

**Opaque case IDs.** Public outputs name cases only as ``C01``, ``C02``, ...:
the frozen cases in sorted order (the order ``rig run-arm`` picks them in,
:func:`opaque_ids`), so the mapping is fixed once FREEZE.md is locked and
every stage uses the same one. The mapping itself is private.

Not a RUNNER_FILES module: the run path never imports it.
"""

import json
import os
import re
import subprocess
from fractions import Fraction
from pathlib import Path

from rig import experiment, paths

RESULT = "RESULT.md"
RESULTS_PUBLIC = "results.public.json"
RESULTS_SCHEMA = 1
RESULT_HUMAN_SECTIONS = ("Interpretation", "Next step", "Merge line", "Kept-addition tag")


class ReportError(Exception):
    """The stage must not produce its outputs: printed to stderr, exit 1."""


def opaque_ids(case_ids):
    """``{case_id: "C01", ...}``: the cases in sorted order."""
    return {cid: "C%02d" % i for i, cid in enumerate(sorted(case_ids), 1)}


def public_file(repo, name, filename):
    """``experiments/<name>/<filename>`` in the public repo working copy."""
    return paths.public_experiments_dir(repo) / name / filename


# -- numbers -----------------------------------------------------------------------------

def points(x, sign=False):
    """A 0-1 fraction as points (one decimal); with ``sign``, a ``+`` on a positive one."""
    return ("%+.1f" if sign and x != 0 else "%.1f") % (100 * x)


def p_text(p, alpha=None, fixed=False):
    """A p-value as text: 4 significant digits (``fixed``: 4 decimals), with
    more digits if that would put it on the other side of ``alpha``
    (``rule.ALPHA`` by default): 0.049995 is "0.049995", never "0.05"."""
    from rig import rule
    alpha = Fraction(str(rule.ALPHA if alpha is None else alpha))
    below = Fraction(p) < alpha
    for digits in range(4, 20):
        text = ("%.*f" if fixed else "%.*g") % (digits, p)
        if (Fraction(text) < alpha) == below:
            return text
    return repr(float(p))


# -- generated sections ----------------------------------------------------------------

def begin_marker(section):
    return "<!-- generated: %s -->" % section


def end_marker(section):
    return "<!-- /generated: %s -->" % section


def _fenced(lines):
    """Indices of ``lines`` inside a fenced code block (fence lines included);
    an unclosed fence runs to the end, as in CommonMark."""
    out, fence = set(), None
    for i, line in enumerate(lines):
        s = line.rstrip("\r")
        stripped = s.lstrip(" ")
        indent = len(s) - len(stripped)
        if fence is None:
            m = re.match(r"(`{3,}|~{3,})", stripped) if indent <= 3 else None
            if m and not (m.group(1)[0] == "`" and "`" in stripped[len(m.group(1)):]):
                fence = m.group(1)
                out.add(i)
        else:
            out.add(i)
            if (indent <= 3 and stripped.startswith(fence[0] * len(fence))
                    and not stripped.rstrip().strip(fence[0])):
                fence = None
    return out


def set_section(text, section, body):
    """``text`` with generated section ``section`` holding ``body``; added at the
    end if absent. Raises ReportError if its markers are not one clean pair,
    or if one is inside a fenced code block (a person quoting it). A CRLF
    file keeps CRLF; everything outside the markers is kept byte for byte."""
    begin, end = begin_marker(section), end_marker(section)
    lines = text.split("\n")
    starts = [i for i, l in enumerate(lines) if l.strip() == begin]
    ends = [i for i, l in enumerate(lines) if l.strip() == end]
    cr = "\r" if "\r\n" in text else ""
    block = [l + cr for l in [begin] + body.strip("\n").split("\n") + [end]]
    fenced = _fenced(lines)
    if any(i in fenced for i in starts + ends):
        raise ReportError("the generated section %r has a %s or %s marker inside a code block: "
                          "fix the file by hand (a quoted marker would be overwritten)"
                          % (section, begin, end))
    if not starts and not ends:
        out = text.rstrip("\n")
        if cr:
            out = out.rstrip("\r\n")
        nl = cr + "\n"
        return (out + nl + nl if out else "") + "\n".join(block) + "\n"
    if len(starts) != 1 or len(ends) != 1 or ends[0] < starts[0]:
        raise ReportError("the generated section %r is malformed (its %s ... %s markers must "
                          "appear once each, in that order): fix the file by hand"
                          % (section, begin, end))
    if not lines[ends[0]].endswith("\r") and ends[0] == len(lines) - 1:
        block[-1] = block[-1].rstrip("\r")  # the file ended on the marker, without a newline
    return "\n".join(lines[:starts[0]] + block + lines[ends[0] + 1:])


def get_section(text, section):
    """The body of generated section ``section``, or None."""
    m = re.search(r"^%s\n(.*?)^%s$" % (re.escape(begin_marker(section)),
                                       re.escape(end_marker(section))), text, re.S | re.M)
    return m.group(1) if m else None


def result_skeleton(name):
    """A new RESULT.md: title, then the human-written sections, empty."""
    parts = ["# RESULT: %s" % name, "",
             "Generated sections are rewritten by `scripts/experiment_report.py`; "
             "everything outside them is written by hand and never touched.", ""]
    for title in RESULT_HUMAN_SECTIONS:
        parts += ["## %s" % title, "", "_To be written._", ""]
    return "\n".join(parts)


def read_text(path):
    """``path``'s text as it is on disk (CRLF line endings kept), or None."""
    try:
        with open(str(path), encoding="utf-8", newline="") as fh:
            return fh.read()
    except FileNotFoundError:
        return None
    except (OSError, UnicodeDecodeError) as exc:
        raise ReportError("cannot read %s: %s" % (path, exc))


def check_public(texts, forbidden):
    """Raise ``leak.LeakError`` if any ``{path: text}`` would be refused, so a
    stage checks every public file before it writes any."""
    from rig import leak
    violations = []
    for path, text in texts.items():
        for v in leak.check_text(text, forbidden, leak.is_json_path(path)):
            v = dict(v, location="%s: %s" % (Path(path).name, v["location"]))
            violations.append(v)
    if violations:
        raise leak.LeakError(violations)


# -- private files ---------------------------------------------------------------------

def atomic_write(path, text):
    """Write ``text`` to ``path`` (a private file) atomically."""
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(".%s.%d.tmp" % (path.name, os.getpid()))
    try:
        with open(str(tmp), "w", encoding="utf-8", newline="") as fh:
            fh.write(text)
            fh.flush()
            os.fsync(fh.fileno())
        os.replace(str(tmp), str(path))
    finally:
        if tmp.exists():
            tmp.unlink()
    return path


def load_private_results(name, env=None):
    """The private ``results.json`` (an empty one if there is none)."""
    path = paths.private_results_file(name, env)
    text = read_text(path)
    if text is None:
        return {"schema": RESULTS_SCHEMA, "experiment": name}
    try:
        data = json.loads(text)
    except ValueError as exc:
        raise ReportError("%s is not valid JSON: %s" % (path, exc))
    if not isinstance(data, dict) or data.get("experiment") != name:
        raise ReportError("%s is not experiment %s's results" % (path, name))
    return data


def update_private_results(name, stage, data, env=None):
    """``results.json`` with ``stage``'s key replaced by ``data`` (other stages kept)."""
    results = load_private_results(name, env)
    results[stage] = data
    return atomic_write(paths.private_results_file(name, env),
                        json.dumps(results, indent=2, sort_keys=True) + "\n")


def private_report_text(name, section, body, env=None):
    """``PRIVATE.md``'s new text with ``section`` set to ``body``."""
    text = read_text(paths.private_report_file(name, env))
    if text is None:
        text = "# PRIVATE: %s\n\nPrivate detail; never published.\n" % name
    return set_section(text, section, body)


# -- the public repo -------------------------------------------------------------------

def _git(repo, *args, env=None):
    res = subprocess.run(["git"] + list(args), cwd=str(repo), capture_output=True, text=True,
                         stdin=subprocess.DEVNULL, env=None if env is None else dict(env))
    return res.returncode, res.stdout.strip(), res.stderr.strip()


def public_repo(repo=None, env=None):
    """The public repo's root (``repo`` or the current folder's repo)."""
    code, root, _ = _git(os.getcwd() if repo is None else str(repo),
                         "rev-parse", "--show-toplevel", env=env)
    if code != 0:
        raise ReportError("not inside a git repository: run the reporter in the public repo or "
                          "pass --repo")
    return Path(root)


def require_experiment_branch(repo, name, env=None):
    """Refuse unless the working copy has experiment ``name``'s branch checked
    out (the public files are committed there). Returns the branch."""
    branch = experiment.expected_branch(name)
    code, head, _ = _git(repo, "symbolic-ref", "-q", "--short", "HEAD", env=env)
    if code != 0 or head != branch:
        raise ReportError("check out %s first: experiment %s's files are committed there "
                          "(the repo is on %s)" % (branch, name,
                                                   head if code == 0 else "a detached HEAD"))
    return branch


def branch_commit(repo, branch, env=None):
    code, sha, err = _git(repo, "rev-parse", "--verify", "-q", "refs/heads/%s^{commit}" % branch,
                          env=env)
    if code != 0:
        raise ReportError("no local branch %s: %s" % (branch, err))
    return sha
