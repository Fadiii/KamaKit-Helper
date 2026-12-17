"""The Helper's saved sign-in for a KamaKit account: the site address and the API token from the Account page.

Saved once (`--token kk_...`) so the next start needs no flags, in the Windows user's own folder (%APPDATA%), which other users of the
PC cannot read (elsewhere: ~/.config, mode 600). A token only gives the Helper the right to send this user's quests, net worth and
achievements and to read their guide; it can be revoked on the Account page.
"""

import json
import os
from pathlib import Path
from urllib.parse import urlsplit

SITE = "https://kamakit.com"


def path() -> Path:
    base = os.environ.get("APPDATA")   # Windows
    return (Path(base) / "KamaKit" if base else Path.home() / ".config" / "kamakit") / "helper.json"


def log_path() -> Path:
    return path().with_name("helper.log")


def load(file: Path | None = None) -> dict:
    try:
        data = json.loads((file or path()).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return {k: v for k, v in data.items() if k in ("url", "token") and isinstance(v, str)} if isinstance(data, dict) else {}


def save(url: str, token: str, file: Path | None = None) -> Path:
    file = file or path()
    file.parent.mkdir(parents=True, exist_ok=True)
    file.write_text(json.dumps({"url": url, "token": token}), encoding="utf-8")
    try:
        file.chmod(0o600)
    except OSError:
        pass
    return file


def forget(file: Path | None = None) -> None:
    (file or path()).unlink(missing_ok=True)


def check(url: str, token: str | None) -> None:
    """A token never travels in clear text: https, or this computer."""
    if token and urlsplit(url).scheme != "https" and urlsplit(url).hostname not in ("127.0.0.1", "localhost"):
        raise ValueError("a token is only sent over https")
