# Guide: layout

Covers which file and which test suite is for what.
Search this file for a heading; do not read it whole.

<!-- The sections below are moved word for word from CLAUDE.md (API, 23 Dec 2026). -->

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

## The bare address opens the website (5 Nov)

The owner opened `api.elusionrpg.com` in a browser and was told
`{"error":"Upgrade Required", ..., "your_build":0}`: the minimum-build gate
answering a browser, which sends no build, on a path nothing served. Now
`GET /` (switches/ `server_home()`) redirects 302 to `https://elusionrpg.com`
(`WEBSITE`), and `_refuse_outdated_client()` lets exactly `/` through - an
equality, not one more `_BUILD_EXEMPT` prefix, which would let every path
through. The game never asks for `/`. test_clientbuild.py ("the bare
address"), routes.lock.

