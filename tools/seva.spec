# PyInstaller build of SayIt Seva for Windows. From the repository root:
#
#   uv run --with pyinstaller pyinstaller --noconfirm tools/seva.spec
#
# The result is dist/SayItSeva/. Speech models are not inside: the program asks
# to download them on first run. Generated voice clips (CC-BY-NC) are left out.
from pathlib import Path

from PyInstaller.utils.hooks import collect_all, collect_data_files, collect_submodules

ROOT = Path(SPECPATH).parent
SRC = ROOT / "src"

datas = []
for pattern in (
    "sayit/seva/web/*",
    "sayit/seva/prompts/*.json",
    "sayit/seva/rules/*.json",
    "sayit/core/**/*.json",
):
    for path in SRC.glob(pattern):
        datas.append((str(path), str(path.parent.relative_to(SRC))))
datas.append((str(ROOT / "LICENSE"), "."))
datas.append((str(ROOT / "THIRD_PARTY_LICENSES.md"), "."))

binaries = []
hiddenimports = collect_submodules("uvicorn") + collect_submodules("websockets")
# SayIt's recogniser package imports these at start-up, though Seva never calls them.
datas += collect_data_files("litellm") + collect_data_files("tiktoken_ext")
hiddenimports += ["tiktoken_ext", "tiktoken_ext.openai_public"]
for package in ("sherpa_onnx", "indic_transliteration"):
    found = collect_all(package)
    datas += found[0]
    binaries += found[1]
    hiddenimports += found[2]

a = Analysis(
    [str(ROOT / "tools" / "seva_launcher.py")],
    pathex=[str(SRC)],
    datas=datas,
    binaries=binaries,
    hiddenimports=hiddenimports,
    excludes=["pytest", "briefcase", "tkinter"],
)
exe = EXE(
    PYZ(a.pure),
    a.scripts,
    [],
    exclude_binaries=True,
    name="SayItSeva",
    console=True,
    upx=False,
)
COLLECT(exe, a.binaries, a.datas, name="SayItSeva", upx=False)

# Double-click helpers next to the .exe.
folder = Path(DISTPATH) / "SayItSeva"
(folder / "Start demo.cmd").write_text(
    '@echo off\n"%~dp0SayItSeva.exe" --demo\n', encoding="ascii"
)
(folder / "READ ME.txt").write_text(
    "SayIt Seva (demo: nothing is sent to any government portal)\n\n"
    "1. Unzip the whole folder first. Do not run it from inside the zip.\n"
    "2. Double-click 'Start demo.cmd' for the demo, or SayItSeva.exe.\n"
    "3. If Windows shows 'Windows protected your PC', choose More info,\n"
    "   then Run anyway. The program is not code-signed.\n"
    "4. First run: type y to download the speech models (about 1.1 GB).\n"
    "   After that it works without internet.\n"
    "5. Chrome or Edge opens. Allow the microphone. Hold Space to speak.\n"
    "6. Keep the black window open. Close it to stop.\n\n"
    "The voices are Meta MMS-TTS, CC-BY-NC 4.0: non-commercial use only.\n",
    encoding="utf-8",
)
