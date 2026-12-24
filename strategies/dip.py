"""In a rising market, buy a short sharp dip; leave once the price has recovered."""
NAME = "dip"
SETUP = "dip in a rise"
LINE = "In a rising market, buy a short sharp dip; leave once the price has recovered."
GRID = {"rsi_below": [15, 25], "stop_atr": [3.0]}
TARGET_R = None


def enter(v, p):
    if v.ema(50) > v.sma(200) and v.rsi(4) < p["rsi_below"]:
        return v.close() - p["stop_atr"] * v.atr(14)
    return None


def leave(v, p):
    return v.rsi(4) > 60
