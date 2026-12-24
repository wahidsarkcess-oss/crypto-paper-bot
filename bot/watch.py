"""Watches rules on prices that did not exist when the watch began. No trades, no AI.

    python3 -m bot.watch       update reports/watch.md from the saved prices

Everything that decides the answer is fixed in reports/watch-plan.json before the first
record. Each run works the whole watch out again from the first candle, so a missed night
loses nothing.
"""
import hashlib
import json
import sys
import time
from dataclasses import asdict
from datetime import datetime, timezone
from pathlib import Path

from backtest import files as F
from backtest import rules as R
from backtest.desk import simulate
from backtest.recheck import recheck
from backtest.stats import daily_returns, deflated_sharpe, summary
from data import store
from risk.settings import Settings, load as load_settings
from risk.wall import Wall

PLAN, REPORT, TRADES = "watch-plan.json", "watch.md", "watch-trades.csv"
CODE = ("backtest/desk.py", "backtest/view.py", "backtest/stats.py", "backtest/recheck.py",
        "backtest/rules.py", "bot/watch.py", "risk/wall.py")
COLUMNS = ["rule", "number", "coin", "bought", "sold", "bought_at", "sold_at", "result_r", "result_usd", "why_sold"]


def code_hash(root) -> str:
    h = hashlib.sha256()
    for f in CODE:
        h.update((Path(root) / f).read_bytes())
    return h.hexdigest()[:16]


def make_plan(root, names, start_t, final_t, look_every=100) -> dict:
    """Written once. Refuses to replace an existing plan."""
    root = Path(root)
    path = root / "reports" / PLAN
    if path.exists():
        raise RuntimeError("the watch already has a plan, and it cannot be changed")
    rules = {}
    for n in names:
        done = json.loads((root / "reports" / "results" / f"{n}.json").read_text())
        rule = R.load(root / "strategies" / f"{n}.py")
        if rule.hash != done["rule_hash"]:
            raise RuntimeError(f"{n} changed after its test")
        rules[n] = {"settings": done["settings"], "rule_hash": rule.hash, "line": rule.LINE}
    tried = [float(r["daily_sharpe"]) for r in F.rows(root / "reports" / "trials.csv") if r["status"] == "TRIED"]
    plan = {"start_t": start_t, "start": F.when(start_t), "final_t": final_t, "final": F.when(final_t),
            "look_every_trades": look_every, "account": asdict(load_settings(root)), "rules": rules,
            "tries_counted": len(tried), "tried_daily_sharpes": tried, "code_hash": code_hash(root)}
    F.write_json(path, plan)
    return plan


def judge(closed, curve, s, plan, series, rule, p, now_ms) -> list[dict]:
    """The answer at every look so far. The first PASS or STOP is final."""
    looks, step = [], plan["look_every_trades"]
    marks = [(n, closed[n - 1]["exit_t"], False) for n in range(step, len(closed) + 1, step)
             if closed[n - 1]["exit_t"] < plan["final_t"]]
    if now_ms >= plan["final_t"]:
        marks.append((sum(t["exit_t"] < plan["final_t"] for t in closed), plan["final_t"], True))
    for n, t, last in marks:
        trades, part = closed[:n], [x for x in curve if x[0] <= t]
        m = summary(trades, part, s.paper_money)
        dsr = deflated_sharpe(daily_returns(part, s.paper_money), plan["tried_daily_sharpes"])
        wrong = recheck(series, rule, p, s, plan["start_t"], part[-1][0] + 1, None) if part else []
        if m["return_pct"] > 0 and n >= s.min_trades and m["t_stat"] > s.min_t and dsr > s.min_dsr and not wrong:
            answer = "PASS"
        elif last or m["return_pct"] <= 0 or m["t_stat"] <= 0 or wrong:
            answer = "STOP"
        else:
            answer = "KEEP WATCHING"
        looks.append({"trades": n, "date": F.when(t), "answer": answer, "return_pct": m["return_pct"],
                      "t_stat": m["t_stat"], "deflated_sharpe": dsr, "problems": wrong})
        if answer != "KEEP WATCHING":
            break
    return looks


def _row(name, n, t):
    return {"rule": name, "number": str(n), "coin": t["coin"], "bought": F.when(t["entry_t"]),
            "sold": F.when(t["exit_t"]), "bought_at": f"{t['entry']:.2f}", "sold_at": f"{t['exit']:.2f}",
            "result_r": f"{t['r']:.3f}", "result_usd": f"{t['pnl']:.3f}", "why_sold": t["reason"]}


