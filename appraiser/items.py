"""Read the item text the game puts on the clipboard (Ctrl+C, or Ctrl+Alt+C for tiers and roll ranges)."""
import re

TAG = re.compile(r"\s*\((implicit|rune|enchant|crafted|fractured|desecrated)\)$", re.I)
RANGE = re.compile(r"(-?\d+(?:\.\d+)?)\((-?\d+(?:\.\d+)?)-(-?\d+(?:\.\d+)?)\)")   # 56(50-59)
FLAGS = {"Corrupted": "corrupted", "Unidentified": "unid", "Mirrored": "mirrored", "Fractured Item": "fractured",
         "Sanctified": "sanctified", "Twice Corrupted": "twice_corrupted", "Unmodifiable": "corrupted"}
VEILED = re.compile(r"^Desecrated (Prefix|Suffix)$")      # an unrevealed desecrated mod: a gamble buyers count
UNUSABLE = "You cannot use this item"            # "You cannot use this item. Its stats will be ignored"
HELP_TEXT = re.compile(r"^(Place into|Right click|Shift click|Can be used|Travel to|This item|Use this|"
                       r"Used automatically|Can only hold)", re.I)
DAMAGE = re.compile(r"^(Physical|Elemental|Fire|Cold|Lightning) Damage: (.+)")
DEFENCE = {"Armour": "ar", "Evasion Rating": "ev", "Energy Shield": "es", "Block chance": "block", "Spirit": "spirit"}
PROPERTY = re.compile(r"^(%s): (\d+)" % "|".join(DEFENCE))
# what a waystone's price rides on, as the site's map filters name them
WAYSTONE = {"Item Rarity": "iir", "Pack Size": "packsize", "Monster Pack Size": "packsize",
            "Waystone Drop Chance": "bonus", "Monster Rarity": "rare_monsters",
            "Monster Effectiveness": "magic_monsters"}
WAYSTONE_LINE = re.compile(r"^(%s): \+?(\d+)%%" % "|".join(WAYSTONE))


def finish_props(item, phys, ele, aps):
    """Weapon DPS from the item's own lines (they already include its local mods and quality)."""
    props = item["props"]
    if aps and (phys or ele):
        props["pdps"], props["edps"] = round(phys * aps, 1), round(ele * aps, 1)
        props["dps"] = round(props["pdps"] + props["edps"], 1)
    for key in [k for k, v in props.items() if not v]:
        del props[key]


def mod_header(line):
    """What an advanced-copy header like { Prefix Modifier "Hale" (Tier: 2) — Life } says."""
    low = line.lower()
    tier = re.search(r"\((?:tier|rank): (\d+)\)", low)
    kind = next((w for w in ("implicit", "desecrated", "fractured", "crafted", "rune", "enchant") if w in low),
                "explicit")
    return {"kind": kind, "tier": int(tier.group(1)) if tier else None}


def make_mod(line, meta):
    tag = TAG.search(line)
    return {"text": RANGE.sub(r"\1", TAG.sub("", line)),
            "kind": tag.group(1).lower() if tag else meta.get("kind", "explicit"), "tier": meta.get("tier")}


def parse_item(text):
    """Read an item copied in the game. Returns a dict, or None when the text isn't an item."""
    if not isinstance(text, str):
        return None
    lines = [l.strip() for l in text[:20000].lstrip("﻿").replace("\r", "").split("\n")]   # a file's BOM: skip
    while lines and not lines[0]:
        lines.pop(0)
    if not lines or not lines[0].startswith("Item Class: "):
        return None
    item = {"cls": lines[0][12:].strip(), "rarity": "", "name": "", "base": "", "ilvl": 0, "quality": 0,
            "gem_level": None, "tier": None, "stack": None, "corrupted": False, "unid": False, "mirrored": False,
            "fractured": False, "sanctified": False, "twice_corrupted": False, "veiled": 0, "mutated": False,
            "mods": [], "props": {}}
    names, head, seen_ilvl, in_mods, meta, section = [], True, False, False, {}, []
    gem = "Gem" in item["cls"]
    phys = ele = aps = 0.0

    def close_section():
        # A unique's flavour text has no numbers and no mod tags: leave it out.
        if section and (item["rarity"] != "Unique" or any(re.search(r"\d", m["text"]) or m["kind"] != "explicit"
                                                         or m["tier"] for m in section)):
            item["mods"].extend(section)
        del section[:]

    for line in lines[1:]:
        if line.startswith(UNUSABLE):                  # the game's warning on gear you can't equip yet
            continue
        if line.startswith("----"):
            close_section()
            if head and not names:                     # the warning came before the name: it's in the next part
                continue
            head, meta = False, {}
            in_mods = in_mods or seen_ilvl
            continue
        if line.startswith("Rarity: "):
            item["rarity"] = line[8:].strip()
            continue
        if head:
            if line:
                names.append(line)
            continue
        if not line or line.startswith('"') or line.startswith("Note:"):
            continue
        if line.startswith("{") and line.endswith("}"):
            meta = mod_header(line)
            item["mutated"] = item["mutated"] or "Vaal Unique Modifier" in line   # Vaal-cultivated: its own market
            continue
        if line in FLAGS:
            item[FLAGS[line]] = True
            item["corrupted"] = item["corrupted"] or line == "Twice Corrupted"
            continue
        if VEILED.match(line):
            item["veiled"] += 1
            continue
        m = re.match(r"^Stack Size: ([\d,.\s]+)/", line)
        if m:
            item["stack"] = int(re.sub(r"\D", "", m.group(1)) or 0)
            continue
        m = re.match(r"^Item Level: (\d+)", line)
        if m:
            item["ilvl"], seen_ilvl = int(m.group(1)), True
            continue
        m = re.match(r"^Waystone Tier: (\d+)", line)
        if m:
            item["tier"] = int(m.group(1))
            continue
        m = re.match(r"^Quality(?: \([^)]*\))?: \+?(\d+)", line)
        if m:
            item["quality"] = int(m.group(1))
            continue
        m = re.match(r"^Level: (\d+)", line)
        if m and gem:
            item["gem_level"] = int(m.group(1))
            continue
        if re.match(r"^(Requires: )?Level:? \d+|^Sockets: ", line):   # requirements and sockets: not priced
            continue
        if not in_mods:                                # weapon and armour numbers, above the item level
            m = DAMAGE.match(line)
            if m:
                avg = sum((int(a) + int(b)) / 2 for a, b in re.findall(r"(\d+)-(\d+)", m.group(2)))
                phys, ele = (phys + avg, ele) if m.group(1) == "Physical" else (phys, ele + avg)
                continue
            m = re.match(r"^Attacks per Second: ([\d.]+)", line)
            if m:
                aps = float(m.group(1))
                continue
            m = PROPERTY.match(line)
            if m:
                item["props"][DEFENCE[m.group(1)]] = int(m.group(2))
                continue
            m = WAYSTONE_LINE.match(line) if item["cls"] == "Waystones" else None
            if m:
                item["props"][WAYSTONE[m.group(1)]] = int(m.group(2))
                continue
        if (in_mods or meta or TAG.search(line)) and not HELP_TEXT.match(line):
            section.append(make_mod(line, meta))
    close_section()
    finish_props(item, phys, ele, aps)
    item["name"] = names[0] if names else ""
    item["base"] = names[1] if len(names) > 1 else item["name"]
    return item
