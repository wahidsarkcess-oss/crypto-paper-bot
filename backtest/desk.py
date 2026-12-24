"""The paper account. The backtest and the live paper bot both use this same code.

For each closed candle: fill what was waiting, check stops, then ask the rules.
A decision is always filled at a later price than the one that caused it.
"""
from dataclasses import asdict, dataclass

from backtest.view import STEP, WARMUP, View
from risk.wall import Account, Order

DAY = 24 * 3600 * 1000


@dataclass
class Position:
    rule: str
    coin: str
    qty: float
    entry: float
    stop: float
    target: float | None
    entry_t: int
    planned_loss: float
    paid: float                 # cash that left the account, fee included
    costs: float                # fees and slippage so far


class Desk:
    def __init__(self, settings, wall, testing=False, on_fill=None, on_block=None):
        self.s, self.wall, self.testing = settings, wall, testing
        self.on_fill = on_fill or (lambda **k: None)
        self.on_block = on_block or (lambda **k: None)
        self.cash = settings.paper_money
        self.positions: list[Position] = []
        self.pending: list[dict] = []
        self.closed: list[dict] = []
        self.marks: dict[str, float] = {}
        self.day = None
        self.day_start = self.peak = settings.paper_money
        self.stop_flag = False
        self.limits_approved = True
        self.worst_test_drawdown = None

    # -------------------------------------------------------------- account
    def equity(self) -> float:
        return self.cash + sum(p.qty * self.marks.get(p.coin, p.entry) for p in self.positions)

    def mark(self, t, prices):
        day = t // DAY
        if self.day is None or day > self.day:
            self.day, self.day_start = day, self.equity()
        self.marks.update(prices)
        self.peak = max(self.peak, self.equity())

    def account(self) -> Account:
        return Account(
            equity=self.equity(), cash=self.cash,
            open_trades=tuple((p.rule, p.coin) for p in self.positions),
            day_start_equity=self.day_start, peak_equity=self.peak,
            worst_test_drawdown=self.worst_test_drawdown, stop_flag=self.stop_flag,
            limits_approved=self.limits_approved, testing=self.testing)

    # ---------------------------------------------------------------- fills
    def _sell(self, p, t, price, reason):
        got = price * (1 - self.s.slippage)
        fee, slip = p.qty * got * self.s.fee, p.qty * (price - got)
        cash_in = p.qty * got - fee
        self.cash += cash_in
        self.positions.remove(p)
        pnl = cash_in - p.paid
        self.closed.append({
            "rule": p.rule, "coin": p.coin, "entry_t": p.entry_t, "exit_t": t, "qty": p.qty,
            "entry": p.entry, "exit": got, "stop": p.stop, "pnl": pnl,
            "r": pnl / p.planned_loss, "costs": p.costs + fee + slip, "reason": reason})
        self.on_fill(t=t, side="SELL", coin=p.coin, rule=p.rule, price=got, qty=p.qty,
                     fee=fee, slippage=slip, reason=reason)

    def _buy(self, o, t, price):
        fill = price * (1 + self.s.slippage)
        d = self.wall.review(Order(o["rule"], o["coin"], fill, o["stop"]), self.account())
        self.on_block(t=t, rule=o["rule"], coin=o["coin"], ok=d.ok, reason=d.reason, qty=d.qty)
        if not d.ok:
            return
        fee, slip = d.qty * fill * self.s.fee, d.qty * (fill - price)
        paid = d.qty * fill + fee
        self.cash -= paid
        target = fill + o["target_r"] * (fill - o["stop"]) if o["target_r"] else None
        self.positions.append(Position(o["rule"], o["coin"], d.qty, fill, o["stop"], target,
                                       t, d.planned_loss, paid, fee + slip))
        self.on_fill(t=t, side="BUY", coin=o["coin"], rule=o["rule"], price=fill, qty=d.qty,
                     fee=fee, slippage=slip, reason=o["reason"])

    def fill_pending(self, t, prices):
        """Carry out waiting orders at these prices. Sells go first."""
        self.mark(t, prices)
        waiting, self.pending = self.pending, []
        for o in sorted(waiting, key=lambda x: x["side"] != "SELL"):
            if o["coin"] not in prices:
                self.pending.append(o)
            elif o["side"] == "SELL":
                for p in [p for p in self.positions if (p.rule, p.coin) == (o["rule"], o["coin"])]:
                    self._sell(p, t, prices[o["coin"]], o["reason"])
            else:
                self._buy(o, t, prices[o["coin"]])

    def manage(self, candles):
        """Stops first, then targets, from the candle's own low and high."""
        for p in list(self.positions):
            c = candles.get(p.coin)
            if c is None:
                continue
            if c.o <= p.stop:
                self._sell(p, c.t, c.o, "stop (price jumped past it)")
            elif c.l <= p.stop:
                self._sell(p, c.t, p.stop, "stop")
            elif p.target and c.h >= p.target:
                self._sell(p, c.t, p.target, "target")
        if candles:
            t = max(c.t for c in candles.values())
            self.mark(t, {k: c.c for k, c in candles.items()})

    def decide(self, places, rules, entries=True):
        """Ask each rule. places = {coin: (series, i)}, rules = [(module, settings), ...]"""
        for module, p in rules:
            for coin, (series, i) in places.items():
                if i < WARMUP:
                    continue
                v, name = View(series, i), module.NAME
                held = any((x.rule, x.coin) == (name, coin) for x in self.positions)
                if held:
                    if module.leave(v, p):
                        self.pending.append({"side": "SELL", "rule": name, "coin": coin,
                                             "reason": "rule says leave"})
                elif entries:
                    stop = module.enter(v, p)
                    if stop is not None:
                        self.pending.append({"side": "BUY", "rule": name, "coin": coin,
                                             "stop": float(stop), "target_r": module.TARGET_R,
                                             "reason": module.LINE})

    def close_all(self, t, prices, reason):
        self.pending = []
        self.mark(t, prices)
        for p in list(self.positions):
            self._sell(p, t, prices.get(p.coin, self.marks.get(p.coin, p.entry)), reason)

    # ---------------------------------------------------------------- state
    KEEP = ("cash", "pending", "marks", "day", "day_start", "peak")

    def save(self) -> dict:
        return {k: getattr(self, k) for k in self.KEEP} | {"positions": [asdict(p) for p in self.positions]}

    def restore(self, d):
        for k in self.KEEP:
            setattr(self, k, d[k])
        self.positions = [Position(**p) for p in d["positions"]]


def simulate(series_by_coin, rules, settings, wall, start_t, end_t):
    """Run rules over [start_t, end_t). Earlier candles only warm up the indicators."""
    desk = Desk(settings, wall, testing=True)
    times = sorted({c.t for s in series_by_coin.values() for c in s.candles if start_t <= c.t < end_t})
    curve = []
    for t in times:
        places = {k: (s, s.index[t]) for k, s in series_by_coin.items() if t in s.index}
        now = {k: s.candles[i] for k, (s, i) in places.items()}
        desk.fill_pending(t, {k: c.o for k, c in now.items()})
        desk.manage(now)
        curve.append((t, desk.equity()))
        desk.decide(places, rules)
    if times:
        last = times[-1]
        desk.close_all(last + STEP, dict(desk.marks), "end of test")
        curve.append((last + STEP - 1, desk.equity()))
    return desk.closed, curve
