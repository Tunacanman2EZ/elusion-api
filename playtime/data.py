"""playtime/data.py - the SQL. Every statement names the account by the id it
is handed (the caller's own, from the token)."""


def created_at(db, user_id):
    """The day the account was made (seconds since 1970)."""
    row = db.execute("SELECT created_at FROM users WHERE id = ?", (user_id,)).fetchone()
    return int(row["created_at"]) if row is not None else 0


def last_beat(db, user_id):
    """The account's last beat (seconds since 1970), or 0 with none yet."""
    row = db.execute("SELECT beat_at FROM play_time WHERE user_id = ?", (user_id,)).fetchone()
    return int(row["beat_at"]) if row is not None else 0


def add(db, user_id, seconds, now):
    """`seconds` more for the account, and `now` its last beat."""
    db.execute(
        "INSERT INTO play_time (user_id, seconds, beat_at) VALUES (?, ?, ?)"
        " ON CONFLICT(user_id) DO UPDATE SET seconds = seconds + excluded.seconds,"
        " beat_at = excluded.beat_at",
        (user_id, int(seconds), int(now)),
    )


def add_hero(db, user_id, slot, seconds):
    db.execute(
        "INSERT INTO hero_play_time (user_id, slot, seconds) VALUES (?, ?, ?)"
        " ON CONFLICT(user_id, slot) DO UPDATE SET seconds = seconds + excluded.seconds",
        (user_id, int(slot), int(seconds)),
    )


def played(db, user_id):
    row = db.execute("SELECT seconds FROM play_time WHERE user_id = ?", (user_id,)).fetchone()
    return int(row["seconds"]) if row is not None else 0


def heroes(db, user_id):
    """(slot, seconds) for each of the account's characters that has any - only
    slots that hold a character now."""
    return [(int(r["slot"]), int(r["seconds"])) for r in db.execute(
        "SELECT h.slot, h.seconds FROM hero_play_time h"
        " JOIN saves s ON s.user_id = h.user_id AND s.slot = h.slot"
        " WHERE h.user_id = ? ORDER BY h.slot", (user_id,)).fetchall()]
