"""The public leak check (#44): the guard every public write goes through.

The reporter (#45-#49) writes ``results.public.json``, ``FREEZE.md`` and the
generated sections of ``RESULT.md`` only through :func:`write_public`, which
refuses (raises :class:`LeakError`, writes nothing) if the text holds
anything private. ``python3 -m rig leak-check <draft> [--out <file>]`` is the
same check from the command line.

**What is forbidden** (loaded fresh by :func:`load_forbidden`; it fails
closed, raising :class:`LeakCheckError`, if anything it needs can't be read):

* ``sensor``: any report's sensor, from every answer key;
* ``secret_string``: any key's ``secret_strings``;
* ``report_name``: any report file name (``03_notes_to_the_accounts.md``) or
  its stem (``03_notes_to_the_accounts``), from every key and every case's
  ``documents/``;
* ``case_name``: a case ID that is not an opaque ``C01``-style ID, and each
  case's ``company`` from its ``case.yaml``;
* ``dossier_shingle``: any run of ``SHINGLE_WORDS`` (8) consecutive words of
  any report: every case directory under ``cases/`` at ``MUNGER_CASES_REF``
  (keyed or not) and every key's ``case_tree``;
* ``key_notes``: any line of any ``keys/*.md`` file (notes of a key, or a
  notes file with no key), and any 8-word shingle of one. A line counts once
  its Markdown prefix (``#``, ``-``, ``>``, ``1.``) is dropped and it has at
  least ``MIN_TEXT_CHARS`` (16) characters and ``MIN_TEXT_WORDS`` (3) words,
  the same floor as a secret string; shorter lines (``## Trap``) would match
  by accident;
* ``hook_message``: the ``message`` of every ``activity`` entry of every run
  record under ``runs/`` (what a hook told the model: a Stop hook's block
  reason, a PreToolUse deny reason, stderr on exit 2, an addition-log line's
  message), whatever its action, and any 8-word shingle of one. The whole
  message counts if it has at least 16 characters. Hooks run outside the
  sandbox and their output is not a tool result, so #29's contamination
  check never sees it; this is where it is caught. A record without an
  ``activity`` list (collection failed before it) is re-parsed from its
  transcript. Messages are capped at 4096 characters in the record
  (``telemetry.MESSAGE_LIMIT``): only that much of a longer one is checked.

**Matching.** Strings are matched ignoring case, with every run of
whitespace (NBSP and line breaks included) as one space, so a re-wrapped or
upper-cased quote is still caught. Names (``report_name``, ``case_name``)
must stand alone: no letter or digit right before or after. Shingles are
runs of ``\\w+`` words, ignoring case and punctuation. Each text is checked
as written and again with HTML entities and Markdown backslash escapes
undone (``&amp;``, ``\\_``).

**Public JSON** (a file whose name ends ``.json``) is parsed, every string
in it (keys included) is checked as above after JSON decoding, and its shape
is checked against an allowlist:

* ``json_key``: every object key must be in ``PUBLIC_JSON_KEYS``, or be a
  data key: an opaque case ID, a report position (``"1"``..``"10"``) or a
  length bucket. The reporter tickets add the keys they publish to
  ``PUBLIC_JSON_KEYS`` (with a test);
* ``verdict_set``: no ``VERDICT_SET_KEYS`` field anywhere;
* ``per_case_verdict``: inside a per-case entry (an object with a ``case``
  key, an entry of a ``cases`` list, or the value under an opaque case ID
  key) no key containing ``verdict`` and no verdict value (``buy``, ``pass``,
  ``too_hard``). Per-arm aggregates (``verdict_hit_rate``) are allowed;
* ``opaque_case``: a ``case`` value, and every key of an object under
  ``cases``/``by_case``, must match ``C01``-style ``OPAQUE_CASE_RE``;
* ``report_position``: a ``position`` (or a position data key) is an
  integer from 1 to ``MAX_POSITION`` (10);
* ``length_bucket``: a ``length_bucket`` is one of ``LENGTH_BUCKETS``;
* ``json_duplicate_key`` (a duplicate would hide a value from the parse) and
  ``json_parse`` (not JSON, or ``NaN``/``Infinity``).

**Refusals** name the rule and the location (``line N``, or a JSON path
such as ``$.cases[1].verdict``) and never the matched text. A JSON key is
named in a path only if it is a plain identifier that passed the text
checks; otherwise it is ``<key N>``.

Not a RUNNER_FILES module: it runs inside the reporter, after the runs, and
nothing on the run path imports it. It reads run records but cannot change
how a run executes.
"""

