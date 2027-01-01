"""The part of the daily job about graded cards: asks the server which ones somebody has, looks them up at PokeInvest, and delivers what each grade sells for.

The source allows few lookups a month, and each one counts. So what is known is kept in the folder, in graded/pokeinvest.json:

    month, used, limit   How many lookups were used this month. Written before each one, so that a run that is stopped has counted it
    stopped              The source has said that there are no more this month
    failures             How many runs in a row this part has failed in
    server               Whose prices `given` is about
    tried                "card\\tversion" -> [the day it may be looked up again, basis], for new cards that it went wrong for. They come last then
    none                 "card\\tversion" -> the grades that somebody has, and that the server was told have no price
    cards                "card\\tversion" -> what is known about it:
        basis            What made these prices this version's: the product it was looked up by, and the versions that share it
        id               The source's own id of that printing, so that the next time takes one lookup
        asked            The day it was last looked up
        day, prices      The day of the prices, and "company\\tgrade" -> [cents, day of the newest sale]
        why              Why there are none, or why there will be none
        doubt            How many times in a row the source has had nothing, while the prices stay
        sent             Whether the server has got the prices
        given            The grades that the server was given a price for, and may still show. The sync key can't read them

If it is lost, the source still says how many lookups are used, the cards are looked up again, and the server is told which grades that somebody has lack a price.
"""
from __future__ import annotations

import calendar
import collections
import datetime
import math
import traceback
from pathlib import Path
from typing import Optional

from . import files, pokeinvest
from .pokeinvest import NoMatch, Strange, Wanted
from .problem import Problem
from .server import Server, TooManyRefused

LOOKUPS = 450  # a month. The plan has 500, and the rest is for trying things out by hand
SPARE = 50  # never used, also if the source says that the plan has become smaller
RENEW_DAYS = 7
NOTHING_DAYS = 30  # until a card without prices is looked up again
FAULTS = 3  # in a row, and the source is left alone for the day
MOST_LOST = 0.1  # of the cards with prices, that may get another product or none in one day, or that the source may have nothing for. And never fewer than 2
FORGIVEN = 7  # Coolify turns a task off after 10 failures in a row, and the ordinary prices with it. So every 7th in a row doesn't count.

NO_PRODUCT = "have no product number that we are sure about"
NO_SALES = "have too few or too old sales behind every price"
NOT_YET = "weren't looked up yet"


class Enough(Exception):
    """No more lookups now. The text says why."""


