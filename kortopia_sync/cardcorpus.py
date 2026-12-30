"""CardCorpus' pictures, for Japanese and Chinese cards that no better source has one for. https://cardcorpus.com, whose lists are CC BY 4.0.

CardCorpus asks for its bulk download to be used: some large files on Hugging Face, with all pictures of all languages. `prepare` finds out where in them the
picture of each of our cards is, and writes that down in the folder. The import then only fetches those pieces, and needs nothing but Python.

    cardcorpus.json.gz      {"revision", "cards": {card: [width, checksum]}, "places": {checksum: [file, start, length, size of the picture]}}

The files are in a format, parquet, that takes a library to read: pyarrow. Only `prepare` needs it.
"""
from __future__ import annotations

import collections
import concurrent.futures
import hashlib
import io
import json
import threading
import urllib.parse
from pathlib import Path
from typing import Callable, Iterable, Iterator, NamedTuple, Optional

from . import files
from .problem import Problem
from .web import Answer, Refused, Site

# Both are of 30 December 2026 and belong together. docs/ARCHITECTURE.md, "CardCorpus", says how to move to newer ones.
REVISION = "f1cc99ce63c7ceeebc6431b88f749526a38582a1"  # of the pictures
IDS_REVISION = "ab820deadecb0efd25f2cbb34c43af6ab6dd73d6"  # of the list of TCGdex's ids

NAME = "cardcorpus-bulk"  # as a source of pictures
HUGGING_FACE, GITHUB = "https://huggingface.co", "https://raw.githubusercontent.com"
DATASET = "/datasets/cardcorpus/pokemon-card-pictures"
IDS = "/cardcorpus/pokemon-card-dataset/{}/v1/ids/tcgdex.json"
LANGUAGES = {"ja": "japanese", "zh-tw": "zh-hant", "zh-cn": "zh-hans"}  # ours -> CardCorpus' name for the catalog
FEWEST = 0.9  # A list that has less than this part of a language's cards is taken for a broken one. It has 97 % or more
WORKERS, PAUSE = 4, 0.1

NARROWEST = 250  # pixels. Narrower ones aren't used
SMALL = 400  # pixels. Narrower ones are used until there is something better
# Two with a watermark, and one that is too dark. Looked at in December 2026.
LEFT_OUT = {"ja/VS1-130", "ja/VS1-134", "ja/PMCG6-034"}

HOW = """Making CardCorpus' list needs pyarrow, which nothing else here does. In the folder of this repository:
  python3 -m venv .venv
  .venv/bin/pip install --only-binary :all: -r scripts/cardcorpus.txt
  .venv/bin/python -m kortopia_sync cardcorpus --prepare"""


class List(NamedTuple):
    revision: str
    cards: dict
    places: dict


def read(folder: Path) -> Optional[List]:
    """The list that `prepare` made, or None if it never did."""
    path = folder / "cardcorpus.json.gz"
    found = files.read_json(path, None)
    try:
        return List(found["revision"], found["cards"], found["places"])
    except (KeyError, TypeError):
        if path.exists():
            raise Problem(f"The list of CardCorpus' pictures can't be read. Remove {path}, and make it again as README.md says") from None
        return None


