"""What PokeInvest's answers say, and which of its cards is ours. Everything here is invented."""
import datetime
import json
import unittest

from kortopia_sync import pokeinvest
from kortopia_sync.pokeinvest import OTHER_CARD, UNCLEAR, Answer, Listed, NoMatch, Price, Source, Strange, Wanted
from kortopia_sync.problem import Problem

from .pretend import PretendWeb, sold

TODAY = datetime.datetime.now(datetime.timezone.utc).date()  # as `sold` counts


def answer(*graded, **fields):
    value = {"pokeinvest_id": "pi_1", "name": "Pebblit #12", "set_name": "Pokemon Moss Hollow", "tcgplayer_id": "700", "currency": "USD", "ungraded": {},
             "graded": list(graded), **fields}
    return json.dumps(value).encode()


def read(*graded, **fields):
    return pokeinvest.read(answer(*graded, **fields), TODAY)


def prices(*graded):
    return read(*graded).prices


def day(ago):
    return (TODAY - datetime.timedelta(days=ago)).isoformat()


class Reading(unittest.TestCase):
    def test_the_card_and_its_other_printings(self):
        found = read(sold(usd=100), other_printings=[{"name": "Pebblit [Reverse Holo] #12", "pokeinvest_id": "pi_2"}])
        self.assertEqual((found.product, found.set_name), ("700", "Pokemon Moss Hollow"))
        self.assertEqual(found.listed, [Listed("pi_1", "Pebblit", (), "12"), Listed("pi_2", "Pebblit", ("reverseholo",), "12")])

    def test_cents(self):
        self.assertEqual(prices(sold(usd=12.34, ago=10)), {("psa", "10"): Price(1234, day(10))})
        self.assertEqual(prices(sold(usd=100))[("psa", "10")].cents, 10000)
        self.assertEqual(prices(sold(usd=0.57))[("psa", "10")].cents, 57)

    def test_the_last_sale_alone_is_no_price(self):
        self.assertEqual(prices(sold(basis="last")), {})

    def test_two_sales_are_too_few(self):
        self.assertEqual(prices(sold(sales=2)), {})
        self.assertEqual(list(prices(sold(sales=3))), [("psa", "10")])

    def test_an_old_newest_sale(self):
        self.assertEqual(list(prices(sold(ago=pokeinvest.OLDEST_SALE))), [("psa", "10")])
        self.assertEqual(prices(sold(ago=pokeinvest.OLDEST_SALE + 1)), {})

    def test_two_lines_for_one_grade_give_no_price_for_it(self):
        other = sold(grade="9", usd=40)
        for second in (sold(usd=200), sold(usd=100), sold(basis="last"), sold(sales=1)):
            for lines in ((sold(), second, other), (second, sold(), other)):
                with self.subTest(lines=[(l["basis"], l["sales"], l["median_usd"]) for l in lines]):
                    self.assertEqual(list(prices(*lines)), [("psa", "9")])

    def test_three_lines_for_one_grade(self):
        self.assertEqual(prices(sold(), sold(), sold()), {})

    def test_no_median(self):
        self.assertEqual(prices(sold(median_usd=None), sold(grade="9", usd=40)), {("psa", "9"): Price(4000, day(10))})

    def test_companies_and_grades_we_do_not_have_are_skipped(self):
        lines = [sold(grader="SGC"), sold(grader="HGA"), sold(grader="PGC"), sold(grade="11"), sold(grade="Authentic"), sold(grade="9", usd=40)]
        self.assertEqual(list(prices(*lines)), [("psa", "9")])

    def test_strange_answers(self):
        cases = {
            "not JSON": b"<html>",
            "nothing": b"",
            "a list": b"[]",
            "no graded": json.dumps({k: v for k, v in json.loads(answer()).items() if k != "graded"}).encode(),
            "another currency": answer(currency="EUR"),
            "median as text": answer(sold(median_usd="100")),
            "median as true": answer(sold(median_usd=True)),
            "median as NaN": answer(sold(median_usd=float("nan"))),
            "zero": answer(sold(usd=0)),
            "negative": answer(sold(usd=-5)),
            "enormous": answer(sold(usd=1e12)),
            "endless": answer(sold(usd=float("inf"))),
            "low above the median": answer(sold(usd=100, low_usd=101)),
            "a sale next week": answer(sold(ago=-7)),
            "unknown basis": answer(sold(basis="mean")),
            "another kind of id": answer(pokeinvest_id="12"),
            "id with more after it": answer(pokeinvest_id="pi_1/2"),
            "the id of another printing": answer(other_printings=[{"name": "Pebblit #12", "pokeinvest_id": "x"}]),
            "sales as text": answer(sold(sales="5")),
        }
        for what, data in cases.items():
            with self.subTest(what), self.assertRaises(Strange):
                pokeinvest.read(data, TODAY)


