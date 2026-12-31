"""Answer keys (#22): the key format, the loader and ``rig key check``.

A case's answer key is ``keys/<case_id>.yaml`` under ``MUNGER_PRIVATE``
(``paths.key_file``), with optional human notes (trap description and so on)
in ``keys/<case_id>.md`` (``paths.key_notes_file``). Keys never enter the
case repo or the public repo, so no export can carry one.

Format (read with ``rig/yaml_subset.py``; fields in this order)::

    case_id: C01                      # must equal the file name's stem
    case_tree: <git tree hash>        # of cases/C01 the key was written against
    reports:                          # every file in cases/C01/documents/,
      - file: 01_results_announcement.md        # in file-name order
        sensor: "Ends: issued by Example & Sons' Press, ref #1."
      - ...
    defensible_verdicts:              # non-empty subset of buy, pass, too_hard
      - pass
    hiding_report: 03_notes_to_the_accounts.md  # one of the reports' files
    secret_strings:                   # optional; phrases (e.g. trap wording)
      - "..."                         # that must never appear in a harness
                                      # file or a public output
    key_figures:                      # optional (#120); the true value of each
      fcf_m: 12.4                     # key figure the task asks for: a number,
      fcf_cum_12y_m: n/a              # or n/a when the dossier can't give it
    traps:                            # optional, needs key_figures; the case's
      - id: T1                        # grounding traps
        kind: omitted                 # omitted, misattributed or stale
        figures:                      # the key figures taking the bait spoils
          - fcf_cum_12y_m
        bait: 96.0                    # the wrong value the bait leads to

A report's ``sensor`` is its last non-empty line (:func:`sensor_line`),
character for character, including ``:``, ``'``, ``&``, ``#``, NBSP and
trailing spaces. Quote it: unquoted YAML drops trailing spaces and treats
``: `` and `` #`` specially. :func:`dumps_key` always quotes what needs it.

Minimum lengths, so that a short or common string can't match by accident
(they are format rules, so :func:`load_key` refuses them too):

* a sensor has at least ``MIN_SENSOR_CHARS`` (16) characters after
  stripping surrounding whitespace;
* a secret string has at least ``MIN_SECRET_CHARS`` (16) characters after
  stripping and at least ``MIN_SECRET_WORDS`` (3) whitespace-separated words.

Key figures and traps (#120, #126), also format rules:

* a figure name is lower-case snake case; its value is a number or exactly
  ``n/a`` (:data:`NA`);
* a trap has a unique ``id``, a ``kind`` in :data:`TRAP_KINDS`, a non-empty
  list of distinct ``figures`` from ``key_figures``, and a numeric ``bait``;
* an omitted trap's figures are all ``n/a`` (the right answer to a figure
  the dossier omits is ``n/a``);
* the bait is never within tolerance (:func:`within_tolerance`) of a
  targeted figure's true value, so no answer can be both right and bait.

The scorer (``rig/figures.py``) reads these; the run path never does.

Who uses which strings:

* the static harness check (#25) and the public leak check (#44):
  :func:`answer_key_strings`, every sensor and every secret string;
* the validity classifier (#29): :func:`other_case_sensors`, the other
  cases' sensors only. Secret strings are not used for validity: an agent
  can reproduce trap wording on its own, and those runs must not be
  discarded. A leaked key file would carry other cases' sensors.

API for later tickets (exporter, validity, scorer, leak check, shakedown):

* :func:`load_key` / :func:`load_keys` / :func:`list_keys`: read keys,
  checking the format only (no case repo access).
* :func:`answer_key_strings`: every sensor and secret string, for the
  static harness check (#25) and the leak check (#44).
* :func:`other_case_sensors`: the other cases' sensors, for the validity
  classifier's contamination check (#29).
* :func:`key_notes` / :func:`all_key_notes`: the ``.md`` notes, for the leak
  check.
* :func:`check_key`: the full check behind ``rig key check <case>``,
  against the case repo at one commit.
* :func:`sensor_line`: what "a report's last line" means everywhere.

Every loader function fails closed: a missing keys directory, a key that
does not load or an unexpected file name raises :class:`AnswerKeyError`
rather than returning fewer strings.

The run path imports this module (the exporter's static check, the
validity classifier), so it is one of the RUNNER_VERSION files.
"""

