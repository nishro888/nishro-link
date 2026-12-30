"""The Windows half of pasting what was copied on another computer (paste.py).

On this clipboard they are Explorer's own kind of promise: "virtual files",
the way an e-mail attachment or a file in Remote Desktop is pasted. Nothing
is copied until a paste. Explorer then asks for the list (FileGroupDescriptorW
- names, sizes, folders) and for each file's contents (FileContents) as a
stream, puts them where the paste was made, and shows its own progress
window while a big one comes - no frozen window, no copy anywhere else.

A data object of our own, from ctypes (IDataObject): the list as soon as the
copy's list has come over; each file as a stream - while it is still coming,
one of our own that reads it as it comes (Stream), so Explorer's bar moves
within a big file; once it is whole, one on its staging copy
(SHCreateStreamOnFileEx); "copy", never "move", as the paste's effect. It runs as the person, in their session - a
clipboard's data belongs to a program there, and Explorer calls back into
it - on one thread with a message loop, as OLE requires.

Explorer's Cancel stops the copy over there too (asked for, 2026-12-30:
"there should be way to cancel the copy"). Nothing tells a data object that
a paste was cancelled; what this helper sees is a file handed over as it
came let go of before its end, and nothing more of the paste asked for -
then it says `cancel` (Promise.stopped), and the service stops the fetch,
tells the computer sending, and promises the copy again for the next paste
(paste.PasteBroker._cancel). A file that had come whole is read from its
staging copy by Windows' own stream, which says nothing when it is let go
of: a Cancel then is seen only if a file still coming is let go of too.

Text and images are promised by the same data object, as that kind only:
text as CF_UNICODETEXT (Windows makes the other text formats from it), an
image as "PNG" and as CF_DIB - so a paste in a folder is offered only for
files, as on one computer. Asked for, the object asks the service, waits for
what comes (`value`), and keeps it for the next paste. Every promise says
"not for the clipboard's history": Windows' history (Win+V) reads each copy
the moment it is made, which would bring it across at the copy - the
maintainer asked for nothing to come before a paste (2026-12-29).

It also holds the drop pad: files dragged from here over the edge, let go
of on another computer, go to that computer's folder. While the pointer is
over there with the left button held here (Node._drag_follows), a small
window that cannot be seen sits under this computer's pointer - where this
computer parks it (capture_win) when its own mouse went over, or where it
was left at the edge when the other computer's mouse was dragging here - and
the pointer is moved onto it, for Windows' drag to see it. It says so a
moment later ("pad_up", PAD_SETTLE_MS), with the number the service gave
this showing, which everything it says carries. A drag of files, if that
is what is going on, rests on it, and Windows hands it what is dragged
(IDropTarget). When the button is let go over there, the release is played
here - only once the pad has said it is up - over the pad, which takes the
drop - as a copy, never a move - and the files are sent. The pad goes a
moment after it is told to, so that release still finds it.

Every Win32 and COM call has its argument and return types declared
(spotlight_win.py says why).
"""
from __future__ import annotations

import base64
import ctypes
import os
import queue
import struct
import threading
import time
import uuid
from ctypes import wintypes as W

from . import dragpic_win

HRESULT = ctypes.c_long


def _hr(value: int) -> int:
    return ctypes.c_long(value).value


S_OK, S_FALSE = 0, 1
E_NOTIMPL, E_NOINTERFACE, E_POINTER, E_FAIL = (_hr(0x80004001), _hr(0x80004002),
                                               _hr(0x80004003), _hr(0x80004005))
DV_E_FORMATETC, DV_E_TYMED = _hr(0x80040064), _hr(0x80040069)
OLE_E_ADVISENOTSUPPORTED = _hr(0x80040003)
TYMED_HGLOBAL, TYMED_ISTREAM = 1, 4
DVASPECT_CONTENT, DATADIR_GET = 1, 1
GMEM_MOVEABLE = 0x0002
FD_ATTRIBUTES, FD_FILESIZE, FD_PROGRESSUI = 0x4, 0x40, 0x4000
FILE_ATTRIBUTE_DIRECTORY, FILE_ATTRIBUTE_NORMAL = 0x10, 0x80
STGM_READ, STGM_SHARE_DENY_NONE = 0x0, 0x40
DROPEFFECT_COPY = 1
WM_TIMER, WM_APP = 0x0113, 0x8000
CHECK_MS = 300                  # how often to look whether the promise is still ours
# How long a promise the clipboard refused is tried again, at each of those
# looks. Windows lets one program at a time open the clipboard and refuses
# everyone else meanwhile (CLIPBRD_E_CANT_OPEN) - a clipboard manager reading
# the last copy, or this computer's own agent looking at it - for a moment.
# Seen in CI: the promise was dropped at that one refusal, and a paste gave
# what was there before.
PUT_S = 3.0
CLIPBRD_E_CANT_OPEN = _hr(0x800401D0)
LISTED_S = 120.0                # how long a paste waits for the list
LANDED_S = 6 * 3600.0           # and for one file (a big file on slow Wi-Fi)
# Explorer's Cancel, as seen here (Promise.stopped): a file handed over as it
# came let go of before its end, and nothing of the paste asked for since,
# for this long - Explorer asks for the next file at once.
STOPPED_S = 2.0
# And for text or an image: the service gives up first (paste.VALUE_S) and
# says so; this is only for a service that went quiet without going.
VALUE_WAIT_S = 300.0
KINDS = ("files", "text", "image")  # what this helper can hold (paste.py's hello)
CF_UNICODETEXT, CF_DIB = 13, 8


class GUID(ctypes.Structure):
    _fields_ = [("Data1", W.DWORD), ("Data2", W.WORD), ("Data3", W.WORD),
                ("Data4", ctypes.c_ubyte * 8)]


def _guid(text: str) -> bytes:
    return uuid.UUID(text).bytes_le


IID_UNKNOWN = _guid("00000000-0000-0000-C000-000000000046")
IID_DATAOBJECT = _guid("0000010E-0000-0000-C000-000000000046")
IID_SEQUENTIAL_STREAM = _guid("0C733A30-2A1C-11CE-ADE5-00AA0044773D")
IID_STREAM = _guid("0000000C-0000-0000-C000-000000000046")
STG_E_INVALIDFUNCTION, STG_E_ACCESSDENIED = _hr(0x80030001), _hr(0x80030005)
STG_E_READFAULT = _hr(0x8003001E)
STATFLAG_NONAME, STGTY_STREAM = 1, 2
GENERIC_READ, OPEN_EXISTING = 0x80000000, 3
FILE_SHARE_ALL = 0x1 | 0x2 | 0x4    # read, write, delete: the service writes, then renames
INVALID_HANDLE = ctypes.c_void_p(-1).value
IID_DROPTARGET = _guid("00000122-0000-0000-C000-000000000046")
CF_HDROP = 15
DROPEFFECT_NONE = 0
PAD_PX = 48                     # the pad's side, round where the pointer is parked
# How long the pad stays after it is told to go: the release that ends the
# drag is played after that word, and the pad must still be under the
# pointer when Windows takes the drop.
PAD_LINGER_MS = 800
# "Up" is said this long after the pad is shown and the pointer moved onto
# it: by then Windows' drag has looked again at what is under the pointer,
# and a release played after that word lands on the pad.
PAD_SETTLE_MS = 100
MONITOR_DEFAULTTONEAREST = 2
WS_POPUP = 0x80000000
WS_EX_LAYERED, WS_EX_TOPMOST, WS_EX_TOOLWINDOW = 0x00080000, 0x8, 0x80
WS_EX_NOACTIVATE = 0x08000000
LWA_ALPHA = 0x2
SW_HIDE, SW_SHOWNOACTIVATE = 0, 4
SWP_NOACTIVATE, SWP_SHOWWINDOW = 0x0010, 0x0040
HWND_TOPMOST = -1


