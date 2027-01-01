"""Japanese cards that TCGdex gives the product of another language, through the import and the daily job. Everything here is invented.

In Cardmarket's list, expansion -> {product: card}. A later expansion with the same cards as an earlier one is taken for another language."""
import json
import os
import unittest
from unittest import mock

from kortopia_sync import expansions, prices
from kortopia_sync.server import Server

from tests import pretend, test_importer
from tests.repository import card, cards_set, series
from tests.test_prices import day, products as price_lines

LIST = "Cardmarket's list of products"


def of(first, count=10, card_=901):
    """The products of one expansion: `count` numbers from `first`, for the cards from `card_`."""
    return {first + n: card_ + n for n in range(count)}


EARLIER, LATER, OTHER = of(101), of(201), of(301, card_=921)  # the first two have the same cards
TWINS = {10: EARLIER, 20: LATER, 30: OTHER}


def ja(**sets):
    """A Japanese series. Each set is id -> the product of each card, or None, or its variants."""
    def one(id_, number, product):
        more = {} if product is None else {"variants": product} if isinstance(product, list) else {"thirdParty": {"cardmarket": product}}
        return card({"ja": f"ペブリット{id_}の{number}"}, **more)

    return series("Koke", [cards_set(id_, id_, {str(n): one(id_, n, p) for n, p in enumerate(values, 1)}, name={"ja": "コケ"})
                           for id_, values in sets.items()], asian=True, name={"ja": "コケ"})


def english(products):
    value = {str(n): card(f"Pebblit {n}", thirdParty={"cardmarket": p}) for n, p in enumerate(products, 1)}
    return series("Fern", [cards_set("Fern Hollow", "fern1", value)])


class Case(test_importer.ImportCase):
    def setUp(self):
        super().setUp()
        patch = mock.patch.dict(os.environ, {"KORTOPIA_PRODUCTS_FILE": self.web.url + "/products.json"})
        patch.start()
        self.addCleanup(patch.stop)
        self.list(TWINS)

    def list(self, value):
        self.web.paths["/products.json"] = pretend.product_list(value) if isinstance(value, dict) else value

    def tcgdex(self, *japanese, **sets):
        """TCGdex with an English set, which it always has, and the Japanese sets."""
        self.source(test_importer.moss(10) + list(japanese) + ([ja(**sets)] if sets else []))

    def bring(self, *options, languages=("en", "ja"), **how):
        return self.cards(*options, languages=languages, **how)

    def ok(self, **how):
        self.assertEqual(self.bring(**how), [])

    def products_of(self, set_):
        """Number of the card -> the products that the server has for it."""
        return {int(i.rsplit("-", 1)[1]): [int(r["id"]) for r in line.get("references", [])]
                for i, line in self.server.cards.items() if not line.get("removed") and line["set"] == set_}

    def has(self, set_, *products):
        """One product for each card of the set, None for none."""
        self.assertEqual(self.products_of(set_), {n: [p] if p else [] for n, p in enumerate(products, 1)})

    def line_about(self, set_):
        lines = [line for line in self.said if line.strip().startswith(set_ + ":")]
        self.assertEqual(len(lines), 1, self.said)
        return lines[0]

    def publish(self, when):
        numbers = [n for first in (101, 201, 301) for n in range(first, first + 12)]
        others = {n: {"trend": 1} for n in range(9001, 11001)}  # so that a price less is nothing strange
        self.web.paths["/price.json"] = pretend.price_file(when, {**others, **price_lines(numbers)})

    def price_job(self):
        job = prices.Prices(self.folder.parent / "prices", Server(self.server.url, pretend.KEY, patience=0),
                            url=self.web.url + "/price.json", say=lambda text: None)
        job.site.patience = 0
        self.assertEqual(job.run(None), [])

    def row(self, ago, card_):
        return self.server.prices.get(("cardmarket", "EUR", day(ago)), {}).get((card_, "normal"))


