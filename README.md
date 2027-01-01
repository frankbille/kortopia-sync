# Kortopia sync

Fills the [Kortopia server](https://github.com/frankbille/kortopia-server) with cards, pictures and prices. It is one small program with two jobs:

| | What it does | Where it runs | How often |
|---|---|---|---|
| `kortopia-sync prices` | Fetches Cardmarket's price file, keeps it, and delivers what the cards cost. With a key, also prices for graded cards | In Coolify, in a container of 80 MB | Every day, by itself |
| `kortopia-sync import` | Sets, cards, pictures and the scanner's fingerprints in English, Japanese and Chinese | On your Mac | By hand, when a new set is out |

**This is only the program.** It holds no cards, prices or pictures, and none may ever be added. They belong to others.

- [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md): how it works, the price rules, and known pitfalls.
- [docs/DECISIONS.md](docs/DECISIONS.md): what was chosen and why, and other sources of pictures to choose from.
- [docs/graded-prices.md](docs/graded-prices.md): research for #9, where prices for graded cards can come from. PokeInvest is chosen.
- [docs/simplified-chinese.md](docs/simplified-chinese.md): research for #17, why PTCG-CHS-Datasets isn't used, and what to know about those cards.

Start with the import. The prices need to know the cards.

## Import cards and pictures from your Mac

You need a Mac with Python 3.9 or newer. `python3 --version` tells, and if it is missing, macOS offers to install it with Apple's command line tools.
Nothing else is installed. (On Linux it works too, with ImageMagick for some of the pictures, but without the fingerprints.)

**Once:**

1. Get the program: `git clone https://github.com/frankbille/kortopia-sync.git` and `cd kortopia-sync`.
2. Make a sync key on the server just for this Mac, see "make a key" in the server's README. It starts with `kpk_`.
3. Save the key in the keychain. It asks for the key, so that it doesn't end up in your shell's history:

   ```sh
   security add-generic-password -U -s kortopia-sync -a cards.example.org -w
   ```

   `cards.example.org` is the server's name, without `https://`.
4. Tell where the server is, for example in `~/.zshrc`:

   ```sh
   export KORTOPIA_SERVER=https://cards.example.org
   ```

**Every time:**

```sh
git pull
./kortopia-sync import --dry-run     # says what would change, and changes nothing
./kortopia-sync import
```

The first time takes **2 to 3 hours**, nearly all of it for pictures. It fetches about 5 GB, sends about 3 GB and keeps about 3 GB on the Mac. The cards alone take 15 seconds.
The next time, only what is new is fetched and sent: without anything new that is about 15 seconds.

- **You can stop it** with Ctrl-C, close the lid or lose the connection. It waits up to 2 hours for a connection, and otherwise goes on where it was when you start it again.
- **Before a card is removed, or loses a version or its price,** it shows what, and asks. More than a tenth of a language is refused, as something is then probably wrong at the source.
- **It may say that TCGdex gives cards the products of another language.** Those cards get no price until TCGdex is right, and it comes back by itself with a later import. If nobody has told TCGdex yet, make an [issue](https://github.com/tcgdex/cards-database/issues) there.
- It ends with `OK`, or with `FAILED:` and what went wrong. What could be delivered was delivered.

| Option | What it does |
|---|---|
| `--dry-run` | Shows what would be delivered. Changes nothing |
| `--only cards`, `--only pictures`, `--only fingerprints` | Only that part |
| `--set en/sv01` | Only this set. Capitals count |
| `--languages en,ja` | Only these |
| `--allow-removals 12` | Lets up to so many cards be removed or lose something without asking, also when it is more than a tenth |
| `--again` | Compares every picture, also those that the server has and this Mac doesn't |

### Fingerprints for the app's scanner

The scanner knows a card by a fingerprint of its picture. The import makes them after the pictures, with the tool that belongs to the app. There is nothing to remember, if two things are in place:

- **Apple's command line tools, version 26 or newer**, and macOS 26. All of Xcode isn't needed, but works too. `swift --version` must say 6.2 or more. Without them the import says that the fingerprints were left out, and does the rest.
- **A server that takes them**, so update that first. Otherwise the import fails and says so, after the rest is delivered.

The first time, the import fetches the tool from the app's repository and builds it, in under a minute. Then it makes and sends all 42,600 fingerprints, 132 MB, in **about 7 minutes** on an M2 Max, and longer if your connection is slower than 3 Mbit/s up.
After that only new pictures are done, and a run without news takes no longer than before.

- It says for each language how many cards can't be recognised by their picture, as there is none.
- When the app gets a new way of making fingerprints, an import with the new version of this program makes all of them again, and says so. The server has to be updated first.
- "Waiting: another program uses the app's scanner tool" is no fault. It goes on by itself.

### Pictures from CardCorpus

TCGdex has no picture for about 11,200 Japanese and Chinese cards. [CardCorpus](https://cardcorpus.com) has nearly all of them, and its lists are CC BY 4.0.
The import uses them when it has a list of where they are. That is made once, with a library that is only installed in a folder of this repository:

```sh
python3 -m venv .venv
.venv/bin/pip install --only-binary :all: -r scripts/cardcorpus.txt
.venv/bin/python -m kortopia_sync cardcorpus --prepare
./kortopia-sync import --only pictures
```

- The first three take 2 minutes and 200 MB, of which 150 MB is `.venv`. Delete `.venv` afterwards: the import doesn't need it.
- The first import after that takes **about 25 minutes**, and longer if your connection is slower than 15 Mbit/s up. It fetches 0.7 GB, and sends and keeps 2.4 GB. It can be stopped like any other.
- From then on there is nothing to remember. When TCGdex gets a picture for one of the cards, the ordinary import puts it in place of the one from CardCorpus, and never the other way round.
- About 3,500 of them, nearly all Chinese, are less than 400 pixels wide.

```sh
./kortopia-sync cardcorpus                  # how many cards have a picture from CardCorpus, and how many of those are small
./kortopia-sync cardcorpus --list small     # which ones, with the width. Or: all
```

**To stop using them**, delete `cardcorpus.json.gz` in the folder below. No new ones are then fetched. Those on the server stay until there is a better one, as the import never removes a picture.

### Cards that you collect by hand

For sets that TCGdex doesn't have, the import can read a folder on the Mac. It only reads it, and never changes a file there. Tell it where the folder is, for example in `~/.zshrc`:

```sh
export KORTOPIA_COLLECTED=~/collected-cards
```

For each card there is a JSON file and a PNG picture beside it. They can be called anything, as long as the first ends in `.json`:

```json
{"set_id": "MOSS1C", "set_name": "Moss Hollow", "set_card_number_count": 72, "card_number": "007", "card_name": "Pebblit",
 "card_name_en": "Pebblit", "rarity": "C", "versions": [], "image_name": "MOSS1C-007.png"}
```

And there is one file for all, `collected-sets.json`, with what the others don't say:

```json
{
  "language": "zh-cn",
  "sets": {
    "MOSS1C": {"official": 64, "releaseDate": "2030-06-15", "series": "Moss"},
    "FERN1C": {}
  }
}
```

**To add a set by hand:**

1. Put its cards and pictures in the folder. `card_number` is written as on the card, `007`. A card that prints no number gets `NaN1`, `NaN2` and so on.
2. Add the set to `collected-sets.json`, with what you know. Leave out the rest: nothing is better than something wrong.

   | Field | What it is |
   |---|---|
   | `official` | The number after the line on the card: 64 for `007/064`. The scanner needs it to tell cards with the same artwork apart. Leave it out if the set's cards don't all print the same |
   | `releaseDate` | Without it, the set comes last in the app's list |
   | `series` | The heading it comes under |
   | `name` | If the one in the cards' files isn't the right one |
   | `language` | If it is another one than the folder's |
   | `tcgdex` | TCGdex's code for the set, if it has it under another one. The ids stay as they are |
   | `same` | Numbers of cards that have another name at TCGdex and are the same cards, such as `["007"]` |

   What TCGdex says about a set is used for what you leave out, and else what the server has already. If that is wrong, and you don't know better, write `null`.
3. Run `./kortopia-sync import --dry-run`. It says for each set how many cards there are, which numbers are missing, and what would be added or changed. Then run the import.

- **When both have a card**, it is there once, with TCGdex's data and what only the folder knows. The larger picture is used. When TCGdex gets a set later, the cards keep their ids.
- **A broken file, a missing picture or two files for one card** are named at the end, and the run ends as `FAILED`. The other cards are delivered all the same.
- **Without the folder**, or with fewer cards in it, nothing is removed until you have said yes to a question that is only about those cards.
- **When a picture is replaced** by a better one, the next import uses it. For cards without a printed number it asks first if they are still the same cards.
- `versions` can stay empty. A copy in the app then has no version, as we don't know which there are.

### What is kept

Everything is kept in `~/Library/Application Support/kortopia-sync`. It can be deleted, and most of it is then fetched again when it is needed.
But keep `pictures` and `pictures.json` if you have the space: new fingerprints can only be made of pictures that are there, and the server's pictures from CardCorpus' bulk download aren't fetched a second time.

## Prices every day, in Coolify

You need the server running, the cards imported, and a **second** sync key, so that each can be withdrawn alone.

1. **+ New**, then **Docker Compose Empty**. Paste [docker-compose.coolify.yml](docker-compose.coolify.yml).
2. **Environment variables**: `KORTOPIA_SERVER`, such as `https://cards.example.org`, and `KORTOPIA_SYNC_KEY`. It needs no domain.
3. **Deploy**. The service shows as unhealthy until the first prices are delivered.
4. **Scheduled Tasks**, two of them, both with the container `sync`:

   | Name | Command | Frequency | Timeout |
   |---|---|---|---|
   | Prices | `kortopia-sync prices` | `0 7 * * *` | `3600` |
   | Health | `kortopia-sync health` | `0 12 * * *` | `300` |

   The frequency is in the server's time zone. Cardmarket makes the file during the night. The second task is the watch: it fails when no new prices have come for 3 days, whatever the reason.
5. **Execute now** on Prices. It takes some seconds, and its output ends with `OK`. Then the same on Health.
6. **Notifications**: turn on the ones for a failed scheduled task and for resource status changes.
7. **Backup**: see below.

What tells you nothing: Coolify itself being down. And Coolify turns a task off when it has failed 10 times in a row, so look at it when the first message comes.

To stay on one version, set `KORTOPIA_SYNC_VERSION` to a tag such as `sha-0123456789ab`.

### Prices for graded cards

They come from [PokeInvest](https://www.pokeinvest.io/developers), and are only fetched when there is a key for it. Turn it on when people have an app that shows them: PokeInvest's terms ask for the words "Prices by PokeInvest" with a link beside them.

1. The server must be new enough, and the import run once with this version, so that the cards have their product numbers at TCGplayer. Every phone then fetches the changed cards once, 0.6 MB.
2. Get a free key, 500 lookups a month, on PokeInvest's page.
3. In Coolify, paste the new [docker-compose.coolify.yml](docker-compose.coolify.yml) if yours doesn't have `KORTOPIA_POKEINVEST_KEY`. Then put the key in that **environment variable**, and deploy.
4. **Execute now** on Prices. The lines that begin with "Graded cards" say how many were looked up, how many have a price, and why the others don't.

To turn it off, take the key away. The prices that are on the server stay.
It uses 450 lookups a month at the most. A card is looked up when somebody gets it, and then once a week, so that is enough for about 100 graded cards. With more, each is renewed less often.

### Update by itself

When a change reaches `main`, the tests have passed and the image is published, the last job in [build.yml](.github/workflows/build.yml) asks Coolify to fetch `latest`. Until it is set up, the job only says that it isn't.

1. **Coolify, Settings > Advanced**: turn on **API access**.
2. **Coolify, Keys & Tokens > API Tokens**: a token with only the permission `deploy`, and access to only this service.
3. **Coolify, the service's Webhooks**: copy the **Deploy Webhook (auth required)**.
4. **GitHub, Settings > Environments > `production`**, which only the branch `main` may deploy to: two **secrets**, `COOLIFY_DEPLOY_URL` with the whole webhook and `COOLIFY_TOKEN` with the token.
   Not variables: the logs of a public repository can be read by anybody.

GitHub only learns that Coolify took the request. The first line of the next run says which version it was.
An update stops a price run that is going on. That does no harm: the next one delivers what is missing.

## Settings

| Variable | Used by | Default | What it is |
|---|---|---|---|
| `KORTOPIA_SERVER` | both | none | The server's address. It must be https, except for a server on the same machine |
| `KORTOPIA_SYNC_KEY` | both | the keychain on a Mac | A sync key of the server. Never give it as an argument, or write it in a file here |
| `KORTOPIA_POKEINVEST_KEY` | prices | none | The key for PokeInvest. Without it, there are no prices for graded cards, and all else is the same |
| `KORTOPIA_LANGUAGES` | import | `en,ja,zh-tw,zh-cn` | Which languages to import |
| `KORTOPIA_COLLECTED` | import | none | The folder with [cards that you collect by hand](#cards-that-you-collect-by-hand) |
| `KORTOPIA_FOLDER` | both | `/data` in the image, `~/Library/Application Support/kortopia-sync` on a Mac | What is kept |
| `KORTOPIA_SYNC_VERSION` | the compose file | `latest` | Which image to use |

## Work out the prices again

Every day's file is kept, so prices can be made again when a rule was wrong:

```sh
kortopia-sync prices --again 2030-06-15               # one day
kortopia-sync prices --again 2030-06-01 2030-06-15    # from one day to another
```

Mostly you don't have to. When a card's references or the rules have changed, the daily job works all kept days out again by itself, newest first, and new cards get prices for the earlier days too.
`--again` also sends all prices for graded cards once more, without looking anything up.
`--trust` delivers although much less is there than the time before, and takes prices for graded cards away although many cards lost their product number. Use it only when you have seen why. All can be tried first with `--dry-run`.

In Coolify, write such a command in the service's **Terminal**.

## Backup

**The price files are the only thing here that can't be fetched again**, as Cardmarket only has today's. They take about 700 MB a year.

In Coolify: the service's **Backups > Add backup > Storage backup**, for the volume `prices`, to a place that isn't the same machine. Once a week is enough.
**When you delete the service, Coolify deletes the volume too unless you clear that box.**

By hand, on the server. `docker volume ls` shows the volume's whole name:

```sh
docker run --rm -v <volume>:/data:ro -v "$PWD":/backup alpine:3 tar -C /data -cf /backup/prices.tar .
```

Restore into a new service, and run the Prices task afterwards:

```sh
docker run --rm -v <volume>:/data -v "$PWD":/backup alpine:3 tar -C /data -xf /backup/prices.tar
```

Restore all of the volume, not only `price-files`: `delivered` is how the program knows which old prices to take away.
If you restore the *server* from a backup, run `kortopia-sync prices --again` from the day of the backup until today, and the import once.

## Work on it

```sh
python3 -m unittest                            # the tests, some seconds
docker build -t kortopia-sync:try .
scripts/tryout.py kortopia-sync:try            # both jobs against the server's own image, with invented cards. Some seconds
scripts/check_no_data.py                       # no data in the repository
```

[AGENTS.md](AGENTS.md) has the rules for changes.
