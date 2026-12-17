"""The Merchant's Ledger (TML), formerly PoE2 Appraiser: copy an item in Path of Exile 2 (Ctrl+C) and see what it's
worth on the market. Internal names (the ~/.poe2_appraiser folder, the autostart entry, the package) keep the old name
so installs carry on."""

APP_NAME = "The Merchant's Ledger"
VERSION = "0.5.2"
NOTICE = "This product isn't affiliated with or endorsed by Grinding Gear Games in any way."

# Every version, newest first: (version, date, what changed). The settings window shows it as the update log; the
# first entry's notes are what an update announces (WHATS_NEW).
CHANGELOG = [
    ("0.5.2", "Dec 17 2026", [
        "A new name: PoE2 Appraiser is now The Merchant's Ledger (TML), with a new coin icon and seal. Your settings, "
        "recent checks and saved prices carry over."]),
    ("0.5.1", "Dec 17 2026", [
        "Fixed: with the Ornate frame, clicks in the pop-up didn't work (the close mark, ticks, chips, listings).",
        "Fairer weapon and armour prices: their DPS or defences are compared with items at least about as good as "
        "yours (not up to 20% worse), a fractured or crafted mod matches the same stat on any item, and middling "
        "mods like a weapon's Strength no longer narrow the search.",
        "A lone bargain listing far under the rest no longer sets the price; the pop-up says when one was skipped."]),
    ("0.5.0", "Dec 17 2026", [
        "A new look: five colour themes that each fit together (Vaal Gold, Kalguur Ember, Azmeri Verdant, Wraeclast "
        "Night, Ezomyte Ash), and an Ornate frame in the spirit of PoE2's own screens: gold-trim borders with gem "
        "studs, a rarity-tinted header, gem separators and serif titles. Pick them in Ctrl+Space.",
        "A cleaner pop-up: the verdict is a badge beside the price, the item's DPS or armour are chips you click to "
        "search on, weak mods fold into '+N more', and a gear check is about half as tall.",
        "Truer market-model estimates: it learns from your own price checks how far off its seed was, and corrects "
        "itself every hour (typically within x2 of what you'd see listed).",
        "The pop-up opens on the monitor you're playing on, and fits inside it.",
        "An update log in the settings, a new gem icon, and fixes and polish."]),
    ("0.4.0", "Dec 17 2026", [
        "A market model: every price check saves the listings it sees on your PC, and the app learns what each mod "
        "and pair of mods is worth per item class. It shows what items like yours typically ask, and prices an item "
        "when nothing like it is listed (after about 40 listings of a class).",
        "No more 10-minute trade lockouts: the trade site also blocks about the 11th search in 10 minutes, which it "
        "doesn't announce. The app now stays under that, with a countdown of up to 2 minutes, and learns a tighter "
        "limit if the site ever refuses it.",
        "Updated for 1.0: the mods buyers want per slot (trap, melee, minion and attack skill levels, mana on kill "
        "jewels, chaos resistance, armour applying to elemental damage on boots), checked against real listings.",
        "Sanctified, Twice Corrupted, Vaal-cultivated and unrevealed-mod items are recognised, shown as badges and "
        "compared only with items like them.",
        "Fixes and polish."]),
    ("0.3.0", "Dec 16 2026", [
        "Mod tiers count: each mod shows its tier (hover for 'tier X of Y'), and the mods buyers want for each slot "
        "are picked to search on, low tiers and junk left out. Ctrl+Alt+C gives the exact tiers.",
        "No more waiting minutes for the trade site's limit: searches are spaced out a few seconds as you near it, "
        "with a countdown, and run by themselves.",
        "The item's own DPS or armour, evasion and energy shield show in bold under its name.",
        "Truer prices: armour and physical DPS are compared at 20% quality like the trade site does, two or more "
        "resistances are searched as one total, and accuracy, crit and attack speed on gear match the right stat.",
        "Waystones are priced on their tier, item rarity, pack size and drop chance.",
        "The tick boxes stay still while searching, and ticking waits 1.5 s (or your setting) so several ticks cost "
        "one search.",
        "Tiers for jewels, flasks and charms, and many fixes."]),
    ("0.2.0", "Dec 16 2026", [
        "Prices are the cheapest listing like yours: each mod is searched within a band around your roll, so far "
        "better items no longer inflate the price.",
        "Tick or untick mods in the pop-up, or press Edit values to type your own min and max for any row (like "
        "Exiled Exchange 2), then search again.",
        "Weapons and armour are searched by their own DPS, armour, evasion and energy shield; corrupted and "
        "unidentified items are compared like for like.",
        "The cheapest listings show under the price: click one and the app checks it's still for sale first. Trade "
        "links never expire.",
        "Uniques and currency show where poe2scout's price is heading.",
        "Ctrl+Space opens the settings: league, prices, recent checks, the pop-up's look, Start with Windows.",
        "Far fewer trade searches per check (one for most items), with the searches left shown in the pop-up.",
        "A smoother pop-up and many fixes."]),
    ("0.1.1", "Dec 16 2026", ["The price pop-up shows again: it could stay invisible on some PCs."]),
    ("0.1.0", "Dec 16 2026", [
        "First release: hover an item in the game, press Ctrl+C, and see what it's worth in Exalted, Divine and "
        "Chaos Orbs, and whether to keep it, sell it on the market or vendor it."]),
]
WHATS_NEW = CHANGELOG[0][2]
