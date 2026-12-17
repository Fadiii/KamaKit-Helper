"""Items in the panel's quest steps: which words name an item, how a line wraps around them, and the data for the tooltip.

The panel draws the words of an item in light blue; hovering one shows a card (picture, the profession and level that craft it, the recipe,
and a tick on what the character owns). The data comes from the dashboard: `/api/items/info` (game data), `/icon/<id>.webp` (pictures) and
`/api/quests/owned` (what the character holds, from the Tracker); `ItemCards` fetches it in the background so the panel never waits.
"""

import io
import json
import threading
import time
import urllib.request

from kamakit.helper import i18n
from kamakit.helper.i18n import t
from kamakit.helper.sender import HEADER

OWNED_FOR_S = 15.0   # how long a read of what the character owns is reused


def segments(text: str, items: list[dict] | None) -> list[tuple[str, int | None]]:
    """`text` cut into (piece, item id or None): a piece is an item's name as written in the text. Items come as [{id, name}]."""
    found = sorted(((text.find(i["name"]), i) for i in items or [] if i.get("name")), key=lambda f: f[0])
    out, pos = [], 0
    for at, item in found:
        if at < pos:   # inside the previous item's name, or not in the text
            continue
        if at > pos:
            out.append((text[pos:at], None))
        out.append((item["name"], item["id"]))
        pos = at + len(item["name"])
    if pos < len(text):
        out.append((text[pos:], None))
    return out or [(text, None)]


def wrap(pieces: list[tuple[str, int | None]], measure, width: float) -> list[list[tuple[str, int | None]]]:
    """Lines of (word, item id) no wider than `width` (`measure(text)` gives pixels); a word keeps its trailing space. A very long word has a line of its own."""
    words = []
    for piece, item in pieces:
        parts = piece.split(" ")
        for i, part in enumerate(parts):
            word = part + (" " if i < len(parts) - 1 else "")
            if word:
                words.append((word, item))
    lines: list[list[tuple[str, int | None]]] = [[]]
    used = 0.0
    for word, item in words:
        if lines[-1] and used + measure(word.rstrip()) > width:
            lines.append([])
            used = 0.0
        lines[-1].append((word, item))
        used += measure(word)
    return lines


def card_lines(info: dict, owned: dict | None) -> dict:
    """What the card shows, apart from the pictures: {name, sub, have, job, level, recipe: [{id, name, qty, have, ok}]}. `owned` is {item id: count}, or None when unknown."""
    craft = info.get("craft") or {}
    own = (lambda i: owned.get(i, 0)) if owned is not None else (lambda i: None)
    return {"name": info["name"], "sub": " · ".join(x for x in (info.get("type"), t("level {level}", level=info["level"]) if info.get("level") else None) if x),
            "have": own(info["id"]), "job": craft.get("job") or (t("Craft") if craft else None), "level": craft.get("level"),
            "drops": info.get("drops", []), "prospecting": info.get("prospecting") if info.get("prospecting") is not None else 100,
            "recipe": [{"id": g["id"], "name": g["name"], "qty": g["qty"], "have": own(g["id"]),
                        "ok": owned is not None and owned.get(g["id"], 0) >= g["qty"]} for g in craft.get("ingredients", [])]}


def chance_text(chance: float) -> str:
    """A drop chance (0.0123) as the card shows it: "1.23%", "<0.01%" (the site's pages write it the same way: quests/drops.py)."""
    percent = chance * 100
    return f"{percent:.2f}".rstrip("0").rstrip(".") + "%" if percent >= 0.01 or percent == 0 else "<0.01%"


