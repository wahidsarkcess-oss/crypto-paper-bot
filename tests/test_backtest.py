import unittest
from types import SimpleNamespace

from backtest import files as F
from backtest import rules as R
from backtest.backtest import test_rule as run_test
from backtest.backtest import untested
from backtest.desk import Desk, simulate
from backtest.recheck import recheck
from backtest.stats import deflated_sharpe, t_stat
from backtest.view import STEP, Candle, Series, View
from data import store
from risk.settings import load
from risk.wall import Wall
from tests.fake import ROOT, START, market, funding, project

S = load(ROOT)


def series(n=1500, seed=3):
    f = funding(n, seed)
    return {k: Series(k, c, f[k]) for k, c in market(n, seed).items()}


class ViewTest(unittest.TestCase):
    def test_indicators_never_use_later_candles(self):
        s = series(900)["BTC"]
        for i in (250, 400, 777):
            a, b = View(s, i), View(s.cut(i), i)
            for name in ("sma", "ema", "rsi", "atr", "highest", "lowest", "avg_volume"):
                self.assertEqual(getattr(a, name)(20), getattr(b, name)(20), name)
            self.assertEqual(a.funding_rank(30), b.funding_rank(30))

    def test_a_rule_cannot_ask_for_tomorrow(self):
        v = View(series(300)["BTC"], 250)
        for f in (v.close, v.high, lambda k: v.ema(20, k)):
            with self.assertRaises(ValueError):
                f(-1)

    def test_known_values(self):
        cs = [Candle(START + i * STEP, x, x + 1, x - 1, x, 10 * x) for i, x in enumerate([10., 11., 12., 13., 14.])]
        v = View(Series("BTC", cs), 4)
        self.assertEqual((v.sma(3), v.highest(3), v.highest(3, 1), v.lowest(2), v.avg_volume(2)), (13, 15, 14, 12, 135))
        self.assertEqual(v.rsi(14), 100)

    def test_old_funding_is_not_used(self):
        s = Series("BTC", market(100, 1)["BTC"], [(START, 0.1)])
        self.assertEqual(View(s, 0).funding(), 0.1)
        self.assertIsNone(View(s, 50).funding())


class RuleTest(unittest.TestCase):
    def test_all_rules_load(self):
        self.assertEqual(R.names(ROOT), sorted(["bounce", "breakout", "funding", "trend", "dip", "month_trend", "panic", "surge"]))
        for n in R.names(ROOT):
            R.load(ROOT / "strategies" / f"{n}.py")

    def test_dangerous_rules_are_refused(self):
        for bad in ("import os", "from os import system", "x = open('.env')", "x = __import__('os')",
                    "x = (1).__class__", "x = eval('1')", "def enter(v, p):\n    return v._s.candles",
                    "def enter(v, p):\n    while 1:\n        pass", "def other(v, p):\n    return 1",
                    "def enter(v, p):\n    global x\n    return 1", "x = [y for y in (1, 2)]", "abs = 1",
                    "x = 9 ** 9 ** 9", "x = lambda: 1", "def enter(v, p=open):\n    return p.read()"):
            with self.assertRaises(R.BadRule, msg=bad):
                R.check(bad)


