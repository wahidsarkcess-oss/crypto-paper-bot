import contextlib
import csv
import io
import json
import unittest
import zipfile

from backtest import files as F
from backtest import rules as R
from backtest.desk import simulate
from backtest.view import STEP, Candle, Series
from bot import night
from bot.owner import act
from bot.runner import active_rules, main, run
from data import check, fetch, scan, store
from risk.approve import approve, is_approved
from risk.settings import load
from risk.wall import Wall
from tests.fake import ROOT, START, funding, market, project

S = load(ROOT)
N = 1200
PRICES, FUND = market(N, 11), funding(N, 11)


def ready_project(name="breakout", worst_drop=0.5, allow=True, verdict="PASS"):
    """As if one rule had passed everything. For testing the bot only."""
    root = project()
    rule = R.load(root / "strategies" / f"{name}.py")
    F.add(root / "reports" / "winners.csv", F.WINNERS, [dict.fromkeys(F.WINNERS, "1") | {
        "rule": name, "rule_hash": rule.hash, "settings": json.dumps(R.choices(rule.GRID)[0]),
        "worst_drop": worst_drop, "mean_r": 0.3, "sd_r": 1.0, "cost_per_trade_pct": 0.4}])
    if verdict:
        F.add(root / "reports" / "verdicts.csv", F.VERDICTS, [{"rule": name, "date": "", "verdict": verdict, "reason": ""}])
    approve(root, name if allow else None)
    return root, rule


def feed(i, prices=PRICES, live=None):
    """What the price source shows just as candle i opens: closed candles, plus the running one."""
    def latest(coin, now_ms):
        c = prices[coin][i]
        now = live[coin] if live else c.o
        return prices[coin][:i] + [Candle(c.t, c.o, max(c.o, now), min(c.o, now), now, 1.0)], FUND[coin], []
    return latest


def with_crashes(prices):
    """The same prices with a heavy 8% fall now and then, so the panic rule has work to do."""
    out = {}
    for coin, cs in prices.items():
        out[coin], level = [], 1.0
        for i, c in enumerate(cs):
            o, hit = c.o * level, i % 50 == 25
            level *= 0.92 if hit else 1.0015
            x = c.c * level
            out[coin].append(Candle(c.t, o, max(o, x, c.h * level), min(o, x, c.l * level), x, c.v * (6 if hit else 1)))
    return out


def at(i):
    return START + i * STEP


