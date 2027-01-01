# Prices for graded cards

Research for #9, done on 31 December 2026, all pages read that day.

**The owner chose on 31 December 2026: PokeInvest with a free key**, number 2 below. It was built in #22. How it works is in [ARCHITECTURE.md](ARCHITECTURE.md#prices-for-graded-cards), and why in [DECISIONS.md](DECISIONS.md#prices-for-graded-cards). The rest of this page is as it was written before that.

## The recommendation

**PokeInvest, PSA first, then CGC, BGS, TAG, ACE and SGC.** It is the one source found with real prices for graded cards that says they may be shown in an app and that answers agents without a key, within limits it publishes.

In the test, 18 of the 20 cards were found; 15 had a PSA 10 and a PSA 9 price, 12 a PSA 8 price, each with the sales behind it. Prices are in US dollars, rebuilt every night.

The owner says yes to one of three things:

1. PokeInvest without a key, within its published limits, once the open point below is answered in writing.
2. One free key (500 calls a month, an email address, no card). The no-key rule forbids this today.
3. No fetched prices. The user writes the value of a graded card themselves.

Not good enough alone: a multiplier on the ordinary price. Made from 20 cards and tested on the other 20, one number per grade was off by about half. And one company's prices cannot stand for another's: on 19 cards a CGC 9 typically sold for about half of a PSA 9 of the same card.

## PokeInvest

