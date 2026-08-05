#!/usr/bin/env python3
"""
Claude Usage Parser
Parses Claude Code CLI session logs in ~/.claude/projects/*/*.jsonl
Generates structured JSON usage summary for GNOME Shell Extension.
"""

import os
import sys
import json
import glob
import time
from datetime import datetime, timezone, timedelta

PRICING = {
    # model substring: (input_per_1m, output_per_1m, cache_write_per_1m, cache_read_per_1m)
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
    # Strip common path prefixes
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
    # Clean worktree suffixes
    if "--claude-worktrees-" in name:
        parts = name.split("--claude-worktrees-")
        name = f"{parts[0]} ({parts[1]})"
    return name or "Global"

def parse_usage(daily_budget=50.0, weekly_budget=250.0):
    projects_dir = os.path.expanduser("~/.claude/projects")
    now_utc = datetime.now(timezone.utc)
    
    # Calculate boundaries using local time logic converted to UTC
    now_local = datetime.now()
    today_start_local = now_local.replace(hour=0, minute=0, second=0, microsecond=0)
    today_start_utc = datetime.fromtimestamp(today_start_local.timestamp(), tz=timezone.utc)
    
    # Monday of current week
    week_start_local = today_start_local - timedelta(days=today_start_local.weekday())
    week_start_utc = datetime.fromtimestamp(week_start_local.timestamp(), tz=timezone.utc)
    
    # First day of current month
    month_start_local = today_start_local.replace(day=1)
    month_start_utc = datetime.fromtimestamp(month_start_local.timestamp(), tz=timezone.utc)

    summary = {
        "active_session": None,
        "today": {"tokens": 0, "cost": 0.0, "messages": 0, "input": 0, "output": 0, "cache_write": 0, "cache_read": 0},
        "weekly": {"tokens": 0, "cost": 0.0, "messages": 0, "input": 0, "output": 0, "cache_write": 0, "cache_read": 0},
        "monthly": {"tokens": 0, "cost": 0.0, "messages": 0, "input": 0, "output": 0, "cache_write": 0, "cache_read": 0},
        "total": {"tokens": 0, "cost": 0.0, "messages": 0, "input": 0, "output": 0, "cache_write": 0, "cache_read": 0},
        "models": {},
        "projects": [],
        "budget": {
            "daily_limit": daily_budget,
            "weekly_limit": weekly_budget,
            "today_cost": 0.0,
            "today_percent": 0.0,
            "weekly_cost": 0.0,
            "weekly_percent": 0.0,
            "warning_level": "ok"
        },
        "last_updated": now_utc.isoformat()
    }

    if not os.path.exists(projects_dir):
        return summary

    all_files = glob.glob(os.path.join(projects_dir, "*", "*.jsonl"))
    if not all_files:
        return summary

    # Find file with newest modification time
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

    proj_map = {}

    for fpath in all_files:
        proj_dir_name = os.path.dirname(fpath)
        proj_name = clean_project_name(proj_dir_name)
        
        if proj_name not in proj_map:
            proj_map[proj_name] = {"name": proj_name, "tokens": 0, "cost": 0.0, "sessions": 0}
        proj_map[proj_name]["sessions"] += 1

        is_latest_file = (fpath == latest_session_file)
        
        curr_session_stats = {
            "sessionId": None,
            "project": proj_name,
            "model": "unknown",
            "tokens": 0,
            "cost": 0.0,
            "messages": 0,
            "input": 0,
            "output": 0,
            "cache_write": 0,
            "cache_read": 0,
            "start_time": None,
            "last_time": None,
            "active": is_latest_file and (time.time() - latest_mtime < 1800) # active if modified within 30m
        }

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
                    ts_dt = None
                    if ts_str:
                        try:
                            ts_dt = datetime.fromisoformat(ts_str.replace("Z", "+00:00"))
                        except Exception:
                            pass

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

                        # Accumulate Total
                        summary["total"]["tokens"] += tot_t
                        summary["total"]["cost"] += cost
                        summary["total"]["messages"] += 1
                        summary["total"]["input"] += in_t
                        summary["total"]["output"] += out_t
                        summary["total"]["cache_write"] += cw_t
                        summary["total"]["cache_read"] += cr_t

                        # Accumulate Project
                        proj_map[proj_name]["tokens"] += tot_t
                        proj_map[proj_name]["cost"] += cost

                        # Accumulate Models
                        if model not in summary["models"]:
                            summary["models"][model] = {"tokens": 0, "cost": 0.0, "messages": 0}
                        summary["models"][model]["tokens"] += tot_t
                        summary["models"][model]["cost"] += cost
                        summary["models"][model]["messages"] += 1

                        # Time-based accumulation
                        if ts_dt:
                            if ts_dt >= today_start_utc:
                                summary["today"]["tokens"] += tot_t
                                summary["today"]["cost"] += cost
                                summary["today"]["messages"] += 1
                                summary["today"]["input"] += in_t
                                summary["today"]["output"] += out_t
                                summary["today"]["cache_write"] += cw_t
                                summary["today"]["cache_read"] += cr_t

                            if ts_dt >= week_start_utc:
                                summary["weekly"]["tokens"] += tot_t
                                summary["weekly"]["cost"] += cost
                                summary["weekly"]["messages"] += 1
                                summary["weekly"]["input"] += in_t
                                summary["weekly"]["output"] += out_t
                                summary["weekly"]["cache_write"] += cw_t
                                summary["weekly"]["cache_read"] += cr_t

                            if ts_dt >= month_start_utc:
                                summary["monthly"]["tokens"] += tot_t
                                summary["monthly"]["cost"] += cost
                                summary["monthly"]["messages"] += 1
                                summary["monthly"]["input"] += in_t
                                summary["monthly"]["output"] += out_t
                                summary["monthly"]["cache_write"] += cw_t
                                summary["monthly"]["cache_read"] += cr_t

                        # Accumulate Session
                        if is_latest_file:
                            curr_session_stats["sessionId"] = msg_data.get("sessionId", "active")
                            curr_session_stats["model"] = model
                            curr_session_stats["tokens"] += tot_t
                            curr_session_stats["cost"] += cost
                            curr_session_stats["messages"] += 1
                            curr_session_stats["input"] += in_t
                            curr_session_stats["output"] += out_t
                            curr_session_stats["cache_write"] += cw_t
                            curr_session_stats["cache_read"] += cr_t
                            if not curr_session_stats["start_time"] and ts_str:
                                curr_session_stats["start_time"] = ts_str
                            if ts_str:
                                curr_session_stats["last_time"] = ts_str

        except OSError:
            pass

        if is_latest_file and curr_session_stats["tokens"] > 0:
            summary["active_session"] = curr_session_stats

    # Projects list sorted by tokens
    summary["projects"] = sorted(proj_map.values(), key=lambda x: x["tokens"], reverse=True)

    # Calculate model percentage
    tot_tok = summary["total"]["tokens"] or 1
    for m, data in summary["models"].items():
        data["percent"] = round((data["tokens"] / tot_tok) * 100.0, 1)

    # Calculate budgets
    today_c = summary["today"]["cost"]
    weekly_c = summary["weekly"]["cost"]
    
    d_pct = round((today_c / daily_budget) * 100.0, 1) if daily_budget > 0 else 0.0
    w_pct = round((weekly_c / weekly_budget) * 100.0, 1) if weekly_budget > 0 else 0.0
    
    warn_lvl = "ok"
    if d_pct >= 100.0 or w_pct >= 100.0:
        warn_lvl = "exceeded"
    elif d_pct >= 80.0 or w_pct >= 80.0:
        warn_lvl = "warning"

    summary["budget"] = {
        "daily_limit": daily_budget,
        "weekly_limit": weekly_budget,
        "today_cost": round(today_c, 2),
        "today_percent": d_pct,
        "weekly_cost": round(weekly_c, 2),
        "weekly_percent": w_pct,
        "warning_level": warn_lvl
    }

    return summary

if __name__ == "__main__":
    d_bud = 50.0
    w_bud = 250.0
    if len(sys.argv) > 1:
        try:
            d_bud = float(sys.argv[1])
        except ValueError:
            pass
    if len(sys.argv) > 2:
        try:
            w_bud = float(sys.argv[2])
        except ValueError:
            pass

    data = parse_usage(d_bud, w_bud)
    output_path = os.path.expanduser("~/.claude/usage_summary.json")
    try:
        with open(output_path, "w", encoding="utf-8") as f:
            json.dump(data, f, indent=2)
    except Exception as e:
        sys.stderr.write(f"Error writing usage_summary.json: {e}\n")

    # Print to stdout for CLI use
    print(json.dumps(data, indent=2))
