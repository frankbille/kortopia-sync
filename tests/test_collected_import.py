"""The import with a folder of cards collected by hand, with a pretend web and server. Everything here is invented."""
import os
import shutil
import unittest
from unittest import mock

from kortopia_sync import pictures

from tests.folder import SET_NAMES, Cards, name_of, png
from tests.repository import card, cards_set, series
from tests.test_importer import ImportCase
from tests.test_pictures import converted, listing, webp

MOSS, FERN = "zh-cn/MOSS1C", "zh-cn/FERN1C"
NUMBERS = ("001", "002", "003")


def theirs(code="MOSS1C", numbers=NUMBERS, names=None, set_name=None, **fields):
    """TCGdex's set, with the folder's names unless `names` says otherwise. `names` is number -> name."""
    value = {n: card({"zh-cn": (names or {}).get(n) or name_of("MOSS1C", n)}, **fields) for n in numbers}
    name = set_name or SET_NAMES["MOSS1C"]
    return cards_set(code, code, value, name={"zh-cn": name}, official=50, date="2030-03-03")


class FolderImport(ImportCase):
    def setUp(self):
        super().setUp()
        self.collected = Cards(self.folder.parent / "collected-by-hand")
        patch = mock.patch.dict(os.environ, {"KORTOPIA_COLLECTED": str(self.collected.path)})
        patch.start()
        self.addCleanup(patch.stop)
        self.tcgdex()

    def tcgdex(self, *sets):
        """TCGdex has a set of its own that has nothing to do with the folder, and `sets`."""
        filler = cards_set("fill1", "fill1", {"1": card({"zh-cn": "填充兽"})}, name={"zh-cn": "填充"})
        self.source([series("Koke", [filler, *sets], asian=True, name={"zh-cn": "苔"})])

    def cards(self, *options, **how):
        return super().cards(*options, languages=("zh-cn",), **how)

    def fill(self, *numbers, code="MOSS1C"):
        for n in numbers or NUMBERS:
            self.collected.card(n, code)

    def imported(self):
        """The first import, of what is in the folder."""
        self.assertEqual(self.cards(), [])
        self.forget()

    def ids(self, set_=MOSS):
        return sorted(i for i, c in self.server.cards.items() if c.get("set") == set_ and not c.get("removed"))

    def assert_nothing_to_do(self):
        self.forget()
        self.assertEqual(self.cards(), [])
        self.assertEqual(self.posts(), [])

    def output(self):
        return "\n".join(self.said)


class Delivering(FolderImport):
    def test_first_import_and_then_nothing(self):
        self.collected.about(MOSS1C={"official": 64, "releaseDate": "2030-06-15", "series": "Moss"})
        self.fill("001", "002")
        before = self.collected.as_it_is()
        sources = {"tcgdex": pictures.Source("tcgdex", self.web.url + "/tcgdex", 1, 0)}
        self.web.paths["/tcgdex/index.json"] = listing({"svp": ["1"]})
        with mock.patch.object(pictures, "SOURCES", sources), mock.patch.object(pictures, "jpeg", converted):
            self.assertEqual(self.run_import(languages=("zh-cn",)), [])
            line = self.server.sets[MOSS]
            self.assertEqual((line["name"], line["official"], line["releaseDate"], line["series"]), ("苔石洞", 64, "2030-06-15", "Moss"))
            sent = self.server.cards[MOSS + "-001"]
            self.assertEqual((sent["set"], sent["name"], sent["number"], sent["rarity"], sent["names"], sent["printed"], sent["position"]),
                             (MOSS, "苔石兽1", "001", "Common", {"en": "Pebblit"}, "1/64", 1))
            self.assertEqual((sent["extra"]["collected"]["as"], sent["extra"]["collected"]["width"]), ("001", 300))
            for number in ("001", "002"):
                large = self.server.images[f"{MOSS}-{number}", "large"][0]
                self.assertEqual(large, converted((self.collected.path / f"MOSS1C-{number}.png").read_bytes(), ".png"))
            self.forget()
            self.assertEqual(self.run_import(languages=("zh-cn",)), [])
            self.assertEqual(self.posts(), [])
        self.assertEqual(self.collected.as_it_is(), before)

    def test_without_the_folder_the_cards_stay(self):
        self.fill()
        self.imported()
        for setting, problems in (("", 0), (str(self.collected.path) + "-gone", 1)):
            with self.subTest(setting=setting), mock.patch.dict(os.environ, {"KORTOPIA_COLLECTED": setting}):
                found = self.cards(answer=True)
                self.assertEqual(len(found), problems, found)
                self.assertEqual((self.posts(), self.asked, self.removed(), self.removed("sets")), ([], [], [], []))
                self.assertIn("they stay", self.output())

    def test_nothing_is_said_when_there_never_was_a_folder(self):
        with mock.patch.dict(os.environ, {"KORTOPIA_COLLECTED": ""}):
            self.assertEqual(self.cards(), [])
        self.assertNotIn("collected", self.output().lower())

    def test_dry_run(self):
        self.collected.card("001", set_card_number_count=3)
        self.collected.card("003", set_card_number_count=3)
        self.assertEqual(self.cards("--dry-run"), [])
        self.assertIn("zh-cn/MOSS1C: 2 in the folder, 2 new, 0 changed. Missing: 002", self.output())
        self.assertEqual(self.posts(), [])

    def test_one_set_only(self):
        self.fill()
        self.fill(code="FERN1C")
        self.assertEqual(self.cards("--set", MOSS), [])
        self.assertEqual(sorted(self.server.sets), [MOSS])
        self.assertEqual({c["set"] for c in self.server.cards.values()}, {MOSS})
        self.assertEqual(len(self.server.cards), 3)


