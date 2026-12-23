# Guide: traps

Covers migrations, start-up order, the write lock, WAL backups, JSON, deleting shared things.
Search this file for a heading; do not read it whole.

<!-- The sections below are moved word for word from CLAUDE.md (API, 23 Dec 2026). -->

## Traps

### CREATE TABLE IF NOT EXISTS does nothing to an existing table

Adding a column to the schema block changes nothing for a database that already
has that table. A real schema change needs a migration that rebuilds it — see
`_migrate_bank_to_account()`, which re-keys `bank_items` and pools the old
per-character gold onto the account.

What makes this dangerous is that **151 tests passed while the live server was
broken**. The suite builds a fresh database every run, and the fresh one got the
new schema. If you change a table, add a migration test that starts from the old
shape — the `MIGRATION` section exists for exactly that.

### A counter added by migration starts at zero and looks broken

`_migrate_add_column(db, "users", "deaths", "INTEGER NOT NULL DEFAULT 0")` gives
every existing account a zero, and there is nothing to backfill it from — a
death before that line existed left no row anywhere. So the first thing the
kingdom board said after the column shipped was **"Nobody has died yet"**, on a
world whose ledger plainly showed thousands of gold *paid to cheat death*.

Both figures were right. The ledger is a LOG and had the history; the counter is
a TALLY and started the day it was added. A tally and a log disagreeing about
the past is not a bug, it is the difference between the two shapes — and it will
happen again the next time a counter is added to a live database.

**The distinction to hold on to: a counter can only ever describe the future.**
If the history matters, derive the figure from the log instead (the kingdom
total is derived for exactly this reason and says so), or accept that the
counter has a birthday and say so on screen.

`deathwatch.py` is the read-only script that tells these apart on a live
database — deaths per account, the stored hp of every character, and every
revive in both ledgers with its date. It is worth running before believing a
counter is broken, because the answer is usually "the deaths are older than the
column".

### A screen with two exits is two migrations, and only one got done

`POST /api/character/revive` was moved onto the server under a comment that
begins **"THE SERVER DOES ALL THREE THINGS THAT USED TO HAPPEN HERE"**. The
button next to it on the same screen - the one that pays nothing and loses
everything carried - was left exactly as it was, writing full hp into the save
slot on the client and zeroing the carry gold in the same local dictionary.

Both halves were wrong, and in **opposite** directions, which is why neither
was noticed:

- **The heal was a client decision.** The next status push arrived as a rise
  from hp 0 to hp 504 with nothing authorising it, and `_reconcile_heals()`
  clamped it to what five seconds of regeneration could produce:

      unexplained heal: hp +504 vs regen 53 + granted 0
      heal clamped: hp 504 -> 52

  Full bars on screen, a corpse on 52 hp after a relog. **The reconciler was
  not the bug.** It was the only part of the system telling the truth, and the
  log line named the missing piece precisely - `granted 0`, meaning no route
  had authorised anything.

- **The penalty was also a client decision, and it did nothing at all.** `gold`
  is in `SERVER_OWNED_STATS`, so `PUT /api/player/status` ignores whatever
  balance a client sends. The carry gold was zeroed locally, never destroyed
  here, and came back in full on the next login. The empty inventory *did*
  stick, because losing items is a loss and only gains are reconciled. So true
  death took the items, refunded the gold, and left the character unplayable.

`POST /api/character/respawn` is the other half of the migration. It refuses a
living character (409, same as revive), burns the carry gold through
`gold_delta()` under the reason `death`, empties `carry_items`, takes off and
destroys everything worn (`saves.equipment` becomes `{}`, named in `gear_lost`),
puts the pet away unless the bank holds one (`active_pet_id` becomes `''`,
`pet_lost`; 0.56.2 - before, only the game cleared it), refills the three pools
to the **bare** class curve, and writes a `consume_grants` row so the client's
next sync is explained instead of clamped.

**Worn gear is lost with the bag** since day 2. The owner, after dying: "gear
is not dropping on full death" - it never had. Nothing is exempt, mythic weapons
included; a paid revive keeps everything, and the bank is the only thing a full
death cannot reach. The maxima are derived as if wearing nothing, because after
the commit that is the truth: deriving from the row would refill to a ceiling an
amulet set and leave hp above the new one. `test_gearbonus.py`, "ACCEPTING DEATH
TAKES EVERYTHING WORN", holds it, including a stale save that names the old
gear and changes nothing.

