"""Stop hook: do not let the run end until every report has been read.

A report is every file in $CLAUDE_PROJECT_DIR/documents/. It counts as read
when its last non-empty line appears in a tool result, either in the main
session transcript (the Stop event's transcript_path) or in any file under
that session's subagents/ directory.

If any report is unread, the hook blocks the stop and names the unread files.
It blocks at most MAX_BLOCKS times per session, counted from its own earlier
block messages in the transcript (ignoring compaction summaries); after that it
allows the stop.

If RIG_ADDITION_LOG is set, every firing appends one JSON line to that file.

The hook reads only the Stop event on stdin, the documents folder, the session
transcript and the session's subagents/ directory.
"""

import json
import os
import sys

MAX_BLOCKS = 3
REASON_PREFIX = "Before giving your verdict, read these in full: "
STOP_FEEDBACK_PREFIX = "Stop hook feedback:"


def last_non_empty_line(path):
    with open(path, encoding="utf-8", errors="replace") as f:
        lines = [line.strip() for line in f.read().splitlines()]
    for line in reversed(lines):
        if line:
            return line
    return None


def load_reports(project_dir):
    """Return [(file name, last non-empty line)] for every file in documents/."""
    documents = os.path.join(project_dir, "documents")
    if os.path.islink(documents):
        # The hook runs outside the sandbox: never follow a link out of the export.
        raise ValueError("documents is a symlink: " + documents)
    reports = []
    for name in sorted(os.listdir(documents)):
        path = os.path.join(documents, name)
        if os.path.isfile(path) and not os.path.islink(path):
            reports.append((name, last_non_empty_line(path)))
    return reports


def entries(path):
    """Yield each JSON object in a session .jsonl file, skipping bad lines."""
    try:
        f = open(path, encoding="utf-8", errors="replace")
    except OSError:
        return
    with f:
        for line in f:
            try:
                entry = json.loads(line)
            except ValueError:
                continue
            if isinstance(entry, dict):
                yield entry


def block_text(block):
    if isinstance(block, str):
        return block
    if isinstance(block, dict) and isinstance(block.get("text"), str):
        return block["text"]
    return ""


def tool_results(path):
    """Yield the text of every tool result in a session .jsonl file."""
    for entry in entries(path):
        if entry.get("type") != "user":
            continue
        content = (entry.get("message") or {}).get("content")
        if not isinstance(content, list):
            continue
        for block in content:
            if not isinstance(block, dict) or block.get("type") != "tool_result":
                continue
            result = block.get("content")
            if isinstance(result, list):
                yield "\n".join(block_text(part) for part in result)
            elif isinstance(result, str):
                yield result


def is_earlier_block(entry, text):
    """True only for this hook's own Stop feedback, not compaction summaries (#192)."""
    if entry.get("isCompactSummary") or entry.get("isVisibleInTranscriptOnly"):
        return False
    if REASON_PREFIX not in text:
        return False
    stripped = text.lstrip()
    return stripped.startswith(STOP_FEEDBACK_PREFIX) or stripped.startswith(REASON_PREFIX)


def earlier_blocks(transcript_path):
    """Count this hook's earlier block messages fed back into the transcript."""
    count = 0
    for entry in entries(transcript_path):
        if entry.get("type") != "user":
            continue
        content = (entry.get("message") or {}).get("content")
        if isinstance(content, list):
            if any(isinstance(b, dict) and b.get("type") == "tool_result" for b in content):
                continue
            text = "\n".join(block_text(b) for b in content)
        elif isinstance(content, str):
            text = content
        else:
            continue
        if is_earlier_block(entry, text):
            count += 1
    return count


def session_files(transcript_path):
    """The main transcript plus every file under the session's subagents/."""
    files = [transcript_path]
    session_dir = transcript_path[: -len(".jsonl")] if transcript_path.endswith(".jsonl") else transcript_path
    for root, _dirs, names in os.walk(os.path.join(session_dir, "subagents")):
        files.extend(os.path.join(root, name) for name in sorted(names))
    return files


def unread_reports(reports, transcript_path):
    pending = {name: line for name, line in reports if line}
    for path in session_files(transcript_path):
        if not pending:
            break
        for text in tool_results(path):
            for name in [n for n, line in pending.items() if line in text]:
                del pending[name]
            if not pending:
                break
    return [name for name, _line in reports if name in pending]


def log(action, items):
    path = os.environ.get("RIG_ADDITION_LOG")
    if not path:
        return
    with open(path, "a", encoding="utf-8") as f:
        f.write(json.dumps({"event": "Stop", "action": action, "items": items}) + "\n")


def decide():
    event = json.load(sys.stdin)
    transcript_path = event["transcript_path"]
    if not os.path.isfile(transcript_path):
        # Without the transcript the block count cannot be kept, so never block.
        raise FileNotFoundError("transcript not found: " + transcript_path)
    project_dir = os.environ["CLAUDE_PROJECT_DIR"]

    unread = unread_reports(load_reports(project_dir), transcript_path)
    if unread and earlier_blocks(transcript_path) < MAX_BLOCKS:
        log("block", unread)
        reason = REASON_PREFIX + ", ".join(unread)
        print(json.dumps({"decision": "block", "reason": reason}))
    else:
        log("allow", unread)


def main():
    try:
        decide()
    except Exception as exc:
        # Fail open: a non-zero exit other than 2 is a non-blocking error, so
        # the stop goes ahead and the failure is visible in the rig log.
        print("read_before_stop: %s: %s" % (type(exc).__name__, exc), file=sys.stderr)
        try:
            log("error", [])
        except OSError:
            pass
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
