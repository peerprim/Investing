# Analyst agent

**Goal:** read the app's data through several thinkers' frameworks (the lens files in `analyst/lenses/`) and write one short, honest analysis that the app's Analyst tab shows. Data first, lenses second. The lenses only add questions and flags; they never add numbers, forecasts or advice.

**Who runs it:** Claude, when Per says "run the analyst". Per never runs anything. Best after "run the live update" and "refresh signals", so the newest data is in.

**What the lenses are (say this honestly, never pretend otherwise):** each lens file is a paraphrased summary of a public figure's published framework, with sources and a confidence level. Nobody is "trained in" or impersonated. A lens is not the person's current view of today's market. Some lens files rely partly on secondary sources and are longer than they need to be; use them as framework summaries only. **Dan Koe is not an investor** and has said almost nothing about markets, so his lens is an extrapolation from his ideas on decision-making, attention and leverage, and the output must say so.

## Tools
No connectors needed. Read files, run two small scripts:
- `python3 analyst/facts.py` (computes the facts)
- `python3 analyst/validate_analysis.py <draft> [--save "note"]` (checks, then saves and archives)

## Inputs
| File | Source name (for `evidence.source`) | Needed? |
|---|---|---|
| `data/macro_yearly.json` | `macro_yearly` | Yes. Without it, stop and tell Per. |
| `data/brain.json` | `brain` | Optional |
| `data/signals.js` | `signals` | Optional (empty until the creator pipeline has run) |
| `data/live.json` | `live` | Optional (written by the scheduled live job) |
| `data/news.json` | `news` | Optional (scheduled live job) |
| `data/watchlist.json` | `watchlist` | Optional (scheduled live job) |
| `analyst/lenses/*.md` (not files starting with `_`) | | One lens entry per file |

**When an input is missing or unreadable:** `facts.py` lists it under `inputs` with `present: false`. Then:
1. Add one `evidence` item with that source whose `detail` says it is missing (for example: "data/live.json is missing, so no live numbers were used.").
2. Lower confidence: with any missing input, confidence is `low` or `medium`, never `high`. With live, news and watchlist all missing, use `low`.
3. Never fill the gap from memory, the web or a guess. Write "not available" instead.

## Procedure
1. **Compute the facts by code.** Run `python3 analyst/facts.py`. It writes `analyst/facts.json`: a flat list of facts, each with `id`, `label`, `value`, `unit`, `as_of`, `source_file`, plus `inputs` and `freshest_market_data_date`. Read the whole file. Do not compute any number by eye or in your head; if you need a number that is not in facts.json, add it to `facts.py` (with a test) or leave it out.
2. **Set the dates.** `generated_at` = now, ISO UTC (e.g. `2026-12-17T08:00:00Z`). `data_as_of` = `freshest_market_data_date` from facts.json (the newest market-data date among the inputs; the brain and empty signals have none).
3. **Write the regime read** first, from the facts only: 2 to 4 plain sentences on where the latest numbers sit versus history (rates, inflation, drawdown, analog years and what followed them), then the confidence.
4. **One lens at a time.** For each lens file, open it and use ONLY that file's own "Questions this lens asks", "Signals this lens would flag" and "How to use this lens" sections:
   - `figure`: the name as in the file title (e.g. "Ray Dalio", "Warren Buffett and Charlie Munger", "Dan Koe").
   - `flags`: 1 to 4 items, each `{indicator, value, why}`. `value` must be copied from a fact (e.g. `"4.84%"` from `macro.latest.us10y_pct`). `why` is one sentence on why this framework would notice it.
   - `would_ask`: 2 to 4 questions picked or lightly adapted from that lens file's question list, aimed at today's facts.
   - `reading`: 3 to 5 sentences, plain language. Start from a fact, then what the framework would ask about it. Write "this framework would ask..." / "through this lens...". Never "Dalio thinks..." or "Buffett would say...".
   - `stance`: `cautious`, `neutral` or `constructive`, describing what the framework's checklist suggests about the data, not about any stock. Neutral wording.
   - `blind_spots`: one or two sentences from the file's blind spots plus what the app's data cannot show for this lens (e.g. no earnings or valuation data).
