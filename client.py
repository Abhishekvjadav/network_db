"""
client.py — Nexus Chat Terminal Client
Run with:  python client.py

Must be in the SAME folder as protocol.py
"""

import socket
import threading
import sys
import os
import json
import argparse

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

HOST = "127.0.0.1"
PORT = 9000

# ANSI colors (work in Windows Terminal, PowerShell 7+, and all Linux/Mac)
R  = "\033[0m"       # reset
B  = "\033[1m"       # bold
DM = "\033[2m"       # dim
RD = "\033[31m"      # red
GR = "\033[32m"      # green
YL = "\033[33m"      # yellow
CY = "\033[36m"      # cyan
MG = "\033[35m"      # magenta


class NexusClient:
    def __init__(self, host, port):
        self.host         = host
        self.port         = port
        self.sock         = None
        self.token        = None
        self.username     = None
        self.current_room = "general"
        self.buffer       = ""
        self.running      = False

    def start(self):
        # Enable ANSI on Windows
        if sys.platform == "win32":
            os.system("")

        self.sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        try:
            self.sock.connect((self.host, self.port))
        except ConnectionRefusedError:
            print(f"{RD}✗ Cannot connect to {self.host}:{self.port}{R}")
            print(f"  Make sure server.py is running first.")
            sys.exit(1)

        self.running = True
        threading.Thread(target=self._recv_loop, daemon=True).start()
        self._print_banner()
        self._input_loop()

    # ── Receive (background thread) ───────────────────────────────────

    def _recv_loop(self):
        while self.running:
            try:
                data = self.sock.recv(4096)
                if not data:
                    self._sys("Server closed the connection.")
                    self.running = False
                    break
                self.buffer += data.decode("utf-8")
                while "\n" in self.buffer:
                    line, self.buffer = self.buffer.split("\n", 1)
                    line = line.strip()
                    if line:
                        self._handle(line)
            except OSError:
                if self.running:
                    self._err("Connection lost.")
                break

    def _handle(self, raw: str):
        try:
            p = json.loads(raw)
        except Exception:
            return

        t = p.get("type", "")

        if t == "ok":
            data = p.get("data", {})
            if "token" in data:
                self.token    = data["token"]
                self.username = data.get("username", self.username)
            self._sys(p.get("message", ""))

        elif t == "error":
            self._err(p.get("message", "Error"))

        elif t == "message":
            ts   = p.get("timestamp", "")
            time = ts[11:16] if len(ts) >= 16 else ts
            self._msg(p["room"], p["username"], p["body"], time)

        elif t == "history":
            msgs = p.get("messages", [])
            room = p.get("room", "")
            if msgs:
                print(f"\n  {DM}── #{room} history ──────────────{R}")
                for m in msgs:
                    ts = m.get("timestamp", "")
                    time = ts[11:16] if len(ts) >= 16 else ts
                    self._msg(room, m["username"], m["body"], time)
                print(f"  {DM}────────────────────────────────{R}\n")

        elif t == "user_join":
            print(f"  {DM}{GR}→ {p['username']} joined #{p['room']}{R}")

        elif t == "user_leave":
            print(f"  {DM}{YL}← {p['username']} left #{p['room']}{R}")

        elif t == "typing":
            print(f"  {DM}{p['username']} is typing...{R}          ", end="\r")

        elif t == "rooms":
            rooms = p.get("rooms", [])
            print(f"\n  {B}Public rooms:{R}")
            for r in rooms:
                print(f"    {CY}#{r['name']}{R}")
            print()

        elif t == "users":
            users = p.get("users", [])
            room  = p.get("room", "")
            print(f"\n  {B}Online in #{room} ({len(users)}):{R}")
            for u in users:
                tag = f" {GR}(you){R}" if u == self.username else ""
                print(f"    {CY}{u}{R}{tag}")
            print()

    # ── Input (main thread) ───────────────────────────────────────────

    def _input_loop(self):
        while self.running:
            try:
                prompt = (f"{B}{GR}{self.username}{R} {DM}#{self.current_room}{R} > "
                          if self.username else f"{DM}> {R}")
                line = input(prompt).strip()
            except (EOFError, KeyboardInterrupt):
                self._quit()
                break

            if not line:
                continue
            if line.startswith("/"):
                self._cmd(line)
            else:
                self._send_chat(line)

    def _cmd(self, line: str):
        parts = line.split()
        c = parts[0].lower()

        if c == "/register":
            if len(parts) < 3:
                self._err("Usage: /register <username> <password>")
                return
            self._send({"type": "register", "username": parts[1], "password": parts[2]})

        elif c == "/login":
            if len(parts) < 3:
                self._err("Usage: /login <username> <password>")
                return
            self._send({"type": "login", "username": parts[1], "password": parts[2]})

        elif c == "/logout":
            self._send({"type": "logout", "token": self.token})
            self.token = None
            self.username = None

        elif c == "/join":
            if len(parts) < 2:
                self._err("Usage: /join <room>")
                return
            room = parts[1].lstrip("#")
            self.current_room = room
            self._send({"type": "join_room", "token": self.token, "room": room})

        elif c == "/leave":
            room = parts[1].lstrip("#") if len(parts) > 1 else self.current_room
            self._send({"type": "leave_room", "token": self.token, "room": room})

        elif c == "/create":
            if len(parts) < 2:
                self._err("Usage: /create <room>")
                return
            room = parts[1].lstrip("#")
            priv = 1 if len(parts) > 2 and parts[2] == "private" else 0
            self._send({"type": "create_room", "token": self.token,
                        "room": room, "is_private": priv})
            self.current_room = room

        elif c == "/rooms":
            self._send({"type": "list_rooms", "token": self.token})

        elif c == "/users":
            room = parts[1].lstrip("#") if len(parts) > 1 else self.current_room
            self._send({"type": "list_users", "token": self.token, "room": room})

        elif c == "/history":
            room  = parts[1].lstrip("#") if len(parts) > 1 else self.current_room
            limit = int(parts[2]) if len(parts) > 2 else 20
            self._send({"type": "history", "token": self.token,
                        "room": room, "limit": limit})

        elif c == "/switch":
            if len(parts) < 2:
                self._err("Usage: /switch <room>")
                return
            self.current_room = parts[1].lstrip("#")
            self._sys(f"Active room → #{self.current_room}")

        elif c in ("/quit", "/exit", "/q"):
            self._quit()

        elif c == "/help":
            self._help()
        else:
            self._err(f"Unknown command '{c}'. Type /help for list.")

    def _send_chat(self, body: str):
        if not self.token:
            self._err("Login first → /login <user> <password>")
            return
        self._send({"type": "typing", "token": self.token, "room": self.current_room})
        self._send({"type": "send",   "token": self.token,
                    "room": self.current_room, "body": body})

    def _send(self, packet: dict):
        try:
            self.sock.sendall((json.dumps(packet) + "\n").encode("utf-8"))
        except OSError:
            self._err("Send failed — connection lost.")
            self.running = False

    def _quit(self):
        self.running = False
        try:
            if self.token:
                self._send({"type": "logout", "token": self.token})
            self.sock.close()
        except Exception:
            pass
        print(f"\n{CY}Goodbye!{R}")
        sys.exit(0)

    # ── Display helpers ───────────────────────────────────────────────

    def _msg(self, room, username, body, time):
        color = f"{B}{MG}" if username == self.username else f"{B}{CY}"
        print(f"\r  {DM}[{time}]{R} {color}{username}{R}  {body}")

    def _sys(self, msg):
        print(f"\r  {GR}● {msg}{R}")

    def _err(self, msg):
        print(f"\r  {RD}✗ {msg}{R}")

    def _print_banner(self):
        print(f"\n{B}{CY}╔══════════════════════════════════════╗{R}")
        print(f"{B}{CY}║       NEXUS CHAT CLIENT v1.0         ║{R}")
        print(f"{B}{CY}╠══════════════════════════════════════╣{R}")
        print(f"{B}{CY}║  Connected to {self.host}:{self.port:<20}║{R}")
        print(f"{B}{CY}║  /register <user> <pass>  → sign up  ║{R}")
        print(f"{B}{CY}║  /login    <user> <pass>  → sign in  ║{R}")
        print(f"{B}{CY}║  /help for all commands               ║{R}")
        print(f"{B}{CY}╚══════════════════════════════════════╝{R}\n")

    def _help(self):
        print(f"""
  {B}Commands{R}
  {DM}──────────────────────────────────────────{R}
  {CY}/register{R} <user> <pass>     Create account
  {CY}/login{R}    <user> <pass>     Sign in
  {CY}/logout{R}                     Sign out
  {CY}/join{R}     <room>            Join a room
  {CY}/leave{R}    [room]            Leave room
  {CY}/create{R}   <room> [private]  Create room
  {CY}/switch{R}   <room>            Switch active room
  {CY}/rooms{R}                      List all rooms
  {CY}/users{R}    [room]            Who's online
  {CY}/history{R}  [room] [n]        Last n messages
  {CY}/quit{R}                       Exit
  {DM}──────────────────────────────────────────{R}
  Anything else → sent as a message to current room
""")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--host", default=HOST)
    parser.add_argument("--port", type=int, default=PORT)
    args = parser.parse_args()
    NexusClient(args.host, args.port).start()
