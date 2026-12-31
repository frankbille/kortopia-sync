"""The cards that were collected by hand in a folder, together with TCGdex's and those on the server. docs/ARCHITECTURE.md has the rules in words.

What came from the folder is remembered on the server and nowhere else: such a card has `collected` in its `extra`, see `mark`. So nothing is lost with a folder
or a Mac, and an import without the folder knows which cards it has to leave alone.
"""
from __future__ import annotations

import collections
import itertools
import unicodedata
from typing import Callable, NamedTuple, Optional

from . import collected, tcgdex
from .collected import SETS, UNNUMBERED, Card, Folder

ENOUGH_ALIKE = 3  # cards with the same number and name, and more than half of the smaller set: then it is one set under two codes


class Result(NamedTuple):
    catalog: tcgdex.Catalog
    lacking: list  # ids of cards on the server that came from the folder, which it no longer has
    pictures: dict  # card -> (picture, width)
    theirs: dict  # our id of a card -> TCGdex's ids of it and of its set, where they differ
    problems: list
    notes: list


def is_collected(line: dict) -> bool:
    return isinstance((line.get("extra") or {}).get("collected"), dict)


def mark(card: Card, theirs: Optional[str] = None, filled: Optional[dict] = None) -> dict:
    """What the server keeps about a card from the folder. `theirs` is TCGdex's id if it has the card too, and `filled` what was taken from the folder all the same."""
    value = {"as": card.label, "picture": card.picture, "width": card.width, "tcgdex": theirs, "filled": filled}
    return {k: v for k, v in value.items() if v}


def remembered(line: dict) -> Card:
    """The folder's card, from what the server has."""
    kept = line["extra"]["collected"]
    own = kept.get("filled", {}) if "tcgdex" in kept else line
    return Card(line["set"], kept.get("as", ""), line["name"], line["number"], own.get("rarity"), own.get("printed"), tuple(own.get("versions", ())),
                own.get("names", {}).get("en"), kept.get("picture", ""), kept.get("width", 0))


def _own_fields(card: Card) -> dict:
    fields = {"rarity": card.rarity, "printed": card.printed, "versions": list(card.versions), "names": {"en": card.english} if card.english else None}
    return {f: v for f, v in fields.items() if v}


def merge(catalog: tcgdex.Catalog, folder: Optional[Folder], there: dict, there_sets: dict, agree: Callable[[str], Optional[bool]]) -> Result:
    """TCGdex's cards, and those that came from the folder. Without the folder, what the server has of it stands in for it.

    `there` and `there_sets` are what the server has, by id, without what is removed. An id that is there is never given up for another one.
    """
    return _Merge(catalog, folder, there, there_sets, agree).result()


def without(catalog: tcgdex.Catalog, cards: list, sets: list) -> tcgdex.Catalog:
    """When cards are removed, the others in their sets move up."""
    gone, places = set(cards), collections.Counter()
    touched = {line["set"] for line in catalog.cards if line["id"] in gone}
    left = []
    for line in catalog.cards:
        if line["id"] not in gone:
            places[line["set"]] += 1
            left.append({**line, "position": places[line["set"]]} if line["set"] in touched else line)
    return catalog._replace(cards=left, sets=[s for s in catalog.sets if s["id"] not in sets])


