"""PokeInvest's prices for graded cards, https://www.pokeinvest.io/developers. The only file that knows how its answers look, and which of its cards and grades
are ours. docs/ARCHITECTURE.md has the rules in words.

A card is asked for by its product number at TCGplayer. Several printings often share one, and then the answer is about the ordinary one, and names the others.
"""
from __future__ import annotations

import datetime
import json
import re
import unicodedata
from typing import NamedTuple, Optional

from . import cardmarket
from .problem import Problem
from .web import Site

SOURCE, CURRENCY = "pokeinvest", "USD"
SHOP = "tcgplayer"  # whose product numbers it knows cards by
URL = "https://www.pokeinvest.io"
USER_AGENT = "price-sync"  # Nothing about who or what this is for
PAUSE = 1.0

# A price with less behind it is left out. docs/DECISIONS.md says what these cost.
LEAST_SALES = 3
OLDEST_SALE = 180  # days since the newest one

_TO_10 = [str(n) for n in range(1, 11)]
_HALVES_TO_8 = [f"{n}.5" for n in range(1, 9)]
# What it calls a grade -> the server's code, one company at a time. Left out on purpose:
#   CGC 9.5     Mint+ today, but Gem Mint on labels from before 2023, which is the `10` of today. The sales of both are in one price.
#   BGS 10      Beckett has two of them, and this doesn't say which.
#   Authentic   doesn't say if the card was altered.
#   SGC and others that the server doesn't know.
GRADES = {
    "PSA": ("psa", {g: g for g in _TO_10 + _HALVES_TO_8}),
    "CGC": ("cgc", {**{g: g for g in _TO_10 + _HALVES_TO_8}, "Pristine 10": "pristine-10", "Perfect 10": "perfect-10"}),
    "BGS": ("bgs", {**{g: g for g in _TO_10[:-1] + _HALVES_TO_8 + ["9.5"]}, "Pristine 10": "pristine-10", "Black Label 10": "black-label-10"}),
    "TAG": ("tag", {**{g: g for g in _TO_10 + _HALVES_TO_8}, "Pristine 10": "pristine-10"}),
    "ACE": ("ace", {g: g for g in _TO_10}),
}

NAME = re.compile(r"([^\[\]()#]+?)((?:\s*(?:\[[^\[\]()#]+\]|\([^\[\]()#]+\)))*)((?:\s*#\S+)+)")  # in brackets of either kind: what sets the printing apart
LANGUAGES = {"en": set(), "ja": {"japanese"}}  # which of these words are in the name of the set
LANGUAGE_WORDS = {"japanese", "chinese", "korean", "thai", "indonesian"}
PRINTING_WORDS = re.compile(r"\b((1st|first) ed|reverse|shadowless|staff|pre-?release|jumbo|stamp|(pok[eé]|master) ?ball (pattern|holo|foil))", re.I)
PATTERN_WORDS = {"ball", "cosmos", "holo", "foil", "pattern"}  # also in names, so only strange if ours doesn't have them
SAYS_LITTLE = {"ex", "gx", "v", "vmax", "vstar", "lv", "x", "energy"}
ID = re.compile(r"pi_\d+")
MOST = 20_000_000  # dollars

BALLS = ("pokeball", "masterball")
SECRET = ("holo-rainbow", "holo-gold")
PLAIN = ()
REVERSE = ("reverseholo",)


class Strange(Exception):
    """The answer isn't what it should be, so nothing in it can be trusted."""


class NoMatch(Exception):
    """It can't be said for certain that this is our card in our version. The text goes on from "12 "."""


UNKNOWN = "aren't at PokeInvest"
OTHER_CARD = "are another card there, by its number, name or language"
UNCLEAR = "are a version that can't be told from the others there"


class Reply(NamedTuple):
    status: int
    used: Optional[int]  # of the month's lookups, as the source counts them
    limit: Optional[int]
    data: bytes


class Listed(NamedTuple):
    """One printing of a card, as the source lists it."""
    id: str
    name: str
    printing: Optional[tuple]  # what is in brackets in its name. None if the name can't be read
    number: str


class Price(NamedTuple):
    cents: int
    newest: str  # the day of the newest sale


class Answer(NamedTuple):
    product: str
    set_name: str
    listed: list  # the first is the one that the prices are of
    prices: dict  # (company, grade) -> Price, in the server's codes, for those with enough behind them