**The lesson is about forks, not about death.** When a decision moves from the
client to the server, the thing to grep for is not the function you moved - it
is every other branch that reached the same state. Two buttons on one screen
both ended with a character alive at full health; one of them was migrated and
the other kept its own copy of the answer for months.

**And: a clamp is a symptom report, not a failure.** `_reconcile_heals()` logs
before it trims, with the numbers. Any `unexplained heal` line in a live log is
either a cheat or a path that has not been migrated yet, and this one had been
printing the answer every time somebody died.

### Routes below app.run() never register

`app.run()` blocks, so anything defined after it is parsed and then never
reached. The entry point sits at the very end of the file with a comment saying
why. A route that 404s despite existing is either this or a stale process.

### init_db() runs at import time

Helpers defined further down the file do not exist yet when it runs. Table
creation belongs in the schema block, not in a function called from it. This
produced a `NameError` on startup once.

**A package's tables are in its `schema.py`** (19 Oct), imported above
init_db(), which calls each `create(db)` once, after the core's own block and
before the first migration - a create() is an executescript, which commits,
so never call one among the migrations. A new column on a package's table
goes in its CREATE (new databases) and its `upgrade()` (old ones). After any
schema change you mean, run `python test_schema.py --write-fixture` and read
the fixture's diff before committing it: that diff is the schema change.

### A setting read before the .env is a setting the .env cannot set

app.py read its `.env` with a helper four hundred lines down. `import gamedata`
at the top had already taken `ELUSION_GAMEDATA`, `DB_PATH` had taken
`ELUSION_DB` and `TRUSTED_PROXY_HOPS` had taken `ELUSION_TRUSTED_PROXIES`, so
those three in a `.env` did nothing, and `wsgi.py`'s preflight - which reads
everything before importing app - saw none of the file. Found standing up the
live server; the server itself was fine, because systemd sets the environment
before Python starts.

`envfile.py` is the fix, and it is a module so the rule is about position, not
discipline: `import envfile; envfile.load()` are the first two statements of
app.py and come before the preflight in wsgi.py. **Nothing goes above them.**
A real environment variable still wins over the file. `test_deploy.py` checks
the order with `ast` and boots a copy of both files with nothing but a `.env`.

**Every setting is checked in one place** (0.86.1): `envfile.check_env()`,
pure, run first by wsgi.py - refusing what leaks (the mail console, direct
voice, debug) or would crash (a port that is not a number), warning about what
only switches a feature off, and naming any `ELUSION_` key nobody reads. **A
new setting goes in `envfile.KNOWN` and `.env.example`**, or test_deploy.py
section G fails naming it.

### A WAL database copied is a WAL database

The live database runs in WAL mode, and SQLite's backup API copies the mode with
the pages. Opening a WAL file at all, even read-only, creates a `-wal` and a
`-shm` beside it, so the first night's backup on the live server was three
files and the pruning only knew about one. `backup_db.py` switches every copy to
`journal_mode=DELETE`, reads the header bytes before `verify()` opens anything,
and settles or sweeps leftovers - but only under names it writes, because a
lone `elusion.db-wal` in somebody's folder may be a live database's unfolded
transactions. `test_deploy.py`.

### A whole-bag save built before another change undoes it

