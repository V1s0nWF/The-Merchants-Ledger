"""Offline checks for the item reader, the trade query and the verdicts (no network)."""
import os
import tempfile

os.environ["POE2_APPRAISER_HOME"] = tempfile.mkdtemp(prefix="poe2-appraiser-tests-")   # never the player's data
import unittest

from appraiser import appraise, items, trade

RARE = """Item Class: Boots
Rarity: Rare
Gale Stride
Leatherbound Boots
--------
Evasion Rating: 96
--------
Requirements:
Level: 45
--------
Item Level: 70
--------
+56(50-59) to maximum Life
30% increased Movement Speed
+32% to Fire Resistance
12% reduced Attribute Requirements
"""
CURRENCY = """Item Class: Stackable Currency
Rarity: Currency
Divine Orb
--------
Stack Size: 3/20
--------
Randomises the numeric values of the random modifiers on an item
"""
UNIQUE = """Item Class: Helmets
Rarity: Unique
Goldrim
Felt Cap
--------
Evasion Rating: 30
--------
Item Level: 50
--------
+33% to all Elemental Resistances
--------
No metal slips as easily
"""


class Engine(unittest.TestCase):
    def setUp(self):
        cat = trade.CATALOG
        cat.stats = {"# to maximum life": {"explicit": "explicit.life"},
                     "#% increased movement speed": {"explicit": "explicit.ms"},
                     "#% to fire resistance": {"explicit": "explicit.fire"},
                     "#% increased attribute requirements": {"explicit": "explicit.attr"},
                     "# to evasion rating (local)": {"explicit": "explicit.ev_local"}}

    def test_rare_parse_and_stats(self):
        item = items.parse_item(RARE)
        self.assertEqual((item["rarity"], item["name"], item["base"], item["ilvl"]),
                         ("Rare", "Gale Stride", "Leatherbound Boots", 70))
        self.assertEqual(len(item["mods"]), 4)
        found = [trade.CATALOG.stat_for(m, item["cls"]) for m in item["mods"]]
        self.assertEqual(found[0], ("explicit.life", 56.0))
        self.assertEqual(found[3], ("explicit.attr", -12.0))       # reduced counts as negative increased
        q = trade.build_query(item, item["base"], found, None, 0.8)["query"]
        self.assertEqual(q["stats"][0]["filters"][0]["value"], {"min": 44.8, "max": 67.2})   # 80-120% of 56
        self.assertEqual(q["stats"][0]["filters"][3]["value"], {"min": -14.4, "max": -9.6})

    def test_local_mod_preferred_on_armour(self):
        mod = {"text": "+40 to Evasion Rating", "kind": "explicit", "tier": None}
        self.assertEqual(trade.CATALOG.stat_for(mod, "Boots")[0], "explicit.ev_local")

    def test_currency_keep(self):
        item = items.parse_item(CURRENCY)
        self.assertEqual(item["stack"], 3)

        class FakeScout:
            def rates(self):
                return {"exalted": 1.0, "divine": 175.0, "chaos": 6.7}

            def find(self, it):
                return {"ItemId": 1, "CurrentPrice": 175.0}

        out = appraise.appraise(item, "L", FakeScout(), {}, use_trade=False)
        self.assertEqual(out["value"], 525.0)
        self.assertEqual(out["verdict"][0], "keep")

    def test_unique_query_and_flavour_text(self):
        item = items.parse_item(UNIQUE)
        self.assertEqual([m["text"] for m in item["mods"]], ["+33% to all Elemental Resistances"])
        q = trade.build_query(item, item["base"])["query"]
        self.assertEqual((q["name"], q["type"]), ("Goldrim", "Felt Cap"))

    def test_estimate_and_verdict(self):
        # the gloves of 2026-12-16: two like them at 2 ex, then better ones; worth 2, not the 12 the median said
        self.assertEqual(trade.estimate([2.0, 2.0, 12.3, 12.3, 18.4, 30.7, 154.9, 154.9, 1394.3]), 2.0)
        self.assertEqual(trade.estimate([4]), 4)
        self.assertIsNone(trade.estimate([]))
        item = items.parse_item(RARE)
        self.assertEqual(appraise.verdict(item, 1.0, 3)[0], "vendor")
        self.assertEqual(appraise.verdict(item, 5.0, 3)[0], "market")
        self.assertEqual(appraise.verdict(item, None, 3)[0], "unknown")

    def test_limiter_learns_and_waits(self):
        lim = trade.Limiter()
        lim.learn("search", {"X-Rate-Limit-Ip": "3:10:60,600:21600:3600"})
        self.assertEqual(lim.rules["search"], [(3, 10)])
        lim.wait_turn("search")
        lim.wait_turn("search")
        with self.assertRaises(trade.Busy):           # a third within 10 s would use the last allowed one
            lim.wait_turn("search", max_wait=1)

    def test_limiter_reads_shared_state(self):
        lim = trade.Limiter()        # other programs on this connection used 4 of 5: wait the 10 s out
        lim.learn("search", {"X-Rate-Limit-Ip": "5:10:60,15:60:300", "X-Rate-Limit-Ip-State": "4:10:0,4:60:0"})
        with self.assertRaises(trade.Busy):
            lim.wait_turn("search", max_wait=1)
        lim = trade.Limiter()        # locked out: wait as long as the site says
        lim.learn("fetch", {"X-Rate-Limit-Ip": "12:4:10", "X-Rate-Limit-Ip-State": "13:4:9"})
        with self.assertRaises(trade.Busy) as e:
            lim.wait_turn("fetch", max_wait=1)
        self.assertGreater(e.exception.seconds, 8)

    def test_same_stat_twice_adds_up(self):
        text = RARE.replace("30% increased Movement Speed", "+20 to maximum Life") + "Fractured Item\n"
        item = items.parse_item(text)
        mods = trade.mod_list(item)
        self.assertEqual(mods[0]["text"], "+76 to maximum Life")
        self.assertEqual(mods[0]["stat"], ("explicit.life", 76.0))
        self.assertEqual(len(mods), 3)
        self.assertTrue(item["fractured"])

    def test_built_in_mods_start_unticked(self):
        mods = [{"stat": ("a", 1), "kind": "implicit"}, {"stat": ("b", 1), "kind": "explicit"},
                {"stat": None, "kind": "explicit"}, {"stat": ("c", 1), "kind": "fractured"}]
        self.assertEqual(trade.default_choice({"rarity": "Rare"}, mods), {1, 3})
        self.assertEqual(trade.default_choice({"rarity": "Unique"}, mods), set())

    def test_one_search_for_most_rares_and_cache(self):
        item = items.parse_item(RARE)
        trade.CATALOG.bases = ["Leatherbound Boots"]
        sent = []

        def fake_call(policy, url, body=None):
            sent.append((policy, body))
            if policy == "search":
                return {"id": "q1", "total": 2, "result": ["a", "b"]}
            return {"result": [{"listing": {"price": {"amount": 4, "currency": "exalted"}}}]}
        real, trade.call = trade.call, fake_call
        trade._cache.clear()
        try:
            r = trade.price_item(item, "L", {"exalted": 1.0})
            self.assertEqual([p for p, _ in sent], ["search", "fetch"])            # one search, not three
            group = sent[0][1]["query"]["stats"][0]
            self.assertEqual((group["type"], group["value"]), ("count", {"min": 3}))  # any 3 of its 4 mods
            self.assertEqual(r["prices"], [4.0])
            trade.price_item(item, "L", {"exalted": 1.0})
            self.assertEqual(len(sent), 2)                                          # the same search: from cache
        finally:
            trade.call = real
            trade._cache.clear()
            trade.CATALOG.bases = []

    def test_budget(self):
        lim = trade.Limiter()
        self.assertIsNone(lim.budget())
        lim.learn("search", {"X-Rate-Limit-Ip": "5:10:60,15:60:300", "X-Rate-Limit-Ip-State": "1:10:0,12:60:0"})
        self.assertEqual(lim.budget(), (3, 15, 60))                   # the minute rule is the tight one

    def test_unique_uses_poe2scout_without_a_search(self):
        item = items.parse_item(UNIQUE)

        class FakeScout:
            def rates(self):
                return {"exalted": 1.0}

            def find(self, it):
                return {"ItemId": 1, "CurrentPrice": 17.0}
        real, trade.price_item = trade.price_item, lambda *a: self.fail("searched the trade site")
        try:
            out = appraise.appraise(item, "L", FakeScout(), {})
        finally:
            trade.price_item = real
        self.assertEqual((out["value"], out["source"], out["can_go_live"]), (17.0, "poe2scout", True))

    def test_money_reads_naturally(self):
        self.assertEqual([appraise.fmt(n) for n in (1.0, 2.5, 0.5, 0.35, 12.4, 155.2)],
                         ["1", "2.5", "0.5", "0.35", "12", "155"])
        self.assertEqual(appraise.money(1.0, {"divine": 175.0, "chaos": 6.1}), "1 ex · 0.16 c")   # 0.006 div: left out

    def test_site_errors_say_what_happened(self):
        real = trade._send
        try:
            trade._send = lambda *a: (400, {}, b'{"error":{"code":2,"message":"Unknown item base type"}}')
            _, err = trade.guarded(trade.call, "data", trade.SITE + "/api/trade2/data/leagues")
            self.assertEqual(err, "Trade site: Unknown item base type")
            trade._send = lambda *a: (429, {"Retry-After": "30"}, b"")
            _, err = trade.guarded(trade.call, "data", trade.SITE + "/api/trade2/data/leagues")
            self.assertIn("try again in 31 s", err)
        finally:
            trade._send = real
            trade.LIMITER.hold_until["data"] = 0.0

    def test_not_an_item(self):
        self.assertIsNone(items.parse_item("hello"))


if __name__ == "__main__":
    unittest.main()