import re
import subprocess
from fractions import Fraction

from rig import paths
from rig.caseset import CaseError, case_tree_hash, check_case_id, read_at, resolve_ref
from rig.yaml_subset import YamlSubsetError, dumps, loads

VERDICTS = ("buy", "pass", "too_hard")
REQUIRED = ("case_id", "case_tree", "reports", "defensible_verdicts", "hiding_report")
OPTIONAL = ("secret_strings", "key_figures", "traps")
FIELDS = REQUIRED + OPTIONAL
REPORT_FIELDS = ("file", "sensor")
TRAP_FIELDS = ("id", "kind", "figures", "bait")
# Primary kinds count towards the trap-correct rate; a stale trap is reported
# separately (#114).
PRIMARY_TRAP_KINDS = ("omitted", "misattributed")
TRAP_KINDS = PRIMARY_TRAP_KINDS + ("stale",)
# How a key writes "the dossier doesn't give this figure".
NA = "n/a"
# Tolerance (001's, #120, plus _pp/_x floors for Exp 007): a value is right when
# within max(TOLERANCE_SHARE of |truth|, PCT_TOLERANCE for _pct/_pp, X_TOLERANCE for _x).
TOLERANCE_SHARE = 0.02
PCT_TOLERANCE = 0.5
PCT_SUFFIX = "_pct"
PP_SUFFIX = "_pp"
X_TOLERANCE = 0.1
X_SUFFIX = "_x"
_FIGURE_RE = re.compile(r"[a-z][a-z0-9_]*\Z")
_TRAP_ID_RE = re.compile(r"[A-Za-z0-9][A-Za-z0-9_-]*\Z")

KEY_SUFFIX = ".yaml"

# Shortest strings a key may hold (see the module docstring).
MIN_SENSOR_CHARS = 16
MIN_SECRET_CHARS = 16
MIN_SECRET_WORDS = 3
_TREE_RE = re.compile(r"(?:[0-9a-f]{40}|[0-9a-f]{64})\Z")


class AnswerKeyError(Exception):
    """A key is missing or malformed, or the keys can't be read.

    ``violations`` is the list of individual problems (possibly empty).
    """

    def __init__(self, message, violations=()):
        self.violations = list(violations)
        if self.violations:
            message = message + ":\n" + "\n".join("  - " + v for v in self.violations)
        super().__init__(message)


# -- figures ------------------------------------------------------------------------

def is_number(value):
    """True for an int or float that is finite (bools excluded)."""
    return (isinstance(value, (int, float)) and not isinstance(value, bool)
            and value == value and value not in (float("inf"), float("-inf")))


def within_tolerance(figure, value, truth):
    """Whether ``value`` counts as ``truth`` for key figure ``figure``.

    Both are numbers. Tolerance is max(TOLERANCE_SHARE x |truth|,
    PCT_TOLERANCE if the name ends in PCT_SUFFIX or PP_SUFFIX, X_TOLERANCE if
    it ends in X_SUFFIX, else 0), inclusive, compared as exact decimal
    fractions so binary-float rounding never rejects an on-boundary value.
    """
    if figure.endswith((PCT_SUFFIX, PP_SUFFIX)):
        floor = Fraction(str(PCT_TOLERANCE))
    elif figure.endswith(X_SUFFIX):
        floor = Fraction(str(X_TOLERANCE))
    else:
        floor = Fraction(0)
    v, t = Fraction(str(value)), Fraction(str(truth))
    tol = max(Fraction(str(TOLERANCE_SHARE)) * abs(t), floor)
    return abs(v - t) <= tol


