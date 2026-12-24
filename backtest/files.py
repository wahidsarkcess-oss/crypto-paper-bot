"""Small helpers for the report files. Rows are added, never changed."""
import csv
import json
import os
from datetime import datetime, timezone
from pathlib import Path

IDEAS = ["date", "market", "timeframe", "setup", "reason", "data_file", "status"]
TRIALS = ["trial_id", "date", "market", "timeframe", "idea", "rule_file", "rule_in_one_line",
          "settings_tried", "data_part", "trades", "t_stat", "deflated_sharpe",
          "return_after_costs_pct", "daily_sharpe", "rule_hash", "status", "reason"]
OPENED = ["rule", "date", "rule_hash", "settings"]
WINNERS = ["rule", "date", "rule_hash", "settings", "trades", "t_stat", "deflated_sharpe",
           "return_after_costs_pct", "worst_drop", "mean_r", "sd_r", "trades_per_day", "cost_per_trade_pct"]
VERDICTS = ["rule", "date", "verdict", "reason"]
TRADES = ["time", "side", "price", "size", "fees", "slippage", "reason", "coin", "rule"]


def rows(path):
    path = Path(path)
    if not path.exists():
        return []
    with open(path, newline="") as f:
        return list(csv.DictReader(f))


def add(path, columns, new):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    fresh = not path.exists() or path.stat().st_size == 0
    with open(path, "a", newline="") as f:
        w = csv.DictWriter(f, columns, lineterminator="\n")
        if fresh:
            w.writeheader()
        w.writerows(new)


def write_json(path, value):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(value, indent=1))
    os.replace(tmp, path)


def log(path, text, now_ms):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "a") as f:
        f.write(f"{when(now_ms)} {text}\n")


def when(ms) -> str:
    return datetime.fromtimestamp(ms / 1000, timezone.utc).strftime("%Y-%m-%d %H:%M")