class Removing(FolderImport):
    def setUp(self):
        super().setUp()
        self.fill()
        self.imported()

    def test_gone_from_the_folder(self):
        self.collected.remove("001")
        problems = self.cards()
        self.assertIn("--allow-removals", " ".join(problems))
        self.assertEqual((self.removed(), self.posts()), ([], []))
        self.assertEqual(self.cards(answer=False), [])
        self.assertEqual((len(self.asked), self.removed(), self.posts()), (1, [], []))
        self.assertEqual(self.cards(answer=True), [])
        self.assertIn("came from the folder", self.asked[0])
        self.assertEqual(self.removed(), [MOSS + "-001"])
        self.assertEqual([self.server.cards[f"{MOSS}-{n}"]["position"] for n in ("002", "003")], [1, 2])
        self.assert_nothing_to_do()

    def test_not_asked_when_a_file_is_broken(self):
        self.collected.remove("001")
        self.collected.write("broken.json", "{")
        problems = self.cards(answer=True)
        self.assertIn("broken.json", " ".join(problems))
        self.assertEqual((self.asked, self.removed()), ([], []))

    def test_a_whole_set(self):
        self.fill(code="FERN1C")
        self.imported()
        for n in NUMBERS:
            self.collected.remove(n, "FERN1C")
        self.assertEqual(self.cards(answer=True), [])
        self.assertEqual(self.removed(), [f"{FERN}-{n}" for n in NUMBERS])
        self.assertEqual(self.removed("sets"), [FERN])


class RemovingMany(FolderImport):
    def test_refused_without_asking(self):
        numbers = [f"{n:03}" for n in range(1, 31)]
        self.fill(*numbers)
        self.imported()
        for n in numbers[:21]:
            self.collected.remove(n)
        problems = self.cards(answer=True)
        self.assertIn("--allow-removals 21", " ".join(problems))
        self.assertEqual((self.asked, self.removed()), ([], []))
        self.assertEqual(self.cards("--allow-removals", "21"), [])
        self.assertEqual(self.removed(), [f"{MOSS}-{n}" for n in numbers[:21]])

    def test_cards_of_the_folder_dont_count_for_tcgdex(self):
        numbers = [str(n) for n in range(1, 31)]
        self.tcgdex(theirs("other", numbers, {n: f"石子{n}" for n in numbers}, "石子"))
        self.fill(*[f"{n:03}" for n in range(1, 231)])
        self.imported()
        self.tcgdex(theirs("other", numbers[:5], {n: f"石子{n}" for n in numbers}, "石子"))
        problems = self.cards(answer=True)
        # 25 of 31 from TCGdex. With the 230 from the folder it would be less than a tenth, and asked about.
        self.assertIn("wrong at TCGdex", " ".join(problems))
        self.assertEqual((self.asked, self.removed()), ([], []))

    def test_the_question_about_tcgdex_stays(self):
        self.tcgdex(theirs("other", names={n: f"石子{n}" for n in NUMBERS}, set_name="石子"))
        self.fill()
        self.imported()
        self.tcgdex(theirs("other", NUMBERS[:2], {n: f"石子{n}" for n in NUMBERS}, "石子"))
        self.assertEqual(self.cards(answer=True), [])
        self.assertEqual(len(self.asked), 1)
        self.assertIn("remove 1 cards and 0 sets", self.asked[0])
        self.assertNotIn("folder", self.asked[0])
        self.assertIn("TCGdex no longer has", self.output())
        self.assertEqual(self.removed(), ["zh-cn/other-003"])


