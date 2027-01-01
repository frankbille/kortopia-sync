import tempfile
import unittest
from pathlib import Path

from kortopia_sync import tcgdex
from kortopia_sync.problem import Problem

from tests import pretend
from tests.repository import card, cards_set, pack, series

BROKEN = "const card: Card = {name: makeName()}\nexport default card\n"


def moss(cards, **fields):
    return series("Moss", [cards_set("Moss Hollow", "moss1", cards, **fields)])


def read(repository, languages=("en",), **options):
    return tcgdex.read(pack(repository, **options), list(languages))


def by_id(catalog):
    return {c["id"]: c for c in catalog.cards}


def cardmarket(number, **fields):
    return {"thirdParty": {"cardmarket": number}, **fields}


class Sets(unittest.TestCase):
    def test_two_sets_with_one_id(self):
        """The one whose file has the id as its name is right, whichever comes first."""
        for wrong in ("Aaa", "Zzz"):
            with self.subTest(wrong):
                repository = [series("Koke", asian=True, name={"zh-cn": "苔"}, sets=[
                    cards_set(wrong, "own1", {"1": card({"zh-cn": "小石"}), "2": card({"zh-cn": "小石"})}, name={"zh-cn": "石子"}),
                    cards_set("own1", "own1", {"1": card({"zh-cn": "小蕨"})}, name={"zh-cn": "蕨谷"})])]
                repository[0]["sets"].sort(key=lambda s: s["file"])
                catalog = read(repository, ["zh-cn"])
                self.assertEqual([c["name"] for c in catalog.cards], ["小蕨"])
                self.assertEqual(dict(catalog.left_out), {f"in Koke/{wrong}, which has the id of another set": 2})

    def test_ids_and_names_per_language(self):
        both = {"en": "Moss Hollow", "ja": "コケのくぼみ"}
        repository = [
            series("Moss", [cards_set("Moss Hollow", "moss1", {"1": card({"en": "Pebblit", "de": "Kiesel"})}, name=both)]),
            series("Koke", [cards_set("Koke", "moss1", {"1": card({"ja": "ペブリット"})}, name={"ja": "コケ"})], asian=True,
                   name={"ja": "コケ"}),
        ]
        catalog = read(repository, ["en", "ja"])
        self.assertEqual([(s["id"], s["name"]) for s in catalog.sets], [("en/moss1", "Moss Hollow"), ("ja/moss1", "コケ")])
        self.assertEqual([(c["id"], c["set"], c["name"]) for c in catalog.cards],
                         [("en/moss1-1", "en/moss1", "Pebblit"), ("ja/moss1-1", "ja/moss1", "ペブリット")])
        self.assertEqual(catalog.series, {"en/moss1": "moss", "ja/moss1": "koke"})
        self.assertEqual(catalog.version, "0123456789")

    def test_what_is_not_in_the_language_is_left_out(self):
        repository = [series("Moss", [
            cards_set("Moss Hollow", "moss1", {"1": card("Pebblit"), "2": card({"fr": "Caillou"})}),
            cards_set("Fern Gully", "fern1", {"1": card("Fernling")}, name={"fr": "Ravin"}),
            cards_set("Silent Bog", "bog1", {"1": card({"fr": "Muet"})}),
        ])]
        catalog = read(repository)
        self.assertEqual([s["id"] for s in catalog.sets], ["en/moss1"])
        self.assertEqual([c["id"] for c in catalog.cards], ["en/moss1-1"])
        self.assertEqual(catalog.broken, [])

    def test_digital_series_and_jumbo_set_are_left_out(self):
        repository = [
            moss({"1": card("Pebblit")}),
            series("Pocket", [cards_set("Glass Pond", "glass1", {"1": card("Fernling")})], id_="tcgp"),
            series("Huge", [cards_set("Huge", "jumbo", {"1": card("Boulderon")})]),
        ]
        self.assertEqual([s["id"] for s in read(repository).sets], ["en/moss1"])

    def test_simplified_chinese_that_repeats_traditional_is_left_out_and_counted(self):
        repository = [series("Koke", asian=True, name={"zh-tw": "苔", "zh-cn": "苔"}, sets=[
            cards_set("Same", "same1", {n: card({"zh-tw": "小石", "zh-cn": "小石"}) for n in "12"}, name={"zh-tw": "苔洞", "zh-cn": "苔洞"}),
            cards_set("Own", "own1", {"1": card({"zh-cn": "小蕨"})}, name={"zh-cn": "蕨谷"}),
        ])]
        catalog = read(repository, ["zh-tw", "zh-cn"])
        self.assertEqual([s["id"] for s in catalog.sets], ["zh-tw/same1", "zh-cn/own1"])
        self.assertEqual(dict(catalog.left_out), {"listed as simplified Chinese, but in traditional characters": 2})

    def test_order_of_the_cards(self):
        numbers = ["TG01", "10", "2a", "1", "2"]
        catalog = read([moss({n: card("Pebblit") for n in numbers})])
        self.assertEqual([(c["number"], c["position"]) for c in catalog.cards], [("1", 1), ("2", 2), ("2a", 3), ("10", 4), ("TG01", 5)])

    def test_release_date_as_an_object_and_order_of_sets(self):
        repository = [series("Moss", [
            cards_set("Later", "late1", {"1": card("Pebblit")}, date={"en": "2031-05-05", "fr": "2031-06-06"}),
            cards_set("Early", "early1", {"1": card("Fernling")}, date={"fr": "2029-01-02"}),
        ])]
        self.assertEqual([(s["id"], s["releaseDate"]) for s in read(repository).sets],
                         [("en/early1", "2029-01-02"), ("en/late1", "2031-05-05")])

    def test_promo_sets_have_no_official_count(self):
        repository = [series("Moss", [cards_set("Gifts", "svp", {"1": card()}, official=40), cards_set("Plain", "basep", {"1": card()}, official=40),
                                      cards_set("Moss Hollow", "moss1", {"1": card()}, official=40)])]
        official = {s["id"]: s.get("official") for s in read(repository).sets}
        self.assertEqual(official, {"en/svp": None, "en/basep": None, "en/moss1": 40})


