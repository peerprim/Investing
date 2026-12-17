"""Offline tests for live/update.py. Run:  python3 -m unittest discover -s live/tests -v"""
import datetime as dt
import hashlib
import json
import os
import shutil
import sys
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.dirname(os.path.dirname(HERE))
sys.path.insert(0, os.path.join(REPO, "live"))
import update as U  # noqa: E402

FIX = os.path.join(HERE, "fixtures")
NOW = dt.datetime(2026, 12, 17, 12, 0, tzinfo=dt.timezone.utc)
TODAY = NOW.date()


def read(name):
    with open(os.path.join(FIX, name), encoding="utf-8") as f:
        return f.read()


def sha(path):
    with open(path, "rb") as f:
        return hashlib.sha256(f.read()).hexdigest()


def jl(path):
    with open(path, encoding="utf-8") as f:
        return json.load(f)


class Sandbox(unittest.TestCase):
    """A temp 'repo' (root) with config + a copy of the real macro_yearly.json,
    and a separate out dir. fixture fetch with optional overrides."""

    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix="mc_test_")
        self.addCleanup(shutil.rmtree, self.tmp, True)
        self.root = os.path.join(self.tmp, "root")
        self.out = os.path.join(self.tmp, "out")
        os.makedirs(os.path.join(self.root, "live"))
        os.makedirs(os.path.join(self.root, "data"))
        shutil.copy(os.path.join(REPO, "live", "news_sources.json"), os.path.join(self.root, "live", "news_sources.json"))
        # tests use a fixed 5-ETF universe, independent of the real (large) tickers_manual.json
        with open(os.path.join(self.root, "live", "tickers_manual.json"), "w") as f:
            json.dump({"tickers": [{"ticker": t} for t in ("SPY", "QQQ", "IWM", "GLD", "TLT")]}, f)
        shutil.copy(os.path.join(REPO, "data", "macro_yearly.json"), os.path.join(self.root, "data", "macro_yearly.json"))
        self.base = U.fixture_fetch_factory(FIX)
        self.calls = []

    def fetcher(self, overrides=None):
        ov = overrides or {}

        def f(url):
            self.calls.append(url)
            for k, v in ov.items():
                if k in url:
                    if isinstance(v, Exception):
                        raise v
                    return v
            return self.base(url)
        return f

    def engine(self, overrides=None, now=NOW, run_id="t1"):
        return U.Engine(self.root, self.out, self.fetcher(overrides), now=now, run_id=run_id)

    def d(self, *p):
        return os.path.join(self.out, "data", *p)


class TestParsing(unittest.TestCase):
    def test_fred_gaps_and_both_header_styles(self):
        obs = U.parse_fred_csv(read("fred_SP500.csv"))
        self.assertNotIn("2026-12-11", [d for d, _ in obs])
        self.assertEqual(obs[-1], ("2026-12-16", 7100.25))
        old = U.parse_fred_csv(read("fred_DGS10.csv"))  # 'DATE,DGS10' header
        self.assertEqual([d for d, _ in old], ["2025-12-31", "2026-12-14", "2026-12-16"])

    def test_ytd_is_price_return_from_prior_year_end(self):
        obs = U.parse_fred_csv(read("fred_SP500.csv"))
        self.assertEqual(U.ytd_pct(obs), round((7100.25 / 6845.50 - 1) * 100, 2))
        self.assertIsNone(U.ytd_pct([("2026-01-02", 5.0)]))

    def test_cpi_yoy_twelve_months_apart(self):
        y = U.yoy_pct(U.parse_fred_csv(read("fred_CPIAUCNS.csv")))
        self.assertEqual(y, {"value": 3.0, "date": "2026-11-01"})

    def test_rss(self):
        items = U.parse_feed(read("rss_fed.xml"))
        self.assertEqual(len(items), 3)
        self.assertEqual(items[1]["title"], "Board announces & publishes stress test results")
        self.assertEqual(items[1]["published"], dt.datetime(2026, 12, 10, 19, 0, tzinfo=dt.timezone.utc))
        self.assertIsNone(items[2]["published"])
        self.assertTrue(all(set(i) == {"title", "url", "published"} for i in items))  # headline only

    def test_atom(self):
        items = U.parse_feed(read("atom_sec.xml"))
        self.assertEqual(len(items), 2)
        self.assertEqual(items[0]["url"], "https://www.sec.gov/newsroom/press-releases/2026-120")  # alternate, not self
        self.assertEqual(items[0]["title"], "SEC Charges Firm in Offering Fraud")  # tags stripped
        self.assertEqual(items[1]["published"], dt.datetime(2026, 12, 12, 14, 30, tzinfo=dt.timezone.utc))

    def test_entity_bomb_refused(self):
        with self.assertRaises(ValueError):
            U.parse_feed('<?xml version="1.0"?><!DOCTYPE x [<!ENTITY a "b">]><rss/>')

    def test_ranges_windows(self):
        bars = U.parse_stooq_csv(read("stooq_IWM.csv"))
        r = U.ranges_from_bars(bars, TODAY)
        self.assertEqual((r["week52_high"], r["week52_low"]), (220.0, 185.0))
        self.assertEqual((r["high_5y"], r["low_5y"]), (220.0, 150.0))   # 2021-12-10 (low 188) outside, 2022-10 inside
        self.assertEqual((r["high_10y"], r["low_10y"]), (220.0, 129.0))
        # the 2025-12-10 bar is before the 52-week cutoff (2025-12-17)
        self.assertNotEqual(r["week52_high"], 212.0)