import html
import json
import os
import re
import subprocess
import sys
from pathlib import Path

from rig import caseset, keys, paths, telemetry
from rig.yaml_subset import YamlSubsetError, loads as yaml_loads

SHINGLE_WORDS = 8
MIN_TEXT_CHARS = keys.MIN_SECRET_CHARS
MIN_TEXT_WORDS = keys.MIN_SECRET_WORDS
OPAQUE_CASE_RE = re.compile(r"C\d{2,}\Z")
MAX_POSITION = 10
LENGTH_BUCKETS = ("<2k", "2-5k", "5-10k")  # report length in words (#49)

# Keys a public JSON file may use. Reporter tickets add theirs here.
PUBLIC_JSON_KEYS = frozenset({
    # identity and provenance
    "schema", "experiment", "stage", "generated_at", "case_set_version", "runner_version",
    "harness_hash", "claude_code_version", "model", "effort", "baseline_commit",
    "treatment_commit", "baseline_run_ids", "treatment_run_ids", "run_ids",
    # outcome and decision rule (#45, #47)
    "outcome", "n", "n_cases", "runs_per_case", "mean_lift", "lift", "interval",
    "interval_level", "p", "alpha", "lift_floor", "ceiling", "mean_read_coverage",
    "stopped_at_ceiling", "power", "power_target", "sigma2", "target_lift", "assumed_omega",
    "n_required", "cases_to_add", "stable_read_sha256", "improved", "worse", "flat",
    "run_to_run_variance", "between_case_variance", "regression", "regression_flags",
    "confirmed", "fisher_p",
    # per-case table (opaque IDs only) and arms
    "cases", "by_case", "case", "baseline_mean", "treatment_mean", "difference",
    "arms", "baseline", "treatment", "runs", "used", "reused", "discarded",
    # diagnostics (#49): per arm, reports only by position and length bucket
    "full_read_rate", "mean_line_share", "verdict_hit_rate", "verdict_missing",
    "verdict_invalid", "skips", "by_position", "by_length_bucket", "position",
    "length_bucket", "count", "reads", "read_rate", "skip_rate",
})
VERDICT_SET_KEYS = frozenset({"defensible_verdicts", "verdict_set", "verdicts", "hiding_report"})
CASE_MAP_KEYS = frozenset({"cases", "by_case"})

RULES = {
    "sensor": "an answer-key sensor",
    "secret_string": "an answer-key secret string",
    "report_name": "a report file name",
    "case_name": "a case ID or company name",
    "dossier_shingle": "%d consecutive words of a dossier report" % SHINGLE_WORDS,
    "key_notes": "text from an answer key's notes",
    "hook_message": "text a hook told the model in a run",
    "json_key": "a JSON key outside the public allowlist",
    "verdict_set": "a verdict-set field",
    "per_case_verdict": "a verdict in a per-case entry",
    "opaque_case": "a case not named by an opaque C01-style ID",
    "report_position": "a report not given as a position from 1 to %d" % MAX_POSITION,
    "length_bucket": "a length bucket outside %s" % ", ".join(LENGTH_BUCKETS),
    "json_duplicate_key": "a duplicate JSON key",
    "json_parse": "not valid JSON",
}

_WORD = re.compile(r"\w+")
_IDENT = re.compile(r"[A-Za-z_][A-Za-z0-9_]{0,63}\Z")
_MD_PREFIX = re.compile(r"\A\s*(?:#{1,6}|[-*+>]|\d+[.)])\s+")
_BACKSLASH = re.compile(r"\\(.)")


class LeakCheckError(Exception):
    """What the check needs could not be read: it refuses rather than check less."""


class LeakError(Exception):
    """The text holds something private. ``violations``: list of
    ``{rule, location, detail}``; none holds the matched text."""

    def __init__(self, violations):
        self.violations = list(violations)
        super().__init__("public leak check refused: " + "; ".join(
            "%s at %s" % (v["rule"], v["location"]) for v in self.violations))


# -- normalising ------------------------------------------------------------------------

def _normalise(text):
    """``(folded, offsets)``: ``text`` case-folded with each whitespace run as one
    space (leading whitespace dropped), and each output character's offset in ``text``."""
    out, offsets = [], []
    for i, ch in enumerate(text):
        if ch.isspace():
            if out and out[-1] != " ":
                out.append(" ")
                offsets.append(i)
            continue
        for c in ch.casefold():
            out.append(c)
            offsets.append(i)
    return "".join(out), offsets


