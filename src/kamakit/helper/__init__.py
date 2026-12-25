"""KamaKit Helper: a small Windows program that keeps a player's KamaKit pages up to date while they play Dofus.

It reads the official game client's network traffic (passively: raw sockets, as administrator), works out what changed (quests,
inventory and bank, achievements, the map, marketplace prices the player looks at, crafts) and sends that as JSON to the player's
KamaKit account. It draws a guide over the game (the quest panel, arrows, item cards, the resource highlight). It never sends
anything to the game, never clicks or types for the player, and never sees the account's password.

| Module | Role |
|---|---|
| __main__.py | starting up: the options, linking the account, the network reader, the overlay, the tray icon |
| extensions.py | optional features another build can add (the public program has none) |
| live.py | the network reader (Windows raw sockets) and TCP reassembly |
| firewall.py | the Windows Firewall rule that lets this program see what the game receives |
| connections.py | which connections the game has open, from Windows' own list |
| model.py | what the overlay shows: where the character is, the quest step from the site |
| sender.py | posting events to the site in the background, in order, with retries |
| login.py, config.py | linking to an account (a code approved in the browser) and the saved token |
| app.py, tray.py, menu.py, settings.py, autostart.py | the notification-area icon, its menu, the Settings window, starting with Windows |
| hotkeys.py, i18n.py, i18n_fr.py | keyboard shortcuts; English and French |
| lots.py, history.py, trades.py, crafting.py, crushing.py | readers of the marketplace, workbench and crusher messages (used by quests/events.py) |
| clipqueue.py | the next item name of a shopping list on the clipboard |
| gathering.py, nodeglow.py, occlusion.py | the resource highlight |
| overlay/ | everything drawn over the game |

The game messages themselves are read by `quests/events.py` (`QuestTracker`), `client/` and `protocol/`.
"""
