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
from .collected import SETS, UNNUMBERED, Card, Folder, key

ENOUGH_ALIKE = 3  # cards with the same number and name, and more than half of the smaller set: then it is one set under two codes


class Result(NamedTuple):
    catalog: tcgdex.Catalog
    lacking: list  # ids of cards on the server that came from the folder, which it no longer has
    waiting: dict  # card that TCGdex no longer has, in a set with collected cards -> its place among the others
    pictures: dict  # card -> (picture, width)
    theirs: dict  # our id of a card -> TCGdex's ids of it and of its set, where they may differ, or None if TCGdex hasn't got it
    problems: list
    notes: list


def is_collected(line: dict) -> bool:
    return isinstance((line.get("extra") or {}).get("collected"), dict)


def mark(card: Card, theirs: Optional[str] = None, filled: Optional[dict] = None) -> dict:
    """What the server keeps about a card from the folder. `theirs` is TCGdex's id if it has the card too, and `filled` what was taken from the folder all the same."""
    value = {"as": card.label, "picture": card.picture, "width": card.width, "code": card.code, "tcgdex": theirs, "filled": filled}
    return {k: v for k, v in value.items() if v}


def remembered(line: dict) -> Card:
    """The folder's card, from what the server has."""
    kept = line["extra"]["collected"]
    own = kept.get("filled", {}) if "tcgdex" in kept else line
    return Card(line["set"], kept.get("as", ""), line["name"], line["number"], own.get("rarity"), own.get("printed"), tuple(own.get("versions", ())),
                own.get("names", {}).get("en"), kept.get("picture", ""), kept.get("width", 0), kept.get("code", ""))


def _own_fields(card: Card) -> dict:
    fields = {"rarity": card.rarity, "printed": card.printed, "versions": list(card.versions), "names": {"en": card.english} if card.english else None}
    return {f: v for f, v in fields.items() if v}


def merge(catalog: tcgdex.Catalog, folder: Optional[Folder], there: dict, there_sets: dict, agree: Callable[[str], Optional[bool]],
          removed: frozenset = frozenset()) -> Result:
    """TCGdex's cards, and those that came from the folder. Without the folder, what the server has of it stands in for it.

    `there` and `there_sets` are what the server has, by id, without the cards in `removed`. An id that is there is never given up for another one, and never comes to stand
    for another card.
    """
    return _Merge(catalog, folder, there, there_sets, agree, removed).result()


def without(catalog: tcgdex.Catalog, waiting: dict, cards: list, sets: list) -> tcgdex.Catalog:
    """When cards are removed, the others in their sets move up. `waiting` is as in Result."""
    gone, places = set(cards), collections.defaultdict(list)
    for id_, set_, place in [*((line["id"], line["set"], line.get("position", 0)) for line in catalog.cards), *((id_, *at) for id_, at in waiting.items())]:
        if id_ in gone:
            places[set_].append(place)
    left = [{**line, "position": line["position"] - sum(place < line["position"] for place in places[line["set"]])} if line["set"] in places else line
            for line in catalog.cards if line["id"] not in gone]
    return catalog._replace(cards=left, sets=[s for s in catalog.sets if s["id"] not in sets])


