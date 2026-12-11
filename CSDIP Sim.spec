# -*- mode: python ; coding: utf-8 -*-
# Budowanie exe:  pakuj_exe.bat   (albo:  pyinstaller --noconfirm "CSDIP Sim.spec")
# Wynik: dist\CSDIP Sim.exe – jeden plik; obok niego program sam tworzy folder dane\
from PyInstaller.utils.hooks import collect_submodules, collect_all
import importlib.util

ukryte = []
# silniki mowy i odtwarzanie są opcjonalne – dołączamy to, co jest zainstalowane
for mod in ("boto3", "botocore", "edge_tts", "miniaudio", "sounddevice", "requests"):
    if importlib.util.find_spec(mod):
        ukryte += collect_submodules(mod) if mod in ("edge_tts",) else [mod]
# Piper: biblioteka + espeak-ng-data + onnxruntime (DLL)
dodatkowe_dane, dodatkowe_bin = [], []
for mod in ("piper_tts", "piper", "onnxruntime"):
    if importlib.util.find_spec(mod):
        d, b, h = collect_all(mod)
        dodatkowe_dane += d
        dodatkowe_bin += b
        ukryte += h

a = Analysis(
    ["CSDIP Sim.pyw"],
    pathex=["."],
    binaries=dodatkowe_bin,
    datas=[("web", "web"), ("dzwieki", "dzwieki"), ("LICENSE", "."), ("CHANGELOG.md", ".")] + dodatkowe_dane,
    hiddenimports=ukryte + ["PIL._tkinter_finder", "flipdot", "kropki", "kropki_czcionki", "skroty", "peronowe", "szachownica", "generator_fraz", "lokalne", "lokalne_ui"],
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
