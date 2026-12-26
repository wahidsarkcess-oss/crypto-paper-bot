import contextlib
import csv
import io
import json
import shutil
import unittest

from backtest import files as F
from backtest import rules as R
from backtest.backtest import untested
from bot import night, page, trial, watch
from bot.owner import act
from bot.runner import active_rules, run
from data import store
from risk.approve import approve, is_approved
from risk.settings import load
from tests.fake import ROOT, START, funding, market, project
from tests.test_bot import at, feed

BUTTON = "start-paper-trial"


def fresh(approved=False):
    """The project as it stands: every rule failed, nothing allowed. The prices are made up."""
    root = project()
    if not approved:
        (root / "risk" / "APPROVED").unlink()
    shutil.copytree(ROOT / "reports" / "results", root / "reports" / "results")
    shutil.copy(ROOT / "reports" / "trials.csv", root / "reports" / "trials.csv")
    return root


class TrialTest(unittest.TestCase):
    def go(self, root, first, last):
        for i in range(first, last):
            out = run(root, at(i), feed(i))
        return out

    def trades(self, root):
        return F.rows(root / "reports" / "trades.csv")

    def test_nothing_trades_before_the_button(self):
        for approved in (False, True):                    # approving the limits alone starts nothing
            root = fresh(approved)
            out = self.go(root, 300, 500)
            self.assertEqual((out["equity"], self.trades(root)), (1000, []))
            self.assertIsNone(page.collect(root, at(500))["trial"])

    def test_the_button_starts_all_three_and_every_limit_holds(self):
        root, s, most, seen = fresh(), load(ROOT), 0, set()
        text = act(root, BUTTON)
        self.assertIn("failed their tests", text)
        self.assertTrue(is_approved(root))
        for i in range(300, 900):
            before = json.loads((root / "reports" / "state.json").read_text())["equity"] if i > 300 else 1000
            out = run(root, at(i), feed(i))
            d = out["desk"]
            most = max(most, len(d.positions))
            seen |= {f["rule"] for f in out["fills"]}
            self.assertGreaterEqual(d.cash, 0)
            for p in d.positions:
                self.assertLessEqual(p.planned_loss, 1.03 * before * s.risk_per_trade)
        self.assertEqual(seen, set(trial.NAMES))
        self.assertEqual(most, s.max_open_trades)
        self.assertIn("BLOCKED", (root / "reports" / "risk.log").read_text())
        self.assertIn("3 of them on trial", (root / "reports" / "bot.log").read_text())
        # The account, the trades and the dashboard agree.
        a = page.collect(root, at(900))["account"]
        state = json.loads((root / "reports" / "state.json").read_text())
        self.assertAlmostEqual(1000 + sum(t["pnl"] for t in state["closed"]) + sum(t["pnl"] for t in a["open"]), a["equity"])
        self.assertAlmostEqual(a["history"][-1][1], a["equity"], places=2)

    def test_the_rules_still_count_as_failed(self):
        root = fresh()
        before = {f: f.read_bytes() for f in (root / "reports").rglob("*") if f.is_file()}
        act(root, BUTTON)
        self.go(root, 300, 340)
        for f, b in before.items():
            self.assertEqual(f.read_bytes(), b, f.name)
        self.assertEqual(active_rules(root)[0], [])       # the front door is still shut
        self.assertFalse((root / "reports" / "winners.csv").exists())
        self.assertFalse(any(t["passed"] for t in page.tests(root)))
        for name in trial.NAMES + ("dip", "trend"):
            with self.assertRaises(SystemExit):
                act(root, "allow-rule", name)
        self.assertEqual(untested(root), untested(fresh()))
        for t in trial.read(root)["rules"].values():
            self.assertEqual(t["test_result"], "KILLED")

    def test_it_uses_the_tested_settings_and_the_strictest_worst_drop(self):
        root = fresh()
        act(root, BUTTON)
        plan = json.loads((ROOT / "reports" / "watch-plan.json").read_text())["rules"]
        ready, notes = trial.rules(root)
        self.assertEqual(({r.NAME: (r.hash, p) for r, p, _ in ready}, notes),
                         ({n: (x["rule_hash"], x["settings"]) for n, x in plan.items()}, []))
        self.assertAlmostEqual(self.go(root, 300, 301)["desk"].worst_test_drawdown, min(d for _, _, d in ready))

    def test_only_the_owners_approval_makes_it_count(self):
        good = fresh()
        act(good, BUTTON)
        text = (good / "risk" / trial.SWITCH).read_text()
        copied = fresh(approved=True)                     # the file put there without the button
        (copied / "risk" / trial.SWITCH).write_text(text)
        self.go(copied, 300, 450)
        self.assertEqual(self.trades(copied), [])
        self.assertIn("BLOCKED", (copied / "reports" / "risk.log").read_text())
        (good / "risk" / trial.SWITCH).write_text(text.replace('"stop_atr": 2.0', '"stop_atr": 0.1'))
        self.go(good, 300, 450)                           # edited after the button
        self.assertEqual(self.trades(good), [])

    def test_no_other_rule_gets_in(self):
        root = fresh()
        act(root, BUTTON)
        path = root / "risk" / trial.SWITCH
        t = json.loads(path.read_text())
        t["rules"]["dip"] = t["rules"].pop("surge")
        path.write_text(json.dumps(t))
        approve(root)
        ready, notes = trial.rules(root)
        self.assertEqual([r.NAME for r, _, _ in ready], ["breakout", "month_trend"])
        self.assertIn("dip", notes[0])

    def test_a_changed_rule_drops_out(self):
        root = fresh()
        act(root, BUTTON)
        with open(root / "strategies" / "surge.py", "a") as f:
            f.write("\n")
        self.assertEqual(page.on_trial(root)["rules"], ["breakout", "month_trend"])
        with self.assertRaises(RuntimeError):
            act(root, BUTTON)

    def test_unsafe_limits_are_not_approved(self):
        root = fresh()
        f = root / "risk" / "setup.toml"
        f.write_text(f.read_text().replace("risk_per_trade_pct = 0.5", "risk_per_trade_pct = 5"))
        with self.assertRaises(ValueError):
            act(root, BUTTON)
        self.assertIsNone(trial.read(root))
        self.assertFalse(is_approved(root))

    def test_stop_and_resume(self):
        root = fresh()
        act(root, BUTTON)
        i = 300
        while not run(root, at(i), feed(i))["desk"].positions:
            i += 1
        act(root, "stop")
        out = run(root, at(i) + 60_000, feed(i))
        self.assertEqual((out["desk"].positions, out["fills"][-1]["reason"]), ([], "STOP switch"))
        self.assertIn("press resume", act(root, BUTTON))  # pressing start does not clear a stop
        count = len(self.trades(root))
        self.go(root, i + 1, i + 100)
        self.assertEqual(len(self.trades(root)), count)
        act(root, "resume")
        self.go(root, i + 100, i + 200)
        self.assertGreater(len(self.trades(root)), count)

    def test_pressing_twice_keeps_the_start_date(self):
        root = fresh()
        first = trial.start(root, at(1))
        self.assertEqual(trial.start(root, at(500)), first)

    def test_a_deep_fall_freezes_the_trial(self):
        root = fresh()
        act(root, BUTTON)
        i = 300
        while not run(root, at(i), feed(i))["desk"].positions:
            i += 1
        path = root / "reports" / "state.json"
        state = json.loads(path.read_text())
        state["desk"]["peak"] = state["equity"] / (1 - 0.19)      # 1.5 x 12.06% is 18.1%
        path.write_text(json.dumps(state))
        out = run(root, at(i + 1), feed(i + 1))
        self.assertEqual(out["desk"].positions, [])
        self.assertIn("Risk Wall", (root / "STOP.flag").read_text())

    def test_the_brief_and_the_dashboard_say_they_failed(self):
        root = fresh()
        self.assertNotIn("Paper trial", night.brief(root, at(1)))
        act(root, BUTTON)
        self.go(root, 300, 301)
        self.assertIn("These rules failed their tests", night.brief(root, at(301)))
        self.assertEqual(page.collect(root, at(301))["trial"]["rules"], list(trial.NAMES))
        app = (ROOT / "docs" / "app.js").read_text()
        for words in ("this rule failed its tests", "Failed their tests"):
            self.assertIn(words, app)

    def test_the_watch_does_not_move(self):
        n, prices, fund = 2200, market(2200, 8, 0.5, switch=0.04), funding(2200, 8)
        made = []
        for press in (False, True):
            root = fresh()
            for d in ("backtest", "bot"):
                shutil.copytree(ROOT / d, root / d, ignore=shutil.ignore_patterns("__pycache__"))
            store.save(root, prices, fund, 0.3)
            watch.make_plan(root, list(trial.NAMES), at(1500), at(9000), 10)
            if press:
                act(root, BUTTON)
                for i in range(1700, 1800):
                    run(root, at(i), lambda coin, now, i=i: (prices[coin][:i + 1], fund[coin], []))
                self.assertGreater(len(self.trades(root)), 0)
            out = watch.update(root, at(n))
            self.assertEqual(out["problems"], [])
            made.append([(root / "reports" / f).read_bytes() for f in ("watch-plan.json", "watch.md", "watch-trades.csv")])
        self.assertEqual(*made)

    def test_the_real_watch_is_untouched(self):
        plan = json.loads((ROOT / "reports" / "watch-plan.json").read_text())
        self.assertEqual(watch.code_hash(ROOT), plan["code_hash"])
        for name, r in plan["rules"].items():
            self.assertEqual(R.load(ROOT / "strategies" / f"{name}.py").hash, r["rule_hash"])


if __name__ == "__main__":
    unittest.main()