class Download:
    """Single pictures out of the large files. To `Pictures` it is like any other site."""

    def __init__(self, address: str, revision: str, places: dict, pause: float = PAUSE, patience: float = 300):
        self.start, self.places, self.how = f"{DATASET}/resolve/{revision}/", places, {"pause": pause, "patience": patience}
        self.site = Site(address, **self.how)
        self.host = self.site.host
        self._sites = {address: self.site}
        self._found: dict = {}  # file -> (site, path) that Hugging Face sent us to
        self._lock = threading.Lock()
        self._away = ""  # why, if Hugging Face couldn't be reached. Waiting for it once is enough

    def stop(self) -> None:
        for site in list(self._sites.values()):
            site.stop()

    def ask(self, checksum: str) -> Answer:
        file, start, length, size = self.places[checksum]
        try:
            answer = self.part(file, start, length)
        except Refused:
            raise
        except Problem as e:
            raise Refused(str(e)) from None  # whatever is wrong there, the better sources go on
        # The place is known to within some hundred bytes, as the file has small headers of its own in between.
        at = answer.data.find(size.to_bytes(4, "little"))
        while at >= 0:
            picture = answer.data[at + 4:at + 4 + size]
            if hashlib.sha256(picture).hexdigest() == checksum:
                return Answer(200, answer.headers, picture)
            at = answer.data.find(size.to_bytes(4, "little"), at + 1)
        raise Refused("CardCorpus' download isn't as its list says")

    def part(self, file: str, start: int, length: int) -> Answer:
        answer = self._get(file, {"Range": f"bytes={start}-{start + length - 1}"})
        if answer.status != 206 or len(answer.data) != length:
            raise Refused(f"CardCorpus' download on {self.host} can't be read (it answered {answer.status})")
        return answer

    def whole(self, file: str) -> bytes:
        answer = self._get(file, {})
        if answer.status != 200:
            raise Refused(f"CardCorpus' download on {self.host} can't be read (it answered {answer.status})")
        return answer.data

    def _get(self, file: str, headers: dict) -> Answer:
        site, path = self._place(file)
        answer = site.ask(path, headers)
        if answer.status in (401, 403):  # The address it sent us to is only good for an hour.
            with self._lock:
                if self._found.get(file) == (site, path):
                    del self._found[file]
            site, path = self._place(file)
            answer = site.ask(path, headers)
        return answer

    def _place(self, file: str) -> tuple:
        with self._lock:
            if self._away:
                raise Refused(self._away)
            if file not in self._found:
                try:
                    answer = self.site.ask(self.start + file, {"Range": "bytes=0-0"})
                except Refused as e:
                    self._away = str(e)
                    raise
                place = urllib.parse.urlsplit(answer.headers.get("Location") or "")
                if answer.status not in (301, 302, 303, 307, 308) or place.scheme != ("https" if self.site.secure else "http") or not place.netloc:
                    raise Refused(f"CardCorpus' download isn't on {self.host} as it was (it answered {answer.status})")
                address = f"{place.scheme}://{place.netloc}"
                if address not in self._sites:
                    self._sites[address] = Site(address, **self.how)
                self._found[file] = self._sites[address], urllib.parse.urlunsplit(("", "", place.path, place.query, ""))
            return self._found[file]


# Making the list ------------------------------------------------------------------------------------------------------

class Group(NamedTuple):
    """Some hundred pictures that follow each other in a file."""
    file: str
    start: int  # where they begin
    length: int  # to where they end
    rows: list  # {"picture_id", "width", "bytes", "sha256"} of each


def prepare(folder: Path, cards: Callable[[], list], say=print) -> None:
    """Finds the pictures of `cards`, which are lines from TCGdex, and writes down where they are. Anything strange, and the old list stays."""
    table = _library()  # first, as nothing has to be fetched to find out that it is missing
    download = Download(HUGGING_FACE, REVISION, {})
    say("Looking for the pictures in CardCorpus' download. This fetches about 60 MB, and takes a minute or two.")
    pairs = _pairs(Site(GITHUB).ask(IDS.format(IDS_REVISION)))
    lines = {c["id"]: c for c in cards() if c["id"].split("/")[0] in LANGUAGES}
    wanted = _choose(lines, pairs, table(io.BytesIO(download.whole("metadata.parquet"))).rows(["side", "set_id", "card_id", "picture_id"]))
    found, places = {}, {}
    for group in _groups(table, download):
        for picture, width, checksum, place in locate(group):
            found[picture] = [width, checksum]
            places[checksum] = place
    lost = [card for card, picture in wanted.items() if picture not in found]
    if lost:
        raise Problem(f"CardCorpus' download lacks {len(lost):,} pictures that its list has, such as the one of {lost[0]}. Nothing was changed")
    ours = {card: found[picture] for card, picture in wanted.items()}
    _check_shared(ours, lines)
    used = {checksum for _, checksum in ours.values()}
    files.write_json(folder / "cardcorpus.json.gz", {"revision": REVISION, "cards": ours, "places": {c: p for c, p in places.items() if c in used}})
    count = collections.Counter(card.split("/")[0] for card in ours)
    say("CardCorpus has pictures of " + ", ".join(f"{count[l]:,} of {sum(n.startswith(l + '/') for n in lines):,} {l} cards" for l in LANGUAGES)
        + ". The import now uses them where no better source has one.")


