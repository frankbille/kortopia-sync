"""Pictures of the cards, the most trusted source first. docs/ARCHITECTURE.md says why these.

A picture is fetched once and kept in the folder. The name of the file is made of its address, so a card's id is never part of a path, and a
better source never overwrites what another one gave.
"""
from __future__ import annotations

import concurrent.futures
import datetime
import hashlib
import json
import shutil
import subprocess
import tempfile
import threading
from pathlib import Path
from typing import NamedTuple, Optional

from . import cardcorpus, collected, files, fingerprints
from .problem import Problem
from .web import Answer, Refused, Site

INDEX = "/index.json"
# TCGdex has pictures of these without having them in its list. Its own server makes the same exception.
NOT_IN_THE_LIST = {"en/30th", "en/me06"}
# TCGdex shows the alternate artwork ("28a") for these too.
WRONG_AT_TCGDEX = {"en/g1-28", "en/g1-73", "en/xy4-65", "en/xy6-92", "en/xy8-146", "en/xy10-43"}
# TCGdex has the pictures of other cards of the set for these. Seen in December 2026. When it has the right ones, take this away.
WRONG_AT_TCGDEX |= {f"ja/M1S-{n:03}" for n in range(57, 93)}
ASK_AGAIN_DAYS = 30  # for a picture that wasn't there
SMALLEST = 1000  # bytes
SHRINKS = 0.9  # A list with less than this part of the pictures it had is taken for a broken one
SMALL = 245  # pixels wide, as TCGdex has them
PATIENCE = 30 * 60  # seconds without a connection, not counting sleep. Then the source is left alone

# TCGdex set id -> pokemontcg.io set id. The app's maker checked by name which card is which.
POKEMONTCG = {
    "swsh4.5sv": "swsh45sv", "swsh9tg": "swsh9tg", "swsh10tg": "swsh10tg", "swsh11tg": "swsh11tg", "swsh12tg": "swsh12tg",
    "swsh12.5gg": "swsh12pt5gg", "cel25": "cel25", "swshp": "swshp", "smp": "smp", "xyp": "xyp", "bwp": "bwp", "hgssp": "hsp",
    "sm2": "sm2", "sm3.5": "sm35", "sm6": "sm6", "sm7.5": "sm75", "sm10": "sm10", "xy8": "xy8", "pl2": "pl2", "pop6": "pop6",
    "ecard2": "ecard2", "ecard3": "ecard3", "exu": "ex10", "bog": "bp", "svp": "svp", "sve": "sve",
    "2011bw": "mcd11", "2012bw": "mcd12", "2014xy": "mcd14", "2015xy": "mcd15", "2016xy": "mcd16", "2017sm": "mcd17",
    "2018sm": "mcd18", "2019sm": "mcd19", "2021swsh": "mcd21", "2022swsh": "mcd22",
    "dc1": "dc1", "ex14": "ex14", "sv03.5": "sv3pt5",
    "tk-ex-latia": "tk1a", "tk-ex-latio": "tk1b", "tk-ex-p": "tk2a", "tk-ex-m": "tk2b",
}
# The Celebrations Classic Collection there, by the card's own number.
CLASSICS = ("2_A 4_A 15_A 73_A 8_A 15_B 15_C 24_A 20_A 66_A 9_A 86_A 88_A 93_A 17_A 15_D 109_A 145_A 107_A 113_A 114_A 54_A 97_A 76_A 60_A").split()
ALTERNATES = {"24a": "xy4", "28a": "g1", "54a": "xy10", "55a": "xy3", "92a": "xy6", "107a": "xy9"}
# The 30th Classic Collection at Scrydex, by the card's own number. The owner chose Scrydex for these 30 pictures only, so nothing else is ever asked for there.
# Theirs is the number printed on the card, with a letter where several cards print the same. Checked by name.
SCRYDEX_SET = "en/30th-c"
SCRYDEX = dict(zip((f"{n:03}" for n in range(1, 31)), (
    "4 5 11 11g 18 19 25 33 41 43 47 50 57 58 69 85 89 94 99 100 101 106p 106m 106 108 114 123 138 149 203").split()))

KINDS = ((b"\x89PNG", ".png"), (b"\xff\xd8\xff", ".jpg"), (b"RIFF", ".webp"))


