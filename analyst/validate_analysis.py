#!/usr/bin/env python3
"""Market Compass Analyst: check an analysis file before it is saved.

Checks the exact contract the app's Analyst tab reads, plus the honesty rules
in analyst/ANALYST.md. Standard library only.

Usage (Claude runs this, not Per):
  python3 analyst/validate_analysis.py DRAFT.json
  python3 analyst/validate_analysis.py DRAFT.json --save "short changelog note"
      (only if it passes: writes data/analysis.json, an archive copy in
       analyst/history/<YYYY-MM-DD>.json that never overwrites an older one,
       and one line in analyst/CHANGELOG.md)

Options: --facts PATH  --lenses DIR  --today YYYY-MM-DD  --root DIR
Exit code 0 = passed, 1 = problems found (each printed in plain language).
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

TOP_KEYS = ["generated_at", "data_as_of", "headline", "regime_read", "lenses", "agreement",
            "evidence", "what_would_change_this", "disclaimer"]
LENS_KEYS = ["figure", "stance", "reading", "flags", "would_ask", "blind_spots"]
STANCES = ("cautious", "neutral", "constructive")
CONFIDENCE = ("low", "medium", "high")
SOURCES = ("macro_yearly", "live", "signals", "brain", "news", "watchlist")
DISCLAIMER_MUST = ["financial advice", "paraphrased", "not their views"]
TOLERANCE = 0.01  # 1% relative

BANNED = [
    (r"\bbuys?\b", "the word 'buy'"),
    (r"\bsells?\b", "the word 'sell'"),
    (r"\bprice[- ]targets?\b|\btarget prices?\b", "a price target"),
    (r"\bwill reach\b", "'will reach' (a prediction)"),
    (r"\bwill (?:rise|fall|drop|crash|rally|go up|go down|climb|soar|plunge|recover|outperform|underperform)\b",
     "a 'will rise/fall' prediction"),
    (r"\b(?:is|are) going to (?:rise|fall|drop|crash|rally|go up|go down)\b", "a 'going to' prediction"),
    (r"\brecommend(?:s|ed|ation|ations)?\b", "a recommendation"),
    (r"\byou should\b", "'you should' (advice)"),
    (r"\bundervalued\b|\bovervalued\b", "'undervalued/overvalued' (the app has no valuation data)"),
    (r"\bguarantee(?:d|s)?\b", "a guarantee"),
    (r"\bto the moon\b|\bload up\b|\bgo (?:long|short)\b|\bstrong hold\b", "trading slang"),
    (r"\b(?:top|best) (?:picks?|stocks?|tickers?)\b", "a stock ranking"),
    (r"\bI (?:think|believe|recommend|expect)\b|\bwe (?:think|believe|recommend|expect)\b", "a personal opinion voice"),
]
# putting words in a real person's mouth
NAMES = r"(?:Dan Koe|Koe|Ray Dalio|Dalio|Howard Marks|Marks|Nassim Taleb|Taleb|Warren Buffett|Buffett|Charlie Munger|Munger|George Soros|Soros|Peter Lynch|Lynch)"
PERSONA = re.compile(NAMES + r"(?:'s)?\s+(?:view is|thinks|believes|says|said|would say|predicts|expects|"
                     r"is (?:bullish|bearish|worried|optimistic|pessimistic|positioned))\b")

TERM_NUMBERS = [r"S&P\s*500", r"\b(?:1|2|3|5|7|10|20|30)-?(?:y|yr|year)\b",
                r"\b52-?(?:w|wk|week)\b", r"\bQ[1-4]\b", r"\b10y\s*[-–]\s*2y\b", r"\bHUMAN 3\.0\b",
                r"\bCPI-U\b"]
ISO_FULL = re.compile(r"(?<!\d)(\d{4}-\d{2}-\d{2})(?!\d)")
ISO_MONTH = re.compile(r"(?<![\d-])(\d{4}-\d{2})(?![\d-])")
NUM_RE = re.compile(r"(?<![A-Za-z_])[-+−]?(?:\d{1,3}(?:,\d{3})+|\d+)(?:\.\d+)?")
FACT_ID_RE = re.compile(r"\b[a-z][a-z0-9_]*(?:\.[a-z0-9_]+)+")
QUOTE_RE = re.compile(r"[“\"]([^”\"]{1,600})[”\"]")
ABBREV = ["e.g.", "i.e.", "vs.", "U.S.", "etc.", "approx.", "Mr.", "Dr.", "St.", "Jr.", "No."]


# ------------------------------------------------------------ helpers
def is_num(x):
    return isinstance(x, (int, float)) and not isinstance(x, bool) and math.isfinite(x)


def sentence_count(text):
    t = re.sub(r"(?<=\d)\.(?=\d)", "<D>", text)
    for a in ABBREV:
        t = t.replace(a, a.replace(".", "<D>"))
    n = len(re.findall(r"[.!?]+[\"”’)\]]*(?=\s|$)", t))
    tail = re.split(r"[.!?]+[\"”’)\]]*(?=\s|$)", t)[-1].strip()
    return n + (1 if tail else 0)


def fact_numbers_and_dates(facts):
    nums, dates = [], set()

    def walk(v):
        if is_num(v):
            nums.append(float(v))
        elif isinstance(v, list):
            for x in v:
                walk(x)
        elif isinstance(v, str):
            for d in ISO_FULL.findall(v):
                dates.add(d)
            for x in NUM_RE.findall(ISO_FULL.sub(" ", v)):
                try:
                    nums.append(float(x.replace(",", "").replace("−", "-")))
                except ValueError:
                    pass

    for f in facts.get("facts", []):
        walk(f.get("value"))
        walk(f.get("note"))
        a = f.get("as_of")
        if isinstance(a, str):
            for d in ISO_FULL.findall(a):
                dates.add(d)
            for m in ISO_MONTH.findall(a):
                dates.add(m)
            for y in re.findall(r"\b(1[89]\d\d|20\d\d)\b", a):
                nums.append(float(y))
    if facts.get("freshest_market_data_date"):
        dates.add(facts["freshest_market_data_date"])
    return nums, dates


def numbers_in(text):
    """Return (numbers, iso_dates) found in text, after removing term-numbers like 'S&P 500' and '10-year'."""
    dates = ISO_FULL.findall(text) + [m for m in ISO_MONTH.findall(ISO_FULL.sub(" ", text))]
    t = ISO_FULL.sub(" ", text)
    t = ISO_MONTH.sub(" ", t)
    t = FACT_ID_RE.sub(" ", t)  # fact ids like macro.analog.1.cpi_pct are names, not numbers
    for p in TERM_NUMBERS:
        t = re.sub(p, " ", t, flags=re.I)
    out = []
    for x in NUM_RE.findall(t):
        try:
            out.append(float(x.replace(",", "").replace("−", "-")))
        except ValueError:
            pass
    return out, dates


def traced(x, pool):
    """x matches a fact value: exactly for whole-number facts (counts, years), within 1% otherwise.
    Signs are ignored so 'fell 22.1%' can cite -22.1."""
    ax = abs(x)
    for f in pool:
        af = abs(f)
        if float(f).is_integer():
            if ax == af:
                return True
            continue
        if abs(ax - af) <= TOLERANCE * af + 1e-9:
            return True
    return False


def norm_name(s):
    s = s.lower().replace("&", " and ")
    words = [w for w in re.split(r"[^a-z0-9]+", s) if w and w != "and"]
    return "-".join(words)


def lens_names(lens_dir):
    """{normalized name -> file} from analyst/lenses/*.md (files starting with '_' are templates)."""
    names = {}
    for fn in sorted(os.listdir(lens_dir)):
        if not fn.endswith(".md") or fn.startswith("_"):
            continue
        slug = fn[:-3]
        names[norm_name(slug)] = fn
        try:
            with open(os.path.join(lens_dir, fn), encoding="utf-8") as f:
                first = f.readline()
        except OSError:
            continue
        m = re.match(r"#\s*Lens:\s*(.+)", first)
        if m:
            title = re.sub(r"\(.*?\)", "", m.group(1)).strip()
            names[norm_name(title)] = fn
    return names


def all_strings(obj, path="$"):
    if isinstance(obj, str):
        yield path, obj
    elif isinstance(obj, list):
        for i, x in enumerate(obj):
            yield from all_strings(x, "%s[%d]" % (path, i))
    elif isinstance(obj, dict):
        for k, v in obj.items():
            yield from all_strings(v, "%s.%s" % (path, k))


# ------------------------------------------------------------ validate
def validate(an, facts, lens_dir, today):
    P = []  # problems

    def bad(msg):
        P.append(msg)

    if not isinstance(an, dict):
        return ["The file is not a JSON object."]
    for k in TOP_KEYS:
        if k not in an:
            bad("Missing required part '%s'." % k)
    for k in an:
        if k not in TOP_KEYS:
            bad("Unknown top-level part '%s' (the app's contract has no extra fields)." % k)

    # dates
    ga = an.get("generated_at")
    gdate = None
    try:
        gdate = dt.datetime.fromisoformat(str(ga).replace("Z", "+00:00")).date()
    except ValueError:
        bad("generated_at must be an ISO date-time like 2026-12-17T08:00:00Z (got %r)." % ga)
    das = an.get("data_as_of")
    ddate = None
    if not (isinstance(das, str) and re.fullmatch(r"\d{4}-\d{2}-\d{2}", das)):
        bad("data_as_of must be a date like 2026-12-16 (got %r)." % das)
    else:
        try:
            ddate = dt.date.fromisoformat(das)
        except ValueError:
            bad("data_as_of is not a real date (%r)." % das)
    if ddate:
        if ddate > today:
            bad("data_as_of (%s) is in the future (today is %s)." % (das, today))
        if gdate and ddate > gdate:
            bad("data_as_of (%s) is later than generated_at (%s)." % (das, gdate))
        fr = facts.get("freshest_market_data_date")
        if fr and das != fr:
            bad("data_as_of must equal the freshest input date in facts.json (%s), got %s." % (fr, das))

    for k in ("headline", "disclaimer"):
        if k in an and not (isinstance(an[k], str) and an[k].strip()):
            bad("'%s' must be non-empty text." % k)
    disc = an.get("disclaimer") if isinstance(an.get("disclaimer"), str) else ""
    for s in DISCLAIMER_MUST:
        if s not in disc.lower():
            bad("The disclaimer must say '%s'." % s)

    inputs = {i.get("source"): i for i in facts.get("inputs", []) if isinstance(i, dict)}
    missing_inputs = [s for s in SOURCES if not (inputs.get(s, {}).get("present"))]

    rr = an.get("regime_read")
    if "regime_read" in an:
        if not isinstance(rr, dict):
            bad("regime_read must be an object with 'summary' and 'confidence'.")
        else:
            if not (isinstance(rr.get("summary"), str) and rr["summary"].strip()):
                bad("regime_read.summary must be non-empty text.")
            if rr.get("confidence") not in CONFIDENCE:
                bad("regime_read.confidence must be one of low, medium, high (got %r)." % rr.get("confidence"))
            elif rr["confidence"] == "high" and missing_inputs:
                bad("Confidence cannot be 'high' while inputs are missing (%s)." % ", ".join(missing_inputs))
            for k in rr:
                if k not in ("summary", "confidence"):
                    bad("Unknown field regime_read.%s." % k)

    # lenses
    names = lens_names(lens_dir)
    lenses = an.get("lenses")
    seen_files, stances = [], []
    if "lenses" in an:
        if not isinstance(lenses, list) or not lenses:
            bad("lenses must be a non-empty list.")
            lenses = []
        for i, L in enumerate(lenses):
            where = "Lens %d" % (i + 1)
            if not isinstance(L, dict):
                bad(where + " is not an object.")
                continue
            fig = L.get("figure")
            where = "Lens '%s'" % fig
            for k in LENS_KEYS:
                if k not in L:
                    bad("%s is missing '%s'." % (where, k))
            for k in L:
                if k not in LENS_KEYS:
                    bad("%s has an unknown field '%s'." % (where, k))
            fn = names.get(norm_name(str(fig or "")))
            if not fn:
                bad("%s does not match any lens file in analyst/lenses/ (known: %s)." %
                    (where, ", ".join(sorted(set(f[:-3] for f in names.values())))))
            elif fn in seen_files:
                bad("%s appears twice." % where)
            else:
                seen_files.append(fn)
            st = L.get("stance")
            if st not in STANCES:
                bad("%s: stance must be cautious, neutral or constructive (got %r)." % (where, st))
            else:
                stances.append(st)
            rd = L.get("reading")
            if not (isinstance(rd, str) and rd.strip()):
                bad("%s: reading must be non-empty text." % where)
            else:
                n = sentence_count(rd)
                if n > 5:
                    bad("%s: reading has %d sentences; the maximum is 5." % (where, n))
                elif n < 3:
                    bad("%s: reading has %d sentences; write 3 to 5." % (where, n))
                if fn == "dan-koe.md" and "extrapolat" not in rd.lower():
                    bad("%s: the Dan Koe reading must say it is an extrapolation (he is not an investor)." % where)
            fl = L.get("flags")
            if not isinstance(fl, list) or not fl:
                bad("%s: flags must be a non-empty list." % where)
            else:
                for j, f in enumerate(fl):
                    if not (isinstance(f, dict) and set(f) == {"indicator", "value", "why"}):
                        bad("%s: flag %d must have exactly indicator, value, why." % (where, j + 1))
                    elif not (isinstance(f["value"], (str, int, float)) and not isinstance(f["value"], bool)):
                        bad("%s: flag %d value must be text or a number." % (where, j + 1))
            wa = L.get("would_ask")
            if not (isinstance(wa, list) and 1 <= len(wa) <= 5 and all(isinstance(q, str) and q.strip() for q in wa)):
                bad("%s: would_ask must be a list of 1 to 5 questions." % where)
            bs = L.get("blind_spots")
            if not ((isinstance(bs, str) and bs.strip()) or
                    (isinstance(bs, list) and bs and all(isinstance(x, str) for x in bs))):
                bad("%s: blind_spots must be non-empty text." % where)
        unused = sorted(set(names.values()) - set(seen_files))
        if unused:
            bad("These lens files have no lens in the analysis: %s." % ", ".join(unused))

    # agreement
    ag = an.get("agreement")
    if "agreement" in an:
        if not (isinstance(ag, dict) and isinstance(ag.get("agree"), list) and isinstance(ag.get("disagree"), list)):
            bad("agreement must have 'agree' and 'disagree' lists.")
        else:
            for k in ag:
                if k not in ("agree", "disagree"):
                    bad("Unknown field agreement.%s." % k)
            if not all(isinstance(x, str) for x in ag["agree"] + ag["disagree"]):
                bad("agreement lists must hold text only.")
            if len(set(stances)) > 1 and not ag["disagree"]:
                bad("The lenses have different stances, so agreement.disagree must say where they disagree.")

    # evidence
    ev = an.get("evidence")
    if "evidence" in an:
        if not isinstance(ev, list) or not ev:
            bad("evidence must be a non-empty list.")
            ev = []
        cited = set()
        for j, e in enumerate(ev):
            if not (isinstance(e, dict) and set(e) == {"claim", "source", "detail"}):
                bad("Evidence %d must have exactly claim, source, detail." % (j + 1))
                continue
            if e["source"] not in SOURCES:
                bad("Evidence %d: source %r is not allowed (use %s)." % (j + 1, e["source"], ", ".join(SOURCES)))
                continue
            cited.add(e["source"])
            if not all(isinstance(e[k], str) and e[k].strip() for k in ("claim", "detail")):
                bad("Evidence %d: claim and detail must be non-empty text." % (j + 1))
                continue
            says_missing = re.search(r"\b(missing|not available|absent|no file)\b", e["detail"].lower())
            if e["source"] in missing_inputs and not says_missing:
                bad("Evidence %d cites '%s', but that input is missing in facts.json; say it is missing instead." %
                    (j + 1, e["source"]))
        for s in missing_inputs:
            if s not in cited:
                bad("Input '%s' is missing; add an evidence item with source '%s' that says it is missing." % (s, s))

    wc = an.get("what_would_change_this")
    if "what_would_change_this" in an and not (isinstance(wc, list) and wc and all(isinstance(x, str) and x.strip() for x in wc)):
        bad("what_would_change_this must be a non-empty list of text.")

    # numbers must trace to facts.json
    pool, fdates = fact_numbers_and_dates(facts)

    def check_numbers(text, where, strict):
        nums, dates = numbers_in(text)
        for d in dates:
            if d not in fdates:
                bad("%s mentions the date %s, which is not in facts.json." % (where, d))
        for x in nums:
            if traced(x, pool):
                continue
            if not strict and float(x).is_integer() and 0 <= abs(x) <= 10:
                continue  # small counting words in narrative text ("two lenses")
            bad("%s uses the number %g, which is not in facts.json (1%% tolerance). Only numbers from the data may be used." %
                (where, x))

    for L in (lenses or []):
        if not isinstance(L, dict):
            continue
        for j, f in enumerate(L.get("flags") or []):
            if isinstance(f, dict):
                v = f.get("value")
                if is_num(v):
                    if not traced(float(v), pool):
                        bad("Lens '%s' flag %d value %g is not in facts.json." % (L.get("figure"), j + 1, v))
                elif isinstance(v, str):
                    check_numbers(v, "Lens '%s' flag %d value" % (L.get("figure"), j + 1), True)
                if isinstance(f.get("why"), str):
                    check_numbers(f["why"], "Lens '%s' flag %d why" % (L.get("figure"), j + 1), False)
        if isinstance(L.get("reading"), str):
            check_numbers(L["reading"], "Lens '%s' reading" % L.get("figure"), False)
    for j, e in enumerate(ev or []):
        if isinstance(e, dict):
            if isinstance(e.get("detail"), str):
                check_numbers(e["detail"], "Evidence %d detail" % (j + 1), True)
            if isinstance(e.get("claim"), str):
                check_numbers(e["claim"], "Evidence %d claim" % (j + 1), False)
    if isinstance(an.get("headline"), str):
        check_numbers(an["headline"], "Headline", False)
    if isinstance(rr, dict) and isinstance(rr.get("summary"), str):
        check_numbers(rr["summary"], "regime_read.summary", False)
    if isinstance(ag, dict):
        for k in ("agree", "disagree"):
            for j, s in enumerate(ag.get(k) or []):
                if isinstance(s, str):
                    check_numbers(s, "agreement.%s %d" % (k, j + 1), False)

    # banned language, persona, quotes (everything except the disclaimer)
    for path, s in all_strings({k: v for k, v in an.items() if k != "disclaimer"}):
        for pat, what in BANNED:
            m = re.search(pat, s, flags=re.I)
            if m:
                bad("%s contains %s: '%s'. Rephrase without advice or predictions." % (path, what, m.group(0)))
        m = PERSONA.search(s)
        if m:
            bad("%s puts words in a real person's mouth ('%s'). Write 'this framework would ask...' instead." %
                (path, m.group(0)))
        for q in QUOTE_RE.findall(s):
            if len(q.split()) >= 15:
                bad("%s has a quote of %d words; quotes must be under 15 words." % (path, len(q.split())))
    for q in QUOTE_RE.findall(disc):
        if len(q.split()) >= 15:
            bad("The disclaimer has a quote of %d words; quotes must be under 15 words." % len(q.split()))
    return P


# ------------------------------------------------------------ save
def save(an, root, note):
    data_path = os.path.join(root, "data", "analysis.json")
    hist_dir = os.path.join(root, "analyst", "history")
    os.makedirs(hist_dir, exist_ok=True)
    day = str(an["generated_at"])[:10]
    hp = os.path.join(hist_dir, day + ".json")
    n = 2
    while os.path.exists(hp):  # never overwrite an archived analysis
        hp = os.path.join(hist_dir, "%s-%d.json" % (day, n))
        n += 1
    text = json.dumps(an, indent=1, ensure_ascii=False) + "\n"
    with open(hp, "x", encoding="utf-8") as f:
        f.write(text)
    tmp = data_path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        f.write(text)
    os.replace(tmp, data_path)
    stances = ", ".join("%s=%s" % (L["figure"], L["stance"]) for L in an["lenses"])
    line = "- %s | data as of %s | confidence %s | %s | archived %s | %s\n" % (
        an["generated_at"], an["data_as_of"], an["regime_read"]["confidence"], stances,
        os.path.relpath(hp, root), (note or an["headline"]).replace("\n", " "))
    with open(os.path.join(root, "analyst", "CHANGELOG.md"), "a", encoding="utf-8") as f:
        f.write(line)
    return data_path, hp


def main(argv=None):
    ap = argparse.ArgumentParser(description="Validate an Analyst analysis file")
    ap.add_argument("path")
    ap.add_argument("--facts", default=os.path.join(HERE, "facts.json"))
    ap.add_argument("--lenses", default=os.path.join(HERE, "lenses"))
    ap.add_argument("--today", help="override today's date (YYYY-MM-DD), for tests")
    ap.add_argument("--root", default=ROOT, help="repo root used by --save")
    ap.add_argument("--save", nargs="?", const="", default=None,
                    help="if valid: write data/analysis.json + analyst/history copy + CHANGELOG line")
    a = ap.parse_args(argv)
    today = dt.date.fromisoformat(a.today) if a.today else dt.datetime.now(dt.timezone.utc).date()
    try:
        with open(a.path, encoding="utf-8") as f:
            an = json.load(f)
    except (OSError, ValueError) as e:
        print("NOT VALID: could not read %s as JSON (%s)." % (a.path, e))
        return 1
    try:
        with open(a.facts, encoding="utf-8") as f:
            facts = json.load(f)
    except (OSError, ValueError) as e:
        print("NOT VALID: could not read the facts file %s (%s). Run analyst/facts.py first." % (a.facts, e))
        return 1
    problems = validate(an, facts, a.lenses, today)
    if problems:
        print("NOT VALID: %d problem(s) in %s" % (len(problems), a.path))
        for i, p in enumerate(problems, 1):
            print("  %d. %s" % (i, p))
        return 1
    print("VALID: %s passes every check (%d lenses, %d evidence items)." % (a.path, len(an["lenses"]), len(an["evidence"])))
    if a.save is not None:
        dp, hp = save(an, a.root, a.save)
        print("Saved %s and archived %s; CHANGELOG line added." % (dp, hp))
    return 0


if __name__ == "__main__":
    sys.exit(main())
