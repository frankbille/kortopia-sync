"""Prices for graded cards, against a pretend PokeInvest and a pretend server. Everything here is invented."""
import calendar
import contextlib
import datetime
import io
import json
import os
import shutil
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from kortopia_sync import __main__, graded, pokeinvest
from kortopia_sync.problem import Problem
from kortopia_sync.server import Server, TooManyRefused

from .pretend import KEY, PretendServer, PretendSource, PretendWeb, price_file, sold

# Noon on the first of next month: a whole month lies ahead, and no sale is from after it.
NEXT = (datetime.date.today().replace(day=28) + datetime.timedelta(days=4)).replace(day=1)
START = datetime.datetime(NEXT.year, NEXT.month, 1, 12, tzinfo=datetime.timezone.utc)
ONE = "en/moss1-001"


def card_id(n: int) -> str:
    return f"en/moss1-{n:03}"


def on(after: int = 0) -> str:
    return (START + datetime.timedelta(days=after)).date().isoformat()


class Job(unittest.TestCase):
    def setUp(self):
        self.folder = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.folder)
        self.server, self.source = PretendServer(), PretendSource()
        self.addCleanup(self.server.close)
        self.addCleanup(self.source.close)
        pause = mock.patch.object(pokeinvest, "PAUSE", 0)
        pause.start()
        self.addCleanup(pause.stop)
        self.said = []

    def card(self, n=1, product=None, versions=("normal",)):
        """A card on the server. `product` "" for one without a number at TCGplayer."""
        product = str(500 + n) if product is None else product
        self.server.cards[card_id(n)] = {
            "id": card_id(n), "set": "en/moss1", "name": "Pebblit", "number": f"{n:03}", "versions": list(versions),
            "references": [{"source": "tcgplayer", "id": product, "version": v} for v in versions if product]}

    def have(self, n=1, version="normal", company="psa", grade="10"):
        self.server.graded.append((card_id(n), version, company, grade))

    def listed(self, n=1, *lines):
        self.source.card(f"pi_{n}", f"Pebblit #{n}", str(500 + n), *(lines or [sold()]))

    def cards(self, *numbers):
        """Cards that somebody has, and that the source has a price for."""
        for n in numbers:
            self.card(n)
            self.have(n)
            self.listed(n)

    def job(self, after=0, now=None, lookups=graded.LOOKUPS, server=None, key=PretendSource.KEY, dry_run=False, trust=False):
        now = now or START + datetime.timedelta(days=after)
        return graded.Graded(self.folder, Server((server or self.server).url, KEY, patience=0), pokeinvest.Source(key, self.source.url),
                             dry_run, trust, say=self.said.append, now=now, lookups=lookups)

    def run_job(self, after=0, again=False, **options):
        """What went wrong, and `self.asked` is what this run asked the source for."""
        before = len(self.source.asked)
        problems = self.job(after, **options).run(again)
        self.asked = self.source.asked[before:]
        return problems

    def ok(self, after=0, **options):
        self.assertEqual(self.run_job(after, **options), [])
        return self.asked

    def fails(self, text, after=0, **options):
        problems = self.run_job(after, **options)
        self.assertTrue(any(text in p for p in problems), f"{text!r} not in {problems}")
        return problems

    def price(self, n=1, grade="10", version="normal", company="psa", server=None):
        return (server or self.server).shown_graded(card_id(n), version, company, grade)

    def sent(self, server=None):
        return [(query["day"], lines) for kind, query, lines in (server or self.server).deliveries if kind == "graded-prices"]

    def kept_file(self) -> Path:
        return self.folder / "graded" / "pokeinvest.json"

    def kept(self) -> dict:
        return json.loads(self.kept_file().read_text())

    def text(self) -> str:
        return "\n".join(self.said)