class Source(NamedTuple):
    name: str
    address: str
    workers: int
    pause: float  # seconds between two requests, whoever sends them


# In the order they are trusted.
SOURCES = {s.name: s for s in (
    Source("tcgdex", "https://assets.tcgdex.net", 4, 0.1),
    Source("pokemontcg", "https://images.pokemontcg.io", 2, 0.5),
    Source("cardcorpus", "https://img.cardcorpus.com", 1, 1.0),  # run by volunteers, who ask not to be crawled
    Source(cardcorpus.NAME, cardcorpus.HUGGING_FACE, cardcorpus.WORKERS, cardcorpus.PAUSE),  # their bulk download, which they ask to be used
    Source("scrydex", "https://images.scrydex.com", 1, 2.0),
)}


FOLDER = "collected"  # the cards that were collected by hand, as a source. The address is the beginning of the picture's checksum
TCGDEX_WIDTH = fingerprints.WIDTH


class Folder:
    """The pictures in the folder of collected cards, in the place of a site."""
    host = "The folder of collected cards"

    def __init__(self, paths: dict):
        self.paths = paths  # picture -> file

    def ask(self, picture: str) -> Answer:
        try:
            data = self.paths[picture].read_bytes()
        except (KeyError, OSError):
            data = b""
        return Answer(200, {}, data) if collected.checksum(data) == picture else Answer(404, {}, b"")

    def stop(self) -> None:
        pass


class Candidate(NamedTuple):
    source: str
    large: str
    small: Optional[str]  # without one, the server makes it


