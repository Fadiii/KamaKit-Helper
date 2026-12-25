"""The Helper's own Windows Firewall rule. What the game's server sends reaches a raw socket only when the firewall lets this program
receive it; otherwise the Helper sees what the game sends and none of the answers: a login, and never a character (a player's log,
2026-12-25; https://gary-nebbett.blogspot.com/2018/06/gary-gary-2-2132-2018-06-06t153500z.html).

At each start: the rules for this very file go (Windows writes a blocking one when its firewall question is answered with Cancel, and a
blocking rule wins over an allowing one), then one rule allows it to receive. It concerns this program only: nothing else is opened, and
the Helper accepts no connection. To undo it: `netsh advfirewall firewall delete rule name="KamaKit Helper"`.
"""

import subprocess
import sys

RULE = "KamaKit Helper"
NO_WINDOW = 0x08000000


def _netsh(*args: str) -> int:
    return subprocess.run(["netsh", "advfirewall", "firewall", *args], capture_output=True,
                          creationflags=NO_WINDOW if sys.platform == "win32" else 0, timeout=15).returncode


def allow(program: str, log=print) -> bool:
    """True when the rule is in place."""
    if not program.lower().endswith(".exe"):   # `name=all` below is only ever for one file
        return False
    try:
        _netsh("delete", "rule", f"name={RULE}")   # ours, for a file that lay elsewhere (fails when there is none)
        _netsh("delete", "rule", "name=all", "dir=in", f"program={program}")
        done = _netsh("add", "rule", f"name={RULE}", "dir=in", "action=allow", f"program={program}", "profile=any", "enable=yes",
                      "description=Lets KamaKit Helper see what the game receives. It accepts no connection.") == 0
    except (OSError, subprocess.SubprocessError) as e:
        log(f"helper: Windows Firewall could not be asked: {e}")
        return False
    log("helper: Windows Firewall lets this program see what the game receives" if done else "helper: Windows Firewall refused the rule for this program")
    return done