class _Merge:
    def __init__(self, catalog, folder, there, there_sets, agree, removed):
        self.catalog, self.folder, self.there, self.there_sets, self.agree, self.removed = catalog, folder, there, there_sets, agree, removed
        self.problems, self.notes = [], []
        self.given = {id_: remembered(line) for id_, line in there.items() if is_collected(line)}
        # What TCGdex calls the cards on the server. Where that isn't our id, the server remembers it.
        called = {id_: line["extra"]["collected"].get("tcgdex") if id_ in self.given else line.get("extra", {}).get("tcgdex", id_) for id_, line in there.items()}
        self.called = {id_: their for id_, their in called.items() if their}
        self.known = {their: id_ for id_, their in self.called.items()}
        self.ours: dict = collections.defaultdict(dict)  # set -> id -> card
        self.fresh: set = set()  # ids of those that the folder has now
        self.stays: set = set()  # ids of those that stay just as they are on the server
        self.doubtful: set = set()  # ids of those that the folder may still have, under another picture
        self.cards: dict = {}  # id -> line, of all sets that have a card from the folder
        self.set_lines: dict = {}
        self.theirs: dict = {}
        self.waiting: dict = {}

    def result(self) -> Result:
        if self.folder:
            self.folder = self._under_the_code_on_the_server(self.folder)
            for set_, cards in _by_set(self.folder.cards).items():
                self._give_ids(set_, cards)
        for id_, card in self.given.items():
            if id_ not in self.fresh:
                self.ours[card.set][id_] = card
        self.stays |= self.given.keys() - self.fresh
        self._look_for_twins()

        theirs, untouched, sets, series = _by_set(self.catalog.cards), [], [], dict(self.catalog.series)
        aliases = self._aliases()
        self.broken = self._broken(aliases)
        in_use = {own: their for their, own in aliases.items() if their in {s["id"] for s in self.catalog.sets}}
        for set_ in self.catalog.sets:
            own = aliases.get(set_["id"], set_["id"])
            if in_use.get(own, set_["id"]) != set_["id"]:
                self.problems.append(f"TCGdex has both {set_['id']} and {in_use[own]}, and here both would be {own}. The first was left out")
            elif self._may_join(set_, own, theirs.get(set_["id"], [])):
                if own in self.ours or own in aliases.values():  # The second also if TCGdex now has another set under a code that one was joined under.
                    self._join(set_, own, theirs.get(set_["id"], []))
                    series[own] = series[set_["id"]]
                else:
                    sets.append(set_)
                    untouched += theirs.get(set_["id"], [])
        for set_, cards in self.ours.items():
            # The folder is no reason to change a card of TCGdex's that can't be read today.
            for id_ in [i for i in cards if i in self.broken and i in self.there and i not in self.given and i not in self.cards]:
                del cards[id_]
            for id_, card in cards.items():
                if id_ in self.stays or id_ in self.broken and id_ in self.given and id_ not in self.cards:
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
        lacking = sorted((self.given.keys() - self.fresh - self.doubtful - self.broken) & self.stays) if self.folder else []
        for id_, line in self.cards.items():
            their = self.called.get(id_)
            if id_ not in self.theirs and (is_collected(line) or their and their != id_):
                # If TCGdex has the set and the two weren't joined today, it is another card there now.
                away = their and (their.rsplit("-", 1)[0] not in {s["id"] for s in self.catalog.sets} or id_ in self.broken)
                self.theirs[id_] = (their, their.rsplit("-", 1)[0]) if away else None
        return Result(self.catalog._replace(sets=sets, cards=cards, series=series, broken=sorted(self.broken)), lacking, self.waiting, pictures, self.theirs, self.problems, self.notes)

    # Ids

    def _under_the_code_on_the_server(self, folder: Folder) -> Folder:
        """If TCGdex's set was on the server first, and somebody has said that the folder has the same one, then it is the folder's code that isn't used."""
        has = {line["set"] for line in self.there.values()}
        joined = {self.there[id_]["set"] for id_ in self.there if id_ in self.given or self.called.get(id_, id_) != id_}
        before = {f"{card.set.split('/')[0]}/{card.code}": card.set for card in self.given.values() if card.code}
        codes = {}
        for set_, about in folder.sets.items():
            their = f"{set_.split('/')[0]}/{(about['by hand'] or {}).get('tcgdex', '')}"
            # Or TCGdex has both, and the one with the folder's code is another set, which was here first.
            theirs_first = their in has or set_ in has and their in {s["id"] for s in self.catalog.sets}
            use = before.get(set_) or (their if theirs_first and set_ not in joined else set_)
            if use != set_ and use not in folder.sets:
                codes[set_] = use
        return folder._replace(sets={codes.get(set_, set_): about for set_, about in folder.sets.items()}, cards=[
            card._replace(set=codes[card.set], code=card.set.split("/")[1]) if card.set in codes else card for card in folder.cards])

    def _give_ids(self, set_: str, cards: list) -> None:
        """An id that a card once got is kept, whatever the folder or TCGdex calls it today."""
        before = {id_: card for id_, card in self.given.items() if card.set == set_}
        # A plain "FIR" can't be told from "FIR-1" by what is printed either.
        letters = {m[1] for label in [c.label for c in [*cards, *before.values()]] if (m := UNNUMBERED.fullmatch(label))}
        is_loose = lambda card: bool(UNNUMBERED.fullmatch(card.label)) or card.label in letters
        numbered = {key(card.label): id_ for id_, card in before.items() if not is_loose(card)}
        theirs = {key(id_.rsplit("-", 1)[1]): id_ for id_, line in self.there.items() if line["set"] == set_ and id_ not in before}
        is_theirs = lambda card, id_: same_name(self.there[id_]["name"], card.name) or card.label in self._same(set_)
        both = [(card, theirs[key(card.label)]) for card in cards if not is_loose(card) and key(card.label) in theirs and key(card.label) not in numbered]
        others = [id_ for card, id_ in both if not is_theirs(card, id_)]
        if len(others) * 2 > len(both) and not before:
            self.problems.append(f"The server has a set {set_} from TCGdex with other cards than the folder. The one from the folder was left out")
            return
        if others:
            self.notes.append(f"{len(others)} cards of {set_} have another name in the folder than on the server, which has TCGdex's. The server's stay. If they are the same "
                              f"cards, write their numbers as \"same\" for the set in {SETS}: {collected.some(others)}")
        known = {card.picture: id_ for id_, card in before.items() if is_loose(card) and card.picture}
        still_loose, renamed = {card.picture for card in cards if is_loose(card)}, []
        for card in cards:
            if is_loose(card):
                continue
            id_ = numbered.get(key(card.label))
            if id_ and not same_name(before[id_].name, card.name) and "tcgdex" not in self.there[id_]["extra"]["collected"]:
                renamed.append(id_)
            if id_ is None and (their := theirs.get(key(card.label))):
                if not is_theirs(card, their):
                    continue
                id_ = their
            if id_ is None and card.picture not in still_loose:  # It had no number before, and somebody has found out which it is.
                id_ = known.get(card.picture)
            self._take(id_ or f"{set_}-{card.label}", card)
        if renamed:
            self.notes.append(f"{len(renamed)} cards of {set_} have another name in the folder than before. If they are other cards, correct the numbers there: "
                              f"{collected.some(renamed)}")
        rest = []
        without = [card.label for card in cards if is_loose(card) and not card.picture]
        if without:
            self.problems.append(f"Nobody can say which cards of {set_} these are without their pictures, so they were left out: {', '.join(without)}")
        for card in (card for card in cards if is_loose(card) and card.picture):  # First those whose picture is known, whatever the folder calls them now.
            if card.picture in known:
                self._take(known[card.picture], card)
            else:
                rest.append(card)
        labels = {card.label: id_ for id_, card in before.items() if is_loose(card) and id_ not in self.fresh}
        others = [card for card in rest if card.label in labels and same_name(before[labels[card.label]].name, card.name)]
        ids = [labels[card.label] for card in others]
        same = not others or self.agree(f"{len(ids)} cards of {set_} without a printed number have another picture than before: {collected.some(ids)}. "
                                        "Is each of them still the same card, with a better picture?")
        if not same:
            self.doubtful |= set(ids)
            self.problems.append(f"{len(ids)} cards of {set_} without a printed number have another picture than before, and nobody said that they are the same cards. "
                                 f"They stay as they were: {collected.some(ids)}")
        for card in rest:
            if card in others:
                if same:
                    self._take(labels[card.label], card)
            elif UNNUMBERED.fullmatch(card.label) or (plain_id := f"{set_}-{card.label}") in {*before, *self.removed} or (
                    plain_id in self.there and not is_theirs(card, plain_id)):
                printed = card.number if card.number != set_.split("/")[1] else "no"
                self._take(f"{set_}-{printed}-{card.picture[:10]}", card)
            else:
                self._take(plain_id, card)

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
        for id_, their in self.called.items():
            aliases[their.rsplit("-", 1)[0]] = self.there[id_]["set"]
        for set_, about in (self.folder.sets if self.folder else {}).items():
            if their := (about["by hand"] or {}).get("tcgdex"):
                aliases[f"{set_.split('/')[0]}/{their}"] = set_
        return {their: own for their, own in aliases.items() if their != own}

    def _broken(self, aliases: dict) -> set:
        """The cards that can't be read at TCGdex today, by our ids."""
        broken = set()
        for their in self.catalog.broken:
            set_, number = their.rsplit("-", 1)
            own = aliases.get(set_, set_)
            mine = {key(card.label): id_ for id_, card in self.ours.get(own, {}).items()}
            broken.add(self.known.get(their) or mine.get(key(number)) or f"{own}-{number}")
        return broken

    def _same(self, set_: str) -> list:
        """Numbers of cards that have two names, and are the same ones, as somebody said."""
        return ((self.folder.sets.get(set_, {}).get("by hand") if self.folder else None) or {}).get("same", [])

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
        if own not in self.ours and own != set_["id"]:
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
        # Nobody is asked about removing cards of a set that isn't clear.
        self.cards.update((id_, dict(line)) for id_, line in self.there.items() if id_ in came_first or line["set"] == own and id_ not in self.given)
        if came_first:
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
        other_names, taken, are_same = [], [], self._same(own)
        for line in lines:
            number = line["id"][len(set_["id"]) + 1:]
            known = self.known.get(line["id"])
            if known in self.ours[own]:
                id_ = known
            else:
                id_ = None if known and self.there[known]["set"] == own else mine.get(key(number))
            if not number.isdigit() and plain(line["name"]) in without_number and (line["id"] not in self.there or line["id"] in self.given):
                unclear.append(line["id"])
                continue
            to = id_ or known or f"{own}-{number}"
            if (to in self.there and self.called.get(to, line["id"]) != line["id"] and not same_name(self.there[to]["name"], line["name"])
                    and key(number) not in map(key, are_same)):
                taken.append(to)
                self.cards[to] = dict(self.there[to])
                continue
            if id_ is None:
                self._use(to, own, line)
                continue
            card = self.ours[own][id_]
            if not same_name(card.name, line["name"]) and card.label not in are_same:
                other_names.append(id_)
                if id_ in self.given:
                    self.stays.add(id_)
                    self.doubtful.add(id_)  # If it was removed, TCGdex's card would get its id next time.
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
        self.set_lines[own] = self._set_line(own, set_)
        if taken:
            self.problems.append(f"{len(taken)} cards of TCGdex's set {set_['id']} would get the ids of other cards that are on the server, and were left out: {collected.some(taken)}")
        if other_names:
            self.notes.append(f"{len(other_names)} cards of {own} have another name at TCGdex than in the folder. What the server has of them stays, and new ones are "
                              f"TCGdex's. If they are the same cards, write their numbers as \"same\" for the set in {SETS}: {collected.some(other_names)}")
        if unclear:
            self.notes.append(f"{len(unclear)} cards of {own} have no printed number, and may be the same at TCGdex and in the folder. What the server hasn't got of them was "
                              f"left out: {collected.some(unclear)}")

    def _use(self, id_: str, own: str, line: dict) -> None:
        self.theirs[id_] = line["id"], line["set"]
        if id_ != line["id"] and not is_collected(line):
            line = {**line, "extra": {**line.get("extra", {}), "tcgdex": line["id"]}}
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
        # What was known once isn't forgotten because TCGdex no longer says it.
        base = theirs or {k: v for k, v in {**self.there_sets.get(set_, {}), **self._listed(set_)[0]}.items() if k in ("official", "releaseDate", "series")}
        return {f: v for f, v in {"name": about["name"], **base, **by_hand, "id": set_}.items() if v is not None}

    def _put_in_order(self) -> None:
        by_set = collections.defaultdict(list)
        for id_, line in self.cards.items():
            label = line.get("extra", {}).get("collected", {}).get("as")
            by_set[line["set"]].append((label or id_.rsplit("-", 1)[1], id_))
        for set_, labels in by_set.items():
            labels += [(i[len(set_) + 1:], "") for i in self.broken if i.startswith(set_ + "-") and i not in self.cards]
            # TCGdex hasn't got these any more, but they are there until somebody has said yes.
            labels += [(id_.rsplit("-", 1)[1], id_) for id_, line in self.there.items() if line["set"] == set_ and id_ not in self.cards and id_ not in self.broken]
            for position, (_, id_) in enumerate(sorted(labels, key=lambda at: (tcgdex.order(at[0]), at[1])), 1):
                if id_ in self.cards:
                    self.cards[id_]["position"] = position
                elif id_:
                    self.waiting[id_] = set_, position


def _line(id_: str, card: Card) -> dict:
    """A card that only the folder has. It says nothing about versions, and neither do we: a copy then has none, until TCGdex says which there are."""
    return {"id": id_, "set": card.set, "name": card.name, "number": card.number, **_own_fields(card), "extra": {"collected": mark(card)}}


def _by_set(cards: list) -> dict:
    result = collections.defaultdict(list)
    for card in cards:
        result[card.set if isinstance(card, Card) else card["set"]].append(card)
    return result


def plain(name: str) -> str:
    return "".join(c for c in unicodedata.normalize("NFKC", name).casefold() if c.isalnum())


def same_name(a: str, b: str) -> bool:
    return plain(a) == plain(b)


def _share(a: dict, b: dict) -> int:
    """How many numbers have the same name in both."""
    return sum(1 for number, name in a.items() if b.get(number) == name)


def _alike(a: dict, b: dict) -> bool:
    return (same := _share(a, b)) >= ENOUGH_ALIKE and same * 2 > min(len(a), len(b))