def _pairs(answer: Answer) -> dict:
    """CardCorpus' own list of which of its cards is which of TCGdex's: our card id -> (set, card) there."""
    try:
        cards = json.loads(answer.data)["cards"] if answer.status == 200 else {}
        return {f"{language}/{id_}": (there["set"], there["id"]) for language in LANGUAGES for id_, there in cards[language].items()}
    except (ValueError, KeyError, TypeError, AttributeError):
        raise Problem(f"CardCorpus' list of TCGdex's ids can't be read (it answered {answer.status}). Nothing was changed") from None


def _choose(cards: Iterable[str], pairs: dict, rows: Iterable[dict]) -> dict:
    """Card -> the picture that CardCorpus shows for it: the first of its fronts, as its ordinary version comes before the others."""
    first: dict = {}
    for row in rows:
        if row["side"] == "front":
            first.setdefault((row["set_id"], row["card_id"]), row["picture_id"])
    wanted = {card: first[pairs[card]] for card in cards if pairs.get(card) in first}
    for language in LANGUAGES:
        have, all_ = (sum(card.startswith(language + "/") for card in some) for some in (wanted, cards))
        if have < all_ * FEWEST:
            raise Problem(f"CardCorpus' list only has pictures of {have:,} of {all_:,} {language} cards, so something is probably wrong with it. Nothing was changed")
    _refuse_shared([cards for cards in _together(wanted).values() if len(cards) > 1])
    return wanted


def _check_shared(ours: dict, lines: dict) -> None:
    """The same picture under two ids. Only basic energies may have that: they are printed alike for several sets, with letters such as DAR for a number."""
    alike = _together({card: checksum for card, (_, checksum) in ours.items()}).values()
    numbers = lambda cards: {card.rsplit("-", 1)[1] for card in cards}
    _refuse_shared([cards for cards in alike if len(cards) > 1 and not (
        len(numbers(cards)) == 1 and numbers(cards).pop().isalpha() and all(lines[card].get("category") == "Energy" for card in cards))])


def _together(what: dict) -> dict:
    found = collections.defaultdict(list)
    for card, value in what.items():
        found[value].append(card)
    return found


def _refuse_shared(groups: list) -> None:
    if groups:
        raise Problem(f"CardCorpus has one picture for several cards, so one of them is wrong: {'; '.join(' and '.join(g) for g in groups[:5])}"
                      + (f", and {len(groups) - 5:,} more" if len(groups) > 5 else "") + ". Nothing was changed")


