#!/usr/bin/env python3
"""Tries the image and the import against the Kortopia server's published image. All cards, prices and pictures are invented, and so are their sources.

    scripts/tryout.py [image]       ghcr.io/frankbille/kortopia-sync:try if left out

It needs Docker. The server gets a PostgreSQL database of its own. The script makes containers, a network and a volume of its own, and removes them again.
"""
import base64, datetime, hashlib, json, os, secrets, struct, subprocess, sys, tempfile, time, urllib.error, urllib.request, uuid, zlib
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from http.server import ThreadingHTTPServer  # noqa: E402
from kortopia_sync import __main__ as program, fingerprints, pictures  # noqa: E402
from kortopia_sync.importer import Import  # noqa: E402
from kortopia_sync.server import Server  # noqa: E402
from tests import folder as by_hand, pretend, repository, test_fingerprints  # noqa: E402

IMAGE = sys.argv[1] if len(sys.argv) > 1 else "ghcr.io/frankbille/kortopia-sync:try"
SERVER_IMAGE = "ghcr.io/frankbille/kortopia-server:latest"
DATABASE_IMAGE = "postgres:18-alpine"  # as in the server's docker-compose.yml
NAME = "ksync-tryout-" + secrets.token_hex(3)
TODAY = datetime.date.today()
YESTERDAY = TODAY - datetime.timedelta(days=1)
PASSWORD = secrets.token_hex(16)
DATABASE_PASSWORD = secrets.token_hex(24)


def docker(*args, check=True, **options):
    process = subprocess.Popen(["docker", *args], stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, start_new_session=True, **options)
    try:
        output = process.communicate()
    except KeyboardInterrupt:  # Docker would go on without us, and a container come after it should have been removed.
        process.communicate()
        raise
    done = subprocess.CompletedProcess(process.args, process.returncode, *output)
    if check and done.returncode:
        sys.exit(f"docker {args[0]} failed: {done.stderr or done.stdout}")
    return done


def sync(*args, code=0, says=(), settings=()):
    """Runs a command in the container, as Coolify's scheduled task does."""
    done = docker("exec", *(part for s in settings for part in ("--env", s)), NAME, "kortopia-sync", *args, check=False)
    text = done.stdout + done.stderr
    assert done.returncode == code, f"{args} ended with {done.returncode}, not {code}:\n{text}"
    for part in says:
        assert part in text, f"{args} didn't say {part!r}:\n{text}"
    assert KEY not in text, "the key is in the output"
    return text


def call(path, body=None, key=None):
    request = urllib.request.Request(API + path, None if body is None else json.dumps(body).encode(), {"Content-Type": "application/json"})
    if key:
        request.add_header("Authorization", "Bearer " + key)
    with urllib.request.urlopen(request, timeout=30) as answer:
        return json.load(answer)


def price(card, version):
    found = call(f"/cards/{card}/prices", key=ADMIN)["prices"]
    return next(((p.get("market"), p.get("low"), p["day"]) for p in found if p["version"] == version), None)


