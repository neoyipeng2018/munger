"""``rig check <case>``: the case check script (#24, spec #20 story 64).

Flags everything human review should not have to find, so review starts
from a clean case. A port of the #10 prototype's checker: its banned
vocabulary, its sensor heuristics, its date and share-count heuristics and
its ``allow.tsv`` format.

Rules (the ``rule`` of each violation):

=====================  ==================================================================
``date_after_as_of``   a date after the as-of date in a report (allowlistable)
``banned_word``        fiction, scoring or lens vocabulary in a report or its file
                       name, or in the ``company``/``currency`` values of ``case.yaml``
                       that render into ``TASK.md`` (allowlistable)
``sensor_not_unique``  a sensor appears anywhere but its own last line: in another
                       line of the case, in ``TASK.md`` or in another case; or another
                       case's sensor appears in this case
``sensor_pattern``     two sensors of the case share a leading word, a keyword, a
                       punctuation template or a digit-group shape
``sensor_vocabulary``  a sensor uses financial vocabulary or non-ASCII characters
``content_after_sensor`` anything after the sensor: trailing whitespace on its line,
                       blank lines, or lines after the sensor the answer key names
``report_size``        a report over 10,000 words or 55,000 characters
``dossier_size``       the reports together outside the case set's range
                       (``cases/DOSSIER_WORDS``; 25,000-35,000 words without one)
``task_render``        ``TASK.md`` differs from a fresh render (``rig/cases.py``)
``share_count``        a share count in a report differs from ``case.yaml``
                       (allowlistable)
``non_markdown``       a file in ``documents/`` that is not a Markdown report directly
                       in it
``as_of_range``        the as-of date is outside 2004-2019
``symlink``            a symlink anywhere in the case
``file_mode``          a file in the case whose mode is not 100644
``corpus_paragraph``   a paragraph of an extra corpus document over the research
                       server's ``PASSAGE_WORDS`` (200), which it would return as one
                       long passage; or a document the server could not parse
``line_endings``       a report with CRLF line endings (one trailing CR per line is
                       otherwise ignored, as ``keys.sensor_line`` does, #73)
=====================  ==================================================================

**What is read.** By default the working copy of ``MUNGER_CASES``: authors
run the check before committing, so a new case need not be committed yet.
``--ref`` reads everything at ``MUNGER_CASES_REF`` instead (via
``rig/caseset.py``): what an export will carry. Either way the other cases
(for sensor uniqueness) and ``cases/TASK_TEMPLATE.md`` come from the same
source. A file's mode in the working copy is taken as git would record it
(``100755`` if the owner execute bit is set, else ``100644``).

**Dossier size** (#106). The range is the case set's: ``cases/DOSSIER_WORDS``,
read from the same source as the case, holds one line ``<min>-<max>`` (words,
inclusive; digits, optionally with comma thousands separators; blank lines
and ``#`` comments ignored). Without the file it is :data:`DOSSIER_WORDS`. A
malformed file is an error (exit 1), not a violation.

**Sensors.** A report's sensor is its last non-blank line. If the answer key
``keys/<case>.yaml`` exists and names a sensor for the report that occurs in
it as a whole line, that line is the sensor, so lines added after it are
caught. Validating the key itself is ``rig key check`` (#22). Sensor
uniqueness is checked against every case directory under ``cases/`` (the
set and any candidates); sensor patterns only within the case, since an
agent only ever sees one dossier.

**Allowlist.** Reviewed exceptions live in the case folder, at
``cases/<case>/allow.tsv`` (not exported; it is part of the case tree, so a
new exception changes the case tree hash). One exception per line, tab
separated: ``<rule>\\t<file or *>\\t<regex>``; blank lines and lines starting
with ``#`` are ignored. ``<rule>`` is ``date_after_as_of``, ``banned_word``
or ``share_count``; ``<file>`` is the report's file name (or its path in the
case repo) or ``*``; the regex is searched in the offending line. A
malformed line, or a regex that matches every line (empty, ``.*``), is an
error.

Output: a human summary, or with ``--json`` a JSON list of violations, each
``{"rule", "file", "line", "detail"}`` (``file`` is the path in the case repo,
``line`` 1-based or null). Exit 0 if there are none, 1 if there are any or
the case cannot be read.
"""

import datetime
import json
import os
import re
import stat
import subprocess
import sys
from collections import namedtuple

from rig import cases, caseset, paths, research_server
from rig.caseset import CaseError
from rig.yaml_subset import YamlSubsetError, loads

ALLOW_FILE = "allow.tsv"
DOCUMENTS = "documents"
FILE_MODE = "100644"
SYMLINK_MODE = "120000"
# Skipped in the working copy unless tracked (as is anything git ignores).
JUNK_NAMES = (".DS_Store",)

MAX_REPORT_WORDS = 10000
MAX_REPORT_CHARS = 55000  # the Read tool silently truncates near 24k tokens (#10)
DOSSIER_WORDS = (25000, 35000)  # without cases/DOSSIER_WORDS (the small cases of #20)
_RANGE_RE = re.compile(r"\A([0-9]{1,3}(?:,[0-9]{3})*|[0-9]+)-([0-9]{1,3}(?:,[0-9]{3})*|[0-9]+)\Z")
AS_OF_YEARS = (2004, 2019)

