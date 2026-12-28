"""The slow Bitcoin rule, beside just holding Bitcoin. Pretend money, plain Python, no AI.

    python3 -m bot.slow            one check
    python3 -m bot.slow plan TIME  write the terms, once, before they start (UTC, "2026-12-28 11:00")

Two accounts of their own, apart from the bot's paper account and its Risk Wall. The terms are in
reports/slow-plan.md, with the figures in slow-plan.json. A choice uses closing prices up to Sunday
and is priced at Monday 00:00 UTC, so a late or missed run changes nothing: the next one works
through the days it missed. Everything is saved in one file, slow.json, so no week counts twice.
"""
import hashlib
import json
import math
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

from backtest import files as F
from backtest.view import Candle
from data import fetch
from data.store import DataError

PLAN, STATE = "slow-plan.json", "slow.json"
DAY = 24 * 3600 * 1000
WEEK = 7 * DAY
FIRST_MONDAY = 4 * DAY                    # Jan 5 1970


def monday(ms) -> int:
    """00:00 UTC on the Monday of that week."""
    return (ms - FIRST_MONDAY) // WEEK * WEEK + FIRST_MONDAY


def code_hash() -> str:
    return hashlib.sha256(Path(__file__).read_bytes()).hexdigest()[:16]


def make_plan(root, start_ms, now_ms) -> dict:
    """Written once, and only for a start that is still ahead."""
    path = Path(root) / "reports" / PLAN
    if path.exists():
        raise RuntimeError("the slow rule already has its terms, and they cannot be changed")
    if start_ms <= now_ms or start_ms % 60_000:
        raise RuntimeError("the start must be a whole minute that is still ahead")
    first = monday(start_ms)
    plan = {"written": F.when(now_ms), "start_t": start_ms, "start": F.when(start_ms), "coin": "BTC", "money": 1000.0,
            "average_days": 200, "quarters": 4, "cost_each_way": 0.002, "look_weeks": [52, 104, 156],
            "looks": [F.when(first + w * WEEK) for w in (52, 104, 156)], "code_hash": code_hash()}
    F.write_json(path, plan)
    return plan


# ---------------------------------------------------------------- prices
def daily(coin, start_ms, now_ms, get=fetch.get):
    """({day: candle}, where from). UTC days since start_ms, with today's unfinished one."""
    try:
        page = json.loads(get(f"{fetch.BINANCE}?symbol={coin}USDT&interval=1d&limit=1000&startTime={start_ms}") or "null")
        if not isinstance(page, list) or not page:
            raise DataError("Binance sent no daily prices")
        rows, source = [Candle(int(x[0]), *map(float, x[1:6])) for x in page], "Binance"
    except (DataError, ValueError):
        page = json.loads(get(f"{fetch.KRAKEN}?pair={fetch.KRAKEN_NAMES[coin]}&interval=1440") or "null")
        if not isinstance(page, dict) or page.get("error") or not page.get("result"):
            raise DataError("neither Binance nor Kraken sent daily prices") from None
        rows = [Candle(int(x[0]) * 1000, *map(float, (x[1], x[2], x[3], x[4], x[6])))
                for x in next(v for k, v in page["result"].items() if k != "last")]
        source = "Kraken"
    out = {}
    for c in rows:
        if c.t % DAY or not all(map(math.isfinite, c[1:])) or not 0 < c.l <= min(c.o, c.c) or max(c.o, c.c) > c.h:
            raise DataError(f"{source} sent an impossible daily price")
        if start_ms <= c.t <= now_ms:
            out[c.t] = c
    return out, source


def signal(days, last, n) -> dict:
    """Bitcoin's close on the day `last` against the average of its last n closes, that day included."""
    closes = [days[last - i * DAY].c for i in range(n) if last - i * DAY in days]
    if len(closes) < n:
        raise DataError(f"{n - len(closes)} of the last {n} daily prices are missing")
    average = math.fsum(closes) / n
    return {"day": F.when(last)[:10], "close": closes[0], "average": average, "above": closes[0] > average}


# ---------------------------------------------------------------- the two accounts
def worth(x, price, cost=0.0) -> float:
    return x["usd"] + x["btc"] * price * (1 - cost)


def move(x, into_btc, price, cost) -> dict | None:
    """All of one pot into Bitcoin or cash. None if it is already there."""
    if into_btc and x["usd"]:
        usd, x["btc"], x["usd"] = x["usd"], x["usd"] * (1 - cost) / price, 0.0
        return {"side": "BUY", "usd": usd, "cost": usd * cost}
    if not into_btc and x["btc"]:
        usd, x["btc"] = x["btc"] * price, 0.0
        x["usd"] = usd * (1 - cost)
        return {"side": "SELL", "usd": usd, "cost": usd * cost}
    return None


def choose(state, plan, which, week_t, t, price, seen, source):
    """The quarters in `which` take this week's choice. Changes the state only here."""
    for i in which:
        q = state["quarters"][i]
        done = move(q, seen["above"], price, plan["cost_each_way"])
        q["chosen"] = F.when(week_t)[:10]
        if done:
            state["costs"] += done["cost"]
            state["trades"].append({"time": F.when(t), "quarter": i + 1, "price": price, "source": source, **done})
    state["choices"].append({"week": F.when(week_t)[:10], "quarters": [i + 1 for i in which], "price": price, "source": source, **seen})
    state["week_t"] = week_t


def totals(state, price, cost=0.0) -> tuple[float, float]:
    return math.fsum(worth(q, price, cost) for q in state["quarters"]), worth(state["hold"], price, cost)


