# PyInstaller spec: freezes the Lanes companion into one console executable, `lanes-companion`
# (`lanes-companion.exe` on Windows). Build it from the repository root; see README.md here.
#
# The optional parts are bundled so that nobody has to install anything extra: actualpy (the budget
# source), numpy (racing telemetry), cryptography and, on Linux only, secretstorage (racing through
# Chrome, Chromium or Brave). They must be installed in the build environment, which
# `pip install ./companion[finance,racing,racing-chrome]` does.
import sys

from PyInstaller.utils.hooks import collect_all, collect_submodules

hiddenimports = collect_submodules("lanes_companion")
datas, binaries = [], []
# numpy and cryptography have PyInstaller hooks of their own; these two need their data and submodules pulled in.
bundled = ["actual"] + (["secretstorage", "jeepney"] if sys.platform.startswith("linux") else [])
hiddenimports += ["numpy", "cryptography", "cryptography.hazmat.primitives.ciphers", "cryptography.hazmat.backends.openssl"]
for package in bundled:
    d, b, h = collect_all(package)
    datas += d
    binaries += b
    hiddenimports += h

# Left out to keep the file small: nothing here is imported by the companion or its parts.
excludes = ["tkinter", "_tkinter", "turtle", "idlelib", "lib2to3", "pydoc_data", "test", "pytest", "IPython",
            "matplotlib", "scipy", "pandas", "PIL", "setuptools", "pip", "numpy.f2py", "numpy.testing", "numpy.typing.tests"]

a = Analysis(
    ["../lanes_companion/__main__.py"],
    pathex=[".."],
    binaries=binaries,
    datas=datas,
    hiddenimports=hiddenimports,
    excludes=excludes,
    noarchive=False,
)
pyz = PYZ(a.pure)
exe = EXE(
    pyz,
    a.scripts,
    a.binaries,
    a.datas,
    [],
    name="lanes-companion",
    console=True,   # no window of its own; the desktop app starts it hidden and reads its output
    upx=False,
    strip=sys.platform.startswith("linux"),
    debug=False,
    bootloader_ignore_signals=False,
)