class AWholeSet(Case):
    def test_in_a_later_expansion_gets_no_products_and_no_prices(self):
        self.tcgdex(koke1=range(201, 211), koke2=range(301, 311))
        self.ok()
        self.has("ja/koke1", *[None] * 10)
        self.has("ja/koke2", *range(301, 311))
        line = self.line_about("ja/koke1")
        for part in ("10 cards", "expansion 20 ", "the same cards as 10"):
            self.assertIn(part, line)
        self.publish(day())
        self.price_job()
        self.assertEqual([self.row(0, f"ja/koke1-{n}") for n in range(1, 11)], [None] * 10)
        self.assertEqual([self.server.shown(f"ja/koke2-{n}") for n in range(1, 11)], [(n, 1) for n in range(301, 311)])

    def test_wrong_prices_on_the_server_are_taken_away_after_a_yes(self):
        self.list({20: LATER, 30: OTHER})  # nothing yet says that expansion 20 is another language's
        self.tcgdex(koke1=range(201, 211), koke2=range(301, 311))
        self.ok()
        for ago in (1, 0):
            self.publish(day(ago))
            self.price_job()
        self.assertEqual(self.server.shown("ja/koke1-1"), (201, 1))
        others = {where: {k: v for k, v in rows.items() if not k[0].startswith("ja/koke1-")} for where, rows in self.server.prices.items()}
        self.list(TWINS)
        for _ in range(2):  # a no leaves them, and the next run asks again
            self.ok(answer=False)
            self.assertEqual(len(self.asked), 1)
            self.has("ja/koke1", *range(201, 211))
        self.ok(answer=True)
        self.assertEqual(len(self.asked), 1)
        self.has("ja/koke1", *[None] * 10)
        self.price_job()
        for n in range(1, 11):
            self.assertIsNone(self.server.shown(f"ja/koke1-{n}"))
            self.assertEqual([self.row(ago, f"ja/koke1-{n}") for ago in (1, 0)], [(None, None)] * 2)
        self.assertEqual({where: {k: v for k, v in rows.items() if not k[0].startswith("ja/koke1-")} for where, rows in self.server.prices.items()}, others)

    def test_everything_comes_back_when_tcgdex_is_corrected(self):
        self.tcgdex(koke1=range(101, 111), koke2=range(301, 311))
        self.list({10: EARLIER, 30: OTHER})
        self.ok()
        self.publish(day())
        self.price_job()
        self.list(TWINS)
        self.tcgdex(koke1=range(201, 211), koke2=range(301, 311))
        self.ok(answer=True)
        self.price_job()
        self.assertIsNone(self.server.shown("ja/koke1-1"))
        self.tcgdex(koke1=range(101, 111), koke2=range(301, 311))
        self.ok(answer=None)
        self.has("ja/koke1", *range(101, 111))
        self.price_job()
        self.assertEqual([self.server.shown(f"ja/koke1-{n}") for n in range(1, 11)], [(n, 1) for n in range(101, 111)])

    def test_partly_corrected(self):
        """Also while most of them are still wrong."""
        for right in (3, 5, 8):
            with self.subTest(right=right):
                self.tcgdex(koke1=[*range(101, 101 + right), *range(201 + right, 211)])
                self.ok(answer=True)
                self.has("ja/koke1", *range(101, 101 + right), *[None] * (10 - right))
        self.publish(day())
        self.price_job()
        self.assertEqual([self.server.shown(f"ja/koke1-{n}") for n in range(1, 11)], [(n, 1) for n in range(101, 109)] + [None] * 2)

    def test_in_a_later_expansion_with_the_cards_of_two_sets(self):
        self.list({10: EARLIER, 11: OTHER, 20: {**LATER, **of(221, card_=921)}})
        self.tcgdex(koke1=range(201, 211), koke2=range(301, 311))
        self.ok()
        self.has("ja/koke1", *[None] * 10)
        self.has("ja/koke2", *range(301, 311))
        self.assertIn("the same cards as 10", self.line_about("ja/koke1"))


