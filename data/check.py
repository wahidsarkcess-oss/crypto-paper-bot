"""Downloads the real prices and reports whether they look right. Runs no rule.

    python3 -m data.check

Writes reports/data_check.md. Meant for before the first strict test, because each rule
gets only one run on the unseen prices.
"""
import sys
import time
from pathlib import Path

from backtest import files as F
from backtest.view import STEP
from data import fetch, store
from risk.settings import load


def report(root, notes, now_ms) -> str:
    s = load(root)
    out = [f"# Price check, {F.when(now_ms)} UTC", "", "No rule was run.", "",
           f"First 70% ends {F.when(store.split_time(root))}. Later prices are the unseen part.", ""]
    for coin in s.markets:
        x = store.load(root, coin, unseen=True)
        cs, holes = x.candles, []
        for a, b in zip(cs, cs[1:]):
            if b.t - a.t > STEP:
                holes.append(f"{F.when(a.t + STEP)} ({(b.t - a.t) // STEP - 1})")
        jump = max(((abs(b.o / a.c - 1), b.t) for a, b in zip(cs, cs[1:])), default=(0, 0))
        move = max(((abs(c.c / c.o - 1), c.t) for c in cs), default=(0, 0))
        fund = x.funding
        late = max((b[0] - a[0] for a, b in zip(fund, fund[1:])), default=0) / 3_600_000
        out += [f"## {coin}", "",
                f"- Candles: {len(cs)}, from {F.when(cs[0].t)} to {F.when(cs[-1].t)}",
                f"- Missing: {', '.join(holes) or 'none'}",
                f"- Candles with no trading: {sum(c.v == 0 for c in cs)}",
                f"- Biggest move in a candle: {move[0]:.1%} on {F.when(move[1])}",
                f"- Biggest jump between candles: {jump[0]:.1%} on {F.when(jump[1])}",
                f"- First and last close: {cs[0].c:.2f}, {cs[-1].c:.2f}",
                (f"- Funding figures: {len(fund)}, from {F.when(fund[0][0])} to {F.when(fund[-1][0])}, "
                 f"longest gap {late:.0f} hours, from {min(r for _, r in fund):+.4%} to {max(r for _, r in fund):+.4%}")
                if fund else "- Funding figures: none", ""]
    return "\n".join(out + ["## Notes", ""] + [f"- {n}" for n in notes]) + "\n"


def main(root) -> int:
    now, path = int(time.time() * 1000), Path(root) / "reports" / "data_check.md"
    try:
        s = load(root)
        text, code = report(root, fetch.download(root, s.markets, s.unseen_share, now), now), 0
    except Exception as e:
        text, code = f"# Price check, {F.when(now)} UTC\n\nFAILED: {type(e).__name__}: {e}\n", 1
    path.write_text(text)
    print(text)
    return code


if __name__ == "__main__":
    sys.exit(main(Path(__file__).resolve().parents[1]))