class Graded:
    def __init__(self, folder: Path, server: Server, source: Optional[pokeinvest.Source], dry_run: bool = False, trust: bool = False, say=print,
                 now: Optional[datetime.datetime] = None, lookups: int = LOOKUPS):
        self.path = folder / "graded" / f"{pokeinvest.SOURCE}.json"
        self.server, self.source, self.dry_run, self.trust, self.say, self.lookups = server, source, dry_run, trust, say, lookups
        now = now or datetime.datetime.now(datetime.timezone.utc)
        self.today = now.date()
        # The source begins its month on the 1st, but doesn't say in which time zone. At noon it is the 1st in all of them that it could be.
        self.month_day = (now - datetime.timedelta(hours=12)).date()
        self.problems: list = []
        self.known: dict = {}
        self.cards: dict = {}
        self.asked = self.faults = 0
        self.unreachable = False
        self.answers: dict = {}  # of this run, as two versions of a card can be in one

    def run(self, only_send_again: bool = False, fault: Optional[str] = None) -> list:
        """What went wrong, as it should count. With `only_send_again` nothing is looked up, and the server gets all that is known once more.
        `fault` is why nothing can be done today."""
        try:
            self._read()
            if fault:
                raise Problem(fault)
            self._work(only_send_again)
        except Problem as e:
            self.problems.append(str(e))
        except Exception as e:  # Whatever is wrong here, it may not be what stops the ordinary prices, see FORGIVEN.
            self.say(traceback.format_exc())
            self.problems.append(f"The program has a fault ({type(e).__name__}). The lines above say where. The ordinary prices were delivered")
        if not self.dry_run:
            self.known["failures"] = self.known.get("failures", 0) + 1 if self.problems else 0
            try:
                self._save()
            except OSError as e:
                self.problems.append(f"Can't write in the folder {self.path.parent}: {e.strerror}")
                self.known["failures"] = 1
        problems = [f"Graded cards: {p}" for p in self.problems]
        if self.dry_run:
            return problems
        if problems and self.known["failures"] % FORGIVEN == 0:
            self.say(f"This has failed {self.known['failures']} times in a row, and still has to be put right:" + "".join(f"\n- {p}" for p in problems))
            self.say("Today it isn't counted as a failure, because Coolify turns a task off after 10 in a row, and then the ordinary prices would stop too.")
            return []
        return problems

    # What is known -------------------------------------------------------------------------------------------------------

    def _read(self) -> None:
        known = files.read_json(self.path, {})
        self.known = known = known if isinstance(known, dict) and isinstance(known.get("cards"), dict) else {"cards": {}}
        month = self.month_day.isoformat()[:7]
        if known.get("month") != month:
            known.update(month=month, used=0, stopped=False, limit=None)
        for name, empty in (("failures", 0), ("tried", {}), ("none", {})):
            known.setdefault(name, empty)
        if known.get("server") != self.server.site.address:  # It has none of them, or nobody knows which.
            known["server"] = self.server.site.address
            self._send_all_again()
        self.cards = known["cards"]

    def _send_all_again(self) -> None:
        self.known["none"] = {}
        for about in self.known["cards"].values():
            about["sent"] = False

    def _save(self) -> None:
        if not self.dry_run:
            files.write_json(self.path, self.known)

    def _left(self) -> int:
        """Lookups that we may still use this month."""
        return 0 if self.known["stopped"] else max(0, min(self.lookups, (self.known.get("limit") or self.lookups + SPARE) - SPARE) - self.known["used"])

    # The work ------------------------------------------------------------------------------------------------------------

    def _work(self, only_send_again: bool) -> None:
        grades = collections.defaultdict(set)  # "card\tversion" -> the grades that somebody has
        needed = self.server.graded_cards()
        if needed is None:
            self.say("Graded cards: this server doesn't know prices for them yet, so they were left out. Update the server.")
            return
        for line in needed:
            grades[f"{line['card']}\t{line['version']}"].add(f"{line['company']}\t{line['grade']}")
        wanted, there = self._wanted()
        if only_send_again:
            self._send_all_again()
        priced = [key for key, about in self.cards.items() if about["prices"] and key.split("\t")[0] in there]
        other = lambda key: key not in wanted or wanted[key].basis != self.cards[key]["basis"]
        lost = {key for key in priced if other(key)}
        if len(lost) > max(2, len(priced) * MOST_LOST) and not self.trust:
            self.problems.append(f"{len(lost):,} of the {len(priced):,} cards with prices have another product number than before, or none, or share it with other "
                                 "versions. So their prices stay as they are. Was an older version of the import run? Run it again with the newest one. If it is right "
                                 "after all, run the prices with --trust")
        else:
            lost = set()
        for key, about in self.cards.items():
            # A price is only believed while it is sure to be this version's.
            if key.split("\t")[0] in there and key not in lost and other(key):
                about.update(basis="", id=None, prices={}, why=NOT_YET)  # so that it is a new one when it has a product again
        if not only_send_again:
            self._look_up({key: some for key, some in grades.items() if key not in lost}, wanted)
            self._doubtful([key for key in grades if key.split("\t")[0] in there])
        for key, about in self.cards.items():
            if key.split("\t")[0] not in there:
                continue
            # And for as long as its newest sale isn't too old.
            about["prices"] = {grade: price for grade, price in about["prices"].items() if not pokeinvest.is_old(price[1], self.today)}
        # What was looked up, or can't be. The others may have a good price from before the folder was lost.
        known = {key: some for key, some in grades.items() if key.split("\t")[0] in there and key not in lost and (
            key in self.cards and self.cards[key]["basis"] or key not in wanted or not pokeinvest.can_be_told(wanted[key]))}
        self._deliver(there, known)
        if not only_send_again:
            self._report(grades, wanted)

    def _doubtful(self, needed: list) -> None:
        """Takes away the prices that the source has had nothing for twice. If it is so for many cards, it is more likely that the source is wrong."""
        priced = {key: self.cards[key] for key in needed if key in self.cards and self.cards[key]["prices"]}
        doubtful = {key: about for key, about in priced.items() if about["doubt"]}
        count, of = (len({key.split("\t")[0] for key in some}) for some in (doubtful, priced))  # Versions of one card are often in one answer.
        if count > max(2, of * MOST_LOST) and not self.trust:
            self.problems.append(f"PokeInvest suddenly has nothing for {count:,} of the {of:,} cards that it had prices for. They stay as they are. If it goes on, the "
                                 "source has changed, and the program has to. If it is right after all, run the prices with --trust")
            for about in doubtful.values():
                about["doubt"] = 1  # so that none goes without a new lookup, when the source is well again
            return
        for about in doubtful.values():
            if about["doubt"] > 1 or self.trust:
                about.update(prices={}, doubt=0)

    def _wanted(self) -> tuple:
        """The versions of the server's cards that have a product, as "card\tversion" -> Wanted, and the ids of all cards."""
        result, there = {}, set()
        for line in self.server.cards():
            if line.get("removed"):
                continue
            products = {r["version"]: str(r["id"]) for r in line.get("references") or [] if r.get("source") == pokeinvest.SHOP and r.get("version")}
            there.add(line["id"])
            versions = tuple(line.get("versions") or ())
            for version, number in products.items():
                if version in versions and number.isdecimal():
                    sharing = tuple(v for v in versions if products.get(v, number) == number)
                    result[f"{line['id']}\t{version}"] = Wanted(line["id"], version, number, line.get("name") or "", str(line.get("number") or ""), versions, sharing)
        if not result:
            raise Problem("None of the server's cards says which product it is at TCGplayer, so nothing was looked up or changed. Run the import on the Mac")
        return result, there

    def _look_up(self, grades: dict, wanted: dict) -> None:
        new, again, late = [], [], []
        since = lambda day: (self.today - datetime.date.fromisoformat(day)).days
        for key in sorted(grades):
            about = self.cards.get(key)
            if key not in wanted or not pokeinvest.can_be_told(wanted[key]):
                continue  # A lookup would be wasted.
            if not about or about["basis"] != wanted[key].basis:
                until, basis = self.known["tried"].get(key, ("", ""))
                if basis != wanted[key].basis:
                    new.append(key)
                elif since(until) >= 0:
                    late.append(key)
            elif since(about["asked"]) >= (RENEW_DAYS if about["prices"] else NOTHING_DAYS):
                again.append(key)
        again.sort(key=lambda key: (bool(self.cards[key]["prices"]), self.cards[key]["asked"]))
        late.sort(key=lambda key: self.known["tried"][key][0])
        if self.dry_run:
            self.say(f"Graded cards: would look up {len(new) + len(late):,} new ones and renew {len(again):,}, with the {self._left():,} lookups that are left this month.")
            return
        # New ones come at once. The others share what is left of the month, so that there is some for a card that is new in the last days.
        days = calendar.monthrange(self.month_day.year, self.month_day.month)[1] - self.month_day.day + 1
        done = 0
        try:
            for key in new:
                self._renew(key, wanted[key])
                done += 1
            share = self.asked + math.ceil(self._left() / days)
            for key in again:
                if self.asked >= share:
                    break
                self._renew(key, wanted[key])
                done += 1
            for key in late:  # After the others, as these could fail every time, and end the run.
                self._renew(key, wanted[key])
                done += 1
        except Enough as e:
            self.say(f"Graded cards: {e}")
        if new or again or late:
            self.say(f"Graded cards: {done:,} of {len(new) + len(again) + len(late):,} that were due are looked up, with {self.asked:,} lookups. "
                     f"{self.known['used']:,} are used this month, and {self._left():,} are left.")

    def _renew(self, key: str, card: Wanted) -> None:
        """Looks one card up, and keeps what came of it."""
        about = self.cards.get(key)
        same = bool(about) and about["basis"] == card.basis
        id_, prices, why = about["id"] if same else None, {}, None
        try:
            id_, prices = self._find(card, id_)
            why = None if prices else NO_SALES
        except NoMatch as e:
            id_, why = None, str(e)
        except Strange as e:
            text = f"An answer from PokeInvest can't be used: {e}. What we have stays as it is. If it goes on, the source has changed, and the program has to"
            if text not in self.problems:
                self.problems.append(text)
            self._went_wrong(key, card, RENEW_DAYS)
            if self.faults >= FAULTS:
                raise Enough("the source gave too many answers that can't be used, and is left alone for today") from None
            return
        except Enough:
            if self.unreachable:  # It may be this card that it can't answer for, so the others come before it the next time.
                self._went_wrong(key, card, 1)
            raise
        self.faults = 0
        self.known["tried"].pop(key, None)
        day = self.today.isoformat()
        if same and about["prices"] and not prices:  # It may have a fault, so they stay for now. See _doubtful.
            about.update(asked=day, id=id_, why=why, doubt=about["doubt"] + 1)
        else:
            given = about["given"] if about else []
            self.cards[key] = {"basis": card.basis, "id": id_, "asked": day, "day": day, "prices": {"\t".join(grade): list(price) for grade, price in prices.items()},
                               "why": why, "doubt": 0, "sent": False, "given": given}
        self._save()

    def _went_wrong(self, key: str, card: Wanted, days: int) -> None:
        about = self.cards.get(key)
        if about and about["basis"] == card.basis:  # Again in a week
            about["asked"] = (self.today - datetime.timedelta(days=0 if about["prices"] else NOTHING_DAYS - RENEW_DAYS)).isoformat()
        else:
            self.known["tried"][key] = [(self.today + datetime.timedelta(days=days)).isoformat(), card.basis]
        self._save()

    def _find(self, card: Wanted, id_: Optional[str]) -> tuple:
        """The source's id of this version, and its prices."""
        for by in ([id_] if id_ else []) + [card.product]:  # An id that no longer fits is looked for again.
            try:
                answer = self._answer(by)
                found = pokeinvest.match(answer, card)
                if found != answer.listed[0].id:
                    answer = self._answer(found)
                    if pokeinvest.match(answer, card) != answer.listed[0].id:
                        raise NoMatch(pokeinvest.UNCLEAR)
                return found, answer.prices
            except NoMatch:
                if by == card.product:
                    raise
        raise AssertionError

    def _answer(self, by: str) -> pokeinvest.Answer:
        if by not in self.answers:
            try:
                self.answers[by] = self._ask(by)
            except Strange as e:
                self.answers[by] = e
                self.faults += 1
        if isinstance(self.answers[by], Strange):
            raise self.answers[by]
        if self.answers[by] is None:
            raise NoMatch(pokeinvest.UNKNOWN)
        return self.answers[by]

    def _ask(self, by: str) -> Optional[pokeinvest.Answer]:
        """One lookup. None if the source doesn't have the card."""
        known = self.known
        if not self._left():
            raise Enough("the lookups of this month are used up. The rest waits for the next month")
        known["used"] += 1
        self.asked += 1
        self._save()
        try:
            reply = self.source.ask(by)
        except Problem as e:
            self.problems.append(f"{e}. Nothing more was looked up today, and the prices stay. The next run tries again")
            self.unreachable = True
            raise Enough("the source can't be reached") from None
        # It also knows of lookups made elsewhere with the key, and of those before the folder was lost.
        # What comes with a refused key or a fault is about something else, such as the limit for those without a key.
        if reply.status in (200, 404, 429):
            known["used"] = max(known["used"], reply.used or 0)
            known["limit"] = reply.limit or known.get("limit")
            self._save()
        if reply.status == 200:
            return pokeinvest.read(reply.data, self.today)
        if reply.status == 404:
            return None
        if reply.status == 429:
            known["stopped"] = reply.used is not None and reply.limit is not None and reply.used >= reply.limit
            self._save()
            self.problems.append("PokeInvest says that there are no more lookups " + (
                "this month, sooner than we had counted. Is the key used somewhere else? It goes on by itself next month" if known["stopped"] else
                "now. The next run tries again"))
            raise Enough("the source says stop")
        if reply.status in (401, 403):
            self.problems.append(f"PokeInvest doesn't take the key (the answer was {reply.status}). Put the right one in KORTOPIA_POKEINVEST_KEY, or take it "
                                 "away to do without these prices")
            raise Enough("the source doesn't take the key")
        raise Strange(f"it was {reply.status}")

    # Delivering ----------------------------------------------------------------------------------------------------------

    def _deliver(self, there: set, grades: dict) -> None:
        """The prices on the day they were looked up, and today what no longer has one. `grades` are those somebody has, of cards that we know all about.

        Of a grade that somebody has, the server is told once that there is none, also if we know of no price before: it may have one from before the
        folder was lost, or before the server was put back from a backup.
        """
        if self.dry_run:
            return
        cards = {key: about for key, about in self.cards.items() if key.split("\t")[0] in there}
        days = collections.defaultdict(list)
        for key, about in cards.items():
            if not about["sent"]:
                days[about["day"]].append(key)
                about["given"] = sorted({*about["given"], *about["prices"]})
        self._save()  # Before it is sent: if the run is stopped now, the next one knows what the server may have.
        sent = 0
        for day, keys in sorted(days.items()):
            lines = [_line(key, grade, price[0]) for key in keys for grade, price in cards[key]["prices"].items()]
            if lines and not self._send(day, lines):
                continue
            for key in keys:
                cards[key]["sent"] = True
            self._save()
            sent += len(lines)
        none, priced = self.known["none"], lambda key: cards[key]["prices"] if key in cards else {}
        for key in none:
            none[key] = [grade for grade in none[key] if grade not in priced(key)]
        gone = {(key, grade) for key, about in cards.items() for grade in about["given"] if grade not in about["prices"]}
        gone |= {(key, grade) for key, some in grades.items() for grade in some if grade not in priced(key) and grade not in none.get(key, ())}
        if gone and self._send(self.today.isoformat(), [_line(key, grade) for key, grade in sorted(gone)]):
            for key, grade in sorted(gone):
                if grade in grades.get(key, ()):
                    none.setdefault(key, []).append(grade)
                if key in cards:
                    cards[key]["given"] = [g for g in cards[key]["given"] if g != grade]
            self._save()
        if sent or gone:
            self.say(f"Graded cards: sent {sent:,} prices" + (f", and that {len(gone):,} grades have none." if gone else "."))

    def _send(self, day: str, lines: list) -> bool:
        """Whether the server took all of them. It saves nothing if it refuses many, so they are sent again without those: one grade that it doesn't know
        may not hold back what has to be taken away."""
        count, why = 0, "no reason given"
        while lines:
            try:
                result = self.server.deliver_graded_prices(pokeinvest.SOURCE, pokeinvest.CURRENCY, day, lines)
                refused, saved = result.refused, True
                count += result.refused_count
            except TooManyRefused as e:
                refused, saved = e.refused, False
            why = refused[0].get("detail") or why if refused else why
            if saved:
                break
            bad = {r.get("line") for r in refused}
            left = [line for number, line in enumerate(lines, 1) if number not in bad]
            count += len(lines) - len(left)
            if len(left) == len(lines):  # It doesn't say which.
                count += len(lines)
                break
            lines = left
        if count:  # Without the ids: they say which cards somebody has.
            text = f"The server didn't take {count:,} of the prices ({why}). Update the server if it is an old one. The next run tries again"
            if text not in self.problems:
                self.problems.append(text)
        return not count

    def _report(self, grades: dict, wanted: dict) -> None:
        """How many cards have a price, and why the others don't. Only numbers: which cards somebody has is nobody else's business."""
        if not grades:
            self.say("Graded cards: nobody has any.")
            return
        why: collections.Counter = collections.Counter()
        for key in grades:
            about = self.cards.get(key)
            if not about or not about["prices"]:
                why[NO_PRODUCT if key not in wanted else pokeinvest.UNCLEAR if not pokeinvest.can_be_told(wanted[key]) else
                    about["why"] or NO_SALES if about else NOT_YET] += 1
        exact = sum(grade in self.cards.get(key, {"prices": ()})["prices"] for key, some in grades.items() for grade in some)
        self.say(f"Graded cards: {len(grades) - sum(why.values()):,} of {len(grades):,} have prices, and {exact:,} of the {sum(map(len, grades.values())):,} grades that "
                 "somebody has." + (" Left out: " + ", ".join(f"{n:,} {text}" for text, n in why.most_common()) + "." if why else ""))


def _line(key: str, grade: str, cents: Optional[int] = None) -> dict:
    (card, version), (company, code) = key.split("\t"), grade.split("\t")
    return {"card": card, "version": version, "company": company, "grade": code, **({} if cents is None else {"market": cents})}
