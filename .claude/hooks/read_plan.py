"""Stop hook: before the first stop, show the agent what it has not opened.

The cheap variant of read-before-stop. A report is every file in
$CLAUDE_PROJECT_DIR/documents/. It counts as opened when its last non-empty
line appears in a tool result, either in the main session transcript (the
Stop event's transcript_path) or in any file under that session's subagents/
directory.

At the first stop, if any report is unopened, the hook blocks once. Its
message lists the unopened reports grouped by year and document type (both
inferred from the file names) and asks the agent to consider whether any of
them could change its verdict. It does not require the agent to read them.
Every later stop is allowed; earlier blocks are counted from this hook's own
messages in the transcript.

If RIG_ADDITION_LOG is set, every firing appends one JSON line to that file.
On any error the hook exits 1 (a non-blocking error), so the stop goes ahead.

The hook reads only the Stop event on stdin, the documents folder, the session
transcript and the session's subagents/ directory.
"""

import json
import os
import re
import sys

MAX_BLOCKS = 1
REASON_PREFIX = "Before giving your verdict, look at what you have not opened. "
REASON_SUFFIX = ("Consider whether any of these could change your verdict, and open the ones "
                 "that could. You need not read them all. This reminder is given once.")
YEAR = re.compile(r"(19|20)[0-9][0-9]\Z")
ORDINAL = re.compile(r"[0-9]{1,2}[a-z]?\Z")
NO_YEAR = "No year"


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
        if REASON_PREFIX in text:
            count += 1
    return count


def session_files(transcript_path):
    """The main transcript plus every file under the session's subagents/."""
    files = [transcript_path]
    session_dir = transcript_path[: -len(".jsonl")] if transcript_path.endswith(".jsonl") else transcript_path
    for root, _dirs, names in os.walk(os.path.join(session_dir, "subagents")):
        files.extend(os.path.join(root, name) for name in sorted(names))
    return files


def unopened_reports(reports, transcript_path):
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


def year_and_type(name):
    """(year, document type) inferred from a file name such as
    2009_3_annual_report_accounts.md or broker_note_2010_carrow.md.

    The year is the first 19xx/20xx word (NO_YEAR if none). The type is the
    words before the year if the year is not first (a third-party document
    with its author after the year), else the words after it, leaving out
    ordinals such as 3 or 1a."""
    stem = name.rsplit(".", 1)[0] if "." in name else name
    words = [w for w in re.split(r"[_\-\s]+", stem) if w]
    at = next((i for i, w in enumerate(words) if YEAR.match(w)), None)
    if at is None:
        year, kept = NO_YEAR, words
    else:
        year, kept = words[at], (words[:at] if at > 0 else words[at + 1:])
    doc_type = " ".join(w for w in kept if not ORDINAL.match(w.lower())).lower()
    return year, doc_type or "other"


def plan(unopened, total):
    """The block message's listing: one line per year, types in file order."""
    years = {}
    for name in unopened:
        year, doc_type = year_and_type(name)
        years.setdefault(year, {}).setdefault(doc_type, []).append(name)
    order = sorted(y for y in years if y != NO_YEAR) + ([NO_YEAR] if NO_YEAR in years else [])
    lines = ["%d of %d reports have not appeared in any tool result. By year and document type:"
             % (len(unopened), total)]
    for year in order:
        groups = "; ".join("%s (%s)" % (doc_type, ", ".join(names))
                           for doc_type, names in years[year].items())
        lines.append("- %s: %s" % (year, groups))
    return "\n".join(lines) + "\n"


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

    reports = load_reports(project_dir)
    unopened = unopened_reports(reports, transcript_path)
    if unopened and earlier_blocks(transcript_path) < MAX_BLOCKS:
        log("block", unopened)
        reason = REASON_PREFIX + plan(unopened, len(reports)) + REASON_SUFFIX
        print(json.dumps({"decision": "block", "reason": reason}))
    else:
        log("allow", unopened)


def main():
    try:
        decide()
    except Exception as exc:
        # Fail open: a non-zero exit other than 2 is a non-blocking error, so
        # the stop goes ahead and the failure is visible in the rig log.
        print("read_plan: %s: %s" % (type(exc).__name__, exc), file=sys.stderr)
        try:
            log("error", [])
        except OSError:
            pass
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
