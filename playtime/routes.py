"""playtime/routes.py - the HTTP edge: one route, the player's own.

    GET /api/account/time

Read only: no write lock, no password again. Its one reader is the game's
Stats window and character select (statsscreen.gd, characterselect.gd);
test_playtime.py holds its shape.
"""
import time

from flask import g

from . import data, services


def register(app, *, require_auth, get_db):
    def read_play_time():
        """
        When your account was made, and how long you have played
        ---
        tags:
          - Account
        parameters:
          - in: header
            name: Authorization
            type: string
            required: true
            description: "Bearer <token>"
        responses:
          200:
            description: "created_at (seconds since 1970), played (seconds), heroes (slot to seconds), now"
          401:
            description: Missing, invalid or expired token
        """
        db = get_db()
        user_id = int(g.user["id"])
        return services.answer(data.created_at(db, user_id), data.played(db, user_id),
                               data.heroes(db, user_id), int(time.time())), 200

    view = require_auth(read_play_time)
    app.add_url_rule("/api/account/time", endpoint="read_play_time", view_func=view, methods=["GET"])
    return view
