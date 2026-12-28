"""Gathers the bot's own records into one small file for the phone dashboard.

    python3 -m bot.page       rewrite reports/dashboard.json

It only reads the records and copies figures out of them. The page itself is in docs/ and
fetches this file each time it is opened. Nothing here can trade or change a rule or limit.
"""
import json
import re
import time
from pathlib import Path

from backtest import files as F
from bot import hands, records, slow, trial
from risk.approve import allowed_rules, is_approved
from risk.settings import load as load_settings

OUT, WATCH, ORDERS = "dashboard.json", "watch.json", "orders.json"
CHECKED = re.compile(r"^(\d{4}-\d\d-\d\d \d\d:\d\d) checked .* account \$([\d.]+)$")
ERROR = re.compile(r"^(\d{4}-\d\d-\d\d \d\d:\d\d) ERROR (night shift: )?(.*)$")
KEEP_POINTS, KEEP_TRADES, KEEP_ORDERS = 200, 50, 20


def _json(path):
    return json.loads(path.read_text()) if path.exists() else None


def save_watch(root, out, now_ms):
    """The figures of reports/watch.md, as data. Called by the night shift."""
    F.write_json(Path(root) / "reports" / WATCH, {
        "updated": F.when(now_ms), "candles": out["candles"], "problems": out["problems"],
        "rules": {n: {"closed": r["closed"], "open": r["open"], "return_pct": r["now"]["return_pct"],
                      "t_stat": r["now"]["t_stat"], "looks": r["looks"]} for n, r in out["rules"].items()}})


