# Security model — Elusion RPG

One page. Every claim below is either a structural truth or names the test that
holds it, and the test is the authority:

> **If this page and the tests disagree, the page is wrong. Trust the tests.**

`test_security_doc.py` enforces that literally — it reads this file, and fails if
a suite named here does not exist or a check quoted here is not in it.

---

## The premise

**The player's machine is hostile. The client is a claim, not a source of truth.**

The attacker is not a stranger at the port; that door is shut. It is a
**logged-in player running a modified client** — a real account, a valid token,
both obtained legitimately. The question is never "can somebody get in", it is
**"how much can a real player lie to the server about what happened in the
game."** Anything the client computes, the player can forge. The only facts that
are true are the ones the server establishes or checks, and security is the list
of which claims it verifies.

---

## Actors and trust

Role definitions, the ladder and how the owner is named: [the guide → Ranks](docs/guide/ranks-and-moderation.md#ranks).

| Actor | Can, by design | Is **not** trusted with |
|---|---|---|
| **Anonymous** | `GET /api/status`, register, log in | Any state at all. Three routes, and `/api/status` exists because a login screen has to ask "are you there?" before anyone has logged in |
| **Logged-in player** | Move, chat, save, and *request* loot, trades, purchases, revives, cooking, fishing, a minigame's Go and its pay — each as a claim the server re-derives | Their own level, XP, stat maxima, loot rolls, gold totals, lusion totals, any of the six skills, a minigame's pay past what its day and its time allow, or any row that is not theirs |
| **Mod** | Kick, ban up to 30 days, mute up to a day, take a chat line down, read and close chat reports, read the staff user list, the moderation log and linked accounts, write staff-only notes and warnings | Banning at or above their own rank, banning permanently, granting a rank at or above their own, touching the economy — including creating any item, which since 6 Oct 2026 no rank below the owner can do (`test_security.py` E-1, `test_api.py` STAFF GRANTS) |
| **Dev** | Everything a mod can, plus permanent bans, longer mutes, teleporting a player, reading economy supply | Granting dev or owner, moving the whole server, minting gold, the metrics endpoint |
| **Co-owner** (0.21.0) | Everything the owner can — the GM panel, items, gold, levels (theirs and a player's), the save history, the server switches — while the owner's co-owner switch is on. Every gift goes in the gifts ledger under their name | Anything done to the owner's account (moderating, ranking, giving to, levelling, reading the history of or rolling it back), throwing their own switch, or being named anywhere a request can write: `ELUSION_CO_OWNERS` is an environment variable like the owner's. Off, they are the rank their row says (`test_coowner.py`) |
| **Owner** | Everything, incl. broadcast, maintenance, metrics and the server's health, moving everyone, test fixtures on their own characters (gold, level, skill levels, any item), giving any player an item or a level, and putting a player's character back to a snapshot — with a co-owner while the switch is on, the only accounts that can create an item or undo a character. The only one who lets a co-owner in | Being stored anywhere. `ELUSION_OWNER` is an environment variable, so no request writes it and no database backup carries it |
| **The server** | Owns level, XP, derived maxima, loot rolls and loot bag contents, and every backpack and bank cell; sole author of the gold and lusion ledgers | Knowing whether the client is honest, or whether the IP it sees is the player's. Both are assumed false |

One cell is deliberately weaker than it looks, and it is covered under
[Honest limits](#honest-limits): the server does **not** own kill *events*.

---

## Invariants

Every promise here is anchored. The first three are structural — they cannot
rot because there is nothing to change.

(This line used to give a count, and the count was wrong twice: "Ten" after
there were thirteen, then "Twenty-one" after there were twenty-three. That is
the small version of exactly the failure this page exists to avoid, so the
number is gone, by the same rule CLAUDE.md gives for check counts.)

**Structural**

1. **The client IP is untrusted.** It is used for throttling and ban-evasion
   hints only, never for identity or authorisation, and `ProxyFix` means it is
   whatever a proxy said it was.
2. **`Api.role` on the client hides buttons; it never refuses anything.** It is
   client memory set from a login response, so a patched build sets it to
   `owner` and gains nothing. `require_role()` and `require_owner()` are what
   refuse.
3. **The owner is not a row.** There is no write that produces the top rank, and
   `role_for()` consults the environment before the column, so a `users.role`
   column edited by hand to `'owner'` grants nothing.
   → Held by: `test_revocation.py` — "owner cannot be granted through the API"

**Held by a test**

4. **Gold and lusions are server-owned.** Balances change only from events the
   server itself recorded; a client-sent total is dropped, and the ledger is held
   to its invariant so nothing is minted by a purchase or a trade.
   → Held by: `test_economy.py` — "injected gold is reported as drift", "nothing was minted by a purchase"
5. **A backpack or a bank changes only when the server changes it.** Every
   change a player makes is its own request - a drag is a move, the bin is a
   discard, a pile of coins is cashed - carried out on the server's cells and
   answered with the grid, and refused (409, with the grid) when the game's
   picture was out of date. A player's whole-bag write is answered and ignored,
   so a fabricated bag writes nothing, and neither does a fabricated loss.
   → Held by: `test_security.py` — "but nothing in it is written", "a player's empty bag write destroys nothing"
   → and: `test_bagmoves.py` — "a move naming the wrong item is a 409", "onto the same stackable item it merges up to the stack limit", "THE LEDGER STILL BALANCES: every gold minted is gold somebody holds"
   → and in the game: `src/tools/testrunner.gd` — `_test_the_bag_is_the_servers()`
6. **All six skills are server-owned.** `PUT /api/character/skills` drops every
   skill name it accepts, so a client claim earns nothing.
   → Held by: `test_gathering.py` — "every skill the route accepts is a skill it drops"
7. **A ban ends every session, on every device, at once.** The sessions are
   deleted in the same transaction that sets the ban, and the ban is checked
   again on every request in case one survives.
   → Held by: `test_revocation.py` — "every device is refused on its next request"
8. **A demotion needs no revocation.** The rank is a join, not a claim in the
   token, so one UPDATE is effective on the demoted account's very next request
   with no session destroyed.
   → Held by: `test_revocation.py` — "the SAME token now reports mod, on the very next request"
9. **The rank ladder is hidden: a staff route answers 404, never 403.** A 403
   confirms the route exists and that you are not allowed to use it. Every
   `/api/staff/` route must carry a rank decorator, so the one added next month
   fails the suite rather than quietly working for everybody.
   → Held by: `test_refusals.py` — "every /api/staff/ route carries a rank decorator"
10. **A 401 is not a verdict on the session.** Changing a password answers 401
    for a mistyped *current* password while the token stays live, so a client
    that signs people out on any 401 signs them out for typos.
    → Held by: `test_refusals.py` — "...and the token is still served afterwards"
11. **The login 401 enumerates nothing.** An unknown username and a wrong
    password return byte-identical bodies, and both pay the same scrypt cost so a
    stopwatch cannot tell them apart either.
    → Held by: `test_refusals.py` — "and the two answers are identical, body and all"
12. **No route lets you name somebody else's row.** Every id a client may send is
    scoped inside the query, so "not yours" and "does not exist" are the same
    404; and for every table carrying a `user_id`, every `UPDATE` and `DELETE`
    must scope on it or sit on a short allowlist with its reason written down.
    → Held by: `test_ownership.py` — "bob reading alice's bag by id is refused", "every write to a per-user table names the owner, or is on the allowlist"
13. **The highest-value rows accept no id at all.** Not one trade route takes a
    `trade_id`; every one resolves the trade from the caller. An ownership bug
    needs an id to tamper with.
    → Held by: `test_ownership.py` — "no trade route accepts a trade_id from the client"
14. **A picture is served only to someone who could see it.**
    `GET /api/chat/image/<id>` asks the chat read's own question — could the
    caller read a line showing this picture? — and otherwise answers only an
    account that uploaded those bytes, or staff judging a report of it. A
    whisper, friends or guild line gets its own copy under a random id, so a
    private picture never shares an id with a world one, and a player who
    leaves the guild or the friendship stops being served what was posted
    there. Refused is the same 404 as missing. The id is still 256 bits (the
    SHA-256 of the bytes, for a world picture), so it cannot be guessed either.
    → Held by: `test_ownership.py` — "bob, holding the id, is NOT served it - no line he can read shows it", "THE WHISPER CARRIES ITS OWN COPY, under a new id", "AND STOPS BEING SERVED HER FRIENDS' PICTURE - the id he kept is not a key", "THE ID IS THE SHA-256 OF THE BYTES SERVED"
15. **Delete means revoke, in chat.** Taking a line down removes it from the
    screens that already have it within one poll (~3s), and drops the picture
    from the store entirely once no remaining line shows it.
    → Held by: `test_ownership.py` — "a delete is now a revocation, not a hide", "bob hears about it even though his cursor is past it"
    → and in the game: `src/tools/testrunner.gd` — `_test_chat_deletions_reach_the_client()`
16. **A client cannot heal itself.** Every rise in hp, mana or stamina is
    measured against what regeneration plus server-issued grants could have
    produced and trimmed to it. **Both** exits from the death screen are server
    routes — `/api/character/revive` and `/api/character/respawn` — so the
    refill after dying is authorised rather than asserted, and the carried gold
    a death destroys goes through the ledger like every other burn.
    → Held by: `test_security.py` — "1 hp to full with no potion is logged"
    → and: `test_economy.py` — "the respawn explains the rise instead of it being clamped", "the loss is in the ledger under its own reason"
    → and in the game: `src/tools/testrunner.gd` — `_test_death_reaches_the_server()`
17. **A staff note is read only by staff who could act on its subject.** Notes
    and warnings are opinions about a person, kept for the next member of staff,
    and they are read under the rule that guards IP addresses — `can_act_on()`,
    strictly above. A mod never reads what was written about another mod, nobody
    reads what was written about themselves, and no route a player can reach
    reads the table at all. The rule is in the query, not applied after it, so a
    page of the log is always a full page.
    The same reach guards an account's trade history on the staff desk: out
    of reach reads exactly like an account that does not exist.
    → Held by: `test_moderation.py` — "a note about a mod is not read by another mod", "the account view does not carry notes to a mod who cannot act", "no route the player can reach carries a note about them"
    → and: `test_trades.py` — "so is one above the mod's reach, indistinguishably"
18. **A name's colour proves nothing; rank is a badge.** Every player, staff
    included, chooses the hue their name is drawn in, so a player can pick the
    owner's gold. What marks staff is the crown and the MOD / DEV badge, drawn
    from the `role` the server sends - never from anything a player sets.
    → Held by: `test_namecolour.py` — "the owner is still the owner - rank did not ride on the colour"
    → and in the game: `src/tools/testrunner.gd` — `_test_staff_panel()`
19. **Accept agrees to the offer that was on the screen, and nothing else.**
    Every change to either side of a trade moves its revision, and
    `POST /api/trade/confirm` must name the revision the client drew. The write
    is conditioned on it, so an offer swapped a moment before the click refuses
    the accept rather than executing it - the other side cannot turn "accept
    the sword" into "accept the stick" by being faster than a poll.
    → Held by: `test_trades.py` — "an accept for an offer that has since changed is refused", "an accept that names no revision is refused"
    → and in the game: `src/tools/testrunner.gd` — `_test_trades_reach_the_right_people()`
20. **A bag the server changed is never overwritten by a copy from before.**
    A trade changes the bags of two players and only one of them asked. Both
    characters are flagged in the trade's own transaction; until the new bag
    has been delivered, a whole-bag save from that client is refused with the
    bag the server holds, so what a trade gave cannot be deleted by the
    receiver's next ordinary save. (A current game sends no bag at all -
    invariant 5 - so this now guards a build from before that.)
    → Held by: `test_trades.py` — "a whole-bag save built before the trade is refused", "the sword he received survives it"
    → and in the game: `src/tools/testrunner.gd` — `_test_trades_reach_the_right_people()`
21. **A staff password alone opens nothing.** Staff names are public - the crown,
    the MOD and DEV badges - so theirs are the passwords worth guessing. For a
    mod, dev or the owner with a confirmed recovery address, a correct password
    answers 202 and emails a six-digit code, and only the code gets a token. A
    wrong code counts toward the account lockout like a wrong password, and the
    streak clears only on a login that gets its token. **Once per computer,
    not once per login:** a login that got in with a code is given a device
    token, kept as a hash, and the same computer sending it back needs no code
    for 30 days - until the account's rank changes, or a password change, a
    recovery reset or "log out everywhere". It is checked only after the
    password and the ban.
    → Held by: `test_staffcode.py` — "a correct owner password answers 202, not 200", "a wrong code is 400 - never 401, which the game would read as a wrong password", "a lockout's worth of wrong codes freezes the account, even for the right code", "the same computer logs in again with no code", "a promotion asks for a code again, on the same computer", "one account's device token opens nothing for another account"
    → and in the game: `src/tools/testrunner.gd` — `_test_staff_logins_take_a_code()`
22. **One login at a time.** A login that gets its token - or a game reopening
    a remembered one, which swaps its token - ends every other session the
    account holds, so two games can never write the same bag, and a stolen
    token dies the next time the owner signs in. Resuming keeps the login's end
    date, so a remembered login cannot renew itself forever. A wrong password,
    a ban or a staff code still owed ends nothing.
    → Held by: `test_accounts.py` — "the earlier session is refused", "game A's bag, from before all that, is refused", "and the remembered one - which another copy of the game would also be holding - is refused, saying why", "the login still ends when it would have: resuming does not renew it", "and that half-login signs nobody out"
    → and in the game: `src/tools/testrunner.gd` — `_test_one_game_per_account()`
23. **A report is only for a line you were shown.** Reporting takes a message
    id, and ids are sequential, so a report route that accepted any id would
    tell you which ones are other people's whispers. The line is checked
    against the same rules the chat read uses - a whisper only for the two in
    it, a friends line only for the author's friends, a guild line only for
    that guild - and anything else is the same 404 as a line that does not
    exist.
    → Held by: `test_chatsafety.py` — "a whisper between two other people is a 404 - you were never shown it", "a friends-channel line is a 404 to somebody who is not the author's friend", "  but the one it was said to can report it"
    → and in the game: `src/tools/testrunner.gd` — `_test_chat_safety_menu()`
24. **Two requests sent together cannot both spend the same thing.** Every
    POST, PUT, PATCH and DELETE takes the database's write lock before its
    first read and keeps it until the request ends (THE WRITE LOCK in app.py).
    Before this, a route read a balance, worked out the new one and wrote it
    back, and two requests arriving together both read the old one. So a loot
    cell taken twice at once paid twice, one potion drunk five times explained
    five heals, one purse deposited twice put the gold in the bank twice, and
    kills sent together lost each other's XP. The only write routes left out are
    nine that hash a password or fetch a picture, and the suite names them.
    **The lock is SQLite's** (`BEGIN IMMEDIATE`). A move to another database
    has to keep this promise with row locks or serialisable transactions,
    because Postgres, like most databases, does not make every write wait its
    turn by default. This suite, run against the new database, is how to know it
    did.
    → Held by: `test_concurrency.py` — "one take paid and the rest found nothing", "one drink went through", "one deposit was paid and the other refused", "every XP point the answers promised is stored", "the only ones left out are the slow ones named here"
25. **Ignoring someone stops them reaching you, and never stops staff.** An
    ignore hides their lines from you, old ones included, and refuses their
    whispers, friend requests and trades to you. Staff and the owner cannot be
    ignored, so a warning always arrives.
    → Held by: `test_chatsafety.py` — "bob's whisper to ann is refused", "bob cannot ask ann to be friends", "bob cannot open a trade with ann", "staff cannot be ignored"
    → and in the game: `src/tools/testrunner.gd` — `_test_chat_safety_menu()`
26. **A mute silences chat, not play, and only within reach.** A muted player
    cannot speak in world chat, whispers or their guild, and still plays. A mod
    can mute for at most a day and never another mod or the owner; a player can
    mute nobody.
    → Held by: `test_chatsafety.py` — "he still plays - a mute is not a ban", "a mod cannot mute for more than a day", "a mod cannot mute another mod", "a player cannot mute anybody"
27. **A copy of the database holds no working login.** Passwords are scrypt
    hashes, and every token that signs someone in - sessions, trusted devices,
    recovery and staff codes - is stored only as a hash, so a leaked
    `elusion.db` or a backup logs nobody in. Sessions stored before this rule
    were hashed in place, and the players holding them stayed signed in.
    → Held by: `test_accounts.py` — "and no cell anywhere in the table is a live token", "what a leak would hand over does not log anyone in (401)"
    → and: `test_api.py` — "and the stored token was replaced by its SHA-256", "so the player signed in before the update is still signed in"
28. **A ban follows the computer, not only the connection.** The game keeps a
    random install id and sends it with every login, registration and resume;
    a new account is refused from a computer a live-banned account has used,
    whatever address it comes from. Like the address check it is registration
    only (the sibling on the family computer keeps playing), it ends with the
    ban, a crowded public computer blocks nothing, and the id is kept only as a
    hash that no route returns.
    → Held by: `test_security.py` — "a banned computer cannot register from a brand-new address", "the sibling on the family computer still logs in", "one banned account cannot stop a library computer making accounts", "the server keeps the SHA-256 of the id, not the id"
    → and in the game: `src/tools/testrunner.gd` — `_test_install_id_is_kept_and_sent()`
29. **Only the owner (and a co-owner, while the owner's switch is on) can put
    a character back, put an item in somebody else's bag or set their level,
    and each is written down about the player.** The server keeps
    each character's last 20 snapshots - level, XP, purse, gear, pet, bag and
    skills, never the account's bank or lusions. A rollback restores one, moves
    the gold through the ledger so the supply still balances, takes a snapshot
    first so it can itself be undone, refuses a character in an open trade, and
    ends the player's sessions so their game reloads. A gift goes into the
    character they are playing, after a snapshot. Each is a line in the
    moderation log about the player. Everybody else gets the same bare 404 as a
    route that does not exist. **And it makes no second copies** (0.157.0):
    an item lost since the snapshot comes back only as far as it did not go
    to the account's bank, another of its characters, or another account in
    a trade - the snapshot keeps where else the account held each item, the
    rollback counts again - and the answer and the log say what was held
    back.
    → Held by: `test_rollback.py` — "  what went to the bank, to his mage and to another player does not: no second copies", "  what he used up or sold comes back (the purse goes back with a sale)", "the answer and the log say what was held back", "nobody below the owner reads, restores or gives - the same bare 404 as no route at all", "the supply balances after a rollback", "the bank is the account's and untouched", "the snapshot taken before a rollback is returned", "a character in an open trade is a 409", "every rollback of carol is a line about carol, and no refusal is", "the gift is a 'give' line about lena, by the owner"
    → and in the game: `src/tools/testrunner.gd` — `_test_give_and_save_history()`
30. **The server keeps its own count of every monster's health, and writes down
    what does not fit** (0.10.0, E3_SCOPE.md option C, step 1). `presence.py`
    reads every leader's world and every player's hit - the leader's own
    included - into `combatbook.py`'s books: each monster's health counted down
    from the catalogue's maximum, each hit held to the biggest hit and the damage
    a second that character could deal with what it holds and its skills, each
    spawn held to the area's map and its respawn time, each death judged AGREED,
    SHORT or NOT DUE, one row per player who hit it (`combat_kills`), and every
    hit, walk or spawn that did not fit counted in `combat_flags`.
    `killwatch.py` matches every paid kill to the books. **Nothing in play
    changes yet**: the relay is untouched and a kill is paid as before - this is
    the week that measures whether honest play ever trips a check.
    → Held by: `test_combatbook.py` — "then it is judged: agreed", "a monster the leader kills with no hits is SHORT, on the leader, with all its health left", "a hit bigger than the character could land is booked at the most it could", "hits faster than the character's rate are refused past the burst it may land", "one back before the area's respawn", "three thousand malformed world messages raise nothing"
    → and: `test_presence.py` P-8, `test_killwatch.py` "books:"
    → and in the game: `src/tools/testrunner.gd` — `_test_shared_monsters_keep_the_books()`, `_test_combat_bounds_match_the_game()`
31. **A co-owner is one only by name and switch, and never above the owner**
    (0.21.0). `ELUSION_CO_OWNERS` names who may be one, in the environment
    beside `ELUSION_OWNER`; the owner's switch says whether they are in now,
    and only the owner can throw it, so a co-owner can neither keep himself in
    nor put himself out. A server starts with the switch off, and off - or
    unreadable - the name is nothing: his next request is the rank his row
    says, with no signing out. The role route, the column's CHECK and
    `set_role.py` all refuse the rank. On, he still cannot moderate, rank,
    give to, level, read the history of or roll back the owner.
    → Held by: `test_coowner.py` — "a co-owner is a co-owner only by name AND switch: off, the name alone is nothing", "off, which is how a server starts, AllMind is the dev his row says", "the owner switches it on, and is told who it lets in", "a co-owner cannot kick, ban or rank the owner - the moderation 404", "the role route refuses it, and says where it comes from"
    → and in the game: `src/tools/testrunner.gd` — `_test_coowners_and_their_levels()`
32. **Every gift from the owner's tools is written down, with what it was
    worth** (0.20.0). A give to a player, a grant to the giver's own bag and
    gold put straight into a purse or bank each write one row of
    `owner_gifts`, in the gift's own transaction, with who gave it and what it
    was worth that day - so a refused gift writes nothing, and a price changed
    later rewrites nothing. The report is the owner's and a co-owner's alone;
    `giftwatch.py` reads the same rows from the database, read only. It is a
    record, not money: the gold supply is still the gold ledger's.
    → Held by: `test_gifts.py` — "a give of 999 Piles of Gold to a player is one row: gold, at what using them pays", "a full bag is a 409 and no row", "a grant by a dev is a 404 and no row", "a player, a mod and a dev all get the same bare 404", "a pile's price changed tomorrow does not rewrite what was given today", "the gold supply holds: the gifts ledger is a record, not money"
    → and in the game: `src/tools/testrunner.gd` — `_test_gifts_are_counted()`
33. **A login is bound to the copy of the game that made it, staff logins are
    short, and the most powerful routes want the password again** (0.44.0,
    TOKEN LIFECYCLE in app.py). A login or resume from game build 6 or later
    sends the game's install id with every request and is bound to its hash.
    The same token without it, or from another copy, is treated as stolen:
    every session and trusted computer on the account ends, the real game is
    told to sign in again and change the password if it was not them, and the
    server log says so - never with the token. A token replaced by a resume
    that comes back from another copy is theft too. A staff login lasts at most
    12 hours and ends after 30 minutes with no game using it. Ranks, bans,
    gold, levels, skills, items, rollback and the server's switches need the
    password typed in the last 15 minutes, and five wrong guesses on one
    session count as theft. HTTPS answers carry HSTS for a year, and the game
    sends nothing over plain http that leaves the computer. **It switches on
    with the minimum build**: until the owner sets it to 6 an older game's
    login is unbound, and at 6 every unbound login ends.
    → Held by: `test_tokens.py` — "THE SAME TOKEN WITHOUT ITS GAME - copied from a log, a clipboard, a crash dump - is refused as theft", "the replaced token from ANYWHERE ELSE is theft: somebody kept it", "a hardened staff login ends within STAFF_TOKEN_TTL (12 hours)", "a staff session with no game running it for half an hour is over, and says so", "fifteen minutes on, the token alone is not enough: 403, asking for the password", "CONFIRM_MAX_MISSES wrong guesses at the password on one session is theft: every session ends", "an HTTPS answer carries HSTS for a year", "once the minimum build is 6, an unbound login is over - whatever build it claims to come from", "  and no token, or its hash, in any line of it"
    → and in the game: `src/tools/testrunner.gd` — `_test_token_lifecycle()`
34. **The stirring lands are decided by the server, and a world that fails
    never makes the game harder** (0.46.0, THE STIRRING LANDS in app.py).
    Which land stirs, and the extra loot and XP a kill of its monsters pays,
    are the server's: the game is told the land on the broadcast poll and
    applies only the two numbers it is sent, to the hits its own player takes.
    Only the owner (and a co-owner while the switch is on) reads or changes
    the settings or stirs a land by hand, with the password again; to anyone
    else the routes are the same bare 404 as no route. A setting that cannot
    be read is off, anything else going wrong is "no land" while the poll
    still answers, and the game drops a stir a minute past its end. A
    stirring land's monsters are born with more health, and the combat books
    take their leader's word for that - but only more than the catalogue's,
    at most three times it, and only for a land that is stirring; less is
    flagged as ever.
    → Held by: `test_world.py` — "a row that cannot be read: OFF - a broken setting never makes the game harder", "nobody but the owner sees or changes it - the same bare 404 as no route", "  and both changes ask for the password again on a hardened session (STEP-UP)", "the table gone: no land, and the poll - the heartbeat - still answers", "the XP paid is the server's, with the stir in it", "  a water monster with more health while fire stirs: flagged, and counted at the catalogue's", "  and LESS than the catalogue's - the way a cheat would go - is flagged as ever"
    → and in the game: `src/tools/testrunner.gd` — `_test_stirring_lands()`
35. **The player stats only read, only the owner reads them, and they name
    nobody** (0.47.0, the playerstats/ package). `GET /api/server/stats` is
    require_owner - the same bare 404 to a player or a dev as no route - and
    its SQL layer holds no write at all. The report is counts, areas,
    monsters and classes: no username, address or character name. Staff, the
    owner and co-owners are left out of the numbers.
    → Held by: `test_stats.py` — "a player gets the same bare 404 as a route that does not exist", "a dev gets the same bare 404 as a route that does not exist", "data.py only reads: not one INSERT, UPDATE, DELETE, REPLACE, DROP, CREATE, ALTER or commit", "asking changes nothing", "the report names nobody: no username in it, so it can be shown or shared", "  the owner and the dev are not players: Ann and Bo are"
    → and in the game: `src/tools/testrunner.gd` — `_test_player_stats_window()`
36. **The world's events are the owner's to set, the server's to pay, and an
    event that fails costs nobody a kill** (0.48.0, the events/ package).
    Double XP, more loot or a land made to stir are scheduled and called off
    by the owner alone (a co-owner while the switch is on), with the
    password again; to anyone else those routes are the same bare 404 as no
    route. What is on travels on the broadcast poll for the game to show,
    but the XP and loot of a kill are paid at `/api/combat/kill` from the
    server's own table: the game sends no multiplier and none it sends is
    read. Two events of one kind at once give the bigger, never the product,
    and amounts are held to 1.25x-3x, an event to 1-72 hours, at most 60
    days ahead and 20 waiting. An events table that cannot be read, or a
    rule that throws, is "no event": the kill is paid and the poll answers.
    → Held by: `test_events.py` — "a player gets the same bare 404 from the owner's three", "a dev gets the same bare 404 from the owner's three", "the owner's two that change the world ask for the password again; reading does not", "a kill while Double Loot is on: twice the bag chance", "what a kill gets: the bigger of two XP events (not 3x); a land's own; the stirring land's; nothing before it starts", "an events table that cannot be read: the kill is paid, the poll answers, nothing is on", "  and a rule that throws, not just a missing table: the same - and the land still stirs"
    → and in the game: `src/tools/testrunner.gd` — `_test_world_events()`
37. **No kill is paid more than 3x XP, 3x loot, or 6x the two together,
    whatever is on** (0.49.0, the events/ package's guardrails). An event is
    refused when it is set if, with every event over it and the stirring
    land's own XP and loot as set then, any land's monsters could pass those
    ceilings at any moment it is on - said in words, nothing written, nobody
    told. And at the kill the whole scale, events and the stirring land
    together, is held to the same ceilings (loot giving way first), so
    raising the stirring lands after an event was set cannot pass them
    either. The dry run and the event report only read, and only the owner
    sees them: the same bare 404 to anyone else. Who was online is counted as
    numbers - everyone, and players - never names.
    → Held by: `test_events.py` — "Triple XP over Double Loot: refused, saying whose monsters, with what, and the ceilings", "Triple XP set over it: a 409 that says why - and nothing written, nobody told", "the stirring lands' loot raised to 3x after Double Loot was set: a kill is still paid 3x loot, not 6x", "a kill's whole pay is held to the ceilings, loot giving way first", "a player gets the same bare 404 from the dry run and the report", "a dev gets the same bare 404 from the dry run and the report", "  and neither asks for the password again - they only read"
    → and in the game: `src/tools/testrunner.gd` — `_test_event_report()`
38. **The land insights only read, only the owner reads them, and they name
    nobody** (0.50.0, the insights/ package). `GET /api/server/insights` is
    require_owner - the same bare 404 to a player or a dev as no route - and
    its SQL layer holds no write at all. It says counts per land: kills,
    players (the player rank; the owner, co-owners and staff left out), new
    players there now, when it last stirred or had an event, its busiest
    hour; and who is online by hour. No username, address or character name.
    → Held by: `test_insights.py` — "a player and a dev get the same bare 404 as no route", "data.py only reads: no INSERT, UPDATE, DELETE, REPLACE, DROP, CREATE, ALTER or commit", "  it only reads, so it asks for no password again", "  kills today and this week, and who played - players only, the owner and staff left out"
    → and in the game: `src/tools/testrunner.gd` — `_test_land_report()`
39. **Moving code opens no door** (16 Oct, ARCHITECTURE.md). As app.py's
    areas move into packages of their own, every route keeps its path,
    method and endpoint name, its login, the lowest rank it lets in, its ask
    for the password again and its write lock: `routes.lock` pins each, line
    by line, and a route the lock says needs a token is asked without one
    and must answer 401 - a package handed a decorator that only tags passes
    nothing. A change that is meant is written with `--write`, and the lock's
    diff is in the commit for anyone to read.
    → Held by: `test_routes.py` — "every one of the %d routes that needs a token answers 401 without one", "  and no path answers one method twice - the second rule would never be reached"
40. **Signing in with Google opens no door the password login keeps shut**
    (game 0.101.0, googlesignin/). Google's token is checked here, never
    trusted from the page: Google's signature, our Client ID, not run out,
    made by Google, an email Google verified. The code is the computer's
    that began it - another install cannot collect it - used once, and good
    for ten minutes. Every gate of the password login applies (bans, the
    closed server, one login at a time, the session bound to the computer,
    both ban-evasion checks for a new account), and one Google account is
    one game account. Staff (game 0.103.0) sign in with Google only once
    they linked it in Options with their password, only on a computer they
    already proved with the password and emailed code (a trusted computer,
    at their rank, in date), and that session is short and NOT confirmed:
    every admin power behind the step-up asks for the password first. No
    Google sign-up may take a staff name, and staff are never offered by
    email. An existing account is offered to a new Google account only when
    its recovery email is CONFIRMED and is the email Google verified - the
    reach "Forgot password" already gives whoever reads that inbox - and
    never a staff, deleted or already-linked account.
    → Held by: `test_googlesignin.py` — "  and the code is still waiting for a good one", "another computer cannot collect it - the same 404 as a code that never was", "  a computer not proved with the password and code - or proved at another rank, or run out - is refused", "  so an admin power asks for the password first (confirm_password), and bans nobody", "no Google sign-up may take the owner's name", "one Google account, one game account: it is never asked for a name again, and no second is made", "  a name not offered cannot be claimed: unconfirmed, staff, deleted, linked or made up (404)"
41. **A minigame pays only inside its day, at most its runs, and never more
    than the time since its Go allows** (game 0.93.3 to 0.131.0,
    minigames/). Going in is the day: one Go a day for the Endless and the
    Forge, three rolling runs for the Healer's Run and Cut the Cloth, per
    account whichever character - the owner skips the wait and is written
    all the same. A kill in the Endless or the Forge pays loot only (no XP,
    no level, no kill record, no bag) into that character's own chest, and
    only as many as the run's own schedule - gamedata.json, from the game's
    exporter - could have sent since the Go at the biggest party; a Forge
    sprite rolls its pet and mythic ten times rarer, one pet a Go. A run's
    gold (the Healer's Run's waves and bosses, the Cloth's rounds) is paid
    once, at Leave, for the caller's own run, believed only as far as its
    time allows; a run left too long pays nothing, a best time is never
    longer than since the Go. Every chest read and take is the caller's;
    the next Go empties it. **And all of it to one allowance a day** (14
    Nov): the runs' gold and the coins rolled into chests, every minigame
    and character together, at most `ELUSION_MINIGAME_GOLD_DAY` (100,000)
    an account in any 24 hours - a run past it paid what is left, a chest
    past it rolling its gear and no coins, the ledger line saying what was
    held back. The owner, who skips the waits, skips it too.
    → Held by: `test_minigames.py` — "  a 1,750 Cut the Cloth run after it - another minigame, the same day - is paid the 1,000 left", "a chest kill with the day full keeps its sword and none of its coins, and says what was held back", "  a day on, the allowance is whole again: the coins roll into the chest, and count", "a second Go inside the day is refused (409), with how long is left, in words", "the wait is the account's: one row per account and minigame, whichever character", "  loot only: no XP, no level, no kill record, no bag", "70 elites inside the first minute is all a run could have sent: the 71st is a 429, and pays nothing", "another account reads its own chest, never somebody else's, and cannot take from it", "  the most alive at the Go is all there could be: the next is a 429 that names them", "  one pet a Go: the first kill's is kept, the second kill is not let roll one", "the fourth inside the day is refused (409) with when the next one is, in words", "a run that says it reached the goal 30 seconds after its Go is believed only as far as the time allows", "  once: a second Leave for the same run is refused (409)", "refused: somebody else's run (404), a bad body (400), not logged in (401)", "a run left too long pays nothing (closed without Leave)", "a run that says it cleared 12 rounds 40 seconds after its Go is believed for 2", "  no run is believed longer than since your Go"
42. **Deleting your own account takes everything that was yours and nothing
    that is anybody else's** (game 0.90.0, accountdelete/). It asks three
    times - the name typed, the password (a wrong one counted as a failed
    login), the game's second press - and refuses the owner, an open trade
    and a guild led with others in it. Every row that was the player's
    goes; their gold and lusions are burned through the ledger, so the
    supply still adds up; their chat lines come off every screen; every
    session, trusted computer and presence ticket goes. The users row is
    kept, emptied - a stand-in name nobody can sign up as, no password, no
    address - because a bare delete would cascade through other people's
    trades and the ledgers, and the staff log keeps what was done, under the
    stand-in. **A restored backup does not bring it back** (14 Nov): each
    deletion is a line - id, the second the account was made, when it went;
    no name - in a list beside the database, and a server starting on a
    database where a listed account is whole again empties it again, the
    same way (app.py, DELETED AGAIN AFTER A RESTORE). A line matches only
    the row made at that second, and ids are never reused.
    → Held by: `test_accountdelete.py` — "  and it is a line on the list beside the database: its id and the second it was made", "a server started on it empties the account again: the name a stand-in, no password", "  its gold burned through the ledger, so the supply still adds up", "a line whose second does not match its row touches nobody"; `test_deploy.py` — "with a list of deleted accounts beside the database, the night copies it into the folder whole"; `test_accountdelete.py` — "the wrong password is a 401", "  counted as a failed login", "the owner's account cannot be deleted (403)", "an open trade naming them is a 409", "  and nothing was taken by any refusal", "THE ROW IS KEPT (a bare DELETE would cascade through other people's trades and the ledgers)", "  keeping only its id and a stand-in name - no password, no address, marked deleted", "THE SUPPLY STILL ADDS UP: what the ledger recorded is what purses and banks hold", "their chat line is taken off every screen (a deletion the feed carries)", "the staff log keeps what was done to them, under the stand-in"
43. **Who dealt what reaches only the owner, and only while the meter is
    open** (game 0.82.0 and on, presence.py's meter). The damage meter's
    report - every hit in a room, booked and claimed, deaths, health taken -
    is sent to an owner or a co-owner who opened it, for their own room
    alone, and nothing is even kept for a room nobody meters. A meter field
    a game sends that is out of bounds is dropped and the state kept.
    → Held by: `test_presence.py` — "a player who is not owner or co-owner cannot open it; 'on' must be true or false", "  only to those metering, each its own room: the plain player and the co-owner hear nothing", "  and a death or an event in a room nobody meters is not even kept", "shut: nothing sent, nothing metered", "a bad meter field is dropped and the state kept: health over its most, a total not whole"
44. **A game hears only the players near it, and a party's run only its
    party** (game 0.89.0, 0.93.3, 0.105.0, 0.126.0). Where somebody stands
    goes only to the games within a screen and a margin of them - their
    party wherever they are, staff everywhere - so a modified game cannot
    map a whole area's players. The Endless, the Healer's Run and the
    Descent seat each party in a room the server chooses from its own party
    rows and never names, so nobody walks into somebody else's run, and a
    run's messages pass only inside its own room.
    → Held by: `test_presence.py` — "two players far apart in one area are not drawn on each other's screens", "past far, it is taken off the other's screen with a leave, both ways", "staff see everyone (Go to finds them)", "party members see each other wherever they stand (the party window's health)", "two of a party playing the run share its room, the party's own; a stranger has one of their own", "two of a party in the Descent share its room, the party's own; a stranger has one of their own", "  never back to the leader, never to a game that does not speak it, never to another arena", "anywhere but a party's arena the run is nobody's business: dropped"
45. **A crowd cannot run up the month's bill** (game 0.79.0, THE DATA
    GUARD). presence.py counts what the machine sends every minute and
    tightens itself a level at a time - full, half, rooms of a crowd, alone
    - when the month's allowance would run out, and loosens again when it
    allows; spent, it is alone at once. So a flood of logins slows the game
    for everyone rather than costing money nobody has. That is a choice of
    availability for cost, and it is the owner's to turn off.
    → Held by: `test_presence.py` — "full: every step passed on; half: every other one", "crowd: GUARD_CROWD (%d) to a room, the next in a second room of the area", "alone: everyone seated in a room of their own - the earliest stays, the rest move", "the month's allowance spent: alone at once, whatever the clocks"
46. **The game's own error reports cannot fill the disk or name anyone**
    (clienterrors/). A logged-in game may report what broke; each report
    is held to a size, each account to a number of distinct errors a day,
    every message cut to one line, and old rows go. Only the owner reads
    them, and the owner's view names nobody.
    → Held by: `test_clienterrors.py` — "not a report is a 400, and no login a 401", "at most ERRORS_PER_POST a report; the rest dropped and said", "one account keeps at most ROWS_PER_DAY distinct errors a day - a broken build cannot fill the disk", "the message is one line: control characters gone, spaces folded, cut to WHAT_MOST", "a player gets the bare 404, no login the 401", "  and no name in it anywhere - not a player's, not the owner's"
47. **The economy's numbers are the owner's, and their bounds cannot mint**
    (game 0.74.0, economyrules/). The trade tax, the shop's prices and the
    materials' scales can be changed on the server without a new version -
    by the owner alone, with the password asked again on a hardened login,
    each change written down - and every number has a lowest and highest:
    the shop must always pay less than it charges, and the tax's floor is
    at least one gold, the laundering the floor exists to stop.
    → Held by: `test_economyrules.py` — "a player: the four numbers, and the bare 404 from the owner's table and its change", "  and her change is the owner's alone: the bare 404, nothing written", "  a change on a hardened login with a stale confirm asks for the password again, and writes nothing", "  out of bounds, either side, is refused saying them", "the shop must pay less than it charges: sell at or above price is refused, either way round", "  the tax's floor is whole gold, and at least 1 - a floor of 0 is the laundering the floor exists to stop"
48. **A picture a player sends meets five readers, on a patched Pillow**
    (E-23, 14 Nov 2026). Chat decodes an upload or a fetched link only as
    PNG, JPEG, GIF, WebP or BMP - the five the game sends - so no other
    reader Pillow carries (TIFF, EPS, MSP, FlashPix and dozens more) ever
    sees a player's bytes; and Pillow is pinned at 13.0.0, where the 42
    known flaws of 12.3.0 were fixed.
    → Held by: `test_chatrooms.py` — "the reader's list is the five the game sends", "and nothing else is read: TIFF, PCX, TGA, PPM, ICO, SGI, EPS all refused", "  and a TIFF sent to the upload route is a 400, nothing stored", "requirements.txt pins Pillow at 13.0.0 or later"
49. **One game cannot make the server send a flood** (E-26, 15 Nov 2026,
    A FLOOD IS NOT A CROWD). The two big messages the server copies to a
    room - a leader's monsters and a party's run - are held to bytes a
    second as well as messages, counted as the game sends them, before any
    copy, with more allowed only for each game that walks in, once a while
    each. Past it a message goes nowhere and is counted; nobody is closed.
    So one modified game leading a room costs what an honest crowd does,
    not the month's allowance in an evening.
    → Held by: `test_presence.py` — "a flood of sixty 60 KB worlds at once: only what the bytes allow is copied on", "  and the flooding game is not closed for it, only held", "a leader's honest world, ten a second, all reaches the room", "  a second game saying \"sync\" forty times buys the flooder one walk-in's allowance, not forty"
50. **A leader cannot fling the monsters about** (3 Dec 2026, MONSTERS MOVE
    AS MONSTERS CAN). Where a shared area's monsters stand is still the
    leader's word, but in an area with a map `combatbook.py` holds every move
    it says to how a monster could move: no faster than the fastest monster
    with its land's stir, twice over across three seconds; no single step a
    walk could not make; nothing more than a screen past the map's outermost
    spot. A move that does not fit is written down against the leader and is
    a strike, one a monster every three seconds at most, and three in ten
    minutes hand the area to the next game in line (LEAD STRIKES). A monster's
    walk begins where it was born, a scene reload and a new leader start it
    afresh, and a run's area, which has no map, is not judged.
    → Held by: `test_combatbook.py`, `test_presence.py` — "an honest walk at the fastest monster's stirred speed, delivered smoothly or ten at a time, is no strike", "walking a monster at three times that is a strike against the leader, and written down", "a teleport-sized step is a jump: a strike, and written down", "a monster put past the edge of the map is a strike, and written down", "a scene reload puts a monster back at its spot: no jump", "a new leader's first word on where a monster stands starts its walk afresh: no jump", "a run's area has no map, so its moves are not judged", "STRIKES_TO_LOSE strikes hand the lead to the next game in line, and everyone hears"

---

## Honest limits

No comforting lies. These are known, named and open.

- **Kill events are asserted, not proven** (E-3, the deepest one still open). The
  server rolls its own rewards, refuses reward-less enemies, rate-limits with a
  token bucket and caps kills at what the world's respawners can physically
  produce — that is a rate and content bound, not a proof. Since 0.10.0 the
  server **watches** the fight (invariant 30) and writes down every kill its
  own count does not back up. Since 0.57.0 it can **refuse** them too - the
  owner's receipts switch pays a kill only against the books' own count of
  that death (step 2, `test_receipts.py`). **It is on, since 25 October
  2026**, with the minimum build at 7: killwatch.py's `receipts:` line showed
  all 1,370 kills paid in the week before backed by the books. So a kill is no
  longer paid on the game's word. What is left open is narrower: a game alone in an area runs its monsters and reports its own hits, so a modified one can still invent a fight its character could really have fought - every hit inside that character's bounds (with their 1.5x slack), on a monster the map holds, at the area's respawn. That is
  paid, at no more than an honest player's best pace, and is what step 3
  (the server running the monsters) closes. A game whose presence link is down
  earns nothing while the switch is on, by design. If the switch is ever
  turned off, what a cheat mints is kept from spreading: the owner can switch
  trading off in one request, and a fresh mythic or Perfect find cannot be
  traded for 48 hours (`test_tradegates.py`). A game from before 0.10.0, or one
  whose presence link is down, is not seen by the books at all.
- **hp, mana and stamina are clamped, not verified** (E-9). Every rise is
  reconciled against what regeneration plus authorised potions could produce and
  trimmed past a 2.25× margin (3× until 14 Nov 2026, when a month of live logs
  showed honest play needing at most 1.72×). A bound, not a proof.
- **A new computer defeats ban evasion** (E-11). A new account is refused from
  an address or a computer holding a live ban, and staff see linked accounts
  rated strong or weak. But the install id is whatever the game sends:
  deleting its file, a second browser for the web build, or a modified game
  that sends a fresh id each time gets past it. It stops the VPN, not someone
  who knows where to look - the staff link view is still what catches them.
- **The binding is to what the game says it is, not to the computer.** The
  install id is a random file the game keeps, and a token is bound to the hash
  of whatever id comes with it. Malware that can read the session file can read
  `install.cfg` beside it, and send both. Binding stops a token copied from a
  log, a screenshot or a shared file; it does not stop somebody who already
  owns the computer. Proof of possession (a key the game never sends, signing
  each request) would, and is not built.
- **A patched client can ignore a 401 and keep drawing the world.** What it
  cannot do is **save, trade, loot, or report a kill the server will accept** —
  all four are authenticated server-side. The heartbeat fixes the honest client
  that simply never found out it had been kicked.
- **A staff account with no confirmed recovery address logs in on its password
  alone**, and so does every staff account while the server cannot send mail or
  `ELUSION_STAFF_LOGIN_CODES` is off. There is nowhere to send a code, and
  refusing would lock the owner out of their own server. The login answer says
  so (`staff_unprotected`), the game tells that player once, and the boot log
  says it for the server.
- **A staff member's own computer is trusted for 30 days once it has proved
  itself.** Somebody holding both the password and that computer (or the
  game's device file from it) logs in with no code. That is the trade for not
  asking on every login; a password change, a reset or "log out everywhere"
  withdraws the trust from every computer at once.
- **Per-account lockout reveals that a locked username exists** (E-5). Only a
  real row can be locked. That is the standard, accepted trade for per-account
  lockout and it is written down rather than pretended away.
- **`/register` answers "does this name exist" outright**, with 409 against 201,
  because a signup form has to say when a name is taken. `REGISTER_MAX_CONFLICTS`
  stops it being an unlimited oracle; it does not stop it being an oracle.
- **A picture lasts as long as a line showing it**, which is the chat's own 24
  hours, not until the store needs the room. And anyone who was shown it can
  keep a copy: deleting the line takes it off screens and off the server
  (invariant 15), not off somebody's disk.

- **Where somebody stands is whatever their game says.** The presence socket
  (`presence.py`) relays positions as games send them, so a modified game can
  stand inside a wall or hop across the area on other people's screens. Since
  0.10.0 the books write down a walk faster than the character can and a step
  the length of a teleport, and a hit from beyond any screen, but refuse none
  of them. Since 0.157.0 the server can hold every step it passes on to what
  the character could have walked (HELD TO A WALK, `test_presence.py` P-27):
  a hop is seen as a fast walk; staff, the party-only rooms, a staff
  teleport and the areas' own teleport pads are free. It ships off - `ELUSION_HOLD_MOVES` - until the books'
  flags (`killwatch.py --moves`) show honest play never jumps where no rule
  frees it. **It is on, since 14 November 2026**: the flags' two weeks were the
  town's teleport pad, now free, and staff moves, already free. It holds
  what others SEE, not walls, which the server has no map of. It
  cannot appear as somebody else, or show a rank, colour, guild or pet it does
  not hold - who a player is comes from the server's own rows, through a
  ticket tied to their login - and nothing over the socket deals damage or
  moves an item. Messages are size- and rate-limited, and an ended login ends
  the connection within seconds. Since game 0.19.0 the socket also carries
  pictures of attacks (`test_presence.py` P-9): the server checks each one's
  shape - a kind it knows, a start near where that player last stood, a
  target within reach - so a modified game can draw an attack that never
  happened, but a picture is never a hit, never reaches the books, and hurts
  nobody.
- **A lever is pulled by whoever stands at it, where it stands is the
  game's word.** Since game 0.19.0 a lever pulled is passed to everyone in the
  area and remembered for whoever walks in later. Since 0.158.0 the server
  takes a pull only from a player within `LEVER_REACH` (160 px) of that lever,
  by the spots the game's exporter writes (gamedata.json's `"levers"`), and a
  name that is no lever of that area is refused (`test_presence.py` P-28).
  With the walk check on, a game has to walk there first; with it off, a
  modified game can still claim to stand at a lever. Staff pull from
  anywhere. A gate moves nobody's health, bag or gold.
- **A co-owner is trusted like the owner, while the switch is on**
  (invariant 31). He can create items and gold, set levels and put
  characters back - the owner's powers, so the owner's risks, held by a
  person the owner chose rather than by a rule. What bounds it: only the
  owner lets him in, off takes effect on his next request, every gift is a
  row in the gifts ledger under his name and every give, level and rollback a
  line on the player's record, and he cannot touch the owner's own account.
- **Where the monsters in a shared area stand is whatever the area's leader
  says.** Since 0.7.0 one game - the area's leader, the sharing game that
  walked in first - runs the monsters for everyone there, and `presence.py`
  passes its messages on exactly as sent. **Since game 0.87.0 their health is
  not the leader's to say**: every game that says `"sh"` draws the server's
  own count (`test_presence.py` P-19, P-19b), the leader's monsters come down
  to it, and a monster the count brings to zero dies on every screen and is
  judged AGREED at once. So a modified leader can no longer heal a monster
  past the hits that landed or kill one they did not, and three deaths in ten
  minutes the count did not back, a monster back too soon, or one it keeps
  moving after the count killed it, hand the area to the next game in line.
  **Since 3 Dec 2026 its moves are held to how a monster could move**
  (invariant 50): a monster walked too quick, jumped or put off the map is a
  strike too. What it still can do: move the monsters strangely inside that
  - up to twice the fastest monster's speed, anywhere on the map - choose
  when they attack, set the game's own monsters on somebody, and bring one
  back early (which pays nothing and is a strike). It cannot reach anyone's health, bag, gold or
  kills: every game still builds each attack from its own copy of the monster,
  caps the few numbers the leader sends, and is paid only against the
  server's count (E-3). A game older than 0.87.0 still shows the leader's
  health.
- **In a party's run the run is the party's word** (the Endless 0.93.3,
  the Healer's Run 0.105.0, the Descent 0.126.0). Each party has a room of
  its own, chosen by the server from its own `party_members` rows - a game
  names only the area, so nobody can walk into another party's run
  (`test_presence.py` P-21, P-24, P-26, invariant 44). Inside it, the games
  pass the run between them (`"en"`): the leader's clock and its slimes, and
  everybody's hits on the swarm, checked for shape and size but not for
  truth, and nothing there is booked. So a modified game in your party can
  kill slimes it never hit, start or end the run, or - as the room's leader
  - set the elites' health. The swarm and the Descent pay nothing. What does
  pay is held apart from the party: an Endless elite or boss pays loot only,
  into the reporting player's own chest, held to the run's schedule since
  their own Go, and the Healer's Run pays each player their own run at
  Leave (invariant 41) - so a party member can spoil a run, never fill
  somebody's purse or chest past what their own day allows.
- **A minigame's result is the game's word, held to what its time allows**
  (invariant 41). The server does not watch a run. A modified game can
  report every Endless elite and boss the run's schedule allows inside its
  Go's day (about 1,400 elites and 7 bosses) and every Forge fire sprite of
  six whole runs; claim the Healer's Run's goal no sooner than its waves'
  time - 20,000 gold a run, three runs, 60,000 a day; claim 30 rounds of Cut
  the Cloth no faster than 15 seconds a round - 24,250 a run, 72,750 a day;
  claim every Crownfall map from its start no faster than 40 seconds a map -
  270,810 a run, 812,430 a day (game 0.165.0, all seven kingdoms); and a
  Forge
  best time as long as
  it has been in. Since 14 Nov the gold is
  held to one allowance an account a day - 100,000 unless the owner sets
  `ELUSION_MINIGAME_GOLD_DAY` - across every run and every chest's coins, so
  the most a modified game takes is that number, not the 945,180 the three
  gold games' times allow. The chests' gear, materials and pets are still
  the run's word, held to the schedule's count - except the Endless's and
  the Forge's, whose receipts switches are on since 15 Nov 2026
  (`ELUSION_ENDLESS_RECEIPTS`, game 0.159.0): the
  server books its elites and bosses as it books a field's monsters, and a
  chest kill there is paid only against an AGREED death in those books, in
  the Endless (`test_receipts.py` R-9, `test_combatbook.py` CB-16). A
  field's death never pays a chest, nor the Endless's a field's kill. The
  Forge's fire sprites the same since game 0.160.0, under their own switch,
  `ELUSION_FORGE_RECEIPTS` (R-10, CB-17): a party's Forge one run in one
  room (a game from before, one of its own), each player's own share of a
  death backing only their own chest, and each death paying only a Forge
  chest.

- **A rollback counts items by id, and a sale's gold can stay where it went.**
  Since 0.157.0 it holds back what went to the bank, another character or
  another account (invariant 29), counted by item id as the trade holds are:
  a rolled piece is nearly one of a kind, but another character's new potions
  look like this one's, and then fewer come back - never more. A snapshot
  taken before 0.157.0 cannot tell where things went and puts back what it
  held, as before; the answer and the log say so. And a sold item comes back
  with the purse put back to what it was - but gold the character banked or
  traded away since stays where it went, so a sale and then a deposit is gold
  twice. That is why only the owner (and a co-owner, while let in) can do it,
  and why each one is a line on the player's record. The gold moves through the
  ledger like any other mint or burn, and, like every burn, gold a rollback
  takes away is counted on the Kingdom board as given.

- **A deleted account is still inside the backup copies** for as long as
  they are kept (`backup_db.py` keeps 14 nights, and any copy taken off the
  machine). A server started on one empties it again (invariant 42) - but
  only with the list of deleted accounts beside it. The nightly backup copies
  the list into its folder (`elusion-deleted-accounts.txt`); a copy restored
  without it, or opened by hand, still holds the account.

Anything not on this list that later turns out to be true belongs on it.

---

## Where the detail lives

| For | Read |
|---|---|
| Threat model, and every finding E-1…E-25 with what happened to it | [`SECURITY_NOTES.md`](SECURITY_NOTES.md) |
| Who owns which field, and the exact request/response of every route | [`docs/apicontract.md`](../../Elusion_RPG/docs/apicontract.md) *(game repo)* |
| TLS, the proxy setting, secrets, backups, monitoring, "before the first stranger connects" | [`DEPLOY.md`](DEPLOY.md) |
| The pieces, how they talk, who owns which data, the measured limits | [`ARCHITECTURE.md`](ARCHITECTURE.md) |
| Ranks, conventions, and the traps that cost a day each | [the guide](docs/guide/README.md) |

Secrets, for the avoidance of doubt: `.env` and `elusion.db` are never committed,
`ELUSION_OWNER` and `ELUSION_CO_OWNERS` live only in the environment, and no
password or token is ever written to a log.

---

## Reporting a problem

**Something exploitable — please do not open a public issue.** Use GitHub's
private vulnerability reporting: the **Security** tab on this repository →
*Report a vulnerability*. That reaches the maintainer privately and nothing is
visible to anyone else until it is fixed.

Ordinary bugs, questions and anything already public: a normal issue is perfect.

No inbox is published here on purpose. A documented security address is a
documented spam target, and a private report should land somewhere with a record
attached to it rather than in a mailbox.