class Wanted(NamedTuple):
    """A version of one of our cards."""
    card: str
    version: str
    product: str
    name: str
    number: str
    versions: tuple  # all of the card's
    sharing: tuple  # those with the same product, this one too, and those whose product we don't know: it could be this one

    @property
    def basis(self) -> str:
        """All that decides which prices are this version's. If it changes, the prices we have may be of something else."""
        return " ".join([self.product, *sorted(f"{v}={'/'.join(sorted('+'.join(p) for p in printings(self, v)))}" for v in siblings(self))])


class Source:
    def __init__(self, key: str, address: str = URL):
        if not key.isascii() or not key.isprintable() or " " in key:  # Python would show the whole key in its own error.
            raise Problem("The key for PokeInvest has a space, a line break or something else in it that a key never has")
        # Each request counts, so none is ever made a second time by itself, and no connection is kept that could turn out to be dead.
        self.site = Site(address, pause=PAUSE, patience=0, timeout=30, busy=(), headers={"User-Agent": USER_AGENT, "X-API-Key": key, "Connection": "close"})

    def ask(self, id_: str) -> Reply:
        """All prices of a card, by its id here or by TCGplayer's product number. One lookup."""
        answer = self.site.ask("/api/prices/" + id_)
        count = lambda name: int(text) if (text := (answer.headers.get(name) or "").strip()).isdecimal() else None
        return Reply(answer.status, count("X-Calls-Used"), count("X-Calls-Limit"), answer.data)


def read(data: bytes, today: datetime.date) -> Answer:
    try:
        value = json.loads(data)
        if value["currency"] != CURRENCY:
            raise Strange("its prices aren't in dollars")
        listed = [_listed(line) for line in [value, *(value.get("other_printings") or [])]]
        prices: dict = {}
        for line in value["graded"]:
            grade, price = _price(line, today)
            if grade:  # Two prices for one grade: nobody knows which is right.
                prices[grade] = None if grade in prices else price
        return Answer(str(value["tcgplayer_id"] or ""), value["set_name"] + "", listed, {grade: price for grade, price in prices.items() if price})
    except (ValueError, KeyError, TypeError, AttributeError, OverflowError, RecursionError):
        raise Strange("it doesn't look as it used to") from None


def _listed(line: dict) -> Listed:
    id_, match = line["pokeinvest_id"], NAME.fullmatch(line["name"].strip())
    if not ID.fullmatch(id_):
        raise ValueError
    numbers = set(re.findall(r"#(\S+)", match[3])) if match else ()
    if len(numbers) != 1 or PRINTING_WORDS.search(match[1]):  # which printing it is should only be in brackets
        return Listed(id_, line["name"], None, "")
    return Listed(id_, match[1], tuple(sorted(re.sub(r"[^a-z0-9]", "", p.lower()) for p in re.findall(r"[\[(]([^\])]+)[\])]", match[2]))), *numbers)


def _price(line: dict, today: datetime.date) -> tuple:
    """The grade if the server knows it, and the price if there is enough behind it."""
    company, grades = GRADES.get(line["grader"].strip().upper(), ("", {}))
    code, sales, amount = grades.get(line["grade"].strip()), line["sales"], line["median_usd"]
    if line["basis"] not in ("median", "last") or type(sales) is not int:
        raise ValueError
    if not code:
        return None, None
    if line["basis"] == "last" or sales < LEAST_SALES or amount is None:
        return (company, code), None
    newest = datetime.date.fromisoformat(line["newest_sale"]["date"])
    low, high = (amount if line.get(name) is None else line[name] for name in ("low_usd", "high_usd"))
    if any(type(n) not in (int, float) for n in (amount, low, high)) or not 0 < low <= amount <= high < MOST or newest > today + datetime.timedelta(days=1):
        raise ValueError
    return (company, code), None if is_old(newest.isoformat(), today) or not round(amount * 100) else Price(round(amount * 100), newest.isoformat())


def is_old(newest: str, today: datetime.date) -> bool:
    return (today - datetime.date.fromisoformat(newest)).days > OLDEST_SALE


# Which card it is ------------------------------------------------------------------------------------------------------------

