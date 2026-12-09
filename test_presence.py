"""
Players seeing each other: the presence socket. Run: python3 test_presence.py

WHAT IT IS. presence.py is a WebSocket process beside the API. A game with a
login asks the API for a ticket (POST /api/presence/ticket), hands it to the
socket, then says where it stands and how it is moving; everyone in the same
area hears it, about ten times a second. Who a player IS on screen - name, rank,
colour, guild, class, level, the pets they may show - comes from the ticket,
which the API writes from its own rows. presence.py's own header has the wire.

WHAT THIS GUARDS. The door (no ticket, no socket), the rooms (an area hears
only itself), what a game may claim (where it stands, never who it is), the
limits (size, rate, one connection per account), and that a login ended
anywhere - a logout, a ban, a login from another computer, a ticket left to run
out - takes the player off everybody's screen within seconds.

It runs the real presence server in this process, on a free port, against a
throwaway database in the temp folder - never elusion.db.

TWO HALVES, TWO PROCESSES (Nov 2026). This file was 206 s of a 274 s run of
run_tests.ps1, every other suite long finished and waiting on it. Every check
and helper is still here, but this file runs only PART 1 - everything played
on the one shared server (P-1 to P-11, P-19b, P-6, then P-13 over all of it).
test_presence_2.py runs PART 2 - every section with a server of its own, then
P-9b and P-9c - in a process and database of its own, so the runner plays the
two side by side. Run both to run it all. A new section goes in part_one() or
part_two(); P-31 fails on one that is in neither.
"""
import ast, asyncio, contextlib, importlib.util, inspect, io, json, math, os, re, sqlite3, sys, time, types

HERE = os.path.dirname(os.path.abspath(__file__))
# Which half this process runs: 1 when run as itself, 2 when test_presence_2.py
# runs this file with PRESENCE_PART set (runpy's init_globals).
PART = globals().get("PRESENCE_PART", 1)
import testdir  # noqa: E402  (a private folder per run - testdir.py)
DB_PATH = os.path.join(testdir.PATH, "elusion_presence_test.db")
os.environ["ELUSION_DB"] = DB_PATH
os.environ["ELUSION_OWNER"] = "presowner"
os.environ.pop("ELUSION_GAMEDATA", None)
for suffix in ("", "-wal", "-shm"):
    if os.path.exists(DB_PATH + suffix):
        os.remove(DB_PATH + suffix)
sys.path.insert(0, HERE)
_spec = importlib.util.spec_from_file_location("elusion_app", os.path.join(HERE, "app.py"))
app_module = importlib.util.module_from_spec(_spec)
sys.modules["elusion_app"] = app_module
_spec.loader.exec_module(app_module)
client = app_module.app.test_client()

import presence  # noqa: E402  (after ELUSION_DB is set: it reads it on import)
import combatbook  # noqa: E402
from websockets.asyncio.client import connect as _connect  # noqa: E402
from websockets.asyncio.server import serve  # noqa: E402


def connect(uri, **options):
    """websockets' connect(), with no limit on what waits unread. A test game
    often reads nothing for a while, and by default its socket stops reading
    after 16 messages wait - so its close() cannot hear the server's reply and
    waits out the 10-second close timeout: 15 of the crowd's sockets did, 45 s
    of this suite doing nothing (Nov 2026). Unlimited, every close is at once.
    The server's sockets are untouched."""
    options.setdefault("max_queue", None)
    return _connect(uri, **options)
from websockets.exceptions import ConnectionClosed  # noqa: E402

passed = failed = 0
failures = []


def check(label, ok, detail=""):
    global passed, failed
    if ok:
        passed += 1
        print("  pass  %s" % label)
    else:
        failed += 1
        failures.append(label)
        print("  FAIL  %s   %s" % (label, detail))


def section(title):
    print("\n=== %s ===\n" % title)


def sql(statement, args=()):
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    try:
        rows = conn.execute(statement, args).fetchall()
        conn.commit()
        return rows
    finally:
        conn.close()


def uid(name):
    return int(sql("SELECT id FROM users WHERE username = ?", (name,))[0]["id"])


def login(name):
    token = client.post("/api/auth/login", json={"username": name, "password": "password123"}
                        ).get_json()["token"]
    return {"Authorization": "Bearer " + token}


def account(name, class_id="warrior"):
    client.post("/api/auth/register", json={"username": name, "password": "password123"})
    headers = login(name)
    client.put("/api/save", headers=headers, json={"slot": 0, "class_id": class_id, "name": name.capitalize()})
    return headers


def ticket(headers, slot=0):
    res = client.post("/api/presence/ticket", headers=headers, json={"slot": slot})
    return (res.get_json() or {}).get("ticket", ""), res


def state(area="field", x=100.0, y=200.0, m="idledown", fx=None, pet="", **more):
    msg = {"t": "s", "a": area, "x": x, "y": y, "m": m, "fx": fx or [], "pet": pet}
    msg.update(more)
    return json.dumps(msg)


async def collect(ws, seconds=0.35):
    """Every message that arrives within `seconds`, parsed."""
    got = []
    end = time.monotonic() + seconds
    while True:
        left = end - time.monotonic()
        if left <= 0:
            return got
        try:
            raw = await asyncio.wait_for(ws.recv(), left)
        except asyncio.TimeoutError:
            return got
        except ConnectionClosed:
            got.append({"t": "_closed"})
            return got
        got.append(json.loads(raw))


def joined(messages):
    """{id: entry} from every join in these messages."""
    out = {}
    for m in messages:
        if m.get("t") == "join":
            for e in m["p"]:
                out[e["id"]] = e
    return out


def moved(messages):
    out = {}
    for m in messages:
        if m.get("t") == "moves":
            for e in m["p"]:
                out[e[0]] = e
    return out


def left(messages):
    return [i for m in messages if m.get("t") == "leave" for i in m["ids"]]


def byes(messages):
    return [m.get("why") for m in messages if m.get("t") == "bye"]


def of(messages, kind):
    return [m for m in messages if m.get("t") == kind]


def booked(place):
    """What a lead message says of `place`'s books ("b", game 0.93.3)."""
    return 1 if presence.PresenceServer.keeps_books(place) else 0


def last_lead(messages):
    leads = of(messages, "lead")
    return leads[-1] if leads else None


async def enter(port, headers, area=None, v=None, xt=None, sh=None, en=None, fp=None, **kw):
    """A connected game: hello with a fresh ticket, welcome read, optionally
    standing somewhere. v=2 is a game that shares monsters; xt=1 one that
    takes attacks inside the tick (game 0.76.0)."""
    raw, _ = ticket(headers)
    ws = await connect("ws://127.0.0.1:%d/ws/presence" % port, max_size=presence.MAX_SOCKET_BYTES)
    hello = {"t": "hello", "ticket": raw}
    if v is not None:
        hello["v"] = v
    if xt is not None:
        hello["xt"] = xt
    if sh is not None:
        hello["sh"] = sh
    if en is not None:
        hello["en"] = en
    if fp is not None:
        hello["fp"] = fp
    await ws.send(json.dumps(hello))
    welcome = json.loads(await asyncio.wait_for(ws.recv(), 2))
    if area:
        await ws.send(state(area, **kw))
    return ws, welcome


