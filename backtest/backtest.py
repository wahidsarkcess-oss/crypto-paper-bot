"""The strict test. Plain Python, no AI.

    python3 -m backtest.backtest            test every rule not tested yet
    python3 -m backtest.backtest trend      test one rule

A rule's settings are chosen on the first 70% of the prices. It then gets one run on the
unseen 30%. That run is written down before it starts, so it can never be repeated.
"""
import json
import sys
import time
from pathlib import Path

from backtest import files as F
from backtest import rules as R
from backtest.desk import simulate
from backtest.recheck import recheck
from backtest.stats import deflated_sharpe, daily_returns, summary
from data import store
from risk.settings import load as load_settings
from risk.wall import Wall

MIN_TUNING_TRADES = 30


def _run(series, rule, p, s, start, end):
    trades, curve = simulate(series, [(rule, p)], s, Wall(s), start, end)
    return trades, curve, summary(trades, curve, s.paper_money)


def opened(root) -> set:
    return {r["rule"] for r in F.rows(Path(root) / "reports" / "unseen_opened.csv")}


def _row(root, rule, p, s, part, m, dsr, status, reason, now_ms, n):
    return {"trial_id": n, "date": F.when(now_ms), "market": "+".join(s.markets), "timeframe": s.timeframe,
            "idea": rule.SETUP, "rule_file": f"strategies/{rule.NAME}.py", "rule_in_one_line": rule.LINE,
            "settings_tried": json.dumps(p), "data_part": part, "trades": m["trades"],
            "t_stat": f"{m['t_stat']:.3f}", "deflated_sharpe": "" if dsr is None else f"{dsr:.4f}",
            "return_after_costs_pct": f"{m['return_pct']:.3f}", "daily_sharpe": f"{m['daily_sharpe']:.6f}",
            "rule_hash": rule.hash, "status": status, "reason": reason}


