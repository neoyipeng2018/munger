"""Run accounting and the ``HARNESS_COVERAGE.md`` line (#48; #20 stories 29
and 30), for the ``final`` stage (rig/final.py).

**Run accounting** (story 29). Every run of the experiment (its index lines
with ``arm`` baseline or treatment, self-test probes left out), plus the
baseline runs it reused from earlier experiments, falls in exactly one class:

- *used*: an own run scored in the main test (run numbers 1 to
  ``runs_per_case``);
- *reused*: an earlier experiment's baseline run filling a baseline slot
  (#42, ``baseline-reuse.json``); it stays that experiment's run;
- *confirmation*: the valid run ending a confirmation slot's chain (#46);
- *discarded*: an unclean, infra-failed or unclassified attempt that a later
  attempt of the same slot replaces (its ``replaces_run_id``), with that
  run's failed validity checks and the replacing run's ID;
- *retired*: an attempt of a given-up slot a person reset (``rig run-arm
  --reset-slot``, ``slot-resets.jsonl``). The slot then starts a fresh chain;
  the reason stays private.

A run of the experiment in none of these classes is a refusal: the
accounting would not add up. The slot resets per arm are counted next to it
(``final`` publishes the same counts under ``slot_resets``). The reuse misses
(``baseline-reuse.json``'s ``misses``: candidate runs of earlier experiments
whose reuse key differed) are listed with the differing components' names;
their values (hashes, versions) stay private. Cases appear only as opaque
IDs; run IDs and experiment names are public already.

**The HARNESS_COVERAGE.md line** (story 30): outcome, mean lift, interval,
p, n and runs, any treatment slot resets, and a link to ``RESULT.md``, for
the Result column of the row the experiment tested. ``final`` prints it and
writes it to RESULT.md and ``results.public.json``; the rig does not know
which row (it is addition-agnostic), so a person pastes it.

Not a RUNNER_FILES module: the run path never imports it.
"""

import collections

ARMS = ("baseline", "treatment")
COUNTS = ("used", "reused", "confirmation", "discarded", "retired")
VALID = "valid"


