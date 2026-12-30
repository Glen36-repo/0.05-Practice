# PyInstaller: one folder with two programs sharing the same files.
#   0.05 PRACTICE.exe  the app in its own window, what the shortcuts open
#   practice.exe       console: Claude's tools (MCP), Claude set-up
# From the repo root:  pyinstaller installer/practice.spec --noconfirm
from pathlib import Path

from PyInstaller.utils.hooks import collect_all, collect_submodules

ROOT = Path(SPECPATH).parent
ICON = str(ROOT / "installer" / "icon.ico")
datas = [(str(ROOT / "practice" / "web" / "static"), "practice/web/static"),
         (str(ROOT / "practice" / "builtin"), "practice/builtin")]
binaries = []
hiddenimports = collect_submodules("practice")
for pkg in ("mcp", "webview"):
    # mcp.cli is a developer tool that needs typer and quits without it
    d, b, h = collect_all(pkg, filter_submodules=lambda name: not name.startswith("mcp.cli"))
    datas += d
    binaries += b
    hiddenimports += h

a = Analysis([str(ROOT / "installer" / "launcher.py")], pathex=[str(ROOT)], binaries=binaries, datas=datas,
             hiddenimports=hiddenimports, excludes=["tkinter", "pytest", "numpy", "PIL"])
pyz = PYZ(a.pure)
window = EXE(pyz, a.scripts, [], exclude_binaries=True, name="0.05 PRACTICE", console=False, icon=ICON, upx=False)
console = EXE(pyz, a.scripts, [], exclude_binaries=True, name="practice", console=True, icon=ICON, upx=False)
COLLECT(window, console, a.binaries, a.datas, name="practice", upx=False)
