"""Files that are whole or not there at all, whenever the program is stopped, and the lock that lets one run at a time use a folder."""
from __future__ import annotations

import fcntl
import gzip
import json
import os
import zlib
from pathlib import Path
from typing import Any

from .problem import Problem


def write(path: Path, data: bytes) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    part = path.with_name(path.name + ".part")
    with open(part, "wb") as f:
        f.write(data)
        f.flush()
        os.fsync(f.fileno())
    os.replace(part, path)


def write_json(path: Path, value: Any) -> None:
    data = json.dumps(value, ensure_ascii=False, separators=(",", ":")).encode()
    write(path, gzip.compress(data, 6, mtime=0) if path.suffix == ".gz" else data)


def read_json(path: Path, otherwise: Any) -> Any:
    """What is lost or broken here only means that something is fetched or sent once more."""
    try:
        data = path.read_bytes()
        return json.loads(gzip.decompress(data) if path.suffix == ".gz" else data)
    except (OSError, EOFError, ValueError, zlib.error):
        return otherwise


def lock(folder: Path):
    """Held until the program ends, however it ends."""
    try:
        folder.mkdir(parents=True, exist_ok=True)
        held = open(folder / ".lock", "w")
    except OSError as e:
        raise Problem(f"Can't write in the folder {folder}: {e.strerror}") from None
    try:
        fcntl.flock(held, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except BlockingIOError:
        raise Problem("Another run is using the folder. Wait until it is done") from None
    return held