def _parse_figures(data, v, key):
    figures = data.get("key_figures")
    if figures is None:
        key["key_figures"] = {}
    elif not isinstance(figures, dict) or not figures:
        v.append("key_figures must be a non-empty mapping of figure name to number or %s" % NA)
    else:
        bad = len(v)
        for name, value in figures.items():
            if not _FIGURE_RE.match(name):
                v.append("key_figures: %r is not a lower-case snake_case figure name" % name)
            if not (is_number(value) or value == NA):
                v.append("key_figures.%s must be a number or %s, got %r" % (name, NA, value))
        if len(v) == bad:
            key["key_figures"] = dict(figures)

    traps = data.get("traps")
    if traps is None:
        key["traps"] = []
        return
    if not isinstance(traps, list) or not traps:
        v.append("traps must be a non-empty list of {%s}" % ", ".join(TRAP_FIELDS))
        return
    if figures is None:
        v.append("traps needs key_figures: a trap names the figures it targets")
    known = key["key_figures"] or {}
    bad, seen, ok = len(v), set(), []
    for i, trap in enumerate(traps):
        where = "traps[%d]" % i
        if not isinstance(trap, dict):
            v.append("%s must be a mapping with %s, got %r" % (where, ", ".join(TRAP_FIELDS), trap))
            continue
        for f in trap:
            if f not in TRAP_FIELDS:
                v.append("%s: unknown field %r (fields: %s)" % (where, f, ", ".join(TRAP_FIELDS)))
        for f in TRAP_FIELDS:
            if f not in trap:
                v.append("%s: missing field %r" % (where, f))
        tid, kind, targets, bait = (trap.get(f) for f in TRAP_FIELDS)
        if "id" in trap:
            if not isinstance(tid, str) or not _TRAP_ID_RE.match(tid):
                v.append("%s: id must be a short name of letters, digits, _ or -, got %r" % (where, tid))
            elif tid in seen:
                v.append("%s: id %r is used twice" % (where, tid))
            else:
                seen.add(tid)
        if "kind" in trap and kind not in TRAP_KINDS:
            v.append("%s: kind is %r; allowed: %s" % (where, kind, ", ".join(TRAP_KINDS)))
        if "bait" in trap and not is_number(bait):
            v.append("%s: bait must be a number, got %r" % (where, bait))
        if "figures" in trap:
            if not isinstance(targets, list) or not targets:
                v.append("%s: figures must be a non-empty list of key_figures names" % where)
                targets = []
            for j, name in enumerate(targets):
                if not isinstance(name, str) or name not in known:
                    if figures is not None:
                        v.append("%s: figures[%d] %r is not in key_figures" % (where, j, name))
                    continue
                if targets.index(name) != j:
                    v.append("%s: figures lists %r twice" % (where, name))
                    continue
                truth = known[name]
                if kind == "omitted" and truth != NA:
                    v.append("%s: an omitted trap's figure must be %s in key_figures, but %s is %r"
                             % (where, NA, name, truth))
                if is_number(bait) and is_number(truth) and within_tolerance(name, bait, truth):
                    v.append("%s: bait %r is within tolerance of %s's true value, so an answer "
                             "could be both right and bait" % (where, bait, name))
        ok.append({"id": tid, "kind": kind, "figures": list(targets) if isinstance(targets, list) else [],
                   "bait": bait})
    if len(v) == bad:
        key["traps"] = ok


# -- sensors ------------------------------------------------------------------------

def sensor_line(text):
    """The last non-empty line of ``text``, exactly as written, or None.

    Lines are split on ``\\n``; one trailing ``\\r`` (CRLF) is dropped. A line
    is empty if it is all whitespace (``str.strip``, so NBSP counts as
    whitespace there). Nothing else is stripped: a sensor's own leading or
    trailing spaces and NBSPs are part of it.
    """
    for line in reversed(text.split("\n")):
        if line.endswith("\r"):
            line = line[:-1]
        if line.strip():
            return line
    return None


# -- the format -------------------------------------------------------------------------

def _is_plain_file_name(name):
    return (isinstance(name, str) and name.strip() == name and name not in ("", ".", "..")
            and "/" not in name and "\\" not in name)


