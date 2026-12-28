# One .exe, no console. Playwright's driver goes with it; the browser is the PC's own.
from PyInstaller.utils.hooks import collect_all

datas, binaries, hidden = collect_all("playwright")
datas += [(f"pilao_dce/{name}", "pilao_dce") for name in ("scan.js", "bar.js", "panel.html")]

a = Analysis(["start.py"], binaries=binaries, datas=datas, hiddenimports=hidden)
pyz = PYZ(a.pure)
exe = EXE(
    pyz,
    a.scripts,
    a.binaries,
    a.datas,
    name="Pilao-DCE",
    icon="pilao.ico",
    console=False,
    upx=False,
)