class Printed(unittest.TestCase):
    def printed(self, set_id, numbers, official=None, others=()):
        sets = [cards_set("Chosen", set_id, {n: card() for n in numbers}, official=official),
                *(cards_set(name, id_, {n: card("Fernling") for n in ns}, official=total) for name, id_, ns, total in others)]
        catalog = read([series("Moss", sets)])
        return {c["id"].split("-", c["id"].count("-"))[-1]: c.get("printed") for c in catalog.cards if c["set"] == f"en/{set_id}"}

    def test_plain_numbers(self):
        self.assertEqual(self.printed("moss1", ["007", "7a", "12b"], official=30), {"007": "7/30", "7a": "7a/30", "12b": "12b/30"})

    def test_code_sets(self):
        self.assertEqual(self.printed("svp", ["045"]), {"045": "SVP 45"})
        self.assertEqual(self.printed("swshp", ["SWSH045"]), {"SWSH045": "SWSH 45"})

    def test_letters_with_total_and_alone(self):
        self.assertEqual(self.printed("moss1", ["TG01", "TG02", "TG30", "SL1", "ZZ1"], official=30),
                         {"TG01": "TG1/TG3", "TG02": "TG2/TG3", "TG30": "TG30/TG3", "SL1": "SL1", "ZZ1": None})

    def test_bare_and_unknown_number_sets(self):
        self.assertEqual(self.printed("basep", ["1"]), {"1": None})
        self.assertEqual(self.printed("mfb", ["1"], official=10), {"1": None})

    def test_reprints_print_the_original_number(self):
        others = [("Base", "base1", ["2"], 102), ("Gifts", "basep", ["24"], 53)]
        found = self.printed("cel25cc", ["CC01", "CC08", "CC02"], others=others)
        self.assertEqual(found["CC01"], "2/102")  # reprint of base1-2
        self.assertIsNone(found["CC08"])  # of a card whose number says nothing
        self.assertEqual(found["CC02"], "4/102")  # reprint of base1-4

    def test_reprint_of_a_set_that_is_not_there(self):
        self.assertEqual(self.printed("cel25cc", ["CC01"]), {"CC01": None})

    def test_alternate_artworks(self):
        others = [("Six", "xy6", ["92"], 108)]
        self.assertEqual(self.printed("xya", ["92a", "24a", "1"], others=others), {"92a": "92a/108", "24a": None, "1": None})

    def test_only_english_cards_have_it(self):
        repository = [series("Koke", [cards_set("Koke", "moss1", {"1": card({"ja": "ペブリット"})}, name={"ja": "コケ"})], asian=True,
                             name={"ja": "コケ"})]
        self.assertNotIn("printed", read(repository, ["ja"]).cards[0])


