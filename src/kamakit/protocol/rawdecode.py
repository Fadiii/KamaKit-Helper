"""Schema-less protobuf decoding (like `protoc --decode_raw`), for reading captures
before we have the client's message definitions."""

import struct

from kamakit.protocol.framing import read_varint

VARINT, I64, LEN, I32 = 0, 1, 2, 5


def decode(buf: bytes, depth: int = 0) -> list[tuple[int, object]] | None:
    """[(field_number, value)], or None if buf isn't a well-formed message.
    LEN fields become a nested list if they parse as a message, else str or bytes."""
    fields = []
    pos = 0
    try:
        while pos < len(buf):
            tag = read_varint(buf, pos)
            if tag is None:
                return None
            key, pos = tag
            number, wire = key >> 3, key & 7
            if number == 0:
                return None
            if wire == VARINT:
                parsed = read_varint(buf, pos)
                if parsed is None:
                    return None
                value, pos = parsed
            elif wire == I64:
                value, pos = struct.unpack_from("<q", buf, pos)[0], pos + 8
            elif wire == I32:
                value, pos = struct.unpack_from("<i", buf, pos)[0], pos + 4
            elif wire == LEN:
                parsed = read_varint(buf, pos)
                if parsed is None or parsed[1] + parsed[0] > len(buf):
                    return None
                length, pos = parsed
                chunk = bytes(buf[pos:pos + length])
                pos += length
                value = _len_value(chunk, depth)
            else:
                return None
            fields.append((number, value))
    except (struct.error, ValueError):
        return None
    return fields if pos == len(buf) else None


def _len_value(chunk: bytes, depth: int) -> object:
    if chunk and depth < 12:
        nested = decode(chunk, depth + 1)
        if nested is not None and not _looks_like_text(chunk):
            return nested
    if _looks_like_text(chunk):
        return chunk.decode()
    return chunk


def _looks_like_text(chunk: bytes) -> bool:
    try:
        text = chunk.decode()
    except UnicodeDecodeError:
        return False
    return bool(text) and all(c.isprintable() for c in text)


def render(fields: list[tuple[int, object]], indent: int = 0) -> str:
    pad = "  " * indent
    lines = []
    for number, value in fields:
        if isinstance(value, list):
            lines.append(f"{pad}{number} {{")
            lines.append(render(value, indent + 1))
            lines.append(f"{pad}}}")
        elif isinstance(value, bytes):
            lines.append(f"{pad}{number}: <{len(value)} bytes> {value[:24].hex()}{'…' if len(value) > 24 else ''}")
        else:
            lines.append(f"{pad}{number}: {value!r}")
    return "\n".join(lines)


def type_urls(fields: list[tuple[int, object]]) -> list[str]:
    """Every string in the tree that looks like a protobuf Any type URL."""
    found = []
    for _, value in fields:
        if isinstance(value, str) and value.startswith("type.ankama.com/"):
            found.append(value)
        elif isinstance(value, list):
            found += type_urls(value)
    return found
