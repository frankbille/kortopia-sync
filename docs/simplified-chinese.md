# Simplified Chinese cards from PTCG-CHS-Datasets

Research for #17, done on 31 December 2026. Nothing in the program changes. A new source is the owner's choice.

## The recommendation

**Don't use it. Wait for TCGdex.** The data is good, and it has all four sets we lack. But nobody who could give permission has given it, and its own terms forbid passing it on:

- Its README says that you may not "make PTCG-CHS-Datasets available to any third parties". Our server gives cards and pictures to a few people.
- Two makers of free sites for collectors asked its maintainer. The answer was that they can't give permission, as they don't own it.
- The cards come from Pokémon Shanghai. Its website allows "personal entertainment" only, and no copying without written permission.

Waiting costs nothing. TCGdex already lists 41 of these sets, still without cards. When it gets the cards, the next import takes them by itself, with ids that hold.
Until then the scanner says "We know this picture, but not in Simplified Chinese".

**The owner chooses one:**

1. **Leave it, and wait for TCGdex** (recommended). Nothing has to be done.
2. **Ask Pokémon Shanghai in writing first.** The maintainer points there. A yes would settle it, but its [contact page](https://www.pokemon.com.cn/contact/) is for business in mainland China, and says that not everybody gets an answer.
3. **Use a part of it anyway**: the list of the ordinary sets that TCGdex knows, without any pictures. That is the smallest useful part, 6,082 cards. It still goes against the words of the README. What it takes is [below](#if-the-owner-says-yes-anyway).

## May we use it?

There is no licence file. The terms are in the [README](https://github.com/duanxr/PTCG-CHS-Datasets#disclaimer-for-usage-of-ptcg-chs-datasets), which says that using the data means agreeing to them.

| What it says | What we do | |
|---|---|---|
| "shall only be used for non-commercial, academic, or research purposes" | An app that isn't sold, and a public program without the data | Seems fine |
| "The user may not redistribute, sub-license, or make PTCG-CHS-Datasets available to any third parties without the explicit written consent of the official owner or authorized entity" | A server that gives the cards to a few people, each with a key | **Not allowed as it is written.** A small group isn't an exception |
| "This dataset does not belong to the distributor" | | So the maintainer can't give us a yes either |

**Where the data is from.** The maintainer [wrote in September 2026](https://github.com/duanxr/PTCG-CHS-Datasets/issues/10): "The card details and images come from Pokémon Shanghai's official channels on WeChat", and "Since I don't own the original content or images,
I can't give permission on behalf of the rights holders. Being freely accessible doesn't automatically mean it's licensed for reuse". That was to a free catalogue for collectors.
A free, non-commercial collection tracker that wanted only names, sets and numbers, and no pictures, was [sent to the same answer](https://github.com/duanxr/PTCG-CHS-Datasets/issues/11).

**What that source says.** The [terms](https://www.pokemon.cn/termofuse/) of Pokémon Shanghai's website for the cards:

- "本网站公开的内容，仅限个人娱乐之用，不得作商业用途。" (What is published here is for personal entertainment only, not for commercial use.)
- "未经本公司事先的书面许可，不得以任何方式擅自复制、改编、传播、出版、转帖本网站的内容。" (Without written permission beforehand, it may not be copied, adapted, spread, published or posted elsewhere in any way.)

**What is in doubt:**

- Those terms are the website's, and don't mention mini programs. The data most likely comes from the [official mini program](https://www.pokemon.cn/tcg/other/17199.html) in WeChat, which has the list of cards. Its own terms are inside WeChat, which needs an account, so they weren't read.
- A number or a name may be a fact that nobody owns. A collection of 13,552 of them, or a picture, is another matter. This isn't legal advice, and no lawyer has looked at it.
- The website didn't answer the Mac that this was done on. Its pages were read with another tool for reading web pages, which got an ordinary answer.

**Isn't it the same as CardCorpus?** No. CardCorpus also gives no licence to its pictures, but it shares them itself "for identifying cards". This project says no to just what we would do.

## What it has

One JSON file of 29 MB, and a picture for each row. Counted in the version of 12 December 2026:

| | |
|---|---|
| Products (sets, decks, boxes and promos) | 247 |
| Rows | 24,553. A card has a row for each pattern, and is listed again in each box that it is in |
| Different cards, by the set code and number on the card | 13,552 |
| Of those, in the 41 sets that TCGdex lists without cards | 6,865 |
| Pictures | All rows. The 100 that were fetched are all 300 pixels wide, which is small |

The four sets have all that the issue asks for, on every card:

| Set | Cards | Printed size | Rows, with patterns | Number, name and rarity |
|---|---|---|---|---|
| CSV9.5C | 259 | 208 | 601 | All |
| CS3aC | 184 | 125 | 290 | All |
| CBB5C | 196 | 7 | 196 | All |
| CSDC | 25 | 24 | 25 | All. The cards have no rarity mark, and it says so |

## Is it right?

**Compared with TCGdex**, on the only set that both have, CSMPiC. All 48 numbers are the same, and 36 of the 48 cards agree on all that is in the table:

| | The same | Who is right, by the picture of the card |
|---|---|---|
| Name | 43 of 48 | The dataset once. The other four are energies that print a symbol, so either is fine |
| Illustrator | 41 of 48 | The dataset, all 7 times |
| HP, and damage of the attacks | 46 of 48 | The dataset, both times |
| Cost to retreat | 47 of 48 | TCGdex |

Only the dataset's Pokédex numbers are poor: 18 are missing in CSMPiC, and 15% in the sets that TCGdex lists.

**The four sets.** 6 cards of each were picked at random, and the row was compared with the picture: name, number, HP, illustrator and rarity were right on 24 of 24. The pictures come from the same place, so this only shows that the rows fit the pictures.

**Is anything missing?** All 37 ordinary sets that TCGdex lists run from 1 to their last number without a gap. So do the groups in the 5 Gem Packs (CBB). No row lacks a name, number or rarity.

**What to look out for**: 32 pairs of code and number stand for different cards, nearly all promos and energies that print no number of their own. The maintainer stopped checking by hand in [November 2023](https://github.com/duanxr/PTCG-CHS-Datasets/issues/4).

## Is it kept up to date?

Yes. It was changed 15 times from May to December 2026. Of the 87 products that came since August 2025, half were in it within 4 days of their release, and the slowest took 80. CSV9.5C took 27 days and CBB5C 14.

A new set would be easy to notice: one request says if the file is new, and a new set is a new code in it.

## Would the ids hold?

For most sets, probably. For the rest, no. The danger is that we choose an id today and TCGdex chooses another one later.

| | Cards | Fits with TCGdex? |
|---|---|---|
| 36 ordinary sets, such as CSV9.5C and CS3aC | 6,082 | The code, the printed size and, for all but three, the date are the same. The number is the open question, see below |
| Gem Packs 1 to 5, such as CBB5C | 783 | The number has two parts, "20 05/07". TCGdex has given Gem Pack 1 the id `CSV1C`, which is another set |
| Promos | 808 | In TCGdex a promo set is shared by all Asian languages, and [one number can be different cards](https://github.com/tcgdex/cards-database/issues/1958) in each. It isn't solved yet |
| The rest, such as CSDC, the Collect 151 sets and the packs since July | About 5,800 | TCGdex doesn't have the sets, so we would have to make up their ids |

- **How TCGdex will write the numbers isn't settled.** CSMPiC has `001`. Three people offered it cards for other sets, and wrote `1`, `001` and `0101`. So `zh-cn/CSV9.5C-001` is a good guess, not a promise.
- **TCGdex has 8 of the sets twice**, as `csm1a` and `CSM1aC`. The small letters are an older try with wrong sizes, and must be left out.
- **The dataset's own numbers are steady.** Since November 2025 no code and number has disappeared, and since June 2024 only one. 24 names were corrected in the same time.
- **Versions are ids too.** The ordinary sets since 2025 have two patterns for most cards, and those before have one. Their names would have to be chosen by us, and can turn out to be others in TCGdex.

If TCGdex later uses another id, ours has to stay and theirs has to be translated to it, forever. That is a list in our repo that only grows.

**When will TCGdex have the cards?** Nobody knows. It added the sets in March and June 2026, and the 48 cards in May. Three pull requests with cards, for [CSV4C](https://github.com/tcgdex/cards-database/pull/2428), [CSV9C](https://github.com/tcgdex/cards-database/pull/2284)
and [Gem Packs 1 to 6](https://github.com/tcgdex/cards-database/pull/2268), were turned down in August and September because they were made with AI. It takes cards that people write themselves. So a collector could add their own cards there, read off the cards.

## Is the list enough without pictures?

**For most cards, yes, if the scanner may use another language's picture.** For the 6,865 cards in the 41 sets, we looked for a Japanese or Taiwanese card in TCGdex by the same illustrator with the same HP, retreat and damage, and the same Pokémon or name.
For trainers, by the same illustrator and name.

| | Cards | |
|---|---|---|
| Found one | 5,506 | 80% |
| Perhaps: all fits, but nothing says which Pokémon it is | 508 | 7% |
| Found none | 756 | 11%, two thirds of them trainers |
| Can't be said: energies without an illustrator | 95 | 1% |

In the four sets it was 574 of 664 cards (86%).

**That rule isn't good enough alone.** 40 of the found pairs were looked at side by side: 35 had the same picture. The other 5 were another print of the same card, such as a gold or full art one.
So **a careful guess is that 70% share a picture**. The true number is probably higher: trainers can have another name in Taiwan, and then the rule doesn't find them.

To know it for each card, one would compare the pictures themselves with the scanner's fingerprints. That needs their pictures, so it has the same trouble with the terms. It wasn't done.

## What would the scanner do?

As the app is [since today](https://github.com/frankbille/kortopia/blob/main/docs/ARCHITECTURE.md#a-card-that-isnt-here), a card that is in the list without a picture of its own:

| How it could be found | Does it work? |
|---|---|
| By its number alone | **No.** The app does that only for English codes that no other card has. "061/208" is on cards in many sets, and all 259 numbers of CSV9.5C are also in CSV9C |
| By another language's picture | **Yes, if we send that picture's fingerprint for it.** The server takes it, and we do the same for `en/mep-120` today. The app then reads the language and the number, as it does for Japanese and Taiwanese cards |
| Not at all | **That is what happens if we only send the list.** It can be searched for, but not scanned. Worse, the app would go on saying that it knows the picture "but not in Simplified Chinese", which would then be wrong |

**Gem Packs can't be scanned right as it is.** All 7 cards in a group can share one picture, and only the number tells them apart. The app reads at most three digits before the line, so it can't read "2005/07", and could take "03 02/07" for 2/7.

**What a collector would see.** The app draws a card without a picture as its name and number. That is honest, and nothing has to change. The other language's picture is only for the scanner, and should not be sent as the card's own.
If it is to be shown, it needs words such as "The picture is of the Japanese card".

## If the owner says yes anyway

These would be the next cards. The sizes are guesses, from what is like it today.

| Repo | What | How much |
|---|---|---|
| kortopia-sync | Read the list for the 36 ordinary sets only. A fixed table of set codes. Ids as TCGdex would write them, and a table for when it writes them otherwise. TCGdex wins on each set that it has. Names for the patterns. No prices. Find the card with the same picture, and use its fingerprint. Nothing of theirs in the repo | As much as CardCorpus' part: about 350 lines, and twice that in tests |
| kortopia-server | Nothing. Only if the app is to show another language's picture: one more field on the card that says which | None, or small |
| kortopia | Ordinary sets: nothing to build, but the scanner's checks have to be run with the new cards. A card in the list without a fingerprint must not be called missing. Later, for Gem Packs: read numbers in two parts | Small. Gem Packs are more: the numbers are read on every frame, and all has to be measured again |

That would cover CSV9.5C and CS3aC of the four sets. CBB5C needs the change in the app, and CSDC an id that we make up.

## How it was looked at

The file list and single files were asked for from GitHub: the JSON file in five versions, and 100 of the pictures. TCGdex's repository is the one of 29 December. 40 small pictures of Japanese and Taiwanese cards came from TCGdex.
Nothing of the project was run. The numbers were counted by programs, and the pictures compared by eye. No real server was used, no real cards were scanned, and all that was fetched has been deleted.
