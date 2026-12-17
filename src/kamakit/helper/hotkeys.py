"""The Helper's keyboard shortcuts: which key shows and hides each window over the game. The player changes them in the Settings window
(tray icon, right click); they are kept in the overlay's config file under "hotkeys". No Windows here, so it is tested anywhere.

A shortcut is a key, optionally with Ctrl, Alt and Shift: "F12", "Ctrl+Q", "Alt+Shift+7". Keys: F1 to F12, letters, digits, and a few
named ones (Insert, Home, ...). The overlay never gets key events (it does not take the focus), so it polls each key's state.
"""

from kamakit.helper.i18n import N_, t

ACTIONS = {   # what a shortcut does, its default key, and how the Settings window names it (in English: t() translates it where shown)
    "tracker": ("F12", N_("Show or hide the Quest Tracker")),
    "perceptors": ("F11", N_("Show or hide Perceptor Watch")),
    "macros": ("F10", N_("Show or hide the Macros window")),
    "nodes": ("F7", N_("Switch the resource highlight on or off")),
    # not a window: the key the player pastes with in the game. The Helper only watches it (the game still gets it) and then puts the
    # next name of the list being worked through on the clipboard (helper/clipqueue.py `pasted`).
    "paste": ("Alt+V", N_("Your paste key in the game (it copies the next list item)")),
}
DEFAULTS = {name: key for name, (key, _) in ACTIONS.items()}


def register(action: str, key: str, label: str) -> None:
    """A shortcut of an extension's feature (helper/extensions.py), offered in Settings like the others."""
    ACTIONS[action] = (key, label)
    DEFAULTS[action] = key
MODIFIERS = {"Ctrl": 0x11, "Alt": 0x12, "Shift": 0x10}   # virtual-key codes: VK_CONTROL, VK_MENU, VK_SHIFT
NAMED = {"Insert": 0x2D, "Delete": 0x2E, "Home": 0x24, "End": 0x23, "PageUp": 0x21, "PageDown": 0x22, "Pause": 0x13, "Space": 0x20,
         **{f"F{n}": 0x70 + n - 1 for n in range(1, 13)},
         **{f"Num{n}": 0x60 + n for n in range(10)}}
TK_NAMES = {"Prior": "PageUp", "Next": "PageDown", "space": "Space", **{f"KP_{n}": f"Num{n}" for n in range(10)}}   # tkinter's keysyms


def label(action: str) -> str:
    """What the shortcut does, in the Helper's language (the Settings window's list)."""
    return t(ACTIONS[action][1])


def parse(text) -> tuple[frozenset, int] | None:
    """(the modifiers' key codes, the key's code) of a shortcut, or None when it is not one this program can watch."""
    if not isinstance(text, str) or not text.strip():
        return None
    *mods, key = [part.strip() for part in text.split("+")]
    if any(m not in MODIFIERS for m in mods) or len(set(mods)) != len(mods):
        return None
    if key in NAMED:
        code = NAMED[key]
    elif len(key) == 1 and (key.isascii() and key.isalnum()):
        code = ord(key.upper())   # the virtual-key codes of letters and digits are their capital ASCII codes
    else:
        return None
    return frozenset(MODIFIERS[m] for m in mods), code


def name(text: str) -> str:
    """The shortcut written the one way: modifiers in a fixed order, letters in capitals ("shift+ctrl+q" is not accepted, "Ctrl+Shift+Q" is)."""
    *mods, key = [part.strip() for part in text.split("+")]
    return "+".join([m for m in MODIFIERS if m in mods] + [key.upper() if len(key) == 1 else key])


def load(config: dict) -> dict[str, str]:
    """The shortcuts in use: the saved ones that are valid and not taken twice, the defaults for the rest."""
    saved = config.get("hotkeys") if isinstance(config.get("hotkeys"), dict) else {}
    out = dict(DEFAULTS)
    for action, key in saved.items():
        if action in ACTIONS and parse(key) and problem({}, action, key) is None:
            out[action] = name(key)
    return out if len(set(out.values())) == len(out) else dict(DEFAULTS)


def problem(bindings: dict[str, str], action: str, key: str) -> str | None:
    """Why `key` cannot be given to `action` (None: it can)."""
    if parse(key) is None:
        return t("{key} cannot be used: choose F1 to F12, a letter or a digit, with Ctrl, Alt or Shift if you like", key=key)
    other = next((a for a, k in bindings.items() if a != action and k == name(key)), None)
    if other:
        what = label(other)
        return t("{key} is already used to {action}", key=name(key), action=what[0].lower() + what[1:])
    last = name(key).split("+")[-1]
    if not parse(key)[0] and (len(last) == 1 or last == "Space" or last.startswith("Num")):
        return t("{key} alone would fire while you type in the game's chat: add Ctrl, Alt or Shift", key=name(key))
    return None


def from_tk(keysym: str, state: int) -> str | None:
    """The shortcut a key press in a tkinter window means (the Settings window records the next one), or None for a lone modifier."""
    if keysym in ("Control_L", "Control_R", "Alt_L", "Alt_R", "Shift_L", "Shift_R", "Meta_L", "Meta_R", "Super_L", "Super_R"):
        return None
    key = TK_NAMES.get(keysym, keysym)
    key = key.upper() if len(key) == 1 else key
    mods = [m for m, bit in (("Ctrl", 0x4), ("Alt", 0x20000), ("Shift", 0x1)) if state & bit]   # tkinter on Windows: Alt is 0x20000
    return "+".join(mods + [key])


def pressed(key: str, key_down) -> bool:
    """Whether the shortcut is held right now: its key and exactly its modifiers. `key_down(code)` reads one key's state."""
    found = parse(key)
    if found is None:
        return False
    mods, code = found
    return key_down(code) and all(key_down(m) == (m in mods) for m in MODIFIERS.values())
