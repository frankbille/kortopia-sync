"""The Kortopia server's API for delivering, as in its docs/API.md. Everything here can be sent twice without harm."""
from __future__ import annotations

import gzip
import io
import json
import uuid
import zlib
from typing import Iterable, Iterator, NamedTuple, Optional
from urllib.parse import urlencode, urlsplit

from .problem import Problem
from .web import Site


class Delivery(NamedTuple):
    added: int
    changed: int
    unchanged: int
    removed: int
    refused: list  # what the server didn't take: [{"id", "code", "detail"}], the first 100
    refused_count: int


class TooManyRefused(Problem):
    """More than a tenth of the lines, and then the server saves none."""

    def __init__(self, text: str, refused: list, count: int):
        super().__init__(text)
        self.refused, self.count = refused, count


class Server:
    def __init__(self, address: str, key: str, patience: float = 300):
        parts = urlsplit(address)
        # The key would be readable on the way. Without a dot it is a name on this machine or in Docker's own network.
        near = parts.hostname in ("localhost", "127.0.0.1", "::1") or "." not in (parts.hostname or ".")
        if parts.scheme != "https" and not (parts.scheme == "http" and near):
            raise Problem("KORTOPIA_SERVER must begin with https://")
        if not key.isascii() or not key.isprintable() or " " in key:  # Python would show the whole key in its own error.
            raise Problem("The sync key has a space, a line break or something else in it that a key never has")
        self.site = Site(address.rstrip("/") + "/api/v1", patience=patience, headers={"Authorization": "Bearer " + key},
                         timeout=300)  # It answers when all is saved, which takes a while for everything at once.

    def sets(self) -> Iterator[dict]:
        return self._list("/ingest/sets")

    def cards(self) -> Iterator[dict]:
        return self._list("/ingest/cards")

    def images(self) -> Iterator[dict]:
        return self._list("/ingest/images")

    def fingerprints(self, method: str) -> Iterator[dict]:
        """Which pictures each card has fingerprints of, made this way."""
        return self._list(f"/ingest/fingerprints?{urlencode({'method': method})}", _no_method(method))

    def deliver_fingerprints(self, method: str, lines: Iterable[dict]) -> Delivery:
        return self._deliver("/ingest/fingerprints", lines, {"method": method}, _no_method(method))

    @property
    def sent(self) -> int:
        """Bytes of all that was delivered, as it was on the way."""
        return self.site.sent

    def deliver_sets(self, lines: Iterable[dict], removals: int = 0) -> Delivery:
        return self._deliver("/ingest/sets", lines, {"allowRemovals": removals})

    def deliver_cards(self, lines: Iterable[dict], removals: int = 0) -> Delivery:
        return self._deliver("/ingest/cards", lines, {"allowRemovals": removals})

    def deliver_prices(self, source: str, currency: str, day: str, lines: Iterable[dict]) -> Delivery:
        return self._deliver("/ingest/prices", lines, {"source": source, "currency": currency, "day": day})

    def graded_cards(self) -> Optional[Iterator[dict]]:
        """Which graded cards somebody has: card, version, company and grade. None if the server is from before there were prices for them."""
        answer = self.site.ask("/ingest/graded-cards", {"Accept-Encoding": "gzip"})
        return None if answer.status == 404 else _lines(answer)

    def deliver_graded_prices(self, source: str, currency: str, day: str, lines: Iterable[dict]) -> Delivery:
        return self._deliver("/ingest/graded-prices", lines, {"source": source, "currency": currency, "day": day})

    def deliver_images(self, files: list[tuple]) -> Delivery:
        """`files` are (size, card, content), at most 200 and 64 MB."""
        boundary = uuid.uuid4().hex
        parts = []
        for number, (size, card, content) in enumerate(files, 1):
            name = f"{size}:{card}".replace("\\", "\\\\").replace('"', '\\"')
            parts.append(f'--{boundary}\r\nContent-Disposition: form-data; name="{name}"; filename="{number}"\r\n\r\n'.encode() + content + b"\r\n")
        body = b"".join(parts) + f"--{boundary}--\r\n".encode()
        return self._post("/ingest/images", body, {"Content-Type": "multipart/form-data; boundary=" + boundary})

    def _list(self, path: str, not_found: Optional[Problem] = None) -> Iterator[dict]:
        answer = self.site.ask(path, {"Accept-Encoding": "gzip"})
        if answer.status == 404 and not_found:
            raise not_found
        yield from _lines(answer)

    def _deliver(self, path: str, lines: Iterable[dict], query: dict, not_found: Optional[Problem] = None) -> Delivery:
        packed = io.BytesIO()
        with gzip.GzipFile(fileobj=packed, mode="wb", compresslevel=6, mtime=0) as out:
            for line in lines:
                out.write(json.dumps(line, ensure_ascii=False, separators=(",", ":")).encode() + b"\n")
        return self._post(f"{path}?{urlencode(query)}", packed.getvalue(), {"Content-Type": "application/x-ndjson", "Content-Encoding": "gzip"}, not_found)

    def _post(self, path: str, body: bytes, headers: dict, not_found: Optional[Problem] = None) -> Delivery:
        answer = self.site.ask(path, headers, "POST", body)
        if answer.status == 404 and not_found:
            raise not_found
        if answer.status not in (200, 422):
            raise _refusal(answer)
        result = _json(answer.data)
        if not result.get("saved"):
            first = "; ".join(f"{r.get('id')}: {r.get('detail')}" for r in result.get("refused", [])[:3])
            text = f"The server saved nothing: {result.get('code')}" + (f" ({first})" if first else "")
            if result.get("code") == "too_many_refused":
                raise TooManyRefused(text, result.get("refused", []), result.get("refusedCount", 0))
            raise Problem(text)
        return Delivery(*(result.get(name, 0) for name in ("added", "changed", "unchanged", "removed")), result.get("refused", []), result.get("refusedCount", 0))


def _lines(answer) -> Iterator[dict]:
    if answer.status != 200:
        raise _refusal(answer)
    # Unpacked as it is read: all cards together are 20 MB of text.
    raw = io.BytesIO(answer.data)
    try:
        with (gzip.open(raw) if answer.headers.get("Content-Encoding") == "gzip" else raw) as lines:
            for line in lines:
                if line.strip():
                    yield json.loads(line)
    except (EOFError, ValueError, OSError, zlib.error):
        raise Problem("The server's list was cut off or isn't what it should be") from None


def _json(data: bytes) -> dict:
    try:
        value = json.loads(data)
    except ValueError:
        value = None
    return value if isinstance(value, dict) else {}


def _no_method(method: str) -> Problem:
    return Problem(f"The server doesn't know fingerprints made the way {method}. Update the server first. No fingerprints were sent")


def _refusal(answer) -> Problem:
    if answer.status == 401:
        return Problem("The server doesn't know the key. Make a new sync key there, and save it as KORTOPIA_SYNC_KEY or in the keychain")
    if answer.status == 403:
        return Problem("The key isn't one that may deliver. It must be a sync key, which begins with kpk_")
    if 300 <= answer.status < 400:
        return Problem("The server's address sends us somewhere else. Is KORTOPIA_SERVER exactly right?")
    code: Optional[str] = _json(answer.data).get("code")
    return Problem(f"The server answered {answer.status}" + (f", {code}" if code else ". Is KORTOPIA_SERVER the address of a Kortopia server?"))
