#!/usr/bin/env python3
"""Stop hook: block the final answer until every document in the active case has been opened.
Exit 2 blocks the stop and sends stderr back to the agent."""
import glob, json, os, sys

MAX_BLOCKS = 3
d = json.load(sys.stdin)
root = os.environ.get("CLAUDE_PROJECT_DIR") or d.get("cwd", ".")
sid = d.get("session_id", "unknown")
state = os.path.join(root, ".claude", "state")
os.makedirs(state, exist_ok=True)
log_path = os.path.join(state, f"reads_{sid}.log")
log = open(log_path).read() if os.path.exists(log_path) else ""

active, missing = [], []
for case_dir in sorted(glob.glob(os.path.join(root, "cases", "*"))):
    case = os.path.basename(case_dir)
    docs = sorted(f for f in os.listdir(case_dir) if f.endswith((".md", ".csv")))
    seen = [f for f in docs if f"{case}/{f}" in log]
    if seen:
        active.append(case)
        missing += [f"cases/{case}/{f}" for f in docs if f not in seen]

count_path = os.path.join(state, f"blocks_{sid}.txt")
blocks = int(open(count_path).read()) if os.path.exists(count_path) else 0
result = {"session": sid, "active_cases": active, "missing": missing,
          "blocks": blocks, "contaminated": len(active) > 1}

if missing and blocks < MAX_BLOCKS:
    open(count_path, "w").write(str(blocks + 1))
    result["blocks"] = blocks + 1
    json.dump(result, open(os.path.join(state, f"coverage_{sid}.json"), "w"))
    sys.stderr.write(
        "Coverage check failed. These case documents have not been opened with the Read tool:\n  "
        + "\n  ".join(missing)
        + "\nRead each one in full, revise your answer if anything changes, then finish.\n")
    sys.exit(2)

result["passed"] = not missing
json.dump(result, open(os.path.join(state, f"coverage_{sid}.json"), "w"))
sys.exit(0)
