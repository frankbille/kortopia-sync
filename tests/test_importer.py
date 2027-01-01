import copy
import json
import os
import shutil
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from kortopia_sync import fingerprints, importer
from kortopia_sync.__main__ import arguments
from kortopia_sync.server import Server

from tests import pretend
from tests.repository import card, cards_set, pack, series

BROKEN = "const card: Card = {name: makeName()}\nexport default card\n"


def cards(count, name="Pebblit", start=1):
    return {str(n): card(f"{name} {n}", thirdParty={"cardmarket": 1000 * len(name) + n}) for n in range(start, start + count)}


def moss(count=3, **more):
    """A repository with one set, en/moss1. `more` is set id -> cards, for further sets."""
    sets = [cards_set("Moss Hollow", "moss1", cards(count), official=99)]
    sets += [cards_set(f"Set {id_}", id_, value, official=99) for id_, value in more.items()]
    return [series("Moss", sets)]


def japanese(count=3):
    value = {str(n): card({"ja": f"ペブリット{n}"}) for n in range(1, count + 1)}
    return series("Koke", [cards_set("Koke", "koke1", value, name={"ja": "コケ"})], asian=True, name={"ja": "コケ"})


class Picky(pretend.PretendServer):
    """Refuses the cards whose ids are in `refuse`, and as the real one saves nothing when that is more than a tenth of them.
    It names only the first `names` of them."""
    refuse = ()
    names = 100

    def _save(self, kind, query, lines):
        bad = [line for line in lines if kind == "cards" and line["id"] in self.refuse]
        if not bad:
            return super()._save(kind, query, lines)
        value = {"saved": len(bad) <= len(lines) * 0.1, "refusedCount": len(bad),
                 "refused": [{"id": line["id"], "code": "invalid", "detail": "No thanks"} for line in bad[:self.names]]}
        if value["saved"]:
            super()._save(kind, query, [line for line in lines if line not in bad])
        else:
            value["code"] = "too_many_refused"
        return 200 if value["saved"] else 422, {"Content-Type": "application/json"}, json.dumps(value).encode()