class FORMATETC(ctypes.Structure):
    _fields_ = [("cfFormat", W.WORD), ("ptd", ctypes.c_void_p), ("dwAspect", W.DWORD),
                ("lindex", W.LONG), ("tymed", W.DWORD)]


class STGMEDIUM(ctypes.Structure):
    _fields_ = [("tymed", W.DWORD), ("u", ctypes.c_void_p),
                ("pUnkForRelease", ctypes.c_void_p)]


class FILEDESCRIPTORW(ctypes.Structure):
    _fields_ = [("dwFlags", W.DWORD), ("clsid", ctypes.c_ubyte * 16),
                ("sizel", W.LONG * 2), ("pointl", W.LONG * 2),
                ("dwFileAttributes", W.DWORD), ("ftCreationTime", W.FILETIME),
                ("ftLastAccessTime", W.FILETIME), ("ftLastWriteTime", W.FILETIME),
                ("nFileSizeHigh", W.DWORD), ("nFileSizeLow", W.DWORD),
                ("cFileName", ctypes.c_wchar * 260)]


_QI = ctypes.WINFUNCTYPE(HRESULT, ctypes.c_void_p, ctypes.POINTER(GUID),
                         ctypes.POINTER(ctypes.c_void_p))
_REF = ctypes.WINFUNCTYPE(W.ULONG, ctypes.c_void_p)
_GETDATA = ctypes.WINFUNCTYPE(HRESULT, ctypes.c_void_p, ctypes.POINTER(FORMATETC),
                              ctypes.POINTER(STGMEDIUM))
_QUERY = ctypes.WINFUNCTYPE(HRESULT, ctypes.c_void_p, ctypes.POINTER(FORMATETC))
_CANON = ctypes.WINFUNCTYPE(HRESULT, ctypes.c_void_p, ctypes.POINTER(FORMATETC),
                            ctypes.POINTER(FORMATETC))
_SETDATA = ctypes.WINFUNCTYPE(HRESULT, ctypes.c_void_p, ctypes.POINTER(FORMATETC),
                              ctypes.POINTER(STGMEDIUM), W.BOOL)
_ENUM = ctypes.WINFUNCTYPE(HRESULT, ctypes.c_void_p, W.DWORD,
                           ctypes.POINTER(ctypes.c_void_p))
_DADVISE = ctypes.WINFUNCTYPE(HRESULT, ctypes.c_void_p, ctypes.POINTER(FORMATETC),
                              W.DWORD, ctypes.c_void_p, ctypes.POINTER(W.DWORD))
_DUNADVISE = ctypes.WINFUNCTYPE(HRESULT, ctypes.c_void_p, W.DWORD)
_ENUMADVISE = ctypes.WINFUNCTYPE(HRESULT, ctypes.c_void_p,
                                 ctypes.POINTER(ctypes.c_void_p))


class _Vtbl(ctypes.Structure):
    _fields_ = [("QueryInterface", _QI), ("AddRef", _REF), ("Release", _REF),
                ("GetData", _GETDATA), ("GetDataHere", _GETDATA),
                ("QueryGetData", _QUERY), ("GetCanonicalFormatEtc", _CANON),
                ("SetData", _SETDATA), ("EnumFormatEtc", _ENUM),
                ("DAdvise", _DADVISE), ("DUnadvise", _DUNADVISE),
                ("EnumDAdvise", _ENUMADVISE)]


class _Object(ctypes.Structure):
    _fields_ = [("vtbl", ctypes.POINTER(_Vtbl))]


# IStream, for a file handed over as it comes (Stream).
class STATSTG(ctypes.Structure):
    _fields_ = [("pwcsName", ctypes.c_void_p), ("type", W.DWORD), ("cbSize", ctypes.c_uint64),
                ("mtime", W.FILETIME), ("ctime", W.FILETIME), ("atime", W.FILETIME),
                ("grfMode", W.DWORD), ("grfLocksSupported", W.DWORD), ("clsid", GUID),
                ("grfStateBits", W.DWORD), ("reserved", W.DWORD)]


_READ = ctypes.WINFUNCTYPE(HRESULT, ctypes.c_void_p, ctypes.c_void_p, W.ULONG,
                           ctypes.POINTER(W.ULONG))
_SEEK = ctypes.WINFUNCTYPE(HRESULT, ctypes.c_void_p, ctypes.c_int64, W.DWORD,
                           ctypes.POINTER(ctypes.c_uint64))
_SETSIZE = ctypes.WINFUNCTYPE(HRESULT, ctypes.c_void_p, ctypes.c_uint64)
_COPYTO = ctypes.WINFUNCTYPE(HRESULT, ctypes.c_void_p, ctypes.c_void_p, ctypes.c_uint64,
                             ctypes.POINTER(ctypes.c_uint64), ctypes.POINTER(ctypes.c_uint64))
_COMMIT = ctypes.WINFUNCTYPE(HRESULT, ctypes.c_void_p, W.DWORD)
_REVERT = ctypes.WINFUNCTYPE(HRESULT, ctypes.c_void_p)
_LOCK = ctypes.WINFUNCTYPE(HRESULT, ctypes.c_void_p, ctypes.c_uint64, ctypes.c_uint64, W.DWORD)
_STAT = ctypes.WINFUNCTYPE(HRESULT, ctypes.c_void_p, ctypes.POINTER(STATSTG), W.DWORD)
_CLONE = ctypes.WINFUNCTYPE(HRESULT, ctypes.c_void_p, ctypes.POINTER(ctypes.c_void_p))


class _StreamVtbl(ctypes.Structure):
    _fields_ = [("QueryInterface", _QI), ("AddRef", _REF), ("Release", _REF),
                ("Read", _READ), ("Write", _READ), ("Seek", _SEEK), ("SetSize", _SETSIZE),
                ("CopyTo", _COPYTO), ("Commit", _COMMIT), ("Revert", _REVERT),
                ("LockRegion", _LOCK), ("UnlockRegion", _LOCK), ("Stat", _STAT),
                ("Clone", _CLONE)]


class _StreamObject(ctypes.Structure):
    _fields_ = [("vtbl", ctypes.POINTER(_StreamVtbl))]


# IDropTarget. The point (POINTL) comes by value: eight bytes, which on x64
# arrive as one integer.
_DRAGENTER = ctypes.WINFUNCTYPE(HRESULT, ctypes.c_void_p, ctypes.c_void_p, W.DWORD,
                                ctypes.c_int64, ctypes.POINTER(W.DWORD))
_DRAGOVER = ctypes.WINFUNCTYPE(HRESULT, ctypes.c_void_p, W.DWORD, ctypes.c_int64,
                               ctypes.POINTER(W.DWORD))
