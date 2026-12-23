# Guide: multiplayer

Covers presence.py, shared monsters, attacks, the books, kill receipts, crowds.
Search this file for a heading; do not read it whole.

<!-- The sections below are moved word for word from CLAUDE.md (API, 23 Dec 2026). -->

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

