"""Build dist/KamaKitHelper.exe from this source. On Windows, with Python 3.13:

    py -3.13 -m venv .venv
    .venv\\Scripts\\python -m pip install -r requirements.txt
    .venv\\Scripts\\python build.py

The program published on kamakit.com is built from this same tree with this same script (under Wine, on KamaKit's server).
"""

import hashlib
from pathlib import Path

import PyInstaller.__main__

HERE = Path(__file__).resolve().parent
SEP = ";"   # PyInstaller's source;destination separator on Windows

PyInstaller.__main__.run([
    "--noconfirm", "--onefile", "--noconsole", "--name", "KamaKitHelper",
    "--distpath", str(HERE / "dist"), "--workpath", str(HERE / "build"), "--specpath", str(HERE / "build"),
    "--paths", str(HERE / "src"),
    "--uac-admin",   # Windows only lets an administrator read network traffic
    "--icon", str(HERE / "src/kamakit/helper/helper.ico"),
    # modules the program never uses (smaller download)
    *[arg for module in ("unittest", "xmlrpc", "pydoc", "doctest", "multiprocessing", "PIL._avif", "PIL.AvifImagePlugin", "sqlite3",
                         "_sqlite3", "distutils", "setuptools", "pip") for arg in ("--exclude-module", module)],
    "--add-data", f"{HERE / 'src/kamakit/fonts'}{SEP}kamakit/fonts",
    "--add-data", f"{HERE / 'src/kamakit/pathing/packed'}{SEP}kamakit/pathing/packed",
    "--add-data", f"{HERE / 'src/kamakit/helper/helper.ico'}{SEP}kamakit/helper",
    str(HERE / "entry.py"),
])
exe = HERE / "dist" / "KamaKitHelper.exe"
print(f"{exe}\nSHA-256 {hashlib.sha256(exe.read_bytes()).hexdigest()}")