class Joining(FolderImport):
    """TCGdex gets a set that the folder already has."""

    def setUp(self):
        super().setUp()
        self.fill()
        self.imported()
        self.before = dict(self.server.cards)

    def assert_joined(self):
        self.assertEqual(self.ids(), [f"{MOSS}-{n}" for n in NUMBERS])
        self.assertEqual((self.removed(), self.removed("sets")), ([], []))
        self.assertEqual(sorted(self.server.sets), [MOSS, "zh-cn/fill1"])
        for number in NUMBERS:
            line = self.server.cards[f"{MOSS}-{number}"]
            self.assertEqual((line["illustrator"], line["rarity"], line["names"], line["number"]), ("Test Painter", "Common", {"en": "Pebblit"}, number))

    def test_the_same_code(self):
        self.tcgdex(theirs(illustrator="Test Painter", rarity="None"))
        self.assertEqual(self.cards(answer=True), [])
        self.assertEqual(self.asked, [])
        self.assert_joined()
        self.assertEqual(self.server.sets[MOSS]["releaseDate"], "2030-03-03")
        self.assert_nothing_to_do()
        with mock.patch.dict(os.environ, {"KORTOPIA_COLLECTED": ""}):
            self.assert_nothing_to_do()

    def test_numbers_without_zeros(self):
        self.tcgdex(theirs(numbers=("1", "2", "3"), illustrator="Test Painter", rarity="None"))
        self.assertEqual(self.cards(answer=True), [])
        self.assert_joined()
        self.assert_nothing_to_do()

    def test_another_code(self):
        self.tcgdex(theirs("moss9", illustrator="Test Painter", rarity="None"))
        problems = " ".join(self.cards(answer=True))
        self.assertIn("zh-cn/moss9", problems)
        self.assertIn(MOSS, problems)
        self.assertEqual(self.server.cards.keys() - self.before.keys(), set())
        self.assertEqual((self.asked, self.removed()), ([], []))
        self.collected.about(MOSS1C={"tcgdex": "moss9"})
        self.assertEqual(self.cards(answer=True), [])
        self.assert_joined()
        self.assert_nothing_to_do()

    def test_the_same_code_and_other_cards(self):
        self.tcgdex(theirs(names={n: f"石子{n}" for n in NUMBERS}, numbers=(*NUMBERS, "004"), set_name="石子"))
        problems = self.cards(answer=True)
        self.assertIn("other cards. TCGdex's was left out", " ".join(problems))
        self.assertEqual(self.server.cards, self.before)
        self.assertEqual(self.asked, [])

    def test_no_number_in_common(self):
        """Then only the name of the set can say whether it is the same one."""
        self.tcgdex(theirs(numbers=("004",), set_name="石子"))
        self.assertIn("other cards. TCGdex's was left out", " ".join(self.cards(answer=True)))
        self.assertEqual(self.server.cards, self.before)
        self.tcgdex(theirs(numbers=("004",)))
        self.assertEqual(self.cards(answer=True), [])
        self.assertEqual(self.ids(), [f"{MOSS}-{n}" for n in (*NUMBERS, "004")])

    def test_a_number_with_two_names(self):
        self.tcgdex(theirs(names={"003": "石子"}, illustrator="Test Painter"))
        self.assertEqual(self.cards(answer=True), [])
        self.assertIn("another name at TCGdex", self.output())
        self.assertEqual(self.server.cards[MOSS + "-003"], self.before[MOSS + "-003"])
        self.assertEqual(self.server.cards[MOSS + "-002"]["illustrator"], "Test Painter")
        self.collected.about(MOSS1C={"same": ["003"]})
        self.assertEqual(self.cards(answer=True), [])
        self.assertEqual(self.ids(), [f"{MOSS}-{n}" for n in NUMBERS])
        self.assertEqual((self.server.cards[MOSS + "-003"]["name"], self.removed()), ("石子", []))


    def without_the_folder(self):
        return mock.patch.dict(os.environ, {"KORTOPIA_COLLECTED": ""})

    def as_another_code(self, numbers):
        """MOSS1C is TCGdex's moss9, which has more cards."""
        self.collected.about(MOSS1C={"tcgdex": "moss9"})
        self.tcgdex(theirs("moss9", numbers, illustrator="Test Painter"))
        self.assertEqual(self.cards(answer=True), [])
        self.assertEqual((self.asked, self.removed()), ([], []))

    def broken(self, code, *numbers, of=NUMBERS):
        """TCGdex can't be read about these."""
        set_ = theirs(code, of, illustrator="Test Painter")
        for n in numbers:
            set_["cards"][n] = "const card: Card = {name: makeName()}\nexport default card\n"
        self.tcgdex(set_)

    def assert_all_as_it_was(self, answer=True, problems=1):
        before = dict(self.server.cards), dict(self.server.sets)
        self.forget()
        found = self.cards(answer=answer)
        self.assertEqual((len(found), self.asked, self.posts()), (problems, [], []), found)
        self.assertEqual((self.server.cards, self.server.sets), before)

    def test_another_code_without_the_folder(self):
        """Also for cards that only TCGdex has, and when nobody has written it in the folder any more."""
        self.as_another_code((*NUMBERS, "004"))
        self.assertEqual(self.ids(), [f"{MOSS}-{n}" for n in (*NUMBERS, "004")])
        with self.without_the_folder():
            self.assert_all_as_it_was(problems=0)
        self.collected.about()
        self.assert_all_as_it_was(problems=0)

    def test_broken_in_a_set_with_another_code(self):
        self.as_another_code((*NUMBERS, "004"))
        self.broken("moss9", "004", of=(*NUMBERS, "004"))
        self.assert_all_as_it_was()
        self.assertEqual(len(self.cards("--set", MOSS, "--allow-removals", "5")), 1)
        self.assertEqual(self.removed(), [])

    def test_all_of_a_set_is_broken(self):
        self.tcgdex(theirs(illustrator="Test Painter"))
        self.assertEqual(self.cards(), [])
        self.broken("MOSS1C", *NUMBERS)
        self.assert_all_as_it_was()
        with self.without_the_folder():
            self.assert_all_as_it_was()

    def test_a_broken_file_moves_nothing(self):
        numbers = ("1", "2", "3")
        self.tcgdex(theirs(numbers=numbers, illustrator="Test Painter"))
        self.assertEqual(self.cards(), [])
        self.broken("MOSS1C", "1", of=numbers)
        self.assert_all_as_it_was()

    def test_two_sets_at_tcgdex_are_ours(self):
        self.as_another_code((*NUMBERS, "004"))
        self.tcgdex(theirs("moss9", (*NUMBERS, "004"), illustrator="Test Painter"), theirs(numbers=(*NUMBERS, "004"), names={"004": "石子"}))
        self.assert_all_as_it_was()

    def test_another_code_that_goes_away(self):
        """TCGdex's own MOSS1C has another card with the number of one that was joined."""
        self.as_another_code((*NUMBERS, "004"))
        self.tcgdex(theirs(numbers=(*NUMBERS, "004"), names={"004": "石子"}))
        self.assertIn("would get the ids of other cards", " ".join(self.cards(answer=True)))
        self.assertEqual((self.asked, self.server.cards[MOSS + "-004"]["name"]), ([], name_of("MOSS1C", "004")))

    def test_another_code_that_goes_away_and_the_same_card(self):
        """A name that was corrected at the same time. Somebody says that it is the same card."""
        self.as_another_code((*NUMBERS, "004"))
        self.tcgdex(theirs(numbers=(*NUMBERS, "004"), names={"004": "石子"}))
        self.collected.about(MOSS1C={"same": ["004"]})
        self.assertEqual(self.cards(answer=True), [])
        self.assertEqual((self.asked, self.server.cards[MOSS + "-004"]["name"]), ([], "石子"))

    def test_nobody_is_asked_about_a_set_that_is_not_clear(self):
        """What only TCGdex had of it isn't in the folder, but TCGdex has it still."""
        self.as_another_code((*NUMBERS, "004"))
        self.tcgdex(theirs("moss10", numbers=(*NUMBERS, "004")))
        self.collected.about()
        self.assertIn('"tcgdex": "moss10"', " ".join(self.cards(answer=True)))
        self.assertEqual((self.asked, self.removed()), ([], []))

    def test_the_folder_writes_a_number_otherwise(self):
        for joined in (False, True):
            with self.subTest(joined=joined):
                if joined:
                    self.tcgdex(theirs())
                    self.assertEqual(self.cards(), [])
                self.collected.remove("001" if not joined else "1")
                self.collected.card("1" if not joined else "01")
                self.assertEqual(self.cards(answer=True), [])
                self.assertEqual((self.ids(), self.asked), ([f"{MOSS}-{n}" for n in NUMBERS], []))

    def test_another_name_in_the_folder(self):
        self.collected.card("001", name="石子")
        self.assertEqual(self.cards(), [])
        self.assertIn("another name in the folder than before", self.output())
        self.assertEqual(self.server.cards[MOSS + "-001"]["name"], "石子")

    def test_an_id_that_tcgdex_would_take_is_not_offered(self):
        self.tcgdex(theirs(names={"003": "石子"}))
        self.assertEqual(self.cards(), [])
        self.collected.remove("003")
        self.assert_all_as_it_was(problems=0)


