"""Every limit is tested with an order that breaks it."""
import math
import unittest
from dataclasses import replace

from risk.approve import approve, is_approved
from risk.settings import load
from risk.wall import Account, Order, Wall
from tests.fake import ROOT, project

S = load(ROOT)
GOOD = Order("trend", "BTC", 50_000.0, 48_500.0)
ACC = Account(equity=1000, cash=1000, open_trades=(), day_start_equity=1000, peak_equity=1000,
              worst_test_drawdown=0.04)


class WallTest(unittest.TestCase):
    def setUp(self):
        self.w = Wall(S)

    def blocked(self, words, order=GOOD, **acc):
        d = self.w.review(order, replace(ACC, **acc))
        self.assertFalse(d.ok, "a bad order got through")
        self.assertIn(words, d.reason)
        self.assertEqual(d.qty, 0)

    def test_owner_settings(self):
        self.assertEqual((S.markets, S.timeframe, S.paper_money, S.risk_per_trade), (("BTC", "ETH"), "4h", 1000, 0.005))
        self.assertEqual((S.max_open_trades, S.daily_loss_stop, S.freeze_multiple), (3, 0.02, 1.5))

    def test_good_order_loses_at_most_five_dollars_with_costs(self):
        d = self.w.review(GOOD, ACC)
        self.assertTrue(d.ok)
        sold = d.qty * GOOD.stop * (1 - S.slippage) * (1 - S.fee)
        paid = d.qty * GOOD.price * (1 + S.fee)
        self.assertAlmostEqual(paid - sold, 5.0, places=6)

    def test_wider_stop_means_smaller_trade(self):
        near = self.w.review(GOOD, ACC).qty
        far = self.w.review(replace(GOOD, stop=45_000.0), ACC).qty
        self.assertLess(far, near)

    def test_never_borrows(self):
        d = self.w.review(replace(GOOD, stop=49_990.0), replace(ACC, cash=300))
        self.assertTrue(d.ok)
        self.assertLessEqual(d.qty * GOOD.price * (1 + S.fee), 300 + 1e-9)

    def test_no_stop(self):
        for stop in (None, 0, -5, math.nan, math.inf, True):
            self.blocked("no stop", replace(GOOD, stop=stop))

    def test_stop_on_wrong_side(self):
        self.blocked("not below", replace(GOOD, stop=50_000.0))
        self.blocked("not below", replace(GOOD, stop=51_000.0))

    def test_bad_price(self):
        for price in (0, -1, math.nan, math.inf):
            self.blocked("price is not usable", replace(GOOD, price=price))

    def test_over_size(self):
        self.blocked("over the limit", replace(GOOD, requested_qty=1.0))
        self.blocked("not usable", replace(GOOD, requested_qty=math.nan))

    def test_too_small(self):
        self.blocked("too small", cash=5)

    def test_other_market(self):
        self.blocked("not in your settings", replace(GOOD, coin="DOGE"))

    def test_fourth_trade(self):
        self.blocked("most open trades", open_trades=(("a", "BTC"), ("b", "BTC"), ("c", "ETH")))

    def test_same_trade_twice(self):
        self.blocked("already", open_trades=(("trend", "BTC"),))

    def test_daily_stop(self):
        self.blocked("daily loss", equity=980)
        self.assertTrue(self.w.review(GOOD, replace(ACC, equity=980.01)).ok)

    def test_drawdown_freeze(self):
        self.blocked("freeze", equity=940, day_start_equity=940)          # 6% = 1.5 x 4%
        self.assertTrue(self.w.review(GOOD, replace(ACC, equity=941, day_start_equity=941)).ok)

    def test_needs_a_tested_drawdown(self):
        for x in (None, 0, math.nan):
            self.blocked("tested drawdown", worst_test_drawdown=x)

    def test_kill_switch_beats_everything(self):
        self.blocked("STOP.flag", stop_flag=True)

    def test_changed_risk_folder(self):
        self.blocked("changed since", limits_approved=False)

    def test_unusable_account(self):
        self.blocked("not usable", equity=math.nan)
        self.blocked("not usable", equity=-1)


class SettingsTest(unittest.TestCase):
    def edit(self, old, new):
        root = project()
        f = root / "risk" / "setup.toml"
        text = f.read_text()
        self.assertIn(old, text)
        f.write_text(text.replace(old, new))
        return root

    def test_unsafe_settings_are_refused(self):
        for old, new in (('mode = "paper"', 'mode = "live"'), ("risk_per_trade_pct = 0.5", "risk_per_trade_pct = 5"),
                         ("max_open_trades = 3", "max_open_trades = 50"), ("min_t_stat = 3.0", "min_t_stat = 0.5"),
                         ("daily_loss_stop_pct = 2.0", "daily_loss_stop_pct = 40"), ('["BTC", "ETH"]', '["BTC", "DOGE"]')):
            with self.assertRaises(ValueError, msg=new):
                load(self.edit(old, new))

    def test_a_change_is_noticed_until_approved(self):
        root = self.edit("risk_per_trade_pct = 0.5", "risk_per_trade_pct = 1.0")
        self.assertFalse(is_approved(root))
        approve(root)
        self.assertTrue(is_approved(root))
        (root / "risk" / "wall.py").write_text("# gone\n")
        self.assertFalse(is_approved(root))
