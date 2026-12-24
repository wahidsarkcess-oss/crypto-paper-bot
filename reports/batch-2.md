# Second batch, written down before any test

Written Dec 24 2026. These four rules, their settings and their reasons were saved to the
project before any of them was run on a real price. If a file changes, its fingerprint changes.

| Rule | What it does | Settings to try | Fingerprint |
|---|---|---|---|
| month_trend | Holds while the price is above where it was 1 or 4 weeks ago | 2 | b255df61c0fcc244 |
| dip | Buys a short sharp dip in a rising market | 2 | 9a3b6fb7c60de302 |
| surge | Buys a strong rise on 2 or 3 times the usual trading | 2 | 10f1e171550bfb4e |
| panic | Buys right after a sudden heavy sell-off | 2 | e47132230ea3a772 |

## Why each could work

- **month_trend:** Liu and Tsyvinski (Review of Financial Studies, 2021) report strong momentum
  in crypto returns over time. Buyers may be slow to react to news.
- **dip:** a quick fall inside a rise can be one big seller, not news. This is a common idea
  with no strong study behind it here.
- **surge:** Gervais, Kaniel and Mingelgrin (Journal of Finance, 2001) found that shares with
  unusually heavy trading tended to rise over the next month. That was shares, not crypto.
- **panic:** Nagel (2012) found that buying after short falls paid most in market turmoil. A
  Riksbank paper from 2022 found the effect close to zero for the largest coins, which counts
  against it for Bitcoin and Ethereum.

## What weakens this test

- The unseen years are no longer fully unseen. The first batch showed that prices mostly fell
  after March 2024 and that buying breakouts stalled. The rules were taken from ideas older than
  that and still only buy, but the writer could not forget it.
- Claude, who wrote them, may also know some of this period's prices from training.
- So a pass here is a reason to watch a rule on paper with new prices, not proof.

## What was agreed

- The gates and the owner's settings stay as they are.
- All 20 earlier tries stay in the count. With 8 new ones, every rule here is judged against 28,
  whatever order they run in.
- If nothing passes, there is no third batch on these same prices.