class RunnerTest(unittest.TestCase):
    def test_paper_bot_trades_exactly_like_the_backtest(self):
        for name in R.names(ROOT):
            root, rule = ready_project(name)
            prices = with_crashes(PRICES) if name == "panic" else PRICES
            p, first, last = R.choices(rule.GRID)[0], 300, 750
            for i in range(first, last):
                run(root, at(i), feed(i, prices))
            series = {k: Series(k, c, FUND[k]) for k, c in prices.items()}
            want, _ = simulate(series, [(rule, p)], S, Wall(S), at(first - 1), at(last - 1))
            got = json.loads((root / "reports" / "state.json").read_text())["closed"]
            want = [t for t in want if t["reason"] != "end of test"]
            self.assertEqual(len(got), len(want), name)
            self.assertGreater(len(got), 0, name)
            for a, b in zip(got, want):
                self.assertEqual((a["coin"], a["entry_t"], a["exit_t"], a["reason"]), (b["coin"], b["entry_t"], b["exit_t"], b["reason"]))
                self.assertAlmostEqual(a["pnl"], b["pnl"], places=6)

    def test_no_allowed_rule_means_no_trades(self):
        for allow, verdict in ((False, "PASS"), (True, None), (True, "KILL")):
            root, _ = ready_project(allow=allow, verdict=verdict)
            for i in range(300, 400):
                out = run(root, at(i), feed(i))
            self.assertEqual(out["equity"], 1000)
            self.assertFalse((root / "reports" / "trades.csv").exists())

    def test_edited_rule_is_not_used(self):
        root, _ = ready_project()
        self.assertEqual(len(active_rules(root)[0]), 1)
        with open(root / "strategies" / "breakout.py", "a") as f:
            f.write("\n")
        self.assertEqual(active_rules(root)[0], [])

    def open_one(self, **k):
        root, _ = ready_project(**k)
        for i in range(300, 900):
            out = run(root, at(i), feed(i))
            if out["desk"].positions:
                return root, i, out["desk"].positions[0]
        self.fail("no trade opened")

    def test_running_twice_changes_nothing(self):
        root, i, _ = self.open_one()
        before = (root / "reports" / "trades.csv").read_text()
        run(root, at(i) + 60_000, feed(i))
        self.assertEqual((root / "reports" / "trades.csv").read_text(), before)

    def test_missed_runs_still_honour_the_stop(self):
        root, i, p = self.open_one()
        crash = {k: list(v) for k, v in PRICES.items()}
        c = crash[p.coin][i + 1]
        crash[p.coin][i + 1] = Candle(c.t, p.entry, p.entry, p.stop * 0.98, p.entry, c.v)
        out = run(root, at(i + 5), feed(i + 5, crash))
        sold = [f for f in out["fills"] if f["side"] == "SELL" and f["coin"] == p.coin][0]
        self.assertAlmostEqual(sold["price"], p.stop * (1 - S.slippage))
        self.assertEqual(sold["t"], at(i + 1))

    def test_stop_switch_closes_everything_and_blocks_new(self):
        root, i, _ = self.open_one()
        (root / "STOP.flag").write_text("")
        out = run(root, at(i) + 60_000, feed(i))
        self.assertEqual(out["desk"].positions, [])
        self.assertEqual(out["fills"][-1]["reason"], "STOP switch")
        for j in range(i + 1, i + 200):
            self.assertEqual(run(root, at(j), feed(j))["fills"], [])
        (root / "STOP.flag").unlink()
        self.assertTrue(any(run(root, at(j), feed(j))["fills"] for j in range(i + 200, i + 400 if i < 700 else 1190)))

    def test_deep_fall_freezes_the_bot_until_the_owner_clears_it(self):
        root, i, p = self.open_one(worst_drop=0.002)     # freeze at 0.3%
        fall = {p.coin: p.stop * 1.001}
        live = {k: fall.get(k, PRICES[k][i].o) for k in PRICES}
        low = {k: list(v) for k, v in PRICES.items()}
        c = low[p.coin][i]
        low[p.coin][i] = Candle(c.t, c.o, max(c.o, p.entry), p.stop * 1.0005, p.stop * 1.001, c.v)
        out = run(root, at(i + 1), feed(i + 1, low))
        self.assertTrue((root / "STOP.flag").exists())
        self.assertIn("Risk Wall", (root / "STOP.flag").read_text())
        self.assertEqual(out["desk"].positions, [])
        run(root, at(i + 2), feed(i + 2, low))
        (root / "STOP.flag").unlink()
        run(root, at(i + 3), feed(i + 3, low))
        self.assertFalse((root / "STOP.flag").exists())

    def test_changed_limits_stop_new_trades(self):
        root, _ = ready_project()
        f = root / "risk" / "setup.toml"
        f.write_text(f.read_text().replace("risk_per_trade_pct = 0.5", "risk_per_trade_pct = 2.0"))
        for i in range(300, 700):
            self.assertEqual(run(root, at(i), feed(i))["fills"], [])
        self.assertIn("BLOCKED", (root / "reports" / "risk.log").read_text())

    def test_old_prices_open_nothing(self):
        root, _ = ready_project()
        for i in range(300, 600):
            self.assertEqual(run(root, at(i + 3), feed(i))["fills"], [])

    def test_price_failure_changes_nothing(self):
        root, i, _ = self.open_one()
        before = (root / "reports" / "state.json").read_text()

        def down(coin, now):
            raise store.DataError("no answer")
        with self.assertRaises(store.DataError):
            run(root, at(i + 1), down)
        self.assertEqual((root / "reports" / "state.json").read_text(), before)

    def test_no_real_money_path(self):
        """Nothing in the code can log in to an exchange or send an order."""
        for f in [x for d in ("bot", "risk", "data", "backtest", "strategies") for x in (ROOT / d).glob("*.py")]:
            text = f.read_text().lower()
            for word in ("api_key", "apikey", "secret", "signature", "x-mbx", ".env", "/order", "hmac", "method=\"post\""):
                self.assertNotIn(word, text, f"{f.name} mentions {word}")


