import contextlib
import io
import json
import shutil
import unittest

from backtest import files as F
from backtest import rules as R
from backtest.desk import simulate
from backtest.view import STEP
from bot import watch
from data import store
from risk.settings import load
from risk.wall import Wall
from tests.fake import ROOT, START, funding, market, project

S = load(ROOT)
N = 4000
NAMES = ["breakout", "month_trend", "surge"]


def at(i):
    return START + i * STEP


class WatchTest(unittest.TestCase):
    def setUp(self):
        self.prices, self.fund = market(N, 8, 0.5, switch=0.04), funding(N, 8)

    def make(self, start=1500, final=N * 2, look=10, names=NAMES):
        root = project()
        for d in ("backtest", "bot"):
            shutil.copytree(ROOT / d, root / d, ignore=shutil.ignore_patterns("__pycache__"))
        for n in names:
            rule = R.load(root / "strategies" / f"{n}.py")
            F.write_json(root / "reports" / "results" / f"{n}.json",
                         {"settings": R.choices(rule.GRID)[0], "rule_hash": rule.hash})
        F.add(root / "reports" / "trials.csv", F.TRIALS, [
            dict.fromkeys(F.TRIALS, "") | {"status": "TRIED", "daily_sharpe": x} for x in (0.05, -0.02, 0.08)])
        self.upto(root, start - 1)
        watch.make_plan(root, names, at(start), at(final), look)
        return root

    def upto(self, root, n):
        store.save(root, {k: v[:n] for k, v in self.prices.items()}, self.fund, 0.3)

    def test_before_the_start_there_is_nothing_to_show(self):
        root = self.make()
        out = watch.update(root, at(1499))
        self.assertEqual((out["candles"], out["problems"]), (0, []))
        self.assertFalse((root / "reports" / "watch-trades.csv").exists())
        self.assertIn("not yet", (root / "reports" / "watch.md").read_text())

    def test_missed_nights_give_the_same_record(self):
        a, b = self.make(), self.make()
        for n in (1506, 1600, 1700, 1900):
            self.upto(a, n)
            self.assertEqual(watch.update(a, at(n))["problems"], [])
        self.upto(b, 1900)
        watch.update(b, at(1900))
        rows = [sorted(map(str, F.rows(x / "reports" / "watch-trades.csv"))) for x in (a, b)]
        self.assertEqual(*rows)
        self.assertGreater(len(rows[0]), 10)
        self.assertEqual((a / "reports" / "watch.md").read_text(), (b / "reports" / "watch.md").read_text())

    def test_no_trade_uses_a_price_from_before_the_start(self):
        root = self.make()
        self.upto(root, 1900)
        watch.update(root, at(1900))
        for t in F.rows(root / "reports" / "watch-trades.csv"):
            self.assertGreater(t["bought"], F.when(at(1500)))

    def test_same_figures_as_the_backtest(self):
        root = self.make(names=["breakout"])
        self.upto(root, 2500)
        out = watch.update(root, at(2500))
        rule = R.load(root / "strategies" / "breakout.py")
        series = {c: store.load(root, c, unseen=True) for c in S.markets}
        trades, curve = simulate(series, [(rule, R.choices(rule.GRID)[0])], S, Wall(S), at(1500), at(2500))
        self.assertEqual(out["rules"]["breakout"]["closed"], sum(t["reason"] != "end of test" for t in trades))
        self.assertAlmostEqual(out["rules"]["breakout"]["now"]["return_pct"], (curve[-1][1] / 1000 - 1) * 100)

    def test_an_answer_never_changes_later(self):
        root, seen = self.make(look=20), {}
        for n in range(1600, 3400, 300):
            self.upto(root, n)
            for name, r in watch.update(root, at(n))["rules"].items():
                old = seen.get(name, [])
                self.assertEqual(r["looks"][:len(old)], old)
                seen[name] = r["looks"]
        self.assertTrue(any(seen.values()))

    def test_time_runs_out(self):
        root = self.make(final=1700, look=100)
        self.upto(root, 1800)
        for r in watch.update(root, at(1800))["rules"].values():
            self.assertEqual(r["looks"][-1]["answer"], "STOP")

    def test_a_pass_needs_every_gate(self):
        root = self.make(names=["breakout"], look=100)
        self.upto(root, N)
        for look in watch.update(root, at(N))["rules"]["breakout"]["looks"]:
            if look["answer"] == "PASS":
                self.assertTrue(look["t_stat"] > 3 and look["deflated_sharpe"] > 0.95 and look["trades"] >= 100)

    def test_later_changes_are_reported(self):
        root = self.make()
        self.upto(root, 1900)
        watch.update(root, at(1900))
        with self.assertRaises(RuntimeError):
            watch.make_plan(root, NAMES, at(1), at(2))
        f = root / "risk" / "setup.toml"           # the owner's later settings must not move the watch
        f.write_text(f.read_text().replace("risk_per_trade_pct = 0.5", "risk_per_trade_pct = 1.0"))
        self.assertEqual(watch.update(root, at(1900))["problems"], [])
        with open(root / "strategies" / "surge.py", "a") as g:
            g.write("\n")
        with open(root / "backtest" / "stats.py", "a") as g:
            g.write("\n")
        log = root / "reports" / "watch-trades.csv"
        log.write_text(log.read_text().replace("breakout,1,", "breakout,1,X", 1))
        words = " ".join(watch.update(root, at(1900))["problems"])
        for part in ("code changed", "surge: the rule file changed", "breakout: trades recorded earlier"):
            self.assertIn(part, words)

    def test_no_plan_no_watch(self):
        with contextlib.redirect_stdout(io.StringIO()):
            self.assertIsNone(watch.update(project(300)))


if __name__ == "__main__":
    unittest.main()
