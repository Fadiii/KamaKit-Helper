"""Which arrows to draw: only for what the watched step needs, and only on the map where it can be seen.

`current` is the dashboard's step to do now (quests/tracking.guide): `{text, map_id, npc_id}`. Arrows:

  npc   the NPC of the step, when the character is on the step's map and the NPC is on it (its cell comes from the server's actor list)
  door  when the step is on another map: the first transition of the route there (the Inn's door, a trigger cell, a map edge; an edge
        arrow points the way the map is left: right for the map on the right), when
        the character is on the map it starts from and the route is short. Not shown from far away: `/travel` is for that.

Nothing is shown for a step without a place, on any other map, or while a route is not known.
"""

from collections.abc import Callable, Iterable
from dataclasses import dataclass

from kamakit.client.state import ACTOR_NPC
from kamakit.pathing.geometry import CELL_COUNT

MAX_HOPS = 3   # a door arrow only for a route this short
EDGE_HEADING = {0: "right", 2: "down", 4: "left", 6: "up"}   # the transition's direction (pathing.graph.SIDES)


@dataclass(frozen=True)
class Seen:
    """One actor on the character's map, as the server listed it."""
    id: int
    kind: int | None
    cell: int | None
    npc: int | None = None
    name: str | None = None
    monster_id: int | None = None


@dataclass(frozen=True)
class Arrow:
    kind: str    # "npc" | "door" (a door, trigger or other interaction) | "edge" (a map transition)
    cell: int
    label: str
    heading: str = "down"   # which way it points: a map edge points the way the character leaves


def _valid(cell) -> bool:
    return isinstance(cell, int) and 0 <= cell < CELL_COUNT


def arrows(current: dict | None, map_id: int | None, actors: Iterable[Seen],
           plan: Callable[[int, int], list | None] | None = None) -> list[Arrow]:
    """`plan(src, dst)`: the transitions from one map to another (pathing.graph.WorldGraph.plan), or None if it cannot say."""
    if not current or not map_id or not current.get("map_id"):
        return []
    target_map = current["map_id"]
    if target_map == map_id:
        npc = current.get("npc_id")
        if not npc:
            return []
        return [Arrow("npc", a.cell, a.name or current["text"]) for a in actors if a.kind == ACTOR_NPC and a.npc == npc and _valid(a.cell)][:1]
    if plan is None:
        return []
    route = plan(map_id, target_map)
    if not route or len(route) > MAX_HOPS or route[0].src_map != map_id or not _valid(route[0].cell):
        return []
    first = route[0]
    edge = first.kind == "edge"
    heading = EDGE_HEADING.get(first.direction, "down") if edge else "down"
    return [Arrow("edge" if edge else "door", first.cell, {"interactive": "Use", "trigger": "Step here", "edge": "Exit"}.get(first.kind, "Go"), heading)]
