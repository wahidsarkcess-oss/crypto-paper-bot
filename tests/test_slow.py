"""The slow Bitcoin rule. Every price here is made up."""
import json
import math
import random
import re
import unittest
from datetime import datetime, timezone

from backtest import files as F
from backtest.view import Candle
from bot import page, slow
from bot.runner import run
from bot.slow import DAY, WEEK, monday
from data.store import DataError
from tests.fake import ROOT, project
from tests.test_bot import at, feed, ready_project

HOUR, MIN = 3600_000, 60_000


def ms(text):
    return int(datetime.strptime(text, "%Y-%m-%d %H:%M").replace(tzinfo=timezone.utc).timestamp() * 1000)


START = ms("2026-12-28 11:00")
MON = ms("2026-12-28 00:00")


def prices(seed=3, days=1500, swing=0.03, wave=0.004):
    """{day: candle} from 210 days before the start week, wandering up and down for months at a time."""
    rng, out, p = random.Random(seed), {}, 50_000.0
    for i in range(days):
        o = p * math.exp(rng.gauss(0, 0.002))
        p = o * math.exp(rng.gauss(0, swing) + wave * math.sin(i / 60))
        out[MON - 210 * DAY + i * DAY] = Candle(MON - 210 * DAY + i * DAY, o, max(o, p) * 1.01, min(o, p) * 0.99, p, 1.0)
    return out


def flat(level_before, level_after, days=600):
    """One price until the start week, another from then on. Slightly wobbly so closes differ from the average."""
    return {t: Candle(t, x, x, x, x, 1.0) for i in range(days) for t in [MON - 210 * DAY + i * DAY]
            for x in [level_before if t < MON else level_after]}