async def run(port, server):
    ALICE = account("presa")
    BOB = account("presb", "mage")
    CAROL = account("presc", "tank")

    # =========================================================================
    section("P-1 THE DOOR")
    # =========================================================================
    res = client.post("/api/presence/ticket", json={"slot": 0})
    check("a ticket needs a login (401)", res.status_code == 401, res.status_code)
    _, res = ticket(ALICE, slot=2)
    check("and a character in that slot (404)", res.status_code == 404, res.status_code)
    raw, res = ticket(ALICE)
    body = res.get_json() or {}
    check("a ticket is a random string, two minutes, with the socket's address",
          res.status_code == 200 and len(raw) >= 40 and body.get("expires_in") == 120
          and str(body.get("socket_url", "")).endswith("/ws/presence"), body)
    rows = sql("SELECT * FROM presence_tickets WHERE user_id = ?", (uid("presa"),))
    check("  stored as its hash, never the ticket", rows and all(r["token_hash"] != raw for r in rows)
          and any(r["token_hash"] == presence._hash(raw) for r in rows))
    ident = json.loads(rows[-1]["identity"])
    check("  with who the player is, read from the server's own rows",
          ident.get("name") == "presa" and ident.get("cls") == "warrior" and ident.get("role") == "player"
          and ident.get("pets") == [], ident)

    ws = await connect("ws://127.0.0.1:%d/somewhere/else" % port)
    got = await collect(ws, 0.5)
    check("a socket on any other path is closed", got and got[-1]["t"] == "_closed"
          and ws.close_code == 1008, (got, ws.close_code))
    ws = await connect("ws://127.0.0.1:%d/ws/presence" % port)
    got = await collect(ws, presence.HELLO_SECONDS + 0.4)
    check("one that never says hello is closed", got and got[-1]["t"] == "_closed", got)
    ws = await connect("ws://127.0.0.1:%d/ws/presence" % port)
    await ws.send(json.dumps({"t": "hello", "ticket": "made-up"}))
    got = await collect(ws, 0.5)
    check("a ticket the API never wrote is turned away", byes(got) == ["ticket"]
          and got[-1]["t"] == "_closed", got)
    ws = await connect("ws://127.0.0.1:%d/ws/presence" % port)
    await ws.send(state())
    got = await collect(ws, 0.5)
    check("so is a game that starts talking before hello", got and got[-1]["t"] == "_closed", got)

    a, welcome = await enter(port, ALICE)
    check("a real ticket is welcomed, by account id",
          welcome == {"t": "welcome", "id": uid("presa"), "v": presence.SHARED_VERSION,
                      "books": presence.BOOKS, "x": presence.RELAY_VERSION,
                      "sh": presence.SERVER_HEALTH if presence.BOOKS else 0,
                      "en": presence.RUN_VERSION, "rm": presence.RUN_MERGES, "hr": presence.HEALER_ROOMS,
                      "dr": presence.DESCENT_ROOMS, "fr": presence.FORGE_ROOMS,
                      "ms": presence.MAGE_ROOMS, "cc": presence.CLOTH_ROOMS}, welcome)
    await a.close()

    # =========================================================================
    section("P-2 AN AREA SEES ITSELF")
    # =========================================================================
    a, _ = await enter(port, ALICE, "field", x=100.0, y=200.0, m="walkdown")
    b, _ = await enter(port, BOB, "field", x=150.0, y=210.0)
    got_b = await collect(b)
    got_a = await collect(a)
    seen = joined(got_b).get(uid("presa"))
    check("arriving in an area, you are told who is already there",
          seen is not None and seen["x"] == 100.0 and seen["y"] == 200.0 and seen["m"] == "walkdown", got_b)
    check("  by their name, class, level, rank and guild, from the server",
          seen and seen["name"] == "presa" and seen["cls"] == "warrior" and seen["lvl"] == 1
          and seen["role"] == "player" and seen["guild"] == "", seen)
    check("and they are told you arrived", uid("presb") in joined(got_a)
          and joined(got_a)[uid("presb")]["cls"] == "mage", got_a)

    await a.send(state("field", x=120.5, y=205.25, m="walkright"))
    got_b = await collect(b)
    move = moved(got_b).get(uid("presa"))
    check("a step is heard by everyone in the area, about ten times a second",
          move == [uid("presa"), 120.5, 205.2, "walkright", [], "", -1, -1, -1], got_b)
    await a.send(state("field", x=120.5, y=205.2, m="attackright"))
    await a.send(state("field", x=121.0, y=205.2, m="attackright"))
    got_b = await collect(b)
    batched = [m for m in got_b if m.get("t") == "moves"]
    steps = [e for m in batched for e in m["p"] if e[0] == uid("presa")]
    check("  two steps inside one tick are one message, both of them, in order",
          len(batched) == 1 and [e[1] for e in steps] == [120.5, 121.0], got_b)

    c, _ = await enter(port, CAROL, "elusion", x=10.0, y=10.0)
    got_c = await collect(c)
    got_a = await collect(a)
    check("another area hears nothing of this one", not joined(got_c) and not moved(got_c), got_c)
    check("  and this one nothing of it", uid("presc") not in joined(got_a), got_a)

    await a.send(state("elusion", x=12.0, y=12.0))
    got_b, got_c, got_a = await collect(b), await collect(c), await collect(a)
    check("walking to another area leaves the old one", left(got_b) == [uid("presa")], got_b)
    check("  and joins the new", uid("presa") in joined(got_c), got_c)
    check("  where you are told who is there", uid("presc") in joined(got_a), got_a)
    await asyncio.sleep(0.5)
    stood = [tuple(r) for r in sql("SELECT slot, area, x, y FROM position_samples WHERE user_id = ?",
                                   (uid("presa"),))]
    check("  and where a game stands reaches position_samples off the wire (P-12)",
          (0, "elusion", 12.0, 12.0) in stood and any(r[1] == "field" for r in stood), stood)
    await a.send(state("field", x=100.0, y=200.0))
    await collect(a), await collect(b), await collect(c)

    # THE SAME AREA, A NEW SCENE: a revive in town reloads it and every body in
    # it is gone, while the server still has you in the same room.
    await a.send(json.dumps({"t": "sync"}))
    got_a = await collect(a)
    check("asking again (sync) is told everyone in the area again, not yourself",
          set(joined(got_a)) == {uid("presb")}, got_a)

    # =========================================================================
    section("P-3 A GAME SAYS WHERE IT IS, NEVER WHO")
    # =========================================================================
    await a.send(json.dumps({"t": "s", "a": "elusion", "x": 1.0, "y": 1.0, "m": "idledown",
                             "name": "TheOwner", "role": "owner", "lvl": 99, "cls": "boss"}))
    entry = joined(await collect(c)).get(uid("presa"))
    check("a name, rank, level or class in the state is not what anyone sees",
          entry and entry["name"] == "presa" and entry["role"] == "player" and entry["lvl"] == 1
          and entry["cls"] == "warrior", entry)
    await a.send(state("field", x=100.0, y=200.0))
    await collect(a), await collect(b), await collect(c)

    bad = [
        '{"t": "s", "a": "field", "x": NaN, "y": 1, "m": "idledown"}',
        state(x=1e9), state(x=True), state(m="dance"), state(m="idledownright"), state(fx=["laser"]),
        state(fx=["ring"] * (len(presence.EFFECTS) + 1)), state(area="Field"), state(area="../db"), state(area="x" * 65),
        json.dumps({"t": "s", "a": "field", "x": "100", "y": 1, "m": "idledown"}),
        "not json", "[1, 2, 3]",
    ]
    for raw_bad in bad:
        await a.send(raw_bad)
    got_b = await collect(b)
    check("none of %d malformed states reaches anyone else" % len(bad),
          not moved(got_b) and not joined(got_b) and not left(got_b), got_b)
    await a.send(state("field", x=101.0, y=200.0, m="walkup", fx=["ring", "firering"]))
    got_b = await collect(b)
    check("  and the socket is still open for the good one after them",
          moved(got_b).get(uid("presa")) == [uid("presa"), 101.0, 200.0, "walkup", ["firering", "ring"], "", -1, -1, -1],
          got_b)
    # DOWN IN A FORGE PARTY (game 0.186.0): "down" is one of the effects, so
    # every screen draws a fallen player see-through.
    await a.send(state("field", x=101.0, y=200.0, m="walkup", fx=["firering", "down"]))
    got_b = await collect(b)
    check("  \"down\" (a player down in a Forge party) goes on with the rest of the look",
          (moved(got_b).get(uid("presa")) or [None] * 5)[4] == ["down", "firering"], got_b)

    # THEIR AIM AND THEIR HEALTH (game 0.41.0): "i want players to see
    # everything i see".
    await a.send(state("field", x=101.0, y=200.0, m="walkup", aim=344, hp=87))
    got_b = await collect(b)
    carried = moved(got_b).get(uid("presa"))
    check("a state's aim (whole degrees) and health (whole percent) go on to everyone in the area",
          carried is not None and carried[7:] == [344, 87], got_b)
    for raw_bad in (state(aim=360), state(aim=-2), state(aim="up"), state(aim=1.5), state(aim=True),
                    state(hp=101), state(hp=-5), state(hp="full"), state(hp=None)):
        await a.send(raw_bad)
    got_b = await collect(b)
    check("  an aim past 359 or a health past 100, or either not a whole number, reaches nobody",
          not moved(got_b), got_b)
    await a.send(json.dumps({"t": "sync"}))
    told = joined(await collect(a)).get(uid("presb"))
    await b.send(state("field", x=140.0, y=200.0, aim=0, hp=100))
    await collect(a), await collect(b)
    await a.send(json.dumps({"t": "sync"}))
    told = joined(await collect(a)).get(uid("presb"))
    check("  and somebody arriving is told everyone's, in the join",
          told is not None and told.get("aim") == 0 and told.get("hp") == 100, told)

    # A pet is shown only when the account holds it.
    sql("INSERT INTO carry_items (user_id, slot, position, item_id, quantity) VALUES (?, 0, 0, 'petsniper', 1)",
        (uid("presa"),))
    await a.close()
    a, _ = await enter(port, ALICE, "field", x=100.0, y=200.0, pet="petsniper")
    entry = joined(await collect(b)).get(uid("presa"))
    check("a pet the account holds is shown", entry and entry["pet"] == "petsniper", entry)
    await a.send(state("field", x=102.0, y=200.0, pet="petboss"))
    move = moved(await collect(b)).get(uid("presa"))
    check("  one it does not hold is not", move and move[5] == "", move)

    # =========================================================================
    section("P-4 LIMITS")
    # =========================================================================
    d, _ = await enter(port, CAROL, "field")
    got_c = await collect(c)
    check("a second socket for one account replaces the first: the old one is told and closed",
          "replaced" in byes(got_c) and got_c[-1]["t"] == "_closed", got_c)
    check("  and the account is drawn once, from the new one",
          server.players.get(uid("presc")) is not None and server.players[uid("presc")].ws.remote_address
          == d.local_address, None)
    for _ in range(int(presence.BURST) + 20):
        await d.send(state("field", x=1.0, y=1.0))
    got = await collect(d, 1.0)
    check("a game sending far faster than any game does is cut off", "too fast" in byes(got)
          and got[-1]["t"] == "_closed", [m.get("t") for m in got][-5:])
    got_b = await collect(b)
    check("  and leaves everyone's screen", uid("presc") in left(got_b), got_b)

    d, _ = await enter(port, CAROL, "field")
    await collect(b)
    try:
        await d.send(json.dumps({"t": "s", "a": "field", "x": 1, "y": 1, "m": "idledown", "pad": "x" * 4000}))
    except ConnectionClosed:
        pass
    got = await collect(d, 0.5)
    check("a message bigger than any state closes the socket", got and got[-1]["t"] == "_closed"
          and d.close_code == 1009, (got, d.close_code))
    await collect(b)

    # =========================================================================
    section("P-5 A LOGIN ENDED ANYWHERE ENDS THE SOCKET")
    # =========================================================================
    c, _ = await enter(port, CAROL, "field")
    await collect(b)
    login("presc")   # one login at a time: this ends the session the ticket came from
    got = await collect(c, server.sweep_seconds + 0.6)
    check("a login from somewhere else drops the socket within a sweep", "signed out" in byes(got), got)
    check("  and everyone in the area is told", uid("presc") in left(await collect(b)))

    CAROL = login("presc")
    c, _ = await enter(port, CAROL, "field")
    await collect(b)
    client.post("/api/auth/logout", headers=CAROL)
    got = await collect(c, server.sweep_seconds + 0.6)
    check("logging out drops it", "signed out" in byes(got), got)
    await collect(b)

    CAROL = login("presc")
    c, _ = await enter(port, CAROL, "field")
    await collect(b)
    OWNER = account("presowner")
    res = client.post("/api/staff/ban", headers=OWNER, json={"username": "presc", "reason": "test", "days": 1})
    got = await collect(c, server.sweep_seconds + 0.6)
    check("a ban drops it (the ban ends the session)", res.status_code == 200 and "signed out" in byes(got),
          [res.status_code, got])
    client.post("/api/staff/unban", headers=OWNER, json={"username": "presc"})
    await collect(b)

    # A ticket left to run out.
    sql("UPDATE presence_tickets SET expires_at = ? WHERE user_id = ?", (int(time.time()) - 1, uid("presb")))
    got = await collect(b, server.sweep_seconds + 0.6)
    check("a ticket that runs out without a renewal drops the socket", "signed out" in byes(got), got)
    await collect(a)

    # Renewal keeps it, and carries a change of identity.
    BOB = login("presb")
    b, _ = await enter(port, BOB, "field")
    await collect(a)
    client.put("/api/account/name-colour", headers=BOB, json={"hue": 200})
    fresh, _ = ticket(BOB)
    # RENEWED FIRST, THEN THE OLD ONE RUNS OUT - the order a game does it in
    # (it renews a minute into a two-minute ticket). The other way round, a
    # sweep landing between the two lines found an expired ticket the renewal
    # had not reached yet, and dropped the socket: a race of the test's own,
    # which suites run side by side (run_tests.ps1 -Jobs) made show.
    await b.send(json.dumps({"t": "renew", "ticket": fresh}))
    got_a = await collect(a)
    sql("UPDATE presence_tickets SET expires_at = ? WHERE user_id = ? AND token_hash != ?",
        (int(time.time()) - 1, uid("presb"), presence._hash(fresh)))
    got_b = await collect(b, server.sweep_seconds + 0.6)
    check("a renewed ticket keeps the socket past the old one's end", not byes(got_b), got_b)
    check("  and a changed colour reaches everyone in the area",
          joined(got_a).get(uid("presb"), {}).get("hue") == 200, got_a)
    other, _ = ticket(ALICE)
    await b.send(json.dumps({"t": "renew", "ticket": other}))
    await collect(b)
    check("somebody else's ticket is not a renewal", server.players[uid("presb")].identity["name"] == "presb")


    # =========================================================================
    section("P-7 SHARED MONSTERS: ONE GAME RUNS THEM, THE SERVER PASSES THE NOTES")
    # =========================================================================
    # 0.7.0. Everyone in an area fights the same monsters: the game that has
    # been there longest (the leader) runs them and says what they do; the
    # others draw them and send their hits to the leader. This file only
    # decides who leads and who hears what.
    DAVE = account("presd", "healer")
    ERIN = account("prese", "mage")
    FRAN = account("presf")
    GUS = account("presg")

    d, welcome = await enter(port, DAVE, v=2)
    check("the server says it shares monsters", welcome.get("v") == presence.SHARED_VERSION, welcome)
    await d.send(state("crypt", x=10.0, y=10.0))
    got_d = await collect(d)
    lead = last_lead(got_d)
    check("the first game into an area leads it, alone",
          lead == {"t": "lead", "a": "crypt", "id": uid("presd"), "n": 0, "b": booked("crypt")}, got_d)

    e, _ = await enter(port, ERIN, "crypt", v=2)
    got_d = await collect(d)
    got_e = await collect(e)
    check("the second one in is told who leads", last_lead(got_e) == {
        "t": "lead", "a": "crypt", "id": uid("presd"), "n": 1, "b": booked("crypt")}, got_e)
    check("  and so is the leader, with one game sharing",
          (last_lead(got_d) or {}).get("n") == 1, got_d)
    check("  and the leader is asked to send it everything",
          of(got_d, "need") == [{"t": "need", "id": uid("prese")}], got_d)
    check("  but the newcomer is not asked to send anything", not of(got_e, "need"), got_e)

    world = {"t": "w", "d": {"snap": [[1, 50.0, 60.0, "walkleft", 90]], "ev": []}}
    await d.send(json.dumps(world))
    got_e = await collect(e)
    check("the leader's world reaches the other game exactly as sent", of(got_e, "w") == [world], got_e)
    check("  and not back to the leader", not of(await collect(d), "w"))

    await e.send(json.dumps({"t": "w", "d": {"snap": [[1, 0.0, 0.0, "idledown", 1]]}}))
    check("a world message from a game that is not the leader goes nowhere",
          not of(await collect(d), "w"))

    f, _ = await enter(port, FRAN, "crypt", v=2)
    await collect(d)
    await collect(e)
    await collect(f)
    await d.send(json.dumps({"t": "w", "to": uid("presf"), "d": {"full": True}}))
    check("a world message for one game reaches that game", of(await collect(f), "w"), None)
    check("  and only that game", not of(await collect(e), "w"))
    await d.send(json.dumps({"t": "w", "to": uid("presa"), "d": {"full": True}}))
    check("  one for a game in another area reaches nobody",
          not of(await collect(e), "w") and not of(await collect(f), "w"))
    await d.send(json.dumps({"t": "w", "d": ["not", "a", "dict"]}))
    check("a world message that is not an object is not passed on", not of(await collect(e), "w"))

    await e.send(json.dumps({"t": "h", "p": [[1, 30, 0], [4, 12, 3]]}))
    got_d = await collect(d)
    check("a follower's hits reach the leader, with who sent them",
          of(got_d, "h") == [{"t": "h", "from": uid("prese"), "p": [[1, 30, 0], [4, 12, 3]]}], got_d)
    check("  and nobody else", not of(await collect(f), "h"))
    await d.send(json.dumps({"t": "h", "p": [[1, 30, 0]]}))
    check("the leader's own 'hits' go nowhere - its game applies them itself",
          not of(await collect(e), "h") and not of(await collect(f), "h"))
    for bad in ([[1, "30", 0]], [[1, 30]], [[-1, 30, 0]], [[1, 0, 0]], [[1, presence.MAX_HIT + 1, 0]],
                [[1, True, 0]], [[1, 30, 0]] * (presence.MAX_HITS_PER_MESSAGE + 1), [], "hits",
                [[1, 30.5, 0]]):
        await e.send(json.dumps({"t": "h", "p": bad}))
    check("hits that are not whole numbers in range are not passed on",
          not of(await collect(d), "h"))

    g, _ = await enter(port, GUS, "crypt")
    got_g = await collect(g)
    got_d = await collect(d)
    check("a game from before shared monsters is never told who leads",
          not of(got_g, "lead") and not of(got_g, "need"), got_g)
    check("  nor is the leader asked to send it anything", not of(got_d, "need"), got_d)
    check("  and everyone can see it does not share them",
          joined(got_d).get(uid("presg"), {}).get("v") == 0, got_d)
    await d.send(json.dumps(world))
    check("  so it hears no monsters", not of(await collect(g), "w"))
    await g.close()
    await collect(d)
    await collect(e)
    await collect(f)

    await f.send(json.dumps({"t": "sync"}))
    got_d = await collect(d)
    got_f = await collect(f)
    check("a game that rebuilt its world is told again who leads",
          (last_lead(got_f) or {}).get("id") == uid("presd"), got_f)
    check("  and the leader is asked to send it everything again",
          of(got_d, "need") == [{"t": "need", "id": uid("presf")}], got_d)

    await d.close()
    got_e = await collect(e)
    got_f = await collect(f)
    check("when the leader goes, the game that came in next takes over",
          last_lead(got_e) == {"t": "lead", "a": "crypt", "id": uid("prese"), "n": 1, "b": booked("crypt")}, got_e)
    check("  and everyone left is told", (last_lead(got_f) or {}).get("id") == uid("prese"), got_f)
    check("  and the server agrees", server.leaders.get("crypt") is server.players.get(uid("prese")))
    await e.send(json.dumps(world))
    check("the new leader's world reaches the others", of(await collect(f), "w") == [world])

    await e.send(state("dungeon", x=1.0, y=1.0))
    got_e = await collect(e)
    got_f = await collect(f)
    check("a leader walking into another area hands this one on",
          (last_lead(got_f) or {}).get("id") == uid("presf"), got_f)
    check("  and leads the empty one it walked into",
          (last_lead(got_e) or {}) == {"t": "lead", "a": "dungeon", "id": uid("prese"), "n": 0,
                                       "b": booked("dungeon")}, got_e)
    await e.send(json.dumps(world))
    check("  whose monsters nobody in the old area hears", not of(await collect(f), "w"))

    big = {"t": "w", "d": {"spawn": [{"id": n, "s": "res://scene/enemy/" + "x" * 60 + ".tscn"}
                                     for n in range(120)]}}
    await f.send(json.dumps(big))
    got_f = await collect(f, 0.3)
    check("a leader's world message far bigger than a state is not refused",
          not byes(got_f) and not of(got_f, "_closed"), got_f[-2:])
    await f.send(json.dumps({"t": "h", "p": [[1, 1, 0]], "pad": "x" * 4000}))
    got_f = await collect(f, 0.5)
    check("  but anything else that big still closes the socket",
          got_f and got_f[-1]["t"] == "_closed" and f.close_code == 1009, (got_f[-2:], f.close_code))
    await e.close()
    await asyncio.sleep(0.1)
    check("an empty area has no leader", not server.leaders, server.leaders)

    # =========================================================================
    section("P-8 THE BOOKS: THE SERVER COUNTS EVERY MONSTER'S HEALTH, AND CHANGES NOTHING")
    # =========================================================================
    # 0.10.0, E3_SCOPE.md option C step 1. Every leader's world and every
    # follower's hit is also read into combatbook.py's books; what they find
    # is written to combat_kills and combat_flags. The relay is untouched.
    check("the books are on with this catalogue", presence.BOOKS)
    HAL = account("presh")
    IVY = account("presi", "mage")
    raw, _ = ticket(HAL)
    ident = json.loads(sql("SELECT identity FROM presence_tickets WHERE token_hash = ?",
                           (presence._hash(raw),))[0]["identity"])
    check("a ticket carries what the books hold a character to: its gear and fighting skills",
          ident.get("gear") == [] and isinstance(ident.get("skills"), dict), ident)
    sql("INSERT INTO carry_items (user_id, slot, position, item_id, quantity) VALUES (?, 0, 0, 'ironsword', 1)",
        (uid("presh"),))
    sql("INSERT OR REPLACE INTO skills (user_id, slot, skill_id, level, xp) VALUES (?, 0, 'attack', 7, 0)",
        (uid("presh"),))
    raw, _ = ticket(HAL)
    ident = json.loads(sql("SELECT identity FROM presence_tickets WHERE token_hash = ?",
                           (presence._hash(raw),))[0]["identity"])
    check("  gear carried counts as well as gear worn, and the skills are the character's",
          ident.get("gear") == ["ironsword"] and ident["skills"].get("attack") == 7, ident)

    spots = [s for s in presence.gamedata.AREAS["bigfield"]["spawns"] if s["e"] == "firesprite"][:3]
    fire = presence.gamedata.ENEMIES["firesprite"]

    def rec(i, spot, hp=None):
        return {"id": i, "o": spot["o"], "s": "res://scene/enemy/firesprite.tscn", "pp": "ysortworld",
                "x": spot["x"], "y": spot["y"], "a": "idledown", "hp": hp or fire["max_hp"],
                "mh": fire["max_hp"], "p": {"ed": fire["resource"], "eo": -1, "lr": 250.0, "g": False}}

    h, welcome = await enter(port, HAL, "bigfield", v=presence.BOOKS_VERSION, x=spots[0]["x"] + 20, y=spots[0]["y"])
    check("the welcome says this server keeps books", welcome.get("books") is True, welcome)
    await collect(h)
    full = {"t": "w", "d": {"full": True, "reset": True, "part": 0, "parts": 1, "wave": -1,
                            "spawn": [rec(1, spots[0]), rec(2, spots[1])]}}
    await h.send(json.dumps(full))
    await asyncio.sleep(0.1)
    book = server.books.get("bigfield")
    check("a leader alone still has its world read into the books",
          book is not None and set(book.monsters) == {1, 2}, book and book.monsters)

    i, _ = await enter(port, IVY, "bigfield", v=presence.BOOKS_VERSION, x=spots[0]["x"] - 20, y=spots[0]["y"])
    got_h = await collect(h)
    seen = joined(got_h).get(uid("presi"), {})
    check("what the books hold a player to is never shown to anyone", seen and "gear" not in seen
          and "skills" not in seen, seen)
    await collect(i)
    ivy_bounds = server.players[uid("presi")].fighter.bounds
    hal_bounds = server.players[uid("presh")].fighter.bounds
    # By the rate: since game 0.71.0 a bare mage's critical spike is as big a
    # single hit as Hal's kitted swing and wave.
    check("  each player's bounds come from their own ticket",
          hal_bounds["dps"] > ivy_bounds["dps"] > 0 and ivy_bounds["max_hit"] > 0, (hal_bounds, ivy_bounds))
    half = fire["max_hp"] // 2
    left_hp = fire["max_hp"] - half
    sent = 0
    while sent < half:
        n = min(ivy_bounds["max_hit"], half - sent)
        await i.send(json.dumps({"t": "h", "p": [[1, n, 0]]}))
        sent += n
        await asyncio.sleep(n / ivy_bounds["dps"])
    got_h = await collect(h, 0.2)
    check("a follower's hits still reach the leader, exactly as before",
          sum(p[1] for m in of(got_h, "h") for p in m["p"]) == half, of(got_h, "h")[-1:])
    own = []
    while sum(own) < left_hp:
        own.append(min(hal_bounds["max_hit"], left_hp - sum(own)))
    world = {"t": "w", "d": {"hits": [[1, n, 0] for n in own],
                             "ev": [{"k": "die", "id": 1, "x": spots[0]["x"], "y": spots[0]["y"]}]}}
    await h.send(json.dumps(world))
    got_i = await collect(i)
    check("a world carrying the leader's own hits reaches the others exactly as sent",
          of(got_i, "w") == [world], got_i)
    await h.send(json.dumps({"t": "w", "d": {"ev": [{"k": "die", "id": 2, "x": 0, "y": 0}]}}))
    await asyncio.sleep(combatbook.HOLD_SECONDS + server.flush_seconds + 0.4)
    rows = sql("SELECT * FROM combat_kills WHERE area = 'bigfield' ORDER BY id")
    first = {r["user_id"]: r for r in rows if r["origin"] == spots[0]["o"]}
    check("a monster both players killed is AGREED, one row each with their own damage",
          set(first) == {uid("presh"), uid("presi")}
          and all(r["verdict"] == "agreed" for r in first.values())
          and first[uid("presi")]["damage"] == half and first[uid("presh")]["damage"] == left_hp
          and first[uid("presi")]["slot"] == 0 and first[uid("presh")]["leader_id"] == uid("presh"),
          [dict(r) for r in rows])
    second = [r for r in rows if r["origin"] == spots[1]["o"]]
    check("one the leader says died with nobody hitting it is SHORT, on the leader",
          len(second) == 1 and second[0]["verdict"] == "short" and second[0]["user_id"] == uid("presh")
          and second[0]["hp_left"] == fire["max_hp"], [dict(r) for r in second])

    await h.send(json.dumps({"t": "w", "d": {"ev": [{"k": "spawn", "r": rec(3, spots[2])}]}}))
    await asyncio.sleep(0.1)
    await i.send(json.dumps({"t": "h", "p": [[3, ivy_bounds["max_hit"] * 5, 0]]}))
    await asyncio.sleep(combatbook.PENDING_SECONDS + server.flush_seconds + 0.4)
    flags = sql("SELECT * FROM combat_flags WHERE user_id = ?", (uid("presi"),))
    check("a hit bigger than the character could land is written down, with the numbers",
          [f["kind"] for f in flags] == ["hit_too_big"] and str(ivy_bounds["max_hit"] * 5) in flags[0]["detail"],
          [dict(f) for f in flags])
    await collect(h)
    await collect(i)

    await h.send(json.dumps({"t": "w", "d": {"snap": [[999, 1.0, 1.0, "idledown", 5]]}}))
    got_h = await collect(h)
    check("a leader that talks of a monster the books never saw is asked for everything, for game 0",
          {"t": "need", "id": 0} in of(got_h, "need"), got_h)
    await collect(i)
    await h.send(json.dumps({"t": "w", "to": 0, "d": {"full": True, "reset": False, "part": 0, "parts": 1,
                                                       "spawn": [dict(rec(999, spots[1]), hp=40)]}}))
    await asyncio.sleep(0.1)
    check("  and its answer, to nobody, is read by the books alone",
          999 in book.monsters and book.monsters[999].hp == 40 and not of(await collect(i), "w"),
          (sorted(book.monsters), book.monsters.get(999) and book.monsters[999].hp))

    await i.close()
    await asyncio.sleep(0.1)
    i, _ = await enter(port, IVY, "bigfield", v=2, x=spots[0]["x"] - 20, y=spots[0]["y"])
    await asyncio.sleep(0.1)
    await collect(h)
    await h.close()
    got_i = await collect(i)
    check("a game from before the books still leads an area it is alone in",
          (last_lead(got_i) or {}).get("id") == uid("presi"), got_i)
    await i.send(json.dumps({"t": "w", "d": {"full": True, "reset": True, "part": 0, "parts": 1,
                                             "spawn": [rec(1, spots[0])]}}))
    await i.send(json.dumps({"t": "w", "d": {"ev": [{"k": "die", "id": 1, "x": 0, "y": 0}]}}))
    await asyncio.sleep(combatbook.HOLD_SECONDS + server.flush_seconds + 0.4)
    check("  but nothing it kills is judged - it never sends its own hits - so no row, not a false SHORT",
          len(sql("SELECT * FROM combat_kills WHERE area = 'bigfield'")) == len(rows) + 0,
          [dict(r) for r in sql("SELECT * FROM combat_kills WHERE area = 'bigfield'")])
    await i.close()
    await asyncio.sleep(0.1)
    h, _ = await enter(port, HAL, "bigfield", v=presence.BOOKS_VERSION, x=spots[0]["x"] + 20, y=spots[0]["y"])
    i, _ = await enter(port, IVY, "bigfield", v=presence.BOOKS_VERSION, x=spots[0]["x"] - 20, y=spots[0]["y"])
    await collect(h)
    await collect(i)
    book = server.books.get("bigfield")

    odd = {"t": "w", "d": {"ev": "x", "snap": 5, "full": True, "spawn": [1, None], "hits": "lots"}}
    await h.send(json.dumps(odd))
    check("a world the books cannot read is still passed on exactly as sent",
          of(await collect(i), "w") == [odd])
    errors = server._book_errors
    book.world = lambda *args: 1 / 0
    await h.send(json.dumps(odd))
    await i.send(json.dumps({"t": "h", "p": [[1, 5, 0]]}))
    got_i = await collect(i)
    got_h = await collect(h)
    del book.world
    check("  and a book that breaks outright breaks nothing else: the world and the hits still go through",
          of(got_i, "w") == [odd] and of(got_h, "h") and server._book_errors == errors + 1,
          (got_i, got_h, server._book_errors))

    presence.BOOKS = False
    try:
        j, welcome = await enter(port, login("presa"), v=2)
        check("ELUSION_BOOKS=off: the welcome says so", welcome.get("books") is False, welcome)
        check("  and the player has nothing to be judged by", server.players[uid("presa")].fighter is None)
        await j.close()
    finally:
        presence.BOOKS = True
    ALICE = login("presa")
    a, _ = await enter(port, ALICE, "field", x=100.0, y=200.0)
    await collect(b)

    bare = os.path.join(testdir.PATH, "elusion_presence_bare.db")
    if os.path.exists(bare):
        os.remove(bare)
    sqlite3.connect(bare).close()
    keep = presence.DB_PATH
    presence.DB_PATH = bare
    try:
        presence.write_books([dict(rows[0])], [(1, "field", "too_fast", 1, "x", 1, 1)], prune_before=0)
        quiet = True
    except Exception as exc:  # noqa: BLE001
        quiet = repr(exc)
    finally:
        presence.DB_PATH = keep
    check("a database from before the books' tables is not an error", quiet is True, quiet)
    await h.send(json.dumps({"t": "w", "d": {"ev": [{"k": "spawn", "r": rec(5, spots[2])}]}}))
    await asyncio.sleep(0.1)
    await h.close()
    await i.close()
    await asyncio.sleep(0.1)
    check("an emptied area's books keep its living monsters a while, for a link coming back",
          book.monsters and book.empty_since is not None, book.monsters)
    await asyncio.sleep(combatbook.EMPTY_KEEP + 0.2)
    check("  then forget them: the next game in loads the scene afresh", not book.monsters, book.monsters)

    # =========================================================================
    section("P-9 ATTACKS AND LEVERS: A PICTURE OF EVERY ATTACK, AND ONE GATE FOR EVERYONE")
    # =========================================================================
    # Game 0.19.0. The owner: "i could not see their attacks but they could see
    # mine the had to lower the gate to boss". In an area of its own, "town".
    HAL = account("presh", "mage")
    IVY = account("presi", "tank")
    JON = account("presj")
    KIT = account("presk", "healer")
    h, welcome = await enter(port, HAL, "town", x=500.0, y=500.0)
    check("the welcome says attacks and levers are passed on", welcome.get("x") == presence.RELAY_VERSION, welcome)
    i, _ = await enter(port, IVY, "town", x=520.0, y=500.0)
    j, _ = await enter(port, JON, "elusion", x=10.0, y=10.0)
    await collect(h), await collect(i), await collect(j)

    # ---- the game's clock on every step ----
    await h.send(json.dumps({"t": "s", "a": "town", "x": 501.0, "y": 500.0, "m": "walkright",
                             "fx": [], "pet": "", "ts": 81234}))
    move = moved(await collect(i)).get(uid("presh"))
    check("a step carries the game's own clock to the others (ts)", move and move[6] == 81234, move)
    await h.send(json.dumps({"t": "s", "a": "town", "x": 502.0, "y": 500.0, "m": "walkright",
                             "fx": [], "pet": "", "ts": 81334.0}))
    move = moved(await collect(i)).get(uid("presh"))
    check("  a whole number sent as a float is that number", move and move[6] == 81334
          and isinstance(move[6], int), move)
    k, _ = await enter(port, KIT, "town", x=540.0, y=500.0)
    entry = joined(await collect(k)).get(uid("presh"))
    check("  and arriving, you are told everyone's latest", entry and entry.get("ts") == 81334, entry)
    await collect(h), await collect(i)
    bad_clocks = [-5, 1.5, "81434", True, presence.MAX_CLOCK + 1, None]
    for clock in bad_clocks:
        await h.send(json.dumps({"t": "s", "a": "town", "x": 503.0, "y": 500.0, "m": "walkright",
                                 "fx": [], "pet": "", "ts": clock}))
    check("a clock that is not one (%d kinds) refuses the state" % len(bad_clocks),
          not moved(await collect(i)), None)
    for n in range(presence.MAX_STEPS_PER_TICK + 3):
        await h.send(json.dumps({"t": "s", "a": "town", "x": 510.0 + n, "y": 500.0, "m": "walkright",
                                 "fx": [], "pet": "", "ts": 90000 + n}))
    got_i = await collect(i)
    per_message = [[e for e in m["p"] if e[0] == uid("presh")] for m in of(got_i, "moves")]
    check("a burst of steps in one tick keeps the newest %d" % presence.MAX_STEPS_PER_TICK,
          per_message and all(len(steps) <= presence.MAX_STEPS_PER_TICK for steps in per_message)
          and per_message[-1][-1][1] == 510.0 + presence.MAX_STEPS_PER_TICK + 2, per_message)
    await h.send(json.dumps({"t": "s", "a": "town", "x": 500.0, "y": 500.0, "m": "idleright",
                             "fx": [], "pet": "", "ts": 91000}))
    await collect(h), await collect(i), await collect(k)

    # ---- attacks ----
    attacks = [["meteor", 91100, 500.0, 500.0, 640.25, 410.0, 0, 1],
               ["meteor", 91100, 500.0, 500.0, 660.0, 420.0, 250, 0],
               ["dyn", 91200.0, 500.04, 499.96, 560.0, 500.0, 120.0, 0]]
    await h.send(json.dumps({"t": "x", "e": attacks}))
    got_i, got_h, got_j = await collect(i), await collect(h), await collect(j)
    heard = of(got_i, "x")
    check("an attack is passed to everyone else in the area, who made it named",
          len(heard) == 1 and heard[0]["id"] == uid("presh") and len(heard[0]["e"]) == 3, got_i)
    check("  checked and tidied: positions to a tenth, whole clocks and delays",
          heard and heard[0]["e"][2] == ["dyn", 91200, 500.0, 500.0, 560.0, 500.0, 120, 0]
          and heard[0]["e"][0] == ["meteor", 91100, 500.0, 500.0, 640.2, 410.0, 0, 1], heard)
    check("  never back to the game that made it", not of(got_h, "x"), got_h)
    check("  and never to another area", not of(got_j, "x"), got_j)
    check("  a picture is not a hit: nothing goes to anyone as one", not of(got_i, "h") and not of(got_h, "h"))
    await collect(k)
    good = ["slash", 92000, 500.0, 500.0, 520.0, 500.0, 0, 0]
    bad_attacks = [
        [["beam"] + good[1:]],
        [good[:7]],
        [["slash", -1] + good[2:]],
        [["slash", 92000, 950.0, 500.0, 960.0, 500.0, 0, 0]],
        [["meteor", 92000, 500.0, 500.0, 1550.0, 500.0, 0, 0]],
        [["meteor", 92000, 500.0, 500.0, 520.0, 500.0, presence.MAX_ATTACK_DELAY_MS + 1, 0]],
        [["axe", 92000, 500.0, 500.0, 520.0, 500.0, 0, presence.MAX_ATTACK_FLAGS + 1]],
        [["axe", 92000, 500.0, 500.0, 520.0, 500.0, 0, 1.5]],
        [["orb", 92000, True, 500.0, 520.0, 500.0, 0, 0]],
        [["orb", 92000, "500", 500.0, 520.0, 500.0, 0, 0]],
        [good] * (presence.MAX_ATTACKS_PER_MESSAGE + 1),
        [],
        [good, ["slash", 92000, 500.0, 500.0, 1e9, 500.0, 0, 0]],
    ]
    for batch in bad_attacks:
        await h.send(json.dumps({"t": "x", "e": batch}))
    await h.send('{"t": "x", "e": [["slash", 92000, NaN, 500.0, 520.0, 500.0, 0, 0]]}')
    await h.send(json.dumps({"t": "x", "e": "slash"}))
    check("none of %d malformed attack messages reaches anyone - one bad attack refuses its message"
          % (len(bad_attacks) + 2), not of(await collect(i), "x"), None)
    await h.send(json.dumps({"t": "x", "e": [good]}))
    check("  and the socket is still open for a good one after them",
          [m["e"] for m in of(await collect(i), "x")] == [[good]])
    beam = ["laser", 92100, 500.0, 500.0, 780.0, 500.0, 0, 0]
    await h.send(json.dumps({"t": "x", "e": [beam]}))
    check("a healer's Gold Staff beam is passed on, start to end (game 0.175.1)",
          [m["e"] for m in of(await collect(i), "x")] == [[beam]])
    lost, _ = await enter(port, HAL)
    await collect(h)
    await lost.send(json.dumps({"t": "x", "e": [good]}))
    check("an attack from a game standing nowhere yet goes nowhere", not of(await collect(i), "x"))
    await lost.close()
    h, _ = await enter(port, HAL, "town", x=500.0, y=500.0)
    await collect(h), await collect(i), await collect(k)
    check("the rate leaves room for ten states, ten batches of hits and ten of attack pictures a second",
          presence.RATE_PER_SECOND >= 3 * 10 + 5 and presence.BURST >= 2 * presence.RATE_PER_SECOND,
          (presence.RATE_PER_SECOND, presence.BURST))

    # ---- levers ----
    OUT, IN = "ysortworld/interactables/levergatesout", "ysortworld/interactables/levergatesin"
    await h.send(json.dumps({"t": "l", "n": OUT, "on": True}))
    got_i, got_h, got_j = await collect(i), await collect(h), await collect(j)
    check("a lever pulled is passed to everyone else in the area",
          of(got_i, "l") == [{"t": "l", "id": uid("presh"), "n": OUT, "on": True}], got_i)
    check("  not back, and not to another area", not of(got_h, "l") and not of(got_j, "l"))
    await k.close()
    await collect(h), await collect(i)
    k, _ = await enter(port, KIT, "town", x=540.0, y=500.0)
    got_k = await collect(k)
    check("a game walking in later is told the levers pulled", of(got_k, "levers") == [
        {"t": "levers", "p": [[OUT, True]]}], got_k)
    await i.send(json.dumps({"t": "l", "n": IN, "on": False}))
    await h.send(json.dumps({"t": "l", "n": OUT, "on": False}))
    await collect(h), await collect(i), await collect(k)
    await k.send(json.dumps({"t": "sync"}))
    got_k = await collect(k)
    check("  in the order they were last pulled, so two levers on one gate end where the last pull left it",
          of(got_k, "levers") == [{"t": "levers", "p": [[IN, False], [OUT, False]]}], got_k)
    bad_levers = [{"n": "../../db", "on": True}, {"n": "a b", "on": True}, {"n": "x" * 129, "on": True},
                  {"n": OUT, "on": 1}, {"n": OUT}, {"on": True}, {"n": 5, "on": True}, {"n": "", "on": True}]
    for bad_lever in bad_levers:
        await h.send(json.dumps(dict(bad_lever, t="l")))
    check("none of %d malformed lever pulls is passed on or remembered" % len(bad_levers),
          not of(await collect(i), "l") and list(server.levers["town"]) == [IN, OUT], server.levers.get("town"))
    for n in range(presence.MAX_LEVERS_PER_AREA):
        await h.send(json.dumps({"t": "l", "n": "lever%d" % n, "on": True}))
    await collect(h), await collect(i), await collect(k)
    check("an area remembers at most %d levers - a new name past that is refused"
          % presence.MAX_LEVERS_PER_AREA, len(server.levers["town"]) == presence.MAX_LEVERS_PER_AREA
          and "lever%d" % (presence.MAX_LEVERS_PER_AREA - 1) not in server.levers["town"],
          len(server.levers["town"]))
    await h.send(json.dumps({"t": "l", "n": OUT, "on": True}))
    check("  while one it knows can still be pulled", of(await collect(i), "l")
          and list(server.levers["town"])[-1] == OUT and server.levers["town"][OUT] is True)
    for ws in (h, i, k):
        await ws.close()
    await asyncio.sleep(0.15)
    check("the area emptied, its levers are forgotten: the next game in loads every lever as built",
          "town" not in server.levers, server.levers.keys())
    h, _ = await enter(port, HAL, "town", x=500.0, y=500.0)
    check("  and is told of none", not of(await collect(h), "levers"))
    await h.close()
    await j.close()

    # =========================================================================
    section("P-10 THE AURA'S HEALS: A HEALER'S AURA IS WRITTEN DOWN FOR EVERYONE IT REACHES")
    # =========================================================================
    # Game 0.40.0. The owner: "Heal players + hurt monsters", and of the blobs:
    # "each blob travels to players outside of the circle giving them hp".
    # Every game heals its own player from the picture; this server writes it
    # down for the API's healing check.
    share, reach, cooldown = presence.aura_numbers()
    hrow = (presence.gamedata.COMBAT.get("classes") or {}).get("healer") or {}
    check("the aura's numbers come from the catalogue's healer row",
          share == float(hrow.get("aura_heal_share")) and reach == float(hrow.get("aura_reach"))
          and cooldown == float(hrow.get("aura_cooldown")) and share > 0 and reach > 0 and cooldown > 0,
          (share, reach, cooldown))
    check("  \"heal\" is a kind of attack picture", "heal" in presence.ATTACK_KINDS)
    # THE AXE BARRIER (game 0.179.0): "ring", up (1) and away (0), at the
    # warrior's own spot - the last kind, so every game's list keeps its order.
    rung = presence.clean_attacks({"e": [["ring", 1000, 500.0, 500.0, 500.0, 500.0, 0, 1],
                                         ["ring", 1001, 500.0, 500.0, 500.0, 500.0, 0, 0]]}, (500.0, 500.0))
    check("  \"ring\" (a warrior's axe barrier, up and away) is one too",
          rung is not None and len(rung) == 2 and "ring" in presence.ATTACK_KINDS, rung)
    # THE CHAIN (game 0.181.0): "chain", from the mage to the first monster
    # struck, flag 1 the Meteorite's rain - the last kind, so every game's
    # list keeps its order.
    chained = presence.clean_attacks({"e": [["chain", 1000, 500.0, 500.0, 620.0, 540.0, 0, 0],
                                            ["chain", 1001, 500.0, 500.0, 620.0, 540.0, 0, 1]]}, (500.0, 500.0))
    check("  \"chain\" (a mage's chain lightning, and the rain) is one too",
          chained is not None and len(chained) == 2 and "chain" in presence.ATTACK_KINDS, chained)
    # THE FIRE DOME (game 0.182.0): "dome", planted at the tank's feet, flag 1
    # the Inferno, 2 the sticks - the last kind, so every game's list keeps
    # its order.
    domed = presence.clean_attacks({"e": [["dome", 1000, 500.0, 500.0, 500.0, 500.0, 0, 0],
                                          ["dome", 1001, 500.0, 500.0, 500.0, 500.0, 0, 1],
                                          ["dome", 1002, 500.0, 500.0, 500.0, 500.0, 0, 2]]}, (500.0, 500.0))
    check("  \"dome\" (a tank's fire dome, the Inferno and the sticks) is one too",
          domed is not None and len(domed) == 3 and "dome" in presence.ATTACK_KINDS, domed)
    # THE DOME'S HEAT (game 0.186.0): from the tank, to its dome, 0 to 255 -
    # the last kind, so every game's list keeps its order.
    heated = presence.clean_attacks({"e": [["heat", 1003, 500.0, 500.0, 560.0, 520.0, 0, 0],
                                           ["heat", 1004, 500.0, 500.0, 560.0, 520.0, 0, 255]]}, (500.0, 500.0))
    check("  \"heat\" (how hot a tank's dome is now, 0 to 255) is the last of them",
          heated is not None and len(heated) == 2 and presence.ATTACK_KINDS[-1] == "heat"
          and presence.ATTACK_KINDS[-2] == "dome", heated)
    check("    and a heat past 255 is refused, as any flags past it are",
          presence.clean_attacks({"e": [["heat", 1005, 500.0, 500.0, 560.0, 520.0, 0, 256]]}, (500.0, 500.0)) is None)
    MEND = account("presmend", "healer")
    NEAR = account("presnear")
    AFAR = account("presafar", "mage")
    ELSE = account("preselse", "tank")
    m, _ = await enter(port, MEND, "town", x=500.0, y=500.0)
    n, _ = await enter(port, NEAR, "town", x=600.0, y=520.0)
    f, _ = await enter(port, AFAR, "town", x=500.0, y=900.0)
    e, _ = await enter(port, ELSE, "elusion", x=530.0, y=480.0)
    for ws in (m, n, f, e):
        await collect(ws)

    def grants():
        return {r["user_id"]: (r["target"], r["amount"]) for r in sql(
            "SELECT user_id, target, amount FROM consume_grants WHERE item_id = ?", (presence.HEAL_GRANT_ID,))}

    def owed(name, class_id):
        top = presence.gamedata.max_stats_for(class_id, 1, {})["max_hp"]
        return ("HP", math.ceil(top * share) + presence.HEAL_ROUNDING)

    heal = ["heal", 93000, 500.0, 500.0, 530.0, 480.0, 0, 0]
    await m.send(json.dumps({"t": "x", "e": [heal]}))
    heard = of(await collect(n), "x")
    await collect(m), await collect(f), await collect(e)
    check("a healer's aura is passed on as a picture, as every attack is",
          heard and heard[0]["e"] == [heal] and heard[0]["id"] == uid("presmend"), heard)
    got = grants()
    check("  and written down for the healer and everyone in the area within its reach",
          got.get(uid("presmend")) == owed("presmend", "healer") and got.get(uid("presnear")) == owed("presnear", "warrior"),
          got)
    check("  'HP', the aura's share of each one's own maximum, rounded up, and a little for the game's rounding",
          got.get(uid("presnear"), ("", 0))[1] == math.ceil(
              presence.gamedata.max_stats_for("warrior", 1, {})["max_hp"] * share) + presence.HEAL_ROUNDING, got)
    check("  not for anyone further than the reach, nor in another area",
          uid("presafar") not in got and uid("preselse") not in got, got)
    before = len(sql("SELECT id FROM consume_grants WHERE item_id = ?", (presence.HEAL_GRANT_ID,)))
    await m.send(json.dumps({"t": "x", "e": [["heal", 93100, 500.0, 500.0, 530.0, 480.0, 0, 0]]}))
    again = of(await collect(n), "x")
    after = len(sql("SELECT id FROM consume_grants WHERE item_id = ?", (presence.HEAL_GRANT_ID,)))
    check("a second aura sooner than the cooldown is passed on as a picture and written down for nobody",
          again and before == after == 2, (before, after))
    await n.send(json.dumps({"t": "x", "e": [["heal", 93200, 600.0, 520.0, 600.0, 520.0, 0, 0]]}))
    from_warrior = of(await collect(m), "x")
    check("  nor is one from anybody but a healer",
          from_warrior and len(sql("SELECT id FROM consume_grants WHERE item_id = ?", (presence.HEAL_GRANT_ID,))) == 2)
    mender = server.players[uid("presmend")]
    mender.last_aura -= cooldown
    owed_now = server.note_heal(mender, 500.0, 900.0)
    written = await server.grant_heals()
    check("once the cooldown has passed, the next is written down - here, for the one it reached",
          [p.user_id for p in owed_now] == [uid("presafar")] and [w[0] for w in written] == [uid("presafar")],
          (owed_now, written))
    check("  the slot each grant is for is the character's own",
          all(w[1] == 0 for w in written) and mender.slot == 0, written)
    # THE GOLD STAFF'S ROLLS (game 0.180.0): "healers staff 10% chance for
    # double heal 1% chance to heal every allie in the party". Honoured only
    # for a healer holding the Gold Staff; a party heal reaches the party in
    # the area, never anybody else.
    near_p, afar_p, else_p = (server.players[uid(n_)] for n_ in ("presnear", "presafar", "preselse"))
    saved = (dict(mender.identity), mender.party, near_p.party, afar_p.party, else_p.party)

    def rolled(flags, gear):
        mender.last_aura -= cooldown
        mender.identity["gear"] = gear
        mender.identity["lvl"] = 40
        got_owed = server.note_heal(mender, 500.0, 500.0, flags=flags)
        rows = list(server._heals)
        server._heals.clear()
        return sorted(p.user_id for p in got_owed), {r[0]: r[2] for r in rows}

    mender.party = near_p.party = afar_p.party = else_p.party = 4242
    who, shares = rolled(presence.HEAL_DOUBLE_FLAG, ["goldstaff"])
    check("a doubled aura (the Gold Staff's 10%) owes twice the share, to the ones it reached",
          who == sorted([uid("presmend"), uid("presnear")]) and set(shares.values()) == {share * presence.HEAL_DOUBLE},
          (who, shares))
    who, shares = rolled(presence.HEAL_PARTY_FLAG, ["goldstaff"])
    check("  one that reached the party (the 1%) owes the share to every member in the area, however far - "
          "never one in another area",
          who == sorted([uid("presmend"), uid("presnear"), uid("presafar")]) and set(shares.values()) == {share},
          (who, shares))
    who, shares = rolled(presence.HEAL_PARTY_FLAG | presence.HEAL_DOUBLE_FLAG, ["goldstaff"])
    check("  both at once: twice the share, to the whole party here",
          who == sorted([uid("presmend"), uid("presnear"), uid("presafar")])
          and set(shares.values()) == {share * presence.HEAL_DOUBLE}, (who, shares))
    afar_p.party = 999
    who, _ = rolled(presence.HEAL_PARTY_FLAG, ["goldstaff"])
    check("  somebody in another party, out of reach, is owed nothing", uid("presafar") not in who, who)
    afar_p.party = 4242
    who, shares = rolled(presence.HEAL_PARTY_FLAG | presence.HEAL_DOUBLE_FLAG, ["ironsword"])
    check("without a Gold Staff the rolls grant no more than a plain aura",
          who == sorted([uid("presmend"), uid("presnear")]) and set(shares.values()) == {share}, (who, shares))
    mender.party = 0
    who, _ = rolled(presence.HEAL_PARTY_FLAG, ["goldstaff"])
    check("  and a healer in no party reaches only who the aura reached",
          who == sorted([uid("presmend"), uid("presnear")]), who)
    mender.last_aura = time.monotonic()
    check("  and a roll never beats the cooldown",
          server.note_heal(mender, 500.0, 500.0, flags=presence.HEAL_DOUBLE_FLAG) == [])
    mender.identity.clear()
    mender.identity.update(saved[0])
    mender.party, near_p.party, afar_p.party, else_p.party = saved[1:]
    check("  holds_heal_rolls reads the gear: a Gold Staff yes, a sword no, nothing no",
          presence.holds_heal_rolls({"cls": "healer", "gear": ["goldstaff"], "lvl": 40})
          and not presence.holds_heal_rolls({"cls": "healer", "gear": ["ironsword"], "lvl": 40})
          and not presence.holds_heal_rolls({"cls": "healer", "gear": [], "lvl": 40}))
    for ws in (m, n, f, e):
        await ws.close()
    await asyncio.sleep(0.1)

    # =========================================================================
    section("P-11 PARTY VOICE: A CALL'S SETUP PASSES ONLY BETWEEN TWO IN VOICE IN ONE PARTY")
    # =========================================================================
    # Game 0.43.0. The owner: "I really really want the option for voice chat
    # in game for parties". The voice never comes here; what starts a call does.
    VA = account("presva")
    VB = account("presvb", "mage")
    VC = account("presvc", "healer")
    VD = account("presvd", "tank")
    va, _ = await enter(port, VA, "town")
    vb, _ = await enter(port, VB, "voiceside")
    vc_, _ = await enter(port, VC, "town")
    vd, _ = await enter(port, VD, "town")
    for ws in (va, vb, vc_, vd):
        await collect(ws)

    def voice(messages):
        return of(messages, "vs")

    await va.send(json.dumps({"t": "vs", "on": True}))
    got = voice(await collect(va))
    check("joining voice in no party: told no (off: party), and not in it",
          got == [{"t": "vs", "off": "party"}] and not server.players[uid("presva")].voice, got)
    client.post("/api/party/invite", headers=VA, json={"username": "presvb"})
    client.post("/api/party/respond", headers=VB, json={"from": "presva", "accept": True})
    client.post("/api/party/invite", headers=VA, json={"username": "presvc"})
    client.post("/api/party/respond", headers=VC, json={"from": "presva", "accept": True})
    await va.send(json.dumps({"t": "vs", "on": True}))
    got = voice(await collect(va))
    check("the first in voice in a party is told nobody else is", got == [{"t": "vs", "in": []}], got)
    await vb.send(json.dumps({"t": "vs", "on": True}))
    got_b, got_a = voice(await collect(vb)), voice(await collect(va))
    check("the next is told who is (it calls them) - in another area, too",
          got_b == [{"t": "vs", "in": [{"id": uid("presva"), "name": "presva"}]}], got_b)
    check("  and they are told it came (they wait for its call)",
          got_a == [{"t": "vs", "join": {"id": uid("presvb"), "name": "presvb"}}], got_a)
    offer = {"k": "sdp", "sdp": {"type": "offer", "sdp": "v=0\r\n" + "a=x\r\n" * 600}}
    await vb.send(json.dumps({"t": "vc", "to": uid("presva"), "d": offer}))
    got = of(await collect(va), "vc")
    check("a call's setup passes between two in voice in one party, as sent, with who from - "
          "even past the socket's usual size (a description is kilobytes)",
          got == [{"t": "vc", "from": uid("presvb"), "d": offer}]
          and len(json.dumps(offer)) > presence.MAX_MESSAGE_BYTES, len(json.dumps(offer)))
    await vd.send(json.dumps({"t": "vc", "to": uid("presva"), "d": {"k": "ice"}}))
    await vc_.send(json.dumps({"t": "vc", "to": uid("presva"), "d": {"k": "ice"}}))
    await va.send(json.dumps({"t": "vc", "to": uid("presvc"), "d": {"k": "ice"}}))
    await va.send(json.dumps({"t": "vc", "to": uid("presvd"), "d": {"k": "ice"}}))
    heard = [of(await collect(ws), "vc") for ws in (va, vc_, vd)]
    check("nothing passes from somebody in no party, from a member not in voice, "
          "or to somebody not in voice or not in the party", heard == [[], [], []], heard)
    # ANOTHER PARTY, IN VOICE TOO: in voice is not enough - the same party is.
    VE = account("presve", "mage")
    ve, _ = await enter(port, VE, "town")
    await collect(ve)
    client.post("/api/party/invite", headers=VD, json={"username": "presve"})
    client.post("/api/party/respond", headers=VE, json={"from": "presvd", "accept": True})
    await vd.send(json.dumps({"t": "vs", "on": True}))
    await ve.send(json.dumps({"t": "vs", "on": True}))
    await collect(vd), await collect(ve)
    await vd.send(json.dumps({"t": "vc", "to": uid("presva"), "d": {"k": "ice"}}))
    await va.send(json.dumps({"t": "vc", "to": uid("presve"), "d": {"k": "ice"}}))
    crossed = [of(await collect(ws), "vc") for ws in (va, ve)]
    await vd.send(json.dumps({"t": "vc", "to": uid("presve"), "d": {"k": "ice"}}))
    own = of(await collect(ve), "vc")
    check("nor between two in voice in two different parties - while within one, it does",
          crossed == [[], []] and own == [{"t": "vc", "from": uid("presvd"), "d": {"k": "ice"}}], (crossed, own))
    for bad in ({"t": "vc", "to": True, "d": {}}, {"t": "vc", "to": uid("presva"), "d": "text"},
                {"t": "vc", "to": uid("presvb"), "d": {}}, {"t": "vc", "d": {}}):
        await vb.send(json.dumps(bad))
    check("  nor anything not shaped as a call's setup, or to yourself", of(await collect(va), "vc") == []
          and of(await collect(vb), "vc") == [])
    sent = int(presence.VOICE_BURST) + 10
    for i in range(sent):
        await vb.send(json.dumps({"t": "vc", "to": uid("presva"), "d": {"k": "ice", "n": i}}))
    passed_on = len(of(await collect(va, 0.6), "vc"))
    check("at most VOICE_BURST at once pass on, however many are sent",
          int(presence.VOICE_BURST) - 1 <= passed_on <= int(presence.VOICE_BURST) + 2 and passed_on < sent,
          (passed_on, sent))
    big, _ = await enter(port, account("presvbig"), "town")
    await collect(big)
    await big.send(json.dumps({"t": "vc", "to": uid("presva"), "d": {"x": "y" * (presence.VOICE_MAX_BYTES + 10)}}))
    check("  and none bigger than VOICE_MAX_BYTES: the socket goes",
          "too big" in byes(await collect(big)), "")
    await vc_.send(json.dumps({"t": "vs", "on": True}))
    await collect(vc_)
    await collect(va), await collect(vb)
    client.post("/api/party/leave", headers=VB)
    await asyncio.sleep(0.5)
    got_b, got_a, got_c = voice(await collect(vb)), voice(await collect(va)), voice(await collect(vc_))
    check("leaving the party takes you out of its voice within a sweep",
          {"t": "vs", "off": "party"} in got_b and not server.players[uid("presvb")].voice, got_b)
    check("  and the others are told you left it",
          {"t": "vs", "left": uid("presvb")} in got_a and {"t": "vs", "left": uid("presvb")} in got_c, (got_a, got_c))
    await vb.send(json.dumps({"t": "vc", "to": uid("presva"), "d": {"k": "ice"}}))
    check("  after which nothing of yours reaches them", of(await collect(va), "vc") == [])
    await vc_.send(json.dumps({"t": "vs", "on": False}))
    got = voice(await collect(va))
    check("switching voice off tells the others", got == [{"t": "vs", "left": uid("presvc")}], got)
    await vc_.send(json.dumps({"t": "vs", "on": True}))
    await collect(vc_), await collect(va)
    await va.close()
    got = voice(await collect(vc_))
    check("closing the game is leaving voice", got == [{"t": "vs", "left": uid("presva")}], got)
    for ws in (vb, vc_, vd, ve, big):
        await ws.close()
    await asyncio.sleep(0.1)

    # =========================================================================
    section("P-19b THE SERVER OWNS THEIR HEALTH, OVER THE WIRE")
    # =========================================================================
    fire = presence.gamedata.ENEMIES["firesprite"]
    spot = [s for s in presence.gamedata.AREAS["bigfield"]["spawns"] if s["e"] == "firesprite"][0]
    lead_hdr, fol_hdr = account("preshl"), account("preshf", "mage")
    lw, lwel = await enter(port, lead_hdr, "bigfield", v=presence.BOOKS_VERSION, sh=1, x=spot["x"] + 30, y=spot["y"])
    fw, _ = await enter(port, fol_hdr, "bigfield", v=presence.BOOKS_VERSION, sh=1, x=spot["x"] - 30, y=spot["y"])
    check("the welcome says the server owns the monsters' health", lwel.get("sh") == presence.SERVER_HEALTH, lwel)
    await collect(lw)
    await collect(fw)
    record = {"id": 77, "o": spot["o"], "s": "res://scene/enemy/firesprite.tscn", "pp": "ysortworld",
              "x": spot["x"], "y": spot["y"], "a": "idledown", "hp": fire["max_hp"], "mh": fire["max_hp"],
              "p": {"ed": fire["resource"], "eo": -1, "lr": 250.0, "g": False}}
    await lw.send(json.dumps({"t": "w", "d": {"full": True, "reset": True, "part": 0, "parts": 1,
                                              "spawn": [record]}}))
    await asyncio.sleep(0.25)
    first = of(await collect(fw), "hp")
    check("a follower hears the server's count of a monster the leader just showed it",
          any([77, fire["max_hp"], fire["max_hp"]] in m["p"] for m in first), first)
    await collect(lw)
    fol_bounds = server.players[uid("preshf")].fighter.bounds
    owed = fire["max_hp"]
    while owed > 0:
        n = min(fol_bounds["max_hit"], owed)
        await fw.send(json.dumps({"t": "h", "p": [[77, n, 0]]}))
        owed -= n
        await asyncio.sleep(n / fol_bounds["dps"])
    await asyncio.sleep(0.25)
    got_f, got_l = of(await collect(fw), "hp"), of(await collect(lw), "hp")
    check("its hits bring the count to zero, and both games hear the monster is dead",
          any(77 in m.get("d", []) for m in got_f) and any(77 in m.get("d", []) for m in got_l), (got_f, got_l))
    await asyncio.sleep(combatbook.HOLD_SECONDS + server.flush_seconds + 0.4)
    row = sql("SELECT verdict, user_id FROM combat_kills WHERE area = 'bigfield' AND origin = ? AND user_id = ?",
              (spot["o"], uid("preshf")))
    check("  and its death is AGREED for the one who killed it, with no word from the leader",
          row and row[-1]["verdict"] == "agreed", [dict(r) for r in row])
    await lw.close()
    await fw.close()
    await asyncio.sleep(0.1)

    # =========================================================================
    section("P-6 LEAVING")
    # =========================================================================
    await a.close()
    got_b = await collect(b)
    check("closing the game leaves everyone's screen", left(got_b) == [uid("presa")], got_b)
    check("  and the server's memory", uid("presa") not in server.players
          and all(p.user_id != uid("presa") for room in server.rooms.values() for p in room))
    await b.close()
    await asyncio.sleep(0.1)
    check("an empty area is forgotten", not server.rooms, server.rooms)
    # P-9b and P-9c used to follow here, last because these games' tickets are
    # two minutes old by now; they are part 2's, on a server of their own with
    # these settings (on_a_server()).


