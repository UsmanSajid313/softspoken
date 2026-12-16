# PyInstaller spec for the Windows build (one-folder, no console). Built by scripts\build.ps1.
import tomllib
from pathlib import Path

from PyInstaller.utils.hooks import collect_dynamic_libs
from PyInstaller.utils.win32.versioninfo import (
    FixedFileInfo, StringFileInfo, StringStruct, StringTable, VarFileInfo, VarStruct, VSVersionInfo,
)

ROOT = Path(SPECPATH).parent
VERSION = tomllib.loads((ROOT / "pyproject.toml").read_text(encoding="utf-8"))["project"]["version"]
nums = tuple(int(p) for p in VERSION.split(".")[:3]) + (0,)

version_info = VSVersionInfo(
    ffi=FixedFileInfo(filevers=nums, prodvers=nums),
    kids=[
        StringFileInfo([StringTable("040904B0", [
            StringStruct("CompanyName", "Softspoken"),
            StringStruct("FileDescription", "Softspoken offline dictation"),
            StringStruct("FileVersion", VERSION),
            StringStruct("InternalName", "Softspoken"),
            StringStruct("LegalCopyright", "MIT License, (c) 2026 Usman Sajid"),
            StringStruct("OriginalFilename", "Softspoken.exe"),
            StringStruct("ProductName", "Softspoken"),
            StringStruct("ProductVersion", VERSION),
        ])]),
        VarFileInfo([VarStruct("Translation", [1033, 1200])]),
    ],
)

a = Analysis(
    [str(ROOT / "packaging" / "launcher.py")],
    pathex=[str(ROOT / "src")],
    binaries=collect_dynamic_libs("sherpa_onnx"),
    datas=[
        (str(ROOT / "src" / "softspoken" / "ort_cpu.cfg"), "softspoken"),
        (str(ROOT / "LICENSE"), "."),
        (str(ROOT / "THIRD_PARTY_NOTICES.md"), "."),
    ],
    hiddenimports=["pystray._win32"],
    excludes=["pytest", "unittest", "pydoc", "PyInstaller"],
    noarchive=False,
)


def _keep(entry):
    # The sounddevice hook bundles PortAudio for every platform; x64 Windows loads only libportaudio64bit.dll.
    name = entry[0].replace("\\", "/")
    return "portaudio-binaries/" not in name or name.endswith("libportaudio64bit.dll")


a.binaries = [e for e in a.binaries if _keep(e)]
a.datas = [e for e in a.datas if _keep(e)]
pyz = PYZ(a.pure)
exe = EXE(
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name="Softspoken",
    icon=str(ROOT / "assets" / "softspoken.ico"),
    version=version_info,
    console=False,
    upx=False,
)
coll = COLLECT(exe, a.binaries, a.datas, name="Softspoken", upx=False)
