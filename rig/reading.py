"""Reading and verdict diagnostics of the final report (#49; #20 stories
24-26). None has a vote in the outcome.

**The runs.** The main test only: run numbers 1..``runs_per_case`` of every
frozen case, per arm, as ``final.compute`` scored them (``per_case``).
Confirmation runs are left out.

**Per arm** (public):

- ``full_read_rate`` and ``mean_line_share``: each run's full-read rate and
  mean line share (rig/fullread.py: lines attributed per tool call, so a
  summary repeating another report's table does not count as reading it),
  averaged over the case's runs, then over cases (equal weights, as read
  coverage is).
- ``verdict_hit_rate``: hits / (hits + misses), pooled over the arm's runs;
  a verdict that is ``missing`` or ``invalid`` (rig/verdict.py) is neither
  and is counted on its own (``verdict_missing``, ``verdict_invalid``).
  ``null`` when no run has a valid verdict. Verdicts are read again from
  each run's ``answer.md`` (``final`` does not keep them).

**Secondary metric** (public; #106, pre-registered in PREREG.md, no vote):
the defensible-verdict hit rate, paired by case as the primary metric is. A
run scores 1 if its verdict is in the case's defensible set, else 0 (a
``missing`` or ``invalid`` verdict is not a defensible one); a case's score
is the mean over its runs; ``baseline_mean`` and ``treatment_mean`` are the
means over cases; ``mean_lift`` is the mean per-case difference (treatment
minus baseline); ``p`` is ``stats.sign_flip_p`` on those differences (exact,
one-sided, treatment > baseline); ``improved``/``worse``/``flat`` count the
cases. Exact fractions until published.

**Skips** (public): a report is skipped in a run when the scorer finds its
sensor in no tool result (``reports_unread``, the outcome's own measure).
Counted over report-runs, per arm: ``count`` (runs x cases with a report
there), ``skipped`` and ``skip_rate``, by report position (1-based, answer-key
order; positions no case has are left out) and by length bucket (every
bucket in :data:`LENGTH_BUCKETS`, ``skip_rate`` ``null`` when empty). A
report's length is its word count (``len(text.split())``, as ``rig check``
counts), at the answer key's ``case_tree``.

**Public** is aggregates only: no report name, no case, no verdict of any
case. **Private** (``results.json``'s ``final`` entry, ``reading``): the same
aggregates plus, per run, its verdict and hit, and per report its file name,
position, words, bucket, read, line share and full read.

Errors are :class:`ReadingError` (a ``report.ReportError``): ``final``
refuses and writes nothing. Not a RUNNER_FILES module.
"""

import collections
from fractions import Fraction

from rig import leak, paths, report, rule, score, stats, verdict

ARMS = ("baseline", "treatment")
LENGTH_BUCKETS = leak.LENGTH_BUCKETS  # <2k, 2-5k, 5-10k words
MAX_REPORT_WORDS = 10000  # rig check's limit; the last bucket ends there
MAX_POSITION = leak.MAX_POSITION


class ReadingError(report.ReportError):
    """The diagnostics could not be computed."""


def length_bucket(words):
    """The length bucket of a report of ``words`` words."""
    if words < 2000:
        return "<2k"
    if words < 5000:
        return "2-5k"
    if words <= MAX_REPORT_WORDS:
        return "5-10k"
    raise ReadingError("a report has %s words, over rig check's 10,000-word limit: it has no "
                       "length bucket" % "{:,}".format(words))


def _mean(values):
    values = list(values)
    return sum(values) / len(values)


def _rate(part, whole):
    return part / whole if whole else None


def _reports(key, env):
    from rig import fullread
    try:
        dossier = dict(fullread.load_dossier(key, env))
    except score.ScoreError as exc:
        raise ReadingError("case %s: %s" % (key["case_id"], exc))
    out = []
    for i, r in enumerate(key["reports"], 1):
        if i > MAX_POSITION:
            raise ReadingError("case %s has more than %d reports: positions stop at %d"
                               % (key["case_id"], MAX_POSITION, MAX_POSITION))
        words = len(dossier[r["file"]].split())
        try:
            bucket = length_bucket(words)
        except ReadingError as exc:
            raise ReadingError("case %s, position %d: %s" % (key["case_id"], i, exc))
        out.append({"file": r["file"], "position": i, "words": words, "length_bucket": bucket})
    return out


