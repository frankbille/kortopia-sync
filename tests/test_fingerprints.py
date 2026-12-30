"""Fingerprints, from a pretend cardtool: a small script that reads and writes what the app's one does. The pictures are noise made here."""
import fcntl
import hashlib
import os
import shutil
import subprocess
import sys
import tempfile
import types
import unittest
from pathlib import Path
from unittest import mock

from kortopia_sync import files, fingerprints, importer, pictures
from kortopia_sync.problem import Problem
from kortopia_sync.server import Server

from tests import test_pictures as base
from tests.repository import card, cards_set, series

METHOD = "vision2-crop1"
CONVERT = pictures.jpeg  # PictureCase replaces it
CAN_BE_MADE = fingerprints.Tool.can_be_made  # ImportCase replaces it, so that nothing is ever built

# As `cardtool index`. A row is the SHA-256 of what was in the picture, over and over, so that a test sees which picture it was made of.
CARDTOOL = """#!@PYTHON@
import fcntl, hashlib, json, os, struct, sys
from pathlib import Path

me = Path(__file__).parent
shared, out = Path(os.environ["KORTOPIA_SHARED"]), Path(os.environ["KORTOPIA_CARDDATA"])
fault = (me / "fault").read_text() if (me / "fault").exists() else ""
lock = open(shared / ".lock", "a")
try:
    fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
except OSError:
    print("waiting for another worktree to finish with the cards", flush=True)
    fcntl.flock(lock, fcntl.LOCK_EX)
made = []
def count():
    with open(me / "runs", "a") as f:
        f.write(json.dumps(made) + chr(10))
for catalog in sorted((out.parent / ".build/catalog").glob("*.json")):
    value = json.loads(catalog.read_text())
    for one in value["sets"]:
        path = out / value["language"] / (one["id"] + ".json")
        refs = [r for c in one["cards"] for r in c["refs"]]
        if path.exists() and [r for c in json.loads(path.read_text())["cards"] for r in c["refs"]] == refs:
            continue
        rows = []
        for ref in refs:
            picture = shared / "images" / (ref + ".high.webp")
            data = picture.read_bytes()
            if data.startswith(b"RIFF") and b"BROKEN" in data:
                count()
                sys.exit("CardDataError: " + str(picture) + ": cannot be read")
            rows.append(hashlib.sha256(data).digest() * 96)
            made.append(ref)
        path.parent.mkdir(parents=True, exist_ok=True)
        prints = struct.pack("<4I", 0x5452504B, 1, len(rows), 768) + b"".join(rows)
        path.with_suffix(".prints").write_bytes(prints[:-1] if fault == "short" else prints)
        path.write_text(json.dumps({"geometry": @CROP@, "visionRevision": 2, "cards": one["cards"]}))
        print("  " + one["id"])
count()
if fault == "crash":
    sys.exit("Something broke")
"""


def cardtool(crop: int = 1) -> str:
    return CARDTOOL.replace("@PYTHON@", sys.executable).replace("@CROP@", str(crop))


def install(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text)
    path.chmod(0o755)


def row(picture: bytes) -> bytes:
    return hashlib.sha256(picture).digest() * 96


def sha(picture: bytes) -> str:
    return hashlib.sha256(picture).hexdigest()