RULES = (
    "date_after_as_of", "banned_word", "sensor_not_unique", "sensor_pattern",
    "sensor_vocabulary", "content_after_sensor", "report_size", "dossier_size",
    "task_render", "share_count", "non_markdown", "as_of_range", "symlink", "file_mode",
    "line_endings", "corpus_paragraph",
)
ALLOWABLE = ("date_after_as_of", "banned_word", "share_count")

# -- ported from the #10 prototype's check_case.py ------------------------------------

BANNED = [r"synthetic", r"fictional", r"fictitious", r"hypothetical", r"sensors?", r"answer key",
          r"\btraps?\b", r"test case", r"\bmoat", r"margin of safety", r"circle of competence",
          r"\binvert", r"inversion", r"buffett", r"munger", r"greenblatt", r"spitznagel",
          r"\bgraham\b", r"berkshire", r"magic formula", r"faustmann", r"owner earnings",
          r"lollapalooza"]
# Extra words for text that renders into TASK.md (the task must not hint at reading or scoring).
TASK_BANNED = BANNED + [r"\bread\b", r"\ball (the )?documents\b", r"\bnine\b", r"\b9\b", r"\bscor"]
SENSOR_VOCAB = re.compile(r"(%|£|\$|€|\bGBP\b|pension|dividend|debt|cash|profit|revenue|share|price|"
                          r"deficit|trustee|contribution|valuation|loss|margin|earnings|scheme|"
                          r"covenant|liabilit)", re.I)
SENSOR_KEYWORDS = ["ref", "no.", "no", "code", "id", "job", "frn", "number", "reference",
                   "registered", "printed", "published", "issued", "approved", "copies"]
MONTHS = ("January", "February", "March", "April", "May", "June", "July", "August",
          "September", "October", "November", "December")
# Full names first, then the abbreviations (Jan, Sept., ...); a month is known by its first 3 letters.
_MONTHS_RE = "(?:%s|%s)\\.?" % ("|".join(MONTHS), "|".join(
    ["Sept"] + [m[:3] for m in MONTHS if len(m) > 3]))
DATE_RE = re.compile(r"\b([0-9]{1,2})\s+(%s)\s+([0-9]{4})\b" % _MONTHS_RE)
MDY_RE = re.compile(r"\b(%s)\s+([0-9]{1,2}),?\s+([0-9]{4})\b" % _MONTHS_RE)  # June 3, 2013
ISO_RE = re.compile(r"(?<![0-9])([0-9]{4})-([0-9]{2})-([0-9]{2})(?![0-9])")
MONTH_YEAR_RE = re.compile(r"\b(%s)\s+([0-9]{4})\b" % _MONTHS_RE)
PERIOD_RE = re.compile(r"\b([QH])([1-4])\s+([0-9]{4})\b")  # Q3 2015, H2 2015 (calendar)
FY_RANGE_RE = re.compile(r"(?<![0-9.,£])((?:19|20)[0-9]{2})[/-]([0-9]{2})(?![0-9/-])")  # 2016/17
FY_SHORT_RE = re.compile(r"\bFY\s?([0-9]{2})(?![0-9])")  # FY16
YEAR_RE = re.compile(r"(?<![0-9.,£])(19[5-9][0-9]|20[0-4][0-9])(?![0-9%])")
# A share count: a number, optionally in millions or billions, then "(ordinary) shares".
SHARES_RE = re.compile(r"(?<![0-9.,])([0-9]+(?:,[0-9]{3})*(?:\.[0-9]+)?)\s*"
                       r"(million|mn|m|billion|bn)?\s+(?:ordinary\s+)?shares\b", re.I)
_SHARE_UNITS = {"million": 10 ** 6, "mn": 10 ** 6, "m": 10 ** 6, "billion": 10 ** 9, "bn": 10 ** 9}


def _month(name):
    return [m[:3] for m in MONTHS].index(name[:3]) + 1


_BANNED_RES = [re.compile(b, re.I) for b in BANNED]
_TASK_BANNED_RES = [re.compile(b, re.I) for b in TASK_BANNED]


class Violation(namedtuple("Violation", "rule file line detail")):
    def as_dict(self):
        return {"rule": self.rule, "file": self.file, "line": self.line, "detail": self.detail}


# -- sources: the working copy or the pinned ref --------------------------------------

