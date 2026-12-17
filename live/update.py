#!/usr/bin/env python3
"""Market Compass live + archive data engine (Python 3 standard library only).

Reads (never writes): data/macro_yearly.json, data/mentioned_tickers.json,
                      live/news_sources.json, live/tickers_manual.json
Writes (atomically, only when content really changed):
  data/live.json, data/news.json, data/watchlist.json,
  data/archive/<YYYY-MM-DD>.json, data/archive/index.json,
  data/archive/kpi_history.csv (append-only), data/yearly_proposed.json

All network access goes through ONE swappable function: fetch(url) -> text.
Tests (and --fixtures mode) inject a fake one. No API keys are needed.

Usage:
  python live/update.py                    # real run, writes into the repo
  python live/update.py --fixtures         # offline run on hand-written fixtures,
                                           # writes into a temp dir (printed)
  python live/update.py --fixtures --out D # ... into directory D
"""
import argparse
import csv
import datetime as dt
import email.utils
import hashlib
import html
import io
import json
import os
import re
import sys
import tempfile
import time
import urllib.error
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
UA = "MarketCompass-DataBot/1.0 (open-source static app; stdlib urllib)"
FRED_URL = "https://fred.stlouisfed.org/graph/fredgraph.csv?id={}"
YAHOO_URL = "https://query1.finance.yahoo.com/v8/finance/chart/{sym}?range={rng}&interval={iv}"
STOOQ_URL = "https://stooq.com/q/d/l/?s={sym}.us&i=d"
FRED_IDS = ["SP500", "DGS10", "FEDFUNDS", "UNRATE", "CPIAUCNS", "VIXCLS", "T10Y2Y"]
SERIES_KEEP = 260
NEWS_MAX = 150
NEWS_TOP = 30
MAX_TICKERS = 150
PROPOSED_STATUS = "proposed, not verified, review before merging"
IGNORED_FOR_CHANGE = ("updated_at", "as_of", "run_id", "generated")
TICKER_RE = re.compile(r"^[A-Z0-9][A-Z0-9.\-]{0,14}$")
# Yahoo exchange suffixes (SYMBOL.XX). A dot followed by one of these is an
# exchange, NOT a share class, so it must be kept as-is for Yahoo.
EXCHANGE_SUFFIXES = {"CO", "ST", "OL", "HE", "IC", "L", "DE", "F", "PA", "AS", "MI", "MC", "SW", "TO", "V", "AX", "HK", "T"}
# ucits = European-domiciled (UCITS) ETFs a Danish retail investor can normally buy;
# US-domiciled ETFs (SPY, QQQ ...) are blocked by EU PRIIPs/KID rules. Must carry an exchange suffix.
GROUPS = ("us", "etf", "nordic", "ucits")


# ---------------------------------------------------------------- network
def http_fetch(url, timeout=30, retries=3, sleep=time.sleep):
    """The one real network function. 30s timeout, 3 tries, growing backoff."""
    last = None
    for attempt in range(retries):
        try:
            req = urllib.request.Request(url, headers={"User-Agent": UA, "Accept": "*/*"})
            with urllib.request.urlopen(req, timeout=timeout) as r:
                raw = r.read()
                charset = r.headers.get_content_charset() or "utf-8"
            return raw.decode(charset, "replace")
        except urllib.error.HTTPError as e:
            last = e
            if e.code in (400, 401, 403, 404, 410):
                break  # retrying will not help
        except Exception as e:  # timeouts, DNS, resets
            last = e
        if attempt < retries - 1:
            sleep(2 * (attempt + 1))
    raise last


def polite(fetch, pause=0.3):
    def wrapped(url):
        time.sleep(pause)
        return fetch(url)
    return wrapped


def fixture_fetch_factory(fixdir):
    """fetch(url) that serves files from fixdir using fixdir/index.json:
    [{"match": "substring of url", "file": "x.csv"} | {"match":..., "error": "msg"}]"""
    with open(os.path.join(fixdir, "index.json"), encoding="utf-8") as f:
        rules = json.load(f)

    def fetch(url):
        for r in rules:
            if r["match"] in url:
                if "error" in r:
                    raise IOError(r["error"])
                with open(os.path.join(fixdir, r["file"]), encoding="utf-8") as g:
                    return g.read()
        raise IOError("no fixture for " + url)
    return fetch


