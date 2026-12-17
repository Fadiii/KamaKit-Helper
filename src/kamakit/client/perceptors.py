"""The character's perceptors, from the alliance window's list (message `alliance_perceptors`, sent each time the window opens).

Layout read from one recording of build 3.7.14.18 (2026-11-29: two perceptors, the window opened four times, one perceptor collected
before the last): body {3: [entry]}, one entry per perceptor of the whole guild, other players' included:

  entry {1: {2: {1: pods, 3: kamas value}}, 2: {1: y, 3: x} (signed), 8: owner's name, 10: owner's character id, 11: map id, 12: perceptor uuid}

Checked against what the player saw (7 pods / 2,352 kamas and 667 pods / 187,603 kamas, at -8,-7 and -8,-6). Fields 3, 4, 5, 9, 13..16 are
not read (the perceptor's name parts, level, guild, loot items: purpose unknown). Build 3.8.2.5 moved the list and renumbered the entry (protocol/build_3_8_2_5.py
`PERCEPTOR`): the table turns it back into this layout. A collected perceptor is simply missing from the next list. A coordinate of 0 is absent from the entry (protobuf leaves out zeros).
"""

from kamakit.client.state import all_of, get, signed


def read_perceptors(body, character_id: int | None) -> list[dict]:
    """[{id, map, x, y, pods, kamas}] of the perceptors owned by `character_id`, in the order the game lists them. Nothing without a character."""
    if character_id is None:
        return []
    out = []
    for entry in all_of(body, 3):
        # A field equal to 0 is not sent (protobuf's default): a perceptor on x = 0 or y = 0 has no such coordinate, and both missing is [0,0].
        # Skipping those was the bug (a third perceptor missing from Perceptor Watch, 2026-12-03, a guess until a recording shows one: ASSUMPTION).
        values = (get(entry, 10), get(entry, 11), signed(get(entry, 2, 3) or 0), signed(get(entry, 2, 1) or 0), get(entry, 1, 2, 1), get(entry, 1, 2, 3))
        owner, map_id, x, y, pods, kamas = values
        if owner != character_id or not isinstance(map_id, int) or not isinstance(x, int) or not isinstance(y, int):
            continue
        out.append({"id": get(entry, 12), "map": map_id, "x": x, "y": y,
                    "pods": pods if isinstance(pods, int) else 0, "kamas": kamas if isinstance(kamas, int) else 0})
    return out
