"""The daily job, against a pretend Cardmarket and a pretend server. Everything here is invented."""
import datetime
import gzip
import json
import shutil
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from kortopia_sync import prices
from kortopia_sync.problem import Problem
from kortopia_sync.server import Server

from .pretend import KEY, PretendServer, PretendWeb, price_file
from .test_web import closed_port


def day(ago: int = 0) -> str:
    return (datetime.date.today() - datetime.timedelta(days=ago)).isoformat()


def products(numbers, **fields) -> dict:
    return {n: {"trend": n / 100, "low": 0.01, **fields} for n in numbers}


class Job(unittest.TestCase):
    def setUp(self):
        self.folder = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.folder)
        self.source, self.server = PretendWeb(), PretendServer()
        self.addCleanup(self.source.close)
        self.addCleanup(self.server.close)
        self.said = []
        self.card("en/moss1-001", 101)
        self.card("en/moss1-002", 102)

    def card(self, card, *numbers):
        self.server.cards[card] = {"id": card, "set": "en/moss1", "name": "Pebblit", "number": "1", "versions": ["normal"],
                                   "references": [{"source": "cardmarket", "id": str(n), "version": "normal"} for n in numbers]}

    def refer(self, card, version, number):
        self.card(card, number)
        self.server.cards[card].update(versions=["normal", "holo"], references=[{"source": "cardmarket", "id": str(number), "version": version}])

    def day_run(self, when, numbers, **options):
        self.publish(when, products(numbers))
        self.ok(**options)

    def posts(self):
        return sum(method == "POST" for method, *_ in self.server.web.requests)

    def publish(self, when, content):
        """Among products of other cards, as one price less is nothing strange in a big file."""
        others = {n: {"trend": 1} for n in range(9001, 11001)}
        self.source.paths["/price.json"] = content if isinstance(content, (bytes, tuple)) else price_file(when, {**others, **content})

    def run_job(self, again=None, key=KEY, address=None, **options):
        del self.said[:]
        job = prices.Prices(self.folder, Server(address or self.server.url, key, patience=0),
                            url=self.source.url + "/price.json", say=self.said.append, **options)
        job.site.patience = 0
        return job.run(again)

    def ok(self, **options):
        self.assertEqual(self.run_job(**options), [])

    def fails(self, text, **options):
        problems = self.run_job(**options)
        self.assertTrue(any(text in p for p in problems), f"{text!r} not in {problems}")
        return problems

    def on(self, when):
        return self.server.prices.get(("cardmarket", "EUR", when), {})

    def sent(self):
        return [(query["day"], lines) for kind, query, lines in self.server.deliveries if kind == "prices"]

    def kept(self, when) -> Path:
        return self.folder / "price-files" / "cardmarket" / f"{when}.json.gz"

    def snapshot(self):
        return {str(p.relative_to(self.folder)): p.read_bytes() for p in self.folder.rglob("*") if p.is_file()}