**What it has.** A price per grade per company: PSA, CGC, BGS, TAG, ACE, SGC, each the median of completed sales at that exact card, printing and grade, with the sale count and window ([commercial use](https://www.pokeinvest.io/data/commercial-use): "Completed sales on eBay, TCGplayer, Goldin and other auction houses, filed to the exact card, printing and grade"). US dollars only ([dictionary](https://www.pokeinvest.io/data/dictionary): "Every price is in US dollars").

**How many cards, how often.** [Data-api](https://www.pokeinvest.io/data-api): "64,000 cards carry measured prices today (340,000 card-and-grade prices)", "Recomputed every night from 6.4 million completed sales", out of "94,000 in the catalogue". [llms.txt](https://www.pokeinvest.io/llms.txt): graded prices from real sales, "269,000 across 41,000 cards".

**Matching.** A card is looked up by PokeInvest's own id, by a TCGplayer product id, or by a pokemontcg.io id. On the HTTP endpoints a bare number is read as a TCGplayer id ([data-api](https://www.pokeinvest.io/data-api): "A bare number is read as a TCGplayer product ID"). On the MCP server it is not: the tool takes PokeInvest's own id or a card name, and a probe that sent a card's TCGplayer id as a bare number got a different card back, the number read as PokeInvest's own id. Its own ids never change or get reused ([dictionary](https://www.pokeinvest.io/data/dictionary)).

The product id is not a key on its own. [Dictionary](https://www.pokeinvest.io/data/dictionary): regular and reverse holo printings share one TCGplayer id (17,000 ids), "so on its own it is not a key", and a lookup names the other printings under `other_printings`. In the test, 15 of the 38 found cards came back with a second entry there, each verified to carry the same id. What tells the entries apart is the printing in brackets in the name ([1st Edition], [Reverse Holo], [Holo]) and PokeInvest's own id. One of the 20 test cards has two entries with the same id whose PSA 9 prices sit about 30% apart, while we have one version. So an id match means the id matched, not that the card is surely the same. A safe match needs the product id and the printing together, checked against our version, or a hand-checked mapping to PokeInvest's own ids per version.

**Limits and keys.** Without a key the card endpoints answer "10 calls a day per address, from a server or a script" and the MCP server "300 tool calls a day" ([data-api](https://www.pokeinvest.io/data-api), [MCP page](https://www.pokeinvest.io/pokemon-card-mcp-server)). [robots.txt](https://www.pokeinvest.io/robots.txt) disallows `/api/` but allows `/api/card/`, `/api/set/` and `/api/price?`; `/mcp` is not disallowed, so keyless fetching goes through the MCP server or `/api/price`. A free key gives "500 calls a month on every endpoint" ([commercial use](https://www.pokeinvest.io/data/commercial-use)), "no card" and "key issued instantly" ([data-api](https://www.pokeinvest.io/data-api)). What no plan covers: "Passing on the raw data" and card images.

**The permission question, plainly.** The [terms](https://www.pokeinvest.io/terms) (March 29, 2026) forbid automated access "without permission" and redistribution "except as a data plan allows". What is clear, in their own words: with the free key, showing the prices in an app and storing them is allowed on every plan, the free key included ([developers](https://www.pokeinvest.io/developers): "Every plan, the free key included, may show the prices to its own users"). Without a key, showing is allowed too: the [MCP page](https://www.pokeinvest.io/pokemon-card-mcp-server) answers "Yes" to "Can I show the prices it returns to my own users?", with the credit link, and [developers](https://www.pokeinvest.io/developers) lists "No key" as a plan in its own keys-and-limits table, 10 calls a day per address, which [data-api](https://www.pokeinvest.io/data-api) offers "from a server or a script". What no page says is whether a program may use the MCP server every day: the 300 keyless calls a day are published, but not that a daily program may rely on them. That is the one open point; before daily keyless fetching, get it answered in writing, or accept the published pages as the permission.

## The test with the 20 cards

40 cards were chosen before any price page was opened: 20 for this test, 20 to test a rule on. All 40 were looked up on PokeInvest's MCP server without a key, one at a time, a second apart, 95 calls in all, plus 22 more requests in a second pass to check matching.

- **Found:** 18 of the 20. Two Japanese cards could not be found; only their names were tried (name and number, with retries), because no keyless endpoint that robots.txt allows reads a product id: the MCP server and `/api/card/` read a bare number as PokeInvest's own id, `/api/price` takes a name, `/api/prices/` is disallowed, even though TCGdex has product ids for both. Of the 18, 15 matched by product id (answer id equals our record's id), 3 by name, set and number only. Across all 40 cards, 38 were found, 31 by product id, 7 by name only. Neither label means surely the same card (see Matching).
- **Prices:** of the 18 found, 15 had a PSA 10 price, 15 a PSA 9 price, 12 a PSA 8 price. 12 had all three. Other companies: CGC on 14, TAG on 12, BGS on 11, ACE on 11, SGC on 8.
- **Evidence:** the sales behind a PSA 10, 9 or 8 price were 1 to 26 (median 6 to 9 by grade); the newest sale a median of about 10 days old. Some prices rest on one old sale, marked `basis: last`.

## The rule: a number of times the ordinary price

Tested with real prices. The ordinary price is ours: the Cardmarket price file of 30 December 2026, the same file the sync fetches, for the same card and version, at one fixed rate: 1 EUR = 1.17 USD. Made from the first 20 cards, tested on the other 20, using only prices with a median behind them. No card was left out: an earlier pass dropped one card after seeing its prices; this pass puts it back.

- **PSA 10:** fit median 19.6 times the ordinary price (range 3.2 to 334). On the 13 test cards, off by a median of 62%, worst 237%.
- **PSA 9:** fit median 3.6 times (range 1.0 to 48). Test on 12 cards: off by a median of 58%, worst 93%. Cheap cards (ordinary price under 5 EUR) were worse: 74% against 42% for dearer cards. The grading fee eats the gap on cheap cards, as the issue suspected.
- **PSA 8:** fit median 2.4 times (range 0.8 to 35). Test on 8 cards: off by a median of 54%, worst 136%.

20 cards only give an idea, and the idea is: not good enough alone.

[PokeInvest's blog](https://www.pokeinvest.io/blog/psa-10-vs-psa-9-price-difference) measured PSA 10 against PSA 9 over 2,964 cards (7 October 2026): typically 4.0 times the PSA 9 of the same card, half of cards between 2.7 and 6.2 times. It comes from the seller of the data, so read it as their claim.

Our ordinary price and PokeInvest's own ungraded price usually agree (median ratio 1.1 over 35 cards), but differ much for a few: two sit at 6 to 8 times, a few the other way. The rule divides by our ordinary price, so there part of the error is the ordinary price, not the grading. The card put back is one where both sources agree the ordinary price is low, over hundreds of sales at PokeInvest; its graded prices are real sales, its multiplier huge only because the card is cheap.

**Can one company's prices be used for another's grades? No.** Counting only prices with a median on both sides: a CGC 9 sold for a median of 0.54 times the PSA 9 (19 cards, range 0.16 to 0.80), a CGC 10 for 0.31 times the PSA 10 (21 cards, 0.05 to 0.48), a BGS 9 for 0.63 (9 cards), an ACE 9 for 0.66 (6 cards). A CGC 9.5 sat near a PSA 9 (0.91, 14 cards). TAG was closest but there were too few cards to say. The grades are not interchangeable.

## How far would 500 calls a month go?

One call gets one card with all its grades, for `/api/prices/<card>` and the MCP tools. With a key, `/api/set-prices/<set>` returns every card of the set and counts one call per 10 cards ([llms.txt](https://www.pokeinvest.io/llms.txt)): you pay for the whole set, not only the cards you need. The median set has about 106 cards, so a set pass costs about 11 calls, and the endpoint sits under `/api/`, which robots.txt disallows except for three prefixes. A free key gives 500 calls a month, about 16 a day.

- Graded cards are usually spread over many sets, so single calls count: 10 graded cards every day; 50 about every 3 days; 200 about every 12 days.
- By sets is only better when more than about one card in ten of a set is graded: one graded card in a set of 106 costs about 11 calls against one single call.

The catch: the sync does not know which cards people have as graded; that list lives in the server's portfolios. Without it the sync would fetch every card with any graded price, and PokeInvest counts 41,000: 41,000 calls one at a time, about 7 years. By sets a pass pays for whole sets, so a pass over all sets costs the 94,000-card catalogue: about 9,400 calls, about 19 months. A key only goes far if the server tells the sync which cards need a price.

## The other sources

Still possible, each waiting for the owner's yes. None was fetched from.

| Source | What it has | Cards and how often |
|---|---|---|
| [CardVolume](https://cardvolume.com/developers/) | Free API, no key, read-only. "Market price is the median of at least 5 verified sales in 90 days for one exact version, grader and grade." USD | 212 cards, 65 of them Pokémon (30 December 2026); refresh rate not stated |
| [Pokémon Price Tracker](https://www.pokemonpricetracker.com/pricing) | Free plan lists "RAW & PSA Card Prices" from eBay and Fanatics Collect sales, 100 credits a day, and API keys ("Up to 2" in its plan table), but no commercial use licence: the table says "Not included" on the free and $9.99 plans, included from $99 a month. [robots.txt](https://www.pokemonpricetracker.com/robots.txt) disallows `/api/` | not stated on the pricing page |
| [CompsAPI](https://compsapi.com/pricing) | eBay sold listings with grader and grade. Free plan "about 3 items a day" (100 requests a month). Its [terms](https://compsapi.com/terms) allow polling, storing and showing in one's own product, but forbid passing on raw sales "as a dataset, a feed or an API", and leave third party rights in the listings to you | card count not stated |

Ruled out, one line each:

| Source | Why |
|---|---|
| [pokemonprice.com](https://www.pokemonprice.com) | PSA prices from eBay sales, but [terms](https://www.pokemonprice.com/terms-and-conditions) allow "personal, non-commercial purposes only" and no copying "without prior written consent" (section 7, API Usage, puts the API under the same terms). Worth asking. |
| [MySlabs](https://www.myslabs.com) | Sold archive of slabs; [terms](https://www.myslabs.com/guidelines-terms-conditions/) forbid automated access "without our prior written approval". Worth asking. |
| [PriceCharting](https://pricecharting.com), [PSA](https://www.psacard.com), [Beckett](https://www.beckett.com), [130point](https://130point.com), [Fanatics Collect](https://www.fanaticscollect.com), [Card Ladder](https://www.cardladder.com) | Refuse automatic visits (HTTP 403 or a challenge page). Nothing was done to get around them. |
| [eBay](https://www.ebay.com) | [robots.txt](https://www.ebay.com/robots.txt): automated access "without the express permission of eBay is strictly prohibited". |
| [GoCollect](https://www.gocollect.com) | Paid; [robots.txt](https://www.gocollect.com/robots.txt) disallows the sold pages; terms forbid automatic devices. |
| [Heritage Auctions](https://www.ha.com) and [Goldin](https://goldin.com) | The home page refuses a program, or the terms could not be read. Nothing collected. |
| [PokeTrace](https://poketrace.com) | Graded prices need an account; API tiers are paid. |
| [TCG API](https://tcgapi.dev/pricing) | Free tier needs a key and is non-commercial; graded prices only in paid tiers. |
| [Market Movers](https://www.marketmoversapp.com) | Sports card app with sales comps; plans from $9.99 a month. Paid. |
| [Alt](https://alt.xyz) | A marketplace for graded sports cards, not a price source we may fetch. |
| Cardmarket's price file | Only product ids and prices, no names, so the file cannot show by itself that it holds no graded products. Indirectly: its 81,955 rows sit in 12 categories, and TCGdex's database (42,818 cards when we checked) links cards to Cardmarket products and has none graded by name. Not certain. |
| [TCGplayer](https://www.tcgplayer.com) and [TCGcsv](https://tcgcsv.com) | Raw cards only; no graded products found in the mirror. |
| [TCGdex](https://tcgdex.dev) | No graded prices. Its card answers carry prices from TCGplayer as well as from Cardmarket (31 of our 40 card records have both). |
| [gradingmetric.com](https://www.gradingmetric.com/blog/raw-vs-graded-card-value-comparison) | Its 4-15x for a PSA 10 is its own claim for cards in general; the same page says 6-8x for modern cards. Theirs, not tested here. |
| The grading companies' own sites (CGC, TAG, ACE, AP) | No public price data found. |

Public dataset searches found nothing usable. No headless browser, no other user agent, no archive or cache was used.

## What would have to change

**In the sync.** A new source module beside `cardmarket.py`: fetch within the published limits and deliver. Plus a matching table from our card and version ids to the source's card ids, worked out and tested before any price is delivered, with the printing checked and not only the product id; two of the 40 test cards could not be matched at all. Prices would arrive in USD, a new currency beside EUR.

**In the server.** A price line is per card and version, for one source, currency and day ([API.md](https://github.com/frankbille/kortopia-server/blob/main/docs/API.md)). A graded price needs the company and grade in the line; the server treats company and grade as one thing on a copy, "so a price can be saved for it later" ([DECISIONS.md](https://github.com/frankbille/kortopia-server/blob/main/docs/DECISIONS.md), "Graded copies"). `/changes/prices` would carry it, a portfolio would use the graded price for a graded copy, `/rates` converts (EUR base, USD included), and for the call budget the server must tell the sync which cards are graded in portfolios.

**In the app.** Show the graded price for a graded copy, by company and grade, instead of the ordinary price, converted with `/rates`, with the words "Prices by PokeInvest" and a link where the prices are shown. If the owner chooses user-written values instead: a field on the copy for the value, the server already stores company and grade per copy.
