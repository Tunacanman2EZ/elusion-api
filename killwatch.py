#!/usr/bin/env python3
"""
killwatch.py - a read-only watch over what players claim to have killed.

    python3 killwatch.py                      # review $ELUSION_DB (or elusion.db)
    python3 killwatch.py --db /path/elusion.db --quiet   # cron: speak only on an ALARM

WHERE THIS SITS, AND WHY IT IS THE THIRD TOOL AND NOT THE FIRST TWO
------------------------------------------------------------------
There are now three watchers, and each answers a different question:

  * security_bot.py  - attacks the server BEFORE players are let on. A gate you
                       run by hand: "can the wall be climbed at all."
  * canary.py        - reads the LIVE database on a schedule and checks the
                       economy's INVARIANTS: "do the numbers still add up."
  * killwatch.py     - reads the LIVE database on a schedule and checks player
                       BEHAVIOUR against what the world can physically produce:
                       "is anyone claiming kills that could not have happened."

E-3 is the reason this one exists. `/api/combat/kill` never sees the fight - it
rolls the rewards, rate-limits with a token bucket, and refuses more kills of an
enemy than the world contains (the spawn ceiling), but it cannot tell a real
kill from a claimed one. SECURITY_NOTES.md is blunt about this: the next real
move on E-3 is the server OBSERVING combat, which is an architecture change, not
a refinement. Until that day, the honest posture is not to pretend the fraud is
prevented but to make it VISIBLE - to turn a claim nobody could see into an
account somebody can review and, if it is what it looks like, ban.

`kill_reports` is the groundwork that made this possible: every paid kill leaves
one row (enemy, rewards as paid, the character level it was claimed at), and a
refused kill leaves none, so the log and the payouts cannot drift apart. This
tool reads that log and nothing else about combat.

TWO KINDS OF FINDING, AND THE DIFFERENCE MATTERS
------------------------------------------------
IMPOSSIBLE (an ALARM). A claim the SERVER'S OWN RULES should have refused: more
kills in a window than the spawn ceiling allows, or a kill of an enemy the
handler marks reward-less and 400s before it ever writes a row. A row like this
does not mean "a player is fast". It means a defence that is supposed to be
running was NOT - the ceiling was disarmed by a stale gamedata.json (this has
happened, and went unnoticed for 46 hours), or a validation path was bypassed.
This is the thing to be paged about, so it sets a non-zero exit code and speaks
even under --quiet. It is also FALSE-POSITIVE FREE BY CONSTRUCTION: it flags
only what the live gate itself would have refused, so it can never fire on an
honest player - only on a broken wall.

SUSPICIOUS (a REVIEW, not an alarm). A pattern that is legal under today's
bounds but far outside honest play: a sustained rate many times the ~300
kills/hour honest baseline, a boss farmed faster than anyone should, a character
farming only the one enemy the ceiling cannot see, a boss killed at a level
nobody reaches it at. None of these is proof - the spawn ceiling permits up to
~5,200 kills/hour, which is 17x honest and still legal - so this tool does NOT
ban and does NOT pick a threshold and enforce it. It RANKS accounts and SHOWS
THE NUMBERS, because a threshold picked without data is exactly how honest
players get clamped (the interim skill bound under E-2 was that mistake). You
read the dossier and decide. Under --quiet these stay silent; run it without
--quiet - interactively, or as a weekly digest - to see the review list.

THE BOOKS (0.10.0), A THIRD KIND: WATCHED. presence.py now keeps the
server's own count of every monster's health and judges every death
(combatbook.py, combat_kills), and writes down every hit that did not fit what
the character could do (combat_flags). Each paid kill since the books began is
matched to the books' row for that account and monster: AGREED, SHORT, NOT DUE,
or never seen. An account with kills the books do not back up, or with a
tripped check, is listed as WATCHED with the numbers - below every review and
never an alarm, because the books' first week is for finding out whether honest
play trips them at all. A game from before 0.10.0, or one whose link to the
presence server is down, is never seen by the books; expect "never saw" rows
from those until everyone has updated.

THE RECEIPTS LINE (0.57.0) is the one to read before the owner's receipts
switch goes on: of the kills paid in the last --days days, how many the books
would have backed (receipts_backing(), the same rule as kill/data.py's
receipt_for()), and which monsters the books never saw die. Near 100% backed,
and nothing never seen for a whole kind of monster, means honest play would be
paid exactly as it is now.

READ-ONLY BY CONSTRUCTION. Opens the database mode=ro, the same discipline as
canary.py: a watcher must never be able to become the thing it is watching.

EXIT CODE is 0 unless an IMPOSSIBLE finding exists, in which case it is 1 - so a
scheduler turns "a wall came down" into a page. A server thick with SUSPICIOUS
accounts and no IMPOSSIBLE ones still exits 0: those are for you to read, not for
a pager to scream about at 3am.
"""

import argparse
import json
import os
import sqlite3
import sys
import time