_DRAGLEAVE = ctypes.WINFUNCTYPE(HRESULT, ctypes.c_void_p)


class _DropVtbl(ctypes.Structure):
    _fields_ = [("QueryInterface", _QI), ("AddRef", _REF), ("Release", _REF),
                ("DragEnter", _DRAGENTER), ("DragOver", _DRAGOVER),
                ("DragLeave", _DRAGLEAVE), ("Drop", _DRAGENTER)]


class _DropObject(ctypes.Structure):
    _fields_ = [("vtbl", ctypes.POINTER(_DropVtbl))]


_WNDPROC = ctypes.WINFUNCTYPE(ctypes.c_ssize_t, W.HWND, W.UINT, W.WPARAM, W.LPARAM)


class _MONITORINFO(ctypes.Structure):
    _fields_ = [("cbSize", W.DWORD), ("rcMonitor", W.RECT), ("rcWork", W.RECT),
                ("dwFlags", W.DWORD)]


class _WNDCLASSEXW(ctypes.Structure):
    _fields_ = [("cbSize", W.UINT), ("style", W.UINT), ("lpfnWndProc", _WNDPROC),
                ("cbClsExtra", ctypes.c_int), ("cbWndExtra", ctypes.c_int),
                ("hInstance", W.HINSTANCE), ("hIcon", W.HICON), ("hCursor", W.HANDLE),
                ("hbrBackground", W.HBRUSH), ("lpszMenuName", W.LPCWSTR),
                ("lpszClassName", W.LPCWSTR), ("hIconSm", W.HICON)]


_API = {}
_PAD_PROC = None                # the drop pad's window procedure (Pad)


def _api():
    """The DLLs, every function typed, and the clipboard formats' numbers."""
    if _API:
        return _API
    ole32, shell32 = ctypes.WinDLL("ole32"), ctypes.WinDLL("shell32")
    shlwapi, user32 = ctypes.WinDLL("shlwapi"), ctypes.WinDLL("user32")
    kernel32 = ctypes.WinDLL("kernel32")
    for fn, args, res in [
        (ole32.OleInitialize, [ctypes.c_void_p], HRESULT),
        (ole32.OleUninitialize, [], None),
        (ole32.OleSetClipboard, [ctypes.c_void_p], HRESULT),
        (ole32.OleIsCurrentClipboard, [ctypes.c_void_p], HRESULT),
        (ole32.ReleaseStgMedium, [ctypes.POINTER(STGMEDIUM)], None),
        (shell32.SHCreateStdEnumFmtEtc, [W.UINT, ctypes.POINTER(FORMATETC),
                                         ctypes.POINTER(ctypes.c_void_p)], HRESULT),
        (shlwapi.SHCreateStreamOnFileEx, [W.LPCWSTR, W.DWORD, W.DWORD, W.BOOL,
                                          ctypes.c_void_p, ctypes.POINTER(ctypes.c_void_p)],
         HRESULT),
        (user32.RegisterClipboardFormatW, [W.LPCWSTR], W.UINT),
        (user32.GetClipboardSequenceNumber, [], W.DWORD),
        (user32.GetMessageW, [ctypes.POINTER(W.MSG), W.HWND, W.UINT, W.UINT], W.BOOL),
        (user32.TranslateMessage, [ctypes.POINTER(W.MSG)], W.BOOL),
        (user32.DispatchMessageW, [ctypes.POINTER(W.MSG)], ctypes.c_ssize_t),
        (user32.PostThreadMessageW, [W.DWORD, W.UINT, W.WPARAM, W.LPARAM], W.BOOL),
        (user32.PostQuitMessage, [ctypes.c_int], None),
        (user32.SetTimer, [W.HWND, ctypes.c_size_t, W.UINT, ctypes.c_void_p], ctypes.c_size_t),
        (user32.KillTimer, [W.HWND, ctypes.c_size_t], W.BOOL),
        (kernel32.GetCurrentThreadId, [], W.DWORD),
        (kernel32.GetModuleHandleW, [W.LPCWSTR], W.HMODULE),
        (ole32.RegisterDragDrop, [W.HWND, ctypes.c_void_p], HRESULT),
        (ole32.RevokeDragDrop, [W.HWND], HRESULT),
        (shell32.DragQueryFileW, [W.HANDLE, W.UINT, W.LPWSTR, W.UINT], W.UINT),
        (user32.RegisterClassExW, [ctypes.POINTER(_WNDCLASSEXW)], W.ATOM),
        (user32.CreateWindowExW, [W.DWORD, W.LPCWSTR, W.LPCWSTR, W.DWORD, ctypes.c_int,
                                  ctypes.c_int, ctypes.c_int, ctypes.c_int, W.HWND,
                                  W.HMENU, W.HINSTANCE, W.LPVOID], W.HWND),
        (user32.DefWindowProcW, [W.HWND, W.UINT, W.WPARAM, W.LPARAM], ctypes.c_ssize_t),
        (user32.SetLayeredWindowAttributes, [W.HWND, W.COLORREF, W.BYTE, W.DWORD], W.BOOL),
        (user32.SetWindowPos, [W.HWND, W.HWND, ctypes.c_int, ctypes.c_int, ctypes.c_int,
                               ctypes.c_int, W.UINT], W.BOOL),
        (user32.ShowWindow, [W.HWND, ctypes.c_int], W.BOOL),
        (user32.DestroyWindow, [W.HWND], W.BOOL),
        (user32.GetSystemMetrics, [ctypes.c_int], ctypes.c_int),
        (user32.GetCursorPos, [ctypes.POINTER(W.POINT)], W.BOOL),
        (user32.SetCursorPos, [ctypes.c_int, ctypes.c_int], W.BOOL),
        (user32.MonitorFromPoint, [W.POINT, W.DWORD], W.HMONITOR),
        (user32.GetMonitorInfoW, [W.HMONITOR, ctypes.POINTER(_MONITORINFO)], W.BOOL),
        (kernel32.GlobalAlloc, [W.UINT, ctypes.c_size_t], W.HGLOBAL),
        (kernel32.CreateFileW, [W.LPCWSTR, W.DWORD, W.DWORD, ctypes.c_void_p, W.DWORD,
                                W.DWORD, W.HANDLE], W.HANDLE),
        (kernel32.CloseHandle, [W.HANDLE], W.BOOL),
        (ole32.CoTaskMemAlloc, [ctypes.c_size_t], ctypes.c_void_p),
        (kernel32.GlobalLock, [W.HGLOBAL], ctypes.c_void_p),
        (kernel32.GlobalUnlock, [W.HGLOBAL], W.BOOL),
    ]:
        fn.argtypes, fn.restype = args, res
    _API.update(ole32=ole32, shell32=shell32, shlwapi=shlwapi, user32=user32,
                kernel32=kernel32,
                descriptor=user32.RegisterClipboardFormatW("FileGroupDescriptorW"),
                contents=user32.RegisterClipboardFormatW("FileContents"),
                effect=user32.RegisterClipboardFormatW("Preferred DropEffect"),
                png=user32.RegisterClipboardFormatW("PNG"),
                # Windows' own words for "not in the history, not to the
                # cloud, not for clipboard monitors": a DWORD 0, and any data.
                history=user32.RegisterClipboardFormatW("CanIncludeInClipboardHistory"),
                cloud=user32.RegisterClipboardFormatW("CanUploadToCloudClipboard"),
                unmonitored=user32.RegisterClipboardFormatW(
                    "ExcludeClipboardContentFromMonitorProcessing"))
    return _API


