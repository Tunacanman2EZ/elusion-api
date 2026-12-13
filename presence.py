"""
presence.py - shows players to each other: where they stand, over a WebSocket.

    python presence.py        listens on 127.0.0.1:5001, path /ws/presence

A SECOND PROCESS BESIDE THE API, AND WHY. Until now the server knew which area a
character was in and nothing finer, so nobody could see anybody. Seeing each
other means every game sending where it stands several times a second and
hearing where everyone else does - and the Flask API is the wrong shape for
that: gunicorn runs two workers that share no memory, each request borrows one
of eight threads, and a socket held open for a whole session would hold a
thread with it. This is one small asyncio process that keeps every connection
in one place, and in memory: a position is worth something for a tenth of a
second, so none of it touches the database. (Since 19 Oct one sample of where
each character stands is written every 15 seconds, for what comes later -
position_samples, POSITION_SAMPLE_SECONDS. The relay never waits on it.)

IT NEVER SEES A LOGIN. The game asks the API for a ticket (POST
/api/presence/ticket, behind require_auth), and hands the ticket to this socket.
So every rule about who may sign in - bans, a session ended elsewhere, a stale
token - stays in app.py, where it already is, and this file reads one table the
API writes: presence_tickets. Who a player IS on screen - name, rank, colour,
guild, class, level, and which pets they hold - is in the ticket, written by the
API from its own rows. The game only says where it stands and how it is moving.

A TICKET LIVES TWO MINUTES and the game renews it every minute, so identity
follows a level-up or a new guild. It is tied to the login that asked for it:
every SWEEP_SECONDS this checks that each connection's ticket is in date and its
login still exists, and drops the ones that are not. Logging out, a ban, a kick,
a password change, a login from another computer - all of them delete sessions,
so all of them reach here within seconds without app.py having to know this
file exists.

WHAT IT RELAYS. Position, the body's animation (walking, idle, attacking,
facing), the tank's aura and the pet a player has out - and, since 0.7.0, the
MONSTERS, so everyone in an area fights the same ones. Since game 0.19.0, the
ATTACKS a player makes (a picture of each - see "ATTACKS AND LEVERS" below) and
the LEVERS they pull, so a gate one player opens is open for everyone.

SHARED MONSTERS: ONE GAME RUNS THEM, AND THIS ONLY PASSES THE NOTES. The server
does not simulate a monster; it has no map, no collision and no AI, and growing
those here is E3_SCOPE.md's option C, "a season". Instead each area has a
LEADER - the game that has been in it longest - whose game runs the area's
monsters exactly as a lone player's always has, and says what they are doing
("w", world). Everyone else in the area draws those monsters where the leader
says and sends their hits to the leader ("h"); the leader's game applies them.
When a monster dies, every game that hit it reports its own kill to the API, so
each helper gets their own XP and their own loot bag (the owner's words: "shared
monsters separate loot bags"). The leader leaving hands the area to the next
game in line, which takes the monsters over where they stand.

This file decides only WHO LEADS and WHO HEARS WHAT: a world message from
anybody but the area's leader is dropped, hits go to the leader and nowhere
else, and a game joining the area makes the leader send it everything ("need").
What a world message says is the games' business - see monstersync.gd.

ONLY GAMES THAT SAY THEY CAN. A game that speaks the shared-monster wire says so
in its hello ("v": 2). One that does not (a build from before 0.7.0) is never
made leader and never sent monsters: it fights its own, as before, while still
seeing everybody walk about.

THE WIRE (JSON text frames):

  game -> here
    {"t": "hello", "ticket": "...", "v": 2, "xt": 1}     first, within HELLO_SECONDS; "v" 2
                                                         = speaks shared monsters; "xt" 1 (game
                                                         0.76.0) = takes others' attacks inside
                                                         the tick's moves - see ATTACKS RIDE THE
                                                         TICK; "sh" 1 (game 0.87.0) =
                                                         draws the books' count of the monsters'
                                                         health - see THE SERVER OWNS THEIR HEALTH
    {"t": "s", "a": "field", "x": 1471.0, "y": 1090.5,
     "m": "walkdown", "fx": ["ring"], "pet": "petsniper",
     "ts": 81234, "aim": 344, "hp": 87}                  where I am, when it changes; "ts" (0.19.0,
                                                         optional) is the game's own clock in ms,
                                                         passed on so others can play it back
                                                         evenly; "aim" and "hp" (0.41.0, optional)
                                                         are where my aim ring points, in whole
                                                         degrees, and my health in whole percent
    {"t": "renew", "ticket": "..."}                      a fresh ticket, every minute
    {"t": "sync"}                                        tell me again who is here (the
                                                         game rebuilt its world: same area,
                                                         new scene, every body gone)
    {"t": "w", "d": {...}, "to": 12}                     LEADER ONLY: the area's monsters, to
                                                         everyone in it, or one game ("to");
                                                         since 0.10.0 "d" may carry "hits", the
                                                         leader's own, for the books
    {"t": "h", "p": [[monster, damage, element], ...]}   a follower's hits, for the leader
    {"t": "x", "e": [[kind, ts, ox, oy, tx, ty, delay, flags], ...]}
                                                         attacks I made (0.19.0): a picture for
                                                         the others, never a hit - see below
    {"t": "l", "n": "ysortworld/interactables/levergatesout", "on": true}
                                                         I pulled a lever (0.19.0)
    {"t": "vs", "on": true}                              my party's voice: in, or out (0.43.0)
    {"t": "vc", "to": 40, "d": {...}}                    a voice call's setup, for 40 (0.43.0)
    {"t": "en", "h": [[slot, batch, damage]], ...}       (a game that said "en": 1, in a party's
                                                         arena) the run - see THE RUN BETWEEN A
                                                         PARTY

  here -> game
    {"t": "welcome", "id": 12, "v": 2, "books": true, "x": 2, "sh": 1}
                                                         you are in; this server shares monsters,
                                                         and keeps books on them (0.10.0): send
                                                         the world even alone, own hits inside it;
                                                         and passes on attacks and levers ("x"; 2:
                                                         and puts attacks in the tick for a game
                                                         that said "xt")
    {"t": "join", "p": [{id, name, cls, lvl, role, hue, guild, x, y, m, fx, pet, ts, aim, hp}]}
                                                         people now in your area - NEAR you
                                                         (0.89.0: ONLY WHAT IS NEAR), so also
                                                         someone walking up
    {"t": "moves", "p": [[id, x, y, m, fx, pet, ts, aim, hp], ...]}
                                                         who moved this tick, every step each sent
                                                         in it, in order (yourself included; skip
                                                         it); ts, aim and hp -1 for a game that
                                                         sends none
    {"t": "moves", "p": [...], "x": [[40, [[kind, ts, ...], ...]], ...]}
                                                         (a game that said "xt") the same, with
                                                         the attacks made since the last tick:
                                                         who made them and what, in order - a
                                                         game's own come back to it too; skip
                                                         them. "p" may be empty
    {"t": "x", "id": 40, "e": [[kind, ts, ...], ...]}    (any other game) 40's attacks, checked,
                                                         to everyone else, as they arrive
    {"t": "l", "id": 40, "n": "...", "on": true}         40 pulled a lever, to everyone else
    {"t": "levers", "p": [["...", true], ...]}           (arriving, or sync) the levers pulled in
                                                         this area since it was last empty, the
                                                         latest pulled last
    {"t": "hp", "p": [[7, 412, 600], ...], "d": [9]}     (a game that said "sh", in a room of two or
                                                         more) the books' count of every monster it
                                                         moved this tick - id, health, maximum - and
                                                         the monsters it brought to zero: dead,
                                                         whatever the leader says
    {"t": "leave", "ids": [12, 40]}                      gone from your area, or gone far
                                                         from you (0.89.0)
    {"t": "lead", "a": "field", "id": 12, "n": 2, "b": 1}
                                                         who runs this area's monsters, and how
                                                         many others share them (-1: nobody);
                                                         "b" 0 (0.93.3): nothing here is booked
                                                         - count their health yourself
    {"t": "en", "id": 40, ...}                           (a game that said "en") 40's part of the
                                                         party's run, checked
    {"t": "need", "id": 40}                              (to the leader) send 40 everything;
                                                         id 0 is the server's books
    {"t": "w", "d": {...}}                               the leader's monsters, passed on as sent
    {"t": "h", "from": 40, "p": [[m, dmg, el], ...]}     (to the leader) 40's hits
    {"t": "vs", "in": [{"id": 40, "name": "bob"}]}       (you joined voice) who is already in it;
                                                         call each of them
    {"t": "vs", "join": {"id": 41, "name": "ann"}}       41 joined your party's voice; they call you
    {"t": "vs", "left": 40}                              40 left it, or the party
    {"t": "vs", "off": "party"}                          you are out of voice: no party, or a new one
    {"t": "vc", "from": 40, "d": {...}}                  40's call setup, as sent
    {"t": "bye", "why": "..."}                           and then the socket closes

THE BOOKS (0.10.0). Every world message from a leader and every hit from a
follower is also read into combatbook.py's books on the area's monsters - the
server's own count of each one's health, every hit held to what that character
could do, every spawn held to the area's map, every death judged - and what
they find is written to combat_kills and combat_flags every FLUSH_SECONDS, on a
connection that writes nothing else. NOTHING IN PLAY CHANGES: the relay is
exactly what it was, a book that cannot read a message passes it on anyway,
and kills are still paid by the API as before. E3_SCOPE.md, option C, step 1;
killwatch.py reads the rows. ELUSION_BOOKS=off turns them off.

ATTACKS AND LEVERS (game 0.19.0). The owner, after his first game with
somebody else: "i could not see their attacks but they could see mine the had
to lower the gate to boss". A body's swing was always relayed - it is the
body's animation - but a meteor, a thrown axe, a stick of dynamite or a
healer's orb is a thing in the world, and nothing carried those. Now the game
that makes one says so ("x") and every other game in the area draws a COPY that
cannot hurt anything: the monsters are the leader's, hits still go through "h",
and an attack picture changes no number anywhere. The server checks each one's
shape - a kind it knows, positions in range, the origin near where that player
last said it stood, the target within ATTACK_REACH of it - and passes it on to
the others in the area, never back.

ONE PICTURE IS ALSO A HEAL (game 0.40.0). A healer's aura ("heal") heals
whoever stands in it, or near it, on their own games - so this server, which
knows where everybody stands, writes those heals down for the API's healing
check (THE AURA'S HEALS, by ATTACK_KINDS): a consume_grants row for each
player within the aura's reach - twice the share for a Gold Staff's doubled
aura, and the healer's whole party in the room for its party roll (game
0.180.0, THE GOLD STAFF'S ROLLS, by the picture's flags). That table and the
books' are the only ones this process writes.

Levers were each game's own: a gate opened on one screen stayed shut on the
next. A pull ("l") is passed to everyone in the area and REMEMBERED for the
area, in the order pulled, so a game that walks in later is told ("levers")
and opens what is open. Forgotten when the area empties, as the monsters are:
the next game in loads the scene afresh. At most MAX_LEVERS_PER_AREA names per
area, each a node path in the scene (LEVER_PATTERN) that each game looks up in
its own copy.

LEVERS ONLY FROM NEAR (game 0.158.0). A pull was anybody's in its area, from
anywhere in it: a modified game could open or shut the Field's gates for
everyone from across the map. Now a pull is taken only from a player standing
within LEVER_REACH of that lever, where gamedata.json's "levers" (written by
the game's exporter, name -> spot) says it stands - and a name not among them
is no lever at all. Staff are never refused; an area the catalogue gives no
"levers" (one exported before 0.158.0) keeps the old rule. The position read
is the one passed on to everyone else, so with HELD TO A WALK on a game cannot
claim to stand at a lever it has not walked to. Refused pulls are counted
(levers_refused), never passed on and never remembered.

HOW ITS MINUTES WENT (game 0.78.0). Everything this process knows about the
server's load - who is connected and where, the tick and its late beats, what
it sends - lives in its memory, and gunicorn's workers cannot see it. So once a
minute (HEALTH_SECONDS) it writes one presence_health row: connections,
players in an area, the biggest crowds (HEALTH_AREAS of them), ticks and late
ticks, frames and bytes it sent (bytes before a browser's compression - JSON
is ASCII, so a character is a byte), and the machine's own: its network out
(/proc/net/dev, every interface but loopback - what the host bills), this
process's share of the core, the load, the memory available. Everything sent
goes through _out() or _send(), which count it. GET /api/server/health reads
the rows for the GM panel's Health tab; kept HEALTH_KEPT_SECONDS. Its own
loop, books or no books; a database from before the table loses nothing else
(write_health()). test_presence.py P-13.

THE DATA GUARD (game 0.79.0). The owner, of what a crowd could cost: "i do not
have that kind of budget i need to keep under specifications because i will go
bankrupt fast". The droplet's plan includes TRANSFER_GIB of outbound data a
month and bills past it, and what this process sends grows with the square of
a crowd - so this process holds the month under the plan itself, whoever logs
in. Every health minute it adds the minute's data out (the machine's own where
it can be read, else its own frames) to the month's, and works out what it can
still afford a second until the month ends (GUARD_SHARE of the allowance - the
rest is the API, the browser build and a margin - less what is used; the days
of the month before it started counting are taken as used at the allowance's
pace). Sending more than that over the last GUARD_RATE_MINUTES, it tightens one
level, at most every GUARD_STEP_SECONDS; sending well under (GUARD_RELAX_SHARE)
for GUARD_RELAX_SECONDS, it loosens one:

    0 full   as ever
    1 half   other players' steps at half rate - every other one, and every
             one that changes what the body does (a stop, an attack, a pet)
    2 crowd  that, and at most GUARD_CROWD players see each other in one area:
             the rest are seated in a second room of it, "field#2", with
             monsters of its own (a channel)
    3 alone  every player in a room of their own: nobody sees anybody, and
             this process sends next to nothing. Where it stays, once the
             month's allowance is spent, until the month ends.

A player moved between rooms is told who left its screen and who is on it now,
and who runs its monsters (_move_room()); its game takes the monsters over
where they stand when it is alone, as it does when a leader leaves. The level
is written with every health row and taken up again after a restart.
ELUSION_TRANSFER_GIB sets the allowance (a bigger droplet comes with more);
"off" switches the guard off. test_presence.py P-14.

ONE ARENA A PARTY (game 0.93.3). The owner: "we need a 4 player party plan but
can play solo duo or 3 or 4" - for the Endless, a run of thousands of slimes
behind a locked door. A party runs it together and nobody else walks in: an
area in INSTANCED_PLACES is never one room for everybody in it. A game says
"endless" as it says any area; this server seats it in its party's room,
"endless#p<party id>", or one of its own, "endless#u<account id>", with no
party (instance_room()). The game is never asked which, and never told - a
room's name goes out as its area, as a second room of the data guard's does -
so nobody can name somebody else's party's room. The party is read at hello
and every sweep; a game whose party changed while it stands there is moved to
the room it belongs in now (rehouse()), told who left its screen, who is on
it and who runs its monsters, as the guard's moves are. At the guard's
"alone", everyone has a room of their own here too.

THE HEALER'S RUN TOGETHER (game 0.105.0). The owner: "make it to where you
can join with your party". The run is played over the town, the character
standing still; a game playing it with the server's "hr" says it stands in
"healerrun", where it is seated in its party's room like the Endless, its
steps are where its healer runs, and the run crosses between the party's
games as "en" - the same checked whole numbers, read by the game's
healerparty.gd. Nothing there pays or is booked: the run's gold is paid at
Leave by the minigames route, each player's own run. Each game's own line
("me") is up to RUN_ME_MOST numbers: the run's is six - the key, ready, out or
through, power-ups, lives, kills and gold - for the Ready, the countdown and
the party's board.

THE MAGE'S STAND TOGETHER (game 0.161.0). The owner: "the forge should be
4 player mages stand also". The Stand is played over the town as the
Healer's Run is; a game playing it with the server's "ms" says it stands in
"magestand", where it is seated in its party's room (up to four mages, two
each side of the gate), its steps are where its mage walks the wall, and the
run crosses as "en" - the leader's line ("r": the waves, the gate, the wall,
the portal, the star, the countdown), the groups it sends in ("sp"), every
game's hits ("h") and each player's own line ("me": ready, picking, kills,
the star's hits, Repair and the star called). Nothing there pays or is
booked: the Stand pays nothing. A game from before never says "magestand".

CUT THE CLOTH TOGETHER (game 0.161.0). The owner: "i was thinking of making
cut the cloth 4 player and if players lines crash into each other they also
die" - "only the player that crashed into it". One cloth for up to four
cutters, played over the town as the Stand is; a game playing it with the
server's "cc" says it stands in "cloth", where it is seated in its party's
room, its steps are where its shot rides. The run crosses as "en": the
leader's line ("r": the round, the countdown, how much is cut), what it
decides ("sp": a round's seed, each piece cut away as row spans, the slimes
and saws where they are, the pickups, flares and gusts), every game's own cut
("h": a cell added, the cut lost or closed, a pickup taken - [x, code, row])
and each player's own line ("me": ready, lives, out). Nothing there is booked:
each player's gold is their own run, paid at Leave by the minigames route.

THE DESCENT TOGETHER (game 0.126.0). The owner: "lets set up party". The
Descent is a room per party as the Endless is ("dr" in the welcome): a party's
games share it, the first in leads (its monsters are the room's, shared as
any area's are, and nothing there is booked), and the run crosses as "en" -
the leader's line ("r": the run, its floor, room, doors and countdown) and
each player's own ("me": out or standing, picked, the door they walked
into). A stranger has a Descent of their own.

THE RUN BETWEEN A PARTY (game 0.93.3). One clock, one swarm and one set of
elites for the party in its arena. The game that leads the room (the earliest
in, as for any area's monsters) runs the run; every game moves its own copy of
the swarm. What crosses is "en", from a game that said "en": 1 in its hello,
passed on at once to the others in its room that said it too, with "id" -
who sent it - added:
  {"t": "en", "r": [...]}          the run's line: state, clock, stage, door
  {"t": "en", "sp": [[...], ...]}  slimes born: the slots, the batch, the seed
  {"t": "en", "full": [...], "part": i, "parts": n, "to": id}
                                   everything, to a game that walked in
  {"t": "en", "h": [[slot, batch, damage], ...]}
                                   hits on the swarm, from any game
  {"t": "en", "me": [...]}         a player's own line: in the run or down
  {"t": "en", "go": 1}             through the door: start the countdown
  {"t": "en", "need": 1}           send me everything
"r", "sp" and "full" are the leader's alone; "go" and "need" go to the leader
alone; "to" sends to one game. Only in an area in INSTANCED_PLACES, every
value a whole number (clean_run()). What the numbers mean is the games'
business (the game's endlessparty.gd). The Healer's Run and the Descent keep
no BOOKS (keeps_books()): nothing in them pays per kill. The lead message says
so ("b": 0), and a game then counts its monsters' health itself, as before
0.87.0. THE ENDLESS IS BOOKED since game 0.159.0 (BOOKED_RUNS): its elites and
bosses fill a chest, so each arena - a party's or one player's - keeps a book
like a field's ("b": 1), its run's monsters accounted for by their mark
(combatbook.RUN_MARK, run_brings()), and a chest kill can be paid against it.
THE FORGE TOO since game 0.160.0: its fire sprites carry the run's mark now
(they carried the stress test's, which no server hears of), stronger each
flood and for a party (combatbook.RUN_RAISED_MOST); the games that say in
their hello they play a party's Forge as one run ("fp"; "fr" in the welcome)
share their party's room, the first in running the run as in the Descent,
and a game from before has a room of its own even in a party (SOLO_PLACES).

PARTY VOICE (game 0.43.0). The owner: "I really really want the option for voice
chat in game for parties". The voice itself never comes here: each game's
browser calls the others in its party directly - WebRTC, through a TURN relay,
so nobody learns anybody's address (GET /api/party/voice hands out the relay's
short-lived credentials). What a call needs to start is a few messages each
way, and this socket carries them ("vc"), opaque, but ONLY BETWEEN TWO GAMES IN
VOICE IN THE SAME PARTY. "vs" says who is in voice: a game that joins is told
who already is and calls each of them; they are told it joined and wait for its
call - so for any two, exactly one calls. The party is read from party_members
when a game joins voice and again every SWEEP_SECONDS; a game that left its
party, or whose party changed, is taken out of voice ("off") and the others
are told ("left"). At most VOICE_MAX_BYTES a message (a call's description is a
few kilobytes) and VOICE_RATE a second, on top of the socket's own bucket.

test_presence.py holds every rule here, P-8 the books, P-9 attacks and levers,
P-11 party voice; test_combatbook.py the books themselves.
"""
import envfile
envfile.load()

