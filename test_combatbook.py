"""
The server's books on every monster. Run: python3 test_combatbook.py

combatbook.py keeps its own count of every monster's health from what an
area's leader says ("w") and every hit any game sends, holds each hit to what
that character could really do (gamedata.combat_bounds()), and judges every
death: AGREED, SHORT or NOT DUE. E3_SCOPE.md, option C, step 1 - it watches,
and nothing in play changes. Pure logic, driven with its own clock; presence.py
wiring is test_presence.py P-8.

  CB-1  THE BOUNDS ARE THE GAME'S ARITHMETIC: each class's biggest hit and
        damage a second from the best it holds and may wear, its skills, its
        pets; what it may not wear does not count; an older ticket only
        loosens them.
  CB-2  AN HONEST FIGHT AGREES: hits inside the bounds, paced at the rate,
        bring the server's count to zero with the leader's; one row per
        player who hit, with what each did.
  CB-3  A DEATH NOBODY CAUSED IS SHORT: a monster the leader kills with no
        hits, or with less than its health.
  CB-4  ONE HIT TOO BIG is booked at the most the character could land and
        written down - unless a fresh ticket shows it could after all.
  CB-5  TOO FAST: damage past the character's rate is refused by the books,
        counted against them, and written down.
  CB-6  SPAWNS AGAINST THE MAP: an unknown monster, a spot the map does not
        hold, the wrong monster at a spot, two at one spot, one back before
        the respawn - and a scene loading is not a respawn.
  CB-7  SLIMES: a large that split at half health releases its smalls and no
        more; one that split early is written down; a twin needs a large to
        make it; a large's split pays nobody and so is no row.
  CB-8  LATE HITS: a hit that crossed the death in the air still counts as
        helping, for HOLD_SECONDS.
  CB-9  JOINED PART-WAY: a monster the books never saw makes them ask the
        leader for everything (once in a while, not every message), and a
        monster joined part-way is counted from the leader's word.
  CB-10 A NEW LEADER'S WORD on health is taken where it is lower, never
        higher.
  CB-11 WALKING: an honest walk and sprint pass; faster is written down, and so
        is a teleport-sized step.
  CB-12 RANGE: a hit from beyond any screen is written down, and still booked.
  CB-13 NOTHING A LEADER SENDS BREAKS THE BOOKS.
  CB-14 BORN IN THE MESSAGE THAT HITS IT (game 0.21.2): a monster numbered by
        its first hit arrives in the same world as that hit, and the hit
        counts - without reading a split's smalls ahead of its death.
  CB-18 MONSTERS MOVE AS MONSTERS CAN (3 Dec 2026): in an area with a map, a
        monster the leader walks too quick, jumps, or puts off the map is
        written down and struck; an honest walk, a reload and a new leader
        are not; a run's area judges no moves.
"""
import math, os, random, sys

HERE = os.path.dirname(os.path.abspath(__file__))
os.environ.pop("ELUSION_GAMEDATA", None)
sys.path.insert(0, HERE)

import gamedata  # noqa: E402
import combatbook  # noqa: E402
from combatbook import AreaBook, Fighter  # noqa: E402

passed = failed = 0
failures = []


def check(label, ok, detail=""):
    global passed, failed
    if ok:
        passed += 1
        print("  pass  %s" % label)
    else:
        failed += 1
        failures.append(label)
        print("  FAIL  %s   %s" % (label, detail))


def section(title):
    print("\n=== %s ===\n" % title)


C = gamedata.COMBAT
FIELD = gamedata.AREAS["field"]
SPOTS = {s["o"]: s for s in FIELD["spawns"]}


def spot_of(enemy_id):
    return next(s for s in FIELD["spawns"] if s["e"] == enemy_id)


def record(monster_id, enemy_id, origin=None, x=None, y=None, hp=None, mh=None, **props):
    row = gamedata.ENEMIES[enemy_id]
    spot = spot_of(enemy_id) if origin is None and any(s["e"] == enemy_id for s in FIELD["spawns"]) else None
    o = origin if origin is not None else (spot["o"] if spot else "")
    p = {"ed": row["resource"], "eo": -1, "lr": 400.0, "g": False}
    p.update(props)
    return {"id": monster_id, "o": o, "s": "res://scene/enemy/x.tscn", "pp": "ysortworld/enemies",
            "x": x if x is not None else (spot["x"] if spot else 0.0),
            "y": y if y is not None else (spot["y"] if spot else 0.0),
            "a": "idledown", "hp": hp if hp is not None else row["max_hp"],
            "mh": mh if mh is not None else row["max_hp"], "p": p}


def warrior(user_id=1, slot=0, gear=("ironsword",), agility=1, lvl=1):
    f = Fighter(user_id, slot)
    f.set_bounds(gamedata.combat_bounds({"cls": "warrior", "lvl": lvl, "gear": list(gear),
                                         "skills": {"attack": 1, "magic": 1, "agility": agility},
                                         "pets": []}), 0.0)
    return f


def fresh_field(now=0.0, leader=None):
    """A book on the Field, just loaded, and its leader - who has said nothing
    of where it stands yet, so no hit is measured for distance."""
    book = AreaBook("field", FIELD)
    leader = leader or warrior(1)
    leader.scene_at = now
    return book, leader


def kinds(flags):
    return [f[2] for f in flags]


def fight(book, fighter, monster_id, total, now, step=None):
    """Hits of the fighter's own biggest honest size, paced at its rate, until
    `total` damage is in. Returns the time after the last."""
    unit = fighter.bounds["max_hit"]
    gap = step if step is not None else unit / fighter.bounds["dps"]
    left = total
    while left > 0:
        dmg = min(unit, left)
        book.hit(fighter, monster_id, dmg, now)
        left -= dmg
        now += gap
    return now


# =============================================================================
section("CB-1 THE BOUNDS ARE THE GAME'S ARITHMETIC")
# =============================================================================
# Worked here from the exported numbers, apart from gamedata.py's own code.
def top(item_id):
    item = gamedata.item_row(item_id)
    dmg, spread = item["damage"], min(max(item["damage_spread"], 0.0), 0.9)
    low = max(1, math.floor(dmg * (1 - spread)))
    return max(low, math.ceil(dmg * (1 + spread)))


def pct(item_id):
    # A weapon from jade up carries a damage bonus of its own, worn in the
    # weapon slot like any other.
    return 1 + max(0, int(gamedata.item_row(item_id).get("bonus_damage_percent", 0) or 0)) / 100.0


def hit_of(base, item_id):
    return (base + top(item_id)) * pct(item_id)


cls_rows = C["classes"]
w = cls_rows["warrior"]
# THE FINISHER (game 0.38.0): every finisher_every-th swing's wave hits
# finisher_mult as hard; the bound takes every wave a finisher, and that wave
# (0.75 x 1.5 of a swing) is the biggest single hit.
wave = w["wave_ratio"] * (float(w.get("finisher_mult", 1.0)) if int(w.get("finisher_every", 0) or 0) > 0 else 1.0)
big = max(1.0, wave)
check("the catalogue says the warrior's finisher: every third swing's wave at one and a half",
      w.get("finisher_every") == 3 and abs(float(w.get("finisher_mult", 0)) - 1.5) < 1e-9
      and abs(wave - 1.125) < 1e-9, w)
# THE CRYPT'S ORBS (game 0.39.0): every swing flings sword_fan_orbs at
# sword_fan_share of a swing; every finisher_every-th swing's wave flies with
# finisher_fan_orbs and bursts into finisher_burst_orbs, each at
# finisher_orb_share of that wave - all counted on one monster, the finisher's
# once in finisher_every swings.
orbs = w["sword_fan_orbs"] * w["sword_fan_share"] \
    + (w["finisher_fan_orbs"] + w["finisher_burst_orbs"]) * w["finisher_orb_share"] * wave / w["finisher_every"]
per_swing = 1 + wave + orbs
check("the catalogue says the warrior's crypt orbs: three a swing at a tenth, twelve a finisher at 0.15 of its wave",
      w.get("sword_fan_orbs") == 3 and abs(w.get("sword_fan_share", 0) - 0.1) < 1e-9
      and w.get("finisher_fan_orbs") == 4 and w.get("finisher_burst_orbs") == 8
      and abs(w.get("finisher_orb_share", 0) - 0.15) < 1e-9 and abs(orbs - 0.975) < 1e-9, w)
b = gamedata.combat_bounds({"cls": "warrior", "lvl": 1, "gear": ["ironsword"], "skills": {}, "pets": []})
unit = w["base"] + top("ironsword")
check("a warrior's biggest hit is a finisher's wave: its base and the sword's top roll, times the wave's share",
      b["max_hit"] == math.ceil(unit * big), (b, unit))
check("  and its damage a second is a swing, its wave and its orbs, once a swing, every wave a finisher",
      abs(b["dps"] - unit * per_swing / w["swing_seconds"]) < 0.02, b)
_ORB_KEYS = ("sword_fan_orbs", "sword_fan_share", "finisher_fan_orbs", "finisher_burst_orbs", "finisher_orb_share")


def _bounds_without(keys):
    row = dict(w)
    for key in keys:
        row.pop(key, None)
    saved = cls_rows["warrior"]
    cls_rows["warrior"] = row
    try:
        return gamedata.combat_bounds({"cls": "warrior", "lvl": 1, "gear": ["ironsword"], "skills": {}, "pets": []})
    finally:
        cls_rows["warrior"] = saved


bo = _bounds_without(_ORB_KEYS)
check("  a catalogue from before the orbs (0.38.0) throws none - its bound",
      bo["max_hit"] == math.ceil(unit * big) and abs(bo["dps"] - unit * (1 + wave) / w["swing_seconds"]) < 0.02, bo)
bn = _bounds_without(_ORB_KEYS + ("finisher_every", "finisher_mult"))
check("  and one from before the finisher says nothing of either - the old bound",
      bn["max_hit"] == math.ceil(unit) and abs(bn["dps"] - unit * (1 + w["wave_ratio"]) / w["swing_seconds"]) < 0.02, bn)
bf = _bounds_without(("finisher_every",))
check("  orbs with no finisher are the sword's fan alone",
      abs(bf["dps"] - unit * (1 + w["wave_ratio"] + w["sword_fan_orbs"] * w["sword_fan_share"]) / w["swing_seconds"]) < 0.02, bf)
check("  and it walks at its own speed, sprinting",
      b["speed"] == w["speed"] * C["sprint"], b)

b = gamedata.combat_bounds({"cls": "warrior", "lvl": 1, "gear": ["ironsword"],
                            "skills": {"attack": 51, "magic": 11, "agility": 31}, "pets": []})
mult = 1 + 50 * C["skill_step"] + 10 * C["skill_step"]
haste = 1 + 30 * C["agility_step"]
check("skills raise the hit by their steps, agility the rate and the walk",
      b["max_hit"] == math.ceil(unit * mult * big)
      and abs(b["dps"] - unit * mult * haste * per_swing / w["swing_seconds"]) < 0.05
      and b["speed"] == (w["speed"] + 30 * C["agility_speed"]) * C["sprint"], b)
