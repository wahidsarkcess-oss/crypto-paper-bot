"""Saves prices so that the newest 30% stays in its own folder.

The dividing date is fixed the first time and never moves, so what was unseen stays unseen
until a rule's one final test.
"""
import csv
import json
import math
from pathlib import Path

from backtest.files import write_json
from backtest.view import STEP, Candle, Series


class DataError(RuntimeError):
    pass


def clean(candles, now_ms=None):
    """Sorted, without repeats or the unfinished candle. Raises on impossible prices."""
    out = {}
    for c in candles:
        c = Candle(int(c[0]), *map(float, c[1:6]))
        if c.t % STEP:
            raise DataError(f"candle time {c.t} is not on a 4-hour mark")
        if not all(map(math.isfinite, c[1:])):
            raise DataError(f"unusable number in the candle at {c.t}")
        if not (0 < c.l <= min(c.o, c.c) and max(c.o, c.c) <= c.h and c.v >= 0):
            raise DataError(f"impossible candle at {c.t}")
        if now_ms is None or c.t + STEP <= now_ms:
            out[c.t] = c
    return [out[t] for t in sorted(out)]


def gaps(candles) -> int:
    return sum((b.t - a.t) // STEP - 1 for a, b in zip(candles, candles[1:]))


def split_time(root):
    f = Path(root) / "reports" / "split.json"
    return json.loads(f.read_text())["split_t"] if f.exists() else None


def make_split(root, candles_by_coin, unseen_share):
    if split_time(root) is None:
        first = min(c[0].t for c in candles_by_coin.values())
        last = max(c[-1].t for c in candles_by_coin.values()) + STEP
        t = first + int((last - first) * (1 - unseen_share)) // STEP * STEP
        write_json(Path(root) / "reports" / "split.json", {"split_t": t, "unseen_share": unseen_share})
    return split_time(root)


def _write(path, header, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "w", newline="") as f:
        w = csv.writer(f, lineterminator="\n")
        w.writerow(header)
        w.writerows(data)


def _read(path, kind):
    if not path.exists():
        return []
    with open(path, newline="") as f:
        return [kind(x) for x in list(csv.reader(f))[1:]]


def save(root, candles_by_coin, funding_by_coin, unseen_share):
    cut, base = make_split(root, candles_by_coin, unseen_share), Path(root) / "data"
    for coin, cs in candles_by_coin.items():
        for folder, keep in ((base, lambda t: t < cut), (base / "holdout", lambda t: t >= cut)):
            _write(folder / f"{coin}_4h.csv", Candle._fields, [c for c in cs if keep(c.t)])
            _write(folder / f"{coin}_funding.csv", ("t", "rate"),
                   [f for f in funding_by_coin.get(coin, []) if keep(f[0])])


def load(root, coin, unseen=False) -> Series:
    """The first 70% only, unless the caller is the final test."""
    base, candles, funding = Path(root) / "data", [], []
    for folder in [base] + ([base / "holdout"] if unseen else []):
        candles += _read(folder / f"{coin}_4h.csv", lambda x: Candle(int(x[0]), *map(float, x[1:])))
        funding += _read(folder / f"{coin}_funding.csv", lambda x: (int(x[0]), float(x[1])))
    if not candles:
        raise DataError(f"no saved prices for {coin}")
    return Series(coin, candles, funding)