def _run(run, case_id, arm, key, layout, env):
    from rig import fullread
    run_dir = paths.run_dir(run["run_id"], env)
    try:
        fr = fullread.full_read_run(run_dir, env=env)
        v = verdict.read_verdict(paths.run_answer_file(run_dir))
    except score.ScoreError as exc:
        raise ReadingError("run %s: %s" % (run["run_id"], exc))
    except OSError as exc:
        raise ReadingError("run %s: cannot read its answer: %s" % (run["run_id"], exc))
    shares = {x["file"]: x for x in fr["reports"]}
    unread = set(run["reports_unread"])
    return {
        "run_id": run["run_id"], "arm": arm, "case_id": case_id,
        "run_number": run["run_number"], "verdict": v,
        "verdict_hit": verdict.verdict_hit(v, key["defensible_verdicts"]),
        "full_read_rate": fr["full_read_rate"], "mean_line_share": fr["mean_line_share"],
        "reports": [dict(r, read=r["file"] not in unread,
                         line_share=shares[r["file"]]["line_share"],
                         full_read=shares[r["file"]]["full_read"]) for r in layout],
    }


def _arm_summary(runs, cases):
    by_case = collections.defaultdict(list)
    for r in runs:
        by_case[r["case_id"]].append(r)
    hits = sum(r["verdict_hit"] is True for r in runs)
    misses = sum(r["verdict_hit"] is False for r in runs)
    return collections.OrderedDict([
        ("runs", len(runs)),
        ("full_read_rate", _mean(_mean(r["full_read_rate"] for r in by_case[c]) for c in cases)),
        ("mean_line_share", _mean(_mean(r["mean_line_share"] for r in by_case[c])
                                  for c in cases)),
        ("verdict_hit_rate", _rate(hits, hits + misses)),
        ("verdict_hits", hits), ("verdict_misses", misses),
        ("verdict_missing", sum(r["verdict"] == verdict.MISSING for r in runs)),
        ("verdict_invalid", sum(r["verdict"] == verdict.INVALID for r in runs)),
    ])


def _secondary(runs, cases):
    """The pre-registered secondary metric (see the module docstring)."""
    means = {}
    for a in ARMS:
        per_case = []
        for c in cases:
            hits = [Fraction(int(r["verdict_hit"] is True)) for r in runs
                    if r["arm"] == a and r["case_id"] == c]
            per_case.append(sum(hits) / len(hits))
        means[a] = per_case
    diffs = [t - b for b, t in zip(means["baseline"], means["treatment"])]
    return collections.OrderedDict([
        ("metric", rule.SECONDARY_METRIC), ("n_cases", len(cases)),
        ("baseline_mean", float(sum(means["baseline"]) / len(cases))),
        ("treatment_mean", float(sum(means["treatment"]) / len(cases))),
        ("mean_lift", float(sum(diffs) / len(diffs))),
        ("p", stats.sign_flip_p([float(d) for d in diffs])),
        ("improved", sum(d > 0 for d in diffs)), ("worse", sum(d < 0 for d in diffs)),
        ("flat", sum(d == 0 for d in diffs)),
    ])


def _skips(runs, field, values):
    rows = []
    for value in values:
        row = collections.OrderedDict([(field, value)])
        for a in ARMS:
            cells = [p for r in runs if r["arm"] == a for p in r["reports"] if p[field] == value]
            skipped = sum(not p["read"] for p in cells)
            row[a] = collections.OrderedDict([("count", len(cells)), ("skipped", skipped),
                                              ("skip_rate", _rate(skipped, len(cells)))])
        rows.append(row)
    return rows


def compute(result, env=None):
    """The diagnostics of ``final.compute``'s ``result`` (its ``cases``,
    ``per_case`` and ``keys``): ``{"baseline", "treatment", "skips"}`` (the
    public part) and ``"runs"`` (private). Raises :class:`ReadingError`."""
    cases = result["cases"]
    runs = []
    for c in cases:
        key = result["keys"][c]
        layout = _reports(key, env)
        for a in ARMS:
            for run in result["per_case"][c][a]:
                runs.append(_run(run, c, a, key, layout, env))
    positions = sorted({p["position"] for r in runs for p in r["reports"]})
    out = collections.OrderedDict()
    for a in ARMS:
        out[a] = _arm_summary([r for r in runs if r["arm"] == a], cases)
    # Rule margin pre-registers no secondary metric: defensible verdicts vote
    # there, as guard G2 (#132).
    if result.get("rule") != "margin":
        out["secondary"] = _secondary(runs, cases)
    out["skips"] = collections.OrderedDict([
        ("by_position", _skips(runs, "position", positions)),
        ("by_length_bucket", _skips(runs, "length_bucket", LENGTH_BUCKETS))])
    out["runs"] = runs
    return out