class SharedAndRight(Case):
    def test_an_english_twin_that_is_earlier(self):
        for languages in (("en", "ja"), ("ja",)):
            with self.subTest(languages=languages):
                self.tcgdex(english(range(101, 111)), koke1=range(201, 211))
                self.ok(languages=languages)
                self.has("ja/koke1", *range(201, 211))
        self.has("en/fern1", *range(101, 111))

    def test_two_versions_in_two_expansions_with_the_same_cards(self):
        def both(n):
            return [{"type": "normal", "thirdParty": {"cardmarket": 101 + n}}, {"type": "reverse", "foil": "pokeball", "thirdParty": {"cardmarket": 201 + n}}]

        self.list({**TWINS, 40: of(401, card_=921)})
        self.tcgdex(koke1=[both(n) for n in range(10)], koke2=range(401, 411))  # koke2 has only the later ones
        self.ok()
        self.assertEqual(self.products_of("ja/koke1"), {n + 1: [101 + n, 201 + n] for n in range(10)})
        self.has("ja/koke2", *[None] * 10)

    def test_a_few_cards_with_a_second_version_in_another_language(self):
        def variants(n):
            return [{"type": "normal", "thirdParty": {"cardmarket": 101 + n}}] + [{"type": "reverse", "foil": "pokeball", "thirdParty": {"cardmarket": 201 + n}}] * (n < 3)

        self.tcgdex(koke1=[variants(n) for n in range(10)])
        self.ok()
        self.has("ja/koke1", *range(101, 111))

    def test_an_expansion_without_a_twin(self):
        """Such as one that Japanese and Chinese cards share: there is one product for each card."""
        self.list({10: EARLIER, 30: OTHER})
        self.tcgdex(koke1=range(101, 111))
        self.ok()
        self.has("ja/koke1", *range(101, 111))

    def test_a_later_twin_of_the_one_we_use(self):
        self.tcgdex(koke1=range(101, 111))
        self.ok()
        self.has("ja/koke1", *range(101, 111))


class AFewCards(Case):
    def test_in_a_good_set_only_those_lose_theirs(self):
        # Expansion 30 has many other cards too, so it is no twin.
        self.list({10: of(101, 13), 30: {**of(311, 2, card_=911), 320: 999, **of(330, card_=951)}})
        self.tcgdex(koke1=[*range(101, 111), 311, 312])
        self.ok()
        self.has("ja/koke1", *range(101, 111), None, None)
        line = self.line_about("ja/koke1")
        for part in ("2 cards", "expansion 30 ", "the set is 10"):
            self.assertIn(part, line)
        # A card that the set's own expansion doesn't have can only be where it is.
        self.tcgdex(koke1=[*range(101, 111), 320])
        self.ok(answer=True)
        self.assertEqual(self.products_of("ja/koke1")[11], [320])

    def test_different_cards_with_one_product(self):
        self.tcgdex(koke1=[101, 101, *range(103, 111)])
        self.ok()
        self.has("ja/koke1", None, None, *range(103, 111))

    def test_a_product_that_is_not_in_the_list(self):
        self.tcgdex(koke1=[*range(101, 110), 555])
        self.ok()
        self.has("ja/koke1", *range(101, 110), None)
        self.assertIn("aren't in Cardmarket's list", self.line_about("ja/koke1"))


class English(Case):
    def test_a_japanese_set_in_the_english_expansion(self):
        self.list({5: of(7001)})
        self.tcgdex(koke1=range(7001, 7011))
        self.ok()
        self.has("ja/koke1", *[None] * 10)
        self.assertIn("the English one", self.line_about("ja/koke1"))
        self.has("en/moss1", *range(7001, 7011))

    def test_a_few_english_cards_do_not_make_an_expansion_english(self):
        self.list({10: of(101, 12)})
        self.tcgdex(english([101, 102]), koke1=range(101, 113))
        self.ok()
        self.has("ja/koke1", *range(101, 113))

    def test_the_list_is_not_fetched_without_japanese_products(self):
        self.tcgdex(koke1=range(101, 111))
        self.ok(languages=("en",))
        self.has("en/moss1", *range(7001, 7011))
        self.tcgdex(koke1=[None] * 10)
        self.ok()
        self.assertNotIn("/products.json", [path for _, path, *_ in self.web.requests])


def two_shops(at_cardmarket, at_tcgplayer):
    return [{"type": "normal", "thirdParty": {"cardmarket": at_cardmarket, "tcgplayer": at_tcgplayer}}]


