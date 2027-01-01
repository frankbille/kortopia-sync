"""Pretend price files, a pretend web, a pretend PokeInvest and a pretend Kortopia server, all in memory. Everything here is invented."""
from __future__ import annotations

import base64
import datetime
import email.parser
import email.policy
import gzip
import hashlib
import json
import threading
import urllib.parse
import warnings
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

KEY = "kpk_pretend"


def price_file(day: str, products: dict, version: int = 1, category: int = 51) -> bytes:
    """As Cardmarket's. `products` is number -> fields, such as {"trend": 1.5, "low": 0.5, "trend-holo": 3}. A field
    "idCategory" overrides `category`."""
    lines = [{"idProduct": number, "idCategory": category, "avg": None, "low": None, "trend": None, **fields}
             for number, fields in products.items()]
    value = {"version": version, "createdAt": f"{day}T02:41:38+0100", "priceGuides": lines}
    return json.dumps(value, separators=(",", ":")).encode()


def product_list(expansions: dict) -> bytes:
    """As Cardmarket's list of single cards. `expansions` is expansion -> {product: its card, the same number in all languages}."""
    lines = [{"idProduct": number, "name": "Pebblit", "idCategory": 51, "categoryName": "Single", "idExpansion": expansion, "idMetacard": metacard,
              "dateAdded": "2030-06-15 00:00:00"} for expansion, products in expansions.items() for number, metacard in products.items()]
    return json.dumps({"version": 1, "createdAt": "2030-06-15T09:46:20+0100", "products": lines}).encode()


class PretendWeb:
    """A web server on 127.0.0.1. `paths` has path (without the query) -> bytes, or function(handler) -> (status, headers, body),
    or None to drop the connection. A function finds the request's body in handler.body."""

    def __init__(self, paths: dict = None):
        warnings.filterwarnings("ignore", "unclosed", ResourceWarning)  # the program keeps its connections open
        self.paths = dict(paths or {})
        self.requests = []  # (method, path with query, headers as a dict, body)
        web = self

        class Handler(BaseHTTPRequestHandler):
            protocol_version = "HTTP/1.1"

            def do_GET(self):
                web._answer(self)

            do_POST = do_GET

            def log_message(self, *args):
                pass

        self._server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self._server.daemon_threads = True
        self._server.handle_error = lambda *args: None  # the other side hung up
        self.url = f"http://127.0.0.1:{self._server.server_address[1]}"
        threading.Thread(target=self._server.serve_forever, args=(0.01,), daemon=True).start()

    def close(self) -> None:
        self._server.shutdown()
        self._server.server_close()

    def _answer(self, handler) -> None:
        handler.body = handler.rfile.read(int(handler.headers.get("Content-Length") or 0))
        self.requests.append((handler.command, handler.path, dict(handler.headers), handler.body))
        route = self.paths.get(handler.path.split("?")[0], (404, {}, b""))
        if isinstance(route, bytes):
            etag = '"' + hashlib.sha256(route).hexdigest()[:16] + '"'
            same = handler.headers.get("If-None-Match") == etag
            answer = (304 if same else 200, {"ETag": etag}, b"" if same else route)
        else:
            answer = route(handler) if callable(route) else route
        if answer is None:
            handler.close_connection = True
            return
        status, headers, body = answer
        handler.send_response(status)
        for name, value in {"Content-Length": str(len(body)), **headers}.items():
            handler.send_header(name, value)
        handler.end_headers()
        handler.wfile.write(body)
        if int(headers.get("Content-Length", len(body))) != len(body):
            handler.close_connection = True  # cut off


def sold(grader="PSA", grade="10", usd=100.0, sales=5, ago=10, basis="median", **fields) -> dict:
    """What a grade sells for, as in PokeInvest's answers. The newest sale was `ago` days ago."""
    newest = (datetime.datetime.now(datetime.timezone.utc).date() - datetime.timedelta(days=ago)).isoformat()
    return {"basis": basis, "change_vs_previous_window": None, "grade": grade, "grader": grader, "high_usd": usd * 1.5, "low_usd": usd / 2, "median_usd": usd,
            "newest_sale": {"date": newest, "usd": usd}, "sales": sales, "window_days": 90, **fields}