# ---------------------------------------------------------------- helpers
def utc_iso(d):
    return d.astimezone(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def load_json(path, default=None):
    try:
        with open(path, encoding="utf-8") as f:
            return json.load(f)
    except (OSError, ValueError):
        return default


def _strip(obj):
    if isinstance(obj, dict):
        return {k: _strip(v) for k, v in obj.items() if k not in IGNORED_FOR_CHANGE}
    if isinstance(obj, list):
        return [_strip(v) for v in obj]
    return obj


def write_atomic(path, text):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=os.path.dirname(path), prefix=".tmp_")
    try:
        with os.fdopen(fd, "w", encoding="utf-8", newline="\n") as f:
            f.write(text)
        os.replace(tmp, path)
    except BaseException:
        if os.path.exists(tmp):
            os.unlink(tmp)
        raise


def write_json_if_changed(path, obj):
    """Write obj unless the file already holds the same content (ignoring
    updated_at / as_of / run_id / generated). Returns True if written."""
    old = load_json(path)
    if old is not None and _strip(old) == _strip(obj):
        return False
    write_atomic(path, json.dumps(obj, indent=1, ensure_ascii=False) + "\n")
    return True


def pdate(s):
    return dt.date.fromisoformat(s[:10])


def short_err(e):
    return (type(e).__name__ + ": " + str(e)).replace("\n", " ")[:200]


# ---------------------------------------------------------------- FRED
def parse_fred_csv(text):
    """'observation_date,SERIES' or 'DATE,SERIES'; '.' (or blank) = missing."""
    out = []
    for row in csv.reader(io.StringIO(text.strip())):
        if len(row) < 2:
            continue
        d, v = row[0].strip(), row[1].strip()
        if not re.match(r"^\d{4}-\d{2}-\d{2}$", d):
            continue  # header or junk
        if v in (".", ""):
            continue
        try:
            out.append((d, float(v)))
        except ValueError:
            continue
    out.sort(key=lambda x: x[0])
    return out


def last_obs(obs):
    return obs[-1] if obs else None


def obs_before_year(obs, year):
    """last observation strictly before Jan 1 of `year`"""
    prev = [o for o in obs if int(o[0][:4]) < year]
    return prev[-1] if prev else None


def ytd_pct(obs):
    """Price return since the last close of the previous year."""
    if not obs:
        return None
    d, v = obs[-1]
    base = obs_before_year(obs, int(d[:4]))
    if not base:
        return None
    return round((v / base[1] - 1) * 100, 2)


def yoy_pct(obs):
    """Latest value vs the same month one year earlier (monthly NSA index)."""
    if not obs:
        return None
    d, v = obs[-1]
    y, m = int(d[:4]), int(d[5:7])
    for od, ov in obs:
        if int(od[:4]) == y - 1 and int(od[5:7]) == m:
            return {"value": round((v / ov - 1) * 100, 2), "date": d}
    return None


# ---------------------------------------------------------------- news
def _local(tag):
    return tag.rsplit("}", 1)[-1] if isinstance(tag, str) else ""


def _clean_text(s):
    s = re.sub(r"<[^>]+>", " ", html.unescape(s or ""))
    return re.sub(r"\s+", " ", s).strip()[:300]


def parse_feed_date(s):
    s = (s or "").strip()
    if not s:
        return None
    try:
        d = email.utils.parsedate_to_datetime(s)
    except (TypeError, ValueError, IndexError):
        d = None
    if d is None:
        try:
            d = dt.datetime.fromisoformat(s.replace("Z", "+00:00"))
        except ValueError:
            return None
    if d.tzinfo is None:
        d = d.replace(tzinfo=dt.timezone.utc)
    return d.astimezone(dt.timezone.utc)