class FingerprintCase(base.PictureCase):
    def setUp(self):
        super().setUp()
        self.app = self.folder.parent / "app"
        self.app.mkdir()
        patch = mock.patch.dict(os.environ, {"KORTOPIA_SHARED": str(self.app)})
        patch.start()
        self.addCleanup(patch.stop)
        self.tool = fingerprints.Tool(self.folder, self.said.append)
        self.build()

    def build(self, crop: int = 1):
        install(self.tool.binary, cardtool(crop))
        (self.tool.here / "method").write_text(f"vision2-crop{crop}")

    def unbuild(self):
        self.tool.binary.unlink()

    def runs(self):
        """For every time the tool ran, how many pictures it made something of."""
        path = self.tool.here / "runs"
        return [line.count('"') // 2 for line in path.read_text().splitlines()] if path.exists() else []

    def printed(self, card_, method=METHOD):
        """The fingerprints the server has of a card."""
        return [data for _, data in self.server.fingerprints.get((method, card_), [])]

    def sent(self):
        return [line["card"] for line in self.delivered("fingerprints")]

    def pictures_are(self, en=("001", "002"), ja=(), zh=(), content=None):
        """A set per language, each card with a picture at TCGdex."""
        content = content or {}
        repository = [series("Sv", [cards_set("Gifts", "svp", {n: card(f"Pebblit {n}") for n in en})])]
        if ja or zh:
            numbers = sorted({*ja, *zh})
            names = {n: card({**({"ja": f"ペブリット{n}"} if n in ja else {}), **({"zh-tw": f"小石{n}"} if n in zh else {})}) for n in numbers}
            set_name = {"ja": "コケ", **({"zh-tw": "苔"} if zh else {})}
            repository.append(series("Koke", [cards_set("Koke", "koke1", names, name=set_name)], asian=True, name=set_name))
        self.source(repository)
        index = {"en": {"sv": {"svp": list(en)}}, "ja": {"koke": {"koke1": list(ja) or ["900"]}}, "zh-tw": {"koke": {"koke1": list(zh)}}}
        self.web.paths["/tcgdex/index.json"] = base.json.dumps(index).encode()
        for language, series_, set_, numbers in (("en", "sv", "svp", en), ("ja", "koke", "koke1", ja), ("zh-tw", "koke", "koke1", zh)):
            for n in numbers:
                self.picture(f"{language}/{series_}/{set_}/{n}", content.get(f"{language}/{set_}-{n}", base.webp(f"{language} {n}")))

    def picture(self, place: str, content: bytes):
        self.web.paths[f"/tcgdex/{place}/high.webp"] = content
        self.web.paths[f"/tcgdex/{place}/low.webp"] = base.webp("low " + place)

    def lists_asked(self):
        return [r[1].split("?")[0].rsplit("/", 1)[1] for r in self.server.web.requests if r[0] == "GET"]


class Making(FingerprintCase):
    def test_made_and_delivered_for_every_language(self):
        self.pictures_are(en=("001", "002"), ja=("1",), zh=("2",))
        self.assertEqual(self.run_import(languages=["en", "ja", "zh-tw"]), [])
        for card_, seed in (("en/svp-001", "en 001"), ("en/svp-002", "en 002"), ("ja/koke1-1", "ja 1"), ("zh-tw/koke1-2", "zh-tw 2")):
            self.assertEqual(self.server.fingerprints[METHOD, card_], [(sha(base.webp(seed)), row(base.webp(seed)))], card_)
        said = "\n".join(self.said)
        self.assertIn("Fingerprints, en: 0 cards have theirs, 2 to make, 0 can't be recognised", said)
        self.assertIn("so all are made", said)
        self.assertIn("Delivered 4 fingerprints of 4 cards", said)
        self.assertEqual(self.sent(), ["en/svp-001", "en/svp-002", "ja/koke1-1", "zh-tw/koke1-2"])
        self.assertFalse(self.tool.work.exists())
        self.assertTrue((self.app / ".lock").exists())  # we take turns with the app
        self.assertEqual(sorted(p.name for p in self.app.iterdir()), [".lock"])

    def test_a_run_without_news(self):
        self.pictures_are()
        self.assertEqual(self.run_import(), [])
        self.again()
        before = self.runs()
        self.assertEqual(self.run_import(), [])
        self.assertEqual((self.posts(), self.runs()), ([], before))
        asked = self.lists_asked()
        self.assertEqual((asked.count("images"), asked.count("fingerprints"), asked.count("cards")), (1, 1, 2))  # cards: as without them
        self.assertNotIn("so all are made", "\n".join(self.said))

    def test_only_new_and_changed_pictures(self):
        self.pictures_are(en=("001", "002"))
        self.assertEqual(self.run_import(), [])
        self.forget()
        self.pictures_are(en=("001", "002", "003"))
        self.assertEqual(self.run_import(), [])
        self.assertEqual((self.sent(), self.runs()[-1]), (["en/svp-003"], 1))
        self.forget()
        self.server.images["en/svp-001", "small"] = (base.webp("another small one"), False)
        self.assertEqual(self.run_import("--only", "fingerprints"), [])
        self.assertEqual(self.posts(), [])
        new = base.webp("a better one")
        self.server.images["en/svp-002", "large"] = (new, False)
        files.write(self.folder / "pictures" / "xx" / "new", new)
        known = files.read_json(self.folder / "pictures.json", {})
        with mock.patch.object(importer.Pictures, "file_of", lambda this, c: self.folder / "pictures/xx/new" if c == sha(new) else None):
            self.assertEqual(self.run_import("--only", "fingerprints"), [])
        self.assertEqual((self.sent(), self.printed("en/svp-002")), (["en/svp-002"], [row(new)]))
        self.assertEqual(files.read_json(self.folder / "pictures.json", {}), known)

    def test_new_pictures_are_asked_about_again(self):
        """What the pictures part fetched is out of date once it delivered something."""
        self.pictures_are()
        self.assertEqual(self.run_import(), [])
        self.assertEqual(self.lists_asked().count("images"), 2)
        self.assertEqual(len(self.server.fingerprints), 2)

    def test_stopped_between_groups(self):
        self.pictures_are(en=("001", "002", "003"))
        send, calls = Server.deliver_fingerprints, []

        def stopping(server, method, lines):
            calls.append(lines)
            if len(calls) == 2:
                raise KeyboardInterrupt
            return send(server, method, lines)

        with mock.patch.object(importer, "FINGERPRINTS_AT_A_TIME", 1):
            with mock.patch.object(Server, "deliver_fingerprints", stopping), self.assertRaises(KeyboardInterrupt):
                self.run_import()
            self.assertEqual([card_ for _, card_ in self.server.fingerprints], ["en/svp-001"])
            self.forget()
            self.assertEqual(self.run_import(), [])
        self.assertEqual(self.sent(), ["en/svp-002", "en/svp-003"])
        self.assertNotIn("so all are made", "\n".join(self.said))

    def test_another_way_of_making_them(self):
        self.pictures_are()
        self.assertEqual(self.run_import(), [])
        old = dict(self.server.fingerprints)
        self.server.methods.add("vision2-crop2")
        self.build(crop=2)
        self.forget()
        self.assertEqual(self.run_import(), [])
        self.assertEqual(self.sent(), ["en/svp-001", "en/svp-002"])
        self.assertEqual({k: v for k, v in self.server.fingerprints.items() if k[0] == METHOD}, old)
        self.assertEqual(len(self.server.fingerprints), 4)
        self.assertIn("no fingerprints made this way (vision2-crop2)", "\n".join(self.said))

    def test_a_server_that_does_not_know_the_way(self):
        self.pictures_are()
        self.server.methods.clear()
        problems = self.run_import()
        self.assertEqual(len(problems), 1, problems)
        self.assertIn("doesn't know fingerprints made the way vision2-crop1. Update the server first", problems[0])
        self.assertEqual((self.delivered("fingerprints"), self.runs()), ([], []))
        self.assertEqual(len(self.server.images), 4)

    def test_without_apples_tools(self):
        self.pictures_are()
        self.unbuild()
        self.assertEqual(self.run_import(), [])
        self.assertIn("were left out: this is a test. README.md says", "\n".join(self.said))
        self.assertEqual((len(self.server.cards), len(self.server.images)), (2, 4))
        self.assertNotIn("fingerprints", self.lists_asked())

    def test_dry_run(self):
        self.pictures_are()
        self.assertEqual(self.run_import("--only", "cards"), [])
        self.assertEqual(self.run_import("--only", "pictures"), [])
        self.forget()
        before = sorted(str(p) for p in self.folder.rglob("*"))
        self.assertEqual(self.run_import("--dry-run"), [])
        self.assertIn("2 to make", "\n".join(self.said))
        self.assertEqual((self.posts(), self.runs()), ([], []))
        self.assertEqual(sorted(str(p) for p in self.folder.rglob("*")), before)
        self.unbuild()
        with mock.patch.object(fingerprints.Tool, "make", side_effect=AssertionError):
            self.assertEqual(self.run_import("--dry-run"), [])
        self.assertIn("a dry run doesn't build it", "\n".join(self.said))

    def test_two_cards_with_one_picture(self):
        same = base.webp("the same")
        self.pictures_are(content={"en/svp-001": same, "en/svp-002": same})
        self.assertEqual(self.run_import(), [])
        self.assertEqual((self.printed("en/svp-001"), self.printed("en/svp-002"), self.runs()), ([row(same)], [row(same)], [1]))

    def test_a_picture_that_cannot_be_read(self):
        broken = base.webp("broken") + b"BROKEN"
        self.pictures_are(en=("001", "002", "003"), content={"en/svp-002": broken})
        with mock.patch.object(fingerprints, "SET", 1):
            problems = self.run_import()
        self.assertEqual(len(problems), 1, problems)
        self.assertIn("couldn't read the picture of 1 cards, such as en/svp-002", problems[0])
        self.assertEqual(self.sent(), ["en/svp-001", "en/svp-003"])
        self.assertEqual(sum(self.runs()), 2)  # what was made before it isn't made again

    def test_more_unreadable_pictures_than_can_be_their_fault(self):
        numbers = [f"{n:03}" for n in range(1, 13)]
        self.pictures_are(en=numbers, content={f"en/svp-{n}": base.webp(n) + b"BROKEN" for n in numbers})
        problems = self.run_import()
        self.assertIn("couldn't make fingerprints", " ".join(problems))
        self.assertIn("Run the import again", " ".join(problems))
        self.assertEqual((len(self.runs()), self.delivered("fingerprints")), (11, []))

    def test_what_the_tool_gets_wrong_is_refused(self):
        self.pictures_are()
        for fault, why in (("short", "isn't whole"), ("crash", "Something broke")):
            (self.tool.here / "fault").write_text(fault)
            self.assertIn(why, " ".join(self.run_import()), fault)
            self.assertFalse(self.tool.work.exists())
        (self.tool.here / "fault").unlink()
        install(self.tool.binary, cardtool(crop=2))  # not what `method` says
        self.assertIn("vision2-crop2, not vision2-crop1", " ".join(self.run_import()))
        self.assertEqual(self.server.fingerprints, {})

    def test_waiting_for_another_program(self):
        held = open(self.app / ".lock", "w")
        self.addCleanup(held.close)
        fcntl.flock(held, fcntl.LOCK_EX)
        said = []

        def say(text):
            said.append(text)
            fcntl.flock(held, fcntl.LOCK_UN)

        picture = self.folder / "a picture"
        picture.write_bytes(base.webp("one"))
        made, unread = fingerprints.Tool(self.folder, say).fingerprints({sha(base.webp("one")): picture})
        self.assertEqual((list(made.values()), unread), ([row(base.webp("one"))], []))
        self.assertEqual(said, ["Waiting: another program uses the app's scanner tool"])

    def test_a_picture_that_is_not_on_this_mac(self):
        self.pictures_are()
        self.assertEqual(self.run_import("--only", "cards"), [])
        self.assertEqual(self.run_import("--only", "pictures"), [])
        self.server.images["en/svp-001", "large"] = (base.webp("from another Mac"), False)
        problems = self.run_import("--only", "fingerprints")
        self.assertEqual(len(problems), 1, problems)
        self.assertIn("1 cards have a picture on the server that isn't on this Mac, such as en/svp-001", problems[0])
        self.assertIn("import --again", problems[0])
        self.assertEqual(self.sent(), ["en/svp-002"])

    def test_removed_cards_and_nothing_is_ever_removed(self):
        self.pictures_are()
        self.assertEqual(self.run_import(), [])
        old = dict(self.server.fingerprints)
        self.pictures_are(en=("001",))
        self.web.paths["/tcgdex/index.json"] = base.listing({"svp": ["001", "002"]})  # the list of pictures didn't shrink
        self.server.images["en/svp-002", "large"] = (base.webp("changed"), False)
        self.forget()
        self.assertEqual(self.run_import(answer=True), [])
        self.assertEqual(self.removed(), ["en/svp-002"])
        self.assertEqual((self.delivered("fingerprints"), self.server.fingerprints), ([], old))
        # A card without any picture, that the server has fingerprints of, is left as it is too.
        del self.server.images["en/svp-001", "large"]
        self.assertEqual(self.run_import("--only", "fingerprints"), [])
        self.assertEqual((self.delivered("fingerprints"), self.server.fingerprints), ([], old))

    def test_refused_by_the_server(self):
        self.pictures_are()
        self.assertEqual(self.run_import("--only", "cards"), [])
        self.assertEqual(self.run_import("--only", "pictures"), [])
        save = self.server._fingerprints

        def refusing(method, lines):
            if any(line["card"] == "en/svp-001" for line in lines):
                for line in lines:
                    if line["card"] == "en/svp-001":
                        line["fingerprints"][0]["data"] = "AAAA"
            return save(method, lines)

        with mock.patch.object(self.server, "_fingerprints", refusing):
            problems = self.run_import("--only", "fingerprints")
        self.assertEqual(len(problems), 1, problems)
        self.assertIn("didn't take 1 cards, such as en/svp-001", problems[0])
        self.assertEqual([card_ for _, card_ in self.server.fingerprints], ["en/svp-002"])
        self.assertIn("Delivered 1 fingerprints of 1 cards", "\n".join(self.said))

    def test_one_set_and_some_languages(self):
        self.pictures_are(en=("001",), ja=("1",))
        self.assertEqual(self.run_import("--only", "cards", languages=["en", "ja"]), [])
        self.assertEqual(self.run_import("--only", "pictures", languages=["en", "ja"]), [])
        self.forget()
        self.assertEqual(self.run_import("--only", "fingerprints", "--set", "ja/koke1"), [])
        self.assertEqual(self.sent(), ["ja/koke1-1"])
        self.forget()
        self.assertEqual(self.run_import("--only", "fingerprints", "--languages", "en"), [])
        self.assertEqual(self.sent(), ["en/svp-001"])
        self.assertNotIn("Fingerprints, ja", "\n".join(self.said))


@unittest.skipUnless(shutil.which("sips"), "sips is a part of macOS")
class Scaling(FingerprintCase):
    """TCGdex's pictures are used as they are, and the others in the same size, as in the app."""

    def kept(self, name: str, content: bytes) -> Path:
        path = self.folder / "pictures" / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(content)
        return path

    def test_all_but_tcgdex_pictures(self):
        wide = CONVERT(base.png("wide") + bytes(1000), ".png")
        theirs = base.webp("tcgdex")
        broken = b"\xff\xd8\xff" + base.noise("broken")
        files_ = {sha(content): self.kept(f"{n:032}", content) for n, content in enumerate((wide, theirs, broken))}
        (self.folder / "scaled").parent.mkdir(exist_ok=True)
        ready = fingerprints.as_the_app_has_them(files_, self.folder / "scaled")
        self.assertEqual(set(ready), {sha(wide), sha(theirs)})
        self.assertEqual(ready[sha(theirs)], files_[sha(theirs)])
        size = subprocess.run(["sips", "-g", "pixelWidth", "-g", "pixelHeight", ready[sha(wide)]], capture_output=True, text=True).stdout
        self.assertIn("pixelWidth: 600", size)
        self.assertIn("pixelHeight: 825", size)
        self.assertEqual(files_[sha(wide)].read_bytes(), wide)  # what is kept isn't touched

        made, unread = self.tool.fingerprints(files_)
        self.assertEqual((set(made), unread), ({sha(wide), sha(theirs)}, [sha(broken)]))
        self.assertEqual(made[sha(theirs)], row(theirs))
        self.assertNotEqual(made[sha(wide)], row(wide))  # made of the scaled one, and known by the one that the server has

    def test_when_none_can_be_scaled(self):
        files_ = {sha(content): self.kept(f"{n:032}", content) for n, content in enumerate(b"\xff\xd8\xff" + base.noise(str(n)) for n in range(11))}
        with self.assertRaisesRegex(Problem, "11 pictures couldn't be scaled"):
            self.tool.fingerprints(files_)
        self.assertEqual(self.runs(), [])


class Borrowing(FingerprintCase):
    """The ids are real, as the rule is about just these cards. The names and pictures are invented."""

    def sets(self, classics=("001", "021"), own=()):
        sets = [cards_set("Moss", "base1", {"4": card("Pebblit")}), cards_set("Fern", "bw3", {n: card(f"Fernling {n}") for n in ("92", "101")}),
                cards_set("Koke", "30th-c", {n: card(f"Mossling {n}") for n in classics})]
        self.source([series("Sv", sets)])
        self.web.paths["/tcgdex/index.json"] = base.listing({"base1": ["4"], "bw3": ["92", "101"], "30th-c": list(own) or ["900"]})
        for set_, number in (("base1", "4"), ("bw3", "92"), ("bw3", "101"), *(("30th-c", n) for n in own)):
            self.picture(f"en/sv/{set_}/{number}", base.webp(f"{set_} {number}"))

    def test_borrowed_until_it_has_its_own(self):
        self.sets()
        self.assertEqual(self.run_import(), [])
        self.assertEqual(self.printed("en/30th-c-001"), [row(base.webp("base1 4"))])
        self.assertEqual(self.printed("en/30th-c-021"), [row(base.webp("bw3 92")), row(base.webp("bw3 101"))])
        self.assertIn("5 to make, 0 can't be recognised", "\n".join(self.said))
        self.forget()
        self.assertEqual(self.run_import(), [])
        self.assertEqual(self.posts(), [])
        self.sets(own=("001",))
        self.assertEqual(self.run_import(), [])
        self.assertEqual((self.sent(), self.printed("en/30th-c-001")), (["en/30th-c-001"], [row(base.webp("30th-c 001"))]))

    def test_a_picture_from_scrydex_replaces_what_was_borrowed(self):
        self.sets()
        self.assertEqual(self.run_import(), [])
        originals = {card_: self.printed(card_) for card_ in ("en/base1-4", "en/bw3-92", "en/bw3-101")}
        self.web.paths["/scrydex/pokemon/me55c-101/large"] = base.png("scrydex")
        self.a_month_passes()
        self.forget()
        with mock.patch.object(fingerprints, "as_the_app_has_them", lambda kept, folder: kept):
            self.assertEqual(self.run_import(), [])
        self.assertEqual((self.sent(), self.printed("en/30th-c-021")), (["en/30th-c-021"], [row(base.converted(base.png("scrydex"), ".png"))]))
        self.assertEqual({card_: self.printed(card_) for card_ in originals}, originals)

    def test_the_list(self):
        self.assertEqual(len(fingerprints.BORROWED), 31)
        self.assertEqual(fingerprints.BORROWED["en/30th-c-023"], ["en/xy5-106", "en/xy5-156"])
        self.assertEqual(fingerprints.wanted("en/mep-120", {"en/mep-028": "a"}), ["a"])
        self.assertEqual(fingerprints.wanted("en/30th-c-021", {"en/bw3-92": "a", "en/bw3-101": "a"}), ["a"])
        self.assertEqual(fingerprints.wanted("en/svp-001", {}), [])


GIT = """#!@PYTHON@
import os, sys
with open(os.environ["PRETEND"] + "/git", "a") as f:
    f.write(" ".join(sys.argv[1:]) + " " + os.environ.get("GIT_TERMINAL_PROMPT", "?") + chr(10))
if os.path.exists(os.environ["PRETEND"] + "/git-fails") and sys.argv[1] == "fetch":
    sys.exit("fatal: unable to access")
"""
SWIFT = """#!@PYTHON@
import os, shutil, sys
from pathlib import Path
pretend = Path(os.environ["PRETEND"])
with open(pretend / "swift", "a") as f:
    f.write(" ".join(sys.argv[1:]) + chr(10))
if (pretend / "swift-fails").exists():
    print("x" * 1000)
    sys.exit("error: package requires Swift 6.2")
made = Path("src/Packages/CardScanner/.build/release")
made.mkdir(parents=True)
shutil.copy(pretend / "tool", made / "cardtool")
"""


class Making_the_tool(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.pretend = Path(temporary.name)
        for name, text in (("git", GIT), ("swift", SWIFT), ("xcode-select", "#!/bin/sh\ntest ! -e \"$PRETEND/no-xcode\"\n")):
            install(self.pretend / "bin" / name, text.replace("@PYTHON@", sys.executable))
        install(self.pretend / "tool", cardtool())
        environment = {"PRETEND": str(self.pretend), "PATH": f"{self.pretend / 'bin'}{os.pathsep}{os.environ['PATH']}",
                       "KORTOPIA_SHARED": str(self.pretend / "no app")}
        for patch in (mock.patch.dict(os.environ, environment), mock.patch.object(fingerprints, "sys", types.SimpleNamespace(platform="darwin"))):
            patch.start()
            self.addCleanup(patch.stop)
        self.said = []
        self.tool = fingerprints.Tool(self.pretend / "kept", self.said.append)

    def calls(self, program):
        path = self.pretend / program
        return path.read_text().splitlines() if path.exists() else []

    def test_built_once(self):
        (self.tool.all / "an older one").mkdir(parents=True)
        self.assertFalse(self.tool.ready)
        self.assertIsNone(CAN_BE_MADE(self.tool))
        self.tool.make()
        self.assertEqual((self.tool.ready, self.tool.method), (True, METHOD))
        self.assertEqual([p.name for p in self.tool.all.iterdir()], [fingerprints.COMMIT[:12]])
        self.assertIn(f"commit {fingerprints.COMMIT[:12]}", self.said[0])
        self.assertEqual(self.calls("git"), [
            "init -q --object-format=sha256 src 0",
            f"fetch -q --depth 1 --filter=blob:none {fingerprints.REPOSITORY} {fingerprints.COMMIT} 0",
            "sparse-checkout set Packages/CardScanner 0", "checkout -q FETCH_HEAD 0"])
        self.assertEqual(self.calls("swift"), ["build -c release --package-path src/Packages/CardScanner --product cardtool"])

    def test_the_commit(self):
        self.assertRegex(fingerprints.COMMIT, "^[0-9a-f]{64}$")

    def test_a_failure(self):
        for name, why in (("git-fails", "unable to access$"), ("swift-fails", "(?s)didn't work.*version 26 or newer")):
            (self.pretend / name).touch()
            with self.assertRaisesRegex(Problem, why):
                self.tool.make()
            self.assertFalse(self.tool.ready)
            self.assertFalse(self.tool.work.exists())
            (self.pretend / name).unlink()
        install(self.pretend / "tool", "#!/bin/sh\necho no good >&2\nexit 1\n")
        with self.assertRaisesRegex(Problem, "no good"):
            self.tool.make()
        self.assertFalse(self.tool.ready)

    def test_a_stopped_build_is_not_taken_for_a_whole_one(self):
        write = files.write

        def stopping(path, data):
            if path.name == "method":
                raise KeyboardInterrupt
            write(path, data)

        with mock.patch.object(files, "write", stopping), self.assertRaises(KeyboardInterrupt):
            self.tool.make()
        self.assertTrue(self.tool.binary.exists())
        self.assertFalse(self.tool.ready)
        self.tool.make()
        self.assertTrue(self.tool.ready)

    def test_without_apples_tools_nothing_else_is_asked(self):
        (self.pretend / "no-xcode").touch()
        self.assertIn("command line tools", CAN_BE_MADE(self.tool))
        with mock.patch.dict(os.environ, {"PATH": str(self.pretend / "nothing")}):
            self.assertIn("command line tools", CAN_BE_MADE(self.tool))
        with mock.patch.object(fingerprints, "sys", types.SimpleNamespace(platform="linux")):
            self.assertIn("Mac", CAN_BE_MADE(self.tool))
        self.assertEqual((self.calls("git"), self.calls("swift")), ([], []))


if __name__ == "__main__":
    unittest.main()
