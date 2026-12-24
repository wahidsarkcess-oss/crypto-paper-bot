"""Reads the owner's settings and refuses any that are unsafe."""
import tomllib
from dataclasses import dataclass
from pathlib import Path


@dataclass(frozen=True)
class Settings:
    markets: tuple
    timeframe: str
    paper_money: float
    risk_per_trade: float      # share of the account, 0.005 = 0.5%
    max_open_trades: int
    daily_loss_stop: float
    freeze_multiple: float
    min_t: float
    min_trades: int
    min_dsr: float
    slippage: float            # share of the price, each side
    fee: float                 # share of the trade, each side
    unseen_share: float
    mode: str

    def __post_init__(self):
        ok = [
            (self.mode == "paper", "the only mode is paper"),
            (self.timeframe == "4h", "only 4h candles are supported"),
            (self.markets and set(self.markets) <= {"BTC", "ETH"}, "markets must be BTC and/or ETH"),
            (0 < self.paper_money, "paper money must be above zero"),
            (0 < self.risk_per_trade <= 0.02, "risk per trade must be between 0 and 2%"),
            (1 <= self.max_open_trades <= 5, "open trades must be 1 to 5"),
            (0 < self.daily_loss_stop <= 0.05, "daily stop must be between 0 and 5%"),
            (1 <= self.freeze_multiple <= 3, "drawdown freeze must be 1x to 3x"),
            (self.min_t >= 2, "the t-stat gate cannot go below 2"),
            (self.min_trades >= 30, "the trade-count gate cannot go below 30"),
            (0.9 <= self.min_dsr < 1, "the deflated Sharpe gate must be 0.90 to 1"),
            (0 <= self.slippage <= 0.02 and 0 <= self.fee <= 0.02, "costs look wrong"),
            (0.2 <= self.unseen_share <= 0.5, "unseen share must be 20% to 50%"),
        ]
        for good, message in ok:
            if not good:
                raise ValueError("risk/setup.toml: " + message)


def load(root) -> Settings:
    raw = tomllib.loads((Path(root) / "risk" / "setup.toml").read_text())
    you, guide, extra = raw["confirmed_by_owner"], raw["from_the_guide"], raw["to_be_proven"]
    return Settings(
        markets=tuple(you["markets"]), timeframe=you["timeframe"],
        paper_money=float(you["paper_money_usd"]),
        risk_per_trade=you["risk_per_trade_pct"] / 100,
        max_open_trades=guide["max_open_trades"],
        daily_loss_stop=guide["daily_loss_stop_pct"] / 100,
        freeze_multiple=guide["drawdown_freeze_multiple"],
        min_t=guide["min_t_stat"], min_trades=guide["min_trades"],
        min_dsr=guide["min_deflated_sharpe"],
        slippage=guide["slippage_bps_per_side"] / 10_000,
        fee=extra["fee_bps_per_side"] / 10_000,
        unseen_share=guide["unseen_share"], mode=raw["fixed"]["mode"],
    )