def parse_feed(text):
    """RSS 2.0 or Atom -> [{title,url,published(datetime|None)}]. Headlines only."""
    if "<!ENTITY" in text.upper():
        raise ValueError("feed contains entity declarations; refusing to parse")
    text = re.sub(r"^\s*<\?xml[^>]*\?>", "", text.lstrip("\ufeff"))
    root = ET.fromstring(text)
    items = []
    for el in root.iter():
        t = _local(el.tag)
        if t not in ("item", "entry"):
            continue
        title = link = date = None
        for ch in el:
            c = _local(ch.tag)
            if c == "title":
                title = _clean_text("".join(ch.itertext()))
            elif c == "link":
                if ch.get("href"):
                    if ch.get("rel", "alternate") == "alternate" or link is None:
                        link = ch.get("href").strip()
                elif (ch.text or "").strip():
                    link = ch.text.strip()
            elif c in ("pubDate", "published", "updated", "date") and date is None:
                date = parse_feed_date(ch.text)
            elif c == "guid" and not link and (ch.text or "").startswith("http"):
                link = ch.text.strip()
        if title and link and re.match(r"^https?://", link):
            items.append({"title": title, "url": link, "published": date})
    return items


_TRACK = re.compile(r"^(utm_|fbclid|gclid|mc_|ref|cmpid|taid|guccounter)", re.I)


def canon_url(url):
    p = urllib.parse.urlsplit(url.strip())
    q = [(k, v) for k, v in urllib.parse.parse_qsl(p.query, keep_blank_values=True) if not _TRACK.match(k)]
    path = p.path.rstrip("/") or "/"
    return urllib.parse.urlunsplit((p.scheme.lower(), p.netloc.lower(), path, urllib.parse.urlencode(q), ""))


def news_id(url):
    return hashlib.sha1(canon_url(url).encode("utf-8")).hexdigest()[:16]


def norm_title(t):
    return re.sub(r"[^a-z0-9]+", " ", t.lower()).strip()


# ---------------------------------------------------------------- prices
class ProviderError(Exception):
    pass


def hi_lo(bars, since):
    """bars: [(date, high, low, close)] -> (high, low) from `since` on."""
    hs = [b[1] for b in bars if b[0] >= since and b[1] is not None]
    ls = [b[2] for b in bars if b[0] >= since and b[2] is not None]
    if not hs or not ls:
        return None, None
    return max(hs), min(ls)


def _years_back(d, n):
    try:
        return d.replace(year=d.year - n)
    except ValueError:  # Feb 29
        return d.replace(year=d.year - n, day=28)


def ranges_from_bars(bars, today):
    r = {}
    r["week52_high"], r["week52_low"] = hi_lo(bars, today - dt.timedelta(days=365))
    r["high_5y"], r["low_5y"] = hi_lo(bars, _years_back(today, 5))
    r["high_10y"], r["low_10y"] = hi_lo(bars, _years_back(today, 10))
    return r


def _bar(d, h, l, c):
    if h is None and l is None and c is None:
        return None
    return (d, h if h is not None else c, l if l is not None else c, c)


def parse_yahoo_chart(text):
    j = json.loads(text)
    chart = j.get("chart") or {}
    res = chart.get("result")
    if not res:
        raise ProviderError("yahoo: " + str(chart.get("error")))
    r = res[0]
    meta = r.get("meta") or {}
    ts = r.get("timestamp") or []
    q = ((r.get("indicators") or {}).get("quote") or [{}])[0]
    hs, ls, cs = q.get("high") or [], q.get("low") or [], q.get("close") or []
    bars = []
    for i, t in enumerate(ts):
        d = dt.datetime.fromtimestamp(t, dt.timezone.utc).date()
        b = _bar(d, hs[i] if i < len(hs) else None, ls[i] if i < len(ls) else None,
                 cs[i] if i < len(cs) else None)
        if b:
            bars.append(b)
    return meta, bars


def has_exchange_suffix(t):
    return "." in t and t.rsplit(".", 1)[1] in EXCHANGE_SUFFIXES


def yahoo_symbol(t):
    """US share classes use a dash on Yahoo (BRK.B -> BRK-B); exchange suffixes
    (NOVO-B.CO, ERIC-B.ST, EQNR.OL) must keep their dot."""
    if has_exchange_suffix(t):
        return t
    return t.replace(".", "-")


