"""Собирает сайт в папку dist: страницы, картинки, код бота одним архивом и Python для браузера."""
import os
import shutil
import subprocess
import sys
import zipfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DIST = os.path.join(ROOT, "dist")
PY = ("pyodide.mjs", "pyodide.asm.mjs", "pyodide.asm.js", "pyodide.asm.wasm", "python_stdlib.zip", "pyodide-lock.json")


def build(pyodide: str | None):
    shutil.rmtree(DIST, ignore_errors=True)
    shutil.copytree(os.path.join(ROOT, "site"), DIST)
    shutil.copytree(os.path.join(ROOT, "texts", "images"), os.path.join(DIST, "images"))
    with zipfile.ZipFile(os.path.join(DIST, "bot.zip"), "w", zipfile.ZIP_DEFLATED) as z:
        z.write(os.path.join(ROOT, "settings.ini"), "settings.ini")
        for top in ("app", "texts"):
            for d, _, files in os.walk(os.path.join(ROOT, top)):
                for f in files:
                    path = os.path.join(d, f)
                    rel = os.path.relpath(path, ROOT)
                    if f.endswith((".jpg", ".png")):
                        z.writestr(rel, b"stub")   # настоящая картинка берётся с сайта, когда понадобится
                    elif f.endswith((".py", ".txt")):
                        z.write(path, rel)
    if pyodide:
        os.makedirs(os.path.join(DIST, "py"))
        for f in PY:
            if os.path.exists(os.path.join(pyodide, f)):
                shutil.copy(os.path.join(pyodide, f), os.path.join(DIST, "py"))
        here = os.path.dirname(os.path.abspath(__file__))
        r = subprocess.run(["node", os.path.join(here, "snapshot.mjs"), pyodide, os.path.join(DIST, "py", "snap.gz")])
        if r.returncode:
            print("снимок не получился, Python будет собираться в браузере")
    with open(os.path.join(DIST, "_headers"), "w", encoding="utf-8") as f:
        f.write("""/*
  Content-Security-Policy: default-src 'none'; script-src 'self' 'wasm-unsafe-eval'; worker-src 'self'; style-src 'self' 'unsafe-inline'; img-src 'self' data: blob: https://cdn.discordapp.com https://media.discordapp.net https://images-ext-1.discordapp.net https://images-ext-2.discordapp.net; media-src https://cdn.discordapp.com https://media.discordapp.net; connect-src 'self' https://cdn.discordapp.com https://media.discordapp.net; manifest-src 'self'; base-uri 'none'; form-action 'none'; frame-ancestors 'none'
  X-Content-Type-Options: nosniff
  X-Frame-Options: DENY
  Referrer-Policy: no-referrer
  X-Robots-Tag: noindex
/py/*
  Cache-Control: public, max-age=31536000, immutable
""")
    size = sum(os.path.getsize(os.path.join(d, f)) for d, _, fs in os.walk(DIST) for f in fs)
    print(f"dist: {size // 1024} КБ")


if __name__ == "__main__":
    build(sys.argv[1] if len(sys.argv) > 1 else None)