def _norm(s):
    return _normalise(s)[0].strip()


def _words(text):
    return _WORD.findall(text.casefold())


def _shingles(text):
    words = _words(text)
    return {" ".join(words[i:i + SHINGLE_WORDS]) for i in range(len(words) - SHINGLE_WORDS + 1)}


def _variants(text):
    """The text as written and with HTML entities and backslash escapes undone."""
    undone = html.unescape(_BACKSLASH.sub(r"\1", text))
    return [text] if undone == text else [text, undone]


def _long_enough(s):
    return len(s) >= MIN_TEXT_CHARS and len(s.split()) >= MIN_TEXT_WORDS


# -- what is forbidden ------------------------------------------------------------------

class Forbidden:
    """Every private string the check looks for; built by :func:`load_forbidden`."""

    def __init__(self):
        self.strings = []      # (rule, normalised string, must stand alone)
        self._seen = set()
        self.shingles = {}     # rule -> set of normalised 8-word shingles

    def add(self, rule, s, alone=False):
        n = _norm(s)
        if n and (rule, n, alone) not in self._seen:
            self._seen.add((rule, n, alone))
            self.strings.append((rule, n, alone))

    def add_shingles(self, rule, text):
        self.shingles.setdefault(rule, set()).update(_shingles(text))


def _git(env, *args):
    repo = paths.cases_repo(env)
    try:
        res = subprocess.run(["git"] + list(args), cwd=str(repo), capture_output=True,
                             env=None if env is None else dict(env), stdin=subprocess.DEVNULL)
    except OSError as exc:
        raise LeakCheckError("cannot run git in the case repo %s: %s" % (repo, exc))
    if res.returncode != 0:
        raise LeakCheckError("git %s failed in the case repo %s: %s" % (
            args[0], repo, res.stderr.decode("utf-8", "replace").strip()))
    return res.stdout


def _text(data, what):
    try:
        return data.decode("utf-8")
    except UnicodeDecodeError as exc:
        raise LeakCheckError("%s is not valid UTF-8 (%s)" % (what, exc))


def _add_case_tree(forbidden, case_id, tree, env):
    """A case folder at a git tree: its reports (names and shingles) and company."""
    for entry in filter(None, _git(env, "ls-tree", "-r", "-z", tree).decode("utf-8").split("\0")):
        meta, rel = entry.split("\t", 1)
        kind, sha = meta.split()[1:3]
        if kind != "blob":
            continue
        if rel.startswith("documents/"):
            name = rel.rsplit("/", 1)[-1]
            forbidden.add("report_name", name, alone=True)
            stem = name.rsplit(".", 1)[0]
            if stem != name and any(c.isalpha() for c in stem):
                forbidden.add("report_name", stem, alone=True)
            forbidden.add_shingles("dossier_shingle",
                                   _text(_git(env, "cat-file", "blob", sha), "%s:%s" % (tree, rel)))
        elif rel == "case.yaml":
            what = "cases/%s/case.yaml at %s" % (case_id, tree)
            try:
                data = yaml_loads(_text(_git(env, "cat-file", "blob", sha), what), source=what)
            except YamlSubsetError as exc:
                raise LeakCheckError(str(exc))
            company = data.get("company") if isinstance(data, dict) else None
            if isinstance(company, str) and company.strip():
                forbidden.add("case_name", company, alone=True)


def _notes_lines(forbidden, text):
    for line in text.splitlines():
        line = line.strip()
        while True:
            stripped = _MD_PREFIX.sub("", line, count=1)
            if stripped == line:
                break
            line = stripped.strip()
        if _long_enough(_norm(line)):
            forbidden.add("key_notes", line)
    forbidden.add_shingles("key_notes", text)


def _run_messages(env):
    """Every string ``message`` in every run record's ``activity``."""
    runs = paths.runs_dir(env)
    if not runs.is_dir():
        return []
    out = []
    for run_dir in sorted(runs.iterdir()):
        if not run_dir.is_dir():
            continue
        path = paths.run_record_file(run_dir)
        if not path.is_file():
            raise LeakCheckError("run directory %s has no %s, so its hook messages can't be "
                                 "checked" % (run_dir, path.name))
        try:
            record = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, UnicodeDecodeError, ValueError, RecursionError) as exc:
            raise LeakCheckError("cannot read %s: %s" % (path, type(exc).__name__))
        activity = record.get("activity") if isinstance(record, dict) else None
        if not isinstance(activity, list):
            activity = telemetry.parse(run_dir)[1]
        for entry in activity:
            message = entry.get("message") if isinstance(entry, dict) else None
            if isinstance(message, str) and message.strip():
                out.append(message)
    return out