def provider_yahoo(fetch, ticker, today):
    sym = yahoo_symbol(ticker)
    meta_d, daily = parse_yahoo_chart(fetch(YAHOO_URL.format(sym=sym, rng="1y", iv="1d")))
    meta_m, monthly = parse_yahoo_chart(fetch(YAHOO_URL.format(sym=sym, rng="10y", iv="1mo")))
    if not daily:
        raise ProviderError("yahoo: no daily bars")
    price = meta_d.get("regularMarketPrice")
    if price is None:
        price = [b[3] for b in daily if b[3] is not None][-1]
    pdate_ = daily[-1][0]
    if meta_d.get("regularMarketTime"):
        pdate_ = dt.datetime.fromtimestamp(meta_d["regularMarketTime"], dt.timezone.utc).date()
    r = {}
    r["week52_high"], r["week52_low"] = hi_lo(daily, today - dt.timedelta(days=365))
    for key, n in (("5y", 5), ("10y", 10)):
        hi, lo = hi_lo(monthly + daily, _years_back(today, n))
        r["high_" + key], r["low_" + key] = hi, lo
    out = {"price": price, "currency": meta_d.get("currency") or meta_m.get("currency"),
           "name": meta_d.get("longName") or meta_d.get("shortName"),
           "price_date": pdate_.isoformat(), "source": "yahoo", **r}
    first = (monthly or daily)[0][0]
    if first > _years_back(today, 10) + dt.timedelta(days=45):
        out["limited_history"] = True
    return out


def parse_stooq_csv(text):
    lines = text.strip().splitlines()
    if not lines or not lines[0].lower().startswith("date,"):
        raise ProviderError("stooq: " + (lines[0][:60] if lines else "empty response"))
    bars = []
    for row in csv.DictReader(io.StringIO(text.strip())):
        try:
            d = pdate(row["Date"])
            c = float(row["Close"])
            h = float(row["High"]) if row.get("High") else c
            l = float(row["Low"]) if row.get("Low") else c
        except (KeyError, ValueError):
            continue
        bars.append((d, h, l, c))
    bars.sort(key=lambda b: b[0])
    if not bars:
        raise ProviderError("stooq: no rows")
    return bars


def provider_stooq(fetch, ticker, today):
    if has_exchange_suffix(ticker):
        # The Stooq URL here is the US feed (.us). Non-US symbols are never
        # mapped or guessed: fail cleanly so the row is skipped/stale.
        raise ProviderError("stooq: no mapping for non-US symbol (not guessed)")
    sym = ticker.lower().replace(".", "-")
    bars = parse_stooq_csv(fetch(STOOQ_URL.format(sym=sym)))
    r = ranges_from_bars(bars, today)
    out = {"price": bars[-1][3], "currency": "USD", "name": None,
           "price_date": bars[-1][0].isoformat(), "source": "stooq", **r}
    if bars[0][0] > _years_back(today, 10) + dt.timedelta(days=45):
        out["limited_history"] = True
    return out


def fetch_quote(fetch, ticker, today):
    """Yahoo first, Stooq as fallback. Returns (data, [error strings])."""
    errs = []
    for prov in (provider_yahoo, provider_stooq):
        try:
            d = prov(fetch, ticker, today)
            if d["price"] is None or d["week52_high"] is None or d["week52_low"] is None:
                raise ProviderError("incomplete data")
            return d, errs
        except Exception as e:
            errs.append("%s:%s: %s" % (prov.__name__.replace("provider_", ""), ticker, short_err(e)))
    return None, errs