import asyncio
import calendar
import collections
import hashlib
import json
import math
import os
import re
import sqlite3
import time
import traceback

from websockets.asyncio.server import broadcast, serve
from websockets.extensions.permessage_deflate import ServerPerMessageDeflateFactory
from websockets.exceptions import ConnectionClosed

# THE BOOKS ARE OPTIONAL. gamedata.py raises at import without a gamedata.json,
# and the socket must still show players to each other without one.
try:
    import combatbook
    import gamedata
except Exception as exc:  # noqa: BLE001
    combatbook = gamedata = None
    print("[PRESENCE] no books on the monsters: %s" % exc, flush=True)

HERE = os.path.dirname(os.path.abspath(__file__))
DB_PATH = os.environ.get("ELUSION_DB", os.path.join(HERE, "elusion.db"))
HOST = os.environ.get("ELUSION_PRESENCE_HOST", "127.0.0.1")
PORT = int(os.environ.get("ELUSION_PRESENCE_PORT", "5001") or 5001)
PATH = "/ws/presence"

# How often everyone in an area hears who moved. Ten a second is what the game
# sends at most, and what it smooths between.
TICK_SECONDS = 0.1
# How often every connection's ticket and login are checked. Seconds, not
# minutes: this is how long a banned player stays on other people's screens.
SWEEP_SECONDS = 5.0
# A CLOCK THAT GOES WRONG CARRIES ON (28 Oct): one turn's error is said in the
# log with where it happened, then at most once in this many seconds a clock,
# with how many came since - a tick failing ten times a second must not fill
# the disk (_turn()).
CLOCK_ERROR_REPORT_SECONDS = 60.0
# A socket that has not said hello by then is not a game.
HELLO_SECONDS = 5.0
# One state message is under 200 bytes; nothing a game sends is near this -
# except a leader's world message, which may describe every monster in Big
# Field (128 of them) to a game that just walked in.
MAX_MESSAGE_BYTES = 2048
MAX_WORLD_BYTES = 65536
# What the socket itself accepts: the larger of the two. Anything over
# MAX_MESSAGE_BYTES that is not a world message is closed with 1009 by hand.
MAX_SOCKET_BYTES = MAX_WORLD_BYTES
# Messages a connection may send: a bucket of BURST, refilled RATE a second.
# A game sends ten states a second while moving, and a leader ten world
# messages or a follower ten batches of hits beside them; half again on top of
# that is a bug or a script.
#
# 40, not 30, since game 0.19.0: a follower healer fires ten orbs a second, and
# the pictures of them go out batched with the state, ten messages a second on
# top of its ten states and ten batches of hits. 30 was exactly that, with no
# room for a renew.
RATE_PER_SECOND = 40.0
BURST = 80.0
# A LEADER ANSWERING IS NOT A GAME GOING TOO FAST (0.76.0). Every game that
# walks into an area makes this server ask its leader for everything ("need"),
# and the leader answers with what changed and then the whole area, 60
# monsters a message (monstersync.gd RECORDS_PER_PART): the Big Field's 366
# are eight messages. On top of its own thirty a second, the bucket above had
# room for about ten arrivals at once and one a second after that - so when a
# crowd walked in together (swarm.py, 128 bots arriving over six seconds; or
# everyone coming back after a restart) the leader was dropped "too fast",
# the next in line took the monsters and every need, and was dropped too.
# Now each need this server sends a leader comes with NEED_MESSAGES messages
# of allowance, spent only once the bucket is empty, for NEED_CREDIT_SECONDS
# after the last need - the server asked for them, so they are not a flood.
# At most MAX_NEED_CREDIT: 128 arrivals' worth.
NEED_MESSAGES = 16
NEED_CREDIT_SECONDS = 10.0
MAX_NEED_CREDIT = NEED_MESSAGES * 128
# A FLOOD IS NOT A CROWD (15 Nov 2026). The bucket above counts messages, not
# their size, and two kinds are big and copied: a leader's world ("w", up to
# MAX_WORLD_BYTES, to everyone in its room) and a run's messages ("en", up to
# MAX_RUN_BYTES, to the party). So one modified game leading a room of 16
# could send 64 KB 40 times a second and have it copied fifteen times - about
# 38 MB/s out, when 0.4 MB/s held for a month is the droplet's whole
# allowance: the month gone in hours, and the data guard putting everyone
# "alone" for the rest of it. Each game now has these BYTES a second of the
# two kinds, counted as it sends them, before any copy. Measured honest
# (swarm.py's formats, monstersync.gd's): a Big Field leader's sixty movers
# ten times a second are about 22 KB/s; a game walking in costs the leader
# 107 KB (the Big Field's 536 monsters in nine messages), the Endless's
# 5,000 slimes 180 KB; a follower's fullest "h" 6 KB. So RUN_BYTES_PER_SECOND
# is about six times a steady leader, RUN_BYTES_BURST several walk-ins at
# once, and each need this server sends adds NEED_BYTES more (spent once the
# bucket is empty, until NEED_CREDIT_SECONDS after the last need), at most
# MAX_NEED_BYTES (128 arrivals, as MAX_NEED_CREDIT). A need buys it once a
# NEED_CREDIT_SECONDS for each game asked for (asked_for_world()), so a game
# saying "sync" over and over cannot keep its leader in allowance. Past it a
# message is not passed on (nor read by the books) and is counted - never a
# close: this cuts a flood to a crowd's own size.
RUN_BYTES_PER_SECOND = 131072
RUN_BYTES_BURST = 1048576
NEED_BYTES = 262144
MAX_NEED_BYTES = 128 * NEED_BYTES
BYTES_HELD_REPORT_SECONDS = 60.0
BYTE_LIMITED = ("w", "en")
# PARTY VOICE (0.43.0): a call's description (SDP) is a few kilobytes; its
# candidates a few hundred bytes each. A call to three others is about twenty
# messages; this allows several times that at once, and a steady few a second.
VOICE_MAX_BYTES = 16384
VOICE_BURST = 60.0
VOICE_RATE_PER_SECOND = 6.0
MAX_CONNECTIONS = 1000

# A BROWSER'S SOCKET IS COMPRESSED (permessage-deflate; Godot's own is not),
# one stream per connection, so every frame is squeezed once for every
# browser that hears it. At zlib's default level a 128-player moves frame
# (7 KB) took 269 us to squeeze - for each browser in the area, ten times a
# second; at level 1 it takes 78 us and comes out 9% bigger (3.4 to 1, not
# 3.8). Measured: swarm.py --deflate 1, and the frame on its own. Window and
# memory as websockets' own defaults.
DEFLATE_LEVEL = 1
DEFLATE = ServerPerMessageDeflateFactory(server_max_window_bits=12, client_max_window_bits=12,
                                         compress_settings={"memLevel": 5, "level": DEFLATE_LEVEL})

# The shared-monster wire. A game says which it speaks in its hello.
SHARED_VERSION = 2
# A game that sends its own player's hits inside its world (0.10.0). An area
# led by an older one cannot be judged by the books.
BOOKS_VERSION = 3
# A follower's hits arrive batched, about ten batches a second. A tank's aura
# touching every monster around it four times a second is the most a game
# sends; this is several times that.
MAX_HITS_PER_MESSAGE = 64
# No single hit in the game comes near this; a number over it is not a hit.
MAX_HIT = 100000
MAX_MONSTER_ID = 2 ** 31 - 1
MAX_ELEMENT = 64

# THE BOOKS (combatbook.py): on when the catalogue has the areas' maps and the
# classes' combat numbers, and nobody switched them off.
BOOKS = (combatbook is not None and bool(gamedata.AREAS) and gamedata.COMBAT_EXPORTED
         and os.environ.get("ELUSION_BOOKS", "on").strip().lower() not in ("off", "0", "no", "false"))
# How often what the books found is written down, and how long it is kept.
FLUSH_SECONDS = 2.0
BOOKS_KEPT_SECONDS = 14 * 86400
# A DEATH IS WRITTEN SOONER (0.57.0): with the owner's receipts switch on, a
# kill is paid only once its death is in combat_kills (kill/services.py,
# RECEIPT_SECONDS), and the game is waiting for it, asking again. So the
# deaths judged are written every KILLS_FLUSH_SECONDS; the flags, the stirring
# lands and the pruning keep FLUSH_SECONDS.
KILLS_FLUSH_SECONDS = 0.25
# A WRITE THAT FAILS IS TRIED AGAIN (0.86.1): the deaths of a batch that
# could not be written (a locked database, a full disk, a column app.py has
# not added yet) go back in the queue for the next flush, the newest
# KILLS_KEPT_MOST kept - a game is waiting on each one to be paid. A death
# written twice is still one row (app.py, ONE DEATH IS ONE ROW).
KILLS_KEPT_MOST = 5000
# THE STIRRING LANDS (game 0.46.0): how often the books learn which lands are
# stirring (stirred_lands()), and how long after a stir ends its land still
# counts - a monster born in its last minute lives on after it.
STIR_READ_SECONDS = 30.0
STIR_GRACE_SECONDS = 3600
# WHERE EVERYONE STANDS, WRITTEN DOWN (19 Oct; LAUNCH_ONE_WAY_DOORS.md, D3).
# The saves hold no position at all, and a position nobody wrote down cannot be
# had back later: the world boss, server-run monsters and E-3's last step will
# want to know how people really move, not a guess at it. This process already
# knows where every character stands, so every POSITION_SAMPLE_SECONDS it
# writes one row for each that moved or changed area (position_samples), in a
# write of its own - a database from before the table must never cost a death
# the books judged. NOTHING READS THEM YET. Kept POSITIONS_KEPT_SECONDS: at 50
# players moving all day that is about four million rows over the two weeks; at
# one tester, a few thousand a day.
POSITION_SAMPLE_SECONDS = 15.0
POSITIONS_KEPT_SECONDS = 14 * 86400
# HOW ITS MINUTES WENT (game 0.78.0; the header has why): a presence_health row
# every HEALTH_SECONDS, naming the HEALTH_AREAS biggest crowds, kept two weeks
# like the positions - 20,160 rows at most.
HEALTH_SECONDS = 60.0
HEALTH_KEPT_SECONDS = 14 * 86400
HEALTH_AREAS = 8
# THE DATA GUARD (game 0.79.0; the header has why). The month's outbound
# allowance in GiB - DigitalOcean's 1 GB droplet includes 1,000, pooled across
# the account - from ELUSION_TRANSFER_GIB ("off" or 0: no guard).
def _transfer_gib(raw):
    text = str(raw if raw is not None else "").strip().lower()
    if text in ("off", "0", "no", "false"):
        return 0.0
    try:
        value = float(text)
    except ValueError:
        return 1000.0
    return value if value > 0 else 0.0


TRANSFER_GIB = _transfer_gib(os.environ.get("ELUSION_TRANSFER_GIB", "1000"))
GIB = 1024 ** 3
GUARD_SHARE = 0.95
GUARD_RATE_MINUTES = 5
GUARD_STEP_SECONDS = 300.0
GUARD_RELAX_SECONDS = 1800.0
GUARD_RELAX_SHARE = 0.4
GUARD_CROWD = 16
GUARD_LEVELS = ("full", "half", "crowd", "alone")

# ONLY WHAT IS NEAR (game 0.89.0). The owner, of the server's cost: "the weak
# spot is data, which grows fast when players crowd one area" - every step went
# to everybody in the area, wherever they stood, so a crowd of n cost n x n.
# Now a game is sent the steps and attacks of the players NEAR it: within
# NEAR_X across and NEAR_Y up or down of where it stands - the camera at its
# widest (2x zoom of 1280 x 720) shows 320 and 180 each way, so this is half a
# screen and more of warning. Once drawn, a player stays drawn until it is past
# FAR_X or FAR_Y, so one standing on the edge does not blink in and out. The
# game draws a player on "join" and takes it off on "leave", as it always has,
# so this needs nothing from the game: every version since presence began
# takes it. Always drawn, wherever they stand: the area's leader sees everyone
# (its game runs the monsters, which chase anybody), staff see everyone (Go
# to), and party members see each other (the party window's health). Looked at
# again every VIEW_TICKS ticks. ELUSION_NEAR=off sends everybody everything, as
# before. test_presence.py P-20.
NEAR_X = 480.0
NEAR_Y = 300.0
FAR_X = 640.0
FAR_Y = 400.0
VIEW_TICKS = 3
NEAR = os.environ.get("ELUSION_NEAR", "on").strip().lower() not in ("off", "0", "no", "false")
SEES_ALL_ROLES = ("owner", "coowner", "mod", "dev")

# HELD TO A WALK (14 Nov; the owner: "lets fix issues in security"). Where
# somebody stands is what their game says, and the books only WRITE DOWN a
# walk faster than the character can or a step the length of a teleport
# (combatbook.py, "jumped" and "too_quick"); a modified game could still hop
# across an area on everyone else's screen. With this on, the position passed
# on is held to what the character could have walked: each player has a
# store of distance - its walking speed (sprint included, the books' bound)
# times the books' SLACK a second, up to WALK_BURST_SECONDS of it and
# WALK_PAD over - and a step past it moves only as far as the store allows,
# toward where the game says. A speed hack is seen walking at full speed; a
# teleport is seen as a fast walk. Honest play never empties the store.
#
# FREE, never held: the first step in an area; the first after the game
# rebuilt its world ("sync"), at most once in SYNC_SNAP_SECONDS (a sync is
# also how a cheat would ask); staff (SEES_ALL_ROLES: "Go to" moves them
# beside somebody); the party-only rooms (INSTANCED_PLACES - the Endless's
# wake-up teleport, and only the party sees there); a player with no speed
# known (no books); a step that lands within TELEPORT_SNAP_REACH of where
# staff sent them in the last TELEPORT_KEEP_SECONDS (app.py's
# pending_teleports, asked in a thread, at most every TELEPORT_ASK_SECONDS);
# and one that lands within ARRIVAL_REACH of where one of the area's own
# teleport pads puts a player (gamedata.json's "arrivals", the exporter's -
# the town's pad was 90 of the 115 jumps the books wrote down in the two
# weeks before this went in).
# The books are fed the game's own word as before, so the flags still say
# what was tried.
#
# OFF unless ELUSION_HOLD_MOVES is on (envfile.KNOWN): the flags say first
# whether honest play ever jumps where no rule above frees it - killwatch.py
# --moves lists them by area (DEPLOY.md, "Holding moves to a walk").
# test_presence.py P-27.
HOLD_MOVES = os.environ.get("ELUSION_HOLD_MOVES", "off").strip().lower() in ("1", "true", "yes", "on")
WALK_BURST_SECONDS = 1.0
WALK_PAD = 100.0
SYNC_SNAP_SECONDS = 30.0
TELEPORT_SNAP_REACH = 400.0
TELEPORT_KEEP_SECONDS = 120
TELEPORT_ASK_SECONDS = 2.0
ARRIVAL_REACH = 96.0

# Where the machine's network counters are (Linux); anywhere else, none.
NET_DEV_PATH = "/proc/net/dev"
MEMINFO_PATH = "/proc/meminfo"

# What a body may claim to be doing: the player scenes' own animation names.
ANIM_PATTERN = re.compile(r"^(idle|walk|attack|death|hitflash)(up|down|left|right)$")
AREA_PATTERN = re.compile(r"^[a-z0-9_]{1,64}$")
# ONE ARENA A PARTY: the areas each party (or each player with none) has a
# room of its own in - instance_room(). "healerrun" since game 0.105.0: the
# Healer's Run with a party (THE HEALER'S RUN TOGETHER, below); "magestand"
# since game 0.161.0 (THE MAGE'S STAND TOGETHER); "cloth" since game 0.161.0
# (CUT THE CLOTH TOGETHER).
INSTANCED_PLACES = frozenset({"endless", "healerrun", "descent", "forge", "magestand", "cloth"})
# THE FORGE TOGETHER (game 0.160.0). Its fire sprites are booked now, so its
# room must hold one run: a party's, for the games that say they play it as
# one ("fp" in the hello, FORGE_ROOMS) - the first in runs the heat, the
# floods and the sprites, and the others follow its line - and otherwise a
# room per account even in a party (instance_room()): a game from before runs
# its own sprites, and two runs in one room would book only the leader's.
SOLO_PLACES = frozenset({"forge"})
# Said in the welcome ("fr"), and by a game in its hello ("fp"): this server
# seats a party's Forge together for the games that say so.
FORGE_ROOMS = 1
# THE ENDLESS IS BOOKED (game 0.159.0). Its elites and bosses roll loot into a
# chest (/api/minigames/kill), so they are counted as a field's monsters are -
# every arena its own book, a party's or one player's - and a chest kill can
# be paid against that count (ELUSION_ENDLESS_RECEIPTS, minigames/). The
# Healer's Run and the Descent pay nothing per kill and stay unbooked.
BOOKED_RUNS = frozenset({"endless", "forge"})


def run_brings(place):
    """The enemy ids a booked run brings mid-run (the Endless's elites and
    bosses, the Forge's fire sprites, from gamedata.json's schedules), or none
    for any other area."""
    if place not in BOOKED_RUNS or gamedata is None:
        return frozenset()
    schedule = getattr(gamedata, place.upper(), None) or {}
    return frozenset(str(e) for key in ("elites", "bosses", "sprites") for e in list(schedule.get(key) or []))
# Said in the welcome ("hr"): this server seats the Healer's Run a room per
# party, so a game may say it is there (game 0.105.0). A game against a server
# without it plays the run alone, as before.
HEALER_ROOMS = 1
# Said in the welcome ("ms"): this server seats the Mage's Stand a room per
# party (game 0.161.0, THE MAGE'S STAND TOGETHER), so a game may say it is
# there. A game against a server without it plays the Stand alone, as before.
MAGE_ROOMS = 1
# Said in the welcome ("cc"): this server seats Cut the Cloth a room per party
# (game 0.161.0, CUT THE CLOTH TOGETHER). A game against a server without it
# cuts its cloth alone, as before.
CLOTH_ROOMS = 1
# Said in the welcome ("dr"): this server seats the Descent a room per party
# (game 0.126.0), so a party may run it together. A game against a server
# without it plays the Descent alone, as before.
DESCENT_ROOMS = 1
# The tank's aura rings, the only effect drawn on the body itself - and
# "down" (game 0.186.0): a player down in a Forge party, drawn see-through on
# every screen. A game sending it to a server without it has its whole state
# refused, so this ships first.
EFFECTS = ("ring", "firering", "down")
POSITION_LIMIT = 100000.0
# A game's own clock, in milliseconds since it started (Godot's ticks): what
# "ts" may be. Past this it is not a clock a game has been running.
MAX_CLOCK = 2 ** 42
# The steps one game's state may put in one tick's moves: a game sends ten a
# second and a tick is a tenth, so more than this is a burst, of which the
# newest are kept.
MAX_STEPS_PER_TICK = 4

# ATTACKS (game 0.19.0): the pictures of attacks, and what each may be.
#   slash   a warrior's slash wave: from where it starts, toward (tx, ty)
#   axe     the Double Axe thrown at (tx, ty); flags 2 wide, 4 bloody
#   recall  the Double Axe called back
#   stalag  a mage's stalagmite at (tx, ty); flag 128 critical (game 0.71.0)
#   meteor  a Meteorite meteor at (tx, ty), `delay` ms after the cast; flag 1 pulls
#   dyn     a stick of Dynamite from (ox, oy) to (tx, ty), `delay` ms after the throw
#   orb     a healer's orb from (ox, oy) toward (tx, ty)
#   heal    a healer's aura dropped at (tx, ty) (game 0.40.0) - and the word
#           that the players it reaches are healed: THE AURA'S HEALS below
#   laser   a healer's Gold Staff beam, from where it started (ox, oy) to where
#           it ended (tx, ty), one each tick while it is held (game 0.175.1)
#   ring    a warrior's axe barrier round where it stands (ox, oy) - flag 1 up,
#           or still up (every two seconds while it is), 0 put away (game
#           0.179.0)
#   chain   a mage's chain lightning from where it stands (ox, oy) to the
#           first monster it struck (tx, ty) - flag 1 the Meteorite's rain
#           (game 0.181.0); each game finds the rest of the chain itself
#   dome    a tank's fire dome planted at (tx, ty) - flag 1 the Inferno, 2
#           the sticks round it (game 0.182.0); a picture burns up the
#           bullets on the screen that draws it and hurts nothing
#   heat    how hot the tank's dome at (tx, ty) is now, 0 to 255 in the flags,
#           from the tank (ox, oy) - a few a second while it heats (game
#           0.186.0), so its colour is the same on every screen. A game
#           without it ignores it (remoteplayer.gd keeps only its KINDS).
# The highest aim a state may carry: whole degrees, 0 to 359 (game 0.41.0).
MAX_AIM_DEGREES = 359
ATTACK_KINDS = ("slash", "axe", "recall", "stalag", "meteor", "dyn", "orb", "heal", "laser", "ring", "chain", "dome",
                "heat")
