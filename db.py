"""
db.py — Database layer for Nexus Chat (SQLite)
All files live in the same folder as server.py
"""

import sqlite3
import os
import threading

# DB file is created in the same folder as this script
DB_PATH = os.path.join(os.path.dirname(os.path.abspath(__file__)), "nexus_chat.db")

_local = threading.local()


def _connect() -> sqlite3.Connection:
    if not hasattr(_local, "conn") or _local.conn is None:
        conn = sqlite3.connect(DB_PATH, check_same_thread=False)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA journal_mode=WAL")
        conn.execute("PRAGMA foreign_keys=ON")
        _local.conn = conn
    return _local.conn


def init_db():
    """Create all tables directly (no external .sql file needed)."""
    conn = _connect()
    conn.executescript("""
        CREATE TABLE IF NOT EXISTS users (
            id         INTEGER PRIMARY KEY AUTOINCREMENT,
            username   TEXT    NOT NULL UNIQUE,
            pass_hash  TEXT    NOT NULL,
            status     TEXT    DEFAULT 'offline',
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        );

        CREATE TABLE IF NOT EXISTS rooms (
            id         INTEGER PRIMARY KEY AUTOINCREMENT,
            name       TEXT    NOT NULL UNIQUE,
            owner_id   INTEGER,
            is_private INTEGER DEFAULT 0,
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        );

        CREATE TABLE IF NOT EXISTS messages (
            id         INTEGER PRIMARY KEY AUTOINCREMENT,
            room_id    INTEGER NOT NULL,
            user_id    INTEGER NOT NULL,
            body       TEXT    NOT NULL,
            msg_type   TEXT    DEFAULT 'text',
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        );

        CREATE TABLE IF NOT EXISTS room_members (
            room_id   INTEGER NOT NULL,
            user_id   INTEGER NOT NULL,
            PRIMARY KEY (room_id, user_id)
        );

        CREATE TABLE IF NOT EXISTS sessions (
            token      TEXT PRIMARY KEY,
            user_id    INTEGER NOT NULL,
            expires_at TIMESTAMP NOT NULL,
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        );

        CREATE INDEX IF NOT EXISTS idx_messages_room ON messages(room_id, created_at);
        CREATE INDEX IF NOT EXISTS idx_sessions_token ON sessions(token);

        INSERT OR IGNORE INTO rooms (name, owner_id, is_private) VALUES ('general', NULL, 0);
    """)
    conn.commit()
    print(f"[DB] Ready → {DB_PATH}")


# ── Users ─────────────────────────────────────────────────────────────

def create_user(username, pass_hash):
    conn = _connect()
    try:
        cur = conn.execute(
            "INSERT INTO users (username, pass_hash) VALUES (?, ?)",
            (username, pass_hash)
        )
        conn.commit()
        return cur.lastrowid
    except sqlite3.IntegrityError:
        return None


def get_user_by_username(username):
    return _connect().execute(
        "SELECT * FROM users WHERE username = ?", (username,)
    ).fetchone()


def get_user_by_id(user_id):
    return _connect().execute(
        "SELECT * FROM users WHERE id = ?", (user_id,)
    ).fetchone()


def set_user_status(user_id, status):
    conn = _connect()
    conn.execute("UPDATE users SET status = ? WHERE id = ?", (status, user_id))
    conn.commit()


# ── Sessions ──────────────────────────────────────────────────────────

def create_session(token, user_id, expires_at):
    conn = _connect()
    conn.execute(
        "INSERT INTO sessions (token, user_id, expires_at) VALUES (?, ?, ?)",
        (token, user_id, expires_at)
    )
    conn.commit()


def get_session(token):
    return _connect().execute(
        """SELECT s.*, u.username, u.id as uid
           FROM sessions s JOIN users u ON s.user_id = u.id
           WHERE s.token = ? AND s.expires_at > CURRENT_TIMESTAMP""",
        (token,)
    ).fetchone()


def delete_session(token):
    conn = _connect()
    conn.execute("DELETE FROM sessions WHERE token = ?", (token,))
    conn.commit()


def delete_user_sessions(user_id):
    conn = _connect()
    conn.execute("DELETE FROM sessions WHERE user_id = ?", (user_id,))
    conn.commit()


# ── Rooms ─────────────────────────────────────────────────────────────

def get_room(name):
    return _connect().execute(
        "SELECT * FROM rooms WHERE name = ?", (name,)
    ).fetchone()


def create_room(name, owner_id, is_private=0):
    conn = _connect()
    try:
        cur = conn.execute(
            "INSERT INTO rooms (name, owner_id, is_private) VALUES (?, ?, ?)",
            (name, owner_id, is_private)
        )
        conn.commit()
        add_room_member(cur.lastrowid, owner_id)
        return cur.lastrowid
    except sqlite3.IntegrityError:
        return None


def list_public_rooms():
    rows = _connect().execute(
        "SELECT name, is_private FROM rooms WHERE is_private = 0 ORDER BY name"
    ).fetchall()
    return [dict(r) for r in rows]


def add_room_member(room_id, user_id):
    conn = _connect()
    conn.execute(
        "INSERT OR IGNORE INTO room_members (room_id, user_id) VALUES (?, ?)",
        (room_id, user_id)
    )
    conn.commit()


def remove_room_member(room_id, user_id):
    conn = _connect()
    conn.execute(
        "DELETE FROM room_members WHERE room_id = ? AND user_id = ?",
        (room_id, user_id)
    )
    conn.commit()


def get_room_members(room_id):
    rows = _connect().execute(
        """SELECT u.username FROM room_members rm
           JOIN users u ON rm.user_id = u.id WHERE rm.room_id = ?""",
        (room_id,)
    ).fetchall()
    return [r["username"] for r in rows]


# ── Messages ──────────────────────────────────────────────────────────

def save_message(room_id, user_id, body, msg_type="text"):
    conn = _connect()
    cur = conn.execute(
        "INSERT INTO messages (room_id, user_id, body, msg_type) VALUES (?, ?, ?, ?)",
        (room_id, user_id, body, msg_type)
    )
    conn.commit()
    return cur.lastrowid


def get_history(room_id, limit=50):
    rows = _connect().execute(
        """SELECT u.username, m.body, m.msg_type,
                  strftime('%Y-%m-%d %H:%M:%S', m.created_at) as timestamp
           FROM messages m JOIN users u ON m.user_id = u.id
           WHERE m.room_id = ?
           ORDER BY m.created_at DESC LIMIT ?""",
        (room_id, limit)
    ).fetchall()
    return [dict(r) for r in reversed(rows)]