def picture(shade):
    """A PNG of 300 x 420, drawn here."""
    rows = b"".join(b"\0" + bytes((shade, x * 255 // 300, y * 255 // 420)[c] for x in range(300) for c in range(3)) for y in range(420))
    chunk = lambda kind, data: struct.pack(">I", len(data)) + kind + data + struct.pack(">I", zlib.crc32(kind + data))
    return b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", 300, 420, 8, 2, 0, 0, 0)) + chunk(b"IDAT", zlib.compress(rows)) + chunk(b"IEND", b"")


def step(text):
    print(f"ok  {text}  ({time.monotonic() - START:.0f} s)", flush=True)


def cards(more=False, moss2=(), japanese=201):
    """What the pretend TCGdex has. Later there is one card more, and then the numbers `moss2` of a set that somebody collected by hand.
    `japanese` is the product that it gives the Japanese card."""
    product = lambda n, graded=None: {"thirdParty": {"cardmarket": n, **({"tcgplayer": graded} if graded else {})}}
    moss = {"1": repository.card("Pebblit", variants=[{"type": "normal", **product(101, 501)}, {"type": "reverse", **product(101, 501)}]),
            "2": repository.card("Fernling", variants=[{"type": "holo", **product(102, 502)}, {"type": "holo", "stamp": ["staff"], **product(102, 503)}])}
    if more:
        moss["3"] = repository.card("Mossback", variants=[{"type": "normal", **product(103)}])
    both = lambda name: {"ja": name + "リ", "zh-tw": name + "貝"}
    return repository.pack([
        repository.series("Hollow", [repository.cards_set("Moss Hollow", "moss1", moss)]),
        repository.series("H", [repository.cards_set("H1", "H1", {"001": repository.card(both("Pebb"), variants=[{"type": "normal", **product(japanese, 601)}])},
                                                     name=both("Moss"))], name=both("Hollow"), asian=True),
        repository.series("K", [repository.cards_set(code, code, {n: repository.card({"zh-cn": by_hand.name_of(code, n)}, illustrator="Test Painter") for n in numbers},
                                                     name={"zh-cn": by_hand.SET_NAMES[code]}) for code, numbers in (("FERN1C", ("001",)), ("MOSS1C", moss2))],
                          name={"zh-cn": "苔"}, asian=True)])


def fingerprints_of(language, method="vision2-crop1"):
    """As the app gets them."""
    found = call(f"/changes/fingerprints?method={method}&language={language}", key=ADMIN)["cards"]
    return {line["card"]: [base64.b64decode(data) for data in line["fingerprints"]] for line in found}


def bring_in(folder, crop=1, fails=None, again=False, languages="en,ja,zh-tw", agree=False):
    """The import, as it runs on a Mac, but with pretend sources and a pretend cardtool."""
    said = []
    tool = fingerprints.Tool(folder, said.append)
    test_fingerprints.install(tool.binary, test_fingerprints.cardtool(crop))
    (tool.here / "method").write_text(f"vision2-crop{crop}")
    options = program.arguments(["import", "--languages", languages, *(["--again"] if again else [])])
    problems = Import(folder, Server(f"http://localhost:{PORT}", MAC_KEY), languages.split(","), options, say=said.append, ask=lambda q: agree).run()
    assert [p for p in problems if fails and fails in p] if fails else not problems, (problems, said)
    return "\n".join(said)


def database():
    """An empty PostgreSQL, set up as in the server's docker-compose.yml. Only the containers in the network can reach it."""
    docker("run", "--detach", "--name", NAME + "-db", "--network", NAME, "--env", "POSTGRES_DB=kortopia", "--env", "POSTGRES_USER=kortopia", "--env", "POSTGRES_PASSWORD",
           "--env", "POSTGRES_INITDB_ARGS=--locale-provider=builtin --builtin-locale=C.UTF-8 --encoding=UTF8", DATABASE_IMAGE,
           env={**os.environ, "POSTGRES_PASSWORD": DATABASE_PASSWORD})
    # With an address, because while it is being set up it only answers on its socket.
    for _ in range(240):
        if docker("exec", NAME + "-db", "pg_isready", "--host", "127.0.0.1", "--username", "kortopia", check=False).returncode == 0:
            return
        time.sleep(0.25)
    sys.exit("The database didn't start")


def graded_cards():
    """Prices for the graded cards that somebody has, from a pretend PokeInvest."""
    source = pretend.PretendSource()
    settings = ["KORTOPIA_POKEINVEST_KEY=" + source.KEY, "KORTOPIA_POKEINVEST_ADDRESS=" + source.url.replace("127.0.0.1", "host.docker.internal")]
    an_hour_ago = int((time.time() - 3600) * 1000)

    def has(card, version, company, grade):
        change = {"id": str(uuid.uuid4()), "type": "add", "copy": str(uuid.uuid4()), "version": version, "condition": "near-mint", "at": an_hour_ago,
                  "grading": {"company": company, "grade": grade},
                  "card": {"id": card, "name": "Pebblit", "number": "1", "setID": card.split("/")[1].split("-")[0], "setName": "Moss Hollow", "versions": [version]}}
        answer = call("/portfolio/sync", {"changes": [change]}, ADMIN)
        assert not answer.get("refused"), answer

    def shown():
        return {(p["card"], p["version"], p["company"], p["grade"]): (p.get("market"), p["day"]) for p in call("/portfolio/graded-prices", key=ADMIN)["prices"]
                if (p["source"], p["currency"]) == ("pokeinvest", "USD")}

    assert "raded" not in sync("prices", says=["OK"]), "without a key it isn't as before"
    sync("prices", says=["nobody has any", "OK"], settings=settings)
    has("en/moss1-1", "normal", "psa", "10")
    has("en/moss1-1", "reverse", "cgc", "pristine-10")
    has("en/moss1-2", "holo", "cgc", "9.5")
    has("en/moss1-2", "holo-staff", "psa", "9")
    has("ja/H1-001", "normal", "psa", "9")
    today = datetime.datetime.now(datetime.timezone.utc).date().isoformat()
    source.card("pi_1", "Pebblit #1", "501", pretend.sold("PSA", "10", 150), pretend.sold("PSA", "9", 42.5), pretend.sold("SGC", "10"), pretend.sold("BGS", "10"))
    source.card("pi_2", "Pebblit [Reverse Holo] #1", "501", pretend.sold("CGC", "Pristine 10", 300))
    source.card("pi_3", "Fernling #2", "502", pretend.sold("CGC", "9.5"), pretend.sold("PSA", "10", sales=2), pretend.sold("PSA", "9", ago=400))
    source.card("pi_4", "Pebb #1", "601", pretend.sold("PSA", "9", 20), set_name="Pokemon Japanese Moss")
    sync("prices", says=["4 of 4 that were due are looked up, with 4 lookups", "sent 4 prices", "3 of 5 have prices", "1 are a version that can't be told", "1 have too few", "OK"],
         settings=settings)
    expected = {("en/moss1-1", "normal", "psa", "10"): (15000, today), ("en/moss1-1", "normal", "psa", "9"): (4250, today),
                ("en/moss1-1", "reverse", "cgc", "pristine-10"): (30000, today), ("ja/H1-001", "normal", "psa", "9"): (2000, today)}
    assert {key: value for key, value in shown().items() if value[0]} == expected, shown()
    sync("prices", says=["3 of 5 have prices", "OK"], settings=settings)
    assert source.asked == ["501", "pi_2", "502", "601"], source.asked
    step("the prices for graded cards, each on the right version, company and grade, and no lookup the second time")

    # As if it were a week later: one grade is gone, and the source then says stop.
    older = ("import json,datetime; p='/data/graded/pokeinvest.json'; k=json.load(open(p)); "
             "[a.update(asked=(datetime.date.fromisoformat(a['asked'])-datetime.timedelta(days=7)).isoformat()) for a in k['cards'].values()]; json.dump(k,open(p,'w'))")
    docker("exec", NAME, "python", "-c", older)
    source.card("pi_1", "Pebblit #1", "501", pretend.sold("PSA", "9", 42.5))
    source.instead["pi_2"] = (429, {"X-Calls-Used": "500", "X-Calls-Limit": "500"}, b"{}")
    sync("prices", code=1, says=["The server has the prices of", "the source says stop", "1 grades have none", "FAILED"], settings=settings)
    assert shown()["en/moss1-1", "normal", "psa", "10"][0] is None and shown()["en/moss1-1", "normal", "psa", "9"][0] == 4250, shown()
    asked = len(source.asked)
    sync("prices", says=["OK"], settings=settings)
    assert len(source.asked) == asked, "it asked again, after the source had said stop"
    text = sync("prices", says=["OK"], settings=["KORTOPIA_POKEINVEST_KEY=pk_wrong", settings[1]])
    assert "pk_wrong" not in text
    source.close()
    step("a grade that is gone, and the source says stop, while the ordinary prices are as always")


def go():
    global API, PORT, ADMIN, KEY, MAC_KEY
    for image in (DATABASE_IMAGE, SERVER_IMAGE):
        if docker("image", "inspect", image, check=False).returncode:
            subprocess.run(["docker", "pull", "--quiet", image], check=True)
    docker("network", "create", NAME)
    database()
    docker("run", "--detach", "--name", NAME + "-server", "--network", NAME, "--publish", "127.0.0.1::8080", "--env", "KORTOPIA_ADMIN_USERNAME=keeper",
           "--env", "KORTOPIA_ADMIN_PASSWORD=" + PASSWORD, "--env", f"KORTOPIA_DB_URL=jdbc:postgresql://{NAME}-db:5432/kortopia", "--env", "KORTOPIA_DB_USER=kortopia",
           "--env", "KORTOPIA_DB_PASSWORD", SERVER_IMAGE, env={**os.environ, "KORTOPIA_DB_PASSWORD": DATABASE_PASSWORD})
    PORT = docker("port", NAME + "-server", "8080").stdout.split(":")[-1].strip()
    API = f"http://localhost:{PORT}/api/v1"
    for _ in range(240):
        try:
            call("/server")
            break
        except (OSError, urllib.error.URLError):
            time.sleep(0.25)
    ADMIN = call("/auth/sign-in", {"login": "keeper", "password": PASSWORD, "device": "tryout"})["key"]
    KEY, MAC_KEY = (call("/admin/sync-keys", {"name": n}, ADMIN)["key"] for n in ("prices", "mac"))
    tables = docker("exec", NAME + "-db", "psql", "--username", "kortopia", "-Atc", "select count(*) from pg_stat_user_tables").stdout
    assert int(tables) > 0, "the server doesn't use the database it was given"
    step("the server is up on PostgreSQL, with two sync keys")

    for name in ("KORTOPIA_SERVER", "KORTOPIA_SYNC_KEY"):
        assert name in docker("run", "--rm", IMAGE, check=False).stdout, "it didn't say which setting is missing"
    assert docker("run", "--rm", IMAGE, check=False).returncode == 1
    docker("run", "--detach", "--name", NAME, "--network", NAME, "--add-host", "host.docker.internal:host-gateway", "--read-only", "--cap-drop", "ALL",
           "--memory", "256m", "--volume", NAME + ":/data", "--env", "KORTOPIA_SERVER=http://" + NAME + "-server:8080", "--env", "KORTOPIA_SYNC_KEY=" + KEY,
           "--env", f"KORTOPIA_PRICE_FILE={WEB.url.replace('127.0.0.1', 'host.docker.internal')}/prices.json", IMAGE)
    assert docker("exec", NAME, "id", "-u").stdout.strip() == "10001"
    there = docker("exec", NAME, "ls", "/app/kortopia_sync").stdout
    assert "prices.py" in there and "importer.py" not in there and "cardcorpus" not in there, there
    step("it refuses to start without its settings, and holds only what the prices need")

    # In the first days the prices are fetched and kept, although there are no cards yet.
    WEB.paths["/prices.json"] = pretend.price_file(YESTERDAY.isoformat(), {
        101: {"trend": 0.25, "low": 0.02, "trend-holo": 1.1, "low-holo": 0.4}, 102: {"trend": 4.5, "low": 1, "trend-holo": 99}, 103: {"trend": 7},
        201: {"trend": 3}, 202: {"trend": 9}})
    sync("health", code=1, says=["No prices have been delivered yet"])
    sync("prices", code=1, says=["The server has no cards yet"])
    step("without cards it fails, and keeps the price file")

    with tempfile.TemporaryDirectory() as folder:
        WEB.paths["/cards.tar.gz"] = cards()
        # 202 is a later expansion with the same card as 201's: another language's. 5 is the English one.
        WEB.paths["/products.json"] = pretend.product_list({5: {101: 801, 102: 802, 103: 803}, 10: {201: 901}, 20: {202: 901}})
        WEB.paths["/index.json"] = json.dumps({"en": {"hollow": {"moss1": {"1": ["x"], "2": ["x"]}}}, "ja": {"koke": {"KOKE0": {"1": ["x"]}}}}).encode()
        for n in ("1", "2"):
            for size in ("high", "low"):
                WEB.paths[f"/en/hollow/moss1/{n}/{size}.webp"] = picture(int(n) * 40 + len(size))
        said = bring_in(Path(folder))
        assert "4 new cards" in said and "Delivered 2 fingerprints of 2 cards" in said, said
        said = bring_in(Path(folder))
        assert "0 new cards" in said and "2 cards have theirs, 0 to make" in said and "Delivered" not in said, said
        card = call("/sets/en/moss1", key=ADMIN)["cards"][0]
        assert card["name"] == "Pebblit" and set(card["images"]) == {"small", "large"} and card["versions"] == ["normal", "reverse"], card
        step("the import delivers cards and pictures, and nothing the second time")

        made = {f"en/moss1-{n}": [hashlib.sha256(WEB.paths[f"/en/hollow/moss1/{n}/high.webp"]).digest() * 96] for n in ("1", "2")}
        assert fingerprints_of("en") == made and fingerprints_of("ja") == {}, "the fingerprints aren't those of the pictures"
        WEB.paths["/en/hollow/moss1/2/high.webp"] = picture(200)
        (Path(folder) / "pictures.json").unlink()
        for kept in (Path(folder) / "pictures").rglob("*"):
            if kept.is_file() and hashlib.sha256(kept.read_bytes()).digest() * 96 == made["en/moss1-2"][0]:
                kept.unlink()
        said = bring_in(Path(folder), again=True)
        made["en/moss1-2"] = [hashlib.sha256(picture(200)).digest() * 96]
        assert "Delivered 1 fingerprints of 1 cards" in said and fingerprints_of("en") == made, said
        bring_in(Path(folder), crop=99, fails="doesn't know fingerprints made the way vision2-crop99")
        assert fingerprints_of("en") == made
        step("and the scanner's fingerprints, a new one for a new picture, and none that the server doesn't know the way of")

        sync("prices", says=["4 prices", "OK"])
        assert price("en/moss1-1", "normal") == (25, 2, YESTERDAY.isoformat())
        assert price("en/moss1-1", "reverse") == (110, 40, YESTERDAY.isoformat())
        assert price("en/moss1-2", "holo") == (450, 100, YESTERDAY.isoformat()) and price("en/moss1-2", "holo-staff") is None
        assert price("ja/H1-001", "normal") == (300, None, YESTERDAY.isoformat()) and price("zh-tw/H1-001", "normal") is None
        assert "Sent" not in sync("prices", says=["no newer price file", "OK"])
        sync("health", says=["OK"])
        step("the prices of the kept file, each on the right version, and nothing the second time")

        WEB.paths["/prices.json"] = pretend.price_file(TODAY.isoformat(), {
            101: {"trend": 0.3}, 102: {"trend": 5}, 103: {"trend": 8}, 201: {"trend": 3}, 202: {"trend": 9}, 900: {}})
        sync("prices", says=["1 no longer have a price", "Cardmarket has 1 single cards", "OK"])
        assert price("en/moss1-1", "normal") == (30, None, TODAY.isoformat()) and price("en/moss1-1", "reverse")[:2] == (None, None)
        step("a new day, and a price that is gone")

        WEB.paths["/cards.tar.gz"] = cards(more=True)
        assert "1 new cards" in bring_in(Path(folder))
        sync("prices", says=[TODAY.isoformat(), YESTERDAY.isoformat(), "OK"])
        points = call("/cards/en/moss1-3/prices/history", key=ADMIN)["series"][0]["points"]
        assert [(p["day"], p["market"]) for p in points] == [(YESTERDAY.isoformat(), 700), (TODAY.isoformat(), 800)], points
        step("a new card gets its price in the next run, also for the day before")

        def japanese_history():
            points = call("/cards/ja/H1-001/prices/history", key=ADMIN)["series"][0]["points"]
            return [(p["day"], p.get("market")) for p in points]

        WEB.paths["/cards.tar.gz"] = cards(more=True, japanese=202)
        said = bring_in(Path(folder), agree=True)
        assert "ja/H1: TCGdex gives 1 cards" in said, said
        sync("prices", says=["OK"])
        assert price("ja/H1-001", "normal")[:2] == (None, None) and japanese_history() == [(YESTERDAY.isoformat(), None), (TODAY.isoformat(), None)]
        WEB.paths["/cards.tar.gz"] = cards(more=True)
        bring_in(Path(folder))
        sync("prices", says=["OK"])
        assert price("ja/H1-001", "normal") == (300, None, TODAY.isoformat()) and japanese_history() == [(YESTERDAY.isoformat(), 300), (TODAY.isoformat(), 300)]
        step("a Japanese card with another language's product has no price on any day, and gets it back when TCGdex is right")

        collected = by_hand.Cards(Path(folder) / "collected")
        for shade, number in enumerate(("001", "002", "WAT", "NaN1")):
            collected.card(number, picture=picture(20 + shade))
        collected.about(MOSS1C={"official": 2, "releaseDate": "2030-06-15"})
        os.environ["KORTOPIA_COLLECTED"] = str(collected.path)
        said = bring_in(Path(folder), languages="zh-cn")
        assert "5 new cards" in said and "4 from collected" in said and "Delivered 4 fingerprints of 4 cards" in said, said
        first = call("/sets/zh-cn/MOSS1C", key=ADMIN)
        assert [c["number"] for c in first["cards"]] == ["001", "002", "MOSS1C", "WAT"] and first["set"]["official"] == 2, first
        assert first["cards"][0] | {"names": {"en": "Pebblit"}, "printed": "1/2", "rarity": "Common"} == first["cards"][0], first
        for place in (str(collected.path), ""):
            os.environ["KORTOPIA_COLLECTED"] = place
            assert "Delivered" not in bring_in(Path(folder), languages="zh-cn"), "it isn't the same the second time, or without the folder"
        os.environ["KORTOPIA_COLLECTED"] = str(collected.path)
        WEB.paths["/cards.tar.gz"] = cards(more=True, moss2=("1", "2"))
        assert "0 new cards, 2 changed" in bring_in(Path(folder), languages="zh-cn")
        second = call("/sets/zh-cn/MOSS1C", key=ADMIN)["cards"]
        assert [c["id"] for c in second] == [c["id"] for c in first["cards"]] and second[0]["illustrator"] == "Test Painter", second
        collected.remove("002")
        collected.remove("WAT")
        bring_in(Path(folder), languages="zh-cn")
        assert len(call("/sets/zh-cn/MOSS1C", key=ADMIN)["cards"]) == 4, "it removed a card although the answer was no"
        bring_in(Path(folder), languages="zh-cn", agree=True)
        assert [c["number"] for c in call("/sets/zh-cn/MOSS1C", key=ADMIN)["cards"]] == ["001", "002", "MOSS1C"], "only what nobody has any more goes"
        step("cards that are collected by hand, TCGdex getting their set, and one that is gone")

    graded_cards()

    whole = WEB.paths["/prices.json"]
    WEB.paths["/prices.json"] = whole[:len(whole) // 2]
    sync("prices", code=1, says=["ends in the middle", "The server has the prices of", "FAILED"])
    WEB.paths["/prices.json"] = (404, {}, b"")
    sync("prices", code=1, says=["couldn't be fetched"])
    assert price("en/moss1-1", "normal") == (30, None, TODAY.isoformat())
    docker("exec", "--env", "KORTOPIA_SYNC_KEY=kpk_wrong", NAME, "kortopia-sync", "health")
    wrong = docker("exec", "--env", "KORTOPIA_SYNC_KEY=kpk_wrong", NAME, "kortopia-sync", "prices", check=False)
    assert wrong.returncode == 1 and "doesn't know the key" in wrong.stdout and "kpk_wrong" not in wrong.stdout, wrong
    step("a broken file, no file and a wrong key fail, and change no prices")

    started = time.monotonic()
    docker("stop", NAME)
    assert time.monotonic() - started < 5, "it doesn't stop when it is asked to"
    docker("start", NAME)
    sync("health", says=["OK"])
    step("it stops at once, and what it kept is there afterwards")


START = time.monotonic()
KEY = MAC_KEY = ADMIN = API = PORT = ""
# The container must be able to reach it, so it listens on all addresses of this machine for the minute that this takes.
ThreadingHTTPServer.address_family, first = ThreadingHTTPServer.address_family, ThreadingHTTPServer.server_bind


def everywhere(self):
    self.server_address = ("0.0.0.0", self.server_address[1])
    first(self)


ThreadingHTTPServer.server_bind = everywhere
WEB = pretend.PretendWeb()
os.environ["KORTOPIA_CARDS_FILE"] = WEB.url + "/cards.tar.gz"
os.environ["KORTOPIA_PRODUCTS_FILE"] = WEB.url + "/products.json"
pictures.SOURCES = {"tcgdex": pictures.Source("tcgdex", WEB.url, 4, 0)}
pictures.jpeg = lambda content, kind: content  # the server takes PNG, and not every machine can convert it
os.environ["KORTOPIA_SHARED"] = "/there-is-no-such-folder"  # the pretend cardtool needn't wait for the app's own
fingerprints.as_the_app_has_them = lambda kept, folder: kept  # nor scale it
try:
    go()
    print(f"All of it worked, in {time.monotonic() - START:.0f} seconds")
except BaseException:
    for container in (NAME, NAME + "-server", NAME + "-db"):
        logs = docker("logs", "--tail", "30", container, check=False)
        print(f"--- {container}\n{logs.stdout}{logs.stderr}")
    raise
finally:
    docker("rm", "--force", "--volumes", NAME, NAME + "-server", NAME + "-db", check=False)
    docker("volume", "rm", NAME, check=False)
    docker("network", "rm", NAME, check=False)
