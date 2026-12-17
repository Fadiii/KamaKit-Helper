"""Stream framing for the game socket.

Community captures (SniffSniffSquared) report varint length-prefixed protobuf
frames on TCP 5555. The exact layout is still to be confirmed on our captures,
so the deframer is tolerant: it never raises on bad input, it reports it.
"""


def read_varint(buf: bytes | memoryview, pos: int) -> tuple[int, int] | None:
    """(value, new_pos), or None if the buffer ends mid-varint."""
    value = shift = 0
    while pos < len(buf):
        b = buf[pos]
        pos += 1
        value |= (b & 0x7F) << shift
        if not b & 0x80:
            return value, pos
        shift += 7
        if shift > 63:
            raise ValueError("varint too long")
    return None


def write_varint(value: int) -> bytes:
    out = bytearray()
    while True:
        b = value & 0x7F
        value >>= 7
        if value:
            out.append(b | 0x80)
        else:
            out.append(b)
            return bytes(out)


def frame(payload: bytes) -> bytes:
    return write_varint(len(payload)) + payload


class Deframer:
    """Feed stream bytes in, get complete frame payloads out.

    Without `validate`, a nonsensical length raises ValueError. With it (a function payload -> bool) we expect gaps in
    the stream (dropped packets in a recording): when a frame fails the check or a length is absurd, we skip ahead to the
    first position where two frames in a row validate (or one frame that ends exactly at the end of the data), because
    a single plausible-looking length byte can wait forever for bytes that never come. `skipped` counts bytes dropped."""

    MAX_FRAME = 8 << 20

    def __init__(self, validate=None):
        self.buf = bytearray()
        self.validate = validate
        self.skipped = 0
        self._lost = False

    def feed(self, data: bytes) -> list[bytes]:
        self.buf += data
        frames = []
        while True:
            if self._lost and not self._resync():
                break
            try:
                header = read_varint(self.buf, 0)
            except ValueError:
                if self.validate is None:
                    raise
                self._lost = True
                continue
            if header is None:
                break
            length, start = header
            if length > self.MAX_FRAME:
                if self.validate is None:
                    raise ValueError(f"frame length {length} too large; framing assumption is wrong")
                self._lost = True
                continue
            if len(self.buf) - start < length:
                break
            payload = bytes(self.buf[start:start + length])
            if self.validate is not None and not self.validate(payload):
                self._lost = True
                continue
            frames.append(payload)
            del self.buf[:start + length]
        return frames

    def mark_gap(self) -> None:
        """Bytes are missing before the next feed: whatever partial frame we hold can never complete."""
        self.skipped += len(self.buf)
        self.buf.clear()
        self._lost = True

    def _resync(self) -> bool:
        """Drop bytes up to the next position where frames line up. False if there is none in the data so far."""
        buf, n = self.buf, len(self.buf)
        for i in range(n):
            pos, ok = i, 0
            while ok < 2:
                try:
                    header = read_varint(buf, pos)
                except ValueError:
                    break
                if header is None:
                    break
                length, body = header
                if not 0 < length <= self.MAX_FRAME or body + length > n:
                    break
                if not self.validate(bytes(buf[body:body + length])):
                    break
                ok, pos = ok + 1, body + length
            if ok >= 2 or (ok == 1 and pos == n):
                self.skipped += i
                del buf[:i]
                self._lost = False
                return True
        self.skipped += max(0, n - 1)   # nothing lines up yet: keep only the last byte for the next feed
        del buf[:max(0, n - 1)]
        return False