MAX_ATTACKS_PER_MESSAGE = 16
# How far from its origin an attack may land: a cursor across the screen.
ATTACK_REACH = 1000.0
# How far an attack's origin may be from where its player last said it stood:
# a state is a tenth of a second old at most, and nobody runs this far in one.
ATTACK_ORIGIN_SLACK = 400.0
MAX_ATTACK_DELAY_MS = 3000
MAX_ATTACK_FLAGS = 255
# LEVERS (game 0.19.0): a node path in the area's scene, and how many one area
# may remember.
LEVER_PATTERN = re.compile(r"^[A-Za-z0-9_/-]{1,128}$")
MAX_LEVERS_PER_AREA = 32
# LEVERS ONLY FROM NEAR (0.158.0): how far from a lever a pull is taken. The
# game's own reach is a circle of 24 px round it (lever.tscn) touched by the
# player's body; the rest is the body, a held step and a state a tenth of a
# second old. The Field's two levers are 250 px apart.
LEVER_REACH = 160.0
# Said in the welcome: this server passes attacks and levers on (1), and
# puts attacks inside the tick for a game that asks (2, game 0.76.0).
RELAY_VERSION = 2

# ATTACKS RIDE THE TICK (game 0.76.0). Every attack picture went to everyone
# else in the area the moment it came in, a frame of its own to each: with N
# players fighting that is N x N frames a second for every attack each makes,
# and at 128 bots in one area (swarm.py) it was 16,000 frames a second, 44% of
# this process and most of the rest in the socket writes under them. The
# moves already go out once a tick, one frame to each player; the attacks
# made since the last tick now go inside it ("x"), so N players cost N frames
# a tick however hard they fight. Nothing is later than its picture needs:
# the other games play attacks back on the maker's own clock, PLAYBACK_DELAY
# (two ticks) behind, exactly as they play the steps that already waited for
# the tick (remoteplayer.gd). A game says it can in its hello ("xt": 1); any
# other is sent every attack on its own, as it came, as before.
TICK_ATTACKS = 1

# THE RUN BETWEEN A PARTY (game 0.93.3): said in the welcome ("en"), and by a
# game that speaks it in its hello. A message is at most MAX_RUN_BYTES (a part
# of the whole swarm, to a game that walked in); hits at most MAX_RUN_HITS a
# message, on a slot below RUN_SLOTS; the leader's keys at most these sizes.
RUN_VERSION = 1
MAX_RUN_BYTES = 32768
MAX_RUN_HITS = 256
# Slots a swarm may number: 8,192 since game 0.148.0's 5,000 slimes (4,096
# before, and a hit on slot 4,096 or above was dropped).
RUN_SLOTS = 8192
RUN_LINE_MOST = 16
RUN_ME_MOST = 8
RUN_BATCHES_MOST = 16
RUN_BATCH_MOST = 700
RUN_FULL_MOST = 12000
RUN_PARTS_MOST = 64
RUN_WHOLE = 2 ** 31
# SLIMES MERGE IN A PARTY (game 0.190.0; the owner, of the marbled slimes in
# party runs: "lets get it all done"). The leader's game decides every merge
# and says it - "mg": [keeper slot, its batch, taken slot, its batch, ...] -
# and now and then what its merged slimes hold - "bg": records the game
# reads. Said in the welcome ("rm"): a game sends neither to a server that
# does not say it, since one unknown key drops the whole message.
RUN_MERGES = 1
RUN_MERGE_MOST = 1024
RUN_BIG_MOST = 2400
RUN_LEADER_KEYS = ("r", "sp", "full", "part", "parts", "mg", "bg")
RUN_KEYS = frozenset(("t", "to", "h", "me", "go", "need") + RUN_LEADER_KEYS)

# THE SERVER OWNS THEIR HEALTH (game 0.87.0). Every monster's health is the
# books' count, not the leader's word: each tick, a room of two or more is sent
# what changed - {"t": "hp", "p": [[monster, health, maximum], ...], "d":
# [monster, ...]} - to every game that said "sh" in its hello. "d" is the
# monsters the count brought to zero: dead on every screen, the leader's own
# too, and judged AGREED at once, so everyone who hit them is paid. A leader
# still says where its monsters stand, how they move and what they throw.
SERVER_HEALTH = 1
# LEAD STRIKES: a leader that says a monster died when the books still count
# it alive, brings one back sooner than its respawn, goes on moving one the
# count killed, or (3 Dec 2026) moves one as no monster could - too quick, a
# jump, off the map (combatbook.py, MONSTER_TOP_SPEED) - is struck
# (combatbook.py _strike()). STRIKES_TO_LOSE inside
# STRIKE_WINDOW hands the area to the next game in line - if there is one -
# and the struck game cannot lead it again for LEAD_BAN_SECONDS. Honest play
# makes about one in a thousand deaths short.
STRIKES_TO_LOSE = 3
STRIKE_WINDOW = 600.0
LEAD_BAN_SECONDS = 600.0

# THE AURA'S HEALS (game 0.40.0). A healer's aura heals every player standing
# in its ring, and sends green blobs that heal the players outside it within
# reach - each game healing its own player, from the picture this server
# passes on. The API's healing check (app.py, _reconcile_heals) would see that
# health as unexplained, so when a healer's "heal" goes through, this server -
# the one place that knows where everybody stands - writes a grant for every
# player in that area within the aura's reach: HEAL_GRANT_ID, 'HP', the share
# of their own maximum the aura gives. Read from the catalogue's healer row
# (aura_heal_share, aura_reach, aura_cooldown); a catalogue without them grants
# nothing.
#   HEAL_REACH_SLACK, HEAL_REACH_PAD  how much further than the reach a player
#                    may stand and still be granted: what this server has is
#                    their last state, up to a tenth of a second old, and their
#                    origin, not their feet.
#   HEAL_COOLDOWN_SLACK  a heal sooner than this share of the cooldown after
#                    the healer's last is passed on as a picture and granted
#                    nothing.
#   HEAL_ROUNDING    hp over the share: the game rounds each tick up.
# THE DAMAGE METER (game 0.81.0): every hit the books count in a room, sent
# once a second to an owner or co-owner there who has the meter open - and to
# nobody else, so it costs the bill nothing while it is shut. What a player
# claimed and what the books booked both go, so the meter shows a hit held to
# its character's bounds. The books are the only source: a hit they never see
# (an area with no map, the books off) is not on the meter either.
METER_ROLES = ("owner", "coowner")
METER_TICKS = 10            # ticks between reports: one a second
METER_MOST_HITS = 2000      # hits kept for one room in one report; past it, counted
# THE FIGHT LOG (game 0.82.0): a report also says which monster each hit
# landed on ("m": id -> [enemy id, name, its maximum health now]) and which
# died since the last ("k"), so a game can time every kill; each hit's element
# (Element.Type, -1 unknown); and what changed the fight ("e"): a boss's health
# raised or lowered by who is fighting it, a player walking in or out, a
# player falling (METER_EVENTS, METER_MOST_EVENTS a report).
METER_EVENTS = ("grew", "shrank", "joined", "left", "fell")
METER_MOST_EVENTS = 64
# THE ENEMY METER, PHASE 1 (game 0.83.0): DAMAGE TAKEN. Each state carries
# running totals - "dt" taken, "dh" healed, "dr" regen, "dte" taken by element
# (only when it changed) - "dx" the biggest hit since the game's last state, and
# "hpa"/"hpm" its real health and most. All optional; a bad one is dropped, the
# state kept. This server turns totals into what each second added: a total
# that goes DOWN is a new character or a restarted game - a new baseline,
# counting nothing - and no one state may add more than METER_TAKEN_MARGIN
# times the most health. Kept only for metered rooms, and never passed on in a
# move or a join: the report's "tk" (user id -> [taken, healed, regen, biggest,
# lowest health, most health, {element: taken}]) is the only place it goes.
METER_TOTAL_MOST = 10 ** 12
METER_HEALTH_MOST = 10 ** 7
METER_TAKEN_MARGIN = 4
# WHAT HIT ME (game 0.85.0, the enemy meter's phase 2): a state may also carry
# "dts", "<monster>:<attack>" -> [hits, damage] all told (only when it moved),
# turned into each second's share like the other totals. At most
# METER_SOURCES_MOST names, each SOURCE_PATTERN; a state adds at most
# METER_HITS_MOST hits to one. The report's "tk" row gains it eighth, and "sn"
# names the monsters (enemy id -> display name).
METER_SOURCES_MOST = 48
METER_HITS_MOST = 200
SOURCE_PATTERN = re.compile(r"\A[a-z0-9_]{1,24}:[a-z0-9_]{1,24}\Z")

HEAL_GRANT_ID = "__spellheal__"
HEAL_REACH_SLACK = 1.25
HEAL_REACH_PAD = 48.0
HEAL_COOLDOWN_SLACK = 0.75
HEAL_ROUNDING = 8
# THE GOLD STAFF'S ROLLS (game 0.180.0). The owner: "healers staff 10% chance
# for double heal 1% chance to heal every allie in the party". A healer
# holding the Gold Staff rolls each aura: HEAL_DOUBLE_FLAG (the game's
# RemoteAttacks.FLAG_DOUBLE, a gold aura) heals twice the share - so its
# grants are twice; HEAL_PARTY_FLAG (FLAG_PARTY) heals every member of the
# healer's party in the area too, wherever they stand - so each of them is
# owed the share as well, once. Honoured only for a healer whose ticket's
# gear holds a Gold Staff she may wear (holds_heal_rolls(), gamedata's
# best_loadout() - "LASER" among its attacks); from anybody else the flags
# grant no more than a plain aura. The cooldown holds either way.
HEAL_DOUBLE_FLAG = 16
HEAL_PARTY_FLAG = 1
HEAL_DOUBLE = 2


def _hash(raw):
    return hashlib.sha256(str(raw or "").encode("utf-8")).hexdigest()


def _connect():
    conn = sqlite3.connect(DB_PATH, timeout=5)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA query_only = 1")
    return conn


def lookup_ticket(raw, now=None):
    """(user_id, identity dict, expires_at, slot) for a ticket that is in date
    and whose login still exists, else None. The API wrote it; this only reads."""
    raw = str(raw or "")
    if not raw or len(raw) > 128:
        return None
    now = int(now if now is not None else time.time())
    conn = _connect()
    try:
        row = conn.execute(
            "SELECT p.user_id, p.identity, p.expires_at, p.slot FROM presence_tickets p"
            " JOIN sessions s ON s.token_hash = p.session_hash"
            " WHERE p.token_hash = ? AND p.expires_at > ? AND s.expires_at > ?",
            (_hash(raw), now, now),
        ).fetchone()
    finally:
        conn.close()
    if row is None:
        return None
    try:
        identity = json.loads(row["identity"])
    except (TypeError, ValueError):
        return None
    if not isinstance(identity, dict):
        return None
    return int(row["user_id"]), identity, int(row["expires_at"]), int(row["slot"])


# The two tables the books write, and the only ones this process ever writes:
# app.py creates them (its schema block), and a database from before them is
# not an error - the rows are dropped and the boot log says so once.
_BOOK_TABLES_MISSING = []
_DEATH_COLUMN_MISSING = []


def stirred_lands(now=None):
    """The lands (Element.Type 1-7) stirring now or whose stir ended within
    STIR_GRACE_SECONDS, from app.py's world_ticks: a monster of one may be
    born with more health than the catalogue's, and the books take its
    leader's word for it (combatbook.AreaBook._stirred_max()). Nothing, when
    the table is not there yet or cannot be read. Runs in a thread."""
    now = int(time.time() if now is None else now)
    try:
        conn = _connect()
        try:
            rows = conn.execute(
                "SELECT element FROM world_ticks WHERE started_at <= ? AND ends_at >= ?",
                (now + 60, now - STIR_GRACE_SECONDS)).fetchall()
        finally:
            conn.close()
    except sqlite3.Error:
        return frozenset()
    return frozenset(int(r["element"]) for r in rows if 1 <= int(r["element"] or 0) <= 7)


# THE SWELL (game 0.97.1): while a land stirs, each of its monsters in the
# Big Field may have (size - 1) more of its kind beside it, which the books
# take as on the map (combatbook.AreaBook._judge_swell()). The size is the
# owner's (world/services.py swell_of()), read here from the settings row
# itself so this process imports none of the API's packages; test_world.py
# holds the two readings together. Shipped on, at twice.
SWELL_DEFAULT = 2
SWELL_MOST = 4


def swell_from(raw):
    """The swell size from the stirring lands' saved settings (`raw`, the
    row's JSON, or None for no row): 1 - nothing added - when it is off,
    the lands are off or the row cannot be read."""
    if raw is None:
        return SWELL_DEFAULT
    try:
        stored = json.loads(raw)
    except (ValueError, TypeError):
        return 1
    if not isinstance(stored, dict) or stored.get("on") is False:
        return 1
    on = stored.get("swell_on", True)
    if isinstance(on, bool) and not on:
        return 1
    size = stored.get("swell_size", SWELL_DEFAULT)
    if isinstance(size, bool) or not isinstance(size, (int, float)):
        return SWELL_DEFAULT
    return min(max(int(round(size)), 2), SWELL_MOST)


def swell_size():
    """swell_from() of the settings row as it is now; 1 when it cannot be
    read. Runs in a thread."""
    try:
        conn = _connect()
        try:
            row = conn.execute("SELECT value FROM server_settings WHERE key = 'world'").fetchone()
        finally:
            conn.close()
    except sqlite3.Error:
        return 1
    return swell_from(row["value"] if row is not None else None)


# THE DIFFICULTY DIALS (game 0.192.0): the owner's "more" and "tougher" for an
# area (world/services.py has the rules and holds them to each area's top when
# they are set). Read here from the row itself, as the swell is; test_world.py
# holds the two readings together. Each book gets its area's: how many of each
# placed monster may stand (a lowered one's old size for DIAL_GRACE_SECONDS),
# and how many times the health a monster may be born with.
DIALS_MORE_MOST = 16
DIALS_TOUGHER_MOST = 300
DIAL_GRACE_SECONDS = 3600
# Read this often - more often than the lands: a game acts on a change
# DIAL_SETTLE_SECONDS (world/services.py, 60 since game 0.194.0) after it,
# and the books must have heard of it first.
DIALS_READ_SECONDS = 5.0
# THE COUNTDOWN (game 0.194.0): for a minute after a change every game still
# acts on what stood before it ("from_more", "from_tougher") - and an older
# game on the new after 15 s - so until DIAL_LATE_SECONDS past it the books
# allow the higher of the two. world/services.py more_allowed() and
# tougher_allowed() say the same; test_world.py holds them together.
DIAL_SETTLE_SECONDS = 60
DIAL_LATE_SECONDS = 30


def _dial_number(value, low, high, fallback):
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return fallback
    return int(min(max(int(round(value)), low), high))


def dials_from(raw, now=None):
    """{area: (more, tougher times)} from the dials row's JSON (`raw`, or None
    for no row), for each area dialled up; {} when it cannot be read."""
    now = time.time() if now is None else now
    try:
        stored = json.loads(raw) if raw else {}
    except (ValueError, TypeError):
        return {}
    if not isinstance(stored, dict):
        return {}
    out = {}
    for area, dial in stored.items():
        if not isinstance(area, str) or not isinstance(dial, dict):
            continue
        more = _dial_number(dial.get("more"), 1, DIALS_MORE_MOST, 1)
        was = _dial_number(dial.get("more_was"), 1, DIALS_MORE_MOST, 1)
        at = _dial_number(dial.get("at"), 0, 2 ** 40, 0)
        tougher = _dial_number(dial.get("tougher"), 0, DIALS_TOUGHER_MOST, 0)
        from_more = _dial_number(dial.get("from_more"), 1, DIALS_MORE_MOST, 1)
        from_tougher = _dial_number(dial.get("from_tougher"), 0, DIALS_TOUGHER_MOST, 0)
        if now - at < DIAL_GRACE_SECONDS:
            more = max(more, was, from_more)
        if now - at < DIAL_SETTLE_SECONDS + DIAL_LATE_SECONDS:
            tougher = max(tougher, from_tougher)
        if more > 1 or tougher > 0:
            out[area] = (more, 1.0 + tougher / 100.0)
    return out


def world_dials(now=None):
    """dials_from() of the row as it is now; {} when it cannot be read. Runs
    in a thread."""
    try:
        conn = _connect()
        try:
            row = conn.execute("SELECT value FROM server_settings WHERE key = 'world_dials'").fetchone()
        finally:
            conn.close()
    except sqlite3.Error:
        return {}
    return dials_from(row["value"] if row is not None else None, now)


def write_books(kills, flags, prune_before=None):
    """Write what the books found: kills as combat_kills rows, flags as
    combat_flags rows ((user_id, area, kind, count, detail, first_at, last_at)),
    and drop rows older than prune_before. Runs in a thread."""
    if not kills and not flags and prune_before is None:
        return
    conn = sqlite3.connect(DB_PATH, timeout=5)
    try:
        if kills:
            rows = [k if "death" in k else dict(k, death="") for k in kills]
            try:
                conn.executemany(
                    "INSERT OR IGNORE INTO combat_kills (at, area, enemy_id, origin, leader_id, user_id,"
                    " slot, verdict, damage, refused, hp_left, max_hp, seconds, death)"
                    " VALUES (:at, :area, :enemy_id, :origin, :leader_id, :user_id, :slot,"
                    " :verdict, :damage, :refused, :hp_left, :max_hp, :seconds, :death)", rows)
            except sqlite3.OperationalError as exc:
                # A database app.py has not migrated yet (ONE DEATH IS ONE
                # ROW): the deaths are written as before, unnamed, so a
                # restart of this process ahead of app.py pays every kill.
                if "death" not in str(exc):
                    raise
                if not _DEATH_COLUMN_MISSING:
                    _DEATH_COLUMN_MISSING.append(str(exc))
                    print("[PRESENCE] combat_kills has no death column yet (%s): start app.py "
                          "once to add it - until then a death tried twice may be two rows" % exc,
                          flush=True)
                conn.executemany(
                    "INSERT INTO combat_kills (at, area, enemy_id, origin, leader_id, user_id, slot,"
                    " verdict, damage, refused, hp_left, max_hp, seconds)"
                    " VALUES (:at, :area, :enemy_id, :origin, :leader_id, :user_id, :slot,"
                    " :verdict, :damage, :refused, :hp_left, :max_hp, :seconds)", rows)
        if flags:
            conn.executemany(
                "INSERT INTO combat_flags (user_id, area, kind, count, detail, first_at, last_at)"
                " VALUES (?, ?, ?, ?, ?, ?, ?)", flags)
        if prune_before is not None:
            conn.execute("DELETE FROM combat_kills WHERE at < ?", (int(prune_before),))
            conn.execute("DELETE FROM combat_flags WHERE last_at < ?", (int(prune_before),))
        conn.commit()
    except sqlite3.OperationalError as exc:
        if "no such table" not in str(exc):
            raise
        if not _BOOK_TABLES_MISSING:
            _BOOK_TABLES_MISSING.append(str(exc))
            print("[PRESENCE] the books cannot be written (%s): this database is from "
                  "before them - start app.py once to add the tables" % exc, flush=True)
    finally:
        conn.close()


_POSITIONS_TABLE_MISSING = []