class TestYahoo(unittest.TestCase):
    def test_yahoo_ranges(self):
        fetch = U.fixture_fetch_factory(FIX)
        d = U.provider_yahoo(fetch, "SPY", TODAY)
        self.assertEqual(d["price"], 468.5)
        self.assertEqual((d["week52_high"], d["week52_low"]), (520.0, 410.0))
        self.assertEqual((d["high_5y"], d["low_5y"]), (560.0, 330.0))    # 700-high month is before 5y cutoff
        self.assertEqual((d["high_10y"], d["low_10y"]), (700.0, 190.0))  # 2016-12-01 (999/1) is before 10y cutoff
        self.assertEqual(d["price_date"], "2026-12-16")
        self.assertEqual(d["source"], "yahoo")
        self.assertNotIn("limited_history", d)

    def test_yahoo_error_payload(self):
        with self.assertRaises(U.ProviderError):
            U.parse_yahoo_chart('{"chart":{"result":null,"error":{"code":"Not Found"}}}')

    def test_stooq_garbage_rejected(self):
        with self.assertRaises(U.ProviderError):
            U.parse_stooq_csv("No data")


class TestPipeline(Sandbox):
    def test_end_to_end_outputs(self):
        e = self.engine()
        self.assertTrue(e.run())
        live = jl(self.d("live.json"))
        k = live["kpis"]
        self.assertEqual(k["sp500"]["value"], 7100.25)
        self.assertEqual(k["sp500"]["prev_close"], 7060.40)
        self.assertEqual(k["sp500"]["ytd_pct"], 3.72)
        self.assertEqual(k["dgs10"], {"value": 4.18, "date": "2026-12-16"})
        self.assertEqual(k["unrate"]["date"], "2026-11-01")
        self.assertEqual(k["cpi_yoy"]["value"], 3.0)
        self.assertEqual(k["vix"]["value"], 17.25)
        self.assertEqual(k["curve_10y2y"]["value"], 0.52)
        self.assertLessEqual(len(live["series"]["sp500"]), 260)
        self.assertEqual(live["series"]["sp500"][-1], ["2026-12-16", 7100.25])
        for key in ("kpis", "series", "sources", "errors", "updated_at"):
            self.assertIn(key, live)

    def test_news_dedup_failing_sources_and_headline_only(self):
        e = self.engine()
        e.run()
        news = jl(self.d("news.json"))
        items = news["items"]
        urls = [i["url"] for i in items]
        titles = [i["title"] for i in items]
        # FOMC statement appears in two feeds (one with tracking junk) -> once
        self.assertEqual(sum("FOMC statement" in t for t in titles), 1)
        # near-identical title -> once
        self.assertEqual(sum(t.startswith("Stocks close higher") for t in titles), 1)
        self.assertEqual(len(set(i["id"] for i in items)), len(items))
        for i in items:
            self.assertEqual(set(i), {"id", "title", "url", "source", "published", "category"})
        self.assertEqual([i["published"] for i in items], sorted([i["published"] for i in items], reverse=True))
        # 4 of 7 sources fail (BLS, MarketWatch, Yahoo, ECB): run survives, errors recorded
        errs = jl(self.d("live.json"))["errors"]
        for name in ("BLS latest numbers", "MarketWatch top stories", "Yahoo Finance news", "ECB press"):
            self.assertTrue(any(name in x for x in errs), name)
        self.assertGreaterEqual(len(items), 6)
        self.assertNotIn("Long article text", json.dumps(news))

    def test_news_cap_and_merge_with_previous(self):
        e = self.engine()
        e.run()
        prev = jl(self.d("news.json"))
        n0 = len(prev["items"])
        # next run: every feed fails -> previous headlines are kept
        e2 = self.engine({"federalreserve": IOError("x"), "cnbc": IOError("x"), "sec.gov/news": IOError("x")})
        e2.run()
        self.assertEqual(len(jl(self.d("news.json"))["items"]), n0)

    def test_watchlist_fallback_and_failure(self):
        e = self.engine()
        e.run()
        w = jl(self.d("watchlist.json"))
        by = {r["ticker"]: r for r in w["stocks"]}
        self.assertEqual(set(by), {"SPY", "QQQ", "IWM", "TLT"})  # GLD failed on both providers -> skipped, not invented
        self.assertEqual(by["SPY"]["source"], "yahoo")
        self.assertEqual(by["IWM"]["source"], "stooq")            # Yahoo failed -> Stooq
        self.assertEqual(by["IWM"]["price"], 201.0)
        self.assertEqual(by["IWM"]["pct_from_52w_high"], round((201 / 220 - 1) * 100, 2))
        self.assertTrue(by["IWM"]["limited_history"])
        self.assertEqual(by["SPY"]["pct_from_52w_high"], round((468.5 / 520 - 1) * 100, 2))
        for r in w["stocks"]:
            for k in ("price", "currency", "week52_low", "week52_high", "pct_from_52w_high",
                      "high_5y", "low_5y", "high_10y", "low_10y", "mentioned_by", "source"):
                self.assertIn(k, r)
        self.assertTrue(any("GLD" in x for x in jl(self.d("live.json"))["errors"]))

    def test_mentioned_tickers_union(self):
        with open(os.path.join(self.root, "data", "mentioned_tickers.json"), "w") as f:
            json.dump({"tickers": [{"ticker": "qqq", "mentioned_by": ["ZIPTRADER"]},
                                   {"ticker": "MSFT", "mentioned_by": ["Tom Nash", "ZIPTRADER"]},
                                   {"ticker": "bad ticker!", "mentioned_by": []}]}, f)
        self.engine().run()
        by = {r["ticker"]: r for r in jl(self.d("watchlist.json"))["stocks"]}
        self.assertEqual(by["QQQ"]["mentioned_by"], ["ZIPTRADER"])
        self.assertEqual(by["MSFT"]["mentioned_by"], ["Tom Nash", "ZIPTRADER"])
        self.assertEqual(by["SPY"]["mentioned_by"], [])

    def test_missing_mentioned_file_is_fine(self):
        self.assertFalse(os.path.exists(os.path.join(self.root, "data", "mentioned_tickers.json")))
        self.assertTrue(self.engine().run())

    def test_stale_carry_over(self):
        self.engine().run()
        before = {r["ticker"]: r for r in jl(self.d("watchlist.json"))["stocks"]}
        # next day: SPY fails on both providers; it must be kept, marked stale, with its old date
        later = NOW + dt.timedelta(days=1)
        e = self.engine({"chart/SPY": IOError("blocked"), "s=spy.us": IOError("blocked")}, now=later, run_id="t2")
        e.run()
        after = {r["ticker"]: r for r in jl(self.d("watchlist.json"))["stocks"]}
        self.assertTrue(after["SPY"]["stale"])
        self.assertEqual(after["SPY"]["price"], before["SPY"]["price"])
        self.assertEqual(after["SPY"]["price_date"], before["SPY"]["price_date"])
        self.assertNotIn("stale", after["QQQ"])
        self.assertNotIn("GLD", after)

    def test_all_tickers_failing_no_previous_does_not_crash(self):
        e = self.engine({"chart/": IOError("x"), "stooq.com": IOError("x")})
        e.run()
        self.assertEqual(jl(self.d("watchlist.json"))["stocks"], [])

    def test_fred_failure_keeps_previous_kpi_as_stale(self):
        self.engine().run()
        e = self.engine({"id=VIXCLS": IOError("down")}, now=NOW + dt.timedelta(days=1), run_id="t2")
        e.run()
        live = jl(self.d("live.json"))
        self.assertTrue(live["kpis"]["vix"]["stale"])
        self.assertEqual(live["kpis"]["vix"]["value"], 17.25)
        self.assertTrue(any("VIXCLS" in x for x in live["errors"]))


