# The Analyst (Market Compass)

## What it is
The Analyst reads the app's own numbers (the yearly history, the live numbers, the news, your watchlist, what the YouTubers say, and the macro brain) and then looks at them through the eyes of several well-known thinkers: Ray Dalio, Howard Marks, Nassim Taleb, Warren Buffett and Charlie Munger, George Soros, Peter Lynch, and Dan Koe.

Each thinker becomes one card on the **Analyst** screen with:
- a short reading (3 to 5 sentences),
- a stance: cautious, neutral or constructive,
- the numbers that framework would notice, and why,
- the questions it would ask,
- its blind spots.

Below the cards you see where the lenses agree and disagree, which data every claim rests on, and what would change the picture.

## What it is NOT
- **Not the real people.** Nobody can be "trained" into the app. Each thinker is a short written summary of their published ideas (a "lens file"), with sources. The Analyst never says what Dalio or Buffett thinks about today's market. It says "this framework would ask...".
- **Dan Koe is not an investor.** He writes about focus, attention, leverage and one-person businesses, and has said almost nothing about markets. His card is an *extrapolation*: it asks about hype versus lasting value, real versus borrowed leverage, and how trustworthy creator investing advice is. The card always says this.
- **Not advice.** No buy or sell calls, no price targets, no stock picks, no "this stock is cheap". The app has no company earnings or valuation data, so it could not honestly say that anyway.
- **Not a prediction.** When it says "the years most like today were followed by...", that is history with a tiny sample (36 years), never a forecast.
- **No made-up numbers.** A small program first calculates the facts from the data files. The Analyst may only use numbers from that list, and a checker refuses the analysis if any other number sneaks in.

## How to run it
Ask Claude: **"run the analyst"**.

Claude then:
1. calculates the facts (`analyst/facts.py` writes `analyst/facts.json`),
2. writes one card per lens, following `analyst/ANALYST.md`,
3. checks it (`analyst/validate_analysis.py`) and fixes anything the checker rejects,
4. saves it to `data/analysis.json` (what the app shows) and keeps a dated copy in `analyst/history/` (for example `2026-12-17.json`). Old analyses are never overwritten or deleted, so you build an archive you can look back on.
5. adds one line to `analyst/CHANGELOG.md` and tells you the headline and each stance.

If some data is missing (for example the live numbers have not been fetched yet), the Analyst says so on the Evidence list and lowers its confidence. It never fills the gap with a guess.

## How often
- Once a week is enough. The app shows a warning when the analysis is more than 7 days old.
- Best order for a full refresh: "run the live update", then "refresh signals", then "run the analyst".
- After a big market day you can ask for an extra run.

## How to add another thinker
1. Ask Claude: **"add a lens for <name>"** (for example Jeremy Grantham or Morgan Housel).
2. Claude copies `analyst/lenses/_TEMPLATE.md` to a new file, researches the person, and fills it in.
3. The rules in the template are strict on purpose:
   - write everything in our own words (paraphrase), never paste text from books, letters or videos;
   - direct quotes only very short (under 15 words), in quotation marks, with the source link;
   - every claim gets a source link, marked read / secondary / unverified;
   - anything that applies their ideas to our data is marked "inference";
   - if the person is not an investor, say so and treat the market lens as an extrapolation.
4. Next time you say "run the analyst", the new thinker gets a card automatically. (The checker refuses an analysis that skips any lens file.)

To remove a thinker, rename their file so it starts with `_` (for example `_peter-lynch.md`); files starting with `_` are ignored.

## Honest limits
- The lens files are summaries, partly built from secondary sources (articles and book summaries, not always the original books). Each file says how confident it is.
- The app's data is mostly yearly. Many of these frameworks need things the app does not have: company earnings, debt, valuation, credit and positioning data. The cards say when that is the case.
- 36 years of history is a small sample. "What happened next" can swing a lot because of one unusual year (like 2008).
- The YouTuber part is a mood gauge from entertainers who also sell courses; it is never treated as research.
- The Analyst itself is Claude writing within strict rules. The checker catches invented numbers, advice words and over-long readings, but it cannot judge whether a reading is wise. Read it as a set of good questions, not answers.
- Nothing here is financial advice.

## Files
```
analyst/
  README.md                    this file
  ANALYST.md                   the step-by-step instructions Claude follows
  facts.py                     calculates the facts from the data files
  facts.json                   the latest calculated facts
  validate_analysis.py         the checker (and --save, which saves + archives)
  CHANGELOG.md                 one line per run
  history/                     every saved analysis, by date (never overwritten)
  lenses/                      one file per thinker (_TEMPLATE.md = how to add one)
  sample_analysis_offline.json a first test analysis (not shown in the app)
  tests/                       self-checks: ask Claude "run the analyst tests"
```

For Claude: tests are `python3 -m unittest discover -s analyst/tests -v` (no internet, nothing written to `data/`).
