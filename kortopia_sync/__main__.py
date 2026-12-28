"""kortopia-sync: fills the Kortopia server with cards, pictures and prices.

  prices    The daily job. Fetches Cardmarket's price file, keeps it, and delivers what the cards cost
  health    Fails when no new prices have been delivered for some days
  import    Sets, cards and pictures. Run it on a Mac, when a new set is out

`kortopia-sync <one of them> --help` says more. README.md has the settings.
"""
from __future__ import annotations

import argparse
import os
import subprocess
import sys
from pathlib import Path
from urllib.parse import urlsplit

from .problem import Problem

KEYCHAIN = "kortopia-sync"
LANGUAGES = "en,ja,zh-tw,zh-cn"


def arguments(argv: list) -> argparse.Namespace:
    parser = argparse.ArgumentParser(prog="kortopia-sync", description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    commands = parser.add_subparsers(dest="command", required=True, metavar="prices | health | import")
    prices = commands.add_parser("prices", help="the daily job")
    prices.add_argument("--dry-run", action="store_true", help="say what would be delivered. Changes nothing, also not in the folder")
    prices.add_argument("--again", nargs="+", type=_day, metavar="DAY", help="work out the prices of a day, or from one day to another, again from the kept "
                        "files, and send them all")
    prices.add_argument("--trust", action="store_true", help="deliver, although much less is there than last time")
    commands.add_parser("health", help="fails when no new prices have been delivered for some days")
    imports = commands.add_parser("import", help="sets, cards and pictures")
    imports.add_argument("--dry-run", action="store_true", help="fetch the list of cards, and say what would be delivered")
    imports.add_argument("--languages", help=f"such as en,ja. Otherwise KORTOPIA_LANGUAGES, or {LANGUAGES}")
    imports.add_argument("--set", metavar="ID", help="only this set, such as en/sv01")
    imports.add_argument("--only", choices=["cards", "pictures"])
    imports.add_argument("--allow-removals", type=int, default=None, metavar="N", help="remove up to so many without asking")
    imports.add_argument("--again", action="store_true", help="compare every picture, also those the server has and this Mac doesn't")
    result = parser.parse_args(argv)
    if result.command == "prices" and result.again and (len(result.again) > 2 or result.again[0] > result.again[-1]):
        parser.error("--again needs one day, or the first and the last")
    return result


def _day(text: str) -> str:
    import datetime
    try:
        return datetime.date.fromisoformat(text).isoformat()
    except ValueError:
        raise argparse.ArgumentTypeError(f"{text} isn't a day such as 2030-06-15") from None


def folder() -> Path:
    if os.environ.get("KORTOPIA_FOLDER"):
        return Path(os.environ["KORTOPIA_FOLDER"]).expanduser()
    if sys.platform == "darwin":
        return Path.home() / "Library/Application Support/kortopia-sync"
    raise Problem("The setting KORTOPIA_FOLDER is missing: the folder to keep things in")


def server(patience: float):
    """From the settings. The key is never an argument, because everybody on a machine can see those."""
    from .server import Server
    address, key = os.environ.get("KORTOPIA_SERVER", "").strip(), os.environ.get("KORTOPIA_SYNC_KEY", "").strip()
    if address and not key and sys.platform == "darwin":
        found = subprocess.run(["security", "find-generic-password", "-s", KEYCHAIN, "-a", urlsplit(address).hostname or "", "-w"],
                               capture_output=True, text=True)
        key = found.stdout.strip()
    missing = [name for name, value in (("KORTOPIA_SERVER", address), ("KORTOPIA_SYNC_KEY", key)) if not value]
    if missing:
        raise Problem("Missing settings: " + " and ".join(missing) + (
            ". The key can also be in the keychain, see README.md" if sys.platform == "darwin" and "KORTOPIA_SYNC_KEY" in missing else ""))
    return Server(address, key, patience)


def run(args: argparse.Namespace) -> list:
    """What went wrong."""
    from . import files
    if args.command == "health":
        from . import prices
        print(prices.health(folder()))
        return []
    if args.command == "prices":
        from .prices import Prices
        here, there = folder(), server(patience=300)
        held = files.lock(here)  # noqa: F841, held until the end
        again = (args.again[0], args.again[-1]) if args.again else None
        return Prices(here, there, args.dry_run, args.trust, **_price_file()).run(again)
    from .importer import Import
    languages = [name.strip() for name in (args.languages or os.environ.get("KORTOPIA_LANGUAGES") or LANGUAGES).split(",") if name.strip()]
    # A connection may be away for hours, as when a laptop is taken somewhere. Nothing is lost by waiting.
    here, there = folder(), server(patience=2 * 3600)
    held = files.lock(here)  # noqa: F841
    return Import(here, there, languages, args).run()


def _price_file() -> dict:
    # For trying the program out without Cardmarket.
    return {"url": os.environ["KORTOPIA_PRICE_FILE"]} if os.environ.get("KORTOPIA_PRICE_FILE") else {}


def main() -> int:
    for stream in (sys.stdout, sys.stderr):
        stream.reconfigure(line_buffering=True, errors="replace")
    args = arguments(sys.argv[1:])
    try:
        problems = run(args)
    except Problem as e:
        problems = [str(e)]
    except KeyboardInterrupt:
        print("\nStopped. What was delivered is delivered, and the next run goes on from here.")
        return 130
    # The last lines are what the owner reads in a notification.
    if problems:
        print("FAILED:" + "".join(f"\n- {p}" for p in problems))
        return 1
    print("OK" + (", nothing was changed: this was a dry run" if getattr(args, "dry_run", False) else ""))
    return 0


if __name__ == "__main__":
    sys.exit(main())
