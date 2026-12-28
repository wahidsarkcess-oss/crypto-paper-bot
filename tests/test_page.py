import json
import re
import unittest

from backtest import files as F
from bot import page
from bot.runner import run
from tests.fake import ROOT, project
from tests.test_bot import at, feed, ready_project


class PageTest(unittest.TestCase):
    def test_a_new_project_shows_nothing_invented(self):
        d = page.collect(project(), at(1))
        self.assertEqual((d["account"]["open"], d["account"]["closed"], d["account"]["history"]), ([], [], []))
        self.assertEqual((d["account"]["equity"], d["watch"], d["tests"]), (1000, None, []))
        self.assertIsNone(d["runs"]["bot"]["last"])

    def test_account_matches_the_bots_own_record(self):
        root, _ = ready_project()
        for i in range(300, 700):
            run(root, at(i), feed(i))
            state = json.loads((root / "reports" / "state.json").read_text())
            if state["closed"] and state["desk"]["positions"]:
                break
        d = page.collect(root, at(i))["account"]
        self.assertEqual(d["equity"], state["equity"])
        self.assertEqual(d["closed_count"], len(state["closed"]))
        self.assertAlmostEqual(d["closed"][0]["pnl"], state["closed"][-1]["pnl"])
        # The parts must add up to the whole.
        self.assertAlmostEqual(d["start"] + sum(t["pnl"] for t in state["closed"]) + sum(t["pnl"] for t in d["open"]), d["equity"])
        self.assertAlmostEqual(d["history"][-1][1], d["equity"], places=2)

    def test_watch_figures_are_copied(self):
        root = project()
        F.write_json(root / "reports" / "watch-plan.json", {
            "start": "a", "final": "b", "look_every_trades": 100, "account": {"paper_money": 1000, "min_t": 3},
            "rules": {"surge": {"line": "x"}, "breakout": {"line": "y"}}})
        self.assertIsNone(page.collect(root, at(1))["watch"]["rules"][0]["seen"])
        out = {"candles": 7, "problems": ["p"], "rules": {"surge": {
            "closed": 3, "open": 1, "looks": [], "now": {"return_pct": -1.5, "t_stat": -0.2, "trades": 3}}}}
        page.save_watch(root, out, at(1))
        w = page.collect(root, at(1))["watch"]
        self.assertEqual((w["candles"], w["problems"], w["updated"]), (7, ["p"], F.when(at(1))))
        self.assertEqual(w["rules"][0]["seen"], {"closed": 3, "open": 1, "return_pct": -1.5, "t_stat": -0.2, "looks": []})
        self.assertIsNone(w["rules"][1]["seen"])

    def test_real_test_results_match_their_files(self):
        found = {t["name"]: t for t in page.tests(ROOT)}
        self.assertGreaterEqual(len(found), 8)
        for f in (ROOT / "reports" / "results").glob("*.json"):
            r, t = json.loads(f.read_text()), found[f.stem]
            self.assertEqual(t["passed"], r["status"] == "PASSED")
            for part, name in (("tuning", "older"), ("unseen", "unseen")):
                self.assertEqual(t[name]["trades"], r[part]["trades"])
                self.assertAlmostEqual(t[name]["return_pct"], r[part]["return_pct"], places=2)

    def test_errors_show_until_the_next_good_run(self):
        lines = ["2026-12-25 04:00 ERROR DataError: no answer", "2026-12-25 05:00 ERROR night shift: x"]
        self.assertEqual(page.last_error(lines, False, "2026-12-25 00:00")["text"], "DataError: no answer")
        self.assertEqual(page.last_error(lines, True, None)["text"], "x")
        self.assertIsNone(page.last_error(lines, False, "2026-12-25 08:00"))

    def test_long_history_is_thinned_but_keeps_its_ends(self):
        lines = [f"{F.when(at(i))} checked 1 new candle(s), 0 rule(s) in use, 0 fill(s), account ${1000 + i}.00" for i in range(3000)]
        points = page.history(lines)
        self.assertLess(len(points), 700)
        self.assertEqual(points[-1], [F.when(at(2999)), 3999.0])
        self.assertEqual(points, sorted(points))

    def test_a_fault_never_stops_the_bot(self):
        root = project()
        (root / "reports" / "state.json").write_text("nonsense")
        self.assertFalse(page.refresh(root, at(1)))
        self.assertIn("dashboard not updated", (root / "reports" / "bot.log").read_text())

    def test_the_page_can_only_read(self):
        app = "".join((ROOT / "docs" / f).read_text() for f in ("app.js", "chart.js", "control.js", "engine.js", "slow.js"))
        for word in ("innerHTML", "eval(", "method:", "Authorization", "dispatches", "token"):
            self.assertNotIn(word, app)
        for f in re.findall(r'(?:href|src)="([\w.-]+\.\w+)(?:\?v=\d+)?"', (ROOT / "docs" / "index.html").read_text()):
            self.assertTrue((ROOT / "docs" / f).exists(), f)
        # An order is only ever a link to a new issue, which the owner submits on GitHub.
        self.assertEqual(re.findall(r"issues/new", app), ["issues/new"])
        self.assertIn("form-action 'none'", (ROOT / "docs" / "index.html").read_text())
        for i in json.loads((ROOT / "docs" / "manifest.webmanifest").read_text())["icons"]:
            self.assertTrue((ROOT / "docs" / i["src"]).exists())
        # Prices come from two public feeds. No other address can be reached, and none that takes orders.
        self.assertEqual(set(re.findall(r"https://[\w./-]+", app)) - {"https://github.com/"}, {
            "https://data-api.binance.vision/api/v3", "https://api.kraken.com/0/public/OHLC",
            "https://raw.githubusercontent.com/", "https://api.github.com/repos/"})


if __name__ == "__main__":
    unittest.main()