# gamedata carries placed_count (how many of each enemy exist), max_hp (which
# enemies are bosses) and grants_rewards (which cannot be killed for profit). It
# reads gamedata.json at import and touches no database, so importing it here is
# safe and side-effect-free. If it cannot load, the IMPOSSIBLE checks that need
# the world go dark and we say so loudly - a fraud watch that silently stopped
# checking would be worse than none.
_HERE = os.path.dirname(os.path.abspath(__file__))
if _HERE not in sys.path:
    sys.path.insert(0, _HERE)
try:
    import gamedata
    _GAMEDATA_OK = True
    _GAMEDATA_ERR = None
except Exception as exc:                      # GameDataError, ImportError, ...
    gamedata = None
    _GAMEDATA_OK = False
    _GAMEDATA_ERR = str(exc)


# THE LIVE GATE'S OWN NUMBERS, so the retrospective check flags exactly what the
# live check would have refused and never anything else. They are kill/services.py's
# (since 18 Oct), copied so this runs without the server; if they change there,
# change them here in lockstep - a mismatch is how this tool would start crying
# wolf on honest kills or missing real breaches. test_killwatch.py holds the two
# copies equal.
KILL_WINDOW_SECONDS = 300
KILL_RESPAWN_FLOOR_SECONDS = 30.0

# The honest baseline SECURITY_NOTES.md measured: roughly 300 kills/hour flat
# out. Everything SUSPICIOUS is expressed as a multiple of this so the numbers
# stay legible and the thresholds stay honest about being multiples of a
# measured thing, not magic.
HONEST_KILLS_PER_HOUR = 300

# SUSPICIOUS thresholds. Deliberately generous - this ranks accounts for a human,
# it does not clamp them, so the cost of setting these loose is only that a
# borderline account waits for the next, tighter pass, never that an honest
# player is refused. Every flag prints the raw number it tripped on, so you can
# see for yourself whether the line is in the right place and move it with data.
SUSPICIOUS_RATE_MULTIPLE = 4          # overall kills/hr above 4x honest (1,200/hr)
MIN_KILLS_FOR_RATE = 150              # ...but only judge a rate off a real sample
MIN_SPAN_SECONDS_FOR_RATE = 300       # ...measured over at least this long a span

# A boss is where fraud pays best and where honest rates are LOWEST: two placed
# instances on a 30s+ respawner, each taking 30-40s to actually kill, so an
# honest player clears well under two a minute. A per-boss rate this far above
# that is worth a look on its own, separate from the overall rate.
BOSS_HP_THRESHOLD = 1000              # only for a catalogue with no slots_are_gear
BOSS_SUSPICIOUS_PER_HOUR = 90         # boss-family kills/hr above this -> review
MIN_BOSS_KILLS_FOR_RATE = 20

# The known blind spot named in the notes: poisonslimesmall (and any placed==0
# enemy) is spawned by script, appears in no scene, and so is EXEMPT from the
# spawn ceiling. A real player does not farm only the lowest-value, ceiling-
# invisible enemy in the game; a character whose kills are mostly that is working
# the exemption on purpose.
EXEMPT_DOMINANCE_FRACTION = 0.80
MIN_KILLS_FOR_DOMINANCE = 100

# A boss killed far below the level anyone reaches it at. Compared to the MEDIAN
# level of everyone who has killed that boss, so the bar is set by the players
# themselves and not by a number picked here. Flag a claim below half the median
# and below an absolute floor, so a low-but-plausible level never trips it.
# WHAT A BOSS IS: the enemy whose bag is one guaranteed piece of gear
# (EnemyData.slots_are_gear), which is how the loot roll already tells the seven
# bosses apart. It used to be "max_hp of 1,000 or more", and the element bands
# made that wrong the day they landed: a normal dark bush mage has 1,555 health,
# so an honest player farming the dark field at five kills a minute would have
# been flagged for 300 "boss" kills an hour. Health says how long a fight is,
# not what kind of fight it is.
def is_boss(enemy):
    if enemy is None:
        return False
    if "slots_are_gear" in enemy:
        return bool(enemy.get("slots_are_gear"))
    return int(enemy.get("max_hp", 0)) >= BOSS_HP_THRESHOLD


LOWLEVEL_BOSS_MEDIAN_FRACTION = 0.5
LOWLEVEL_BOSS_ABSOLUTE_FLOOR = 10
MIN_BOSS_KILLERS_FOR_MEDIAN = 5

# THE BOOKS (0.10.0). presence.py now keeps its own count of every monster's
# health and judges every death (combatbook.py, combat_kills), so a paid kill
# can be checked against what the server saw: a kill report matches a books
# row for the same account and monster within this many seconds of it.
BOOKS_MATCH_SECONDS = 30

# THE RECEIPTS (0.57.0): what switching them on would have done to the kills
# paid lately. A kill is paid then only against an AGREED books row for that
# account and monster (and that character, or a row that could not say), at
# most RECEIPT_SECONDS before the claim (kill/services.py) - and the game asks
# again for RECEIPT_WAIT_SECONDS (combat.gd), so a death written that long
# after the claim still pays. Mirrors receipt_for() in kill/data.py.
RECEIPT_SECONDS = 60
RECEIPT_WAIT_SECONDS = 8
RECEIPTS_DAYS = 7


