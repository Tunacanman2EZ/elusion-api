# The Elusion API guide

Everything the server side of this project learned, moved word for word out of `CLAUDE.md`.

Find a section: `git grep -n "words from the heading" -- docs/guide`, then read only that section.

A comment in the code that says `CLAUDE.md, "Some heading"` means the section of that name here.

| File | Covers | Sections | Size |
|---|---|---|---|
| [how-to-work.md](how-to-work.md) | the original opening, the test runner, isolation, why no counts are written down | 2 | 5 KB |
| [traps.md](traps.md) | migrations, start-up order, the write lock, WAL backups, JSON, deleting shared things | 18 | 19 KB |
| [design-rules.md](design-rules.md) | things that look wrong on purpose, refusal codes, the wire rule, known gaps, staff commands not built | 5 | 14 KB |
| [layout.md](layout.md) | which file and which test suite is for what | 2 | 8 KB |
| [ranks-and-moderation.md](ranks-and-moderation.md) | owner, co-owner, dev, mod, player; bans, kicks, mutes, notes, reports | 3 | 15 KB |
| [accounts.md](accounts.md) | sign-in, tokens, staff codes, Google, new characters, deleting a character or account | 8 | 24 KB |
| [social.md](social.md) | parties, voice, chat, ignore and report, name colours, guild history | 5 | 12 KB |
| [items-and-economy.md](items-and-economy.md) | trades, loot, gold, the store, quality rolls, gear bonuses, levels, larder and smith | 12 | 34 KB |
| [owner-tools.md](owner-tools.md) | giving items, rollback, the gifts ledger, the damage meter, signs | 5 | 17 KB |
| [multiplayer.md](multiplayer.md) | presence.py, shared monsters, attacks, the books, kill receipts, crowds | 13 | 49 KB |
| [world.md](world.md) | difficulty dials, the Big Field, stirring lands, the Swell, events, land insights, teleports | 10 | 23 KB |
| [minigames.md](minigames.md) | every minigame: runs a day, chests, receipts, parties, highscores | 17 | 34 KB |
| [stats-and-health.md](stats-and-health.md) | player stats, feature packages, the Health tab, the data guard, failed updates, time played | 5 | 21 KB |
