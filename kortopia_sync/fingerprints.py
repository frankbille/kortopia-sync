"""Fingerprints of the cards, which the app's scanner knows a card by. A fingerprint is made of a card's large picture.

The app's own `cardtool` makes them, so that they are exactly what the app would make. Its code is never written again here: a fixed commit of
the app is fetched and built. In the import's folder:

    cardtool/<commit>/cardtool    The tool, and next to it `method`, the way it makes them, such as vision2-crop1
    cardtool/work/                What it is given to work on, and what it gives back. Emptied every time
"""
from __future__ import annotations

import concurrent.futures
import json
import os
import re
import shutil
import struct
import subprocess
import sys
from pathlib import Path
from typing import Optional

from . import files, tcgdex
from .problem import Problem

REPOSITORY = "https://github.com/frankbille/kortopia"
# The commit of the app whose cardtool is used. To move to a newer one, change this line: the next import builds it, and if it makes
# fingerprints another way, all are made again.
COMMIT = "b750e38408173d06dea7c7f2e1d0abe8f7b054137c544f9877f38d6501a802b6"

SET = 100  # pictures. The tool keeps what it made of every whole set when it ends on a fault
MOST_UNREADABLE = 10  # pictures in one go. More than that isn't the pictures' fault
HEADER = struct.Struct("<4I")  # of a .prints file: what it is, its version, rows and dim
MAGIC = 0x5452504B
# The size of TCGdex's pictures. The app scales all others to it before cardtool sees them, whatever their shape, so that is a part of the method:
# without it they are sharper than TCGdex's, and their fingerprints are further from the app's (0.93 alike, and 0.99 with it).
WIDTH, HEIGHT = 600, 825
SCALED_AT_A_TIME = 50
HINT = "Apple's command line tools, or Xcode, must be version 26 or newer. System Settings > General > Software Update has them"

# Cards that had no picture anywhere, and that have none as long as their source doesn't give it. They are printed with the same artwork as other cards,
# so until then the scanner compares them with those cards' pictures. Without this it takes such a card for the other one, or doesn't know it at all.
BORROWED = {f"en/30th-c-{number:03}": [f"en/{original}"] for number, original in tcgdex.REPRINT_OF["30th-c"].items()}
BORROWED.update({
    # There are two originals of these, and the app compares with both.
    "en/30th-c-021": ["en/bw3-92", "en/bw3-101"],
    "en/30th-c-023": ["en/xy5-106", "en/xy5-156"],
    "en/mep-120": ["en/mep-028"],
})


def wanted(card: str, large: dict) -> list:
    """The pictures that a card is to have fingerprints of. `large` is card -> checksum of its large picture."""
    if card in large:
        return [large[card]]  # Its own picture wins over a borrowed one.
    return list(dict.fromkeys(large[other] for other in BORROWED.get(card, []) if other in large))


def as_the_app_has_them(pictures: dict, folder: Path) -> dict:
    """Checksum -> file: TCGdex's own as they are, and the others scaled to the same size. One that can't be scaled is missing."""
    ready, others = {}, []
    for checksum, path in pictures.items():
        with open(path, "rb") as f:
            if f.read(4) == b"RIFF":  # Only TCGdex gives WebP.
                ready[checksum] = path
            else:
                others.append((checksum, path.resolve()))
    folder.mkdir()

    def scale(some: list) -> None:
        # The names stay as they are. It goes on after a picture that it can't read, and then that one isn't there.
        subprocess.run(["sips", "-s", "format", "jpeg", "-s", "formatOptions", "90", "--resampleHeightWidth", str(HEIGHT), str(WIDTH),
                        *(str(path) for _, path in some), "--out", str(folder)], capture_output=True)

    with concurrent.futures.ThreadPoolExecutor(4) as pool:
        list(pool.map(scale, (others[start:start + SCALED_AT_A_TIME] for start in range(0, len(others), SCALED_AT_A_TIME))))
    ready.update({checksum: folder / path.name for checksum, path in others if (folder / path.name).exists()})
    return ready