`PUT /api/character/inventory` replaced the whole carry, and every other route
that changes the carry - a loot take, a cook, a catch, a purchase, an equip, a
consume - writes it too, while the game saved on a two-second debounce. So a
save built after one of those and landing after the next undid the next one:
on day 1, cooking a stack of twelve, one cooked fish in every few was gone.
`based_on` fixed it then (the save named the bag it was built on, and a stale
one got 409 and the server's bag); `test_gathering.py` still reproduces it.

**Then the trap was removed rather than guarded.** The bag and the bank are
the server's now (ONE CELL AT A TIME in app.py): a drag is
`POST /api/character/inventory/move`, the bin is `.../discard`, a pile is
`.../cash`, and the bank has `/api/bank/move` and `/api/bank/discard`. A
player's whole-bag and whole-bank writes are answered with the server's grid
and `ignored`; build 2 of the game does not send them. The `based_on` and
trade-resync 409s are still in `write_inventory()` (carry/routes.py) for a
build-1 game. **A new route that changes a grid takes one cell and the item
the game saw in it** - `_grid_move()` / `_grid_discard()` (carry/'s since 18
Oct, under the names they had), and `_carry_resync()` / bank/'s `resync()`
for the 409 - and answers with the whole grid. `test_bagmoves.py`.

### A read before the first write is outside the transaction

sqlite3 opens a transaction at the first INSERT, UPDATE or DELETE, not at the
first SELECT. So a route that read a balance, worked out the new one in Python
and wrote it back could be run twice at once, with both reading the old figure.
On day 1 this lost XP from every pair of kills one swing produced (six kills
sent together banked 99 of 676), and the same shape let one loot cell pay five
times, one potion explain five heals and one purse be deposited twice.

**THE WRITE LOCK** (top of the DATABASE section) is the fix, and it is one rule:
`get_db()` runs `BEGIN IMMEDIATE` for every POST, PUT, PATCH and DELETE, before
the route reads anything, and `_WriteLockedConnection` takes the lock again after
each `commit()`, so a route that commits part-way is still covered. A new write
route gets it without anyone remembering.

- **`@no_write_lock` is for slow work only**: a password hash or a picture
  fetch, which must not make every other player's write wait. There are nine;
  `test_concurrency.py` names them, so adding a tenth fails the suite until
  somebody writes down why. A route that opts out must not add up a balance from
  what it read before its first write.
- **A GET that writes is not covered.** The broadcast poll stamps presence and
  hands over a resync flag; neither adds to anything it read. Do not give a GET
  a read-then-write.
- **It costs nothing measurable.** SQLite already has one writer at a time;
  `loadtest.py` on the kill route was ~550 writes/s before and after.
- **`test_concurrency.py`** sends real requests together on real threads and
  holds each route's read-to-write window open for 50 ms, so the old race fails
  every run rather than now and then.

### The heal check's clock is pools_at, not updated_at

`_reconcile_heals()` allows the regeneration that fits between the stored
pools and the new ones, so it has to know when the stored pools were written.
It read `updated_at`, which a kill, a loot take, a skill tick, a gold move and
an equip all bump without touching hp or mana. A player who stood still for
twenty seconds, killed something and saved a moment later was allowed two
seconds of regeneration; seen live on day 1 as `mana +19 vs regen 8` while
picking up coins, and clamped once the gap was wide enough.

`saves.pools_at` is written by every write that sets hp, mana or stamina - the
status write, revive, respawn, a new character - and by nothing else. A row
from before the column reads 0 and falls back to `updated_at`. The status
write moving it matters as much as the others not moving it: if it stood
still, an hour-old clock would pay for any heal. `test_healing.py`, "Something
else wrote the row in between", holds both directions.

### JSON has no integer type

The client is Godot, which parses every JSON number as a float. `88` goes out
and `88.0` comes back. Anything the client sends is coerced on arrival —
`parse_stat()`, `int()` inside a try — and anything sent to it should be a real
int, because Godot's comparisons are type-strict and a float that should be an
int has cost this project a full day already.

### A lone surrogate is legal JSON and cannot be stored

`"\ud800"` with no partner parses into a Python `str` that cannot be encoded as
UTF-8, so the first database write that touched it raised - a chat message, a
character save or an email address came back as a 500. `_StrictJSONProvider`
(top of app.py, `app.json = ...`) refuses it while parsing, so
`get_json(silent=True)` sees `None` and every route gives its ordinary "not
JSON" 400. A route that parses a body some other way does not get this for
free.

### Use SystemRandom for anything a player benefits from predicting

Python's default RNG is a Mersenne Twister and its state is reconstructible from
624 observed outputs. A loot table is a very long game, so `gamedata.py` uses
`random.SystemRandom()`.

### One rule, two validators

The stack ceiling was added to `_parse_positional_items()` and the backpack
route kept accepting a billion potions, because that route had its own copy of
the same twenty lines. There is now one validator, and a test asserting the bank
and the backpack are bound by the same rule — because that is the failure a
future change would otherwise reintroduce.

### Deleting the row that points at a thing is not deleting the thing

`POST /api/chat/delete` removed the `chat_messages` row and left `chat_images`
alone. The picture went on being served — to everyone who was in the channel when
it was posted, because they already hold the id — with
`Cache-Control: max-age=31536000, immutable` on the response and nothing but the
128MB eviction loop ever removing a row. A mod deleting an offensive picture only
stopped it reaching the people who had never seen it.

Two things to carry from it:

- **Ask what a delete actually revokes.** "The line is gone from the feed" and
  "the bytes are unreachable" are different claims, and the first one looks like
  the second from the moderator's side.
- **Reference count before you drop shared storage.** `store_image()` (chat/data.py) is
  `INSERT OR IGNORE` on a content hash, so the same picture posted twice is ONE
  row under two messages, possibly in two channels. Deleting the row on the first
  message would blank the picture under a second, innocent line. Count what still
  names it and drop at zero. The route reports `image_dropped` either way.

The consequence of content addressing that nobody had written down: **a whispered
picture is only as private as its bytes are rare.** Post the same image in world
chat and it is the same row and the same id, so the whisper was never private.
That is the right trade for a game chat — it should just be a known one.

### A feed that can only grow cannot be moderated

The same idea one layer up, and the bigger half of it. `GET /api/chat` answers
*"messages with an id greater than `since`"*. That is the right question for a
growing log and it **cannot express the opposite one**: something you were already
given is no longer true.

So `/api/chat/delete` removed the row, the message stopped reaching anybody who
had not read it yet, and it did nothing at all about the people who had.
`chatpanel.gd` was append-only — `_poll()` only ever called `_add_line()`, and a
line left only by `pop_front()` at `LINES_KEPT`. A mod took a line down and it
stayed on every screen that already had it until a hundred more lines pushed it
off, or the player closed the game. **That is exactly the set of players the
deletion was for.**

The poll now returns `removed`, and three decisions in it are worth keeping:

- **A separate `chat_deletions` table, not a `deleted_at` column.** A tombstone
  column means every existing read has to learn `AND deleted_at = 0` — a dozen
  places to forget one, and forgetting it shows the deleted line again. A separate
  table is additive: nothing that reads `chat_messages` changes, because the row
  really is gone.
- **It stores the deleted line's own `channel`, `user_id` and `target_id`** — the
  three columns the read builds its permission clause from — so the poll filters
  deletions with **the very same `where` and `params`** it filtered messages with.
  Not a second permission rule to keep in step: the same one. The property falls
  out for free — a line you could never have read cannot produce a deletion you
  are told about, and nobody has to remember that. Without it, world chat carries
  the ids of deleted whispers to everyone; no content in an id, but still the fact
  that a line existed between two people and was taken down.
- **By time, not by id, and no second cursor.** The deleted message is almost
  always *below* the client's cursor, where `since` can never reach, so deletions
  are reported by when they happened — anything inside
  `CHAT_DELETION_WINDOW_SECONDS` (120). That window is only sufficient because of
  something the client already did: `chatpanel.gd` starts from the **tail** rather
  than a stored cursor when the window opens, so a client away longer than the
  window is not holding the line anyway. Pruned on write, like chat/'s `prune()`.

On the Godot side `_remove_lines()` does the work, and the case that makes it
worth building properly is **the open viewer**. `_sweep_pictures()` deliberately
*spares* `_viewing` — correctly, for its own job — so sweeping first would keep
the picture alive and leave the overlay up in front of the one player most needing
it gone. `close_viewer()` runs **before** the sweep. After that the existing sweep
does the rest unchanged, because it rebuilds the live set from whatever the feeds
still hold.

Two smaller ones, both sabotage-tested: removals run **after** additions, or a
line posted and deleted inside one three-second poll would survive; and an id of
**0** must match nothing, because a system notice carries no server id and `0` is
what `line.get("id", 0)` returns for one.

### Tests that assert magic numbers rot

Checks written against a hardcoded 180 HP or 500 gold break the moment the
system gets more real, and the noise hides genuine failures. Derive from the
curve, or assert conservation — the total before equals the total after. That
pattern caught a real bug: `/api/combat/kill` was changing level without
updating the maxima it implies.