async def a_crowd_walks_in(port, server):
    """A LEADER ANSWERING IS NOT A GAME GOING TOO FAST (0.76.0): see presence.py."""
    section("P-9c A CROWD WALKS IN: THE LEADER SENDS EVERY ONE OF THEM EVERYTHING, AND STAYS")
    quiet = presence.Player(None, 1, "hash", {}, time.time() + 60)
    quiet.tokens, quiet.stamp = 0.0, time.monotonic() + 3600
    check("a game with an empty bucket is refused", quiet.allow() is False)
    quiet.asked_for_world()
    granted = sum(1 for _ in range(presence.NEED_MESSAGES + 5) if quiet.allow())
    check("  one this server just asked for the world may send NEED_MESSAGES (%d) more, and no more"
          % presence.NEED_MESSAGES, granted == presence.NEED_MESSAGES, granted)
    quiet.asked_for_world()
    quiet.need_credit_until = time.monotonic() - 1
    check("  for NEED_CREDIT_SECONDS after it was asked, not for ever", quiet.allow() is False)
    for _ in range(400):
        quiet.asked_for_world()
    check("  and never more than MAX_NEED_CREDIT, however many walk in",
          quiet.need_credit == presence.MAX_NEED_CREDIT, quiet.need_credit)
    check("NEED_MESSAGES covers what the biggest area's leader sends a newcomer: what changed, and every "
          "authored monster at monstersync.gd's 60 a message",
          presence.NEED_MESSAGES >= 1 + math.ceil(max(len(a.get("spawns", [])) for a in
                                                       json.load(open(os.path.join(HERE, "gamedata.json"),
                                                                      encoding="utf-8"))["areas"].values()) / 60))

    # ---- live: fourteen arrive together; the leader answers each with eight ----
    PARTS = 8
    lead_hdr = account("preslead")
    crowd = [account("prescrowd%d" % n) for n in range(14)]
    lead, _ = await enter(port, lead_hdr, "crowdtest", v=presence.BOOKS_VERSION, x=10.0, y=10.0)
    answered = []
    said = []

    async def lead_plays():
        clock = 0
        try:
            async for raw in lead:
                msg = json.loads(raw)
                if msg.get("t") == "bye":
                    said.append(msg.get("why"))
                if msg.get("t") == "need" and msg.get("id", 0) > 0:
                    to = msg["id"]
                    await lead.send(json.dumps({"t": "w", "d": {"snap": []}}))
                    for part in range(PARTS - 1):
                        await lead.send(json.dumps({"t": "w", "to": to, "d": {
                            "full": True, "reset": False, "part": part, "parts": PARTS - 1, "spawn": [], "wave": 0}}))
                    answered.append(to)
                    clock += 100
                    await lead.send(state("crowdtest", x=10.0 + len(answered), y=10.0, ts=clock))
        except ConnectionClosed:
            said.append("_closed")
    player = asyncio.create_task(lead_plays())
    arrivals = []
    for hdr in crowd:
        ws, _ = await enter(port, hdr, "crowdtest", v=presence.BOOKS_VERSION, x=20.0, y=20.0)
        arrivals.append(ws)
    for _ in range(40):
        if len(answered) >= len(crowd) or said:
            break
        await asyncio.sleep(0.05)
    fulls = [len([m for m in await collect(ws, 0.3) if m.get("t") == "w" and m.get("d", {}).get("full")])
             for ws in arrivals]
    check("fourteen walk in at once and the leader sends each of them everything (%d messages each), "
          "and is not dropped \"too fast\"" % PARTS,
          len(answered) == len(crowd) and not said, (len(answered), said))
    check("  every one of them has its whole world", fulls == [PARTS - 1] * len(crowd), fulls)
    player.cancel()
    for ws in arrivals + [lead]:
        await ws.close()


