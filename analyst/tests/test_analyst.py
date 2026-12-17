"""Tests for the Market Compass Analyst (facts.py and validate_analysis.py).

Run (Claude runs this, not Per):
  python3 -m unittest discover -s analyst/tests -v
No internet needed. Nothing is written into data/.
"""
import datetime as dt
import io
import json
import math
import os
import shutil
import sys
import tempfile
import unittest
from contextlib import redirect_stdout

HERE = os.path.dirname(os.path.abspath(__file__))
ANALYST = os.path.dirname(HERE)
ROOT = os.path.dirname(ANALYST)
FIX = os.path.join(HERE, "fixtures")
sys.path.insert(0, ANALYST)

import facts as facts_mod  # noqa: E402
import validate_analysis as va  # noqa: E402

TODAY = dt.date(2026, 12, 17)


def load(p):
    with open(p, encoding="utf-8") as f:
        return json.load(f)


def by_id(res):
    return {f["id"]: f for f in res["facts"]}


class FactsOnRealMacro(unittest.TestCase):
    """facts.py on the real data/macro_yearly.json, checked by independent recomputation."""

    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.mkdtemp(prefix="analyst_test_")
        shutil.copy(os.path.join(ROOT, "data", "macro_yearly.json"), cls.tmp)  # only macro: others missing
        cls.res = facts_mod.build(cls.tmp)
        cls.F = by_id(cls.res)
        cls.macro = load(os.path.join(ROOT, "data", "macro_yearly.json"))
        cls.rows = {r["year"]: r for r in cls.macro["years"]}

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(cls.tmp, ignore_errors=True)

    def test_recession_next_year_returns(self):
        F = self.F
        years = F["macro.recession.years"]["value"]
        rets = dict(zip(F["macro.recession.next_year_of"]["value"], F["macro.recession.next_year_returns_pct"]["value"]))
        for y in (1990, 2008, 2001):
            self.assertIn(y, years)
        self.assertAlmostEqual(rets[1991], 30.47)
        self.assertAlmostEqual(rets[2009], 26.46)
        self.assertAlmostEqual(rets[2002], -22.10)
        # independent recomputation straight from the raw rows
        exp = [self.rows[y + 1]["sp500_total_return_pct"] for y in sorted(self.rows)
               if self.rows[y].get("recession_flag") and not self.rows[y].get("partial")
               and (y + 1) in self.rows and not self.rows[y + 1].get("partial")]
        self.assertEqual(F["macro.recession.next_year_returns_pct"]["value"], exp)
        self.assertAlmostEqual(F["macro.recession.next_year_avg_pct"]["value"], round(sum(exp) / len(exp), 2))

    def test_cpi_above_4_next_year_stats(self):
        full = [r for r in self.macro["years"] if not r.get("partial")]
        nxt = {r["year"]: r for r in full}
        pairs = [(r["year"], nxt[r["year"] + 1]["sp500_total_return_pct"]) for r in full
                 if r["us_cpi_inflation_yoy_pct"] is not None and r["us_cpi_inflation_yoy_pct"] > 4 and r["year"] + 1 in nxt]
        vals = [v for _, v in pairs]
        self.assertEqual(self.F["macro.cpi_above_4.years"]["value"], [y for y, _ in pairs])
        self.assertAlmostEqual(self.F["macro.cpi_above_4.next_year_avg_pct"]["value"], round(sum(vals) / len(vals), 2))
        self.assertEqual(self.F["macro.cpi_above_4.next_year_min_pct"]["value"], min(vals))
        self.assertEqual(self.F["macro.cpi_above_4.next_year_max_pct"]["value"], max(vals))

    def test_analogs_match_independent_distance(self):
        feats = facts_mod.FEATURES
        full = [r for r in self.macro["years"] if not r.get("partial")]
        cur = self.macro["years"][-1]
        sd = {}
        for f in feats:
            v = [r[f] for r in full if r.get(f) is not None]
            m = sum(v) / len(v)
            sd[f] = math.sqrt(sum((x - m) ** 2 for x in v) / len(v))
        rows = {r["year"]: r for r in self.macro["years"]}
        scored = []
        for r in self.macro["years"]:
            n = rows.get(r["year"] + 1)
            if r["year"] >= cur["year"] or not n or n.get("partial"):
                continue
            ds = [((cur[f] - r[f]) / sd[f]) ** 2 for f in feats if cur.get(f) is not None and r.get(f) is not None]
            if len(ds) >= 3:
                scored.append((math.sqrt(sum(ds) / len(ds)), r["year"]))
        scored.sort()
        self.assertEqual(self.F["macro.analog.years"]["value"], [y for _, y in scored[:3]])
        self.assertIn("real GDP growth", self.F["macro.analog.features_used"].get("note", ""))

    def test_latest_values_and_no_estimates(self):
        cur = self.macro["years"][-1]
        self.assertEqual(self.F["macro.latest.us10y_pct"]["value"], cur["us_10y_yield_year_end_pct"])
        if cur.get("us_real_gdp_growth_pct") is None:
            self.assertIsNone(self.F["macro.latest.gdp_growth_pct"]["value"])  # never filled in
        self.assertEqual(self.F["macro.sp500.down_years"]["value"],
                         sum(1 for r in self.macro["years"] if not r.get("partial") and r["sp500_total_return_pct"] < 0))

    def test_every_fact_is_labelled(self):
        for f in self.res["facts"]:
            for k in ("id", "label", "value", "as_of", "source_file"):
                self.assertIn(k, f, f["id"])
            self.assertTrue(f["source_file"].startswith("data/"))

    def test_missing_inputs_reported(self):
        inp = {i["source"]: i for i in self.res["inputs"]}
        for s in ("live", "news", "watchlist", "signals", "brain"):
            self.assertFalse(inp[s]["present"], s)
            self.assertEqual(inp[s]["problem"], "file missing")
        self.assertTrue(inp["macro_yearly"]["present"])
        self.assertFalse(any(f["id"].startswith(("live.", "news.", "watchlist.")) for f in self.res["facts"]))
        self.assertEqual(self.res["freshest_market_data_date"], self.macro["years"][-1]["sp500_latest_close_date"])


