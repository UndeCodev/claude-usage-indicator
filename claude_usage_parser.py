#!/usr/bin/env python3
"""Fetch Claude's real session (5h) and weekly (7d) usage limits.

Prints one JSON document (schema_version 2) and caches it for
waybar_claude_usage.py. Always exits 0: failures are reported in "error",
keeping the last known percentages with "stale": true.

Uses Claude Code's own OAuth token, read-only, against an undocumented
Anthropic endpoint. The token is never refreshed here: refreshing rotates it
and could log out running Claude Code sessions.
"""

from __future__ import annotations

import json
import os
import sys
import tempfile
import time
import urllib.error
import urllib.request
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

USAGE_URL = "https://api.anthropic.com/api/oauth/usage"
TIMEOUT_SECONDS = 10  # below the Waybar adapter's 20s subprocess timeout
WARNING_PERCENT = 80
CRITICAL_PERCENT = 95

ERROR_MESSAGES = {
    "not_authenticated": "Claude Code is not signed in",
    "session_expired": "Session expired. Open Claude Code to renew it",
    "rate_limited": "Claude paused usage updates. Try again later",
    "service_error": "Claude's usage service is unavailable",
    "network_error": "Could not connect to Claude",
    "invalid_response": "Unexpected response from Claude",
}


class UsageError(Exception):
    def __init__(self, code: str) -> None:
        super().__init__(code)
        self.code = code


class NoRedirect(urllib.request.HTTPRedirectHandler):
    """urllib would forward the Authorization header to the redirect target."""

    def redirect_request(self, *args: Any, **kwargs: Any) -> None:
        return None


def cache_path() -> Path:
    root = Path(os.environ.get("XDG_CACHE_HOME", Path.home() / ".cache"))
    return root / "claude-usage-indicator" / "usage.json"


def load_cache() -> dict[str, Any]:
    try:
        data = json.loads(cache_path().read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return data if isinstance(data, dict) else {}


def save_cache(summary: dict[str, Any]) -> None:
    # Atomic: the bar and the popup may read and write this concurrently.
    path = cache_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=path.parent, prefix=".usage-")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            json.dump(summary, f)
        os.replace(tmp, path)
    except BaseException:
        os.unlink(tmp)
        raise


def read_token() -> str:
    root = Path(os.environ.get("CLAUDE_CONFIG_DIR", Path.home() / ".claude"))
    try:
        oauth = json.loads((root / ".credentials.json").read_text(encoding="utf-8"))["claudeAiOauth"]
        token = oauth["accessToken"]
        expires_at = oauth.get("expiresAt")
    except (OSError, ValueError, KeyError, TypeError, AttributeError):
        raise UsageError("not_authenticated") from None
    if not isinstance(token, str) or not token:
        raise UsageError("not_authenticated")
    if isinstance(expires_at, (int, float)) and expires_at / 1000 <= time.time():
        raise UsageError("session_expired")
    return token


def fetch_usage(token: str) -> dict[str, Any]:
    request = urllib.request.Request(
        USAGE_URL,
        headers={
            "Authorization": f"Bearer {token}",
            "anthropic-beta": "oauth-2025-04-20",
            "User-Agent": "claude-usage-indicator",
        },
    )
    try:
        with urllib.request.build_opener(NoRedirect).open(request, timeout=TIMEOUT_SECONDS) as response:
            data = json.load(response)
    except urllib.error.HTTPError as error:
        if error.code in (401, 403):
            raise UsageError("session_expired") from None
        if error.code == 429:
            raise UsageError("rate_limited") from None
        raise UsageError("service_error") from None
    except ValueError:
        raise UsageError("invalid_response") from None
    except OSError:  # includes URLError and timeouts
        raise UsageError("network_error") from None
    if not isinstance(data, dict) or not {"five_hour", "seven_day"} <= data.keys():
        raise UsageError("invalid_response")
    return data


def usage_window(raw: Any) -> dict[str, Any]:
    raw = raw if isinstance(raw, dict) else {}
    percent = raw.get("utilization")
    return {
        "percent": percent if isinstance(percent, (int, float)) else None,
        "resets_at": raw.get("resets_at"),
    }


def status_for(*windows: dict[str, Any]) -> str:
    percents = [w["percent"] for w in windows if w.get("percent") is not None]
    if not percents:
        return "unavailable"
    if max(percents) >= CRITICAL_PERCENT:
        return "critical"
    if max(percents) >= WARNING_PERCENT:
        return "warning"
    return "normal"


def build_summary() -> dict[str, Any]:
    now = datetime.now(timezone.utc).isoformat()
    try:
        data = fetch_usage(read_token())
        session, weekly = usage_window(data["five_hour"]), usage_window(data["seven_day"])
        last_updated, error = now, None
    except UsageError as failure:
        cached = load_cache()
        session = cached.get("session") or usage_window(None)
        weekly = cached.get("weekly") or usage_window(None)
        last_updated = cached.get("last_updated")
        error = {"code": failure.code, "message": ERROR_MESSAGES[failure.code]}
    return {
        "schema_version": 2,
        "session": session,
        "weekly": weekly,
        "status": status_for(session, weekly),
        "error": error,
        "stale": error is not None,
        "last_updated": last_updated,  # last successful fetch
        "checked_at": now,  # last attempt, even if failed: throttles retries
    }


def main() -> int:
    summary = build_summary()
    try:
        save_cache(summary)
    except OSError as error:
        print(f"Could not write usage cache: {error}", file=sys.stderr)
    json.dump(summary, sys.stdout)
    sys.stdout.write("\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