def locate(group: Group) -> Iterator[tuple]:
    """(picture, width, checksum, [file, start, length, size]) of each picture.

    They lie one after the other, each with its size in the 4 bytes before it. In between are headers whose places we don't know, but together they are what
    is left when the pictures are taken away. So a picture begins at most that much later than it would without them. One that is there twice may be stored once.
    """
    first = {}
    for row in group.rows:
        first.setdefault(row["sha256"], row["bytes"] + 4)
    headers = group.length - sum(first.values())
    if not 0 <= headers <= max(20_000, group.length // 100):
        raise Problem(f"CardCorpus' pictures are stored in another way than this program knows ({group.file}). Nothing was changed")
    at, places = group.start, {}
    for checksum, length in first.items():
        places[checksum] = [group.file, at, length + headers, length - 4]
        at += length
    for row in group.rows:
        yield row["picture_id"], row["width"], row["sha256"], places[row["sha256"]]


def _groups(table, download: Download) -> Iterator[Group]:
    answer = download.site.ask(f"/api{DATASET}/tree/{REVISION}/data")
    try:
        names = [(f["path"], f["size"]) for f in json.loads(answer.data) if f["path"].endswith(".parquet")]
    except (ValueError, KeyError, TypeError):
        names = []
    if answer.status != 200 or not names:
        raise Problem(f"The list of CardCorpus' files can't be read ({download.host} answered {answer.status}). Nothing was changed")
    with concurrent.futures.ThreadPoolExecutor(WORKERS) as pool:
        for groups in pool.map(lambda file: list(table(_Remote(download, *file)).groups(file[0])), names):
            yield from groups


class _Remote(io.RawIOBase):
    """A file on Hugging Face, of which only the parts that are read are fetched."""

    def __init__(self, download: Download, file: str, size: int):
        self.download, self.file, self.size, self.at = download, file, size, 0

    def readable(self) -> bool:
        return True

    def seekable(self) -> bool:
        return True

    def tell(self) -> int:
        return self.at

    def seek(self, offset: int, whence: int = 0) -> int:
        self.at = offset + (0, self.at, self.size)[whence]
        return self.at

    def read(self, length: int = -1) -> bytes:
        length = self.size - self.at if length is None or length < 0 else min(length, self.size - self.at)
        data = self.download.part(self.file, self.at, length).data if length > 0 else b""
        self.at += len(data)
        return data


def _library():
    try:
        import pyarrow.parquet
    except ImportError:
        raise Problem(HOW) from None

    class Table:
        def __init__(self, file):
            self.file = pyarrow.parquet.ParquetFile(file)

        def rows(self, columns: list) -> list:
            return self.file.read(columns=columns).to_pylist()

        def groups(self, name: str) -> Iterator[Group]:
            """Those with cards in our languages. The pictures themselves aren't read."""
            columns = {self.file.metadata.schema.column(n).path: n for n in range(self.file.metadata.num_columns)}
            for n in range(self.file.num_row_groups):
                group = self.file.metadata.row_group(n)
                catalog, image = group.column(columns["catalog"]).statistics, group.column(columns["image.bytes"])
                if catalog and catalog.has_min_max and not any(catalog.min <= c <= catalog.max for c in LANGUAGES.values()):
                    continue
                if image.compression != "UNCOMPRESSED":
                    raise Problem(f"CardCorpus' pictures are stored in another way than this program knows ({name}). Nothing was changed")
                start = min(p for p in (image.dictionary_page_offset, image.data_page_offset) if p)
                yield Group(name, start, image.total_compressed_size, self.file.read_row_group(n, columns=["picture_id", "width", "bytes", "sha256"]).to_pylist())

    return Table


# Seeing what came from there ------------------------------------------------------------------------------------------

def report(folder: Path, images: Iterable[dict], which: Optional[str], say=print) -> None:
    """Which cards on the server have a picture from here. `images` are the server's, and `which` is all, small or None for only the numbers."""
    known = files.read_json(folder / "pictures.json", {})
    came = {value: name.split(" ", 1)[1] for name, value in known.items() if name.startswith(NAME + " ")}
    list_ = read(folder)
    widths = {checksum: width for width, checksum in list_.cards.values()} if list_ else {}
    there: dict = collections.defaultdict(dict)
    for line in images:
        there[line["card"]][line["size"]] = line
    found, unsure = {}, 0
    for card, sizes in sorted(there.items()):
        checksum = came.get(sizes.get("large", {}).get("sha256"))
        if not checksum and card.split("/")[0] in LANGUAGES and sizes.get("small", {}).get("derived"):
            # Delivered from another folder. No other source for these languages leaves the small one to the server.
            checksum = list_.cards.get(card, [0, "?"])[1] if list_ else "?"
            unsure += 1
        if checksum:
            found[card] = widths.get(checksum)
    for language in LANGUAGES:
        some = [width for card, width in found.items() if card.startswith(language + "/")]
        say(f"{language}: {len(some):,} cards have a picture from CardCorpus, {sum(bool(w) and w < SMALL for w in some):,} of them less than {SMALL} pixels wide"
            + (f", and {some.count(None):,} of a width that isn't known here" if None in some else "") + ".")
    if unsure:
        say(f"{unsure:,} of them weren't delivered from this folder, but look like it: the server had to make their small picture itself.")
    for card, width in found.items():
        if which == "all" or which == "small" and width and width < SMALL:
            say(f"{card} {width or '?'}")