# ---------------------------------------------------------------- engine
class Engine:
    def __init__(self, root, out, fetch, now=None, run_id=None):
        self.root, self.out, self.fetch = root, out, fetch
        self.now = (now or dt.datetime.now(dt.timezone.utc)).astimezone(dt.timezone.utc)
        self.today = self.now.date()
        self.run_id = run_id or os.environ.get("GITHUB_RUN_ID") or utc_iso(self.now)
        self.errors = []
        self.changed = []
        self.fred = {}

    # paths
    def rin(self, *p):
        return os.path.join(self.root, *p)

    def dout(self, *p):
        return os.path.join(self.out, "data", *p)

    def _write(self, path, obj):
        if write_json_if_changed(path, obj):
            self.changed.append(os.path.relpath(path, self.out))
            return True
        return False

    # 1. KPIs ------------------------------------------------------
    def load_fred(self):
        for sid in FRED_IDS:
            try:
                obs = parse_fred_csv(self.fetch(FRED_URL.format(sid)))
                if not obs:
                    raise ValueError("no usable observations")
                self.fred[sid] = obs
            except Exception as e:
                self.errors.append("fred:%s: %s" % (sid, short_err(e)))

    def build_live(self):
        prev = load_json(self.dout("live.json"), {}) or {}
        pk, ps = prev.get("kpis", {}), prev.get("series", {})
        f = self.fred
        kpis, series = {}, {}

        def simple(key, sid):
            if sid in f:
                d, v = f[sid][-1]
                kpis[key] = {"value": round(v, 4), "date": d}
            elif key in pk:
                kpis[key] = dict(pk[key], stale=True)

        if "SP500" in f:
            obs = f["SP500"]
            d, v = obs[-1]
            kpis["sp500"] = {"value": round(v, 2), "date": d,
                             "ytd_pct": ytd_pct(obs),
                             "ytd_label": "price return since last year-end close",
                             "prev_close": round(obs[-2][1], 2) if len(obs) > 1 else None}
        elif "sp500" in pk:
            kpis["sp500"] = dict(pk["sp500"], stale=True)
        simple("dgs10", "DGS10")
        simple("fedfunds", "FEDFUNDS")
        simple("unrate", "UNRATE")
        simple("vix", "VIXCLS")
        simple("curve_10y2y", "T10Y2Y")
        if "CPIAUCNS" in f:
            y = yoy_pct(f["CPIAUCNS"])
            if y:
                kpis["cpi_yoy"] = y
            elif "cpi_yoy" in pk:
                kpis["cpi_yoy"] = dict(pk["cpi_yoy"], stale=True)
        elif "cpi_yoy" in pk:
            kpis["cpi_yoy"] = dict(pk["cpi_yoy"], stale=True)

        for key, sid in (("sp500", "SP500"), ("dgs10", "DGS10"), ("vix", "VIXCLS"),
                         ("curve_10y2y", "T10Y2Y")):
            if sid in f:
                series[key] = [[d, v] for d, v in f[sid][-SERIES_KEEP:]]
            elif key in ps:
                series[key] = ps[key]
        sources = [{"name": "FRED " + s, "url": FRED_URL.format(s)} for s in FRED_IDS]
        sources += [{"name": "Yahoo Finance chart API (watchlist prices)", "url": "https://query1.finance.yahoo.com/"},
                    {"name": "Stooq (fallback prices)", "url": "https://stooq.com/"}]
        live = {"updated_at": utc_iso(self.now), "kpis": kpis, "series": series,
                "sources": sources, "errors": []}  # errors filled at the very end
        return live

    # 2. News ------------------------------------------------------
    def build_news(self):
        cfg = load_json(self.rin("live", "news_sources.json"), {"sources": []})
        prev = load_json(self.dout("news.json"), {}) or {}
        first_seen = {i["id"]: i["published"] for i in prev.get("items", [])}
        pool = {}
        for s in cfg.get("sources", []):
            if not s.get("enabled", True):
                continue
            try:
                items = parse_feed(self.fetch(s["url"]))
                if not items:
                    raise ValueError("feed had no items")
            except Exception as e:
                self.errors.append("news:%s: %s" % (s.get("name", s["url"]), short_err(e)))
                continue
            for it in items:
                nid = news_id(it["url"])
                pub = utc_iso(it["published"]) if it["published"] else first_seen.get(nid) or utc_iso(self.now)
                pool.setdefault(nid, {"id": nid, "title": it["title"], "url": it["url"],
                                      "source": s.get("name", ""), "published": pub,
                                      "category": s.get("category", "markets")})
        for it in prev.get("items", []):  # keep recent history
            pool.setdefault(it["id"], it)
        merged, seen_titles = [], set()
        for it in sorted(pool.values(), key=lambda x: (x["published"], x["id"]), reverse=True):
            nt = norm_title(it["title"])
            if nt in seen_titles:
                continue
            seen_titles.add(nt)
            merged.append(it)
        return {"updated_at": utc_iso(self.now), "items": merged[:NEWS_MAX]}

    # 3. Watchlist -------------------------------------------------
    def universe(self):
        uni = {}

        def add(t, by=None, note=None, name=None, group=None):
            t = str(t).strip().upper()
            if not TICKER_RE.match(t):
                self.errors.append("watchlist: ignored invalid ticker %r" % t)
                return
            e = uni.setdefault(t, {"mentioned_by": [], "note": None, "name": None, "group": None})
            for c in by or []:
                if c not in e["mentioned_by"]:
                    e["mentioned_by"].append(c)
            if note and not e["note"]:
                e["note"] = note
            if name and not e["name"]:
                e["name"] = str(name)[:80]
            if group in GROUPS and not e["group"]:
                e["group"] = group
        man = load_json(self.rin("live", "tickers_manual.json"), {"tickers": []}) or {}
        for x in man.get("tickers", []):
            if isinstance(x, str):
                add(x)
            elif isinstance(x, dict) and x.get("ticker"):
                add(x["ticker"], note=x.get("note"), name=x.get("name"), group=x.get("group"))
        men = load_json(self.rin("data", "mentioned_tickers.json"), None)
        if isinstance(men, dict):
            for x in men.get("tickers", []):
                if isinstance(x, dict) and x.get("ticker"):
                    add(x["ticker"], by=x.get("mentioned_by") or [])
                elif isinstance(x, str):
                    add(x)
        keys = sorted(uni)
        if len(keys) > MAX_TICKERS:
            self.errors.append("watchlist: %d tickers, only first %d (alphabetical) fetched" % (len(keys), MAX_TICKERS))
            keys = keys[:MAX_TICKERS]
        return {k: uni[k] for k in keys}

    def build_watchlist(self):
        prev = load_json(self.dout("watchlist.json"), {}) or {}
        prev_rows = {r["ticker"]: r for r in prev.get("stocks", []) if "ticker" in r}
        rows = []
        for t, meta in self.universe().items():
            data, errs = fetch_quote(self.fetch, t, self.today)
            self.errors.extend(errs if data is None else [])
            if data is None:
                old = prev_rows.get(t)
                if old:
                    row = dict(old)
                    row["stale"] = True
                    row["mentioned_by"] = meta["mentioned_by"] or old.get("mentioned_by", [])
                    if meta.get("group"):
                        row["group"] = meta["group"]
                    rows.append(row)
                continue  # never guess
            hi = data["week52_high"]
            row = {"ticker": t}
            if data.get("name"):
                row["name"] = data["name"]
            elif meta.get("name"):
                row["name"] = meta["name"]
            elif prev_rows.get(t, {}).get("name"):
                row["name"] = prev_rows[t]["name"]
            row.update({
                "price": round(data["price"], 4), "currency": data["currency"] or "USD",
                "price_date": data["price_date"],
                "week52_low": round(data["week52_low"], 4), "week52_high": round(hi, 4),
                "pct_from_52w_high": round((data["price"] / hi - 1) * 100, 2),
            })
            for k in ("high_5y", "low_5y", "high_10y", "low_10y"):
                row[k] = round(data[k], 4) if data.get(k) is not None else None
            row["mentioned_by"] = meta["mentioned_by"]
            if meta["note"]:
                row["note"] = meta["note"]
            if meta.get("group"):
                row["group"] = meta["group"]
            if data.get("limited_history"):
                row["limited_history"] = True
            row["source"] = data["source"]
            rows.append(row)
        return {"as_of": self.today.isoformat(),
                "note": ("Delayed end-of-day style prices from free sources, not live quotes. "
                         "pct_from_52w_high is negative below the high. 5y/10y ranges from monthly "
                         "or daily data. Rows marked stale could not be refreshed this run. "
                         "Not investment advice."),
                "stocks": rows}

    # 5. Yearly proposal ------------------------------------------
    def build_yearly_proposed(self):
        macro = load_json(self.rin("data", "macro_yearly.json"), None)
        if not macro:
            return None
        complete = {r["year"] for r in macro.get("years", []) if not r.get("partial")}
        need = [y for y in range(max(complete, default=1989) + 1, self.today.year) if y not in complete]
        f = self.fred
        rows = []
        for y in need:
            row = self._propose_year(y, f)
            if row:
                rows.append(row)
        if not rows:
            return None
        return {"generated": utc_iso(self.now), "status": PROPOSED_STATUS,
                "source": "FRED keyless CSV (computed by live/update.py)", "rows": rows}

    @staticmethod
    def _last_in_year(obs, y, need_month=None):
        c = [o for o in obs if int(o[0][:4]) == y]
        if not c:
            return None
        if need_month and int(c[-1][0][5:7]) < need_month:
            return None
        return c[-1]

    def _propose_year(self, y, f):
        for sid in ("SP500", "FEDFUNDS", "UNRATE", "CPIAUCNS", "DGS10"):
            if sid not in f:
                return None
        sp = self._last_in_year(f["SP500"], y, 12)
        spp = self._last_in_year(f["SP500"], y - 1)
        ff = self._last_in_year(f["FEDFUNDS"], y, 12)
        un = self._last_in_year(f["UNRATE"], y, 12)
        cpi = self._last_in_year(f["CPIAUCNS"], y, 12)
        cpp = self._last_in_year(f["CPIAUCNS"], y - 1, 12)
        t10 = self._last_in_year(f["DGS10"], y, 12)
        if not (sp and spp and ff and un and cpi and cpp and t10):
            return None  # data for the closed year not complete yet; try next run
        peak, dd = None, 0.0
        for d, v in f["SP500"]:
            if int(d[:4]) != y:
                continue
            peak = v if peak is None else max(peak, v)
            dd = min(dd, v / peak - 1)
        return {"year": y,
                "sp500_year_end_close": round(sp[1], 2),
                "sp500_total_return_pct": None,
                "sp500_price_return_pct": round((sp[1] / spp[1] - 1) * 100, 1),
                "max_drawdown_pct_in_year": round(dd * 100, 1),
                "fed_funds_rate_year_end_pct": round(ff[1], 2),
                "us_cpi_inflation_yoy_pct": round((cpi[1] / cpp[1] - 1) * 100, 1),
                "unemployment_rate_year_end_pct": round(un[1], 1),
                "us_10y_yield_year_end_pct": round(t10[1], 2),
                "us_real_gdp_growth_pct": None, "recession_flag": None,
                "what_defined_this_year": None, "partial": False,
                "status": PROPOSED_STATUS,
                "notes": "Price return, not total return. Drawdown is close-to-close inside the year from the S&P 500 index (not the SPY proxy used in macro_yearly). GDP, recession flag and narrative need manual entry."}

    # 4. Archive ---------------------------------------------------
    def write_archive(self, live, news, watch):
        adir = self.dout("archive")
        os.makedirs(adir, exist_ok=True)
        date = self.today.isoformat()
        day_path = os.path.join(adir, date + ".json")
        snap = {"date": date, "live": live["kpis"],
                "news_count": len(news["items"]),
                "news_top": news["items"][:NEWS_TOP],
                "watchlist": [{"ticker": r["ticker"], "price": r["price"],
                               "pct_from_52w_high": r["pct_from_52w_high"]} for r in watch["stocks"]],
                "run_id": str(self.run_id)}
        if self.changed or not os.path.exists(day_path):
            self._write(day_path, snap)
        # kpi_history.csv: append-only, one row per date
        k = live["kpis"]

        def g(key, field="value"):
            v = k.get(key, {}).get(field)
            return "" if v is None else repr(v) if isinstance(v, float) else str(v)
        row = [date, g("sp500"), g("dgs10"), g("fedfunds"), g("unrate"), g("cpi_yoy"), g("vix"), g("curve_10y2y")]
        hpath = os.path.join(adir, "kpi_history.csv")
        header = "date,sp500,dgs10,fedfunds,unrate,cpi_yoy,vix,curve_10y2y\n"
        existing = ""
        if os.path.exists(hpath):
            with open(hpath, encoding="utf-8") as fh:
                existing = fh.read()
        have = {ln.split(",", 1)[0] for ln in existing.splitlines()}
        if date not in have and any(row[1:]):
            if not existing:
                existing = header
            elif not existing.endswith("\n"):
                existing += "\n"
            write_atomic(hpath, existing + ",".join(row) + "\n")
            self.changed.append(os.path.relpath(hpath, self.out))
        # index.json is rebuilt from the day files on disk (never deletes any)
        snaps = []
        for fn in sorted(os.listdir(adir), reverse=True):
            if re.match(r"^\d{4}-\d{2}-\d{2}\.json$", fn):
                s = load_json(os.path.join(adir, fn), {}) or {}
                lv = s.get("live", {})
                snaps.append({"date": fn[:10], "file": "data/archive/" + fn,
                              "sp500": lv.get("sp500", {}).get("value"),
                              "dgs10": lv.get("dgs10", {}).get("value"),
                              "news_count": s.get("news_count", len(s.get("news_top", [])))})
        self._write(os.path.join(adir, "index.json"),
                    {"updated_at": utc_iso(self.now), "snapshots": snaps})

    # run ----------------------------------------------------------
    def run(self):
        try:
            self.load_fred()
            live = self.build_live()
        except Exception as e:
            self.errors.append("live: " + short_err(e))
            live = {"updated_at": utc_iso(self.now), "kpis": {}, "series": {}, "sources": [], "errors": []}
        try:
            news = self.build_news()
        except Exception as e:
            self.errors.append("news: " + short_err(e))
            news = load_json(self.dout("news.json"), {"updated_at": utc_iso(self.now), "items": []})
        try:
            watch = self.build_watchlist()
        except Exception as e:
            self.errors.append("watchlist: " + short_err(e))
            watch = load_json(self.dout("watchlist.json"), {"as_of": self.today.isoformat(), "note": "", "stocks": []})
        try:
            prop = self.build_yearly_proposed()
            if prop:
                self._write(self.dout("yearly_proposed.json"), prop)
        except Exception as e:
            self.errors.append("yearly: " + short_err(e))
        live["errors"] = sorted(set(self.errors))
        self._write(self.dout("live.json"), live)
        self._write(self.dout("news.json"), news)
        self._write(self.dout("watchlist.json"), watch)
        try:
            self.write_archive(live, news, watch)
        except Exception as e:
            self.errors.append("archive: " + short_err(e))
        got_anything = bool(self.fred) or bool(news["items"]) or bool(watch["stocks"])
        return got_anything


