"""The chart page's own code must agree with the bot's Python, and replay must never look ahead."""
import json
import shutil
import subprocess
import unittest
from dataclasses import replace

from backtest import files as F
from backtest import rules as R
from backtest.backtest import test_rule
from backtest.desk import simulate
from backtest.view import STEP, Series
from bot import page, records
from risk.settings import load
from risk.wall import Wall
from tests.fake import ROOT, market, project

NODE = shutil.which("node")


def settings():
    """Each drawn rule with the setting its own test chose."""
    return {n: x[0] for n, x in records.tested(ROOT).items() if n != "funding"}


@unittest.skipUnless(NODE, "needs Node to run the page's code")
class EngineTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.s = replace(load(ROOT), daily_loss_stop=0.05)
        cls.candles = market(5000, 11, trend=0.6)["BTC"]
        ask = {"candles": cls.candles, "rules": settings(), "costs": {"fee": cls.s.fee, "slippage": cls.s.slippage}}
        run = subprocess.run([NODE, str(ROOT / "tests" / "chart_check.js")], input=json.dumps(ask), capture_output=True, text=True)
        assert run.returncode == 0, run.stderr
        cls.out = json.loads(run.stdout)

    def test_same_trades_as_the_bots_own_rules(self):
        words = {"rule says leave": "rule", "stop": "stop", "stop (price jumped past it)": "stop", "target": "target"}
        total = 0
        for name, p in settings().items():
            rule = R.load(ROOT / "strategies" / f"{name}.py")
            trades, _ = simulate({"BTC": Series("BTC", self.candles)}, [(rule, p)], self.s, Wall(self.s), 0, 10 ** 15)
            last = [t for t in trades if t["reason"] == "end of test"]
            trades = [t for t in trades if t["reason"] != "end of test"]
            mine = self.out["trades"][name]
            self.assertEqual([(t["entry_t"], t["exit_t"], words[t["reason"]]) for t in trades],
                             [(t["entry_t"], t["exit_t"], t["reason"]) for t in mine], name)
            for a, b in zip(trades, mine):
                for k in ("entry", "exit", "stop", "r"):
                    self.assertAlmostEqual(a[k], b[k], places=6, msg=f"{name} {k}")
            self.assertEqual(bool(last), bool(self.out["open"][name]), name)
            total += len(trades)
        self.assertGreater(total, 300)

    def test_replay_never_sees_later_prices(self):
        self.assertEqual(self.out["peeks"], [])
        p = self.out["partial"]
        self.assertEqual((len(p["closed"]), p["running"]), (1, {"t": STEP, "o": 116, "h": 119, "l": 115, "c": 118.5, "v": 3}))

    def test_the_leaving_price_is_where_the_rule_leaves(self):
        self.assertGreater(self.out["levels"], 50)
        self.assertEqual(self.out["wrongLevels"], [])

    def test_practice_money_adds_up(self):
        r = self.out["practice"]
        self.assertEqual([(round(r[k]["balance"], 6), r[k]["reason"]) for k in ("buyTarget", "buyBoth", "buyGap", "sellTarget", "sellStop")],
                         [(1020, ["target"]), (990, ["stop"]), (980, ["stop"]), (1020, ["target"]), (990, ["stop"])])
        # 100 dollars buys at 100.1 and sells at 119.88, with 0.1% taken each way.
        qty = 100 / 100.1
        self.assertAlmostEqual(r["costly"]["balance"], 1000 + qty * (119.88 - 100.1 - 0.001 * (119.88 + 100.1)))
        self.assertAlmostEqual(r["costly"]["balance"], 1000 + r["costly"]["make"])

    def test_bad_practice_orders_are_refused(self):
        self.assertIsNone(self.out["refused"].pop("fine"))
        self.assertTrue(all(self.out["refused"].values()), self.out["refused"])


class RecordsTest(unittest.TestCase):
    def test_wins_are_counted_from_the_tests_own_trades(self):
        root = project(6000, 3, trend=0.9)
        for name in ("breakout", "bounce"):
            test_rule(root, name)
        self.assertTrue(records.update(root))
        self.assertFalse(records.update(root))
        got = records.for_page(root)
        shown = {t["name"]: t for t in page.tests(root)}
        for name, x in got["rules"].items():
            for part in ("older", "unseen"):
                self.assertEqual(bool(x[part]), bool(shown[name][part]), (name, part))
                if x[part]:
                    self.assertEqual(x[part]["trades"], shown[name][part]["trades"])
                    self.assertAlmostEqual(x[part]["return_pct"], shown[name][part]["return_pct"], places=2)
                    self.assertLessEqual(x[part]["won"], x[part]["trades"])
        self.assertEqual(page.collect(root, 0)["chart"], got)

    def test_real_unseen_records_match_their_files(self):
        path = ROOT / "reports" / "records.json"
        if not path.exists():
            self.skipTest("the night shift has not written it yet")
        for name, x in json.loads(path.read_text())["rules"].items():
            f = ROOT / "reports" / "results" / f"{name}.json"
            if f.exists():
                r = json.loads(f.read_text())
                for part, m in (("older", r["tuning"]), ("unseen", r["unseen"])):
                    self.assertEqual((x[part]["trades"], x[part]["won"]), (m["trades"], round(m["trades"] * m["win_rate"])))
                    self.assertAlmostEqual(x[part]["r"], m["trades"] * m["mean_r"], places=1)
            else:
                self.assertIsNone(x["unseen"])

    def test_a_changed_past_is_not_shown(self):
        root = project(6000, 3, trend=0.9)
        test_rule(root, "bounce")
        log = root / "reports" / "trials.csv"
        rows = F.rows(log)
        for r in rows:
            r["trades"] = str(int(r["trades"] or 0) + 1)
        log.unlink()
        F.add(log, F.TRIALS, rows)
        with self.assertRaises(RuntimeError):
            records.update(root)


if __name__ == "__main__":
    unittest.main()
