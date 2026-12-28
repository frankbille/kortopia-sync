# Kortopia sync

Fills the [Kortopia server](https://github.com/frankbille/kortopia-server) with cards, pictures and prices. It is one small program with two jobs:

| | What it does | Where it runs | How often |
|---|---|---|---|
| `kortopia-sync prices` | Fetches Cardmarket's price file, keeps it, and delivers what the cards cost | In Coolify, in a container of 80 MB | Every day, by itself |
| `kortopia-sync import` | Sets, cards and pictures in English, Japanese and Chinese | On your Mac | By hand, when a new set is out |

**This is only the program.** It holds no cards, prices or pictures, and none may ever be added, although the repository is private.

- [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md): how it works, the price rules, and known pitfalls.
- [docs/DECISIONS.md](docs/DECISIONS.md): what was chosen and why, and other sources of pictures to choose from.

Start with the import. The prices need to know the cards.

## Import cards and pictures from your Mac

You need a Mac with Python 3.9 or newer. `python3 --version` tells, and if it is missing, macOS offers to install it with Apple's command line tools.
Nothing else is installed. (On Linux it works too, with ImageMagick for some of the pictures.)

**Once:**

1. Get the program: `git clone git@github.com:frankbille/kortopia-sync.git` and `cd kortopia-sync`.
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
- **Before anything is removed** it shows what, and asks. More than a tenth of a language is refused, as something is then probably wrong at the source.
- It ends with `OK`, or with `FAILED:` and what went wrong. What could be delivered was delivered.

| Option | What it does |
|---|---|
| `--dry-run` | Shows what would be delivered. Changes nothing |
| `--only cards`, `--only pictures` | Only the one half |
| `--set en/sv01` | Only this set. Capitals count |
| `--languages en,ja` | Only these |
| `--allow-removals 12` | Removes up to so many without asking, also when it is more than a tenth |
| `--again` | Compares every picture, also those that the server has and this Mac doesn't |

Everything is kept in `~/Library/Application Support/kortopia-sync`. It can be deleted: then it is fetched again. Delete `pictures` in it to get only the space back.

## Prices every day, in Coolify

You need the server running, the cards imported, and a **second** sync key, so that each can be withdrawn alone.

1. **Let Coolify fetch the image, which is private.** On GitHub: Settings > Developer settings > Personal access tokens > **Tokens (classic)**, with only `read:packages`.
   The newer "fine-grained" tokens don't work for this. In Coolify: Servers > your server > **Registries**, and add `ghcr.io` with your GitHub name and that token.
   When the token expires, updates fail but what runs goes on.
2. **+ New**, then **Docker Compose Empty**. Paste [docker-compose.coolify.yml](docker-compose.coolify.yml).
3. **Environment variables**: `KORTOPIA_SERVER`, such as `https://cards.example.org`, and `KORTOPIA_SYNC_KEY`. It needs no domain.
4. **Deploy**. The service shows as unhealthy until the first prices are delivered.
5. **Scheduled Tasks**, two of them, both with the container `sync`:

   | Name | Command | Frequency | Timeout |
   |---|---|---|---|
   | Prices | `kortopia-sync prices` | `0 7 * * *` | `3600` |
   | Health | `kortopia-sync health` | `0 12 * * *` | `300` |

   The frequency is in the server's time zone. Cardmarket makes the file during the night. The second task is the watch: it fails when no new prices have come for 3 days, whatever the reason.
6. **Execute now** on Prices. It takes some seconds, and its output ends with `OK`. Then the same on Health.
7. **Notifications**: turn on the ones for a failed scheduled task and for resource status changes.
8. **Backup**: see below.

What tells you nothing: Coolify itself being down. And Coolify turns a task off when it has failed 10 times in a row, so look at it when the first message comes.

To stay on one version, set `KORTOPIA_SYNC_VERSION` to a tag such as `sha-0123456789ab`.

### Update by itself

When a change reaches `main`, the tests have passed and the image is published, the last job in [build.yml](.github/workflows/build.yml) asks Coolify to fetch `latest`. Until it is set up, it is skipped with a notice.

1. **Coolify, Settings > Advanced**: turn on **API access**.
2. **Coolify, Keys & Tokens > API Tokens**: a token with only the permission `deploy`, and access to only this service.
3. **Coolify, the service's Webhooks**: copy the **Deploy Webhook (auth required)**.
4. **GitHub, this repository's Settings > Secrets and variables > Actions**: two repository **secrets**, `COOLIFY_DEPLOY_URL` with the whole webhook and `COOLIFY_TOKEN` with the token.

GitHub only learns that Coolify took the request. The first line of the next run says which version it was.
An update stops a price run that is going on. That does no harm: the next one delivers what is missing.

## Settings

| Variable | Used by | Default | What it is |
|---|---|---|---|
| `KORTOPIA_SERVER` | both | none | The server's address. It must be https, except for a server on the same machine |
| `KORTOPIA_SYNC_KEY` | both | the keychain on a Mac | A sync key of the server. Never give it as an argument, or write it in a file here |
| `KORTOPIA_LANGUAGES` | import | `en,ja,zh-tw,zh-cn` | Which languages to import |
| `KORTOPIA_FOLDER` | both | `/data` in the image, `~/Library/Application Support/kortopia-sync` on a Mac | What is kept |
| `KORTOPIA_SYNC_VERSION` | the compose file | `latest` | Which image to use |

## Work out the prices again

Every day's file is kept, so prices can be made again when a rule was wrong:

```sh
kortopia-sync prices --again 2030-06-15               # one day
kortopia-sync prices --again 2030-06-01 2030-06-15    # from one day to another
```

Mostly you don't have to. When a card's references or the rules have changed, the daily job works all kept days out again by itself, newest first, and new cards get prices for the earlier days too.
`--trust` delivers although much less is there than the time before. Use it only when you have seen why. All can be tried first with `--dry-run`.

In Coolify, write such a command in the service's **Terminal**.

## Backup

**The price files are the only thing here that can't be fetched again**, as Cardmarket only has today's. They take about 600 MB a year.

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
If you restore the *server* from a backup, run `kortopia-sync prices --again` for the days since the backup, and the import once. Both see by themselves what else is missing.

## Work on it

```sh
python3 -m unittest                            # the tests, some seconds
docker build -t kortopia-sync:try .
scripts/tryout.py kortopia-sync:try            # both jobs against the server's own image, with invented cards. Some seconds
scripts/check_no_data.py                       # no data in the repository
```

[CLAUDE.md](CLAUDE.md) has the rules for changes.
