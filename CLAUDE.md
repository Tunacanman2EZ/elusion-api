# Working on the Elusion API

The Flask server behind Elusion RPG, a Godot game in its own repository. The
server owns what a game must not be trusted with: levels, XP, gold, every loot
roll, the bag and the bank. These rules are for any AI working here.

The full record of what this server learned is in `docs/guide/`. It is over a
quarter of a megabyte: **search it, never read it whole.** The table at the end
says where to look. A comment that says `CLAUDE.md, "Some heading"` means the
section of that name in `docs/guide/`.

**Read [SECURITY.md](SECURITY.md) first** if you touch sign-in, ranks, the
economy or chat moderation. `test_security_doc.py` holds it to the code.

## 1. Working with the owner

- He designs, directs and plays the game; the AI writes the code. Use plain
  words and short replies, with at most one question in each.
- Plan first. Build after he says yes. Work in small steps.
- **He commits and pushes. An AI never does.**
- Say what you checked, what you only read and what is a guess.
- The same approach failed twice? Stop and say so.

## 2. Before you change anything

1. **Re-read the file right before you edit it.** Old copies have silently
   undone finished work here.
2. Search `docs/guide/` for the area you are touching.
3. Find every caller, and **every other branch that reaches the same state.**
   Two buttons on one screen once did the same job, and only one was fixed.
4. If a request or a reply changes shape, change `docs/apicontract.md` in the
   game's repository first, then both sides.
5. Fix the cause, in the file where it lives. One logical change at a time.

## 3. Where code goes

- `app.py` is the core: its tables, the migrations, the gates, and one
  `register()` call for each area. New features do not go in it.
- A feature is a folder: `routes.py` (the route and its refusals), `services.py`
  (plain arithmetic), `data.py` (the SQL) and `schema.py` if it has tables.
- **A package never imports `app.py`.** It is handed what it needs by
  `register()`. Something defined later is handed in as a lookup (`lambda:`).
- `presence.py` is a second process: who stands where, and whose game runs the
  monsters. It shares only the database.
- `CODEMAP.md` lists every route and function. It is generated: run
  `.\venv\Scripts\python.exe codemap.py` after a change, never edit it.

## 4. The server decides

- **The game sends what it did, never what it now has.** Anything that creates,
  destroys or moves an item is a server route. `POST /api/loot/take` is the
  model.
- The test for a new route: **could a player gain by lying in this request?**
  Then the decision is on the wrong side.
- Put `g.user["id"]` in the SQL itself. "Not yours" and "does not exist" get the
  same 404. Better still, don't let the game name the row at all.
- **404** when their rank doesn't let them in at all, with no reason given.
  **403** when they are allowed in but asked for too much, with the reason.
  **401** is only for sign-in, and doesn't always mean the session is dead.
- A changed bag or bank goes one cell at a time, and the reply is the whole grid.
- Gold that is made or destroyed goes through `gold_delta()`, so the ledger
  always agrees with the purses. A transfer, like a bank deposit or a trade, moves
  both sides in one transaction and writes no ledger row.
- Anything a player gains by predicting uses `random.SystemRandom()`.

## 5. The database

- **`CREATE TABLE IF NOT EXISTS` does nothing to a table that exists.** A changed
  table needs a migration, and a test that starts from the old shape. 151 tests
  once passed while the live server was broken.
- A package's new column goes in its `CREATE` and its `upgrade()`. Then run
  `test_schema.py --write-fixture` and read the difference.
- **Every POST, PUT, PATCH and DELETE takes the write lock before it reads.**
  Leave that alone. `@no_write_lock` is only for slow work, like hashing a
  password. A GET must never read, add up and write.
- A counter added today knows nothing about yesterday. If the past matters, work
  it out from the log.
- Before you delete a row, ask what still points at the thing, and who already
  has a copy.

## 6. Tests

- One suite: `.\venv\Scripts\python.exe test_economy.py`. All of them:
  `.\run_tests.ps1`. **The exit code is the answer**, not the printed total.
- Run the suites that cover the change, once. Ask before running all of them,
  unless the release is risky.
- For a bug, write the test first and **see it fail**. Never loosen a test to
  make it pass.
- A new suite keeps its databases in `testdir.PATH` and its servers on port 0.
  `test_isolation.py` fails one that doesn't.
- Work expected numbers out from the curve, or check that the total before
  equals the total after. Don't type in 180 HP.
- Never write down how many tests or suites there are. It goes out of date.

## 7. Traps that bite everywhere

- **A route that plainly exists answers 404?** An old server is still running on
  port 5000, or the route is below `app.run()`.
- **`init_db()` runs while the file is loading.** Helpers further down don't
  exist yet.
- **Nothing goes above `envfile.load()`** in `app.py` or `wsgi.py`. A new setting
  goes in `envfile.KNOWN` and `.env.example`.
- **JSON numbers from Godot are floats.** Turn them back when they arrive, and
  send whole numbers back.
- **`gamedata.json` is exported from the game, never edited.** The exporter
  writes to the game's folder; copy it here afterwards.
- **An "unexplained heal" in the log is a real finding:** a cheat, or a route
  that never told the server.
- **Check for `None`** before using what a lookup returned.
- **`.ps1` files are plain ASCII only.**

## 8. Looks wrong, but is on purpose

Don't "fix" these. The reasons are in `docs/guide/design-rules.md`.

- A status save with a level in it is accepted and the level ignored, not
  refused.
- An item id the server doesn't know is allowed, up to a limit.
- A wrong password and an unknown name get exactly the same answer.
- Kills are limited by a bucket that allows bursts, not by a gap between them.
- `/api/status` needs no sign-in.
- `set_role.py` talks to the database directly, so no rank can be given over the
  network. `owner` comes only from the server's settings.

## 9. Shipping

- When the game needs a new server, the server ships first.
- The live server is updated by `deploy/update_server.sh`, which puts the old
  code back if the new one doesn't come up. It never puts the database back.
- What a release changed goes in the right file in `docs/guide/`. Not here.

## 10. Never

- Never print, commit or copy passwords, keys, tokens, `.env` files, rows from
  `elusion.db` or the database itself. It holds real accounts.
- Never write the server's IP address anywhere. Use its domain name.
- Never aim `loadtest.py`, `swarm.py` or a test at the live server.

## 11. Working on X? Search Y

All in `docs/guide/`. `INDEX.md` there lists every section.

| Working on | Search |
|---|---|
| The original opening rules, the test runner | `how-to-work.md` |
| Migrations, start-up, locks, backups, JSON | `traps.md` |
| Refusal codes, the wire rule, known gaps | `design-rules.md` |
| What each file and test suite is for | `layout.md` |
| Ranks, bans, mutes, reports | `ranks-and-moderation.md` |
| Sign-in, tokens, Google, deleting accounts | `accounts.md` |
| Parties, voice, chat, name colours, guild history | `social.md` |
| Loot, gold, store, trades, gear, levels | `items-and-economy.md` |
| Giving items, rollback, damage meter, signs | `owner-tools.md` |
| `presence.py`, shared monsters, kill receipts | `multiplayer.md` |
| Difficulty, areas, events, teleports | `world.md` |
| Any minigame | `minigames.md` |
| Player stats, server health, the data guard | `stats-and-health.md` |
| Deploying, backups, running it live | `DEPLOY.md`, `RUNBOOK.md` |
