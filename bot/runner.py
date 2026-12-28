"""The paper bot. Plain Python, no AI, no real money, no exchange account.

    python3 -m bot.runner

Runs once and stops. A timer starts it after each 4-hour candle closes. It works through
every candle since its last run, so a late or skipped run loses no stop.
"""
import json
import sys
import time
from pathlib import Path

from backtest import files as F
from backtest import rules as R
from backtest.desk import Desk
from backtest.view import STEP, WARMUP, Series
from bot import page, trial
from bot.hands import Hands
from data import fetch, store
from risk.approve import allowed_rules, is_approved
from risk.settings import load as load_settings
from risk.wall import Wall


def active_rules(root):
    """Rules that passed every test, satisfied the Skeptic, are unchanged, and the owner allowed."""
    root = Path(root)
    won = {r["rule"]: r for r in F.rows(root / "reports" / "winners.csv")}
    verdict = {r["rule"]: r["verdict"] for r in F.rows(root / "reports" / "verdicts.csv")}
    ready, notes = [], []
    for name in allowed_rules(root):
        if name not in won:
            notes.append(f"{name}: allowed by you, but it has not passed the tests")
            continue
        if verdict.get(name) != "PASS":
            notes.append(f"{name}: waiting for the Skeptic")
            continue
        try:
            rule = R.load(root / "strategies" / f"{name}.py")
        except (OSError, SyntaxError, R.BadRule) as e:
            notes.append(f"{name}: cannot be used ({e})")
            continue
        if rule.hash != won[name]["rule_hash"]:
            notes.append(f"{name}: the rule file changed after its test")
            continue
        ready.append((rule, json.loads(won[name]["settings"]), float(won[name]["worst_drop"])))
    return ready, notes


