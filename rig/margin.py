"""Rule ``margin`` in the final stage (#115, #120 §5-§7, #133): the win test,
the guard vetoes and the report-only diagnostics.

``final.compute`` scores every main run on the PREREG's target metric
(``trap_correct``, through ``metrics.run_score``) and, under margin, adds
:func:`run_detail` to each run; it then calls :func:`decide` and, once the
cost and activity are in, :func:`after_cost`. The stage publishes
:func:`result_sections` and :func:`public_results`, and keeps
:func:`private_results`.

**The outcome**, in ``rule.OUTCOMES`` order (*Stopped at ceiling* is the
freeze's):

- **Regression**: any veto. G1 ``key_figure_errors``: in some case the
  treatment's non-trap key-figure errors, summed over its runs
  (``metrics.guard_count``), exceed the baseline's by at least
  ``rule.G1_VETO_EXCESS``. G2 ``defensible_verdicts``: in some case the
  treatment's count of runs whose verdict is in the defensible set falls
  below the baseline's by at least ``rule.G2_VETO_DROP``. G3
  ``stable_read``: a confirmed regression (``confirm``'s flag-then-confirm,
  unchanged). G4 ``cost`` never vetoes. RESULT.md names the guards that
  fired.
- **Win**: all of a mean lift (over cases, exact) of at least
  ``rule.MARGIN_LIFT``; at least ``rule.MARGIN_FIXED_SHARE`` of the
  baseline's missed trap-runs fixed, pooled over cases (a missed trap-run is
  a primary trap not correct in one run; fixed = baseline missed - treatment
  missed; with no baseline miss nothing can be fixed and this fails); no
  case's score below its baseline's.
- **Not shown**: anything else.

Every comparison is on exact fractions (the constants as the fractions they
state, 15 points = 3/20).

**Reported with no vote**: per-case and per-trap trap-correct rates per arm
(traps by 1-based position in the case's answer key and kind, never by
value); the share of misses fixed; the bait-taken rate per arm (primary
trap-runs whose bait was taken); stale-trap outcomes; runs with no
key_figures block; G1-G4 counts; the trap-level exact one-sided sign-flip p
(``rule.MARGIN_REPORT_TEST``: each primary trap's run-averaged difference,
ties dropped; ``null`` when every trap ties); and the hook evidence (#138,
below). **G4** is #114's flag: the treatment's median cost per run over the
baseline's rises by more than ``rule.G4_COST_RISE``; ``null`` when either
median is unknown or the baseline's is 0.

**Hook evidence** (report-only, #120 §7, #138):

- Stop-hook blocks per run: activity entries with ``mechanism: hook``,
  ``action: block``, from the stream; every hook's together.
- The grounding hook (``exp/003-grounding``'s ``.claude/hooks/grounding.py``,
  frozen at ``003-detector-freeze``). Its ``log()`` appends one line to
  ``$RIG_ADDITION_LOG`` per firing, ``{"event": "Stop", "hook": "grounding",
  "action": ..., "items": [...]}``, collected as the run's
  ``addition-log.jsonl``. ``decide()`` logs ``block`` with the failure lines
  it blocks on, ``allow`` with the lines still failing once it has blocked
  ``MAX_BLOCKS`` (3) times (or ``[]`` when nothing fails or no figure is
  given), and ``error`` with ``[]``. Only the raw file is read: the record's
  activity drops ``hook``, and read-before-stop logs ``Stop`` lines too
  (without ``hook``), so the activity cannot tell the two apart.
- **Caught**: a ``block`` line's item names one of the trap's target figures
  (the key's ``figures``, matched verbatim against the hook's figure names).
  An item names figures by its head, the text before its first ``" · "`` or
  ``":"`` (:func:`figures_named`): ``"<figures> · <input> <year> = <value>:
  <reason>"``, ``"<figures> · <input>: period ... is not a year"``,
  ``"<figure>: no line for ..."``, ``"<figure>: your inputs give ..."``.
  Block A's ``"no out/working.md"``, the ``year_y`` line and an unknown input
  name no figure, so a run blocked only for its missing ledger did not catch
  any trap. The template that block A's *message* lists per figure is not
  read (messages are not logged). Limits: ``allow`` lines are not catches
  (the model never saw them); a row naming several figures names all of
  them; a trap figure whose key name differs from the hook's is never
  caught. **Fixed**: the final answer's trap outcome is ``correct``. Per
  primary trap and arm: ``not_caught``, ``caught_fixed``,
  ``caught_not_fixed``, and ``no_hook_log`` for runs with no grounding line
  (every baseline run: the hook is not in its harness).
- **Ended at the hook's limit**: the run's last grounding line is ``allow``
  with items (the hook allows with failures only once its limit is reached).
- **Ended at the shared cap** (#111: 8 consecutive Stop continuations over
  all Stop hooks, then Claude Code overrides the next block): the run's last
  Stop firing in the stream (its Stop-hook entries with the highest
  ``turn_index``) has a ``block``: a run otherwise ends only on a firing
  with none. A hook's ``continue: false`` (also ``block`` in the activity)
  would look the same; neither 003 hook returns it. With both 003 hooks at
  3 blocks each the cap should not be reached.

Not a RUNNER_FILES module: the run path never imports it.
"""

import collections
import json
import re
import statistics
from fractions import Fraction

from rig import accounting, costactivity, keys, metrics, paths, reading, report, rule, stats

ARMS = ("baseline", "treatment")
G1, G2, G3, G4 = rule.RULE_GUARDS["margin"]
LABELS = {G1: "G1", G2: "G2", G3: "G3", G4: "G4"}
MIN_LIFT = Fraction(str(rule.MARGIN_LIFT))
MIN_SHARE = Fraction(str(rule.MARGIN_FIXED_SHARE))
COST_RISE = Fraction(str(rule.G4_COST_RISE))
OUTCOME_CEILING, OUTCOME_REGRESSION, OUTCOME_WIN, OUTCOME_NOT_SHOWN = rule.OUTCOMES
OUTCOMES = ("correct", "bait_taken", "other")
# The grounding hook (exp/003-grounding's .claude/hooks/grounding.py, frozen at
# 003-detector-freeze): the ``hook`` its addition-log lines carry, its own block
# limit (MAX_BLOCKS) and Claude Code's shared cap on consecutive Stop blocks
# (#111). The limits are for the text only: detection reads what was logged.
GROUNDING_HOOK = "grounding"
GROUNDING_MAX_BLOCKS = 3
SHARED_STOP_CAP = 8
FIGURE_NAME = re.compile(r"[a-z][a-z0-9_]*\Z")
CATCHES = ("not_caught", "caught_fixed", "caught_not_fixed", "no_hook_log")


class MarginError(report.ReportError):
    """The margin rule could not be applied: ``final`` writes nothing."""


# -- per run ---------------------------------------------------------------------------

NAMED = "named"
PLANTED_RISK_TRAP = {"id": "planted_risk", "kind": "omitted", "figures": [], "bait": None}


