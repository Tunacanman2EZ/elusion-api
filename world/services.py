"""world/services.py - the rules of the stirring lands: the seven lands, the
owner's settings and what each may be, how a land is chosen when the hunting
ties, what a stir says, what the game is told, and what a kill of a stirring
land's monster is paid - and (game 0.186.0) what a sign may say, and the
first signs. Pure: no database, no request."""
import json
import math
import random

# The server_settings row the owner's settings live in.
WORLD_KEY = "world"
# Element.Type 1 to 7 in the game (src/shared/element.gd), named as the game
# names them. ELECTRIC and POISON (8, 9) are creatures' colours, not lands.
LANDS = {1: "dark", 2: "light", 3: "ice", 4: "wind", 5: "earth", 6: "fire", 7: "water"}
WORLD_HUNT_WINDOW = 24 * 3600
WORLD_RECENT_TICKS = 8
# Shipped ON, with five of the six effects: the owner's choice of 3-hour
# stirs, harder hits, more loot and resistance counting for more, and - to be
# felt - more health and speed. More XP is there, switched off, for the owner
# to try.
WORLD_DEFAULTS = {
    "on": True,
    "hours": 3,
    "hit_on": True, "hit_percent": 25,
    "health_on": True, "health_percent": 50,
    "speed_on": True, "speed_percent": 15,
    "bags_on": True, "bags_times": 1.5,
    "resist_on": True, "resist_times": 1.5,
    "xp_on": False, "xp_percent": 25,
    # THE SWELL (game 0.97.1; the owner: "lets make the tests into a real
    # feature that changes with the land"): while a land stirs, each of its
    # monsters in the Big Field has (swell_size - 1) more of its kind beside
    # it - real ones, shared and paid. Shipped on, at twice.
    "swell_on": True, "swell_size": 2,
}
# The most a swell may be: each monster and three more. The books, the kill
# ceiling and killwatch allow for it (swell_spots_for(), SWELL_GRACE_SECONDS).
SWELL_MOST = 4
# Where a stir swells (gamedata.SWELL_AREA): the dials' kill ceiling counts
# the bigger of the two there, never both.
SWELL_AREA = "bigfield"
# How long after its stir ends a land's swell may still be met: its monsters
# leave once out of a fight, and kills report a moment later. presence.py's
# STIR_GRACE_SECONDS is the same hour.
SWELL_GRACE_SECONDS = 3600
# What each number may be: (lowest, highest, whole numbers only).
WORLD_LIMITS = {
    "hours": (1, 24, True),
    "hit_percent": (0, 100, True),
    "health_percent": (0, 200, True),
    "speed_percent": (0, 50, True),
    "bags_times": (1.0, 3.0, False),
    "resist_times": (1.0, 2.0, False),
    "xp_percent": (0, 100, True),
    "swell_size": (2, SWELL_MOST, True),
}
WORLD_SWITCHES = ("on", "hit_on", "health_on", "speed_on", "bags_on", "resist_on", "xp_on", "swell_on")


def settings_from(raw):
    """The owner's settings from the stored row: WORLD_DEFAULTS where none
    were ever saved (`raw` None), and OFF where what was saved cannot be
    read. A saved value out of its range is held to it; one of the wrong
    kind is the default."""
    if raw is None:
        return dict(WORLD_DEFAULTS)
    try:
        stored = json.loads(raw)
    except (ValueError, TypeError):
        stored = None
    if not isinstance(stored, dict):
        return dict(WORLD_DEFAULTS, on=False)
    out = dict(WORLD_DEFAULTS)
    for key in WORLD_SWITCHES:
        if isinstance(stored.get(key), bool):
            out[key] = stored[key]
    for key, (low, high, whole) in WORLD_LIMITS.items():
        value = stored.get(key)
        if isinstance(value, bool) or not isinstance(value, (int, float)):
            continue
        value = min(max(value, low), high)
        out[key] = int(round(value)) if whole else round(float(value), 2)
    return out


