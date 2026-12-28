"""Cardmarket's price file, and what versions cost according to it. Everything here is invented."""
import unittest

from kortopia_sync import cardmarket
from kortopia_sync.cardmarket import Amounts, Product, Strange

from .pretend import price_file

DAY = "2030-06-15"


def one(**fields):
    fields = {name.replace("_holo", "-holo"): value for name, value in fields.items()}
    return cardmarket.read(price_file(DAY, {1: fields}), {1}).products[1]


def product(plain=None, reverse=None, low=None, reverse_low=None):
    return Product(Amounts(plain, low), Amounts(reverse, reverse_low))


class Reading(unittest.TestCase):
    def test_day_from_the_file(self):
        data = price_file(DAY, {1: {"trend": 1}})
        self.assertEqual(cardmarket.day_of(data), DAY)
        self.assertEqual(cardmarket.read(data).day, DAY)

    def test_count_singles_and_only_wanted_products(self):
        file = cardmarket.read(price_file(DAY, {1: {"trend": 1}, 2: {"trend": 2}, 3: {"trend": 3, "idCategory": 52}}), {2, 9})
        self.assertEqual((file.count, file.singles, list(file.products)), (3, {1, 2}, [2]))
        self.assertEqual(cardmarket.read(price_file(DAY, {1: {"trend": 1}})).products, {})

    def test_zero_and_null_are_no_price(self):
        self.assertEqual(one(trend=0, low=0, trend_holo=None), product())

    def test_amounts_are_cents(self):
        self.assertEqual(one(trend=1.15, low=0.02, trend_holo=1234.5, low_holo=3), product(115, 123450, 2, 300))

    def test_fallback_from_trend_to_avg30_to_avg(self):
        self.assertEqual(one(trend=3, avg30=2, avg=1).plain.market, 300)
        self.assertEqual(one(trend=0, avg30=2, avg=1).plain.market, 200)
        self.assertEqual(one(trend=None, avg30=0, avg=1).plain.market, 100)
        self.assertEqual(one(trend=1, trend_holo=None, avg30_holo=0, avg_holo=7).reverse.market, 700)

    def test_low_alone(self):
        self.assertEqual(one(low=0.5).plain, Amounts(None, 50))
        self.assertEqual(cardmarket.prices("en/a-1", ["normal"], [("normal", 1)], {1: product(low=50)}),
                         {"normal": Amounts(None, 50)})


class Broken(unittest.TestCase):
    def refused(self, data, text=None):
        with self.assertRaises(Strange) as caught:
            cardmarket.read(data, {1})
        if text:
            self.assertIn(text, str(caught.exception))

    def setUp(self):
        self.data = price_file(DAY, {1: {"trend": 1}, 2: {"trend": 2}})

    def test_wrong_version_number(self):
        self.refused(price_file(DAY, {1: {"trend": 1}}, version=2), "version 2")

    def test_cut_off_at_every_place(self):
        for length in range(len(self.data)):
            with self.subTest(length=length):
                self.refused(self.data[:length])

    def test_a_piece_missing_in_the_middle(self):
        at = self.data.index(b'"idProduct":2')
        self.refused(self.data[:at - 8] + self.data[at:])

    def test_changed_shape(self):
        self.refused(self.data.replace(b'"idProduct"', b'"productId"'))
        self.refused(self.data.replace(b'"idCategory"', b'"category"'))
        self.refused(self.data.replace(b'"trend"', b'"trendPrice"'))
        self.refused(self.data.replace(b'"priceGuides"', b'"guides"'))
        self.refused(self.data.replace(b'"trend":1', b'"trend":{"eur":1}'))
        self.refused(self.data[:-1] + b',"more":[]}')
        self.refused(self.data.replace(DAY.encode(), b"15/06/2030"), "which day")

    def test_html_instead_of_json(self):
        self.refused(b"<!DOCTYPE html><html><body>Back soon</body></html>")
        self.refused(b"")

    def test_absurd_amounts(self):
        for amount in (b"-1", b"20000000", b"1e300", b"NaN", b"Infinity", b'"1.5"', b"[1]"):
            with self.subTest(amount=amount):
                self.refused(self.data.replace(b'"trend":1', b'"trend":' + amount), "as an amount")

    def test_booleans_are_not_amounts(self):
        for amount in (b"true", b"false"):
            self.refused(self.data.replace(b'"trend":1', b'"trend":' + amount), "as an amount")


class Versions(unittest.TestCase):
    def market(self, card, versions, references, products):
        return {version: amounts.market for version, amounts in cardmarket.prices(card, versions, references, products).items()}

    def test_the_holo_fields_are_only_for_reverse(self):
        products = {1: product(10, 99)}
        self.assertEqual(self.market("en/a-1", ["normal", "holo", "reverse"], [("normal", 1), ("holo", 1), ("reverse", 1)], products),
                         {"normal": 10, "holo": 10, "reverse": 99})

    def test_reverse_without_its_price_has_none(self):
        self.assertEqual(self.market("en/a-1", ["reverse"], [("reverse", 1)], {1: product(10)}), {})

    def test_set_logo_of_the_later_ex_sets_is_reverse_only_without_a_reverse(self):
        products = {1: product(10, 99)}
        references = [("holo-set-logo", 1)]
        self.assertEqual(self.market("en/ex12-1", ["holo", "holo-set-logo"], references, products), {"holo-set-logo": 99})
        self.assertEqual(self.market("en/ex12-1", ["reverse", "holo-set-logo"], references, products), {"holo-set-logo": 10})
        self.assertEqual(self.market("en/old1-1", ["holo", "holo-set-logo"], references, products), {"holo-set-logo": 10})

    def test_a_pattern_with_its_own_product_falls_back_to_plain(self):
        self.assertEqual(self.market("en/a-1", ["reverse", "reverse-pokeball"], [("reverse", 1), ("reverse-pokeball", 2)],
                                     {1: product(10, 20), 2: product(30)}), {"reverse": 20, "reverse-pokeball": 30})

    def test_a_pattern_with_a_shared_product_does_not(self):
        self.assertEqual(self.market("en/a-1", ["normal", "reverse-pokeball"], [("normal", 1), ("reverse-pokeball", 1)],
                                     {1: product(10)}), {"normal": 10})

    def plain_only(self, *versions):
        """Which of these get a price, each with a product of its own that has only the plain fields."""
        references = [(version, n) for n, version in enumerate(versions, 1)]
        return set(self.market("en/a-1", versions, references, {n: product(10) for _, n in references}))

    def test_a_stamped_reverse_does_not_fall_back_to_plain(self):
        self.assertEqual(self.plain_only("reverse-staff", "reverse-set-logo", "reverse-1st-edition", "reverse-player-rewards-program",
                                         "reverse-professor-program"), set())

    def test_a_foil_falls_back_to_plain_also_when_stamped(self):
        versions = ("reverse-pokeball", "reverse-pokeball-staff", "reverse-player-reward")
        self.assertEqual(self.plain_only(*versions), set(versions))

    def test_the_first_reference_with_a_price_counts_and_unknown_products_are_passed_by(self):
        self.assertEqual(self.market("en/a-1", ["normal"], [("normal", 9), ("normal", 1), ("normal", 2), ("normal", 3)],
                                     {1: product(), 2: product(20), 3: product(30)}), {"normal": 20})


if __name__ == "__main__":
    unittest.main()
