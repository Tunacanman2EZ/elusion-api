# Working on the Elusion API

Read this before changing anything. Everything in it cost real hours to learn.

This is the Flask service behind Elusion RPG, a Godot game in a separate
repository. It owns the things a client must not be trusted with: level, XP, the
derived stat maxima, every loot roll, and loot bags. `docs/apicontract.md` in
the game repo is the agreement between the two — change that first, then both
sides.

**The security model is one page: [SECURITY.md](SECURITY.md).** Read it before
changing anything that touches authentication, ranks, the economy or chat
moderation. Every promise on it names the test that holds it, and
`test_security_doc.py` fails if a suite it names has gone or a check it quotes has
been renamed — so the page cannot quietly drift out of date the way two comments
in this repository already did.

## How to work in here

**Run the tests before and after. Every time.**

```
.\run_tests.ps1
```

It discovers every `test_*.py` beside it, runs them all, and exits non-zero if
any one of them does. **The exit code is the source of truth**; the total it
prints is scraped from each suite's own summary line, and it says so when a
scrape misses rather than reporting a confident zero.

**It runs several suites at once** (19 Oct): `-Jobs N`, by default one per
CPU and at most 6; `-Jobs 1` is the old one-at-a-time loop, for when anything
looks odd. Same discovery, one process per suite, the transcript in name
order, the same exit code - and a suite that could not even be started, or a
run that missed one, now fails the run instead of passing it with nothing
run. **A new suite must keep its databases in testdir.PATH and its servers
on port 0**, or it cannot run beside the others; and a check that waits on
a clock has to survive a busy machine (test_presence's renewal raced its own
sweep until the order was fixed).

**The slowest start first, and test_presence is two halves** (Nov 2026: a
run was 274 s, 206 of them test_presence.py, started a minute in). The
runner starts `$slowFirst` (presence's two halves, deploy, security,
killwatch, gifts) before the rest; the console and transcript stay in name
order. test_presence.py holds every presence check and runs part 1 (the
shared server: P-1 to P-11, P-19b, P-6, P-13); `test_presence_2.py` runs the
same file's part 2 (every section with a server of its own, then P-9b and
P-9c) in a process of its own. Run both to run it all; a new section goes in
`part_one()` or `part_two()`, and P-31 fails on one in neither. Its test
sockets read without limit (`connect()` there): a socket nobody reads stopped
reading after 16 waiting messages, and its close waited out a 10 s timeout -
the crowd's fifteen were 45 s of nothing.

One suite on its own:

```
.\venv\Scripts\python.exe test_economy.py
```

Every suite builds a throwaway database in your temp folder, so none of them
ever touches `elusion.db` - and in a folder of its own for each run
(`testdir.PATH`, testdir.py), so two suites, or two copies of one, can run at
the same time. **A new suite puts its databases under `testdir.PATH`**, never
at a fixed name in `tempfile.gettempdir()`: that is the shared folder, and two
runs at once wrote over each other's data (UPGRADES.md, item 2).
**And that is checked, not trusted** (19 Oct): `test_isolation.py` reads
every suite's source and fails one that loads app.py before it sets
`ELUSION_DB`, sets nothing, or points it anywhere but testdir.PATH or the temp
folder. A new suite that forgets is a red run, not a quiet write to the
owner's real accounts.

**THERE IS NO CHECK COUNT WRITTEN DOWN HERE, AND THAT IS DELIBERATE.** This
line used to say "262 checks" and the Layout below used to give a figure for
each of five suites. Every one of those numbers was wrong - `test_api.py` alone
had gone from 262 to 454. A number in a comment cannot fail, so it stays wrong
until somebody trusts it. `run_tests.ps1` counts; this file does not.

**AND THIS PARAGRAPH BROKE ITS OWN RULE.** It went on to say "there are
twenty-six now" - a count, in the passage explaining why counts do not belong
here - and by the time anybody read this sentence there were twenty-seven. The
suite number is as perishable as the check number and for the same reason, so
it is gone too. `run_tests.ps1` prints `Suites: N` at the top of every run.

**`elusion.db` holds real accounts and password hashes.** It is gitignored and
must stay that way. Do not paste rows from it anywhere.

**Kill the old process before starting a new one.** Windows will let a second
process bind port 5000 without an error. The symptom is a 404 on a route that
plainly exists in the file in front of you, because the process actually
answering is running last week's code. This cost an hour once.

**Re-read a file immediately before editing it**, not at the start of the
session. Working from a stale copy has silently reverted finished work here.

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

## Design rules that look wrong and are not

- **Server-owned stats are ignored, not refused.** `PUT /api/player/status`
  silently drops `level`, `xp`, `xp_to_next` and the three maxima, and names
  them in an `ignored` array. A 400 would break every honest client, because the
  client sends its whole status block and has no way to know which fields the
  server has taken ownership of since it was written.
- **A pet is stored only when held.** `/api/save` keeps an `active_pet_id`
  only when the character's carry or the account's bank has it
  (`_owns_item()`); otherwise it clears the field and names it in `ignored`.
  Still no list of pets, for the reason below. Decided on day 1; it used to
  store any string, so a modified client could walk out a pet it never won.
- **Item ids are not whitelisted.** Validating them against a list would mean
  every new item in the game needs a matching server deploy. Unknown ids are
  bounded by `QUANTITY_CEILING` instead; known ones by their own `max_stack`.
  The one exception is an id with a quality roll in it (`~`): a staff grant
  of one that is not a real roll is refused, because every other route would
  read it as nothing.
- **Every query scopes on `g.user["id"]` in the SQL itself**, rather than
  fetching and then checking ownership. "Not yours" and "does not exist" return
  the same 404, so there is nothing to learn by asking. (That last clause is the
  half that usually survives broken: a route that finds the row, sees it is
  somebody else's and answers 403 has fixed the write and kept the oracle —
  the attacker now enumerates ids by 403-versus-404.)
- **Better still, where it is available: do not let the client name the row.**
  Not one trade route accepts a `trade_id` — every one calls trade/'s
  `find_open(db, g.user["id"])` and works on what comes back. An
  ownership bug needs an id to tamper with, and these routes have none to offer.
  A check can be forgotten on the route added next month; a missing parameter
  cannot. `POST /api/staff/gold` is the same idea: owner-only and *still* unable
  to name another account. So is `POST /api/staff/level` (day 2, so the owner
  can test level 22 gear): it sets the caller's own character, does what a
  level-up does to XP, maxima and pools, records the refill as a level-up
  grant, and logs a `level` line; `test_ownership.py` O-7 holds it. And
  `POST /api/staff/skill` (6 Oct, "full control of my stats ... so i can do
  more testing"): one skill or `"all"` (`STAFF_SKILL_ORDER`, held to
  `VALID_SKILLS`) set to a level 1-`MAX_SKILL_LEVEL` with no XP into it, on the
  caller's own character, with a `skill` line in the log; O-8 holds it.
