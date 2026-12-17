"""The resource nodes of the map the character is on, and whether each can be harvested now (the Helper's resource highlight).

Read from the game's messages, in the layout the readers know (protocol/build_3_8_2_5.py `map_complementary`):

| Message | What it says |
|---|---|
| `map_complementary` 7 (one per element) | uid (6), the skills it can be used with now (5 {3: skill}), the ones it cannot (8 {3: skill}: a harvested node), the harvest bonus in % (10; absent = 0) |
| `map_complementary` 9 (one per node) | uid (4), cell (2), state (1: absent = 0, ready; 1 = harvested), on this map (5: 1). The list also has the nodes of the neighbouring maps whose picture reaches into this one (5 absent): those are left out |
| `interactive_used` {1: uid, 5: skill} | someone (anyone on the map) uses an element: with a harvesting skill, that node is taken |
| `current_map` | another map: nothing is known until its `map_complementary` |

A node is shown only when it is ready: state 0 and the skill among the usable ones. Once anyone harvests it, it is taken until the map is
entered again. ASSUMPTION: a node grows back without the Helper seeing it (the game says so with a message not yet identified: a
recording of a node growing back will name it), so a node harvested while you stay on the map is not shown again until you come back.
ASSUMPTION: field 10 is the bonus the game shows on a node (the longer a node is left, the more it gives): it is 0 to 28 on ready nodes in
the recordings and 0 on many just grown back; not yet compared with the game's own figure.
"""

from dataclasses import dataclass

from kamakit.client.state import all_of, get

READY = 0


@dataclass(frozen=True)
class Node:
    uid: int
    cell: int
    skill: int        # the skill that harvests it (the first, when an element has several)
    ready: bool
    bonus: int = 0    # % more items a harvest gives (field 10)


class Nodes:
    def __init__(self):
        self.map_id: int | None = None
        self.nodes: dict[int, Node] = {}

    def feed(self, msg, map_id: int | None) -> None:
        name = msg.name
        if name == "current_map":
            self.nodes, self.map_id = {}, get(msg.body, 1)
        elif name == "map_complementary":
            self.map_id, self.nodes = map_id, read_nodes(msg.body)
        elif name == "interactive_used":
            node = self.nodes.get(get(msg.body, 1))
            if node is not None and get(msg.body, 5) == node.skill and node.ready:
                self.nodes[node.uid] = Node(node.uid, node.cell, node.skill, False, node.bonus)

    def ready(self) -> list[Node]:
        return [n for n in self.nodes.values() if n.ready]


def read_nodes(body) -> dict[int, Node]:
    """{uid: Node} of a map's elements that have a state and a cell (resource nodes; doors and Zaaps have neither)."""
    states = {}
    for entry in all_of(body, 9):
        uid, cell = get(entry, 4), get(entry, 2)
        if type(uid) is int and type(cell) is int and 0 <= cell < 1300 and get(entry, 5) == 1:
            states[uid] = (cell, get(entry, 1) or READY)
    out = {}
    for entry in all_of(body, 7):
        uid = get(entry, 6)
        if uid not in states:
            continue
        usable = [s for s in (get(e, 3) for e in all_of(entry, 5)) if type(s) is int]
        unusable = [s for s in (get(e, 3) for e in all_of(entry, 8)) if type(s) is int]
        skills = usable or unusable
        if skills:
            cell, state = states[uid]
            bonus = get(entry, 10)
            out[uid] = Node(uid, cell, skills[0], bool(usable) and state == READY, bonus if type(bonus) is int and 0 <= bonus <= 1000 else 0)
    return out
