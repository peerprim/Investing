#!/usr/bin/env python3
"""Merge Brain-agent lessons into data/brain.json + data/brain.js. stdlib only.
  python3 brain_update.py lessons.json            merge lessons / regime notes
  python3 brain_update.py --seed-from-macro       compute data-derived regime notes from macro_yearly.json
Options: --data-dir DIR (default ../data), --changelog PATH
"""
import argparse, json, os, sys
from datetime import datetime, timezone

HERE = os.path.dirname(os.path.abspath(__file__))
DATA = os.path.join(os.path.dirname(HERE), "data")
CONF = ("low", "medium", "high")


def now():
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def norm(s):
    return " ".join(str(s).lower().split())


def load_brain(path):
    try:
        with open(path, encoding="utf-8") as f:
            b = json.load(f)
    except (OSError, ValueError):
        b = {}
    b.setdefault("updated_at", None)
    b.setdefault("lessons", [])
    b.setdefault("regime_notes", [])
    return b


def save_brain(b, data_dir):
    b["updated_at"] = now()
    with open(os.path.join(data_dir, "brain.json"), "w", encoding="utf-8") as f:
        json.dump(b, f, indent=1, ensure_ascii=False)
    with open(os.path.join(data_dir, "brain.js"), "w", encoding="utf-8") as f:
        f.write("window.BRAIN = " + json.dumps(b, indent=1, ensure_ascii=False) + ";\n")


def merge_lessons(brain, lessons):
    """Returns (added, skipped_reasons). Evidence-backed only, deduped by lesson text."""
    seen = {norm(l["lesson"]) for l in brain["lessons"]}
    added, skipped = [], []
    for l in lessons:
        miss = [k for k in ("lesson", "evidence", "source_year_or_event", "confidence") if not str(l.get(k, "")).strip()]
        if miss:
            skipped.append((l.get("lesson", "?")[:60], "missing " + ",".join(miss)))
            continue
        if l["confidence"] not in CONF:
            skipped.append((l["lesson"][:60], "bad confidence"))
            continue
        if norm(l["lesson"]) in seen:
            skipped.append((l["lesson"][:60], "duplicate"))
            continue
        seen.add(norm(l["lesson"]))
        rec = {"date": l.get("date") or now()[:10], "lesson": l["lesson"].strip(), "evidence": l["evidence"].strip(),
               "source_year_or_event": str(l["source_year_or_event"]).strip(), "confidence": l["confidence"]}
        brain["lessons"].append(rec)
        added.append(rec)
    return added, skipped


def merge_regimes(brain, notes):
    """Replace a note with the same regime name; add new ones. Returns (added, updated)."""
    idx = {norm(n["regime"]): i for i, n in enumerate(brain["regime_notes"])}
    add = upd = 0
    for n in notes:
        k = norm(n["regime"])
        if k in idx:
            if brain["regime_notes"][idx[k]] != n:
                brain["regime_notes"][idx[k]] = n
                upd += 1
        else:
            brain["regime_notes"].append(n)
            idx[k] = len(brain["regime_notes"]) - 1
            add += 1
    return add, upd


def log(path, lines):
    if not lines:
        return
    new = not os.path.exists(path)
    with open(path, "a", encoding="utf-8") as f:
        if new:
            f.write("# Brain changelog\n\nEvery change to data/brain.json is listed here (newest at the bottom).\n")
        f.write("\n## " + now() + "\n")
        for l in lines:
            f.write("- " + l + "\n")


