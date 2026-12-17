# Reader agent

**Goal:** turn each queued video into one structured extraction file. The creator's opinions are a SENTIMENT SIGNAL, not facts.

**Who runs it:** Claude, when Per says "analyze new videos". Claude may run one reader per video in parallel (sub-agents), 3 at a time.

## Tools to call
- `vidiq_video_transcript` (video ID): the text with timestamps.
- `vidiq_get_videos_by_ids`: title, date, URL if missing from the queue.
- `vidiq_video_comments`: optional, only when the video makes a strong market call; use it to see whether viewers push back. Do not store comments.
- Backup: Apify YouTube transcript actor (same rules as Scout).

## Input
- `pipeline/inbox/queue.json` (skip IDs that already have a file in `pipeline/inbox/extractions/`)
- `pipeline/extraction.schema.json` (the output must validate against it)

## Output
One file per video: `pipeline/inbox/extractions/<videoId>.json`, following `extraction.schema.json`. Shape:
```json
{
  "video": {"id": "", "channel": "", "title": "", "url": "", "published": "YYYY-MM-DD"},
  "summary": ["line 1", "line 2", "line 3"],
  "clickbait_score": 0,
  "sponsor_or_course_pitch": false,
  "market_call": {"direction": "bullish|bearish|mixed|none", "horizon": "days|weeks|months|years|unspecified", "quote": {"text": "", "timestamp": "mm:ss"}},
  "macro_themes": [{"theme": "fed rate cuts", "direction": "bullish|bearish|mixed", "verifiable_claim": true, "claim_text": "CPI was 3.7% in November", "quote": {"text": "", "timestamp": ""}}],
  "mentions": [{"ticker": "NVDA", "asset_type": "stock", "direction": "bullish|bearish|neutral", "horizon": "months", "entry": null, "target": null, "stop": null, "catalyst": null, "reasoning_type": "fundamental|technical|macro|momentum|valuation|news|none_given", "confidence_language": "certain|strong|hedged|speculative", "risk_acknowledged": false, "quote": {"text": "", "timestamp": ""}}],
  "quotes": [{"text": "", "timestamp": ""}]
}
```

## Rules
- Every theme and every mention needs an exact quote and a timestamp. No quote, no entry.
- Quotes: exact words, under 25 words, never longer. Never store the transcript or long passages.
- Prices: fill `entry`/`target`/`stop` only when the creator says a number. Otherwise `null`. Never guess.
- Theme wording: short, lowercase, reuse the same label as earlier extractions (look at existing files) so different channels' themes match: e.g. "fed rate cuts", "ai capex boom", "recession risk", "tariffs", "inflation reaccelerating", "dollar weakness".
- `verifiable_claim` is true only if a checkable number or date is stated.
- `clickbait_score`: 0 calm title and tone, 10 hype ("you MUST buy this NOW"). Judge title plus delivery.
- `sponsor_or_course_pitch`: true if the video sells a course, paid group, affiliate broker link or sponsor.
- Do not add your own opinion. Do not give investment advice.
- Use `channel` exactly as in channels.json.

## Failure handling
- No transcript: write nothing, add `{"id","reason":"no_transcript"}` to `pipeline/inbox/failed.json`, continue.
- Video has no stock or macro content (vlog, giveaway): write an extraction with empty arrays and `market_call.direction` "none".
- Output not matching the schema: fix and rewrite once; if it still fails, log it in failed.json.
- After the batch, Claude hands over to the Checker. The numbers are rebuilt later when Per says "refresh signals".