def history(lines) -> list:
    """[[time, account], ...] from bot.log. Once it is long, older days keep only their last check."""
    points = [[m[1], float(m[2])] for m in map(CHECKED.match, lines) if m]
    if len(points) <= KEEP_POINTS:
        return points
    recent = points[-KEEP_POINTS // 2:]
    days = {p[0][:10]: p for p in points[:-len(recent)]}
    return list(days.values()) + recent


def last_error(lines, night, since):
    """The newest error after the last good run, or None."""
    for m in reversed([m for m in map(ERROR.match, lines) if m]):
        if bool(m[2]) == night:
            return {"time": m[1], "text": m[3][:300]} if m[1] >= (since or "") else None
    return None


def account(root, s, log):
    state = _json(root / "reports" / "state.json")
    flag = root / "STOP.flag"
    out = {"start": s.paper_money, "equity": s.paper_money, "started": None, "open": [], "closed": [],
           "closed_count": 0, "history": history(log), "stopped": flag.exists(),
           "limits_approved": is_approved(root), "rules_in_use": allowed_rules(root),
           "stopped_by_you": flag.exists() and "by the owner" in flag.read_text(), "paused": None, "sat_out": [], "orders": (_json(root / "reports" / ORDERS) or [])[-KEEP_ORDERS:][::-1]}
    if not state:
        return out, None
    marks, own = state["desk"]["marks"], state.get("owner") or {}
    out |= {"paused": own.get("paused"), "sat_out": own.get("sat_out", [])}
    for p in state["desk"]["positions"]:
        now = marks.get(p["coin"], p["entry"])
        out["open"].append({"rule": p["rule"], "coin": p["coin"], "opened": F.when(p["entry_t"]), "qty": p["qty"],
                            "entry": p["entry"], "stop": p["stop"], "price": now, "pnl": p["qty"] * now - p["paid"],
                            "id": p["entry_t"], "paid": p["paid"], "target": p["target"],
                            "changed": hands.key(p["rule"], p["coin"], p["entry_t"]) in own.get("changed", {})})
    done = [{"rule": t["rule"], "coin": t["coin"], "opened": F.when(t["entry_t"]), "sold": F.when(t["exit_t"]),
             "entry": t["entry"], "exit": t["exit"], "pnl": t["pnl"], "reason": t["reason"],
             "by_owner": t.get("by_owner")} for t in state["closed"]]
    out |= {"equity": state["equity"], "started": state["started"], "closed": done[-KEEP_TRADES:][::-1],
            "closed_count": len(done)}
    return out, state["updated"]


def on_trial(root):
    """The owner's paper trial of rules that failed their tests, or None. Lists the rules it can use now."""
    t = trial.read(root)
    return {"started": t["started"], "rules": [r.NAME for r, _, _ in trial.rules(root)[0]]} if t else None


def watching(root):
    reports = root / "reports"
    plan, seen = _json(reports / "watch-plan.json"), _json(reports / WATCH)
    if not plan:
        return None
    figures = seen["rules"] if seen else {}
    trades = [{k: r[k] for k in ("rule", "coin", "bought", "sold", "bought_at", "sold_at", "result_usd", "why_sold")}
              for r in F.rows(reports / "watch-trades.csv")]
    return {"start": plan["start"], "final": plan["final"], "look_every": plan["look_every_trades"],
            "money": plan["account"]["paper_money"], "min_t": plan["account"]["min_t"],
            "updated": seen["updated"] if seen else None, "candles": seen["candles"] if seen else None,
            "problems": seen["problems"] if seen else [],
            "rules": [{"name": n, "line": r["line"], "seen": figures.get(n)} for n, r in plan["rules"].items()],
            "trades": trades[-KEEP_TRADES:][::-1]}


def slow_rule(root):
    """The slow Bitcoin rule's own account. A fault in it must not take the rest of the page down."""
    try:
        return slow.for_page(root)
    except Exception as e:
        return {"now": None, "broken": f"{type(e).__name__}: {e}"[:200]}


def tests(root):
    """How each rule did: its chosen setting on the older prices, then on the unseen ones."""
    rules = {}
    for r in F.rows(root / "reports" / "trials.csv"):
        if r["status"] not in ("KILLED", "PASSED"):
            continue
        name = Path(r["rule_file"]).stem
        part = {"trades": int(r["trades"]), "return_pct": float(r["return_after_costs_pct"]), "t_stat": float(r["t_stat"])}
        unseen = r["data_part"].startswith("unseen")
        rules[name] = {"name": name, "line": r["rule_in_one_line"], "date": r["date"], "reason": r["reason"],
                       "passed": r["status"] == "PASSED", "older": None if unseen else part,
                       "unseen": part if unseen else None, "settings": r["settings_tried"]}
    for r in F.rows(root / "reports" / "trials.csv"):
        x = rules.get(Path(r["rule_file"]).stem)
        if x and r["status"] == "TRIED" and r["settings_tried"] == x["settings"]:
            x["older"] = {"trades": int(r["trades"]), "return_pct": float(r["return_after_costs_pct"]),
                          "t_stat": float(r["t_stat"])}
    return [{k: v for k, v in x.items() if k != "settings"} for x in rules.values()]


def collect(root, now_ms) -> dict:
    root = Path(root)
    reports, s = root / "reports", load_settings(root)
    log = (reports / "bot.log").read_text().splitlines() if (reports / "bot.log").exists() else []
    head = (reports / "brief.md").read_text().splitlines()[0] if (reports / "brief.md").exists() else ""
    night = head.removeprefix("# Brief, ") or None
    desk, bot = account(root, s, log)
    return {"made": F.when(now_ms), "account": desk, "trial": on_trial(root), "watch": watching(root), "tests": tests(root),
            "chart": records.for_page(root), "slow": slow_rule(root),
            "limits": {"risk_per_trade": s.risk_per_trade, "max_open_trades": s.max_open_trades,
                       "daily_loss_stop": s.daily_loss_stop, "markets": list(s.markets)},
            "runs": {"bot": {"last": bot, "error": last_error(log, False, bot)},
                     "night": {"last": night, "error": last_error(log, True, night)}}}


def refresh(root, now_ms=None):
    """Rewrites the file. A fault here is logged and never stops the bot."""
    root, now_ms = Path(root), now_ms or int(time.time() * 1000)
    try:
        F.write_json(root / "reports" / OUT, collect(root, now_ms))
        return True
    except Exception as e:
        F.log(root / "reports" / "bot.log", f"dashboard not updated ({type(e).__name__}: {e})", now_ms)
        return False


if __name__ == "__main__":
    raise SystemExit(0 if refresh(Path(__file__).resolve().parents[1]) else 1)
