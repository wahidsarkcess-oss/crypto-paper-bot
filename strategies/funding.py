"""Buy when funding is unusually low (most traders bet on a fall); leave when it is back to normal."""
NAME = "funding"
SETUP = "funding flip"
LINE = "Buy when funding is unusually low (most traders bet on a fall); leave when it is back to normal."
GRID = {"rank_below": [0.05, 0.10], "stop_atr": [2.0, 3.0]}
TARGET_R = None


def enter(v, p):
    rank = v.funding_rank(90)
    if rank is not None and rank <= p["rank_below"]:
        return v.close() - p["stop_atr"] * v.atr(14)
    return None


def leave(v, p):
    rank = v.funding_rank(90)
    return rank is not None and rank >= 0.5
