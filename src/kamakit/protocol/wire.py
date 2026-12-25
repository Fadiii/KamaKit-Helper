"""Minimal protobuf encoder for hand-built messages (no generated code: schemas rotate per build)."""

from dataclasses import dataclass

from kamakit.protocol.framing import write_varint

VARINT, LEN = 0, 2


@dataclass(frozen=True)
class Packed:
    """A packed repeated varint field."""
    values: tuple[int, ...]


Field = tuple[int, "int | str | bytes | Packed | list[Field] | None"]


def encode(fields: list[Field]) -> bytes:
    """Encode [(field_number, value)]. None values are skipped; ints are int64 (negatives as two's complement)."""
    out = bytearray()
    for number, value in fields:
        if value is None:
            continue
        if isinstance(value, bool) or isinstance(value, int):
            out += write_varint((number << 3) | VARINT) + write_varint(int(value) & 0xFFFFFFFFFFFFFFFF)
            continue
        if isinstance(value, str):
            body = value.encode()
        elif isinstance(value, bytes):
            body = value
        elif isinstance(value, Packed):
            body = b"".join(write_varint(v & 0xFFFFFFFFFFFFFFFF) for v in value.values)
        elif isinstance(value, list):
            body = encode(value)
        else:
            raise TypeError(f"field {number}: unsupported {type(value).__name__}")
        out += write_varint((number << 3) | LEN) + write_varint(len(body)) + body
    return bytes(out)
