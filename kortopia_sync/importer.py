"""The import, run by hand on a Mac: sets, cards, pictures, and the fingerprints that the app's scanner knows the cards by. In its folder:

    tcgdex.tar.gz      TCGdex's cards as they were last fetched
    pictures/          Every picture that was fetched
    pictures.json      What each address gave
    cardtool/          The app's tool that makes the fingerprints, see fingerprints.py

All of it can be fetched or built again. It is kept so that a run can be stopped, and so that the next one is fast.
"""
from __future__ import annotations

import base64
import collections
import os
import shutil
import subprocess
import sys
import time
from pathlib import Path
from typing import Optional

from . import cardcorpus, fingerprints, tcgdex
from .pictures import Pictures, smaller
from .problem import Problem
from .server import Server, TooManyRefused

CARDS_AT_A_TIME = 5000
PICTURES_AT_A_TIME = 90  # cards. The server takes 200 files and 64 MB
BYTES_AT_A_TIME = 15_000_000  # Coolify's proxy wants a delivery within 60 seconds. This takes 2 Mbit/s up
FINGERPRINTS_AT_A_TIME = 2000  # cards. About 6 MB
MOST_REMOVED = 0.1  # of a language's cards. More than that isn't asked about, but refused
SPACE_LEFT = 1_000_000_000
EXAMPLES = 8


