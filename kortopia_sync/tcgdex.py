"""Sets and cards from TCGdex's repository, https://github.com/tcgdex/cards-database, which comes as one packed file with everything in it.

A file in it is `data/<series>/<set>/<number>.ts`, with `data/<series>.ts` and `data/<series>/<set>.ts` for what it belongs to. The Asian languages
are in `data-asia`. How a card's id, name and set come from that is as in TCGdex's own server/compiler, so that the ids are those of its API.
"""
from __future__ import annotations

import collections
import re
import tarfile
from pathlib import Path
from typing import NamedTuple, Optional

from . import files, literals, printings
from .problem import Problem
from .web import Site

REPOSITORY = "https://codeload.github.com/tcgdex/cards-database/tar.gz/refs/heads/master"
ASIAN = {"ja", "ko", "zh-tw", "zh-cn", "id", "th"}
DIGITAL = "tcgp"  # a game on a phone, not cards
OTHER_SIZE = {"jumbo"}
PRODUCT = re.compile(r"(cardmarket|tcgplayer)\W+(\d+)")
MOST_BROKEN = 0.01  # the part of the files that may be unreadable before everything is taken for broken

# These print a code and a number ("SVP EN 045", "SWSH045") instead of "045/198".
CODE_SETS = {"svp": "SVP", "mep": "MEP", "sve": "SVE", "mee": "MEE", "swshp": "SWSH", "smp": "SM", "xyp": "XY",
             "bwp": "BW", "hgssp": "HGSS", "dpp": "DP"}
# These print only a number, which doesn't say which card it is.
BARE_NUMBER_SETS = {"basep", "np", "miscp"}
# What these print isn't known from TCGdex.
UNKNOWN_NUMBER_SETS = {"mfb", "30th-c", "cel25cc"}
# Numbers with letters: "TG01/TG30", where the total counts the set's cards with those letters, or just "SL1".
LETTERS_WITH_TOTAL = {"TG", "GG", "SV", "RC", "H"}
LETTERS_ALONE = {"SL", "SH", "AR", "RT"}
# The alternate artworks TCGdex keeps in the set `xya`: the set they are numbered in.
ALTERNATES = {"24a": "xy4", "28a": "g1", "54a": "xy10", "55a": "xy3", "92a": "xy6", "107a": "xy9"}
# The Classic Collections print the number of the card each one is a reprint of. Here: which card that is, by their own number.
REPRINT_OF = {
    "cel25cc": dict(zip(range(1, 26), (
        "base1-2 base1-4 base1-15 base1-73 base5-8 base5-15 gym2-15 basep-24 neo1-20 neo3-66 ex4-9 ex7-86 ex12-88 ex15-93 pop5-17 dp4-15 pl2-109 "
        "pl3-145 hgss1-107 bw1-113 bw1-114 bw4-54 xy1-97 xy6-76 sm2-60").split())),
    "30th-c": dict(zip(range(1, 31), (
        "base1-4 ex1-5 ex11-11 bw10-11 gym1-18 ex7-19 neo1-25 sm9-33 xy9-41 dp6-43 pl1-47 swsh4-50 sm4-57 base1-58 gym2-69 bw6-85 sm1-89 hgss4-94 "
        "hgss4-99 hgss4-100 bw3-101 dp4-106 xy5-106 neo4-106 ex10-108 swsh8-114 swsh9-123 swsh1-138 ecard2-149 sv02-203").split())),
}

# Every card of these carries the anniversary stamp, and these single cards too. Elsewhere TCGdex says so itself.
STAMPED_SETS = {"cel25", "cel25cc", "30th-c"}
STAMPED_CARDS = {"swshp-SWSH167", *(f"mep-{n:03}" for n in [*range(37, 64), *range(94, 111)])}
STAMPS = {"25th-celebration", "30th-anniversary"}

# TCGdex names somebody else than the card itself does. The app's scanner goes by it: this card has the artwork of DP 93.
ILLUSTRATORS = {"en/tk-dp-m-5": "Ken Sugimori"}

EXTRA = ("hp", "types", "stage", "suffix", "dexId", "regulationMark", "trainerType", "energyType")


class Catalog(NamedTuple):
    sets: list  # as `SetLine` in the server's contract
    cards: list  # as `CardLine`
    series: dict  # set id -> TCGdex's id of its series, which is part of a picture's address
    broken: list  # ids of what couldn't be read. It is there, so it hasn't disappeared
    left_out: dict  # why -> how many cards
    version: str
    english: frozenset = frozenset()  # Cardmarket's products of English cards, whichever languages were asked for
    listed: dict = {}  # set id -> [(`SetLine`, TCGdex's id of the series)] of those without cards. Some ids are there twice


