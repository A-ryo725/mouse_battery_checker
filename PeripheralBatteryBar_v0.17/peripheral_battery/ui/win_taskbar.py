from __future__ import annotations

import ctypes
import sys
from ctypes import wintypes
from dataclasses import dataclass


@dataclass(slots=True)
class Rect:
    left: int
    top: int
    right: int
    bottom: int

    @property
    def width(self) -> int:
        return self.right - self.left

    @property
    def height(self) -> int:
        return self.bottom - self.top


if sys.platform == "win32":
    user32 = ctypes.windll.user32

    user32.FindWindowW.argtypes = [wintypes.LPCWSTR, wintypes.LPCWSTR]
    user32.FindWindowW.restype = wintypes.HWND
    user32.FindWindowExW.argtypes = [wintypes.HWND, wintypes.HWND, wintypes.LPCWSTR, wintypes.LPCWSTR]
    user32.FindWindowExW.restype = wintypes.HWND
    user32.GetWindowRect.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.RECT)]
    user32.GetWindowRect.restype = wintypes.BOOL
    user32.IsWindowVisible.argtypes = [wintypes.HWND]
    user32.IsWindowVisible.restype = wintypes.BOOL
    user32.IsWindow.argtypes = [wintypes.HWND]
    user32.IsWindow.restype = wintypes.BOOL
    user32.IsZoomed.argtypes = [wintypes.HWND]
    user32.IsZoomed.restype = wintypes.BOOL
    user32.GetForegroundWindow.argtypes = []
    user32.GetForegroundWindow.restype = wintypes.HWND
    user32.GetClassNameW.argtypes = [wintypes.HWND, wintypes.LPWSTR, ctypes.c_int]
    user32.GetClassNameW.restype = ctypes.c_int
    user32.GetWindowLongPtrW.argtypes = [wintypes.HWND, ctypes.c_int]
    user32.GetWindowLongPtrW.restype = ctypes.c_ssize_t
    user32.SetWindowLongPtrW.argtypes = [wintypes.HWND, ctypes.c_int, ctypes.c_ssize_t]
    user32.SetWindowLongPtrW.restype = ctypes.c_ssize_t
    user32.SetWindowPos.argtypes = [
        wintypes.HWND,
        wintypes.HWND,
        ctypes.c_int,
        ctypes.c_int,
        ctypes.c_int,
        ctypes.c_int,
        wintypes.UINT,
    ]
    user32.SetWindowPos.restype = wintypes.BOOL
    user32.MonitorFromWindow.argtypes = [wintypes.HWND, wintypes.DWORD]
    user32.MonitorFromWindow.restype = wintypes.HANDLE
    user32.GetParent.argtypes = [wintypes.HWND]
    user32.GetParent.restype = wintypes.HWND
    user32.SetParent.argtypes = [wintypes.HWND, wintypes.HWND]
    user32.SetParent.restype = wintypes.HWND
    user32.ScreenToClient.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.POINT)]
    user32.ScreenToClient.restype = wintypes.BOOL

    class MONITORINFO(ctypes.Structure):
        _fields_ = [
            ("cbSize", wintypes.DWORD),
            ("rcMonitor", wintypes.RECT),
            ("rcWork", wintypes.RECT),
            ("dwFlags", wintypes.DWORD),
        ]

    user32.GetMonitorInfoW.argtypes = [wintypes.HANDLE, ctypes.POINTER(MONITORINFO)]
    user32.GetMonitorInfoW.restype = wintypes.BOOL

    GWL_EXSTYLE = -20
    WS_EX_TOOLWINDOW = 0x00000080
    WS_EX_NOACTIVATE = 0x08000000
    GWL_STYLE = -16
    WS_CHILD = 0x40000000
    WS_POPUP = 0x80000000

    HWND_TOP = wintypes.HWND(0)
    HWND_TOPMOST = wintypes.HWND(-1)
    SWP_NOSIZE = 0x0001
    SWP_NOMOVE = 0x0002
    SWP_NOACTIVATE = 0x0010
    SWP_SHOWWINDOW = 0x0040

    MONITOR_DEFAULTTONEAREST = 0x00000002

    # DWM's extended frame bounds exclude the invisible resize border that can
    # make an ordinary maximized window look a few pixels larger than the work
    # area. Using it greatly reduces false fullscreen detections on Windows 11.
    try:
        dwmapi = ctypes.windll.dwmapi
        dwmapi.DwmGetWindowAttribute.argtypes = [
            wintypes.HWND,
            wintypes.DWORD,
            ctypes.c_void_p,
            wintypes.DWORD,
        ]
        dwmapi.DwmGetWindowAttribute.restype = ctypes.c_long
    except Exception:
        dwmapi = None

    DWMWA_EXTENDED_FRAME_BOUNDS = 9


def _rect(hwnd: int) -> Rect | None:
    if sys.platform != "win32" or not hwnd:
        return None
    rc = wintypes.RECT()
    if not user32.GetWindowRect(hwnd, ctypes.byref(rc)):
        return None
    return Rect(rc.left, rc.top, rc.right, rc.bottom)


