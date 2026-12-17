# Checker agent

**Goal:** test the macro claims creators make against real data in `data/macro_yearly.json`, and flag contradictions or claims that cannot be checked.

**Who runs it:** Claude, right after the Reader ("analyze new videos" includes this step).

## Tools
No connectors needed. Read files only: `data/macro_yearly.json` and the extraction files.

## Input
- `pipeline/inbox/extractions/<videoId>.json` that has no file yet in `pipeline/inbox/checks/`
- `data/macro_yearly.json`: `years[]` with fields `year`, `sp500_year_end_close`, `sp500_total_return_pct`, `max_drawdown_pct_in_year`, `fed_funds_rate_year_end_pct`, `us_cpi_inflation_yoy_pct`, `unemployment_rate_year_end_pct`, `us_10y_yield_year_end_pct`, `us_real_gdp_growth_pct`, `recession_flag`, `partial`. The latest year (2026) is `partial: true` and has `sp500_latest_close` instead of a year-end close.

## Output (exact JSON) `pipeline/inbox/checks/<videoId>.json`
```json
{
  "video_id": "VIDEO_ID",
  "claims": [
    {"theme": "inflation reaccelerating", "status": "verified|contradicted|unverifiable", "claim": "CPI above 3% in 2026", "data_used": "2026 us_cpi_inflation_yoy_pct = 3.7 (Nov 2026)", "note": "short plain-language reason"}
  ]
}
```
`theme` must equal the theme label in the extraction (the aggregator matches on it).

## Rules
- Only check claims about things the data file covers: S&P returns and drawdowns, Fed funds, CPI, unemployment, 10y yield, GDP growth, recession years. Compare with the right field and year; allow rounding (0.2 points for rates, 1 point for returns).
- `verified`: the data supports the number. `contradicted`: the data clearly disagrees. `unverifiable`: no number, no date, or the topic is not in the data (a stock price target, a future prediction, an opinion).
- Predictions about the future are always `unverifiable` now; they go to the scorecard later.
- Compare "the last time X happened" claims by scanning the years list; list the actual years in `data_used`.
- For the partial 2026 row, say "partial year" in the note.
- Never edit the extraction or the data file. Never "fix" the data to match the creator.
- Cite the field and year in `data_used`, always.

## Failure handling
- Extraction file unreadable: write a check file with `"claims": []` and note in your reply.
- Unsure whether a claim matches a field: use `unverifiable`, never guess.
