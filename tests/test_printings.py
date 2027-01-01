"""The version names and which product each version's price is. Everything here is invented.

The euro cases are those of the app's OlderPriceTests and PriceTests, with other names and amounts.
"""
import unittest

from kortopia_sync import cardmarket, printings
from kortopia_sync.cardmarket import Amounts, Product


def v(kind="normal", number=None, foil=None, subtype=None, stamp=None, size="standard"):
    """A variant as in TCGdex's repository."""
    value = {"type": kind, "size": size}
    if foil:
        value["foil"] = foil
    if subtype:
        value["subtype"] = subtype
    if stamp:
        value["stamp"] = [stamp] if isinstance(stamp, str) else stamp
    if number:
        value["thirdParty"] = {"cardmarket": number}
    return value


def refs(card_id, variants, whole=None, rarity="Rare"):
    card = {"variants": variants, **({"thirdParty": {"cardmarket": whole}} if whole else {})}
    found = printings.printings(card, card_id.rsplit("-", 1)[0])
    return printings.references(card_id, rarity, found, printings.product(card))


def names(variants, set_id="en/moss1"):
    return printings.versions(printings.printings({"variants": variants}, set_id))


def cents(plain=None, low=None, reverse=None, reverse_low=None):
    return Product(Amounts(plain, low), Amounts(reverse, reverse_low))


def priced(card_id, variants, products, whole=None, rarity="Rare"):
    """version -> (market, low), all the way from the variants."""
    found = printings.printings({"variants": variants}, card_id.rsplit("-", 1)[0])
    result = cardmarket.prices(card_id, printings.versions(found), refs(card_id, variants, whole, rarity), products)
    return {version: tuple(amounts) for version, amounts in result.items()}


class VersionNames(unittest.TestCase):
    def test_kind_foil_subtype_and_stamps(self):
        self.assertEqual(names([v("holo", foil="cosmos", subtype="shadowless", stamp=["1st-edition", "staff"])]),
                         ["holo-cosmos-shadowless-1st-edition-staff"])

    def test_spaces_and_capitals(self):
        self.assertEqual(names([v("reverse", foil="Cracked Ice", stamp="Set Logo")]), ["reverse-cracked-ice-set-logo"])

    def test_first_edition_spellings(self):
        for spelling in ("1st-edition", "1st Edition", "1st edition"):
            self.assertEqual(names([v("holo", stamp=spelling)]), ["holo-1st-edition"], spelling)

    def test_thirtieth_anniversary_unlimited_and_blue_border_say_nothing(self):
        self.assertEqual(names([v("holo", stamp=["30th-anniversary", "set logo"])]), ["holo-set-logo"])
        self.assertEqual(names([v("holo", subtype="unlimited")]), ["holo"])
        self.assertEqual(names([v("normal", subtype="blue-border"), v("reverse", subtype="peelable-ditto")]),
                         ["normal", "reverse-peelable-ditto"])

    def test_other_sizes_are_left_out(self):
        self.assertEqual(names([v("normal"), v("holo", size="jumbo")]), ["normal"])

    def test_no_type_is_normal_and_a_version_is_listed_once(self):
        self.assertEqual(names([{}, v("normal"), v("holo")]), ["normal", "holo"])

    def test_card_without_variants_is_normal(self):
        self.assertEqual(printings.versions(printings.printings({}, "en/moss1")), ["normal"])

    def test_variants_as_flags(self):
        card = {"variants": {"normal": True, "reverse": True, "holo": False, "firstEdition": True, "wPromo": True}}
        self.assertEqual(printings.versions(printings.printings(card, "en/moss1")),
                         ["normal", "normal-1st-edition", "normal-w-promo", "reverse", "reverse-1st-edition"])

    def test_legendary_collections_foil(self):
        self.assertEqual(names([v("reverse", foil="firework")], "en/lc"), ["reverse"])
        self.assertEqual(names([v("reverse", foil="firework")], "en/moss1"), ["reverse-firework"])
        self.assertEqual(names([v("reverse", foil="cosmos")], "en/lc"), ["reverse-cosmos"])
        self.assertEqual(refs("en/lc-7", [v("holo", 5), v("reverse", 5, foil="firework")]), [("holo", 5), ("reverse", 5)])