class Tool:
    def __init__(self, folder: Path, say):
        self.say = say
        self.all = folder / "cardtool"
        self.here, self.work = self.all / COMMIT[:12], self.all / "work"
        self.binary, self._method = self.here / "cardtool", self.here / "method"

    @property
    def ready(self) -> bool:
        return self.binary.is_file() and self._method.is_file()

    @property
    def method(self) -> str:
        return self._method.read_text().strip()

    def can_be_made(self) -> Optional[str]:
        """Why it can't be built here, or None if it can."""
        if sys.platform != "darwin":
            return "it takes a Mac to make them"
        # git and swift aren't asked: without Apple's tools they open a window.
        try:
            found = subprocess.run(["xcode-select", "-p"], capture_output=True).returncode == 0
        except OSError:
            found = False
        return None if found else "Apple's command line tools aren't installed (xcode-select --install)"

    def make(self) -> None:
        self.say(f"Building the app's cardtool, commit {COMMIT[:12]}. That is done once, and takes up to a minute.")
        try:
            self._empty_work()
            source = self.work / "src"
            source.mkdir()
            self._step(self.work, "git", "init", "-q", "--object-format=sha256", "src")
            self._step(source, "git", "fetch", "-q", "--depth", "1", "--filter=blob:none", REPOSITORY, COMMIT)
            self._step(source, "git", "sparse-checkout", "set", "Packages/CardScanner")
            self._step(source, "git", "checkout", "-q", "FETCH_HEAD")
            self._step(self.work, "swift", "build", "-c", "release", "--package-path", "src/Packages/CardScanner", "--product", "cardtool", hint=HINT)
            self.here.mkdir(parents=True, exist_ok=True)
            self._method.unlink(missing_ok=True)
            os.replace(source / "Packages/CardScanner/.build/release/cardtool", self.binary)
            # A set without cards is enough for the tool to say how it makes them.
            code, errors = self._index([[]])
            if code:
                raise _not_built(errors or f"it ended with code {code}")
            made = json.loads((self.work / "CardData/pictures/0000.json").read_bytes())
            # Written last, so that a build that was stopped is never taken for a whole one.
            files.write(self._method, _method_of(made).encode())
            for other in self.all.iterdir():
                if other != self.here:
                    shutil.rmtree(other, ignore_errors=True)
        except (OSError, ValueError, KeyError, TypeError) as e:
            raise _not_built(str(e)) from None
        finally:
            shutil.rmtree(self.work, ignore_errors=True)

    def _step(self, folder: Path, *command: str, hint: str = "") -> None:
        done = subprocess.run(command, cwd=folder, capture_output=True, text=True, errors="replace",
                              env={**os.environ, "GIT_TERMINAL_PROMPT": "0"})
        if done.returncode:
            raise _not_built(done.stderr.strip() + "\n" + done.stdout.strip(), hint)

    def fingerprints(self, pictures: dict) -> tuple:
        """`pictures` is checksum -> file. Gives checksum -> fingerprint, and the checksums of the pictures that couldn't be read."""
        if not pictures:
            return {}, []
        try:
            self._empty_work()
            images = self.work / "images"
            images.mkdir()
            ready = as_the_app_has_them(pictures, self.work / "scaled")
            for checksum, path in ready.items():
                (images / f"{checksum}.high.webp").symlink_to(path.resolve())
            unread = [checksum for checksum in pictures if checksum not in ready]
            if len(unread) > MOST_UNREADABLE:
                raise Problem(f"{len(unread)} pictures couldn't be scaled for the app's cardtool, so no fingerprints were made of them")
            asked = sorted(ready)
            sets = [asked[start:start + SET] for start in range(0, len(asked), SET)]
            while True:
                code, errors = self._index(sets)
                if not code:
                    break
                # The tool names the picture it couldn't read. It is left out, and what was made is kept.
                bad = [c for c in dict.fromkeys(re.findall("[0-9a-f]{64}", errors)) if c in pictures and c not in unread]
                if not bad or len(unread) + len(bad) > MOST_UNREADABLE:
                    raise _failed(errors.strip()[-300:] or f"it ended with code {code}")
                unread += bad
                sets = [[c for c in one if c not in bad] for one in sets]
            return self._read(sets), unread
        except OSError as e:
            raise _failed(str(e)) from None
        finally:
            shutil.rmtree(self.work, ignore_errors=True)

    def _empty_work(self) -> None:
        shutil.rmtree(self.work, ignore_errors=True)
        self.work.mkdir(parents=True)

    def _index(self, sets: list) -> tuple:
        """Runs `cardtool index` on sets of pictures. Gives its exit code, and what it said had gone wrong."""
        catalogs = self.work / ".build/catalog"
        catalogs.mkdir(parents=True, exist_ok=True)
        (self.work / "CardData").mkdir(exist_ok=True)
        # To the tool, a picture is a card of its own, and its checksum is the card's id.
        files.write_json(catalogs / "pictures.json", {"language": "pictures", "sets": [
            {"id": f"{number:04}", "name": "", "releaseDate": "", "official": 0,
             "cards": [{"id": c, "name": "", "number": "", "refs": [c], "versions": []} for c in one]}
            for number, one in enumerate(sets)]})
        # Vision fails when several programs use it at once. The tool takes turns by a lock in its shared folder, so ours is the app's.
        app = Path(os.environ.get("KORTOPIA_SHARED") or "~/Library/Application Support/Kortopia").expanduser()
        lock = self.work / ".lock"
        if app.is_dir() and not lock.is_symlink():
            lock.symlink_to(app.resolve() / ".lock")
        environment = {**os.environ, "KORTOPIA_SHARED": str(self.work.resolve()), "KORTOPIA_CARDDATA": str((self.work / "CardData").resolve())}
        with open(self.work / "errors.txt", "w+b") as errors:
            process = subprocess.Popen([str(self.binary.resolve()), "index"], cwd=self.work, env=environment,
                                       stdout=subprocess.PIPE, stderr=errors, text=True, errors="replace")
            try:
                with process.stdout:
                    for line in process.stdout:
                        if line.startswith("waiting"):
                            self.say("Waiting: another program uses the app's scanner tool")
                process.wait()
            finally:
                if process.poll() is None:
                    process.kill()
                    process.wait()
            errors.seek(0)
            return process.returncode, errors.read().decode(errors="replace")

    def _read(self, sets: list) -> dict:
        """Checksum -> fingerprint, from what the tool wrote. Anything that isn't as it should be is refused."""
        result: dict = {}
        method = self.method
        for number, asked in enumerate(sets):
            path = self.work / f"CardData/pictures/{number:04}"
            try:
                made = json.loads(path.with_suffix(".json").read_bytes())
                prints = path.with_suffix(".prints").read_bytes()
                if _method_of(made) != method:
                    raise _failed(f"it made them the way {_method_of(made)}, not {method}")
                refs = [ref for card in made["cards"] for ref in card["refs"]]
                magic, version, rows, dim = HEADER.unpack_from(prints)
                size = dim * 4
                if (magic, version, rows) != (MAGIC, 1, len(refs)) or not dim or len(prints) != HEADER.size + rows * size or sorted(refs) != asked:
                    raise _failed("what it wrote isn't whole, or isn't what it should be")
            except (ValueError, KeyError, TypeError, struct.error) as e:
                raise _failed(f"what it wrote can't be read ({e})") from None
            for row, ref in enumerate(refs):
                result[ref] = prints[HEADER.size + row * size:HEADER.size + (row + 1) * size]
        return result


def _method_of(made: dict) -> str:
    return f"vision{int(made['visionRevision'])}-crop{int(made['geometry'])}"


def _not_built(why: str, hint: str = "") -> Problem:
    return Problem(f"Building the app's cardtool didn't work: {why.strip()[-300:]}" + (f"\n{hint}" if hint else ""))


def _failed(why: str) -> Problem:
    return Problem(f"The app's cardtool couldn't make fingerprints: {why}. Run the import again")
