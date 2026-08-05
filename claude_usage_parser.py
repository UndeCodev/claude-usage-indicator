#!/usr/bin/env python3
"""
Claude Usage Parser - Minimalist Focus (5h Session & Weekly)
Parses Claude Code CLI session logs in ~/.claude/projects/*/*.jsonl
Calculates 5-hour rolling session window and weekly cumulative usage.
"""

import os
import sys
import json
import glob
import time
from datetime import datetime, timezone, timedelta

PRICING = {
    "claude-3-5-sonnet": (3.00, 15.00, 3.75, 0.30),
    "claude-sonnet-5": (3.00, 15.00, 3.75, 0.30),
    "claude-3-7-sonnet": (3.00, 15.00, 3.75, 0.30),
    "claude-3-opus": (15.00, 75.00, 18.75, 1.50),
    "claude-opus-5": (15.00, 75.00, 18.75, 1.50),
    "claude-opus-4-8": (15.00, 75.00, 18.75, 1.50),
    "claude-3-haiku": (0.25, 1.25, 0.30, 0.03),
    "claude-3-5-haiku": (0.80, 4.00, 1.00, 0.08),
    "claude-haiku-4": (0.80, 4.00, 1.00, 0.08),
    "claude-fable-5": (3.00, 15.00, 3.75, 0.30),
}

DEFAULT_RATES = (3.00, 15.00, 3.75, 0.30)

def get_rates(model_name):
    if not model_name:
        return DEFAULT_RATES
    m_lower = model_name.lower()
    for key, rates in PRICING.items():
        if key in m_lower:
            return rates
    return DEFAULT_RATES

def compute_cost(model_name, in_t, out_t, cw_t, cr_t):
    r_in, r_out, r_cw, r_cr = get_rates(model_name)
    return (
        (in_t / 1_000_000.0) * r_in +
        (out_t / 1_000_000.0) * r_out +
        (cw_t / 1_000_000.0) * r_cw +
        (cr_t / 1_000_000.0) * r_cr
    )

def clean_project_name(path_str):
    name = os.path.basename(path_str)
    prefixes = [
        "-home-undecode-Documents-R4D-",
        "-home-undecode-Documents-",
        "-home-undecode-",
        "-home-"
    ]
    for p in prefixes:
        if name.startswith(p):
            name = name[len(p):]
            break
    if "--claude-worktrees-" in name:
        parts = name.split("--claude-worktrees-")
        name = parts[0]
    return name or "Global"

def parse_usage(weekly_budget=250.0):
    projects_dir = os.path.expanduser("~/.claude/projects")
    now_utc = datetime.now(timezone.utc)
    
    # 5-hour rolling session window
    session_5h_start = now_utc - timedelta(hours=5)
    
    # Current calendar week starting Monday local time
    now_local = datetime.now()
    today_start_local = now_local.replace(hour=0, minute=0, second=0, microsecond=0)
    week_start_local = today_start_local - timedelta(days=today_start_local.weekday())
    week_start_utc = datetime.fromtimestamp(week_start_local.timestamp(), tz=timezone.utc)

    summary = {
        "session_5h": {
            "tokens": 0,
            "cost": 0.0,
            "messages": 0,
            "input": 0,
            "output": 0,
            "cache_write": 0,
            "cache_read": 0,
            "active_model": "unknown",
            "active_project": "ninguno",
            "has_activity": False
        },
        "weekly": {
            "tokens": 0,
            "cost": 0.0,
            "messages": 0,
            "input": 0,
            "output": 0,
            "cache_write": 0,
            "cache_read": 0,
            "budget_limit": weekly_budget,
            "budget_percent": 0.0
        },
        "status": "ok",
        "last_updated": now_utc.isoformat()
    }

    if not os.path.exists(projects_dir):
        return summary

    all_files = glob.glob(os.path.join(projects_dir, "*", "*.jsonl"))
    if not all_files:
        return summary

    latest_mtime = 0
    latest_session_file = None
    for fpath in all_files:
        try:
            mt = os.path.getmtime(fpath)
            if mt > latest_mtime:
                latest_mtime = mt
                latest_session_file = fpath
        except OSError:
            pass

    for fpath in all_files:
        proj_dir_name = os.path.dirname(fpath)
        proj_name = clean_project_name(proj_dir_name)
        is_latest_file = (fpath == latest_session_file)

        try:
            with open(fpath, "r", encoding="utf-8", errors="ignore") as f:
                for line in f:
                    if not line.strip():
                        continue
                    try:
                        msg_data = json.loads(line)
                    except Exception:
                        continue

                    ts_str = msg_data.get("timestamp")
                    if not ts_str:
                        continue
                    try:
                        ts_dt = datetime.fromisoformat(ts_str.replace("Z", "+00:00"))
                    except Exception:
                        continue

                    msg = msg_data.get("message", {})
                    usage = msg.get("usage")
                    model = msg.get("model", "unknown")

                    if usage:
                        in_t = usage.get("input_tokens", 0)
                        out_t = usage.get("output_tokens", 0)
                        cw_t = usage.get("cache_creation_input_tokens", 0)
                        cr_t = usage.get("cache_read_input_tokens", 0)
                        tot_t = in_t + out_t + cw_t + cr_t
                        cost = compute_cost(model, in_t, out_t, cw_t, cr_t)

                        # 5-hour rolling session accumulation
                        if ts_dt >= session_5h_start:
                            s5 = summary["session_5h"]
                            s5["tokens"] += tot_t
                            s5["cost"] += cost
                            s5["messages"] += 1
                            s5["input"] += in_t
                            s5["output"] += out_t
                            s5["cache_write"] += cw_t
                            s5["cache_read"] += cr_t
                            s5["has_activity"] = True
                            if is_latest_file:
                                s5["active_model"] = model
                                s5["active_project"] = proj_name

                        # Weekly accumulation
                        if ts_dt >= week_start_utc:
                            w = summary["weekly"]
                            w["tokens"] += tot_t
                            w["cost"] += cost
                            w["messages"] += 1
                            w["input"] += in_t
                            w["output"] += out_t
                            w["cache_write"] += cw_t
                            w["cache_read"] += cr_t

        except OSError:
            pass

    # Round costs & budget percent
    summary["session_5h"]["cost"] = round(summary["session_5h"]["cost"], 2)
    w_cost = round(summary["weekly"]["cost"], 2)
    summary["weekly"]["cost"] = w_cost

    w_pct = round((w_cost / weekly_budget) * 100.0, 1) if weekly_budget > 0 else 0.0
    summary["weekly"]["budget_percent"] = w_pct

    if w_pct >= 100.0:
        summary["status"] = "exceeded"
    elif w_pct >= 80.0:
        summary["status"] = "warning"
    else:
        summary["status"] = "ok"

    return summary

if __name__ == "__main__":
    w_bud = 250.0
    if len(sys.argv) > 1:
        try:
            w_bud = float(sys.argv[1])
        except ValueError:
            pass

    data = parse_usage(w_bud)
    output_path = os.path.expanduser("~/.claude/usage_summary.json")
    try:
        with open(output_path, "w", encoding="utf-8") as f:
            json.dump(data, f, indent=2)
    except Exception as e:
        sys.stderr.write(f"Error writing usage_summary.json: {e}\n")

    print(json.dumps(data, indent=2))
