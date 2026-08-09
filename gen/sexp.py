#!/usr/bin/env python3
"""Minimal KiCad s-expression parser / serializer + symbol library helpers.

KiCad's file formats are all s-expressions, so a parser this small is enough to
author a board, a schematic and a footprint library. A `Node` is a list whose
head is a `Symbol`; quoted strings stay `str`, and the difference is what decides
whether the serializer emits quotes.
"""

from __future__ import annotations

import re
from pathlib import Path
from typing import Union

import paths

TOKEN = re.compile(r'"(?:[^"\\]|\\.)*"|\(|\)|[^\s()]+')

# A parsed s-expression: nested lists of atoms. Symbol is an unquoted token, str a
# quoted one - the distinction the serializer needs and the only reason Symbol exists.
#
# `list` is deliberately unparameterised. A KiCad node's shape depends on its head
# symbol, so a fully recursive alias types every index access as the whole union
# and forces a cast at each of the ~200 sites that read a known-shaped child. That
# is noise, not safety: it would not catch a single real defect here. Signatures
# are typed; the tree itself stays dynamic, which is what it is.
Node = Union[str, "Symbol", list]


class Symbol(str):
    """Bare atom (unquoted token).

    A str subclass so it compares and formats as its own text, which keeps every
    lookup in this module a plain equality test.
    """

    __slots__ = ()


def parse(*, text: str) -> list[Node]:
    """Parse s-expression text into nested lists."""
    tokens = TOKEN.findall(text)
    pos = 0

    def rd() -> Node:
        nonlocal pos
        t = tokens[pos]
        pos += 1
        if t == "(":
            out: list[Node] = []
            while tokens[pos] != ")":
                out.append(rd())
            pos += 1
            return out
        if t.startswith('"'):
            return unescape(s=t[1:-1])
        return Symbol(t)

    out = []
    while pos < len(tokens):
        out.append(rd())
    return out


# The escapes KiCad's lexer understands inside a quoted string, as
# file-character -> Python-character. escape() and unescape() are inverses over
# exactly this set.
_ESCAPES = {"\\": "\\", '"': '"', "n": "\n", "t": "\t", "r": "\r"}


def escape(*, s: str) -> str:
    r"""Escape a string for a quoted s-expression token.

    A literal newline inside quotes does not survive: KiCad's lexer rejects the
    file outright (verified - the schematic fails to load, kicad-cli exits 3),
    while the two-character \\n escape loads and renders as a line break. So
    newlines and tabs have to be written as escapes rather than passed through.
    """
    out = s.replace("\\", "\\\\").replace('"', '\\"')
    return out.replace("\n", "\\n").replace("\t", "\\t").replace("\r", "\\r")


def unescape(*, s: str) -> str:
    """Undo escape() on the body of a quoted token.

    Deliberately not `s.encode().decode("unicode_escape")`, which round-trips
    through latin-1 and mojibakes every non-ASCII character - "micro uF" with a
    real micro sign came back as two characters. Stock KiCad libraries are full of
    ohm, micro, degree and plus-minus signs, and extract-kicad-libs.py is a
    parse -> dump round trip, so that corruption would be committed to
    vendor/kicad-libs/ and propagate into the schematic's lib_symbols.
    """
    if "\\" not in s:
        return s
    out: list[str] = []
    i = 0
    while i < len(s):
        if s[i] == "\\" and i + 1 < len(s) and s[i + 1] in _ESCAPES:
            out.append(_ESCAPES[s[i + 1]])
            i += 2
        else:
            out.append(s[i])
            i += 1
    return "".join(out)


def dump(*, node: Node, indent: int = 0) -> str:
    """Serialize a node back to KiCad's tab-indented s-expression text."""
    pad = "\t" * indent
    if isinstance(node, Symbol):
        return node
    if isinstance(node, str):
        return f'"{escape(s=node)}"'
    if not node:
        return "()"
    head = node[0]
    # keep short leaf forms on one line
    if all(not isinstance(c, list) for c in node[1:]):
        inner = " ".join(dump(node=c) for c in node)
        return f"({inner})"
    parts = [dump(node=head)]
    for c in node[1:]:
        if isinstance(c, list):
            parts.append("\n" + pad + "\t" + dump(node=c, indent=indent + 1))
        else:
            parts.append(" " + dump(node=c))
    return "(" + "".join(parts) + "\n" + pad + ")"


def find(*, node: list, key: Symbol) -> list | None:
    """First direct child list whose head is `key`."""
    for c in node:
        if isinstance(c, list) and c and c[0] == key:
            return c
    return None


def findall(*, node: list, key: Symbol) -> list[list]:
    """Every direct child list whose head is `key`."""
    return [c for c in node if isinstance(c, list) and c and c[0] == key]


_cache: dict[str, list] = {}


def load_lib(*, path: str) -> list:
    """Parse a symbol library, caching it - each is read many times per run.

    Raises:
        TypeError: if the file does not hold a library s-expression.

    """
    if path not in _cache:
        root = parse(text=Path(path).read_text(encoding="utf-8"))[0]
        if not isinstance(root, list):
            message = f"{path}: not a symbol library s-expression"
            raise TypeError(message)
        _cache[path] = root
    return _cache[path]


# Resolved lazily against vendor/kicad-libs first, so importing this module does
# not require a KiCad install.
LIBPATH = {
    "Device": paths.symbol_lib(name="Device"),
    "power": paths.symbol_lib(name="power"),
    "RF_Module": paths.symbol_lib(name="RF_Module"),
    "Connector_Generic": paths.symbol_lib(name="Connector_Generic"),
    paths.NAME: str(paths.SYM_LIB),
}


def get_symbol(*, lib_id: str) -> tuple[list, dict[str, tuple[float, float]]]:
    """Return (renamed_symbol_node, {pin_number: (x, y)}) for 'Lib:Name'.

    Raises:
        KeyError: if the library holds no symbol of that name.

    """
    lib, name = lib_id.split(":", 1)
    root = load_lib(path=LIBPATH[lib])
    for s in findall(node=root, key=Symbol("symbol")):
        if s[1] != name:
            continue
        node = list(s)
        node[1] = lib_id  # lib_symbols uses the fully-qualified name
        pins = {}
        for sub in findall(node=node, key=Symbol("symbol")):
            for p in findall(node=sub, key=Symbol("pin")):
                at = find(node=p, key=Symbol("at"))
                pad_number = find(node=p, key=Symbol("number"))
                if at and pad_number:
                    pins[str(pad_number[1])] = (float(at[1]), float(at[2]))
        return node, pins
    message = f"symbol {lib_id} not found"
    raise KeyError(message)