def match(answer: Answer, wanted: Wanted) -> str:
    """The source's id of our card in our version. All has to fit: product, language, number, name and printing."""
    first = answer.listed[0]
    language = wanted.card.split("/")[0]
    named = set(re.findall(r"[a-z]+", answer.set_name.lower())) & LANGUAGE_WORDS
    if first.printing is None:  # Its name can't be read.
        raise NoMatch(UNCLEAR)
    if (answer.product != wanted.product or named != LANGUAGES.get(language)
            or not _same_number(wanted.number, first.number) or language == "en" and not _same_name(wanted.name, first.name)):
        raise NoMatch(OTHER_CARD)
    fits = [one for one in answer.listed if one.printing in printings(wanted, wanted.version)]
    if len(fits) != 1 or not _same_number(wanted.number, fits[0].number) or not can_be_told(wanted):
        raise NoMatch(UNCLEAR)
    if wanted.version in SECRET and len(answer.listed) > 1:  # Then the one that isn't called anything may be an ordinary card.
        raise NoMatch(UNCLEAR)
    # Without a line of their own, sales of our other versions could be among those of this one.
    if not all(any(one.printing in printings(wanted, other) for one in answer.listed) for other in siblings(wanted)):
        raise NoMatch(UNCLEAR)
    return fits[0].id


def siblings(wanted: Wanted) -> tuple:
    """The versions whose sales could be among those of this one, and itself. Nothing else is called a Poke Ball or a Master Ball."""
    ball = wanted.version.partition("-")[2]
    return tuple(v for v in wanted.sharing if ball in v) if ball in BALLS else wanted.sharing


def can_be_told(wanted: Wanted) -> bool:
    """Whether the source could tell this version from our others with the same product. If not, a lookup would be wasted."""
    ours = printings(wanted, wanted.version)
    others = [printings(wanted, v) for v in siblings(wanted) if v != wanted.version]
    return bool(ours) and all(other and not other & ours for other in others)


def printings(wanted: Wanted, version: str) -> set:
    """What the source may have in brackets for this version. Nothing if we don't know."""
    kind, _, rest = version.partition("-")
    if cardmarket.is_reverse(wanted.card, version, wanted.versions):
        if rest in BALLS:
            return {(rest,)}
        reverse = [v for v in wanted.sharing if cardmarket.is_reverse(wanted.card, v, wanted.versions)]
        # A pattern that all reverse cards of a set have isn't mentioned. It is the reverse one if it is alone with the ordinary one in a product.
        pattern = cardmarket.FOILS.match(version)
        alone = reverse == [version] and len(wanted.sharing) > 1 and (rest == "set-logo" or bool(pattern) and pattern.end() == len(version))  # and no stamp after it
        return {REVERSE} if not rest or kind != "reverse" or alone else set()
    if not rest:
        if kind == "holo":
            return {("holo",)} if "normal" in wanted.sharing else {PLAIN, ("holo",)}
        return {PLAIN} if kind == "normal" else set()
    if version in SECRET and wanted.versions == (version,):
        return {PLAIN, ("holo",)}  # A secret card has a number of its own and is always so. It isn't mentioned.
    return {"cosmos": {("cosmosholo",)} if kind == "holo" else set(), "1st-edition": {("1stedition",)}, "shadowless": {("shadowless",)},
            "shadowless-1st-edition": {("1stedition",), ("1stedition", "shadowless")}}.get(rest, set())


def _same_number(ours: str, theirs: str) -> bool:
    """`009` and `9/SM-P` are the same, and so are `SWSH045` and `45`."""
    one, other = (re.fullmatch(r"([A-Z]*)[- ]?0*(\d+)([A-Z]*)", n.split("/")[0].strip().upper()) for n in (ours, theirs))
    if not one or not other:
        return bool(ours) and ours.upper() == theirs.upper()
    return one[2] == other[2] and one[3] == other[3] and (one[1] == other[1] or not one[1] or not other[1])


def _same_name(ours: str, theirs: str) -> bool:
    """All words that the shorter one has are in the other. `M Pebblit EX` and `Mega Pebblit EX` are the same."""
    plain = lambda n: "".join(c for c in unicodedata.normalize("NFKD", n.lower()) if not unicodedata.combining(c) and c not in "'\u2019")
    one, other = ({"mega" if w == "m" else w for w in re.findall(r"[a-z0-9]+", plain(n))} for n in (ours, theirs))
    one, other = one - SAYS_LITTLE or one, other - SAYS_LITTLE or other
    return bool(one and other) and (one <= other or other <= one) and not (other - one) & PATTERN_WORDS
