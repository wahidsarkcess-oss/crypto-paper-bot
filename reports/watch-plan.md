# The watch: terms fixed before the first record

Written Dec 24 2026, before the first candle it uses had opened. The machine-readable copy is
`watch-plan.json`, and the program refuses to replace it.

## What is watched

Three rules that did well before March 2024 and then failed on the unseen prices. Nothing about
them is changed. No trades are placed, not even on the paper account.

| Rule | Settings | Fingerprint |
|---|---|---|
| breakout | above the high of 20 candles, 1.5 times the usual trading, stop 2 ATR | 971a5da8f9f80bd3 |
| month_trend | compared with 42 candles ago (1 week), stop 3 ATR | b255df61c0fcc244 |
| surge | 2 times the usual trading, stop 2 ATR | 10f1e171550bfb4e |

- **Start:** the candle that opens 2026-12-25 00:00 UTC. Earlier prices only warm up the averages.
- **Pretend account:** $1,000 for each rule, 0.5% risk a trade, and the same fees and slippage as
  the tests. Later changes to `risk/setup.toml` do not move the watch.

## When it is judged

At 100 finished trades, then every 100 after that, and one last time on 2029-12-25. Each look
uses only what was known at that trade, so it does not matter which night the program runs.

- **PASS:** it made money after costs, has 100 trades or more, a t-stat above 3, a deflated Sharpe
  above 0.95 counting all 28 earlier tries, and the recheck finds nothing wrong.
- **STOP:** it lost money or its t-stat is zero or below at a look, or it has not passed by the last day.
- **KEEP WATCHING:** anything in between.

The first PASS or STOP is final.

## What to expect

- At their pace since March 2024, 100 trades takes about 10 months for month_trend, 20 for
  breakout and 28 for surge.
- A pass at the first look is unlikely even if a rule is as good as it was before 2024. With so
  few months, a t-stat above 3 needs an even better run than that. STOP or KEEP WATCHING is likelier.
- Looking more than once gives luck a few more chances. The strict gates keep that small, not zero.
- A PASS starts nothing. It would still need the Skeptic and the owner's own yes.
