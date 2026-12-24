"""Fingerprints the risk folder, so the bot notices any later change.

The owner runs this with the "Approve limits" button after changing a limit:
    python3 -m risk.approve [--allow RULE]
"""
import argparse
import hashlib
from pathlib import Path

STAMP = "APPROVED"


def fingerprint(root) -> str:
    folder, h = Path(root) / "risk", hashlib.sha256()
    for f in sorted(folder.iterdir()):
        if f.is_file() and f.name != STAMP:
            h.update(f.name.encode() + b"\0" + f.read_bytes() + b"\0")
    return h.hexdigest()


def is_approved(root) -> bool:
    stamp = Path(root) / "risk" / STAMP
    return stamp.exists() and stamp.read_text().strip() == fingerprint(root)


def allowed_rules(root) -> list[str]:
    lines = (Path(root) / "risk" / "allowed_rules.txt").read_text().splitlines()
    return [x.strip() for x in lines if x.strip() and not x.strip().startswith("#")]


def approve(root, allow: str | None = None) -> str:
    from risk.settings import load
    load(root)                      # unsafe settings raise here
    if allow:
        if not allow.isidentifier():
            raise ValueError("that is not a rule name")
        if allow not in allowed_rules(root):
            with open(Path(root) / "risk" / "allowed_rules.txt", "a") as f:
                f.write(allow + "\n")
    code = fingerprint(root)
    (Path(root) / "risk" / STAMP).write_text(code + "\n")
    return code


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--allow", default="")
    print("Approved:", approve(Path(__file__).resolve().parents[1], ap.parse_args().allow.strip() or None))