def load_forbidden(env=None):
    """Everything private the check looks for (see the module docstring).

    Raises :class:`LeakCheckError` if a key does not load, the case repo or a
    case tree can't be read, a notes file or a run record can't be read.
    """
    try:
        loaded = keys.load_keys(env)
    except keys.AnswerKeyError as exc:
        raise LeakCheckError("answer keys do not load (run `python3 -m rig key check <case>`): %s"
                             % str(exc).splitlines()[0])
    f = Forbidden()
    trees = {}
    for case_id, key in loaded.items():
        for r in key["reports"]:
            f.add("sensor", r["sensor"])
        for s in key["secret_strings"]:
            f.add("secret_string", s)
        trees[key["case_tree"]] = case_id
    try:
        commit = caseset.resolve_ref(env)
    except caseset.CaseError as exc:
        raise LeakCheckError(str(exc))
    rel = paths.cases_repo_path(paths.cases_dir(env), env)
    listing = _git(env, "ls-tree", "-z", "%s:%s" % (commit, rel)).decode("utf-8")
    for entry in filter(None, listing.split("\0")):
        meta, name = entry.split("\t", 1)
        kind, sha = meta.split()[1:3]
        if kind == "tree":
            trees.setdefault(sha, name)
    case_ids = set(loaded) | set(trees.values())
    for case_id in sorted(case_ids):
        if not OPAQUE_CASE_RE.match(case_id):
            f.add("case_name", case_id, alone=True)
    for tree, case_id in sorted(trees.items()):
        _add_case_tree(f, case_id, tree, env)
    kdir = paths.keys_dir(env)
    for notes in sorted(kdir.glob("*.md")):
        try:
            text = notes.read_text(encoding="utf-8")
        except (OSError, UnicodeDecodeError) as exc:
            raise LeakCheckError("cannot read %s: %s" % (notes, type(exc).__name__))
        _notes_lines(f, text)
    for message in _run_messages(env):
        if len(_norm(message)) >= MIN_TEXT_CHARS:
            f.add("hook_message", message)
        f.add_shingles("hook_message", message)
    return f


# -- checking text ----------------------------------------------------------------------

def _violation(rule, location):
    return {"rule": rule, "location": location, "detail": RULES[rule]}


def _scan(text, forbidden, where):
    """``[(rule, location)]`` for ``text``; ``where(line)`` names a location."""
    found = []
    for variant in _variants(text):
        folded, offsets = _normalise(variant)
        for rule, s, alone in forbidden.strings:
            start = folded.find(s)
            while start != -1:
                end = start + len(s)
                if not alone or ((start == 0 or not folded[start - 1].isalnum())
                                 and (end == len(folded) or not folded[end].isalnum())):
                    found.append((rule, where(variant.count("\n", 0, offsets[start]) + 1)))
                start = folded.find(s, start + 1)
        words = []
        for n, line in enumerate(variant.split("\n"), 1):
            words.extend((w, n) for w in _words(line))
        for rule, shingles in forbidden.shingles.items():
            for i in range(len(words) - SHINGLE_WORDS + 1):
                if " ".join(w for w, _ in words[i:i + SHINGLE_WORDS]) in shingles:
                    found.append((rule, where(words[i][1])))
    return found


class _Pairs(list):
    """A JSON object as its ``(key, value)`` pairs, duplicates kept."""


def _reject_constant(name):
    raise ValueError("%s is not JSON" % name)


