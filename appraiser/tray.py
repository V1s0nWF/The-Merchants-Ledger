"""Notification-area (tray) icon: left-click opens the last trade search, right-click for league, sell price,
updates and Quit.

Plain user32/shell32 through ctypes on its own thread with its own message loop.
"""
import ctypes
import os
import threading
import webbrowser
from ctypes import wintypes as W
from pathlib import Path

from . import APP_NAME, store

user32 = ctypes.WinDLL("user32", use_last_error=True)
shell32 = ctypes.WinDLL("shell32", use_last_error=True)
kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)

LRESULT = ctypes.c_ssize_t
WNDPROC = ctypes.WINFUNCTYPE(LRESULT, W.HWND, W.UINT, W.WPARAM, W.LPARAM)
WM_APP, WM_CLOSE, WM_DESTROY, WM_COMMAND = 0x8000, 0x0010, 0x0002, 0x0111
WM_LBUTTONUP, WM_RBUTTONUP, WM_CONTEXTMENU = 0x0202, 0x0205, 0x007B
NIM_ADD, NIM_MODIFY, NIM_DELETE = 0, 1, 2
NIF_MESSAGE, NIF_ICON, NIF_TIP, NIF_INFO = 1, 2, 4, 0x10
TPM_RIGHTBUTTON, TPM_RETURNCMD, TPM_NONOTIFY = 0x2, 0x100, 0x80
MF_STRING, MF_SEPARATOR = 0, 0x800
CALLBACK = WM_APP + 7
ICON = Path(__file__).resolve().parent.parent / "assets" / "appraiser.ico"
MF_POPUP, MF_CHECKED, MF_GRAYED = 0x10, 0x8, 0x1
THRESHOLDS = (1, 3, 5, 10, 25, 50)


class WNDCLASSEXW(ctypes.Structure):
    _fields_ = [("cbSize", W.UINT), ("style", W.UINT), ("lpfnWndProc", WNDPROC), ("cbClsExtra", ctypes.c_int),
                ("cbWndExtra", ctypes.c_int), ("hInstance", W.HINSTANCE), ("hIcon", W.HICON), ("hCursor", W.HANDLE),
                ("hbrBackground", W.HBRUSH), ("lpszMenuName", W.LPCWSTR), ("lpszClassName", W.LPCWSTR),
                ("hIconSm", W.HICON)]


class NOTIFYICONDATAW(ctypes.Structure):
    _fields_ = [("cbSize", W.DWORD), ("hWnd", W.HWND), ("uID", W.UINT), ("uFlags", W.UINT),
                ("uCallbackMessage", W.UINT),
                ("hIcon", W.HICON), ("szTip", W.WCHAR * 128), ("dwState", W.DWORD), ("dwStateMask", W.DWORD),
                ("szInfo", W.WCHAR * 256), ("uVersion", W.UINT), ("szInfoTitle", W.WCHAR * 64),
                ("dwInfoFlags", W.DWORD), ("guidItem", ctypes.c_byte * 16), ("hBalloonIcon", W.HICON)]


user32.DefWindowProcW.argtypes = [W.HWND, W.UINT, W.WPARAM, W.LPARAM]
user32.DefWindowProcW.restype = LRESULT
user32.RegisterClassExW.argtypes = [ctypes.POINTER(WNDCLASSEXW)]
user32.CreateWindowExW.argtypes = [W.DWORD, W.LPCWSTR, W.LPCWSTR, W.DWORD, ctypes.c_int, ctypes.c_int, ctypes.c_int,
                                   ctypes.c_int, W.HWND, W.HMENU, W.HINSTANCE, W.LPVOID]
user32.CreateWindowExW.restype = W.HWND
user32.LoadImageW.argtypes = [W.HINSTANCE, W.LPCWSTR, W.UINT, ctypes.c_int, ctypes.c_int, W.UINT]
user32.LoadImageW.restype = W.HANDLE
user32.CreatePopupMenu.restype = W.HMENU
user32.AppendMenuW.argtypes = [W.HMENU, W.UINT, ctypes.c_size_t, W.LPCWSTR]
user32.TrackPopupMenu.argtypes = [W.HMENU, W.UINT, ctypes.c_int, ctypes.c_int, ctypes.c_int, W.HWND, W.LPVOID]
user32.DestroyMenu.argtypes = [W.HMENU]
user32.GetCursorPos.argtypes = [ctypes.POINTER(W.POINT)]
user32.SetForegroundWindow.argtypes = [W.HWND]
user32.PostMessageW.argtypes = [W.HWND, W.UINT, W.WPARAM, W.LPARAM]
user32.GetMessageW.argtypes = [ctypes.POINTER(W.MSG), W.HWND, W.UINT, W.UINT]
user32.TranslateMessage.argtypes = [ctypes.POINTER(W.MSG)]
user32.DispatchMessageW.argtypes = [ctypes.POINTER(W.MSG)]
user32.RegisterWindowMessageW.argtypes = [W.LPCWSTR]
user32.DestroyWindow.argtypes = [W.HWND]
shell32.Shell_NotifyIconW.argtypes = [W.DWORD, ctypes.POINTER(NOTIFYICONDATAW)]
kernel32.GetModuleHandleW.argtypes = [W.LPCWSTR]
kernel32.GetModuleHandleW.restype = W.HMODULE


