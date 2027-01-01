# How it works

One program in Python with two jobs. It only uses what comes with Python, apart from `cardcorpus --prepare`, which is run once by hand. The server's contract is `docs/API.md` and `api/openapi.yaml` in
[kortopia-server](https://github.com/frankbille/kortopia-server).

```
TCGdex's repository  ──> import (Mac) ──> sets, cards with references ──┐
A folder of cards    ──> import (Mac) ──> cards collected by hand ──────┤
5 picture sources    ──> import (Mac) ──> pictures ─────────────────────┼──> Kortopia server
the app's cardtool   ──> import (Mac) ──> fingerprints of the pictures ─┤
Cardmarket's list    ──> import (Mac) ──> only says which products are wrong
Cardmarket's file    ──> prices (Coolify) ──> prices ───────────────────┤
PokeInvest           ──> prices (Coolify) ──> prices for graded cards ──┘
                              ^── cards and references, and which graded cards are needed, from the server
```

The two share nothing but the server. A card's **references** say which product each of its versions is, at Cardmarket and at TCGplayer. The import works them out and
delivers them with the card, and the price job reads them back. So the container needs no list of cards, and a new set gets prices as soon as it is imported.

## The files

| File | What it does |
|---|---|
| `__main__.py` | The commands, the settings, and what the exit code is |
| `web.py` | Fetching politely: a few connections, a pause, trying again, backing off |
| `server.py` | The server's API for delivering |
| `files.py` | Files that are whole or not there, and the lock |
| `prices.py` | The daily job: fetch, keep, deliver, and catch up earlier days |
| `cardmarket.py` | The price file, and what a version costs |
| `graded.py` | The part about graded cards: what to look up, how often, what is remembered, and delivering it |
| `pokeinvest.py` | How PokeInvest answers, **which of its cards and grades are ours**, and which prices are good enough |
| `printings.py` | A card's versions, and which product belongs to which. **The price rules** |
| `literals.py` | Reads the data out of TCGdex's TypeScript files, without running them |
| `tcgdex.py` | Sets and cards from TCGdex's repository |
| `expansions.py` | Cardmarket's list of products, and **which products are in another language** |
| `collected.py` | Reads the folder of cards that are collected by hand, and checks all of it |
| `joining.py` | Brings those together with TCGdex's cards and the ones on the server. **Which id a card gets** |
| `pictures.py`, `cardcorpus.json` | Where a card's picture is, and fetching it |
| `cardcorpus.py` | CardCorpus' bulk download: making the list of what is where in it, fetching single pictures out of it, and showing which cards have one |
| `fingerprints.py` | Building the app's `cardtool`, and having it make the scanner's fingerprints |
| `importer.py` | The import: compares with the server, asks before removing, delivers |

The image only has the first nine, without `printings.py`. `.dockerignore` lists them: a new file for the price job must be added there.

## Ids

A set is `en/sv01`, a card `en/sv01-001`, a version `reverse-pokeball`. **Portfolios point at these, so they never change.** They are TCGdex's own, made the way
TCGdex's server and the app's `Tools/tcgdex.py` make them. For English, all 21,439 card ids and 202 set ids were the same as in the app (December 2026).

A version is `kind-foil-subtype-stamps`, without what is empty. `unlimited`, `blue-border` and the 30th anniversary stamp say nothing and are left out,
and so is the foil `firework` in Legendary Collection: every reverse card there has it, and TCGdex only began to say so in 2026.

Cards that are [collected by hand](#cards-that-are-collected-by-hand) get ids of the same kind.

When TCGdex corrects a version's name, the import asks before the card gets the new one, as a copy in a portfolio with the old name then has no price.

## The price rules

The amounts, from Cardmarket's file, in euro:

1. **Market** is the trend. Without one, the average of 30 days, and then the average. **Low** is the lowest. 0 is the same as nothing.
2. A **reverse** version has the amounts that end in `-holo`, all others have the plain ones. Cardmarket has both kinds in one product.
3. A pattern, such as `reverse-pokeball`, that has a product of its own uses the plain ones if the `-holo` ones are empty. Only the patterns listed in `cardmarket.py`:
   a stamp, such as `reverse-staff`, may only have the ordinary card's product, and would get its price. A new pattern gets no such price until it is added.
4. The **day** is the one that the file says it was made, not when it was fetched.

Which product, in `printings.py`:

1. **New sets** (`sv`, `me`, `mfb`, `30th`): each version has the product that TCGdex gives it. A product on the card itself is that of its first plain version and its reverse.
2. **Older sets**: editions and stamps often share one product. Its price goes to **the most ordinary one**, and the others get none. Ordinary is: no special foil, stamp or subtype first,
   then unlimited before 1st edition, then the one that fits the card's rarity (holo or not).
3. If only the 1st edition has a product, it is the unlimited one's too, and the price goes to the unlimited one.
4. **The later EX sets** list their reverse cards as normal or holo with the set's logo. Those are reverse versions here.
5. **White Flare**: on 36 cards TCGdex has the products of the Poké Ball and the Master Ball the wrong way around. The Poké Ball is the higher product number there.
   The app sees it by comparing with prices in dollars, which we don't fetch, so the 36 cards are listed.
6. **Chinese cards get no prices.** TCGdex only gives them the Japanese card's product, and the Chinese card is worth something else.
7. **Japanese**: when different cards have the same product, one of them is wrong and nobody knows which, so none gets a price. In English it is on purpose
   (Jungle has one product for the holo and the ordinary card), and it is as in the app.
8. **Japanese: the product of another language gives no price.** See [below](#products-of-another-language).

**A price we aren't sure about is left out.** No price is better than a wrong one.

The rules for English are a port of the app's `TCGdexPriceSource.swift` and `TCGdexOlderPrices.swift`. The app's own code was run on all English cards with the same price file:
all 32,409 prices were the same, except on the 36 cards above, where our copy of the app had no dollars to compare with. If the app's rules change, change them here too, and add 1 to `RULES` in `prices.py`.

### Products of another language

TCGdex sometimes gives a card the product of the same card in another language. In January 2027 that was so for all 173 cards with a product in `ja/M6a`: they had the simplified Chinese ones.

Cardmarket's price file doesn't say what a product is. Its public list of products has two numbers for each: its **expansion**, and its **card**, which is the same in all languages. No language is named, but each language of a set has an expansion of its own.
So the import looks at all Japanese cards together, in `expansions.py`. A card loses a product, and with it the price, when:

1. **the expansion is the English one**: at least half of its products are on English cards at TCGdex;
2. **an earlier expansion has the same cards**, and isn't the English one. Cardmarket makes the Japanese one first. The same means that at least 80 percent are in both, seen from either side. It is enough that it holds for the cards our set has there, when that is
   most of the set: a Chinese set can have the cards of several Japanese ones. It doesn't count when the expansion is for another version of the cards, such as the Poké Ball ones in `ja/SV2a`: then the set uses over half of it, and most of those cards have a
   product in an earlier expansion too;
3. **the rest of its set is in another expansion**, which has that card as well;
4. **the product isn't in the list**, so nobody can tell.

Nobody keeps a list of sets for this. The import says which sets it was about, how many cards, and which expansions. It is no failure.

- **An expansion that there is only one of is kept**, also if cards in several languages share it.
- **When TCGdex is corrected**, the next import finds nothing wrong, and the prices come back for all kept days, without a question.
- **The price job has no part in it.** It only knows the references that the import delivered.
- **The list** is 14 MB, and is only fetched when there is a newer one, which is once a day. What is needed of it is kept in `cardmarket-products.json.gz`. If it can't be fetched, or has less than 90 percent as many products as before, the one from last time is used.
  Without any, the Japanese cards keep the products they have on the server, and new ones get none. The run fails in both cases.
- **If TCGdex has less than half of an English expansion**, the import doesn't know that it is English, and a later Japanese one with the same cards would be taken for another language. No set was like that in January 2027.
- **English cards aren't looked at**, as their prices follow the app's rules.

## The price job

In the folder, which is a volume in Coolify:

| | |
|---|---|
| `price-files/cardmarket/<day>.json.gz` | Every file there ever was, 1.7 MB each. **Can't be fetched again** |
| `price-files/cardmarket/not-used/` | Files that weren't as they should be, to look at. Can be deleted |
| `delivered/cardmarket/<day>.json.gz` | What the server was given for the day, and from what it was made |
| `delivered/cardmarket/given.json.gz` | Every price there ever was, and whether the server may still show it |
| `fetched.json`, `newest-delivered` | The mark of the last file, and the day that `health` looks at |

1. **Fetch.** Cardmarket is asked for the file only if it is a newer one. It is read all through before it is kept, and is refused when it is cut off, has another shape, an amount that isn't a number, or prices for less than 90 percent as many products as before.
2. **Work out.** For each kept day, newest first. A day is skipped if nothing it was made from has changed: the file, the references on the server, and `RULES`.
   So after an import all earlier days are worked out again, with only the differences sent. The earlier days get 20 minutes per run at the most, and the next run goes on.
3. **Deliver** what is different from `delivered`. If more than 10 percent of the prices would go, nothing is delivered.
4. **Take away what is gone.** The server shows the newest day that a version has, however old. So a price that is gone has to be said, as a line without amounts on the newest day:
   - compared with every price there ever was (`given.json.gz`), not only with the day before. A card that was removed and comes back would otherwise show its old price;
   - before an earlier day is delivered, for what has a price then and none today. Otherwise the old price would be shown as today's.
5. What is about to be sent is written down first, as `unsure`. A run that is stopped then still knows what the server may have.

It says when Cardmarket has 20 or more single cards that no card on the server points to and that weren't there a month ago. That is mostly a new set. It isn't a failure.

**When it fails** (exit code 1): the file couldn't be fetched or used, the server couldn't be reached or refused something, the newest file is 3 days old, or the server has no cards or no references. The parts don't stop each other: without a new file, the days we have are still delivered.
A server without cards is a failure because it is one: somebody has to run the import. The price file is kept all the same, and the prices come for that day later.

## Prices for graded cards

A card in a grading company's case sells for something else than the card alone. `graded.py` runs at the end of the price job, after the ordinary prices are delivered. Without `KORTOPIA_POKEINVEST_KEY` it isn't run at all.
The server says which cards somebody has graded, [PokeInvest](https://www.pokeinvest.io/developers) is asked about each, and all grades in the answer are delivered, in US dollars, as the source `pokeinvest`. A server that doesn't know such prices answers 404: then it is skipped.

**Which card.** PokeInvest is asked by the card's product number at TCGplayer, which the import takes from TCGdex. Ordinary, reverse and 1st edition cards often share one number. So all of this has to fit, or there is no price:

1. the product number in the answer;
2. the language: the name of a Japanese set says "Japanese", and that of an English one names no language. Cards in other languages are never matched;
3. the card's number, as `009`, `9` and `9/SM-P` are the same;
4. for English cards, the name: all words of the shorter one are in the other, apart from those that say little, as `ex` and `V`. The Japanese ones have their names in English there;
5. the printing. PokeInvest writes it in brackets, as in `Pebblit [Reverse Holo] #7`, and lists the others with the same number. Exactly one must be ours:

| Our version | In brackets |
|---|---|
| `normal` | Nothing |
| `holo` | Nothing, or Holo. Only Holo if `normal` has the same product |
| `reverse`, and a pattern or the set's logo if it is the only reverse one in that product | Reverse Holo |
| `reverse-pokeball`, `reverse-masterball`, `holo-cosmos` | Poke Ball, Master Ball, Cosmos Holo |
| `holo-rainbow`, `holo-gold`, if it is the card's only version | Nothing, or Holo, and no other printing is listed |
| `normal-1st-edition`, `holo-1st-edition`, with `shadowless` too | 1st Edition |
| `normal-shadowless`, `holo-shadowless` | Shadowless |
| Anything else, such as stamps | Not known, so it isn't looked up |

Every other version of ours that has the same product, or none that we know, must also be listed by itself, and under something else. Otherwise its sales could be among those of this one. A ball pattern only needs that of other versions with the same ball, such as a stamped one, as nothing else is called that. A printing that is named outside the brackets, as in `Pebblit 1st Edition #7`, is never used.
If ours is another than the one in the answer, a second lookup by PokeInvest's own id gets it. That id is remembered, so the next time takes one.

**Which grade.** `GRADES` in `pokeinvest.py`, one company at a time. Left out: CGC 9.5, BGS 10, Authentic and companies that the server doesn't know. [DECISIONS.md](DECISIONS.md#prices-for-graded-cards) says why.

**Which prices.** The middle price of 3 sales or more, the newest at most 180 days old. Each day, a price whose newest sale has become older than that is taken away, also without a new lookup.

**The lookups.** 450 a month at the most, of the 500 in the plan.

- Each one is counted in the folder before it is made. Each answer also says how many are used, and the higher number counts. So a lost folder, a run that was stopped or a try by hand with the same key doesn't break the limit.
- Cards that were never looked up come first, as many as there are lookups for. Then cards without a price, after 30 days, and then the others after 7 days, the oldest first. Those share what is left of the month evenly over its days.
- Their month begins on the 1st, but they don't say in which time zone. Ours begins at noon UTC.
- After a 429 that says that all are used, nothing is asked again that month. Any other 429 only stops that run.
- A new card whose answer can't be used waits a week, and one that the connection was lost for waits a day. After that such new cards come last, so that they don't keep the others from being looked up.
- No request is made a second time by itself, as it would count.

**What is remembered**, in `graded/pokeinvest.json`: the count, and for each card what it was looked up by, when, its prices, and which grades the server was given. An answer is kept before the next lookup, and delivered at the end with the day it was looked up. If the file is lost, the cards are looked up
again. For each grade that somebody has and that has no price, the server is told so once, as it may still have an old one. What can then not be taken away is an old price for a grade that nobody has now, or for a card without a product.

**Taking away.** A grade that is gone goes at once. If all of a card's prices are gone, they stay until the next lookup says the same, a week later: the source may have a fault. A card whose product number is another one or gone loses its prices at once, as they were of something else.
The same goes when other versions that its sales could be mixed with have come to share its product.
If that happens to more than a tenth of the cards with prices on one day, and more than 2, their prices stay and the run fails: an older version of the import may have been run.
The same limit goes for cards that the source suddenly has nothing for: with more, all of them stay and the run fails until it has something again, as it is likelier that the source has changed. No price goes before a new lookup after that. In both cases `--trust` takes the prices away after all: in the second case those of the cards that are in doubt so far. If no card on the server has a number, nothing is changed.

**When it fails**, the ordinary prices are already delivered, and the run ends as failed: no connection, a key that isn't taken, an answer that can't be used, a stop that came too early, or a server that refuses something. Answers that can't be used change nothing, and after 3 in a row the source is left alone that day.
Coolify turns a task off when it fails 10 times in a row, and the ordinary prices would stop with it. So every 7th failure in a row of this part is said, but doesn't count.

**What the source gets to know**: the product numbers, the key and the address of the machine. The `User-Agent` is `price-sync`. The log has only numbers, and never says which cards somebody has.

## The import

1. **Cards.** The packed TCGdex repository is one file of 15 MB. It is parsed as data and never run. The result is compared with `GET /ingest/cards`, and only the differences are sent.
2. **Removals.** What the server has and TCGdex doesn't is shown, and you are asked. The same for cards that would lose a version, or the product of a version at one of the two shops: a copy in a portfolio would lose its price.
   If you say no, those cards stay just as they are, and the rest is delivered. Nobody to ask, or more than 10 percent of a language (and more than 20 cards): not done, and the run fails and says how to do it.
   A [product of another language](#products-of-another-language) that is left out is such a loss, so it is asked about the first time.
   With `--set`, the tenth is of that set alone, so a whole set that loses its prices is refused there. Run it without `--set`.
   A card whose file can't be read isn't gone, and neither is its set. It keeps its place among the others, and its product still counts as taken. If over 1 percent of the files can't be read, or a set's own file, nothing is changed at all.
3. **Pictures.** The newest sets first, in groups of 90 cards: fetch, keep, deliver. Then the next. A group that is delivered is done, so stopping costs little.
4. **Fingerprints** for the scanner, in groups of 2,000 cards: make, deliver. See [below](#fingerprints).

Pictures come from the same three places as in the app, from a fourth for Japanese and Chinese, and from a fifth for 30 single cards. The most trusted first.
Those from the folder of collected cards come [before or after them](#cards-that-are-collected-by-hand), by their size.

| Source | What | Pace |
|---|---|---|
| TCGdex | Most of them. WebP in two sizes. Its `index.json` says which exist | 4 at a time, 10 a second |
| images.pokemontcg.io | Some English sets that TCGdex lacks | 2 at a time, 2 a second |
| CardCorpus | **Only the pictures listed in `cardcorpus.json`**, which are chosen by hand in the app | 1 a second |
| CardCorpus' bulk download, on Hugging Face | Japanese and Chinese cards that TCGdex has no picture for, see [below](#cardcorpus) | 4 at a time, 10 a second |
| Scrydex | **Only the 30 cards of `en/30th-c`**, the 30th Classic Collection, by the list `SCRYDEX` in `pictures.py` | 1 every 2 seconds |

- All but TCGdex's are PNG and AVIF, and are made into JPEG: PNG is five times as big as needed, and the server can't read AVIF. The server makes their small size.
- What is transparent becomes white. `sips` makes it black in an AVIF, so it is first drawn on white. That gives a picture with a wider range of colours, which has to be made ordinary again: the server doesn't look for that, and its small pictures would be pale.
- A less trusted source is only used if the better one says that it has nothing. If the better one is busy or away, the card waits for the next run.
- A source that turns us away or can't be reached for 30 minutes is left alone for the rest of the run, and the run fails at the end.
- What wasn't there is asked for again after 30 days.
- If TCGdex's list has less than 90 percent as many pictures as last time, no pictures are changed: the less trusted sources would take over. What we got from TCGdex once stays the first choice, also when the list forgets it.
- When a new large picture comes without a small one and the server was given an old small one, we make the small one and send it too. The server only makes one if it never got any.
- A picture is never removed from the server, also when its source no longer has it.

### Cards that are collected by hand

`KORTOPIA_COLLECTED` is a folder that one person fills, for sets that TCGdex doesn't have (#23). README.md says what is in it. It is only read, and nobody has checked it: a file that isn't as it should be is named, and the rest goes on.
A symbolic link, a picture outside the folder and a PNG that isn't whole are refused.

**Ids** are made the way TCGdex makes them:

| In the folder | The id | Shown as |
|---|---|---|
| Set `MOSS1C`, card `007` | `zh-cn/MOSS1C-007` | `007/064` |
| Letters for a number, such as energies in a deck: `WAT` | `zh-cn/MOSS1C-WAT` | `#WAT` |
| Promos: `SMP`, `SSP`, `SVP`, `MP`, `30thP` | `zh-cn/SV-P-007`: what the cards print, and TCGdex's ids of those sets in the other Asian languages | `#007`, and the scanner reads `007/SV-P` |
| No printed number: `NaN4` | `zh-cn/SV-P-no-` and the first 10 characters of the picture's SHA-256 | `#SV-P` |
| Only letters printed, on several cards: `FIR-3` | `zh-cn/SV-P-FIR-` and the same | `#FIR` |

The number in `NaN4` or `FIR-3` only counts, and moves when a card is added before it. So it is never in an id. Such a card is known again by its picture, or by the number it had last time if its name is the same and somebody says yes.

**What the server remembers.** A card from the folder has `collected` in its `extra`, which the server keeps and doesn't send to phones: its number in the folder, the picture's checksum and width, TCGdex's id if TCGdex has it too, what the folder filled in, and the folder's code for the set if ours is another one.
A card that only TCGdex has, in a set that has another code there, has TCGdex's id as `tcgdex` in `extra`. This is the only record. So nothing depends on a file on one Mac, and an import without the folder knows which cards to leave alone.

**Together with TCGdex:**

- An id that is on the server is never given up, and never comes to stand for another card. If TCGdex or the folder writes `1` where we have `001`, ours stays.
  This holds the other way too: if TCGdex's set was on the server first, under another code than the folder's, the cards from the folder come under TCGdex's, also when nobody says so any more.
  A card of TCGdex's that would get the id of another card is left out, and the run fails and says so.
- A set with the same code, and at least half of the names the same where both have a number, is one set. TCGdex's data is used, and the folder fills in rarity, versions, the English name and `printed` where TCGdex has none. In `collected-sets.json`, a person has the last word about the set.
- **Nobody guesses.** The same code with other cards, or another code with the same cards (3 or more, and more than half): what the server has stays, what is new doesn't come, nobody is asked about removing any of it, and the run fails and says why.
  The same number with another name: what the server has stays, a new one is TCGdex's, and the run says so. Such a card gets no picture from TCGdex, as it could be the other card's.
- What the server has from TCGdex isn't the folder's to change. A card in the folder with the same number and another name is left out, also when TCGdex loses its card: then the usual question is asked.
- A card that waits for an answer keeps its place among the others, so an import with the folder and one without it give the same order. After a yes, the others move up.
- A card whose file can't be read at TCGdex today stays as it is, also when it is called something else there.
- TCGdex lists many Chinese sets without cards. Their size, date and series are used if the name is the same too: it has one under another set's id, and one with another set's name.
- **What can't be done by itself:** TCGdex calls promos without a number `no1`, `n` and whatever else somebody thought of. If its set has one with the same name as one of ours, nobody can say if it is the same card. Ours stays, theirs is left out, and the run says so.

**Removals.** A card that came from the folder and isn't there any more gets a question of its own. The rules are the same as for TCGdex, where a tenth is counted of the cards from the folder.
If the folder is missing or can't be read, or the setting isn't there, nothing is removed or changed. If a single file couldn't be read, nobody is asked either: the card may be in that one.
A card isn't offered for removal if TCGdex has another one with its number: that one would get its id the next time. The server doesn't remember the name of a removed card, so nothing else guards an id after a yes.

**Pictures.** The wider one wins: TCGdex's are 600 pixels, those from the bulk download as wide as its list says, and the folder's as wide as they are. They are made into JPEG as all others, with white where they are transparent, so the fingerprints are made in the same way.
A picture on the server that came from the folder gives way to a wider one from anywhere. One that nobody knows the origin of, as when `pictures.json` was lost, only gives way to one from the folder that is wider than TCGdex's, or with `--again` if nobody else has one.

**Not known**: `versions`. The folder says nothing, so we say nothing: a copy then has no version. If TCGdex gets the card, its versions come with it, and nothing has to be taken back.

### CardCorpus

The pictures from [CardCorpus](https://cardcorpus.com) are the last choice. They stand in until there is a better one.

**Getting them.** CardCorpus asks for its bulk download to be used: 43 parquet files, 22 GB with all languages. `cardcorpus --prepare` reads its lists and writes `cardcorpus.json.gz`: for each of our cards
the width and checksum of its picture, and where in the files it is. That needs `pyarrow`, in a `.venv` that nothing else uses. From then on the ordinary import fetches only the pieces it needs, with nothing but Python.
Each picture is kept when it is fetched, so a stopped run goes on, and its checksum has to be right.

**Which picture is which card's** comes only from CardCorpus' own list of TCGdex's ids (`v1/ids/tcgdex.json` in its repository). Of a card's versions, the first is its ordinary one. No list is made, and the old one stays, if:

- a list can't be read, or has pictures of less than 90 percent of a language's cards;
- two cards have one picture. Only basic energies with letters for a number may look the same: they are printed alike for several sets;
- a picture isn't in the files, or they are stored in another way.

**Not used**: narrower than 250 pixels, the three cards in `LEFT_OUT`, and English cards, whose pictures are chosen by hand in the app.

**What may replace what.** The import looks at the picture that the server has:

| The server's picture | A picture from the bulk download | One from TCGdex |
|---|---|---|
| None | Is used, if TCGdex has none | Is used |
| Came from the bulk download, by its checksum in `pictures.json` | Is used, if TCGdex has none | Replaces it |
| One of TCGdex's wrong ones, by its checksum, while the card is in the list below | Replaces it | Isn't used |
| Anything else, also when we don't know what | **Is never used**, whatever TCGdex says today | As always |

If the folder was lost, the checksums are too. Then the small picture tells: TCGdex gives one, and for the others the server made it. So TCGdex's picture still replaces those.

**TCGdex is wrong** about `ja/M1S-057` to `ja/M1S-092`: it has pictures of other cards in the set. They are in `WRONG_AT_TCGDEX`, and get CardCorpus' picture or none.
Nobody notices by itself when TCGdex corrects them. Look at its pictures now and then, and take them out of the list when they are right: the next import then uses TCGdex's.
(If `pictures.json` or the whole folder on the Mac was ever lost before that, it takes `import --set ja/M1S --again` once.)

**A newer download.** Both revisions at the top of `cardcorpus.py` are fixed, so that a run gives the same each time. To move on:

1. `REVISION` is the newest commit of the [pictures](https://huggingface.co/datasets/cardcorpus/pokemon-card-pictures/commits/main). Its README says which release of the dataset it matches.
   `IDS_REVISION` is the commit of that release's tag in the [dataset](https://github.com/cardcorpus/pokemon-card-dataset/tags).
2. Run `cardcorpus --prepare` with a `KORTOPIA_FOLDER` of your own, and compare the list with the old one: how many cards have another checksum. Look at some of those, and at the 36 and the three above.
3. After the merge, run `cardcorpus --prepare` and the import. Only pictures that are different are fetched.

### Fingerprints

The app's scanner compares what the camera sees with a fingerprint of each card's large picture. The app's own `cardtool` makes them, and there is only that one copy of the code. The server's `docs/API.md` says what a fingerprint is.

**The tool.** `COMMIT` in `fingerprints.py` says which commit of [the app](https://github.com/frankbille/kortopia) it comes from. The first import that needs it fetches only `Packages/CardScanner` of that commit with git, builds it with Swift, and keeps
the program in `cardtool/<commit>` in the folder. Git checks that it got exactly that commit. We give `cardtool index` a list of cards in the form it reads, where each "card" is a picture with its checksum as the id, and read the `.prints` files it writes.

- **The method**, such as `vision2-crop1`, is read from what the tool writes, when it is built and again for everything it makes. If the server doesn't know it, nothing is made or sent, and the run fails and says so.
- **To move to a newer cardtool**, change `COMMIT`. If it has another method, the server must know that one first. All fingerprints are then made again by themselves, and the old ones stay for the apps that use them.
- **The size.** TCGdex's pictures are used as they are, 600 by 825. All others are scaled to that first, whatever their shape, because that is what the app does with them in `Tools/tcgdex.py`. It is a part of the method that `cardtool` can't see: if the
  app ever changes it, `CardGeometry.version` has to be raised there too.
- **Vision fails when several programs use it at once.** `cardtool` waits for its turn by a lock in the app's shared folder, and we give it that same lock. The import says when it waits.

**Which cards.** All that the server has, in the languages of the run.

- What the server's list has is compared with the large picture that the server has *now*. Only cards that lack a fingerprint, or have one of another picture, are made. So nothing is remembered between runs, and a stopped run goes on by itself.
- **MEP 120 has no picture anywhere**, and is printed with the artwork of MEP 028. As in the app, it gets the fingerprint of that card's picture (`BORROWED`). Its own picture wins on the day there is one.
  The 30th Classic Collection is in that list too, for as long as a card's picture from Scrydex isn't on the server. The app itself still compares those with the originals' pictures.
- **A fingerprint is never removed**, only replaced.
- A picture that the server has and this Mac doesn't can't be used, as a sync key can't fetch pictures. The run then fails and names some. `import --again` fetches what TCGdex and the English sources have. It doesn't fetch those from CardCorpus' bulk download,
  as nobody can know any more that they came from there. So keep `pictures` and `pictures.json` together.
- A picture that `cardtool` can't read is left out, and the run fails and names the card. More than 10 at a time are not the pictures' fault, and stop it.

Without Apple's command line tools, or on Linux, the import says that the fingerprints were left out, and is otherwise the same.

**Small pictures** (3,513, nearly all in traditional Chinese) get a fingerprint too, as it is better than none. It is less sure: see [DECISIONS.md](DECISIONS.md#fingerprints-for-the-scanner).

## Left out on purpose

- **TCG Pocket** (a game) and **jumbo** cards, as in the app. Two cards only have a price as jumbo, so they have none here (`mep-Museum`, `svp-500`).
- **829 cards in simplified Chinese.** They are Taiwanese sets that TCGdex lists a second time, in traditional characters. Mainland China has other sets. 48 cards are left.
- **`printed`**, what the number on the card reads as, is only made for English, and for collected cards whose set has a size in `collected-sets.json`. The app works it out for the others.
- **English names of Asian cards.** TCGdex has none. Collected cards have those from the folder, as `names.en`. One that doesn't fit the card's own name is corrected if the card says how (it prints `GX` and the name ends in `V`), and otherwise left out.

## Testing

- `python3 -m unittest`: all rules, with invented cards and pretend servers. The pictures are drawn by the tests. It must also work with Python 3.9, which is `/usr/bin/python3` on a Mac.
- `.venv/bin/python -m unittest tests.test_cardcorpus`: the same with `pyarrow` (see README.md), for the one test that reads a real parquet file. It is skipped without it, also on GitHub.
- The tests of the fingerprints use a pretend `cardtool`, and never fetch or build the app's. After a change to `COMMIT` or to how pictures are given to it, run the app's own checks of the scanner with the fingerprints that the server got: "Checking the scanner" in its
  `docs/ARCHITECTURE.md`. No answer may be wrong that was right.
- `scripts/tryout.py <image>`: both jobs against the server's published image and a PostgreSQL of its own, with invented data and sources. It covers what the pretend server can't: that the real one takes what we send.
- `scripts/check_no_data.py`: looks at every file in the history. It is the first step on GitHub. Of `.json` files it allows only `cardcorpus.json`, and `renovate.json` while it is small.
- For trying by hand without the real sources: `KORTOPIA_PRICE_FILE`, `KORTOPIA_PRODUCTS_FILE` and `KORTOPIA_CARDS_FILE` are addresses to use in place of Cardmarket's two files and TCGdex's.
- `KORTOPIA_POKEINVEST_ADDRESS` is the same for graded cards, in place of PokeInvest.
- After a change to the price rules, compare with the app on real cards, on your own machine, and delete the data afterwards.

Measured on 28 December 2026 with all four languages:

| | Time | Memory | Sent |
|---|---|---|---|
| Import, all 42,644 cards, first time | 12 s | 560 MB | 412 sets, 42,644 cards |
| The same again | 8 s | 560 MB | nothing |
| Pictures from TCGdex | about 9 a second | | 95 KB per card |
| CardCorpus' list, 20,840 cards (30 December) | 45 s to 75 s | 430 MB | nothing |
| Pictures from CardCorpus | about 8 a second | | 210 KB per card |
| Fingerprints, all 42,628 cards, first time, with building the tool (30 December, M2 Max) | 6 min 38 s | | 132 MB |
| The whole import without news, before and with fingerprints | 12 s, 12 s | | nothing |
| Prices, first time (43,952) | 5 s | 96 MB | 32,409 en, 11,543 ja |
| The same again | 0.7 s | 74 MB | nothing |
| The container while it waits | | 1 to 3 MB | |

Measured on 31 December 2026 with a folder of 13,678 cards in 140 sets, 3.9 GB, all but 9 of the pictures 300 pixels wide:

| | Time | Size |
|---|---|---|
| Cards, first time | 8 s | 98 MB in the server's database, with the fingerprints. A phone gets 0.7 MB |
| Pictures, first time | 5 min | 0.9 GB sent and kept on the Mac, 1.3 GB on the server |
| Fingerprints, first time | 3 min 30 s | 42 MB sent, and the same for each phone |
| The same again, with reading and checking the whole folder | 11 s | nothing |

## Pitfalls

- **TCGdex's API is behind its repository**, by days or weeks. The app uses the API, so for a while some cards can have another price or version there.
- **Cardmarket's numbers are JSON on one line.** The file is read product by product, as all of it as objects takes ten times the memory. The text around the products is checked, so a change of shape is found.
- **A price that was wrong is taken away on all kept days**, with a line without amounts for each. The server then has an empty price for those days, so the value over time no longer counts it on any of them, and the phones hear of it.
  The price files are still there, so nothing is lost if the rule was wrong.
- **PokeInvest's product numbers aren't a key.** TCGplayer has one for several printings. An answer without a second look at the printing would give the ordinary card's price to the reverse one.
- **A lookup that is lost is used all the same.** So nothing may ask twice, and the connection isn't kept: a dead one would cost a lookup.
- **The sync key can't read prices from the server.** `delivered` is the only record of what was sent. If all of it is lost, the days are sent again, but an old price that no longer exists can't be taken away.
- **Coolify's scheduled task** is stopped by a new deployment, and it doesn't stop the program when its own timeout runs out. A lock makes sure that two runs never use one folder.
- **Coolify's proxy** wants a delivery within 60 seconds. Therefore pictures go at most 15 MB at a time.
- **A server that is restored from a backup** has fewer prices than `delivered` says, and nothing here can see that. Run `prices --again` for the days since the backup. Another server's address is seen: everything is then delivered again.
- **More than a tenth refused** by the server means that it saved nothing of a delivery. The import then sends it again without the lines that were refused, if it was told all of them.
- **`caffeinate`** keeps a Mac awake during the import, but not with the lid closed. It goes on when the lid opens.