def formats(kind: str) -> list:
    """What a promise of `kind` offers: (format, medium) - that kind only,
    and the words that keep it out of the clipboard's history."""
    api = _api()
    own = {"files": [(api["descriptor"], TYMED_HGLOBAL), (api["contents"], TYMED_ISTREAM),
                     (api["effect"], TYMED_HGLOBAL)],
           "text": [(CF_UNICODETEXT, TYMED_HGLOBAL)],
           "image": [(api["png"], TYMED_HGLOBAL), (CF_DIB, TYMED_HGLOBAL)]}[kind]
    return own + [(api["history"], TYMED_HGLOBAL), (api["cloud"], TYMED_HGLOBAL),
                  (api["unmonitored"], TYMED_HGLOBAL)]


def descriptors(items) -> bytes:
    """FILEGROUPDESCRIPTORW for the copy's list: each item's path below the
    copy, size, and whether it is a folder - in the list's order, where a
    folder comes before what is in it."""
    out = [struct.pack("<I", len(items))]
    for item in items:
        fd = FILEDESCRIPTORW()
        fd.dwFlags = FD_ATTRIBUTES | FD_FILESIZE | FD_PROGRESSUI
        folder = bool(item.get("d"))
        fd.dwFileAttributes = FILE_ATTRIBUTE_DIRECTORY if folder else FILE_ATTRIBUTE_NORMAL
        size = 0 if folder else int(item.get("s") or 0)
        fd.nFileSizeHigh, fd.nFileSizeLow = size >> 32, size & 0xFFFFFFFF
        fd.cFileName = str(item.get("p") or "").replace("/", "\\")[:259]
        out.append(bytes(fd))
    return b"".join(out)


def _hglobal(data: bytes):
    api = _api()
    h = api["kernel32"].GlobalAlloc(GMEM_MOVEABLE, max(1, len(data)))
    if not h:
        raise MemoryError("GlobalAlloc")
    p = api["kernel32"].GlobalLock(h)
    ctypes.memmove(p, data, len(data))
    api["kernel32"].GlobalUnlock(h)
    return h


class Promise:
    """One copy from another computer, promised on this clipboard. Its
    methods are the data object's, called by OLE on the helper's thread.

    `refs` counts who holds it: this helper while it is the promise on offer
    (`held`), the clipboard, and a paste in another program, through OLE.
    The helper keeps it alive until that reaches nought - Windows calls
    these methods through pointers into it, and a paste still running when
    something else is copied must not find it freed (run)."""

    def __init__(self, seq, who, ask, kind="files"):
        self.seq, self.who, self.ask = seq, who, ask
        self.kind = kind if kind in KINDS else "files"
        self.cond = threading.Condition()
        self.value = None               # the text, or the PNG, once it has come
        self._pieces = {}
        self._dib = None
        self.items = None               # the list, once it has come
        self.landed = {}                # list index -> the file, whole, in staging
        self.growing = {}               # list index -> (the file being written, bytes so far)
        self.skipped = set()            # list indexes that will not come (gone over there)
        self.over = False               # the copy is done: what has not landed will not
        self.error = None
        self.asked = False
        self.streams = 0                # Streams of it handed over and not let go of
        self.cut = None                 # when one was let go of before its end
        self.refs = 1
        self.held = True
        self._vtbl = _Vtbl(_QI(self._query_interface), _REF(self._add_ref),
                           _REF(self._release), _GETDATA(self._get_data),
                           _GETDATA(self._not_implemented3), _QUERY(self._query_get_data),
                           _CANON(self._not_implemented3), _SETDATA(self._set_data),
                           _ENUM(self._enum_format_etc), _DADVISE(self._no_advise5),
                           _DUNADVISE(self._no_advise2), _ENUMADVISE(self._no_advise2))
        self._object = _Object(ctypes.pointer(self._vtbl))
        self.ptr = ctypes.addressof(self._object)

    def hold(self, on: bool) -> None:
        """The helper's own hold: taken while this is the promise on offer."""
        if on != self.held:
            self.held = on
            self.refs += 1 if on else -1

    # ----------------------------------------------------------- the broker
    def event(self, msg: dict) -> None:
        with self.cond:
            t = msg.get("t")
            if t == "listed":
                self.items = list(msg.get("items") or [])
            elif t == "landed":
                self.landed[int(msg.get("i"))] = str(msg.get("path"))
            elif t == "growing":
                self.growing[int(msg.get("i"))] = (str(msg.get("path")), int(msg.get("n") or 0))
            elif t == "skipped":
                self.skipped.add(int(msg.get("i")))
            elif t == "done":
                self.over = True
            elif t == "failed":
                self.error = str(msg.get("why") or "failed")
            elif t == "value" and self.value is None:
                self._pieces[int(msg.get("i") or 0)] = str(msg.get("v") or "")
                if len(self._pieces) >= int(msg.get("n") or 1):
                    body = "".join(self._pieces[i] for i in sorted(self._pieces))
                    self._pieces = {}
                    try:
                        self.value = body if self.kind == "text" else base64.b64decode(body)
                    except ValueError:
                        self.error = "what came was not an image"
            self.cond.notify_all()

    def stopped(self, now: float) -> bool:
        """Has the program pasting stopped - Explorer's Cancel? A file it was
        handed as it came let go of before its end (Stream.close), and for
        STOPPED_S since nothing of the paste asked for and nothing of it
        still read, the copy not over. Said once."""
        with self.cond:
            if self.cut is None or now - self.cut < STOPPED_S:
                return False
            self.cut = None
            return not self.over and self.error is None and self.streams == 0

    def _wait(self, ready, timeout):
        with self.cond:
            if not self.asked:
                self.asked = True
                self.ask(self.seq)
            self.cond.wait_for(lambda: ready() or self.error is not None, timeout=timeout)
            return ready()

    # -------------------------------------------------------- IDataObject
    def _query_interface(self, this, riid, ppv):
        if not ppv:
            return E_POINTER
        if riid and bytes(riid.contents) in (IID_UNKNOWN, IID_DATAOBJECT):
            ppv[0] = this
            self.refs += 1
            return S_OK
        ppv[0] = None
        return E_NOINTERFACE

    def _add_ref(self, this):
        self.refs += 1
        return self.refs

    def _release(self, this):
        self.refs = max(0, self.refs - 1)
        return self.refs

    def _get_data(self, this, pfe, pmed):
        try:
            if not pfe or not pmed:
                return E_POINTER
            api, fe = _api(), pfe.contents
            offered = dict(formats(self.kind))
            if fe.cfFormat not in offered:
                return DV_E_FORMATETC
            if not fe.tymed & offered[fe.cfFormat]:
                return DV_E_TYMED
            if fe.cfFormat in (api["history"], api["cloud"], api["unmonitored"]):
                self._fill(pmed, TYMED_HGLOBAL, _hglobal(struct.pack("<I", 0)))
                return S_OK
            if self.kind != "files":
                return self._get_value(fe.cfFormat, pmed)
            if fe.cfFormat == api["effect"]:
                if not fe.tymed & TYMED_HGLOBAL:
                    return DV_E_TYMED
                self._fill(pmed, TYMED_HGLOBAL, _hglobal(struct.pack("<I", DROPEFFECT_COPY)))
                return S_OK
            if fe.cfFormat == api["descriptor"]:
                if not fe.tymed & TYMED_HGLOBAL:
                    return DV_E_TYMED
                if not self._wait(lambda: self.items is not None, LISTED_S):
                    return E_FAIL
                self._fill(pmed, TYMED_HGLOBAL, _hglobal(descriptors(self.items)))
                return S_OK
            if fe.cfFormat == api["contents"]:
                if not fe.tymed & TYMED_ISTREAM:
                    return DV_E_TYMED
                index = int(fe.lindex)
                with self.cond:
                    self.cut = None             # asked for more: the paste goes on
                    if not self.asked:
                        self.asked = True
                        self.ask(self.seq)
                    if index not in self.landed and index not in self.skipped:
                        self.ask(self.seq, index)   # waited on: sent next
                # A file that will not come fails its own part of the paste at
                # once - Explorer offers to skip it - rather than after hours.
                # (Any code returned here reaches Explorer as "invalid
                # FORMATETC": OLE's clipboard puts its own in place of ours.)
                self._wait(lambda: index in self.landed or index in self.skipped
                           or self.over or index in self.growing, LANDED_S)
                if index not in self.landed:
                    if index not in self.growing or index in self.skipped or self.over \
                            or not self.items or not 0 <= index < len(self.items):
                        return E_FAIL
                    # Still coming: handed over as it comes - Explorer's bar
                    # moves within the file, not only from file to file.
                    item = self.items[index]
                    name = str(item.get("p") or "").replace("\\", "/").rsplit("/", 1)[-1]
                    stream = Stream(self, index, int(item.get("s") or 0), name)
                    self._fill(pmed, TYMED_ISTREAM, stream.ptr)
                    return S_OK
                stream = ctypes.c_void_p()
                hr = api["shlwapi"].SHCreateStreamOnFileEx(
                    self.landed[index], STGM_READ | STGM_SHARE_DENY_NONE, 0, False,
                    None, ctypes.byref(stream))
                if hr != S_OK:
                    return hr
                self._fill(pmed, TYMED_ISTREAM, stream.value)
                return S_OK
            return DV_E_FORMATETC
        except Exception:
            return E_FAIL

    def _get_value(self, cf, pmed):
        """Text or an image, asked for now if nobody has yet. On the
        helper's thread, as every call into the object: a paste waits for
        it, as it waits for a big file."""
        if not self._wait(lambda: self.value is not None, VALUE_WAIT_S):
            return E_FAIL
        if self.kind == "text":
            data = (self.value + "\0").encode("utf-16-le")
        elif cf == CF_DIB:
            if self._dib is None:
                from . import clip_win
                self._dib = clip_win._png_to_dib(self.value) or b""
            if not self._dib:
                return E_FAIL
            data = self._dib
        else:
            data = self.value
        self._fill(pmed, TYMED_HGLOBAL, _hglobal(data))
        return S_OK

    @staticmethod
    def _fill(pmed, tymed, handle):
        pmed.contents.tymed = tymed
        pmed.contents.u = handle
        pmed.contents.pUnkForRelease = None

    def _query_get_data(self, this, pfe):
        if not pfe:
            return E_POINTER
        fe = pfe.contents
        offered = dict(formats(self.kind))
        if fe.cfFormat not in offered:
            return DV_E_FORMATETC
        return S_OK if fe.tymed & offered[fe.cfFormat] else DV_E_TYMED

    def _set_data(self, this, pfe, pmed, release):
        # What Explorer tells the source after a paste ("Paste Succeeded",
        # "Performed DropEffect"): taken, and let go of.
        if release and pmed:
            _api()["ole32"].ReleaseStgMedium(pmed)
        return S_OK

    def _enum_format_etc(self, this, direction, ppenum):
        if not ppenum:
            return E_POINTER
        if direction != DATADIR_GET:
            return E_NOTIMPL
        mine = formats(self.kind)
        table = (FORMATETC * len(mine))(*[FORMATETC(cf, None, DVASPECT_CONTENT, -1, tymed)
                                          for cf, tymed in mine])
        return _api()["shell32"].SHCreateStdEnumFmtEtc(len(mine), table, ppenum)

    def _not_implemented3(self, this, a, b):
        return E_NOTIMPL

    def _no_advise5(self, this, a, b, c, d):
        return OLE_E_ADVISENOTSUPPORTED

    def _no_advise2(self, this, a):
        return OLE_E_ADVISENOTSUPPORTED