class Ordinary(Job):
    def test_prices_arrive_for_the_right_version_company_and_grade(self):
        self.card()
        self.have()
        self.listed(1, sold(usd=100.25), sold("PSA", "9", 40), sold("CGC", "Pristine 10", 7.5))
        self.ok()
        self.assertEqual(self.server.graded_prices, {on(): {
            (ONE, "normal", "psa", "10"): 10025, (ONE, "normal", "psa", "9"): 4000, (ONE, "normal", "cgc", "pristine-10"): 750}})
        self.assertEqual([query for kind, query, _ in self.server.deliveries], [{"source": "pokeinvest", "currency": "USD", "day": on()}])

    def test_the_same_day_again_does_nothing(self):
        self.cards(1)
        self.ok()
        self.assertEqual(self.ok(), [])
        self.assertEqual(len(self.sent()), 1)

    def test_after_seven_days_it_is_renewed_and_sent_with_the_new_day(self):
        self.cards(1)
        self.ok()
        self.assertEqual(self.ok(6), [])
        self.assertEqual(len(self.sent()), 1)
        self.assertEqual(self.ok(7), ["pi_1"])
        self.assertEqual(self.sent()[-1], (on(7), [{"card": ONE, "version": "normal", "company": "psa", "grade": "10", "market": 10000}]))

    def test_a_reverse_version_takes_a_second_lookup_only_the_first_time(self):
        self.card(versions=("normal", "reverse"))
        self.have()
        self.have(version="reverse", company="cgc", grade="9")
        self.listed()
        self.source.card("pi_2", "Pebblit [Reverse Holo] #1", "501", sold("CGC", "9", 40.5))
        self.assertEqual(self.ok(), ["501", "pi_2"])  # the answer about the product is used for both versions
        self.assertEqual(self.price(), 10000)
        self.assertEqual(self.price(version="reverse", company="cgc", grade="9"), 4050)
        self.assertIsNone(self.price(version="reverse"))
        self.assertEqual(sorted(self.ok(7)), ["pi_1", "pi_2"])


class Limits(Job):
    def test_new_cards_come_first_then_those_without_a_price_then_the_oldest(self):
        self.cards(2, 4)
        self.source.cards["pi_4"]["graded"] = []
        self.ok()
        self.cards(1)
        self.ok(3)
        self.cards(5)
        self.assertEqual(self.ok(30), ["505", "pi_4", "pi_2", "pi_1"])

    def test_a_card_without_a_price_waits_thirty_days(self):
        self.cards(1)
        self.source.cards["pi_1"]["graded"] = []
        self.ok()
        self.assertEqual(self.ok(29), [])
        self.assertEqual(self.ok(30), ["pi_1"])

    def test_the_rest_waits_for_the_next_month(self):
        self.cards(1, 2, 3)
        self.assertEqual(self.ok(lookups=2), ["501", "502"])
        self.assertEqual([self.price(n) for n in (1, 2, 3)], [10000, 10000, None])
        self.assertIn("used up", self.text())
        self.assertEqual(self.ok(lookups=2), [])
        self.source.used = 0
        next_month = calendar.monthrange(NEXT.year, NEXT.month)[1]
        self.assertEqual(self.ok(next_month, lookups=2)[0], "503")
        self.assertEqual(self.price(3), 10000)

    def test_renewals_take_their_share_of_what_is_left_and_new_cards_do_not(self):
        self.cards(*range(1, 7))
        self.ok()
        days = calendar.monthrange(NEXT.year, NEXT.month)[1] - 7  # from the 8th
        self.assertEqual(len(self.ok(7, lookups=6 + 2 * days)), 2)
        self.cards(7, 8, 9)
        asked = self.ok(14, lookups=8 + 3 + 2 * (days - 7))
        self.assertEqual(asked[:3], ["507", "508", "509"])
        self.assertEqual(len(asked), 3 + 2)  # after the new ones, 2 a day are left

    def test_several_runs_never_pass_the_limit(self):
        self.cards(1, 2, 3, 4, 5)
        for after in (0, 0, 7, 7):
            self.ok(after, lookups=3)
        self.assertEqual(len(self.source.asked), 3)
        self.assertEqual(self.kept()["used"], 3)

    def test_a_lookup_is_counted_before_it_is_made(self):
        self.cards(1, 2)
        job, counted = self.job(), []
        ask = job.source.ask
        job.source.ask = lambda by: counted.append(self.kept()["used"]) or ask(by)
        self.assertEqual(job.run(), [])
        self.assertEqual(counted, [1, 2])
        self.cards(3)
        self.source.instead["503"] = None
        self.fails("No connection")
        self.assertEqual(self.kept()["used"], 3)

    def test_the_source_knows_the_count_when_the_folder_is_lost(self):
        self.cards(1, 2, 3)
        self.source.used = 449
        self.assertEqual(self.ok(), ["501"])
        self.assertEqual(self.kept()["used"], 450)

    def test_a_smaller_plan_leaves_fifty_spare(self):
        self.cards(1, 2, 3, 4, 5)
        self.source.limit = 53
        self.assertEqual(len(self.ok()), 3)
        self.assertEqual(self.ok(), [])

    def test_the_month_begins_at_noon_on_the_first(self):
        self.cards(1, 2)
        self.assertEqual(self.ok(lookups=1), ["501"])
        later = (NEXT.replace(day=28) + datetime.timedelta(days=4)).replace(day=1)
        noon = datetime.datetime(later.year, later.month, 1, 12, tzinfo=datetime.timezone.utc)
        self.source.used = 0
        self.assertEqual(self.ok(now=noon - datetime.timedelta(minutes=1), lookups=1), [])
        self.assertEqual(self.ok(now=noon, lookups=1), ["502"])

    def test_stop_for_the_month(self):
        self.cards(1, 2, 3)
        self.source.used = 500
        self.fails("no more lookups this month")
        self.assertEqual(self.asked, ["501"])
        self.assertEqual(self.ok(), [])
        self.assertEqual(self.ok(7), [])
        self.source.used = 0
        self.assertEqual(len(self.ok(calendar.monthrange(NEXT.year, NEXT.month)[1])), 3)

    def test_stop_for_now_only_ends_this_run(self):
        self.cards(1, 2)
        self.source.instead["501"] = (429, {"X-Calls-Used": "3", "X-Calls-Limit": "500"}, b"")
        self.fails("The next run tries again")
        self.assertEqual(self.asked, ["501"])
        del self.source.instead["501"]
        self.assertEqual(self.ok(), ["501", "502"])


    def test_a_stop_without_a_count_is_only_for_today(self):
        self.cards(1)
        self.source.instead["501"] = (429, {}, b"")
        self.fails("The next run tries again")
        del self.source.instead["501"]
        self.assertEqual(self.ok(1), ["501"])

    def test_the_limit_of_a_refused_key_is_not_ours(self):
        self.cards(1)
        self.source.instead["501"] = (401, {"X-Calls-Used": "3", "X-Calls-Limit": "10"}, b"")
        self.fails("KORTOPIA_POKEINVEST_KEY")
        del self.source.instead["501"]
        self.assertEqual(self.ok(1), ["501"])

    def test_a_small_limit_is_forgotten_the_next_month(self):
        self.cards(1, 2)
        self.source.limit = 10
        self.assertEqual(self.ok(), ["501"])
        self.source.limit, self.source.used = 500, 0
        self.assertEqual(self.ok(calendar.monthrange(NEXT.year, NEXT.month)[1])[0], "502")