class Tray:
    def __init__(self, app):
        self.app = app
        self.hwnd = None
        self._proc = WNDPROC(self._wndproc)  # keep a reference: Windows calls into it
        self._taskbar_created = user32.RegisterWindowMessageW("TaskbarCreated")

    def start(self):
        threading.Thread(target=self._run, name="tray", daemon=True).start()

    def stop(self):
        if self.hwnd:
            user32.PostMessageW(self.hwnd, WM_CLOSE, 0, 0)

    def notify(self, title, text):
        """A Windows notification from the tray icon (used for 'update ready')."""
        if not self.hwnd:
            return
        nid = self._nid(NIF_INFO)
        nid.szInfoTitle = title[:63]
        nid.szInfo = text[:255]
        shell32.Shell_NotifyIconW(NIM_MODIFY, ctypes.byref(nid))

    def _nid(self, flags):
        nid = NOTIFYICONDATAW()
        nid.cbSize = ctypes.sizeof(NOTIFYICONDATAW)
        nid.hWnd, nid.uID, nid.uFlags = self.hwnd, 1, flags
        return nid

    def _add(self):
        nid = self._nid(NIF_MESSAGE | NIF_ICON | NIF_TIP)
        nid.uCallbackMessage = CALLBACK
        nid.hIcon = self.icon
        nid.szTip = f"{APP_NAME}: hover an item in the game and press Ctrl+C"
        shell32.Shell_NotifyIconW(NIM_ADD, ctypes.byref(nid))

    def _run(self):
        try:
            hinst = kernel32.GetModuleHandleW(None)
            wc = WNDCLASSEXW()
            wc.cbSize = ctypes.sizeof(WNDCLASSEXW)
            wc.lpfnWndProc = self._proc
            wc.hInstance = hinst
            wc.lpszClassName = "PoE2AppraiserTray"
            user32.RegisterClassExW(ctypes.byref(wc))
            self.hwnd = user32.CreateWindowExW(0, "PoE2AppraiserTray", f"{APP_NAME} tray", 0, 0, 0, 0, 0, None, None,
                                               hinst, None)
            self.icon = user32.LoadImageW(None, str(ICON), 1, 0, 0, 0x10 | 0x40) if ICON.exists() else None
            self._add()
            msg = W.MSG()
            while user32.GetMessageW(ctypes.byref(msg), None, 0, 0) > 0:
                user32.TranslateMessage(ctypes.byref(msg))
                user32.DispatchMessageW(ctypes.byref(msg))
        except Exception as e:
            store.log_error("tray icon failed", e)

    def _menu(self):
        menu = user32.CreatePopupMenu()
        leagues, threshold = user32.CreatePopupMenu(), user32.CreatePopupMenu()
        for i, name in enumerate(self.app.leagues[:20]):
            user32.AppendMenuW(leagues, MF_STRING | (MF_CHECKED if name == self.app.league else 0), 100 + i, name)
        now = float(self.app.settings.get("sell_threshold_ex", 3))
        for i, ex in enumerate(THRESHOLDS):
            user32.AppendMenuW(threshold, MF_STRING | (MF_CHECKED if ex == now else 0), 200 + i, f"{ex} Exalted")
        user32.AppendMenuW(menu, MF_STRING, 7, "Settings\tCtrl+Space")
        user32.AppendMenuW(menu, MF_STRING | (0 if self.app.last_link else MF_GRAYED), 1, "Open the last trade search")
        user32.AppendMenuW(menu, MF_SEPARATOR, 0, None)
        user32.AppendMenuW(menu, MF_POPUP, leagues, f"League: {self.app.league or '...'}")
        user32.AppendMenuW(menu, MF_POPUP, threshold, f"Worth selling from: {now:g} Exalted")
        for cid, text in ((0, None), (3, "Check for updates"), (6, "Open the data folder"), (0, None),
                          (4, f"Quit {APP_NAME}")):
            user32.AppendMenuW(menu, MF_SEPARATOR if text is None else MF_STRING, cid, text)
        pt = W.POINT()
        user32.GetCursorPos(ctypes.byref(pt))
        user32.SetForegroundWindow(self.hwnd)  # so the menu closes when you click elsewhere
        cmd = user32.TrackPopupMenu(menu, TPM_RIGHTBUTTON | TPM_RETURNCMD | TPM_NONOTIFY, pt.x, pt.y, 0, self.hwnd,
                                    None)
        user32.DestroyMenu(menu)
        self._command(cmd)

    def _command(self, cmd):
        if cmd == 1 and self.app.last_link:
            webbrowser.open(self.app.last_link)
        elif 100 <= cmd < 100 + len(self.app.leagues):
            self.app.set_league(self.app.leagues[cmd - 100])
        elif 200 <= cmd < 200 + len(THRESHOLDS):
            self.app.set_setting("sell_threshold_ex", THRESHOLDS[cmd - 200])
        elif cmd == 7:
            self.app.ui.put(("settings", None))
        elif cmd == 6:
            store.ensure_dirs()
            os.startfile(str(store.HOME))
        elif cmd == 3 and getattr(self.app, "updater", None):
            threading.Thread(target=self.app.updater.check, kwargs={"manual": True}, daemon=True).start()
        elif cmd == 4:
            self.app.stop()

    def _wndproc(self, hwnd, msg, wparam, lparam):
        try:
            if msg == CALLBACK:
                event = lparam & 0xFFFF
                if event == WM_LBUTTONUP:
                    self._command(1)
                elif event in (WM_RBUTTONUP, WM_CONTEXTMENU):
                    self._menu()
                return 0
            if msg == self._taskbar_created:  # Explorer restarted: put the icon back
                self._add()
                return 0
            if msg == WM_CLOSE:
                shell32.Shell_NotifyIconW(NIM_DELETE, ctypes.byref(self._nid(0)))
                user32.DestroyWindow(hwnd)
                return 0
            if msg == WM_DESTROY:
                user32.PostQuitMessage(0)
                return 0
        except Exception as e:
            store.log_error("tray message failed", e)
        return user32.DefWindowProcW(hwnd, msg, wparam, lparam)