_STREAMS = []                   # each Stream, until its last holder lets it go


class Stream:
    """One file of a paste, handed to Explorer while it is still coming
    (paste.STREAMS): an IStream of our own on the file the service is
    writing (files.PART), opened so that the service can still write it,
    and rename it once it is whole. A read waits until what it asks for has
    come - in full, as Explorer takes a short read for the end - and the
    last byte only once the file has landed: checked whole (files.Receive.
    end). One that will not - gone over there, damaged, the copy failed -
    fails the read, and Explorer says so; it never ends the file early.

    Its methods are called by OLE on the helper's thread, as the data
    object's are; a read waits there, as a paste of a file not yet whole
    always has. It holds its paste while it lives: the promise let go of by
    the program pasting would otherwise stop the fetch under it."""

    def __init__(self, promise, index, size, name):
        self.promise, self.index, self.size, self.name = promise, index, max(0, size), name
        self.pos = 0
        self.most = 0                   # how far it has been read
        self.fd = None
        self.refs = 1                   # the medium it is handed over in
        with promise.cond:
            promise.refs += 1
            promise.streams += 1
            promise.cut = None          # one more file asked for: the paste goes on
        self._vtbl = _StreamVtbl(
            _QI(self._query_interface), _REF(self._add_ref), _REF(self._release),
            _READ(self._read), _READ(self._write), _SEEK(self._seek),
            _SETSIZE(self._no_size), _COPYTO(self._copy_to), _COMMIT(self._commit),
            _REVERT(self._revert), _LOCK(self._lock), _LOCK(self._lock),
            _STAT(self._stat), _CLONE(self._clone))
        self._object = _StreamObject(ctypes.pointer(self._vtbl))
        self.ptr = ctypes.addressof(self._object)
        _STREAMS.append(self)

    def _have(self):
        """(bytes that may be read now, the file to read them from) - or
        (-1, None) for a file that will not come."""
        p, i = self.promise, self.index
        if i in p.landed:
            return self.size, p.landed[i]
        if i in p.skipped or p.error is not None or p.over:
            return -1, None
        path, got = p.growing.get(i, (None, 0))
        return min(got, self.size - 1), path    # the last byte once checked

    def _open(self, path):
        api = _api()
        h = api["kernel32"].CreateFileW(path, GENERIC_READ, FILE_SHARE_ALL, None,
                                        OPEN_EXISTING, FILE_ATTRIBUTE_NORMAL, None)
        if not h or h == INVALID_HANDLE:
            raise OSError(f"cannot open {path}")
        import msvcrt
        try:
            return msvcrt.open_osfhandle(h, os.O_RDONLY | getattr(os, "O_BINARY", 0))
        except OSError:
            api["kernel32"].CloseHandle(h)
            raise

    def _read(self, this, pv, cb, pcb):
        try:
            if pcb:
                pcb[0] = 0
            if not pv:
                return E_POINTER
            end = min(self.pos + int(cb), self.size)
            if end <= self.pos:
                return S_OK                     # the end: nothing more
            p = self.promise
            with p.cond:
                p.cond.wait_for(lambda: self._have()[0] >= end or self._have()[0] < 0,
                                timeout=LANDED_S)
                have, path = self._have()
            if have < end:
                return STG_E_READFAULT
            if self.fd is None:
                try:
                    self.fd = self._open(path)
                except OSError:                 # renamed as it landed, just now
                    with p.cond:
                        have, path = self._have()
                    self.fd = self._open(path)
            os.lseek(self.fd, self.pos, os.SEEK_SET)
            want, data = end - self.pos, b""
            while len(data) < want:
                chunk = os.read(self.fd, want - len(data))
                if not chunk:
                    return STG_E_READFAULT      # shorter than it said it was
                data += chunk
            ctypes.memmove(pv, data, want)
            self.pos = end
            self.most = max(self.most, end)
            if pcb:
                pcb[0] = want
            return S_OK
        except Exception:
            return STG_E_READFAULT

    def _copy_to(self, this, other, cb, pread, pwritten):
        """Read, and written into `other`, through its own Write."""
        try:
            if not other:
                return E_POINTER
            vt = ctypes.cast(ctypes.c_void_p(other),
                             ctypes.POINTER(ctypes.POINTER(_StreamVtbl))).contents.contents
            buf, got, put, done = ctypes.create_string_buffer(65536), W.ULONG(), W.ULONG(), 0
            hr = S_OK
            while done < cb:
                hr = self._read(this, ctypes.addressof(buf), min(len(buf), cb - done),
                                ctypes.pointer(got))
                if hr != S_OK or not got.value:
                    break
                hr = vt.Write(other, ctypes.addressof(buf), got.value, ctypes.byref(put))
                done += put.value
                if hr != S_OK or put.value < got.value:
                    break
            if pread:
                pread[0] = done
            if pwritten:
                pwritten[0] = done
            return hr if hr < 0 else S_OK
        except Exception:
            return STG_E_READFAULT

    def _seek(self, this, move, origin, newpos):
        base = {0: 0, 1: self.pos, 2: self.size}.get(int(origin))
        if base is None or base + move < 0:
            return STG_E_INVALIDFUNCTION
        self.pos = base + move
        if newpos:
            newpos[0] = self.pos
        return S_OK

    def _stat(self, this, pst, flag):
        if not pst:
            return E_POINTER
        ctypes.memset(pst, 0, ctypes.sizeof(STATSTG))
        st = pst.contents
        st.type, st.cbSize, st.grfMode = STGTY_STREAM, self.size, STGM_READ
        if not flag & STATFLAG_NONAME:
            name = (self.name + "\0").encode("utf-16-le")
            mem = _api()["ole32"].CoTaskMemAlloc(len(name))
            if not mem:
                return _hr(0x8007000E)          # E_OUTOFMEMORY
            ctypes.memmove(mem, name, len(name))
            st.pwcsName = mem
        return S_OK

    def _query_interface(self, this, riid, ppv):
        if not ppv:
            return E_POINTER
        if riid and bytes(riid.contents) in (IID_UNKNOWN, IID_SEQUENTIAL_STREAM, IID_STREAM):
            ppv[0] = this
            self.refs += 1
            return S_OK
        ppv[0] = None
        return E_NOINTERFACE

    def _add_ref(self, this):
        self.refs += 1
        return self.refs

    def _release(self, this):
        self.refs = max(0, self.refs - 1)
        if self.refs == 0:
            self.close()
        return self.refs

    def close(self) -> None:
        """Its file let go of, and its hold on the paste. Freed later, a tick
        after - never inside one of Windows' calls into it (run)."""
        fd, self.fd = self.fd, None
        if fd is not None:
            try:
                os.close(fd)
            except OSError:
                pass
        p, self.promise = self.promise, None
        if p is not None:
            with p.cond:
                p.refs = max(0, p.refs - 1)
                p.streams = max(0, p.streams - 1)
                if self.most < self.size:
                    p.cut = time.monotonic()    # before its end: a Cancel? (Promise.stopped)
            self.promise = _Gone()

    def _write(self, this, pv, cb, pcb):
        return STG_E_ACCESSDENIED

    def _no_size(self, this, size):
        return STG_E_INVALIDFUNCTION

    def _commit(self, this, flags):
        return S_OK

    def _revert(self, this):
        return E_NOTIMPL

    def _lock(self, this, offset, cb, kind):
        return STG_E_INVALIDFUNCTION

    def _clone(self, this, ppstm):
        return E_NOTIMPL


