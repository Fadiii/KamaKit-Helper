"""Start the Helper when the user logs in to Windows. A Run-key entry cannot start a program that needs administrator rights, so this is a
scheduled task that runs at logon with the highest privileges (the Helper is already running as administrator when this is asked).

The task never starts the downloaded file where it lies (often Downloads, which any program of the user may change, and so gain
administrator rights at the next logon): switching it on copies the program to %ProgramFiles%\\KamaKit, which only administrators can
change, and the task starts that copy. A newer Helper the user starts refreshes the copy (`refresh`)."""

import hashlib
import os
import shutil
import subprocess
import sys
from pathlib import Path

TASK = "KamaKit Helper"
NO_WINDOW = 0x08000000


def installed_path() -> Path:
    """Where the copy the logon task starts lives."""
    return Path(os.environ.get("ProgramFiles", r"C:\Program Files")) / "KamaKit" / "KamaKitHelper.exe"


def _schtasks(*args: str) -> subprocess.CompletedProcess:
    return subprocess.run(["schtasks", *args], capture_output=True, text=True, creationflags=NO_WINDOW if sys.platform == "win32" else 0, timeout=20)


def enabled() -> bool:
    try:
        return _schtasks("/Query", "/TN", TASK).returncode == 0
    except (OSError, subprocess.SubprocessError):
        return False


def _digest(path: Path) -> str | None:
    try:
        return hashlib.sha256(path.read_bytes()).hexdigest()
    except OSError:
        return None


def _install(exe: str, target: Path) -> bool:
    """Copy `exe` to `target` unless it is already that file. True when `target` holds it."""
    source = Path(exe)
    if source.resolve() == target.resolve():
        return True
    digest = _digest(source)
    if digest is None:
        return False
    if digest == _digest(target):
        return True
    try:
        target.parent.mkdir(parents=True, exist_ok=True)
        part = target.with_suffix(".new")
        shutil.copy2(source, part)
        os.replace(part, target)   # whole or not at all
        return True
    except OSError:
        return False


def set_enabled(on: bool, exe: str, target: Path | None = None) -> bool:
    """True if it worked. On: copy `exe` to the protected folder, and start that copy at logon. Off: the task and the copy go."""
    target = target or installed_path()
    try:
        if on:
            return _install(exe, target) and _schtasks("/Create", "/TN", TASK, "/TR", f'"{target}"', "/SC", "ONLOGON", "/RL", "HIGHEST", "/F").returncode == 0
        removed = _schtasks("/Delete", "/TN", TASK, "/F").returncode == 0
        if removed and Path(exe).resolve() != target.resolve():   # the copy is only for the task (not while it is the one running)
            target.unlink(missing_ok=True)
        return removed
    except (OSError, subprocess.SubprocessError):
        return False


def refresh(exe: str, target: Path | None = None) -> None:
    """At start: when the task is on and this is a different Helper than the copy (a newer download), the copy becomes this one, and the
    task points at the copy (tasks made before the copy existed start the downloaded file)."""
    target = target or installed_path()
    if Path(exe).resolve() != target.resolve() and enabled():
        set_enabled(True, exe, target)