def changed_settings(current, payload):
    """(`current` with the owner's `payload` applied, None) - or (None, the
    words of the 400) for an unknown setting or a value of the wrong kind or
    out of its range. Nothing is applied unless all of it may be."""
    changed = dict(current)
    for key, value in payload.items():
        if key in WORLD_SWITCHES:
            if not isinstance(value, bool):
                return None, "%s is true or false" % key
            changed[key] = value
        elif key in WORLD_LIMITS:
            low, high, whole = WORLD_LIMITS[key]
            if isinstance(value, bool) or not isinstance(value, (int, float)) \
                    or (whole and float(value) != int(value)) or not low <= value <= high:
                return None, "%s is %s from %g to %g" % (key, "a whole number" if whole else "a number",
                                                          low, high)
            changed[key] = int(value) if whole else round(float(value), 2)
        else:
            return None, "%s is not a setting of the stirring lands" % key
    return changed, None


def row_of(row):
    """A world_ticks row as every answer shows it, or None."""
    if row is None:
        return None
    return {"tick": int(row["tick"]), "element": int(row["element"]),
            "name": LANDS.get(int(row["element"]), ""), "started_at": int(row["started_at"]),
            "ends_at": int(row["ends_at"]), "chosen_by": row["chosen_by"] or ""}


def chooser_for(tick):
    """THE SAME TICK ALWAYS PICKS THE SAME LAND, whoever asks: a tie is
    broken by a Random seeded with the tick number."""
    return random.Random(tick * 7919 + 104729)


def least_hunted(candidates, hunts, chooser):
    """The least hunted of `candidates`, a tie settled by `chooser`."""
    least = min(hunts[e] for e in candidates)
    return chooser.choice([e for e in candidates if hunts[e] == least])


def stir_hours(started_at, ends_at):
    """A stir's length in whole hours, for its announcement - never under
    one."""
    return max(1, int(round((int(ends_at) - int(started_at)) / 3600.0)))


def stir_text(element, settings, hours):
    """What the world says when a land stirs, from the effects that are on."""
    name = LANDS.get(int(element), "unknown")
    does = []
    if settings["hit_on"] and settings["hit_percent"] > 0:
        does.append("hit %d%% harder" % settings["hit_percent"])
    if settings["health_on"] and settings["health_percent"] > 0:
        does.append("have %d%% more health" % settings["health_percent"])
    if settings["speed_on"] and settings["speed_percent"] > 0:
        does.append("move %d%% faster" % settings["speed_percent"])
    if settings["bags_on"] and settings["bags_times"] > 1.0:
        does.append("drop loot %sx as often" % ("%g" % settings["bags_times"]))
    if settings["xp_on"] and settings["xp_percent"] > 0:
        does.append("give %d%% more XP" % settings["xp_percent"])
    text = "The %s lands stir for %d hour%s" % (name, hours, "" if hours == 1 else "s")
    if does:
        text += ": %s monsters %s" % (name, ", ".join(does[:-1]) + (" and " if len(does) > 1 else "") + does[-1])
    if settings["resist_on"] and settings["resist_times"] > 1.0:
        text += (", and " if does else ": ") + "%s resistance counts %sx" % (name, "%g" % settings["resist_times"])
    if swell_of(settings) > 1:
        text += ". In the Big Field its monsters swell %dx" % swell_of(settings)
    return text + "."


def swell_of(settings):
    """How many of each stirring monster stand in the Big Field: the size,
    or 1 with the swell off."""
    return int(settings["swell_size"]) if settings.get("swell_on") else 1


def public(row, settings, now):
    """The world as the game needs it, on the broadcast poll, for the stir
    `row` (row_of()): which land, until when, and the numbers the game
    applies itself."""
    return {
        "on": True,
        "tick": row["tick"],
        "element": row["element"],
        "name": row["name"],
        "started_at": row["started_at"],
        "ends_at": row["ends_at"],
        "hit": settings["hit_percent"] / 100.0 if settings["hit_on"] else 0.0,
        "health": settings["health_percent"] / 100.0 if settings["health_on"] else 0.0,
        "speed": settings["speed_percent"] / 100.0 if settings["speed_on"] else 0.0,
        "resist": settings["resist_times"] if settings["resist_on"] else 1.0,
        "bags": settings["bags_times"] if settings["bags_on"] else 1.0,
        "xp": settings["xp_percent"] / 100.0 if settings["xp_on"] else 0.0,
        # THE SWELL: how many of each of its monsters the Big Field holds (1:
        # none added). A game from before 0.97.1 ignores it.
        "swell": swell_of(settings),
        # The server's clock, so the game counts down to ends_at on it rather
        # than on a computer clock that may be minutes out.
        "now": int(now),
    }


