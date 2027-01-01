"""Whether TCGdex gave a card the product of another language, by Cardmarket's public list of products. Used by the import; docs/ARCHITECTURE.md has the rules in words.

The list doesn't say which language a product is in. It has the number of its expansion, and of its card, which is the same number in all languages.
A set has an expansion for each language. Cardmarket makes the Japanese one before the Chinese one, as the Japanese set is out first or on the same day.
"""
from __future__ import annotations

import collections
import json
import urllib.parse
from pathlib import Path
from typing import NamedTuple

from . import files
from .problem import Problem
from .web import Site

URL = "https://downloads.s3.cardmarket.com/productCatalog/productList/products_singles_6.json"
KEPT = "cardmarket-products.json.gz"
LANGUAGE = "ja"  # English follows the app's rules, and Chinese cards get no products from TCGdex
SHRINKS = 0.9  # A list with less than this part of the one before is taken for a broken one.
ALIKE = 0.8  # Two expansions with this part of their cards in common, seen from both, are one set in two languages.
MOSTLY = 0.5


class Product(NamedTuple):
    expansion: int
    card: int


def fetch(folder: Path, dry_run: bool, address: str = URL) -> tuple:
    """Number -> Product, and what went wrong. If there is no newer list, or it can't be used, it is the one from last time. Empty if there is none."""
    kept = files.read_json(folder / KEPT, {})
    products = {int(number): Product(*value) for number, value in kept.get("products", {}).items()}
    parts = urllib.parse.urlsplit(address)
    try:
        answer = Site(f"{parts.scheme}://{parts.netloc}").ask(parts.path, {"If-None-Match": kept["etag"]} if kept.get("etag") else {})
        if answer.status == 304:
            return products, None
        if answer.status != 200:
            raise Problem(f"It couldn't be fetched (the answer was {answer.status})")
        new = read(answer.data)
        if len(new) < len(products) * SHRINKS:
            raise Problem(f"It has only {len(new):,} products, and the one before {len(products):,}. If that is right after all, delete {folder / KEPT}")
    except Problem as e:
        return products, str(e)
    if not dry_run:
        files.write_json(folder / KEPT, {"etag": answer.headers.get("ETag"), "products": new})
    return new, None


def read(data: bytes) -> dict:
    try:
        value = json.loads(data)
        if value["version"] != 1:
            raise Problem(f"It has version {value['version']}, and only 1 is known")
        products = {p["idProduct"]: Product(p["idExpansion"], p["idMetacard"]) for p in value["products"]}
    except (ValueError, KeyError, TypeError):
        raise Problem("It doesn't look as it used to, or is cut off") from None
    if not products or any(type(n) is not int for number, p in products.items() for n in (number, *p)):
        raise Problem("It doesn't look as it used to")
    return products


def _at_cardmarket(card: dict) -> list:
    return [r for r in card.get("references") or [] if r["source"] == "cardmarket"]


def is_doubtful(card: dict) -> bool:
    """Whether its products at Cardmarket could be another language's."""
    return card["id"].startswith(LANGUAGE + "/") and bool(_at_cardmarket(card))


def with_references(card: dict, references: list) -> dict:
    """The card with these at Cardmarket, and those it has elsewhere."""
    references = references + [r for r in card.get("references") or [] if r["source"] != "cardmarket"]
    return {k: v for k, v in {**card, "references": references}.items() if k != "references" or v}


def without_other_languages(cards: list, products: dict, english: frozenset) -> tuple:
    """The cards without the references to products of another language, and what there is to say about it. `english` are the products that English cards have."""
    has = collections.defaultdict(collections.Counter)  # expansion -> its cards, and how many products each has
    for product in products.values():
        has[product.expansion][product.card] += 1
    count = collections.Counter(products[n].expansion for n in english if n in products)
    # Some English cards have a product of another language by mistake, so a few don't make an expansion English.
    in_english = {e for e, n in count.items() if n >= sum(has[e].values()) * MOSTLY}

    ours = [(card, [(r, products.get(int(r["id"]))) for r in _at_cardmarket(card)]) for card in cards if is_doubtful(card)]
    sets = collections.defaultdict(lambda: collections.defaultdict(set))  # set -> expansion -> ids of its cards
    numbers = collections.defaultdict(set)  # (set, expansion) -> products
    for card, references in ours:
        for reference, product in references:
            if product:
                sets[card["set"]][product.expansion].add(card["id"])
                numbers[card["set"], product.expansion].add(int(reference["id"]))
    foreign, home = {}, {}  # (set, expansion) -> why, and set -> the expansion that most of its cards are in
    for set_, used in sets.items():
        whole, good = len(set().union(*used.values())), []
        for e in sorted(used):
            # Most cards of a later expansion can have a product in an earlier one too. Then it is for another version of them, such as the ones with a Poké Ball.
            if e not in in_english and len(used[e]) > len(has[e]) * MOSTLY and any(len(used[e] & used[other]) > len(used[e]) * MOSTLY for other in good):
                continue
            its_cards = collections.Counter(products[n].card for n in numbers[set_, e]) if len(used[e]) > whole * MOSTLY else None
            # A Chinese set can have the cards of several Japanese ones. So what our set has of it is compared too, and not only all of it.
            first = next((other for other in sorted(has) if other < e and other not in in_english
                          and (_alike(has[other], has[e]) or its_cards and _alike(has[other], its_cards))), None)
            if e in in_english:
                foreign[set_, e] = f"expansion {e} at Cardmarket, which is the English one"
            elif first:
                foreign[set_, e] = f"expansion {e} at Cardmarket, which is a later one with the same cards as {first}"
            else:
                good.append(e)
        if good:
            home[set_] = max(good, key=lambda e: len(used[e]))

    left, why = {}, collections.defaultdict(list)
    for card, references in ours:
        its_home, good = home.get(card["set"]), []
        at_home = any(p and p.expansion == its_home for _, p in references)
        for reference, p in references:
            if not p:
                reason = "products that aren't in Cardmarket's list"
            elif (card["set"], p.expansion) in foreign:
                reason = f"the products of another language ({foreign[card['set'], p.expansion]})"
            elif p.expansion != its_home and not at_home and p.card in has[its_home]:
                reason = f"products of another set or language (expansion {p.expansion} at Cardmarket, while the set is {its_home} and has those cards too)"
            else:
                good.append(reference)
                continue
            if card["id"] not in why[card["set"], reason]:
                why[card["set"], reason].append(card["id"])
        if len(good) < len(references):
            left[card["id"]] = with_references(card, good)
    notes = [f"{set_}: TCGdex gives {len(ids):,} cards {reason}. They get no price from those until TCGdex is right. The first is {ids[0]}"
             for (set_, reason), ids in why.items()]
    return [left.get(card["id"], card) for card in cards], notes


def _alike(one: collections.Counter, other: collections.Counter) -> bool:
    common, *sizes = (sum(cards.values()) for cards in (one & other, one, other))
    return common >= ALIKE * max(sizes)