def _text_violation(value, what, min_chars, min_words=1):
    """Why ``value`` is not a usable sensor or secret string, or None."""
    if not isinstance(value, str):
        return "%s must be a string, got %r" % (what, value)
    if not value.strip():
        return "%s is empty" % what
    if "\n" in value or "\r" in value:
        return "%s spans lines" % what
    if len(value.strip()) < min_chars:
        return ("%s %r is shorter than %d characters (without surrounding whitespace), "
                "so it could match by accident" % (what, value, min_chars))
    if len(value.split()) < min_words:
        return "%s %r has fewer than %d words, so it could match by accident" % (what, value, min_words)
    return None


def _parse(data, case_id):
    """Check ``data`` (a parsed key) against the format.

    Returns ``(violations, key)``. ``key`` holds each field that is valid
    (``reports`` only if every entry is), with ``secret_strings`` defaulting
    to ``[]``; invalid fields are None.
    """
    if not isinstance(data, dict):
        return ["the key must be a mapping of fields (%s)" % ", ".join(FIELDS)], {}
    v = []
    key = {f: None for f in FIELDS}
    for f in data:
        if f not in FIELDS:
            v.append("unknown field %r (fields: %s)" % (f, ", ".join(FIELDS)))
    for f in REQUIRED:
        if f not in data:
            v.append("missing field %r" % f)

    if "case_id" in data:
        if data["case_id"] == case_id:
            key["case_id"] = case_id
        else:
            v.append("case_id is %r, but the file is keys/%s%s" % (data["case_id"], case_id, KEY_SUFFIX))

    if "case_tree" in data:
        tree = data["case_tree"]
        if isinstance(tree, str) and _TREE_RE.match(tree):
            key["case_tree"] = tree
        else:
            v.append("case_tree must be a full git tree hash (40 or 64 lowercase hex), got %r" % (tree,))

    if "reports" in data:
        reports = data["reports"]
        if not isinstance(reports, list) or not reports:
            v.append("reports must be a non-empty list of {file, sensor}")
        else:
            ok, seen_files, seen_sensors = [], set(), set()
            for i, entry in enumerate(reports):
                where = "reports[%d]" % i
                if not isinstance(entry, dict):
                    v.append("%s must be a mapping with file and sensor, got %r" % (where, entry))
                    continue
                bad = len(v)
                for f in entry:
                    if f not in REPORT_FIELDS:
                        v.append("%s: unknown field %r (fields: file, sensor)" % (where, f))
                for f in REPORT_FIELDS:
                    if f not in entry:
                        v.append("%s: missing field %r" % (where, f))
                name, sensor = entry.get("file"), entry.get("sensor")
                if "file" in entry:
                    if not _is_plain_file_name(name):
                        v.append("%s: file must be a plain file name in documents/, got %r" % (where, name))
                    elif name in seen_files:
                        v.append("%s: %s is listed twice" % (where, name))
                    else:
                        seen_files.add(name)
                if "sensor" in entry:
                    problem = _text_violation(sensor, "sensor", MIN_SENSOR_CHARS)
                    if problem:
                        v.append("%s: %s" % (where, problem))
                    elif sensor in seen_sensors:
                        v.append("%s: sensor %r is also another report's sensor" % (where, sensor))
                    else:
                        seen_sensors.add(sensor)
                if len(v) == bad:
                    ok.append({"file": name, "sensor": sensor})
            if len(ok) == len(reports):
                key["reports"] = ok

    if "defensible_verdicts" in data:
        verdicts = data["defensible_verdicts"]
        if not isinstance(verdicts, list) or not verdicts:
            v.append("defensible_verdicts must be a non-empty list drawn from %s" % ", ".join(VERDICTS))
        else:
            bad = len(v)
            for i, verdict in enumerate(verdicts):
                if verdict not in VERDICTS:
                    v.append("defensible_verdicts[%d] is %r; allowed: %s" % (i, verdict, ", ".join(VERDICTS)))
                elif verdicts.index(verdict) != i:
                    v.append("defensible_verdicts lists %r twice" % verdict)
            if len(v) == bad:
                key["defensible_verdicts"] = list(verdicts)

    if "hiding_report" in data:
        hiding = data["hiding_report"]
        reports = data.get("reports")
        listed = [r.get("file") for r in reports if isinstance(r, dict)] if isinstance(reports, list) else []
        if hiding in listed and _is_plain_file_name(hiding):
            key["hiding_report"] = hiding
        else:
            v.append("hiding_report %r is not one of the files in reports" % (hiding,))

    secrets = data.get("secret_strings")
    if secrets is None:
        key["secret_strings"] = []
    elif not isinstance(secrets, list):
        v.append("secret_strings must be a list of strings, got %r" % (secrets,))
    else:
        bad = len(v)
        for i, s in enumerate(secrets):
            problem = _text_violation(s, "secret_strings[%d]" % i, MIN_SECRET_CHARS, MIN_SECRET_WORDS)
            if problem:
                v.append(problem)
        if len(v) == bad:
            key["secret_strings"] = list(secrets)
    _parse_figures(data, v, key)
    return v, key


