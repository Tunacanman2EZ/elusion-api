# Guide: minigames

Covers every minigame: runs a day, chests, receipts, parties, highscores.
Search this file for a heading; do not read it whole.

<!-- The sections below are moved word for word from CLAUDE.md (API, 23 Dec 2026). -->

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
  nothing and sets no best (since 23 Dec 2026: before that its score was
  kept, and as the points allowed grow with the time, a game left open for a
  month could claim 3,888,000,000,000 for the top ten). The answer: `gold`, `score` (believed),
  `best`, `new_best`, `held_back`, `status`.
- **The honest limit**: a modified game can say any score, but no more
  than 1,500,000 a second since its Go (the table's own bot, which aims
  every shot, made at most 1,141,820 a second over 60 ten-minute games), at
  most 3,000 gold a game, three games a day - and the day's allowance holds
  it first. The time holds the best score more than the gold: 3,000 gold is
  6,000,000 points, four seconds' worth. **What is left**: inside the three
  hours a modified game can still claim up to 16,200,000,000 for the top
  ten; banning the account takes it off (`data.NOT_BANNED`).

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

