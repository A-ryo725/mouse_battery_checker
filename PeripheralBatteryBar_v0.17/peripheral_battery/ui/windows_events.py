from __future__ import annotations

import ctypes
import sys
from ctypes import wintypes

from PySide6.QtCore import QThread, Signal


class WindowsEventMonitor(QThread):
    """Event-driven Windows input/window-state monitor.

    This thread only OBSERVES mouse and WinEvent notifications. It never
    injects, blocks, grabs, or modifies input. Returning CallNextHookEx from
    the low-level mouse callback leaves mouse handling to Windows/other apps.

    Compared with the old 16 ms GetAsyncKeyState loop, this sleeps inside the
    Windows message queue until an actual mouse/window event occurs.
    """

    mouse_button = Signal(str, bool, int, int)  # button, down, x, y
    window_state_changed = Signal()
    monitor_ready = Signal(bool)  # win_event_hook_ok
    mouse_hook_state = Signal(bool, bool)  # active, hook_ok

    WM_APP_MOUSE_HOOK = 0x8000 + 1

    def __init__(self, parent=None):
        super().__init__(parent)
        # The low-level mouse hook is installed only while it is wanted (popup
        # or menu open) unless the user opted into the always-on behaviour.
        self._want_mouse = False
        self._stop_requested = False
        self._thread_id = 0
        self._mouse_hook = None
        self._win_hooks: list[int] = []
        self._mouse_proc_ref = None
        self._win_event_proc_ref = None

    def set_mouse_hook(self, wanted: bool) -> None:
        """Ask the hook thread to install/remove the WH_MOUSE_LL hook."""
        if sys.platform != "win32":
            return
        self._want_mouse = bool(wanted)
        thread_id = int(self._thread_id or 0)
        if thread_id:
            try:
                ctypes.windll.user32.PostThreadMessageW(thread_id, self.WM_APP_MOUSE_HOOK, 0, 0)
            except Exception:
                pass

    def stop(self) -> None:
        if sys.platform != "win32":
            return
        self._stop_requested = True
        thread_id = int(self._thread_id or 0)
        if thread_id:
            try:
                ctypes.windll.user32.PostThreadMessageW(thread_id, 0x0012, 0, 0)  # WM_QUIT
            except Exception:
                pass

    def run(self) -> None:
        if sys.platform != "win32":
            self.monitor_ready.emit(False)
            return

        user32 = ctypes.windll.user32
        kernel32 = ctypes.windll.kernel32

        WH_MOUSE_LL = 14
        WM_LBUTTONDOWN = 0x0201
        WM_LBUTTONUP = 0x0202
        WM_RBUTTONDOWN = 0x0204
        WM_RBUTTONUP = 0x0205

        EVENT_SYSTEM_FOREGROUND = 0x0003
        EVENT_SYSTEM_MINIMIZESTART = 0x0016
        EVENT_SYSTEM_MINIMIZEEND = 0x0017
        EVENT_OBJECT_LOCATIONCHANGE = 0x800B
        OBJID_WINDOW = 0x00000000
        WINEVENT_OUTOFCONTEXT = 0x0000
        WINEVENT_SKIPOWNPROCESS = 0x0002

        class POINT(ctypes.Structure):
            _fields_ = [("x", wintypes.LONG), ("y", wintypes.LONG)]

        class MSLLHOOKSTRUCT(ctypes.Structure):
            _fields_ = [
                ("pt", POINT),
                ("mouseData", wintypes.DWORD),
                ("flags", wintypes.DWORD),
                ("time", wintypes.DWORD),
                ("dwExtraInfo", ctypes.c_size_t),
            ]

        class MSG(ctypes.Structure):
            _fields_ = [
                ("hwnd", wintypes.HWND),
                ("message", wintypes.UINT),
                ("wParam", wintypes.WPARAM),
                ("lParam", wintypes.LPARAM),
                ("time", wintypes.DWORD),
                ("pt", POINT),
            ]

        LRESULT = wintypes.LPARAM
        MouseProc = ctypes.WINFUNCTYPE(LRESULT, ctypes.c_int, wintypes.WPARAM, wintypes.LPARAM)
        WinEventProc = ctypes.WINFUNCTYPE(
            None,
            wintypes.HANDLE,
            wintypes.DWORD,
            wintypes.HWND,
            wintypes.LONG,
            wintypes.LONG,
            wintypes.DWORD,
            wintypes.DWORD,
        )

        user32.SetWindowsHookExW.argtypes = [ctypes.c_int, MouseProc, wintypes.HINSTANCE, wintypes.DWORD]
        user32.SetWindowsHookExW.restype = wintypes.HANDLE
        user32.UnhookWindowsHookEx.argtypes = [wintypes.HANDLE]
        user32.UnhookWindowsHookEx.restype = wintypes.BOOL
        user32.CallNextHookEx.argtypes = [wintypes.HANDLE, ctypes.c_int, wintypes.WPARAM, wintypes.LPARAM]
        user32.CallNextHookEx.restype = LRESULT
        user32.SetWinEventHook.argtypes = [
            wintypes.DWORD,
            wintypes.DWORD,
            wintypes.HMODULE,
            WinEventProc,
            wintypes.DWORD,
            wintypes.DWORD,
            wintypes.DWORD,
        ]
        user32.SetWinEventHook.restype = wintypes.HANDLE
        user32.UnhookWinEvent.argtypes = [wintypes.HANDLE]
        user32.UnhookWinEvent.restype = wintypes.BOOL
        user32.GetMessageW.argtypes = [ctypes.POINTER(MSG), wintypes.HWND, wintypes.UINT, wintypes.UINT]
        user32.GetMessageW.restype = wintypes.BOOL
        user32.TranslateMessage.argtypes = [ctypes.POINTER(MSG)]
        user32.DispatchMessageW.argtypes = [ctypes.POINTER(MSG)]
        kernel32.GetCurrentThreadId.argtypes = []
        kernel32.GetCurrentThreadId.restype = wintypes.DWORD
        kernel32.GetModuleHandleW.argtypes = [wintypes.LPCWSTR]
        kernel32.GetModuleHandleW.restype = wintypes.HMODULE

        user32.PeekMessageW.argtypes = [
            ctypes.POINTER(MSG), wintypes.HWND, wintypes.UINT, wintypes.UINT, wintypes.UINT
        ]
        user32.PeekMessageW.restype = wintypes.BOOL

        # Create this thread's message queue BEFORE publishing the thread id;
        # PostThreadMessageW to a thread without a queue silently fails.
        PM_NOREMOVE = 0x0000
        user32.PeekMessageW(ctypes.byref(MSG()), None, 0, 0, PM_NOREMOVE)
        self._thread_id = int(kernel32.GetCurrentThreadId())
        if self._stop_requested:
            # stop() was called before the queue existed.
            self._thread_id = 0
            self.monitor_ready.emit(False)
            return

        def mouse_proc(n_code: int, w_param: int, l_param: int) -> int:
            if n_code >= 0:
                try:
                    info = ctypes.cast(l_param, ctypes.POINTER(MSLLHOOKSTRUCT)).contents
                    msg = int(w_param)
                    if msg == WM_LBUTTONDOWN:
                        self.mouse_button.emit("left", True, int(info.pt.x), int(info.pt.y))
                    elif msg == WM_LBUTTONUP:
                        self.mouse_button.emit("left", False, int(info.pt.x), int(info.pt.y))
                    elif msg == WM_RBUTTONDOWN:
                        self.mouse_button.emit("right", True, int(info.pt.x), int(info.pt.y))
                    elif msg == WM_RBUTTONUP:
                        self.mouse_button.emit("right", False, int(info.pt.x), int(info.pt.y))
                except Exception:
                    pass
            return int(user32.CallNextHookEx(self._mouse_hook or 0, n_code, w_param, l_param))

        def win_event_proc(
            _hook: int,
            event: int,
            hwnd: int,
            id_object: int,
            _id_child: int,
            _thread: int,
            _time: int,
        ) -> None:
            # EVENT_OBJECT_LOCATIONCHANGE is very noisy system-wide (carets,
            # child controls, animations). Only a top-level foreground window
            # move/resize can change our fullscreen decision. Filtering here
            # keeps the event-driven implementation genuinely lightweight.
            if event == EVENT_OBJECT_LOCATIONCHANGE:
                if int(id_object) != OBJID_WINDOW:
                    return
                fg = int(user32.GetForegroundWindow() or 0)
                if not hwnd or int(hwnd) != fg:
                    return
            self.window_state_changed.emit()

        self._mouse_proc_ref = MouseProc(mouse_proc)
        self._win_event_proc_ref = WinEventProc(win_event_proc)

        module = kernel32.GetModuleHandleW(None)

        def apply_mouse_hook() -> None:
            if self._want_mouse and not self._mouse_hook:
                self._mouse_hook = user32.SetWindowsHookExW(
                    WH_MOUSE_LL, self._mouse_proc_ref, module, 0
                )
                self.mouse_hook_state.emit(True, bool(self._mouse_hook))
            elif not self._want_mouse and self._mouse_hook:
                try:
                    user32.UnhookWindowsHookEx(self._mouse_hook)
                except Exception:
                    pass
                self._mouse_hook = None
                self.mouse_hook_state.emit(False, True)

        apply_mouse_hook()

        flags = WINEVENT_OUTOFCONTEXT | WINEVENT_SKIPOWNPROCESS
        for event_min, event_max in (
            (EVENT_SYSTEM_FOREGROUND, EVENT_SYSTEM_FOREGROUND),
            (EVENT_SYSTEM_MINIMIZESTART, EVENT_SYSTEM_MINIMIZEEND),
            (EVENT_OBJECT_LOCATIONCHANGE, EVENT_OBJECT_LOCATIONCHANGE),
        ):
            hook = user32.SetWinEventHook(
                event_min,
                event_max,
                None,
                self._win_event_proc_ref,
                0,
                0,
                flags,
            )
            if hook:
                self._win_hooks.append(int(hook))

        self.monitor_ready.emit(bool(self._win_hooks))

        msg = MSG()
        try:
            while True:
                result = int(user32.GetMessageW(ctypes.byref(msg), None, 0, 0))
                if result <= 0:
                    break
                if msg.message == self.WM_APP_MOUSE_HOOK and not msg.hwnd:
                    apply_mouse_hook()
                    continue
                user32.TranslateMessage(ctypes.byref(msg))
                user32.DispatchMessageW(ctypes.byref(msg))
        finally:
            if self._mouse_hook:
                try:
                    user32.UnhookWindowsHookEx(self._mouse_hook)
                except Exception:
                    pass
                self._mouse_hook = None
            for hook in self._win_hooks:
                try:
                    user32.UnhookWinEvent(hook)
                except Exception:
                    pass
            self._win_hooks.clear()
            self._thread_id = 0