class Source:
    def __init__(self, days, start_price=None):
        self.days, self.start_price, self.down, self.hide = days, start_price, False, set()

    def daily(self, coin, start_ms, now_ms):
        """What a price source shows at that moment: today's candle is still running."""
        if self.down:
            raise DataError("no answer")
        out = {t: c for t, c in self.days.items() if start_ms <= t <= now_ms and t not in self.hide}
        today = now_ms // DAY * DAY
        if today in out:
            c, part = out[today], (now_ms - today) / DAY
            out[today] = c._replace(c=c.o + (c.c - c.o) * part)
        return dict(sorted(out.items())[:1000]), "made up"

    def minutes(self, coin, a, b):
        if self.down:
            raise DataError("no answer")
        p = self.start_price or self.days[a // DAY * DAY].o
        return [Candle(a, p, p, p, p, 1.0)]


class SlowTest(unittest.TestCase):
    def begin(self):
        root = project()
        slow.make_plan(root, START, START - HOUR)
        return root

    def check(self, root, now, s):
        return slow.update(root, now, s.daily, s.minutes)

    def core(self, state):
        return {k: v for k, v in state.items() if k not in ("checked", "now", "problem")}

    # ------------------------------------------------------------ terms and start
    def test_terms_are_written_once_and_before_the_start(self):
        root = self.begin()
        with self.assertRaises(RuntimeError):
            slow.make_plan(root, START + DAY, START)
        with self.assertRaises(RuntimeError):
            slow.make_plan(project(), START, START)
        plan = json.loads((root / "reports" / slow.PLAN).read_text())
        self.assertEqual(plan["looks"], ["2027-12-27 00:00", "2028-12-25 00:00", "2029-12-24 00:00"])
        self.assertEqual(plan["code_hash"], slow.code_hash())

    def test_nothing_happens_without_terms_or_before_the_start(self):
        s = Source(prices())
        self.assertIsNone(self.check(project(), START + DAY, s))
        root = self.begin()
        self.assertIsNone(self.check(root, START - 1, s))
        self.assertFalse((root / "reports" / slow.STATE).exists())
        self.assertIsNone(slow.for_page(root)["now"])

    def test_both_start_together_at_one_price_and_pay_the_same_cost(self):
        days = prices()
        for t in range(10):                                   # the days before the start are high
            days[MON - (t + 1) * DAY] = days[MON - (t + 1) * DAY]._replace(o=9e5, c=9e5, h=9e5, l=9e5)
        x = self.check(self.begin(), START + MIN, Source(days, 48_000.0))
        self.assertTrue(all(q["btc"] for q in x["quarters"]))
        self.assertAlmostEqual(math.fsum(q["btc"] for q in x["quarters"]), x["hold"]["btc"])
        self.assertAlmostEqual(x["hold"]["btc"], 1000 * 0.998 / 48_000)
        self.assertAlmostEqual(x["costs"], 2.0)
        self.assertAlmostEqual(x["hold_cost"], 2.0)
        self.assertEqual(x["history"][0][1:], [998.0, 998.0])

    def test_under_the_average_it_waits_in_cash(self):
        days = flat(50_000.0, 40_000.0)
        days[MON - DAY] = Candle(MON - DAY, 4e4, 4e4, 4e4, 4e4, 1.0)
        x = self.check(self.begin(), START + 5 * HOUR, Source(days))
        self.assertEqual([q["usd"] for q in x["quarters"]], [250.0] * 4)
        self.assertEqual((x["trades"], x["costs"], x["now"]["rule"]), ([], 0.0, 1000.0))
        self.assertAlmostEqual(x["now"]["hold"], 998.0)
        self.assertFalse(x["choices"][0]["above"])

    # ------------------------------------------------------------ each week
    def test_one_quarter_a_week_and_each_is_held_four_weeks(self):
        root, s = self.begin(), Source(prices())
        x = self.check(root, MON + 9 * WEEK + HOUR, s)
        self.assertEqual([c["quarters"] for c in x["choices"]], [[1, 2, 3, 4], [2], [3], [4], [1], [2], [3], [4], [1], [2]])
        self.assertEqual([c["week"] for c in x["choices"]][:3], ["2026-12-28", "2027-01-04", "2027-01-11"])
        self.assertEqual([c["day"] for c in x["choices"]][:3], ["2026-12-27", "2027-01-03", "2027-01-10"])
        for c in x["choices"][1:]:
            self.assertEqual(c["price"], s.days[ms(c["week"] + " 00:00")].o)

    def test_a_choice_never_uses_a_later_price(self):
        a, b = self.begin(), self.begin()
        days = prices()
        changed = {t: (c if t < MON + WEEK else c._replace(c=c.o * 5, h=c.o * 6)) for t, c in days.items()}
        x = self.check(a, MON + WEEK + HOUR, Source(days))
        y = self.check(b, MON + WEEK + HOUR, Source(changed))
        self.assertEqual(x["choices"], y["choices"])
        self.assertEqual(x["quarters"], y["quarters"])

    def test_late_missed_and_repeated_runs_give_the_same_account(self):
        s, end = Source(prices()), START + 700 * DAY
        once = self.core(self.check(self.begin(), end, s))
        for seed in range(3):
            rng, root, t = random.Random(seed), self.begin(), START
            while t < end:
                self.check(root, t, s)
                if rng.random() < 0.3:
                    self.check(root, t, s)                                     # again, at the same moment
                t += int(rng.choice((0.1, 0.17, 0.5, 3, 9, 40)) * DAY)
            self.assertEqual(self.core(self.check(root, end, s)), once)
        self.assertGreater(len(once["trades"]), 8)
        self.assertEqual({t["side"] for t in once["trades"]}, {"BUY", "SELL"})
        self.assertEqual(len({c["week"] for c in once["choices"]}), len(once["choices"]))
        self.assertEqual(len({h[0] for h in once["history"]}), len(once["history"]))

    def test_the_same_week_is_never_traded_twice(self):
        root, s = self.begin(), Source(prices())
        week = MON + WEEK
        first = self.check(root, week + 11 * MIN, s)
        for h in range(1, 24 * 7):
            again = self.check(root, week + h * HOUR, s)
        self.assertEqual((again["trades"], again["choices"], again["quarters"]), (first["trades"], first["choices"], first["quarters"]))

    def test_the_sums_match_a_second_way_of_working_them_out(self):
        s, end = Source(prices(seed=8)), MON + 100 * WEEK + 5 * HOUR
        x = self.check(self.begin(), end, s)
        d, total, cost = s.days, 0.0, 0.0
        for part in range(4):
            value, inside = 250.0, False
            price_in = None
            for w in [0] + [w for w in range(1, 101) if w % 4 == part]:
                t = MON + w * WEEK
                closes = [d[t - i * DAY].c for i in range(1, 201)]
                want, p = closes[0] > sum(closes) / 200, d[t].o
                if want and not inside:
                    cost += value * 0.002
                    value, price_in, inside = value * 0.998, p, True
                elif inside and not want:
                    cost += value * p / price_in * 0.002
                    value, inside = value * p / price_in * 0.998, False
            total += value * (x["now"]["price"] / price_in if inside else 1)
        self.assertAlmostEqual(x["now"]["rule"], total, places=6)
        self.assertAlmostEqual(x["costs"], cost, places=6)
        self.assertAlmostEqual(x["now"]["hold"], 998 * x["now"]["price"] / d[MON].o, places=6)

    # ------------------------------------------------------------ trouble
    def test_no_prices_means_wait_and_then_catch_up(self):
        root, s = self.begin(), Source(prices())
        s.down = True
        self.assertIsNone(self.check(root, START + MIN, s))
        self.assertFalse((root / "reports" / slow.STATE).exists())
        s.down = False
        x = self.check(root, START + 2 * DAY, s)
        s.down = True
        y = self.check(root, MON + WEEK + HOUR, s)
        self.assertEqual((y["quarters"], y["now"], y["problem"]), (x["quarters"], x["now"], "no answer"))
        s.down = False
        z = self.check(root, MON + 2 * WEEK, s)
        self.assertIsNone(z["problem"])
        self.assertEqual(self.core(z), self.core(self.check(self.begin(), MON + 2 * WEEK, s)))

    def test_a_missing_day_makes_it_wait_not_guess(self):
        root, s = self.begin(), Source(prices())
        s.hide = {MON + 3 * DAY}
        x = self.check(root, MON + 2 * WEEK, s)
        self.assertIn("2026-12-31", x["problem"])
        self.assertEqual(len(x["choices"]), 1)
        self.assertIsNotNone(slow.for_page(root))           # the page can still be made
        s.hide = {MON - 50 * DAY}
        self.assertIsNone(self.check(self.begin(), START + HOUR, s))
        s.hide = set()
        self.assertEqual(self.core(self.check(root, MON + 2 * WEEK, s)), self.core(self.check(self.begin(), MON + 2 * WEEK, s)))

    def test_a_changed_program_is_reported(self):
        root = self.begin()
        path = root / "reports" / slow.PLAN
        path.write_text(path.read_text().replace(slow.code_hash(), "0" * 16))
        self.assertTrue(self.check(root, START + HOUR, Source(prices()))["code_changed"])

    # ------------------------------------------------------------ the answer
    def judged(self, *pairs):
        plan = {"cost_each_way": 0.002, "look_weeks": [52, 104, 156], "money": 1000.0}
        state = {"looks": []}
        for week, (rule, hold) in zip(plan["look_weeks"], pairs):
            state |= {"quarters": [{"usd": rule, "btc": 0.0}], "hold": {"usd": hold, "btc": 0.0}}
            slow.look(state, plan, week, MON + week * WEEK, 1.0)
        return [x["answer"] for x in state["looks"]]

    def test_the_answer_comes_only_on_the_last_date(self):
        self.assertEqual(self.judged((900, 800), (1200, 1300), (1400, 1300)), [None, None, "YES"])
        self.assertEqual(self.judged((900, 800), (1200, 1100), (1300, 1300)), [None, None, "NO"])     # level
        self.assertEqual(self.judged((900, 1000), (900, 1000), (1400, 1300))[-1], "NO")               # ahead once
        self.assertEqual(self.judged((900, 800), (900, 800), (950, 700))[-1], "NO")                   # lost money

    def test_the_looks_happen_on_their_dates_however_late_the_run(self):
        s = Source(prices(days=1400))
        x = self.check(self.begin(), MON + 104 * WEEK + 3 * DAY, s)
        self.assertEqual([l["date"] for l in x["looks"]], ["2027-12-27", "2028-12-25"])
        self.assertAlmostEqual(x["looks"][0]["hold"], x["hold"]["btc"] * s.days[MON + 52 * WEEK].o * 0.998)

    # ------------------------------------------------------------ prices from outside
    def test_reads_binance_and_falls_back_to_kraken(self):
        row = [MON, "10", "12", "9", "11", "5", 0]
        good = json.dumps([row, [MON + DAY, *row[1:]]]).encode()
        days, source = slow.daily("BTC", MON, MON + HOUR, lambda url: good)
        self.assertEqual((list(days), days[MON].c, source), ([MON], 11.0, "Binance"))
        kraken = json.dumps({"error": [], "result": {"X": [[MON // 1000, "10", "12", "9", "11", "10", "5", 1]], "last": 1}}).encode()

        def refused(url):
            if "binance" in url:
                raise DataError("HTTP 451")
            return kraken
        self.assertEqual(slow.daily("BTC", MON, MON + HOUR, refused)[1], "Kraken")
        for bad in (b"[]", b'{"code": 1}', b'{"error": ["x"]}', None):
            with self.assertRaises(DataError):
                slow.daily("BTC", MON, MON + HOUR, lambda url: bad)
        with self.assertRaises(DataError):
            slow.daily("BTC", MON, MON + HOUR, lambda url: json.dumps([[MON, "10", "9", "9", "11", "5"]]).encode())

    # ------------------------------------------------------------ apart from the bot
    def test_the_bot_trades_the_same_with_or_without_it(self):
        plain, _ = ready_project()
        both, _ = ready_project()
        slow.make_plan(both, START, START - HOUR)
        s = Source(prices())
        for i in range(300, 420):
            run(plain, at(i), feed(i))
            run(both, at(i), feed(i))
            self.check(both, START + (i - 300) * 4 * HOUR, s)
        for f in ("state.json", "trades.csv", "risk.log", "bot.log"):
            self.assertEqual((plain / "reports" / f).read_bytes(), (both / "reports" / f).read_bytes(), f)

    def test_the_stop_switch_leaves_it_alone(self):
        root, s = self.begin(), Source(prices())
        (root / "STOP.flag").write_text("x")
        self.assertEqual(len(self.check(root, MON + WEEK + HOUR, s)["choices"]), 2)

    def test_it_changes_only_its_own_file(self):
        root, s = self.begin(), Source(prices())
        before = {f: f.read_bytes() for f in root.rglob("*") if f.is_file()}
        self.check(root, MON + WEEK, s)
        after = {f: f.read_bytes() for f in root.rglob("*") if f.is_file()}
        self.assertEqual({f.name for f in after if after[f] != before.get(f)}, {slow.STATE})

    def test_the_page_shows_it_and_survives_a_broken_file(self):
        root, s = self.begin(), Source(prices())
        self.check(root, MON + 5 * WEEK + HOUR, s)
        d = page.collect(root, START)["slow"]
        self.assertEqual(d["next"], "2027-02-08 00:00")
        self.assertEqual([q["next"][:10] for q in d["quarters"]], ["2027-02-22", "2027-03-01", "2027-02-08", "2027-02-15"])
        (root / "reports" / slow.STATE).write_text("nonsense")
        d = page.collect(root, START)
        self.assertIn("broken", d["slow"])
        self.assertEqual(d["account"]["equity"], 1000)

    def test_long_history_is_thinned_but_keeps_its_ends(self):
        points = [[i] for i in range(1100)]
        got = slow.thin(points)
        self.assertLess(len(got), 260)
        self.assertEqual((got[0], got[-1], got[-100:]), ([0], [1099], points[-100:]))

    def test_the_written_terms_match_the_program(self):
        path = ROOT / "reports" / slow.PLAN
        if not path.exists():
            self.skipTest("the terms are not written yet")
        plan, words = json.loads(path.read_text()), (ROOT / "reports" / "slow-plan.md").read_text()
        for x in (plan["start"], *(d[:10] for d in plan["looks"]), "200 days", "0.20%", "$1,000"):
            self.assertIn(x, words)

    def test_the_workflow_runs_it_after_the_bot_is_saved(self):
        text = (ROOT / ".github" / "workflows" / "bot.yml").read_text()
        order = [text.index(x) for x in ("bot.runner", 'save.sh "Paper bot run"', "bot.orders answer", "bot.slow", 'save.sh "Slow rule"')]
        self.assertEqual(order, sorted(order))
        self.assertEqual(len(re.findall("continue-on-error: true", text[order[3]:])), 2)


if __name__ == "__main__":
    unittest.main()
