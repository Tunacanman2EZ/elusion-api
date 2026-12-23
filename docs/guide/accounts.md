# Guide: accounts

Covers sign-in, tokens, staff codes, Google, new characters, deleting a character or account.
Search this file for a heading; do not read it whole.

<!-- The sections below are moved word for word from CLAUDE.md (API, 23 Dec 2026). -->

## Signing in: one game per account, and what the login screen is told

A sweep of the login screen against the real game found four things; each is
held by `test_accounts.py`.

- **One login at a time** (ONE LOGIN AT A TIME in app.py). A login that gets
  its token ends every other session on the account (`_end_other_sessions()`),
  and so does `POST /api/auth/resume`, which is what the game calls on boot
  with a remembered token - it gets a new token that ends when the old one
  would have. Two games on one account lost items: each held its own copy of
  the bag, and the bag write replaces the whole bag. The ended token's hash
  goes in `ended_sessions` for a day so `require_auth`'s 401 can carry
  `signed_in_elsewhere` - looked up only on a refusal, never on a request that
  works. **A test that needs two live sessions on one account inserts the
  second row by hand** (see `stray_session()` in `test_revocation.py`); a
  second login ends the first, and a check that keeps using the first token is
  reading 401s. That happened in three suites when this landed, and two of the
  checks were passing on the 401.
- **The miss that locks says so.** `_register_failed_login()` returns True on
  the miss that locks, and the login answers 429 at once instead of one more
  401. `_wait_words()` puts every wait in minutes.
- **No mail, no demand.** `needs_recovery_email()` is False when
  `mail_can_send()` is, and `POST /api/account/email` answers 503 instead of a
  200 "check that inbox" for a code that went nowhere. The 503 comes after the
  request's own checks (a malformed address is still 400, a wrong password
  still 401) and before anything is stored.
- **The game never registers from the sign-in button.** It used to on a 401,
  so a typo in your own name made a new account. `/api/auth/register` is
  called only by the "Create an account" form now, so its 409 means what it
  says.
- **A session is stored as its token's SHA-256** (`sessions.token_hash`,
  SECURITY_NOTES E-21, day 2). The game holds the token; the database holds
  nothing that logs anyone in. `_token_hash()` is the one function, defined
  above `init_db()` because the migration that hashed the old rows runs at
  import. **Any query that finds a session by its token hashes it first**, and a
  test that puts a session in the table by hand inserts the hash, not the token
  (every suite that does was changed with it). A query that compares the raw
  token finds nothing and fails quietly, as a 401 or a heartbeat that stamps no
  row - the five ways this was broken on purpose all looked like that.

## Token lifecycle: bound, rotated, short for staff (game 0.44.0)

Students reviewing the project named one missing defence: "token-lifecycle
hardening through rotation, short lifetime, binding, revocation, and secure
storage". TOKEN LIFECYCLE in app.py is the answer; `test_tokens.py` (T-1 to
T-7) holds it, and `_test_token_lifecycle()` holds the game's half.

- **HARDENED is a session column, not a build check per request.** A login,
  register, resume or password change from build `HARDENED_BUILD` (6) or
  later that sends `X-Elusion-Install` is stored `hardened = 1` with the id's
  hash (`login_hardening()`). Only those sessions are held to the rules below,
  so a build-5 game and every older suite work exactly as before.
- **Binding.** `user_for_token()` asks `_hardened_session_holds()`: a hardened
  token without its own install hash is theft. `_end_for_theft()` ends every
  session and trusted device of the account, records each as `why='stolen'` in
  `ended_sessions`, and logs `[SECURITY] token theft suspected` with the name,
  the address and the reason - never a token or a hash.
- **Rotation.** `/resume` already swapped the token; `_end_other_sessions()`
  now records the replaced one as `why='rotated'` with its install hash.
  `_ended_refusal()` reads it on a 401: from the same copy of the game it is
  `signed_in_elsewhere`; from any other it is theft.
- **Short life for staff.** A hardened mod-or-above session is capped at
  `STAFF_TOKEN_TTL` (12 h) when issued, and ended (`why='staff'`,
  `staff_session_ended`) after `STAFF_IDLE_SECONDS` (30 min) since its last
  heartbeat. Resuming keeps the cap; it never stretches it.
