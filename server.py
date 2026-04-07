"""
server.py — Nexus Chat TCP Server
Run with:  python server.py

All files (db.py, auth.py, room_manager.py, protocol.py)
must be in the SAME folder as this file.
"""

import socket
import threading
import sys
import os
import datetime

# Make sure Python finds the other files in the same folder
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import db
import auth
import room_manager as rm
import protocol as proto

HOST = "0.0.0.0"
PORT = 9000


class ClientHandler(threading.Thread):
    def __init__(self, sock, addr):
        super().__init__(daemon=True)
        self.sock     = sock
        self.addr     = addr
        self.token    = None
        self.username = None
        self.buffer   = ""

    # ── Main receive loop ─────────────────────────────────────────────

    def run(self):
        print(f"[+] Connected: {self.addr}")
        rm.send_to(self.sock, proto.ok(
            "Welcome to Nexus Chat! Use /register or /login to start.",
            {"server": "Nexus Chat v1.0"}
        ))
        try:
            while True:
                chunk = self.sock.recv(proto.BUFFER_SIZE)
                if not chunk:
                    break
                self.buffer += chunk.decode("utf-8")
                while "\n" in self.buffer:
                    line, self.buffer = self.buffer.split("\n", 1)
                    line = line.strip()
                    if line:
                        self._dispatch(line)
        except (ConnectionResetError, BrokenPipeError, OSError):
            pass
        finally:
            self._on_disconnect()

    def _dispatch(self, raw: str):
        try:
            packet = proto.decode(raw)
        except Exception:
            rm.send_to(self.sock, proto.error("Bad JSON packet."))
            return

        t = packet.get("type", "")

        # Public (no auth needed)
        if   t == proto.MSG_REGISTER:    self._register(packet)
        elif t == proto.MSG_LOGIN:        self._login(packet)
        # Auth required
        elif t == proto.MSG_LOGOUT:       self._logout()
        elif t == proto.MSG_SEND:         self._send_msg(packet)
        elif t == proto.MSG_JOIN_ROOM:    self._join_room(packet)
        elif t == proto.MSG_LEAVE_ROOM:   self._leave_room(packet)
        elif t == proto.MSG_CREATE_ROOM:  self._create_room(packet)
        elif t == proto.MSG_HISTORY:      self._history(packet)
        elif t == proto.MSG_TYPING:       self._typing(packet)
        elif t == proto.MSG_LIST_ROOMS:   self._list_rooms()
        elif t == proto.MSG_LIST_USERS:   self._list_users(packet)
        else:
            rm.send_to(self.sock, proto.error(f"Unknown type: '{t}'"))

    # ── Token helper ──────────────────────────────────────────────────

    def _auth(self, packet: dict):
        """Validate token from packet or stored token. Returns user dict or None."""
        token = packet.get("token") or self.token
        if not token:
            rm.send_to(self.sock, proto.error("Not logged in. Use /login first."))
            return None
        user = auth.validate_token(token)
        if not user:
            rm.send_to(self.sock, proto.error("Session expired. Please /login again."))
            self.token = None
            self.username = None
            return None
        return user

    # ── Handlers ──────────────────────────────────────────────────────

    def _register(self, p):
        ok, result = auth.register(p.get("username", ""), p.get("password", ""))
        if not ok:
            rm.send_to(self.sock, proto.error(result))
            return
        self.token    = result
        self.username = p["username"].strip()
        rm.register_client(self.sock, self.username)
        self._do_join("general")
        rm.send_to(self.sock, proto.ok(
            f"Registered as '{self.username}'. Welcome!",
            {"token": self.token, "username": self.username}
        ))

    def _login(self, p):
        ok, result = auth.login(p.get("username", ""), p.get("password", ""))
        if not ok:
            rm.send_to(self.sock, proto.error(result))
            return
        self.token    = result
        self.username = p["username"].strip()
        rm.register_client(self.sock, self.username)
        self._do_join("general")
        rm.send_to(self.sock, proto.ok(
            f"Welcome back, {self.username}!",
            {"token": self.token, "username": self.username}
        ))

    def _logout(self):
        if self.token:
            auth.logout(self.token)
        rm.unregister_client(self.sock)
        self.token = None
        self.username = None
        rm.send_to(self.sock, proto.ok("Logged out. Goodbye!"))

    def _send_msg(self, p):
        user = self._auth(p)
        if not user:
            return
        room_name = p.get("room", "").strip()
        body      = p.get("body", "").strip()
        if not room_name:
            rm.send_to(self.sock, proto.error("Missing 'room'."))
            return
        if not body:
            rm.send_to(self.sock, proto.error("Empty message."))
            return
        if len(body) > 2000:
            rm.send_to(self.sock, proto.error("Message too long (max 2000 chars)."))
            return
        room = db.get_room(room_name)
        if not room:
            rm.send_to(self.sock, proto.error(f"Room '#{room_name}' not found."))
            return
        ts = datetime.datetime.utcnow().strftime("%Y-%m-%d %H:%M:%S")
        db.save_message(room["id"], user["user_id"], body)
        rm.broadcast(room_name, proto.chat_message(room_name, user["username"], body, ts))

    def _join_room(self, p):
        user = self._auth(p)
        if not user:
            return
        room_name = p.get("room", "").strip()
        if not db.get_room(room_name):
            rm.send_to(self.sock, proto.error(f"Room '#{room_name}' doesn't exist."))
            return
        self._do_join(room_name)

    def _do_join(self, room_name: str):
        """Internal join — add to DB membership, broadcast event, send history."""
        room = db.get_room(room_name)
        if not room or not self.username:
            return
        user = auth.validate_token(self.token)
        if user:
            db.add_room_member(room["id"], user["user_id"])
        joined = rm.join_room(self.sock, self.username, room_name)
        if joined:
            rm.broadcast_event(room_name, self.username, proto.RES_USER_JOIN,
                               exclude=self.sock)
        history = db.get_history(room["id"], 30)
        rm.send_to(self.sock, {"type": proto.RES_HISTORY, "room": room_name, "messages": history})
        rm.send_to(self.sock, proto.ok(f"Joined #{room_name}.", {"room": room_name}))

    def _leave_room(self, p):
        user = self._auth(p)
        if not user:
            return
        room_name = p.get("room", "").strip()
        rm.leave_room(self.sock, self.username, room_name)
        rm.broadcast_event(room_name, self.username, proto.RES_USER_LEAVE)
        rm.send_to(self.sock, proto.ok(f"Left #{room_name}."))

    def _create_room(self, p):
        user = self._auth(p)
        if not user:
            return
        name       = p.get("room", "").strip().lower()
        is_private = int(p.get("is_private", 0))
        if len(name) < 2:
            rm.send_to(self.sock, proto.error("Room name too short (min 2 chars)."))
            return
        if not name.replace("-", "").replace("_", "").isalnum():
            rm.send_to(self.sock, proto.error("Room name: letters, numbers, - and _ only."))
            return
        room_id = db.create_room(name, user["user_id"], is_private)
        if room_id is None:
            rm.send_to(self.sock, proto.error(f"Room '#{name}' already exists."))
            return
        self._do_join(name)

    def _history(self, p):
        user = self._auth(p)
        if not user:
            return
        room_name = p.get("room", "general").strip()
        limit     = min(int(p.get("limit", 50)), 100)
        room = db.get_room(room_name)
        if not room:
            rm.send_to(self.sock, proto.error(f"Room '#{room_name}' not found."))
            return
        msgs = db.get_history(room["id"], limit)
        rm.send_to(self.sock, {"type": proto.RES_HISTORY, "room": room_name, "messages": msgs})

    def _typing(self, p):
        user = self._auth(p)
        if not user:
            return
        rm.broadcast_event(p.get("room", "general"), user["username"],
                           proto.RES_TYPING, exclude=self.sock)

    def _list_rooms(self):
        rm.send_to(self.sock, {"type": proto.RES_ROOMS, "rooms": db.list_public_rooms()})

    def _list_users(self, p):
        user = self._auth(p)
        if not user:
            return
        room_name = p.get("room", "general")
        rm.send_to(self.sock, {
            "type":  proto.RES_USERS,
            "room":  room_name,
            "users": rm.get_online_users(room_name),
        })

    def _on_disconnect(self):
        username = rm.unregister_client(self.sock)
        if self.token:
            auth.logout(self.token)
        try:
            self.sock.close()
        except OSError:
            pass
        print(f"[-] Disconnected: {self.addr} ({username or 'unauthenticated'})")


# ── Entry point ───────────────────────────────────────────────────────

def main():
    db.init_db()

    srv = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    srv.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    srv.bind((HOST, PORT))
    srv.listen(100)

    print("╔══════════════════════════════════════╗")
    print("║       NEXUS CHAT SERVER v1.0         ║")
    print(f"║  Listening on {HOST}:{PORT}        ║")
    print("║  Press Ctrl+C to stop                ║")
    print("╚══════════════════════════════════════╝")

    try:
        while True:
            client_sock, addr = srv.accept()
            ClientHandler(client_sock, addr).start()
    except KeyboardInterrupt:
        print("\n[SERVER] Shutting down.")
    finally:
        srv.close()


if __name__ == "__main__":
    main()
