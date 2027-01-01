"""Fetching politely: few requests at a time, a pause between them, and backing off when told to."""
from __future__ import annotations

import http.client
import ssl
import threading
import time
import urllib.parse
from email.utils import parsedate_to_datetime
from typing import Iterable, NamedTuple, Optional

from .problem import Problem

USER_AGENT = "kortopia-sync"  # Says nothing about who runs it.
LONGEST_WAIT = 15 * 60
BUSY = {408, 429, 500, 502, 503, 504}


class Answer(NamedTuple):
    status: int
    headers: http.client.HTTPMessage
    data: bytes


class Refused(Problem):
    """The other side doesn't want more requests from us now, or can't be reached."""


class Site:
    """One web address with a few connections that are kept open. Threads can share it."""

    def __init__(self, address: str, pause: float = 0, patience: float = 300, headers: Optional[dict] = None,
                 attempts: int = 8, timeout: float = 60, busy: Iterable[int] = BUSY):
        parts = urllib.parse.urlsplit(address)
        self.address, self.host, self.path = address, parts.hostname, parts.path.rstrip("/")
        self.secure, self.port = parts.scheme == "https", parts.port
        self.pause, self.patience, self.attempts, self.timeout = pause, patience, attempts, timeout
        self.busy = frozenset(busy)  # the answers that are worth asking again for. With none and no patience, each `ask` is exactly one request
        self.headers = {"User-Agent": USER_AGENT, **(headers or {})}
        self.sent = self.received = self.requests = 0
        self._own = threading.local()
        self._lock = threading.Lock()
        self._next = 0.0
        self._stopped = threading.Event()

    def stop(self) -> None:
        """Nobody waits any longer, whatever for."""
        self._stopped.set()

    def ask(self, path: str, headers: Optional[dict] = None, method: str = "GET", body: Optional[bytes] = None) -> Answer:
        """Tries again when the connection fails or the other side is busy. Other answers are the caller's to judge.

        A lost connection is waited for as long as `patience` says. A Mac's clock for this stands still while it sleeps.
        """
        lost_since, wait, busy = None, 1.0, 0
        while True:
            self._take_turn()
            try:
                answer = self._ask_once(path, headers or {}, method, body)
            except (OSError, http.client.HTTPException) as e:
                self._close()
                if isinstance(e, ssl.SSLCertVerificationError):
                    raise Problem(f"{self.host} can't prove who it is: {e.verify_message}") from None
                lost_since = lost_since or time.monotonic()
                if time.monotonic() - lost_since + wait > self.patience:
                    raise Refused(f"No connection to {self.host} ({_reason(e)})") from None
            else:
                if answer.status not in self.busy:
                    return answer
                busy += 1
                asked = _retry_after(answer.headers.get("Retry-After"))
                if busy >= self.attempts or asked is not None and asked > LONGEST_WAIT:
                    raise Refused(f"{self.host} is busy or has a fault (it answered {answer.status})")
                lost_since = None
                wait = max(wait, asked or 0)
                if answer.status in (429, 503):
                    with self._lock:  # Everybody waits, not only this thread.
                        self._next = max(self._next, time.monotonic() + wait)
            self._sleep(min(wait, self.patience))
            wait = min(max(wait, 1) * 2, 60)

    def _take_turn(self) -> None:
        with self._lock:
            now = time.monotonic()
            turn = max(now, self._next)
            self._next = turn + self.pause
        if turn > now:
            self._sleep(turn - now)
        if self._stopped.is_set():
            raise Problem("Stopped")

    def _sleep(self, seconds: float) -> None:
        self._stopped.wait(seconds)

    def _ask_once(self, path: str, headers: dict, method: str, body: Optional[bytes]) -> Answer:
        connection = getattr(self._own, "connection", None)
        if connection is None:
            kind = http.client.HTTPSConnection if self.secure else http.client.HTTPConnection
            connection = self._own.connection = kind(self.host, self.port, timeout=self.timeout)
        connection.request(method, self.path + path, body, {**self.headers, **headers})
        response = connection.getresponse()
        data = response.read()  # Fails if the answer is cut off, so half an answer never looks like a whole one.
        if response.will_close or self.headers.get("Connection") == "close":
            self._close()
        with self._lock:
            self.requests += 1
            self.received += len(data)
            self.sent += len(body or b"")
        return Answer(response.status, response.headers, data)

    def _close(self) -> None:
        connection = getattr(self._own, "connection", None)
        if connection is not None:
            connection.close()
            self._own.connection = None


def _retry_after(value: Optional[str]) -> Optional[float]:
    if not value:
        return None
    try:
        return max(0.0, float(value))
    except ValueError:
        pass
    try:
        return max(0.0, parsedate_to_datetime(value).timestamp() - time.time())
    except (TypeError, ValueError):
        return None


def _reason(e: Exception) -> str:
    return getattr(e, "strerror", None) or str(e) or type(e).__name__
