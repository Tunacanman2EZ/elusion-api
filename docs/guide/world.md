# Guide: world

Covers difficulty dials, the Big Field, stirring lands, the Swell, events, land insights, teleports.
Search this file for a heading; do not read it whole.

<!-- The sections below are moved word for word from CLAUDE.md (API, 23 Dec 2026). -->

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