class TCGdexFirst(FolderImport):
    """The folder gets a set that TCGdex already has."""

    def first(self, *args, **fields):
        self.tcgdex(theirs(*args, **fields))
        with mock.patch.dict(os.environ, {"KORTOPIA_COLLECTED": ""}):
            self.assertEqual(self.cards(), [])
        self.before = dict(self.server.cards)

    def test_the_same_cards(self):
        self.first(numbers=("1", "2", "3"))
        self.fill()
        self.collected.card("004")
        self.assertEqual(self.cards(answer=True), [])
        self.assertEqual((self.ids(), self.asked), ([MOSS + n for n in ("-004", "-1", "-2", "-3")], []))
        self.assertEqual(self.server.cards[MOSS + "-1"]["names"], {"en": "Pebblit"})
        self.assert_nothing_to_do()

    def test_a_card_with_another_name_that_tcgdex_loses(self):
        self.first(names={"003": "石子"})
        self.fill()
        self.assertEqual(self.cards(), [])
        self.assertEqual(self.server.cards[MOSS + "-003"]["name"], "石子")
        self.tcgdex(theirs(numbers=NUMBERS[:2]))
        self.cards(answer=False)
        self.assertIn("have another name in the folder than on the server", self.output())
        self.assertEqual((len(self.asked), self.server.cards[MOSS + "-003"]["name"]), (1, "石子"))
        self.assertIn("remove 1 cards", self.asked[0])

    def test_a_set_with_other_cards_that_tcgdex_loses(self):
        self.first(names={n: f"石子{n}" for n in NUMBERS}, set_name="石子")
        self.fill()
        self.collected.card("004")
        self.assertIn("The one from the folder was left out", " ".join(self.cards()))
        self.tcgdex()
        self.cards(answer=False)
        self.assertEqual((len(self.asked), self.server.cards, self.server.sets[MOSS]["name"]), (1, self.before, "石子"))

    def test_a_broken_file(self):
        self.first(illustrator="Test Painter")
        self.collected.card("001", name="石子")
        self.collected.card("002")
        set_ = theirs()
        set_["cards"].update({n: "const card: Card = {name: makeName()}\nexport default card\n" for n in ("001", "002")})
        self.tcgdex(set_)
        self.assertEqual(len(self.cards(answer=True)), 1)
        self.assertEqual((self.asked, {i: self.server.cards[i] for i in self.ids()[:2]}), ([], {i: self.before[i] for i in self.ids()[:2]}))

    def test_another_code(self):
        """The ids on the server are TCGdex's then, and stay."""
        self.first("moss9")
        self.fill()
        self.collected.card("004")
        self.assertIn('write "tcgdex": "moss9"', " ".join(self.cards()))
        self.collected.about(MOSS1C={"tcgdex": "moss9"})
        self.assertEqual(self.cards(answer=True), [])
        self.assertEqual((self.asked, self.ids("zh-cn/moss9"), self.ids()), ([], [f"zh-cn/moss9-{n}" for n in (*NUMBERS, "004")], []))
        self.assertEqual(self.server.cards["zh-cn/moss9-001"]["names"], {"en": "Pebblit"})
        self.assert_nothing_to_do()
        with mock.patch.dict(os.environ, {"KORTOPIA_COLLECTED": ""}):
            self.assert_nothing_to_do()

    def joined_under_theirs(self):
        self.first("moss9")
        self.fill()
        self.collected.about(MOSS1C={"tcgdex": "moss9"})
        self.assertEqual(self.cards(answer=True), [])

    def assert_only_theirs(self):
        self.assertEqual(self.cards(answer=True), [])
        self.assertEqual((self.asked, self.ids("zh-cn/moss9"), self.ids()), ([], [f"zh-cn/moss9-{n}" for n in NUMBERS], []))
        self.assert_nothing_to_do()

    def test_another_code_that_is_no_longer_written(self):
        """The server remembers which code the folder uses."""
        self.joined_under_theirs()
        self.collected.about()
        self.assert_only_theirs()

    def test_another_code_that_tcgdex_changes(self):
        self.joined_under_theirs()
        self.tcgdex(theirs())
        self.assertIn('write "tcgdex": "MOSS1C"', " ".join(self.cards(answer=True)))
        self.collected.about(MOSS1C={"tcgdex": "MOSS1C"})
        self.assert_only_theirs()

    def test_another_code_while_tcgdex_has_both(self):
        """The folder's code is another set's there."""
        both = theirs("moss9"), theirs(names={n: f"石子{n}" for n in NUMBERS}, set_name="石子")
        self.tcgdex(*both)
        with mock.patch.dict(os.environ, {"KORTOPIA_COLLECTED": ""}):
            self.assertEqual(self.cards(), [])
        before = [self.server.cards[f"{MOSS}-{n}"] for n in NUMBERS]
        self.fill()
        self.collected.about(MOSS1C={"tcgdex": "moss9"})
        self.assertEqual(self.cards(answer=True), [])
        self.assertEqual((self.asked, [self.server.cards[f"{MOSS}-{n}"] for n in NUMBERS]), ([], before))
        self.assertEqual(self.server.cards["zh-cn/moss9-001"]["names"], {"en": "Pebblit"})
        self.assert_nothing_to_do()

    def test_the_folders_code_becomes_another_set_at_tcgdex(self):
        """The set was joined under the folder's code, but none of the folder's cards are left in it."""
        self.first()
        for n in NUMBERS:
            self.server.cards[f"{MOSS}-{n}"]["extra"] = {"tcgdex": f"zh-cn/moss9-{n}"}
        self.tcgdex(theirs(names={n: "石子" for n in NUMBERS}))
        with mock.patch.dict(os.environ, {"KORTOPIA_COLLECTED": ""}):
            self.assertIn("would get the ids of other cards", " ".join(self.cards(answer=True)))
        self.assertEqual([self.server.cards[f"{MOSS}-{n}"]["name"] for n in NUMBERS], [name_of("MOSS1C", n) for n in NUMBERS])

    def test_another_code_that_tcgdex_gets_later(self):
        """The folder's code is another set's, which was here first."""
        others = theirs(numbers=(*NUMBERS, "004"), names={n: f"石子{n}" for n in (*NUMBERS, "004")}, set_name="石子")
        self.tcgdex(others)
        with mock.patch.dict(os.environ, {"KORTOPIA_COLLECTED": ""}):
            self.assertEqual(self.cards(), [])
        before = [self.server.cards[f"{MOSS}-{n}"] for n in (*NUMBERS, "004")]
        self.fill()
        self.collected.about(MOSS1C={"tcgdex": "moss9"})
        self.assertIn("The one from the folder was left out", " ".join(self.cards(answer=True)))
        self.tcgdex(others, theirs("moss9", (*NUMBERS, "006")))
        self.assertEqual(self.cards(answer=True), [])
        self.assertEqual((self.asked, [self.server.cards[f"{MOSS}-{n}"] for n in (*NUMBERS, "004")]), ([], before))
        self.assertEqual(self.ids("zh-cn/moss9"), [f"zh-cn/moss9-{n}" for n in (*NUMBERS, "006")])
        self.assert_nothing_to_do()

    def test_places_in_a_set_with_ids_from_two(self):
        self.fill("001", "002")
        self.assertEqual(self.cards(), [])
        self.tcgdex(theirs("moss9", ("1", "2", "3", "5"), set_name="石子", names={n: name_of("MOSS1C", n) for n in "1235"}))
        self.assertEqual(self.cards(), [])
        self.collected.about(MOSS1C={"tcgdex": "moss9"})
        self.assertEqual(self.cards(answer=True), [])
        live = sorted((c for c in self.server.cards.values() if c.get("set") == MOSS and not c.get("removed")), key=lambda c: c["position"])
        self.assertEqual([c["id"].split("/")[1] for c in live], ["MOSS1C-001", "MOSS1C-002", "moss9-3", "moss9-5"])

    def test_letters_with_another_name_that_tcgdex_loses(self):
        self.first(numbers=("001", "FIR"), names={"FIR": "水"})
        self.server.cards[MOSS + "-FIR"].pop("versions", None)  # else there is a question about those
        self.fill("001")
        self.collected.card("FIR", name="火", shade=5)
        self.collected.card("FIR-1", name="风", shade=6)
        self.cards()
        self.tcgdex(theirs(numbers=("001",)))
        self.cards(answer=False)
        self.assertEqual(self.server.cards[MOSS + "-FIR"]["name"], "水")
        self.assertIn("remove 1 cards", self.asked[0])

    def test_a_number_written_otherwise_with_another_name(self):
        self.first(names={"003": "石子"})
        self.fill("001", "002")
        self.collected.card("3")
        self.assertEqual(self.cards(), [])
        self.tcgdex(theirs(numbers=NUMBERS[:2]))
        self.cards(answer=False)
        self.tcgdex(theirs(names={"003": "石子"}))
        self.assertEqual(self.cards(answer=True), [])
        self.assertEqual((self.asked, self.ids(), self.server.cards[MOSS + "-003"]["name"]), ([], [f"{MOSS}-{n}" for n in NUMBERS], "石子"))

    def test_new_cards_come_although_a_file_is_broken(self):
        self.first()
        self.fill(*NUMBERS, "004")
        set_ = theirs()
        set_["cards"]["001"] = "const card: Card = {name: makeName()}\nexport default card\n"
        self.tcgdex(set_)
        self.assertEqual(len(self.cards()), 1)
        self.assertIn(MOSS + "-004", self.ids())

    def test_places_while_nobody_has_answered(self):
        self.first()
        self.fill("003", "006")
        self.assertEqual(self.cards(), [])
        self.tcgdex()
        place = lambda: self.server.cards[MOSS + "-006"]["position"]
        self.cards(answer=False)
        self.assertEqual(place(), 4)
        self.forget()
        with mock.patch.dict(os.environ, {"KORTOPIA_COLLECTED": ""}):
            self.cards(answer=False)
        self.assertEqual(self.posts(), [])
        self.assertEqual(self.cards(answer=True), [])
        self.assertEqual((self.ids(), place()), ([MOSS + "-003", MOSS + "-006"], 2))
        self.assert_nothing_to_do()