- **Step-up.** `@require_fresh_password` (below `@require_auth` and the
  rank's decorator, since it reads `g.user`) on ranks,
  bans and unbans, gold, levels, skills, grants, rollback and the four server
  switches: a hardened session whose `confirmed_at` is older than
  `STEP_UP_SECONDS` (15 min) gets 403 `confirm_password`. A login with the
  password sets `confirmed_at`; a resume does not. `POST /api/auth/confirm`
  answers 403 on a wrong password - never 401, which the game reads as signed
  out - and `CONFIRM_MAX_MISSES` (5) misses on one session is theft. **A new
  route that moves gold, items or rank gets the decorator**, and the T-5 list
  in `test_tokens.py` gets the path.
- **The switch is the minimum build.** Until the owner sets it to 6 nothing is
  enforced against an old game. At 6, `user_for_token()` ends every unhardened
  session the next time it is shown (`why='old'`, `old_login`): otherwise a
  token copied last week would live out its thirty days with a made-up build
  number, and a `/resume` with it would bind a fresh token to the thief's copy.
  Every player signs in once more.
- **HSTS** on every `https` answer (`_security_headers()`); a local `http` run
  gets none. The game refuses an `http://` server that is not this computer
  (api.gd, `is_this_computer()`).
- **A test that builds a hardened session sends both headers on every call.**
  One request without `X-Elusion-Install` is theft and ends the account's
  sessions, so the next check reads 401s - `game()` in `test_tokens.py` is the
  helper.

## A new character's starter potions (game 0.92.0)

The owner's first five minutes, walked: a level 1 character left town with
nothing to drink. A slot's FIRST character now starts with potions on its
first hotbar keys - `saves/services.STARTER_POTIONS` (5 Tiny Health) on key
1, and `STARTER_MANA` (5 Tiny Mana) on key 2 for `STARTER_MANA_CLASSES` - every
class since 28 Oct (it was mage and healer; the owner's testers said "no mana
potions", and the warrior's slash wave and the tank's dynamite spend mana too).

- **Written by carry/'s `starter_keys()`**, handed to saves/ as
  `give_starter`: the one place anything is put on a hotbar key, and only for
  a character the save route has just made, whose keys nobody has chosen. Onto
  empty keys only, each held to the item's stack; an id the catalogue does not
  know is passed over. No ledger: items carry no money.
- **Only a slot's first character.** `saves/data.ever_deleted()`: a slot with a
  `character_deletions` row gets none, so deleting and making again does not
  mint potions (to sell at the shop). The newest CHARACTER_DELETIONS_KEPT per
  account are kept, and the slot's own deletion is always among the newest.
- **The save that made it answers `inventory`**, the whole carry, so the
  game shows the potions at once (it made the character with an empty bag of
  its own). No other save answers it.
- **`ELUSION_STARTER_KIT=off`** gives a new character an empty bag, as before
  (`starter_kit_on()` in app.py, read each time). **testdir.py sets it off for
  every suite**: dozens of checks count a new character's cells, written when
  it had none. test_chardelete's CD-8 turns it on and holds the kit, the
  answer, the second save, the remade slot (sabotage-caught: the guard taken
  out) and the switch.
- **Deploy order: either.** An older game ignores the answer's bag and sees
  the potions at its next sign-in; this game against an older server gets no
  bag and nothing changes.

## Deleting a character

`POST /api/character/delete` (DELETING A CHARACTER in app.py,
`test_chardelete.py`). Four fixed slots, one per class, and on day 1 no way to
start a class again.

- **The character's rows, not the account's.** Its save, `carry_items`,
  `skills`, `consume_grants` and `loot_bags` (their items cascade). The bank,
  lusions, friends and guild belong to the account and stay.
- **The purse goes through `gold_delta()`** under `character-deleted`, before
  the save row goes. The gold lives in `saves`, so a bare DELETE would take it
  out of the supply with no burn row - the note on `gold_ledger` in the schema
  says the same about deleting a user.
- **`confirm` must be the character's name**, any case. The game asks for it
  typed; the server checks it again, so a stale button or a replayed request
  cannot take a character.
- **Not while an open trade names it**, from either side (409). Running that
  trade afterwards would move items to and from rows that are gone.
- **A copy is kept** in `character_deletions` - the save row, bag and skills as
  JSON - the newest `CHARACTER_DELETIONS_KEPT` (10) per account, pruned on
  write. A restore is a decision made by hand, not a route.
- **A stale save cannot bring it back.** `PUT /api/character/inventory` answers
  404 for a slot with no save, and a character made again is a new row at
  level 1 with full pools; a player's bag sent over it is ignored, like any
  player's whole-bag write.
- **`parse_slot()` refuses a fractional slot now.** `int(1.5)` is 1, so
  "delete slot 1.5" deleted slot 1. 1.0 is still slot 1, because Godot sends
  every number as a float.
- **Fixed while here:** `/api/character/respawn` named `MAX_SLOTS`, which does
  not exist, so a bad slot there was a 500. pyflakes finds that class of bug in
  one command; it found only this one. CD-7 now sends a bad slot to every
  character route.

## Staff logins take a code from their email

A staff name is public: the owner's crown, the MOD and DEV badges, the players
list. So everyone knows whose password is worth guessing, and the lockout only
slows guessing down. For a mod, dev or the owner **with a confirmed recovery
address**, a correct password answers **202** with no token and emails a
six-digit code; the same login sent with `"code"` gets the token. STAFF LOGIN
CODES in app.py, `test_staffcode.py`.

- **The code is the reset machinery**: `_store_code()` / `_consume_code()`
  under purpose `staff-login` - hashed, 15 minutes, five misses burn it. A
  reset or verify code does not open a login.
- **A wrong code is 400, never 401.** The game reads a 401 as "Wrong name or
  password", and the password was right - a 401 here would send a staff member
  off to retype it over a mistyped code.
- **A wrong code counts toward the account lockout**, and the streak clears
  only on a login that gets its token. It used to clear on a correct password,
  which is the first half of every code attempt, so guessing codes would never
  have locked anything.
- **Nothing is sent before the password and the ban check pass.** A wrong
  password is the same 401 as a player's; a banned mod gets the ban.
- **At most one new code a minute**, so a leaked password cannot flood the inbox.
  Sending no code asks for a new one.
- **The step stands aside, and says so, when there is nowhere to send a code**:
  no confirmed address, no mail on the server (`mail_can_send()`), or
  `ELUSION_STAFF_LOGIN_CODES=off`. Refusing would lock the owner out of their
  own server. The answer carries `staff_unprotected`, the game tells the player
  once, and the boot log says which. DEPLOY.md has the way back in.
- `code-sent` and `bad-code` are logged to `login_attempts` but are not on
  `THROTTLE_EVIDENCE_REASONS`: the account lockout already bounds code guessing,
  and the per-address rule is for sprays.
- **Once per computer, not once per login** (TRUSTED DEVICES). The owner's
  own complaint the first day he had codes: every sign-in was a trip to the
  inbox. A login that got in with a code answers with a `device_token`; the
  game keeps it (`user://devices.cfg`, apart from the session) and sends it as
  `device`, and a staff login carrying a live one needs no code. Stored as a
  hash, 30 days (`TRUSTED_DEVICE_DAYS`, not sliding), the newest
  `TRUSTED_DEVICES_KEPT` per account, and only at the rank it was trusted at:
  compared with `role_for()`, so a promotion or demotion by any route - the
  staff desk, `set_role.py`, `ELUSION_OWNER` - asks again without any of them
  having to revoke anything. A password change, a recovery reset and
  `/api/auth/logout-all` forget every computer (`_forget_devices()`).

## A signup is not a spray

The client has no "create account" form - it logs in and registers only after
the 401 - so every new account starts with a `no-such-user` row, which is
throttle evidence. Six signups behind one address inside `IP_WINDOW_SECONDS`
tripped `IP_MAX_USERNAMES` and locked that address out of logging in for
`IP_LOCKOUT_SECONDS`: a household, a school, a carrier's NAT - or everyone, if
this runs behind a proxy with `ELUSION_TRUSTED_PROXIES` at 0.

`register()` relabels **that name's** `no-such-user` rows from **that address**
inside the window to `signup-first-login`, which is not on
`THROTTLE_EVIDENCE_REASONS`. Relabelled, not deleted: the log keeps them. A
spray of names that never become accounts, or of wrong passwords against real
ones, still counts - `test_throttle.py`, "A SIGNUP IS NOT A SPRAY".

**The maintenance notice keeps its countdown.** `post_broadcast()` trims to
`MAX_BROADCAST_LENGTH`, so a long owner message used to push "(closing in 60s
- ...)" off the end; the message gives way now, with an ellipsis.
`test_maintenance.py`.

## Deleting your own account (game 0.90.0)

The owner, of a database diagram (every table, Chen notation) that showed no
way to remove an account: "lets fix all of those". Nothing in the server had
ever removed a user row; before launch players will ask, and some privacy laws
give them the right. `accountdelete/` (routes, services, data), POST
/api/account/delete, Options > Account > Delete account... in the game.

- **The row stays, emptied.** A bare `DELETE FROM users` would cascade through
  two things that are other people's: a finished trade (the other player's
  record - a moderator reads it when somebody says they were scammed) and the
  gold and lusion ledgers (the supply's history). So every row that is the
  player's is deleted (`data.OWN_TABLES`, then saves, accounts, friends and
  ignores and party invitations both ways, their sign-in record), and the users
  row keeps its id, its creation time and `services.stand_in_name()`: "deleted
  player #12" - unique, and outside USERNAME_PATTERN, so nobody can sign up as
  it - with `password_hash` '!' (no password matches it), no address, and
  `users.deleted_at` set. The old name is free again.