class PretendSource:
    """PokeInvest's `/api/prices/<card>`. `cards` has its id -> {"name", "product", "set_name", "graded"}. As the real one, a product number gives the
    first card with it, and names the others. `used` counts up with each lookup, and `limit` is where it says stop.
    `instead` has what was asked for -> (status, headers, body) or None, for answers that aren't as they should be."""

    KEY = "pk_pretend"

    def __init__(self, web: PretendWeb = None):
        self.web = web or PretendWeb()
        self.url = self.web.url
        self.cards, self.instead, self.asked = {}, {}, []
        self.used, self.limit, self.counts = 0, 500, True  # without `counts`, it doesn't say how many are used
        ask, self.web._answer = self.web._answer, self._answer
        self._others = ask

    def card(self, id_: str, name: str, product: str, *graded, set_name="Pokemon Moss Hollow") -> None:
        self.cards[id_] = {"name": name, "product": product, "set_name": set_name, "graded": list(graded)}

    def close(self) -> None:
        self.web.close()

    def _answer(self, handler) -> None:
        path = handler.path.split("?")[0]
        if path.startswith("/api/prices/"):
            self.web.paths[path] = lambda handler: self._prices(handler, path.rsplit("/", 1)[1])
        self._others(handler)

    def _prices(self, handler, by: str):
        if handler.headers.get("X-API-Key") != self.KEY:
            return _json(401, {"error": "api key not recognised"})
        self.asked.append(by)
        headers = lambda: {"X-Calls-Used": str(self.used), "X-Calls-Limit": str(self.limit)} if self.counts else {}
        if self.used >= self.limit:
            return 429, headers(), b'{"error": "monthly limit reached"}'
        self.used += 1
        if by in self.instead:
            return self.instead[by]
        same = [id_ for id_, c in self.cards.items() if by in (id_, c["product"])]
        if not same:
            return 404, headers(), json.dumps({"error": "card not found", "id": by}).encode()
        id_, c = same[0], self.cards[same[0]]
        others = [{"name": o["name"], "pokeinvest_id": i} for i, o in self.cards.items() if i != id_ and o["product"] == c["product"]]
        value = {"pokeinvest_id": id_, "name": c["name"], "set_name": c["set_name"], "tcgplayer_id": c["product"], "currency": "USD", "ungraded": {},
                 "graded": c["graded"], **({"other_printings": others} if others else {})}
        return 200, headers(), json.dumps(value).encode()