# ---------- data-derived regime notes (computed, never invented) ----------
def seed_notes(macro_path):
    with open(macro_path, encoding="utf-8") as f:
        ys = json.load(f)["years"]
    by = {y["year"]: y for y in ys}

    def nxt(yr):
        n = by.get(yr + 1)
        if n is None or n.get("partial") or n.get("sp500_total_return_pct") is None:
            return None
        return n["sp500_total_return_pct"]

    def g(y, k):
        return y.get(k)

    rules = [
        ("High inflation and high yields (CPI > 5% and 10y > 7%)",
         lambda y: (g(y, "us_cpi_inflation_yoy_pct") or 0) > 5 and (g(y, "us_10y_yield_year_end_pct") or 0) > 7),
        ("Recession years (recession_flag = true)", lambda y: bool(y.get("recession_flag"))),
        ("Zero-rate years (Fed funds year-end < 0.5%)",
         lambda y: g(y, "fed_funds_rate_year_end_pct") is not None and y["fed_funds_rate_year_end_pct"] < 0.5),
        ("S&P 500 down years (total return < 0)",
         lambda y: g(y, "sp500_total_return_pct") is not None and not y.get("partial") and y["sp500_total_return_pct"] < 0),
        ("Deep in-year drawdown (worst drop 20% or more)",
         lambda y: g(y, "max_drawdown_pct_in_year") is not None and not y.get("partial") and y["max_drawdown_pct_in_year"] <= -20),
        ("Short rate above long yield (Fed funds > 10y yield, inversion proxy)",
         lambda y: None not in (g(y, "fed_funds_rate_year_end_pct"), g(y, "us_10y_yield_year_end_pct"))
         and not y.get("partial") and y["fed_funds_rate_year_end_pct"] > y["us_10y_yield_year_end_pct"]),
        ("Cool inflation and low unemployment (CPI < 2.5% and unemployment < 5%)",
         lambda y: None not in (g(y, "us_cpi_inflation_yoy_pct"), g(y, "unemployment_rate_year_end_pct")) and not y.get("partial")
         and y["us_cpi_inflation_yoy_pct"] < 2.5 and y["unemployment_rate_year_end_pct"] < 5),
        ("Very strong S&P 500 years (total return > 25%)",
         lambda y: g(y, "sp500_total_return_pct") is not None and not y.get("partial") and y["sp500_total_return_pct"] > 25),
        ("High 10-year yield (year-end >= 4.5%, 1990 onward)",
         lambda y: not y.get("partial") and (g(y, "us_10y_yield_year_end_pct") or 0) >= 4.5),
    ]
    notes = []
    for name, f in rules:
        yrs = sorted(y["year"] for y in ys if f(y))
        if not yrs:
            continue
        parts, vals = [], []
        for yr in yrs:
            r = nxt(yr)
            if r is None:
                parts.append("%d: n/a" % yr)
            else:
                parts.append("%d: %+.1f%%" % (yr + 1, r))
                vals.append(r)
        if vals:
            summ = "Next-year S&P 500 total return averaged %+.1f%% (%d of %d next years were positive)." % (
                sum(vals) / len(vals), sum(1 for v in vals if v > 0), len(vals))
        else:
            summ = "No complete next year available yet."
        desc = ("Matching years (computed from macro_yearly.json): %s. Next-year returns (year: return): %s. %s "
                "Small sample, history only, not a forecast.") % (", ".join(map(str, yrs)), "; ".join(parts), summ)
        notes.append({"regime": name, "description": desc, "historical_years": yrs})
    return notes


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("lessons_file", nargs="?")
    ap.add_argument("--seed-from-macro", action="store_true")
    ap.add_argument("--data-dir", default=DATA)
    ap.add_argument("--changelog", default=os.path.join(HERE, "brain_changelog.md"))
    a = ap.parse_args(argv)
    if not a.lessons_file and not a.seed_from_macro:
        ap.error("give a lessons file or --seed-from-macro")
    brain = load_brain(os.path.join(a.data_dir, "brain.json"))
    before = json.dumps([brain["lessons"], brain["regime_notes"]], sort_keys=True)
    lines = []
    if a.seed_from_macro:
        notes = seed_notes(os.path.join(a.data_dir, "macro_yearly.json"))
        ad, up = merge_regimes(brain, notes)
        if ad or up:
            lines.append("Seeded regime notes from macro_yearly.json: %d added, %d updated" % (ad, up))
    if a.lessons_file:
        with open(a.lessons_file, encoding="utf-8") as f:
            inp = json.load(f)
        added, skipped = merge_lessons(brain, inp.get("lessons", []))
        for r in added:
            lines.append("Added lesson (%s, %s): %s" % (r["source_year_or_event"], r["confidence"], r["lesson"][:90]))
        for s, why in skipped:
            lines.append("Rejected lesson (%s): %s" % (why, s))
        ra, ru = merge_regimes(brain, inp.get("regime_notes", []))
        if ra or ru:
            lines.append("Regime notes from agent: %d added, %d updated" % (ra, ru))
    after = json.dumps([brain["lessons"], brain["regime_notes"]], sort_keys=True)
    if before != after or not os.path.exists(os.path.join(a.data_dir, "brain.js")):
        save_brain(brain, a.data_dir)
    log(a.changelog, lines)
    print("lessons: %d, regime_notes: %d" % (len(brain["lessons"]), len(brain["regime_notes"])))
    for l in lines:
        print(" -", l)


if __name__ == "__main__":
    main()
