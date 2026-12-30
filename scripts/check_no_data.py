#!/usr/bin/env python3
"""Fails if a picture, card data, prices or anything large is in the repository, or ever was: a file that was deleted again is still in its history.

    scripts/check_no_data.py [commit]      HEAD if left out
"""
import re, subprocess, sys

LARGEST = 100_000
# The one list that is allowed: 730 references to single pictures at CardCorpus, chosen by hand in the app. No pictures, names or prices.
ALLOWED_JSON = {"kortopia_sync/cardcorpus.json"}
# The settings of Renovate, which can only be read from a few names. Small, so that nothing else hides in it.
SETTINGS, LARGEST_SETTINGS = "renovate.json", 5_000
ENDINGS = re.compile(r"\.(png|jpe?g|webp|avif|gif|bmp|tiff?|heic|svg|ico|pdf|psd|zip|t?gz|tgz|xz|bz2|zst|7z|tar|csv|tsv|ndjson|jsonl|json|xml|sqlite3?|db|sql|"
                     r"dump|parquet|pkl|pickle|npy|bin|dat|log)$", re.I)
BEGINNINGS = (b"\x89PNG", b"\xff\xd8\xff", b"RIFF", b"GIF8", b"\x1f\x8b", b"PK\x03\x04", b"SQLite format", b"\xfd7zXZ", b"BZh", b"%PDF")
DATA_LINE = re.compile(rb'^\s*[\[{]\s*"[^"]+"\s*:', re.M)
MOST_DATA_LINES = 40


def git(*args, **options):
    return subprocess.run(["git", *args], check=True, capture_output=True, **options).stdout


def fault(path, size, content):
    """What is wrong with a file, or None."""
    if size > LARGEST:
        return f"has {size:,} bytes, and {LARGEST:,} is the most"
    if path == SETTINGS and size > LARGEST_SETTINGS:
        return f"has {size:,} bytes, and {LARGEST_SETTINGS:,} is the most for settings"
    if ENDINGS.search(path) and path not in ALLOWED_JSON | {SETTINGS}:
        return "is a kind of file for pictures or data"
    if content.startswith(BEGINNINGS) or content[4:8] == b"ftyp" or b"\0" in content:
        return "isn't text"
    if len(DATA_LINE.findall(content)) > MOST_DATA_LINES:
        return "looks like a dump of data"
    return None


def main():
    commit = sys.argv[1] if len(sys.argv) > 1 else "HEAD"
    if git("rev-parse", "--is-shallow-repository").strip() == b"true":
        sys.exit("Only a part of the history is here, so it can't be checked. Use fetch-depth: 0")
    objects = dict(line.split(" ", 1) for line in git("rev-list", "--objects", commit, text=True).splitlines() if " " in line)
    sizes = git("cat-file", "--batch-check=%(objectname) %(objecttype) %(objectsize)", input="\n".join(objects).encode()).decode().split("\n")
    faults, count = [], 0
    for name, kind, size in (line.split() for line in sizes if line):
        if kind == "blob":
            count += 1
            what = fault(objects[name], int(size), git("cat-file", "blob", name) if int(size) <= LARGEST else b"")
            faults += [f"{objects[name]} {what} ({name[:10]})"] if what else []
    for text in faults:
        print("::error::" + text)
    if faults:
        sys.exit("The repository holds only the program. Card data, prices and pictures never belong in it, not even for a moment: take them out of the history too")
    print(f"No pictures, data or large files in {count} files, the history included")


if __name__ == "__main__":
    main()