class Pictures:
    def __init__(self, folder: Path, sources: Optional[dict] = None, by_hand: Optional[dict] = None):
        """`by_hand` is where the pictures in the folder of collected cards are."""
        self.folder, self.sources = folder / "pictures", {**(sources or SOURCES), FOLDER: Source(FOLDER, "", 4, 0)}
        # What is known about each address: the checksum of what it gave, or the day it had nothing.
        self.about = folder / "pictures.json"
        self.known: dict = files.read_json(self.about, {})
        self.sites = {name: Site(s.address, pause=s.pause, patience=PATIENCE) for name, s in self.sources.items()}
        self.sites[FOLDER] = Folder(by_hand or {})
        self.bulk = cardcorpus.read(folder) if cardcorpus.NAME in self.sources else None
        if self.bulk:
            source = self.sources[cardcorpus.NAME]
            self.sites[source.name] = cardcorpus.Download(source.address, self.bulk.revision, self.bulk.places, source.pause, PATIENCE)
        self.refused: dict = {}  # source -> why. It is left alone for the rest of the run
        self.corpus = json.loads((Path(__file__).parent / "cardcorpus.json").read_text())
        self.pool = concurrent.futures.ThreadPoolExecutor(sum(s.workers for s in self.sources.values()))
        self._turns = {name: threading.Semaphore(s.workers) for name, s in self.sources.items()}
        self.strange: list = []
        self._by_checksum: Optional[dict] = None

    def index(self) -> dict:
        """TCGdex's list of its pictures: language -> series -> set -> number."""
        answer = self.sites["tcgdex"].ask(INDEX)
        try:
            index = json.loads(answer.data) if answer.status == 200 else None
            if index and index["en"] and index["ja"]:
                count = sum(len(numbers) for language in index.values() for series in language.values() for numbers in series.values())
                before = int(self.known.get(INDEX, 0))
                if count < before * SHRINKS:
                    # Less trusted sources would take over.
                    raise Problem(f"TCGdex's list of its pictures has only {count:,}, and the last one had {before:,}. No pictures were changed. "
                                  f"If it is right after all, remove {self.about} and run again")
                self.known[INDEX] = str(count)
                return index
        except (ValueError, KeyError, TypeError, AttributeError):
            pass
        raise Problem("TCGdex's list of its pictures can't be read. No pictures were changed")

    def candidates(self, card: str, set_: str, series: str, index: dict) -> list:
        """Where a card's picture can be, best first."""
        language, set_id = set_.split("/")
        number, own_id = card[len(set_) + 1:], card.split("/")[1]
        found = []
        listed = number in index.get(language, {}).get(series, {}).get(set_id, {})
        path = f"/{language}/{series}/{set_id}/{number}"  # as in `is_makeshift`
        # What we got from there before stays the best, also when the list has forgotten it.
        if (listed or set_ in NOT_IN_THE_LIST or self._path("tcgdex", path + "/high.webp").exists()) and card not in WRONG_AT_TCGDEX:
            found.append(Candidate("tcgdex", path + "/high.webp", path + "/low.webp"))
        if language == "en":
            if there := pokemontcg(set_id, number, card in WRONG_AT_TCGDEX):
                found.append(Candidate("pokemontcg", "/{}/{}_hires.png".format(*there), None))
            if own_id in self.corpus:
                found.append(Candidate("cardcorpus", f"/s1/960/{self.corpus[own_id]}.avif", None))
        width, checksum = self.bulk.cards.get(card, (0, "")) if self.bulk else (0, "")
        if width >= cardcorpus.NARROWEST and card not in cardcorpus.LEFT_OUT:
            found.append(Candidate(cardcorpus.NAME, checksum, None))
        if set_ == SCRYDEX_SET and number in SCRYDEX:
            found.append(Candidate("scrydex", f"/pokemon/me55c-{SCRYDEX[number]}/large", None))
        return found

    def with_the_collected(self, found: list, card: str, by_hand: tuple) -> list:
        """`by_hand` is the picture in the folder of collected cards, and its width: the larger one wins."""
        picture, its_width = by_hand
        if picture in self.sites[FOLDER].paths or picture and self._path(FOLDER, picture).exists():
            widths = {"tcgdex": TCGDEX_WIDTH, cardcorpus.NAME: self.bulk.cards.get(card, (0, ""))[0] if self.bulk else 0}
            place = next((n for n, c in enumerate(found) if c.source in widths and widths[c.source] < its_width), len(found))
            found = [*found[:place], Candidate(FOLDER, picture, None), *found[place:]]
        return found

    def is_makeshift(self, card: str, set_: str, series: str, there: Optional[str], look: bool) -> bool:
        """Whether the server's large picture, with the checksum `there`, is from CardCorpus' bulk download or the folder of collected cards, or a wrong one of TCGdex's.

        Then a better source is asked again. Without `look`, nothing is fetched or removed.
        """
        place = f"/{set_.split('/')[0]}/{series}/{set_.split('/')[1]}/{card[len(set_) + 1:]}"
        high, wrong = place + "/high.webp", card in WRONG_AT_TCGDEX and not card.startswith("en/")
        if wrong and not look:
            return there is not None and (self._is_from_bulk(card, there) or there in (self.known.get(f"wrong {place}"), self.known.get(f"tcgdex {high}")))
        if wrong and (kept := self.checksum("tcgdex", high) or self.known.get(f"tcgdex {high}", "")):
            self._set_aside(place, kept)
        if there is None:
            return False
        if self._is_from_bulk(card, there) or self._is_from_folder(there) or self.known.get(f"wrong {place}") == there:
            return True
        if not wrong or not self.bulk or self.known.get(f"looked at {place}") == there:
            return False
        # The folder was lost. TCGdex tells whether this is its wrong one.
        if self._fetch("tcgdex", high):
            self.known[f"looked at {place}"] = there
            self._set_aside(place, there if self.checksum("tcgdex", high) == there else "")
        return self.known.get(f"wrong {place}") == there

    def yields_to_bulk(self, card: str, there: str) -> bool:
        """Whether a makeshift may be replaced by a picture from the bulk download. Anything else is better, also when we don't know where it is from.

        A card that isn't in the list of wrong ones any more may have been right all the time. Then only TCGdex itself replaces what it gave.
        """
        return card in WRONG_AT_TCGDEX or self._is_from_bulk(card, there) or self._is_from_folder(there)

    def yields_to_folder(self, card: str, there: str, width: int, asked_for: bool) -> bool:
        """Whether a picture from the folder of collected cards may take the place of the server's. Not if nobody knows where that is from, as it may be larger,
        unless it was `asked_for`: the folder with pictures.json may be lost."""
        return self._is_from_folder(there) or self._is_from_bulk(card, there) or width > TCGDEX_WIDTH or asked_for

    def _set_aside(self, place: str, checksum: str) -> None:
        """Only the checksum of a wrong picture of TCGdex's is kept. The picture itself would be used on the day when TCGdex has the right one."""
        if len(checksum) == 64:
            self.known[f"wrong {place}"] = checksum
        for address in (place + "/high.webp", place + "/low.webp"):
            self.known.pop(f"tcgdex {address}", None)
            self._path("tcgdex", address).unlink(missing_ok=True)

    def _is_from_bulk(self, card: str, checksum: str) -> bool:
        mine = self.bulk.cards.get(card, (0, ""))[1] if self.bulk else ""
        return checksum == self.checksum(cardcorpus.NAME, mine) or any(name.startswith(cardcorpus.NAME + " ") for name in self._gave(checksum))

    def _is_from_folder(self, checksum: str) -> bool:
        return any(name.startswith(FOLDER + " ") for name in self._gave(checksum))

    def _gave(self, checksum: str) -> list:
        """The addresses that gave a picture."""
        if self._by_checksum is None:
            self._by_checksum = {}
            for name, value in self.known.items():
                self._by_checksum.setdefault(value, []).append(name)
        return self._by_checksum.get(checksum, [])

    # What we have --------------------------------------------------------------------------------------------------

    def _path(self, source: str, address: str) -> Path:
        name = hashlib.sha256(f"{source} {address}".encode()).hexdigest()[:32]
        return self.folder / name[:2] / name

    def checksum(self, source: str, address: str) -> Optional[str]:
        """Of the picture, if we have it."""
        name, path = f"{source} {address}", self._path(source, address)
        if not path.exists():
            return None
        known = self.known.get(name)
        if not known or len(known) != 64:
            known = self.known[name] = hashlib.sha256(path.read_bytes()).hexdigest()
        return known

    def file_of(self, checksum: str) -> Optional[Path]:
        """The kept picture with this checksum, if we have it."""
        for name in self._gave(checksum):
            if not name.startswith(("wrong ", "looked at ")):  # These only remember a picture.
                path = self._path(*name.split(" ", 1))
                if path.exists():
                    return path
        return None

    def content(self, source: str, address: str) -> bytes:
        return self._path(source, address).read_bytes()

    def was_missing(self, source: str, address: str) -> bool:
        """Whether it was asked for lately, and wasn't there."""
        day = self.known.get(f"{source} {address}", "")
        return len(day) == 10 and (datetime.date.today() - datetime.date.fromisoformat(day)).days < ASK_AGAIN_DAYS

    def remembers(self, found: list) -> bool:
        return any(f"{c.source} {c.large}" in self.known or self._path(c.source, c.large).exists() for c in found)

    def save(self) -> None:
        files.write_json(self.about, self.known)

    def close(self) -> None:
        for site in self.sites.values():
            site.stop()
        self.pool.shutdown(wait=False, cancel_futures=True)
        self.save()

    # Fetching ------------------------------------------------------------------------------------------------------

    def best(self, found: list) -> Optional[Candidate]:
        """The first of them that has a picture. Fetches it if we don't have it."""
        for c in found:
            if self.checksum(c.source, c.large) or not self.was_missing(c.source, c.large) and self._fetch(c.source, c.large):
                if c.small and not self.checksum(c.source, c.small) and not self.was_missing(c.source, c.small) and not self._fetch(c.source, c.small):
                    if c.source in self.refused:
                        return None
                return c
            if c.source in self.refused:
                return None  # A less trusted one must not take its place just because it was busy today.
        return None

    def _fetch(self, source: str, address: str) -> bool:
        with self._turns[source]:
            if source in self.refused:
                return False
            try:
                answer = self.sites[source].ask(address)
            except Refused as e:
                self.refused[source] = str(e)
                return False
        name = f"{source} {address}"
        if answer.status == 404:
            self.known[name] = datetime.date.today().isoformat()
            return False
        if answer.status != 200:
            self.refused[source] = f"{self.sites[source].host} turned us away (it answered {answer.status})"
            return False
        try:
            picture = usable(answer.data)
        except NotConverted:
            picture = None
        if picture is None:
            self.strange.append(name)
            return False
        files.write(self._path(source, address), picture)
        self.known[name] = hashlib.sha256(picture).hexdigest()
        return True


