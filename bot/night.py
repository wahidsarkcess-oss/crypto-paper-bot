"""The night shift, in plain Python: download, scan, test new rules, review, write the brief.

    python3 -m bot.night

It only suggests. It never changes a rule, a limit or a trade.
"""
import json
import sys
import time
from pathlib import Path
from statistics import fmean

from backtest import files as F
from backtest.backtest import test_rule, untested
from bot import page, records, trial, watch
from data import fetch, scan, store
from risk.approve import allowed_rules, is_approved
from risk.settings import load as load_settings

DAY = 24 * 3600 * 1000
MIN_REVIEW_TRADES = 10


def review(root) -> list[tuple]:
    """[(rule, what was seen, suggestion or None)] comparing paper trades with the test."""
    reports, out = Path(root) / "reports", []
    state = reports / "state.json"
    closed = json.loads(state.read_text())["closed"] if state.exists() else []
    won = {r["rule"]: r for r in F.rows(reports / "winners.csv")}
    for name in allowed_rules(root):
        mine = [t for t in closed if t["rule"] == name and not t.get("by_owner")]   # not the owner's own sales
        if name not in won:
            continue
        if len(mine) < MIN_REVIEW_TRADES:
            out.append((name, f"{len(mine)} closed paper trades, too few to judge (needs {MIN_REVIEW_TRADES})", None))
            continue
        w, got = won[name], fmean(t["r"] for t in mine)
        want, spread = float(w["mean_r"]), float(w["sd_r"]) / len(mine) ** 0.5
        cost = 100 * sum(t["costs"] for t in mine) / sum(t["qty"] * t["entry"] for t in mine)
        seen = f"{len(mine)} paper trades average {got:+.2f}R, the test had {want:+.2f}R"
        if got < want - 2 * spread:
            out.append((name, seen, f"Pause {name}: it is doing clearly worse than its test ({seen})."))
        elif cost > 1.25 * float(w["cost_per_trade_pct"]):
            out.append((name, seen, f"Look at {name}: costs are {cost:.2f}% a trade, the test had {w['cost_per_trade_pct']}%."))
        else:
            out.append((name, seen, None))
    return out