async def kills_survive_a_failed_write():
    """P-18: a batch of judged deaths that could not be written is tried
    again, and a death written twice is one row (ONE DEATH IS ONE ROW)."""
    section("P-18 A KILL WRITE THAT FAILS IS TRIED AGAIN, AND A DEATH IS ONE ROW HOWEVER OFTEN IT IS WRITTEN")

    def death(n, user_id=1):
        return {"at": int(time.time()), "area": "field", "enemy_id": "lightslime", "origin": "o%d" % n,
                "leader_id": 1, "user_id": user_id, "slot": 0, "verdict": "agreed", "damage": 10,
                "refused": 0, "hp_left": 0, "max_hp": 10, "seconds": 1.0,
                "death": "field:%d:%d" % (n, 1000 + n)}

    def rows_for(origins):
        con = sqlite3.connect(DB_PATH)
        try:
            marks = ",".join("?" * len(origins))
            return con.execute("SELECT origin, user_id FROM combat_kills WHERE origin IN (%s)"
                               " ORDER BY origin, user_id" % marks, origins).fetchall()
        finally:
            con.close()

    one = death(9001)
    presence.write_books([one, death(9001, user_id=2)], [])
    presence.write_books([dict(one)], [])
    got = rows_for(["o9001"])
    check("the same death written twice is one row for each player who hit it",
          got == [("o9001", 1), ("o9001", 2)], got)

    unnamed = dict(death(9002), death="")
    presence.write_books([unnamed], [])
    presence.write_books([dict(unnamed)], [])
    legacy = dict(death(9003))
    del legacy["death"]
    presence.write_books([legacy], [])
    check("  a row with no death named is never held to it (rows from before, a book from before)",
          len(rows_for(["o9002"])) == 2 and len(rows_for(["o9003"])) == 1,
          (rows_for(["o9002"]), rows_for(["o9003"])))

    real = presence.write_books
    tries = []

    def flaky(kills, flags, prune=None):
        tries.append(len(kills))
        if len(tries) == 1:
            raise sqlite3.OperationalError("database is locked")
        return real(kills, flags, prune)

    presence.write_books = flaky
    try:
        quick = presence.PresenceServer(sweep_seconds=5, tick_seconds=5)
        quick._kills = [death(9004), death(9005)]
        await quick.flush_kills()
        kept = len(quick._kills)
        quick._kills.append(death(9006))
        await quick.flush_kills()
        left = len(quick._kills)
    finally:
        presence.write_books = real
    check("a failed write keeps its deaths for the next flush, ahead of what came after",
          kept == 2 and tries == [2, 3] and left == 0, (kept, tries, left))
    got = rows_for(["o9004", "o9005", "o9006"])
    check("  and the next flush writes every one of them, once",
          [r[0] for r in got] == ["o9004", "o9005", "o9006"], got)

    def broken(kills, flags, prune=None):
        raise sqlite3.OperationalError("disk I/O error")

    presence.write_books = broken
    keep_most = presence.KILLS_KEPT_MOST
    presence.KILLS_KEPT_MOST = 3
    try:
        quick = presence.PresenceServer(sweep_seconds=5, tick_seconds=5)
        quick._kills = [death(n) for n in range(9100, 9105)]
        await quick.flush_kills()
        capped = [k["origin"] for k in quick._kills]
        quick._kills.append(death(9200))
        quick._flags = {(1, "field", "too_fast"): [1, "x", 1, 1]}
        await quick.flush_books()
        after_books = [k["origin"] for k in quick._kills]
    finally:
        presence.write_books = real
        presence.KILLS_KEPT_MOST = keep_most
    check("  a write that keeps failing holds at most KILLS_KEPT_MOST, the newest",
          capped == ["o9102", "o9103", "o9104"], capped)
    check("  and the two-second flush keeps its deaths the same way",
          after_books == ["o9103", "o9104", "o9200"], after_books)

    bare = os.path.join(testdir.PATH, "elusion_presence_nodeath.db")
    if os.path.exists(bare):
        os.remove(bare)
    con = sqlite3.connect(bare)
    con.execute("CREATE TABLE combat_kills (id INTEGER PRIMARY KEY, at INTEGER, area TEXT, enemy_id TEXT,"
                " origin TEXT, leader_id INTEGER, user_id INTEGER, slot INTEGER, verdict TEXT,"
                " damage INTEGER, refused INTEGER, hp_left INTEGER, max_hp INTEGER, seconds REAL)")
    con.commit()
    con.close()
    keep = presence.DB_PATH
    presence.DB_PATH = bare
    try:
        quick = presence.PresenceServer(sweep_seconds=5, tick_seconds=5)
        quick._kills = [death(9300)]
        await quick.flush_kills()
        waiting = len(quick._kills)
    finally:
        presence.DB_PATH = keep
    con = sqlite3.connect(bare)
    written = con.execute("SELECT COUNT(*) FROM combat_kills WHERE origin = 'o9300'").fetchone()[0]
    con.close()
    check("  a database app.py has not migrated yet still gets the death, as before (presence first)",
          waiting == 0 and written == 1, (waiting, written))


async def server_owns_health():
    """P-19: THE SERVER OWNS THEIR HEALTH (game 0.87.0)."""
    section("P-19 THE SERVER OWNS THEIR HEALTH: EVERY GAME DRAWS THE BOOKS' COUNT, AND A COUNT AT ZERO IS DEAD")
    sent = []
    real_broadcast = presence.broadcast
    presence.broadcast = lambda connections, text: sent.append((list(connections), json.loads(text)))

    class Game:
        def __init__(self, uid):
            self.uid = uid

    hub = presence.PresenceServer(sweep_seconds=5, tick_seconds=5)
    area = "bigfield"
    spots = [s for s in presence.gamedata.AREAS[area]["spawns"] if s["e"] == "firesprite"][:4]
    fire = presence.gamedata.ENEMIES["firesprite"]
    most = fire["max_hp"]

    def rec(i, spot):
        return {"id": i, "o": spot["o"], "s": "res://scene/enemy/firesprite.tscn", "pp": "ysortworld",
                "x": spot["x"], "y": spot["y"], "a": "idledown", "hp": most,
                "mh": most, "p": {"ed": fire["resource"], "eo": -1, "lr": 250.0, "g": False}}

    def player(uid, health=True, joined=0.0):
        p = presence.Player(Game(uid), uid, "hash-%d" % uid, {"name": "g%d" % uid, "cls": "warrior", "lvl": 22,
                                                             "role": "player"}, time.time() + 60, slot=0)
        p.version = presence.BOOKS_VERSION
        p.fighter.reports_hits = True
        p.fighter.bounds = {}         # held to nothing: this section is about the count, not the bounds
        p.server_health = health
        p.area = p.place = area
        p.joined_at = joined
        hub.players[uid] = p
        hub.rooms.setdefault(area, set()).add(p)
        return p

    def world(p, d):
        msg = {"t": "w", "d": d}
        return hub.relay_world(p, json.dumps(msg), msg)

    def hits(p, rows):
        return hub.relay_hits(p, {"t": "h", "p": rows})

    def frames(p):
        return [m for conns, m in sent if p.ws in conns and m.get("t") == "hp"]

    try:
        lead, ann, old = player(9101, joined=1.0), player(9102, joined=2.0), player(9103, health=False, joined=3.0)
        hub.leaders[area] = lead
        world(lead, {"full": True, "reset": True, "part": 0, "parts": 1,
                     "spawn": [rec(1, spots[0]), rec(2, spots[1]), rec(3, spots[2]), rec(4, spots[3])]})
        book = hub.books[area]
        check("an area's books own their monsters' health", book.owns_health is True)
        sent.clear()
        hub.tick()
        first = frames(ann)
        check("the games that draw it are told each monster's health as the books count it",
              first and sorted(r[0] for r in first[0]["p"]) == [1, 2, 3, 4]
              and all(r[1:] == [most, most] for r in first[0]["p"]), first)
        check("  the leader too, and never a game that did not say it draws it",
              frames(lead) and not frames(old), (frames(lead), frames(old)))

        sent.clear()
        hits(ann, [[1, 100, 0]])
        world(lead, {"snap": [[1, 0.0, 0.0, "idledown", most]], "hits": []})
        hub.tick()
        got = frames(ann)
        check("a hit moves the count every game shows; the leader's word on health moves nothing",
              got and got[0]["p"] == [[1, most - 100, most]] and "d" not in got[0], got)
        sent.clear()
        hub.tick()
        check("  and a tick where nothing moved sends nothing", not frames(ann), frames(ann))

        sent.clear()
        hits(ann, [[1, most - 100, 0]])
        hub.tick()
        got = frames(ann) + frames(lead)
        check("the count reaching zero is a death, on every screen, whatever the leader says",
              got and all(m.get("d") == [1] for m in got) and 1 not in book.monsters, got)
        world(lead, {"ev": [{"k": "die", "id": 1, "x": 0, "y": 0}]})
        await asyncio.sleep(0)
        book.tick(time.time() + combatbook.HOLD_SECONDS + 0.1)
        kills, _flags = book.take()
        mine = [k for k in kills if k["origin"] == spots[0]["o"]]
        check("  judged AGREED at once, one row for the game that hit it, and the leader's late word adds none",
              len(mine) == 1 and mine[0]["user_id"] == 9102 and mine[0]["verdict"] == "agreed", mine)

        sent.clear()
        world(lead, {"snap": [[1, 5.0, 5.0, "idledown", 40]]})
        check("  the leader's last word on it, still in flight, asks for nothing",
              not [m for conns, m in sent if m.get("t") == "need"] and not book.want_full, sent)
        later = time.time() + combatbook.IGNORED_DEATH_SECONDS + 0.5
        book.world(lead.fighter, {"snap": [[1, 5.0, 5.0, "idledown", 40]]}, later)
        book.world(lead.fighter, {"snap": [[1, 6.0, 6.0, "idledown", 40]]}, later + 1)
        check("  but moving it on past IGNORED_DEATH_SECONDS is one strike against the leader, once",
              [s[1] for s in book.take_strikes()] == [9101])

        world(lead, {"ev": [{"k": "die", "id": 4, "x": 0, "y": 0}]})
        book.tick(time.time() + combatbook.HOLD_SECONDS + 0.1)
        book.take()
        check("a leader saying a monster died the count still holds whole is a strike against it",
              [s[1] for s in book.take_strikes()] == [9101])

        # A large slime's death is its split, never the count's.
        large = book.monsters[2]
        large.splitter = (4, "lightslimesmall")
        hits(ann, [[2, most, 0]])
        check("a large slime brought to zero is left to its split", 2 in book.monsters and large.hp <= 0)

        solo_hub_rooms = hub.rooms[area]
        hub.rooms[area] = {lead}
        sent.clear()
        hits(lead, [[3, 50, 0]])
        hub.tick()
        check("a room of one is sent nothing (the leader alone draws its own)", not frames(lead), frames(lead))
        hub.rooms[area] = solo_hub_rooms

        # LEAD STRIKES: three deaths the count did not back hand the area on.
        sent.clear()
        now = time.time()
        for i in range(presence.STRIKES_TO_LOSE):
            hub.strike(area, 9101, "test strike %d" % i, now + i)
        leads = [m for conns, m in sent if m.get("t") == "lead"]
        check("STRIKES_TO_LOSE strikes hand the lead to the next game in line, and everyone hears",
              hub.leaders[area] is ann and leads and leads[-1]["id"] == 9102, leads)
        check("  the new leader is asked to send the old one everything",
              any(m == {"t": "need", "id": 9101} for conns, m in sent if ann.ws in conns), sent)
        check("  and the struck game may not lead here for LEAD_BAN_SECONDS",
              hub.lead_banned(area, 9101, now + 10) and not hub.lead_banned(area, 9101,
                                                                          now + presence.LEAD_BAN_SECONDS + 10))
        hub.lead_bans[(area, 9101)] = time.time() + 60
        hub.rooms[area].discard(ann)
        heirs = [p for p in hub.rooms[area] if p.shares]
        allowed = [p for p in heirs if not hub.lead_banned(area, p.user_id)]
        check("  an heir is chosen from those not barred", allowed and lead not in allowed, allowed)

        hub2 = presence.PresenceServer(sweep_seconds=5, tick_seconds=5)
        hub2.rooms[area] = {lead}
        hub2.leaders[area] = lead
        for i in range(presence.STRIKES_TO_LOSE + 2):
            hub2.strike(area, 9101, "alone", now + i)
        check("a leader alone keeps the lead however it is struck: there is nobody to hand it to",
              hub2.leaders[area] is lead)

        # Stirred mid-life: the raise is counted, so the count reaches zero when the game's does.
        b2 = combatbook.AreaBook(area, presence.gamedata.AREAS[area])
        b2.owns_health = True
        b2.stirred_lands = frozenset({int(fire.get("element", 0) or 0)})
        f = combatbook.Fighter(9201, 0)
        f.reports_hits = True
        b2.world(f, {"full": True, "reset": True, "part": 0, "parts": 1, "spawn": [rec(7, spots[0])]}, now)
        raised = int(most * 1.5)
        b2.world(f, {"ev": [{"k": "mh", "id": 7, "mh": raised, "hp": raised}]}, now)
        check("a stir raising a monster while it stands is counted, not flagged",
              b2.monsters[7].max_hp == raised and b2.monsters[7].hp == raised and not b2.take()[1],
              (b2.monsters[7].max_hp, b2.monsters[7].hp))

        # THE SWELL: a book made after the last read knows the size as well as the lands.
        hub3 = presence.PresenceServer(sweep_seconds=5, tick_seconds=5)
        hub3.set_stirred({4}, 3)
        made = hub3._book("bigfield")
        check("a book made after the stir was read is told the swell too, not only the lands",
              made is not None and made.swell == 3 and made.stirred_lands == frozenset({4}),
              made and (made.swell, made.stirred_lands))
    finally:
        presence.broadcast = real_broadcast


async def kills_written_soon():
    """A DEATH IS WRITTEN SOONER (0.57.0): a game waits on it to be paid."""
    calls = []
    real = presence.write_books
    presence.write_books = lambda kills, flags, prune=None: calls.append((len(kills), len(flags), prune))
    try:
        quick = presence.PresenceServer(sweep_seconds=5, tick_seconds=5)
        quick.flush_seconds = 5.0
        quick.kills_flush_seconds = 0.05
        quick._kills = [{"at": 1}]
        quick._flags = {(1, "field", "too_fast"): [1, "x", 1, 1]}
        task = asyncio.create_task(quick.flush_loop())
        await asyncio.sleep(0.3)
        task.cancel()
        flags_left = len(quick._flags)
    finally:
        presence.write_books = real
    check("a death the books judged is written within KILLS_FLUSH_SECONDS, the flags kept for the full flush",
          calls == [(1, 0, None)] and flags_left == 1 and presence.KILLS_FLUSH_SECONDS <= 0.25, (calls, flags_left))


async def positions_written():
    """WHERE EVERYONE STANDS (19 Oct; LAUNCH_ONE_WAY_DOORS.md, D3): a sample of
    each character that moved, beside the books and never in their write."""
    section("P-12 WHERE EVERYONE STANDS: A SAMPLE OF EACH CHARACTER THAT MOVED, WRITTEN BESIDE THE BOOKS")
    def samples():
        return [tuple(r) for r in sql("SELECT user_id, slot, area, x, y FROM position_samples"
                                      " WHERE user_id IN (9001, 9002, 9003) ORDER BY id")]
    hub = presence.PresenceServer(sweep_seconds=5, tick_seconds=5)
    hub.position_sample_seconds = 0.0
    walker = presence.Player(None, 9001, "hash-1", {}, time.time() + 60, slot=1)
    walker.area, walker.x, walker.y = "field", 120.5, 340.0
    nowhere = presence.Player(None, 9002, "hash-2", {}, time.time() + 60, slot=0)
    hub.players = {9001: walker, 9002: nowhere}
    await hub.flush_books()
    check("a character in an area is written down: who, which character, the area and where",
          samples() == [(9001, 1, "field", 120.5, 340.0)], samples())
    check("  and one in no area yet is not", all(r[0] != 9002 for r in samples()), samples())
    await hub.flush_books()
    check("standing still writes nothing more", len(samples()) == 1, samples())
    walker.x = 180.0
    await hub.flush_books()
    walker.area = "town"
    await hub.flush_books()
    check("a step writes a sample, and so does another area where it stood",
          samples()[1:] == [(9001, 1, "field", 180.0, 340.0), (9001, 1, "town", 180.0, 340.0)], samples())
    hub.position_sample_seconds = 3600.0
    walker.x = 999.0
    await hub.flush_books()
    check("  but only one a sample's length (POSITION_SAMPLE_SECONDS, %g s)" % presence.POSITION_SAMPLE_SECONDS,
          len(samples()) == 3 and 5.0 <= presence.POSITION_SAMPLE_SECONDS <= 60.0, samples())
    old = int(time.time()) - presence.POSITIONS_KEPT_SECONDS - 60
    con = sqlite3.connect(DB_PATH)
    con.execute("INSERT INTO position_samples (at, user_id, slot, area, x, y) VALUES (?, 9003, 0, 'field', 1, 1)",
                (old,))
    con.commit()
    con.close()
    hub._positions_pruned_at = 0.0
    await hub.flush_books()
    check("a sample older than POSITIONS_KEPT_SECONDS (two weeks) is pruned, the rest kept",
          all(r[0] != 9003 for r in samples()) and len(samples()) == 3
          and presence.POSITIONS_KEPT_SECONDS == 14 * 86400, samples())

    # A DATABASE FROM BEFORE THE TABLE: the books are written all the same.
    before = os.path.join(testdir.PATH, "before_positions.db")
    con = sqlite3.connect(before)
    con.execute("CREATE TABLE combat_kills (id INTEGER PRIMARY KEY AUTOINCREMENT, at INTEGER, area TEXT,"
                " enemy_id TEXT, origin TEXT, leader_id INTEGER, user_id INTEGER, slot INTEGER, verdict TEXT,"
                " damage INTEGER, refused INTEGER, hp_left INTEGER, max_hp INTEGER, seconds REAL)")
    con.execute("CREATE TABLE combat_flags (id INTEGER PRIMARY KEY AUTOINCREMENT, user_id INTEGER, area TEXT,"
                " kind TEXT, count INTEGER, detail TEXT, first_at INTEGER, last_at INTEGER)")
    con.commit()
    con.close()
    real_path = presence.DB_PATH
    presence.DB_PATH = before
    try:
        old_db = presence.PresenceServer(sweep_seconds=5, tick_seconds=5)
        old_db.position_sample_seconds = 0.0
        mover = presence.Player(None, 9001, "hash-1", {}, time.time() + 60, slot=1)
        mover.area, mover.x, mover.y = "field", 10.0, 10.0
        old_db.players = {9001: mover}
        old_db._kills = [{"at": int(time.time()), "area": "field", "enemy_id": "slime", "origin": "",
                          "leader_id": 0, "user_id": 9001, "slot": 1, "verdict": "agreed", "damage": 5,
                          "refused": 0, "hp_left": 0, "max_hp": 5, "seconds": 1.0}]
        await old_db.flush_books()
    finally:
        presence.DB_PATH = real_path
    con = sqlite3.connect(before)
    kills_there = con.execute("SELECT COUNT(*) FROM combat_kills").fetchone()[0]
    con.close()
    check("a database from before the table still gets the death the books judged, and says why it has no positions",
          kills_there == 1 and bool(presence._POSITIONS_TABLE_MISSING), (kills_there, presence._POSITIONS_TABLE_MISSING))


async def health_written():
    """HOW ITS MINUTES WENT (game 0.78.0): a presence_health row a minute -
    the minute's own counts, the biggest crowds, the machine's network out
    and memory - beside the books, pruned after two weeks."""
    section("P-13 HOW ITS MINUTES WENT: A HEALTH ROW A MINUTE, ITS OWN MINUTE'S COUNTS")
    real_net, real_mem = presence.NET_DEV_PATH, presence.MEMINFO_PATH
    net_file = os.path.join(testdir.PATH, "net_dev")
    mem_file = os.path.join(testdir.PATH, "meminfo")

    def net_dev(eth0, eth1=0, lo=999999):
        with open(net_file, "w", encoding="ascii") as handle:
            handle.write("Inter-|   Receive                                                |  Transmit\n"
                         " face |bytes    packets errs drop fifo frame compressed multicast|bytes    packets\n"
                         "    lo: 5000 10 0 0 0 0 0 0 %d 10 0 0 0 0 0 0\n"
                         "  eth0: 7000 20 0 0 0 0 0 0 %d 30 0 0 0 0 0 0\n"
                         "  eth1: 100 1 0 0 0 0 0 0 %d 1 0 0 0 0 0 0\n" % (lo, eth0, eth1))

    with open(mem_file, "w", encoding="ascii") as handle:
        handle.write("MemTotal:        1009000 kB\nMemFree:          100000 kB\nMemAvailable:     409600 kB\n")
    net_dev(10000, 500)
    presence.NET_DEV_PATH, presence.MEMINFO_PATH = net_file, mem_file
    try:
        check("the machine's network out: every interface's transmit bytes but loopback's",
              presence.net_out_bytes() == 10500, presence.net_out_bytes())
        check("  and memory available, in MB", presence.mem_free_mb() == 400, presence.mem_free_mb())
        check("  neither where there is nothing to read (Windows, a Mac)",
              presence.net_out_bytes(os.path.join(testdir.PATH, "nothing")) is None
              and presence.mem_free_mb(os.path.join(testdir.PATH, "nothing")) is None)

        hub = presence.PresenceServer(sweep_seconds=5, tick_seconds=5)
        sent_to = []
        real_broadcast = presence.broadcast
        presence.broadcast = lambda connections, text: sent_to.append((list(connections), text))

        class Quiet:
            async def send(self, text):
                sent_to.append((["one"], text))
        try:
            hub._out(["a", "b", "c"], "x" * 100)
            hub._out([], "never sent")
            await hub._send(presence.Player(Quiet(), 9100, "hash-9100", {}, time.time() + 60), {"t": "x"})
        finally:
            presence.broadcast = real_broadcast
        check("everything sent is counted: a frame for each socket a text goes to, and its bytes for each",
              (hub.frames_out, hub.bytes_out) == (3 + 1, 300 + len('{"t":"x"}'))
              and [len(c) for c, _t in sent_to] == [3, 1], (hub.frames_out, hub.bytes_out, sent_to))
        hub.frames_out = hub.bytes_out = 0
        check("the first take only marks where the counters stand: no minute behind it yet",
              hub.take_health(now=1000.0, now_mono=50.0) is None)
        people = {}
        for user_id, area in ((9101, "field"), (9102, "field"), (9103, "town"), (9104, "")):
            p = presence.Player(None, user_id, "hash-%d" % user_id, {}, time.time() + 60, slot=0)
            p.area = area
            people[user_id] = p
        hub.players = dict(people)
        hub.rooms = {"field": {people[9101], people[9102]}, "town": {people[9103]}}
        hub.ticks += 600
        hub.late_ticks += 2
        hub.frames_out += 30
        hub.bytes_out += 4500
        net_dev(250000, 500)
        row = hub.take_health(now=1060.0, now_mono=110.0)
        check("a minute's row: its length, who is connected and who is in an area, the areas and their crowds",
              row["at"] == 1060 and row["seconds"] == 60.0 and row["connections"] == 4 and row["players"] == 3
              and row["areas"] == 2 and json.loads(row["crowd"]) == [["field", 2], ["town", 1]], row)
        check("  the minute's ticks and late ticks, frames and bytes sent, and the machine's network out",
              (row["ticks"], row["late_ticks"], row["frames_out"], row["bytes_out"], row["net_out"])
              == (600, 2, 30, 4500, 240000), row)
        check("  this process's share of the core, the load and the memory",
              isinstance(row["cpu"], float) and row["cpu"] >= 0.0 and row["mem_free_mb"] == 400
              and (row["load1"] is None or isinstance(row["load1"], float)), row)
        check("  and every column the table has", set(row) == set(presence.HEALTH_COLUMNS), sorted(row))
        net_dev(90000, 500)
        row = hub.take_health(now=1120.0, now_mono=170.0)
        check("the next row is its own minute's: nothing sent, nothing counted - and a network counter that went "
              "back (a reboot) is no number rather than a wrong one",
              (row["ticks"], row["frames_out"], row["bytes_out"], row["net_out"]) == (0, 0, 0, None), row)
        hub.rooms = {"area%02d" % i: {presence.Player(None, 9200 + i * 10 + j, "h", {}, time.time() + 60)
                                       for j in range(i + 1)} for i in range(12)}
        row = hub.take_health(now=1180.0, now_mono=230.0)
        crowd = json.loads(row["crowd"])
        check("the HEALTH_AREAS (%d) biggest crowds are named, biggest first; every player counted"
              % presence.HEALTH_AREAS,
              len(crowd) == presence.HEALTH_AREAS == 8 and crowd[0] == ["area11", 12] and crowd[-1] == ["area04", 5]
              and row["players"] == sum(range(1, 13)) and row["areas"] == 12, (crowd, row["players"]))

        # WRITTEN, AND PRUNED.
        def health_rows():
            return [tuple(r) for r in sql("SELECT at, players, bytes_out FROM presence_health ORDER BY id")]
        before = len(health_rows())
        hub.rooms = {"field": {people[9101]}}
        hub.bytes_out += 777
        await hub.flush_health(now=time.time())
        rows = health_rows()
        check("a row is written to presence_health", len(rows) == before + 1 and rows[-1][1:] == (1, 777), rows[-1:])
        old = int(time.time()) - presence.HEALTH_KEPT_SECONDS - 60
        con = sqlite3.connect(DB_PATH)
        con.execute("INSERT INTO presence_health (at, seconds) VALUES (?, 60)", (old,))
        con.commit()
        con.close()
        hub._health_pruned_at = 0.0
        await hub.flush_health(now=time.time())
        check("a row older than HEALTH_KEPT_SECONDS (two weeks) is pruned, the rest kept",
              all(r[0] != old for r in health_rows()) and len(health_rows()) == before + 2
              and presence.HEALTH_KEPT_SECONDS == 14 * 86400 and presence.HEALTH_SECONDS == 60.0, health_rows())

        # A DATABASE FROM BEFORE THE TABLE: said once, nothing raised.
        before_db = os.path.join(testdir.PATH, "before_health.db")
        sqlite3.connect(before_db).close()
        real_path = presence.DB_PATH
        presence.DB_PATH = before_db
        try:
            await hub.flush_health(now=time.time())
            await hub.flush_health(now=time.time())
        finally:
            presence.DB_PATH = real_path
        check("a database from before the table: the server's health says why once, and nothing else stops",
              len(presence._HEALTH_TABLE_MISSING) == 1, presence._HEALTH_TABLE_MISSING)

        clocks = presence.PresenceServer(sweep_seconds=5, tick_seconds=5)
        clocks.start_clocks()
        names = [task.get_coro().__name__ for task in clocks._tasks]
        clocks.stop_clocks()
        check("its own clock, books or no books", "health_loop" in names, names)
    finally:
        presence.NET_DEV_PATH, presence.MEMINFO_PATH = real_net, real_mem