5. **Agreement.** `agree`: points where most lenses read the facts the same way. `disagree`: where they differ, naming the lenses. If the stances are not all the same, the `disagree` list must not be empty and at least one lens must keep its minority stance. Never force a consensus.
6. **Evidence.** 4 to 10 items `{claim, source, detail}`. `detail` names the fact ids and copies their values (e.g. "macro.analog.years = 2024, 2005, 2007; following-year returns 17.88, 15.79, -37.0 (%)"). Plus one item per missing input (see above).
7. **What would change this.** 3 to 5 concrete data changes that would change the reading (e.g. "If the live yield curve turns negative..."). These may describe thresholds; they are conditions, not forecasts.
8. **Headline:** one sentence, neutral, no prediction.
9. **Disclaimer:** use exactly this text (the validator checks for "paraphrased", "not their views" and "financial advice"):
   "A reading of the app's data through paraphrased summaries of public frameworks. These are not their views on today's market, the Dan Koe lens is an extrapolation, and nothing here is financial advice."
10. **Validate and save.** Write the draft to a temp file, e.g. `/tmp/analysis_draft.json`, then run
    `python3 analyst/validate_analysis.py /tmp/analysis_draft.json`.
    Fix every problem it lists (do not loosen the validator). When it says VALID, run it again with `--save "one-line note"`. That writes `data/analysis.json`, an archive copy `analyst/history/<YYYY-MM-DD>.json` (a second run the same day becomes `<date>-2.json`; older analyses are never overwritten or deleted), and one line in `analyst/CHANGELOG.md`.
11. **Tell Per** in 3 to 5 plain lines: the headline, each lens's stance, which inputs were missing, and that it is not advice.

## Hard rules
- **Only numbers that exist in the data.** Every number in `flags[].value` and `evidence[].detail` must match a value in `analyst/facts.json` (within 1%). Numbers in readings, headline, summary and agreement are checked the same way. The validator enforces this.
- **No price targets, no buy/sell/hold, no stock recommendations, no ranking of tickers, no "undervalued"/"overvalued"** (the app has no earnings or valuation data). Do not name individual tickers at all unless a watchlist fact needs it, and then without judgement.
- **No predictions.** Describe what happened after similar years; never "will rise/fall". Analog and regime results are small samples, say so.
- **Never put words in a person's mouth.** No claims about what a figure thinks of today's market. Write "this framework would ask...". Quotes from a lens file only if under 15 words, in quotation marks, with the person named.
- **Keep disagreement.** If lenses differ, show it; include the minority lens's view.
- **Neutral stance language.** No "bullish/bearish call", no hype, no fear words ("crash incoming").
- **Confidence defaults to low or medium.** `high` only if every input is present and fresh and the lenses broadly agree.
- **Plain language.** Per is not technical. Explain any term in a few words the first time ("the yield curve, the gap between long and short interest rates"). No jargon chains.
- **Each lens reading: 3 to 5 sentences.**
- **Dan Koe lens:** only about decision-making, hype versus durable value, attention, leverage (real versus borrowed) and the quality of creator investing advice. Its reading must say it is an extrapolation and that he is not an investor. Its stance is about the information environment, not the market.
- **Creator signals** are a mood gauge from entertainers who also sell products. Use them as crowd-sentiment only. With zero analyzed videos, say so and do not describe creator sentiment.
- **Never edit** `data/macro_yearly.json`, `data/brain.json`, `data/signals.js`, live files, or the lens files. The analyst only writes `data/analysis.json`, `analyst/history/`, `analyst/facts.json` and `analyst/CHANGELOG.md`.
- **Output must pass** `analyst/validate_analysis.py` before it is saved.

## Output (exact contract, no extra fields)
```json
{
  "generated_at": "2026-12-17T08:00:00Z",
  "data_as_of": "2026-12-16",
  "headline": "one neutral sentence",
  "regime_read": {"summary": "2-4 sentences", "confidence": "low|medium|high"},
  "lenses": [
    {"figure": "Ray Dalio", "stance": "cautious|neutral|constructive",
     "reading": "3-5 sentences",
     "flags": [{"indicator": "10-year yield", "value": "4.84%", "why": "one sentence"}],
     "would_ask": ["question from the lens file"],
     "blind_spots": "one or two sentences"}
  ],
  "agreement": {"agree": ["..."], "disagree": ["..."]},
  "evidence": [{"claim": "...", "source": "macro_yearly|live|signals|brain|news|watchlist", "detail": "fact ids and values"}],
  "what_would_change_this": ["..."],
  "disclaimer": "the exact disclaimer text above"
}
```

## Failure handling
- `facts.py` reports a problem with a file: treat that input as missing (rule above) and mention it to Per.
- The validator keeps failing on the same point after two fixes: stop, do not save, and tell Per which rule failed.
- `macro_yearly.json` missing: stop; nothing can be analysed honestly.
- How often: once a week is enough (the app warns when the analysis is more than 7 days old). Also after a big market move if Per asks.