def get_taskbar_hwnd() -> int:
    if sys.platform != "win32":
        return 0
    return int(user32.FindWindowW("Shell_TrayWnd", None) or 0)


def get_taskbar_rect() -> Rect | None:
    return _rect(get_taskbar_hwnd())


def get_tray_rect() -> Rect | None:
    if sys.platform != "win32":
        return None
    taskbar = get_taskbar_hwnd()
    if not taskbar:
        return None
    tray = user32.FindWindowExW(taskbar, 0, "TrayNotifyWnd", None)
    if tray:
        return _rect(int(tray))
    return None


def _window_class_name(hwnd: int) -> str:
    if sys.platform != "win32" or not hwnd:
        return ""
    buf = ctypes.create_unicode_buffer(256)
    try:
        n = int(user32.GetClassNameW(wintypes.HWND(hwnd), buf, len(buf)))
    except Exception:
        return ""
    return buf.value[:n] if n > 0 else ""


def foreground_is_shell_flyout() -> bool:
    """Return True for Windows shell flyouts such as Quick Settings.

    On Windows 11 24H2+ the Quick Settings / notification flyout uses the
    top-level class ``ControlCenterWindow``.  That host can have monitor-sized
    DWM bounds even though the visible panel occupies only the lower-right
    corner, so treating it as a real fullscreen app makes the battery bar
    disappear whenever Win+A / the network-volume area is opened.
    """
    if sys.platform != "win32":
        return False
    fg = int(user32.GetForegroundWindow() or 0)
    if not fg:
        return False
    cls = _window_class_name(fg)
    return cls in {
        "ControlCenterWindow",
        "NotifyIconOverflowWindow",
    }


def _foreground_is_true_fullscreen() -> bool:
    """Detect a real fullscreen foreground window without treating maximized
    desktop windows as fullscreen.

    The important difference from the older implementation is that it prefers
    DWM extended-frame bounds. A normal maximized window occupies rcWork
    (leaving the taskbar area alone), while F11/video/game fullscreen occupies
    rcMonitor. This avoids the transient hide/show behavior seen in older builds.
    """
    if sys.platform != "win32":
        return False

    fg = int(user32.GetForegroundWindow() or 0)
    if not fg or not bool(user32.IsWindow(fg)) or not bool(user32.IsWindowVisible(fg)):
        return False

    # Windows 11 Quick Settings / notification center is a shell flyout, not a
    # fullscreen application.  Its host can report monitor-sized bounds.
    if foreground_is_shell_flyout():
        return False

    taskbar = get_taskbar_hwnd()
    if fg == taskbar:
        return False

    shell = int(user32.FindWindowW("Progman", None) or 0)
    worker = int(user32.FindWindowW("WorkerW", None) or 0)
    if fg in (shell, worker):
        return False

    monitor = user32.MonitorFromWindow(fg, MONITOR_DEFAULTTONEAREST)
    if not monitor:
        return False
    mi = MONITORINFO()
    mi.cbSize = ctypes.sizeof(MONITORINFO)
    if not user32.GetMonitorInfoW(monitor, ctypes.byref(mi)):
        return False

    mr = Rect(mi.rcMonitor.left, mi.rcMonitor.top, mi.rcMonitor.right, mi.rcMonitor.bottom)
    work = Rect(mi.rcWork.left, mi.rcWork.top, mi.rcWork.right, mi.rcWork.bottom)

    wr = None
    if dwmapi is not None:
        rc = wintypes.RECT()
        try:
            hr = int(dwmapi.DwmGetWindowAttribute(
                wintypes.HWND(fg),
                DWMWA_EXTENDED_FRAME_BOUNDS,
                ctypes.byref(rc),
                ctypes.sizeof(rc),
            ))
            if hr == 0:
                wr = Rect(rc.left, rc.top, rc.right, rc.bottom)
        except Exception:
            wr = None

    if wr is None:
        wr = _rect(fg)
    if wr is None:
        return False

    tolerance = 3

    def covers(a: Rect, b: Rect) -> bool:
        return (
            a.left <= b.left + tolerance
            and a.top <= b.top + tolerance
            and a.right >= b.right - tolerance
            and a.bottom >= b.bottom - tolerance
        )

    # If the visible frame only covers the normal work area, this is a regular
    # maximized window and must not hide the battery bar.
    if work != mr and covers(wr, work) and not covers(wr, mr):
        return False

    return covers(wr, mr)


def taskbar_overlay_should_be_visible() -> bool:
    """Return False while a real fullscreen app/video/game owns the monitor."""
    if sys.platform != "win32":
        return True

    if _foreground_is_true_fullscreen():
        return False

    taskbar = get_taskbar_hwnd()
    if not taskbar:
        return True
    return bool(user32.IsWindowVisible(taskbar))


def window_screen_rect(hwnd: int) -> Rect | None:
    """Return the current native window rectangle in screen coordinates."""
    return _rect(hwnd)


