"""The versions of a card, and which product each version is at Cardmarket and TCGplayer. Used by the import; docs/ARCHITECTURE.md has the rules in words.

For English cards the result must be what the app does today: `versions` in its Tools/tcgdex.py, and TCGdexPriceSource.swift with TCGdexOlderPrices.swift.
"""
from __future__ import annotations

import re
from collections import defaultdict
from typing import NamedTuple, Optional

SAYS_NOTHING = {"unlimited", "blue-border"}  # subtypes of the ordinary printing
EVERY_CARD_HAS_IT = "30th-anniversary"  # a stamp that is on every card of that year
FIRST = "1st-edition"
# Every reverse card of Legendary Collection has this foil. TCGdex began to say so in 2026, and called the versions something else than portfolios do.
SAYS_NOTHING_THERE = {"en/lc": "firework"}

# The sets the app had first. Each of their versions has a product of its own, so none has to give way to another.
MODERN = re.compile(r"en/(sv|me|mfb-|30th-)")
# The later EX sets have their reverse version listed as a normal or holo one with the set's logo.
LATER_EX = re.compile(r"en/ex\d")

# TCGdex only has one Cardmarket product for a card in Japanese and Chinese, the Japanese one. The Chinese card is worth something else.
WITHOUT_PRICES = {"zh-tw", "zh-cn"}

# TCGdex has the products of the two ball versions the wrong way around on these cards of White Flare: the Master Ball is always the rare one,
# but here its product costs a tenth of the other. On these the Poké Ball's product is the one with the higher number. The app sees it by
# comparing with the dollar prices, which we don't fetch.
SWAPPED_BALLS = {f"en/sv10.5w-{n:03}" for n in (
    2, 4, 7, 9, 11, 13, 15, 17, 19, 22, 24, 26, 28, 31, 33, 35, 37, 39, 41, 43, 46, 48, 50, 52, 54, 56, 58, 60, 62, 64, 66, 69, 71, 73, 75, 78)}


class Printing(NamedTuple):
    """One way the card was printed, as TCGdex lists it."""
    kind: str  # normal, holo, reverse...
    foil: Optional[str] = None
    subtype: Optional[str] = None  # None for the ordinary printing
    stamps: tuple = ()
    product: Optional[int] = None  # at Cardmarket
    has_products: bool = False  # at any shop
    tcgplayer: Optional[int] = None  # the product there

    @property
    def version(self) -> str:
        """Such as `reverse-pokeball`. Portfolios point at these, so the way they are made never changes."""
        return "-".join(filter(None, [self.kind, self.foil, self.subtype, *self.stamps])).replace(" ", "-").lower()


class Reference(NamedTuple):
    """The price of this version is that of this product."""
    version: str
    product: int


def product(thing: dict, shop: str = "cardmarket") -> Optional[int]:
    number = (thing.get("thirdParty") or {}).get(shop)
    return number if isinstance(number, int) and number > 0 else None


def printings(card: dict, set_id: str) -> list[Printing]:
    """The printings of a card in TCGdex's repository, without other sizes."""
    listed = card.get("variants")
    if not isinstance(listed, list):
        # As TCGdex's own API does it: a card that says nothing is a normal one.
        flags = listed or {}
        found = []
        for kind in ("normal", "reverse", "holo"):
            if flags.get(kind, kind == "normal"):
                stamps = [()] + [(FIRST,)] * bool(flags.get("firstEdition")) + [("w-promo",)] * bool(kind == "normal" and flags.get("wPromo"))
                found += [Printing(kind, stamps=s) for s in stamps]
        return found
    return [
        Printing(
            kind=v.get("type") or "normal",
            foil=(v.get("foil") or None) if v.get("foil") != SAYS_NOTHING_THERE.get(set_id) else None,
            subtype=None if v.get("subtype") in SAYS_NOTHING else v.get("subtype") or None,
            # Some Japanese cards have it as "1st Edition".
            stamps=tuple(s.replace(" ", "-").lower() for s in v.get("stamp") or [] if s != EVERY_CARD_HAS_IT),
            product=product(v),
            has_products=bool(v.get("thirdParty")),
            tcgplayer=product(v, "tcgplayer"),
        )
        for v in listed if (v.get("size") or "standard") == "standard"
    ]


