"""Puts the next item's name on the clipboard the moment the game shows one finished, without waiting for the site.

The Crafting page sends the list it is working through (price checks, purchases, crafts, in order) and the Helper hands it back in
the guide. When the Helper then sees an event that finishes the item on top (a price check's lots, units arriving in the bag, a
craft's output) it takes it for done at once and copies the first one left: the site and the page catch up afterwards. A finished item the
page still lists after DONE_TTL is offered again, so a wrong guess is corrected by what the page then knows.

Optimistically (2026-12-03): for price checks and purchases it does not even wait for the game's answer (about 130 ms). Opening an item in
the marketplace finishes its price check, and a purchase request that brings the item's count to what the list needs finishes the purchase,
both at the request. If the purchase never reaches the bag (UNDO_S), the item goes back on top of the list and its name back on the
clipboard. Nothing is copied while the game is not in front (`permit`; a closed Quest Tracker does not count: 2026-12-03).

On paste (2026-12-13): when the player presses their paste key in the game (helper/hotkeys.py "paste", Alt+V unless changed) the name
on the clipboard is in use, so the next item's name is copied PASTE_S later, without waiting for the purchase or the site. The item
pasted stays on the list until it is really finished; a list the page sends meanwhile does not bring its name back.
"""

import threading
import time

from kamakit.quests import clipboard

DONE_TTL = 10.0   # seconds a locally finished item stays finished while the page's list has not caught up
UNDO_S = 3.0      # seconds a purchase request has to show in the bag before the item is taken for not bought (the answer takes 0.13 s)
PASTE_S = 0.15    # seconds after the paste key goes down before the next name is copied: the game must have read the clipboard first (a guess: a few frames)


