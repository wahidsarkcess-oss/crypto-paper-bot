"""Buy when the price closes above its recent high on busy trading; leave below its recent low."""
NAME = "breakout"
SETUP = "breakout"
LINE = "Buy when the price closes above its recent high on busy trading; leave below its recent low."
GRID = {"high_of": [20, 50], "busy": [1.0, 1.5], "stop_atr": [2.0]}
TARGET_R = None


def enter(v, p):
    if v.close() > v.highest(p["high_of"], 1) and v.volume() > p["busy"] * v.avg_volume(20, 1):
        return v.close() - p["stop_atr"] * v.atr(14)
    return None


def leave(v, p):
    return v.close() < v.lowest(p["high_of"] // 2, 1)