class TestArchive(Sandbox):
    def snapshot_tree(self):
        out = {}
        for dp, _, fns in os.walk(self.out):
            for fn in fns:
                p = os.path.join(dp, fn)
                out[os.path.relpath(p, self.out)] = sha(p)
        return out

    def test_archive_files_created(self):
        self.engine().run()
        a = self.d("archive")
        day = jl(os.path.join(a, "2026-12-17.json"))
        self.assertEqual(day["date"], "2026-12-17")
        self.assertEqual(day["live"]["sp500"]["value"], 7100.25)
        self.assertLessEqual(len(day["news_top"]), 30)
        self.assertEqual({r["ticker"] for r in day["watchlist"]}, {"SPY", "QQQ", "IWM", "TLT"})
        self.assertEqual(day["run_id"], "t1")
        idx = jl(os.path.join(a, "index.json"))
        self.assertEqual(idx["snapshots"][0]["date"], "2026-12-17")
        self.assertEqual(idx["snapshots"][0]["sp500"], 7100.25)
        csvt = open(os.path.join(a, "kpi_history.csv")).read().splitlines()
        self.assertEqual(csvt[0], "date,sp500,dgs10,fedfunds,unrate,cpi_yoy,vix,curve_10y2y")
        self.assertEqual(csvt[1], "2026-12-17,7100.25,4.18,3.75,4.6,3.0,17.25,0.52")

    def test_second_run_same_day_changes_nothing(self):
        self.engine().run()
        tree1 = self.snapshot_tree()
        e2 = self.engine(run_id="t-second", now=NOW + dt.timedelta(hours=3))
        e2.run()
        self.assertEqual(e2.changed, [])
        self.assertEqual(self.snapshot_tree(), tree1)  # byte-identical, no new files

    def test_new_day_adds_files_and_keeps_old_ones_untouched(self):
        self.engine().run()
        old = {p: h for p, h in self.snapshot_tree().items() if "archive/2026-12-17" in p}
        old_csv_first = open(self.d("archive", "kpi_history.csv")).read().splitlines()[1]
        e2 = self.engine({"id=SP500": "observation_date,SP500\n2026-12-17,7150.00\n2026-12-16,7100.25\n2025-12-31,6845.50\n"},
                         now=NOW + dt.timedelta(days=1), run_id="t2")
        e2.run()
        tree = self.snapshot_tree()
        for p, h in old.items():
            self.assertEqual(tree[p], h, p)  # old day file never edited
        self.assertIn(os.path.join("data", "archive", "2026-12-18.json"), tree)
        lines = open(self.d("archive", "kpi_history.csv")).read().splitlines()
        self.assertEqual(lines[1], old_csv_first)
        self.assertEqual(len(lines), 3)
        idx = jl(self.d("archive", "index.json"))
        self.assertEqual([s["date"] for s in idx["snapshots"]], ["2026-12-18", "2026-12-17"])

    def test_kpi_history_append_only_and_no_duplicate_date(self):
        self.engine().run()
        p = self.d("archive", "kpi_history.csv")
        # change data the same day: csv row for that date must not be rewritten or duplicated
        e = self.engine({"id=VIXCLS": "observation_date,VIXCLS\n2026-12-16,30.0\n"}, run_id="t3")
        e.run()
        lines = open(p).read().splitlines()
        self.assertEqual(len(lines), 2)
        self.assertTrue(lines[1].endswith(",17.25,0.52"))
        # same-day archive file IS refreshed with the newer data
        self.assertEqual(jl(self.d("archive", "2026-12-17.json"))["live"]["vix"]["value"], 30.0)

    def test_never_deletes_existing_archive_files(self):
        os.makedirs(self.d("archive"))
        legacy = self.d("archive", "2020-01-01.json")
        with open(legacy, "w") as f:
            json.dump({"date": "2020-01-01", "live": {"sp500": {"value": 3230.78}}, "news_top": [], "watchlist": []}, f)
        h = sha(legacy)
        self.engine().run()
        self.assertEqual(sha(legacy), h)
        idx = jl(self.d("archive", "index.json"))
        self.assertEqual([s["date"] for s in idx["snapshots"]], ["2026-12-17", "2020-01-01"])