def write_positions(rows, prune_before=None):
    """Write position samples, (at, user_id, slot, area, x, y) each, and drop
    those older than prune_before - in a transaction of its own (see
    POSITION_SAMPLE_SECONDS). Runs in a thread."""
    if not rows and prune_before is None:
        return
    conn = sqlite3.connect(DB_PATH, timeout=5)
    try:
        if rows:
            conn.executemany("INSERT INTO position_samples (at, user_id, slot, area, x, y)"
                             " VALUES (?, ?, ?, ?, ?, ?)", rows)
        if prune_before is not None:
            conn.execute("DELETE FROM position_samples WHERE at < ?", (int(prune_before),))
        conn.commit()
    except sqlite3.OperationalError as exc:
        if "no such table" not in str(exc):
            raise
        if not _POSITIONS_TABLE_MISSING:
            _POSITIONS_TABLE_MISSING.append(str(exc))
            print("[PRESENCE] positions cannot be written (%s): this database is from "
                  "before them - start app.py once to add the table" % exc, flush=True)
    finally:
        conn.close()


_HEALTH_TABLE_MISSING = []
HEALTH_COLUMNS = ("at", "seconds", "connections", "players", "areas", "crowd", "ticks", "late_ticks",
                  "frames_out", "bytes_out", "net_out", "cpu", "load1", "mem_free_mb", "guard", "month_used",
                  "month_from", "affordable")


def write_health(row, prune_before=None):
    """Write one presence_health row (a dict of HEALTH_COLUMNS) and drop those
    older than prune_before, in a transaction of its own. Runs in a thread; a
    database from before the table says so once and loses nothing else."""
    if row is None and prune_before is None:
        return
    conn = sqlite3.connect(DB_PATH, timeout=5)
    try:
        if row is not None:
            conn.execute("INSERT INTO presence_health (%s) VALUES (%s)" % (
                ", ".join(HEALTH_COLUMNS), ", ".join("?" * len(HEALTH_COLUMNS))),
                [row.get(name) for name in HEALTH_COLUMNS])
        if prune_before is not None:
            conn.execute("DELETE FROM presence_health WHERE at < ?", (int(prune_before),))
        conn.commit()
    except sqlite3.OperationalError as exc:
        if "no such table" not in str(exc):
            raise
        if not _HEALTH_TABLE_MISSING:
            _HEALTH_TABLE_MISSING.append(str(exc))
            print("[PRESENCE] the server's health cannot be written (%s): this database is from "
                  "before it - start app.py once to add the table" % exc, flush=True)
    finally:
        conn.close()


def month_bounds(now):
    """(the first second of this UTC month, the first of the next)."""
    t = time.gmtime(int(now))
    start = int(calendar.timegm((t.tm_year, t.tm_mon, 1, 0, 0, 0)))
    year, month = (t.tm_year + 1, 1) if t.tm_mon == 12 else (t.tm_year, t.tm_mon + 1)
    return start, int(calendar.timegm((year, month, 1, 0, 0, 0)))


def read_month(now):
    """THE DATA GUARD, after a restart: (the month's bytes out counted, when
    counting began, the guard's level) from the newest health row this month
    - each row carries the month so far, so pruning old rows loses none of
    it - or (0, None, 0) with none."""
    start, _end = month_bounds(now)
    try:
        conn = sqlite3.connect("file:%s?mode=ro" % DB_PATH, uri=True, timeout=5)
    except sqlite3.OperationalError:
        return 0, None, 0
    try:
        row = conn.execute("SELECT month_used, month_from, guard FROM presence_health WHERE at >= ?"
                           " ORDER BY at DESC, id DESC LIMIT 1", (start,)).fetchone()
    except sqlite3.OperationalError:
        return 0, None, 0
    finally:
        conn.close()
    if row is None or row[1] is None:
        return 0, None, 0
    return int(row[0] or 0), int(row[1]), int(row[2] or 0)


def net_out_bytes(path=None):
    """Bytes the machine has sent since it booted, every interface but
    loopback - the number the host bills (outbound) - or None where there is
    no /proc/net/dev to read (Windows, a Mac)."""
    try:
        with open(path or NET_DEV_PATH, "r", encoding="ascii", errors="replace") as handle:
            lines = handle.read().splitlines()[2:]
    except OSError:
        return None
    total = 0
    seen = False
    for line in lines:
        name, _, counters = line.partition(":")
        fields = counters.split()
        if name.strip() == "lo" or len(fields) < 9:
            continue
        try:
            total += int(fields[8])   # receive has eight columns; transmit bytes is the ninth
        except ValueError:
            continue
        seen = True
    return total if seen else None


def mem_free_mb(path=None):
    """MemAvailable in whole MB - what a new process could have without
    swapping - or None where there is no /proc/meminfo."""
    try:
        with open(path or MEMINFO_PATH, "r", encoding="ascii", errors="replace") as handle:
            for line in handle:
                if line.startswith("MemAvailable:"):
                    return int(line.split()[1]) // 1024
    except (OSError, ValueError, IndexError):
        return None
    return None


def load_one():
    """The machine's one-minute load average, or None (Windows)."""
    try:
        return round(os.getloadavg()[0], 2)
    except (AttributeError, OSError):
        return None


def aura_numbers():
    """(share, reach, cooldown) of the healer's aura, from the catalogue -
    a share of 0 when it has none."""
    if gamedata is None:
        return 0.0, 0.0, 0.0
    row = (gamedata.COMBAT.get("classes") or {}).get("healer") or {}
    try:
        share = float(row.get("aura_heal_share", 0) or 0)
        reach = float(row.get("aura_reach", 0) or 0)
        cooldown = float(row.get("aura_cooldown", 0) or 0)
    except (TypeError, ValueError):
        return 0.0, 0.0, 0.0
    if not (math.isfinite(share) and math.isfinite(reach) and math.isfinite(cooldown)):
        return 0.0, 0.0, 0.0
    return max(share, 0.0), max(reach, 0.0), max(cooldown, 0.0)


def _vigour_of(conn, user_id, slot, at):
    """The max health a VIGOUR meal in force at `at` adds to this character
    (consuming/'s food_buffs, 0.74.0), or 0 - also when the table is not there
    yet, which is a server from before meals and changes nothing."""
    try:
        row = conn.execute("SELECT amount FROM food_buffs WHERE user_id = ? AND slot = ?"
                           " AND kind = 'VIGOUR' AND ends_at > ?", (user_id, slot, at)).fetchone()
    except sqlite3.OperationalError:
        return 0
    return max(0, int(row["amount"] or 0)) if row is not None else 0


def write_heal_grants(rows, at):
    """THE AURA'S HEALS: for each (user_id, slot, share), a consume_grants row
    of that share of the character's own maximum hp, as app.py derives it -
    gamedata.max_stats_for() with what it is wearing - and a VIGOUR meal's
    health on top while it lasts (0.74.0). Runs in a thread. Returns the rows
    written."""
    if not rows or gamedata is None:
        return []
    conn = sqlite3.connect(DB_PATH, timeout=5)
    conn.row_factory = sqlite3.Row
    out = []
    try:
        for user_id, slot, share in rows:
            row = conn.execute("SELECT class_id, level, equipment FROM saves WHERE user_id = ? AND slot = ?",
                               (int(user_id), int(slot))).fetchone()
            if row is None:
                continue
            try:
                worn = json.loads(row["equipment"]) if row["equipment"] else {}
            except (TypeError, ValueError):
                worn = {}
            stats = gamedata.max_stats_for(row["class_id"], int(row["level"] or 1),
                                           worn if isinstance(worn, dict) else {})
            if not stats:
                continue
            # A VIGOUR MEAL RAISES THE MAXIMUM the share is of (0.74.0): the
            # healed player's game heals that share of its buffed health, and
            # a grant sized on the bare one would leave the rest unexplained.
            top = int(stats["max_hp"]) + _vigour_of(conn, int(user_id), int(slot), int(at))
            amount = int(math.ceil(float(top) * float(share))) + HEAL_ROUNDING
            out.append((int(user_id), int(slot), HEAL_GRANT_ID, "HP", amount, int(at)))
        if out:
            conn.executemany("INSERT INTO consume_grants (user_id, slot, item_id, target, amount, at)"
                             " VALUES (?, ?, ?, ?, ?, ?)", out)
            conn.commit()
    except sqlite3.OperationalError as exc:
        if "no such table" not in str(exc):
            raise
        print("[PRESENCE] a heal cannot be written down (%s): start app.py once to add the table" % exc,
              flush=True)
        return []
    finally:
        conn.close()
    return out


def holds_heal_rolls(identity):
    """THE GOLD STAFF'S ROLLS: whether this ticket's healer holds a Gold Staff
    she may wear - a weapon whose attack is the beam ("LASER"), by gamedata's
    best_loadout(), the books' own reading of a ticket's gear. A ticket with
    no "gear" (an older API's) reads as the whole catalogue, as the books do."""
    if gamedata is None or not isinstance(identity, dict):
        return False
    try:
        level = max(1, int(identity.get("lvl", 1) or 1))
    except (TypeError, ValueError):
        level = 1
    gear = identity.get("gear") if "gear" in identity else None
    if gear is None:
        level = 10 ** 6
    try:
        return "LASER" in gamedata.best_loadout(gear, "healer", level)[2]
    except Exception:  # noqa: BLE001
        return False


def parties_of(user_ids):
    """{user_id: party_id} for those of these accounts that are in a party."""
    ids = [int(u) for u in user_ids]
    if not ids:
        return {}
    conn = _connect()
    try:
        marks = ",".join("?" * len(ids))
        rows = conn.execute("SELECT user_id, party_id FROM party_members WHERE user_id IN (%s)" % marks,
                            ids).fetchall()
    except sqlite3.OperationalError as exc:
        if "no such table" not in str(exc):
            raise
        return {}
    finally:
        conn.close()
    return {int(r["user_id"]): int(r["party_id"]) for r in rows}


def teleport_to(user_id, area):
    """(x, y) where staff sent this player in `area` in the last
    TELEPORT_KEEP_SECONDS, or None (HELD TO A WALK). Read in a thread."""
    conn = _connect()
    try:
        row = conn.execute("SELECT area, x, y FROM pending_teleports WHERE user_id = ? AND issued_at >= ?",
                           (int(user_id), int(time.time()) - TELEPORT_KEEP_SECONDS)).fetchone()
    except sqlite3.OperationalError as exc:
        if "no such table" not in str(exc):
            raise
        return None
    finally:
        conn.close()
    if row is None or str(row["area"]) != str(area):
        return None
    return float(row["x"]), float(row["y"])


def still_valid(ticket_hashes, now=None):
    """Which of these ticket hashes are in date with their login alive."""
    hashes = list(ticket_hashes)
    if not hashes:
        return set()
    now = int(now if now is not None else time.time())
    conn = _connect()
    try:
        marks = ",".join("?" * len(hashes))
        rows = conn.execute(
            "SELECT p.token_hash FROM presence_tickets p"
            " JOIN sessions s ON s.token_hash = p.session_hash"
            " WHERE p.token_hash IN (%s) AND p.expires_at > ? AND s.expires_at > ?" % marks,
            (*hashes, now, now),
        ).fetchall()
    finally:
        conn.close()
    return {r["token_hash"] for r in rows}


class Player:
    """One connected game."""

    def __init__(self, ws, user_id, ticket_hash, identity, expires_at, slot=-1):
        self.ws = ws
        self.user_id = user_id
        # Which character: the books keep it on the fighter, but the books may
        # be off, and THE AURA'S HEALS need it whatever they are.
        self.slot = slot
        # When this player last dropped an aura that was written down
        # (time.monotonic()).
        self.last_aura = float("-inf")
        self.ticket_hash = ticket_hash
        self.identity = identity
        self.expires_at = expires_at
        # What the books know of this player: which character, how hard it can
        # hit and how fast it walks (the ticket), where it stands (its states).
        self.fighter = combatbook.Fighter(user_id, slot) if BOOKS else None
        if self.fighter is not None:
            self.fighter.set_bounds(gamedata.combat_bounds(identity), time.time())
        # The room it is in (game 0.79.0): its area, or a second room of it
        # ("field#2") while THE DATA GUARD caps a crowd - and the area as its
        # game knows it.
        self.area = ""
        self.place = ""
        self.x = 0.0
        self.y = 0.0
        # THE DATA GUARD's half rate: what its body was doing at its last step
        # passed on, and its steps counted, for every other one.
        self.look = None
        self.parity = 0
        # Where its last position sample put it, (area, x, y) rounded; None
        # before the first (POSITION_SAMPLE_SECONDS).
        self.sampled = None
        self.anim = "idledown"
        self.fx = []
        self.pet = ""
        # Where its aim ring points and its health (game 0.41.0); -1 for none.
        self.aim = -1
        self.hp = -1
        # The game's clock at its newest state (-1: it sends none), and every
        # step since the last tick, for the moves.
        self.clock = -1
        self.steps = []
        self.dirty = False
        self.dropped = False
        self.tokens = BURST
        self.stamp = time.monotonic()
        # A LEADER ANSWERING: allowance for the needs this server sent it.
        self.need_credit = 0.0
        self.need_credit_until = 0.0
        # A FLOOD IS NOT A CROWD: the bytes of "w" and "en" it may still
        # send, the need's share, and what was held back (and when said).
        self.byte_tokens = float(RUN_BYTES_BURST)
        self.byte_stamp = self.stamp
        self.need_bytes = 0.0
        self.bytes_held = 0
        self.bytes_said_at = -BYTES_HELD_REPORT_SECONDS
        # user id -> when its last "need" bought this game allowance.
        self.credited = {}
        # The shared-monster wire this game speaks (0: none), and when it
        # walked into its current area - the leader is the earliest.
        self.version = 0
        self.joined_at = 0.0
        # HELD TO A WALK: the distance it may still cover at once, when that
        # was worked out (monotonic), whether its next step may land anywhere,
        # when a sync last allowed that, how many steps were held, and the
        # last answer about a staff teleport (and when it was asked).
        self.walk_room = 0.0
        self.walk_at = 0.0
        # Where its game last said it stands (x, y): what a rebuilt world
        # snaps to at once.
        self.claim = (0.0, 0.0)
        self.snap_next = False
        self.sync_snap_at = -SYNC_SNAP_SECONDS
        self.held_moves = 0
        self.levers_refused = 0
        self.tele_asked_at = -TELEPORT_ASK_SECONDS
        self.tele_dest = None
        # ATTACKS RIDE THE TICK: this game takes them inside the moves.
        self.tick_attacks = False
        # THE SERVER OWNS THEIR HEALTH: this game draws the books' count.
        self.server_health = False
        # THE RUN BETWEEN A PARTY (0.93.3): this game speaks "en".
        self.runs = False
        # THE FORGE TOGETHER (0.160.0): this game plays a party's Forge as one
        # run ("fp" in its hello), so it may be seated with its party there.
        self.forge_party = False
        # THE DAMAGE METER (0.81.0): this game has it open. Only an owner's or
        # a co-owner's can (METER_ROLES).
        self.meter = False
        # THE ENEMY METER (0.83.0): its last totals ([taken, healed, regen], None
        # before the first), its last by element (None before the first), its
        # real health and most (-1 unknown), and this second's share
        # (took_now(), None while nothing is kept).
        self.totals = None
        self.by_element = None
        # WHAT HIT ME (0.85.0): its last "<monster>:<attack>" totals.
        self.by_source = None
        self.hpa = -1
        self.hpm = -1
        self.took = None
        # PARTY VOICE: in it, and the party it was in when it last checked.
        self.voice = False
        self.voice_party = 0
        self.voice_tokens = VOICE_BURST
        self.voice_stamp = time.monotonic()
        # ONLY WHAT IS NEAR (0.89.0): the others its game draws now - sent a
        # "join" and no "leave" since - and its party (0: none), read at hello
        # and every sweep.
        self.sees = set()
        self.party = 0

    @property
    def shares(self):
        return self.version >= SHARED_VERSION

    @property
    def where(self):
        """The area as its game knows it, whatever room it is in."""
        return self.place or self.area.split("#", 1)[0]

    def allow(self):
        """Token bucket: False once the game sends faster than it ever would -
        less what this server asked a leader for (A LEADER ANSWERING)."""
        now = time.monotonic()
        self.tokens = min(BURST, self.tokens + (now - self.stamp) * RATE_PER_SECOND)
        self.stamp = now
        if self.tokens < 1.0:
            if self.need_credit >= 1.0 and now < self.need_credit_until:
                self.need_credit -= 1.0
                return True
            return False
        self.tokens -= 1.0
        return True

    def asked_for_world(self, requester=None):
        """This server just sent this game a "need": allowance to answer it.
        For the game `requester` (a user id), once a NEED_CREDIT_SECONDS - A
        FLOOD IS NOT A CROWD: a game saying "sync" over and over is asked for
        by the server each time, and must not buy its leader allowance without
        end. None (the books' own ask, already once in a few seconds) always."""
        now = time.monotonic()
        if requester is not None:
            last = self.credited.get(requester)
            if last is not None and now - last < NEED_CREDIT_SECONDS:
                return
            if len(self.credited) >= 256:
                self.credited = {k: v for k, v in self.credited.items() if now - v < NEED_CREDIT_SECONDS}
            self.credited[requester] = now
        self.need_credit = min(MAX_NEED_CREDIT, self.need_credit + NEED_MESSAGES)
        self.need_bytes = min(float(MAX_NEED_BYTES), self.need_bytes + NEED_BYTES)
        self.need_credit_until = now + NEED_CREDIT_SECONDS

    def allow_bytes(self, size):
        """A FLOOD IS NOT A CROWD: True when `size` more bytes of "w" or "en"
        fit what this game may send - the bucket, then a need's share."""
        now = time.monotonic()
        self.byte_tokens = min(float(RUN_BYTES_BURST),
                               self.byte_tokens + (now - self.byte_stamp) * RUN_BYTES_PER_SECOND)
        self.byte_stamp = now
        if self.byte_tokens >= size:
            self.byte_tokens -= size
            return True
        if self.need_bytes >= size and now < self.need_credit_until:
            self.need_bytes -= size
            return True
        self.bytes_held += size
        return False

    def allow_voice(self):
        """PARTY VOICE's own bucket, beside allow()."""
        now = time.monotonic()
        self.voice_tokens = min(VOICE_BURST, self.voice_tokens + (now - self.voice_stamp) * VOICE_RATE_PER_SECOND)
        self.voice_stamp = now
        if self.voice_tokens < 1.0:
            return False
        self.voice_tokens -= 1.0
        return True

    def voice_entry(self):
        return {"id": self.user_id, "name": str(self.identity.get("name", ""))}

    def entry(self):
        """Who this is and where, for a join."""
        ident = self.identity
        return {
            "id": self.user_id,
            "name": str(ident.get("name", "")),
            "cls": str(ident.get("cls", "")),
            "lvl": int(ident.get("lvl", 1) or 1),
            "role": str(ident.get("role", "player")),
            "hue": ident.get("hue"),
            "guild": str(ident.get("guild", "")),
            "x": self.x, "y": self.y, "m": self.anim, "fx": list(self.fx), "pet": self.pet,
            "ts": self.clock,
            "aim": self.aim, "hp": self.hp,
            # Whether this game shares monsters: one that does not cannot be
            # hit by them, so a leader's monsters do not chase it.
            "v": self.version,
        }

    def move(self):
        return [self.user_id, self.x, self.y, self.anim, list(self.fx), self.pet, self.clock,
                self.aim, self.hp]

    def take_steps(self):
        """Every step since the last tick, oldest first - or the newest alone
        when none were kept. A game's ten states a second and the server's ten
        ticks are two clocks, so two states often land in one tick: sending
        only the newest left a hole a fifth of a second wide in what the
        others had to play back, and they lurched across it."""
        steps, self.steps = self.steps, []
        return steps or [self.move()]


