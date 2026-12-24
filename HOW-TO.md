# Using the bot from a phone

It trades paper money only. No real money, no exchange account, no key.
These buttons work once the project is on GitHub.

## Look at it

- `reports/brief.md`: the one-minute brief, new every night
- `reports/trades.csv`: every paper buy and sell
- `reports/risk.log`: every order the Risk Wall allowed or blocked, and why
- `reports/trials.csv`: every rule and setting ever tried
- `reports/bot.log`: every run, and any error

## The buttons

On GitHub open **Actions**, then **Owner buttons**, then **Run workflow**, and pick one:

- **stop**: closes every paper trade and blocks new ones
- **resume**: lets the bot go on after a stop
- **approve-limits**: press it after you change anything in `risk/setup.toml`
- **allow-rule**: lets a rule that passed every test trade on paper. Type its name

**Paper bot** and **Night shift** have the same **Run workflow** button if you don't want to wait.

## Change a limit

1. Open `risk/setup.toml` on GitHub and edit the number.
2. Press **approve-limits**.

Between the two steps the bot opens no new trades. It refuses unsafe numbers, such as more
than 2% risk on a trade.

## Before a rule can trade on paper

All five must be true: it passed the tests, the Skeptic said PASS, its file has not changed
since, you allowed it, and the risk folder is the version you approved.
