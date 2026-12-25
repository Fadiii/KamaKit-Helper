"""Optional features another build of the Helper can add. The public program adds none: `run()` gets no extensions.

An extension is an object with two methods, both optional:

- `add_arguments(parser)`: command-line options of its own (argparse).
- `start(pipeline, site, token, log, args) -> list[Feature]`: called once the game is being watched, with the overlay about to open.
  `pipeline.observers` takes a callable `(payload, outgoing)` that sees every game frame.

- `startup = False`: this build is never the one Windows starts at logon. The public program keeps a copy of itself for that
  (autostart.py), and another build that took its place would then run at every logon under the public program's name.

A Feature is something the player switches on and off with a keyboard shortcut and that shows a few lines in a small box over the game.
"""


class Feature:
    """One optional feature: its shortcut, its switch, the lines of its status box, and how it stops."""

    action = ""                 # the shortcut's name in the config file ("hotkeys")
    default_key = ""            # e.g. "F9"
    label = ""                  # what the Settings window says the shortcut does (English, translated where shown)

    def toggle(self) -> None:
        """The shortcut was pressed."""

    def on(self) -> bool:
        """Whether it runs now (the box's colour)."""
        return False

    def lines(self, key: str) -> list[str] | None:
        """The status box's lines, the first one bold; `key` is the shortcut as set now. None: nothing to show."""
        return None

    def stop(self) -> None:
        """The Helper is closing."""


def startup_offered(extensions) -> bool:
    return all(getattr(extension, "startup", True) for extension in extensions)


def add_arguments(extensions, parser) -> None:
    for extension in extensions:
        if hasattr(extension, "add_arguments"):
            extension.add_arguments(parser)


def start(extensions, pipeline, site: str, token: str | None, log, args) -> list[Feature]:
    features = []
    for extension in extensions:
        if hasattr(extension, "start"):
            features += extension.start(pipeline, site, token, log, args) or []
    return features
