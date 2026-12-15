"""Send an update to everyone who has the app.

Signs the current code with your private key and writes only what the apps need: `dist/update/manifest.json`,
`manifest.sig` and `files/...`. Apps download just the files whose hash changed.

    py -3 tools/publish_update.py                       # sign, write dist/update, commit and push it
    py -3 tools/publish_update.py --url https://...     # set where apps look for updates (rebuild the app once after)
    py -3 tools/publish_update.py --notes "Fixed X"     # what's new (repeat --notes for more lines)

The private key lives in ~/.poe2_appraiser_dev/update_signing_key. Never share or commit it: anyone with it
could send code to every player's PC. If it's lost, make a new one and publish a new build.
"""
import argparse
import datetime as dt
import hashlib
import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from appraiser import APP_NAME, VERSION, WHATS_NEW, ed25519  # noqa: E402

KEY = Path.home() / ".poe2_appraiser_dev" / "update_signing_key"
PATTERNS = ["poe2_appraiser.py", "launcher.py", "update.json", "appraiser/*.py", "assets/*"]
# GGG's rules: a tool never presses keys or moves the mouse in the game. Builds and updates refuse any file that could.
PERSONAL = set()
INPUT_APIS = ("SendInput", "keybd_event", "mouse_event", "SetCursorPos")


def drives_the_game(path):
    """The input-sending Windows calls a shipped file uses, if any (there must be none)."""
    try:
        text = Path(path).read_text("utf-8")
    except (UnicodeDecodeError, OSError):
        return []
    return [api for api in INPUT_APIS if api in text]


def signing_key():
    if KEY.exists():
        return bytes.fromhex(KEY.read_text().strip())
    KEY.parent.mkdir(parents=True, exist_ok=True)
    seed = os.urandom(32)
    KEY.write_text(seed.hex())
    print(f"Made a new signing key: {KEY} (keep it private, back it up)")
    return seed


def app_files():
    for pat in PATTERNS:
        for p in sorted(ROOT.glob(pat)):
            rel = p.relative_to(ROOT).as_posix()
            if p.is_file() and not p.name.endswith((".pyc", ".bak", ".tmp")) and rel not in PERSONAL:
                yield rel


def main():
    ap = argparse.ArgumentParser(description=f"Publish a signed {APP_NAME} update")
    ap.add_argument("--url", help="base URL where dist/update is served (sets update.json)")
    ap.add_argument("--notes", action="append", help="what's new (default: WHATS_NEW)")
    ap.add_argument("--no-push", action="store_true", help="don't git-push dist/update")
    args = ap.parse_args()

    seed = signing_key()
    pub = ed25519.public_key(seed).hex()
    ch_path = ROOT / "update.json"
    ch = json.loads(ch_path.read_text("utf-8")) if ch_path.exists() else {}
    changed = False
    if ch.get("pubkey") != pub:
        ch["pubkey"], changed = pub, True
        print("update.json now carries your public key: rebuild the app (tools/build_app.py) before sharing it.")
    if args.url:
        ch["url"], changed = args.url.rstrip("/") + "/", True
    if changed:
        ch_path.write_text(json.dumps(ch, indent=1) + "\n", "utf-8")
    if not ch.get("url"):
        print("No update URL yet: run again with --url once you know where dist/update will be served.")

    bad = {rel: apis for rel in app_files() if (apis := drives_the_game(ROOT / rel))}
    if bad:
        sys.exit(f"Not published: these files could press keys or move the mouse in the game: {bad}")
    out = ROOT / "dist" / "update"
    shutil.rmtree(out / "files", ignore_errors=True)
    files = {}
    for rel in app_files():
        dest = out / "files" / rel
        dest.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(ROOT / rel, dest)
        files[rel] = hashlib.sha256((ROOT / rel).read_bytes()).hexdigest()
    manifest = {"version": VERSION, "published": dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds"),
                "notes": args.notes or WHATS_NEW, "files": files}
    raw = json.dumps(manifest, indent=1, sort_keys=True).encode("utf-8")
    (out / "manifest.json").write_bytes(raw)
    (out / "manifest.sig").write_text(ed25519.sign(seed, raw).hex(), "ascii")
    print(f"Signed update {VERSION}: {len(files)} files in {out}")

    if (ROOT / ".git").exists() and not args.no_push:
        git = ["git", "-C", str(ROOT)]
        subprocess.run(git + ["add", "dist/update", "update.json"], check=True)
        if subprocess.run(git + ["diff", "--cached", "--quiet", "--", "dist/update", "update.json"]).returncode:
            subprocess.run(git + ["commit", "-m", f"Update {VERSION}", "--", "dist/update", "update.json"], check=True)
            for rel, digest in files.items():   # .gitattributes keeps dist/update byte-exact; make sure of it
                blob = subprocess.run(git + ["show", f"HEAD:dist/update/files/{rel}"], capture_output=True,
                                      check=True).stdout
                if hashlib.sha256(blob).hexdigest() != digest:
                    sys.exit(f"Not pushed: git changed {rel} (line endings?). Fix it before publishing.")
            subprocess.run(git + ["push", "origin", "main"], check=True)
            print("Pushed: apps pick it up within a few hours, or at once from Check for updates.")
        else:
            print("Nothing changed since the last update.")
    else:
        print("Upload the contents of dist/update to your update URL.")

if __name__ == "__main__":
    main()
