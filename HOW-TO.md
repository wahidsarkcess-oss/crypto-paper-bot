# Using the bot from a phone

It trades paper money only. No real money, no exchange account, no key.
These buttons work once the project is on GitHub.

## The dashboard

The page in `docs/` shows the account, the trades, the watched rules, the tests and whether the bot
is still running. Open it in Safari, tap **Share**, then **Add to Home Screen**. It reads
`reports/dashboard.json`, which the bot rewrites on every run. It has no buttons that change anything.

GitHub hosts it for free. The setting is under **Settings**, **Pages**: `main`, `/docs`.

## Look at it

- `reports/brief.md`: the one-minute brief, new every night
- `reports/watch.md`: how the three watched rules are doing on new prices, with no trades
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

- **start-paper-trial**: lets the three watched rules trade on paper although they failed their
  tests, and approves the limits at the same time. See "The paper trial" below

**Paper bot** and **Night shift** have the same **Run workflow** button if you don't want to wait.

## Check it is still running

Open `reports/watch.md` and read **Last updated**. If it is more than 2 days old, open **Actions**,
then **Night shift**, and press **Run workflow**. GitHub can switch off timers in a public
project after 60 days with no activity. If it shows **Enable workflow**, press that first.
Do the same for **Paper bot**. The prices from the days it missed are fetched on the next run.

## Change a limit

1. Open `risk/setup.toml` on GitHub and edit the number.
2. Press **approve-limits**.

Between the two steps the bot opens no new trades. It refuses unsafe numbers, such as more
than 2% risk on a trade.

## The paper trial

Breakout, month_trend and surge failed their tests. The trial lets them trade the $1,000 of
paper money anyway, by themselves, so you can see the bot work. Expect losses.

- **Start it:** press **start-paper-trial**. The bot checks right away, then about every 4 hours.
- **Stop it:** press **stop**. That sells everything and blocks new trades until you press **resume**.
- **The same limits hold:** those in `risk/setup.toml`, and it freezes at a fall of about 18% from
  its best, which is 1.5 times the smallest worst drop in the three rules' tests.
- **It is not a pass:** the test results still say failed, and a gain in the trial proves nothing.
- **The watch is separate:** `reports/watch.md` still follows each rule with its own pretend
  $1,000. In the trial they share one account and at most 3 trades, so the figures will differ.

The button adds `risk/paper_trial.json`, which holds the three rules' settings and fingerprints.
If that file or anything else in `risk/` changes later, no new trade opens until you approve it.

## Before a rule can trade on paper outside the trial

All five must be true: it passed the tests, the Skeptic said PASS, its file has not changed
since, you allowed it, and the risk folder is the version you approved.