def account(name, g, schedule, state, resets, env=None):
    """The run accounting of experiment ``name`` (private: real case IDs).

    ``g`` is ``confirm._gather``'s result, ``schedule`` and ``state`` the
    confirmation slots and their runs (``final._confirmation_state``),
    ``resets`` ``{arm: [slot reset]}``. Raises ``final.FinalError``."""
    from rig import arm, final, reuse
    latest = g["latest"]
    used = {"baseline": {s["run_id"] for s in g["baseline"].values() if s["source"] == "run"},
            "treatment": set(g["treatment"].values())}
    confirmation = {a: {state[(c, aa, k)]["run_id"] for c, aa, k in schedule if aa == a}
                    for a in ARMS}
    retired = g["retired"]
    order = {rid: i for i, rid in enumerate(latest)}
    mine = [l for l in latest.values()
            if l.get("experiment") == name and l.get("arm") in ARMS
            and not l.get("selftest_probe")]
    replaced_by = {l["replaces_run_id"]: l["run_id"] for l in mine if l.get("replaces_run_id")}

    counts = {a: collections.OrderedDict((k, 0) for k in COUNTS) for a in ARMS}
    discarded = []
    def place(l):
        k = l.get("run_number")
        return (ARMS.index(l["arm"]), str(l.get("case_id")), k if isinstance(k, int) else -1,
                order[l["run_id"]])

    for line in sorted(mine, key=place):
        rid, a = line["run_id"], line["arm"]
        if rid in used[a]:
            counts[a]["used"] += 1
            continue
        if rid in confirmation[a]:
            counts[a]["confirmation"] += 1
            continue
        is_retired = rid in retired[a]
        if not is_retired and (line.get("disposition") == VALID or rid not in replaced_by):
            raise final.FinalError(
                "run accounting: %s run %s (%s run %s, %s) is in no slot of %s: it is not "
                "used, a confirmation run, discarded and replaced, or retired by a slot reset"
                % (a, rid, line.get("case_id"), line.get("run_number"),
                   line.get("disposition"), name))
        counts[a]["retired" if is_retired else "discarded"] += 1
        discarded.append({"run_id": rid, "arm": a, "case_id": line.get("case_id"),
                          "run_number": line.get("run_number"),
                          "disposition": line.get("disposition"),
                          "failed_checks": arm._indexed_attempt(line, env)["failed_checks"],
                          "replaced_by": replaced_by.get(rid), "retired_by_reset": is_retired})

    try:
        record = reuse.read(name, env)
    except reuse.ReuseError as exc:
        raise final.FinalError(str(exc))
    by_slot = {(e.get("case_id"), e.get("run_number")): e for e in record["slots"]}
    reused = []
    for (c, k), src in sorted(g["baseline"].items()):
        if src["source"] != "run":
            entry = by_slot.get((c, k)) or {}
            counts["baseline"]["reused"] += 1
            reused.append({"run_id": src["run_id"], "case_id": c, "run_number": k,
                           "experiment": src["experiment"],
                           "source_run_number": entry.get("source_run_number")})
    taken = {r["run_id"] for r in reused}
    cases = set(g["cases"])
    misses = [{"run_id": m.get("run_id"), "case_id": m.get("case_id"),
               "experiment": m.get("experiment"), "run_number": m.get("run_number"),
               "differs": sorted(m.get("differs") or {})}
              for m in record["misses"]
              if m.get("run_id") not in taken and m.get("case_id") in cases]
    misses.sort(key=lambda m: (m["case_id"], str(m["experiment"]), str(m["run_id"])))

    arms = collections.OrderedDict()
    for a in ARMS:
        arms[a] = collections.OrderedDict(counts[a])
        arms[a]["resets"] = len(resets[a])
        arms[a]["runs"] = sum(counts[a].values())
    return {"arms": arms, "discarded": discarded, "reused": reused, "misses": misses}


# -- public ----------------------------------------------------------------------------

def public_accounting(result):
    """``results.public.json``'s ``run_accounting`` (opaque case IDs)."""
    acc, ids = result["accounting"], result["opaque_ids"]
    od = collections.OrderedDict
    return od([
        ("arms", od((a, od(acc["arms"][a])) for a in ARMS)),
        ("discarded_runs", [od([
            ("run_id", d["run_id"]), ("arm", d["arm"]), ("case", ids[d["case_id"]]),
            ("run_number", d["run_number"]), ("disposition", d["disposition"]),
            ("failed_checks", list(d["failed_checks"])), ("replaced_by", d["replaced_by"]),
            ("retired_by_reset", d["retired_by_reset"])]) for d in acc["discarded"]]),
        ("reused_runs", [od([
            ("run_id", r["run_id"]), ("case", ids[r["case_id"]]), ("run_number", r["run_number"]),
            ("experiment", r["experiment"]), ("source_run_number", r["source_run_number"])])
            for r in acc["reused"]]),
        ("reuse_misses", [od([
            ("run_id", m["run_id"]), ("case", ids[m["case_id"]]),
            ("experiment", m["experiment"]), ("run_number", m["run_number"]),
            ("differs", list(m["differs"]))]) for m in acc["misses"]]),
    ])


def _cell(x):
    return "none" if x is None or x == [] else ", ".join(x) if isinstance(x, list) else str(x)