class TestYearly(Sandbox):
    def test_macro_yearly_never_modified(self):
        p = os.path.join(self.root, "data", "macro_yearly.json")
        h = sha(p)
        self.engine().run()
        self.engine(now=NOW + dt.timedelta(days=30), run_id="t2").run()
        self.assertEqual(sha(p), h)
        self.assertEqual(sha(p), sha(os.path.join(REPO, "data", "macro_yearly.json")))  # copy == repo original
        self.assertFalse(os.path.exists(os.path.join(self.out, "data", "macro_yearly.json")))

    def test_no_proposal_mid_year(self):
        self.engine().run()  # Dec 2026: 2026 not closed yet
        self.assertFalse(os.path.exists(self.d("yearly_proposed.json")))

    def year_end_fixtures(self):
        sp = "observation_date,SP500\n2025-12-31,6845.50\n2026-03-02,7400.00\n2026-09-15,6000.00\n2026-12-31,7000.00\n"
        mo = lambda s, a, b: "observation_date,%s\n2025-12-01,%s\n2026-12-01,%s\n" % (s, a, b)
        return {"id=SP500": sp, "id=DGS10": "DATE,DGS10\n2026-12-30,4.10\n2026-12-31,4.15\n",
                "id=FEDFUNDS": mo("FEDFUNDS", "3.90", "3.40"), "id=UNRATE": mo("UNRATE", "4.4", "4.8"),
                "id=CPIAUCNS": mo("CPIAUCNS", "300.0", "309.0")}

    def test_proposal_after_year_change(self):
        # in the real file 2026 is partial -> after 1 Jan 2027 it needs a proposed row
        m = jl(os.path.join(self.root, "data", "macro_yearly.json"))
        self.assertTrue([r for r in m["years"] if r["year"] == 2026][0]["partial"])
        e = self.engine(self.year_end_fixtures(), now=dt.datetime(2027, 1, 20, 8, 0, tzinfo=dt.timezone.utc))
        e.run()
        prop = jl(self.d("yearly_proposed.json"))
        self.assertIn("not verified", prop["status"])
        row = prop["rows"][0]
        self.assertEqual(row["year"], 2026)
        self.assertEqual(row["sp500_year_end_close"], 7000.0)
        self.assertEqual(row["sp500_price_return_pct"], round((7000 / 6845.5 - 1) * 100, 1))
        self.assertEqual(row["us_cpi_inflation_yoy_pct"], 3.0)
        self.assertEqual(row["fed_funds_rate_year_end_pct"], 3.4)
        self.assertEqual(row["unemployment_rate_year_end_pct"], 4.8)
        self.assertEqual(row["us_10y_yield_year_end_pct"], 4.15)
        self.assertEqual(row["max_drawdown_pct_in_year"], round((6000 / 7400 - 1) * 100, 1))
        self.assertIsNone(row["us_real_gdp_growth_pct"])
        self.assertIn("not verified", row["status"])

    def test_no_proposal_if_year_data_incomplete(self):
        ov = self.year_end_fixtures()
        ov["id=CPIAUCNS"] = "observation_date,CPIAUCNS\n2025-12-01,300.0\n2026-11-01,308.0\n"  # Dec CPI not out yet
        self.engine(ov, now=dt.datetime(2027, 1, 5, tzinfo=dt.timezone.utc)).run()
        self.assertFalse(os.path.exists(self.d("yearly_proposed.json")))