async def data_guard():
    """THE DATA GUARD (game 0.79.0): the month held under the droplet's plan by
    this process itself - half the steps, then a crowd cap, then everyone
    alone - and the month taken up again after a restart."""
    section("P-14 THE DATA GUARD: THE MONTH HELD UNDER THE PLAN, WHOEVER LOGS IN")
    check("the allowance from ELUSION_TRANSFER_GIB: 1,000 GiB unless set, 'off' or 0 no guard, junk the default",
          presence._transfer_gib(None) == 1000.0 and presence._transfer_gib("2000") == 2000.0
          and presence._transfer_gib("off") == 0.0 and presence._transfer_gib("0") == 0.0
          and presence._transfer_gib("lots") == 1000.0 and presence.TRANSFER_GIB == 1000.0)
    check("  read the same as the API reads it for the Health tab (serverhealth's transfer_gib())",
          all(presence._transfer_gib(x) == app_module.serverhealth_package.services.transfer_gib(x)
              for x in (None, "", "1000", "2000", "off", "OFF", "0", "no", "false", "lots", "-5", "0.5")))
    sent = []
    real_broadcast = presence.broadcast
    presence.broadcast = lambda connections, text: sent.append((list(connections), json.loads(text)))

    class Game:
        def __init__(self, uid):
            self.uid = uid

        async def send(self, text):
            sent.append(([self], json.loads(text)))

    def player(uid):
        p = presence.Player(Game(uid), uid, "hash-%d" % uid, {"name": "p%d" % uid}, time.time() + 60, slot=0)
        p.version = presence.SHARED_VERSION
        return p

    def heard(game, kind):
        return [m for conns, m in sent if game in conns and m.get("t") == kind]

    try:
        # ---- THE HALF RATE ------------------------------------------------------
        hub = presence.PresenceServer(sweep_seconds=5, tick_seconds=5)
        walker = player(9301)
        walker.anim, walker.fx, walker.pet = "walkdown", [], ""
        kept_full = [hub.keeps_step(walker) for _ in range(4)]
        hub.guard = 1
        kept_half = [hub.keeps_step(walker) for _ in range(6)]
        walker.anim = "idledown"
        stop_kept = hub.keeps_step(walker)
        walker.anim = "walkdown"
        start_kept = hub.keeps_step(walker)
        check("full: every step passed on; half: every other one", all(kept_full)
              and kept_half.count(True) == 3 and kept_half.count(False) == 3, (kept_full, kept_half))
        check("  but never the step that changes what the body does - a stop, setting off again",
              stop_kept and start_kept)

        # ---- THE CROWD CAP AND THE ROOMS ------------------------------------------
        hub = presence.PresenceServer(sweep_seconds=5, tick_seconds=5)
        games = [player(9310 + i) for i in range(3)]
        for p in games:
            hub.players[p.user_id] = p
            await hub._enter_room(p, "field")
            await asyncio.sleep(0.001)
        check("no cap below the crowd level: one room, the area itself",
              hub.crowd_cap is None and set(hub.rooms) == {"field"} and len(hub.rooms["field"]) == 3
              and all(p.place == "field" for p in games))
        hub.guard = 2
        check("crowd: GUARD_CROWD (%d) to a room, the next in a second room of the area" % presence.GUARD_CROWD,
              hub.crowd_cap == presence.GUARD_CROWD == 16 and hub._seat("field") == "field"
              and hub._seat("field", {"field": 16}) == "field#2" and hub._seat("field", {"field": 16, "field#2": 16})
              == "field#3")
        sent.clear()
        hub.guard = 3
        moved = await hub.reseat()
        first, second, third = sorted(games, key=lambda p: p.joined_at if p is games[0] else p.user_id)
        check("alone: everyone seated in a room of their own - the earliest stays, the rest move",
              moved == 2 and games[0].area == "field" and sorted(p.area for p in games) == ["field", "field#2", "field#3"]
              and all(len(hub.rooms[r]) == 1 for r in hub.rooms), sorted(hub.rooms))
        movers = [p for p in games if p.area != "field"]
        check("  a game moved is told who left its screen - its scene is not changing - and still knows its area",
              all(any(set(m["ids"]) >= {games[0].user_id} for m in heard(p.ws, "leave")) for p in movers)
              and all(p.place == "field" and p.where == "field" for p in movers), [heard(p.ws, "leave") for p in movers])
        check("  and runs its own monsters now: told it leads, in its area's name, with nobody to send to",
              all(any(m["id"] == p.user_id and m["a"] == "field" and m["n"] == 0 for m in heard(p.ws, "lead"))
                  for p in movers), [heard(p.ws, "lead") for p in movers])
        sent.clear()
        hub._tick_attacks = {}
        for p in games:
            p.steps = [p.move()]
            p.dirty = True
        hub.tick()
        check("a room of one is sent no moves: a game passes over its own, so alone sends next to nothing",
              not [m for _c, m in sent if m.get("t") == "moves"] and not any(p.steps or p.dirty for p in games))
        sent.clear()
        hub.guard = 0
        moved = await hub.reseat()
        check("looser again: the second rooms come back together, and each sees the others join",
              moved == 2 and set(hub.rooms) == {"field"} and len(hub.rooms["field"]) == 3
              and all(heard(p.ws, "join") for p in games), sorted(hub.rooms))
        if presence.BOOKS and gamedata_areas():
            area = sorted(gamedata_areas())[0]
            book = hub._book(area + "#2")
            check("a second room's books are its own, on the area's map, written down under the area's name",
                  book is not None and book is not hub._book(area) and book.area == area)
        else:
            check("a second room's books (books off here: nothing to keep)", hub._book("field#2") is None)

        # ---- THE MONTH, AND THE LEVELS ---------------------------------------------
        hub = presence.PresenceServer(sweep_seconds=5, tick_seconds=5)
        start, end = presence.month_bounds(time.time())
        mid = start + (end - start) // 2
        gib = presence.GIB
        affordable_whole = 1000 * gib * presence.GUARD_SHARE / (end - start)
        clock = [10000.0]

        def minute(rate, at=None):
            clock[0] += 60.0
            return hub.guard_minute(60.0, int(rate * 60), mid if at is None else at, clock[0])

        row = minute(1000.0, at=start + 60)
        check("counting from the month's start: what is left of 95% of 1,000 GiB, over what is left of the month",
              row["month_used"] == 60000 and row["month_from"] == start and row["guard"] == 0
              and abs(row["affordable"] - (1000 * gib * 0.95 - 60000) / (end - start - 60)) < 1.0, row)
        hub = presence.PresenceServer(sweep_seconds=5, tick_seconds=5)
        row = minute(1000.0)
        check("counting from the middle of the month: the half before taken as used at the allowance's pace",
              row["month_from"] == mid - 60 and abs(row["affordable"] - affordable_whole) / affordable_whole < 0.01, row)
        levels = []
        for _ in range(16):
            levels.append(minute(affordable_whole * 3)["guard"])
        check("sending three times what is affordable: one level tighter, then one more each five minutes - "
              "half, crowd, alone",
              levels[0] == 1 and levels[4] == 1 and levels[5] == 2 and levels[10] == 3 and levels[-1] == 3, levels)
        levels = []
        for _ in range(100):
            levels.append(minute(affordable_whole * 0.1)["guard"])
        check("  sending a tenth of it: one level looser each half hour, back to full",
              levels[0] == 3 and 2 in levels and 1 in levels and levels[-1] == 0
              and levels.index(2) >= 20 and levels.index(1) - levels.index(2) >= 29
              and levels.index(0) - levels.index(1) >= 29, levels[::10])
        hub.month_used = int(1000 * gib)
        row = minute(1.0)
        check("the month's allowance spent: alone at once, whatever the clocks", row["guard"] == 3
              and row["affordable"] < 0, row)
        row = hub.guard_minute(60.0, 600, end + 60, clock[0] + 60)
        check("a new month: counted from nothing again", row["month_used"] == 600 and row["month_from"] == end, row)
        hub.transfer_gib = 0.0
        hub.guard = 2
        row = minute(1e9)
        check("ELUSION_TRANSFER_GIB off: no guard - full, nothing affordable worked out",
              row["guard"] == 0 and row["affordable"] is None, row)

        # ---- A RESTART TAKES THE MONTH UP AGAIN -------------------------------------
        now = time.time()
        start, _end = presence.month_bounds(now)
        con = sqlite3.connect(DB_PATH)
        con.execute("INSERT INTO presence_health (at, seconds, guard, month_used, month_from) VALUES (?, 60, 2, ?, ?)",
                    (int(now) + 5, 123456789, start + 3600))
        con.commit()
        con.close()
        again = presence.PresenceServer(sweep_seconds=5, tick_seconds=5)
        await again.take_up_month(now)
        check("after a restart: the month's bytes, when counting began and the level, from the newest row",
              (again.month_used, again.month_from, again.guard) == (123456789, start + 3600, 2),
              (again.month_used, again.month_from, again.guard))
        row = again.guard_minute(60.0, 1000, now, time.monotonic())
        check("  and the next minute adds to it rather than starting the month again",
              row["month_used"] == 123457789 and row["month_from"] == start + 3600, row)
        # Gone again: the live server below takes the month up when it starts.
        con = sqlite3.connect(DB_PATH)
        con.execute("DELETE FROM presence_health WHERE month_used = 123456789")
        con.commit()
        con.close()
    finally:
        presence.broadcast = real_broadcast


def damage_meter():
    """P-15: who may open the meter, what it hears, and that only they do."""
    section("P-15 THE DAMAGE METER: EVERY HIT THE BOOKS COUNT, ONCE A SECOND, TO AN OWNER WHO ASKED")
    sent = []
    real_broadcast = presence.broadcast
    presence.broadcast = lambda connections, text: sent.append((list(connections), json.loads(text)))
    real_most = presence.METER_MOST_HITS

    class Game:
        def __init__(self, uid):
            self.uid = uid

    hub = presence.PresenceServer(sweep_seconds=5, tick_seconds=5)

    def player(uid, role, area="bigfield"):
        p = presence.Player(Game(uid), uid, "hash-%d" % uid, {"name": "m%d" % uid, "cls": "mage", "lvl": 7,
                                                             "role": role}, time.time() + 60, slot=0)
        p.area = area
        if p.fighter is not None:
            p.fighter.bounds = {"dps": 123.4, "max_hit": 50}
        hub.players[uid] = p
        return p

    def reports(p):
        return [m for conns, m in sent if p.ws in conns and m.get("t") == "dm"]

    try:
        owner, co, plain = player(9501, "owner"), player(9502, "coowner"), player(9503, "player")
        other = player(9504, "owner", area="field")
        hub.meter_switch(plain, {"t": "dm", "on": True})
        hub.meter_switch(owner, {"t": "dm", "on": "yes"})
        check("a player who is not owner or co-owner cannot open it; 'on' must be true or false",
              not plain.meter and not owner.meter and not hub._metered)
        hub.dealt("bigfield", 9503, 10, 10, False)
        check("  and with nobody metering, no hit is even kept", hub._dealt == {}, hub._dealt)
        hub.meter_switch(owner, {"t": "dm", "on": True})
        hub.meter_switch(other, {"t": "dm", "on": True})
        check("an owner opens it: its room is metered", owner.meter and hub._metered == {"bigfield", "field"},
              hub._metered)
        hub.dealt("bigfield", 9503, 40, 40, False)
        hub.dealt("bigfield", 9502, 50, 900, True)
        hub.dealt("field", 9504, 3, 3, False)
        hub.meter_report()
        mine = reports(owner)
        check("the report: its room's hits, booked and claimed, boss marked", len(mine) == 1
              and mine[0]["h"] == [[9503, 40, 40, 0], [9502, 50, 900, 1]] and mine[0]["a"] == "bigfield"
              and mine[0]["over"] == 0, mine)
        who = mine[0]["who"] if mine else {}
        check("  and who dealt them: name, class, level, and the bounds the books hold them to",
              who.get("9503") == ["m9503", "mage", 7, 123, 50] and set(who) == {"9503", "9502"}, who)
        check("  only to those metering, each its own room: the plain player and the co-owner hear nothing",
              not reports(plain) and not reports(co)
              and [m["h"] for m in reports(other)] == [[[9504, 3, 3, 0]]], reports(other))
        sent.clear()
        hub.meter_report()
        check("  a quiet second still reports (empty), so an open meter knows it is live",
              [m["h"] for m in reports(owner)] == [[]], reports(owner))
        presence.METER_MOST_HITS = 3
        for n in range(5):
            hub.dealt("bigfield", 9503, 1, 1, False)
        sent.clear()
        hub.meter_report()
        got = reports(owner)
        check("  past METER_MOST_HITS in a second: kept to it, the rest counted",
              len(got) == 1 and len(got[0]["h"]) == 3 and got[0]["over"] == 2, got)
        presence.METER_MOST_HITS = real_most
        owner.area = "bigfield#2"
        hub.meter_report()
        hub.dealt("bigfield", 9503, 9, 9, False)
        hub.dealt("bigfield#2", 9502, 8, 8, False)
        sent.clear()
        hub.meter_report()
        check("  it follows its owner into a second room (THE DATA GUARD), named by its area",
              [(m["a"], m["h"]) for m in reports(owner)] == [("bigfield", [[9502, 8, 8, 0]])], reports(owner))
        hub.meter_switch(owner, {"t": "dm", "on": False})
        hub.meter_switch(other, {"t": "dm", "on": False})
        sent.clear()
        hub.meter_report()
        check("shut: nothing sent, nothing metered", not sent and not hub._metered, sent)
        hub.meter_switch(owner, {"t": "dm", "on": True})
        sent.clear()
        hub.ticks = 0
        for _ in range(presence.METER_TICKS * 2):
            hub.tick()
        check("on the tick: one report every METER_TICKS ticks", len(reports(owner)) == 2, len(reports(owner)))
        if presence.BOOKS and "bigfield" in gamedata_areas():
            book = hub._book("bigfield#2")
            book.on_hit(9503, 6, 6, False)
            check("  a book the server makes has the meter's ear (AreaBook.on_hit)",
                  hub._dealt.get("bigfield#2") == [[9503, 6, 6, 0]], hub._dealt)

            class Beast:
                def __init__(self, mid, enemy_id, max_hp):
                    self.id, self.enemy_id, self.max_hp = mid, enemy_id, max_hp

            boss_id = next((k for k, v in presence.gamedata.ENEMIES.items() if v.get("slots_are_gear")), "boss")
            beast = Beast(77, boss_id, 123456)
            book.on_hit(9502, 40, 40, True, beast)
            book.on_hit(9502, 2, 2, False, Beast(78, "slime", 90))
            book.on_kill(beast, True)
            sent.clear()
            hub.meter_report()
            got = reports(owner)
            name = str(presence.gamedata.ENEMIES.get(boss_id, {}).get("display_name", "") or boss_id)
            check("THE FIGHT LOG (0.82.0): each hit says which monster, and the report names them and its deaths",
                  len(got) == 1 and got[0]["h"][-2:] == [[9502, 40, 40, 1, 77, -1], [9502, 2, 2, 0, 78, -1]]
                  and got[0]["m"].get("77") == [boss_id, name, 123456] and "78" in got[0]["m"]
                  and got[0]["k"] == [[77, 1]], got)
            sent.clear()
            hub.meter_report()
            check("  each report its own: the next names nothing it has not seen",
                  [(m["m"], m["k"]) for m in reports(owner)] == [({}, [])], reports(owner))
            book.on_hit(9502, 5, 5, False, Beast(79, "slime", 90), 3)
            book.on_hit(9502, 5, 5, False, Beast(79, "slime", 90), "fire")
            book.on_rescale(beast, 100, 250)
            hub.metered_event("bigfield#2", "joined", 9503, "m9503")
            hub.metered_event("bigfield#2", "danced", 9503, "m9503")
            plain.area = "bigfield#2"
            hub.rooms["bigfield#2"] = {plain}
            hub._leave_room(plain)
            sent.clear()
            hub.meter_report()
            got = reports(owner)
            check("  each hit's element (-1 when it is not one), and what changed the fight: a boss grown, "
                  "a player in and out - nothing else",
                  len(got) == 1 and [h[5] for h in got[0]["h"]] == [3, -1]
                  and got[0]["e"] == [["grew", 77, [100, 250]], ["joined", 9503, "m9503"], ["left", 9503, "m9503"]],
                  got)
            owner.meter = False
            hub.meter_report()
            book.on_kill(beast, True)
            hub.metered_event("bigfield#2", "fell", 9503, "m9503")
            check("  and a death or an event in a room nobody meters is not even kept",
                  hub._killed == {} and hub._events == {}, (hub._killed, hub._events))
    finally:
        presence.METER_MOST_HITS = real_most
        presence.broadcast = real_broadcast


def gamedata_areas():
    return getattr(getattr(presence, "gamedata", None), "AREAS", None) or {}


def counted_live(server):
    """P-13, against the whole run: every frame the server sent, counted."""
    section("P-13 EVERY FRAME THE RUN SENT WAS COUNTED")
    check("frames and bytes sent, through _out() and _send() - the run's welcomes, joins and moves",
          server.frames_out > 50 and server.bytes_out > 20 * server.frames_out, (server.frames_out, server.bytes_out))
    source = open(presence.__file__, encoding="utf-8").read()
    check("  and nothing goes out past them: broadcast() is called in _out() alone, ws.send() in _send() and"
          " the ticket's refusal",
          source.count("broadcast(connections, text)") == 1 and source.count(" broadcast(") == 1
          and source.count(".send(") == 2, (source.count(" broadcast("), source.count(".send(")))


def ridden(messages):
    """[[maker, attacks], ...] from every moves frame in these messages."""
    return [pair for m in of(messages, "moves") for pair in m.get("x", [])]


async def attacks_ride_the_tick(port, server):
    """P-9b ATTACKS RIDE THE TICK (game 0.76.0): see presence.py. h and i are
    games from before (no "xt") in "town", j one in "elusion"."""
    section("P-9b ATTACKS RIDE THE TICK: ONE FRAME A TICK FOR A GAME THAT SAYS IT CAN, HOWEVER HARD THEY FIGHT")
    good = ["slash", 92000, 500.0, 500.0, 520.0, 500.0, 0, 0]
    h, _ = await enter(port, account("presrh", "mage"), "town", x=500.0, y=500.0)
    i, _ = await enter(port, account("presri", "tank"), "town", x=520.0, y=500.0)
    j, _ = await enter(port, account("presrj"), "elusion", x=10.0, y=10.0)
    LEE = account("presl")
    MAY = account("presm", "mage")
    lee, welcome = await enter(port, LEE, "town", x=530.0, y=500.0, xt=1)
    check("the welcome says attacks can ride the tick (\"x\" %d)" % presence.RELAY_VERSION,
          welcome.get("x") == presence.RELAY_VERSION >= 2, welcome)
    await collect(h), await collect(i), await collect(j), await collect(lee)

    await h.send(json.dumps({"t": "x", "e": [good]}))
    got_lee, got_i, got_j = await collect(lee), await collect(i), await collect(j)
    check("a game that said \"xt\" hears an attack inside the moves, who made it named",
          ridden(got_lee) == [[uid("presrh"), [good]]] and not of(got_lee, "x"), got_lee)
    check("  even from somebody standing still: the frame's steps may be none",
          any(m.get("x") and not [e for e in m["p"] if e[0] == uid("presrh")] for m in of(got_lee, "moves")),
          of(got_lee, "moves"))
    check("  a game from before still hears it on its own, as it came",
          [m["e"] for m in of(got_i, "x")] == [[good]] and not ridden(got_i), got_i)
    check("  and another area hears neither", not of(got_j, "x") and not ridden(got_j), got_j)

    for n in range(3):
        await h.send(json.dumps({"t": "x", "e": [["slash", 93000 + n] + good[2:]]}))
    got_lee, got_i = await collect(lee), await collect(i)
    frames = [m for m in of(got_lee, "moves") if m.get("x")]
    check("three attacks inside one tick are one frame (or two, across a tick), in the order made",
          1 <= len(frames) <= 2 and [pair[1][0][1] for pair in ridden(got_lee)] == [93000, 93001, 93002], frames)
    check("  where a game from before had a frame for each", len(of(got_i, "x")) == 3, got_i)

    await lee.send(json.dumps({"t": "x", "e": [good]}))
    got_lee, got_h = await collect(lee), await collect(h)
    check("a rider's own attack, with nobody else riding, is not sent back to it at all",
          not ridden(got_lee) and not of(got_lee, "x"), got_lee)
    check("  and the games from before hear it as before", [m["id"] for m in of(got_h, "x")] == [uid("presl")], got_h)
    may, _ = await enter(port, MAY, "town", x=540.0, y=510.0, xt=1)
    await collect(lee), await collect(may), await collect(h), await collect(i)
    await lee.send(json.dumps({"t": "x", "e": [good]}))
    got_lee, got_may = await collect(lee), await collect(may)
    check("with another rider there, it hears it in the tick",
          ridden(got_may) == [[uid("presl"), [good]]], got_may)
    # ONLY WHAT IS NEAR (0.89.0): a frame holding nothing but a game's own
    # steps and attacks is not sent at all - it passed over every one of them.
    check("  and the maker is sent no frame of nothing but its own (it would pass over all of it)",
          not ridden(got_lee), got_lee)

    odd, _ = await enter(port, account("presn"), "town", x=545.0, y=505.0, xt=True)
    await collect(odd), await collect(h)
    await h.send(json.dumps({"t": "x", "e": [good]}))
    got_odd = await collect(odd)
    check("\"xt\": true is not the number it asks for - that game hears attacks as before",
          len(of(got_odd, "x")) == 1 and not ridden(got_odd), got_odd)
    await odd.close()

    server._tick_attacks["nowhere"] = [[uid("presrh"), [good]]]
    server.tick()
    check("attacks waiting for an area nobody is in any more go with it", "nowhere" not in server._tick_attacks,
          server._tick_attacks)
    await lee.close()
    await may.close()
    for ws in (h, i, j):
        await ws.close()

    # ---- ON THE BEAT ----
    beat = presence.PresenceServer(tick_seconds=0.05)
    stamps = []

    def slow_tick():
        stamps.append(time.monotonic())
        time.sleep(0.02)
    beat.tick = slow_tick
    task = asyncio.create_task(beat.tick_loop())
    await asyncio.sleep(1.0)
    task.cancel()
    check("a tick that takes time does not slow the beat: ~20 a second at a twentieth (it was 14)",
          len(stamps) >= 18, len(stamps))
    stamps.clear()

    def stall_once():
        stamps.append(time.monotonic())
        time.sleep(0.25 if len(stamps) == 1 else 0.0)
    beat.tick = stall_once
    task = asyncio.create_task(beat.tick_loop())
    await asyncio.sleep(0.6)
    task.cancel()
    gaps = [b - a for a, b in zip(stamps, stamps[1:])]
    check("  a stall is not made up for in a burst: the beat starts again from it",
          len(gaps) >= 4 and min(gaps[:4]) >= 0.035 and beat.late_ticks >= 1,
          ([round(g, 3) for g in gaps[:6]], beat.late_ticks))

    # ---- A BROWSER'S SOCKET IS COMPRESSED, at level 1 ----
    async def echo(ws):
        async for raw in ws:
            await ws.send(raw)
    async with serve(echo, "127.0.0.1", 0, extensions=[presence.DEFLATE]) as squeezing:
        squeeze_port = list(squeezing.sockets)[0].getsockname()[1]
        async with connect("ws://127.0.0.1:%d" % squeeze_port, compression="deflate") as browser:
            frame = json.dumps({"t": "moves", "p": [[n, 100.0 + n, 200.0, "walkdown", [], "", 1000 + n, 0, 100]
                                                     for n in range(64)]})
            await browser.send(frame)
            echoed = await asyncio.wait_for(browser.recv(), 2)
            agreed = [type(e).__name__ for e in browser.protocol.extensions]
    check("a browser's socket is still compressed - the two agree on it, and a frame comes back whole",
          agreed == ["PerMessageDeflate"] and echoed == frame, agreed)
    check("  squeezed at level %d, not zlib's default (269 us a 7 KB frame at 6, 78 at 1)" % presence.DEFLATE_LEVEL,
          presence.DEFLATE_LEVEL == 1 and presence.DEFLATE.compress_settings.get("level") == 1
          and "extensions=[DEFLATE]" in open(presence.__file__, encoding="utf-8").read())


