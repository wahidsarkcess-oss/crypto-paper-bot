# The plan, sheets 1 to 8

Written Dec 24 2026 and updated the same day. The code for steps 1 to 7 is written and tested
on made-up prices. Results on real prices are in `reports/trials.csv` once they exist.

## The folders

| Folder | What it holds |
|---|---|
| `CLAUDE.md` | The rules Claude reads first, every time |
| `.claude/` | The three specialists and the locks |
| `risk/` | Your settings now, the Risk Wall later. Locked |
| `data/` | Prices and funding. The newest 30% sits apart, in `data/holdout/` |
| `strategies/` | One small file per trading rule |
| `backtest/` | Plain code that tests rules on past prices |
| `bot/` | Plain code that paper-trades the rules that passed |
| `docs/` | The phone dashboard, a page that only reads. Its chart gets prices straight from the public feed and saves none here |
| `reports/` | Every idea, try, trade, blocked order and brief |

## What gets built

| Step | Sheets | What you get |
|---|---|---|
| 1 | 1, 2 | Rules, locks, folders and job board. Done |
| 2 | 3 | Price and funding download, and a scan for four kinds of setup |
| 3 | 4 | First rules: trend, bounce, breakout and funding, each explained in one line |
| 4 | 5 | The strict tests, run twice, then checked by the Skeptic |
| 5 | 6 | The Risk Wall: size, 3 open trades, -2% day stop, freeze and STOP switch, each tested with a bad order |
| 6 | 7 | The paper bot, run after each 4-hour candle closes |
| 7 | 8 | The night shift and a one-minute brief |

Steps 2 to 7 were built and checked on made-up prices, because this workspace
blocks the price sites.

## Where Claude stops for your OK

1. Before any trading code. You said "Build it" on Dec 24.
2. Before the project goes online and downloads real prices.
3. After the first real test results, before any rule trades on paper.
4. Before any scheduled Claude run is set up.

## Choices made for you

- **Buying only, no borrowing.** The first version buys coins and sells them again. It does
  not bet on falls, which would need funding costs charged on every trade. Funding is used
  as a clue only. This leaves out the guide's "short when funding is extreme" rule for now.
- **Total size is capped at the cash in the account.**
- **Settings live in `risk/setup.toml`, not in `CLAUDE.md`.** The guide puts limits in
  CLAUDE.md, which agents can edit. CLAUDE.md shows this locked file instead.
- **The Skeptic cannot run commands.** Plain code runs each backtest twice and the Skeptic
  compares them. That keeps it truly read-only.
- **No extra software.** The guide names pandas and ccxt. This uses only what comes with Python,
  so there is less to break and nothing to install.
- **Two t-stats, and the lower one counts.** One is per trade and one per day, so Bitcoin and
  Ethereum moving together cannot count as two proofs.
- **A hopeless rule never opens the unseen prices.** If it loses on the first 70%, it is dropped there.
- **The drawdown freeze uses the strictest rule in use,** and it turns the STOP switch on.
- **Trading fees are set at 0.10% each way.** This is an assumption to check against the exchange.
- **No exchange account or key.** Public prices need none, so there is no secret to leak.

## Prices

From the providers' own documentation. None has been downloaded yet.

| Source | Key | History | Use |
|---|---|---|---|
| Binance public files and market-data address | None | Monthly and daily files, 4-hour candles included; believed to start Aug 2017 | Main |
| Kraken | None | Live feed gives the last 720 candles, 120 days at 4 hours. Full history is a download of about 10 GB | Backup |
| Coinbase | None | 300 candles a request, and no 4-hour size | Not planned |

Binance's terms allow personal, non-commercial testing and do not allow passing the files
on, so prices are never saved in the online project.

## Running day and night for free

GitHub can run the bot shortly after each 4-hour candle closes, with no computer of yours on.

- It is free if the project is public. A private one shares a monthly allowance.
- Public means anyone can read the rules and paper trades.
- Runs can start late, or be skipped when GitHub is busy. The next run catches up from the
  candles it missed.
- Nothing watches between runs. A stop is worked out from the candle's high and low
  afterwards, so real fills would be worse in a fast fall.
- The stop button starts a run at once. A `STOP.flag` file added by hand acts at the next run.
- A buy is priced at the moment the bot runs. The next check then uses that whole candle, so it
  can count a dip from just before the buy as a stop. This errs on the harsh side.