class ImportCase(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.folder = Path(temporary.name) / "kept"
        self.web = pretend.PretendWeb()
        self.server = Picky()
        self.addCleanup(self.web.close)
        self.addCleanup(self.server.close)
        patches = [mock.patch.dict(os.environ, {"KORTOPIA_CARDS_FILE": self.web.url + "/cards.tar.gz"}),
                   mock.patch.object(importer, "subprocess"),  # no caffeinate
                   # The app's cardtool is never fetched or built here. test_fingerprints.py has a pretend one.
                   mock.patch.object(fingerprints.Tool, "can_be_made", lambda tool: "this is a test")]
        for patch in patches:
            patch.start()
            self.addCleanup(patch.stop)
        self.said, self.asked = [], []

    def source(self, repository):
        self.web.paths["/cards.tar.gz"] = pack(repository)

    def run_import(self, *options, answer=None, languages=("en",), key=pretend.KEY):
        """`answer` None means that nobody is there to ask."""
        self.said.clear()
        self.asked.clear()
        args = arguments(["import", *options])
        chosen = args.languages.split(",") if args.languages else list(languages)

        def ask(question):
            self.asked.append(question)
            return answer

        run = importer.Import(self.folder, Server(self.server.url, key, patience=2), chosen, args, say=self.said.append)
        run.ask = None if answer is None else ask
        self.folder.mkdir(exist_ok=True) if "--dry-run" not in options else None
        return run.run()

    def cards(self, *options, **how):
        return self.run_import("--only", "cards", *options, **how)

    def posts(self):
        return [r for r in self.server.web.requests if r[0] == "POST"]

    def delivered(self, kind="cards"):
        return [line for k, _, lines in self.server.deliveries if k == kind for line in lines]

    def forget(self):
        self.server.deliveries.clear()
        self.server.web.requests.clear()

    def removed(self, kind="cards"):
        return sorted(i for i, line in getattr(self.server, kind).items() if line.get("removed"))


class Delivering(ImportCase):
    def test_first_import_and_then_nothing(self):
        self.source(moss(3, fern1=cards(2, "Fernling")))
        self.assertEqual(self.cards(), [])
        self.assertEqual(sorted(self.server.sets), ["en/fern1", "en/moss1"])
        self.assertEqual(len(self.server.cards), 5)
        self.assertEqual(self.server.cards["en/moss1-1"]["references"], [{"source": "cardmarket", "id": "7001", "version": "normal"}])
        self.forget()
        self.assertEqual(self.cards(), [])
        self.assertEqual(self.posts(), [])

    def test_only_a_changed_card_is_sent(self):
        repository = moss(3)
        self.source(repository)
        self.cards()
        self.forget()
        repository[0]["sets"][0]["cards"]["2"]["rarity"] = "Rare"
        self.source(repository)
        self.assertEqual(self.cards(), [])
        self.assertEqual([line["id"] for line in self.delivered()], ["en/moss1-2"])
        self.assertEqual(self.delivered("sets"), [])

    def test_dry_run_posts_and_writes_nothing(self):
        self.source(moss(3))
        self.assertEqual(self.run_import("--dry-run"), [])
        self.assertEqual(self.posts(), [])
        self.assertFalse(self.folder.exists() and list(self.folder.rglob("*")))
        self.assertIn("3 new cards", "\n".join(self.said))

    def test_dry_run_with_removals_asks_nothing_and_changes_nothing(self):
        self.source(moss(3))
        self.cards()
        before = sorted(p.name for p in self.folder.rglob("*"))
        self.forget()
        self.source(moss(2))
        self.assertEqual(self.cards("--dry-run", answer=True), [])
        self.assertEqual((self.posts(), self.asked), ([], []))
        self.assertEqual(sorted(p.name for p in self.folder.rglob("*")), before)
        self.assertIn("en/moss1-3", "\n".join(self.said))

    def test_one_set_only(self):
        self.source(moss(3, fern1=cards(3, "Fernling")))
        self.cards()
        self.forget()
        changed = moss(2, fern1=cards(2, "Fernleaf"))
        self.source(changed)
        self.assertEqual(self.cards("--set", "en/moss1", answer=True), [])
        self.assertEqual({line["id"] for line in self.delivered()}, {"en/moss1-3"})
        self.assertEqual({line["id"] for line in self.delivered("sets")} - {"en/moss1"}, set())
        self.assertEqual(self.removed(), ["en/moss1-3"])
        self.assertIn("1 cards and 0 sets", self.asked[0])

    def test_a_set_that_is_not_there(self):
        self.source(moss(3))
        with self.assertRaisesRegex(Exception, "no set en/none1"):
            self.cards("--set", "en/none1")
        self.assertEqual(self.posts(), [])

    def test_only_cards_or_only_pictures(self):
        self.source(moss(3))
        self.assertEqual(self.cards(), [])
        self.assertEqual({r[1].split("?")[0] for r in self.posts()}, {"/api/v1/ingest/sets", "/api/v1/ingest/cards"})
        self.assertNotIn("/api/v1/ingest/images", [r[1].split("?")[0] for r in self.server.web.requests])
        self.forget()
        from kortopia_sync import pictures
        self.web.paths["/index.json"] = b'{"en": {"sv": {"svp": ["900"]}}, "ja": {"ko": {"koke1": ["1"]}}}'
        with mock.patch.object(pictures, "SOURCES", {"tcgdex": pictures.Source("tcgdex", self.web.url, 1, 0)}):
            self.source(moss(4))
            self.assertEqual(self.run_import("--only", "pictures"), [])
        self.assertEqual(self.posts(), [])

    def test_refused_lines(self):
        self.source(moss(20))
        self.server.refuse = ("en/moss1-7",)
        problems = self.cards()
        self.assertEqual(len(problems), 1, problems)
        self.assertIn("didn't take 1 lines", problems[0])
        self.assertEqual(len(self.server.cards), 19)

    def test_wrong_key(self):
        self.source(moss(3))
        problems = self.cards(key="kpk_wrong")
        self.assertIn("doesn't know the key", " ".join(problems))
        self.assertEqual((self.server.sets, self.server.cards), ({}, {}))


class Removing(ImportCase):
    def setUp(self):
        super().setUp()
        self.source(moss(5))
        self.assertEqual(self.cards(), [])
        self.forget()

    def test_ask_yes(self):
        self.source(moss(4))
        self.assertEqual(self.cards(answer=True), [])
        self.assertEqual(len(self.asked), 1)
        self.assertEqual(self.removed(), ["en/moss1-5"])
        self.assertEqual([q.get("allowRemovals") for k, q, _ in self.server.deliveries if k == "cards"], ["1"])

    def test_ask_no(self):
        self.source(moss(4))
        self.assertEqual(self.cards(answer=False), [])
        self.assertEqual(len(self.asked), 1)
        self.assertEqual((self.removed(), self.posts()), ([], []))

    def test_nobody_to_ask(self):
        self.source(moss(4))
        problems = self.cards()
        self.assertIn("nobody is here to ask", " ".join(problems))
        self.assertEqual(self.removed(), [])

    def test_allow_removals_enough_and_too_few(self):
        self.source(moss(3))
        problems = self.cards("--allow-removals", "1", answer=True)
        self.assertIn("more than --allow-removals 1", " ".join(problems))
        self.assertEqual((self.removed(), self.asked), ([], []))
        self.assertEqual(self.cards("--allow-removals", "2"), [])
        self.assertEqual(self.removed(), ["en/moss1-4", "en/moss1-5"])

    def test_a_removed_card_that_comes_back(self):
        self.source(moss(4))
        self.cards(answer=True)
        self.forget()
        self.assertEqual(self.cards(), [])  # not removed a second time
        self.assertEqual(self.posts(), [])
        self.source(moss(5))
        self.assertEqual(self.cards(), [])
        self.assertEqual(self.removed(), [])
        self.assertEqual([line["id"] for line in self.delivered()], ["en/moss1-5"])

    def test_a_card_that_becomes_unreadable_stays(self):
        repository = moss(5)
        repository[0]["sets"][0]["cards"]["5"] = BROKEN
        self.source(repository)
        problems = self.cards(answer=True)
        self.assertIn("couldn't be read", " ".join(problems))
        self.assertEqual((self.removed(), self.asked, self.posts()), ([], [], []))

    def test_cards_that_lose_their_reference(self):
        repository = moss(5)
        del repository[0]["sets"][0]["cards"]["5"]["thirdParty"]
        repository[0]["sets"][0]["cards"]["5"]["rarity"] = "Rare"
        self.source(repository)
        problems = self.cards()
        self.assertIn("take versions or prices from 1 cards", " ".join(problems))
        self.assertEqual(self.posts(), [])
        self.assertEqual(self.cards(answer=False), [])
        self.assertEqual(self.posts(), [])
        self.assertEqual(self.cards(answer=True), [])
        self.assertNotIn("references", self.server.cards["en/moss1-5"])
        self.assertEqual(self.server.cards["en/moss1-5"]["rarity"], "Rare")


def two_versions(first=1, second=2, kinds=("normal", "holo")):
    """A card's variants, each with its product. None is no product."""
    return [{"type": kind, **({"thirdParty": {"cardmarket": number}} if number else {})} for kind, number in zip(kinds, (first, second))]


def versioned(count, **variants):
    """en/moss1, with these variants on every card, or on card `n5` alone."""
    value = {str(n): card(variants=variants.get(f"n{n}", variants.get("all", two_versions(10 * n, 10 * n + 1)))) for n in range(1, count + 1)}
    return [series("Moss", [cards_set("Moss Hollow", "moss1", value, official=99)])]


class LosingVersions(ImportCase):
    def start(self, count=3):
        self.source(versioned(count))
        self.assertEqual(self.cards(), [])
        self.before = copy.deepcopy(self.server.cards)
        self.forget()

    def check(self, repository, lost):
        """Card 1 loses something, card 2 only gets another rarity."""
        repository[0]["sets"][0]["cards"]["2"]["rarity"] = "Rare"
        self.source(repository)
        problems = self.cards()
        self.assertIn("take versions or prices from 1 cards", " ".join(problems))
        self.assertIn(lost, "\n".join(self.said))
        self.assertEqual([line["id"] for line in self.delivered()], ["en/moss1-2"])
        self.forget()
        self.assertEqual(self.cards(answer=False), [])
        self.assertEqual((len(self.asked), self.posts()), (1, []))
        self.assertEqual(self.server.cards["en/moss1-1"], self.before["en/moss1-1"])
        self.assertIn("more than --allow-removals 0", " ".join(self.cards("--allow-removals", "0")))
        self.assertEqual(self.posts(), [])
        self.assertEqual(self.cards("--allow-removals", "1"), [])
        self.assertEqual([line["id"] for line in self.delivered()], ["en/moss1-1"])

    def test_a_renamed_version(self):
        self.source(versioned(3, n1=two_versions(10, 11, ("normal", "reverse"))))
        self.cards()
        self.before = copy.deepcopy(self.server.cards)
        self.forget()
        renamed = two_versions(10, 11, ("normal", "reverse"))
        renamed[1]["foil"] = "mirror"
        self.check(versioned(3, n1=renamed), "en/moss1-1 reverse")
        self.assertEqual(self.server.cards["en/moss1-1"]["versions"], ["normal", "reverse-mirror"])

    def test_one_of_two_references_is_lost(self):
        self.start()
        self.check(versioned(3, n1=two_versions(10, None)), "en/moss1-1 holo")
        self.assertEqual(self.server.cards["en/moss1-1"]["versions"], ["normal", "holo"])
        self.assertEqual([r["version"] for r in self.server.cards["en/moss1-1"]["references"]], ["normal"])

    def test_another_product_or_a_new_version_is_no_loss(self):
        self.start()
        more = two_versions(20, 21) + [{"type": "reverse", "thirdParty": {"cardmarket": 22}}]
        self.source(versioned(3, n1=two_versions(10, 99), n2=more))
        self.assertEqual(self.cards(), [])
        self.assertEqual(sorted(line["id"] for line in self.delivered()), ["en/moss1-1", "en/moss1-2"])
        self.assertIn("99", [r["id"] for r in self.server.cards["en/moss1-1"]["references"]])

    def test_too_many_of_them(self):
        self.start(30)
        self.source(versioned(30, all=two_versions(1, None, ("normal", "reverse"))))
        problems = self.cards(answer=True)
        self.assertIn("--allow-removals 30", " ".join(problems))
        self.assertEqual((self.asked, self.posts()), ([], []))


def two_shops(count, tcgplayer=True, **more):
    """en/moss1 with a product at Cardmarket on every card, and one at TCGplayer. `more` is "n1" -> TCGplayer's for that card, or None."""
    value = {}
    for n in range(1, count + 1):
        number = more.get(f"n{n}", 600 + n if tcgplayer else None)
        value[str(n)] = card(thirdParty={"cardmarket": 500 + n, **({"tcgplayer": number} if number else {})})
    return [series("Moss", [cards_set("Moss Hollow", "moss1", value, official=99)])]


class TCGplayerProducts(ImportCase):
    def sources(self, card_):
        return [(r["source"], r["id"]) for r in self.server.cards[card_].get("references", [])]

    def test_new_ones_need_no_question_and_are_sent_once(self):
        self.source(two_shops(5, tcgplayer=False))
        self.assertEqual(self.cards(), [])
        self.forget()
        self.source(two_shops(5))
        self.assertEqual(self.cards(answer=False), [])
        self.assertEqual(self.asked, [])
        self.assertEqual(len(self.delivered()), 5)
        self.assertEqual(self.sources("en/moss1-1"), [("cardmarket", "501"), ("tcgplayer", "601")])
        self.forget()
        self.assertEqual(self.cards(answer=False), [])
        self.assertEqual((self.asked, self.posts()), ([], []))

    def test_losing_only_that_is_asked_about(self):
        self.source(two_shops(5))
        self.assertEqual(self.cards(), [])
        self.forget()
        self.source(two_shops(5, n1=None))
        self.assertIn("take versions or prices from 1 cards", " ".join(self.cards()))
        self.assertEqual(self.posts(), [])
        self.assertEqual(self.cards(answer=False), [])
        self.assertEqual((len(self.asked), self.posts()), (1, []))
        self.assertEqual(self.sources("en/moss1-1"), [("cardmarket", "501"), ("tcgplayer", "601")])
        self.assertEqual(self.cards(answer=True), [])
        self.assertEqual(self.sources("en/moss1-1"), [("cardmarket", "501")])

    def test_without_cardmarkets_list_a_japanese_card_keeps_its_products_there(self):
        def repository(**products):
            value = {"1": card({"ja": "ペブリット"}, thirdParty=products)}
            return moss(3) + [series("Koke", [cards_set("Koke", "koke1", value, name={"ja": "コケ"})], asian=True, name={"ja": "コケ"})]

        patch = mock.patch.dict(os.environ, {"KORTOPIA_PRODUCTS_FILE": self.web.url + "/products.json"})
        patch.start()
        self.addCleanup(patch.stop)
        self.web.paths["/products.json"] = pretend.product_list({10: {101: 901, 102: 901}})
        self.source(repository(cardmarket=101))
        self.assertEqual(self.cards(languages=("en", "ja")), [])
        self.assertEqual(self.sources("ja/koke1-1"), [("cardmarket", "101")])
        for kept in self.folder.glob("cardmarket-products*"):
            kept.unlink()
        del self.web.paths["/products.json"]
        self.source(repository(cardmarket=102, tcgplayer=600))
        problems = self.cards(languages=("en", "ja"), answer=False)
        self.assertEqual(len(problems), 1, problems)
        self.assertIn("Cardmarket's list of products", problems[0])
        self.assertEqual(self.asked, [])
        self.assertEqual(self.sources("ja/koke1-1"), [("cardmarket", "101"), ("tcgplayer", "600")])


class TooManyRefused(ImportCase):
    def setUp(self):
        super().setUp()
        self.source(moss(10))
        self.server.refuse = ("en/moss1-2", "en/moss1-3")

    def sizes(self):
        return [len(lines) for kind, _, lines in self.server.deliveries if kind == "cards"]

    def test_the_rest_is_delivered_again(self):
        problems = self.cards()
        self.assertEqual(len(problems), 1, problems)
        self.assertIn("didn't take 2 lines", problems[0])
        self.assertIn("en/moss1-3", problems[0])
        self.assertEqual(self.sizes(), [10, 8])
        self.assertEqual(len(self.server.cards), 8)

    def test_not_all_of_them_are_named(self):
        self.server.names = 1
        self.assertIn("saved nothing", " ".join(self.cards()))
        self.assertEqual((self.sizes(), self.server.cards), ([10], {}))

    def test_everything_is_refused(self):
        self.server.refuse = tuple(f"en/moss1-{n}" for n in range(1, 11))
        self.assertIn("saved nothing", " ".join(self.cards()))
        self.assertEqual((self.sizes(), self.server.cards), ([10], {}))


class RemovingMore(ImportCase):
    def test_a_set_with_its_cards(self):
        self.source(moss(12, fern1=cards(3, "Fernling")))
        self.cards()
        self.source(moss(12))
        self.assertIn("nobody", " ".join(self.cards()))
        self.assertEqual(self.cards(answer=True), [])
        self.assertIn("3 cards and 1 sets", self.asked[0])
        self.assertEqual((self.removed(), self.removed("sets")), (["en/fern1-1", "en/fern1-2", "en/fern1-3"], ["en/fern1"]))

    def test_a_set_whose_cards_all_become_unreadable_stays(self):
        """What can't be read isn't gone."""
        self.source(moss(12, fern1=cards(2, "Fernling")))
        self.cards()
        self.source(moss(12, fern1={"1": BROKEN, "2": BROKEN}))
        self.cards(answer=True)
        self.assertEqual((self.removed(), self.removed("sets")), ([], []))

    def test_more_than_a_tenth_is_refused_without_asking(self):
        self.source(moss(30))
        self.cards()
        self.forget()
        self.source(moss(5))
        problems = self.cards(answer=True)
        self.assertIn("--allow-removals 25", " ".join(problems))
        self.assertEqual((self.asked, self.removed()), ([], []))

    def test_empty_source(self):
        self.source(moss(5))
        self.cards()
        self.forget()
        for bad in (pack([]), b"", pack([series("Moss", [])])):
            self.web.paths["/cards.tar.gz"] = bad
            with self.assertRaisesRegex(Exception, "No cards were changed"):
                self.cards(answer=True)
        self.assertEqual(self.posts(), [])

    def test_half_a_source(self):
        self.source(moss(60))
        self.cards()
        self.forget()
        self.source(moss(30, fern1=cards(2, "Fernling")))
        problems = self.cards(answer=True)
        self.assertEqual(len(problems), 1, problems)
        self.assertEqual((self.asked, self.removed()), ([], []))
        self.assertEqual(sorted(line["id"] for line in self.delivered()), ["en/fern1-1", "en/fern1-2"])

    def test_other_languages_are_never_touched(self):
        self.source(moss(5) + [japanese(3)])
        self.assertEqual(self.cards(languages=["en", "ja"]), [])
        self.server.cards["zh-tw/own1-1"] = {"id": "zh-tw/own1-1", "set": "zh-tw/own1", "name": "小石"}
        self.server.sets["zh-tw/own1"] = {"id": "zh-tw/own1", "name": "蕨"}
        before = copy.deepcopy(self.server.cards), copy.deepcopy(self.server.sets)
        self.forget()
        changed = japanese(2)
        self.source(moss(5) + [changed])
        self.assertEqual(self.cards("--languages", "en", answer=True), [])
        self.assertEqual((self.posts(), self.asked), ([], []))
        self.assertEqual((self.server.cards, self.server.sets), before)


if __name__ == "__main__":
    unittest.main()
