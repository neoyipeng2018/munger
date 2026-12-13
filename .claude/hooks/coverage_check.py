#!/usr/bin/env python3
"""Stop hook: block the final answer until every document in the active case has been opened.
Exit 2 blocks the stop and sends stderr back to the agent."""
import glob, json, os, re, sys

MAX_BLOCKS = 3
try:
    d = json.load(sys.stdin)
except ValueError:
    d = None
if not isinstance(d, dict):
    d = {}
root = os.environ.get("CLAUDE_PROJECT_DIR") or d.get("cwd") or "."
sid = d.get("session_id") or "unknown"
state = os.path.join(root, ".claude", "state")
os.makedirs(state, exist_ok=True)
log_path = os.path.join(state, f"reads_{sid}.log")
log = ""
if os.path.exists(log_path):
    with open(log_path, encoding="utf-8", errors="replace") as fh:
        log = fh.read()


def mentioned(path):
    # Whole path component match: "case_001/TASK.md" must not match
    # "mycase_001/TASK.md" or "case_001/TASK.md.bak".
    return re.search(r"(?<![\w.-])" + re.escape(path) + r"(?![\w.-])", log) is not None


active, missing = [], []
for case_dir in sorted(glob.glob(os.path.join(root, "cases", "*"))):
    if not os.path.isdir(case_dir):
        continue
    case = os.path.basename(case_dir)
    docs = sorted(f for f in os.listdir(case_dir) if f.endswith((".md", ".csv")))
    seen = [f for f in docs if mentioned(f"{case}/{f}")]
    if seen:
        active.append(case)
        missing += [f"cases/{case}/{f}" for f in docs if f not in seen]

count_path = os.path.join(state, f"blocks_{sid}.txt")
try:
    with open(count_path) as fh:
        blocks = int(fh.read().strip())
except (OSError, ValueError):
    blocks = 0
result = {"session": sid, "active_cases": active, "missing": missing,
          "blocks": blocks, "contaminated": len(active) > 1}


def save():
    with open(os.path.join(state, f"coverage_{sid}.json"), "w") as fh:
        json.dump(result, fh)


if missing and blocks < MAX_BLOCKS:
    with open(count_path, "w") as fh:
        fh.write(str(blocks + 1))
    result["blocks"] = blocks + 1
    result["passed"] = False
    save()
    sys.stderr.write(
        "Coverage check failed. These case documents have not been opened with the Read tool:\n  "
        + "\n  ".join(missing)
        + "\nRead each one in full, revise your answer if anything changes, then finish.\n")
    sys.exit(2)

# No case document opened at all is not a pass, but is not blocked either.
result["passed"] = bool(active) and not missing
save()
sys.exit(0)