async def damage_taken():
    """P-16: the enemy meter's first phase - damage TAKEN, from running totals."""
    section("P-16 THE ENEMY METER: WHAT EACH PLAYER TOOK, HEALED AND REGENERATED, ONCE A SECOND")
    sent = []
    real_broadcast = presence.broadcast
    presence.broadcast = lambda connections, text: sent.append((list(connections), json.loads(text)))

    class Game:
        def __init__(self, uid):
            self.uid = uid

    hub = presence.PresenceServer(sweep_seconds=5, tick_seconds=5)

    def player(uid, role):
        p = presence.Player(Game(uid), uid, "hash-%d" % uid, {"name": "t%d" % uid, "cls": "tank", "lvl": 9,
                                                             "role": role}, time.time() + 60, slot=0)
        p.area = "bigfield"
        hub.players[uid] = p
        hub.rooms.setdefault("bigfield", set()).add(p)
        return p

    def st(x=10.0, **more):
        return dict(json.loads(state(area="bigfield", x=x, y=20.0)), **more)

    async def apply(p, msg):
        return await hub.apply_state(p, msg)

    def report(p):
        sent.clear()
        hub.meter_report()
        got = [m for conns, m in sent if p.ws in conns and m.get("t") == "dm"]
        return got[0] if got else {}

    try:
        clean = presence.clean_state(st(dt=5, dh="x", dr=-1, dx=3, hpa=500, hpm=400,
                                        dte={"6": 5, "99": 1, "2": "a"}), [])
        check("a bad meter field is dropped and the state kept: health over its most, a total not whole",
              clean is not None and clean.get("dt") == 5 and "dh" not in clean and "dr" not in clean
              and "hpa" not in clean and clean.get("dx") == 3 and clean.get("dte") == {6: 5}, clean)
        check("  and a game from before sends none: the state is what it was",
              not set(presence.clean_state(st(), [])) & {"dt", "dh", "dr", "dx", "dte", "hpa", "hpm"})
        owner, tank = player(9601, "owner"), player(9602, "player")
        await apply(tank, st(dt=1000, dh=50, dr=7, hpa=300, hpm=400, dte={"6": 1000}))
        hub.meter_switch(owner, {"t": "dm", "on": True})
        got = report(owner)
        check("the first state is a baseline: everything before it counts nothing",
              got.get("tk", {}).get("9602") == [0, 0, 0, 0, 300, 400, {}, {}], got.get("tk"))
        await apply(tank, st(dt=1040, dh=50, dr=7, dx=30, hpa=260, hpm=400, dte={"6": 1030, "0": 10}))
        await apply(tank, st(dt=1040, dh=70, dr=9, hpa=282, hpm=400))
        got = report(owner)
        check("then each second: taken, healed, regen, biggest hit, lowest and most health, by element "
              "(and by source, 0.85.0)",
              got.get("tk", {}).get("9602") == [40, 20, 2, 30, 260, 400, {"0": 10, "6": 30}, {}], got.get("tk"))
        check("  and whoever took it is named, like a dealer",
              (got.get("who", {}).get("9602") or [""])[0] == "t9602", got.get("who"))
        got = report(owner)
        check("  a quiet second: nothing taken, still their health",
              got.get("tk", {}).get("9602") == [0, 0, 0, 0, 282, 400, {}, {}], got.get("tk"))
        await apply(tank, st(dt=12, dh=0, dr=0, hpa=388, hpm=400, dte={"6": 12}))
        await apply(tank, st(dt=20, dh=0, dr=0, dx=8, hpa=380, hpm=400, dte={"6": 20}))
        got = report(owner)
        check("a total that goes DOWN (a new character) is a new baseline, never a negative",
              got.get("tk", {}).get("9602") == [8, 0, 0, 8, 380, 400, {"6": 8}, {}], got.get("tk"))
        await apply(tank, st(dt=999999, dh=0, dr=0, dx=999999, hpa=0, hpm=400))
        got = report(owner)
        check("  and no state adds more than METER_TAKEN_MARGIN times the most health",
              got.get("tk", {}).get("9602", [0])[0] == 400 * presence.METER_TAKEN_MARGIN
              and got["tk"]["9602"][3] == 400 * presence.METER_TAKEN_MARGIN, got.get("tk"))
        watcher = player(9603, "player")
        await apply(watcher, st(x=50.0))
        tank.dirty, tank.steps = False, []
        await apply(tank, st(dt=1000010, dh=0, dr=3, hpa=3, hpm=400))
        check("a state that only moved a total is not passed on to the others",
              not tank.dirty and not tank.steps, (tank.dirty, tank.steps))
        await apply(tank, st(x=11.0, dt=1000010, dh=0, dr=3, hpa=3, hpm=400))
        check("  one that moved them is, and carries no meter field",
              tank.dirty and len(tank.steps) == 1 and len(tank.steps[0]) == len(tank.move())
              and not set(map(str, tank.entry())) & {"dt", "hpa"}, tank.steps)
        hub.meter_switch(owner, {"t": "dm", "on": False})
        hub.meter_report()
        await apply(tank, st(x=11.0, dt=1000050, dh=0, dr=3, hpa=3, hpm=400))
        check("shut: nothing kept", tank.took is None, tank.took)
    finally:
        presence.broadcast = real_broadcast


async def what_hit_me():
    """P-17: the enemy meter's phase 2 - which monster and which attack."""
    section("P-17 WHAT HIT ME: EACH SECOND'S DAMAGE TAKEN BY MONSTER AND ATTACK")
    sent = []
    real_broadcast = presence.broadcast
    presence.broadcast = lambda connections, text: sent.append((list(connections), json.loads(text)))

    class Game:
        def __init__(self, uid):
            self.uid = uid

    hub = presence.PresenceServer(sweep_seconds=5, tick_seconds=5)

    def player(uid, role):
        p = presence.Player(Game(uid), uid, "hash-%d" % uid, {"name": "w%d" % uid, "cls": "tank", "lvl": 9,
                                                             "role": role}, time.time() + 60, slot=0)
        p.area = "bigfield"
        hub.players[uid] = p
        hub.rooms.setdefault("bigfield", set()).add(p)
        return p

    def st(**more):
        return dict(json.loads(state(area="bigfield", x=10.0, y=20.0)), **more)

    def report(p):
        sent.clear()
        hub.meter_report()
        got = [m for conns, m in sent if p.ws in conns and m.get("t") == "dm"]
        return got[0] if got else {}

    try:
        clean = presence.clean_state(st(dt=5, dh=0, dr=0, dts={"icesprite:frost": [2, 30], "Bad Key": [1, 1],
                                                                 "a:b": [1], "x:y": ["1", 2]}), [])
        check("a source is '<monster>:<attack>', lower case, with [hits, damage]; a bad one is dropped",
              clean is not None and clean.get("dts") == {"icesprite:frost": (2, 30)}, clean)
        many = {"m%d:a" % n: [1, 1] for n in range(presence.METER_SOURCES_MOST + 1)}
        check("  too many names, and none are read", "dts" not in presence.clean_state(st(dts=many), []))
        owner, tank = player(9701, "owner"), player(9702, "player")
        hub.meter_switch(owner, {"t": "dm", "on": True})
        await hub.apply_state(tank, st(dt=0, dh=0, dr=0, hpa=400, hpm=400))
        report(owner)
        await hub.apply_state(tank, st(dt=40, dh=0, dr=0, dx=30, hpa=360, hpm=400,
                                       dts={"icesprite:frost": [2, 30], "lightbushsniper:arrow": [1, 10]}))
        got = report(owner)
        row = got.get("tk", {}).get("9702", [])
        check("the first hits after an empty start count: frost 2 for 30, an arrow 1 for 10",
              len(row) == 8 and row[7] == {"icesprite:frost": [2, 30], "lightbushsniper:arrow": [1, 10]}, row)
        names = got.get("sn", {})
        check("  and the report names the monsters it can (the catalogue's display names)",
              all(isinstance(v, str) and v for v in names.values()), names)
        await hub.apply_state(tank, st(dt=55, dh=0, dr=0, hpa=345, hpm=400,
                                       dts={"icesprite:frost": [3, 45], "lightbushsniper:arrow": [1, 10]}))
        got = report(owner)
        check("then each second only what it added", got["tk"]["9702"][7] == {"icesprite:frost": [1, 15]},
              got["tk"]["9702"])
        await hub.apply_state(tank, st(dt=60, dh=0, dr=0, hpa=340, hpm=400, dts={"icesprite:frost": [1, 5]}))
        got = report(owner)
        check("  a source that goes down is a new baseline, counting nothing",
              got["tk"]["9702"][7] == {}, got["tk"]["9702"])
        await hub.apply_state(tank, st(dt=70, dh=0, dr=0, hpa=330, hpm=400, dts={"icesprite:frost": [999, 10**9]}))
        got = report(owner)
        check("  and no state adds more than METER_HITS_MOST hits or the margin of damage",
              got["tk"]["9702"][7] == {"icesprite:frost": [presence.METER_HITS_MOST,
                                                           400 * presence.METER_TAKEN_MARGIN]}, got["tk"]["9702"])
    finally:
        presence.broadcast = real_broadcast


async def only_what_is_near():
    """P-20: ONLY WHAT IS NEAR (game 0.89.0) - a game is sent the steps and
    attacks of the players near it, drawn on "join" and taken off on "leave"."""
    section("P-20 ONLY WHAT IS NEAR: A GAME IS SENT THE PLAYERS NEAR IT, AND EVERYONE IT MUST SEE")
    NX, NY, FX = presence.NEAR_X, presence.NEAR_Y, presence.FAR_X
    check("near is half a screen and more at the widest zoom, and far is further (no blinking at the edge)",
          NX >= 320 and NY >= 180 and presence.FAR_X > NX and presence.FAR_Y > NY, (NX, NY))
    A, B, C, D, E, M = (account("neara"), account("nearb", "mage"), account("nearc", "tank"),
                        account("neard"), account("neare", "healer"), account("nearm"))
    sql("UPDATE users SET role = 'mod' WHERE username = 'nearm'")
    server = presence.PresenceServer(sweep_seconds=60, tick_seconds=0.05)
    server.view_ticks = 1
    server.start_clocks()
    async with serve(server.handler, "127.0.0.1", 0, max_size=presence.MAX_SOCKET_BYTES) as ws_server:
        port = list(ws_server.sockets)[0].getsockname()[1]
        try:
            a, _ = await enter(port, A, "field", x=100.0, y=200.0)
            await collect(a)
            b, _ = await enter(port, B, "field", x=100.0 + NX + 900, y=200.0)
            got_a, got_b = await collect(a), await collect(b)
            check("two players far apart in one area are not drawn on each other's screens",
                  uid("nearb") not in joined(got_a) and uid("neara") not in joined(got_b), (got_a, got_b))
            await b.send(state("field", x=100.0 + NX + 900, y=260.0, m="walkdown"))
            await a.send(json.dumps({"t": "x", "e": [["slash", 5000, 100.0, 200.0, 140.0, 200.0, 0, 0]]}))
            got_a, got_b = await collect(a), await collect(b)
            check("  nor sent each other's steps", uid("nearb") not in moved(got_a), got_a)
            check("  nor each other's attacks", not of(got_b, "x") and not ridden(got_b), got_b)
            check("  and a game that sees nobody is sent no frame of its own steps",
                  not of(got_b, "moves"), got_b)

            await b.send(state("field", x=100.0 + NX - 20, y=260.0, m="walkleft"))
            got_a, got_b = await collect(a), await collect(b)
            check("walking near, each is drawn on the other's screen, with where it stands",
                  uid("nearb") in joined(got_a) and uid("neara") in joined(got_b)
                  and joined(got_a)[uid("nearb")]["x"] == 100.0 + NX - 20, (got_a, got_b))
            await b.send(state("field", x=100.0 + NX - 30, y=260.0, m="walkleft"))
            got_a = await collect(a)
            check("  and its steps come", moved(got_a).get(uid("nearb"), [0, 0])[1] == 100.0 + NX - 30, got_a)
            await a.send(json.dumps({"t": "x", "e": [["slash", 5001, 100.0, 200.0, 140.0, 200.0, 0, 0]]}))
            got_b = await collect(b)
            check("  and its attacks", [m["id"] for m in of(got_b, "x")] == [uid("neara")], got_b)

            await b.send(state("field", x=100.0 + (NX + FX) / 2, y=260.0, m="walkright"))
            got_a = await collect(a)
            check("past near but not far, it stays drawn (no blinking on the edge)",
                  uid("nearb") not in left(got_a) and uid("nearb") in moved(got_a), got_a)
            await b.send(state("field", x=100.0 + FX + 40, y=260.0, m="walkright"))
            got_a, got_b = await collect(a), await collect(b)
            check("past far, it is taken off the other's screen with a leave, both ways",
                  uid("nearb") in left(got_a) and uid("neara") in left(got_b), (got_a, got_b))
            await b.send(state("field", x=100.0 + FX + 50, y=260.0, m="walkright"))
            got_a = await collect(a)
            check("  and its steps stop", uid("nearb") not in moved(got_a), got_a)

            await b.send(json.dumps({"t": "sync"}))
            got_b = await collect(b)
            joins = of(got_b, "join")
            check("a game that rebuilt its world (sync) is told who is near: nobody here",
                  joins and not joined(got_b), got_b)

            # ---- WHO IS ALWAYS DRAWN -------------------------------------------------
            c, _ = await enter(port, C, "bigfield", x=0.0, y=0.0, v=2)
            await collect(c)
            d, _ = await enter(port, D, "bigfield", x=2500.0, y=1800.0, v=2)
            got_c, got_d = await collect(c), await collect(d)
            check("the area's leader sees everyone, wherever they stand (its game runs the monsters)",
                  uid("neard") in joined(got_c), got_c)
            check("  while the far one does not see the leader", uid("nearc") not in joined(got_d), got_d)
            await c.close()
            got_d = await collect(d, 0.5)
            check("  and the next leader sees everyone too", (last_lead(got_d) or {}).get("id") == uid("neard"),
                  got_d)
            e, _ = await enter(port, E, "bigfield", x=0.0, y=0.0, v=2)
            got_d, got_e = await collect(d), await collect(e)
            check("  - a new arrival far off is drawn on the leader's screen at once",
                  uid("neare") in joined(got_d) and uid("neard") not in joined(got_e), (got_d, got_e))

            m, _ = await enter(port, M, "bigfield", x=1200.0, y=-900.0)
            got_m = await collect(m)
            check("staff see everyone (Go to finds them)",
                  {uid("neard"), uid("neare")} <= set(joined(got_m)), got_m)

            now = int(time.time())
            sql("INSERT INTO parties (created_at) VALUES (?)", (now,))
            party = int(sql("SELECT MAX(id) AS id FROM parties")[0]["id"])
            for who, lead in (("neara", 1), ("nearb", 0)):
                sql("INSERT INTO party_members (user_id, party_id, is_leader, joined_at) VALUES (?, ?, ?, ?)",
                    (uid(who), party, lead, now))
            await server.read_parties()
            got_a, got_b = await collect(a), await collect(b)
            check("party members see each other wherever they stand (the party window's health)",
                  uid("nearb") in joined(got_a) and uid("neara") in joined(got_b), (got_a, got_b))
            await b.send(state("field", x=100.0 + FX + 60, y=260.0, m="walkright"))
            got_a = await collect(a)
            check("  and their steps", uid("nearb") in moved(got_a), got_a)
            sql("DELETE FROM party_members WHERE party_id = ?", (party,))
            await server.read_parties()
            got_a = await collect(a)
            check("  until the party is gone", uid("nearb") in left(got_a), got_a)

            server.near = False
            got_a, got_b = await collect(a), await collect(b)
            check("ELUSION_NEAR off: everybody is sent everybody again, as before",
                  uid("nearb") in joined(got_a) or uid("nearb") in moved(got_a), got_a)
            server.near = True
            for w in (a, b, d, e, m):
                await w.close()
        finally:
            server.stop_clocks()
    check("ELUSION_NEAR reads on unless it says off", presence.NEAR is True)


async def one_arena_a_party():
    """P-21: ONE ARENA A PARTY (game 0.93.3) - the Endless is a room per party,
    or per player with none: the party sees each other, nobody else walks in."""
    section("P-21 ONE ARENA A PARTY: A PARTY HAS THE ENDLESS TO ITSELF, AND NOBODY ELSE WALKS IN")
    check("the Endless is an area every party has its own copy of",
          "endless" in presence.INSTANCED_PLACES and "field" not in presence.INSTANCED_PLACES)
    A, B, C = account("arenaa"), account("arenab", "mage"), account("arenac", "tank")
    now = int(time.time())
    sql("INSERT INTO parties (created_at) VALUES (?)", (now,))
    party = int(sql("SELECT MAX(id) AS id FROM parties")[0]["id"])
    for who, lead, at in (("arenaa", 1, now), ("arenab", 0, now + 1)):
        sql("INSERT INTO party_members (user_id, party_id, is_leader, joined_at) VALUES (?, ?, ?, ?)",
            (uid(who), party, lead, at))
    server = presence.PresenceServer(sweep_seconds=60, tick_seconds=0.05)
    server.view_ticks = 1
    # ELUSION_NEAR off: the party is read at hello and every sweep whatever it
    # says (it was read only with it on, for who is always drawn).
    server.near = False
    server.start_clocks()
    async with serve(server.handler, "127.0.0.1", 0, max_size=presence.MAX_SOCKET_BYTES) as ws_server:
        port = list(ws_server.sockets)[0].getsockname()[1]
        try:
            a, _ = await enter(port, A, "endless", x=768.0, y=1100.0, v=2)
            await collect(a)
            b, _ = await enter(port, B, "endless", x=790.0, y=1100.0, v=2)
            got_a, got_b = await collect(a), await collect(b)
            pa, pb = server.players[uid("arenaa")], server.players[uid("arenab")]
            room = "endless#p%d" % party
            check("two of a party walking into the Endless share its room, the party's own",
                  pa.area == room and pb.area == room, (pa.area, pb.area))
            check("  and see each other", uid("arenab") in joined(got_a) and uid("arenaa") in joined(got_b),
                  (got_a, got_b))
            check("  both still know the area as \"endless\" (the room's name never goes out)",
                  pa.where == "endless" and pb.where == "endless"
                  and (last_lead(got_b) or {}).get("a") == "endless", got_b)
            check("  and the first in runs its monsters, for both",
                  (last_lead(got_b) or {}).get("id") == uid("arenaa"), got_b)

            c, _ = await enter(port, C, "endless", x=780.0, y=1100.0, v=2)
            got_a, got_c = await collect(a), await collect(c)
            pc = server.players[uid("arenac")]
            check("one not in the party, standing among them, is in a room of its own",
                  pc.area == "endless#u%d" % uid("arenac"), pc.area)
            check("  not drawn on theirs, nor they on its",
                  uid("arenac") not in joined(got_a) and not ({uid("arenaa"), uid("arenab")} & set(joined(got_c))),
                  (got_a, got_c))
            check("  and it runs its own arena's monsters (told in the area's name)",
                  (last_lead(got_c) or {}).get("id") == uid("arenac")
                  and (last_lead(got_c) or {}).get("a") == "endless", got_c)
            await c.send(state("endless", x=781.0, y=1101.0, m="walkleft"))
            got_a = await collect(a)
            check("  nor are its steps sent to them", uid("arenac") not in moved(got_a), got_a)

            f1, _ = await enter(port, C, "field", x=100.0, y=200.0, v=2)
            await collect(f1)
            check("any other area is one room for everybody, as before",
                  server.players[uid("arenac")].area == "field", server.players[uid("arenac")].area)
            await f1.send(state("endless", x=780.0, y=1100.0))
            await collect(f1)
            c = f1
            check("  and walking back down, it is in its own arena again",
                  server.players[uid("arenac")].area == "endless#u%d" % uid("arenac"),
                  server.players[uid("arenac")].area)
            await collect(a)

            sql("INSERT INTO party_members (user_id, party_id, is_leader, joined_at) VALUES (?, ?, 0, ?)",
                (uid("arenac"), party, now + 2))
            await server.sweep()
            got_a, got_c = await collect(a), await collect(c)
            check("joining the party, the next sweep moves it into the party's arena",
                  server.players[uid("arenac")].area == room, server.players[uid("arenac")].area)
            check("  drawn on theirs, and they on its",
                  uid("arenac") in joined(got_a) and {uid("arenaa"), uid("arenab")} <= set(joined(got_c)),
                  (got_a, got_c))
            check("  and its game is told who runs the monsters now: the party's",
                  (last_lead(got_c) or {}).get("id") == uid("arenaa"), got_c)
            check("  a sweep after that moves nobody", await server.rehouse() == 0)

            sql("DELETE FROM party_members WHERE user_id = ?", (uid("arenac"),))
            await server.sweep()
            got_a, got_c = await collect(a), await collect(c)
            check("leaving it, the next sweep puts it back in an arena of its own, off their screens",
                  server.players[uid("arenac")].area == "endless#u%d" % uid("arenac")
                  and uid("arenac") in left(got_a) and {uid("arenaa"), uid("arenab")} <= set(left(got_c)),
                  (got_a, got_c))

            server.guard = 3
            moved_n = await server.reseat()
            check("at the data guard's \"alone\", even a party has a room each",
                  moved_n == 2 and len({p.area for p in server.players.values()}) == 3
                  and server.players[uid("arenab")].area == "endless#u%d" % uid("arenab"),
                  sorted(p.area for p in server.players.values()))
            server.guard = 0
            moved_n = await server.reseat()
            check("  and back together when it eases",
                  moved_n == 2 and pa.area == room and pb.area == room, (pa.area, pb.area))
            for w in (a, b, c):
                await w.close()
        finally:
            server.stop_clocks()
            sql("DELETE FROM party_members WHERE party_id = ?", (party,))


async def the_healers_run_together():
    """P-24: THE HEALER'S RUN TOGETHER (game 0.105.0) - "healerrun" is a room
    per party, as the Endless is; the welcome says so; "en" crosses there."""
    section("P-24 THE HEALER'S RUN TOGETHER: A ROOM PER PARTY, AND THE RUN CROSSES IT")
    check("the Healer's Run is an area every party has its own copy of",
          "healerrun" in presence.INSTANCED_PLACES and "town" not in presence.INSTANCED_PLACES)
    A, B, C = account("hrpa"), account("hrpb", "mage"), account("hrpc", "tank")
    now = int(time.time())
    sql("INSERT INTO parties (created_at) VALUES (?)", (now,))
    party = int(sql("SELECT MAX(id) AS id FROM parties")[0]["id"])
    for who, lead, at in (("hrpa", 1, now), ("hrpb", 0, now + 1)):
        sql("INSERT INTO party_members (user_id, party_id, is_leader, joined_at) VALUES (?, ?, ?, ?)",
            (uid(who), party, lead, at))
    server = presence.PresenceServer(sweep_seconds=60, tick_seconds=0.05)
    server.view_ticks = 1
    server.near = False
    server.start_clocks()

    def runs(messages):
        return [m for m in messages if m.get("t") == "en"]

    async with serve(server.handler, "127.0.0.1", 0, max_size=presence.MAX_SOCKET_BYTES) as ws_server:
        port = list(ws_server.sockets)[0].getsockname()[1]
        try:
            a, welcome = await enter(port, A, "healerrun", v=3, en=1, x=320.0, y=290.0)
            got_a = await collect(a)
            check("the welcome says this server seats the run a room per party (\"hr\": 1)",
                  welcome.get("hr") == presence.HEALER_ROOMS == 1, welcome)
            b, _ = await enter(port, B, "healerrun", v=3, en=1, x=340.0, y=290.0)
            c, _ = await enter(port, C, "healerrun", v=3, en=1, x=330.0, y=290.0)
            got_a, got_b, got_c = await collect(a), await collect(b), await collect(c)
            pa, pb, pc = server.players[uid("hrpa")], server.players[uid("hrpb")], server.players[uid("hrpc")]
            check("two of a party playing the run share its room, the party's own; a stranger has one of their own",
                  pa.area == pb.area == "healerrun#p%d" % party and pc.area == "healerrun#u%d" % uid("hrpc"),
                  (pa.area, pb.area, pc.area))
            check("  the party sees each other's healers, and the first in leads the run",
                  uid("hrpb") in joined(got_a) and uid("hrpa") in joined(got_b)
                  and (last_lead(got_b) or {}).get("id") == uid("hrpa") and (last_lead(got_b) or {}).get("a") == "healerrun"
                  and (last_lead(got_b) or {}).get("b") == 0, got_b)
            line = {"t": "en", "r": [123, 1, 0, 2, 2, 0, 400, 2, 300, 1, 5, 3], "sp": [[123, 4, 1, 99, 3, 0, 2, 5, 2, 4, 50]]}
            await a.send(json.dumps(line))
            await b.send(json.dumps({"t": "en", "h": [[3, 123 * 2000 + 4, 2]], "me": [123, 1, 0, 3, 7, 1240]}))
            got_a, got_b, got_c = await collect(a), await collect(b), await collect(c)
            check("  the leader's line and spawns reach the party; its hits and line reach the leader; never the stranger",
                  [m.get("r") for m in runs(got_b)] == [line["r"]] and [m.get("h") for m in runs(got_a)] == [[[3, 246004, 2]]]
                  and not runs(got_c), (got_a, got_b, got_c))
            check("  a player's own line of six (ready, lives, kills, gold - the party's board) reaches the party",
                  [m.get("me") for m in runs(got_a)] == [[123, 1, 0, 3, 7, 1240]], got_a)
            await b.send(json.dumps({"t": "en", "me": [123, 1, 0, 3, 7, 1240, 0, 0, 0]}))
            got_a = await collect(a)
            check("  and one longer than RUN_ME_MOST goes nowhere",
                  not runs(got_a) and presence.RUN_ME_MOST == 8, got_a)
        finally:
            server.stop_clocks()
            sql("DELETE FROM party_members WHERE party_id = ?", (party,))


async def the_stand_together():
    """P-29: THE MAGE'S STAND TOGETHER (game 0.161.0) - "magestand" is a room
    per party, as the Healer's Run is; the welcome says so; "en" crosses
    there, and nothing there is booked."""
    section("P-29 THE MAGE'S STAND TOGETHER: A ROOM PER PARTY, AND THE RUN CROSSES IT")
    check("the Mage's Stand is an area every party has its own copy of, and it is not booked",
          "magestand" in presence.INSTANCED_PLACES and "magestand" not in presence.BOOKED_RUNS
          and "magestand" not in presence.SOLO_PLACES and not presence.run_brings("magestand"))
    A, B, C = account("mspa"), account("mspb", "mage"), account("mspc", "tank")
    now = int(time.time())
    sql("INSERT INTO parties (created_at) VALUES (?)", (now,))
    party = int(sql("SELECT MAX(id) AS id FROM parties")[0]["id"])
    for who, lead, at in (("mspa", 1, now), ("mspb", 0, now + 1)):
        sql("INSERT INTO party_members (user_id, party_id, is_leader, joined_at) VALUES (?, ?, ?, ?)",
            (uid(who), party, lead, at))
    server = presence.PresenceServer(sweep_seconds=60, tick_seconds=0.05)
    server.view_ticks = 1
    server.near = False
    server.start_clocks()

    def runs(messages):
        return [m for m in messages if m.get("t") == "en"]

    async with serve(server.handler, "127.0.0.1", 0, max_size=presence.MAX_SOCKET_BYTES) as ws_server:
        port = list(ws_server.sockets)[0].getsockname()[1]
        try:
            a, welcome = await enter(port, A, "magestand", v=3, en=1, x=330.0, y=394.0)
            got_a = await collect(a)
            check("the welcome says this server seats the Stand a room per party (\"ms\": 1)",
                  welcome.get("ms") == presence.MAGE_ROOMS == 1, welcome)
            b, _ = await enter(port, B, "magestand", v=3, en=1, x=630.0, y=394.0)
            c, _ = await enter(port, C, "magestand", v=3, en=1, x=330.0, y=394.0)
            got_a, got_b, got_c = await collect(a), await collect(b), await collect(c)
            pa, pb, pc = server.players[uid("mspa")], server.players[uid("mspb")], server.players[uid("mspc")]
            check("two of a party at the Stand share its room, the party's own; a stranger has one of their own",
                  pa.area == pb.area == "magestand#p%d" % party and pc.area == "magestand#u%d" % uid("mspc"),
                  (pa.area, pb.area, pc.area))
            check("  the party sees each other's mages, the first in leads, and nothing there is booked",
                  uid("mspb") in joined(got_a) and uid("mspa") in joined(got_b)
                  and (last_lead(got_b) or {}).get("id") == uid("mspa") and (last_lead(got_b) or {}).get("a") == "magestand"
                  and (last_lead(got_b) or {}).get("b") == 0 and not presence.PresenceServer.keeps_books("magestand"),
                  got_b)
            line = {"t": "en", "r": [55, 1, 4, 3, 3200, 97, 301302301, 301301301, 2, 1, 1004000870, 120, 2, 1, 0, 840],
                    "sp": [[55, 9, 1, 777, 4, 2, 12, 36, 20]]}
            await a.send(json.dumps(line))
            await b.send(json.dumps({"t": "en", "h": [[7, 55 * 2000 + 9, 3]], "me": [55, 1, 3, 14, 2, 1, 0]}))
            got_a, got_b, got_c = await collect(a), await collect(b), await collect(c)
            check("  the leader's line of sixteen and its groups reach the party; hits and a line reach the leader; never the stranger",
                  [m.get("r") for m in runs(got_b)] == [line["r"]] and [m.get("sp") for m in runs(got_b)] == [line["sp"]]
                  and [m.get("h") for m in runs(got_a)] == [[[7, 110009, 3]]]
                  and [m.get("me") for m in runs(got_a)] == [[55, 1, 3, 14, 2, 1, 0]] and not runs(got_c),
                  (got_a, got_b, got_c))
            await b.send(json.dumps({"t": "en", "r": [55, 1, 4]}))
            got_a = await collect(a)
            check("  and a line from a game that does not lead goes nowhere", not runs(got_a), got_a)
        finally:
            server.stop_clocks()
            sql("DELETE FROM party_members WHERE party_id = ?", (party,))