class DeskTest(unittest.TestCase):
    def rule(self, enter_at, leave_at=None, stop=95.0, target=None):
        t = lambda v: v._i
        return SimpleNamespace(NAME="x", LINE="test", TARGET_R=target,
                               enter=lambda v, p: stop if t(v) == enter_at else None,
                               leave=lambda v, p: t(v) == leave_at)

    def play(self, rule, changes):
        cs = [Candle(START + i * STEP, 100., 101., 99., 100., 1.) for i in range(210)]
        for i, (o, h, l, c) in changes.items():
            cs[i] = Candle(cs[i].t, o, h, l, c, 1.)
        return simulate({"BTC": Series("BTC", cs)}, [(rule, {})], S, Wall(S), START, START + 210 * STEP)[0]

    def test_buys_at_next_open_and_sells_at_stop(self):
        t, = self.play(self.rule(200), {201: (102, 103, 101, 102), 202: (100, 100, 94, 96)})
        self.assertEqual(t["entry_t"], START + 201 * STEP)
        self.assertAlmostEqual(t["entry"], 102 * 1.001)
        self.assertAlmostEqual(t["exit"], 95 * 0.999)
        self.assertAlmostEqual(t["r"], -1.0, places=9)     # exactly the planned loss, costs included

    def test_a_jump_past_the_stop_loses_more_than_planned(self):
        t, = self.play(self.rule(200), {202: (90, 91, 89, 90)})
        self.assertAlmostEqual(t["exit"], 90 * 0.999)
        self.assertLess(t["r"], -1.5)

    def test_stop_wins_when_both_are_touched(self):
        t, = self.play(self.rule(200, target=1.0), {202: (100, 120, 94, 100)})
        self.assertEqual(t["reason"], "stop")

    def test_target_and_leave(self):
        t, = self.play(self.rule(200, target=1.0), {202: (100, 120, 99, 100)})
        self.assertEqual(t["reason"], "target")
        t, = self.play(self.rule(200, leave_at=203), {})
        self.assertEqual((t["reason"], t["exit_t"]), ("rule says leave", START + 204 * STEP))
        self.assertLess(t["pnl"], 0)                        # flat price, so only costs remain

    def test_money_adds_up(self):
        for n in R.names(ROOT):
            rule = R.load(ROOT / "strategies" / f"{n}.py")
            trades, curve = simulate(series(), [(rule, R.choices(rule.GRID)[0])], S, Wall(S), 0, START * 9)
            self.assertAlmostEqual(curve[-1][1], S.paper_money + sum(t["pnl"] for t in trades), places=6)

    def test_daily_stop_blocks_new_trades_until_tomorrow(self):
        seen = []
        d = Desk(S, Wall(S), testing=True, on_block=lambda **k: seen.append((k["ok"], k["reason"])))
        d.mark(0, {"BTC": 100.0})
        d.cash = 975
        buy = {"side": "BUY", "rule": "x", "coin": "BTC", "stop": 95., "target_r": None, "reason": ""}
        d.pending = [dict(buy)]
        d.fill_pending(STEP, {"BTC": 100.0})
        d.pending = [dict(buy)]
        d.fill_pending(6 * STEP, {"BTC": 100.0})
        self.assertEqual(seen, [(False, "daily loss stop reached"), (True, "allowed")])


class RecheckTest(unittest.TestCase):
    def setUp(self):
        self.s = series(1200)
        self.end = START + 1200 * STEP

    def check(self, rule, p, trades=None):
        real, _ = simulate(self.s, [(rule, p)], S, Wall(S), 0, self.end)
        return recheck(self.s, rule, p, S, 0, self.end, trades(real) if trades else real)

    def test_honest_rules_are_clean(self):
        for n in R.names(ROOT):
            rule = R.load(ROOT / "strategies" / f"{n}.py")
            self.assertEqual(self.check(rule, R.choices(rule.GRID)[0]), [])

    def test_a_rule_that_peeks_is_caught(self):
        def peek(v, p):
            cs = v._s.candles
            return v.close() * 0.97 if v._i + 1 < len(cs) and cs[v._i + 1].c > v.close() * 1.01 else None
        cheat = SimpleNamespace(NAME="cheat", LINE="", TARGET_R=1.0, enter=peek, leave=lambda v, p: False)
        self.assertTrue(any("future" in x for x in self.check(cheat, {})))

    def test_changed_results_are_caught(self):
        rule = R.load(ROOT / "strategies" / "breakout.py")
        better = lambda ts: [t | {"pnl": t["pnl"] + 1} for t in ts]
        self.assertTrue(self.check(rule, R.choices(rule.GRID)[0], better))


class StatsTest(unittest.TestCase):
    def test_t_stat(self):
        self.assertAlmostEqual(t_stat([1, 2, 3, 4, 5]), 3 / (2.5 ** .5) * 5 ** .5)
        self.assertEqual(t_stat([1, 1, 1]), 0)

    def test_more_tries_make_the_bar_higher(self):
        import random
        r = random.Random(1)
        xs = [r.gauss(0.09, 1) for _ in range(1000)]
        few, many = deflated_sharpe(xs, [0.01, -0.01]), deflated_sharpe(xs, [0.01, -0.01] * 100)
        self.assertGreater(few, many)
        self.assertGreater(deflated_sharpe(xs, [0.0]), few)
        self.assertAlmostEqual(deflated_sharpe(xs, [0.01, -0.01], 198), deflated_sharpe(xs, [0.01, -0.01] * 100), places=2)


