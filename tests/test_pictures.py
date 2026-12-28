"""Pictures, from three pretend sources on one pretend web. The pictures are noise made here."""
import datetime
import functools
import hashlib
import json
import socket
import struct
import unittest
import zlib
from unittest import mock

from kortopia_sync import importer, pictures, web
from kortopia_sync.server import Server

from tests import test_importer as base
from tests.repository import card, cards_set, series

HIGH, LOW, PTCG = "/tcgdex/en/sv/svp/{}/high.webp", "/tcgdex/en/sv/svp/{}/low.webp", "/ptcg/svp/{}_hires.png"


def noise(seed: str, length: int = 1500) -> bytes:
    blocks = (hashlib.sha256(f"{seed} {n}".encode()).digest() for n in range(length // 32 + 1))
    return b"".join(blocks)[:length]


def webp(seed: str) -> bytes:
    """Only the beginning of one, which is all that is looked at."""
    return b"RIFF" + struct.pack("<I", 1504) + b"WEBP" + noise(seed)


def png(seed: str) -> bytes:
    def chunk(kind, data):
        return struct.pack(">I", len(data)) + kind + data + struct.pack(">I", zlib.crc32(kind + data))

    rows = b"".join(b"\0" + noise(f"{seed} {y}", 60) for y in range(20))
    return b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", 20, 20, 8, 2, 0, 0, 0)) + chunk(b"IDAT", zlib.compress(rows)) + chunk(b"IEND", b"")


def converted(picture: bytes, kind: str) -> bytes:
    return b"\xff\xd8\xff" + picture


class PictureCase(base.ImportCase):
    def setUp(self):
        super().setUp()
        sources = {name: pictures.Source(name, f"{self.web.url}/{prefix}", workers, 0)
                   for name, prefix, workers in (("tcgdex", "tcgdex", 4), ("pokemontcg", "ptcg", 2), ("cardcorpus", "corpus", 1))}
        self.corpus = {}
        start = pictures.Pictures.__init__
        case = self

        def init(this, *args, **kwargs):
            start(this, *args, **kwargs)
            this.corpus = case.corpus

        for patch in (mock.patch.object(pictures, "SOURCES", sources), mock.patch.object(pictures, "jpeg", converted),
                      mock.patch.object(pictures.Pictures, "__init__", init)):
            patch.start()
            self.addCleanup(patch.stop)

    def cards_are(self, *numbers, set_="svp"):
        self.numbers, self.set = numbers, set_
        self.source([series("Sv", [cards_set("Gifts", set_, {n: card(f"Pebblit {n}") for n in numbers})])])
        self.index(*numbers)

    def index(self, *numbers):
        self.web.paths["/tcgdex/index.json"] = json.dumps({"en": {"sv": {self.set: list(numbers)}}, "ja": {}}).encode()

    def tcgdex_has(self, *numbers):
        for n in numbers:
            self.web.paths[HIGH.format(n).replace("/svp/", f"/{self.set}/")] = webp("high " + n)
            self.web.paths[LOW.format(n).replace("/svp/", f"/{self.set}/")] = webp("low " + n)

    def ptcg_has(self, *numbers):
        for n in numbers:
            self.web.paths[PTCG.format(int(n))] = png("ptcg " + n)

    def go(self, *options):
        return self.run_import(*options)

    def fetched(self):
        """The pictures that were asked for."""
        return [r[1] for r in self.web.requests if r[1].startswith(("/tcgdex/en", "/ptcg", "/corpus"))]

    def image_posts(self):
        return [lines for kind, _, lines in self.server.deliveries if kind == "images"]

    def large(self, number, set_="svp"):
        found = self.server.images.get((f"en/{set_}-{number}", "large"))
        return found and found[0]

    def again(self):
        self.forget()
        self.web.requests.clear()

    def a_month_passes(self):
        path = self.folder / "pictures.json"
        old = (datetime.date.today() - datetime.timedelta(days=pictures.ASK_AGAIN_DAYS + 1)).isoformat()
        known = {name: old if len(value) == 10 else value for name, value in json.loads(path.read_bytes()).items()}
        path.write_text(json.dumps(known))


class Sources(PictureCase):
    def test_order_and_next_at_404(self):
        self.cards_are("001", "002", "003", "004")
        self.corpus = {f"svp-{n}": f"x{n}" for n in self.numbers}
        for n in self.numbers:
            self.web.paths[f"/corpus/s1/960/x{n}.avif"] = b"\0\0\0\x1cftypavif" + noise("corpus " + n)
        self.tcgdex_has("001")
        self.ptcg_has("001", "002")
        self.index("001", "002", "004")
        del self.web.paths["/corpus/s1/960/x004.avif"]
        self.assertEqual(self.go(), [])
        self.assertEqual(self.large("001"), webp("high 001"))
        self.assertEqual(self.server.images["en/svp-001", "small"], (webp("low 001"), False))
        self.assertEqual(self.large("002"), converted(png("ptcg 002"), ".png"))
        self.assertTrue(self.server.images["en/svp-002", "small"][1])  # made by the server
        self.assertTrue(self.large("003").startswith(b"\xff\xd8\xff"))
        self.assertIsNone(self.large("004"))
        self.assertNotIn(PTCG.format(1), self.fetched())
        self.assertNotIn("/corpus/s1/960/x002.avif", self.fetched())
        self.assertNotIn(HIGH.format("003"), self.fetched())  # not in the list

    def test_second_run_fetches_and_sends_nothing_and_404_is_remembered(self):
        self.cards_are("001", "002", "003")
        self.tcgdex_has("001")
        self.ptcg_has("002")
        self.assertEqual(self.go(), [])
        self.again()
        self.assertEqual(self.go(), [])
        self.assertEqual((self.fetched(), self.posts()), ([], []))
        self.a_month_passes()
        self.again()
        self.assertEqual(self.go(), [])
        self.assertIn(HIGH.format("002"), self.fetched())
        self.assertIn(HIGH.format("003"), self.fetched())
        self.assertNotIn(HIGH.format("001"), self.fetched())
        self.assertNotIn(PTCG.format(2), self.fetched())
        self.assertEqual(self.posts(), [])

    def test_a_better_source_wins_later(self):
        self.cards_are("001", "002")
        self.ptcg_has("001", "002")
        self.index("001")
        self.assertEqual(self.go(), [])
        self.tcgdex_has("001", "002")
        self.index("001", "002")  # 002 is new in the list, 001 had a 404
        self.again()
        self.assertEqual(self.go(), [])
        self.assertEqual(self.large("002"), webp("high 002"))
        self.assertEqual(self.large("001"), converted(png("ptcg 001"), ".png"))
        self.a_month_passes()
        self.assertEqual(self.go(), [])
        self.assertEqual(self.large("001"), webp("high 001"))
        self.assertEqual(self.server.images["en/svp-001", "small"][0], webp("low 001"))

    def test_index_missing_or_strange(self):
        self.cards_are("001")
        self.ptcg_has("001")
        for bad in (None, b"<html>Not here</html>", b'{"en": {}}', b"[1]", b'{"en": [], "ja": {}}', b""):
            with self.subTest(bad=bad):
                if bad is None:
                    del self.web.paths["/tcgdex/index.json"]
                else:
                    self.web.paths["/tcgdex/index.json"] = bad
                self.again()
                problems = self.go()
                self.assertIn("list of its pictures can't be read", " ".join(problems))
                self.assertEqual((self.fetched(), self.image_posts(), self.server.images), ([], [], {}))

    def refusing(self, status):
        self.cards_are("001", "002", "003")
        self.tcgdex_has("001", "002")
        self.ptcg_has("001", "002", "003")
        self.index("001", "002")
        for n in ("001", "002"):
            self.web.paths[HIGH.format(n)] = (status, {"Retry-After": "3600"}, b"")
        problems = self.go()
        self.assertIn("left alone", " ".join(problems))
        self.assertIsNone(self.large("001"))
        self.assertIsNone(self.large("002"))
        self.assertNotIn(PTCG.format(1), self.fetched())
        self.assertNotIn(PTCG.format(2), self.fetched())
        self.assertEqual(self.large("003"), converted(png("ptcg 003"), ".png"))
        self.tcgdex_has("001", "002")
        self.assertEqual(self.go(), [])  # nothing was taken for missing
        self.assertEqual(self.large("001"), webp("high 001"))

    def test_403(self):
        self.refusing(403)

    def test_429(self):
        self.refusing(429)

    def test_html_instead_of_a_picture(self):
        self.cards_are("001", "002")
        self.tcgdex_has("001")
        self.web.paths[HIGH.format("002")] = b"<!DOCTYPE html>" + b"<p>Sorry</p>" * 200
        problems = self.go()
        self.assertIn("weren't pictures", " ".join(problems))
        self.assertIsNone(self.large("002"))
        self.assertEqual(self.large("001"), webp("high 001"))
        self.assertFalse([p for p in (self.folder / "pictures").rglob("*") if p.is_file() and p.read_bytes().startswith(b"<")])

    def test_a_source_that_cannot_be_reached_does_not_lose_the_others(self):
        """What the others gave is sent, and the later cards are looked at."""
        closed = socket.socket()
        closed.bind(("127.0.0.1", 0))
        port = closed.getsockname()[1]
        closed.close()  # nobody listens there, so every connection is turned down
        pictures.SOURCES["pokemontcg"] = pictures.Source("pokemontcg", f"http://127.0.0.1:{port}", 1, 0)
        self.cards_are("001", "002", "003")
        self.tcgdex_has("001", "003")
        self.index("001", "003")
        with mock.patch.object(pictures, "Site", functools.partial(lambda address, **how: web.Site(address, **{**how, "patience": 0.1}))):
            problems = self.go()
        self.assertTrue(problems)
        self.assertEqual((self.large("001"), self.large("003")), (webp("high 001"), webp("high 003")))


class Kept(PictureCase):
    def setUp(self):
        super().setUp()
        self.cards_are("001", "002", "003", "004", "005")
        self.tcgdex_has(*self.numbers)

    def test_stopped_in_the_middle(self):
        send, calls = Server.deliver_images, []

        def stopping(server, files):
            calls.append(files)
            if len(calls) == 2:
                raise KeyboardInterrupt
            return send(server, files)

        with mock.patch.object(importer, "PICTURES_AT_A_TIME", 2):
            with mock.patch.object(Server, "deliver_images", stopping), self.assertRaises(KeyboardInterrupt):
                self.go()
            self.assertEqual(len(self.server.images), 4)
            self.assertEqual(self.go(), [])
        self.assertEqual(len(self.server.images), 10)
        self.assertEqual(sorted(self.fetched()), sorted(f.format(n) for n in self.numbers for f in (HIGH, LOW)))

    def test_lost_list_of_what_is_kept(self):
        self.go()
        (self.folder / "pictures.json").unlink()
        self.again()
        self.assertEqual(self.go(), [])
        self.assertEqual((self.fetched(), self.posts()), ([], []))

    def test_lost_folder(self):
        import shutil
        self.go()
        shutil.rmtree(self.folder)
        self.again()
        self.assertEqual(self.go(), [])
        self.assertEqual((self.fetched(), self.posts()), ([], []))
        self.assertEqual(self.go("--again"), [])
        self.assertEqual(len(self.fetched()), 10)
        self.assertEqual(self.posts(), [])  # they are the same

    def test_again_sends_what_is_different(self):
        import shutil
        self.go()
        shutil.rmtree(self.folder)
        self.web.paths[HIGH.format("003")] = webp("better")
        self.again()
        self.assertEqual(self.go("--again"), [])
        self.assertEqual(self.image_posts(), [[("large", "en/svp-003")]])


class Names(PictureCase):
    def test_ids_that_differ_only_in_case(self):
        self.cards_are("1a", "1A", set_="moss1")
        self.tcgdex_has("1a", "1A")
        self.assertEqual(self.go(), [])
        self.assertEqual((self.large("1a", "moss1"), self.large("1A", "moss1")), (webp("high 1a"), webp("high 1A")))
        files = [p for p in (self.folder / "pictures").rglob("*") if p.is_file()]
        self.assertEqual(len({str(p).lower() for p in files}), 4)

    def test_batches_under_200_files(self):
        numbers = [f"{n:03}" for n in range(1, 102)]
        self.cards_are(*numbers)
        self.tcgdex_has(*numbers)
        self.assertEqual(self.go(), [])
        sizes = [len(lines) for lines in self.image_posts()]
        self.assertEqual((sum(sizes), len(self.server.images)), (202, 202))
        self.assertGreater(len(sizes), 1)
        self.assertLessEqual(max(sizes), 200)


if __name__ == "__main__":
    unittest.main()
