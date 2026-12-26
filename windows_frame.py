"""Use the React header as the caption of our resizable WinForms window."""

import ctypes as ct
from ctypes import wintypes as wt

WM_NCCALCSIZE = 0x0083
WM_WINDOWPOSCHANGING = 0x0046
WM_WINDOWPOSCHANGED = 0x0047
WM_NCDESTROY = 0x0082
SWP_FRAMECHANGED = 0x0020
SWP_KEEP = 0x0001 | 0x0002 | 0x0004 | 0x0010  # size, location, z-order, activation


class WindowPos(ct.Structure):
    _fields_ = [
        ("hwnd", wt.HWND),
        ("after", wt.HWND),
        ("x", ct.c_int),
        ("y", ct.c_int),
        ("width", ct.c_int),
        ("height", ct.c_int),
        ("flags", wt.UINT),
    ]


def extend_client_area(form):
    """Keep the system resize frame, DPI handling, shadow and work area."""
    hwnd = form.Handle.ToInt64()
    user = ct.WinDLL("user32", use_last_error=True)
    controls = ct.WinDLL("comctl32", use_last_error=True)
    message = (wt.HWND, wt.UINT, ct.c_size_t, ct.c_ssize_t)
    proc_type = ct.WINFUNCTYPE(ct.c_ssize_t, *message, ct.c_size_t, ct.c_size_t)
    controls.DefSubclassProc.argtypes = message
    controls.DefSubclassProc.restype = ct.c_ssize_t
    controls.SetWindowSubclass.argtypes = wt.HWND, proc_type, ct.c_size_t, ct.c_size_t
    controls.RemoveWindowSubclass.argtypes = wt.HWND, proc_type, ct.c_size_t
    user.IsZoomed.argtypes = (wt.HWND,)
    user.SetWindowPos.argtypes = (
        wt.HWND,
        wt.HWND,
        ct.c_int,
        ct.c_int,
        ct.c_int,
        ct.c_int,
        wt.UINT,
    )

    parent_size = None
    caption = 0

    @proc_type
    def frame(handle, msg, wparam, lparam, key, data):
        nonlocal parent_size, caption
        if msg == WM_WINDOWPOSCHANGED:
            previous = parent_size
            pos = WindowPos.from_address(lparam)
            parent_size = (pos.width, pos.height)
            try:
                return controls.DefSubclassProc(handle, msg, wparam, lparam)
            finally:
                parent_size = previous
        if msg == WM_WINDOWPOSCHANGING and parent_size and caption:
            # On restore WinForms may issue a nested resize that adds the
            # removed caption back. Ignore only that exact DPI-dependent delta.
            pos = WindowPos.from_address(lparam)
            if (pos.width, pos.height - caption) == parent_size:
                pos.height = parent_size[1]
        if msg == WM_NCCALCSIZE and wparam:
            # The first RECT in NCCALCSIZE_PARAMS is the proposed window.
            rect = wt.RECT.from_address(lparam)
            top, left = rect.top, rect.left
            controls.DefSubclassProc(handle, msg, wparam, lparam)
            inset = rect.left - left
            if user.IsZoomed(handle):
                rect.top = top + inset
            else:
                caption = rect.top - top - 1
                rect.top = top + 1
            return 0
        if msg == WM_NCDESTROY:
            controls.RemoveWindowSubclass(handle, frame, key)
        return controls.DefSubclassProc(handle, msg, wparam, lparam)

    if not controls.SetWindowSubclass(hwnd, frame, 1, 0):
        raise ct.WinError(ct.get_last_error())
    if not user.SetWindowPos(hwnd, None, 0, 0, 0, 0, SWP_FRAMECHANGED | SWP_KEEP):
        controls.RemoveWindowSubclass(hwnd, frame, 1)
        raise ct.WinError(ct.get_last_error())
    return frame


def install(window):
    # Do not hide the OS caption until the page and the native bridge are ready.
    frame = None
    supported = False

    def configure(sender, args):
        nonlocal supported
        if args.IsSuccess:
            try:
                sender.CoreWebView2.Settings.IsNonClientRegionSupportEnabled = True
                supported = True
            except Exception:
                # The installed WebView2 runtime may predate non-client regions.
                pass

    def initialize():
        window.native.webview.CoreWebView2InitializationCompleted += configure

    def enable():
        nonlocal frame
        form = window.native
        if frame is None:
            frame = extend_client_area(form)

    def window_control(action):
        from System import Action

        form = window.native
        if not supported:
            return None
        if action == "ready":
            form.Invoke(Action(enable))
        elif frame is None:
            return None
        else:
            # Use the same WM_SYSCOMMAND commands as the system caption buttons.
            command = {
                "minimize": 0xF020,
                "toggle": 0xF120 if str(form.WindowState) == "Maximized" else 0xF030,
                "close": 0xF060,
            }.get(action)
            if command:
                ct.windll.user32.PostMessageW(
                    wt.HWND(form.Handle.ToInt64()), 0x0112, command, 0
                )
        return str(form.WindowState) == "Maximized"

    def on_state():
        if (
            frame is not None
            and window.events.loaded.is_set()
            and not window.events.closed.is_set()
        ):
            value = "true" if str(window.native.WindowState) == "Maximized" else "false"
            window.run_js(
                "window.dispatchEvent(new CustomEvent('caption-state',{detail:"
                + value
                + "}))"
            )

    # The WebView2 setting only takes effect on the next navigation.
    window.events.before_show += initialize
    window.events.maximized += on_state
    window.events.restored += on_state
    window.expose(window_control)
