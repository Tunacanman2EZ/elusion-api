"""The feature packages stand on their own (game 0.50.0).

Every feature package (ARCHITECTURE.md) - playerstats/, events/, insights/,
and killrecord/, friends/, gathering/, loot/, guilds/, parties/, chat/, trade/, kingdom/, world/, moderation/,
staffdesk/, equipment/, consuming/, death/, bank/, carry/, skills/, saves/, status/, shop/, players/,
switches/, kill/, ownertools/,
accountsettings/ and auth/, taken out of app.py - and larder/, smith/,
economyrules/ and economywatch/ (0.74.0) and serverhealth/ (0.78.0), built
outside it - is built the BE105 way: each has a
register(app, ...) that is HANDED the app, its login checks and its database,
and never imports app.py. The source of each is checked for that elsewhere
(test_stats.py); this RUNS them without it - the "application factory"
lesson's "two app instances from the same code", where it pays off here:

  P-1  nothing of app.py comes along: each package's source never imports
       it, and this file never loads it
  P-2  all three registered on a bare Flask app - stand-in login checks and a
       throwaway database - answer as they do on the real server: the owner
       gets in, a player gets the same bare 404 as no route, nobody without a
       login gets a 401
  P-3  two bare apps from the same code, each with its own database: an event
       set on one is on that one alone, and only that one's announcer and
       staff log hear of it
  P-4  EVERY PACKAGE IS HERE: the list is the code map's (a folder app.py
       imports, with a routes.py), not one kept by hand - a package added
       without a bare-app run of its own fails this file

Run: python test_packages.py
"""
import json
import os
import re
import sqlite3
import sys
import time
import types

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

from flask import Flask, g, request  # noqa: E402

import codemap  # noqa: E402
import testdir  # noqa: E402  (a private folder per run - testdir.py)
import events  # noqa: E402
import friends  # noqa: E402
import gathering  # noqa: E402
import guilds  # noqa: E402
import parties  # noqa: E402
# THE BARE APP HAS NO SESSIONS (its logins are stand-ins), so every party
# member would read as logged off (parties/data.drop_gone(), game 0.93.0).
parties.services.PARTY_GONE_SECONDS = 0
import bank as bank_package  # noqa: E402
import carry as carry_package  # noqa: E402
import chat  # noqa: E402
import consuming  # noqa: E402
import death  # noqa: E402
import equipment  # noqa: E402
import loot  # noqa: E402
import moderation  # noqa: E402
import insights  # noqa: E402
import kill as kill_package  # noqa: E402
import ownertools as ownertools_package  # noqa: E402
import accountsettings as accountsettings_package  # noqa: E402
from werkzeug.security import generate_password_hash  # noqa: E402
import auth as auth_package  # noqa: E402
import killrecord  # noqa: E402
import kingdom  # noqa: E402
import playerstats  # noqa: E402
import players as players_package  # noqa: E402
import saves as saves_package  # noqa: E402
import shop as shop_package  # noqa: E402
import skills as skills_package  # noqa: E402
import staffdesk  # noqa: E402
import status as status_package  # noqa: E402
import switches as switches_package  # noqa: E402
import trade  # noqa: E402
import world  # noqa: E402
import larder  # noqa: E402
import smith as smith_package  # noqa: E402
import economyrules  # noqa: E402
import economyrules.schema as economyrules_schema  # noqa: E402
import economywatch  # noqa: E402
import serverhealth  # noqa: E402
import clienterrors  # noqa: E402
import clienterrors.schema as clienterrors_schema  # noqa: E402
import accountdelete  # noqa: E402
import minigames  # noqa: E402
import minigames.schema as minigames_schema  # noqa: E402
import googlesignin  # noqa: E402
import googlesignin.schema as googlesignin_schema  # noqa: E402
import playtime  # noqa: E402
import playtime.schema as playtime_schema  # noqa: E402

# Found, not listed: what app.py imports that has a routes.py (codemap.py).
PACKAGES = tuple(name for name, _rows, _layers in codemap.feature_packages())
# The ones this file registers on its bare apps, below.
RUN_HERE = ("playerstats", "events", "insights", "killrecord", "friends", "gathering", "loot", "guilds", "parties",
            "chat", "trade", "kingdom", "world", "moderation", "staffdesk", "equipment", "consuming",
            "death", "bank", "carry", "skills", "saves", "status", "shop", "players", "switches", "kill",
            "ownertools", "accountsettings", "auth", "larder", "smith", "economyrules", "economywatch",
            "serverhealth", "clienterrors", "accountdelete", "minigames", "googlesignin", "playtime")
LANDS = {1: "dark", 2: "light", 3: "ice", 4: "wind", 5: "earth", 6: "fire", 7: "water"}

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


def section(title):
    print("\n--- %s ---" % title)


# =============================================================================
# A BARE APP: what app.py hands a package, stood in for.
# =============================================================================
USERS = {"boss": {"id": 1, "username": "boss", "role": "player"},
         "ann": {"id": 2, "username": "ann", "role": "player"},
         "bo": {"id": 3, "username": "bo", "role": "player"}}
OWNER = "boss"
RANKS = ("player", "mod", "dev", "coowner", "owner")


def require_auth(view):
    """Who you are, from a header - the stand-in for a bearer token."""
    def wrapped(*args, **kwargs):
        user = USERS.get(request.headers.get("X-Test-User", ""))
        if user is None:
            return {"error": "Unauthorized", "message": "Missing, invalid or expired token."}, 401
        g.user = user
        return view(*args, **kwargs)
    wrapped.__name__ = view.__name__
    return wrapped


def require_owner(view):
    """The owner only - the same bare 404 as no route to anybody else."""
    def wrapped(*args, **kwargs):
        if g.user["username"] != OWNER:
            return {"error": "Not Found", "message": "The requested URL was not found on the server."}, 404
        return view(*args, **kwargs)
    wrapped.__name__ = view.__name__
    return wrapped


def require_fresh_password(view):
    return view


def bare_app(name):
    """A Flask app with nothing on it, a database of its own, and all three
    packages registered. Hands back (app, what was announced, what was logged,
    the database's path)."""
    path = os.path.join(testdir.PATH, "elusion_packages_%s.db" % name)
    if os.path.exists(path):
        os.remove(path)
    conn = sqlite3.connect(path)
    conn.executescript(
        "CREATE TABLE users (id INTEGER PRIMARY KEY, username TEXT COLLATE NOCASE, role TEXT, created_at INTEGER, name_hue INTEGER,"
        " deaths INTEGER NOT NULL DEFAULT 0, is_banned INTEGER NOT NULL DEFAULT 0, ban_expires_at INTEGER,"
        " ban_reason TEXT NOT NULL DEFAULT '', banned_by TEXT NOT NULL DEFAULT '', banned_at INTEGER NOT NULL DEFAULT 0,"
        " chat_muted_until INTEGER NOT NULL DEFAULT 0, chat_mute_reason TEXT NOT NULL DEFAULT '',"
        " chat_muted_by TEXT NOT NULL DEFAULT '',"
        " chat_tokens REAL NOT NULL DEFAULT 8.0, last_chat_at INTEGER NOT NULL DEFAULT 0,"
        " last_image_at INTEGER NOT NULL DEFAULT 0, last_world_image_at INTEGER NOT NULL DEFAULT 0,"
        " email TEXT NOT NULL DEFAULT '', email_verified INTEGER NOT NULL DEFAULT 0, password_hash TEXT NOT NULL DEFAULT '', failed_logins INTEGER NOT NULL DEFAULT 0, lockout_until INTEGER NOT NULL DEFAULT 0);"
        "CREATE TABLE chat_messages (id INTEGER PRIMARY KEY AUTOINCREMENT, user_id INTEGER, username TEXT, role TEXT,"
        " body TEXT, created_at INTEGER, channel TEXT, target_id INTEGER, image_id TEXT, guild TEXT, name_hue INTEGER);"
        "CREATE TABLE chat_deletions (message_id INTEGER PRIMARY KEY, channel TEXT, user_id INTEGER, target_id INTEGER,"
        " deleted_at INTEGER);"
        "CREATE TABLE chat_images (id TEXT PRIMARY KEY, kind TEXT, width INTEGER, height INTEGER, frames INTEGER,"
        " columns INTEGER, frame_ms INTEGER, bytes INTEGER, source TEXT, created_by TEXT, created_at INTEGER,"
        " format TEXT, data BLOB);"
        "CREATE TABLE chat_image_holders (image_id TEXT, user_id INTEGER, created_at INTEGER,"
        " PRIMARY KEY (image_id, user_id));"
        "CREATE TABLE ignores (user_id INTEGER, ignored_id INTEGER, created_at INTEGER);"
        "CREATE TABLE chat_reports (id INTEGER PRIMARY KEY AUTOINCREMENT, message_id INTEGER NOT NULL,"
        " reporter_id INTEGER NOT NULL, reporter_name TEXT NOT NULL, reported_id INTEGER NOT NULL,"
        " reported_name TEXT NOT NULL, channel TEXT NOT NULL, body TEXT NOT NULL DEFAULT '',"
        " image_id TEXT NOT NULL DEFAULT '', said_at INTEGER NOT NULL DEFAULT 0, reason TEXT NOT NULL,"
        " created_at INTEGER NOT NULL, resolved_at INTEGER NOT NULL DEFAULT 0, resolved_by TEXT NOT NULL DEFAULT '',"
        " outcome TEXT NOT NULL DEFAULT '', UNIQUE (message_id, reporter_id));"
        "CREATE TABLE saves (user_id INTEGER, slot INTEGER, class_id TEXT, level INTEGER, area TEXT, updated_at INTEGER,"
        " last_cast_at INTEGER NOT NULL DEFAULT 0, cast_tokens REAL NOT NULL DEFAULT 6.0,"
        " gold INTEGER NOT NULL DEFAULT 0, name TEXT NOT NULL DEFAULT '', hp INTEGER NOT NULL DEFAULT 0,"
        " max_hp INTEGER NOT NULL DEFAULT 0, mana INTEGER NOT NULL DEFAULT 0, max_mana INTEGER NOT NULL DEFAULT 0,"
        " equipment TEXT NOT NULL DEFAULT '{}', stamina INTEGER NOT NULL DEFAULT 0,"
        " max_stamina INTEGER NOT NULL DEFAULT 0, pools_at INTEGER NOT NULL DEFAULT 0,"
        " last_train_at INTEGER NOT NULL DEFAULT 0, active_pet_id TEXT NOT NULL DEFAULT '',"
        " explored TEXT NOT NULL DEFAULT '{}', xp INTEGER NOT NULL DEFAULT 0,"
        " xp_to_next INTEGER NOT NULL DEFAULT 100, bank_gold INTEGER NOT NULL DEFAULT 0,"
        " last_kill_at INTEGER NOT NULL DEFAULT 0, kill_tokens REAL NOT NULL DEFAULT 20.0,"
        " resync_trade TEXT, PRIMARY KEY (user_id, slot));"
        "CREATE TABLE character_deletions (id INTEGER PRIMARY KEY AUTOINCREMENT, user_id INTEGER, slot INTEGER,"
        " class_id TEXT, name TEXT, level INTEGER, gold INTEGER NOT NULL DEFAULT 0, deleted_at INTEGER,"
        " snapshot TEXT);"
        "CREATE TABLE save_snapshots (id INTEGER PRIMARY KEY AUTOINCREMENT, user_id INTEGER, slot INTEGER,"
        " taken_at INTEGER NOT NULL DEFAULT 0, reason TEXT NOT NULL DEFAULT '', level INTEGER NOT NULL DEFAULT 1, gold INTEGER NOT NULL DEFAULT 0, items INTEGER NOT NULL DEFAULT 0, fingerprint TEXT NOT NULL DEFAULT '', snapshot TEXT NOT NULL DEFAULT '{}');"
        "CREATE TABLE consume_grants (id INTEGER PRIMARY KEY AUTOINCREMENT, user_id INTEGER, slot INTEGER, item_id TEXT,"
        " target TEXT NOT NULL DEFAULT '', amount INTEGER NOT NULL DEFAULT 0, at INTEGER);"
        "CREATE TABLE parties (id INTEGER PRIMARY KEY AUTOINCREMENT, created_at INTEGER);"
        "CREATE TABLE party_members (user_id INTEGER PRIMARY KEY, party_id INTEGER, is_leader INTEGER DEFAULT 0,"
        " joined_at INTEGER);"
        "CREATE TABLE party_invites (user_id INTEGER, from_id INTEGER, created_at INTEGER, PRIMARY KEY (user_id, from_id));"
        "CREATE TABLE sessions (user_id INTEGER, last_seen_at INTEGER, expires_at INTEGER NOT NULL DEFAULT 0,"
        " token_hash TEXT, confirmed_at INTEGER NOT NULL DEFAULT 0, confirm_misses INTEGER NOT NULL DEFAULT 0);"
        "CREATE TABLE guilds (id INTEGER PRIMARY KEY, name TEXT, folded TEXT UNIQUE, founded_by TEXT, created_at INTEGER);"
        "CREATE TABLE guild_members (user_id INTEGER PRIMARY KEY, guild_id INTEGER, rank TEXT, joined_at INTEGER);"
        "CREATE TABLE guild_invites (guild_id INTEGER, user_id INTEGER, invited_by TEXT, created_at INTEGER,"
        " UNIQUE (guild_id, user_id));"
        "CREATE TABLE guild_events (id INTEGER PRIMARY KEY AUTOINCREMENT, guild_id INTEGER, at INTEGER, kind TEXT,"
        " actor TEXT, target TEXT, detail TEXT);"
        "CREATE TABLE carry_items (user_id INTEGER, slot INTEGER, position INTEGER, item_id TEXT, quantity INTEGER,"
        " PRIMARY KEY (user_id, slot, position));"
        "CREATE TABLE skills (user_id INTEGER, slot INTEGER, skill_id TEXT, level INTEGER, xp INTEGER,"
        " PRIMARY KEY (user_id, slot, skill_id));"
        "CREATE TABLE loot_bags (bag_id TEXT PRIMARY KEY, user_id INTEGER, slot INTEGER, enemy_id TEXT, created_at INTEGER);"
        "CREATE TABLE loot_bag_items (bag_id TEXT, position INTEGER, item_id TEXT, quantity INTEGER);"
        "CREATE TABLE loot_chest_items (user_id INTEGER, slot INTEGER, game TEXT, position INTEGER, item_id TEXT,"
        " quantity INTEGER, PRIMARY KEY (user_id, slot, game, position));"
        "CREATE TABLE kill_tally (user_id INTEGER, slot INTEGER, enemy_id TEXT, kills INTEGER, first_at INTEGER,"
        " last_at INTEGER, PRIMARY KEY (user_id, slot, enemy_id));"
        "CREATE TABLE friends (requester_id INTEGER, addressee_id INTEGER, state TEXT DEFAULT 'pending',"
        " created_at INTEGER, decided_at INTEGER);"
        "CREATE TABLE trades (trade_id TEXT PRIMARY KEY, a_user INTEGER, a_slot INTEGER, a_gold INTEGER NOT NULL DEFAULT 0,"
        " a_confirmed INTEGER NOT NULL DEFAULT 0, b_user INTEGER, b_slot INTEGER, b_gold INTEGER NOT NULL DEFAULT 0,"
        " b_confirmed INTEGER NOT NULL DEFAULT 0, state TEXT NOT NULL DEFAULT 'open', created_at INTEGER, updated_at INTEGER,"
        " revision INTEGER NOT NULL DEFAULT 0, a_tax INTEGER NOT NULL DEFAULT 0, b_tax INTEGER NOT NULL DEFAULT 0);"
        "CREATE TABLE trade_items (trade_id TEXT, side TEXT, item_id TEXT, quantity INTEGER,"
        " PRIMARY KEY (trade_id, side, item_id));"
        "CREATE TABLE trade_holds (id INTEGER PRIMARY KEY AUTOINCREMENT, user_id INTEGER, item_id TEXT, created_at INTEGER,"
        " held_until INTEGER);"
        "CREATE TABLE bank_items (user_id INTEGER, position INTEGER, item_id TEXT, quantity INTEGER,"
        " PRIMARY KEY (user_id, position));"
        "CREATE TABLE gold_ledger (id INTEGER PRIMARY KEY AUTOINCREMENT, at INTEGER, user_id INTEGER, slot INTEGER,"
        " delta INTEGER, reason TEXT, detail TEXT NOT NULL DEFAULT '');"
        "CREATE TABLE lusion_ledger (id INTEGER PRIMARY KEY AUTOINCREMENT, at INTEGER, user_id INTEGER, slot INTEGER,"
        " delta INTEGER, reason TEXT, detail TEXT NOT NULL DEFAULT '');"
        "CREATE TABLE staff_actions (id INTEGER PRIMARY KEY AUTOINCREMENT, actor_id INTEGER, actor_name TEXT,"
        " action TEXT, target_id INTEGER, target_name TEXT, detail TEXT, created_at INTEGER);"
        "CREATE TABLE login_attempts (username TEXT, ok INTEGER, reason TEXT, ip TEXT, at INTEGER);"
        "CREATE TABLE accounts (user_id INTEGER PRIMARY KEY, lusions INTEGER NOT NULL DEFAULT 0,"
        " bank_gold INTEGER NOT NULL DEFAULT 0, score INTEGER NOT NULL DEFAULT 0);"
        "CREATE TABLE world_ticks (tick INTEGER PRIMARY KEY, element INTEGER NOT NULL, started_at INTEGER NOT NULL,"
        " ends_at INTEGER NOT NULL, chosen_by TEXT NOT NULL DEFAULT '');"
        "CREATE TABLE kill_reports (id INTEGER PRIMARY KEY AUTOINCREMENT, user_id INTEGER, slot INTEGER, enemy_id TEXT,"
        " xp INTEGER NOT NULL DEFAULT 0, attack_xp INTEGER NOT NULL DEFAULT 0, level_at INTEGER NOT NULL DEFAULT 0,"
        " at INTEGER);"
        "CREATE TABLE combat_kills (id INTEGER PRIMARY KEY AUTOINCREMENT, at INTEGER, area TEXT NOT NULL DEFAULT 'field',"
        " enemy_id TEXT, user_id INTEGER, slot INTEGER NOT NULL DEFAULT -1, verdict TEXT);"
        "CREATE TABLE kill_receipts (combat_kill_id INTEGER PRIMARY KEY, user_id INTEGER, slot INTEGER, at INTEGER);"
        "CREATE TABLE presence_tickets (token_hash TEXT PRIMARY KEY, session_hash TEXT NOT NULL, user_id INTEGER NOT NULL,"
        " slot INTEGER NOT NULL, identity TEXT NOT NULL, issued_at INTEGER NOT NULL, expires_at INTEGER NOT NULL);"
        "CREATE TABLE server_settings (key TEXT PRIMARY KEY, value TEXT NOT NULL, updated_by TEXT NOT NULL DEFAULT '',"
        " updated_at INTEGER NOT NULL DEFAULT 0);"
        "CREATE TABLE owner_gifts (id INTEGER PRIMARY KEY AUTOINCREMENT, at INTEGER NOT NULL, actor_id INTEGER, actor_name TEXT NOT NULL, user_id INTEGER, username TEXT NOT NULL, slot INTEGER, kind TEXT NOT NULL, item_id TEXT NOT NULL DEFAULT '', quantity INTEGER NOT NULL, gold INTEGER NOT NULL DEFAULT 0, lusions INTEGER NOT NULL DEFAULT 0, value INTEGER NOT NULL DEFAULT 0, sells_for INTEGER NOT NULL DEFAULT 0, source TEXT NOT NULL);"
        "CREATE TABLE pending_teleports (id INTEGER NOT NULL, user_id INTEGER PRIMARY KEY, area TEXT NOT NULL, x REAL NOT NULL DEFAULT 0, y REAL NOT NULL DEFAULT 0, slot_index INTEGER NOT NULL DEFAULT 0, group_size INTEGER NOT NULL DEFAULT 1, issued_by TEXT NOT NULL DEFAULT '', issued_at INTEGER NOT NULL);"
        "CREATE TABLE auth_codes (user_id INTEGER, purpose TEXT, code_hash TEXT, target TEXT, expires_at INTEGER, attempts INTEGER NOT NULL DEFAULT 0, created_at INTEGER, PRIMARY KEY (user_id, purpose));"
        "CREATE TABLE trusted_devices (token_hash TEXT PRIMARY KEY, user_id INTEGER, role TEXT, created_at INTEGER, last_used_at INTEGER, expires_at INTEGER);"
        "CREATE TABLE food_buffs (user_id INTEGER, slot INTEGER, item_id TEXT, kind TEXT, amount INTEGER,"
        " ends_at INTEGER, PRIMARY KEY (user_id, slot));"
        "CREATE TABLE smith_ranks (user_id INTEGER, slot INTEGER, rank INTEGER, earned_at INTEGER,"
        " PRIMARY KEY (user_id, slot, rank));"
        "CREATE UNIQUE INDEX bare_users_name ON users(username);")
    now = int(time.time())
    for user in USERS.values():
        conn.execute("INSERT INTO users (id, username, role, created_at) VALUES (?, ?, ?, ?)",
                     (user["id"], user["username"], user["role"], now - 3600))
    conn.execute("INSERT INTO saves (user_id, slot, class_id, level, area, updated_at) VALUES (2, 0, 'warrior', 4, 'field', ?)",
                 (now,))
    for user_id, slot, enemy, kills in ((2, 0, "slime", 5), (2, 1, "slime", 2), (3, 0, "slime", 6), (2, 0, "bat", 1)):
        conn.execute("INSERT INTO kill_tally VALUES (?, ?, ?, ?, ?, ?)", (user_id, slot, enemy, kills, now - 600, now))
    conn.commit()
    conn.close()

    app = Flask("bare_" + name)
    said = []
    logged = []

    def get_db():
        if "db" not in g:
            g.db = sqlite3.connect(path)
            g.db.row_factory = sqlite3.Row
        return g.db

    app.config["world_db"] = get_db

    @app.teardown_appcontext
    def close_db(_error):
        db = g.pop("db", None)
        if db is not None:
            db.close()

    playerstats.register(app, require_auth=require_auth, require_owner=require_owner, get_db=get_db,
                         left_out_names=lambda: (OWNER,))
    events.register(app, require_auth=require_auth, require_owner=require_owner,
                    require_fresh_password=require_fresh_password, get_db=get_db,
                    announce=lambda body, by="": said.append(body), log_action=logged.append,
                    clean_text=lambda raw, limit: str(raw).strip()[:limit], lands=LANDS,
                    left_out_names=lambda: (OWNER,))
    insights.register(app, require_auth=require_auth, require_owner=require_owner, get_db=get_db, lands=LANDS,
                      element_of=lambda _enemy: 0, left_out_names=lambda: (OWNER,),
                      next_stir=lambda _db: {"element": 3, "name": "ice", "at": 0, "reason": "Ice: handed in."})
    killrecord.register(app, require_auth=require_auth, get_db=get_db,
                        parse_slot=lambda raw: int(raw) if str(raw) in ("0", "1", "2", "3") else None,
                        max_slot=3, since=lambda: 1234)

    def find_user(name):
        return next((u for u in USERS.values() if u["username"].casefold() == name.casefold()), None)

    friends.register(app, require_auth=require_auth, get_db=get_db, find_user=find_user,
                     bad_request=lambda message: ({"error": "Bad Request", "message": message}, 400),
                     # bo ignores ann.
                     ignores=lambda _db, a, b: (a, b) == (3, 2),
                     presence=lambda _db, ids: {2: int(time.time())} if 2 in ids else {},
                     person=lambda row, seen, now: {"username": row["username"], "online": 2 in seen and row["id"] == 2},
                     limits=lambda: (100, 1))

    # gathering/: the grants are app.py's, so here they are four-cell stand-ins
    # over this database - writing without committing, as app.py's do, so a
    # refusal after a take leaves nothing behind.
    def carried(user_id, slot):
        return {int(r["position"]): (r["item_id"], int(r["quantity"])) for r in get_db().execute(
            "SELECT position, item_id, quantity FROM carry_items WHERE user_id = ? AND slot = ?", (user_id, slot))}

    def take(user_id, slot, item_id, quantity):
        cells = [(p, q) for p, (i, q) in sorted(carried(user_id, slot).items()) if i == item_id]
        if sum(q for _p, q in cells) < quantity:
            return False
        for position, have in cells:
            gone = min(have, quantity)
            quantity -= gone
            get_db().execute("UPDATE carry_items SET quantity = quantity - ? WHERE user_id = ? AND slot = ? AND position = ?",
                             (gone, user_id, slot, position))
        get_db().execute("DELETE FROM carry_items WHERE quantity <= 0")
        return True

    def add(user_id, slot, item_id, quantity):
        free = [p for p in range(GATHER_CELLS) if p not in carried(user_id, slot)]
        if not free:
            return None
        get_db().execute("INSERT INTO carry_items VALUES (?, ?, ?, ?, ?)", (user_id, slot, free[0], item_id, quantity))
        return [free[0]]

    def skills_of(user_id, slot):
        return {r["skill_id"]: {"level": int(r["level"]), "xp": int(r["xp"])} for r in get_db().execute(
            "SELECT skill_id, level, xp FROM skills WHERE user_id = ? AND slot = ?", (user_id, slot))}

    def grant(user_id, slot, skill_id, gained):
        had = skills_of(user_id, slot).get(skill_id, {"level": 1, "xp": 0})
        xp = had["xp"] + int(gained)
        level = 1 + xp // 100
        get_db().execute("DELETE FROM skills WHERE user_id = ? AND slot = ? AND skill_id = ?", (user_id, slot, skill_id))
        get_db().execute("INSERT INTO skills VALUES (?, ?, ?, ?, ?)", (user_id, slot, skill_id, level, xp))
        return level, xp, level - had["level"]

    def roll_catch(rod_tier, level):
        rolled.append((rod_tier, level))
        return {"item_id": "rawmudfish", "quantity": 1, "xp": 150}

    def roll_cook(item_id, level):
        if item_id == "rawshark":
            return {"ok": False, "reason": "level", "needs": 40}
        if item_id != "rawmudfish":
            return {"ok": False, "reason": "recipe"}
        return {"ok": True, "burnt": False, "output": "cookedmudfish", "xp": 30}

    rolled = app.config.setdefault("rolled", [])
    gathering.register(app, require_auth=require_auth, get_db=get_db,
                       parse_slot=lambda raw: int(raw) if str(raw) in ("0", "1", "2", "3") else None, max_slot=3,
                       bad_request=lambda message: ({"error": "Bad Request", "message": message}, 400),
                       slot_exists=lambda user_id, slot: get_db().execute(
                           "SELECT 1 FROM saves WHERE user_id = ? AND slot = ?", (user_id, slot)).fetchone() is not None,
                       item_row={"bronzefishingrod": {"tier": 2}, "lugworm": {"tier": 1, "bait_rolls": 2}}.get,
                       roll_catch=roll_catch, roll_cook=roll_cook,
                       skills_of=skills_of, take_from_backpack=take, add_to_backpack=add, grant_skill_xp=grant,
                       status_of=lambda user_id, slot: {"slot": slot},
                       inventory_of=lambda user_id, slot: [{"position": p, "item_id": i, "quantity": q}
                                                           for p, (i, q) in sorted(carried(user_id, slot).items())],
                       bag_cells=GATHER_CELLS)

    # loot/: the money and the backpack are app.py's, so here the ledgers are
    # lists on the app (what was minted, and why), the lusions a total, and
    # the backpack the same four cells.
    minted = app.config.setdefault("minted", {"gold": [], "lusions": [], "holds": []})

    def gold_delta(_db, user_id, slot, delta, reason, _detail=""):
        minted["gold"].append((user_id, slot, delta, reason))

    def lusion_delta(_db, user_id, slot, delta, reason, _detail=""):
        minted["lusions"].append((user_id, slot, delta, reason))

    def parse_stat(raw):
        return raw if isinstance(raw, int) and not isinstance(raw, bool) and raw >= 0 else None

    app.config["loot"] = loot.register(app, require_auth=require_auth, get_db=get_db,
                  bad_request=lambda message: ({"error": "Bad Request", "message": message}, 400),
                  parse_stat=parse_stat,
                  item_row={"smallhealthpotion": {"type_name": "CONSUMABLE", "stackable": True, "max_stack": 20},
                            "silvercoin": {"type_name": "CURRENCY", "stackable": True, "max_stack": 9999},
                            "petmage": {"type_name": "PET"}}.get,
                  owns_item=lambda user_id, slot, item_id: any(i == item_id for i, _q in carried(user_id, slot).values()),
                  lusions_item_id="lusions", dupe_pet_lusions=lambda: 20,
                  gold_item_value=lambda item_id: {"silvercoin": 50}.get(item_id, 0),
                  gold_delta=gold_delta, lusion_delta=lusion_delta,
                  ensure_account=lambda user_id: {"lusions": sum(d for u, _s, d, _r in minted["lusions"] if u == user_id)},
                  add_to_backpack=add,
                  place_trade_hold=lambda _db, user_id, item_id, quantity: minted["holds"].append((user_id, item_id, quantity)),
                  status_of=lambda user_id, slot: {"slot": slot},
                  inventory_of=lambda user_id, slot: [{"position": p, "item_id": i, "quantity": q}
                                                      for p, (i, q) in sorted(carried(user_id, slot).items())],
                  bag_cells=GATHER_CELLS,
                  loot_rank=lambda item_id: {"petmage": 0, "silvercoin": 2}.get(item_id, 1))

    # guilds/: the purse and the bank are a column and a dict here, through
    # ledgers that list what was burned and why; the moderation log is a list
    # of its own; staff are the owner alone.
    bank = app.config.setdefault("bank", {})
    staff_log = app.config.setdefault("staff_log", [])

    class Short(Exception):
        pass

    def purse_delta(db, user_id, slot, delta, reason, _detail=""):
        have = db.execute("SELECT gold FROM saves WHERE user_id = ? AND slot = ?", (user_id, slot)).fetchone()[0]
        if have + delta < 0:
            raise Short()
        db.execute("UPDATE saves SET gold = ? WHERE user_id = ? AND slot = ?", (have + delta, user_id, slot))
        minted["gold"].append((user_id, slot, delta, reason))
        return have + delta

    def bank_delta(_db, user_id, delta, reason, _detail=""):
        if bank.get(user_id, 0) + delta < 0:
            raise Short()
        bank[user_id] = bank.get(user_id, 0) + delta
        minted["gold"].append((user_id, "bank", delta, reason))
        return bank[user_id]

    def owner_only(_minimum):
        def decorator(view):
            def wrapped(*args, **kwargs):
                if g.user["username"] != OWNER:
                    return {"error": "Not Found", "message": "The requested URL was not found on the server."}, 404
                return view(*args, **kwargs)
            wrapped.__name__ = view.__name__
            return wrapped
        return decorator

    guilds.register(app, require_auth=require_auth, require_role=owner_only, get_db=get_db,
                    bad_request=lambda message: ({"error": "Bad Request", "message": message}, 400),
                    parse_slot=lambda raw: int(raw) if str(raw) in ("0", "1", "2", "3") else None,
                    find_user=find_user, ensure_account=lambda user_id: {"bank_gold": bank.get(user_id, 0)},
                    gold_delta=purse_delta, bank_gold_delta=bank_delta, insufficient_gold=Short,
                    log_staff_action=lambda user, action, target, detail="": staff_log.append(
                        "%s %s %s: %s" % (user["username"], action, target, detail)),
                    has_owner_powers=lambda name: name == OWNER,
                    role_for=lambda row: row["role"], name_hue_of=lambda row: row["name_hue"],
                    # The character an account plays: its lowest slot, for any
                    # account seen within the window - the two ? are app.py's.
                    playing_slot_sql="(SELECT MIN(slot) FROM saves s2 WHERE s2.user_id = {user} AND ? < ?)",
                    online_window=45)

    # parties/: the relay is a stand-in that counts how often it is asked; the
    # TURN key comes from app.config, so a check can take it away.
    relay = app.config.setdefault("relay", {"mode": "relay", "asked": 0})

    def turn_fetch(_key_id, _token, ttl):
        relay["asked"] += 1
        relay["ttl"] = ttl
        return [{"urls": ["stun:stun.example.com:3478", "stun:stun.example.com:53"]},
                {"urls": ["turn:turn.example.com:3478?transport=udp"], "username": "u", "credential": "c"}]

    import threading
    parties.register(app, require_auth=require_auth, get_db=get_db,
                     bad_request=lambda message: ({"error": "Bad Request", "message": message}, 400),
                     find_user=find_user,
                     # bo ignores ann, as for friends.
                     ignores=lambda _db, a, b: (a, b) == (3, 2),
                     playing_slot_sql="(SELECT MIN(slot) FROM saves s2 WHERE s2.user_id = {user} AND ? < ?)",
                     online_window=45,
                     voice_settings=lambda: (relay["mode"], "keyid", "token") if relay["mode"] else ("", "", ""),
                     turn_fetch=turn_fetch, voice_issued={}, voice_asks={}, voice_lock=threading.Lock())

    # chat/: staff are the owner alone, as for guilds; who is muted, the ignore
    # limit and the kept tail are app.config's, so a check can change them; a
    # linked picture is a stand-in fetch handing back a small PNG it makes.
    talk = app.config.setdefault("talk", {"muted": set(), "ignore_limit": 200, "keep": 3, "fetched": []})

    def no_write_lock(view):
        view._elusion_no_write_lock = True
        return view

    def fetch_image(url):
        talk["fetched"].append(url)
        if not chat.services.PILLOW_AVAILABLE:
            return None, "no Pillow here"
        import io
        buffer = io.BytesIO()
        chat.services.Image.new("RGBA", (4, 3), (200, 40, 40, 255)).save(buffer, format="PNG")
        return buffer.getvalue(), None

    app.config["chat"] = chat.register(
        app, require_auth=require_auth, require_role=owner_only, no_write_lock=no_write_lock, get_db=get_db,
        bad_request=lambda message: ({"error": "Bad Request", "message": message}, 400), find_user=find_user,
        clean_text=lambda raw, limit: " ".join(str(raw or "").split())[:limit],
        role_for=lambda row: row["role"], guild_tag=lambda name: name.upper(),
        name_hue_of=lambda row: row["name_hue"] if "name_hue" in row.keys() else None,
        role_at_least=lambda row, _rank: row["username"] == OWNER,
        can_act_on=lambda actor, _target: actor["username"] == OWNER,
        has_owner_powers=lambda name: name == OWNER,
        log_staff_action=lambda user, action, target, target_id=0, detail="": staff_log.append(
            "%s %s %s: %s" % (user["username"], action, target, detail)),
        mute_state=lambda row: ({"until": 1, "seconds_left": 60, "reason": "a test"}
                                if row["username"] in talk["muted"] else None),
        describe_mute=lambda state: "Muted: %s" % state["reason"],
        friend_ids=lambda _db, _user_id: set(),
        guild_membership=lambda user_id: guilds.membership(get_db(), user_id),
        party_membership=parties.membership,
        keep_per_channel=lambda: talk["keep"], ignore_limit=lambda: talk["ignore_limit"],
        fetch_image=fetch_image)

    # trade/: the catalogue is a stand-in with three things in it and a tenth
    # for the kingdom; the gold ledger writes the purse AND gold_ledger, as
    # app.py's does, so the board below reads what a trade burned. Everybody
    # is online but the owner; the switch is app.config's.
    app.config["trading"] = True
    took = app.config.setdefault("took", [])
    resynced = app.config.setdefault("resynced", [])

    def ledger_delta(db, user_id, slot, delta, reason, detail=""):
        db.execute("UPDATE saves SET gold = gold + ? WHERE user_id = ? AND slot = ?", (delta, user_id, slot))
        db.execute("INSERT INTO gold_ledger (at, user_id, slot, delta, reason, detail) VALUES (?, ?, ?, ?, ?, ?)",
                   (int(time.time()), user_id, slot, delta, reason, detail))

    def take_for_trade(user_id, slot, item_id, quantity, keys_last=False):
        took.append(keys_last)
        return take(user_id, slot, item_id, quantity)

    def moderation_target(payload):
        found = find_user(str(payload.get("username", "")))
        if found is None:
            return None, ({"error": "Not Found", "message": "No such account."}, 404)
        return found, None

    def query_int(name, default, low, high):
        raw = request.args.get(name)
        if raw is None:
            return default
        try:
            value = int(raw)
        except ValueError:
            return None
        return value if low <= value <= high else None

    def playing_slot(db, user_id):
        row = db.execute("SELECT MIN(slot) AS slot FROM saves WHERE user_id = ?", (user_id,)).fetchone()
        return None if row["slot"] is None else int(row["slot"])

    trade.register(app, require_auth=require_auth, require_role=owner_only, get_db=get_db,
                   bad_request=lambda message: ({"error": "Bad Request", "message": message}, 400),
                   parse_slot=lambda raw: int(raw) if str(raw) in ("0", "1", "2", "3") else None, max_slot=3,
                   slot_exists=lambda user_id, slot: get_db().execute(
                       "SELECT 1 FROM saves WHERE user_id = ? AND slot = ?", (user_id, slot)).fetchone() is not None,
                   # bo ignores ann, as for friends and parties.
                   ignores=lambda _db, a, b: (a, b) == (3, 2),
                   presence_for=lambda _db, ids: {i: int(time.time()) for i in ids if i != 1}, online_window=45,
                   playing_slot=playing_slot, trades_enabled=lambda: app.config["trading"],
                   take_from_backpack=take_for_trade, add_to_backpack=add, gold_delta=ledger_delta,
                   inventory_of=lambda user_id, slot: [{"position": p, "item_id": i, "quantity": q}
                                                       for p, (i, q) in sorted(carried(user_id, slot).items())],
                   mark_resync=lambda _db, row: resynced.append(row["trade_id"]),
                   take_resync=lambda _db, _user_id: None,
                   name_hue_of=lambda row: row["name_hue"], moderation_target=moderation_target,
                   query_int=query_int, staff_page=(50, 200), catalogue=TradeCatalogue)

    # kingdom/: the board, over the same ledgers; register() hands back the
    # snapshot's cache_clear(). A gift to the crown (0.74.0) goes through a
    # ledger that writes the purse and gold_ledger, refuses to go below zero
    # and answers with the balance, as app.py's gold_delta() does; the titles
    # and the smallest gift are the KingdomCatalogue's.
    def crown_delta(db, user_id, slot, delta, reason, detail=""):
        have = db.execute("SELECT gold FROM saves WHERE user_id = ? AND slot = ?", (user_id, slot)).fetchone()[0]
        if have + delta < 0:
            raise ValueError("below zero")
        ledger_delta(db, user_id, slot, delta, reason, detail)
        return have + delta

    app.config["kingdom"] = kingdom.register(app, require_auth=require_auth, get_db=get_db,
                                             guild_tag=lambda name: name.upper(),
                                             bad_request=lambda message: ({"error": "Bad Request", "message": message}, 400),
                                             parse_slot=lambda raw: int(raw) if str(raw) in ("0", "1", "2", "3") else None,
                                             max_slot=3, catalogue=KingdomCatalogue, gold_delta=crown_delta)

    # world/: the settings row is a dict on the app, the world's voice a list
    # of its own (the events' announcer is P-3's), the moderation log the one
    # above. Monster "e1".."e7" is of land 1..7. The events and the insights
    # are app.config's, None until a check hands one in - asked on every use.
    stored = app.config.setdefault("settings", {})
    world_said = app.config.setdefault("world_said", [])
    app.config["world_events"] = None
    app.config["world_insights"] = None
    app.config["world"] = world.register(
        app, require_auth=require_auth, require_owner=require_owner, require_fresh_password=require_fresh_password,
        get_db=get_db, bad_request=lambda message: ({"error": "Bad Request", "message": message}, 400),
        get_setting=stored.get, set_setting=lambda key, value, by="": stored.__setitem__(key, value),
        announce=lambda body, by="": world_said.append(body),
        log_staff_action=lambda user, action, target, target_id=0, detail="": staff_log.append(
            "%s %s %s: %s" % (user["username"], action, target, detail)),
        element_of=lambda enemy_id: int(enemy_id[1:]) if re.fullmatch(r"e[1-7]", enemy_id) else 0,
        events=lambda: app.config["world_events"], insights=lambda: app.config["world_insights"])

    # moderation/: the accounts are the database's rows; boss is staff, and how
    # far up is app.config's ("boss_rank"), so a check can make him a mod. Who
    # may read a line is chat/'s own answer, handed back above. The three
    # tunables are app.config's, asked on every use.
    app.config["boss_rank"] = "owner"
    limits = app.config.setdefault("report_limits", {"per_hour": 20, "per_card": 10, "mod_mute": 24 * 60})

    def account(name):
        return get_db().execute("SELECT * FROM users WHERE username = ?", (name,)).fetchone()

    def rank_of(row):
        return app.config["boss_rank"] if row["username"] == OWNER else row["role"]

    def outranks(actor, target):
        return RANKS.index(rank_of(actor)) > RANKS.index(rank_of(target))

    def within_reach(payload):
        name = str(payload.get("username", "")).strip()
        if not name:
            return None, ({"error": "Bad Request", "message": "username is required"}, 400)
        row = account(name)
        if row is None or not outranks(g.user, row):
            return None, ({"error": "Not Found", "message": "No such account."}, 404)
        return row, None

    moderation.register(
        app, require_auth=require_auth, require_role=owner_only, require_fresh_password=require_fresh_password,
        get_db=get_db, bad_request=lambda message: ({"error": "Bad Request", "message": message}, 400),
        parse_stat=parse_stat, moderation_target=within_reach, find_user=account, can_act_on=outranks,
        role_for=rank_of, role_at_least=lambda row, rank: RANKS.index(rank_of(row)) >= RANKS.index(rank),
        roles=RANKS, settable_roles=("player", "mod", "dev"),
        log_staff_action=lambda user, action, target, target_id=0, detail="": staff_log.append(
            "%s %s %s: %s" % (user["username"], action, target, detail)),
        can_read_row=lambda db, user_id, row: app.config["chat"].can_read_row(db, user_id, row),
        wait_words=lambda seconds: "%d minutes" % (seconds // 60), default_channel="world",
        reports_per_hour=lambda: limits["per_hour"], report_lines_per_player=lambda: limits["per_card"],
        mute_max_minutes_mod=lambda: limits["mod_mute"])

    # staffdesk/: the moderation log is the database's staff_actions, written
    # by a stand-in for app.py's log_staff_action(); role_for() as SQL knows
    # the owner by name and the rest by their column.
    def write_log(user, action, target, target_id=None, detail=""):
        get_db().execute("INSERT INTO staff_actions (actor_id, actor_name, action, target_id, target_name, detail,"
                         " created_at) VALUES (?, ?, ?, ?, ?, ?, ?)",
                         (user["id"], user["username"], action, target_id, target, detail, int(time.time())))

    def rank_sql(alias):
        return ("(CASE WHEN {a}.id IS NULL THEN NULL WHEN {a}.username = ? THEN 4 WHEN {a}.role = 'mod' THEN 1"
                " WHEN {a}.role = 'dev' THEN 2 ELSE 0 END)".format(a=alias), [OWNER])

    app.config["staffdesk"] = staffdesk.register(
        app, require_auth=require_auth, require_role=owner_only, get_db=get_db,
        bad_request=lambda message: ({"error": "Bad Request", "message": message}, 400), query_int=query_int,
        moderation_target=within_reach, can_act_on=outranks, role_for=rank_of, rank_sql=rank_sql, roles=RANKS,
        default_role="player",
        ban_state=lambda row: {"reason": row["ban_reason"]} if row["is_banned"] else None,
        mute_state=lambda row, now=None: ({"until": row["chat_muted_until"]}
                                          if row["chat_muted_until"] > (now or time.time()) else None),
        log_staff_action=write_log, online_window=45, playing_slot=playing_slot,
        linked_accounts=lambda _db, user_id: ([{"username": "bo", "strength": "strong"}], False),
        crowded_at=6, row_int=lambda row, column: int(row[column] or 0) if column in row.keys() else 0)

    # equipment/ and consuming/: the bag is the same four cells; the catalogue
    # is a stand-in that knows a robe, a sword, a crown that needs level 9, and
    # the potions; a character's maxima are 100 hp, and 20 more in the robe.
    def take_from(user_id, slot, item_id, quantity, prefer=None):
        app.config.setdefault("preferred", []).append(prefer)
        return take(user_id, slot, item_id, quantity)

    def maxima(row):
        worn = row["equipment"]
        return {"max_hp": 120 if "cobaltrobe" in worn else 100, "max_mana": 50, "max_stamina": 30}

    cell = lambda payload, capacity: (payload.get("position"), None)  # noqa: E731
    equipment.register(
        app, require_auth=require_auth, get_db=get_db,
        bad_request=lambda message: ({"error": "Bad Request", "message": message}, 400),
        parse_slot=lambda raw: int(raw) if str(raw) in ("0", "1", "2", "3") else None, max_slot=3,
        parse_cell=cell, carry_capacity=GATHER_CELLS, equip_slots=("chest", "head", "weapon"),
        catalogue=GearCatalogue, derived_stats=maxima, take_from_backpack=take_from, add_to_backpack=add,
        inventory_of=lambda user_id, slot: [{"position": p, "item_id": i, "quantity": q}
                                            for p, (i, q) in sorted(carried(user_id, slot).items())])
    # THE ONE WRITER OF A REFILL'S NOTE is status/'s, handed back by its
    # register() below: consuming/, death/, kill/ and ownertools/ are handed
    # it as app.py hands it, each through a tag of its own so a check sees
    # whose rows went through it - asked for at the call, since status/ is
    # registered after the first two.
    app.config["refills"] = []

    def refill_for(caller):
        def note(db, user_id, slot, item_id, at, target="", amount=0):
            app.config["refills"].append((caller, item_id, target, amount))
            app.config["status"].note_refill(db, user_id, slot, item_id, at, target=target, amount=amount)
        return note

    consuming.register(
        app, require_auth=require_auth, get_db=get_db,
        bad_request=lambda message: ({"error": "Bad Request", "message": message}, 400),
        parse_slot=lambda raw: int(raw) if str(raw) in ("0", "1", "2", "3") else None, max_slot=3,
        parse_cell=cell, carry_capacity=GATHER_CELLS, catalogue=GearCatalogue,
        skills_of=lambda user_id, slot: {"cooking": {"level": 2, "xp": 0}}, valid_skills={"cooking"},
        take_from_backpack=take_from,
        inventory_of=lambda user_id, slot: [{"position": p, "item_id": i, "quantity": q}
                                            for p, (i, q) in sorted(carried(user_id, slot).items())],
        note_refill=refill_for("consuming"))

    # death/: the account row, the bank and the lusions are the accounts
    # table, and every burn writes its ledger, as app.py's do; the carried gold
    # goes through the same ledger_delta() trade's tax does.
    def ensure_account(user_id):
        get_db().execute("INSERT OR IGNORE INTO accounts (user_id) VALUES (?)", (user_id,))
        return get_db().execute("SELECT * FROM accounts WHERE user_id = ?", (user_id,)).fetchone()

    def bank_delta_ledger(db, user_id, delta, reason, detail=""):
        db.execute("UPDATE accounts SET bank_gold = bank_gold + ? WHERE user_id = ?", (delta, user_id))
        db.execute("INSERT INTO gold_ledger (at, user_id, slot, delta, reason, detail) VALUES (?, ?, NULL, ?, ?, ?)",
                   (int(time.time()), user_id, delta, reason, detail))

    def lusion_delta_ledger(db, user_id, slot, delta, reason, detail=""):
        db.execute("UPDATE accounts SET lusions = lusions + ? WHERE user_id = ?", (delta, user_id))
        db.execute("INSERT INTO lusion_ledger (at, user_id, slot, delta, reason, detail) VALUES (?, ?, ?, ?, ?, ?)",
                   (int(time.time()), user_id, slot, delta, reason, detail))

    def status_of(user_id, slot):
        row = get_db().execute("SELECT hp, max_hp, gold FROM saves WHERE user_id = ? AND slot = ?",
                               (user_id, slot)).fetchone()
        return {"hp": row["hp"], "max_hp": row["max_hp"], "gold": row["gold"]}

    death.register(
        app, require_auth=require_auth, get_db=get_db,
        bad_request=lambda message: ({"error": "Bad Request", "message": message}, 400),
        parse_slot=lambda raw: int(raw) if str(raw) in ("0", "1", "2", "3") else None, max_slot=3,
        ensure_account=ensure_account, catalogue=DeathCatalogue, derived_stats=maxima,
        gold_delta=ledger_delta, bank_gold_delta=bank_delta_ledger, lusion_delta=lusion_delta_ledger,
        lusion_gold_value=1000, revive_grant_id="__revive__", respawn_grant_id="__respawn__",
        status_of=status_of, note_refill=refill_for("death"),
        owns_item=lambda user_id, slot, item_id: carry_package.data.owns(get_db(), user_id, slot, item_id))

    # carry/: four bag cells and two keys. A cell is named the way app.py's
    # parse_grid_cell() does; the owners are app.config's, so a check can make
    # ann one; a trade's resync is app.config's too, handed out once and gone.
    # The pile's worth is ten gold a coin pile, one lusion a lusion; the money
    # goes through the same ledgers death's does.
    def grid_cell(payload, key, capacity):
        raw = payload.get(key)
        if isinstance(raw, int) and not isinstance(raw, bool) and 0 <= raw < capacity:
            return raw, None
        return None, ({"error": "Bad Request", "message": "%s must be an integer 0-%d" % (key, capacity - 1)}, 400)

    def item_named(payload):
        item_id = str(payload.get("item_id", "")).strip()
        if not item_id:
            return None, ({"error": "Bad Request", "message": "item_id must be 1-64 characters"}, 400)
        return item_id, None

    owners = app.config.setdefault("owners", {OWNER})
    trade_resyncs = app.config.setdefault("trade_resyncs", {})
    app.config["carry"] = carry_package.register(
        app, require_auth=require_auth, get_db=get_db,
        bad_request=lambda message: ({"error": "Bad Request", "message": message}, 400),
        parse_slot=lambda raw: int(raw) if str(raw) in ("0", "1", "2", "3") else None, max_slot=3,
        slot_exists=lambda user_id, slot: get_db().execute(
            "SELECT 1 FROM saves WHERE user_id = ? AND slot = ?", (user_id, slot)).fetchone() is not None,
        parse_grid_cell=grid_cell, parse_item_id=item_named, has_owner_powers=lambda name: name in owners,
        catalogue=CarryCatalogue, bag_cells=GATHER_CELLS, carry_cells=GATHER_CELLS + 2, quantity_ceiling=99,
        take_resync=lambda _db, user_id, slot: trade_resyncs.pop((user_id, slot), None),
        money_item_worth=lambda item_id: {"goldpile": ("gold", 10), "lusions": ("lusions", 1)}.get(item_id, (None, 0)),
        lusions_item_id=lambda: "lusions", ensure_account=ensure_account, gold_delta=ledger_delta,
        lusion_delta=lusion_delta_ledger, account_of=lambda user_id: dict(ensure_account(user_id)))
    carry = app.config["carry"]

    # skills/: a level every ten XP, five at most; cooking is the one skill
    # the client may still write here, so the write's clamp has something to
    # hold; training is two agility, five defense and one magic a second, ten
    # seconds a report at most, and a magic specialty that doubles it.
    app.config["skills_api"] = skills_package.register(
        app, require_auth=require_auth, get_db=get_db,
        bad_request=lambda message: ({"error": "Bad Request", "message": message}, 400),
        parse_slot=lambda raw: int(raw) if str(raw) in ("0", "1", "2", "3") else None, max_slot=3,
        parse_stat=parse_stat,
        slot_exists=lambda user_id, slot: get_db().execute(
            "SELECT 1 FROM saves WHERE user_id = ? AND slot = ?", (user_id, slot)).fetchone() is not None,
        has_owner_powers=lambda name: name in owners, catalogue=SkillCatalogue,
        valid_skills={"attack", "magic", "agility", "defense", "fishing", "cooking"},
        server_owned={"attack", "magic", "agility", "defense", "fishing"}, trainable=("agility", "defense", "magic"),
        max_level=5, max_xp=1000, max_train_seconds=10.0,
        max_train_xp_per_sec={"agility": 2.0, "defense": 5.0, "magic": 1.0},
        proficient_amount=lambda class_id, skill_id, raw: int(raw * (2 if skill_id == "magic" else 1)))

    # saves/: names are one line of at most the limit; the first level costs
    # 1250; the save history is a list on the app that keeps nothing; the
    # carry, the skills and whether a pet is held are the packages' above,
    # the open trade trade/'s own lookup, and an account keeps two deleted
    # characters.
    snapshots = app.config.setdefault("snapshots", [])
    saves_package.register(
        app, require_auth=require_auth, get_db=get_db,
        bad_request=lambda message: ({"error": "Bad Request", "message": message}, 400),
        parse_slot=lambda raw: int(raw) if str(raw) in ("0", "1", "2", "3") else None, max_slot=3,
        clean_text=lambda raw, limit: " ".join(str(raw or "").split())[:limit],
        owns_item=carry.owns_item, stored_json=lambda raw, fallback: json.loads(raw) if raw else fallback,
        derived_stats=lambda row, class_id=None, level=None: maxima(row), catalogue=SavesCatalogue,
        take_snapshot=lambda _db, user_id, slot, reason: snapshots.append((user_id, slot, reason)),
        status_of=lambda user_id, slot: status_of(user_id, slot) if get_db().execute(
            "SELECT 1 FROM saves WHERE user_id = ? AND slot = ?", (user_id, slot)).fetchone() else None,
        inventory_of=carry.inventory_of, skills_of=app.config["skills_api"].skills_of,
        find_open_trade=trade.data.find_open, gold_delta=ledger_delta, deletions_kept=2,
        delete_reason="character-deleted")

    # status/: a pool regenerates one point a second whatever its size; the
    # maxima are the ones equipment/ was handed; the healing tunables are
    # app.config's, asked on every check, so a check can turn the clamp off.
    heal = app.config.setdefault("heal", {"margin": 1.25, "clamp": 3.0, "enforced": True, "minimum": 2.0,
                                          "window": 30})
    app.config["status"] = status_package.register(
        app, require_auth=require_auth, get_db=get_db,
        bad_request=lambda message: ({"error": "Bad Request", "message": message}, 400),
        parse_slot=lambda raw: int(raw) if str(raw) in ("0", "1", "2", "3") else None, max_slot=3,
        parse_stat=parse_stat, stat_ceiling=1000, derived_stats=lambda row, class_id=None, level=None: maxima(row),
        catalogue=StatusCatalogue, heal_margin=lambda: heal["margin"], clamp_margin=lambda: heal["clamp"],
        clamp_enforced=lambda: heal["enforced"], minimum_elapsed=lambda: heal["minimum"],
        explain_window=lambda: heal["window"], refill_grants=("__revive__", "__respawn__", "__levelup__"))

    # shop/: one stall - potions at 10, a sword at 100 that rolls at the till;
    # it buys swords back at 50 and pebbles at 1. The bag and its cells are the
    # carry's own, as app.py hands them; the gold goes through the same ledger
    # as the rest and answers with the new balance, as app.py's does; a hold
    # is minted["holds"], as for loot.
    def till_delta(db, user_id, slot, delta, reason, detail=""):
        ledger_delta(db, user_id, slot, delta, reason, detail)
        return db.execute("SELECT gold FROM saves WHERE user_id = ? AND slot = ?", (user_id, slot)).fetchone()[0]

    shop_package.register(
        app, require_auth=require_auth, get_db=get_db,
        bad_request=lambda message: ({"error": "Bad Request", "message": message}, 400),
        parse_slot=lambda raw: int(raw) if str(raw) in ("0", "1", "2", "3") else None, max_slot=3,
        slot_exists=lambda user_id, slot: get_db().execute(
            "SELECT 1 FROM saves WHERE user_id = ? AND slot = ?", (user_id, slot)).fetchone() is not None,
        catalogue=ShopCatalogue, stack_limit=carry.stack_limit, add_to_backpack=carry.add_to_backpack,
        bag_cells=GATHER_CELLS,
        place_trade_hold=lambda _db, user_id, item_id, quantity: minted["holds"].append((user_id, item_id, quantity)),
        gold_delta=till_delta, inventory_of=carry.inventory_of, carry_request=carry.carry_request,
        parse_grid_cell=grid_cell, carry_cells=GATHER_CELLS + 2, grid_cells=carry.grid_cells,
        grid_rewrite=carry.grid_rewrite, resync=carry.resync)

    # larder/ (0.74.0): one recipe, a pie of two eggs and a flour at cooking
    # level 3, that burns when app.config says so; the bag is the carry's
    # own, the skill the skills' real grant, the vitals a stand-in.
    larder.register(
        app, require_auth=require_auth, get_db=get_db,
        bad_request=lambda message: ({"error": "Bad Request", "message": message}, 400),
        parse_slot=lambda raw: int(raw) if str(raw) in ("0", "1", "2", "3") else None, max_slot=3,
        slot_exists=lambda user_id, slot: get_db().execute(
            "SELECT 1 FROM saves WHERE user_id = ? AND slot = ?", (user_id, slot)).fetchone() is not None,
        catalogue=LarderCatalogue(app.config), skills_of=app.config["skills_api"].skills_of,
        take_from_backpack=carry.take_from_backpack, add_to_backpack=carry.add_to_backpack,
        grant_skill_xp=app.config["skills_api"].grant_xp, status_of=lambda user_id, slot: {"slot": slot},
        inventory_of=carry.inventory_of, bag_cells=GATHER_CELLS)

    # smith/ (0.74.0): a tier 2 sword the smith tempers for two ores and a
    # tenth of its worth, and one rank, the Journeyman, at level 3 for an ore
    # and 100 gold - both times the owner's numbers in app.config["rules"].
    # The gold goes through the kingdom's crown_delta(), the bag is the
    # carry's own, and a moved trade hold is written down in minted["holds"].
    app.config["rules"] = {}
    smith_package.register(
        app, require_auth=require_auth, get_db=get_db,
        bad_request=lambda message: ({"error": "Bad Request", "message": message}, 400),
        parse_slot=lambda raw: int(raw) if str(raw) in ("0", "1", "2", "3") else None, max_slot=3,
        catalogue=SmithCatalogue, rule=lambda _db, key: app.config["rules"].get(key, 1.0),
        gold_delta=crown_delta, take_from_backpack=carry.take_from_backpack, inventory_of=carry.inventory_of,
        carry_request=carry.carry_request, parse_grid_cell=grid_cell, carry_cells=GATHER_CELLS + 2,
        grid_cells=carry.grid_cells, grid_rewrite=carry.grid_rewrite, resync=carry.resync,
        move_trade_hold=lambda _db, user_id, old_id, new_id: minted["holds"].append(("moved", user_id, old_id, new_id)))

    # players/: who is around. The character an account plays is its lowest
    # slot, as for trade and the staff desk, and its area that save's; a rank
    # is the column, and an account with none is a "wanderer", so the default
    # is seen to be the one handed in; a guild's tag is its name in capitals;
    # PvP is app.config's, asked on every call. A token's hash is "h:" and the
    # token, and the bearer token is named for its account. The socket's
    # settings are handed in as app.py hands them, read once.
    app.config["pvp"] = False

    def area_played(db, user_id):
        slot = playing_slot(db, user_id)
        if slot is None:
            return ""
        return db.execute("SELECT area FROM saves WHERE user_id = ? AND slot = ?", (user_id, slot)).fetchone()[0] or ""

    def guild_of_account(db, user_id):
        row = db.execute("SELECT gl.name FROM guild_members m JOIN guilds gl ON gl.id = m.guild_id"
                         " WHERE m.user_id = ?", (user_id,)).fetchone()
        return {"guild": row[0] if row else "", "guild_tag": row[0].upper() if row else ""}

    players_package.register(
        app, require_auth=require_auth, get_db=get_db,
        bad_request=lambda message: ({"error": "Bad Request", "message": message}, 400),
        parse_slot=lambda raw: int(raw) if str(raw) in ("0", "1", "2", "3") else None, max_slot=3,
        catalogue=PlayersCatalogue, playing_area=area_played,
        playing_slot_sql="(SELECT MIN(slot) FROM saves s2 WHERE s2.user_id = {user} AND ? < ?)",
        online_window=45, role_for=lambda row: row["role"], default_role="wanderer",
        name_hue_of=lambda row: row["name_hue"], guild_tag=lambda name: name.upper(),
        pvp_enabled=lambda: app.config["pvp"], own_guild=guild_of_account, token_hash=lambda raw: "h:" + raw,
        bearer_token=lambda: "bearer-" + g.user["username"], presence_url="", presence_port=5099, proxy_hops=0)

    # switches/: each switch is a row in server_settings, written with who and
    # when as app.py's are, and read back by stand-ins for app.py's readers; a
    # broadcast is a list on the app, each line kept to sixty characters. The
    # owner's check lets in the carry's owners (so a check can make ann a
    # co-owner), the owner's alone is the boss only, and the password asked
    # again is a header, so a check can leave it off. Who the co-owners' switch
    # lets in is app.config's, so a check can empty it; signing everybody out
    # spares the boss; the open trades are trade/'s own count.
    def setting(key):
        row = get_db().execute("SELECT value FROM server_settings WHERE key = ?", (key,)).fetchone()
        return None if row is None else row[0]

    def put_setting(key, value, by=""):
        get_db().execute("INSERT OR REPLACE INTO server_settings VALUES (?, ?, ?, ?)", (key, value, by, int(time.time())))

    def switch_on(key, default=False):
        raw = setting(key)
        return default if raw is None else bool(json.loads(raw).get("on"))

    def closed():
        stored = json.loads(setting("maintenance") or "{}")
        on = bool(stored.get("on"))
        return {"on": on, "message": stored.get("message", "") if on else "", "back_at": stored.get("back_at"),
                "kick_at": int(stored.get("kick_at") or 0)}

    def asks_again(view):
        def wrapped(*args, **kwargs):
            if request.headers.get("X-Test-Again") != "yes":
                return {"error": "Forbidden", "message": "Asked again."}, 403
            return view(*args, **kwargs)
        wrapped.__name__ = view.__name__
        return wrapped

    def owner_or_co(view):
        def wrapped(*args, **kwargs):
            if g.user["username"] not in owners:
                return {"error": "Not Found", "message": "The requested URL was not found on the server."}, 404
            return view(*args, **kwargs)
        wrapped.__name__ = view.__name__
        return wrapped

    told = app.config.setdefault("told", [])
    app.config["co_names"] = ("AllMind",)
    app.config["co_changed"] = 0

    def co_changed():
        app.config["co_changed"] += 1

    switches_package.register(
        app, require_auth=require_auth, require_owner=owner_or_co, require_the_owner=require_owner,
        require_fresh_password=asks_again, get_db=get_db,
        bad_request=lambda message: ({"error": "Bad Request", "message": message}, 400), catalogue=SwitchCatalogue,
        get_setting=setting, set_setting=put_setting, maintenance_key="maintenance", min_build_key="min_client_build",
        pvp_key="pvp", trade_key="trade", co_owners_key="coowners", receipts_key="kill_receipts",
        maintenance_state=closed,
        seconds_left=lambda state: max(0, state["kick_at"] - int(time.time())) if state["on"] else 0,
        default_message="Closed for a bit.", pvp_enabled=lambda: switch_on("pvp"),
        trades_enabled=lambda: switch_on("trade", True), receipts_on=lambda: switch_on("kill_receipts"),
        min_client_build=lambda: int(json.loads(setting("min_client_build") or "{}").get("build", 0)),
        current_build=6, co_owners_on=lambda: switch_on("coowners"), co_owners_changed=co_changed,
        co_owner_names=lambda: app.config["co_names"],
        post_broadcast=lambda body, kind="system", by="": told.append((kind, body[:60], by)) or len(told),
        broadcast_limit=60,
        log_staff_action=lambda user, action, target, target_id=None, detail="": staff_log.append(
            "%s %s %s: %s" % (user["username"], action, target, detail)),
        online_window=45, end_player_sessions=lambda db: db.execute("DELETE FROM sessions WHERE user_id != 1").rowcount,
        open_trades=lambda db: trade.data.open_count(db, int(time.time())))

    # kill/: the catalogue is a stand-in that rolls the same every time and
    # writes down what it was asked; the bat is the one monster placed in the
    # world (once), so its ceiling is reached in eleven kills; it is the land
    # stirring, so its bag and XP are scaled. The attack XP goes through the
    # skills' real grant, the notice through the switches' list, and the bag
    # is made by what loot/ hands back, into this database. The materials'
    # scale (0.74.0) is app.config's, asked on every kill, and the catalogue
    # writes down the one it was rolled with.
    app.config["kill_rolls"] = []
    app.config["kill_catalogue"] = KillCatalogue(app.config["kill_rolls"])

    kill_package.register(
        app, require_auth=require_auth, get_db=get_db,
        bad_request=lambda message: ({"error": "Bad Request", "message": message}, 400),
        parse_slot=lambda raw: int(raw) if str(raw) in ("0", "1", "2", "3") else None, max_slot=3,
        material_scale=lambda _db: app.config.get("material_scale", 1.0),
        catalogue=app.config["kill_catalogue"],
        stir_for=lambda db, enemy_id: (2.0, 1.5) if enemy_id == "bat" else (1.0, 1.0),
        derived_stats=lambda row, level=None: {"max_hp": 100 + 10 * level, "max_mana": 50, "max_stamina": 30},
        levelup_grant_id="__levelup__",
        proficient_amount=lambda class_id, skill_id, raw: int(raw * 1.5) if (class_id, skill_id) == ("warrior", "attack")
        else raw,
        grant_skill_xp=app.config["skills_api"].grant_xp,
        post_broadcast=lambda body, kind="system", by="": told.append((kind, body[:60], by)) or len(told),
        create_loot_bag=app.config["loot"].create_bag, note_refill=refill_for("kill"),
        receipts_on=lambda: switch_on("kill_receipts"), client_build=lambda: app.config.get("client_build", 7),
        gold_delta=ledger_delta)

    # ownertools/: the owner's gate lets in the carry's owners, so a check can
    # make ann a co-owner; the password asked again is the switches' header;
    # "dev" is the boss and bo, so bo can be a dev without the owner's powers.
    # The money is the guilds' purse (which refuses below zero) and a bank
    # beside it on accounts; a gift is a row in owner_gifts, as app.py's
    # writers make one, worth ten gold an item; a snapshot is a row in
    # save_snapshots holding the character as the stand-in reads it; the bag
    # is the carry's own; a teleport is a row in pending_teleports; the log is
    # the staff desk's staff_actions.
    def owner_state(db, user_id, slot):
        row = db.execute("SELECT class_id, name, level, xp, xp_to_next, gold, active_pet_id, equipment"
                         " FROM saves WHERE user_id = ? AND slot = ?", (user_id, slot)).fetchone()
        if row is None:
            return None
        return {"class_id": row["class_id"], "name": row["name"], "level": int(row["level"] or 1),
                "xp": int(row["xp"] or 0), "xp_to_next": int(row["xp_to_next"] or 0), "gold": int(row["gold"] or 0),
                "active_pet_id": row["active_pet_id"] or "", "equipment": json.loads(row["equipment"] or "{}"),
                "carry": [[int(r[0]), r[1], int(r[2])] for r in db.execute(
                    "SELECT position, item_id, quantity FROM carry_items WHERE user_id = ? AND slot = ?"
                    " ORDER BY position", (user_id, slot))],
                "skills": [[r[0], int(r[1]), int(r[2])] for r in db.execute(
                    "SELECT skill_id, level, xp FROM skills WHERE user_id = ? AND slot = ? ORDER BY skill_id",
                    (user_id, slot))]}

    def owner_snapshot(db, user_id, slot, reason):
        state = owner_state(db, user_id, slot)
        if state is None:
            return None
        return db.execute("INSERT INTO save_snapshots (user_id, slot, taken_at, reason, level, gold, items, snapshot)"
                          " VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
                          (user_id, slot, int(time.time()), reason, state["level"], state["gold"],
                           len(state["carry"]), json.dumps(state))).lastrowid

    def owner_bank(db, user_id, delta, reason, detail=""):
        have = db.execute("SELECT bank_gold FROM accounts WHERE user_id = ?", (user_id,)).fetchone()
        if have is None:
            return None
        if have[0] + delta < 0:
            raise Short()
        db.execute("UPDATE accounts SET bank_gold = ? WHERE user_id = ?", (have[0] + delta, user_id))
        return have[0] + delta

    def owner_gift(db, actor, receiver_id, receiver_name, slot, item_id, quantity, source):
        worth = {"kind": "item", "gold": 0, "lusions": 0, "value": 10 * int(quantity), "sells_for": 5 * int(quantity)}
        db.execute("INSERT INTO owner_gifts (at, actor_id, actor_name, user_id, username, slot, kind, item_id, quantity,"
                   " value, sells_for, source) VALUES (?, ?, ?, ?, ?, ?, 'item', ?, ?, ?, ?, ?)",
                   (int(time.time()), actor["id"], actor["username"], receiver_id, receiver_name, slot, item_id,
                    int(quantity), worth["value"], worth["sells_for"], source))
        return worth

    def owner_gold_gift(db, actor, receiver_id, receiver_name, slot, amount):
        db.execute("INSERT INTO owner_gifts (at, actor_id, actor_name, user_id, username, slot, kind, quantity, gold,"
                   " source) VALUES (?, ?, ?, ?, ?, ?, 'gold', ?, ?, 'staff_gold')",
                   (int(time.time()), actor["id"], actor["username"], receiver_id, receiver_name, slot,
                    int(amount), int(amount)))

    def owner_teleport(db, user_id, area, x, y, index, total, by, now):
        db.execute("INSERT OR REPLACE INTO pending_teleports (id, user_id, area, x, y, slot_index, group_size,"
                   " issued_by, issued_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
                   (now * 100 + user_id, user_id, area, x, y, index, total, by, now))

    def dev_and_up(_rank):
        def decorator(view):
            def wrapped(*args, **kwargs):
                if g.user["username"] not in (OWNER, "bo"):
                    return {"error": "Not Found", "message": "The requested URL was not found on the server."}, 404
                return view(*args, **kwargs)
            wrapped.__name__ = view.__name__
            return wrapped
        return decorator

    app.config["gift_marks"] = []
    ownertools_package.register(
        app, require_auth=require_auth, require_owner=owner_or_co, require_role=dev_and_up,
        require_fresh_password=asks_again, get_db=get_db,
        bad_request=lambda message: ({"error": "Bad Request", "message": message}, 400),
        parse_slot=lambda raw: int(raw) if str(raw) in ("0", "1", "2", "3") else None, max_slot=3,
        slot_exists=lambda user_id, slot: get_db().execute(
            "SELECT 1 FROM saves WHERE user_id = ? AND slot = ?", (user_id, slot)).fetchone() is not None,
        catalogue=OwnerCatalogue, ensure_account=ensure_account, gold_delta=purse_delta, bank_gold_delta=owner_bank,
        insufficient_gold=Short, record_gift=owner_gift, record_gold_gift=owner_gold_gift, find_user=account,
        owner_may_touch=lambda actor, target: actor["username"] == OWNER or target["username"] != OWNER,
        owner_untouchable=({"error": "Forbidden", "message": "That is the owner's account."}, 403),
        playing_slot=playing_slot, playing_area=area_played, take_snapshot=owner_snapshot,
        character_state=owner_state, stored_json=lambda raw, fallback: json.loads(raw) if raw else fallback,
        derived_stats=lambda row, level=None: {"max_hp": 100 + 10 * (level or row["level"]), "max_mana": 50,
                                               "max_stamina": 30},
        levelup_grant_id="__levelup__", log_staff_action=write_log,
        valid_skills={"attack", "defense", "agility", "magic", "fishing", "cooking"}, max_skill_level=50,
        stack_limit=carry.stack_limit, add_to_backpack=carry.add_to_backpack, bag_cells=GATHER_CELLS,
        inventory_of=carry.inventory_of,
        mark_gift=lambda _db, user_id, slot, by, item_id, quantity: app.config["gift_marks"].append(
            (user_id, slot, by, item_id, quantity)),
        online_window=45, gifts_since_key="owner_gifts_since", snapshots_kept=20, snapshot_every=600,
        find_open_trade=trade.data.find_open, carry_cells=GATHER_CELLS + 2, owns_item=carry.owns_item,
        has_owner_powers=lambda name: name in owners, queue_teleport=owner_teleport, teleport_spacing=48,
        post_broadcast=lambda body, kind="system", by="": told.append((kind, body[:60], by)) or len(told),
        moderation_target=within_reach, note_refill=refill_for("ownertools"))

    # accountsettings/: the mail is app.config's - whether it can go out, and
    # a list of what went - and a code is the same six digits every time, kept
    # in a dict as app.py's table keeps them, one per account and purpose;
    # masking an address marks it, so the answer shows the mask was handed in;
    # the login log is the database's; the hue stops at 359.
    app.config["mail_on"] = True
    app.config["mailed"] = []
    app.config["codes"] = {}

    def code_kept(_db, user_id, purpose, code, target, _now):
        app.config["codes"][(user_id, purpose)] = (code, target)

    def code_spent(_db, user_id, purpose, code, _now):
        kept = app.config["codes"].get((user_id, purpose))
        if kept is None or kept[0] != code:
            return False, "wrong"
        del app.config["codes"][(user_id, purpose)]
        return True, "ok"

    accountsettings_package.register(
        app, require_auth=require_auth, no_write_lock=no_write_lock, get_db=get_db,
        bad_request=lambda message: ({"error": "Bad Request", "message": message}, 400), parse_stat=parse_stat,
        hue_max=359, clean_email=lambda raw: str(raw or "").strip().lower() if "@" in str(raw or "") else "",
        mask_email=lambda address: "masked:" + address, row_int=lambda row, key: int(row[key] or 0),
        record_login_attempt=lambda db, username, ip, ok, reason="": db.execute(
            "INSERT INTO login_attempts VALUES (?, ?, ?, ?, ?)", (username, int(ok), reason, ip, int(time.time()))),
        client_ip=lambda: "203.0.113.9", mail_can_send=lambda: app.config["mail_on"],
        send_mail_async=lambda to_address, subject, body: app.config["mailed"].append((to_address, subject, body)),
        new_code=lambda: "424242", store_code=code_kept, consume_code=code_spent, code_ttl=lambda: 900)

    # auth/: an account's way in. A password's hash is "pw:" and the password,
    # checked the same way, so the bare app needs no scrypt; a session is a
    # sessions row that issue_token() writes under a numbered token, and what
    # each was asked is kept on the app ("door"), with the mail sent, the
    # computers and addresses recorded and the theft calls; the gates - a
    # closed server, the two address throttles, the two evasion checks - are
    # the door's, so a check can trip one; the login log is the database's
    # login_attempts, written as app.py writes it, three misses lock an
    # account; codes go in auth_codes, hashed as "c:" and the code, and the
    # next one minted is the door's. The bearer token is the X-Test-Token
    # header, the caller's address X-Test-IP.
    auth_box = app.config.setdefault("door", {
        "closed": False, "ip": None, "probe": None, "evader": None, "install_evader": None, "hardened": False,
        "can_mail": True, "next_code": "123456", "mail": [], "issued": [], "others": [], "theft": [],
        "pruned": [], "stamped": [], "ips": [], "installs": []})

    def auth_ip():
        return request.headers.get("X-Test-IP", "10.0.0.9")

    def auth_credentials(payload):
        if not isinstance(payload, dict) or not isinstance(payload.get("username"), str) \
                or not isinstance(payload.get("password"), str):
            return False, ["username and password are required"]
        if len(payload["password"]) < 8:
            return False, ["Field 'password' must be at least 8 characters."]
        return True, []

    def auth_log_attempt(db, username, ip, ok, reason=""):
        db.execute("INSERT INTO login_attempts (username, ok, reason, ip, at) VALUES (?, ?, ?, ?, ?)",
                   (username, 1 if ok else 0, reason, ip, int(time.time())))
        db.commit()

    def auth_failed_login(db, row, now):
        misses = int(row["failed_logins"] or 0) + 1
        locked = misses >= 3
        db.execute("UPDATE users SET failed_logins = ?, lockout_until = ? WHERE id = ?",
                   (misses, now + 900 if locked else 0, row["id"]))
        db.commit()
        return locked

    def auth_mint(user_id, expires_at=None, install_hash="", hardened=False, staff=False, confirmed=False):
        token = "tok%d" % (len(auth_box["issued"]) + 1)
        expires_at = expires_at or int(time.time()) + 3600
        auth_box["issued"].append({"user_id": user_id, "token": token, "expires_at": expires_at, "install": install_hash,
                               "hardened": hardened, "staff": staff, "confirmed": confirmed})
        get_db().execute("INSERT INTO sessions (user_id, last_seen_at, expires_at, token_hash) VALUES (?, ?, ?, ?)",
                         (user_id, int(time.time()), expires_at, "h:" + token))
        get_db().commit()
        return token, expires_at

    def auth_end_others(db, user_id, keep_token, rotated_token=None):
        auth_box["others"].append((user_id, keep_token, rotated_token))
        db.execute("DELETE FROM sessions WHERE user_id = ? AND token_hash != ?", (user_id, "h:" + keep_token))

    def auth_theft(db, user_id, why):
        auth_box["theft"].append((user_id, why))
        db.execute("DELETE FROM sessions WHERE user_id = ?", (user_id,))
        db.commit()

    def auth_rank(row):
        return row["role"] or "player"

    def auth_row_int(row, key):
        return int(row[key] or 0) if key in row.keys() else 0

    def auth_stash_code(db, user_id, purpose, code, target, now):
        db.execute("INSERT OR REPLACE INTO auth_codes (user_id, purpose, code_hash, target, expires_at, attempts,"
                   " created_at) VALUES (?, ?, ?, ?, ?, 0, ?)", (user_id, purpose, "c:" + code, target, now + 900, now))

    def auth_spend_code(db, user_id, purpose, code, now):
        row = db.execute("SELECT code_hash FROM auth_codes WHERE user_id = ? AND purpose = ?",
                         (user_id, purpose)).fetchone()
        if row is None or row["code_hash"] != "c:" + str(code):
            return False, "wrong"
        db.execute("DELETE FROM auth_codes WHERE user_id = ? AND purpose = ?", (user_id, purpose))
        return True, "ok"

    auth_package.register(
        app, require_auth=require_auth, no_write_lock=no_write_lock, get_db=get_db,
        bad_request=lambda message: ({"error": "Bad Request", "message": message}, 400), client_ip=auth_ip,
        validate_credentials=auth_credentials, hash_password=lambda raw: "pw:" + raw,
        check_password=lambda stored, raw: stored == "pw:" + str(raw), dummy_hash="pw:\x00nobody",
        min_password_length=8,
        maintenance_refusal=lambda name: ({"error": "Service Unavailable", "message": "Closed for a bit.",
                                           "maintenance": True}, 503) if auth_box["closed"] and name != OWNER else None,
        maintenance_public=lambda: {"on": True} if auth_box["closed"] else None,
        prune_login_attempts=lambda db, now: auth_box["pruned"].append("attempts"),
        prune_sessions=lambda db, now: auth_box["pruned"].append("sessions"),
        ip_throttle_state=lambda db, ip, now: auth_box["ip"], register_throttle_state=lambda db, ip, now: auth_box["probe"],
        record_login_attempt=auth_log_attempt, register_failed_login=auth_failed_login,
        wait_words=lambda seconds: "%d seconds" % seconds, ip_window=lambda: 600, lockout_seconds=lambda: 900,
        ban_state=lambda row: {"permanent": True, "reason": row["ban_reason"]} if row["is_banned"] else None,
        ban_evasion_state=lambda db, ip, now: auth_box["evader"],
        install_evasion_state=lambda db, install_hash: auth_box["install_evader"],
        hash_install=lambda raw: "i:" + raw if raw else "",
        record_account_ip=lambda db, user_id, ip, now: auth_box["ips"].append((user_id, ip)),
        record_account_install=lambda db, user_id, install_hash, now: auth_box["installs"].append((user_id, install_hash)),
        issue_token=auth_mint, login_hardening=lambda: (auth_box["hardened"], "i:bound" if auth_box["hardened"] else ""),
        end_other_sessions=auth_end_others, end_for_theft=auth_theft, hash_token=lambda raw: "h:" + str(raw),
        bearer_token=lambda: request.headers.get("X-Test-Token", ""),
        stamp_presence=lambda db, slot=None: auth_box["stamped"].append(g.user["id"]),
        step_up_seconds=900, confirm_max_misses=3, token_stolen_message="Somebody else has this login.",
        role_for=auth_rank, default_role="wanderer", has_owner_powers=lambda name: name == OWNER,
        role_at_least=lambda row, rank: RANKS.index(auth_rank(row)) >= RANKS.index(rank),
        name_hue_of=lambda row: row["name_hue"], row_int=auth_row_int,
        needs_recovery_email=lambda row: auth_box["can_mail"] and (row is None or not auth_row_int(row, "email_verified")),
        staff_login_protected=lambda row: auth_box["can_mail"] and RANKS.index(auth_rank(row)) >= RANKS.index("mod")
        and auth_row_int(row, "email_verified") == 1,
        mask_email=lambda address: address[:1] + "***" + address[address.index("@"):],
        make_code=lambda: auth_box["next_code"], store_code=auth_stash_code, consume_code=auth_spend_code,
        clean_email=lambda raw: str(raw or "").strip().lower() if "@" in str(raw or "") else "",
        send_mail_async=lambda to_address, subject, body: auth_box["mail"].append((to_address, subject, body)) or True,
        reset_code_ttl=900, recover_message="If that address is on an account, a code is on its way.",
        reset_cooldown=60, reset_max_per_ip=3, reset_ip_window=900)

    # bank/: a four-cell bank, handed the grid steps the carry hands back -
    # as app.py hands them - and the bank's own catalogue.
    app.config["bank_api"] = bank_package.register(
        app, require_auth=require_auth, get_db=get_db,
        bad_request=lambda message: ({"error": "Bad Request", "message": message}, 400),
        parse_slot=lambda raw: int(raw) if str(raw) in ("0", "1", "2", "3") else None, max_slot=3,
        parse_stat=parse_stat, parse_cell=cell, parse_grid_cell=grid_cell,
        parse_item_id=lambda payload: (str(payload.get("item_id", "")), None),
        parse_positional_items=carry.parse_positional_items,
        slot_exists=lambda user_id, slot: get_db().execute(
            "SELECT 1 FROM saves WHERE user_id = ? AND slot = ?", (user_id, slot)).fetchone() is not None,
        ensure_account=ensure_account, has_owner_powers=lambda name: name == OWNER, catalogue=BankCatalogue,
        capacity=4, carry_capacity=GATHER_CELLS, backpack_capacity=GATHER_CELLS, quantity_ceiling=99,
        take_from_cells=carry.take_from_cells, apply_cell_changes=carry.apply_cell_changes,
        grid_move=carry.grid_move, grid_discard=carry.grid_discard, add_to_backpack=add,
        inventory_of=lambda user_id, slot: [{"position": p, "item_id": i, "quantity": q}
                                            for p, (i, q) in sorted(carried(user_id, slot).items())])

    # economyrules/ (0.74.0): the owner's economy numbers, in the two tables
    # its own schema.py makes - on this app's database, so the second app has
    # none of the first's. The owner and a co-owner read them; the owner alone
    # changes them, asked again; each change has a line in the staff log.
    rules_db = sqlite3.connect(path)
    economyrules_schema.create(rules_db)
    rules_db.close()
    economyrules.register(
        app, require_auth=require_auth, require_owner=owner_or_co, require_the_owner=require_owner,
        require_fresh_password=asks_again, get_db=get_db,
        bad_request=lambda message: ({"error": "Bad Request", "message": message}, 400),
        log_staff_action=lambda user, action, target, target_id=None, detail="": staff_log.append(
            "%s %s %s: %s" % (user["username"], action, target, detail)),
        is_the_owner=lambda user: user["username"] == OWNER)

    # economywatch/ (0.74.0): the flow, over this database's two ledgers; the
    # canary's status file is whatever app.config holds, and a check now is a
    # stand-in that writes down it was asked.
    app.config["canary_asked"] = []
    app.config["economy_watch"] = economywatch.register(
        app, require_auth=require_auth, require_owner=owner_or_co, no_write_lock=no_write_lock, get_db=get_db,
        bad_request=lambda message: ({"error": "Bad Request", "message": message}, 400), query_int=query_int,
        read_canary=lambda: app.config.get("canary_status"),
        run_canary=lambda: app.config["canary_asked"].append(name) or {
            "checked_at": 1234, "ok": True, "failures": [], "checks": [{"name": "stand-in", "ok": True, "detail": ""}]})

    # serverhealth/ (0.78.0): presence.py's minutes in this database (none
    # yet), stand-ins for the metrics and the week's receipts, the switch
    # whatever app.config holds.
    app.config["receipts_asked"] = []
    serverhealth.register(
        app, require_auth=require_auth, require_owner=owner_or_co, get_db=get_db, db_path=lambda: path,
        metrics_summary=lambda: {"uptime_seconds": 60, "total_requests": 30, "endpoints": {
            "GET read_server_health": {"count": 30, "error_rate": 0.0, "p99_ms": 4.5}}},
        receipts_backing=lambda _db: app.config["receipts_asked"].append(name) or {
            "paid": 300, "backed": 300, "short": 0, "not_due": 0, "never": 0, "since": 0, "never_by_enemy": {}},
        receipts_days=7, receipts_on=lambda: bool(app.config.get("receipts_on")),
        min_client_build=lambda: 7, receipt_build=7)

    # clienterrors/ (0.88.0): its table made here, as init_db() makes it.
    with sqlite3.connect(path) as made:
        clienterrors_schema.create(made)
    clienterrors.register(app, require_auth=require_auth, require_owner=owner_or_co, get_db=get_db,
                          bad_request=lambda message: ({"error": "Bad Request", "message": message}, 400))

    # minigames/ (0.93.3): its table made here, as init_db() makes it.
    with sqlite3.connect(path) as made:
        minigames_schema.create(made)
    # And the Endless's chest (0.93.4): a stand-in catalogue - two elites,
    # one boss, a roll of a potion and a silver coin (a pet off the boss) -
    # and a schedule of one elite wave a minute and one alive, so the
    # ceiling is two elites in the first minute; the chest is loot/'s above.
    endless_roll = {"lightsprite": [{"item_id": "smallhealthpotion", "quantity": 1},
                                    {"item_id": "silvercoin", "quantity": 3}],
                    "lightboss": [{"item_id": "petmage", "quantity": 1}]}
    minigames.register(app, require_auth=require_auth, get_db=get_db,
                       bad_request=lambda message: ({"error": "Bad Request", "message": message}, 400),
                       skips_wait=lambda name: name in owners,
                       parse_slot=lambda raw: raw if isinstance(raw, int) and 0 <= raw <= 3 else None,
                       max_slot=3,
                       catalogue=types.SimpleNamespace(
                           ENDLESS={"stage_seconds": 60, "boss_every": 5, "alive_most": 1,
                                    "elites": ["lightsprite"], "bosses": ["lightboss"],
                                    "stages": [{"gap": 60, "wave": 1}] * 30},
                           ENEMIES={"lightsprite": {}, "lightboss": {}, "slime": {}},
                           roll_kill_rewards=lambda enemy_id, *_a, **_k: {
                               "contents": [dict(e) for e in endless_roll.get(enemy_id, [])],
                               "mythic": "", "pet_won": enemy_id == "lightboss", "xp": 9, "attack_xp": 9}),
                       class_of=lambda _db, _user_id, slot: "warrior" if slot == 0 else None,
                       material_scale=lambda _db: 1.0,
                       store_in_chest=app.config["loot"].store_in_chest,
                       clear_chests=app.config["loot"].clear_chests,
                       post_broadcast=lambda body, kind="system", by="": None,
                       mythic_text=lambda username, item_id, enemy_id: "%s found %s" % (username, item_id),
                       mythic_kind="mythic")

    # accountdelete/ (0.90.0): registered with stand-ins; the bare database has
    # few of the tables a deletion empties, so the refusals are asked here and
    # the deletion itself in test_accountdelete.py.
    accountdelete.register(
        app, require_auth=require_auth, get_db=get_db,
        bad_request=lambda message: ({"error": "Bad Request", "message": message}, 400),
        protected=lambda username: username == "boss", find_open_trade=lambda db, user_id: None,
        gold_delta=lambda *a, **k: None, bank_gold_delta=lambda *a, **k: None, lusion_delta=lambda *a, **k: None,
        fix_party=lambda db, party_id: None, drop_guild=lambda db, guild_id: None,
        log_guild_event=lambda *a, **k: None, take_down_line=lambda *a, **k: None,
        record_login_attempt=lambda db, username, ip, ok, reason="": app.config.setdefault("attempts", []).append(reason),
        client_ip=lambda: "127.0.0.1", log_staff_action=lambda *a, **k: None)

    # googlesignin/ (0.101.0): its tables made here, as init_db() makes them;
    # no Client ID, so every Google route says it is not set up, and the
    # whole road is asked in test_googlesignin.py.
    with sqlite3.connect(path) as made:
        googlesignin_schema.create(made)
    googlesignin.register(
        app, require_auth=require_auth, require_fresh_password=lambda view: view, get_db=get_db,
        bad_request=lambda message: ({"error": "Bad Request", "message": message}, 400),
        client_ip=lambda: "127.0.0.1", client_id=lambda: "", request_install_hash=lambda: "",
        username_ok=lambda name: name.isalnum(), maintenance_refusal=lambda name: None,
        prune_login_attempts=lambda *a: None, ip_throttle_state=lambda *a: None,
        register_throttle_state=lambda *a: None, record_login_attempt=lambda *a, **k: None,
        wait_words=lambda seconds: "%d seconds" % seconds, ban_state=lambda row: None,
        ban_evasion_state=lambda *a: None, install_evasion_state=lambda *a: None,
        record_account_ip=lambda *a: None, record_account_install=lambda *a: None,
        issue_token=lambda user_id, **k: ("stand-in-token", 0), login_hardening=lambda: (False, ""),
        end_other_sessions=lambda *a, **k: None, role_for=lambda row: row["role"], default_role="player",
        has_owner_powers=lambda name: name in owners, role_at_least=lambda row, rank: RANKS.index(
            row["role"] if row["role"] in RANKS else "player") >= RANKS.index(rank),
        name_hue_of=lambda row: None, needs_recovery_email=lambda row: False,
        mask_email=lambda address: "masked", dummy_hash="!")

    # playtime/ (game 0.189.0): its tables made here, as init_db() makes them.
    with sqlite3.connect(path) as made:
        playtime_schema.create(made)
    playtime.register(app, require_auth=require_auth, get_db=get_db)
    return app, said, logged, path


# A four-cell bag for gathering/'s stand-ins.
GATHER_CELLS = 4


class BankCatalogue:
    """What bank/ asks of gamedata: how high an item stacks. Potions in fives,
    anything else one to a cell."""
    @staticmethod
    def item_row(item_id):
        return {"stackable": True, "max_stack": 5} if item_id.endswith("potion") else {}


class CarryCatalogue:
    """What carry/ asks of gamedata: how high an item stacks - potions in
    fives, as the bank's catalogue, piles in ninety-nines, a pebble and gear
    one to a cell, anything else unknown - and no lusion pile id of its own,
    so the one handed in is used."""
    CONSTANTS = {}

    @staticmethod
    def item_row(item_id):
        if item_id.endswith("potion"):
            return {"stackable": True, "max_stack": 5}
        if item_id in ("goldpile", "lusions"):
            return {"stackable": True, "max_stack": 99}
        return {"stackable": False} if item_id in ("pebble", "cobaltrobe", "ironsword", "crownhelm") else None


class ShopCatalogue:
    """What shop/ asks of gamedata: one stall, what it stocks and charges and
    pays, the items, and the roll at the till - a sword is handed over rolled,
    anything else as it is. "ghost" is stocked and is no item at all, so the
    shelf leaves it out."""
    SHOPS = {"stall": {"shop_id": "stall", "display_name": "Stall", "sell_multiplier": 0.5,
                       "stock": ["smallhealthpotion", "ironsword", "ghost"]}}
    ITEMS = {"smallhealthpotion": {"display_name": "Small Health Potion", "max_stack": 5},
             "ironsword": {"display_name": "Iron Sword", "required_classes": ["warrior"], "damage": 12},
             "pebble": {"display_name": "Pebble"}}

    @staticmethod
    def item_row(item_id):
        return ShopCatalogue.ITEMS.get(item_id)

    @staticmethod
    def shop_price(shop_id, item_id):
        return {"smallhealthpotion": 10, "ironsword": 100}.get(item_id) if shop_id == "stall" else None

    @staticmethod
    def shop_sell_price(shop_id, item_id):
        return {"ironsword": 50, "pebble": 1}.get(item_id) if shop_id == "stall" else None

    # The stall gives nothing away (gamedata.is_free(), 0.69.0), so what any
    # piece fetches is what the till pays. test_economy.py holds the free rules
    # on the real catalogue.
    vendor_pays = shop_sell_price

    @staticmethod
    def is_free(item_id):
        return False

    @staticmethod
    def roll_quality(item_id):
        return item_id + "~d104" if item_id == "ironsword" else item_id


class OwnerCatalogue:
    """What ownertools/ asks of gamedata: an XP curve of 100 x level and 50 a
    skill level, what marks a roll ("~"), which rolled id is a real roll (an
    iron sword's), and how a piece is rolled or perfected."""
    VARIANT_MARK = "~"

    @staticmethod
    def xp_needed_for_level(level):
        return 100 * level

    @staticmethod
    def xp_needed_for_skill_level(skill_id, level):
        return 50 * level

    @staticmethod
    def has_item(item_id):
        return item_id in ("ironsword~d104",)

    @staticmethod
    def roll_quality(item_id):
        return item_id + "~d97"

    @staticmethod
    def perfect_id(item_id, resist=False):
        return item_id + ("~p_r" if resist else "~p")


class KillCatalogue:
    """What kill/ asks of gamedata: the monsters (a slime, a slime too big to
    pay, a bat, an ice bat, a boss), how many of each are placed (the bat,
    once), a roll that pays the same every time and is written down, an XP
    curve of 100 x level, the attack curve at 50 a level, and one item's
    name for a mythic's notice. The materials' scale a roll was asked with
    (0.74.0) is written down beside it, in material_scales."""
    ENEMIES = {"slime": {"display_name": "Slime"}, "bigslime": {"grants_rewards": False},
               "bat": {"display_name": "Bat"}, "icebat": {"display_name": "Ice Bat"},
               "boss": {"display_name": "The Crowned Beholder", "slots_are_gear": True}}
    SPAWNS_EXPORTED = True

    def __init__(self, rolls):
        self.rolls = rolls
        self.material_scales = []

    @staticmethod
    def spawn_count_for(enemy_id):
        return {"bat": 1}.get(enemy_id, 0)

    def roll_kill_rewards(self, enemy_id, class_id, bag_scale, xp_scale, material_drop_scale=1.0, *,
                          gold_alone=False):
        self.rolls.append((enemy_id, class_id, bag_scale, xp_scale))
        self.material_scales.append(material_drop_scale)
        self.gold_alone = gold_alone
        mythic = "meteorite" if enemy_id == "boss" else ""
        # GOLD PER KILL (game 0.191.0): 12 gold for the purse, asked alone.
        return {"xp": int(40 * xp_scale), "attack_xp": 10, "pet_won": False, "mythic": mythic,
                "contents": [{"item_id": mythic or "pebble", "quantity": 1}], "gold": 12 if gold_alone else 0}

    @staticmethod
    def apply_xp(level, xp, to_next, gained):
        xp, levels = xp + gained, 0
        while xp >= to_next:
            xp, level, levels = xp - to_next, level + 1, levels + 1
            to_next = 100 * level
        return level, xp, to_next, levels

    @staticmethod
    def xp_needed_for_skill_level(skill_id, level):
        return 50 * level

    @staticmethod
    def item_row(item_id):
        return {"meteorite": {"display_name": "Meteorite"}}.get(item_id)


class SwitchCatalogue:
    """What switches/ asks of gamedata, for /api/status: its schema version,
    and its items and monsters, to be counted."""
    EXPECTED_SCHEMA = 9
    ITEMS = {"smallhealthpotion": {}, "ironsword": {}}
    ENEMIES = {"slime": {}}


class PlayersCatalogue:
    """What players/ asks of gamedata, for a ticket: which items are pets (a
    mage and a fire pet), and which can be worn (a crown, and an iron sword
    however it rolled). A pebble is neither; "ghost" is no item at all."""
    ITEMS = {"petmage": {"type_name": "PET"}, "petfire": {"type_name": "PET"}, "crownhelm": {"type_name": "ARMOR"},
             "pebble": {"type_name": "MATERIAL"}}

    @staticmethod
    def item_row(item_id):
        return PlayersCatalogue.ITEMS.get(item_id) or ({"type_name": "WEAPON"} if item_id.startswith("ironsword") else None)

    @staticmethod
    def equip_slot_for(item_id):
        return "head" if item_id == "crownhelm" else "weapon" if item_id.startswith("ironsword") else ""


class StatusCatalogue:
    """What status/ asks of gamedata: how fast a pool regenerates - one point
    a second, whatever its size."""
    @staticmethod
    def regen_rate_for(_ceiling):
        return 1.0


class SavesCatalogue:
    """What saves/ asks of gamedata: what the first level costs."""
    @staticmethod
    def xp_needed_for_level(_level):
        return 1250


class SkillCatalogue:
    """What skills/ asks of gamedata: the curve, ten XP a level at every level,
    and the level-up loop - the shape of gamedata.apply_xp()."""
    @staticmethod
    def xp_needed_for_skill_level(_skill_id, _level):
        return 10

    @staticmethod
    def apply_xp(level, xp, _xp_to_next, gained, need=None):
        xp += gained
        levels = 0
        while xp >= need(level):
            xp -= need(level)
            level += 1
            levels += 1
        return level, xp, need(level), levels


class DeathCatalogue:
    """What death/ asks of gamedata: the gold a revive costs - eight tenths of
    what you hold, at least 100 - and the lusions."""
    CONSTANTS = {"revive_cost": 20}

    @staticmethod
    def revive_gold_cost(held):
        return 0 if held <= 0 else max(100, held * 8 // 10)


class GearCatalogue:
    """What equipment/ and consuming/ ask of gamedata: where a piece goes,
    whether this character may wear it, whether they may use a consumable,
    what it restores, and the buff a meal gives (0.74.0): a herb pie is
    eaten like a potion and makes her mighty, 5% for ten minutes."""
    SLOTS = {"cobaltrobe": "chest", "ironsword": "weapon", "crownhelm": "head"}
    NEEDS = {"crownhelm": 9}
    KNOWN = set(SLOTS) | {"pebble", "smallhealthpotion", "elixir", "chefsoup", "herbpie"}

    @staticmethod
    def buff_of(item_id):
        return {"herbpie": ("MIGHT", 5, 600)}.get(item_id)

    @staticmethod
    def equip_slot_for(item_id):
        return GearCatalogue.SLOTS.get(item_id, "")

    @staticmethod
    def has_item(item_id):
        return item_id in GearCatalogue.KNOWN

    @staticmethod
    def equip_check(item_id, target, class_id, level):
        if level < GearCatalogue.NEEDS.get(item_id, 0):
            return {"ok": False, "reason": "level", "needs": GearCatalogue.NEEDS[item_id]}
        return {"ok": True}

    @staticmethod
    def consume_check(item_id, level, levels, known_skills=None):
        if item_id == "elixir":
            return {"ok": False, "reason": "level", "needs": 30}
        if item_id == "chefsoup":
            return {"ok": levels.get("cooking", 1) >= 5, "reason": "skill", "skill": "cooking", "needs": 5}
        return {"ok": item_id in ("smallhealthpotion", "herbpie"), "reason": "nottype"}

    @staticmethod
    def restore_for(item_id):
        return "hp", 25


class TradeCatalogue:
    """What trade/ asks of gamedata, for three things: a pebble, a raw shark,
    and an old crown of the mythic tier. The kingdom's cut is a tenth."""
    ITEMS = {"pebble": {"tier": 0, "value": 2, "display_name": "Pebble"},
             "rawshark": {"tier": 1, "value": 30, "display_name": "Raw Shark"},
             "crown": {"tier": 9, "value": 1000, "display_name": "Old Crown"}}

    @staticmethod
    def item_row(item_id):
        return TradeCatalogue.ITEMS.get(item_id)

    @staticmethod
    def has_item(item_id):
        return item_id in TradeCatalogue.ITEMS

    @staticmethod
    def mythic_tier():
        return 9

    @staticmethod
    def stack_value(item_id, quantity):
        row = TradeCatalogue.ITEMS.get(item_id)
        return None if row is None else row["value"] * int(quantity)

    @staticmethod
    def trade_tax(value):
        return int(value) // 10

    @staticmethod
    def is_free(item_id):
        """Nothing here came free from a shop (gamedata.is_free(), 0.69.0)."""
        return False


class KingdomCatalogue:
    """What kingdom/ asks of gamedata since 0.74.0: two patron titles, at 50
    and 500 gold given, and a smallest gift of 10."""
    CONSTANTS = {"patron_titles": [{"title": "Patron", "at": 50}, {"title": "Benefactor", "at": 500}],
                 "donation_minimum": 10}


class LarderCatalogue:
    """What larder/ asks of gamedata (0.74.0): one recipe, a pie of two eggs
    and a flour at cooking level 3 paying 25 XP, which heals 40 and makes the
    eater mighty; it burns while app.config["burn"] is set, and every roll is
    written down in app.config["recipe_rolls"]."""
    RECIPES = {"pie": {"ingredients": [("egg", 2), ("flour", 1)], "level": 3, "xp": 25, "mastery_level": 9}}
    NAMES = {"egg": "Egg", "flour": "Flour", "pie": "Pie"}

    def __init__(self, config):
        self.config = config

    def recipe_ids(self):
        return sorted(self.RECIPES)

    def recipe_of(self, item_id):
        return self.RECIPES.get(item_id)

    def roll_recipe(self, item_id, level):
        self.config.setdefault("recipe_rolls", []).append((item_id, level))
        if self.config.get("burn"):
            return {"ok": True, "burnt": True, "output": "", "xp": 0}
        return {"ok": True, "burnt": False, "output": item_id, "xp": self.RECIPES[item_id]["xp"]}

    def item_row(self, item_id):
        name = self.NAMES.get(item_id)
        return None if name is None else {"display_name": name, "required_level": 2}

    @staticmethod
    def buff_of(item_id):
        return ("MIGHT", 5, 600) if item_id == "pie" else None

    @staticmethod
    def restore_for(item_id):
        return ("HP", 40) if item_id == "pie" else ("", 0)


class SmithCatalogue:
    """What smith/ asks of gamedata (0.74.0): a tier 2 sword, rolled by its
    damage alone ("sword~d100"), worth 500, that the smith tempers for two
    ores and a tenth of its worth; a tier 3 one that needs the Journeyman; and
    that rank, at level 3, for an ore and 100 gold. A temper adds the step to
    the roll, never past the cap; "sword~d120" is a Perfect."""
    QUALITY_HIGH = 115
    CONSTANTS = {"temper_step": 3, "temper_cap": 115, "temper_gold_rate": 0.1,
                 "temper_costs": [{"tier": 2, "materials": [{"item_id": "ore", "quantity": 2}], "certification": 0},
                                  {"tier": 3, "materials": [{"item_id": "ore", "quantity": 1}], "certification": 1}],
                 "certifications": [{"rank": 1, "name": "Journeyman", "max_tier": 3, "level": 3, "gold": 100,
                                     "materials": [{"item_id": "ore", "quantity": 1}]}]}

    @staticmethod
    def item_row(item_id):
        base, _, roll = str(item_id).partition("~")
        if base == "ore":
            return {"display_name": "Ore", "type_name": "MATERIAL", "tier": 1, "value": 5}
        if base in ("sword", "bigsword") and (not roll or re.fullmatch(r"d1[0-2][0-9]|d[89][0-9]", roll)):
            return {"display_name": "Sword", "type_name": "WEAPON", "tier": 2 if base == "sword" else 3,
                    "value": 500}
        return None

    @staticmethod
    def temper_roll(item_id, step, cap):
        base, _, roll = str(item_id).partition("~")
        if not roll:
            return item_id, {}, {}, "norolls"
        now = int(roll[1:])
        if now == 120:
            return item_id, {"damage": now}, {"damage": now}, "perfect"
        if now >= cap:
            return item_id, {"damage": now}, {"damage": now}, "tempered"
        after = min(cap, now + step)
        return "%s~d%d" % (base, after), {"damage": now}, {"damage": after}, ""


def snapshots_of(app):
    return list(app.config["snapshots"])


def who(name):
    return {"X-Test-User": name}


# =============================================================================
section("P-1  nothing of app.py comes along")
for name in PACKAGES:
    source = ""
    for root, _dirs, files in os.walk(os.path.join(HERE, name)):
        for file in files:
            if file.endswith(".py"):
                source += open(os.path.join(root, file), encoding="utf-8").read()
    check("%s/ never imports app.py" % name,
          source != "" and not re.search(r"^\s*(import app\b|from app\b|import elusion_app|from elusion_app)", source, re.M))
app_a, said_a, logged_a, path_a = bare_app("a")
app_b, said_b, logged_b, path_b = bare_app("b")
check("and this file never loaded it: no app.py module in the process",
      not any(m in sys.modules for m in ("app", "elusion_app", "wsgi")), [m for m in ("app", "elusion_app", "wsgi") if m in sys.modules])
rules = sorted(r.rule for r in app_a.url_map.iter_rules() if r.rule.startswith("/api/"))
check("a bare app has the packages' routes and nothing else",
      rules == sorted(["/api/server/stats", "/api/world/events/active", "/api/world/events/schedule", "/api/world/events",
                       "/api/world/events/cancel", "/api/world/events/preview", "/api/world/events/report",
                       "/api/world/signs", "/api/world/signs", "/api/world/signs/<int:sign_id>",
                       # playtime/ (game 0.189.0)
                       "/api/account/time",
                       "/api/world/signs/<int:sign_id>/remove",
                       "/api/server/insights", "/api/kills", "/api/kills/everyone", "/api/friends",
                       "/api/friends/request", "/api/friends/respond", "/api/friends/remove",
                       "/api/fishing/catch", "/api/cooking/cook", "/api/loot/take", "/api/loot/bag",
                       "/api/guild", "/api/guild/create", "/api/guild/invite", "/api/guild/respond", "/api/guild/leave",
                       "/api/guild/kick", "/api/guild/rank", "/api/guild/disband", "/api/staff/guild",
                       "/api/guild/list", "/api/party", "/api/party/invite", "/api/party/respond",
                       "/api/party/leave", "/api/party/kick", "/api/party/lead", "/api/party/voice",
                       "/api/chat/send", "/api/chat", "/api/chat/image", "/api/chat/upload", "/api/chat/image/upload",
                       "/api/chat/image/<image_id>", "/api/chat/delete", "/api/ignores", "/api/ignores",
                       "/api/ignores/remove", "/api/trade/offer", "/api/trade", "/api/trade/update",
                       "/api/trade/confirm", "/api/trade/cancel", "/api/staff/trades", "/api/trade/history",
                       "/api/economy/kingdom", "/api/server/world", "/api/server/world",
                       "/api/server/world/stir", "/api/staff/ban", "/api/staff/kick", "/api/staff/unban",
                       # THE DIFFICULTY DIALS (game 0.192.0, test_world.py W-10).
                       "/api/server/world/dials",
                       "/api/staff/role", "/api/chat/report", "/api/report/player", "/api/staff/reports",
                       "/api/staff/reports/resolve", "/api/staff/mute", "/api/staff/unmute",
                       "/api/staff/users", "/api/staff/actions", "/api/staff/note",
                       "/api/staff/user/<username>", "/api/character/equip", "/api/character/unequip",
                       "/api/character/consume", "/api/character/revive",
                       "/api/character/respawn", "/api/account", "/api/account/bank", "/api/account/lusions",
                       "/api/bank/items", "/api/bank/gold", "/api/bank/move", "/api/bank/discard",
                       "/api/character/inventory", "/api/character/inventory/move",
                       "/api/character/inventory/discard", "/api/character/inventory/cash",
                       "/api/character/skills", "/api/skill/train", "/api/save", "/api/save",
                       "/api/character", "/api/character/delete", "/api/player/status",
                       "/api/player/status", "/api/shop/buy", "/api/shop/sell", "/api/shop/<shop_id>",
                       "/api/players/online", "/api/presence/ticket", "/api/players/nearby", "/api/status",
                       "/api/server/maintenance", "/api/server/minbuild", "/api/server/pvp", "/api/server/trade",
                       "/api/server/receipts", "/api/server/coowners", "/api/server/coowners", "/api/server/broadcast",
                       "/api/combat/kill", "/api/staff/gold", "/api/staff/level", "/api/staff/skill", "/api/staff/grant", "/api/staff/gifts", "/api/staff/snapshots", "/api/staff/rollback", "/api/staff/teleport", "/api/teleport/ack", "/api/account/email", "/api/account/email", "/api/account/email/verify", "/api/account/name-colour", "/api/auth/register", "/api/auth/login", "/api/auth/session", "/api/auth/resume", "/api/auth/confirm", "/api/auth/logout", "/api/auth/logout-all", "/api/auth/password", "/api/auth/recover", "/api/auth/reset",
                       "/api/kingdom/donate", "/api/cooking/recipe", "/api/cooking/recipes", "/api/smith/status",
                       "/api/smith/quote", "/api/smith/temper", "/api/smith/certify",
                       # economyrules/ and economywatch/ (0.74.0)
                       "/api/economy/rules", "/api/owner/economy/rules", "/api/owner/economy/rules",
                       "/api/owner/economy/flow", "/api/owner/economy/canary", "/api/owner/economy/canary",
                       # serverhealth/ (0.78.0)
                       "/api/server/health",
                       # clienterrors/ (0.88.0)
                       "/api/client/errors", "/api/server/client-errors",
                       # minigames/ (0.93.3)
                       "/api/minigames", "/api/minigames/best", "/api/minigames/enter", "/api/minigames/finish", "/api/minigames/kill",
                       # the top ten (game 0.169.0)
                       "/api/minigames/top",
                       # loot/'s chest (0.93.4)
                       "/api/loot/chest",
                       # accountdelete/ (0.90.0)
                       "/api/account/delete",
                       # googlesignin/ (0.101.0)
                       "/api/auth/google/start", "/api/auth/google/page", "/api/auth/google/finish",
                       "/api/auth/google/poll", "/api/auth/google/register", "/api/auth/google/claim",
                       "/api/account/google",
                       "/api/account/google/link", "/api/account/google/unlink"]), rules)

# =============================================================================
section("P-2  on a bare app, each answers as on the real server")
client_a = app_a.test_client()
res = client_a.get("/api/server/stats", headers=who("boss"))
body = res.get_json() or {}
check("playerstats: the owner gets the report - two players, the owner left out",
      res.status_code == 200 and body["players"]["total"] == 2 and body["players"]["staff_left_out"] == 1, body.get("players"))
res = client_a.get("/api/server/insights", headers=who("boss"))
body = res.get_json() or {}
check("insights: every land handed in, and the next stir from the callable handed in",
      res.status_code == 200 and [r["element"] for r in body["lands"]] == sorted(LANDS)
      and body["next"] == {"element": 3, "name": "ice", "at": 0, "reason": "Ice: handed in."}, body.get("next"))
res = client_a.get("/api/world/events/active", headers=who("ann"))
check("events: any player reads what is on", res.status_code == 200 and res.get_json()["events"] == [], res.get_json())
hidden = [client_a.get(path, headers=who("ann")).status_code
          for path in ("/api/server/stats", "/api/server/insights", "/api/world/events/schedule", "/api/world/events/report")]
check("a player gets the same bare 404 from every owner's route", hidden == [404, 404, 404, 404], hidden)
res = client_a.get("/api/kills?slot=0", headers=who("ann"))
body = res.get_json() or {}
check("killrecord: a character's record - its own slot's kills, most first, and the day counting began",
      res.status_code == 200 and [(k["enemy_id"], k["kills"]) for k in body["kills"]] == [("slime", 5), ("bat", 1)]
      and body["total"] == 6 and body["kinds"] == 2 and body["since"] == 1234 and body["slot"] == 0, body)
res = client_a.get("/api/kills/everyone", headers=who("ann"))
body = res.get_json() or {}
slime = next((k for k in body.get("kills", []) if k["enemy_id"] == "slime"), {})
check("  everyone's - an account's characters added together (ann's 7 beats bo's 6), and ann's own share beside it",
      res.status_code == 200 and slime.get("kills") == 13 and slime.get("top") == "ann" and slime.get("top_kills") == 7
      and slime.get("yours") == 7 and body["players"] == 2, body)
check("  and a bad slot is the 400 it was, in its words",
      client_a.get("/api/kills?slot=9", headers=who("ann")).get_json() == {"error": "Bad Request", "message": "slot must be 0-3"})
res = client_a.post("/api/friends/request", headers=who("boss"), json={"username": "ANN"})
check("friends: boss asks ann - by her name in any case - and it waits",
      res.status_code == 200 and res.get_json() == {"username": "ann", "state": "pending"}, res.get_json())
check("  a second ask is past the one-outstanding limit handed in",
      client_a.post("/api/friends/request", headers=who("boss"), json={"username": "bo"}).get_json()
      == {"error": "Bad Request", "message": "you have 1 requests waiting for an answer; that is the limit"})
res = client_a.post("/api/friends/respond", headers=who("ann"), json={"username": "boss", "accept": True})
listed = client_a.get("/api/friends", headers=who("boss")).get_json() or {}
check("  ann says yes: on boss's list, online by the presence handed in, the limits his",
      res.get_json() == {"username": "boss", "state": "accepted"}
      and [(f["username"], f["online"]) for f in listed.get("friends", [])] == [("ann", True)]
      and listed.get("limits") == {"friends": 100, "pending_sent": 1, "friends_used": 1, "pending_sent_used": 0}, listed)
check("  bo ignores ann, so she cannot ask him - the ignore list handed in",
      client_a.post("/api/friends/request", headers=who("ann"), json={"username": "bo"}).status_code == 403)
check("  and removed, the link is gone both ways",
      client_a.post("/api/friends/remove", headers=who("ann"), json={"username": "boss"}).get_json()
      == {"username": "boss", "state": "none"}
      and client_a.get("/api/friends", headers=who("boss")).get_json()["friends"] == [])


def ann_holds(item_id):
    conn = sqlite3.connect(path_a)
    held = conn.execute("SELECT COALESCE(SUM(quantity), 0) FROM carry_items WHERE user_id = 2 AND slot = 0 AND item_id = ?",
                        (item_id,)).fetchone()[0]
    conn.close()
    return int(held)


def ann_gets(item_id, quantity, position):
    conn = sqlite3.connect(path_a)
    conn.execute("INSERT INTO carry_items VALUES (2, 0, ?, ?, ?)", (position, item_id, quantity))
    conn.commit()
    conn.close()


def fish(slot=0):
    return client_a.post("/api/fishing/catch", headers=who("ann"), json={"slot": slot})


def cook(item_id):
    return client_a.post("/api/cooking/cook", headers=who("ann"), json={"slot": 0, "item_id": item_id})


check("gathering: no rod is the 403 it was", fish().get_json() == {"error": "Forbidden", "message": "You need a fishing rod."})
ann_gets("bronzefishingrod", 1, 0)
check("  a rod and no worms, the other 403", fish().get_json() == {"error": "Forbidden", "message": "You need worms for bait."})
ann_gets("fishingworm", 3, 1)
res = fish()
body = res.get_json() or {}
check("  a rod and worms: the fish lands in a free cell, one worm is spent, the skill handed in pays",
      res.status_code == 200 and body.get("item_id") == "rawmudfish" and body.get("carry_positions") == [2]
      and body.get("fishing_level") == 2 and body.get("levelled_up") is True and ann_holds("fishingworm") == 2
      and body.get("skills", {}).get("fishing") == {"level": 2, "xp": 150}, body)
check("  rolled with the rod's tier from the catalogue handed in, and the fishing level before the cast",
      app_a.config["rolled"] == [(2, 1)], app_a.config["rolled"])
conn = sqlite3.connect(path_a)
tokens, cast_at = conn.execute("SELECT cast_tokens, last_cast_at FROM saves WHERE user_id = 2 AND slot = 0").fetchone()
conn.execute("UPDATE saves SET cast_tokens = 0.2, last_cast_at = ? WHERE user_id = 2 AND slot = 0", (int(time.time() * 1000),))
conn.commit()
conn.close()
check("  the cast bucket paid one token (%g of %g), and the cast's time" % (tokens, gathering.CAST_BUCKET_CAPACITY),
      abs(tokens - (gathering.CAST_BUCKET_CAPACITY - 1.0)) < 1e-6 and cast_at > 0, (tokens, cast_at))
check("  an empty bucket is the 429 it was, in its words",
      fish().get_json() == {"error": "Too Many Requests", "message": "Casts are arriving faster than 0.4 per second."})
conn = sqlite3.connect(path_a)
conn.execute("UPDATE saves SET cast_tokens = 6.0 WHERE user_id = 2 AND slot = 0")
conn.commit()
conn.close()
ann_gets("pebble", 1, 3)
res = fish()
check("  a full bag is the 409 it was - and the worm is NOT spent: nothing was committed",
      res.get_json() == {"error": "Conflict", "message": "Your backpack is full (4 slots)."} and ann_holds("fishingworm") == 2,
      (res.get_json(), ann_holds("fishingworm")))
check("  an empty slot and a bad one, the 404 and 400 they were",
      fish(slot=1).get_json() == {"error": "Not Found", "message": "No character in slot 1."}
      and fish(slot=9).get_json() == {"error": "Bad Request", "message": "slot must be an integer 0-3"})
res = cook("rawmudfish")
body = res.get_json() or {}
check("cooking: the raw fish goes, the dish comes, and cooking XP is paid",
      res.status_code == 200 and body.get("burnt") is False and body.get("output") == "cookedmudfish"
      and ann_holds("rawmudfish") == 0 and ann_holds("cookedmudfish") == 1 and body.get("cooking_level") == 1
      and body.get("skills", {}).get("cooking") == {"level": 1, "xp": 30}, body)
conn = sqlite3.connect(path_a)
conn.execute("DELETE FROM carry_items WHERE item_id = 'pebble'")
conn.execute("INSERT INTO carry_items VALUES (2, 0, 3, 'rawshark', 1)")
conn.commit()
conn.close()
check("  a level too low, the 403 it was, and the fish kept",
      cook("rawshark").get_json() == {"error": "Forbidden", "message": "You need cooking level 40."} and ann_holds("rawshark") == 1)
check("  what is not carried, the 404; what has no recipe, the 409",
      cook("rawtuna").get_json() == {"error": "Not Found", "message": "You are not carrying that."}
      and cook("bronzefishingrod").get_json() == {"error": "Conflict", "message": "That cannot be cooked."})
# BAIT (0.74.0): the best bait carried by the catalogue handed in - a lugworm
# rolls twice - and one of it spent; the worms are kept for later.
conn = sqlite3.connect(path_a)
conn.execute("DELETE FROM carry_items WHERE user_id = 2 AND slot = 0 AND position IN (2, 3)")
conn.execute("INSERT INTO carry_items VALUES (2, 0, 2, 'lugworm', 1)")
conn.commit()
conn.close()
casts = len(app_a.config["rolled"])
res = fish()
body = res.get_json() or {}
check("  a lugworm beside the worms: it is the bait, rolled twice, one spent, the worms kept",
      res.status_code == 200 and body.get("bait") == "lugworm" and len(app_a.config["rolled"]) - casts == 2
      and ann_holds("lugworm") == 0 and ann_holds("fishingworm") == 2 and body.get("item_id") == "rawmudfish", body)
check("  and with the lugworm gone, the worm again, once",
      (fish().get_json() or {}).get("bait") == "fishingworm" and len(app_a.config["rolled"]) - casts == 3
      and ann_holds("fishingworm") == 1)
# Her bag put back as the cooking left it, for the checks below.
conn = sqlite3.connect(path_a)
conn.execute("DELETE FROM carry_items WHERE user_id = 2 AND slot = 0 AND position IN (1, 2, 3)")
conn.executemany("INSERT INTO carry_items VALUES (2, 0, ?, ?, ?)",
                 [(1, "fishingworm", 2), (2, "cookedmudfish", 1), (3, "rawshark", 1)])
conn.commit()
conn.close()


BAGS_MADE = []


def bag_for_bo(entries, made_at=None):
    """A bag rolled for bo (account 3, slot 0) the way a kill makes one -
    stamped() and store_bag() - and its id."""
    conn = sqlite3.connect(path_a)
    now = int(time.time())
    BAGS_MADE.append(1)
    bag_id = "bag%d" % len(BAGS_MADE)
    stored = loot.stamped([{"item_id": i, "quantity": q} for i, q in entries])
    loot.store_bag(conn, bag_id, 3, 0, "slime", stored, now if made_at is None else made_at,
                   prune_before=now - loot.LOOT_BAG_TTL_SECONDS - 3600)
    conn.commit()
    conn.close()
    return bag_id, stored


def take(bag_id, position, as_who="bo"):
    return client_a.post("/api/loot/take", headers=who(as_who), json={"bag_id": bag_id, "position": position})


def bo_gets(item_id, position):
    conn = sqlite3.connect(path_a)
    conn.execute("INSERT INTO carry_items VALUES (3, 0, ?, ?, 1)", (position, item_id))
    conn.commit()
    conn.close()


minted = app_a.config["minted"]
bo_gets("petmage", 0)
bag, stored = bag_for_bo([("smallhealthpotion", 2), ("silvercoin", 3), ("petmage", 1), ("smallhealthpotion", 1)]
                         + [("pebble", 1)] * 7)
check("loot: a roll past %d cells is stored cut to them, each entry with its cell" % loot.LOOT_BAG_CAPACITY,
      [e["position"] for e in stored] == list(range(loot.LOOT_BAG_CAPACITY)), stored)
res = take(bag, 0)
body = res.get_json() or {}
check("  a potion goes into the backpack handed in, and is held from trade there",
      res.status_code == 200 and body.get("credited") == "inventory" and body.get("carry_positions") == [1]
      and body.get("granted_quantity") == 2 and minted["holds"] == [(3, "smallhealthpotion", 2)], body)
check("  the same cell again is the 404 it was - a second take changes nothing",
      take(bag, 0).get_json() == {"error": "Not Found", "message": "Nothing in that slot of the bag."})
body = take(bag, 1).get_json() or {}
check("  three silver coins are 150 gold, through the gold ledger handed in, as loot",
      body.get("credited") == "gold" and body.get("gold_amount") == 150 and minted["gold"] == [(3, 0, 150, "loot")], body)
body = take(bag, 2).get_json() or {}
check("  a pet bo already holds is 20 lusions instead, through the lusion ledger",
      body.get("duplicate_pet") is True and body.get("credited") == "lusions" and body.get("granted_item_id") == "lusions"
      and body.get("granted_quantity") == 20 and body.get("lusions") == 20
      and minted["lusions"] == [(3, 0, 20, "duplicate_pet")], body)
check("  a cell past the bag's is the 400 it was, in its words",
      take(bag, loot.LOOT_BAG_CAPACITY).get_json()
      == {"error": "Bad Request", "message": "position must be an integer 0-%d" % (loot.LOOT_BAG_CAPACITY - 1)})
check("  and somebody else's bag is the same 404 as no bag at all",
      take(bag, 3, as_who="ann").get_json() == {"error": "Not Found", "message": "No such loot bag."}
      and take("nosuchbag", 3).get_json() == {"error": "Not Found", "message": "No such loot bag."})
res = client_a.get("/api/loot/bag?bag_id=%s" % bag, headers=who("bo"))
body = res.get_json() or {}
check("  what is left: cells 3 to 8, the monster, the slot",
      res.status_code == 200 and [c["position"] for c in body.get("contents", [])] == list(range(3, loot.LOOT_BAG_CAPACITY))
      and body.get("enemy_id") == "slime" and body.get("slot") == 0, body)
check("  and asked with no bag, the 400 it was",
      client_a.get("/api/loot/bag", headers=who("bo")).get_json() == {"error": "Bad Request", "message": "bag_id is required"})
bo_gets("pebble", 2)
bo_gets("pebble", 3)
res = take(bag, 3)
check("  a full backpack is the 409 it was, and the potion stays in the bag",
      res.get_json() == {"error": "Conflict", "message": "Your backpack is full (4 slots)."}
      and 3 in [c["position"] for c in client_a.get("/api/loot/bag?bag_id=%s" % bag, headers=who("bo")).get_json()["contents"]])
old_bag, _stored = bag_for_bo([("silvercoin", 1)], made_at=int(time.time()) - loot.LOOT_BAG_TTL_SECONDS - 5)
check("  a bag past its %d seconds is the 410 it was, and gone after" % loot.LOOT_BAG_TTL_SECONDS,
      take(old_bag, 0).get_json() == {"error": "Gone", "message": "That loot bag has expired."}
      and client_a.get("/api/loot/bag?bag_id=%s" % old_bag, headers=who("bo")).status_code == 404)
last_bag, _stored = bag_for_bo([("silvercoin", 2)])
body = take(last_bag, 0).get_json() or {}
check("  the last thing out empties the bag, and the bag goes with it",
      body.get("bag_empty") is True and body.get("gold_amount") == 100
      and client_a.get("/api/loot/bag?bag_id=%s" % last_bag, headers=who("bo")).status_code == 404, body)


def guild_post(as_who, path, body):
    res = client_a.post(path, headers=who(as_who), json=body)
    return res.status_code, res.get_json() or {}


def guild_of(as_who):
    return client_a.get("/api/guild", headers=who(as_who)).get_json() or {}


conn = sqlite3.connect(path_a)
conn.execute("UPDATE saves SET gold = 3000, name = 'Ann' WHERE user_id = 2 AND slot = 0")
conn.execute("INSERT INTO sessions (user_id, last_seen_at) VALUES (2, ?)", (int(time.time()),))
conn.commit()
conn.close()
app_a.config["bank"][2] = 4000
gold_before = len(minted["gold"])
code, body = guild_post("ann", "/api/guild/create", {"name": "The Crowned", "slot": 0})
check("guilds: ann founds one - %d gold, the carried 3000 first, then 2000 from the bank, both burned"
      % guilds.GUILD_FOUND_COST,
      code == 200 and body.get("rank") == "leader" and body.get("from_carried") == 3000 and body.get("from_bank") == 2000
      and body.get("carried_gold") == 0 and body.get("bank_gold") == 2000
      and minted["gold"][gold_before:] == [(2, 0, -3000, "guild_found"), (2, "bank", -2000, "guild_found")], body)
crowned = body.get("guild", {})
check("  the guild as every route returns it: tagged, on the roster as she plays, online by the window handed in",
      crowned.get("tag") == "THE CROWNED" and crowned.get("capacity") == 50
      and [(m["username"], m["rank"], m["online"], m["character"]) for m in crowned.get("members", [])]
      == [("ann", "leader", True, "Ann")], crowned)
check("  a second founding is the 409 it was, a bad name the 400",
      guild_post("ann", "/api/guild/create", {"name": "Another", "slot": 0})[0] == 409
      and guild_post("bo", "/api/guild/create", {"name": "x", "slot": 0})[1].get("message", "").startswith(
          "a guild name is 3 to 12 characters"))
check("  and an empty slot pays nothing: the 404 it was",
      guild_post("bo", "/api/guild/create", {"name": "Bo's Lot", "slot": 0})
      == (404, {"error": "Not Found", "message": "That slot is empty."}))
guild_post("ann", "/api/guild/invite", {"username": "bo"})
check("  invited, bo sees it waiting",
      [i["guild"] for i in guild_of("bo").get("invites", [])] == ["The Crowned"], guild_of("bo"))
code, body = guild_post("bo", "/api/guild/respond", {"guild": "the crowned", "accept": True})
check("  accepted - by the name in any case - he is a member",
      code == 200 and body.get("state") == "joined" and body.get("guild", {}).get("size") == 2, body)
code, body = guild_post("ann", "/api/guild/rank", {"username": "bo", "rank": "officer"})
check("  the leader makes him an officer", code == 200 and body.get("rank") == "officer", body)
check("  an officer cannot remove the leader: the same 404 as no such member",
      guild_post("bo", "/api/guild/kick", {"username": "ann"}) == (404, {"error": "Not Found", "message": "Not found."}))
check("  and the leader cannot walk out on him",
      guild_post("ann", "/api/guild/leave", {})[1].get("message")
      == "make somebody else the leader first, or disband the guild")
check("  its history, newest first",
      [e["kind"] for e in guild_of("ann").get("guild", {}).get("activity", [])]
      == ["promoted", "joined", "invited", "founded"], guild_of("ann"))
code, body = guild_post("boss", "/api/staff/guild", {"guild": "The Crowned", "action": "rename", "name": "The First",
                                                     "reason": "a test"})
check("staff: renamed, on the moderation log handed in, and in the guild's history without who did it",
      code == 200 and body == {"guild": "The First", "was": "The Crowned", "state": "renamed"}
      and app_a.config["staff_log"] == ["boss guild_rename The Crowned: -> The First: a test"]
      and guild_of("bo").get("guild", {}).get("activity", [{}])[0] == {
          "at": guild_of("bo")["guild"]["activity"][0]["at"], "kind": "renamed", "actor": "", "target": "The First",
          "detail": "The Crowned"}, (body, app_a.config["staff_log"]))
check("  and the old name no longer finds it",
      guild_post("boss", "/api/staff/guild", {"guild": "The Crowned", "action": "disband", "reason": "x"})[0] == 404)
listed = client_a.get("/api/guild/list", headers=who("boss")).get_json() or {}
check("  the staff list: one guild, its size and leader, and the owner may take it down",
      [(r["name"], r["size"], r["leader"]) for r in listed.get("guilds", [])] == [("The First", 2, "ann")]
      and listed.get("may_disband") is True, listed)
check("  and nobody else is shown the list",
      client_a.get("/api/guild/list", headers=who("ann")).status_code == 404)
code, body = guild_post("ann", "/api/guild/disband", {})
check("the leader takes it down: both out, and the guild gone",
      code == 200 and body.get("members_removed") == 2 and guild_of("bo").get("in_guild") is False
      and client_a.get("/api/guild/list", headers=who("boss")).get_json()["guilds"] == [], body)


def party_post(as_who, path, body):
    res = client_a.post(path, headers=who(as_who), json=body)
    return res.status_code, res.get_json() or {}


def party_of(as_who):
    return client_a.get("/api/party", headers=who(as_who)).get_json() or {}


check("parties: bo ignores ann, so her invitation is the 403 it was - the ignore list handed in",
      party_post("ann", "/api/party/invite", {"username": "bo"})
      == (403, {"error": "Forbidden", "message": "bo is not taking party invites from you."}))
code, body = party_post("boss", "/api/party/invite", {"username": "ann"})
check("  boss asks ann, and she sees it waiting",
      code == 200 and body.get("expires_in") == parties.services.PARTY_INVITE_SECONDS
      and [i["from"] for i in party_of("ann").get("invites", [])] == ["boss"], body)
code, body = party_post("ann", "/api/party/respond", {"from": "boss", "accept": True})
members = (body.get("party") or {}).get("members", [])
check("  she says yes: the party is made with boss leading, and her on it as she plays, online",
      code == 200 and body.get("state") == "joined"
      and [(m["username"], m["leader"], m["online"], m["character"]) for m in members]
      == [("boss", True, False, ""), ("ann", False, True, "Ann")], body)
check("  only the leader invites",
      party_post("ann", "/api/party/invite", {"username": "bo"})
      == (400, {"error": "Bad Request", "message": "only the party's leader can invite"}))
code, body = party_post("boss", "/api/party/lead", {"username": "ann"})
check("  boss hands it on to ann", code == 200 and body.get("party", {}).get("leader") == "ann", body)
check("  and no longer leading, he cannot remove anybody",
      party_post("boss", "/api/party/kick", {"username": "ann"})
      == (404, {"error": "Not Found", "message": "You are not leading a party."}))
code, body = party_post("ann", "/api/party/kick", {"username": "boss"})
check("  ann removes him: down to one, the party is gone",
      code == 200 and body.get("disbanded") is True and body.get("party") is None
      and party_of("boss").get("party") is None, body)
check("  and an answer to nobody's invitation is the 404 it was",
      party_post("ann", "/api/party/respond", {"from": "bo", "accept": True})
      == (404, {"error": "Not Found", "message": "No invitation from them - it may have run out."}))
check("party voice: in no party, the 409 it was",
      client_a.get("/api/party/voice", headers=who("ann")).get_json()
      == {"error": "Conflict", "message": "Voice is for parties: invite somebody first."})
party_post("boss", "/api/party/invite", {"username": "ann"})
party_post("ann", "/api/party/respond", {"from": "boss", "accept": True})
relay = app_a.config["relay"]
body = client_a.get("/api/party/voice", headers=who("ann")).get_json() or {}
urls = [u for server in body.get("ice_servers", []) for u in server["urls"]]
check("  in one: the relay handed in is asked once, for a day, and port 53 is dropped from its answer",
      body.get("policy") == "relay" and relay["asked"] == 1 and relay["ttl"] == parties.VOICE_TURN_TTL
      and "stun:stun.example.com:53" not in urls and "turn:turn.example.com:3478?transport=udp" in urls
      and body.get("expires_at", 0) - time.time() > 23 * 3600, (body, relay))
again = client_a.get("/api/party/voice", headers=who("ann")).get_json() or {}
check("  asked again, the same credentials, and the relay is not asked twice",
      again.get("ice_servers") == body.get("ice_servers") and relay["asked"] == 1, relay)
relay["mode"] = ""
check("  and with no TURN key in the settings handed in, the 503 it was",
      client_a.get("/api/party/voice", headers=who("boss")).get_json()
      == {"error": "Service Unavailable", "message": "Voice is not set up on this server yet."})


def say(as_who, body, **more):
    res = client_a.post("/api/chat/send", headers=who(as_who), json=dict(body=body, **more))
    return res.status_code, res.get_json() or {}


def heard(as_who, channel="world", since=0, **more):
    query = "&".join(["channel=%s" % channel, "since=%d" % since] + ["%s=%s" % kv for kv in more.items()])
    return client_a.get("/api/chat?" + query, headers=who(as_who)).get_json() or {}


talk = app_a.config["talk"]
code, body = say("ann", "hello  world")
check("chat: a line said in world, cleaned by the text rule handed in",
      code == 200 and body.get("body") == "hello world" and body.get("channel") == "world", body)
lines = heard("bo").get("messages", [])
check("  and read back by another, in the shape every chat line has",
      [(m["by"], m["body"], m["channel"]) for m in lines] == [("ann", "hello world", "world")], lines)
talk["muted"].add("bo")
check("  a muted account is the 403 it was, in the words handed in",
      say("bo", "let me speak")[1].get("message") == "Muted: a test")
talk["muted"].clear()
conn = sqlite3.connect(path_a)
conn.execute("UPDATE users SET chat_tokens = 0, last_chat_at = ? WHERE id = 3", (int(time.time() * 1000),))
conn.commit()
conn.close()
check("  an empty flood bucket is the 429 it was",
      say("bo", "too soon")[0] == 429)
conn = sqlite3.connect(path_a)
conn.execute("UPDATE users SET chat_tokens = 8 WHERE id = 3")
conn.commit()
conn.close()
for n in range(4):
    say("ann", "line %d" % n)
check("  the tail kept per channel is the tunable handed in, asked on every line (%d here)" % talk["keep"],
      [m["body"] for m in heard("bo").get("messages", [])] == ["line 1", "line 2", "line 3"],
      heard("bo").get("messages"))
code, body = client_a.post("/api/ignores", headers=who("bo"), json={"username": "ann"}).status_code, None
check("ignores: bo stops hearing ann - in world, and her whispers to him are refused",
      code == 200 and heard("bo").get("messages") == []
      and say("ann", "psst", channel="private", to="bo")
      == (403, {"error": "Forbidden", "message": "bo is not taking whispers from you."}))
check("  and the ignore list says so",
      [i["username"] for i in client_a.get("/api/ignores", headers=who("bo")).get_json().get("ignored", [])] == ["ann"])
check("  staff cannot be ignored",
      client_a.post("/api/ignores", headers=who("ann"), json={"username": "boss"}).status_code == 403)
talk["ignore_limit"] = 0
check("  and the limit is the tunable handed in, asked each time",
      client_a.post("/api/ignores", headers=who("ann"), json={"username": "bo"}).status_code == 409)
talk["ignore_limit"] = 200
check("  heard again once taken back",
      client_a.post("/api/ignores/remove", headers=who("bo"), json={"username": "ann"}).get_json().get("was_ignored") is True
      and len(heard("bo").get("messages", [])) == 3)
feed = heard("bo")
doomed = feed["messages"][-1]["id"]
res = client_a.post("/api/chat/delete", headers=who("boss"), json={"id": doomed})
later = heard("bo", since=int(feed["latest_id"]))
check("  staff take a line down: on the moderation log, and a reader past it is told",
      res.status_code == 200 and doomed in later.get("removed", [])
      and app_a.config["staff_log"][-1].startswith("boss chat_delete ann"), (res.get_json(), later))
check("  and nobody else may", client_a.post("/api/chat/delete", headers=who("ann"), json={"id": 1}).status_code == 404)
if chat.services.PILLOW_AVAILABLE:
    res = client_a.post("/api/chat/image", headers=who("ann"), json={"url": "http://pictures.example/red.png"})
    picture = res.get_json() or {}
    check("pictures: a link is fetched by the call handed in, decoded and kept",
          res.status_code == 200 and picture.get("kind") == "still" and picture.get("width") == 4
          and talk["fetched"] == ["http://pictures.example/red.png"], picture)
    image_path = "/api/chat/image/%s" % picture.get("id", "")
    check("  its maker may load it, and somebody shown no line with it may not",
          client_a.get(image_path, headers=who("ann")).status_code == 200
          and client_a.get(image_path, headers=who("bo")).status_code == 404)
    check("  a second within the cooldown is the 429 it was",
          client_a.post("/api/chat/image", headers=who("ann"), json={"url": "http://pictures.example/again.png"})
          .status_code == 429)
    say("ann", "", image=picture.get("id", ""))
    check("  once it is in a world line, everybody may load it",
          client_a.get(image_path, headers=who("bo")).status_code == 200)
else:
    print("  skip  pictures: this machine has no Pillow")
def trade_post(as_who, path, body=None):
    res = client_a.post(path, headers=who(as_who), json=body or {})
    return res.status_code, res.get_json() or {}


def purse_of(user_id):
    conn = sqlite3.connect(path_a)
    gold = conn.execute("SELECT gold FROM saves WHERE user_id = ? AND slot = 0", (user_id,)).fetchone()[0]
    conn.close()
    return int(gold)


def bag_of(user_id):
    conn = sqlite3.connect(path_a)
    rows = conn.execute("SELECT item_id, SUM(quantity) FROM carry_items WHERE user_id = ? AND slot = 0"
                        " GROUP BY item_id ORDER BY item_id", (user_id,)).fetchall()
    conn.close()
    return dict(rows)


# Two fresh bags and two purses: ann carries a raw shark and an old crown she
# found a moment ago, bo three pebbles and 500 gold.
conn = sqlite3.connect(path_a)
conn.row_factory = sqlite3.Row
conn.execute("DELETE FROM carry_items WHERE user_id IN (2, 3)")
conn.execute("UPDATE saves SET gold = 100 WHERE user_id = 2 AND slot = 0")
conn.execute("INSERT INTO saves (user_id, slot, class_id, level, area, updated_at, gold, name)"
             " VALUES (3, 0, 'mage', 3, 'field', ?, 500, 'Bo')", (int(time.time()),))
conn.executemany("INSERT INTO carry_items VALUES (?, 0, ?, ?, ?)",
                 [(2, 0, "rawshark", 1), (2, 1, "crown", 1), (3, 0, "pebble", 3)])
trade.place_hold(conn, TradeCatalogue, 2, "crown")
trade.place_hold(conn, TradeCatalogue, 2, "pebble")
conn.commit()
holds = [tuple(r) for r in conn.execute("SELECT user_id, item_id FROM trade_holds")]
conn.close()
check("trade: a fresh find of the mythic tier is held, and an ordinary one is not",
      holds == [(2, "crown")], holds)
app_a.config["trading"] = False
check("  with the owner's switch handed in off, a new trade is the 503 it was",
      trade_post("bo", "/api/trade/offer", {"slot": 0, "username": "ann"})[0] == 503)
app_a.config["trading"] = True
check("  bo ignores ann, so her trade is the 403 it was - the ignore list handed in",
      trade_post("ann", "/api/trade/offer", {"slot": 0, "username": "bo"})
      == (403, {"error": "Forbidden", "message": "bo is not taking trades from you."}))
check("  and nobody trades with somebody the presence handed in has not seen",
      trade_post("bo", "/api/trade/offer", {"slot": 0, "username": "boss"})
      == (400, {"error": "Bad Request", "message": "boss is not online."}))
code, body = trade_post("bo", "/api/trade/offer", {"slot": 0, "username": "ANN"})
check("  bo asks ann - by her name in any case - with the character she plays, both shown online",
      code == 200 and body.get("state") == "open" and body.get("revision") == 0
      and (body["a"]["username"], body["b"]["username"], body["b"]["name"], body["b"]["slot"]) == ("bo", "ann", "Ann", 0)
      and body["a"]["online"] is True and body["b"]["online"] is True, body)
check("  a second while one is open is the 409 it was",
      trade_post("bo", "/api/trade/offer", {"slot": 0, "username": "ann"})
      == (409, {"error": "Conflict", "message": "Already in a trade."}))
check("  what bo does not carry, and gold he does not have, the 400s they were",
      trade_post("bo", "/api/trade/update", {"items": [{"item_id": "crown", "quantity": 1}]})[1].get("message")
      == "You only have 0 x crown."
      and trade_post("bo", "/api/trade/update", {"gold": 600})[1].get("message") == "You only have 500 gold.")
code, body = trade_post("bo", "/api/trade/update", {"items": [{"item_id": "pebble", "quantity": 1}], "gold": 200})
check("  bo puts up a pebble and 200 gold: valued by the catalogue handed in, ann's cut quoted from it",
      code == 200 and body.get("revision") == 1 and body["a"]["offering_value"] == 202
      and body["b"]["tax"] == 20 and body["a"]["tax"] == 0, body)
code, body = trade_post("ann", "/api/trade/update", {"items": [{"item_id": "crown", "quantity": 1}]})
check("  the crown ann found a moment ago waits its %d hours, and says so" % (trade.TRADE_HOLD_SECONDS // 3600),
      code == 400 and body.get("message", "").startswith(
          "Old Crown was found less than 48 hours ago and can be traded in 48 hours."), body)
code, body = trade_post("ann", "/api/trade/update", {"items": [{"item_id": "rawshark", "quantity": 1}]})
check("  she puts up the shark instead, and the revision moves", code == 200 and body.get("revision") == 2, body)
code, body = trade_post("ann", "/api/trade/confirm", {"revision": 1})
check("  an accept of an offer she was not shown is the 409 it was, with the offer as it stands",
      code == 409 and body.get("message") == "The offer changed. Look at it again before you accept."
      and body.get("trade", {}).get("revision") == 2, body)
code, body = trade_post("bo", "/api/trade/confirm", {"revision": 2})
check("  bo accepts what he saw", code == 200 and body["a"]["confirmed"] is True and body["b"]["confirmed"] is False, body)
code, body = trade_post("ann", "/api/trade/confirm", {"revision": 2})
check("  and ann's accept runs it: both crossed, both taxed on what they received",
      code == 200 and body.get("state") == "done" and body.get("tax_paid") == {"a": 3, "b": 20}
      and body.get("kingdom_take") == 23 and body["a"]["gold"] == 297 and body["b"]["gold"] == 280
      and bag_of(2) == {"crown": 1, "pebble": 1} and bag_of(3) == {"pebble": 2, "rawshark": 1}
      and (purse_of(2), purse_of(3)) == (280, 297), (body, bag_of(2), bag_of(3)))
conn = sqlite3.connect(path_a)
burned = conn.execute("SELECT user_id, delta, reason FROM gold_ledger ORDER BY id").fetchall()
conn.close()
check("  the cut burned through the gold ledger handed in - and the transfer wrote no row",
      burned == [(3, -3, "kingdom_tax"), (2, -20, "kingdom_tax")], burned)
check("  taken bag before keys, every time, and both bags flagged to be read again",
      app_a.config["took"] == [True, True] and app_a.config["resynced"] == [body.get("trade_id")],
      (app_a.config["took"], app_a.config["resynced"]))
history = client_a.get("/api/trade/history", headers=who("ann")).get_json() or {}
line = (history.get("trades") or [{}])[0]
check("  ann's history says it from her side: who with, on which character, what went each way, her cut",
      len(history.get("trades", [])) == 1 and line.get("with") == "bo" and line.get("with_name") == "Bo"
      and line.get("character") == "Ann" and line.get("gave") == [{"item_id": "rawshark", "quantity": 1}]
      and line.get("got") == [{"item_id": "pebble", "quantity": 1}] and line.get("gold_got") == 200
      and line.get("tax") == 20, history)
current = client_a.get("/api/trade", headers=who("ann")).get_json() or {}
check("  and the window, asked after, says how the last one ended",
      current.get("trade") is None and current.get("last") == {"trade_id": body.get("trade_id"), "state": "done"}, current)
trade_post("bo", "/api/trade/offer", {"slot": 0, "username": "ann"})
code, body = trade_post("ann", "/api/trade/cancel")
check("  either side calls one off; a second time there is nothing to",
      code == 200 and body.get("cancelled") is True and trade_post("ann", "/api/trade/cancel")[1] == {"cancelled": False})
staff = client_a.get("/api/staff/trades?username=bo", headers=who("boss")).get_json() or {}
check("staff: an account's trades, worded from its side, and the tally - through the reach handed in",
      [t["state"] for t in staff.get("trades", [])] == ["cancelled", "done"]
      and staff.get("summary") == {"open": 0, "done": 1, "cancelled": 1} and staff.get("more") is False
      and staff["trades"][1].get("gave") == [{"item_id": "pebble", "quantity": 1}], staff)
check("  a page and its cursor",
      (client_a.get("/api/staff/trades?username=bo&limit=1", headers=who("boss")).get_json() or {}).get("more") is True)
check("  nobody else is shown them, and nobody is no account",
      client_a.get("/api/staff/trades?username=bo", headers=who("ann")).status_code == 404
      and client_a.get("/api/staff/trades?username=nobody", headers=who("boss")).status_code == 404)

# The board reads the ledgers: the two cuts above, and boss, who has only ever
# paid in lusions. bo is in a guild of his own.
conn = sqlite3.connect(path_a)
conn.execute("INSERT INTO lusion_ledger (at, user_id, slot, delta, reason) VALUES (?, 1, NULL, -5, 'revive')",
             (int(time.time()),))
conn.execute("UPDATE users SET deaths = 2 WHERE id = 1")
conn.execute("UPDATE users SET deaths = 1 WHERE id = 2")
conn.execute("INSERT INTO guilds (id, name, folded, founded_by, created_at) VALUES (50, 'Fishers', 'fishers', 'bo', 0)")
conn.execute("INSERT INTO guild_members VALUES (3, 50, 'leader', 0)")
conn.commit()
conn.close()
board = client_a.get("/api/economy/kingdom", headers=who("ann")).get_json() or {}
check("kingdom: what the realm took - the cuts, by reason, and the lusions in a column of their own",
      (board.get("total"), board.get("total_taxed"), board.get("total_lusions"), board.get("total_deaths"))
      == (23, 23, 5, 3) and board.get("by_reason") == {"kingdom_tax": 23}
      and board.get("lusions_by_reason") == {"revive": 5}, board)
check("  ranked by gold, lusions breaking the tie - and somebody who only paid in lusions is on it",
      [(e["username"], e["contributed"], e["lusions"], e["rank"]) for e in board.get("top", [])]
      == [("ann", 20, 0, 1), ("bo", 3, 0, 2), ("boss", 0, 5, 3)] and board.get("contributors") == 3, board.get("top"))
check("  the guilds' board, tagged by the guild_tag handed in, and ann's own line",
      board.get("guilds") == [{"name": "Fishers", "tag": "FISHERS", "contributed": 3, "lusions": 0, "deaths": 0,
                               "members": 1, "rank": 1}]
      and board.get("your_guild") is None and board.get("you", {}).get("rank") == 1
      and board.get("you", {}).get("deaths") == 1, board)
check("  bo's line, and his guild's, are his",
      ((client_a.get("/api/economy/kingdom", headers=who("bo")).get_json() or {}).get("your_guild") or {}).get("name")
      == "Fishers")
conn = sqlite3.connect(path_a)
conn.execute("INSERT INTO gold_ledger (at, user_id, slot, delta, reason) VALUES (?, 2, 0, -100, 'shop')",
             (int(time.time()),))
conn.commit()
conn.close()
again = client_a.get("/api/economy/kingdom", headers=who("ann")).get_json() or {}
app_a.config["kingdom"].cache_clear()
fresh = client_a.get("/api/economy/kingdom", headers=who("ann")).get_json() or {}
check("  the shared half is kept for %ds; the cache_clear() handed back drops it"
      % kingdom.KINGDOM_BOARD_CACHE_SECONDS,
      again.get("total") == 23 and fresh.get("total") == 123
      and fresh.get("by_reason") == {"shop": 100, "kingdom_tax": 23}, (again.get("total"), fresh.get("total")))


# PATRONAGE (0.74.0): a gift to the crown, through the ledger handed in, for
# a title from the catalogue handed in.
def give(body, as_who="ann"):
    res = client_a.post("/api/kingdom/donate", headers=who(as_who), json=body)
    return res.status_code, res.get_json() or {}


def gifts_rows():
    conn = sqlite3.connect(path_a)
    rows = conn.execute("SELECT delta, reason FROM gold_ledger WHERE reason = 'donation' ORDER BY id").fetchall()
    conn.close()
    return rows


def ann_gold():
    conn = sqlite3.connect(path_a)
    gold = conn.execute("SELECT gold FROM saves WHERE user_id = 2 AND slot = 0").fetchone()[0]
    conn.close()
    return gold


conn = sqlite3.connect(path_a)
conn.execute("UPDATE saves SET gold = 200 WHERE user_id = 2 AND slot = 0")
conn.commit()
conn.close()
gifts = len(gifts_rows())
check("patronage: the 400s and the 404 - under the smallest gift, past the purse, not a whole number, no character",
      give({"slot": 0, "amount": 5}) == (400, {"error": "Bad Request",
                                               "message": "The smallest gift the crown takes is 10 gold."})
      and give({"slot": 0, "amount": 1000}) == (400, {"error": "Bad Request",
                                                      "message": "That is 1000 gold and you have 200."})
      and give({"slot": 0, "amount": 10.5})[0] == 400 and give({"slot": 0, "amount": True})[0] == 400
      and give({"slot": 0})[0] == 400 and give({"slot": 9, "amount": 50})[0] == 400
      and give({"slot": 2, "amount": 50}) == (404, {"error": "Not Found", "message": "No character in slot 2."})
      and len(gifts_rows()) == gifts and ann_gold() == 200)
code, body = give({"slot": 0, "amount": 60.0})
check("  sixty given: burned through the ledger handed in, a Patron at fifty, the Benefactor next at five hundred",
      (code, body) == (200, {"donated": 60, "title": "Patron", "next_title": "Benefactor", "next_at": 500, "gold": 140})
      and gifts_rows()[gifts:] == [(-60, "donation")],
      body)
board = client_a.get("/api/economy/kingdom", headers=who("ann")).get_json() or {}
check("  and on the board at once, the snapshot dropped: ann's row titled, bo's and boss's not, her own line too",
      [(e["username"], e["title"]) for e in board.get("top", [])] == [("ann", "Patron"), ("bo", ""), ("boss", "")]
      and board["top"][0]["contributed"] == 180
      and {k: board.get("you", {}).get(k) for k in ("donated", "title", "next_title", "next_at")}
      == {"donated": 60, "title": "Patron", "next_title": "Benefactor", "next_at": 500}, board.get("top"))
check("  and somebody who never gave has no title, and the first one to reach for",
      {k: (client_a.get("/api/economy/kingdom", headers=who("bo")).get_json() or {}).get("you", {}).get(k)
       for k in ("donated", "title", "next_title", "next_at")}
      == {"donated": 0, "title": "", "next_title": "Patron", "next_at": 50})
def world_view():
    res = client_a.get("/api/server/world", headers=who("boss"))
    return res.status_code, res.get_json() or {}


def world_post(path, body):
    res = client_a.post(path, headers=who("boss"), json=body)
    return res.status_code, res.get_json() or {}


def stir_for(enemy_id):
    with app_a.app_context():
        return app_a.config["world"].stir_for(app_a.config["world_db"](), enemy_id)


WIND_TEXT = ("The wind lands stir for 3 hours: wind monsters hit 25% harder, have 50% more health, move 15% faster"
             " and drop loot 1.5x as often, and wind resistance counts 1.5x. In the Big Field its monsters swell 2x.")
# A day's hunting: one paid kill in every land but wind.
conn = sqlite3.connect(path_a)
conn.executemany("INSERT INTO kill_reports (user_id, slot, enemy_id, at) VALUES (2, 0, ?, ?)",
                 [("e%d" % land, int(time.time()) - 60) for land in (1, 2, 3, 5, 6, 7)])
conn.commit()
conn.close()
world_said = app_a.config["world_said"]
code, view = world_view()
check("world: the owner's view - the settings as shipped, with no row; the least hunted land stirs, and says so",
      code == 200 and view.get("settings") == world.WORLD_DEFAULTS
      and (view["state"]["tick"], view["state"]["element"], view["state"]["name"]) == (1, 4, "wind")
      and view["state"]["ends_at"] - view["state"]["started_at"] == 3 * 3600 and world_said == [WIND_TEXT], (view, world_said))
check("  each land's hunting from the kills handed in, the last stirs, the limits, and the next and why",
      [land["kills"] for land in view.get("lands", [])] == [1, 1, 1, 0, 1, 1, 1]
      and [r["tick"] for r in view.get("recent", [])] == [1] and view.get("limits", {}).get("health_percent") == [0, 200]
      and view.get("next", {}).get("element") in (1, 2, 3, 5, 6, 7)
      and view.get("next", {}).get("reason", "").endswith(": the least hunted in the last day."), view)
check("  asked again inside the stir, the same stir - and nobody else sees it",
      world_view()[1].get("state", {}).get("tick") == 1 and len(world_said) == 1
      and client_a.get("/api/server/world", headers=who("ann")).status_code == 404)
check("  a kill of the stirring land's monster drops 1.5x as often; any other is ordinary",
      stir_for("e4") == (1.5, 1.0) and stir_for("e1") == (1.0, 1.0), (stir_for("e4"), stir_for("e1")))
check("  a setting that is not one, or out of its range, is the 400 it was",
      world_post("/api/server/world", {"hours": 0})
      == (400, {"error": "Bad Request", "message": "hours is a whole number from 1 to 24"})
      and world_post("/api/server/world", {"color": "red"})[1].get("message")
      == "color is not a setting of the stirring lands")
code, body = world_post("/api/server/world", {"on": False, "xp_on": True})
check("  switched off: stored, still, on the moderation log handed in - and a kill is ordinary",
      code == 200 and {k: v for k, v in body.get("state", {}).items() if k not in ("dials", "now")}
      == {"on": False, "tick": 0, "element": 0} and body["state"].get("dials") == {}
      and world_said[-1] == "The lands grow still." and app_a.config["staff_log"][-1] == "boss world server: on=False, xp_on=True"
      and stir_for("e4") == (1.0, 1.0), (body.get("state"), world_said, app_a.config["staff_log"][-1:]))
code, body = world_post("/api/server/world", {"on": True})
check("  on again, the stir still running is said again, with the XP now on",
      code == 200 and body["state"]["tick"] == 1 and world_said[-1].startswith("The wind lands stir for 3 hours:")
      and "give 25% more XP" in world_said[-1] and stir_for("e4") == (1.5, 1.25), world_said[-1:])
code, body = world_post("/api/server/world/stir", {"element": 6})
check("  the owner stirs fire by hand: the wind's stir ends now, a whole fire stir begins, announced and logged",
      code == 200 and (body["state"]["tick"], body["state"]["name"]) == (2, "fire")
      and body["recent"][0]["chosen_by"] == "boss" and body["recent"][1]["ends_at"] <= int(time.time())
      and world_said[-1].startswith("The fire lands stir for 3 hours:")
      and app_a.config["staff_log"][-1] == "boss world server: stirred the fire lands", body.get("recent"))
check("  not one of the seven lands is the 400 it was",
      world_post("/api/server/world/stir", {"element": 9})[0] == 400)
app_a.config["world_insights"] = types.SimpleNamespace(
    choose=lambda _db, candidates, _hunts, _chooser, _now: (7, [], {}),
    reason=lambda land, *_rest: "Water: the insights' choice.")
check("  the insights handed in, asked when they are wanted, choose the next land and say why",
      world_view()[1].get("next", {}).get("reason") == "Water: the insights' choice."
      and world_view()[1]["next"]["element"] == 7, world_view()[1].get("next"))
app_a.config["world_events"] = types.SimpleNamespace(
    forced_stir=lambda _db, now=None: {"id": 7, "land": 2, "ends_at": int(time.time()) + 600, "name": "Light Week"},
    kill_scales=lambda _db, element, stirring: (2.0, 1.0), ceiling=lambda bags, xp: (min(bags, 3.0), min(xp, 3.0)))
code, view = world_view()
check("  a stir event handed in wins: its land stirs until it ends, and a kill is paid its scale, held to the ceiling",
      (view["state"]["tick"], view["state"]["name"]) == (3, "light") and view["recent"][0]["chosen_by"] == "event #7"
      and view["next"]["reason"] == "Light: Light Week is on then."
      and stir_for("e2") == (3.0, 1.25) and stir_for("e1") == (2.0, 1.0), (view.get("state"), stir_for("e2")))
app_a.config["world_events"] = None
app_a.config["world_insights"] = None
def staff_post(path, body, as_who="boss", method="post"):
    res = getattr(client_a, method)(path, headers=who(as_who), json=body)
    return res.status_code, res.get_json() or {}


def column(user_id, name):
    conn = sqlite3.connect(path_a)
    value = conn.execute("SELECT %s FROM users WHERE id = ?" % name, (user_id,)).fetchone()[0]
    conn.close()
    return value


def sessions_of(user_id, live=0):
    conn = sqlite3.connect(path_a)
    if live:
        conn.executemany("INSERT INTO sessions (user_id, last_seen_at, expires_at) VALUES (?, ?, ?)",
                         [(user_id, int(time.time()), int(time.time()) + 3600)] * live)
        conn.commit()
    n = conn.execute("SELECT COUNT(*) FROM sessions WHERE user_id = ?", (user_id,)).fetchone()[0]
    conn.close()
    return int(n)


limits = app_a.config["report_limits"]
staff_log = app_a.config["staff_log"]
ann_lines = [m["id"] for m in heard("bo").get("messages", []) if m["by"] == "ann" and m["body"].startswith("line")]
code, body = staff_post("/api/chat/report", {"id": ann_lines[0], "reason": "spam"}, as_who="bo")
check("moderation: bo reports a line of ann's he was shown - chat's own answer, handed in",
      len(ann_lines) >= 2 and (code, body) == (200, {"id": ann_lines[0], "reported": True}), (ann_lines, code, body))
check("  the same line again is not a second report, and a reason that is not one is the 400 it was",
      staff_post("/api/chat/report", {"id": ann_lines[0], "reason": "spam"}, as_who="bo")[1].get("already") is True
      and staff_post("/api/chat/report", {"id": ann_lines[1], "reason": "rude"}, as_who="bo")[0] == 400)
check("  and a line nobody has is the same 404 as one you were not shown",
      staff_post("/api/chat/report", {"id": 99999, "reason": "spam"}, as_who="bo")
      == (404, {"error": "Not Found", "message": "No such message."}))
code, body = staff_post("/api/report/player", {"username": "ANN", "reason": "harassment", "area": "dark_forest"},
                        as_who="bo")
check("  bo reports ann herself, by her name in any case, from where he saw her",
      (code, body) == (200, {"username": "ann", "reported": True}), body)
limits["per_hour"] = 2
check("  the hourly ceiling is the tunable handed in, asked each time",
      staff_post("/api/chat/report", {"id": ann_lines[1], "reason": "spam"}, as_who="bo")[0] == 429)
limits["per_hour"] = 20
res = client_a.get("/api/staff/reports", headers=who("boss"))
tab = res.get_json() or {}
card = (tab.get("players") or [{}])[0]
check("staff: the Reports tab - one card for ann, her line and the report about her, and the counts",
      res.status_code == 200 and card.get("reported") == "ann" and card.get("line_count") == 2
      and card.get("people") == 1 and card.get("reasons") == {"harassment": 1, "spam": 1}
      and card.get("actionable") is True and (tab.get("open"), tab.get("open_players")) == (2, 1)
      and sorted(r["channel"] for r in tab.get("reports", [])) == ["player", "world"]
      and any(r["body"] == "Reported in dark forest" for r in tab["reports"]), tab)
limits["per_card"] = 1
check("  a card shows the newest few lines - the tunable handed in - and says how many there are",
      len(client_a.get("/api/staff/reports", headers=who("boss")).get_json()["players"][0]["lines"]) == 1)
limits["per_card"] = 10
check("  and nobody else is shown the tab", client_a.get("/api/staff/reports", headers=who("ann")).status_code == 404)
app_a.config["boss_rank"] = "mod"
limits["mod_mute"] = 60
check("a mod's longest mute is the tunable handed in",
      staff_post("/api/staff/mute", {"username": "ann", "minutes": 120, "reason": "spam"})
      == (403, {"error": "Forbidden", "message": "A mod may mute for at most 60 minutes."}))
code, body = staff_post("/api/staff/mute", {"username": "ann", "minutes": 10, "reason": "spamming world"})
check("  muted for ten minutes: stored, logged, and her two reported lines closed with it",
      code == 200 and body.get("muted") is True and body.get("reports_closed") == 2
      and column(2, "chat_muted_until") > int(time.time()) and column(2, "chat_muted_by") == "boss"
      and staff_log[-1] == "boss mute ann: 10 minutes: spamming world - closed 2 reported lines"
      and client_a.get("/api/staff/reports", headers=who("boss")).get_json()["open"] == 0, (body, staff_log[-1:]))
check("  and unmuted", staff_post("/api/staff/unmute", {"username": "ann"}) == (200, {"username": "ann", "muted": False})
      and column(2, "chat_muted_until") == 0)
check("a mod may not ban for good, nor for longer than %d days" % moderation.MAX_MOD_BAN_DAYS,
      staff_post("/api/staff/ban", {"username": "bo", "reason": "griefing"})[0] == 403
      and staff_post("/api/staff/ban", {"username": "bo", "reason": "griefing", "days": 31})[1].get("message")
      == "A mod may ban for at most 30 days.")
sessions_of(3, live=2)
code, body = staff_post("/api/staff/ban", {"username": "bo", "reason": "griefing", "days": 3})
check("  three days: stored, every session of his ended, and logged",
      code == 200 and body.get("permanent") is False and column(3, "is_banned") == 1
      and abs(body["expires_at"] - (int(time.time()) + 3 * 86400)) < 5 and sessions_of(3) == 0
      and staff_log[-1] == "boss ban bo: 3 days: griefing", (body, staff_log[-1:]))
check("  and lifted", staff_post("/api/staff/unban", {"username": "bo"}) == (200, {"username": "bo", "banned": False})
      and column(3, "is_banned") == 0)
sessions_of(2, live=2)
code, body = staff_post("/api/staff/kick", {"username": "ann", "reason": "stuck client"})
check("a kick signs her out everywhere and says from how many places",
      code == 200 and body.get("sessions_ended") == 2 and sessions_of(2) == 0
      and staff_log[-1] == "boss kick ann: 2 session(s): stuck client", (body, staff_log[-1:]))
check("  somebody out of reach - himself, at his own rank - is the same 404 as nobody",
      staff_post("/api/staff/kick", {"username": "boss"}) == staff_post("/api/staff/kick", {"username": "nobody"})
      == (404, {"error": "Not Found", "message": "No such account."}))
app_a.config["boss_rank"] = "owner"
check("ranks: the owner makes bo a mod, the ladder handed in",
      staff_post("/api/staff/role", {"username": "bo", "role": "mod"}, method="put")
      == (200, {"username": "bo", "role": "mod", "was": "player"}))
app_a.config["boss_rank"] = "dev"
check("  a dev cannot make a dev, and nobody can make an owner",
      staff_post("/api/staff/role", {"username": "bo", "role": "dev"}, method="put")[0] == 403
      and staff_post("/api/staff/role", {"username": "bo", "role": "owner"}, method="put")[0] == 400)
staff_post("/api/staff/role", {"username": "bo", "role": "player"}, method="put")
app_a.config["boss_rank"] = "owner"
staff_post("/api/chat/report", {"id": ann_lines[1], "reason": "hate"}, as_who="bo")
code, body = staff_post("/api/staff/reports/resolve", {"message_id": ann_lines[1], "outcome": "dismissed"})
check("closing a line's reports: closed, logged, and nothing left to close",
      (code, body) == (200, {"message_id": ann_lines[1], "outcome": "dismissed", "closed": 1})
      and staff_log[-1].startswith("boss report ann: dismissed: line")
      and staff_post("/api/staff/reports/resolve", {"username": "ann", "outcome": "dismissed"})[0] == 404, body)
def desk(path, as_who="boss"):
    res = client_a.get(path, headers=who(as_who))
    return res.status_code, res.get_json() or {}


# The record so far, as staff wrote it, and what the account page reads.
conn = sqlite3.connect(path_a)
start = int(time.time()) - 60
conn.executemany("INSERT INTO staff_actions (actor_id, actor_name, action, target_id, target_name, detail, created_at)"
                 " VALUES (1, 'boss', ?, ?, ?, ?, ?)",
                 [("ban", 3, "bo", "3 days: griefing", start), ("note", 2, "ann", "talks a lot", start + 1),
                  ("guild_rename", None, "The Crowned", "-> The First", start + 2)])
conn.executemany("INSERT INTO login_attempts VALUES ('ann', ?, ?, ?, ?)",
                 [(1, "ok", "203.0.113.7", start), (0, "password", "203.0.113.9", start + 5)])
conn.execute("INSERT INTO accounts (user_id, lusions) VALUES (2, 7)")
conn.execute("INSERT INTO sessions (user_id, last_seen_at, expires_at) VALUES (2, ?, ?)",
             (int(time.time()), int(time.time()) + 3600))
conn.commit()
conn.close()
code, page = desk("/api/staff/users?limit=2")
check("staffdesk: the list is a page - two names, the cursor after the last, and how many matched",
      code == 200 and [a["username"] for a in page.get("accounts", [])] == ["ann", "bo"]
      and page.get("more") is True and page.get("next_after") == "bo" and page.get("matched") == 3, page)
ann_row = (page.get("accounts") or [{}])[0]
check("  each name with its rank, its record and whether it is online - by the stand-ins handed in",
      ann_row.get("record") == {"note": 1} and page["accounts"][1].get("record") == {"ban": 1}
      and ann_row.get("online") is True and ann_row.get("role") == "player" and page.get("online") == 1, ann_row)
code, rest = desk("/api/staff/users?limit=2&after=bo")
check("  the next page starts after the cursor, and says it is the last",
      [a["username"] for a in rest.get("accounts", [])] == ["boss"] and rest.get("more") is False
      and rest["accounts"][0]["role"] == "owner", rest)
check("  filtered in the query - staff by role_for() as SQL, a search by any part of a name",
      [a["username"] for a in desk("/api/staff/users?show=staff")[1].get("accounts", [])] == ["boss"]
      and [a["username"] for a in desk("/api/staff/users?q=O")[1].get("accounts", [])] == ["bo", "boss"])
check("  an unknown filter or limit is the 400 it was, and nobody else sees the list",
      desk("/api/staff/users?show=friends")[0] == 400 and desk("/api/staff/users?limit=0")[0] == 400
      and desk("/api/staff/users", as_who="ann")[0] == 404)
code, log = desk("/api/staff/actions")
check("the moderation log, newest first, with every kind it knows",
      code == 200 and [e["action"] for e in log.get("actions", [])] == ["guild_rename", "note", "ban"]
      and log.get("kinds") == list(staffdesk.STAFF_ACTION_KINDS), log.get("actions"))
code, about = desk("/api/staff/actions?player=BO")
check("  about one player - by the account, in any case - with the tally of the whole record",
      [e["detail"] for e in about.get("actions", [])] == ["3 days: griefing"] and about.get("summary") == {"ban": 1},
      about)
check("  a page and its cursor, and an unknown kind is the 400 it was",
      desk("/api/staff/actions?limit=1")[1].get("next_before") is not None
      and desk("/api/staff/actions?action=hug")[0] == 400)
code, body = staff_post("/api/staff/note", {"username": "ann", "text": "  told to stop\n spamming ", "kind": "warn"})
check("a warning on ann's record: one line, logged through the writer handed in, its id the log's",
      code == 200 and body["entry"]["detail"] == "told to stop spamming" and body["entry"]["action"] == "warn"
      and desk("/api/staff/actions?limit=1")[1]["actions"][0]["id"] == body["entry"]["id"], body)
check("  a kind that is not one, or no text, is the 400 it was",
      staff_post("/api/staff/note", {"username": "ann", "text": "x", "kind": "praise"})[0] == 400
      and staff_post("/api/staff/note", {"username": "ann", "text": "   "})[0] == 400)
code, view = desk("/api/staff/user/ann")
check("an account's page: the character she plays, her logins with their addresses, her kills, lusions, record",
      code == 200 and [(c["name"], c["playing"]) for c in view.get("characters", [])] == [("Ann", True)]
      and [r.get("ip") for r in view["logins"]["recent"]] == ["203.0.113.9", "203.0.113.7"]
      and view["logins"]["failed"] == 1 and view["logins"]["addresses"] == 2 and view.get("lusions") == 7
      and len(view.get("kills", [])) == 6 and [h["action"] for h in view.get("staff_history", [])] == ["warn", "note"]
      and view["sessions"]["active"] == 1 and view["linked_accounts"]["visible"] is True
      and view["linked_accounts"]["crowded_at"] == 6, view)
check("  and nobody is the 404 it was", desk("/api/staff/user/nobody")[0] == 404)
conn = sqlite3.connect(path_a)
conn.execute("UPDATE users SET role = 'mod' WHERE id = 3")
conn.execute("INSERT INTO staff_actions (actor_id, actor_name, action, target_id, target_name, detail, created_at)"
             " VALUES (1, 'boss', 'note', 3, 'bo', 'a private word', ?)", (int(time.time()),))
conn.commit()
conn.close()
app_a.config["boss_rank"] = "mod"
hidden = [e["detail"] for e in desk("/api/staff/actions?player=bo")[1].get("actions", [])]
code, view = desk("/api/staff/user/bo")
check("a mod reading another mod: no notes about them, in the log or on their page, and no addresses",
      hidden == ["3 days: griefing"] and [h["action"] for h in view.get("staff_history", [])] == ["ban"]
      and view["linked_accounts"]["visible"] is False and view.get("actionable") is False, (hidden, view))
app_a.config["boss_rank"] = "owner"
conn = sqlite3.connect(path_a)
conn.execute("UPDATE users SET role = 'player' WHERE id = 3")
conn.commit()
conn.close()
def gear(path, body):
    res = client_a.post(path, headers=who("ann"), json=dict({"slot": 0}, **body))
    return res.status_code, res.get_json() or {}


def ann_row(column):
    conn = sqlite3.connect(path_a)
    value = conn.execute("SELECT %s FROM saves WHERE user_id = 2 AND slot = 0" % column).fetchone()[0]
    conn.close()
    return value


conn = sqlite3.connect(path_a)
conn.execute("DELETE FROM carry_items WHERE user_id = 2")
conn.executemany("INSERT INTO carry_items VALUES (2, 0, ?, ?, ?)",
                 [(0, "cobaltrobe", 1), (1, "smallhealthpotion", 2), (2, "crownhelm", 1)])
conn.execute("UPDATE saves SET hp = 150, max_hp = 150, mana = 40, max_mana = 50, equipment = '{}'"
             " WHERE user_id = 2 AND slot = 0")
conn.commit()
conn.close()
code, body = gear("/api/character/equip", {"item_id": "cobaltrobe", "position": 0})
check("equipment: ann puts on the robe - taken from the cell she used, through the grant handed in",
      code == 200 and body.get("equip_slot") == "chest" and body.get("equipment") == {"chest": "cobaltrobe"}
      and body.get("unequipped") == "" and "cobaltrobe" not in [c["item_id"] for c in body.get("inventory", [])]
      and json.loads(ann_row("equipment")) == {"chest": "cobaltrobe"} and app_a.config["preferred"][-1] == 0, body)
check("  her ceilings are what is now worn - by the maxima handed in - and her hp is brought down to them",
      body.get("stats") == {"hp": 120, "max_hp": 120, "mana": 40, "max_mana": 50}, body.get("stats"))
check("  the catalogue's no is the 403 it was: too low a level, and something that is not gear",
      gear("/api/character/equip", {"item_id": "crownhelm"})
      == (403, {"error": "Forbidden", "message": "That needs level 9.", "needs": 9})
      and gear("/api/character/equip", {"item_id": "pebble"}) == (403, {"error": "Forbidden",
                                                                      "message": "That is not equipment."}))
check("  and what she does not carry, or nothing at all, the 404 and 400 they were",
      gear("/api/character/equip", {"item_id": "ironsword"})
      == (404, {"error": "Not Found", "message": "You are not carrying that."})
      and gear("/api/character/equip", {"item_id": "nothing"})
      == (400, {"error": "Bad Request", "message": "No such item 'nothing'."}))
conn = sqlite3.connect(path_a)
conn.execute("INSERT INTO carry_items VALUES (2, 0, 0, 'pebble', 1)")
conn.execute("INSERT INTO carry_items VALUES (2, 0, 3, 'pebble', 1)")
conn.commit()
conn.close()
check("  a full bag keeps the robe on: the 409 it was, and nothing moved",
      gear("/api/character/unequip", {"equip_slot": "chest"}) == (409, {"error": "Conflict", "message": "Your bag is full."})
      and json.loads(ann_row("equipment")) == {"chest": "cobaltrobe"})
conn = sqlite3.connect(path_a)
conn.execute("DELETE FROM carry_items WHERE user_id = 2 AND item_id = 'pebble'")
conn.commit()
conn.close()
code, body = gear("/api/character/unequip", {"equip_slot": "chest"})
check("  taken off: back in the bag, nothing worn, and the ceiling down again",
      code == 200 and body.get("unequipped") == "cobaltrobe" and body.get("equipment") == {}
      and "cobaltrobe" in [c["item_id"] for c in body.get("inventory", [])] and body["stats"]["max_hp"] == 100, body)
check("  twice is the 404 it was, and a place gear does not go the 400",
      gear("/api/character/unequip", {"equip_slot": "chest"}) == (404, {"error": "Not Found",
                                                                      "message": "Nothing is worn there."})
      and gear("/api/character/unequip", {"equip_slot": "hat"})[0] == 400)
code, body = gear("/api/character/consume", {"item_id": "smallhealthpotion", "position": 1})
conn = sqlite3.connect(path_a)
grants = conn.execute("SELECT item_id, target, amount FROM consume_grants WHERE user_id = 2").fetchall()
conn.close()
check("consuming: ann drinks one - taken by the grant handed in, and what it restores written down from the catalogue",
      code == 200 and body.get("remaining") == 1 and body.get("restores") == {"target": "hp", "amount": 25}
      and grants == [("smallhealthpotion", "hp", 25)] and app_a.config["preferred"][-1] == 1, (body, grants))
conn = sqlite3.connect(path_a)
conn.executemany("INSERT INTO carry_items VALUES (2, 0, ?, ?, 1)", [(4, "elixir"), (5, "chefsoup")])
conn.commit()
conn.close()
check("  the catalogue's no is the 403 it was - her level, and a skill from the levels handed in",
      gear("/api/character/consume", {"item_id": "elixir"}) == (403, {"error": "Forbidden", "message": "You need level 30."})
      and gear("/api/character/consume", {"item_id": "chefsoup"})
      == (403, {"error": "Forbidden", "message": "You need Cooking level 5."}))
check("  and what she does not carry is the 404 before anything else, what is not a drink the 409",
      gear("/api/character/consume", {"item_id": "smallmanapotion"})[0] == 404
      and gear("/api/character/consume", {"item_id": "cobaltrobe"})
      == (409, {"error": "Conflict", "message": "That cannot be used."}))
# A MEAL'S BUFF (0.74.0), from the catalogue handed in: written to the
# package's own food_buffs, and carried on every consume answer after it.
check("  no meal yet: the answer's food_buff is null", body.get("food_buff", "missing") is None, body)
conn = sqlite3.connect(path_a)
conn.executemany("INSERT INTO carry_items VALUES (2, 0, ?, ?, ?)", [(6, "herbpie", 1), (7, "smallhealthpotion", 1)])
conn.commit()
conn.close()
code, body = gear("/api/character/consume", {"item_id": "herbpie"})
pie = body.get("food_buff") or {}
conn = sqlite3.connect(path_a)
kept = conn.execute("SELECT item_id, kind, amount, ends_at FROM food_buffs WHERE user_id = 2 AND slot = 0").fetchall()
conn.close()
check("  a herb pie eaten: mighty, five percent, ten minutes from now - and the row the package keeps",
      code == 200 and (pie.get("item_id"), pie.get("kind"), pie.get("amount")) == ("herbpie", "MIGHT", 5)
      and abs(pie.get("ends_at", 0) - (int(time.time()) + 600)) <= 5
      and kept == [("herbpie", "MIGHT", 5, pie.get("ends_at"))], (body, kept))
code, body = gear("/api/character/consume", {"item_id": "smallhealthpotion", "position": 7})
check("  and a potion after it changes nothing about the meal: the answer still carries it",
      code == 200 and body.get("food_buff") == pie, body)
def died(gold=None, bank=None, lusions=None):
    conn = sqlite3.connect(path_a)
    conn.execute("UPDATE saves SET hp = 0 WHERE user_id = 2 AND slot = 0")
    if gold is not None:
        conn.execute("UPDATE saves SET gold = ? WHERE user_id = 2 AND slot = 0", (gold,))
    conn.execute("INSERT OR IGNORE INTO accounts (user_id) VALUES (2)")
    if bank is not None:
        conn.execute("UPDATE accounts SET bank_gold = ? WHERE user_id = 2", (bank,))
    if lusions is not None:
        conn.execute("UPDATE accounts SET lusions = ? WHERE user_id = 2", (lusions,))
    conn.commit()
    conn.close()


def ann_says(sql, args=()):
    conn = sqlite3.connect(path_a)
    rows = conn.execute(sql, args).fetchall()
    conn.close()
    return rows


check("death: the living are not revived, and a currency that is not one is the 400 it was",
      gear("/api/character/revive", {}) == (409, {"error": "Conflict", "message": "That character is not dead."})
      and gear("/api/character/revive", {"pay": "beans"})[0] == 400)
died(lusions=5)
check("  dead, with 5 lusions: the 402 it was, with both numbers",
      gear("/api/character/revive", {}) == (402, {"error": "Payment Required",
                                                  "message": "Reviving costs 20 lusions; you have 5.",
                                                  "cost": 20, "lusions": 5}))
died(lusions=25)
score_before = ann_says("SELECT score FROM accounts WHERE user_id = 2")[0][0]
code, body = gear("/api/character/revive", {})
check("  with 25: back at the maxima handed in, 20 lusions through the ledger handed in, a grant, and the score in gold",
      code == 200 and body.get("paid_with") == "lusions" and body.get("lusions") == 5
      and body.get("status", {}).get("hp") == 100
      and ann_says("SELECT delta, reason FROM lusion_ledger WHERE user_id = 2") == [(-20, "revive")]
      and ann_says("SELECT item_id FROM consume_grants WHERE user_id = 2 AND item_id LIKE '\\_\\_%' ESCAPE '\\'")
      == [("__revive__",)]
      and ann_says("SELECT score FROM accounts WHERE user_id = 2")[0][0] == score_before + 20 * 1000, body)
died(gold=280, bank=1000)
code, body = gear("/api/character/revive", {"pay": "gold"})
check("  paid in gold: eight tenths of everything, the carry first and then the bank, each burned in its ledger",
      code == 200 and body.get("cost") == 1024 and body.get("bank_gold") == 256
      and ann_says("SELECT gold FROM saves WHERE user_id = 2 AND slot = 0") == [(0,)]
      and ann_says("SELECT slot, delta FROM gold_ledger WHERE user_id = 2 AND reason = 'revive'") == [(0, -280), (None, -744)],
      body)
died(gold=0, bank=0)
check("  with no gold at all, the 402 it was",
      gear("/api/character/revive", {"pay": "gold"})[1].get("message") == "You have no gold to pay with.")
died(gold=40)
check("  and with less than the floor, the 402 that says the floor",
      gear("/api/character/revive", {"pay": "gold"})[1].get("message") == "Reviving costs at least 100 gold; you have 40.")
conn = sqlite3.connect(path_a)
conn.execute("UPDATE saves SET equipment = ? WHERE user_id = 2 AND slot = 0", (json.dumps({"chest": "cobaltrobe"}),))
conn.commit()
conn.close()
code, body = gear("/api/character/respawn", {})
check("respawn: the carried gold through the ledger, the bag and every worn piece gone, the bare maxima, and a grant",
      code == 200 and body.get("gold_lost") == 40 and body.get("gear_lost") == ["cobaltrobe"]
      and body.get("equipment") == {} and body.get("status", {}).get("max_hp") == 100
      and ann_says("SELECT COUNT(*) FROM carry_items WHERE user_id = 2 AND slot = 0") == [(0,)]
      and ann_says("SELECT equipment FROM saves WHERE user_id = 2 AND slot = 0") == [("{}",)]
      and ann_says("SELECT delta, reason FROM gold_ledger WHERE user_id = 2 AND reason = 'death'") == [(-40, "death")]
      and ("__respawn__",) in ann_says("SELECT item_id FROM consume_grants WHERE user_id = 2"), body)
check("  and the living, or nobody, are the 409 and 404 they were",
      gear("/api/character/respawn", {})[0] == 409
      and gear("/api/character/respawn", {"slot": 1}) == (404, {"error": "Not Found", "message": "No character in slot 1."}))


# THE PET GOES WITH THE BAG (0.56.2), unless the bank holds one: the rule a pet
# is let out by, asked after the bag is gone. Only the game cleared it before.
def pet_out(banked):
    conn = sqlite3.connect(path_a)
    conn.execute("DELETE FROM bank_items WHERE user_id = 2")
    conn.execute("INSERT INTO carry_items VALUES (2, 0, 0, 'petmage', 1)")
    if banked:
        conn.execute("INSERT INTO bank_items VALUES (2, 0, 'petmage', 1)")
    conn.execute("UPDATE saves SET active_pet_id = 'petmage' WHERE user_id = 2 AND slot = 0")
    conn.commit()
    conn.close()
    died(gold=0)


pet_out(banked=False)
code, body = gear("/api/character/respawn", {})
check("  the pet that was out goes with the bag it was in: put away, and the answer says so",
      code == 200 and body.get("pet_lost") is True and body.get("active_pet_id") == ""
      and ann_says("SELECT active_pet_id FROM saves WHERE user_id = 2 AND slot = 0") == [("",)], body)
pet_out(banked=True)
code, body = gear("/api/character/respawn", {})
check("  and one the bank holds stays out",
      code == 200 and body.get("pet_lost") is False and body.get("active_pet_id") == "petmage"
      and ann_says("SELECT active_pet_id FROM saves WHERE user_id = 2 AND slot = 0") == [("petmage",)], body)
conn = sqlite3.connect(path_a)
conn.execute("DELETE FROM bank_items WHERE user_id = 2")
conn.execute("UPDATE saves SET active_pet_id = '' WHERE user_id = 2 AND slot = 0")
conn.commit()
conn.close()
def banked():
    return [(c["item_id"], c["quantity"]) if c else None
            for c in client_a.get("/api/account", headers=who("ann")).get_json()["bank_inventory"]]


conn = sqlite3.connect(path_a)
conn.execute("DELETE FROM carry_items WHERE user_id = 2")
conn.executemany("INSERT INTO carry_items VALUES (2, 0, ?, ?, ?)",
                 [(0, "smallhealthpotion", 7), (1, "cobaltrobe", 1), (2, "ironsword", 1), (3, "ironsword", 1)])
conn.execute("DELETE FROM bank_items WHERE user_id = 2")
conn.execute("UPDATE saves SET gold = 500 WHERE user_id = 2 AND slot = 0")
conn.execute("UPDATE accounts SET bank_gold = 0 WHERE user_id = 2")
conn.commit()
conn.close()
code, view = desk("/api/account", as_who="ann")
check("bank: the account - the bank's cells at the size handed in, empty, and the account row's balances",
      code == 200 and view.get("bank_inventory") == [None] * 4 and view.get("capacity") == 4
      and view.get("bank_gold") == 0 and view.get("lusions") == 5, view)
code, body = gear("/api/bank/items", {"op": "deposit", "item_id": "smallhealthpotion", "quantity": 7})
check("  seven potions in: packed by the catalogue handed in - a five and a two - and gone from the bag",
      code == 200 and banked() == [("smallhealthpotion", 5), ("smallhealthpotion", 2), None, None]
      and "smallhealthpotion" not in [c["item_id"] for c in body.get("inventory", [])], body)
check("  more than she carries is the 400 it was, in its words",
      gear("/api/bank/items", {"op": "deposit", "item_id": "cobaltrobe", "quantity": 3})[1].get("message")
      == "Cannot move 3 cobaltrobe - only 1 carried.")
gear("/api/bank/items", {"op": "deposit", "item_id": "cobaltrobe"})
code, body = gear("/api/bank/items", {"op": "deposit", "item_id": "ironsword", "quantity": 2})
check("  two swords and one free cell: the 409 it was, and both swords are still in her bag",
      (code, body) == (409, {"error": "Conflict", "message": "The bank is full (4 slots)."})
      and len([r for r in ann_says("SELECT item_id FROM carry_items WHERE user_id = 2") if r[0] == "ironsword"]) == 2,
      body)
code, body = gear("/api/bank/items", {"op": "withdraw", "item_id": "smallhealthpotion", "quantity": 3})
check("  three back out: from the highest cell first, through the grant handed in",
      code == 200 and banked()[:2] == [("smallhealthpotion", 4), None]
      and ("smallhealthpotion", 3) in [(c["item_id"], c["quantity"]) for c in body.get("inventory", [])], body)
code, body = gear("/api/bank/gold", {"op": "deposit", "amount": 200})
check("gold: 200 banked - both sides in one go, the total the same",
      code == 200 and body.get("carried_gold") == 300 and body.get("bank_gold") == 200
      and ann_says("SELECT gold FROM saves WHERE user_id = 2 AND slot = 0") == [(300,)], body)
check("  and no more out than is in, the 400 it was",
      gear("/api/bank/gold", {"op": "withdraw", "amount": 500})[1].get("message")
      == "Cannot withdraw 500 - only 200 banked.")
code, body = gear("/api/bank/move", {"from": 0, "to": 3, "item_id": "smallhealthpotion"})
check("a bank cell moved, through the grid's move handed in; a move of what is not there is the 409 with the bank",
      code == 200 and [c and c["item_id"] for c in body["bank_inventory"]] == [None, None, "cobaltrobe",
                                                                                 "smallhealthpotion"]
      and gear("/api/bank/move", {"from": 0, "to": 1, "item_id": "smallhealthpotion"})[1].get("account", {})
      .get("capacity") == 4, body)
code, body = gear("/api/bank/discard", {"position": 2, "item_id": "cobaltrobe"})
check("  and a stack destroyed, said so",
      code == 200 and body.get("discarded") == {"item_id": "cobaltrobe", "quantity": 1} and banked()[2] is None, body)
res = client_a.put("/api/account/bank", headers=who("ann"),
                   json={"bank_inventory": [{"item_id": "crownhelm", "quantity": 1}, None, None, None]})
check("a whole bank from a player is ignored, with the bank the server holds",
      res.status_code == 200 and res.get_json().get("ignored") == ["bank_inventory"] and banked()[0] is None)
res = client_a.put("/api/account/lusions", headers=who("ann"), json={"lusions": 9999})
check("  and so is a lusion balance, read back from the account",
      res.get_json().get("ignored") == ["lusions"] and res.get_json().get("lusions") == 5)
def ann_carry(app=None):
    """ann's slot 0 as the carry hands it back, (item_id, quantity) or None a
    cell - read through the package's own inventory_of()."""
    app = app or app_a
    with app.app_context():
        return [(c["item_id"], c["quantity"]) if c else None for c in app.config["carry"].inventory_of(2, 0)]


def cells_of(body):
    return [(c["item_id"], c["quantity"]) if c else None for c in body.get("inventory", [])]


def handed_back(area, name, *args, **kwargs):
    """Call one of what register() handed back, in a request's context, and
    commit - as the routes that use them do."""
    with app_a.app_context():
        out = getattr(app_a.config[area], name)(*args, **kwargs)
        app_a.config["world_db"]().commit()
    return out


conn = sqlite3.connect(path_a)
conn.execute("DELETE FROM carry_items WHERE user_id = 2")
conn.executemany("INSERT INTO carry_items VALUES (2, 0, ?, ?, ?)",
                 [(0, "smallhealthpotion", 3), (1, "pebble", 1), (4, "smallhealthpotion", 4)])
conn.commit()
conn.close()
code, body = gear("/api/character/inventory/move", {"from": 1, "to": 2, "item_id": "pebble"})
check("carry: a drag onto an empty cell moves it - and the answer is every carried cell, the bag's four and two keys",
      code == 200 and cells_of(body) == [("smallhealthpotion", 3), None, ("pebble", 1), None,
                                         ("smallhealthpotion", 4), None], body)
gear("/api/character/inventory/move", {"from": 4, "to": 0, "item_id": "smallhealthpotion"})
check("  a key's potions onto the bag's merge up to the stack the catalogue handed in allows, the rest staying put",
      ann_carry() == [("smallhealthpotion", 5), None, ("pebble", 1), None, ("smallhealthpotion", 2), None], ann_carry())
gear("/api/character/inventory/move", {"from": 2, "to": 0, "item_id": "pebble"})
check("  and onto anything else they swap",
      ann_carry()[:3] == [("pebble", 1), None, ("smallhealthpotion", 5)], ann_carry())
code, body = gear("/api/character/inventory/move", {"from": 1, "to": 3, "item_id": "pebble"})
check("  a cell that does not hold what the game saw is the 409 it was, with the carry and the purse, and nothing moved",
      code == 409 and body.get("message") == "Your backpack changed on the server. It has been reloaded."
      and body.get("resync", {}).get("reason") == "stale_save" and body["resync"].get("gold") == ann_row("gold")
      and cells_of(body["resync"]) == ann_carry() and ann_carry()[0] == ("pebble", 1), body)
code, body = gear("/api/character/inventory/discard", {"position": 0, "item_id": "pebble"})
check("  the bin destroys the stack, and says what it was",
      code == 200 and body.get("discarded") == {"item_id": "pebble", "quantity": 1} and ann_carry()[0] is None, body)
check("  and a cell off the carry is the 400 of the parser handed in",
      gear("/api/character/inventory/discard", {"position": 6, "item_id": "pebble"})
      == (400, {"error": "Bad Request", "message": "position must be an integer 0-5"}))
conn = sqlite3.connect(path_a)
conn.executemany("INSERT INTO carry_items VALUES (2, 0, ?, ?, ?)", [(1, "goldpile", 3), (3, "lusions", 4)])
conn.commit()
conn.close()
gold_before, lusions_before = ann_row("gold"), ann_says("SELECT lusions FROM accounts WHERE user_id = 2")[0][0]
code, body = gear("/api/character/inventory/cash", {"position": 1, "item_id": "goldpile"})
check("  a coin pile cashed: worth what money_item_worth() handed in says, through the gold ledger handed in",
      code == 200 and body.get("gold") == gold_before + 30 == ann_row("gold")
      and body.get("cashed") == {"item_id": "goldpile", "quantity": 3, "currency": "gold", "amount": 30}
      and ann_says("SELECT delta, detail FROM gold_ledger WHERE user_id = 2 AND reason = 'pile'") == [(30, "goldpile x3")]
      and ann_carry()[1] is None, body)
code, body = gear("/api/character/inventory/cash", {"position": 3, "item_id": "lusions"})
check("  a lusion pile into lusions, by the pile id handed in, through the lusion ledger, the account read back",
      code == 200 and body.get("lusions") == lusions_before + 4 and body["cashed"]["currency"] == "lusions"
      and ann_says("SELECT delta, reason FROM lusion_ledger WHERE user_id = 2 AND reason = 'pile'") == [(4, "pile")], body)
check("  and a potion is not money, the 409 it was",
      gear("/api/character/inventory/cash", {"position": 2, "item_id": "smallhealthpotion"})
      == (409, {"error": "Conflict", "message": "That is not money."}))


def whole_carry(cells, **more):
    res = client_a.put("/api/character/inventory", headers=who("ann"), json=dict({"slot": 0, "inventory": cells}, **more))
    return res.status_code, res.get_json() or {}


before = ann_carry()
code, body = whole_carry([{"item_id": "crownhelm", "quantity": 1}])
check("a whole carry from a player is ignored, with the carry the server holds",
      code == 200 and body.get("ignored") == ["inventory"] and cells_of(body) == before == ann_carry(), body)
check("  and still validated first, the 400s it was: too many cells, a stack past the catalogue's, an unknown past the ceiling",
      whole_carry([None] * 7)[1].get("message") == "inventory has 7 entries, capacity is 6"
      and whole_carry([{"item_id": "smallhealthpotion", "quantity": 6}])[1].get("message")
      == "inventory[0].quantity is 6, the most smallhealthpotion stacks to is 5"
      and whole_carry([{"item_id": "mystery", "quantity": 100}])[1].get("message")
      == "inventory[0].quantity is 100, the most mystery stacks to is 99")
app_a.config["trade_resyncs"][(2, 0)] = {"slot": 0, "reason": "trade"}
first = whole_carry([])
check("  a trade's resync, handed in, refuses the write once and is gone",
      first == (409, {"error": "Conflict", "message": "Your backpack changed on the server - a trade finished. "
                                                      "It has been reloaded.", "resync": {"slot": 0, "reason": "trade"}})
      and whole_carry([])[0] == 200, first)
code, body = whole_carry([], based_on="0" * 40)
check("  a bag built on another is the 409 with the carry the server holds",
      code == 409 and body["resync"]["reason"] == "stale_save" and cells_of(body["resync"]) == ann_carry(), body)
app_a.config["owners"].add("ann")
code, body = whole_carry([{"item_id": "crownhelm", "quantity": 1}, None])
app_a.config["owners"].discard("ann")
check("  an owner's is written - the whole bag, and a key past the end of the array left as it was",
      code == 200 and ann_carry() == [("crownhelm", 1), None, None, None, ("smallhealthpotion", 2), None]
      and cells_of(body) == ann_carry(), body)
check("the grants: seven potions land in the bag's empty cells, in fives - never on the key already holding some",
      handed_back("carry", "add_to_backpack", 2, 0, "smallhealthpotion", 7) == [1, 2]
      and ann_carry() == [("crownhelm", 1), ("smallhealthpotion", 5), ("smallhealthpotion", 2), None,
                          ("smallhealthpotion", 2), None], ann_carry())
check("  three more top up the part-used stack first",
      handed_back("carry", "add_to_backpack", 2, 0, "smallhealthpotion", 3) == [2]
      and ann_carry()[2] == ("smallhealthpotion", 5), ann_carry())
check("  and two pebbles for one free cell is None, and nothing written",
      handed_back("carry", "add_to_backpack", 2, 0, "pebble", 2) is None and ann_carry()[3] is None, ann_carry())
check("  a take the player did not point at spends the bag before the keys, the highest cell first",
      handed_back("carry", "take_from_backpack", 2, 0, "smallhealthpotion", 6, keys_last=True) is True
      and ann_carry()[1:5] == [("smallhealthpotion", 4), None, None, ("smallhealthpotion", 2)], ann_carry())
check("  one the player did - a key - spends that cell first",
      handed_back("carry", "take_from_backpack", 2, 0, "smallhealthpotion", 1, prefer=4) is True
      and ann_carry()[4] == ("smallhealthpotion", 1) and ann_carry()[1] == ("smallhealthpotion", 4), ann_carry())
check("  more than is carried is False, and nothing taken",
      handed_back("carry", "take_from_backpack", 2, 0, "smallhealthpotion", 99) is False
      and ann_carry()[1] == ("smallhealthpotion", 4), ann_carry())
check("  and what an account holds is the carry or the bank: a potion banked counts for another slot, a helm does not",
      handed_back("carry", "owns_item", 2, 0, "crownhelm") is True
      and handed_back("carry", "owns_item", 2, 1, "smallhealthpotion") is True
      and handed_back("carry", "owns_item", 2, 1, "crownhelm") is False)


def trained(**report):
    res = client_a.post("/api/skill/train", headers=who("ann"), json=dict({"slot": 0}, **report))
    return res.status_code, res.get_json() or {}


code, body = trained(agility=1000, defense=3, magic=4)
check("skills: a training report held to the clock handed in - ten seconds at most - the specialty applied, by the curve",
      code == 200 and body.get("skills") == {"agility": {"level": 3, "xp": 0, "levels_gained": 2},
                                             "defense": {"level": 1, "xp": 3, "levels_gained": 0},
                                             "magic": {"level": 1, "xp": 8, "levels_gained": 0}}
      and ann_row("last_train_at") > 0, body)
code, body = trained(agility=1000)
check("  the same report again at once has no time left to cash",
      code == 200 and body["skills"]["agility"] == {"level": 3, "xp": 0, "levels_gained": 0}, body)
check("  and a bad amount, or nobody, the 400 and 404 they were",
      trained(defense=-1) == (400, {"error": "Bad Request", "message": "defense must be a non-negative integer"})
      and trained(slot=1) == (404, {"error": "Not Found", "message": "No character in slot 1."}))


def skills_write(skills):
    res = client_a.put("/api/character/skills", headers=who("ann"), json={"slot": 0, "skills": skills})
    return res.status_code, res.get_json() or {}


code, body = skills_write({"cooking": {"level": 40, "xp": 5}, "agility": {"level": 99, "xp": 0}})
check("  a skills write: held to the ceiling handed in, the server's own dropped, the rest stored",
      code == 200 and body["skills"].get("cooking") == {"level": 5, "xp": 5}
      and body["skills"].get("agility") == {"level": 3, "xp": 0}, body)
check("  and an unknown skill, or a level of nothing, the 400 it was",
      skills_write({"cookery": {"level": 2}})
      == (400, {"error": "Bad Request",
                "message": "Unknown skill 'cookery'. Known skills: agility, attack, cooking, defense, fishing, magic"})
      and skills_write({"cooking": {"level": 0}})[1].get("message") == "skills.cooking.level must be a positive integer")
check("  the grant handed back: a thousand XP is a hundred levels on that curve, held to five",
      handed_back("skills_api", "grant_xp", 2, 0, "attack", 1000) == (5, 0, 100)
      and handed_back("skills_api", "skills_of", 2, 0).get("attack") == {"level": 5, "xp": 0}
      and handed_back("skills_api", "grant_xp", 2, 0, "nothing", 0) == (1, 0, 0))
def bo_saves(method, path, body=None):
    res = client_a.open(path, method=method, headers=who("bo"), json=body)
    return res.status_code, res.get_json() or {}


def bo_row(slot, column):
    return ann_says("SELECT %s FROM saves WHERE user_id = 3 AND slot = ?" % column, (slot,))[0][0]


code, body = bo_saves("GET", "/api/save")
check("saves: an account's slots - bo's one, its JSON columns read back",
      code == 200 and body.get("username") == "bo" and [s["slot"] for s in body["slots"]] == [0]
      and body["slots"][0]["equipment"] == {} and body["slots"][0]["explored"] == {}, body)
made = bo_saves("PUT", "/api/save", {"slot": 1, "class_id": "Healer", "name": "  Bo   Two ", "level": 50,
                                    "area": "town", "equipment": {"chest": "cobaltrobe"}, "hotbar": ["x"],
                                    "active_pet_id": "petmage",
                                    "explored": {"town": {"w": 2, "h": 2, "bits": "AA"}}})
check("  a new one: the name by the text rule handed in, its level never the body's, full at the maxima handed in",
      made[0] == 200 and bo_row(1, "name") == "Bo Two" and bo_row(1, "class_id") == "healer"
      and bo_row(1, "level") == 1 and bo_row(1, "area") == "town" and bo_row(1, "hp") == 100
      and bo_row(1, "max_mana") == 50 and bo_row(1, "xp_to_next") == 1250, made)
check("  and the pet it does not hold, the equipment and the hotbar are said to be ignored, nothing worn",
      made[1].get("ignored") == ["active_pet_id", "equipment", "hotbar"] and made[1].get("equipment") == {}
      and made[1].get("active_pet_id") == "" and bo_row(1, "equipment") == "{}" and snapshots_of(app_a) == [], made)
conn = sqlite3.connect(path_a)
conn.execute("UPDATE saves SET hp = 10 WHERE user_id = 3 AND slot = 1")
conn.execute("INSERT INTO carry_items VALUES (3, 1, 0, 'petmage', 1)")
conn.commit()
conn.close()
code, body = bo_saves("PUT", "/api/save", {"slot": 1, "class_id": "healer", "name": "Bo Two", "active_pet_id": "petmage"})
check("  saved again: what was not sent is kept, a held pet is out, the pools never refilled, a snapshot asked for",
      code == 200 and body.get("active_pet_id") == "petmage" and "ignored" not in body
      and bo_row(1, "area") == "town" and '"town"' in bo_row(1, "explored") and bo_row(1, "hp") == 10
      and snapshots_of(app_a) == [(3, 1, "save")], body)
conn = sqlite3.connect(path_a)
conn.execute("UPDATE saves SET equipment = '{\"chest\": \"cobaltrobe\"}', max_hp = 120, hp = 120"
             " WHERE user_id = 3 AND slot = 1")
conn.commit()
conn.close()
bo_saves("PUT", "/api/save", {"slot": 1, "class_id": "healer", "name": "Bo Two"})
conn = sqlite3.connect(path_a)
conn.execute("UPDATE saves SET equipment = '{}' WHERE user_id = 3 AND slot = 1")
conn.commit()
conn.close()
bo_saves("PUT", "/api/save", {"slot": 1, "class_id": "healer", "name": "Bo Two"})
check("  and a ceiling that fell takes the pool down with it",
      bo_row(1, "max_hp") == 100 and bo_row(1, "hp") == 100, (bo_row(1, "max_hp"), bo_row(1, "hp")))
check("  the 400s it had: a class, a name too long, a map of the wrong shape, a pet id too long",
      bo_saves("PUT", "/api/save", {"slot": 1, "class_id": "bard", "name": "x"})[1].get("message")
      == "class_id must be one of: healer, mage, tank, warrior"
      and bo_saves("PUT", "/api/save", {"slot": 1, "class_id": "mage", "name": "x" * 21})[1].get("message")
      == "name must be 1-20 characters"
      and bo_saves("PUT", "/api/save", {"slot": 1, "class_id": "mage", "name": "x", "explored": []})[1].get("message")
      == "explored must be an object of {area: {w, h, ox, oy, bits}} and under 65536 bytes"
      and bo_saves("PUT", "/api/save", {"slot": 1, "class_id": "mage", "name": "x",
                                        "active_pet_id": "p" * 65})[1].get("message")
      == "active_pet_id must be a string of at most 64 characters")
code, body = bo_saves("GET", "/api/character?slot=1")
check("  the whole character in one read: who, the vitals, the carry, what is worn, the skills",
      code == 200 and body.get("class_id") == "healer" and body.get("name") == "Bo Two"
      and body.get("active_pet_id") == "petmage" and body.get("status", {}).get("hp") == 100
      and body.get("inventory", [None])[0] == {"item_id": "petmage", "quantity": 1} and len(body["inventory"]) == 6
      and body.get("equipment") == {} and body.get("skills") == {}, body)
check("  and an empty slot, or no slot, the 404 and 400 they were",
      bo_saves("GET", "/api/character?slot=2") == (404, {"error": "Not Found", "message": "No character in slot 2."})
      and bo_saves("GET", "/api/character?slot=9")[0] == 400)
conn = sqlite3.connect(path_a)
conn.execute("UPDATE trades SET state = 'cancelled' WHERE state = 'open'")
conn.execute("INSERT INTO trades (trade_id, a_user, a_slot, b_user, b_slot, state, created_at, updated_at)"
             " VALUES ('t-saves', 2, 0, 3, 1, 'open', 0, 0)")
conn.execute("UPDATE saves SET gold = 70 WHERE user_id = 3 AND slot = 1")
conn.commit()
conn.close()
check("deleting: the name not typed is the 400 it was, and a character in a trade the 409",
      bo_saves("POST", "/api/character/delete", {"slot": 1, "confirm": "Bo"})
      == (400, {"error": "Bad Request", "message": "Type the character's name to delete it."})
      and bo_saves("POST", "/api/character/delete", {"slot": 1, "confirm": "bo two"})
      == (409, {"error": "Conflict", "message": "This character is in a trade. Finish or cancel it first."}))
conn = sqlite3.connect(path_a)
conn.execute("UPDATE trades SET state = 'cancelled' WHERE trade_id = 't-saves'")
conn.commit()
conn.close()
code, body = bo_saves("POST", "/api/character/delete", {"slot": 1, "confirm": " BO TWO "})
kept = ann_says("SELECT class_id, name, gold, snapshot FROM character_deletions WHERE user_id = 3")
check("  typed, it goes: the purse through the ledger handed in, its rows gone, and a copy kept",
      body == {"slot": 1, "deleted": True, "gold_lost": 70, "items_lost": 1}
      and ann_says("SELECT delta, reason FROM gold_ledger WHERE user_id = 3 AND reason = 'character-deleted'")
      == [(-70, "character-deleted")]
      and ann_says("SELECT COUNT(*) FROM saves WHERE user_id = 3 AND slot = 1") == [(0,)]
      and ann_says("SELECT COUNT(*) FROM carry_items WHERE user_id = 3 AND slot = 1") == [(0,)]
      and len(kept) == 1 and kept[0][:3] == ("healer", "Bo Two", 70)
      and json.loads(kept[0][3])["carry_items"] == [{"position": 0, "item_id": "petmage", "quantity": 1}], (body, kept))
for again in range(2):
    bo_saves("PUT", "/api/save", {"slot": 1, "class_id": "tank", "name": "Again"})
    bo_saves("POST", "/api/character/delete", {"slot": 1, "confirm": "again"})
check("  and an account keeps only the deleted characters it is handed to keep, the newest",
      ann_says("SELECT name FROM character_deletions WHERE user_id = 3 ORDER BY id") == [("Again",), ("Again",)])
def pools(hp, grants=()):
    """ann's slot 0 at `hp` of 100, its pools written this instant, and only
    the grants named in the window."""
    conn = sqlite3.connect(path_a)
    conn.execute("UPDATE saves SET hp = ?, max_hp = 100, mana = 50, max_mana = 50, stamina = 30, max_stamina = 30,"
                 " pools_at = ?, equipment = '{}' WHERE user_id = 2 AND slot = 0", (hp, int(time.time())))
    conn.execute("DELETE FROM consume_grants WHERE user_id = 2")
    for item_id, target, amount in grants:
        conn.execute("INSERT INTO consume_grants (user_id, slot, item_id, target, amount, at) VALUES (2, 0, ?, ?, ?, ?)",
                     (item_id, target, amount, int(time.time())))
    conn.commit()
    conn.close()


def report(body):
    res = client_a.put("/api/player/status", headers=who("ann"), json=dict({"slot": 0}, **body))
    return res.status_code, res.get_json() or {}


pools(10)
code, body = report({"hp": 12, "level": 99, "gold": 10 ** 6, "max_hp": 999})
check("status: the server's own fields and the derived maxima are ignored, and said so; a small rise is regen",
      code == 200 and body.get("ignored") == ["level", "gold", "max_hp"] and body.get("hp") == 12
      and body.get("max_hp") == 100 and ann_row("level") == 4, body)
pools(10)
check("  a rise regen cannot explain, past the loose line handed in, is trimmed to what was explained",
      report({"hp": 100})[1].get("hp") == 12 and ann_row("hp") == 12)
pools(10)
check("  between the two lines it is kept - logged, never trimmed",
      report({"hp": 15})[1].get("hp") == 15)
pools(10, [("smallhealthpotion", "hp", 50)])
check("  a potion's grant explains the pool it fills, up to what it gives",
      report({"hp": 60})[1].get("hp") == 60)
pools(10, [("__revive__", "mana", 1)])
check("  and a refill grant, by the ids handed in, explains any rise in any pool, whatever it names",
      report({"hp": 100})[1].get("hp") == 100)
app_a.config["heal"]["enforced"] = False
pools(10)
unclamped = report({"hp": 100})[1].get("hp")
app_a.config["heal"]["enforced"] = True
check("  the clamp switch is the one handed in, asked on every check: off, nothing is trimmed",
      unclamped == 100, unclamped)
pools(50)
deaths = ann_says("SELECT deaths FROM users WHERE id = 2")[0][0]
report({"hp": 0})
report({"hp": 0})
check("  a death is counted once: the write that takes a living character to zero, not every write at zero",
      ann_says("SELECT deaths FROM users WHERE id = 2")[0][0] == deaths + 1)
check("  and the 400s and the 404 they were",
      report({"hp": -1}) == (400, {"error": "Bad Request",
                                   "message": "hp must be a non-negative integer no greater than 1000"})
      and report({}) == (400, {"error": "Bad Request", "message": "no writable fields supplied"})
      and report({"slot": 1, "hp": 5})[0] == 404)
res = client_a.get("/api/player/status?slot=0", headers=who("ann"))
with app_a.app_context():
    handed = app_a.config["status"].status_of(2, 0)
check("  the read, and the status_of() handed back, say the same",
      res.status_code == 200 and res.get_json() == handed and handed["hp"] == 0 and handed["max_mana"] == 50,
      (res.get_json(), handed))
def till(path, body):
    res = client_a.post(path, headers=who("ann"), json=dict({"slot": 0}, **body))
    return res.status_code, res.get_json() or {}


def purse(gold=None, cells=()):
    conn = sqlite3.connect(path_a)
    if gold is not None:
        conn.execute("UPDATE saves SET gold = ? WHERE user_id = 2 AND slot = 0", (gold,))
        conn.execute("DELETE FROM carry_items WHERE user_id = 2 AND slot = 0")
        conn.executemany("INSERT INTO carry_items VALUES (2, 0, ?, ?, ?)", cells)
    conn.commit()
    conn.close()


res = client_a.get("/api/shop/stall", headers=who("ann"))
shelf = res.get_json() or {}
check("shop: the shelf - what is stocked and is an item, at the catalogue's prices, and what the till pays",
      res.status_code == 200 and [(r["item_id"], r["price"]) for r in shelf.get("stock", [])]
      == [("smallhealthpotion", 10), ("ironsword", 100)]
      and shelf["stock"][1]["required_classes"] == ["warrior"] and shelf["stock"][1]["damage"] == 12
      and shelf.get("sell_prices") == {"ironsword": 50, "pebble": 1} and shelf.get("sell_multiplier") == 0.5,
      shelf)
check("  and a stall that does not exist is the 404 it was",
      client_a.get("/api/shop/nowhere", headers=who("ann")).get_json()
      == {"error": "Not Found", "message": "No shop 'nowhere'."})
purse(300)
burned = len(ann_says("SELECT id FROM gold_ledger WHERE user_id = 2 AND reason = 'shop_buy'"))
code, body = till("/api/shop/buy", {"shop_id": "stall", "item_id": "smallhealthpotion", "quantity": 3})
check("  three potions bought: priced by the catalogue, the gold burned through the ledger, into the bag",
      code == 200 and body.get("total_paid") == 30 and body.get("gold") == 270 == ann_row("gold")
      and ann_says("SELECT delta FROM gold_ledger WHERE user_id = 2 AND reason = 'shop_buy'")[burned:] == [(-30,)]
      and cells_of(body)[0] == ("smallhealthpotion", 3), body)
code, body = till("/api/shop/buy", {"shop_id": "stall", "item_id": "ironsword"})
check("  a sword is rolled at the till - the piece that arrives, the shelf's id beside it - and held from trade",
      code == 200 and body.get("item_id") == "ironsword~d104" and body.get("stock_id") == "ironsword"
      and app_a.config["minted"]["holds"][-1] == (2, "ironsword~d104", 1) and cells_of(body)[1] == ("ironsword~d104", 1),
      body)
purse(30)
check("  the 400s it had: past the stack, past the purse, a stall that is not one, a thing not stocked",
      till("/api/shop/buy", {"shop_id": "stall", "item_id": "smallhealthpotion", "quantity": 6})[1].get("message")
      == "quantity is 6, the most smallhealthpotion stacks to is 5"
      and till("/api/shop/buy", {"shop_id": "stall", "item_id": "ironsword"})[1].get("message")
      == "That costs 100 gold and you have 30."
      and till("/api/shop/buy", {"shop_id": "nowhere", "item_id": "pebble"})[1].get("message")
      == "Unknown shop 'nowhere'. Is gamedata.json current?"
      and till("/api/shop/buy", {"shop_id": "stall", "item_id": "pebble"})[1].get("message")
      == "'stall' does not stock 'pebble'.")
purse(500, [(0, "pebble", 1), (1, "pebble", 1), (2, "pebble", 1), (3, "pebble", 1)])
before = len(ann_says("SELECT id FROM gold_ledger WHERE user_id = 2"))
check("  a full bag is the 409 it was, and not a coin taken",
      till("/api/shop/buy", {"shop_id": "stall", "item_id": "ironsword"})
      == (409, {"error": "Conflict", "message": "Your backpack is full (4 slots)."})
      and ann_row("gold") == 500 and len(ann_says("SELECT id FROM gold_ledger WHERE user_id = 2")) == before)
purse(0, [(0, "ironsword", 1), (2, "pebble", 3)])
code, body = till("/api/shop/sell", {"shop_id": "stall", "position": 2, "item_id": "pebble", "quantity": 2})
check("selling: two pebbles from a cell of three, at what the till pays, minted through the ledger, one left",
      code == 200 and body.get("total_received") == 2 and body.get("gold") == 2 == ann_row("gold")
      and ann_says("SELECT delta FROM gold_ledger WHERE user_id = 2 AND reason = 'shop_sell'")[-1:] == [(2,)]
      and cells_of(body)[2] == ("pebble", 1), body)
code, body = till("/api/shop/sell", {"shop_id": "stall", "position": 0, "item_id": "ironsword"})
check("  the whole stack when no quantity is named",
      code == 200 and body.get("quantity") == 1 and body.get("gold") == 52 and cells_of(body)[0] is None, body)
code, body = till("/api/shop/sell", {"shop_id": "stall", "position": 2, "item_id": "pebble", "quantity": 5})
check("  more than the cell holds, or a cell that does not hold it, is the carry's 409 - nothing sold",
      code == 409 and body.get("resync", {}).get("reason") == "stale_save" and ann_row("gold") == 52
      and till("/api/shop/sell", {"shop_id": "stall", "position": 0, "item_id": "ironsword"})[0] == 409, body)
check("  and what the till does not buy is the 400 it was",
      till("/api/shop/sell", {"shop_id": "stall", "position": 2, "item_id": "smallhealthpotion"})
      == (400, {"error": "Bad Request", "message": "The shop does not buy that."}))
def around(sql, rows=()):
    conn = sqlite3.connect(path_a)
    conn.executemany(sql, rows) if rows else conn.executescript(sql)
    conn.commit()
    conn.close()


# Who is around, written out: ann and bo in the field, bo with a second
# character parked there too; the boss in the crypt; eve in the field and
# higher; cy in the field with a token that has run out; dee in the field and
# not heard from for a hundred seconds. bo is in the Moths, and has no rank.
now = int(time.time())
around("DELETE FROM sessions; DELETE FROM guild_members WHERE user_id IN (2, 3);"
       " DELETE FROM saves WHERE user_id IN (2, 3) AND slot > 0; UPDATE users SET name_hue = 200 WHERE id = 2;"
       " UPDATE users SET role = NULL WHERE id = 3; INSERT OR REPLACE INTO guilds (id, name, folded) VALUES (900, 'Moths', 'moths-around');"
       " INSERT INTO guild_members (user_id, guild_id, rank) VALUES (3, 900, 'member');"
       " UPDATE saves SET name = 'Ann', area = 'field', equipment = '{\"weapon\": \"ironsword~d104\", \"head\": \"\"}'"
       " WHERE user_id = 2 AND slot = 0;"
       " DELETE FROM carry_items WHERE user_id = 2 AND slot = 0; DELETE FROM bank_items WHERE user_id = 2;"
       " DELETE FROM skills WHERE user_id = 2 AND slot = 0; DELETE FROM presence_tickets;")
around("INSERT OR REPLACE INTO users (id, username, role, created_at) VALUES (?, ?, 'player', 0)",
       [(40, "cy"), (41, "dee"), (42, "eve")])
around("INSERT OR REPLACE INTO saves (user_id, slot, class_id, level, area, updated_at, name) VALUES (?, ?, 'mage', ?, ?, ?, ?)",
       [(3, 0, 7, "field", now, "Bo"), (3, 1, 30, "field", now, "BoAlt"), (1, 0, 50, "crypt", now, "Boss"),
        (40, 0, 8, "field", now, "Cy"), (41, 0, 8, "field", now, "Dee"), (42, 0, 9, "field", now, "Eve")])
around("INSERT INTO sessions (user_id, last_seen_at, expires_at) VALUES (?, ?, ?)",
       [(2, now, now + 3600), (3, now - 5, now + 3600), (3, now - 30, now + 3600), (1, now, now + 3600),
        (40, now, now - 1), (41, now - 100, now + 3600), (42, now, now + 3600)])
around("INSERT INTO carry_items VALUES (2, 0, ?, ?, ?)", [(0, "petmage", 1), (1, "crownhelm", 1), (2, "pebble", 3),
                                                         (3, "ghost", 1)])
around("INSERT INTO bank_items VALUES (2, ?, ?, ?)", [(0, "petfire", 1), (1, "petmage", 1), (2, "pebble", 2)])
around("INSERT INTO skills VALUES (2, 0, ?, ?, 0)", [("attack", 5), ("magic", 2), ("fishing", 9)])
around("INSERT INTO presence_tickets VALUES (?, ?, ?, 0, '{}', ?, ?)",
       [("h:dead", "h:old", 3, now - 200, now - 1), ("h:live", "h:old", 3, now - 60, now + 60)])
# On the stand-in login too, as the real one carries the users row.
USERS["ann"]["name_hue"] = 200
USERS["bo"]["name_hue"] = None

res = client_a.get("/api/players/online", headers=who("ann"))
online = res.get_json() or {}
check("players: who is online - heard inside the window AND a token still good, one each, by name",
      res.status_code == 200 and [p["username"] for p in online.get("players", [])] == ["ann", "bo", "boss", "eve"]
      and online.get("online") == 4 and online.get("area") == "field" and online.get("precision") == "area", online)
check("  each by the character they are PLAYING, with their guild, rank and colour, and who is here with you",
      online["players"][1] == {"username": "bo", "role": "wanderer", "name_hue": None, "name": "Bo", "level": 7,
                               "area": "field", "guild": "Moths", "guild_tag": "MOTHS", "with_you": True}
      and online["players"][0]["name_hue"] == 200 and online["players"][0]["guild_tag"] == ""
      and online["players"][0]["role"] == "player"
      and [p["with_you"] for p in online["players"]] == [True, True, False, True], online)
app_a.config["pvp"] = True
check("  and the world's PvP rule rides along, asked on every call",
      online.get("pvp") is False and client_a.get("/api/players/online", headers=who("ann")).get_json()["pvp"] is True)
app_a.config["pvp"] = False
res = client_a.get("/api/players/nearby?slot=0", headers=who("ann"))
near = res.get_json() or {}
check("the nearby list: the others in your area, online and still allowed, by the character played, highest first",
      res.status_code == 200 and near.get("area") == "field" and near.get("precision") == "area"
      and near.get("players") == [
          {"username": "eve", "slot": 0, "name": "Eve", "level": 9, "role": "player", "name_hue": None},
          {"username": "bo", "slot": 0, "name": "Bo", "level": 7, "role": None, "name_hue": None}], near)
check("  and the 400 and the 404 it had",
      client_a.get("/api/players/nearby?slot=9", headers=who("ann")).get_json()
      == {"error": "Bad Request", "message": "slot must be an integer 0-3"}
      and client_a.get("/api/players/nearby?slot=3", headers=who("ann")).get_json()
      == {"error": "Not Found", "message": "No character in slot 3."})
check("  the caps are the ones app.py had", (players_package.NEARBY_LIMIT, players_package.ONLINE_LIST_LIMIT) == (20, 60))

res = client_a.post("/api/presence/ticket", headers=who("ann"), json={"slot": 0})
ticket = res.get_json() or {}
issued = ann_says("SELECT token_hash, session_hash, user_id, slot, identity, issued_at, expires_at FROM presence_tickets"
                  " WHERE user_id = 2")
check("the presence ticket: issued, stored by its hash beside the session's, two minutes long",
      res.status_code == 200 and len(ticket.get("ticket", "")) == 43 and ticket.get("expires_in") == 120
      and len(issued) == 1 and issued[0][:4] == ("h:" + ticket.get("ticket", ""), "h:bearer-ann", 2, 0)
      and issued[0][6] - issued[0][5] == 120, (ticket, issued))
check("  and the socket's address from the settings handed in: here, the presence port on the host asked",
      ticket.get("socket_url") == "ws://localhost:5099/ws/presence", ticket)
identity = json.loads(issued[0][4]) if issued else {}
check("  who ann is on screen is the server's rows: name, character, class, level, rank, colour, guild",
      {k: identity.get(k) for k in ("name", "character", "cls", "lvl", "role", "hue", "guild")}
      == {"name": "ann", "character": "Ann", "cls": "warrior", "lvl": 4, "role": "player", "hue": 200, "guild": ""},
      identity)
check("  the pets she may be seen with: held in her bag or the bank, each once - not the pebble, not a ghost",
      identity.get("pets") == ["petfire", "petmage"], identity.get("pets"))
check("  the gear the books hold her to: worn and carried, what can be worn only; the skills, the three that fight",
      identity.get("gear") == ["crownhelm", "ironsword~d104"] and identity.get("skills") == {"attack": 5, "magic": 2},
      identity)
check("  the dead tickets are pruned as it is issued, a live one of somebody else's is not",
      [r[0] for r in ann_says("SELECT token_hash FROM presence_tickets WHERE user_id = 3")] == ["h:live"])
res = client_a.post("/api/presence/ticket", headers=who("bo"), json={"slot": 0})
bo_ticket = json.loads((ann_says("SELECT identity FROM presence_tickets WHERE token_hash = ?",
                                 ("h:" + (res.get_json() or {}).get("ticket", ""),)) or [("{}",)])[0][0])
check("  bo's says his guild, by its tag, and the character he plays in the slot he names",
      res.status_code == 200 and bo_ticket.get("guild") == "MOTHS" and bo_ticket.get("character") == "Bo"
      and bo_ticket.get("pets") == [] and bo_ticket.get("skills") == {}, bo_ticket)
check("  and the 400 and the 404 it had",
      client_a.post("/api/presence/ticket", headers=who("ann"), json={"slot": "x"}).get_json()
      == {"error": "Bad Request", "message": "slot must be an integer 0-3"}
      and client_a.post("/api/presence/ticket", headers=who("ann"), json={"slot": 3}).get_json()
      == {"error": "Not Found", "message": "No character in slot 3."})
url = players_package.services.socket_url
check("where the socket is: the named address wins; behind the proxy, this host under the path, wss for https",
      url("wss://there.example/ws", 1, 5001, "https", "api.example") == "wss://there.example/ws"
      and url("", 1, 5001, "https", "api.example") == "wss://api.example/ws/presence"
      and url("", 2, 5001, "http", "api.example:8080") == "ws://api.example:8080/ws/presence")
check("  and run locally, the presence port on the host the game asked, IPv6 or none at all",
      url("", 0, 5001, "http", "192.168.1.5:5000") == "ws://192.168.1.5:5001/ws/presence"
      and url("", 0, 5001, "https", "[::1]:5000") == "ws://[::1]:5001/ws/presence"
      and url("", 0, 5001, "http", "") == "ws://127.0.0.1:5001/ws/presence")
USERS["ann"].pop("name_hue")
USERS["bo"].pop("name_hue")
around("UPDATE users SET role = 'player' WHERE id = 3")
def switch(path, body, as_who="boss", again=True):
    headers = dict(who(as_who), **({"X-Test-Again": "yes"} if again else {}))
    res = client_a.post(path, headers=headers, json=body)
    return res.status_code, res.get_json() or {}


def stood():
    return client_a.get("/api/status").get_json() or {}


told = app_a.config["told"]
log = app_a.config["staff_log"]
st = stood()
check("switches: /api/status answers with no login at all - the catalogue's counts and every switch as it stands",
      st == {"online": True, "gamedata_schema": 9, "items": 2, "enemies": 1, "maintenance": False, "message": "",
             "back_at": None, "seconds_left": 0, "pvp": False, "trade": True, "kill_receipts": False,
             "min_client_build": 0, "current_client_build": 6}, st)
check("  a switch is the owner's - a player is told it does not exist - and one that changes the world asks for",
      switch("/api/server/pvp", {"on": True}, "ann")[0] == 404
      and switch("/api/server/pvp", {"on": True}, again=False)[0] == 403 and stood()["pvp"] is False)
said = len(told)
code, body = switch("/api/server/pvp", {"on": True})
check("PvP on: the row written with who threw it, said in the world in its own voice, logged, on /api/status",
      (code, body) == (200, {"pvp": True, "damage_implemented": False}) and stood()["pvp"] is True
      and ann_says("SELECT updated_by FROM server_settings WHERE key = 'pvp'") == [("boss",)]
      and told[said:] == [("system", "boss has gone hostile.", "boss")] and log[-1] == "boss pvp server: on",
      (body, told[said:], log[-1:]))
code, body = switch("/api/server/pvp", {"on": False})
check("  off again, said so, and no switch named is the 400 it was",
      body.get("pvp") is False and told[-1][1] == "boss has cooled off - no longer hostile."
      and switch("/api/server/pvp", {})[1].get("message") == 'send {"on": true} or {"on": false}')
now = int(time.time())
around("DELETE FROM trades; INSERT INTO trades (trade_id, state, updated_at) VALUES ('t-new', 'open', %d),"
       " ('t-old', 'open', %d), ('t-done', 'done', %d)" % (now - 10, now - 700, now))
code, body = switch("/api/server/trade", {"on": False})
check("trading stopped: the trades still open and not run out counted (trade/'s own count), the world told",
      (code, body) == (200, {"trade": False, "open_trades": 1}) and stood()["trade"] is False
      and told[-1][1] == "Trading is paused for now. A trade already open can still finish."[:60]
      and log[-1] == "boss trade server: off", (body, told[-1:]))
check("  a switch that is not true or false is the 400 it was, and on again is said too",
      switch("/api/server/trade", {"on": "yes"})[0] == 400
      and switch("/api/server/trade", {"on": True})[1] == {"trade": True, "open_trades": 1}
      and told[-1][1] == "Trading is open again.")
said = len(told)
check("the oldest build: newer than any there is is refused - nobody locked out - nor below 0, nor a word",
      "build 7 is newer than any client that exists (current is 6)"
      in switch("/api/server/minbuild", {"build": 7})[1].get("message", "")
      and switch("/api/server/minbuild", {"build": -1})[1].get("message") == "build cannot be negative"
      and switch("/api/server/minbuild", {"build": "x"})[1].get("message") == "build must be a whole number"
      and switch("/api/server/minbuild", {})[0] == 400)
code, body = switch("/api/server/minbuild", {"build": 4})
check("  4 arms the gate, on /api/status - and is not announced: those it refuses cannot hear the world",
      (code, body) == (200, {"min_client_build": 4, "current_client_build": 6, "armed": True})
      and stood()["min_client_build"] == 4 and len(told) == said
      and log[-1] == "boss minbuild server: min client build set to 4", body)
switch("/api/server/minbuild", {"build": 0})
now = int(time.time())
around("DELETE FROM sessions")
around("INSERT INTO sessions (user_id, last_seen_at, expires_at) VALUES (?, ?, ?)",
       [(1, now, now + 3600), (2, now, now + 3600), (3, now - 5, now + 3600), (41, now - 100, now + 3600)])
words = "The server is closing for the great migration of every slime"
code, body = switch("/api/server/maintenance", {"on": True, "message": words, "back_at": "soon", "grace_seconds": 99999})
check("closing: the grace held to an hour, the clients heard lately counted, nobody signed out yet",
      code == 200 and body.get("grace_seconds") == 3600 and body.get("online_now") == 3
      and body.get("sessions_ended") == 0 and body.get("message") == words and body.get("back_at") == "soon"
      and body.get("disconnect_at", 0) - now in (3600, 3601), body)
check("  the world told in sixty characters: the countdown kept whole, the message what gives way",
      told[-1][1] == "The ser... (closing in 3600s - your progress is being saved)", told[-1])
st = stood()
check("  and /api/status says so to anybody: closed, what the owner said, the time left",
      st["maintenance"] is True and st["message"] == words and st["back_at"] == "soon"
      and 3590 <= st["seconds_left"] <= 3600, st)
check("  a grace that is not a number is the 400 it was; an empty message is the default one",
      switch("/api/server/maintenance", {"on": True, "grace_seconds": "soon"})[1].get("message")
      == "grace_seconds must be a whole number of seconds"
      and switch("/api/server/maintenance", {"on": True, "message": "  ", "grace_seconds": 30})[1].get("message")
      == "Closed for a bit." and switch("/api/server/maintenance", {})[0] == 400)
code, body = switch("/api/server/maintenance", {"on": True, "grace_seconds": 0})
check("  no grace at all: everyone but the owner signed out now, the world told it is closing now",
      body.get("sessions_ended") == 3 and told[-1][1] == "Closed for a bit. (closing now)"
      and ann_says("SELECT user_id FROM sessions") == [(1,)] and log[-1].endswith(", 3 signed out now"),
      (body, told[-1:], log[-1:]))
code, body = switch("/api/server/maintenance", {"on": False})
check("  and open again: said, logged, and off on /api/status",
      (code, body) == (200, {"maintenance": False, "message": "", "back_at": None, "seconds_left": 0,
                             "sessions_ended": 0})
      and told[-1][1] == "The server is open again." and log[-1] == "boss maintenance server: reopened"
      and stood()["maintenance"] is False, body)
co = client_a.get("/api/server/coowners", headers=who("boss")).get_json() or {}
check("the co-owners: out, who the switch would let in, never thrown",
      co == {"on": False, "names": ["AllMind"], "by": "", "at": 0, "stored_on": False}, co)
code, body = switch("/api/server/coowners", {"on": True}, again=False)
check("  let in by the owner, no password asked again: read afresh, with the row's who and when",
      code == 200 and body.get("on") is True and body.get("stored_on") is True and body.get("by") == "boss"
      and abs(body.get("at", 0) - int(time.time())) <= 2 and app_a.config["co_changed"] == 1
      and log[-1] == "boss coowners server: on: AllMind", body)
app_a.config["owners"].add("ann")
check("  a co-owner may look, and may not throw it: the owner's alone",
      client_a.get("/api/server/coowners", headers=who("ann")).status_code == 200
      and switch("/api/server/coowners", {"on": False}, "ann")[0] == 404)
app_a.config["owners"].discard("ann")
app_a.config["co_names"] = ()
check("  nobody named is the 409 it was, asked when the switch is thrown; not true or false, the 400",
      switch("/api/server/coowners", {"on": True})
      == (409, {"error": "Conflict", "message": "Nobody is named to be a co-owner. Put ELUSION_CO_OWNERS=<name> in"
                " the server's .env and restart it, then switch this on."})
      and switch("/api/server/coowners", {"on": 1})[0] == 400)
app_a.config["co_names"] = ("AllMind",)
switch("/api/server/coowners", {"on": False})
def slay(enemy_id, slot=0, as_who="ann"):
    res = client_a.post("/api/combat/kill", headers=who(as_who), json={"slot": slot, "enemy_id": enemy_id})
    return res.status_code, res.get_json() or {}


now = int(time.time())
around("DELETE FROM kill_reports WHERE user_id = 2; DELETE FROM kill_tally WHERE user_id = 2 AND enemy_id != 'slime';"
       " UPDATE saves SET level = 4, xp = 0, xp_to_next = 100, kill_tokens = 20, last_kill_at = 0, max_hp = 0"
       " WHERE user_id = 2 AND slot = 0; DELETE FROM consume_grants WHERE user_id = 2;")
around("INSERT INTO kill_reports (user_id, slot, enemy_id, xp, at) VALUES (2, 0, 'slime', 1, ?)", [(now - 15 * 86400,)])
slimes = ann_says("SELECT kills FROM kill_tally WHERE user_id = 2 AND slot = 0 AND enemy_id = 'slime'")[0][0]
purse_before = ann_row("gold")
code, body = slay("slime")
check("kill: a slime paid - the catalogue's roll for a warrior, XP banked, no level, the bag stamped and stored",
      code == 200 and body.get("xp_gained") == 40 and body.get("xp") == 40 and body.get("level") == 4
      and body.get("levels_gained") == 0 and len(body.get("bag_id", "")) == 22
      and ann_says("SELECT user_id, slot, enemy_id FROM loot_bags WHERE bag_id = ?", (body.get("bag_id"),))
      == [(2, 0, "slime")]
      and ann_says("SELECT position, item_id, quantity FROM loot_bag_items WHERE bag_id = ?", (body.get("bag_id"),))
      == [(0, "pebble", 1)]
      and body.get("contents") == [{"item_id": "pebble", "quantity": 1, "position": 0}]
      and app_a.config["kill_rolls"][-1] == ("slime", "warrior", 1.0, 1.0) and ann_row("xp") == 40, body)
check("  GOLD PER KILL (game 0.191.0): the roll asked with the gold alone, its 12 gold into the purse through the"
      " ledger under 'loot', in the kill's commit - and said back",
      app_a.config["kill_catalogue"].gold_alone is True and body.get("gold") == 12 and ann_row("gold") == purse_before + 12
      and ann_says("SELECT delta, reason, detail FROM gold_ledger WHERE user_id = 2 AND slot = 0 ORDER BY rowid DESC"
                   " LIMIT 1") == [(12, "loot", "kill slime")], (body.get("gold"), ann_row("gold"), purse_before))
check("  the attack XP through the skills' grant, the class specialty applied, and the skill as it now stands",
      body.get("attack_xp_gained") == 15
      and ann_says("SELECT level, xp FROM skills WHERE user_id = 2 AND slot = 0 AND skill_id = 'attack'")
      == [(body.get("attack_level"), body.get("attack_xp"))]
      and body.get("attack_xp_to_next") == 50 * body.get("attack_level", 0), body)
check("  its two records, in its transaction: the report as paid, the tally up one - and the old reports pruned",
      ann_says("SELECT enemy_id, xp, attack_xp, level_at FROM kill_reports WHERE user_id = 2")
      == [("slime", 40, 15, 4)]
      and ann_says("SELECT kills FROM kill_tally WHERE user_id = 2 AND slot = 0 AND enemy_id = 'slime'")[0][0]
      == slimes + 1)
check("  and the bucket: filled to its fifty, one spent, stamped now",
      ann_row("kill_tokens") == 49.0 and abs(ann_row("last_kill_at") - int(time.time() * 1000)) < 5000)
around("UPDATE saves SET xp = 90 WHERE user_id = 2 AND slot = 0")
code, body = slay("slime")
check("a kill that levels: the level, the XP left over, the next step, the maxima with it - and the refill noted",
      (body.get("level"), body.get("xp"), body.get("xp_to_next"), body.get("levels_gained")) == (5, 30, 500, 1)
      and (ann_row("level"), ann_row("max_hp")) == (5, 150)
      and ann_says("SELECT item_id FROM consume_grants WHERE user_id = 2 AND slot = 0") == [("__levelup__",)], body)
check("  the 400s and the 404 it had: a slot, an id, a monster nobody has heard of, one that pays nothing, nobody",
      slay("slime", slot=9)[1].get("message") == "slot must be an integer 0-3"
      and slay("  ")[1].get("message") == "enemy_id must be 1-64 characters"
      and slay("ghost")[1].get("message") == "Unknown enemy_id 'ghost'. Is gamedata.json current?"
      and slay("bigslime")[1].get("message") == "'bigslime' awards no rewards - it cannot be killed for profit."
      and slay("slime", slot=3) == (404, {"error": "Not Found", "message": "No character in slot 3."}))
paid = len(ann_says("SELECT id FROM kill_reports WHERE user_id = 2"))
around("UPDATE saves SET kill_tokens = 0, last_kill_at = ? WHERE user_id = 2 AND slot = 0", [(int(time.time() * 1000) + 60000,)])
check("an empty bucket is the 429 it was, and nothing is paid or recorded",
      slay("slime") == (429, {"error": "Too Many Requests", "message": "Kills are arriving faster than 5 per second."})
      and len(ann_says("SELECT id FROM kill_reports WHERE user_id = 2")) == paid and ann_row("level") == 5)
around("UPDATE saves SET kill_tokens = 50, last_kill_at = 0 WHERE user_id = 2 AND slot = 0")
now = int(time.time())
around("INSERT INTO kill_reports (user_id, slot, enemy_id, xp, at) VALUES (2, 0, 'bat', 1, ?)", [(now - 60,)] * 11)
check("one bat in the world: eleven paid in five minutes is the ceiling, and the twelfth is refused, named",
      slay("bat") == (429, {"error": "Too Many Requests", "message": "Only 1 'bat' exist in the world - that is"
                            " more kills than could have respawned in the last 5 minutes."}))
around("UPDATE kill_reports SET at = ? WHERE user_id = 2 AND enemy_id = 'bat'", [(now - 400,)])
app_a.config["material_scale"] = 2.5
code, body = slay("bat")
check("  the materials' scale is the one handed in, asked on the kill (0.74.0)",
      code == 200 and app_a.config["kill_catalogue"].material_scales[-1] == 2.5, app_a.config["kill_catalogue"].material_scales)
app_a.config["material_scale"] = 1.0
around("UPDATE saves SET kill_tokens = 50, last_kill_at = 0 WHERE user_id = 2 AND slot = 0")
around("DELETE FROM kill_reports WHERE user_id = 2 AND enemy_id = 'bat' AND at > ?", [(now - 200,)])
code, body = slay("bat")
check("  older than the window they do not count; and the stirring land's bat is rolled scaled",
      code == 200 and app_a.config["kill_rolls"][-1] == ("bat", "warrior", 2.0, 1.5) and body.get("xp_gained") == 60,
      body)
said = len(told)
code, body = slay("boss")
check("a mythic: told to everyone online in its own kind, the boss named as a name, and handed back",
      code == 200 and body.get("mythic") == "meteorite"
      and told[said:] == [("mythic", "ann found the Meteorite from the Crowned Beholder!", "ann")], (body, told[said:]))
with app_a.app_context():
    nothing = app_a.config["loot"].create_bag(2, 0, "slime", [])
    big_id, big = app_a.config["loot"].create_bag(2, 0, "slime", [{"item_id": "pebble", "quantity": 1}] * 12)
check("loot's own bag-maker, handed back: nothing dropped is no bag; a roll past its cells is cut, and committed",
      nothing == ("", []) and len(big) == loot.LOOT_BAG_CAPACITY
      and len(ann_says("SELECT position FROM loot_bag_items WHERE bag_id = ?", (big_id,))) == loot.LOOT_BAG_CAPACITY,
      (nothing, len(big)))
check("  and any other monster with its article",
      kill_package.mythic_find_text(KillCatalogue([]), "ann", "meteorite", "icebat") == "ann found the Meteorite from an Ice Bat!"
      and kill_package.mythic_find_text(KillCatalogue([]), "ann", "rock", "bat") == "ann found the rock from a Bat!")
# A boss reads as one mid-sentence (0.134.3): the owner's first mythic said
# "found the Double Axe on Ice The Crowned Beholder!".
check("a boss in the sentence takes 'the', its land first",
      kill_package.boss_in_a_sentence("Ice The Crowned Beholder") == "the Ice Crowned Beholder"
      and kill_package.boss_in_a_sentence("The Crowned Beholder") == "the Crowned Beholder"
      and kill_package.boss_in_a_sentence("Grimbold") == "Grimbold")
# THE RECEIPTS (0.57.0), handed in: with the switch on, a kill is paid only
# against the books' own agreed death for it, and once.
code, body = switch("/api/server/receipts", {"on": True})
check("receipts: the owner's switch, said on the status read, logged - not announced - and its build said back",
      (code, body) == (200, {"kill_receipts": True, "min_client_build": 0}) and stood()["kill_receipts"] is True
      and log[-1] == "boss receipts server: on" and switch("/api/server/receipts", {"on": "yes"})[0] == 400, body)
paid = len(ann_says("SELECT id FROM kill_reports WHERE user_id = 2"))
check("  on: a kill the books have not counted is 'not yet', paid nothing",
      slay("slime") == (202, {"pending": True, "retry_after_ms": kill_package.RECEIPT_RETRY_MS,
                              "message": "The server has not finished counting that fight yet."})
      and len(ann_says("SELECT id FROM kill_reports WHERE user_id = 2")) == paid)
app_a.config["client_build"] = kill_package.RECEIPT_BUILD - 1
check("  and an old game is told to update", slay("slime")[0] == 409)
app_a.config["client_build"] = kill_package.RECEIPT_BUILD
around("INSERT INTO combat_kills (at, enemy_id, user_id, slot, verdict) VALUES (?, 'slime', 2, 0, 'agreed')",
       [(int(time.time()),)])
code, body = slay("slime")
check("  with the books' agreed death it is paid, the death used, and a second claim waits",
      code == 200 and ann_says("SELECT user_id, slot FROM kill_receipts") == [(2, 0)] and slay("slime")[0] == 202, body)
switch("/api/server/receipts", {"on": False})
check("  off again, paid on the game's word", slay("slime")[0] == 200 and stood()["kill_receipts"] is False)
def tool(path, body, as_who="boss", again=True):
    return switch(path, body, as_who, again)


def tool_read(path, as_who="boss"):
    res = client_a.get(path, headers=who(as_who))
    return res.status_code, res.get_json() or {}


def logged_last(action):
    rows = ann_says("SELECT actor_name, action, target_name, detail FROM staff_actions WHERE action = ?"
                    " ORDER BY id DESC LIMIT 1", (action,))
    return rows[0] if rows else None


# The owner's tools, set up here: the boss's warrior in slot 0 at level 10 with
# nothing in the purse, a bank of nothing; ann's slot 0 at level 5 with a
# potion and a pebble, playing, signed in; every gift, snapshot and teleport
# from before gone.
now = int(time.time())
around("DELETE FROM owner_gifts; DELETE FROM save_snapshots; DELETE FROM pending_teleports;"
       " DELETE FROM accounts WHERE user_id IN (1, 2); DELETE FROM trades;"
       " DELETE FROM carry_items WHERE user_id IN (1, 2); DELETE FROM skills WHERE user_id IN (1, 2);"
       " DELETE FROM consume_grants WHERE user_id IN (1, 2); DELETE FROM saves WHERE user_id = 2 AND slot > 0;")
around("INSERT OR REPLACE INTO saves (user_id, slot, class_id, level, area, updated_at, name, gold, xp, xp_to_next)"
       " VALUES (?, ?, 'warrior', ?, ?, ?, ?, ?, 0, 100)",
       [(1, 0, 10, "crypt", now, "Boss", 0), (2, 0, 5, "field", now, "Ann", 70)])
around("INSERT INTO carry_items VALUES (2, 0, ?, ?, ?)", [(0, "smallhealthpotion", 2), (1, "pebble", 1)])
around("INSERT INTO sessions (user_id, last_seen_at, expires_at) VALUES (2, ?, ?)", [(now, now + 3600)])
app_a.config["owners"].discard("ann")

check("owner's tools: a player is told they do not exist; one that changes a purse asks for the password",
      tool("/api/staff/gold", {"slot": 0, "amount": 5}, "ann")[0] == 404
      and tool("/api/staff/gold", {"slot": 0, "amount": 5}, again=False)[0] == 403
      and tool_read("/api/staff/gifts", "ann")[0] == 404)
code, body = tool("/api/staff/gold", {"slot": 0, "amount": 500})
check("gold: into the owner's purse, through the ledger, and on the gifts ledger as his own",
      (code, body) == (200, {"slot": 0, "granted": 500, "where": "carried", "gold": 500, "bank_gold": 0})
      and ann_says("SELECT user_id, slot, kind, gold, source FROM owner_gifts") == [(1, 0, "gold", 500, "staff_gold")],
      body)
code, body = tool("/api/staff/gold", {"slot": 0, "amount": 200, "bank": True})
check("  into the bank, the account made first; and the 400s it had",
      (code, body.get("where"), body.get("bank_gold"), body.get("gold")) == (200, "bank", 200, 500)
      and tool("/api/staff/gold", {"slot": 0, "amount": 0})[1].get("message") == "amount must not be zero"
      and tool("/api/staff/gold", {"slot": 0, "amount": 1000001})[1].get("message")
      == "one grant is at most 1000000 gold"
      and tool("/api/staff/gold", {"slot": 0, "amount": True})[1].get("message") == "amount must be a whole number"
      and tool("/api/staff/gold", {"slot": 0, "amount": -600})[1].get("message")
      == "that would take the balance below zero" and ann_says("SELECT gold FROM saves WHERE user_id = 1")[0][0] == 500,
      body)
code, body = tool("/api/staff/level", {"slot": 0, "level": 12})
check("a level: set like a level-up - no XP in, the next step, the maxima and the pools full, the refill noted",
      code == 200 and (body.get("level"), body.get("was"), body.get("xp_to_next"), body.get("max_hp"), body.get("hp"))
      == (12, 10, 1200, 220, 220)
      and ann_says("SELECT item_id FROM consume_grants WHERE user_id = 1") == [("__levelup__",)]
      and logged_last("level") == ("boss", "level", "boss", "slot 0: level 10 -> 12"), body)
code, body = tool("/api/staff/level", {"username": "ann", "level": 7})
check("  somebody else's: the one they play, a snapshot first, signed out, on THEIR record",
      code == 200 and (body.get("username"), body.get("slot"), body.get("was"), body.get("level"),
                       body.get("sessions_ended")) == ("ann", 0, 5, 7, 1)
      and ann_says("SELECT reason, level FROM save_snapshots WHERE user_id = 2") == [("before-level", 5)]
      and ann_says("SELECT COUNT(*) FROM sessions WHERE user_id = 2")[0][0] == 0
      and logged_last("player_level")[2] == "ann", body)
app_a.config["owners"].add("ann")
check("  a co-owner may set a player's, never the owner's; and the 400 and 404 it had",
      tool("/api/staff/level", {"username": "boss", "level": 3}, "ann")
      == (403, {"error": "Forbidden", "message": "That is the owner's account."})
      and tool("/api/staff/level", {"slot": 0, "level": 100})[1].get("message") == "level must be 1-99"
      and tool("/api/staff/level", {"username": "nobody", "level": 3}) == (404, {"error": "Not Found",
                                                                                 "message": "No such account."}))
app_a.config["owners"].discard("ann")
code, body = tool("/api/staff/skill", {"slot": 0, "skill": "all", "level": 30})
check("skills: all six set to the level asked, no XP into them, each with its next step, logged",
      code == 200 and sorted(body.get("skills", {})) == sorted(["attack", "defense", "agility", "magic", "fishing",
                                                                "cooking"])
      and body["skills"]["attack"] == {"level": 30, "xp": 0, "xp_next": 1500, "was": 1}
      and ann_says("SELECT COUNT(*) FROM skills WHERE user_id = 1 AND slot = 0 AND level = 30 AND xp = 0")[0][0] == 6
      and logged_last("skill")[3].startswith("slot 0: attack 1 -> 30"), body)
around("UPDATE skills SET xp = 77 WHERE user_id = 1 AND slot = 0 AND skill_id = 'magic'")
check("  one skill - set over XP already in it, which it clears - or the 400s it had",
      tool("/api/staff/skill", {"slot": 0, "skill": "magic", "level": 31})[1]["skills"]["magic"]["was"] == 30
      and ann_says("SELECT level, xp FROM skills WHERE user_id = 1 AND slot = 0 AND skill_id = 'magic'") == [(31, 0)]
      and tool("/api/staff/skill", {"slot": 0, "skill": "dancing", "level": 3})[1].get("message")
      == "skill must be one of attack, defense, agility, magic, fishing, cooking, or all"
      and tool("/api/staff/skill", {"slot": 0, "skill": "all", "level": 51})[1].get("message") == "level must be 1-50")
code, body = tool("/api/staff/grant", {"slot": 0, "item_id": "smallhealthpotion", "quantity": 2})
check("an item for yourself: into the bag, logged, on the gifts ledger at its worth",
      code == 200 and (body.get("granted_item_id"), body.get("granted_quantity"), body.get("worth", {}).get("value"))
      == ("smallhealthpotion", 2, 20) and cells_of(body)[0] == ("smallhealthpotion", 2)
      and logged_last("grant")[3] == "2 x smallhealthpotion into slot 0"
      and ann_says("SELECT source, user_id FROM owner_gifts WHERE kind = 'item'") == [("grant", 1)], body)
check("  rolled, or Perfect, as asked; a roll that is no roll, a bad count, a stack too big, refused",
      tool("/api/staff/grant", {"slot": 0, "item_id": "ironsword", "quality": "roll"})[1].get("granted_item_id")
      == "ironsword~d97"
      and tool("/api/staff/grant", {"slot": 0, "item_id": "ironsword", "quality": "perfect"})[1].get("granted_item_id")
      == "ironsword~p_r"
      and tool("/api/staff/grant", {"slot": 0, "item_id": "ironsword~d104"})[0] == 200
      and tool("/api/staff/grant", {"slot": 0, "item_id": "bogus~x"})[1].get("message")
      == "'bogus~x' is not a roll of any item"
      and tool("/api/staff/grant", {"slot": 0, "item_id": "pebble", "quantity": 0})[1].get("message")
      == "quantity must be a positive integer"
      and tool("/api/staff/grant", {"slot": 0, "item_id": "pebble", "quality": "shiny"})[1].get("message")
      == "quality must be plain, roll or perfect"
      and tool("/api/staff/grant", {"slot": 0, "item_id": "smallhealthpotion", "quantity": 6})[1].get("message")
      == "quantity is 6, the most smallhealthpotion stacks to is 5")
code, body = tool("/api/staff/grant", {"username": "ann", "item_id": "pebble"})
check("a gift to a player: into the one they play, a snapshot first, their game told, on their record",
      code == 200 and (body.get("username"), body.get("slot"), body.get("character"), body.get("online"))
      == ("ann", 0, "Ann", False)
      and ann_says("SELECT reason FROM save_snapshots WHERE user_id = 2 ORDER BY id") == [("before-level",),
                                                                                       ("before-give",)]
      and app_a.config["gift_marks"][-1] == (2, 0, "boss", "pebble", 1)
      and logged_last("give")[2:] == ("ann", "1 x pebble into Ann (slot 0)")
      and ann_says("SELECT user_id, source FROM owner_gifts WHERE source = 'give'") == [(2, "give")], body)
around("INSERT INTO carry_items VALUES (2, 0, ?, 'pebble', 1)", [(3,)])
check("  a full bag is the 409 it was, and nothing of the gift is kept - not even its snapshot",
      tool("/api/staff/grant", {"username": "ann", "item_id": "pebble"})
      == (409, {"error": "Conflict", "message": "ann's backpack is full (4 slots)."})
      and len(ann_says("SELECT id FROM save_snapshots WHERE user_id = 2")) == 2)
code, gifts = tool_read("/api/staff/gifts")
check("the gifts report: every gift counted, to players and to yourself, by player and item, the newest first",
      code == 200 and gifts["totals"]["gifts"] == 7 and gifts["to_players"]["gifts"] == 1
      and gifts["to_yourself"]["gold"] == 700 and gifts["recent"][0]["source"] == "give"
      and [p["username"] for p in gifts["by_player"]][:1] == ["boss"] and gifts["username"] is None, gifts)
check("  narrowed to one player, or the 404 for nobody",
      tool_read("/api/staff/gifts?username=ann")[1]["totals"]["gifts"] == 1
      and tool_read("/api/staff/gifts?username=nobody")[0] == 404)
code, hist = tool_read("/api/staff/snapshots?username=ann")
check("a player's save history: their characters, the one played as it is now, its snapshots newest first",
      code == 200 and hist.get("slot") == 0 and hist.get("playing") == 0
      and [s["reason"] for s in hist.get("snapshots", [])] == ["before-give", "before-level"]
      and hist["now"]["level"] == 7 and (hist.get("kept"), hist.get("every_seconds")) == (20, 600), hist)
check("  and the 400s and the 404 it had",
      tool_read("/api/staff/snapshots")[1].get("message") == "username is required"
      and tool_read("/api/staff/snapshots?username=ann&slot=9")[1].get("message") == "slot must be an integer 0-3"
      and tool_read("/api/staff/snapshots?username=ann&slot=2")[0] == 404)
first = hist["snapshots"][-1]["id"]
around("INSERT INTO sessions (user_id, last_seen_at, expires_at) VALUES (2, ?, ?)", [(now, now + 3600)])
around("UPDATE saves SET gold = 120 WHERE user_id = 2 AND slot = 0")
code, body = tool("/api/staff/rollback", {"username": "ann", "snapshot_id": first})
check("a rollback: the level, the purse (through the ledger), the bag put back; undoable, signed out, logged",
      code == 200 and (body.get("restored"), body.get("was", {}).get("level"), body.get("now", {}).get("level"),
                       body.get("now", {}).get("items"), body.get("sessions_ended")) == (first, 7, 5, 2, 1)
      and ann_says("SELECT item_id FROM carry_items WHERE user_id = 2 AND slot = 0 ORDER BY position")
      == [("smallhealthpotion",), ("pebble",)] and body["now"]["gold"] == 70
      and app_a.config["minted"]["gold"][-1] == (2, 0, -50, "staff_rollback")
      and ann_says("SELECT reason FROM save_snapshots WHERE id = ?", (body.get("undo_snapshot"),))
      == [("before-rollback",)]
      and logged_last("rollback")[2] == "ann", body)
around("INSERT INTO trades (trade_id, a_user, a_slot, b_user, b_slot, state, updated_at) VALUES"
       " ('t-roll', 2, 0, 3, 0, 'open', ?)", [(now,)])
check("  not in the middle of a trade; nor somebody else's snapshot; nor a number that is not one",
      tool("/api/staff/rollback", {"username": "ann", "snapshot_id": first})[0] == 409
      and tool("/api/staff/rollback", {"username": "bo", "snapshot_id": first})
      == (404, {"error": "Not Found", "message": "No such snapshot of bo."})
      and tool("/api/staff/rollback", {"username": "ann", "snapshot_id": 1.5})[1].get("message")
      == "snapshot_id must be a whole number"
      and tool("/api/staff/rollback", {"username": "ann", "snapshot_id": first}, again=False)[0] == 403)
around("DELETE FROM trades WHERE trade_id = 't-roll'")
# ONLY SOMEBODY ONLINE IS MOVED (game 0.93.4): ann is away first, then playing.
around("DELETE FROM sessions WHERE user_id = 2 AND token_hash IS NULL")
away_code, away_body = tool("/api/staff/teleport", {"username": "ann", "area": "crypt"}, again=False)
check("a teleport for somebody away is refused, and nothing waits for them",
      away_code == 409 and "not online" in away_body.get("message", "")
      and not ann_says("SELECT id FROM pending_teleports WHERE user_id = 2"), (away_code, away_body))
around("INSERT INTO sessions (user_id, last_seen_at, expires_at) VALUES (?, ?, ?)",
       [(2, int(time.time()), int(time.time()) + 3600)])
code, body = tool("/api/staff/teleport", {"username": "ann", "area": "crypt", "x": 5, "y": 6}, again=False)
moved = ann_says("SELECT id, area, x, y, issued_by FROM pending_teleports WHERE user_id = 2")
check("a teleport: one player moved, queued for their poll, logged - and no password asked",
      (code, body) == (200, {"moved": 1, "username": "ann", "area": "crypt", "x": 5.0, "y": 6.0, "everyone": False})
      and [m[1:] for m in moved] == [("crypt", 5.0, 6.0, "boss")]
      and logged_last("teleport")[2:] == ("ann", "-> crypt (5, 6)"), body)
code, body = tool("/api/staff/teleport", {"everyone": True, "x": 1, "y": 2}, again=False)
check("  everyone, by the owner: to his own area, said in the world; a dev may not",
      code == 200 and body.get("moved") == len(ann_says("SELECT DISTINCT user_id FROM sessions WHERE last_seen_at > ?"
                                                        " AND expires_at > ?", (int(time.time()) - 45, int(time.time()))))
      and body.get("moved") < len(ann_says("SELECT id FROM users")) and body.get("area") == "crypt"
      and body.get("spacing") == 48 and told[-1][1] == "Everyone has been moved to crypt."
      and tool("/api/staff/teleport", {"everyone": True}, "bo", again=False)
      == (403, {"error": "Forbidden", "message": "Only the owner or a co-owner may teleport everyone."})
      and tool("/api/staff/teleport", {"username": "ann"}, "ann", again=False)[0] == 404
      and tool("/api/staff/teleport", {"username": "ann", "x": "far"}, again=False)[1].get("message")
      == "x and y must be numbers"
      and tool("/api/staff/teleport", {}, again=False)[1].get("message") == 'send {"username": "..."} or {"everyone": true}')
mine = ann_says("SELECT id FROM pending_teleports WHERE user_id = 2")[0][0]
check("the acknowledgement: only the game it was for clears it, by its id; a stale or a stranger's clears nothing",
      tool("/api/teleport/ack", {"id": mine}, "bo", again=False) == (200, {"cleared": False})
      and tool("/api/teleport/ack", {"id": mine + 1}, "ann", again=False) == (200, {"cleared": False})
      and tool("/api/teleport/ack", {"id": mine}, "ann", again=False) == (200, {"cleared": True})
      and not ann_says("SELECT id FROM pending_teleports WHERE user_id = 2")
      and tool("/api/teleport/ack", {"id": "x"}, "ann", again=False)[1].get("message") == "id must be a whole number")
check("  and the numbers app.py reads off the package are the ones it had",
      (ownertools_package.DEBUG_GOLD_MAX, ownertools_package.STAFF_LEVEL_MAX, ownertools_package.ROLLBACK_REASON,
       ownertools_package.STAFF_SKILL_ORDER) == (1000000, 99, "staff_rollback",
                                                 ("attack", "defense", "agility", "magic", "fishing", "cooking")))
def mine(method, path, body=None, as_who="ann"):
    res = getattr(client_a, method)(path, headers=who(as_who), json=body)
    return res.status_code, res.get_json() or {}


kept_hue = ann_says("SELECT name_hue FROM users WHERE id = 2")[0][0]
around("UPDATE users SET email = '', email_verified = 0, password_hash = ? WHERE id = 2",
       [(generate_password_hash("hunter22"),)])
app_a.config["codes"].clear()
mailed = app_a.config["mailed"]
check("accountsettings: no recovery address yet - the mask it was handed, nothing to confirm",
      mine("get", "/api/account/email") == (200, {"email": "masked:", "has_email": False, "verified": False}))
check("  the 400s it had: not an address, no password",
      mine("post", "/api/account/email", {"email": "nope", "password": "hunter22"})[1].get("message")
      == "That does not look like an email address."
      and mine("post", "/api/account/email", {"email": "ann@example.com"})[1].get("message")
      == "password is required to change the recovery address.")
tried = len(ann_says("SELECT * FROM login_attempts WHERE reason = 'bad-password-on-email'"))
check("  the wrong password is the 401 it was, written to the login log from the caller's address",
      mine("post", "/api/account/email", {"email": "ann@example.com", "password": "guess"})
      == (401, {"error": "Unauthorized", "message": "That password is not correct."})
      and ann_says("SELECT username, ok, ip FROM login_attempts WHERE reason = 'bad-password-on-email'")[tried:]
      == [("ann", 0, "203.0.113.9")])
app_a.config["mail_on"] = False
code, body = mine("post", "/api/account/email", {"email": "ann@example.com", "password": "hunter22"})
check("  with no mail to send it, refused (503) and nothing stored - not a code mailed nowhere",
      code == 503 and body.get("error") == "Service Unavailable"
      and ann_says("SELECT email FROM users WHERE id = 2") == [("",)] and not app_a.config["codes"], body)
app_a.config["mail_on"] = True
code, body = mine("post", "/api/account/email", {"email": " Ann@Example.com ", "password": "hunter22"})
check("an address set: cleaned, stored unconfirmed, a code kept for it and mailed to it",
      (code, body) == (200, {"email": "masked:ann@example.com", "verified": False,
                             "message": "Check that inbox for a confirmation code."})
      and ann_says("SELECT email, email_verified FROM users WHERE id = 2") == [("ann@example.com", 0)]
      and app_a.config["codes"] == {(2, "verify"): ("424242", "ann@example.com")}
      and mailed[-1][:2] == ("ann@example.com", "Elusion RPG - confirm your recovery address")
      and "424242" in mailed[-1][2] and "15 minutes" in mailed[-1][2], (body, mailed[-1:]))
check("  and read back masked, there, not yet confirmed",
      mine("get", "/api/account/email") == (200, {"email": "masked:ann@example.com", "has_email": True,
                                                  "verified": False}))
check("confirming: no code, or the wrong one, is the 400 it was - and still unconfirmed",
      mine("post", "/api/account/email/verify", {})[1].get("message") == "code is required."
      and mine("post", "/api/account/email/verify", {"code": "111111"})
      == (400, {"error": "Bad Request", "message": "That code is wrong or has expired."})
      and ann_says("SELECT email_verified FROM users WHERE id = 2") == [(0,)])
check("  the right one confirms it, and the code is spent",
      mine("post", "/api/account/email/verify", {"code": " 424242 "})
      == (200, {"verified": True, "message": "Recovery address confirmed."})
      and ann_says("SELECT email_verified FROM users WHERE id = 2") == [(1,)] and not app_a.config["codes"]
      and mine("get", "/api/account/email")[1].get("verified") is True)
check("  and the two that hash are kept out of the write lock, as they were; the reads and the hue are not",
      [getattr(app_a.view_functions[e], "_elusion_no_write_lock", False)
       for e in ("get_account_email", "set_account_email", "verify_account_email", "set_name_colour")]
      == [False, True, True, False])
check("the name colour: a hue on the wheel is stored and answered; past it, or not a number, the 400 it was",
      mine("put", "/api/account/name-colour", {"hue": 123}) == (200, {"name_hue": 123})
      and ann_says("SELECT name_hue FROM users WHERE id = 2") == [(123,)]
      and mine("put", "/api/account/name-colour", {"hue": 360})[1].get("message") == "hue must be a whole number 0-359"
      and mine("put", "/api/account/name-colour", {"hue": "red"})[0] == 400
      and ann_says("SELECT name_hue FROM users WHERE id = 2") == [(123,)])
around("UPDATE users SET email = '', email_verified = 0, password_hash = '', name_hue = ? WHERE id = 2", [(kept_hue,)])
def auth_door(**more):
    app_a.config["door"].update(more)
    return app_a.config["door"]


def knock(path, body=None, as_who=None, token=None, ip=None, method="post"):
    headers = dict(who(as_who) if as_who else {}, **({"X-Test-Token": token} if token else {}),
                   **({"X-Test-IP": ip} if ip else {}))
    res = getattr(client_a, method)(path, headers=headers, json=body)
    return res.status_code, res.get_json() if res.data else None


def logins_logged(**where):
    clause = " AND ".join("%s = ?" % k for k in where) or "1"
    return ann_says("SELECT username, ok, reason, ip FROM login_attempts WHERE " + clause + " ORDER BY rowid",
                    tuple(where.values()))


def newest_login():
    """The last login_attempts row, or a row of Nones when there is none."""
    return (logins_logged() or [(None, None, None, None)])[-1]


the_door = auth_door()
now = int(time.time())
around("DELETE FROM login_attempts; DELETE FROM auth_codes; DELETE FROM trusted_devices;")
around("INSERT INTO login_attempts (username, ok, reason, ip, at) VALUES (?, 0, ?, ?, ?)",
       [("Kit", "no-such-user", "10.0.0.9", now - 60), ("kit", "no-such-user", "10.0.0.9", now - 700),
        ("kit", "no-such-user", "10.9.9.9", now - 60), ("kit", "bad-password", "10.0.0.9", now - 60)])
check("auth: register refuses what it always refused, the gates first and each written to the login log",
      knock("/api/auth/register", {"username": "kit"})[0] == 400
      and (auth_door(closed=True) and knock("/api/auth/register", {"username": "kit", "password": "kitpassword"})[0] == 503)
      and (auth_door(closed=False, ip=("ip-spray", 30))
           and knock("/api/auth/register", {"username": "kit", "password": "kitpassword"})
           == (429, {"error": "Too Many Requests",
                     "message": "Too many failed attempts from this address. Try again in 30 seconds."}))
      and (auth_door(ip=None, probe=("register-probe", 40))
           and knock("/api/auth/register", {"username": "kit", "password": "kitpassword"})[1]["message"]
           == "Too many registration attempts from this address. Try again in 40 seconds.")
      and (auth_door(probe=None, evader={"username": "banned"})
           and knock("/api/auth/register", {"username": "kit", "password": "kitpassword"})
           == (403, {"error": "Forbidden", "message": "New accounts cannot be created from this connection."}))
      and (auth_door(evader=None, install_evader={"username": "banned"})
           and knock("/api/auth/register", {"username": "kit", "password": "kitpassword", "install": "pc1"})[1]["message"]
           == "New accounts cannot be created from this computer.")
      and [r[2] for r in logins_logged(ok=0)][-4:] == ["ip-spray", "register-probe", "register-ban-evasion",
                                                  "register-ban-evasion-install"]
      and ann_says("SELECT COUNT(*) FROM users WHERE username = 'kit'")[0][0] == 0)
auth_door(install_evader=None, hardened=True)
code, body = knock("/api/auth/register", {"username": "kit", "password": "kitpassword", "install": "pc1"})
kit_id = body.get("user_id") if body else None
check("  a new account: its hash stored, its first session issued bound and confirmed, its computer and address computers",
      code == 201 and {k: body.get(k) for k in ("username", "role", "is_owner", "name_hue", "email_verified",
                                                 "needs_email")}
      == {"username": "kit", "role": "wanderer", "is_owner": False, "name_hue": None, "email_verified": False,
          "needs_email": True}
      and the_door["issued"] and body.get("token") == the_door["issued"][-1]["token"]
      and {k: the_door["issued"][-1][k] for k in ("user_id", "install", "hardened", "confirmed")}
      == {"user_id": kit_id, "install": "i:bound", "hardened": True, "confirmed": True}
      and ann_says("SELECT password_hash FROM users WHERE id = ?", (kit_id,)) == [("pw:kitpassword",)]
      and the_door["ips"][-1:] == [(kit_id, "10.0.0.9")] and the_door["installs"][-1:] == [(kit_id, "i:pc1")], (body, the_door["issued"][-1:]))
check("  and its own first-login misses, from this address inside the window, stop counting as a spray - only those",
      [r[2] for r in ann_says("SELECT username, ok, reason, ip FROM login_attempts WHERE lower(username) = 'kit'"
                              " AND reason IN ('no-such-user', 'signup-first-login', 'bad-password') ORDER BY rowid")]
      == ["signup-first-login", "no-such-user", "no-such-user", "bad-password"])
auth_door(hardened=False)
check("  the same name again, any case, is the 409 it was, and written down",
      knock("/api/auth/register", {"username": "KIT", "password": "kitpassword"})
      == (409, {"error": "Conflict", "message": "That username is already taken."})
      and newest_login()[2] == "register-conflict")

del the_door["pruned"][:]
check("login: a closed server and the address throttle come first; a missing name and a wrong password are one 401",
      (auth_door(closed=True) and knock("/api/auth/login", {"username": "kit", "password": "kitpassword"})[0] == 503)
      and (auth_door(closed=False, ip=("ip-spray", 30))
           and knock("/api/auth/login", {"username": "kit", "password": "kitpassword"})[0] == 429)
      and (auth_door(ip=None) and knock("/api/auth/login", {"username": "nobody", "password": "whatever1"})
           == knock("/api/auth/login", {"username": "kit", "password": "wrongpass1"})
           == (401, {"error": "Unauthorized", "message": "Incorrect username or password."}))
      and [r[2] for r in logins_logged(ok=0)][-3:] == ["ip-spray", "no-such-user", "bad-password"]
      and the_door["pruned"][:2] == ["attempts", "sessions"], the_door["pruned"])
check("  the miss that locks it says so, and while it is locked even the right password waits",
      knock("/api/auth/login", {"username": "kit", "password": "wrongpass2"})[0] == 401
      and knock("/api/auth/login", {"username": "kit", "password": "wrongpass3"})[1]
      == {"error": "Too Many Requests", "message": "Too many failed attempts. Try again in 900 seconds."}
      and knock("/api/auth/login", {"username": "kit", "password": "kitpassword"})[0] == 429
      and newest_login()[2] == "account-locked")
around("UPDATE users SET lockout_until = 0, failed_logins = 0, is_banned = 1, ban_reason = 'griefing' WHERE id = ?",
       [(kit_id,)])
check("  a ban is told after the password, never before, with the computer still recorded",
      knock("/api/auth/login", {"username": "kit", "password": "kitpassword", "install": "pc2"})
      == (403, {"error": "Forbidden", "message": "This account is banned.",
                "ban": {"permanent": True, "reason": "griefing"}})
      and the_door["installs"][-1:] == [(kit_id, "i:pc2")]
      and knock("/api/auth/login", {"username": "kit", "password": "wrongpass4"})[0] == 401)
around("UPDATE users SET is_banned = 0, failed_logins = 2 WHERE id = ?", [(kit_id,)])
ended_before = len(the_door["others"])
code, body = knock("/api/auth/login", {"username": "kit", "password": "kitpassword", "install": "pc1"})
check("  the right password: a session, the streak cleared, every other session on it ended, the login logged",
      code == 200 and the_door["issued"] and body.get("token") == the_door["issued"][-1]["token"] and body.get("role") == "player"
      and body.get("staff_unprotected") is False and "device_token" not in body
      and ann_says("SELECT failed_logins, lockout_until FROM users WHERE id = ?", (kit_id,)) == [(0, 0)]
      and the_door["others"][ended_before:] == [(kit_id, body["token"], None)] and newest_login()[1:3] == (1, "")
      and the_door["installs"][-1:] == [(kit_id, "i:pc1")], body)

around("UPDATE users SET role = 'mod', email = 'kit@example.com', email_verified = 1 WHERE id = ?", [(kit_id,)])
mailed = len(the_door["mail"])
code, body = knock("/api/auth/login", {"username": "kit", "password": "kitpassword"})
check("a staff login: the right password is not enough - a code is mailed, once a minute, its purpose its own",
      (code, body) == (202, {"code_required": True, "sent_to": "k***@example.com", "expires_in": 900,
                             "message": "Staff login: we emailed a code to k***@example.com."})
      and len(the_door["mail"]) == mailed + 1 and "123456" in the_door["mail"][-1][2]
      and ann_says("SELECT purpose FROM auth_codes WHERE user_id = ?", (kit_id,)) == [("staff-login",)]
      and knock("/api/auth/login", {"username": "kit", "password": "kitpassword"})[0] == 202
      and len(the_door["mail"]) == mailed + 1 and newest_login()[2] == "code-sent", body)
code, body = knock("/api/auth/login", {"username": "kit", "password": "kitpassword", "code": "654321"})
check("  a wrong code is a 400 - the password was right - and a miss on the streak",
      code == 400 and body.get("error") == "Bad Code" and body.get("code_required") is True
      and ann_says("SELECT failed_logins FROM users WHERE id = ?", (kit_id,)) == [(1,)]
      and newest_login()[2] == "bad-code", body)
code, body = knock("/api/auth/login", {"username": "kit", "password": "kitpassword", "code": "123 456"})
device_token = (body or {}).get("device_token", "")
computers = ann_says("SELECT user_id, role, expires_at - created_at FROM trusted_devices")
check("  the right code, typed with its space: the session, and this computer trusted, at its rank, for thirty days",
      code == 200 and len(device_token) == 43 and computers == [(kit_id, "mod", 30 * 86400)]
      and ann_says("SELECT token_hash FROM trusted_devices") == [("h:" + device_token,)], (body, computers))
mailed = len(the_door["mail"])
code, body = knock("/api/auth/login", {"username": "kit", "password": "kitpassword", "device": device_token})
check("  that computer is not asked again; promoted, it is",
      code == 200 and len(the_door["mail"]) == mailed and "device_token" not in body
      and (around("UPDATE users SET role = 'dev' WHERE id = ?", [(kit_id,)]) is None)
      and knock("/api/auth/login", {"username": "kit", "password": "kitpassword", "device": device_token})[0] == 202)
around("DELETE FROM auth_codes")
around("INSERT INTO trusted_devices (token_hash, user_id, role, created_at, last_used_at, expires_at)"
       " VALUES (?, ?, 'dev', ?, ?, ?)", [("h:old%d" % i, kit_id, now - 100 + i, now, now + 86400) for i in range(6)])
knock("/api/auth/login", {"username": "kit", "password": "kitpassword"})
knock("/api/auth/login", {"username": "kit", "password": "kitpassword", "code": "123456"})
check("  and an account keeps only its newest five computers",
      ann_says("SELECT COUNT(*) FROM trusted_devices WHERE user_id = ?", (kit_id,)) == [(5,)]
      and ann_says("SELECT COUNT(*) FROM trusted_devices WHERE token_hash IN ('h:old0', 'h:old1')") == [(0,)])

USERS["bo"].update(expires_at=now + 7200, name_hue=40, email_verified=1)
around("UPDATE users SET password_hash = 'pw:bo-password', email = 'bo@example.com', email_verified = 1,"
       " failed_logins = 0, lockout_until = 0 WHERE id = 3; DELETE FROM sessions WHERE user_id = 3;")
around("INSERT INTO sessions (user_id, last_seen_at, expires_at, token_hash) VALUES (3, ?, ?, ?)",
       [(now, now + 7200, "h:bo-a"), (now, now + 7200, "h:bo-b")])
code, body = knock("/api/auth/session", as_who="bo", method="get")
check("the heartbeat: stamped, and the same shape as a login, the closing notice on it",
      (code, body) == (200, {"user_id": 3, "username": "bo", "role": "player", "is_owner": False, "name_hue": 40,
                             "expires_at": now + 7200, "maintenance": None, "email_verified": True,
                             "needs_email": False}) and the_door["stamped"][-1:] == [3], body)
code, body = knock("/api/auth/resume", {"install": "pc3"}, as_who="bo", token="bo-a")
check("resume: a new token that ends when the old one would have, the old one ended as rotated",
      code == 200 and the_door["issued"] and body.get("token") == the_door["issued"][-1]["token"] and body.get("expires_at") == now + 7200
      and the_door["issued"][-1]["expires_at"] == now + 7200 and the_door["others"][-1:] == [(3, body["token"], "bo-a")]
      and the_door["installs"][-1:] == [(3, "i:pc3")] and the_door["ips"][-1:] == [(3, "10.0.0.9")], body)
around("DELETE FROM sessions WHERE user_id = 3")
around("INSERT INTO sessions (user_id, last_seen_at, expires_at, token_hash) VALUES (3, ?, ?, ?)",
       [(now, now + 7200, "h:bo-a"), (now, now + 7200, "h:bo-b")])
check("confirm: no password is the 400, a wrong one the 403 - never a 401 - and counted on the session",
      knock("/api/auth/confirm", {}, as_who="bo", token="bo-a")
      == (400, {"error": "Bad Request", "message": "password is required"})
      and knock("/api/auth/confirm", {"password": "nope"}, as_who="bo", token="bo-a")
      == (403, {"error": "Forbidden", "message": "That is not your password.", "confirm_password": True})
      and ann_says("SELECT confirm_misses FROM sessions WHERE token_hash = 'h:bo-a'") == [(1,)])
code, body = knock("/api/auth/confirm", {"password": "bo-password"}, as_who="bo", token="bo-a")
check("  the right one opens the step-up for its window and clears the misses",
      code == 200 and body.get("confirmed") is True and body.get("until", 0) - int(time.time()) in (899, 900)
      and ann_says("SELECT confirm_misses, confirmed_at > 0 FROM sessions WHERE token_hash = 'h:bo-a'") == [(0, 1)])
knock("/api/auth/confirm", {"password": "nope"}, as_who="bo", token="bo-b")
knock("/api/auth/confirm", {"password": "nope"}, as_who="bo", token="bo-b")
check("  and the third wrong one on a session is theft: every session ends, and the game is told",
      knock("/api/auth/confirm", {"password": "nope"}, as_who="bo", token="bo-b")
      == (401, {"error": "Unauthorized", "message": "Somebody else has this login.", "token_stolen": True})
      and the_door["theft"][-1:] == [(3, "3 wrong passwords to confirm")]
      and ann_says("SELECT COUNT(*) FROM sessions WHERE user_id = 3") == [(0,)])
around("DELETE FROM sessions WHERE user_id = 3")
around("INSERT INTO sessions (user_id, last_seen_at, expires_at, token_hash) VALUES (3, ?, ?, ?)",
       [(now, now + 7200, "h:bo-a"), (now, now + 7200, "h:bo-b"), (now, now + 7200, "h:bo-c")])
around("INSERT OR REPLACE INTO trusted_devices (token_hash, user_id, role, created_at, last_used_at, expires_at)"
       " VALUES ('h:bo-pc', 3, 'player', ?, ?, ?)", [(now, now, now + 86400)])
check("logout ends the one session the token is; logout-all every one, and every trusted computer",
      knock("/api/auth/logout", as_who="bo", token="bo-a") == (204, None)
      and [r[0] for r in ann_says("SELECT token_hash FROM sessions WHERE user_id = 3 ORDER BY token_hash")]
      == ["h:bo-b", "h:bo-c"]
      and knock("/api/auth/logout-all", as_who="bo", token="bo-b") == (200, {"revoked": 2})
      and ann_says("SELECT COUNT(*) FROM sessions WHERE user_id = 3") == [(0,)]
      and ann_says("SELECT COUNT(*) FROM trusted_devices WHERE user_id = 3") == [(0,)])

check("the password change refuses what it always did: a body, both strings, the length, the same one again",
      knock("/api/auth/password", ["x"], as_who="bo")[1]["message"] == "Payload must be a JSON object."
      and knock("/api/auth/password", {"current_password": "bo-password"}, as_who="bo")[1]["message"]
      == "current_password and new_password are required strings."
      and knock("/api/auth/password", {"current_password": "bo-password", "new_password": "short"},
                as_who="bo")[1]["message"] == "Field 'new_password' must be at least 8 characters."
      and knock("/api/auth/password", {"current_password": "bo-password", "new_password": "bo-password"},
                as_who="bo")[1]["message"] == "The new password must be different from the current one.")
check("  throttled like a login, and a wrong current password is a 401 and a miss on the streak",
      (auth_door(ip=("ip-spray", 30)) and knock("/api/auth/password", {"current_password": "bo-password",
                                                                  "new_password": "bo-new-password"},
                                           as_who="bo")[0] == 429)
      and (auth_door(ip=None) and knock("/api/auth/password", {"current_password": "guess-one",
                                                          "new_password": "bo-new-password"}, as_who="bo")
           == (401, {"error": "Unauthorized", "message": "The current password is incorrect."}))
      and ann_says("SELECT failed_logins FROM users WHERE id = 3") == [(1,)]
      and newest_login()[2] == "bad-password-on-change")
around("INSERT INTO sessions (user_id, last_seen_at, expires_at, token_hash) VALUES (3, ?, ?, ?)",
       [(now, now + 7200, "h:bo-x"), (now, now + 7200, "h:bo-y")])
around("INSERT OR REPLACE INTO trusted_devices (token_hash, user_id, role, created_at, last_used_at, expires_at)"
       " VALUES ('h:bo-pc', 3, 'player', ?, ?, ?)", [(now, now, now + 86400)])
code, body = knock("/api/auth/password", {"current_password": "bo-password", "new_password": "bo-new-password"},
                   as_who="bo")
check("  changed: the new hash, the streak cleared, every session ended and one issued, the computers forgotten",
      code == 200 and body.get("revoked") == 2 and the_door["issued"] and body.get("token") == the_door["issued"][-1]["token"]
      and the_door["issued"][-1]["confirmed"] is True
      and ann_says("SELECT password_hash, failed_logins FROM users WHERE id = 3") == [("pw:bo-new-password", 0)]
      and [r[0] for r in ann_says("SELECT token_hash FROM sessions WHERE user_id = 3")] == ["h:" + body["token"]]
      and ann_says("SELECT COUNT(*) FROM trusted_devices WHERE user_id = 3") == [(0,)]
      and newest_login()[1:3] == (1, "password-changed"), body)

RECOVER_SAID = {"ok": True, "message": "If that address is on an account, a code is on its way."}
mailed = len(the_door["mail"])
check("recovery: an address on no account, or on one not confirmed, is the same answer and no mail",
      knock("/api/auth/recover", {"email": "nobody@example.com"}) == (200, RECOVER_SAID)
      and (around("UPDATE users SET email_verified = 0 WHERE id = 3") is None)
      and knock("/api/auth/recover", {"email": "BO@example.com"}) == (200, RECOVER_SAID)
      and len(the_door["mail"]) == mailed and newest_login()[2] == "recover-request")
around("UPDATE users SET email_verified = 1 WHERE id = 3")
around("DELETE FROM login_attempts WHERE reason = 'recover-request'")
check("  a confirmed one: the same answer, a reset code stored and mailed - once a minute",
      knock("/api/auth/recover", {"email": "bo@example.com"}) == (200, RECOVER_SAID)
      and len(the_door["mail"]) == mailed + 1 and the_door["mail"][-1][0] == "bo@example.com" and "123456" in the_door["mail"][-1][2]
      and ann_says("SELECT purpose FROM auth_codes WHERE user_id = 3") == [("reset",)]
      and knock("/api/auth/recover", {"email": "bo@example.com"}) == (200, RECOVER_SAID) and len(the_door["mail"]) == mailed + 1)
check("  and the address's ceiling: three requests, then the 429",
      knock("/api/auth/recover", {"email": "x@example.com"}) == (200, RECOVER_SAID)
      and knock("/api/auth/recover", {"email": "x@example.com"})
      == (429, {"error": "Too Many Requests",
                "message": "Too many recovery requests from this address. Try again later."})
      and knock("/api/auth/recover", {"email": "x@example.com"}, ip="10.0.0.10") == (200, RECOVER_SAID))
around("INSERT INTO sessions (user_id, last_seen_at, expires_at, token_hash) VALUES (3, ?, ?, ?)",
       [(now, now + 7200, "h:bo-z")])
around("INSERT OR REPLACE INTO trusted_devices (token_hash, user_id, role, created_at, last_used_at, expires_at)"
       " VALUES ('h:bo-pc', 3, 'player', ?, ?, ?)", [(now, now, now + 86400)])
mailed = len(the_door["mail"])
check("reset: the length first, then the throttle; no account and a wrong code are one 400, both written down",
      knock("/api/auth/reset", {"email": "bo@example.com", "code": "123456", "new_password": "short"})[1]["message"]
      == "Field 'new_password' must be at least 8 characters."
      and (auth_door(ip=("ip-spray", 30)) and knock("/api/auth/reset", {"email": "bo@example.com", "code": "123456",
                                                                   "new_password": "bo-third-password"})[0] == 429)
      and (auth_door(ip=None) and knock("/api/auth/reset", {"email": "nobody@example.com", "code": "123456",
                                                       "new_password": "bo-third-password"})
           == knock("/api/auth/reset", {"email": "bo@example.com", "code": "999999",
                                        "new_password": "bo-third-password"})
           == (400, {"error": "Bad Request", "message": "That code is wrong or has expired."}))
      and [r[2] for r in logins_logged()][-2:] == ["reset-bad-code", "reset-bad-code"]
      and ann_says("SELECT password_hash FROM users WHERE id = 3") == [("pw:bo-new-password",)])
around("UPDATE auth_codes SET code_hash = 'c:123456' WHERE user_id = 3")
signed_in = ann_says("SELECT COUNT(*) FROM sessions WHERE user_id = 3")[0][0]
code, body = knock("/api/auth/reset", {"email": "bo@example.com", "code": "123456",
                                       "new_password": "bo-third-password"})
check("  the right code: the new password, every session and trusted computer gone, and a mail to say so",
      signed_in == 2
      and (code, body) == (200, {"ok": True, "revoked": 2, "message": "Password updated. You can sign in now."})
      and ann_says("SELECT password_hash FROM users WHERE id = 3") == [("pw:bo-third-password",)]
      and ann_says("SELECT COUNT(*) FROM sessions WHERE user_id = 3") == [(0,)]
      and ann_says("SELECT COUNT(*) FROM trusted_devices WHERE user_id = 3") == [(0,)]
      and len(the_door["mail"]) == mailed + 1 and "your password was changed" in the_door["mail"][-1][1]
      and newest_login()[1:3] == (1, "password-reset"), body)
for _key in ("expires_at", "name_hue", "email_verified"):
    USERS["bo"].pop(_key)
# ONE WRITER FOR A REFILL'S NOTE (status/, 19 Oct): every row the four areas
# above wrote went through what status/ handed back, each with what it used to
# write for itself - a potion's pool and amount (the catalogue's "hp", 25), and
# for a refill of every pool none (the columns' own '' and 0, which death/'s
# INSERT took by leaving them out) - and the row the writer makes of it is that
# row, the amount whole as consuming/'s int() made it.
refilled = app_a.config["refills"]
check("refills: a potion's, a revive's, a respawn's, a kill's level and the owner's - each through status/'s writer",
      {("consuming", "smallhealthpotion", "hp", 25), ("death", "__revive__", "", 0),
       ("death", "__respawn__", "", 0), ("kill", "__levelup__", "", 0),
       ("ownertools", "__levelup__", "", 0)} <= set(refilled), refilled)
conn = sqlite3.connect(path_a)
app_a.config["status"].note_refill(conn, 3, 1, "probepotion", 777, target="MANA", amount=9.7)
app_a.config["status"].note_refill(conn, 3, 1, "__probe__", 778)
probes = conn.execute("SELECT user_id, slot, item_id, target, amount, at FROM consume_grants"
                      " WHERE item_id IN ('probepotion', '__probe__') ORDER BY at").fetchall()
conn.execute("DELETE FROM consume_grants WHERE item_id IN ('probepotion', '__probe__')")
conn.commit()
conn.close()
check("  and the row it writes: the pool and a whole amount for a potion, none for a refill of every pool",
      probes == [(3, 1, "probepotion", "MANA", 9, 777), (3, 1, "__probe__", "", 0, 778)], probes)
code, body = switch("/api/server/broadcast", {"body": "  Mind the slimes  ", "kind": "Shout"}, again=False)
check("the owner's voice: said in the world as sent, trimmed, its kind in lower case, its id handed back",
      (code, body) == (200, {"id": len(told), "kind": "shout", "body": "Mind the slimes", "by": "boss"})
      and told[-1] == ("shout", "Mind the slimes", "boss"), body)
check("  the answer keeps the line to its length; empty, or a kind that is not one, is the 400 it was",
      len(switch("/api/server/broadcast", {"body": "x" * 90})[1].get("body", "")) == 60
      and switch("/api/server/broadcast", {"body": "   "})[1].get("message") == "body must be a non-empty message"
      and switch("/api/server/broadcast", {"body": "hi", "kind": "whisper"})[1].get("message")
      == "kind must be 'system' or 'shout'"
      and switch("/api/server/broadcast", {"body": "hi"}, "ann")[0] == 404)
check("and nobody without a login gets in anywhere",
      [client_a.get(path).status_code for path in ("/api/server/stats", "/api/world/events/active", "/api/server/insights",
                                                  "/api/kills?slot=0", "/api/kills/everyone", "/api/friends",
                                                  "/api/loot/bag?bag_id=%s" % bag, "/api/guild", "/api/guild/list",
                                                  "/api/party", "/api/party/voice", "/api/chat", "/api/ignores",
                                                  "/api/trade", "/api/trade/history", "/api/staff/trades",
                                                  "/api/economy/kingdom", "/api/server/world", "/api/staff/reports",
                                                  "/api/staff/users", "/api/staff/actions", "/api/staff/user/ann",
                                                  "/api/account", "/api/save", "/api/character?slot=0",
                                                  "/api/player/status?slot=0", "/api/shop/stall",
                                                  "/api/players/online", "/api/players/nearby?slot=0",
                                                  "/api/server/coowners", "/api/staff/gifts", "/api/staff/snapshots?username=ann", "/api/account/email", "/api/auth/session")]
      + [client_a.post(path, json={"slot": 0}).status_code for path in ("/api/fishing/catch", "/api/cooking/cook",
                                                                         "/api/loot/take", "/api/guild/create",
                                                                         "/api/staff/guild", "/api/party/invite",
                                                                         "/api/chat/send", "/api/chat/image",
                                                                         "/api/trade/offer", "/api/trade/update",
                                                                         "/api/trade/confirm", "/api/trade/cancel",
                                                                         "/api/server/world", "/api/server/world/stir",
                                                                         "/api/staff/ban", "/api/staff/kick",
                                                                         "/api/staff/unban", "/api/staff/mute",
                                                                         "/api/staff/unmute", "/api/chat/report",
                                                                         "/api/report/player",
                                                                         "/api/staff/reports/resolve",
                                                                         "/api/staff/note", "/api/character/equip",
                                                                         "/api/character/unequip",
                                                                         "/api/character/consume",
                                                                         "/api/character/revive",
                                                                         "/api/character/respawn", "/api/bank/items",
                                                                         "/api/bank/gold", "/api/bank/move",
                                                                         "/api/bank/discard",
                                                                         "/api/character/inventory/move",
                                                                         "/api/character/inventory/discard",
                                                                         "/api/character/inventory/cash",
                                                                         "/api/skill/train",
                                                                         "/api/character/delete",
                                                                         "/api/shop/buy", "/api/shop/sell",
                                                                         "/api/presence/ticket",
                                                                         "/api/server/maintenance",
                                                                         "/api/server/minbuild", "/api/server/pvp",
                                                                         "/api/server/trade", "/api/server/coowners",
                                                                         "/api/server/broadcast", "/api/server/receipts",
                                                                         "/api/combat/kill", "/api/staff/gold", "/api/staff/level", "/api/staff/skill", "/api/staff/grant", "/api/staff/rollback", "/api/staff/teleport", "/api/teleport/ack", "/api/account/email", "/api/account/email/verify", "/api/auth/resume", "/api/auth/confirm", "/api/auth/logout", "/api/auth/logout-all", "/api/auth/password")]
      + [client_a.put(path, json={}).status_code for path in ("/api/staff/role", "/api/account/bank",
                                                              "/api/account/lusions", "/api/character/inventory",
                                                              "/api/character/skills", "/api/save",
                                                              "/api/player/status", "/api/account/name-colour")]
      == [401] * 104)


# THE LARDER AND THE SMITH (0.74.0), on the bare app: the catalogue, the
# grants, the ledger and the economy's numbers all handed in.
def ann_bag(cells, gold=None, level=None, cooking=None):
    conn = sqlite3.connect(path_a)
    conn.execute("DELETE FROM carry_items WHERE user_id = 2 AND slot = 0")
    conn.executemany("INSERT INTO carry_items VALUES (2, 0, ?, ?, ?)", cells)
    if gold is not None:
        conn.execute("UPDATE saves SET gold = ? WHERE user_id = 2 AND slot = 0", (gold,))
    if level is not None:
        conn.execute("UPDATE saves SET level = ? WHERE user_id = 2 AND slot = 0", (level,))
    if cooking is not None:
        conn.execute("INSERT OR REPLACE INTO skills VALUES (2, 0, 'cooking', ?, ?)", (cooking, cooking * 10 - 10))
    conn.commit()
    conn.close()


def ann_cells():
    conn = sqlite3.connect(path_a)
    found = {p: (i, q) for p, i, q in conn.execute(
        "SELECT position, item_id, quantity FROM carry_items WHERE user_id = 2 AND slot = 0")}
    conn.close()
    return found


def kitchen(path, body, as_who="ann"):
    res = client_a.post(path, headers=who(as_who), json=dict({"slot": 0}, **body))
    return res.status_code, res.get_json() or {}


ann_bag([(0, "egg", 3), (1, "flour", 1), (2, "pebble", 1)], cooking=3)
app_a.config["burn"] = False
code, body = kitchen("/api/cooking/recipe", {"recipe_id": "pie"})
check("larder: a pie - two eggs and the flour taken through the grant handed in, the pie into the freed cell, XP paid",
      code == 200 and body.get("item_id") == "pie" and body.get("burnt") is False and body.get("output") == "pie"
      and body.get("xp") == 25 and body.get("carry_positions") == [1]
      and body.get("consumed") == [{"item_id": "egg", "quantity": 2}, {"item_id": "flour", "quantity": 1}]
      and ann_cells() == {0: ("egg", 1), 1: ("pie", 1), 2: ("pebble", 1)}
      and body.get("levelled_up") is True and body.get("cooking_level") == body["skills"]["cooking"]["level"] == 5
      and app_a.config["recipe_rolls"][-1] == ("pie", 3), body)
check("  the 404s, 403, 409 and 400s it gives: an egg short, too low a level, no such recipe, nothing named, no character",
      kitchen("/api/cooking/recipe", {"recipe_id": "pie"}) == (404, {"error": "Not Found",
                                                                    "message": "You are missing Egg."})
      and kitchen("/api/cooking/recipe", {"recipe_id": "stew"}) == (409, {"error": "Conflict",
                                                                         "message": "There is no recipe for that."})
      and kitchen("/api/cooking/recipe", {"recipe_id": " "})[0] == 400
      and kitchen("/api/cooking/recipe", {"slot": 3, "recipe_id": "pie"})[0] == 404
      and kitchen("/api/cooking/recipe", {"slot": 9, "recipe_id": "pie"})[0] == 400
      and ann_cells() == {0: ("egg", 1), 1: ("pie", 1), 2: ("pebble", 1)})
ann_bag([(0, "egg", 2), (1, "flour", 1)], cooking=2)
check("  and a cook below the recipe's level is refused before anything is taken",
      kitchen("/api/cooking/recipe", {"recipe_id": "pie"}) == (403, {"error": "Forbidden",
                                                                    "message": "You need cooking level 3."})
      and ann_cells() == {0: ("egg", 2), 1: ("flour", 1)})
ann_bag([(0, "egg", 2), (1, "flour", 1)], cooking=3)
app_a.config["burn"] = True
code, body = kitchen("/api/cooking/recipe", {"recipe_id": "pie"})
check("  burnt: the ingredients are gone all the same, no pie, no XP",
      code == 200 and body.get("burnt") is True and body.get("output") == "" and body.get("xp") == 0
      and ann_cells() == {} and len(body.get("consumed", [])) == 2, body)
app_a.config["burn"] = False
ann_bag([(0, "egg", 3), (1, "flour", 2), (2, "pebble", 1), (3, "pebble", 1)], cooking=3)
check("  a full bag: the 409, and not an egg taken",
      kitchen("/api/cooking/recipe", {"recipe_id": "pie"}) == (409, {"error": "Conflict",
                                                                    "message": "Your backpack is full (4 slots)."})
      and ann_cells() == {0: ("egg", 3), 1: ("flour", 2), 2: ("pebble", 1), 3: ("pebble", 1)})
book = client_a.get("/api/cooking/recipes", headers=who("ann")).get_json() or {}
check("  the recipe book: the catalogue's one recipe, what it needs and pays, what it heals and its buff",
      book == {"recipes": [{"id": "pie", "name": "Pie", "level": 3, "xp": 25, "mastery_level": 9, "required_level": 2,
                            "ingredients": [{"item_id": "egg", "quantity": 2}, {"item_id": "flour", "quantity": 1}],
                            "restores": {"target": "HP", "amount": 40},
                            "buff": {"kind": "MIGHT", "amount": 5, "seconds": 600}}]}, book)

ann_bag([(0, "sword~d100", 1), (1, "ore", 3), (2, "bigsword~d100", 1)], gold=1000, level=2)
holds = len(app_a.config["minted"]["holds"])
smithy = client_a.get("/api/smith/status?slot=0", headers=who("ann")).get_json() or {}
check("smith: the status - no rank yet, the one rank and its cost beside what she carries, each tier's temper",
      smithy == {"rank": 0, "rank_name": "", "temper_step": 3, "temper_cap": 115, "gold": 1000,
                 "ranks": [{"rank": 1, "name": "Journeyman", "max_tier": 3, "level": 3, "gold": 100,
                            "materials": [{"item_id": "ore", "quantity": 1, "have": 3}], "earned": False,
                            "earned_at": 0}],
                 "temper_costs": [{"tier": 2, "gold_rate": 0.1, "materials": [{"item_id": "ore", "quantity": 2,
                                                                                "have": 3}],
                                   "certification": 0, "certification_name": ""},
                                  {"tier": 3, "gold_rate": 0.1, "materials": [{"item_id": "ore", "quantity": 1,
                                                                                "have": 3}],
                                   "certification": 1, "certification_name": "Journeyman"}]}, smithy)
app_a.config["rules"] = {"certification_gold_scale": 2.0, "temper_gold_scale": 3.0}
smithy = client_a.get("/api/smith/status?slot=0", headers=who("ann")).get_json() or {}
check("  the owner's numbers handed in scale the gold: a rank at twice, a temper at three times",
      smithy["ranks"][0]["gold"] == 200 and smithy["temper_costs"][0]["gold_rate"] == 0.3, smithy)
app_a.config["rules"] = {}
code, body = kitchen("/api/smith/quote", {"position": 0, "item_id": "sword~d100"})
check("  a quote: what the roll becomes and what it costs, nothing done",
      (code, body) == (200, {"item_id": "sword~d100", "new_item_id": "sword~d103", "before": {"damage": 100},
                             "after": {"damage": 103}, "gold": 50, "certification": 0, "can": True, "reason": "",
                             "materials": [{"item_id": "ore", "quantity": 2, "have": 3}]})
      and ann_cells()[1] == ("ore", 3) and ann_row("gold") == 1000, body)
check("  and the tier three sword's says the rank it needs",
      kitchen("/api/smith/quote", {"position": 2, "item_id": "bigsword~d100"})[1].get("reason")
      == "You need to be a Journeyman to temper tier 3 gear.")
code, body = kitchen("/api/smith/temper", {"position": 0, "item_id": "sword~d100"})
check("  tempered: the new roll in the same cell, two ores taken, the gold burned through the ledger, the hold moved",
      code == 200 and body.get("item_id") == "sword~d103" and body.get("position") == 0 and body.get("gold") == 950
      and body.get("consumed") == [{"item_id": "ore", "quantity": 2}]
      and ann_cells() == {0: ("sword~d103", 1), 1: ("ore", 1), 2: ("bigsword~d100", 1)} and ann_row("gold") == 950
      and ann_says("SELECT delta, reason FROM gold_ledger WHERE user_id = 2 AND reason = 'smith_temper'") == [
          (-50, "smith_temper")]
      and app_a.config["minted"]["holds"][holds:] == [("moved", 2, "sword~d100", "sword~d103")]
      and body.get("status", {}).get("gold") == 950, body)
check("  the refusals: a stale cell the carry's 409, an ore short, a rank not earned - nothing taken",
      kitchen("/api/smith/temper", {"position": 0, "item_id": "sword~d100"})[1].get("resync", {}).get("reason")
      == "stale_save"
      and kitchen("/api/smith/temper", {"position": 0, "item_id": "sword~d103"})
      == (404, {"error": "Not Found", "message": "You are missing Ore."})
      and kitchen("/api/smith/temper", {"position": 2, "item_id": "bigsword~d100"})
      == (403, {"error": "Forbidden", "message": "You need to be a Journeyman to temper tier 3 gear."})
      and ann_cells() == {0: ("sword~d103", 1), 1: ("ore", 1), 2: ("bigsword~d100", 1)} and ann_row("gold") == 950)
ann_bag([(0, "sword", 1), (1, "sword~d120", 1), (2, "sword~d115", 1), (3, "ore", 9)], gold=10)
check("  a plain piece, a Perfect, one at the cap, a lump of ore, a light purse - each its own words",
      [kitchen("/api/smith/temper", {"position": p, "item_id": i})[1].get("message")
       for p, i in ((0, "sword"), (1, "sword~d120"), (2, "sword~d115"), (3, "ore"))]
      == ["That piece has no rolls to temper.", "That piece is already perfect.", "That piece is fully tempered.",
          "The smith tempers weapons and armour."]
      and kitchen("/api/smith/temper", {"position": 9, "item_id": "x"})[0] == 400
      and ann_cells()[3] == ("ore", 9), [kitchen("/api/smith/temper", {"position": 0, "item_id": "sword"})])
ann_bag([(0, "sword~d100", 1), (3, "ore", 9)], gold=10)
check("  and a purse short of the gold is the 400 the shop gives",
      kitchen("/api/smith/temper", {"position": 0, "item_id": "sword~d100"})
      == (400, {"error": "Bad Request", "message": "That costs 50 gold and you have 10."}))
app_a.config["rules"] = {"temper_gold_scale": 0.0}
check("  the owner's scale at nothing still charges one coin: a temper is never free",
      kitchen("/api/smith/quote", {"position": 0, "item_id": "sword~d100"})[1].get("gold") == 1)
app_a.config["rules"] = {}
ann_bag([(1, "ore", 1)], gold=50, level=2)
check("certify: not a rank, too low a level, then a purse short - the 400, 403 and 400, nothing taken",
      kitchen("/api/smith/certify", {"rank": 2}) == (400, {"error": "Bad Request", "message": "rank must be one of 1"})
      and kitchen("/api/smith/certify", {"rank": 1}) == (403, {"error": "Forbidden", "message": "You need level 3."})
      and ann_bag([(1, "ore", 1)], gold=50, level=3) is None
      and kitchen("/api/smith/certify", {"rank": 1}) == (400, {"error": "Bad Request",
                                                              "message": "That costs 100 gold and you have 50."})
      and ann_cells() == {1: ("ore", 1)})
ann_bag([], gold=500, level=3)
check("  and an ore short, the 404", kitchen("/api/smith/certify", {"rank": 1.0})
      == (404, {"error": "Not Found", "message": "You are missing Ore."}))
ann_bag([(1, "ore", 1), (2, "bigsword~d100", 1)], gold=500, level=3)
code, body = kitchen("/api/smith/certify", {"rank": 1})
check("  earned: the ore taken, the gold burned through the ledger, the rank in the package's table, the new status",
      code == 200 and body.get("rank") == 1 and body.get("rank_name") == "Journeyman" and body.get("gold") == 400
      and body["ranks"][0]["earned"] is True and body.get("consumed") == [{"item_id": "ore", "quantity": 1}]
      and ann_cells() == {2: ("bigsword~d100", 1)} and ann_row("gold") == 400
      and ann_says("SELECT delta, reason FROM gold_ledger WHERE user_id = 2 AND reason = 'royal_certification'")
      == [(-100, "royal_certification")]
      and [r[0] for r in ann_says("SELECT rank FROM smith_ranks WHERE user_id = 2 AND slot = 0")] == [1], body)
check("  twice is the 409, and the tier three sword is the smith's to temper now",
      kitchen("/api/smith/certify", {"rank": 1}) == (409, {"error": "Conflict", "message": "You are already a Journeyman."})
      and kitchen("/api/smith/quote", {"position": 2, "item_id": "bigsword~d100"})[1].get("reason")
      == "You are missing Ore.")
check("  and every route of both packages is 401 with no login",
      [client_a.post(path, json={}).status_code for path in ("/api/cooking/recipe", "/api/smith/quote",
                                                              "/api/smith/temper", "/api/smith/certify",
                                                              "/api/kingdom/donate")]
      + [client_a.get(path).status_code for path in ("/api/cooking/recipes", "/api/smith/status?slot=0")]
      == [401] * 7)
# ECONOMY RULES AND THE OWNER'S WATCH (0.74.0): economyrules/ and
# economywatch/, on the bare app as on the real server.
economyrules.clear_cache()
code, body = (lambda r: (r.status_code, r.get_json() or {}))(client_a.get("/api/economy/rules", headers=who("ann")))
check("economy rules: any player reads the four the game draws, each its default on a table nobody has set",
      code == 200 and body.get("rules") == {key: economyrules.default(key) for key in economyrules.PUBLIC}, body)
check("  the owner's table is the owner's (and a co-owner's): a player gets the bare 404, and so does a change",
      client_a.get("/api/owner/economy/rules", headers=who("ann")).status_code == 404
      and client_a.put("/api/owner/economy/rules", headers=dict(who("ann"), **{"X-Test-Again": "yes"}),
                       json={"key": "trade_tax_rate", "value": 0.1}).status_code == 404)
owner_rules = client_a.get("/api/owner/economy/rules", headers=who("boss")).get_json() or {}
check("  the owner reads every rule with its bounds, and may change them",
      [row["key"] for row in owner_rules.get("rules", [])] == list(economyrules.RULES)
      and owner_rules.get("can_change") is True and owner_rules.get("changes") == [], owner_rules)
code = client_a.put("/api/owner/economy/rules", headers=who("boss"),
                    json={"key": "trade_tax_rate", "value": 0.1}).status_code
check("  a change asks for the password again", code == 403, code)
res = client_a.put("/api/owner/economy/rules", headers=dict(who("boss"), **{"X-Test-Again": "yes"}),
                   json={"key": "trade_tax_rate", "value": 0.1})
changed = res.get_json() or {}
check("  asked again: set, logged in the economy's log and the staff log, and every game told at once",
      res.status_code == 200 and changed.get("changed") is True
      and [r["value"] for r in changed.get("rules", []) if r["key"] == "trade_tax_rate"] == [0.1]
      and changed.get("changes", [{}])[0].get("by") == "boss"
      and staff_log[-1] == "boss economy_rule trade_tax_rate: trade_tax_rate: default (0.05) -> 0.1"
      and client_a.get("/api/economy/rules", headers=who("ann")).get_json()["rules"]["trade_tax_rate"] == 0.1,
      [changed.get("changes"), staff_log[-1:]])
check("  and the second app, on its own database, still has the game's own - the cache is per database",
      app_b.test_client().get("/api/economy/rules", headers=who("ann")).get_json()["rules"]["trade_tax_rate"]
      == economyrules.default("trade_tax_rate"))
res = client_a.put("/api/owner/economy/rules", headers=dict(who("boss"), **{"X-Test-Again": "yes"}),
                   json={"key": "trade_tax_rate", "value": 0.9})
check("  out of bounds is the 400, saying them", res.status_code == 400
      and res.get_json()["message"] == "trade_tax_rate must be from 0 to 0.5 (you sent 0.9).", res.get_json())
app_a.config["owners"].add("ann")
co_read = client_a.get("/api/owner/economy/rules", headers=who("ann"))
co_put = client_a.put("/api/owner/economy/rules", headers=dict(who("ann"), **{"X-Test-Again": "yes"}),
                      json={"key": "trade_tax_rate", "value": None})
app_a.config["owners"].discard("ann")
check("  a co-owner reads them, told she may not change them, and a change is the 404",
      co_read.status_code == 200 and (co_read.get_json() or {}).get("can_change") is False
      and co_put.status_code == 404, [co_read.status_code, co_put.status_code])
res = client_a.put("/api/owner/economy/rules", headers=dict(who("boss"), **{"X-Test-Again": "yes"}),
                   json={"key": "trade_tax_rate", "value": None})
check("  null puts the game's own number back, logged as the default",
      res.status_code == 200 and client_a.get("/api/economy/rules", headers=who("ann")).get_json()["rules"]
      ["trade_tax_rate"] == economyrules.default("trade_tax_rate")
      and staff_log[-1] == "boss economy_rule trade_tax_rate: trade_tax_rate: 0.1 -> default (0.05)", staff_log[-1:])

_flow_now = int(time.time())
_flow_conn = sqlite3.connect(path_a)
for _at, _delta, _reason in ((_flow_now - 86400, 40, "loot"), (_flow_now - 86400, -15, "shop_buy"),
                             (_flow_now, 7, "loot"), (_flow_now, -3, "kingdom_tax"), (_flow_now - 9 * 86400, 999, "loot")):
    _flow_conn.execute("INSERT INTO gold_ledger (at, user_id, slot, delta, reason) VALUES (?, 2, 0, ?, ?)",
                       (_at, _delta, _reason))
_flow_conn.commit()
_since = (_flow_now // 86400 - 2) * 86400
_want = _flow_conn.execute("SELECT COALESCE(SUM(CASE WHEN delta > 0 THEN delta END), 0),"
                           " COALESCE(-SUM(CASE WHEN delta < 0 THEN delta END), 0) FROM gold_ledger WHERE at >= ?",
                           (_since,)).fetchone()
_flow_conn.close()
app_a.config["economy_watch"].cache_clear()
flow = client_a.get("/api/owner/economy/flow?days=3", headers=who("boss")).get_json() or {}
check("the gold flow: three UTC days, oldest first, the window's minted and burned the ledger's own sums",
      flow.get("days") == 3 and len(flow["gold"]["days"]) == 3 and flow["gold"]["days"][-1]["start"] == _flow_now // 86400 * 86400
      and (flow["gold"]["minted"], flow["gold"]["burned"]) == tuple(_want)
      and flow["gold"]["net"] == _want[0] - _want[1], [flow.get("gold", {}).get("minted"), _want])
check("  a player gets the bare 404; days 0 or 91 is the 400",
      client_a.get("/api/owner/economy/flow", headers=who("ann")).status_code == 404
      and client_a.get("/api/owner/economy/flow?days=0", headers=who("boss")).status_code == 400
      and client_a.get("/api/owner/economy/flow?days=91", headers=who("boss")).status_code == 400)
app_a.config.pop("canary_status", None)
never = client_a.get("/api/owner/economy/canary", headers=who("boss")).get_json() or {}
app_a.config["canary_status"] = {"checked_at": int(time.time()) - 60, "ok": False,
                                 "failures": [{"name": "gold conservation (ledger == held)", "detail": "drift 5"}],
                                 "checks": []}
last = client_a.get("/api/owner/economy/canary", headers=who("boss")).get_json() or {}
now_check = client_a.post("/api/owner/economy/canary", headers=who("boss"))
check("the canary: never run says checked_at null; the last report with its age; Check now runs the checks",
      never.get("checked_at", "missing") is None and last.get("ok") is False and 60 <= last.get("age_seconds", 0) < 90
      and last.get("stale") is False and now_check.status_code == 200 and app_a.config["canary_asked"] == ["a"]
      and app_b.config["canary_asked"] == [], [never, last, app_a.config["canary_asked"]])
check("  a player gets the bare 404 from both, and nobody without a login gets in anywhere new",
      client_a.get("/api/owner/economy/canary", headers=who("ann")).status_code == 404
      and client_a.post("/api/owner/economy/canary", headers=who("ann")).status_code == 404
      and [client_a.get(path).status_code for path in ("/api/economy/rules", "/api/owner/economy/rules",
                                                      "/api/owner/economy/flow", "/api/owner/economy/canary")]
      + [client_a.post("/api/owner/economy/canary").status_code,
         client_a.put("/api/owner/economy/rules", json={}).status_code] == [401] * 6)
# THE SERVER'S HEALTH (0.78.0): serverhealth/, on the bare app as on the real
# server - presence.py has written nothing here, so nothing reports.
res = client_a.get("/api/server/health", headers=who("boss"))
health = res.get_json() or {}
check("server health: the owner reads it - no minute written, the routes and the week handed in",
      res.status_code == 200 and health["presence"]["reporting"] is False and health["presence"]["last"] is None
      and health["routes"]["slowest"] == [{"route": "GET read_server_health", "p99_ms": 4.5, "count": 30}]
      and health["receipts"]["verdict"] == "ready" and health["receipts"]["paid"] == 300
      and app_a.config["receipts_asked"] == ["a"] and app_b.config["receipts_asked"] == [], health.get("receipts"))
app_a.config["receipts_on"] = True
switched = client_a.get("/api/server/health", headers=who("boss")).get_json()["receipts"]
app_a.config["receipts_on"] = False
check("  the switch read on each ask, the week kept: on, and the week not asked again",
      switched["verdict"] == "on" and app_a.config["receipts_asked"] == ["a"], switched)
check("  a player gets the bare 404, and nobody without a login gets in",
      client_a.get("/api/server/health", headers=who("ann")).status_code == 404
      and client_a.get("/api/server/health").status_code == 401)
# WHAT BROKE IN THE PLAYERS' GAMES (0.88.0): clienterrors/, on the bare app.
res = client_a.post("/api/client/errors", headers=who("ann"), json={"version": "0.88.0", "area": "field",
      "errors": [{"where": "res://src/x.gd:1", "what": "boom", "count": 2}]})
seen = client_a.get("/api/server/client-errors", headers=who("boss")).get_json() or {}
check("client errors: a game's report is kept, and the owner reads it, players counted, no name",
      res.status_code == 200 and res.get_json() == {"kept": 1, "dropped": 0}
      and [(e["where"], e["players"], e["times"]) for e in seen.get("errors", [])] == [("res://src/x.gd:1", 1, 2)]
      and "ann" not in json.dumps(seen), seen)
check("  a player gets the bare 404 for the list; no login, neither",
      client_a.get("/api/server/client-errors", headers=who("ann")).status_code == 404
      and client_a.get("/api/server/client-errors").status_code == 401
      and client_a.post("/api/client/errors", json={}).status_code == 401)

# MINIGAMES AND THEIR WAIT (0.93.3): minigames/, on the bare app.
first = client_a.post("/api/minigames/enter", headers=who("ann"), json={"game": "endless"})
again = client_a.post("/api/minigames/enter", headers=who("ann"), json={"game": "endless"})
listed = (client_a.get("/api/minigames", headers=who("ann")).get_json() or {}).get("games", [])
check("minigames: Go lets you in once, a second Go inside the day is a 409, and the list says how long",
      first.status_code == 200 and again.status_code == 409
      and [(g["id"], g["ready_in"] > 0) for g in listed] == [("endless", True), ("healerrun", False), ("forge", False),
                                                             ("cloth", False), ("crownfall", False),
                                                             ("pinball", False)],
      (first.status_code, again.status_code))
check("  the owner skips the wait; no login, no way in",
      client_a.post("/api/minigames/enter", headers=who("boss"), json={"game": "endless"}).status_code == 200
      and client_a.post("/api/minigames/enter", headers=who("boss"), json={"game": "endless"}).status_code == 200
      and client_a.get("/api/minigames").status_code == 401)

# THE ENDLESS'S CHEST (0.93.4): a kill rolls into the chest, the chest is read
# and taken from like a bag, the run's schedule is the ceiling, and the next Go
# empties it. ann went in above; bob never has.
paid = client_a.post("/api/minigames/kill", headers=who("ann"),
                     json={"game": "endless", "slot": 0, "enemy_id": "lightsprite"})
chest = client_a.get("/api/loot/chest?game=endless&slot=0", headers=who("ann")).get_json() or {}
check("endless: a kill is paid into the chest - the roll, no XP - and the chest reads like a bag",
      paid.status_code == 200 and paid.get_json().get("used") == 2 and "xp" not in paid.get_json()
      and chest.get("bag_id") == "chest:endless:0" and chest.get("cells") == 36
      and [(c["position"], c["item_id"], c["quantity"]) for c in chest.get("contents", [])]
      == [(0, "smallhealthpotion", 1), (1, "silvercoin", 3)], (paid.status_code, paid.get_json(), chest))
again = client_a.post("/api/minigames/kill", headers=who("ann"),
                      json={"game": "endless", "slot": 0, "enemy_id": "lightsprite"})
over = client_a.post("/api/minigames/kill", headers=who("ann"),
                     json={"game": "endless", "slot": 0, "enemy_id": "lightsprite"})
folded = client_a.get("/api/loot/chest?game=endless&slot=0", headers=who("ann")).get_json() or {}
check("  a second folds onto the same cells; a third is past what the run could have sent (429)",
      again.status_code == 200 and over.status_code == 429
      and [(c["item_id"], c["quantity"]) for c in folded.get("contents", [])]
      == [("smallhealthpotion", 2), ("silvercoin", 6)], (again.status_code, over.status_code, folded))
boss_kill = client_a.post("/api/minigames/kill", headers=who("ann"),
                          json={"game": "endless", "slot": 0, "enemy_id": "lightboss"})
took = client_a.post("/api/loot/take", headers=who("ann"), json={"bag_id": "chest:endless:0", "position": 1})
check("  a boss counts on its own; a chest's cell is taken by /api/loot/take, the coins into the purse",
      boss_kill.status_code == 200 and boss_kill.get_json().get("pet_won") is True
      and took.status_code == 200 and took.get_json().get("credited") == "gold"
      and took.get_json().get("gold_amount") == 300
      and 1 not in [c["position"] for c in (client_a.get("/api/loot/chest?game=endless&slot=0",
                                                          headers=who("ann")).get_json() or {}).get("contents", [])],
      (boss_kill.status_code, took.status_code, took.get_json()))
check("  refused: a monster the run never sends (400), an empty slot (404), no Go today (409), a chest "
      "cell past 35 (400), another account's chest (404)",
      client_a.post("/api/minigames/kill", headers=who("ann"),
                    json={"game": "endless", "slot": 0, "enemy_id": "slime"}).status_code == 400
      and client_a.post("/api/minigames/kill", headers=who("ann"),
                        json={"game": "endless", "slot": 2, "enemy_id": "lightsprite"}).status_code == 404
      and client_a.post("/api/minigames/kill", headers=who("bo"),
                        json={"game": "endless", "slot": 0, "enemy_id": "lightsprite"}).status_code == 409
      and client_a.post("/api/loot/take", headers=who("ann"),
                        json={"bag_id": "chest:endless:0", "position": 36}).status_code == 400
      and client_a.post("/api/loot/take", headers=who("bo"),
                        json={"bag_id": "chest:endless:0", "position": 0}).status_code == 404
      and client_a.post("/api/minigames/kill", json={}).status_code == 401)
client_a.post("/api/minigames/kill", headers=who("boss"), json={"game": "endless", "slot": 0, "enemy_id": "lightsprite"})
before_go = len(ann_says("SELECT * FROM loot_chest_items WHERE user_id = (SELECT id FROM users WHERE username = 'boss')"))
client_a.post("/api/minigames/enter", headers=who("boss"), json={"game": "endless"})
check("  the next Go empties the chest",
      before_go == 2 and not ann_says("SELECT * FROM loot_chest_items WHERE user_id = "
                                      "(SELECT id FROM users WHERE username = 'boss')"), before_go)

# DELETING YOUR OWN ACCOUNT (0.90.0): accountdelete/'s refusals, on the bare app.
res_name = client_a.post("/api/account/delete", headers=who("ann"), json={"confirm": "bob", "password": "x"})
res_owner = client_a.post("/api/account/delete", headers=who("boss"), json={"confirm": "boss", "password": "x"})
res_pass = client_a.post("/api/account/delete", headers=who("ann"), json={"confirm": "ANN", "password": "wrong"})
check("account delete: the wrong name typed is a 400, the owner a 403, the wrong password a 401 and counted",
      res_name.status_code == 400 and res_owner.status_code == 403 and res_pass.status_code == 401
      and app_a.config.get("attempts") == ["bad-password-on-delete"], (res_name.status_code, res_owner.status_code,
                                                         res_pass.status_code))
check("  and nobody without a login gets in", client_a.post("/api/account/delete", json={}).status_code == 401)

# SIGNING IN WITH GOOGLE (0.101.0): on a bare app with no Client ID, every
# route says so, and the account's status says it is not available.
not_set = [client_a.post(path, json={}).status_code for path in
           ("/api/auth/google/start", "/api/auth/google/finish")]
status = client_a.get("/api/account/google", headers=who("ann")).get_json() or {}
check("google sign-in: not set up on a bare app - start and finish 503, ann not linked and it not available",
      not_set == [503, 503] and status.get("available") is False and status.get("linked") is False
      and status.get("staff") is False, (not_set, status))
check("  and the boss is staff, so never offered it",
      (client_a.get("/api/account/google", headers=who("boss")).get_json() or {}).get("staff") is True)

# =============================================================================
section("P-3  two apps from the same code, each its own")
now = int(time.time())
res = client_a.post("/api/world/events", headers=who("boss"), json={"kind": "xp", "amount": 2, "starts_at": now, "hours": 1})
check("an event set on the first app", res.status_code == 201, res.get_json())
on_a = client_a.get("/api/world/events/active", headers=who("ann")).get_json()["events"]
on_b = app_b.test_client().get("/api/world/events/active", headers=who("ann")).get_json()["events"]
check("  is on there, and not on the second", [e["name"] for e in on_a] == ["Double XP"] and on_b == [], (on_a, on_b))
check("  its staff log heard of it, the second's did not", len(logged_a) == 1 and "Double XP" in logged_a[0] and logged_b == [],
      (logged_a, logged_b))
client_a.post("/api/world/events", headers=who("boss"), json={"kind": "loot", "amount": 1.5, "starts_at": now + 86400 + 30,
                                                                 "hours": 2})
check("  and what it says - begun, when first asked; one set ahead, coming - is said on its own app only",
      len(said_a) == 2 and said_a[0].startswith("Double XP has begun, for ")
      and said_a[0].endswith(": 2x XP from every monster.")
      and said_a[1] == "Coming up: 1.5x Loot, in 1 day, for 2 hours - Loot bags drop 1.5x as often from every monster."
      and said_b == [], (said_a, said_b))
board_b = app_b.test_client().get("/api/economy/kingdom", headers=who("ann")).get_json() or {}
check("  and the kingdom board's snapshot is its own app's: the second, asked while the first's is fresh, has nothing",
      board_b.get("total") == 0 and board_b.get("top") == [] and fresh.get("total") == 123, board_b)
check("  and the carry is its own app's: what the first one's grants put in ann's bag is not in the second's",
      ann_carry(app_b) == [None] * 6 and ann_carry() != [None] * 6, ann_carry(app_b))
# =============================================================================
section("P-3t  playtime/ on its own")
# TIME PLAYED (game 0.189.0): the route answers from the bare database, and a
# beat counts on it as on the server's.
pt_answer = client_a.get("/api/account/time", headers=who("ann")).get_json() or {}
with sqlite3.connect(path_a) as pt_db:
    pt_db.row_factory = sqlite3.Row
    pt_id = int(pt_db.execute("SELECT id FROM users WHERE username = 'ann'").fetchone()["id"])
    playtime.count_beat(pt_db, pt_id, 0, 1000)
    playtime.count_beat(pt_db, pt_id, 0, 1020)
    pt_played = int(pt_db.execute("SELECT seconds FROM play_time WHERE user_id = ?", (pt_id,)).fetchone()["seconds"])
check("the account's day from its own users row, and a beat 20 s after the last counts 20",
      pt_answer.get("played") == 0 and "created_at" in pt_answer and pt_played == 20, (pt_answer, pt_played))

for path in (path_a, path_b):
    if os.path.exists(path):
        os.remove(path)

# =============================================================================
section("P-4  every package is here")
check("the code map finds the packages app.py imports: %s" % ", ".join(PACKAGES),
      set(PACKAGES) >= {"playerstats", "events", "insights", "killrecord", "friends", "gathering", "loot", "guilds",
                        "parties", "chat", "trade", "kingdom", "world", "moderation", "staffdesk",
                        "equipment", "consuming", "death", "bank", "carry", "skills", "saves", "status",
                        "shop", "players", "switches", "kill", "ownertools",
                        "accountsettings", "auth"},
      PACKAGES)
check("  and every one of them runs on a bare app in this file", set(PACKAGES) == set(RUN_HERE),
      sorted(set(PACKAGES) ^ set(RUN_HERE)))

print("\n=== %d passed, %d failed ===" % (passed, failed))
if failures:
    print("\nfailed:")
    for name in failures:
        print("  - %s" % name)
sys.exit(1 if failed else 0)