def run(root, now_ms=None, latest=fetch.latest, minutes=fetch.minutes, order=None) -> dict:
    """One check. `order` is one order from the owner, already read by bot.orders."""
    root, now_ms = Path(root), now_ms or int(time.time() * 1000)
    reports = root / "reports"

    def log(text):
        F.log(reports / "bot.log", text, now_ms)

    s = load_settings(root)
    ready, notes = active_rules(root)
    passed = {r.NAME for r, _, _ in ready}
    on_trial, more = trial.rules(root)         # rules that failed, let in by the owner's trial button
    on_trial = [x for x in on_trial if x[0].NAME not in passed]
    ready, notes = ready + on_trial, notes + more
    flag = root / "STOP.flag"
    fills, decisions = [], []
    state_file = reports / "state.json"
    state = json.loads(state_file.read_text()) if state_file.exists() else {}
    hands = Hands(state.get("owner"), minutes)   # what the owner did by hand

    def filled(**k):
        if k["side"] == "SELL":
            hands.sold(desk, k)
        fills.append(k)

    desk = Desk(s, Wall(s), on_fill=filled, on_block=lambda **k: decisions.append(k))
    desk.limits_approved = is_approved(root)
    if not desk.limits_approved:
        changed = (root / "risk" / "APPROVED").exists()
        notes.append(("the risk folder changed since you approved it" if changed else
                      "the limits are not approved yet") + ", so there are no new trades")
    # The strictest comparison: the smallest worst drop among the rules in use.
    desk.worst_test_drawdown = min((d for _, _, d in ready), default=None)

    if state:
        desk.restore(state["desk"])
    frozen = state.get("frozen", False)
    if frozen and not flag.exists():          # the owner removed the flag: measure from here
        desk.peak, frozen = desk.equity(), False
        notes.append("the STOP switch was cleared by you")

    # Prices for every market. If one is missing, nothing changes and the next run catches up.
    series, live, running = {}, {}, {}
    for coin in s.markets:
        raw, funding, more = latest(coin, now_ms)
        notes += more
        done = store.clean(raw, now_ms)
        if not done:
            raise store.DataError(f"{coin}: no closed candles")
        series[coin] = Series(coin, done, [f for f in funding if f[0] <= now_ms])
        live[coin] = raw[-1].c
        running[coin] = raw[-1] if raw[-1].t + STEP > now_ms else None

    newest = max(x.candles[-1].t for x in series.values())
    fresh = now_ms - (newest + STEP) < STEP and all(x.candles[-1].t == newest for x in series.values())
    if not fresh:
        if order and "coin" in order:
            raise store.DataError("the newest prices are missing")
        notes.append("the newest candle is old or missing, so there are no new trades")

    last = state.get("last_t", newest - STEP)
    missed = sorted({c.t for x in series.values() for c in x.candles if last < c.t <= newest})
    for t in missed:                           # stops and targets on every candle since last time
        hands.manage(desk, {k: x.candles[x.index[t]] for k, x in series.items() if t in x.index})
    if len(missed) > 1:
        log(f"caught up on {len(missed)} candles")

    if order:
        desk.mark(now_ms, live)
    answer = hands.apply(desk, order, now_ms, F.when(now_ms), live, running) if order else None
    desk.stop_flag = flag.exists()
    hands.stopped_by_owner = desk.stop_flag and "by the owner" in flag.read_text()
    account = desk.account()
    if not desk.stop_flag and desk.wall.must_freeze(account):
        drop = desk.wall.drawdown(account)
        flag.write_text(f"{F.when(now_ms)} The Risk Wall stopped the bot: down {drop:.1%} from its best.\n")
        desk.stop_flag = frozen = True
    if desk.stop_flag:
        desk.close_all(now_ms, live, "STOP switch")
        notes.append("STOP.flag is on: everything is closed and nothing new will open")
    elif missed:
        names = {r.NAME for r, _, _ in ready}
        for p in desk.positions:               # a rule that was switched off gives up its trades
            if p.rule not in names:
                desk.pending.append({"side": "SELL", "rule": p.rule, "coin": p.coin, "reason": "rule switched off"})
        if fresh:
            places = {k: (x, len(x.candles) - 1) for k, x in series.items()}
            for rule, p, _ in ready:
                try:
                    before = list(desk.pending)
                    mine = {k: v for k, v in places.items() if not hands.sits_out(rule, p, k, *v)}
                    desk.decide(mine, [(rule, p)], entries=not hands.paused)
                except Exception as e:         # one broken rule must not stop the others
                    desk.pending = before
                    notes.append(f"{rule.NAME}: error, skipped ({type(e).__name__}: {e})")
        desk.fill_pending(now_ms, live)
    desk.mark(now_ms, live)

    F.write_json(state_file, {"last_t": newest, "frozen": frozen, "updated": F.when(now_ms),
                              "started": state.get("started", F.when(now_ms)), "desk": desk.save(),
                              "equity": desk.equity(), "closed": state.get("closed", []) + desk.closed,
                              "owner": hands.save()})
    if fills:
        F.add(reports / "trades.csv", F.TRADES, [{
            "time": F.when(f["t"]), "side": f["side"], "price": f"{f['price']:.2f}", "size": f"{f['qty']:.8f}",
            "fees": f"{f['fee']:.4f}", "slippage": f"{f['slippage']:.4f}", "reason": f["reason"],
            "coin": f["coin"], "rule": f["rule"]} for f in fills])
    for d in decisions:
        F.log(reports / "risk.log", f"{'ALLOWED' if d['ok'] else 'BLOCKED'} {d['rule']} {d['coin']}: {d['reason']}", now_ms)
    if hands.paused:
        notes.append("buying is paused by you")
    notes += hands.notes
    for n in notes:
        log(n)
    log(f"checked {len(missed)} new candle(s), {len(ready)} rule(s) in use, "
        + (f"{len(on_trial)} of them on trial, " if on_trial else "") + f"{len(fills)} fill(s), "
        f"account ${desk.equity():.2f}")
    return {"fills": fills, "decisions": decisions, "notes": notes, "equity": desk.equity(), "desk": desk, "answer": answer}


def main(root) -> int:
    try:
        out = run(root)
    except Exception as e:
        F.log(Path(root) / "reports" / "bot.log", f"ERROR {type(e).__name__}: {e}", int(time.time() * 1000))
        page.refresh(root)
        print(f"Stopped: {e}")
        return 1
    page.refresh(root)
    print("\n".join(out["notes"] + [f"Paper account: ${out['equity']:.2f}"]))
    return 0


if __name__ == "__main__":
    sys.exit(main(Path(__file__).resolve().parents[1]))