class ItemCards:
    """Fetches and keeps what the tooltips need. `card(id, character)` returns what is ready (None while loading) and starts what is missing."""

    def __init__(self, base: str, log=print, token: str | None = None):
        self.base, self.log, self.token = base.rstrip("/"), log, token
        self.info: dict[tuple, dict | None] = {}
        self.info_at: dict[tuple, float] = {}
        self.pictures: dict[int, bytes | None] = {}
        self.monster_pictures: dict[int, bytes | None] = {}
        self.monsters: dict[tuple, dict | None] = {}
        self.monsters_at: dict[tuple, float] = {}
        self.owned: tuple[int, float, dict | None] | None = None   # (character, when, {item id: count})
        self._busy: set = set()
        self._lang = i18n.current()   # the site's answers are in this language: another one reads them again

    def _same_language(self) -> None:
        if self._lang != i18n.current():
            self._lang = i18n.current()
            self.info.clear(), self.info_at.clear(), self.monsters.clear(), self.monsters_at.clear()

    def _get(self, path: str):
        request = urllib.request.Request(self.base + path, headers={HEADER: "1", **i18n.headers(), **({"Authorization": f"Bearer {self.token}"} if self.token else {})})
        with urllib.request.urlopen(request, timeout=3) as response:
            return response.read()

    def _once(self, key, work) -> None:
        if key in self._busy:
            return
        self._busy.add(key)

        def run():
            try:
                work()
            except Exception as e:   # noqa: BLE001 - a missing picture or a dashboard that is busy must not stop the panel
                self.log(f"helper: item data {key}: {type(e).__name__}: {e}")
            finally:
                self._busy.discard(key)
        threading.Thread(target=run, daemon=True).start()

    def card(self, item_id: int, character: int | None) -> dict | None:
        self._same_language()
        key = (item_id, character)
        if key not in self.info or time.monotonic() - self.info_at.get(key, 0) > OWNED_FOR_S:
            self._once(("info", key), lambda: self._load_info(item_id, character))
        info = self.info.get(key)
        if info is None:
            return None
        for i in [item_id, *[g["id"] for g in (info.get("craft") or {}).get("ingredients", [])]]:
            if i not in self.pictures:
                self._once(("pic", i), lambda i=i: self._load_picture(i))
        for drop in info.get("drops", []):
            icon = drop["icon"]
            if icon not in self.monster_pictures:
                self._once(("monster", icon), lambda icon=icon: self._load_monster(icon))
        if character is not None and (not self.owned or self.owned[0] != character or time.monotonic() - self.owned[1] > OWNED_FOR_S):
            self._once(("owned", character), lambda: self._load_owned(character))
        owned = self.owned[2] if self.owned and self.owned[0] == character else None
        return {"info": info, "lines": card_lines(info, owned)}

    def _load_info(self, item_id: int, character: int | None = None) -> None:
        query = f"&character={character}" if character is not None else ""
        data = json.loads(self._get(f"/api/items/info?ids={item_id}{query}"))
        self.info[item_id, character] = data["items"].get(str(item_id)) or {"id": item_id, "name": t("Item {id}", id=item_id)}
        self.info_at[item_id, character] = time.monotonic()

    def monster_card(self, monster: int, character: int | None, area: int | None = None, server: int | None = None) -> dict | None:
        self._same_language()
        key = (monster, character, area, server)
        if key not in self.monsters or time.monotonic() - self.monsters_at.get(key, 0) > OWNED_FOR_S:
            self._once(("monster-info", key), lambda: self._load_monster_info(monster, character, area, server))
        info = self.monsters.get(key)
        if not info:
            return None
        icon = info["icon"]
        if icon not in self.monster_pictures:
            self._once(("monster", icon), lambda: self._load_monster(icon))
        for drop in info["drops"]:
            if drop["id"] not in self.pictures:
                self._once(("pic", drop["id"]), lambda iid=drop["id"]: self._load_picture(iid))
        return info

    def _load_monster_info(self, monster, character, area, server=None):
        query = f"&character={character}" if character is not None else ""
        query += f"&area={area}" if area is not None else ""
        query += f"&server={server}" if server is not None else ""
        info = json.loads(self._get(f"/api/monsters/info?id={monster}{query}")).get("monster")
        self.monsters[monster, character, area, server] = info
        self.monsters_at[monster, character, area, server] = time.monotonic()

    def _load_monster(self, icon: int) -> None:
        try:
            self.monster_pictures[icon] = self._get(f"/icon/monsters/{icon}.webp")
        except OSError:
            self.monster_pictures[icon] = None

    def _load_picture(self, item_id: int) -> None:
        try:
            self.pictures[item_id] = self._get(f"/icon/{item_id}.webp")
        except OSError:   # not extracted: the card is drawn without it
            self.pictures[item_id] = None

    def _load_owned(self, character: int) -> None:
        owned = json.loads(self._get(f"/api/quests/owned?character={character}")).get("owned")
        counts = None
        if owned:
            counts = {}
            for place in ("inventory", "haven", "bank"):
                for k, v in (owned.get(place) or {}).items():
                    counts[int(k)] = counts.get(int(k), 0) + v
        self.owned = (character, time.monotonic(), counts)

    def owned_counts(self, character: int | None) -> dict | None:
        """{item id: how many the character holds (inventory, Haven bag, bank)}, or None while unknown; starts a background read when stale."""
        if character is None:
            return None
        if not self.owned or self.owned[0] != character or time.monotonic() - self.owned[1] > OWNED_FOR_S:
            self._once(("owned", character), lambda: self._load_owned(character))
        return self.owned[2] if self.owned and self.owned[0] == character else None

    def want_picture(self, item_id: int) -> bool:
        """Start loading an item's picture in the background; True once it is loaded (it may be None: not extracted)."""
        if item_id not in self.pictures:
            self._once(("pic", item_id), lambda: self._load_picture(item_id))
        return item_id in self.pictures

    def picture(self, item_id: int, size: int, monster: bool = False):
        """A PIL image of the item at `size` pixels, or None."""
        data = (self.monster_pictures if monster else self.pictures).get(item_id)
        if not data:
            return None
        from PIL import Image, ImageOps

        image = Image.open(io.BytesIO(data)).convert("RGBA")
        if monster:   # the client's portraits sit on a wide transparent canvas: keep only the drawing
            bounds = image.getchannel("A").getbbox()
            image = image.crop(bounds) if bounds else image
            return ImageOps.pad(image, (size, size), method=Image.Resampling.LANCZOS, color=(0, 0, 0, 0))
        scale = size / max(image.size)
        return image.resize((max(1, round(image.width * scale)), max(1, round(image.height * scale))), Image.Resampling.LANCZOS)