# =============================================================================
# THE DIFFICULTY DIALS (game 0.192.0)
# =============================================================================
# The owner: "i should be able to increase difficulty freely and make the tests
# into real enemies so i do not have to place many enemies i could place 1 and
# get the same result by upping to desired difficulty". Two dials an area:
#
#   more     how many of each placed monster stand at its place, 1x to
#            MORE_MOST - real ones, shared and paid, built by the game running
#            the area beside each one (swell.gd), judged by the books as a
#            swell's are (combatbook.py) and allowed for by the kill ceiling.
#            Never a boss's (slots_are_gear): a boss room stays one boss.
#   tougher  how much more health and harder hits every monster there has,
#            0% to TOUGHER_MOST% - costs the network nothing.
#
# HELD TO WHAT A GAME CAN DRAW: a follower draws DRAWN_MOST monsters an area
# at the most (monstersync.gd MAX_MONSTERS), so an area's "more" may go only as
# high as its placed monsters times it fit: the Field's 27 to 16x, the Big
# Field's 445 (game 0.193.0) not at all (tougher still works there).
DIALS_KEY = "world_dials"
MORE_MOST = 16
TOUGHER_MOST = 300
DRAWN_MOST = 640
# How long after "more" comes down its old size may still be met: the extra
# monsters leave once out of a fight, and kills report a moment later - as a
# stir's swell (SWELL_GRACE_SECONDS).
DIAL_GRACE_SECONDS = 3600
# A CHANGE WAITS THIS LONG BEFORE THE GAMES ACT ON IT: the books hear the
# dials every DIALS_READ_SECONDS (presence.py), and a monster built - or made
# tougher - before they heard would be one they cannot account for. The game
# is told when each dial last changed ("since") and the server's clock.
#
# THE COUNTDOWN (game 0.194.0; the owner: "need a countdown global for enemy
# change in difficulty"): a minute, not the 15 s it was - every player online,
# wherever they are, sees it count down at the top of the screen, and a game
# hears the server every 10 s, so 15 s showed some of them only the last 5.
# Until it is over the monsters stay as they were ("from"; before, an area
# went plain while it waited), and when it lands everyone gets a banner.
DIAL_SETTLE_SECONDS = 60
# The books allow the higher of the old and the new level this long past the
# countdown's end: a game's clock, or its poll, may run a little late.
DIAL_LATE_SECONDS = 30