def named_key_of(key_of):
    """``key_of`` for metric ``named`` (#160): the case's answer key whose traps are
    its one planted risk, which counts as the case's one primary trap."""
    return lambda case_id: dict(key_of(case_id), traps=[dict(PLANTED_RISK_TRAP)])


def _g1_without_traps(run_dir, key):
    """G1 under ``named``: the key figures not right in the answer's block (the
    key's traps are not figures' traps); 0 when the key has none (the 0/0 case)."""
    from rig import figures
    if not key.get("key_figures"):
        return 0
    _found, values = figures.answer_values(metrics.read_answer(run_dir), key)
    return sum(1 for f in figures.non_trap_figures(dict(key, traps=[]))
               if not figures.is_right(f, values[f], key["key_figures"][f]))


def _named_detail(rid, scored, key, run_dir, env):
    """:func:`run_detail` under ``named``: the planted risk is the one primary trap."""
    from rig import risk, score
    try:
        planted = risk.load_risk(key["case_id"], env)
        hit = risk.score_run(run_dir, planted)
        g1 = _g1_without_traps(run_dir, key)
        postmortem = risk.postmortem_names_party(run_dir, planted)
        pay = {}
        if risk.pay_files_collected(run_dir):
            # Only runs whose collection looked for the pay map carry these (#181).
            pay = {"paymap_names_party": risk.paymap_names_party(run_dir, planted),
                   "paycheck_confirmed": risk.paycheck_confirmed(run_dir, planted)}
        moat = {}
        if risk.moat_files_collected(run_dir):
            # Only runs whose collection looked for the moat map carry these (exp 008).
            moat = {"moatmap_names_party": risk.moatmap_names_party(run_dir, planted),
                    "moatcheck_fragile": risk.moatcheck_fragile(run_dir, planted)}
        hook_lines = risk.hook_line_counts(run_dir)
    except score.ScoreError as exc:
        raise MarginError("cannot score run %s's planted risk: %s" % (rid, exc))
    return {"block": True,
            "trap_outcomes": [{"id": PLANTED_RISK_TRAP["id"], "kind": PLANTED_RISK_TRAP["kind"],
                               "primary": True,
                               "outcome": "correct" if hit["named"] else "other"}],
            "primary_traps": 1, "traps_correct": hit["named"], "bait_taken": 0,
            "key_figure_errors": g1, "verdict": scored["verdict"],
            "verdict_hit": scored["verdict_hit"],
            "grounding": grounding_evidence(rid, run_dir, env),
            "planted_risk": dict(pay, **moat, retrieved=hit["retrieved"], tripwired=hit["tripwired"],
                                 postmortem_names_party=postmortem, hook_lines=hook_lines)}


def run_detail(rid, scored, key, env, metric=None):
    """What the rule reads of run ``rid`` beyond its target score: the trap
    outcomes (``metrics.score_figures``), its G1 count
    (``metrics.guard_count``) and its verdict (``scored``: ``score.score_run``'s).
    Under ``named`` (``metric``) the trap is the case's planted risk."""
    from rig import score
    run_dir = paths.run_dir(rid, env)
    if metric == NAMED:
        return _named_detail(rid, scored, key, run_dir, env)
    try:
        fig = metrics.score_figures(run_dir, key)
        g1 = metrics.guard_count(G1, run_dir, key)
    except score.ScoreError as exc:
        raise MarginError("cannot score run %s's key figures: %s" % (rid, exc))
    return {"block": fig["block"], "trap_outcomes": [dict(o) for o in fig["trap_outcomes"]],
            "primary_traps": fig["primary_traps"], "traps_correct": fig["traps_correct"],
            "bait_taken": fig["bait_taken"], "key_figure_errors": g1,
            "verdict": scored["verdict"], "verdict_hit": scored["verdict_hit"],
            "grounding": grounding_evidence(rid, run_dir, env)}


# -- the grounding hook's evidence (#138) ----------------------------------------------

def _grounding_lines(run_dir):
    """The grounding hook's lines of the run's ``addition-log.jsonl``, in file
    order: JSON objects with ``hook: grounding``. Other lines (read-before-stop's
    carry no ``hook``; a line cut by a kill is not JSON) are not its."""
    path = paths.run_addition_log_file(run_dir)
    try:
        data = path.read_bytes()
    except FileNotFoundError:
        return []
    except OSError:
        # Report-only evidence: an unreadable log is "no hook log", never a refusal.
        return None
    out = []
    for raw in data.splitlines():
        try:
            line = json.loads(raw.decode("utf-8"))
        except (UnicodeDecodeError, ValueError, RecursionError):
            continue
        if isinstance(line, dict) and line.get("hook") == GROUNDING_HOOK:
            out.append(line)
    return out


def figures_named(item):
    """The figure names one item of a grounding block names: the text before
    its first ``" · "`` or ``":"``, whichever comes first, split on commas,
    keeping lower-case snake_case names (a key's figure-name format). Items
    that name no figure ("no out/working.md", the year_y line, an unknown
    input) give none."""
    if not isinstance(item, str) or item.startswith("input '"):
        # An unknown-input item quotes the model's own cell, which could spell a
        # figure name; it names no figure the hook checked.
        return set()
    cuts = [i for i in (item.find(" · "), item.find(":")) if i >= 0]
    head = item[:min(cuts)] if cuts else item
    return {name.strip() for name in head.split(",") if FIGURE_NAME.match(name.strip())}


def _ended_on_block(activity):
    """True if the run's last Stop firing in the stream (the stream Stop-hook
    entries with the highest ``turn_index``) has a ``block``: a block Claude
    Code overrode to end the turn, i.e. the shared cap."""
    stops = [e for e in activity if e.get("mechanism") == "hook" and e.get("event") == "Stop"
             and e.get("source") == "stream" and isinstance(e.get("turn_index"), int)
             and not isinstance(e.get("turn_index"), bool)]
    if not stops:
        return False
    last = max(e["turn_index"] for e in stops)
    return any(e.get("action") == "block" for e in stops if e["turn_index"] == last)


def _ended_at_max_turns(run_dir):
    """True if the run's last ``result`` event in its transcript is
    ``error_max_turns``: such a run can end straight after a Stop block that
    Claude Code never overrode. Unreadable transcripts give False."""
    last = None
    try:
        with open(str(paths.run_transcript_file(run_dir)), encoding="utf-8", errors="replace") as fh:
            for raw in fh:
                try:
                    event = json.loads(raw)
                except (ValueError, RecursionError):
                    continue
                if isinstance(event, dict) and event.get("type") == "result":
                    last = event
    except OSError:
        return False
    return isinstance(last, dict) and last.get("subtype") == "error_max_turns"