class FactsWithAllInputs(unittest.TestCase):
    """facts.py on hand-written live/news/watchlist/signals fixtures (brain.json is deliberately broken)."""

    @classmethod
    def setUpClass(cls):
        cls.res = facts_mod.build(os.path.join(FIX, "data_full"))
        cls.F = by_id(cls.res)

    def test_live(self):
        F = self.F
        self.assertEqual(F["live.curve_sign"]["value"], "inverted (negative)")
        self.assertEqual(F["live.curve.days_inverted"]["value"], 3)
        self.assertEqual(F["live.curve.current_inverted_streak_days"]["value"], 2)
        self.assertEqual(F["live.vix.percentile_in_series"]["value"], 50.0)  # 12, 14, 18 below 20 out of 6
        self.assertIn("STALE", F["live.cpi_yoy"]["label"])
        self.assertEqual(F["live.sp500_ytd_pct"]["value"], 2.26)

    def test_news_watchlist_signals(self):
        F = self.F
        self.assertEqual(F["news.headlines_total"]["value"], 4)
        self.assertEqual(F["news.category.markets"]["value"], 2)
        self.assertEqual(F["news.headlines_last_7_days"]["value"], 2)
        self.assertEqual(F["watchlist.count"]["value"], 3)
        self.assertEqual(F["watchlist.over_50pct_below_52w_high"]["value"], 2)
        self.assertEqual(F["watchlist.stale"]["value"], 1)
        self.assertEqual(F["signals.channels_with_videos"]["value"], 2)
        self.assertEqual(F["signals.themes_bullish"]["value"], 1)
        self.assertEqual(F["signals.themes_bearish"]["value"], 1)
        self.assertEqual(F["signals.theme.fed_rate_cuts.channels_bullish"]["value"], 2)

    def test_broken_file_reported_not_guessed(self):
        inp = {i["source"]: i for i in self.res["inputs"]}
        self.assertIn("could not read", inp["brain"]["problem"])
        self.assertFalse(inp["brain"]["present"])
        self.assertEqual(self.res["freshest_market_data_date"], "2026-12-17")  # newest market data, not the brain


