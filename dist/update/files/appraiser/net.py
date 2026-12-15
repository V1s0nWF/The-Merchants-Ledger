"""Small HTTP helpers: JSON downloads with a disk cache and per-host rate limits."""
import json
import math
import os
import threading
import time
import urllib.error
import urllib.request
from urllib.parse import urlparse

from . import VERSION, store

# who is asking, for the sites' admins: name, version and where to find the project (poe2scout asks for it)
UA = f"PoE2Appraiser/{VERSION} (+https://github.com/V1s0nWF/poe2-appraiser)"
_MIN_GAP = {"api.poe2scout.com": 2.0}   # poe2scout: at least 2 s between requests
_last = {}
_gap_lock = threading.Lock()
_backoff = {}  # host -> (until, strikes): the site said "too many requests" (HTTP 429)


class Busy(urllib.error.URLError):
    """A site asked us to slow down: its requests wait as long as it said, without asking it again meanwhile."""

    def __str__(self):
        return str(self.reason)


def _busy(host, seconds):
    site = host.removeprefix("api.") if host else "The site"
    return Busy(f"{site} asked the app to slow down: try again in {math.ceil(seconds)} s")


def _slow_down(host, retry_after):
    """Wait as long as the site says (Retry-After), else 5, 10, 20... seconds; never more than 10 minutes."""
    strikes = (_backoff.get(host) or (0, 0))[1] + 1
    try:
        wait = float(retry_after)
    except (TypeError, ValueError):
        wait = 5 * 2 ** (strikes - 1)
    wait = min(max(wait, 1), 600)
    _backoff[host] = (time.monotonic() + wait, strikes)
    return wait


def _wait_turn(host):
    gap = _MIN_GAP.get(host)
    if not gap:
        return
    with _gap_lock:
        now = time.monotonic()
        wait = _last.get(host, 0) + gap - now
        if wait > 0:
            time.sleep(wait)
        _last[host] = time.monotonic()


def get_bytes(url, headers=None, timeout=25):
    host = urlparse(url).hostname
    left = (_backoff.get(host) or (0, 0))[0] - time.monotonic()
    if left > 0:  # still asked to wait: don't ask again yet
        raise _busy(host, left)
    _wait_turn(host)
    req = urllib.request.Request(url, headers={"User-Agent": UA, "Accept-Encoding": "identity", **(headers or {})})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            data = r.read()
    except urllib.error.HTTPError as e:
        e.close()  # the error still carries its status code
        if e.code in (429, 509):  # too many requests; 509: too many connections from one address
            raise _busy(host, _slow_down(host, e.headers.get("Retry-After"))) from e
        raise
    _backoff.pop(host, None)  # it answered: earlier strikes are forgotten
    return data


def get_json(url, headers=None, timeout=25):
    return json.loads(get_bytes(url, headers, timeout).decode("utf-8", "replace"), strict=False)


def cached_json(url, name, max_age, headers=None, version=None, timeout=60):
    """Return (data, fetched_at). Uses the cache while fresh; falls back to a stale copy if the download fails.
    version, when given, says which version of the data the source has now (a small request): a stale copy of that
    same version is kept and counted as fresh again instead of downloading it all again."""
    path = store.CACHE / name
    mark = path.with_name(name + ".version")
    try:
        age = time.time() - path.stat().st_mtime
    except OSError:
        age = None
    if age is not None and age < max_age:
        try:
            return json.loads(path.read_text("utf-8"), strict=False), path.stat().st_mtime
        except ValueError:
            pass
    current = None
    if version:
        try:
            current = version()
        except (OSError, ValueError, KeyError, TypeError, urllib.error.URLError):
            current = None  # can't tell: download as usual
    if age is not None and current:
        try:
            if mark.read_text("utf-8") == current:
                data = json.loads(path.read_text("utf-8"), strict=False)
                os.utime(path)  # unchanged at the source: fresh for another max_age
                return data, time.time()
        except (OSError, ValueError):
            pass
    try:
        raw = get_bytes(url, headers, timeout=timeout)
        data = json.loads(raw.decode("utf-8", "replace"), strict=False)
        store.ensure_dirs()
        tmp = path.with_name(name + ".tmp")
        tmp.write_bytes(raw)
        tmp.replace(path)
        if current:
            mark.write_text(current, "utf-8")
        return data, time.time()
    except (OSError, ValueError, urllib.error.URLError) as e:
        if age is not None:
            store.log_error(f"download failed, using cached {name}: {e}")
            return json.loads(path.read_text("utf-8"), strict=False), path.stat().st_mtime
        raise