def versions(found: list[Printing]) -> list[str]:
    """The most common first, as TCGdex has them."""
    return list(dict.fromkeys(p.version for p in found))


def references(card_id: str, rarity: Optional[str], found: list[Printing], whole: Optional[int]) -> list[Reference]:
    """Which product's price belongs to which version. `whole` is the product that is on the card itself.

    A version that is left out has no price that we are sure about. A version can have several products: the first with a price counts.
    """
    if card_id.split("/")[0] in WITHOUT_PRICES:
        return []
    result = _modern(found, whole) if MODERN.match(card_id) else _older(card_id, rarity, found, whole)
    if card_id in SWAPPED_BALLS:
        balls = {r.version: r.product for r in result if r.version in ("reverse-pokeball", "reverse-masterball")}
        if len(balls) == 2:
            right = {"reverse-pokeball": max(balls.values()), "reverse-masterball": min(balls.values())}
            result = [Reference(r.version, right.get(r.version, r.product)) for r in result]
    return list(dict.fromkeys(result))


def tcgplayer_references(card_id: str, found: list[Printing], whole: Optional[int]) -> list[Reference]:
    """Which product each version is at TCGplayer. Prices for graded cards are looked up by it. `whole` is the product that is on the card itself.

    An ordinary, a reverse and a 1st edition version often share one there, and then each of them has it. So the number alone doesn't say which version
    something is about: whoever uses it has to find that out.
    """
    if card_id.split("/")[0] in WITHOUT_PRICES:
        return []
    if any(p.tcgplayer for p in found):
        whole = None
    products = defaultdict(set)
    for p in found:
        number = p.tcgplayer or (whole if not p.foil and not p.subtype and set(p.stamps) <= {FIRST} else None)
        if number:
            products[p.version].add(number)
    return [Reference(version, numbers.pop()) for version, numbers in products.items() if len(numbers) == 1]


def _modern(found: list[Printing], whole: Optional[int]) -> list[Reference]:
    # A product on the card itself is that of its first plain version, and of the reverse one.
    if any(p.has_products for p in found):
        whole = None
    result, taken = [], False
    for p in found:
        number = p.product
        if not p.foil and not p.stamps:
            if p.kind == "reverse":
                number = number or whole
            elif whole and not taken:
                number, taken = whole, True
        if number:
            result.append(Reference(p.version, number))
    return result


def _older(card_id: str, rarity: Optional[str], found: list[Printing], whole: Optional[int]) -> list[Reference]:
    """Older cards have editions and stamps that share a product. Its price is that of the most ordinary of them, and the others have none."""
    found = list({p.version: p for p in reversed(found)}.values())[::-1]  # the first of each version
    if any(p.has_products for p in found):
        whole = None
    logo_is_reverse = bool(LATER_EX.match(card_id)) and all(p.kind != "reverse" for p in found)
    plain_reverse = any(p.kind == "reverse" and not p.stamps for p in found)
    holo_rarity = "holo" in (rarity or "").lower()

    claims = defaultdict(list)  # (product, is it the reverse's price) -> who could have it
    for index, p in enumerate(found):
        # A logo that all reverse versions of the set carry says nothing.
        logo = p.stamps == ("set-logo",) and (not plain_reverse if p.kind == "reverse" else logo_is_reverse)
        others = [s for s in p.stamps if s != FIRST and not logo]
        special = bool(p.foil or others or p.subtype not in (None, "shadowless", "shadowless-red-cheek"))
        number = p.product
        if whole and (len(found) == 1 or not special and p.subtype is None):
            number = whole
        elif number is None and FIRST not in p.stamps:
            # Cardmarket mostly has one product for both editions. Where it is only on the 1st edition, it is the unlimited one's too.
            number = next((f.product for f in found if FIRST in f.stamps and f[:3] == p[:3]
                           and [s for s in f.stamps if s != FIRST] == list(p.stamps)), None)
        if number:
            ordinary = (2 if special else 1 if FIRST in p.stamps else 0, len(others) + (p.subtype is not None), (p.kind == "holo") != holo_rarity)
            claims[number, logo or p.kind == "reverse"].append((ordinary, index, p.version))
    winners = sorted((min(who)[1:], number) for (number, _), who in claims.items())
    return [Reference(version, number) for (_, version), number in winners]
