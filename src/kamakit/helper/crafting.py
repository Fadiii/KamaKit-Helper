"""Read confirmed workbench output, without counting inventory notifications twice."""

import hashlib

from kamakit.protocol.messages import scan_fields


def craft_observation(msg, at):
    if msg.name != "craft_result":
        return None
    body = dict(scan_fields(msg.raw_body))
    if body.get(1) != 2:
        return None  # Only the server's successful result advances a plan.
    made = dict(scan_fields(body[2])) if isinstance(body.get(2), bytes) else {}
    entry = dict(scan_fields(made[4])) if isinstance(made.get(4), bytes) else {}
    item, quantity = entry.get(4), entry.get(3)
    if type(item) is not int or type(quantity) is not int or not 0 < item < 1 << 40 or not 0 < quantity < 1 << 40:
        return None
    return {"kind":"crafted", "id":hashlib.sha256(str(at).encode() + msg.raw_body).hexdigest(),
            "item":item, "quantity":quantity}
