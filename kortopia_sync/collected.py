"""Cards that somebody collects by hand in a folder: for each a JSON file and a PNG beside it, and one file `collected-sets.json` with what those lack.

The folder is only read. What is in it is checked by nobody, so it is data that may be wrong. docs/ARCHITECTURE.md says what is in it.
joining.py brings it together with TCGdex's cards.
"""
from __future__ import annotations

import collections
import concurrent.futures
import datetime
import hashlib
import json
import re
import struct
import unicodedata
import zlib
from pathlib import Path
from typing import NamedTuple, Optional

from . import tcgdex
from .problem import Problem

SETS = "collected-sets.json"
LANGUAGES = ("en", "ja", "zh-tw", "zh-cn")
ABOUT_A_SET = {"official", "releaseDate", "series", "name", "language", "tcgdex", "same"}
LARGEST_JSON, LARGEST_PICTURE = 100_000, 50_000_000
# The promos print these after the number, "001/SV-P", and TCGdex has them as the ids of the sets in the other Asian languages. The app's scanner goes by it.
PROMOS = {"SMP": "SM-P", "SSP": "S-P", "SVP": "SV-P", "MP": "M-P", "30thP": "30th-P"}
# What the cards print, and what TCGdex calls that in the Asian languages. The signs of the Gem Packs have no other name.
RARITIES = {
    "C": "Common", "U": "Uncommon", "R": "Rare", "RR": "Double rare", "RRR": "Triple Rare", "PR": "Rare Holo", "A": "Amazing Rare", "K": "Radiant Rare",
    "ACE": "ACE SPEC Rare", "S": "Shiny rare", "SSR": "Shiny Ultra Rare", "CHR": "Character Rare", "CSR": "Character Super Rare", "AR": "Illustration rare",
    "SAR": "Special illustration rare", "SR": "Ultra Rare", "HR": "Hyper rare", "UR": "Secret Rare", "BWR": "Black White Rare", "FUR": "Futuristic Rare",
    "RGB": "RGB Rare", **{sign: sign for sign in ("●", "◆", "★", "★★", "★★★")},
}
NO_RARITY = {"无标记", ""}
# No number of its own is printed on these. The file has a number that only counts them: "NaN4", or "FIR-3" on a card that prints "FIR".
UNNUMBERED = re.compile(r"NaN\d*|([A-Z]+)-\d+")
CODE, NUMBER = re.compile(r"[A-Za-z0-9][A-Za-z0-9.-]{0,19}"), re.compile(r"[A-Za-z0-9]{1,20}")
VERSION = re.compile(r"[a-z0-9]+(-[a-z0-9]+)*")
# What is printed at the end of a name in our letters is the same in every language.
ENDING = re.compile(r"(?<![A-Za-z])(GX|VMAX|VSTAR|V-UNION|V|EX|ex|LEGEND)$")
EXAMPLES = 8


class Card(NamedTuple):
    """As the folder has it now, or had it when it was last imported."""
    set: str  # our id of it, with the language
    label: str  # its number in the folder's file
    name: str
    number: str  # as the app shows it
    rarity: Optional[str] = None
    printed: Optional[str] = None  # as the app's scanner reads it
    versions: tuple = ()
    english: Optional[str] = None
    picture: str = ""  # the beginning of the file's SHA-256
    width: int = 0
    code: str = ""  # the folder's code of the set, if that isn't the one in our id


class Folder(NamedTuple):
    sets: dict  # our id -> {"name", "count": by the files, "by hand": what collected-sets.json says}
    cards: list
    files: dict  # picture -> where it is
    whole: bool  # all of it could be read, so that what isn't there is gone
    problems: list
    notes: list


# Reading the folder ----------------------------------------------------------------------------------------------------

