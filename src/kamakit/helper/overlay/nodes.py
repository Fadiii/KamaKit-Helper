"""The resource highlight: a glow and a value on each ready resource node of the map (helper/gathering.py,
nodeglow.py), hidden where a game window covers it (occlusion.py).

A part of the overlay window (window.py `OverlayWindow`): the methods use its state."""

from kamakit.helper import gathering as gathering_mod
from kamakit.helper import nodeglow
from kamakit.helper import occlusion
from kamakit.helper.overlay import mapping
from kamakit.helper.overlay.style import FONT_FILE


class NodesMixin:
    def _check_cover(self) -> None:
        """Hide the glow and value of the nodes something covers on the game's screen (a menu, wherever and however it was opened), show
        them again when uncovered (helper/occlusion.py). A few small screen reads four times a second, only while nodes are drawn."""
        if not self.grabber or not self._spots or self.hidden:
            if self.covered:
                self.covered = set()
            return
        if not self.cover.due():
            return
        try:
            covered = self.cover.update(self._spots, self.grabber.grab)
        except Exception as e:   # noqa: BLE001 - then nothing is hidden
            self._once("cover", e)
            covered = set()
        if covered != self.covered:
            self.covered = covered   # _draw_nodes draws again: its key holds them

    def _read_nodes(self) -> None:
        """The resource highlight's rings: the ready nodes of the map, valued at the character's profession levels (helper/gathering.py)."""
        nodes_of = getattr(self.model, "nodes", None)
        if not self.show_nodes or nodes_of is None:
            self.node_marks = []
            return
        nodes, jobs, server, map_id = nodes_of()
        data = getattr(self.model, "demo_gathering", None) or (self.gathering.get(server) if self.gathering else None)
        self.node_marks = gathering_mod.marks(nodes, data, jobs)
        self.node_map = self.node_shapes.get(map_id) if self.node_shapes else None

    def _draw_nodes(self) -> None:
        """A glow of its exact outline around each ready resource node (helper/nodeglow.py), in its colour, with what one harvest is worth
        (or the level it needs) under it. While the shapes are still on their way nothing is marked (no ring first, then a glow); a ring
        only for a node without a known shape, or when the site could not give them. On Windows the glow is real (per-pixel alpha, in
        layered windows under the overlay); elsewhere a band on the canvas. Drawn again only when something changed. Under the arrows
        and the boxes."""
        key = (tuple(self.node_marks), self.view, self.hidden, self._lang, id(self.node_map), self.rect, frozenset(self.covered))
        if key == self._nodes_drawn:
            return
        self._nodes_drawn = key
        c = self.canvas
        c.delete("node")
        if self.hidden or not self.view or not self.rect or not self.node_marks:
            if self.glows:
                self.glows.hide()
            self._spots = {}
            return
        waiting = self.node_shapes is not None and self.node_map is None and not self.node_shapes.failed
        w = mapping.CELL_W * self.view.scale * 0.36   # half the ring's width: a bit narrower than the cell
        h = w / 2                                      # the cells' own 2:1 shape
        k = max(0.8, min(1.6, self.rect[3] / 1080))
        placed = {n[0]: n for n in (self.node_map or {}).get("nodes", [])}
        shapes = (self.node_map or {}).get("shapes", {})
        data_scale = float((self.node_map or {}).get("scale") or 2)
        canvas_glows, self._glows = self._glows, {}
        soft, labels, spots = [], [], {}
        for mark in self.node_marks:
            if waiting:
                break
            x, y = self.view.to_px(mark.cell)
            node = placed.get(mark.uid)
            shape = shapes.get(str(node[1])) if node else None
            spots[mark.uid or mark.cell] = self._spot(x, y, w, h, node, shape, data_scale)
            if (mark.uid or mark.cell) in self.covered:
                continue   # under a menu (or anything): neither glow nor value
            if shape is None:
                c.create_oval(x - w, y - h, x + w, y + h, outline="#000000", width=round(5 * k), tags="node")
                c.create_oval(x - w, y - h, x + w, y + h, outline=mark.colour, width=round(3 * k), tags="node")
            else:
                _uid, gfx, nx, ny, sx, sy = node
                fx, fy = nodeglow.anchor(nx, ny)
                ax, ay = self.view.ox + self.view.scale * fx, self.view.oy + self.view.scale * fy
                gkey = (gfx, sx, sy, round(self.view.scale, 3), mark.colour, k)
                if self.glows:
                    made = self._soft.get(gkey)
                    if made is None:
                        data, gw, gh, left, top = nodeglow.soft_glow(shape, data_scale, self.view.scale, sx, sy, mark.colour, radius=4.0 * k)
                        made = self._soft[gkey] = (left, top, lambda d=data, gw=gw, gh=gh: (d, gw, gh))
                        if len(self._soft) > 200:
                            self._soft = {gkey: made}
                    left, top, make = made
                    soft.append((self.rect[0] + ax + left, self.rect[1] + ay + top, gkey, make))
                else:
                    made = canvas_glows.get(gkey) or self._glows.get(gkey)
                    if made is None:
                        from PIL import ImageTk
                        image, left, top = nodeglow.glow(shape, data_scale, self.view.scale, sx, sy, mark.colour,
                                                         band=max(2, round(2 * k)), dots=max(2, round(2 * k)))
                        made = (ImageTk.PhotoImage(image), left, top)
                    self._glows[gkey] = made
                    photo, left, top = made
                    c.create_image(ax + left, ay + top, image=photo, anchor="nw", tags="node")
            if self.glows:   # smooth, in its own layered window, above the glows
                lkey = ("label", mark.label, mark.colour, round(self.label_px, 1))
                made = self._soft.get(lkey)
                if made is None:
                    data, lw, lh = nodeglow.label(mark.label, mark.colour, self.label_px, FONT_FILE)
                    made = self._soft[lkey] = (lw, lh, lambda d=data, lw=lw, lh=lh: (d, lw, lh))
                lw, lh, make = made
                labels.append((self.rect[0] + x - lw / 2, self.rect[1] + y + h + 2, lkey, make))
            else:
                for dx, dy in ((-1, 0), (1, 0), (0, -1), (0, 1)):
                    c.create_text(x + dx, y + h + 3 + dy, text=mark.label, anchor="n", font=self.node_font, fill="#000000", tags="node")
                c.create_text(x, y + h + 3, text=mark.label, anchor="n", font=self.node_font, fill=mark.colour, tags="node")
        c.tag_lower("node")
        self._spots = spots
        if self.glows:
            try:
                self.glows.show(soft + labels)   # the labels last: they go above the glows
            except Exception as e:   # noqa: BLE001 - one bad picture must not stop the overlay
                self._once("glows", e)

    def _spot(self, x: float, y: float, w: float, h: float, node, shape, data_scale: float) -> tuple:
        """The screen points occlusion.Cover reads for a node: inside the resource's own picture, where the glow is cut out (a ring's
        node: inside the ring). The Helper never draws on them, so its own glow and label never count as cover."""
        ox, oy = self.rect[0], self.rect[1]
        if shape is None:
            return tuple((round(ox + x + dx * w * 0.5), round(oy + y + dy * h * 0.5)) for dx in (-0.6, -0.2, 0.2, 0.6) for dy in (-0.5, 0, 0.5))
        _uid, gfx, nx, ny, sx, sy = node
        key = ("points", gfx, sx, sy, round(self.view.scale, 3))
        rel = self._soft.get(key)
        if rel is None:
            rel = self._soft[key] = tuple(nodeglow.sample_points(shape, data_scale, self.view.scale, sx, sy, occlusion.POINTS))
        fx, fy = nodeglow.anchor(nx, ny)
        ax, ay = ox + self.view.ox + self.view.scale * fx, oy + self.view.oy + self.view.scale * fy
        return tuple((round(ax + px), round(ay + py)) for px, py in rel)