def update(root, now_ms=None) -> dict | None:
    """Works the watch out from its first candle. Returns None when there is no plan."""
    root, now_ms = Path(root), now_ms or int(time.time() * 1000)
    reports = root / "reports"
    if not (reports / PLAN).exists():
        return None
    plan = json.loads((reports / PLAN).read_text())
    s = Settings(**(plan["account"] | {"markets": tuple(plan["account"]["markets"])}))
    problems, found, new = [], {}, []
    if code_hash(root) != plan["code_hash"]:
        problems.append("the watch's own code changed after it began, so its answer can't be trusted as it stands")
    series = {c: store.load(root, c, unseen=True) for c in s.markets}
    newest = min(x.candles[-1].t for x in series.values())
    old = F.rows(reports / TRADES)
    for name, r in plan["rules"].items():
        rule, p = R.load(root / "strategies" / f"{name}.py"), r["settings"]
        if rule.hash != r["rule_hash"]:
            problems.append(f"{name}: the rule file changed after the watch began, so it is not counted")
            continue
        trades, curve = simulate(series, [(rule, p)], s, Wall(s), plan["start_t"], newest + 1)
        closed = [t for t in trades if t["reason"] != "end of test"]
        rows = [_row(name, i, t) for i, t in enumerate(closed, 1)]
        before = [x for x in old if x["rule"] == name]
        if before != rows[:len(before)]:
            problems.append(f"{name}: trades recorded earlier no longer come out the same")
        else:
            new += rows[len(before):]
        looks = judge(closed, curve, s, plan, series, rule, p, now_ms)
        found[name] = {"closed": len(closed), "open": len(trades) - len(closed), "looks": looks,
                       "now": summary(closed, curve, s.paper_money)}
    if new:
        F.add(reports / TRADES, COLUMNS, new)
    candles = sum(1 for c in next(iter(series.values())).candles if c.t >= plan["start_t"])
    out = {"plan": plan, "rules": found, "problems": problems, "candles": candles, "newest": newest}
    (reports / REPORT).write_text(text(out, s, now_ms))
    return out


def text(out, s, now_ms) -> str:
    plan, step = out["plan"], out["plan"]["look_every_trades"]
    lines = ["# Watching three rules on new prices", "", f"**Last updated: {F.when(now_ms)} UTC**", "",
             "This page is rewritten every night. If the date above is more than 2 days old, the watch has",
             "stopped: open **Actions**, then **Night shift**, and press **Run workflow**. If GitHub shows",
             "**Enable workflow**, press that first. No prices are lost.", "",
             f"No trades are placed. Each rule is followed as if it had its own ${s.paper_money:,.0f} from {plan['start']} UTC.",
             f"4-hour candles so far: {out['candles']}.", ""]
    if out["problems"]:
        lines += ["## Problems", ""] + [f"- {x}" for x in out["problems"]] + [""]
    for name, r in out["rules"].items():
        m, looks = r["now"], r["looks"]
        final = looks[-1] if looks and looks[-1]["answer"] != "KEEP WATCHING" else None
        lines += [f"## {name}", "", plan["rules"][name]["line"], ""]
        if final:
            lines.append(f"- **Answer: {final['answer']}** on {final['date']}, after {final['trades']} trades")
        else:
            lines.append(f"- **Answer: not yet.** Next look at {(len(looks) + 1) * step} finished trades")
        lines += [f"- Finished trades: {r['closed']}, and {r['open']} open",
                  f"- Result so far, after costs: {m['return_pct']:+.2f}%",
                  f"- t-stat so far: {m['t_stat']:.2f} (needs above {s.min_t:g} at a look)", ""]
        for x in looks:
            lines.append(f"- Look at {x['trades']} trades: {x['answer']}, {x['return_pct']:+.1f}%, t-stat "
                         f"{x['t_stat']:.2f}, deflated Sharpe {x['deflated_sharpe']:.2f}")
        if looks:
            lines.append("")
    lines += ["Figures between looks are for interest only and decide nothing. A PASS doesn't start any trade.",
              "The terms are in `watch-plan.md`.", ""]
    return "\n".join(lines)


def main(root) -> int:
    out = update(root)
    print("No watch is set up" if out is None else (Path(root) / "reports" / REPORT).read_text())
    return 1 if out and out["problems"] else 0


if __name__ == "__main__":
    sys.exit(main(Path(__file__).resolve().parents[1]))
