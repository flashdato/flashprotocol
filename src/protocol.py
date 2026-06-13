import socket
from enum import Enum

VERSION = "FP/1"
UDP_PORT = 54321
DEFAULT_TCP_PORT = 55100
DEFAULT_TTL = 30


class MsgType(Enum):
    FIND    = "FIND"
    HELLO   = "HELLO"
    WELCOME = "WELCOME"
    NOPE    = "NOPE"
    MSG     = "MSG"
    ACK     = "ACK"
    BYE     = "BYE"
    OK      = "OK"


def encode(msg_type: MsgType, **fields) -> bytes:
    parts = [msg_type.value, f"version={VERSION}"]
    body = fields.pop("body", None)
    for k, v in fields.items():
        parts.append(f"{k}={v}")
    if body is not None:
        parts.append(f"body={body}")
    return ("|".join(parts) + "\n").encode("utf-8")


def decode(line: str) -> dict:
    line = line.strip()

    body = None
    body_marker = "|body="
    if body_marker in line:
        idx = line.index(body_marker)
        body = line[idx + len(body_marker):]
        line = line[:idx]

    parts = line.split("|")
    try:
        msg_type = MsgType(parts[0])
    except ValueError:
        raise ValueError(f"Unknown message type: {parts[0]!r}")

    result = {"type": msg_type}
    for part in parts[1:]:
        if "=" in part:
            k, v = part.split("=", 1)
            result[k] = v

    if body is not None:
        result["body"] = body

    if result.get("version") != VERSION:
        raise ValueError(f"Version mismatch: got {result.get('version')!r}")

    return result


def send_msg(sock: socket.socket, msg_type: MsgType, **fields):
    sock.sendall(encode(msg_type, **fields))


def recv_msg(sock_file) -> dict:
    line = sock_file.readline()
    if not line:
        raise ConnectionError("Connection closed by peer")
    return decode(line)