class TCGplayer(Case):
    def references(self, card_):
        return [(r["source"], r["id"]) for r in self.server.cards[card_].get("references", [])]

    def test_its_products_stay_when_cardmarkets_go(self):
        # 201 to 210 are a later twin in Cardmarket's list, and as TCGplayer's numbers that says nothing.
        self.tcgdex(koke1=[two_shops(201 + n, 211 - n - 1) for n in range(10)])
        self.ok()
        for n in range(10):
            self.assertEqual(self.references(f"ja/koke1-{n + 1}"), [("tcgplayer", str(210 - n))])

    def test_its_numbers_are_not_looked_up(self):
        """Neither one that is in the English expansion, nor one that isn't in the list."""
        self.list({5: of(7001), 10: EARLIER})
        self.tcgdex(koke1=[two_shops(101, 7001), two_shops(102, 55555), *[two_shops(103 + n, 201 + n) for n in range(8)]])
        self.ok()
        for n, at_tcgplayer in enumerate([7001, 55555, *range(201, 209)]):
            self.assertEqual(self.references(f"ja/koke1-{n + 1}"), [("cardmarket", str(101 + n)), ("tcgplayer", str(at_tcgplayer))])
        self.assertFalse([line for line in self.said if "ja/koke1:" in line], self.said)

    def test_the_list_is_not_fetched_for_tcgplayer_alone(self):
        self.tcgdex(koke1=[[{"type": "normal", "thirdParty": {"tcgplayer": 201 + n}}] for n in range(10)])
        self.ok()
        self.assertNotIn("/products.json", [path for _, path, *_ in self.web.requests])
        self.assertEqual(self.references("ja/koke1-1"), [("tcgplayer", "201")])


class TheList(Case):
    def setUp(self):
        super().setUp()
        self.tcgdex(koke1=range(201, 211))

    def asked_for(self):
        return [headers for _, path, headers, _ in self.web.requests if path == "/products.json"]

    def test_kept_and_asked_for_again(self):
        self.ok()
        self.assertTrue((self.folder / expansions.KEPT).exists())
        self.assertNotIn("If-None-Match", self.asked_for()[-1])
        self.ok()
        self.assertIn("If-None-Match", self.asked_for()[-1])  # the pretend web answers 304
        self.has("ja/koke1", *[None] * 10)

    def test_a_dry_run_keeps_nothing(self):
        self.assertEqual(self.bring("--dry-run"), [])
        self.assertEqual(len(self.asked_for()), 1)
        self.assertEqual(list(self.folder.rglob("*")), [])
        self.assertIn("the same cards as 10", self.line_about("ja/koke1"))

    def test_the_one_from_last_time_when_the_new_one_cannot_be_used(self):
        self.ok()
        kept = (self.folder / expansions.KEPT).read_bytes()
        good = pretend.product_list(TWINS)
        # Without expansion 10, so each would give the cards their products if it was used.
        unusable = {"not there": (404, {}, b""), "cut off": good[:len(good) // 2], "another version": json.dumps({**json.loads(good), "version": 2}).encode(),
                    "another shape": b'{"version": 1, "products": [{"idProduct": 201}]}', "much smaller": pretend.product_list({20: LATER, 30: of(301, 6)})}
        for what, answer in unusable.items():
            with self.subTest(what):
                self.list(answer)
                problems = self.bring(answer=True)
                self.assertEqual(len(problems), 1, problems)
                self.assertTrue(problems[0].startswith(LIST), problems[0])
                self.assertIn("from last time was used", problems[0])
                self.has("ja/koke1", *[None] * 10)
                self.assertEqual((self.folder / expansions.KEPT).read_bytes(), kept)

    def test_none_at_all(self):
        self.list({20: LATER})
        self.ok()
        (self.folder / expansions.KEPT).unlink()
        self.list((404, {}, b""))
        self.source(test_importer.moss(11) + [ja(koke1=[*range(101, 111), 111])])
        problems = self.bring(answer=True)
        self.assertEqual(len(problems), 1, problems)
        self.assertTrue(problems[0].startswith(LIST), problems[0])
        self.has("ja/koke1", *range(201, 211), None)  # what the server has, and nothing for the new card
        self.has("en/moss1", *range(7001, 7012))


if __name__ == "__main__":
    unittest.main()
