"""The daily job: fetches Cardmarket's price file, keeps it, works out what each card's versions cost, and delivers that.

Which product belongs to which version is on the server already, as the cards' references. In the folder:

    price-files/cardmarket/2030-06-15.json.gz   The file as it came. The only thing here that can't be fetched again
    delivered/cardmarket/2030-06-15.json.gz     What the server was given for that day, to see what is new and what is gone
    delivered/cardmarket/given.json.gz          Every price there ever was, so that an old one is never left behind
    price-files/cardmarket/not-used/            Files that looked wrong. If they were right after all, they are still here
    fetched.json                                So that a file we have isn't fetched again
"""
from __future__ import annotations

import datetime
import gzip
import hashlib
import json
import os
import re
import time
import urllib.parse
import zlib
from pathlib import Path
from typing import NamedTuple, Optional

from . import cardmarket, files
from .problem import Problem
from .server import Server
from .web import Site

# Raise it when a rule in `cardmarket` changes: all kept days are then worked out again.
RULES = 1

ALARM_DAYS = 3  # Cardmarket makes a file every night. Nothing new for so long is a fault somewhere.
SHRINKS = 0.9  # A file, or a day's prices, with less than this part of the one before is taken for a broken one.
CATCHING_UP = 20 * 60  # Seconds for earlier days in one run. The rest are done in the next ones.
NEW_CARDS_DAYS = 30
MANY_NEW_CARDS = 20
DAY = re.compile(r"\d{4}-\d{2}-\d{2}\.")
GIVEN = "given.json.gz"
NOTHING = (None, None)


class Card(NamedTuple):
    versions: list
    references: list  # (version, product)


