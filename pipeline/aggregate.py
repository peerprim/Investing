#!/usr/bin/env python3
"""Turn extraction files into data/signals.js (window.SIGNALS = {...}).
stdlib only. Usage:
  python3 aggregate.py            -> reads pipeline/inbox/, writes data/signals.js
  python3 aggregate.py --demo     -> reads pipeline/demo_fixtures/, writes a TEMP file (never data/)
Options: --min-channels N (default 2), --out PATH
"""
import argparse, glob, json, os, sys, tempfile
from collections import Counter, defaultdict
from datetime import datetime, timezone

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
CROWDED_SHARE = 0.6
MAX_QUOTE_WORDS = 24


def load_json(path, default=None):
    try:
        with open(path, encoding="utf-8") as f:
            return json.load(f)
    except (OSError, ValueError):
        return default


def short_quote(text):
    words = str(text).split()
    return " ".join(words[:MAX_QUOTE_WORDS]) + (" ..." if len(words) > MAX_QUOTE_WORDS else "")


def norm_theme(t):
    return " ".join(str(t).lower().split())


def build(ext_dir, chk_dir, channels_path, hit_path, min_channels=2):
    chan_cfg = (load_json(channels_path, {}) or {}).get("channels", [])
    enabled = [c for c in chan_cfg if c.get("enabled", True)]
    names = {c["name"] for c in enabled}
    hits = (load_json(hit_path, {}) or {}) if hit_path else {}

    exts = []
    for p in sorted(glob.glob(os.path.join(ext_dir, "*.json"))):
        e = load_json(p)
        if isinstance(e, dict) and "video" in e:
            exts.append(e)
    checks = {}
    for p in glob.glob(os.path.join(chk_dir, "*.json")):
        c = load_json(p)
        if isinstance(c, dict) and c.get("video_id"):
            checks[c["video_id"]] = {norm_theme(x.get("theme", "")): x.get("status") for x in c.get("claims", [])}

    # channels
    vcount = Counter(e["video"]["channel"] for e in exts)
    channels = []
    for c in enabled:
        h = hits.get(c["name"], {})
        channels.append({"name": c["name"], "url": c["url"], "videos_analyzed": vcount.get(c["name"], 0),
                         "hit_rate": h.get("hit_rate") if isinstance(h, dict) else None})

    # themes: distinct channels, not mentions
    votes = defaultdict(lambda: defaultdict(list))  # theme -> channel -> [(direction, quote_entry, date)]
    for e in exts:
        v = e["video"]
        st = checks.get(v["id"], {})
        for t in e.get("macro_themes", []):
            key = norm_theme(t["theme"])
            status = st.get(key)
            if status == "contradicted":
                continue
            if not (t.get("verifiable_claim") or status == "verified"):
                continue  # discount claims with no checkable number/date
            q = t.get("quote", {})
            votes[key][v["channel"]].append((t["direction"], {
                "channel": v["channel"], "video_title": v["title"], "url": v["url"],
                "timestamp": q.get("timestamp", ""), "quote": short_quote(q.get("text", ""))}, v["published"]))
    total = len(names) or len(enabled) or 1
    themes = []
    for key, bych in votes.items():
        chdir = {}
        for ch, lst in bych.items():
            chdir[ch] = Counter(d for d, _, _ in lst).most_common(1)[0][0]
        counts = Counter(chdir.values())
        ranked = counts.most_common()
        top_dir, top_n = ranked[0]
        tie = len(ranked) > 1 and ranked[1][1] == top_n
        direction = "mixed" if tie else top_dir
        if top_n < min_channels:
            continue
        quotes, last = [], ""
        for ch, lst in bych.items():
            if tie or chdir[ch] == top_dir:
                for d, qe, date in lst:
                    if tie or d == top_dir:
                        quotes.append(qe)
            last = max([last] + [date for _, _, date in lst])
        themes.append({"theme": key, "direction": direction, "channels_agreeing": top_n, "channels_total": total,
                       "crowded": (direction == "bullish" and top_n / total >= CROWDED_SHARE),
                       "last_seen": last, "quotes": quotes})
    themes.sort(key=lambda t: (-t["channels_agreeing"], t["theme"]))

    # tickers
    tk = {}
    for e in exts:
        v = e["video"]
        for m in e.get("mentions", []):
            sym = str(m["ticker"]).upper()
            r = tk.setdefault(sym, {"ticker": sym, "mentions": 0, "bullish": 0, "bearish": 0, "channels": set(),
                                    "hz": Counter(), "stated_targets": [], "last_seen": ""})
            r["mentions"] += 1
            if m["direction"] == "bullish": r["bullish"] += 1
            if m["direction"] == "bearish": r["bearish"] += 1
            r["channels"].add(v["channel"])
            r["hz"][m.get("horizon", "unspecified")] += 1
            if m.get("target") is not None or m.get("entry") is not None:
                r["stated_targets"].append({"channel": v["channel"], "target": m.get("target"),
                                            "entry": m.get("entry"), "stop": m.get("stop"), "url": v["url"]})
            r["last_seen"] = max(r["last_seen"], v["published"])
    tickers = []
    for r in tk.values():
        tickers.append({"ticker": r["ticker"], "mentions": r["mentions"], "bullish": r["bullish"], "bearish": r["bearish"],
                        "channels": sorted(r["channels"]), "horizon": r["hz"].most_common(1)[0][0],
                        "stated_targets": r["stated_targets"], "last_seen": r["last_seen"]})
    tickers.sort(key=lambda t: (-len(t["channels"]), -t["mentions"], t["ticker"]))

    videos = [{"id": e["video"]["id"], "channel": e["video"]["channel"], "title": e["video"]["title"],
               "url": e["video"]["url"], "published": e["video"]["published"],
               "summary": " ".join(e.get("summary", [])), "clickbait_score": e.get("clickbait_score")}
              for e in exts]
    videos.sort(key=lambda v: v["published"], reverse=True)

    return {"generated_at": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
            "channels": channels, "themes": themes, "tickers": tickers, "videos": videos}


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--demo", action="store_true", help="use fake fixtures, write to a temp file")
    ap.add_argument("--min-channels", type=int, default=2)
    ap.add_argument("--out")
    a = ap.parse_args(argv)
    if a.demo:
        base = os.path.join(HERE, "demo_fixtures")
        out = a.out or os.path.join(tempfile.mkdtemp(prefix="mc_demo_"), "signals.demo.js")
        hit = None
    else:
        base = os.path.join(HERE, "inbox")
        out = a.out or os.path.join(ROOT, "data", "signals.js")
        hit = os.path.join(HERE, "hit_rates.json")
    chp = os.path.join(base, "channels.json") if a.demo else os.path.join(HERE, "channels.json")
    sig = build(os.path.join(base, "extractions"), os.path.join(base, "checks"), chp, hit, a.min_channels)
    if a.demo and os.path.abspath(out).startswith(os.path.join(ROOT, "data") + os.sep):
        sys.exit("Refusing: --demo must not write inside data/")
    os.makedirs(os.path.dirname(os.path.abspath(out)), exist_ok=True)
    with open(out, "w", encoding="utf-8") as f:
        f.write("window.SIGNALS = " + json.dumps(sig, indent=1, ensure_ascii=False) + ";\n")
    print("wrote", out)
    return out


if __name__ == "__main__":
    main()