class Sets(FolderImport):
    def test_one_set_under_two_codes(self):
        self.fill()
        self.imported()
        before = dict(self.server.cards)
        for n in (*NUMBERS, "004"):
            self.collected.card(n, "MOSS1X", name=name_of("MOSS1C", n))
        self.collected.card("004")
        problems = self.cards(answer=True)
        self.assertIn("one set under two codes", " ".join(problems))
        self.assertEqual(self.server.cards, before)
        self.assertEqual((self.asked, sorted(self.server.sets)), ([], [MOSS, "zh-cn/fill1"]))

    def test_a_set_that_tcgdex_lists_without_cards(self):
        self.fill()
        for set_name, expected in (("石子", (None, None, None)), ("苔石洞", ("2030-03-03", "苔", 50)), ("石子", ("2030-03-03", "苔", 50))):
            with self.subTest(set_name):
                self.tcgdex(theirs(numbers=(), set_name=set_name))
                self.assertEqual(self.cards(answer=True), [])
                line = self.server.sets[MOSS]
                self.assertEqual((line.get("releaseDate"), line.get("series"), line.get("official")), expected)
        self.tcgdex(theirs(numbers=()))
        self.collected.about(MOSS1C={"releaseDate": "2030-06-15", "series": "Moss", "official": 64})
        self.assertEqual(self.cards(), [])
        line = self.server.sets[MOSS]
        self.assertEqual((line["releaseDate"], line["series"], line["official"]), ("2030-06-15", "Moss", 64))
        # Where TCGdex is wrong, and nobody knows better.
        self.collected.about(MOSS1C={"releaseDate": None, "official": None})
        self.assertEqual(self.cards(), [])
        line = self.server.sets[MOSS]
        self.assertEqual((line.get("releaseDate"), line["series"], line.get("official")), (None, "苔", None))


