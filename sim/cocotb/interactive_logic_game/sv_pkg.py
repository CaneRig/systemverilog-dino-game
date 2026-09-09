"""Extract constants from the RTL instead of hand-copying them.

Every value the GUI needs -- fixed-point widths, screen size, the texture enum,
the obstacle size tables -- lives in the RTL already. Duplicating them in Python
means they drift silently the moment someone edits a package, which is exactly
how the sprite sizes here ended up wrong. So they are parsed at import time.

This is a deliberately small reader, not a SystemVerilog front end. It handles
the subset the dino sources actually use: integer `localparam`s, sized literals,
width casts, bitwise not, shifts, enum bodies, packed-struct literals, and
constant `case` tables inside functions. Anything it cannot evaluate is skipped
rather than guessed at, and decode.py falls back to a built-in default for it.
"""

import os
import re
from pathlib import Path


class PkgError(Exception):
    """The RTL could not be located or a required constant was unparseable."""


# --------------------------------------------------------------------------- #
# Locating the RTL
# --------------------------------------------------------------------------- #

def find_rtl_root(start: Path = None) -> Path:
    """Walk up from this file looking for the project's rtl/ directory.

    DINO_RTL_ROOT overrides the search, which is what you want when the test is
    run from somewhere other than the repository.
    """
    override = os.environ.get("DINO_RTL_ROOT")
    if override:
        root = Path(override)
        if not root.is_dir():
            raise PkgError(f"DINO_RTL_ROOT={override!r} is not a directory")
        return root

    here = (start or Path(__file__)).resolve()
    for parent in here.parents:
        candidate = parent / "rtl"
        if candidate.is_dir():
            return candidate
    raise PkgError(
        f"no rtl/ directory found above {here}. Set DINO_RTL_ROOT to point at it."
    )


def find_source(name: str, root: Path = None) -> Path:
    root = root or find_rtl_root()
    matches = sorted(root.rglob(name))
    if not matches:
        raise PkgError(f"{name} not found under {root}")
    return matches[0]


def read_source(name: str, root: Path = None) -> str:
    return strip_comments(find_source(name, root).read_text(errors="replace"))


# --------------------------------------------------------------------------- #
# Expression evaluation
# --------------------------------------------------------------------------- #

def strip_comments(text: str) -> str:
    text = re.sub(r"/\*.*?\*/", " ", text, flags=re.S)
    text = re.sub(r"//[^\n]*", "", text)
    return text.replace("\r\n", "\n")


_SIZED = re.compile(r"(?:(\d+)\s*)?'\s*([sS]?)\s*([dDhHbBoO])\s*([0-9a-fA-F_xXzZ]+)")
_CAST = re.compile(r"(\([^()]*\)|\b\w+\b)\s*'\s*\(")

_BASES = {"d": 10, "h": 16, "b": 2, "o": 8}


def _sized_literal(m: re.Match) -> str:
    digits = m.group(4).replace("_", "")
    if re.search(r"[xXzZ]", digits):
        raise PkgError(f"literal with X/Z cannot be evaluated: {m.group(0)!r}")
    return str(int(digits, _BASES[m.group(3).lower()]))


def _drop_casts(expr: str) -> str:
    """Turn `WIDTH'(x)` and `(WIDTH+1)'(x)` into plain `(x)`.

    Width truncation is applied afterwards from the declared type, so dropping
    the inline cast here loses nothing for the constants we care about.
    """
    while True:
        m = _CAST.search(expr)
        if not m:
            return expr
        # Find the parenthesis that the cast opens, and its partner.
        open_at = m.end() - 1
        depth = 0
        for i in range(open_at, len(expr)):
            if expr[i] == "(":
                depth += 1
            elif expr[i] == ")":
                depth -= 1
                if depth == 0:
                    expr = expr[:m.start()] + expr[open_at:i + 1] + expr[i + 1:]
                    break
        else:
            raise PkgError(f"unbalanced width cast in {expr!r}")


def to_signed(value: int, width: int) -> int:
    value &= (1 << width) - 1
    return value - (1 << width) if value & (1 << (width - 1)) else value