# -- a finding is (tier, signal, detail); tier is "IMPOSSIBLE", "SUSPICIOUS" or
#    "WATCHED" (the books, below) --

def _ceiling_for(placed, window, respawn):
    """The live spawn ceiling for a window: placed x (W/respawn + 1). Mirrors
    /api/combat/kill exactly."""
    return int(placed * (window / respawn + 1))


# THE SWELL (game 0.97.1): while a land stirs, and for SWELL_GRACE_SECONDS
# after, each of its Big Field spots may hold SWELL_MOST of it, and the live
# ceiling allows for the size the owner set (kill/routes.py). This script does
# not know which size was set then, so it allows the most. Mirrors
# world/services.py; test_killwatch.py holds the two together.
SWELL_MOST = 4
SWELL_GRACE_SECONDS = 3600


# THE DIFFICULTY DIALS (game 0.192.0): the owner's "more" puts that many of
# each placed monster at its place in an area. This script cannot see when a
# dial was set, so it allows, for every window, the most each area's dial says
# now or said within the hour it last changed (world/services.py
# more_allowed()) - which reads honest play as honest and only loosens H1 for
# the monsters of a dialled area.
DIALS_MORE_MOST = 16


def _dial_extras(con):
    """{enemy_id: how many more stand than are placed} from the dials row;
    {} when there is none or it cannot be read."""
    try:
        row = con.execute("SELECT value FROM server_settings WHERE key = 'world_dials'").fetchone()
        stored = json.loads(row[0]) if row and row[0] else {}
    except (sqlite3.Error, ValueError, TypeError):
        return {}
    extras = {}
    if not isinstance(stored, dict) or not isinstance(getattr(gamedata, "AREAS", None), dict):
        return extras
    for area, dial in stored.items():
        if not isinstance(dial, dict):
            continue
        most = 1
        # (game 0.194.0) and what stood while its countdown ran, from_more.
        for key in ("more", "more_was", "from_more"):
            value = dial.get(key)
            if isinstance(value, (int, float)) and not isinstance(value, bool):
                most = max(most, min(int(value), DIALS_MORE_MOST))
        spawns = (gamedata.AREAS.get(area) or {}).get("spawns") if isinstance(gamedata.AREAS.get(area), dict) else None
        if most <= 1 or not isinstance(spawns, list):
            continue
        for spot in spawns:
            if isinstance(spot, dict) and spot.get("e"):
                extras[spot["e"]] = extras.get(spot["e"], 0) + most - 1
    return extras


def _stir_spans(con):
    """{element: [(from, to)]} - each stir's time, its grace hour included,
    from world_ticks; {} when the table is not there."""
    spans = {}
    try:
        for element, started, ends in con.execute("SELECT element, started_at, ends_at FROM world_ticks"):
            spans.setdefault(int(element), []).append((int(started), int(ends) + SWELL_GRACE_SECONDS))
    except sqlite3.Error:
        return {}
    return spans


def _worst_breach(times, window, plain, swollen, spans):
    """(kills, ceiling) of the window over its ceiling by the most, or None.
    A window ending inside a stir of the enemy's land (`spans`) is held to
    `swollen`, any other to `plain`. Same [t-W, t] as _worst_window_count()."""
    times.sort()
    worst = None
    j = 0
    for i, t in enumerate(times):
        while times[j] < t - window:
            j += 1
        count = i - j + 1
        ceiling = swollen if any(a <= t <= b for a, b in spans) else plain
        if count > ceiling and (worst is None or count - ceiling > worst[0] - worst[1]):
            worst = (count, ceiling)
    return worst


def _worst_window_count(times, window):
    """The most kills that ever fall inside one `window`-second span, by the same
    [t-W, t] the live server uses. Two pointers over sorted times: O(n)."""
    times.sort()
    worst = 0
    j = 0
    for i, t in enumerate(times):
        while times[j] < t - window:
            j += 1
        worst = max(worst, i - j + 1)
    return worst