def brief(root, now_ms, notes=(), ideas=(), results=(), errors=(), watched=None) -> str:
    root = Path(root)
    reports, s = root / "reports", load_settings(root)
    state = json.loads((reports / "state.json").read_text()) if (reports / "state.json").exists() else None
    since = F.when(now_ms - DAY)
    trades = [t for t in F.rows(reports / "trades.csv") if t["time"] >= since]
    risk = (reports / "risk.log").read_text().splitlines() if (reports / "risk.log").exists() else []
    blocked = [x for x in risk if x[:16] >= since and " BLOCKED " in x]
    verdict = {r["rule"]: r["verdict"] for r in F.rows(reports / "verdicts.csv")}
    allowed, looks = allowed_rules(root), review(root)

    asks = [x[2] for x in looks if x[2]]
    for w in F.rows(reports / "winners.csv"):
        if w["rule"] in allowed or verdict.get(w["rule"]) == "KILL":
            continue
        if verdict.get(w["rule"]) == "PASS":
            asks.append(f"Allow {w['rule']} to trade on paper? It passed every test (t-stat {w['t_stat']}, {w['trades']} trades).")
        else:
            asks.append(f"Ask Claude for the Skeptic's check of {w['rule']}. It passed the number tests.")
    for name, r in (watched["rules"] if watched else {}).items():
        if r["looks"] and r["looks"][-1]["answer"] == "PASS":
            asks.append(f"Look at {name}: it passed its watch on new prices. Ask Claude for the Skeptic's check.")
    if (root / "STOP.flag").exists():
        asks.insert(0, "The STOP switch is on. Delete STOP.flag when you want the bot to go on.")
    stamped = (root / "risk" / "APPROVED").exists()
    if allowed and not stamped:
        asks.insert(0, "Press Approve limits. The bot opens no trades until you do.")
    elif stamped and not is_approved(root):
        asks.insert(0, "The risk folder changed. If that was you, press Approve limits. If not, look at it.")

    lines = [f"# Brief, {F.when(now_ms)}", "", "Paper money only. Paper results are not a promise of profit.", "",
             "## Needs you", ""]
    lines += [f"{i}. {a}" for i, a in enumerate(asks[:3], 1)] or ["Nothing."]
    if len(asks) > 3:
        lines.append(f"\n{len(asks) - 3} more can wait until these are settled.")
    lines += ["", "## Account", ""]
    if state:
        change = (state["equity"] / s.paper_money - 1) * 100
        lines.append(f"- ${state['equity']:.2f}, {change:+.2f}% since {state['started'][:10]} (last checked {state['updated']} UTC)")
        lines.append(f"- Open trades: {len(state['desk']['positions'])}. Buys and sells in the last day: {len(trades)}")
    else:
        lines.append("- The paper bot has not run yet.")
    lines.append(f"- Rules in use: {', '.join(allowed) or 'none'}")
    on_trial = trial.read(root)
    if on_trial:
        lines.append(f"- Paper trial since {on_trial['started'][:10]}: {', '.join(on_trial['rules'])}. "
                     "These rules failed their tests, so a gain here proves nothing.")
    lines += [f"- {n}: {seen}" for n, seen, _ in looks]
    if blocked:
        lines.append(f"- Blocked by the Risk Wall: {len(blocked)}. Latest: {blocked[-1][17:]}")
    lines += ["", "## Tests", ""]
    lines += [f"- {r['rule']}: {r['status'].lower()}, {r['reason']}" for r in results] or ["- No new rules to test."]
    if watched:
        lines += ["", "## Watching, no trades", ""]
        for name, r in watched["rules"].items():
            answer = r["looks"][-1]["answer"].lower() if r["looks"] else "too early"
            lines.append(f"- {name}: {r['closed']} finished trades, {r['now']['return_pct']:+.2f}%, {answer}")
        lines += [f"- PROBLEM: {x}" for x in watched["problems"]]
    if ideas:
        lines += ["", "## New ideas", ""] + [f"- {i['market']} {i['setup']}: {i['reason']}" for i in ideas]
    if notes or errors:
        lines += ["", "## Data", ""] + [f"- PROBLEM: {e}" for e in errors] + [f"- {n}" for n in notes]
    text = "\n".join(lines) + "\n"
    (reports / "brief.md").write_text(text)
    return text


def main(root, now_ms=None, download=fetch.download) -> int:
    root, now_ms = Path(root), now_ms or int(time.time() * 1000)
    s, notes, ideas, results, errors, watched = load_settings(root), [], [], [], [], None
    try:
        notes = download(root, s.markets, s.unseen_share, now_ms)
        # The scan looks at the newest candles only and records no outcomes.
        ideas = scan.scan(root, {c: store.load(root, c, unseen=True) for c in s.markets}, now_ms)
        try:
            watched = watch.update(root, now_ms)
            if watched:
                page.save_watch(root, watched, now_ms)
        except Exception as e:
            errors.append(f"the watch failed ({type(e).__name__}: {e})")
        for name in untested(root):
            try:
                results.append(test_rule(root, name, now_ms))
            except Exception as e:
                errors.append(f"testing {name} failed ({type(e).__name__}: {e})")
        try:
            records.update(root)
        except Exception as e:
            errors.append(f"counting the rules' wins failed ({type(e).__name__}: {e})")
    except Exception as e:
        errors.append(f"{type(e).__name__}: {e}")
    for e in errors:
        F.log(root / "reports" / "bot.log", "ERROR night shift: " + e, now_ms)
    text = brief(root, now_ms, notes, ideas, results, errors, watched)
    page.refresh(root, now_ms)
    print(text)
    return 1 if errors else 0


if __name__ == "__main__":
    sys.exit(main(Path(__file__).resolve().parents[1]))
