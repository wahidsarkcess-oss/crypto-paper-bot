"""The owner's orders from the dashboard. Prices, issues and accounts here are all made up."""
import json
import os
import re
import unittest
from datetime import datetime, timezone
from unittest import mock

from backtest import files as F
from backtest.view import STEP, Candle
from bot import night, orders, page
from bot.hands import Hands
from bot.owner import act
from bot.runner import run
from data import fetch, store
from tests.fake import ROOT, project
from tests.test_bot import FUND, PRICES, S, at, feed, ready_project
from tests.test_trial import BUTTON, fresh

ME, OTHER = 101, 202
MIN = 60_000


def issue(n, title, t, user=ME, **more):
    made = datetime.fromtimestamp(t / 1000, timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    return {"number": n, "title": title, "user": {"id": user, "type": "User"}, "created_at": made, "comments": 0,
            "state": "open", "body": "ignored", **more}


def down(*a):
    raise store.DataError("no answer")


class OrdersTest(unittest.TestCase):
    n = 0

    def opened(self, coin=None):
        """A project whose trial has a trade open, and the candle it is in."""
        root = fresh()
        act(root, BUTTON)
        for i in range(300, 900):
            desk = run(root, at(i), feed(i))["desk"]
            for p in desk.positions:
                if (coin is None or p.coin == coin) and p.stop < PRICES[p.coin][i].o:
                    return root, i, p
        self.fail("no trade opened")

    def send(self, root, words, t, latest, minutes=down, **more):
        """One order, as the dashboard writes it."""
        self.n += 1
        code = f"T{self.n:05d}"
        got = orders.carry_out(root, [issue(self.n, f"Bot order {code}: {words}", t - MIN, **more)], ME, t, latest, minutes)
        return got[0] if got else None

    def state(self, root):
        return json.loads((root / "reports" / "state.json").read_text())

    def files(self, root):
        return {f: f.read_bytes() for f in root.rglob("*") if f.is_file()}

    def adds_up(self, root):
        s, a = self.state(root), page.collect(root, at(1000))["account"]
        self.assertAlmostEqual(1000 + sum(t["pnl"] for t in s["closed"]) + sum(t["pnl"] for t in a["open"]), a["equity"])

    # ------------------------------------------------------------ close
    def test_close_sells_that_trade_only_at_the_price_now(self):
        root, i, p = self.opened()
        others = [x for x in self.state(root)["desk"]["positions"] if (x["rule"], x["coin"]) != (p.rule, p.coin)]
        o = self.send(root, f"close {p.coin} {p.rule} {p.entry_t}", at(i) + 9 * MIN, feed(i))
        self.assertEqual(o["result"], "done", o)
        s = self.state(root)
        self.assertEqual(s["desk"]["positions"], others)
        t = s["closed"][-1]
        self.assertEqual((t["by_owner"], t["reason"]), ("closed", "closed by you"))
        price = PRICES[p.coin][i].o * (1 - S.slippage)
        self.assertAlmostEqual(t["exit"], price)
        self.assertAlmostEqual(t["pnl"], p.qty * price * (1 - S.fee) - p.paid)
        self.assertEqual(F.rows(root / "reports" / "trades.csv")[-1]["reason"], "closed by you")
        a = page.collect(root, at(i))["account"]
        self.assertEqual((a["closed"][0]["by_owner"], a["orders"][0]["text"]), ("closed", o["text"]))
        self.adds_up(root)
        again = self.send(root, f"close {p.coin} {p.rule} {p.entry_t}", at(i) + 10 * MIN, feed(i))
        self.assertEqual((again["result"], again["text"]), ("refused", "That trade is already closed."))

    def test_the_rule_waits_for_a_new_signal_after_a_close(self):
        root, i, p = self.opened()
        self.send(root, f"close {p.coin} {p.rule} {p.entry_t}", at(i) + MIN, feed(i))
        rule = next(r for r, _, _ in __import__("bot.trial", fromlist=["rules"]).rules(root)[0] if r.NAME == p.rule)
        settings = json.loads((root / "risk" / "paper_trial.json").read_text())["rules"][p.rule]["settings"]
        from backtest.view import Series, View
        series, gone = Series(p.coin, PRICES[p.coin], FUND[p.coin]), False
        for j in range(i + 1, i + 300):
            signal = rule.enter(View(series, j - 1), settings) is not None
            bought = any(f["side"] == "BUY" and (f["rule"], f["coin"]) == (p.rule, p.coin) for f in run(root, at(j), feed(j))["fills"])
            if bought:
                self.assertTrue(gone)                    # only after the signal had gone away once
                break
            gone = gone or not signal
        else:
            self.fail("it never bought again")

    # ------------------------------------------------------------ stop and target
    def test_the_stop_only_moves_closer(self):
        root, i, p = self.opened()
        now, ask = PRICES[p.coin][i].o, f"sell {p.coin} {p.rule} {p.entry_t}"
        before = self.state(root)["desk"]["positions"]
        for words, why in ((f"stop {p.stop * 0.99:.2f} target keep", "only move up"), (f"stop {now * 1.01:.2f} target keep", "at or below your stop"),
                           (f"stop keep target {now * 0.99:.2f}", "at or above your target"), (f"stop {(p.stop + now) / 2:.2f} target {now * 0.9:.2f}", "target")):
            o = self.send(root, f"{ask} {words}", at(i) + MIN, feed(i))
            self.assertEqual(o["result"], "refused")
            self.assertIn(why, o["text"])
            self.assertEqual(self.state(root)["desk"]["positions"], before)
        up, high = round((p.stop + now) / 2, 2), round(now * 1.5, 2)
        self.assertEqual(self.send(root, f"{ask} stop {up:.2f} target {high:.2f}", at(i) + MIN, feed(i))["result"], "done")
        q = next(x for x in self.state(root)["desk"]["positions"] if (x["rule"], x["coin"]) == (p.rule, p.coin))
        self.assertEqual((q["stop"], q["target"], q["qty"], q["planned_loss"]), (up, high, p.qty, p.planned_loss))
        shown = next(x for x in page.collect(root, at(i))["account"]["open"] if x["id"] == p.entry_t and x["coin"] == p.coin and x["rule"] == p.rule)
        self.assertTrue(shown["changed"])
        self.assertIn("no target", self.send(root, f"{ask} stop keep target none", at(i) + 2 * MIN, feed(i))["text"])

    def moved(self, low, minutes):
        """The stop is moved up two hours into a candle that ends with the given low."""
        root, i, p = self.opened()
        c = PRICES[p.coin][i]
        up, t = round((p.stop + c.o) / 2, 2), at(i) + STEP // 2
        self.assertEqual(self.send(root, f"sell {p.coin} {p.rule} {p.entry_t} stop {up:.2f} target keep", t, feed(i))["result"], "done")
        prices = {k: list(v) for k, v in PRICES.items()}
        prices[p.coin][i] = Candle(c.t, c.o, max(c.o, up * 1.02), low(p, up), up * 1.01, 1.0)
        return root, p, up, run(root, at(i + 1), feed(i + 1, prices), minutes(t, up))

    def test_a_low_from_before_the_change_does_not_count(self):
        flat = lambda t, up: lambda coin, a, b: [Candle(t + k * MIN, up * 1.01, up * 1.02, up * 1.005, up * 1.01, 1) for k in range(120)]
        root, p, up, out = self.moved(lambda p, up: (p.stop + up) / 2, flat)
        self.assertFalse([f for f in out["fills"] if f["side"] == "SELL" and (f["coin"], f["rule"]) == (p.coin, p.rule) and "stop" in f["reason"]])

    def test_a_low_after_the_change_does(self):
        dip = lambda t, up: lambda coin, a, b: [Candle(t + k * MIN, up * 1.01, up * 1.02, up * (0.99 if k == 60 else 1.005), up * 1.01, 1) for k in range(120)]
        root, p, up, out = self.moved(lambda p, up: up * 0.99, dip)
        f = next(f for f in out["fills"] if (f["coin"], f["rule"]) == (p.coin, p.rule))
        self.assertAlmostEqual(f["price"], up * (1 - S.slippage))
        self.assertIn("after you changed", f["reason"])
        t = next(t for t in self.state(root)["closed"] if (t["coin"], t["rule"], t["entry_t"]) == (p.coin, p.rule, p.entry_t))
        self.assertEqual((t["by_owner"], t["reason"]), ("changed", "stop"))
        self.assertEqual(self.state(root)["owner"]["changed"], {})
        self.adds_up(root)

    def test_without_minute_prices_only_the_last_price_counts(self):
        root, p, up, out = self.moved(lambda p, up: up * 0.99, lambda t, up: down)
        self.assertFalse([f for f in out["fills"] if (f["coin"], f["rule"]) == (p.coin, p.rule) and "stop" in f["reason"]])
        self.assertTrue(any("no minute prices" in n for n in out["notes"]))

    def test_an_order_cannot_dodge_a_stop_that_was_already_hit(self):
        root, i, p = self.opened()
        j = i + 1
        while (p.rule, p.coin, p.entry_t) in {(x.rule, x.coin, x.entry_t) for x in run(root, at(j), feed(j))["desk"].positions}:
            q, c = next(x for x in self.state(root)["desk"]["positions"] if (x["rule"], x["coin"]) == (p.rule, p.coin)), PRICES[p.coin][j]
            if q["stop"] < c.o:
                break
            j += 1

        def dipped(coin, now):
            cs, fund, notes = feed(j)(coin, now)
            last = cs[-1]
            return (cs[:-1] + [last._replace(l=p.stop * 0.99)] if coin == p.coin else cs), fund, notes
        o = self.send(root, f"close {p.coin} {p.rule} {p.entry_t}", at(j) + 60 * MIN, dipped)
        self.assertEqual(o["result"], "refused")
        t = self.state(root)["closed"][-1]
        self.assertAlmostEqual(t["exit"], p.stop * (1 - S.slippage))
        self.assertNotIn("by_owner", t)

    # ------------------------------------------------------------ pause, stop, resume
    def test_pause_blocks_buys_and_leaves_sales_alone(self):
        root, i, _ = self.opened()
        self.assertEqual(self.send(root, "pause", at(i) + MIN, feed(i))["result"], "done")
        self.assertTrue(page.collect(root, at(i))["account"]["paused"])
        sides = [f["side"] for j in range(i + 1, i + 250) for f in run(root, at(j), feed(j))["fills"]]
        self.assertGreater(len(sides), 0)
        self.assertEqual(set(sides), {"SELL"})
        self.assertEqual(self.state(root)["desk"]["positions"], [])
        self.send(root, "unpause", at(i + 249) + MIN, feed(i + 249))
        self.assertIn("BUY", [f["side"] for j in range(i + 250, i + 400) for f in run(root, at(j), feed(j))["fills"]])

    def test_stop_sells_all_and_resume_goes_on(self):
        root, i, _ = self.opened()
        self.assertEqual(self.send(root, "stop", at(i) + MIN, feed(i))["result"], "done")
        s = self.state(root)
        self.assertEqual(s["desk"]["positions"], [])
        self.assertEqual({t["by_owner"] for t in s["closed"] if t["reason"] == "STOP switch"}, {"closed"})
        self.assertEqual([f for j in range(i + 1, i + 60) for f in run(root, at(j), feed(j))["fills"]], [])
        self.assertEqual(self.send(root, "stop", at(i + 59) + MIN, feed(i + 59))["text"], "The stop was already on.")
        self.send(root, "resume", at(i + 59) + 2 * MIN, feed(i + 59))
        self.assertFalse((root / "STOP.flag").exists())
        self.assertTrue([f for j in range(i + 60, i + 200) for f in run(root, at(j), feed(j))["fills"]])
        self.adds_up(root)

    def test_the_risk_wall_is_not_the_owner(self):
        root, i, _ = self.opened()
        (root / "STOP.flag").write_text("The Risk Wall stopped the bot\n")
        run(root, at(i) + MIN, feed(i))
        self.assertFalse([t for t in self.state(root)["closed"] if "by_owner" in t])

    def test_when_prices_do_not_load(self):
        root, i, p = self.opened()
        before = self.state(root)
        self.assertIsNone(self.send(root, f"close {p.coin} {p.rule} {p.entry_t}", at(i) + MIN, down))
        self.assertIsNone(self.send(root, f"close {p.coin} {p.rule} {p.entry_t}", at(i + 3), feed(i)))     # old prices
        self.assertEqual((self.state(root), orders.book(root)), (before, []))
        self.assertIn("next check", self.send(root, "stop", at(i) + MIN, down)["text"])
        self.assertTrue((root / "STOP.flag").exists())
        self.assertEqual(run(root, at(i) + 2 * MIN, feed(i))["desk"].positions, [])

    # ------------------------------------------------------------ who may order, and what
    def test_an_order_from_anyone_else_does_nothing(self):
        root, i, p = self.opened()
        before = self.files(root)
        for words in (f"close {p.coin} {p.rule} {p.entry_t}", "stop", "pause", "nonsense"):
            self.assertIsNone(self.send(root, words, at(i) + MIN, feed(i), user=OTHER))
            self.assertIsNone(self.send(root, words, at(i) + MIN, feed(i), pull_request={}))
            self.assertIsNone(self.send(root, words, at(i) + MIN, feed(i), performed_via_github_app={"slug": "claude"}))
        said = []
        with mock.patch.dict(os.environ, {"GITHUB_REPOSITORY_OWNER": "me"}):
            orders.answer(root, [issue(1, "Bot order AAAAAA: stop", at(i), user=OTHER)], ME, lambda *a: said.append(a))
        self.assertEqual((self.files(root), said), (before, []))

    def test_only_the_known_words_are_orders(self):
        good = {"close BTC month_trend 1798416397884", "sell ETH surge 1798416397884 stop 1500 target none", "pause", "unpause", "stop", "resume",
                "sell BTC breakout 1798416397884 stop keep target 52000.50"}
        for w in good:
            self.assertIsNotNone(orders.read("Bot order AB12CD: " + w)[1], w)
        for w in ("", "Stop", "stop ", "stop; rm -rf /", "stop\n", "start-paper-trial", "approve-limits", "close DOGE surge 1798416397884",
                  "close BTC month_trend", "close BTC ../x 1798416397884", "sell BTC surge 1798416397884 stop keep target keep",
                  "sell BTC surge 1798416397884 stop -5 target none", "sell BTC surge 1798416397884 stop 1e9 target none",
                  "sell BTC surge 1798416397884 stop 0 target none", "sell BTC surge 1798416397884 stop nan target none", "$(stop)", "ｓtop",
                  "close BTC surge １７９８４１６３９７８８４", "buy BTC"):
            self.assertIsNone(orders.read("Bot order AB12CD: " + w)[1], w)
        self.assertEqual(orders.read("Bot order ab12cd: stop"), (None, None))
        root, i, _ = self.opened()
        before = self.state(root)
        o = self.send(root, "sell everything", at(i) + MIN, feed(i))
        self.assertEqual((o["result"], self.state(root)), ("refused", before))
        self.assertEqual(orders.carry_out(root, [issue(900, "A note to myself", at(i))], ME, at(i) + MIN, feed(i)), [])

    def test_no_order_runs_twice(self):
        root, i, p = self.opened()
        one = issue(7, "Bot order ZZZZZZ: pause", at(i))
        self.assertEqual(len(orders.carry_out(root, [one], ME, at(i) + MIN, feed(i))), 1)
        before = self.files(root)
        self.assertEqual(orders.carry_out(root, [one], ME, at(i) + 2 * MIN, feed(i)), [])
        self.assertEqual(self.files(root), before)
        twin = orders.carry_out(root, [issue(8, one["title"], at(i))], ME, at(i) + 3 * MIN, feed(i))
        self.assertIn("already answered", twin[0]["text"])

    def test_several_go_oldest_first_and_an_old_one_is_dropped(self):
        root, i, p = self.opened()
        got = orders.carry_out(root, [issue(5, "Bot order AAAAA2: unpause", at(i)), issue(4, "Bot order AAAAA1: pause", at(i))], ME, at(i) + MIN, feed(i))
        self.assertEqual([o["id"] for o in got], [4, 5])
        self.assertIsNone(self.state(root)["owner"]["paused"])
        late = orders.carry_out(root, [issue(6, "Bot order AAAAA3: pause", at(i) - 7 * STEP)], ME, at(i) + MIN, feed(i))
        self.assertIn("more than a day", late[0]["text"])
        self.assertEqual(orders.carry_out(root, [issue(9, "Bot order AAAAA4: stop", at(i) - 7 * STEP)], ME, at(i) + MIN, feed(i))[0]["result"], "done")

    # ------------------------------------------------------------ GitHub
    def test_reading_and_answering_on_github(self):
        root, i, _ = self.opened()
        mine, said = issue(3, "Bot order AAAAAA: pause", at(i)), []

        def web(path, body=None, method=None):
            said.append((path, body, method))
            return [] if "?" in path else mine
        with mock.patch.dict(os.environ, {"GITHUB_REPOSITORY_OWNER": "me", "ISSUE": "3"}):
            found = orders.waiting(web)
        self.assertEqual(found, [mine])                  # not in the list yet, so asked for by number
        orders.answer(root, found, ME, web)
        self.assertEqual(len(said), 2)                   # nothing is answered before it is done
        orders.carry_out(root, found, ME, at(i) + MIN, feed(i))
        orders.answer(root, found, ME, web)
        self.assertIn("**Done.** Buying is paused.", said[2][1]["body"])
        self.assertEqual((said[3][0], said[3][1]["state"], said[3][2]), ("issues/3", "closed", "PATCH"))
        orders.answer(root, [mine | {"comments": 1}], ME, web)
        self.assertEqual(len(said), 5)                   # closed again, but not answered again

    def test_the_workflow_guards(self):
        text = (ROOT / ".github" / "workflows" / "orders.yml").read_text()
        self.assertIn("github.event.issue.user.id == github.repository_owner_id", text)
        for word in ("issue.title }}", "issue.body", "pull_request_target", "issue_comment"):
            self.assertNotIn(word, text)
        for name in ("orders", "bot", "night"):
            t = (ROOT / ".github" / "workflows" / f"{name}.yml").read_text()
            self.assertRegex(t, r"group: bot\n")
            self.assertIn("with: {ref: main}", t)

    def test_minute_prices(self):
        asked = []

        def web(url):
            asked.append(url)
            if "klines" in url:
                raise store.DataError("no")
            return json.dumps({"error": [], "result": {"X": [[60 * k, "1", "3", "1", "2", "0", "5", 1] for k in range(10)], "last": 1}}).encode()
        self.assertEqual([c.t for c in fetch.minutes("BTC", 90_000, 300_000, web)], [120_000, 180_000, 240_000])
        self.assertIn("interval=1m", asked[0])
        self.assertEqual(fetch.minutes("ETH", 0, 9, lambda u: json.dumps([[0, "1", "2", "1", "2", "3", 0]]).encode()), [Candle(0, 1, 2, 1, 2, 3)])

    # ------------------------------------------------------------ everything else stays as it was
    def test_the_old_records_still_load(self):
        """The account that was running before orders existed has no "owner" part."""
        root, i, _ = self.opened()
        path = root / "reports" / "state.json"
        s = json.loads(path.read_text())
        self.assertEqual(s.pop("owner"), Hands().save())
        path.write_text(json.dumps(s))
        a = page.collect(root, at(i))["account"]
        self.assertEqual((a["paused"], a["orders"], a["open"][0]["changed"]), (None, [], False))
        run(root, at(i + 1), feed(i + 1))

    def test_the_owners_sales_are_not_held_against_a_rule(self):
        root, _ = ready_project()
        t = {"rule": "breakout", "r": -0.9, "costs": 1, "qty": 1, "entry": 250, "by_owner": "closed"}
        F.write_json(root / "reports" / "state.json", {"closed": [t] * 12, "equity": 950, "started": "", "updated": "", "desk": {"positions": []}})
        self.assertIn("too few", night.review(root)[0][1])


if __name__ == "__main__":
    unittest.main()
