#!/usr/bin/env python3
"""PostToolUse hook: record file paths the agent touched via Read or Bash."""
import json, os, sys

d = json.load(sys.stdin)
root = os.environ.get("CLAUDE_PROJECT_DIR") or d.get("cwd", ".")
ti = d.get("tool_input") or {}
text = " ".join(str(ti.get(k, "")) for k in ("file_path", "path", "command"))
state = os.path.join(root, ".claude", "state")
os.makedirs(state, exist_ok=True)
with open(os.path.join(state, f"reads_{d.get('session_id', 'unknown')}.log"), "a") as fh:
    fh.write(text.replace("\n", " ") + "\n")