class _Gone:
    """What a Stream let go of refers to: a paste with nothing more to come."""
    landed, growing, skipped, error, over = {}, {}, set(), "let go of", True
    cond = threading.Condition()


def cancel_stopped(promises: dict, say, now: float = None) -> list:
    """Each paste the program pasting has stopped (Promise.stopped) said to
    the service as `cancel`: the fetch stops there. The ones said."""
    now = time.monotonic() if now is None else now
    said = [seq for seq, promise in list(promises.items()) if promise.stopped(now)]
    for seq in said:
        say({"t": "cancel", "seq": seq})
    return said


def read_hdrop(dataobj) -> list:
    """The files in what is being dragged (CF_HDROP), or [] - text, say."""
    api = _api()
    fe = FORMATETC(CF_HDROP, None, DVASPECT_CONTENT, -1, TYMED_HGLOBAL)
    med = STGMEDIUM()
    vtbl = ctypes.cast(dataobj, ctypes.POINTER(ctypes.POINTER(ctypes.c_void_p)))[0]
    get = _GETDATA(vtbl[3])
    if get(dataobj, ctypes.byref(fe), ctypes.byref(med)) != S_OK:
        return []
    try:
        out = []
        for i in range(api["shell32"].DragQueryFileW(med.u, 0xFFFFFFFF, None, 0)):
            size = api["shell32"].DragQueryFileW(med.u, i, None, 0) + 1
            buf = ctypes.create_unicode_buffer(size)
            if api["shell32"].DragQueryFileW(med.u, i, buf, size):
                out.append(buf.value)
        return out
    finally:
        api["ole32"].ReleaseStgMedium(ctypes.byref(med))


def _pad_class(api, hinst, name: str) -> None:
    """The drop pad's window class, registered once a process, with one
    window procedure that lives as long as the process: Windows keeps the
    class's procedure, and one belonging to a pad since freed would be
    called by the next pad's window."""
    global _PAD_PROC
    if _PAD_PROC is not None:
        return
    _PAD_PROC = _WNDPROC(lambda h, m, w, lp: _api()["user32"].DefWindowProcW(h, m, w, lp))
    wc = _WNDCLASSEXW()
    wc.cbSize = ctypes.sizeof(_WNDCLASSEXW)
    wc.lpfnWndProc = _PAD_PROC
    wc.hInstance = hinst
    wc.lpszClassName = name
    api["user32"].RegisterClassExW(ctypes.byref(wc))


