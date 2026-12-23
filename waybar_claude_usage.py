#!/usr/bin/env python3
"""Waybar `custom/*` module adapter for claude_usage_parser.py.

Runs the existing Claude usage parser and re-emits its summary as the
`{"text", "tooltip", "class", "percentage"}` JSON object Waybar expects from
a `custom` module with `"return-type": "json"`.

This is the Wayland-bar counterpart to the GNOME Shell extension in this
repo: same data source and thresholds, different presentation surface.

With --watch it keeps running and prints a line whenever something changes,
which is what lets the pet blink for a fraction of a second. Without it, it
prints once and exits. Real Anthropic API calls are throttled to
REFRESH_SECONDS; in between it re-reads the parser's own cache file.

The face is the user's own /buddy pet when the buddy-bridge mod (see
buddy-bridge/ in this repo) has shared it, else a plain one. Output is Pango
markup escaped here, so the Waybar module must not set `"escape": true`.

The actual popup (pet, speech bubble, per-window progress bars, refresh button) is
a separate Quickshell component — see quickshell/ClaudeUsageApp/ in this
repo — toggled from Waybar's "on-click" via `qs ipc call claude-usage
toggle`. It reads the same cache file this script throttles against, so
opening it also freshens what Waybar shows on the next tick.
"""

from __future__ import annotations

import html
import json
import os
import random
import subprocess
import sys
import threading
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

REFRESH_SECONDS = 120  # minimum time between real Anthropic API calls
BLINK_SECONDS = 0.14
BLINK_EVERY_SECONDS = (3, 7)  # random pause between blinks
BUDDY_LINE_MAX_CHARS = 42
GAP = "\u2003\u2002"  # em + en space: plain ones are too narrow in the bar's font

BUDDY_IDLE = "(xx)"
BUDDY_BLINK = "(--)"
BUDDY_COLOR = "#4eba65"
BUDDY_LINE_MAX_AGE_SECONDS = 30 * 60  # keep in sync with ClaudeUsageWindow.qml

STATUS_CLASS = {
    "critical": "red",
    "warning": "yellow",
    "unavailable": "grey",
}

ERROR_LABELS = {
    "not_authenticated": "Claude Code no tiene sesión activa",
    "session_expired": "La sesión de Claude Code expiró",
    "rate_limited": "Claude pausó las actualizaciones",
    "service_error": "Servicio de Claude no disponible",
    "network_error": "Sin conexión con Claude",
    "invalid_response": "Respuesta de Claude no interpretable",
}


def cache_path() -> Path:
    # Mirrors claude_usage_parser.py's own cache_path() so we read the exact
    # file it just wrote instead of tracking separate state.
    root = Path(os.environ.get("XDG_CACHE_HOME", Path.home() / ".cache"))
    return root / "claude-usage-indicator" / "usage.json"


def load_cached_summary() -> dict[str, Any] | None:
    try:
        data = json.loads(cache_path().read_text(encoding="utf-8"))
        return data if isinstance(data, dict) else None
    except (OSError, ValueError):
        return None


def is_stale(summary: dict[str, Any] | None, max_age_seconds: int) -> bool:
    return is_older(summary.get("checked_at") if summary else None, max_age_seconds)


def is_older(iso_date: Any, max_age_seconds: int) -> bool:
    if not isinstance(iso_date, str) or not iso_date:
        return True
    try:
        date = datetime.fromisoformat(iso_date.replace("Z", "+00:00"))
    except ValueError:
        return True
    return (datetime.now(timezone.utc) - date).total_seconds() > max_age_seconds


def run_parser() -> dict[str, Any]:
    script = Path(__file__).resolve().with_name("claude_usage_parser.py")
    result = subprocess.run(
        [sys.executable, str(script)],
        capture_output=True,
        text=True,
        timeout=20,
    )
    return json.loads(result.stdout)


def get_summary(force: bool = False) -> dict[str, Any]:
    cached = load_cached_summary()
    if force or is_stale(cached, REFRESH_SECONDS):
        try:
            return run_parser()
        except Exception:
            if cached is not None:
                return cached
            raise
    return cached


def compact_percent(value: Any) -> str:
    return f"{round(value)}%" if isinstance(value, (int, float)) else "—"


