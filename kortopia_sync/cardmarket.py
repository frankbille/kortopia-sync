"""Cardmarket's price file, and what a card's versions cost according to it. The only file that knows how it looks inside."""
from __future__ import annotations

import datetime
import json
import re
from typing import Iterable, NamedTuple, Optional

SOURCE, CURRENCY = "cardmarket", "EUR"
URL = "https://downloads.s3.cardmarket.com/productCatalog/priceGuide/price_guide_6.json"
SINGLE_CARDS = 51  # idCategory. The others are boxes, sleeves...
LATER_EX = re.compile(r"en/ex\d")  # see `printings`

# A reverse card with one of these patterns mostly has a product of its own. Only patterns: the name of a version looks the same with a stamp, such as
# reverse-staff, and that one may only have the product of the ordinary card. So `professor-program` isn't here, as it is a stamp as well.
FOILS = re.compile(r"reverse-(pokeball|masterball|greatball|loveball|quickball|duskball|friendball|energy|team-rocket|league|player-reward|cosmos|cracked-ice"
                   r"|firework|tinsel|crosshatch|galaxy|glitter|mirror|rainbow|gold|starlight)(-|$)")

HEAD = re.compile(rb'\s*\{"version":(\d+),"createdAt":"([^"]+)","priceGuides":\[')
PRODUCT = re.compile(rb"\{[^{}]*\}")


class Strange(Exception):
    """The file isn't what it should be, so nothing in it can be trusted."""


class Amounts(NamedTuple):
    """In cents."""
    market: Optional[int]
    low: Optional[int]


class Product(NamedTuple):
    plain: Amounts
    reverse: Amounts  # the "-holo" fields. For a card without a reverse version they are not a price


class PriceFile(NamedTuple):
    day: str  # when it was made
    products: dict  # number -> Product, for the ones that were asked for
    singles: set  # numbers of all single cards
    count: int  # of products that have a price


def day_of(data: bytes) -> str:
    """The day the file says that it was made. Not when it was fetched."""
    head = HEAD.match(data)
    if not head:
        raise Strange("The price file doesn't begin as it used to")
    if head[1] != b"1":
        raise Strange(f"The price file has version {head[1].decode()}, and only 1 is known")
    try:
        return datetime.date.fromisoformat(head[2].decode()[:10]).isoformat()
    except ValueError:
        raise Strange("The price file doesn't say which day it is from") from None


def read(data: bytes, wanted: Optional[set] = None) -> PriceFile:
    """One product at a time, because the whole file as objects takes ten times the memory. Without `wanted`, no product is kept."""
    day, products, singles, count = day_of(data), {}, set(), 0
    if not data.rstrip().endswith(b"]}"):
        raise Strange("The price file ends in the middle")
    at = HEAD.match(data).end()
    for match in PRODUCT.finditer(data, at):
        if data[at:match.start()].strip() not in (b"", b","):
            raise Strange("The price file has something else than products in it")
        at = match.end()
        try:
            fields = json.loads(match[0])
            number, category = fields["idProduct"], fields["idCategory"]
            if "trend" not in fields and "trend-holo" not in fields:
                raise KeyError
        except (ValueError, KeyError):
            raise Strange("A product in the price file doesn't look as it used to") from None
        product = Product(_amounts(fields, ""), _amounts(fields, "-holo"))  # of all, so that a strange file is found before it is kept
        count += product.plain.market is not None or product.reverse.market is not None
        if category == SINGLE_CARDS:
            singles.add(number)
        if wanted and number in wanted:
            products[number] = product
    if data[at:].strip() != b"]}":
        raise Strange("The price file ends in another way than it used to")
    return PriceFile(day, products, singles, count)


def _amounts(fields: dict, suffix: str) -> Amounts:
    market = next(filter(None, (_cents(fields.get(name + suffix)) for name in ("trend", "avg30", "avg"))), None)
    return Amounts(market, _cents(fields.get("low" + suffix)))


def _cents(value) -> Optional[int]:
    """0 means no price, just as null does."""
    if value is None:
        return None
    if isinstance(value, bool) or not isinstance(value, (int, float)) or not 0 <= value < 20_000_000:
        raise Strange(f"The price file has {value!r} as an amount")
    return round(value * 100) or None


def is_reverse(card: str, version: str, versions: Iterable[str]) -> bool:
    if version.split("-")[0] == "reverse":
        return True
    return bool(LATER_EX.match(card)) and version in ("normal-set-logo", "holo-set-logo") and not any(v.split("-")[0] == "reverse" for v in versions)


def prices(card: str, versions: Iterable[str], references: Iterable[tuple], products: dict) -> dict:
    """What each version costs: version -> Amounts. `references` are (version, product), and the first with a price counts."""
    references = list(references)
    result = {}
    for version, number in references:
        product = products.get(number)
        if product is None or version in result:
            continue
        amounts = product.plain
        if is_reverse(card, version, versions):
            amounts = product.reverse
            # The price of such a product is sometimes in the plain fields. Not when another version has the same product: then those are that one's.
            if amounts.market is None and FOILS.match(version) and all(n != number for v, n in references if v != version):
                amounts = product.plain
        if amounts != (None, None):
            result[version] = amounts
    return result
