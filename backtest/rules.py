"""Loads rule files, and refuses any that could do more than trade.

A rule may only do arithmetic on what the View gives it: no imports, no files, no
internet, no hidden attributes.
"""
import ast
import hashlib
import itertools
from pathlib import Path
from types import SimpleNamespace

VIEW = {"close", "high", "low", "volume", "sma", "ema", "rsi", "atr", "highest", "lowest",
        "avg_volume", "funding", "funding_rank"}
CALLS = {"abs", "min", "max", "round"}
NEEDED = ("NAME", "SETUP", "LINE", "GRID", "TARGET_R", "enter", "leave")
ALLOWED = (
    ast.Module, ast.Expr, ast.Constant, ast.Assign, ast.Name, ast.Load, ast.Store, ast.Dict,
    ast.List, ast.Tuple, ast.FunctionDef, ast.arguments, ast.arg, ast.Return, ast.If, ast.IfExp,
    ast.BoolOp, ast.And, ast.Or, ast.UnaryOp, ast.Not, ast.USub, ast.BinOp, ast.Add, ast.Sub,
    ast.Mult, ast.Div, ast.FloorDiv, ast.Compare, ast.Lt, ast.LtE, ast.Gt, ast.GtE, ast.Eq,
    ast.NotEq, ast.Is, ast.IsNot, ast.Call, ast.Attribute, ast.Subscript,
)


class BadRule(ValueError):
    pass


def check(source: str):
    tree = ast.parse(source)
    for n in ast.walk(tree):
        if not isinstance(n, ALLOWED):
            raise BadRule(f"line {getattr(n, 'lineno', '?')}: {type(n).__name__} is not allowed in a rule")
        if isinstance(n, ast.Name) and n.id.startswith("_"):
            raise BadRule(f"line {n.lineno}: hidden names are not allowed")
        if isinstance(n, ast.Attribute):
            if not (isinstance(n.value, ast.Name) and n.value.id == "v" and n.attr in VIEW):
                raise BadRule(f"line {n.lineno}: a rule may only use v.<price or indicator>")
        if isinstance(n, ast.Call):
            f = n.func
            if not (isinstance(f, ast.Attribute) or (isinstance(f, ast.Name) and f.id in CALLS)):
                raise BadRule(f"line {n.lineno}: that call is not allowed in a rule")
        if isinstance(n, ast.FunctionDef):
            if n.decorator_list or n.name not in ("enter", "leave"):
                raise BadRule(f"line {n.lineno}: only enter and leave may be defined")
            if [a.arg for a in n.args.args] != ["v", "p"]:
                raise BadRule(f"line {n.lineno}: enter and leave take (v, p)")
        if isinstance(n, ast.Name) and isinstance(n.ctx, ast.Store) and n.id in CALLS | {"v", "p"}:
            raise BadRule(f"line {n.lineno}: {n.id} cannot be replaced")


def load(path):
    path = Path(path)
    source = path.read_text()
    check(source)
    space = {"__builtins__": {"abs": abs, "min": min, "max": max, "round": round}}
    exec(compile(source, str(path), "exec"), space)
    missing = [k for k in NEEDED if k not in space]
    if missing:
        raise BadRule("missing: " + ", ".join(missing))
    if space["NAME"] != path.stem or not path.stem.isidentifier():
        raise BadRule("NAME must match the file name")
    if "\n" in space["LINE"] or not 10 <= len(space["LINE"]) <= 160:
        raise BadRule("LINE must explain the rule in one line")
    if not 1 <= len(choices(space["GRID"])) <= 16:
        raise BadRule("a rule may try 1 to 16 settings")
    return SimpleNamespace(**{k: space[k] for k in NEEDED},
                           hash=hashlib.sha256(path.read_bytes()).hexdigest()[:16])


def file_hash(root, name) -> str:
    return hashlib.sha256((Path(root) / "strategies" / f"{name}.py").read_bytes()).hexdigest()[:16]


def choices(grid) -> list[dict]:
    return [dict(zip(grid, x)) for x in itertools.product(*grid.values())]


def names(root) -> list[str]:
    return sorted(p.stem for p in (Path(root) / "strategies").glob("*.py"))
