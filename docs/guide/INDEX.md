# Every section, by file

## how-to-work.md

- Working on the Elusion API (the original opening)
- How to work in here

## traps.md

- Traps
- CREATE TABLE IF NOT EXISTS does nothing to an existing table
- A counter added by migration starts at zero and looks broken
- A screen with two exits is two migrations, and only one got done
- Routes below app.run() never register
- init_db() runs at import time
- A setting read before the .env is a setting the .env cannot set
- A WAL database copied is a WAL database
- A whole-bag save built before another change undoes it
- A read before the first write is outside the transaction
- The heal check's clock is pools_at, not updated_at
- JSON has no integer type
- A lone surrogate is legal JSON and cannot be stored
- Use SystemRandom for anything a player benefits from predicting
- One rule, two validators
- Deleting the row that points at a thing is not deleting the thing
- A feed that can only grow cannot be moderated
- Tests that assert magic numbers rot

## design-rules.md

- Design rules that look wrong and are not
- Which refusal code, and why this file breaks the textbook
- Decided, not built: staff commands
- The wire rule
- Known gaps

## layout.md

- Layout
- The bare address opens the website (5 Nov)

## ranks-and-moderation.md

- Ranks
- Moderation
- A kick, a ban and a rollback say so (game 0.169.0)

## accounts.md

- Signing in: one game per account, and what the login screen is told
- Token lifecycle: bound, rotated, short for staff (game 0.44.0)
- A new character's starter potions (game 0.92.0)
- Deleting a character
- Staff logins take a code from their email
- A signup is not a spray
- Deleting your own account (game 0.90.0)
- Signing in with Google (game 0.101.0)

## social.md

- Parties (game 0.42.0)
- Party voice and reporting a player (game 0.43.0)
- Chat is one line, as typed, and a whisper finds you
- Chat: ignore, report, mute
- Name colours, and a guild's history

## items-and-economy.md

- Trades
- Trade gates: the owner's switch and the 48-hour hold
- Loot: the tier first, then the item
- Gold per kill: straight to the purse (game 0.191.0)
- The store sells iron to amethyst
- Quality rolls: the roll is in the id
- Gear bonuses: a character's maximum includes what it wears
- Levels: the curve is derived, never read back
- Attack XP: banked at the kill, with the class specialty
- The larder, the smith and the crown's ledger (game 0.74.0)
- A quicker game: regen, the curve, gold (game 0.118.0)
- A mythic's sentence names a boss as one (7 Nov, game 0.134.3)

## owner-tools.md

- The owner is the only item source
- Save history, rollback, and giving a player an item
- The gifts ledger: what the owner has given away
- The damage meter: every hit the books count, to an owner who asked (game 0.81.0)
- Signs the owner writes in the game (5 Dec, game 0.186.0)

## multiplayer.md

- A poll that always answers (game 0.134.6)
- A picture meets five readers (E-23, 14 Nov 2026)
- Seeing each other: presence.py, a second process
- Shared monsters: one game runs them, presence.py passes the notes
- Attacks and levers, and every step (game 0.19.0)
- A crowd of 128: swarm.py, and what it changed (game 0.76.0)
- The books on every monster: the server watches (0.10.0)
- Held to a walk: what others see of a step (0.157.0, off until switched on)
- Levers only from near (game 0.158.0)
- Kill receipts: the books decide what is paid (0.57.0)
- The kill record
- Bosses that scale: the books take a raised boss (game 0.80.0)
- Only what is near: each game is sent the players near it (game 0.89.0)

## world.md

- The difficulty countdown (game 0.194.0)
- The Crossroads' signs (server only, after game 0.193.0)
- The Big Field trimmed, one land an area (game 0.193.0)
- The difficulty dials: more of each, and tougher (game 0.192.0)
- The stirring lands (game 0.46.0)
- The Swell (game 0.97.1)
- The world's events, the second feature package (game 0.48.0)
- Guardrails, the dry run and the event report (game 0.49.0)
- The land insights, and the world's pick weighing new players (game 0.50.0)
- A teleport waits two minutes, for somebody online (game 0.93.4)

## minigames.md

- The Descent together (game 0.126.0)
- The Healer's Run with the party (game 0.105.0)
- The Endless for a party: an arena each, and the run between them (game 0.93.3)
- Slimes merge in a party: "mg" and "bg" (game 0.190.0)
- The Endless's receipts (game 0.159.0)
- The Mage's Stand together (game 0.161.0)
- Cut the Cloth together (game 0.161.0)
- Crownfall (game 0.162.0)
- The Beholder's Table (game 0.168.0)
- The Forge's receipts, and the Forge together (game 0.160.0)
- Minigames and their wait (game 0.93.3)
- The Endless's chest: an elite's loot, no XP, held to the run (game 0.93.4)
- The Healer's Run: three runs a day, its gold at Leave (game 0.99.0)
- The Forge: once a day, its fire sprites pay the chest, its best time kept (game 0.120.0)
- Cut the Cloth: three runs a day, gold for every round cleared (game 0.131.0)
- A day's minigame gold: one allowance an account (game 0.157.0)
- Every minigame's top ten (game 0.169.0)

## stats-and-health.md

- Player stats, and the first feature package (game 0.47.0)
- The server's health: the GM panel's Health tab (game 0.78.0)
- The data guard: the month held under the plan (game 0.79.0)
- Stability: a failed update undoes itself, and the games report what broke (game 0.88.0)
- Time played, and the account's day (8 Dec, game 0.189.0)