def format_reset(iso_date: Any) -> str:
    if not isinstance(iso_date, str) or not iso_date:
        return "reinicio no disponible"
    try:
        reset = datetime.fromisoformat(iso_date.replace("Z", "+00:00"))
    except ValueError:
        return "reinicio no disponible"
    remaining = max(0, int((reset - datetime.now(timezone.utc)).total_seconds() // 60))
    days, rem = divmod(remaining, 1440)
    hours, minutes = divmod(rem, 60)
    if days:
        return f"reinicia en {days}d {hours}h"
    if hours:
        return f"reinicia en {hours}h {minutes}min"
    if minutes:
        return f"reinicia en {minutes}min"
    return "reinicia ahora"


def format_updated(iso_date: Any) -> str:
    if not isinstance(iso_date, str) or not iso_date:
        return "sin actualizar"
    try:
        updated = datetime.fromisoformat(iso_date.replace("Z", "+00:00"))
    except ValueError:
        return "sin actualizar"
    return updated.astimezone().strftime("%H:%M")


def detail_lines(summary: dict[str, Any]) -> list[str]:
    session = summary.get("session") or {}
    weekly = summary.get("weekly") or {}
    error = summary.get("error")

    lines = [
        f"Sesión (5h): {compact_percent(session.get('percent'))} · {format_reset(session.get('resets_at'))}",
        f"Semana (7d): {compact_percent(weekly.get('percent'))} · {format_reset(weekly.get('resets_at'))}",
    ]
    if error:
        code = error.get("code")
        message = ERROR_LABELS.get(code, error.get("message") or "Error desconocido")
        lines.append(f"⚠ {message}" + (" (datos anteriores)" if summary.get("stale") else ""))
    else:
        lines.append(f"Actualizado {format_updated(summary.get('last_updated'))}")
    return lines


def load_buddy() -> dict[str, Any]:
    try:
        data = json.loads(cache_path().with_name("buddy.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return data if isinstance(data, dict) else {}


def buddy_frame(buddy: dict[str, Any], blinking: bool = False) -> str:
    face = buddy.get("face")
    if not isinstance(face, str) or not face:
        return BUDDY_BLINK if blinking else BUDDY_IDLE
    if blinking:
        face = buddy.get("face_blink") or face
    # Monospace, so a blink never shifts the rest of the bar.
    return f'<span font_family="monospace" weight="bold" color="{BUDDY_COLOR}">{html.escape(face)}</span>'


def buddy_line(buddy: dict[str, Any]) -> str | None:
    line = buddy.get("line")
    if not isinstance(line, str) or not line or is_older(buddy.get("said_at"), BUDDY_LINE_MAX_AGE_SECONDS):
        return None
    return line


def shorten(line: str) -> str:
    if len(line) <= BUDDY_LINE_MAX_CHARS:
        return line
    return line[: BUDDY_LINE_MAX_CHARS - 1].rstrip() + "…"


def build_output(summary: dict[str, Any], blinking: bool = False) -> dict[str, Any]:
    session = summary.get("session") or {}
    weekly = summary.get("weekly") or {}
    status = summary.get("status") or "unavailable"

    session_pct = session.get("percent")
    weekly_pct = weekly.get("percent")
    buddy = load_buddy()
    line = buddy_line(buddy)
    parts = [buddy_frame(buddy, blinking)]
    if line:
        parts[0] += f'\u2002<span style="italic" alpha="75%">{html.escape(shorten(line))}</span>'
    parts.append(f"{compact_percent(session_pct)} · {compact_percent(weekly_pct)}")
    text = GAP.join(parts)

    percentages = [v for v in (session_pct, weekly_pct) if isinstance(v, (int, float))]

    return {
        "text": text,
        "tooltip": html.escape("\n".join(([f"{buddy.get('name') or 'Buddy'}: {line}", ""] if line else []) + detail_lines(summary))),
        "class": STATUS_CLASS.get(status, ""),
        "percentage": round(max(percentages)) if percentages else 0,
    }


def failure_output(error: Exception) -> dict[str, Any]:
    return {
        "text": f"{buddy_frame(load_buddy())}{GAP}—",
        "tooltip": html.escape(f"No se pudo ejecutar claude_usage_parser.py: {error}"),
        "class": "grey",
    }


def emit(output: dict[str, Any]) -> None:
    print(json.dumps(output, ensure_ascii=False), flush=True)


def watch() -> None:
    latest: dict[str, Any] = {}

    def refresh() -> None:
        # On its own thread: a slow network must not freeze the pet.
        while True:
            try:
                latest["summary"] = get_summary()
                latest.pop("error", None)
            except Exception as error:  # parser crashed, timed out, or gave bad JSON
                latest["error"] = error
                time.sleep(REFRESH_SECONDS)
            time.sleep(1)

    def current(blinking: bool = False) -> dict[str, Any]:
        if "summary" in latest:
            return build_output(latest["summary"], blinking)
        if "error" in latest:
            return failure_output(latest["error"])
        return build_output(load_cached_summary() or {}, blinking)

    threading.Thread(target=refresh, daemon=True).start()
    shown = None
    next_blink = time.monotonic() + random.uniform(*BLINK_EVERY_SECONDS)
    while True:
        if time.monotonic() >= next_blink:
            emit(current(blinking=True))
            shown = None
            time.sleep(BLINK_SECONDS)
            next_blink = time.monotonic() + random.uniform(*BLINK_EVERY_SECONDS)
        output = current()
        if output != shown:
            emit(output)
            shown = output
        time.sleep(0.5)


def main() -> int:
    if "--watch" in sys.argv[1:]:
        try:
            watch()
        except (BrokenPipeError, KeyboardInterrupt):  # Waybar went away
            os.dup2(os.open(os.devnull, os.O_WRONLY), sys.stdout.fileno())
        return 0
    try:
        emit(build_output(get_summary()))
    except Exception as error:  # parser crashed, timed out, or gave bad JSON
        emit(failure_output(error))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