b = gamedata.combat_bounds({"cls": "warrior", "lvl": 1, "gear": [], "skills": {"agility": 99}, "pets": []})
check("  agility at its highest is its steps, under the cap the game puts on it",
      abs(b["dps"] - w["base"] * min(1 + 98 * C["agility_step"], C["agility_cap"])
          * per_swing / w["swing_seconds"]) < 0.05, b)

held = gamedata.combat_bounds({"cls": "warrior", "lvl": 30, "gear": ["ironsword", "embersword"],
                               "skills": {}, "pets": []})
check("the best weapon HELD counts, worn or not, with its own damage bonus",
      held["max_hit"] == math.ceil(hit_of(w["base"], "embersword") * big), held)
low = gamedata.combat_bounds({"cls": "warrior", "lvl": 1, "gear": ["ironsword", "embersword"],
                              "skills": {}, "pets": []})
check("  but not one the character may not wear yet (its level)",
      low["max_hit"] == math.ceil((w["base"] + top("ironsword")) * big), low)
other = gamedata.combat_bounds({"cls": "mage", "lvl": 30, "gear": ["embersword"], "skills": {}, "pets": []})
check("  nor another class's - a mage's own base, as critical as its casts may be",
      other["max_hit"] == math.ceil(cls_rows["mage"]["base"] * cls_rows["mage"].get("crit_mult", 1.0)), other)

# THE DOUBLE AXE LEFT SPINNING (0.11.9): it climbs to axe_spin_max_rate swings
# a second, and a pass out or back is a swing - the bound holds the top rate,
# or a warrior who leaves the axe in a pack is "too fast" for being good at it.
spin = float(w.get("axe_spin_max_rate", 0))
ba = gamedata.combat_bounds({"cls": "warrior", "lvl": 30, "gear": ["doubleaxe"], "skills": {}, "pets": []})
check("the catalogue says how fast the Double Axe spins at the most",
      spin > 1.0, w)
bleed = float(w.get("axe_bleed_share", 0)) / float(w.get("axe_bleed_every", 1) or 1)
check("  and a warrior with it is bounded at that rate, plus a pass, plus the bleed its cuts leave (0.14.0)",
      bleed > 0
      and abs(ba["dps"] - hit_of(w["base"], "doubleaxe") * (1 / w["cooldown"] + (1 + spin) / w["swing_seconds"] + bleed)) < 0.05,
      [ba, spin, bleed])
_older_row = dict(w)
_older_row.pop("axe_spin_max_rate", None)
_older_row.pop("axe_bleed_share", None)
_older_row.pop("axe_bleed_every", None)
# From before the finisher (0.38.0) and the orbs (0.39.0) too, as a catalogue
# from before the spin is: with them, a sword's swings outrun a 1x axe.
for _key in _ORB_KEYS + ("finisher_every", "finisher_mult"):
    _older_row.pop(_key, None)
_saved_row = cls_rows["warrior"]
cls_rows["warrior"] = _older_row
try:
    bo = gamedata.combat_bounds({"cls": "warrior", "lvl": 30, "gear": ["doubleaxe"], "skills": {}, "pets": []})
finally:
    cls_rows["warrior"] = _saved_row
check("  a catalogue from before says nothing, and spins at 1x and bleeds nothing - the old bound",
      abs(bo["dps"] - hit_of(w["base"], "doubleaxe") * (1 / w["cooldown"] + 2 / w["swing_seconds"])) < 0.05, bo)

m = cls_rows["mage"]
b1 = gamedata.combat_bounds({"cls": "mage", "lvl": 30, "gear": ["emberstaff"], "skills": {}, "pets": []})
b2 = gamedata.combat_bounds({"cls": "mage", "lvl": 30, "gear": ["meteorite"], "skills": {}, "pets": []})
crit = m.get("crit_mult", 1.0) if m.get("crit_chance", 0) > 0 else 1.0
shards = m.get("shard_hits_each", 0) * m.get("shard_share", 0.0)
# THE MAGE'S KIT (game 0.181.0): the circle lasers' rings after a full charge,
# and the chain on right-click; with the Meteorite the giant meteor and the
# charged ground too.
_KIT_KEYS = ("laser_rings", "charge_full", "chain_cooldown", "chain_first", "rain_first", "giant_mult",
             "zap_share", "zap_every")
lasers = m.get("laser_rings", 0) * crit * m["cooldown"] / (m["cooldown"] + m.get("charge_full", 0))
chain = m.get("chain_first", 0) / m.get("chain_cooldown", 1)
giant = max(m.get("chain_first", 0), m.get("rain_first", 0), m.get("giant_mult", 0))
zap = m.get("zap_share", 0) / m.get("zap_every", 1)
check("the catalogue carries the mage's kit: three rings, a full charge of a second, the chain, the rain, the giant",
      all(key in m for key in _KIT_KEYS) and m["laser_rings"] == 3 and m["charge_full"] == 1.0
      and m["chain_cooldown"] == 3.0 and m["giant_mult"] == 8.0 and lasers > crit * (1 + shards), m)
check("a mage casts once a cooldown, every cast may be critical (game 0.71.0), two shards follow the spike (0.71.1),"
      " and the lasers and the chain are on top (0.181.0)",
      m.get("crit_chance", 0) > 0 and crit == 2.0 and m.get("shard_hits_each") == 2 and abs(shards - 0.4) < 1e-9
      and b1["max_hit"] == math.ceil(hit_of(m["base"], "emberstaff") * crit)
      and abs(b1["dps"] - hit_of(m["base"], "emberstaff") * (max(crit * (1 + shards), lasers) / m["cooldown"] + chain)) < 0.05,
      [b1, m])
check("  the Meteorite twice, its crater's burn (0.12.0), the charged ground and a giant meteor every right-click (0.181.0)",
      m.get("meteor_burn_share", 0) > 0
      and b2["max_hit"] == math.ceil(hit_of(m["base"], "meteorite") * giant)
      and abs(b2["dps"] - hit_of(m["base"], "meteorite") * (max(2, crit * (1 + shards), lasers) / m["cooldown"]
                                                            + giant / m["chain_cooldown"]
                                                            + m["meteor_burn_share"] / m["meteor_burn_every"] + zap)) < 0.05,
      [b2, m])
_before_kit = dict(m)
for key in _KIT_KEYS:
    _before_kit.pop(key, None)
cls_rows["mage"] = _before_kit
try:
    bk1 = gamedata.combat_bounds({"cls": "mage", "lvl": 30, "gear": ["emberstaff"], "skills": {}, "pets": []})
    bk2 = gamedata.combat_bounds({"cls": "mage", "lvl": 30, "gear": ["meteorite"], "skills": {}, "pets": []})
finally:
    cls_rows["mage"] = m
check("  a catalogue from before the kit says nothing of it - the 0.71.1 bound",
      bk1["max_hit"] == math.ceil(hit_of(m["base"], "emberstaff") * crit)
      and abs(bk1["dps"] - hit_of(m["base"], "emberstaff") * crit * (1 + shards) / m["cooldown"]) < 0.05
      and bk2["max_hit"] == math.ceil(hit_of(m["base"], "meteorite") * crit)
      and abs(bk2["dps"] - hit_of(m["base"], "meteorite") * (max(2, crit * (1 + shards)) / m["cooldown"]
                                                             + m["meteor_burn_share"] / m["meteor_burn_every"])) < 0.05,
      [bk1, bk2])
_no_shards = dict(_before_kit)
for key in ("shard_hits_each", "shard_share"):
    _no_shards.pop(key, None)
cls_rows["mage"] = _no_shards
try:
    bs = gamedata.combat_bounds({"cls": "mage", "lvl": 30, "gear": ["emberstaff"], "skills": {}, "pets": []})
finally:
    cls_rows["mage"] = m
check("  a catalogue from game 0.71.0 crits, and throws no shard on one monster",
      bs["max_hit"] == math.ceil(hit_of(m["base"], "emberstaff") * crit)
      and abs(bs["dps"] - hit_of(m["base"], "emberstaff") * crit / m["cooldown"]) < 0.05, bs)
_no_crit = dict(_no_shards)
for key in ("crit_chance", "crit_mult"):
    _no_crit.pop(key, None)
cls_rows["mage"] = _no_crit
try:
    bo = gamedata.combat_bounds({"cls": "mage", "lvl": 30, "gear": ["emberstaff"], "skills": {}, "pets": []})
finally:
    cls_rows["mage"] = m
check("  a catalogue from before says nothing, and crits nothing - the old bound",
      bo["max_hit"] == math.ceil(hit_of(m["base"], "emberstaff"))
      and abs(bo["dps"] - hit_of(m["base"], "emberstaff") / m["cooldown"]) < 0.05, bo)
t = cls_rows["tank"]
b1 = gamedata.combat_bounds({"cls": "tank", "lvl": 30, "gear": ["embermaul"], "skills": {}, "pets": []})
b2 = gamedata.combat_bounds({"cls": "tank", "lvl": 30, "gear": ["dynamite"], "skills": {}, "pets": []})
ticks = t["dynamite_stick_ticks"]
per_throw = max(2, t["dynamite_bundle_sticks"], t.get("dynamite_barrage_sticks", 0))
chain = 1 + t.get("dynamite_chain_bonus", 0)
# THE FIRE DOME (game 0.182.0): right-click, any weapon, once a dome_cooldown.
# Its edge bites a ring tick as it is planted and every dome_edge_every for
# dome_seconds (one more for a frame's rounding), up to dome_edge_most at full
# heat; its burst is dome_burst_ticks ring ticks up to dome_burst_most. With
# Dynamite the Inferno lasts dome_inferno_size times as long and adds up to
# dome_absorb_most of its burst again, and the 10% throws dome_sticks sticks.
_DOME_KEYS = ("dome_cooldown", "dome_seconds", "dome_edge_every", "dome_edge_most", "dome_burst_ticks",
              "dome_burst_most", "dome_absorb_most", "dome_inferno_size", "dome_sticks")


def dome_of(row, dynamite):
    """(the burst, ring ticks a second on one monster) of the dome, the worst."""
    lasts = row["dome_seconds"] * (row["dome_inferno_size"] if dynamite else 1.0)
    burst = row["dome_burst_ticks"] * row["dome_burst_most"] * ((1 + row["dome_absorb_most"]) if dynamite else 1.0)
    edges = (math.ceil(lasts / row["dome_edge_every"]) + 1) * row["dome_edge_most"]
    sticks = row["dome_sticks"] * ticks * chain if dynamite else 0.0
    return burst, (edges + burst + sticks) / row["dome_cooldown"]


burst1, dome1 = dome_of(t, False)
burst2, dome2 = dome_of(t, True)
check("the catalogue carries the tank's fire dome: every 10 s, 3 s long, its edge every half second up to 3x,"
      " its burst 6 ticks up to 5x; the Inferno twice as long and up to twice the burst; six sticks",
      all(key in t for key in _DOME_KEYS) and t["dome_cooldown"] == 10.0 and t["dome_seconds"] == 3.0
      and t["dome_edge_every"] == 0.5 and t["dome_edge_most"] == 3.0 and t["dome_burst_ticks"] == 6.0
      and t["dome_burst_most"] == 5.0 and t["dome_inferno_size"] == 2.0 and t["dome_absorb_most"] == 1.0
      and t["dome_sticks"] == 6 and burst1 == 30.0 and burst2 == 60.0, t)
