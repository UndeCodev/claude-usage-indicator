#!/usr/bin/env python3
"""Waybar `custom/*` module adapter for claude_usage_parser.py.

Runs the existing Claude usage parser and re-emits its summary as the
`{"text", "tooltip", "class", "percentage"}` JSON object Waybar expects from
a `custom` module with `"return-type": "json"`.

This is the Wayland-bar counterpart to the GNOME Shell extension in this
repo: same data source and thresholds, different presentation surface.

Two things the plain "shell out every tick" version got wrong, fixed here:

- Waybar polls this script every few seconds so the panel mascot can blink,
  but claude_usage_parser.py always hits the Anthropic API — polling that
  fast would hammer it. So real fetches are throttled to REFRESH_SECONDS;
  in between, we just re-read the parser's own cache file (cheap, offline)
  to keep rendering fresh-looking output and animate the mascot.
- Waybar `custom` modules have no popup menu. Left-click instead forces an
  immediate refresh and fires a notification with the same detail the old
  GNOME Shell popup showed (session/weekly breakdown + last update time).
"""

from __future__ import annotations

import json
import os
import subprocess
import sys
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

REFRESH_SECONDS = 120  # minimum time between real Anthropic API calls
BLINK_EVERY_N_TICKS = 5  # with interval=3s in modules.json, blinks ~every 15s

BUDDY_IDLE = "(xx)"
BUDDY_BLINK = "(--)"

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
    checked_at = summary.get("checked_at") if summary else None
    if not isinstance(checked_at, str) or not checked_at:
        return True
    try:
        checked = datetime.fromisoformat(checked_at.replace("Z", "+00:00"))
    except ValueError:
        return True
    return (datetime.now(timezone.utc) - checked).total_seconds() > max_age_seconds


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


def buddy_frame() -> str:
    tick = int(time.time() // 3)  # keep in sync with modules.json "interval"
    return BUDDY_BLINK if tick % BLINK_EVERY_N_TICKS == 0 else BUDDY_IDLE


def build_output(summary: dict[str, Any]) -> dict[str, Any]:
    session = summary.get("session") or {}
    weekly = summary.get("weekly") or {}
    status = summary.get("status") or "unavailable"

    session_pct = session.get("percent")
    weekly_pct = weekly.get("percent")
    text = f"{buddy_frame()} {compact_percent(session_pct)} · {compact_percent(weekly_pct)}"

    percentages = [v for v in (session_pct, weekly_pct) if isinstance(v, (int, float))]

    return {
        "text": text,
        "tooltip": "\n".join(detail_lines(summary)),
        "class": STATUS_CLASS.get(status, ""),
        "percentage": round(max(percentages)) if percentages else 0,
    }


def render() -> int:
    try:
        summary = get_summary(force=False)
    except Exception as error:  # parser crashed, timed out, or gave bad JSON
        json.dump(
            {
                "text": f"{BUDDY_IDLE} —",
                "tooltip": f"No se pudo ejecutar claude_usage_parser.py: {error}",
                "class": "grey",
            },
            sys.stdout,
            ensure_ascii=False,
        )
        sys.stdout.write("\n")
        return 0

    json.dump(build_output(summary), sys.stdout, ensure_ascii=False)
    sys.stdout.write("\n")
    return 0


def click() -> int:
    """Force a fresh check and surface it as a notification (no native
    popup menu exists for Waybar custom modules)."""
    try:
        summary = get_summary(force=True)
    except Exception as error:
        subprocess.run(
            ["notify-send", "-a", "Claude Buddy", "Claude Buddy", f"No se pudo actualizar: {error}"],
            check=False,
        )
        return 0

    body = "\n".join(detail_lines(summary))
    subprocess.run(
        ["notify-send", "-a", "Claude Buddy", "Claude Buddy · Uso incluido", body],
        check=False,
    )
    return 0


def main() -> int:
    if "--click" in sys.argv:
        return click()
    return render()


if __name__ == "__main__":
    raise SystemExit(main())
