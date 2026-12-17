"""Offline checks for the item reader, the trade query and the verdicts (no network)."""
import os
import tempfile

os.environ["POE2_APPRAISER_HOME"] = tempfile.mkdtemp(prefix="poe2-appraiser-tests-")   # never the player's data
import json
import time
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
WEAPON = """Item Class: Quarterstaves
Rarity: Rare
Storm Pillar
Long Quarterstaff
--------
Quality: +12% (augmented)
Physical Damage: 38-77 (augmented)
Lightning Damage: 5-41 (augmented)
Critical Hit Chance: 10.00%
Attacks per Second: 1.54 (augmented)
--------
Item Level: 52
--------
Adds 9 to 16 Physical Damage
45% increased Physical Damage
10% increased Attack Speed
+80 to Accuracy Rating
+25% to Critical Damage Bonus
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
        q = trade.build_query(item, item["base"], [(sid, *trade.value_band(v, 0.8)) for sid, v in found])["query"]
        self.assertEqual(q["stats"][0]["filters"][0]["value"], {"min": 44, "max": 68})   # 80-120% of 56, outwards
        self.assertEqual(q["stats"][0]["filters"][3]["value"], {"min": -14.4, "max": -9.6})
        self.assertEqual(q["filters"]["misc_filters"]["filters"]["corrupted"], {"option": "false"})

    def test_local_mod_preferred_on_armour(self):
        mod = {"text": "+40 to Evasion Rating", "kind": "explicit", "tier": None}
        self.assertEqual(trade.CATALOG.stat_for(mod, "Boots")[0], "explicit.ev_local")

    def test_sanctified_and_unrevealed_compare_like_for_like(self):
        item = items.parse_item(RARE + "{ Prefix Modifier \"Veiled\" }\nDesecrated Prefix\n--------\nSanctified\n")
        self.assertEqual((item["sanctified"], item["veiled"], len(item["mods"])), (True, 1, 4))
        misc = trade.build_query(item, item["base"])["query"]["filters"]["misc_filters"]["filters"]
        self.assertEqual({k: v["option"] for k, v in misc.items()},
                         {"corrupted": "false", "sanctified": "true", "mirrored": "false", "veiled": "true"})
        vaal = items.parse_item(UNIQUE.replace("--------\n", "--------\n{ Vaal Unique Modifier — Gem }\n"
                                                             "+1 to Level of all Skills\n--------\n", 1))
        self.assertTrue(vaal["mutated"])
        misc = trade.build_query(vaal, vaal["base"])["query"]["filters"]["misc_filters"]["filters"]
        self.assertEqual(misc["mutated"]["option"], "true")
        twice = items.parse_item(RARE + "--------\nTwice Corrupted\n")
        misc = trade.build_query(twice, twice["base"])["query"]["filters"]["misc_filters"]["filters"]
        self.assertEqual((misc["corrupted"]["option"], misc["twice_corrupted"]["option"]), ("true", "true"))

    def test_waystone_prices_on_its_bonuses(self):
        text = ("Item Class: Waystones\nRarity: Rare\nDread Haven\nWaystone (Tier 15)\n--------\nWaystone Tier: 15\n"
                "Revives Available: 1\nItem Rarity: +24% (augmented)\nPack Size: +14% (augmented)\n"
                "Waystone Drop Chance: +55% (augmented)\n--------\nItem Level: 79\n--------\n"
                "+32% to Fire Resistance\n")       # stands in for a monster mod: one the catalog knows
        item = items.parse_item(text)
        self.assertEqual(item["props"], {"iir": 24, "packsize": 14, "bonus": 55})
        mods = trade.mod_list(item)
        self.assertEqual([mods[i]["text"] for i in sorted(trade.default_choice(item, mods))],
                         ["Item Rarity 24%", "Pack Size 14%", "Waystone Drop Chance 55%"])   # not the mod
        q = trade.build_query(item, item["base"], [("prop.iir", 19, 29), ("prop.bonus", 44, 66)])["query"]
        self.assertEqual(q["filters"]["map_filters"]["filters"],
                         {"map_tier": {"min": 15, "max": 15}, "map_iir": {"min": 19, "max": 29},
                          "map_bonus": {"min": 44, "max": 66}})
        self.assertNotIn("equipment_filters", q["filters"])

    def test_sceptre_spirit_mod_is_inside_its_spirit(self):
        trade.CATALOG.stats.update({"# to spirit (local)": {"explicit": "explicit.spirit_local"}})
        item = items.parse_item("Item Class: Sceptres\nRarity: Rare\nDoom Twig\nRattling Sceptre\n--------\n"
                                "Spirit: 100\n--------\nItem Level: 60\n--------\n+40 to Spirit\n+56 to maximum Life\n")
        mods = trade.mod_list(item)
        self.assertEqual([mods[i]["text"] for i in sorted(trade.default_choice(item, mods))],
                         ["Spirit 100", "+56 to maximum Life"])

    def test_resistances_search_as_one_total(self):
        trade.CATALOG.stats.update({"#% to cold resistance": {"explicit": "explicit.cold"},
                                    "#% to all elemental resistances": {"explicit": "explicit.allres"}})
        item = items.parse_item(RARE.replace("+32% to Fire Resistance", "+32% to Fire Resistance\n"
                                             "+28% to Cold Resistance\n+5% to all Elemental Resistances"))
        mods = trade.mod_list(item)
        texts = [m["text"] for m in mods]
        self.assertEqual(texts[3], "+75% total Elemental Resistance (fire, cold, all)")   # 32 + 28 + 3 x 5
        self.assertEqual(mods[3]["stat"], ("pseudo.pseudo_total_elemental_resistance", 75))
        self.assertNotIn("+28% to Cold Resistance", texts)
        self.assertIn(3, trade.default_choice(item, mods))
        one = trade.mod_list(items.parse_item(RARE))                # a single resistance stays itself
        self.assertIn("+32% to Fire Resistance", [m["text"] for m in one])

    def test_local_stats_match_the_site(self):
        """Real listings: accuracy and crit are local only on weapons; of two stats with one text, the first is
        global."""
        site = {"result": [{"id": "explicit", "entries": [
            {"id": "explicit.acc", "text": "# to Accuracy Rating"},
            {"id": "explicit.acc_local", "text": "# to Accuracy Rating (Local)"},
            {"id": "explicit.crit", "text": "#% increased Critical Hit Chance"},
            {"id": "explicit.crit_local", "text": "#% increased Critical Hit Chance"}]}]}
        old = trade.net.cached_json
        trade.net.cached_json = lambda url, name, age: (site if "stats" in url else {"result": []}, 0)
        try:
            trade.CATALOG.stats = {}
            trade.CATALOG.load()
        finally:
            trade.net.cached_json = old
        acc = {"text": "+66 to Accuracy Rating", "kind": "explicit"}
        crit = {"text": "20% increased Critical Hit Chance", "kind": "explicit"}
        self.assertEqual([trade.CATALOG.stat_for(m, "Gloves")[0] for m in (acc, crit)],
                         ["explicit.acc", "explicit.crit"])
        self.assertEqual([trade.CATALOG.stat_for(m, "Daggers")[0] for m in (acc, crit)],
                         ["explicit.acc_local", "explicit.crit_local"])

    def test_currency_keep(self):
        item = items.parse_item(CURRENCY)
        self.assertEqual(item["stack"], 3)

        class FakeScout:
            def rates(self):
                return {"exalted": 1.0, "divine": 175.0, "chaos": 6.7}

            def find(self, it):
                return {"ItemId": 1, "CurrentPrice": 175.0}

            def history(self, league, item_id):
                return []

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

    def test_market_database_records_listings(self):
        from appraiser import market
        self.assertEqual([market.class_key(c) for c in ("Quarterstaves", "Quarterstaff", "Foci", "[Dagger]",
                                                        "Body Armours", "Boots", "Gloves", "Tower Shield",
                                                        "Shields")],
                         ["quarterstaff", "quarterstaff", "focus", "dagger", "body armour", "boot", "glove", "shield",
                          "shield"])
        listing = {"id": "abc", "listing": {"price": {"amount": 2, "currency": "divine"},
                                            "indexed": "2026-12-16T01:00:00Z", "account": {"name": "Someone"}},
                   "item": {"rarity": "Rare", "baseType": "Lattice Sandals", "ilvl": 80, "extended": {"es": 41},
                            "properties": [{"name": "Boots", "values": []}],
                            "explicitMods": [{"description": "+85 to maximum [Life|Life]",
                                              "hash": "stat.explicit.stat_3299347043",
                                              "mods": [{"tier": "P2"}]}],
                            "fracturedMods": ["30% increased Movement Speed"]}}
        market.record("L", [listing, dict(listing, id="cheap", item=dict(listing["item"], rarity="Unique"))],
                      {"divine": 200, "exalted": 1})
        rows = market.rows("L", "Boots")
        self.assertEqual(len(rows), 1)                                 # uniques aren't kept
        r = rows[0]
        self.assertEqual((r["cls"], r["ex"], r["div"], r["props"]), ("boot", 400, 2, {"es": 41}))
        self.assertEqual(r["mods"][0][:4], ["stat_3299347043", 85.0, "explicit", "P2"])
        self.assertEqual(r["mods"][1][2:], ["fractured", "", "30% increased Movement Speed"])
        self.assertNotIn("Someone", json.dumps(r))                     # sellers only as a hash

    def test_price_model_learns_values_and_synergy(self):
        """Made-up boots: price grows with movement speed and life, and more when both are high (synergy)."""
        import math
        import random
        from appraiser import model
        rnd = random.Random(7)
        rows = []
        for i in range(160):
            ms, life = rnd.choice([0, 10, 15, 20, 25, 30, 35]), rnd.randint(0, 120)
            res = rnd.randint(0, 45)
            log_div = -5 + 0.08 * ms + 0.01 * life + 0.002 * ms * life / 10 + rnd.gauss(0, 0.2)
            mods = [m for m in (["stat_ms", ms, "explicit", "", ""], ["stat_life", life, "explicit", "", ""],
                                [model.FIRE, res, "explicit", "", ""]) if m[1]]
            rows.append({"mods": mods, "props": {"ev": 200}, "ilvl": 80, "corrupted": 0, "fractured": 0,
                         "base": "Boots", "div": math.exp(log_div), "indexed": "2026-12-16T00:00:00Z"})
        m = model.Model(rows)
        self.assertLess(m.validate()["blend"], 1.35)               # typically within 35% on unseen boots
        good = {"mods": [["stat_ms", 35, "explicit", "", ""], ["stat_life", 110, "explicit", "", ""]],
                "props": {"ev": 200}, "ilvl": 80, "corrupted": 0, "fractured": 0, "base": "Boots"}
        poor = dict(good, mods=[["stat_ms", 10, "explicit", "", ""], ["stat_life", 20, "explicit", "", ""]])
        self.assertGreater(m.predict_log(good)[0] - m.predict_log(poor)[0], 2)   # far more than e^2 = 7x apart

    def test_model_calibrates_to_the_players_own_checks(self):
        """A seed's even sample prices things higher than the player's own checks show: the shift learns the gap."""
        import math
        import random
        from appraiser import model
        rnd = random.Random(3)

        def row(ms, weight, cheaper=1.0):
            return {"mods": [["stat_ms", ms, "explicit", "", ""]], "props": {}, "ilvl": 80, "corrupted": 0,
                    "fractured": 0, "base": "Boots", "weight": weight, "indexed": "2026-12-16T00:00:00Z",
                    "div": math.exp(-5 + 0.1 * ms + rnd.gauss(0, 0.1)) / cheaper}
        m = model.Model([row(rnd.choice([10, 20, 30]), 50.0) for _ in range(120)])        # a seed
        m.natural = [row(rnd.choice([10, 20, 30]), 1.0, cheaper=4.0) for _ in range(40)]  # own checks: 4x cheaper
        m.seeded, m.league = True, "L"
        own = model.Model([row(rnd.choice([10, 20, 30]), 1.0) for _ in range(60)])        # no seed: own checks only
        own.league = "L"
        m.validate()
        own.validate()
        model.calibrate("L", [m, own])
        test = row(20, 1.0)
        shift = math.exp(-m.offset)
        self.assertGreater(shift, 3.0)                          # the 4x gap, measured on listings it never saw
        self.assertLess(shift, 5.0)
        est = model.estimate(m, test, 1.0)[0]
        self.assertLess(est, math.exp(-5 + 2.0) / 2)            # well under the seed's level
        self.assertEqual(own.offset, 0.0)                       # a natural sample needs no shift...
        self.assertEqual(model.shown_error(own), own.error[own.mode])   # ...and shows its own error
        model._calib.clear()

    def test_limiter_paces_instead_of_locking_out(self):
        """Twenty minutes of asking for a search every second: waits a countdown can show, never past the site's
        limits, published or not."""
        for hidden, longest in (({}, 16), (dict(trade.HIDDEN), 130)):
            lim, now, waits = trade.Limiter(), 1000.0, []
            lim.hidden = hidden
            while now < 2200:
                wait = max(0.0, lim.wait_for("search", now))
                waits.append(wait)
                now += wait
                lim.sent["search"].append(now)
                now += 1
            sends = list(lim.sent["search"])
            self.assertEqual(waits[:3], [0.0] * 3)                   # the first few go straight away
            self.assertLess(max(waits), longest)                     # never the ten-minute block
            for hits, period in trade.DEFAULT_RULES["search"] + list(hidden.values()):
                self.assertLess(max(sum(1 for s in sends if t - period < s <= t) for t in sends), hits)

    def test_limiter_learns_a_rule_the_site_doesnt_publish(self):
        lim = trade.Limiter()
        now = time.monotonic()
        lim.sent["search"].extend([now - 300 + i * 30 for i in range(8)])     # 8 searches, then a refusal
        lim.learn_hidden("search", 600, {"Retry-After": "600"})
        self.assertEqual(lim.hidden["search"], (7, 600))
        self.assertEqual(trade.Limiter().hidden["search"], (7, 600))           # remembered after a restart
        lim = trade.Limiter()                    # two own searches, but the site counted 9: another program searched
        lim.hidden = {}
        lim.sent["search"].extend([now - 20, now - 10])
        lim.state["search"] = (now - 15, [(30, 300, 9)])
        lim.learn_hidden("search", 600, {})
        self.assertEqual(lim.hidden["search"], (9, 600))
        lim.hidden = {}
        lim.state = {}
        lim.learn_hidden("search", 600, {})      # only our 2: a block already running, nothing to learn
        self.assertNotIn("search", lim.hidden)
        trade.store.save("trade-limits.json", {})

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
        self.assertEqual(mods[0]["text"], "Evasion 96")                 # the item's own number comes first
        self.assertEqual(mods[1]["text"], "+76 to maximum Life")
        self.assertEqual(mods[1]["stat"], ("explicit.life", 76.0))
        self.assertEqual(len(mods), 4)
        self.assertTrue(item["fractured"])

    def test_built_in_mods_start_unticked(self):
        mods = [{"stat": ("a", 1), "kind": "implicit"}, {"stat": ("b", 1), "kind": "explicit"},
                {"stat": None, "kind": "explicit"}, {"stat": ("c", 1), "kind": "fractured"}]
        self.assertEqual(trade.default_choice({"rarity": "Rare", "props": {}}, mods), {1, 3})
        self.assertEqual(trade.default_choice({"rarity": "Unique", "props": {}}, mods), set())

    def test_a_lone_bargain_isnt_the_market(self):
        self.assertEqual(trade.estimate([7.4] + [22.2] * 8 + [29.5]), 22.2)   # the real sword's listings
        self.assertEqual(trade.estimate([3, 3, 4, 5, 5]), 3)                   # a steady floor stays the floor
        self.assertEqual(trade.estimate([2, 40]), 2)                           # too few to call one a bargain
        self.assertIsNone(trade.estimate([]))

    def test_the_sword_case(self):
        """A real sword (2026-12-17): its fractured T4 Strength was ticked and searched as fractured, which found only
        four crafting bases at 2-18 div. A neutral middling mod stays unticked; a required fractured or crafted mod
        matches its stat however it got there."""
        neutral_t4 = {"stat": ("fractured.stat_4080418644", 24), "kind": "fractured", "weight": 0, "tier": (4, 8)}
        self.assertFalse(trade.adds_value(neutral_t4))
        self.assertTrue(trade.adds_value(dict(neutral_t4, tier=(1, 8))))
        item = items.parse_item(RARE)
        q = trade.build_query(item, item["base"], [("explicit.life", 50, 60), ("fractured.stat_9", 20, 30)])["query"]
        self.assertEqual(q["stats"][0], {"type": "and", "filters": [{"id": "explicit.life", "value": {"min": 50,
                                                                                                   "max": 60}}]})
        self.assertEqual(q["stats"][1], {"type": "count", "value": {"min": 1}, "filters": [
            {"id": "explicit.stat_9", "value": {"min": 20, "max": 30}},
            {"id": "fractured.stat_9", "value": {"min": 20, "max": 30}}]})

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
            groups = sent[0][1]["query"]["stats"]
            searched = {f["id"] for g in groups for f in g["filters"]}
            self.assertEqual(searched, {"explicit.ms", "explicit.life", "explicit.fire"})   # not the junk one
            self.assertEqual([g["type"] for g in groups], ["and"])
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

            def history(self, league, item_id):
                return [("2026-12-15T10:00:00Z", 17.0, 5), ("2026-12-14T10:00:00Z", 20.0, 5)]
        real, trade.price_item = trade.price_item, lambda *a: self.fail("searched the trade site")
        try:
            out = appraise.appraise(item, "L", FakeScout(), {})
        finally:
            trade.price_item = real
        self.assertEqual((out["value"], out["source"], out["can_go_live"]), (17.0, "poe2scout", True))
        self.assertEqual(out["trend"], (-15, "24 h"))

    def test_model_prices_a_rare_nothing_like_it_is_listed(self):
        from appraiser import market, model
        db = market.connect()
        with db:                                   # 60 made-up boots: price set by movement speed (MS stat id)
            for i in range(60):
                ms = 5 + (i % 7) * 5
                mods = json.dumps([["stat_2250533757", ms, "explicit", "P1", ""], ["stat_3299347043", 50, "explicit",
                                                                                     "P1", ""]])
                div = 0.005 * 2 ** (ms / 5)
                db.execute("INSERT OR REPLACE INTO listing VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                           ("b%d" % i, "M", "boot", "Leatherbound Boots", 80, 0, 0, 0, "{}", mods, div, "divine",
                            div * 200, div, "2026-12-16T00:00:00Z", "x", 0, 0, 1.0))
        db.close()
        model._models.clear()
        trade.CATALOG.stats.update({"#% increased movement speed": {"explicit": "explicit.stat_2250533757"},
                                    "# to maximum life": {"explicit": "explicit.stat_3299347043"}})
        item = items.parse_item(RARE)                       # 30% movement speed: worth 0.005 x 2^6 = 0.32 div

        class FakeScout:
            def rates(self):
                return {"exalted": 1.0, "divine": 200.0}

            def find(self, it):
                return None
        real, trade.price_item = trade.price_item, lambda *a: {"total": 0, "rows": [], "prices": [], "searched": "x",
                                                              "link": "l", "query_id": "q", "mods": [], "chosen": set(),
                                                              "filters": {}}
        try:
            out = appraise.appraise(item, "M", FakeScout(), {})
        finally:
            trade.price_item = real
        self.assertEqual(out["source"], "model")
        self.assertGreater(out["value"], 64 * 0.5)           # 0.32 div = 64 ex, within the model's error
        self.assertLess(out["value"], 64 * 2)
        self.assertIn("Estimated from 60 boots listings", " ".join(out["lines"]))

    def test_every_click_reaches_its_target(self):
        """No decoration (the Ornate frame's border, studs, plates) may sit over a clickable thing and take its click:
        0.5.0's inner border did, and the close mark, ticks and chips stopped working. Drawn, never shown."""
        import tkinter as tk
        from appraiser import ui

        class Win:
            def cursor(self):
                return (-3000, 300)

            def work_area(self, x, y):
                return (-4000, 0, -3000, 1440)
        trade.CATALOG.stats.update({"# to maximum life": {"explicit": "explicit.life"},
                                    "#% increased movement speed": {"explicit": "explicit.ms"}})
        item = items.parse_item(RARE)
        mods = trade.mod_list(item)
        r = {"item": item, "league": "L", "money": "8 ex", "verdict": ("market", "Sell it: x"), "lines": [],
             "error": None, "mods": mods, "chosen": {0}, "rows": [{"ex": 8.0, "price": "8 exalted", "seller": "a",
                                                                   "when": "1h"}],
             "total": 1, "link": "x", "source": "trade"}
        try:
            root = tk.Tk()
        except tk.TclError:
            self.skipTest("no display")
        root.withdraw()
        try:
            for frame in ("Ornate", "Clean"):
                p = ui.Popup(root, Win(), {"frame": frame})
                p.r, p.on_search = r, lambda *a: None
                p.draw(item, r)
                c = p.c
                targets = [t for i in c.find_all() for t in c.gettags(i)
                           if t == "close" or t == "go" or t == "edit" or t.startswith(("chip", "mod", "listing"))]
                self.assertIn("close", targets)
                for tag in set(targets):
                    x0, y0, x1, y1 = c.bbox(tag)
                    cx, cy = (x0 + x1) / 2, (y0 + y1) / 2
                    under = c.find_overlapping(cx - 1, cy - 1, cx + 1, cy + 1)        # in drawing order
                    mine = max(n for n, i in enumerate(under) if tag in c.gettags(i))
                    above = [i for i in under[mine + 1:] if c.itemcget(i, "state") != "disabled"]
                    self.assertEqual(above, [], "%s frame: %s is covered by %s" % (
                        frame, tag, [c.gettags(i) for i in above]))
                p.top.destroy()
        finally:
            root.destroy()

    def test_popup_stays_on_the_cursors_monitor(self):
        from appraiser import ui
        main, portrait = (0, 0, 2560, 1440), (2560, -487, 3640, 1433)   # a real two-monitor desk
        self.assertEqual(ui.place((500, 400), 350, 600, main), (528, 340))         # right of the cursor
        self.assertEqual(ui.place((2400, 400), 350, 600, main), (2022, 340))       # no room: left of it
        self.assertEqual(ui.place((3000, -300), 350, 600, portrait), (3028, -360))  # above the main screen's top
        x, y = ui.place((3500, -450), 350, 600, portrait)                         # top corner of the portrait one
        self.assertTrue(2560 <= x and x + 350 <= 3640 and -487 <= y)
        x, y = ui.place((3000, 1400), 350, 600, portrait)                         # its bottom: lifted to fit
        self.assertEqual(y, 1433 - 600 - 10)

    def test_the_tml_coin(self):
        from appraiser.mark import Coin
        gold = (233, 208, 143)
        coin = Coin(64, (14, 12, 9), (201, 163, 91), gold, (255, 246, 218))
        self.assertIsNone(coin.colour(1, 1))                          # outside the coin: transparent
        self.assertGreater(sum(coin.colour(29, 32)), 450)             # the M's thick diagonal: bright gold
        self.assertLess(sum(coin.colour(32, 20.5)), 150)              # the field between rule and letters: dark
        self.assertTrue(coin.png().startswith(b"\x89PNG"))
        self.assertTrue(Coin(16, "#0e0c09", "#c9a35b", "#e9d08f", "#fff6da").png().startswith(b"\x89PNG"))

    def test_themes_and_changelog(self):
        import appraiser
        from appraiser import ui
        self.assertEqual(appraiser.CHANGELOG[0][0], appraiser.VERSION)     # the log's top entry is this version
        self.assertIs(appraiser.WHATS_NEW, appraiser.CHANGELOG[0][2])
        self.assertEqual(ui.theme_name({"theme": "Teal"}), "Wraeclast Night")   # a choice saved before 0.5
        self.assertEqual(ui.theme_name({"theme": "Nope"}), ui.DEFAULT_THEME)
        for name, t in ui.THEMES.items():
            acc, acc2 = ui.accent({"theme": name})
            self.assertEqual((ui.BG, ui.VERDICT["market"], acc), (t["bg"], t["good"], t["acc"]))
            self.assertEqual(set(t), set(ui.THEMES[ui.DEFAULT_THEME]))          # every scheme sets every colour
        ui.accent({})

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

    def test_weapon_dps_replaces_the_damage_mods_inside_it(self):
        item = items.parse_item(WEAPON)
        self.assertEqual(item["props"], {"pdps": 88.5, "edps": 35.4, "dps": 123.9})
        from appraiser import ui
        self.assertEqual(ui.item_totals(item["props"]), "123.9 DPS  ·  88.5 physical  ·  35.4 elemental")
        self.assertEqual(ui.item_totals({"ar": 120, "block": 25}), "Armour 120  ·  Block 25%")
        trade.CATALOG.stats.update({"adds # to # physical damage": {"explicit": "explicit.adds_phys"},
                                    "# to accuracy rating (local)": {"explicit": "explicit.acc"},
                                    "#% to critical damage bonus": {"explicit": "explicit.critdmg"}})
        mods = trade.mod_list(item)
        picked = {mods[i]["text"] for i in trade.default_choice(item, mods)}
        # the DPS that matters and the top-tier crit; not the damage mods inside the DPS, not low-tier accuracy
        self.assertEqual(picked, {"Physical DPS 88.5", "+25% to Critical Damage Bonus"})
        tiers = {m["text"]: m["tier"] for m in mods}
        self.assertEqual(tiers["+80 to Accuracy Rating"], (7, 9))
        self.assertEqual(tiers["+25% to Critical Damage Bonus"], (1, 6))
        q = trade.build_query(item, item["base"], [("prop.pdps", 71, 106)])["query"]
        # the site files physical DPS at 20% quality: this 12% staff's numbers x 120/112, rounded outwards
        self.assertEqual(q["filters"]["equipment_filters"]["filters"]["pdps"], {"min": 76, "max": 114})
        half = {"quality": 0, "props": {"pdps": 100, "edps": 100, "dps": 200}}   # only the physical half grows
        self.assertEqual([trade.at_full_quality(half, k) for k in ("es", "dps", "edps")], [1.2, 1.1, 1])

    def test_weapon_widens_to_its_own_numbers(self):
        item = items.parse_item(WEAPON)
        trade.CATALOG.stats.update({"#% to critical damage bonus": {"explicit": "explicit.critdmg"}})
        trade.CATALOG.bases = ["Long Quarterstaff"]
        bodies = []

        def fake_call(policy, url, body=None):
            if policy == "search":
                bodies.append(body)
                return {"id": "q", "total": 0 if len(bodies) == 1 else 1, "result": ["a"]}
            return {"result": [{"id": "a", "listing": {"price": {"amount": 1, "currency": "exalted"}}}]}
        real, trade.call = trade.call, fake_call
        trade._cache.clear()
        try:
            r = trade.price_item(item, "L", {"exalted": 1.0})
        finally:
            trade.call, trade.CATALOG.bases = real, []
            trade._cache.clear()
        self.assertEqual(len(bodies), 2)
        self.assertIn("stats", bodies[0]["query"])                       # first: DPS and the mods
        self.assertNotIn("stats", bodies[1]["query"])                    # then: just its DPS, a little looser
        # at least about as good: 92.5-137.5% of 88.5, at 20% quality
        self.assertEqual(bodies[1]["query"]["filters"]["equipment_filters"]["filters"]["pdps"], {"min": 86, "max": 131})
        self.assertEqual(r["prices"], [1.0])

    def test_band_always_holds_the_roll(self):
        for value in (25.5, 24.5, 56, -12, 88.5, 14.4, 3, 0.15, -0.5, 1000.5):
            for ratio in (0.6, 0.8, 0.9, 1.0):
                lo, hi = trade.value_band(value, ratio)
                self.assertTrue(lo <= value <= hi, (value, ratio, lo, hi))

    def test_tiers_and_what_buyers_want(self):
        from appraiser import values
        boots = {"cls": "Boots", "props": {}}
        self.assertEqual(values.tier("Laced Boots", "35% increased Movement Speed"), (1, 6))
        self.assertEqual(values.tier("Laced Boots", "15% increased Movement Speed"), (5, 6))
        self.assertEqual(values.tier("Laced Boots", "15% increased Movement Speed", given=2), (2, 6))   # the game's
        low_ms = {"kind": "explicit", "weight": values.weight(boots, "15% increased Movement Speed"), "tier": (5, 6)}
        low_life = {"kind": "explicit", "weight": values.weight(boots, "+12 to maximum Life"), "tier": (8, 9)}
        good_res = {"kind": "explicit", "weight": 1, "tier": (3, 8)}
        light = {"kind": "explicit", "weight": values.weight(boots, "10% increased Light Radius"), "tier": (1, 3)}
        self.assertEqual([trade.adds_value(m) for m in (low_ms, low_life, good_res, light)],
                         [True, False, True, False])
        q = trade.build_query({"rarity": "Rare", "unid": False, "ilvl": 80, "gem_level": None, "tier": None,
                               "mods": [1], "stack": None, "corrupted": False},
                              "Laced Boots", [("ms", 30, 40, True), ("life", 50, 70, False), ("fire", 20, 30, False),
                                              ("cold", 20, 30, False)], count=2)["query"]
        self.assertEqual([(g["type"], [f["id"] for f in g["filters"]]) for g in q["stats"]],
                         [("and", ["ms"]), ("count", ["life", "fire", "cold"])])
        self.assertEqual(q["stats"][1]["value"], {"min": 2})

    def test_jewel_and_flask_tiers_stay_in_their_family(self):
        from appraiser import values
        self.assertEqual(values.tier("Ruby", "14% increased Fire Damage"), (1, 1))
        self.assertIsNone(values.grade((1, 1)))                          # a single tier says nothing
        self.assertEqual(values.tier("Ultimate Life Flask", "Gains 0.15 Charges per Second"), (3, 3))
        self.assertIsNone(values.tier("Laced Boots", "45% increased Amount Recovered"))   # a flask mod, not gear

    def test_tiers_match_real_trade_listings(self):
        """Lines and tiers from real listed items (the trade site's own tier labels, 2026-12-16)."""
        from appraiser import values
        ring = ["12% increased Mana Regeneration Rate", "5% increased Light Radius", "+20% to Cold Resistance"]
        self.assertEqual(values.tier("Iron Ring", ring[0], lines=ring), (3, 3))   # "of Warmth": a two-stat mod, S3
        self.assertEqual(values.tier("Iron Ring", ring[0], lines=ring[:1]), (6, 6))   # alone: the plain mod
        self.assertEqual(values.tier("Amethyst Ring", "Adds 4 to 8 Physical Damage to Attacks"), (7, 9))   # P7
        gloves = ["22% increased Armour and Evasion", "+21 to maximum Life"]
        self.assertEqual(values.tier("Plate Gauntlets", gloves[1], lines=gloves)[0], 4)   # "Brute's" P4
        self.assertEqual(values.tier("Lattice Sandals", "27% increased Energy Shield"), (6, 7))   # "Strong-Willed" P6

    def test_review_fixes_for_tiers(self):
        from appraiser import values
        self.assertIsNone(values.grade((4, None)))                       # printed tier, no table: not "low"
        self.assertEqual(values.grade((2, None)), "top")
        self.assertEqual(values.weight({"cls": "Boots", "props": {}}, "+3 Life Regeneration per second"), -1)
        ring = items.parse_item("Item Class: Rings\nRarity: Rare\nX\nGold Ring\n--------\nItem Level: 80\n--------\n"
                                "15% increased Rarity of Items found (implicit)\n--------\n+30% to Fire Resistance\n")
        trade.CATALOG.stats.update({"#% increased rarity of items found": {"implicit": "implicit.rar"}})
        mods = trade.mod_list(ring)
        self.assertIsNone(mods[0]["tier"])                               # built-in mods get no tier

    def test_links_carry_the_search(self):
        body = {"query": {"name": "Goldrim"}, "sort": {"price": "asc"}}
        url = trade.link("Conquerors of Wraeclast", body)
        self.assertTrue(url.startswith(trade.SITE + "/trade2/search/poe2/Conquerors%20of%20Wraeclast?q=%7B"))
        from urllib.parse import unquote
        self.assertEqual(json.loads(unquote(url.split("?q=")[1])), body)

    def test_still_listed(self):
        real = trade.call
        try:
            trade.call = lambda *a: {"result": [None]}
            self.assertFalse(trade.still_listed("abc", "q"))
            trade.call = lambda *a: {"result": [{"id": "abc"}]}
            self.assertTrue(trade.still_listed("abc", "q"))
            trade.call = lambda *a: (_ for _ in ()).throw(trade.Busy(5))
            self.assertIsNone(trade.still_listed("abc", "q"))
        finally:
            trade.call = real

    def test_trend(self):
        hist = [("2026-12-15T21:47:44.11Z", 205.87, 1), ("2026-12-15T15:47:44Z", 214.57, 1),
                ("2026-12-15T10:47:44Z", 169.78, 1)]
        self.assertEqual(appraise.trend(hist), (21, "11 h"))
        self.assertEqual(appraise.trend([("2026-12-14T23:47:45Z", 16.92, 1), ("2026-12-11T23:47:45Z", 15, 1)]),
                         (13, "3 days"))
        self.assertIsNone(appraise.trend([("2026-12-14T23:47:45Z", 16.92, 1)]))

    def test_not_an_item(self):
        self.assertIsNone(items.parse_item("hello"))


if __name__ == "__main__":
    unittest.main()
