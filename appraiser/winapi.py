"""The few Windows calls the overlay needs, through ctypes (no extra packages).

- Hotkeys are registered only while the game (or the app's own window) is in front,
  so the keys work normally everywhere else.
- The clipboard is read once when the player copies in the game (Windows tells us,
  no polling) or presses one of the app's keys. Nothing is ever sent to the game.
"""
import ctypes
import os
import time

GAME_TITLE = "Path of Exile 2"
WM_HOTKEY, WM_CLIPBOARDUPDATE = 0x0312, 0x031D
MOD_NOREPEAT = 0x4000
LAYERED, TRANSPARENT, NOACTIVATE, TOOLWINDOW = 0x80000, 0x20, 0x08000000, 0x80
WM_OPEN_PANEL = 0x8001                              # WM_APP + 1: a second start asks the running app to show itself
LISTENER = "PoE2 Appraiser listener"                    # the title of the hidden window that hears copies and that ask


class Windows:
    def __init__(self):
        from ctypes import wintypes as w
        self.w = w
        self.user = ctypes.WinDLL("user32", use_last_error=True)
        self.kernel = ctypes.WinDLL("kernel32", use_last_error=True)
        long_ptr = ctypes.c_ssize_t
        u, k = self.user, self.kernel
        u.GetForegroundWindow.restype = w.HWND
        u.GetWindowTextW.argtypes = [w.HWND, w.LPWSTR, ctypes.c_int]
        u.GetAncestor.argtypes, u.GetAncestor.restype = [w.HWND, w.UINT], w.HWND
        self.get_long = getattr(u, "GetWindowLongPtrW", u.GetWindowLongW)
        self.set_long = getattr(u, "SetWindowLongPtrW", u.SetWindowLongW)
        self.get_long.argtypes, self.get_long.restype = [w.HWND, ctypes.c_int], long_ptr
        self.set_long.argtypes, self.set_long.restype = [w.HWND, ctypes.c_int, long_ptr], long_ptr
        u.RegisterHotKey.argtypes = [w.HWND, ctypes.c_int, w.UINT, w.UINT]
        u.UnregisterHotKey.argtypes = [w.HWND, ctypes.c_int]
        u.PeekMessageW.argtypes = [ctypes.POINTER(w.MSG), w.HWND, w.UINT, w.UINT, w.UINT]
        u.OpenClipboard.argtypes = [w.HWND]
        u.GetClipboardData.argtypes, u.GetClipboardData.restype = [w.UINT], w.HANDLE
        u.CreateWindowExW.argtypes = [w.DWORD, w.LPCWSTR, w.LPCWSTR, w.DWORD, ctypes.c_int, ctypes.c_int,
                                      ctypes.c_int, ctypes.c_int, w.HWND, w.HMENU, w.HINSTANCE, w.LPVOID]
        u.CreateWindowExW.restype = w.HWND
        u.AddClipboardFormatListener.argtypes = [w.HWND]
        u.RemoveClipboardFormatListener.argtypes = [w.HWND]
        u.DestroyWindow.argtypes = [w.HWND]
        u.SetForegroundWindow.argtypes = [w.HWND]
        u.IsWindow.argtypes = [w.HWND]
        u.GetWindowThreadProcessId.argtypes = [w.HWND, ctypes.POINTER(w.DWORD)]
        u.GetCursorPos.argtypes = [ctypes.POINTER(w.POINT)]
        u.SetLayeredWindowAttributes.argtypes = [w.HWND, w.DWORD, ctypes.c_ubyte, w.DWORD]
        k.GlobalLock.argtypes, k.GlobalLock.restype = [w.HANDLE], w.LPVOID
        k.GlobalUnlock.argtypes = [w.HANDLE]

    def sharp_text(self):
        """Per-monitor DPI awareness: sizes are real pixels on every monitor, so text stays sharp."""
        try:
            ctypes.WinDLL("shcore").SetProcessDpiAwareness(2)
        except (OSError, AttributeError):
            self.user.SetProcessDPIAware()

    # --- windows
    def foreground(self):
        return self.user.GetForegroundWindow() or 0

    def is_game(self, hwnd):
        if not hwnd:
            return False
        title = ctypes.create_unicode_buffer(200)
        self.user.GetWindowTextW(hwnd, title, 200)
        return title.value.strip() == GAME_TITLE

    def is_own(self, hwnd):
        """Is this one of the app's own windows?"""
        if not hwnd:
            return False
        pid = self.w.DWORD()
        self.user.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
        return pid.value == os.getpid()

    def root(self, window_id):
        return self.user.GetAncestor(window_id, 2) or window_id

    def catch_clicks(self, window_id):
        """Clicks land on the window (to drag it), but it still never takes focus from the game."""
        hwnd = self.root(window_id)
        style = self.get_long(hwnd, -20)
        wanted = (style | LAYERED | TOOLWINDOW | NOACTIVATE) & ~TRANSPARENT
        if wanted != style:
            self.set_long(hwnd, -20, wanted)

    def allow_focus(self, window_id):
        """Let the window take the keyboard (to type values in); catch_clicks makes it click-only again."""
        hwnd = self.root(window_id)
        self.set_long(hwnd, -20, (self.get_long(hwnd, -20) | LAYERED | TOOLWINDOW) & ~(NOACTIVATE | TRANSPARENT))

    def set_layered(self, window_id, alpha, key=None):
        """Opacity (0-1) and an optional see-through colour ('#rrggbb'), set straight through Windows: Tk's own -alpha
        rewrites the window's style, which would undo click handling on every frame of a fade."""
        flags, ref = 0x2, 0                              # LWA_ALPHA
        if key:
            r, g, b = int(key[1:3], 16), int(key[3:5], 16), int(key[5:7], 16)
            flags, ref = flags | 0x1, r | g << 8 | b << 16  # LWA_COLORKEY
        self.user.SetLayeredWindowAttributes(self.root(window_id), ref, max(0, min(255, int(alpha * 255))), flags)

    def window_colors(self, window_id, caption, border):
        """Windows 11: the title bar and border in the app's own colours (ignored on older Windows)."""
        hwnd = self.root(window_id)
        for attr, hexcol in ((35, caption), (34, border)):
            r, g, b = int(hexcol[1:3], 16), int(hexcol[3:5], 16), int(hexcol[5:7], 16)
            try:
                colour = ctypes.c_int(r | g << 8 | b << 16)
                ctypes.WinDLL("dwmapi").DwmSetWindowAttribute(hwnd, attr, ctypes.byref(colour), 4)
            except (OSError, AttributeError):
                pass

    def dark_title(self, window_id):
        """A dark title bar (Windows 10 20H1+/11), to match the dark window."""
        try:
            ctypes.WinDLL("dwmapi").DwmSetWindowAttribute(self.root(window_id), 20, ctypes.byref(ctypes.c_int(1)), 4)
        except (OSError, AttributeError):
            pass

    def cursor(self):
        """Where the mouse is, in screen pixels, or None. Just the pointer's position, nothing of the game."""
        point = self.w.POINT()
        return (point.x, point.y) if self.user.GetCursorPos(ctypes.byref(point)) else None

    def work_area(self, x, y):
        """(left, top, right, bottom) of the usable area (no taskbar) of the monitor at a point, or the nearest one:
        so the pop-up opens on the screen the game is on, whatever its size or where it sits."""
        w = self.w

        class MonitorInfo(ctypes.Structure):
            _fields_ = [("cbSize", w.DWORD), ("rcMonitor", w.RECT), ("rcWork", w.RECT), ("dwFlags", w.DWORD)]
        self.user.MonitorFromPoint.argtypes, self.user.MonitorFromPoint.restype = [w.POINT, w.DWORD], w.HANDLE
        self.user.GetMonitorInfoW.argtypes = [w.HANDLE, ctypes.POINTER(MonitorInfo)]
        info = MonitorInfo()
        info.cbSize = ctypes.sizeof(MonitorInfo)
        monitor = self.user.MonitorFromPoint(w.POINT(x, y), 2)          # MONITOR_DEFAULTTONEAREST
        if not (monitor and self.user.GetMonitorInfoW(monitor, ctypes.byref(info))):
            return None
        r = info.rcWork
        return r.left, r.top, r.right, r.bottom

    def focus(self, hwnd):
        """Hand focus back to a window (the game) when the panel closes. No keys are sent."""
        if hwnd and self.user.IsWindow(hwnd):
            self.user.SetForegroundWindow(hwnd)

    # --- clipboard
    def clipboard(self):
        for _ in range(5):
            if self.user.OpenClipboard(None):
                break
            time.sleep(0.02)
        else:
            return ""
        try:
            handle = self.user.GetClipboardData(13)      # plain Unicode text
            pointer = self.kernel.GlobalLock(handle) if handle else None
            if not pointer:
                return ""
            try:
                return ctypes.wstring_at(pointer)
            finally:
                self.kernel.GlobalUnlock(handle)
        finally:
            self.user.CloseClipboard()

    def listen_clipboard(self):
        """A hidden message-only window that Windows tells about each copy. Returns it, or None."""
        hwnd = self.user.CreateWindowExW(0, "STATIC", LISTENER, 0, 0, 0, 0, 0, self.w.HWND(-3), None, None, None)
        if hwnd and self.user.AddClipboardFormatListener(hwnd):
            return hwnd
        if hwnd:
            self.user.DestroyWindow(hwnd)
        return None

    def stop_listening(self, hwnd):
        if hwnd:
            self.user.RemoveClipboardFormatListener(hwnd)
            self.user.DestroyWindow(hwnd)

    # --- keys
    def messages(self, msg):
        """Messages waiting for this thread: (message, wParam) pairs."""
        while self.user.PeekMessageW(ctypes.byref(msg), None, 0, 0, 1):
            yield msg.message, int(msg.wParam or 0)