def render_accounting(result):
    """RESULT.md's generated ``run-accounting`` section."""
    acc, ids = result["accounting"], result["opaque_ids"]
    n, runs = len(result["cases"]), result["runs_per_case"]
    lines = ["## Run accounting", "",
             "Every run of the experiment, by arm. **Used**: its own runs scored in the main "
             "test (run numbers 1 to %d). **Reused**: baseline runs of an earlier experiment "
             "whose reuse key matched. Used and reused make the %d x %d scored runs per arm. "
             "**Confirmation**: the runs that decided the regression veto. **Discarded**: "
             "unclean, infra-failed or unclassified attempts, each re-run in its slot. "
             "**Retired**: the discarded attempts of a given-up slot that a person reset "
             "(`rig run-arm --reset-slot`; the reasons stay private)." % (runs, n, runs), "",
             "| Arm | Used | Reused | Confirmation | Discarded | Retired | Slot resets | "
             "Total runs |", "|---|---|---|---|---|---|---|---|"]
    for a in ARMS:
        c = acc["arms"][a]
        lines.append("| %s | %d | %d | %d | %d | %d | %d | %d |"
                     % (a.capitalize(), c["used"], c["reused"], c["confirmation"],
                        c["discarded"], c["retired"], c["resets"], c["runs"]))
    lines += ["", "### Discarded and retired runs", ""]
    if not acc["discarded"]:
        lines.append("None.")
    else:
        lines += ["| Run ID | Arm | Case | Run number | Disposition | Failed checks | "
                  "Replaced by |", "|---|---|---|---|---|---|---|"]
        for d in acc["discarded"]:
            by = d["replaced_by"] or ("none (slot reset)" if d["retired_by_reset"] else "none")
            lines.append("| %s | %s%s | %s | %s | %s | %s | %s |"
                         % (d["run_id"], d["arm"], " (retired)" if d["retired_by_reset"] else "",
                            ids[d["case_id"]], d["run_number"], _cell(d["disposition"]),
                            _cell(d["failed_checks"]), by))
    lines += ["", "### Reused baseline runs", ""]
    if not acc["reused"]:
        lines.append("None.")
    else:
        lines += ["| Run ID | Case | Run number | From experiment | Its run number |",
                  "|---|---|---|---|---|"]
        for r in acc["reused"]:
            lines.append("| %s | %s | %s | %s | %s |"
                         % (r["run_id"], ids[r["case_id"]], r["run_number"], r["experiment"],
                            _cell(r["source_run_number"])))
    lines += ["", "### Reuse misses", "",
              "Earlier baseline runs of these cases that were not reused, and the reuse-key "
              "components they differ on.", ""]
    if not acc["misses"]:
        lines.append("None.")
    else:
        lines += ["| Run ID | Case | From experiment | Its run number | Differs on |",
                  "|---|---|---|---|---|"]
        for m in acc["misses"]:
            lines.append("| %s | %s | %s | %s | %s |"
                         % (m["run_id"], ids[m["case_id"]], m["experiment"],
                            _cell(m["run_number"]), _cell(m["differs"])))
    return "\n".join(lines)


def coverage_line(result):
    """The one-line entry for ``HARNESS_COVERAGE.md``'s Result column."""
    from rig import final, report, rule
    if result.get("rule") == "margin":
        from rig import margin
        return margin.coverage_line(result)
    lift = final._lift_points(result["lift"])
    if result["lift"] > 0:
        lift = "+" + lift
    line = ("**%s**: %s points of read coverage (%g%% interval %s), p = %s, n = %d cases x "
            "%d runs per arm" % (result["outcome"], lift, 100 * rule.INTERVAL_LEVEL,
                                 final._interval_text(result["interval"]),
                                 report.p_text(result["p"]),
                                 len(result["cases"]), result["runs_per_case"]))
    resets = len(result["resets"]["treatment"])
    if resets:
        line += ", %d treatment slot reset%s" % (resets, "" if resets == 1 else "s")
    name = result["experiment"]
    return line + " ([%s](experiments/%s/RESULT.md))" % (name, name)


def render_coverage(result):
    """RESULT.md's generated ``harness-coverage`` section."""
    return "\n".join([
        "## HARNESS_COVERAGE.md entry", "",
        "For the Result column of the row this experiment tested (`experiment_report.py "
        "final` prints it too):", "", "```", coverage_line(result), "```"])
