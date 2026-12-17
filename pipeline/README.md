# Creator Signals (Market Compass)

This is the part of the app that listens to investing YouTubers (ZIPTRADER and eight others), pulls out what they say, checks it against real numbers, and feeds the app. You never need Terminal. You ask Claude. Claude does the steps and runs the small scripts.

**Important:** these creators are entertainers who also sell courses and attention. Everything here is a mood gauge ("what are people excited about"), never advice. The app only counts a theme when several different channels say the same thing, and warns "crowded" when 60% or more of the channels are bullish the same way (crowds are often late).

## What you say to Claude

| You say | What happens |
|---|---|
| "run the scout" | Finds new videos. The first time it tests only 3 videos and tells you how many credits it used and whether transcripts work, then asks before pulling more. |
| "analyze new videos" | Reads each new video, saves a short structured note, then checks the macro claims against the real yearly data. |
| "refresh signals" | Rebuilds `data/signals.js` that the app shows (themes, tickers, videos, channel scores). |
| "update the brain" | Writes new evidence-backed lessons into `data/brain.json` and `data/brain.js`. |
| "score the channels" | When you have a prices file, checks old calls against what the prices did (hit rate per channel). |

Normal weekly flow: "run the scout", "analyze new videos", "refresh signals", "update the brain".

## The four helpers (agents)

- **Scout** (`agents/scout.md`): finds new videos from `channels.json`. Tests 3 videos first. Remembers where it stopped in `state.json`.
- **Reader** (`agents/reader.md`): turns each video into one note: stock mentions (direction, time frame, price levels), big-picture themes, a 3-line summary, a clickbait score, whether it is selling a course, and short exact quotes with time stamps.
- **Checker** (`agents/checker.md`): compares claims like "inflation is at 3.7%" with `data/macro_yearly.json` and marks them verified, contradicted or unverifiable.
- **Brain** (`agents/brain.md`): adds short lessons to the app's memory, only with evidence (year, numbers) and a confidence level (low, medium, high).

## Folder map

```
market-compass/
  data/
    macro_yearly.json / .js   real yearly numbers 1990-2026 (do not edit)
    signals.js                made by "refresh signals", read by the app
    brain.json / brain.js     the app's lessons and regime notes
  pipeline/
    README.md                 this file
    channels.json             the channel list; set "enabled": false to skip one
    state.json                where the Scout stopped last time
    extraction.schema.json    the exact shape of a video note
    agents/                   scout.md, reader.md, checker.md, brain.md
    inbox/
      queue.json              new videos waiting to be read (Scout writes)
      extractions/            one note per video (Reader writes)
      checks/                 one fact-check per video (Checker writes)
      lessons.json            lessons waiting to be merged (Brain writes)
      failed.json             videos that could not be read
    aggregate.py              builds signals.js
    brain_update.py           merges lessons, seeds history notes
    scorecard.py              hit rate per channel from a prices file
    brain_changelog.md        every change to the brain
    demo_fixtures/            clearly fake sample data for testing
    run_tests.py              self-check, prints PASS/FAIL
```

## How the numbers are counted

- A theme (for example "fed rate cuts") counts **once per channel**, not once per mention. Three videos from one channel are one vote.
- A theme only appears when at least 2 channels agree.
- A claim is discounted (not counted) if it has no checkable number or date and the Checker has not verified it. A claim the Checker found **contradicted** is dropped.
- "Crowded" = bullish and at least 60% of the enabled channels agree.
- Channel `hit_rate` stays empty until "score the channels" has enough old calls with prices.

## Costs and limits

- Main route: the vidIQ connector (uses vidIQ credits; the Scout measures the cost on its first 3-video test). Backup: Apify YouTube actors (also a connector). No new API keys.
- Transcript coverage is not tested yet. The Scout reports it first.

## Rules for the data

- Private research only. Transcripts are never saved and never published. Only short quotes (under 25 words), each with a time stamp and video link, are kept.
- Nothing here is investment advice.

## Testing

Ask Claude "run the pipeline tests". It runs `run_tests.py`, which uses the fake demo data (channels "Demo Channel A/B/C", tickers like DEMO1). Demo output goes to a temporary file and never into `data/`.
