"""Starts The Merchant's Ledger from the newest verified update, or from the copy it shipped with.

This is the program the packaged app (The Merchants Ledger.exe; PoE2 Appraiser.exe before 0.5.2) runs. Updates
live in ~/.poe2_appraiser/app/<version> and carry a `.ok` marker written only after every file matched the signed
manifest. If an update crashes while starting, it is marked `.bad` and the bundled copy starts instead.
"""
import json
import os
import subprocess
import sys
import traceback
from pathlib import Path


def pick_code():
    frozen = getattr(sys, "frozen", False)
    base = Path(sys.executable).parent if frozen else Path(__file__).resolve().parent
    bundled = base / "app" if (base / "app" / "poe2_appraiser.py").exists() else base
    home = Path(os.environ.get("POE2_APPRAISER_HOME") or Path.home() / ".poe2_appraiser")
    try:
        cur = json.loads((home / "app" / "current.json").read_text("utf-8"))
        cand = home / "app" / cur["dir"]
        if (cand / ".ok").exists() and (cand / "poe2_appraiser.py").exists() and not (cand / ".bad").exists():
            return cand, bundled
    except (OSError, ValueError, KeyError, TypeError):
        pass
    return bundled, bundled


def main():
    code, bundled = pick_code()
    sys.path.insert(0, str(code))
    os.environ["POE2_APPRAISER_CODE"] = str(code)
    try:
        import poe2_appraiser as entry
        entry.main()
    except SystemExit:
        raise
    except Exception:
        if code != bundled:  # a bad update: remember it and start the copy we shipped with
            (code / ".bad").write_text(traceback.format_exc(), "utf-8")
            args = ([sys.executable] if getattr(sys, "frozen", False)
                    else [sys.executable, str(Path(__file__).resolve())])
            subprocess.Popen(args + sys.argv[1:], close_fds=True)
            return
        raise


if __name__ == "__main__":
    main()