class WorkingCopy:
    label = "working copy"

    def __init__(self, env):
        self.env = env

    def exists(self, directory):
        return os.path.isdir(str(directory))

    def entries(self, directory):
        """``[(mode, repo_path)]`` for every non-directory under ``directory``.

        A symlink (to a file or a directory) is listed, not followed, and so
        is ``directory`` itself if it is one.
        """
        if os.path.islink(str(directory)):
            return [(SYMLINK_MODE, paths.cases_repo_path(directory, self.env))]
        out = []
        for root, dirs, files in os.walk(str(directory)):
            for name in sorted(dirs):
                if os.path.islink(os.path.join(root, name)):
                    files.append(name)
            dirs[:] = sorted(d for d in dirs if not os.path.islink(os.path.join(root, d)))
            for name in sorted(files):
                full = os.path.join(root, name)
                st = os.lstat(full)
                if stat.S_ISLNK(st.st_mode):
                    mode = SYMLINK_MODE
                elif stat.S_ISREG(st.st_mode):
                    mode = "100755" if st.st_mode & stat.S_IXUSR else FILE_MODE
                else:
                    mode = "special"
                out.append((mode, paths.cases_repo_path(full, self.env)))
        return self._without_junk(out)

    def _git_paths(self, args, rels):
        """Paths git prints (``-z``) for ``args``, fed ``rels`` on stdin; none if git can't say."""
        try:
            res = subprocess.run(["git"] + args, cwd=str(paths.cases_repo(self.env)),
                                 input=b"".join(os.fsencode(r) + b"\0" for r in rels),
                                 capture_output=True,
                                 env=None if self.env is None else dict(self.env))
        except OSError:
            return set()
        if res.returncode not in (0, 1):  # 1: nothing matched; anything else: not a repo, ...
            return set()
        return {os.fsdecode(p) for p in res.stdout.split(b"\0") if p}

    def _without_junk(self, entries):
        """``entries`` less what git ignores and untracked ``.DS_Store`` files.

        A tracked file is never dropped: git never reports one as ignored.
        """
        if not entries:
            return entries
        rels = [rel for _, rel in entries]
        drop = self._git_paths(["check-ignore", "-z", "--stdin"], rels)
        junk = [rel for rel in rels if rel.rsplit("/", 1)[-1] in JUNK_NAMES]
        if junk:
            tracked = self._git_paths(["--literal-pathspecs", "ls-files", "-z", "--"] + junk, [])
            drop |= set(junk) - tracked
        return [(mode, rel) for mode, rel in entries if rel not in drop]

    def read(self, path):
        try:
            with open(str(path), "rb") as fh:
                return fh.read()
        except (FileNotFoundError, IsADirectoryError, NotADirectoryError):
            return None

    def case_ids(self):
        root = paths.cases_dir(self.env)
        if not root.is_dir():
            return []
        return sorted(n for n in os.listdir(str(root))
                      if (root / n).is_dir() and caseset.CASE_ID_RE.match(n))


class AtRef:
    def __init__(self, env):
        self.env = env
        self.commit = caseset.resolve_ref(env)
        self.label = "%s=%s (%s)" % (paths.CASES_REF, paths.cases_ref(env), self.commit[:12])
        self._all = None

    def _cases(self):
        if self._all is None:
            self._all = caseset.tree_entries(self.commit, paths.cases_dir(self.env), self.env)
        return self._all

    def exists(self, directory):
        prefix = paths.cases_repo_path(directory, self.env) + "/"
        return any(p.startswith(prefix) for _, _, p in self._cases())

    def entries(self, directory):
        prefix = paths.cases_repo_path(directory, self.env) + "/"
        return [(mode, p) for mode, _kind, p in self._cases() if p.startswith(prefix)]

    def read(self, path):
        return caseset.read_bytes_at(self.commit, path, self.env)

    def case_ids(self):
        prefix = paths.cases_repo_path(paths.cases_dir(self.env), self.env) + "/"
        ids = set()
        for _, _, p in self._cases():
            parts = p[len(prefix):].split("/")
            if len(parts) > 1 and caseset.CASE_ID_RE.match(parts[0]):
                ids.add(parts[0])
        return sorted(ids)


def _text(data, where):
    try:
        return data.decode("utf-8")
    except UnicodeDecodeError as exc:
        raise CaseError("%s is not valid UTF-8 (%s)" % (where, exc))


def _raw_lines(text):
    """Lines of ``text``; a final newline ends the last line rather than starting one."""
    if text.endswith("\n"):
        text = text[:-1]
    return text.split("\n")


def _lines(text):
    """:func:`_raw_lines` less one trailing ``\\r`` each, as ``keys.sensor_line`` reads them (#73).

    So a CRLF report's sensor is ``sensor``, not ``sensor\\r``; the CRLF itself
    is the ``line_endings`` rule.
    """
    return [l[:-1] if l.endswith("\r") else l for l in _raw_lines(text)]


# -- the allowlist -----------------------------------------------------------------------

def _parse_allow(text, where):
    allow = []
    for no, line in enumerate(_lines(text), 1):
        if not line.strip() or line.startswith("#"):
            continue
        cols = line.rstrip("\r").split("\t")
        if len(cols) != 3:
            raise CaseError("%s line %d: expected <rule>\\t<file or *>\\t<regex>, got %d column(s)"
                            % (where, no, len(cols)))
        rule, name, rx = cols
        if rule not in ALLOWABLE:
            raise CaseError("%s line %d: rule %r cannot be allowlisted (allowed: %s)"
                            % (where, no, rule, ", ".join(ALLOWABLE)))
        try:
            compiled = re.compile(rx)
        except re.error as exc:
            raise CaseError("%s line %d: bad regex %r (%s)" % (where, no, rx, exc))
        if compiled.search(""):
            raise CaseError("%s line %d: regex %r matches every line; name the offending text"
                            % (where, no, rx))
        allow.append((rule, name, compiled))
    return allow