class OwnerTest(unittest.TestCase):
    def test_buttons(self):
        root, _ = ready_project(allow=False)
        act(root, "stop")
        self.assertTrue((root / "STOP.flag").exists())
        act(root, "resume")
        self.assertFalse((root / "STOP.flag").exists())
        for bad in ("trend", "", "../x"):
            with self.assertRaises(SystemExit):
                act(root, "allow-rule", bad)
        act(root, "allow-rule", "breakout")
        self.assertEqual(len(active_rules(root)[0]), 1)
        self.assertTrue(is_approved(root))


class FakeWeb:
    """Answers like the documented addresses do."""

    def __init__(self, prices, fund, refuse=()):
        self.prices, self.fund, self.refuse, self.asked = prices, fund, refuse, []

    def __call__(self, url):
        self.asked.append(url)
        for r in self.refuse:
            if r in url:
                raise store.DataError(f"{r} did not answer (HTTP 451)")
        coin = "BTC" if "BTC" in url or "XBT" in url else "ETH"
        if "klines" in url:
            start = int(url.split("startTime=")[1])
            page = [c for c in self.prices[coin] if c.t >= start][:1000]
            return json.dumps([[c.t, *map(str, c[1:]), c.t + STEP - 1, "0", 1, "0", "0", "0"] for c in page]).encode()
        if "OHLC" in url:
            page = self.prices[coin][-720:]
            return json.dumps({"error": [], "result": {"PAIR": [
                [c.t // 1000, str(c.o), str(c.h), str(c.l), str(c.c), "0", str(c.v), 5] for c in page], "last": 1}}).encode()
        if "fapi" in url:
            return json.dumps([{"symbol": "x", "fundingTime": t, "fundingRate": str(r)} for t, r in self.fund[coin][-1000:]]).encode()
        if "2020-01.zip" not in url:
            return None
        text, box = io.StringIO(), io.BytesIO()
        w = csv.writer(text)
        w.writerow(["calc_time", "funding_interval_hours", "last_funding_rate"])
        w.writerows([[t, 8, r] for t, r in self.fund[coin][:50]])
        with zipfile.ZipFile(box, "w") as z:
            z.writestr("x.csv", text.getvalue())
        return box.getvalue()


class FetchTest(unittest.TestCase):
    now = at(N) - STEP // 2                       # the last candle is still running

    def test_full_download_pages_and_drops_the_running_candle(self):
        root, web = project(), FakeWeb(PRICES, FUND)
        notes = fetch.download(root, S.markets, 0.3, self.now, web)
        got = store.load(root, "BTC", unseen=True)
        self.assertEqual(got.candles, PRICES["BTC"][:-1])
        self.assertEqual(got.funding, FUND["BTC"])
        self.assertIn("0 missing", notes[0])

    def test_price_check_report(self):
        root = project()
        prices = {k: v[:500] + v[503:] for k, v in PRICES.items()}
        notes = fetch.download(root, S.markets, 0.3, self.now, FakeWeb(prices, FUND))
        text = check.report(root, notes, self.now)
        self.assertIn(F.when(at(500)) + " (3)", text)
        self.assertIn("No rule was run", text)
        self.assertEqual(F.rows(root / "reports" / "trials.csv"), [])

    def test_blocked_funding_is_reported_not_invented(self):
        root = project()
        notes = fetch.download(root, S.markets, 0.3, self.now, FakeWeb(PRICES, FUND, ("fapi",)))
        self.assertTrue(any("no funding for this month" in n for n in notes))
        self.assertEqual(store.load(root, "ETH", unseen=True).funding, [])

    def test_monthly_funding_files(self):
        web = FakeWeb(PRICES, FUND)
        self.assertEqual(fetch.funding_files("ETH", 1583020800000 + STEP, web), FUND["ETH"][:50])   # Mar 1 2020
        self.assertEqual(len(web.asked), 2)

    def test_kraken_steps_in(self):
        cs, _, notes = fetch.latest("BTC", self.now, FakeWeb(PRICES, FUND, ("klines",)))
        self.assertEqual(cs, PRICES["BTC"][-720:])
        self.assertIn("used Kraken", notes[0])

    def test_rubbish_is_refused(self):
        for answer in (b"<html>", b'{"code": -1121}', None):
            with self.assertRaises(store.DataError):
                fetch.binance_candles("BTC", START, self.now, lambda url: answer)

    def test_runner_reports_an_error_instead_of_crashing(self):
        root = project()
        (root / "risk" / "setup.toml").write_text("nonsense")
        with contextlib.redirect_stdout(io.StringIO()):
            self.assertEqual(main(root), 1)
        self.assertIn("ERROR", (root / "reports" / "bot.log").read_text())


class NightTest(unittest.TestCase):
    def setUp(self):
        quiet = contextlib.redirect_stdout(io.StringIO())
        quiet.__enter__()
        self.addCleanup(quiet.__exit__, None, None, None)

    def test_whole_night(self):
        root, big = project(), market(4000, 21)
        web = FakeWeb(big, funding(4000, 21))
        now = at(4000)
        dl = lambda r, m, u, t: fetch.download(r, m, u, t, web)
        self.assertEqual(night.main(root, now, dl), 0)
        text = (root / "reports" / "brief.md").read_text()
        for name in R.names(ROOT):
            self.assertIn(name, text)
        self.assertIn("not a promise", text)
        tries = len(F.rows(root / "reports" / "trials.csv"))
        self.assertEqual(night.main(root, now + STEP, dl), 0)     # next night: nothing is tested twice
        self.assertEqual(len(F.rows(root / "reports" / "trials.csv")), tries)

    def test_brief_asks_for_approval_only_when_it_matters(self):
        root, _ = ready_project()
        self.assertNotIn("Approve limits", night.brief(root, at(1)))
        with open(root / "risk" / "setup.toml", "a") as f:
            f.write("# edited\n")
        self.assertIn("The risk folder changed", night.brief(root, at(1)))
        (root / "risk" / "APPROVED").unlink()
        self.assertIn("Press Approve limits", night.brief(root, at(1)))
        fresh = project()
        (fresh / "risk" / "APPROVED").unlink()
        self.assertNotIn("Approve limits", night.brief(fresh, at(1)))

    def test_failed_download_is_in_the_brief(self):
        def down(*a):
            raise store.DataError("no answer")
        root = project()
        self.assertEqual(night.main(root, at(10), down), 1)
        self.assertIn("PROBLEM", (root / "reports" / "brief.md").read_text())

    def test_same_idea_is_not_saved_twice(self):
        root = project()
        for i in range(400, 700, 5):
            scan.scan(root, {k: Series(k, c[:i], FUND[k]) for k, c in PRICES.items()}, at(i))
        ideas = [(r["market"], r["setup"]) for r in F.rows(root / "reports" / "ideas.csv")]
        self.assertEqual(len(ideas), len(set(ideas)))
        self.assertGreater(len(ideas), 3)

    def test_drift_is_flagged_and_nothing_is_changed(self):
        root, _ = ready_project()
        bad = {"rule": "breakout", "r": -0.9, "costs": 1, "qty": 1, "entry": 250}
        F.write_json(root / "reports" / "state.json", {"closed": [bad | {"r": -0.9 + i % 3 / 10} for i in range(12)],
                     "equity": 950, "started": "2026-12-24", "updated": "", "desk": {"positions": []}})
        self.assertIn("Pause breakout", night.review(root)[0][2])
        self.assertIn("Pause breakout", night.brief(root, at(1)))
        self.assertEqual(len(active_rules(root)[0]), 1)


if __name__ == "__main__":
    unittest.main()