check("a tank's aura ticks once a cooldown, and its fire dome (0.182.0) on top: its burst at full heat the biggest hit",
      b1["max_hit"] == math.ceil(hit_of(t["base"], "embermaul") * burst1)
      and abs(b1["dps"] - hit_of(t["base"], "embermaul") * (1 / t["cooldown"] + dome1)) < 0.05, [b1, dome1])
check("  and with Dynamite the ring still burns (0.14.0), and on top of it every throw is the most sticks one can be"
      " - a barrage's five since game 0.18.0 - of dynamite_stick_ticks ticks each, harder when a blast set it off"
      " (0.12.0), with its scorch smouldering (0.13.0) - and every dome an Inferno with its sticks (0.182.0)",
      chain > 1 and t.get("dynamite_field_share", 0) > 0 and ticks > 1 and per_throw == 5
      and t["dynamite_barrage_sticks"] == 5 and 0 < t["dynamite_barrage_chance"] < t["dynamite_bundle_chance"] < 1
      and b2["max_hit"] == math.ceil(hit_of(t["base"], "dynamite") * burst2)
      and abs(b2["dps"] - hit_of(t["base"], "dynamite") * (1 / t["cooldown"] + per_throw * ticks * chain / t["dynamite_cooldown"]
                                                           + ticks * t["dynamite_field_share"] / t["dynamite_field_every"]
                                                           + dome2)) < 0.05,
      [b2, t])
_before_dome = {k: v for k, v in t.items() if k not in _DOME_KEYS}
_saved_tank = cls_rows["tank"]
cls_rows["tank"] = _before_dome
try:
    bd1 = gamedata.combat_bounds({"cls": "tank", "lvl": 30, "gear": ["embermaul"], "skills": {}, "pets": []})
    bd2 = gamedata.combat_bounds({"cls": "tank", "lvl": 30, "gear": ["dynamite"], "skills": {}, "pets": []})
finally:
    cls_rows["tank"] = _saved_tank
check("  a catalogue from before the dome says nothing of it - the 0.18.0 bounds",
      bd1["max_hit"] == math.ceil(hit_of(t["base"], "embermaul"))
      and abs(bd1["dps"] - hit_of(t["base"], "embermaul") / t["cooldown"]) < 0.05
      and bd2["max_hit"] == math.ceil(hit_of(t["base"], "dynamite") * ticks * chain)
      and abs(bd2["dps"] - hit_of(t["base"], "dynamite") * (1 / t["cooldown"] + per_throw * ticks * chain / t["dynamite_cooldown"]
                                                            + ticks * t["dynamite_field_share"] / t["dynamite_field_every"])) < 0.05,
      [bd1, bd2])
_older_tank = {k: v for k, v in t.items()
               if k not in ("dynamite_stick_ticks", "dynamite_bundle_chance", "dynamite_bundle_sticks",
                            "dynamite_barrage_chance", "dynamite_barrage_sticks") + _DOME_KEYS}
cls_rows["tank"] = _older_tank
try:
    bt = gamedata.combat_bounds({"cls": "tank", "lvl": 30, "gear": ["dynamite"], "skills": {}, "pets": []})
finally:
    cls_rows["tank"] = _saved_tank
old_sticks = t["dynamite_cooldown"] / t["cooldown"]
check("  a catalogue from before 0.14.0 says nothing: a stick is the cooldown's worth, two at most a throw - the old bound",
      bt["max_hit"] == math.ceil(hit_of(t["base"], "dynamite") * old_sticks * chain)
      and abs(bt["dps"] - hit_of(t["base"], "dynamite") * (1 / t["cooldown"] + 2 * old_sticks * chain / t["dynamite_cooldown"]
                                                           + old_sticks * t["dynamite_field_share"] / t["dynamite_field_every"])) < 0.05,
      bt)
_mid_tank = {k: v for k, v in t.items() if k not in ("dynamite_barrage_chance", "dynamite_barrage_sticks") + _DOME_KEYS}
cls_rows["tank"] = _mid_tank
try:
    bm = gamedata.combat_bounds({"cls": "tank", "lvl": 30, "gear": ["dynamite"], "skills": {}, "pets": []})
finally:
    cls_rows["tank"] = _saved_tank
check("  a catalogue from 0.14.0 to 0.17 says nothing of the barrage: a bundle's three at most a throw",
      abs(bm["dps"] - hit_of(t["base"], "dynamite") * (1 / t["cooldown"] + 3 * ticks * chain / t["dynamite_cooldown"]
                                                           + ticks * t["dynamite_field_share"] / t["dynamite_field_every"])) < 0.05
      and bm["dps"] < bd2["dps"], [bm, bd2])
h = cls_rows["healer"]
# THE FAN (game 0.36.0): every fan_every-th shot throws fan_orbs more, each for
# fan_share of the shot - all on one monster at the most.
fan = 1.0 + int(h.get("fan_orbs", 0)) * float(h.get("fan_share", 0)) / int(h.get("fan_every", 1) or 1)
check("the catalogue says the healer's fan: two orbs at half a shot, every fifth shot",
      h.get("fan_every") == 5 and h.get("fan_orbs") == 2 and abs(float(h.get("fan_share", 0)) - 0.5) < 1e-9, h)
# THE DOUBLE (game 0.37.0): a main orb in five hits twice as hard; the bound
# takes every one doubled. The fan is figured before the roll, so never.
double = float(h.get("double_hit", 1)) if float(h.get("double_chance", 0)) > 0 else 1.0
check("the catalogue says the healer's double: one main orb in five, twice as hard",
      abs(float(h.get("double_chance", 0)) - 0.2) < 1e-9 and float(h.get("double_hit", 0)) == 2.0, h)
# THE AURA (game 0.40.0): every aura_cooldown at most, aura_ticks ticks each
# burning every monster in the ring for aura_damage_share of an orb - not
# hastened, its own clock.
_AURA_KEYS = ("aura_cooldown", "aura_damage_share", "aura_ticks", "aura_heal_share", "aura_radius",
              "aura_range", "aura_reach")
aura = int(h.get("aura_ticks", 0)) * float(h.get("aura_damage_share", 0)) / float(h.get("aura_cooldown", 1) or 1)
check("the catalogue says the healer's aura: four ticks at two orbs each, once in eight seconds, healing a quarter",
      h.get("aura_ticks") == 4 and abs(float(h.get("aura_damage_share", 0)) - 2.0) < 1e-9
      and abs(float(h.get("aura_cooldown", 0)) - 8.0) < 1e-9 and abs(float(h.get("aura_heal_share", 0)) - 0.25) < 1e-9
      and float(h.get("aura_reach", 0)) >= float(h.get("aura_radius", 0)) > 0 and abs(aura - 1.0) < 1e-9, h)
b1 = gamedata.combat_bounds({"cls": "healer", "lvl": 30, "gear": ["emberscepter"], "skills": {}, "pets": []})
check("a healer's biggest hit is a doubled orb, and its rate every orb doubled plus the fan, plus the aura's burn",
      abs(b1["dps"] - hit_of(h["base"], "emberscepter") * ((double + fan - 1.0) / h["cooldown"] + aura)) < 0.05
      and b1["max_hit"] == math.ceil(hit_of(h["base"], "emberscepter") * max(double, h["aura_damage_share"])), b1)
_no_aura = dict(h)
for key in _AURA_KEYS:
    _no_aura.pop(key, None)
_saved_row = cls_rows["healer"]
cls_rows["healer"] = _no_aura
try:
    bn = gamedata.combat_bounds({"cls": "healer", "lvl": 30, "gear": ["emberscepter"], "skills": {}, "pets": []})
finally:
    cls_rows["healer"] = _saved_row
check("  a catalogue from before the aura (0.39.0) burns nothing - its bound",
      abs(bn["dps"] - hit_of(h["base"], "emberscepter") / h["cooldown"] * (double + fan - 1.0)) < 0.05
      and bn["dps"] < b1["dps"], bn)
_fan_only = dict(_no_aura)
_fan_only.pop("double_chance", None)
_fan_only.pop("double_hit", None)
_saved_row = cls_rows["healer"]
cls_rows["healer"] = _fan_only
try:
    bf = gamedata.combat_bounds({"cls": "healer", "lvl": 30, "gear": ["emberscepter"], "skills": {}, "pets": []})
finally:
    cls_rows["healer"] = _saved_row
check("  a catalogue from 0.36.0 says nothing of the double: a shot a cooldown and its fan - a fifth more",
      abs(fan - 1.2) < 1e-9 and abs(bf["dps"] - hit_of(h["base"], "emberscepter") / h["cooldown"] * fan) < 0.05
      and bf["max_hit"] == math.ceil(hit_of(h["base"], "emberscepter")), bf)
_older_row = dict(h)
for key in ("fan_every", "fan_orbs", "fan_share", "double_chance", "double_hit") + _AURA_KEYS:
    _older_row.pop(key, None)
_saved_row = cls_rows["healer"]
cls_rows["healer"] = _older_row
try:
    bh = gamedata.combat_bounds({"cls": "healer", "lvl": 30, "gear": ["emberscepter"], "skills": {}, "pets": []})
finally:
    cls_rows["healer"] = _saved_row
check("  a catalogue from before says nothing, and fans nothing - the old bound",
      abs(bh["dps"] - hit_of(h["base"], "emberscepter") / h["cooldown"]) < 0.05, bh)

pet = C["pets"]["petboss"]
bp = gamedata.combat_bounds({"cls": "healer", "lvl": 1, "gear": [], "skills": {}, "pets": ["petboss"]})
check("a pet hits for half the character's multiplier, and adds its rate and its puddles",
      bp["max_hit"] == max(math.ceil(h["base"] * double), int(pet["damage"] * C["pet_share"]))
      and abs(bp["dps"] - (h["base"] * ((double + fan - 1.0) / h["cooldown"] + aura) + int(pet["damage"] * C["pet_share"]) / pet["cooldown"]
                           + C["puddle_damage"] * gamedata.PUDDLE_TICKS_PER_SECOND)) < 0.05, bp)
check("  only a pet the ticket says is held",
      abs(gamedata.combat_bounds({"cls": "healer", "lvl": 1, "gear": [], "skills": {}, "pets": ["nopet"]})["dps"]
          - h["base"] * ((double + fan - 1.0) / h["cooldown"] + aura)) < 0.05)
rolled = gamedata.perfect_id("ironsword")
br = gamedata.combat_bounds({"cls": "warrior", "lvl": 1, "gear": [rolled], "skills": {}, "pets": []})
check("a Perfect roll's damage is the rolled damage", br["max_hit"] == math.ceil((w["base"] + top(rolled)) * big)
      and br["max_hit"] > math.ceil((w["base"] + top("ironsword")) * big), br)
older = gamedata.combat_bounds({"cls": "warrior", "lvl": 1})
check("an older ticket with no gear and no skills only loosens them",
      older["max_hit"] >= held["max_hit"] and older["dps"] >= held["dps"], older)
check("a class nobody knows gets the loosest of the four",
      gamedata.combat_bounds({"cls": "bard", "lvl": 1, "gear": [], "skills": {}, "pets": []})["max_hit"]
      == max(gamedata.combat_bounds({"cls": c, "lvl": 1, "gear": [], "skills": {}, "pets": []})["max_hit"]
             for c in cls_rows))


