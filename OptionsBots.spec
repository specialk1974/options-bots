# Build the single-file app:  pyinstaller OptionsBots.spec
from PyInstaller.utils.hooks import collect_submodules

hidden = collect_submodules("alpaca") + collect_submodules("uvicorn") + ["tzdata"]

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
    console=True,      # the black window shows what the bots are doing; close it to stop
    upx=False,
    icon=None,
)
