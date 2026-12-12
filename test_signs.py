"""The world's signs (game 0.186.0): words the owner places in the game.

The owner: "if i could edit the signs freely as gm that would be even cooler
because then i could copy sign place and edit in game". world/ keeps them:

  SG-1  THE FIRST SIGNS, ONCE: a new server has the town's five - the way
        from the shrine past the first fight, and the tax board - and a
        second boot adds none; a sign the owner takes away stays away
  SG-2  EVERYBODY READS an area's signs (GET /api/world/signs?area=), with
        the signs' version; an area the game does not have is refused
  SG-3  THE OWNER PLACES ONE where he stands, and a co-owner may; a player
        and a mod get the bare 404 and nothing is written
  SG-4  NEW WORDS, A NEW SPOT, OR BOTH - and the words as a sign keeps them
        (line ends one kind, the empty lines round them gone)
  SG-5  WHAT A SIGN MAY HOLD: words, 200 letters, 5 lines, nothing a screen
        cannot show; a spot of two numbers; 50 signs an area
  SG-6  TAKEN AWAY, gone from the area; a sign that is not there is a 404
  SG-7  EVERY CHANGE IS ONE MORE ON THE VERSION, and the broadcast poll says
        it, so a game asks for its area's signs again only then
  SG-8  EVERY CHANGE IS A "sign" LINE in the moderation log, saying which
        sign and what changed

Runs against a THROWAWAY database in the temp folder, like every other suite.
Run: python test_signs.py
"""

import importlib.util
import os
import sqlite3
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
import testdir  # noqa: E402  (a private folder per run - testdir.py)
DB_PATH = os.path.join(testdir.PATH, "elusion_signs_test.db")
os.environ["ELUSION_DB"] = DB_PATH
for suffix in ("", "-wal", "-shm"):
    if os.path.exists(DB_PATH + suffix):
        os.remove(DB_PATH + suffix)
os.environ["ELUSION_OWNER"] = "signowner"
os.environ["ELUSION_CO_OWNERS"] = "signhelper"

sys.path.insert(0, HERE)
spec = importlib.util.spec_from_file_location("elusion_app", os.path.join(HERE, "app.py"))
app_module = importlib.util.module_from_spec(spec)
spec.loader.exec_module(app_module)
client = app_module.app.test_client()

passed = 0
failed = 0
failures = []


def check(label, condition, detail=""):
    global passed, failed
    if condition:
        passed += 1
        print("  pass  %s" % label)
    else:
        failed += 1
        failures.append(label)
        print("  FAIL  %s   %s" % (label, detail))


def register(name):
    res = client.post("/api/auth/register", json={"username": name, "password": "password123"})
    body = res.get_json() or {}
    return {"Authorization": "Bearer " + body.get("token", "")}


def read(headers, area="elusion"):
    res = client.get("/api/world/signs?area=%s" % area, headers=headers)
    return res.status_code, (res.get_json() or {})


def place(headers, **body):
    res = client.post("/api/world/signs", headers=headers, json=body)
    return res.status_code, (res.get_json() or {})


def edit(headers, sign_id, **body):
    res = client.put("/api/world/signs/%d" % sign_id, headers=headers, json=body)
    return res.status_code, (res.get_json() or {})


def remove(headers, sign_id):
    res = client.post("/api/world/signs/%d/remove" % sign_id, headers=headers, json={})
    return res.status_code, (res.get_json() or {})


def rows(sql, *args):
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    try:
        return conn.execute(sql, args).fetchall()
    finally:
        conn.close()


def sign_lines():
    return [(r["actor_name"], r["target_name"], r["detail"])
            for r in rows("SELECT * FROM staff_actions WHERE action = 'sign' ORDER BY id")]


OWNER = register("signowner")
HELPER = register("signhelper")
PLAYER = register("signplayer")
MOD = register("signmod")
conn = sqlite3.connect(DB_PATH)
conn.execute("UPDATE users SET role = 'mod' WHERE username = 'signmod'")
conn.commit()
conn.close()
# The co-owners are in only while the owner's switch is on.
client.post("/api/server/coowners", headers=OWNER, json={"on": True, "password": "password123"})

STARTING = app_module.world_services.STARTING_SIGNS


# =============================================================================
print("\n--- SG-1 the first signs, once ---")
# =============================================================================
code, body = read(PLAYER)
town = body.get("signs", [])
check("a new server has the town's first signs, in the order they were written",
      code == 200 and [(s["x"], s["y"], s["text"]) for s in town]
      == [(x, y, words) for area, x, y, words in STARTING if area == "elusion"], town)
check("  five of them: the shrine, the path, the way out of the first fight, the square, the tax board",
      len(town) == 5 and "tax" in town[-1]["text"], [s["text"][:20] for s in town])
app_module.init_db()
check("a second boot adds none", len(read(PLAYER)[1].get("signs", [])) == 5)
first = town[0]["id"]
remove(OWNER, first)
app_module.init_db()
check("and a sign the owner took away stays away after a boot",
      [s["id"] for s in read(PLAYER)[1].get("signs", [])] == [s["id"] for s in town[1:]])

