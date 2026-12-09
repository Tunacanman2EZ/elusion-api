"""playtime/schema.py - playtime/'s tables (game 0.189.0). init_db() calls
create() with the other packages', after the core's tables."""

SCHEMA = """
        -- HOW LONG AN ACCOUNT HAS PLAYED (game 0.189.0): seconds counted from
        -- its heartbeats, and its last beat - see playtime/__init__.py.
        CREATE TABLE IF NOT EXISTS play_time (
            user_id  INTEGER PRIMARY KEY REFERENCES users(id) ON DELETE CASCADE,
            seconds  INTEGER NOT NULL DEFAULT 0,
            beat_at  INTEGER NOT NULL DEFAULT 0
        );

        -- AND EACH CHARACTER (by its slot): emptied when the character is.
        CREATE TABLE IF NOT EXISTS hero_play_time (
            user_id  INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
            slot     INTEGER NOT NULL,
            seconds  INTEGER NOT NULL DEFAULT 0,
            PRIMARY KEY (user_id, slot)
        );
"""


def create(db):
    """Both tables, IF NOT EXISTS: nothing happens on a database that has them."""
    db.executescript(SCHEMA)
