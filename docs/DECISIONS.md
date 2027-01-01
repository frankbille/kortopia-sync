# Decisions

What was chosen for the first version, why, and what was turned down. Looked up on 28 December 2026. Change a decision by changing this file in the same pull request.

## In short

| Question | Choice | The reason in one line |
|---|---|---|
| Language | Python, only its own library | It is on the Mac already, the image is small, and there is nothing to update but Python |
| How it runs | Prices in Coolify, import on the Mac | Prices are small and daily, pictures are big and seldom |
| Cards from | TCGdex's repository as one file | 1 request, not 43,000 |
| Prices from | Cardmarket's price file | Free, daily, in euro, and what the app uses |
| Which product is which version | Worked out by the import, stored on the server as references | The price job then needs no card data |
| Prices for graded cards from | PokeInvest, with a free key | Real sales for each company and grade, and it may be shown |
| Old price files | All kept, packed | They can't be fetched again, and rules can turn out to be wrong |
| The scanner's fingerprints | Made by the app's `cardtool`, built from a fixed commit | One copy of the code, and Git proves which |
| Storage | Files in a folder | One writer and small amounts: a database would only be more to look after |
| Watch | A second scheduled task | Coolify tells about failed tasks, but not about an unhealthy container |

## Python and not Kotlin

The owner knows Kotlin, and the server is written in it.

| | Python | Kotlin on the JVM |
|---|---|---|
| On the owner's Mac | There already | A JDK, or a bundled one of 40 MB or more |
| Image | 80 MB, 37 MB to fetch for two platforms | About 200 MB, or a trimmed Java to look after |
| Memory of the daily job | 96 MB at most, and 1 to 3 MB while waiting | More: the server's small Java programs begin at about 100 MB |
| Libraries | None | JSON at least, and a build with Gradle |
| Rules to share | The app's tools for cards are in Python | None |
| Wrong types are found | By tests | By the compiler |

Kotlin's compiler is the loss. It would be the better choice if this grows to several times its size. The numbers for Kotlin are estimates and weren't measured.

**Turned down as well:** TypeScript, which could run TCGdex's files, but running what somebody else wrote is just what we don't want. A database. A framework for scheduling: Coolify has one.

## Two jobs in one program

The owner decided this during the first version: prices in Coolify, and the import by hand from the Mac. They share the rules for talking to the server.
The import works the same without a person: `--allow-removals` replaces the question. So it could be scheduled one day, but not in this image, which only contains the price job.

## The references carry the version

The server stores references without looking at them. We write one line for each version that has a price we are sure about: "the price of `reverse` on this card is that of product 1234".
All the difficult rules are then in the import, in one file, and the price job only looks up.

**Turned down:** storing TCGdex's raw references and working out the versions in the price job. The job would need rarity, stamps and more for each card, and the image half of the import.

## Prices

