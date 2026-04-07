"""
protocol.py — Shared message protocol for Nexus Chat
"""

import json

MSG_REGISTER    = "register"
MSG_LOGIN       = "login"
MSG_LOGOUT      = "logout"
MSG_SEND        = "send"
MSG_JOIN_ROOM   = "join_room"
MSG_LEAVE_ROOM  = "leave_room"
MSG_CREATE_ROOM = "create_room"
MSG_HISTORY     = "history"
MSG_TYPING      = "typing"
MSG_LIST_ROOMS  = "list_rooms"
MSG_LIST_USERS  = "list_users"

RES_OK          = "ok"
RES_ERROR       = "error"
RES_MESSAGE     = "message"
RES_TYPING      = "typing"
RES_USER_JOIN   = "user_join"
RES_USER_LEAVE  = "user_leave"
RES_HISTORY     = "history"
RES_ROOMS       = "rooms"
RES_USERS       = "users"

BUFFER_SIZE = 4096


def encode(packet: dict) -> bytes:
    return (json.dumps(packet) + "\n").encode("utf-8")


def decode(raw: str) -> dict:
    return json.loads(raw.strip())


def ok(message: str = "Success", data: dict = None) -> dict:
    p = {"type": RES_OK, "message": message}
    if data:
        p["data"] = data
    return p


def error(message: str) -> dict:
    return {"type": RES_ERROR, "message": message}


def chat_message(room: str, username: str, body: str, timestamp: str) -> dict:
    return {
        "type":      RES_MESSAGE,
        "room":      room,
        "username":  username,
        "body":      body,
        "timestamp": timestamp,
    }