class CardLines(unittest.TestCase):
    def test_stamped(self):
        stamped = [{"type": "normal", "stamp": ["30th-anniversary"]}]
        repository = [series("Moss", [
            cards_set("Moss Hollow", "moss1", {"1": card(variants=stamped), "2": card(variants=[*stamped, {"type": "holo"}]), "3": card()}),
            cards_set("Party", "cel25", {"1": card()}),
        ])]
        self.assertEqual({i: c.get("stamped", False) for i, c in by_id(read(repository)).items()},
                         {"en/moss1-1": True, "en/moss1-2": False, "en/moss1-3": False, "en/cel25-1": True})

    def test_reprinted(self):
        twice = card("Pebblit", illustrator="A. Nobody", hp=40, attacks=[{"name": {"en": "Roll"}}])
        repository = [series("Moss", [
            cards_set("Moss Hollow", "moss1", {"1": twice, "2": card("Fernling", illustrator="A. Nobody")}),
            cards_set("Again", "base4", {"1": twice}),
        ])]
        self.assertEqual(sorted(i for i, c in by_id(read(repository)).items() if c.get("reprinted")), ["en/base4-1", "en/moss1-1"])

    def test_products_on_several_cards(self):
        shared = {"1": card(**cardmarket(500)), "2": card(**cardmarket(500)), "3": card(**cardmarket(501))}
        english = by_id(read([moss(shared)]))
        self.assertEqual([english[f"en/moss1-{n}"]["references"][0]["id"] for n in "123"], ["500", "500", "501"])
        asian = {n: {**c, "name": {"ja": "ペブリット"}} for n, c in shared.items()}
        japanese = by_id(read([series("Koke", [cards_set("Koke", "moss1", asian, name={"ja": "コケ"})], asian=True, name={"ja": "コケ"})], ["ja"]))
        self.assertNotIn("references", japanese["ja/moss1-1"])
        self.assertNotIn("references", japanese["ja/moss1-2"])
        self.assertEqual(japanese["ja/moss1-3"]["references"], [{"source": "cardmarket", "id": "501", "version": "normal"}])


def both_shops(in_cardmarket=None, in_tcgplayer=None, **more):
    shops = {name: number for name, number in (("cardmarket", in_cardmarket), ("tcgplayer", in_tcgplayer)) if number}
    return card(thirdParty=shops, **more)


def koke(cards):
    return series("Koke", [cards_set("Koke", "moss1", cards, name={"ja": "コケ"})], asian=True, name={"ja": "コケ"})


def shops(catalog):
    return {c["id"].rsplit("-", 1)[1]: [(r["source"], r["id"]) for r in c.get("references", [])] for c in catalog.cards}


class TwoShops(unittest.TestCase):
    def test_references_to_both_and_cardmarket_first(self):
        found = read([moss({"1": both_shops(500, 600)})]).cards[0]["references"]
        self.assertEqual(found, [{"source": "cardmarket", "id": "500", "version": "normal"}, {"source": "tcgplayer", "id": "600", "version": "normal"}])

    def test_two_english_cards_with_one_tcgplayer_product(self):
        catalog = read([moss({"1": both_shops(500, 600), "2": both_shops(500, 600), "3": both_shops(None, 601), "4": both_shops(None, 601)})])
        self.assertEqual(shops(catalog), {"1": [("cardmarket", "500")], "2": [("cardmarket", "500")], "3": [], "4": []})
        self.assertNotIn("references", by_id(catalog)["en/moss1-3"])

    def test_the_same_number_at_the_two_shops(self):
        for language, repository in (("en", moss), ("ja", koke)):
            with self.subTest(language):
                cards = {"1": both_shops(500, None, name={language: "x"}), "2": both_shops(None, 500, name={language: "x"})}
                self.assertEqual(shops(read([repository(cards)], [language])), {"1": [("cardmarket", "500")], "2": [("tcgplayer", "500")]})

    def test_the_product_of_an_unreadable_card_counts_for_its_own_shop(self):
        for shop, left in (("tcgplayer", {"1": [("cardmarket", "500")], "3": [("tcgplayer", "501")]}),
                           ("cardmarket", {"1": [("tcgplayer", "500")], "3": [("tcgplayer", "501")]})):
            with self.subTest(shop):
                cards = {"1": both_shops(500, 500, name={"ja": "x"}), "3": both_shops(None, 501, name={"ja": "x"}),
                         "2": f"const card: Card = {{name: makeName(), thirdParty: {{{shop}: 500}}}}\nexport default card\n"}
                self.assertEqual(shops(read([koke(cards)], ["ja"])), left)

    def test_the_products_of_english_cards_are_cardmarkets(self):
        self.assertEqual(read([moss({"1": both_shops(500, 600)})]).english, {500})


