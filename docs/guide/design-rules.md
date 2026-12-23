# Guide: design rules

Covers things that look wrong on purpose, refusal codes, the wire rule, known gaps, staff commands not built.
Search this file for a heading; do not read it whole.

<!-- The sections below are moved word for word from CLAUDE.md (API, 23 Dec 2026). -->

## Design rules that look wrong and are not

- **Server-owned stats are ignored, not refused.** `PUT /api/player/status`
  silently drops `level`, `xp`, `xp_to_next` and the three maxima, and names
  them in an `ignored` array. A 400 would break every honest client, because the
  client sends its whole status block and has no way to know which fields the
  server has taken ownership of since it was written.
- **A pet is stored only when held.** `/api/save` keeps an `active_pet_id`
  only when the character's carry or the account's bank has it
  (`_owns_item()`); otherwise it clears the field and names it in `ignored`.
  Still no list of pets, for the reason below. Decided on day 1; it used to
  store any string, so a modified client could walk out a pet it never won.
- **Item ids are not whitelisted.** Validating them against a list would mean
  every new item in the game needs a matching server deploy. Unknown ids are
  bounded by `QUANTITY_CEILING` instead; known ones by their own `max_stack`.
  The one exception is an id with a quality roll in it (`~`): a staff grant
  of one that is not a real roll is refused, because every other route would
  read it as nothing.
- **Every query scopes on `g.user["id"]` in the SQL itself**, rather than
  fetching and then checking ownership. "Not yours" and "does not exist" return
  the same 404, so there is nothing to learn by asking. (That last clause is the
  half that usually survives broken: a route that finds the row, sees it is
  somebody else's and answers 403 has fixed the write and kept the oracle —
  the attacker now enumerates ids by 403-versus-404.)
- **Better still, where it is available: do not let the client name the row.**
  Not one trade route accepts a `trade_id` — every one calls trade/'s
  `find_open(db, g.user["id"])` and works on what comes back. An
  ownership bug needs an id to tamper with, and these routes have none to offer.
  A check can be forgotten on the route added next month; a missing parameter
  cannot. `POST /api/staff/gold` is the same idea: owner-only and *still* unable
  to name another account. So is `POST /api/staff/level` (day 2, so the owner
  can test level 22 gear): it sets the caller's own character, does what a
  level-up does to XP, maxima and pools, records the refill as a level-up
  grant, and logs a `level` line; `test_ownership.py` O-7 holds it. And
  `POST /api/staff/skill` (6 Oct, "full control of my stats ... so i can do
  more testing"): one skill or `"all"` (`STAFF_SKILL_ORDER`, held to
  `VALID_SKILLS`) set to a level 1-`MAX_SKILL_LEVEL` with no XP into it, on the
  caller's own character, with a `skill` line in the log; O-8 holds it.
