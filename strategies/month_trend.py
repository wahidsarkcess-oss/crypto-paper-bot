"""Buy when the price is above where it was weeks ago; leave when it drops back below that."""
NAME = "month_trend"
SETUP = "slow momentum"
LINE = "Buy when the price is above where it was weeks ago; leave when it drops back below that."
GRID = {"candles_back": [42, 168], "stop_atr": [3.0]}
TARGET_R = None


def enter(v, p):
    if v.close() > v.close(p["candles_back"]) and v.close() > v.ema(20):
        return v.close() - p["stop_atr"] * v.atr(14)
    return None


def leave(v, p):
    return v.close() < v.close(p["candles_back"])
