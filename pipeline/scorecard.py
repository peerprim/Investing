#!/usr/bin/env python3
"""Hit-rate scorecard (stub). stdlib only.
Checks each creator call against a prices CSV (date,ticker,close) N days after the video date.
  python3 scorecard.py prices.csv --days 90        -> writes pipeline/hit_rates.json
Rules (bullish; bearish is mirrored):
  - start price = stated entry, else first close on/after the video date
  - with a target: HIT if a close within N days reaches the target before touching the stop; MISS if the stop is touched first or the window ends without the target
  - without a target: HIT if the close at day N is above the start price
  - unmeasurable (no prices covering the whole window) calls are not counted
Neutral calls are skipped.
"""
import argparse, csv, glob, json, os
from datetime import date, timedelta

HERE = os.path.dirname(os.path.abspath(__file__))


def d(s):
    return date.fromisoformat(str(s)[:10])


def load_prices(path):
    px = {}
    with open(path, newline="", encoding="utf-8") as f:
        for r in csv.DictReader(f):
            px.setdefault(r["ticker"].upper(), []).append((d(r["date"]), float(r["close"])))
    for v in px.values():
        v.sort()
    return px


def judge(m, published, series, days):
    """Returns 'hit' | 'miss' | None (unmeasurable)."""
    if m.get("direction") not in ("bullish", "bearish") or not series:
        return None
    start_day = d(published)
    end_day = start_day + timedelta(days=days)
    if series[-1][0] < end_day or series[0][0] > start_day + timedelta(days=5):
        return None
    window = [(dt, c) for dt, c in series if start_day <= dt <= end_day]
    if not window:
        return None
    up = m["direction"] == "bullish"
    start = m.get("entry") if m.get("entry") is not None else window[0][1]
    target, stop = m.get("target"), m.get("stop")
    if target is None:
        last = next(c for dt, c in series if dt >= end_day)
        return "hit" if (last > start if up else last < start) else "miss"
    for _, c in window:
        if stop is not None and ((c <= stop) if up else (c >= stop)):
            return "miss"
        if (c >= target) if up else (c <= target):
            return "hit"
    return "miss"


def score(ext_dir, prices, days):
    tally = {}
    for p in sorted(glob.glob(os.path.join(ext_dir, "*.json"))):
        with open(p, encoding="utf-8") as f:
            e = json.load(f)
        v = e["video"]
        for m in e.get("mentions", []):
            res = judge(m, v["published"], prices.get(str(m["ticker"]).upper(), []), days)
            if res is None:
                continue
            t = tally.setdefault(v["channel"], {"hits": 0, "misses": 0})
            t["hits" if res == "hit" else "misses"] += 1
    out = {}
    for ch, t in tally.items():
        n = t["hits"] + t["misses"]
        out[ch] = {"hit_rate": round(t["hits"] / n, 3) if n else None, "hits": t["hits"], "misses": t["misses"], "days": days}
    return out


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("prices_csv")
    ap.add_argument("--days", type=int, default=90)
    ap.add_argument("--extractions", default=os.path.join(HERE, "inbox", "extractions"))
    ap.add_argument("--out", default=os.path.join(HERE, "hit_rates.json"))
    a = ap.parse_args(argv)
    res = score(a.extractions, load_prices(a.prices_csv), a.days)
    with open(a.out, "w", encoding="utf-8") as f:
        json.dump(res, f, indent=1)
    print("wrote", a.out, res)


if __name__ == "__main__":
    main()
