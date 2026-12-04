"""Crea dist/PDF-Sign-Offline.exe (un solo file, nessuna installazione richiesta).

Per tenere l'exe leggero:
  - esclude le parti delle librerie che il programma non usa;
  - comprime il motore PDF (mupdfcpp64.dll, _mupdf.pyd) con LZMA invece dello zlib di
    PyInstaller; pdf_sign_offline.py lo scompatta all'avvio (circa 1 secondo).
Si lancia con build_exe.bat oppure:  .venv\\Scripts\\python.exe build_exe.py
"""
import os
import re
import subprocess
import sys

import tkinterdnd2
import PyInstaller.__main__

here = os.path.dirname(os.path.abspath(__file__))
os.chdir(here)
subprocess.run([sys.executable, "make_assets.py"], check=True)

DND = os.path.join(os.path.dirname(tkinterdnd2.__file__), "tkdnd", "win-x64")
EXCLUDE = [
    # Pillow: servono solo PNG e JPEG
    "PIL.AvifImagePlugin", "PIL._avif", "PIL.WebPImagePlugin", "PIL._webp", "PIL.ImageCms",
    "PIL._imagingcms", "PIL.ImageFont", "PIL._imagingft", "PIL.ImageQt", "PIL.ImageShow",
    "PIL._imagingmath", "PIL.ImageMath", "PIL.SpiderImagePlugin",
    # rete e cifratura: il programma non si collega a nulla
    "ssl", "_ssl", "_hashlib",
    # strumenti di sviluppo e moduli standard non usati
    "setuptools", "pkg_resources", "packaging", "PyInstaller", "pefile", "multiprocessing",
    "email", "http", "xml", "xmlrpc", "urllib.request", "pydoc", "pydoc_data", "_pyrepl",
    # (tarfile, bz2 e _decimal servono a PyMuPDF: non escluderli)
    "unittest", "doctest", "_pydecimal",
    "sqlite3", "asyncio", "concurrent", "numpy",
]

# metadati dell'exe (Proprietà > Dettagli in Esplora file)
VERSION = re.search(r'APP_VERSION = "([\d.]+)"', open("pdf_sign_offline.py", encoding="utf-8").read()).group(1)
vt = tuple(int(x) for x in VERSION.split(".")) + (0,)
with open("version_info.txt", "w", encoding="utf-8") as f:
    f.write(f"""VSVersionInfo(
  ffi=FixedFileInfo(filevers={vt}, prodvers={vt}),
  kids=[StringFileInfo([StringTable('040904B0', [
    StringStruct('ProductName', 'PDF Sign Offline'),
    StringStruct('FileDescription', 'PDF Sign Offline - sign, fill and redact PDF files offline'),
    StringStruct('FileVersion', '{VERSION}'),
    StringStruct('ProductVersion', '{VERSION}'),
    StringStruct('LegalCopyright', 'AGPL-3.0'),
    StringStruct('OriginalFilename', 'PDF-Sign-Offline.exe')])]),
    VarFileInfo([VarStruct('Translation', [1033, 1200])])])
""")

SPEC = f'''# Generato da build_exe.py: non modificare a mano.
import lzma, os

a = Analysis(["pdf_sign_offline.py"],
             datas=[("icon.ico", "."), ("pen.cur", "."), ({DND!r}, "tkinterdnd2/tkdnd/win-x64")],
             excludes={EXCLUDE!r})

PACK = {{"mupdfcpp64.dll", "_mupdf.pyd"}}
os.makedirs(os.path.join("build", "xz"), exist_ok=True)
keep = []
for dest, src, typ in a.binaries:
    name = os.path.basename(dest)
    if name in PACK:
        out = os.path.abspath(os.path.join("build", "xz", name + ".xz"))
        if not os.path.exists(out) or os.path.getmtime(out) < os.path.getmtime(src):
            print("Compressione LZMA di", name, "...")
            with open(src, "rb") as f:
                data = lzma.compress(f.read(), preset=9 | lzma.PRESET_EXTREME)
            with open(out, "wb") as f:
                f.write(data)
        a.datas.append((dest + ".xz", out, "DATA"))
    else:
        keep.append((dest, src, typ))
a.binaries = keep

pyz = PYZ(a.pure)
exe = EXE(pyz, a.scripts, a.binaries, a.datas, [],
          name="PDF-Sign-Offline", icon="icon.ico", version="version_info.txt", console=False, upx=False, strip=False)
'''
with open("PDF-Sign-Offline.spec", "w", encoding="utf-8") as f:
    f.write(SPEC)

PyInstaller.__main__.run(["--noconfirm", "--clean", "PDF-Sign-Offline.spec"])

exe = os.path.join(here, "dist", "PDF-Sign-Offline.exe")
print(f"\nCreato: {exe}  ({os.path.getsize(exe) / 1024 / 1024:.1f} MB)")

# verifica dell'exe appena creato
report = os.path.join(here, "build", "selftest.txt")
rc = subprocess.run([exe, "--selftest", report]).returncode
print("Verifica dell'exe:")
print(open(report, encoding="utf-8").read() if os.path.exists(report) else "  nessun esito")
if rc != 0:
    sys.exit("La verifica dell'exe NON è riuscita.")
print("Fatto.")