def _walk(node, path, forbidden, found, per_case=False, parent_key=None):
    if isinstance(node, _Pairs):
        if any(k == "case" for k, _ in node):
            per_case = True
        seen = set()
        for i, (k, v) in enumerate(node, 1):
            key_found = _scan(k, forbidden, lambda _n: None)
            safe = k if _IDENT.match(k) and not key_found else "<key %d>" % i
            loc = "%s.%s" % (path, safe)
            found.extend((rule, loc) for rule, _ in key_found)
            child_per_case = per_case
            if k in seen:
                found.append(("json_duplicate_key", loc))
            seen.add(k)
            if parent_key in CASE_MAP_KEYS:
                if not OPAQUE_CASE_RE.match(k):
                    found.append(("opaque_case", path))
                child_per_case = True
            elif OPAQUE_CASE_RE.match(k):
                child_per_case = True
            elif k in VERDICT_SET_KEYS:
                found.append(("verdict_set", loc))
            elif per_case and "verdict" in k.casefold():
                found.append(("per_case_verdict", loc))
            elif k.isdigit():
                if not 1 <= int(k) <= MAX_POSITION:
                    found.append(("report_position", loc))
            elif k not in PUBLIC_JSON_KEYS and k not in LENGTH_BUCKETS:
                found.append(("json_key", loc))
            if k == "case" and not (isinstance(v, str) and OPAQUE_CASE_RE.match(v)):
                found.append(("opaque_case", loc))
            elif k == "position" and not (type(v) is int and 1 <= v <= MAX_POSITION):
                found.append(("report_position", loc))
            elif k == "length_bucket" and v not in LENGTH_BUCKETS:
                found.append(("length_bucket", loc))
            _walk(v, loc, forbidden, found, child_per_case, k)
    elif isinstance(node, list):
        for i, item in enumerate(node):
            _walk(item, "%s[%d]" % (path, i), forbidden, found,
                  per_case or parent_key in CASE_MAP_KEYS, None)
    elif isinstance(node, str):
        found.extend(_scan(node, forbidden, lambda _n: path))
        if per_case and node in keys.VERDICTS:
            found.append(("per_case_verdict", path))


def check_text(text, forbidden, is_json=False):
    """The violations in ``text`` (``[]`` = clean): ``{rule, location, detail}``
    each, in order of location, once per rule and location. ``is_json``: also
    parse it and check its shape (module docstring)."""
    found = []
    if is_json:
        try:
            doc = json.loads(text, object_pairs_hook=_Pairs, parse_constant=_reject_constant)
        except (ValueError, RecursionError) as exc:
            line = getattr(exc, "lineno", None)
            found.append(("json_parse", "line %d" % line if line else "$"))
            found.extend(_scan(text, forbidden, lambda n: "line %d" % n))
        else:
            _walk(doc, "$", forbidden, found)
    else:
        found = _scan(text, forbidden, lambda n: "line %d" % n)
    out, seen = [], set()
    for rule, loc in found:
        if (rule, loc) not in seen:
            seen.add((rule, loc))
            out.append(_violation(rule, loc))
    return out


def is_json_path(path):
    return Path(path).suffix.lower() == ".json"


def write_public(path, text, env=None, forbidden=None):
    """Write ``text`` to the public file ``path`` only if it passes the leak check.

    JSON rules apply when ``path`` ends ``.json``. Raises :class:`LeakError`
    (nothing written, an existing file left as it was) on a violation and
    :class:`LeakCheckError` if the check can't run. The write is atomic (a
    temp file beside ``path``, then ``os.replace``). Pass ``forbidden``
    (:func:`load_forbidden`) to check several files against one load.
    """
    forbidden = forbidden if forbidden is not None else load_forbidden(env)
    violations = check_text(text, forbidden, is_json_path(path))
    if violations:
        raise LeakError(violations)
    path = Path(path)
    tmp = path.with_name(".%s.leak-check-%d.tmp" % (path.name, os.getpid()))
    try:
        fd = os.open(str(tmp), os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o666)
        with os.fdopen(fd, "w", encoding="utf-8", newline="") as fh:
            fh.write(text)
        os.replace(str(tmp), str(path))
    finally:
        if tmp.exists():
            tmp.unlink()
    return path


# -- CLI --------------------------------------------------------------------------------

def configure(parser):
    parser.add_argument("draft", help="the text to publish (JSON rules apply when the public "
                                      "file's name ends .json)")
    parser.add_argument("--out", default=None,
                        help="write the draft here only if it passes; without it, only check")


def run(args):
    draft = Path(args.draft)
    try:
        text = draft.read_bytes().decode("utf-8")
    except (OSError, UnicodeDecodeError) as exc:
        print("rig leak-check: cannot read %s: %s" % (draft, type(exc).__name__), file=sys.stderr)
        return 1
    try:
        forbidden = load_forbidden()
        if args.out is None:
            violations = check_text(text, forbidden, is_json_path(draft))
        else:
            violations = []
            write_public(args.out, text, forbidden=forbidden)
    except LeakCheckError as exc:
        print("rig leak-check: cannot check: %s" % exc, file=sys.stderr)
        return 1
    except LeakError as exc:
        violations = exc.violations
    shown = args.out or draft
    for v in violations:
        print("rig leak-check: refused: %s: %s: %s (%s)" % (shown, v["location"], v["rule"], v["detail"]),
              file=sys.stderr)
    if violations:
        return 1
    print(args.out if args.out else "%s: clean" % draft)
    return 0

