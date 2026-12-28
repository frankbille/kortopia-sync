"""A packed repository like TCGdex's, made from a small description. Everything in it is invented.

    pack([series("Moss", sets=[cards_set("Moss Hollow", "moss1", {"1": card("Pebblit")})])])

A card that is a `str` is written as it is, to make a file that can't be read. `asian=True` puts a series in `data-asia`.
"""
from __future__ import annotations

import io
import json
import re
import tarfile

PLAIN = re.compile(r"[A-Za-z_]\w*")  # a field name that needs no quotes


def names(name) -> dict:
    return name if isinstance(name, dict) else {"en": name}


def card(name="Pebblit", **fields) -> dict:
    return {"name": names(name), "rarity": "Common", "category": "Pokemon", **fields}


def cards_set(file: str, id_: str, cards: dict, name=None, date="2030-01-01", official=None, **fields) -> dict:
    return {"file": file, "cards": cards, "value": {"id": id_, "name": names(name or file), "releaseDate": date,
                                                  "cardCount": {"official": len(cards) if official is None else official}, **fields}}


def series(file: str, sets: list, id_=None, name=None, asian=False) -> dict:
    return {"file": file, "sets": sets, "asian": asian, "value": {"id": id_ or file.lower(), "name": names(name or file)}}


def literal(value, style: int, depth: int = 1) -> str:
    """As TypeScript. `style` chooses the quotes."""
    pad = "\t" * depth
    if isinstance(value, dict):
        fields = [f"{pad}{key if PLAIN.fullmatch(key) else json.dumps(key)}: {literal(v, style, depth + 1)}" for key, v in value.items()]
        return "{\n" + "".join(f + ",\n" for f in fields) + "\t" * (depth - 1) + "}"
    if isinstance(value, list):
        return "[" + "".join(literal(v, style, depth + 1) + ", " for v in value) + "]"
    if isinstance(value, str):
        text = json.dumps(value, ensure_ascii=False)
        return "'" + text[1:-1].replace("'", "\\'") + "'" if style % 2 else text
    return json.dumps(value)


def source(kind: str, value: dict, style: int = 0) -> str:
    """A whole file. `kind` is Serie, Set or Card."""
    name = {"Serie": "serie", "Set": "set", "Card": "card"}[kind]
    body = literal(value, style)
    if kind == "Card":
        body = "{\n\tset: Set," + body[1:]
    end = ";" if style % 3 == 0 else ""
    return (f'import {{ {kind} }} from "../../../interfaces"{end}\n' + ('import Set from "../Set"\n' if kind == "Card" else "")
            + f"\n// invented /* for */ a test\n/* and a\n   second comment */\nconst {name}: {kind} = {body}{end}\n\nexport default {name}{end}\n")


def files(repository: list) -> dict:
    result = {}
    for s in repository:
        top = ("data-asia" if s["asian"] else "data") + "/" + s["file"]
        result[top + ".ts"] = source("Serie", s["value"])
        for n, set_ in enumerate(s["sets"]):
            result[f"{top}/{set_['file']}.ts"] = source("Set", set_["value"], n)
            for style, (number, value) in enumerate(set_["cards"].items()):
                result[f"{top}/{set_['file']}/{number}.ts"] = value if isinstance(value, str) else source("Card", value, style)
    return result


def pack(repository: list, version: str = "0123456789abcdef", extra: dict = None) -> bytes:
    out = io.BytesIO()
    with tarfile.open(fileobj=out, mode="w:gz", format=tarfile.PAX_FORMAT, pax_headers={"comment": version}, compresslevel=1) as archive:
        for path, text in {**files(repository), **(extra or {})}.items():
            data = text.encode()
            member = tarfile.TarInfo("cards-database-x/" + path)
            member.size = len(data)
            archive.addfile(member, io.BytesIO(data))
    return out.getvalue()