def look(state, plan, week, t, price):
    """The comparison on a fixed date, as if everything were sold then. The last one is the answer."""
    rule, hold = totals(state, price, plan["cost_each_way"])
    x = {"week": week, "date": F.when(t)[:10], "rule": rule, "hold": hold, "ahead": rule > hold, "answer": None}
    if week == plan["look_weeks"][-1]:
        ahead = sum(l["ahead"] for l in state["looks"]) + x["ahead"]
        x["answer"] = "YES" if x["ahead"] and rule > plan["money"] and ahead >= 2 else "NO"
    state["looks"].append(x)


def step(state, plan, now_ms, days, source, minutes):
    """Works through everything since the last run, oldest first. Stops with DataError at a missing price."""
    start, n, first = plan["start_t"], plan["average_days"], monday(plan["start_t"])
    if not state:
        got = [m for m in minutes(plan["coin"], start, start + 60_000) if m.t == start]
        if not got:
            raise DataError("the price at the start is missing")
        price, part = got[0].o, plan["money"] / plan["quarters"]
        seen = signal(days, first - DAY, n)
        state |= {"start_price": price, "quarters": [{"usd": part, "btc": 0.0} for _ in range(plan["quarters"])],
                  "hold": {"usd": plan["money"], "btc": 0.0}, "costs": 0.0, "trades": [], "choices": [], "looks": [], "history": []}
        state["hold_cost"] = move(state["hold"], True, price, plan["cost_each_way"])["cost"]
        choose(state, plan, range(plan["quarters"]), first, start, price, seen, source)
        state["history"].append([F.when(start), *totals(state, price)])
        state["next_day"] = start // DAY * DAY
    while (d := state["next_day"]) <= now_ms:
        if d not in days:
            raise DataError(f"the daily price of {F.when(d)[:10]} is missing")
        if d == monday(d) and d > state["week_t"]:
            seen, week = signal(days, d - DAY, n), (d - first) // WEEK
            if week in plan["look_weeks"]:
                look(state, plan, week, d, days[d].o)
            choose(state, plan, [week % plan["quarters"]], d, d, days[d].o, seen, source)
        if d + DAY > now_ms:
            break
        state["history"].append([F.when(d + DAY), *totals(state, days[d].c)])
        state["next_day"] = d + DAY
    price = days[state["next_day"]].c
    state["now"] = dict(zip(("time", "price", "rule", "hold"), (F.when(now_ms), price, *totals(state, price))))
    state["latest"] = signal(days, state["next_day"] - DAY, n)


def update(root, now_ms=None, daily=daily, minutes=fetch.minutes) -> dict | None:
    """One check. None if there are no terms or the start is still ahead."""
    reports, now_ms = Path(root) / "reports", now_ms or int(time.time() * 1000)
    if not (reports / PLAN).exists():
        return None
    plan = json.loads((reports / PLAN).read_text())
    if now_ms < plan["start_t"]:
        return None
    path = reports / STATE
    state = json.loads(path.read_text()) if path.exists() else {}
    problem = None
    try:
        oldest = monday(state.get("next_day", plan["start_t"]))
        days, source = daily(plan["coin"], oldest - (plan["average_days"] + 1) * DAY, now_ms)
        step(state, plan, now_ms, days, source, minutes)
    except DataError as e:
        problem = str(e)
        if "quarters" not in state:         # nothing has started, so there is nothing to save
            print(f"Slow rule waits: {problem}")
            return None
    state |= {"checked": F.when(now_ms), "problem": problem, "code_changed": code_hash() != plan["code_hash"]}
    F.write_json(path, state)
    return state


# ---------------------------------------------------------------- for the dashboard
def thin(points, keep=200) -> list:
    """Once it is long, the older part keeps one day a week."""
    if len(points) <= keep:
        return points
    return points[:1] + points[1:-keep // 2:7] + points[-keep // 2:]


def for_page(root) -> dict | None:
    reports = Path(root) / "reports"
    if not (reports / PLAN).exists():
        return None
    plan = json.loads((reports / PLAN).read_text())
    out = {k: plan[k] for k in ("start", "money", "average_days", "cost_each_way", "looks")} | {"now": None}
    if not (reports / STATE).exists():
        return out
    s, first, n = json.loads((reports / STATE).read_text()), monday(plan["start_t"]), plan["quarters"]
    week = (s["week_t"] - first) // WEEK
    after = [next(w for w in range(week + 1, week + n + 1) if w % n == i) for i in range(n)]
    return out | {k: s.get(k) for k in ("start_price", "now", "latest", "checked", "problem", "code_changed", "costs", "hold_cost")} | {
        "quarters": [{"in_btc": q["btc"] > 0, "chosen": q["chosen"], "next": F.when(first + w * WEEK)}
                     for q, w in zip(s["quarters"], after)],
        "choice": s["choices"][-1], "next": F.when(s["week_t"] + WEEK), "history": thin(s["history"]),
        "trades": s["trades"][-20:][::-1], "trade_count": len(s["trades"]), "done": s["looks"]}


def main(root, words) -> int:
    from bot import page
    if words[:1] == ["plan"]:
        start = datetime.strptime(words[1], "%Y-%m-%d %H:%M").replace(tzinfo=timezone.utc)
        print(json.dumps(make_plan(root, int(start.timestamp() * 1000), int(time.time() * 1000)), indent=1))
        return 0
    state = update(root)
    if state:
        page.refresh(root)
        print(f"Slow rule ${state['now']['rule']:.2f}, just holding ${state['now']['hold']:.2f}" if state.get("now") else "No prices yet")
        if state["problem"]:
            print(f"Waits: {state['problem']}")
    return 0


if __name__ == "__main__":
    sys.exit(main(Path(__file__).resolve().parents[1], sys.argv[1:]))