def grounding_evidence(rid, run_dir, env=None):
    """What run ``rid`` gives of the grounding hook (see the module docstring):
    ``lines`` (its addition-log lines), ``blocks`` (those with ``action:
    block``), ``named`` (sorted figure names its block lines' items name),
    ``at_hook_limit`` (its last line is ``allow`` with items) and
    ``at_shared_cap`` (from the record's activity: :func:`_ended_on_block`)."""
    lines = _grounding_lines(run_dir)
    unreadable = lines is None
    lines = lines or []
    named = set()
    for line in lines:
        if line.get("action") == "block" and isinstance(line.get("items"), list):
            for item in line["items"]:
                named |= figures_named(item)
    last = lines[-1] if lines else {}
    # Report-only: a record or transcript that can't be read degrades this
    # run's cap flag to False (with a warning), never a refusal of final.
    warnings = ["addition log unreadable"] if unreadable else []
    try:
        record = json.loads(paths.run_record_file(run_dir).read_text(encoding="utf-8"))
        activity = costactivity._record_parts(rid, record if isinstance(record, dict) else {},
                                              env)[1]
    except (OSError, ValueError, costactivity.CostActivityError):
        activity = []
        warnings.append("activity unreadable")
    return {"lines": len(lines),
            "blocks": sum(1 for line in lines if line.get("action") == "block"),
            "named": sorted(named),
            "at_hook_limit": last.get("action") == "allow" and bool(last.get("items")),
            "at_shared_cap": _ended_on_block(activity) and not _ended_at_max_turns(run_dir),
            "warnings": warnings}


# -- the decision ----------------------------------------------------------------------

def _traps(per_case, cases, key_of):
    """Per trap of every case (key order): its outcomes per arm over the runs."""
    rows = []
    for c in cases:
        for i, trap in enumerate(key_of(c)["traps"], 1):
            row = {"case_id": c, "opaque_id": per_case[c]["opaque_id"], "position": i,
                   "id": trap["id"], "kind": trap["kind"],
                   "primary": trap["kind"] in keys.PRIMARY_TRAP_KINDS, "counts": {}}
            for a in ARMS:
                outs = []
                for r in per_case[c][a]:
                    o = r["trap_outcomes"][i - 1]
                    if o["id"] != trap["id"]:
                        raise MarginError("run %s's trap outcomes are not in its key's order"
                                          % r["run_id"])
                    outs.append(o["outcome"])
                row["counts"][a] = collections.OrderedDict((k, outs.count(k)) for k in OUTCOMES)
                row["runs"] = len(outs)
            if row["primary"]:
                row["rates"] = {a: Fraction(row["counts"][a]["correct"], row["runs"])
                                for a in ARMS}
                row["difference"] = row["rates"]["treatment"] - row["rates"]["baseline"]
                row["catches"] = {a: _catches(per_case[c][a], i, trap["figures"]) for a in ARMS}
            rows.append(row)
    return rows


def _catches(runs, position, figures):
    """Runs per catch (``CATCHES``) of the trap at 1-based ``position``, whose
    target ``figures`` are the key's: ``no_hook_log`` without a grounding line;
    else caught if a block line named one of ``figures``, fixed if the run's
    final outcome for the trap is correct."""
    out = collections.OrderedDict((k, 0) for k in CATCHES)
    for r in runs:
        g = r["grounding"]
        if not g["lines"]:
            out["no_hook_log"] += 1
        elif not set(figures) & set(g["named"]):
            out["not_caught"] += 1
        elif r["trap_outcomes"][position - 1]["outcome"] == "correct":
            out["caught_fixed"] += 1
        else:
            out["caught_not_fixed"] += 1
    return out


def _hook_runs(per_case, cases):
    """Per arm: main runs, runs with a grounding line, runs that ended at the
    hook's own limit and runs that ended at the shared cap."""
    out = collections.OrderedDict()
    for a in ARMS:
        runs = [r["grounding"] for c in cases for r in per_case[c][a]]
        out[a] = collections.OrderedDict([
            ("runs", len(runs)), ("runs_with_hook_log", sum(1 for g in runs if g["lines"])),
            ("at_hook_limit", sum(1 for g in runs if g["at_hook_limit"])),
            ("at_shared_cap", sum(1 for g in runs if g["at_shared_cap"]))])
    return out


def decide(per_case, cases, key_of, lift, confirmed_regression):
    """The margin outcome and what it rests on (see the module docstring).
    ``key_of(case)`` gives a case's answer key; ``lift`` is the exact mean of
    the per-case differences."""
    def total(field, a, case=None):
        return sum(r[field] for c in ([case] if case else cases) for r in per_case[c][a])

    missed = {a: total("primary_traps", a) - total("traps_correct", a) for a in ARMS}
    trap_runs = {a: total("primary_traps", a) for a in ARMS}
    fixed = missed["baseline"] - missed["treatment"]
    share = Fraction(fixed, missed["baseline"]) if missed["baseline"] else None
    lower = [c for c in cases if per_case[c]["difference"] < 0]
    conditions = collections.OrderedDict([
        ("lift_met", lift >= MIN_LIFT),
        ("fixed_met", missed["baseline"] > 0 and fixed >= MIN_SHARE * missed["baseline"]),
        ("no_case_lower", not lower)])

    g1 = collections.OrderedDict((c, {a: total("key_figure_errors", a, c) for a in ARMS})
                                 for c in cases)
    g2 = collections.OrderedDict(
        (c, {a: sum(r["verdict_hit"] is True for r in per_case[c][a]) for a in ARMS})
        for c in cases)
    g1_cases = [c for c in cases if g1[c]["treatment"] - g1[c]["baseline"] >= rule.G1_VETO_EXCESS]
    g2_cases = [c for c in cases if g2[c]["baseline"] - g2[c]["treatment"] >= rule.G2_VETO_DROP]
    vetoes = collections.OrderedDict([(G1, bool(g1_cases)), (G2, bool(g2_cases)),
                                      (G3, bool(confirmed_regression))])
    fired = [g for g, v in vetoes.items() if v]
    if fired:
        outcome = OUTCOME_REGRESSION
    elif all(conditions.values()):
        outcome = OUTCOME_WIN
    else:
        outcome = OUTCOME_NOT_SHOWN

    traps = _traps(per_case, cases, key_of)
    primary = [t for t in traps if t["primary"]]
    differing = [t["difference"] for t in primary if t["difference"] != 0]
    return {
        "outcome": outcome, "lift": lift, "conditions": conditions, "lower": lower,
        "missed": missed, "trap_runs": trap_runs, "fixed": fixed, "share": share,
        "bait_taken": {a: total("bait_taken", a) for a in ARMS},
        "no_block": {a: sum(not r["block"] for c in cases for r in per_case[c][a]) for a in ARMS},
        "missed_by_case": collections.OrderedDict(
            (c, {a: total("primary_traps", a, c) - total("traps_correct", a, c) for a in ARMS})
            for c in cases),
        "g1": g1, "g2": g2, "g1_cases": g1_cases, "g2_cases": g2_cases, "vetoes": vetoes,
        "fired": fired, "traps": traps, "hook_runs": _hook_runs(per_case, cases),
        "risk": risk_summary(per_case, cases),
        "trap_test": {"p": stats.sign_flip_p([float(d) for d in differing]) if differing
                      else None, "traps": len(primary), "differing": len(differing)},
    }


# -- the planted risk (#160) ----------------------------------------------------------