class Import:
    def __init__(self, folder: Path, server: Server, languages: list, options, say=print, ask=None):
        self.folder, self.server, self.options, self.say = folder, server, options, say
        self.ask = ask or (_ask if sys.stdin.isatty() and sys.stdout.isatty() else None)
        self.only_set = options.set
        self.languages = [options.set.split("/")[0]] if options.set else languages
        self.problems: list = []
        self.series: dict = {}
        self.lists: Optional[tuple] = None  # the server's cards and large pictures, while they are known to be as there
        self.moving = _Progress(say)
        unknown = [l for l in self.languages if l not in ("en", "ja", "zh-tw", "zh-cn")]
        if unknown or not self.languages:
            raise Problem(f"Not a language we have cards for: {', '.join(unknown) or 'none'}. There are en, ja, zh-tw and zh-cn")

    def run(self) -> list:
        """What went wrong."""
        if sys.platform == "darwin" and not self.options.dry_run:
            # Keeps the Mac from falling asleep by itself, for as long as this program runs. Closing the lid still does it.
            subprocess.Popen(["caffeinate", "-i", "-w", str(os.getpid())], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        address = os.environ.get("KORTOPIA_CARDS_FILE") or tcgdex.REPOSITORY  # the setting is for trying the program out
        self.catalog = tcgdex.read(tcgdex.fetch(self.folder, self.options.dry_run, address, self.say), self.languages)
        if self.only_set:
            self._keep_only(self.only_set)
        count = collections.Counter(c["id"].split("/")[0] for c in self.catalog.cards)
        self.say(f"TCGdex ({self.catalog.version or 'unknown version'}) has {len(self.catalog.sets):,} sets and {len(self.catalog.cards):,} cards: "
                 + ", ".join(f"{n:,} {l}" for l, n in count.items()) + ".")
        for why, n in self.catalog.left_out.items():
            self.say(f"Left out: {n:,} {why}.")
        if self.catalog.broken:
            self.problems.append(f"{len(self.catalog.broken)} cards couldn't be read, and stay as they are on the server: {', '.join(self.catalog.broken[:EXAMPLES])}")
        for part, work in (("cards", self._cards), ("pictures", self._pictures), ("fingerprints", self._fingerprints)):
            if self.options.only in (None, part):
                try:
                    work()
                except Problem as e:
                    self.problems.append(f"{part.capitalize()}: {e}")
        return self.problems

    def _keep_only(self, set_: str) -> None:
        c = self.catalog
        self.catalog = c._replace(sets=[s for s in c.sets if s["id"] == set_], cards=[x for x in c.cards if x["set"] == set_], left_out={},
                                  broken=[b for b in c.broken if b.startswith(set_ + "-")])
        if not self.catalog.sets:
            raise Problem(f"TCGdex has no set {set_}. An id is written as en/sv01, and capitals count")

    # Sets and cards --------------------------------------------------------------------------------------------------

    def _ours(self, line: dict) -> bool:
        """Whether this run is about it."""
        if self.only_set:
            return line.get("set", line["id"]) == self.only_set
        return line["id"].split("/")[0] in self.languages

    def _cards(self) -> None:
        there_sets = {s["id"]: s for s in self.server.sets() if self._ours(s)}
        there = {c["id"]: c for c in self.server.cards() if self._ours(c)}
        sets = [s for s in self.catalog.sets if comparable(s) != comparable(there_sets.get(s["id"]))]
        cards = [c for c in self.catalog.cards if comparable(c) != comparable(there.get(c["id"]))]
        # What can't be read isn't gone, and neither is its set.
        ids = {c["id"] for c in self.catalog.cards} | set(self.catalog.broken)
        set_ids = {s["id"] for s in self.catalog.sets} | {i.rsplit("-", 1)[0] for i in self.catalog.broken}
        gone = sorted(i for i, c in there.items() if i not in ids and not c.get("removed"))
        gone_sets = sorted(i for i, s in there_sets.items() if i not in set_ids and not s.get("removed"))
        poorer = [c["id"] for c in cards if _loses(c, there.get(c["id"]))]
        self._show(there, sets, cards, gone, gone_sets, poorer)

        losses = len(gone) + len(gone_sets) + len(poorer)
        remove = losses and not self.options.dry_run and self._may_remove(there, gone, gone_sets, poorer)
        if losses and not remove and poorer:
            cards = [c for c in cards if c["id"] not in set(poorer)]
        if self.options.dry_run:
            return
        refused: list = []
        if sets:
            refused += _what_it_takes(self.server.deliver_sets, sets)
        for start in range(0, len(cards), CARDS_AT_A_TIME):
            chunk = cards[start:start + CARDS_AT_A_TIME]
            refused += _what_it_takes(self.server.deliver_cards, chunk)
            self.say(f"Delivered {start + len(chunk):,} of {len(cards):,} cards.")
        if cards:
            self.say("Prices of new cards come when the prices are fetched next time, also for the earlier days that were kept.")
        if remove:
            if gone:
                refused += self.server.deliver_cards(({"id": i, "removed": True} for i in gone), removals=len(gone)).refused
            if gone_sets:
                refused += self.server.deliver_sets(({"id": i, "removed": True} for i in gone_sets), removals=len(gone_sets)).refused
            self.say(f"Removed {len(gone):,} cards and {len(gone_sets):,} sets.")
        if refused:
            raise Problem(f"The server didn't take {len(refused)} lines, such as " + "; ".join(f"{r.get('id')}: {r.get('detail')}" for r in refused[:3]))

    def _show(self, there: dict, sets: list, cards: list, gone: list, gone_sets: list, poorer: list) -> None:
        new = [c for c in cards if c["id"] not in there or there[c["id"]].get("removed")]
        changed = [c for c in cards if c["id"] in there and not there[c["id"]].get("removed")]
        self.say(f"Compared with the server: {len(sets):,} sets new or changed, {len(new):,} new cards, {len(changed):,} changed, "
                 f"{len(self.catalog.cards) - len(cards):,} as they were, {len(gone):,} that TCGdex no longer has.")
        if new and there:
            by_set = collections.Counter(c["set"] for c in new)
            self.say("  New: " + ", ".join(f"{s} ({n})" for s, n in by_set.most_common(EXAMPLES)) + (" and more" if len(by_set) > EXAMPLES else ""))
        fields = collections.Counter(f for c in changed for f in _different(c, there[c["id"]]))
        if fields:
            self.say("  Changed: " + ", ".join(f"{f} on {n:,}" for f, n in fields.most_common()))
        lines = {c["id"]: c for c in changed}
        lost = [f"{i} {' and '.join(sorted(_loses(lines[i], there[i])))}" for i in poorer]
        for title, ids, names in (("Cards that TCGdex no longer has", gone, there), ("Sets that TCGdex no longer has", gone_sets, {}),
                                  ("Versions that would lose their price, as they are gone, are called something else now, or have no product any more", lost, {})):
            if ids:
                self.say(f"  {title}: " + ", ".join(f"{i} {names.get(i, {}).get('name', '')}".strip() for i in ids[:20])
                         + (f" and {len(ids) - 20:,} more" if len(ids) > 20 else ""))

    def _may_remove(self, there: dict, gone: list, gone_sets: list, poorer: list) -> bool:
        what = f"remove {len(gone):,} cards and {len(gone_sets):,} sets, and take versions or prices from {len(poorer):,} cards"
        count, allowed = len(gone) + len(gone_sets) + len(poorer), self.options.allow_removals
        if allowed is not None:
            if count <= allowed:
                return True
            self.problems.append(f"Cards: would {what}, which is more than --allow-removals {allowed}. That was left as it was, and the rest was delivered")
            return False
        have = collections.Counter(i.split("/")[0] for i, c in there.items() if not c.get("removed"))
        lose = collections.Counter(i.split("/")[0] for i in gone + poorer)
        many = [l for l in lose if lose[l] > max(20, have[l] * MOST_REMOVED)]
        if many:
            self.problems.append(f"Cards: would {what}, which is so many of {', '.join(many)} that something is probably wrong at TCGdex. That was left as it "
                                 f"was, and the rest was delivered. If it is right after all, run again with --allow-removals {count}")
        elif self.ask is None:
            self.problems.append(f"Cards: would {what}, and nobody is here to ask. That was left as it was. Run it in a terminal, or with --allow-removals {count}")
        elif self.ask(f"People may have these cards in their portfolio. Really {what}?"):
            return True
        else:
            self.say("Left as they were.")
        return False

    # Pictures ----------------------------------------------------------------------------------------------------------

    def _pictures(self) -> None:
        pictures = Pictures(self.folder)
        try:
            self._deliver_pictures(pictures)
        finally:
            if not self.options.dry_run:
                pictures.close()

    def _deliver_pictures(self, pictures: Pictures) -> None:
        index = pictures.index()
        there: dict = collections.defaultdict(dict)
        for line in self.server.images():
            there[line["card"]][line["size"]] = line["sha256"]
            if line.get("derived"):
                there[line["card"]]["made there"] = True  # the small one, by the server
        server_cards = [c for c in self.server.cards() if not c.get("removed")]
        on_server = {c["id"] for c in server_cards}
        lists = server_cards, {card: has["large"] for card, has in there.items() if "large" in has}
        order = self._order()

        jobs, none, done = [], collections.Counter(), collections.Counter()
        for card in sorted(self.catalog.cards, key=lambda c: order[c["set"]]):
            id_, language = card["id"], card["id"].split("/")[0]
            if id_ not in on_server and not self.options.dry_run:
                continue
            series, has = self.catalog.series[card["set"]], there.get(id_, {})
            found = pictures.candidates(id_, card["set"], series, index)
            makeshift = pictures.is_makeshift(id_, card["set"], series, has.get("large"), not self.options.dry_run)
            if "large" in has and not (makeshift and pictures.yields_to_bulk(id_, has["large"])):
                # Whatever TCGdex says today, and also if it is away: this never takes the place of something better.
                found = [c for c in found if c.source != cardcorpus.NAME]
            state = self._state(pictures, found, has, makeshift)
            if state == "none":
                none[language] += 1
            elif state == "delivered":
                done[language] += 1
            else:
                jobs.append((id_, found))
        count = collections.Counter(i.split("/")[0] for i, _ in jobs)
        for language in self.languages:
            self.say(f"Pictures, {language}: {done[language]:,} cards have theirs, {count[language]:,} to look for, {none[language]:,} that no source has.")
        if pictures.bulk is None and any(none[l] for l in cardcorpus.LANGUAGES):
            self.say("CardCorpus has pictures of many of those. README.md says how to get them.")
        elif pictures.bulk and pictures.bulk.revision != cardcorpus.REVISION:
            self.say("This program knows a newer download from CardCorpus than the one in use. README.md says how to get it.")
        if self.options.dry_run or not jobs:
            self.lists = lists
            return

        sent = collections.Counter()
        missing: list = []
        started = time.monotonic()
        for start in range(0, len(jobs), PICTURES_AT_A_TIME):
            if shutil.disk_usage(self.folder).free < SPACE_LEFT:
                raise Problem(f"Less than 1 GB is free on the disk with {self.folder}, so no more pictures were fetched")
            group = jobs[start:start + PICTURES_AT_A_TIME]
            chosen = list(pictures.pool.map(lambda job: pictures.best(job[1]), group))
            self._send(pictures, [(card, c, there.get(card, {})) for (card, _), c in zip(group, chosen) if c], sent)
            missing += [card for (card, _), c in zip(group, chosen) if not c]
            pictures.save()
            sent["looked at"] = start + len(group)
            self.moving.show(f"Pictures: {start + len(group):,} of {len(jobs):,} cards, now {group[-1][0]}", start + len(group), len(jobs), started)
        self.moving.end()
        if not sent["files"]:
            self.lists = lists
        self.say(f"Delivered {sent['files']:,} pictures of {sent['cards']:,} cards ({sent['bytes'] / 1e6:,.0f} MB): "
                 + (", ".join(f"{sent[name]:,} from {name}" for name in pictures.sources if sent[name]) or "none") + ".")
        if missing and not pictures.refused:
            self.say(f"{len(missing):,} cards got no picture, as no source had it: {', '.join(missing[:EXAMPLES])}")
        if pictures.strange:
            self.problems.append(f"Pictures: {len(pictures.strange)} answers weren't pictures, such as {pictures.strange[0]}")
        for why in pictures.refused.values():
            self.problems.append(f"Pictures: {why}, so it was left alone. {len(missing):,} cards still lack a picture. Run again later")

    def _order(self) -> dict:
        """Where a set comes: by language, the newest first."""
        return {s["id"]: (self.languages.index(s["id"].split("/")[0]), -n) for n, s in enumerate(self.catalog.sets)}

    def _state(self, pictures: Pictures, found: list, there: dict, makeshift: bool) -> str:
        # A source that gives a small picture too didn't give what the server has, if the server had to make the small one, or has none.
        poorer = makeshift or bool(found and found[0].small and ("small" not in there or there.get("made there")))
        if "large" in there and (not found or not poorer and not self.options.again and not pictures.remembers(found)):
            return "delivered"  # From another Mac, or before the folder was lost. Fetching it all again would tell us little.
        for c in found:
            if have := pictures.checksum(c.source, c.large):
                small = pictures.checksum(c.source, c.small) if c.small else None
                return "delivered" if there.get("large") == have and small in (None, there.get("small")) else "look"
            if not pictures.was_missing(c.source, c.large):
                return "look"
        return "delivered" if "large" in there else "none"

    def _send(self, pictures: Pictures, chosen: list, sent: collections.Counter) -> None:
        batch, size = [], 0
        for card, c, there in chosen:
            files = [(kind, card, pictures.content(c.source, address)) for kind, address in (("large", c.large), ("small", c.small))
                     if address and (have := pictures.checksum(c.source, address)) and there.get(kind) != have]
            if "small" in there and not there.get("made there") and there.get("large") not in (None, pictures.checksum(c.source, c.large)) and not (c.small and pictures.checksum(c.source, c.small)):
                # The server only makes the small one if it never got one, and the one it got is of the old picture.
                files.append(("small", card, smaller(pictures.content(c.source, c.large))))
            length = sum(len(content) for _, _, content in files)
            if batch and size + length > BYTES_AT_A_TIME:
                self._send_batch(batch)
                batch, size = [], 0
            batch, size = batch + files, size + length
            sent.update({"files": len(files), "cards": bool(files), "bytes": length, c.source: bool(files)})
        if batch:
            self._send_batch(batch)

    def _send_batch(self, batch: list) -> None:
        result = self.server.deliver_images(batch)
        if result.refused_count:
            self.problems.append(f"Pictures: the server didn't take {result.refused_count} of them, such as {result.refused[0].get('id')}: {result.refused[0].get('detail')}")

    # Fingerprints ------------------------------------------------------------------------------------------------------

    def _fingerprints(self) -> None:
        def say(text: str) -> None:
            self.moving.end()  # not on the line that shows how far we are
            self.say(text)

        tool = fingerprints.Tool(self.folder, say)
        if not tool.ready:
            if self.options.dry_run:
                self.say("Fingerprints for the scanner: the app's tool isn't built yet, and a dry run doesn't build it.")
                return
            why = tool.can_be_made()
            if why:
                # Not a fault: all else is as without them.
                self.say(f"Fingerprints for the scanner were left out: {why}. README.md says what they need.")
                return
            tool.make()
        method = tool.method
        there = {line["card"]: line["pictures"] for line in self.server.fingerprints(method)}
        if self.lists:
            server_cards, large = self.lists
        else:
            server_cards = [c for c in self.server.cards() if not c.get("removed")]
            large = {line["card"]: line["sha256"] for line in self.server.images() if line["size"] == "large"}
        order, place = self._order(), {c["id"]: n for n, c in enumerate(self.catalog.cards)}

        def where(card: dict) -> tuple:  # as the pictures, and what TCGdex doesn't have at the end
            set_ = card.get("set") or card["id"].rsplit("-", 1)[0]
            return order.get(set_, (len(self.languages), 0)), place.get(card["id"], len(place)), card["id"]

        jobs, done, none = _what_to_make(sorted((c for c in server_cards if self._ours(c)), key=where), large, there)
        count = collections.Counter(i.split("/")[0] for i, _ in jobs)
        for language in self.languages:
            self.say(f"Fingerprints, {language}: {done[language]:,} cards have theirs, {count[language]:,} to make, "
                     f"{none[language]:,} can't be recognised by their picture, as there is none.")
        if not jobs:
            return
        if not there:
            self.say(f"The server has no fingerprints made this way ({method}), so all are made. That is so the first time, and when "
                     "the app's scanner has a new way of making them.")
        kept = Pictures(self.folder)  # only asked which files it has, so nothing is fetched or written
        paths = {checksum: kept.file_of(checksum) for _, pictures in jobs for checksum in pictures}
        away = [card for card, pictures in jobs if not all(paths[c] for c in pictures)]
        if away:
            self.problems.append(f"Fingerprints: {len(away):,} cards have a picture on the server that isn't on this Mac, such as "
                                 f"{', '.join(away[:EXAMPLES])}: so none was made of it. `import --again` fetches the pictures again")
            jobs = [(card, pictures) for card, pictures in jobs if all(paths[c] for c in pictures)]
        if self.options.dry_run or not jobs:
            return

        sent, unread, refused = collections.Counter(), [], []
        before, started = self.server.sent, time.monotonic()
        for start in range(0, len(jobs), FINGERPRINTS_AT_A_TIME):
            group = jobs[start:start + FINGERPRINTS_AT_A_TIME]
            made, bad = tool.fingerprints({c: paths[c] for _, pictures in group for c in pictures})
            unread += [card for card, pictures in group if set(pictures) & set(bad)]
            lines = [{"card": card, "fingerprints": [{"picture": c, "data": base64.b64encode(made[c]).decode()} for c in pictures]}
                     for card, pictures in group if not set(pictures) & set(bad)]
            if lines:
                not_taken = _what_it_takes(lambda some: self.server.deliver_fingerprints(method, some), lines)
                refused += not_taken
                ids = {r.get("id") for r in not_taken}
                taken = [line for line in lines if line["card"] not in ids]
                sent.update({"cards": len(taken), "fingerprints": sum(len(line["fingerprints"]) for line in taken)})
            self.moving.show(f"Fingerprints: {start + len(group):,} of {len(jobs):,} cards, now {group[-1][0]}", start + len(group), len(jobs), started)
        self.moving.end()
        self.say(f"Delivered {sent['fingerprints']:,} fingerprints of {sent['cards']:,} cards ({(self.server.sent - before) / 1e6:,.0f} MB).")
        if unread:
            self.problems.append(f"Fingerprints: the app's cardtool couldn't read the picture of {len(unread):,} cards, such as "
                                 f"{', '.join(unread[:EXAMPLES])}")
        if refused:
            self.problems.append(f"Fingerprints: the server didn't take {len(refused):,} cards, such as "
                                 + "; ".join(f"{r.get('id')}: {r.get('detail')}" for r in refused[:3]))


def _what_to_make(cards: list, large: dict, there: dict) -> tuple:
    """(card id, pictures) for the cards that lack theirs, and by language how many have them, and how many have no picture."""
    jobs, done, none = [], collections.Counter(), collections.Counter()
    for card in cards:
        id_, pictures = card["id"], fingerprints.wanted(card["id"], large)
        if not pictures:
            none[id_.split("/")[0]] += 1
        elif sorted(pictures) == sorted(there.get(id_, [])):
            done[id_.split("/")[0]] += 1
        else:
            jobs.append((id_, pictures))
    return jobs, done, none


class _Progress:
    """One line that is written over in a terminal, and otherwise a line every minute."""

    def __init__(self, say):
        self.say, self.live, self.last = say, sys.stdout.isatty() and say is print, 0.0

    def show(self, text: str, done: int, total: int, started: float) -> None:
        took = time.monotonic() - started
        text += f", about {_long((total - done) * took / done)} left" if done < total else ""
        if self.live:
            print("\r\033[K" + text[:shutil.get_terminal_size().columns - 1], end="", flush=True)
        elif time.monotonic() - self.last > 60:
            self.say(text)
            self.last = time.monotonic()

    def end(self) -> None:
        if self.live:
            print()


def _long(seconds: float) -> str:
    minutes = int(seconds // 60) + 1
    return f"{minutes} minutes" if minutes < 90 else f"{minutes / 60:.1f} hours"


def _ask(question: str) -> bool:
    return input(f"{question} Type yes to do it: ").strip().lower() == "yes"


def comparable(line) -> dict:
    """Without what is the same as leaving it out, so that a line can be compared with the server's."""
    if not line or line.get("removed"):
        return {}
    kept = {k: v for k, v in line.items() if k != "language" and v not in (None, False, "", [], {})}
    if "references" in kept:
        kept["references"] = [{k: v for k, v in r.items() if v is not None} for r in kept["references"]]
    return kept


def _loses(line: dict, there: Optional[dict]) -> set:
    """The versions that a card on the server would no longer have, or have no product for."""
    if not there or there.get("removed"):
        return set()
    products = lambda card: {r.get("version") for r in card.get("references") or []}
    return {v for v in set(there.get("versions") or []) - set(line.get("versions") or []) | products(there) - products(line) if v}


def _what_it_takes(deliver, lines: list) -> list:
    """Delivers, and once more without what the server refused if that was so much that it saved nothing. Gives what was refused."""
    try:
        return deliver(lines).refused
    except TooManyRefused as e:
        ids = {r.get("id") for r in e.refused}
        rest = [line for line in lines if line.get("card", line.get("id")) not in ids]
        if e.count > len(e.refused) or not rest:
            raise
        return e.refused + deliver(rest).refused


def _different(line: dict, there: dict) -> list:
    a, b = comparable(line), comparable(there)
    return [f for f in sorted(a.keys() | b.keys()) if a.get(f) != b.get(f)]