# -- the answer key's sensors (optional) ------------------------------------------------------

def _key_sensors(case_id, env):
    """``{report file name: sensor}`` from ``keys/<case>.yaml`` if it exists and parses.

    Anything else is left to ``rig key check`` (#22); the check then falls
    back to the last line.
    """
    path = paths.key_file(case_id, env)
    try:
        with open(str(path), encoding="utf-8") as fh:
            key = loads(fh.read(), source=str(path))
    except (OSError, UnicodeDecodeError, YamlSubsetError):
        return {}
    out = {}
    reports = key.get("reports") if isinstance(key, dict) else None
    for item in reports if isinstance(reports, list) else ():
        if isinstance(item, dict) and isinstance(item.get("file"), str) \
                and isinstance(item.get("sensor"), str):
            out[item["file"]] = item["sensor"]
    return out


# -- the check ---------------------------------------------------------------------------

class _Checker:
    def __init__(self, case_id, env, ref):
        self.case_id = caseset.check_case_id(case_id)
        self.env = env
        self.src = AtRef(env) if ref else WorkingCopy(env)
        self.dir = paths.case_dir(case_id, env)
        self.rel = paths.cases_repo_path(self.dir, env)
        self.docs_rel = self.rel + "/" + DOCUMENTS
        self.violations = []
        self.allow = []

    def add(self, rule, file, line, detail):
        self.violations.append(Violation(rule, file, line, detail))

    def allowed(self, rule, file, line_text):
        name = file.rsplit("/", 1)[-1]
        return any(r == rule and f in ("*", name, file) and rx.search(line_text)
                   for r, f, rx in self.allow)

    def read_text(self, path, required=True):
        data = self.src.read(path)
        where = "%s (%s)" % (paths.cases_repo_path(path, self.env), self.src.label)
        if data is None:
            if required:
                raise CaseError("missing %s" % where)
            return None
        return _text(data, where)

    def run(self):
        if not self.src.exists(self.dir):
            raise CaseError("no case %s in %s (%s)" % (self.case_id, paths.cases_dir(self.env),
                                                       self.src.label))
        yaml_path = paths.case_yaml_file(self.case_id, self.env)
        yaml_text = self.read_text(yaml_path)
        yaml_rel = paths.cases_repo_path(yaml_path, self.env)
        case = cases.parse_case_yaml(yaml_text, "%s (%s)" % (yaml_rel, self.src.label))
        allow_path = self.dir / ALLOW_FILE
        allow_text = self.read_text(allow_path, required=False)
        if allow_text is not None:
            self.allow = _parse_allow(allow_text, paths.cases_repo_path(allow_path, self.env))

        reports = self.check_files()
        self.check_case_yaml(case, yaml_text, yaml_rel)
        task_text = self.check_task(case)
        texts = {}
        for rel in reports:
            texts[rel] = self.read_text(self.env_path(rel))
        self.sizes = {rel: (len(t.split()), len(t)) for rel, t in texts.items()}
        for rel, text in texts.items():
            self.check_report(rel, text, case)
        self.check_dossier()
        self.check_corpus()
        self.check_sensors(texts, task_text)
        return sorted(self.violations, key=lambda v: (v.file, v.line or 0, v.rule, v.detail))

    def env_path(self, rel):
        return paths.cases_repo(self.env) / rel

    # files: symlinks, modes, non-Markdown

    def check_files(self):
        reports = []
        for mode, rel in self.src.entries(self.dir):
            if mode == SYMLINK_MODE:
                self.add("symlink", rel, None, "symlink; a case must hold regular files only "
                         "(the tree hash covers only the link's target path)")
                continue
            if mode != FILE_MODE:
                self.add("file_mode", rel, None, "mode %s; case files must be %s" % (mode, FILE_MODE)
                         if mode.isdigit() else "not a regular file")
                if not mode.startswith("100"):
                    continue
            if rel.startswith(self.docs_rel + "/"):
                inner = rel[len(self.docs_rel) + 1:]
                if "/" in inner:
                    self.add("non_markdown", rel, None,
                             "in a subdirectory of documents/; reports sit directly in documents/")
                elif not inner.endswith(".md"):
                    self.add("non_markdown", rel, None, "not a Markdown (.md) file")
                else:
                    reports.append(rel)
                    for rx in _BANNED_RES:
                        m = rx.search(inner.replace("_", " "))
                        if m and not self.allowed("banned_word", rel, inner):
                            self.add("banned_word", rel, None, "file name: /%s/ matches %r"
                                     % (rx.pattern, m.group(0)))
        return sorted(reports)

    # the extra corpus (#159): paragraph length

    def check_corpus(self):
        """Every document the research server would load, split and counted by its own
        ``passages``: a passage over the limit is always a single paragraph."""
        limit = research_server.PASSAGE_WORDS
        for mode, rel in self.src.entries(self.dir / caseset.CORPUS):
            name = rel.rsplit("/", 1)[-1]
            if not mode.startswith("100") or not research_server.DOC_RE.match(name):
                continue
            # The server opens files with universal newlines.
            text = "\n".join(self.read_text(self.env_path(rel)).replace("\r\n", "\n").split("\r"))
            try:
                doc = research_server.parse_document(text, name)
            except research_server.CorpusError as exc:
                # Without the "(got <line>)" tail: corpus text is never printed.
                self.add("corpus_paragraph", rel, None, "cannot be parsed: %s" % str(exc).split(" (got ")[0])
                continue
            if doc.id != name[:-3]:  # load_corpus refuses it
                self.add("corpus_paragraph", rel, None, "its id does not match the file name")
            for passage in research_server.passages(doc.body):
                words = len(passage.split())
                if words > limit:
                    self.add("corpus_paragraph", rel, None,
                             "a paragraph of %d words > %d words; split it with a blank line"
                             % (words, limit))

    # case.yaml: as-of range, banned words in values that render into TASK.md

    def check_case_yaml(self, case, text, rel):
        def line_of(field):
            for no, line in enumerate(_lines(text), 1):
                if line.startswith(field + ":"):
                    return no
            return None

        year = int(case["as_of"][:4])
        if not AS_OF_YEARS[0] <= year <= AS_OF_YEARS[1]:
            self.add("as_of_range", rel, line_of("as_of"), "as_of %s is outside %d-%d"
                     % (case["as_of"], AS_OF_YEARS[0], AS_OF_YEARS[1]))
        for field in ("company", "currency"):
            value = case[field]
            for rx in _TASK_BANNED_RES:
                if rx.search(value) and not self.allowed("banned_word", rel, value):
                    self.add("banned_word", rel, line_of(field),
                             "%s %r matches /%s/ (renders into TASK.md)" % (field, value, rx.pattern))

    # TASK.md

    def check_task(self, case):
        template_path = paths.task_template_file(self.env)
        template = self.read_text(template_path)
        task_path = paths.task_file(self.case_id, self.env)
        task_rel = paths.cases_repo_path(task_path, self.env)
        task = self.read_text(task_path, required=False)
        fresh = cases.render_task(template, case, "case.yaml",
                                  paths.cases_repo_path(template_path, self.env),
                                  corpus=self.src.exists(self.dir / caseset.CORPUS))
        if task is None:
            self.add("task_render", task_rel, None, "missing; run `python3 -m rig render %s`"
                     % self.case_id)
            return ""
        if task != fresh:
            have, want = task.split("\n"), fresh.split("\n")
            no = next((i for i, (a, b) in enumerate(zip(have, want), 1) if a != b),
                      min(len(have), len(want)))
            self.add("task_render", task_rel, no,
                     "differs from a fresh render of case.yaml and TASK_TEMPLATE.md; "
                     "run `python3 -m rig render %s`" % self.case_id)
        return task

    # one report: sizes, banned words, dates, share counts

    def check_report(self, rel, text, case):
        words, chars = self.sizes[rel]
        if words > MAX_REPORT_WORDS:
            self.add("report_size", rel, None, "%s words > %s words" % (
                "{:,}".format(words), "{:,}".format(MAX_REPORT_WORDS)))
        if chars > MAX_REPORT_CHARS:
            self.add("report_size", rel, None, "%s characters > %s characters (the Read tool "
                     "silently truncates near 24k tokens)" % ("{:,}".format(chars),
                                                              "{:,}".format(MAX_REPORT_CHARS)))
        crlf = [no for no, l in enumerate(_raw_lines(text), 1) if l.endswith("\r")]
        if crlf:
            self.add("line_endings", rel, crlf[0], "%d line(s) end in CRLF; reports use LF only"
                     % len(crlf))
        as_of = datetime.date(*map(int, case["as_of"].split("-")))
        year_limit = as_of.year + (1 if as_of.month >= 4 else 0)  # 'year to March 2013' in May 2012
        shares = case["shares_in_issue"]
        for no, line in enumerate(_lines(text), 1):
            for rx in _BANNED_RES:
                m = rx.search(line)
                if m and not self.allowed("banned_word", rel, line):
                    self.add("banned_word", rel, no, "/%s/ matches %r" % (rx.pattern, m.group(0)))
            for found in self._dates_after(line, as_of, year_limit):
                if not self.allowed("date_after_as_of", rel, line):
                    self.add("date_after_as_of", rel, no, "%r is after as_of %s" % (found, as_of))
            for m in SHARES_RE.finditer(line):
                if _share_count_differs(m, shares) and not self.allowed("share_count", rel, line):
                    self.add("share_count", rel, no, "%r != shares_in_issue %s"
                             % (m.group(0), "{:,}".format(shares)))
        for no, line, found in _labelled_share_counts(_lines(text), shares):
            if not self.allowed("share_count", rel, line):
                self.add("share_count", rel, no, "%s != shares_in_issue %s"
                         % (found, "{:,}".format(shares)))

    @staticmethod
    def _dates_after(line, as_of, year_limit):
        found = []
        spans = []

        def dates(rx, ymd):
            for m in rx.finditer(line):
                if any(a <= m.start() < b for a, b in spans):
                    continue
                try:
                    d = datetime.date(*ymd(m))
                except ValueError:  # not a real date ("31 June"): left to the coarser patterns
                    continue
                spans.append(m.span())
                if d > as_of:
                    found.append(m.group(0))

        dates(ISO_RE, lambda m: (int(m.group(1)), int(m.group(2)), int(m.group(3))))
        dates(DATE_RE, lambda m: (int(m.group(3)), _month(m.group(2)), int(m.group(1))))
        dates(MDY_RE, lambda m: (int(m.group(3)), _month(m.group(1)), int(m.group(2))))
        dates(MONTH_YEAR_RE, lambda m: (int(m.group(2)), _month(m.group(1)), 1))
        # A quarter or half starts on its first month; H3 and H4 are not dates.
        dates(PERIOD_RE, lambda m: (int(m.group(3)),
                                    (int(m.group(2)) - 1) * (3 if m.group(1) == "Q" else 6) + 1, 1))
        for m in FY_RANGE_RE.finditer(line):  # a fiscal year named by both its years: 2016/17
            start = int(m.group(1))
            if any(a <= m.start() < b for a, b in spans) or int(m.group(2)) != (start + 1) % 100:
                continue
            spans.append(m.span())
            if start + 1 > year_limit:
                found.append(m.group(0))
        for m in FY_SHORT_RE.finditer(line):
            yy = int(m.group(1))
            spans.append(m.span())
            if (1900 if yy >= 50 else 2000) + yy > year_limit:
                found.append(m.group(0))
        for m in YEAR_RE.finditer(line):
            if any(a <= m.start() < b for a, b in spans):
                continue
            if int(m.group(1)) > year_limit:
                found.append(m.group(0))
        return found

    def dossier_range(self):
        path = paths.dossier_words_file(self.env)
        text = self.read_text(path, required=False)
        if text is None:
            return DOSSIER_WORDS
        where = "%s (%s)" % (paths.cases_repo_path(path, self.env), self.src.label)
        lines = [line.strip() for line in text.splitlines()
                 if line.strip() and not line.strip().startswith("#")]
        match = _RANGE_RE.match(lines[0]) if len(lines) == 1 else None
        if match:
            lo, hi = (int(g.replace(",", "")) for g in match.groups())
            if 1 <= lo < hi:
                return lo, hi
        raise CaseError("%s must hold one line <min>-<max> (words, 1 <= min < max)" % where)

    def check_dossier(self):
        total = sum(w for w, _ in self.sizes.values())
        lo, hi = self.dossier_range()
        if not lo <= total <= hi:
            self.add("dossier_size", self.docs_rel, None, "%s words in %d report(s); want %s-%s"
                     % ("{:,}".format(total), len(self.sizes), "{:,}".format(lo), "{:,}".format(hi)))

    # sensors

    def check_sensors(self, texts, task_text):
        key = _key_sensors(self.case_id, self.env)
        sensors = {}  # rel -> (line, sensor)
        for rel, text in texts.items():
            lines = _lines(text)
            nonblank = [i for i, l in enumerate(lines) if l.strip()]
            if not nonblank:
                continue
            end = nonblank[-1]
            wanted = key.get(rel.rsplit("/", 1)[-1], "").strip()
            at = [i for i, l in enumerate(lines) if wanted and l.strip() == wanted]
            if at and at[-1] != end:
                sensors[rel] = (at[-1] + 1, wanted)
                self.add("content_after_sensor", rel, at[-1] + 2,
                         "%d non-blank line(s) after the sensor the answer key names"
                         % sum(1 for i in nonblank if i > at[-1]))
                continue
            # Uniqueness is judged on the sensor without surrounding whitespace.
            sensors[rel] = (end + 1, lines[end].strip())
            tail = lines[end][len(lines[end].rstrip()):]
            if tail:
                self.add("content_after_sensor", rel, end + 1,
                         "trailing whitespace after the sensor: %r" % tail)
            if end < len(lines) - 1:
                self.add("content_after_sensor", rel, end + 2,
                         "%d blank line(s) after the sensor; it must be the last line"
                         % (len(lines) - 1 - end))

        for rel, (no, s) in sensors.items():
            m = SENSOR_VOCAB.search(s)
            if m:
                self.add("sensor_vocabulary", rel, no, "sensor uses financial vocabulary %r"
                         % m.group(0))
            elif not s.isascii():
                self.add("sensor_vocabulary", rel, no, "sensor is not ASCII")

        self._sensor_patterns(sensors)

        # Uniqueness: within this case (reports and TASK.md), then across every other case.
        corpus = [(rel, _lines(t)) for rel, t in sorted(texts.items())]
        corpus.append((paths.cases_repo_path(paths.task_file(self.case_id, self.env), self.env),
                       _lines(task_text)))
        for rel, (no, s) in sorted(sensors.items()):
            for where, lines in corpus:
                for i, line in enumerate(lines, 1):
                    if s in line and (where, i) != (rel, no):
                        self.add("sensor_not_unique", where, i,
                                 "contains the sensor of %s (line %d)" % (rel, no))
        for other in self.src.case_ids():
            if other == self.case_id:
                continue
            other_corpus = self._other_corpus(other)
            for rel, (no, s) in sorted(sensors.items()):
                for where, lines in other_corpus:
                    for i, line in enumerate(lines, 1):
                        if s in line:
                            self.add("sensor_not_unique", where, i,
                                     "contains the sensor of %s (line %d)" % (rel, no))
            for where, lines in other_corpus:
                if not where.endswith(".md") or "/%s/" % DOCUMENTS not in where:
                    continue
                nonblank = [l for l in lines if l.strip()]
                if not nonblank:
                    continue
                s = nonblank[-1].strip()
                for rel, own in corpus:
                    for i, line in enumerate(own, 1):
                        if s in line:
                            self.add("sensor_not_unique", rel, i,
                                     "contains the sensor of %s (another case)" % where)

    def _other_corpus(self, other):
        base = paths.case_dir(other, self.env)
        docs = paths.cases_repo_path(base / DOCUMENTS, self.env) + "/"
        out = []
        for mode, rel in self.src.entries(base):
            is_doc = rel.startswith(docs) and rel.endswith(".md") and "/" not in rel[len(docs):]
            if mode not in (FILE_MODE, "100755") or not (is_doc or rel.endswith("/TASK.md")):
                continue
            data = self.src.read(self.env_path(rel))
            if data is not None:
                out.append((rel, _lines(data.decode("utf-8", "replace"))))
        return out

    def _sensor_patterns(self, sensors):
        items = sorted(sensors.items())
        for a in range(len(items)):
            for b in range(a + 1, len(items)):
                (fa, (_, sa)), (fb, (nb, sb)) = items[a], items[b]
                why = []
                wa, wb = (sa.split() or [""])[0].lower(), (sb.split() or [""])[0].lower()
                if wa == wb or wa[:6] == wb[:6]:
                    why.append("leading word %r" % wa)
                ka, kb = _keywords(sa), _keywords(sb)
                if ka & kb:
                    why.append("keyword(s) %s" % ", ".join(sorted(ka & kb)))
                pa, pb = _shape(sa), _shape(sb)
                if pa[0] == pb[0]:
                    why.append("punctuation template %r" % pa[0])
                if pa[1] and pa[1] == pb[1]:
                    why.append("digit-group shape %s" % (pa[1],))
                if why:
                    self.add("sensor_pattern", fb, nb, "shares a pattern with the sensor of %s: %s"
                             % (fa, "; ".join(why)))


