"""Buy a strong rise on far more trading than usual; leave when it falls under its 50-candle average."""
NAME = "surge"
SETUP = "volume surge"
LINE = "Buy a strong rise on far more trading than usual; leave when it falls under its 50-candle average."
GRID = {"times_usual": [2.0, 3.0], "stop_atr": [2.0]}
TARGET_R = None


def enter(v, p):
    busy = v.volume() > p["times_usual"] * v.avg_volume(42, 1)
    strong = v.close() > v.close(1) and v.close() >= v.low() + 0.75 * (v.high() - v.low())
    if busy and strong and v.close() > v.ema(50):
        return v.close() - p["stop_atr"] * v.atr(14)
    return None


def leave(v, p):
    return v.close() < v.ema(50)
