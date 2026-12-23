# Guide: ranks and moderation

Covers owner, co-owner, dev, mod, player; bans, kicks, mutes, notes, reports.
Search this file for a heading; do not read it whole.

<!-- The sections below are moved word for word from CLAUDE.md (API, 23 Dec 2026). -->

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

