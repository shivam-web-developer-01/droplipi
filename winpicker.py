"""Windows Common Item Dialog, using the system COM interfaces through ctypes."""
from contextlib import contextmanager
import ctypes as c
from uuid import UUID

PTR, DWORD, WSTR = c.c_void_p, c.c_uint32, c.c_wchar_p
ole = c.OleDLL("ole32")
free = c.WinDLL("ole32").CoTaskMemFree
free.argtypes, free.restype = [PTR], None
clsid = UUID("DC1C5A9C-E88A-4DDE-A5A1-60F82A20AEF7").bytes_le
iid = UUID("D57C7288-D4AD-4768-BE02-9D969532D960").bytes_le


def method(obj, slot, *argtypes):
    table = c.cast(obj, c.POINTER(c.POINTER(PTR))).contents
    return c.WINFUNCTYPE(c.c_long, PTR, *argtypes)(table[slot])


def invoke(obj, slot, *args):
    call = method(obj, slot, *(kind for kind, _ in args))
    status = call(obj, *(value for _, value in args))
    if status < 0:
        raise OSError(status, "Windows file dialog operation failed")


def release(obj):
    if obj.value:
        method(obj, 2)(obj)


@contextmanager
def dialog(kind):
    # File dialogs run on a dedicated thread in a single-threaded apartment.
    ole.CoInitializeEx(None, 2)
    obj = PTR()
    try:
        ole.CoCreateInstance(clsid, None, 1, iid, c.byref(obj))
        flags = DWORD()
        invoke(obj, 10, (PTR, c.byref(flags)))  # GetOptions
        # Force filesystem objects, existing paths, no cwd/recent changes.
        flags.value |= 0x40 | 0x800 | 0x8 | 0x2000000
        flags.value |= 0x20 if kind == "folder" else 0x200 | 0x1000
        invoke(obj, 9, (DWORD, flags))  # SetOptions
        title = "Choose a folder to share" if kind == "folder" else "Choose files to share"
        invoke(obj, 17, (WSTR, title))
        yield obj
    finally:
        release(obj)
        c.WinDLL("ole32").CoUninitialize()


def pick(kind):
    paths = []
    with dialog(kind) as obj:
        status = method(obj, 3, PTR)(obj, None)  # Show
        if status & 0xffffffff == 0x800704c7:
            return []
        if status < 0:
            raise OSError(status, "Could not show the file picker")
        items, count = PTR(), DWORD()
        invoke(obj, 27, (PTR, c.byref(items)))  # IFileOpenDialog.GetResults
        try:
            invoke(items, 7, (PTR, c.byref(count)))
            for index in range(count.value):
                item, path = PTR(), PTR()
                invoke(items, 8, (DWORD, index), (PTR, c.byref(item)))
                try:
                    invoke(item, 5, (DWORD, 0x80058000), (PTR, c.byref(path)))  # SIGDN_FILESYSPATH
                    paths.append(c.wstring_at(path))
                finally:
                    free(path)
                    release(item)
        finally:
            release(items)
    return paths
