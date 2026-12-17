"""Mod tiers and which mods buyers want, so the price search uses the mods that make an item worth something.

Tiers: the game shows them only with Ctrl+Alt+C ("(Tier: 2)"); for a plain Ctrl+C they're worked out from the value,
the item's base type and the game's own table of mods (tiers_data, from RePoE). Tier 1 is the best roll.

What buyers want (research, 2026-12-16: IGGM's per-slot affix guide, ExpCarry's price guide): an item's price comes
from two or three key mods one build wants, not from how many mods it has; buyers search minimum values, so a few
excellent rolls beat many low ones. Boots: movement speed. Amulets: skill levels and Spirit. Attack weapons: the
damage prefixes near their maximum. Caster weapons: skill levels, cast speed, crit. Body armour: Spirit, Deflection,
defences. Rings: flat damage to attacks, resistances, rarity. Low value: accuracy on armour, light radius, thorns,
conditional mods most builds can't use.

Updated for 1.0 "Conquerors of Wraeclast" (research 2026-12-16: maxroll guides Dec 11-16, metabot/metaroad ladder
shares, patch notes via poe-vault/keengamer). Ladder: Master at Arms 20% (2H sword physical/bleed), Infiltrator 11%
(traps), Chayula 11% (Ice Shot / minions), Deadeye 7% (bows), Infernalist 7% (minions), Assassin 6% (daggers);
casters are few, so caster weapons sell less. 1.0 changes: weapon crit is local now, gloves can't roll crit damage,
caster gem levels cut, ring elemental/chaos damage and amulet spell damage tiers raised, jewels lost crit chance and
weapon attack speed but every jewel can roll crit damage. Wanted: trap/melee/projectile/minion skill levels on weapons
and amulets, "Recover % of maximum Mana on Kill" on jewels, minion levels + "Allies in your Presence" on sceptres,
mana leech on melee gloves and rings.
"""
import re

from .tiers_data import BASES, HYBRIDS, MODS

NUM = re.compile(r"-?\d+(?:\.\d+)?")

# slot groups by item class
SLOT = {"Boots": "boots", "Gloves": "gloves", "Helmets": "helmet", "Body Armours": "body", "Belts": "belt",
        "Amulets": "amulet", "Rings": "ring", "Quivers": "quiver", "Shields": "shield", "Bucklers": "shield",
        "Foci": "focus", "Wands": "caster", "Staves": "caster", "Sceptres": "caster", "Jewels": "jewel"}

# (pattern, weight) of what buyers look for; weight 3 = the mod that sets the price, 1 = adds to it
EVERYWHERE = [(r"maximum life$", 2), (r"maximum energy shield$", 2), (r"to (fire|cold|lightning) resistance$", 1),
              (r"to chaos resistance$", 2),
              (r"to all elemental resistances$", 2), (r"increased rarity of items found$", 1), (r"to spirit$", 2)]
WANTED = {
    "boots": [(r"increased movement speed$", 3), (r"armour also applies to elemental", 2),
              (r"increased (armour|evasion rating|energy shield)", 1)],
    "gloves": [(r"adds # to # \w+ damage to attacks$", 2), (r"increased attack speed$", 2),
               (r"level of all (melee|projectile) skills$", 3), (r"critical hit chance", 1),
               (r"leech.* as mana", 1)],
    "helmet": [(r"level of all minion skills$", 3), (r"critical hit chance", 1),
               (r"increased (armour|evasion rating|energy shield)", 1)],
    "body": [(r"deflection", 3), (r"increased spirit$", 2), (r"increased (armour|evasion rating|energy shield)", 1),
             (r"(armour|evasion|energy shield) and (armour|evasion|energy shield)$", 1)],
    "amulet": [(r"level of all .*skills$", 3), (r"increased spell damage$", 2),
               (r"critical (hit chance|damage bonus)", 1)],
    "ring": [(r"adds # to # \w+ damage to attacks$", 2), (r"increased (attack|cast) speed$", 2),
             (r"increased (fire|cold|lightning|chaos|elemental) damage$", 2), (r"leech.* as mana", 1),
             (r"critical (hit chance|damage bonus)", 1), (r"minions", 1)],
    "belt": [(r"increased (flask|charm)", 1)],
    "quiver": [(r"level of all projectile skills$", 3), (r"adds # to # \w+ damage to attacks$", 2),
               (r"increased attack speed$", 2), (r"critical", 1), (r"bow", 1)],
    "shield": [(r"increased block chance", 1), (r"increased (armour|evasion rating)", 1)],
    "focus": [(r"level of all .*spell skills$", 3), (r"increased (spell|cast)", 2), (r"energy shield", 1)],
    "caster": [(r"level of all .*(spell|minion) skills$", 3), (r"increased cast speed$", 2), (r"spell damage$", 2),
               (r"allies in your presence", 2), (r"(fire|cold|lightning|chaos) damage$", 1),
               (r"critical (hit chance|damage bonus)", 2)],
    "weapon": [(r"adds # to # (physical|fire|cold|lightning|chaos) damage$", 3), (r"increased physical damage$", 3),
               (r"increased attack speed$", 2), (r"critical (hit chance|damage bonus)", 2),
               (r"level of all (melee|projectile|trap|attack) skills$", 3), (r"fire an additional arrow", 3),
               (r"leech", 1)],
    "jewel": [(r"recover #% of maximum mana on kill", 3), (r"critical damage bonus", 2),
              (r"bonuses gained from equipped quiver", 2), (r"notable passives in radius", 2),
              (r"maximum energy shield", 2), (r"increased .*damage$", 1)],
}
JUNK = [r"light radius", r"stun threshold", r"thorns", r"reduced attribute requirements", r"accuracy rating$",
        r"mana regeneration rate", r"life regeneration per second", r"reduced slowing potency"]
