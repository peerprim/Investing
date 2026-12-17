#!/usr/bin/env python3
"""Market Compass Analyst: compute a fixed set of facts BY CODE.

Reads whatever exists of:
  data/macro_yearly.json, data/live.json, data/news.json,
  data/watchlist.json, data/signals.js, data/brain.json
and writes analyst/facts.json: a flat, labelled list of facts.

Every fact: {id, label, value, unit, as_of, source_file, note?}
Rules: standard library only; never estimates or fills a missing value.
A missing input is listed in "inputs" with present=false; facts that need
it are simply not produced.

Usage (Claude runs this, not Per):
  python3 analyst/facts.py                     # repo data -> analyst/facts.json
  python3 analyst/facts.py --data-dir DIR --out PATH
"""
import argparse
import datetime as dt
import json
import math
import os
import re
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)

FEATURES = ["us_cpi_inflation_yoy_pct", "us_10y_yield_year_end_pct",
            "fed_funds_rate_year_end_pct", "unemployment_rate_year_end_pct",
            "us_real_gdp_growth_pct"]
FEATURE_LABEL = {"us_cpi_inflation_yoy_pct": "inflation (CPI)",
                 "us_10y_yield_year_end_pct": "10-year yield",
                 "fed_funds_rate_year_end_pct": "Fed funds rate",
                 "unemployment_rate_year_end_pct": "unemployment",
                 "us_real_gdp_growth_pct": "real GDP growth"}
ANALOG_K = 3
MONTHS = {m: i for i, m in enumerate(
    ["jan", "feb", "mar", "apr", "may", "jun", "jul", "aug", "sep", "oct", "nov", "dec"], 1)}
ISO_RE = re.compile(r"(?<!\d)(\d{4}-\d{2}-\d{2})(?!\d)")


# ------------------------------------------------------------ helpers
def num(x):
    return isinstance(x, (int, float)) and not isinstance(x, bool) and math.isfinite(x)


def r2(x):
    return None if x is None else round(x, 2)


def mean(v):
    return sum(v) / len(v) if v else None