class _Merge:
    def __init__(self, catalog, folder, there, there_sets, agree):
        self.catalog, self.folder, self.there, self.there_sets, self.agree = catalog, folder, there, there_sets, agree
        self.problems, self.notes = [], []
        self.given = {id_: remembered(line) for id_, line in there.items() if is_collected(line)}
        self.ours: dict = collections.defaultdict(dict)  # set -> id -> card
        self.fresh: set = set()  # ids of those that the folder has now
        self.stays: set = set()  # ids of those that stay just as they are on the server
        self.doubtful: set = set()  # ids of those that the folder may still have, under another picture
        self.cards: dict = {}  # id -> line, of all sets that have a card from the folder
        self.set_lines: dict = {}
        self.theirs: dict = {}

    def result(self) -> Result:
        if self.folder:
            for set_, cards in _by_set(self.folder.cards).items():
                self._give_ids(set_, cards)
        for id_, card in self.given.items():
            if id_ not in self.fresh:
                self.ours[card.set][id_] = card
        self.stays |= self.given.keys() - self.fresh
        self._look_for_twins()

        theirs, untouched, sets, series = _by_set(self.catalog.cards), [], [], dict(self.catalog.series)
        aliases = self._aliases()
        for set_ in self.catalog.sets:
            own = aliases.get(set_["id"], set_["id"])
            if self._may_join(set_, own, theirs.get(set_["id"], [])):
                if own in self.ours:
                    self._join(set_, own, theirs.get(set_["id"], []))
                    series[own] = series[set_["id"]]
                else:
                    sets.append(set_)
                    untouched += theirs.get(set_["id"], [])
        for set_, cards in self.ours.items():
            for id_, card in cards.items():
                if id_ in self.stays:
                    self.cards[id_] = dict(self.there[id_])
                elif id_ not in self.cards:
                    self.cards[id_] = _line(id_, card)
            if cards:
                series.setdefault(set_, self._listed(set_)[1])
                self.set_lines.setdefault(set_, self._set_line(set_, None))
        self._put_in_order()
        languages = list(dict.fromkeys(s["id"].split("/")[0] for s in [*self.catalog.sets, *self.set_lines.values()]))
        sets = sorted([*sets, *self.set_lines.values()], key=lambda s: (languages.index(s["id"].split("/")[0]), s.get("releaseDate", ""), s["id"]))
        by_set = _by_set([*untouched, *self.cards.values()])
        cards = [line for s in sets for line in sorted(by_set.get(s["id"], []), key=lambda line: line.get("position", 0))]
        pictures = {id_: (card.picture, card.width) for cards_ in self.ours.values() for id_, card in cards_.items()
                    if card.picture and is_collected(self.cards.get(id_, {}))}
        # What the folder no longer has, and TCGdex hasn't either.
        lacking = sorted((self.given.keys() - self.fresh - self.doubtful) & self.stays) if self.folder else []
        return Result(self.catalog._replace(sets=sets, cards=cards, series=series), lacking, pictures, self.theirs, self.problems, self.notes)

    # Ids

    def _give_ids(self, set_: str, cards: list) -> None:
        """An id that a card once got is kept, whatever the folder or TCGdex calls it today."""
        before = {id_: card for id_, card in self.given.items() if card.set == set_}
        # A plain "FIR" can't be told from "FIR-1" by what is printed either.
        letters = {m[1] for label in [c.label for c in [*cards, *before.values()]] if (m := UNNUMBERED.fullmatch(label))}
        is_loose = lambda card: bool(UNNUMBERED.fullmatch(card.label)) or card.label in letters
        numbered = {card.label: id_ for id_, card in before.items() if not is_loose(card)}
        for card in cards:
            if not is_loose(card):
                self._take(numbered.get(card.label, f"{set_}-{card.label}"), card)
        known = {card.picture: id_ for id_, card in before.items() if is_loose(card) and card.picture}
        rest = []
        for card in filter(is_loose, cards):  # First those whose picture is known, whatever the folder calls them now.
            if card.picture in known:
                self._take(known[card.picture], card)
            else:
                rest.append(card)
        labels = {card.label: id_ for id_, card in before.items() if is_loose(card) and id_ not in self.fresh}
        others = [card for card in rest if card.label in labels and card.picture and same_name(before[labels[card.label]].name, card.name)]
        ids = [labels[card.label] for card in others]
        same = not others or self.agree(f"{len(ids)} cards of {set_} without a printed number have another picture than before: {collected.some(ids)}. "
                                        "Is each of them still the same card, with a better picture?")
        if not same:
            self.doubtful |= set(ids)
            self.problems.append(f"{len(ids)} cards of {set_} without a printed number have another picture than before, and nobody said that they are the same cards. "
                                 f"They stay as they were: {collected.some(ids)}")
        for card in rest:
            if card in others or not card.picture and card.label in labels:
                if same or card not in others:
                    self._take(labels[card.label], card)
            elif UNNUMBERED.fullmatch(card.label) or f"{set_}-{card.label}" in before:
                printed = card.number if card.number != set_.split("/")[1] else "no"
                self._take(f"{set_}-{printed}-{card.picture[:10]}", card)
            else:
                self._take(f"{set_}-{card.label}", card)

    def _take(self, id_: str, card: Card) -> None:
        if id_ in self.fresh:
            self.problems.append(f"The folder has {id_} twice with the same picture, also as {card.label}. The second was left out")
            return
        if not card.picture and id_ in self.given:  # It couldn't be read today.
            card = card._replace(picture=self.given[id_].picture, width=self.given[id_].width)
        self.ours[card.set][id_] = card
        self.fresh.add(id_)

    def _aliases(self) -> dict:
        """TCGdex's id of a set -> ours, where somebody has said that the two are one."""
        aliases = {}
        for id_, line in self.there.items():
            if id_ in self.given and (their := line["extra"]["collected"].get("tcgdex")):
                aliases[their.rsplit("-", 1)[0]] = line["set"]
        for set_, about in (self.folder.sets if self.folder else {}).items():
            if their := (about["by hand"] or {}).get("tcgdex"):
                aliases[f"{set_.split('/')[0]}/{their}"] = set_
        return aliases

    # The same set or card twice

    def _look_for_twins(self) -> None:
        """Two sets in the folder that are one."""
        names = {set_: self._names(set_) for set_, cards in self.ours.items() if cards.keys() & self.fresh}
        twins = [(a, b) for a, b in itertools.combinations(names, 2) if a.split("/")[0] == b.split("/")[0] and _alike(names[a], names[b])]
        for a, b in twins:
            self.problems.append(f"The folder seems to have one set under two codes, {a} and {b}. What isn't on the server yet of the two was left out")
        for set_ in {set_ for pair in twins for set_ in pair}:
            self._leave_out(set_)

    def _leave_out(self, set_: str) -> None:
        """What isn't on the server doesn't come, and what is there stays as it is."""
        self.ours[set_] = {id_: card for id_, card in self.ours[set_].items() if id_ in self.given}
        self.stays |= self.ours[set_].keys()
        if not self.ours[set_]:
            del self.ours[set_]

    def _names(self, set_: str) -> dict:
        return {key(card.label): plain(card.name) for card in self.ours[set_].values() if card.label.isdigit()}

    def _may_join(self, set_: dict, own: str, lines: list) -> bool:
        """Whether TCGdex's set is used. If it can't be the one it seems to be, nobody guesses: what the server has stays, and what is new doesn't come."""
        if set_["id"].split("/")[0] not in {s.split("/")[0] for s in self.ours}:
            return True
        names = {key(line["id"][len(set_["id"]) + 1:]): plain(line["name"]) for line in lines}
        if own in self.ours:
            mine = self._names(own)
            both = len(names.keys() & mine.keys())
            if _share(names, mine) * 2 >= both if both else same_name(self._name(own), set_["name"]) or not lines:
                return True
            what = f"TCGdex's set {set_['id']} has the code of a set from the folder, and other cards"
        else:
            own = next((s for s in self.ours if s.split("/")[0] == set_["id"].split("/")[0] and (
                _alike(names, self._names(s)) or same_name(self._name(s), set_["name"]) and _share(names, self._names(s)))), None)
            if own is None:
                return True
            what = (f"TCGdex's set {set_['id']} seems to be {own} from the folder under another code. If it is, write \"tcgdex\": \"{set_['id'].split('/')[1]}\" for "
                    f"it in {SETS}, and the ids stay as they are")
        came_first = {line["id"] for line in lines if line["id"] in self.there and line["id"] not in self.given}
        if came_first and not self.ours[own].keys() & self.given.keys():
            self.problems.append(f"{what}. The one from the folder was left out")
            del self.ours[own]
            return True
        self.problems.append(f"{what}. TCGdex's was left out")
        self.stays |= self.ours[own].keys() & self.given.keys()
        if own in self.there_sets:
            self.set_lines[own] = dict(self.there_sets[own])
        if came_first:
            self.cards.update((id_, dict(self.there[id_])) for id_ in came_first)
            self.set_lines.setdefault(set_["id"], dict(self.there_sets.get(set_["id"], set_)))
        return False

    def _join(self, set_: dict, own: str, lines: list) -> None:
        mine = {key(card.label): id_ for id_, card in self.ours[own].items()}
        without_number = {plain(card.name) for card in self.ours[own].values() if UNNUMBERED.fullmatch(card.label)}
        # TCGdex calls such a card "no1" or whatever somebody thought of, so nobody can say which of ours it is. The one that is on the server stays.
        came_first = {plain(line["name"]) for line in lines if not line["id"][len(set_["id"]) + 1:].isdigit() and line["id"] in self.there and line["id"] not in self.given}
        unclear = [id_ for id_, card in self.ours[own].items() if UNNUMBERED.fullmatch(card.label) and plain(card.name) in came_first and id_ not in self.given]
        for id_ in unclear:
            del self.ours[own][id_]
        other_names, are_same = [], (self.folder and self.folder.sets.get(own, {}).get("by hand") or {}).get("same", [])
        for line in lines:
            number = line["id"][len(set_["id"]) + 1:]
            id_ = mine.get(key(number))
            if not number.isdigit() and plain(line["name"]) in without_number and (line["id"] not in self.there or line["id"] in self.given):
                unclear.append(line["id"])
                continue
            if id_ is None:
                self._use(f"{own}-{number}", own, line)
                continue
            card = self.ours[own][id_]
            if not same_name(card.name, line["name"]) and card.label not in are_same:
                other_names.append(id_)
                if id_ in self.given:
                    self.stays.add(id_)
                else:
                    del self.ours[own][id_]
                    self._use(f"{own}-{number}", own, line)
                continue
            if id_ not in self.there and own == set_["id"]:  # Nobody has it yet, so it gets TCGdex's own.
                del self.ours[own][id_]
                self.fresh.discard(id_)
                id_ = line["id"]
                self.ours[own][id_] = card
                self.fresh.add(id_)
            filled = {f: v for f, v in _own_fields(card).items() if not line.get(f)}
            self._use(id_, own, {**line, **filled, "number": card.number, "extra": {**line.get("extra", {}), "collected": mark(card, line["id"], filled)}})
            self.stays.discard(id_)
        # What can't be read at TCGdex today is still there.
        for broken in self.catalog.broken:
            if broken.startswith(set_["id"] + "-") and (id_ := mine.get(key(broken[len(set_["id"]) + 1:]))) in self.given:
                self.stays.add(id_)
        self.set_lines[own] = self._set_line(own, set_)
        if other_names:
            self.notes.append(f"{len(other_names)} cards of {own} have another name at TCGdex than in the folder. What the server has of them stays, and new ones are "
                              f"TCGdex's. If they are the same cards, write their numbers as \"same\" for the set in {SETS}: {collected.some(other_names)}")
        if unclear:
            self.notes.append(f"{len(unclear)} cards of {own} have no printed number, and may be the same at TCGdex and in the folder. What the server hasn't got of them was "
                              f"left out: {collected.some(unclear)}")

    def _use(self, id_: str, own: str, line: dict) -> None:
        if id_ != line["id"]:
            self.theirs[id_] = line["id"], line["set"]
        self.cards[id_] = {**line, "id": id_, "set": own}

    # Sets, and the order of the cards

    def _name(self, set_: str) -> str:
        about = self.folder.sets.get(set_) if self.folder else None
        return (about or self.there_sets.get(set_) or {}).get("name", "")

    def _listed(self, set_: str) -> tuple:
        """What TCGdex says about a set that it lists without cards, and its series there. It has some under a wrong name or id, so the name has to be right too."""
        found = [(line, series) for line, series in self.catalog.listed.get(set_, []) if same_name(line["name"], self._name(set_))]
        return found[0] if len(found) == 1 else ({}, "")

    def _set_line(self, set_: str, theirs: Optional[dict]) -> dict:
        about = self.folder.sets.get(set_) if self.folder else None
        if about is None:
            return dict(self.there_sets.get(set_) or theirs or {"id": set_, "name": set_.split("/")[1]})
        by_hand = {f: v for f, v in (about["by hand"] or {}).items() if f in ("name", "official", "releaseDate", "series")}
        base = theirs or {k: v for k, v in self._listed(set_)[0].items() if k in ("official", "releaseDate", "series")}
        return {f: v for f, v in {"name": about["name"], **base, **by_hand, "id": set_}.items() if v is not None}

    def _put_in_order(self) -> None:
        by_set = collections.defaultdict(list)
        for id_, line in self.cards.items():
            label = line.get("extra", {}).get("collected", {}).get("as")
            by_set[line["set"]].append((label or id_[len(line["set"]) + 1:], id_))
        for set_, labels in by_set.items():
            there = {label for label, _ in labels}
            labels += [(b, "") for b in (i[len(set_) + 1:] for i in self.catalog.broken if i.startswith(set_ + "-")) if b not in there]
            for position, (_, id_) in enumerate(sorted(labels, key=lambda at: (tcgdex.order(at[0]), at[1])), 1):
                if id_:
                    self.cards[id_]["position"] = position


def _line(id_: str, card: Card) -> dict:
    """A card that only the folder has. It says nothing about versions, and neither do we: a copy then has none, until TCGdex says which there are."""
    return {"id": id_, "set": card.set, "name": card.name, "number": card.number, **_own_fields(card), "extra": {"collected": mark(card)}}


def _by_set(cards: list) -> dict:
    result = collections.defaultdict(list)
    for card in cards:
        result[card.set if isinstance(card, Card) else card["set"]].append(card)
    return result


def key(number: str) -> str:
    """TCGdex may write 1 or 01 where the folder has 001."""
    return str(int(number)) if number.isdigit() else number


def plain(name: str) -> str:
    return "".join(c for c in unicodedata.normalize("NFKC", name).casefold() if c.isalnum())


def same_name(a: str, b: str) -> bool:
    return plain(a) == plain(b)


def _share(a: dict, b: dict) -> int:
    """How many numbers have the same name in both."""
    return sum(1 for number, name in a.items() if b.get(number) == name)


def _alike(a: dict, b: dict) -> bool:
    return (same := _share(a, b)) >= ENOUGH_ALIKE and same * 2 > min(len(a), len(b))