# THE CROSSROADS' SIGNS (game 0.193.0; the owner: "now we need to add some
# signs around the center"): the Big Field's middle, once, by their own row.
CROSSROADS = app_module.world_services.BIGFIELD_SIGNS
code, body = read(PLAYER, "bigfield")
middle = body.get("signs", [])
check("the Big Field has the Crossroads' five signs: beside the arrival, and north, south, west and east",
      code == 200 and [(s["x"], s["y"], s["text"]) for s in middle]
      == [(x, y, words) for area, x, y, words in CROSSROADS if area == "bigfield"] and len(middle) == 5, middle)
check("  each as a sign may be: its words held to the rules, its spot in reach",
      all(app_module.world_services.sign_words(words)[0] == words
          and app_module.world_services.sign_spot(x, y) == (x, y) for area, x, y, words in CROSSROADS))
check("  around where you arrive (within 1,000 px of the Crossroads' arrival)",
      all(abs(x - 4312) <= 1000 and abs(y - 3592) <= 1000 for area, x, y, words in CROSSROADS))
rows_were = len(rows("SELECT id FROM world_signs WHERE area = 'bigfield'"))
conn = sqlite3.connect(DB_PATH)
conn.execute("DELETE FROM server_settings WHERE key = ?", (app_module.world_services.BIGFIELD_SIGNS_SEEDED_KEY,))
conn.execute("DELETE FROM world_signs WHERE area = 'bigfield'")
conn.commit()
conn.close()
app_module.init_db()
check("  a server whose town signs went in long ago gets them on its next boot - and the town's none again",
      len(read(PLAYER, "bigfield")[1].get("signs", [])) == 5 and rows_were == 5
      and [s["id"] for s in read(PLAYER)[1].get("signs", [])] == [s["id"] for s in town[1:]])
app_module.init_db()
check("  once: a second boot adds none", len(read(PLAYER, "bigfield")[1].get("signs", [])) == 5)
# The rest of this file reads the Big Field as an area with no signs.
conn = sqlite3.connect(DB_PATH)
conn.execute("DELETE FROM world_signs WHERE area = 'bigfield'")
conn.commit()
conn.close()


# =============================================================================
print("\n--- SG-2 everybody reads ---")
# =============================================================================
code, body = read(PLAYER, "bigfield")
check("a player reads an area with none: an empty list and the version",
      code == 200 and body.get("signs") == [] and body.get("area") == "bigfield" and isinstance(body.get("v"), int), body)
code, body = read(PLAYER, "nowhere")
check("an area the game does not have is refused", code == 400, body)
code, body = read(PLAYER, "")
check("  and so is no area", code == 400, body)
res = client.get("/api/world/signs?area=elusion")
check("nobody signed in reads nothing (401)", res.status_code == 401)


# =============================================================================
print("\n--- SG-3 the owner places one ---")
# =============================================================================
before = len(rows("SELECT id FROM world_signs"))
code, body = place(OWNER, area="bigfield", x=120.5, y=-40, text="Hello\nfield")
sign = body.get("sign", {})
check("the owner places a sign: its id, spot and words come back",
      code == 200 and sign.get("x") == 120.5 and sign.get("y") == -40.0 and sign.get("text") == "Hello\nfield", body)
check("  and everybody in the area reads it", read(PLAYER, "bigfield")[1].get("signs") == [sign])
code, body = place(HELPER, area="bigfield", x=10, y=10, text="A helper's sign")
check("a co-owner places one too", code == 200 and body.get("sign", {}).get("text") == "A helper's sign", body)
helper_sign = body.get("sign", {}).get("id", 0)
for label, who in (("a player", PLAYER), ("a mod", MOD)):
    code, body = place(who, area="bigfield", x=1, y=1, text="mine")
    check("%s gets the bare 404, as for a route that is not there" % label, code == 404, (code, body))
    code, body = edit(who, helper_sign, text="changed")
    check("  and cannot change one", code == 404, (code, body))
    code, body = remove(who, helper_sign)
    check("  or take one away", code == 404, (code, body))
check("nothing they asked was written",
      len(rows("SELECT id FROM world_signs")) == before + 2
      and rows("SELECT body FROM world_signs WHERE id = ?", helper_sign)[0]["body"] == "A helper's sign")


# =============================================================================
print("\n--- SG-4 new words, a new spot, or both ---")
# =============================================================================
sid = sign["id"]
code, body = edit(OWNER, sid, text="  \r\nNew words  \r\nsecond line\r\n\r\n")
check("new words: line ends one kind, trailing spaces and the empty lines round them gone",
      code == 200 and body.get("sign", {}).get("text") == "New words\nsecond line", body)
check("  and the spot did not move", body.get("sign", {}).get("x") == 120.5)
code, body = edit(OWNER, sid, x=300, y=400)
check("a new spot: moved, the words kept",
      code == 200 and (body["sign"]["x"], body["sign"]["y"], body["sign"]["text"]) == (300.0, 400.0, "New words\nsecond line"),
      body)