async def the_cloth_together():
    """P-30: CUT THE CLOTH TOGETHER (game 0.161.0) - "cloth" is a room per
    party, as the Stand is; the welcome says so; "en" crosses there, and
    nothing there is booked."""
    section("P-30 CUT THE CLOTH TOGETHER: A ROOM PER PARTY, AND THE CUTS CROSS IT")
    check("Cut the Cloth is an area every party has its own copy of, and it is not booked",
          "cloth" in presence.INSTANCED_PLACES and "cloth" not in presence.BOOKED_RUNS
          and "cloth" not in presence.SOLO_PLACES and not presence.run_brings("cloth"))
    A, B, C = account("ccpa"), account("ccpb", "mage"), account("ccpc", "tank")
    now = int(time.time())
    sql("INSERT INTO parties (created_at) VALUES (?)", (now,))
    party = int(sql("SELECT MAX(id) AS id FROM parties")[0]["id"])
    for who, lead, at in (("ccpa", 1, now), ("ccpb", 0, now + 1)):
        sql("INSERT INTO party_members (user_id, party_id, is_leader, joined_at) VALUES (?, ?, ?, ?)",
            (uid(who), party, lead, at))
    server = presence.PresenceServer(sweep_seconds=60, tick_seconds=0.05)
    server.view_ticks = 1
    server.near = False
    server.start_clocks()

    def runs(messages):
        return [m for m in messages if m.get("t") == "en"]

    async with serve(server.handler, "127.0.0.1", 0, max_size=presence.MAX_SOCKET_BYTES) as ws_server:
        port = list(ws_server.sockets)[0].getsockname()[1]
        try:
            a, welcome = await enter(port, A, "cloth", v=3, en=1, x=320.0, y=352.0)
            got_a = await collect(a)
            check("the welcome says this server seats Cut the Cloth a room per party (\"cc\": 1)",
                  welcome.get("cc") == presence.CLOTH_ROOMS == 1, welcome)
            b, _ = await enter(port, B, "cloth", v=3, en=1, x=320.0, y=32.0)
            c, _ = await enter(port, C, "cloth", v=3, en=1, x=320.0, y=352.0)
            got_a, got_b, got_c = await collect(a), await collect(b), await collect(c)
            pa, pb, pc = server.players[uid("ccpa")], server.players[uid("ccpb")], server.players[uid("ccpc")]
            check("two of a party at the cloth share its room, the party's own; a stranger has one of their own",
                  pa.area == pb.area == "cloth#p%d" % party and pc.area == "cloth#u%d" % uid("ccpc"),
                  (pa.area, pb.area, pc.area))
            check("  the party sees each other's shots, the first in leads, and nothing there is booked",
                  uid("ccpb") in joined(got_a) and uid("ccpa") in joined(got_b)
                  and (last_lead(got_b) or {}).get("id") == uid("ccpa") and (last_lead(got_b) or {}).get("a") == "cloth"
                  and (last_lead(got_b) or {}).get("b") == 0 and not presence.PresenceServer.keeps_books("cloth"),
                  got_b)
            # A piece cut away: row spans, as many as a part holds.
            spans = [41, 3, 2, 7, 88] + [r for row in range(2, 79) for r in (row, 2, 40)]
            line = {"t": "en", "r": [41, 0, 3, 1, 0, 812, 1000, 0, 2, 7, 0, 0],
                    "sp": [[41, 7, 2, 4321, 3, 1], spans]}
            await a.send(json.dumps(line))
            await b.send(json.dumps({"t": "en", "h": [[60, 41 * 16 + 1, 22], [61, 41 * 16 + 1, 22], [0, 41 * 16 + 3, 1]],
                                     "me": [41, 1, 3, 0, 2]}))
            got_a, got_b, got_c = await collect(a), await collect(b), await collect(c)
            check("  the leader's line, its round and a piece cut away reach the party; a cut's cells and its close reach the leader; never the stranger",
                  [m.get("r") for m in runs(got_b)] == [line["r"]] and [m.get("sp") for m in runs(got_b)] == [line["sp"]]
                  and [m.get("h") for m in runs(got_a)] == [[[60, 657, 22], [61, 657, 22], [0, 659, 1]]]
                  and [m.get("me") for m in runs(got_a)] == [[41, 1, 3, 0, 2]] and not runs(got_c),
                  (got_a, got_b, got_c))
            await b.send(json.dumps({"t": "en", "sp": [[41, 8, 2, 1, 1, 1]]}))
            got_a = await collect(a)
            check("  and a cut from a game that does not lead goes nowhere", not runs(got_a), got_a)
        finally:
            server.stop_clocks()
            sql("DELETE FROM party_members WHERE party_id = ?", (party,))


async def the_descent_together():
    """P-26: THE DESCENT TOGETHER (game 0.126.0) - "descent" is a room per
    party, as the Endless is; the welcome says so; "en" crosses there."""
    section("P-26 THE DESCENT TOGETHER: A ROOM PER PARTY, AND THE RUN CROSSES IT")
    check("the Descent is an area every party has its own copy of",
          "descent" in presence.INSTANCED_PLACES and "town" not in presence.INSTANCED_PLACES)
    A, B, C = account("dspa"), account("dspb", "mage"), account("dspc", "tank")
    now = int(time.time())
    sql("INSERT INTO parties (created_at) VALUES (?)", (now,))
    party = int(sql("SELECT MAX(id) AS id FROM parties")[0]["id"])
    for who, lead, at in (("dspa", 1, now), ("dspb", 0, now + 1)):
        sql("INSERT INTO party_members (user_id, party_id, is_leader, joined_at) VALUES (?, ?, ?, ?)",
            (uid(who), party, lead, at))
    server = presence.PresenceServer(sweep_seconds=60, tick_seconds=0.05)
    server.view_ticks = 1
    server.near = False
    server.start_clocks()

    def runs(messages):
        return [m for m in messages if m.get("t") == "en"]

    async with serve(server.handler, "127.0.0.1", 0, max_size=presence.MAX_SOCKET_BYTES) as ws_server:
        port = list(ws_server.sockets)[0].getsockname()[1]
        try:
            a, welcome = await enter(port, A, "descent", v=3, en=1, x=320.0, y=300.0)
            got_a = await collect(a)
            check("the welcome says this server seats the Descent a room per party (\"dr\": 1)",
                  welcome.get("dr") == presence.DESCENT_ROOMS == 1, welcome)
            b, _ = await enter(port, B, "descent", v=3, en=1, x=340.0, y=300.0)
            c, _ = await enter(port, C, "descent", v=3, en=1, x=330.0, y=300.0)
            got_a, got_b, got_c = await collect(a), await collect(b), await collect(c)
            pa, pb, pc = server.players[uid("dspa")], server.players[uid("dspb")], server.players[uid("dspc")]
            check("two of a party in the Descent share its room, the party's own; a stranger has one of their own",
                  pa.area == pb.area == "descent#p%d" % party and pc.area == "descent#u%d" % uid("dspc"),
                  (pa.area, pb.area, pc.area))
            check("  the first in leads its monsters, and nothing there is booked",
                  (last_lead(got_b) or {}).get("id") == uid("dspa") and (last_lead(got_b) or {}).get("a") == "descent"
                  and (last_lead(got_b) or {}).get("b") == 0, got_b)
            line = {"t": "en", "r": [77, 1, 2, 3, 1, 0, 0, 5, 0, 2, 40]}
            await a.send(json.dumps(line))
            await b.send(json.dumps({"t": "en", "me": [77, 0, 1, 2], "go": 1}))
            got_a, got_b, got_c = await collect(a), await collect(b), await collect(c)
            check("  the leader's line reaches the party; a player's own line and door reach the leader; never the stranger",
                  [m.get("r") for m in runs(got_b)] == [line["r"]] and [m.get("me") for m in runs(got_a)] == [[77, 0, 1, 2]]
                  and any(m.get("go") == 1 for m in runs(got_a)) and not runs(got_c), (got_a, got_b, got_c))
        finally:
            server.stop_clocks()
            sql("DELETE FROM party_members WHERE party_id = ?", (party,))


