"""Asking politely, and what never goes out or into a message. Everything here is invented."""
import socket
import threading
import time
import unittest

from kortopia_sync.problem import Problem
from kortopia_sync.server import Server
from kortopia_sync.web import Refused, Site

from .pretend import KEY, PretendWeb


def closed_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def in_turn(*answers):
    """Each request gets the next answer, and then the last one again."""
    left = list(answers)
    return lambda handler: left.pop(0) if len(left) > 1 else left[0]


OK = (200, {}, b"all of it")


class Asking(unittest.TestCase):
    def setUp(self):
        self.web = PretendWeb()
        self.addCleanup(self.web.close)
        self.waits = []

    def site(self, **options):
        site = Site(self.web.url, **options)
        site._sleep = self.waits.append  # nothing really waits
        return site

    def test_tries_again_after_a_dropped_connection(self):
        self.web.paths["/a"] = in_turn(None, OK)
        self.assertEqual(self.site().ask("/a").data, b"all of it")
        self.assertEqual(len(self.web.requests), 2)

    def test_503_with_retry_after(self):
        self.web.paths["/a"] = in_turn((503, {"Retry-After": "7"}, b""), OK)
        self.assertEqual(self.site().ask("/a").status, 200)
        self.assertIn(7.0, self.waits)

    def test_gives_up_when_busy(self):
        self.web.paths["/a"] = (503, {}, b"")
        with self.assertRaises(Refused):
            self.site(attempts=3).ask("/a")
        self.assertEqual(len(self.web.requests), 3)

    def test_gives_up_at_once_when_asked_to_wait_for_hours(self):
        self.web.paths["/a"] = (429, {"Retry-After": "7200"}, b"")
        with self.assertRaises(Refused):
            self.site().ask("/a")
        self.assertEqual(len(self.web.requests), 1)

    def test_gives_up_without_a_connection(self):
        site = Site(f"http://127.0.0.1:{closed_port()}", patience=0)
        with self.assertRaisesRegex(Problem, "No connection"):
            site.ask("/a")

    def test_404_is_not_tried_again(self):
        self.assertEqual(self.site().ask("/nothing").status, 404)
        self.assertEqual((len(self.web.requests), self.waits), (1, []))

    def test_with_nothing_worth_asking_again_for_it_is_one_request(self):
        for status in (503, 429):
            with self.subTest(status):
                self.web.requests.clear()
                self.web.paths["/a"] = (status, {"Retry-After": "1"}, b"")
                self.assertEqual(self.site(busy=(), patience=0).ask("/a").status, status)
                self.assertEqual((len(self.web.requests), self.waits), (1, []))

    def test_cut_off_body_is_tried_again(self):
        self.web.paths["/a"] = in_turn((200, {"Content-Length": "9"}, b"all "), OK)
        self.assertEqual(self.site().ask("/a").data, b"all of it")
        self.assertEqual(len(self.web.requests), 2)

    def test_always_cut_off_is_an_error(self):
        self.web.paths["/a"] = (200, {"Content-Length": "9"}, b"all ")
        with self.assertRaises(Problem):
            self.site(patience=10).ask("/a")
        self.assertGreater(len(self.web.requests), 1)

    def test_says_nothing_else_than_the_name(self):
        self.web.paths["/a"] = OK
        self.site().ask("/a")
        headers = self.web.requests[0][2]
        self.assertEqual(headers["User-Agent"], "kortopia-sync")
        self.assertEqual(set(headers), {"Host", "User-Agent", "Accept-Encoding"})

    def test_pause_between_requests_of_all_threads(self):
        times = []
        self.web.paths["/a"] = lambda handler: times.append(time.monotonic()) or OK
        site = Site(self.web.url, pause=0.05)
        threads = [threading.Thread(target=site.ask, args=("/a",)) for _ in range(5)]
        start = time.monotonic()
        for t in threads:
            t.start()
        for t in threads:
            t.join()
        self.assertEqual(len(times), 5)
        self.assertGreaterEqual(max(times) - start, 0.19)


class TheKey(unittest.TestCase):
    def test_http_only_to_near_names(self):
        for address in ("http://cards.example.org", "http://192.0.2.7:8080", "ftp://localhost", "cards.example.org"):
            with self.subTest(address=address), self.assertRaisesRegex(Problem, "https"):
                Server(address, KEY)
        for address in ("https://cards.example.org", "http://localhost:8080", "http://127.0.0.1", "http://kortopia:3000"):
            Server(address, KEY)

    def test_never_in_an_error_message(self):
        web = PretendWeb()
        self.addCleanup(web.close)
        secret = "kpk_verysecret"
        answers = [(401, {}, b""), (403, {}, b""), (302, {"Location": "http://elsewhere.invalid/"}, b""),
                   (500, {}, b""), (404, {}, b"<html>"), (200, {"Content-Encoding": "gzip"}, b"not gzip")]
        messages = []
        for answer in answers:
            web.paths["/api/v1/ingest/cards"] = answer
            server = Server(web.url, secret, patience=0)
            server.site.attempts = 1
            with self.assertRaises(Problem) as caught:
                list(server.cards())
            messages.append(str(caught.exception))
        with self.assertRaises(Problem) as caught:
            list(Server(f"http://127.0.0.1:{closed_port()}", secret, patience=0).cards())
        messages.append(str(caught.exception))
        for message in messages:
            self.assertNotIn("verysecret", message)

    def test_a_key_with_a_line_break_is_not_shown(self):
        # Python's own error for this shows the header with the key in it.
        with self.assertRaises(Exception) as caught:
            list(Server(f"http://127.0.0.1:{closed_port()}", "kpk_very\nsecret", patience=0).cards())
        self.assertNotIn("secret", str(caught.exception))


if __name__ == "__main__":
    unittest.main()