code, body = edit(OWNER, sid, x=5, y=6, text="Both")
check("both at once", code == 200 and (body["sign"]["x"], body["sign"]["y"], body["sign"]["text"]) == (5.0, 6.0, "Both"), body)
code, body = edit(OWNER, sid)
check("nothing to change is refused", code == 400, body)
code, body = edit(OWNER, 999999, text="x")
check("a sign that is not there is a 404", code == 404 and body.get("message") == "No such sign.", body)


# =============================================================================
print("\n--- SG-5 what a sign may hold ---")
# =============================================================================
for label, words in (
    ("no words", "   \n  "),
    ("201 letters", "a" * 201),
    ("six lines", "1\n2\n3\n4\n5\n6"),
    ("a bell character", "ding\x07"),
    ("a number, not words", 42),
):
    code, body = place(OWNER, area="bigfield", x=1, y=1, text=words)
    check("refused: %s" % label, code == 400, (code, body))
code, body = place(OWNER, area="bigfield", x=1, y=1, text="a" * 200)
check("200 letters is allowed", code == 200, body)
code, body = place(OWNER, area="bigfield", x=1, y=1, text="1\n2\n3\n4\n5")
check("five lines is allowed", code == 200, body)
for label, spot in (("no spot", {}), ("words for a spot", {"x": "here", "y": 1}),
                    ("true for a number", {"x": True, "y": 1}), ("past the reach", {"x": 1e7, "y": 0})):
    code, body = place(OWNER, area="bigfield", text="ok", **spot)
    check("refused: %s" % label, code == 400, (code, body))
code, body = place(OWNER, area="nowhere", x=1, y=1, text="ok")
check("refused: an area the game does not have", code == 400, body)
code, body = edit(OWNER, sid, x="far", y=1)
check("a move to no spot is refused", code == 400, body)
have = len(read(OWNER, "endless")[1].get("signs", []))
for n in range(app_module.world_services.SIGNS_AN_AREA - have):
    place(OWNER, area="endless", x=n, y=0, text="sign %d" % n)
code, body = place(OWNER, area="endless", x=0, y=0, text="one too many")
check("an area holds 50 signs, and the 51st is refused with why",
      code == 400 and "50" in body.get("message", "") and len(read(OWNER, "endless")[1]["signs"]) == 50, body)


# =============================================================================
print("\n--- SG-6 taken away ---")
# =============================================================================
code, body = remove(OWNER, helper_sign)
check("taken away: its id comes back", code == 200 and body.get("removed") == helper_sign, body)
check("  and it is gone from the area", helper_sign not in [s["id"] for s in read(PLAYER, "bigfield")[1]["signs"]])
code, body = remove(OWNER, helper_sign)
check("taking it away again is a 404", code == 404, body)


# =============================================================================
print("\n--- SG-7 the version ---")
# =============================================================================
v0 = read(PLAYER)[1]["v"]
poll = client.get("/api/server/broadcasts", headers=PLAYER).get_json() or {}
check("the broadcast poll carries the signs' version, the same as the read", poll.get("signs") == v0, (poll.get("signs"), v0))
code, body = place(OWNER, area="elusion", x=1, y=2, text="new")
check("a sign placed is one more", body.get("v") == v0 + 1, body)
edit(OWNER, body["sign"]["id"], text="newer")
check("a sign changed is one more", read(PLAYER)[1]["v"] == v0 + 2)
remove(OWNER, body["sign"]["id"])
check("a sign taken away is one more", read(PLAYER)[1]["v"] == v0 + 3)
poll = client.get("/api/server/broadcasts", headers=PLAYER).get_json() or {}
check("  and the poll says so", poll.get("signs") == v0 + 3, poll.get("signs"))
place(PLAYER, area="elusion", x=1, y=2, text="no")
check("a refused try changes nothing", read(PLAYER)[1]["v"] == v0 + 3)


# =============================================================================
print("\n--- SG-8 the moderation log ---")
# =============================================================================
lines = sign_lines()
check("every change is a 'sign' line: who, which area",
      all(who in ("signowner", "signhelper") for who, _area, _d in lines) and len(lines) >= 8,
      lines[:3])
details = [d for _w, _a, d in lines]
check("  saying what: placed, new words, moved, taken away",
      any(d.startswith("placed sign") for d in details) and any("new words: Both" in d for d in details)
      and any("moved to 300, 400" in d for d in details) and any(d.startswith("took sign") for d in details),
      details[:6])
check("'sign' is one of the log's kinds, outside the moderation group",
      "sign" in app_module.STAFF_ACTION_KINDS and "sign" not in app_module.STAFF_ACTION_GROUPS["moderation"])


print("\n" + "=" * 70)
print("  %d passed, %d failed" % (passed, failed))
if failures:
    print("\n  failed:")
    for f in failures:
        print("    - %s" % f)
print("=" * 70)
sys.exit(1 if failed else 0)
