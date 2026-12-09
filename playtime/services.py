"""playtime/services.py - the arithmetic, pure: what a gap between two beats
is worth, and the answer GET /api/account/time gives."""

# A gap longer than this between two beats counted nothing: the game was not
# running (or could not reach the server) for most of it. The broadcast poll
# beats every 15 seconds, and the server calls a player online for 45 after
# their last (ONLINE_WINDOW_SECONDS) - the same line.
PLAY_GAP_MOST = 45


def counted(gap):
    """The seconds a gap between two beats adds: all of it up to PLAY_GAP_MOST,
    none past it, none for a first beat (None) or a clock gone backwards."""
    if gap is None or gap <= 0 or gap > PLAY_GAP_MOST:
        return 0
    return int(gap)


def answer(created_at, played, heroes, now):
    """The route's JSON: when the account was made, the seconds it has played,
    and each character slot's seconds (slots as strings, as JSON keys are)."""
    return {
        "created_at": int(created_at or 0),
        "played": max(0, int(played or 0)),
        "heroes": {str(int(slot)): max(0, int(seconds)) for slot, seconds in heroes},
        "now": int(now),
    }