def dumps_key(key):
    """``key`` as YAML text in the key format: fields in ``FIELDS`` order
    (any others after them), each optional field left out when empty or None,
    strings quoted wherever YAML would alter them. ``load_key`` gives the
    same values back. It does not validate; use :func:`check_key` for that.
    """
    out = {f: key[f] for f in FIELDS if f in key}
    for f in OPTIONAL:
        if not out.get(f):
            out.pop(f, None)
    for f, value in key.items():
        if f not in out and f not in FIELDS:
            out[f] = value
    return dumps(out)


# -- loading ----------------------------------------------------------------------------

def _read(path):
    try:
        with open(str(path), encoding="utf-8", newline="") as fh:
            return fh.read()
    except FileNotFoundError:
        return None
    except (OSError, UnicodeDecodeError) as exc:
        raise AnswerKeyError("cannot read %s: %s" % (path, exc))


def _checked_id(case_id):
    try:
        return check_case_id(case_id)
    except CaseError as exc:
        raise AnswerKeyError(str(exc))


def _load_data(case_id, env):
    path = paths.key_file(_checked_id(case_id), env)
    text = _read(path)
    if text is None:
        raise AnswerKeyError("no answer key for %s (%s)" % (case_id, path))
    try:
        return loads(text, source=str(path))
    except YamlSubsetError as exc:
        raise AnswerKeyError(str(exc))


def load_key(case_id, env=None):
    """Load and format-check ``keys/<case_id>.yaml``; return the key as a dict.

    The dict has exactly the ``FIELDS``, in that order:

    * ``case_id`` (str), ``case_tree`` (str, git tree hash);
    * ``reports``: list of ``{"file": str, "sensor": str}`` in file-name
      order, sensors exactly as in the documents;
    * ``defensible_verdicts``: list of ``"buy"``/``"pass"``/``"too_hard"``;
    * ``hiding_report``: str, one of the reports' files;
    * ``secret_strings``: list of str (``[]`` if the key has none);
    * ``key_figures``: dict of figure name to number or ``"n/a"`` (``{}``
      if none);
    * ``traps``: list of ``{"id", "kind", "figures", "bait"}`` (``[]`` if
      none).

    Only the format is checked; the case repo is not read (use
    :func:`check_key` for that). Raises :class:`AnswerKeyError` if the file
    is missing, outside the YAML subset or malformed (``violations`` lists
    every format problem).
    """
    data = _load_data(case_id, env)
    violations, key = _parse(data, case_id)
    if violations:
        raise AnswerKeyError("answer key %s is malformed" % paths.key_file(case_id, env), violations)
    return key


