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
| Old price files | All kept, packed | They can't be fetched again, and rules can turn out to be wrong |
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

- **Only Cardmarket.** Another source is a file like `cardmarket.py`, and a folder of its own beside `price-files/cardmarket`. Nothing more general was built, as nobody knows yet what another source looks like.
- **TCGdex's API for prices** was turned down: a request per card, and its prices are from the same file.
- **Chinese cards have no prices**, as the only product known is the Japanese card's.
- **A failure is a failure.** An empty server, or a file with a price for none of its cards, ends the price job with an error, since the prices aren't there and somebody must do something.

## Pictures: which other sources there are

The app's three sources have pictures for nearly all English cards, but not for the others (December 2026):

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
| [PTCG-CHS-Datasets](https://github.com/duanxr/PTCG-CHS-Datasets) | Simplified Chinese | "Non-commercial, academic, or research purposes" | Has other sets than TCGdex, so the ids would need work |
| [Limitless](https://limitlesstcg.com/legal) | Japanese | Says nothing about programs | Ask first |
| [Serebii](https://www.serebii.net) | Japanese | "All Content is © Copyright of Serebii.net" | Ask first |
| [Scrydex](https://scrydex.com/terms) | Japanese | Unclear, and needs an account | |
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

## GitHub

- **The code and the image are public, the content isn't.** The image holds only the price job. Coolify then needs no login to fetch it, and GitHub's machines are free.
- **The tests run on Linux and on a Mac**, as the import runs there, with Apple's Python 3.9. The image is built and tried on both platforms.
- **What was tested is what is published.** The publishing job gets the built image and runs no code from the repository.
- **The secrets for deploying are in the environment `production`**, which only `main` can use, as with the server.
- **The deploy job can't check the result.** The program has no address to ask. The first line of each run says the version.

## Coolify

- **A container that waits, and a scheduled task**, so that Coolify shows each run and tells when one fails. Turned down: cron in the container, which nobody sees fail.
- **"Docker Compose Empty" and not the repository**, as with the server: nothing has to be built there, and Coolify needs no access to the code.