def main(argv=None):
    ap = argparse.ArgumentParser(description="Market Compass live + archive engine")
    ap.add_argument("--fixtures", "--dry-run", dest="fixtures", action="store_true",
                    help="no network: use live/tests/fixtures and write to a temp dir")
    ap.add_argument("--out", help="output directory (default: repo; temp dir with --fixtures)")
    ap.add_argument("--now", help="override current time (ISO, UTC), for tests")
    a = ap.parse_args(argv)
    now = dt.datetime.fromisoformat(a.now.replace("Z", "+00:00")) if a.now else None
    if a.fixtures:
        fixdir = os.path.join(ROOT, "live", "tests", "fixtures")
        fetch = fixture_fetch_factory(fixdir)
        out = a.out or tempfile.mkdtemp(prefix="market_compass_dryrun_")
        now = now or dt.datetime(2026, 12, 17, 12, 0, tzinfo=dt.timezone.utc)
        # fixtures mode reads configs from the repo but writes only to `out`
    else:
        fetch = polite(http_fetch)
        out = a.out or ROOT
    eng = Engine(ROOT, out, fetch, now=now)
    ok = eng.run()
    print("output dir:", out)
    print("changed files:", ", ".join(eng.changed) or "(none)")
    for e in sorted(set(eng.errors)):
        print("error:", e)
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