def fetch(folder: Path, dry_run: bool, address: str = REPOSITORY, say=print) -> bytes:
    """The packed repository: the one we have, if there is no newer one."""
    path, about = folder / "tcgdex.tar.gz", folder / "tcgdex.json"
    known = files.read_json(about, {}) if path.exists() else {}
    host, _, rest = address.partition("://")[2].partition("/")
    site = Site(f"{address.partition('://')[0]}://{host}", patience=2 * 3600)
    answer = site.ask("/" + rest, {"If-None-Match": known["etag"]} if known.get("etag") else {})
    if answer.status == 304:
        say("TCGdex has nothing new since last time.")
        return path.read_bytes()
    if answer.status != 200:
        raise Problem(f"TCGdex's cards couldn't be fetched (the answer was {answer.status})")
    say(f"Fetched TCGdex's cards ({len(answer.data) / 1e6:.0f} MB).")
    if not dry_run:
        files.write(path, answer.data)
        files.write_json(about, {"etag": answer.headers.get("ETag")})
    return answer.data


def read(data: bytes, languages: list) -> Catalog:
    wanted = {("data-asia" if language in ASIAN else "data") for language in languages}
    texts, version = _unpack(data, wanted | {"data"})
    english = frozenset(int(number) for path, text in texts.items() if path.startswith("data/") for shop, number in PRODUCT.findall(text) if shop == "cardmarket")
    texts = {path: text for path, text in texts.items() if path.split("/")[0] in wanted}
    broken_files, objects = [], {}
    for path, text in texts.items():
        try:
            objects[path] = literals.read(text)
        except literals.NotData:
            broken_files.append(path)
    if len(broken_files) > max(5, len(texts) * MOST_BROKEN):
        raise Problem(f"{len(broken_files):,} of TCGdex's {len(texts):,} files can't be read, such as {broken_files[0]}. Their shape may have changed. "
                      "No cards were changed")
    result = Catalog([], [], {}, [], collections.Counter(), version, english, collections.defaultdict(list))
    for language in languages:
        _language(language, objects, {path: texts[path] for path in broken_files}, result)
    return result


def _unpack(data: bytes, wanted: set) -> tuple:
    import io
    texts, version = {}, ""
    try:
        with tarfile.open(fileobj=io.BytesIO(data), mode="r:gz") as archive:
            for member in archive:
                version = version or archive.pax_headers.get("comment", "")[:10]
                parts = member.name.split("/")[1:]
                if member.isfile() and len(parts) in (2, 3, 4) and parts[0] in wanted and parts[-1].endswith(".ts"):
                    texts["/".join(parts)[:-3]] = archive.extractfile(member).read().decode("utf-8", "replace")
    except (tarfile.TarError, EOFError, OSError) as e:
        raise Problem(f"TCGdex's packed file is broken or cut off ({e}). No cards were changed") from None
    if not texts:
        raise Problem("There are no cards in what TCGdex gave us. Its folders may have changed. No cards were changed")
    return texts, version