def native_window_exists(hwnd: int) -> bool:
    """False once Windows has destroyed the HWND (e.g. with its parent)."""
    if sys.platform != "win32" or not hwnd:
        return True
    return bool(user32.IsWindow(wintypes.HWND(int(hwnd))))


def is_attached_to_taskbar(hwnd: int) -> bool:
    if sys.platform != "win32" or not hwnd:
        return False
    taskbar = get_taskbar_hwnd()
    if not taskbar:
        return False
    try:
        return int(user32.GetParent(wintypes.HWND(int(hwnd))) or 0) == int(taskbar)
    except Exception:
        return False


def attach_to_taskbar(hwnd: int) -> bool:
    """Make the compact battery bar a real child of Explorer's taskbar.

    Earlier builds used a separate TOPMOST overlay. Windows 11's Quick
    Settings/Control Center lives in a privileged shell z-band and can cover
    ordinary topmost windows while it opens. A native child of Shell_TrayWnd
    is painted as part of the taskbar itself, so it stays visible with the
    taskbar instead of competing with shell flyouts for z-order.

    If Explorer restarts, the maintenance pass simply calls this again with
    the new Shell_TrayWnd handle.
    """
    if sys.platform != "win32" or not hwnd:
        return False
    taskbar = get_taskbar_hwnd()
    if not taskbar:
        return False

    hwnd = int(hwnd)
    taskbar = int(taskbar)
    try:
        if int(user32.GetParent(wintypes.HWND(hwnd)) or 0) != taskbar:
            style = int(user32.GetWindowLongPtrW(wintypes.HWND(hwnd), GWL_STYLE))
            # SetParent does not reliably change WS_POPUP/WS_CHILD for us.
            style = (style | WS_CHILD) & ~WS_POPUP
            user32.SetWindowLongPtrW(wintypes.HWND(hwnd), GWL_STYLE, style)
            user32.SetParent(wintypes.HWND(hwnd), wintypes.HWND(taskbar))

        exstyle = int(user32.GetWindowLongPtrW(wintypes.HWND(hwnd), GWL_EXSTYLE))
        wanted = exstyle | WS_EX_TOOLWINDOW | WS_EX_NOACTIVATE
        if wanted != exstyle:
            user32.SetWindowLongPtrW(wintypes.HWND(hwnd), GWL_EXSTYLE, wanted)
        return int(user32.GetParent(wintypes.HWND(hwnd)) or 0) == taskbar
    except Exception:
        return False


def position_attached_bar(hwnd: int, width: int, height: int, margin: int = 4) -> tuple[int, int] | None:
    """Position a taskbar child at the same screen location used by old builds."""
    if sys.platform != "win32" or not hwnd:
        return None
    taskbar = get_taskbar_hwnd()
    if not taskbar:
        return None

    screen_x, screen_y = desired_bar_position(width, height, margin)
    pt = wintypes.POINT(screen_x, screen_y)
    if not user32.ScreenToClient(wintypes.HWND(taskbar), ctypes.byref(pt)):
        return None

    ok = user32.SetWindowPos(
        wintypes.HWND(int(hwnd)),
        HWND_TOP,
        int(pt.x),
        int(pt.y),
        int(width),
        int(height),
        SWP_NOACTIVATE | SWP_SHOWWINDOW,
    )
    if not ok:
        return None
    return int(screen_x), int(screen_y)


def force_above_taskbar(hwnd: int) -> None:
    """Keep floating UI above Explorer without stealing keyboard focus.

    The compact bar itself is normally attached to Shell_TrayWnd and should
    stay in the taskbar's own z-order. Popups/menus remain independent
    top-level windows and still use TOPMOST.
    """
    if sys.platform != "win32" or not hwnd:
        return

    hwnd = int(hwnd)
    exstyle = int(user32.GetWindowLongPtrW(hwnd, GWL_EXSTYLE))
    wanted = exstyle | WS_EX_TOOLWINDOW | WS_EX_NOACTIVATE
    if wanted != exstyle:
        user32.SetWindowLongPtrW(hwnd, GWL_EXSTYLE, wanted)

    insert_after = HWND_TOP if is_attached_to_taskbar(hwnd) else HWND_TOPMOST
    user32.SetWindowPos(
        hwnd,
        insert_after,
        0,
        0,
        0,
        0,
        SWP_NOMOVE | SWP_NOSIZE | SWP_NOACTIVATE | SWP_SHOWWINDOW,
    )



def desired_bar_position(width: int, height: int, margin: int = 4) -> tuple[int, int]:
    tray = get_tray_rect()
    taskbar = get_taskbar_rect()
    if taskbar is None:
        return 20, 20

    if taskbar.width >= taskbar.height:
        right_anchor = tray.left if tray else taskbar.right - 220
        x = max(taskbar.left, right_anchor - width - margin)
        y = taskbar.top + max(0, (taskbar.height - height) // 2)
        return x, y

    x = taskbar.left + max(0, (taskbar.width - width) // 2)
    y = max(taskbar.top, (tray.top if tray else taskbar.bottom - 220) - height - margin)
    return x, y
