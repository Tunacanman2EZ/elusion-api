"""playtime - how long a player has played (game 0.189.0).

The owner: "what if players want to know when they created their acc how long
they have been playing also". The account's day is the users row's own
created_at, kept since the first account; the time played is new, counted
here from this version on - nothing before it can be known.

COUNTED BY THE SERVER, FROM THE HEARTBEAT. Every game in play asks for the
broadcasts every 15 seconds (characterhud.gd), naming the character it plays.
Each of those beats adds the seconds since the ACCOUNT's last beat - when there
were any, and no more than PLAY_GAP_MOST - to the account and to that
character. So a game left closed counts nothing, a long gap (asleep, offline,
the server down) counts nothing past its first beat back, and beats that come
close together - a poll and a retry, the moment between one sign-in ending and
the next starting - count the clock once: the gap is the account's, not the
session's. The game never says how long it played; it cannot be talked into
hours.

    schema.py    the two tables: play_time (one row an account), hero_play_time
                 (one an account's character slot)
    services.py  the arithmetic: what a gap is worth, and the answer's shape
    data.py      the SQL
    routes.py    GET /api/account/time, the player's own

Emptied with the account (accountdelete/'s OWN_TABLES) and a character's with
the character (saves/data.py drop()): the next character in that slot starts
at nothing.
"""
from .routes import register  # noqa: F401
from .services import PLAY_GAP_MOST  # noqa: F401
from . import data, services


def count_beat(db, user_id, slot, now):
    """One heartbeat of `user_id`'s, playing `slot` (None when the game did not
    say): the seconds since the account's last beat added to the account and to
    the character. Returns the seconds counted. db.execute only - the poll's
    transaction commits it."""
    last = data.last_beat(db, user_id)
    gained = services.counted(now - last if last else None)
    data.add(db, user_id, gained, now)
    if gained > 0 and slot is not None and int(slot) >= 0:
        data.add_hero(db, user_id, int(slot), gained)
    return gained
