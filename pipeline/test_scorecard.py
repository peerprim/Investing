import csv, json, os, tempfile, unittest
import scorecard


class T(unittest.TestCase):
    def test_hit_rate(self):
        tmp = tempfile.mkdtemp()
        os.makedirs(tmp + "/ex")
        rows = [("2026-01-01", "FAKE1", 100), ("2026-01-15", "FAKE1", 112), ("2026-02-15", "FAKE1", 90),
                ("2026-01-01", "FAKE2", 50), ("2026-01-20", "FAKE2", 44), ("2026-02-15", "FAKE2", 45),
                ("2026-01-01", "FAKE3", 10), ("2026-02-15", "FAKE3", 12)]
        with open(tmp + "/p.csv", "w", newline="") as f:
            w = csv.writer(f); w.writerow(["date", "ticker", "close"]); w.writerows(rows)
        def ex(i, tk, **kw):
            m = {"ticker": tk, "direction": "bullish"}; m.update(kw)
            json.dump({"video": {"id": i, "channel": "Fake Chan", "title": "t", "url": "u", "published": "2026-01-01"},
                       "mentions": [m]}, open(f"{tmp}/ex/{i}.json", "w"))
        ex("a", "FAKE1", target=110, entry=100, stop=95)         # hit on Jan 15
        ex("b", "FAKE2", target=60, stop=45)                     # stop touched first -> miss
        ex("c", "FAKE3")                                         # no target, up -> hit
        ex("d", "NOPRICE", target=5)                             # unmeasurable, ignored
        res = scorecard.score(tmp + "/ex", scorecard.load_prices(tmp + "/p.csv"), 30)
        self.assertEqual(res["Fake Chan"]["hits"], 2)
        self.assertEqual(res["Fake Chan"]["misses"], 1)
        self.assertAlmostEqual(res["Fake Chan"]["hit_rate"], 0.667, places=3)


if __name__ == "__main__":
    unittest.main()