def clean_state(msg, allowed_pets):
    """The state a game sent, checked, or None when it is not one. Every field
    has one shape; anything else is a modified client or a bug, and either way
    it is not drawn on somebody else's screen."""
    area = msg.get("a")
    if not isinstance(area, str) or not AREA_PATTERN.match(area):
        return None
    out = {"area": area}
    for key in ("x", "y"):
        value = msg.get(key)
        if isinstance(value, bool) or not isinstance(value, (int, float)):
            return None
        value = float(value)
        if not math.isfinite(value) or abs(value) > POSITION_LIMIT:
            return None
        out[key] = round(value, 1)
    anim = msg.get("m", "idledown")
    if not isinstance(anim, str) or not ANIM_PATTERN.match(anim):
        return None
    out["anim"] = anim
    fx = msg.get("fx", [])
    if not isinstance(fx, list) or len(fx) > len(EFFECTS) or any(f not in EFFECTS for f in fx):
        return None
    out["fx"] = sorted(set(fx))
    # A PET YOU HOLD, OR NONE. The ticket lists the pets the account holds (the
    # character's bag and the bank); a game claiming another one is shown with
    # no pet rather than refused - a summon the server has not heard about yet
    # is more likely than a forgery, and nothing is lost by drawing nothing.
    pet = msg.get("pet", "")
    out["pet"] = pet if isinstance(pet, str) and pet in allowed_pets else ""
    # THE GAME'S CLOCK, optional: a game from before 0.19.0 sends none.
    out["ts"] = -1
    if "ts" in msg:
        clock = clean_clock(msg.get("ts"))
        if clock is None:
            return None
        out["ts"] = clock
    # THEIR AIM AND THEIR HEALTH (game 0.41.0), optional: where the aim ring's
    # ball points, in whole degrees, and health in whole percent, for the
    # others to draw ("i want players to see everything i see"). A game from
    # before sends neither: -1.
    for key, high in (("aim", MAX_AIM_DEGREES), ("hp", 100)):
        out[key] = -1
        if key in msg:
            value = _whole(msg.get(key), -1, high)
            if value is None:
                return None
            out[key] = value
    out.update(clean_taken(msg))
    return out


def clean_taken(msg):
    """THE ENEMY METER's fields of a state (game 0.83.0), each checked on its
    own: a bad one is left out and the rest kept - a meter is not worth losing
    a player's step over."""
    out = {}
    for key in ("dt", "dh", "dr"):
        if key in msg:
            value = _whole(msg.get(key), 0, METER_TOTAL_MOST)
            if value is not None:
                out[key] = value
    most = _whole(msg.get("hpm"), 1, METER_HEALTH_MOST) if "hpm" in msg else None
    if most is not None:
        health = _whole(msg.get("hpa"), 0, most)
        if health is not None:
            out["hpm"], out["hpa"] = most, health
    if "dx" in msg:
        value = _whole(msg.get("dx"), 0, METER_TOTAL_MOST)
        if value is not None:
            out["dx"] = value
    raw = msg.get("dte")
    if isinstance(raw, dict) and len(raw) <= MAX_ELEMENT + 1:
        elements = {}
        for key, value in raw.items():
            element = _whole(int(key) if isinstance(key, str) and key.isdigit() else key, 0, MAX_ELEMENT)
            value = _whole(value, 0, METER_TOTAL_MOST)
            if element is not None and value is not None:
                elements[element] = value
        out["dte"] = elements
    raw = msg.get("dts")
    if isinstance(raw, dict) and len(raw) <= METER_SOURCES_MOST:
        sources = {}
        for key, value in raw.items():
            if not isinstance(key, str) or not SOURCE_PATTERN.match(key):
                continue
            if not isinstance(value, list) or len(value) != 2:
                continue
            hits, damage = _whole(value[0], 0, METER_TOTAL_MOST), _whole(value[1], 0, METER_TOTAL_MOST)
            if hits is not None and damage is not None:
                sources[key] = (hits, damage)
        out["dts"] = sources
    return out


def clean_clock(value):
    """A game's clock in whole milliseconds, or None when it is not one."""
    return _whole(value, 0, MAX_CLOCK)


def _whole(value, low, high):
    """A whole number in [low, high], or None. A whole float is taken as the
    number it is: JSON has no integer type, and Godot may send 3 as 3.0."""
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return None
    if isinstance(value, float):
        if not math.isfinite(value) or value != int(value):
            return None
        value = int(value)
    return value if low <= value <= high else None


def _spot(value):
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return None
    value = float(value)
    if not math.isfinite(value) or abs(value) > POSITION_LIMIT:
        return None
    return round(value, 1)


def clean_attacks(msg, at):
    """A game's attacks, checked: [[kind, ts, ox, oy, tx, ty, delay, flags]],
    or None when the message is not that. `at` is where the player last said
    it stood. Each is passed to other players' games to draw, so every field
    has one shape, as a state's does - and the whole message is refused for one
    bad entry, as a batch of hits is."""
    batch = msg.get("e")
    if not isinstance(batch, list) or not batch or len(batch) > MAX_ATTACKS_PER_MESSAGE:
        return None
    out = []
    for attack in batch:
        if not isinstance(attack, list) or len(attack) != 8:
            return None
        kind = attack[0]
        if not isinstance(kind, str) or kind not in ATTACK_KINDS:
            return None
        clock = clean_clock(attack[1])
        spots = [_spot(v) for v in attack[2:6]]
        delay = _whole(attack[6], 0, MAX_ATTACK_DELAY_MS)
        flags = _whole(attack[7], 0, MAX_ATTACK_FLAGS)
        if clock is None or None in spots or delay is None or flags is None:
            return None
        ox, oy, tx, ty = spots
        if math.hypot(ox - at[0], oy - at[1]) > ATTACK_ORIGIN_SLACK:
            return None
        if math.hypot(tx - ox, ty - oy) > ATTACK_REACH:
            return None
        out.append([kind, clock, ox, oy, tx, ty, delay, flags])
    return out


def clean_lever(msg):
    """(name, on) for a lever pull, or None."""
    name = msg.get("n")
    on = msg.get("on")
    if not isinstance(name, str) or not LEVER_PATTERN.match(name) or not isinstance(on, bool):
        return None
    return name, on


def clean_hits(msg):
    """A follower's hits, checked: [[monster id, damage, element], ...], or
    None when it is not that. Whole numbers only, each in range - a hit is
    passed to another player's game, and that game should never have to ask
    whether "damage" is a number."""
    batch = msg.get("p")
    if not isinstance(batch, list) or not batch or len(batch) > MAX_HITS_PER_MESSAGE:
        return None
    out = []
    for hit in batch:
        if not isinstance(hit, list) or len(hit) != 3:
            return None
        if any(isinstance(v, bool) or not isinstance(v, int) for v in hit):
            return None
        monster, damage, element = hit
        if not (0 <= monster <= MAX_MONSTER_ID and 1 <= damage <= MAX_HIT
                and 0 <= element <= MAX_ELEMENT):
            return None
        out.append([monster, damage, element])
    return out


def _whole_list(value, most, low=-RUN_WHOLE, high=RUN_WHOLE - 1):
    """`value` if it is a list of at most `most` whole numbers in [low, high]."""
    if not isinstance(value, list) or len(value) > most:
        return None
    for v in value:
        if isinstance(v, bool) or not isinstance(v, int) or not low <= v <= high:
            return None
    return value


def clean_run(msg, leads):
    """THE RUN BETWEEN A PARTY: an "en" message checked, without "t" and "to",
    or None when it is not one. `leads`: whether its game leads the room - the
    run's line, the slimes born and everything are the leader's alone. Whole
    numbers only, each list bounded: it goes to other players' games."""
    if any(key not in RUN_KEYS for key in msg):
        return None
    out = {}
    for key in RUN_LEADER_KEYS:
        if key in msg and not leads:
            return None
    if "r" in msg:
        if _whole_list(msg["r"], RUN_LINE_MOST) is None:
            return None
        out["r"] = msg["r"]
    if "sp" in msg:
        batches = msg["sp"]
        if not isinstance(batches, list) or len(batches) > RUN_BATCHES_MOST:
            return None
        if any(_whole_list(b, RUN_BATCH_MOST) is None for b in batches):
            return None
        out["sp"] = batches
    if "full" in msg:
        if _whole_list(msg["full"], RUN_FULL_MOST) is None:
            return None
        part, parts = msg.get("part", 0), msg.get("parts", 1)
        if _whole_list([part, parts], 2, 0, RUN_PARTS_MOST) is None or part >= parts:
            return None
        out.update({"full": msg["full"], "part": part, "parts": parts})
    elif "part" in msg or "parts" in msg:
        return None
    if "mg" in msg:
        merges = _whole_list(msg["mg"], RUN_MERGE_MOST, 0, RUN_WHOLE - 1)
        if merges is None or len(merges) % 4 or any(merges[k] >= RUN_SLOTS for k in range(0, len(merges), 2)):
            return None
        out["mg"] = merges
    if "bg" in msg:
        if _whole_list(msg["bg"], RUN_BIG_MOST, 0, RUN_WHOLE - 1) is None:
            return None
        out["bg"] = msg["bg"]
    if "h" in msg:
        hits = msg["h"]
        if not isinstance(hits, list) or len(hits) > MAX_RUN_HITS:
            return None
        for hit in hits:
            if _whole_list(hit, 3) is None or len(hit) != 3:
                return None
            if not (0 <= hit[0] < RUN_SLOTS and 0 <= hit[1] < RUN_WHOLE and 1 <= hit[2] <= MAX_HIT):
                return None
        out["h"] = hits
    if "me" in msg:
        if _whole_list(msg["me"], RUN_ME_MOST) is None:
            return None
        out["me"] = msg["me"]
    for key in ("go", "need"):
        if key in msg:
            if msg[key] != 1 or isinstance(msg[key], bool):
                return None
            out[key] = 1
    if not out:
        return None
    return out


