# Guide: social

Covers parties, voice, chat, ignore and report, name colours, guild history.
Search this file for a heading; do not read it whole.

<!-- The sections below are moved word for word from CLAUDE.md (API, 23 Dec 2026). -->

## Parties (game 0.42.0)

The owner: "we need to be able to start parties so we need a tab for parties",
with "Party chat" and "Party on the map".

- **Tables**: `parties` (id, created_at), `party_members` (user_id PRIMARY
  KEY - one party per player, as guild_members - party_id, is_leader,
  joined_at) and `party_invites` (user_id, from_id, created_at). An invitation
  is from a PERSON, not a party: somebody with no party asks, and the party is
  made when it is accepted, the asker leading it.
- **Rules**: `MAX_PARTY_MEMBERS` 4; an invitation lasts `PARTY_INVITE_SECONDS`
  (120) and is pruned on read; `MAX_PARTY_INVITES` (8) waiting from one player;
  only the leader asks once there is a party; nobody in a party can be asked
  into another; somebody who ignores you refuses your invitations (403).
  `fix()` (parties/data.py) after every leave, removal or deleted account: one
  left and the party is gone; two or more always have exactly one leader, the
  longest there (`joined_at` kept strictly increasing within a second).
- **Routes**: `GET /api/party` (your party - each member's playing character:
  class, level, area, hp, max_hp, online - and invitations waiting on you),
  `POST /api/party/invite {username}`, `respond {from, accept}`, `leave`,
  `kick {username}` and `lead {username}` (leader only). Every route answers
  with the whole party again (`party_body()` in parties/routes.py).
- **The broadcast poll** carries `party` (`_own_party()`: id, leader, member
  names) and `asks.party` (count, newest asker, at); `chat_news.party` is the
  newest party line somebody else said.
- **Party chat**: `CHAT_CHANNELS` gained `party`; a line is stamped with the
  party's id at post time (`target_id`), read and reported only by members of
  that party (`read_chat`, `_can_read_chat_row`), refused with 409 and
  `PARTY_CHAT_NO_PARTY` for somebody in none - guild chat's rules exactly.
