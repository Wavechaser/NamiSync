"""Hand one workflow-checked item to Windows on the desktop host's STA."""

import ctypes
from ctypes import wintypes


def perform_shell_action(window: object, action: str, path: str) -> bool:
    """Report whether Windows accepted the request. Never retry a handoff."""
    from System import Boolean, Func

    def perform() -> bool:
        if action == "copy":
            _clipboard().SetText(path)
            return True
        if action == "explore":
            return _select_item(path)
        if action == "parent":
            return _explore_folder(path)
        if action == "properties":
            properties = ctypes.windll.shell32.SHObjectProperties
            properties.argtypes = (wintypes.HWND, wintypes.DWORD, wintypes.LPCWSTR, wintypes.LPCWSTR)
            properties.restype = wintypes.BOOL
            return bool(properties(window.native.Handle.ToInt64(), 2, path, None))  # SHOP_FILEPATH
        return False

    try:
        return bool(window.native.Invoke(Func[Boolean](perform)))
    except Exception:
        # Includes CLR invocation failures and the clipboard being in use.
        return False


def _clipboard():
    from System.Windows.Forms import Clipboard

    return Clipboard


def _select_item(path: str) -> bool:
    shell = ctypes.windll.shell32
    parse = shell.SHParseDisplayName
    parse.argtypes = (wintypes.LPCWSTR, ctypes.c_void_p, ctypes.POINTER(ctypes.c_void_p),
                      wintypes.ULONG, ctypes.POINTER(wintypes.ULONG))
    parse.restype = ctypes.c_long
    select = shell.SHOpenFolderAndSelectItems
    select.argtypes = (ctypes.c_void_p, wintypes.UINT, ctypes.c_void_p, wintypes.DWORD)
    select.restype = ctypes.c_long
    free = ctypes.windll.ole32.CoTaskMemFree
    free.argtypes = (ctypes.c_void_p,)
    free.restype = None
    item = ctypes.c_void_p()
    if parse(path, None, ctypes.byref(item), 0, None) != 0 or not item:
        return False
    try:
        # A zero selection count selects the absolute item in its parent.
        return select(item, 0, None, 0) == 0
    finally:
        free(item)


def _explore_folder(path: str) -> bool:
    """Use Explorer's folder-only method, never a file's default verb."""
    from System import Activator, Array, Object, Type
    from System.Reflection import BindingFlags

    shell_type = Type.GetTypeFromProgID("Shell.Application")
    shell = Activator.CreateInstance(shell_type)
    shell_type.InvokeMember("Explore", BindingFlags.InvokeMethod, None, shell, Array[Object]([path]))
    return True
