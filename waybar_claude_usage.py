#!/usr/bin/env python3
"""Waybar `custom/*` module adapter for claude_usage_parser.py.

Runs the existing Claude usage parser and re-emits its summary as the
`{"text", "tooltip", "class", "percentage"}` JSON object Waybar expects from
a `custom` module with `"return-type": "json"`.

This is the Wayland-bar counterpart to the GNOME Shell extension in this
repo: same data source and thresholds, different presentation surface.
"""

from __future__ import annotations

import json
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

ICON = "🤖"  # plain Unicode emoji so it renders regardless of icon-font coverage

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


def run_parser() -> dict[str, Any]:
    script = Path(__file__).resolve().with_name("claude_usage_parser.py")
    result = subprocess.run(
        [sys.executable, str(script)],
        capture_output=True,
        text=True,
        timeout=20,
    )
    return json.loads(result.stdout)


def compact_percent(value: Any) -> str:
    return f"{round(value)}%" if isinstance(value, (int, float)) else "—"


def format_reset(iso_date: Any) -> str:
    if not isinstance(iso_date, str) or not iso_date:
        return "reinicio no disponible"
    try:
        reset = datetime.fromisoformat(iso_date.replace("Z", "+00:00"))
    except ValueError:
        return "reinicio no disponible"
    remaining = int((reset - datetime.now(timezone.utc)).total_seconds() // 60)
    remaining = max(0, remaining)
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


def build_output(summary: dict[str, Any]) -> dict[str, Any]:
    session = summary.get("session") or {}
    weekly = summary.get("weekly") or {}
    error = summary.get("error")
    status = summary.get("status") or "unavailable"

    session_pct = session.get("percent")
    weekly_pct = weekly.get("percent")
    text = f"{ICON} {compact_percent(session_pct)} · {compact_percent(weekly_pct)}"

    lines = [
        f"Sesión (5h): {compact_percent(session_pct)} · {format_reset(session.get('resets_at'))}",
        f"Semana (7d): {compact_percent(weekly_pct)} · {format_reset(weekly.get('resets_at'))}",
    ]
    if error:
        code = error.get("code")
        message = ERROR_LABELS.get(code, error.get("message") or "Error desconocido")
        lines.append(f"⚠ {message}" + (" (datos anteriores)" if summary.get("stale") else ""))
    else:
        lines.append(f"Actualizado {format_updated(summary.get('last_updated'))}")

    percentages = [v for v in (session_pct, weekly_pct) if isinstance(v, (int, float))]

    return {
        "text": text,
        "tooltip": "\n".join(lines),
        "class": STATUS_CLASS.get(status, ""),
        "percentage": round(max(percentages)) if percentages else 0,
    }


def main() -> int:
    try:
        summary = run_parser()
    except Exception as error:  # parser crashed, timed out, or gave bad JSON
        json.dump(
            {
                "text": f"{ICON} —",
                "tooltip": f"No se pudo ejecutar claude_usage_parser.py: {error}",
                "class": "grey",
            },
            sys.stdout,
            ensure_ascii=False,
        )
        sys.stdout.write("\n")
        return 1

    json.dump(build_output(summary), sys.stdout, ensure_ascii=False)
    sys.stdout.write("\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