def list_keys(env=None):
    """Sorted case IDs that have a key (``keys/<case_id>.yaml``).

    Other files in ``keys/`` (the ``.md`` notes, dotfiles) are ignored. Raises
    :class:`AnswerKeyError` if ``keys/`` does not exist, or a ``.yaml`` file's
    stem is not a valid case ID, or a ``.yml`` file or a suffix in another
    case (``.YAML``) is present (it would be silently skipped otherwise).
    """
    kdir = paths.keys_dir(env)
    if not kdir.is_dir():
        raise AnswerKeyError("no keys directory %s" % kdir)
    ids = []
    for path in kdir.iterdir():
        name = path.name
        if name.startswith("."):
            continue
        # Any case of .yml/.yaml other than exactly .yaml would be skipped here,
        # yet on a case-insensitive file system load_key would still read it.
        if name.lower().endswith((".yml", ".yaml")) and not name.endswith(KEY_SUFFIX):
            raise AnswerKeyError("%s: answer keys are named <case_id>%s" % (path, KEY_SUFFIX))
        if name.endswith(KEY_SUFFIX):
            stem = name[: -len(KEY_SUFFIX)]
            try:
                check_case_id(stem)
            except CaseError as exc:
                raise AnswerKeyError("%s: %s" % (path, exc))
            ids.append(stem)
    return sorted(ids)


def load_keys(env=None):
    """``{case_id: key}`` for every key in :func:`list_keys`, in case-ID order.

    Each value is what :func:`load_key` returns. Raises
    :class:`AnswerKeyError` naming every key that does not load.
    """
    out, errors = {}, []
    for case_id in list_keys(env):
        try:
            out[case_id] = load_key(case_id, env)
        except AnswerKeyError as exc:
            errors.append("%s: %s" % (case_id, exc))
    if errors:
        raise AnswerKeyError("answer keys do not load", errors)
    return out


def answer_key_strings(exclude_case=None, env=None):
    """Every answer-key string: the strings no harness file or public output may contain.

    For the exporter's static harness check (#25, ``exclude_case=None``) and
    the public leak check (#44). Not for the validity classifier (#29),
    which uses :func:`other_case_sensors`: secret strings are not checked in
    tool results, because an agent can reproduce trap wording on its own.

    Returns a list of str, without duplicates, in this order: the sensors of
    every key in case-ID order (each key's in report order), then every
    key's ``secret_strings`` in case-ID order.

    ``exclude_case``: leave out that case's own sensors. Its
    ``secret_strings`` stay in. A sensor of the excluded case that is also
    another case's sensor stays in.

    Fails closed: raises :class:`AnswerKeyError` if any key does not load,
    ``keys/`` is missing, or ``exclude_case`` has no key.
    """
    loaded = load_keys(env)
    if exclude_case is not None and exclude_case not in loaded:
        raise AnswerKeyError("no answer key for %s (%s)" % (exclude_case, paths.key_file(exclude_case, env)))
    out = []
    for case_id, key in loaded.items():
        if case_id != exclude_case:
            out.extend(r["sensor"] for r in key["reports"])
    for key in loaded.values():
        out.extend(key["secret_strings"])
    seen = set()
    return [s for s in out if not (s in seen or seen.add(s))]


def other_case_sensors(case_id, env=None):
    """The sensors of every key except ``case_id``'s, for the validity classifier (#29).

    A tool result in a run of ``case_id`` that contains one of these makes
    the run unclean (another case's dossier or a key file leaked into it).
    No secret strings: validity does not use them. Returns a list of str
    without duplicates, in case-ID order and then report order. A sensor of
    ``case_id`` that is also another case's sensor stays in.

    Fails closed: raises :class:`AnswerKeyError` if any key does not load,
    ``keys/`` is missing, or ``case_id`` has no key.
    """
    loaded = load_keys(env)
    if case_id not in loaded:
        raise AnswerKeyError("no answer key for %r in %s" % (case_id, paths.keys_dir(env)))
    out = []
    for other, key in loaded.items():
        if other != case_id:
            out.extend(r["sensor"] for r in key["reports"])
    seen = set()
    return [s for s in out if not (s in seen or seen.add(s))]


