"""Tries to catch a wrong backtest. Plain code, run after every final test.

1. Runs the whole test again and expects the same trades.
2. Hides the future from the rule at many moments and expects the same decisions.
3. Works out every trade's profit again from the raw candles.
"""
import random

from backtest.desk import simulate
from backtest.view import STEP, WARMUP, View
from risk.wall import Wall

SAMPLES = 60


def recheck(series, rule, p, settings, start_t, end_t, trades=None) -> list[str]:
    """Pass the trades of a finished test, or None to check a fresh run of the same dates."""
    problems = []
    again, _ = simulate(series, [(rule, p)], settings, Wall(settings), start_t, end_t)
    if trades is None:
        trades = again
    if again != trades:
        problems.append("a second run gave different trades")

    rng = random.Random(7)
    for coin, s in series.items():
        inside = [i for i, c in enumerate(s.candles) if i >= WARMUP and start_t <= c.t < end_t]
        entries = [s.index[t["entry_t"]] - 1 for t in trades if t["coin"] == coin and t["entry_t"] in s.index]
        places = rng.sample(inside, min(SAMPLES, len(inside))) + rng.sample(entries, min(SAMPLES, len(entries)))
        for i in places:
            if i < WARMUP:
                continue
            full, blind = View(s, i), View(s.cut(i), i)
            if rule.enter(full, p) != rule.enter(blind, p) or rule.leave(full, p) != rule.leave(blind, p):
                problems.append(f"{coin}: the rule changed its mind when the future was hidden")
                break

    fee, slip = settings.fee, settings.slippage
    for t in trades:
        s = series[t["coin"]]
        a = s.candles[s.index[t["entry_t"]]]
        if abs(t["entry"] - a.o * (1 + slip)) > 1e-9 * a.o:
            problems.append("a buy was not filled at the next candle's opening price")
            break
        if t["exit_t"] in s.index:
            b, raw = s.candles[s.index[t["exit_t"]]], t["exit"] / (1 - slip)
            if not b.l * (1 - 1e-9) <= raw <= b.h * (1 + 1e-9):
                problems.append("a sale used a price the market never reached")
                break
        if t["exit_t"] < t["entry_t"]:
            problems.append("a trade closed before it opened")
            break
        pnl = t["qty"] * (t["exit"] * (1 - fee) - t["entry"] * (1 + fee))
        if abs(pnl - t["pnl"]) > 1e-6:
            problems.append("a trade's profit does not add up after costs")
            break
        if t["qty"] * t["entry"] > settings.paper_money * 50:
            problems.append("a trade was far bigger than the account")
            break
    return problems
