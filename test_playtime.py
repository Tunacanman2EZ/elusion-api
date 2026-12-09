"""Time played, and the day the account was made (game 0.189.0).

The owner: "what if players want to know when they created their acc how long
they have been playing also". playtime/ counts it from the heartbeat:

  PT-1  THE ACCOUNT'S DAY is the account's own (users.created_at), and a new
        account has played nothing: GET /api/account/time, a token's own
  PT-2  A BEAT COUNTS THE SECONDS SINCE THE ACCOUNT'S LAST: all of a gap up to
        PLAY_GAP_MOST (45), none of a longer one, none for the first beat
  PT-3  BEATS CLOSE TOGETHER COUNT THE CLOCK ONCE: the gap is the account's,
        not the beat's, so a second beat a moment later adds nothing more
  PT-4  THE CHARACTER THE BEAT NAMES gets it too; the answer lists only the
        slots that hold a character now; a beat naming no slot counts for the
        account alone
  PT-5  A CHARACTER DELETED takes its time with it (saves' drop()), the
        account keeps its total; an account deleted takes both tables
        (accountdelete's OWN_TABLES)
  PT-6  A FAILURE HERE NEVER COSTS THE HEARTBEAT: the poll still answers 200
        and names "playtime" as missing
  PT-7  NO TOKEN, NO ANSWER (401)

Runs against a THROWAWAY database in the temp folder, like every other suite.
Run: python test_playtime.py
"""

import importlib.util
import os
import sqlite3
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
import testdir  # noqa: E402  (a private folder per run - testdir.py)
DB_PATH = os.path.join(testdir.PATH, "elusion_playtime_test.db")
os.environ["ELUSION_DB"] = DB_PATH
for suffix in ("", "-wal", "-shm"):
    if os.path.exists(DB_PATH + suffix):
        os.remove(DB_PATH + suffix)

sys.path.insert(0, HERE)
spec = importlib.util.spec_from_file_location("elusion_app", os.path.join(HERE, "app.py"))
app_module = importlib.util.module_from_spec(spec)
spec.loader.exec_module(app_module)
client = app_module.app.test_client()

import playtime  # noqa: E402
from playtime import services  # noqa: E402
import accountdelete.data as accountdelete_data  # noqa: E402
import saves.data as saves_data  # noqa: E402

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
    return {"Authorization": "Bearer " + body.get("token", "")}, int(body.get("user_id", 0) or 0)


def raw(sql, args=()):
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    try:
        rows = conn.execute(sql, args).fetchall()
        conn.commit()
        return rows
    finally:
        conn.close()


def user_id_of(name):
    return int(raw("SELECT id FROM users WHERE username = ?", (name,))[0]["id"])


def beat(headers, slot=None):
    path = "/api/server/broadcasts?since=0" + ("&slot=%d" % slot if slot is not None else "")
    return client.get(path, headers=headers)


def times(headers):
    res = client.get("/api/account/time", headers=headers)
    return res.status_code, res.get_json() or {}


def last_beat_ago(user_id, seconds):
    """The account's last beat moved `seconds` into the past."""
    raw("UPDATE play_time SET beat_at = ? WHERE user_id = ?", (int(time.time()) - seconds, user_id))


def make(headers, slot, class_id):
    res = client.put("/api/save", headers=headers, json={"slot": slot, "class_id": class_id, "name": class_id})
    assert res.status_code == 200, res.get_json()


print("\n--- PT-1 the account's day, and nothing played ---")
me, _ = register("timekeeper")
uid = user_id_of("timekeeper")
status, body = times(me)
made = int(raw("SELECT created_at FROM users WHERE id = ?", (uid,))[0]["created_at"])
check("a new account: its own day, nothing played, no character's time",
      status == 200 and body.get("created_at") == made and abs(made - time.time()) < 60
      and body.get("played") == 0 and body.get("heroes") == {} and abs(int(body.get("now", 0)) - time.time()) < 5, body)

print("\n--- PT-2 a beat counts the gap since the last ---")
make(me, 0, "warrior")
beat(me, 0)
status, body = times(me)
check("the first beat counts nothing (there is no gap yet)", body.get("played") == 0, body)
last_beat_ago(uid, 10)
beat(me, 0)
status, body = times(me)
check("ten seconds after the last beat: ten seconds played", 10 <= body.get("played", 0) <= 11, body)
last_beat_ago(uid, 300)
beat(me, 0)
status, body = times(me)
check("five minutes after it (the game was closed): nothing more", 10 <= body.get("played", 0) <= 11, body)
check("  the rule itself: up to 45 counts, past it or none or backwards counts nothing",
      services.counted(None) == 0 and services.counted(0) == 0 and services.counted(-5) == 0
      and services.counted(15) == 15 and services.counted(45) == 45 and services.counted(46) == 0
      and playtime.PLAY_GAP_MOST == 45)

print("\n--- PT-3 beats close together count the clock once ---")
before = times(me)[1].get("played", 0)
last_beat_ago(uid, 12)
beat(me, 0)
beat(me, 0)
beat(me, 0)
after = times(me)[1].get("played", 0)
check("three beats together: the twelve seconds once, not three times", 12 <= after - before <= 13, (before, after))

print("\n--- PT-4 the character the beat names ---")
make(me, 1, "mage")
last_beat_ago(uid, 20)
beat(me, 1)
last_beat_ago(uid, 5)
beat(me)
last_beat_ago(uid, 7)
beat(me, 3)
status, body = times(me)
heroes = body.get("heroes", {})
check("each character its own seconds; a beat naming none counts for the account alone; a slot with no character is not listed",
      heroes.get("1") in (20, 21) and 22 <= heroes.get("0", 0) <= 25 and "3" not in heroes
      and body.get("played", 0) >= heroes.get("0", 0) + heroes.get("1", 0) + 5 + 7 - 2, body)

print("\n--- PT-5 a character deleted, an account deleted ---")
total = times(me)[1].get("played", 0)
conn = sqlite3.connect(DB_PATH)
conn.row_factory = sqlite3.Row
saves_data.drop(conn, uid, 1)
conn.commit()
conn.close()
make(me, 1, "tank")
status, body = times(me)
check("the mage deleted, a tank made in her slot: it starts at nothing, the account keeps its total",
      "1" not in body.get("heroes", {}) and body.get("played") == total, body)
check("  an account deleted empties both tables",
      "play_time" in accountdelete_data.OWN_TABLES and "hero_play_time" in accountdelete_data.OWN_TABLES)

print("\n--- PT-6 the heartbeat holds ---")
real = app_module.playtime_package.count_beat


def broken(*_args):
    raise RuntimeError("the clock fell over")


app_module.playtime_package.count_beat = broken
res = beat(me, 0)
app_module.playtime_package.count_beat = real
check("a failure counting the time: the poll still answers, and names it missing",
      res.status_code == 200 and "playtime" in (res.get_json() or {}).get("missing", []), res.get_json())

print("\n--- PT-7 a token's own ---")
check("no token: 401", client.get("/api/account/time").status_code == 401)

print("\n%d passed, %d failed" % (passed, failed))
for f in failures:
    print("  - " + f)
sys.exit(1 if failed else 0)