# The server's codes, as its API has them.
_WHOLE = [str(n) for n in range(1, 11)]
_HALVES_TO_8 = [f"{n}.5" for n in range(1, 9)]
SERVERS = {
    "psa": _WHOLE + _HALVES_TO_8,
    "cgc": _WHOLE + _HALVES_TO_8 + ["9.5", "pristine-10", "perfect-10"],
    "bgs": _WHOLE[:9] + _HALVES_TO_8 + ["9.5", "pristine-10", "black-label-10"],
    "tag": _WHOLE + _HALVES_TO_8 + ["pristine-10"],
    "ace": _WHOLE,
}


class Grades(unittest.TestCase):
    def test_what_it_calls_them(self):
        table = [("PSA", "10", "10"), ("PSA", "8.5", "8.5"), ("PSA", "9.5", None), ("PSA", "Authentic", None), ("CGC", "10", "10"),
                 ("CGC", "Pristine 10", "pristine-10"), ("CGC", "Perfect 10", "perfect-10"), ("CGC", "9.5", None), ("BGS", "10", None), ("BGS", "9.5", "9.5"),
                 ("BGS", "Pristine 10", "pristine-10"), ("BGS", "Black Label 10", "black-label-10"), ("TAG", "10", "10"), ("TAG", "Pristine 10", "pristine-10"),
                 ("TAG", "9.5", None), ("ACE", "10", "10"), ("ACE", "9.5", None), ("SGC", "10", None)]
        for company, called, code in table:
            with self.subTest(company=company, called=called):
                expected = [(company.lower(), code)] if code else []
                self.assertEqual(list(prices(sold(grader=company, grade=called))), expected)

    def test_every_code_is_the_servers(self):
        for company, codes in pokeinvest.GRADES.values():
            with self.subTest(company):
                self.assertLessEqual(set(codes.values()), set(SERVERS[company]))


def entry(name, id_="pi_1"):
    """A line as `read` makes it, from PokeInvest's name."""
    return pokeinvest._listed({"pokeinvest_id": id_, "name": name})


def there(*names, product="700", set_name="Pokemon Moss Hollow"):
    return Answer(product, set_name, [entry(name, f"pi_{n}") for n, name in enumerate(names, 1)], {})


def ours(version="normal", sharing=None, versions=None, card="en/moss1-12", number="12", name="Pebblit", product="700"):
    sharing = tuple(sharing or (version,))
    return Wanted(card, version, product, name, number, tuple(versions or sharing), sharing)