class Prices:
    def __init__(self, folder: Path, server: Server, dry_run: bool = False, trust: bool = False, url: str = cardmarket.URL, say=print):
        self.folder, self.server, self.dry_run, self.trust, self.say = folder, server, dry_run, trust, say
        self.kept = folder / "price-files" / cardmarket.SOURCE
        self.delivered = folder / "delivered" / cardmarket.SOURCE
        parts = urllib.parse.urlsplit(url)
        self.site, self.path = Site(f"{parts.scheme}://{parts.netloc}"), parts.path
        self.fetched: Optional[bytes] = None  # in a dry run, the file that isn't kept
        self.problems: list = []
        self.address = server.site.address
        self.newest = ""  # the last day the server has prices of, or is about to get
        self.given: dict = {}  # "card\tversion" -> whether the server may show a price for it

    def run(self, again: Optional[tuple] = None) -> list:
        """What went wrong. `again` is the first and last day to send once more, whatever was sent before."""
        self.say(f"kortopia-sync {os.environ.get('KORTOPIA_VERSION', 'from a copy of the repository')}")
        self._part("Cardmarket", self._fetch)
        self._part("Prices", lambda: self._deliver(again))
        return self.problems

    def _part(self, name: str, work) -> None:
        try:
            work()
        except Problem as e:
            self.problems.append(f"{name}: {e}")

    # The file ------------------------------------------------------------------------------------------------------

    def days(self) -> list:
        """The days there is a file for, newest first."""
        return sorted((p.name[:10] for p in self.kept.glob("*.json.gz") if DAY.match(p.name)), reverse=True)

    def _data(self, day: str) -> bytes:
        if self.fetched is not None and day == cardmarket.day_of(self.fetched):
            return self.fetched
        try:
            return gzip.decompress((self.kept / f"{day}.json.gz").read_bytes())
        except (OSError, EOFError, zlib.error):
            raise Problem("It is broken") from None

    def _fetch(self) -> None:
        days = self.days()
        known = files.read_json(self.folder / "fetched.json", {}) if days else {}
        headers = {"If-None-Match": known["etag"]} if known.get("etag") and known.get("day") == days[0] else {}
        answer = self.site.ask(self.path, headers)
        if answer.status == 304:
            self.say(f"Cardmarket has no newer price file than the one of {days[0]}, which we have.")
            return
        if answer.status != 200:
            raise Problem(f"The price file couldn't be fetched (the answer was {answer.status})")
        try:
            file = self._checked(answer.data, days, known.get("count", 1))
        except Problem:
            if not self.dry_run and len(answer.data) > 100_000:
                files.write(self.kept / "not-used" / f"{datetime.date.today()}.json.gz", gzip.compress(answer.data, 6, mtime=0))
            raise
        if days and file.day < days[0]:
            raise Problem(f"Cardmarket gave us an old price file, of {file.day}. We have the one of {days[0]}, and go on with that")
        self.say(f"Fetched Cardmarket's price file of {file.day}, with prices of {file.count:,} products." + (" We had one from that day already." if file.day in days else ""))
        if self.dry_run:
            self.fetched = answer.data
            return
        files.write(self.kept / f"{file.day}.json.gz", gzip.compress(answer.data, 6, mtime=0))
        files.write_json(self.folder / "fetched.json", {"etag": answer.headers.get("ETag"), "day": file.day, "count": file.count})

    def _checked(self, data: bytes, days: list, before: int) -> cardmarket.PriceFile:
        try:
            file = cardmarket.read(data)
        except cardmarket.Strange as e:
            raise Problem(f"{e}. It changes no prices") from None
        if file.day > (datetime.date.today() + datetime.timedelta(days=1)).isoformat():
            raise Problem(f"The price file says it is from {file.day}, which is in the future")
        if file.count < before * SHRINKS and not self.trust:
            raise Problem(f"The price file has prices of only {file.count:,} products, and the one before of {before:,}. "
                          "It changes no prices. If it is right after all, run again with --trust")
        return file

    # The prices ----------------------------------------------------------------------------------------------------

    def _deliver(self, again: Optional[tuple]) -> None:
        days = self.days()
        if self.fetched is not None:
            days = sorted({*days, cardmarket.day_of(self.fetched)}, reverse=True)
        if not days:
            raise Problem("There is no price file yet, so there is nothing to deliver")
        if again and not any(again[0] <= d <= again[1] for d in days):
            raise Problem(f"There is no price file from {again[0]} to {again[1]}. We have from {days[-1]} to {days[0]}")
        cards, there = self._cards()
        references = hashlib.sha256(json.dumps([RULES, sorted(cards.items())]).encode()).hexdigest()

        self._read_given(days)
        started, waiting = time.monotonic(), 0
        for day in days:
            record = self._read_record(day)
            forced = bool(again and again[0] <= day <= again[1])
            made_from = f"{references}-{self._checksum(day)}"
            if again and not forced or not forced and record.get("from") == made_from:
                continue
            if day != days[0] and not forced and time.monotonic() - started > CATCHING_UP:
                waiting += 1
                continue
            self._deliver_day(day, days, cards, there, made_from, record, forced)
        self._take_away_leftovers(there)
        if waiting:
            self.say(f"{waiting} earlier days are still to be worked out again. The next run goes on with them.")
        if not again:
            self._look_for_new_cards(days, cards)
            self._check_age(days[0])

    def _checksum(self, day: str) -> str:
        """Of the file, as it is at the end of the packed one: the file of a day can be replaced by a newer one."""
        if self.fetched is not None and day == cardmarket.day_of(self.fetched):
            return zlib.crc32(self.fetched).to_bytes(4, "little").hex()
        with open(self.kept / f"{day}.json.gz", "rb") as f:
            return f.read()[-8:-4].hex()

    def _cards(self) -> tuple:
        """What the server has: id -> Card for those with a reference to Cardmarket, and the ids of all that aren't removed."""
        cards, there = {}, set()
        for line in self.server.cards():
            if line.get("removed"):
                continue
            there.add(line["id"])
            references = [(r["version"], int(r["id"])) for r in line.get("references") or []
                          if r.get("source") == cardmarket.SOURCE and r.get("version") is not None and str(r.get("id")).isdigit()]
            if references:
                cards[line["id"]] = Card(line.get("versions") or [], references)
        if not there:
            raise Problem("The server has no cards yet, so no prices were delivered. Run the import on the Mac first. The price file is kept")
        if not cards:
            raise Problem(f"None of the server's {len(there):,} cards says which Cardmarket product it is, so no prices were delivered. "
                          "Run the import on the Mac again. The price file is kept")
        return cards, there

    def _deliver_day(self, day: str, days: list, cards: dict, there: set, made_from: str, record: dict, forced: bool) -> None:
        wanted = {number for card in cards.values() for _, number in card.references}
        try:
            products = cardmarket.read(self._data(day), wanted).products
        except (cardmarket.Strange, Problem) as e:
            self.problems.append(f"The kept price file of {day} can't be used ({e}). Put it back from the backup. Without one, remove it: the server keeps "
                                 "what it has of that day")
            return
        new = {f"{card}\t{version}": list(amounts) for card, (versions, refs) in cards.items()
               for version, amounts in cardmarket.prices(card, versions, refs, products).items()}
        if not new and day == days[0]:
            raise Problem(f"None of the {len(wanted):,} products that the server's cards point to has a price in the file of {day}, so nothing was delivered")

        old, unsure = record.get("prices", {}), set(record.get("unsure", ()))
        newest = day == self.newest
        had = {*old, *unsure, *(key for key, shown in self.given.items() if shown and newest)}
        gone = {key for key in had if key not in new and _card(key) in there}
        if len(gone) > max(100, len(had) * (1 - SHRINKS)) and not self.trust:
            raise Problem(f"{len(gone):,} of {len(had):,} prices would be gone on {day}, so nothing was delivered. Something is wrong with the price "
                          "file or the cards' references. If it is right after all, run again with --trust")
        lines = {key: amounts for key, amounts in new.items() if forced or key in unsure or old.get(key) != amounts}
        if self.dry_run:
            self.say(f"{day}: would deliver {len(lines):,} of {len(new):,} prices, and take {len(gone):,} away.")
            return
        if forced or not record and not newest:  # Nobody knows what the server has of that day, so it is told about every price there ever was.
            gone |= {key for key in self.given if key not in new and _card(key) in there}
        # The newest day a price has is what the server shows, however old it is. So what has no price today must be known as that before an earlier
        # day is delivered.
        if not newest:
            self._take_away({key for key in new if key not in self.given})
        if lines or gone:
            # Written before it is sent: if the run is stopped now, the next one knows what the server may have.
            files.write_json(self._record(day), {"server": self.address, "prices": old, "unsure": sorted(unsure | lines.keys())})
            if newest:
                self.given.update(dict.fromkeys(lines, True))
                self._save_given()
            result = self._send(day, {**lines, **dict.fromkeys(gone, NOTHING)})
            languages: dict = {}
            for key in new:
                language = key.split("/")[0]
                languages[language] = languages.get(language, 0) + 1
            self.say(f"{day}: {len(new):,} prices ({', '.join(f'{n:,} {l}' for l, n in sorted(languages.items()))}). Sent {len(lines):,}: {result.added:,} new, "
                     f"{result.changed:,} changed, {result.unchanged:,} as they were" + (f", {len(gone):,} no longer have a price." if gone else "."))
        files.write_json(self._record(day), {"server": self.address, "from": made_from, "prices": new})
        if newest and gone:
            self.given.update(dict.fromkeys(gone, False))
            self._save_given()
        if day == days[0]:
            files.write(self.folder / "newest-delivered", day.encode())

    def _send(self, day: str, lines: dict):
        result = self.server.deliver_prices(cardmarket.SOURCE, cardmarket.CURRENCY, day, map(_line, lines.items()))
        if result.refused_count:
            raise Problem(f"The server didn't take {result.refused_count:,} of the prices of {day}, such as "
                          + "; ".join(f"{r.get('id')}: {r.get('detail')}" for r in result.refused[:3]) + ". The next run tries again")
        return result

    def _take_away(self, keys: set) -> None:
        """Says that these have no price on the newest day."""
        if keys:
            self._send(self.newest, dict.fromkeys(keys, NOTHING))
            self.given.update(dict.fromkeys(keys, False))
            self._save_given()

    def _take_away_leftovers(self, there: set) -> None:
        """A card that was removed and has come back shows its old price again, also when it no longer should have one."""
        record = self._read_record(self.newest)
        if "from" not in record:
            return
        left = {key for key, shown in self.given.items() if shown and key not in record["prices"] and _card(key) in there}
        if left and not self.dry_run:
            self._take_away(left)
            self.say(f"Took away {len(left):,} old prices that no longer hold.")

    # What the server was given -------------------------------------------------------------------------------------

    def _record(self, day: str) -> Path:
        return self.delivered / f"{day}.json.gz"

    def _read_record(self, day: str) -> dict:
        """"prices" is what the server has of a day, and "unsure" what it may have. What another server was given only tells what this one may have."""
        record = files.read_json(self._record(day), {})
        if record and record.get("server") != self.address:
            return {"prices": {}, "unsure": [*record.get("prices", {}), *record.get("unsure", ())]}
        return record

    def _read_given(self, days: list) -> None:
        """Every price there ever was, and whether the server may still show it. The sync key can't read prices, so this is the only way to know."""
        recorded = sorted(p.name[:10] for p in self.delivered.glob("*.json.gz") if DAY.match(p.name))
        self.newest = max([days[0], *recorded])
        about = files.read_json(self.delivered / GIVEN, {})
        self.given = about.get("given", {})
        if not about:
            for day in recorded:
                record = self._read_record(day)
                self.given.update(dict.fromkeys([*record.get("prices", {}), *record.get("unsure", ())], True))
        elif about.get("server") != self.address:
            self.given = dict.fromkeys(self.given, True)

    def _save_given(self) -> None:
        files.write_json(self.delivered / GIVEN, {"server": self.address, "given": self.given})

    # What the owner should know ---------------------------------------------------------------------------------------

    def _look_for_new_cards(self, days: list, cards: dict) -> None:
        """Whether a new set may be out. Not a fault: many of Cardmarket's products have no card here and never will."""
        first = min(d for d in days if (_date(days[0]) - _date(d)).days <= NEW_CARDS_DAYS)
        if first == days[0]:
            return
        try:
            new = cardmarket.read(self._data(days[0])).singles - cardmarket.read(self._data(first)).singles
        except (cardmarket.Strange, Problem):
            return
        new -= {number for card in cards.values() for _, number in card.references}
        if new:
            self.say(f"Cardmarket has {len(new):,} single cards that weren't there on {first} and that no card on the server points to."
                     + (" A new set may be out: run the import on the Mac." if len(new) >= MANY_NEW_CARDS else ""))

    def _check_age(self, newest: str) -> None:
        age = (datetime.date.today() - _date(newest)).days
        if age >= ALARM_DAYS:
            raise Problem(f"The newest price file is of {newest}, {age} days ago")
        if not self.dry_run:
            self.say(f"The server has the prices of {newest}.")


def _card(key: str) -> str:
    return key.split("\t")[0]


def _line(item: tuple) -> dict:
    (card, version), (market, low) = item[0].split("\t"), item[1]
    line = {"card": card, "version": version, "market": market, "low": low}
    return {name: value for name, value in line.items() if value is not None}


def _date(day: str) -> datetime.date:
    return datetime.date.fromisoformat(day)


def health(folder: Path) -> str:
    """Says how old the newest delivered prices are, and fails when that is too old."""
    try:
        newest = (folder / "newest-delivered").read_text()
        age = (datetime.date.today() - _date(newest)).days
    except (OSError, ValueError):
        raise Problem("No prices have been delivered yet") from None
    if age >= ALARM_DAYS:
        raise Problem(f"No new prices have been delivered for {age} days. The newest are of {newest}. Look at the scheduled task")
    return f"The newest delivered prices are of {newest}"
