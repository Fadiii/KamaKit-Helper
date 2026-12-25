"""The game server a login goes to, from the connection server's answer to the server choice.

That answer is `2{4: {1: {1: ticket (32 hex), 2: game host name, 3: packed ports}}}`; the ports were [5555, 443] (protocol-3.7.12.12.md).
The game connects to one of them: most computers use 5555, but a network that blocks it leaves 443, and a Helper that read only 5555
then saw the login and nothing of the character (a player's log, 2026-12-25). The Helper reads the host and ports from here and follows
that one server on all of them. The ticket is a login secret: nothing here keeps or logs it.
"""

from dataclasses import dataclass

from kamakit.protocol.messages import unpack_varints
from kamakit.protocol.rawdecode import decode
from kamakit.protocol.wire import encode


@dataclass(frozen=True)
class GameServer:
    host: str
    ports: tuple[int, ...]


def _inner(payload: bytes) -> dict | None:
    if payload[:1] != b"\x12":   # field 2: a connection server message
        return None
    try:
        top = decode(payload)
        if not top or top[0][0] != 2 or not isinstance(top[0][1], list):
            return None
        reply = [value for number, value in top[0][1] if number == 4]
        inner = dict(dict(reply[0])[1])
    except (KeyError, IndexError, TypeError, ValueError):
        return None
    return inner if isinstance(inner.get(2), str) and inner.get(2) else None


def ports_of(inner: dict) -> list[int]:
    ports = inner.get(3, b"")
    if isinstance(ports, list):   # packed varints that happen to parse as a message: back to raw bytes
        ports = encode(ports)
    elif isinstance(ports, str):
        ports = ports.encode()
    if isinstance(ports, int):
        return [ports]
    try:
        return unpack_varints(ports)
    except (IndexError, ValueError):
        return []


def select_reply(payload: bytes) -> GameServer | None:
    """The game server this answer sends the game to, else None (any other message, or a refusal)."""
    inner = _inner(payload)
    if inner is None:
        return None
    return GameServer(inner[2], tuple(p for p in dict.fromkeys(ports_of(inner)) if type(p) is int and 0 < p < 65536))