def test_rule(root, name, now_ms=None) -> dict:
    """Returns {"status": "PASSED" or "KILLED", "reason": ..., ...} and logs everything."""
    root, now_ms = Path(root), now_ms or int(time.time() * 1000)
    reports, s = root / "reports", load_settings(root)
    if name in opened(root):
        raise RuntimeError(f"{name} has already had its one run on the unseen prices")
    log = reports / "trials.csv"

    def add(row):
        F.add(log, F.TRIALS, [row])

    def killed(reason, **more):
        return {"rule": name, "status": "KILLED", "reason": reason, **more}

    try:
        rule = R.load(root / "strategies" / f"{name}.py")
    except (R.BadRule, SyntaxError) as e:
        add(dict.fromkeys(F.TRIALS, "") | {"rule_hash": R.file_hash(root, name),
            "trial_id": len(F.rows(log)) + 1, "date": F.when(now_ms), "status": "REFUSED",
            "rule_file": f"strategies/{name}.py", "reason": str(e)})
        return killed(str(e))

    split = store.split_time(root)
    if split is None:
        raise store.DataError("no saved prices yet")

    # 1. Choose settings on the first 70% only. Every try is written down.
    series = {c: store.load(root, c) for c in s.markets}
    best = None
    for p in R.choices(rule.GRID):
        _, _, m = _run(series, rule, p, s, 0, split)
        add(_row(root, rule, p, s, "first 70%", m, None, "TRIED", "", now_ms, len(F.rows(log)) + 1))
        if m["trades"] >= MIN_TUNING_TRADES and (best is None or m["t_stat"] > best[1]["t_stat"]):
            best = (p, m)
    if best is None or best[1]["return_pct"] <= 0:
        why = "too few trades on the first 70%" if best is None else "loses money after costs on the first 70%"
        p, m = best or ({}, summary([], [], s.paper_money))
        add(_row(root, rule, p, s, "first 70%", m, None, "KILLED", why + "; unseen prices not opened",
                 now_ms, len(F.rows(log)) + 1))
        return killed(why, tuning=m, settings=p)

    # 2. The one run on the unseen 30%.
    p, tuning = best
    F.add(reports / "unseen_opened.csv", F.OPENED, [
        {"rule": name, "date": F.when(now_ms), "rule_hash": rule.hash, "settings": json.dumps(p)}])
    series = {c: store.load(root, c, unseen=True) for c in s.markets}
    end = max(x.candles[-1].t for x in series.values()) + 1
    trades, curve, m = _run(series, rule, p, s, split, end)
    tried = [float(r["daily_sharpe"]) for r in F.rows(log) if r["status"] == "TRIED"]
    planned = _planned(root, name)
    dsr = deflated_sharpe(daily_returns(curve, s.paper_money), tried, planned)
    problems = recheck(series, rule, p, s, split, end, trades)

    fails = [text for bad, text in (
        (m["return_pct"] <= 0, "loses money on unseen prices"),
        (m["trades"] < s.min_trades, f"only {m['trades']} trades, needs {s.min_trades}"),
        (m["t_stat"] <= s.min_t, f"t-stat {m['t_stat']:.2f}, needs above {s.min_t:g}"),
        (dsr <= s.min_dsr, f"deflated Sharpe {dsr:.2f}, needs above {s.min_dsr:g}"),
    ) if bad] + problems
    status = "KILLED" if fails else "PASSED"
    reason = "; ".join(fails) or "passed every gate, waiting for the Skeptic and the owner"
    add(_row(root, rule, p, s, "unseen 30%", m, dsr, status, reason, now_ms, len(F.rows(log)) + 1))

    top = sorted((t["pnl"] for t in trades), reverse=True)
    result = {
        "rule": name, "line": rule.LINE, "status": status, "reason": reason, "settings": p,
        "rule_hash": rule.hash, "tries_counted": len(tried) + planned, "deflated_sharpe": dsr,
        "tuning": tuning, "unseen": m, "recheck_problems": problems,
        "profit_by_coin": {c: round(sum(t["pnl"] for t in trades if t["coin"] == c), 2) for c in s.markets},
        "profit_without_best_5_trades": round(sum(top[5:]), 2), "trades": trades}
    F.write_json(reports / "results" / f"{name}.json", result)
    if not fails:
        F.add(reports / "winners.csv", F.WINNERS, [{
            "rule": name, "date": F.when(now_ms), "rule_hash": rule.hash, "settings": json.dumps(p),
            "trades": m["trades"], "t_stat": f"{m['t_stat']:.3f}", "deflated_sharpe": f"{dsr:.4f}",
            "return_after_costs_pct": f"{m['return_pct']:.3f}",
            "worst_drop": f"{max(m['worst_drop'], tuning['worst_drop']):.6f}",
            "mean_r": f"{m['mean_r']:.4f}", "sd_r": f"{m['sd_r']:.4f}",
            "trades_per_day": f"{m['trades'] / max(m['days'], 1):.4f}",
            "cost_per_trade_pct": f"{m['cost_per_trade_pct']:.4f}"}])
    return result


def _planned(root, name) -> int:
    """Settings of the other rules still waiting for their test."""
    n = 0
    for other in untested(root):
        if other != name:
            try:
                n += len(R.choices(R.load(Path(root) / "strategies" / f"{other}.py").GRID))
            except (R.BadRule, SyntaxError):
                pass
    return n


def untested(root) -> list[str]:
    """A refused rule file gets another chance once it has been corrected."""
    log = F.rows(Path(root) / "reports" / "trials.csv")
    done = opened(root) | {Path(r["rule_file"]).stem for r in log if r["status"] in ("KILLED", "PASSED")}
    refused = {(Path(r["rule_file"]).stem, r["rule_hash"]) for r in log if r["status"] == "REFUSED"}
    return [n for n in R.names(root) if n not in done and (n, R.file_hash(root, n)) not in refused]


def main(root, names=None):
    for name in names or untested(root):
        r = test_rule(root, name)
        print(f"{name}: {r['status']} - {r['reason']}")


if __name__ == "__main__":
    main(Path(__file__).resolve().parents[1], sys.argv[1:])