def read(path: Path, languages: list) -> Optional[Folder]:
    """What it has in these languages. Raises a Problem if nobody can say what is in it."""
    try:
        names = sorted(p.name for p in path.iterdir())
    except OSError as e:
        raise Problem(f"{path} can't be read ({e.strerror}). It is the folder in KORTOPIA_COLLECTED") from None
    about = _about_the_sets(path)
    if not {about["language"], *(s["language"] for s in about["sets"].values() if "language" in s)} & set(languages):
        return None
    files = [name for name in names if name.endswith(".json") and name != SETS and not name.startswith(".")]
    if not files:
        raise Problem(f"There are no cards in {path}, the folder in KORTOPIA_COLLECTED")
    problems, notes, found, sets, pictures = [], [], collections.defaultdict(list), {}, {}
    with concurrent.futures.ThreadPoolExecutor(4) as pool:
        for name, (card, faults) in zip(files, pool.map(lambda name: _read_card(path, name), files)):
            problems += [f"{name}: {fault}" for fault in faults]
            if card:
                found[card["set_id"], key(card["card_number"])].append((name, card))
    unknown_rarities, set_names, several = collections.Counter(), collections.defaultdict(collections.Counter), []
    cards, wrong_names = [], []
    for (code, _), those in found.items():
        entry = about["sets"].get(code, {})
        language = entry.get("language", about["language"])
        if language not in languages:
            continue
        id_ = f"{language}/{PROMOS.get(code, code) if language in tcgdex.ASIAN else code}"
        card = those[0][1]
        label = card["card_number"]
        set_names[id_][card["set_name"].strip()] += len(those)
        sets.setdefault(id_, {"name": "", "count": 0, "by hand": about["sets"].get(code)})
        sets[id_]["count"] = max(sets[id_]["count"], card["set_card_number_count"])
        if len(those) > 1:
            several.append(f"{' and '.join(name for name, _ in those)} are both card {label} of {code}. Neither was used")
            continue
        rarity = card["rarity"].strip()
        if rarity not in RARITIES and rarity not in NO_RARITY:
            unknown_rarities[rarity] += 1
        unnumbered = UNNUMBERED.fullmatch(label)
        if unnumbered and not card["picture"]:
            problems.append(f"{those[0][0]}: it has no printed number, so without its picture nobody knows which card it is. It was left out")
            continue
        if card["picture"]:
            pictures[card["picture"]] = path / card["image_name"]
        own = id_.split("/")[1]
        english = english_name(card["card_name"].strip(), card["card_name_en"])
        if english is None and card["card_name_en"].strip():
            wrong_names.append(those[0][0])
        cards.append(Card(id_, label, card["card_name"].strip(), (unnumbered[1] or own) if unnumbered else label, RARITIES.get(rarity), _printed(label, own, entry),
                          tuple(card["versions"]), english, card["picture"], card["width"]))
    for id_, names_ in set_names.items():
        sets[id_]["name"] = names_.most_common(1)[0][0]
        if len(names_) > 1:
            notes.append(f"The set {id_} has {len(names_)} names in the folder. The one on most of its cards was used")
    if unknown_rarities:
        notes.append(f"Rarities that aren't known here, and were left out: {', '.join(f'{r} on {n}' for r, n in unknown_rarities.most_common(EXAMPLES))}")
    if unlisted := [id_ for id_, set_ in sets.items() if set_["by hand"] is None]:
        notes.append(f"{len(unlisted)} sets aren't in {SETS}: {some(unlisted)}")
    if wrong_names:
        notes.append(f"{len(wrong_names)} English names don't fit the card's own name, and were left out: {some(wrong_names)}")
    return Folder(sets, cards, pictures, not problems and not several, problems + several, notes)


def _about_the_sets(path: Path) -> dict:
    """What is written by hand. All of it has to be right: a wrong size makes the scanner miss the cards."""
    try:
        about = json.loads((path / SETS).read_bytes())
        fault = _fault_in(about)
    except FileNotFoundError:
        fault = "isn't there, so nobody can say which language the cards are in"
    except (OSError, ValueError, RecursionError) as e:
        fault = f"can't be read ({e})"
    if fault:
        raise Problem(f"{SETS} in the folder in KORTOPIA_COLLECTED {fault}. README.md says what is in it. Nothing from the folder was changed")
    return {"language": about["language"], "sets": about.get("sets", {})}


def _fault_in(about) -> Optional[str]:
    if not isinstance(about, dict) or not isinstance(about.get("language"), str) or not isinstance(about.get("sets", {}), dict):
        return "has to have a language, and sets"
    if about["language"] not in LANGUAGES:
        return f"has a language that isn't one of {', '.join(LANGUAGES)}"
    for code, set_ in about.get("sets", {}).items():
        if not isinstance(set_, dict) or not set(set_) <= ABOUT_A_SET:
            return f"has something else than {', '.join(sorted(ABOUT_A_SET))} for {code}"
        for field, value in set_.items():
            if value is None and field in ("official", "releaseDate", "series"):
                continue  # TCGdex is wrong about it, and nobody knows better
            if field == "official" and not (type(value) is int and 0 < value <= 1000):
                return f"has an official for {code} that isn't a number from 1 to 1000"
            if field == "releaseDate" and not _is_day(value):
                return f"has a releaseDate for {code} that isn't a day such as 2030-06-15"
            if field == "language" and value not in LANGUAGES:
                return f"has a language for {code} that isn't one of {', '.join(LANGUAGES)}"
            if field == "same" and not (isinstance(value, list) and all(isinstance(n, str) for n in value)):
                return f"has a same for {code} that isn't a list of card numbers such as [\"007\"]"
            if field not in ("official", "releaseDate", "same") and not _is_text(value):
                return f"has a {field} for {code} that isn't text"
    return None


def _is_day(value) -> bool:
    try:
        return datetime.date.fromisoformat(value).isoformat() == value
    except (ValueError, TypeError):
        return False


def _is_text(value) -> bool:
    return isinstance(value, str) and 0 < len(value.strip()) <= 200 and not any(unicodedata.category(c).startswith("C") for c in value)