class TestUniverse(Sandbox):
    def _manual(self, tickers):
        with open(os.path.join(self.root, "live", "tickers_manual.json"), "w") as f:
            json.dump({"tickers": tickers}, f)

    def test_yahoo_symbol_mapping(self):
        self.assertEqual(U.yahoo_symbol("BRK.B"), "BRK-B")
        self.assertEqual(U.yahoo_symbol("BRK-B"), "BRK-B")
        for t in ("NOVO-B.CO", "ERIC-B.ST", "EQNR.OL", "VWS.CO", "NDA-SE.ST"):
            self.assertEqual(U.yahoo_symbol(t), t)

    def test_stooq_never_guesses_non_us(self):
        calls = []

        def fetch(url):
            calls.append(url)
            return "x"
        with self.assertRaises(U.ProviderError):
            U.provider_stooq(fetch, "NOVO-B.CO", TODAY)
        self.assertEqual(calls, [])  # no URL was even built

    def test_long_nordic_ticker_accepted_name_group_carried(self):
        self._manual([{"ticker": "MAERSK-B.CO", "name": "Maersk", "group": "nordic"},
                      {"ticker": "SPY", "name": "S&P ETF", "group": "bogus"}, {"ticker": "QQQ"}])
        e = self.engine({"chart/MAERSK-B.CO": IOError("blocked")})
        e.run()
        self.assertFalse(any("invalid ticker" in x for x in e.errors))
        by = {r["ticker"]: r for r in jl(self.d("watchlist.json"))["stocks"]}
        self.assertNotIn("MAERSK-B.CO", by)  # Yahoo down + Stooq unmapped -> skipped, never invented
        self.assertTrue(any("MAERSK-B.CO" in x for x in e.errors))
        self.assertEqual(by["SPY"]["name"], "SPDR S&P 500 ETF Trust")  # provider name wins over manual name
        self.assertNotIn("group", by["SPY"])  # invalid group ignored
        self.assertNotIn("group", by["QQQ"])  # old schema still fine

    def test_nordic_row_gets_group_and_dot_kept_in_url(self):
        self._manual([{"ticker": "NOVO-B.CO", "name": "Novo", "group": "nordic"}])
        self.engine().run()
        self.assertTrue(any("chart/NOVO-B.CO?" in u for u in self.calls))
        r = jl(self.d("watchlist.json"))["stocks"][0]
        self.assertEqual(r["group"], "nordic")

    def test_real_manual_file_is_valid(self):
        man = jl(os.path.join(REPO, "live", "tickers_manual.json"))
        ts = [x["ticker"] for x in man["tickers"]]
        self.assertEqual(len(ts), len(set(ts)))
        self.assertLessEqual(len(ts), U.MAX_TICKERS)
        for t in ("SPY", "QQQ", "IWM", "GLD", "TLT"):
            self.assertIn(t, ts)
        for x in man["tickers"]:
            self.assertRegex(x["ticker"], U.TICKER_RE.pattern)
            self.assertIn(x.get("group"), U.GROUPS)
            self.assertTrue(x.get("name"))
            if x["group"] in ("nordic", "ucits"):
                self.assertTrue(U.has_exchange_suffix(x["ticker"]), x["ticker"])
            else:
                self.assertFalse(U.has_exchange_suffix(x["ticker"]), x["ticker"])
        groups = [x["group"] for x in man["tickers"]]
        self.assertTrue(60 <= groups.count("us") <= 80 and 10 <= groups.count("etf") <= 20
                        and 10 <= groups.count("nordic") <= 15
                        and 10 <= groups.count("ucits") <= 15)
        self.assertIn("ucits", U.GROUPS)

    def test_ucits_row_gets_group_and_dot_kept_in_url(self):
        self._manual([{"ticker": "CSPX.L", "name": "iShares S&P 500 UCITS", "group": "ucits"}])
        self.engine().run()
        self.assertTrue(any("chart/CSPX.L?" in u for u in self.calls))
        self.assertEqual(jl(self.d("watchlist.json"))["stocks"][0]["group"], "ucits")