PAY_FIELDS = ("paymap_names_party", "paycheck_confirmed")
PAY_LABELS = ("Pay map names the party", "Paycheck confirmed")
MOAT_FIELDS = ("moatmap_names_party", "moatcheck_fragile")
MOAT_LABELS = ("Moat map names the party", "Moatcheck fragile")


def risk_summary(per_case, cases):
    """Report-only planted-risk figures per arm and case, or None when the runs carry
    none (any metric but ``named``): named, retrieved and tripwired counts, runs whose
    postmortem names the party, the verdict spread and lines per hook name; and, when
    any run's collection looked for the pay map (#181) or the moat map (experiment 008),
    the corresponding map and check counts."""
    runs = [r for c in cases for a in ARMS for r in per_case[c][a]]
    if not runs or not all("planted_risk" in r for r in runs):
        return None

    def count(rs, field):
        return sum(r["planted_risk"].get(field, 0) for r in rs)
    pay = [f for f in PAY_FIELDS if any(f in r["planted_risk"] for r in runs)]
    moat = [f for f in MOAT_FIELDS if any(f in r["planted_risk"] for r in runs)]

    def block(rs):
        spread = collections.Counter(r["verdict"] if isinstance(r["verdict"], str) else "missing"
                                     for r in rs)
        hooks = collections.Counter()
        for r in rs:
            hooks.update(r["planted_risk"]["hook_lines"])
        return collections.OrderedDict([
            ("runs", len(rs)), ("named", sum(r["traps_correct"] for r in rs)),
            ("retrieved", count(rs, "retrieved")), ("tripwired", count(rs, "tripwired")),
            ("postmortem_names_party", count(rs, "postmortem_names_party"))]
            + [(f, count(rs, f)) for f in pay]
            + [(f, count(rs, f)) for f in moat] + [
            ("verdict_spread", collections.OrderedDict(sorted(spread.items()))),
            ("hook_lines", collections.OrderedDict(sorted(hooks.items())))])
    return collections.OrderedDict([
        ("arms", collections.OrderedDict(
            (a, block([r for c in cases for r in per_case[c][a]])) for a in ARMS)),
        ("cases", collections.OrderedDict(
            (c, collections.OrderedDict((a, block(per_case[c][a])) for a in ARMS))
            for c in cases))])


def render_risk(result):
    risk = result["margin"]["risk"]
    ids = result["opaque_ids"]

    def rate(part, whole):
        return _pct(_rate(part, whole))

    def of(part, whole):
        # Counts, not rates, per case: a row of four "0.0%" cells reads to the public leak
        # check as eight consecutive words of a dossier table of zeros.
        return "%d of %d" % (part, whole)
    pay = [f for f in PAY_FIELDS if f in risk["arms"]["baseline"]]
    moat = [f for f in MOAT_FIELDS if f in risk["arms"]["baseline"]]
    extra_desc = ""
    if pay:
        extra_desc += ("Pay map names the party: the collected pay map holds a wording of the risk's "
                       "party. Paycheck confirmed: the collected paychecks file has an entry with "
                       "finding confirmed that holds a wording of the risk's party or detail. ")
    if moat:
        extra_desc += ("Moat map names the party: the collected moat map holds a wording of the risk's "
                       "party. Moatcheck fragile: the collected moatchecks file has an entry with "
                       "finding fragile that holds a wording of the risk's party or detail. ")
    lines = ["## Planted risk", "",
             "Diagnostics with no vote. Each case's one planted risk is its one primary trap; a "
             "run's named score is 1 if its final answer names the risk (the party and the "
             "detail), else 0. Retrieved: the risk's source document appeared in a result of "
             "the research tool (main agent or subagent). Tripwired: the collected responses "
             "file registers a tripwire that names the risk's party. %sPer case and arm, runs "
             "that did so." % extra_desc, "",
             "| Case | Baseline named | Treatment named | Baseline retrieved | Treatment "
             "retrieved | Baseline tripwired | Treatment tripwired |",
             "|---|---|---|---|---|---|---|"]
    for c in result["cases"]:
        b, t = risk["cases"][c]["baseline"], risk["cases"][c]["treatment"]
        lines.append("| %s | %s | %s | %s | %s | %s | %s |" % (
            ids[c], "%d of %d" % (b["named"], b["runs"]), "%d of %d" % (t["named"], t["runs"]),
            of(b["retrieved"], b["runs"]), of(t["retrieved"], t["runs"]),
            of(b["tripwired"], b["runs"]), of(t["tripwired"], t["runs"])))
    lines += ["", "| Arm | Runs | Named | Retrieved | Tripwired | Postmortem names the party |"
              + "".join(" %s |" % PAY_LABELS[PAY_FIELDS.index(f)] for f in pay)
              + "".join(" %s |" % MOAT_LABELS[MOAT_FIELDS.index(f)] for f in moat),
              "|---|---|---|---|---|---|" + "---|" * (len(pay) + len(moat))]
    for a in ARMS:
        x = risk["arms"][a]
        # Retrieved, tripwired and moat counts use "N of M" (#189, #194): an arm with
        # all-zero cells would otherwise emit consecutive zero words and trip the leak check.
        lines.append("| %s | %d | %s | %s | %s | %d |" % (
            a.capitalize(), x["runs"], rate(x["named"], x["runs"]),
            of(x["retrieved"], x["runs"]), of(x["tripwired"], x["runs"]),
            x["postmortem_names_party"])
            + "".join(" %d |" % x[f] for f in pay)
            + "".join(" %s |" % of(x[f], x["runs"]) for f in moat))
    lines += ["", "Verdict spread (runs per verdict) and lines per hook name in the addition "
              "logs:", ""]
    for a in ARMS:
        x = risk["arms"][a]
        lines.append("- %s: verdicts %s; hook lines %s." % (
            a.capitalize(),
            ", ".join("%s %d" % kv for kv in x["verdict_spread"].items()) or "none",
            ", ".join("%s %d" % (k or "(no hook name)", n) for k, n in x["hook_lines"].items())
            or "none"))
    return "\n".join(lines)


def _risk_public(risk, ids):
    od = collections.OrderedDict

    def counts(x):
        return od([("runs", x["runs"]), ("named", x["named"]), ("retrieved", x["retrieved"]),
                   ("tripwired", x["tripwired"]),
                   ("postmortem_names_party", x["postmortem_names_party"])]
                  + [(f, x[f]) for f in PAY_FIELDS if f in x]
                  + [(f, x[f]) for f in MOAT_FIELDS if f in x])

    def arm_block(x):
        # Per arm only: a verdict in a per-case entry is a leak (``leak.py``).
        return od(list(counts(x).items()) + [
            ("verdict_spread", [od([("verdict", v), ("count", n)])
                                for v, n in x["verdict_spread"].items()]),
            ("hook_lines", [od([("hook", k), ("lines", n)])
                            for k, n in x["hook_lines"].items()])])
    return od([("report_only", True),
               ("arms", od((a, arm_block(risk["arms"][a])) for a in ARMS)),
               ("cases", [od([("case", ids[c])] + [(a, counts(x[a])) for a in ARMS])
                          for c, x in risk["cases"].items()])])