- **Logged off is leaving** (game 0.93.0; the owner: "when party members
  leave party like log off party should end takes 2 people to make a
  party"). `parties/data.drop_gone()` takes out every member none of whose
  logins has been seen for `PARTY_GONE_SECONDS` (90) - logging out ends the
  session, so that is at once - then `fix()` ends a party left with one.
  It runs on every party read and on the broadcast poll (`_own_party()`), so
  each online member's poll keeps their party honest within ten seconds; the
  asker is never dropped (`present`), whatever their stamp. 0 switches it off
  (test_packages' bare app, whose logins are stand-ins with no sessions).
  test_parties.py "logged off is leaving".
- test_parties.py.

## Party voice and reporting a player (game 0.43.0)

The owner: "I really really want the option for voice chat in game for
parties", and "clicking over a person should have add friend inv to guild or
party and report button that syncs to our mod/dev/owner". He chose the
browser's own calling through Cloudflare's TURN relay.

- **The sound never comes here.** Each game in a party calls each other one
  (WebRTC, a mesh of at most four) through the TURN relay, told to use the
  relay and nothing else (`iceTransportPolicy: "relay"`), so nobody learns an
  address. `GET /api/party/voice` (parties/, `party_voice()`) hands a party
  member the relay's short-lived credentials, made from the server's TURN key
  (`ELUSION_TURN_KEY_ID`, `ELUSION_TURN_KEY_TOKEN`) by asking Cloudflare
  (`_turn_fetch()`, a seam). A day's credentials, handed out again while 12
  hours are left; at most `VOICE_FETCHES_PER_HOUR` asks of the relay per
  player. What the relay answers is checked (parties/services.py
  `clean_ice_servers()`: STUN and TURN addresses only, none on port 53, TURN
  ones only with their password).
  No key: 503, "not set up". `ELUSION_VOICE_DIRECT=on` - a test on one
  computer - hands out no relay and allows direct calls; never live.
- **Who may pass a call's setup to whom** is presence.py's (PARTY VOICE): `vs`
  in and out of voice, `vc` a call's setup, passed only between two games in
  voice in the same party, the party read from `party_members` on joining and
  every sweep. Only `vc` may be up to `VOICE_MAX_BYTES` (16 KB), on its own
  bucket.
- **Reporting a player** (`POST /api/report/player`, `report_player()`): a
  `chat_reports` row with channel `player` and `message_id`
  `-((reported_id << 32) | reporter_id)` - negative, which no line has - so it
  sits on that player's card on the Reports tab, counts in the badge, shares
  the hour's report limit and closes with the same buttons
  (`/api/staff/reports/resolve` takes a negative id). One per reporter and
  player while open; reporting again after it closed opens it again. The body
  is where they were seen ("Reported in big field"), from an area id or "in
  the world".
- test_voice.py (V-1 to V-8) and test_presence.py P-11. DEPLOY.md, "Party
  voice: the TURN relay", is the key's setup.

## Chat is one line, as typed, and a whisper finds you

**`clean_player_text(raw, limit)`** is the one rule for text other players
read: chat (`post_chat()`, and `chat_send()` before its emptiness check) and a
character's name (`write_save()`). Control characters, tabs and line breaks
become a space; format characters are dropped (bidi overrides printed a line
backwards, a line of zero-width spaces was an empty line under a name) except
U+200D, which emoji are built from; three accents at most on one letter; runs
of spaces collapse. What is stored is what everybody reads - the test compares
the two. Clean BEFORE checking for empty, or a message of invisibles gets
through as a blank line. `test_chat.py`, "one line, as typed".

**`chat_news` on `/api/server/broadcasts`** (`_chat_news()`): the newest
whisper TO the caller, and the newest line ids in their guild and among their
friends, each said by somebody else. The chat window only reads the tab that
is open, so before this a whisper sat on the server until the player happened
to open the Whisper tab with the sender's name typed in. It rides the poll the
HUD runs anyway, like `trade`. `idx_chat_to (channel, target_id, id)` is the
index it reads; the test checks the query plan uses it. `test_chatrooms.py`,
"what was said to you".

**`asks` on the same poll** (`_waiting_asks()`): the friend requests and guild
invitations waiting on the caller's answer, a count and the newest of each.
Found on day 1 with two accounts: a request to somebody standing next to you
sat unseen until they happened to open the panel. Four indexed reads
(`idx_friends_addressee`, `idx_guild_invites_user`); `test_friends.py` checks
the plans by catching the real statements with `set_trace_callback`, so the
check cannot drift from the code. `test_guilds.py` holds the invitation half.

**`/api/guild/create` answers with both balances after paying**
(`carried_gold`, `bank_gold`). The game used to read only the sentence out of
the answer, so a founder paid from the bank went on seeing the old purse and
bank until a relog.

## Chat: ignore, report, mute

IGNORE, REPORT, MUTE in app.py (the rules, and the report and mute routes);
the ignore list's routes and SQL are chat/'s since 18 Oct. `test_chatsafety.py`
holds all three.

- **Ignore is a WHERE clause.** `IGNORED_AUTHORS_CLAUSE` goes on the end of
  every chat read's `where` (with the reader's id), so the tail, the cursor and
  the `removed` list agree about it, and on `_chat_news()`'s three queries. It
  also refuses whispers, friend requests and trades TO the person who ignores
  (`ignores(db, them, me)`). **Staff cannot be ignored**: a mod telling you to
  stop has to arrive. `IGNORE_LIMIT` rows per player.
- **A report copies the line** into `chat_reports` - body, author, channel,
  when - because what a report usually leads to is the line being deleted.
  `_can_read_chat_row()` is the read's own rules, one line at a time: you can
  only report a line you were shown, so the route is not a way to find out
  which ids are other people's whispers. One report per reporter per line,
  `REPORTS_PER_HOUR` per reporter. `chat_delete` closes a line's reports as
  `deleted`. A mod cannot close a report about another mod - the same
  `can_act_on()` as every sanction.
- **Reports, mutes and the four sanctions are the moderation/ package** (18
  Oct): ban, kick, unban, a rank, mute, unmute, both reports and the Reports
  tab. The rank ladder, `_moderation_target()`, `log_staff_action()`,
  `ban_state()` and `chat_mute_state()` stay in app.py, shared; so do the
  three tunables a suite turns down (`REPORTS_PER_HOUR`,
  `REPORT_LINES_PER_PLAYER`, `MUTE_MAX_MINUTES_MOD`), asked for on every use.
- **Staff see a card per reported PLAYER** (day 1: the tab would flood).
  `GET /api/staff/reports` answers `players` - who, `line_count`, `people`,
  `reasons`, `reporters` and their newest `REPORT_LINES_PER_PLAYER` lines -
  counted in SQL over every open report (moderation/'s `report_players()`), worst first:
  the most different people reporting them, then the newest. Ten people about
  one line outrank one person about ten. The per-line `reports` list stays
  for older builds. `resolve` takes `username` as well as `message_id` and
  closes everything open about that player with ONE line in the log.
- **Acting on somebody closes their reports.** A mute, kick or ban calls
  moderation/'s `close_reports_about()` (outcome `actioned`), says so in the sanction's
  log line ("closed 5 reported lines") and answers `reports_closed`. Nobody
  has to come back and tidy the tab.
- **Closed reports are kept 90 days** (`REPORT_KEEP_SECONDS`), pruned on the
  next report filed or closed (moderation/'s `prune()`), like chat. What staff
  decided stays in `staff_actions` for good. An open report is never pruned.
- `open_reports` (lines) and `open_report_players` ride the broadcast poll for
  mod and up (0 for everyone else); the Staff button counts players.
- **The log opens on moderation.** `STAFF_ACTION_GROUPS["moderation"]` is
  what staff did about players (bans, kicks, mutes, warnings, notes, ranks,
  reports, deletions, guild renames): `?action=moderation` leaves out the
  server switches and the testing tools (grant, teleport) - but not a gift
  to a player or a rollback (`give`, `rollback`), which are done to them. The
  answer carries `groups` for the client's dropdown. A player's record asks for
  it too.
- **A mute is three columns on users** (`chat_muted_until`, reason, by), read
  by `chat_mute_state()`, refused in `chat_send` before the flood bucket so a
  muted player's attempts cost nothing. A mod's longest is a day
  (`MUTE_MAX_MINUTES_MOD`), dev and owner thirty days; a reason is required,
  like a ban's. Reads carry `muted` so the box can say so before anyone types.
  Mutes count on the record (`STAFF_RECORD_KINDS`).

## Name colours, and a guild's history

**A name's colour is the player's; rank is a badge.** `users.name_hue` holds the
hue each player chose (0-359, `PUT /api/account/name-colour`, NULL for "never
chose" so the default lives only in the client). It rides on login, the session
heartbeat, every chat line (a snapshot, like `guild`), the friends list, the
players menu and the guild roster. Staff choose too: rank is shown by the
owner's crown and a MOD / DEV badge the client draws from `role`, which nobody
can choose - so a player who picks the owner's gold is still visibly a player.
`test_namecolour.py`.

**Guilds keep their own history** in `guild_events`: founded, invited, joined,
promoted, demoted, handed on, removed, left, renamed - one line per real change,
in the same transaction, bounded per guild (`GUILD_EVENTS_KEPT`), gone with the
guild, and sent to members only (the newest `GUILD_ACTIVITY_SHOWN` ride on the
guild answer, `guild_dict()` in guilds/routes.py). A staff rename is recorded
**without the staff member's name**: members need to know it happened, not whom
to be angry at; `staff_actions` keeps who. The roster also carries each member's latest character, class, level and
area. `test_guildlife.py`.