def pokemontcg(set_id: str, number: str, wrong_at_tcgdex: bool) -> Optional[tuple]:
    """(set, number) at images.pokemontcg.io, or None. The odd numbers are as they are there."""
    if wrong_at_tcgdex:
        return set_id, number
    if set_id == "cel25cc":
        index = int(number[2:]) - 1
        return ("cel25c", CLASSICS[index]) if index < len(CLASSICS) else None
    if set_id == "xya":
        return (ALTERNATES[number], number) if number in ALTERNATES else None
    if set_id not in POKEMONTCG:
        return None
    if set_id in ("ecard2", "ecard3"):
        # "H01" is "H1" there, and the a and b printings of one card share its picture.
        number = "H" + str(int(number[1:])) if number[0] == "H" else number.rstrip("ab")
    if set_id in ("svp", "sve") and number.isdigit():
        number = str(int(number))
    if set_id == "bwp" and number in ("BW04", "BW05"):
        number = "BW0" + number[2:]
    if set_id == "exu" and number == "%3F":
        number = "question"
    return POKEMONTCG[set_id], number


class NotConverted(Problem):
    """This picture couldn't be. Others can."""


def usable(picture: bytes) -> Optional[bytes]:
    """The picture as the server takes it, or None if it isn't one. PNG is five times as big as it needs to be, and the server can't read AVIF."""
    kind = next((ending for start, ending in KINDS if picture.startswith(start)), None)
    if picture[4:12] in (b"ftypavif", b"ftypavis"):
        kind = ".avif"
    if kind is None or len(picture) < SMALLEST:
        return None
    return jpeg(picture, kind) if kind in (".png", ".avif") else picture


