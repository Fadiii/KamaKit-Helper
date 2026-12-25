"""Live reading of the game socket: passive sniffing, reassembly of each TCP direction, game frames out."""

import socket
import threading

from kamakit.helper.i18n import t
from kamakit.protocol.gameserver import select_reply
from kamakit.protocol.recording import GAME_PORTS, MAX_GAME_FRAME, wait_for_interrupt
from kamakit.protocol.framing import Deframer
from kamakit.protocol.rawdecode import decode


def _valid_envelope(payload: bytes) -> bool:
    """A game message (1 reply, 3 event, 4 request) or a connection server's (2), which extensions' observers also see. Anything else is
    noise from a stream joined in the middle."""
    fields = decode(payload)
    return bool(fields) and fields[0][0] in (1, 2, 3, 4) and isinstance(fields[0][1], list)


def _is_ipv4(host: str) -> bool:
    try:
        socket.inet_aton(host)
    except OSError:
        return False
    return host.count(".") == 3


class StreamReader:
    """Frames of one TCP direction as packets arrive. Retransmitted bytes are cut off; bytes that never arrive (a dropped
    packet, or the tool started mid-connection) make the deframer skip to the next place where frames line up."""

    def __init__(self):
        self.deframer = Deframer(validate=_valid_envelope)
        self.deframer.MAX_FRAME = MAX_GAME_FRAME
        self.next_seq: int | None = None

    def feed(self, seq: int, data: bytes) -> list[bytes]:
        if self.next_seq is not None:
            behind = (self.next_seq - seq) & 0xFFFFFFFF
            if behind < 1 << 31:
                if behind >= len(data):
                    return []   # all of it was seen before
                data, seq = data[behind:], self.next_seq
            else:
                self.deframer.mark_gap()   # the segment starts after a hole
        self.next_seq = (seq + len(data)) & 0xFFFFFFFF
        return self.deframer.feed(data)


def parse_ipv4_tcp(data: bytes):
    """(source ip, destination ip, source port, destination port, sequence number, payload) of an IPv4 TCP packet, else None.
    The payload is cut to the IP length: short frames carry link-layer padding."""
    if len(data) < 40 or data[0] >> 4 != 4 or data[9] != 6:
        return None
    ihl = (data[0] & 15) * 4
    total = int.from_bytes(data[2:4], "big")
    if ihl < 20 or len(data) < ihl + 20:
        return None
    offset = (data[ihl + 12] >> 4) * 4
    end = min(len(data), total) if total >= ihl + offset else len(data)
    if offset < 20 or ihl + offset > end:
        return None
    src, dst = ".".join(map(str, data[12:16])), ".".join(map(str, data[16:20]))
    sport, dport = int.from_bytes(data[ihl:ihl + 2], "big"), int.from_bytes(data[ihl + 2:ihl + 4], "big")
    return src, dst, sport, dport, int.from_bytes(data[ihl + 4:ihl + 8], "big"), bytes(data[ihl + offset:end])


def resolve_ipv4(host: str) -> list[str]:
    """The IPv4 addresses of a host name, as this computer resolves it (the game asks the same resolver, so it gets the same ones)."""
    try:
        return list(dict.fromkeys(a[4][0] for a in socket.getaddrinfo(host, None, socket.AF_INET, socket.SOCK_STREAM)))
    except (OSError, UnicodeError):
        return []


GAME_DATA_WAIT_S = 30.0   # after the server choice, seconds without game data before it is reported


def count_ipv6(host: str) -> int:
    """How many IPv6 addresses the host name has here (0 when none, or when it cannot be resolved)."""
    try:
        return len({a[4][0] for a in socket.getaddrinfo(host, None, socket.AF_INET6, socket.SOCK_STREAM)})
    except (OSError, UnicodeError):
        return 0


def has_ipv6_route() -> bool:
    """Whether this computer can reach the internet over IPv6: a UDP "connect" sends nothing, it only asks which address would be used."""
    try:
        with socket.socket(socket.AF_INET6, socket.SOCK_DGRAM) as probe:
            probe.connect(("2001:db8::1", 9))
            address = probe.getsockname()[0]
    except OSError:
        return False
    return not (address.startswith("fe80") or address in ("::1", "::"))


def local_addresses() -> list[str]:
    """This computer's IPv4 addresses: the one the default route uses first, then the others (not loopback)."""
    found: list[str] = []
    try:   # a UDP "connect" sends nothing: it only asks the system which address it would use
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as probe:
            probe.connect(("192.0.2.1", 9))
            found.append(probe.getsockname()[0])
    except OSError:
        pass
    try:
        found += [a[4][0] for a in socket.getaddrinfo(socket.gethostname(), None, socket.AF_INET)]
    except OSError:
        pass
    return [a for a in dict.fromkeys(found) if not a.startswith("127.") and a != "0.0.0.0"]


