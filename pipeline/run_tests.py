#!/usr/bin/env python3
"""Runs every pipeline check and prints PASS/FAIL. stdlib only."""
import json, os, subprocess, sys, unittest

HERE = os.path.dirname(os.path.abspath(__file__))
DATA = os.path.join(os.path.dirname(HERE), "data")
sys.path.insert(0, HERE)
results = []


def check(name, fn):
    try:
        fn()
        results.append((name, True, ""))
    except Exception as e:  # noqa
        results.append((name, False, "%s: %s" % (type(e).__name__, e)))


def run(*args):
    return subprocess.run([sys.executable, os.path.join(HERE, *args[:1])] + list(args[1:]), capture_output=True, text=True, check=True).stdout


def load_js(path, var):
    s = open(path, encoding="utf-8").read()
    assert s.startswith("window.%s = " % var), "wrong prefix"
    return json.loads(s[len("window.%s = " % var):].rstrip().rstrip(";"))


def macro():
    return {y["year"]: y for y in json.load(open(os.path.join(DATA, "macro_yearly.json")))["years"]}


sig_before = os.path.getmtime(os.path.join(DATA, "signals.js")) if os.path.exists(os.path.join(DATA, "signals.js")) else None
state = {}


def t_demo():
    out = run("aggregate.py", "--demo").split("wrote")[1].strip()
    state["out"] = out
    assert os.path.exists(out) and not out.startswith(DATA), "demo output must be outside data/"
    s = load_js(out, "SIGNALS")
    assert list(s.keys()) == ["generated_at", "channels", "themes", "tickers", "videos"], list(s.keys())
    assert set(s["themes"][0]) == {"theme", "direction", "channels_agreeing", "channels_total", "crowded", "last_seen", "quotes"}
    assert set(s["tickers"][0]) == {"ticker", "mentions", "bullish", "bearish", "channels", "horizon", "stated_targets", "last_seen"}
    assert set(s["videos"][0]) == {"id", "channel", "title", "url", "published", "summary", "clickbait_score"}
    assert set(s["channels"][0]) == {"name", "url", "videos_analyzed", "hit_rate"}
    state["sig"] = s


def t_distinct():
    s = state["sig"]
    d1 = [t for t in s["tickers"] if t["ticker"] == "DEMO1"][0]
    assert d1["mentions"] == 3 and len(d1["channels"]) == 3
    th = {t["theme"]: t for t in s["themes"]}
    # demo ai boom: channel A said it in 2 videos, still counts as one channel; B unverifiable -> discounted
    assert th["demo ai boom"]["channels_agreeing"] == 2, th["demo ai boom"]
    # demo rate cuts: C is flagged unverifiable by the checker and has no number -> discounted
    assert th["demo rate cuts"]["channels_agreeing"] == 2
    assert "demo recession risk" not in th, "contradicted claim must not count"
    assert all(t["crowded"] for t in th.values()), "2 of 3 bullish channels = 67% >= 60%"
    assert all(all(len(q["quote"].split()) < 25 for q in t["quotes"]) for t in s["themes"])


def t_no_leak():
    p = os.path.join(DATA, "signals.js")
    after = os.path.getmtime(p) if os.path.exists(p) else None
    assert before_ok(after), "data/signals.js was touched by --demo"
    for f in ("signals.js", "brain.js", "brain.json"):
        fp = os.path.join(DATA, f)
        if os.path.exists(fp):
            assert "DEMO" not in open(fp, encoding="utf-8").read(), "demo text found in " + f


def before_ok(after):
    return after == sig_before


def t_seed():
    out = run("brain_update.py", "--seed-from-macro")
    b = load_js(os.path.join(DATA, "brain.js"), "BRAIN")
    assert set(b) == {"updated_at", "lessons", "regime_notes"}
    assert 6 <= len(b["regime_notes"]) <= 10, len(b["regime_notes"])
    assert json.load(open(os.path.join(DATA, "brain.json"))) == b
    state["brain"] = b


def t_seed_numbers():
    m = macro()
    notes = {n["regime"]: n for n in state["brain"]["regime_notes"]}
    # independent re-derivation, separate from brain_update.py
    cpi_y = [y for y in m if m[y]["us_cpi_inflation_yoy_pct"] > 5 and m[y]["us_10y_yield_year_end_pct"] > 7]
    assert notes["High inflation and high yields (CPI > 5% and 10y > 7%)"]["historical_years"] == cpi_y == [1990]
    rec = [y for y in m if m[y]["recession_flag"]]
    n = notes["Recession years (recession_flag = true)"]
    assert n["historical_years"] == rec
    nxt = [m[y + 1]["sp500_total_return_pct"] for y in rec if y + 1 in m and not m[y + 1]["partial"]]
    assert "%+.1f%%" % (sum(nxt) / len(nxt)) in n["description"], n["description"]
    zr = [y for y in m if m[y]["fed_funds_rate_year_end_pct"] < 0.5]
    assert notes["Zero-rate years (Fed funds year-end < 0.5%)"]["historical_years"] == zr


def t_idempotent():
    before = open(os.path.join(DATA, "brain.json")).read()
    run("brain_update.py", "--seed-from-macro")
    assert open(os.path.join(DATA, "brain.json")).read() == before, "seed changed brain on 2nd run"


def t_lessons():
    import tempfile, shutil
    tmp = tempfile.mkdtemp()
    shutil.copy(os.path.join(DATA, "macro_yearly.json"), tmp)
    lf = os.path.join(tmp, "l.json")
    good = {"lesson": "FAKE test lesson", "evidence": "fake", "source_year_or_event": "1999", "confidence": "low"}
    json.dump({"lessons": [good, good, {"lesson": "no evidence", "confidence": "low"}]}, open(lf, "w"))
    cl = os.path.join(tmp, "cl.md")
    subprocess.run([sys.executable, os.path.join(HERE, "brain_update.py"), lf, "--data-dir", tmp, "--changelog", cl], check=True, capture_output=True)
    b = json.load(open(os.path.join(tmp, "brain.json")))
    assert len(b["lessons"]) == 1, "dedupe / evidence rule failed"
    assert "Rejected" in open(cl).read()


def t_score():
    s = unittest.TestLoader().loadTestsFromName("test_scorecard")
    r = unittest.TextTestRunner(stream=open(os.devnull, "w")).run(s)
    assert r.wasSuccessful()


def t_schema():
    for p in ("extraction.schema.json", "channels.json"):
        json.load(open(os.path.join(HERE, p)))
    ch = json.load(open(os.path.join(HERE, "channels.json")))["channels"]
    assert len(ch) == 9 and all("enabled" in c for c in ch)


for name, fn in [("aggregate --demo writes exact SIGNALS shape to temp path", t_demo),
                 ("themes count distinct channels; contradicted/unverifiable discounted; crowded flag", t_distinct),
                 ("brain_update --seed-from-macro writes brain.js/json", t_seed),
                 ("seeded numbers match independent recomputation", t_seed_numbers),
                 ("seeding twice changes nothing (dedupe)", t_idempotent),
                 ("lesson merge: dedupe and evidence rule, changelog", t_lessons),
                 ("no demo data leaked into data/", t_no_leak),
                 ("scorecard unit test", t_score),
                 ("channels.json / schema parse", t_schema)]:
    check(name, fn)

for n, ok, msg in results:
    print("%s  %s%s" % ("PASS" if ok else "FAIL", n, ("  -> " + msg) if msg else ""))
sys.exit(0 if all(r[1] for r in results) else 1)
