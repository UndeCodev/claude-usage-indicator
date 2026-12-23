#!/usr/bin/env python3
"""Report the repo Claude Code most recently touched, for the popup subtitle.

Reads the tail of ~/.claude/history.jsonl — Claude Code's own cross-session
prompt log, machine-wide across every interactive and background session —
and takes the last entry's "project" field. Far more reliable than trying
to infer this from window titles or process trees.
"""

from __future__ import annotations

import json
import os
import sys
import time
from pathlib import Path

HISTORY = Path.home() / ".claude" / "history.jsonl"
MAX_AGE_SECONDS = 60 * 60  # after this, call it stale rather than "current"


def tail_lines(path: Path, min_lines: int = 5, block: int = 8192) -> list[str]:
    try:
        with path.open("rb") as f:
            f.seek(0, os.SEEK_END)
            size = f.tell()
            data = b""
            while size > 0 and data.count(b"\n") < min_lines:
                step = min(block, size)
                size -= step
                f.seek(size)
                data = f.read(step) + data
    except OSError:
        return []
    return [line for line in data.decode("utf-8", "ignore").splitlines() if line.strip()]


def main() -> int:
    for line in reversed(tail_lines(HISTORY)):
        try:
            entry = json.loads(line)
        except ValueError:
            continue
        project = entry.get("project")
        if not isinstance(project, str) or not project:
            continue
        timestamp = entry.get("timestamp")
        age = time.time() - (timestamp / 1000) if isinstance(timestamp, (int, float)) else None
        repo = os.path.basename(project.rstrip("/")) or project
        json.dump(
            {"repo": repo, "path": project, "stale": bool(age is not None and age > MAX_AGE_SECONDS)},
            sys.stdout,
        )
        return 0

    json.dump({"repo": None}, sys.stdout)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