# =============================================================================
section("CB-2 AN HONEST FIGHT AGREES")
# =============================================================================
book, lead = fresh_field()
sprite = spot_of("darksprite")
book.world(lead, {"full": True, "reset": True, "part": 0, "parts": 1,
                  "spawn": [record(1, "darksprite"), record(2, "firesprite")]}, 0.5)
check("a scene loading is taken whole, with no flags", set(book.monsters) == {1, 2}
      and not book.take()[1], book.monsters)
hp = gamedata.ENEMIES["darksprite"]["max_hp"]
lead.moved("field", sprite["x"] + 30, sprite["y"], 1.0, fresh=True)
helper = warrior(2, slot=3)
helper.moved("field", sprite["x"] - 30, sprite["y"], 1.0, fresh=True)
now = fight(book, lead, 1, hp // 2, 1.0)
now = fight(book, helper, 1, hp - hp // 2, now)
check("  the books count it down with every hit", book.monsters[1].hp == 0, book.monsters[1].hp)
book.world(lead, {"ev": [{"k": "die", "id": 1, "x": sprite["x"], "y": sprite["y"]}]}, now)
book.tick(now + 0.5)
check("a death waits for late hits", not book.kills)
book.tick(now + combatbook.HOLD_SECONDS)
kills, flags = book.take()
check("then it is judged: agreed", [k["verdict"] for k in kills] == ["agreed", "agreed"], kills)
check("  each row names its death - area, monster, the moment - the same for both players"
      " (presence.py writes a death tried twice once)",
      len({k["death"] for k in kills}) == 1 and kills[0]["death"].startswith("field:1:"), kills)
by_user = {k["user_id"]: k for k in kills}
check("  one row per player who hit it, with their own damage and character",
      by_user[1]["damage"] == hp // 2 and by_user[2]["damage"] == hp - hp // 2
      and by_user[2]["slot"] == 3 and by_user[1]["enemy_id"] == "darksprite"
      and by_user[1]["origin"] == sprite["o"] and by_user[1]["leader_id"] == 1, kills)
check("  and no flags for an honest fight", not flags and not lead.take_flags() and not helper.take_flags(),
      flags)

book.world(lead, {"hits": [[2, 5, 0]], "ev": [{"k": "die", "id": 2, "x": 0, "y": 0}]}, now + 2)
book.tick(now + 4)
kills, _ = book.take()
check("the leader's own hits inside its world are booked before the death they caused",
      kills and kills[0]["user_id"] == 1 and kills[0]["damage"] == 5, kills)


# =============================================================================
section("CB-3 A DEATH NOBODY CAUSED IS SHORT")
# =============================================================================
book, lead = fresh_field()
book.world(lead, {"full": True, "reset": True, "part": 0, "parts": 1,
                  "spawn": [record(1, "darksprite"), record(2, "firesprite")]}, 0.5)
book.world(lead, {"ev": [{"k": "die", "id": 1, "x": 0, "y": 0}]}, 1.0)
book.tick(3.0)
kills, _ = book.take()
check("a monster the leader kills with no hits is SHORT, on the leader, with all its health left",
      len(kills) == 1 and kills[0]["verdict"] == "short" and kills[0]["user_id"] == 1
      and kills[0]["damage"] == 0 and kills[0]["hp_left"] == hp, kills)
fight(book, lead, 2, gamedata.ENEMIES["firesprite"]["max_hp"] // 2, 3.0)
book.world(lead, {"ev": [{"k": "die", "id": 2, "x": 0, "y": 0}]}, 10.0)
book.tick(12.0)
kills, _ = book.take()
check("  and one killed with half its health is short by the other half",
      kills[0]["verdict"] == "short"
      and kills[0]["hp_left"] == gamedata.ENEMIES["firesprite"]["max_hp"] - gamedata.ENEMIES["firesprite"]["max_hp"] // 2,
      kills)


book, lead = fresh_field()
lead.reports_hits = False
book.world(lead, {"full": True, "reset": True, "part": 0, "parts": 1,
                  "spawn": [record(1, "darksprite"), record(2, "darkslimelarge")]}, 0.5)
book.world(lead, {"ev": [{"k": "die", "id": 1, "x": 0, "y": 0}, {"k": "die", "id": 2, "x": 0, "y": 0}]}, 1.0)
book.tick(5.0)
kills, flags = book.take()
check("a leader from before 0.10.0 (no own hits) is not judged: no row, not a false SHORT",
      not kills and not flags, (kills, flags))
book.world(lead, {"ev": [{"k": "spawn", "r": record(9, gamedata.ENEMIES["darkslimelarge"]["splits_into"],
                                                    origin="", sm=True)}]}, 1.2)
check("  though its large slime's smalls still have a split to come from", not book.take()[1])


# =============================================================================
section("CB-4 ONE HIT TOO BIG")
# =============================================================================
book, lead = fresh_field()
book.world(lead, {"full": True, "reset": True, "part": 0, "parts": 1,
                  "spawn": [record(1, "darksprite"), record(2, "firesprite")]}, 0.5)
cap = int(lead.bounds["max_hit"] * combatbook.SLACK)
book.hit(lead, 1, hp, 1.0)
check("a hit bigger than the character could land is booked at the most it could",
      book.monsters[1].damage[1] == cap and book.monsters[1].hp == hp - cap, book.monsters[1].damage)
lead.tick(1.0 + combatbook.PENDING_SECONDS - 0.1)
check("  and waits for a fresh ticket before it is called too big", not lead.take_flags())
lead.tick(1.0 + combatbook.PENDING_SECONDS)
flags = lead.take_flags()
check("  then it is written down, with the numbers", kinds(flags) == ["hit_too_big"]
      and str(hp) in flags[0][3], flags)

big = gamedata.combat_bounds({"cls": "warrior", "lvl": 30, "gear": ["embersword"], "skills": {}, "pets": []})
book.hit(lead, 2, big["max_hit"], 5.0)
check("a hit that fits a sword equipped a moment ago is capped meanwhile",
      book.monsters[2].damage[1] == cap)
lead.set_bounds(big, 5.5)
lead.tick(9.0)
check("  and booked in full when the fresh ticket arrives, with no flag",
      book.monsters[2].damage[1] == big["max_hit"] and not lead.take_flags(), book.monsters[2].damage)


# =============================================================================
section("CB-5 TOO FAST")
# =============================================================================
book, lead = fresh_field()
book.world(lead, {"full": True, "reset": True, "part": 0, "parts": 1,
                  "spawn": [record(1, "darkslimelarge"), record(2, "firesprite")]}, 0.5)
big_hp = gamedata.ENEMIES["darkslimelarge"]["max_hp"]
burst = lead.bounds["dps"] * combatbook.SLACK * combatbook.BURST_SECONDS
unit = lead.bounds["max_hit"]
n = int(burst // unit) + 10
for i in range(n):
    book.hit(lead, 1, unit, 1.0)
m1 = book.monsters[1]
check("hits faster than the character's rate are refused past the burst it may land",
      m1.damage[1] <= burst + unit and m1.refused.get(1, 0) >= 9 * unit, (m1.damage, m1.refused, burst))
flags = lead.take_flags()
check("  and each one over is written down", "too_fast" in kinds(flags)
      and all(k == "too_fast" for k in kinds(flags)), flags)
book.hit(lead, 2, unit, 1.0)
check("  another monster has its own allowance", book.monsters[2].damage.get(1) == unit
      and not lead.take_flags())
before = m1.damage[1]
book.hit(lead, 1, unit, 1.0 + unit / (lead.bounds["dps"] * combatbook.SLACK) + 0.01)
check("  and the allowance refills at the character's rate", m1.damage[1] == before + unit, m1.damage)


# =============================================================================
section("CB-6 SPAWNS AGAINST THE MAP")
# =============================================================================
book, lead = fresh_field()
book.world(lead, {"full": True, "reset": True, "part": 0, "parts": 1,
                  "spawn": [record(1, "darksprite"), record(2, "firesprite")]}, 0.5)
book.take()
spot = spot_of("darksprite")


def spawn(book, r, now):
    book.world(lead, {"ev": [{"k": "spawn", "r": r}]}, now)
    return kinds(book.take()[1])


check("a monster the catalogue does not have", spawn(book, dict(record(10, "darksprite", origin=""),
      p={"ed": "res://data/enemies/nothing.tres"}), 1.0) == ["unknown_monster"])
check("a spot the map does not hold", spawn(book, record(11, "darksprite", origin="ysortworld/enemies/elsewhere"),
                                            1.0) == ["not_on_map"])
check("the wrong monster at a spot",
      spawn(book, record(12, "firesprite", origin=spot["o"]), 1.0) == ["wrong_monster"])
check("two at one spot", spawn(book, record(13, "darksprite"), 1.0) == ["unaccounted_spawn"])
# (Kinds the Field places, each at a spot nothing above took: since game
# 0.94.2 it holds fire, dark and skeletons only.)
check("a different maximum health", spawn(book, record(14, "darkfiresprite",
      mh=gamedata.ENEMIES["darkfiresprite"]["max_hp"] * 10), 1.0) == ["max_hp_differs"])
check("  which the books ignore: they count from the catalogue's",
      book.monsters[14].hp == gamedata.ENEMIES["darkfiresprite"]["max_hp"])
check("a monster from nowhere", spawn(book, record(15, "firesprite", origin=""), 1.0) == ["unaccounted_spawn"])
spawn(book, record(16, "darkbushsniper", hp=1), 1.0)
check("a monster that spawns is counted from the catalogue's health, whatever the leader says it has",
      book.monsters[16].hp == gamedata.ENEMIES["darkbushsniper"]["max_hp"], book.monsters[16].hp)
check("  and every one of those deaths would be NOT DUE",
      all(book.monsters[i].not_due for i in (10, 11, 12, 13, 15)) and not book.monsters[14].not_due)
book.world(lead, {"ev": [{"k": "gone", "id": 12}, {"k": "gone", "id": 13}]}, 1.0)

fight(book, lead, 1, hp, 2.0)
book.world(lead, {"ev": [{"k": "die", "id": 1, "x": 0, "y": 0}]}, 3.0)
respawn = FIELD["respawn_seconds"]
check("one back before the area's respawn",
      spawn(book, record(20, "darksprite"), 3.0 + respawn - combatbook.RESPAWN_SLACK - 1) == ["back_too_soon"])
book.world(lead, {"ev": [{"k": "die", "id": 20, "x": 0, "y": 0}]}, 3.0 + respawn)
check("  one back on time passes", spawn(book, record(21, "darksprite"), 3.0 + respawn + respawn) == [])
book.tick(200.0)
kills, _ = book.take()
check("  the early one's death was NOT DUE", [k["verdict"] for k in kills if k["enemy_id"] == "darksprite"]
      == ["agreed", "not_due"], kills)

book.world(lead, {"ev": [{"k": "die", "id": 21, "x": 0, "y": 0}]}, 300.0)
lead.moved("elusion", 0, 0, 301.0, fresh=True)
book.emptied(301.0)
book.tick(301.0 + combatbook.EMPTY_KEEP)
lead.moved("field", 0, 0, 305.0 + combatbook.EMPTY_KEEP)
T = 306.0 + combatbook.EMPTY_KEEP
book.world(lead, {"full": True, "reset": True, "part": 0, "parts": 1, "spawn": [record(1, "darksprite", hp=3)]}, T)
check("walking back in brings every monster back, as it always has: not judged",
      not book.take()[1] and not book.monsters[1].not_due)
check("  and a scene loading is counted from the catalogue's health too", book.monsters[1].hp == hp, book.monsters[1].hp)
book.world(lead, {"ev": [{"k": "die", "id": 1, "x": 0, "y": 0}]}, T + 1)
book.world(lead, {"full": True, "reset": True, "part": 0, "parts": 1, "spawn": [record(1, "darksprite")]},
           T + 1 + combatbook.RESET_GRACE + 2)
check("  but a reload long after arriving is judged like a respawn",
      kinds(book.take()[1]) == ["back_too_soon"])


# =============================================================================
section("CB-7 SLIMES")
# =============================================================================
book, lead = fresh_field()
large = "darkslimelarge"
small = gamedata.ENEMIES[large]["splits_into"]
count = int(gamedata.ENEMIES[large]["split_count"])
lhp = gamedata.ENEMIES[large]["max_hp"]
book.world(lead, {"full": True, "reset": True, "part": 0, "parts": 1,
                  "spawn": [record(1, large), record(2, "earthslimelarge")]}, 0.5)
book.take()
twin = record(3, large, origin="", du=True, sm=False, sp=False)
check("a large near a player makes one twin", spawn(book, twin, 1.0) == [])
check("  and only one", spawn(book, dict(twin, id=4), 1.0) == ["unaccounted_spawn"])
check("  a twin with no large to make it", spawn(book, record(5, "windslimelarge", origin="", du=True), 1.0)
      == ["unaccounted_spawn"])
fight(book, lead, 1, lhp // 2 + 1, 2.0)
book.world(lead, {"ev": [{"k": "die", "id": 1, "x": 0, "y": 0}]}, 5.0)
out = [spawn(book, record(100 + i, small, origin="", sm=True, du=True, sp=True), 5.4) for i in range(count)]
check("a large split at half its health releases its %d smalls" % count, all(f == [] for f in out), out)
check("  and no more", spawn(book, record(200, small, origin="", sm=True), 5.5) == ["unaccounted_spawn"])
book.world(lead, {"ev": [{"k": "die", "id": 2, "x": 0, "y": 0}]}, 6.0)
check("a large split with most of its health is written down", kinds(book.take()[1]) == ["split_early"])
check("  and its smalls are from nowhere",
      spawn(book, record(300, "earthslime", origin="", sm=True), 6.2) == ["unaccounted_spawn"])
book.tick(20.0)
kills, _ = book.take()
check("a large's split pays nobody, so it is no row", all(k["enemy_id"] != large for k in kills), kills)


# =============================================================================
section("CB-8 LATE HITS")
# =============================================================================
book, lead = fresh_field()
book.world(lead, {"full": True, "reset": True, "part": 0, "parts": 1, "spawn": [record(1, "darksprite")]}, 0.5)
fight(book, lead, 1, hp, 1.0)
book.world(lead, {"ev": [{"k": "die", "id": 1, "x": 0, "y": 0}]}, 20.0)
helper = warrior(2)
book.hit(helper, 1, 10, 20.5)
book.tick(20.0 + combatbook.HOLD_SECONDS)
book.hit(helper, 1, 10, 21.5)
kills, _ = book.take()
check("a hit that crossed the death in the air counts as helping",
      {k["user_id"]: k["damage"] for k in kills} == {1: hp, 2: 10}, kills)
check("  one after the books closed counts for nothing", book.stray == 1, book.stray)


# =============================================================================
section("CB-9 JOINED PART-WAY")
# =============================================================================
book = AreaBook("field", FIELD)
lead = warrior(1)
book.world(lead, {"snap": [[7, 10.0, 10.0, "idledown", 300]]}, 1.0)
check("a monster the books never saw makes them ask the leader for everything", book.needs_full(1.0))
check("  once in a while, not every message", not book.needs_full(1.5) and book.needs_full(4.1))
half = gamedata.ENEMIES["firesprite"]["max_hp"] // 2
book.world(lead, {"full": True, "reset": False, "part": 0, "parts": 1,
                  "spawn": [record(7, "firesprite", hp=half)]}, 5.0)
check("  the answer is taken, and the asking stops", 7 in book.monsters and not book.needs_full(10.0))
check("  a monster joined part-way is counted from the leader's word", book.monsters[7].hp == half,
      book.monsters[7].hp)
fight(book, lead, 7, half, 6.0)
book.world(lead, {"ev": [{"k": "die", "id": 7, "x": 0, "y": 0}]}, 30.0)
book.tick(32.0)
kills, flags = book.take()
check("  and agrees when the hits since cover it", kills and kills[0]["verdict"] == "agreed"
      and not flags, (kills, flags))


# =============================================================================
section("CB-10 A NEW LEADER'S WORD")
# =============================================================================
book, lead = fresh_field()
book.world(lead, {"full": True, "reset": True, "part": 0, "parts": 1,
                  "spawn": [record(1, "darksprite"), record(2, "firesprite")]}, 0.5)
heir = warrior(2)
book.world(heir, {"full": True, "reset": False, "part": 0, "parts": 1,
                  "spawn": [record(1, "darksprite", hp=hp - 40), record(2, "firesprite", hp=999999)]}, 10.0)
check("a new leader's first word is taken where it is lower (hits the old one never sent)",
      book.monsters[1].hp == hp - 40, book.monsters[1].hp)
check("  never where it is higher", book.monsters[2].hp == gamedata.ENEMIES["firesprite"]["max_hp"])
book.world(heir, {"full": True, "reset": False, "part": 0, "parts": 1,
                  "spawn": [record(1, "darksprite", hp=1)]}, 20.0)
check("  and only its first word", book.monsters[1].hp == hp - 40)


book, lead = fresh_field()
book.world(lead, {"full": True, "reset": True, "part": 0, "parts": 1,
                  "spawn": [record(1, "darksprite"), record(2, "firesprite")]}, 0.5)
fight(book, lead, 1, 100, 1.0)
book.emptied(5.0)
book.tick(5.0 + combatbook.EMPTY_KEEP - 1)
lead.moved("field", 0, 0, 6.0, fresh=True)
book.world(lead, {"full": True, "reset": True, "part": 0, "parts": 1,
                  "spawn": [record(1, "darksprite", hp=hp - 140), record(2, "firesprite")]}, 6.5)
check("a leader whose link dropped and came back carries on with the books' count",
      book.monsters[1].damage.get(1) == 100, book.monsters[1].damage)
check("  taken where its own count is lower (its hits while the link was down), never higher",
      book.monsters[1].hp == hp - 140 and book.monsters[2].hp == gamedata.ENEMIES["firesprite"]["max_hp"])
book.world(lead, {"full": True, "reset": True, "part": 0, "parts": 1,
                  "spawn": [record(3, "darkslimelarge")]}, 7.0)
book.world(lead, {"ev": [{"k": "spawn", "r": record(4, "darkslimelarge", origin="", du=True)}]}, 7.5)
book.take()
book.world(lead, {"full": True, "reset": True, "part": 0, "parts": 1,
                  "spawn": [record(3, "darkslimelarge", du=False)]}, 8.0)
check("  and a large the reload made whole may make its twin again",
      book.monsters[3].twins_left == 1, book.monsters[3].twins_left)
book.emptied(10.0)
book.tick(10.0 + combatbook.EMPTY_KEEP)
check("an area left empty longer than that forgets its living", not book.monsters)


# =============================================================================
section("CB-11 WALKING")
# =============================================================================
f = warrior(1)
speed = f.bounds["speed"]
f.moved("field", 0.0, 0.0, 0.0, fresh=True)
x, now = 0.0, 0.0
for _ in range(80):
    now += 0.1
    x += speed * 0.1
    f.moved("field", x, 0.0, now)
check("sprinting flat out for eight seconds is honest", not f.take_flags())
for _ in range(50):
    now += 0.1
    x += speed * 0.1 * 1.8
    f.moved("field", x, 0.0, now)
flags = f.take_flags()
check("  faster than the character can is written down", "too_quick" in kinds(flags)
      and "jumped" not in kinds(flags), flags)
now += 0.1
f.moved("field", x + 2000.0, 0.0, now)
check("a teleport-sized step is a jump", kinds(f.take_flags()) == ["jumped"])
now += 30.0
f.moved("field", x + 2000.0 + 50.0, 0.0, now)
check("  standing still and walking on is not", not f.take_flags())
f.moved("bigfield", 9000.0, 9000.0, now + 0.1, fresh=True)
check("  nor is arriving in another area", not f.take_flags())
f2 = warrior(2)
f2.moved("field", 0.0, 0.0, 0.0, fresh=True)
t = 0.0
for i in range(60):
    # Bunched: nothing for 0.7 s, then three states at once.
    t += 0.7 if i % 4 == 0 else 0.005
    f2.moved("field", speed * (i + 1) * 0.1 * 0.8, 0.0, t)
check("states the network bunched together are not a burst of speed", not f2.take_flags())


# =============================================================================
section("CB-12 RANGE")
# =============================================================================
book, lead = fresh_field()
book.world(lead, {"full": True, "reset": True, "part": 0, "parts": 1, "spawn": [record(1, "darksprite")]}, 0.5)
lead.moved("field", sprite["x"] + combatbook.REACH + 500, sprite["y"], 1.0, fresh=True)
book.hit(lead, 1, 10, 1.0)
flags = lead.take_flags()
check("a hit from beyond any screen is written down", kinds(flags) == ["too_far"], flags)
check("  and still booked: how far honest hits land is what the watch week measures",
      book.monsters[1].damage.get(1) == 10, book.monsters[1].damage)
lead.moved("field", sprite["x"] + 100, sprite["y"], 2.0, fresh=True)
book.hit(lead, 1, 10, 2.0)
check("  one from beside it is not", not lead.take_flags())


# =============================================================================
section("CB-13 NOTHING A LEADER SENDS BREAKS THE BOOKS")
# =============================================================================
rng = random.Random(7)
shapes = [None, True, 1, -1, 2 ** 40, 1.5, float("nan"), "x", [], {}, [1, 2], [[1, "a", 3]],
          {"id": "1"}, {"id": 1, "p": "x"}, {"id": 1, "p": {"ed": 5}, "x": "a"}]


def junk(depth=0):
    if depth > 2 or rng.random() < 0.4:
        return rng.choice(shapes)
    if rng.random() < 0.5:
        return [junk(depth + 1) for _ in range(rng.randint(0, 4))]
    keys = ["full", "reset", "part", "parts", "spawn", "ev", "snap", "hits", "k", "r", "id", "x", "y"]
    return {rng.choice(keys): junk(depth + 1) for _ in range(rng.randint(0, 5))}


book, lead = fresh_field()
raised = []
for i in range(3000):
    d = junk()
    if not isinstance(d, dict):
        d = {"ev": [{"k": rng.choice(["spawn", "die", "gone"]), "r": junk(), "id": junk()}],
             "snap": [junk()], "hits": junk(), "full": rng.choice([True, False]), "spawn": [junk()]}
    try:
        book.world(lead, d, float(i))
        book.tick(float(i))
        book.needs_full(float(i))
    except Exception as exc:  # noqa: BLE001
        raised.append((d, repr(exc)))
check("three thousand malformed world messages raise nothing", not raised, raised[:2])
for i in range(200):
    try:
        f = Fighter(1)
        f.set_bounds(gamedata.combat_bounds({"cls": junk(), "lvl": junk(), "gear": junk(),
                                             "skills": junk(), "pets": junk()}), 0.0)
        book.hit(f, rng.randint(0, 5), rng.randint(1, 100000), float(i))
        f.tick(float(i) + 10)
    except Exception as exc:  # noqa: BLE001
        raised.append(repr(exc))
check("  nor do malformed tickets", not raised, raised[:2])


# =============================================================================
section("CB-14 BORN IN THE MESSAGE THAT HITS IT")
# =============================================================================
# The books' first week on the live server: 41 deaths of 1,182 SHORT, every
# one a small slime, alive about half a second. Born from a split into a fire
# ring or a burning crater, hit before the leader's next tick numbered it -
# and that hit went nowhere. Game 0.21.2 numbers a monster on its first hit,
# so its "spawn" and the hit arrive in one world; the books read the hit
# after the message's events.
book, lead = fresh_field()
large = "lightslimelarge"
small = gamedata.ENEMIES[large]["splits_into"]
shp = gamedata.ENEMIES[small]["max_hp"]
lhp = gamedata.ENEMIES[large]["max_hp"]
book.world(lead, {"full": True, "reset": True, "part": 0, "parts": 1, "spawn": [record(1, large)]}, 0.5)
book.take()
now = fight(book, lead, 1, lhp // 2 + 1, 1.0)
half = shp // 2
book.world(lead, {"hits": [[100, half, 0]],
                  "ev": [{"k": "die", "id": 1, "x": 0, "y": 0},
                         {"k": "spawn", "r": record(100, small, origin="", sm=True, du=True, sp=True)}]}, now)
check("a hit on a small slime its own message introduces lands on it",
      100 in book.monsters and book.monsters[100].hp == shp - half and book.stray == 0,
      (book.monsters.get(100) and book.monsters[100].hp, book.stray))
check("  and the split's death is still read before its small: owed, not from nowhere",
      kinds(book.take()[1]) == [])
book.world(lead, {"hits": [[100, shp - half, 0]], "ev": [{"k": "die", "id": 100, "x": 0, "y": 0}]}, now + 0.3)
book.world(lead, {"hits": [[101, shp - half, 0], [101, half, 0]],
                  "ev": [{"k": "spawn", "r": record(101, small, origin="", sm=True, du=True, sp=True)},
                         {"k": "die", "id": 101, "x": 0, "y": 0}]}, now + 0.4)
book.tick(now + 0.4 + combatbook.HOLD_SECONDS)
kills, flags = book.take()
check("born, hit and killed in one message is agreed - and so is one born and hit in one, killed in the next",
      sorted((k["enemy_id"], k["verdict"]) for k in kills) == [(small, "agreed"), (small, "agreed")]
      and not kinds(flags), (kills, flags))
book.world(lead, {"hits": [[555, 10, 0]]}, now + 1.0)
check("a hit on a monster no message ever introduced is still counted for nothing", book.stray == 1, book.stray)


# =============================================================================
section("CB-12 BOSSES THAT SCALE (game 0.80.0): A BOSS'S HEALTH RAISED BY ITS FIGHT")
# =============================================================================
BOSS = "lightboss"
CAT = gamedata.ENEMIES[BOSS]["max_hp"]
book, lead = fresh_field(0.0)
book.world(lead, {"ev": [{"k": "spawn", "r": record(900, BOSS, origin="", mh=CAT * 3, hp=CAT * 3)}]}, 1.0)
born = kinds(book.take()[1])
check("a boss born with its health raised by its fight is counted at it, not flagged",
      900 in book.monsters and book.monsters[900].max_hp == CAT * 3 and "max_hp_differs" not in born
      and combatbook.BOSS_RAISED_MOST >= 125, (born, book.monsters.get(900) and book.monsters[900].max_hp))
book.world(lead, {"ev": [{"k": "spawn", "r": record(901, BOSS, origin="")}]}, 1.0)
book.take()
m = book.monsters[901]
m.hp = CAT - 500
book.world(lead, {"ev": [{"k": "mh", "id": 901, "mh": CAT * 2, "hp": CAT * 2 - 500}]}, 2.0)
check("raised mid-fight ('mh'): the new maximum, and the damage the books counted kept",
      (m.max_hp, m.hp) == (CAT * 2, CAT * 2 - 500) and not kinds(book.take()[1]), (m.max_hp, m.hp))
book.world(lead, {"ev": [{"k": "mh", "id": 901, "mh": CAT, "hp": CAT}]}, 3.0)
check("  back home and itself again: the books' count held to the new maximum, never above the game's",
      (m.max_hp, m.hp) == (CAT, CAT) and not kinds(book.take()[1]), (m.max_hp, m.hp))
book.world(lead, {"ev": [{"k": "mh", "id": 901, "mh": CAT - 1, "hp": CAT - 1},
                         {"k": "mh", "id": 901, "mh": CAT * (combatbook.BOSS_RAISED_MOST + 1), "hp": 1}]}, 4.0)
check("  below the catalogue's, or past BOSS_RAISED_MOST times it: flagged, and left as it was",
      kinds(book.take()[1]) == ["max_hp_differs", "max_hp_differs"] and m.max_hp == CAT, m.max_hp)
book.world(lead, {"ev": [{"k": "spawn", "r": record(902, "darksprite")}]}, 5.0)
book.take()
sprite_max = book.monsters[902].max_hp
book.world(lead, {"ev": [{"k": "mh", "id": 902, "mh": sprite_max * 2, "hp": sprite_max * 2}]}, 6.0)
check("  and only a boss: a normal monster raised so is flagged and left",
      kinds(book.take()[1]) == ["max_hp_differs"] and book.monsters[902].max_hp == sprite_max)

# =============================================================================
section("CB-13 THE DAMAGE METER (game 0.81.0): THE BOOKS SAY WHAT THEY BOOKED")
# =============================================================================
book, lead = fresh_field(0.0)
heard = []
book.on_hit = lambda *hit: heard.append(hit)
book.world(lead, {"ev": [{"k": "spawn", "r": record(950, "darksprite")},
                         {"k": "spawn", "r": record(951, BOSS, origin="")}]}, 1.0)
book.take()
cap = lead.bounds["max_hit"]
book.hit(lead, 950, 5, 2.0)
book.hit(lead, 951, 7, 2.5)
check("every hit counted is heard: who, booked, claimed, whether a boss took it, and which monster",
      [h[:4] for h in heard] == [(1, 5, 5, False), (1, 7, 7, True)]
      and [h[4].id for h in heard] == [950, 951] and heard[1][4].enemy_id == BOSS, heard)
heard.clear()
book.hit(lead, 950, int(cap * combatbook.SLACK) + 1000, 10.0)
check("  a hit past its character's bounds: heard as claimed, and booked as the books held it",
      len(heard) == 1 and heard[0][2] == int(cap * combatbook.SLACK) + 1000 and heard[0][1] < heard[0][2],
      heard)
heard.clear()
book.hit(lead, 999999, 5, 11.0)
check("  a hit on a monster the books never saw (stray): not heard - nothing was booked",
      heard == [] and book.stray >= 1, heard)
quiet, _ = fresh_field(0.0)
check("  and a book nobody listens to has no ear (on_hit None) and books as before",
      quiet.on_hit is None and quiet.on_kill is None)
deaths = []
book.on_kill = lambda monster, boss: deaths.append((monster.id, monster.enemy_id, boss))
book.world(lead, {"ev": [{"k": "die", "id": 951, "x": 0, "y": 0}, {"k": "die", "id": 424242, "x": 0, "y": 0}]}, 12.0)
check("THE FIGHT LOG (0.82.0): every death the books see is heard, the monster and whether a boss",
      deaths == [(951, BOSS, True)], deaths)
heard.clear()
book.world(lead, {"hits": [[950, 3, 4]]}, 13.0)
check("  a hit's element, as the game sent it, is heard too (None from a follower's old path)",
      len(heard) == 1 and heard[0][5] == 4 and heard[0][4].id == 950, heard)
grown = []
book.on_rescale = lambda monster, before, after: grown.append((monster.id, before, after))
book.world(lead, {"ev": [{"k": "spawn", "r": record(952, BOSS, origin="")}]}, 14.0)
book.take()
book.world(lead, {"ev": [{"k": "mh", "id": 952, "mh": CAT * 2, "hp": CAT * 2}]}, 15.0)
book.world(lead, {"ev": [{"k": "mh", "id": 952, "mh": CAT * 2, "hp": CAT * 2}]}, 16.0)
book.world(lead, {"ev": [{"k": "mh", "id": 952, "mh": CAT, "hp": CAT}]}, 17.0)
check("  and every boss its fight raised or lowered, from what to what - not a no-change",
      grown == [(952, CAT, CAT * 2), (952, CAT * 2, CAT)], grown)

# =============================================================================
section("CB-15 THE SWELL: A STIRRING LAND'S MONSTERS, MORE OF THEM (game 0.97.1)")
# =============================================================================
# While a land stirs, the leader's game puts (swell - 1) more of each of its
# Big Field monsters beside it, each at "<the spot's origin>#swell<n>".
BIG = gamedata.AREAS.get("bigfield")
if not BIG:
    print("  skip  the swell: this catalogue has no Big Field")
else:
    spot = next(s for s in BIG["spawns"] if int(gamedata.ENEMIES.get(s["e"], {}).get("element", 0) or 0) in range(1, 8)
                and gamedata.ENEMIES[s["e"]].get("grants_rewards") and not gamedata.ENEMIES[s["e"]].get("split_count"))
    kind = spot["e"]
    land = int(gamedata.ENEMIES[kind]["element"])
    other = next(e for e in sorted(gamedata.ENEMIES) if gamedata.ENEMIES[e].get("resource")
                 and e != kind and int(gamedata.ENEMIES[e].get("element", 0) or 0) == land)

    def swollen(book, monster_id, enemy_id, origin, now):
        r = record(monster_id, enemy_id, origin=origin, x=spot["x"] + 30, y=spot["y"])
        book.world(lead, {"ev": [{"k": "spawn", "r": r}]}, now)
        return kinds(book.take()[1])

    book = AreaBook("bigfield", BIG)
    lead = warrior(1)
    lead.scene_at = 0.0
    book.stirred_lands = frozenset({land})
    book.swell = 3
    book.world(lead, {"full": True, "reset": True, "part": 0, "parts": 1,
                      "spawn": [record(1, kind, origin=spot["o"], x=spot["x"], y=spot["y"])]}, 0.5)
    book.take()
    check("two more of a stirring monster beside its spot, at a swell of 3: on the map",
          swollen(book, 2, kind, spot["o"] + combatbook.SWELL_MARK + "1", 1.0) == []
          and swollen(book, 3, kind, spot["o"] + combatbook.SWELL_MARK + "2", 1.0) == []
          and not book.monsters[2].not_due and not book.monsters[3].not_due)
    check("  a third (its number is the size): flagged",
          swollen(book, 4, kind, spot["o"] + combatbook.SWELL_MARK + "3", 1.0) == ["unaccounted_spawn"])
    check("  a second at one swell place: flagged",
          swollen(book, 5, kind, spot["o"] + combatbook.SWELL_MARK + "1", 1.0) == ["unaccounted_spawn"])
    check("  another kind at the spot's swell place: flagged",
          swollen(book, 6, other, spot["o"] + combatbook.SWELL_MARK + "1", 1.0) == ["unaccounted_spawn"])
    check("  a swell place of a spot the map does not hold: flagged",
          swollen(book, 7, kind, "ysortworld/enemies/elsewhere" + combatbook.SWELL_MARK + "1", 1.0)
          == ["unaccounted_spawn"])
    book.world(lead, {"ev": [{"k": "gone", "id": i} for i in (4, 5, 6, 7)]}, 1.0)
    end = fight(book, lead, 2, gamedata.ENEMIES[kind]["max_hp"], 2.0)
    book.world(lead, {"ev": [{"k": "die", "id": 2, "x": spot["x"] + 30, "y": spot["y"]}]}, end)
    book.tick(end + 5.0)
    kills, _ = book.take()
    check("its death is AGREED, so it pays even with kill receipts on",
          [k["verdict"] for k in kills if k["enemy_id"] == kind] == ["agreed"], kills)
    check("  and it does not move the spot's respawn clock - the authored monster's",
          spot["o"] not in book.deaths, book.deaths)
    quiet = AreaBook("bigfield", BIG)
    quiet.swell = 3
    quiet.world(lead, {"full": True, "reset": True, "part": 0, "parts": 1,
                       "spawn": [record(1, kind, origin=spot["o"], x=spot["x"], y=spot["y"])]}, 0.5)
    quiet.take()
    check("its land not stirring: flagged",
          swollen(quiet, 2, kind, spot["o"] + combatbook.SWELL_MARK + "1", 1.0) == ["unaccounted_spawn"])
    off = AreaBook("bigfield", BIG)
    off.stirred_lands = frozenset({land})
    off.world(lead, {"full": True, "reset": True, "part": 0, "parts": 1,
                     "spawn": [record(1, kind, origin=spot["o"], x=spot["x"], y=spot["y"])]}, 0.5)
    off.take()
    check("  the swell off (1): flagged",
          swollen(off, 2, kind, spot["o"] + combatbook.SWELL_MARK + "1", 1.0) == ["unaccounted_spawn"])
    elsewhere = AreaBook("field", FIELD)
    elsewhere.stirred_lands = frozenset({land})
    elsewhere.swell = 3
    check("  and in any area but the Big Field: flagged",
          swollen(elsewhere, 2, kind, spot["o"] + combatbook.SWELL_MARK + "1", 1.0) == ["unaccounted_spawn"])

# =============================================================================
section("CB-16 A RUN'S OWN MONSTERS: THE ENDLESS'S ELITES AND BOSSES (game 0.159.0)")
# =============================================================================
# The Endless brings its elites and bosses mid-run, anywhere, any number of
# times; their record carries the run's mark (rx). A book whose area is the
# run's takes them as accounted for and counts their fight like a field's; a
# run monster anywhere else, or one the run never sends, is from nowhere.
ENDLESS = gamedata.ENDLESS
brings = frozenset(list(ENDLESS["elites"]) + list(ENDLESS["bosses"]))
elite = list(ENDLESS["elites"])[0]
boss = list(ENDLESS["bosses"])[0]
run = AreaBook("endless", gamedata.AREAS["endless"])
run.run_brings = brings
lead = warrior(1)
lead.scene_at = 0.0
run.world(lead, {"full": True, "reset": True, "part": 0, "parts": 1, "spawn": []}, 0.5)
run.take()
run.world(lead, {"ev": [{"k": "spawn", "r": record(1, elite, origin="", x=300.0, y=300.0, rx=1)},
                        {"k": "spawn", "r": record(2, elite, origin="", x=900.0, y=300.0, rx=1)},
                        {"k": "spawn", "r": record(3, boss, origin="", x=600.0, y=200.0, rx=1,
                                                   mh=int(gamedata.ENEMIES[boss]["max_hp"] * 3.25))}]}, 1.0)
check("the run's elites and a boss (its health raised by a party of four) are taken anywhere, unflagged",
      set(run.monsters) == {1, 2, 3} and not kinds(run.take()[1]), run.monsters)
hp = gamedata.ENEMIES[elite]["max_hp"]
lead.moved("endless", 330.0, 300.0, 1.0, fresh=True)
now = fight(run, lead, 1, hp, 1.5)
run.world(lead, {"ev": [{"k": "die", "id": 1, "x": 300.0, "y": 300.0}]}, now)
run.tick(now + combatbook.HOLD_SECONDS)
kills, flags = run.take()
check("its fight is counted and its death agreed - written under the Endless, which is what pays a chest",
      [k["verdict"] for k in kills] == ["agreed"] and kills[0]["death"].startswith("endless:1:") and not flags,
      (kills, flags))
other = next(e for e in gamedata.ENEMIES if e not in brings and gamedata.ENEMIES[e].get("grants_rewards", True))
run.world(lead, {"ev": [{"k": "spawn", "r": record(4, other, origin="", rx=1)}]}, now + 2)
check("a run monster the run never sends is from nowhere: flagged",
      kinds(run.take()[1]) == ["unaccounted_spawn"])
field_book, field_lead = fresh_field()
field_book.world(field_lead, {"full": True, "reset": True, "part": 0, "parts": 1, "spawn": []}, 0.5)
field_book.take()
field_book.world(field_lead, {"ev": [{"k": "spawn", "r": record(5, elite, origin="", rx=1)}]}, 1.0)
check("and a run monster in a field is from nowhere: flagged, its death never due",
      kinds(field_book.take()[1]) == ["unaccounted_spawn"] and field_book.monsters[5].not_due)


section("CB-17 THE FORGE'S SPRITES, STRONGER EACH FLOOD (game 0.160.0)")
# =============================================================================
# The Forge's fire sprites carry the run's mark since build 9, and each comes
# HEALTH_PER_FLOOD (0.15) stronger a flood - 2.2 times at the eighth. Counted
# at what they were sent with, up to RUN_RAISED_MOST; past it, or raised
# without the mark, the health is flagged.
sprite = list(gamedata.FORGE["sprites"])[0]
base = int(gamedata.ENEMIES[sprite]["max_hp"])
forge = AreaBook("forge", gamedata.AREAS["forge"])
forge.run_brings = frozenset(gamedata.FORGE["sprites"])
smith = warrior(1)
smith.scene_at = 0.0
forge.world(smith, {"full": True, "reset": True, "part": 0, "parts": 1, "spawn": []}, 0.5)
forge.take()
strong = round(base * 2.2)
forge.world(smith, {"ev": [{"k": "spawn", "r": record(1, sprite, origin="", x=300.0, y=300.0, rx=1, mh=strong)}]},
            1.0)
check("a sprite of the eighth flood (2.2x) is taken at its raised health, unflagged",
      forge.monsters[1].max_hp == strong and forge.monsters[1].hp == strong and not kinds(forge.take()[1]),
      (forge.monsters[1].max_hp, forge.monsters[1].hp))
smith.moved("forge", 330.0, 300.0, 1.0, fresh=True)
now = fight(forge, smith, 1, base, 1.5)
forge.world(smith, {"ev": [{"k": "die", "id": 1, "x": 300.0, "y": 300.0}]}, now)
forge.tick(now + combatbook.HOLD_SECONDS)
kills, _flags = forge.take()
check("  so its catalogue health in hits is not its death: the books do not agree",
      [k["verdict"] for k in kills] != ["agreed"], kills)
party = round(base * 2.2 * 1.6)
forge.world(smith, {"ev": [{"k": "spawn", "r": record(2, sprite, origin="", x=300.0, y=300.0, rx=1,
                                                      mh=party)}]}, now + 2.5)
check("  so is a party of four's at the eighth flood (3.52x, game 0.160.0)", forge.monsters[2].max_hp == party
      and not kinds(forge.take()[1]))
forge.world(smith, {"ev": [{"k": "spawn", "r": record(5, sprite, origin="", x=300.0, y=300.0, rx=1,
                                                      mh=base * combatbook.RUN_RAISED_MOST)}]}, now + 2.7)
check("  up to RUN_RAISED_MOST (4x) is still the run's", forge.monsters[5].max_hp == base * combatbook.RUN_RAISED_MOST
      and not kinds(forge.take()[1]))
forge.world(smith, {"ev": [{"k": "spawn", "r": record(3, sprite, origin="", x=300.0, y=300.0, rx=1,
                                                      mh=base * combatbook.RUN_RAISED_MOST + 1)}]}, now + 3)
check("past it, the health is flagged and counted at the catalogue's",
      kinds(forge.take()[1]) == ["max_hp_differs"] and forge.monsters[3].max_hp == base)
forge.world(smith, {"ev": [{"k": "spawn", "r": record(4, sprite, origin="", x=300.0, y=300.0, mh=strong)}]},
            now + 4)
check("raised without the run's mark, flagged too",
      "max_hp_differs" in kinds(forge.take()[1]) and forge.monsters[4].max_hp == base)


section("CB-18 MONSTERS MOVE AS MONSTERS CAN (3 Dec 2026)")
# =============================================================================
# Where a monster stands is the leader's word, held in an area with a map to
# how a monster could move: MONSTER_TOP_SPEED (the bush mage's 115, half again
# for a stir) at most MONSTER_SPEED_SLACK times over SPEED_WINDOW, no step
# longer than MONSTER_STEP_JUMP, nothing past OFF_MAP_MARGIN of the map.
FAST = combatbook.MONSTER_TOP_SPEED
SPOT_A, SPOT_B, SPOT_C = FIELD["spawns"][0], FIELD["spawns"][1], FIELD["spawns"][2]


def moving_field(leader=None):
    """The Field just loaded with three monsters at their spots, its books
    owning their health (as presence.py sets them), and nothing said since."""
    book = AreaBook("field", FIELD)
    book.owns_health = True
    lead = leader or warrior(1)
    lead.scene_at = 0.0
    spawns = [record(i + 1, spot["e"], origin=spot["o"], x=spot["x"], y=spot["y"])
              for i, spot in enumerate((SPOT_A, SPOT_B, SPOT_C))]
    book.world(lead, {"full": True, "reset": True, "part": 0, "parts": 1, "spawn": spawns}, 0.5)
    book.take()
    book.take_strikes()
    return book, lead


def walk(book, lead, monster_id, x, y, speed, seconds, t0, hz=10, bunch=1):
    """The leader's snaps for one monster walking right at `speed`, `hz` a
    second; `bunch` of them arrive together. Returns where and when it ends."""
    steps = int(round(seconds * hz))
    for i in range(1, steps + 1):
        at = t0 + (((i - 1) // bunch + 1) * bunch) / float(hz)
        book.world(lead, {"snap": [[monster_id, x + speed * i / float(hz), y, "walkright", 100]]}, at)
    return x + speed * seconds, t0 + seconds


book, lead = moving_field()
x, now = walk(book, lead, 1, SPOT_A["x"], SPOT_A["y"], FAST, 6.0, 1.0)
x, now = walk(book, lead, 1, x, SPOT_A["y"], -FAST, 6.0, now, bunch=10)
_kills, flags = book.take()
check("an honest walk at the fastest monster's stirred speed, delivered smoothly or ten at a time, is no strike",
      not kinds(flags) and not book.take_strikes(), kinds(flags))

book, lead = moving_field()
walk(book, lead, 1, SPOT_A["x"], SPOT_A["y"], FAST * 3, 4.0, 1.0)
_kills, flags = book.take()
strikes = book.take_strikes()
check("walking a monster at three times that is a strike against the leader, and written down",
      "monster_too_quick" in kinds(flags) and strikes and all(s[1] == lead.user_id for s in strikes),
      (kinds(flags), strikes))

book, lead = moving_field()
book.world(lead, {"snap": [[1, SPOT_A["x"] + 20.0, SPOT_A["y"], "walkright", 100]]}, 1.0)
book.world(lead, {"snap": [[1, SPOT_A["x"] + 1500.0, SPOT_A["y"], "walkright", 100]]}, 1.1)
_kills, flags = book.take()
check("a teleport-sized step is a jump: a strike, and written down",
      kinds(flags) == ["monster_jumped"] and len(book.take_strikes()) == 1, kinds(flags))

book, lead = moving_field()
book.world(lead, {"snap": [[1, SPOT_A["x"] + 1500.0, SPOT_A["y"], "walkright", 100]]}, 0.6)
check("  so is a monster's first move after it was born: its walk begins where it spawned",
      kinds(book.take()[1]) == ["monster_jumped"] and len(book.take_strikes()) == 1)

book, lead = moving_field()
far_x = book.map_box[1] + 100.0
book.world(lead, {"snap": [[2, far_x, SPOT_B["y"], "walkright", 100]]}, 1.0)
_kills, flags = book.take()
check("a monster put past the edge of the map is a strike, and written down",
      kinds(flags) == ["monster_off_map"] and len(book.take_strikes()) == 1, kinds(flags))
edge = (book.map_box[1] - combatbook.OFF_MAP_MARGIN, SPOT_B["y"])
check("  the map's edge is a screen past its outermost spot: a monster chasing a player to the wall is inside it",
      combatbook.OFF_MAP_MARGIN >= combatbook.REACH and edge[0] >= max(s["x"] for s in FIELD["spawns"]))

book, lead = moving_field()
for i, at in enumerate((1.0, 1.2, 1.4, 1.6, 1.8, 2.0)):
    book.world(lead, {"snap": [[1, SPOT_A["x"] + (1500.0 if i % 2 == 0 else 0.0), SPOT_A["y"], "idledown", 100]]}, at)
check("one strike a monster at most every SPEED_WINDOW, however often it is flung",
      len(book.take_strikes()) == 1)
for monster_id, spot in ((1, SPOT_A), (2, SPOT_B), (3, SPOT_C)):
    book.world(lead, {"snap": [[monster_id, spot["x"] + 2000.0, spot["y"], "idledown", 100]]}, 4.2)
check("  three monsters flung at once are three strikes: enough to hand the lead on (presence.py)",
      len(book.take_strikes()) == 3)

book, lead = moving_field()
walk(book, lead, 1, SPOT_A["x"], SPOT_A["y"], FAST, 2.0, 1.0)
reload = record(1, SPOT_A["e"], origin=SPOT_A["o"], x=SPOT_A["x"], y=SPOT_A["y"])
lead.scene_at = 3.5
book.world(lead, {"full": True, "reset": True, "part": 0, "parts": 1, "spawn": [reload]}, 3.5)
book.world(lead, {"snap": [[1, SPOT_A["x"] + 10.0, SPOT_A["y"], "walkright", 100]]}, 3.6)
_kills, flags = book.take()
check("a scene reload puts a monster back at its spot: no jump", not kinds(flags) and not book.take_strikes(),
      kinds(flags))

book, lead = moving_field()
book.world(lead, {"snap": [[1, SPOT_A["x"] + 20.0, SPOT_A["y"], "walkright", 100]]}, 1.0)
heir = warrior(2)
book.world(heir, {"snap": [[1, SPOT_A["x"] + 600.0, SPOT_A["y"], "walkright", 100]]}, 1.1)
book.world(heir, {"snap": [[1, SPOT_A["x"] + 610.0, SPOT_A["y"], "walkright", 100]]}, 1.2)
_kills, flags = book.take()
check("a new leader's first word on where a monster stands starts its walk afresh: no jump",
      not kinds(flags) and not book.take_strikes(), kinds(flags))

book, lead = moving_field()
book.owns_health = False
book.world(lead, {"snap": [[1, SPOT_A["x"] + 20.0, SPOT_A["y"], "walkright", 100]]}, 1.0)
book.world(lead, {"snap": [[1, SPOT_A["x"] + 1500.0, SPOT_A["y"], "walkright", 100]]}, 1.1)
check("books that only watch write a jump down and strike nobody",
      kinds(book.take()[1]) == ["monster_jumped"] and not book.take_strikes())

endless = AreaBook("endless", gamedata.AREAS["endless"])
endless.owns_health = True
runner = warrior(1)
runner.scene_at = 0.0
endless.run_brings = frozenset()
endless.world(runner, {"full": True, "reset": True, "part": 0, "parts": 1, "spawn": [
    record(1, SPOT_A["e"], origin="", x=100.0, y=100.0)]}, 0.5)
endless.take()
endless.world(runner, {"snap": [[1, 100.0, 100.0, "idledown", 100]]}, 1.0)
endless.world(runner, {"snap": [[1, 90000.0, 100.0, "idledown", 100]]}, 1.1)
check("a run's area has no map, so its moves are not judged",
      endless.map_box is None and not [k for k in kinds(endless.take()[1]) if k.startswith("monster_")]
      and not endless.take_strikes())


# =============================================================================
section("CB-19 THE DIFFICULTY DIALS (game 0.192.0): MORE OF EACH, AND TOUGHER")
# =============================================================================
# The owner's "more" for an area puts (more - 1) of each placed monster beside
# it, marked as a swell's; "tougher" lets them be born with more health.
dial_spot = next(s for s in FIELD["spawns"] if gamedata.ENEMIES[s["e"]].get("grants_rewards")
                 and not gamedata.ENEMIES[s["e"]].get("split_count"))
dial_kind = dial_spot["e"]


def dialled(book, monster_id, enemy_id, origin, now, **extra):
    r = record(monster_id, enemy_id, origin=origin, x=dial_spot["x"] + 30, y=dial_spot["y"], **extra)
    book.world(lead, {"ev": [{"k": "spawn", "r": r}]}, now)
    return kinds(book.take()[1])


book, lead = fresh_field(0.0)
book.more = 3
book.world(lead, {"full": True, "reset": True, "part": 0, "parts": 1,
                  "spawn": [record(1, dial_kind, origin=dial_spot["o"])]}, 0.5)
book.take()
check("the Field at 3x: two more of a placed monster beside its spot, in an area with no stir at all - on the map",
      dialled(book, 2, dial_kind, dial_spot["o"] + combatbook.SWELL_MARK + "1", 1.0) == []
      and dialled(book, 3, dial_kind, dial_spot["o"] + combatbook.SWELL_MARK + "2", 1.0) == []
      and not book.monsters[2].not_due and not book.monsters[3].not_due)
check("  a third (its number is the dial): flagged",
      dialled(book, 4, dial_kind, dial_spot["o"] + combatbook.SWELL_MARK + "3", 1.0) == ["unaccounted_spawn"])
end = fight(book, lead, 2, gamedata.ENEMIES[dial_kind]["max_hp"], 2.0)
book.world(lead, {"ev": [{"k": "die", "id": 2, "x": dial_spot["x"] + 30, "y": dial_spot["y"]}]}, end)
book.tick(end + 5.0)
kills, _ = book.take()
check("  its death is AGREED, so it pays with kill receipts on, and leaves the spot's respawn clock alone",
      [k["verdict"] for k in kills if k["enemy_id"] == dial_kind] == ["agreed"] and dial_spot["o"] not in book.deaths,
      kills)
plain, lead = fresh_field(0.0)
plain.world(lead, {"full": True, "reset": True, "part": 0, "parts": 1,
                   "spawn": [record(1, dial_kind, origin=dial_spot["o"])]}, 0.5)
plain.take()
check("  with no dial: flagged, as before",
      dialled(plain, 2, dial_kind, dial_spot["o"] + combatbook.SWELL_MARK + "1", 1.0) == ["unaccounted_spawn"])
ARENA = gamedata.AREAS.get("bossarena")
if ARENA and ARENA.get("spawns"):
    boss_spot = ARENA["spawns"][0]
    arena = AreaBook("bossarena", ARENA)
    arena.more = 3
    r = record(2, boss_spot["e"], origin=boss_spot["o"] + combatbook.SWELL_MARK + "1", x=boss_spot["x"] + 30,
               y=boss_spot["y"])
    arena.world(lead, {"ev": [{"k": "spawn", "r": r}]}, 1.0)
    check("  never a boss: a boss room stays one boss", kinds(arena.take()[1]) == ["unaccounted_spawn"])
cat = gamedata.ENEMIES[dial_kind]["max_hp"]
tough, lead = fresh_field(0.0)
tough.tougher = 1.5
check("50% tougher: born with half again its health, counted at it",
      dialled(tough, 30, dial_kind, dial_spot["o"], 1.0, mh=int(cat * 1.5), hp=int(cat * 1.5)) == []
      and tough.monsters[30].max_hp == int(cat * 1.5), tough.monsters.get(30) and tough.monsters[30].max_hp)
tough.world(lead, {"ev": [{"k": "gone", "id": 30}]}, 1.0)
check("  twice its health: more than the dial allows, flagged and counted at the catalogue's",
      dialled(tough, 31, dial_kind, dial_spot["o"], 2.0, mh=cat * 2, hp=cat * 2) == ["max_hp_differs"]
      and tough.monsters[31].max_hp == cat)
tough.monsters[31].hp = cat - 5
tough.world(lead, {"ev": [{"k": "mh", "id": 31, "mh": int(cat * 1.5), "hp": int(cat * 1.5) - 5}]}, 3.0)
check("  turned up while it stood ('mh'): raised, the damage counted kept",
      (tough.monsters[31].max_hp, tough.monsters[31].hp) == (int(cat * 1.5), int(cat * 1.5) - 5)
      and not kinds(tough.take()[1]), (tough.monsters[31].max_hp, tough.monsters[31].hp))
tough.tougher = 1.0
tough.world(lead, {"ev": [{"k": "gone", "id": 31}]}, 4.0)
check("  and with no dial, half again is flagged, as before",
      dialled(tough, 32, dial_kind, dial_spot["o"], 5.0, mh=int(cat * 1.5)) == ["max_hp_differs"])


print("\n" + "=" * 60)
print("  %d passed, %d failed" % (passed, failed))
print("=" * 60)
if failures:
    for name in failures:
        print("  - " + name)
sys.exit(1 if failed else 0)