RUN_KEY = r"Software\Microsoft\Windows\CurrentVersion\Run"
RUN_NAME = "PoE2 Appraiser"


def autostart_command(frozen, executable, script):
    """What Windows should run at sign-in: the app's exe, or pythonw with this script when run from source."""
    if frozen:
        return '"%s"' % executable
    pythonw = os.path.join(os.path.dirname(executable), "pythonw.exe")
    return '"%s" "%s"' % (pythonw, script)


def starts_with_windows():
    import winreg
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, RUN_KEY) as key:
            winreg.QueryValueEx(key, RUN_NAME)
        return True
    except OSError:
        return False


def set_start_with_windows(on, command):
    """Add the app to (or remove it from) this Windows user's sign-in programs."""
    import winreg
    with winreg.OpenKey(winreg.HKEY_CURRENT_USER, RUN_KEY, 0, winreg.KEY_SET_VALUE) as key:
        if on:
            winreg.SetValueEx(key, RUN_NAME, 0, winreg.REG_SZ, command)
        else:
            try:
                winreg.DeleteValue(key, RUN_NAME)
            except FileNotFoundError:
                pass


HELD = []                                            # the single-instance mutex, kept open while we run


def ask_running_to_open():
    """Another copy is running: ask it to open its panel. True if it was there to ask."""
    from ctypes import wintypes as w
    user = ctypes.WinDLL("user32", use_last_error=True)
    user.FindWindowExW.argtypes = [w.HWND, w.HWND, w.LPCWSTR, w.LPCWSTR]
    user.FindWindowExW.restype = w.HWND
    user.PostMessageW.argtypes = [w.HWND, w.UINT, w.WPARAM, w.LPARAM]
    hwnd = user.FindWindowExW(w.HWND(-3), None, "STATIC", LISTENER)   # among message-only windows
    return bool(hwnd and user.PostMessageW(hwnd, WM_OPEN_PANEL, 0, 0))


