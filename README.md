# PoE2 Appraiser

Hover an item in Path of Exile 2, press **Ctrl+C**, and a small pop-up next to the mouse tells you what it's worth
in Exalted Orbs, Divine Orbs and Chaos Orbs, and what to do with it:

- **Sell it on the market**: it's worth at least your "worth selling" price (3 Exalted unless you change it).
- **Vendor it**: cheaper than that, not worth the time to list.
- **Keep it**: currency. Trade it on the in-game Currency Exchange if you don't need it.

## Where prices come from

- **Live listings on the official trade site** (Instant Buyout only) for rares and magic items: their base type and
  mods, each within a band around your roll (80-120% by default). One search covers most items (any n-1 of n mods);
  only when nothing turns up does it widen once. The price is the cheapest similar listing: nobody pays more for
  yours than for that. The range listed is shown under it.
- The trade site allows only a few searches a minute for your whole connection (your browser included), so searches
  are saved: identical ones are reused for 15 minutes, uniques use poe2scout's price unless you press **Check live
  listings** or tick a mod, and the pop-up shows how many searches are left.
- **[poe2scout](https://poe2scout.com)** for currency, gems, runes and other stackables, uniques, exchange rates,
  and, when nothing is listed right now, for what the item sold for before.
- **The app's own market model** for rares: every listing a price check fetches is saved on your PC (mods, values,
  tiers, price; sellers only as a short hash). A model per item class learns from them what each mod and pairs of
  mods are worth, in Divine Orbs so the Exalted Orb's inflation doesn't skew it, recent listings counting most. It
  shows as "Market model: items like it ask about X ex" (the typical asking price; the price on top is the
  cheapest similar listing, what you'd undercut to sell fast), and stands in when nothing like your item is listed.
  It needs about 40 listings of a class, across a range of prices, before it gives an estimate. Measured on 2,400
  real listings (Dec 2026): typically within a factor of 2.1-2.9 of the asking price, against 8-10 for a guess.

In the pop-up:

- **The price** is the cheapest similar listing, with a **SELL**, **VENDOR** or **KEEP** badge beside it and, under
  it, what items like yours typically ask (the market model), or where the price is heading. While a search runs or
  waits for the trade site, that line says so.
- **The item's own numbers** (physical/elemental/total DPS, armour, evasion, energy shield, block, Spirit) are chips
  under its name: lit ones are searched, click one to tick or untick it. A weapon is searched by the DPS that
  matters, not the damage mods already inside it.
- **Mods**: click a mod to tick or untick it; the market is checked again with your choice. Junk and low-tier mods
  you haven't ticked fold into a "+N more" row; click it to see them.
- **Tiers and key mods**: each mod shows its tier (T1 is the best roll). The game prints tiers with **Ctrl+Alt+C**;
  for a plain Ctrl+C the app works them out from the game's own mod table. Mods buyers look for on that kind of item
  are starred (movement speed on boots, skill levels on amulets and caster weapons, damage on weapons...), junk is
  marked "low value". The search requires the key mods, uses the other good ones, and leaves out junk and low tiers,
  so a pile of low rolls doesn't look like a valuable item. When nothing like a strong item is listed, it says to
  take a closer look instead of vendoring it.
- **Edit values**: type your own minimum and maximum for any row, like Exiled Exchange 2's filters, then Search
  (Enter) or Cancel (Esc). The pop-up takes the keyboard only while you type, then hands it back to the game.
- Corrupted items are compared with corrupted ones, unidentified with unidentified.
- **Cheapest listed** (3 by default, up to 8 in the settings): the cheapest listings like yours. Click one and the app first checks it's still for sale
  (it's marked SOLD if not), then opens the search. **Open on trade site** links carry the search itself, so they
  never expire.
- It hides after a few seconds, but stays while the mouse is on it.

**Ctrl+Space** in the game (or Settings in the tray menu) opens the settings: your **recent checks** (click one to
open its search), league, "worth selling" price, how closely rolls must match, how many listings to show, how long
the pop-up stays, size, opacity, **Start with Windows**, and the **update log** (every version's changes). Five
**themes**, each a whole colour scheme made to fit together: Vaal Gold (warm black and bronze, like the game's stash
and tooltips), Kalguur Ember, Azmeri Verdant, Wraeclast Night and Ezomyte Ash. The **Ornate** frame adds gold-trim
borders with gem studs, a rarity-tinted header, gem separators and serif titles, in the spirit of PoE2's own screens
(drawn by the app, not taken from the game); **Clean** keeps it plain.
Updates are signed and install themselves at the next start.

## Fair play

The app never touches the game: no memory reading, no injected code, no packet reading, and it never presses keys
or moves the mouse. It reads the clipboard only after you copy an item yourself, once per copy. Trade-site requests
stay inside the limits the site states with every answer.

This product isn't affiliated with or endorsed by Grinding Gear Games in any way.

## Run from source

Python 3.11+ on Windows, standard library only:

    pyw -3 poe2_appraiser.py
    py -3 poe2_appraiser.py --check item.txt     # price an item saved as text, without the game
    py -3 -m unittest discover -s tests
