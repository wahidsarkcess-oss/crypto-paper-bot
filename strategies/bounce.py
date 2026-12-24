"""Buy after a sharp fall (RSI low); leave when the price is back at its 20-candle average."""
NAME = "bounce"
SETUP = "mispricing"
LINE = "Buy after a sharp fall (RSI low); leave when the price is back at its 20-candle average."
GRID = {"rsi_below": [25, 30], "stop_atr": [2.0, 3.0]}
TARGET_R = None


def enter(v, p):
    if v.rsi(14) < p["rsi_below"] and v.close() < v.sma(20):
        return v.close() - p["stop_atr"] * v.atr(14)
    return None


def leave(v, p):
    return v.close() >= v.sma(20)
