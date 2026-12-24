"""The arithmetic behind the gates. Nothing here knows about any rule."""
import math
from statistics import NormalDist, fmean, stdev

DAY = 24 * 3600 * 1000
N = NormalDist()
EULER = 0.5772156649015329


def t_stat(xs) -> float:
    if len(xs) < 2:
        return 0.0
    sd = stdev(xs)
    return fmean(xs) / sd * math.sqrt(len(xs)) if sd > 1e-15 else 0.0


def daily_returns(curve, start_equity) -> list[float]:
    """One return per calendar day, from the last value of each day."""
    last = {}
    for t, value in curve:
        last[t // DAY] = value
    out, prev = [], start_equity
    for d in sorted(last):
        out.append(last[d] / prev - 1)
        prev = last[d]
    return out


def sharpe(xs) -> float:
    """Average over spread, per day (not per year)."""
    if len(xs) < 2:
        return 0.0
    sd = stdev(xs)
    return fmean(xs) / sd if sd > 1e-15 else 0.0


def worst_drop(curve, start_equity) -> float:
    peak, worst = start_equity, 0.0
    for _, v in curve:
        peak = max(peak, v)
        worst = max(worst, 1 - v / peak)
    return worst


def deflated_sharpe(xs, tried_sharpes, planned=0) -> float:
    """Chance the result is better than the best of that many lucky tries.

    Bailey and Lopez de Prado, "The Deflated Sharpe Ratio" (2014). The spread between
    tries is never taken as smaller than pure chance would give. `planned` counts settings
    of other rules that are waiting for their test, so the order of a batch cannot matter.
    """
    n = len(xs)
    if n < 30:
        return 0.0
    mean, sd = fmean(xs), stdev(xs)
    if sd <= 1e-15:
        return 0.0
    skew = fmean([((x - mean) / sd) ** 3 for x in xs])
    kurt = fmean([((x - mean) / sd) ** 4 for x in xs])
    sr, tries = mean / sd, len(tried_sharpes) + planned
    bar = 0.0
    if tries > 1:
        spread = math.sqrt(max(stdev(tried_sharpes) ** 2 if len(tried_sharpes) > 1 else 0, 1 / n))
        bar = spread * ((1 - EULER) * N.inv_cdf(1 - 1 / tries) + EULER * N.inv_cdf(1 - 1 / (tries * math.e)))
    under = 1 - skew * sr + (kurt - 1) / 4 * sr * sr
    return N.cdf((sr - bar) * math.sqrt(n - 1) / math.sqrt(under)) if under > 0 else 0.0


def summary(trades, curve, start_equity) -> dict:
    days, rs = daily_returns(curve, start_equity), [t["r"] for t in trades]
    end = curve[-1][1] if curve else start_equity
    return {
        "trades": len(trades),
        # the lower of two answers: per trade, and per day. The daily one stops Bitcoin and
        # Ethereum moving together from counting as two separate proofs.
        "t_stat": min(t_stat(rs), t_stat(days)),
        "t_by_trade": t_stat(rs), "t_by_day": t_stat(days),
        "return_pct": (end / start_equity - 1) * 100,
        "daily_sharpe": sharpe(days),
        "worst_drop": worst_drop(curve, start_equity),
        "win_rate": sum(r > 0 for r in rs) / len(rs) if rs else 0.0,
        "mean_r": fmean(rs) if rs else 0.0,
        "sd_r": stdev(rs) if len(rs) > 1 else 0.0,
        "days": len(days),
        "costs": sum(t["costs"] for t in trades),
        "cost_per_trade_pct": (100 * sum(t["costs"] for t in trades)
                               / sum(t["qty"] * t["entry"] for t in trades)) if trades else 0.0,
    }