def _language(language: str, objects: dict, broken_files: dict, result: Catalog) -> None:
    top = "data-asia/" if language in ASIAN else "data/"
    folders = collections.defaultdict(dict)
    for path, value in objects.items():
        if path.startswith(top) and path.count("/") == 3:
            folder, number = path.rsplit("/", 1)
            folders[folder][number] = value
    sets, paths, lines = {}, {}, []
    for path, set_ in objects.items():
        if not path.startswith(top) or path.count("/") != 2:
            continue
        series = objects.get(path.rsplit("/", 1)[0])
        try:
            if series is None or series["id"] == DIGITAL or set_["id"] in OTHER_SIZE or not set_["name"].get(language):
                continue
            cards = {n: c for n, c in folders[path].items() if c["name"].get(language)}
            result.broken.extend(f"{language}/{set_['id']}-{p.rsplit('/', 1)[1]}" for p in broken_files if p.startswith(path + "/"))
            if not cards:
                _list_empty(language, set_, series, result)
                continue
            if language == "zh-cn" and set_["name"]["zh-cn"] == set_["name"].get("zh-tw"):
                # The set in traditional characters, listed a second time: mainland China has other sets, with ids of their own.
                result.left_out["listed as simplified Chinese, but in traditional characters"] += len(cards)
                continue
            line = _set_line(language, set_, series)
            if set_["id"] in sets:  # The one whose file has the id as its name is the right one.
                wrong = path if path.rsplit("/", 1)[1] != set_["id"] else paths[set_["id"]]
                result.left_out[f"in {wrong.split('/', 1)[1]}, which has the id of another set"] += len(cards if wrong == path else sets[set_["id"]][2])
                if wrong == path:
                    continue
            sets[set_["id"]], paths[set_["id"]] = (line, set_, cards), path
            result.series[line["id"]] = series["id"]
        except (KeyError, TypeError, AttributeError) as e:
            raise Problem(f"The set {path} doesn't look as TCGdex's sets used to ({type(e).__name__}: {e}). No cards were changed") from None
    # A set whose own file is broken has cards that would seem to have disappeared.
    if lost := [p for p in broken_files if p.startswith(top) and p.count("/") < 3]:
        raise Problem(f"TCGdex's file for a whole set or series can't be read: {', '.join(lost[:5])}. No cards were changed")

    if not sets:
        raise Problem(f"TCGdex has no cards in {language}. Its folders may have changed. No cards were changed")

    for line, set_, cards in sorted(sets.values(), key=lambda s: (s[0].get("releaseDate", ""), s[0]["id"])):
        result.sets.append(line)
        # What can't be read still has its place among the others.
        numbers = [*cards, *(i[len(line["id"]) + 1:] for i in result.broken if i.startswith(line["id"] + "-"))]
        for position, number in enumerate(sorted(numbers, key=order), 1):
            if number in cards:
                lines.append(_card_line(language, line, number, cards[number], numbers, position, sets))
    _drop_shared_products(lines, {product for path, text in broken_files.items() if path.startswith(top) for product in PRODUCT.findall(text)},
                          {"tcgplayer"} if language == "en" else {"cardmarket", "tcgplayer"})
    if language == "en":
        _mark_reprints(lines, sets)
    result.cards.extend(lines)


def _list_empty(language: str, set_: dict, series: dict, result: Catalog) -> None:
    """A set without cards is only something to look up in, so it does no harm if it says too little."""
    try:
        result.listed[f"{language}/{set_['id']}"].append((_set_line(language, set_, series), series["id"]))
    except (KeyError, TypeError, AttributeError, StopIteration):
        pass


def _set_line(language: str, set_: dict, series: dict) -> dict:
    date = set_["releaseDate"]
    if isinstance(date, dict):
        date = date.get(language) or next(iter(date.values()))
    official = set_["cardCount"]["official"]
    numbered = not (language == "en" and (set_["id"] in CODE_SETS or set_["id"] in BARE_NUMBER_SETS))
    line = {"id": f"{language}/{set_['id']}", "name": set_["name"][language], "series": series["name"].get(language), "releaseDate": date,
            "official": official if official and numbered else None}
    if language == "en" and series["id"] in ("sv", "me"):  # before that, the cards have a symbol and no letters
        line["code"] = (set_.get("abbreviations") or {}).get("official")
    return {k: v for k, v in line.items() if v is not None}


def order(number: str) -> tuple:
    """1, 2, 2a, 10, and then those that begin with letters."""
    match = re.match(r"(\D*)(\d*)(.*)", number)
    return bool(match[1]), match[1], int(match[2] or 0), match[3]


def _number(number: str) -> str:
    return "?" if number == "%3F" else number


def _card_line(language: str, set_line: dict, number: str, card: dict, siblings: list, position: int, sets: dict) -> dict:
    id_ = f"{set_line['id']}-{number}"
    try:
        found = printings.printings(card, set_line["id"])
        line = {
            "id": id_, "set": set_line["id"], "name": card["name"][language], "number": _number(number), "position": position,
            "versions": printings.versions(found), "illustrator": ILLUSTRATORS.get(id_, card.get("illustrator")),
            "rarity": card.get("rarity") if card.get("rarity") != "None" else None, "category": card.get("category"),
            "references": [{"source": "cardmarket", "id": str(r.product), "version": r.version}
                           for r in printings.references(id_, card.get("rarity"), found, printings.product(card))]
            + [{"source": "tcgplayer", "id": str(r.product), "version": r.version}
               for r in printings.tcgplayer_references(id_, found, printings.product(card, "tcgplayer"))],
            "extra": {name: card[name] for name in EXTRA if card.get(name) not in (None, [], "")},
        }
        if language == "en":
            line["printed"] = printed(id_.split("/")[1], number, set_line.get("official"), siblings, sets)
        listed = card.get("variants") if isinstance(card.get("variants"), list) else []
        standard = [v for v in listed if (v.get("size") or "standard") == "standard"]
        own_id, own_set = id_.split("/")[1], set_line["id"].split("/")[1]
        line["stamped"] = (language == "en" and (own_set in STAMPED_SETS or own_id in STAMPED_CARDS)
                           or bool(standard) and all(STAMPS & set(v.get("stamp") or []) for v in standard))
    except (KeyError, TypeError, AttributeError) as e:
        raise Problem(f"The card {id_} doesn't look as TCGdex's cards used to ({type(e).__name__}: {e}). No cards were changed") from None
    return {k: v for k, v in line.items() if v not in (None, [], {}, "", False)}


