# The slow Bitcoin rule: terms fixed before the start

Written Dec 28 2026, before the start below. The figures the program uses are in `slow-plan.json`,
and it refuses to replace them. The owner said yes to this on Dec 28 2026. Pretend money only.

**The question:** does moving between Bitcoin and cash, slowly, beat buying Bitcoin once and leaving it?

## The two accounts

- **Start:** 2026-12-28 09:15 UTC, both at the same price: the first trade price of that minute.
- **The rule** gets a pretend $1,000 of its own.
- **Just holding** gets a pretend $1,000 of its own. It buys Bitcoin at the start and never sells.
- Neither is part of the bot's paper account. They don't use its money, its rules or its Risk Wall,
  and this is not a way onto that account.

## The rule

1. The $1,000 is split into four parts of $250.
2. Every Monday at 00:00 UTC one part is chosen again: part 2 in the first week after the start, then 3,
   4, 1 and so on. So each choice is held for four weeks.
3. If Bitcoin's closing price on Sunday is above the average of its last 200 days, that Sunday included,
   the part goes into Bitcoin. If not, it goes into cash. If it is there already, nothing is traded.
4. At the start all four parts are chosen at once, from Sunday Dec 27's close.

A day is a UTC day. Cash earns nothing. A part is always all in Bitcoin or all in cash.

## Prices and costs

- **Prices:** Binance's public Bitcoin price in USDT. If Binance doesn't answer, Kraken's in dollars.
  Each buy and sell notes where its price came from.
- **Monday's price** is the first of that day, however late the bot runs. The choice uses nothing after Sunday,
  so a late run gains nothing from knowing more. A real order would come a little later, at another price.
- **Costs:** 0.20% on every buy and sell, for both: 0.10% fee and 0.10% for a worse price.
- **Missed runs:** the next run works through every day it missed, in order. If a price is missing, it
  waits and doesn't guess.

## How it is judged

On 2027-12-27, 2028-12-25 and 2029-12-24, at 00:00 UTC, as if both had sold everything then. The first two
dates only show who is ahead. The last one gives the answer:

- **YES, it beat just holding,** if it has more money than just holding, has more than the $1,000 it began
  with, and was ahead on at least two of the three dates.
- **NO** in every other case, a draw included.

The answer is final. Figures on other days decide nothing.

## What to expect

- It comes from a comparison line in another test, "Bitcoin with the same cash rule" in the project
  `micro-profit-lab`, folder `coins15`. It was never the thing being tested, so it has not passed anything.
- There, after costs, $1,000 became $1,761 against $1,267 for holding (January 2022 to November 2026), and
  $3,654 against $7,548 (September 2018 to January 2022). It was picked after seeing those figures. That
  makes them look better than they should, and is why only new prices count here.
- One difference from that test: the first buy is on Monday morning, not at midnight, because the terms had
  to be written first. Everything after that follows the same rule, and the same made-up prices give the same
  result in both programs, to within a cent or two on $1,000.
- When the terms were written, Sunday Dec 27's close already existed. Which side of the average it was on
  had not been looked up.
- In a falling market the rule can win by sitting in cash and still make nothing. In a rising one it will
  usually lag. Three years may hold only one or two big swings, so even a YES is weak proof.
- An answer starts nothing. No real money is involved, whatever it says.

## What the owner's buttons do

Pause buying, Stop everything and Resume are for the bot's own paper account. They don't touch these two
accounts, because a gap would spoil the comparison. To end it, the owner asks Claude to switch it off.
