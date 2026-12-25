"""Which network connections the game has open, as Windows lists them (GetExtendedTcpTable, the list `netstat -b` prints): addresses,
ports and the program each one belongs to. It reads a list, nothing else. The network reader (live.py) uses it to find the game's server
connection when it is not on the usual port, and to say why it cannot read one (IPv6, or a program in between).

https://learn.microsoft.com/en-us/windows/win32/api/iphlpapi/nf-iphlpapi-getextendedtcptable (read 2026-12-25)
"""

import ctypes
import socket
import struct
import sys
from typing import NamedTuple

GAME_EXE = "dofus.exe"
CONNECTIONS_WITH_PID = 4   # TCP_TABLE_OWNER_PID_CONNECTIONS: every connection with its process, without listening sockets
SYN_SENT, ESTABLISHED = 3, 5
ROW4 = struct.Struct("=I4s4s4s4sI")         # state, local address, local port, remote address, remote port, process
ROW6 = struct.Struct("=16sI4s16sI4sII")     # local address, scope, local port, remote address, scope, remote port, state, process


class Connection(NamedTuple):
    v6: bool
    local: str
    remote: str
    port: int        # the remote port
    state: int
    pid: int

    @property
    def loopback(self) -> bool:
        return self.remote.startswith("127.") or self.remote == "::1"

    @property
    def kind(self) -> str:
        """For a problem report: the kind and the port, never the address ("v4:5555", "v6:443", "local:5555", "v4:5555:waiting")."""
        return f"{'local' if self.loopback else 'v6' if self.v6 else 'v4'}:{self.port}" + (":waiting" if self.state == SYN_SENT else "")


def parse(table: bytes, v6: bool) -> list[Connection]:
    """The rows of a table as Windows writes it: a count, then fixed-size rows, ports in network order."""
    row, out = ROW6 if v6 else ROW4, []
    for i in range(int.from_bytes(table[:4], sys.byteorder)):
        at = 4 + i * row.size
        if at + row.size > len(table):
            break
        if v6:
            local, _, _lport, remote, _, rport, state, pid = row.unpack_from(table, at)
        else:
            state, local, _lport, remote, rport, pid = row.unpack_from(table, at)
        family = socket.AF_INET6 if v6 else socket.AF_INET
        there = socket.inet_ntop(family, remote)
        mapped = there.startswith("::ffff:") and "." in there   # an IPv4 connection of a program that opens IPv6 sockets
        here = socket.inet_ntop(family, local)
        out.append(Connection(v6 and not mapped, here.removeprefix("::ffff:") if mapped else here,
                              there.removeprefix("::ffff:") if mapped else there, int.from_bytes(rport[:2], "big"), state, pid))
    return out


def _table(v6: bool) -> bytes:
    get = ctypes.WinDLL("iphlpapi").GetExtendedTcpTable
    size = ctypes.c_ulong(0)
    family = 23 if v6 else 2   # Windows' AF_INET6, AF_INET
    for _ in range(5):   # the list can grow between asking its size and reading it
        buffer = ctypes.create_string_buffer(max(size.value, 4))
        error = get(buffer, ctypes.byref(size), False, family, CONNECTIONS_WITH_PID, 0)
        if error == 0:
            return buffer.raw
        if error != 122:   # ERROR_INSUFFICIENT_BUFFER
            break
    return b""


def _program(pid: int) -> str:
    from kamakit.helper.overlay import winapi
    return winapi.exe_of_process(pid)


def all_connections() -> list[Connection]:
    return parse(_table(False), False) + parse(_table(True), True)


def of_game() -> list[Connection] | None:
    """The game's connections, or None where they cannot be listed (not Windows, or refused)."""
    if sys.platform != "win32":
        return None
    try:
        found, programs = all_connections(), {}
        for pid in {c.pid for c in found}:
            programs[pid] = _program(pid)
        return [c for c in found if programs[c.pid] == GAME_EXE]
    except (OSError, AttributeError, ValueError):
        return None