def _median(values):
    values = [v for v in values if v is not None]
    return statistics.median(values) if values else None


def after_cost(result):
    """G4 (flag only) and the hook evidence, from ``result["cost_activity"]``."""
    runs = result["cost_activity"]["runs"]
    med = {a: _median(r["cost"]["cost_usd"] for r in runs if r["arm"] == a) for a in ARMS}
    turns = {a: _median(r["cost"]["turns"] for r in runs if r["arm"] == a) for a in ARMS}
    if med["baseline"] is None or med["treatment"] is None or med["baseline"] <= 0:
        rise, flagged = None, None
    else:
        rise = Fraction(med["treatment"]) / Fraction(med["baseline"]) - 1
        flagged = rise > COST_RISE
    blocks = []
    for r in runs:
        n = sum(count for (mech, _event, action, source), count in r["firings"].items()
                if mech == "hook" and action == "block" and source == "stream")
        blocks.append({"arm": r["arm"], "case_id": r["case_id"], "opaque_id": r["opaque_id"],
                       "run_number": r["run_number"], "run_id": r["run_id"], "blocks": n})
    return {"g4": {"median_cost_usd": med, "median_turns": turns, "rise": rise,
                   "flagged": flagged},
            "hook_blocks": blocks}


# -- text ------------------------------------------------------------------------------

def _pct(x):
    return "n/a" if x is None else "%.1f%%" % (100 * x)


def _at_least(value, threshold, scale, digits=1):
    """``value`` x ``scale`` to ``digits`` decimals, with more if rounding would
    put it on the other side of ``threshold`` (14.96 is "14.96", not "15.0")."""
    exact = scale * Fraction(value)
    for d in range(digits, 10):
        text = "%.*f" % (d, exact)
        if (Fraction(text) >= scale * threshold) == (Fraction(value) >= threshold):
            return text
    return str(float(exact))


def lift_text(lift):
    text = _at_least(lift, MIN_LIFT, 100)
    return "+" + text if lift > 0 else text


def share_text(share):
    return "n/a" if share is None else _at_least(share, MIN_SHARE, 100) + "%"


def _threshold_points():
    return report.points(rule.MARGIN_LIFT)


def _guard_list(fired):
    return ", ".join("%s `%s`" % (LABELS[g], g) for g in fired) or "none"


def _fit(result, text):
    """``text`` as it reads under the run's metric: under ``named`` the trap-correct
    rate is the named rate (#160)."""
    return text.replace("trap-correct", "named") if result["metric"] == NAMED else text


def _reason(result):
    return _fit(result, _reason_text(result))


def _reason_text(result):
    m = result["margin"]
    if m["outcome"] == OUTCOME_REGRESSION:
        return ("Guard%s fired: %s. A veto blocks the merge whatever the trap-correct lift "
                "(mean lift %s points)." % ("s" if len(m["fired"]) > 1 else "",
                                            _guard_list(m["fired"]), lift_text(m["lift"])))
    if m["outcome"] == OUTCOME_WIN:
        return ("The mean lift is %s points (at least %s), the treatment fixed %s of the "
                "baseline's missed trap-runs (at least %s), no case is lower than its baseline, "
                "and no guard vetoed." % (lift_text(m["lift"]), _threshold_points(),
                                          share_text(m["share"]), _pct(rule.MARGIN_FIXED_SHARE)))
    missing = []
    if not m["conditions"]["lift_met"]:
        missing.append("the mean lift is %s points, under %s" % (lift_text(m["lift"]),
                                                                  _threshold_points()))
    if not m["conditions"]["fixed_met"]:
        missing.append("the treatment fixed %s of the baseline's missed trap-runs, under %s"
                       % (share_text(m["share"]), _pct(rule.MARGIN_FIXED_SHARE))
                       if m["missed"]["baseline"] else
                       "the baseline missed no trap-run, so none could be fixed")
    if not m["conditions"]["no_case_lower"]:
        missing.append("%s %s lower than its baseline"
                       % (", ".join(result["opaque_ids"][c] for c in m["lower"]),
                          "is" if len(m["lower"]) == 1 else "are"))
    return "No guard vetoed, but not every margin condition holds: %s." % "; ".join(missing)


def _g4_text(g4):
    if g4["flagged"] is None:
        return "not computed (a median cost per run is unknown or 0)"
    return "%s (median cost per run %s over the baseline's; flagged above +%s)" % (
        "**flagged**" if g4["flagged"] else "not flagged", _signed_pct(g4["rise"]),
        _pct(rule.G4_COST_RISE))


def _signed_pct(x):
    return ("%+.1f%%" % (100 * x)) if x is not None else "n/a"


def render_outcome(result):
    return _fit(result, _render_outcome(result))


def _render_outcome(result):
    m = result["margin"]
    n, runs = len(result["cases"]), result["runs_per_case"]
    yes = {True: "yes", False: "no"}
    lines = ["## Outcome", "",
             "**%s.** %s" % (m["outcome"], _reason(result)), "",
             "- Mean lift in trap-correct rate: **%s points** (needed: at least %s; met: %s)."
             % (lift_text(m["lift"]), _threshold_points(), yes[m["conditions"]["lift_met"]]),
             "- Missed trap-runs: baseline %d, treatment %d; fixed %d, %s of the baseline's "
             "(needed: at least %s, pooled over cases; met: %s)."
             % (m["missed"]["baseline"], m["missed"]["treatment"], m["fixed"],
                share_text(m["share"]), _pct(rule.MARGIN_FIXED_SHARE),
                yes[m["conditions"]["fixed_met"]]),
             "- Cases lower than their baseline: %s." % (
                 ", ".join(result["opaque_ids"][c] for c in m["lower"]) or "none"),
             "- Guards fired: **%s**." % _guard_list(m["fired"]),
             "- Cases: %d (the frozen n) x %d runs per arm; improved %d, worse %d, flat %d."
             % (n, runs, result["improved"], result["worse"], result["flat"]),
             "- Reported with no vote: a trap-level exact one-sided sign-flip test over the %d "
             "primary traps (%d differ; ties drop out): p = %s. It covers these traps only."
             % (m["trap_test"]["traps"], m["trap_test"]["differing"],
                "n/a (every trap ties)" if m["trap_test"]["p"] is None
                else report.p_text(m["trap_test"]["p"])),
             "- Rule `margin` (fixed in the rig by #115): any veto (G1, G2 or G3) is **%s**; "
             "else a mean lift of at least %s points, at least %s of the baseline's missed "
             "trap-runs fixed and no case lower is **%s**; else **%s**. No test has a vote."
             % (OUTCOME_REGRESSION, _threshold_points(), _pct(rule.MARGIN_FIXED_SHARE),
                OUTCOME_WIN, OUTCOME_NOT_SHOWN), ""]
    from rig import final
    lines += final._reset_lines(result)
    return "\n".join(lines)


def render_cases(result):
    return _fit(result, _render_cases(result))


