"""A folder of cards collected by hand, written from a small description. Everything in it is invented, and the pictures are drawn here."""
from __future__ import annotations

import hashlib
import json
import struct
import zlib
from pathlib import Path

SPECIES = {"MOSS1C": "苔石兽", "FERN1C": "蕨尾鼠"}
SET_NAMES = {"MOSS1C": "苔石洞", "FERN1C": "蕨叶谷"}


def name_of(code: str, number: str) -> str:
    """Each set has its own names, so that two sets don't seem to be one."""
    return SPECIES.get(code, "露珠鸟") + (str(int(number)) if number.isdigit() else "")


def png(width: int = 300, shade: int = 100, height: int = 4) -> bytes:
    """With transparent corners. Not packed, so that it is large enough to be taken for a picture."""
    def chunk(kind, data):
        return struct.pack(">I", len(data)) + kind + data + struct.pack(">I", zlib.crc32(kind + data))

    colour = shade.to_bytes(3, "big") + b"\xff"
    edge = b"\0" + bytes(4) + colour * (width - 2) + bytes(4)
    middle = b"\0" + colour * width
    rows = edge + middle * (height - 2) + edge
    return b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", width, height, 8, 6, 0, 0, 0)) + chunk(b"IDAT", zlib.compress(rows, 0)) + chunk(b"IEND", b"")


class Cards:
    def __init__(self, path: Path, language: str = "zh-cn"):
        self.path, self.language = path, language
        path.mkdir()
        self.about()

    def about(self, **sets) -> None:
        """Writes collected-sets.json. `sets` is code -> what is said about it."""
        self.write("collected-sets.json", json.dumps({"language": self.language, "sets": sets}, ensure_ascii=False))

    def write(self, name: str, content) -> None:
        (self.path / name).write_bytes(content.encode() if isinstance(content, str) else content)

    def card(self, number: str = "001", code: str = "MOSS1C", name: str = None, file: str = None, width: int = 300, shade: int = None,
             picture: bytes = None, **fields) -> str:
        """Writes a card and its picture, and gives the name of its file. `picture` b"" writes no picture."""
        file = file or f"{code}-{number}"
        if picture is None:
            shade = int(hashlib.sha256(f"{code} {number}".encode()).hexdigest()[:6], 16) if shade is None else shade
            picture = png(width, shade)
        if picture:
            self.write(file + ".png", picture)
        value = {"set_id": code, "set_name": SET_NAMES.get(code, "露珠湾"), "set_card_number_count": 0, "card_number": number,
                 "card_name": name or name_of(code, number), "card_name_en": "Pebblit", "rarity": "C", "versions": [], "image_name": file + ".png", **fields}
        self.write(file + ".json", json.dumps(value, ensure_ascii=False))
        return file + ".json"

    def remove(self, number: str, code: str = "MOSS1C") -> None:
        for ending in (".json", ".png"):
            (self.path / f"{code}-{number}{ending}").unlink()

    def as_it_is(self) -> dict:
        return {p.name: (p.read_bytes(), p.stat().st_mtime_ns) for p in self.path.iterdir()}
