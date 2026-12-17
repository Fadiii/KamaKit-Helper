"""The game's own world graph: how every map connects to the others, transports included.

The client ships it as the `world-graph` asset (Dofus_Data/StreamingAssets/aa/StandaloneWindows64/worldassets_assets_all.bundle):
vertices (map, zone) and edges whose transitions say how to cross. Read from the 3.7.12.12 files and checked against a recording
of the official client travelling from Astrub to [10, 22] (every map change of it is in the graph with the same cells and uids).

Transition types (counts in the 3.7.12.12 graph):
  1  (20505) leave through a map edge: walk to `cell`, send the map change. direction 0 right, 2 bottom, 4 left, 6 top
  2  (3554)  the same, for maps whose neighbour ids are not listed in the map data (also answered with the map change)
  8  (1764)  a trigger cell: walking onto `cell` makes the SERVER change the map (nothing to send afterwards)
  32 (5506)  an interactive element (boat, submarine, sewer entrance ...): walk next to `cell`, then use it; `uid` is the skill
             instance the server lists for the element in the map-info message, `skill_id` its kind
Some edges carry a `criterion` (quest flags, items owned, ...): the client evaluates it; here those edges are left out.
"""

import heapq
import json
import zlib
from dataclasses import dataclass
from pathlib import Path

SCROLL, SCROLL_OTHER, TRIGGER, INTERACTIVE = 1, 2, 8, 32
SIDES = {0: "right", 2: "bottom", 4: "left", 6: "top"}
# Every transition counts as one step. Checked on the recording: with this the plan has as many map changes as the official
# client's own route from Astrub to [10, 22] (37) and uses the same five transports; it differs by one equal-cost parallel map.
COST = {SCROLL: 1, SCROLL_OTHER: 1, TRIGGER: 1, INTERACTIVE: 1}


@dataclass(frozen=True)
class Transition:
    src_map: int
    dst_map: int
    type: int
    direction: int
    skill_id: int
    cell: int
    uid: int
    criterion: str = ""

    @property
    def kind(self) -> str:
        return {SCROLL: "edge", SCROLL_OTHER: "edge", TRIGGER: "trigger", INTERACTIVE: "interactive"}.get(self.type, "?")

    @property
    def key(self) -> tuple[int, int, int]:
        return self.src_map, self.dst_map, self.cell

    def describe(self) -> str:
        if self.type == INTERACTIVE:
            return f"use the element at cell {self.cell} (skill {self.skill_id}, uid {self.uid})"
        if self.type == TRIGGER:
            return f"step on trigger cell {self.cell}"
        return f"leave {SIDES.get(self.direction, '?')} through cell {self.cell}"


class WorldGraph:
    def __init__(self, store):   # a gamedata.store.WorldStore or a PackedTransitions: anything with transitions_from(map)
        self.store = store

    def plan(self, src_map: int, dst_map: int, blocked: frozenset | set = frozenset()) -> list[Transition] | None:
        """Cheapest chain of transitions from src_map to dst_map (Dijkstra over maps). Edges with a criterion and the ones in
        `blocked` (by Transition.key) are not used. [] if already there, None if there is no way."""
        if src_map == dst_map:
            return []
        best = {src_map: 0}
        came: dict[int, Transition] = {}
        heap = [(0, src_map)]
        while heap:
            cost, here = heapq.heappop(heap)
            if cost > best.get(here, 1 << 60):
                continue
            if here == dst_map:
                chain = []
                while here in came:
                    chain.append(came[here])
                    here = came[here].src_map
                return chain[::-1]
            for tr in self.store.transitions_from(here):
                if tr.criterion or tr.key in blocked or tr.type not in COST:
                    continue
                total = cost + COST[tr.type]
                if total < best.get(tr.dst_map, 1 << 60):
                    best[tr.dst_map] = total
                    came[tr.dst_map] = tr
                    heapq.heappush(heap, (total, tr.dst_map))
        return None


def graph_rows(typetree: dict) -> list[tuple]:
    """Flatten the `world-graph` asset into table rows:
    (src_map, src_zone, dst_map, dst_zone, type, direction, skill_id, cell, uid, criterion)."""
    rows = []
    for outgoing in typetree["m_outgoingEdges"]["m_values"]:
        for edge in outgoing["m_edgeList"]:
            for tr in edge["m_transitions"]:
                rows.append((edge["m_from"]["m_mapId"], edge["m_from"]["m_zoneId"], tr["m_transitionMapId"],
                             edge["m_to"]["m_zoneId"], tr["m_type"], tr["m_direction"], tr["m_skillId"], tr["m_cellId"],
                             tr["m_id"], tr["m_criterion"]))
    return rows


PACKED = Path(__file__).parent / "packed" / "graph.json.z"


class PackedTransitions:
    """The game's transitions without the 100 MB game database: just the rows the on-screen guide needs to point at a map's exits,
    compressed (about a quarter of a MB). Built from the extracted game data by `export`, read by the packaged Helper, which has no
    database module. Same `transitions_from` as WorldStore, so WorldGraph takes either."""

    def __init__(self, rows: list):
        self._by_map: dict[int, list] = {}
        for r in rows:
            self._by_map.setdefault(r[0], []).append(Transition(*r[:7], r[7] or ""))

    @classmethod
    def load(cls, path: Path = PACKED) -> "PackedTransitions":
        return cls(json.loads(zlib.decompress(Path(path).read_bytes())))

    @staticmethod
    def export(store, path: Path) -> int:
        rows = [list(r) for r in store.db.execute("SELECT src_map, dst_map, type, direction, skill_id, cell, uid, criterion FROM graph_edges")]
        Path(path).parent.mkdir(parents=True, exist_ok=True)
        Path(path).write_bytes(zlib.compress(json.dumps(rows, separators=(",", ":")).encode(), 9))
        return len(rows)

    def transitions_from(self, map_id: int) -> list:
        return self._by_map.get(map_id, [])
