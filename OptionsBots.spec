# Build the single-file app:  pyinstaller OptionsBots.spec
from PyInstaller.utils.hooks import collect_submodules

hidden = collect_submodules("alpaca") + collect_submodules("uvicorn") + collect_submodules("webview") + ["tzdata", "clr"]

a = Analysis(
    ["run.py"],
    pathex=["."],
    datas=[("dashboard/static", "dashboard/static"), ("config.yaml", ".")],
    hiddenimports=hidden,
    excludes=["tkinter", "matplotlib", "numpy.tests"],
)
pyz = PYZ(a.pure)
exe = EXE(
    pyz, a.scripts, a.binaries, a.datas, [],
    name="OptionsBots",
    console=False,     # the app opens in its own window; close it to stop the bots
    upx=False,
    icon=None,
)
