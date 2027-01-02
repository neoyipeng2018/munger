"""The public leak check (#44): the guard every public write goes through.

The reporter (#45-#49) writes ``results.public.json``, ``FREEZE.md`` and the
generated sections of ``RESULT.md`` only through :func:`write_public`, which
refuses (raises :class:`LeakError`, writes nothing) if the text holds
anything private. ``python3 -m rig leak-check <draft> [--out <file>]`` is the
same check from the command line.

**What is forbidden** (loaded fresh by :func:`load_forbidden`; it fails
closed, raising :class:`LeakCheckError`, if anything it needs can't be read,
if a case in ``cases/SET`` has no key, or if ``runs/`` is missing):

* ``sensor``: any report's sensor, from every answer key, and the last line
  (16+ characters) of every report checked for ``dossier_shingle``, so a
  case without a key is covered too;
* ``secret_string``: any key's ``secret_strings``;
* ``report_name``: any report file name (``03_notes_to_the_accounts.md``) or
  its stem (``03_notes_to_the_accounts``), from every key and every case's
  ``documents/``;
* ``case_name``: a case ID that is not an opaque ``C01``-style ID, and each
  case's ``company`` from its ``case.yaml``;
* ``dossier_shingle``: any run of ``SHINGLE_WORDS`` (8) consecutive words of
  any report: every case directory under ``cases/`` at ``MUNGER_CASES_REF``
  (keyed or not), every key's ``case_tree`` and every run record's
  ``case_tree`` (the version that run saw; a tree the case repo lacks, or a
  ``case_tree`` that is not a tree ID, is a :class:`LeakCheckError`);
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
must stand alone: no letter or digit right before or after. Every string is
also matched as its run of words, and shingles are runs of words: a word is
a run of letters and digits after dropping invisible format characters
(zero-width space, soft hyphen), accents, and case and width (NFKC)
differences, so punctuation, quotes and dashes of any kind, ``_``, Markdown
emphasis and table pipes only separate words (``03-notes-to-the-accounts``
is the report name ``03_notes_to_the_accounts``). Each text is checked as
written; with percent-encoding, Markdown backslash escapes and HTML entities
undone (``%20``, ``\\_``, ``&amp;``); and each of those again with Markdown
link targets and HTML tags dropped and a word hyphenated across a line break
joined. Out of scope: deliberate disguise such as look-alike letters from
another script (Cyrillic ``а``) or base64.

**Per-case verdicts in text** (``per_case_verdict``, spec story 36): a line
(a Markdown table row is one) that names a case (an opaque ``C01``-style ID,
a case ID or a case's ``company``) and holds a verdict word (``buy``,
``pass``, ``too hard`` / ``too_hard`` / ``too-hard``), matched on the words
above; and any row holding a verdict word in a table whose header has a case
or ID column and a verdict-like column (``verdict``, ``decision``,
``recommendation``, ``call``). A verdict word on a line that names no case
(``the tests pass``) is fine. This applies to every JSON string too.

**Public JSON** (a file whose name ends ``.json``) is parsed, every string
in it (keys included) is checked as above after JSON decoding (and all of
them again joined, so a phrase split across strings is caught at ``$``),
and its shape is checked against an allowlist:

* ``json_key``: every object key must be in ``PUBLIC_JSON_KEYS``, or be a
  data key: an opaque case ID, a report position (``"1"``..``"200"``) or a
  length bucket. The reporter tickets add the keys they publish to
  ``PUBLIC_JSON_KEYS`` (with a test);
* ``verdict_set``: no ``VERDICT_SET_KEYS`` field anywhere;
* ``per_case_verdict``: inside a per-case entry (an object with a ``case``
  key, an entry of a ``cases`` list, or the value under an opaque case ID
  key) no key containing ``verdict`` and no verdict value (``buy``, ``pass``,
  ``too_hard``, in any case or spelling such as ``Too hard``). Per-arm aggregates (``verdict_hit_rate``) are allowed;
* ``opaque_case``: a ``case`` value, and every key of an object under
  ``cases``/``by_case``, must match ``C01``-style ``OPAQUE_CASE_RE``;
* ``report_position``: a ``position`` (or a position data key) is an
  integer from 1 to ``MAX_POSITION`` (200);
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
import unicodedata
from pathlib import Path
from urllib.parse import unquote

from rig import caseset, keys, paths, telemetry
from rig.yaml_subset import YamlSubsetError, loads as yaml_loads

SHINGLE_WORDS = 8
MIN_TEXT_CHARS = keys.MIN_SECRET_CHARS
MIN_TEXT_WORDS = keys.MIN_SECRET_WORDS
OPAQUE_CASE_RE = re.compile(r"C\d{2,}\Z")
MAX_POSITION = 200  # report positions in public output; spec v3 cases hold about 100 (#106)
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
    # the regression veto, by opaque case ID and report position (#47; story 23)
    "confirmed_regression", "stable_read", "stable_read_min_reads", "flag_max_reads",
    "confirm_runs", "fisher_alpha", "confirmations", "treatment_reads", "treatment_runs",
    "treatment_read", "treatment_total", "baseline_read", "baseline_total",
    "confirmation_run_ids",
    # slot resets per arm (#47; the selection risk of run-arm --reset-slot)
    "slot_resets", "resets", "retired_runs",
    # per-case table (opaque IDs only) and arms
    "cases", "by_case", "case", "baseline_mean", "treatment_mean", "difference",
    "arms", "baseline", "treatment", "runs", "used", "reused", "discarded",
    # run accounting and the HARNESS_COVERAGE.md line (#48; rig/accounting.py)
    "run_accounting", "confirmation", "retired", "discarded_runs", "reused_runs",
    "reuse_misses", "run_id", "arm", "run_number", "disposition", "failed_checks",
    "replaced_by", "retired_by_reset", "source_run_number", "differs", "harness_coverage",
    # diagnostics (#49): per arm, reports only by position and length bucket
    "full_read_rate", "mean_line_share", "verdict_hit_rate", "verdict_missing",
    "verdict_invalid", "skips", "by_position", "by_length_bucket", "position",
    "length_bucket", "count", "reads", "read_rate", "skip_rate",
    # the final report's reading and verdict diagnostics (#49; rig/reading.py)
    "reading", "verdict_hits", "verdict_misses", "skipped",
    # the pre-registered secondary metric, per arm and paired by case (#106)
    "secondary", "metric",
    # cost and addition activity (#50): per arm, by opaque case ID and report
    # position; never an activity message, an item's text or a report name
    "cost_activity", "cost", "per_run", "run_number", "cost_usd", "turns", "input_tokens",
    "output_tokens", "cache_read_input_tokens", "cache_creation_input_tokens",
    "runs_without_cost", "total", "mean", "median", "served_effort", "activity",
    "runs_with_firings", "firings", "mechanism", "event", "action", "source", "named",
    "firings_naming_items", "items", "report_items", "other_items", "named_reports",
    "read_after", "full_read_after", "not_read_after", "timing_unknown", "read_how", "tool",
    "baseline_check", "checked", "treatment_mechanism", "baseline_firings", "runs_checked",
    # the baseline check's named hooks (#149): an identifier-like hook name, and
    # the kinds whose unnamed firings both arms' harnesses share
    "hook", "shared_unnamed",
    # hooks the baseline's own harness carries, by name, and the event kinds of
    # their stream firings (#187)
    "shared_named", "shared_stream",
    # rule margin (#115, #133): the win test, traps by opaque case ID, position in
    # the answer key and kind (never a figure or bait value), the guards G1-G4
    # and the hook evidence
    "rule", "margin", "min_lift", "min_fixed_share", "lift_met", "fixed_met", "no_case_lower",
    "missed_trap_runs", "trap_runs", "fixed", "fixed_share", "guards_fired", "traps", "trap",
    "kind", "baseline_rate", "treatment_rate", "trap_test", "traps_differing", "report_only",
    "bait_taken", "rate", "stale_traps", "correct", "other", "no_block_runs", "guards",
    "guard", "label", "veto", "threshold", "flags", "flagged", "flag_rise", "rise",
    "median_cost_usd", "median_turns", "hook_blocks", "summary", "blocks", "max",
    "runs_with_blocks",
    # the grounding hook's evidence under margin (#138): per primary trap (opaque
    # case ID, position, kind) and arm, runs per catch; per arm, runs at the
    # hook's limit and at the shared cap. Never a figure name, value or message
    "grounding_hook", "not_caught", "caught_fixed", "caught_not_fixed", "no_hook_log",
    "runs_with_hook_log", "at_hook_limit", "at_shared_cap",
    # the planted-risk metric ``named`` (#160): per arm, runs that retrieved the
    # risk's source, tripwired it, had a postmortem naming its party, the
    # verdict spread and lines per hook name. Never a party, detail or document id
    "planted_risk", "retrieved", "tripwired", "postmortem_names_party", "verdict_spread",
    "verdict", "hook_lines", "lines",
    # the same for experiment 006 (#181): runs whose pay map names the party and
    # runs with a confirmed paycheck that names the risk. Counts only
    "paymap_names_party", "paycheck_confirmed",
    # the same for experiment 008: runs whose moat map names the party and
    # runs with a fragile moatcheck that names the risk. Counts only
    "moatmap_names_party", "moatcheck_fragile",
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

_TOKEN = re.compile(r"[^\W_]+")
_IDENT = re.compile(r"[A-Za-z_][A-Za-z0-9_]{0,63}\Z")
_MD_PREFIX = re.compile(r"\A\s*(?:#{1,6}|[-*+>]|\d+[.)])\s+")
_BACKSLASH = re.compile(r"\\(.)")
_MD_LINK_TARGET = re.compile(r"\]\([^()\s]*\)")
_HTML_TAG = re.compile(r"<[^<>\n]{0,200}>")
_HYPHEN_WRAP = re.compile(r"(\w)-[ \t]*\r?\n[ \t]*(\w+)")
_OPAQUE_WORD = re.compile(r"c\d{2,}\Z")      # an opaque case ID as a folded word
_TREE_ID = re.compile(r"[0-9a-f]{40}(?:[0-9a-f]{24})?\Z")
_TABLE_RULE = re.compile(r"\A\s*\|?\s*:?-+:?\s*(?:\|\s*:?-+:?\s*)*\|?\s*\Z")
_CASE_HEADER = frozenset({"case", "cases", "id", "company"})
_VERDICT_HEADER = frozenset({"verdict", "verdicts", "decision", "recommendation", "call"})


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


def _fold(text):
    """``text`` with invisible format characters (zero-width space, soft hyphen,
    bidi marks) dropped, accents dropped, and case and width folded (NFKC)."""
    kept = "".join(c for c in unicodedata.normalize("NFKD", text)
                   if not unicodedata.combining(c) and unicodedata.category(c) != "Cf")
    return unicodedata.normalize("NFKC", kept.casefold())


def _words(text):
    """The letter-and-digit runs of :func:`_fold`'s ``text``: punctuation, Markdown
    marks (``*``, ``_``, backticks, table pipes) and quotes of any kind separate words."""
    return _TOKEN.findall(_fold(text))


def _shingles(text):
    words = _words(text)
    return {" ".join(words[i:i + SHINGLE_WORDS]) for i in range(len(words) - SHINGLE_WORDS + 1)}


def _variants(text):
    """The text as written; with percent-encoding, backslash escapes and HTML
    entities undone; and each of those with Markdown link targets and HTML tags
    dropped and words hyphenated across a line break joined (line count kept)."""
    out = []
    for v in (text, html.unescape(_BACKSLASH.sub(r"\1", unquote(text)))):
        flat = _HTML_TAG.sub(" ", _MD_LINK_TARGET.sub("]", v))
        for w in (v, _HYPHEN_WRAP.sub(r"\1\2\n", flat)):
            if w not in out:
                out.append(w)
    return out


def _long_enough(s):
    return len(s) >= MIN_TEXT_CHARS and len(s.split()) >= MIN_TEXT_WORDS


# -- what is forbidden ------------------------------------------------------------------

class Forbidden:
    """Every private string the check looks for; built by :func:`load_forbidden`."""

    def __init__(self):
        self.strings = []      # (rule, normalised string, must stand alone)
        self._seen = set()
        self.word_runs = {}    # first word -> [(rule, words)]: each string as its words
        self.shingles = {}     # rule -> set of normalised 8-word shingles
        self.case_names = set()  # each case ID and company as its words

    def add(self, rule, s, alone=False):
        n = _norm(s)
        if n and (rule, n, alone) not in self._seen:
            self._seen.add((rule, n, alone))
            self.strings.append((rule, n, alone))
            words = tuple(_words(s))
            if words and (rule, words) not in self.word_runs.get(words[0], ()):
                self.word_runs.setdefault(words[0], []).append((rule, words))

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
            text = _text(_git(env, "cat-file", "blob", sha), "%s:%s" % (tree, rel))
            forbidden.add_shingles("dossier_shingle", text)
            # A report's last line is its sensor (#7), keyed or not.
            last = keys.sensor_line(text)
            if last is not None and len(_norm(last)) >= keys.MIN_SENSOR_CHARS:
                forbidden.add("sensor", last)
        elif rel == "case.yaml":
            what = "cases/%s/case.yaml at %s" % (case_id, tree)
            try:
                data = yaml_loads(_text(_git(env, "cat-file", "blob", sha), what), source=what)
            except YamlSubsetError as exc:
                raise LeakCheckError(str(exc))
            company = data.get("company") if isinstance(data, dict) else None
            if isinstance(company, str) and company.strip():
                forbidden.add("case_name", company, alone=True)
                forbidden.case_names.add(tuple(_words(company)))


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


def _run_records(env):
    """``(messages, trees)``: every string ``message`` in every run record's
    ``activity``, and ``{case_tree: case_id}`` of every record (the dossier
    version that run saw, which a later revision of the case may have changed)."""
    runs = paths.runs_dir(env)
    if not runs.is_dir():
        raise LeakCheckError("no runs directory %s, so no hook message can be checked" % runs)
    out, trees = [], {}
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
        record = record if isinstance(record, dict) else {}
        tree = record.get("case_tree")
        if tree is not None:
            if not (isinstance(tree, str) and _TREE_ID.match(tree)):
                raise LeakCheckError("%s: case_tree is not a git tree ID, so the dossier its "
                                     "run saw can't be checked" % path)
            trees.setdefault(tree, str(record.get("case_id")))
        activity = record.get("activity")
        if not isinstance(activity, list):
            activity = telemetry.parse(run_dir)[1]
        for entry in activity:
            message = entry.get("message") if isinstance(entry, dict) else None
            if isinstance(message, str) and message.strip():
                out.append(message)
    return out, trees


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
        unkeyed = [c for c in caseset.set_ids(env, commit) if c not in loaded]
    except caseset.CaseError as exc:
        raise LeakCheckError(str(exc))
    if unkeyed:
        raise LeakCheckError("case(s) %s in the case set have no answer key, so their sensors, "
                             "secret strings and notes can't be checked" % ", ".join(unkeyed))
    rel = paths.cases_repo_path(paths.cases_dir(env), env)
    listing = _git(env, "ls-tree", "-z", "%s:%s" % (commit, rel)).decode("utf-8")
    for entry in filter(None, listing.split("\0")):
        meta, name = entry.split("\t", 1)
        kind, sha = meta.split()[1:3]
        if kind == "tree":
            trees.setdefault(sha, name)
    case_ids = set(loaded) | set(trees.values())
    messages, run_trees = _run_records(env)
    for tree, case_id in run_trees.items():
        trees.setdefault(tree, case_id)
    for case_id in sorted(case_ids):
        f.case_names.add(tuple(_words(case_id)))
        if not OPAQUE_CASE_RE.match(case_id):
            f.add("case_name", case_id, alone=True)
    for tree, case_id in sorted(trees.items()):
        _add_case_tree(f, case_id, tree, env)
    kdir = paths.keys_dir(env)
    for notes in sorted(p for p in kdir.iterdir() if p.suffix.lower() == ".md"):
        try:
            text = notes.read_text(encoding="utf-8")
        except (OSError, UnicodeDecodeError) as exc:
            raise LeakCheckError("cannot read %s: %s" % (notes, type(exc).__name__))
        _notes_lines(f, text)
    for message in messages:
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
        bare = [w for w, _ in words]
        for i, w in enumerate(bare):
            for rule, run in forbidden.word_runs.get(w, ()):
                if tuple(bare[i:i + len(run)]) == run:
                    found.append((rule, where(words[i][1])))
        for rule, shingles in forbidden.shingles.items():
            for i in range(len(words) - SHINGLE_WORDS + 1):
                if " ".join(w for w, _ in words[i:i + SHINGLE_WORDS]) in shingles:
                    found.append((rule, where(words[i][1])))
    return found


def _has_verdict(words):
    return any(w in ("buy", "pass") or (w == "too" and words[i + 1:i + 2] == ["hard"])
               for i, w in enumerate(words))


def _names_case(words, forbidden):
    if any(_OPAQUE_WORD.match(w) for w in words):
        return True
    return any(tuple(words[i:i + len(name)]) == name
               for name in forbidden.case_names if name
               for i in range(len(words) - len(name) + 1))


def _cells(line):
    cells = line.strip().split("|")
    if cells and not cells[0].strip():
        cells = cells[1:]
    if cells and not cells[-1].strip():
        cells = cells[:-1]
    return cells


def _case_verdict_lines(text, forbidden):
    """Line numbers of ``text`` that pair a case with a verdict (spec story 36): a
    line (a table row is one) naming a case (an opaque ID, a case ID or a company)
    that holds ``buy``, ``pass`` or ``too hard``; or any row holding a verdict
    word of a table whose header has a case/ID column and a verdict-like column."""
    found = []
    for variant in _variants(text):
        lines = variant.split("\n")
        verdict_table = False
        for n, line in enumerate(lines, 1):
            words = _words(line)
            is_rule = bool(_TABLE_RULE.match(line)) and "-" in line
            if "|" not in line and not is_rule:
                verdict_table = False
            elif n < len(lines) and "|" in line and _TABLE_RULE.match(lines[n]) \
                    and "-" in lines[n]:
                heads = [set(_words(c)) for c in _cells(line)]
                verdict_table = (any(h & _CASE_HEADER for h in heads)
                                 and any(h & _VERDICT_HEADER for h in heads))
            elif verdict_table and not is_rule and _has_verdict(words):
                found.append(n)
                continue
            if _has_verdict(words) and _names_case(words, forbidden):
                found.append(n)
    return sorted(set(found))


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
            elif k.isascii() and k.isdigit():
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
        if _case_verdict_lines(node, forbidden):
            found.append(("per_case_verdict", path))
        if per_case and "_".join(_words(node)) in keys.VERDICTS:
            found.append(("per_case_verdict", path))


def _json_strings(node):
    """Every string in a parsed document (keys included), in document order."""
    if isinstance(node, _Pairs):
        for k, v in node:
            yield k
            for s in _json_strings(v):
                yield s
    elif isinstance(node, list):
        for item in node:
            for s in _json_strings(item):
                yield s
    elif isinstance(node, str):
        yield node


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
            # A phrase split across strings (a list of fragments) is still the phrase.
            rules = {rule for rule, _ in found}
            joined = "\n".join(_json_strings(doc))
            found.extend((rule, "$") for rule, _ in _scan(joined, forbidden, lambda _n: None)
                         if rule not in rules)
    else:
        found = _scan(text, forbidden, lambda n: "line %d" % n)
        found.extend(("per_case_verdict", "line %d" % n)
                     for n in _case_verdict_lines(text, forbidden))
        found.sort(key=lambda f: int(f[1].split()[1]))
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