- **Only Cardmarket**, for cards that aren't graded. Another source is a file like `cardmarket.py`, and a folder of its own beside `price-files/cardmarket`. Nothing more general was built, as nobody knows yet what another source looks like.
- **TCGdex's API for prices** was turned down: a request per card, and its prices are from the same file.
- **Chinese cards have no prices**, as the only product known is the Japanese card's.
- **Japanese cards with the product of another language have none**, see [below](#products-of-another-language).
- **A failure is a failure.** An empty server, or a file with a price for none of its cards, ends the price job with an error, since the prices aren't there and somebody must do something.

### Products of another language

For [#21](https://github.com/frankbille/kortopia-sync/issues/21), looked at on 1 January 2027. How it works is in [ARCHITECTURE.md](ARCHITECTURE.md#products-of-another-language).

**What was counted.** 11,012 Japanese cards in 94 sets have a product. Each set has an expansion of its own at Cardmarket, and two sets have a second one for other versions of the same cards. None is shared with English.

- **The rule takes the price from 173 cards in one set, `ja/M6a`**, and from no other card. That is so for any limit from 40 to 100 percent of the same cards, so 80 isn't a fine line.
- **Compared with CardCorpus**, which says the language of most products: 11,287 of the 11,554 Japanese references are right, the 173 are simplified Chinese, and 94 it doesn't know. In the four pairs of a Japanese and a simplified Chinese expansion with the same
  cards, the Japanese one always has the lower number.
- **One English set has the same fault in part**: 48 cards in `en/xyp` have products of Japanese promos. It is left as it is, because English follows the app's rules, and would have to change there too.

| Turned down | Why |
|---|---|
| A list of sets, or only `M6a` | Somebody would have to notice the next one, and when TCGdex is corrected |
| Using the product in the Japanese expansion instead | Both expansions have the same cards in the same order, so it could be worked out. But that would be two guesses in a row: which expansion is Japanese, and which of several pictures of a card is which. Without a price, the first guess can do no harm |
| CardCorpus' product numbers | It has the right ones for `ja/M6a`. It would be a new source of products, and belongs to #26 and #29 |
| Looking in the price job | It would need the list and all cards every day, for something that only changes with an import |

**What could go wrong:** a Japanese set that is printed again as a whole, with an expansion of its own, looks like another language. At Cardmarket there is one such pair, and TCGdex has no products for either. Its cards would have no price, and the import says so.

## Prices for graded cards

For [#22](https://github.com/frankbille/kortopia-sync/issues/22), 1 January 2027. The owner chose [PokeInvest](graded-prices.md) with a free key on 31 December 2026. How it works is in [ARCHITECTURE.md](ARCHITECTURE.md#prices-for-graded-cards).

**The terms were read again on 1 January 2027.** The free key may [show the prices to an app's users and store them](https://www.pokeinvest.io/data/commercial-use), with the words "Prices by PokeInvest" and a link on the screen where they are. Passing on the raw data isn't allowed. We deliver one amount for each grade, and none of the sales behind it.

| Question | Choice | Why, and what was turned down |
|---|---|---|
| Where TCGplayer's product numbers come from | The import delivers them as references, as it does Cardmarket's | TCGdex has them in the file we fetch already. Asking its API in the price job would be one more source to depend on. It gives 20,506 English and 6,707 Japanese cards a number. The phones fetch 27,213 changed cards once, 0.6 MB |
| Two English cards with one number | Neither gets it | One of them is wrong. At Cardmarket it is on purpose, and stays |
| A version whose sales could be mixed with another's | No price | A number that is shared and a printing that isn't listed by itself look the same as one that nobody sold. It is also so for a version whose product we don't know. 29,743 of the 32,861 English versions with a number can be told apart, and 7,465 of the 7,567 Japanese. Without the rule about unknown products it would be 31,211 and 7,473. Among those shut out are the 1st edition and shadowless cards of the first set |
| Many cards that lose their number or get another on one day | The prices stay, and the run fails | An older import is a likelier reason than that all those numbers were wrong. `--trust` is for when it is right |
| A source that suddenly has nothing for many cards that had prices | The prices stay, and the run fails | An address or a name that has changed looks the same as cards without sales. Many is more than 2 cards, and more than a tenth. So with 1 or 2 graded cards, two lookups a week apart are all there is to go by |
| The limit on sales | 3 sales, the newest within 180 days | It is what the source itself needs for a middle price, and cost nothing more in the test below. Under 3 sales it only has the last one. 5 sales within 90 days would have left 203 grades instead of 372, for little: the newest sale is more than half off the middle price for 15% of the grades with 5 sales or more, and for 20% of those with 3 or 4 |
| Lookups a month | 450 of 500 | 50 are for trying things out by hand |
| How often | A week | The source uses sales of the last 14 days at the least, and only 40% of those on eBay have reached it within a week. So a price hardly moves in less time |
| A card that isn't there, or has no price | Again after 30 days | It would otherwise use as many lookups as one that has |
| New cards | At once, before all others | Somebody has just added it, and waits |
| A 10 from Beckett | Left out | Beckett has two kinds of 10, and it doesn't say which |
| CGC 9.5 | Left out | Before 2023 that label said Gem Mint, which is the 10 of today. Now it is a lower grade. The sales of both are in one price |
| Authentic | Left out | It doesn't say if the card was altered, and the server has a code for each |
| The lowest and highest sale | Not delivered | One odd sale decides them |

**Tried with real cards on 1 January 2027**, with 49 lookups: 28 English and 11 Japanese cards, chosen because people are likely to have them graded, and to have versions of many kinds.

| | English | Japanese |
|---|---|---|
| Cards | 28 | 11 |
| Found, in one version or more | 23 | 8 |
| With a price | 22 | 6 |
| Versions, and those with a price | 40, 30 | 12, 6 |

- The answers had 784 prices for grades that we know. 372 were a middle price, and 412 only a last sale, which is left out.
- Leaving out CGC 9.5 cost 32 more, and BGS 10 cost 8. 34 were of SGC, which the server doesn't know.
- No card got the price of another card or printing. One Japanese product number led to the Poke Ball version while ours is the ordinary reverse one. The rule about printings stopped it.
- Old Japanese cards have no number printed on them. The source and TCGdex number them differently, so they get no price.

## Pictures: which other sources there are

The app's three sources have pictures for nearly all English cards, but not for the others (December 2026, before CardCorpus' bulk download and Scrydex):

| | Cards | With a picture | Without |
|---|---|---|---|
| English | 21,439 | 21,408 | 31 |
| Japanese | 13,721 | 7,820 | 5,901 |
| Traditional Chinese | 7,436 | 2,146 | 5,290 |
| Simplified Chinese | 48 | 0 | 48 |

**The owner chose CardCorpus' bulk download** on 28 December 2026, also its small Chinese pictures, until there is something better. What was found:

| Source | Would give | Terms | Remark |
|---|---|---|---|
| [CardCorpus in bulk](https://huggingface.co/datasets/cardcorpus/pokemon-card-pictures) ([guide](https://pokemon.cardcorpus.com/v1/docs/guide.md)) | Nearly all that is missing in Japanese and Chinese, by its own list | "Shared for research and for identifying cards. No licence to them is granted here." Free, no key. Asks for the bulk download and not to be crawled | **Used**, see below. Many Chinese pictures are small, under 400 pixels wide. New and anonymous |
| [TCGdex](https://tcgdex.dev/faq) | What people add over time | As today | Comes by itself with the next import |
| [PTCG-CHS-Datasets](https://github.com/duanxr/PTCG-CHS-Datasets) | Simplified Chinese | "Non-commercial, academic, or research purposes", and not to be made available to others | **Not used**, see [below](#simplified-chinese) |
| [Limitless](https://limitlesstcg.com/legal) | Japanese | Says nothing about programs | Ask first |
| [Serebii](https://www.serebii.net) | Japanese | "All Content is © Copyright of Serebii.net" | Ask first |
| [Scrydex](https://scrydex.com/terms) | Japanese, and the 30th Classic Collection in English | Its permission to show and store pictures is written for users of its paid API | **Used for 30 cards**, see [below](#scrydex). Not for Japanese |
| [pokemon-card.com](https://www.pokemon-card.com/policy.html) | Japanese | Forbidden | Not possible |
| [PokéWallet](https://www.pokewallet.io/terms-conditions) | | Forbidden without permission | Not possible |

Not looked into, as they turned programs away: asia.pokemon-card.com, Bulbagarden, TCG Collector and tcg.mik.moe.

### CardCorpus

**What was checked.** On 28 December a program compared 3,079 of its pictures with TCGdex's, and 829 for cards without a picture were looked at by eye. None was of a wrong card.
Instead, TCGdex turned out to have the pictures of other cards for `ja/M1S-057` to `ja/M1S-092`. All 36 were looked at again on 30 December: TCGdex's were still wrong, and CardCorpus' right.

**What it gives** (the download of 30 December): 11,264 cards, of which 36 had a wrong picture.

| | Cards that get one | Less than 400 pixels wide |
|---|---|---|
| Japanese | 5,931 | 96 |
| Traditional Chinese | 5,285 | 3,373 |
| Simplified Chinese | 48 | 44 |

- **Left out**: two with a watermark, one that is too dark, and one that is narrower than 250 pixels.
- **27 Taiwanese basic energies share 13 pictures.** They were looked at: the cards have no mark of their set, so the pictures are right. Any other cards with the same picture stop the making of the list.
- **Only pieces of the files are fetched**, 0.7 GB. The files with those cards are several GB. Asking its image server for each picture is what CardCorpus asks us not to do.
- **`pyarrow` in a `.venv`** reads the parquet files, once. Its version is fixed in `scripts/cardcorpus.txt`. Turned down: a reader of our own, which is a lot of code for something used so seldom, and needing it for each import.
- **A picture from CardCorpus only replaces what is known to be from CardCorpus, or known to be wrong.** So nothing that TCGdex answers, or doesn't, can make it take the place of a better one.
- **CardCorpus gives no licence** to the pictures: they are shared "for research and for identifying cards". Its lists are CC BY 4.0, and the README credits it with a link.

### Scrydex

**The owner chose it on 30 December 2026, for the 30 pictures of the 30th Classic Collection (`en/30th-c`) and nothing else.** No other source has them. The originals' pictures can't stand in for them:
the reprints have a gold border and a large logo with "30", and `en/30th-c-001` has another background too. (`en/30th-c-019` and `020` are the two halves of one picture, and only the first has the logo.)

- **Its permission to show and store pictures is written for users of its paid API**, and we aren't one. The pictures themselves are open, without an account or a key.
- **The addresses** are those in the Pokémon TCG API's [public list](https://github.com/PokemonTCG/pokemon-tcg-data/blob/master/cards/en/me55c.json). They follow the number printed on the card, with a letter where several cards
  print the same. So `SCRYDEX` is a fixed list, and all 30 were checked by name. The pictures were then looked at, one by one.
- **Any other card is a new choice for the owner**, also when Scrydex has it.
- **The scanner with their own fingerprints** instead of the originals', with the app's `cardtool`. The same simulated scans were done both times, with the new pictures in front of the camera for the reprints. No answer was wrong before or after:

| | Scans | Right, before and after | Asked | Undecided |
|---|---|---|---|---|
| The 30 reprints, 8 times each | 240 | 52, 55 | 184, 182 | 4, 3 |
| Their 32 originals, 8 times each | 256 | 13, 20 | 241, 234 | 2, 2 |
| 349 cards that look like one of those | 349 | 316, 315 | 28, 29 | 5, 5 |
| `scan 45 --each` | 856 | 769, 769 | 82, 82 (2 without the right card) | 5, 5 |
| The app's 48 saved photos | 48 | 36, 36, each with the same answer | 8, 8 | 4, 4 |

  In the photos, the right card is now the best match by its artwork in 47 of 48, and was in 25. It still asks as often, because a reprint has its original's name and number, and only the logo tells them apart.

### Simplified Chinese

**The owner decided on 31 December 2026**, after the research for #17:

- **PTCG-CHS-Datasets isn't used**, neither its cards nor its pictures.
- **The old sets are added by hand**: cards with pictures are collected in a folder on the Mac, and the import reads it. See [below](#cards-that-are-collected-by-hand).
- **New sets are still expected to come from TCGdex.**

What was found out about the dataset, with all of it in [simplified-chinese.md](simplified-chinese.md):

- **Nobody has given permission.** Its [README](https://github.com/duanxr/PTCG-CHS-Datasets#disclaimer-for-usage-of-ptcg-chs-datasets) forbids making it "available to any third parties", which is what our server would have done. Its maintainer
  [says](https://github.com/duanxr/PTCG-CHS-Datasets/issues/10) that it comes from Pokémon Shanghai's channels on WeChat, and that they "can't give permission on behalf of the rights holders". The [terms](https://www.pokemon.cn/termofuse/) of Pokémon Shanghai's website
  allow personal entertainment only. Whether those also cover WeChat is in doubt: the terms there need an account, and weren't read.
- **The data is good.** 13,552 different cards, among them all of CSV9.5C, CS3aC, CBB5C and CSDC with number, printed size, name and rarity. Of the 48 cards that we have too, all numbers are the same, and where the two differ the dataset is mostly right. New sets come within days or weeks.
- **The ids hold for a part**, also for cards collected by hand. TCGdex lists 41 of the sets without cards, 6,865 cards in all. In 36 of them, with 6,082 cards, the codes and sizes fit, but how TCGdex will write the numbers isn't settled. For Gem Packs, promos and sets such as CSDC we have to make up ids.
- **The list would mostly do without pictures.** By a careful guess, 70% of the 6,865 cards share their picture with a Japanese or Taiwanese card, and the scanner could use that one's fingerprint. Without a fingerprint such a card can be searched for, but not scanned.
- **Turned down as well**: offering the cards to TCGdex with a program. It has closed three such pull requests, as it only takes what people write themselves.

### Cards that are collected by hand

For [#23](https://github.com/frankbille/kortopia-sync/issues/23), 31 December 2026. How it works is in [ARCHITECTURE.md](ARCHITECTURE.md#cards-that-are-collected-by-hand).

| Question | Choice | Why, and what was turned down |
|---|---|---|
| Ids of ordinary cards | The code of the set and the number, as printed | TCGdex does it so in the one such set it has cards of (CSMPiC). Ids that look like our own would be safe from surprises, but every card would then be there twice on the day TCGdex gets the set, or have to move |
| If TCGdex writes them otherwise after all | Our id stays, and TCGdex's is translated | An id is in portfolios. The server can't move a copy from one card to another |
| Cards without a number | From the picture's checksum | The count in the folder moves when a card is added. The name isn't enough: some promos have the same name several times |
| Where it is remembered that a card came from the folder | In the card's `extra` on the server | A list on the Mac can be lost or be another one on another Mac, and the server would then be asked to remove cards |
| `versions` when the folder has none | None | `normal` or `holo` would be a guess. It would be in portfolios, and have to be taken from people when TCGdex says something else. The app shows a copy without one just as well |
| What is by hand about a set | One JSON file in the folder | It belongs to the cards, and those must not be in this repository |
| The same card with another name at TCGdex | A person says so, with `same` | In CSMPiC it was 5 of 48 cards, all the same card with other words. But a program can't tell that from a wrong number |

**What the scanner can mix up.** Of 13,678 collected cards with fingerprints of small pictures, 5,390 have another one among them that is at least 0.95 alike in artwork and whole card, in 8,713 pairs. In 6,621 pairs the printed number tells the two apart,
as it is delivered in `printed`. In the other 2,092 pairs, with 667 cards, it doesn't: 142 promos without a number, which differ only in a stamp, 185 cards of the first three Gem Packs, whose size after the line varies, and cards that are in two sets of the same size
with the same number, 59 pairs. There the app has to ask.

## Fingerprints for the scanner

For #2. Looked at on 30 December 2026.

**`cardtool index` was enough as it is.** It reads a list of cards that any program may write, and doesn't care what language they are. So nothing had to change in the app.

| How to use the app's code | |
|---|---|
| **Fetch a fixed commit with Git, and build it on the Mac** (chosen) | 0.5 MB and under a minute, once. The commit is one line here, and Git checks it. Apple's command line tools are enough, without all of Xcode |
| A Git submodule | The same, but each `git clone` and `git pull` needs one more command that is easy to forget, and it fetches the app's whole repository |
| A packed copy from GitHub | About 68 MB, as the app's card data is in it |
| The copy of the app that is on the Mac already | Nobody knows which version that is |
| A program that is built on GitHub | Needs publishing, and signing or a warning from macOS |
| Our own code for it | Must be exactly the same forever. Forbidden by the issue |

**The pictures are scaled as the app does it.** The app makes all pictures that aren't TCGdex's 600 by 825 with ImageMagick first. We do it with `sips`, which every Mac has. For the 1,551 English cards this is about, compared with fingerprints made of the app's own files:

| | How alike, median | The app's 48 saved photos |
|---|---|---|
| The picture as we keep it | 0.93 (pokemontcg.io), 0.97 (CardCorpus) | One card is asked about that was recognised before |
| Scaled with `sips` first (chosen) | 0.99 and 0.99 | As with the app's own |

**Compared with the app's own fingerprints** of the English cards, 19,890 of 21,441 are the same (0.999 alike or more), and the rest are those that are scaled. Six are clearly others (0.70 to 0.86): `g1-28`, `g1-73`, `xy4-65`, `xy6-92`, `xy8-146` and
`xy10-43`. Those in the app were made of the picture of the card with an `a` after its number, which TCGdex shows for them too, and ours are of the right picture. The app's checks of the scanner gave no other wrong answers than with its own.

**Small pictures get a fingerprint.** 3,513 cards have a picture less than 400 pixels wide: 3,373 in traditional Chinese, which is 45% of them, 96 in Japanese and 44 in simplified Chinese. To see what that does, 1,500 English cards got a picture that was shrunk to the
same sizes, and the app's `cardtool scan` tried 450 of them. The scanner wants 0.70 to know a card, and 0.05 more than the next one:

| The card's fingerprint is of | Right | Asked | Undecided | Wrong |
|---|---|---|---|---|
| The large picture | 433 | 13 | 4 | 0 |
| A small one, scaled up to 600 by 825 (chosen) | 437 | 9 | 2 | 2 |
| A small one, as it is | 437 | 8 | 2 | 3 |
| Nothing: the card isn't in the data (300 tried) | | 5 | 285 | 10 |

- A fingerprint moves to 0.85 to 0.87 from that of the same picture in full size (median). 99 of 100 stay above 0.79. But the nearest *other* card is often as near as that, at 0.82 to 0.88.
- Of the three cards that went wrong, two are printed with the same artwork as another card, which has a large picture. The scanner takes them for that one, and doesn't see that the two are alike, as their fingerprints no longer are.
  For the third, a digit was read wrongly, and that was the number of a card that looks a little like it.
- Leaving the small ones out is worse: 3% are then taken for another card, and none are recognised. (In that try all cards with the same artwork were left out too. With those in the data it would be more.)
- **What would help**: better pictures, which nobody has today, or that the app asks instead of deciding by the artwork alone when one of the cards it could be has a small picture. For that the server would have to say which they are, one more field for each fingerprint.
  That belongs to the app's #21.

**Many cards look alike**, more so across languages. This is for the app to handle:

| | English | Japanese | Traditional Chinese | Simplified Chinese |
|---|---|---|---|---|
| Fingerprints, one for each card but two | 21,441 | 13,711 | 7,430 | 48 |
| Cards without one | 0 | 10 | 6 | 0 |
| Exactly the same as another card in the same language | 74 | 0 | 27 | 0 |
| Artwork at least 0.90 alike (the app's limit for "the same artwork") with another card in the same language | 2,708 | 3,791 | 3,540 | 4 |
| The same with a card in another language | 5,250 | 6,961 | 3,343 | 5 |
| Artwork and whole card at least 0.95 alike with a card in another language, so within the scanner's 0.05 | 18 | 2,165 | 2,052 | 0 |

The 27 are the Taiwanese energies that share pictures. The 74 were mostly the English cards that borrowed a picture, with those they borrowed from.
With the pictures from [Scrydex](#scrydex) there are 21,439 English fingerprints, one for each card, and 10 of them are exactly the same as another.

## GitHub

- **The code and the image are public, the content isn't.** The image holds only the price job. Coolify then needs no login to fetch it, and GitHub's machines are free.
- **The tests run on Linux and on a Mac**, as the import runs there, with Apple's Python 3.9. The image is built and tried on both platforms.
- **What was tested is what is published.** The publishing job gets the built image and runs no code from the repository.
- **The secrets for deploying are in the environment `production`**, which only `main` can use, as with the server.
- **The deploy job can't check the result.** The program has no address to ask. The first line of each run says the version.
- **Renovate updates the image of Python and the actions**, as `renovate.json` says. Small updates come once a month and merge by themselves when the checks are green. Major ones, and a new minor
  version of Python, wait in the issue Dependency Dashboard until the owner ticks them. It can't tell when an update is a security fix here: its source, OSV, isn't asked about images and actions.

## Coolify

- **A container that waits, and a scheduled task**, so that Coolify shows each run and tells when one fails. Turned down: cron in the container, which nobody sees fail.
- **"Docker Compose Empty" and not the repository**, as with the server: nothing has to be built there, and Coolify needs no access to the code.