class Validator(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.facts = load(os.path.join(FIX, "facts_offline.json"))
        cls.lenses = os.path.join(FIX, "lenses")

    def problems(self, name):
        return va.validate(load(os.path.join(FIX, name)), self.facts, self.lenses, TODAY)

    def assertRejected(self, name, needle):
        p = self.problems(name)
        self.assertTrue(p, name + " should be rejected")
        self.assertTrue(any(needle.lower() in x.lower() for x in p), "%s: expected '%s' in %s" % (name, needle, p))

    def test_good_fixture_accepted(self):
        self.assertEqual(self.problems("good_analysis.json"), [])

    def test_real_sample_accepted_with_real_lenses(self):
        # the worker-written offline sample, against the real lens folder
        an = load(os.path.join(ANALYST, "sample_analysis_offline.json"))
        self.assertEqual(va.validate(an, self.facts, os.path.join(ANALYST, "lenses"), TODAY), [])

    def test_invented_number(self):
        self.assertRejected("bad_invented_number.json", "5.12")

    def test_invented_number_in_evidence(self):
        self.assertRejected("bad_invented_evidence_number.json", "31.7")

    def test_banned_phrase(self):
        self.assertRejected("bad_banned_phrase.json", "price target")

    def test_unknown_lens(self):
        self.assertRejected("bad_unknown_lens.json", "does not match any lens file")

    def test_six_sentence_reading(self):
        self.assertRejected("bad_too_many_sentences.json", "the maximum is 5")

    def test_missing_disclaimer(self):
        self.assertRejected("bad_missing_disclaimer.json", "disclaimer")

    def test_future_date(self):
        self.assertRejected("bad_future_date.json", "in the future")

    def test_bad_stance(self):
        self.assertRejected("bad_stance.json", "stance must be")

    def test_missing_evidence(self):
        self.assertRejected("bad_missing_evidence.json", "'evidence'")

    def test_koe_not_labelled(self):
        self.assertRejected("bad_koe_not_labelled.json", "extrapolation")

    def test_persona(self):
        self.assertRejected("bad_persona.json", "words in a real person's mouth")

    def test_long_quote(self):
        self.assertRejected("bad_long_quote.json", "under 15 words")

    def test_extra_field(self):
        self.assertRejected("bad_extra_field.json", "unknown top-level")

    def test_missing_input_not_reported(self):
        self.assertRejected("bad_missing_input_not_reported.json", "input 'live' is missing")

    def test_high_confidence_with_missing_inputs(self):
        self.assertRejected("bad_high_confidence.json", "cannot be 'high'")

    def test_disagreement_dropped(self):
        self.assertRejected("bad_disagreement_dropped.json", "disagree")

    def test_template_is_ignored(self):
        names = va.lens_names(self.lenses)
        self.assertNotIn("_TEMPLATE.md", names.values())
        self.assertEqual(len(set(names.values())), 7)

    def test_sentence_counter(self):
        self.assertEqual(va.sentence_count("Inflation is 3.7%. The 10-year yield is 4.84%. Mr. Market is moody."), 3)
        self.assertEqual(va.sentence_count("One, e.g. this. Two"), 2)

    def test_cli_exit_codes(self):
        args = ["--facts", os.path.join(FIX, "facts_offline.json"), "--lenses", self.lenses, "--today", "2026-12-17"]
        with redirect_stdout(io.StringIO()) as out:
            self.assertEqual(va.main([os.path.join(FIX, "good_analysis.json")] + args), 0)
        self.assertIn("VALID", out.getvalue())
        with redirect_stdout(io.StringIO()) as out:
            self.assertEqual(va.main([os.path.join(FIX, "bad_stance.json")] + args), 1)
        self.assertIn("NOT VALID", out.getvalue())

    def test_save_archives_and_never_overwrites(self):
        root = tempfile.mkdtemp(prefix="analyst_save_")
        try:
            os.makedirs(os.path.join(root, "data"))
            os.makedirs(os.path.join(root, "analyst"))
            args = [os.path.join(FIX, "good_analysis.json"), "--facts", os.path.join(FIX, "facts_offline.json"),
                    "--lenses", self.lenses, "--today", "2026-12-17", "--root", root]
            with redirect_stdout(io.StringIO()):
                self.assertEqual(va.main(args + ["--save", "first"]), 0)
                self.assertEqual(va.main(args + ["--save", "second"]), 0)
            hist = sorted(os.listdir(os.path.join(root, "analyst", "history")))
            self.assertEqual(hist, ["2026-12-17-2.json", "2026-12-17.json"])
            self.assertTrue(os.path.exists(os.path.join(root, "data", "analysis.json")))
            with open(os.path.join(root, "analyst", "CHANGELOG.md")) as f:
                self.assertEqual(len(f.read().strip().splitlines()), 2)
            # an invalid file is never saved
            with redirect_stdout(io.StringIO()):
                self.assertEqual(va.main([os.path.join(FIX, "bad_stance.json")] + args[1:] + ["--save"]), 1)
            self.assertEqual(len(os.listdir(os.path.join(root, "analyst", "history"))), 2)
        finally:
            shutil.rmtree(root, ignore_errors=True)


if __name__ == "__main__":
    unittest.main()