class Matching(unittest.TestCase):
    def fails(self, why, found, wanted):
        with self.assertRaises(NoMatch) as caught:
            pokeinvest.match(found, wanted)
        self.assertEqual(str(caught.exception), why)

    def gets(self, id_, found, wanted):
        self.assertEqual(pokeinvest.match(found, wanted), id_)

    def test_ordinary_and_reverse(self):
        found = there("Pebblit #12", "Pebblit [Reverse Holo] #12")
        both = ("normal", "reverse")
        self.gets("pi_1", found, ours("normal", both))
        self.gets("pi_2", found, ours("reverse", both))

    def test_ordinary_without_a_line_for_the_reverse_that_shares_the_product(self):
        self.fails(UNCLEAR, there("Pebblit #12"), ours("normal", ("normal", "reverse")))
        self.gets("pi_1", there("Pebblit #12"), ours("normal"))

    def test_two_that_could_both_be_ours(self):
        self.fails(UNCLEAR, there("Pebblit #12", "Pebblit #12"), ours())
        self.fails(UNCLEAR, there("Pebblit #12", "Pebblit [Reverse Holo] #12", "Pebblit [Reverse Holo] #12"), ours("reverse", ("normal", "reverse")))
        self.fails(UNCLEAR, there("Pebblit #12", "Pebblit [Holo] #12"), ours("holo"))

    def test_another_card(self):
        self.fails(OTHER_CARD, there("Pebblit #12", product="701"), ours())
        self.fails(OTHER_CARD, there("Pebblit #13"), ours())
        self.fails(OTHER_CARD, there("Fernling #12"), ours())

    def test_another_language(self):
        japanese = there("Pebblit #12", set_name="Pokemon Japanese Moss Hollow")
        chinese = there("Pebblit #12", set_name="Pokemon Chinese Moss Hollow")
        english = there("Pebblit #12")
        self.fails(OTHER_CARD, japanese, ours())
        self.fails(OTHER_CARD, chinese, ours())
        for card, right in (("ja/moss1-12", japanese), ("zh-tw/moss1-12", None), ("zh-cn/moss1-12", None), ("id/moss1-12", None)):
            for found in (japanese, chinese, english):
                with self.subTest(card=card, set_name=found.set_name):
                    if found is right:
                        self.gets("pi_1", found, ours(card=card))
                    else:
                        self.fails(OTHER_CARD, found, ours(card=card))

    def test_every_other_version_with_the_product_needs_a_line(self):
        found = there("Pebblit #12", "Pebblit [Reverse Holo] #12")
        three = ("normal", "reverse", "reverse-masterball")
        for version in three:
            self.fails(UNCLEAR, found, ours(version, three))
        self.gets("pi_2", there("Pebblit #12", "Pebblit [Reverse Holo] #12", "Pebblit [Master Ball] #12"), ours("reverse", three))
        old = ("normal-shadowless", "normal-shadowless-1st-edition", "normal-shadowless-red-cheek")
        self.fails(UNCLEAR, there("Pebblit [Shadowless] #12", "Pebblit [1st Edition] #12"), ours("normal-shadowless", old))

    def test_two_of_ours_never_get_the_same_line(self):
        found = there("Pebblit #12", "Pebblit [Holo] #12", "Pebblit [1st Edition] #12")
        four = ("normal", "holo", "normal-1st-edition", "holo-1st-edition")
        for version in four[2:]:
            self.assertFalse(pokeinvest.can_be_told(ours(version, four)))
            self.fails(UNCLEAR, found, ours(version, four))
        logos = ("normal", "normal-set-logo", "holo-set-logo")
        self.assertFalse(pokeinvest.can_be_told(ours("holo-set-logo", logos, card="en/ex7-12")))

    def test_a_name_with_one_common_word_is_another_card(self):
        for ours_, theirs, same in (("Dark Pebblit", "Dark Fernling", False), ("M Pebblit EX", "Mega Pebblit EX", True), ("Pebb\u2019lit", "Pebb'lit", True),
                                    ("Pébblit", "Pebblit ex", True), ("Mossy Research", "Mossy Research: Keeper Fern", True)):
            with self.subTest(ours_):
                found, wanted = there(theirs + " #12"), ours(name=ours_)
                self.gets("pi_1", found, wanted) if same else self.fails(OTHER_CARD, found, wanted)

    def test_a_printing_outside_the_brackets(self):
        for words in ("1st Edition", "1st Ed", "Reverse", "Staff", "Prerelease", "Jumbo", "Master Ball Pattern", "Pok\u00e9 Ball Foil"):
            with self.subTest(words):
                self.fails(UNCLEAR, there(f"Pebblit {words} #12"), ours())
        for words in ("Master Ball", "- Cosmos Holo"):
            with self.subTest(words):
                self.fails(OTHER_CARD, there(f"Pebblit {words} #12"), ours())
        self.gets("pi_1", there("Master Ball #12"), ours(name="Master Ball"))

    def test_japanese_names_are_not_compared(self):
        self.gets("pi_1", there("Pebblit #12", set_name="Pokemon Japanese Moss Hollow"), ours(card="ja/moss1-12", name="ペブリット"))

    def test_numbers_that_are_the_same(self):
        for one, other in (("001", "1"), ("1", "1/98"), ("001", "1/98"), ("SWSH045", "45"), ("TG12", "12")):
            for number, theirs in ((one, other), (other, one)):
                with self.subTest(ours=number, theirs=theirs):
                    self.gets("pi_1", there(f"Pebblit #{theirs}"), ours(number=number))

    def test_numbers_that_are_not(self):
        for one, other in (("12", "13"), ("12a", "12"), ("TG12", "GG12")):
            for number, theirs in ((one, other), (other, one)):
                with self.subTest(ours=number, theirs=theirs):
                    self.fails(OTHER_CARD, there(f"Pebblit #{theirs}"), ours(number=number))

    def test_another_printing_with_another_number(self):
        self.fails(UNCLEAR, there("Pebblit #12", "Pebblit [Reverse Holo] #13"), ours("reverse", ("normal", "reverse")))

    def test_a_printing_that_we_do_not_know(self):
        for extra in ("[Staff]", "[Reverse Holo] [Staff]"):
            for version in ("normal", "reverse", "holo", "normal-1st-edition", "reverse-pokeball", "normal-staff", "reverse-staff"):
                with self.subTest(extra=extra, version=version):
                    self.fails(UNCLEAR, there(f"Pebblit {extra} #12"), ours(version))

    def test_first_edition_and_ordinary_with_one_product(self):
        both = ("normal", "normal-1st-edition")
        found = there("Pebblit #12", "Pebblit [1st Edition] #12")
        self.gets("pi_1", found, ours("normal", both))
        self.gets("pi_2", found, ours("normal-1st-edition", both))
        for version in both:
            self.fails(UNCLEAR, there("Pebblit #12"), ours(version, both))

    def test_holo_and_ordinary_with_one_product(self):
        both = ("normal", "holo")
        found = there("Pebblit #12", "Pebblit [Holo] #12")
        self.gets("pi_1", found, ours("normal", both))
        self.gets("pi_2", found, ours("holo", both))
        for version in both:
            self.fails(UNCLEAR, there("Pebblit #12"), ours(version, both))

    def test_a_holo_card_alone(self):
        self.gets("pi_1", there("Pebblit #12"), ours("holo"))
        self.gets("pi_1", there("Pebblit [Holo] #12"), ours("holo"))

    def test_ball_patterns(self):
        sharing = ("normal", "reverse", "reverse-pokeball", "reverse-masterball")
        found = there("Pebblit #12", "Pebblit [Reverse Holo] #12", "Pebblit [Poke Ball] #12", "Pebblit [Master Ball] #12")
        for number, version in enumerate(sharing, 1):
            with self.subTest(version):
                self.gets(f"pi_{number}", found, ours(version, sharing))
        self.fails(UNCLEAR, there("Pebblit #12", "Pebblit [Poke Ball] #12"), ours("reverse-masterball", sharing))

    def test_a_ball_pattern_says_enough_by_itself(self):
        sharing = ("reverse-pokeball", "reverse-cosmos")  # the product of the last isn't known
        self.gets("pi_1", there("Pebblit [Poke Ball] #12"), ours("reverse-pokeball", sharing))
        self.fails(UNCLEAR, there("Pebblit #12"), ours("reverse-pokeball", sharing))
        self.fails(UNCLEAR, there("Pebblit [Poke Ball] #12"), ours("reverse-pokeball", ("reverse-pokeball", "reverse-pokeball-staff")))
        self.fails(UNCLEAR, there("Pebblit [Poke Ball] #12"), ours("reverse"))  # as a wrong product number gives
        self.fails(UNCLEAR, there("Pebblit #12", "Pebblit [Poke Ball] #12"), ours("normal", ("normal", "reverse-pokeball", "reverse-cosmos")))

    def test_a_secret_card_is_always_gold_or_rainbow(self):
        for version in ("holo-gold", "holo-rainbow"):
            with self.subTest(version):
                self.gets("pi_1", there("Pebblit #12"), ours(version))
                self.fails(UNCLEAR, there("Pebblit #12"), ours(version, versions=("holo", version)))
                self.fails(UNCLEAR, there("Pebblit #12"), ours(version + "-staff"))
                for other in ("Gold", "Rainbow", "Secret", "Reverse Holo"):
                    self.fails(UNCLEAR, there("Pebblit #12", f"Pebblit [{other}] #12"), ours(version))
        self.fails(UNCLEAR, there("Pebblit #12"), ours("holo-cosmos"))  # a card that should have an ordinary version too

    def test_a_name_that_cannot_be_read(self):
        for name in ("Pebblit", "Pebblit #12 #13", "Pebblit [Reverse Holo]"):
            with self.subTest(name):
                self.assertIsNone(entry(name).printing)
                self.fails(UNCLEAR, there(name), ours())
                self.fails(UNCLEAR, there("Pebblit #12", name), ours("reverse", ("normal", "reverse")))

    def test_the_number_twice_and_a_printing(self):
        self.fails(UNCLEAR, there("Pebblit [No Symbol] #2 #2"), ours(number="2"))
        self.gets("pi_2", there("Pebblit [No Symbol] #2 #2", "Pebblit #2"), ours(number="2"))


