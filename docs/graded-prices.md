# Prices for graded cards

Research for #9, done on 31 December 2026. Nothing in the program changes. The owner chooses what happens next.

## The recommendation

**PokeInvest, PSA first, then CGC, BGS, TAG, ACE and SGC.** It is the one source found with real prices for graded cards that says they may be shown in an app and that answers agents without a key, within limits it publishes.

In the test, 18 of the 20 cards were found. 15 of those had a PSA 10 and a PSA 9 price, 12 a PSA 8 price, each with the sales behind it. Prices are in US dollars and are rebuilt every night.

The owner says yes to one of three things:

1. PokeInvest without a key, within its published limits, once the permission question below is answered in writing.
2. One free key (500 calls a month, an email address, no card). The no-key rule forbids this today.
3. No fetched prices. The user writes the value of a graded card themselves.

Not good enough alone: a multiplier on the ordinary price. Made from 20 cards and tested on the other 20, one number per grade was off by about half. And one company's prices cannot stand for another's: a CGC 9 typically sells for about half of a PSA 9 of the same card.

## PokeInvest

All pages read on 31 December 2026: [data-api](https://www.pokeinvest.io/data-api), [commercial use](https://www.pokeinvest.io/data/commercial-use), [dictionary](https://www.pokeinvest.io/data/dictionary), [terms](https://www.pokeinvest.io/terms), [robots.txt](https://www.pokeinvest.io/robots.txt), [llms.txt](https://www.pokeinvest.io/llms.txt), [openapi.json](https://www.pokeinvest.io/openapi.json), [MCP page](https://www.pokeinvest.io/pokemon-card-mcp-server), [blog](https://www.pokeinvest.io/blog/psa-10-vs-psa-9-price-difference).

**What it has.** A price per grade per company: PSA, CGC, BGS, TAG, ACE, SGC. Each price is the median of completed sales at that exact card, printing and grade, with the sale count, the window and the newest sale date. [Commercial use](https://www.pokeinvest.io/data/commercial-use): "Completed sales on eBay, TCGplayer, Goldin and other auction houses, filed to the exact card, printing and grade." English, Japanese, Chinese and Korean cards in one catalogue. US dollars only ([dictionary](https://www.pokeinvest.io/data/dictionary): "Every price is in US dollars").

**How many cards, how often.** [Data-api](https://www.pokeinvest.io/data-api): "64,000 cards carry measured prices today (340,000 card-and-grade prices)", "Recomputed every night from 6.4 million completed sales", "22,000 Japanese cards carry a measured price today", out of "94,000 in the catalogue". [llms.txt](https://www.pokeinvest.io/llms.txt): graded prices from real sales, "269,000 across 41,000 cards", and 20,000 cards priced at five or more grades. Sales arrive late: eBay sales can arrive "a month or more after the sale" ([dictionary](https://www.pokeinvest.io/data/dictionary)).

**Matching.** A card is looked up by PokeInvest's own id, by a TCGplayer product id, or by a pokemontcg.io id; a bare number is read as a TCGplayer id. Its files also carry TCGdex set ids for Japanese sets, and its ids "never change and [are] never reused" ([dictionary](https://www.pokeinvest.io/data/dictionary)).

**Without a key, within published limits.** The card endpoints answer "10 calls a day per address, from a server or a script" ([data-api](https://www.pokeinvest.io/data-api)). The MCP server for agents answers "300 tool calls a day without a key" ([MCP page](https://www.pokeinvest.io/pokemon-card-mcp-server)). One call from a card name: "No key, 30 a day per address" ([data-api](https://www.pokeinvest.io/data-api)). [robots.txt](https://www.pokeinvest.io/robots.txt) disallows `/api/` but allows `/api/card/`, `/api/set/` and `/api/price?`; `/mcp` is not disallowed. So keyless fetching would go through the MCP server or `/api/price`, not the other `/api/` endpoints.

**With a free key.** "500 calls a month on every endpoint" ([commercial use](https://www.pokeinvest.io/data/commercial-use)), "no card" and "key issued instantly" ([data-api](https://www.pokeinvest.io/data-api)), issued for an email address ([llms.txt](https://www.pokeinvest.io/llms.txt)). What a plan allows ([commercial use](https://www.pokeinvest.io/data/commercial-use)): "With PokeInvest the second answer is yes on every plan, in a free or a paid product." "Show the data to your users. ... Store what you download. Keep it for as long as your plan is active, and build your own history from it." The credit: the words "Prices by PokeInvest" linking to pokeinvest.io "on the screen where the prices appear". What no plan covers: "Passing on the raw data" and card images.

**The permission question, plainly.** The [terms](https://www.pokeinvest.io/terms) (last updated March 29, 2026) say: "Scrape, crawl, or use automated means to access the Service without permission", and "Reproduce, redistribute, or resell any data obtained from the Service, except as a data plan allows (see what each data plan lets you show)". The data pages publish the keyless limits above and say showing in an app is allowed on every plan. They do not say in as many words that these pages are the "permission" the terms mean, and a plan is keyed, so use without a key is not a plan. This page does not settle that. Before the sync fetches every day, the owner should get it answered in writing, or accept the published pages as the permission.

## The test with the 20 cards

40 cards were chosen before any price page was opened: 20 for this test, 20 to test a rule on. All 40 were looked up on PokeInvest's MCP server without a key, one call at a time with a pause of a second, 95 calls in all. Its published keyless limit is 300 a day.

- **Found:** 18 of the 20. Two Japanese cards could not be found. Of the 18, 15 were matched surely: the TCGplayer product id in its answer is the same id our card record has. 3 were matched probably: name, set and number match, and there was no product id to compare.
- **Prices:** of the 18 found, 15 had a PSA 10 price, 15 a PSA 9 price, 12 a PSA 8 price. 12 had all three. 16 had at least one graded price. Other companies: CGC on 14, TAG on 12, BGS on 11, ACE on 11, SGC on 8.
- **Evidence:** the sales behind a price were 1 to 26 (median 6 to 9 by grade). The newest sale was a median of about 10 days old, but up to 903 days on a thin card. Some prices rest on one old sale; PokeInvest marks those `basis: last`. They are weak.
- **Matching is the work.** PokeInvest uses its own ids and its own set names. Japanese set names are sometimes translated word for word, and some sets number their cards differently than we do; the product id settled those cases. Across all 40 cards, 38 were found, 31 surely and 7 probably.

## The rule: a number of times the ordinary price

Tested now, with real prices. The ordinary price is ours: the Cardmarket price file of 30 December 2026, the same file the sync fetches, for the same card and version. The currency was converted at one fixed rate, named here: 1 EUR = 1.17 USD. The rule was made from the first 20 cards and tested on the other 20. Only prices with a median behind them were used; one card was left out because its ordinary price and its graded prices contradict each other.

- **PSA 10:** the fit cards gave a median of 19.6 times the ordinary price (range 3.2 to 334). On the 12 test cards the rule was off by a median of 62%, worst 237%.
- **PSA 9:** fit median 3.6 times (range 1.0 to 48). Test: off by a median of 57%, worst 75%. Cheap cards (ordinary price under 5 EUR) were worse: 74% against 42% for dearer cards. The grading fee eats the gap on cheap cards, as the issue suspected.
- **PSA 8:** fit median 2.4 times (range 0.8 to 35). Test: off by a median of 52%, worst 136%.

One number per grade is off by about half on a typical card and much more on the worst ones. 20 cards only give an idea, and the idea is: not good enough alone.

[PokeInvest's blog](https://www.pokeinvest.io/blog/psa-10-vs-psa-9-price-difference) has measured PSA 10 against PSA 9 over 2,964 cards (7 October 2026). It comes from the seller of the data, so read it as their claim: a PSA 10 typically sells for 4.0 times the PSA 9 of the same card, half of cards between 2.7 and 6.2 times; by era, vintage 5.6, classic 5.2, modern 3.0; the driver is the gem rate, the share of graded copies that are 10s, not the age or the price.

**Can one company's prices be used for another's grades? No.** On the same cards, counting only prices with a median on both sides: a CGC 9 sold for a median of 0.54 times the PSA 9 (19 cards, range 0.16 to 0.80), a CGC 10 for 0.31 times the PSA 10 (21 cards, 0.05 to 0.48), a BGS 9 for 0.63 (9 cards), an ACE 9 for 0.66 (6 cards). A CGC 9.5 sat near a PSA 9 (0.91, 14 cards). TAG was closest but there were too few cards to say. The grades are not interchangeable.

## How far would 500 calls a month go?

One call gets one card with all its grades. A free key gives 500 calls a month, about 16 a day.

- 10 different graded cards: each can be updated every day, with calls to spare.
- 50 cards: each about every 3 days.
- 200 cards: each about every 12 days.

The catch: the sync does not know which cards people have as graded. That list lives in the server's portfolios. Without it the sync would have to fetch every card that has any graded price, and PokeInvest counts 41,000 of those: one pass would take about 7 years on a free key. A key only goes far if the server tells the sync which cards need a price. Without a key, the published limits are 10 calls a day on the card endpoints and 300 a day on the MCP server.

## The other sources

Still possible, each waiting for the owner's yes. None was fetched from.

| Source | What it has | Cards and how often |
|---|---|---|
| PokeInvest, no key | Graded prices for the companies above, through its MCP server | 64,000 cards with prices, rebuilt every night |
| PokeInvest, free key | The same, 500 calls a month; showing and saving allowed on every plan with the credit | the same |
| [CardVolume](https://cardvolume.com/developers/) | Free API, no key, read-only. "Market price is the median of at least 5 verified sales in 90 days for one exact version, grader and grade." USD | 212 cards in all, 65 of them Pokémon, as of 30 December 2026. How often it refreshes is not stated |
| [Pokémon Price Tracker](https://www.pokemonpricetracker.com/pricing) | Free plan lists "RAW & PSA Card Prices" from eBay and Fanatics Collect sales, 100 credits a day. API access is on the paid plans. [robots.txt](https://www.pokemonpricetracker.com/robots.txt) disallows `/api/` | not stated on the pricing page |
| [CompsAPI](https://compsapi.com/pricing) | eBay sold listings with grader and grade. Free plan "about 3 items a day" (100 requests a month); more costs money. Its [terms](https://compsapi.com/terms) allow polling, storing and showing in one's own product, but forbid passing on raw sales "as a dataset, a feed or an API" and leave the rights of eBay and others to the user | up to 3 years of sales per request; card count not stated |

Ruled out, one line each:

| Source | Why |
|---|---|
| [pokemonprice.com](https://www.pokemonprice.com) | PSA prices from eBay sales, but [terms](https://www.pokemonprice.com/terms-and-conditions) allow "personal, non-commercial purposes only" and no copying "without prior written consent" (section 7 mentions an API under the same terms). Worth asking. |
| [MySlabs](https://www.myslabs.com) | Sold archive of slabs; [terms](https://www.myslabs.com/guidelines-terms-conditions/) forbid automated access "without our prior written approval". Worth asking. |
| [PriceCharting](https://pricecharting.com), [PSA](https://www.psacard.com), [Beckett](https://www.beckett.com), [130point](https://130point.com), [Fanatics Collect](https://www.fanaticscollect.com), [Card Ladder](https://www.cardladder.com) | Refuse automatic visits (HTTP 403 or a challenge page). Nothing was done to get around them. |
| [eBay](https://www.ebay.com) | [robots.txt](https://www.ebay.com/robots.txt): automated access "without the express permission of eBay is strictly prohibited". |
| [GoCollect](https://www.gocollect.com) | Paid; [robots.txt](https://www.gocollect.com/robots.txt) disallows the sold pages; terms forbid automatic devices. |
| [Heritage Auctions](https://www.ha.com) and [Goldin](https://goldin.com) | The home page refuses a program, or the terms could not be read. Nothing collected. |
| [PokeTrace](https://poketrace.com) | Graded prices need an account; API tiers are paid. |
| [TCG API](https://tcgapi.dev/pricing) | Free tier needs a key and is non-commercial; graded prices only in paid tiers. |
| [Market Movers](https://www.marketmoversapp.com) | Sports card app with sales comps back to 2001; plans from $9.99 a month with a free trial. Paid. |
| [Alt](https://alt.xyz) | A marketplace for graded sports cards, not a price source we may fetch. |
| Cardmarket's price file | Only product ids and prices, no names, so it cannot show by itself that no graded products are in it. Indirect evidence: its 81,955 rows sit in 12 categories (51 is singles), and TCGdex's database of 39,880 cards, which links cards to Cardmarket products, has no graded products by name. Cardmarket's own catalog was not checked; the site refuses automatic visits. Not certain. |
| [TCGplayer](https://www.tcgplayer.com) and [TCGcsv](https://tcgcsv.com) | Raw cards only; no graded products found in the mirror. |
| [TCGdex](https://tcgdex.dev) | No graded prices. Its card answers carry prices from TCGplayer as well as from Cardmarket (31 of our 40 card records have both), not only Cardmarket. |
| [gradingmetric.com](https://www.gradingmetric.com/blog/raw-vs-graded-card-value-comparison) | Its "4-15x" for a PSA 10 is its claim for cards in general on a sports card site; the same page says 6-8x for modern cards and 3-10x for popular modern cards. Theirs, not tested here. |
| The grading companies' own sites (CGC, TAG, ACE, AP) | No public price data found. |

Public dataset searches (GitHub, Hugging Face, web search) found nothing usable. A few sites were unreachable from this machine (pokeocean.com, marketmover.io, auctionprices.psacard.com). No headless browser, no other user agent, no archive or cache was used anywhere.

## What would have to change

**In the sync.** A new source module beside `cardmarket.py`: fetch within the published limits, keep every answer, deliver. Plus a matching table from our card and version ids to the source's card ids, worked out and tested before any price is delivered; two of the 40 test cards could not be matched at all. Prices would arrive in USD, a new currency beside EUR.

**In the server.** A price line today is per card and version, for one source, currency and day ([API.md](https://github.com/frankbille/kortopia-server/blob/main/docs/API.md)). A graded price needs the company and grade in the line; the server already treats company and grade as one thing on a copy, "so a price can be saved for it later" ([DECISIONS.md](https://github.com/frankbille/kortopia-server/blob/main/docs/DECISIONS.md), "Graded copies"). `/changes/prices` would carry it, and a portfolio would use the graded price for a graded copy; today [API.md](https://github.com/frankbille/kortopia-server/blob/main/docs/API.md) says "There are no prices for graded cards yet." The server already has `/rates` for currency conversion (EUR base, USD included). And for the call budget: the server would have to tell the sync which cards are graded in portfolios.

**In the app.** Show the graded price for a graded copy, by company and grade, instead of the ordinary price, converted with `/rates`, with the words "Prices by PokeInvest" and a link where the prices are shown. If the owner chooses user-written values instead: a field on the copy for the value, since the server already stores company and grade per copy.
