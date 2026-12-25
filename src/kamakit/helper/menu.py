"""What the Helper's notification-area icon shows: a tooltip and the right-click menu, built from a plain state dict (no Windows here,
so it is tested on any system). `tray.py` draws it."""

from dataclasses import dataclass

from kamakit.helper.i18n import t


@dataclass(frozen=True)
class Item:
    label: str = ""
    action: str | None = None   # what happens on click; None: a line of information (greyed) or a separator
    enabled: bool = True
    checked: bool = False
    separator: bool = False


def ago(seconds: float | None) -> str:
    if seconds is None:
        return t("never")
    s = round(seconds)
    return t("{n} s ago", n=s) if s < 90 else t("{n} min ago", n=round(s / 60)) if s < 5400 else t("{n} h ago", n=round(s / 3600))


def tooltip(state: dict) -> str:
    """The text when the pointer rests on the icon (Windows shows 127 characters at most)."""
    if state.get("linking"):
        return t("KamaKit Helper: waiting for you to approve the link")
    if not state.get("account_linked", True):
        return t("KamaKit Helper: not linked")
    ok = state.get("site_ok")
    who = state.get("character")
    if ok and who:
        return t("KamaKit Helper: connected · {character}", character=who)
    return t("KamaKit Helper: connected") if ok else t("KamaKit Helper: cannot reach kamakit.com") if ok is False else t("KamaKit Helper: starting")


def status_lines(state: dict) -> list[str]:
    if state.get("linking"):
        return [t("Waiting for you to approve the link in your browser…")]
    lines = []
    account = state.get("account")
    lines.append(t("Linked to {account}", account=account) if account else t("Linked to your KamaKit account"))
    ok = state.get("site_ok")
    lines.append(t("KamaKit: connected") if ok else t("KamaKit: cannot be reached, will retry") if ok is False else t("KamaKit: connecting…"))
    if state.get("character"):
        lines.append(t("Character: {name}", name=state["character"]))
    elif state.get("game_hidden"):
        lines.append(t("Game: its replies are hidden by a firewall or antivirus"))
    elif state.get("game_unreadable"):
        lines.append(t("Game: seen, but this game version is new: KamaKit Helper needs an update"))
    elif state.get("game_seen"):
        lines.append(t("Game: seen, waiting for you to log in to a character"))
    else:
        lines.append(t("Game: watching, not seen yet"))
    if state.get("last_sent") is not None:
        lines.append(t("Last update sent: {when}", when=ago(state["last_sent"])))
    return lines


def menu(state: dict) -> list[Item]:
    items = [Item(f"KamaKit Helper {state.get('version', '')}".strip(), enabled=False)]
    items += [Item(line, enabled=False) for line in status_lines(state)]
    items += [Item(separator=True),
              Item(t("Settings…"), "open_settings"),
              Item(separator=True),
              Item(t("Open KamaKit"), "open_site"), Item(t("My quests"), "open_quests"), Item(t("Helper page"), "open_helper"),
              Item(separator=True),
              *([Item(t("Start with Windows"), "toggle_startup", checked=bool(state.get("startup")))] if state.get("startup", False) is not None else []),
              Item(t("Link a different account"), "relink", enabled=not state.get("linking")),
              Item(t("Open the log"), "open_log"),
              Item(separator=True),
              Item(t("Quit KamaKit Helper"), "quit")]
    return items