- **`GET /api/chat/image/<image_id>` is served only to someone who could see
  it** (chat/'s `may_see_image()`): a line the caller could read shows it,
  by `can_read_row()` (app.py's `_can_read_chat_row()`); or the caller
  uploaded those bytes
  (`chat_image_holders`, not `created_by`, which only remembers the first of
  two uploaders of one file); or a mod is judging a report of it. Whisper,
  friends and guild lines get their own copy under a random id
  (chat/data.py `private_copy()`), and `/api/chat/send` refuses an id the sender could
  not see. World pictures keep the content id, SHA-256 of the bytes, and
  `test_ownership.py` O-3 still pins that it is 64 hex and the hash of what is
  served. Drop a picture with `drop_image()` (chat/data.py), never a bare DELETE, so its
  holders go with it.
- **Login and unknown-username return byte-identical 401s.** A distinguishable
  answer turns the route into a username enumerator. There is a test asserting
  the two responses are equal.
- **Kill rate limiting is a token bucket, not a minimum gap.** Real combat is
  bursty — an AoE or a splitting slime produces several kills in one frame — and
  a minimum gap can never allow a burst no matter how it is tuned. 50 capacity,
  refilling at 5/second.
- **Gold is a separate endpoint from bank items.** Storing an item is a
  one-sided write the server cannot verify. Gold is a transfer, and the server
  holds both balances, so it can check the move is possible and the total is
  conserved. Folding them together would throw that away for one fewer route.
- **`/api/status` has no auth.** The login screen needs to ask "are you there?"
  before anyone has logged in, and a 401 is not an answer to that question.

## Which refusal code, and why this file breaks the textbook

The textbook is four sentences: authentication is who is asking, authorization is
what they may do, 401 means authentication failed, 403 means authorization
failed. This file obeys the first two and deliberately breaks the third, and a
first read makes it look inconsistent — fifteen `403`s and twelve `404`s that are
plainly authorization refusals. There is one rule underneath, and every one of
those twenty-seven already follows it:

> **The gate that decides whether the route is yours answers 404.
> The check on what you asked for, inside a route already yours, answers 403.**

Read it as a question about the caller: **does their own rank already admit them
here?**

- **No** → the refusal would *be* the disclosure. A 403 confirms the route
  exists and that you are not allowed to use it, which tells someone exactly
  where to push. So it is a 404 and it says nothing: `"Not found."`, no rank
  named. This is `require_role`, `require_owner`, the guild officer/leader
  pre-checks, and owner-only guild naming.
- **Yes** → they are already inside, so the refusal tells them nothing they did
  not know, and it may as well say why. `"A mod may ban for at most 30 days."`
  is useful and leaks nothing, **because only a mod can read it.**

That is why `/api/staff/ban` answers **404 to a player** and **403 to a mod who
asked for a permanent one**. Same route, same gate, different question. Every
403 in the file is a check on an *argument*: permanent vs temporary, which rank,
everyone vs one player, level, class, bait, a fishing rod.

The one 403 that is not about an argument is the **ban at login**, and it is
deliberate twice over: it runs *after* the password check, so the route cannot be
used to find out who is banned, and it includes the reason, because a banned
player has every right to know and silence reads as the game being broken.

**The 401s have no exceptions at all.** All eight are authentication: three are a
token that resolved against a row since deleted (identity can no longer be
established — late, but still authentication), the rest are a password that did
not match. Which produces the fact the **client** depends on:

> **A 401 is not a verdict on the session.**

`/api/auth/password` and `/api/account/email` both require the *current*
password and answer 401 when it is wrong, while the token stays perfectly live —
a valid token is not proof of identity when the token may be the stolen thing. So
a client that signs people out on any 401 signs them out for typos.
`characterhud.gd::_on_unauthorized_seen()` asks `heartbeat()` instead of
deciding, and `test_refusals.py` F-3 is what that handler is standing on.

**`test_refusals.py` enforces all of this, 80 checks.** F-1 does not have a list
of staff routes typed into it — it reads them off `_elusion_min_role`, the same
tags `/api/staff/powers` reports from, so a route added without a rank decorator
fails the suite instead of quietly working for everyone. Sabotage-proven: turn
`require_role`'s 404 into a 403, let the 404 explain itself, add an ungated
`/api/staff/` route, split the login 401, or drop sessions on a wrong current
password, and it fails.

## Ranks

Built. `owner > coowner > dev > mod > player`, as `users.role` (the bottom
three; the top two come from the environment) - one ordered column, not a
pile of booleans. Two booleans is four states; four is sixteen, and most of
those are nonsense.

What each one actually means, because the names do not say it:

| rank | who that is |
|---|---|
| `owner` | The person running the server. Named in the environment, not the database. |
| `coowner` | Somebody the owner trusts with all of it (0.21.0). Named in the environment too, and in only while the owner's switch is on. |
| `dev` | Technical trust - someone hired, or met through a pull request. Knows the code; may never have played seriously. |
| `mod` | Community trust - usually a player, who knows the other players. |
| `player` | Everyone. The default. |

**Those are two different kinds of trust flattened onto one ladder, and it has a
consequence:** dev sits above mod, so a dev inherits every moderation power a
mod has. Someone you met through a pull request can ban your players.

That is currently accepted rather than solved - the audit log makes it
reviewable and demotion is instant, and two separate axes is real machinery for
a team of three. If it ever stops being acceptable, the fix is in the command
registry rather than the ladder: let a command declare **either** a minimum rank
(`{"min": "mod"}`, which most use) **or** an explicit set
(`{"ranks": ("mod", "owner")}`, for the few where inheritance is wrong). One
extra field, and "bans are for mods and me, not the contractor" becomes
expressible.

`role_at_least(user, "mod")` is the test, and `@require_role("mod")` is the
decorator, which sits inside `@require_auth` because that is what puts the user
row on `g`.

**The owner is not in the database.** `ELUSION_OWNER` names the username in the
environment. No request can write to it, it is not in a backup of `elusion.db`,
and `role_for()` consults it before the column - so revoking someone's row
cannot lock the owner out, and a column set to `'owner'` by hand grants nothing.
There is no write that produces the top rank.

**Nor the co-owner (0.21.0).** The owner: "i would promote allmind to owner but
there can only be 1 however thats why i want to build another gate that allows
him to enter", and "maybe a switch in my gm panel that gives him access as long
as i leave it on". Two keys, both the owner's:

- **`ELUSION_CO_OWNERS`** names who may be one, in the environment beside
  `ELUSION_OWNER` (commas for more than one; the owner's own name is dropped).
  Nothing a request writes can make anybody a co-owner who is not named there.
- **The switch**, `server_settings` `coowners` (`CO_OWNERS_KEY`), says whether
  they are in now: `POST /api/server/coowners {on}`, `require_the_owner` - THE
  owner, so a co-owner can never keep himself in. No row, or a row that cannot
  be read, is off; a server starts with its co-owners out. `GET` is for the
  owner and a co-owner, for the GM panel's Server tab.

While both hold, `role_for()` answers `coowner` (`is_co_owner()`, after
`is_owner()`, before the column), and `has_owner_powers()` - which
`require_owner` and every other owner check now ask - is true. Off, the row's
rank, on the next request: `co_owners_on()` reads the switch once a request
(cached on `g`), so turning it off needs no signing out. The login, the
session and the resume answer `"is_owner": true` for a co-owner: on the wire
it means "has the owner's powers", and `role` says which of the two.

**The owner stays above.** `coowner` sits just below `owner` in `ROLES`, so
`can_act_on()` keeps a co-owner off the owner (kick, ban, mute, rank) and lets
the owner do all of that to a co-owner. The owner's routes never asked
`can_act_on()` - only the owner reached them - so they ask
`owner_may_touch()` now: a co-owner cannot give to, level, read the save
history of or roll back the owner's account, a 403 that says so
(`OWNER_UNTOUCHABLE`; there is nothing to hide from a co-owner).

**`require_owner` is tagged `coowner`** - the lowest rank it lets in - so the
Powers window lists the owner's routes on the co-owner's rung and the GM
panel's notes with them; the owner's own rung is the switch
(`require_the_owner`, tagged `owner`) and what being above means. Every gift a
co-owner makes is a row in the gifts ledger with his name; the report has
`by_giver`. `test_coowner.py`.

**Everything unrecognised fails toward less privilege.** A stored rank this
build has never heard of reads as `player`. An unknown `minimum` passed to
`role_at_least()` denies rather than raising - removing the `admin` rank turned
every surviving `role_at_least(..., "admin")` call into a `ValueError`, and a
route asking "may I" deserves "no" rather than a 500 with a traceback in it.

**There is no `is_admin` anywhere any more.** It was a boolean from before
ranks existed, kept for a while as a compatibility key meaning "dev or above".
The column is dropped by `_migrate_drop_is_admin()`, the key is gone from every
response, and the client no longer has a field to put it in. `role` is the only
answer to "what rank is this", and `role_at_least()` the only way to ask.

The word survives in exactly two places on purpose: the two migrations that
remove it, which have to name what they are removing, and the tests asserting
that `role_at_least(..., "admin")` denies rather than raising. Those tests are
what keep it from coming back.

**The CHECK constraint only reaches fresh databases.** A migrated `users` table
gets `role` via ALTER and carries no constraint, so `'owner'` (and `'coowner'`)
is storable there.
`role_for()` is the guarantee; the CHECK is defence in depth. There is a test
asserting a column reading `'owner'` grants nothing, precisely because the
constraint cannot be relied on.

**Ranks are set from the machine holding the database**, by `set_role.py`,
never over the network. Keep that property in anything that replaces it.

**`/api/staff/powers` is read by the owner, in words.** The routes on it come
from the decorators and cannot go stale, but the game shows each one as the
**first line of its docstring**, so that line is a sentence a person reads in
the Powers window: "Ban an account", not a summary hidden below a `---` (the
gold supply's was, and the window showed "---"). The notes under each rank -
what a rank brings that is not a route - read every number from the constant
that enforces it (`MAX_MOD_BAN_DAYS`, `MUTE_MAX_MINUTES_MOD`, `MUTE_MAX_MINUTES`,
`TRUSTED_DEVICE_DAYS`) and say whether this server's staff logins take a code.
The words are the part that can drift, and did: it sent the owner to "the
in-game item menu" a day after the menu moved into the GM panel. When a tool
moves in the game, read the notes. `test_moderation.py` M-10.

## Moderation

Built. `POST /api/staff/ban`, `POST /api/staff/kick`, `POST /api/staff/unban`,
`PUT /api/staff/role`, `GET /api/staff/users`. The game's Staff button (HUD,
mods and up) drives all of them; the owner's backquote console still exists.

**Kicks and bans reach a running game through the heartbeat, and the heartbeat
is `GET /api/server/broadcasts`.** Both delete the target's sessions, and the
client polls that route every 10 seconds while a character is in the world - a
401 there sends it to the login screen. Only a 401: no answer, a 500 or a 404
says nothing about the login, and a server restart must not be a mass kick.

**Online means a beat within `ONLINE_WINDOW_SECONDS` (45)**, stamped on
`sessions.last_seen_at` by `stamp_presence()`. Not "holds a session" - sessions
last thirty days and survive the game being closed. A beat does not extend
`expires_at`.

THIS PARAGRAPH USED TO NAME `GET /api/auth/session` AND SAY THE CLIENT CALLED
IT EVERY 15 SECONDS. It does not and never did: `api.gd` declares
`HEARTBEAT_SECONDS = 15`, `characterhud.gd`'s comment says the client beats on
it, and the only caller of `Api.heartbeat()` in the whole project is the 401
handler. So the stamp happened once, at login, and forty-five seconds later
every presence surface in the game - the friends list, the guild roster,
`/api/players/online`, `/api/players/nearby`, the staff panel - read every
player as offline. **It was visible: a guild panel telling the only member of a
guild "0 online of 1" while they sat there reading it.**

Revocation always worked, because that rides the 401 and the poll was always
running. Only presence was broken, which is why it survived - the half of the
sentence that was load-bearing for security was true.

`stamp_presence()` is one place both routes call, and the poll carries it now:
that request already happens every 10 seconds and is already authenticated, so
the beat costs one UPDATE instead of a whole extra round trip per player.

**"staff" is not a fifth rank.** It is the set of ranks above player - mod, dev
and owner - because all three use these routes and they need one word between
them. The ranks are still exactly `player < mod < dev < owner`.

Every one is `@require_role("mod")` at the door and
`can_act_on()` inside - the decorator says whether you are staff at all, the
predicate says whether this particular person is within your reach.

**Refusals are 404, and the same 404** whether the account does not exist or
simply outranks you. A mod who could tell those apart could map out who is above
them by guessing names.

**Ban state is three columns, not one.** A single nullable timestamp cannot say
both "not banned" and "banned forever" - NULL would have to mean both.

    is_banned = 0                       not banned
    is_banned = 1, ban_expires_at NULL  permanent
    is_banned = 1, ban_expires_at set   until that moment

Permanent is a real state, queryable and displayable, rather than 9999 days.
The expiry is absolute and checked against now, so nothing has to run on a
schedule to release people and a server that was off for a week does not keep
anyone an extra week.

**A permanent ban is a higher permission than a temporary one.** A mod can time
someone out up to `MAX_MOD_BAN_DAYS` (30); permanence needs a dev or the owner.
The point is not that thirty days is special - it is that the person having a
bad night at 2am should only be able to make the reversible decision.

**A reason is required, 1-500 characters.** A ban nobody can review later is one
the person who issued it cannot defend either.

**Banning deletes that user's sessions in the same transaction**, and
`user_for_token()` checks the ban again on every authenticated request. Login is
not the only door; `require_auth` wraps them all. Unbanning does NOT hand the
session back - they log in again like anyone else, and there is a test saying so.

**A banned player gets a 403 with the reason**, unlike the routes that hide
behind a 404. They have every right to know they are banned and why; silence
there reads as the game being broken. The check runs AFTER the password check,
so this endpoint cannot be used to find out who is banned.

**You cannot grant a rank at or above your own.** Only the owner makes a dev.
Without it, one compromised staff account spreads sideways for as long as nobody
is looking.

**Every action lands in `staff_actions`**, in the same transaction as the thing
it describes, with names stored alongside ids so the log still makes sense after
an account is gone.

**And the log can be read now, which is what makes it a review rather than a
promise of one.** `GET /api/staff/actions` pages it newest-first, filtered by
player, by member of staff or by kind; `POST /api/staff/note` writes a note or a
warning onto an account's record. Both, the account list and one account's
page are the staffdesk/ package (18 Oct); the query builders keep their app.py
names (`_staff_users_query`, `_staff_log_query`) for the plan checks, and
`log_staff_action()` - the writer every staff action calls - stays in app.py.
`test_moderation.py` is the suite. Four things in it are decisions, not
details:

- **Both lists are pages, with a keyset cursor.** The staff panel used to fetch
  every account every ten seconds. `after=<last name>` and `before=<last id>` are
  one index seek each and cannot skip or repeat anybody when an account
  registers mid-walk, which `OFFSET` can. Every filter is a `WHERE` clause, never
  a Python filter over a fetched page, or a page comes back short and `more` lies.
- **Notes and warnings are read under reach** - `STAFF_PRIVATE_KINDS`, the same
  `can_act_on()` rule as IP addresses. A mod never reads what a dev wrote about
  another mod, nobody reads the notes about themselves, and the player sees
  none of it. `/api/staff/user/<name>`'s history obeys it too; it was the side
  door.
- **"About this player" means the account id when the account exists**, and the
  stored name only when it does not. A guild can share a player's name, and
  guild actions carry no id.
- **`STAFF_ACTION_KINDS` is checked against the source** with `ast` - app.py
  and every package - so a new `log_staff_action()` call with a new kind fails
  the suite until the log's filter knows it. Each call counts for the function
  it is written in, the innermost: a package's routes sit inside its
  register(). The index checks read SQLite's own `EXPLAIN QUERY PLAN` for
  the statement the route builds - a plan, not a stopwatch, because a stopwatch
  is green on a fast machine.

`idx_sessions_seen` is created **after** the migration that adds `last_seen_at`,
not in the schema block: on a database from before presence existed, the schema
block would fail on "no such column" and take the boot with it. The MIGRATION
section in `test_api.py` boots exactly that shape, and fails if the index moves back.

**Ban evasion is checked twice at registration: the address and the computer.**
`_ban_evasion_state()` asks `account_ips`; `_install_evasion_state()` asks
`account_installs`, which holds the SHA-256 of the install id the game sends
as `install` on login, register and resume (INSTALL IDS in app.py). Same rules
for both - registration only, ends with the ban, inert above
`EVASION_BLOCK_MAX_ACCOUNTS` - and `_linked_accounts()` merges both into one
entry per account (`shared_addresses`, `shared_computers`). A missing or
malformed `install` is ignored, never refused: older builds send none. Record
it with `_record_account_install()` wherever `_record_account_ip()` runs, plus
on a banned login with the right password (never a wrong one).
`test_security.py` E-5f.

## Parties (game 0.42.0)

The owner: "we need to be able to start parties so we need a tab for parties",
with "Party chat" and "Party on the map".

- **Tables**: `parties` (id, created_at), `party_members` (user_id PRIMARY
  KEY - one party per player, as guild_members - party_id, is_leader,
  joined_at) and `party_invites` (user_id, from_id, created_at). An invitation
  is from a PERSON, not a party: somebody with no party asks, and the party is
  made when it is accepted, the asker leading it.
- **Rules**: `MAX_PARTY_MEMBERS` 4; an invitation lasts `PARTY_INVITE_SECONDS`
  (120) and is pruned on read; `MAX_PARTY_INVITES` (8) waiting from one player;
  only the leader asks once there is a party; nobody in a party can be asked
  into another; somebody who ignores you refuses your invitations (403).
  `fix()` (parties/data.py) after every leave, removal or deleted account: one
  left and the party is gone; two or more always have exactly one leader, the
  longest there (`joined_at` kept strictly increasing within a second).
- **Routes**: `GET /api/party` (your party - each member's playing character:
  class, level, area, hp, max_hp, online - and invitations waiting on you),
  `POST /api/party/invite {username}`, `respond {from, accept}`, `leave`,
  `kick {username}` and `lead {username}` (leader only). Every route answers
  with the whole party again (`party_body()` in parties/routes.py).
- **The broadcast poll** carries `party` (`_own_party()`: id, leader, member
  names) and `asks.party` (count, newest asker, at); `chat_news.party` is the
  newest party line somebody else said.
- **Party chat**: `CHAT_CHANNELS` gained `party`; a line is stamped with the
  party's id at post time (`target_id`), read and reported only by members of
  that party (`read_chat`, `_can_read_chat_row`), refused with 409 and
  `PARTY_CHAT_NO_PARTY` for somebody in none - guild chat's rules exactly.
- **Logged off is leaving** (game 0.93.0; the owner: "when party members
  leave party like log off party should end takes 2 people to make a
  party"). `parties/data.drop_gone()` takes out every member none of whose
  logins has been seen for `PARTY_GONE_SECONDS` (90) - logging out ends the
  session, so that is at once - then `fix()` ends a party left with one.
  It runs on every party read and on the broadcast poll (`_own_party()`), so
  each online member's poll keeps their party honest within ten seconds; the
  asker is never dropped (`present`), whatever their stamp. 0 switches it off
  (test_packages' bare app, whose logins are stand-ins with no sessions).
  test_parties.py "logged off is leaving".
- test_parties.py.

## Party voice and reporting a player (game 0.43.0)

The owner: "I really really want the option for voice chat in game for
parties", and "clicking over a person should have add friend inv to guild or
party and report button that syncs to our mod/dev/owner". He chose the
browser's own calling through Cloudflare's TURN relay.

- **The sound never comes here.** Each game in a party calls each other one
  (WebRTC, a mesh of at most four) through the TURN relay, told to use the
  relay and nothing else (`iceTransportPolicy: "relay"`), so nobody learns an
  address. `GET /api/party/voice` (parties/, `party_voice()`) hands a party
  member the relay's short-lived credentials, made from the server's TURN key
  (`ELUSION_TURN_KEY_ID`, `ELUSION_TURN_KEY_TOKEN`) by asking Cloudflare
  (`_turn_fetch()`, a seam). A day's credentials, handed out again while 12
  hours are left; at most `VOICE_FETCHES_PER_HOUR` asks of the relay per
  player. What the relay answers is checked (parties/services.py
  `clean_ice_servers()`: STUN and TURN addresses only, none on port 53, TURN
  ones only with their password).
  No key: 503, "not set up". `ELUSION_VOICE_DIRECT=on` - a test on one
  computer - hands out no relay and allows direct calls; never live.
- **Who may pass a call's setup to whom** is presence.py's (PARTY VOICE): `vs`
  in and out of voice, `vc` a call's setup, passed only between two games in
  voice in the same party, the party read from `party_members` on joining and
  every sweep. Only `vc` may be up to `VOICE_MAX_BYTES` (16 KB), on its own
  bucket.
- **Reporting a player** (`POST /api/report/player`, `report_player()`): a
  `chat_reports` row with channel `player` and `message_id`
  `-((reported_id << 32) | reporter_id)` - negative, which no line has - so it
  sits on that player's card on the Reports tab, counts in the badge, shares
  the hour's report limit and closes with the same buttons
  (`/api/staff/reports/resolve` takes a negative id). One per reporter and
  player while open; reporting again after it closed opens it again. The body
  is where they were seen ("Reported in big field"), from an area id or "in
  the world".
- test_voice.py (V-1 to V-8) and test_presence.py P-11. DEPLOY.md, "Party
  voice: the TURN relay", is the key's setup.

## Chat is one line, as typed, and a whisper finds you

**`clean_player_text(raw, limit)`** is the one rule for text other players
read: chat (`post_chat()`, and `chat_send()` before its emptiness check) and a
character's name (`write_save()`). Control characters, tabs and line breaks
become a space; format characters are dropped (bidi overrides printed a line
backwards, a line of zero-width spaces was an empty line under a name) except
U+200D, which emoji are built from; three accents at most on one letter; runs
of spaces collapse. What is stored is what everybody reads - the test compares
the two. Clean BEFORE checking for empty, or a message of invisibles gets
through as a blank line. `test_chat.py`, "one line, as typed".

**`chat_news` on `/api/server/broadcasts`** (`_chat_news()`): the newest
whisper TO the caller, and the newest line ids in their guild and among their
friends, each said by somebody else. The chat window only reads the tab that
is open, so before this a whisper sat on the server until the player happened
to open the Whisper tab with the sender's name typed in. It rides the poll the
HUD runs anyway, like `trade`. `idx_chat_to (channel, target_id, id)` is the
index it reads; the test checks the query plan uses it. `test_chatrooms.py`,
"what was said to you".

**`asks` on the same poll** (`_waiting_asks()`): the friend requests and guild
invitations waiting on the caller's answer, a count and the newest of each.
Found on day 1 with two accounts: a request to somebody standing next to you
sat unseen until they happened to open the panel. Four indexed reads
(`idx_friends_addressee`, `idx_guild_invites_user`); `test_friends.py` checks
the plans by catching the real statements with `set_trace_callback`, so the
check cannot drift from the code. `test_guilds.py` holds the invitation half.

**`/api/guild/create` answers with both balances after paying**
(`carried_gold`, `bank_gold`). The game used to read only the sentence out of
the answer, so a founder paid from the bank went on seeing the old purse and
bank until a relog.

## Chat: ignore, report, mute

IGNORE, REPORT, MUTE in app.py (the rules, and the report and mute routes);
the ignore list's routes and SQL are chat/'s since 18 Oct. `test_chatsafety.py`
holds all three.

- **Ignore is a WHERE clause.** `IGNORED_AUTHORS_CLAUSE` goes on the end of
  every chat read's `where` (with the reader's id), so the tail, the cursor and
  the `removed` list agree about it, and on `_chat_news()`'s three queries. It
  also refuses whispers, friend requests and trades TO the person who ignores
  (`ignores(db, them, me)`). **Staff cannot be ignored**: a mod telling you to
  stop has to arrive. `IGNORE_LIMIT` rows per player.
- **A report copies the line** into `chat_reports` - body, author, channel,
  when - because what a report usually leads to is the line being deleted.
  `_can_read_chat_row()` is the read's own rules, one line at a time: you can
  only report a line you were shown, so the route is not a way to find out
  which ids are other people's whispers. One report per reporter per line,
  `REPORTS_PER_HOUR` per reporter. `chat_delete` closes a line's reports as
  `deleted`. A mod cannot close a report about another mod - the same
  `can_act_on()` as every sanction.
- **Reports, mutes and the four sanctions are the moderation/ package** (18
  Oct): ban, kick, unban, a rank, mute, unmute, both reports and the Reports
  tab. The rank ladder, `_moderation_target()`, `log_staff_action()`,
  `ban_state()` and `chat_mute_state()` stay in app.py, shared; so do the
  three tunables a suite turns down (`REPORTS_PER_HOUR`,
  `REPORT_LINES_PER_PLAYER`, `MUTE_MAX_MINUTES_MOD`), asked for on every use.
- **Staff see a card per reported PLAYER** (day 1: the tab would flood).
  `GET /api/staff/reports` answers `players` - who, `line_count`, `people`,
  `reasons`, `reporters` and their newest `REPORT_LINES_PER_PLAYER` lines -
  counted in SQL over every open report (moderation/'s `report_players()`), worst first:
  the most different people reporting them, then the newest. Ten people about
  one line outrank one person about ten. The per-line `reports` list stays
  for older builds. `resolve` takes `username` as well as `message_id` and
  closes everything open about that player with ONE line in the log.
- **Acting on somebody closes their reports.** A mute, kick or ban calls
  moderation/'s `close_reports_about()` (outcome `actioned`), says so in the sanction's
  log line ("closed 5 reported lines") and answers `reports_closed`. Nobody
  has to come back and tidy the tab.
- **Closed reports are kept 90 days** (`REPORT_KEEP_SECONDS`), pruned on the
  next report filed or closed (moderation/'s `prune()`), like chat. What staff
  decided stays in `staff_actions` for good. An open report is never pruned.
- `open_reports` (lines) and `open_report_players` ride the broadcast poll for
  mod and up (0 for everyone else); the Staff button counts players.
- **The log opens on moderation.** `STAFF_ACTION_GROUPS["moderation"]` is
  what staff did about players (bans, kicks, mutes, warnings, notes, ranks,
  reports, deletions, guild renames): `?action=moderation` leaves out the
  server switches and the testing tools (grant, teleport) - but not a gift
  to a player or a rollback (`give`, `rollback`), which are done to them. The
  answer carries `groups` for the client's dropdown. A player's record asks for
  it too.
- **A mute is three columns on users** (`chat_muted_until`, reason, by), read
  by `chat_mute_state()`, refused in `chat_send` before the flood bucket so a
  muted player's attempts cost nothing. A mod's longest is a day
  (`MUTE_MAX_MINUTES_MOD`), dev and owner thirty days; a reason is required,
  like a ban's. Reads carry `muted` so the box can say so before anyone types.
  Mutes count on the record (`STAFF_RECORD_KINDS`).

## Signing in: one game per account, and what the login screen is told

A sweep of the login screen against the real game found four things; each is
held by `test_accounts.py`.

- **One login at a time** (ONE LOGIN AT A TIME in app.py). A login that gets
  its token ends every other session on the account (`_end_other_sessions()`),
  and so does `POST /api/auth/resume`, which is what the game calls on boot
  with a remembered token - it gets a new token that ends when the old one
  would have. Two games on one account lost items: each held its own copy of
  the bag, and the bag write replaces the whole bag. The ended token's hash
  goes in `ended_sessions` for a day so `require_auth`'s 401 can carry
  `signed_in_elsewhere` - looked up only on a refusal, never on a request that
  works. **A test that needs two live sessions on one account inserts the
  second row by hand** (see `stray_session()` in `test_revocation.py`); a
  second login ends the first, and a check that keeps using the first token is
  reading 401s. That happened in three suites when this landed, and two of the
  checks were passing on the 401.
- **The miss that locks says so.** `_register_failed_login()` returns True on
  the miss that locks, and the login answers 429 at once instead of one more
  401. `_wait_words()` puts every wait in minutes.
- **No mail, no demand.** `needs_recovery_email()` is False when
  `mail_can_send()` is, and `POST /api/account/email` answers 503 instead of a
  200 "check that inbox" for a code that went nowhere. The 503 comes after the
  request's own checks (a malformed address is still 400, a wrong password
  still 401) and before anything is stored.
- **The game never registers from the sign-in button.** It used to on a 401,
  so a typo in your own name made a new account. `/api/auth/register` is
  called only by the "Create an account" form now, so its 409 means what it
  says.
- **A session is stored as its token's SHA-256** (`sessions.token_hash`,
  SECURITY_NOTES E-21, day 2). The game holds the token; the database holds
  nothing that logs anyone in. `_token_hash()` is the one function, defined
  above `init_db()` because the migration that hashed the old rows runs at
  import. **Any query that finds a session by its token hashes it first**, and a
  test that puts a session in the table by hand inserts the hash, not the token
  (every suite that does was changed with it). A query that compares the raw
  token finds nothing and fails quietly, as a 401 or a heartbeat that stamps no
  row - the five ways this was broken on purpose all looked like that.

## Token lifecycle: bound, rotated, short for staff (game 0.44.0)

Students reviewing the project named one missing defence: "token-lifecycle
hardening through rotation, short lifetime, binding, revocation, and secure
storage". TOKEN LIFECYCLE in app.py is the answer; `test_tokens.py` (T-1 to
T-7) holds it, and `_test_token_lifecycle()` holds the game's half.

- **HARDENED is a session column, not a build check per request.** A login,
  register, resume or password change from build `HARDENED_BUILD` (6) or
  later that sends `X-Elusion-Install` is stored `hardened = 1` with the id's
  hash (`login_hardening()`). Only those sessions are held to the rules below,
  so a build-5 game and every older suite work exactly as before.
- **Binding.** `user_for_token()` asks `_hardened_session_holds()`: a hardened
  token without its own install hash is theft. `_end_for_theft()` ends every
  session and trusted device of the account, records each as `why='stolen'` in
  `ended_sessions`, and logs `[SECURITY] token theft suspected` with the name,
  the address and the reason - never a token or a hash.
- **Rotation.** `/resume` already swapped the token; `_end_other_sessions()`
  now records the replaced one as `why='rotated'` with its install hash.
  `_ended_refusal()` reads it on a 401: from the same copy of the game it is
  `signed_in_elsewhere`; from any other it is theft.
- **Short life for staff.** A hardened mod-or-above session is capped at
  `STAFF_TOKEN_TTL` (12 h) when issued, and ended (`why='staff'`,
  `staff_session_ended`) after `STAFF_IDLE_SECONDS` (30 min) since its last
  heartbeat. Resuming keeps the cap; it never stretches it.
- **Step-up.** `@require_fresh_password` (below `@require_auth` and the
  rank's decorator, since it reads `g.user`) on ranks,
  bans and unbans, gold, levels, skills, grants, rollback and the four server
  switches: a hardened session whose `confirmed_at` is older than
  `STEP_UP_SECONDS` (15 min) gets 403 `confirm_password`. A login with the
  password sets `confirmed_at`; a resume does not. `POST /api/auth/confirm`
  answers 403 on a wrong password - never 401, which the game reads as signed
  out - and `CONFIRM_MAX_MISSES` (5) misses on one session is theft. **A new
  route that moves gold, items or rank gets the decorator**, and the T-5 list
  in `test_tokens.py` gets the path.
- **The switch is the minimum build.** Until the owner sets it to 6 nothing is
  enforced against an old game. At 6, `user_for_token()` ends every unhardened
  session the next time it is shown (`why='old'`, `old_login`): otherwise a
  token copied last week would live out its thirty days with a made-up build
  number, and a `/resume` with it would bind a fresh token to the thief's copy.
  Every player signs in once more.
- **HSTS** on every `https` answer (`_security_headers()`); a local `http` run
  gets none. The game refuses an `http://` server that is not this computer
  (api.gd, `is_this_computer()`).
- **A test that builds a hardened session sends both headers on every call.**
  One request without `X-Elusion-Install` is theft and ends the account's
  sessions, so the next check reads 401s - `game()` in `test_tokens.py` is the
  helper.

## A new character's starter potions (game 0.92.0)

The owner's first five minutes, walked: a level 1 character left town with
nothing to drink. A slot's FIRST character now starts with potions on its
first hotbar keys - `saves/services.STARTER_POTIONS` (5 Tiny Health) on key
1, and `STARTER_MANA` (5 Tiny Mana) on key 2 for `STARTER_MANA_CLASSES` - every
class since 28 Oct (it was mage and healer; the owner's testers said "no mana
potions", and the warrior's slash wave and the tank's dynamite spend mana too).

- **Written by carry/'s `starter_keys()`**, handed to saves/ as
  `give_starter`: the one place anything is put on a hotbar key, and only for
  a character the save route has just made, whose keys nobody has chosen. Onto
  empty keys only, each held to the item's stack; an id the catalogue does not
  know is passed over. No ledger: items carry no money.
- **Only a slot's first character.** `saves/data.ever_deleted()`: a slot with a
  `character_deletions` row gets none, so deleting and making again does not
  mint potions (to sell at the shop). The newest CHARACTER_DELETIONS_KEPT per
  account are kept, and the slot's own deletion is always among the newest.
- **The save that made it answers `inventory`**, the whole carry, so the
  game shows the potions at once (it made the character with an empty bag of
  its own). No other save answers it.
- **`ELUSION_STARTER_KIT=off`** gives a new character an empty bag, as before
  (`starter_kit_on()` in app.py, read each time). **testdir.py sets it off for
  every suite**: dozens of checks count a new character's cells, written when
  it had none. test_chardelete's CD-8 turns it on and holds the kit, the
  answer, the second save, the remade slot (sabotage-caught: the guard taken
  out) and the switch.
- **Deploy order: either.** An older game ignores the answer's bag and sees
  the potions at its next sign-in; this game against an older server gets no
  bag and nothing changes.

## Deleting a character

`POST /api/character/delete` (DELETING A CHARACTER in app.py,
`test_chardelete.py`). Four fixed slots, one per class, and on day 1 no way to
start a class again.

- **The character's rows, not the account's.** Its save, `carry_items`,
  `skills`, `consume_grants` and `loot_bags` (their items cascade). The bank,
  lusions, friends and guild belong to the account and stay.
- **The purse goes through `gold_delta()`** under `character-deleted`, before
  the save row goes. The gold lives in `saves`, so a bare DELETE would take it
  out of the supply with no burn row - the note on `gold_ledger` in the schema
  says the same about deleting a user.
- **`confirm` must be the character's name**, any case. The game asks for it
  typed; the server checks it again, so a stale button or a replayed request
  cannot take a character.
- **Not while an open trade names it**, from either side (409). Running that
  trade afterwards would move items to and from rows that are gone.
- **A copy is kept** in `character_deletions` - the save row, bag and skills as
  JSON - the newest `CHARACTER_DELETIONS_KEPT` (10) per account, pruned on
  write. A restore is a decision made by hand, not a route.
- **A stale save cannot bring it back.** `PUT /api/character/inventory` answers
  404 for a slot with no save, and a character made again is a new row at
  level 1 with full pools; a player's bag sent over it is ignored, like any
  player's whole-bag write.
- **`parse_slot()` refuses a fractional slot now.** `int(1.5)` is 1, so
  "delete slot 1.5" deleted slot 1. 1.0 is still slot 1, because Godot sends
  every number as a float.
- **Fixed while here:** `/api/character/respawn` named `MAX_SLOTS`, which does
  not exist, so a bad slot there was a 500. pyflakes finds that class of bug in
  one command; it found only this one. CD-7 now sends a bad slot to every
  character route.

## Staff logins take a code from their email

A staff name is public: the owner's crown, the MOD and DEV badges, the players
list. So everyone knows whose password is worth guessing, and the lockout only
slows guessing down. For a mod, dev or the owner **with a confirmed recovery
address**, a correct password answers **202** with no token and emails a
six-digit code; the same login sent with `"code"` gets the token. STAFF LOGIN
CODES in app.py, `test_staffcode.py`.

- **The code is the reset machinery**: `_store_code()` / `_consume_code()`
  under purpose `staff-login` - hashed, 15 minutes, five misses burn it. A
  reset or verify code does not open a login.
- **A wrong code is 400, never 401.** The game reads a 401 as "Wrong name or
  password", and the password was right - a 401 here would send a staff member
  off to retype it over a mistyped code.
- **A wrong code counts toward the account lockout**, and the streak clears
  only on a login that gets its token. It used to clear on a correct password,
  which is the first half of every code attempt, so guessing codes would never
  have locked anything.
- **Nothing is sent before the password and the ban check pass.** A wrong
  password is the same 401 as a player's; a banned mod gets the ban.
- **At most one new code a minute**, so a leaked password cannot flood the inbox.
  Sending no code asks for a new one.
- **The step stands aside, and says so, when there is nowhere to send a code**:
  no confirmed address, no mail on the server (`mail_can_send()`), or
  `ELUSION_STAFF_LOGIN_CODES=off`. Refusing would lock the owner out of their
  own server. The answer carries `staff_unprotected`, the game tells the player
  once, and the boot log says which. DEPLOY.md has the way back in.
- `code-sent` and `bad-code` are logged to `login_attempts` but are not on
  `THROTTLE_EVIDENCE_REASONS`: the account lockout already bounds code guessing,
  and the per-address rule is for sprays.
- **Once per computer, not once per login** (TRUSTED DEVICES). The owner's
  own complaint the first day he had codes: every sign-in was a trip to the
  inbox. A login that got in with a code answers with a `device_token`; the
  game keeps it (`user://devices.cfg`, apart from the session) and sends it as
  `device`, and a staff login carrying a live one needs no code. Stored as a
  hash, 30 days (`TRUSTED_DEVICE_DAYS`, not sliding), the newest
  `TRUSTED_DEVICES_KEPT` per account, and only at the rank it was trusted at:
  compared with `role_for()`, so a promotion or demotion by any route - the
  staff desk, `set_role.py`, `ELUSION_OWNER` - asks again without any of them
  having to revoke anything. A password change, a recovery reset and
  `/api/auth/logout-all` forget every computer (`_forget_devices()`).

## Name colours, and a guild's history

**A name's colour is the player's; rank is a badge.** `users.name_hue` holds the
hue each player chose (0-359, `PUT /api/account/name-colour`, NULL for "never
chose" so the default lives only in the client). It rides on login, the session
heartbeat, every chat line (a snapshot, like `guild`), the friends list, the
players menu and the guild roster. Staff choose too: rank is shown by the
owner's crown and a MOD / DEV badge the client draws from `role`, which nobody
can choose - so a player who picks the owner's gold is still visibly a player.
`test_namecolour.py`.

**Guilds keep their own history** in `guild_events`: founded, invited, joined,
promoted, demoted, handed on, removed, left, renamed - one line per real change,
in the same transaction, bounded per guild (`GUILD_EVENTS_KEPT`), gone with the
guild, and sent to members only (the newest `GUILD_ACTIVITY_SHOWN` ride on the
guild answer, `guild_dict()` in guilds/routes.py). A staff rename is recorded
**without the staff member's name**: members need to know it happened, not whom
to be angry at; `staff_actions` keeps who. The roster also carries each member's latest character, class, level and
area. `test_guildlife.py`.

## Trades

The money of a trade - tax, burn, the supply invariant - is `test_economy.py`.
Everything around it is `test_trades.py`, and each rule below was a defect
found by driving a trade between two real accounts:

- **An offer goes to the character the other player is PLAYING.** The client
  names its slot on the broadcast poll (`stamp_presence(db, slot)` fills
  `sessions.playing_slot`); `PLAYING_SLOT_SQL` is the rule - a fresh session's
  said slot with a save behind it, else the most recent save - and
  `_playing_slot()` runs it. One SQL expression because `/api/players/nearby`
  needs the same answer for twenty accounts inside one query. `to_slot` used to
  default to 0, so a typed name reached the other player's first character.
- **Only to somebody online.** An unanswerable trade blocks both players for
  `TRADE_EXPIRY_SECONDS`.
- **Accept names the revision it saw.** `trades.revision` moves on every real
  change (trade/data.py `touch()`); `trade_confirm` requires it and conditions the UPDATE
  on it - a compare-and-set, not a read-then-write. An identical update is not
  a change and un-accepts nobody.
- **Both bags are flagged when a trade runs** (`saves.resync_trade`, in the
  trade's transaction). Whoever accepted FIRST is not the one whose request ran
  it; their client was told nothing and its next whole-bag
  `PUT /api/character/inventory` deleted what they received. While a flag is up
  that PUT is refused with 409 and the bag the server holds; the trade poll and
  the broadcast poll deliver the same thing (`_take_resync`, cleared on
  delivery). The requester is flagged too, in case their response was lost.
- **Items leave the bag before the hotbar keys** (`keys_last=True`).
- **History** is `GET /api/trade/history`, worded from the caller's side
  (trade/data.py `record()`). Finished trades are kept for good - they are what a
  moderator reads when somebody says they were scammed; cancelled ones are
  pruned after `TRADE_CANCELLED_KEPT_SECONDS`, on the offer route, through the
  partial index `idx_trades_cancelled`. **Partial on purpose:** a plain
  `(state, updated_at)` index was picked by the planner for "find my open
  trade" and turned the most-polled read into a scan of every open trade.
- **Same-second ties break on rowid** in trade/data.py's `find_page()`.

- **Staff read an account's trades** at `GET /api/staff/trades` - every state,
  worded from that account's side, a tally by state, under reach
  (`_moderation_target`: out of reach is the same 404 as no such account).
  Paged by the pair `(updated_at, rowid)` through trade/data.py `find_page()`,
  one bounded index read per (side, state); `find_recent()` is its first page.
  app.py still calls the two `_trade_find_page` and `_trade_find_recent`.

**Which character an account is playing** is one rule, `PLAYING_SLOT_SQL`,
and every surface asks it: the trade offer, `/api/players/nearby`, the online
list (and the caller's own "here"), the guild roster, the staff account view's
`playing` flag and a staff teleport's default area. `test_playing.py` holds
the surfaces and scans app.py for any new "saved last" pick.

**Guild chat** has been live since guilds: chat/'s write check and `read_chat`
gate it on membership, and a line carries its guild in `target_id`. The one
sentence for "no guild", reading or writing, is `GUILD_CHAT_NO_GUILD`. The
client refused the tab locally until it was reported; see the game's CLAUDE.md.

## Trade gates: the owner's switch and the 48-hour hold

E3_SCOPE.md, option B, built 6 Oct. The kill is still the game's word (E-3),
so a cheated kill mints real loot; a trade is the only road from one account
to another, so the gates are on it. `test_tradegates.py`.

- **The switch** is `TRADE_KEY` in `server_settings`, beside maintenance and
  PvP: `POST /api/server/trade` (owner, 404 to everyone else, `{"on": bool}`),
  announced, logged as `trade`, and on `/api/status` as `"trade"`. No row
  reads ON (trading came first); an unreadable row reads OFF.
- **Off refuses only `POST /api/trade/offer`**, with 503 - the door is shut,
  nothing is wrong with the caller, the reading `maintenance_refusal()` made.
  The owner, 6 Oct: "allow trade to finish". An open trade may still be
  changed, accepted, executed or cancelled, and dies after
  `TRADE_EXPIRY_SECONDS` untouched, so off is never a half-done trade. The
  answer says how many are still open.
- **The hold**: a mythic-tier piece or a Perfect roll (`trade_held_kind()`)
  taken from a loot bag or bought from the shop gets a `trade_holds` row per
  piece for `TRADE_HOLD_SECONDS` (48 h) - `place_trade_hold()`, called by
  `/api/loot/take` and `/api/shop/buy`. Not by staff grants or trades. A held
  piece is refused by `/api/trade/update` and again at execution
  (trade/data.py `hold_refusal()`, the same sentence both times, saying when).
- **Counted per account and id, not per cell**: free = owned in every
  character's bag and the bank, less live holds. A piece walked to an alt
  through the bank is still held; an older copy of the same id may go. Two
  pieces with one id are one piece.
- **Placing a hold prunes the account's own finished ones**, never anybody
  else's - so `test_ownership.py` needs no allowlist entry for it.

## Loot: the tier first, then the item

`gamedata.roll_loot_tier()` picks which tier a filled bag slot lands on from
the enemy's `tier_odds` (top first: the enemy's own tier, one below, two
below), and `pick_loot_item()` then picks evenly inside that tier, stepping
DOWN to the nearest tier that has something. It used to be one weight per
item, `2^(max_tier - tier)`, which let the catalogue set the odds: eleven iron
pieces outvoted everything and 58% of a boss bag was iron.

- **Every gear piece can drop.** The amethyst and ember weapons and armour
  were finished items marked not droppable and not sold, so the best reachable
  gear was cobalt. `max_loot_tier` is what keeps them rare: nothing drops above
  it. Fishing rods, cooked fish and pets keep their own `droppable = false`.
- **A boss bag is one piece of gear and sometimes a potion**
  (`slots_are_gear`, `bonus_potion_chance`), at its tier or one below.
  `tier_up_chance` rolls one ABOVE the enemy's tier, for elites.
- **Rarest first.** `rarest_first()` orders a bag pet, items, coins, and
  `LOOT_BAG_CAPACITY` is nine. It was six with the coins first and the pet
  appended last, and a drop's gold is up to four coin entries - so on the old
  rules 76% of boss bags ran past six and 573 of 616 boss pet wins were cut by
  `_create_loot_bag()` without a word. A cut now costs the smallest coin.

**Legendary is rare, and `tier_odds` may hold zeros for it.** Dark normals put
ember on 3% of slots (about one an hour); the fire boss and the Crowned roll
`[0, 0.25, 0.75]` from tier 6 (legendary 1 in 4); the other bosses have a zero
on every ember share. A zero keeps `max_loot_tier` - which also sets gold and
pet odds - unchanged. `test_rewards.py` measures the rates with the real roll.

`test_loot.py` holds the odds, the unlock, the boss bag and the order;
`test_api.py` holds that a boss bag with a pet never loses the pet or its gear
to the cell limit.

**Tier 6 is mythic, and it is a roll of its own.** Day 2 filled it with three
weapons that bring their own attack - the Meteorite (mage), the Double Axe
(warrior) and Dynamite (tank), level 22. No `tier_odds` reaches tier 6 (every
boss whose `max_loot_tier` is 6 has a zero first). Instead every enemy row
carries `mythic_odds`, "one in N", which the game works out
(`EnemyData.mythic_odds()`: a table by tier, bosses apart, and an override) and
exports. The owner's call: regular mobs and bosses both drop them, "mixed
rarity but it should be super rewarding getting 1".

- **`gamedata.roll_mythic(enemy, class_id)`** runs at every kill, beside the
  bag. A win is the killer's own class's piece (`mythic_pool()`). A class with
  no mythic of its own, the healer for now, gets any of them.
- **A win makes a bag** even when the bag roll said no, as a pet does, and
  `rarest_first()` ranks it with the pet, so the cell limit never cuts it.
- **The kill answers `mythic`**, and posts a broadcast of kind `"mythic"`
  (`MYTHIC_BROADCAST_KIND`, `by` = the finder), in the same commit as the bag.
  The game draws it as a red banner for everyone online. The owner's
  announcement route takes only `system` and `shout`, so nobody can type one.
- **The rates**: the Crowned 1 in 150 (about 8 hours of farming it), the
  other bosses 300 to 600, then 20,000 for the dark band down to 500,000 for
  light and wind, with small slimes a quarter of their band's ticket.
  `test_loot.py` holds the order, the rates and the roll; `test_equipment.py`
  holds the kill, the bag, the take and the notice, plus the class and level
  gates. The weapons' damage follows the ladder with the Double Axe as the
  tier's sword - since game 0.11.9 a sword of 140, 1.4 times ember's 100 (the
  owner: "pretty weak for a super rare drop"), and 15% damage on each, so a
  mythic is clearly past a Perfect ember piece. `test_equipment.py` still
  holds the Meteorite (53) and Dynamite (23) to the axe's share.
- **The kill is still the client's word** (SECURITY_NOTES E-3). The ceiling
  bounds how many kills a modified client can claim, so it bounds its mythic
  rolls too, but it does not stop them.

## Gold per kill: straight to the purse (game 0.191.0)

Lord, a player, 9 Dec: "Since we have gold as a common currency we should get
gold per kill ... It feels like a chore to pick it up everytime", and the
owner's yes. A kill's gold no longer comes as coins in a bag.
- **`gamedata.roll_kill_rewards(..., gold_alone=True)`** - keyword only, so
  the minigames' `__defaults__[-2:] == (1, True)` check still holds - rolls
  the kill's gold on its own (`roll_kill_gold()`) and returns it as `"gold"`;
  the bag (`build_bag_contents(enemy, with_gold=False)`) holds only items,
  materials, a pet and a mythic. Without it the roll is exactly as before
  (the Endless chest, the pacing tests and every other caller).
- **The same gold as before, on average.** A bag dropped `chance` of the time
  and held `roll_bag_gold()`'s heap; a kill now pays that heap times `chance`,
  at least 1, on every kill. The jackpot dice still roll, and a hit pays the
  whole jackpot heap only `chance` of the time - as rare as before. 200,000
  kills each: bushmage 62.00 vs 63.75, darkslime 407.8 vs 413.7, boss 3519 vs
  3524 - kills are a hair richer (the gate's share of the jackpots).
- **Far fewer bags.** A bag now drops only when it holds something: bushmage
  30.6% of kills -> 9.6%, darkslime 30.3% -> 9.2%; a boss still always drops.
- **The mint: `/api/combat/kill`** credits it through `gold_delta(db,
  user_id, slot, gold, "loot", "kill <enemy>")` after `record_kill`, in the
  kill's own commit, and answers `"gold"` and `"purse"` (the purse it left,
  or null when there was no gold). `kill.register` takes `gold_delta` now.
  Reason `"loot"`, so events/data.py's `EARNED_REASONS` count it as earned
  gold and the gold-flow report puts it with bag coins. It is the second loot
  mint site; loot/routes.py's take (coins still in old bags, a GM's gift) is
  the first, and both go through `gold_delta()`.
- Tests: test_loot.py (never coins in a gold-alone bag; within 6% of the
  bags' gold, seeded), test_economy.py (a kill's mint keeps the invariant,
  its ledger row, its "purse"; the bag take's mint on a planted coin bag),
  test_packages.py (the bare app's kill pays 12 into the purse through the
  ledger), test_concurrency.py CC-2 (counts its own bag's ledger row only).
  The spies in test_events, test_world and test_larder pass `gold_alone`
  through.
- **Deploy this first.** A 0.191.0 game against an older server gets coins in
  its bags, as before. An older game against this server gets its gold in the
  purse with no "+gold" shown, and the purse on screen catches up at its next
  load. Nothing is lost: a save's `gold` is ignored (saves/routes.py), so an
  older game's stale figure cannot write over it.

## The difficulty countdown (game 0.194.0)

The owner: "need a countdown global for enemy change in difficulty".
- world/services.py: DIAL_SETTLE_SECONDS 60 (was 15) - every game counts
  the minute down on screen. dial_change() keeps what the monsters act on
  as the change is made (dial_acting(): the old dial's own once landed, its
  "from" while it still counted) as `from_more`/`from_tougher`; a change
  made mid-countdown starts the minute again from what stands.
  dials_public(dials, now) adds "lands" (at + 60) to every area, and "from"
  {more, tougher} while dial_counting(); an area turned down to 1x/0% is
  told until it lands, then not at all.
- The books (presence.py dials_from) and the kill ceiling allow the higher
  of old and new: more - more_allowed() takes from_more too, within the
  grace hour; tougher - tougher_allowed(), until DIAL_LATE_SECONDS (30)
  past the countdown, for a late clock or poll. presence.py keeps its own
  DIAL_SETTLE_SECONDS / DIAL_LATE_SECONDS; test_world holds them equal.
  killwatch _dial_extras reads from_more too.
- **Deploy this first.** A 0.193.0 game reads only "since": it acts on the
  new 15 s after it (its own number), plain until then; the books allow it.
- Tests: test_world.py W-10 (the countdown block; presence reads "from").

## The Crossroads' signs (server only, after game 0.193.0)

The owner: "now we need to add some signs around the center". Five signs
round the Big Field's arrival (4312, 3592): one beside it (every land is one
element; M shows the map's colours and names) and one to the north, south,
west and east naming the lands that way. world/services.py
`BIGFIELD_SIGNS`, put in ONCE by init_db like the town's, marked by their
own server_settings row `world_signs_seeded_bigfield` - so a server whose
town signs went in long ago still gets these, and the town's are not put
back. Taking them away keeps them away; the owner edits them in the game
like any sign. No game change: the game already asks for any area's signs.
- Tests: test_signs.py (the Crossroads block after SG-1), test_schema.py
  (both seed rows set aside; the first boot adds the town's and these).

## The Big Field trimmed, one land an area (game 0.193.0)

The owner: "first i need to trim the large field by getting rid of all the
small boxs around the map", then "apply elements to each of those land and
keep elemental monsters in those areas", "earth dousnt need two areas".
Nothing in the server's code changed - only **gamedata.json**, the game's
export: the Big Field's spawns (536 -> 445: the 66 small rooms round its
edge are gone, and every area is one land - no electric or poison, no
skeletons in the earth or fire packs, the arena the skeletons') and every
enemy's placed_count, so the kill ceilings and the books follow the map.
- **Deploy this first, and the game straight after.** The books judge every
  Big Field monster against this map ("ysortworld/enemies/<land>_<n>_<kind>"
  - renumbered); an older game's Big Field there is "not on the map", so its
  kills there wait for the game's update with receipts on.

## The difficulty dials: more of each, and tougher (game 0.192.0)

The owner: "i should be able to increase difficulty freely and make the tests
into real enemies so i do not have to place many enemies i could place 1 and
get the same result by upping to desired difficulty". Two dials an area, on
the GM panel's new Difficulty tab:
- **"more"**, 1x to the area's top: (more - 1) of each placed monster that is
  no boss stand beside it, built by the game running the area (swell.gd, the
  same "#swell<n>" mark as a stir's swell) - real ones, shared and paid.
  **The top is what a game draws**: DRAWN_MOST 640 (monstersync.gd
  MAX_MONSTERS) // the area's placed monsters, at most MORE_MOST 16 - the
  Field (27) and the town fight (3) go to 16x; the Big Field (445 since
  game 0.193.0) cannot go up at all. Bosses (slots_are_gear) are never
  counted or dialled.
- **"tougher"**, 0% to TOUGHER_MOST 300%: more health and harder hits for
  every monster there, applied by the games (the network costs nothing).
- **world/services.py**: DIALS_KEY "world_dials" (one JSON row: area ->
  more, tougher, more_was, at), dial_rooms(), dials_from(), dials_public(),
  more_allowed() (a "more" turned down still allows what stood for
  DIAL_GRACE_SECONDS, an hour), dial_change().
- **POST /api/server/world/dials** `{"area", "more"?, "tougher"?}` -
  set_dials, owner and co-owners, password again (routes.lock). GET
  /api/server/world adds "dials" (every area: placed, top, more, tougher)
  and "dial_limits". The broadcast poll's "world" always carries "dials"
  ({area: {more, tougher, since}}, only areas dialled up) and "now".
- **The games wait DIAL_SETTLE_SECONDS (15) after "since"** before acting:
  presence.py reads the dials every DIALS_READ_SECONDS (5) and hands each
  book its area's (set_dials(); combatbook AreaBook.more, .tougher), so the
  books always know a dial before a monster is built or raised for it.
- **The books** (combatbook.py): `_judge_swell()` takes a "#swell" monster
  as on the map under the stir's rule OR the dial's (its spot's kind, no
  boss, its number under `more`), in any area; `_toughened()` takes a
  monster born, or raised ("mh"), with up to `tougher` times what it could
  otherwise have had (a stir's, a boss's fight's).
- **The kill ceiling** (kill/routes.py, `more_for` -> world/routes.py
  more_for()): each spot of the enemy in a dialled area stands
  more_allowed() of it; in the Big Field the bigger of that and the swell,
  never both. killwatch.py allows the most each dial says or said
  (_dial_extras(); it cannot see when).
- Tests: test_world.py W-10 (rooms and tops, the route and its 400s, the
  poll, the ceiling with its grace, presence's reading and hand-off),
  test_combatbook.py CB-19, test_killwatch.py (a dialled burst).
- **Deploy this first.** A 0.192.0 game against an older server hears no
  "dials" and changes nothing; an older game against this server ignores
  them (and a dial set then builds nothing on its side).

## The store sells iron to amethyst

Decided by the owner on day 1: the general store stocks every weapon and armour
piece from iron to amethyst (tiers 1-4) at its value, so a player farming one
band saves for the next band's set, and the fishing worm and the iron to
amethyst rods, without which only the iron rod could be had and worms came one
at a time from loot. Ember, armour or rod, is still found, never bought. The
stock list is the game's `generalstore.tres`, read here through gamedata.json,
so a stock change is a re-export, a copy and a restart, with no code change.

- **Anyone may buy any piece.** `/api/shop/buy` has no level gate on purpose;
  the equip routes refuse a piece until the character reaches its
  `required_level`.
- **The pace is measured, not assumed.** `test_pacing.py`, "THE STORE SELLS
  IRON TO AMETHYST", rolls kills through the real `roll_kill_rewards()` with a
  seeded generator swapped in for `_rng`, and holds each next set at 2.5 to
  4.5 hours of the previous band's gold (about 3 to 4 today; 5 to 9 until
  game 0.118.0 doubled the gold - "A quicker game" below). It also holds the
  shelf against the catalogue: every tier 1-4 piece on it, nothing of tier 5.
- **The 5 Oct price pass** (the owner: a few lucky kills or a good fishing
  trip made the old prices trivial): every weapon, armour piece, amulet and
  rod doubled, every potion quadrupled, worms, fish, gold and pets left alone.
  Sets were 2 to 6 hours. Potions were a quarter of what a cooked fish of the
  same tier costs per point healed; now they match, within a fifth, at every
  tier, and `test_pacing.py` holds that too. Gold drops do not read item
  values (`GOLD_TIER_RATIO` in the game), so a price change is a pure sink
  change. It also moves the trade tax, which is 5% of `value`.
- **The shop buys** (5 Oct). `POST /api/shop/sell` takes one carried cell
  and the item the game saw in it (ONE CELL AT A TIME), prices it with
  `gamedata.shop_sell_price()` - `value` times the shop's `sell_multiplier`
  (0.05), rounded down, never at or above what the same shop charges - and
  MINTS the gold through `gold_delta()` under `shop_sell`. Money, pets and
  quest items are refused (`SELLABLE_TYPES`). `GET /api/shop/<id>` lists
  `sell_prices` from the same function. The rate is measured, not guessed:
  `test_pacing.py` holds an hour's drops sold at a tenth to the whole of the
  hour's coin, and the next set four to nine hours away even selling
  everything. **Selling turns an item grant into gold**, which is one reason
  `/api/staff/grant` is owner-only (since 6 Oct 2026; it was mod and up, and a
  mod could give themselves potions and sell them, or a Perfect mythic and
  trade it on). The whole-bag and whole-bank writes went with it - see "The
  owner is the only item source" below.
- **Tests read prices from the catalogue.** `test_economy.py` and
  `test_equipment.py` had a potion's 50 typed in, and the price pass turned
  seven checks red that were about the ledger and the tooltip, not the price.
- **The mythic weapons are free (game 0.69.0).** The owner: "add mythic
  weapons to the shop marked as free so new players can use free"; asked how,
  "Real ones, free, any level". The shop's `free` list (the game's
  `ShopData.free`, exported) is the Meteorite, the Double Axe and Dynamite, and
  all three are worn from level 1 now (`required_level` was 22).
  - `shop_price()` is 0 for them; everything else keeps its floor of 1.
  - `/api/shop/buy` hands one over with no gold moved, no ledger row (a zero
    is not a ledger event) and no trade hold, ONE EACH per character:
    `shop/data.py where_held()` counts its bag, what it wears and its
    account's bank, and the refusal says where the first one is. Quantity 1
    only. The write lock every write route takes keeps two claims at once
    from both reading "none".
  - **The plain piece, never rolled.** A drop always rolls
    (`meteorite~d104p96`), so the plain id is the free one:
    `gamedata.is_free()`. `shop_sell_price()` refuses it and `shop_sell` says
    why; `trade/data.py hold_refusal()` refuses it at the offer and again at
    the crossing. A rolled drop sells and trades as it always did, and is
    capped by what the shop would charge in gold for the base
    (`vendor_pays()`, which the catalogue answer's `sell_prices` uses).
    Throwing the free one away and taking another re-rolls nothing. An owner
    grant of the plain id ("plain") is the free piece too.
  - `GET /api/shop/<id>` lists the free rows first, `"free": true` at price 0,
    and names the plain free ids in `free_ids`, which the game's Sell list
    leaves out.
  - Lost on a full death like any worn gear; the shop gives another. The
    healer has no mythic yet, so there is none for it.
  - `test_economy.py`, "the free mythics".

## Quality rolls: the roll is in the id

The owner, 5 Oct: "random stats on all items because it gives loot a better
value if a rare max roll". A dropped piece of gear rolls every stat it has
above zero - damage, armour, max health, max mana, the damage bonus - each on
its own, `QUALITY_LOW` to `QUALITY_HIGH` (85-115) percent of the catalogue
number, from a triangle peaked at 100. One drop in `QUALITY_PERFECT_ODDS` (100)
is Perfect, every stat at `QUALITY_PERFECT` (120). Gear bought from the shop
rolls the same way, at the till. QUALITY ROLLS in gamedata.py; the numbers and the
letters come from the game through gamedata.json.

- **The roll is part of the item id**: `jadechest~a104h96`. That is the whole
  design, and the reason is everything that did not change: carry, bank, loot
  bag entries, the equipment map, trade rows and staff whole writes all hold
  an id, and every route that moves one checks "the item the game saw in that
  cell" - so a rolled piece moves by the paths that exist, and those checks
  cover the roll. No migration: a piece from before is a plain id, 100%.
- **`gamedata.item_row(id)` is the one way to ask what an id is.** A rolled id
  is not a key of `ITEMS`, and `ITEMS.get("ironsword~d107")` is None - an item
  nobody has heard of: `_stack_limit()` gave it 9,999, a trade offer said "No
  such item", `equip_slot_for()` gave it no slot. Every lookup by id in
  gamedata.py and app.py goes through `item_row()` / `has_item()` now, which
  hand back the base row with the rolled stats scaled, `base_id`, `rolls` and
  `perfect`, and "Perfect " on a Perfect name. Iterating `ITEMS` (the shelf,
  the loot pool) is still right. **`test_quality.py` Q-7 scans app.py and
  gamedata.py for an `ITEMS` lookup by id** and fails on a new one.
- **`split_variant()` is strict**: every stat the piece has, once, in
  `QUALITY_FIELDS` order, 85-115 each or 120 all. One roll has one spelling,
  or two spellings of it would be two items to every cell check.
- **`scale_stat()` is integer arithmetic, halves up** - `ItemRegistry` does
  the same sum in GDScript, and `gear_bonuses()` derives max health from it.
  Both suites hold one table of pairs.
- **A roll changes what a piece does, not its price.** `value` is the
  catalogue's, so `shop_sell_price()` pays a roll its base piece's price
  (capped by what the shelf charges for the base - the shelf never holds a
  roll) and the trade tax is 5% of the same number.
- **Where a roll is made**: `build_bag_contents()` for every gear slot,
  `roll_kill_rewards()` for the mythic, and `/api/shop/buy` for every piece it
  sells (`roll_quality()`, which reads `_rng` when called, so a test's seeded
  generator reaches it).
- **The shop rolls at the till.** The owner, 5 Oct: "item stats say ? and
  are revealed upon buying in shop only". The shelf lists the catalogue id
  and its price (a roll cannot be bought by name: `shop_price()` has none),
  and the purchase hands over `roll_quality()` of it at that price, whatever
  it rolls - so an average purchase is the catalogue piece, as it was, and a
  Perfect is a hundred purchases on average. The answer's `item_id` is the
  roll, `stock_id` the shelf's id, and the ledger line names the roll.
  `/api/staff/grant` takes `"quality": "plain" | "roll" | "perfect"` ("store",
  which the first build-3 game sends, is read as plain), and
  refuses an id that looks like a roll and is not one (an unknown plain id is
  still stored as typed - ids are not whitelisted).
- **The broadcast names the piece, not the id**: `mythic_find_text()` reads
  `item_row()`, so a Perfect find says "found the Perfect Meteorite".
- **`CURRENT_CLIENT_BUILD` is 6** (game 0.44.0): a build-2 game reads a
  rolled id as its error item, a build-3 game a resisting one (below), a
  build-4 game - anything from 0.11 to 0.40 - draws nobody's aim or health and,
  in a browser left on an old upload, swings every keyboard attack at the
  screen's corner (Gary's "only attack left" in Chrome), and a build-5 game
  sends no install id, so its logins are not bound (TOKEN LIFECYCLE, below).
  Raise the minimum to 6 once 0.44.0 is on the site: that binds every login,
  ends every unbound one, and asks staff for the password again.
- **One spelling means ASCII and the very end.** `_VARIANT_PART` and
  `_VARIANT_SUFFIX` said `\d` and `$` until 7 Oct: Python's `\d` is every
  Unicode digit and `$` matches before a final newline, so
  `"ironsword~d\u0661\u0660\u0667"` and `"ironsword~d107\n"` were the 107 roll
  too - three ids for one piece, two of them the error item in the game. It
  is `[0-9]` and `fullmatch` now; the MALFORMED list holds both.

**Armour resists an element** (0.11.0, ELEMENT RESISTANCE in gamedata.py). The
owner, 7 Oct: "add resistance to armor with a ? random roll also in the shop".
Every piece of ARMOR worn in a slot (helm to amulet; never a weapon) rolls one
of `RESIST_ELEMENTS` (the game's `Element.Type` 1-7, the seven lands) and a
percent from its tier's row of `RESIST_RANGES`, evenly - the top of it on a
Perfect - as the LAST part of the roll: `jadechest~a104h96r605` is fire, 5%.

- **`_parse_variant()` is the parser** (base, rolls, resist); `split_variant()`
  wraps it and stays a pair, `item_row()` adds `resist_element` and
  `resist_percent` (0 and 0 for none). A resistance on a weapon, outside the
  range, not two digits of percent, not last, twice, or below the top on a
  Perfect is a malformed roll; one missing is a piece from before and fine.
- **`roll_quality()` appends it** (`_resist_part()`), so a drop, the till and
  the owner's `"roll"` grant all carry one. `perfect_id()` alone stays one
  answer per piece, for tests; `perfect_id(id, resist=True)` is what a Perfect
  drop and the owner's `"perfect"` grant hand over.
- **Nothing else here reads it.** What it does - matching pieces added up to
  `RESIST_CAP`, taken off a hit of that element - is the game's
  `Player.damage_taken()`, on damage this server never sees. It changes no
  price, maximum, bound or trade rule.

`test_quality.py`, Q-8 for the resistance. test_loot, test_rewards and
test_equipment read dropped ids through `item_row()` / `base_id()` for the
same reason the app does.

## A poll that always answers (game 0.134.6)

The owner, after a lesson on gateways: a request built from many parts
should give up a part, not the whole answer. `GET /api/server/broadcasts` is
that request - messages, maintenance, PvP, the lands, events, teleport,
guild, party, trade, trade sync, chat news, asks, reports - and it is the
HEARTBEAT: a game whose poll keeps failing says the server is gone after
25 s and signs its player out at 90. So one part raising (a whisper notice, a
guild query after a migration) answered 500 and would have signed out every
player online. A POLL THAT ALWAYS ANSWERS in app.py:

- **Every part that is not the heartbeat goes through `_poll_part()`**: one
  that raises is logged with its traceback (`[POLL] <name> failed`), left
  out (`fallback` - None, or {} for the parts spread into the answer, guild
  and the report counts) and named in the answer's `"missing"`. The poll
  still answers 200. `missing` is only there when something was left out.
- **Vital, unguarded**: the beat (`stamp_presence`), the messages, their
  cursor (`latest_id`) and `maintenance`. If those fail the poll should fail.
- **A part that writes is rolled back** to where it began (`writes=True`, a
  savepoint): the lands (`world_public` may start a stir and announce it),
  events and the online sample - all "caller commits". Without it a part that
  wrote half and then raised was committed with the beat. `_take_resync`
  commits itself, so it takes no savepoint; a part that commits inside one
  ends it, and the RELEASE after is passed over.
- **A new part on this poll goes through `_poll_part()`**, with `writes=True`
  if it writes and leaves the commit to the caller.
- The game keeps what it has for a part named in `missing` (its CLAUDE.md, "A
  part the server left out is kept").
- `test_poll_parts.py`: a broken part still 200 and named, the others all
  there, logged by name, a half-written part rolled back, two at once, the
  spread parts left out rather than sent as "no guild", and whole again once
  mended. Sabotage-caught: the guard re-raising (5 red), the lands without
  their savepoint (the rollback check red).
- **Deploy order: either** - see the game's note.

## A picture meets five readers (E-23, 14 Nov 2026)

`pip-audit -r requirements.txt` found 42 published flaws in Pillow 12.3.0,
the only C parser here that reads bytes a stranger chose - every chat upload
and fetched link goes through `chat/services.py decode_relayed_image()`. Two
fixes: **Pillow==13.0.0** in requirements.txt (the server installs it on its
next update; the PC's venv needs `pip install -r requirements.txt`), and
**`Image.open(..., formats=PICTURE_FORMATS)`** - PNG, JPEG, GIF, WebP, BMP,
the game's `UPLOAD_KINDS` - so no other reader (TIFF, EPS through
Ghostscript, MSP...) ever sees a player's bytes. **A new picture format the
game sends goes in that list too**, or the server refuses it.
test_chatrooms.py "only the five formats a player can send"; SECURITY.md
invariant 48.

## Seeing each other: presence.py, a second process

The owner, 5 Oct: "i want to make other players see each other" - over a live
connection, showing the body walking and idling the right way round, the name
over the head, their attacks and their pet following. `presence.py` is a small
asyncio WebSocket server on 127.0.0.1:5001, path `/ws/presence`, run as its own
service beside gunicorn. Its header holds the wire; `test_presence.py` holds
every rule.

- **Why not a route.** gunicorn runs two workers that share no memory and
  eight threads between them; a socket held open for a session would hold a
  thread. One asyncio process keeps every connection in one place, in memory.
  A position is worth something for a tenth of a second, so the relay writes
  none of it to the database - only the sample below.
- **It never sees a login.** `POST /api/presence/ticket` (behind
  `require_auth`, `{"slot"}`) writes a ticket to `presence_tickets` - stored
  hashed, tied to the session that asked, two minutes long - and answers
  `{ticket, expires_in, socket_url}` (the route is players/ since 18 Oct).
  The socket takes the ticket. Every rule about who may sign in stays here in
  app.py: a ban, a logout, a login
  elsewhere or a password change deletes the session, and presence.py drops
  the connection within `SWEEP_SECONDS` without app.py knowing it exists.
- **Who somebody is comes from the ticket**, written from this file's own
  rows: name, class, level, rank (`role_for`), name hue, guild tag and the
  pets the character holds (carry for that slot, plus the bank). The game says
  only where it is (area, x, y), which animation its body plays, which aura is
  lit and which pet is out - and a pet it does not hold is dropped. The game
  renews the ticket every minute, which is how a level-up or a new guild
  reaches other screens.
- **`socket_url`**: `ELUSION_PRESENCE_URL` when set; behind the proxy
  (`ELUSION_TRUSTED_PROXIES` above 0) the same host the request came to, under
  `/ws/presence`, `wss://` for an https page - one address for the page, the
  API and the socket, which the browser build needs; run locally, the
  presence port on the host the game used.
- **Limits**: one connection per account (a second replaces the first), 40
  messages a second with a burst of 80 (30 and 60 until game 0.19.0, when a
  healer's ten orbs a second became ten more messages), 2 KB a message (64 KB for a leader's
  world message; anything else that big is closed with 1009, "too big"), 1000
  connections, hello within 5 seconds. Moves are relayed ten times a second
  per area, on the beat (0.76.0). A leader is allowed `NEED_MESSAGES` more for
  every "need" this server sends it (0.76.0: a crowd walking in had it
  dropped "too fast") - "A crowd of 128", below.
  **And bytes** (15 Nov 2026, A FLOOD IS NOT A CROWD, SECURITY_NOTES E-26):
  a world (`w`) and a run's messages (`en`) are copied to the room, so they
  are held to `RUN_BYTES_PER_SECOND` (128 KB) a game, `RUN_BYTES_BURST` (1 MB)
  at once, and `NEED_BYTES` (256 KB) more for each game walking in - once in
  `NEED_CREDIT_SECONDS` each, or a second account's "sync" would buy a flood.
  Past it dropped and counted (`bytes_held`), never closed. An honest Big
  Field leader is about 22 KB/s. **A new big message that is copied to a
  room goes in `BYTE_LIMITED`.** test_presence.py P-32.
- **And, since 0.7.0, the monsters** - next section. PvP stays in "Decided,
  not built".
- **THE AURA'S HEALS (game 0.40.0).** A healer's aura heals whoever stands in
  its ring, and its blobs heal the players outside it within reach - each game
  healing its own player from the "heal" picture this server passes on. The
  healing check (`_reconcile_heals`) would call that health unexplained, so
  when a healer's "heal" arrives presence.py, which knows where everyone
  stands, writes a `consume_grants` row - `HEAL_GRANT_ID` (`__spellheal__`),
  'HP', `ceil(max_hp * aura_heal_share) + HEAL_ROUNDING` (8) of that
  character's own maximum, derived with what it wears - for every player in
  the area within `aura_reach * HEAL_REACH_SLACK + HEAL_REACH_PAD` (1.25x +
  48 px) of the aura's middle, the healer too. Not for a caster whose ticket
  says another class, and not twice inside `aura_cooldown *
  HEAL_COOLDOWN_SLACK` (0.75) - those still pass on as pictures. Written at
  once (`grant_heals()`, a thread), since the healed game's next save is
  checked against it; the reconciler adds it to `granted["hp"]` like a potion.
  `Player.slot` is kept for it whether the books are on or not. The numbers
  are the catalogue's (`aura_numbers()`); a catalogue without them grants
  nothing. **Deploy this before players have game 0.40.0**: a server without
  "heal" in `ATTACK_KINDS` refuses the whole batch it comes in, the healer's
  orb pictures with it. Held by test_presence.py P-10.
  **The Gold Staff's rolls (game 0.180.0)**: the owner, "healers staff 10%
  chance for double heal 1% chance to heal every allie in the party". The
  "heal" picture's flags carry the healer's rolls - `HEAL_DOUBLE_FLAG` (16)
  owes twice the share, `HEAL_PARTY_FLAG` (1) owes the share to every member
  of the healer's party in the room as well, however far (`Player.party`,
  read at hello and every sweep), once each. Honoured only when the ticket's
  gear holds a Gold Staff she may wear (`holds_heal_rolls()`: "LASER" among
  `gamedata.best_loadout()`'s attacks, the books' own reading); anybody
  else's flags grant a plain aura, and the cooldown holds either way.
  **Deploy this before players have game 0.180.0**, or the rolls' extra heal
  is clamped. P-10.
- **THEIR AIM AND THEIR HEALTH (game 0.41.0).** The owner: "i need to be able
  to see other players directional bar etc ... i want players to see
  everything i see". A state may carry `aim` (where the aim ring's ball points,
  whole degrees 0-359) and `hp` (health, whole percent 0-100); `clean_state()`
  refuses the state for one out of range or not a whole number, and keeps -1
  for a game that sends none. Both ride on every step - `[id, x, y, m, fx,
  pet, ts, aim, hp]`, nine where there were seven, so a game from before reads
  the first seven as ever - and in the join entry. Nothing else reads them;
  the books do not. test_presence.py: carried, refused out of range, told in
  a join.
- **WHERE EVERYONE STANDS, WRITTEN DOWN (19 Oct; LAUNCH_ONE_WAY_DOORS.md,
  D3).** `saves` holds no position, and one nobody wrote down cannot be had
  back. Every `POSITION_SAMPLE_SECONDS` (15) presence.py writes a row to
  `position_samples` (`at, user_id, slot, area, x, y`) for each character in
  an area that moved or changed area since its last one, and prunes rows past
  `POSITIONS_KEPT_SECONDS` (two weeks) hourly. It is its own write after the
  books' (`flush_positions()`, `write_positions()`), so a database from
  before the table loses nothing the books judged; it says so once in the
  log. **Nothing reads it yet**: it is the history the world boss, server-run
  monsters and E-3's last step will choose their numbers from. About four
  million rows over two weeks at 50 players moving all day. test_presence.py
  P-12.

- **A CLOCK THAT GOES WRONG CARRIES ON (28 Oct).** The four clocks
  `start_clocks()` starts - the tick, the sweep, the books, the health - are
  tasks nothing awaits, and a task that raises just ends: the process stays
  up, sockets are still accepted and systemd restarts nothing. One bug in a
  tick froze every player on every screen until somebody restarted presence;
  one sweep the database refused (busy past its five seconds) stopped
  dropping banned and signed-out games for good. Every turn of every clock
  now goes through `_turn()`: the error is counted in `clock_errors`, said in
  the log with its traceback - once, then at most every
  `CLOCK_ERROR_REPORT_SECONDS` (60) a clock with how many came since - and
  only that turn is passed over. A cancel is not an Exception, so
  `stop_clocks()` still stops them. **A new clock goes through `_turn()`
  too**: test_presence.py P-23 reads `start_clocks()` and fails on one that
  does not. The owner asked after his asyncio unit: "anything we can improve
  on now".
- **THE LOOP NEVER WAITS (1 Nov).** presence.py is one event loop for every
  player, so a database call or a sleep made on it holds every socket while
  it runs. **Every database call is handed to `asyncio.to_thread`, and
  nothing calls `time.sleep`** - test_presence.py P-25 reads presence.py's
  own code and fails on either, a call through a helper too. A big loop of
  plain Python (a report over many rows) it cannot see: hand that off too.

## Shared monsters: one game runs them, presence.py passes the notes

The owner, 6 Oct: "shared monsters separate loot bags". Everyone in an area
fights the same monsters. The server does not simulate them - it has no map,
no collision and no AI, and growing those here is E3_SCOPE.md's option C, "a
season". Instead one GAME runs each area's monsters and presence.py decides
only who that is and who hears what. The game side is the game repo's
`src/world/monstersync.gd` and CLAUDE.md, "Shared monsters".

- **Only games that say so share.** A hello with `"v": 2` (`SHARED_VERSION`);
  the welcome says the server shares too. A game without it (a build from
  before 0.7.0) is never made leader, never sent monsters, and carries `"v": 0`
  in its join entry so a leader's monsters do not chase it - it fights its own,
  as before.
- **The leader** of an area is the sharing game that walked in earliest
  (`Player.joined_at`). `self.leaders[area]`. Everyone sharing the area hears
  `{"t": "lead", "a", "id", "n"}` when it changes or when someone comes or goes
  (`n` = how many others share, so a leader alone sends nothing). When the
  leader leaves - another area, a closed socket, a drop - the next in line is
  named at once.
- **`w`, world, is the leader's alone.** `relay_world()` passes it on exactly as
  sent (the raw text, never re-encoded), to everyone else sharing the area or
  to one game (`"to"`); from anybody else it is dropped, so a game that was
  leader a moment ago cannot move monsters on screens it no longer runs. What
  it says is the games' business.
- **`h`, hits, go to the leader and nowhere else**, with who sent them, after
  `clean_hits()`: `[[monster, damage, element]]`, whole numbers (not bools),
  damage 1-`MAX_HIT`, at most `MAX_HITS_PER_MESSAGE`.
- **`need`.** A sharing game entering an area, or saying `sync` (its world was
  rebuilt), makes the server ask the leader to send it everything.
- **Kills are unchanged.** Each game whose player hit a monster reports the
  kill through `/api/combat/kill` itself, and is paid from the server's own
  roll - which is what "separate loot bags" means. The E-3 ceilings are per
  account, so two players sharing a kill each stay inside their own.
- **The honest limit.** The leader is trusted with the monsters the way every
  game is already trusted with its own kills (E-3) - since game 0.87.0 with
  where they stand and not their health (THE SERVER OWNS THEIR HEALTH, below):
  before that a cheating leader could move,
  heal or kill the monsters on everyone's screen, or set the game's own
  monsters on somebody, and nothing more than a cheating game could always do
  to its own. It cannot touch anyone's health, bag or gold - those stay on each
  game and on this server - and each follower builds every attack from its own
  copy of the monster and caps the few numbers a `w` carries
  (`monstersync.gd`, `safe_spike()` and `safe_pillar_damage()`), so it cannot
  make one hit harder either. Since 0.10.0 this server reads every `w` into its
  books (next section) - and still passes it on exactly as sent.

`test_presence.py` P-7.

## Attacks and levers, and every step (game 0.19.0)

The owner, after his first game with somebody else: "i could not see their
attacks but they could see mine the had to lower the gate to boss", and,
running past them, "i noticed some lag wobble". `presence.py`'s header,
"ATTACKS AND LEVERS", has the wire; `test_presence.py` P-9 holds every rule.

- **`x`: a picture of every attack.** A game says which attacks it just made -
  `[kind, ts, ox, oy, tx, ty, delay, flags]`, at most
  `MAX_ATTACKS_PER_MESSAGE` - and `relay_attacks()` passes them to everyone
  else in the area, never back. `clean_attacks()` refuses the whole message
  for one bad attack, as `clean_hits()` does: a kind outside `ATTACK_KINDS`,
  a clock that is not a whole number in `[0, MAX_CLOCK]`, a position outside
  `POSITION_LIMIT`, an origin further than `ATTACK_ORIGIN_SLACK` from where
  the player's last state stood, a target further than `ATTACK_REACH` from the
  origin, a delay or flags out of range. **A picture is not a hit**: the books
  never read it, and the games that draw one draw a copy that touches nothing.
  The welcome's `"x": RELAY_VERSION` says this server takes them; a game sends
  none to a server that does not.
- **`l`: a lever pulled.** `pull_lever()` takes a node path in the area's
  scene (`LEVER_PATTERN`) and where it was pulled to, passes it to everyone
  else in the area, and REMEMBERS it in `self.levers[area]`, the latest pulled
  last, so `_send_levers()` can tell a game that arrives (or says `sync`)
  `{"t": "levers", "p": [[name, on], ...]}` and it opens what is open. In
  order, because two levers drive the Field's gates and the last pull is the
  one that counts. At most `MAX_LEVERS_PER_AREA` names an area; forgotten
  when the area empties, with its monsters' books.
- **Every step, with the game's clock.** A state may carry `ts`, the game's
  own clock in ms (`clean_clock()`; absent from a game before 0.19.0, and a
  bad one refuses the state). It goes out as the seventh field of a move and
  in a join entry (-1 for none), and the games play other players back on it
  instead of chasing the newest step. And a tick's `moves` now carries EVERY
  step a game sent since the last tick (`Player.take_steps()`, the newest
  `MAX_STEPS_PER_TICK`), not only the newest: the game's ten a second and the
  server's ten ticks are two clocks, two states often landed in one tick, and
  the one dropped left a hole a fifth of a second wide in the walk. A game
  before 0.19.0 reads the six fields it knows and takes the steps in order,
  so it ends where it always did.
- **40 messages a second, burst 80** (`RATE_PER_SECOND`, `BURST`), from 30
  and 60: a follower healer sends ten states, ten batches of hits and now ten
  of attack pictures a second.
- **Deploy order: this first.** A game ahead of its server sends neither `x`
  nor `l` (its welcome has no `"x"`) and plays as 0.18.

## The Descent together (game 0.126.0)

The owner: "lets set up party", "any class can join". presence.py seats
"descent" a room per party (`INSTANCED_PLACES`) and says so in the welcome
(`"dr"`: `DESCENT_ROOMS`): a party's games share its Descent, a stranger has
one of their own. The first in leads the room's monsters (shared as any
area's are; the game marks them its run's - worth nothing, no kill report)
and nothing there is booked. The run crosses as "en" through the same
`clean_run()`: the leader's line ("r", twelve numbers: the run's key, state,
floor, room and doors, the countdown, the party's size, gold) and each
player's own ("me", four: key, down, picked, the door walked into), and "go"
for the countdown. test_presence.py P-26. **Deploy the server first**: a
0.126.0 game against an older server hears no "dr" and plays the Descent
alone, as before.

## The Healer's Run with the party (game 0.105.0)

The owner: "make it to where you can join with your party". presence.py seats
"healerrun" a room per party (`INSTANCED_PLACES`, as the Endless) and says so
in the welcome (`"hr"`: `HEALER_ROOMS`); a game in a party playing the run
says it stands there, its steps are where its healer runs, and the run crosses
as "en" exactly as the Endless's does (the same `clean_run()` - whole numbers,
the leader's keys the leader's). Nothing there is booked; each player's gold
is their own run, paid at Leave by the minigames route. A game's own line
("me") may be up to `RUN_ME_MOST` (8) numbers - the run's is six, for its
Ready, its countdown and the party's board (it was four, the Endless's).
test_presence.py P-24. **Deploy the server first**: a 0.105.0 game against an older server
hears no "hr" and plays the run alone, as before.

## The Endless for a party: an arena each, and the run between them (game 0.93.3)

The owner: "we need a 4 player party plan but can play solo duo or 3 or 4",
then "lets do it". presence.py's header has the wire (ONE ARENA A PARTY, THE
RUN BETWEEN A PARTY); test_presence.py P-21 and P-22 hold it.

- **An arena per party, chosen here.** An area in `INSTANCED_PLACES`
  (`{"endless"}`) is never one room for everybody: a game that says
  "endless" is seated in `endless#p<party id>`, or `endless#u<account id>`
  with no party (`instance_room()`). The game is never asked and never told
  which - the room's name goes out as its area, as a data-guard room's does
  - so nobody can walk into another party's run by naming it. The party is
  read at hello and every sweep **whatever `ELUSION_NEAR` says** (it was read
  only with NEAR on), and `rehouse()` moves anybody whose party changed
  while they stand there, with the guard's leave/join/lead messages. At the
  guard's "alone", everyone has a room of their own here too.
- **"en" passes the run** between the games in the arena that said `"en": 1`
  in their hello (the welcome says it too): the leader's line (`r`), its
  slimes born (`sp`) and everything for a game that walked in (`full`,
  with `to`) - those three the leader's alone - and anybody's hits on the
  swarm (`h`, `[slot, batch, damage]`), their own line (`me`), `go` and
  `need` (to the leader alone). `clean_run()` takes whole numbers only, each
  list bounded (`MAX_RUN_HITS`, `RUN_SLOTS`, `RUN_BATCH_MOST`,
  `RUN_FULL_MOST`), and `MAX_RUN_BYTES` (32 KB) a message. Re-encoded, with
  `id`. What the numbers mean is the game's (endlessparty.gd).
- **`RUN_SLOTS` is 8,192 since game 0.148.0** (the owner: "4 players
  attacking with 5000 slimes"). It was 4,096, so with a crowd of 5,000 every
  hit on a slime numbered 4,096 or above was dropped here and that slime
  lived on in every other game. Above the swarm's most, never equal to it.
  `RUN_FULL_MOST` (12,000) and `RUN_PARTS_MOST` (64) already fit 5,000 (a
  slime is six numbers in a part of 400). test_presence.py P-22 hits slot
  4,999 and refuses `RUN_SLOTS` itself. **Deploy this first**: a 0.148.0
  game against an older server loses every hit past slot 4,095.
- **No books in a party's arena** (`keeps_books()`): nothing there pays,
  and its elites are born mid-run where no map has them. The lead message
  carries `"b"`, and a game hearing `"b": 0` counts its monsters' health
  itself, as before 0.87.0. Nothing about any other area changes.
- **Deploy order: this first.** A 0.93.3 game against an older server sends
  no "en" (its welcome has none), so each game plays a run of its own in
  one room for everybody, as before; an older game against this server is
  seated in its party's arena and plays a run of its own there, seeing its
  party walk about.

## Slimes merge in a party: "mg" and "bg" (game 0.190.0)

The owner, of the marbled slimes in party runs: "lets get it all done improve
and upgrade as needed". Until 0.190.0 a party's swarm never merged - each
game moves its own copy of the crowd, and copies that merged on their own
would stop agreeing. Now the leader's copy decides every merge and says it.
- **Two more of the leader's keys** (`RUN_LEADER_KEYS`): `"mg"`, its merges,
  four whole numbers each - keeper slot, its batch, taken slot, its batch -
  at most `RUN_MERGE_MOST` (1,024) numbers, a multiple of four, both slots
  under `RUN_SLOTS`; and `"bg"`, its word on its merged slimes, whole numbers
  >= 0, at most `RUN_BIG_MOST` (2,400), read by the game (swarm.gd
  big_truths()). Anybody else's is dropped, as the line and the batches are.
- **Said in the welcome, `"rm": 1` (`RUN_MERGES`).** A game sends neither to
  a server that does not say it, because one unknown key drops the whole
  message - its hits and batches with it.
- test_presence.py P-22 (the merges and big slimes passed on, another game's
  dropped, eleven bad lists dropped) and the welcome's exact keys in P-1.
- **Deploy this first.** A 0.190.0 game against an older server hears no
  "rm" and merges nothing in a party, as before; an older game against this
  server sends none, and a 0.190.0 leader merges nothing while it is there
  (its "me" has no sixth number).

## A crowd of 128: swarm.py, and what it changed (game 0.76.0)

The owner, 22 Oct, of a 16x stress test: "i need absolute masterclass help to
get my server to accomplish this". `loadtest.py` measures a route's ceiling;
it cannot see what PLAYERS cost - a socket each, ten steps a second relayed to
everyone in the area, a leader streaming the monsters, an HTTP request about
every second besides. **`swarm.py` plays that**: bots that do what a game in
the world does, at the game's own rates (its header has the list), against a
scratch API and presence on one database, the server pinned to one core as
the live box is. DEPLOY.md, "Playing it", has how to run it and the table.

What it found at 128 bots in one area, and what was done - in the order it
mattered:

- **A crowd walking in dropped the leader, then the next, then the next.**
  Every arrival makes presence.py ask the leader for everything ("need"), and
  the game answers with what changed and then the area 60 monsters a message
  - eight messages for the Big Field. On top of its own thirty a second the
  bucket had room for about ten arrivals at once: the leader was dropped
  "too fast", the earliest arrival took the monsters and every need, and was
  dropped in turn - ten leaders in a row at 128. Any crowd arriving together
  does it: an event, everyone coming back after a restart. **A LEADER
  ANSWERING IS NOT A GAME GOING TOO FAST**: each need comes with
  `NEED_MESSAGES` (16) messages of allowance, spent only once the bucket is
  empty, for `NEED_CREDIT_SECONDS` after the last, at most `MAX_NEED_CREDIT`.
  `Player.asked_for_world()`; test_presence.py P-9c, four sabotages caught.
- **Attacks were players x players frames.** Each attack picture went to
  every other game in the area in a frame of its own: 16,000 frames a second
  at 128, 44% of presence.py and most of the socket writes under the rest
  (py-spy). **ATTACKS RIDE THE TICK**: a game that says `"xt": 1` in its hello
  (game 0.76.0) gets the attacks made since the last tick inside that tick's
  `moves` (`"x": [[maker, attacks], ...]`) - one frame a player a tick however
  hard everybody fights. A game without it is sent each as before. Nothing
  plays later than it would have: games play attacks back on the maker's
  clock two ticks behind, as they do the steps in the same frame. A game's
  own come back to it and it passes over them; with nobody else riding,
  nothing is queued. Welcome `"x"` is 2. test_presence.py P-9b, seven
  sabotages caught.
- **The tick slept a tick after each tick**, so its beat was a tick plus
  whatever the core was doing: 8.2 a second at 128, and the games playing
  steps back two ticks behind were short of them. **`tick_loop()` keeps the
  beat**: each tick a tick after the last one's moment; one that falls a
  whole beat behind starts again from now rather than firing the missed ones
  back to back (`late_ticks` counts them).
- **A browser's socket is compressed, once for every browser that hears a
  frame** (permessage-deflate is per connection; Godot's own socket does not
  ask for it). At zlib's default a 7 KB moves frame took 269 us to squeeze;
  **`DEFLATE_LEVEL` 1** takes 78 us and comes out 9% bigger. `DEFLATE` is
  passed to `serve()` in `main()`.
- **Every request parsed the whole schema.** The API opened a connection a
  request; the first statement on a new one reads all 149 tables, indexes and
  triggers - 0.8 ms, against 4 us for the query itself - and opening and
  closing was a third of the API's time. **THE CONNECTION IS KEPT** (app.py):
  each worker thread hands its connection on to its next request, handed on
  only clean - every cursor the request made closed (a half-read one would
  hold its snapshot, and the next request would read the past), any
  transaction rolled back (the write lock with it), this process's and this
  file's, a context inside a request taking its own. `ELUSION_DB_FRESH=1`
  goes back. test_dbkeep.py, eight sabotages caught; the whole suite passes
  on it.

At 128 bots in one area, one core, before and after (swarm.py, 30 s):

| | before | after |
|---|---|---|
| dropped by the server | 10-11 leaders, "too fast" | none |
| moves a second, each game | 8.2-9.4 | 10.0 |
| frames to the bots a second | 29,000-34,000 | 3,200 |
| presence.py, plain sockets | 25-32% of the core | 13% |
| presence.py, every socket compressed | 53-62% | 23% |
| the API | 24-35% | 11% |
| HTTP p99 | 23-52 ms | 6-9 ms |
| a step, socket to socket, p99 | 133-457 ms | 104 ms (the tick's own wait) |

**Deploy order: either.** A 0.76.0 game against an older server says `"xt"`
to a server that ignores it and is sent each attack as before; an older game
against this server is sent them as before too. Nothing to install.

## The books on every monster: the server watches (0.10.0)

E3_SCOPE.md, option C, STEP 1. The owner: "Moving combat onto the server ...
The first step only watches: the server checks every hit against what that
character could really do, but changes nothing in play." `combatbook.py` is the
logic, pure and clocked by its caller; `presence.py` feeds it and writes what it
finds. `test_combatbook.py` holds the books, `test_presence.py` P-8 the wiring.

- **What it reads.** Every world message from an area's leader (`book.world()`,
  including the leader's OWN hits, which a 0.10.0 game puts inside it as
  `"hits"`) and every follower's hit on its way to the leader
  (`book.hit()`). A book exists only for an area in `gamedata.AREAS`.
- **Its own count.** A monster that spawns or a scene that loads starts at the
  catalogue's `max_hp` - never the leader's word - and every hit takes from it.
  Only a monster the books joined part-way (a non-reset full: the server
  restarted, a link came back) starts from the leader's health. A new leader's
  first word is taken where it is lower, never higher; so is a returning
  leader's reset of monsters the books still hold (`EMPTY_KEEP`).
- **The bounds are the game's arithmetic** (`gamedata.combat_bounds()`, COMBAT
  BOUNDS): the biggest single hit, the damage a second into ONE monster and the
  walking speed, from the ticket's `gear` (worn and carried, filtered by
  `equip_check()`), `skills` (attack, magic, agility) and `pets`, and the
  exported `combat` block (the warrior's row carries `axe_spin_max_rate`
  since 0.11.9: the Double Axe left spinning climbs to that many swings a
  second, and the bound allows for it; since 0.12.0 the mage's carries
  `meteor_burn_share` / `meteor_burn_every`, the Meteorite crater's burn,
  added to the rate, and the tank's `dynamite_chain_bonus`, a chained stick's
  extra, on its biggest hit and rate; since 0.13.0 the tank's also carries
  `dynamite_field_share` / `dynamite_field_every`, the smoulder a blast leaves,
  added to the rate; since 0.14.0 the warrior's carries `axe_bleed_share` /
  `axe_bleed_every`, the wound every axe cut leaves, added to the axe's rate,
  and the tank's `dynamite_stick_ticks` (what a stick is worth in ring ticks,
  where it was the cooldown's worth) and `dynamite_bundle_every` /
  `dynamite_bundle_sticks` (every fifth throw is three sticks, so the bound
  takes three a throw) - with the ring, which now burns while Dynamite is
  thrown, already the base of the tank's rate); since game 0.18.0 the tank's
  throw is a roll - `dynamite_bundle_chance` / `dynamite_bundle_sticks` (one
  in ten is three) and `dynamite_barrage_chance` / `dynamite_barrage_sticks`
  (one in a hundred is five), `dynamite_bundle_every` gone - and the bound
  takes the most of them, five, a throw. A catalogue without the barrage keeps
  the bundle's three; one without either, two. Since game 0.36.0 the
  healer's row carries `fan_every` / `fan_orbs` / `fan_share` (every fifth
  orb throws two crypt-style orbs beside it, each for half a shot), so its
  rate is a shot a cooldown times `1 + fan_orbs * fan_share / fan_every` (a
  fifth more); a catalogue without them fans nothing. Since game 0.37.0 it
  also carries `double_chance` / `double_hit` (one main orb in five hits
  twice as hard - the fan never), and the bound takes every orb doubled: the
  biggest hit is `unit * double_hit` and the rate `unit * (double_hit + fan) /
  cooldown`. Update the server BEFORE players have 0.37.0, or a doubled orb is
  past the old biggest hit times SLACK and flagged `hit_too_big`. Since game
  0.38.0 the warrior's row carries `finisher_every` / `finisher_mult` (every
  third sword swing's wave hits one and a half times as hard), and the bound
  takes every wave a finisher's: `wave = wave_ratio * finisher_mult`, the
  biggest hit `unit * max(1, wave)` and the rate `unit * haste * (1 + wave) /
  swing`. A finisher's wave (1.125 sword hits) and the rate (about 7% more)
  are both inside SLACK of the old bound, so this one can go out in either
  order; a catalogue without them finishes nothing. Since game 0.39.0 the warrior's row
  also carries the crypt's orbs: `sword_fan_orbs` / `sword_fan_share` (three
  a swing at a tenth of one) and `finisher_fan_orbs` / `finisher_burst_orbs` /
  `finisher_orb_share` (twelve with every finisher, at 0.15 of its wave). The
  rate adds every orb on the one monster - `sword_fan_orbs * sword_fan_share`
  a swing, and the finisher's `(fan + burst) * share * wave / finisher_every`,
  once in three, as the healer's fan is counted - 3.1 swings' worth a swing
  where 0.38.0 had 2.125; the biggest hit is unchanged. That is past SLACK of
  the 0.37.0 bound, so deploy this before players have game 0.39.0. A
  catalogue without them throws none. Since game 0.40.0 the healer's row
  also carries the aura (`aura_cooldown`, `aura_ticks`, `aura_damage_share`,
  `aura_heal_share`, `aura_radius`, `aura_range`, `aura_reach`): its rate adds
  the burn, `unit * aura_ticks * aura_damage_share / aura_cooldown` (one orb a
  second, not hastened), and its biggest hit is the bigger of a doubled orb
  and a tick; presence.py reads the heal numbers (THE AURA'S HEALS). Since
  game 0.71.0 the mage's row carries `crit_chance` / `crit_mult` (THE
  CRITICAL SPIKE: one cast in five hits twice as hard), and the bound takes
  every cast critical: the biggest hit `unit * crit_mult` and the rate
  `unit * haste * max(casts, crit_mult) / cooldown`. The same release made the
  spike 30 once a second (it was 9 every 0.45 s) and scaled every staff and
  the Meteorite up to match, so a critical spike is far past the old bound:
  deploy this WITH the 0.71.0 game, never after. Its third cast's three
  spikes share what the cast has hit, so one monster takes one spike a cast;
  a catalogue without the crit crits nothing. Since game 0.71.1 the ice
  shards round each spike (frostring.gd) hit what they touch, the spike's
  mark too, and are spent on it: the row carries `shard_hits_each` (2 a
  monster a cast, after the spike) and `shard_share` (0.2 of a spike), and
  the rate is `unit * haste * max(casts, crit_mult * (1 + shard_hits_each *
  shard_share)) / cooldown`; the biggest hit is unchanged. That is 1.4 times
  0.71.0's rate, past SLACK on a long fight - deploy it WITH the 0.71.1 game.
  Since game 0.181.0 THE MAGE'S KIT: the row carries `laser_rings` (3) and
  `charge_full` (1 s) - circle lasers, every ring a cast's hit on one
  monster, critical as the cast may be, after a full charge on top of the
  cooldown, so `rings * crit_mult * cooldown / (cooldown + charge_full)` in
  the max with the casts; `chain_cooldown` (3 s) and `chain_first` (1.5) -
  the right-click's chain, `unit * haste * chain_first / chain_cooldown` on
  top and in the biggest hit; with the Meteorite `rain_first` (2) and
  `giant_mult` (8) - the rain and THE GIANT METEOR, every right-click a giant
  (the biggest hit is `unit * 8` with it); and `zap_share` / `zap_every` -
  a lightning meteor's charged ground, `unit * zap_share / zap_every` on top
  of the burn. A catalogue from before says nothing of any of it. Looser than
  before, so **deploy it BEFORE the 0.181.0 game**, with presence.py's new
  attack kind "chain" (a mage's chain lightning, flag 1 the rain) - an older
  server refuses the whole batch it rides in. test_combatbook.py,
  test_presence.py.
  Since game 0.182.0 THE TANK'S FIRE DOME (right-click, any weapon): the
  tank's row carries `dome_cooldown` (10 s), `dome_seconds` (3),
  `dome_edge_every` (0.5) and `dome_edge_most` (3: its edge, a ring tick at
  up to three times at full heat), `dome_burst_ticks` (6) and
  `dome_burst_most` (5: its burst), and for the Dynamite's rolls
  `dome_inferno_size` (2: the Inferno twice as long), `dome_absorb_most` (1:
  the bullets it threw back add up to its burst again) and `dome_sticks` (6).
  The bound takes every dome the worst - full heat, an Inferno with the
  Dynamite, every stick on the one monster: the biggest hit is the burst,
  `unit * 30` (60 with the Dynamite), and the rate adds the edge's ticks
  (one more than its life holds, for a frame's rounding), the burst and the
  sticks over the cooldown, hastened. A catalogue from before says nothing
  and plants none. presence.py's new attack kind "dome" (flag 1 the
  Inferno, 2 the sticks) - **deploy it BEFORE the 0.182.0 game**, or the
  whole batch a dome rides in is refused. test_combatbook.py,
  test_presence.py.
  These counts are one caster's: every player's hits on a monster are booked. Each class's formula is written out above the code;
  the game's suite (`_test_combat_bounds_match_the_game`) holds the exported
  numbers to the game's own. Every bound gets `SLACK` (1.5) while watching.
- **Hits**: one over the biggest is booked at the cap and waits
  `PENDING_SECONDS` for a fresh ticket (the game renews right after an equip)
  before it is `hit_too_big`. Past a per-monster token bucket of the rate
  (`BURST_SECONDS` of it) the rest is refused by the books and `too_fast`. One
  from further than `REACH` is `too_far` - and still booked: a pet's arrow
  flies ten seconds, and how far honest hits land is what the week measures.
- **Spawns**: `unknown_monster`, `not_on_map`, `wrong_monster`, two at one
  spot or a runtime monster nothing explains (`unaccounted_spawn`),
  `back_too_soon` (inside the area's respawn), `max_hp_differs`. A large slime's
  split is its `die` (poisonslime.gd emits `died` as it begins) and releases
  `split_count` smalls only at half health or less (`split_early` otherwise); a
  large authored in the scene may make one twin. A RESET within `RESET_GRACE` of
  the leader's game loading a scene (its first state in the area, or `sync`) is
  that scene loading and is not judged against the respawn clock - walking out
  and back in has always brought every monster back.
- **Deaths** wait `HOLD_SECONDS` for hits in the air, then: AGREED (the count
  is at most `AGREED_LEFT` of the maximum), SHORT, or NOT DUE (a flagged spawn).
  One `combat_kills` row per player who hit it, with their damage, what was
  refused and their character's slot; a death nobody hit is one row on the
  leader. A monster that grants nothing (a large slime) is no row. An area
  led by a game from before 0.10.0 (hello `"v"` under `BOOKS_VERSION`) is not
  judged at all - its player's hits never arrive - rather than called SHORT.
- **Walking**: `too_quick` over the last `SPEED_WINDOW` seconds of states (long
  enough that a few the network delivered together are not a burst), and
  `jumped` for one step the length of a teleport.
- **Written by presence.py, every `FLUSH_SECONDS`**, on a connection of its own
  (`write_books()`, in a thread) into the only two tables that process writes;
  flags counted per player, area and kind per write; both pruned after
  `BOOKS_KEPT_SECONDS` (14 days). A database without the tables drops the rows
  and says so once. `ELUSION_BOOKS=off` turns all of it off; the welcome says
  `"books"` either way, and a game only sends its world alone, or its own hits,
  to a server whose welcome says true.
- **A kill write that fails is tried again, and a death is one row (0.86.1).**
  A reviewer's point, checked in the code: `flush_kills()` and `flush_books()`
  took the queue and, on any error, printed and dropped it - a locked
  database or a full disk was every kill in that quarter second never paid.
  Now `keep_kills()` puts the batch back ahead of what came after, the newest
  `KILLS_KEPT_MOST` (5,000) kept, and the next flush tries again. A retry must
  not pay twice, so every row names its death - `death`, "area:monster:ms"
  (combatbook.py `tick()`), one per player who hit it - and
  `idx_combat_kills_death` (UNIQUE on death and user_id, WHERE death != '')
  with `INSERT OR IGNORE` takes it once. Not a queue between the two
  processes: the database already is one, and `kill_receipts` already stops
  one row paying twice. **Deploy order: either.** A database app.py has not
  migrated yet is written as before, unnamed, and says so once in the log.
  test_presence.py P-18, test_combatbook ("each row names its death").
- **THE SERVER OWNS THEIR HEALTH (game 0.87.0).** The owner, of the leader
  still being trusted with the monsters: "fix this" - the smaller of two
  sizes: the server owns every monster's health and death, the leader's game
  still moves them. Every book is `owns_health`: a hit that brings the count
  to zero is a death (`_counted()` -> `_died()`, `by_server`), judged AGREED
  the moment its hold ends, whatever the leader says; never a large slime's
  (its death is its split) and never in an area whose leader sends none of its
  own hits. Each tick `tell_health()` sends `{"t": "hp", "p": [[id, health,
  maximum]], "d": [dead ids]}` to every game in a room of two or more that
  said `"sh": 1` (`SERVER_HEALTH`; the welcome says it too): the games draw
  that count, and kill what it killed. A stir raising a monster while it
  stands ("mh") is counted now, not flagged (`rescaled()`), or the count would
  reach zero a third early. **LEAD STRIKES**: a leader's death the count did
  not back (SHORT), a monster back too soon, or one it goes on moving
  `IGNORED_DEATH_SECONDS` after the count killed it, is a strike
  (`_strike()`); `STRIKES_TO_LOSE` (3) in `STRIKE_WINDOW` (10 min) hands the
  area to the next game in line, which is asked to send the struck one
  everything, and the struck one cannot lead there for `LEAD_BAN_SECONDS` (10
  min) - a `lost_lead` flag says why. Alone, a leader keeps it. Deploy this
  before players have game 0.87.0; either order works (an old game is sent no
  `hp`). test_presence.py P-19 (the hub) and P-19b (a real socket).
- **THE BOOKS NEVER BREAK THE RELAY.** `_book_safely()` catches anything a
  book cannot read and the message goes on exactly as it would have.
- **Born in the message that hits it (game 0.21.2).** The first live week
  was 1,141 AGREED and 41 SHORT, and every SHORT was a small slime alive about
  half a second: born from a split or a respawn into a fire ring or a burning
  crater, hit before the leader's next tick gave it a number, and that hit
  sent nowhere. The game now numbers a monster on its first hit, so its
  "spawn" and the hit share one world. `world()` holds a hit on a monster it
  does not know yet and lands it as that monster's spawn is read - before a
  "die" for it later in the message. Not every spawn read first: a split's
  "die" must come before its smalls' "spawn", or they are not owed and read
  NOT DUE. `test_combatbook.py` CB-14.
- **Asking for everything.** A world about a monster the books never saw makes
  the server send the leader `{"t": "need", "id": 0}` (at most every 3 s); the
  leader's answer, addressed to game 0, reaches nobody and is read by the books.
- **killwatch.py reads the rows**: every paid kill since the books began is
  matched to a row for the same account and monster within 30 s - AGREED,
  SHORT, NOT DUE or never seen - and a tripped check is listed with its count.
  Tier WATCHED: below every review, never an alarm. **Nothing pays or refuses
  on the books yet**; step 2 makes a kill need an AGREED row, decided from what
  the first week of WATCHED says.

## Held to a walk: what others see of a step (0.157.0, off until switched on)

The owner, 14 Nov: "lets fix issues in security". Positions are the game's
word (SECURITY.md), and the books only write down a jump or a too-quick walk.
presence.py's HELD TO A WALK (its header has the rules; test_presence.py
P-27, two sabotages caught):

- **A store of distance a player**: the books' walking bound (sprint in it)
  times combatbook's SLACK a second, at most `WALK_BURST_SECONDS` of it plus
  `WALK_PAD`. `held_to_walk()` passes a step on where the game says when it
  fits; past it, only as far as the store goes, toward it. `player.x/y` is
  what is passed on - near-views, attack pictures, heals and the position
  samples read it; the books are fed the game's own word first, unchanged.
- **Free**: the first step in an area, the next after a `sync` (once in
  `SYNC_SNAP_SECONDS` - a sync is how a cheat would ask too), staff
  (`SEES_ALL_ROLES`), the party-only rooms (`INSTANCED_PLACES`), no speed
  known (books off), and a step within `TELEPORT_SNAP_REACH` of where staff
  sent them lately (`teleport_to()` reads `pending_teleports`, in a thread, at
  most every `TELEPORT_ASK_SECONDS` a player), and a step onto where one of
  the area's own teleport pads lands (`lands_on_a_pad()`: gamedata.json's
  `"arrivals"`, which the game's exporter writes from every teleporter.gd's
  `destinationpoint` - the town's pad was 90 of the 115 jumps
  `killwatch.py --moves` found in the two weeks before; re-export and copy
  gamedata.json when a pad moves). Since game 0.161.3 the Big Field's seven
  waystone landings are arrivals too (20 of the books' jumps there were
  waystone trips); P-27 checks the shipped file has them.
- **A rebuilt world lands at once.** The game sends its first state from a
  rebuilt world BEFORE its sync, so that state is held; the sync (when
  allowed) puts the player where it last said (`player.claim`) and sends that
  step, so nobody sees a walk across.
- **`ELUSION_HOLD_MOVES`**, off unless on (envfile.KNOWN). Before it goes on,
  `killwatch.py --moves --days 14` lists the books' jumps and too-quick walks
  by area (DEPLOY.md, "Holding moves to a walk"); a place where honest play
  jumps is many players in one area, and gets its own free rule.
- `hub.moves_held` and `player.held_moves` count what was held.

## The Endless's receipts (game 0.159.0)

The owner chose to close most of E-22: an Endless chest kill paid only
against the server's own count of the fight.

- **The Endless is booked** (presence.py `BOOKED_RUNS`, `keeps_books()`): each
  arena - `endless#p<party>` or `endless#u<account>` - keeps a book like a
  field's, and its lead says `"b": 1`, so the game sends its world alone and
  draws the server's count in company, as in the Field. The Healer's Run and
  the Descent stay unbooked.
- **A run's own monsters** (combatbook.py `RUN_MARK`, `AreaBook.run_brings`):
  a record carrying `"rx": 1` (BaseEnemy.net_props(), a run's elite) of an id
  the run sends (`run_brings()`, gamedata.json's Endless schedule) is
  accounted for anywhere; any other `rx` monster is from nowhere.
- **One place's deaths for one place's kills** (kill/data.py `receipt_for()`,
  `area` / `not_areas`): `/api/combat/kill` never takes an Endless death
  (kill/services.py `RUN_AREAS`), and the chest takes only the Endless's. The
  elites are the fields' own monsters, so without this one death pays twice.
- **The switch**: `ELUSION_ENDLESS_RECEIPTS` (envfile.KNOWN), off unless on,
  read each request (app.py `endless_receipts_on()`). On: no receipt is a 202
  "not yet" (minigames/services.py `RECEIPT_GAMES`, after every cheaper
  refusal), a game below build 8 (`ENDLESS_RECEIPT_BUILD`) a 409 to update.
  `CURRENT_CLIENT_BUILD` is 8.
- **killwatch.py** prints `endless receipts:` (`receipts_backing(...,
  endless=True)`), and its ordinary `receipts:` line no longer counts Endless
  deaths. DEPLOY.md, "The Endless's receipts", is switching it on.
- test_receipts R-9, test_combatbook CB-16, test_presence P-22, test_killwatch.

## The Mage's Stand together (game 0.161.0)

The owner: "the forge should be 4 player mages stand also". presence.py THE
MAGE'S STAND TOGETHER: "magestand" is in `INSTANCED_PLACES` (not
`BOOKED_RUNS`, not `SOLO_PLACES` - the Stand pays nothing), and the welcome
says `"ms": MAGE_ROOMS`. A game playing the Stand with a party says it stands
in "magestand" and is seated `magestand#p<party>` (a stranger
`magestand#u<account>`); its steps are where its mage walks the wall. The run
crosses as "en" as the Healer's Run's does (`clean_run()`): the leader's line
of sixteen ("r"), the groups it sends in and the star dropped and called
("sp"), every game's hits ("h" - a batch under 2,000 is the game's picture of
a meteor, still three whole numbers in range), and each player's own line of
seven ("me"). A game from before never says "magestand", so nothing needs a
build. test_presence P-29.

## Cut the Cloth together (game 0.161.0)

The owner: "i was thinking of making cut the cloth 4 player and if players
lines crash into each other they also die", and of who loses a life, "only
the player that crashed into it". presence.py CUT THE CLOTH TOGETHER:
"cloth" is in `INSTANCED_PLACES` (not booked, not solo - nothing there pays
per kill; each player's gold is their own run, paid at Leave), and the
welcome says `"cc": CLOTH_ROOMS`. A game cutting with a party says it stands
in "cloth" and is seated `cloth#p<party>`; its steps are where its shot
rides. The run crosses as "en" (`clean_run()`): the leader's line ("r"),
what it decides ("sp" - a round's seed, each piece cut away as row spans of
three, the slimes and saws, pickups, flares, gusts), every game's own cut
("h": `[x, key * 16 + kind, row + 1]` - a cell added, the cut lost, closed,
a pickup taken) and each player's line ("me": ready, lives, out). A game from
before never says "cloth". test_presence P-30. **Deploy this first**: a
0.161.0 game against an older server hears no "cc" and cuts alone.

## Crownfall (game 0.162.0)

The owner's brick breaker through seven monster kingdoms, played over the
screen from town like Cut the Cloth (the game's crownfall/; its CLAUDE.md,
"Crownfall"). minigames/ CROWNFALL:

- `GAMES["crownfall"]`: three runs a day (`plays`), and `progress` - how far
  the account has got, its maps cleared in order, kept in minigame_bests
  under "crownfall" (`keep_best()`, so it only grows). The listing and Go's
  answer carry it; `/api/minigames/best` keeps no progress (only a `times`
  game's time).
- **Gold a map**: `CROWNFALL_MAP_GOLD` - the Light kingdom's 25, 250 rising
  15 a map, and every fifth a boss's (`CROWNFALL_BOSS_GOLD`: 1,000, 1,200,
  1,500, 1,800, and the crown's 4,000), 17,950 in all - in the game's map
  order; a new kingdom's go on the end. **The Kingdom of Wind (game
  0.163.0)** is maps 26-50, a quarter more: each map the same place's Light
  gold times 1.25 to the nearest 5, the bosses `CROWNFALL_WIND_BOSS_GOLD`
  (1,250, 1,500, 1,900, 2,250 and the Tempest's crown 5,000), 22,475 in all.
  **The Kingdom of Water (game 0.164.0)** is maps 51-75, a quarter more
  again: each map the Light gold times 1.5625 to the nearest 5, the bosses
  `CROWNFALL_WATER_BOSS_GOLD` (1,550, 1,900, 2,350, 2,800 and the
  Leviathan's crown 6,250), 28,060 in all. **The Kingdom of Ice (game
  0.165.0)** is maps 76-100, a quarter more again: each map the Light gold
  times 1.953125 to the nearest 5, the bosses `CROWNFALL_ICE_BOSS_GOLD`
  (1,950, 2,350, 2,950, 3,500 and the Glacier Lord's crown 7,800), 35,060 in
  all - a run from the first is past the day's allowance now, which holds it.
  **The Kingdom of Earth (the same game 0.165.0)** is maps 101-125, a
  quarter more again: each map the Light gold times 2.44140625 to the nearest
  5, the bosses `CROWNFALL_EARTH_BOSS_GOLD` (2,450, 2,950, 3,700, 4,400 and
  the Mountain Lord's crown 9,750), 43,885 in all. **The Kingdom of Fire
  (the same game 0.165.0)** is maps 126-150, a quarter more again: each map
  the Light gold times 3.0517578125 to the nearest 5, the bosses
  `CROWNFALL_FIRE_BOSS_GOLD` (3,050, 3,700, 4,600, 5,500 and the Inferno's
  crown 12,200), 54,840 in all. **The Kingdom of Dark (the same game
  0.165.0)**, the last, is maps 151-175, a quarter more again: each map the
  Light gold times 3.814697265625 to the nearest 5, the bosses
  `CROWNFALL_DARK_BOSS_GOLD` (3,800, 4,600, 5,750, 6,900 and the Crowned
  Beholder's seventh crown 15,250), 68,540 in all.
  Progress runs on from Light through all seven kingdoms. Go hands the game
  `crownfall_pays()`.
- **Finish** (`finish_crownfall()`): `from` (the map it began on, from 0)
  and `cleared`. A start past the next map to clear is 400
  (`crownfall_may_start()`); the maps believed are held to
  `CROWNFALL_MIN_MAP_SECONDS` (40) each since the Go and to the maps after
  `from` (`crownfall_believed()`); gold through the day's allowance and
  `gold_delta()` ("crownfall run N: K maps from map M"); `progress` moved
  to `from + believed`. A crown taken (the last map reached) is the run's
  boss and goal (the 175th since Dark, the seventh crown; the earlier crowns are no longer
  the last). A run left past `CROWNFALL_RUN_KEPT_SECONDS` (8 h, not a Healer's
  Run's 3: a kingdom takes a strong player hours) pays nothing.
- THE HONEST LIMIT: a modified game could claim every map from its start -
  270,810 a run from the first - no faster than 40 s a map, three runs a day,
  inside the day's allowance.
- test_minigames.py MG-17 (a sabotage caught: the start guard taken out).
  test_packages.py's bare-app list names it.

## The Beholder's Table (game 0.168.0)

The owner's pinball table in three floors, played over the screen from
town (the game's pinball/; its CLAUDE.md, "The Beholder's Table"). The
owner, 17 Nov: three games a day, gold from the score. minigames/ THE
BEHOLDER'S TABLE'S GOLD; MG-18 in test_minigames.py.

- `GAMES["pinball"]`: three games a day (`plays`), and `score` - the
  account's best score, kept in minigame_bests under "pinball" (its
  `seconds` column holds points here; `keep_best()`, so it only grows).
  The listing and Go's answer carry it as `best_score`;
  `/api/minigames/best` keeps none (only a `times` game's time).
- **Go** (`{"game": "pinball", "slot": n}`) answers the run and `pays`:
  `pinball_pays()`, `{"points_per_gold": 2000, "most": 3000}` - the game
  counts the gold on screen from it.
- **POST /api/minigames/finish `{"run": id, "score": n}`** at Game Over or
  Leave (`finish_pinball()`): the score believed only as far as
  PINBALL_MOST_PER_SECOND (1,500,000) a second since the Go allows
  (`pinball_believed()`), a gold for every PINBALL_POINTS_PER_GOLD (2,000)
  points up to PINBALL_GAME_MOST (3,000) a game (`pinball_gold()`), held to
  the day's allowance, paid once as "minigame" ("pinball run N: S
  points"). A game older than PINBALL_RUN_KEPT_SECONDS (3 hours) pays
  nothing; its score is still kept. The answer: `gold`, `score` (believed),
  `best`, `new_best`, `held_back`, `status`.
- **The honest limit**: a modified game can say any score, but no more
  than 1,500,000 a second since its Go (the table's own bot, which aims
  every shot, made at most 1,141,820 a second over 60 ten-minute games), at
  most 3,000 gold a game, three games a day - and the day's allowance holds
  it first. The time holds the best score more than the gold: 3,000 gold is
  6,000,000 points, four seconds' worth.

## The Forge's receipts, and the Forge together (game 0.160.0)

The same for the Forge's fire sprites, which carried the stress test's mark
until 0.160.0 - never numbered, so no server ever saw one - and the Forge
became a party game the same day.

- **A party's Forge together** (presence.py THE FORGE TOGETHER): "forge" is in
  `INSTANCED_PLACES` and `BOOKED_RUNS`. A game that says `"fp"` in its hello
  (`Player.forge_party`, only with `"en"`) is seated in its party's Forge
  (`forge#p<party>`; the welcome says `"fr"`, `FORGE_ROOMS`), the first in
  running the heat, floods and sprites and the others following its line
  ("en", the Descent's way - `clean_run()` takes it); every player's blows
  are counted and each fills their own chest. A game from before, which runs
  its own sprites, is seated `forge#u<account>` even in a party
  (`SOLO_PLACES`) - two runs in one room would book only the leader's.
- **Stronger each flood, and for a party** (combatbook.py `RUN_RAISED_MOST` 4,
  `_raised_run()`): a run's own monster (`rx`, in `run_brings`) is counted at
  the health it was sent with, up to four times the catalogue's (the eighth
  flood's 2.2 times a party of four's 1.6 is 3.52); past that, or raised with
  no mark, `max_hp_differs`. gamedata.json's `"forge"` schedule is for a party
  of four (125 alive).
- **Its own switch**: `ELUSION_FORGE_RECEIPTS` (app.py `RECEIPT_SETTINGS`,
  `endless_receipts_on(game_id)`; minigames/services.py `RECEIPT_GAMES` maps
  each game to its first build - the Forge's 9, `FORGE_RECEIPT_BUILD`).
  `kill/services.RUN_AREAS` holds "forge", so a Forge death pays no ordinary
  kill; killwatch.py prints `forge receipts:` (`receipts_backing(game=)`).
  `CURRENT_CLIENT_BUILD` is 9.
- test_receipts R-10, test_combatbook CB-17, test_presence P-22,
  test_killwatch, test_minigames.

**A password asked from a session is throttled like login** (SECURITY_NOTES
E-25): the recovery address and deleting the account call app.py
`_current_password_refusal()` - lockouts first, a miss counted. **A new route
that takes the current password does the same.** test_recovery,
test_accountdelete AD-2.

**Backups are their owner's alone** (SECURITY_NOTES E-24): `backup_db.py`
writes each copy at 0600 from the first byte and `make_private()` closes the
folder and older copies every run. `test_deploy.py` section D.

## Levers only from near (game 0.158.0)

A lever pull ("l") was anybody's in its area, from anywhere in it. presence.py
now takes one only from a player within `LEVER_REACH` (160 px) of that lever
(`lever_out_of_reach()`), by gamedata.json's `"levers"` - name (the lever's
path in its scene, the name a pull goes by) to spot, written by the game's
exporter (`_collect_levers()`). A name that is no lever of the area is
refused; staff pull from anywhere; an area with no `"levers"` key (a catalogue
from before) keeps the old rule. The position read is `player.x/y`, what is
passed on, so with HELD TO A WALK on a game has to walk to the lever. A
refused pull is counted (`levers_refused`) and goes nowhere; the puller's own
game has already moved its own lever, nobody else's. **Move a lever, rename
one or add one: re-export and copy gamedata.json here**, or honest pulls are
refused (the game's suite checks the file against the scenes). P-28.

## Gear bonuses: a character's maximum includes what it wears

Amulets add max health (`bonus_max_hp`), max mana (`bonus_max_mana`) or a
damage percent (`bonus_damage_percent`, applied by the client). The first two
are the server's business because `max_hp` and `max_mana` are server-derived
and the status route clamps hp to them.

- `gamedata.gear_bonuses(equipment)` sums the three fields over what is worn,
  counting a piece **only in the slot it is worn in** and flooring negatives.
  `max_stats_for(class_id, level, equipment)` adds hp and mana to the curve.
- **app.py derives maxima only through `_derived_stats(row)`**, which reads the
  row's own `equipment` with `row["equipment"]` - a SELECT that forgot the
  column fails loudly rather than deriving a bare maximum. Save, status, kill,
  revive, respawn and both equip routes use it (equipment/ is handed it as
  `derived_stats`); `test_gearbonus.py` fails if `max_stats_for(` is called
  anywhere else - app.py or a package, as `gamedata.` or `catalogue.`.
- **The equip routes move the maxima in the same transaction**
  (equipment/'s `apply_worn_maxima()`) and bring hp/mana DOWN to them, never up. Taking off a
  Vitality amulet at full health leaves you at the lower full. The response
  carries `stats` so the client can see it agrees. The save route clamps the
  same way when it rewrites the maxima.
- The healing reconciler still applies: raising the ceiling does not grant the
  health in it, regeneration does, at the rate the new maximum allows.
- **It is not only amulets.** Every gear piece from jade up carries a bonus now
  (plate health, cloth mana, weapons damage, plain rings and amulets all
  three), so a full ember warrior is +150 max health on the server too.
  `test_rewards.py` holds the sums.

## Levels: the curve is derived, never read back

The curve is 1,250 x 1.22 (about four and a half hours to level 22; it was
1.27 and eight hours until game 0.118.0) and comes from gamedata.json's
`xp_base` / `xp_growth`.

- **`apply_xp()` derives the requirement from the level** (`need(level)`) and
  ignores the stored `xp_to_next`. A row still holding the table's DEFAULT 100
  would otherwise give a new character a first level twelve times too cheap.
  Skills pass their own curve with `need=`; before that argument existed, a
  skill grant crossing two levels priced the second on the character curve.
- A new character is written `xp_to_next = xp_needed_for_level(1)`, and
  `_migrate_xp_to_next_from_curve()` rewrites every row's display copy on boot
  (idempotent, skipped if gamedata.json did not load, never touches xp).
- **A boss is `slots_are_gear`, not "1,000+ health".** killwatch used health,
  and a normal dark bush mage now has 1,555; `killwatch.is_boss()` falls back
  to health only for a catalogue without the field.
- **A small slime's kill ceiling is eight per placed large** (the exporter's
  `placed_count`), plus the smalls a map places itself (game 0.94.2: the
  Field's Splitters pack is a large and two smalls). The large grants
  nothing and a kill claim for it is 400. test_pacing.py counts the placed
  smalls from the areas' spawns.
- **`placed_count` is every scene added together.** Day 2 the game gained a
  second field, the Big Field, and most ceilings rose about fivefold (one
  light sprite in the world became five). A player is only ever in one area,
  so this loosens the ceiling and never refuses an honest kill. Copy the new
  gamedata.json across whenever a scene gains enemies, or the server judges
  that scene's kills against the old, lower ceiling. A test that needs a
  breach works it out from the file: `test_killwatch.py` said "15 kills, the
  ceiling is 11" and went quiet the day the ceiling became 55.

`test_pacing.py` holds all of it, including the hours to each level.

## Kill receipts: the books decide what is paid (0.57.0)

E3_SCOPE.md, option C, STEP 2. Since 0.10.0 the books (above) judged every
death and nothing read them. With the owner's **receipts switch** on
(`RECEIPTS_KEY`, `POST /api/server/receipts`, "Kills need the server's count"
in the GM panel's Testing tab), `POST /api/combat/kill` pays a kill only
against the books' own count of it. **It ships off**: switch it on once
killwatch.py's `receipts:` line shows honest play backed (DEPLOY.md, "Kill
receipts"). `test_receipts.py` holds it; test_packages and test_killwatch the
pieces.

- **A receipt is an AGREED combat_kills row** for this account, this character
  (or `slot` -1, a row the books could not put a character to) and this
  monster, at most `RECEIPT_SECONDS` (60) old, not yet in `kill_receipts`
  (kill/data.py `receipt_for()`). SHORT and NOT DUE never pay. Each row pays
  ONE kill, the oldest first: `kill_receipts` is its used mark, a table of
  kill/'s own because combat_kills is presence.py's alone to write, and its
  primary key is what makes two requests reaching for one death take it once
  (`use_receipt()`, INSERT OR IGNORE, the first write below the line).
- **Not yet is not no.** No receipt yet is a **202** `{"pending": true,
  "retry_after_ms": 400}` and nothing else: no token, no receipt, no record.
  The game asks again for up to eight seconds (game combat.gd,
  `RECEIPT_WAIT_SECONDS`) and then says the server did not see the fight. The
  books hold a death `HOLD_SECONDS` (1.0) for late hits, and presence.py now
  writes judged deaths every `KILLS_FLUSH_SECONDS` (0.25), the flags still
  every two - so a kill is paid about 1.3 seconds after it, and the bag lands
  that much later.
- **A game too old to ask again** (below `RECEIPT_BUILD`, 7, the build this
  came with) gets a **409** "update it" instead of a 202 it would read as a
  kill paid nothing. With a receipt there it is paid like anyone. Set the
  minimum build to 7 with the switch.
- **Off reads off**: no row, or a row that cannot be read - unlike trade's,
  because off is how every kill was paid until now, and a corrupt row must not
  stop everybody being paid. Not announced; the staff log has it.
- **What it refuses is listed** (15 Nov 2026): the `receipts:` line counts
  paid kills, and a refused one is never paid, so killwatch.py's
  `refused by receipts:` line (`refused_by_area()`) lists the books' SHORT
  and NOT DUE deaths by area, with how many players. test_killwatch.py 11.
- **What it does not do yet**: hold a player's health (E-9) or run the
  monsters (step 3). A game with its presence link down earns nothing while
  the switch is on, by design - the server cannot count a fight it was not
  told about.

## Attack XP: banked at the kill, with the class specialty

Attack trains only at `/api/combat/kill`. `proficient_amount(class_id, skill,
raw)` is the one rule for `SKILL_PROFICIENCY` - the kill and `/api/skill/train`
both call it - so a warrior banks 1.5x the enemy's `attack_xp_reward`. It used to
be applied only by the train route, which never handles attack, and the client
showed the 1.5 (plus per-hit attack XP of its own) that the server never banked.

The kill answer carries `attack_xp_gained` (what was banked), `attack_level`,
`attack_xp` and `attack_xp_to_next`; the client copies those onto its bar rather
than adding up its own. `kill_reports.attack_xp` records what was paid.
`test_attackxp.py`.

## A signup is not a spray

The client has no "create account" form - it logs in and registers only after
the 401 - so every new account starts with a `no-such-user` row, which is
throttle evidence. Six signups behind one address inside `IP_WINDOW_SECONDS`
tripped `IP_MAX_USERNAMES` and locked that address out of logging in for
`IP_LOCKOUT_SECONDS`: a household, a school, a carrier's NAT - or everyone, if
this runs behind a proxy with `ELUSION_TRUSTED_PROXIES` at 0.

`register()` relabels **that name's** `no-such-user` rows from **that address**
inside the window to `signup-first-login`, which is not on
`THROTTLE_EVIDENCE_REASONS`. Relabelled, not deleted: the log keeps them. A
spray of names that never become accounts, or of wrong passwords against real
ones, still counts - `test_throttle.py`, "A SIGNUP IS NOT A SPRAY".

**The maintenance notice keeps its countdown.** `post_broadcast()` trims to
`MAX_BROADCAST_LENGTH`, so a long owner message used to push "(closing in 60s
- ...)" off the end; the message gives way now, with an ellipsis.
`test_maintenance.py`.

## The owner is the only item source

Every item in the game comes from the server rolling it (a kill, a catch, a
cook, a shop sale) - except what the owner makes for testing. Since 6 Oct 2026
that is the ONLY exception; before, any staff rank had three ways to make an
item from nothing, and each was justified by the others:

- `POST /api/staff/grant` was `require_role("mod")`. Now `require_owner`, with
  the same 404 to everybody else, so a refusal does not confirm the route.
- `PUT /api/character/inventory` wrote a mod's whole bag, "because a mod can
  already self-grant". Now only the owner's (`write_inventory()`); a mod's is
  ignored with `"ignored": ["inventory"]`, exactly as a player's is.
- `PUT /api/account/bank` the same (`write_bank()`, bank/routes.py).

The skill-ceiling exemption in the skills route moved to the owner too, for
symmetry; that route writes nothing, so it changed no behaviour.

The game follows: since 0.7.1 it has no debug keys at all (they were the
owner's from 0.6.1), so the GM panel's Give item and item catalogue are the
only things that ask for a grant - for the owner, or since 0.7.5 for a named
player (next section).
`/api/staff/powers` says it in words on both sides - the mod's notes say they
cannot create items, the owner's that they are the only one who can - and the
route itself moves to the owner's list on its own, because that list is read
from the decorators. `test_api.py` (STAFF GRANTS), `test_security.py` (E-1)
and `test_moderation.py` (M-10).

## Save history, rollback, and giving a player an item

The owner, 6 Oct: "roll back and give player item might be useful". SAVE
SNAPSHOTS AND ROLLBACK in app.py, `test_rollback.py`. All of it is
`require_owner`, a bare 404 to everyone else.

- **`save_snapshots`** holds a character as JSON: level, xp, xp_to_next, the
  purse, `equipment`, `active_pet_id`, every carried cell (bag and hotbar) and
  every skill (`_character_state()`). Not the bank or lusions (the account's,
  shared by four characters), not the area or the map, not hp/mana/stamina. A
  new table, so `CREATE TABLE IF NOT EXISTS` is its whole migration.
- **`take_snapshot(db, user_id, slot, reason)`** - no commit, the caller's
  transaction. `save`: from `write_save()`, at most every
  `SNAPSHOT_EVERY_SECONDS` (600), and that is checked first with one indexed
  read, so a save inside the window costs nothing more. `before-give` and
  `before-rollback`: every time. **Never when nothing changed** - the newest
  row's `fingerprint` (sha1 of the JSON) matches, and its id is returned
  instead - so a character standing in town does not push the history out.
  The newest `SNAPSHOTS_KEPT` (20) per character, pruned on write. A
  character's go with it on `POST /api/character/delete`: a snapshot names a
  slot, and the next character in that slot is somebody else.
- **`GET /api/staff/snapshots?username=&slot=`** lists them (never the JSON),
  with every character on the account and the chosen one as it is now. No
  slot is the character they are playing (`_playing_slot()`). Not logged: it
  is a read.
- **`POST /api/staff/rollback {username, snapshot_id}`** - the id must be a
  snapshot OF that account, so a stale window cannot roll the wrong player
  back. 409 for a character in an open trade (the delete route's rule) or a
  slot that holds another class now. It snapshots first and answers the id
  (`undo_snapshot`), replaces `carry_items` and `skills` for the slot, moves the
  purse by the difference through `gold_delta()` under `staff_rollback`, puts
  back level, xp, gear and the pet - the pet only if still held
  (`_owns_item()`, after the bag is restored) - re-derives the maxima, brings
  the pools DOWN to them (never up: a rollback is not a heal), clears
  `resync_trade`, and **deletes every session of the account**, like a kick.
  The game sees the 401 on its next poll and reloads everything at sign-in;
  nothing short of that replaces the game's copy of level, gold and gear. The
  owner rolling back their own character is signed out the same way.
- **`POST /api/staff/grant` takes `username`** (staff_grant, TO SOMEBODY ELSE).
  Your own name, any case, is your own grant as before (and needs `slot`).
  Another name goes to ownertools/'s `give_to_player()`: the character they are PLAYING,
  never a slot from the request; a `before-give` snapshot; the item; the flag;
  a `give` line about them; 409 naming them when the bag is full, with the
  snapshot rolled back too. Offline is fine - their last save's character -
  and the answer's `online` says which.
- **The gift rides the trade's resync flag.** `saves.resync_trade` holds
  `GIFT_MARK` ("gift:") and a JSON list of `{by, item_id, quantity}`, the newest
  `GIFTS_KEPT` (5). `_take_resync()` hands the bag over exactly as for a trade,
  with `gifts` instead of `trade`, on whichever poll gets there first; the game
  says "boss gave you 2 × Large Health Potion." A game from before reads
  `trade: null` and says its old "Your backpack was updated by the server".
  **A waiting trade result is never overwritten** by a gift: the bag delivered
  is read at delivery, so it holds the gift anyway.
- **`POST /api/staff/level` takes `username` too** (0.21.0; the owner,
  testing with first-time players: "i also need the ability to set a players
  level so they can try out the game"). Another name is the character they are
  PLAYING (`_playing_slot()`, as a give), a `before-level` snapshot first, the
  level set the way the owner's own is (XP from zero, the maxima, full pools,
  a level-up grant), a `player_level` line about them, and **their sessions
  ended**, as a rollback ends them - their game holds its own copy of the
  level. Offline is fine (`sessions_ended` 0). No name, or your own, is your
  own `slot` as before. A co-owner may name anyone but the owner.
- **`give`, `rollback` and `player_level` are in the "moderation" group** of the log, unlike
  `grant`: they are done to a player, and "has this player been rolled back
  before" is what a mod reading their record asks.
- **No second copies (game 0.157.0; the owner, 14 Nov: "lets fix issues in
  security").** A rollback returned an item the character had since traded,
  banked or handed to another character, which then existed twice. Now
  `_character_state()` keeps `elsewhere` - the account's count of each item
  the character holds, held anywhere else (other characters' bags and worn
  gear, the bank: `_held_elsewhere()`) - left out of the fingerprint, so it
  makes no new snapshots. The rollback counts again, adds what the account
  gave away in finished trades since (ownertools/data.py `traded_out()`),
  and holds back the smaller of what was lost and what went
  (services.py `held_back()`), from the carried cells, the last first, then
  from what is worn (`without_held()`). Used up, sold or thrown away comes
  back, as it always did. Counted by id like the trade holds, so a stack can
  come back short, never long. The answer has `held_back`,
  `held_back_words` and `knew_where` (false for a snapshot from before, which
  puts back all it held); the log line says either. test_rollback.py RB-11,
  two sabotages caught.
- **The honest limit left** (SECURITY.md): a sold item comes back with the
  purse put back - but gold banked or traded since stays where it went. And
  every burn counts as given on the Kingdom board, a rollback's included.

## The gifts ledger: what the owner has given away

The owner, 10 Oct, after giving the first other player 10,990 Piles of Gold
(274,750,000 gold) and deciding to keep it: "do not roll back but make a
ledger for anthing i give to players so its accounted for if i ever ask how
much did i inflate my server". THE GIFTS LEDGER in app.py, `test_gifts.py`.

- **`owner_gifts`, one row a gift**, written in the gift's own transaction:
  a give to a player (ownertools/'s `give_to_player()`, source `give`), a grant to the
  owner himself (`staff_grant`, `grant`), and the owner's own gold
  (`staff_gold`, purse or bank - bank is `slot` NULL - and gold taken back is
  a negative row). A refused gift (full bag, gold below zero, not the owner)
  writes nothing, because it rolls back with the rest.
- **What it was worth is kept, not looked up later** (`gift_worth()`): kind
  `gold` for coins and piles at what using them pays, `lusions` for a pile of
  lusions, `item` for anything else with the catalogue's `value` and
  `sells_for`, what the general store (`GIFT_SHOP_ID`) would pay. A price
  changed next week does not rewrite what was given today.
- **`money_item_worth()` is the one answer** to "what does this pile cash
  into", for the cash route and the ledger both. The cash route used to work
  it out itself; two copies would drift.
- **A record, not money.** The gold supply is still `gold_ledger`'s; a pile
  given and still in a bag is in the gifts ledger and not yet in any purse.
  So the report sets the gifts beside the gold in purses and banks now, and
  the share can pass 100%.
- **The past is read back from the logs, once** (`_backfill_owner_gifts()`):
  every `give` and `grant` line in `staff_actions` (`_GIFT_LINE` reads "N x
  item into ..."; a line it cannot read is passed over and counted in the
  boot log, never guessed at) and every `staff_gold` row of `gold_ledger`,
  marked source `log`. The marker is `server_settings` `owner_gifts_since`,
  the time of the first gift the logs remember. **It is at the end of
  app.py, not in `init_db()`**: it needs `gold_item_value()`, which is defined
  below `init_db()`'s call (see "init_db() runs at import time"). It runs
  under `BEGIN IMMEDIATE`, so two workers starting together read it once.
- **`GET /api/staff/gifts?username=&recent=`** (ownertools/'s `gift_report()`, owner only,
  the same bare 404 to everybody else): totals, `to_players` and
  `to_yourself` apart, `by_player`, `by_item`, the newest, the economy now
  (`gold_now`, `lusions_now`, `gold_ever_made`), `share_of_gold_now` and
  `ledger_since`. A grant or give answers its own `worth` as well, so the
  game can say "999 x Pile of Gold, 24,975,000 gold" at the moment it is
  given.
- **`giftwatch.py`** prints the same report from the database on the
  server, read only (`mode=ro`), `--player NAME` for one account. It loads
  ownertools/data.py's `gift_report()` from its file and prints what that
  answers (19 Oct; that file imports nothing, so no Flask and no app.py
  start-up). **Keep ownertools/data.py free of imports** for that reason;
  GL-8 checks giftwatch's report is the route's.

## The kill record

The owner, 7 Oct: "lets make a button in game that records all players kills
with icons of the enemies". THE KILL RECORD in app.py, `test_killrecord.py`.

- **`kill_tally`**: one row per character per monster - kills, first and
  last - counted by kill/'s `record_kill()` in the paid kill's own transaction, so a
  refused kill (unknown monster, one that grants nothing, the rate limit or
  the ceiling) counts nowhere. Kept for good; `kill_reports` is the log and is
  pruned after `KILL_LOG_RETENTION_SECONDS`.
- **It has a birthday**, the trap in "A counter added by migration starts at
  zero" above. `_migrate_seed_kill_tally()` runs once - `kill_tally_since` in
  `server_settings` is both the date and the proof it ran - and counts what
  `kill_reports` still holds, skipping a slot's rows from before its newest
  `character_deletions` row (a deleted character's kills are not the next
  one's). Both routes send `since`, and the game says "counted since".
- **`GET /api/kills?slot=`**: the character's rows, most first, with a total
  and how many kinds. **`GET /api/kills/everyone`**: per monster, every
  account's kills added up, how many players, the top account (its slots
  summed; a tie goes to the earlier `first_at`) and the caller's own total -
  one window-function query over the table. Usernames, as the Kingdom board
  shows them.
- **`KILL_TALLY_SINCE_KEY` is defined above `init_db()`**, not with the
  routes: the seed runs at import ("init_db() runs at import time").
- Deleting a character deletes its record with its other rows.

## The stirring lands (game 0.46.0)

The owner, 15 Oct: "lets build it in my game if you think it will elavate
it" - a world that changes on its own. The world/ package (moved out of
app.py's THE STIRRING LANDS on 18 Oct), `test_world.py`. The names below are
the ones app.py still calls them by - `world_stir_for()`,
`current_world_tick()`, `world_public()`, `pick_land()`, `world_next_stir()`
- which are what world/'s register() hands back. Every few hours one of the
seven lands (Element.Type 1-7:
dark, light, ice, wind, earth, fire, water; 8 and 9 are not lands) stirs.

- **Who decides what.** The server picks the land and pays what it pays at
  the kill: `world_stir_for()` gives the kill route a bag scale and an XP
  scale, passed to `gamedata.roll_kill_rewards()`. The game is told the land
  and the numbers it applies itself on the broadcast poll (`"world"`): the
  hit and the resistance in `Player.damage_taken()`, the monsters' health
  and speed in `BaseEnemy`, which also glow in the land's colour. Players'
  own damage never changes.
- **Felt, not just counted.** The owner's first try: "i did not notice dps
  change on enemies or anything" - +25% on one land's hits in seven was too
  quiet. So health (+50%) and speed (+15%) were added, both shipped on.
- **The books know about health.** A monster born while its land stirs is
  sent to presence.py with more health than the catalogue's (`"mh"`), which
  would read as `max_hp_differs`. `presence.stirred_lands()` reads the lands
  stirring now or within `STIR_GRACE_SECONDS` (an hour) every
  `STIR_READ_SECONDS`, and `AreaBook._stirred_max()` takes such a monster's
  word - more than the catalogue's, at most `STIRRED_MAX_TIMES` it - and
  counts it at that. Less than the catalogue's is flagged as ever: that is
  the way a cheat would go. The game never lowers a stirred monster's health
  when the stir ends, for the same reason.
- **Ticks, not timers.** `world_ticks`, one row per stir, numbered from 1.
  Whoever asks first after one ends - the poll, a kill, the owner's view -
  writes the next (`current_world_tick()`), with `INSERT OR IGNORE` on the
  tick, so of two askers exactly one writes it and only that one announces it
  (broadcast kind `world`). The next begins where the last ended; after a gap
  longer than a whole stir it begins now.
- **Which land**: the least hunted in the last 24 hours (`kill_reports`),
  never the one that just stirred; ties by `random.Random` seeded with the
  tick, so the same tick picks the same land whoever asks. Not SystemRandom
  on purpose: nothing a player gains from predicting it is hidden - the land
  is announced to everyone.
- **The settings** are `WORLD_KEY` in `server_settings`: `on`, `hours` and
  six effects, each a switch and an amount (`WORLD_DEFAULTS`,
  `WORLD_LIMITS`). No row reads the defaults (on; 3 hours; hits +25%, health
  +50%, speed +15%, loot 1.5x, resistance 1.5x on; XP +25% off); an
  unreadable row reads OFF; a stored value out of range is held to it.
  `hours` applies from the next stir, not the one running.
- **The owner's routes**, all `require_owner` (404 to everyone else), the two
  writes also `require_fresh_password`: `GET /api/server/world` (settings,
  the stir now, the last eight, each land's hunting); `POST
  /api/server/world` (any of the settings; an unknown key or a bad value is
  400, nothing half-saved; off says "The lands grow still.", back on says the
  stir again); `POST /api/server/world/stir` `{"element": 1-7}` (409 while
  off; ends the stir running now and starts a whole one, `chosen_by` the
  owner). Both writes are logged as `world`.
- **Failing safe is the design.** The poll is also the heartbeat, so
  `world_public()` and `world_stir_for()` catch everything and answer "no
  land" - the game as it was. The game in turn drops a stir 60 seconds past
  its `ends_at`, so a server that cannot be heard never makes it harder.
- **Tests that count broadcasts switch the lands off first**
  (`test_broadcast.py`, `test_maintenance.py`): the first poll writes stir 1
  and announces it, one message more than the suite expects.

## The Swell (game 0.97.1)

The owner, 30 Oct: "lets make the tests into a real feature that changes
with the land we can customize it more in hud". While a land stirs, each of
its monsters in the Big Field stands `swell` times over - real monsters the
game that runs the area builds (the game's CLAUDE.md, "The Swell"), shared
and paying like any other. What the server does:

- **Settings** (world/services.py): `swell_on` (shipped on) and
  `swell_size` (2 to `SWELL_MOST` 4, whole), in `WORLD_SWITCHES` and
  `WORLD_LIMITS`. `swell_of(settings)` is the size, or 1 when off.
  `public()` sends `"swell"` in the poll's world; `stir_text()` adds "In the
  Big Field its monsters swell 2x." to the announcement.
- **The kill ceiling counts them** (kill/routes.py): `standing = placed +
  swell_spots_for(enemy) * (size - 1)` (gamedata.py counts the monster's
  spots in the Big Field) while its land stirs - or stirred within
  `SWELL_GRACE_SECONDS` (3600, world/data.py `stirred_lately()`), for the
  ones still standing after it ended. `world_swell_for(db, enemy_id)`
  (world/routes.py, through app.py's `swell_for`) answers 1 on any error.
- **The books accept them** (combatbook.py `_judge_swell`): an origin
  `"<authored>#swell<n>"` in the Big Field is a spawn the books expected when
  the spot exists, the monster is the spot's, its land is stirring, n is
  under the size and no other stands there; anything else is
  `unaccounted_spawn`. Its death never touches the authored spot's respawn
  clock. presence.py reads the size from the `server_settings` row
  (`swell_from()`, `swell_size()`, without importing the API's packages)
  with the stirring lands, every flush, and gives it to each book - one
  made after the last read too.
- **killwatch.py** allows the swollen ceiling (`SWELL_MOST`) inside each
  land's stir spans plus the grace (`_stir_spans()`), and the plain one
  outside them.
- **Deploy the server first**: an older server refuses the World tab's Save
  (an unknown key is 400) and flags the swell's spawns.

Tests: `test_world.py` W-1 (the settings), W-3 (the text and the poll), W-9
(presence's reading, `world_swell_for`, the ceiling held at the swollen
count, 1 after the grace); `test_combatbook.py` CB-15; `test_killwatch.py`
section 9; `test_presence.py` (a new book is told the size).

## Player stats, and the first feature package (game 0.47.0)

The owner, after "they log in noone is here it is pretty discouraging": "build
this and add it in my gm menu as a button somewhere" - who signs up, who comes
back, where players stop, what gets played. `GET /api/server/stats`, owner
only, `test_stats.py`.

- **Built the BE105 way, in its own folder** - the first feature not in
  app.py: `playerstats/routes.py` (the route, its query, its refusals),
  `services.py` (the arithmetic: pure functions of plain rows and a clock),
  `data.py` (the SQL, reads only). app.py hands it the app, `require_auth`,
  `require_owner`, `get_db` and the owner's names through `register()`,
  above ENTRY POINT; **the package never imports app.py**, so each layer is
  tested on its own. The next feature built outside app.py follows the same
  shape. **And it is run that way** (`test_packages.py`, game 0.50.0): all
  three packages registered on a bare Flask app - stand-in login checks and a
  throwaway database, app.py never loaded - answer as on the real server, and
  two bare apps from the same code keep to their own database, announcer and
  staff log. A new package goes in `bare_app()`; the list of packages is
  found, not kept (16 Oct): `codemap.feature_packages()` - a folder app.py
  imports, with a routes.py - and `test_packages.py` fails for one it does
  not run. `test_deploy.py` copies every package it finds the same way, and
  `codemap.py` lists them under their own heading.
- **And the areas already in app.py are moving out** (16 Oct,
  ARCHITECTURE.md - the road, the contract, the checklist and the order):
  `killrecord/` and `friends/` first, then `gathering/` (18 Oct: fishing and
  cooking, handed the grants they pay with), `loot/` (18 Oct: the bag's
  two routes and its SQL; a new bag is still made in the kill's commit) and
  `guilds/` (18 Oct: all ten routes, staff's two included, and every write to
  the four guild tables; `guild_membership()` and `guild_tag()` stay callable
  in app.py for chat, the poll and the boards) and `parties/` (18 Oct: the
  seven routes, voice's included; the TURN key and the call to Cloudflare stay
  in app.py and are handed in) and `chat/` (18 Oct: send, read, pictures,
  delete and the ignore list; broadcasts, reports, mutes and the picture
  fetch stay in app.py) and `trade/` and `kingdom/` (18 Oct: the seven trade
  routes and every write to the three trade tables, then the Kingdom Tax
  board and its cache; the backpack grants, `gold_delta()`, the playing-slot
  rule and the resync flag stay in app.py and are handed in, and kingdom/
  hands back `cache_clear()`, which app.py keeps as `_kingdom_cache_clear()`)
  and `world/` (18 Oct: the stirring lands - the owner's three routes, the
  settings and the stir itself; register() hands back what the kill route,
  the poll, the events and the insights ask, and is handed the events and
  insights as lookups, since they are registered after it). And `moderation/`
  (18 Oct: the sanctions, the reports and the mutes - ten routes; it hands
  back the two open-report counts the poll shows staff). And `staffdesk/` (18
  Oct: the staff list, the moderation log, notes and one account's page; it
  hands back the two query builders whose plans test_moderation checks). And
  `equipment/` and `consuming/` (18 Oct: equip, unequip, consume - the first
  of the carry, ARCHITECTURE's step 10; the backpack grants, `_derived_stats()`
  and the skills stay in app.py and are handed in). And `death/` (18 Oct:
  revive and respawn; the three ledgers, the account row, `_derived_stats()`
  and the grant ids the healing reconciler reads stay in app.py). And `bank/` (18 Oct:
  the account, the bank's seven routes and the bank's packing; the grid
  helpers it shares with the backpack, the ledgers and the account row stay in
  app.py, and it hands back `account_of()`, kept as `account_payload()`).
  And `carry/` and `skills/` (18 Oct: the backpack's four routes and the
  skills' two, and **the grants every other area pays with** - the item
  grants, whether an account holds an item, the XP grant, and the grid steps
  the bank and the shop's sale share. Both are registered ahead of the bank,
  before anything they are handed to, and hand everything back; app.py keeps
  each under its old name - `_add_to_backpack()`, `_take_from_backpack()`,
  `_grant_skill_xp()`, `inventory_payload()`, `_grid_move()` and the rest).
  **A package registered early is handed what is defined later as a lookup**
  (`lambda: LUSIONS_ITEM_ID`, `lambda user_id: account_payload(user_id)`):
  the name does not exist yet when register() runs. And `saves/` (18 Oct:
  GET and PUT /api/save, GET /api/character and deleting a character;
  registered late, after everything it is handed, so nothing is a lookup).
  And `status/` (18 Oct: GET and PUT /api/player/status and the healing
  check; **the healing tunables stay in app.py and are handed in as
  lookups** - `HEAL_CLAMP_ENFORCED` is a switch that has been flipped twice for
  reasons written beside it, so the one place it is flipped must stay the one
  place it is read). And `shop/` (18 Oct: buying, selling and the shelf; it
  writes no table of its own - the carry's grant and cells, the ledger and
  trade's hold are handed in). And `players/` (18 Oct: who is online, who is
  nearby, and the presence ticket - the one table it writes; which character
  an account is playing, the online window and how a person is shown stay in
  app.py, and the presence socket's settings are still read there, with
  every other setting, and handed in).
  And `switches/` (18 Oct: `/api/status`, the owner's five switches and the
  owner's announcement - eight routes. **What a switch reads as stays in
  app.py**, keys and readers and the way each fails, because the gates that
  ask run on every request; they are handed in. The co-owner names are
  handed as a lookup, since test_coowner empties them. **The broadcast poll
  stays in app.py**: it is the heartbeat and gathers every area's news, like
  `/api/staff/powers`.) And `kill/` (18 Oct: `/api/combat/kill` with its
  token bucket, its spawn ceiling and **the kill's two records**,
  `record_kill()` - kill_reports and kill_tally - in the kill's own
  transaction. gamedata is handed whole as `catalogue`, so a suite that
  seeds `gamedata._rng` or holds `roll_kill_rewards` is heard. killwatch.py
  keeps its own copy of the window and respawn floor; test_killwatch holds it
  to kill/services.py's.) And `ownertools/` (19 Oct: gold, level, skill,
  grant, the gifts report, save history, rollback, teleport and its ack;
  registered late, after trade; what the save route, the poll and the boot
  backfill share - snapshots, the gift marker, the gifts ledger's writers, the
  teleport queue - stays in app.py). And `accountsettings/` (19 Oct: GET and
  POST /api/account/email, its /verify, PUT /api/account/name-colour;
  everything it uses is handed in as a lookup, because test_accounts replaces
  `send_mail_async` and `mail_can_send` on app.py and the codes are shared
  with recovery and the staff login). And `auth/` (19 Oct: the ten
  /api/auth routes - ARCHITECTURE's step 12. **The gate every request passes
  stays in app.py**: the decorators, the session lookup, the token lifecycle,
  the throttles, bans, the install binding, the staff-code switch, the mail.
  `send_mail_async`, `ip_window`, `lockout_seconds` and `bad_request` are
  lookups; STAFF_LOGIN_CODE_* and TRUSTED_DEVICE* are set in auth/services.py
  and named again in app.py.) **Mail the suites stand in for is handed as a
  lookup**, and test_accounts A-6 replaces only send_mail_async to prove it
  is reached - a route handed the real one once still lands in SENT, through
  the real one's own lookup of send_mail.
  **One writer for a refill's note** (19 Oct): status/ hands back
  `note_refill()` - every row consume_grants gets from the API (a potion, a
  revive, a respawn, a level-up) goes through it, and app.py hands it to
  consuming/, death/, kill/ and ownertools/ as `_note_refill`. presence.py's
  spell-heal rows are written in its own process, the same six columns.
  **Something noticed along the way that needs upgrading goes in
  UPGRADES.md** (the owner asked to be kept told): checked first, then where
  it is, why it matters, how big the fix is.
  **trade/ is handed gamedata whole, as `catalogue`**, so a rule checked by
  searching for `gamedata.` reads `catalogue.` too (test_quality Q-7).
  **A name a suite replaces on app.py**
  (`_turn_fetch`, `gold_item_value`) **is handed in as a lambda that looks it
  up**, or the suite's stand-in is never asked.
  **`routes.lock`, held by
  `test_routes.py`,** is the promise that a move changes nothing outside:
  every route's method, path, endpoint name, login, rank, password-again,
  write lock and docstring, and a 401 without a token from every route that
  needs one. A change meant is written with `python test_routes.py --write`.
- **Nothing new is recorded.** Every number comes from rows kept for other
  reasons: `users.created_at`; "seen" is the latest of `saves.updated_at`,
  `account_ips.last_seen`, `sessions.last_seen_at` and `kill_tally.last_at`;
  levels and areas from `saves`; kills from `kill_tally` (ever) and
  `kill_reports` (two weeks); logins from `login_attempts` (two weeks). So
  "played on this day" and the monster counts reach back 14 days at most.
- **Players only.** Staff (mod, dev) by role and the owner and co-owners by
  name are left out, and the count of them is said - the owner testing all
  day would be half of a small game's numbers.
- **No names in it.** The report is counts, areas, monsters and classes; no
  username, address or character name, so it can be shown or shared.
- **Days are the owner's**: the game sends `offset` (minutes east of UTC,
  held to +/-14 h) and a day starts at the owner's midnight. `days` (1-365,
  default 30) is how far back a new player signed up.
- **"Came back" is a floor**, read from the last time an account was seen:
  seen 24 h or more after signing up, out of those who signed up over a day
  ago. Read only, so it takes no write lock and asks for no password again.

## The world's events, the second feature package (game 0.48.0)

The owner: "Treat events (double XP, double loot, forced stir, etc.) as their
own feature area with a clean public contract, not just 'some extra flags in
config.'" `events/` beside app.py, the playerstats/ shape: `routes.py` (the
edge, and `EventsAPI`, the one object app.py keeps), `services.py` (the rules,
pure functions of rows and a clock), `data.py` (the `world_events` table and
its SQL). `test_events.py`.

- **The contract.** `GET /api/world/events/active` (any login): `{"events":
  [...on now], "next": [...the nearest five within a week], "now"}`, each
  event `{id, name, kind, description, starts_at, ends_at, land,
  multipliers}`. The same body rides the broadcast poll as `"events"`, so the
  game needs no second request; the route is there for anything else.
- **The owner's three.** `GET /api/world/events/schedule` (everything from
  the last 30 days on, with `state` coming/on/over/cancelled, who set it, and
  the `limits`); `POST /api/world/events` `{kind, starts_at, hours, amount |
  land, name?}` (201, or a 400 that says why, or 409 with 20 waiting);
  `POST /api/world/events/cancel` `{id}` (404 if it is over or gone). All
  require_owner; the two writes ask for the password again and are logged as
  `event`. No build is needed to run an event.
- **Kinds.** `xp` and `loot` take `amount` 1.25-3 and `land` 0 (every
  monster), -1 (whichever land is stirring at the kill) or 1-7. `stir` takes
  a land 1-7. 1-72 hours, at most a year ahead (366 days since game 0.52.0,
  60 before); a start up to 5 minutes in the past is "now" (two clocks). A
  name is optional - "Double XP", "1.5x Loot", "The Fire Lands Stir" - and
  cleaned like chat.
- **Two of a kind take the bigger, never the product.** Events multiply with
  the stirring lands' own XP and loot (`world_stir_for()`): a stir is the
  world, an event is an event.
- **A stir event wins the rhythm.** `current_world_tick()` asks
  `forced_stir()`: while one is on, the stir running ends and tick+1 begins
  with its land, `chosen_by` "event #id", until the event's end. Called off,
  that stir ends at once and the rhythm starts again from there. With the
  stirring lands switched off nothing stirs, event or not - off is off.
- **Told once.** Scheduling a future event posts "Coming up: ..."; the first
  poll after one begins posts "... has begun" (`announced`, set once in
  SQL); calling one off says so. Broadcast kind `event`.
- **Failing safe, again.** Every `EventsAPI` answer catches everything: a
  table that cannot be read or a rule that throws is "no event", and the
  kill is still paid. `world_events` is None until registration, and the
  three places that ask carry on without it.

## Guardrails, the dry run and the event report (game 0.49.0)

The owner's two asks on top of events: "dashboards that show, for each event:
XP/hour and gold/hour before/during/after; player count online vs time; which
events actually move the needle on 'empty world'", and "guardrails on your
event DSL: don't allow 3x XP + 3x loot + 3x gold all at once in the same
area; or a dry-run page". All in `events/`, still three layers.

- **The ceilings** (`services.MOST_XP` 3, `MOST_LOOT` 3, `MOST_TOGETHER` 6 -
  XP times loot for one monster). The unit is a land's monsters, not an area:
  monsters are paid by kind, and a land's live in many areas. There is no
  gold kind: gold comes out of loot bags, so loot is the gold.
- **When an event is set** (`guard()`): for each land, the most its monsters
  could be paid at any moment the event is on - this event, every event over
  it (`data.overlapping()`), and the stirring land's own XP and loot as the
  World tab has them (worst case: any land may be the one stirring; a "the
  stirring land's" event covers every land while the lands are on). Past a
  ceiling, POST /api/world/events is a 409 that says whose monsters, with
  what, and the ceilings. Double XP and Double Loot together (2 x 2 x the
  stir's 1.5 = 6) is allowed; 3x XP with 2x loot is not; 3x loot alone is
  not while the stirring land's own loot is 1.5x (4.5x).
- **When a kill is paid** (`ceiling()`, called in `world_stir_for()`): the
  whole scale held to the same ceilings, loot giving way first - the World
  tab can be raised after an event was set.
- **Warnings, not refusals**: a stir event while the lands are off, a "the
  stirring land's" event while they are off, two stir events at once, and
  (game 0.50.1) two XP or two loot events at once that could meet on one
  monster (`_share_monsters()`: unless they name two different lands) - "a
  kill gets the bigger, never both, and the game shows only that one", after
  the owner set Double XP twice in a minute and every player saw it twice.
  On the 201 as `warnings`, and in the dry run.
- **The dry run**, POST /api/world/events/preview (owner, reads only, no
  password again): the same payload as scheduling plus `players` (1-500, 20
  if not sent). Answers `allowed`, `why`, `warnings`, `worst` (each land),
  `with` (the events over it), `limits`, `peak_online` (the most players at
  once in two weeks) and `forecast`: from the last 14 days, what each
  account's kills paid in each hour it played (a player-hour) and the gold it
  earned (`loot` and `shop_sell` in gold_ledger) - the 25th to 75th
  percentile, times players times hours, without the event and with it (an
  event on one land scales only that land's share of the kills). Hours an XP
  or loot event was on are left out. Under 10 player-hours, `enough` is
  false. Everyone's play, staff too: a rate of play, not a count of players.
- **Who is online** (`online_samples`, owned by the package): the poll
  (`read_broadcasts()`) asks `EventsAPI.sample()`, which counts at most once
  a minute per process - everyone with a session seen in ONLINE_WINDOW, and
  players (the player rank, the owner and co-owners left out) - into a row
  per five minutes that keeps the most it was told. No row is nobody: an open
  game polls. Kept 120 days. The first row ever is when counting began.
- **The event report**, GET /api/world/events/report (owner): each event that
  began in the last 30 days, with three windows of its length - before, its
  own (to the end, or when called off, or now), after - and in each the
  kills, XP and gold per hour, who played and who signed up (players only),
  and online (average players, the most at once, average everyone). A window
  before the counting began has `online` null; one older than the kill log
  (14 days) has XP null, not 0. `lift` is players online during less before;
  `verdict` says it in a sentence; `kinds` averages the lift of each kind's
  finished events - "which events move the needle". `online` is the last 7
  days of rows for the chart.

## The land insights, and the world's pick weighing new players (game 0.50.0)

From a "Behavior Insights" idea the owner brought: for each land, recent
players and kills, time since its last event, whether it is overfarmed,
ignored or healthy; a next stir with a reason, weighing new players against
veterans and when lands are busy; the GM panel to show it and accept or
override. Built as `insights/` beside app.py (routes, services, data), not as
a second service: one server, one login, one deploy. `test_insights.py`.

- **GET /api/server/insights** (owner, reads only): one row per land - kills
  in the last day and week (everyone's), players in the week (the player
  rank, the owner and co-owners left out), new players there now (under
  level 10 at the kill, a kill in the last 2 hours), when it last stirred,
  when an event last covered it (every monster's, its own, a stir of it),
  its share of the week's kills and its status - "ignored" (none), "quiet"
  (under half an even share), "busy" (twice or more: overfarmed), else
  "healthy" - and its busiest hour of the day (UTC, from 14 days of kills).
  Plus `next` (below), `hours` (players online by UTC hour over 14 days,
  from online_samples, and how many days that is), `total_week` and `few`
  (under 30 kills in the week: a rough read).
- **The world's own pick changed** (`pick_land()` -> `pick_land_why()` ->
  `InsightsAPI.choose()` -> `services.choose()`): still the least hunted in
  the last day and never the land that just stirred, but now of the lands
  where no new player is learning - a stir makes a land's monsters hit
  harder and take more killing, which is for players ready for it. If every
  land has a new player, the least hunted of all. A tie is still the tick's
  seeded Random. If the insights fail, it is the old rule, logged.
- **The next stir and why** (`world_next_stir()`): what the world would pick
  now for when the stir on now ends - or a stir event's land, if one is on
  then - with a reason in words ("Wind: the least hunted in the last day (2
  kills) without new players in it - passing over Ice (1 new player), where
  they are learning."). On GET /api/server/world as `next` (the World tab
  offers it for "Stir it now" - accepting; picking another land overrides)
  and in the insights. None while the lands are off.
- **No model, on purpose.** A few dozen hand stirs a month is nothing to
  learn from; a rule with its reason said is the right tool at this size.
  Hand stirs are already recorded with who chose them (world_ticks
  `chosen_by`, the staff log), if that ever changes.

## Decided, not built: staff commands

**Put the required rank on the command definition, not in the handler.** A
registry of (name, minimum rank, function) gives one place to audit who can do
what, lets help list only what the caller can use, and means adding a command
cannot silently forget the gate. Handlers that each guard themselves are how one
ends up ungated.

**Sort commands by reversibility, not by seniority.** The question is not
whether the person is trusted - the rank already answered that. It is whether
the command can create value from nothing or remove a person. `/who`,
`/inspect`, `/teleport` observe or move and delegate fine. `/give`, `/setlevel`,
`/ban` mint items, XP or absences.

**Item spawning is gated on the SERVER, not on a rank.** The danger is the live
economy, not the person. `/give` should not exist on the production build even
for the owner - an environment flag for a test server, the same trick as
`ELUSION_OWNER`. A rank you hold is a rank you can use at 2am.

*Half of this is built (6 Oct 2026):* no rank below the owner can create an
item - see "The owner is the only item source". The environment flag that
would take it from the owner on production is not; the owner tests on the live
server, and chose to keep the tool there.

**Staff-created danger a player did not choose cannot take anything.** This is
the fairness rule, and it is specific to this game: `gameover.gd` clears carry
items and gold on death, so a boss dropped on top of a town is a staff member
spending players' money on their own entertainment. `EnemyData` already has
`grants_rewards` for an enemy that must not pay out; the symmetric flag is one
that must not charge either.

Danger a player walked INTO can take and give normally. Consent is the whole
difference, which makes an announced portal the right mechanic rather than a
summon - stepping through is the consent, and it sorts the audience for free.

## The larder, the smith and the crown's ledger (game 0.74.0)

The owner, 22 Oct: materials and cooking from the Clockwork pack, "Cooking + a
smith", "recipes people can make with the food", and all five economy ideas,
"max power". Built by five agents against one written contract and merged.
Four new packages and changes to five old ones:

| package | routes | table(s) | ledger reason |
|---|---|---|---|
| `larder/` | `POST /api/cooking/recipe`, `GET /api/cooking/recipes` | - | - |
| `consuming/` (meals) | the existing consume route answers `food_buff` | `food_buffs` (one per character) | - |
| `smith/` | `GET /api/smith/status`, `POST /api/smith/quote`, `/temper`, `/certify` | `smith_ranks` | `smith_temper`, `royal_certification` |
| `kingdom/` (patronage) | `POST /api/kingdom/donate`; titles on the board | - (the ledger) | `donation` |
| `economyrules/` | `GET /api/economy/rules`, `GET`/`PUT /api/owner/economy/rules` | `economy_rules`, `economy_rule_changes` | - |
| `economywatch/` | `GET /api/owner/economy/flow`, `GET`/`POST /api/owner/economy/canary` | - (reads the ledgers) | - |

- **Material drops** are `gamedata.roll_kill_rewards()`'s: each enemy's
  `material_drops` rolled independently at `chance * material_drop_scale`. A
  kill whose bag roll said no makes a bag of materials ALONE - no gold, ever
  (a material must never be a reason for more gold). Boss bags with materials
  could push coins past the nine cells, so `fold_coins()` merges the two
  smallest coin stacks into one of the same value - only when a bag has
  materials, so every other bag is byte-for-byte as before.
- **Recipes** take every ingredient from the whole carry (bag cells first, then
  the hotbar keys - never the bank), roll the fish's burn on the recipe's level
  and mastery, and pay `recipe.xp` cooking XP. A burnt meal takes the
  ingredients anyway.
- **Meals** record the buff in `food_buffs` the moment the server takes the
  meal; one at a time, a potion leaves it running. The presence ticket carries
  it (players/), so the books bound a Might fighter by the higher hit; the
  aura's heal grant is sized on Vigour health (presence.py `_vigour_of()`); and
  `_derived_stats()` adds Vigour and Wisdom to the maxima while the meal lasts
  - without that, found at the merge, the status route cut a fed character back
  to the bare ceiling on every save. Only a row that says whose it is (user_id,
  slot) can carry a meal; anything else derives as before.
- **Bait**: the catch uses the best bait carried (most `bait_rolls`, ties to the
  first id), rolls the catch that many times and keeps the highest tier.
- **Tempering** rewrites the quality letters in the item id
  (`jadechest~a104h96r605` -> `~a107h99r605`): every rolled stat +temper_step
  to temper_cap, the resistance untouched, Perfect and fully tempered refused.
  The piece keeps its trade hold under the new id (`trade/data.py
  move_hold()`), so a fresh mythic cannot escape its 48-hour hold through the
  anvil. Gold = value x temper_gold_rate x temper_gold_scale, at least one coin.
- **Certification** is the next rank only, per character; a deleted character
  takes its ranks and its meal with it (`saves/data.py drop()`).
- **Patronage** counts an ACCOUNT's lifetime `donation` rows for the title.
- **Economy rules**: `economyrules.value(db, key)` is the one reader - the
  owner's row or the default, cached per database for a few seconds and cleared
  on a change. With no rows every number is exactly what it was. The shop's
  buy and sell prices and the trade tax read it; the larder and the smith read
  `material_drop_scale`, `temper_gold_scale`, `certification_gold_scale`. A
  change asks for the password again (owner only), is bounded, and is logged in
  `economy_rule_changes` and the staff log. The trade tax floor cannot go below
  1: at 0 small trades go untaxed, which the exporter already refuses.
- **The gold flow** groups gold_ledger (and lusion_ledger) per UTC day and
  reason; `idx_gold_ledger_at` and `idx_lusion_ledger_at` keep it bounded.
- **The canary runs hourly on the server.** `update_server.sh` installs
  `/etc/cron.d/elusion-canary` (idempotent; also `--install-canary-cron` on its
  own). Root only opens the root-only settings file and hands it over on
  standard input; `runuser` drops to the service user before Python starts, so
  no setting is ever on a command line. `canary.py --status-file` writes the
  result atomically and the database stays read-only. On a failure it mails the
  owner's confirmed recovery address (co-owners while their switch is on) via
  `mailer.py` - `send_mail()` moved there so the canary can mail without
  importing app.py, which writes the database on import - when the books first
  break, when what is broken changes, and once a day while they stay broken.
  The first server update that brings this runs the OLD update script, so the
  cron arrives on the update after, or at once with `--install-canary-cron`.

Tests: `test_larder.py`, `test_smith.py`, `test_patronage.py`,
`test_economyrules.py`, `test_goldflow.py`, `test_canary.py`, and the bare-app
runs of the new packages in `test_packages.py`. Every new check was watched
failing with its fault put back.

## The server's health: the GM panel's Health tab (game 0.78.0)

The owner, 24 Oct, of four next steps after the 128-player swarm - send each
game only the players near it, watch the live server, test on the real
machine, let the server referee every kill: "work on this or if you have a
even better idea lets hear it". Two of them were numbers only SSH could read
(`/api/metrics` with a token, killwatch.py's `receipts:` line), and the first
needed one nobody had: what the server really sends. **The droplet's plan
includes 1,000 GiB of outbound data a month** (pooled across the account's
droplets; $0.01 a GiB past it - DigitalOcean's "Bandwidth Billing"), and
swarm.py's 13.4 MB/s at 128 in one area is about 32 TiB held for a month. So
the trigger for sending only what is near is the bill before the core, and
this measures it.

- **presence.py writes how each minute went** (its header, "HOW ITS MINUTES
  WENT"): one `presence_health` row every `HEALTH_SECONDS` (60) -
  connections, players in an area, the `HEALTH_AREAS` (8) biggest crowds,
  ticks and late ticks, frames and bytes it sent (before a browser's
  compression), the machine's network out (`/proc/net/dev`, every interface
  but loopback: what the host bills - None on Windows, or across a reboot),
  its share of the core, the load, the memory available. Everything sent
  goes through `_out()` (every broadcast) or `_send()`, which count it - and
  P-13 holds that nothing goes out past them. Its own loop, books or no
  books; kept two weeks; a database from before the table says so once.
- **`GET /api/server/health`** (serverhealth/, owner and co-owner, read only)
  reads them: the last minute (and whether presence still reports - a row
  more than `REPORTING_SECONDS`, three minutes, old says it stopped), today
  and the week; **the month** - the week's rate held thirty days, from the
  machine's own network where it was read, against `TRANSFER_ALLOWANCE_GIB`
  and what the rest would cost; **the crowd** - "fine", "watch" (from
  `CROWD_WATCH`, 32, in one area this week, or half the allowance) or "now"
  (from `CROWD_NOW`, 96, or all of it); the tick (steady at 9.5 a second or
  more with no late beat); the machine (cores, load, memory, the database's
  disk and size); this worker's slowest routes from `_metrics_summary()`.
- **The kill receipts, with a verdict.** killwatch.py's own
  `receipts_backing()` is handed in (app.py imports killwatch.py now; so does
  test_deploy's copy of the code), so the panel and the command line are one
  count. `services.receipts()`: "on"; else "no_books", "young" (the books
  have not run the whole week), "few" (under `RECEIPTS_MIN_KILLS`, 200),
  "short" (under `RECEIPTS_READY_SHARE`, 98%, backed), "monster" (one monster
  never seen more than 1% of the kills, or 3) or "ready" - DEPLOY.md's "near
  100%, and no monster in the never-seen list with many kills", written down.
  And `min_build_low` while the oldest build allowed in is below
  `RECEIPT_BUILD`. The week is kept `RECEIPTS_CACHE_SECONDS` (five minutes)
  per worker - the tab asks every half minute - and `?fresh=1` (Refresh)
  reads it now. A week that cannot be read is no books, never a 500.
- **Deploy order: the server first.** A 0.78.0 game against an older server
  reads a 404 and says to update it; an older presence.py against the new
  table writes nothing, and the tab says presence has not written a minute.
  Restart presence (update_server.sh does) for the rows to start.

`test_serverhealth.py` (services, data, the route against real books) and
`test_presence.py` P-13; the bare-app run in `test_packages.py`. Fourteen
sabotages, each caught by the check meant for it.

## The data guard: the month held under the plan (game 0.79.0)

The owner, 24 Oct, of what a crowd could cost: "i do not have that kind of
budget i need to keep under specifications because i will go bankrupt fast".
DigitalOcean's spend alerts only warn ("A spend alert budget is not a
spending cap"), so **presence.py holds the month under the plan itself**
(its header, "THE DATA GUARD"):

- **The month, counted.** Each health minute adds its data out - the
  machine's own (`net_out`), else presence's frames - to `month_used`, from
  `month_from` (when counting began this UTC month); both ride on every
  `presence_health` row, so pruning old rows loses none of it and a restart
  takes it up again from the newest (`read_month()`, `take_up_month()`).
  What it can still afford a second (`affordable`): `GUARD_SHARE` (95%) of
  `TRANSFER_GIB` - the rest is the API, the browser build and a margin -
  less what is used, over what is left of the month; the part of the month
  before counting began is taken as used at the allowance's pace.
- **The levels** (`GUARD_LEVELS`): **full**; **half** - every other step of
  each player passed on, and every step that changes what the body does
  (`keeps_step()`: a stop is never the step left out); **crowd** - that, and
  at most `GUARD_CROWD` (16) players to a room, the rest seated in a second
  room of the area, `"field#2"`, with monsters and books of their own (a
  channel); **alone** - a room each, and a room of one is sent no moves at
  all (a game passes over its own), so presence sends next to nothing.
- **When it moves**: one level tighter when the last `GUARD_RATE_MINUTES` (5)
  sent more than is affordable, at most every `GUARD_STEP_SECONDS` (five
  minutes); one looser when under `GUARD_RELAX_SHARE` (40%) of it, at most
  every `GUARD_RELAX_SECONDS` (half an hour); alone at once when nothing is
  affordable, until the month ends. From full to alone is fifteen minutes -
  at 13 MB/s about 12 GB, a rounding error on the month.
- **ROOMS (0.79.0).** `Player.area` is the ROOM - the area, or `"area#2"` -
  and `Player.place` the area its game named (`Player.where` for either).
  rooms, leaders, levers, books and the tick's attacks are keyed by room;
  what the games are told (`"lead"`'s `"a"`), what the books write
  (`AreaBook`'s name) and the position samples use the area. A crowd cap
  that moves seats everyone again (`reseat()`): the earliest arrivals stay,
  and a player moved is sent a `"leave"` for everyone it saw - its scene is
  not changing, so nothing else would take them off its screen - then the
  new room's joins and lead; alone, its game takes the monsters over where
  they stand, as when a leader leaves. A '#' is never in a game's area name
  (`AREA_PATTERN`).
- **`ELUSION_TRANSFER_GIB`** sets the allowance (default 1000; a bigger
  droplet comes with more), "off" or 0 switches the guard off.
  presence.py's `_transfer_gib()` and serverhealth's `transfer_gib()` read it
  alike (P-14 holds them to one answer). The Health tab's Data page shows the
  level, the month counted and what it can still send (`budget`).

- **A database from 0.78.0** has presence_health without the guard's four
  columns: init_db() adds them (`_migrate_add_column`), and a row from
  before reads as full with nothing counted. presence.py from 0.79.0 against
  a table not yet migrated says it could not write the minute and tries
  again the next.

`test_presence.py` P-14 (the half rate, the rooms and moving between them,
the levels over a month, a new month, off, a restart), `test_serverhealth.py`
(the budget, read back; H-4 the migration). Twelve sabotages, each caught by
its own check.

## Bosses that scale: the books take a raised boss (game 0.80.0)

From game 0.80.0 a boss's health is set by who fights it - their levels
above its band, how many they are, the Crowned's own 2.5 (the game's
CLAUDE.md, "Bosses that scale") - on the game running it, and raised during
a fight, never lowered in one. combatbook.py takes it: a boss (the catalogue's
`slots_are_gear`, as killwatch.py's `is_boss()`) born with a raised `"mh"` is
counted at it (`_scaled_boss()`), and a world event `{"k": "mh", "id", "mh",
"hp"}` moves its maximum (`rescaled()`) - raised, the books' count raised by
what was added; back down at home, held to the new maximum, so the books'
count is never above the game's. Below the catalogue's, past
`BOSS_RAISED_MOST` (400) times it, or on a monster that is not a boss: flagged
`max_hp_differs` and left. Raising a boss is no gain to a cheat - more to kill
for the same reward. **Deploy before the 0.80.0 game.** test_combatbook.py
CB-12.

## The damage meter: every hit the books count, to an owner who asked (game 0.81.0)

The owner, 25 Oct: "i need a way to measure all players dps maybe make a
filter just for player damage testing that i can use in game". A game sees its
own hits and the leader sees everyone's; a follower never sees another
follower's. The books see them all, so the meter is the books' count.

- **`AreaBook.on_hit`** (combatbook.py): None, or a callable the book calls with
  `(user_id, booked, claimed, boss)` for every hit it books - booked after the
  character's bounds, claimed as the game sent it, boss from the catalogue's
  `slots_are_gear` (as killwatch reads it). A stray hit (no such monster) books
  nothing and is not heard. The books decide nothing by it. CB-13.
- **presence.py**: every book `_book()` makes gets `on_hit` -> `dealt(room, ...)`.
  A game says `{"t": "dm", "on": true|false}`; only a ticket whose role is in
  `METER_ROLES` (owner, coowner) can open it - anyone else's is passed over.
  Hits are kept only for rooms somebody is metering, at most `METER_MOST_HITS`
  (2000) a report (the rest counted, `"over"`). Every `METER_TICKS` (10) ticks,
  `meter_report()` sends each metering game its room's hits since the last:
  `{"t": "dm", "a": area, "h": [[id, booked, claimed, boss 0/1], ...], "over": n,
  "who": {"id": [name, cls, lvl, dps bound, max_hit]}}` - even when empty, so an
  open meter knows it is live. Nothing goes to anybody who has not asked, so a
  shut meter costs the data bill nothing. P-15.
- **Deploy order: either.** An older server passes over "dm" as an unknown
  message (the meter waits, saying so); an older game never sends it.
- **THE FIGHT LOG (game 0.82.0)**: `on_hit` also passes the Monster, and
  `AreaBook.on_kill(monster, boss)` hears every death (`_died()`). A hit in a
  report gains a fifth element, the monster's id; the report gains `"m"` (id ->
  [enemy id, display name, its max_hp now - a boss's raised one]) for every
  monster hit or killed in it, and `"k"` ([[id, boss], ...]) for the deaths -
  kept only for metered rooms, like the hits. CB-13, P-15. Deploy order:
  either - an older game reads the first four of a hit and ignores the rest.
- **Elements and events (game 0.82.0)**: `AreaBook.hit()` takes the hit's
  element (the third of a hit, as the game sent it) and passes it to `on_hit`;
  a report's hit gains it sixth (-1 when it is not an Element.Type).
  `AreaBook.on_rescale(monster, before, after)` hears a boss raised or lowered
  by its fight ("mh", not a no-change). `metered_event(room, kind, subject,
  detail)` keeps METER_EVENTS for metered rooms only, at most
  METER_MOST_EVENTS a report, sent as `"e"`: grew/shrank (a monster id,
  [before, after]), joined/left (`_enter_room` / `_leave_room`, a user id and
  name) and fell (a state whose animation turns to a death one).
- **Damage TAKEN (game 0.83.0, the enemy meter's phase 1)**: a state may carry
  running totals - `dt` taken, `dh` healed, `dr` regen, `dte` taken by element
  (only when it moved) - `dx` the biggest hit since the game's last state, and
  `hpa`/`hpm` real health and most. `clean_taken()` reads each on its own: a
  bad one is dropped and the state kept (whole numbers, totals to
  `METER_TOTAL_MOST`, health to `METER_HEALTH_MOST` and never over its most,
  elements to `MAX_ELEMENT`). `took_state()` keeps each player's last totals
  and adds what a state added since into this second's share (`player.took`,
  only for metered rooms): a total that goes DOWN is a new character or a
  restarted game - a new baseline, counting nothing; the first state is one
  too; no state adds more than `METER_TAKEN_MARGIN` (4) times the most health.
  The share's lowest health starts at what it had before the second's first
  state. The report gains `"tk"`: user id -> [taken, healed, regen, biggest,
  lowest health, most health, {element: taken}] for everyone in the room with a
  health, quiet or not, and `"who"` names them like dealers. **Never relayed**:
  a state that only moved a total (a point of regen) is not passed on as a
  move, and no move or join carries a meter field. P-16. **Deploy order:
  server first** - an older server ignores the fields, so nothing breaks, but
  the meter has no taken until it is updated.

- **What hit me (game 0.85.0, phase 2)**: a state may also carry `dts`,
  "<monster>:<attack>" -> [hits, damage] all told (only when it moved),
  `SOURCE_PATTERN`, at most `METER_SOURCES_MOST`; a bad name is dropped.
  `took_state()` turns it into each second's share like the other totals (a
  source that goes down is a new baseline; a state adds at most
  `METER_HITS_MOST` hits and the damage margin to one). A first state with no
  `dte`/`dts` is an empty baseline - the game sends them again on every new
  link - so the first hits of a session count. The report's `"tk"` row gains
  the sources eighth, and `"sn"` names their monsters (catalogue display
  names). P-17. Deploy order: server first.

## Stability: a failed update undoes itself, and the games report what broke (game 0.88.0)

The owner rated stability 8 of 10 - "rare live breakages, and fixes go out
fast" - and asked for the 9. Two gaps let a breakage reach players unseen.

- **`deploy/update_server.sh` takes back an update that does not come up.**
  Healthy is `/api/status` answering AND presence.py logging `[PRESENCE]
  listening` since the restart (`restart_and_check()`; the presence half was
  nobody's check - a presence.py that would not start left the update
  "healthy" and every player alone). On a pull that fails it, step 7 resets
  the code to the last commit that came up healthy (`$DEPLOYED`), reinstalls
  the requirements when they changed, restarts both and checks again, and
  says which of "taken back" or "taken back and it did not come up either"
  happened. **The database is never put back**: every save since the backup
  would go with it, so that stays a person's decision. Exit 1 either way;
  `--no-rollback` leaves a failed update in place. `test_deploy.py` section
  H runs the real script in a sandbox (`ELUSION_DEPLOY_SANDBOX`, which only
  the test sets) with a real git remote and stand-ins for systemctl, curl,
  sudo and journalctl: a bad commit taken back, the next good one through, a
  presence that will not listen, changed requirements put back,
  `--no-rollback`. Sabotaged twice (no reset; presence never counted
  healthy), red both times.
- **`clienterrors/` (POST /api/client/errors, GET
  /api/server/client-errors).** Each game sends the SCRIPT ERRORs it hits
  once a minute - where (a `res://` script and line, or `<word>`), what, a
  count, its version and area (game `errorreporter.gd`). One row per account,
  day, version and error (`client_errors`, its own schema.py), the count
  added; `ROWS_PER_DAY` (60) different errors an account a day, then only
  those already kept count on; `REPORT_TIMES_MOST` a report and `TIMES_MOST`
  a day; a bad line is dropped and said, never the report; pruned past
  `DAYS_KEPT` (14) on the next write. The read is the owner's and a
  co-owner's, grouped by error, worst first (players, then times, then
  newest), at most `SHOWN` (50), **players counted and never named**.
  `test_clienterrors.py`, test_packages (on a bare app), test_ownership (the
  prune is on the allowlist).

## Only what is near: each game is sent the players near it (game 0.89.0)

The owner rated the server's cost 8 of 10 - "the weak spot is data, which
grows fast when players crowd one area" - and said "upgrade this". Every step
went to everybody in the area, wherever they stood: n players, n x n steps.

- **The rule** (presence.py, ONLY WHAT IS NEAR): a game draws a player within
  `NEAR_X` (480) across and `NEAR_Y` (300) up or down of where it stands -
  the camera at its widest (2x zoom) shows 320 and 180 each way - and keeps
  drawing it until it is past `FAR_X` (640) or `FAR_Y` (400), so one on the
  edge does not blink. `Player.sees` is the set each game draws; `look()`
  brings every room's sets up to date every `VIEW_TICKS` (3) ticks, putting
  players in squares FAR_X by FAR_Y so each game is held against the nine
  squares round it, not the whole room. **Always drawn**: everyone, for the
  area's leader (its game runs the monsters, which chase anybody - a new
  leader is looked at at once) and for staff (`SEES_ALL_ROLES`: Go to); and
  party members of each other (`Player.party`, read at hello and every sweep -
  the party window's health and the map's party rings).
- **No new wire.** A game is told who came near with the "join" it always
  had and who went far with "leave", so every game since presence began takes
  it; the game needed no change (its CLAUDE.md says what that means there).
  Everything that put one player on another's screen goes through `sees`:
  `_enter_room()`, `sync` (afresh), a renewed ticket's new plate (only to the
  games drawing it - a join draws a body), an attack picture (`relay_attacks()`
  and ATTACKS RIDE THE TICK - a game draws no attack of a player it does not
  draw). A leave still goes to the whole room: one for a body a game does not
  draw takes nothing off.
- **`send_moves()`** builds each mover's steps once, then each game's frame
  from the movers it draws (a set's `&`, in C) and its own; games drawing the
  same people share one frame, so a room where everyone draws everyone is
  still one frame. A frame of nothing but a game's own steps or attacks is
  not sent at all (P-9b's check says so now; the game passed over them).
- **What stays the whole room's**: the leader's world ("w"), the books'
  health ("hp"), levers and "lead" - the monsters are the area's. That is
  most of what is left: the next lever, if one is wanted, is the monsters
  near each game.
- **`ELUSION_NEAR=off`** sends everyone everything, as before (envfile.KNOWN,
  .env.example). The Health tab's crowd verdict is `"on"` while it is on
  (serverhealth `crowd_verdict(..., near=True)`, game 0.89.0 says so in words).
- **Measured** (swarm.py `--spread`, 128 bots in one area, one core, 30 s):

  | | before | after |
  |---|---|---|
  | spread over a Big Field (2,400 px), data to the games | 13.6 MB/s | 4.0 MB/s |
  | bunched on one spot (400 px), data to the games | 13.3 MB/s | 12.6 MB/s |
  | presence.py | 17% of a core | 21-23% |
  | a step, socket to socket, p99 | 106-110 ms | 110-118 ms |
  | dropped | none | none |

  A crowd costs what is near each player now, not the square of the area.
  The core it costs is set by the frames each game is sent; there is room on
  it (the API 16% beside it).
- test_presence.py P-20 (near and far, the edge, sync, the leader, a new
  leader, staff, a party and its end, attacks, steps, off), seven sabotages
  caught: everyone near, no far edge, the leader held to near, no party,
  attacks or steps to the whole room. test_serverhealth.py, the "on" verdict.

## Deleting your own account (game 0.90.0)

The owner, of a database diagram (every table, Chen notation) that showed no
way to remove an account: "lets fix all of those". Nothing in the server had
ever removed a user row; before launch players will ask, and some privacy laws
give them the right. `accountdelete/` (routes, services, data), POST
/api/account/delete, Options > Account > Delete account... in the game.

- **The row stays, emptied.** A bare `DELETE FROM users` would cascade through
  two things that are other people's: a finished trade (the other player's
  record - a moderator reads it when somebody says they were scammed) and the
  gold and lusion ledgers (the supply's history). So every row that is the
  player's is deleted (`data.OWN_TABLES`, then saves, accounts, friends and
  ignores and party invitations both ways, their sign-in record), and the users
  row keeps its id, its creation time and `services.stand_in_name()`: "deleted
  player #12" - unique, and outside USERNAME_PATTERN, so nobody can sign up as
  it - with `password_hash` '!' (no password matches it), no address, and
  `users.deleted_at` set. The old name is free again.
- **The money first**, through `gold_delta()`, `bank_gold_delta()` and
  `lusion_delta()` under `account-deleted`, so `gold_supply()` still balances.
- **Kept, with the name taken out**: the staff log (and one `account_deleted`
  line, in the moderation group, saying what was burned), chat reports, the
  owner's gifts ledger and the guild's history. Their chat lines are taken off
  every screen (a `chat_deletions` row each, as a mod's delete) and out of the
  table; a picture only they put up goes, one somebody else also put up stays.
- **The guild and the party are left as leaving leaves them**: the last one
  out takes the guild; a party goes on with exactly one leader (parties/'s
  `fix()`).
- **Asked three times**: the name typed (400), the password (401, counted as a
  failed login, as the email route counts one), and the game's second press.
  Refused while an open trade names them (409), while they lead a guild with
  others in it (409: hand it on, as leaving asks), and for the owner and the
  co-owners (403). The write lock is taken: the burns read then move balances.
- **Signed out everywhere**: sessions, ended sessions, trusted devices and
  presence tickets go, so presence.py drops the socket on its next sweep.
- **The two tables with no foreign keys have them now** (`chat/schema.py`):
  `ignores` (both sides) and `chat_image_holders` (the picture and the
  account), ON DELETE CASCADE. SQLite cannot add a foreign key to a table that
  exists, so `_with_foreign_keys()` rebuilds one made before, once, keeping
  every row whose ends exist. The diagram had them as the only "who links to
  whom" tables the database did not hold to their accounts.
- **A restored backup does not bring it back** (14 Nov; the owner: "lets fix
  issues in security"). Backups still hold a deleted account, so each
  deletion is also a line - id, the second it was made, when it went, no
  name - in `<database>.deleted` beside the database (services.py, THE LIST
  THAT OUTLIVES A RESTORE), written and fsynced before the deletion commits.
  register() answers `again(db, now)`, and app.py runs it as a server starts
  (DELETED AGAIN AFTER A RESTORE, just above ENTRY POINT - it needs every
  package's helpers): a cheap look on a connection of its own, and only when
  somebody listed is whole again a POST's context, so get_db() takes the
  write lock. The same `erase()` as the route, with an open trade called off
  and a guild it led handed to its longest member first (the route refuses
  both; a backup can hold them). A line matches only the row made at that
  second, and users.id is AUTOINCREMENT, so it can never empty anybody else.
  `backup_db.py` copies the list into the backup folder each night
  (`elusion-deleted-accounts.txt`); DEPLOY.md says to put it back beside a
  database restored on a new machine. The limit left: a copy restored
  without the list, or read by hand.
- test_accountdelete.py (AD-1 to AD-5; six sabotages caught: no gold burn, no
  password check, the staff log keeping the name, sessions kept, a bare DELETE
  of the row, the party not fixed; and three for the restore: the list never
  written, a line matching another account's row, a guild left leaderless);
  test_deploy.py (the list copied with the backups); test_packages.py (the
  refusals on a bare app).

## Minigames and their wait (game 0.93.3)

The owner: "we need to get rid of ladder and make this a button in hud that
says minigames this dungeon will have a 1 day wait timer for players", and,
asked when the day starts: "Pressing Go". The town's ladder down to the
Endless is gone; the game's bar has a Minigames button whose card asks the
server first. `minigames/` (routes, services, data, schema):

- **GET /api/minigames** - every minigame (`services.GAMES`: today only
  `endless`, a wait of `DAY` = 86,400 s), when you last went in and
  `ready_in` seconds, plus `skips_wait`.
- **POST /api/minigames/enter** `{game}` - going in IS the day: allowed, it
  writes `entered_at` now and answers 200; inside the wait, 409 with
  `ready_in` and a message in words ("The Endless opens for you again in
  13h 20m."); an unknown game or a body that is not JSON, 400.
- **Per account** (`minigame_entries`, one row a user and game, INSERT OR
  REPLACE), so another character does not start a fresh day. The owner and
  a co-owner skip the wait (`has_owner_powers`), and their going in is
  written all the same. Account deletion removes the row (`OWN_TABLES`).
- **The honest limit**: the game asks before it goes, and a modified game
  could walk into the area without asking. Nothing in a minigame pays yet;
  when the Endless's chest does, it pays only inside a day this table holds.
- test_minigames.py (MG-1 to MG-5); test_packages.py (the bare app);
  test_accountdelete.py (the row goes with the account).

## A teleport waits two minutes, for somebody online (game 0.93.4)

The owner: "i teleported player then another player logged in and they were
ported". A pending teleport waited for ever, and Bring everyone queued one for
every account in `users`, online or not - so whoever signed in next, days
later, was moved on arrival.

- **Bring everyone moves everyone online** (ownertools/data.py
  `online_accounts()`: a session heard inside `ONLINE_WINDOW_SECONDS` and still
  valid).
- **Bring here on somebody away is a 409** saying they are not online, and
  queues nothing.
- **A move not collected in `TELEPORT_KEEP_SECONDS` (120) is forgotten**:
  `pending_teleport_for()` reads only rows issued since (a GET writes
  nothing), and `queue_teleport()` deletes the stale ones before it writes. An
  online game polls every ten seconds; anything left from before this release
  stops working the moment it is deployed.
- test_teleport.py ("nobody away is moved"), test_packages.py.

## The Endless's chest: an elite's loot, no XP, held to the run (game 0.93.4)

The owner, 28 Oct: "the goal is to acquire gold so every elite and boss has
chance for drops from the table"; asked about XP: "Loot only". minigames/ and
loot/; test_minigames.py MG-6 to MG-10, test_packages.py.

- **`POST /api/minigames/kill {game, slot, enemy_id}`** (minigames/routes.py):
  an Endless elite or boss the game's player killed. Refused: a game that
  pays nothing or a monster the run never sends (400), an empty slot (404),
  no Go inside the day (409), past the ceiling (429). Paid: the monster's own
  `roll_kill_rewards()` - gold, gear, materials, pet and mythic odds, the
  owner's material scale - **and nothing else**: no XP, no attack XP, no
  kill_reports or kill_tally row, no bag, no receipt. A `minigame_kills` row
  (kept a week), a mythic's notice like the Field's (kill/'s text and kind).
- **The ceiling is the run's own schedule** (minigames/services.py): the
  kills since the account's Go against what a run begun at the Go could have
  sent by now at the biggest party - every stage reached, `ceil(60 / gap) x
  wave` elites, plus `alive_most` (a run joined part-way may meet that many at
  once) - and bosses one each `boss_every` stages reached plus one. No run is
  believed past `STAGES_BELIEVED` (30): a day's most is about 1,400 elites and
  7 bosses, one long party run's worth. **The schedule is gamedata.json's
  `"endless"`**, written by the game's exporter from endlessrun.gd
  `schedule()` (`gamedata.ENDLESS`); a catalogue without it pays no Endless
  kill. Copy the file across when the game's waves change.
- **The honest limit**: a modified game could report every kill the
  schedule allows, inside its Go's day. Once a day caps it.
- **The chest is loot/'s** (`loot_chest_items`: user_id, slot, game,
  position): `store_in_chest()` in the kill's own transaction folds what
  stacks onto its cells, then the lowest free cell; full (`CHEST_CELLS` 36),
  a find takes the place of the least kept cell only if worth more
  (`gamedata.loot_rank()` - the bag's rarest_first order - then value), and
  what loses is `cut`. `GET /api/loot/chest?game=&slot=` reads it; **taking is
  `/api/loot/take` with `bag_id` "chest:<game>:<slot>"** (`parse_chest_id()`),
  every query scoped to the caller, no expiry, never dropped. Coins credit
  the purse through the same `gold_delta()` "loot" as a bag's.
- **Kept until the account's next Go**: `/api/minigames/enter` empties every
  chest of the account's for that game in the Go's transaction. Deleting a
  character empties its chest (saves/data.py `drop()`); deleting the account
  takes both tables (accountdelete/ OWN_TABLES).
- **Deploy order: server first.** A 0.93.4 game against an older server gets
  404s for its Endless kills and an empty chest; an older game never sends
  them.

## The Healer's Run: three runs a day, its gold at Leave (game 0.99.0)

The owner, 31 Oct: "gold should be rewarded on the screen then moved to char
when hitting leave this minigame can be played 3 times a day". minigames/:

- **`GAMES["healerrun"]`**: `"plays": 3` in a day - a rolling one: the oldest
  of the three frees a run 24 hours after its Go (`ready_in_plays()`). The
  listing gives every game `plays` and `plays_left`. The owner and a co-owner
  run it as often as they like (`skips_wait`), written all the same.
- **Its Go starts a run** (`enter_a_run()`): the character's `slot` is
  required (400 without, 404 for an empty one); a row in `minigame_runs` (one
  a Go, its own table - schema.py), and the answer carries `run` (its id),
  `plays_left` and `pays` (`healer_pays()`: the table the game counts gold by
  on screen). The fourth inside the day is a 409 with `ready_in` and the
  words.
- **`POST /api/minigames/finish`** `{run, waves, boss, goal}`: the game's
  Leave (and Again). Its own run only (404), once (409). The gold is
  `healer_gold()` - each wave passed by stretch (10, 16, 24, 30, 40: 600),
  the boss 150, the goal 250: 1000 - from how far the run said it got, held
  by `healer_believed()` to what the time since its Go allows
  (`HEALER_MIN_WAVE_SECONDS` 3 a wave, `HEALER_MIN_BOSS_SECONDS` 15 for the
  boss). A run left more than `HEALER_RUN_KEPT_SECONDS` (3 h) pays nothing.
  Paid through `gold_delta()` (handed in by app.py), reason `"minigame"`; the
  answer's `status.gold` is the purse after, which the game takes as the
  total.
- **The honest limit**: a modified game could claim the goal; not sooner than
  the time allows, nor more than three times a day - 3,000 gold a day at
  most.

`test_minigames.py` MG-11 (three a day, the fourth refused, one freed a day
later, refusals, the owner) and MG-12 (the gold by progress, paid into the
purse and the ledger, once, held to the time, somebody else's run, a run left
too long). (MG-10's "another account reads its own chest" failed about one run
in four until game 0.120.0: one elite's roll can be nothing at all. It kills
until one lands now.)

**Three tiers, up to 20,000 (game 0.100.0; 0.104.0).** The owner: "lets
progress tiers after round 8 to the next difficulty diff boss", then "up to
5000 gold for passing phase 2", then (0.104.0) "t3 needs to reward up to
20,000 gold high stakes hi rewards". The run is 3 tiers of 8 waves, each
ending with a boss.

- **A game from 0.100.0 sends `bosses`** (how many fell, 0-3) at Leave, and
  is paid by `healer_tier_gold()`: each wave passed by tier
  (`HEALER_TIER_WAVE_GOLD` 10, 25, 500: 4280), each boss
  (`HEALER_TIER_BOSS_GOLD` 120, 300, 6000: 6420), the goal
  (`HEALER_TIER_GOAL_GOLD` 9300) - 20,000, 700 of it by the second boss
  (5000 until 0.104.0; at most 60,000 a day). A game is told the table at
  Go (`pays.tiers`), so an older game shows the new numbers too.
  `healer_tier_believed()` holds it to the time: 3 s a wave, and a boss only
  once its tier's waves are passed and with 15 s for it and each before it.
  `bosses` that is not a whole number is a 400. The answer carries `bosses`;
  the run's `boss` column holds the count; the ledger line says "N of 3
  bosses".
- **A game that sends `boss`** (before 0.100.0) is paid by the old table as
  before, so a game not yet updated is paid what it shows.
- **Go's `pays` carries both**: the old keys for an old game, and `tiers`
  (`healer_tier_pays()`) for a new one (the game's `RunScript.pays_from()`).
- **The honest limit** is now 15,000 gold a day at most from this game
  (three runs). The plan's daily gold cap across minigames is the lever if
  that is too much.
- **Deploy the server first**: a new game against an old server is paid by
  the old table and its `bosses` ignored.

`test_minigames.py` MG-13.

## The Forge: once a day, its fire sprites pay the chest, its best time kept (game 0.120.0)

The owner, 4 Nov, of the tank's minigame: "Rewards + daily wait" (step 1 of
the four in the commit folder's FORGE_PLAN.txt). minigames/:

- **`GAMES["forge"]`**: a day's wait, as the Endless - one Go a day, the
  owner and a co-owner skipping it - and `"times": True`, so the listing
  gives it `best` (seconds, 0 for none).
- **Every fire sprite slain pays its own loot into the chest** through
  `POST /api/minigames/kill` `{game: "forge", slot, enemy_id}`: no XP, loot/'s
  chest `chest:forge:<slot>` (by the island's arrival in the game), emptied
  at the next Go - the Endless's road exactly. Only a monster the schedule
  sends (`sends()` gives "sprite"; an Endless elite or a boss is a 400).
- **The ceiling is the Forge's schedule** - gamedata.json's `"forge"`
  (`gamedata.FORGE`, from the game's `forgerun.gd schedule()`): a phase a
  flood (its heat filling at its fastest, the spawn gap, how many a spawn),
  the volcano's gap and count believed for `volcano_believed` (60 s), and
  `alive_most` (50). `forge_ceiling()`: one run's worth from the Go
  (`forge_run_sprites()`, 733 for one whole run of 288 s), then back to
  back at a whole run's average, up to `FORGE_RUNS_BELIEVED` (6) runs a day,
  plus the most alive. Past it, 429 naming "fire sprites". **A catalogue
  without "forge" pays no Forge kill** - copy gamedata.json across with the
  game.
- **`POST /api/minigames/best`** `{game, seconds}`: a run's time, kept in
  `minigame_bests` (one row an account and game) when it beats the best;
  answers `seconds` (as believed), `best`, `new_best`. Believed no longer
  than since the Go nor `FORGE_BEST_MOST` (an hour) - `best_believed()` -
  only inside the day (409), only for a game with `times` (400), whole
  seconds (400; `true` is not a number).
- **Account deletion takes `minigame_bests`** - and `minigame_runs`, the
  Healer's Run's, which it had missed since 0.99.0.
- **The honest limit**: a modified game could report every fire sprite the
  schedule allows (six whole runs' worth a day) and claim a time as long as
  it has been in; one Go a day caps both.
- **Deploy the server first**: a 0.120.0 game's Go against an older server is
  a 400 ("no such minigame") and the card says it could not reach the server.

`test_minigames.py` MG-14; the schema fixture and routes.lock carry the new
table and route.

**Its pets and mythics, ten times rarer, one pet a Go (game 0.121.0).** The
owner, of a pet out of the Forge: "hmm i got a pet", then "one could farm
lusions in these events not sure i like that" - a duplicate pet turns into
lusions (loot/'s `dupe_pet_lusions`, 20) - and "lets fix pets and mythics".
Every fire sprite rolls its whole Field table and a run sends hundreds: at
the Field's 1 in 216 a 200-sprite run won a pet 60% of the time, a day at the
ceiling about 20, and a mythic 8% of days.

- **`gamedata.roll_kill_rewards(..., rare_odds_scale, pets)`**: the pet's and
  the mythic's "one in N" each times `rare_odds_scale` (on a copy of the
  monster's row), and `pets=False` rolls no pet. The defaults (1, True) are
  every other caller's roll, unchanged.
- **The kill route asks it for the Forge alone**: `FORGE_RARE_SCALE` (10)
  and pets only while `data.pets_since()` the Go is under
  `FORGE_PETS_A_DAY` (1). A 200-sprite run now wins a pet about 9% of the
  time. The Endless's elites and bosses roll at their own odds, as before.
- **`minigame_kills.pet`** (1 when that kill won its pet) is how the rule
  counts: in the CREATE for a fresh database and `minigames/schema.py
  upgrade()` for one made before it (init_db() calls it after trade's).

MG-15; the schema fixture carries the column.

## Cut the Cloth: three runs a day, gold for every round cleared (game 0.131.0)

The owner, 5 Nov: "add the other stuff now" - Cut the Cloth's rewards and
daily limit through the server. `minigames/services.py` (CUT THE CLOTH'S
GOLD) and `finish_cloth()` in `minigames/routes.py`; MG-15 in
`test_minigames.py`.

- **`GAMES["cloth"]`, three runs a day** - the Healer's Run's rolling day
  (`plays` 3): POST /api/minigames/enter `{"game": "cloth", "slot": n}` makes a
  run of its own (`minigame_runs`) and answers its id and `pays` - the game's
  own table, `cloth_pays()` (`pays_for()`: each multi-run game its own; the
  Healer's Run is still handed `healer_pays()`). The owner skips the wait.
- **Gold for each round cleared** (`cloth_gold()`): CLOTH_ROUND_GOLD for
  rounds 1-10 (100, 150, 200, 300, 600, 400, 500, 600, 700, 1500 - 5,050 for
  all ten, the Plague Mother's rounds 5 and 10 the most), then 800 an Endless
  round and 1,600 each fifth, never past CLOTH_ROUNDS_MOST (30) rounds.
- **POST /api/minigames/finish `{"run": id, "rounds": n}`** for a cloth run:
  believed only as far as CLOTH_MIN_ROUND_SECONDS (15) a round since its Go
  allows (`cloth_believed()`), paid once into the character's purse as
  "minigame" ("cloth run N: R rounds"), the run's `waves` column holding the
  rounds and `boss` the Plague Mothers sealed. A run older than the Healer's
  HEALER_RUN_KEPT_SECONDS pays nothing. The route now answers 404 for
  somebody else's run before it reads the body.
- **The honest limit**: a modified game can claim at most 30 rounds (24,250
  gold) a run, no faster than 15 s a round, three runs a day.

## A day's minigame gold: one allowance an account (game 0.157.0)

The owner, 14 Nov: "lets fix issues in security", the cap at 100,000.
SECURITY_NOTES E-22: a run is played on the player's machine, so its gold
is a claim held to time; a modified game could take 132,750 a day from the
two gold games alone, plus chest coins. minigames/services.py, A DAY'S
MINIGAME GOLD.

- **One allowance an account in any 24 hours** (rolling, like the plays):
  `data.gold_since()` adds the runs' `gold` (minigame_runs, by
  `finished_at`) and the chests' coins (`minigame_kills.gold`, new, by
  `at`), every game and character together.
- **A run past it is paid what is left** (`gold_allowed()`); what is
  written to `minigame_runs.gold` is what was PAID, so the count is never
  the claim. The ledger line ends "(N held back: the day's minigame gold is
  full)", and the answer carries `held_back`. Nothing paid, no ledger line.
- **A chest past it keeps the gear** (`coins_within()`): coins in the order
  rolled, as many of each as fit, worth by app.py's `money_item_worth()`
  (gold only - lusions, gear, materials and pets pass). The kill's `added`
  is what went in; `held_back` the gold that did not.
- **`ELUSION_MINIGAME_GOLD_DAY`** (envfile.KNOWN): a whole number, 0 for no
  cap; unset or unreadable is 100,000 (a typo never switches it off), and
  check_env() warns. Read on every call, through register()'s
  `gold_a_day`; a bare app (no `gold_a_day`) has no cap.
- **The owner and a co-owner while let in skip it**, as they skip the waits
  (`skips_wait`).
- **The game says it** (0.157.0): the Leave line names what was held back
  (healerrunscreen.gd `paid_line()`, Cut the Cloth's too), and the chest
  says once in ten minutes that no more coins will come today
  (combat.gd `DAY_FULL_WORDS`).
- test_minigames.py MG-16; three sabotages caught. `test_schema.json`
  rewritten for the new column (its diff is that column alone).

## Every minigame's top ten (game 0.169.0)

The owner: "i want a global highscore option here for all minigames top 10
on each", and "this will help me see if anyone plays my minigames".

- **`GET /api/minigames/top`** (logged in): `boards` in GAMES' order, each
  `id`, `name`, `counts` (`seconds`, `waves`, `rounds`, `maps`, `score`),
  `players` (how many accounts are on it), `top` (up to `TOP_SIZE`, 10:
  `place`, `name` - the account's username, since a best is an account's -
  `value`, `at`, `you`, and `bosses` on a runs board) and `you` (`place`,
  `value`, or null); `now`. Read when the game's window opens and on
  Refresh, never polled.
- **Where each comes from** (`services.BOARDS`): the bests table for the
  Endless and the Forge (time), Crownfall (maps, its progress) and the
  Beholder's Table (score) - `data.top_bests()`; each account's best
  FINISHED run for the Healer's Run (waves, then bosses) and Cut the Cloth
  (rounds, in the waves column) - `data.top_runs()`, a ROW_NUMBER() window
  (SQLite 3.25+). A run with 0 waves is on no board. Ties go to whoever got
  there first, then the lower account id. `place_in_*()`: 1 + how many are
  ahead.
- **An account banned now is on no board** (`data.NOT_BANNED`); a ban run
  out or lifted counts again. The owner's and co-owners' own runs count.
- **The Endless keeps a time now** (`times` in GAMES): the game posts it to
  `/api/minigames/best` when a run ends, believed no longer than since the
  Go nor `ENDLESS_BEST_MOST` (two hours; `best_most()`, `best_believed()`'s
  new `most`). The list's Endless row carries `best`. Before this its board
  is empty; nothing older was kept.
- **Deploy the server first**: the game's Highscores window against an
  older server reads a 404 and says to update.

`test_minigames.py` MG-20; MG-14's refusal is Cut the Cloth's now (the
Endless keeps a time); test_packages.py's route list; routes.lock.

## A kick, a ban and a rollback say so (game 0.169.0)

The owner: "when rolling back a account i want it to let the player know",
"same with being kicked", "add one for ban and perm ban". A kick, a ban
and a rollback deleted the account's sessions and nothing more, so the game
heard only a bare 401 and said "signed out by the server".

- **`_remember_ended(db, user_id, why)`** (app.py), handed to moderation/
  and ownertools/ as `remember_ended` (None in a bare app, which then
  remembers nothing): before the sessions go, each one's hash is kept a day
  in `ended_sessions` with `why` - "kick", "ban", "rollback" - as a sign-in
  elsewhere keeps "elsewhere".
- **`_ended_refusal()`** answers that token's next request: "kick" is
  `KICKED_MESSAGE` with `kicked`; "rollback" `ROLLED_BACK_MESSAGE` with
  `rolled_back`; "ban" `BANNED_MESSAGE` with `banned` and `ban` (the live
  `ban_state()`, as the sign-in's 403 carries it) - and a ban lifted since
  reads as a kick. Setting a player's level (which also ends sessions) is
  unchanged.

test_moderation.py (M-4: kicked, banned, lifted), test_rollback.py (RB-6).

## Signing in with Google (game 0.101.0)

A player: "Google account to play or I am not registering". The owner: "lets
do it because i agree i can still use my key for admin stuff". The
googlesignin/ package; the plan is the commit folder's GOOGLE_SIGNIN_PLAN.txt.

- **One road for every game.** Google cannot run inside Godot, so the game
  asks `POST /api/auth/google/start` for a code (bound to its install id,
  `X-Elusion-Install`, required), opens `GET /api/auth/google/page?c=CODE` in
  the web browser - our page with Google's button and a short check code the
  game shows too - and asks `POST /api/auth/google/poll` every two seconds.
  The page hands Google's ID token to `POST /api/auth/google/finish`. Done:
  the poll answers exactly as `/login` does (`via: "google"`, `needs_email`
  false), or `needs_name`, and `POST /api/auth/google/register` makes the
  account with the name picked.
- **Google's token is checked here** (services.verify_id_token(), google-auth's
  `jwt.decode`): Google's published keys (fetched from Google and kept as long
  as Google says, `fetch_certs` the suite's door), our Client ID as the
  audience, not run out, Google's issuer, `email_verified`. Checked BEFORE
  `get_db()`, so the key fetch never holds the write lock.
- **The setting**: `ELUSION_GOOGLE_CLIENT_ID`, read on every call. Not a
  secret (every page shows it), and the flow uses no client secret. Unset or
  not a Client ID: every route answers 503 "not set up", the page says so.
- **Every gate the password login has** is handed in, not copied: bans (the
  ban and its reason), the closed server, one login at a time, the session
  bound to the computer and hardened as a login is, the address and computer
  recorded, and for a new account both throttles and both ban-evasion checks.
- **One Google account, one game account** (`google_accounts.sub` UNIQUE): a
  banned player cannot make another with the same Google account.
- **Staff (game 0.103.0)** - the owner: "add sync to google on settings hub in
  game so when i click sign in with google it just signs me in no password
  needed". A mod, dev, co-owner or the owner may link Google in Options (the
  link route's `require_fresh_password` is the password). Signing in with it
  then needs a TRUSTED COMPUTER: the game sends every device token it holds
  (`devices`, at most `DEVICES_MOST`) with its poll, and `sign_in()` asks
  app.py's `_google_trusted_computer()` (auth/'s trusted_devices, in date, at
  the rank held now); none is 403 `STAFF_NEW_COMPUTER`. The session is
  issued `staff=True` (short) and NOT confirmed, so every
  `require_fresh_password` route asks the password first. Staff are still
  never offered by email (`STAFF_LINK_FIRST` when only staff has it), and no
  Google sign-up may take a staff name (`services.staff_name()`).
- **A new account made with Google** has the timing stand-in hash as its
  password (its password was never kept, and a login against it costs the
  same scrypt as any) and Google's verified email as its confirmed recovery
  address, so "Forgot password" can give it one. It stays linked
  (`made_with_google`); unlinking is for an account that also has a password.
- **Linking** (`/api/account/google/link`, `require_fresh_password`) runs the
  same road with purpose `link`; an account with no confirmed address takes
  Google's. `GET /api/account/google` says linked, the masked email,
  `made_with_google`, `available` and `staff` (the game hides the row for staff).
- **An account already there** (the owner: "also need to look for existing
  accounts"): with no account for that Google account, the poll's
  `needs_name` answer carries `found` - the names of accounts whose recovery
  email is CONFIRMED and is Google's verified email (any case; not staff,
  deleted or linked; four at most, `data.accounts_with_email()`).
  `POST /api/auth/google/claim {code, username}` links one of those and signs
  in through the same `sign_in()` as the poll (a banned one gets its ban). An
  email only a staff account has is refused with `STAFF_REFUSED` (403, the
  code spent) instead of asking a name - the owner, signed in with Google as
  the GM: "it should know". The
  reach is "Forgot password"'s: whoever reads that inbox. A name taken at
  register says to sign in with the password and link Google in Options
  (`services.NAME_TAKEN`). The page shows "Back to the game" when done and
  closes itself when the game's own tab opened it (`goBack()`).
- **Deleting an account** takes `google_accounts` and `google_codes` with it
  (accountdelete/'s OWN_TABLES), so that Google account may make a new one.
- **The page** sends `Referrer-Policy: strict-origin-when-cross-origin` (Google's
  button needs the origin; the app's default is no-referrer) and `no-store`;
  X-Frame-Options stays DENY. Authorized JavaScript origins in Google Cloud:
  `https://api.elusionrpg.com`, `https://play.elusionrpg.com`, and for testing
  `http://localhost`, `http://localhost:5000` (a local 127.0.0.1 is said as
  localhost - Google allows http only there).
- **The browser's two pages pass the minimum build** (`_BUILD_EXEMPT` in
  app.py): the page and finish are opened by the player's web browser, which
  sends no build, so the minimum-build gate answered the live sign-in page 426
  "too old to connect" the first time it was tried. start, poll and register -
  the game's - stay gated. GS-10.
- **Deploy**: `google-auth` is in requirements.txt (the update script installs
  it), then the Client ID in `/etc/elusion/elusion.env` and a restart. Server
  first: an older server 404s the game's Google button, which says so.

`test_googlesignin.py` GS-1 to GS-9 (a stand-in Google key signs the tokens,
so the real check runs); SECURITY.md invariant 40; test_packages (a bare app),
test_tokens (the two routes that ask for the password), test_ownership (the
codes' prune and their own updates), routes.lock.

## A quicker game: regen, the curve, gold (game 0.118.0)

The owner, 4 Nov: "we need to speed up the game even more look into what we
can advance", then "they all sound good to me lets do it". Three numbers in
gamedata.json, no code here:

- **Regeneration twice as fast**: `regen_percent_per_second` 0.0167 ->
  0.0333 (an empty bar in about 30 s, not 60) and `regen_minimum_per_second`
  1 -> 2. `_reconcile_heals()` allows what these say, so **this file must be
  live before a 0.118.0 game plays**, or every honest heal past the old rate
  is clamped and logged as unexplained. The game's suite now holds all three
  regen numbers in gamedata.json to its own (they had no check).
- **A gentler curve**: `xp_growth` 1.27 -> 1.22. `apply_xp()` derives each
  level's need from the level, so no row changes: a character just needs
  less for its next level, and one already past it levels on its next kill.
- **Twice the gold**: `gold_base_unit` 1 -> 2, every tier with it. Prices
  are unchanged, so each band is about half as long and its next set about
  half as many hours of it (`test_pacing.py`, 2.5 to 4.5) - the same gear at
  the same level as after the 5 Oct price pass.

The game's gamedata.json also carries the Descent's area (no spawns), which
this copy had missed since game 0.112.0.

## Layout

```
app.py          the core: its tables, every migration, the gates, one register() per area
envfile.py      reads a .env beside the code; first thing app.py and wsgi.py do
wsgi.py         what gunicorn serves: a preflight of the settings, then app
gamedata.py     loot rolls, XP curve, stat curves - the game's rules
gamedata.json   exported from the Godot project, NOT hand-edited
presence.py     the presence socket, a second process: who stands where,
                whose game runs each area's monsters, the books on them,
                and every player's attack pictures and lever pulls
combatbook.py   the books: the server's own count of every monster's health,
                every hit held to what its character could do (0.10.0)
loadtest.py     a route's ceiling: req/s and p99 on the read and write paths
swarm.py        bots that PLAY, on a scratch server: what a crowd costs
                (0.76.0; DEPLOY.md, "Playing it")
test_*.py       discovered and run by run_tests.ps1, which prints how many.
                No counts here on purpose - see above. What each one is FOR:
  api           the broad one; read its header before adding to it
  economy       the gold ledger and the supply invariant
  security      server authority - inventory, skills, gold, lusions, item
                use, revive, unexplained healing, accepting death
  ownership     no route lets you name somebody else's row
  refusals      which code a refusal answers with, and why 404 not 403
  revocation    bans, demotions and what a token stops buying
  moderation    the paged staff list, the moderation log, staff-only notes,
                and the powers list in words
  namecolour    the colour each player chose, carried with every name
  guildlife     who guild members are playing, and the guild's own history
  throttle      login defences, rate limits, credential rotation, and
                that a signup is not a spray
  staffcode     staff logins need the code from their email
  accounts      signing in: one game per account, the miss that locks,
                no recovery-email demand with no mail
  tokens        a token's life: bound to its copy of the game, rotated,
                short for staff, the password again before the powerful
                routes, HSTS, and the minimum build as the switch
  chatsafety    ignore, report and mute
  chardelete    deleting a character, and only the character
  rollback      the save history: snapshots, the owner's rollback, and
                giving a player an item
  coowner       the co-owners: named in the environment, let in by the
                owner's switch, never above the owner; and setting a
                player's level
  gifts         the gifts ledger: every gift the owner makes, what it was
                worth, the report, the past read back once, giftwatch.py
  killrecord    every paid kill counted per character and monster, kept for
                good, and the two routes the Kills window reads
  concurrency   requests that arrive together: the write lock
  dbkeep        a worker thread's connection, kept between requests and
                handed on only clean (0.76.0)
  attackxp      attack XP banked at the kill, with the class specialty
  pacing        the level curve, the element bands, and the store's saving pace
  gathering     fishing and cooking - the item-minting endpoints
  loot          bags, rolls, and taking things out of them
  equipment     what a worn item is worth, and what the tooltip says
  quality       dropped gear's rolled stats and armour's resistance,
                carried whole by every path
  presence      the presence socket: tickets, areas, what the game may say,
                limits, a login ended anywhere ending the connection, and
                who leads each area's monsters (P-7), the books' wiring (P-8),
                attacks, levers and every step's clock (P-9), attacks in
                the tick and the beat (P-9b), a crowd walking in (P-9c),
                where everyone stands (P-12), how each minute went (P-13),
                the data guard and its rooms (P-14)
  combatbook    the books themselves: the bounds, every hit, spawn and death
                judged, and that nothing a leader sends breaks them
  tradegates    the owner's trade switch, and the hold on fresh mythic and
                Perfect finds
  chat/chatrooms  the feed, the channels, moderation and picture revocation
  broadcast     the server's voice, and the poll that doubles as a heartbeat
  maintenance   the kill switch and its countdown
  security_doc  the docs against the code: SECURITY.md's claims, and that
                DEPLOY.md names the runner rather than a list of suites
  isolation     every suite on a throwaway database: read from the suites'
                own source, so a new one that forgets ELUSION_DB fails
  receipts      kill receipts: a kill is paid only against the books' agreed
                death, used once, and the switch that turns it on
  serverhealth  the GM panel's Health tab: presence.py's minutes read back,
                the month's data, the crowd, and the receipts' verdict
                against the real books (0.78.0), the data guard (0.79.0)
  deploy        what the first live deploy found: the .env read first, and
                backups that are one file each
  guilds / friends / mail / map / teleport / recovery / settings /
  healing / equipmove / skill_train / catalogue / killwatch
set_role.py     sets an account's rank; --list shows every account
backup_db.py    the nightly snapshot: consistent, verified, one file each
restore_drill.py  serves a backup copy with a real server and logs in to it
canary.py       reads the LIVE database on a schedule: do the numbers add up
killwatch.py    reads the LIVE database on a schedule: is anyone claiming kills
                the world cannot produce
deathwatch.py   read-only, run by hand: why the board's deaths column says what
                it says - the counter, every character's stored hp, and every
                revive in both ledgers with a date
giftwatch.py    read-only, run by hand: what the owner has given away, to
                whom, what it was worth, beside the gold in the game now
```

`set_role.py` talks to the database directly rather than through a route, and
that is on purpose: a rank can only be granted from the machine holding
`elusion.db`, never over the network. Whatever replaces it should keep that
property. `owner` is not settable there at all - it comes from `ELUSION_OWNER`,
so no write to this table grants the top rank.

`gamedata.json` is generated by `src/tools/exportgamedata.gd` in the game repo
from the `.tres` resources. If the curves here disagree with the game, that file
is stale — re-run the exporter rather than editing it.

**THE EXPORTER DOES NOT WRITE TO THIS FOLDER.** It writes
`res://data/gamedata.json` inside the Godot project, and the server reads the
copy sitting next to `gamedata.py`. Running the export and then wondering why
nothing changed is the trap; the file has to be copied across afterwards, or
`ELUSION_GAMEDATA` pointed at the game repo's copy.

Two things depend on the copy being current in a way that is quiet when it is
not. `gamedata.regen_rate_for()` and `restore_for()` back the healing
reconciler, and both fall back to defaults when the fields are absent, so a
stale file makes the check measure against numbers nobody is keeping in step
rather than fail. `app.py` logs one warning at boot when the regen constants
are missing — that line is the tell.

## The wire rule

**Anything that creates, destroys or moves an item is a server endpoint.** The
client sends what it DID, never what it now HAS.

`POST /api/loot/take` is the model: it picks the item, writes `carry_items`
itself, deletes the bag entry in the same transaction and returns the resulting
inventory. The client renders the answer rather than computing it.

The test for a new endpoint: **could a malicious client profit by lying in this
request?** If yes, the decision is on the wrong side of the wire. "I fished"
is a fact about the player. "I caught a trout" is a decision, and decisions
belong here.

FISHING AND COOKING WERE BUILT THIS WAY AND IT COST NOTHING. The rod and bait
are checked server-side, the catch is rolled server-side, the XP is granted
against items the server itself consumed - and `PUT /api/character/skills` now
DROPS fishing and cooking from whatever the client sends, because a routine
client sync would otherwise overwrite a grant made seconds earlier. They are the
worked example for every skill that still needs this. Shops are the remaining
one. See `docs/inventoryauthority.md`.

`PUT /api/character/inventory` predated the rule and was brought under it in
two steps. First a ledger: `_report_unexplained_gains()` ran in SHADOW MODE -
logging `[LEDGER]` lines and refusing nothing - until the comparison had been
proven right against real play, and only then trimmed gains (the bank PUT got
the same treatment). Then the rule itself: a player's bag and bank are never
written whole any more, and every change is a one-cell route (ONE CELL AT A
TIME). The ledger functions went with it.

## Known gaps

- ~~Three of the six skills have no server-side XP grant.~~ **This is no longer
  a gap and has not been since `/api/skill/train` landed.** All six are granted
  server-side and `PUT /api/character/skills` drops every name it accepts, so a
  client claim earns nothing. It is struck through rather than deleted because
  the same stale fact was ALSO sitting in the comment above `MAX_SKILL_LEVEL`
  and in the README's findings table, and a list headed "Known gaps" is the
  worst place in the repository to leave one: a reader who checks anything here
  checks it here first. Defense, agility and magic were the hard three —
  defense trains on damage taken, agility on distance moved — and the answer was
  to have the client report raw activity and the server clamp it to a generous
  per-second ceiling times elapsed time, rather than to find an event that did
  not exist.
- The kill EVENT is asserted rather than verified. The server rolls the rewards
  and rate-limits the reports, so this caps the speed of the fraud, not its
  existence. It is now at least RECORDED - `kill_reports` logs every claim the
  server paid out, in the same transaction, and refused kills leave no row -
  and since 0.10.0 WATCHED: the books judge every death and killwatch.py
  matches every paid kill to them. Since 0.57.0 (step 2) the owner's receipts
  switch pays a kill only against the books' agreed death ("Kill receipts");
  with it off, a kill is paid on the game's word as before. What is left is
  the books' own source: they count from what the area's leader game says
  its monsters do. Step 3 (server-run monsters) closes that. The deepest open
  finding; see SECURITY_NOTES.md (E-3).
- `app.run()` is Flask's development server even with debug off. Right for local
  play, wrong for anything public; a real deployment needs a WSGI server, TLS,
  and `ELUSION_TRUSTED_PROXIES` set to match - see `client_ip()`.
- The Werkzeug debugger has ONE switch: `ELUSION_DEBUG=1`, local only.
  `FLASK_DEBUG` or `flask run --debugger` without it, or any debug flag with a
  proxy configured, makes app.py refuse to start; and a request that arrives
  through the interactive debugger anyway gets a 503 before any route runs.
  Keep all three in `debugger_refusal()` / `_refuse_under_unasked_debugger()`
  rather than adding a fourth check somewhere else. SECURITY_NOTES.md, E-4c.
- The owner panel's view button now has its endpoint: `GET /api/staff/user/
  <name>` behind `@require_role("mod")`. It returns rank, ban state, characters,
  grouped kill reports, a login summary and the staff history. IP ADDRESSES ARE
  GATED BY can_act_on(): a mod sees a player's addresses and not another mod's,
  and nobody sees the owner's - the count is always shown, the addresses only to
  someone who could act. The owner panel calls it now (ownerpanel.gd); results still print to the
  console rather than into the panel, which needs scene work.

## The bare address opens the website (5 Nov)

The owner opened `api.elusionrpg.com` in a browser and was told
`{"error":"Upgrade Required", ..., "your_build":0}`: the minimum-build gate
answering a browser, which sends no build, on a path nothing served. Now
`GET /` (switches/ `server_home()`) redirects 302 to `https://elusionrpg.com`
(`WEBSITE`), and `_refuse_outdated_client()` lets exactly `/` through - an
equality, not one more `_BUILD_EXEMPT` prefix, which would let every path
through. The game never asks for `/`. test_clientbuild.py ("the bare
address"), routes.lock.

## A mythic's sentence names a boss as one (7 Nov, game 0.134.3)

The owner's first mythic read "Tunacan found the Double Axe on Ice The Crowned
Beholder!": a boss's catalogue name ("Ice The Crowned Beholder") dropped into
the sentence as it is. kill/services.py `boss_in_a_sentence()` moves the "The"
to the front, lower case ("the Ice Crowned Beholder", "the Crowned Beholder");
a name with no "The" is left alone. And the sentence says "from", not "on":
"Tunacan found the Double Axe from the Ice Crowned Beholder!", "... from a Dark
Sprite!". test_packages.py ("a boss in the sentence"), test_quality.py,
test_equipment.py.

## Signs the owner writes in the game (5 Dec, game 0.186.0)

The town's words used to live in elusion.tscn, so changing one meant a new
build. Now the server keeps them: table `world_signs` (id, area, x, y, body,
created_at, updated_at, updated_by), in world/schema.py.

- `GET /api/world/signs?area=<id>` (any signed-in player): `{area, signs: [{id,
  x, y, text}], v}`. An area not in gamedata is a 400.
- `POST /api/world/signs` `{area, x, y, text}`, `PUT /api/world/signs/<id>`
  (`text` and/or `x`,`y`), `POST /api/world/signs/<id>/remove`: owner and
  co-owners only (`require_owner`), a bare 404 to anyone else. Each writes a
  staff action of kind `"sign"` (placed / new words / moved to / took away),
  with the words, newlines shown as " / ".
- Limits (world/services.py `sign_words()` / `sign_spot()`): 200 letters, 5
  lines, no control characters, 50 signs an area, a spot within 100,000 of
  the origin. The game also refuses letters its font cannot draw.
- Version: each write bumps the server_settings row `world_signs`; the
  broadcast poll carries it as part `"signs"`, and a game that sees a new
  number asks for its area's signs again (within ~10 s for everyone).
- Starting signs: `STARTING_SIGNS` (the four tutorial signs and the tax
  board) are put in ONCE by init_db, marked by the server_settings row
  `world_signs_seeded`. Taking them all away does not bring them back.
- Tests: test_signs.py (SG-1..8), test_schema.py (the seeded rows are set
  aside in S-2), test_packages.py, routes.lock.

Also in game 0.186.0 (presence.py):
- `EFFECTS` takes `"down"`: a player down in a Forge party, drawn
  see-through on every screen. A state with an effect the server does not
  know is refused whole, so this ships before the game.
- `ATTACK_KINDS` ends with `"heat"`: how hot a tank's fire dome is now,
  from the tank (ox, oy) to the dome (tx, ty), 0 to 255 in the flags, a few
  a second while it heats - so its colour is the same on every screen. Kept
  last so every game's list keeps its order. test_presence.py.


## Time played, and the account's day (8 Dec, game 0.189.0)

The owner: "what if players want to know when they created their acc how long
they have been playing also". The package `playtime/` (schema, services,
data, routes, as playerstats/ is built):
- Tables (playtime/schema.py): `play_time` (user_id PK, seconds, beat_at) and
  `hero_play_time` (user_id, slot, seconds; PK user_id+slot).
- Counted from the broadcast poll, the heartbeat: `playtime.count_beat()`
  adds the seconds since the ACCOUNT's last beat - all of a gap up to
  `PLAY_GAP_MOST` (45, the same line as ONLINE_WINDOW_SECONDS), none past
  it, none for a first beat - to the account and to the slot the poll names
  (`slot=`). A `_poll_part` of its own ("playtime"), so a failure never costs
  the heartbeat. Beats close together count the clock once. The game never
  says how long it played. Nothing before this version can be counted.
- `GET /api/account/time` (any signed-in player, their own): `{created_at,
  played, heroes: {"<slot>": seconds}, now}`; heroes lists only slots that
  hold a character now. created_at is the users row's own.
- Emptied with the account (accountdelete/data.py OWN_TABLES) and a
  character's with the character (saves/data.py `drop()`): the next character
  in that slot starts at nothing; the account keeps its total.
- Tests: test_playtime.py (PT-1..7), test_packages.py (bare app, P-3t),
  test_schema.json (made with --write-fixture), routes.lock.
