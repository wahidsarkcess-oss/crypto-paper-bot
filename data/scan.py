"""The free part of the Scanner: looks at today's market for four kinds of setup.

It writes down what it sees, never how it turned out, so nothing leaks from the unseen
prices into a rule. An idea already in reports/ideas.csv is not added twice.
"""
from pathlib import Path
from statistics import fmean, stdev

from backtest import files as F
from backtest.view import WARMUP, View


def look(series) -> list[tuple]:
    """[(setup, reason, has_proof)] for the newest candle."""
    i = len(series.candles) - 1
    if i < WARMUP:
        return [("any", "not enough candles", False)]
    v, out = View(series, i), []
    closes = [v.close(k) for k in range(50)]
    sd = stdev(closes)
    far = (v.close() - fmean(closes)) / sd if sd else 0.0
    if abs(far) >= 2:
        out.append(("mispricing", f"price is {far:+.1f} spreads from its 50-candle average", True))
    moves = [v.close(k) / v.close(k + 1) - 1 for k in range(180)]
    usual, ran = stdev(moves) * 30 ** 0.5, v.close() / v.close(30) - 1
    if usual and abs(ran) >= 1.5 * usual:
        out.append(("momentum", f"moved {ran:+.1%} in 5 days, usual size is {usual:.1%}", True))
    if v.close() > v.highest(20, 1):
        out.append(("breakout", f"closed at {v.close():.2f}, above its 20-candle high of {v.highest(20, 1):.2f}", True))
    if v.funding() is None:
        out.append(("funding flip", "no funding figure from the last day", False))
    else:
        j = series.funding_place(i)
        rates = [r for _, r in series.funding[max(0, j - 17):j + 1]]
        if len(rates) == 18:
            old, new = fmean(rates[:9]), fmean(rates[9:])
            if old * new < 0:
                out.append(("funding flip", f"average funding went from {old:+.5%} to {new:+.5%} in 3 days", True))
    return out


def scan(root, series_by_coin, now_ms, timeframe="4h") -> list[dict]:
    path = Path(root) / "reports" / "ideas.csv"
    known = {(r["market"], r["timeframe"], r["setup"], r["status"] == "NO PROOF") for r in F.rows(path)}
    new = []
    for coin, s in series_by_coin.items():
        for setup, reason, proof in look(s):
            if (coin, timeframe, setup, False) in known or (coin, timeframe, setup, not proof) in known:
                continue
            new.append({"date": F.when(now_ms), "market": coin, "timeframe": timeframe, "setup": setup,
                        "reason": reason, "data_file": f"{coin} candle of {F.when(s.candles[-1].t)}",
                        "status": "NEW" if proof else "NO PROOF"})
    if new:
        F.add(path, F.IDEAS, new)
    return new