class Pad:
    """The drop pad: a window nobody sees, where this computer parks its
    pointer while it drives another (capture_win: the middle of the main
    screen), that takes a drag of files resting on it. `tell(kind, paths)`
    passes on what it learns - "dragging", "drag_left", "dropped"."""

    CLASS = "NishroLinkDropPad"

    def __init__(self, tell):
        self.tell = tell
        self.paths = []
        self.refs = 1
        self.gen = 0                    # the showing, as the service numbered it
        self.shown = False
        api = _api()
        hinst = api["kernel32"].GetModuleHandleW(None)
        _pad_class(api, hinst, self.CLASS)
        self.hwnd = api["user32"].CreateWindowExW(
            WS_EX_LAYERED | WS_EX_TOPMOST | WS_EX_TOOLWINDOW | WS_EX_NOACTIVATE,
            self.CLASS, "", WS_POPUP, 0, 0, PAD_PX, PAD_PX, None, None, hinst, None)
        # Alpha 1, not 0: unseen, but still a window for a drag to rest on.
        api["user32"].SetLayeredWindowAttributes(self.hwnd, 0, 1, LWA_ALPHA)
        self._vtbl = _DropVtbl(_QI(self._query_interface), _REF(self._add_ref),
                               _REF(self._release), _DRAGENTER(self._drag_enter),
                               _DRAGOVER(self._drag_over), _DRAGLEAVE(self._drag_leave),
                               _DRAGENTER(self._drop))
        self._object = _DropObject(ctypes.pointer(self._vtbl))
        self.ptr = ctypes.addressof(self._object)
        self.registered = api["ole32"].RegisterDragDrop(self.hwnd, self.ptr) == S_OK

    def close(self) -> None:
        """Gone for good: Windows lets go of the drop target - before the
        objects it points into can be freed - and the window goes."""
        api = _api()
        if self.registered:
            api["ole32"].RevokeDragDrop(self.hwnd)
            self.registered = False
        if self.hwnd:
            api["user32"].DestroyWindow(self.hwnd)
            self.hwnd = None

    def show(self, on: bool, at: str = "parked") -> None:
        """Up where this computer parks its pointer while driving another
        ("parked"), or round where the pointer is ("pointer": left at the
        edge by the computer that was driving this one) - and the pointer
        moved onto it, so that Windows' drag looks at what is under it
        again; it does when the pointer moves. Or down."""
        api = _api()
        if not self.hwnd:
            return
        self.shown = bool(on)
        if not on:
            api["user32"].ShowWindow(self.hwnd, SW_HIDE)
            return
        cx, cy = self.spot(at)
        api["user32"].SetWindowPos(self.hwnd, HWND_TOPMOST, cx - PAD_PX // 2,
                                   cy - PAD_PX // 2, PAD_PX, PAD_PX,
                                   SWP_NOACTIVATE | SWP_SHOWWINDOW)
        api["user32"].SetCursorPos(cx, cy + 1)
        api["user32"].SetCursorPos(cx, cy)

    def spot(self, at: str):
        """The pad's middle: where capture_win parks the pointer, or the
        pointer itself - kept far enough inside its screen for the whole pad
        to be on it."""
        api = _api()
        u = api["user32"]
        if at == "pointer":
            pt = W.POINT()
            if u.GetCursorPos(ctypes.byref(pt)):
                info = _MONITORINFO()
                info.cbSize = ctypes.sizeof(_MONITORINFO)
                mon = u.MonitorFromPoint(pt, MONITOR_DEFAULTTONEAREST)
                if not (mon and u.GetMonitorInfoW(mon, ctypes.byref(info))):
                    return pt.x, pt.y
                r, half = info.rcMonitor, PAD_PX // 2
                return (min(max(pt.x, r.left + half), r.right - half),
                        min(max(pt.y, r.top + half), r.bottom - half))
        return u.GetSystemMetrics(0) // 2, u.GetSystemMetrics(1) // 2

    # -------------------------------------------------------- IDropTarget
    def _query_interface(self, this, riid, ppv):
        if not ppv:
            return E_POINTER
        if riid and bytes(riid.contents) in (IID_UNKNOWN, IID_DROPTARGET):
            ppv[0] = this
            self.refs += 1
            return S_OK
        ppv[0] = None
        return E_NOINTERFACE

    def _add_ref(self, this):
        self.refs += 1
        return self.refs

    def _release(self, this):
        self.refs = max(0, self.refs - 1)
        return self.refs

    def _effect(self, pdw):
        if pdw:
            pdw[0] = DROPEFFECT_COPY if self.paths else DROPEFFECT_NONE

    def _drag_enter(self, this, dataobj, keys, point, pdw):
        try:
            self.paths = read_hdrop(dataobj) if dataobj else []
            if self.paths:
                self.tell("dragging", self.paths)
        except Exception:
            self.paths = []
        self._effect(pdw)
        return S_OK

    def _drag_over(self, this, keys, point, pdw):
        self._effect(pdw)
        return S_OK

    def _drag_leave(self, this):
        if self.paths:
            self.tell("drag_left", [])
        self.paths = []
        return S_OK

    def _drop(self, this, dataobj, keys, point, pdw):
        try:
            paths = (read_hdrop(dataobj) if dataobj else []) or self.paths
        except Exception:
            paths = self.paths
        self.paths = paths
        self._effect(pdw)                   # copy - so nothing is taken away here
        self.paths = []
        if paths:
            self.tell("dropped", paths)
        return S_OK