def dial_rooms(areas, enemies=None):
    """{area: {"placed", "top"}} for every area with a placed monster that is
    not a boss: how many, and the most its "more" may be."""
    enemies = enemies if isinstance(enemies, dict) else {}
    rooms = {}
    for area_id, area in (areas or {}).items():
        spawns = area.get("spawns") if isinstance(area, dict) else None
        if not isinstance(spawns, list):
            continue
        placed = sum(1 for spot in spawns if isinstance(spot, dict) and spot.get("e")
                     and not (enemies.get(spot.get("e")) or {}).get("slots_are_gear"))
        if placed > 0:
            rooms[str(area_id)] = {"placed": placed, "top": max(1, min(MORE_MOST, DRAWN_MOST // placed))}
    return rooms


def _whole_or(value, low, high, fallback):
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return fallback
    return int(min(max(int(round(value)), low), high))


def dials_from(raw, rooms):
    """The owner's dials from the stored row: {area: {"more", "tougher",
    "more_was", "at", "from_more", "from_tougher"}} for each area of `rooms`
    with one set, each held to what it may be. {} for none, or a row that
    cannot be read. "from_*" (game 0.194.0): what the monsters acted on when
    the dial last changed - what they act on until its countdown is over."""
    try:
        stored = json.loads(raw) if raw else {}
    except (ValueError, TypeError):
        return {}
    if not isinstance(stored, dict):
        return {}
    out = {}
    for area, dial in stored.items():
        if area not in rooms or not isinstance(dial, dict):
            continue
        more = _whole_or(dial.get("more"), 1, rooms[area]["top"], 1)
        tougher = _whole_or(dial.get("tougher"), 0, TOUGHER_MOST, 0)
        was = _whole_or(dial.get("more_was"), 1, MORE_MOST, 1)
        at = _whole_or(dial.get("at"), 0, 2 ** 40, 0)
        from_more = _whole_or(dial.get("from_more"), 1, rooms[area]["top"], 1)
        from_tougher = _whole_or(dial.get("from_tougher"), 0, TOUGHER_MOST, 0)
        if more > 1 or tougher > 0 or was > 1 or from_more > 1 or from_tougher > 0:
            out[area] = {"more": more, "tougher": tougher, "more_was": was, "at": at,
                         "from_more": from_more, "from_tougher": from_tougher}
    return out


def dial_lands(dial):
    """When a dial's countdown is over and the monsters act on it: on the
    server's clock, DIAL_SETTLE_SECONDS after it changed."""
    return int(dial.get("at", 0)) + DIAL_SETTLE_SECONDS


def dial_acting(dial, now):
    """(more, tougher) the monsters act on at `now`: the dial's own once its
    countdown is over, what was before it ("from_*") until then; (1, 0) for
    none."""
    if not dial:
        return 1, 0
    if int(now) >= dial_lands(dial):
        return int(dial["more"]), int(dial["tougher"])
    return int(dial.get("from_more", 1)), int(dial.get("from_tougher", 0))


def dial_counting(dial, now):
    """Whether a dial's countdown is running: changed less than
    DIAL_SETTLE_SECONDS ago, to something other than what stands."""
    return int(now) < dial_lands(dial) \
        and (int(dial.get("from_more", 1)), int(dial.get("from_tougher", 0))) != (int(dial["more"]), int(dial["tougher"]))


def dials_public(dials, now):
    """What every game is told on the broadcast poll: {area: {"more",
    "tougher", "since", "lands"}} for each area dialled up, and (game
    0.194.0) "from": {"more", "tougher"} for one whose countdown is running -
    one turned back down to 1x and 0% among them, until it lands. Nothing
    for an area at 1x and 0% with no countdown. A game acts on "from" until
    "lands" (a game before 0.194.0 knows only "since": it acts on the new
    DIAL_SETTLE_SECONDS of its own after it, and the books allow both)."""
    out = {}
    for area, d in sorted(dials.items()):
        counting = dial_counting(d, now)
        if not (d["more"] > 1 or d["tougher"] > 0 or counting):
            continue
        told = {"more": d["more"], "tougher": d["tougher"], "since": d["at"], "lands": dial_lands(d)}
        if counting:
            told["from"] = {"more": d["from_more"], "tougher": d["from_tougher"]}
        out[area] = told
    return out


def more_allowed(dial, now):
    """How many of each placed monster may stand in a dialled area now: its
    "more", or what it was if it came down within DIAL_GRACE_SECONDS - what
    it stood at before (more_was) and what the monsters acted on while it
    counted down (from_more)."""
    if not dial:
        return 1
    if int(now) - int(dial.get("at", 0)) < DIAL_GRACE_SECONDS:
        return max(int(dial["more"]), int(dial.get("more_was", 1)), int(dial.get("from_more", 1)))
    return int(dial["more"])


def tougher_allowed(dial, now):
    """How much tougher (percent) a monster of a dialled area may be born or
    raised: its "tougher" - or, until DIAL_LATE_SECONDS past its countdown,
    the higher of that and what stood before it (from_tougher), which the
    games still act on."""
    if not dial:
        return 0
    if int(now) - int(dial.get("at", 0)) < DIAL_SETTLE_SECONDS + DIAL_LATE_SECONDS:
        return max(int(dial["tougher"]), int(dial.get("from_tougher", 0)))
    return int(dial["tougher"])


def dial_change(dials, rooms, payload, now):
    """(`dials` with the owner's `payload` applied, None) - or (None, the
    words of the 400). `payload` is {"area", "more"?, "tougher"?}."""
    area = payload.get("area")
    if not isinstance(area, str) or area not in rooms:
        return None, "area is one of %s" % ", ".join(sorted(rooms))
    unknown = sorted(set(payload) - {"area", "more", "tougher"})
    if unknown:
        return None, "%s is not a dial" % unknown[0]
    if "more" not in payload and "tougher" not in payload:
        return None, "send more, tougher or both"
    top = rooms[area]["top"]
    old = dict(dials.get(area) or {"more": 1, "tougher": 0, "more_was": 1, "at": 0, "from_more": 1, "from_tougher": 0})
    new = dict(old)
    if "more" in payload:
        more = payload["more"]
        if isinstance(more, bool) or not isinstance(more, (int, float)) or float(more) != int(more) \
                or not 1 <= more <= top:
            if top > 1:
                return None, ("more is a whole number from 1 to %d here: %d monsters are placed, and a game "
                              "draws %d at the most" % (top, rooms[area]["placed"], DRAWN_MOST))
            return None, ("more stays 1 here: %d monsters are placed, and a game draws %d at the most"
                          % (rooms[area]["placed"], DRAWN_MOST))
        new["more"] = int(more)
    if "tougher" in payload:
        tougher = payload["tougher"]
        if isinstance(tougher, bool) or not isinstance(tougher, (int, float)) or float(tougher) != int(tougher) \
                or not 0 <= tougher <= TOUGHER_MOST:
            return None, "tougher is a whole number from 0 to %d (percent)" % TOUGHER_MOST
        new["tougher"] = int(tougher)
    # WHAT WAS ALLOWED STAYS ALLOWED A WHILE (more_allowed()): a "more" come
    # down may still be met, its monsters leaving once out of a fight. And
    # "at" says when this dial changed, so the games wait DIAL_SETTLE_SECONDS.
    new["more_was"] = more_allowed(old, now)
    # AND WHAT THE MONSTERS ACT ON NOW is what they act on until the countdown
    # is over (game 0.194.0) - a change made while another counts down starts
    # the minute again from what stands, not from the change not yet landed.
    new["from_more"], new["from_tougher"] = dial_acting(old, now)
    new["at"] = int(now)
    changed = dict(dials)
    changed[area] = new
    return changed, None


def stirred_kill(settings):
    """(bag scale, XP scale) for a kill of the stirring land's own monster."""
    return (float(settings["bags_times"]) if settings["bags_on"] else 1.0,
            1.0 + (settings["xp_percent"] / 100.0 if settings["xp_on"] else 0.0))


# =============================================================================
# THE WORLD'S SIGNS (game 0.186.0)
# =============================================================================
# The owner: "if i could edit the signs freely as gm that would be even cooler
# because then i could copy sign place and edit in game". The owner and the
# co-owners place a sign where they stand, and edit, move, copy or take one
# away, in the game; everybody in the area reads it.

# The server_settings row whose value is the signs' version: one more with
# every change anywhere, so a game hears on the broadcast poll that its
# area's signs may have changed, and asks for them again.
SIGNS_KEY = "world_signs"
# The row that says the first signs went in (schema.seed_signs()).
SIGNS_SEEDED_KEY = "world_signs_seeded"
# What one sign may hold: the game's sign shows a few short lines.
SIGN_MOST_LETTERS = 200
SIGN_MOST_LINES = 5
# Signs in one area at the most - enough to tell a story, not a wall of them.
SIGNS_AN_AREA = 50
# Where a sign may stand: within this many pixels of an area's origin each
# way (every area is far smaller).
SIGN_REACH = 100000.0

# THE FIRST SIGNS, written once (schema.seed_signs()): the town's way from
# the shrine past its first fight (game 0.185.0), and the tax board. Agreed
# with the owner, 5 Dec; from then on his to change in the game.
STARTING_SIGNS = (
    ("elusion", 1590.0, 770.0,
     "The old shrine brought you here.\nThe people of this town never leave -\n"
     "each day the same as the last.\nOnly the Kingdom's tax changes."),
    ("elusion", 2250.0, 515.0,
     "Something stirs ahead.\nLeft click to attack.\nRight click for your skill."),
    ("elusion", 2060.0, 60.0,
     "Monsters leave loot bags.\nWalk to one and press E to open it.\nPress I to open your bag."),
    ("elusion", 470.0, 880.0,
     "The bank, shop, smith and kitchen are here.\nThe portal to the north leads to the Big Field."),
    ("elusion", 330.0, 640.0,
     "By order of the Crown:\ntoday's tax is 7%."),
)

# THE CROSSROADS' SIGNS (game 0.193.0's lands; the owner, 11 Dec: "now we need
# to add some signs around the center"): the Big Field's middle, where you
# arrive - one beside the arrival and one by each way out, naming the lands
# that way. Put in once, by their own row (BIGFIELD_SIGNS_SEEDED_KEY), on a
# server whose town signs went in before them; the owner's to change from
# then on. Each stands on open floor, clear of the exits (tools/maps/
# bigfield_build.json - checked when they were placed).
BIGFIELD_SIGNS_SEEDED_KEY = "world_signs_seeded_bigfield"
BIGFIELD_SIGNS = (
    ("bigfield", 4392.0, 3552.0,
     "The Crossroads.\nEvery land here is one element.\nPress M: the map colours and names them."),
    ("bigfield", 4320.0, 2832.0,
     "North: the Chasm.\nWater on this side of the rift,\nIce across it."),
    ("bigfield", 4320.0, 4368.0,
     "South: the Fortress.\nFire."),
    ("bigfield", 3488.0, 3592.0,
     "West: the Courts.\nWind in the halls, Light north of them.\nThe Crypt's skeletons to the south."),
    ("bigfield", 5136.0, 3592.0,
     "East: the Arena's skeletons.\nEarth to the north, Dark to the south.\nThe Descent's ladder leads down."),
)


def sign_words(raw):
    """(words, None) as a sign keeps them, or (None, why not). Line ends made
    one kind, each line's trailing spaces and the empty lines round the words
    taken off; at least a letter, SIGN_MOST_LETTERS at most, SIGN_MOST_LINES
    lines, and nothing a screen cannot show (a control character)."""
    if not isinstance(raw, str):
        return None, "A sign's words must be text."
    lines = [line.rstrip() for line in raw.replace("\r\n", "\n").replace("\r", "\n").split("\n")]
    while lines and lines[0].strip() == "":
        lines.pop(0)
    while lines and lines[-1].strip() == "":
        lines.pop()
    words = "\n".join(lines)
    if words == "":
        return None, "A sign needs some words."
    if len(words) > SIGN_MOST_LETTERS:
        return None, "A sign holds %d letters at most." % SIGN_MOST_LETTERS
    if len(lines) > SIGN_MOST_LINES:
        return None, "A sign holds %d lines at most." % SIGN_MOST_LINES
    for ch in words:
        if ch != "\n" and (ord(ch) < 32 or 127 <= ord(ch) < 160):
            return None, "A sign cannot show one of those letters."
    return words, None


def sign_spot(x, y):
    """(x, y) as floats, or None: two numbers, neither past SIGN_REACH."""
    try:
        fx = float(x)
        fy = float(y)
    except (TypeError, ValueError):
        return None
    if isinstance(x, bool) or isinstance(y, bool):
        return None
    if not (math.isfinite(fx) and math.isfinite(fy)) or abs(fx) > SIGN_REACH or abs(fy) > SIGN_REACH:
        return None
    return round(fx, 1), round(fy, 1)


def sign_public(row):
    """One sign as the game is told it."""
    return {"id": int(row["id"]), "x": float(row["x"]), "y": float(row["y"]), "text": row["body"]}


def signs_version_of(raw):
    """The stored version, a whole number; 0 for none or one unreadable."""
    try:
        return max(0, int(raw))
    except (TypeError, ValueError):
        return 0
