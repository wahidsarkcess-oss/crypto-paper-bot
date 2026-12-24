"""How often does pure luck pass the tests? And can a real edge pass at all?

    python3 -m tests.luck MARKETS [TREND] [FIRST_SEED]

Each market is nine years of made-up prices. With TREND 0 there is nothing to find, so
every pass is a false alarm.
"""
import shutil
import sys
from collections import Counter
from concurrent.futures import ProcessPoolExecutor

from backtest import rules as R
from backtest.backtest import test_rule as run_test
from tests.fake import project

CANDLES = 20_496


def one(job):
    seed, trend = job
    root = project(CANDLES, seed, trend)
    try:
        out = []
        for n in R.names(root):
            r = run_test(root, n)
            out.append((n, r["status"], r["unseen"]["trades"] if "unseen" in r else None, r["reason"]))
        return out
    finally:
        shutil.rmtree(root)


if __name__ == "__main__":
    markets = int(sys.argv[1])
    trend = float(sys.argv[2]) if len(sys.argv) > 2 else 0.0
    first = int(sys.argv[3]) if len(sys.argv) > 3 else 1000
    with ProcessPoolExecutor() as pool:
        runs = [x for r in pool.map(one, [(first + i, trend) for i in range(markets)]) for x in r]
    opened = [x for x in runs if x[2] is not None]
    print(f"trend {trend}: {markets} markets, {len(runs)} rule tests, {len(opened)} reached the unseen prices, "
          f"{sum(x[1] == 'PASSED' for x in runs)} passed")
    print("  passed:", dict(Counter(x[0] for x in runs if x[1] == "PASSED")))
    print("  trades on unseen prices:", {n: sorted(x[2] for x in opened if x[0] == n)[:3] + ["..."] +
                                         sorted(x[2] for x in opened if x[0] == n)[-3:] for n in {x[0] for x in opened}})
    print("  recheck problems:", sum("future" in x[3] or "second run" in x[3] or "add up" in x[3] for x in runs))
