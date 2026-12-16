# -*- mode: python ; coding: utf-8 -*-
# Gera a pasta dist/ContadorCCV com o executável (pyinstaller ContadorCCV.spec)
a = Analysis(
    ["run.py"],
    pathex=[],
    binaries=[],
    datas=[("atualizacao.json", "."), ("contador_ccv/modelos", "contador_ccv/modelos")] + ([("ffmpeg", "ffmpeg")] if __import__("os").path.isdir("ffmpeg") else []),
    hiddenimports=["PySide6.QtMultimedia", "PySide6.QtMultimediaWidgets", "lxml.etree"],
    excludes=["tkinter", "PySide6.QtWebEngineCore", "PySide6.QtWebEngineWidgets", "PySide6.Qt3DCore",
              "PySide6.QtQuick3D", "PySide6.QtCharts", "PySide6.QtDataVisualization", "PySide6.QtPdf"],
    noarchive=False,
)
pyz = PYZ(a.pure)
exe = EXE(pyz, a.scripts, [], exclude_binaries=True, name="ContadorCCV", console=False,
          icon=None, version=None)
coll = COLLECT(exe, a.binaries, a.datas, strip=False, upx=False, name="ContadorCCV")