class Broken(unittest.TestCase):
    def test_one_unreadable_card_is_broken_and_not_gone(self):
        catalog = read([moss({"1": card(), "2": BROKEN})])
        self.assertEqual([c["id"] for c in catalog.cards], ["en/moss1-1"])
        self.assertEqual(catalog.broken, ["en/moss1-2"])

    def test_a_set_where_every_card_is_unreadable_is_not_gone(self):
        """Otherwise the import would take them for removed."""
        repository = [series("Moss", [cards_set("Moss Hollow", "moss1", {"1": card()}),
                                      cards_set("Fern Gully", "fern1", {"1": BROKEN, "2": BROKEN})])]
        self.assertEqual(sorted(read(repository).broken), ["en/fern1-1", "en/fern1-2"])

    def test_an_unreadable_card_keeps_its_place(self):
        catalog = read([moss({"1": card(), "2": BROKEN, "3": card(), "TG01": card(), "TG02": BROKEN, "TG03": card()}, official=30)])
        self.assertEqual([(c["number"], c["position"]) for c in catalog.cards], [("1", 1), ("3", 3), ("TG01", 4), ("TG03", 6)])
        self.assertEqual([c["printed"] for c in catalog.cards][2:], ["TG1/TG3", "TG3/TG3"])

    def test_the_product_of_an_unreadable_card_stays_shared(self):
        cards = {n: card({"ja": "ペブリット"}, **cardmarket(500)) for n in "12"}
        cards["2"] = "const card: Card = {name: makeName(), thirdParty: {cardmarket: 500}}\nexport default card\n"
        cards["3"] = card({"ja": "ペブリット"}, **cardmarket(501))
        catalog = read([series("Koke", [cards_set("Koke", "moss1", cards, name={"ja": "コケ"})], asian=True, name={"ja": "コケ"})], ["ja"])
        self.assertEqual(catalog.broken, ["ja/moss1-2"])
        self.assertNotIn("references", by_id(catalog)["ja/moss1-1"])
        self.assertEqual(by_id(catalog)["ja/moss1-3"]["references"][0]["id"], "501")

    def test_more_than_one_percent_unreadable(self):
        cards = {str(n): card() for n in range(1, 21)}
        cards.update({str(n): BROKEN for n in range(1, 7)})
        with self.assertRaisesRegex(Problem, "can't be read"):
            read([moss(cards)])

    def test_unreadable_set_or_series_file(self):
        for path in ("data/Moss/Moss Hollow", "data/Moss"):
            with self.subTest(path), self.assertRaisesRegex(Problem, "whole set or series"):
                read([moss({"1": card()}), series("Fern", [cards_set("Fern Gully", "fern1", {"1": card()})])],
                     extra={path + ".ts": "const set: Set = broken()\nexport default set\n"})

    def test_no_cards_in_a_language(self):
        with self.assertRaisesRegex(Problem, "no cards in ja"):
            read([moss({"1": card()}), series("Koke", [cards_set("Koke", "koke1", {"1": card({"ko": "x"})})], asian=True)], ["ja"])
        with self.assertRaises(Problem):
            read([moss({"1": card()})], ["ja"])

    def test_cut_off_or_wrong_archive(self):
        data = pack([moss({str(n): card() for n in range(1, 30)})])
        for bad in (data[:len(data) // 2], b"<html>no</html>", b""):
            with self.subTest(length=len(bad)), self.assertRaisesRegex(Problem, "No cards were changed"):
                tcgdex.read(bad, ["en"])


class Fetch(unittest.TestCase):
    def test_conditional_request_uses_the_kept_file(self):
        data = pack([moss({"1": card()})])
        web = pretend.PretendWeb({"/cards.tar.gz": data})
        self.addCleanup(web.close)
        with tempfile.TemporaryDirectory() as folder:
            def fetch(dry_run=False):
                return tcgdex.fetch(Path(folder), dry_run, web.url + "/cards.tar.gz", say=lambda _: None)

            self.assertEqual(fetch(dry_run=True), data)
            self.assertEqual(list(Path(folder).iterdir()), [])
            self.assertEqual(fetch(), data)
            self.assertNotIn("If-None-Match", web.requests[-1][2])
            self.assertEqual(fetch(), data)
            self.assertIn("If-None-Match", web.requests[-1][2])
            web.paths["/cards.tar.gz"] = newer = pack([moss({"1": card(), "2": card()})])
            self.assertEqual(fetch(), newer)
            self.assertEqual((Path(folder) / "tcgdex.tar.gz").read_bytes(), newer)
            web.paths["/cards.tar.gz"] = (404, {}, b"")
            with self.assertRaisesRegex(Problem, "404"):
                fetch()


if __name__ == "__main__":
    unittest.main()