class Stopped(Job):
    def test_a_run_stopped_between_two_lookups_keeps_the_first(self):
        self.cards(1, 2)
        job, calls = self.job(), []
        ask = job.source.ask

        def only_once(by):
            if calls:
                raise KeyboardInterrupt
            calls.append(by)
            return ask(by)

        job.source.ask = only_once
        self.assertRaises(KeyboardInterrupt, job.run)
        self.assertEqual(self.sent(), [])
        self.assertEqual(self.ok(1), ["502"])
        self.assertEqual([(day, [line["card"] for line in lines]) for day, lines in self.sent()], [(on(), [ONE]), (on(1), [card_id(2)])])

    def test_a_run_stopped_while_delivering_is_delivered_by_the_next(self):
        self.cards(1)
        job = self.job()
        job.server.deliver_graded_prices = mock.Mock(side_effect=KeyboardInterrupt)
        self.assertRaises(KeyboardInterrupt, job.run)
        self.assertEqual(self.ok(1), [])
        self.assertEqual(self.server.graded_prices, {on(): {(ONE, "normal", "psa", "10"): 10000}})


def answer(**changes) -> tuple:
    value = {"pokeinvest_id": "pi_1", "name": "Pebblit #1", "set_name": "Pokemon Moss Hollow", "tcgplayer_id": "501",
             "currency": "USD", "graded": [sold(usd=200)], **changes}
    return 200, {}, json.dumps({name: v for name, v in value.items() if v is not None}).encode()


BAD = {"not JSON": (200, {}, b"<html>"), "a list": (200, {}, b"[]"), "without graded": answer(graded=None),
       "another currency": answer(currency="EUR"), "a price as text": answer(graded=[sold(median_usd="200")]),
       "a negative price": answer(graded=[sold(usd=-5)]), "a fault at the source": (500, {}, b"")}