class Ordinary(Job):
    def test_first_run_delivers(self):
        self.publish(day(), products([101, 102]))
        self.ok()
        self.assertEqual(self.on(day()), {("en/moss1-001", "normal"): (101, 1), ("en/moss1-002", "normal"): (102, 1)})
        self.assertTrue(self.kept(day()).exists())

    def test_second_run_sends_nothing_and_says_the_file_is_the_same(self):
        self.publish(day(), products([101, 102]))
        self.ok()
        self.ok()
        self.assertEqual(len(self.sent()), 1)
        self.assertIn("no newer price file", "\n".join(self.said))
        self.assertIn("If-None-Match", self.source.requests[-1][2])

    def test_a_new_day_sends_all_and_a_gone_price_once(self):
        self.publish(day(2), products([101, 102]))
        self.ok()
        self.publish(day(1), {**products([101]), 102: {"trend": 0}})
        self.ok()
        self.publish(day(), {**products([101]), 102: {"trend": 0}})
        self.ok()
        lines = dict(self.sent())
        self.assertEqual(lines[day(1)], [{"card": "en/moss1-001", "version": "normal", "market": 101, "low": 1},
                                         {"card": "en/moss1-002", "version": "normal"}])
        self.assertEqual(lines[day()], [{"card": "en/moss1-001", "version": "normal", "market": 101, "low": 1}])
        self.assertEqual(len(self.sent()), 3)

    def test_a_new_cards_prices_come_for_all_kept_days(self):
        for ago in (1, 0):
            self.publish(day(ago), products([101, 102, 103]))
            self.ok()
        self.card("en/moss1-003", 103)
        del self.server.deliveries[:]
        self.ok()
        self.assertEqual(sorted(self.sent()), [(d, [{"card": "en/moss1-003", "version": "normal", "market": 103, "low": 1}])
                                               for d in (day(1), day())])

    def test_a_corrected_reference_takes_the_wrong_price_away_on_all_days(self):
        for ago in (1, 0):
            self.publish(day(ago), products([101, 102]))
            self.ok()
        self.card("en/moss1-002")
        self.ok()
        for ago in (1, 0):
            self.assertEqual(self.on(day(ago))["en/moss1-002", "normal"], (None, None))
            self.assertEqual(self.on(day(ago))["en/moss1-001", "normal"], (101, 1))

    def test_raised_rules_work_all_days_out_again(self):
        for ago in (1, 0):
            self.publish(day(ago), products([101, 102]))
            self.ok()
        with mock.patch.object(prices.Prices, "_deliver_day", autospec=True) as work:
            self.ok()
            self.assertEqual(work.call_count, 0)
            with mock.patch.object(prices, "RULES", prices.RULES + 1):
                self.ok()
            self.assertEqual([c.args[1] for c in work.call_args_list], [day(), day(1)])

    def test_again_for_one_day(self):
        for ago in (1, 0):
            self.publish(day(ago), products([101, 102]))
            self.ok()
        del self.server.deliveries[:]
        self.ok(again=(day(1), day(1)))
        self.assertEqual([(d, len(lines)) for d, lines in self.sent()], [(day(1), 2)])

    def test_again_without_files(self):
        self.publish(day(), products([101, 102]))
        self.ok()
        self.fails("no price file from", again=(day(20), day(10)))


