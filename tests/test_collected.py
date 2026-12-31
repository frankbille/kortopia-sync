"""Reading the folder of cards collected by hand. Everything here is invented."""
import json
import tempfile
import unittest
from pathlib import Path

from kortopia_sync import collected
from kortopia_sync.problem import Problem

from tests.folder import Cards, png


class FolderCase(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.temporary = Path(temporary.name)
        self.folder = Cards(self.temporary / "cards")

    def read(self, languages=("zh-cn",)):
        return collected.read(self.folder.path, list(languages))

    def by_label(self):
        return {c.label: c for c in self.read().cards}


class Reading(FolderCase):
    def test_a_normal_card(self):
        self.folder.about(MOSS1C={"official": 64})
        self.folder.card("007", card_name_en="Pebblit", set_card_number_count=80, versions=["reverse-pokeball"])
        result = self.read()
        card, = result.cards
        self.assertEqual((card.set, card.label, card.number, card.name), ("zh-cn/MOSS1C", "007", "007", "苔石兽7"))
        self.assertEqual((card.rarity, card.printed, card.english, card.versions), ("Common", "7/64", "Pebblit", ("reverse-pokeball",)))
        self.assertEqual((card.width, len(card.picture)), (300, 16))
        self.assertEqual((result.sets["zh-cn/MOSS1C"]["name"], result.sets["zh-cn/MOSS1C"]["count"]), ("苔石洞", 80))
        self.assertEqual((result.whole, result.problems), (True, []))
        self.assertEqual(result.files, {card.picture: self.folder.path / "MOSS1C-007.png"})

    def test_rarities(self):
        self.folder.card("001", rarity="无标记")
        result = self.read()
        self.assertIsNone(result.cards[0].rarity)
        self.assertNotIn("Rarities", " ".join(result.notes))
        self.folder.card("002", rarity="ZZQ")
        result = self.read()
        self.assertEqual([c.rarity for c in result.cards], [None, None])
        self.assertIn("ZZQ on 1", " ".join(result.notes))

    def test_promos(self):
        self.folder.card("004", "SVP")
        self.folder.card("WAT", "SVP")
        self.folder.card("NaN4", "SVP")
        self.folder.card("FIR-3", "SVP")
        cards = self.by_label()
        self.assertEqual({c.set for c in cards.values()}, {"zh-cn/SV-P"})
        self.assertEqual((cards["004"].number, cards["004"].printed), ("004", "4/SV-P"))
        self.assertEqual((cards["WAT"].number, cards["WAT"].printed), ("WAT", None))
        self.assertEqual((cards["NaN4"].number, cards["NaN4"].printed), ("SV-P", None))
        self.assertEqual((cards["FIR-3"].number, cards["FIR-3"].printed), ("FIR", None))

    def test_broken_files_and_pictures(self):
        good = png()
        outside = self.temporary / "outside.png"
        outside.write_bytes(good)
        (self.folder.path / "link.png").symlink_to(outside)
        self.folder.card("001")
        self.folder.write("broken.json", "{not")
        self.folder.write("list.json", "[1, 2]")
        no_picture = {"missing": "002", "above": "003", "absolute": "004", "symlink": "005", "cut": "006"}
        self.folder.card("002", file="missing", picture=b"")
        self.folder.card("003", file="above", picture=b"", image_name="../outside.png")
        self.folder.card("004", file="absolute", picture=b"", image_name=str(outside))
        self.folder.card("005", file="symlink", picture=b"", image_name="link.png")
        self.folder.card("006", file="cut", picture=good[:len(good) // 2])
        self.folder.card("007", file="slash", code="MOSS/1C", picture=b"")
        self.folder.card("008", file="versions", versions=["Reverse Holo"])
        self.folder.card("009", file="first")
        self.folder.card("009", file="second")
        result = self.read()
        self.assertFalse(result.whole)
        problems = "\n".join(result.problems)
        for name in ("broken", "list", "missing", "above", "absolute", "symlink", "cut", "slash", "versions", "first", "second"):
            with self.subTest(name):
                self.assertIn(name + ".json", problems)
        cards = {c.label: c for c in result.cards}
        self.assertEqual(sorted(cards), ["001", *sorted(no_picture.values())])
        self.assertTrue(cards["001"].picture)
        for name, label in no_picture.items():
            with self.subTest(name):
                self.assertEqual(cards[label].picture, "")

    def test_each_fault_alone_means_not_whole(self):
        self.folder.card("001")
        for name, write in {"json": lambda: self.folder.write("x.json", "{"),
                            "picture": lambda: self.folder.card("002", file="x", picture=b""),
                            "twice": lambda: self.folder.card("001", file="x")}.items():
            with self.subTest(name):
                write()
                self.assertFalse(self.read().whole)
                (self.folder.path / "x.json").unlink()

    def test_a_card_without_number_needs_its_picture(self):
        self.folder.card("001")
        self.folder.card("NaN1", picture=b"")
        result = self.read()
        self.assertEqual([c.label for c in result.cards], ["001"])
        self.assertIn("MOSS1C-NaN1.json: it has no printed number", " ".join(result.problems))

    def test_what_nobody_can_read(self):
        def problem(path=None):
            with self.assertRaises(Problem):
                collected.read(path or self.folder.path, ["zh-cn"])

        problem(self.temporary / "nothing")
        problem()  # only the sets file
        self.folder.card()
        self.read()
        sets = self.folder.path / "collected-sets.json"
        for name, content in {"broken": "{", "no language": "{}", "wrong language": '{"language": "cn"}', "wrong language of a set": {"language": "cn"},
                              "date": {"releaseDate": "2030-13-01"}, "date without dashes": {"releaseDate": "20300101"},
                              "unknown field": {"colour": "green"}, "official as text": {"official": "64"},
                              "same as text": {"same": "007"}}.items():
            with self.subTest(name):
                sets.write_text(content if isinstance(content, str) else json.dumps({"language": "zh-cn", "sets": {"MOSS1C": content}}))
                problem()
        with self.subTest("missing"):
            sets.unlink()
            problem()
        with self.subTest("empty"):
            empty = self.temporary / "empty"
            empty.mkdir()
            problem(empty)

    def test_languages(self):
        self.folder.card("001")
        self.assertIsNone(self.read(("en", "ja")))
        self.folder.about(FERN1C={"language": "zh-tw"})
        self.folder.card("001", "FERN1C")
        self.assertEqual([c.set for c in self.read(("zh-tw",)).cards], ["zh-tw/FERN1C"])
        self.assertEqual([c.set for c in self.read(("zh-cn",)).cards], ["zh-cn/MOSS1C"])

    def test_english_names(self):
        for chinese, english, expected in (
                ("苔石兽GX", "Pebblit V", "Pebblit GX"),
                ("苔石兽", "Team Rocket's Pebblit", "Pebblit"),
                ("火箭队的苔石兽", "Team Rocket's Pebblit", "Team Rocket's Pebblit"),
                ("苔石兽", "Pebblit V", None),
                ("苔石兽", "Peb\u200bblit\ufeff", "Pebblit")):
            with self.subTest(chinese=chinese, english=english):
                self.assertEqual(collected.english_name(chinese, english), expected)

    def test_english_names_of_cards(self):
        self.folder.card("001", name="苔石兽GX", card_name_en="Pebblit V")
        self.folder.card("002", card_name_en="Pebblit V")
        result = self.read()
        self.assertEqual({c.label: c.english for c in result.cards}, {"001": "Pebblit GX", "002": None})
        self.assertIn("MOSS1C-002.json", " ".join(result.notes))


class Missing(unittest.TestCase):
    def test_what_is_missing(self):
        for labels, count, expected in (
                (("001", "002", "004", "007"), 7, "003, 005, 006"),
                (("0101", "0103", "0107", "0201"), 0, "0102, 0104, 0105, 0106"),
                (("0101", "0102", "0202"), 0, "0201"),
                (("001", "002"), 5, "3 more, by the size of the set"),
                (("001", "003"), 5, "002 and 2 more, by the size of the set"),
                (("001", "002"), 2, "")):
            with self.subTest(labels=labels, count=count):
                cards = [collected.Card("zh-cn/MOSS1C", label, "苔石兽", label) for label in labels]
                self.assertEqual(collected.missing(cards, count), expected)


if __name__ == "__main__":
    unittest.main()
