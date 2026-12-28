"""Downloads public prices and funding. No account, no key, nothing is ever sent.

    python3 -m data.fetch       save the full history into data/
"""
import csv
import io
import json
import time
import urllib.error
import urllib.request
import zipfile
from datetime import datetime, timezone
from pathlib import Path

from backtest.view import STEP, Candle
from data import store
from data.store import DataError

BINANCE = "https://data-api.binance.vision/api/v3/klines"
FILES = "https://data.binance.vision/data/futures/um/monthly/fundingRate"
FUTURES = "https://fapi.binance.com/fapi/v1/fundingRate"
KRAKEN = "https://api.kraken.com/0/public/OHLC"
KRAKEN_NAMES = {"BTC": "XBTUSD", "ETH": "ETHUSD"}
FIRST_CANDLE = 1502928000000          # Aug 17 2017
FIRST_FUNDING = (2020, 1)


def get(url, tries=3, wait=time.sleep):
    """The bytes at an address. None if it does not exist. Raises DataError otherwise."""
    problem = ""
    for n in range(tries):
        try:
            ask = urllib.request.Request(url, headers={"User-Agent": "paper-bot/1"})
            with urllib.request.urlopen(ask, timeout=30) as r:
                return r.read()
        except urllib.error.HTTPError as e:
            if e.code == 404:
                return None
            problem = f"HTTP {e.code}"
            if e.code in (401, 403, 451):     # refused: asking again will not help
                break
        except (OSError, TimeoutError) as e:
            problem = type(e).__name__
        if n + 1 < tries:
            wait(2 ** (n + 1))
    raise DataError(f"{url.split('/')[2]} did not answer ({problem})")


def _json(data, where):
    try:
        return json.loads(data)
    except (ValueError, TypeError):
        raise DataError(f"{where} sent something unreadable") from None


def binance_candles(coin, start_ms, now_ms, fetch=get):
    """Every closed or running 4-hour candle since start_ms, 1000 at a time."""
    out, at = [], start_ms
    while at <= now_ms:
        page = _json(fetch(f"{BINANCE}?symbol={coin}USDT&interval=4h&limit=1000&startTime={at}"), "Binance")
        if not isinstance(page, list):
            raise DataError("Binance sent an error instead of prices")
        if not page:
            break
        out += [Candle(int(x[0]), *map(float, x[1:6])) for x in page]
        nxt = out[-1].t + STEP
        if nxt <= at:
            raise DataError("Binance repeated the same page")
        at = nxt
    return out


def kraken_candles(coin, fetch=get):
    """The last 720 candles, in dollars. Used only when Binance does not answer."""
    data = _json(fetch(f"{KRAKEN}?pair={KRAKEN_NAMES[coin]}&interval=240"), "Kraken")
    if data.get("error"):
        raise DataError("Kraken sent an error instead of prices")
    lists = [v for k, v in data["result"].items() if k != "last"]
    return [Candle(int(x[0]) * 1000, *map(float, (x[1], x[2], x[3], x[4], x[6]))) for x in lists[0]]


def minutes(coin, start_ms, end_ms, fetch=get):
    """One-minute candles from start_ms to end_ms, at most one 4-hour candle's worth. Used after the
    owner moves a stop or target, to tell prices from before the change from those after it."""
    first = -(-start_ms // 60_000) * 60_000
    try:
        page = _json(fetch(f"{BINANCE}?symbol={coin}USDT&interval=1m&limit=300&endTime={end_ms - 1}&startTime={first}"), "Binance")
        if not isinstance(page, list):
            raise DataError("Binance sent an error instead of prices")
        return [Candle(int(x[0]), *map(float, x[1:6])) for x in page]
    except DataError:
        data = _json(fetch(f"{KRAKEN}?pair={KRAKEN_NAMES[coin]}&interval=1"), "Kraken")
        if data.get("error"):
            raise DataError("Kraken sent an error instead of prices") from None
        rows = next(v for k, v in data["result"].items() if k != "last")
        return [Candle(int(x[0]) * 1000, *map(float, (x[1], x[2], x[3], x[4], x[6])))
                for x in rows if first <= int(x[0]) * 1000 < end_ms]


def funding_files(coin, now_ms, fetch=get):
    """Funding from Binance's monthly files. The running month is not in them."""
    end, (y, m), out = datetime.fromtimestamp(now_ms / 1000, timezone.utc), FIRST_FUNDING, []
    while (y, m) < (end.year, end.month):
        name = f"{coin}USDT-fundingRate-{y}-{m:02d}"
        data = fetch(f"{FILES}/{coin}USDT/{name}.zip")
        if data:
            try:
                with zipfile.ZipFile(io.BytesIO(data)) as z:
                    table = csv.DictReader(io.TextIOWrapper(z.open(z.namelist()[0])))
                    out += [(int(r["calc_time"]), float(r["last_funding_rate"])) for r in table]
            except (zipfile.BadZipFile, KeyError, ValueError, IndexError):
                raise DataError(f"{name} is unreadable") from None
        y, m = (y, m + 1) if m < 12 else (y + 1, 1)
    return out


def funding_now(coin, fetch=get):
    """The last 1000 funding figures. May be refused in some countries."""
    data = _json(fetch(f"{FUTURES}?symbol={coin}USDT&limit=1000"), "Binance futures")
    if not isinstance(data, list):
        raise DataError("Binance futures sent an error")
    return [(int(x["fundingTime"]), float(x["fundingRate"])) for x in data]


def latest(coin, now_ms, fetch=get):
    """For the paper bot: (candles including the running one, funding, notes)."""
    notes = []
    try:
        candles = binance_candles(coin, (now_ms - 990 * STEP) // STEP * STEP, now_ms, fetch)
    except DataError as e:
        notes.append(f"{coin}: {e}; used Kraken instead")
        candles = kraken_candles(coin, fetch)
    try:
        funding = funding_now(coin, fetch)
    except DataError as e:
        notes.append(f"{coin}: no fresh funding ({e})")
        funding = []
    return candles, funding, notes


def download(root, markets, unseen_share, now_ms=None, fetch=get):
    """Full history into data/, newest 30% apart. Returns notes for the brief."""
    now_ms, notes, prices, funding = now_ms or int(time.time() * 1000), [], {}, {}
    for coin in markets:
        prices[coin] = store.clean(binance_candles(coin, FIRST_CANDLE, now_ms, fetch), now_ms)
        if len(prices[coin]) < 1000:
            raise DataError(f"{coin}: only {len(prices[coin])} candles came back")
        missing = store.gaps(prices[coin])
        notes.append(f"{coin}: {len(prices[coin])} candles, {missing} missing")
        found = dict(funding_files(coin, now_ms, fetch))
        try:
            found |= dict(funding_now(coin, fetch))
        except DataError as e:
            notes.append(f"{coin}: no funding for this month ({e})")
        funding[coin] = sorted(found.items())
    store.save(root, prices, funding, unseen_share)
    return notes


if __name__ == "__main__":
    from risk.settings import load
    here = Path(__file__).resolve().parents[1]
    s = load(here)
    print("\n".join(download(here, s.markets, s.unseen_share)))
