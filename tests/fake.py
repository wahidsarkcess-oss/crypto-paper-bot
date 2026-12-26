"""Made-up prices for testing the code. They say nothing about real markets."""
import math
import random
import shutil
import tempfile
from pathlib import Path

from backtest.view import STEP, Candle
from data import store
from risk.approve import approve
from risk.settings import load

ROOT = Path(__file__).resolve().parents[1]
START = 1502928000000 // STEP * STEP      # Aug 17 2017


def market(n, seed, trend=0.0, shared=0.7, switch=0.02):
    """Two coins that wander at random and often move together.

    trend=0 is pure luck: no rule can have an edge. Above 0, moves tend to continue.
    """
    rng = random.Random(seed)
    price, vol = {"BTC": 4000.0, "ETH": 300.0}, 0.01
    mood, out = {"BTC": 0.0, "ETH": 0.0}, {"BTC": [], "ETH": []}
    for i in range(n):
        vol = min(0.04, max(0.004, vol * math.exp(rng.gauss(0, 0.08)) * (0.01 / vol) ** 0.02))
        common = rng.gauss(0, 1)
        for coin in price:
            z = shared * common + math.sqrt(1 - shared ** 2) * rng.gauss(0, 1)
            if rng.random() < switch:
                mood[coin] = rng.choice((-1, 0, 1))
            move = vol * (z + trend * mood[coin]) - vol * vol / 2
            o = price[coin]
            c = o * math.exp(move)
            h = max(o, c) * math.exp(abs(rng.gauss(0, vol / 2)))
            l = min(o, c) * math.exp(-abs(rng.gauss(0, vol / 2)))
            v = 1000 * math.exp(rng.gauss(0, 0.4)) * (1 + abs(move) / vol)
            out[coin].append(Candle(START + i * STEP, o, h, l, c, v))
            price[coin] = c
    return out


def funding(n, seed):
    rng, out = random.Random(seed + 999), {}
    for coin in ("BTC", "ETH"):
        x, out[coin] = 0.0001, []
        for i in range(0, n, 2):
            x += 0.1 * (0.0001 - x) + rng.gauss(0, 0.00008)
            out[coin].append((START + i * STEP, x))
    return out


def project(n=0, seed=1, trend=0.0, switch=0.02):
    """A throwaway copy of the project, with made-up prices saved in it if n > 0."""
    root = Path(tempfile.mkdtemp(prefix="bot-test-"))
    for d in ("risk", "strategies"):
        shutil.copytree(ROOT / d, root / d, ignore=shutil.ignore_patterns("__pycache__", "APPROVED", "paper_trial.json"))
    (root / "reports").mkdir()
    approve(root)
    if n:
        store.save(root, market(n, seed, trend, switch=switch), funding(n, seed), load(root).unseen_share)
    return root
