"""Live reading of the game socket: passive sniffing, reassembly of each TCP direction, game frames out."""

import threading

from kamakit.helper.i18n import t
from kamakit.protocol.recording import GAME_PORTS, MAX_GAME_FRAME, wait_for_interrupt
from kamakit.protocol.framing import Deframer
from kamakit.protocol.rawdecode import decode


def _valid_envelope(payload: bytes) -> bool:
    """A game message (1 reply, 3 event, 4 request) or a connection server's (2), which extensions' observers also see. Anything else is
    noise from a stream joined in the middle."""
    fields = decode(payload)
    return bool(fields) and fields[0][0] in (1, 2, 3, 4) and isinstance(fields[0][1], list)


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


def local_addresses() -> list[str]:
    """This computer's IPv4 addresses: the one the default route uses first, then the others (not loopback)."""
    import socket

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

    def __init__(self, on_frame, ports: tuple[int, ...] = GAME_PORTS, open_socket=None, addresses=None):
        self.on_frame, self.ports = on_frame, ports
        self._open_socket, self._addresses = open_socket or self._windows_socket, addresses or local_addresses
        self._streams: dict[tuple[str, str], StreamReader] = {}
        self._lock = threading.Lock()
        self._sockets: list = []
        self._stop = threading.Event()
        self.running = False

    @staticmethod
    def _windows_socket(address: str):
        import socket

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
        if not payload or not (sport in self.ports or dport in self.ports):
            return
        with self._lock:
            reader = self._streams.setdefault((f"{src}:{sport}", f"{dst}:{dport}"), StreamReader())
            frames = reader.feed(seq, payload)
        for frame in frames:
            self.on_frame(frame, dport in self.ports)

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
