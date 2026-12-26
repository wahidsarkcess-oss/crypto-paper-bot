# Watching three rules on new prices

**Last updated: 2026-12-26 08:02 UTC**

This page is rewritten every night. If the date above is more than 2 days old, the watch has
stopped: open **Actions**, then **Night shift**, and press **Run workflow**. If GitHub shows
**Enable workflow**, press that first. No prices are lost.

No trades are placed. Each rule is followed as if it had its own $1,000 from 2026-12-25 00:00 UTC.
4-hour candles so far: 8.

## breakout

Buy when the price closes above its recent high on busy trading; leave below its recent low.

- **Answer: not yet.** Next look at 100 finished trades
- Finished trades: 0, and 1 open
- Result so far, after costs: -0.31%
- t-stat so far: -151.89 (needs above 3 at a look)

## month_trend

Buy when the price is above where it was weeks ago; leave when it drops back below that.

- **Answer: not yet.** Next look at 100 finished trades
- Finished trades: 0, and 2 open
- Result so far, after costs: -0.07%
- t-stat so far: -0.17 (needs above 3 at a look)

## surge

Buy a strong rise on far more trading than usual; leave when it falls under its 50-candle average.

- **Answer: not yet.** Next look at 100 finished trades
- Finished trades: 0, and 0 open
- Result so far, after costs: +0.00%
- t-stat so far: 0.00 (needs above 3 at a look)

Figures between looks are for interest only and decide nothing. A PASS doesn't start any trade.
The terms are in `watch-plan.md`.
