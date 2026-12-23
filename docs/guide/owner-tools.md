# Guide: owner tools

Covers giving items, rollback, the gifts ledger, the damage meter, signs.
Search this file for a heading; do not read it whole.

<!-- The sections below are moved word for word from CLAUDE.md (API, 23 Dec 2026). -->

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