def _share_count_differs(m, shares):
    """Whether the :data:`SHARES_RE` match ``m`` names a count other than ``shares``.

    A count in millions or billions must match to two decimal places of its
    unit (the prototype's tolerance). A bare count under a million is not
    taken as a share count ("100 shares per lot").
    """
    number = m.group(1).replace(",", "")
    unit = m.group(2)
    if unit is None:
        if "." in number or int(number) < 10 ** 6:
            return False
        return int(number) != shares
    scale = _SHARE_UNITS[unit.lower()]
    return abs(float(number) * scale - shares) > 0.006 * scale


# A count labelled as shares in issue: a Markdown table row or "Shares in issue: 4,000,000".
SHARE_LABEL_RE = re.compile(r"\bshares\s+(?:in\s+issue|outstanding)\b", re.I)
NOT_IN_ISSUE_RE = re.compile(r"\b(?:weighted|average|diluted|treasury)\b", re.I)
SHARE_PROSE_RE = re.compile(
    r"\bshares\s+(?:in\s+issue|outstanding)\b(\s*\([^)]*\))?\s*"
    r"(?::|=|\bwere\b|\bwas\b|\bof\b|\bis\b|\bare\b|\bstood\s+at\b|\btotall?ed\b)\s*"
    r"([0-9][0-9,]*(?:\.[0-9]+)?)\s*(million|mn|m|billion|bn)?\b", re.I)
