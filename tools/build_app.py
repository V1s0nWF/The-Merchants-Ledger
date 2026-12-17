"""Build the stand-alone app: dist/The Merchants Ledger/The Merchants Ledger.exe (+ a zip to share).

Python itself is bundled (PyInstaller, used only here), so players don't need Python. The app's own code is
shipped as plain files in `app/` next to the exe, not frozen, so signed updates can replace it later.

    py -3 tools/build_app.py   (makes a build venv with PyInstaller in build/venv the first time)
"""
import modulefinder
import shutil
import subprocess
import sys
import venv
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from appraiser import APP_NAME, VERSION  # noqa: E402

BUILD = ROOT / "build"
VENV = BUILD / "venv"
NAME = APP_NAME.replace("'", "")             # file names without the apostrophe: "The Merchants Ledger.exe"
# Standard library the app uses today plus common modules future updates may need (updates can't add modules).
EXTRA = ["email", "html", "http", "json", "urllib", "xml", "tkinter", "ctypes", "concurrent", "encodings", "asyncio",
         "sqlite3", "zipfile", "tarfile", "csv", "decimal", "fractions", "random", "secrets", "hmac", "base64",
         "statistics", "difflib", "heapq", "bisect", "textwrap", "calendar", "uuid", "winreg", "lzma", "gzip", "bz2",
         "zlib", "ssl", "socket", "selectors", "dataclasses", "enum", "typing", "logging", "pprint", "tomllib",
         "ipaddress",
         "webbrowser", "mimetypes", "shutil", "tempfile", "glob", "fnmatch", "unicodedata", "platform", "copy"]


def stdlib_used():
    """Every module the app imports (modulefinder follows into appraiser/, including imports inside functions)."""
    finder = modulefinder.ModuleFinder(path=[str(ROOT)] + sys.path)
    finder.run_script(str(ROOT / "poe2_appraiser.py"))
    mods = set(finder.modules) | set(EXTRA)
    own = ("appraiser", "poe2_appraiser", "__main__", "tests", "tools", "launcher")
    return sorted(m for m in mods if not m.startswith(own))


def main():
    if not (VENV / "Scripts" / "python.exe").exists():
        print("Making the build environment (PyInstaller)...")
        venv.create(VENV, with_pip=True)
        subprocess.run([str(VENV / "Scripts" / "python.exe"), "-m", "pip", "install", "-q", "pyinstaller"], check=True)
    if not (ROOT / "assets" / "appraiser.ico").exists():
        subprocess.run([sys.executable, str(ROOT / "tools" / "make_icon.py")], check=True)
    hidden = []
    for m in stdlib_used():
        hidden += ["--hidden-import", m]
    out = ROOT / "dist"
    cmd = [str(VENV / "Scripts" / "python.exe"), "-m", "PyInstaller", "--noconfirm", "--clean", "--windowed",
           "--name", NAME, "--icon", str(ROOT / "assets" / "appraiser.ico"), "--distpath", str(out),
           "--workpath", str(BUILD / "work"), "--specpath", str(BUILD), "--exclude-module", "appraiser",
           "--exclude-module", "poe2_appraiser", "--collect-submodules", "encodings", *hidden,
           str(ROOT / "launcher.py")]
    subprocess.run(cmd, check=True)
    app_dir = out / NAME / "app"
    shutil.rmtree(app_dir, ignore_errors=True)
    for rel in ["poe2_appraiser.py", "launcher.py", "update.json", "README.md", "LICENSE"]:
        if (ROOT / rel).exists():
            app_dir.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(ROOT / rel, app_dir / rel)
    for d in ["appraiser", "assets"]:
        shutil.copytree(ROOT / d, app_dir / d, ignore=shutil.ignore_patterns("__pycache__", "*.pyc"))
    from publish_update import drives_the_game
    bad = {str(f.relative_to(app_dir)): apis for f in app_dir.rglob("*")
           if f.is_file() and (apis := drives_the_game(f))}
    if bad:
        raise SystemExit(f"Not built: these files could press keys or move the mouse in the game: {bad}")
    zip_path = out / f"{NAME.replace(' ', '')}-{VERSION}-windows.zip"
    with zipfile.ZipFile(zip_path, "w", zipfile.ZIP_DEFLATED) as z:
        for f in (out / NAME).rglob("*"):
            z.write(f, Path(NAME) / f.relative_to(out / NAME))
    print(f"Built {out / NAME / (NAME + '.exe')}\nShare: {zip_path} ({zip_path.stat().st_size // 1_000_000} MB)")


if __name__ == "__main__":
    main()
