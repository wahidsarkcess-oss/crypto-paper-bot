"""Buy right after a sudden heavy sell-off; leave when the price is back at its 20-candle average."""
NAME = "panic"
SETUP = "panic selling"
LINE = "Buy right after a sudden heavy sell-off; leave when the price is back at its 20-candle average."
GRID = {"fall_atr": [1.5, 2.5], "stop_atr": [3.0]}
TARGET_R = None


def enter(v, p):
    fell = v.close(1) - v.close() > p["fall_atr"] * v.atr(14, 1)
    if fell and v.volume() > 2 * v.avg_volume(42, 1) and v.close() < v.ema(20):
        return v.close() - p["stop_atr"] * v.atr(14)
    return None


def leave(v, p):
    return v.close() >= v.ema(20)
