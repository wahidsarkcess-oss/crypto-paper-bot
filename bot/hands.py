"""What the owner's own orders do to the paper account. Plain Python, paper money only.

The runner uses this for every run. With no order ever sent it changes nothing, and the bot
trades exactly as tested. Orders come from bot.orders.

- close: sells one trade now, at the current price with the usual costs.
- sell: moves a trade's stop closer, or sets, changes or removes its target.
- pause and unpause: no new buys. Open trades carry on.
- stop and resume: the STOP switch, as with the buttons in bot/owner.py.

A trade the owner touched is marked "by_owner", because it no longer shows how its rule does.
"""
from backtest.view import STEP, WARMUP, Candle, View
from data.store import DataError

CLOSED = "closed by you"
COINS = {"BTC": "Bitcoin", "ETH": "Ethereum"}
MINUTE = 60_000


def key(rule, coin, entry_t) -> str:
    return f"{rule} {coin} {entry_t}"


def usd(x) -> str:
    return f"${x:,.2f}"


def result(pnl) -> str:
    return f"a {'gain' if pnl >= 0 else 'loss'} of {usd(abs(pnl))}"


def reached(p, c):
    """(price, reason) if this candle took the trade to its stop or target. Same order as the desk."""
    if c.o <= p.stop:
        return c.o, "stop (price jumped past it)"
    if c.l <= p.stop:
        return p.stop, "stop"
    if p.target and c.h >= p.target:
        return p.target, "target"
    return None


class Hands:
    def __init__(self, saved=None, minutes=None):
        saved = saved or {}
        self.paused = saved.get("paused")               # when the owner paused buying, or None
        self.changed = dict(saved.get("changed", {}))   # trade -> when its sell prices were last changed
        self.sat_out = list(saved.get("sat_out", []))   # [[rule, coin], ...] waiting for a new signal
        self.minutes = minutes
        self.stopped_by_owner = False
        self.notes = []

    def save(self) -> dict:
        return {"paused": self.paused, "changed": self.changed, "sat_out": self.sat_out}

    # ------------------------------------------------------------ stops and targets
    def _hit(self, p, c, since):
        """Like reached(), but only with prices from `since` on: a new stop can't be hit by an old low."""
        hit = reached(p, c)
        if not hit or since <= c.t:
            return hit
        try:
            part = [m for m in self.minutes(p.coin, since, c.t + STEP) if since <= m.t < c.t + STEP]
        except DataError:
            part = []
        if part and part[0].t - since <= 2 * MINUTE:
            c = Candle(part[0].t, part[0].o, max(m.h for m in part), min(m.l for m in part), part[-1].c, 0.0)
        else:                                            # only the last price is sure to be newer
            self.notes.append(f"{p.coin}: no minute prices, so only the candle's last price was checked")
            c = Candle(c.t, c.c, c.c, c.c, c.c, 0.0)
        return reached(p, c)

    def manage(self, desk, candles):
        """The desk's own check, except in the candle in which the owner changed a trade."""
        held = []
        for p in list(desk.positions):
            c, since = candles.get(p.coin), self.changed.get(key(p.rule, p.coin, p.entry_t))
            if c is None or since is None or since <= c.t:
                continue
            hit = self._hit(p, c, since) if since < c.t + STEP else None
            if hit:
                desk._sell(p, c.t, *hit)
            else:
                held.append((p, p.stop, p.target))
                p.stop, p.target = 0.0, None             # already checked: the desk skips it
        desk.manage(candles)
        for p, stop, target in held:
            p.stop, p.target = stop, target

    # ------------------------------------------------------------ marking and sitting out
    def sold(self, desk, fill):
        """Called after every sale."""
        t = desk.closed[-1]
        changed = self.changed.pop(key(t["rule"], t["coin"], t["entry_t"]), None)
        if fill["reason"] == CLOSED or (fill["reason"] == "STOP switch" and self.stopped_by_owner):
            t["by_owner"] = "closed"
        elif changed is not None:
            t["by_owner"] = "changed"
            fill["reason"] += ", after you changed its sell prices"
        if "by_owner" in t and fill["reason"] != "STOP switch" and [t["rule"], t["coin"]] not in self.sat_out:
            self.sat_out.append([t["rule"], t["coin"]])

    def sits_out(self, rule, p, coin, series, i) -> bool:
        """After a sale by the owner, the rule may not buy the coin straight back on the same signal.

        It waits until the signal has gone away once. The next one counts as new."""
        tag = [rule.NAME, coin]
        if tag not in self.sat_out:
            return False
        if i >= WARMUP and rule.enter(View(series, i), p) is None:
            self.sat_out.remove(tag)
        return True

    # ------------------------------------------------------------ orders
    def apply(self, desk, order, now_ms, when, live, running) -> tuple[bool, str]:
        """(done, what to tell the owner). `running` holds the candles that are still open."""
        what = order["what"]
        if what == "pause":
            again, self.paused = bool(self.paused), self.paused or when
            return True, ("Buying was already paused." if again else "Buying is paused. Open trades carry on and still sell by themselves.")
        if what == "unpause":
            was, self.paused = self.paused, None
            return True, "The bot may buy again." if was else "Buying wasn't paused."
        if what == "resume":
            self.paused = None
            return True, "The bot is running again. It may buy at its next check."
        if what == "stop":
            return True, "The stop is on. Every trade is sold and nothing new will open."

        name = COINS.get(order["coin"], order["coin"])
        p = next((x for x in desk.positions if (x.rule, x.coin, x.entry_t) == (order["rule"], order["coin"], order["trade"])), None)
        if p is None:
            return False, "That trade is already closed."
        k, price = key(p.rule, p.coin, p.entry_t), live[p.coin]
        c = running.get(p.coin)
        hit = self._hit(p, c, max(p.entry_t, self.changed.get(k, 0))) if c else None
        if hit:                                          # it had already sold itself, so no better price now
            desk._sell(p, now_ms, *hit)
            t = desk.closed[-1]
            return False, f"{name} had already reached its {hit[1].split()[0]}, so it sold there at {usd(t['exit'])}, {result(t['pnl'])}."
        if what == "close":
            desk._sell(p, now_ms, price, CLOSED)
            t = desk.closed[-1]
            return True, f"{name} is sold at {usd(t['exit'])}, {result(t['pnl'])} after costs."

        stop, target = order["stop"], order["target"]    # None = keep; target 0 = no target
        if stop is not None and stop <= p.stop:
            return False, f"The stop can only move up. It's at {usd(p.stop)}, so nothing changed."
        if stop is not None and stop >= price:
            return False, f"{name} is at {usd(price)}, already at or below your stop of {usd(stop)}. Nothing changed."
        if target and target <= price:
            return False, f"{name} is at {usd(price)}, already at or above your target of {usd(target)}. Nothing changed."
        p.stop = p.stop if stop is None else stop
        p.target = p.target if target is None else (target or None)
        self.changed[k] = now_ms
        return True, f"{name} now sells if it falls to {usd(p.stop)}" + (f" or rises to {usd(p.target)}." if p.target else ". It has no target.")