def median(v):
    s = sorted(v)
    n = len(s)
    if not n:
        return None
    return s[n // 2] if n % 2 else (s[n // 2 - 1] + s[n // 2]) / 2


def load_json(path):
    try:
        with open(path, encoding="utf-8") as f:
            return json.load(f)
    except FileNotFoundError:
        return None


def load_signals_js(path):
    """data/signals.js is `window.SIGNALS = {...};`"""
    try:
        with open(path, encoding="utf-8") as f:
            txt = f.read()
    except FileNotFoundError:
        return None
    a, b = txt.find("{"), txt.rfind("}")
    if a < 0 or b < a:
        raise ValueError("signals.js: no JSON object found")
    return json.loads(txt[a:b + 1])


def date_part(s):
    """First ISO date (YYYY-MM-DD) in a string, else None."""
    if not isinstance(s, str):
        return None
    m = ISO_RE.search(s)
    return m.group(1) if m else None


def note_as_of(note, year, fallback):
    """Turn a field note into an as_of string without guessing.
    '2026-12-14 DGS10' -> '2026-12-14'; 'Nov 2026 ...' -> '2026-11';
    'through Dec 15' -> '<year>-12-15'. Otherwise the fallback."""
    if not isinstance(note, str):
        return fallback
    d = date_part(note)
    if d:
        return d
    m = re.search(r"\b([A-Z][a-z]{2})[a-z]*\.? (\d{4})\b", note)
    if m and m.group(1).lower() in MONTHS:
        return "%s-%02d" % (m.group(2), MONTHS[m.group(1).lower()])
    m = re.search(r"\b([A-Z][a-z]{2})[a-z]*\.? (\d{1,2})\b", note)
    if m and m.group(1).lower() in MONTHS:
        return "%d-%02d-%02d" % (year, MONTHS[m.group(1).lower()], int(m.group(2)))
    return fallback


class Facts:
    def __init__(self):
        self.items = []
        self.ids = set()

    def add(self, fid, label, value, as_of, source_file, unit=None, note=None):
        if fid in self.ids:
            raise ValueError("duplicate fact id " + fid)
        self.ids.add(fid)
        f = {"id": fid, "label": label, "value": value, "unit": unit,
             "as_of": as_of, "source_file": source_file}
        if note:
            f["note"] = note
        self.items.append(f)


# ------------------------------------------------------------ macro
def macro_facts(F, macro):
    src = "data/macro_yearly.json"
    years = [r for r in macro.get("years", []) if isinstance(r, dict) and isinstance(r.get("year"), int)]
    years.sort(key=lambda r: r["year"])
    row = {r["year"]: r for r in years}
    full = [r for r in years if not r.get("partial")]
    if not years:
        return None
    cur = years[-1]
    cy = cur["year"]
    partial = bool(cur.get("partial"))
    row_date = date_part(cur.get("as_of")) or date_part(cur.get("sp500_latest_close_date"))
    cur_asof = row_date or str(cy)
    market_date = cur.get("sp500_latest_close_date") or row_date

    F.add("macro.latest.year", "Latest year in the history table" + (" (partial year)" if partial else ""),
          cy, cur_asof, src)
    close = cur.get("sp500_latest_close") if partial else cur.get("sp500_year_end_close")
    if num(close):
        F.add("macro.latest.sp500_close", "S&P 500 latest close in the history table", close,
              cur.get("sp500_latest_close_date") or cur_asof, src, "index points")
    fields = [
        ("sp500_total_return_pct", "macro.latest.sp500_return_ytd_pct",
         "S&P 500 total return so far this year" if partial else "S&P 500 total return", "%", None),
        ("max_drawdown_pct_in_year", "macro.latest.max_drawdown_pct", "Worst drop within the year so far", "%", "max_drawdown_note"),
        ("fed_funds_rate_year_end_pct", "macro.latest.fed_funds_pct", "Fed funds rate (latest month in table)", "%", "fed_funds_note"),
        ("us_cpi_inflation_yoy_pct", "macro.latest.cpi_yoy_pct", "Inflation, CPI year over year (latest in table)", "%", "cpi_note"),
        ("unemployment_rate_year_end_pct", "macro.latest.unemployment_pct", "Unemployment rate (latest in table)", "%", "unemployment_note"),
        ("us_10y_yield_year_end_pct", "macro.latest.us10y_pct", "10-year Treasury yield (latest in table)", "%", "us10y_note"),
        ("us_real_gdp_growth_pct", "macro.latest.gdp_growth_pct", "Real GDP growth for the year", "%", "gdp_note"),
    ]
    for key, fid, label, unit, note_key in fields:
        v = cur.get(key)
        asof = note_as_of(cur.get(note_key), cy, cur_asof) if note_key else (market_date or cur_asof)
        if num(v):
            F.add(fid, label, v, asof, src, unit)
        else:
            F.add(fid, label + " (NOT AVAILABLE, not estimated)", None, cur_asof, src, unit,
                  note=cur.get(note_key) if note_key else None)
    F.add("macro.latest.recession_flag", "Official (NBER) recession month in the latest year",
          bool(cur.get("recession_flag")), cur_asof, src)

    # previous complete year and changes
    prev = row.get(cy - 1)
    if prev and not prev.get("partial"):
        py = prev["year"]
        for key, short, unit in (("sp500_total_return_pct", "sp500_total_return_pct", "%"),
                                 ("max_drawdown_pct_in_year", "max_drawdown_pct", "%"),
                                 ("fed_funds_rate_year_end_pct", "fed_funds_pct", "%"),
                                 ("us_cpi_inflation_yoy_pct", "cpi_yoy_pct", "%"),
                                 ("unemployment_rate_year_end_pct", "unemployment_pct", "%"),
                                 ("us_10y_yield_year_end_pct", "us10y_pct", "%"),
                                 ("us_real_gdp_growth_pct", "gdp_growth_pct", "%")):
            if num(prev.get(key)):
                F.add("macro.prev.%s" % short, "%d full year: %s" % (py, key), prev[key], str(py), src, unit)
        for key, short in (("fed_funds_rate_year_end_pct", "fed_funds"), ("us_cpi_inflation_yoy_pct", "cpi"),
                           ("unemployment_rate_year_end_pct", "unemployment"), ("us_10y_yield_year_end_pct", "us10y")):
            if num(cur.get(key)) and num(prev.get(key)):
                F.add("macro.change_vs_prev.%s_pts" % short,
                      "Change in %s, latest vs %d year-end" % (FEATURE_LABEL[key], py),
                      r2(cur[key] - prev[key]), cur_asof, src, "percentage points")

    # spreads on the latest row
    ff, cpi, y10 = cur.get("fed_funds_rate_year_end_pct"), cur.get("us_cpi_inflation_yoy_pct"), cur.get("us_10y_yield_year_end_pct")
    if num(ff) and num(cpi):
        F.add("macro.latest.real_policy_rate_pts", "Fed funds minus inflation (a rough 'real' policy rate)",
              r2(ff - cpi), cur_asof, src, "percentage points")
    if num(ff) and num(y10):
        F.add("macro.latest.us10y_minus_fed_funds_pts",
              "10-year yield minus Fed funds (yearly-table curve proxy; negative = short rate above long yield)",
              r2(y10 - ff), cur_asof, src, "percentage points")
        F.add("macro.latest.curve_proxy_sign", "Yearly-table curve proxy sign",
              "normal (10y above Fed funds)" if y10 > ff else ("inverted (Fed funds above 10y)" if y10 < ff else "flat"),
              cur_asof, src)

    # percentiles of current values vs complete years
    for key, short in (("us_cpi_inflation_yoy_pct", "cpi"), ("us_10y_yield_year_end_pct", "us10y"),
                       ("fed_funds_rate_year_end_pct", "fed_funds"), ("unemployment_rate_year_end_pct", "unemployment")):
        hist = [r[key] for r in full if num(r.get(key))]
        if num(cur.get(key)) and hist:
            higher = sum(1 for v in hist if v > cur[key])
            F.add("macro.rank.%s_years_higher" % short,
                  "Complete years %d-%d with a higher %s than the latest value" % (full[0]["year"], full[-1]["year"], FEATURE_LABEL[key]),
                  higher, cur_asof, src, "years", note="out of %d complete years" % len(hist))
    F.add("macro.history.complete_years", "Number of complete years in the history table", len(full),
          str(full[-1]["year"]) if full else None, src, "years")
    F.add("macro.history.first_year", "First year in the history table", years[0]["year"], str(years[0]["year"]), src)

    # S&P return stats (complete years)
    rets = [(r["year"], r["sp500_total_return_pct"]) for r in full if num(r.get("sp500_total_return_pct"))]
    if rets:
        vals = [v for _, v in rets]
        lo = min(rets, key=lambda t: t[1])
        hi = max(rets, key=lambda t: t[1])
        F.add("macro.sp500.avg_total_return_pct", "Average yearly S&P 500 total return, complete years",
              r2(mean(vals)), str(full[-1]["year"]), src, "%", note="%d years" % len(vals))
        F.add("macro.sp500.down_years", "Complete years with a negative S&P 500 total return",
              sum(1 for v in vals if v < 0), str(full[-1]["year"]), src, "years")
        F.add("macro.sp500.worst_year", "Worst complete year (year)", lo[0], str(lo[0]), src)
        F.add("macro.sp500.worst_year_return_pct", "Worst complete year total return", lo[1], str(lo[0]), src, "%")
        F.add("macro.sp500.best_year", "Best complete year (year)", hi[0], str(hi[0]), src)
        F.add("macro.sp500.best_year_return_pct", "Best complete year total return", hi[1], str(hi[0]), src, "%")

    def next_ret(y):
        n = row.get(y + 1)
        if n and not n.get("partial") and num(n.get("sp500_total_return_pct")):
            return n["sp500_total_return_pct"]
        return None

    def group(prefix, label, years_in):
        pairs = [(y, next_ret(y)) for y in years_in]
        used = [(y, v) for y, v in pairs if v is not None]
        F.add(prefix + ".years", label + ": matching years", [y for y in years_in], str(full[-1]["year"]), src)
        F.add(prefix + ".count", label + ": number of matching years", len(years_in), str(full[-1]["year"]), src, "years")
        F.add(prefix + ".next_year_returns_pct",
              label + ": S&P 500 total return in the following year, same order as next_year_of",
              [v for _, v in used], str(full[-1]["year"]), src, "%")
        F.add(prefix + ".next_year_of", label + ": the years those following-year returns belong to",
              [y + 1 for y, _ in used], str(full[-1]["year"]), src)
        if used:
            vals = [v for _, v in used]
            F.add(prefix + ".next_year_avg_pct", label + ": average following-year S&P 500 return",
                  r2(mean(vals)), str(full[-1]["year"]), src, "%", note="%d complete following years" % len(vals))
            F.add(prefix + ".next_year_min_pct", label + ": lowest following-year return", min(vals), str(full[-1]["year"]), src, "%")
            F.add(prefix + ".next_year_max_pct", label + ": highest following-year return", max(vals), str(full[-1]["year"]), src, "%")
            F.add(prefix + ".next_year_positive", label + ": following years with a positive return",
                  sum(1 for v in vals if v > 0), str(full[-1]["year"]), src, "years")
        return used

    # recession years
    group("macro.recession", "Recession years (NBER flag)",
          [r["year"] for r in full if r.get("recession_flag")])
    # CPI > 4
    group("macro.cpi_above_4", "Years with CPI inflation above 4%",
          [r["year"] for r in full if num(r.get("us_cpi_inflation_yoy_pct")) and r["us_cpi_inflation_yoy_pct"] > 4])

    # drawdowns
    dd = [(r["year"], r["max_drawdown_pct_in_year"]) for r in full if num(r.get("max_drawdown_pct_in_year"))]
    if dd:
        vals = [v for _, v in dd]
        worst = min(dd, key=lambda t: t[1])
        span = "%d-%d" % (dd[0][0], dd[-1][0])
        F.add("macro.drawdown.years_with_data", "Complete years with drawdown data (" + span + ")", len(vals), span, src, "years")
        F.add("macro.drawdown.median_pct", "Median worst in-year drop, " + span, r2(median(vals)), span, src, "%")
        F.add("macro.drawdown.avg_pct", "Average worst in-year drop, " + span, r2(mean(vals)), span, src, "%")
        F.add("macro.drawdown.worst_year", "Year with the deepest in-year drop", worst[0], str(worst[0]), src)
        F.add("macro.drawdown.worst_pct", "Deepest in-year drop", worst[1], str(worst[0]), src, "%")
        F.add("macro.drawdown.years_10pct_or_worse", "Years whose worst drop was 10% or more, " + span,
              sum(1 for v in vals if v <= -10), span, src, "years")
        F.add("macro.drawdown.years_20pct_or_worse", "Years whose worst drop was 20% or more, " + span,
              sum(1 for v in vals if v <= -20), span, src, "years")
        cdd = cur.get("max_drawdown_pct_in_year")
        if num(cdd) and cur is not full[-1]:
            F.add("macro.drawdown.years_deeper_than_latest",
                  "Complete years (" + span + ") whose worst drop was deeper than this year's so far",
                  sum(1 for v in vals if v < cdd), span, src, "years")

    # analogs (same method as the app: z-scores over complete years, RMS over available features, >=3 needed)
    scale = {}
    for f in FEATURES:
        v = [r[f] for r in full if num(r.get(f))]
        m = mean(v) or 0.0
        sd = math.sqrt(sum((x - m) ** 2 for x in v) / (len(v) or 1)) or 1.0
        scale[f] = sd

    def distance(a, b):
        s, c, used = 0.0, 0, []
        for f in FEATURES:
            if num(a.get(f)) and num(b.get(f)):
                d = (a[f] - b[f]) / scale[f]
                s += d * d
                c += 1
                used.append(f)
        return (math.sqrt(s / c) if c >= 3 else None), used

    pool = [r for r in years if r["year"] < cy and next_ret(r["year"]) is not None]
    scored = []
    for r in pool:
        d, used = distance(cur, r)
        if d is not None:
            scored.append((d, r["year"], used))
    scored.sort()
    top = scored[:ANALOG_K]
    if top:
        used_feats = [FEATURE_LABEL[f] for f in FEATURES if num(cur.get(f))]
        missing_feats = [FEATURE_LABEL[f] for f in FEATURES if not num(cur.get(f))]
        F.add("macro.analog.k", "Number of nearest analog years used", len(top), cur_asof, src, "years")
        F.add("macro.analog.features_used", "Measures compared for analog years", used_feats, cur_asof, src,
              note=("skipped because missing for the latest year: " + ", ".join(missing_feats)) if missing_feats else None)
        F.add("macro.analog.years", "Nearest analog years to the latest year (most similar first)",
              [y for _, y, _ in top], cur_asof, src)
        F.add("macro.analog.distances", "Distance of each analog year (lower = more similar, z-score units)",
              [round(d, 2) for d, _, _ in top], cur_asof, src)
        nr = [next_ret(y) for _, y, _ in top]
        F.add("macro.analog.next_year_returns_pct", "S&P 500 total return in the year after each analog year (same order)",
              nr, cur_asof, src, "%")
        F.add("macro.analog.next_year_of", "The years those returns belong to", [y + 1 for _, y, _ in top], cur_asof, src)
        F.add("macro.analog.next_year_avg_pct", "Average of those following-year returns", r2(mean(nr)), cur_asof, src, "%",
              note="only %d years; a hint about spread, not a forecast" % len(nr))
        F.add("macro.analog.next_year_min_pct", "Lowest of those following-year returns", min(nr), cur_asof, src, "%")
        F.add("macro.analog.next_year_max_pct", "Highest of those following-year returns", max(nr), cur_asof, src, "%")
        for i, (_, y, _) in enumerate(top, 1):
            a = row[y]
            for f, short in (("us_cpi_inflation_yoy_pct", "cpi"), ("us_10y_yield_year_end_pct", "us10y"),
                             ("fed_funds_rate_year_end_pct", "fed_funds"), ("unemployment_rate_year_end_pct", "unemployment")):
                if num(a.get(f)):
                    F.add("macro.analog.%d.%s_pct" % (i, short), "Analog year %d (%d): %s" % (i, y, FEATURE_LABEL[f]),
                          a[f], str(y), src, "%")

    # regime tests on the latest row (same names as data/brain.json regime notes)
    ue = cur.get("unemployment_rate_year_end_pct")
    tests = [
        ("high_inflation_high_yields", "Latest row: CPI > 5% and 10y > 7%",
         num(cpi) and num(y10), lambda: cpi > 5 and y10 > 7),
        ("zero_rate", "Latest row: Fed funds < 0.5%", num(ff), lambda: ff < 0.5),
        ("short_above_long", "Latest row: Fed funds above the 10y yield", num(ff) and num(y10), lambda: ff > y10),
        ("cool_inflation_low_unemployment", "Latest row: CPI < 2.5% and unemployment < 5%",
         num(cpi) and num(ue), lambda: cpi < 2.5 and ue < 5),
        ("high_10y", "Latest row: 10y yield at or above 4.5%", num(y10), lambda: y10 >= 4.5),
        ("cpi_above_4", "Latest row: CPI above 4%", num(cpi), lambda: cpi > 4),
    ]
    for key, label, ok, fn in tests:
        if ok:
            F.add("macro.latest.matches_" + key, label, bool(fn()), cur_asof, src)
    return market_date or row_date


# ------------------------------------------------------------ live
def live_facts(F, live):
    src = "data/live.json"
    k = live.get("kpis", {}) or {}
    dates = []
    labels = {"sp500": ("S&P 500 (live file)", "index points"), "dgs10": ("10-year yield (live file)", "%"),
              "fedfunds": ("Fed funds (live file)", "%"), "unrate": ("Unemployment (live file)", "%"),
              "vix": ("VIX volatility index (live file)", "index points"),
              "curve_10y2y": ("Yield curve 10y minus 2y (live file)", "percentage points"),
              "cpi_yoy": ("Inflation CPI year over year (live file)", "%")}
    for key, (label, unit) in labels.items():
        v = k.get(key)
        if isinstance(v, dict) and num(v.get("value")):
            stale = bool(v.get("stale"))
            F.add("live.%s" % key, label + (" (STALE: not refreshed on the last run)" if stale else ""),
                  v["value"], v.get("date"), src, unit)
            if v.get("date") and not stale:
                dates.append(v["date"][:10])
    sp = k.get("sp500")
    if isinstance(sp, dict) and num(sp.get("ytd_pct")):
        F.add("live.sp500_ytd_pct", "S&P 500 price return since last year-end (live file)", sp["ytd_pct"],
              sp.get("date"), src, "%")
    cv = k.get("curve_10y2y")
    if isinstance(cv, dict) and num(cv.get("value")):
        F.add("live.curve_sign", "Yield curve sign (10y minus 2y)",
              "inverted (negative)" if cv["value"] < 0 else ("flat (zero)" if cv["value"] == 0 else "normal (positive)"),
              cv.get("date"), src)
    series = live.get("series", {}) or {}
    cs = [p for p in series.get("curve_10y2y", []) if isinstance(p, list) and len(p) == 2 and num(p[1])]
    if cs:
        span = "%s to %s" % (cs[0][0], cs[-1][0])
        F.add("live.curve.days_in_series", "Days of yield-curve data in the live file (" + span + ")", len(cs), cs[-1][0], src, "days")
        F.add("live.curve.days_inverted", "Days with an inverted curve in that window", sum(1 for _, v in cs if v < 0),
              cs[-1][0], src, "days")
        streak = 0
        for _, v in reversed(cs):
            if v < 0:
                streak += 1
            else:
                break
        F.add("live.curve.current_inverted_streak_days", "Latest unbroken run of inverted days (0 = not inverted now)",
              streak, cs[-1][0], src, "days")
    vs = [p for p in series.get("vix", []) if isinstance(p, list) and len(p) == 2 and num(p[1])]
    vix = k.get("vix")
    if vs and isinstance(vix, dict) and num(vix.get("value")):
        vals = [v for _, v in vs]
        below = sum(1 for v in vals if v < vix["value"])
        F.add("live.vix.percentile_in_series", "VIX level vs the live file's own history: % of days lower than now",
              round(100.0 * below / len(vals), 1), vs[-1][0], src, "%",
              note="based on %d days (%s to %s); a short window, not long-run history" % (len(vals), vs[0][0], vs[-1][0]))
        F.add("live.vix.series_days", "Days of VIX data in the live file", len(vals), vs[-1][0], src, "days")
        F.add("live.vix.series_min", "Lowest VIX in the live file window", min(vals), vs[-1][0], src, "index points")
        F.add("live.vix.series_max", "Highest VIX in the live file window", max(vals), vs[-1][0], src, "index points")
    errs = live.get("errors") or []
    F.add("live.errors_count", "Fetch errors reported by the last live run", len(errs), (live.get("updated_at") or "")[:10] or None, src)
    return max(dates) if dates else None


# ------------------------------------------------------------ news
def news_facts(F, news):
    src = "data/news.json"
    items = [i for i in news.get("items", []) if isinstance(i, dict)]
    pubs = sorted(i.get("published", "")[:10] for i in items if date_part(i.get("published", "")))
    newest = pubs[-1] if pubs else None
    F.add("news.headlines_total", "Headlines in the news file", len(items), newest, src, "headlines")
    cats = {}
    for i in items:
        c = (i.get("category") or "uncategorized").strip().lower()
        cats[c] = cats.get(c, 0) + 1
    for c in sorted(cats):
        F.add("news.category." + re.sub(r"[^a-z0-9]+", "_", c).strip("_"), "Headlines in category '%s'" % c,
              cats[c], newest, src, "headlines")
    if newest:
        nd = dt.date.fromisoformat(newest)
        recent = sum(1 for p in pubs if (nd - dt.date.fromisoformat(p)).days <= 6)
        F.add("news.headlines_last_7_days", "Headlines published in the 7 days up to the newest one", recent, newest, src, "headlines")
        F.add("news.newest_date", "Date of the newest headline", newest, newest, src)
    return newest


# ------------------------------------------------------------ watchlist
def watchlist_facts(F, wl):
    src = "data/watchlist.json"
    rows = [r for r in wl.get("stocks", []) if isinstance(r, dict)]
    asof = wl.get("as_of")
    F.add("watchlist.count", "Tickers in the watchlist", len(rows), asof, src, "tickers")
    with_pct = [r for r in rows if num(r.get("pct_from_52w_high"))]
    F.add("watchlist.with_52w_data", "Tickers with a 52-week-high distance", len(with_pct), asof, src, "tickers")
    F.add("watchlist.over_50pct_below_52w_high", "Tickers more than 50% below their 52-week high",
          sum(1 for r in with_pct if r["pct_from_52w_high"] < -50), asof, src, "tickers")
    F.add("watchlist.over_20pct_below_52w_high", "Tickers more than 20% below their 52-week high",
          sum(1 for r in with_pct if r["pct_from_52w_high"] < -20), asof, src, "tickers")
    F.add("watchlist.stale", "Tickers marked stale (could not be refreshed)", sum(1 for r in rows if r.get("stale")),
          asof, src, "tickers")
    F.add("watchlist.creator_mentioned", "Tickers that came from creator mentions",
          sum(1 for r in rows if r.get("mentioned_by")), asof, src, "tickers")
    if with_pct:
        F.add("watchlist.median_pct_from_52w_high", "Median distance from the 52-week high across the watchlist",
              r2(median([r["pct_from_52w_high"] for r in with_pct])), asof, src, "%")
    d = [r.get("price_date") for r in rows if date_part(r.get("price_date") or "") and not r.get("stale")]
    return max(d) if d else (asof if date_part(asof or "") else None)


# ------------------------------------------------------------ signals
def signals_facts(F, sig):
    src = "data/signals.js"
    gen = (sig.get("generated_at") or "")[:10] or None
    ch = [c for c in sig.get("channels", []) if isinstance(c, dict)]
    vids = [v for v in sig.get("videos", []) if isinstance(v, dict)]
    themes = [t for t in sig.get("themes", []) if isinstance(t, dict)]
    F.add("signals.channels_listed", "Creator channels listed", len(ch), gen, src, "channels")
    F.add("signals.channels_with_videos", "Creator channels with at least one analyzed video",
          sum(1 for c in ch if num(c.get("videos_analyzed")) and c["videos_analyzed"] > 0), gen, src, "channels")
    F.add("signals.videos_analyzed", "Creator videos analyzed", len(vids), gen, src, "videos")
    F.add("signals.themes_count", "Creator themes that passed the 2-channel rule", len(themes), gen, src, "themes")
    bull = sum(1 for t in themes if t.get("direction") == "bullish")
    bear = sum(1 for t in themes if t.get("direction") == "bearish")
    F.add("signals.themes_bullish", "Themes whose majority of channels is bullish", bull, gen, src, "themes")
    F.add("signals.themes_bearish", "Themes whose majority of channels is bearish", bear, gen, src, "themes")
    F.add("signals.themes_crowded", "Themes marked crowded (bullish and 60%+ of channels agree)",
          sum(1 for t in themes if t.get("crowded")), gen, src, "themes")
    for t in themes:
        name = str(t.get("theme", "")).strip()
        if not name:
            continue
        slug = re.sub(r"[^a-z0-9]+", "_", name.lower()).strip("_")[:40]
        d = t.get("direction", "unknown")
        agree, total = t.get("channels_agreeing"), t.get("channels_total")
        F.add("signals.theme.%s.direction" % slug, "Theme '%s': majority direction" % name, d, t.get("last_seen") or gen, src)
        if num(agree):
            F.add("signals.theme.%s.channels_%s" % (slug, d if d in ("bullish", "bearish") else "agreeing"),
                  "Theme '%s': channels agreeing on '%s'" % (name, d), agree, t.get("last_seen") or gen, src, "channels",
                  note=("out of %s channels" % total) if num(total) else None)
    pubs = [v.get("published", "")[:10] for v in vids if date_part(v.get("published", ""))]
    return max(pubs) if pubs else None


# ------------------------------------------------------------ brain
def brain_facts(F, brain):
    src = "data/brain.json"
    asof = (brain.get("updated_at") or "")[:10] or None
    lessons = brain.get("lessons") or []
    notes = brain.get("regime_notes") or []
    F.add("brain.lessons_count", "Lessons in the macro brain", len(lessons), asof, src)
    F.add("brain.regime_notes_count", "Regime notes in the macro brain", len(notes), asof, src)
    for i, n in enumerate(notes, 1):
        if not isinstance(n, dict):
            continue
        desc = n.get("description", "")
        m = re.search(r"averaged ([+-]?\d+(?:\.\d+)?)% \((\d+) of (\d+) next years were positive\)", desc)
        if m:
            F.add("brain.regime.%d.next_year_avg_pct" % i, "Brain note '%s': average next-year return" % n.get("regime", ""),
                  float(m.group(1)), asof, src, "%")
            F.add("brain.regime.%d.next_years_positive" % i, "Brain note '%s': positive next years" % n.get("regime", ""),
                  int(m.group(2)), asof, src, "years", note="out of %s" % m.group(3))
            F.add("brain.regime.%d.next_years_total" % i, "Brain note '%s': next years counted" % n.get("regime", ""),
                  int(m.group(3)), asof, src, "years")
    return None  # the brain holds history, not market data: it does not set data_as_of


# ------------------------------------------------------------ main
INPUTS = [("macro_yearly", "macro_yearly.json", load_json, macro_facts),
          ("live", "live.json", load_json, live_facts),
          ("news", "news.json", load_json, news_facts),
          ("watchlist", "watchlist.json", load_json, watchlist_facts),
          ("signals", "signals.js", load_signals_js, signals_facts),
          ("brain", "brain.json", load_json, brain_facts)]


def build(data_dir, now=None):
    now = now or dt.datetime.now(dt.timezone.utc)
    F = Facts()
    inputs, market_dates = [], []
    for name, fname, loader, fn in INPUTS:
        path = os.path.join(data_dir, fname)
        entry = {"source": name, "file": "data/" + fname, "present": False, "market_data_date": None, "problem": None}
        try:
            obj = loader(path)
        except Exception as e:  # unreadable file: report, never guess
            entry["problem"] = "could not read: %s" % e
            inputs.append(entry)
            continue
        if obj is None:
            entry["problem"] = "file missing"
            inputs.append(entry)
            continue
        entry["present"] = True
        try:
            d = fn(F, obj)
        except Exception as e:
            entry["problem"] = "facts failed: %s: %s" % (type(e).__name__, e)
            d = None
        entry["market_data_date"] = d
        if d:
            market_dates.append(d)
        inputs.append(entry)
    freshest = max(market_dates) if market_dates else None
    return {
        "generated_at": now.strftime("%Y-%m-%dT%H:%M:%SZ"),
        "freshest_market_data_date": freshest,
        "note": ("Computed by analyst/facts.py from the app's data files. Missing inputs are listed, never filled in. "
                 "Every number the Analyst writes in flags and evidence must come from this file."),
        "inputs": inputs,
        "facts": F.items,
    }


def main(argv=None):
    ap = argparse.ArgumentParser(description="Compute Analyst facts from the app's data files")
    ap.add_argument("--data-dir", default=os.path.join(ROOT, "data"))
    ap.add_argument("--out", default=os.path.join(HERE, "facts.json"))
    a = ap.parse_args(argv)
    res = build(a.data_dir)
    with open(a.out, "w", encoding="utf-8") as f:
        json.dump(res, f, indent=1, ensure_ascii=False)
        f.write("\n")
    print("wrote %s: %d facts; freshest market data %s" % (a.out, len(res["facts"]), res["freshest_market_data_date"]))
    for i in res["inputs"]:
        print("  %-13s %s" % (i["source"], "ok" if i["present"] and not i["problem"] else (i["problem"] or "missing")))
    return 0


if __name__ == "__main__":
    sys.exit(main())
