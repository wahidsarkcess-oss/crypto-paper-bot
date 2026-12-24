"""The Risk Wall. Plain Python, no AI. It alone decides the size of a trade.

Every buy comes here first. The answer is a size, or a block with the reason.
"""
import math
from dataclasses import dataclass

MIN_ORDER_USD = 10.0


@dataclass(frozen=True)
class Order:
    rule: str
    coin: str
    price: float                    # expected fill, slippage already added
    stop: float | None
    requested_qty: float | None = None


@dataclass(frozen=True)
class Account:
    equity: float
    cash: float
    open_trades: tuple              # ((rule, coin), ...)
    day_start_equity: float
    peak_equity: float
    worst_test_drawdown: float | None = None
    stop_flag: bool = False
    limits_approved: bool = True
    testing: bool = False           # True only inside a backtest


@dataclass(frozen=True)
class Decision:
    ok: bool
    reason: str
    qty: float = 0.0
    planned_loss: float = 0.0


def _num(x) -> bool:
    return isinstance(x, (int, float)) and not isinstance(x, bool) and math.isfinite(x)


class Wall:
    def __init__(self, settings):
        self.s = settings

    def drawdown(self, a: Account) -> float:
        return max(0.0, 1 - a.equity / a.peak_equity) if a.peak_equity > 0 else 1.0

    def must_freeze(self, a: Account) -> bool:
        """True when the account has fallen 1.5x further than it ever did in testing."""
        if a.testing or a.worst_test_drawdown is None:
            return False
        return self.drawdown(a) >= self.s.freeze_multiple * a.worst_test_drawdown

    def day_is_stopped(self, a: Account) -> bool:
        return a.equity <= a.day_start_equity * (1 - self.s.daily_loss_stop)

    def loss_per_coin(self, price: float, stop: float) -> float:
        """What one coin loses if the stop is hit, with both fees and slippage."""
        s = self.s
        return price * (1 + s.fee) - stop * (1 - s.slippage) * (1 - s.fee)

    def review(self, o: Order, a: Account) -> Decision:
        s = self.s

        def no(reason):
            return Decision(False, reason)

        if a.stop_flag:
            return no("STOP.flag is on")
        if not a.limits_approved:
            return no("the risk folder changed since you approved it")
        if not all(map(_num, (a.equity, a.cash, a.day_start_equity, a.peak_equity))) or a.equity <= 0:
            return no("the account figures are not usable")
        if not a.testing and not (_num(a.worst_test_drawdown) and a.worst_test_drawdown > 0):
            return no("no tested drawdown to compare with")
        if self.must_freeze(a):
            return no("drawdown freeze")
        if self.day_is_stopped(a):
            return no("daily loss stop reached")
        if o.coin not in s.markets:
            return no("this market is not in your settings")
        if not _num(o.price) or o.price <= 0:
            return no("the price is not usable")
        if not _num(o.stop) or o.stop <= 0:
            return no("the order has no stop")
        if o.stop >= o.price:
            return no("the stop is not below the price")
        if (o.rule, o.coin) in a.open_trades:
            return no("this rule already has this coin open")
        if len(a.open_trades) >= s.max_open_trades:
            return no("the most open trades allowed is reached")

        unit_loss = self.loss_per_coin(o.price, o.stop)
        by_risk = a.equity * s.risk_per_trade / unit_loss
        by_cash = max(0.0, a.cash) / (o.price * (1 + s.fee))   # no borrowing
        qty = min(by_risk, by_cash)
        if o.requested_qty is not None:
            if not _num(o.requested_qty) or o.requested_qty <= 0:
                return no("the requested size is not usable")
            if o.requested_qty > qty * (1 + 1e-9):
                return no("the requested size is over the limit")
            qty = o.requested_qty
        if qty * o.price < MIN_ORDER_USD:
            return no("the trade would be too small")
        return Decision(True, "allowed", qty, qty * unit_loss)