- **The money first**, through `gold_delta()`, `bank_gold_delta()` and
  `lusion_delta()` under `account-deleted`, so `gold_supply()` still balances.
- **Kept, with the name taken out**: the staff log (and one `account_deleted`
  line, in the moderation group, saying what was burned), chat reports, the
  owner's gifts ledger and the guild's history. Their chat lines are taken off
  every screen (a `chat_deletions` row each, as a mod's delete) and out of the
  table; a picture only they put up goes, one somebody else also put up stays.
- **The guild and the party are left as leaving leaves them**: the last one
  out takes the guild; a party goes on with exactly one leader (parties/'s
  `fix()`).
- **Asked three times**: the name typed (400), the password (401, counted as a
  failed login, as the email route counts one), and the game's second press.
  Refused while an open trade names them (409), while they lead a guild with
  others in it (409: hand it on, as leaving asks), and for the owner and the
  co-owners (403). The write lock is taken: the burns read then move balances.
- **Signed out everywhere**: sessions, ended sessions, trusted devices and
  presence tickets go, so presence.py drops the socket on its next sweep.
- **The two tables with no foreign keys have them now** (`chat/schema.py`):
  `ignores` (both sides) and `chat_image_holders` (the picture and the
  account), ON DELETE CASCADE. SQLite cannot add a foreign key to a table that
  exists, so `_with_foreign_keys()` rebuilds one made before, once, keeping
  every row whose ends exist. The diagram had them as the only "who links to
  whom" tables the database did not hold to their accounts.
- **A restored backup does not bring it back** (14 Nov; the owner: "lets fix
  issues in security"). Backups still hold a deleted account, so each
  deletion is also a line - id, the second it was made, when it went, no
  name - in `<database>.deleted` beside the database (services.py, THE LIST
  THAT OUTLIVES A RESTORE), written and fsynced before the deletion commits.
  register() answers `again(db, now)`, and app.py runs it as a server starts
  (DELETED AGAIN AFTER A RESTORE, just above ENTRY POINT - it needs every
  package's helpers): a cheap look on a connection of its own, and only when
  somebody listed is whole again a POST's context, so get_db() takes the
  write lock. The same `erase()` as the route, with an open trade called off
  and a guild it led handed to its longest member first (the route refuses
  both; a backup can hold them). A line matches only the row made at that
  second, and users.id is AUTOINCREMENT, so it can never empty anybody else.
  `backup_db.py` copies the list into the backup folder each night
  (`elusion-deleted-accounts.txt`); DEPLOY.md says to put it back beside a
  database restored on a new machine. The limit left: a copy restored
  without the list, or read by hand.
- test_accountdelete.py (AD-1 to AD-5; six sabotages caught: no gold burn, no
  password check, the staff log keeping the name, sessions kept, a bare DELETE
  of the row, the party not fixed; and three for the restore: the list never
  written, a line matching another account's row, a guild left leaderless);
  test_deploy.py (the list copied with the backups); test_packages.py (the
  refusals on a bare app).

## Signing in with Google (game 0.101.0)

A player: "Google account to play or I am not registering". The owner: "lets
do it because i agree i can still use my key for admin stuff". The
googlesignin/ package; the plan is the commit folder's GOOGLE_SIGNIN_PLAN.txt.

- **One road for every game.** Google cannot run inside Godot, so the game
  asks `POST /api/auth/google/start` for a code (bound to its install id,
  `X-Elusion-Install`, required), opens `GET /api/auth/google/page?c=CODE` in
  the web browser - our page with Google's button and a short check code the
  game shows too - and asks `POST /api/auth/google/poll` every two seconds.
  The page hands Google's ID token to `POST /api/auth/google/finish`. Done:
  the poll answers exactly as `/login` does (`via: "google"`, `needs_email`
  false), or `needs_name`, and `POST /api/auth/google/register` makes the
  account with the name picked.
- **Google's token is checked here** (services.verify_id_token(), google-auth's
  `jwt.decode`): Google's published keys (fetched from Google and kept as long
  as Google says, `fetch_certs` the suite's door), our Client ID as the
  audience, not run out, Google's issuer, `email_verified`. Checked BEFORE
  `get_db()`, so the key fetch never holds the write lock.
- **The setting**: `ELUSION_GOOGLE_CLIENT_ID`, read on every call. Not a
  secret (every page shows it), and the flow uses no client secret. Unset or
  not a Client ID: every route answers 503 "not set up", the page says so.
- **Every gate the password login has** is handed in, not copied: bans (the
  ban and its reason), the closed server, one login at a time, the session
  bound to the computer and hardened as a login is, the address and computer
  recorded, and for a new account both throttles and both ban-evasion checks.
- **One Google account, one game account** (`google_accounts.sub` UNIQUE): a
  banned player cannot make another with the same Google account.
- **Staff (game 0.103.0)** - the owner: "add sync to google on settings hub in
  game so when i click sign in with google it just signs me in no password
  needed". A mod, dev, co-owner or the owner may link Google in Options (the
  link route's `require_fresh_password` is the password). Signing in with it
  then needs a TRUSTED COMPUTER: the game sends every device token it holds
  (`devices`, at most `DEVICES_MOST`) with its poll, and `sign_in()` asks
  app.py's `_google_trusted_computer()` (auth/'s trusted_devices, in date, at
  the rank held now); none is 403 `STAFF_NEW_COMPUTER`. The session is
  issued `staff=True` (short) and NOT confirmed, so every
  `require_fresh_password` route asks the password first. Staff are still
  never offered by email (`STAFF_LINK_FIRST` when only staff has it), and no
  Google sign-up may take a staff name (`services.staff_name()`).
- **A new account made with Google** has the timing stand-in hash as its
  password (its password was never kept, and a login against it costs the
  same scrypt as any) and Google's verified email as its confirmed recovery
  address, so "Forgot password" can give it one. It stays linked
  (`made_with_google`); unlinking is for an account that also has a password.
- **Linking** (`/api/account/google/link`, `require_fresh_password`) runs the
  same road with purpose `link`; an account with no confirmed address takes
  Google's. `GET /api/account/google` says linked, the masked email,
  `made_with_google`, `available` and `staff` (the game hides the row for staff).
- **An account already there** (the owner: "also need to look for existing
  accounts"): with no account for that Google account, the poll's
  `needs_name` answer carries `found` - the names of accounts whose recovery
  email is CONFIRMED and is Google's verified email (any case; not staff,
  deleted or linked; four at most, `data.accounts_with_email()`).
  `POST /api/auth/google/claim {code, username}` links one of those and signs
  in through the same `sign_in()` as the poll (a banned one gets its ban). An
  email only a staff account has is refused with `STAFF_REFUSED` (403, the
  code spent) instead of asking a name - the owner, signed in with Google as
  the GM: "it should know". The
  reach is "Forgot password"'s: whoever reads that inbox. A name taken at
  register says to sign in with the password and link Google in Options
  (`services.NAME_TAKEN`). The page shows "Back to the game" when done and
  closes itself when the game's own tab opened it (`goBack()`).
- **Deleting an account** takes `google_accounts` and `google_codes` with it
  (accountdelete/'s OWN_TABLES), so that Google account may make a new one.
- **The page** sends `Referrer-Policy: strict-origin-when-cross-origin` (Google's
  button needs the origin; the app's default is no-referrer) and `no-store`;
  X-Frame-Options stays DENY. Authorized JavaScript origins in Google Cloud:
  `https://api.elusionrpg.com`, `https://play.elusionrpg.com`, and for testing
  `http://localhost`, `http://localhost:5000` (a local 127.0.0.1 is said as
  localhost - Google allows http only there).
- **The browser's two pages pass the minimum build** (`_BUILD_EXEMPT` in
  app.py): the page and finish are opened by the player's web browser, which
  sends no build, so the minimum-build gate answered the live sign-in page 426
  "too old to connect" the first time it was tried. start, poll and register -
  the game's - stay gated. GS-10.
- **Deploy**: `google-auth` is in requirements.txt (the update script installs
  it), then the Client ID in `/etc/elusion/elusion.env` and a restart. Server
  first: an older server 404s the game's Google button, which says so.

`test_googlesignin.py` GS-1 to GS-9 (a stand-in Google key signs the tokens,
so the real check runs); SECURITY.md invariant 40; test_packages (a bare app),
test_tokens (the two routes that ask for the password), test_ownership (the
codes' prune and their own updates), routes.lock.