- Fresh funding figures may be refused on GitHub's machines. The funding rule then opens nothing.
- GitHub's rules say its free runs are for work on the project itself. A small paper bot is a
  grey area, and GitHub could switch it off.
- A free server was ruled out because Oracle's needs a bank card to sign up.

## The night shift

Free, in plain Python, every night at 02:00: download, scan, test waiting rules, compare
paper trades with the tests, write the brief.

Needs Claude, so it uses your Claude limits: thinking of new ideas, writing new rules and the
Skeptic's check. Suggestion: once a week, on Sunday, not nightly.

## Will anything pass?

Probably little or nothing, and that is the honest result.

- About 9.4 years of 4-hour candles is roughly 20,500 per coin. The unseen 30% is about
  2.8 years.
- 100 trades there is possible. It needs each coin to trade about once every 20 days.
- The t-stat above 3.0 is the hard one. Over 2.8 years it needs a yearly return about 1.8 times
  its yearly swings (a Sharpe ratio near 1.8). Few simple rules keep that up.
- Bitcoin and Ethereum often move together, so 100 trades are worth less than 100
  separate proofs.
- Each extra rule tried raises the bar, because the luckiest of many always looks good.

If nothing passes, the bot runs, logs its checks and places no trades. The bar stays where it is.

### First real results, Dec 24 2026

Binance prices from Aug 17 2017 to Dec 24 2026, 20,484 candles a coin, 16 missing and left
missing. The unseen part starts Mar 4 2024. Bitcoin fell about 29% and Ethereum about 58% in it,
which is hard on rules that only buy. Figures are after costs, from `reports/results/`.

| Rule | First 70% | Unseen trades | Unseen return | Unseen t-stat | Answer |
|---|---|---|---|---|---|
| breakout | +197.9% | 166 | +0.4% | 0.10 | killed |
| funding | +27.9% | 183 | -7.7% | -1.50 | killed |
| trend | +9.9% | 43 | -4.2% | -0.92 | killed |
| bounce | -17.4% | not opened | | | killed |
| month_trend | +124.3% | 336 | -4.6% | -0.33 | killed |
| surge | +163.9% | 121 | -2.1% | -0.12 | killed |
| dip | -16.6% | not opened | | | killed |
| panic | -10.9% | not opened | | | killed |

The last four are the second batch, written down in `reports/batch-2.md` before they were run.

Breakout, month_trend and surge looked excellent on the old prices and did nothing on the new
ones. That is what the unseen part is for. There is no third batch on these same prices: they have
been looked at too often for a pass to mean much. No rule here is tuned again.

Since Dec 25 2026 the bot watches breakout, month_trend and surge on new prices without trading.
The terms were fixed first, in `reports/watch-plan.md`.

The owner asked on Dec 26 2026 for the bot to place paper trades with those three rules although they
failed. That is the paper trial in `HOW-TO.md`. It starts only with the owner's button, uses the
same limits, and changes no test result and nothing in the watch.

On Dec 28 2026 the owner said yes to a slow Bitcoin rule beside just holding Bitcoin, each with its own
pretend $1,000, on new prices only. The terms were fixed first, in `reports/slow-plan.md`. It is apart from the paper account,
the watch and the owner's controls.

Binance refuses its newest funding figures to GitHub's machines, so a rule that needs funding
could be tested but not traded live.

### What the made-up prices showed

This checks the code and the gates. It says nothing about real markets.

- **Pure luck:** 60 nine-year markets of random prices, 4 rules each. 0 of 240 passed.
- **A huge planted trend:** the breakout rule passed in 6 of 8 markets, so passing is possible.
- **Weaker planted trends:** 0 of 80 passed. The gates also throw away some real edges.
- **Trade counts:** the trend rule made 10 to 72 trades on the unseen part, so it may never reach
  100. The bounce rule made 42 to 124. Real prices will differ.

## What the locks do not cover

The locks stop Claude's file tools, and the simple shell commands Claude Code recognises.

- The Lead can run scripts, and a script could still open or change a locked file.
- The specialists cannot run commands at all, which closes that gap for them.
- A rule file is code, so `backtest/rules.py` refuses any that touch files or the internet.
- The bot opens no trades if `risk/` differs from the version you approved. A script could fake
  that approval too, but the change would show in the project's history.
- The locks work only when Claude Code starts in this top folder.
- They follow Claude Code's current documentation but have not been tried in a live session.
