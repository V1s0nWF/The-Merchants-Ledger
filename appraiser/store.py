"""Where the app keeps its settings and caches, and safe saving."""
import json
import os
import shutil
import threading
import time
import traceback
from pathlib import Path

HOME = Path(os.environ.get("POE2_APPRAISER_HOME") or Path.home() / ".poe2_appraiser")
CACHE = HOME / "cache"
_lock = threading.RLock()


def ensure_dirs():
    CACHE.mkdir(parents=True, exist_ok=True)


def load(name, default):
    """Read HOME/name; a damaged file is moved aside and the backup (or default) is used."""
    path = HOME / name
    with _lock:
        for candidate in (path, path.with_name(path.name + ".bak")):
            try:
                return json.loads(candidate.read_text("utf-8"))
            except FileNotFoundError:
                continue
            except (ValueError, OSError) as e:
                log_error(f"{candidate.name} unreadable ({e}); kept as .bad file")
                try:
                    candidate.replace(candidate.with_name(f"{candidate.name}.bad-{int(time.time())}"))
                except OSError:
                    pass
        return default


def save(name, data):
    """Atomic write; the previous version is copied to name.bak (never moved, so a crash can't lose both)."""
    path = HOME / name
    text = json.dumps(data, indent=1, ensure_ascii=False, sort_keys=True)
    with _lock:
        ensure_dirs()
        try:
            if path.read_text("utf-8") == text:
                return
            shutil.copyfile(path, path.with_name(path.name + ".bak"))
        except FileNotFoundError:
            pass
        tmp = path.with_name(path.name + ".tmp")
        tmp.write_text(text, "utf-8")
        os.replace(tmp, path)


def log_error(msg, exc=None):
    """Append to errors.log (trimmed to ~100 KB) so 'it glitched' reports have evidence."""
    try:
        ensure_dirs()
        path = HOME / "errors.log"
        line = time.strftime("%Y-%m-%d %H:%M:%S ") + msg
        if exc is not None:
            line += "\n" + "".join(traceback.format_exception(exc))
        with _lock:
            old = path.read_text("utf-8", errors="replace")[-90_000:] if path.exists() else ""
            path.write_text(old + line.rstrip() + "\n", "utf-8")
    except OSError:
        pass
