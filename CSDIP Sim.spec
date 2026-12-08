# -*- mode: python ; coding: utf-8 -*-
# Budowanie exe:  pakuj_exe.bat   (albo:  pyinstaller --noconfirm "CSDIP Sim.spec")
# Wynik: dist\CSDIP Sim.exe – jeden plik; obok niego program sam tworzy folder dane\
from PyInstaller.utils.hooks import collect_submodules
import importlib.util

ukryte = []
# silniki mowy i odtwarzanie są opcjonalne – dołączamy to, co jest zainstalowane
for mod in ("boto3", "botocore", "edge_tts", "miniaudio", "sounddevice", "requests"):
    if importlib.util.find_spec(mod):
        ukryte += collect_submodules(mod) if mod in ("edge_tts",) else [mod]

a = Analysis(
    ["CSDIP Sim.pyw"],
    pathex=["."],
    datas=[("web", "web"), ("dzwieki", "dzwieki"), ("LICENSE", "."), ("CHANGELOG.md", ".")],
    hiddenimports=ukryte + ["PIL._tkinter_finder", "flipdot", "kropki", "kropki_czcionki", "skroty", "peronowe", "szachownica", "generator_fraz"],
    excludes=["matplotlib", "pandas", "scipy", "IPython", "pytest"],
    noarchive=False,
)
pyz = PYZ(a.pure)
exe = EXE(
    pyz, a.scripts, a.binaries, a.datas, [],
    name="CSDIP Sim",
    console=False,          # bez czarnego okna konsoli
    upx=False,              # UPX częściej wywołuje fałszywe alarmy antywirusów
    icon=None,
)
