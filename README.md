# PoE2 Appraiser

Hover an item in Path of Exile 2, press **Ctrl+C**, and a small pop-up next to the mouse tells you what it's worth
in Exalted Orbs, Divine Orbs and Chaos Orbs, and what to do with it:

- **Sell it on the market**: it's worth at least your "worth selling" price (3 Exalted unless you change it).
- **Vendor it**: cheaper than that, not worth the time to list.
- **Keep it**: currency. Trade it on the in-game Currency Exchange if you don't need it.

## Where prices come from

- **Live listings on the official trade site** (Instant Buyout only). Uniques are searched by name; rares and magic
  items by their base type and mods. If too few items match, the search is widened step by step (fewer mods, lower
  rolls). The price shown is the middle of the cheapest listings, ignoring one suspiciously cheap one.
- **[poe2scout](https://poe2scout.com)** for currency, gems, runes and other stackables, for exchange rates, and,
  when nothing is listed right now, for what the item sold for before.

Right-click the tray icon to pick the league, set the "worth selling" price, open the last search on the trade site,
or check for updates. Updates are signed and install themselves at the next start.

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