class Nonsense(Job):
    def test_an_answer_that_cannot_be_used_changes_nothing(self):
        for name, bad in BAD.items():
            with self.subTest(name):
                self.setUp()
                self.cards(1)
                self.ok()
                self.cards(2)
                self.source.instead["pi_1"] = bad
                self.fails("can't be used", 7)
                self.assertEqual(self.asked, ["502", "pi_1"])
                self.assertEqual((self.price(1), self.price(2)), (10000, 10000))
                self.assertEqual([line["card"] for _, lines in self.sent() for line in lines], [ONE, card_id(2)])

    def test_three_in_a_row_stop_the_run(self):
        self.cards(1, 2, 3, 4, 5)
        self.source.instead.update({str(500 + n): (500, {}, b"") for n in range(1, 6)})
        self.fails("can't be used")
        self.assertEqual(self.asked, ["501", "502", "503"])
        self.assertIn("left alone for today", self.text())

    def test_a_new_card_with_a_bad_answer_comes_after_the_others(self):
        self.cards(1, 2, 3)
        self.source.instead["501"] = (200, {}, b"?")
        self.fails("can't be used", lookups=1)
        self.assertEqual(self.ok(1, lookups=3), ["502", "503"])

    def test_new_cards_that_never_work_do_not_stop_the_renewals(self):
        self.cards(4)
        self.ok()
        self.cards(1, 2, 3)
        self.source.instead.update({str(500 + n): (500, {}, b"") for n in (1, 2, 3)})
        self.fails("can't be used", 7)
        self.assertEqual(self.ok(8), ["pi_4"])
        self.fails("can't be used", 14)

    def test_a_card_that_the_source_cannot_answer_for_does_not_stop_the_others(self):
        self.cards(4)
        self.ok()
        self.cards(1, 2, 3)
        self.source.instead["501"] = None
        self.fails("No connection", 7)
        self.assertEqual(self.asked, ["501"])
        self.fails("No connection", 8)
        self.assertEqual(self.asked, ["502", "503", "pi_4", "501"])

    def test_many_new_cards_that_never_work_come_last_the_second_time(self):
        self.cards(30)
        self.ok()
        bad = range(1, 23)
        self.cards(*bad)
        self.source.instead.update({str(500 + n): (500, {}, b"") for n in bad})
        for day in range(1, 31):
            self.run_job(day)
        self.assertGreater(self.source.asked.count("pi_30"), 1)

    def test_a_bad_answer_for_three_versions_is_one_lookup_and_one_fault(self):
        versions = ("normal", "reverse", "normal-1st-edition")
        self.card(1, versions=versions)
        for version in versions:
            self.have(1, version)
        self.cards(2)
        self.source.instead["501"] = (500, {}, b"")
        self.fails("can't be used")
        self.assertEqual(self.asked, ["501", "502"])

    def test_a_new_card_does_not_wait_when_its_number_is_corrected(self):
        self.cards(1)
        self.source.instead["501"] = (500, {}, b"")
        self.fails("can't be used")
        self.assertEqual(self.ok(1), [])
        self.card(1, product="777")
        self.source.card("pi_1", "Pebblit #1", "777", sold())
        self.assertEqual(self.ok(1), ["777"])

    def test_a_wrong_key_says_what_to_do_and_stops(self):
        self.cards(1, 2, 3)
        self.fails("KORTOPIA_POKEINVEST_KEY", key="pk_wrong")
        self.assertEqual(len(self.source.web.requests), 1)
        self.source.instead["501"] = (403, {}, b"")
        self.fails("KORTOPIA_POKEINVEST_KEY", 1)
        self.assertEqual(len(self.source.web.requests), 2)

    def test_no_connection_is_one_request_and_one_failure(self):
        self.cards(1, 2, 3)
        self.ok()
        self.source.instead.update({f"pi_{n}": None for n in (1, 2, 3)})
        problems = self.fails("No connection", 7)
        self.assertEqual((len(problems), len(self.asked)), (1, 1))
        self.assertEqual([self.price(n) for n in (1, 2, 3)], [10000] * 3)
        self.assertEqual(len(self.sent()), 1)


