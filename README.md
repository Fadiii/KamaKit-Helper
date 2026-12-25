# KamaKit Helper

*[Version française](README.fr.md)*

KamaKit Helper is a small free Windows program that connects Dofus to your [KamaKit](https://kamakit.com) account. While you play,
it keeps your KamaKit pages up to date (quests, inventory and bank, achievements, prices you look at in the marketplace) and draws a
quest guide over the game.

This is its complete source code. You can read exactly what it does, and build the program yourself instead of downloading it.

## What it does, and what it never does

| It does | It never does |
|---|---|
| Reads the game's network traffic on your own computer, without changing it | Send anything to the game, click or type for you |
| Sends what changed (quests, items, achievements, market prices you saw) to your KamaKit account | See or send your Dofus password or your login |
| Draws a guide over the game: the current quest step, arrows, item cards, the resource highlight | Save the game's traffic to disk |
| Copies a `/travel` command or an item name to your clipboard when you click it | Update itself or download code |

**Why it asks for administrator rights:** Windows only lets an administrator read network traffic. The Helper reads the game's
traffic with Windows' own raw sockets (`src/kamakit/helper/live.py`); there is no driver to install. To find the game's server connection
it also asks Windows which connections Dofus has open (`src/kamakit/helper/connections.py`).

**The one Windows setting it changes:** at each start it replaces the Windows Firewall's inbound rules for this program file with one
that allows it, named `KamaKit Helper` (`src/kamakit/helper/firewall.py`). Without it, Windows can hide what the game receives. The rule is
for this program only, and the Helper accepts no connections. To remove it, as administrator:
`netsh advfirewall firewall delete rule name="KamaKit Helper"`.

**What it sends, and where:** only to the KamaKit site you linked it to (`https://kamakit.com` by default), with your account's
token. The token is saved in `%APPDATA%\KamaKit\helper.json`, a folder other Windows users cannot read. You can unlink it any time on
your KamaKit Account page. When it cannot read the game properly, it also sends a short problem report (which ports and kinds of
connection the game uses, how many of its messages were recognised; never an address, a name or anything you typed), which the site
keeps 30 days (`src/kamakit/helper/live.py`, `src/kamakit/helper/__main__.py`).

## Use it

1. Download `KamaKitHelper.exe` from [kamakit.com/helper](https://kamakit.com/helper), or build it yourself (below).
2. Start it and accept the administrator prompt.
3. Your browser opens: sign in to KamaKit, check that the code matches, and approve.
4. Log in to your character in Dofus. The Helper lives as an icon next to the clock: right-click it for options.

## Check that the download is this source

Every release on this page lists the SHA-256 of the program published on kamakit.com, and the commit it was built from. In PowerShell:

```powershell
Get-FileHash .\KamaKitHelper.exe -Algorithm SHA256
```

The value must be the one in the release notes. A program you build yourself does the same thing but will not have the same SHA-256
(build tools stamp the date and paths into it).

## Build it yourself (Windows)

You need [Python 3.13](https://www.python.org/downloads/) (tick "Add python.exe to PATH" when installing) and this source (the green
**Code** button, then **Download ZIP**, unzipped anywhere). Then, in PowerShell, in the source folder:

```powershell
py -3.13 -m venv .venv
.venv\Scripts\python -m pip install -r requirements.txt
.venv\Scripts\python build.py
```

The program is written to `dist\KamaKitHelper.exe`, and the last line shows its SHA-256. It takes a minute or two.

**To run it from the source instead** (for development): `.venv\Scripts\python -m pip install pillow`, then, in a terminal opened as
administrator, `set PYTHONPATH=src` and `.venv\Scripts\python -m kamakit.helper`. Useful options: `--demo` (a sample guide over the
screen, no game needed), `--dry-run` (print what would be sent instead of sending it), `--trace` (one line per game message),
`--help` for all of them.

## Where things are

| Folder | What is in it |
|---|---|
| `src/kamakit/helper/` | the program: start-up, network reader, sending to the site, the tray icon, settings (its `__init__.py` has a table of every file) |
| `src/kamakit/helper/overlay/` | everything drawn over the game |
| `src/kamakit/quests/events.py` | turns game messages into events (quests, items, achievements, market) |
| `src/kamakit/client/` | the game state followed from the messages (character, map, inventory) |
| `src/kamakit/protocol/` | reading the game's messages: framing, decoding, the message names of each game version |
| `src/kamakit/pathing/`, `economy/`, `wealth/` | map geometry and exits; market price readers; inventory value |
| `build.py`, `entry.py` | how the program is built |

## Questions, problems, security

Open an issue on this repository. If you find a security problem, please do not post the details publicly: write to the address on
[kamakit.com](https://kamakit.com) first.

## Licence

MIT (see [LICENSE](LICENSE)). The Huninn font is under the SIL Open Font License. Dofus is a game by Ankama; KamaKit is not affiliated
with Ankama.