_CELL_NUMBER_RE = re.compile(r"([0-9][0-9,]*(?:\.[0-9]+)?)\s*(million|mn|m|billion|bn)?", re.I)
_SEPARATOR_CELL_RE = re.compile(r":?-+:?")
_YEAR_IN_CELL_RE = re.compile(r"(?:19|20)[0-9]{2}")


def _unit_of(label):
    """The scale a table label or header names: (m), millions, (bn), (000s), thousands; else None."""
    low = label.lower()
    if re.search(r"\b(?:bn|billions?)\b", low):
        return 10 ** 9
    if re.search(r"\b(?:m|mn|millions?)\b", low):
        return 10 ** 6
    if re.search(r"(?<![0-9,.])'?000s?'?(?![0-9])|\bthousands?\b", low):
        return 10 ** 3
    return None


def _count_differs(number, unit, scales, shares):
    """Whether ``number`` (text) in ``unit`` (or else any of ``scales``) differs from ``shares``.

    Scaled counts match to two decimals of their unit, as in :func:`_share_count_differs`.
    """
    value = float(number.replace(",", ""))
    if unit is not None:
        scales = [_SHARE_UNITS[unit.lower()]]
    return all(abs(value * scale - shares) > (0 if scale == 1 else 0.006 * scale)
               for scale in scales)


