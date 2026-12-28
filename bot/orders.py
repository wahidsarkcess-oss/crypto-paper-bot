"""Carries out the owner's orders from the dashboard.

    python3 -m bot.orders           do what is waiting
    python3 -m bot.orders answer    reply to what is done, and close it

An order is a new issue in this project, written by the dashboard and submitted by the owner
on GitHub. Only the title is read, and only if GitHub says the owner's own account wrote it.
Anything from anyone else is left alone. Each order is written in orders.json in the
same save as the account, so none runs twice.
"""
import json
import os
import re
import sys
import time
import urllib.request
from datetime import datetime
from pathlib import Path

from backtest import files as F
from bot import page
from bot.owner import act
from bot.runner import run
from data import fetch
from data.store import DataError

BOOK = "orders.json"
TOO_OLD = 24 * 3600 * 1000
START = "Bot order "
TITLE = re.compile(r"Bot order ([A-Z0-9]{6}): ([a-zA-Z0-9_. ]{1,120})")
PRICE = r"([0-9]{1,7}(?:\.[0-9]{1,2})?)"
TRADE = r"(BTC|ETH) ([a-z_]{1,30}) ([0-9]{13})"
CLOSE = re.compile(rf"close {TRADE}")
SELL = re.compile(rf"sell {TRADE} stop (?:keep|{PRICE}) target (?:keep|(none)|{PRICE})")
PLAIN = ("pause", "unpause", "stop", "resume")


def read(title):
    """(code, order). order is None if the words are not exactly one of the known orders."""
    m = TITLE.fullmatch(title)
    if not m:
        return None, None
    code, words = m.groups()
    if words in PLAIN:
        return code, {"what": words}
    if x := CLOSE.fullmatch(words):
        return code, {"what": "close", "coin": x[1], "rule": x[2], "trade": int(x[3])}
    if x := SELL.fullmatch(words):
        stop, target = x[4] and float(x[4]), 0.0 if x[5] else x[6] and float(x[6])
        if (stop is None and target is None) or stop == 0 or (x[6] and not target):
            return code, None
        return code, {"what": "sell", "coin": x[1], "rule": x[2], "trade": int(x[3]), "stop": stop, "target": target}
    return code, None


def from_owner(issue, owner_id) -> bool:
    """True only for an order that the owner's own account wrote by hand."""
    app = issue.get("performed_via_github_app") or {}
    return (issue["user"]["id"] == owner_id and issue["user"].get("type") == "User" and "pull_request" not in issue
            and issue["title"].startswith(START) and "claude" not in str(app.get("slug", "")).lower())


def book(root) -> list:
    path = Path(root) / "reports" / BOOK
    return json.loads(path.read_text()) if path.exists() else []


def _do(root, order, now_ms, latest, minutes):
    """(done, text). Raises DataError if it has to wait for prices; nothing has changed then."""
    flag, what = Path(root) / "STOP.flag", order["what"]
    if what == "stop":
        if flag.exists():
            return True, "The stop was already on."
        act(root, "stop")
        try:
            return run(root, now_ms, latest, minutes, order)["answer"]
        except DataError:
            return True, "The stop is on. Prices didn't load, so open trades will be sold at the next check."
    if what == "resume" and flag.exists():
        act(root, "resume")
        try:
            return run(root, now_ms, latest, minutes, order)["answer"]
        except DataError:
            return True, "The stop is off. Prices didn't load just now, so the bot goes on at its next check."
    return run(root, now_ms, latest, minutes, order)["answer"]


def carry_out(root, issues, owner_id, now_ms=None, latest=fetch.latest, minutes=fetch.minutes) -> list:
    """Does every new order, oldest first. Returns the new lines of the book."""
    root, done, new = Path(root), book(root), []
    for issue in sorted(issues, key=lambda x: x["number"]):
        if not from_owner(issue, owner_id) or any(o["id"] == issue["number"] for o in done):
            continue
        t = now_ms or int(time.time() * 1000)
        sent = int(datetime.fromisoformat(issue["created_at"].replace("Z", "+00:00")).timestamp() * 1000)
        code, order = read(issue["title"])
        if code and any(o["code"] == code for o in done):
            ok, text = False, "This order was already answered, so it wasn't carried out again."
        elif order is None:
            ok, text = False, "The bot doesn't know this order, so nothing changed. Send it again from the dashboard without changing the title."
        elif t - sent > TOO_OLD and order["what"] != "stop":
            ok, text = False, "This order waited more than a day, so it was dropped. Send it again if you still want it."
        else:
            try:
                ok, text = _do(root, order, t, latest, minutes)
            except DataError as e:                       # stays open, and the next run tries again
                F.log(root / "reports" / "bot.log", f"order {issue['number']} waits: {e}", t)
                continue
            except Exception as e:
                F.log(root / "reports" / "bot.log", f"ERROR order {issue['number']}: {type(e).__name__}: {e}", t)
                ok, text = False, "The bot hit a problem with this order and didn't finish it. Check the dashboard before you send it again."
        line = {"id": issue["number"], "code": code, **(order or {"what": "unknown"}), "sent": F.when(sent), "answered": F.when(t),
                "result": "done" if ok else "refused", "text": text}
        done.append(line)
        new.append(line)
        F.write_json(root / "reports" / BOOK, done)
        F.log(root / "reports" / "bot.log", f"OWNER order {line['id']}, {line['what']}: {line['result']}. {text}", t)
    return new


# ---------------------------------------------------------------- GitHub
def github(path, body=None, method=None):
    ask = urllib.request.Request(f"https://api.github.com/repos/{os.getenv('GITHUB_REPOSITORY')}/{path}",
                                 data=json.dumps(body).encode() if body else None, method=method,
                                 headers={"Authorization": "Bearer " + os.getenv("GH_TOKEN"), "User-Agent": "paper-bot/1",
                                          "Accept": "application/vnd.github+json"})
    with urllib.request.urlopen(ask, timeout=30) as r:
        return json.loads(r.read())


def waiting(ask=github) -> list:
    """The owner's open issues. The one that started this run is asked for by number too."""
    found = ask(f"issues?state=open&creator={os.getenv('GITHUB_REPOSITORY_OWNER')}&sort=created&direction=asc&per_page=50")
    number = os.getenv("ISSUE", "")
    if number.isdigit() and int(number) not in {x["number"] for x in found}:
        one = ask(f"issues/{int(number)}")
        found += [one] if one["state"] == "open" else []
    return found


def answer(root, issues, owner_id, ask=github):
    """Replies to orders in the book and closes them. Run only after the book is saved."""
    lines = {o["id"]: o for o in book(root)}
    for issue in issues:
        o = lines.get(issue["number"])
        if not o or not from_owner(issue, owner_id):
            continue
        if not issue["comments"]:
            ask(f"issues/{o['id']}/comments", {"body": f"**{'Done' if o['result'] == 'done' else 'Not done'}.** {o['text']}\n\nPaper money only. You can go back to your dashboard."})
        ask(f"issues/{o['id']}", {"state": "closed", "state_reason": "completed" if o["result"] == "done" else "not_planned"}, "PATCH")


def main(root, words) -> int:
    owner_id, issues = int(os.getenv("GITHUB_REPOSITORY_OWNER_ID")), waiting()
    if words == ["answer"]:
        answer(root, issues, owner_id)
    elif carry_out(root, issues, owner_id):
        page.refresh(root)
    return 0


if __name__ == "__main__":
    sys.exit(main(Path(__file__).resolve().parents[1], sys.argv[1:]))
