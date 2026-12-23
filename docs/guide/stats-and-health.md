# Guide: stats and health

Covers player stats, feature packages, the Health tab, the data guard, failed updates, time played.
Search this file for a heading; do not read it whole.

<!-- The sections below are moved word for word from CLAUDE.md (API, 23 Dec 2026). -->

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