def smaller(picture: bytes) -> bytes:
    return jpeg(picture, next(ending for start, ending in KINDS if picture.startswith(start)), SMALL)


# For `sips`. By itself it makes what is transparent in an AVIF black, and that is often the corners of a card.
ON_WHITE = """
const [picture] = sips.images, { width, height } = picture.size, canvas = new Canvas(width, height);
canvas.fillStyle = "#ffffff";
canvas.fillRect(0, 0, width, height);
canvas.drawImage(picture, 0, 0, width, height);
new Output(canvas, "white.png", "public.png").addToQueue();
"""
# What it draws on has a wider range of colours. Without going back, the colours are pale to any program that doesn't look for that, such as the server.
ORDINARY_COLOURS = "/System/Library/ColorSync/Profiles/sRGB Profile.icc"


def jpeg(picture: bytes, kind: str, width: Optional[int] = None) -> bytes:
    """With `sips`, which is part of macOS, or with ImageMagick anywhere else. What is transparent becomes white."""
    with tempfile.TemporaryDirectory() as folder:
        before, after = Path(folder) / ("in" + kind), Path(folder) / "out.jpg"
        before.write_bytes(picture)
        if shutil.which("sips"):
            colours = []
            if kind == ".avif" and "hasAlpha: yes" in _run(folder, "sips", "-g", "hasAlpha", before):
                (Path(folder) / "white.js").write_text(ON_WHITE)
                _run(folder, "sips", "-j", "white.js", before)
                before, colours = Path(folder) / "white.png", ["--matchTo", ORDINARY_COLOURS]
            _run(folder, "sips", "-s", "format", "jpeg", "-s", "formatOptions", "80", *colours, *(["--resampleWidth", width] if width else []), before, "--out", after)
        elif shutil.which("magick"):
            _run(folder, "magick", before, "-background", "white", "-flatten", *(["-resize", width] if width else []), "-quality", "80", after)
        else:
            raise Problem("Some pictures have to be converted. That needs macOS, or ImageMagick (magick)")
        if not after.exists():
            raise NotConverted("A picture couldn't be converted")
        return after.read_bytes()


def _run(folder: str, *command) -> str:
    done = subprocess.run([str(c) for c in command], cwd=folder, capture_output=True, text=True)
    if done.returncode:
        raise NotConverted(f"A picture couldn't be converted: {(done.stderr or done.stdout).strip()[:200]}")
    return done.stdout
