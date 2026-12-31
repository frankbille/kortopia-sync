# Prices for graded cards

Research for #9, done on 31 December 2026. Nothing in the program changes. The owner chooses what happens next.

## The recommendation

**There is no free source that allows what we need.** Every source with prices for graded cards either refuses automatic visits, forbids them in its terms, or needs a key or an account. Within the limits (free, no keys, no accounts, no getting around a refusal), real prices for graded cards cannot be fetched today. "There is no good way" is the honest answer for now.

The owner chooses between four things:

1. **Ask a source for written permission.** [pokemonprice.com](https://www.pokemonprice.com) shows prices for PSA grades built from real eBay sales, and [MySlabs](https://www.myslabs.com) keeps a sold archive of slabs. Both say in their terms that written approval is needed, so asking is the way their terms contemplate. A new source is the owner's choice. PSA first: it is the company with the most data everywhere.
2. **A paid or keyed API.** Listed below, one line each, never recommended. The owner won't pay for prices.
3. **No fetched prices, and the user writes the value themselves.** This needs no source at all, works for every company and grade, and is the only option that works within the limits today. The value is only as good as what the user writes, and it goes stale.
4. **A rule: a number of times the ordinary price, per company and grade.** It could not be tested against real sales within the limits, so it is not recommended now. What others publish about such rules conflicts with itself (see [The rule](#the-rule)).

How good each would be: with permission from a source, real sale prices for PSA grades on many cards, in USD, with matching work to do and freshness to check. With user-written values, exact for the copy in hand but manual. With a rule, untested, so possibly wrong, and "no price is better than a wrong one".

## The sources

Checked on 31 December 2026. Each row was opened and read directly; quotes are from the page itself. "Refuses automatic visits" means the site answered a program with a block page (HTTP 403, often a Cloudflare challenge); nothing was done to get around it.

Sources that have prices for graded cards:

| Source | What it has | What its terms allow | Verdict |
|---|---|---|---|
| [pokemonprice.com](https://www.pokemonprice.com) | Prices per grade (Raw and PSA 1 to 10 were seen), each with the sales behind it: date, price, marketplace. Population counts. USD. English and Japanese sets. On the two card pages looked at, the newest sales were from November 2024. | [Terms](https://www.pokemonprice.com/terms-and-conditions), section 4: "You may use content for personal, non-commercial purposes only... Do not copy, modify, or distribute any content without prior written consent." | Terms don't allow fetch daily, save, show in app. A few pages were looked at to see what is there; no prices were collected. Worth asking. |
| [MySlabs](https://www.myslabs.com) | Listings of slabs and a "Sold Archive" (real sales). USD. | [Terms](https://www.myslabs.com/guidelines-terms-conditions/), clause (k): no accessing the services "by using any automated means, including but not limited to, 'robots', 'spiders', 'scrapers'... without our prior written approval". | Terms don't allow it without written approval. Worth asking. |
| [PriceCharting](https://pricecharting.com) | Could not be seen: [robots.txt](https://pricecharting.com/robots.txt) and the home page both answer HTTP 403 with a Cloudflare challenge. | Unknown. | Refuses automatic visits. |
| [PSA](https://www.psacard.com) | PSA's own auction prices live here, but [robots.txt](https://www.psacard.com/robots.txt) answers HTTP 403. | Unknown. | Refuses automatic visits. |
| [eBay](https://www.ebay.com) | Sold listings, the data most graded price sites are built on. | [robots.txt](https://www.ebay.com/robots.txt): "The use of robots or other automated means to access the eBay site without the express permission of eBay is strictly prohibited." The official API needs a key. | No automated access without express permission. |
| [130point](https://130point.com) | eBay sales history. Its [robots.txt](https://130point.com/robots.txt) allows all, but its pages answer HTTP 403 with a Cloudflare challenge. | Unknown. | Refuses automatic visits in practice. |
| [Beckett](https://www.beckett.com) | A price guide (paid, per others; not verified). [robots.txt](https://www.beckett.com/robots.txt) answers HTTP 403. | Unknown. | Refuses automatic visits. |
| [Heritage Auctions](https://www.ha.com) | Real auction sales of high-end graded cards. | [robots.txt](https://www.ha.com/robots.txt) ends with "User-agent: * ... Disallow: /": all crawling is disallowed. | No. |
| [Fanatics Collect](https://www.fanaticscollect.com) | Auctions and sales of graded cards. Home page and terms pages answer HTTP 403. | Unknown. | Refuses automatic visits. |
| [Goldin](https://goldin.com) | Auctions of graded cards, also Pokémon. Its [robots.txt](https://goldin.com/robots.txt) explicitly allows /item/, /auction/ and /buy/ pages. | The terms pages answer 200 but are JavaScript shells with no text; they could not be read. | Terms unread, so not verified. Don't collect. Worth asking: its robots.txt allows the item pages. |
| [GoCollect](https://www.gocollect.com) | A price guide with sale history. Paid: Pro $9/month; the free tier is "restricted by grade". | [robots.txt](https://www.gocollect.com/robots.txt) disallows /sold/ and /sale/ (where the prices are). [Terms](https://www.gocollect.com/terms-of-service): no accessing the sites "through artificial means (including but not limited to use any 'deep-link', 'scraper', 'robot', 'spider' or other automatic device...)". | No. Paid and forbidden. |

Sources without prices for graded cards (checked directly):

| Source | What was found |
|---|---|
| [Cardmarket](https://www.cardmarket.com) | The daily price file the sync already fetches was downloaded and read on 31 December 2026: no graded products in it. Cardmarket has no graded prices to fetch. |
| [TCGplayer](https://www.tcgplayer.com) and [TCGcsv](https://tcgcsv.com) | TCGcsv mirrors TCGplayer's catalog. Read directly: 222 Pokémon groups, none graded; one set's 249 products, none graded. TCGplayer sells raw cards only. (TCGcsv itself allows scraping: its [FAQ](https://tcgcsv.com/faq) says "How do I get permission to use TCGCSV? You don't. Permission is implicit." But there is no graded data there.) |
| [TCGdex](https://tcgdex.dev) | No prices of its own; its prices come from Cardmarket's file. Its [price-history repository](https://github.com/tcgdex/price-history) holds ungraded condition history only, last scraped 2024-09-24, and its README claims MIT but no LICENSE file is in the repo. |
| The grading companies' own sites (CGC, TAG, ACE, AP) | No public price data found. [CGC's sitemap](https://www.cgccards.com/sitemap.xml) has no price pages; cert lookup pages show no prices. |

Paid or keyed sources, one line each, never recommended:

| Source | What it is |
|---|---|
| [PokeInvest](https://www.pokeinvest.io/data-api) | A paid "PSA Population & Price API" for $29/month (their page title). Median of completed sales at PSA, CGC, BGS and TAG with sale counts. Needs an API key. |
| [CompsAPI](https://compsapi.com/pricing) | eBay sold listings as JSON, graded comps by grader and grade in every plan. "Free for 100 requests a month with no card, then $9 a month for 5,000 requests". Every plan needs a key. Its terms otherwise allow polling, storing and displaying. |
| [PokeTrace](https://poketrace.com/pricing) | Free tier is raw cards only. Graded prices (15 companies) from Pro at $19.99/month; sale statistics from Fanatics Collect, Alt, Goldin, Heritage from Growth at $49.99/month. Account needed even for free. Covers English and Japanese. |
| [TCG API](https://tcgapi.dev/pricing) | Free tier needs a key and is "Non-commercial use only". Graded eBay sold prices only in the paid Pro tier ($49.99/month). |
| [Pokémon Price Tracker](https://www.pokemonpricetracker.com) | Its [robots.txt](https://www.pokemonpricetracker.com/robots.txt) disallows /api/ and /api-keys: a keyed API. |
| PSA's own API, Beckett's price guide, [Card Ladder](https://www.cardladder.com), MarketMover | PSA and Beckett refuse automatic visits (HTTP 403), so their paid offerings could not be verified. Card Ladder answers 403 everywhere. MarketMover's site could not be found (the .io does not resolve, the .com is a parked domain). |

## The test with the cards

Twenty cards were chosen before any price page was opened: old and new, cheap and expensive, English and Japanese, ordinary cards a collector has. Twenty more were chosen for testing a rule. The lists, with the reason for each card, are in `/tmp/kortopia-graded-research/cards.md`. They are not in this repo, because card data doesn't belong here. All 40 were checked against TCGdex (name, set, rarity, versions).

**The test could not be run as planned.** No source's terms allow collecting prices, so there were no real sales to count. What was done instead, within the limits: a few pages were looked at on pokemonprice.com, the source with the most data. Two card pages were opened, one old cheap English card and one newer expensive English card. Both had a price for PSA 10, PSA 9 and PSA 8 (and other grades), each built from hundreds to thousands of recorded sales (647 and 3,310 on the two pages), in USD. On both pages the newest sales were from November 2024, over a year before this research. So: of the cards looked at, all had PSA prices, but the data was old, and no systematic count over the 20 cards was possible.

Matching was not tested either. On pokemonprice.com a card page is addressed by set, number and name (with 1st edition as its own set), which would need a mapping to our card and version ids. How reverse holos and other versions are separated there was not checked. A price for the wrong card is worse than none, so this matching is the main work any source would need.

## The rule

A rule like "PSA 9 costs N times the ordinary price" could not be tested: no real sales could be collected within the limits. What others publish, with links (these are their claims, not tested here):

- [cardboardsniper.com](https://cardboardsniper.com/blog/psa-10-vs-raw-value), from 14 cards' completed sales: a PSA 10 sells for "2.2x to 4.2x" the raw price on modern chase cards, "52x to 284x" on famous 1980s-90s cards; PSA 9 vs raw: "1.0x to 1.3x" for 2018 and later, "4.3x to 22x" for 1980s-90s.
- [gradingmetric.com](https://www.gradingmetric.com/blog/raw-vs-graded-card-value-comparison): "a PSA 10 often sells for 3x to 10x the raw price", "A PSA 9 typically sells for 1.5x to 3x", and grades below PSA 8 are "equal to or less than the raw card price". The same page's own summary gives different numbers, and no dataset is named.
- Cross-company: only qualitative claims were found. [cardcenteringtool.com](https://blog.cardcenteringtool.com/psa-vs-cgc-the-ultimate-card-grading-comparison-guide/) says a PSA 10 commonly sells for "a significant premium over a CGC 10 or BGS 9.5"; [cardgrade.io](https://cardgrade.io/cgc-vs-psa) says "there is no universal PSA-to-CGC resale multiplier". No numbers were found for CGC, BGS or TAG vs raw.
- The cheap-card floor: three independent pages say the grading fee eats the gap between raw and graded on cheap cards ([the-report-card.com](https://the-report-card.com/blog/is-grading-worth-it-psa-80-floor-2026): at an ~$80 fee, "Only the 10 makes money. A 9 is a $47 loss"; [ballcardgenius](https://ballcardgenius.substack.com/p/psa-10-or-bust-comparing-graded-values): "there isn't a modifier or multiplier you can apply across the board"). So a single multiplier is expected to be wrong for cheap cards, where grading costs more than the card. This matches the suspicion in the issue, but it was not tested here.

The published multipliers conflict with each other (2.2-4.2x vs 3-10x for a modern PSA 10), are PSA-only, and none names a dataset that could be checked. So the rule is not recommended now. If a source is permitted later, the 40 chosen cards are ready: fit the rule on the first 20, test it on the other 20, and say how far off it is for cheap and expensive cards separately.

## What would have to change

**In the sync.** A new source module beside `cardmarket.py`: fetch, keep every file, deliver. Plus the matching rules from the source's card identity to our card, version and language ids, worked out and tested before any price is delivered. The sources found are US-centric, so prices would arrive in USD, a new source and currency beside cardmarket/EUR.

**In the server.** Today a price line is per card and version (`{"card", "version", "market", "low"}`), for one source, currency and day. A graded price needs the company and grade in the line; the server already treats company and grade as one thing on a copy, "so a price can be saved for it later" ([API.md](https://github.com/frankbille/kortopia-server/blob/main/docs/API.md)). `/changes/prices` would have to carry it, and the value of a portfolio would have to use the graded price for a graded copy. Today a graded copy counts with the whole ordinary price, and the API says "There are no prices for graded cards yet." The server already has `/rates` for converting between currencies (EUR base, USD included).

**In the app.** Show the graded price for a graded copy, by company and grade, instead of the ordinary price, and convert the currency with `/rates`. If the owner chooses user-written values: a field on the copy for the value, since the server already stores company and grade per copy.

## What was tried and didn't work

- Sources that refuse automatic visits (HTTP 403 or a challenge page): PriceCharting, PSA (including its API paths), Beckett, Fanatics Collect, Card Ladder, 130point (pages, though its robots.txt allows), misprint.com. Nothing was done to get around any of them.
- Sources whose terms forbid it: pokemonprice.com, MySlabs, GoCollect, eBay (robots.txt), Heritage (robots.txt disallows all).
- Sources that need a key, an account or payment: PokeInvest, CompsAPI, PokeTrace, TCG API, Pokémon Price Tracker, GoCollect.
- Sources with no graded data: Cardmarket's price file, TCGplayer and TCGcsv, TCGdex and its price-history repo, the grading companies' own sites.
- Goldin: robots.txt allows its item pages, but its terms could not be read (JavaScript-only pages), so nothing was collected there.
- Public dataset searches (GitHub, Hugging Face, web search): nothing usable. One search result pointed to a dataset repository that does not exist; search summaries were unreliable, so everything in the tables above was opened and read directly.
- Unreachable from this machine: alt.gg, pokeocean.com, marketmover.io, auctionprices.psacard.com.
- A headless browser was not used anywhere; no other user agent was used; no archive or cache was copied.

Everything collected (card lists, fetched pages, notes) is kept in `/tmp/kortopia-graded-research/` for the reviewer: `cards.md` (the 40 cards), `source-notes.md` (per-source notes with quotes), `subagent-reports.md` (two subagents' reports), `sources/` (raw pages), `cards/` (TCGdex card records), `cardmarket-price-guide.json` (the price file of 2026-12-30).