def _cells(line):
    return [c.strip().strip("*").strip() for c in line.strip().strip("|").split("|")]


def _labelled_share_counts(lines, shares):
    """``(line number, line, what was found)`` for each labelled share count that differs.

    A Markdown table row whose label (first cell) names shares in issue or
    outstanding (not weighted, average, diluted or treasury) is checked in
    one column: the one whose header holds the latest year, or, if the
    header has no years, the last numeric cell. Earlier years may differ
    (buybacks, issues). The unit comes from the cell (``4.1m``), the label
    (``(m)``, ``(000s)``, ``millions``) or the header's first cell (where a
    raw count also passes, since that unit may be about money); a count with
    no unit anywhere is compared as is. Prose of the form ``Shares in
    issue: 4,000,000`` (or ``... were``, ``of``, ``stood at``) is checked too.
    """
    out = []
    header = None
    for i, line in enumerate(lines):
        if not line.lstrip().startswith("|"):
            header = None
            for m in SHARE_PROSE_RE.finditer(line):
                if NOT_IN_ISSUE_RE.search(line[max(0, m.start() - 30):m.start()]):
                    continue
                scale = _unit_of(m.group(1) or "") or 1
                if _count_differs(m.group(2), m.group(3), [scale], shares):
                    out.append((i + 1, line, repr(m.group(0))))
            continue
        cells = _cells(line)
        if all(_SEPARATOR_CELL_RE.fullmatch(c) for c in cells if c) and any(cells):
            header = _cells(lines[i - 1]) if i and lines[i - 1].lstrip().startswith("|") else None
            continue
        label = cells[0]
        if not SHARE_LABEL_RE.search(label) or NOT_IN_ISSUE_RE.search(label):
            continue
        numbers = [(j, _CELL_NUMBER_RE.fullmatch(c)) for j, c in enumerate(cells) if j]
        numbers = [(j, m) for j, m in numbers if m]
        if not numbers:
            continue
        years = {}
        for j, _ in numbers:
            found = _YEAR_IN_CELL_RE.findall(header[j]) if header and j < len(header) else []
            if found:
                years[j] = int(found[-1])
        if years:
            col = max(years, key=years.get)
            m = dict(numbers)[col]
        else:
            col, m = numbers[-1]
        # A header unit ("SEK million") may be about money, so a raw count also passes under it.
        own, head = _unit_of(label), (_unit_of(header[0]) if header else None)
        scales = [own] if own else ([head, 1] if head else [1])
        if _count_differs(m.group(1), m.group(2), scales, shares):
            out.append((i + 1, line, "%r (column %d of %r)" % (cells[col], col + 1, label)))
    return out