def message_box(text, title="The Merchant's Ledger"):
    """A plain Windows message, for when there's no console window to print to."""
    try:
        ctypes.WinDLL("user32").MessageBoxW(None, text, title, 0x40)
    except (OSError, AttributeError):
        pass


def single_instance(name="Local\\PoE2Appraiser"):
    """False if another copy of the app is already running in this Windows session."""
    kernel = ctypes.WinDLL("kernel32", use_last_error=True)
    kernel.CreateMutexW.argtypes = [ctypes.c_void_p, ctypes.c_bool, ctypes.c_wchar_p]
    kernel.CreateMutexW.restype = ctypes.c_void_p
    kernel.CloseHandle.argtypes = [ctypes.c_void_p]
    handle = kernel.CreateMutexW(None, False, name)
    if not handle:
        return True                                  # can't tell, so don't stand in the way
    if ctypes.get_last_error() == 183:               # ERROR_ALREADY_EXISTS
        kernel.CloseHandle(handle)
        return False
    HELD.append(handle)
    return True


def watch(win, stop, wanted_keys, where, on_key, on_copy, on_taken=None):
    """Own the player's keys while where(foreground window) says 'game' or 'own', and report copies.

    wanted_keys() -> {action: (mods, virtual key)}. on_key(action) for a key press;
    on_copy() when the clipboard changed while the game was in front.
    """
    msg, owned, current = win.w.MSG(), {}, None
    listener = win.listen_clipboard()

    def release():
        for n in owned:
            win.user.UnregisterHotKey(None, n)
        owned.clear()

    try:
        while not stop.is_set():
            place = where(win.foreground())
            keys = wanted_keys()
            if place and keys != current:
                release()
                taken = []
                for n, (action, (mods, vk)) in enumerate(sorted(keys.items()), 1):
                    if win.user.RegisterHotKey(None, n, mods | MOD_NOREPEAT, vk):
                        owned[n] = action
                    else:
                        taken.append(action)
                current = keys
                if taken and on_taken:
                    on_taken(taken)
            elif not place and current is not None:
                release()
                current = None
            for message, wparam in win.messages(msg):
                try:
                    if message == WM_HOTKEY and wparam in owned:
                        on_key(owned[wparam])
                    elif message == WM_CLIPBOARDUPDATE and place == "game":
                        on_copy()
                    elif message == WM_OPEN_PANEL:
                        on_key("open")
                except Exception as error:                # a bad item must never stop the keys working
                    from . import store
                    store.log_error("handling a copy failed", error)
            stop.wait(0.05)
    finally:
        release()
        win.stop_listening(listener)