class Printings(unittest.TestCase):
    def of(self, version, sharing=None, versions=None, card="en/moss1-12"):
        return pokeinvest.printings(ours(version, sharing, versions, card=card), version)

    def test_stamps_give_nothing(self):
        for version in ("normal-staff", "reverse-staff"):
            for sharing in ((version,), ("normal", version)):
                with self.subTest(version=version, sharing=sharing):
                    self.assertEqual(self.of(version, sharing), set())

    def test_a_pattern_alone_with_the_ordinary_one_is_the_reverse(self):
        for version in ("reverse-set-logo", "reverse-energy"):
            with self.subTest(version):
                self.assertEqual(self.of(version, ("normal", version)), {("reverseholo",)})

    def test_a_pattern_beside_an_ordinary_reverse_is_not(self):
        self.assertEqual(self.of("reverse-energy", ("normal", "reverse", "reverse-energy")), set())
        self.assertEqual(self.of("reverse", ("normal", "reverse", "reverse-energy")), {("reverseholo",)})

    def test_a_stamped_pattern_gives_nothing(self):
        for version in ("reverse-cosmos-staff", "reverse-pokeball-staff", "reverse-energy-staff"):
            with self.subTest(version):
                self.assertEqual(self.of(version, ("normal", version), ("normal", "reverse", version)), set())

    def test_cosmos_holo(self):
        self.assertEqual(self.of("holo-cosmos"), {("cosmosholo",)})
        self.assertEqual(self.of("holo-cosmos-staff"), set())

    def test_what_is_in_round_brackets_counts_as_well(self):
        listed = lambda name: pokeinvest._listed({"pokeinvest_id": "pi_1", "name": name}).printing
        self.assertEqual(listed("Pebblit (Staff) #12"), ("staff",))
        self.assertEqual(listed("Pebblit (Staff) [Reverse Holo] #12"), ("reverseholo", "staff"))
        self.assertIsNone(listed("Pebblit (Staff #12"))

    def test_the_set_logo_of_a_late_ex_set_is_the_reverse(self):
        self.assertEqual(self.of("holo-set-logo", ("holo", "holo-set-logo"), card="en/ex7-12"), {("reverseholo",)})
        self.assertEqual(self.of("holo-set-logo", ("holo", "holo-set-logo")), set())