def _keywords(sensor):
    low = sensor.lower()
    return {k for k in SENSOR_KEYWORDS if re.search(r"(?<!\w)" + re.escape(k) + r"(?!\w)", low)}


def _shape(sensor):
    """Punctuation template and digit-group shape of a sensor."""
    return re.sub(r"[A-Za-z0-9 ]+", "", sensor), tuple(len(g) for g in re.findall(r"[0-9]+", sensor))


def check(case_id, env=None, ref=False):
    """Run every rule on ``case_id``; returns ``(violations, sizes, source label)``.

    ``sizes`` maps each report's repo path to ``(words, characters)``.
    Raises :class:`CaseError` if the case cannot be read.
    """
    checker = _Checker(case_id, env, ref)
    violations = checker.run()
    return violations, checker.sizes, checker.src.label


# -- CLI -------------------------------------------------------------------------------

def configure(parser):
    parser.add_argument("case", help="case ID (cases/<case>/)")
    parser.add_argument("--json", action="store_true",
                        help="print the violations as a JSON list of {rule, file, line, detail}")
    parser.add_argument("--ref", action="store_true",
                        help="read the case at MUNGER_CASES_REF instead of the working copy")


def run(args):
    try:
        violations, sizes, label = check(args.case, ref=args.ref)
    except CaseError as exc:
        print("rig check: %s" % exc, file=sys.stderr)
        return 1
    if args.json:
        print(json.dumps([v.as_dict() for v in violations], indent=2))
    else:
        print("%s (%s)" % (args.case, label))
        width = max([len("report")] + [len(r.rsplit("/", 1)[-1]) for r in sizes])
        print("  %-*s %8s %8s" % (width, "report", "words", "chars"))
        for rel, (words, chars) in sorted(sizes.items()):
            print("  %-*s %8d %8d" % (width, rel.rsplit("/", 1)[-1], words, chars))
        print("  %-*s %8d %8d" % (width, "total", sum(w for w, _ in sizes.values()),
                                  sum(c for _, c in sizes.values())))
        if violations:
            print("%d violation%s:" % (len(violations), "" if len(violations) == 1 else "s"))
            for v in violations:
                where = v.file if v.line is None else "%s:%d" % (v.file, v.line)
                print("  [%s] %s: %s" % (v.rule, where, v.detail))
        else:
            print("no violations")
    return 1 if violations else 0