class PretendServer:
    """The Kortopia server's delivery API. Give `url` and KEY to kortopia_sync.server.Server.

    sets, cards: id -> line (a removed one is {"id", "removed": True}). images: (card, size) -> (content, derived).
    prices: (source, currency, day) -> {(card, version): (market, low)}. deliveries: (kind, query, lines) of every POST.
    fingerprints: (method, card) -> [(picture, data)], for the ways in `methods`.
    graded: the (card, version, company, grade) that somebody has, or None for a server from before that. graded_prices: day -> {the same: market}.
    """

    def __init__(self, web: PretendWeb = None):
        self.web = web or PretendWeb()
        self.url = self.web.url
        self.sets, self.cards, self.images, self.prices, self.deliveries = {}, {}, {}, {}, []
        self.fingerprints, self.methods = {}, {"vision2-crop1"}
        self.graded, self.graded_prices = [], {}
        self.refuse = set()  # (card, version) of price lines that are not taken, or (card, version, company, grade)
        self._lock = threading.Lock()
        for kind in ("sets", "cards", "images", "prices", "fingerprints"):
            self.web.paths[f"/api/v1/ingest/{kind}"] = self._route(kind)
        self.web.paths["/api/v1/ingest/graded-cards"] = self._route("graded-cards")
        self.web.paths["/api/v1/ingest/graded-prices"] = self._route("graded-prices")

    def close(self) -> None:
        self.web.close()

    def shown(self, card: str, version: str = "normal"):
        """As the real one: the row of the newest day that has one, also when it says that there is no price."""
        rows = [(day, rows[card, version]) for (_, _, day), rows in self.prices.items() if (card, version) in rows]
        value = max(rows)[1] if rows else None
        return None if value == (None, None) else value

    def shown_graded(self, card: str, version: str, company: str, grade: str):
        """The price of the newest day that says something about it."""
        rows = [(day, rows[card, version, company, grade]) for day, rows in self.graded_prices.items() if (card, version, company, grade) in rows]
        return max(rows)[1] if rows else None

    def _graded_prices(self, query: dict, lines: list):
        if (query["source"], query["currency"]) != ("pokeinvest", "USD"):
            return _json(400, {"code": "invalid"})
        refused, changes, counts = [], {}, {"added": 0, "changed": 0, "unchanged": 0}
        old = self.graded_prices.get(query["day"], {})
        for number, line in enumerate(lines, 1):
            key = (line["card"], line["version"], line["company"], line["grade"])
            if "removed" in self.cards.get(line["card"], {"removed": True}) or key in self.refuse:
                refused.append({"line": number, "id": line["card"], "code": "invalid", "detail": "There is no such thing"})
                continue
            counts["added" if key not in old else "unchanged" if old[key] == line.get("market") else "changed"] += 1
            changes[key] = line.get("market")
        code = "too_many_refused" if len(refused) > len(lines) * 0.1 else None
        if not code:
            self.graded_prices.setdefault(query["day"], {}).update(changes)
        return _delivery(code, counts, 0, refused)

    def _route(self, kind: str):
        def answer(handler):
            if handler.headers.get("Authorization") != "Bearer " + KEY:
                return _json(401, {"code": "unauthorized"})
            query = dict(urllib.parse.parse_qsl(urllib.parse.urlsplit(handler.path).query))
            with self._lock:
                if kind == "fingerprints" and query.get("method") not in self.methods:
                    return _json(404, {"code": "not_found"})
                if kind.startswith("graded") and self.graded is None:
                    return _json(404, {"code": "not_found"})
                if handler.command == "GET":
                    return self._list(handler, kind, query)
                if kind == "images":
                    return self._images(handler)
                body = handler.body
                if handler.headers.get("Content-Encoding") == "gzip":
                    body = gzip.decompress(body)
                lines = [json.loads(line) for line in body.splitlines() if line.strip()]
                self.deliveries.append((kind, query, lines))
                return self._graded_prices(query, lines) if kind == "graded-prices" else self._save(kind, query, lines)
        return answer

    def _list(self, handler, kind: str, query: dict):
        if kind == "fingerprints":
            lines = [{"card": card, "pictures": [picture for picture, _ in value]}
                     for (method, card), value in self.fingerprints.items() if method == query["method"]]
        elif kind == "images":
            lines = [{"card": card, "size": size, "sha256": hashlib.sha256(data).hexdigest(), "derived": derived}
                     for (card, size), (data, derived) in self.images.items()]
        elif kind == "graded-cards":
            lines = [dict(zip(("card", "version", "company", "grade"), key)) for key in self.graded]
        else:
            lines = list(getattr(self, kind).values())
        data = "".join(json.dumps(line) + "\n" for line in lines).encode()
        if "gzip" in handler.headers.get("Accept-Encoding", ""):
            return 200, {"Content-Encoding": "gzip"}, gzip.compress(data, 1)
        return 200, {}, data

    def _save(self, kind: str, query: dict, lines: list):
        refused, changes, removed, counts = [], {}, 0, {"added": 0, "changed": 0, "unchanged": 0}
        if kind == "fingerprints":
            return self._fingerprints(query["method"], lines)
        if kind == "prices":
            if query["day"] > (datetime.date.today() + datetime.timedelta(days=1)).isoformat():
                return _json(400, {"code": "invalid"})
            where = (query["source"], query["currency"], query["day"])
            old = self.prices.get(where, {})
        else:
            old = getattr(self, kind)
        for number, line in enumerate(lines, 1):
            if kind == "prices":
                key, value = (line["card"], line["version"]), (line.get("market"), line.get("low"))
                code = None if "removed" not in self.cards.get(line["card"], {"removed": True}) else "unknown_card"
                code = "invalid" if key in self.refuse else code
            else:
                key, value = line["id"], line
                code = "unknown_set" if kind == "cards" and not line.get("removed") and line.get("set") not in self.sets else None
            if code:
                refused.append({"line": number, "id": line.get("card") or line.get("id"), "code": code, "detail": "There is no such thing"})
                continue
            if kind != "prices" and line.get("removed"):
                if key in old and not old[key].get("removed"):
                    removed += 1
                    changes[key] = {"id": key, "removed": True}
                else:
                    counts["unchanged"] += 1
                continue
            counts["added" if key not in old else "unchanged" if old[key] == value else "changed"] += 1
            changes[key] = value
        code = None
        if len(refused) > len(lines) * 0.1 or refused and query.get("strict") == "true":
            code = "too_many_refused"
        elif kind != "prices" and removed > int(query.get("allowRemovals", 100)):
            code = "too_many_removals"
        if not code:
            if kind == "prices":
                self.prices.setdefault(where, {}).update(changes)
            else:
                old.update(changes)
        return _delivery(code, counts, removed, refused)

    def _fingerprints(self, method: str, lines: list):
        refused, changes, counts = [], {}, {"added": 0, "changed": 0, "unchanged": 0}
        for number, line in enumerate(lines, 1):
            value = [(f["picture"], base64.b64decode(f["data"])) for f in line["fingerprints"]]
            code = "unknown_card" if "removed" in self.cards.get(line["card"], {"removed": True}) else None
            code = code or ("invalid" if any(len(data) != 3072 for _, data in value) else None)
            if code:
                refused.append({"line": number, "id": line["card"], "code": code, "detail": "No"})
                continue
            old = self.fingerprints.get((method, line["card"]))
            counts["added" if old is None else "unchanged" if old == value else "changed"] += 1
            changes[method, line["card"]] = value
        code = "too_many_refused" if len(refused) > len(lines) * 0.1 else None
        if not code:
            self.fingerprints.update(changes)
        return _delivery(code, counts, 0, refused)

    def _images(self, handler):
        head = b"Content-Type: " + handler.headers["Content-Type"].encode() + b"\r\n\r\n"
        parts = list(email.parser.BytesParser(policy=email.policy.HTTP).parsebytes(head + handler.body).iter_parts())
        refused, counts, names = [], {"added": 0, "changed": 0, "unchanged": 0}, []
        for number, part in enumerate(parts, 1):
            size, card = part.get_param("name", header="content-disposition").split(":", 1)
            data = part.get_payload(decode=True)
            names.append((size, card))
            picture = data.startswith((b"\xff\xd8\xff", b"\x89PNG")) or data[:4] == b"RIFF" and data[8:12] == b"WEBP"
            if card not in self.cards or self.cards[card].get("removed") or not picture:
                refused.append({"line": number, "id": card, "code": "not_an_image" if not picture else "unknown_card", "detail": "No"})
                continue
            old = self.images.get((card, size))
            counts["added" if not old else "unchanged" if old[0] == data else "changed"] += 1
            self.images[card, size] = (data, False)
            if size == "large" and self.images.get((card, "small"), (None, True))[1]:
                self.images[card, "small"] = (b"small of " + data, True)
        self.deliveries.append(("images", {}, names))
        return _delivery("too_many_refused" if len(refused) > len(parts) * 0.1 else None, counts, 0, refused)


def _json(status: int, value: dict):
    return status, {"Content-Type": "application/json"}, json.dumps(value).encode()


def _delivery(code, counts: dict, removed: int, refused: list):
    if code:
        counts, removed = dict.fromkeys(counts, 0), 0
    value = {"saved": not code, **counts, "removed": removed, "refusedCount": len(refused), "refused": refused[:100]}
    return _json(422 if code else 200, {**value, **({"code": code} if code else {})})
