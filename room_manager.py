"""
room_manager.py — In-memory room tracking and broadcasting
"""

import threading
import socket
import protocol

_lock   = threading.Lock()
_rooms  = {}    # room_name → set of (socket, username)
_clients = {}   # socket → username


def register_client(sock, username: str):
    with _lock:
        _clients[sock] = username


def unregister_client(sock):
    """Remove from all rooms. Returns username or None."""
    with _lock:
        username = _clients.pop(sock, None)
        if username:
            for members in _rooms.values():
                members.discard((sock, username))
    return username


def join_room(sock, username: str, room_name: str) -> bool:
    with _lock:
        if room_name not in _rooms:
            _rooms[room_name] = set()
        entry = (sock, username)
        if entry in _rooms[room_name]:
            return False
        _rooms[room_name].add(entry)
    print(f"[ROOM] {username} → #{room_name}")
    return True


def leave_room(sock, username: str, room_name: str):
    with _lock:
        if room_name in _rooms:
            _rooms[room_name].discard((sock, username))


def get_online_users(room_name: str) -> list:
    with _lock:
        return [u for _, u in _rooms.get(room_name, set())]


def send_to(sock, packet: dict):
    try:
        sock.sendall(protocol.encode(packet))
    except OSError:
        pass


def broadcast(room_name: str, packet: dict, exclude=None):
    data = protocol.encode(packet)
    with _lock:
        targets = list(_rooms.get(room_name, set()))

    dead = []
    for sock, username in targets:
        if sock is exclude:
            continue
        try:
            sock.sendall(data)
        except OSError:
            dead.append((sock, username))

    with _lock:
        for item in dead:
            _rooms.get(room_name, set()).discard(item)


def broadcast_event(room_name: str, username: str, event_type: str, exclude=None):
    broadcast(room_name, {"type": event_type, "room": room_name, "username": username},
              exclude=exclude)