def analyze(con, window=KILL_WINDOW_SECONDS, respawn=KILL_RESPAWN_FLOOR_SECONDS):
    """
    Read kill_reports and return {user_id: {"username": str, "findings": [...]}}.

    Pure and read-through: it runs SELECTs and computes in Python, so a test can
    hand it a scratch connection and a cron can hand it the live one, and neither
    can change what it read.
    """
    # Names make a dossier readable; a missing users row (a deleted account with
    # kills still logged) degrades to the id, it does not break the pass.
    names = {}
    try:
        for r in con.execute("SELECT id, username FROM users"):
            names[r[0]] = r[1]
    except sqlite3.Error:
        pass

    rows = con.execute(
        "SELECT user_id, enemy_id, slot, level_at, at FROM kill_reports"
    ).fetchall()

    dossier = {}

    def note(user_id, tier, signal, detail):
        d = dossier.setdefault(user_id, {"username": names.get(user_id), "findings": []})
        d["findings"].append((tier, signal, detail))

    # Group once; everything below reads these groupings rather than re-querying.
    by_user = {}                    # user_id -> [at, ...]  (all kills, for rate)
    by_user_enemy = {}             # (user_id, enemy_id) -> [at, ...]
    boss_levels = {}               # enemy_id -> [level_at, ...]  (for the median)
    for user_id, enemy_id, _slot, level_at, at in rows:
        by_user.setdefault(user_id, []).append(at)
        by_user_enemy.setdefault((user_id, enemy_id), []).append(at)

    # --------------------------------------------------------------------- #
    # IMPOSSIBLE checks. These need the world; without gamedata they cannot
    # run, and a fraud watch that quietly stopped checking is a lie, so the
    # caller is warned and only the SUSPICIOUS behavioural checks proceed.
    # --------------------------------------------------------------------- #
    if _GAMEDATA_OK:
        stir_spans = None
        dial_extras = None
        for (user_id, enemy_id), times in by_user_enemy.items():
            enemy = gamedata.ENEMIES.get(enemy_id)

            # H2 - a reward-less enemy was paid for. The handler refuses these
            # with a 400 BEFORE writing a row (the slime-split exploit's fix), so
            # a row for one cannot exist on a correct server. Its presence means
            # that guard was skipped.
            if enemy is not None and not enemy.get("grants_rewards", True):
                note(user_id, "IMPOSSIBLE", "reward-less enemy paid",
                     "%d kill(s) of '%s', which the server marks grants_rewards=false "
                     "and refuses before writing. This row should not exist."
                     % (len(times), enemy_id))
                continue

            # H1 - the spawn ceiling, retrospectively. placed==0 is EXEMPT (the
            # runtime-spawned enemies the export cannot see); judging them here
            # would refuse a real fight, exactly as it would live.
            placed = gamedata.spawn_count_for(enemy_id) if gamedata.SPAWNS_EXPORTED else 0
            if placed > 0:
                if dial_extras is None:
                    dial_extras = _dial_extras(con)
                placed += dial_extras.get(enemy_id, 0)
                ceiling = _ceiling_for(placed, window, respawn)
                spots = gamedata.swell_spots_for(enemy_id) if hasattr(gamedata, "swell_spots_for") else 0
                swollen = _ceiling_for(placed + spots * (SWELL_MOST - 1), window, respawn)
                try:
                    element = int((enemy or {}).get("element", 0) or 0)
                except (TypeError, ValueError):
                    element = 0
                if stir_spans is None:
                    stir_spans = _stir_spans(con)
                breach = _worst_breach(list(times), window, ceiling, swollen,
                                       stir_spans.get(element, []) if spots > 0 else [])
                if breach is not None:
                    worst, allowed = breach
                    note(user_id, "IMPOSSIBLE", "spawn ceiling breached",
                         "%d kills of '%s' inside one %ds window; only %d exist, so "
                         "at most %d could have died. The live ceiling would have "
                         "refused this - it was not running."
                         % (worst, enemy_id, window, placed if allowed == ceiling
                            else placed + spots * (SWELL_MOST - 1), allowed))

    # --------------------------------------------------------------------- #
    # SUSPICIOUS checks. Legal today, far outside honest play. Ranked, never
    # enforced. Each prints the number it tripped on.
    # --------------------------------------------------------------------- #

    # S1 - overall sustained rate.
    for user_id, times in by_user.items():
        if len(times) < MIN_KILLS_FOR_RATE:
            continue
        span = max(times) - min(times)
        if span < MIN_SPAN_SECONDS_FOR_RATE:
            continue
        rate = len(times) / (span / 3600.0)
        if rate > HONEST_KILLS_PER_HOUR * SUSPICIOUS_RATE_MULTIPLE:
            note(user_id, "SUSPICIOUS", "sustained kill rate",
                 "%d kills over %.1fh = %.0f/hr, %.1fx the ~%d/hr honest baseline."
                 % (len(times), span / 3600.0, rate, rate / HONEST_KILLS_PER_HOUR,
                    HONEST_KILLS_PER_HOUR))

    # S2 - boss-family rate, and S4's median needs the same grouping, so gather
    # boss level_at here too.
    if _GAMEDATA_OK:
        for user_id, enemy_id, _slot, level_at, at in rows:
            enemy = gamedata.ENEMIES.get(enemy_id)
            if is_boss(enemy):
                boss_levels.setdefault(enemy_id, []).append((user_id, level_at))

        for (user_id, enemy_id), times in by_user_enemy.items():
            enemy = gamedata.ENEMIES.get(enemy_id)
            if not is_boss(enemy):
                continue
            if len(times) < MIN_BOSS_KILLS_FOR_RATE:
                continue
            span = max(times) - min(times)
            if span <= 0:
                continue
            rate = len(times) / (span / 3600.0)
            if rate > BOSS_SUSPICIOUS_PER_HOUR:
                note(user_id, "SUSPICIOUS", "boss farmed fast",
                     "%d kills of '%s' (%d hp) over %.2fh = %.0f/hr; honest boss "
                     "clears sit well under %d/hr."
                     % (len(times), enemy_id, int(enemy.get("max_hp", 0)),
                        span / 3600.0, rate, BOSS_SUSPICIOUS_PER_HOUR))

        # S4 - a boss killed far below the level players reach it at.
        #
        # The bar is set by the KILLERS, one representative level each - each
        # player's LOWEST level_at, "the level they first beat it at" - and NOT
        # by raw kill rows. That distinction is the whole point: a cheat with a
        # thousand boss kills at level 4 would drag a row-weighted median down to
        # 4 and then look normal against it. One vote per player denies them that.
        rep = {}                              # enemy_id -> {user_id: min level_at}
        for enemy_id, pairs in boss_levels.items():
            per_killer = {}
            for user_id, level_at in pairs:
                per_killer[user_id] = min(level_at, per_killer.get(user_id, level_at))
            rep[enemy_id] = per_killer
        for enemy_id, per_killer in rep.items():
            if len(per_killer) < MIN_BOSS_KILLERS_FOR_MEDIAN:
                continue
            levels = sorted(per_killer.values())
            median = levels[len(levels) // 2]
            floor = max(LOWLEVEL_BOSS_ABSOLUTE_FLOOR, int(median * LOWLEVEL_BOSS_MEDIAN_FRACTION))
            for user_id, low in per_killer.items():
                if low < floor:
                    note(user_id, "SUSPICIOUS", "boss killed under-levelled",
                         "first killed '%s' at level %d; its killers reach it at a "
                         "median of level %d." % (enemy_id, low, median))

    # W1 - THE BOOKS. Every account whose paid kills the server's own count
    # does not back up, or who tripped one of the books' checks. A third tier,
    # WATCHED: the first week of the books is for learning whether honest play
    # ever trips them, so this RANKS NOTHING ABOVE A REVIEW and never alarms -
    # it shows the numbers. Step 2 (a kill needs an agreed row) is decided
    # from what this says.
    for user_id, tally in books_matches(con).items():
        unproven = tally["short"] + tally["not_due"] + tally["unmatched"]
        if unproven:
            note(user_id, "WATCHED", "kills the books do not back up",
                 "%d paid kill(s) since the books began: %d agreed, %d short (died with "
                 "health the server still counted), %d not due (should not have been "
                 "there), %d the books never saw."
                 % (tally["reported"], tally["agreed"], tally["short"], tally["not_due"],
                    tally["unmatched"]))
    for user_id, kinds in books_flags(con).items():
        note(user_id, "WATCHED", "tripped the books' checks",
             "; ".join("%s x%d (latest: %s)" % (kind, count, detail)
                       for kind, (count, detail) in sorted(kinds.items())))

    # S3 - farming the ceiling-exempt enemy almost exclusively. One pass tallies
    # exempt kills per user; which enemies are exempt does not change within a
    # run, so it is decided once per enemy, not once per (user, enemy).
    if _GAMEDATA_OK:
        exempt_enemy = {}                     # enemy_id -> is it ceiling-exempt
        def _is_exempt(enemy_id):
            if enemy_id not in exempt_enemy:
                placed = gamedata.spawn_count_for(enemy_id) if gamedata.SPAWNS_EXPORTED else 0
                enemy = gamedata.ENEMIES.get(enemy_id)
                grants = enemy is None or enemy.get("grants_rewards", True)
                exempt_enemy[enemy_id] = (placed == 0 and grants)
            return exempt_enemy[enemy_id]

        exempt_by_user = {}
        for (u, enemy_id), t in by_user_enemy.items():
            if _is_exempt(enemy_id):
                exempt_by_user[u] = exempt_by_user.get(u, 0) + len(t)

        for user_id, times in by_user.items():
            total = len(times)
            if total < MIN_KILLS_FOR_DOMINANCE:
                continue
            exempt = exempt_by_user.get(user_id, 0)
            frac = exempt / float(total)
            if frac >= EXEMPT_DOMINANCE_FRACTION:
                note(user_id, "SUSPICIOUS", "farms the ceiling blind spot",
                     "%d of %d kills (%.0f%%) are ceiling-exempt enemies - the one "
                     "class of enemy the spawn ceiling cannot bound."
                     % (exempt, total, frac * 100))

    return dossier


def _has_table(con, name):
    return con.execute("SELECT 1 FROM sqlite_master WHERE type = 'table' AND name = ?",
                       (name,)).fetchone() is not None


def books_matches(con):
    """
    {user_id: {"reported", "agreed", "short", "not_due", "unmatched"}}: every
    kill report since the books' first row, matched to a combat_kills row for
    the same account and monster within BOOKS_MATCH_SECONDS. A row backs one
    report only; one with damage is preferred, since that is the account
    having hit it. {} on a database from before the books.
    """
    if not _has_table(con, "combat_kills"):
        return {}
    first = con.execute("SELECT MIN(at) FROM combat_kills").fetchone()[0]
    if first is None:
        return {}
    rows = {}
    for row_id, user_id, enemy_id, at, verdict, damage in con.execute(
            "SELECT id, user_id, enemy_id, at, verdict, damage FROM combat_kills"
            " WHERE at >= ? ORDER BY at", (first - BOOKS_MATCH_SECONDS,)):
        rows.setdefault((user_id, enemy_id), []).append([at, verdict, damage, False])
    out = {}
    for user_id, enemy_id, at in con.execute(
            "SELECT user_id, enemy_id, at FROM kill_reports WHERE at >= ? ORDER BY at", (first,)):
        tally = out.setdefault(user_id, {"reported": 0, "agreed": 0, "short": 0, "not_due": 0,
                                         "unmatched": 0})
        tally["reported"] += 1
        best = None
        for candidate in rows.get((user_id, enemy_id), ()):
            if candidate[3] or abs(candidate[0] - at) > BOOKS_MATCH_SECONDS:
                continue
            if best is None or (candidate[2] > 0 and best[2] <= 0) or \
                    ((candidate[2] > 0) == (best[2] > 0) and abs(candidate[0] - at) < abs(best[0] - at)):
                best = candidate
        if best is None:
            tally["unmatched"] += 1
            continue
        best[3] = True
        tally[best[1] if best[1] in ("agreed", "short", "not_due") else "short"] += 1
    return out


def books_flags(con):
    """{user_id: {kind: (count, latest detail)}} from combat_flags."""
    if not _has_table(con, "combat_flags"):
        return {}
    out = {}
    for user_id, kind, count, detail, _last in con.execute(
            "SELECT user_id, kind, SUM(count), "
            " (SELECT f2.detail FROM combat_flags f2 WHERE f2.user_id = f.user_id AND f2.kind = f.kind"
            "  ORDER BY f2.last_at DESC, f2.id DESC LIMIT 1), MAX(last_at)"
            " FROM combat_flags f GROUP BY user_id, kind"):
        out.setdefault(user_id, {})[kind] = (int(count), detail)
    return out


def books_summary(con):
    """One line on what the books judged, or None before they began."""
    if not _has_table(con, "combat_kills"):
        return None
    counts = dict(con.execute("SELECT verdict, COUNT(*) FROM combat_kills GROUP BY verdict").fetchall())
    if not counts:
        return None
    first = con.execute("SELECT MIN(at) FROM combat_kills").fetchone()[0]
    import time as _time
    return "books: %d kill rows since %s - %d agreed, %d short, %d not due" % (
        sum(counts.values()), _time.strftime("%d %b %Y", _time.gmtime(first)),
        counts.get("agreed", 0), counts.get("short", 0), counts.get("not_due", 0))


# The run areas whose deaths pay a chest, not an ordinary kill (kill/services.py
# RUN_AREAS): the Endless (game 0.159.0) and the Forge (0.160.0).
RUN_GAMES = ("endless", "forge")


def receipts_backing(con, days=RECEIPTS_DAYS, now=None, endless=False, game=None):
    """
    The kills paid in the last `days` days (since the books began, if later),
    each put to the books as the receipts switch would: {"paid", "backed",
    "short", "not_due", "never", "since", "never_by_enemy": {enemy: n}} -
    "backed" would have been paid, the rest not. None before the books began.
    One books row backs one kill, the oldest first, as in kill/data.py.

    ONE PLACE'S DEATHS FOR ONE PLACE'S KILLS (game 0.159.0), as kill/data.py's
    receipt_for(): an ordinary kill is put only to deaths outside the Endless;
    with `endless`, the Endless's chest kills (minigame_kills) only to the
    Endless's - what ELUSION_ENDLESS_RECEIPTS would pay. `game` is any run
    (0.160.0: "forge", what ELUSION_FORGE_RECEIPTS would pay); `endless` is
    game="endless".
    """
    if endless:
        game = "endless"
    if game is not None and game not in RUN_GAMES:
        return None
    if not _has_table(con, "combat_kills"):
        return None
    if game is not None and not _has_table(con, "minigame_kills"):
        return None
    first = con.execute("SELECT MIN(at) FROM combat_kills").fetchone()[0]
    if first is None:
        return None
    import time as _time
    since = max(int(first), int((now if now is not None else _time.time()) - days * 86400))
    rows = {}
    if game is not None:
        place, places = "area = ?", (game,)
    else:
        place, places = "area NOT IN (%s)" % ", ".join("?" * len(RUN_GAMES)), RUN_GAMES
    for at, user_id, slot, enemy_id, verdict in con.execute(
            "SELECT at, user_id, slot, enemy_id, verdict FROM combat_kills WHERE at >= ? AND %s"
            " ORDER BY at, id" % place, (since - RECEIPT_SECONDS,) + tuple(places)):
        rows.setdefault((user_id, enemy_id), []).append([at, slot, verdict, False])
    out = {"paid": 0, "backed": 0, "short": 0, "not_due": 0, "never": 0, "since": since,
           "never_by_enemy": {}}
    if game is not None:
        paid, asked = ("SELECT user_id, slot, enemy_id, at FROM minigame_kills WHERE game = ? AND at >= ?"
                       " ORDER BY at, id"), (game, since)
    else:
        paid, asked = "SELECT user_id, slot, enemy_id, at FROM kill_reports WHERE at >= ? ORDER BY at, id", (since,)
    for user_id, slot, enemy_id, at in con.execute(paid, asked):
        out["paid"] += 1
        near = [r for r in rows.get((user_id, enemy_id), ())
                if not r[3] and at - RECEIPT_SECONDS <= r[0] <= at + RECEIPT_WAIT_SECONDS and r[1] in (slot, -1)]
        agreed = [r for r in near if r[2] == "agreed"]
        if agreed:
            agreed[0][3] = True
            out["backed"] += 1
        elif near:
            out["not_due" if near[0][2] == "not_due" else "short"] += 1
        else:
            out["never"] += 1
            out["never_by_enemy"][enemy_id] = out["never_by_enemy"].get(enemy_id, 0) + 1
    return out


def receipts_line(backing, days=RECEIPTS_DAYS, endless=False, game=None):
    """The one line killwatch prints about switching the receipts on - or,
    with `endless`, the Endless's (ELUSION_ENDLESS_RECEIPTS), or with `game`
    that run's ("forge": ELUSION_FORGE_RECEIPTS)."""
    if backing is None:
        return None
    if endless:
        game = "endless"
    label, what = ("%s receipts" % game, "chest kills") if game else ("receipts", "kills")
    if backing["paid"] == 0:
        return "%s: no %s paid in the last %d days to measure them by" % (label, what, days)
    worst = sorted(backing["never_by_enemy"].items(), key=lambda kv: (-kv[1], kv[0]))[:3]
    return ("%s: of %d %s paid in the last %d days, %d (%.1f%%) had the books' receipt; "
            "%d short, %d not due, %d never seen%s" % (
                label, backing["paid"], what, days, backing["backed"], 100.0 * backing["backed"] / backing["paid"],
                backing["short"], backing["not_due"], backing["never"],
                (" (%s)" % ", ".join("%s %d" % kv for kv in worst)) if worst else ""))


# WHAT THE RECEIPTS REFUSE (15 Nov 2026). The receipts line above counts the
# kills that were PAID, and a kill the switch refused is never paid - the game
# waits, then says the server did not see the fight, and nothing is written.
# So "100% backed" could not show an honest player being turned away. Every
# death the books did not back (SHORT or NOT DUE) is a kill the switch refuses,
# so here they are by area: one player's run of them is a test or a cheat, many
# players' is a rule that needs fixing before more is switched on.
def refused_by_area(con, days=RECEIPTS_DAYS, now=None):
    """[(area, verdict, rows, players)] - the books' deaths in the last `days`
    days that were not AGREED, most first. [] without the books."""
    if not _has_table(con, "combat_kills"):
        return []
    since = int(now if now is not None else time.time()) - int(days) * 86400
    rows = con.execute(
        "SELECT area, verdict, COUNT(*), COUNT(DISTINCT user_id) FROM combat_kills"
        " WHERE at >= ? AND verdict IN ('short', 'not_due') GROUP BY area, verdict", (since,)).fetchall()
    return sorted(((str(r[0]), str(r[1]), int(r[2]), int(r[3])) for r in rows), key=lambda r: (-r[2], r[0], r[1]))


def refused_line(rows, days=RECEIPTS_DAYS):
    """One line for refused_by_area(), saying "receipts" so a grep for the
    receipts lines finds it too."""
    if not rows:
        return "refused by receipts: none - every death the books judged in the last %d days was agreed" % days
    parts = ["%s %d %s (%d player%s)" % (area, n, verdict.replace("_", " "), players, "" if players == 1 else "s")
             for area, verdict, n, players in rows]
    shown = ", ".join(parts[:6]) + (", ..." if len(parts) > 6 else "")
    return ("refused by receipts: %d deaths in the last %d days the books did not back, so their kills are"
            " refused while the switch is on - %s" % (sum(r[2] for r in rows), days, shown))


def _rank(dossier):
    """Worst first: any IMPOSSIBLE outranks all SUSPICIOUS, and SUSPICIOUS all
    WATCHED; then more findings before fewer. So the account a defence broke on
    is always at the top."""
    def key(item):
        _uid, d = item
        hard = sum(1 for t, _s, _x in d["findings"] if t == "IMPOSSIBLE")
        soft = sum(1 for t, _s, _x in d["findings"] if t == "SUSPICIOUS")
        watched = sum(1 for t, _s, _x in d["findings"] if t == "WATCHED")
        return (-hard, -soft, -watched)
    return sorted(dossier.items(), key=key)


# THE MOVES THE BOOKS WROTE DOWN (14 Nov), for presence.py's HELD TO A WALK:
# before ELUSION_HOLD_MOVES is switched on, which areas honest play "jumps" or
# walks "too_quick" in - a place where the game moves its player on purpose
# shows up here as many players, a cheat as one. --moves prints them and
# nothing else.
MOVE_KINDS = ("jumped", "too_quick")


def moves_by_area(con, days=14, now=None):
    """[(area, kind, flags, players, newest detail)], most flags first, from
    combat_flags over the last `days` days. [] without the table."""
    if not _has_table(con, "combat_flags"):
        return []
    since = int(now if now is not None else time.time()) - int(days) * 86400
    marks = ",".join("?" * len(MOVE_KINDS))
    rows = con.execute(
        "SELECT area, kind, SUM(count), COUNT(DISTINCT user_id),"
        " (SELECT f2.detail FROM combat_flags f2 WHERE f2.area = f.area AND f2.kind = f.kind"
        "  ORDER BY f2.last_at DESC LIMIT 1)"
        " FROM combat_flags f WHERE kind IN (%s) AND last_at >= ? GROUP BY area, kind" % marks,
        MOVE_KINDS + (since,)).fetchall()
    return sorted(((str(r[0]), str(r[1]), int(r[2] or 0), int(r[3] or 0), str(r[4] or "")) for r in rows),
                  key=lambda r: (-r[2], r[0], r[1]))


def moves_lines(rows, days=14):
    if not rows:
        return ["moves: no jump or too-quick walk written down in %d days" % days]
    lines = ["moves, last %d days (area, kind, flags, players, the newest):" % days]
    for area, kind, flags, players, detail in rows:
        lines.append("  %-16s %-9s %6d  %4d player(s)  %s" % (area or "-", kind, flags, players, detail))
    return lines


def main():
    ap = argparse.ArgumentParser(description="Read-only watch over claimed kills (E-3).")
    ap.add_argument("--db", default=os.environ.get("ELUSION_DB", "elusion.db"),
                    help="database to read (default: $ELUSION_DB or elusion.db)")
    ap.add_argument("--window", type=int, default=KILL_WINDOW_SECONDS,
                    help="spawn-ceiling window in seconds (must match the server)")
    ap.add_argument("--respawn", type=float, default=KILL_RESPAWN_FLOOR_SECONDS,
                    help="respawn floor in seconds (must match the server)")
    ap.add_argument("--limit", type=int, default=20,
                    help="how many flagged accounts to print (0 = all)")
    ap.add_argument("--quiet", action="store_true",
                    help="print nothing unless an IMPOSSIBLE (alarm) finding exists")
    ap.add_argument("--days", type=int, default=RECEIPTS_DAYS,
                    help="how many days the receipts line measures (default %d)" % RECEIPTS_DAYS)
    ap.add_argument("--moves", action="store_true",
                    help="print the jumps and too-quick walks the books wrote down, by area, and nothing else")
    args = ap.parse_args()

    if not os.path.exists(args.db):
        print("[KILLWATCH] FAIL: no database at %s" % args.db, file=sys.stderr)
        sys.exit(2)

    if args.moves:
        con = sqlite3.connect("file:%s?mode=ro" % args.db, uri=True)
        try:
            for line in moves_lines(moves_by_area(con, days=args.days), days=args.days):
                print(line)
        except sqlite3.Error as exc:
            print("[KILLWATCH] FAIL: could not read the database: %s" % exc, file=sys.stderr)
            sys.exit(2)
        finally:
            con.close()
        sys.exit(0)

    con = sqlite3.connect("file:%s?mode=ro" % args.db, uri=True)
    try:
        dossier = analyze(con, window=args.window, respawn=args.respawn)
        books_line = books_summary(con)
        receipt_line = receipts_line(receipts_backing(con, days=args.days), days=args.days)
        run_lines = [receipts_line(receipts_backing(con, days=args.days, game=game), days=args.days, game=game)
                     for game in RUN_GAMES]
        if _has_table(con, "combat_kills"):
            run_lines.append(refused_line(refused_by_area(con, days=args.days), days=args.days))
    except sqlite3.Error as exc:
        print("[KILLWATCH] FAIL: could not read the database: %s" % exc, file=sys.stderr)
        sys.exit(2)
    finally:
        con.close()

    ranked = _rank(dossier)
    hard_accounts = [(u, d) for u, d in ranked
                     if any(t == "IMPOSSIBLE" for t, _s, _x in d["findings"])]

    # --quiet is the cron voice: silent unless a wall came down. The SUSPICIOUS
    # list is a review, not a page, so it waits for a run you are watching.
    if args.quiet and not hard_accounts:
        sys.exit(0)

    shown = ranked if args.limit == 0 else ranked[:args.limit]

    print("=" * 68)
    print("  ELUSION KILLWATCH - %s" % args.db)
    if not _GAMEDATA_OK:
        print("  !! gamedata did not load (%s)" % _GAMEDATA_ERR)
        print("  !! IMPOSSIBLE checks are DARK; only behavioural review ran.")
    if books_line:
        print("  %s" % books_line)
    if receipt_line:
        print("  %s" % receipt_line)
    for line in run_lines:
        if line:
            print("  %s" % line)
    print("=" * 68)

    if not dossier:
        print("  clean - no account tripped a check.")
        print("=" * 68)
        sys.exit(0)

    for user_id, d in shown:
        who = d["username"] or "(deleted)"
        print("  #%-6s %s" % (user_id, who))
        for tier, signal, detail in d["findings"]:
            print("     [%-10s] %s" % (tier, signal))
            print("                  %s" % detail)
    if args.limit and len(ranked) > len(shown):
        print("  ... and %d more flagged account(s); raise --limit to see them."
              % (len(ranked) - len(shown)))

    print("=" * 68)
    print("  %d IMPOSSIBLE (a defence was not running - fix now), "
          "%d account(s) to review."
          % (len(hard_accounts), len(ranked) - len(hard_accounts)))
    print("=" * 68)

    # Non-zero ONLY on an alarm. A review pile is not a page.
    sys.exit(1 if hard_accounts else 0)


if __name__ == "__main__":
    main()
