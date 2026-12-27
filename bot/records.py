"""How often each rule won, for the chart page. Changes no result and tests nothing new.

    python3 -m bot.records      rewrite reports/records.json

The older prices are run again with the setting the test chose, only to count the wins, and
the trades and return must come out as the test wrote them down. The unseen prices are never
run here: their trades are read from the test's own file in reports/results/.
"""
import json
from pathlib import Path

from backtest import files as F
from backtest import rules as R
from backtest.desk import simulate
from backtest.stats import summary
from data import store
from risk.settings import load as load_settings
from risk.wall import Wall

OUT = "records.json"


def _count(trades, return_pct) -> dict:
    return {"trades": len(trades), "won": sum(t["pnl"] > 0 for t in trades),
            "r": round(sum(t["r"] for t in trades), 2), "return_pct": round(return_pct, 3)}


def tested(root) -> dict:
    """{rule: (chosen settings, rule hash, date)} for every rule with a final answer."""
    return {Path(r["rule_file"]).stem: (json.loads(r["settings_tried"]), r["rule_hash"], r["date"])
            for r in F.rows(Path(root) / "reports" / "trials.csv")
            if r["status"] in ("KILLED", "PASSED") and r["settings_tried"] != "{}"}


def build(root) -> dict:
    root = Path(root)
    s, split = load_settings(root), store.split_time(root)
    log = F.rows(root / "reports" / "trials.csv")
    series = {c: store.load(root, c) for c in s.markets}          # the first 70% only
    out = {}
    for name, (settings, rule_hash, date) in tested(root).items():
        rule = R.load(root / "strategies" / f"{name}.py")
        if rule.hash != rule_hash:
            raise RuntimeError(f"{name} changed after its test")
        trades, curve = simulate(series, [(rule, settings)], s, Wall(s), 0, split)
        m = summary(trades, curve, s.paper_money)
        was = next(r for r in log if r["status"] == "TRIED" and r["rule_hash"] == rule_hash
                   and json.loads(r["settings_tried"]) == settings)
        if int(was["trades"]) != m["trades"] or abs(float(was["return_after_costs_pct"]) - m["return_pct"]) > 0.01:
            raise RuntimeError(f"{name}: the older prices no longer give the result the test wrote down")
        final = root / "reports" / "results" / f"{name}.json"
        done = json.loads(final.read_text()) if final.exists() else None
        out[name] = {"settings": settings, "rule_hash": rule_hash, "tested": date, "older": _count(trades, m["return_pct"]),
                     "unseen": _count(done["trades"], done["unseen"]["return_pct"]) if done else None}
    return {"first_t": min(x.candles[0].t for x in series.values()), "split_t": split, "rules": out}


def update(root) -> bool:
    """Works the record out only when a rule has been tested since last time."""
    path = Path(root) / "reports" / OUT
    old = json.loads(path.read_text())["rules"] if path.exists() else {}
    if {n: x["rule_hash"] for n, x in old.items()} == {n: x[1] for n, x in tested(root).items()}:
        return False
    F.write_json(path, build(root))
    return True


def for_page(root) -> dict | None:
    """What the chart page needs, or None until the first record exists."""
    path = Path(root) / "reports" / OUT
    if not path.exists():
        return None
    s = load_settings(root)
    return json.loads(path.read_text()) | {"costs": {"fee": s.fee, "slippage": s.slippage}}


if __name__ == "__main__":
    here = Path(__file__).resolve().parents[1]
    F.write_json(here / "reports" / OUT, build(here))