class Numberless(FolderImport):
    def setUp(self):
        super().setUp()
        self.fill("001")
        self.collected.card("NaN3", name="露珠鸟", shade=1)
        self.imported()
        self.id, = (i for i in self.ids() if not i.endswith("-001"))

    def picture(self):
        return self.server.cards[self.id]["extra"]["collected"]["picture"]

    def test_another_number_with_the_same_picture(self):
        self.collected.remove("NaN3")
        self.collected.card("NaN5", name="露珠鸟", shade=1)
        self.assertEqual(self.cards(answer=True), [])
        self.assertEqual(self.asked, [])
        self.assertEqual(self.ids(), sorted([MOSS + "-001", self.id]))
        self.assertEqual((self.removed(), self.server.cards[self.id]["extra"]["collected"]["as"]), ([], "NaN5"))

    def test_the_same_number_with_another_picture(self):
        old = self.picture()
        self.collected.card("NaN3", name="露珠鸟", shade=2)
        problems = self.cards(answer=False)
        self.assertEqual(len(self.asked), 1)
        self.assertIn("another picture", " ".join(problems))
        self.assertEqual((self.posts(), self.picture()), ([], old))
        self.assertEqual(self.cards(answer=True), [])
        self.assertEqual(self.ids(), sorted([MOSS + "-001", self.id]))
        self.assertNotEqual(self.picture(), old)
        self.assertEqual(self.removed(), [])
        # The id is still made of the first picture, and only the server knows which the second one belongs to.
        self.collected.remove("NaN3")
        self.collected.card("NaN6", name="露珠鸟", shade=2)
        self.assertEqual(self.cards(), [])
        self.assertEqual((self.ids(), self.removed()), (sorted([MOSS + "-001", self.id]), []))


    def test_a_number_is_found_later(self):
        self.collected.remove("NaN3")
        self.collected.card("054", name="露珠鸟", shade=1)
        self.assertEqual(self.cards(answer=True), [])
        self.assertEqual((self.asked, self.ids(), self.server.cards[self.id]["number"]), ([], sorted([MOSS + "-001", self.id]), "054"))
        self.assert_nothing_to_do()

    def test_only_letters(self):
        self.collected.card("FIR", name="火", shade=5)
        self.collected.card("FIR-1", name="火", shade=6)
        self.imported()
        before = dict(self.server.cards)
        self.collected.card("FIR", name="石", shade=7, picture=png(300, 7)[:-20])
        self.assertEqual(len(self.cards(answer=True)), 2)  # the picture, and that the card is left out
        self.assertEqual((self.server.cards, self.asked), (before, []))

    def test_only_letters_under_an_id_that_was_removed(self):
        self.collected.card("FIR", name="火", shade=5)
        self.imported()
        self.collected.remove("FIR")
        self.assertEqual(self.cards(answer=True), [])
        self.assertEqual(self.removed(), [MOSS + "-FIR"])
        self.collected.card("FIR", name="石", shade=7)
        self.collected.card("FIR-1", name="火", shade=6)
        self.assertEqual(self.cards(), [])
        self.assertEqual((len(self.ids()), self.removed()), (4, [MOSS + "-FIR"]))


