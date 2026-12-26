"""The owner's buttons, run from GitHub's Actions page on a phone.

    python3 -m bot.owner stop | resume | approve-limits | allow-rule NAME | start-paper-trial
"""
import sys
import time
from pathlib import Path

from backtest import files as F
from bot import trial
from risk.approve import approve


def act(root, what, rule="") -> str:
    flag, now = Path(root) / "STOP.flag", int(time.time() * 1000)
    if what == "stop":
        flag.write_text(f"{F.when(now)} Stopped by the owner.\n")
        return "STOP switch on"
    if what == "resume":
        flag.unlink(missing_ok=True)
        return "STOP switch off"
    if what == "approve-limits":
        approve(root)
        return "Limits approved"
    if what == "allow-rule":
        if rule not in {r["rule"] for r in F.rows(Path(root) / "reports" / "winners.csv")}:
            raise SystemExit(f"'{rule}' has not passed the tests, so it cannot be allowed")
        approve(root, rule)
        return f"{rule} may trade on paper"
    if what == "start-paper-trial":
        names = ", ".join(trial.start(root, now)["rules"])
        return (f"Paper trial on and limits approved: {names} may trade on paper although they failed their tests"
                + (". The STOP switch is still on, so press resume too" if flag.exists() else ""))
    raise SystemExit("unknown button")


if __name__ == "__main__":
    here = Path(__file__).resolve().parents[1]
    text = act(here, sys.argv[1], sys.argv[2].strip() if len(sys.argv) > 2 else "")
    F.log(here / "reports" / "bot.log", "OWNER " + text, int(time.time() * 1000))
    print(text)
