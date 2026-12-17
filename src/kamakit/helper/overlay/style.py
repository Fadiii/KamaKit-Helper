"""The overlay's look: its font, colours and sizes (shared by window.py and its parts)."""

from pathlib import Path

from kamakit.helper.i18n import N_

FONT = "Huninn"        # Google Font (SIL OFL, fonts/OFL.txt in the package), loaded for this process only; Windows falls back to its default if the file is missing
FONT_FILE = Path(__file__).parent.parent.parent / "fonts" / "Huninn-Regular.ttf"
KEY = "#010101"            # drawn nowhere: this colour is the see-through one
PANEL_BG, PANEL_LINE, TEXT, DIM, COORD, WARN = "#12151c", "#2f3648", "#e7eaf2", "#8791a6", "#7c9cff", "#ffb454"
ITEM, OK = "#8fd4ff", "#3ddc97"   # light blue for an item, green for a tick
MARKS = {"done": ("✓", "#3ddc97"), "now": ("●", "#ffb454"), "wait": ("○", DIM)}
# light yellow for what you talk to or use, light blue for a map transition
ARROW_FILL = {"npc": "#fff3a3", "door": "#fff3a3", "edge": "#9fd8ff"}
# how far above the cell's centre the arrow's tip hangs, in world units, so it floats over the top of the target: an NPC is tall, a door
# less so. Not measured on the game: change them in data/config/helper.json ("arrow_height": {"npc": ..., "door": ...}).
TIP_HEIGHT = {"npc": 130.0, "door": 85.0}
GAP = 6.0            # pixels (at scale 1) between the arrow's tip at rest and the top of the target
HOP = 11.0           # how high the arrow hops, in pixels at scale 1
HOP_SECONDS = 1.5    # one hop
PANEL_WIDTH = 340   # the default; the player drags the corner to change it (saved as "panel_width")
PANEL_MIN, PANEL_MAX = 260, 760
COORD_RIGHT = 30     # the coordinates end this far from the panel's right edge: the copy icon sits to their right
COORD_W = 64         # room kept for them next to the step text
COPIED_FLASH_S = 0.9
TRACKER_HIDDEN_TOAST = N_("Press {key} to show the Quest Tracker")
TRACKER_TOAST_SECONDS = 4.0
NODES_ON, NODES_OFF = N_("Resource highlight on ({key})"), N_("Resource highlight off ({key})")

GLYPHS = {"close": "✕", "calibrate": "◎", "arrows": "➤", "copy": "⧉", "book": "▤"}   # when Pillow is missing
TIP_BG = "#141925"   # the item card's own colour
PANEL_SETTLE_S = 0.4   # the panel is redrawn at most this often
HIDE_AFTER_S = 1.0     # the overlay hides when the game has not been in front for this long
