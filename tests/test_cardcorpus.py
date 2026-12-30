"""CardCorpus' bulk download, pretended on the pretend web: its files, its list of ids and the import that takes pictures from it.
The pictures are noise made here."""
import contextlib
import gzip
import hashlib
import importlib.util
import json
import shutil
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from kortopia_sync import cardcorpus, files, importer, pictures
from kortopia_sync.problem import Problem
from kortopia_sync.server import Server

from tests import pretend
from tests.repository import card, cards_set, series
from tests.test_pictures import PictureCase, converted, noise, webp

RESOLVE = f"{cardcorpus.DATASET}/resolve/{cardcorpus.REVISION}/"
TCGDEX = "/tcgdex/ja/koke/koke1/{}/{}.webp"
JUNK = b"a header of the file's own"


def avif(seed: str) -> bytes:
    return b"\0\0\0\x1cftypavif" + noise(seed)


def sha(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def sized(picture: bytes) -> bytes:
    """As a picture lies in a file of theirs."""
    return len(picture).to_bytes(4, "little") + picture


def delivered(seed: str) -> bytes:
    """What the server gets for the picture `avif(seed)`."""
    return converted(avif(seed), ".avif")


def hugging_face(web, name: str, data: bytes) -> None:
    """A file there. The address it is asked at sends on to another one, which gives the part that is asked for."""
    def part(handler):
        wanted = handler.headers.get("Range")
        if not wanted:
            return 200, {}, data
        first, last = map(int, wanted[len("bytes="):].split("-"))
        return 206, {}, data[first:last + 1]

    web.paths[RESOLVE + name] = lambda handler: (302, {"Location": f"{web.url}/blobs/{name}"}, b"")
    web.paths["/blobs/" + name] = part


class ImportingCase(PictureCase):
    """Japanese cards ja/koke1-<number>. TCGdex's list has a few others, so that it doesn't look broken when it loses one."""

    def setUp(self):
        super().setUp()
        pictures.SOURCES[cardcorpus.NAME] = pictures.Source(cardcorpus.NAME, self.web.url, 4, 0)

    def japanese(self, *numbers):
        value = {n: card({"ja": f"ペブリット{n}"}) for n in numbers}
        self.source([series("Koke", [cards_set("Koke", "koke1", value, name={"ja": "コケ"})], asian=True, name={"ja": "コケ"})])
        self.tcgdex_lists()

    def tcgdex_lists(self, *numbers):
        self.web.paths["/tcgdex/index.json"] = json.dumps({"en": {"sv": {"svp": [str(n) for n in range(30)]}},
                                                           "ja": {"koke": {"koke1": ["900", *numbers]}}}).encode()

    def tcgdex_gives(self, number, seed="tcgdex"):
        for size in ("high", "low"):
            self.web.paths[TCGDEX.format(number, size)] = webp(f"{seed} {size} {number}")

    def corpus_has(self, cards: dict):
        """card -> (seed, width), or (seed, width) of a picture as the list says. Writes the list, and the one file it points into."""
        self.listed = cards
        blob, ours, places = b"", {}, {}
        for id_, (seed, width) in cards.items():
            picture = avif(seed)
            ours[id_] = [width, sha(picture)]
            places[sha(picture)] = ["data/a.parquet", len(blob), len(JUNK) + 4 + len(picture), len(picture)]
            blob += JUNK + sized(picture)
        self.blob = blob
        hugging_face(self.web, "data/a.parquet", blob)
        files.write_json(self.folder / "cardcorpus.json.gz", {"revision": cardcorpus.REVISION, "cards": ours, "places": places})

    def go(self, *options):
        return self.run_import(*options, languages=("ja",))

    def has(self, number, size="large"):
        found = self.server.images.get((f"ja/koke1-{number}", size))
        return found and found[0]

    def parts(self):
        """The pieces of the download that were asked for."""
        return [r[2]["Range"] for r in self.web.requests if r[1].startswith("/blobs/")]

    def requested(self):
        return [r[1] for r in self.web.requests if r[1].startswith(("/tcgdex/ja", "/datasets", "/blobs"))]

    def put(self, number, large, small=None):
        """On the server, as from somewhere else. Without `small` the server made it."""
        self.server.images[f"ja/koke1-{number}", "large"] = (large, False)
        self.server.images[f"ja/koke1-{number}", "small"] = (small or b"small of " + large, small is None)

    def lose(self, what):
        if what == "folder":
            shutil.rmtree(self.folder)
        elif what == "pictures":
            shutil.rmtree(self.folder / "pictures", ignore_errors=True)
        elif what == "list":
            (self.folder / "cardcorpus.json.gz").unlink()


class Importing(ImportingCase):
    def test_only_where_tcgdex_has_none_and_then_nothing(self):
        self.japanese("1", "2")
        english = series("Sv", [cards_set("Gifts", "svp", {"001": card("Pebblit")})])
        value = {n: card({"ja": f"ペブリット{n}"}) for n in ("1", "2")}
        self.source([english, series("Koke", [cards_set("Koke", "koke1", value, name={"ja": "コケ"})], asian=True, name={"ja": "コケ"})])
        self.tcgdex_lists("2")
        self.tcgdex_gives("2")
        self.corpus_has({"ja/koke1-1": ("one", 500), "ja/koke1-2": ("two", 500)})
        self.assertEqual(self.run_import(languages=("ja", "en")), [])
        self.assertEqual(self.has("1"), delivered("one"))
        self.assertEqual((self.has("2"), self.has("2", "small")), (webp("tcgdex high 2"), webp("tcgdex low 2")))
        self.assertIsNone(self.large("001"))
        self.assertEqual(len(self.parts()), 1)
        self.again()
        self.assertEqual(self.run_import(languages=("ja", "en")), [])
        self.assertEqual((self.requested(), self.posts()), ([], []))

    def test_too_narrow_and_left_out(self):
        self.japanese("1", "2", "3")
        self.corpus_has({"ja/koke1-1": ("one", cardcorpus.NARROWEST - 1), "ja/koke1-2": ("two", cardcorpus.NARROWEST), "ja/koke1-3": ("three", 500)})
        with mock.patch.object(cardcorpus, "LEFT_OUT", {"ja/koke1-3"}):
            self.assertEqual(self.go(), [])
        self.assertEqual((self.has("1"), self.has("2"), self.has("3")), (None, delivered("two"), None))


class BetterLater(ImportingCase):
    def setUp(self):
        super().setUp()
        self.japanese("1")
        self.corpus_has({"ja/koke1-1": ("one", 300)})
        self.assertEqual(self.go(), [])
        self.assertEqual(self.has("1"), delivered("one"))

    def tcgdex_gets_it(self, *options):
        self.tcgdex_lists("1")
        self.tcgdex_gives("1")
        self.again()
        self.assertEqual(self.go(*options), [])
        self.assertEqual((self.has("1"), self.has("1", "small")), (webp("tcgdex high 1"), webp("tcgdex low 1")))

    def test_replaced(self):
        self.tcgdex_gets_it()

    def test_replaced_without_the_list(self):
        self.lose("list")
        self.tcgdex_gets_it()

    def test_replaced_without_the_folder(self):
        self.lose("folder")
        self.tcgdex_gets_it()

    def test_replaced_without_the_pictures_that_were_kept(self):
        self.lose("pictures")
        self.tcgdex_gets_it()

    def test_replaced_after_a_404(self):
        self.tcgdex_lists("1")
        self.assertEqual(self.go(), [])
        self.assertEqual(self.has("1"), delivered("one"))
        self.tcgdex_gives("1")
        self.a_month_passes()
        self.tcgdex_gets_it()

    def test_only_the_large_one_when_the_server_made_the_small_one(self):
        self.corpus_has({"ja/koke1-1": ("a newer one", 300)})
        self.again()
        self.assertEqual(self.go(), [])
        self.assertEqual(self.image_posts(), [[("large", "ja/koke1-1")]])
        self.assertEqual(self.has("1"), delivered("a newer one"))


class NeverTheOtherWay(ImportingCase):
    def setUp(self):
        super().setUp()
        self.japanese("1")
        self.tcgdex_lists("1")
        self.tcgdex_gives("1")
        self.corpus_has({"ja/koke1-1": ("one", 500)})
        self.assertEqual(self.go(), [])
        self.there = dict(self.server.images)
        self.assertEqual(self.has("1"), webp("tcgdex high 1"))
        self.kept = self.folder.with_name("as it was")
        shutil.copytree(self.folder, self.kept)

    def stays(self, lost, options, problems=False):
        shutil.rmtree(self.folder)
        shutil.copytree(self.kept, self.folder)
        self.lose(lost)
        if lost == "folder":
            self.corpus_has(self.listed)  # made again, as it would be
        self.again()
        found = self.go(*options)
        if not problems:
            self.assertEqual(found, [])
        self.assertEqual((self.server.images, self.image_posts(), self.parts()), (self.there, [], []))

    def test_tcgdex_no_longer_lists_it(self):
        self.tcgdex_lists()
        for lost in (None, "pictures", "folder"):
            for options in ((), ("--again",)):
                with self.subTest(lost=lost, options=options):
                    self.stays(lost, options)

    def test_tcgdex_answers_strangely(self):
        for name, answer in (("404", (404, {}, b"")), ("HTML", b"<!DOCTYPE html>" + b"<p>Sorry</p>" * 200),
                             ("403", (403, {}, b"")), ("503", (503, {"Retry-After": "3600"}, b""))):
            self.web.paths[TCGDEX.format("1", "high")] = self.web.paths[TCGDEX.format("1", "low")] = answer
            for options in ((), ("--again",)):
                with self.subTest(answer=name, options=options):
                    self.stays("pictures", options, problems=True)

    def test_tcgdex_has_no_list_at_all(self):
        del self.web.paths["/tcgdex/index.json"]
        for lost in (None, "pictures", "folder"):
            with self.subTest(lost=lost):
                self.stays(lost, ("--again",), problems=True)

    def test_a_picture_that_nobody_knows_the_origin_of(self):
        self.tcgdex_lists()
        shutil.rmtree(self.kept / "pictures")  # or TCGdex's own would rightly take its place
        self.put("1", webp("from somewhere"))
        self.there = dict(self.server.images)
        for lost in (None, "pictures", "folder"):
            for options in ((), ("--again",)):
                with self.subTest(lost=lost, options=options):
                    self.stays(lost, options)


class WrongAtTcgdex(ImportingCase):
    def setUp(self):
        super().setUp()
        self.japanese("1")
        self.tcgdex_lists("1")
        self.tcgdex_gives("1", "wrong")

    @contextlib.contextmanager
    def known_to_be_wrong(self):
        with mock.patch.object(pictures, "WRONG_AT_TCGDEX", {"ja/koke1-1"}):
            yield

    def from_an_earlier_run(self):
        self.assertEqual(self.go(), [])
        self.assertEqual(self.has("1"), webp("wrong high 1"))
        self.corpus_has({"ja/koke1-1": ("one", 500)})
        self.again()

    def both_replaced(self):
        self.assertEqual(self.go(), [])
        self.assertEqual((self.has("1"), self.has("1", "small")), (delivered("one"), converted(delivered("one"), ".jpg", pictures.SMALL)))

    def test_replaced(self):
        self.from_an_earlier_run()
        with self.known_to_be_wrong():
            self.both_replaced()

    def test_replaced_when_the_folder_was_lost(self):
        self.from_an_earlier_run()
        self.lose("folder")
        self.corpus_has(self.listed)
        with self.known_to_be_wrong():
            self.both_replaced()
            self.assertEqual([r for r in self.requested() if r.startswith("/tcgdex")], [TCGDEX.format("1", "high")])
            self.again()
            self.assertEqual(self.go(), [])
            self.assertEqual((self.requested(), self.posts()), ([], []))

    def test_something_else_is_not_replaced(self):
        self.corpus_has({"ja/koke1-1": ("one", 500)})
        self.assertEqual(self.go("--only", "cards"), [])
        self.put("1", webp("from somewhere"))
        there = dict(self.server.images)
        with self.known_to_be_wrong():
            for options in ((), ("--again",)):
                self.assertEqual(self.go(*options), [])
        self.assertEqual(self.server.images, there)

    def test_no_picture_rather_than_the_wrong_one(self):
        with self.known_to_be_wrong():
            self.assertEqual(self.go(), [])
        self.assertIsNone(self.has("1"))

    def right_again(self, runs_in_between):
        self.from_an_earlier_run()
        with self.known_to_be_wrong():
            self.both_replaced()
            for _ in range(runs_in_between):
                self.assertEqual(self.go(), [])
        self.tcgdex_gives("1", "right")
        self.again()
        self.assertEqual(self.go(), [])
        self.assertEqual((self.has("1"), self.has("1", "small")), (webp("right high 1"), webp("right low 1")))

    def test_the_wrong_ones_that_were_kept_do_not_come_back(self):
        self.right_again(0)

    def test_nor_after_a_run_in_between(self):
        self.right_again(1)

    def test_nor_when_one_was_fetched_only_to_recognise_it(self):
        self.corpus_has({"ja/koke1-1": ("one", 500)})
        with self.known_to_be_wrong():
            self.assertEqual(self.go(), [])
            self.lose("folder")
            self.corpus_has(self.listed)
            self.assertEqual(self.go(), [])
            self.assertEqual(self.has("1"), delivered("one"))
        self.tcgdex_gives("1", "right")
        self.again()
        self.assertEqual(self.go(), [])
        self.assertEqual((self.has("1"), self.has("1", "small")), (webp("right high 1"), webp("right low 1")))

    def right_after_the_list(self):
        self.tcgdex_gives("1", "right")
        self.assertEqual(self.go(), [])
        self.assertEqual((self.has("1"), self.has("1", "small")), (webp("right high 1"), webp("right low 1")))

    def test_nor_when_the_server_was_emptied(self):
        self.from_an_earlier_run()
        self.server.images.clear()
        with self.known_to_be_wrong():
            self.assertEqual(self.go(), [])
            self.assertEqual(self.has("1"), delivered("one"))
        self.right_after_the_list()

    def test_wrong_ones_that_could_not_be_replaced_give_way_later(self):
        self.from_an_earlier_run()
        self.lose("list")
        with self.known_to_be_wrong():
            self.assertEqual(self.go(), [])
            self.assertEqual(self.has("1"), webp("wrong high 1"))
        self.right_after_the_list()

    def test_one_that_was_right_after_all_stays(self):
        self.from_an_earlier_run()
        self.lose("list")
        with self.known_to_be_wrong():
            self.assertEqual(self.go(), [])  # written down as wrong, but there is nothing to replace it with
        self.corpus_has(self.listed)
        there = dict(self.server.images)
        for lists in ((), ("1",)):  # TCGdex's list lacks it, or has it and the picture is away
            self.tcgdex_lists(*lists)
            self.web.paths[TCGDEX.format("1", "high")] = (404, {}, b"")
            for options in ((), ("--again",)):
                with self.subTest(lists=lists, options=options):
                    self.assertEqual(self.go(*options), [])
                    self.assertEqual(self.server.images, there)

    def test_the_kept_one_is_the_wrong_one_and_not_what_tcgdex_has_now(self):
        self.from_an_earlier_run()
        (self.folder / "pictures.json").unlink()
        self.tcgdex_gives("1", "right")
        with self.known_to_be_wrong():
            self.both_replaced()
        self.right_after_the_list()

    def test_what_is_not_the_wrong_one_is_only_looked_at_once(self):
        self.corpus_has({"ja/koke1-1": ("one", 500)})
        self.assertEqual(self.go("--only", "cards"), [])
        self.put("1", webp("from somewhere"))
        with self.known_to_be_wrong():
            self.assertEqual(self.go(), [])
            self.again()
            self.assertEqual(self.go(), [])
        self.assertEqual([r for r in self.requested() if r != "/tcgdex/index.json"], [])

    def test_a_dry_run_removes_and_fetches_nothing(self):
        self.from_an_earlier_run()
        kept = {p: p.read_bytes() for p in self.folder.rglob("*") if p.is_file()}
        with self.known_to_be_wrong():
            self.assertEqual(self.go("--dry-run"), [])
        self.assertEqual({p: p.read_bytes() for p in self.folder.rglob("*") if p.is_file()}, kept)
        self.assertEqual([r for r in self.requested() if r != "/tcgdex/index.json"], [])


class Downloading(ImportingCase):
    def setUp(self):
        super().setUp()
        self.japanese("1", "2")
        self.tcgdex_lists("2")
        self.tcgdex_gives("2")
        self.corpus_has({"ja/koke1-1": ("one", 500)})
        self.part = self.web.paths["/blobs/data/a.parquet"]

    def test_an_address_that_ran_out(self):
        answers = [(403, {}, b"")]
        self.web.paths["/blobs/data/a.parquet"] = lambda handler: answers.pop() if answers else self.part(handler)
        self.assertEqual(self.go(), [])
        self.assertEqual(self.has("1"), delivered("one"))
        self.assertEqual(len([r for r in self.requested() if r.startswith(cardcorpus.DATASET)]), 2)

    def test_hugging_face_is_only_waited_for_once(self):
        self.japanese("1", "2", "3", "4")
        self.tcgdex_lists("2")
        self.corpus_has({f"ja/koke1-{n}": (f"seed {n}", 500) for n in "134"})
        for path in [p for p in self.web.paths if p.startswith("/datasets")]:
            self.web.paths[path] = (503, {"Retry-After": "3600"}, b"")
        self.assertIn("left alone", " ".join(self.go()))
        self.assertEqual(self.has("2"), webp("tcgdex high 2"))
        self.assertEqual(len([r for r in self.requested() if r.startswith("/datasets")]), 1)

    def test_a_download_that_is_not_right(self):
        def one_byte_off(handler):
            status, headers, body = self.part(handler)
            return status, headers, body[:-1] + bytes([body[-1] ^ 1])

        for name, answer in (("another picture", one_byte_off),
                             ("the whole file", (200, {}, self.blob)), ("not there", (404, {}, b""))):
            with self.subTest(name):
                self.web.paths["/blobs/data/a.parquet"] = answer
                self.assertIn("CardCorpus' download", " ".join(self.go()))
                self.assertIsNone(self.has("1"))
                self.assertEqual(self.has("2"), webp("tcgdex high 2"))
        self.web.paths["/blobs/data/a.parquet"] = self.part
        self.assertEqual(self.go(), [])  # nothing was taken for missing
        self.assertEqual(self.has("1"), delivered("one"))

    def test_stopped_in_the_middle(self):
        numbers = [str(n) for n in range(1, 6)]
        self.japanese(*numbers)
        self.corpus_has({f"ja/koke1-{n}": (n, 500) for n in numbers})
        send, calls = Server.deliver_images, []

        def stopping(server, sent):
            calls.append(sent)
            if len(calls) == 2:
                raise KeyboardInterrupt
            return send(server, sent)

        with mock.patch.object(importer, "PICTURES_AT_A_TIME", 2):
            with mock.patch.object(Server, "deliver_images", stopping), self.assertRaises(KeyboardInterrupt):
                self.go()
            self.assertEqual(len(self.parts()), 4)
            self.assertEqual(self.go(), [])
        self.assertEqual([self.has(n) for n in numbers], [delivered(n) for n in numbers])
        self.assertEqual(len(set(self.parts())), 5)
        self.assertEqual(len(self.parts()), 5)


class Table:
    """Instead of pyarrow. The list of all cards is JSON here, and `files_` has the groups of each file of pictures."""
    files_: dict = {}

    def __init__(self, file):
        self.file = file

    def rows(self, columns):
        return [{name: row[name] for name in columns} for row in json.loads(self.file.getvalue())]

    def groups(self, name):
        return iter(self.files_[name])


class MakingCase(unittest.TestCase):
    """`there` is card -> the picture that CardCorpus has of it, as a seed."""

    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.folder = Path(temporary.name)
        self.web = pretend.PretendWeb()
        self.addCleanup(self.web.close)
        for patch in (mock.patch.object(cardcorpus, "HUGGING_FACE", self.web.url), mock.patch.object(cardcorpus, "GITHUB", self.web.url),
                      mock.patch.object(cardcorpus, "PAUSE", 0), mock.patch.object(cardcorpus, "_library", lambda: Table)):
            patch.start()
            self.addCleanup(patch.stop)
        self.lines, self.said = [], []

    def ours(self, id_, category="Pokemon"):
        self.lines.append({"id": id_, "category": category})

    def theirs(self, there: dict, rows=None):
        """The list of ids, the list of all cards, and one file with the pictures, each stored once."""
        ids = {language: {} for language in cardcorpus.LANGUAGES}
        for id_ in there:
            language, own = id_.split("/")
            ids[language][own] = {"set": "set", "id": id_}
        self.web.paths[cardcorpus.IDS.format(cardcorpus.IDS_REVISION)] = json.dumps({"cards": ids}).encode()
        if rows is None:
            rows = [{"side": "front", "set_id": "set", "card_id": id_, "picture_id": "p " + id_} for id_ in there]
        hugging_face(self.web, "metadata.parquet", json.dumps(rows).encode())
        blob, stored, group = b"PAR1", set(), []
        start = len(blob)
        for row in (r for r in rows if r["side"] == "front"):
            seed = there[row["card_id"]] if "seed" not in row else row["seed"]
            picture = avif(seed)
            group.append({"picture_id": row["picture_id"], "width": 500, "bytes": len(picture), "sha256": sha(picture)})
            if seed not in stored:
                stored.add(seed)
                blob += JUNK + sized(picture)
        self.group = cardcorpus.Group("data/a.parquet", start, len(blob) - start, group)
        Table.files_ = {"data/a.parquet": [self.group]}
        hugging_face(self.web, "data/a.parquet", blob)
        tree = [{"path": "data/a.parquet", "size": len(blob)}, {"path": "data/README.md", "size": 1}]
        self.web.paths[f"/api{cardcorpus.DATASET}/tree/{cardcorpus.REVISION}/data"] = json.dumps(tree).encode()

    def prepare(self):
        cardcorpus.prepare(self.folder, lambda: self.lines, say=self.said.append)
        return cardcorpus.read(self.folder)

    def refused(self, message):
        path = self.folder / "cardcorpus.json.gz"
        files.write_json(path, {"revision": "earlier", "cards": {}, "places": {}})
        before = path.read_bytes()
        with self.assertRaisesRegex(Problem, message):
            self.prepare()
        self.assertEqual(path.read_bytes(), before)


class Making(MakingCase):
    def test_the_first_front_and_where_it_is(self):
        there = {"ja/koke1-1": "one", "ja/koke1-2": "two", "zh-tw/koke1-1": "three", "zh-cn/koke1-1": "four",
                 "ja/XY-DAR": "dark", "ja/SM-DAR": "dark"}
        for id_ in there:
            self.ours(id_, "Energy" if id_.endswith("DAR") else "Pokemon")
        self.ours("en/moss1-1")
        rows = [{"side": "back", "set_id": "set", "card_id": "ja/koke1-1", "picture_id": "back"}]
        rows += [{"side": "front", "set_id": "set", "card_id": id_, "picture_id": "p " + id_} for id_ in there]
        rows += [{"side": "front", "set_id": "set", "card_id": "ja/koke1-1", "picture_id": "shiny", "seed": "shiny"}]
        self.theirs(there, rows)
        made = self.prepare()
        self.assertEqual(made.revision, cardcorpus.REVISION)
        self.assertEqual(made.cards, {id_: [500, sha(avif(seed))] for id_, seed in there.items()})
        self.assertEqual(set(made.places), {sha(avif(seed)) for seed in there.values()})  # not the unused one
        download = cardcorpus.Download(self.web.url, made.revision, made.places, 0, 1)
        self.addCleanup(download.stop)
        for id_, seed in there.items():
            self.assertEqual(download.ask(made.cards[id_][1]).data, avif(seed), id_)

    def two(self):
        """Ten cards, so that one of them is a tenth."""
        there = {f"ja/koke1-{n}": str(n) for n in range(10)}
        for id_ in there:
            self.ours(id_)
        return there

    def test_the_list_of_ids_can_not_be_read(self):
        self.theirs(self.two())
        path = cardcorpus.IDS.format(cardcorpus.IDS_REVISION)
        for name, answer in (("empty", b'{"cards": {}}'), ("nothing", b""), ("HTML", b"<html>No</html>"), ("404", (404, {}, b""))):
            with self.subTest(name):
                self.web.paths[path] = answer
                self.refused("list of TCGdex's ids can't be read")

    def test_too_few_of_a_language(self):
        there = self.two()
        del there["ja/koke1-0"]
        self.theirs(there)
        self.assertEqual(len(self.prepare().cards), 9)  # 90 %
        del there["ja/koke1-1"]
        self.theirs(there)
        self.refused("only has pictures of 8 of 10 ja cards")

    def test_one_picture_of_theirs_for_two_cards(self):
        there = self.two()
        self.theirs(there)
        ids = json.loads(self.web.paths[cardcorpus.IDS.format(cardcorpus.IDS_REVISION)])
        ids["cards"]["ja"]["koke1-1"] = ids["cards"]["ja"]["koke1-0"]
        self.web.paths[cardcorpus.IDS.format(cardcorpus.IDS_REVISION)] = json.dumps(ids).encode()
        self.refused("ja/koke1-0 and ja/koke1-1")

    def test_one_picture_of_theirs_also_for_two_energies(self):
        self.ours("ja/XY-DAR", "Energy")
        self.ours("ja/SM-DAR", "Energy")
        self.theirs({"ja/XY-DAR": "dark", "ja/SM-DAR": "dark"})
        ids = {"cards": {"ja": dict.fromkeys(("XY-DAR", "SM-DAR"), {"set": "set", "id": "ja/XY-DAR"}), "zh-tw": {}, "zh-cn": {}}}
        self.web.paths[cardcorpus.IDS.format(cardcorpus.IDS_REVISION)] = json.dumps(ids).encode()
        self.refused("ja/XY-DAR and ja/SM-DAR")

    def test_the_same_picture_for_two_cards(self):
        for one, other, category in (("ja/XY-DAR", "ja/SM-DAR", "Pokemon"), ("ja/XY-001", "ja/SM-001", "Energy"),
                                     ("ja/XY-DAR", "ja/SM-FIR", "Energy")):
            with self.subTest(one=one, other=other, category=category):
                self.lines = []
                self.ours(one, category)
                self.ours(other, category)
                self.theirs({one: "same", other: "same"})
                self.refused(f"{one} and {other}")
        self.lines = []
        self.ours("ja/XY-DAR", "Energy")
        self.ours("ja/SM-DAR", "Pokemon")
        self.theirs({"ja/XY-DAR": "same", "ja/SM-DAR": "same"})
        self.refused("ja/XY-DAR and ja/SM-DAR")

    def test_a_picture_that_is_in_no_file(self):
        self.theirs(self.two())
        del self.group.rows[3]
        self.refused("lacks 1 pictures")

    def test_sizes_that_do_not_fit(self):
        self.theirs(self.two())
        for length in (self.group.length - 1000, self.group.length + 30_000):
            with self.subTest(length=length):
                Table.files_ = {"data/a.parquet": [self.group._replace(length=length)]}
                self.refused("stored in another way")


class Library(MakingCase):
    def test_without_it(self):
        mock.patch.stopall()  # for the real _library
        with mock.patch.dict(sys.modules, {"pyarrow": None, "pyarrow.parquet": None}), \
                mock.patch.object(cardcorpus, "HUGGING_FACE", self.web.url), mock.patch.object(cardcorpus, "GITHUB", self.web.url):
            self.refused("pip install")
        self.assertEqual(self.web.requests, [])

    @unittest.skipUnless(importlib.util.find_spec("pyarrow"), "needs pyarrow")
    def test_with_it(self):
        mock.patch.stopall()
        import pyarrow
        import pyarrow.parquet

        rows = [{"catalog": catalog, "side": "front", "set_id": "moss", "card_id": str(n), "picture_id": f"p{n}", "width": 500,
                 "bytes": len(avif(seed)), "sha256": sha(avif(seed)), "image": {"bytes": avif(seed), "path": f"{n}.avif"}}
                for n, (catalog, seed) in enumerate([("english", "a"), ("english", "b"), ("japanese", "c"), ("japanese", "d"),
                                                     ("japanese", "c"), ("zh-hant", "e"), ("zh-hant", "f"), ("zh-hant", "g")])]
        path = self.folder / "invented.parquet"
        pyarrow.parquet.write_table(pyarrow.Table.from_pylist(rows), path, compression="none", row_group_size=2)
        data = path.read_bytes()
        found = {}
        with open(path, "rb") as file:
            table = cardcorpus._library()(file)
            self.assertEqual(table.rows(["card_id"])[:2], [{"card_id": "0"}, {"card_id": "1"}])
            for group in table.groups("invented.parquet"):
                for picture, width, checksum, (_, start, length, size) in cardcorpus.locate(group):
                    part = data[start:start + length]
                    at = part.find(size.to_bytes(4, "little"))
                    while at >= 0 and sha(part[at + 4:at + 4 + size]) != checksum:
                        at = part.find(size.to_bytes(4, "little"), at + 1)
                    self.assertGreaterEqual(at, 0, picture)
                    found[picture] = (width, checksum)
        self.assertEqual(found, {r["picture_id"]: (500, r["sha256"]) for r in rows if r["catalog"] != "english"})


class Report(unittest.TestCase):
    def test_numbers_and_cards(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        folder = Path(temporary.name)
        listed = {"ja/koke1-1": [300, "c1"], "ja/koke1-2": [500, "c2"], "zh-tw/koke1-1": [cardcorpus.SMALL, "c3"],
                  "ja/koke1-3": [399, "another folder had it"]}
        files.write_json(folder / "cardcorpus.json.gz", {"revision": cardcorpus.REVISION, "cards": listed, "places": {}})
        files.write_json(folder / "pictures.json", {f"{cardcorpus.NAME} c{n}": sha(bytes([n])) for n in (1, 2, 3)})

        def lines(id_, large, derived=True):
            return [{"card": id_, "size": "large", "sha256": sha(large), "derived": False},
                    {"card": id_, "size": "small", "sha256": sha(b"small" + large), "derived": derived}]

        images = (lines("ja/koke1-1", b"\1") + lines("ja/koke1-2", b"\2") + lines("zh-tw/koke1-1", b"\3") + lines("ja/koke1-3", b"other")
                  + lines("ja/koke1-4", b"tcgdex", False) + lines("en/moss1-1", b"ptcg"))

        def report(which):
            said = []
            cardcorpus.report(folder, images, which, say=said.append)
            return said

        numbers = report(None)
        self.assertEqual(numbers[:3], ["ja: 3 cards have a picture from CardCorpus, 2 of them less than 400 pixels wide.",
                                       "zh-tw: 1 cards have a picture from CardCorpus, 0 of them less than 400 pixels wide.",
                                       "zh-cn: 0 cards have a picture from CardCorpus, 0 of them less than 400 pixels wide."])
        self.assertIn("1 of them weren't delivered from this folder", numbers[3])
        self.assertEqual(len(numbers), 4)
        self.assertEqual(report("small")[4:], ["ja/koke1-1 300", "ja/koke1-3 399"])
        self.assertEqual(report("all")[4:], ["ja/koke1-1 300", "ja/koke1-2 500", "ja/koke1-3 399", "zh-tw/koke1-1 400"])


if __name__ == "__main__":
    unittest.main()
