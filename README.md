<p align="center"><img src="docs/banner.png" alt="The Merchant's Ledger (TML): a price checker for Path of Exile 2"></p>

<p align="center">
  Hover an item, press <b>Ctrl+C</b>, and see what it's worth, and whether to sell it, vendor it or keep it.
</p>

<p align="center">
  <a href="https://github.com/V1s0nWF/the-merchants-ledger/raw/main/download/TheMerchantsLedger-windows.zip"><img alt="Download for Windows" src="https://img.shields.io/badge/Download_for_Windows-16_MB-c9a35b?style=for-the-badge&logo=windows&logoColor=white"></a>
  <br>
  <a href="https://github.com/V1s0nWF/the-merchants-ledger/releases/latest"><img alt="Latest release" src="https://img.shields.io/github/v/release/V1s0nWF/the-merchants-ledger?label=latest&color=7d715d"></a>
  &nbsp;Windows 10 and 11 · free · nothing to install · updates itself
  <br><sub>Formerly PoE2 Appraiser: if you have it, it updates to the new name by itself.</sub>
</p>

<p align="center"><img src="docs/popup.png" alt="The price pop-up for a pair of boots" width="350"></p>

## Get started

1. **Download** [TheMerchantsLedger-windows.zip](https://github.com/V1s0nWF/the-merchants-ledger/raw/main/download/TheMerchantsLedger-windows.zip) and unzip it anywhere.
2. **Run** `The Merchants Ledger.exe`. It sits in the tray, at the bottom right of the taskbar.
3. **In the game**, hover an item and press **Ctrl+C**. The price pops up next to the mouse.

**Ctrl+Space** in the game opens the settings. If Windows shows "Windows protected your PC" the first time, click
**More info**, then **Run anyway**. The app isn't signed with a paid certificate, so Windows doesn't know it yet.

## What the pop-up shows

| On the pop-up | What it tells you |
|---|---|
| **The price** | The cheapest item like yours for sale right now, in Exalted, Divine and Chaos Orbs. |
| **A verdict** | **SELL** it, **VENDOR** it (worth less than 3 Exalted, or your own limit), or **KEEP** it (currency). |
| **What items like it ask** | The app's own market model, from the listings it has seen. |
| **Its mods and tiers** | Click a mod to search with or without it. **Edit values** lets you type your own min and max. Ctrl+Alt+C gives the game's exact tiers. |
| **The cheapest listings** | Click one: the app checks it's still for sale, then opens the trade site. |

## Where prices come from

- **The official trade site**: live Instant Buyout listings for rares and magic items, the prices anyone can pay now.
  Your item's DPS or defences and its best mods are matched against items about as good.
- **[poe2scout](https://poe2scout.com)**: currency, uniques, gems and runes, with where their price is heading,
  and past prices when nothing is listed.
- **The app's market model**: every check saves the listings it sees, on your PC only. It learns what each mod is
  worth and gives an estimate even when nothing like your item is listed.

## Make it yours

Five colour themes, and an **Ornate** frame in the spirit of PoE2's own screens (or **Clean**). Change them with
Ctrl+Space.

<p align="center"><img src="docs/themes.png" alt="The five themes: Vaal Gold, Kalguur Ember, Azmeri Verdant, Wraeclast Night, Ezomyte Ash"></p>

<details>
<summary><b>All settings</b></summary>
<br>

League, the price worth selling from, how closely rolls must match, how many listings to show, how long the pop-up
stays, size, opacity, Start with Windows, your recent checks, and the update log.

<p align="center"><img src="docs/settings.png" alt="The settings window" width="760"></p>
</details>

## Questions

<details>
<summary><b>Is it allowed? Will it get me banned?</b></summary>
<br>

The app never touches the game: no reading of its memory, no injected code, no reading of its network traffic, and
it never presses keys or moves the mouse. It only reads the clipboard after you press Ctrl+C yourself, the same way
Exiled Exchange 2 and Awakened PoE Trade have worked for years. Grinding Gear Games doesn't officially endorse any
third-party tool, and its trade site isn't a documented public API.
</details>

<details>
<summary><b>Why does it sometimes count down before searching?</b></summary>
<br>

The trade site allows only about 10 searches per 10 minutes for your whole internet connection, your browser
included, and blocks it for 10 minutes if you go over. The app spaces its searches out to stay under that, and
reuses a search for 15 minutes if you check the same item again.
</details>

<details>
<summary><b>How does it update?</b></summary>
<br>

By itself: it checks every few hours (or use **Check for updates** in the tray menu) and installs signed updates at
the next start. Every version's changes are in the update log in the settings and on the
[releases page](https://github.com/V1s0nWF/the-merchants-ledger/releases).
</details>

<details>
<summary><b>How do I remove it?</b></summary>
<br>

Turn off **Start with Windows** in the settings, choose **Quit** in the tray menu, then delete the app's folder and
`%USERPROFILE%\.poe2_appraiser` (its settings and saved prices).
</details>

<details>
<summary><b>For developers: run from source</b></summary>
<br>

Python 3.11+ on Windows, standard library only:

    pyw -3 poe2_appraiser.py                       # run it
    py -3 poe2_appraiser.py --check item.txt       # price an item saved as text, without the game
    py -3 -m unittest discover -s tests            # the tests
</details>

---

<sub>This product isn't affiliated with or endorsed by Grinding Gear Games in any way.</sub>