class TakingAway(Job):
    def test_a_grade_that_is_gone_is_said_to_have_none(self):
        self.cards(1)
        self.listed(1, sold(), sold("PSA", "9", 40))
        self.ok()
        self.listed(1, sold())
        self.ok(7)
        self.assertIn({"card": ONE, "version": "normal", "company": "psa", "grade": "9"}, self.sent()[-1][1])
        self.assertEqual((self.price(), self.price(grade="9")), (10000, None))

    def lose_all(self, how):
        self.cards(1)
        self.ok()
        how()
        self.ok(7)
        self.assertEqual(self.price(), 10000)
        self.assertEqual(len(self.sent()), 1)

    def test_no_prices_twice_takes_them_away(self):
        self.lose_all(lambda: self.source.cards["pi_1"].update(graded=[]))
        self.assertEqual(self.ok(13), [])
        self.ok(14)
        self.assertIsNone(self.price())

    def test_not_there_twice_takes_them_away(self):
        self.lose_all(self.source.cards.clear)
        self.ok(14)
        self.assertIsNone(self.price())

    def test_prices_that_are_back_stay(self):
        self.lose_all(lambda: self.source.cards["pi_1"].update(graded=[]))
        self.listed()
        self.ok(14)
        self.source.cards["pi_1"]["graded"] = []
        self.ok(21)
        self.assertEqual(self.price(), 10000)

    def test_a_price_with_only_old_sales_goes_without_a_lookup(self):
        self.cards(1)
        line = sold()
        self.listed(1, line)
        self.ok()
        last = datetime.date.fromisoformat(line["newest_sale"]["date"]) + datetime.timedelta(days=pokeinvest.OLDEST_SALE)
        noon = datetime.datetime(last.year, last.month, last.day, 12, tzinfo=datetime.timezone.utc)
        self.assertEqual(self.ok(now=noon, lookups=0), [])
        self.assertEqual(self.price(), 10000)
        self.assertEqual(self.ok(now=noon + datetime.timedelta(days=1), lookups=0), [])
        self.assertIsNone(self.price())

    def test_another_or_no_product_number_takes_the_old_prices_away_at_once(self):
        for product in ("999", ""):
            with self.subTest(product=product):
                self.setUp()
                self.cards(1, 2)
                self.ok()
                self.card(1, product=product)
                self.assertEqual(self.ok(1, lookups=0), [])
                self.assertEqual((self.price(1), self.price(2)), (None, 10000))

    def test_a_product_number_that_is_back_is_looked_up_at_once(self):
        self.cards(1, 2)
        self.ok()
        self.card(1, product="")
        self.ok(1)
        self.assertIsNone(self.price())
        self.card(1)
        self.assertEqual(self.ok(2), ["501"])
        self.assertEqual(self.price(), 10000)

    def test_no_price_when_the_product_of_another_version_is_not_known(self):
        self.cards(1)
        self.server.cards[ONE]["versions"] = ["normal", "reverse"]
        self.ok()
        self.assertIsNone(self.price())
        self.source.card("pi_9", "Pebblit [Reverse Holo] #1", "501")
        self.ok(30)
        self.assertEqual(self.price(), 10000)

    def test_a_version_that_can_never_be_told_apart_costs_no_lookup(self):
        self.card(1, versions=("normal-staff",))
        self.have(1, "normal-staff")
        self.assertEqual(self.ok(), [])
        self.assertIn("can't be told from the others", self.text())

    def test_many_that_lose_their_product_keep_their_prices(self):
        self.cards(1, 2, 3, 4)
        self.ok()
        for n in (1, 2, 3):
            self.card(n, product="")
        self.fails("have another product number than before, or none", 1)
        self.assertEqual([self.price(n) for n in (1, 2, 3, 4)], [10000] * 4)
        self.ok(1, trust=True)
        self.assertEqual([self.price(n) for n in (1, 2, 3, 4)], [None] * 3 + [10000])

    def test_many_with_another_product_keep_their_prices(self):
        for name, options in (("another number", {"product": "900"}), ("shared with one more", {"versions": ("normal", "reverse")})):
            with self.subTest(name):
                self.setUp()
                self.cards(1, 2, 3, 4)
                self.ok()
                for n in (1, 2, 3, 4):
                    self.card(n, **options)
                self.fails("4 of the 4 cards with prices have another product number", 1)
                self.assertEqual((self.asked, [self.price(n) for n in (1, 2, 3, 4)]), ([], [10000] * 4))
                self.ok(2, trust=True)
                self.assertEqual([self.price(n) for n in (1, 2, 3, 4)], [None] * 4)

    def test_a_source_that_has_nothing_takes_no_prices_away(self):
        numbers = range(1, 21)

        def gone():
            self.source.cards.clear()

        def empty():
            for card in self.source.cards.values():
                card["graded"] = []

        def some_empty():
            for n in numbers:
                if n % 3:
                    self.source.cards[f"pi_{n}"]["graded"] = []

        def other_names():
            for card in self.source.cards.values():
                card["set_name"] = "Japanese"

        for broken in (gone, empty, some_empty, other_names):
            with self.subTest(broken.__name__):
                self.setUp()
                self.cards(*numbers)
                self.ok()
                broken()
                for day in range(7, 40):
                    self.run_job(day)
                self.assertGreater(self.kept()["failures"], 25)
                self.fails("suddenly has nothing for", 40)
                self.assertEqual({self.price(n) for n in numbers}, {10000})
                self.source.cards.clear()
                self.cards(*numbers)
                for day in range(41, 52):
                    self.run_job(day)
                self.ok(52)
                self.assertEqual({about["doubt"] for about in self.kept()["cards"].values()}, {0})

    def test_a_source_that_is_well_again_is_asked_before_a_price_goes(self):
        numbers = range(1, 15)
        for n in numbers:  # two a day
            self.cards(n)
            if n % 2 == 0:
                self.ok(n // 2)
        self.source.cards.clear()
        for day in range(8, 30):
            self.run_job(day)
        self.assertGreater(self.kept()["failures"], 15)
        self.cards(*numbers)
        for day in range(30, 45):
            self.run_job(day)
            self.assertEqual({self.price(n) for n in numbers}, {10000}, day)
        self.ok(45)

    def test_cards_in_doubt_wait_for_a_lookup_when_somebody_sells_one(self):
        self.cards(1, 2, 3)
        self.ok()
        self.source.cards.clear()
        self.fails("suddenly has nothing for 3", 7)
        self.fails("suddenly has nothing for 3", 14)
        self.server.graded = [line for line in self.server.graded if line[0] != ONE]
        self.assertEqual(self.ok(15), [])
        self.assertEqual([self.price(n) for n in (2, 3)], [10000] * 2)

    def test_a_source_that_has_lost_one_kind_of_version(self):
        numbers = range(1, 9)
        for n in numbers:
            self.card(n, versions=("normal", "reverse"))
            self.have(n)
            self.have(n, "reverse")
            self.listed(n)
            self.source.card(f"pi_{90 + n}", f"Pebblit [Reverse Holo] #{n}", str(500 + n), sold(usd=50))
        self.ok()
        for n in numbers:
            self.source.cards[f"pi_{90 + n}"]["graded"] = []
        for day in range(7, 30):
            self.run_job(day)
        self.assertEqual({(self.price(n), self.price(n, version="reverse")) for n in numbers}, {(10000, 5000)})

    def test_three_versions_of_one_card_are_not_many(self):
        versions = ("normal", "reverse", "normal-1st-edition")
        self.card(1, versions=versions)
        for id_, version, name in zip("123", versions, ("", " [Reverse Holo]", " [1st Edition]")):
            self.have(1, version)
            self.source.card("pi_" + id_, f"Pebblit{name} #1", "501", sold())
        self.ok()
        self.source.cards.clear()
        self.ok(7)
        self.ok(14)
        self.assertEqual([self.price(version=v) for v in versions], [None] * 3)

    def test_cards_that_nobody_has_any_more_are_not_in_doubt(self):
        self.cards(1, 2)
        self.ok()
        self.source.cards.clear()
        self.ok(7)
        self.server.graded.clear()
        self.cards(3, 4)
        self.ok(8)
        del self.source.cards["pi_3"]
        self.ok(15)

    def test_when_it_is_right_that_many_have_no_price(self):
        self.cards(*range(1, 11))
        self.ok()
        self.source.cards.clear()
        self.fails("run the prices with --trust", 7)
        self.ok(7, trust=True)
        self.assertEqual({self.price(n) for n in range(1, 11)}, {None})
        self.cards(11)
        self.ok(8)

    def test_prices_that_wait_for_somebody_still_get_too_old(self):
        self.cards(1, 2, 3)
        self.ok()
        for n in (1, 2, 3):
            self.card(n, product="")
        self.card(4)
        self.fails("have another product number", pokeinvest.OLDEST_SALE + 60)
        self.assertEqual([self.price(n) for n in (1, 2, 3)], [None] * 3)

    def test_a_card_without_a_price_waits_a_week_after_a_lost_connection(self):
        self.cards(1)
        self.source.cards.clear()
        self.ok()
        self.source.instead["501"] = None
        self.fails("No connection", 30)
        del self.source.instead["501"]
        self.listed()
        self.assertEqual(self.ok(36), [])
        self.assertEqual(self.ok(37), ["501"])

    def test_a_server_from_a_backup_and_a_card_without_a_product(self):
        self.cards(1)
        self.ok()
        before = {day: dict(lines) for day, lines in self.server.graded_prices.items()}
        self.card(1, product="")
        self.card(2)
        self.ok(1)
        self.server.graded_prices = before
        self.assertEqual(self.price(), 10000)
        self.ok(2, again=True)
        self.assertIsNone(self.price())

    def test_another_version_in_the_same_product(self):
        self.card(1, versions=("normal", "reverse-cosmos"))
        self.have(1, "reverse-cosmos")
        self.listed(1)
        self.source.card("pi_2", "Pebblit [Reverse Holo] #1", "501", sold(usd=50))
        self.ok()
        self.assertEqual(self.price(version="reverse-cosmos"), 5000)
        self.card(1, versions=("normal", "reverse", "reverse-cosmos"))
        self.assertEqual(self.ok(1), [])
        self.assertIsNone(self.price(version="reverse-cosmos"))

    def test_a_server_from_a_backup_hears_again_what_has_no_price(self):
        self.cards(1)
        self.have(grade="9")
        self.listed(1, sold(), sold("PSA", "9", 40))
        self.ok()
        before = dict(self.server.graded_prices)
        self.listed(1, sold())
        self.ok(7)
        self.server.graded_prices = before
        self.assertEqual(self.price(grade="9"), 4000)
        self.ok(8, again=True)
        self.assertEqual((self.price(), self.price(grade="9")), (10000, None))

    def test_a_lost_folder_and_somebody_who_gets_the_card_later(self):
        self.cards(1)
        self.listed(1, sold(), sold("PSA", "9", 40))
        self.ok()
        shutil.rmtree(self.folder / "graded")
        self.listed(1, sold())
        self.ok(1)
        self.assertEqual(self.price(grade="9"), 4000)
        self.have(grade="9")
        self.ok(2)
        self.assertIsNone(self.price(grade="9"))
        count = len(self.sent())
        self.ok(3)
        self.assertEqual(len(self.sent()), count)

    def test_a_lost_folder_without_lookups_takes_nothing_away(self):
        self.cards(1, 2)
        self.ok()
        shutil.rmtree(self.folder / "graded")
        self.ok(1, lookups=1)
        self.assertEqual((self.price(1), self.price(2)), (10000, 10000))

    def test_no_product_number_anywhere_changes_nothing(self):
        self.cards(1, 2)
        self.ok()
        self.card(1, product="")
        self.card(2, product="")
        self.fails("Run the import", 7)
        self.assertEqual((self.asked, len(self.sent())), ([], 1))
        self.assertEqual(self.price(), 10000)

    def test_a_lost_folder_still_takes_a_gone_price_away(self):
        self.cards(1, 2)
        self.have(1, grade="9")
        self.listed(1, sold(), sold("PSA", "9", 40))
        self.ok()
        shutil.rmtree(self.folder / "graded")
        self.listed(1, sold())
        self.source.cards["pi_2"]["graded"] = []
        self.ok(1)
        self.assertEqual((self.price(1), self.price(1, "9"), self.price(2)), (10000, None, None))

    def test_a_card_that_was_removed_gets_no_lines(self):
        self.cards(1, 2)
        self.ok()
        self.server.cards[ONE] = {"id": ONE, "removed": True}
        del self.server.deliveries[:]
        self.ok(7)
        self.assertEqual({line["card"] for _, lines in self.sent() for line in lines}, {card_id(2)})

    def test_a_card_that_nobody_has_keeps_its_prices(self):
        self.cards(1)
        self.ok()
        del self.server.graded[:]
        self.assertEqual(self.ok(40), [])
        self.assertEqual((self.price(), len(self.sent())), (10000, 1))
        self.assertIn("nobody has any", self.text())


class Around(Job):
    def test_an_older_server_is_left_out(self):
        self.cards(1)
        self.server.graded = None
        self.assertEqual(self.ok(), [])
        self.assertIn("Update the server", self.text())

    def test_another_server_gets_everything_without_lookups(self):
        self.cards(1, 2)
        self.ok()
        other = PretendServer()
        self.addCleanup(other.close)
        other.cards, other.graded = self.server.cards, self.server.graded
        self.assertEqual(self.ok(1, server=other), [])
        self.assertEqual(other.graded_prices, self.server.graded_prices)

    def test_send_again_sends_all_without_lookups(self):
        self.cards(1, 2)
        self.ok()
        self.cards(3)
        self.assertEqual(self.ok(8, again=True), [])
        self.assertEqual(self.asked, [])
        self.assertEqual(self.sent(), [self.sent()[0]] * 2)

    def test_a_refused_line_names_no_card_and_holds_nothing_back(self):
        self.cards(1)
        self.listed(1, sold(), sold("PSA", "9", 40))
        self.ok()
        self.cards(2)
        self.listed(1, sold())
        self.server.refuse.add((card_id(2), "normal", "psa", "10"))
        problems = self.fails("The server didn't take 1 of the prices", 7)
        self.assertNotIn("moss1", "".join(problems) + self.text())
        self.assertIsNone(self.price(grade="9"))

    def test_a_refused_line_does_not_keep_an_old_price_on_the_server(self):
        self.cards(1, 2)
        self.ok()
        self.cards(3)
        self.card(1, product="")
        self.card(2, product="")
        self.server.refuse.add((card_id(2), "normal", "psa", "10"))
        self.fails("The server didn't take 1 of the prices", 1)
        self.assertIsNone(self.price(1))

    def test_a_server_that_does_not_say_what_it_refused(self):
        self.cards(1)
        refusal = TooManyRefused("nothing", [], 1)
        with mock.patch.object(Server, "deliver_graded_prices", side_effect=refusal) as deliver:
            self.fails("The server didn't take 1 of the prices (no reason given)")
        self.assertEqual(deliver.call_count, 1)
        self.ok(1)
        self.assertEqual(self.price(), 10000)

    def test_a_folder_that_cannot_be_written_is_a_problem(self):
        self.cards(1)
        with mock.patch.object(graded.files, "write_json", side_effect=PermissionError(13, "Permission denied")):
            self.fails("Can't write in the folder")

    def test_a_dry_run_only_looks(self):
        self.cards(1)
        self.assertEqual(self.ok(dry_run=True), [])
        self.assertIn("would look up 1 new", self.text())
        self.assertEqual((self.source.web.requests, self.server.deliveries, list(self.folder.rglob("*"))), ([], [], []))

    def test_every_seventh_failure_in_a_row_is_not_counted(self):
        self.cards(1)
        self.card(1, product="")
        counted = [bool(self.run_job()) for _ in range(14)]
        self.assertEqual(counted, ([True] * 6 + [False]) * 2)
        self.assertIn("failed 14 times in a row", self.text())
        self.assertIn("Run the import", self.text())
        self.card(1)
        self.ok()
        self.assertEqual(self.kept()["failures"], 0)

    def test_a_fault_in_the_program_is_a_problem(self):
        self.cards(1)
        with mock.patch.object(graded.Graded, "_wanted", side_effect=ZeroDivisionError):
            self.fails("fault (ZeroDivisionError)")

    def test_the_key_and_the_cards_are_told_to_nobody(self):
        self.cards(1, 2, 3)
        problems = self.run_job(lookups=2)
        self.source.instead["503"] = (200, {}, b"?")
        problems += self.run_job(1)
        self.cards(4)
        self.source.instead["504"] = (401, {}, b"")
        problems += self.run_job(2)
        self.source.instead["504"] = None
        problems += self.run_job(3)
        with mock.patch.object(graded.Graded, "_wanted", side_effect=ZeroDivisionError):
            problems += self.run_job(4)
        self.assertEqual(len(problems), 4)
        told = self.text() + "\n".join(problems)
        self.assertNotIn(PretendSource.KEY, told + self.kept_file().read_text())
        self.assertNotIn("moss1", told)
        for _, _, headers, _ in self.source.web.requests:
            self.assertEqual(headers["User-Agent"], "price-sync")
            self.assertNotIn("kortopia", str(headers).lower())

    def test_a_broken_key_is_not_shown(self):
        with self.assertRaises(Problem) as caught:
            pokeinvest.Source("pk_pretend\nmore", self.source.url)
        self.assertNotIn("pretend", str(caught.exception))


class DailyJob(Job):
    def setUp(self):
        super().setUp()
        self.file = PretendWeb()
        self.addCleanup(self.file.close)
        others = {n: {"trend": 1} for n in range(9001, 11001)}
        self.file.paths["/price.json"] = price_file(datetime.date.today().isoformat(), {101: {"trend": 1.5, "low": 0.5}, **others})
        self.cards(1)
        self.server.cards[ONE]["references"].append({"source": "cardmarket", "id": "101", "version": "normal"})

    def daily(self, key=None):
        settings = {"KORTOPIA_FOLDER": str(self.folder), "KORTOPIA_SERVER": self.server.url, "KORTOPIA_SYNC_KEY": KEY,
                    "KORTOPIA_PRICE_FILE": self.file.url + "/price.json", "KORTOPIA_POKEINVEST_ADDRESS": self.source.url}
        if key:
            settings["KORTOPIA_POKEINVEST_KEY"] = key
        with mock.patch.dict(os.environ, settings, clear=True), contextlib.redirect_stdout(io.StringIO()) as out:
            problems = __main__.run(__main__.arguments(["prices"]))
        return problems, out.getvalue()

    def paths(self):
        return [path for _, path, _, _ in self.server.web.requests]

    def test_without_the_key_nothing_is_different(self):
        problems, out = self.daily()
        self.assertEqual(problems, [])
        self.assertTrue(self.server.prices)
        self.assertFalse([path for path in self.paths() if "graded" in path])
        self.assertNotIn("Graded", out)
        self.assertEqual(self.source.web.requests, [])
        self.assertFalse((self.folder / "graded").exists())

    def test_with_the_key_both_are_delivered(self):
        problems, out = self.daily(PretendSource.KEY)
        self.assertEqual(problems, [])
        self.assertTrue(self.server.prices)
        self.assertEqual([list(rows.values()) for rows in self.server.graded_prices.values()], [[10000]])
        self.assertNotIn(PretendSource.KEY, out)

    def test_a_badly_written_key_is_forgiven_every_seventh_time_too(self):
        runs = [self.daily("pk bad") for _ in range(7)]
        self.assertEqual([len(problems) for problems, _ in runs], [1] * 6 + [0])
        self.assertNotIn("pk bad", str(runs))

    def test_a_wrong_key_does_not_keep_the_ordinary_prices_back(self):
        problems, out = self.daily("pk_wrong")
        self.assertTrue(self.server.prices)
        self.assertEqual(len(problems), 1)
        self.assertIn("KORTOPIA_POKEINVEST_KEY", problems[0])
        self.assertNotIn("pk_wrong", out + problems[0])


if __name__ == "__main__":
    unittest.main()