def eval_expr(expr: str, names: dict) -> int:
    """Evaluate a constant SystemVerilog expression."""
    expr = expr.strip()
    expr = _SIZED.sub(_sized_literal, expr)
    expr = _drop_casts(expr)
    expr = expr.replace("$clog2", "_clog2")
    # SV integer division truncates; so does Python's // for the positive
    # operands these constants use.
    expr = re.sub(r"(?<![/])/(?![/])", "//", expr)
    expr = expr.replace("<<<", "<<").replace(">>>", ">>")

    env = dict(names)
    env["_clog2"] = lambda n: max(0, int(n - 1).bit_length())
    try:
        value = eval(expr, {"__builtins__": {}}, env)   # noqa: S307
    except Exception as exc:                            # noqa: BLE001
        raise PkgError(f"cannot evaluate {expr!r}: {exc}") from exc
    if not isinstance(value, int):
        raise PkgError(f"{expr!r} did not evaluate to an integer: {value!r}")
    return value


# --------------------------------------------------------------------------- #
# localparam / enum / struct extraction
# --------------------------------------------------------------------------- #

_LOCALPARAM = re.compile(
    r"\blocalparam\b(?P<decl>[^=;]*?)\b(?P<name>\w+)\s*=\s*(?P<value>.*?);",
    re.S,
)
_STRUCT_LIT = re.compile(r"'\s*\{(?P<body>[^{}]*)\}")


def _declared_width(decl: str, names: dict):
    """Return (width, signed) from a declaration like `logic signed[N-1: 0]`."""
    signed = "signed" in decl
    m = re.search(r"\[\s*(?P<hi>[^:\]]+):\s*(?P<lo>[^\]]+)\]", decl)
    if not m:
        return None, signed
    try:
        hi = eval_expr(m.group("hi"), names)
        lo = eval_expr(m.group("lo"), names)
    except PkgError:
        return None, signed
    return hi - lo + 1, signed


def parse_localparams(text: str, names: dict = None) -> dict:
    """Evaluate every localparam in `text`, in declaration order.

    Declaration order matters: a package name must be declared before use, so a
    single forward pass resolves everything. Entries that cannot be evaluated
    (unsupported types, X/Z literals) are skipped silently -- the caller decides
    whether a missing name is fatal.
    """
    out = dict(names or {})
    for m in _LOCALPARAM.finditer(text):
        name = m.group("name")
        raw = m.group("value").strip()

        struct = _STRUCT_LIT.search(raw)
        if struct:
            fields = {}
            for part in struct.group("body").split(","):
                if ":" not in part:
                    continue
                key, val = part.split(":", 1)
                try:
                    fields[key.strip()] = eval_expr(val, out)
                except PkgError:
                    fields = None
                    break
            if fields:
                out[name] = fields
            continue

        try:
            value = eval_expr(raw, out)
        except PkgError:
            continue

        width, signed = _declared_width(m.group("decl"), out)
        if width:
            value = to_signed(value, width) if signed else value & ((1 << width) - 1)
        out[name] = value
    return out


def parse_enum(text: str, type_name: str) -> dict:
    """Return {member: value} for `typedef enum ... { ... } type_name;`."""
    m = re.search(
        r"typedef\s+enum\b[^{]*\{(?P<body>[^}]*)\}\s*" + type_name + r"\s*;",
        text, re.S,
    )
    if not m:
        raise PkgError(f"enum {type_name} not found")

    out = {}
    nxt = 0
    for item in m.group("body").split(","):
        item = item.strip()
        if not item:
            continue
        if "=" in item:
            name, val = item.split("=", 1)
            nxt = eval_expr(val, {})
            name = name.strip()
        else:
            name = item
        out[name] = nxt
        nxt += 1
    return out


def parse_case_function(text: str, func_name: str, names: dict = None) -> dict:
    """Extract a constant case table from `function ... func_name(...)`.

    Returns {selector_value: result}, with the default under the key `None`.
    Result expressions that are plain identifiers (enum members) come back as
    strings; anything numeric is evaluated.
    """
    m = re.search(
        r"function\s+automatic\b.*?\b" + func_name + r"\s*\(.*?endfunction",
        text, re.S,
    )
    if not m:
        raise PkgError(f"function {func_name} not found")
    body = m.group(0)
    names = names or {}

    table = {}
    for label, expr in re.findall(
        r"(default|[^:;\n]+?)\s*:\s*" + func_name + r"\s*=\s*([^;]+);", body
    ):
        expr = expr.strip()
        try:
            result = eval_expr(expr, names)
        except PkgError:
            result = expr                       # an enum member name

        if label.strip() == "default":
            table[None] = result
            continue
        for sel in label.split(","):
            sel = sel.strip()
            if not sel:
                continue
            try:
                table[eval_expr(sel, names)] = result
            except PkgError:
                pass

    # A ternary body (`f = cond ? a : b;`) has no case labels; skip those.
    if not table:
        raise PkgError(f"no constant case table in {func_name}")
    return table


def lookup(table: dict, key):
    return table.get(key, table.get(None))