def _read_card(folder: Path, name: str) -> tuple:
    """(what the file says, what is wrong). Without the first, the card can't be used at all."""
    path = folder / name
    try:
        if path.is_symlink() or not path.is_file() or path.stat().st_size > LARGEST_JSON:
            return None, ["it isn't an ordinary small file"]
        card = json.loads(path.read_bytes())
    except (OSError, ValueError, RecursionError):
        return None, ["it can't be read as JSON"]
    if not isinstance(card, dict):
        return None, ["it isn't a card"]
    card = {"rarity": "", "versions": [], "set_card_number_count": 0, "image_name": "", "card_name_en": "", **card, "picture": "", "width": 0}
    label, count, versions = card.get("card_number"), card["set_card_number_count"], card["versions"]
    if not isinstance(card.get("set_id"), str) or not CODE.fullmatch(card["set_id"]):
        return None, ["its set_id isn't the code of a set"]
    if not isinstance(label, str) or not (NUMBER.fullmatch(label) or UNNUMBERED.fullmatch(label)):
        return None, ["its card_number isn't one that is known here"]
    if not _is_text(card.get("card_name")) or not _is_text(card.get("set_name")) or not isinstance(card["rarity"], str):
        return None, ["its card_name, set_name or rarity isn't text"]
    if not isinstance(card["card_name_en"], str) or len(card["card_name_en"]) > 200:
        return None, ["its card_name_en isn't text"]
    if type(count) is not int or not 0 <= count <= 100_000:
        return None, ["its set_card_number_count isn't a number"]
    if not isinstance(versions, list) or not all(isinstance(v, str) and VERSION.fullmatch(v) for v in versions):
        return None, ["its versions aren't written as reverse-pokeball is"]
    try:
        picture, width = _read_picture(folder, card["image_name"])
    except (Problem, OSError) as e:
        return card, [f"its picture wasn't used: {e.strerror if isinstance(e, OSError) else e}"]
    return {**card, "picture": picture, "width": width}, []


def _read_picture(folder: Path, name) -> tuple:
    """The beginning of its checksum, and how wide it is."""
    if not isinstance(name, str) or not name or name != Path(name).name or "\\" in name or "\0" in name:
        raise Problem("image_name isn't the name of a file in the folder")
    path = folder / name
    if path.is_symlink() or not path.is_file():
        raise Problem("it isn't there, or isn't an ordinary file")
    if path.stat().st_size > LARGEST_PICTURE:
        raise Problem("it is too large")
    data = path.read_bytes()
    return checksum(data), _width(data)


def checksum(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()[:16]


def _width(data: bytes) -> int:
    """Of a PNG that is whole."""
    place, width, kind = 8, 0, b""
    if data.startswith(b"\x89PNG\r\n\x1a\n"):
        while kind != b"IEND" and place + 12 <= len(data):
            length, kind = struct.unpack_from(">I4s", data, place)
            end = place + 8 + length
            if end + 4 > len(data) or zlib.crc32(memoryview(data)[place + 4:end]) != struct.unpack_from(">I", data, end)[0]:
                break
            if kind == b"IHDR" and length == 13:
                width = struct.unpack_from(">I", data, place + 8)[0]
            place = end + 4
        else:
            if kind == b"IEND" and 0 < width <= 10_000:
                return width
    raise Problem("it isn't a whole PNG")


def key(number: str) -> str:
    """The same for 1, 01 and 001."""
    return str(int(number)) if number.isdigit() else number


def _printed(label: str, code: str, about: dict) -> Optional[str]:
    """What the number on the card reads as. The app can work it out itself, but not for a set without a release date."""
    if not label.isdigit():
        return None
    if about.get("official"):
        return f"{int(label)}/{about['official']}"
    return f"{int(label)}/{code}" if code.endswith("-P") else None


def english_name(name: str, english: str) -> Optional[str]:
    """Corrected where the card itself says how: it prints GX, and never "Team Rocket's" without the word for it. None if there is none, or it can't be right."""
    english = "".join(c for c in english if not unicodedata.category(c).startswith("C")).strip()
    if english.startswith("Team Rocket's ") and "火箭队" not in name and "火箭隊" not in name and "ロケット団" not in name:
        english = english[len("Team Rocket's "):]
    printed, written = ENDING.search(name), ENDING.search(english)
    if printed and written:
        return english[:written.start()] + printed[1]
    return english or None if not printed and not written else None


def missing(cards: list, count: int) -> str:
    """Which numbers of a set aren't there."""
    groups = collections.defaultdict(set)
    for card in cards:
        if card.label.isdigit():  # In a Gem Pack "2607" is card 7 of group 26.
            groups[card.label[:-2] if len(card.label) == 4 else ""].add(card.label)
    gaps = [n for prefix, there in sorted(groups.items()) for n in (
        prefix + str(i).zfill(len(max(there)) - len(prefix)) for i in range(1, int(max(there, key=int)[len(prefix):]) + 1)) if n not in there]
    more = count - len(cards) - len(gaps)
    return " and ".join(([some(gaps, 20)] if gaps else []) + ([f"{more} more, by the size of the set"] if more > 0 else []))


def some(things: list, most: int = EXAMPLES) -> str:
    return ", ".join(things[:most]) + (f" and {len(things) - most:,} more" if len(things) > most else "")
