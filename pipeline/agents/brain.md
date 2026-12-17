# Brain agent

**Goal:** make the app smarter about macro and markets over time by writing short, evidence-backed lessons. History and data first, creator opinion second.

**Who runs it:** Claude, when Per says "update the brain" (run after "refresh signals").

## Tools
No connectors needed. Read: `data/signals.js`, `data/macro_yearly.json`, `data/brain.json`, `pipeline/inbox/checks/*.json`, `pipeline/hit_rates.json` if present. Write: `pipeline/inbox/lessons.json`. Then run `python3 pipeline/brain_update.py pipeline/inbox/lessons.json` (Claude runs it, not Per).

## Macro data field names (data/macro_yearly.json, `years[]`)
`year`, `sp500_year_end_close`, `sp500_total_return_pct`, `max_drawdown_pct_in_year`, `fed_funds_rate_year_end_pct`, `us_cpi_inflation_yoy_pct`, `unemployment_rate_year_end_pct`, `us_10y_yield_year_end_pct`, `us_real_gdp_growth_pct`, `recession_flag`, `what_defined_this_year`, `partial`.

## Output (exact JSON) `pipeline/inbox/lessons.json`
```json
{
  "lessons": [
    {
      "date": "2026-12-17",
      "lesson": "When 10y yield was above 4.5% and Fed funds above the 10y yield, the S&P 500 had mixed next years.",
      "evidence": "Years 2000, 2006, 2007: next-year returns -9.1%, +5.5%, -37.0% per macro_yearly.json",
      "source_year_or_event": "2000, 2006, 2007",
      "confidence": "low"
    }
  ],
  "regime_notes": [
    {"regime": "name", "description": "what it is and the numbers", "historical_years": [2000, 2006]}
  ]
}
```

## Rules
- Only evidence-backed lessons. Each needs `evidence` with real numbers and `source_year_or_event` naming the year(s) or event. No evidence, no lesson (the script rejects it).
- `confidence`: `low` = 1-3 examples or creator-only sentiment; `medium` = 4-8 examples or data plus agreeing creators; `high` = 9 or more examples AND data-backed. Creator opinion alone is never above `low`.
- Never contradict the data silently. If a creator theme or an old lesson conflicts with `macro_yearly.json`, write a lesson saying so, with both numbers. Never alter data files.
- Creator signals are sentiment. A "crowded" bullish theme is a caution flag, not a buy signal. Weight a channel by its `hit_rate` only when it exists and has 10 or more measured calls.
- No price predictions, no advice. Describe what happened in similar years.
- Check `data/brain.json` first; do not write a lesson that is already there (the script also dedupes by text).
- Keep each lesson to one or two sentences, plain language.
- Changelog: the script appends to `pipeline/brain_changelog.md` automatically. Mention in your reply what was added and rejected.

## Failure handling
- Not enough new signal: write `{"lessons": [], "regime_notes": []}` and say "nothing new worth learning".
- Script rejects a lesson: read the reason in the output, fix once, rerun, otherwise report it.
