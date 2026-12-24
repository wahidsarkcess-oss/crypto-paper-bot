# Brief, 2026-12-24 21:57

Paper money only. Paper results are not a promise of profit.

## Needs you

1. The risk folder changed. If that was you, press Approve limits. If not, look at it.

## Account

- The paper bot has not run yet.
- Rules in use: none

## Tests

- bounce: killed, loses money after costs on the first 70%
- breakout: killed, t-stat 0.10, needs above 3; deflated Sharpe 0.00, needs above 0.95
- funding: killed, loses money on unseen prices; t-stat -1.50, needs above 3; deflated Sharpe 0.00, needs above 0.95
- trend: killed, loses money on unseen prices; only 43 trades, needs 100; t-stat -0.92, needs above 3; deflated Sharpe 0.00, needs above 0.95

## New ideas

- BTC funding flip: no funding figure from the last day
- ETH funding flip: no funding figure from the last day

## Data

- BTC: 20484 candles, 16 missing
- BTC: no funding for this month (fapi.binance.com did not answer (HTTP 451))
- ETH: 20484 candles, 16 missing
- ETH: no funding for this month (fapi.binance.com did not answer (HTTP 451))
