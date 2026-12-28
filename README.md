# Crypto paper bot

A learning project that tests simple Bitcoin and Ethereum trading rules on past prices, and
trades the few that pass with **paper money only**. It has no real-money mode, no exchange
login and no keys.

- `PLAN.md`: how it works, what it cannot do, and why most rules are expected to fail
- `HOW-TO.md`: how to read the reports and use the buttons
- `docs/`: the phone dashboard. It only reads `reports/dashboard.json` and, for the chart, public prices
- The paper trial: once the owner starts it, three rules that failed their tests trade the paper
  account anyway, labelled as failed. See `HOW-TO.md`
- `reports/watch.md`: three rules being watched on new prices, with no trades
- `reports/slow-plan.md`: a slow Bitcoin rule compared with just holding Bitcoin, on new prices, not proven
- `reports/`: every idea, test and paper trade, good or bad

Nothing here is financial advice, and a paper result is not a promise of profit.
