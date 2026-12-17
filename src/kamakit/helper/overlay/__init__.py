"""What the Helper draws over the game: the quest panel and arrows, item cards, Perceptor Watch, the resource highlight and the macros.

| Module | Role |
|---|---|
| window.py | the transparent window itself (tkinter), with its parts panel.py, tips.py, percwin.py, nodes.py, macrowin.py, style.py |
| guide.py | which arrows to show, from the quest step and where the character is (pure logic) |
| mapping.py | map cell -> screen pixel, with a click calibration (pure maths), and the overlay's saved settings |
| arrowshape.py, layered.py | the arrow's outline, and anti-aliased drawing in layered windows (Windows) |
| items.py | item and monster cards, fetched from the site |
| perceptors.py, macros.py | Perceptor Watch's rows and the saved macros (pure logic) |
| screencap.py | reads small screen areas around resource nodes, to hide their glow under game menus (kept in memory, never sent) |
| sound.py | the sound of a completed step |
| winapi.py | the Windows calls: the game window, see-through windows, key states (shortcuts are read, never sent) |
"""
