#!/usr/bin/env python3
"""PostToolUse hook: record file paths the agent touched via Read or Bash."""
import json, os, sys

try:
    d = json.load(sys.stdin)
except ValueError:
    sys.exit(0)
if not isinstance(d, dict):
    sys.exit(0)
root = os.environ.get("CLAUDE_PROJECT_DIR") or d.get("cwd") or "."
ti = d.get("tool_input")
if not isinstance(ti, dict):
    ti = {}
text = " ".join(str(ti.get(k, "")) for k in ("file_path", "path", "command"))
state = os.path.join(root, ".claude", "state")
os.makedirs(state, exist_ok=True)
with open(os.path.join(state, f"reads_{d.get('session_id') or 'unknown'}.log"), "a",
          encoding="utf-8", errors="replace") as fh:
    fh.write(text.replace("\n", " ") + "\n")
