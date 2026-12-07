"""world/schema.py - world/'s tables:
world_ticks, one row per stir of the stirring lands, and (game 0.186.0)
world_signs, the signs the owner places in the game - and seed_signs(), which
puts the first ones in once.

Until 19 Oct these were in app.py's init_db(), and they moved word for word.

WHY HERE. A table lives with the one area that adds its rows; what the core
writes, or what several areas add rows to, stays in init_db() (ARCHITECTURE.md).
init_db() calls create() with the other packages', after the core's tables and
before any migration - the order, and why, is written out there.

INDENTED AS IT WAS IN init_db(), so the CREATE text SQLite keeps in the
database is the text it kept before the move.
"""

SCHEMA = """
        -- THE STIRRING LANDS (game 0.46.0): one row per stir, numbered from 1.
        -- element is Element.Type 1-7; chosen_by '' when the world picked it,
        -- the owner's name when they stirred it by hand.
        CREATE TABLE IF NOT EXISTS world_ticks (
            tick       INTEGER PRIMARY KEY,
            element    INTEGER NOT NULL,
            started_at INTEGER NOT NULL,
            ends_at    INTEGER NOT NULL,
            chosen_by  TEXT    NOT NULL DEFAULT ''
        );

        -- THE WORLD'S SIGNS (game 0.186.0): words the owner and the co-owners
        -- place in the game, read by everybody in the area. area is the
        -- game's area id; x, y where the sign stands, in that area's pixels.
        CREATE TABLE IF NOT EXISTS world_signs (
            id          INTEGER PRIMARY KEY AUTOINCREMENT,
            area        TEXT    NOT NULL,
            x           REAL    NOT NULL,
            y           REAL    NOT NULL,
            body        TEXT    NOT NULL,
            created_at  INTEGER NOT NULL,
            updated_at  INTEGER NOT NULL,
            updated_by  TEXT    NOT NULL DEFAULT ''
        );

        CREATE INDEX IF NOT EXISTS idx_world_signs_area ON world_signs(area);
"""


def create(db):
    """Every table and index above, each IF NOT EXISTS, so nothing happens on a
    database that has them. An executescript, which commits first: init_db()
    calls this before its migrations begin."""
    db.executescript(SCHEMA)


def seed_signs(db, now, signs, seeded_key):
    """THE FIRST SIGNS, ONCE (game 0.186.0): `signs` - (area, x, y, words)
    each - written the first time a server boots with world_signs, and a
    server_settings row (seeded_key) says it was done. Never again: a sign
    the owner deletes stays deleted. db.execute only - init_db() runs this
    inside its one migration transaction."""
    if db.execute("SELECT 1 FROM server_settings WHERE key = ?", (seeded_key,)).fetchone() is not None:
        return
    for area, x, y, words in signs:
        db.execute(
            "INSERT INTO world_signs (area, x, y, body, created_at, updated_at, updated_by)"
            " VALUES (?, ?, ?, ?, ?, ?, '')",
            (area, float(x), float(y), words, int(now), int(now)),
        )
    db.execute(
        "INSERT INTO server_settings (key, value, updated_by, updated_at) VALUES (?, ?, 'seed', ?)",
        (seeded_key, str(len(signs)), int(now)),
    )
