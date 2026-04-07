"""
auth.py — Authentication for Nexus Chat
"""

import bcrypt
import secrets
import datetime
import db

SESSION_HOURS = 24


def hash_password(plain: str) -> str:
    return bcrypt.hashpw(plain.encode("utf-8"), bcrypt.gensalt()).decode("utf-8")


def check_password(plain: str, stored: str) -> bool:
    return bcrypt.checkpw(plain.encode("utf-8"), stored.encode("utf-8"))


def register(username: str, password: str):
    """Returns (True, token) on success or (False, error_message) on failure."""
    if len(username) < 3 or len(username) > 20:
        return False, "Username must be 3-20 characters."
    if not username.replace("_", "").isalnum():
        return False, "Username must be letters, numbers, or underscores."
    if len(password) < 6:
        return False, "Password must be at least 6 characters."

    user_id = db.create_user(username, hash_password(password))
    if user_id is None:
        return False, f"Username '{username}' is already taken."

    token = _make_session(user_id)
    db.set_user_status(user_id, "online")
    print(f"[AUTH] Registered: {username}")
    return True, token


def login(username: str, password: str):
    """Returns (True, token) on success or (False, error_message) on failure."""
    user = db.get_user_by_username(username)
    if user is None:
        return False, "Username not found."
    if not check_password(password, user["pass_hash"]):
        return False, "Wrong password."

    db.delete_user_sessions(user["id"])   # single-session policy
    token = _make_session(user["id"])
    db.set_user_status(user["id"], "online")
    print(f"[AUTH] Login: {username}")
    return True, token


def logout(token: str) -> bool:
    session = db.get_session(token)
    if not session:
        return False
    db.set_user_status(session["user_id"], "offline")
    db.delete_session(token)
    print(f"[AUTH] Logout: {session['username']}")
    return True


def validate_token(token: str):
    """Returns {"user_id": ..., "username": ...} or None if invalid/expired."""
    if not token:
        return None
    session = db.get_session(token)
    if not session:
        return None
    return {"user_id": session["user_id"], "username": session["username"]}


def _make_session(user_id: int) -> str:
    token = secrets.token_hex(32)
    expires = (datetime.datetime.utcnow() +
               datetime.timedelta(hours=SESSION_HOURS)).strftime("%Y-%m-%d %H:%M:%S")
    db.create_session(token, user_id, expires)
    return token