class TestCli(unittest.TestCase):
    def test_fixtures_mode_end_to_end_into_tempdir(self):
        out = tempfile.mkdtemp(prefix="mc_cli_")
        self.addCleanup(shutil.rmtree, out, True)
        before = sha(os.path.join(REPO, "data", "macro_yearly.json"))
        rc = U.main(["--fixtures", "--out", out])
        self.assertEqual(rc, 0)
        for f in ("live.json", "news.json", "watchlist.json", "archive/index.json", "archive/kpi_history.csv"):
            self.assertTrue(os.path.exists(os.path.join(out, "data", f)), f)
        self.assertEqual(sha(os.path.join(REPO, "data", "macro_yearly.json")), before)
        self.assertEqual(U.main(["--dry-run", "--out", out]), 0)

    def test_atomic_write_leaves_no_tmp_files(self):
        d = tempfile.mkdtemp(prefix="mc_atomic_")
        self.addCleanup(shutil.rmtree, d, True)
        p = os.path.join(d, "x.json")
        self.assertTrue(U.write_json_if_changed(p, {"a": 1, "updated_at": "1"}))
        self.assertFalse(U.write_json_if_changed(p, {"a": 1, "updated_at": "2"}))  # only updated_at differs
        self.assertTrue(U.write_json_if_changed(p, {"a": 2, "updated_at": "3"}))
        self.assertEqual(os.listdir(d), ["x.json"])


if __name__ == "__main__":
    unittest.main()
