"""Buy when the short average crosses above the long one on busy trading; leave when it falls back."""
NAME = "trend"
SETUP = "momentum"
LINE = "Buy when the short average crosses above the long one on busy trading; leave when it falls back."
GRID = {"fast": [10, 20], "slow": [50, 100], "busy": [1.0, 1.5], "stop_atr": [2.0]}
TARGET_R = 3.0


def enter(v, p):
    crossed = (v.ema(p["fast"]) > v.ema(p["slow"])
               and v.ema(p["fast"], 1) <= v.ema(p["slow"], 1))
    if crossed and v.volume() > p["busy"] * v.avg_volume(20, 1):
        return v.close() - p["stop_atr"] * v.atr(14)
    return None


def leave(v, p):
    return v.ema(p["fast"]) < v.ema(p["slow"])