class ClipQueue:
    def __init__(self, copy=clipboard.copy_item_name, log=print, clock=time.monotonic, schedule=None, permit=None):
        self.copy, self.log, self.clock = copy, log, clock
        self._schedule = schedule or self._timer
        self.permit = permit or (lambda: True)   # False while the Helper's overlay is hidden: then nothing is copied
        self.enabled = True
        self._open = None      # the item the player has open in the marketplace
        self._optimistic: dict[int, tuple[dict, int]] = {}   # item id -> (item, its place in the list): finished on a request, the bag not yet seen
        self._lock = threading.Lock()
        self._seq = None
        self._items: list[dict] = []
        self._current = None   # item id the page says is on the clipboard
        self._copied = None    # item id this Helper last copied
        self._refused = None   # item id whose copy was last refused (logged once, not at every try)
        self._done: dict[int, float] = {}
        self._held: dict[int, int] | None = None   # the bag as last seen, to see what a purchase brought
        self._ahead: tuple[int, int] | None = None   # (item pasted, item copied after it): the clipboard is one item ahead of the list
        self._pick = None      # the page's count of the player's clicks on an item: a new one is their choice of the current item

    def adopt(self, clip: dict | None) -> None:
        """A list from the guide. The same one (by its number) changes nothing. What the Helper finished a moment ago stays finished,
        and the item the page says is on the clipboard is copied when the Helper has not put it there."""
        with self._lock:
            if not clip or clip.get("seq") == self._seq:
                return
            now = self.clock()
            self._done = {i: t for i, t in self._done.items() if now - t < DONE_TTL}
            self._seq = clip["seq"]
            self._items = [{**i, "gained": 0, "pending": []} for i in clip.get("items") or [] if i["id"] not in self._done]
            self._current = clip.get("current") if self._index(clip.get("current")) is not None else None
            picked, self._pick = self._pick is not None and clip.get("pick") != self._pick, clip.get("pick")
            if picked:   # the player clicked an item on the page: it is the current one, whatever was pasted before
                self._ahead = None
                self._copied = None
                self._done.pop(self._current, None)
            elif self._ahead and self._index(self._ahead[1]) is not None:
                if self._current == self._ahead[1]:
                    self._ahead = None               # the page caught up with the paste key
                else:
                    self._current = self._ahead[1]   # the page is behind (it names the item pasted, or the one it would take next): the clipboard stays where the paste key put it
            elif self._ahead:
                self._ahead = None
            if self._current is not None:
                self._copy(self._items[self._index(self._current)])

    def pasted(self) -> None:
        """The player pressed the paste key in the game: the name this Helper copied is in use, the next item's is copied PASTE_S later."""
        with self._lock:
            index = self._index(self._copied) if self._copied is not None else None
            if not self.enabled or index is None or index + 1 >= len(self._items):
                return   # nothing of ours on the clipboard, or it was the last item
            pasted, following = self._copied, self._items[index + 1]["id"]
        self._schedule(PASTE_S, lambda: self._advance(pasted, following))

    def _advance(self, pasted: int, following: int) -> None:
        with self._lock:
            index = self._index(following)
            if self._copied != pasted or index is None:
                return   # another name was copied meanwhile (the purchase finished first), or the list changed
            self._ahead = (pasted, following)
            self._current = following
            self._copy(self._items[index])

    @staticmethod
    def _timer(delay, fn):
        timer = threading.Timer(delay, fn)
        timer.daemon = True
        timer.start()

    def act(self, action: dict) -> None:
        """What the player just asked the game to do in a marketplace (helper/__main__.py Pipeline), before the game answers."""
        kind = action.get("action")
        with self._lock:
            if kind == "market_open":
                self._open = action.get("item")
                for item in [i for i in self._items if i["kind"] == "check" and i["id"] == self._open]:
                    self._finish(item)   # looking at it is the check: its lots only confirm
            elif kind in ("market_close", "leave"):
                self._open = None
            elif kind == "market_buy":
                item = next((i for i in self._items if i["kind"] == "buy" and i["id"] == self._open), None)
                if item is None:
                    return
                item["pending"].append((action.get("quantity") or 0, self.clock()))
                if self._have(item) >= item["need"]:
                    self._finish(item, optimistic=True)

    @staticmethod
    def _have(item: dict) -> int:
        """Units in the bag plus those asked for and not seen arriving yet."""
        return item["gained"] + sum(q for q, _ in item["pending"])

    def _arrived(self, item: dict, units: int) -> None:
        item["gained"] += units
        left = units
        while item["pending"] and left > 0:   # the units that arrived are those asked for, oldest first
            q, at = item["pending"][0]
            if q <= left:
                left -= q
                item["pending"].pop(0)
            else:
                item["pending"][0] = (q - left, at)
                left = 0

    def _expire(self, item_id: int) -> None:
        """The purchase asked for never reached the bag: the item is back on top of the list, and its name on the clipboard."""
        with self._lock:
            entry = self._optimistic.get(item_id)
            if entry is None:
                return
            item, place = entry
            now = self.clock()
            item["pending"] = [(q, at) for q, at in item["pending"] if now - at < UNDO_S - 1e-9]
            if self._have(item) >= item["need"] or self._held is None:
                return   # a later request is still on its way, or the bag was never seen: nothing says it did not arrive
            del self._optimistic[item_id]
            self._done.pop(item_id, None)
            self._items.insert(min(place, len(self._items)), item)
            self._current = item_id
            self._copied = None
            self._copy(item)

    def observe(self, batch: dict) -> None:
        """What the Helper just saw, before it is sent: events of the character's own game."""
        events = batch.get("events") or []
        if not events:
            return
        with self._lock:
            finished = []
            for event in events:
                kind = event.get("kind")
                if kind == "lots":
                    finished += [i for i in self._items if i["kind"] == "check" and i["id"] == event.get("item")]
                elif kind == "crafted":
                    for i in self._items:
                        if i["kind"] == "craft" and i["id"] == event.get("item"):
                            i["gained"] += event.get("quantity") or 0
                            if i["gained"] >= i["need"]:
                                finished.append(i)
                elif kind == "wealth" and isinstance(event.get("inventory"), dict):
                    held = {int(k): v for k, v in event["inventory"].items()}
                    if self._held is not None:
                        for i in self._items + [x for x, _ in self._optimistic.values()]:
                            if i["kind"] == "buy":
                                self._arrived(i, max(0, held.get(i["id"], 0) - self._held.get(i["id"], 0)))
                                if i["id"] in self._optimistic and i["gained"] >= i["need"]:
                                    del self._optimistic[i["id"]]   # the bag confirmed it
                                elif i in self._items and self._have(i) >= i["need"]:
                                    finished.append(i)
                    self._held = held
            for item in finished:
                self._finish(item)

    def _index(self, item_id):
        return next((n for n, i in enumerate(self._items) if i["id"] == item_id), None)

    def _finish(self, item: dict, optimistic: bool = False) -> None:
        """Takes `item` for done. When it was the one on the clipboard (or none is), the first item of the list takes its place.
        `optimistic`: on a purchase request, not yet in the bag: undone when it does not arrive."""
        if item not in self._items:
            return
        self._done[item["id"]] = self.clock()
        if optimistic:
            self._optimistic[item["id"]] = (item, self._items.index(item))
            self._schedule(UNDO_S, lambda item_id=item["id"]: self._expire(item_id))
        place = self._items.index(item)
        self._items.remove(item)
        if self._current is not None and self._current != item["id"] and self._index(self._current) is not None:
            return   # the player is on another item: this one finishing changes nothing on the clipboard
        # The one after it, not the top: an item skipped earlier stays where it is and is not copied again after every purchase
        # (until 2026-12-13 the top was). At the end of the list, back to the top.
        following = self._items[place] if place < len(self._items) else self._items[0] if self._items else None
        self._current = following["id"] if following else None
        if following:
            self._copy(following)

    def _copy(self, item) -> None:
        if not self.enabled or item["id"] == self._copied:
            return
        if not self.permit():   # the game is not in front: the clipboard is not ours to touch, and what would have been copied is not copied later
            if self._refused != item["id"]:
                self._refused = item["id"]
                self.log(f"helper: not copied {item['name']}: the game is not in front")
            self._current = self._copied = None
            return
        self._refused = None
        if self.copy(item["name"]):
            self._copied = item["id"]
            self.log(f"helper: copied {item['name']}")