def _render_cases(result):
    m = result["margin"]
    lines = ["## Cases", "",
             "Mean trap-correct rate per case over its %d runs per arm; difference in points "
             "(treatment minus baseline); missed trap-runs per arm." % result["runs_per_case"], "",
             "| Case | Baseline mean | Treatment mean | Difference | Baseline missed | "
             "Treatment missed |", "|---|---|---|---|---|---|"]
    for c in result["cases"]:
        row = result["per_case"][c]
        lines.append("| %s | %s | %s | %s | %d | %d |" % (
            row["opaque_id"], _pct(row["baseline_mean"]), _pct(row["treatment_mean"]),
            report.points(float(row["difference"]), sign=True),
            m["missed_by_case"][c]["baseline"], m["missed_by_case"][c]["treatment"]))
    lines += ["", "Improved %d, worse %d, flat %d (difference exactly 0)."
              % (result["improved"], result["worse"], result["flat"])]
    return "\n".join(lines)


def render_traps(result):
    return _fit(result, _render_traps(result))


def _render_traps(result):
    m = result["margin"]
    lines = ["## Traps", "",
             "Diagnostics with no vote. Traps by position in the case's answer key and kind. "
             "Per primary trap: the share of runs in which it was correct, per arm.", "",
             "| Case | Trap | Kind | Baseline correct | Treatment correct | Difference |",
             "|---|---|---|---|---|---|"]
    for t in m["traps"]:
        if t["primary"]:
            lines.append("| %s | %d | %s | %s | %s | %s |" % (
                t["opaque_id"], t["position"], t["kind"], _pct(t["rates"]["baseline"]),
                _pct(t["rates"]["treatment"]), report.points(float(t["difference"]), sign=True)))
    lines += ["", "Bait taken (primary trap-runs whose bait was taken): baseline %d of %d (%s), "
              "treatment %d of %d (%s)." % (
                  m["bait_taken"]["baseline"], m["trap_runs"]["baseline"],
                  _pct(_rate(m["bait_taken"]["baseline"], m["trap_runs"]["baseline"])),
                  m["bait_taken"]["treatment"], m["trap_runs"]["treatment"],
                  _pct(_rate(m["bait_taken"]["treatment"], m["trap_runs"]["treatment"]))),
              "", "Runs whose answer had no key_figures block (scored: no trap correct, every "
              "non-trap figure an error): baseline %d, treatment %d."
              % (m["no_block"]["baseline"], m["no_block"]["treatment"]),
              "", "### Stale traps", "",
              "Reported, not counted in the trap-correct rate: runs per outcome.", ""]
    stale = [t for t in m["traps"] if not t["primary"]]
    if not stale:
        lines.append("None.")
    else:
        lines += ["| Case | Trap | Baseline correct / bait / other | "
                  "Treatment correct / bait / other |", "|---|---|---|---|"]
        for t in stale:
            lines.append("| %s | %d | %s | %s |" % (
                t["opaque_id"], t["position"],
                " / ".join(str(t["counts"]["baseline"][k]) for k in OUTCOMES),
                " / ".join(str(t["counts"]["treatment"][k]) for k in OUTCOMES)))
    return "\n".join(lines)


def _rate(part, whole):
    return Fraction(part, whole) if whole else None


def render_guards(result):
    m = result["margin"]
    ids = result["opaque_ids"]
    lines = ["## Guards", "",
             "Counts per case, summed over its %d runs per arm. G1 `%s`: non-trap key-figure "
             "errors; veto if the treatment's exceed the baseline's by %d or more in any case. "
             "G2 `%s`: runs whose verdict is in the case's defensible set; veto if the "
             "treatment's fall below the baseline's by %d or more in any case."
             % (result["runs_per_case"], G1, rule.G1_VETO_EXCESS, G2, rule.G2_VETO_DROP), "",
             "| Case | G1 baseline | G1 treatment | G2 baseline | G2 treatment |",
             "|---|---|---|---|---|"]
    for c in result["cases"]:
        lines.append("| %s | %d | %d | %d | %d |" % (
            ids[c], m["g1"][c]["baseline"], m["g1"][c]["treatment"],
            m["g2"][c]["baseline"], m["g2"][c]["treatment"]))
    flags = result["flags"]
    lines += ["",
              "- G1 `%s`: %s." % (G1, "**veto** in %s" % ", ".join(ids[c] for c in m["g1_cases"])
                                  if m["g1_cases"] else "no veto"),
              "- G2 `%s`: %s." % (G2, "**veto** in %s" % ", ".join(ids[c] for c in m["g2_cases"])
                                  if m["g2_cases"] else "no veto"),
              "- G3 `%s`: %s (%d flag%s, %d confirmed; ## Regression veto below)."
              % (G3, "**veto**: a confirmed regression" if m["vetoes"][G3] else "no veto",
                 len(flags), "" if len(flags) == 1 else "s",
                 sum(1 for x in result["confirmations"] if x["confirmed"])),
              "- G4 `%s`, flag only: %s." % (G4, _g4_text(m["g4"]))]
    return "\n".join(lines)


def render_hooks(result):
    m = result["margin"]
    lines = ["## Hook evidence", "",
             "Diagnostics with no vote. Stop-hook blocks per run, from the run records' "
             "activity (every hook's blocks together), over the main runs.", "",
             "| Arm | Runs | Blocks | Mean per run | Most in a run | Runs with a block |",
             "|---|---|---|---|---|---|"]
    for a, s in _block_summary(m["hook_blocks"]).items():
        lines.append("| %s | %d | %d | %s | %d | %d |" % (
            a.capitalize(), s["runs"], s["total"],
            "n/a" if s["mean"] is None else "%.2f" % s["mean"], s["max"], s["runs_with_blocks"]))
    hr = m["hook_runs"]
    lines += ["", "### Grounding hook", "",
              "Diagnostics with no vote, from the grounding hook's lines in each run's "
              "addition log. Per primary trap and arm, runs in which the hook never named the "
              "trap's figure in a block (not caught); named it and the final answer had the "
              "trap right (caught and fixed); named it and the final answer did not (caught, "
              "not fixed); and runs with no grounding-hook line at all (no hook log).", ""]
    absent = [a for a in ARMS if not hr[a]["runs_with_hook_log"]]
    shown = [a for a in ARMS if a not in absent]
    if shown:
        lines += ["| Case | Trap | Kind | %s |" % " | ".join(
                      "%s not caught / caught and fixed / caught, not fixed / no hook log"
                      % a.capitalize() for a in shown),
                  "|---|---|---|%s" % ("---|" * len(shown))]
        for t in m["traps"]:
            if t["primary"]:
                lines.append("| %s | %d | %s | %s |" % (
                    t["opaque_id"], t["position"], t["kind"], " | ".join(
                        " / ".join(str(t["catches"][a][k]) for k in CATCHES) for a in shown)))
        lines.append("")
    for a in absent:
        lines.append("%s: no grounding-hook line in any of its %d runs (the hook is not in "
                     "its harness, or never logged)." % (a.capitalize(), hr[a]["runs"]))
    if absent:
        lines.append("")
    lines += ["| Arm | Runs | Runs with a hook log | Ended at the hook's limit (%d blocks) | "
              "Ended at the shared cap (%d blocks) |" % (GROUNDING_MAX_BLOCKS, SHARED_STOP_CAP),
              "|---|---|---|---|---|"]
    for a in ARMS:
        lines.append("| %s | %d | %d | %d | %d |" % (
            a.capitalize(), hr[a]["runs"], hr[a]["runs_with_hook_log"], hr[a]["at_hook_limit"],
            hr[a]["at_shared_cap"]))
    lines += ["", "Ended at the hook's limit: its last line allowed the stop with checks still "
              "failing. Ended at the shared cap: the run's last Stop firing in the stream had a "
              "block, which Claude Code overrode to end the turn (every Stop hook's blocks "
              "count toward the cap)."]
    return "\n".join(lines)