class RawSniffer:
    """Calls `on_frame(payload, outgoing)` for every game frame, in arrival order. Nothing to install: Windows hands an administrator
    every IPv4 packet of an interface through a raw socket (SIO_RCVALL), in both directions. One socket per local address, each read by
    its own thread. It only reads: nothing is ever sent."""

    def __init__(self, on_frame, ports: tuple[int, ...] = GAME_PORTS, open_socket=None, addresses=None, resolve=None, log=None,
                 report=None, resolve6=None, ipv6_route=None, wait_s: float = GAME_DATA_WAIT_S):
        self.on_frame, self.ports = on_frame, ports
        self._open_socket, self._addresses = open_socket or self._windows_socket, addresses or local_addresses
        self._resolve, self._log = resolve or resolve_ipv4, log or (lambda line: None)
        self._report = report or (lambda code, fields: None)   # a problem for the site's diagnostics (dashboard/diagnostics.py)
        self._resolve6, self._ipv6_route, self._wait_s = resolve6 or count_ipv6, ipv6_route or has_ipv6_route, wait_s
        self._login: dict | None = None   # the latest login's game server: its ports, and the port its data came on (None: not yet)
        self.servers: set[tuple[str, int]] = set()   # (address, port) of the game servers logins went to, on ports other than `ports` (443)
        self._streams: dict[tuple[str, str], StreamReader] = {}
        self._lock = threading.Lock()
        self._sockets: list = []
        self._stop = threading.Event()
        self.running = False

    @staticmethod
    def _windows_socket(address: str):
        s = socket.socket(socket.AF_INET, socket.SOCK_RAW, socket.IPPROTO_IP)
        try:
            s.bind((address, 0))
            s.setsockopt(socket.IPPROTO_IP, socket.IP_HDRINCL, 1)
            s.ioctl(socket.SIO_RCVALL, socket.RCVALL_ON)
        except OSError:
            s.close()
            raise
        s.settimeout(0.5)
        return s

    def _packet(self, data: bytes) -> None:
        parsed = parse_ipv4_tcp(data)
        if parsed is None:
            return
        src, dst, sport, dport, seq, payload = parsed
        if not payload:
            return
        if dport in self.ports or (dst, dport) in self.servers:
            outgoing = True
        elif sport in self.ports or (src, sport) in self.servers:
            outgoing = False
        else:
            return
        with self._lock:
            reader = self._streams.setdefault((f"{src}:{sport}", f"{dst}:{dport}"), StreamReader())
            frames = reader.feed(seq, payload)
        login = self._login
        if not outgoing and login is not None and login["port"] is None and any(f[:1] != b"\x12" for f in frames):
            login["port"] = sport   # the first game message of this login (a connection server's is field 2: 0x12)
            self._log(f"helper: the game reads its server on port {sport}")
            if sport not in self.ports:
                self._report("other_port", self._facts(login))
        for frame in frames:
            if not outgoing:
                self._follow(frame)
            self.on_frame(frame, outgoing)

    def _follow(self, frame: bytes) -> None:
        """The answer to the server choice names the game server and its ports: from now on that server is read on every one of them,
        whichever the game picks. Resolved here, before the next packet is read, so the game's first messages there are not missed.
        Then, apart, the checks for a login whose game data never comes (`_check`)."""
        server = select_reply(frame)
        if server is None:
            return
        extra = [p for p in server.ports if p not in self.ports]
        addresses = ([server.host] if _is_ipv4(server.host) else self._resolve(server.host)) if extra else []
        added = {(a, p) for a in addresses for p in extra} - self.servers
        if added:
            self.servers = self.servers | added   # a new set, swapped in: the other reading threads never see one half changed
            self._log(f"helper: also reading the game server on port {', '.join(map(str, extra))} ({len(addresses)} address(es))")
        elif extra and not addresses:
            self._log(f"helper: could not resolve the game server: only port {', '.join(map(str, self.ports))} is read")
        login = {"port": None, "offered": list(server.ports), "watched": sorted(set(self.ports) | {p for _, p in self.servers}),
                 "server_v4": len(addresses) if extra else None}
        self._login = login
        threading.Thread(target=self._check, args=(login, server.host), daemon=True, name="login-check").start()

    def _facts(self, login: dict) -> dict:
        """What a report says about a login: ports and counts only, never an address or a name."""
        return {k: login[k] for k in ("port", "offered", "watched", "server_v4", "server_v6", "local_v6", "adapters") if login.get(k) is not None}

    def _check(self, login: dict, host: str) -> None:
        """The game connects to its server at once after the server choice (the character list comes from there). No game data
        GAME_DATA_WAIT_S later: the log and the site say so, with what may explain it (an IPv6 connection, which this reader cannot see)."""
        if login["server_v4"] is None:
            login["server_v4"] = 1 if _is_ipv4(host) else len(self._resolve(host))
        login["server_v6"], login["local_v6"], login["adapters"] = self._resolve6(host), self._ipv6_route(), len(self._sockets)
        if self._stop.wait(self._wait_s) or login["port"] is not None or self._login is not login:
            return
        likely = ("ipv6" if login["server_v6"] and login["local_v6"] else "no_ipv4_address" if not login["server_v4"] else "unknown")
        facts = {**self._facts(login), "likely": likely}
        self._log(f"helper: no game data {self._wait_s:.0f} s after the server choice ({', '.join(f'{k} {v}' for k, v in facts.items())})")
        self._report("no_game_data", facts)

    def _read(self, sock) -> None:
        while not self._stop.is_set():
            try:
                data = sock.recv(65565)
            except TimeoutError:
                continue
            except OSError:
                return
            self._packet(data)

    def start(self):
        errors = []
        for address in self._addresses():
            try:
                self._sockets.append(self._open_socket(address))
            except OSError as e:
                errors.append(f"{address}: {e}")
        if not self._sockets:
            raise SystemExit(t("Could not watch the network ({errors}). Run KamaKit Helper as administrator: right-click, Run as administrator.",
                               errors="; ".join(errors or [t("no network address")])))
        for sock in self._sockets:
            threading.Thread(target=self._read, args=(sock,), daemon=True).start()
        self.running = True

    def stop(self) -> None:
        self._stop.set()
        self.running = False
        for sock in self._sockets:
            try:
                sock.close()
            except OSError:
                pass

    def run(self) -> None:
        self.start()
        wait_for_interrupt(self)