class Modern(unittest.TestCase):
    def test_product_on_the_card_is_the_first_plain_versions_and_the_reverses(self):
        self.assertEqual(refs("en/sv99-198", [v("reverse"), v("normal"), v("holo"), v("reverse", foil="cosmos")], whole=7),
                         [("reverse", 7), ("normal", 7)])

    def test_the_apps_case_of_a_price_for_the_card_as_a_whole(self):
        products = {7: cents(4, 3, 31, 6)}
        self.assertEqual(priced("en/sv99-198", [v("reverse"), v("normal"), v("holo"), v("reverse", foil="cosmos")], products, whole=7),
                         {"reverse": (31, 6), "normal": (4, 3)})

    def test_products_on_versions_count_and_the_cards_own_is_then_ignored(self):
        self.assertEqual(refs("en/sv99-001", [v("normal", 1), v("reverse"), v("reverse", 3, foil="pokeball")], whole=9),
                         [("normal", 1), ("reverse-pokeball", 3)])

    def test_several_products_with_the_same_version(self):
        variants = [v("normal", 1), v("normal", 2), v("normal", 1)]
        self.assertEqual(refs("en/sv99-001", variants), [("normal", 1), ("normal", 2)])
        self.assertEqual(priced("en/sv99-001", variants, {1: cents(), 2: cents(80)}), {"normal": (80, None)})
        self.assertEqual(priced("en/sv99-001", variants, {1: cents(50), 2: cents(80)}), {"normal": (50, None)})

    def test_a_stamp_has_only_a_product_of_its_own(self):
        self.assertEqual(refs("en/me99-001", [v("normal"), v("normal", stamp="staff")], whole=4), [("normal", 4)])


class Older(unittest.TestCase):
    def test_shadowless_editions_share_a_product(self):
        variants = [v("holo", 100, subtype="unlimited"), v("holo", 200, subtype="shadowless", stamp="1st-edition"),
                    v("holo", 200, subtype="shadowless"), v("holo", subtype="1999-2000-copyright")]
        self.assertEqual(priced("en/old1-4", variants, {100: cents(410), 200: cents(3900)}),
                         {"holo": (410, None), "holo-shadowless": (3900, None)})

    def test_the_first_edition_of_a_shared_product_has_none(self):
        variants = [v("holo", 100), v("holo", 100, stamp="1st-edition")]
        self.assertEqual(priced("en/old1-9", variants, {100: cents(4321)}), {"holo": (4321, None)})

    def test_a_product_on_the_first_edition_alone_is_the_unlimited_ones_too(self):
        variants = [v("holo"), v("holo", 100, stamp="1st-edition"), v("holo", 100, stamp="pre-release")]
        self.assertEqual(priced("en/old2-9", variants, {100: cents(2700)}), {"holo": (2700, None)})
        self.assertEqual(refs("en/old2-9", variants), [("holo", 100)])

    def test_stamps_and_foils_never_get_another_versions_price(self):
        variants = [v("holo", 1, foil="cracked-ice"), v("holo", 1), v("reverse", 1), v("reverse", 1, foil="league"),
                    v("holo", 3, stamp="staff")]
        self.assertEqual(priced("en/old3-10", variants, {1: cents(6, reverse=9), 3: cents(70)}, rarity="Holo Rare"),
                         {"holo": (6, None), "reverse": (9, None), "holo-staff": (70, None)})

    def test_rarity_decides_between_normal_and_holo(self):
        variants = [v("holo", 1), v("normal", 1)]
        for rarity, owner in (("Rare", "normal"), ("Holo Rare", "holo"), (None, "normal")):
            self.assertEqual(priced("en/old4-16", variants, {1: cents(120)}, rarity=rarity), {owner: (120, None)}, rarity)

    def test_whole_card_price(self):
        self.assertEqual(priced("en/old5-1", [v("normal")], {8: cents(910, reverse=440)}, whole=8), {"normal": (910, None)})

    def test_the_set_logo_is_the_reverse_of_the_late_ex_sets(self):
        variants = [v("holo"), v("holo", stamp="set-logo")]
        self.assertEqual(priced("en/ex12-1", variants, {8: cents(700, reverse=5100)}, whole=8),
                         {"holo": (700, None), "holo-set-logo": (5100, None)})

    def test_a_set_logo_that_all_reverses_have_says_nothing(self):
        self.assertEqual(refs("en/old6-1", [v("holo", 1), v("reverse", 1, stamp="set-logo")]),
                         [("holo", 1), ("reverse-set-logo", 1)])


class Languages(unittest.TestCase):
    def test_chinese_has_none(self):
        for language in ("zh-tw", "zh-cn"):
            self.assertEqual(refs(f"{language}/sv99-001", [v("normal", 1)], whole=2), [])
            self.assertEqual(refs(f"{language}/old1-001", [v("normal", 1)]), [])


def both(kind="normal", cardmarket=None, tcgplayer=None, **more):
    """A variant with its products at the two shops."""
    value = v(kind, **more)
    shops = {name: number for name, number in (("cardmarket", cardmarket), ("tcgplayer", tcgplayer)) if number}
    if shops:
        value["thirdParty"] = shops
    return value


def tcgplayer(card_id, variants, whole=None):
    card = {"variants": variants, **({"thirdParty": {"tcgplayer": whole}} if whole else {})}
    found = printings.printings(card, card_id.rsplit("-", 1)[0])
    return printings.tcgplayer_references(card_id, found, printings.product(card, "tcgplayer"))