# Checked against the app's market data (2,400 listings, 2026-12-17: mods on the priciest 10% vs the rest): attack
# skill levels on trap weapons (x16.7), "armour also applies to elemental" and increased armour on boots (x4.2, x3.3),
# chaos resistance on belts (x4.3), strength and defences on helmets (x3.2, x2.5). Attributes are neutral, not junk:
# builds need them for requirements.


def norm(text):
    return NUM.sub("#", text.lower()).strip()


def slot(item):
    cls = item["cls"]
    if cls in SLOT:
        return SLOT[cls]
    return "weapon" if item.get("props", {}).get("dps") else None


def weight(item, text):
    """How much buyers care about a mod on this item: 3 sets the price, 2 or 1 adds to it, 0 neutral, -1 junk."""
    key = norm(text)
    if any(re.search(p, key) for p in JUNK):
        if not (slot(item) == "weapon" and "accuracy" in key):   # accuracy is fine on attack weapons
            return -1
    best = 0
    for pattern, w in WANTED.get(slot(item), []) + EVERYWHERE:
        if re.search(pattern, key):
            best = max(best, w)
    return best


def fits(nums, ranges):
    """Do a line's numbers fall in a tier's ranges? Number by number when they pair up, else by their average."""
    if not nums:
        return False
    if len(nums) == len(ranges):
        return all(lo - 0.01 <= abs(n) <= hi + 0.01 for n, (lo, hi) in zip(nums, ranges))
    avg = sum(abs(n) for n in nums) / len(nums)
    return sum(r[0] for r in ranges) / len(ranges) - 0.01 <= avg <= sum(r[1] for r in ranges) / len(ranges) + 0.01


def partner_present(hybrid, pattern, lines):
    """For a two-stat mod: does the item also show the mod's other line(s), with values in range?"""
    for other, ranges in HYBRIDS.get(hybrid, ()):
        if other == pattern:
            continue
        if not any(norm(line) == other and fits([float(n) for n in NUM.findall(line)], ranges) for line in lines):
            return False
    return True


def tier(base, text, given=None, lines=()):
    """(tier, how many tiers) for a mod line on this base, tier 1 the best; None if it can't be told. given: the tier
    the game printed (Ctrl+Alt+C). lines: all the item's mod lines, to recognise a two-stat (hybrid) mod by its other
    line; without that, a line is taken as a mod of its own."""
    tags = set(BASES.get(base, ()))
    pattern = norm(text)
    rows = [r for r in MODS.get(pattern, ()) if "@" + r[6] in tags and rolls_on(tags, r[5])]
    if not rows:
        return (given, None) if given else None
    nums = [float(n) for n in NUM.findall(text)]
    hybrid = {r[0] for r in rows if r[4] and fits(nums, r[3]) and partner_present(r[4], pattern, lines)}
    # a two-stat mod only when its other line is there; then all of that mod's tiers count
    pool = [r for r in rows if r[0] in hybrid] or [r for r in rows if not r[4]] or rows
    groups = {}
    for r in pool:
        groups.setdefault(r[0], []).append(r)
    best = None
    for rs in groups.values():
        rs = sorted(rs, key=lambda r: -r[2])              # tier 1 = the highest item level
        if given:
            return given, len(rs)
        fitting = [i for i, r in enumerate(rs, 1) if fits(nums, r[3])]
        if fitting:
            # neighbouring tiers can overlap ("Adds 4 to 8" fits two): the lower tier is the likelier roll, and the
            # cautious guess for a price
            i = max(fitting)
            if best is None or i < best[0]:
                best = (i, len(rs))
        else:
            top = rs[0][3]
            if nums and sum(abs(n) for n in nums) / len(nums) > sum(r[1] for r in top) / len(top):
                best = best or (1, len(rs))               # above tier 1: two mods added together
    return best


def rolls_on(base_tags, mod_tags):
    """Can this mod roll on a base with these tags? The first of the mod's tags the base has decides."""
    for t in mod_tags:
        if t.lstrip("!") in base_tags:
            return not t.startswith("!")
    return False


def grade(t):
    """'top' (tier 1-2), 'good' (upper half), 'low' (lower half) or None."""
    if not t or not t[0]:
        return None
    n, count = t
    if count == 1:                                     # a mod with a single tier (most jewel mods): says nothing
        return None
    if n <= 2:
        return "top"
    if not count:                                      # the game printed a tier but the table has no rows for it
        return None
    return "good" if n <= (count + 1) // 2 else "low"


def summary(mods):
    """(strong, text) about what buyers would look at: strong = top-tier key mods, or two top-tier wanted ones."""
    rated = [m for m in mods if m.get("kind") != "property" and m.get("stat")]
    if not rated:
        return False, None
    top = [m for m in rated if m.get("weight", 0) >= 1 and grade(m.get("tier")) == "top"]
    keys = [m for m in top if m["weight"] >= 3]
    strong = bool(keys) or len(top) >= 2
    if top:
        return strong, "%d top-tier mod%s buyers want" % (len(top), "" if len(top) == 1 else "s")
    wanted = [m for m in rated if m.get("weight", 0) >= 1]
    if not wanted:
        return False, "No mods buyers look for here"
    if all(grade(m.get("tier")) == "low" for m in wanted):
        return False, "The mods buyers want are low tiers"
    return False, None
