import copy
import os
import shutil
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from kortopia_sync import importer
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
    """Refuses the cards whose ids are in `refuse`."""
    refuse = ()

    def _save(self, kind, query, lines):
        taken = [line for line in lines if not (kind == "cards" and line["id"] in self.refuse)]
        status, headers, body = super()._save(kind, query, taken)
        if len(taken) < len(lines):
            import json
            value = json.loads(body)
            value["refused"] = [{"id": line["id"], "code": "invalid", "detail": "No thanks"} for line in lines if line not in taken]
            value["refusedCount"] = len(value["refused"])
            body = json.dumps(value).encode()
            headers = {k: v for k, v in headers.items() if k != "Content-Length"}
        return status, headers, body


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
                   mock.patch.object(importer, "subprocess")]  # no caffeinate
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
        self.web.paths["/index.json"] = b'{"en": {}, "ja": {}}'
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
        self.assertIn("take the prices from 1 cards", " ".join(problems))
        self.assertEqual(self.posts(), [])
        self.assertEqual(self.cards(answer=False), [])
        self.assertEqual(self.posts(), [])
        self.assertEqual(self.cards(answer=True), [])
        self.assertNotIn("references", self.server.cards["en/moss1-5"])
        self.assertEqual(self.server.cards["en/moss1-5"]["rarity"], "Rare")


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