class Files(Job):
    def many(self, when, count):
        return price_file(when, products(range(1, count + 1)))

    def test_an_old_file_is_not_kept_as_new(self):
        self.publish(day(), products([101, 102]))
        self.ok()
        self.publish(day(5), products([101, 102]))
        self.fails("old price file")
        self.assertFalse(self.kept(day(5)).exists())
        self.assertEqual(len(self.sent()), 1)

    def test_a_file_cut_in_half_is_refused_also_with_trust(self):
        whole = self.many(day(), 4000)
        self.publish(day(), whole[:len(whole) // 2])
        for trust in (False, True):
            self.fails("ends in the middle", trust=trust)
        self.assertFalse(self.kept(day()).exists())
        self.assertEqual(len(list((self.folder / "price-files/cardmarket/not-used").glob("*"))), 1)

    def test_half_the_products_are_refused_until_trusted(self):
        self.publish(day(1), self.many(day(1), 6000))
        self.ok()
        self.publish(day(), self.many(day(), 3000))
        self.fails("only 3,000 products")
        self.assertFalse(self.kept(day()).exists())
        self.assertTrue(list((self.folder / "price-files/cardmarket/not-used").glob("*.json.gz")))
        self.assertEqual(self.on(day()), {})
        self.ok(trust=True)
        self.assertEqual(len(self.on(day())), 2)

    def test_most_prices_gone_is_refused_until_trusted(self):
        numbers = range(1000, 1150)
        for n in numbers:
            self.card(f"en/moss1-{n}", n)
        self.publish(day(1), products(numbers))
        self.ok()
        self.publish(day(), {**products(numbers, trend=0, low=0), **products([1000])})
        self.fails("would be gone")
        self.assertEqual(self.on(day()), {})
        self.ok(trust=True)
        self.assertEqual(sum(value == (None, None) for value in self.on(day()).values()), 149)

    def two_days(self):
        for ago in (2, 1, 0):
            self.publish(day(ago), products([101, 102, 103]))
            self.ok()
        self.card("en/moss1-003", 103)  # everything has to be worked out again

    def check_broken(self, damage):
        self.two_days()
        self.kept(day(1)).write_bytes(damage(self.kept(day(1)).read_bytes()))
        self.fails(f"kept price file of {day(1)}")
        for ago in (2, 0):
            self.assertIn(("en/moss1-003", "normal"), self.on(day(ago)))

    def test_a_broken_kept_file_does_not_stop_the_others(self):
        self.check_broken(lambda data: b"not gzip at all")

    def test_a_cut_off_kept_file(self):
        self.check_broken(lambda data: data[:len(data) // 2])

    def test_a_kept_file_with_damaged_bytes(self):
        self.check_broken(lambda data: data[:10] + b"\xff" * 20 + data[30:])

    def test_a_strange_file_does_not_replace_the_one_of_the_same_day(self):
        self.publish(day(), products([101, 102]))
        self.ok()
        before = self.kept(day()).read_bytes()
        for amount in ("1.5", None):
            with self.subTest(amount):
                self.publish(day(), {n: {"trend": amount} for n in (101, 102, *range(9001, 11001))})
                self.fails("It changes no prices")
                self.assertEqual(self.kept(day()).read_bytes(), before)

    def test_a_damaged_record_of_what_was_delivered_only_means_sending_again(self):
        self.publish(day(), products([101, 102]))
        self.ok()
        record = self.folder / "delivered/cardmarket" / f"{day()}.json.gz"
        data = record.read_bytes()
        record.write_bytes(data[:10] + b"\xff" * 20 + data[30:])
        self.ok()


class Trouble(Job):
    def test_no_cards(self):
        self.server.cards.clear()
        self.publish(day(), products([101]))
        self.fails("no cards yet")
        self.assertTrue(self.kept(day()).exists())

    def test_no_references(self):
        self.card("en/moss1-001")
        self.card("en/moss1-002")
        self.publish(day(), products([101]))
        self.fails("says which Cardmarket product")
        self.assertTrue(self.kept(day()).exists())

    def test_source_down_but_the_server_is_caught_up(self):
        self.publish(day(), products([101, 102, 103]))
        self.ok()
        self.card("en/moss1-003", 103)
        for broken in ((404, {}, b""), None):  # an answer, and no answer at all
            self.source.paths["/price.json"] = broken
            self.fails("Cardmarket:")
            self.assertIn(("en/moss1-003", "normal"), self.on(day()))

    def test_server_down(self):
        self.publish(day(), products([101]))
        self.fails("No connection", address=f"http://127.0.0.1:{closed_port()}")
        self.assertTrue(self.kept(day()).exists())

    def test_wrong_key(self):
        self.publish(day(), products([101]))
        problems = self.fails("doesn't know the key", key="kpk_wrong")
        self.assertNotIn("kpk_wrong", " ".join(problems + self.said))
        self.assertTrue(self.kept(day()).exists())

    def test_a_dry_run_on_an_empty_folder(self):
        self.publish(day(), products([101, 102]))
        self.ok(dry_run=True)
        self.assertIn("would deliver 2 of 2", "\n".join(self.said))
        self.assertEqual((list(self.folder.iterdir()), self.server.deliveries), ([], []))

    def test_a_dry_run_with_a_new_file(self):
        self.publish(day(1), products([101, 102]))
        self.ok()
        before = self.snapshot()
        self.publish(day(), products([101, 102]))
        self.ok(dry_run=True)
        self.assertIn(f"{day()}: would deliver 2", "\n".join(self.said))
        self.assertEqual(self.snapshot(), before)
        self.assertEqual(len(self.sent()), 1)

    def test_new_single_cards_that_no_card_points_to_are_counted(self):
        self.publish(day(1), products([101, 102]))
        self.ok()
        self.assertNotIn("weren't there", "\n".join(self.said))
        new = {**products(range(101, 103)), **products(range(500, 525)), **products([900], idCategory=52)}
        self.publish(day(), new)
        self.ok()
        said = "\n".join(self.said)
        self.assertIn(f"has 25 single cards that weren't there on {day(1)}", said)
        self.assertIn("run the import", said)

    def test_a_few_new_products_are_not_called_a_set(self):
        self.publish(day(1), products([101, 102]))
        self.ok()
        self.card("en/moss1-003", 500)
        self.publish(day(), products([101, 102, 500, 501, 502]))
        self.ok()
        said = "\n".join(self.said)
        self.assertIn("has 2 single cards", said)
        self.assertNotIn("run the import", said)

    def test_a_file_that_is_too_old(self):
        self.publish(day(prices.ALARM_DAYS), products([101, 102]))
        self.fails(f"{prices.ALARM_DAYS} days ago")
        self.assertEqual(len(self.on(day(prices.ALARM_DAYS))), 2)

    def test_health_in_its_three_states(self):
        with self.assertRaisesRegex(Problem, "No prices have been delivered"):
            prices.health(self.folder)
        self.publish(day(), products([101]))
        self.ok()
        self.assertIn(day(), prices.health(self.folder))
        (self.folder / "newest-delivered").write_text(day(prices.ALARM_DAYS))
        with self.assertRaisesRegex(Problem, "No new prices"):
            prices.health(self.folder)


ONE, TWO, THREE = "en/moss1-001", "en/moss1-002", "en/moss1-003"


def stop_after_call(number):
    """The server saves the prices of this call, and then the run is stopped."""
    real, calls = Server.deliver_prices, []

    def deliver(*args):
        result = real(*args)
        calls.append(args)
        if len(calls) == number:
            raise KeyboardInterrupt
        return result
    return mock.patch.object(Server, "deliver_prices", deliver)


class WhatIsShown(Job):
    """The server shows the newest day that has a row for a version, so an old price must never be left there."""

    def test_a_price_found_only_for_an_earlier_day_is_history_and_not_shown(self):
        self.card(THREE)
        self.day_run(day(2), [101, 102, 103])
        self.day_run(day(1), [101, 102])
        self.card(THREE, 103)
        self.ok()
        self.assertEqual(self.on(day(2))[THREE, "normal"], (103, 1))
        self.assertIsNone(self.server.shown(THREE))
        before = self.posts()
        self.ok()
        self.assertEqual(self.posts(), before)
        self.day_run(day(), [101, 102])
        self.assertIsNone(self.server.shown(THREE))

    def come_back(self, *numbers):
        self.day_run(day(1), [101, 102])
        self.server.cards[TWO] = {"id": TWO, "removed": True}
        self.day_run(day(), [101])
        self.assertEqual(self.server.shown(TWO), (102, 1))  # nothing can be said about a removed card
        self.card(TWO, *numbers)
        self.ok()
        self.assertIsNone(self.server.shown(TWO))
        self.assertEqual(self.server.shown(ONE), (101, 1))

    def test_a_card_that_comes_back_without_a_price(self):
        self.come_back(102)

    def test_a_card_that_comes_back_without_references(self):
        self.come_back()

    def test_stopped_before_the_record_then_the_version_is_corrected(self):
        self.refer(TWO, "holo", 102)
        self.publish(day(), products([101, 102]))
        with stop_after_call(1), self.assertRaises(KeyboardInterrupt):
            self.run_job()
        self.assertEqual(self.server.shown(TWO, "holo"), (102, 1))
        self.refer(TWO, "normal", 102)
        self.ok()
        self.assertIsNone(self.server.shown(TWO, "holo"))
        self.assertEqual(self.server.shown(TWO), (102, 1))

    def test_stopped_on_an_earlier_day_then_the_version_is_corrected(self):
        self.server.cards.clear()
        for ago in (1, 0):
            self.publish(day(ago), products([101, 102]))
            self.fails("no cards yet")
        self.card(ONE, 101)
        self.refer(TWO, "holo", 102)
        with stop_after_call(2), self.assertRaises(KeyboardInterrupt):
            self.run_job()
        self.assertEqual(self.on(day(1))[TWO, "holo"], (102, 1))
        self.refer(TWO, "normal", 102)
        self.ok()
        self.assertEqual(self.on(day(1))[TWO, "holo"], (None, None))
        self.assertIsNone(self.server.shown(TWO, "holo"))

    def test_stopped_and_then_the_reference_is_put_back(self):
        self.day_run(day(), [101, 102, 103])
        self.card(TWO, 103)
        with stop_after_call(1), self.assertRaises(KeyboardInterrupt):
            self.run_job()
        self.assertEqual(self.server.shown(TWO), (103, 1))
        self.card(TWO, 102)
        self.ok()
        self.assertEqual(self.server.shown(TWO), (102, 1))

    def refused_once(self):
        for n in range(103, 121):
            self.card(f"en/moss1-{n}", n)
        self.server.refuse = {(ONE, "normal")}
        self.publish(day(), products(range(101, 121)))
        self.fails("didn't take 1 ")
        self.assertEqual(self.server.shown(TWO), (102, 1))
        self.server.refuse = set()
        del self.server.deliveries[:]

    def test_after_refused_lines_all_that_is_unsure_is_sent_again(self):
        self.refused_once()
        self.ok()
        self.assertEqual([len(lines) for _, lines in self.sent()], [20])
        self.card(TWO)
        self.ok()
        self.assertIsNone(self.server.shown(TWO))

    def test_a_reference_corrected_right_after_refused_lines(self):
        self.refused_once()
        self.card(TWO)
        self.ok()
        self.assertIsNone(self.server.shown(TWO))
        self.assertEqual(self.server.shown(ONE), (101, 1))


class LostAndMoved(Job):
    def record(self, name) -> Path:
        return self.folder / "delivered" / "cardmarket" / f"{name}.json.gz"

    def two_days(self):
        for ago in (1, 0):
            self.day_run(day(ago), [101, 102])

    def test_given_lost(self):
        self.two_days()
        self.record("given").unlink()
        self.card(TWO)
        self.ok()
        self.assertIsNone(self.server.shown(TWO))

    def test_given_and_the_newest_record_lost(self):
        self.two_days()
        self.record("given").unlink()
        self.record(day()).unlink()
        self.card(TWO)
        self.ok()
        self.assertIsNone(self.server.shown(TWO))

    def test_a_lost_record_is_sent_again(self):
        self.two_days()
        del self.server.deliveries[:]
        self.record(day()).unlink()
        self.ok()
        self.assertEqual([(d, len(lines)) for d, lines in self.sent()], [(day(), 2)])

    def test_the_newest_record_lost_and_a_price_gone(self):
        self.two_days()
        self.record(day()).unlink()
        self.card(TWO)
        self.ok()
        self.assertEqual(self.on(day())[TWO, "normal"], (None, None))
        self.assertIsNone(self.server.shown(TWO))

    def test_an_earlier_record_lost_and_a_price_gone(self):
        self.two_days()
        self.record(day(1)).unlink()
        self.card(TWO)
        self.ok()
        self.assertIsNone(self.server.shown(TWO))
        self.assertEqual(self.on(day(1))[TWO, "normal"], (None, None))

    def test_the_newest_kept_file_removed(self):
        self.two_days()
        self.kept(day()).unlink()
        self.card(TWO)
        self.source.paths["/price.json"] = (404, {}, b"")
        problems = self.run_job()
        self.assertEqual([p.split(":")[0] for p in problems], ["Cardmarket"])
        self.day_run(day(-1), [101, 102])
        self.assertIsNone(self.server.shown(TWO))
        self.assertEqual(self.server.shown(ONE), (101, 1))

    def other_server(self):
        other = PretendServer()
        self.addCleanup(other.close)
        other.cards = self.server.cards
        return other

    def test_another_server_gets_everything(self):
        self.two_days()
        other = self.other_server()
        self.ok(address=other.url)
        self.assertEqual(other.prices, self.server.prices)

    def test_a_moved_server_with_a_corrected_reference(self):
        self.two_days()
        other = self.other_server()
        other.prices = {where: dict(rows) for where, rows in self.server.prices.items()}
        self.card(TWO)
        self.ok(address=other.url)
        self.assertIsNone(other.shown(TWO))
        self.assertEqual(other.shown(ONE), (101, 1))

    def test_again_after_the_server_was_restored_from_a_backup(self):
        self.day_run(day(1), [101, 102])
        self.day_run(day(), [101])
        del self.server.prices["cardmarket", "EUR", day()]  # the "no price" row is gone with it
        self.assertEqual(self.server.shown(TWO), (102, 1))
        self.ok(again=(day(1), day()))
        self.assertIsNone(self.server.shown(TWO))
        self.assertEqual(self.server.shown(ONE), (101, 1))


class Steady(Job):
    def test_no_reference_matches_any_product(self):
        self.publish(day(), products([555]))
        self.fails("None of the")
        self.assertFalse((self.folder / "newest-delivered").exists())
        self.assertEqual(self.posts(), 0)
        with self.assertRaises(Problem):
            prices.health(self.folder)

    def test_nothing_is_posted_again_and_a_gone_price_is_said_once_a_day(self):
        self.day_run(day(1), [101, 102])
        for when, gone in ((day(), 1), (day(-1), 0)):
            del self.server.deliveries[:]
            self.day_run(when, [101])
            self.assertEqual(sum("market" not in line for _, lines in self.sent() for line in lines), gone, when)
            before = self.posts()
            self.ok()
            self.assertEqual(self.posts(), before)
        self.assertIsNone(self.server.shown(TWO))


if __name__ == "__main__":
    unittest.main()
