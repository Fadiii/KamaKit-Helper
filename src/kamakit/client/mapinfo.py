"""Two readers of what the game says about the map, sent to the site by the Helper: the territory bonuses (shared XP/loot bonuses
per sub-area) and the interactive elements (which skill each element has: the Map page's resource nodes)."""

from kamakit.client.state import all_of, get

MAX_ELEMENTS = 400   # in one event


def read_zone_bonuses(msg, at):
    """3.7.12.12 lxb: repeated 1 {2: signed bonus %, 3: sub-area id}."""
    bonuses = {}
    for n, entry in msg.body:
        if n != 1 or not isinstance(entry, list):
            continue
        aid, bonus = get(entry, 3), get(entry, 2) or 0
        if isinstance(bonus, int) and bonus >= 1 << 31:
            bonus = (bonus & ((1 << 32) - 1)) - (1 << 32)
        if type(aid) is int and type(bonus) is int and 0 <= aid < 1 << 31 and -100 <= bonus <= 1000:
            bonuses[str(aid)] = bonus
    return {"at": at, "bonuses": bonuses}


def read_elements(msg) -> list[list]:
    """[[uid, [skill ids]], ...] of an interactive-elements message (map_complementary); an element without a skill is left out."""
    out = []
    for entry in all_of(msg.body, 7):
        uid = get(entry, 6)
        skills = [s for s in (get(e, 3) for e in all_of(entry, 5)) if type(s) is int and 0 < s < 1 << 31]
        if type(uid) is int and 0 < uid < 1 << 40 and skills:
            out.append([uid, sorted(set(skills))])
    return out