def printed(card_id: str, number: str, official: Optional[int], siblings: dict, sets: dict) -> Optional[str]:
    """What the number on an English card reads as, in the form that the app's scanner has. None when TCGdex doesn't say enough."""
    set_id = card_id[:-len(number) - 1]
    if set_id in REPRINT_OF:
        original = REPRINT_OF[set_id].get(int(re.sub(r"\D", "", number) or 0), "-")
        its_set, _, its_number = original.rpartition("-")
        if its_set not in sets:
            return None
        line, _, cards = sets[its_set]
        return printed(original, its_number, line.get("official"), cards, sets)
    if set_id == "xya":
        if ALTERNATES.get(number) not in sets:
            return None
        set_id = ALTERNATES[number]
        official = sets[set_id][0].get("official")
    if set_id in BARE_NUMBER_SETS or set_id in UNKNOWN_NUMBER_SETS:
        return None
    if code := CODE_SETS.get(set_id):
        match = re.fullmatch(rf"(?:{code})?(\d+)([ab]?)", number)
        return f"{code} {int(match[1])}{match[2]}" if match else None
    if official and (match := re.fullmatch(r"(\d+)([ab]?)", number)):
        return f"{int(match[1])}{match[2]}/{official}"
    if match := re.fullmatch(r"([A-Z]+)(\d+)", number):
        if match[1] in LETTERS_ALONE:
            return f"{match[1]}{int(match[2])}"
        if match[1] in LETTERS_WITH_TOTAL:
            total = sum(1 for n in siblings if re.fullmatch(match[1] + r"\d+", n))
            return f"{match[1]}{int(match[2])}/{match[1]}{total}"
    return None


def _drop_shared_products(lines: list, unreadable: set, shops: set) -> None:
    """Different cards with one product are mistakes at TCGdex, and nobody knows whose it is. In English it is mostly on purpose at Cardmarket, which has
    one product for the holo and the ordinary print of a card in Jungle, and the app shows its price on both: so English only has TCGplayer in `shops`.
    `unreadable` are the (shop, product) in files that can't be read: those cards count as well."""
    cards = collections.defaultdict(set)
    for line in lines:
        for r in line.get("references", []):
            cards[r["source"], r["id"]].add(line["id"])
    for product in unreadable:
        cards[product].update(("", "somebody else"))
    for line in lines:
        kept = [r for r in line.get("references", []) if r["source"] not in shops or len(cards[r["source"], r["id"]]) == 1]
        if len(kept) < len(line.get("references", [])):
            line["references"] = kept
            if not kept:
                del line["references"]


def _is_reprints(set_id: str) -> bool:
    """Sets that mostly repeat cards of other sets."""
    return (set_id.startswith(("tk-", "pop")) or re.fullmatch(r"\d{4}[a-z]+", set_id) is not None
            or set_id in ("mfb", "base4", "lc", "xy12", "cel25cc", "30th-c"))


def _mark_reprints(lines: list, sets: dict) -> None:
    """Marks the cards that are printed again, with the same name, text and illustrator, in a set of reprints: the artwork alone doesn't say
    which of the two it is. The app's scanner goes by it."""
    keys = {}
    for line in lines:
        set_id = line["set"].split("/")[1]
        card = sets[set_id][2][line["id"][len(line["set"]) + 1:]]
        if line.get("illustrator"):
            attacks = tuple((a.get("name") or {}).get("en") for a in card.get("attacks") or [])
            keys[line["id"]] = (line["name"], line["illustrator"], card.get("hp"), attacks)
    times = collections.Counter(keys.values())
    again = {keys[line["id"]] for line in lines if line["id"] in keys and _is_reprints(line["set"].split("/")[1]) and times[keys[line["id"]]] > 1}
    for line in lines:
        if keys.get(line["id"]) in again:
            line["reprinted"] = True
