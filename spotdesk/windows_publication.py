"""Windows-only no-delete directory guards and exclusive handle-based rename."""
from contextlib import contextmanager
import ctypes
from ctypes import wintypes
import stat

_kernel = ctypes.WinDLL("kernel32", use_last_error=True)
_create = _kernel.CreateFileW
_create.argtypes = [wintypes.LPCWSTR, wintypes.DWORD, wintypes.DWORD, wintypes.LPVOID,
                    wintypes.DWORD, wintypes.DWORD, wintypes.HANDLE]
_create.restype = wintypes.HANDLE
_close = _kernel.CloseHandle
_close.argtypes = [wintypes.HANDLE]
_close.restype = wintypes.BOOL
_query = _kernel.GetFileInformationByHandleEx
_query.argtypes = [wintypes.HANDLE, ctypes.c_int, wintypes.LPVOID, wintypes.DWORD]
_query.restype = wintypes.BOOL
_set = _kernel.SetFileInformationByHandle
_set.argtypes = [wintypes.HANDLE, ctypes.c_int, wintypes.LPVOID, wintypes.DWORD]
_set.restype = wintypes.BOOL
_size = _kernel.GetFileSizeEx
_size.argtypes = [wintypes.HANDLE, ctypes.POINTER(ctypes.c_longlong)]
_size.restype = wintypes.BOOL


@contextmanager
def _open(path, *, directory, delete=False):
    # Directories omit FILE_SHARE_DELETE so a competing rename/delete fails.
    # Source files request DELETE and deny sharing of writes/deletes.
    access = 0x80 | (0x20 if directory else 0x10000)  # attributes + traverse / DELETE
    if delete:
        access |= 0x10000
    handle = _create(str(path), access, 3 if directory and not delete else 1, None, 3,
                     0x02000000 | 0x00200000, None)  # backup semantics, open reparse point
    if handle == ctypes.c_void_p(-1).value:
        raise ctypes.WinError(ctypes.get_last_error())
    try:
        attrs = (wintypes.DWORD * 2)()
        if not _query(handle, 9, ctypes.byref(attrs), ctypes.sizeof(attrs)):  # FileAttributeTagInfo
            raise ctypes.WinError(ctypes.get_last_error())
        if (attrs[0] & stat.FILE_ATTRIBUTE_REPARSE_POINT
                or bool(attrs[0] & stat.FILE_ATTRIBUTE_DIRECTORY) != directory):
            raise ValueError("Redirected or unexpected filesystem entry")
        yield handle
    finally:
        _close(handle)


def hold_directory(path):
    return _open(path, directory=True)


def remove_empty_directory(directory):
    """Delete only the captured, ordinary directory through its locked handle.

    The caller holds its ancestors. FileDispositionInfo refuses nonempty
    directories; no recursive removal, path-based fallback or file deletion.
    """
    with _open(directory.root, directory=True, delete=True) as handle:
        directory.check()
        if any(directory.root.iterdir()):
            raise OSError("Workspace is not empty")
        delete = ctypes.c_ubyte(1)  # FILE_DISPOSITION_INFO.DeleteFile (BOOLEAN)
        if not _set(handle, 4, ctypes.byref(delete), ctypes.sizeof(delete)):
            raise ctypes.WinError(ctypes.get_last_error())


class _RenameInfo(ctypes.Structure):
    _fields_ = [("flags", wintypes.DWORD), ("root", wintypes.HANDLE),
                ("length", wintypes.DWORD), ("name", wintypes.WCHAR * 1)]


def rename_verified(source, target, identity, snapshot=None):
    from spotdesk.publication import _file_snapshot

    with _open(source, directory=False) as handle:
        current = source.lstat()
        if ((current.st_dev, current.st_ino) != identity or current.st_nlink != 1
                or (snapshot is not None and _file_snapshot(current) != tuple(snapshot))):
            raise ValueError("Verified result changed")
        size = ctypes.c_longlong()
        if not _size(handle, ctypes.byref(size)):
            raise ctypes.WinError(ctypes.get_last_error())
        if size.value <= 0:
            raise ValueError("Invalid verified result")
        # The Win32 relative RootDirectory form returned ERROR_INVALID_PARAMETER
        # on Windows 2022 CI (run 48596826074). Use its documented absolute
        # filename form with all directory guards still held by the caller.
        if not target.is_absolute():
            raise ValueError("Expected an absolute target")
        encoded = str(target).encode("utf-16-le")
        buffer = ctypes.create_string_buffer(ctypes.sizeof(_RenameInfo) + len(encoded) + 2)
        info = _RenameInfo.from_buffer(buffer)
        info.flags = 0  # FileRenameInfo, ReplaceIfExists = FALSE
        info.root = None
        info.length = len(encoded)
        ctypes.memmove(ctypes.addressof(buffer) + _RenameInfo.name.offset, encoded, len(encoded))
        if not _set(handle, 3, buffer, len(buffer)):  # FileRenameInfo
            raise ctypes.WinError(ctypes.get_last_error())