class Picturing(FolderImport):
    def setUp(self):
        super().setUp()
        sources = {"tcgdex": pictures.Source("tcgdex", self.web.url + "/tcgdex", 1, 0)}
        for patch in (mock.patch.object(pictures, "SOURCES", sources), mock.patch.object(pictures, "jpeg", converted)):
            patch.start()
            self.addCleanup(patch.stop)
        self.tcgdex(theirs(numbers=("001",)))
        self.listed()

    def listed(self, *numbers, has=True):
        """TCGdex's list of pictures, and unless `has` is False the pictures themselves."""
        self.web.paths["/tcgdex/index.json"] = (
            b'{"en": {"sv": {"svp": ["1"]}}, "ja": {"ko": {"koke1": ["1"]}}, "zh-cn": {"koke": {"MOSS1C": [%s]}}}'
            % ", ".join(f'"{n}"' for n in numbers).encode())
        for n in numbers if has else ():
            for size in ("high", "low"):
                self.web.paths[f"/tcgdex/zh-cn/koke/MOSS1C/{n}/{size}.webp"] = webp(size)

    def go_all(self):
        self.assertEqual(self.run_import(languages=("zh-cn",)), [])

    def go(self):
        self.assertEqual(self.run_import(languages=("zh-cn",)), [])
        return self.server.images[MOSS + "-001", "large"][0]

    def own(self):
        return converted((self.collected.path / "MOSS1C-001.png").read_bytes(), ".png")

    def test_a_larger_one_in_the_folder(self):
        self.collected.card("001", width=300)
        self.assertEqual(self.go(), self.own())
        self.collected.card("001", width=500)
        self.assertEqual(self.go(), self.own())

    def test_tcgdex_is_better_than_a_small_one(self):
        self.collected.card("001", width=300)
        self.assertEqual(self.go(), self.own())
        self.listed("001")
        self.assertEqual(self.go(), webp("high"))
        self.forget()
        self.assertEqual(self.go(), webp("high"))
        self.assertEqual(self.posts(), [])

    def test_a_large_one_is_better_than_tcgdex(self):
        self.collected.card("001", width=868)
        self.listed("001")
        self.assertEqual(self.go(), self.own())

    def test_the_picture_of_another_card(self):
        """The same id at TCGdex can be another card. Then its picture isn't ours."""
        self.collected.card("001", width=300)
        self.collected.card("002")
        self.go()
        self.listed("001")
        for names in ({"001": "石子", "002": "石子"}, {"001": "石子"}):
            self.tcgdex(theirs(numbers=("001", "002"), names=names))
            self.run_import(languages=("zh-cn",))
            self.assertEqual(self.server.images[MOSS + "-001", "large"][0], self.own())

    def test_the_picture_of_another_card_under_an_id_that_only_we_have(self):
        """TCGdex had the set as moss9, and gets another one with the folder's code."""
        self.collected.about(MOSS1C={"tcgdex": "moss9"})
        for n in NUMBERS:
            self.collected.card(n)
        self.tcgdex(theirs("moss9", (*NUMBERS, "004")))
        self.go()
        self.listed("004")
        self.tcgdex(theirs(numbers=(*NUMBERS, "004"), names={"004": "石子"}))
        self.assertIn("would get the ids of other cards", " ".join(self.run_import(languages=("zh-cn",))))
        self.assertIn(MOSS + "-004", self.ids())
        self.assertNotIn((MOSS + "-004", "large"), self.server.images)

    def test_a_better_one_from_another_mac_stays(self):
        self.collected.card("002")
        self.go_all()
        better = b"\xff\xd8\xff from another Mac"
        self.server.images[MOSS + "-002", "large"] = (better, True)
        self.go_all()
        self.assertEqual(self.server.images[MOSS + "-002", "large"][0], better)

    def test_tcgdexs_stays_when_it_loses_the_set(self):
        self.collected.card("001", width=300)
        self.listed("001")
        self.assertEqual(self.go(), webp("high"))
        self.tcgdex()
        self.run_import(languages=("zh-cn",), answer=False)
        self.assertEqual(self.server.images[MOSS + "-001", "large"][0], webp("high"))

    def test_one_from_nobody_knows_where_stays(self):
        self.collected.card("001", width=300)
        self.go()
        unknown = b"\xff\xd8\xff from another Mac"
        self.server.images[MOSS + "-001", "large"] = (unknown, False)
        (self.folder / "pictures.json").unlink()
        shutil.rmtree(self.folder / "pictures")
        self.listed("001", has=False)  # TCGdex has it in its list, but doesn't give it today.
        self.assertEqual(self.go(), unknown)


if __name__ == "__main__":
    unittest.main()
