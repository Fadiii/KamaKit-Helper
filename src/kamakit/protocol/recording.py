"""Read a recording of the game's traffic (JSON lines of TCP segments, as `kamakit capture record` writes them): its game frames in
time order. KamaKit Helper's `--replay FILE` uses it to run without the game. Reading only: nothing here touches a network."""

import json
import time
from collections import defaultdict
from dataclasses import dataclass
from pathlib import Path

from kamakit.protocol.framing import Deframer
from kamakit.protocol.rawdecode import decode

GAME_PORTS = (5555,)   # game socket, plaintext. Chat (6337) is TLS, so not recorded. Launcher can be set to 443.
MAX_GAME_FRAME = 1 << 20   # the largest game frame seen is ~80 KB


@dataclass
class Frame:
    ts: float
    stream: str          # "client:port -> server:port"
    outgoing: bool       # sent by the client
    payload: bytes


def _streams(path: Path) -> dict[tuple[str, str], list[dict]]:
    segments = defaultdict(list)
    for line in path.read_text(encoding="utf-8").splitlines():
        seg = json.loads(line)
        segments[(seg["src"], seg["dst"])].append(seg)
    return segments


class Chunks(list):
    """(timestamp, bytes) chunks of one TCP direction. `gaps` holds the indexes of chunks that follow missing bytes
    (packets the recorder dropped), so a parser knows to resynchronise there."""

    def __init__(self, items=()):
        super().__init__(items)
        self.gaps: set[int] = set()


def _reassemble(segs: list[dict]) -> Chunks:
    """In-order, de-duplicated chunks of one TCP direction."""
    chunks = Chunks()
    base = min(segs, key=lambda s: s["ts"])["seq"]
    segs.sort(key=lambda s: ((s["seq"] - base) & 0xFFFFFFFF, s["ts"]))
    next_seq = None
    for seg in segs:
        data = bytes.fromhex(seg["data"])
        if len(data) <= 6 and not any(data):
            continue   # Ethernet padding on an empty ACK, from recordings made before the IP-length fix
        if next_seq is not None:
            skip = (next_seq - seg["seq"]) & 0xFFFFFFFF
            if skip >= len(data) and skip < 1 << 31:
                continue   # retransmission
            if skip < 1 << 31:
                data = data[skip:]
            elif data:
                chunks.gaps.add(len(chunks))   # this segment starts after a hole
        next_seq = (seg["seq"] + len(bytes.fromhex(seg["data"]))) & 0xFFFFFFFF
        if data:
            chunks.append((seg["ts"], data))
    return chunks


def frames(path: Path, ports: tuple[int, ...] = GAME_PORTS) -> tuple[list[Frame], list[str]]:
    """All game frames in a recording in time order, plus framing errors per stream."""
    out, errors = [], []
    for (src, dst), segs in _streams(path).items():
        outgoing = int(dst.rsplit(":", 1)[1]) in ports
        if not outgoing and int(src.rsplit(":", 1)[1]) not in ports:
            continue
        _deframe(_reassemble(segs), f"{src} -> {dst}", outgoing, out, errors)
    out.sort(key=lambda fr: fr.ts)
    return out, errors


def _valid_envelope(payload: bytes) -> bool:
    fields = decode(payload)
    return bool(fields) and fields[0][0] in (1, 3, 4) and isinstance(fields[0][1], list)


def _deframe(chunks, stream: str, outgoing: bool, out: list, errors: list, resync: bool = False) -> None:
    """Frames of one direction. With resync (SOCKS recordings), a gap from dropped packets is skipped over."""
    deframer = Deframer(validate=_valid_envelope if resync else None)
    if resync:
        deframer.MAX_FRAME = MAX_GAME_FRAME
    try:
        gaps = getattr(chunks, "gaps", set())
        for i, (ts, data) in enumerate(chunks):
            if resync and i in gaps:
                deframer.mark_gap()
            for payload in deframer.feed(data):
                out.append(Frame(ts, stream, outgoing, payload))
    except ValueError as e:
        errors.append(f"{stream}: {e}; next bytes {bytes(deframer.buf[:32]).hex()}")
        return
    if deframer.skipped:
        errors.append(f"{stream}: lost sync, skipped {deframer.skipped} bytes (gap in the recording)")


def wait_for_interrupt(sniffer, sleep=time.sleep) -> None:
    """Wait in the main thread until Ctrl+C (or the sniffer dies), then stop it. scapy's own sniff() swallows Ctrl+C
    and returns, so a loop around it never ends; the main thread has to do the waiting."""
    try:
        while getattr(sniffer, "running", True):
            sleep(0.3)
    except KeyboardInterrupt:
        pass
    print("\nstopping ...")
    try:
        sniffer.stop()
    except Exception:   # scapy raises if it already stopped
        pass