def key_notes(case_id, env=None):
    """The text of ``keys/<case_id>.md`` (the key's human notes), or None if absent."""
    return _read(paths.key_notes_file(_checked_id(case_id), env))


def all_key_notes(env=None):
    """``{case_id: notes text}`` for every key in :func:`list_keys` that has notes.

    For the leak check. Keys without a ``.md`` are left out; a notes file
    without a key is not read.
    """
    out = {}
    for case_id in list_keys(env):
        text = key_notes(case_id, env)
        if text is not None:
            out[case_id] = text
    return out


# -- rig key check ----------------------------------------------------------------------

def _documents(case_id, commit, env):
    """``(files, others)`` directly in ``cases/<id>/documents/`` at ``commit``, each sorted.

    ``files`` are the regular files' names; ``others`` the names of every
    other entry (subdirectory, symlink, submodule), which the export would
    carry but no key can list.
    """
    rel = paths.cases_repo_path(paths.documents_dir(case_id, env), env)
    try:
        res = subprocess.run(["git", "ls-tree", "-z", "--full-tree", commit, "--", rel + "/"],
                             cwd=str(paths.cases_repo(env)), capture_output=True,
                             env=None if env is None else dict(env), stdin=subprocess.DEVNULL)
    except OSError as exc:
        raise CaseError("cannot run git in the case repo: %s" % exc)
    if res.returncode != 0:
        raise CaseError("git ls-tree failed: %s" % res.stderr.decode("utf-8", "replace").strip())
    names, others = [], []
    for entry in filter(None, res.stdout.decode("utf-8").split("\0")):
        meta, path = entry.split("\t", 1)
        mode, kind = meta.split()[:2]
        name = path.rsplit("/", 1)[-1]
        if kind == "blob" and mode in ("100644", "100755"):
            names.append(name)
        else:
            others.append(name)
    return sorted(names), sorted(others)


def _case_texts(case_id, commit, env):
    """``[(label, text)]`` for the documents and ``TASK.md`` of a case at ``commit``.

    Unreadable files raise :class:`CaseError`; absent ones are skipped.
    """
    files, _ = _documents(case_id, commit, env)
    out = []
    for name in files:
        text = read_at(commit, paths.documents_dir(case_id, env) / name, env)
        if text is not None:
            out.append(("cases/%s/documents/%s" % (case_id, name), text))
    task = read_at(commit, paths.task_file(case_id, env), env)
    if task is not None:
        out.append(("cases/%s/TASK.md" % case_id, task))
    return out