- **`GET /api/chat/image/<image_id>` is served only to someone who could see
  it** (chat/'s `may_see_image()`): a line the caller could read shows it,
  by `can_read_row()` (app.py's `_can_read_chat_row()`); or the caller
  uploaded those bytes
  (`chat_image_holders`, not `created_by`, which only remembers the first of
  two uploaders of one file); or a mod is judging a report of it. Whisper,
  friends and guild lines get their own copy under a random id
  (chat/data.py `private_copy()`), and `/api/chat/send` refuses an id the sender could
  not see. World pictures keep the content id, SHA-256 of the bytes, and
  `test_ownership.py` O-3 still pins that it is 64 hex and the hash of what is
  served. Drop a picture with `drop_image()` (chat/data.py), never a bare DELETE, so its
  holders go with it.
- **Login and unknown-username return byte-identical 401s.** A distinguishable
  answer turns the route into a username enumerator. There is a test asserting
  the two responses are equal.
- **Kill rate limiting is a token bucket, not a minimum gap.** Real combat is
  bursty — an AoE or a splitting slime produces several kills in one frame — and
  a minimum gap can never allow a burst no matter how it is tuned. 50 capacity,
  refilling at 5/second.
- **Gold is a separate endpoint from bank items.** Storing an item is a
  one-sided write the server cannot verify. Gold is a transfer, and the server
  holds both balances, so it can check the move is possible and the total is
  conserved. Folding them together would throw that away for one fewer route.
- **`/api/status` has no auth.** The login screen needs to ask "are you there?"
  before anyone has logged in, and a 401 is not an answer to that question.

## Which refusal code, and why this file breaks the textbook

The textbook is four sentences: authentication is who is asking, authorization is
what they may do, 401 means authentication failed, 403 means authorization
failed. This file obeys the first two and deliberately breaks the third, and a
first read makes it look inconsistent — fifteen `403`s and twelve `404`s that are
plainly authorization refusals. There is one rule underneath, and every one of
those twenty-seven already follows it:

> **The gate that decides whether the route is yours answers 404.
> The check on what you asked for, inside a route already yours, answers 403.**

Read it as a question about the caller: **does their own rank already admit them
here?**

- **No** → the refusal would *be* the disclosure. A 403 confirms the route
  exists and that you are not allowed to use it, which tells someone exactly
  where to push. So it is a 404 and it says nothing: `"Not found."`, no rank
  named. This is `require_role`, `require_owner`, the guild officer/leader
  pre-checks, and owner-only guild naming.
- **Yes** → they are already inside, so the refusal tells them nothing they did
  not know, and it may as well say why. `"A mod may ban for at most 30 days."`
  is useful and leaks nothing, **because only a mod can read it.**

That is why `/api/staff/ban` answers **404 to a player** and **403 to a mod who
asked for a permanent one**. Same route, same gate, different question. Every
403 in the file is a check on an *argument*: permanent vs temporary, which rank,
everyone vs one player, level, class, bait, a fishing rod.

The one 403 that is not about an argument is the **ban at login**, and it is
deliberate twice over: it runs *after* the password check, so the route cannot be
used to find out who is banned, and it includes the reason, because a banned
player has every right to know and silence reads as the game being broken.

**The 401s have no exceptions at all.** All eight are authentication: three are a
token that resolved against a row since deleted (identity can no longer be
established — late, but still authentication), the rest are a password that did
not match. Which produces the fact the **client** depends on:

> **A 401 is not a verdict on the session.**

`/api/auth/password` and `/api/account/email` both require the *current*
password and answer 401 when it is wrong, while the token stays perfectly live —
a valid token is not proof of identity when the token may be the stolen thing. So
a client that signs people out on any 401 signs them out for typos.
`characterhud.gd::_on_unauthorized_seen()` asks `heartbeat()` instead of
deciding, and `test_refusals.py` F-3 is what that handler is standing on.

**`test_refusals.py` enforces all of this, 80 checks.** F-1 does not have a list
of staff routes typed into it — it reads them off `_elusion_min_role`, the same
tags `/api/staff/powers` reports from, so a route added without a rank decorator
fails the suite instead of quietly working for everyone. Sabotage-proven: turn
`require_role`'s 404 into a 403, let the 404 explain itself, add an ungated
`/api/staff/` route, split the login 401, or drop sessions on a wrong current
password, and it fails.

## Decided, not built: staff commands

**Put the required rank on the command definition, not in the handler.** A
registry of (name, minimum rank, function) gives one place to audit who can do
what, lets help list only what the caller can use, and means adding a command
cannot silently forget the gate. Handlers that each guard themselves are how one
ends up ungated.

**Sort commands by reversibility, not by seniority.** The question is not
whether the person is trusted - the rank already answered that. It is whether
the command can create value from nothing or remove a person. `/who`,
`/inspect`, `/teleport` observe or move and delegate fine. `/give`, `/setlevel`,
`/ban` mint items, XP or absences.

**Item spawning is gated on the SERVER, not on a rank.** The danger is the live
economy, not the person. `/give` should not exist on the production build even
for the owner - an environment flag for a test server, the same trick as
`ELUSION_OWNER`. A rank you hold is a rank you can use at 2am.

*Half of this is built (6 Oct 2026):* no rank below the owner can create an
item - see "The owner is the only item source". The environment flag that
would take it from the owner on production is not; the owner tests on the live
server, and chose to keep the tool there.

**Staff-created danger a player did not choose cannot take anything.** This is
the fairness rule, and it is specific to this game: `gameover.gd` clears carry
items and gold on death, so a boss dropped on top of a town is a staff member
spending players' money on their own entertainment. `EnemyData` already has
`grants_rewards` for an enemy that must not pay out; the symmetric flag is one
that must not charge either.

Danger a player walked INTO can take and give normally. Consent is the whole
difference, which makes an announced portal the right mechanic rather than a
summon - stepping through is the consent, and it sorts the audience for free.

## The wire rule

**Anything that creates, destroys or moves an item is a server endpoint.** The
client sends what it DID, never what it now HAS.

`POST /api/loot/take` is the model: it picks the item, writes `carry_items`
itself, deletes the bag entry in the same transaction and returns the resulting
inventory. The client renders the answer rather than computing it.

The test for a new endpoint: **could a malicious client profit by lying in this
request?** If yes, the decision is on the wrong side of the wire. "I fished"
is a fact about the player. "I caught a trout" is a decision, and decisions
belong here.

FISHING AND COOKING WERE BUILT THIS WAY AND IT COST NOTHING. The rod and bait
are checked server-side, the catch is rolled server-side, the XP is granted
against items the server itself consumed - and `PUT /api/character/skills` now
DROPS fishing and cooking from whatever the client sends, because a routine
client sync would otherwise overwrite a grant made seconds earlier. They are the
worked example for every skill that still needs this. Shops are the remaining
one. See `docs/inventoryauthority.md`.

`PUT /api/character/inventory` predated the rule and was brought under it in
two steps. First a ledger: `_report_unexplained_gains()` ran in SHADOW MODE -
logging `[LEDGER]` lines and refusing nothing - until the comparison had been
proven right against real play, and only then trimmed gains (the bank PUT got
the same treatment). Then the rule itself: a player's bag and bank are never
written whole any more, and every change is a one-cell route (ONE CELL AT A
TIME). The ledger functions went with it.

## Known gaps

- ~~Three of the six skills have no server-side XP grant.~~ **This is no longer
  a gap and has not been since `/api/skill/train` landed.** All six are granted
  server-side and `PUT /api/character/skills` drops every name it accepts, so a
  client claim earns nothing. It is struck through rather than deleted because
  the same stale fact was ALSO sitting in the comment above `MAX_SKILL_LEVEL`
  and in the README's findings table, and a list headed "Known gaps" is the
  worst place in the repository to leave one: a reader who checks anything here
  checks it here first. Defense, agility and magic were the hard three —
  defense trains on damage taken, agility on distance moved — and the answer was
  to have the client report raw activity and the server clamp it to a generous
  per-second ceiling times elapsed time, rather than to find an event that did
  not exist.
- The kill EVENT is asserted rather than verified. The server rolls the rewards
  and rate-limits the reports, so this caps the speed of the fraud, not its
  existence. It is now at least RECORDED - `kill_reports` logs every claim the
  server paid out, in the same transaction, and refused kills leave no row -
  and since 0.10.0 WATCHED: the books judge every death and killwatch.py
  matches every paid kill to them. Since 0.57.0 (step 2) the owner's receipts
  switch pays a kill only against the books' agreed death ("Kill receipts");
  with it off, a kill is paid on the game's word as before. What is left is
  the books' own source: they count from what the area's leader game says
  its monsters do. Step 3 (server-run monsters) closes that. The deepest open
  finding; see SECURITY_NOTES.md (E-3).
- `app.run()` is Flask's development server even with debug off. Right for local
  play, wrong for anything public; a real deployment needs a WSGI server, TLS,
  and `ELUSION_TRUSTED_PROXIES` set to match - see `client_ip()`.
- The Werkzeug debugger has ONE switch: `ELUSION_DEBUG=1`, local only.
  `FLASK_DEBUG` or `flask run --debugger` without it, or any debug flag with a
  proxy configured, makes app.py refuse to start; and a request that arrives
  through the interactive debugger anyway gets a 503 before any route runs.
  Keep all three in `debugger_refusal()` / `_refuse_under_unasked_debugger()`
  rather than adding a fourth check somewhere else. SECURITY_NOTES.md, E-4c.
- The owner panel's view button now has its endpoint: `GET /api/staff/user/
  <name>` behind `@require_role("mod")`. It returns rank, ban state, characters,
  grouped kill reports, a login summary and the staff history. IP ADDRESSES ARE
  GATED BY can_act_on(): a mod sees a player's addresses and not another mod's,
  and nobody sees the owner's - the count is always shown, the addresses only to
  someone who could act. The owner panel calls it now (ownerpanel.gd); results still print to the
  console rather than into the panel, which needs scene work.

