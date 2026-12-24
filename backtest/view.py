"""What a rule is allowed to see: closed candles up to now, and nothing later."""
from bisect import bisect_right
from typing import NamedTuple

STEP = 4 * 3600 * 1000           # one 4-hour candle, in milliseconds
FUNDING_MAX_AGE = 24 * 3600 * 1000
WARMUP = 200                     # candles needed before a rule may act


class Candle(NamedTuple):
    t: int                       # opening time, ms, UTC
    o: float
    h: float
    l: float
    c: float
    v: float


class Series:
    """One coin's candles and funding, with indicators worked out once and kept.

    Every indicator at place i uses candles 0..i only.
    """

    def __init__(self, coin, candles, funding=()):
        self.coin, self.candles = coin, list(candles)
        self.funding = sorted(funding)            # (time ms, rate)
        self._times = [x[0] for x in self.funding]
        self._memo = {}
        self.index = {c.t: i for i, c in enumerate(self.candles)}

    def cut(self, i):
        """A copy that ends at candle i, as if the future did not exist."""
        end = self.candles[i].t + STEP
        return Series(self.coin, self.candles[:i + 1], [f for f in self.funding if f[0] <= end])

    def get(self, name, n):
        key = (name, n)
        if key not in self._memo:
            if not isinstance(n, int) or not 1 <= n <= WARMUP:
                raise ValueError(f"length must be a whole number from 1 to {WARMUP}")
            self._memo[key] = getattr(self, "_" + name)(n)
        return self._memo[key]

    def _mean(self, xs, n):
        out, total = [], 0.0
        for i, x in enumerate(xs):
            total += x
            if i >= n:
                total -= xs[i - n]
            out.append(total / min(i + 1, n))
        return out

    def _sma(self, n):
        return self._mean([c.c for c in self.candles], n)

    def _avg_volume(self, n):
        return self._mean([c.v for c in self.candles], n)

    def _ema(self, n):
        out, k = [], 2 / (n + 1)
        for c in self.candles:
            out.append(c.c if not out else out[-1] + k * (c.c - out[-1]))
        return out

    def _atr(self, n):
        out, prev = [], None
        for c in self.candles:
            tr = c.h - c.l if prev is None else max(c.h - c.l, abs(c.h - prev), abs(c.l - prev))
            out.append(tr if not out else out[-1] + (tr - out[-1]) / n)
            prev = c.c
        return out

    def _rsi(self, n):
        out, up, down, prev = [], 0.0, 0.0, None
        for c in self.candles:
            move = 0.0 if prev is None else c.c - prev
            up += (max(move, 0) - up) / n
            down += (max(-move, 0) - down) / n
            out.append(50.0 if up + down == 0 else 100 * up / (up + down))
            prev = c.c
        return out

    def _highest(self, n):
        return [max(c.h for c in self.candles[max(0, i - n + 1):i + 1]) for i in range(len(self.candles))]

    def _lowest(self, n):
        return [min(c.l for c in self.candles[max(0, i - n + 1):i + 1]) for i in range(len(self.candles))]

    def funding_place(self, i):
        """Where the newest funding figure known at the close of candle i sits, or None."""
        end = self.candles[i].t + STEP
        j = bisect_right(self._times, end) - 1
        return j if j >= 0 and end - self._times[j] <= FUNDING_MAX_AGE else None


class View:
    """The only thing a rule receives. `ago` counts closed candles back; 0 is the newest."""

    def __init__(self, series, i):
        self._s, self._i = series, i

    def _at(self, ago):
        if not isinstance(ago, int) or ago < 0:
            raise ValueError("a rule cannot look into the future")
        if ago > self._i:
            raise ValueError("not enough history")
        return self._i - ago

    def close(self, ago=0): return self._s.candles[self._at(ago)].c
    def high(self, ago=0): return self._s.candles[self._at(ago)].h
    def low(self, ago=0): return self._s.candles[self._at(ago)].l
    def volume(self, ago=0): return self._s.candles[self._at(ago)].v
    def sma(self, n, ago=0): return self._s.get("sma", n)[self._at(ago)]
    def ema(self, n, ago=0): return self._s.get("ema", n)[self._at(ago)]
    def rsi(self, n, ago=0): return self._s.get("rsi", n)[self._at(ago)]
    def atr(self, n, ago=0): return self._s.get("atr", n)[self._at(ago)]
    def highest(self, n, ago=0): return self._s.get("highest", n)[self._at(ago)]
    def lowest(self, n, ago=0): return self._s.get("lowest", n)[self._at(ago)]
    def avg_volume(self, n, ago=0): return self._s.get("avg_volume", n)[self._at(ago)]

    def funding(self):
        """Newest funding rate, or None when there is none from the last day."""
        j = self._s.funding_place(self._i)
        return None if j is None else self._s.funding[j][1]

    def funding_rank(self, n):
        """Share of the n figures before it that were lower: 0 = lowest. None if unknown."""
        j = self._s.funding_place(self._i)
        if j is None or j < n:
            return None
        now = self._s.funding[j][1]
        return sum(f[1] < now for f in self._s.funding[j - n:j]) / n