class TCGplayer(unittest.TestCase):
    def test_each_version_has_its_product(self):
        self.assertEqual(tcgplayer("en/moss1-1", [both("normal", tcgplayer=1), both("reverse", tcgplayer=2), both("holo", tcgplayer=3, stamp="staff")]),
                         [("normal", 1), ("reverse", 2), ("holo-staff", 3)])

    def test_several_versions_with_one_product_all_get_it(self):
        variants = [both("normal", tcgplayer=1), both("reverse", tcgplayer=1), both("normal", tcgplayer=1, stamp="1st-edition")]
        self.assertEqual(tcgplayer("en/old1-1", variants), [("normal", 1), ("reverse", 1), ("normal-1st-edition", 1)])

    def test_the_product_on_the_card(self):
        variants = [v("normal"), v("reverse"), v("normal", stamp="1st-edition"), v("reverse", foil="cosmos"), v("normal", stamp="staff"),
                    v("holo", subtype="shadowless")]
        for card_id in ("en/sv99-001", "en/old1-1"):
            with self.subTest(card_id):
                self.assertEqual(tcgplayer(card_id, variants, whole=9), [("normal", 9), ("reverse", 9), ("normal-1st-edition", 9)])

    def test_not_the_cards_own_when_a_variant_has_one(self):
        self.assertEqual(tcgplayer("en/sv99-001", [both("normal", tcgplayer=1), v("reverse")], whole=9), [("normal", 1)])

    def test_a_cardmarket_product_on_a_variant_does_not_count(self):
        self.assertEqual(tcgplayer("en/sv99-001", [v("normal", 1)], whole=9), [("normal", 9)])

    def test_one_version_with_two_products_gets_none(self):
        variants = [both("normal", tcgplayer=1), both("normal", tcgplayer=2), both("reverse", tcgplayer=3)]
        self.assertEqual(tcgplayer("en/sv99-001", variants), [("reverse", 3)])

    def test_chinese_has_none(self):
        for language in ("zh-tw", "zh-cn"):
            self.assertEqual(tcgplayer(f"{language}/sv99-001", [both("normal", tcgplayer=1)]), [])
            self.assertEqual(tcgplayer(f"{language}/sv99-001", [v("normal")], whole=2), [])

    def test_cardmarkets_are_the_same_with_and_without(self):
        for card_id in ("en/sv99-001", "en/old1-1", "en/ex12-1", "ja/moss1-1"):
            with self.subTest(card_id):
                variants = [v("normal", 1), v("reverse"), v("holo", 2, stamp="1st-edition"), v("holo", stamp="set-logo")]
                with_them = [{**one, "thirdParty": {**one.get("thirdParty", {}), "tcgplayer": 50 + n}} for n, one in enumerate(variants)]
                for whole in (None, 9):
                    self.assertEqual(refs(card_id, with_them, whole=whole), refs(card_id, variants, whole=whole))


class SwappedBalls(unittest.TestCase):
    CARD = "en/sv10.5w-002"

    def expect(self, pokeball, masterball):
        variants = [v("normal", 1), v("reverse", 1), v("reverse", pokeball, foil="pokeball"), v("reverse", masterball, foil="masterball")]
        products = {1: cents(9, 1, 17, 2), 20: cents(900, 400, 1100, 420), 30: cents(55, 4, 60, 5)}
        result = priced(self.CARD, variants, products)
        self.assertEqual(list(result), ["normal", "reverse", "reverse-pokeball", "reverse-masterball"])
        self.assertEqual(result["reverse"], (17, 2))
        self.assertEqual(result["reverse-pokeball"], (60, 5))
        self.assertEqual(result["reverse-masterball"], (1100, 420))

    def test_swaps_them_back(self):
        self.expect(pokeball=20, masterball=30)

    def test_also_when_tcgdex_has_put_it_right(self):
        self.expect(pokeball=30, masterball=20)

    def test_other_cards_are_left_as_they_are(self):
        self.assertEqual(refs("en/sv10.5w-001", [v("reverse", 30, foil="pokeball"), v("reverse", 20, foil="masterball")]),
                         [("reverse-pokeball", 30), ("reverse-masterball", 20)])


class AppPriceCases(unittest.TestCase):
    def test_promo_with_zero_and_null_fields(self):
        data = (b'{"version":1,"createdAt":"2030-06-15T02:41:38+0100","priceGuides":[{"idProduct":1,"idCategory":51,"avg":4.1,'
                b'"low":2.5,"trend":4.7,"avg30":4.4,"avg-holo":null,"low-holo":null,"trend-holo":0,"avg30-holo":null}]}')
        products = cardmarket.read(data, {1}).products
        self.assertEqual(priced("en/svx-001", [v("holo", 1)], products), {"holo": (470, 250)})

    def test_version_keys_and_duplicates(self):
        variants = [v("normal", 1), v("normal", stamp="player-rewards-program"), v("reverse", 2, foil="cosmos"),
                    v("reverse", foil="cosmos", stamp="player-rewards-program"), v("reverse", 3, foil="pokeball"),
                    v("reverse", foil="cosmos", stamp="professor-program")]
        products = {1: cents(3, 3, 8, 3), 2: cents(41, 3), 3: cents(None, 9, 29, 3)}
        self.assertEqual(priced("en/sve-001", variants, products),
                         {"normal": (3, 3), "reverse-cosmos": (41, 3), "reverse-pokeball": (29, 3)})


if __name__ == "__main__":
    unittest.main()
