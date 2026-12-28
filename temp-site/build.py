"""Rebuild the temporary site from the app's code. Run on the gh-pages branch, from its top folder:

    python temp-site/build.py origin/suryawatch-latest

Needs git and npm. Then commit and push gh-pages. Nothing here is used by the AWS deployment.
"""
import io
import json
import os
import shutil
import subprocess
import sys
import tarfile
import tempfile

REF = sys.argv[1] if len(sys.argv) > 1 else "origin/suryawatch-latest"
HERE = os.path.dirname(os.path.abspath(__file__))
OUT = os.path.dirname(HERE)
PYODIDE = "0.28.3"


def git(*a, text=True):
    return subprocess.run(["git", "-C", OUT, *a], check=True, capture_output=True, text=text).stdout


for old in ("index.html", "app.js", "i18n.js", "style.css", "config.js"):
    if os.path.exists(os.path.join(OUT, old)):
        os.remove(os.path.join(OUT, old))
for old in ("img", "vendor", "engine"):
    shutil.rmtree(os.path.join(OUT, old), ignore_errors=True)

with tempfile.TemporaryDirectory() as tmp:
    tarfile.open(fileobj=io.BytesIO(git("archive", REF, "frontend", text=False))).extractall(tmp, filter="data")
    shutil.copytree(os.path.join(tmp, "frontend"), OUT, dirs_exist_ok=True)
    subprocess.run(["npm", "pack", f"pyodide@{PYODIDE}"], cwd=tmp, check=True, capture_output=True)
    tarfile.open(os.path.join(tmp, f"pyodide-{PYODIDE}.tgz")).extractall(tmp, filter="data")
    os.makedirs(os.path.join(OUT, "engine"))
    for f in ("pyodide.js", "pyodide.asm.js", "pyodide.asm.wasm", "pyodide-lock.json", "python_stdlib.zip"):
        shutil.copyfile(os.path.join(tmp, "package", f), os.path.join(OUT, "engine", f))

shutil.copy(os.path.join(HERE, "config.js"), OUT)
for f in ("engine.js", "boot.py"):
    shutil.copy(os.path.join(HERE, f), os.path.join(OUT, "engine"))
names = [n for n in git("ls-tree", "--name-only", REF, "backend/").split() if n.endswith(".py")]
code = [{"file": os.path.basename(n), "code": git("show", f"{REF}:{n}")} for n in names]
with open(os.path.join(OUT, "engine", "backend.json"), "w", encoding="utf-8") as f:
    json.dump(code, f, ensure_ascii=False, indent=0)

page = os.path.join(OUT, "index.html")
html = open(page, encoding="utf-8").read()
assert '<meta name="viewport"' in html
with open(page, "w", encoding="utf-8") as f:
    f.write(html.replace('<meta name="viewport"', '<meta name="robots" content="noindex">\n  <meta name="viewport"', 1))
open(os.path.join(OUT, ".nojekyll"), "w").close()
print("Built from", git("rev-parse", "--short", REF).strip())