class Asking(unittest.TestCase):
    def setUp(self):
        self.web = PretendWeb()
        self.addCleanup(self.web.close)

    def test_a_key_that_no_key_looks_like_is_not_shown(self):
        for key in ("pk_very\nsecret", "pk_very\rsecret", "pk_very secret", "pk_very\tsecret", "pk_very\u00e9secret"):
            with self.subTest(key=repr(key)), self.assertRaises(Problem) as caught:
                Source(key, self.web.url)
            self.assertNotIn("secret", str(caught.exception))
        self.assertEqual(self.web.requests, [])

    def test_one_ask_is_one_request(self):
        for status in (200, 404, 429, 500, 503):
            with self.subTest(status):
                self.web.requests.clear()
                self.web.paths["/api/prices/700"] = (status, {"Retry-After": "1", "X-Calls-Used": "3", "X-Calls-Limit": "500"}, b"x")
                reply = Source("pk_pretend", self.web.url).ask("700")
                self.assertEqual(reply, (status, 3, 500, b"x"))
                self.assertEqual(len(self.web.requests), 1)

    def test_a_dropped_connection_is_one_request(self):
        self.web.paths["/api/prices/700"] = None
        with self.assertRaises(Problem):
            Source("pk_pretend", self.web.url).ask("700")
        self.assertEqual(len(self.web.requests), 1)

    def test_what_is_sent_and_counts_that_are_not_said(self):
        self.web.paths["/api/prices/pi_1"] = (200, {"X-Calls-Used": "many"}, b"x")
        reply = Source("pk_pretend", self.web.url).ask("pi_1")
        self.assertEqual((reply.used, reply.limit), (None, None))
        headers = self.web.requests[0][2]
        self.assertEqual((headers["X-API-Key"], headers["User-Agent"], headers["Connection"]), ("pk_pretend", "price-sync", "close"))


if __name__ == "__main__":
    unittest.main()
