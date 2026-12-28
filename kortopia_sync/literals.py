"""Reads the data files of TCGdex's repository. They are TypeScript, but only ever hold data: imports, one constant, and its export.

They are read as text and never run. Anything that isn't plain data is an error, so a file that begins to look different is noticed.
"""
from __future__ import annotations

import re

TOKEN = re.compile(r"""
    (?P<skip>\s+|//[^\n]*|/\*.*?\*/)
  | (?P<string>"(?:[^"\\\n]|\\.)*"|'(?:[^'\\\n]|\\.)*'|`(?:[^`\\$]|\\.)*`)
  | (?P<number>[-+]?(?:\d+\.?\d*|\.\d+)(?![\w.]))
  | (?P<word>[^\W\d][\w$]*)
  | (?P<mark>[{}\[\]:,;=<>|()?.+])
""", re.VERBOSE | re.DOTALL)
ESCAPE = re.compile(r"\\(u\{[0-9a-fA-F]+\}|u[0-9a-fA-F]{4}|x[0-9a-fA-F]{2}|\r\n|.)", re.DOTALL)
ESCAPES = {"n": "\n", "t": "\t", "r": "\r", "b": "\b", "f": "\f", "v": "\v", "0": "\0", "\n": "", "\r\n": ""}
WORDS = {"true": True, "false": False, "null": None, "undefined": None}


class NotData(ValueError):
    """The file has something else than data in it."""


class Name(str):
    """The name of another constant, such as the set that a card says it is in."""


def _unescape(match: re.Match) -> str:
    code = match[1]
    if code[0] in "ux" and len(code) > 1:
        return chr(int(code[1:].strip("{}"), 16))
    return ESCAPES.get(code, code)


def _tokens(text: str) -> list[tuple[str, str]]:
    tokens, at = [], 0
    while at < len(text):
        match = TOKEN.match(text, at)
        if not match:
            raise NotData(f"line {text.count(chr(10), 0, at) + 1}: {text[at:at + 20]!r}")
        if match.lastgroup != "skip":
            tokens.append((match.lastgroup, match[0]))
        at = match.end()
    return tokens


def _value(tokens: list, at: int) -> tuple:
    """The value that begins at token `at`, and where the next one begins."""
    kind, text = tokens[at]
    if kind == "string":
        value = ESCAPE.sub(_unescape, text[1:-1]) if "\\" in text else text[1:-1]
        if tokens[at + 1] == ("mark", "+") and tokens[at + 2][0] == "string":
            more, at = _value(tokens, at + 2)
            return value + more, at
        return value, at + 1
    if kind == "number":
        return float(text) if "." in text else int(text), at + 1
    if kind == "word":
        return (WORDS[text] if text in WORDS else Name(text)), at + 1
    if text == "[":
        items, at = [], at + 1
        while tokens[at][1] != "]" or tokens[at][0] != "mark":
            item, at = _value(tokens, at)
            items.append(item)
            at = _after_item(tokens, at, "]")
        return items, at + 1
    if text == "{":
        fields, at = {}, at + 1
        while tokens[at][1] != "}" or tokens[at][0] != "mark":
            kind, text = tokens[at]
            if kind not in ("word", "string", "number") or tokens[at + 1] != ("mark", ":"):
                raise NotData(f"a field was expected, not {text!r}")
            name = _value(tokens, at)[0] if kind == "string" else text
            fields[name], at = _value(tokens, at + 2)
            at = _after_item(tokens, at, "}")
        return fields, at + 1
    raise NotData(f"a value was expected, not {text!r}")


def _after_item(tokens: list, at: int, end: str) -> int:
    if tokens[at] == ("mark", ","):
        return at + 1
    if tokens[at] == ("mark", end):
        return at
    raise NotData(f"a comma was expected, not {tokens[at][1]!r}")


def read(text: str) -> dict:
    """The object that the file exports. A field that points to another file has a `Name`."""
    tokens = _tokens(text.lstrip("\ufeff"))
    start = next((i for i, t in enumerate(tokens) if t == ("word", "const")), None)
    if start is None:
        raise NotData("there is no constant in it")
    # const card: Card = {
    try:
        equals = tokens.index(("mark", "="), start)
        value, end = _value(tokens, equals + 1)
    except (IndexError, ValueError) as e:
        raise e if isinstance(e, NotData) else NotData("it ends in the middle")
    rest = [t for _, t in tokens[end:] if t != ";"]
    if not isinstance(value, dict) or rest[:2] != ["export", "default"] or len(rest) != 3:
        raise NotData("it is more than one constant and its export")
    return value