def public(diagnostics):
    """The ``reading`` entry of ``results.public.json``: aggregates only."""
    return collections.OrderedDict((k, diagnostics[k]) for k in ARMS + ("secondary", "skips")
                                   if k in diagnostics)


def private(diagnostics):
    """The ``reading`` entry of the private ``results.json`` ``final`` entry."""
    return dict(public(diagnostics), runs=diagnostics["runs"])


def _pct(x):
    return "n/a" if x is None else "%.1f%%" % (100 * x)


def _cell(c):
    return "%d of %d (%s)" % (c["skipped"], c["count"], _pct(c["skip_rate"]))


def render(result):
    """RESULT.md's ``reading`` section."""
    d = result["reading"]
    lines = ["## Reading and verdicts", "",
             "Diagnostics only: none has a vote in the outcome. The main test's runs "
             "(%d per case and arm); confirmation runs are left out." % result["runs_per_case"],
             "",
             "Full-read rate: the share of a run's reports shown to the agent in full; mean "
             "line share: the share of each report's content lines shown. Lines are "
             "attributed per tool call, each result to the one report it matches most. Both "
             "are averaged over a case's runs, then over cases. Verdict-set hit rate: "
             "answers whose verdict is in the case's defensible set, out of the answers "
             "with a valid verdict; a missing or invalid verdict is counted apart.", "",
             "| Arm | Runs | Full-read rate | Mean line share | Verdict-set hit rate | Hits | "
             "Misses | Missing | Invalid |", "|---|---|---|---|---|---|---|---|---|"]
    for a in ARMS:
        s = d[a]
        lines.append("| %s | %d | %s | %s | %s | %d | %d | %d | %d |"
                     % (a.capitalize(), s["runs"], _pct(s["full_read_rate"]),
                        _pct(s["mean_line_share"]), _pct(s["verdict_hit_rate"]),
                        s["verdict_hits"], s["verdict_misses"], s["verdict_missing"],
                        s["verdict_invalid"]))
    sec = d.get("secondary")
    if sec is None:
        lines += ["", "Rule margin has no secondary metric: defensible verdicts vote as guard "
                  "G2 (see ## Guards)."]
    else:
        lines += ["", "### Secondary metric: defensible-verdict hit rate", "",
                  "Pre-registered in PREREG.md; no vote in the outcome. A run scores 1 if its "
                  "verdict is in the case's defensible set, else 0 (a missing or invalid "
                  "verdict included); a case's score is the mean over its runs, paired by case "
                  "as the primary metric is.", "",
                  "- Baseline %s, treatment %s over %d cases: mean lift %s points."
                  % (_pct(sec["baseline_mean"]), _pct(sec["treatment_mean"]), sec["n_cases"],
                     report.points(sec["mean_lift"], sign=True)),
                  "- Exact one-sided sign-flip test (treatment > baseline): p = %s; improved "
                  "%d, worse %d, flat %d." % (report.p_text(sec["p"]), sec["improved"],
                                             sec["worse"], sec["flat"])]
    lines += ["", "### Skips", "",
              "A report is skipped in a run when its sensor is in no tool result (as read "
              "coverage counts). Report-runs skipped, by position in the dossier and by "
              "length in words.", "",
              "| Position | Baseline skipped | Treatment skipped |", "|---|---|---|"]
    for row in d["skips"]["by_position"]:
        lines.append("| %d | %s | %s |" % (row["position"], _cell(row["baseline"]),
                                            _cell(row["treatment"])))
    lines += ["", "| Length | Baseline skipped | Treatment skipped |", "|---|---|---|"]
    for row in d["skips"]["by_length_bucket"]:
        lines.append("| %s | %s | %s |" % (row["length_bucket"], _cell(row["baseline"]),
                                            _cell(row["treatment"])))
    return "\n".join(lines)