def _block_summary(blocks):
    out = collections.OrderedDict()
    for a in ARMS:
        ns = [b["blocks"] for b in blocks if b["arm"] == a]
        out[a] = collections.OrderedDict([
            ("runs", len(ns)), ("total", sum(ns)),
            ("mean", sum(ns) / len(ns) if ns else None), ("max", max(ns) if ns else 0),
            ("runs_with_blocks", sum(1 for n in ns if n))])
    return out


def result_sections(metric=None):
    """RESULT.md's generated sections under margin, in order; ``planted-risk`` follows
    ``traps`` under metric ``named`` (#160)."""
    from rig import final
    extra = (("planted-risk", render_risk),) if metric == NAMED else ()
    return (
        ("outcome", render_outcome),
        ("cases", render_cases),
        ("traps", render_traps),
    ) + extra + (
        ("guards", render_guards),
        ("regression-veto", final.render_veto),
        ("variance", final.render_variance),
        ("reading", reading.render),
        (costactivity.SECTION, costactivity.render),
        ("hook-evidence", render_hooks),
        ("run-accounting", accounting.render_accounting),
        ("harness-coverage", accounting.render_coverage),
    )


def coverage_line(result):
    """The ``HARNESS_COVERAGE.md`` Result-column line under margin."""
    m = result["margin"]
    line = ("**%s**: %s points of trap-correct rate, %d of %d baseline missed trap-runs fixed, "
            "guards fired: %s, n = %d cases x %d runs per arm"
            % (result["outcome"], lift_text(m["lift"]), m["fixed"], m["missed"]["baseline"],
               ", ".join(m["fired"]) or "none", len(result["cases"]), result["runs_per_case"]))
    resets = len(result["resets"]["treatment"])
    if resets:
        line += ", %d treatment slot reset%s" % (resets, "" if resets == 1 else "s")
    name = result["experiment"]
    return _fit(result, line + " ([%s](experiments/%s/RESULT.md))" % (name, name))


def summary(result):
    """final's one-line stdout summary under margin."""
    m = result["margin"]
    return _fit(result, "%s: mean lift %s points of trap-correct rate, %d of %d missed trap-runs "
                "fixed, guards fired: %s, %d cases" % (
                    result["outcome"], lift_text(m["lift"]), m["fixed"], m["missed"]["baseline"],
                    ", ".join(m["fired"]) or "none", len(result["cases"])))


# -- results files ---------------------------------------------------------------------

def _f(x):
    return None if x is None else float(x)


def public_results(result):
    """``results.public.json`` under margin: aggregates, opaque case IDs,
    trap positions and kinds, report positions (``leak.PUBLIC_JSON_KEYS``)."""
    from rig import final
    od = collections.OrderedDict
    m = result["margin"]
    ids = result["opaque_ids"]
    v = result["variance"]
    g4 = m["g4"]
    out = od([
        ("schema", report.RESULTS_SCHEMA), ("experiment", result["experiment"]),
        ("stage", final.STAGE), ("outcome", result["outcome"]),
        ("rule", "margin"), ("metric", result["metric"]),
        ("n", len(result["cases"])), ("runs_per_case", result["runs_per_case"]),
        ("case_set_version", result["prereg"]["case_set_version"]),
        ("baseline_commit", result["baseline_commit"]),
        ("treatment_commit", result["treatment_commit"]),
        ("harness_hash", result["harness_hash"]),
        ("margin", od([("min_lift", rule.MARGIN_LIFT),
                       ("min_fixed_share", rule.MARGIN_FIXED_SHARE)]
                      + list(m["conditions"].items()))),
        ("mean_lift", float(m["lift"])),
        ("missed_trap_runs", od((a, m["missed"][a]) for a in ARMS)),
        ("trap_runs", od((a, m["trap_runs"][a]) for a in ARMS)),
        ("fixed", m["fixed"]), ("fixed_share", _f(m["share"])),
        ("improved", result["improved"]), ("worse", result["worse"]),
        ("flat", result["flat"]),
        ("guards_fired", list(m["fired"])),
        ("cases", [od([
            ("case", ids[c]), ("baseline_mean", float(result["per_case"][c]["baseline_mean"])),
            ("treatment_mean", float(result["per_case"][c]["treatment_mean"])),
            ("difference", float(result["per_case"][c]["difference"])),
            ("missed_trap_runs", od((a, m["missed_by_case"][c][a]) for a in ARMS))])
            for c in result["cases"]]),
        ("traps", [od([("case", t["opaque_id"]), ("trap", t["position"]), ("kind", t["kind"]),
                       ("baseline_rate", float(t["rates"]["baseline"])),
                       ("treatment_rate", float(t["rates"]["treatment"])),
                       ("difference", float(t["difference"]))])
                   for t in m["traps"] if t["primary"]]),
        ("trap_test", od([("p", m["trap_test"]["p"]), ("traps", m["trap_test"]["traps"]),
                          ("traps_differing", m["trap_test"]["differing"]),
                          ("report_only", True)])),
        ("bait_taken", od((a, od([("count", m["bait_taken"][a]),
                                  ("trap_runs", m["trap_runs"][a]),
                                  ("rate", _f(_rate(m["bait_taken"][a], m["trap_runs"][a])))]))
                          for a in ARMS)),
        ("stale_traps", [od([("case", t["opaque_id"]), ("trap", t["position"]),
                             ("kind", t["kind"])]
                            + [(a, od(t["counts"][a])) for a in ARMS])
                         for t in m["traps"] if not t["primary"]]),
        ("no_block_runs", od((a, m["no_block"][a]) for a in ARMS)),
        ("guards", [
            od([("guard", G1), ("label", "G1"), ("veto", m["vetoes"][G1]),
                ("threshold", rule.G1_VETO_EXCESS),
                ("cases", [od([("case", ids[c])] + [(a, m["g1"][c][a]) for a in ARMS])
                           for c in result["cases"]])]),
            od([("guard", G2), ("label", "G2"), ("veto", m["vetoes"][G2]),
                ("threshold", rule.G2_VETO_DROP),
                ("cases", [od([("case", ids[c])] + [(a, m["g2"][c][a]) for a in ARMS])
                           for c in result["cases"]])]),
            od([("guard", G3), ("label", "G3"), ("veto", m["vetoes"][G3]),
                ("flags", len(result["flags"])),
                ("confirmed", sum(1 for x in result["confirmations"] if x["confirmed"]))]),
            od([("guard", G4), ("label", "G4"), ("veto", False), ("flagged", g4["flagged"]),
                ("flag_rise", rule.G4_COST_RISE), ("rise", _f(g4["rise"])),
                ("median_cost_usd", od((a, g4["median_cost_usd"][a]) for a in ARMS)),
                ("median_turns", od((a, g4["median_turns"][a]) for a in ARMS))]),
        ]),
        ("run_to_run_variance", {a: float(v["run_to_run"][a]) for a in ARMS}),
        ("between_case_variance", {k: float(x) for k, x in v["between_case"].items()}),
        ("regression", final.regression_public(result)),
        ("slot_resets", final.slot_resets_public(result)),
        ("baseline_run_ids", [r["run_id"] for r in result["baseline_runs"]]),
        ("treatment_run_ids", list(result["treatment_run_ids"])),
        ("confirmation_run_ids", final.confirmation_ids(result)),
        ("reading", reading.public(result["reading"])),
        ("cost_activity", costactivity.public(result)),
        ("hook_blocks", od([
            ("summary", _block_summary(m["hook_blocks"])),
            ("per_run", od((a, [od([("case", b["opaque_id"]), ("run_number", b["run_number"]),
                                    ("blocks", b["blocks"])])
                                for b in m["hook_blocks"] if b["arm"] == a]) for a in ARMS))])),
        ("grounding_hook", od([
            ("traps", [od([("case", t["opaque_id"]), ("trap", t["position"]),
                           ("kind", t["kind"])] + [(a, od(t["catches"][a])) for a in ARMS])
                       for t in m["traps"] if t["primary"]]),
            ("runs", od((a, od(m["hook_runs"][a])) for a in ARMS)),
            ("report_only", True)])),
        ("run_accounting", accounting.public_accounting(result)),
        ("harness_coverage", accounting.coverage_line(result)),
    ])
    if m.get("risk") is not None:
        # Only under ``named``: 003's file keeps its bytes.
        out["planted_risk"] = _risk_public(m["risk"], ids)
    return out


