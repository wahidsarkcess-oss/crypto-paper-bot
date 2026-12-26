"""The paper trial: three rules that FAILED their tests may trade the paper account.

The owner starts it with the "start-paper-trial" button, and nothing else does. It is not a
pass: the rules stay marked as failed, and no other failed rule can use this door.

The switch is a file in risk/, so it is locked like the limits. It only counts while risk/ is
exactly the version the owner approved.
"""
import json
import time
from pathlib import Path

from backtest import files as F
from backtest import rules as R
from risk.approve import approve
from risk.settings import load as load_settings

NAMES = ("breakout", "month_trend", "surge")     # the three watched rules, and only these
SWITCH = "paper_trial.json"


def read(root) -> dict | None:
    path = Path(root) / "risk" / SWITCH
    return json.loads(path.read_text()) if path.exists() else None


def start(root, now_ms=None) -> dict:
    """The owner's button. Writes down the trial's terms and approves them with the limits."""
    root, now_ms = Path(root), now_ms or int(time.time() * 1000)
    load_settings(root)                          # unsafe limits raise here, before anything is written
    terms = {}
    for name in NAMES:
        done = json.loads((root / "reports" / "results" / f"{name}.json").read_text())
        rule = R.load(root / "strategies" / f"{name}.py")
        if rule.hash != done["rule_hash"]:
            raise RuntimeError(f"{name} changed after its test")
        # The same worst drop the tests would hand on: the deeper of the two parts.
        terms[name] = {"settings": done["settings"], "rule_hash": rule.hash, "test_result": done["status"],
                       "worst_drop": max(done["tuning"]["worst_drop"], done["unseen"]["worst_drop"])}
    old = read(root)
    trial = {"what": "Paper trial of rules that failed their tests. Paper money only. Not a pass.",
             "started": old["started"] if old else F.when(now_ms), "rules": terms}
    F.write_json(root / "risk" / SWITCH, trial)
    approve(root)
    return trial


def rules(root):
    """([(rule, settings, worst drop), ...], notes) for the runner. Empty until the owner starts it."""
    trial, ready, notes = read(root), [], []
    for name, t in (trial["rules"] if trial else {}).items():
        if name not in NAMES:
            notes.append(f"{name}: not one of the paper trial's rules")
            continue
        try:
            rule = R.load(Path(root) / "strategies" / f"{name}.py")
        except (OSError, SyntaxError, R.BadRule) as e:
            notes.append(f"{name}: cannot be used ({e})")
            continue
        if rule.hash != t["rule_hash"]:
            notes.append(f"{name}: the rule file changed after the paper trial began")
            continue
        ready.append((rule, t["settings"], t["worst_drop"]))
    return ready, notes