class GateTest(unittest.TestCase):
    def test_full_run_logs_everything_and_opens_unseen_prices_once(self):
        root = project(6000, seed=5, trend=0.35)
        self.assertEqual(untested(root), R.names(ROOT))
        r = run_test(root, "breakout")
        log = F.rows(root / "reports" / "trials.csv")
        self.assertEqual(sum(x["status"] == "TRIED" for x in log), 4)
        if "unseen" in r:                 # every setting of every rule in the batch is counted
            self.assertEqual(r["tries_counted"], sum(len(R.choices(R.load(root / "strategies" / f"{n}.py").GRID)) for n in R.names(root)))
        self.assertEqual(log[-1]["status"], r["status"])
        self.assertEqual(len(F.rows(root / "reports" / "unseen_opened.csv")), 1)
        self.assertNotIn("breakout", untested(root))
        with self.assertRaises(RuntimeError):
            run_test(root, "breakout")

    def test_a_huge_planted_edge_does_pass(self):
        """The gates are strict but not impossible."""
        root = project(20_496, seed=1, trend=0.5, switch=0.04)
        r = run_test(root, "breakout")
        self.assertEqual((r["status"], r["recheck_problems"]), ("PASSED", []))
        won, = F.rows(root / "reports" / "winners.csv")
        self.assertEqual((won["rule"], won["rule_hash"]), ("breakout", r["rule_hash"]))

    def test_losing_rule_never_touches_unseen_prices(self):
        root = project(3000, seed=2)
        (root / "strategies" / "bad.py").write_text(
            'NAME = "bad"\nSETUP = "test"\nLINE = "Buys all the time and sells at once."\nGRID = {"a": [1]}\n'
            "TARGET_R = None\ndef enter(v, p):\n    return v.close() * 0.9\ndef leave(v, p):\n    return 1 < 2\n")
        r = run_test(root, "bad")
        self.assertEqual(r["status"], "KILLED")
        self.assertIn("first 70%", r["reason"])
        self.assertEqual(F.rows(root / "reports" / "unseen_opened.csv"), [])

    def test_refused_rule_is_logged_and_can_be_corrected(self):
        root = project(300)
        f = root / "strategies" / "sneaky.py"
        f.write_text("import os\n")
        self.assertEqual(run_test(root, "sneaky")["status"], "KILLED")
        self.assertEqual(F.rows(root / "reports" / "trials.csv")[-1]["status"], "REFUSED")
        self.assertNotIn("sneaky", untested(root))
        f.write_text("x = 1\n")
        self.assertIn("sneaky", untested(root))


class StoreTest(unittest.TestCase):
    def test_split_never_moves_and_nothing_leaks(self):
        root = project(1000)
        cut = store.split_time(root)
        self.assertEqual(cut, START + 700 * STEP)
        self.assertTrue(all(c.t < cut for c in store.load(root, "BTC").candles))
        store.save(root, market(1500, 1), funding(1500, 1), 0.3)
        self.assertEqual(store.split_time(root), cut)
        self.assertEqual(len(store.load(root, "BTC").candles), 700)
        self.assertEqual(len(store.load(root, "BTC", unseen=True).candles), 1500)

    def test_bad_candles(self):
        good = (START, 10, 12, 9, 11, 5)
        for bad in ((START + 1, 10, 12, 9, 11, 5), (START, 10, 9, 8, 11, 5), (START, 0, 1, 0, 1, 5), (START, 10, 12, 9, float("nan"), 5)):
            with self.assertRaises(store.DataError, msg=bad):
                store.clean([bad])
        self.assertEqual(len(store.clean([good, good])), 1)
        self.assertEqual(store.clean([good], now_ms=START + STEP - 1), [])


if __name__ == "__main__":
    unittest.main()