async def the_run_between_a_party():
    """P-22: THE RUN BETWEEN A PARTY (game 0.93.3) - "en" passes the run
    between the games in a party's arena, checked; the leader's keys are the
    leader's; since game 0.159.0 the arena keeps its own book of the run's
    elites and bosses."""
    section("P-22 THE RUN BETWEEN A PARTY: THE ARENA'S GAMES PASS THE RUN, CHECKED, AND ITS ELITES ARE BOOKED (0.159.0)")
    A, B, C, D, E = (account("runa"), account("runb", "mage"), account("runc", "tank"), account("rund", "healer"),
                     account("rune"))
    now = int(time.time())
    sql("INSERT INTO parties (created_at) VALUES (?)", (now,))
    party = int(sql("SELECT MAX(id) AS id FROM parties")[0]["id"])
    for who, lead, at in (("runa", 1, now), ("runb", 0, now + 1), ("rund", 0, now + 2), ("rune", 0, now + 3)):
        sql("INSERT INTO party_members (user_id, party_id, is_leader, joined_at) VALUES (?, ?, ?, ?)",
            (uid(who), party, lead, at))
    server = presence.PresenceServer(sweep_seconds=60, tick_seconds=0.05)
    server.view_ticks = 1
    server.start_clocks()

    def runs(messages):
        return [m for m in messages if m.get("t") == "en"]

    async with serve(server.handler, "127.0.0.1", 0, max_size=presence.MAX_SOCKET_BYTES) as ws_server:
        port = list(ws_server.sockets)[0].getsockname()[1]
        try:
            a, welcome = await enter(port, A, "endless", v=2, en=1, x=768.0, y=1100.0)
            got_a = await collect(a)
            check("the welcome says this server passes the run", welcome.get("en") == presence.RUN_VERSION == 1,
                  welcome)
            check("  and the arena's lead says it is booked (\"b\": 1, game 0.159.0: its elites fill a chest)",
                  (last_lead(got_a) or {}).get("b") == booked("endless")
                  and presence.PresenceServer.keeps_books("endless") == bool(presence.BOOKS), got_a)
            b, _ = await enter(port, B, "endless", v=2, en=1, x=780.0, y=1100.0)
            d, _ = await enter(port, D, "endless", v=2, x=790.0, y=1100.0)
            c, _ = await enter(port, C, "endless", v=2, en=1, x=790.0, y=1100.0)
            got_a, got_b, got_c, got_d = await collect(a), await collect(b), await collect(c), await collect(d)

            line = {"t": "en", "r": [1, 61500, 2, 0, 1, 2], "sp": [[7, 12345, 2, 2, 3, 0, 1, 2]]}
            await a.send(json.dumps(line))
            got_a, got_b, got_c, got_d = await collect(a), await collect(b), await collect(c), await collect(d)
            heard = runs(got_b)
            check("the leader's line and its slimes reach the party's other game, with who sent them",
                  len(heard) == 1 and heard[0].get("id") == uid("runa") and heard[0].get("r") == line["r"]
                  and heard[0].get("sp") == line["sp"], got_b)
            check("  never back to the leader, never to a game that does not speak it, never to another arena",
                  not runs(got_a) and not runs(got_d) and not runs(got_c), (got_a, got_d, got_c))

            await b.send(json.dumps({"t": "en", "r": [1, 0, 9, 0, 0, 1]}))
            await b.send(json.dumps({"t": "en", "sp": [[1, 2, 3]]}))
            got_a = await collect(a)
            check("the run's line and its slimes are the leader's alone: another's is dropped", not runs(got_a), got_a)

            hits = {"t": "en", "h": [[0, 7, 31], [2999, 7, 12], [4999, 7, 5]]}
            await b.send(json.dumps(hits))
            got_a = await collect(a)
            check("hits on the swarm from any game reach the others", [m.get("h") for m in runs(got_a)] == [hits["h"]]
                  and runs(got_a)[0].get("id") == uid("runb"), got_a)
            bad = [[[0, 7, 0]], [[0, 7, 1.5]], [[presence.RUN_SLOTS, 7, 3]], [[0, -1, 3]], [[0, 7, True]], [[0, 7]],
                   [[0, 7, presence.MAX_HIT + 1]], [[0, 1, 1]] * (presence.MAX_RUN_HITS + 1)]
            for h in bad:
                await b.send(json.dumps({"t": "en", "h": h}))
            await b.send(json.dumps({"t": "en", "h": [[0, 1, 1]], "boo": 1}))
            await b.send(json.dumps({"t": "en", "me": [1, "x"]}))
            got_a = await collect(a)
            check("  a hit that is not three whole numbers in range, too many, or an unknown key: dropped (%d tries)"
                  % (len(bad) + 2), not runs(got_a), runs(got_a))

            # SLIMES MERGE IN A PARTY (game 0.190.0): the leader's merges and
            # what its merged slimes hold, passed on; anybody else's dropped.
            check("the welcome says this server passes a party's merges ('rm')",
                  welcome.get("rm") == presence.RUN_MERGES == 1, welcome)
            merges = {"t": "en", "mg": [12, 7, 40, 7, 3, 9, 8191, 2], "bg": [12, 7, 2, 610, 300, 2, 0, 1, 5, 1]}
            await a.send(json.dumps(merges))
            got_b = await collect(b)
            check("  the leader's merges and big slimes reach the party's other game",
                  [(m.get("mg"), m.get("bg")) for m in runs(got_b)] == [(merges["mg"], merges["bg"])], got_b)
            await b.send(json.dumps({"t": "en", "mg": [1, 1, 2, 1]}))
            await b.send(json.dumps({"t": "en", "bg": [1, 1, 2, 10, 5, 0]}))
            got_a = await collect(a)
            check("  another game's merges or big slimes: dropped", not runs(got_a), got_a)
            bad_mg = [[1, 2, 3], [presence.RUN_SLOTS, 1, 2, 1], [1, 1, presence.RUN_SLOTS, 1], [1, -1, 2, 1],
                      [1, 1.5, 2, 1], [1, 1, 2, True], [1, 1, 2, 1] * (presence.RUN_MERGE_MOST // 4 + 1)]
            for mg in bad_mg:
                await a.send(json.dumps({"t": "en", "mg": mg}))
            for bg in [[-1], [1.5], [0] * (presence.RUN_BIG_MOST + 1), "x"]:
                await a.send(json.dumps({"t": "en", "bg": bg}))
            got_b = await collect(b)
            check("  a merge list not in fours, a slot past the swarm's, a number not whole or not >= 0, or too long:"
                  " dropped (%d tries)" % (len(bad_mg) + 4), not runs(got_b), runs(got_b))

            e, _ = await enter(port, E, "endless", v=2, en=1, x=770.0, y=1100.0)
            await collect(e), await collect(a), await collect(b)
            await b.send(json.dumps({"t": "en", "go": 1}))
            await b.send(json.dumps({"t": "en", "need": 1}))
            got_a, got_e = await collect(a), await collect(e)
            check("\"go\" and \"need\" go to the leader alone, not the party's other games",
                  [sorted(k for k in m if k not in ("t", "id")) for m in runs(got_a)] == [["go"], ["need"]]
                  and not runs(got_e), (got_a, got_e))
            whole = list(range(2000, 6000))
            await a.send(json.dumps({"t": "en", "full": whole, "part": 0, "parts": 2, "to": uid("runb")}))
            got_b = await collect(b)
            check("everything, to the game that asked, as big as a part of the swarm (%d bytes)"
                  % len(json.dumps(whole)), [m.get("full") == whole and m.get("parts") == 2 for m in runs(got_b)]
                  == [True], [len(json.dumps(m)) for m in got_b])
            await a.send(json.dumps({"t": "en", "full": [1], "part": 2, "parts": 2, "to": uid("runb")}))
            got_b = await collect(b)
            check("  a part past the last is dropped", not runs(got_b), got_b)

            f, _ = await enter(port, C, "field", v=2, en=1, x=100.0, y=200.0)
            g, _ = await enter(port, D, "field", v=2, en=1, x=110.0, y=200.0)
            got_f, got_g = await collect(f), await collect(g)
            await f.send(json.dumps({"t": "en", "h": [[0, 7, 3]]}))
            got_g = await collect(g)
            check("anywhere but a party's arena the run is nobody's business: dropped", not runs(got_g), got_g)
            check("  and there the lead says what the books keep, as before",
                  (last_lead(got_f) or {}).get("b", -1) == booked("field"), [last_lead(got_f), presence.BOOKS])
            check("  the Healer's Run and the Descent stay unbooked; the Endless and (0.160.0) the Forge are booked",
                  not presence.PresenceServer.keeps_books("healerrun")
                  and not presence.PresenceServer.keeps_books("descent")
                  and presence.BOOKED_RUNS == frozenset({"endless", "forge"}))
            # THE FORGE, A ROOM EACH (game 0.160.0): played alone, so a room
            # per account even in a party - two runs in one room would book
            # only the leader's sprites.
            in_party = types.SimpleNamespace(party=7, user_id=41, forge_party=False)
            check("  the Forge is a room per account, even in a party; the Endless a room per party",
                  server.instance_room(in_party, "forge") == "forge#u41"
                  and server.instance_room(in_party, "endless") == "endless#p7",
                  [server.instance_room(in_party, "forge"), server.instance_room(in_party, "endless")])
            # THE FORGE TOGETHER (game 0.160.0): a game that says "fp" in its
            # hello is seated with its party; alone, a Forge of its own.
            together = types.SimpleNamespace(party=7, user_id=42, forge_party=True)
            alone = types.SimpleNamespace(party=0, user_id=43, forge_party=True)
            check("  a game that plays a party's Forge as one run ('fp') shares its party's; alone, its own",
                  server.instance_room(together, "forge") == "forge#p7"
                  and server.instance_room(alone, "forge") == "forge#u43",
                  [server.instance_room(together, "forge"), server.instance_room(alone, "forge")])
            fa, welcome_fa = await enter(port, C, "forge", v=2, en=1, fp=1, x=1280.0, y=1280.0)
            fb, _ = await enter(port, D, "forge", v=2, en=1, x=1280.0, y=1280.0)
            await collect(fa)
            await collect(fb)
            check("  the welcome says so ('fr'), and the hello's 'fp' is heard - only with 'en'",
                  (welcome_fa or {}).get("fr") == presence.FORGE_ROOMS
                  and server.players[uid("runc")].forge_party is True
                  and server.players[uid("rund")].forge_party is False,
                  [welcome_fa, server.players[uid("runc")].forge_party, server.players[uid("rund")].forge_party])
            await fa.close()
            await fb.close()
            check("  and its book knows the fire sprites it sends",
                  presence.run_brings("forge") == frozenset(presence.gamedata.FORGE["sprites"])
                  and presence.run_brings("forge") and (not presence.BOOKS
                                                        or presence.PresenceServer.keeps_books("forge")),
                  presence.run_brings("forge"))
            await a.send(json.dumps({"t": "w", "d": {"ev": [{"k": "spawn", "r": {"id": 1, "o": "", "s":
                         "res://scene/enemy/lightsprite.tscn", "pp": "", "x": 700, "y": 600, "a": "idledown",
                         "hp": 50, "mh": 50, "p": {}}}]}}))
            await collect(b)
            booked_rooms = [k for k in server.books if k.startswith("endless")]
            arena_book = server.books.get(booked_rooms[0]) if booked_rooms else None
            check("  and the arena keeps a book of its own, knowing the run's elites and bosses",
                  not presence.BOOKS or (len(booked_rooms) == 1 and booked_rooms[0].startswith("endless#")
                                         and arena_book.run_brings == presence.run_brings("endless")
                                         and len(arena_book.run_brings) > 0), sorted(server.books))
            check("  where a monster nobody can account for is never due, as in any field",
                  not presence.BOOKS or (arena_book is not None and 1 in arena_book.monsters
                                         and arena_book.monsters[1].not_due),
                  arena_book.monsters if arena_book is not None else None)
            await a.send(json.dumps({"t": "en", "full": list(range(5000)) * 2, "part": 0, "parts": 1}))
            got_a = await collect(a, 0.5)
            check("  a message past MAX_RUN_BYTES closes the socket, as any too big", "too big" in byes(got_a)
                  or any(m.get("t") == "_closed" for m in got_a), got_a)
            for w in (b, e, f, g):
                await w.close()
        finally:
            server.stop_clocks()
            sql("DELETE FROM party_members WHERE party_id = ?", (party,))


async def a_flood_is_not_a_crowd(port, server):
    """P-32 A FLOOD IS NOT A CROWD (15 Nov 2026): see presence.py. A leader's
    world and a run's messages are big and copied to the room, and the bucket
    counted messages only - one game could have the server send 38 MB/s."""
    section("P-32 A FLOOD IS NOT A CROWD: WORLD AND RUN MESSAGES ARE HELD TO BYTES A SECOND, NOT ONLY MESSAGES")
    p = presence.Player(None, 1, "hash", {}, time.time() + 60)
    burst = presence.RUN_BYTES_BURST
    check("a game may send a burst of world and run bytes at once (%d KB)" % (burst // 1024),
          p.allow_bytes(burst // 2) and p.allow_bytes(burst // 2))
    check("  and past it nothing more, counted", not p.allow_bytes(20000) and p.bytes_held == 20000, p.bytes_held)
    p.asked_for_world()
    check("  each need the server sends buys more, for a leader answering a walk-in (%d KB)"
          % (presence.NEED_BYTES // 1024),
          p.allow_bytes(presence.NEED_BYTES - 10) and not p.allow_bytes(20000))
    p.byte_stamp -= 1.0
    check("  and it fills again at %d KB a second" % (presence.RUN_BYTES_PER_SECOND // 1024),
          p.allow_bytes(presence.RUN_BYTES_PER_SECOND - 2000) and not p.allow_bytes(20000))
    q = presence.Player(None, 2, "hash", {}, time.time() + 60)
    q.byte_tokens = 0.0
    for _ in range(40):
        q.asked_for_world(77)
    once = q.need_bytes
    q.asked_for_world(78)
    check("a game asked for over and over (a \"sync\" each time) buys its leader the allowance once a while,"
          " each other game its own", once == presence.NEED_BYTES and q.need_bytes == 2 * presence.NEED_BYTES
          and q.need_credit == 2 * presence.NEED_MESSAGES, (once, q.need_bytes, q.need_credit))
    q.credited[77] = q.credited.get(77, time.monotonic()) - (presence.NEED_CREDIT_SECONDS + 1)
    q.asked_for_world(77)
    check("  and again once NEED_CREDIT_SECONDS have passed", q.need_bytes == 3 * presence.NEED_BYTES, q.need_bytes)
    check("the two kinds held are the two big ones that are copied: world and run",
          presence.BYTE_LIMITED == ("w", "en"), presence.BYTE_LIMITED)
    check("  and the limit sits well above a steady Big Field leader (22 KB/s) and a walk-in (107 KB)",
          presence.RUN_BYTES_PER_SECOND >= 5 * 22000 and presence.RUN_BYTES_BURST >= 5 * 107000
          and presence.NEED_BYTES >= 2 * 107000)

    lead_hdr, fol_hdr = account("presflood"), account("presfloodb")
    lead, _ = await enter(port, lead_hdr, "field", v=2, x=100.0, y=200.0)
    fol, _ = await enter(port, fol_hdr, "field", v=2, x=120.0, y=200.0)
    await collect(lead), await collect(fol)
    held_before = server.bytes_held
    honest = json.dumps({"t": "w", "d": {"snap": [], "pad": "x" * 2000}}, separators=(",", ":"))
    for _ in range(30):
        await lead.send(honest)
        await asyncio.sleep(0.1)
    got = await collect(fol, 0.5)
    check("a leader's honest world, ten a second, all reaches the room",
          len(of(got, "w")) == 30 and server.bytes_held == held_before, (len(of(got, "w")), server.bytes_held))
    flood = json.dumps({"t": "w", "d": {"snap": [], "pad": "x" * 60000}}, separators=(",", ":"))
    for _ in range(60):
        await lead.send(flood)
    got = await collect(fol, 1.5)
    passed_on = len(of(got, "w"))
    check("a flood of sixty 60 KB worlds at once: only what the bytes allow is copied on",
          5 <= passed_on <= (burst + presence.NEED_BYTES) // len(flood) + 2
          and server.bytes_held - held_before >= 30 * len(flood), (passed_on, server.bytes_held - held_before))
    said = await collect(lead, 0.3)
    check("  and the flooding game is not closed for it, only held", not byes(said)
          and not [m for m in said if m.get("t") == "_closed"], said)
    await asyncio.sleep(0.5)
    await lead.send(honest)
    got = await collect(fol, 0.5)
    check("  a moment later its honest world goes through again", len(of(got, "w")) == 1, len(of(got, "w")))
    # The flood's partner: a second game in the room saying "sync" forty
    # times, each one a need to the leader - which buys allowance once.
    lead_player = server.players[uid("presflood")]
    lead_player.need_bytes = 0.0
    lead_player.credited.clear()
    for _ in range(40):
        await fol.send(json.dumps({"t": "sync"}))
    await collect(lead, 0.5)
    check("  a second game saying \"sync\" forty times buys the flooder one walk-in's allowance, not forty",
          lead_player.need_bytes <= presence.NEED_BYTES, lead_player.need_bytes)
    await lead.close()
    await fol.close()


async def clocks_carry_on():
    """P-23: A CLOCK THAT GOES WRONG CARRIES ON (28 Oct) - an error in one
    turn of the tick, the sweep, the books or the health is counted and said
    once, and the next turn runs. Before, the task simply ended: every player
    frozen on every screen, or banned games never dropped, with nothing in the
    log and the process still up."""
    section("P-23 A CLOCK THAT GOES WRONG CARRIES ON: ONE BAD TURN IS SAID, AND THE NEXT ONE RUNS")

    async def run_for(coro, seconds):
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            task = asyncio.create_task(coro)
            await asyncio.sleep(seconds)
            alive = not task.done()
            task.cancel()
            try:
                await task
            except (asyncio.CancelledError, Exception):  # noqa: BLE001
                pass
        return alive, out.getvalue()

    hub = presence.PresenceServer(tick_seconds=0.02, sweep_seconds=0.02)
    ticks = []

    def bad_tick():
        ticks.append(1)
        if len(ticks) <= 3:
            raise RuntimeError("a planted fault in the tick")
    hub.tick = bad_tick
    alive, said = await run_for(hub.tick_loop(), 0.35)
    check("a tick that raises does not end the tick: the beat went on past it", alive and len(ticks) >= 8,
          (alive, len(ticks)))
    check("  it is counted, and said once with where it went wrong - not once a tick",
          hub.clock_errors.get("tick") == 3 and said.count("the tick went wrong") == 1
          and "a planted fault in the tick" in said and "Traceback" in said, (hub.clock_errors, said[:300]))

    sweeps = []

    async def refused_sweep():
        sweeps.append(1)
        if len(sweeps) == 1:
            raise sqlite3.OperationalError("database is locked")
    hub.sweep = refused_sweep
    alive, said = await run_for(hub.sweep_loop(), 0.25)
    check("a sweep the database refused does not end the sweeping: the next one ran, so a ban still drops a game",
          alive and len(sweeps) >= 3 and hub.clock_errors.get("sweep") == 1, (alive, len(sweeps), hub.clock_errors))

    flushes = []

    async def bad_flush():
        flushes.append(1)
        raise RuntimeError("a planted fault in the books")
    hub.flush_books = bad_flush
    hub.flush_kills = bad_flush
    hub.kills_flush_seconds = 0.02
    hub.flush_seconds = 0.04
    alive, said = await run_for(hub.flush_loop(), 0.25)
    check("  nor do the books' writes, failing every time - and they are said once a minute, not every turn",
          alive and len(flushes) >= 5 and said.count("went wrong") <= 2, (alive, len(flushes), said.count("went wrong")))

    healths = []

    async def bad_health():
        healths.append(1)
        raise RuntimeError("a planted fault in the health")
    hub.flush_health = bad_health
    hub.health_seconds = 0.02
    alive, said = await run_for(hub.health_loop(), 0.25)
    check("  nor the health rows", alive and len(healths) >= 3, (alive, len(healths)))

    started = re.findall(r"create_task\(self\.(\w+)\(\)\)", inspect.getsource(presence.PresenceServer.start_clocks))
    unguarded = [name for name in started
                 if "self._turn(" not in inspect.getsource(getattr(presence.PresenceServer, name))]
    check("every clock start_clocks() starts takes its turns through _turn() - a new one added bare fails here",
          len(started) >= 4 and not unguarded, (started, unguarded))

    stopping = presence.PresenceServer(tick_seconds=0.02)
    task = asyncio.create_task(stopping.tick_loop())
    await asyncio.sleep(0.05)
    task.cancel()
    await asyncio.sleep(0.05)
    check("  and stopping a clock still stops it: a cancel is not an error to carry on from", task.cancelled(),
          task.done())


HANDS_OFF = ("to_thread", "run_in_executor")


def loop_blockers(source):
    """What in this source would hold the event loop: time.sleep anywhere,
    and an async function opening the database itself - sqlite3, or a
    function that reaches it - instead of handing it to asyncio.to_thread.
    Answers (what was found, the functions that reach the database)."""
    tree = ast.parse(source)
    funcs = {}
    for node in ast.walk(tree):
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            funcs.setdefault(node.name, []).append(node)

    def name_of(call):
        f = call.func
        return f.id if isinstance(f, ast.Name) else (f.attr if isinstance(f, ast.Attribute) else "")

    def on(call, module, attr=None):
        f = call.func
        return (isinstance(f, ast.Attribute) and isinstance(f.value, ast.Name) and f.value.id == module
                and (attr is None or f.attr == attr))

    def calls_in(fn):
        # The calls this function makes itself: not inside a function written
        # within it (judged on its own), nor a lambda handed to to_thread.
        out, todo = [], list(fn.body)
        while todo:
            node = todo.pop()
            if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
                continue
            if isinstance(node, ast.Call):
                out.append(node)
                if name_of(node) in HANDS_OFF:
                    todo.append(node.func)
                    todo.extend(a for a in node.args if not isinstance(a, ast.Lambda))
                    todo.extend(k.value for k in node.keywords if not isinstance(k.value, ast.Lambda))
                    continue
            todo.extend(ast.iter_child_nodes(node))
        return out

    found = ["time.sleep at line %d" % c.lineno for c in ast.walk(tree)
             if isinstance(c, ast.Call) and on(c, "time", "sleep")]
    reach = {name for name, defs in funcs.items()
             if any(isinstance(d, ast.FunctionDef) and any(on(c, "sqlite3") for c in calls_in(d)) for d in defs)}
    grew = True
    while grew:
        grew = False
        for name, defs in funcs.items():
            if name not in reach and any(isinstance(d, ast.FunctionDef)
                                         and any(name_of(c) in reach for c in calls_in(d)) for d in defs):
                reach.add(name)
                grew = True
    for defs in funcs.values():
        for d in defs:
            if isinstance(d, ast.AsyncFunctionDef):
                for c in calls_in(d):
                    if on(c, "sqlite3"):
                        found.append("%s() opens sqlite3 on the loop at line %d" % (d.name, c.lineno))
                    elif name_of(c) in reach:
                        found.append("%s() calls %s() on the loop at line %d" % (d.name, name_of(c), c.lineno))
    return found, reach


LOOP_SAMPLE = """
import asyncio, sqlite3, time

def rows(ids):
    return sqlite3.connect("x").execute("SELECT 1").fetchall()

def helper(ids):
    return rows(ids)

async def direct():
    rows([1])

async def through():
    helper([1])

async def bare():
    sqlite3.connect("x")

async def in_a_lambda():
    sorted([1], key=lambda i: rows([i]))

async def handed():
    await asyncio.to_thread(rows, [1])
    await asyncio.to_thread(lambda: rows([1]))
    await asyncio.get_running_loop().run_in_executor(None, helper, [1])

def nap():
    time.sleep(1)
"""


def the_loop_never_waits():
    """P-25: THE LOOP NEVER WAITS (1 Nov). presence.py is one event loop for
    every player: a database call or a sleep made on it holds every socket
    while it runs. Every database call is handed to asyncio.to_thread and
    nothing sleeps the thread - held by reading presence.py's own code, so a
    quick report added one day fails here, not on the live server."""
    section("P-25 THE LOOP NEVER WAITS: NO time.sleep, AND THE DATABASE ONLY THROUGH to_thread")
    with open(presence.__file__, encoding="utf-8") as handle:
        source = handle.read()
    found, reach = loop_blockers(source)
    check("nothing in presence.py holds the loop: no time.sleep, no database call outside to_thread",
          not found, found[:6])
    check("  and the scan sees the database there (the functions that open it, and those calling them)",
          len(reach) >= 3, sorted(reach))
    tree = ast.parse(source)
    spelled = [n.lineno for n in ast.walk(tree)
               if (isinstance(n, ast.ImportFrom) and n.module in ("sqlite3", "time"))
               or (isinstance(n, ast.Import) and any(a.name in ("sqlite3", "time") and a.asname for a in n.names))]
    check("  and presence.py names them only as sqlite3.x and time.x, the spelling the scan reads",
          not spelled, spelled)
    planted, _ = loop_blockers(LOOP_SAMPLE)
    said = " ".join(planted)
    check("  and the scan catches a planted one: directly, through a helper, sqlite3 itself, in a lambda, a sleep",
          all(w in said for w in ("direct()", "through()", "bare()", "in_a_lambda()", "time.sleep")), planted)
    check("  and passes the database handed off, by name, in a lambda or to an executor",
          "handed()" not in said, planted)


async def held_to_a_walk():
    """P-27: HELD TO A WALK (14 Nov) - with ELUSION_HOLD_MOVES on, a step
    further than the character could have walked is passed on only as far as
    it could; staff, a party's room, a rebuilt world (once a while) and a
    staff teleport are free."""
    section("P-27 HELD TO A WALK: OTHERS SEE A HOP AS A WALK, AND HONEST PLAY NEVER NOTICES")
    check("it ships off: ELUSION_HOLD_MOVES unset is off, and the setting is one the server knows",
          os.environ.get("ELUSION_HOLD_MOVES") is not None or presence.HOLD_MOVES is False)
    W, V, M = account("hopw"), account("hopv"), account("hopm")
    sql("UPDATE users SET role = 'mod' WHERE username = 'hopm'")
    server = presence.PresenceServer(sweep_seconds=60, tick_seconds=0.05)
    server.near = False
    server.hold_moves = True
    server.start_clocks()
    async with serve(server.handler, "127.0.0.1", 0, max_size=presence.MAX_SOCKET_BYTES) as ws_server:
        port = list(ws_server.sockets)[0].getsockname()[1]
        try:
            w, _ = await enter(port, W, "field", x=100.0, y=200.0)
            v, _ = await enter(port, V, "field", x=150.0, y=260.0)
            await collect(w)
            await collect(v)
            hub_w = next(p for p in server.players.values() if p.user_id == uid("hopw"))
            speed = server.walk_speed(hub_w)
            check("the store is the books' walking bound (sprint in it) times their SLACK",
                  speed > 0 and speed == hub_w.fighter.bounds["speed"] * combatbook.SLACK, speed)
            await w.send(state("field", x=140.0, y=200.0, m="walkright"))
            got_v = await collect(v)
            check("an ordinary step is passed on where the game says", moved(got_v).get(uid("hopw"), [0, 0])[1] == 140.0,
                  got_v)
            await w.send(state("field", x=3140.0, y=200.0, m="walkright"))
            got_v = await collect(v)
            # Looked at at once: the books' flags move on to the hub at its
            # tick and to the database at its flush.
            jumps = [f for f in hub_w.fighter.flags if f[2] == "jumped"] + [
                k for k in server._flags if k[0] == uid("hopw") and k[2] == "jumped"]
            seen = moved(got_v).get(uid("hopw"), [0, 0])[1]
            check("a teleport across the area is seen as far as it could walk, not where it says",
                  140.0 < seen < 140.0 + server.walk_most(speed) + 1 and hub_w.held_moves == 1, (seen, speed))
            await asyncio.sleep(0.5)
            await w.send(state("field", x=3140.0, y=200.0, m="walkright"))
            got_v = await collect(v)
            later = moved(got_v).get(uid("hopw"), [0, 0])[1]
            check("  and it walks there at the most it could, a step at a time",
                  seen < later < 3140.0 and later - seen <= speed * 0.9 + 1, (seen, later, speed))
            check("  while the books still hear the game's own word, and write the jump down",
                  len(jumps) >= 1 or any("jumped" in str(r) for r in sql(
                      "SELECT kind FROM combat_flags WHERE user_id = ?", (uid("hopw"),))), jumps)

            m, _ = await enter(port, M, "field", x=200.0, y=300.0)
            await collect(m)
            await collect(v)
            await m.send(state("field", x=2200.0, y=300.0, m="walkright"))
            got_v = await collect(v)
            check("staff are never held: a mod's \"Go to\" lands where it lands",
                  moved(got_v).get(uid("hopm"), [0, 0])[1] == 2200.0, got_v)

            hub_w.walk_room = 0.0
            await w.send(state("field", x=600.0, y=900.0, m="idledown"))
            got_v = await collect(v)
            check("a rebuilt world's first state comes before its sync, so it is held",
                  moved(got_v).get(uid("hopw"), [0, 0, 0])[1:3] != [600.0, 900.0], got_v)
            await w.send(json.dumps({"t": "sync"}))
            got_v = await collect(v)
            check("  and its sync puts it where the game said, at once - no walk across",
                  moved(got_v).get(uid("hopw"), [0, 0, 0])[1:3] == [600.0, 900.0], got_v)
            await w.send(state("field", x=1600.0, y=900.0, m="idledown"))
            got_v = await collect(v)
            check("  and the step after it lands anywhere too",
                  moved(got_v).get(uid("hopw"), [0, 0, 0])[1:3] == [1600.0, 900.0], got_v)
            await w.send(json.dumps({"t": "sync"}))
            await collect(v)
            await w.send(state("field", x=2600.0, y=900.0, m="idledown"))
            got_v = await collect(v)
            check("  but only once in %d s: a second sync straight after frees nothing" % presence.SYNC_SNAP_SECONDS,
                  moved(got_v).get(uid("hopw"), [0, 0])[1] < 2600.0, got_v)

            sql("INSERT OR REPLACE INTO pending_teleports (id, user_id, area, x, y, slot_index, group_size, issued_by,"
                " issued_at) VALUES (1, ?, 'field', 4000.0, 1500.0, 0, 1, 'hopm', ?)", (uid("hopw"), int(time.time())))
            hub_w.tele_asked_at = -presence.TELEPORT_ASK_SECONDS
            await w.send(state("field", x=4030.0, y=1520.0, m="idledown"))
            got_v = await collect(v)
            check("a player staff just moved lands where staff sent them, not walked there",
                  moved(got_v).get(uid("hopw"), [0, 0, 0])[1:3] == [4030.0, 1520.0], got_v)
            hub_w.tele_asked_at = -presence.TELEPORT_ASK_SECONDS
            await w.send(state("field", x=200.0, y=200.0, m="idledown"))
            got_v = await collect(v)
            check("  and only there: a hop somewhere else is still held",
                  moved(got_v).get(uid("hopw"), [0, 0])[1] > 200.0, got_v)

            field_area = presence.gamedata.AREAS.setdefault("field", {})
            kept_arrivals = field_area.get("arrivals")
            field_area["arrivals"] = [[5000.0, 300.0]]
            try:
                hub_w.walk_room = 0.0
                await w.send(state("field", x=5040.0, y=330.0, m="idledown"))
                got_v = await collect(v)
                check("a step onto where one of the area's teleport pads lands is free (gamedata's arrivals)",
                      moved(got_v).get(uid("hopw"), [0, 0, 0])[1:3] == [5040.0, 330.0], got_v)
                await w.send(state("field", x=5040.0 - 2 * presence.ARRIVAL_REACH - 1500.0, y=330.0, m="idledown"))
                got_v = await collect(v)
                check("  and only there", moved(got_v).get(uid("hopw"), [0, 0])[1]
                      > 5040.0 - 2 * presence.ARRIVAL_REACH - 1500.0, got_v)
            finally:
                if kept_arrivals is None:
                    field_area.pop("arrivals", None)
                else:
                    field_area["arrivals"] = kept_arrivals
            # The town's one pad (its portal to the square) went in game
            # 0.185.0, the town rebuilt - so the town says none.
            check("every area's arrivals are where its pads land: the town, with no pad since game 0.185.0, says none",
                  presence.gamedata.AREAS.get("elusion", {}).get("arrivals", [None]) == [],
                  presence.gamedata.AREAS.get("elusion", {}).get("arrivals"))
            # THE WAYSTONES ARE PADS TOO (game 0.161.3): a trip lands in front
            # of a stone, from inside the Big Field too - 20 of the books'
            # jumps there in killwatch.py --moves. The Courts' landing:
            # waystones.gd's (1736, 2632) and ARRIVE (0, 30). Six since game
            # 0.171.2 took the Crossroads' stone away (its landing went with
            # the next export, game 0.175.1).
            check("  and the Big Field has its six waystones' landings, so a trip is a clean jump",
                  len(presence.gamedata.AREAS.get("bigfield", {}).get("arrivals", [])) >= 6
                  and presence.PresenceServer.lands_on_a_pad("bigfield", 1736.0, 2662.0)
                  and not presence.PresenceServer.lands_on_a_pad("bigfield", 1736.0, 2662.0 + 2 * presence.ARRIVAL_REACH),
                  presence.gamedata.AREAS.get("bigfield", {}).get("arrivals"))
            check("a party's own room is never held (the Endless wakes you by the chest)",
                  presence.PresenceServer.walks_free(types.SimpleNamespace(identity={"role": "player"}, where="endless"))
                  and not presence.PresenceServer.walks_free(types.SimpleNamespace(identity={"role": "player"},
                                                                                     where="field")))
            server.hold_moves = False
            hub_w.walk_room = 0.0
            await w.send(state("field", x=3000.0, y=200.0, m="idledown"))
            got_v = await collect(v)
            check("switched off, a step is passed on as the game says it, as before",
                  moved(got_v).get(uid("hopw"), [0, 0])[1] == 3000.0, got_v)
            check("the hub counts the steps it held", server.moves_held >= 3, server.moves_held)
            for ws in (w, v, m):
                await ws.close()
        finally:
            server.stop_clocks()


async def levers_only_from_near():
    """P-28: LEVERS ONLY FROM NEAR (game 0.158.0) - a pull is taken only from a
    player within LEVER_REACH of that lever (gamedata.json's "levers"); a name
    the area has no lever by is no lever; staff, and an area the catalogue
    gives no levers, keep the old rule."""
    section("P-28 LEVERS ONLY FROM NEAR: A GATE IS OPENED BY SOMEBODY STANDING AT ITS LEVER")
    OUT, IN = "ysortworld/interactables/levergatesout", "ysortworld/interactables/levergatesin"
    field_levers = (presence.gamedata.AREAS.get("field") or {}).get("levers") or {}
    check("the catalogue says where the Field's two levers stand (the exporter's \"levers\")",
          sorted(field_levers) == sorted([IN, OUT]), field_levers)
    ox, oy = (float(v) for v in field_levers.get(OUT, [0.0, 0.0]))
    P, Q, S = account("levp"), account("levq"), account("levs")
    sql("UPDATE users SET role = 'mod' WHERE username = 'levs'")
    server = presence.PresenceServer(sweep_seconds=60, tick_seconds=0.05)
    server.near = False
    server.hold_moves = False
    server.start_clocks()
    async with serve(server.handler, "127.0.0.1", 0, max_size=presence.MAX_SOCKET_BYTES) as ws_server:
        port = list(ws_server.sockets)[0].getsockname()[1]
        try:
            p, _ = await enter(port, P, "field", x=ox + 2000.0, y=oy)
            q, _ = await enter(port, Q, "field", x=ox + 40.0, y=oy + 30.0)
            m, _ = await enter(port, S, "field", x=ox + 3000.0, y=oy)
            for ws in (p, q, m):
                await collect(ws)
            hub_p = next(h for h in server.players.values() if h.user_id == uid("levp"))
            room = hub_p.area
            await p.send(json.dumps({"t": "l", "n": OUT, "on": True}))
            got_q = await collect(q)
            check("a pull from across the Field reaches nobody and is not remembered",
                  not of(got_q, "l") and OUT not in server.levers.get(room, {}) and hub_p.levers_refused == 1,
                  (got_q, server.levers.get(room)))
            await q.send(json.dumps({"t": "l", "n": OUT, "on": True}))
            got_p = await collect(p)
            check("a pull from beside the lever is passed on and remembered, as before",
                  of(got_p, "l") == [{"t": "l", "id": uid("levq"), "n": OUT, "on": True}]
                  and server.levers.get(room, {}).get(OUT) is True, got_p)
            await q.send(json.dumps({"t": "l", "n": "ysortworld/interactables/nosuchlever", "on": True}))
            check("a name the Field has no lever by is no lever: not passed on, not remembered",
                  not of(await collect(p), "l")
                  and "ysortworld/interactables/nosuchlever" not in server.levers.get(room, {}))
            await p.send(state("field", x=ox + presence.LEVER_REACH - 4.0, y=oy))
            await collect(q)
            await p.send(json.dumps({"t": "l", "n": OUT, "on": False}))
            check("just inside LEVER_REACH (%d px) of the lever is near enough" % presence.LEVER_REACH,
                  of(await collect(q), "l") == [{"t": "l", "id": uid("levp"), "n": OUT, "on": False}])
            await p.send(state("field", x=ox + presence.LEVER_REACH + 4.0, y=oy))
            await collect(q)
            await p.send(json.dumps({"t": "l", "n": OUT, "on": True}))
            check("  and just outside it is not", not of(await collect(q), "l") and hub_p.levers_refused == 2,
                  hub_p.levers_refused)
            await m.send(json.dumps({"t": "l", "n": IN, "on": True}))
            check("staff pull from anywhere, as they move anywhere",
                  of(await collect(q), "l") == [{"t": "l", "id": uid("levs"), "n": IN, "on": True}])
            check("an area the catalogue gives no \"levers\" keeps the old rule (a catalogue from before)",
                  not presence.PresenceServer.lever_out_of_reach(
                      types.SimpleNamespace(identity={"role": "player"}, where="nowhere", x=9e5, y=9e5), OUT))
            check("the hub counts the pulls it refused", server.levers_refused == 3, server.levers_refused)
            for ws in (p, q, m):
                await ws.close()
        finally:
            server.stop_clocks()


async def on_a_server(*bodies):
    """The shared server - a short hello, short holds, quick sweeps and ticks -
    and each body(port, server) played on it in turn. Answers the server."""
    presence.HELLO_SECONDS = 0.5
    combatbook.HOLD_SECONDS = 0.2
    combatbook.PENDING_SECONDS = 0.3
    combatbook.EMPTY_KEEP = 0.5
    server = presence.PresenceServer(sweep_seconds=0.3, tick_seconds=0.05)
    server.flush_seconds = 0.2
    server.position_sample_seconds = 0.1
    server.start_clocks()
    async with serve(server.handler, "127.0.0.1", 0, max_size=presence.MAX_SOCKET_BYTES) as ws_server:
        port = list(ws_server.sockets)[0].getsockname()[1]
        try:
            for body in bodies:
                await body(port, server)
        finally:
            server.stop_clocks()
    return server


def every_section_runs():
    """P-31: every function here that opens a section is reached from
    part_one() or part_two() - so a section added to neither, which no run
    would ever play, is a red check rather than a silent gap."""
    section("P-31 EVERY SECTION RUNS IN ONE PART OR THE OTHER")
    tree = ast.parse(open(os.path.abspath(__file__), encoding="utf-8").read())
    tops = {n.name: n for n in tree.body if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef))}

    def calls_section(fn):
        return any(isinstance(n, ast.Call) and getattr(n.func, "id", "") == "section" for n in ast.walk(fn))

    def names_in(fn):
        return {n.id for n in ast.walk(fn) if isinstance(n, ast.Name) and n.id in tops}
    reached, todo = set(), ["part_one", "part_two"]
    while todo:
        name = todo.pop()
        if name not in reached and name in tops:
            reached.add(name)
            todo.extend(names_in(tops[name]))
    sections = sorted(name for name, fn in tops.items() if calls_section(fn) and name != "section")
    missed = [name for name in sections if name not in reached]
    check("every one of the %d functions that opens a section is played by part 1 or part 2" % len(sections),
          len(sections) >= 20 and not missed, missed)


async def part_one():
    """test_presence.py: everything played on the one shared server, then
    P-13 over all of it, and P-31."""
    every_section_runs()
    counted_live(await on_a_server(run))


async def part_two():
    """test_presence_2.py: every section with a server of its own, then P-9b
    and P-9c on the shared settings, on tickets of their own."""
    await held_to_a_walk()
    await levers_only_from_near()
    the_loop_never_waits()
    await kills_written_soon()
    await positions_written()
    await health_written()
    await data_guard()
    damage_meter()
    await damage_taken()
    await what_hit_me()
    await kills_survive_a_failed_write()
    await server_owns_health()
    await only_what_is_near()
    await one_arena_a_party()
    await the_run_between_a_party()
    await the_healers_run_together()
    await the_descent_together()
    await the_stand_together()
    await the_cloth_together()
    await clocks_carry_on()
    await on_a_server(attacks_ride_the_tick, a_crowd_walks_in, a_flood_is_not_a_crowd)


asyncio.run(part_one() if PART == 1 else part_two())

print("\n  (part %d of 2 - %s runs the other)" % (PART, "test_presence_2.py" if PART == 1 else "test_presence.py"))
print("\n" + "=" * 60)
print("  %d passed, %d failed" % (passed, failed))
print("=" * 60)
if failures:
    for f in failures:
        print("  - " + f)
sys.exit(1 if failed else 0)