class PresenceServer:
    def __init__(self, sweep_seconds=None, tick_seconds=None):
        self.players = {}     # user_id -> Player
        self.rooms = {}       # area -> set of Player
        self.leaders = {}     # area -> Player running its monsters
        self.levers = {}      # area -> {lever name: on}, the latest pulled last
        self.sweep_seconds = SWEEP_SECONDS if sweep_seconds is None else sweep_seconds
        self.tick_seconds = TICK_SECONDS if tick_seconds is None else tick_seconds
        self.flush_seconds = FLUSH_SECONDS
        self.kills_flush_seconds = KILLS_FLUSH_SECONDS
        self.position_sample_seconds = POSITION_SAMPLE_SECONDS
        self._positions_at = 0.0
        self._positions_pruned_at = 0.0
        self._tasks = []
        self._closing = set()
        # THE BOOKS: one per area that has a map, kept while the process runs.
        self.books = {}       # area -> combatbook.AreaBook
        # LEAD STRIKES: (area, user id) -> when each strike in the window came,
        # and (area, user id) -> until when that game may not lead there.
        self.strikes_for = {}
        self.lead_bans = {}
        self._kills = []      # combat_kills rows not yet written
        self._flags = {}      # (user_id, area, kind) -> [count, detail, first_at, last_at]
        self._pruned_at = 0.0
        self._book_errors = 0
        # The lands the books count stirred monsters for, and when last read.
        self.stirred = frozenset()
        self.swell = 1
        # THE DIFFICULTY DIALS (game 0.192.0): area -> (more, tougher times),
        # and when last read.
        self.dials = {}
        self._dials_at = -1e9
        self._stirred_at = -1e9
        # THE AURA'S HEALS not yet written: (user_id, slot, share).
        self._heals = []
        # ATTACKS RIDE THE TICK: area -> [[maker id, attacks], ...] since the
        # last tick, for the games that take them there.
        self._tick_attacks = {}
        # The beats the tick has run, and the ones it fell a whole beat
        # behind on (tick_loop).
        self.ticks = 0
        self.late_ticks = 0
        # How many turns of each clock went wrong and were passed over (_turn()),
        # and when each was last said in the log, with its count then.
        self.clock_errors = {}
        self._clock_said = {}
        # HOW ITS MINUTES WENT (game 0.78.0): every frame sent and its bytes,
        # counted by _out() and _send(); and where the last health row left
        # each counter, so a row holds its own minute (take_health()).
        self.frames_out = 0
        self.bytes_out = 0
        self.health_seconds = HEALTH_SECONDS
        self._health_mark = None
        self._health_pruned_at = 0.0
        # THE DATA GUARD (game 0.79.0): its level (GUARD_LEVELS), when it last
        # moved, the month's bytes out counted and from when, the last few
        # minutes' rates, and what it can afford a second.
        self.transfer_gib = TRANSFER_GIB
        self.guard = 0
        self._guard_moved = float("-inf")
        self.month_start = None
        self.month_used = 0
        self.month_from = None
        self._recent = collections.deque(maxlen=GUARD_RATE_MINUTES)
        self.affordable = None
        # THE DAMAGE METER (game 0.81.0): room -> [[user id, booked, claimed,
        # boss], ...] since the last report, kept only for the rooms someone is
        # metering; the hits past METER_MOST_HITS in a report, counted.
        self._dealt = {}
        self._metered = set()
        self._dealt_over = {}
        # THE FIGHT LOG (0.82.0): room -> {monster id: [enemy id, name, max
        # health]} for every monster hit or killed this report, and room ->
        # [[monster id, boss], ...] for the deaths.
        self._dealt_monsters = {}
        self._killed = {}
        # room -> [[kind, id, detail], ...]: METER_EVENTS since the last report.
        self._events = {}
        # ONLY WHAT IS NEAR (0.89.0): on, and how often the views are looked at.
        self.near = NEAR
        self.view_ticks = VIEW_TICKS
        # HELD TO A WALK: on, and how many steps were held since the start.
        self.hold_moves = HOLD_MOVES
        self.moves_held = 0
        self.levers_refused = 0
        # A FLOOD IS NOT A CROWD: bytes of "w" and "en" not passed on.
        self.bytes_held = 0

    # ---- sending -------------------------------------------------------------
    # EVERYTHING SENT IS COUNTED (game 0.78.0): a frame for each socket a text
    # goes to and its length for each, before compression - the Health tab's
    # "data out", and the number that says when one area needs sending only
    # what is near (DEPLOY.md, "Playing it").

    def _out(self, connections, text):
        if connections:
            self.frames_out += len(connections)
            self.bytes_out += len(text) * len(connections)
            broadcast(connections, text)

    async def _send(self, player, message):
        text = json.dumps(message, separators=(",", ":"))
        self.frames_out += 1
        self.bytes_out += len(text)
        try:
            await player.ws.send(text)
        except ConnectionClosed:
            pass

    def _room_broadcast(self, area, message, skip=None):
        members = [p.ws for p in self.rooms.get(area, ()) if p is not skip]
        if members:
            self._out(members, json.dumps(message, separators=(",", ":")))

    # ---- rooms -------------------------------------------------------------

    def _leave_room(self, player):
        if not player.area:
            return
        area = player.area
        room = self.rooms.get(area)
        if room is not None:
            room.discard(player)
            if not room:
                del self.rooms[area]
            for q in room:
                q.sees.discard(player.user_id)
        player.sees = set()
        # To everyone, drawn or not: a leave for a body a game does not draw
        # takes nothing off, and it keeps every screen right whatever happened.
        self._room_broadcast(area, {"t": "leave", "ids": [player.user_id]})
        self.metered_event(area, "left", player.user_id, str(player.identity.get("name", "")))
        player.area = ""
        player.place = ""
        if area not in self.rooms and area in self.books:
            # NOBODY LEFT: the next game in loads the scene afresh.
            self.books[area].emptied(time.time())
        if area not in self.rooms:
            # And its levers with it: a fresh scene has every lever as built.
            self.levers.pop(area, None)
        if self.leaders.get(area) is player:
            # THE NEXT IN LINE TAKES THE MONSTERS OVER, where they stand: its
            # game has been drawing them all along, so it already knows where
            # every one is and how hurt. The earliest arrival, so the order is
            # one anybody could predict.
            del self.leaders[area]
            heirs = [p for p in self.rooms.get(area, ()) if p.shares]
            allowed = [p for p in heirs if not self.lead_banned(area, p.user_id)]
            if heirs:
                self.leaders[area] = min(allowed or heirs, key=lambda p: (p.joined_at, p.user_id))
                # The new leader's game runs the monsters: it sees everyone.
                self.look(area)
        if player.shares:
            self._announce_lead(area)

    async def _enter_room(self, player, area, room_name=None):
        # THE DATA GUARD: the room it is seated in - the area itself, unless
        # the area is at the guard's crowd cap (_seat()).
        place = area
        area = room_name or self.instance_room(player, place) or self._seat(place)
        room = self.rooms.setdefault(area, set())
        room.add(player)
        player.area = area
        player.place = place
        player.joined_at = time.monotonic()
        player.sees = set()
        if player.shares:
            leader = self.leaders.get(area)
            if leader is None or leader.area != area:
                # Before anybody is drawn: the leader sees everyone.
                self.leaders[area] = player
        # ONLY WHAT IS NEAR: the ones near it drawn on its screen, and it on
        # the screens of those near it (everyone, with ELUSION_NEAR off).
        seen = self._wanted(player)
        player.sees = {q.user_id for q in seen}
        if seen:
            await self._send(player, {"t": "join", "p": [q.entry() for q in seen]})
        await self._send_levers(player)
        watchers = [q for q in room if q is not player and self._wants(q, player)]
        for q in watchers:
            q.sees.add(player.user_id)
        if watchers:
            self._out([q.ws for q in watchers], json.dumps({"t": "join", "p": [player.entry()]},
                                                            separators=(",", ":")))
        self.metered_event(area, "joined", player.user_id, str(player.identity.get("name", "")))
        if not player.shares:
            return
        self._announce_lead(area)
        self._ask_for_world(area, player)

    @property
    def crowd_cap(self):
        """How many players one room holds at THE DATA GUARD's level: no cap,
        GUARD_CROWD, or one."""
        return {2: GUARD_CROWD, 3: 1}.get(self.guard)

    def instance_room(self, player, place):
        """ONE ARENA A PARTY: the room `player` belongs in, in an area every
        party has its own copy of - its party's, or its own with no party or
        at the guard's "alone" - or None for any other area."""
        if place not in INSTANCED_PLACES:
            return None
        if player.party and self.crowd_cap != 1 and (place not in SOLO_PLACES or player.forge_party):
            return "%s#p%d" % (place, int(player.party))
        return "%s#u%d" % (place, int(player.user_id))

    async def rehouse(self):
        """Everyone in an instanced area into the room they belong in now - a
        party made, left or ended since they walked in. Returns how many
        moved."""
        moved = 0
        for p in list(self.players.values()):
            if not p.area or p.place not in INSTANCED_PLACES:
                continue
            want = self.instance_room(p, p.place)
            if want and p.area != want:
                await self._move_room(p, want)
                moved += 1
        return moved

    @staticmethod
    def room_name(place, n):
        return place if n == 1 else "%s#%d" % (place, n)

    def _seat(self, place, taken=None):
        """The first room of this area with a seat: the area itself, then
        "area#2", "area#3"... - counting `taken` (a plan's) when given, the
        rooms as they are otherwise."""
        cap = self.crowd_cap
        if cap is None:
            return place
        n = 1
        while True:
            name = self.room_name(place, n)
            held = taken.get(name, 0) if taken is not None else len(self.rooms.get(name, ()))
            if held < cap:
                return name
            n += 1

    async def _move_room(self, player, name):
        """The same area, another room: the players it saw go from its screen
        - its game is not changing scene, so nothing else would take them off
        - and the new room's come on, with who runs its monsters now."""
        place = player.place
        gone = [q.user_id for q in self.rooms.get(player.area, ()) if q is not player]
        self._leave_room(player)
        if gone:
            await self._send(player, {"t": "leave", "ids": gone})
        player.steps = []
        player.dirty = False
        await self._enter_room(player, place, room_name=name)

    async def reseat(self):
        """Everyone where THE DATA GUARD's crowd cap would seat them now: per
        area, the earliest arrivals first, in the area itself, the rest in its
        second room and on. Tighter, the latest arrivals move out; looser,
        the second rooms come back together. Returns how many moved."""
        by_place = {}
        for p in list(self.players.values()):
            if p.area:
                by_place.setdefault(p.place, []).append(p)
        moved = 0
        for place in sorted(by_place):
            taken = {}
            plan = []
            for p in sorted(by_place[place], key=lambda q: (q.joined_at, q.user_id)):
                name = self.instance_room(p, place) or self._seat(place, taken)
                taken[name] = taken.get(name, 0) + 1
                plan.append((p, name))
            for p, name in plan:
                if p.area and p.area != name:
                    await self._move_room(p, name)
                    moved += 1
        return moved

    # ---- shared monsters ------------------------------------------------------

    def _announce_lead(self, area):
        """Everyone in the area who shares monsters hears who runs them now,
        and how many others share them (the leader sends nothing to nobody)."""
        if not area:
            return
        sharers = [p for p in self.rooms.get(area, ()) if p.shares]
        if not sharers:
            return
        leader = self.leaders.get(area)
        # THE AREA AS THE GAMES KNOW IT: a second room of it is still its area.
        place = area.split("#", 1)[0]
        message = {"t": "lead", "a": place, "id": leader.user_id if leader is not None else -1,
                   "n": len(sharers) - 1 if leader is not None else 0, "b": 1 if self.keeps_books(place) else 0}
        self._out([p.ws for p in sharers], json.dumps(message, separators=(",", ":")))

    def _ask_for_world(self, area, player):
        """The leader sends `player` everything: the monsters as they stand."""
        leader = self.leaders.get(area)
        if leader is None or leader is player or not player.shares:
            return
        leader.asked_for_world(player.user_id)
        self._out([leader.ws], json.dumps({"t": "need", "id": player.user_id}, separators=(",", ":")))

    # ---- the books (combatbook.py) --------------------------------------------

    @staticmethod
    def keeps_books(place):
        """Whether the monsters of this area are booked: books on, an area the
        catalogue has a map of, and not a party's own room (THE RUN BETWEEN A
        PARTY) - except a run whose monsters pay (BOOKED_RUNS, game 0.159.0:
        the Endless's elites and bosses fill a chest, so the server counts
        them as it counts a field's; 0.160.0, the Forge's fire sprites)."""
        return bool(BOOKS and place and place in gamedata.AREAS
                    and (place not in INSTANCED_PLACES or place in BOOKED_RUNS))

    def _book(self, area):
        """The books on this room's monsters, or None: books off, or an area
        the catalogue has no map of. One a room - a second room of an area
        (THE DATA GUARD) has monsters of its own - each with the area's map
        and the area's name, which is what a death is written down under."""
        place = area.split("#", 1)[0] if area else ""
        if not self.keeps_books(place):
            return None
        book = self.books.get(area)
        if book is None:
            book = self.books[area] = combatbook.AreaBook(place, gamedata.AREAS[place])
            book.run_brings = run_brings(place)
            book.stirred_lands = self.stirred
            book.swell = self.swell
            book.more, book.tougher = self.dials.get(place, (1, 1.0))
            book.owns_health = True
            book.on_hit = lambda user_id, booked, claimed, boss, monster=None, element=None, room=area: \
                self.dealt(room, user_id, booked, claimed, boss, monster, element)
            book.on_kill = lambda monster, boss, room=area: self.killed(room, monster, boss)
            book.on_rescale = lambda monster, before, after, room=area: self.metered_event(
                room, "grew" if after > before else "shrank", monster.id, [before, after])
        return book

    def set_stirred(self, lands, swell=1):
        """Every book, and every one made from now on, counts these lands'
        monsters as stirred - and (THE SWELL) each of their monsters in the
        Big Field as `swell` of its kind."""
        self.stirred = frozenset(lands)
        self.swell = int(swell)
        for book in self.books.values():
            book.stirred_lands = self.stirred
            book.swell = self.swell

    def set_dials(self, dials):
        """THE DIFFICULTY DIALS (game 0.192.0): every book, and every one made
        from now on, takes its area's, `dials` {area: (more, tougher times)}."""
        self.dials = dict(dials)
        for book in self.books.values():
            book.more, book.tougher = self.dials.get(book.area, (1, 1.0))

    def _book_safely(self, what, *args):
        """THE BOOKS NEVER BREAK THE RELAY. Whatever a book cannot read, the
        message is still passed on exactly as it would have been."""
        try:
            what(*args)
        except Exception as exc:  # noqa: BLE001
            self._book_errors += 1
            if self._book_errors <= 5 or self._book_errors % 1000 == 0:
                print("[PRESENCE] the books could not read a message (%d so far): %r"
                      % (self._book_errors, exc), flush=True)

    def _book_world(self, player, data):
        book = self._book(player.area)
        if book is None or player.fighter is None:
            return
        now = time.time()
        book.world(player.fighter, data, now)
        if book.needs_full(now):
            # The leader talked about monsters these books never saw (they
            # began after it did): it sends everything to "game 0", which is
            # nobody's - only the books read it.
            player.asked_for_world()
            self._out([player.ws], json.dumps({"t": "need", "id": 0}, separators=(",", ":")))

    def _book_hits(self, player, hits):
        book = self._book(player.area)
        if book is None or player.fighter is None:
            return
        now = time.time()
        for monster, damage, element in hits:
            book.hit(player.fighter, monster, damage, now, element)

    # ---- the damage meter (game 0.81.0) -----------------------------------

    def meter_switch(self, player, msg):
        """{"t": "dm", "on": true|false} - open or shut this game's meter. An
        owner or a co-owner only (the ticket's role); anybody else's is
        passed over, as an unknown message is."""
        on = msg.get("on")
        if not isinstance(on, bool):
            return
        if on and str(player.identity.get("role", "")) not in METER_ROLES:
            return
        player.meter = on
        self._metered = {p.area for p in self.players.values() if p.meter and p.area}

    def dealt(self, room, user_id, booked, claimed, boss, monster=None, element=None):
        """A hit the books in `room` counted (AreaBook.on_hit). Kept only while
        somebody there is metering, and only METER_MOST_HITS a report. With
        the monster (0.82.0) the hit says which it landed on."""
        if room not in self._metered:
            return
        hits = self._dealt.setdefault(room, [])
        if len(hits) >= METER_MOST_HITS:
            self._dealt_over[room] = self._dealt_over.get(room, 0) + 1
            return
        hit = [user_id, int(booked), int(claimed), 1 if boss else 0]
        if monster is not None:
            hit.append(int(monster.id))
            self._remember_monster(room, monster)
            hit.append(element if isinstance(element, int) and not isinstance(element, bool)
                       and 0 <= element <= MAX_ELEMENT else -1)
        hits.append(hit)

    def metered_event(self, room, kind, subject, detail=None):
        """Something that changed a metered room's fight (METER_EVENTS): a
        boss's health (subject its monster id, detail [before, after]), or a
        player in, out or down (subject its user id, detail its name)."""
        if room not in self._metered or kind not in METER_EVENTS:
            return
        events = self._events.setdefault(room, [])
        if len(events) < METER_MOST_EVENTS:
            events.append([kind, int(subject), detail])

    def killed(self, room, monster, boss):
        """A death the books in `room` saw (AreaBook.on_kill), for the fight
        log's kill times - kept, like the hits, only while it is metered."""
        if room not in self._metered:
            return
        deaths = self._killed.setdefault(room, [])
        if len(deaths) < METER_MOST_HITS:
            deaths.append([int(monster.id), 1 if boss else 0])
            self._remember_monster(room, monster)

    @staticmethod
    def _source_names(names):
        """WHAT HIT ME (0.85.0): enemy id -> the catalogue's display name, for
        the monsters a report's "tk" names."""
        out = {}
        for enemy_id in names:
            row = (gamedata.ENEMIES.get(enemy_id) or {}) if gamedata is not None else {}
            name = str(row.get("display_name", "") or "")
            if name:
                out[enemy_id] = name
        return out

    def _remember_monster(self, room, monster):
        seen = self._dealt_monsters.setdefault(room, {})
        if monster.id not in seen:
            row = gamedata.ENEMIES.get(monster.enemy_id) or {} if gamedata is not None else {}
            seen[monster.id] = [str(monster.enemy_id), str(row.get("display_name", "") or monster.enemy_id),
                                int(monster.max_hp)]

    def meter_report(self):
        """Once a second (METER_TICKS): each metering game gets its room's
        hits since the last report, and who dealt them - name, class, level,
        and the bounds the books hold that character to (damage a second,
        the biggest single hit). Sent even when nobody hit anything, so an
        open meter knows it is live."""
        dealt, over = self._dealt, self._dealt_over
        monsters, deaths, events = self._dealt_monsters, self._killed, self._events
        self._dealt, self._dealt_over = {}, {}
        self._dealt_monsters, self._killed, self._events = {}, {}, {}
        watchers = [p for p in self.players.values() if p.meter and p.area and not p.dropped]
        self._metered = {p.area for p in watchers}
        for p in self.players.values():
            if p.area not in self._metered:
                p.took = None
        for room in self._metered:
            hits = dealt.get(room, [])
            # THE ENEMY METER (0.83.0): everyone in the room with a health,
            # each second - quiet or not, so the log has their health through
            # the fight - and the share is begun again.
            taken = {}
            names = {}
            for p in self.rooms.get(room, ()):
                if p.hpm > 0:
                    took = self.took_now(p)
                    took[4] = p.hpa if took[4] < 0 else took[4]
                    took[5] = p.hpm
                    taken[str(p.user_id)] = took[:6] + [{str(k): v for k, v in sorted(took[6].items())},
                                                        dict(sorted(took[7].items()))]
                    for source in took[7]:
                        names[source.split(":", 1)[0]] = None
                p.took = None
            who = {}
            for user_id in {hit[0] for hit in hits} | {int(k) for k in taken}:
                dealer = self.players.get(user_id)
                if dealer is None:
                    continue
                bounds = (dealer.fighter.bounds if dealer.fighter is not None else None) or {}
                ident = dealer.identity
                who[str(user_id)] = [str(ident.get("name", "")), str(ident.get("cls", "")),
                                     int(ident.get("lvl", 1) or 1), int(round(float(bounds.get("dps", 0) or 0))),
                                     int(bounds.get("max_hit", 0) or 0)]
            text = json.dumps({"t": "dm", "a": room.split("#", 1)[0], "h": hits,
                               "over": over.get(room, 0), "who": who,
                               "m": {str(k): v for k, v in monsters.get(room, {}).items()},
                               "k": deaths.get(room, []), "e": events.get(room, []), "tk": taken,
                               "sn": self._source_names(names)},
                              separators=(",", ":"))
            self._out([p.ws for p in watchers if p.area == room], text)

    def allow_bytes(self, player, size, kind):
        """A FLOOD IS NOT A CROWD: True when this "w" or "en" of `size` bytes
        fits what `player` may send. Past it the message goes nowhere and is
        counted (here and on the player), said in the log at most every
        BYTES_HELD_REPORT_SECONDS a player - never a close."""
        if player.allow_bytes(size):
            return True
        self.bytes_held += size
        now = time.monotonic()
        if now - player.bytes_said_at >= BYTES_HELD_REPORT_SECONDS:
            player.bytes_said_at = now
            print("[PRESENCE] %s sends more than %d KB a second of world and run messages (%s): %d bytes"
                  " held back so far" % (player.identity.get("name", player.user_id), RUN_BYTES_PER_SECOND // 1024,
                                         kind, player.bytes_held), flush=True)
        return False

    def relay_world(self, player, raw, msg):
        """A world message from the area's leader, passed on exactly as sent -
        to one game ("to") or to everyone else in the area who shares monsters.
        From anyone else, nothing: a game that was leader a moment ago and has
        not heard yet does not get to move monsters on screens it no longer
        runs."""
        area = player.area
        if not area or self.leaders.get(area) is not player:
            return False
        if not isinstance(msg.get("d"), dict):
            return False
        self._book_safely(self._book_world, player, msg["d"])
        to = msg.get("to")
        room = self.rooms.get(area, ())
        if to is not None:
            if isinstance(to, bool) or not isinstance(to, int):
                return False
            targets = [p.ws for p in room if p.user_id == to and p.shares and p is not player]
        else:
            targets = [p.ws for p in room if p.shares and p is not player]
        if targets:
            self._out(targets, raw)
        return True

    def relay_hits(self, player, msg):
        """A follower's hits, to the game running the monsters and no other."""
        area = player.area
        leader = self.leaders.get(area) if area else None
        if leader is None or leader is player or not player.shares:
            return False
        hits = clean_hits(msg)
        if hits is None:
            return False
        self._book_safely(self._book_hits, player, hits)
        self._out([leader.ws], json.dumps({"t": "h", "from": player.user_id, "p": hits},
                                          separators=(",", ":")))
        return True

    def relay_run(self, player, msg):
        """THE RUN BETWEEN A PARTY: an "en" message, checked, to the others in
        the room that speak it - "go" and "need" to the leader alone, one with
        "to" to that game alone - never back. Only in an instanced area."""
        area = player.area
        if not area or player.place not in INSTANCED_PLACES or not player.runs:
            return False
        leader = self.leaders.get(area)
        run = clean_run(msg, leader is player)
        if run is None:
            return False
        to = msg.get("to")
        if to is not None and (isinstance(to, bool) or not isinstance(to, int)):
            return False
        room = [p for p in self.rooms.get(area, ()) if p.runs and p is not player]
        if to is not None:
            targets = [p for p in room if p.user_id == to]
        elif "go" in run or "need" in run:
            targets = [p for p in room if p is leader]
        else:
            targets = room
        if not targets:
            return False
        run["t"] = "en"
        run["id"] = player.user_id
        self._out([p.ws for p in targets], json.dumps(run, separators=(",", ":")))
        return True

    # ---- attacks and levers (game 0.19.0) ---------------------------------------

    def relay_attacks(self, player, msg):
        """A player's attacks, checked, to everyone else in the area - never
        back to the player, and never to the books: a picture is not a hit."""
        if not player.area:
            return False
        attacks = clean_attacks(msg, (player.x, player.y))
        if attacks is None:
            return False
        room = self.rooms.get(player.area, ())
        # ATTACKS RIDE THE TICK for the games that take them there; any other
        # hears each as it comes, never its own.
        # ONLY WHAT IS NEAR: a game draws no attack of a player it does not draw.
        if any(p.tick_attacks and p is not player and player.user_id in p.sees for p in room):
            self._tick_attacks.setdefault(player.area, []).append([player.user_id, attacks])
        old = [p.ws for p in room if not p.tick_attacks and p is not player and player.user_id in p.sees]
        if old:
            self._out(old, json.dumps({"t": "x", "id": player.user_id, "e": attacks}, separators=(",", ":")))
        for attack in attacks:
            if attack[0] == "heal":
                self.note_heal(player, attack[4], attack[5], flags=attack[7])
        return True

    def note_heal(self, player, x, y, now=None, flags=0):
        """THE AURA'S HEALS: a healer's aura at (x, y) - everyone in its area
        within reach, the healer too, is owed the aura's share, unless it is
        too soon after the healer's last or the caster is no healer. With the
        Gold Staff's rolls (THE GOLD STAFF'S ROLLS) a doubled aura owes twice
        the share, and one that reached the party owes it to every member in
        the area too. Returns who, for the tests; grant_heals() writes them
        down."""
        share, reach, cooldown = aura_numbers()
        if share <= 0.0 or reach <= 0.0 or str(player.identity.get("cls", "")) != "healer":
            return []
        now = time.monotonic() if now is None else now
        if now - player.last_aura < cooldown * HEAL_COOLDOWN_SLACK:
            return []
        player.last_aura = now
        rolled = int(flags) & (HEAL_DOUBLE_FLAG | HEAL_PARTY_FLAG) if isinstance(flags, int) else 0
        if rolled and not holds_heal_rolls(player.identity):
            rolled = 0
        if rolled & HEAL_DOUBLE_FLAG:
            share *= HEAL_DOUBLE
        within = reach * HEAL_REACH_SLACK + HEAL_REACH_PAD
        room = self.rooms.get(player.area, ())
        owed = [p for p in room if p.slot >= 0 and math.hypot(p.x - x, p.y - y) <= within]
        if rolled & HEAL_PARTY_FLAG and player.party:
            owed += [p for p in room if p.slot >= 0 and p.party == player.party and p not in owed]
        self._heals.extend((p.user_id, p.slot, share) for p in owed)
        return owed

    async def grant_heals(self):
        """Write down the heals noted since the last call."""
        rows, self._heals = self._heals, []
        if not rows:
            return []
        try:
            return await asyncio.to_thread(write_heal_grants, rows, time.time())
        except Exception as exc:  # noqa: BLE001
            print("[PRESENCE] could not write a heal down: %r" % exc, flush=True)
            return []

    def pull_lever(self, player, msg):
        """A lever pulled: remembered for the area, the latest pulled last,
        and passed to everyone else in it."""
        area = player.area
        pulled = clean_lever(msg)
        if not area or pulled is None:
            return False
        name, on = pulled
        if self.lever_out_of_reach(player, name):
            player.levers_refused += 1
            self.levers_refused += 1
            return False
        book = self.levers.setdefault(area, {})
        if name not in book and len(book) >= MAX_LEVERS_PER_AREA:
            return False
        # Moved to the end: a game walking in is told them in the order they
        # were pulled, so two levers on one gate end where the last pull left it.
        book.pop(name, None)
        book[name] = on
        self._room_broadcast(area, {"t": "l", "id": player.user_id, "n": name, "on": on}, skip=player)
        return True

    @staticmethod
    def lever_out_of_reach(player, name):
        """True when the catalogue says where this area's levers stand and
        this player is not within LEVER_REACH of the one it pulled - or the
        name is none of them. Staff, and an area with no "levers", never."""
        if gamedata is None or str(player.identity.get("role", "player")) in SEES_ALL_ROLES:
            return False
        area = (getattr(gamedata, "AREAS", {}) or {}).get(player.where) or {}
        levers = area.get("levers") if isinstance(area, dict) else None
        if not isinstance(levers, dict):
            return False
        at = levers.get(name)
        if not isinstance(at, (list, tuple)) or len(at) != 2:
            return True
        return math.hypot(player.x - float(at[0]), player.y - float(at[1])) > LEVER_REACH

    async def _send_levers(self, player):
        book = self.levers.get(player.area)
        if book:
            await self._send(player, {"t": "levers", "p": [[name, on] for name, on in book.items()]})

    async def apply_state(self, player, msg):
        state = clean_state(msg, player.identity.get("pets") or [])
        if state is None:
            return False
        moved_area = state["area"] != player.where
        was_at = (player.x, player.y)
        # The books hear the game's own word; everyone else sees it HELD TO A
        # WALK (when on).
        if player.fighter is not None:
            self._book_safely(player.fighter.moved, state["area"], state["x"], state["y"],
                              time.time(), moved_area)
        player.x, player.y = await self.held_to_walk(player, state["x"], state["y"],
                                                     moved_area or state["area"] in INSTANCED_PLACES)
        if state["anim"].startswith("death") and not player.anim.startswith("death") and not moved_area:
            self.metered_event(player.area, "fell", player.user_id, str(player.identity.get("name", "")))
        look_was = (player.anim, player.fx, player.pet, player.aim, player.hp)
        player.anim, player.fx, player.pet = state["anim"], state["fx"], state["pet"]
        player.clock = state["ts"]
        player.aim, player.hp = state["aim"], state["hp"]
        # THE ENEMY METER (0.83.0): a state sent only because a total moved (a
        # point of regen, a hit that did not change the percent) is nothing new
        # to the others, and is not passed on.
        if self.took_state(player, state) and not moved_area \
                and look_was == (player.anim, player.fx, player.pet, player.aim, player.hp) \
                and was_at == (player.x, player.y):
            return True
        if moved_area:
            player.steps = []
            self._leave_room(player)
            await self._enter_room(player, state["area"])
            player.dirty = False
        elif self.keeps_step(player):
            player.steps.append(player.move())
            if len(player.steps) > MAX_STEPS_PER_TICK:
                del player.steps[0]
            player.dirty = True
        return True

    # ---- HELD TO A WALK (14 Nov) -----------------------------------------------

    @staticmethod
    def walk_speed(player):
        """How fast this player may be seen to move, px a second: the books'
        walking bound (sprint included) times their SLACK; 0 when unknown."""
        bounds = player.fighter.bounds if player.fighter is not None else None
        if combatbook is None or not bounds:
            return 0.0
        return float(bounds.get("speed") or 0.0) * combatbook.SLACK

    @staticmethod
    def walk_most(speed):
        return speed * WALK_BURST_SECONDS + WALK_PAD

    @staticmethod
    def walks_free(player):
        """Staff, and anybody in a party-only room, are never held."""
        return str(player.identity.get("role", "player")) in SEES_ALL_ROLES or player.where in INSTANCED_PLACES

    async def held_to_walk(self, player, x, y, fresh):
        """Where this player is passed on as standing: (x, y) as its game says,
        or - when that is further than it could have walked - as far toward
        it as it could."""
        now = time.monotonic()
        player.claim = (x, y)
        speed = self.walk_speed(player)
        if fresh or player.snap_next or not self.hold_moves or speed <= 0 or self.walks_free(player) \
                or self.lands_on_a_pad(player.where, x, y):
            player.snap_next = False
            player.walk_room, player.walk_at = self.walk_most(speed), now
            return x, y
        most = self.walk_most(speed)
        player.walk_room = min(most, player.walk_room + speed * max(0.0, now - player.walk_at))
        player.walk_at = now
        step = math.hypot(x - player.x, y - player.y)
        if step <= player.walk_room:
            player.walk_room -= step
            return x, y
        if await self._sent_there(player, x, y):
            player.walk_room = most
            return x, y
        player.held_moves += 1
        self.moves_held += 1
        share = player.walk_room / step
        player.walk_room = 0.0
        return player.x + (x - player.x) * share, player.y + (y - player.y) * share

    @staticmethod
    def lands_on_a_pad(area, x, y):
        """True when (x, y) is within ARRIVAL_REACH of where one of this
        area's own teleport pads puts a player (gamedata.json)."""
        if gamedata is None:
            return False
        for point in (getattr(gamedata, "AREAS", {}).get(area, {}) or {}).get("arrivals", []) or []:
            if isinstance(point, (list, tuple)) and len(point) == 2 \
                    and math.hypot(x - float(point[0]), y - float(point[1])) <= ARRIVAL_REACH:
                return True
        return False

    async def _sent_there(self, player, x, y):
        """True when staff moved this player to near (x, y) in its area lately
        (app.py's pending_teleports). Asked in a thread, at most every
        TELEPORT_ASK_SECONDS a player; the answer is kept between."""
        now = time.monotonic()
        if now - player.tele_asked_at >= TELEPORT_ASK_SECONDS:
            player.tele_asked_at = now
            player.tele_dest = await asyncio.to_thread(teleport_to, player.user_id, player.where)
        dest = player.tele_dest
        return dest is not None and math.hypot(x - dest[0], y - dest[1]) <= TELEPORT_SNAP_REACH

    def took_state(self, player, state):
        """THE ENEMY METER (0.83.0): what this state's totals add since the
        last, into this second's share when its room is metered. True when a
        total moved."""
        if player.area in self._metered:
            # Begun with the health it had BEFORE this state: the lowest of a
            # second a heal ended is the one it started on.
            self.took_now(player)
        if "hpm" in state:
            player.hpa, player.hpm = state["hpa"], state["hpm"]
        if not all(key in state for key in ("dt", "dh", "dr")):
            return False
        now = [state["dt"], state["dh"], state["dr"]]
        last, player.totals = player.totals, now
        if last is None or any(n < l for n, l in zip(now, last)):
            # A game sends every element and source again on a new link, so
            # one that sends none has none yet: an empty baseline, not none.
            player.by_element = state.get("dte", {})
            player.by_source = state.get("dts", {})
            if player.took is not None:
                # A new character: the old one's health is no lowest of its.
                player.took[4], player.took[5] = player.hpa, player.hpm
            return last is not None and now != last
        if now == last and "dte" not in state and "dts" not in state:
            return False
        cap = max(player.hpm, 1) * METER_TAKEN_MARGIN
        added = [min(n - l, cap) for n, l in zip(now, last)]
        elements = {}
        if "dte" in state:
            seen, player.by_element = player.by_element, state["dte"]
            if seen is not None and all(v >= seen.get(k, 0) for k, v in state["dte"].items()):
                elements = {k: min(v - seen.get(k, 0), cap) for k, v in state["dte"].items() if v > seen.get(k, 0)}
        sources = {}
        if "dts" in state:
            seen, player.by_source = player.by_source, state["dts"]
            if seen is not None and all(h >= seen.get(k, (0, 0))[0] and d >= seen.get(k, (0, 0))[1]
                                        for k, (h, d) in state["dts"].items()):
                for k, (h, d) in state["dts"].items():
                    was = seen.get(k, (0, 0))
                    if d > was[1] or h > was[0]:
                        sources[k] = (min(h - was[0], METER_HITS_MOST), min(d - was[1], cap))
        if player.area in self._metered:
            took = self.took_now(player)
            for k, (h, d) in sources.items():
                row = took[7].setdefault(k, [0, 0])
                row[0] += h
                row[1] += d
            for i in range(3):
                took[i] += added[i]
            took[3] = max(took[3], min(state.get("dx", 0), added[0]))
            if player.hpa >= 0:
                took[4] = player.hpa if took[4] < 0 else min(took[4], player.hpa)
            for k, v in elements.items():
                took[6][k] = took[6].get(k, 0) + v
        return now != last

    @staticmethod
    def took_now(player):
        if player.took is None:
            player.took = [0, 0, 0, 0, player.hpa, player.hpm, {}, {}]
        return player.took

    def keeps_step(self, player):
        """THE DATA GUARD's half rate: every other step, and every one that
        changes what the body does - so a stop, an aura or a pet is never the
        step left out. Below the half rate, every step."""
        look = (player.anim, tuple(player.fx), player.pet)
        changed = look != player.look
        player.look = look
        player.parity += 1
        return self.guard < 1 or changed or player.parity % 2 == 0

    # ---- the connection ------------------------------------------------------

    async def drop(self, player, why, code=1000):
        if player.dropped:
            return
        player.dropped = True
        await self._send(player, {"t": "bye", "why": why})
        self.forget(player)
        # THE CLOSE IS NOT AWAITED HERE. A close waits for the game's answer,
        # and that answer queues behind whatever the game already sent - which
        # only the handler's own loop drains. A flooding game dropped from
        # inside that loop held its socket open for the whole close timeout,
        # ten seconds, because nothing was reading. The loop keeps reading (and
        # ignoring) until the close completes.
        task = asyncio.create_task(self._close(player.ws, code, why))
        self._closing.add(task)
        task.add_done_callback(self._closing.discard)

    @staticmethod
    async def _close(ws, code, why):
        try:
            await ws.close(code, why)
        except ConnectionClosed:
            pass

    def forget(self, player):
        if self.players.get(player.user_id) is player:
            del self.players[player.user_id]
        self._leave_room(player)
        self._voice_out(player)

    # ---- party voice ---------------------------------------------------------

    def _voice_mates(self, player):
        """The others in voice in this player's party."""
        if not player.voice or not player.voice_party:
            return []
        return [p for p in self.players.values()
                if p is not player and p.voice and p.voice_party == player.voice_party and not p.dropped]

    def _voice_out(self, player, why=None):
        """Out of voice, and the others in it told. `why` tells the player too."""
        if not player.voice:
            return
        mates = self._voice_mates(player)
        player.voice = False
        player.voice_party = 0
        if mates:
            self._out([p.ws for p in mates], json.dumps({"t": "vs", "left": player.user_id},
                                                        separators=(",", ":")))
        if why is not None and not player.dropped:
            self._out([player.ws], json.dumps({"t": "vs", "off": why}, separators=(",", ":")))

    async def voice_state(self, player, msg):
        """In or out of the party's voice. In: told who is already there (it
        calls them), and they are told it came (they wait for its call)."""
        if msg.get("on") is not True:
            self._voice_out(player)
            return
        party = (await asyncio.to_thread(parties_of, [player.user_id])).get(player.user_id, 0)
        if player.dropped or self.players.get(player.user_id) is not player:
            return
        if not party:
            self._voice_out(player)
            await self._send(player, {"t": "vs", "off": "party"})
            return
        if player.voice and player.voice_party == party:
            # Already in: say again who is, and nothing else changes.
            await self._send(player, {"t": "vs", "in": [p.voice_entry() for p in self._voice_mates(player)]})
            return
        self._voice_out(player)
        player.voice = True
        player.voice_party = party
        mates = self._voice_mates(player)
        await self._send(player, {"t": "vs", "in": [p.voice_entry() for p in mates]})
        if mates:
            self._out([p.ws for p in mates], json.dumps({"t": "vs", "join": player.voice_entry()},
                                                        separators=(",", ":")))

    async def voice_signal(self, player, msg):
        """A call's setup to one other game - only to one in voice in the same
        party, and only as fast as VOICE_RATE_PER_SECOND."""
        if not player.voice or not player.allow_voice():
            return
        to = msg.get("to")
        data = msg.get("d")
        if isinstance(to, bool) or not isinstance(to, int) or not isinstance(data, dict):
            return
        target = self.players.get(to)
        if target is None or target is player or not player.voice or not target.voice \
                or not player.voice_party or target.voice_party != player.voice_party or target.dropped:
            return
        await self._send(target, {"t": "vc", "from": player.user_id, "d": data})

    async def sweep_voice(self):
        """Everybody in voice still in the party they joined it with - read
        again, and anybody who is not taken out."""
        talking = [p for p in self.players.values() if p.voice]
        if not talking:
            return
        parties = await asyncio.to_thread(parties_of, [p.user_id for p in talking])
        for p in talking:
            if p.voice and parties.get(p.user_id, 0) != p.voice_party and self.players.get(p.user_id) is p:
                self._voice_out(p, "party")

    async def renew(self, player, msg):
        found = await asyncio.to_thread(lookup_ticket, msg.get("ticket"))
        if found is None or found[0] != player.user_id:
            return False
        _uid, identity, expires, slot = found
        player.slot = slot
        changed = identity != player.identity
        if player.fighter is not None and changed:
            # A new weapon, a skill level, a pet: the books' bounds follow.
            player.fighter.slot = slot
            self._book_safely(player.fighter.set_bounds, gamedata.combat_bounds(identity), time.time())
        player.ticket_hash = _hash(msg.get("ticket"))
        player.identity = identity
        player.expires_at = expires
        if changed and player.area:
            # A level, a guild, a colour or a pet list changed: everyone in the
            # area redraws the plate.
            # Only to the games drawing it: a join draws a body that is not there.
            watchers = [q.ws for q in self.rooms.get(player.area, ()) if player.user_id in q.sees]
            if watchers:
                self._out(watchers, json.dumps({"t": "join", "p": [player.entry()]}, separators=(",", ":")))
            if player.pet and player.pet not in (identity.get("pets") or []):
                player.pet = ""
        return True

    async def handler(self, ws):
        if ws.request is None or ws.request.path.split("?")[0] != PATH:
            await ws.close(1008, "not here")
            return
        if len(self.players) >= MAX_CONNECTIONS:
            await ws.close(1013, "full")
            return
        try:
            raw = await asyncio.wait_for(ws.recv(), HELLO_SECONDS)
            msg = json.loads(raw)
        except (asyncio.TimeoutError, ConnectionClosed, ValueError, TypeError):
            await ws.close(1008, "hello first")
            return
        if not isinstance(msg, dict) or msg.get("t") != "hello":
            await ws.close(1008, "hello first")
            return
        found = await asyncio.to_thread(lookup_ticket, msg.get("ticket"))
        if found is None:
            try:
                await ws.send(json.dumps({"t": "bye", "why": "ticket"}))
            except ConnectionClosed:
                pass
            await ws.close(1008, "ticket")
            return

        user_id, identity, expires, slot = found
        # ONE GAME PER ACCOUNT, as at login: a second connection replaces the
        # first rather than drawing the same player twice.
        old = self.players.get(user_id)
        if old is not None:
            await self.drop(old, "replaced")
        player = Player(ws, user_id, _hash(msg.get("ticket")), identity, expires, slot)
        version = msg.get("v", 0)
        player.version = version if isinstance(version, int) and not isinstance(version, bool) \
            and 0 <= version <= 1000 else 0
        if player.fighter is not None:
            player.fighter.reports_hits = player.version >= BOOKS_VERSION
        player.tick_attacks = msg.get("xt") == TICK_ATTACKS and not isinstance(msg.get("xt"), bool)
        player.server_health = msg.get("sh") == SERVER_HEALTH and not isinstance(msg.get("sh"), bool)
        player.runs = msg.get("en") == RUN_VERSION and not isinstance(msg.get("en"), bool)
        player.forge_party = player.runs and msg.get("fp") == FORGE_ROOMS and not isinstance(msg.get("fp"), bool)
        self.players[user_id] = player
        # Its party, whatever ELUSION_NEAR says: ONE ARENA A PARTY reads it too.
        try:
            player.party = (await asyncio.to_thread(parties_of, [user_id])).get(user_id, 0)
        except Exception as exc:  # noqa: BLE001
            print("[PRESENCE] could not read a party: %r" % exc, flush=True)
        await self._send(player, {"t": "welcome", "id": user_id, "v": SHARED_VERSION, "books": BOOKS,
                                  "x": RELAY_VERSION, "sh": SERVER_HEALTH if BOOKS else 0, "en": RUN_VERSION,
                                  "rm": RUN_MERGES, "hr": HEALER_ROOMS, "dr": DESCENT_ROOMS, "fr": FORGE_ROOMS,
                                  "ms": MAGE_ROOMS, "cc": CLOTH_ROOMS})

        try:
            async for raw in ws:
                if player.dropped:
                    continue
                if not player.allow():
                    await self.drop(player, "too fast", 1008)
                    continue
                try:
                    message = json.loads(raw)
                except (ValueError, TypeError):
                    continue
                if not isinstance(message, dict):
                    continue
                kind = message.get("t")
                # ONLY A WORLD MESSAGE MAY BE BIG. The socket takes up to
                # MAX_SOCKET_BYTES so a leader can describe Big Field to a game
                # that walked in; anything else that size is not a game.
                most = {"vc": VOICE_MAX_BYTES, "en": MAX_RUN_BYTES}.get(kind, MAX_MESSAGE_BYTES)
                if kind != "w" and len(raw) > most:
                    await self.drop(player, "too big", 1009)
                    continue
                # A FLOOD IS NOT A CROWD: the two big kinds that are copied
                # are held to bytes a second as well.
                if kind in BYTE_LIMITED and not self.allow_bytes(player, len(raw), kind):
                    continue
                if kind == "s":
                    await self.apply_state(player, message)
                elif kind == "renew":
                    await self.renew(player, message)
                elif kind == "sync" and player.area:
                    # HELD TO A WALK: a rebuilt world may put its player
                    # anywhere - its next step lands free, once a while.
                    # The game sends its first state from the new world
                    # BEFORE its sync, so that state was held: it lands now.
                    if time.monotonic() - player.sync_snap_at >= SYNC_SNAP_SECONDS:
                        player.sync_snap_at = time.monotonic()
                        player.snap_next = True
                        if self.hold_moves and (player.x, player.y) != player.claim:
                            player.x, player.y = player.claim
                            player.walk_room, player.walk_at = self.walk_most(self.walk_speed(player)), time.monotonic()
                            player.steps.append(player.move())
                            player.dirty = True
                    # A new world has nobody in it: whoever is near, afresh.
                    seen = self._wanted(player, fresh=True)
                    player.sees = {q.user_id for q in seen}
                    await self._send(player, {"t": "join", "p": [q.entry() for q in seen]})
                    await self._send_levers(player)
                    # The game rebuilt its world: tell it again who leads, and
                    # have the leader send it the monsters again.
                    if player.fighter is not None:
                        player.fighter.reloaded(time.time())
                    if player.shares:
                        self._announce_lead(player.area)
                        self._ask_for_world(player.area, player)
                elif kind == "w":
                    self.relay_world(player, raw, message)
                elif kind == "h":
                    self.relay_hits(player, message)
                elif kind == "x":
                    self.relay_attacks(player, message)
                    if self._heals:
                        # At once: the healed game's next save is checked
                        # against them.
                        await self.grant_heals()
                elif kind == "l":
                    self.pull_lever(player, message)
                elif kind == "vs":
                    await self.voice_state(player, message)
                elif kind == "vc":
                    await self.voice_signal(player, message)
                elif kind == "dm":
                    self.meter_switch(player, message)
                elif kind == "en":
                    self.relay_run(player, message)
        except ConnectionClosed:
            pass
        finally:
            self.forget(player)

    # ---- the clocks ----------------------------------------------------------

    async def tick_loop(self):
        """ON THE BEAT (game 0.76.0). This slept a tick AFTER each tick, so the
        beat was a tick plus whatever the tick and everything else on the core
        took: at 128 bots in one area, sharing the core with the API, it came
        8.2 times a second, not ten, and the games playing the steps back
        (two ticks behind) were short of them. Now each tick has its moment,
        a tick after the last one's, whatever this one took. One that falls a
        whole beat behind (a stall: a slow disk, a busy core) starts the beat
        again from now - the missed ones are not fired back to back, which
        would only send the same steps in smaller pieces."""
        loop = asyncio.get_running_loop()
        due = loop.time()
        while True:
            due += self.tick_seconds
            wait = due - loop.time()
            if wait < -self.tick_seconds:
                self.late_ticks += 1
                due = loop.time()
                wait = 0.0
            await asyncio.sleep(max(0.0, wait))
            await self._turn("tick", self.tick)

    async def _turn(self, clock, work):
        """ONE TURN OF A CLOCK, AND AN ERROR IN IT DOES NOT END THE CLOCK (28 Oct).
        The four clocks (start_clocks()) are tasks nothing awaits, and a task
        that raises simply ends - asyncio says so only when the task is thrown
        away, at shutdown. The process goes on and the sockets go on being
        accepted, so nothing looks down and systemd restarts nothing: a tick
        that hit a bug once froze every player on every screen until somebody
        restarted presence, and a sweep the database refused once (busy past
        its five seconds) stopped dropping banned and signed-out games for
        good. So every turn goes through here: an error is counted
        (`clock_errors`), said with its traceback, and that turn alone is
        passed over. CancelledError is not an Exception, so stop_clocks()
        still stops them. The owner asked for it after the asyncio unit:
        "anything we can improve on now"."""
        try:
            result = work()
            if asyncio.iscoroutine(result):
                await result
        except Exception:  # noqa: BLE001 - every error, so the clock goes on
            self._clock_failed(clock)

    def _clock_failed(self, clock):
        count = self.clock_errors.get(clock, 0) + 1
        self.clock_errors[clock] = count
        now = time.monotonic()
        said = self._clock_said.get(clock)
        if said is not None and now - said[0] < CLOCK_ERROR_REPORT_SECONDS:
            return
        self._clock_said[clock] = (now, count)
        since = count - (said[1] if said is not None else 0)
        print("[PRESENCE] the %s went wrong (%d time%s since it was last said) and carries on:\n%s"
              % (clock, since, "" if since == 1 else "s", traceback.format_exc()), flush=True)

    def tick(self):
        self.ticks += 1
        if self.ticks % METER_TICKS == 0 and (self._metered or self._dealt or self._killed or self._events):
            self.meter_report()
        attacks_by_area, self._tick_attacks = self._tick_attacks, {}
        for area, room in list(self.rooms.items()):
            attacks = attacks_by_area.get(area)
            if len(room) < 2:
                # NOBODY ELSE TO TELL (0.79.0): a game passes over its own steps,
                # so a room of one is sent none - THE DATA GUARD's "alone" is
                # every room of one.
                for p in room:
                    p.dirty = False
                    p.steps = []
                continue
            if self.ticks % self.view_ticks == 0:
                # Also with ELUSION_NEAR off, when everyone is wanted: a look
                # that finds nothing to change sends nothing.
                self.look(area)
            movers = [p for p in room if p.dirty]
            if not movers and not attacks:
                continue
            self.send_moves(room, movers, attacks or [])
        # Attacks waiting for an area nobody is in any more go with it.
        if BOOKS:
            self._book_safely(self.tick_books, time.time())
            self._book_safely(self.tell_health, time.time())

    def send_moves(self, room, movers, attacks):
        """THE TICK'S STEPS (and ATTACKS RIDE THE TICK), to each game in `room`:
        the steps of the movers it draws, and its own (which it passes over);
        a game that said "xt" gets the attacks of the ones it draws in the same
        frame, any other the steps alone (it had its attacks as they came).
        Games that draw the same people get the same frame, made once - with
        everyone drawing everyone, one frame for the room, as before."""
        pieces = {}
        for p in movers:
            p.dirty = False
            pieces[p.user_id] = json.dumps(p.take_steps(), separators=(",", ":"))[1:-1]
        rank = {p.user_id: i for i, p in enumerate(movers)}
        moved = rank.keys()
        everyone = tuple(p.user_id for p in movers)
        made = [json.dumps(pair, separators=(",", ":")) for pair in attacks]
        frames = {}
        for r in room:
            # The movers it draws (a set's & is C, not a Python loop over
            # every mover for every game), in the tick's order.
            seen = r.sees & moved
            got = tuple(i for i, pair in enumerate(attacks) if pair[0] == r.user_id or pair[0] in r.sees) \
                if r.tick_attacks and attacks else ()
            if not seen and not any(attacks[i][0] != r.user_id for i in got):
                continue    # nothing but its own: it passes over those
            if r.user_id in rank:
                seen.add(r.user_id)
            ids = everyone if len(seen) == len(everyone) else tuple(sorted(seen, key=rank.__getitem__))
            frames.setdefault((ids, got), []).append(r.ws)
        for (ids, got), sockets in frames.items():
            text = '{"t":"moves","p":[' + ",".join(pieces[u] for u in ids) + "]"
            if got:
                text += ',"x":[' + ",".join(made[i] for i in got) + "]"
            self._out(sockets, text + "}")

    # ---- only what is near (game 0.89.0) ---------------------------------------

    def sees_all(self, viewer):
        """ONLY WHAT IS NEAR: a game drawing everyone in its room wherever
        they stand - all of them with ELUSION_NEAR off, the leader's, staff's."""
        return (not self.near or self.leaders.get(viewer.area) is viewer
                or str(viewer.identity.get("role", "player")) in SEES_ALL_ROLES)

    def _wants(self, viewer, other, all_of=None):
        """Whether `viewer`'s game should draw `other` now: same room, and
        near it - or always, for a party member or a game that sees all."""
        if other is viewer or not viewer.area or other.area != viewer.area:
            return False
        if (self.sees_all(viewer) if all_of is None else all_of) \
                or (viewer.party and viewer.party == other.party):
            return True
        if other.user_id in viewer.sees:
            return abs(other.x - viewer.x) <= FAR_X and abs(other.y - viewer.y) <= FAR_Y
        return abs(other.x - viewer.x) <= NEAR_X and abs(other.y - viewer.y) <= NEAR_Y

    def _wanted(self, viewer, fresh=False):
        """The players `viewer`'s game should draw now; `fresh`: as if it drew
        nobody (a new world, so nobody is held by FAR_X)."""
        if fresh:
            viewer.sees = set()
        all_of = self.sees_all(viewer)
        return [q for q in self.rooms.get(viewer.area, ()) if self._wants(viewer, q, all_of)]

    def look(self, area):
        """ONLY WHAT IS NEAR: every game in `area`'s room told who came near
        ("join") and who went far ("leave") since the last look. Players are
        put in squares FAR_X by FAR_Y, so each game is held against the nine
        squares round it (and its party, and everyone for a game that sees
        all) - not the whole room. Returns how many joins and leaves went."""
        room = self.rooms.get(area)
        if not room or len(room) < 2:
            return 0
        squares = {}
        for q in room:
            squares.setdefault((int(q.x // FAR_X), int(q.y // FAR_Y)), []).append(q)
        by_party = {}
        for q in room:
            if q.party:
                by_party.setdefault(q.party, []).append(q)
        told = 0
        for viewer in room:
            all_of = self.sees_all(viewer)
            if all_of:
                near = room
            else:
                cx, cy = int(viewer.x // FAR_X), int(viewer.y // FAR_Y)
                near = [q for dx in (-1, 0, 1) for dy in (-1, 0, 1) for q in squares.get((cx + dx, cy + dy), ())]
                near += by_party.get(viewer.party, []) if viewer.party else []
            if all_of:
                now = {q.user_id: q for q in near if q is not viewer}
            else:
                # _wants() written out: this runs for every pair near each
                # other, three times a second.
                vx, vy, held, party = viewer.x, viewer.y, viewer.sees, viewer.party
                now = {}
                for q in near:
                    if q is viewer:
                        continue
                    dx, dy = abs(q.x - vx), abs(q.y - vy)
                    if (dx <= FAR_X and dy <= FAR_Y) if q.user_id in held else (dx <= NEAR_X and dy <= NEAR_Y):
                        now[q.user_id] = q
                    elif party and q.party == party:
                        now[q.user_id] = q
            came = [q for u, q in now.items() if u not in viewer.sees]
            went = [u for u in viewer.sees if u not in now]
            if not came and not went:
                continue
            viewer.sees = set(now)
            if went:
                self._out([viewer.ws], json.dumps({"t": "leave", "ids": sorted(went)}, separators=(",", ":")))
            if came:
                self._out([viewer.ws], json.dumps({"t": "join", "p": [q.entry() for q in came]},
                                                  separators=(",", ":")))
            told += len(came) + len(went)
        return told

    async def read_parties(self):
        """Every player's party, again (the sweep): who is always drawn."""
        players = list(self.players.values())
        if not players:
            return
        parties = await asyncio.to_thread(parties_of, [p.user_id for p in players])
        for p in players:
            p.party = parties.get(p.user_id, 0)

    def tick_books(self, now):
        """Judge the deaths that have waited, and gather what every book and
        every player's fighter found for the next write."""
        for book in self.books.values():
            book.tick(now)
            kills, flags = book.take()
            self._kills.extend(kills)
            self._gather(flags)
        for player in self.players.values():
            if player.fighter is not None:
                player.fighter.tick(now)
                self._gather(player.fighter.take_flags())

    def tell_health(self, now):
        """THE SERVER OWNS THEIR HEALTH: what each room's count did this tick,
        to the games there that draw it, and the strikes it found."""
        for area, book in list(self.books.items()):
            health = book.take_health()
            dead = book.take_server_deaths()
            for at, user_id, why in book.take_strikes():
                self.strike(area, user_id, why, at)
            if not health and not dead:
                continue
            room = self.rooms.get(area, ())
            if len(room) < 2:
                continue
            targets = [p.ws for p in room if p.server_health and p.shares]
            if not targets:
                continue
            frame = {"t": "hp", "p": health}
            if dead:
                frame["d"] = dead
            self._out(targets, json.dumps(frame, separators=(",", ":")))

    def strike(self, area, user_id, why, at):
        """LEAD STRIKES: one against `user_id` as `area`'s leader. Enough of
        them hands the area on, when anybody else there can take it."""
        key = (area, int(user_id))
        times = [t for t in self.strikes_for.get(key, []) if t > at - STRIKE_WINDOW]
        times.append(at)
        self.strikes_for[key] = times
        if len(times) < STRIKES_TO_LOSE:
            return
        leader = self.leaders.get(area)
        if leader is None or leader.user_id != int(user_id):
            return
        heirs = [p for p in self.rooms.get(area, ()) if p.shares and p is not leader
                 and not self.lead_banned(area, p.user_id, at)]
        if not heirs:
            return
        self.lead_bans[key] = at + LEAD_BAN_SECONDS
        self.strikes_for.pop(key, None)
        self.leaders[area] = min(heirs, key=lambda p: (p.joined_at, p.user_id))
        self.look(area)     # the new leader's game runs the monsters: it sees everyone
        self._gather([(int(user_id), area.split("#", 1)[0], "lost_lead", why, at)])
        print("[PRESENCE] %s lost the lead of %s: %s" % (leader.identity.get("name", user_id), area, why),
              flush=True)
        self._announce_lead(area)
        self._ask_for_world(area, leader)

    def lead_banned(self, area, user_id, now=None):
        until = self.lead_bans.get((area, int(user_id)))
        if until is None:
            return False
        if (time.time() if now is None else now) >= until:
            self.lead_bans.pop((area, int(user_id)), None)
            return False
        return True

    def _gather(self, flags):
        # ONE ROW PER PLAYER, AREA AND KIND PER WRITE, with a count: a cheat
        # trips the same check hundreds of times a minute.
        for user_id, area, kind, detail, at in flags:
            key = (int(user_id), str(area), str(kind))
            entry = self._flags.get(key)
            if entry is None:
                self._flags[key] = [1, str(detail)[:200], at, at]
            else:
                entry[0] += 1
                entry[1] = str(detail)[:200]
                entry[3] = at

    def take_books(self):
        """(kills, flag rows) gathered since the last call, for write_books()."""
        kills, self._kills = self._kills, []
        flags = [(k[0], k[1], k[2], e[0], e[1], int(e[2]), int(e[3])) for k, e in self._flags.items()]
        self._flags = {}
        return kills, flags

    async def flush_loop(self):
        # THE DEATHS EVERY QUARTER SECOND, everything every two (FLUSH_SECONDS):
        # a game is waiting on a death to be paid for, and on nothing else.
        since_all = 0.0
        while True:
            await asyncio.sleep(self.kills_flush_seconds)
            since_all += self.kills_flush_seconds
            if since_all >= self.flush_seconds:
                since_all = 0.0
                await self._turn("books", self.flush_books)
            else:
                await self._turn("kills", self.flush_kills)

    async def flush_kills(self):
        """Write the deaths judged since the last write, and nothing else."""
        kills, self._kills = self._kills, []
        if not kills:
            return
        try:
            await asyncio.to_thread(write_books, kills, [], None)
        except Exception as exc:  # noqa: BLE001
            print("[PRESENCE] could not write the books: %r" % exc, flush=True)
            self.keep_kills(kills)

    def keep_kills(self, kills):
        """Put deaths that could not be written back at the front of the
        queue, the newest KILLS_KEPT_MOST kept (KILLS_KEPT_MOST)."""
        waiting = kills + self._kills
        if len(waiting) > KILLS_KEPT_MOST:
            print("[PRESENCE] %d deaths could not be written and were dropped"
                  % (len(waiting) - KILLS_KEPT_MOST), flush=True)
            waiting = waiting[-KILLS_KEPT_MOST:]
        self._kills = waiting

    def take_positions(self, now):
        """(at, user_id, slot, area, x, y) for every character in an area that
        moved or changed area since its last sample, for write_positions()."""
        rows = []
        for p in list(self.players.values()):
            if not p.area:
                continue
            place = p.where
            here = (place, round(p.x), round(p.y))
            if here == p.sampled:
                continue
            p.sampled = here
            rows.append((int(now), int(p.user_id), int(p.slot), place, round(p.x, 1), round(p.y, 1)))
        return rows

    async def flush_positions(self, now):
        """WHERE EVERYONE STANDS: a sample every position_sample_seconds, and
        the old ones pruned hourly. Never in the books' write (write_positions)."""
        rows = []
        if now - self._positions_at >= self.position_sample_seconds:
            self._positions_at = now
            rows = self.take_positions(now)
        prune = None
        if now - self._positions_pruned_at >= 3600.0:
            self._positions_pruned_at = now
            prune = now - POSITIONS_KEPT_SECONDS
        if not rows and prune is None:
            return
        try:
            await asyncio.to_thread(write_positions, rows, prune)
        except Exception as exc:  # noqa: BLE001
            print("[PRESENCE] could not write the positions: %r" % exc, flush=True)

    async def flush_books(self):
        kills, flags = self.take_books()
        now = time.time()
        if now - self._stirred_at >= STIR_READ_SECONDS:
            self._stirred_at = now
            try:
                self.set_stirred(await asyncio.to_thread(stirred_lands, now),
                                 await asyncio.to_thread(swell_size))
            except Exception as exc:  # noqa: BLE001
                print("[PRESENCE] could not read the stirring lands: %r" % exc, flush=True)
        if now - self._dials_at >= DIALS_READ_SECONDS:
            self._dials_at = now
            try:
                self.set_dials(await asyncio.to_thread(world_dials, now))
            except Exception as exc:  # noqa: BLE001
                print("[PRESENCE] could not read the difficulty dials: %r" % exc, flush=True)
        prune = None
        if now - self._pruned_at >= 3600.0:
            self._pruned_at = now
            prune = now - BOOKS_KEPT_SECONDS
        if kills or flags or prune is not None:
            try:
                await asyncio.to_thread(write_books, kills, flags, prune)
            except Exception as exc:  # noqa: BLE001
                print("[PRESENCE] could not write the books: %r" % exc, flush=True)
                self.keep_kills(kills)
        # After the books, never before them: a game may be waiting on a death.
        await self.flush_positions(now)

    async def sweep_loop(self):
        while True:
            await asyncio.sleep(self.sweep_seconds)
            await self._turn("sweep", self.sweep)

    async def sweep(self):
        """Drop every connection whose ticket ran out or whose login is gone."""
        players = list(self.players.values())
        if not players:
            return
        valid = await asyncio.to_thread(still_valid, [p.ticket_hash for p in players])
        for p in players:
            if p.ticket_hash not in valid and self.players.get(p.user_id) is p:
                await self.drop(p, "signed out", 1008)
        await self.sweep_voice()
        # The parties, whatever ELUSION_NEAR says (ONE ARENA A PARTY reads them
        # too), and anybody whose party changed in an instanced area moved.
        try:
            await self.read_parties()
            await self.rehouse()
        except Exception as exc:  # noqa: BLE001
            print("[PRESENCE] could not read the parties: %r" % exc, flush=True)

    # ---- how its minutes went (game 0.78.0) ----------------------------------

    def _health_counters(self, now_mono):
        return {"mono": now_mono, "ticks": self.ticks, "late": self.late_ticks, "frames": self.frames_out,
                "bytes": self.bytes_out, "net": net_out_bytes(), "cpu": time.process_time()}

    def take_health(self, now=None, now_mono=None):
        """The presence_health row for the time since the last call (a dict of
        HEALTH_COLUMNS), or None on the first: there is no minute behind it
        yet. Every count is this window's own; the machine's network out is
        None where it cannot be read or went backwards (a reboot)."""
        now = time.time() if now is None else now
        mark = self._health_counters(time.monotonic() if now_mono is None else now_mono)
        last, self._health_mark = self._health_mark, mark
        if last is None:
            return None
        seconds = max(0.001, mark["mono"] - last["mono"])
        net = None
        if mark["net"] is not None and last["net"] is not None and mark["net"] >= last["net"]:
            net = mark["net"] - last["net"]
        crowd = sorted(((area, len(room)) for area, room in self.rooms.items() if room),
                       key=lambda pair: (-pair[1], pair[0]))
        return {"at": int(now), "seconds": round(seconds, 3), "connections": len(self.players),
                "players": sum(n for _area, n in crowd), "areas": len(crowd),
                "crowd": json.dumps([[area, n] for area, n in crowd[:HEALTH_AREAS]], separators=(",", ":")),
                "ticks": mark["ticks"] - last["ticks"], "late_ticks": mark["late"] - last["late"],
                "frames_out": mark["frames"] - last["frames"], "bytes_out": mark["bytes"] - last["bytes"],
                "net_out": net, "cpu": round(100.0 * (mark["cpu"] - last["cpu"]) / seconds, 1),
                "load1": load_one(), "mem_free_mb": mem_free_mb()} | self.guard_minute(
                    seconds, net if net is not None else mark["bytes"] - last["bytes"], now, mark["mono"])

    # ---- the data guard (game 0.79.0) ------------------------------------------

    def guard_minute(self, seconds, sent, now, now_mono):
        """A health minute's part in THE DATA GUARD: `sent` bytes in `seconds`
        added to the month, what is affordable from here to the month's end,
        and the level for the next minute. Returns the row's guard columns."""
        start, end = month_bounds(now)
        if self.month_start != start:
            # A NEW MONTH, or the first minute counted in this one.
            fresh = self.month_start is not None or self.month_from is None or self.month_from < start
            self.month_start = start
            if fresh:
                self.month_used = 0
                self.month_from = int(max(start, now - seconds))
        self.month_used += int(sent)
        self._recent.append((float(seconds), int(sent)))
        if self.transfer_gib <= 0:
            self.affordable = None
        else:
            allowance = self.transfer_gib * GIB * GUARD_SHARE
            # The month before counting began, taken as used at the pace.
            counted_share = (end - self.month_from) / float(end - start)
            remaining = allowance * counted_share - self.month_used
            self.affordable = remaining / max(1.0, end - now)
        self.decide_guard(now_mono)
        return {"guard": self.guard, "month_used": self.month_used, "month_from": self.month_from,
                "affordable": round(self.affordable, 1) if self.affordable is not None else None}

    def recent_rate(self):
        seconds = sum(s for s, _b in self._recent)
        return sum(b for _s, b in self._recent) / seconds if seconds > 0 else 0.0

    def decide_guard(self, now_mono):
        """One level tighter when the last minutes sent more than is
        affordable (at most every GUARD_STEP_SECONDS), one looser when well
        under it (GUARD_RELAX_SHARE, at most every GUARD_RELAX_SECONDS), and
        alone at once when nothing is affordable. No guard: full."""
        level = self.guard
        if self.affordable is None:
            target = 0
        elif self.affordable <= 0:
            target = len(GUARD_LEVELS) - 1
        else:
            since = now_mono - self._guard_moved
            rate = self.recent_rate()
            target = level
            if rate > self.affordable and level < len(GUARD_LEVELS) - 1 and since >= GUARD_STEP_SECONDS:
                target = level + 1
            elif rate < self.affordable * GUARD_RELAX_SHARE and level > 0 and since >= GUARD_RELAX_SECONDS:
                target = level - 1
        if target != level:
            self.guard = target
            self._guard_moved = now_mono
            print("[PRESENCE] the data guard: %s -> %s (sending %.0f B/s, %s affordable)" % (
                GUARD_LEVELS[level], GUARD_LEVELS[target], self.recent_rate(),
                "nothing" if self.affordable is None or self.affordable <= 0 else "%.0f B/s" % self.affordable),
                flush=True)
        return self.guard

    async def flush_health(self, now=None):
        """Write how the last minute went, and prune the old rows hourly - and
        when THE DATA GUARD moved the crowd cap, seat everyone again."""
        now = time.time() if now is None else now
        cap = self.crowd_cap
        row = self.take_health(now)
        if self.crowd_cap != cap:
            try:
                await self.reseat()
            except Exception as exc:  # noqa: BLE001
                print("[PRESENCE] could not seat everyone again: %r" % exc, flush=True)
        prune = None
        if now - self._health_pruned_at >= 3600.0:
            self._health_pruned_at = now
            prune = now - HEALTH_KEPT_SECONDS
        if row is None and prune is None:
            return
        try:
            await asyncio.to_thread(write_health, row, prune)
        except Exception as exc:  # noqa: BLE001
            print("[PRESENCE] could not write the server's health: %r" % exc, flush=True)

    async def take_up_month(self, now=None):
        """THE DATA GUARD after a restart: the month so far, and the level it
        was at, from the newest health row."""
        now = time.time() if now is None else now
        try:
            used, began, level = await asyncio.to_thread(read_month, now)
        except Exception as exc:  # noqa: BLE001
            print("[PRESENCE] could not read the month back: %r" % exc, flush=True)
            return
        if began is None:
            return
        self.month_start = month_bounds(now)[0]
        self.month_used, self.month_from = used, began
        self.guard = max(0, min(len(GUARD_LEVELS) - 1, level)) if self.transfer_gib > 0 else 0
        self._guard_moved = time.monotonic()

    async def health_loop(self):
        await self._turn("health", self.take_up_month)
        # The first call only marks where the counters stand: the first row is
        # a whole minute's.
        await self._turn("health", self.take_health)
        while True:
            await asyncio.sleep(self.health_seconds)
            await self._turn("health", self.flush_health)

    def start_clocks(self):
        self._tasks = [asyncio.create_task(self.tick_loop()), asyncio.create_task(self.sweep_loop()),
                       asyncio.create_task(self.health_loop())]
        if BOOKS:
            self._tasks.append(asyncio.create_task(self.flush_loop()))

    def stop_clocks(self):
        for task in self._tasks:
            task.cancel()
        self._tasks = []


async def main():
    server = PresenceServer()
    server.start_clocks()
    async with serve(server.handler, HOST, PORT, max_size=MAX_SOCKET_BYTES,
                     ping_interval=20, ping_timeout=20, extensions=[DEFLATE]) as ws_server:
        print("[PRESENCE] listening on ws://%s:%d%s (database %s)" % (HOST, PORT, PATH, DB_PATH), flush=True)
        print("[PRESENCE] books on the monsters: %s" % (
            "on, %d areas mapped" % len(gamedata.AREAS) if BOOKS else "off"), flush=True)
        await ws_server.serve_forever()


if __name__ == "__main__":
    asyncio.run(main())