def run(ch) -> int:
    """The helper's life: offers from the service become promises on this
    clipboard - one refused for a moment is tried again (PUT_S); when
    something else is copied, the service is told; the drop pad goes up and
    down as it says."""
    api = _api()
    try:
        # Real pixels, as capture_win counts them: the pad must be exactly
        # where that parks the pointer.
        aware = api["user32"].SetProcessDpiAwarenessContext
        aware.argtypes, aware.restype = [ctypes.c_void_p], W.BOOL
        aware(ctypes.c_void_p(-4))
    except AttributeError:
        pass
    api["ole32"].OleInitialize(None)
    tid = api["kernel32"].GetCurrentThreadId()
    inbox = queue.Queue()
    now = {"promise": None}             # the one on offer
    # One the clipboard refused, tried again at each look until PUT_S: since
    # when, and the clipboard's change count just before it was first tried.
    # If that count moves meanwhile, something was copied here, and is newer.
    # (Measured: a program filling in, when asked, a copy it made earlier
    # does not move it.)
    waiting = {"promise": None, "since": 0.0, "count": 0}
    promises = {}                       # seq -> Promise, while anything holds it
    grave = []                          # let go of a tick ago; freed at the next
    def say(msg):
        try:
            ch.send(msg)
        except Exception:
            pass                # the service has gone: the reader says so

    pad = Pad(lambda kind, paths: say({"t": kind, "paths": paths, "gen": pad.gen}))
    # Files another computer is dragging, while the pointer is here: their
    # picture follows it (dragpic_win), on a timer of its own.
    picture = dragpic_win.Picture()
    follow = {"timer": 0}
    linger = {"timer": 0}               # the pad's, from "down" to down
    settle = {"timer": 0, "gen": 0}     # from shown to "up" said

    def stop_linger():
        if linger["timer"]:
            api["user32"].KillTimer(None, linger["timer"])
            linger["timer"] = 0

    def stop_settle():
        if settle["timer"]:
            api["user32"].KillTimer(None, settle["timer"])
            settle["timer"] = 0

    def ask(seq, index=None):
        # The paste - or, once it has begun, the file Explorer waits on: the
        # other computer sends it next (files.Offer.pieces).
        say({"t": "paste", "seq": seq} if index is None
            else {"t": "want", "seq": seq, "i": int(index)})

    def let_go(promise):
        # Off the clipboard: the service is told, and the helper's own hold
        # goes. A paste still taking from it keeps it until it is done.
        promise.hold(False)
        say({"t": "released", "seq": promise.seq})

    def tell(text):
        # For the service's log: this helper's own output goes nowhere
        # (winsvc.start_as_person keeps none).
        say({"t": "log", "msg": text})

    def on(promise):
        old, now["promise"] = now["promise"], promise
        if old is not None and old is not promise:
            let_go(old)

    def put(promise):
        # Offered: onto the clipboard - or, refused because another program
        # has it open just then, waiting for the next look to try again.
        # Never a wait here: this is the thread Windows calls every promise
        # on, a paste still taking from an older one included.
        behind = waiting["promise"]
        waiting["promise"] = None
        if behind is not None and behind is not promise:
            let_go(behind)              # a newer copy: the one waiting gives way
        count = api["user32"].GetClipboardSequenceNumber()
        if api["ole32"].OleSetClipboard(promise.ptr) == S_OK:
            on(promise)
        elif api["ole32"].OleIsCurrentClipboard(promise.ptr) != S_OK:
            if now["promise"] is promise:
                now["promise"] = None
            waiting.update(promise=promise, since=time.monotonic(), count=count)

    def put_again():
        # At a look: the promise the clipboard refused, tried again - unless
        # something was copied here meanwhile, which a paste must give, and
        # which the promise must not be put over once the clipboard is free.
        promise = waiting["promise"]
        if promise is None:
            return
        who = promise.who or "another computer"
        what = {"files": "the files", "text": "the text", "image": "the image"}[promise.kind]
        if api["user32"].GetClipboardSequenceNumber() != waiting["count"]:
            waiting["promise"] = None
            tell(f"{what} {who} copied did not go on the clipboard: something "
                 f"was copied here while it was busy, and that is newer")
            let_go(promise)
            return
        hr = api["ole32"].OleSetClipboard(promise.ptr)
        waited = time.monotonic() - waiting["since"]
        if hr == S_OK:
            waiting["promise"] = None
            on(promise)
        elif waited >= PUT_S:
            waiting["promise"] = None
            if hr == CLIPBRD_E_CANT_OPEN:
                why = f"another program had it open for {waited:.1f} s"
            else:
                why = f"Windows refused them for {waited:.1f} s"
            tell(f"{what} {who} copied could not go on the clipboard: {why} "
                 f"(0x{hr & 0xFFFFFFFF:08X})")
            let_go(promise)

    def reader():
        while True:
            msg = ch.recv()
            if msg is None:
                break
            if msg.get("t") in ("offer", "pad", "picture"):
                inbox.put(msg)
                api["user32"].PostThreadMessageW(tid, WM_APP, 0, 0)
                continue
            promise = promises.get(msg.get("seq"))
            if promise is not None:
                promise.event(msg)
        # The service has gone: a paste waiting for it would wait for nothing.
        for promise in list(promises.values()):
            promise.event({"t": "failed", "why": "Nishro Link has stopped"})
        inbox.put(None)
        api["user32"].PostThreadMessageW(tid, WM_APP, 0, 0)

    threading.Thread(target=reader, daemon=True, name="paste-reader").start()
    api["user32"].SetTimer(None, 0, CHECK_MS, None)
    msg = W.MSG()
    while api["user32"].GetMessageW(ctypes.byref(msg), None, 0, 0) > 0:
        if msg.message == WM_APP:
            while True:
                try:
                    offer = inbox.get_nowait()
                except queue.Empty:
                    break
                if offer is None:
                    if now["promise"] is not None and \
                            api["ole32"].OleIsCurrentClipboard(now["promise"].ptr) == S_OK:
                        api["ole32"].OleSetClipboard(None)  # nobody left to keep it
                    api["user32"].PostQuitMessage(0)
                    break
                if offer.get("t") == "pad":
                    stop_linger()
                    if offer.get("on"):
                        pad.gen = int(offer.get("gen") or 0)
                        pad.show(True, str(offer.get("at") or "parked"))
                        stop_settle()
                        settle["gen"] = pad.gen
                        settle["timer"] = api["user32"].SetTimer(
                            None, 0, PAD_SETTLE_MS, None)
                    elif offer.get("linger", True):
                        linger["timer"] = api["user32"].SetTimer(
                            None, 0, PAD_LINGER_MS, None)
                    else:
                        stop_settle()
                        pad.show(False)     # come home: a drop here is not ours
                    continue
                if offer.get("t") == "picture":
                    info = offer.get("info")
                    try:
                        if info:
                            picture.show(info)
                        else:
                            picture.hide()
                    except Exception:
                        # No picture is better than a stuck one - or than a
                        # helper gone, and the paste with it.
                        picture.hide()
                    if picture.shown and not follow["timer"]:
                        follow["timer"] = api["user32"].SetTimer(
                            None, 0, dragpic_win.FOLLOW_MS, None)
                    elif not picture.shown and follow["timer"]:
                        api["user32"].KillTimer(None, follow["timer"])
                        follow["timer"] = 0
                    continue
                seq = offer.get("seq")
                promise = promises.get(seq)
                if promise is None:
                    promise = promises[seq] = Promise(seq, offer.get("who"), ask,
                                                      str(offer.get("kind") or "files"))
                promise.hold(True)
                put(promise)
        elif msg.message == WM_TIMER and follow["timer"] and msg.wParam == follow["timer"]:
            picture.follow()
        elif msg.message == WM_TIMER and linger["timer"] and msg.wParam == linger["timer"]:
            stop_linger()
            stop_settle()
            pad.show(False)
        elif msg.message == WM_TIMER and settle["timer"] and msg.wParam == settle["timer"]:
            stop_settle()
            if pad.shown:
                say({"t": "pad_up", "gen": settle["gen"]})
        elif msg.message == WM_TIMER:
            put_again()
            promise = now["promise"]
            if promise is not None and \
                    api["ole32"].OleIsCurrentClipboard(promise.ptr) != S_OK:
                now["promise"] = None   # something else was copied
                let_go(promise)
            cancel_stopped(promises, say)   # Explorer's Cancel: the copy stops over there
            # Freed here, a tick after the last hold went - never inside one
            # of Windows' calls into it, which may be what let it go.
            grave.clear()
            for stream in [s for s in _STREAMS if s.refs <= 0]:
                _STREAMS.remove(stream)
                grave.append(stream)
            for seq, promise in list(promises.items()):
                if promise.refs <= 0:
                    del promises[seq]
                    grave.append(promise)
                    say({"t": "gone", "seq": seq})
        api["user32"].TranslateMessage(ctypes.byref(msg))
        api["user32"].DispatchMessageW(ctypes.byref(msg))
    pad.close()
    picture.close()
    api["ole32"].OleUninitialize()
    return 0