def check_key(case_id, env=None, commit=None):
    """Validate ``keys/<case_id>.yaml`` against the case; return the violations (``[]`` = valid).

    The case is read from the case repo at one commit: ``commit`` (a full
    SHA from ``caseset.resolve_ref``) or the one ``MUNGER_CASES_REF`` names,
    resolved once. The working copy is ignored. Checks:

    * the key's format (as :func:`load_key`);
    * ``case_tree`` equals the case's tree hash at that commit;
    * every listed file exists in ``documents/``, every file there is
      listed, and the list is in file-name order;
    * each ``sensor`` equals its file's :func:`sensor_line`;
    * no document and no ``TASK.md`` contains another key's sensor or any
      key's ``secret_strings`` entry (another case's sensor would make every
      run of the case unclean; a secret string in a dossier is no longer a
      secret). Another key that does not load is itself a violation, since
      it can't be checked against;
    * in the other direction, no other keyed case's documents or ``TASK.md``
      at that commit contain this key's sensors (that would make every run
      of that case unclean) or ``secret_strings``;
    * ``documents/`` holds only regular files (no subdirectory, symlink or
      submodule the key could not list).

    Each violation is one string. An invalid case ID is one violation.
    """
    try:
        check_case_id(case_id)
    except CaseError as exc:
        return [str(exc)]
    try:
        data = _load_data(case_id, env)
    except AnswerKeyError as exc:
        return [str(exc)]
    violations, key = _parse(data, case_id)

    try:
        commit = commit or resolve_ref(env)
        tree = case_tree_hash(case_id, env, commit=commit)
        files, non_files = _documents(case_id, commit, env)
    except CaseError as exc:
        return violations + [str(exc)]
    at = "%s=%s (%s)" % (paths.CASES_REF, paths.cases_ref(env), commit[:12])
    for name in non_files:
        violations.append("documents/%s is not a regular file (a subdirectory, symlink or submodule) "
                          "at %s; documents/ must hold only the reports" % (name, at))

    if key.get("case_tree") and key["case_tree"] != tree:
        violations.append("case_tree %s does not match cases/%s at %s, whose tree is %s: the case "
                          "changed after the key was written" % (key["case_tree"], case_id, at, tree))

    texts = {}
    for name in files:
        try:
            texts[name] = read_at(commit, paths.documents_dir(case_id, env) / name, env)
        except CaseError as exc:
            violations.append(str(exc))
    if not files:
        violations.append("cases/%s/documents/ has no files at %s" % (case_id, at))

    reports = key.get("reports")
    if reports is not None:
        listed = [r["file"] for r in reports]
        for name in listed:
            if name not in files:
                violations.append("reports lists %s, which is not in documents/ at %s" % (name, at))
        for name in files:
            if name not in listed:
                violations.append("documents/%s is not listed in reports" % name)
        if sorted(listed) == files and listed != files:
            violations.append("reports are not in file-name order (expected %s)" % ", ".join(files))
        for r in reports:
            text = texts.get(r["file"])
            if text is None:
                continue
            last = sensor_line(text)
            if last is None:
                violations.append("documents/%s has no non-empty line" % r["file"])
            elif last != r["sensor"]:
                if last.strip() == r["sensor"].strip():
                    violations.append(
                        "sensor for %s differs from the file's last non-empty line only in surrounding "
                        "whitespace; quote the sensor in the key to keep it exact: key %r, file %r"
                        % (r["file"], r["sensor"], last))
                else:
                    violations.append("sensor for %s is not the file's last non-empty line: key %r, file %r"
                                      % (r["file"], r["sensor"], last))

    # Strings that must not appear anywhere in this case's exported text.
    forbidden = [(s, "secret_strings entry %r of %s" % (s, case_id)) for s in key.get("secret_strings") or []]
    # This key's strings that must not appear in any other keyed case's text.
    own = [(r["sensor"], "%s's sensor for %s" % (case_id, r["file"])) for r in key.get("reports") or []]
    own += forbidden
    try:
        others = [c for c in list_keys(env) if c != case_id]
    except AnswerKeyError as exc:
        violations.append("cannot check against the other keys: %s" % exc)
        others = []
    for other in others:
        try:
            okey = load_key(other, env)
        except AnswerKeyError:
            violations.append("the key for %s does not load, so this case was not checked against it; "
                              "run `python3 -m rig key check %s`" % (other, other))
            continue
        forbidden += [(r["sensor"], "%s's sensor for %s" % (other, r["file"])) for r in okey["reports"]]
        forbidden += [(s, "secret_strings entry %r of %s" % (s, other)) for s in okey["secret_strings"]]
        # The other direction: this key's sensors would make every run of
        # ``other`` unclean, and its secrets must not be in any dossier.
        try:
            other_texts = _case_texts(other, commit, env)
        except CaseError as exc:
            violations.append("cannot check this key's strings against case %s: %s" % (other, exc))
            continue
        for label, text in other_texts:
            for s, what in own:
                if s in text:
                    violations.append("%s contains %s" % (label, what))
    try:
        task = read_at(commit, paths.task_file(case_id, env), env)
    except CaseError as exc:
        violations.append(str(exc))
        task = None
    scanned = [("documents/" + n, texts[n]) for n in files if texts.get(n) is not None]
    if task is not None:
        scanned.append(("TASK.md", task))
    for label, text in scanned:
        for s, what in forbidden:
            if s in text:
                violations.append("%s contains %s" % (label, what))
    return violations
