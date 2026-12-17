# Market Compass: the live + archive engine

This folder is the part of the app that keeps the data fresh by itself.
You do not need to run anything. GitHub does it for you.

## What updates, and how often

A small script (`live/update.py`) runs on GitHub:

- every 2 hours on weekdays, and once a day on weekends
- or any time you press the button (see "Run it now" below)

Each run fetches, for free and without any key:

| File | What is in it | Where it comes from |
|---|---|---|
| `data/live.json` | Big numbers: S&P 500, 10-year yield, Fed rate, unemployment, inflation, VIX, yield curve, plus about one year of chart history | FRED (St. Louis Fed) |
| `data/news.json` | Newest headlines (title, link, source, date only; never article text), max 150 | RSS feeds listed in `live/news_sources.json` |
| `data/watchlist.json` | Price, distance from the 52-week high, and 5-year and 10-year highs and lows for each ticker | Yahoo Finance, with Stooq as backup |

The app reads these files straight from GitHub, so you see fresh data without waiting for a new website deploy.

## The archive (your growing history)

Every day that something changed, the engine saves a snapshot and **never deletes or edits an older day**:

- `data/archive/2026-12-17.json` (one file per day: big numbers, top 30 headlines, watchlist prices)
- `data/archive/index.json` (list of all snapshots, newest first)
- `data/archive/kpi_history.csv` (one row per day, open it in Excel or Sheets)

## The verified yearly history is protected

`data/macro_yearly.json` (the year-by-year table) is only ever **read**. The engine cannot overwrite it.
When a year ends and that year's row is still marked partial or missing, the engine writes a **suggestion** to `data/yearly_proposed.json`, clearly labelled "proposed, not verified, review before merging". You or Claude check it and merge it by hand.

## How to add a stock

1. On GitHub open `live/tickers_manual.json` and click the pencil (edit).
2. Add a line inside the list, like: `{"ticker": "AAPL", "note": "why I watch it"}` (watch the commas).
3. Commit. It shows up at the next run (or run it now).

The file holds a screening universe of about 100 liquid tickers (US large caps, broad/sector ETFs, Nordic large caps with Yahoo symbols like `NOVO-B.CO`). Each line has `ticker`, optional `name` and `group` (`us`, `etf`, `nordic` or `ucits`). The `ucits` group holds European-domiciled UCITS ETFs (for example `CSPX.L`, `IWDA.AS`, `SXRV.DE`), because a Danish retail investor usually cannot buy US-domiciled ETFs like SPY or QQQ (EU PRIIPs/KID rules). A UCITS symbol must have an exchange suffix; the row's currency comes from Yahoo (USD or EUR, sometimes GBP). Whether a broker such as Nordnet offers a given fund is NOT checked here. The `ucits` symbols were written without internet access and are unverified: look for them in the `errors` list after the first real run and swap in the fallback listing named in each note. It is a list to screen, not a recommendation. Symbols with an exchange suffix (.CO .ST .OL, and .L .DE .AS for UCITS) come from Yahoo only; Stooq is never tried for them, so if Yahoo fails they are skipped or marked stale. The engine fetches at most 150 tickers per run, one after another (roughly 2 to 5 minutes normally). Tickers that the YouTube analyst pipeline finds are added automatically from `data/mentioned_tickers.json`, with the channel names attached.

## How to add or turn off a news source

Edit `live/news_sources.json`. Copy one block, change the name and the feed URL (any RSS or Atom feed), or set `"enabled": false` to switch one off.
A feed that breaks is skipped and written to the `errors` list in `data/live.json`. It never stops the run.

## Run it now

- Ask Claude: "run the live update", or
- On GitHub: **Actions** tab, then **update-live-data**, then **Run workflow**.

## Why the website does not redeploy on every data update

`netlify.toml` tells Netlify to skip a build when only data changed. Netlify rebuilds only when the app itself changes (`index.html`, the yearly data, the brain/signals files, `pipeline`, `analyst`, and so on). That keeps your Netlify build minutes safe, and it works because the app loads the fresh JSON from GitHub while you use it.

## Honest limits

- Prices are **delayed and end-of-day style**, not live quotes. Do not trade on them.
- These are free public sources with no promise. Yahoo in particular may block GitHub's servers now and then (Stooq is the backup). If both fail for a ticker, its old row stays, marked `stale`, and nothing is guessed.
- Some news feeds may change address or stop working. Check the `errors` list in `data/live.json` after the first runs, then fix or disable those lines.
- Stooq has no company name, so those rows may show only the ticker. Market cap and sector are not collected.
- The first version of this engine was written without internet access, so the live fetching has not yet been tested against the real sources. Expect to adjust something after the first real run.
- Year-change proposals use price return (not total return) and need GDP, recession flag and the "what defined this year" text filled in by hand.
- Nothing here is investment advice.

## For Claude / developers

- Tests (no internet needed): `python3 -m unittest discover -s live/tests -v`
- Offline end-to-end run on hand-written fixtures into a temp folder: `python3 live/update.py --fixtures`
- All network goes through one function, `fetch(url) -> text`, so it can be swapped in tests.
