"""Automatic updates: small, signed, file-by-file.

The publisher (tools/publish_update.py) uploads `manifest.json` (version + SHA-256 of every app file),
`manifest.sig` (Ed25519 signature) and the files. The app checks the signature with the public key it was
built with, downloads only files whose hash changed, verifies every hash, stages the new version in
`~/.poe2_appraiser/app/<version>`, and the launcher runs it from the next start. A copy that fails to
start is marked bad and the launcher falls back to the bundled code.
"""
import hashlib
import json
import os
import re
import shutil
import threading
import time
import urllib.error
from pathlib import Path

from . import APP_NAME, VERSION, ed25519, net, store

CODE = Path(os.environ.get("POE2_APPRAISER_CODE") or Path(__file__).resolve().parent.parent)
ALLOWED = re.compile(r"^(poe2_appraiser\.py|launcher\.py|update\.json|appraiser/[A-Za-z0-9_]+\.py"
                     r"|assets/[A-Za-z0-9_.-]+\.(ico|png))$")


def vtuple(v):
    return tuple(int(x) for x in re.findall(r"\d+", str(v))[:4])


def sha256(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def channel():
    try:
        return json.loads((CODE / "update.json").read_text("utf-8"))
    except (OSError, ValueError):
        return {}


def is_dev_checkout():
    """The publisher's own source folder never updates itself: it is the source."""
    return (CODE / "tools" / "publish_update.py").exists()


def check_manifest(raw, sig_hex, pubkey_hex):
    """Verify signature and shape; returns the manifest dict or raises ValueError."""
    if not ed25519.verify(bytes.fromhex(pubkey_hex), raw, bytes.fromhex(sig_hex.strip())):
        raise ValueError("signature doesn't match: update ignored")
    m = json.loads(raw)
    if not isinstance(m.get("files"), dict) or not m.get("version"):
        raise ValueError("manifest is malformed")
    for path, digest in m["files"].items():
        if not ALLOWED.match(path) or ".." in path or not re.fullmatch(r"[0-9a-f]{64}", str(digest)):
            raise ValueError(f"manifest lists a file it may not change: {path}")
    return m


class Updater:
    def __init__(self, app):
        self.app = app
        self.ch = channel()
        self.status = {"state": "off" if not self.enabled() else "idle", "current": VERSION}
        self._busy = threading.Lock()
        self._last = -1e9  # when we last asked GitHub (monotonic)

    def enabled(self):
        return bool(self.ch.get("url") and self.ch.get("pubkey")) and not is_dev_checkout()

    def why_off(self):
        if is_dev_checkout():
            return "This is the publisher's own copy: send updates with tools/publish_update.py."
        if not self.ch.get("url"):
            return "No update channel is set up in this build."
        return None

    def run(self):
        if not self.enabled():
            return
        if self.app._stop.wait(5):  # right after start, then every 3 hours
            return
        while True:
            self.check()
            if self.app._stop.wait(3 * 3600):
                return

    def _set(self, **kw):
        self.status = {**self.status, **kw}
        self.app.changed("update")

    def check(self, manual=False):
        if not self.enabled():
            if manual:
                self.app.toast(self.why_off() or "Updates are off.")
            return
        if not self._busy.acquire(blocking=False):
            return
        self._last = time.monotonic()
        try:
            self._set(state="checking", error=None)
            base = self.ch["url"].rstrip("/") + "/"
            bust = f"?t={int(time.time())}"
            raw = net.get_bytes(base + "manifest.json" + bust)
            sig = net.get_bytes(base + "manifest.sig" + bust).decode("ascii", "replace")
            m = check_manifest(raw, sig, self.ch["pubkey"])
            if vtuple(m["version"]) <= vtuple(VERSION):
                self._set(state="up-to-date", checked=time.time())
                if manual:
                    self.app.toast(f"You're up to date ({VERSION}).", "good")
                return
            target = store.HOME / "app" / m["version"]
            if (target / ".bad").exists():  # the launcher marked it: it crashed on start, so don't loop on it
                self._set(state="error",
                          error=f"Update {m['version']} didn't start on this PC; waiting for the next one.")
                return
            if self._staged(target, m):  # already downloaded on an earlier check: just waiting for a restart
                self._set(state="ready", version=m["version"], notes=m.get("notes", []))
                if manual:
                    self.app.toast(f"Update {m['version']} is ready: it's used from the next start.", "good")
                return
            self._set(state="downloading", version=m["version"])
            target = self._stage(base, m)
            (store.HOME / "app" / "current.json").write_text(json.dumps({"dir": target.name, "version": m["version"]}),
                                                             "utf-8")
            self._set(state="ready", version=m["version"], notes=m.get("notes", []))
            note = f"Update {m['version']} is downloaded: it starts the next time you open {APP_NAME}."
            self.app.toast(note, "good", True)
            tray = getattr(self.app, "tray", None)
            if tray:
                tray.notify(f"{APP_NAME} update ready", note)
        except (OSError, ValueError, urllib.error.URLError) as e:
            self._set(state="error", error=str(e))
            store.log_error(f"update check failed: {e}")
            if manual:
                self.app.toast(f"Update check failed: {e}", "error")
        finally:
            self._busy.release()

    @staticmethod
    def _staged(target, m):
        try:
            cur = json.loads((store.HOME / "app" / "current.json").read_text("utf-8"))
        except (OSError, ValueError):
            return False
        return (cur.get("dir") == target.name and (target / ".ok").exists() and not (target / ".bad").exists()
                and all((target / rel).is_file() and sha256(target / rel) == digest
                        for rel, digest in m["files"].items()))

    def _stage(self, base, m):
        root = store.HOME / "app"
        root.mkdir(parents=True, exist_ok=True)
        tmp = root / f"{m['version']}.partial"
        shutil.rmtree(tmp, ignore_errors=True)
        for rel, digest in m["files"].items():
            dest = tmp / rel
            dest.parent.mkdir(parents=True, exist_ok=True)
            mine = CODE / rel
            if mine.is_file() and sha256(mine) == digest:
                shutil.copyfile(mine, dest)  # unchanged: reuse our copy
                continue
            data = net.get_bytes(base + "files/" + rel)
            if hashlib.sha256(data).hexdigest() != digest:
                raise ValueError(f"{rel} doesn't match the signed manifest")
            dest.write_bytes(data)
        (tmp / ".ok").write_text(m["version"], "utf-8")
        final = root / m["version"]
        shutil.rmtree(final, ignore_errors=True)
        tmp.rename(final)
        for old in root.iterdir():  # keep the newest two versions
            if old.is_dir() and old != final and old.name != (CODE.name if CODE.parent == root else ""):
                if vtuple(old.name) < vtuple(m["version"]):
                    shutil.rmtree(old, ignore_errors=True)
        return final