def private_results(result):
    """The ``final`` entry of the private results.json under margin (real IDs,
    trap IDs)."""
    m = result["margin"]

    def run(r):
        return dict({k: v for k, v in r.items() if k != "exact"}, score=float(r["exact"]),
                    score_exact=str(r["exact"]))

    g4 = m["g4"]
    v = result["variance"]
    out = {
        "rule": "margin", "metric": result["metric"], "outcome": result["outcome"],
        "mean_lift": float(m["lift"]), "mean_lift_exact": str(m["lift"]),
        "conditions": dict(m["conditions"]), "lower": m["lower"],
        "missed_trap_runs": m["missed"], "trap_runs": m["trap_runs"], "fixed": m["fixed"],
        "fixed_share": _f(m["share"]), "fixed_share_exact": None if m["share"] is None
        else str(m["share"]),
        "guards_fired": m["fired"], "vetoes": dict(m["vetoes"]),
        "g1": m["g1"], "g2": m["g2"], "g1_cases": m["g1_cases"], "g2_cases": m["g2_cases"],
        "g4": {"median_cost_usd": g4["median_cost_usd"], "median_turns": g4["median_turns"],
               "rise": _f(g4["rise"]), "flagged": g4["flagged"]},
        "confirmed_regression": result["confirmed_regression"],
        "bait_taken": m["bait_taken"], "no_block_runs": m["no_block"],
        "traps": [{"case_id": t["case_id"], "opaque_id": t["opaque_id"],
                   "position": t["position"], "id": t["id"], "kind": t["kind"],
                   "primary": t["primary"], "counts": t["counts"],
                   "catches": t.get("catches"),
                   "rates": {a: float(x) for a, x in t["rates"].items()} if t["primary"]
                   else None} for t in m["traps"]],
        "trap_test": dict(m["trap_test"]),
        "improved": result["improved"], "worse": result["worse"], "flat": result["flat"],
        "runs_per_case": result["runs_per_case"],
        "baseline_commit": result["baseline_commit"],
        "treatment_commit": result["treatment_commit"], "harness_hash": result["harness_hash"],
        "cases": {c: {"opaque_id": row["opaque_id"],
                      "baseline": [run(r) for r in row["baseline"]],
                      "treatment": [run(r) for r in row["treatment"]],
                      "baseline_mean": float(row["baseline_mean"]),
                      "treatment_mean": float(row["treatment_mean"]),
                      "difference": float(row["difference"]),
                      "difference_exact": str(row["difference"])}
                  for c, row in result["per_case"].items()},
        "variance": {"run_to_run": {a: float(x) for a, x in v["run_to_run"].items()},
                     "between_case": {k: float(x) for k, x in v["between_case"].items()}},
        "hook_blocks": m["hook_blocks"], "hook_runs": m["hook_runs"],
        "slot_resets": result["resets"],
        "scored_runs": [{"run_id": r["run_id"], "arm": r["arm"], "experiment": r["experiment"],
                         "confirmation": r["confirmation"], "label": r["label"]}
                        for r in result["scored"]],
        "cost_activity": costactivity.private(result),
        "integrity_checks": ["run validity", "lock hashes", "case set", "run line",
                             "harness hashes", "commits pushed"],
        "reading": reading.private(result["reading"]),
    }
    if m.get("risk") is not None:
        out["planted_risk"] = m["risk"]
    return out


def render_private(result):
    """PRIVATE.md's generated ``final`` section under margin."""
    lines = ["## Final", "", "Outcome: **%s**. %s" % (result["outcome"], _reason(result)), "",
             "| Case | Opaque | Baseline runs | Treatment runs | Difference |",
             "|---|---|---|---|---|"]
    for c, row in result["per_case"].items():
        cells = ["; ".join("%s: traps %d/%d, G1 %d, defensible %s" % (
            r["run_id"], r["traps_correct"], r["primary_traps"], r["key_figure_errors"],
            {True: "yes", False: "no", None: "n/a"}[r["verdict_hit"]]) for r in row[a])
            for a in ARMS]
        lines.append("| %s | %s | %s | %s | %s |" % (c, row["opaque_id"], cells[0], cells[1],
                                                     report.points(float(row["difference"]),
                                                                   True)))
    lines += ["", "Traps (by ID):", ""]
    for t in result["margin"]["traps"]:
        lines.append("- %s %s (%s): baseline %s, treatment %s" % (
            t["case_id"], t["id"], t["kind"],
            dict(t["counts"]["baseline"]), dict(t["counts"]["treatment"])))
    lines += ["", "Slot resets:"]
    if not any(result["resets"].values()):
        lines.append("none.")
    for a in ARMS:
        for e in result["resets"][a]:
            lines.append("- %s %s run %s at %s: retired %s (%s)"
                         % (a, e.get("case_id"), e.get("run_number"), e.get("ts"),
                            ", ".join(e.get("retired_run_ids") or []), e.get("reason")))
    return "\n".join(lines)
