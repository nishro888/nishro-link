"""Where files from another computer land: the Desktop of the person at the
screen - not of whoever runs Nishro Link.

The service runs as SYSTEM on Windows and as root on Linux, whose own
Desktop nobody looks at. So the person's is asked for: on Windows from the
shell, with the token of the user signed in at the console (the Desktop may
have moved - to OneDrive, say); on Linux from xdg-user-dir inside their
session (it may be called something else - Schreibtisch, Bureau). Run as the
person - from source, as an app - it is simply their own.

On Linux, what root writes is root's: everything that arrives is given to
the person, or they could not move it or delete it. Windows needs nothing:
files written in the person's Desktop take its permissions.
"""
from __future__ import annotations

import contextlib
import ctypes
import os
import posixpath
import subprocess
import sys
from ctypes import wintypes
from pathlib import Path

from . import files, session

ERROR_PRIVILEGE_NOT_HELD = 1314


def desktop() -> str | None:
    """The Desktop folder of the person at the screen; None when nobody is
    signed in, or it cannot be found."""
    if sys.platform == "win32":
        return _windows_known_folder(_DESKTOP)
    return _linux_desktop()


@contextlib.contextmanager
def reading_as_person():
    """Files copied here are read with the rights of the person at the
    screen, on this thread, while this lasts - never the service's: a path
    to a file only SYSTEM may read, copied by someone who may not, must not
    send it to another computer. Windows: the service takes on their
    identity for the moment (impersonation, per thread). Linux: the
    thread's file identity becomes theirs - user, group and groups - while
    root's stays everywhere else (_reading_as). Run as the person already,
    nothing changes. Nobody signed in, or no way to be them: OSError."""
    if sys.platform != "win32":
        if not session.running_as_root():
            yield
            return
        who = _person_identity()
        if who is None:
            raise OSError("nobody is signed in on this computer to read the files as")
        with _reading_as(*who):
            yield
        return
    import ctypes
    from ctypes import wintypes
    wts = ctypes.WinDLL("wtsapi32", use_last_error=True)
    adv = ctypes.WinDLL("advapi32", use_last_error=True)
    k32 = ctypes.WinDLL("kernel32", use_last_error=True)
    wts.WTSQueryUserToken.argtypes = [wintypes.ULONG, ctypes.POINTER(wintypes.HANDLE)]
    wts.WTSQueryUserToken.restype = wintypes.BOOL
    adv.ImpersonateLoggedOnUser.argtypes = [wintypes.HANDLE]
    adv.ImpersonateLoggedOnUser.restype = wintypes.BOOL
    adv.RevertToSelf.restype = wintypes.BOOL
    k32.CloseHandle.argtypes = [wintypes.HANDLE]
    k32.WTSGetActiveConsoleSessionId.restype = wintypes.DWORD
    token = wintypes.HANDLE()
    if not wts.WTSQueryUserToken(k32.WTSGetActiveConsoleSessionId(), ctypes.byref(token)):
        if ctypes.get_last_error() == ERROR_PRIVILEGE_NOT_HELD:
            yield                            # not SYSTEM: this is the person
            return
        raise OSError("nobody is signed in on this computer to read the files as")
    try:
        if not adv.ImpersonateLoggedOnUser(token):
            raise ctypes.WinError(ctypes.get_last_error())
        try:
            yield
        finally:
            adv.RevertToSelf()
    finally:
        k32.CloseHandle(token)


@contextlib.contextmanager
def writing_as_person():
    """Files that arrive here are written with the rights of the person at
    the screen, on this thread, while this lasts. Linux: the same change of
    file identity as reading (reading_as_person) - what is made is theirs as
    it is made, and only where they could write it themselves: root writing
    into a folder of theirs could be led elsewhere by a link put in its
    place. Windows: nothing changes - the service writes into the person's
    own folders, whose permissions give them what is there. Run as the
    person already, nothing changes. Nobody signed in: OSError."""
    if sys.platform == "win32" or not session.running_as_root():
        yield
        return
    who = _person_identity()
    if who is None:
        raise OSError("nobody is signed in on this computer to save the files for")
    with _reading_as(*who):
        yield


def paste_folder() -> str:
    """Where files copied on another computer wait while a paste takes them
    (paste.py): out of sight, in the person's own local data - Windows'
    LocalAppData, Linux's ~/.cache - and theirs. FilesError when nobody is
    signed in."""
    if sys.platform == "win32":
        top = _windows_known_folder(_LOCAL_APP_DATA)
        folder = Path(top) / "NishroLink" / "Pasting" if top else None
    else:
        home = _home()
        folder = Path(home) / ".cache" / "nishro-link" / "pasting" if home else None
    if folder is None:
        raise files.FilesError("nobody is signed in on this computer to paste for")
    made, p = [], folder
    while not p.exists() and p != p.parent:
        made.append(p)
        p = p.parent
    folder.mkdir(parents=True, exist_ok=True)
    # The folder itself always, not only when made here: what arrives is
    # written into it as the person (writing_as_person).
    give_to_person([folder] + made[1:], whole=False)
    return str(folder)


def files_folder() -> str:
    """Desktop > Nishro Link Files, made if need be, and the person's.
    FilesError when there is no one to give the files to."""
    top = desktop()
    if not top:
        raise files.FilesError("nobody is signed in on this computer to receive files")
    folder = Path(top) / files.FOLDER
    made, p = [], folder
    while not p.exists() and p != p.parent:
        made.append(p)
        p = p.parent
    folder.mkdir(parents=True, exist_ok=True)
    # The folder itself always, not only when made here: what arrives is
    # written into it as the person (writing_as_person).
    give_to_person([folder] + made[1:], whole=False)
    return str(folder)


def give_to_person(paths, whole: bool = True) -> None:
    """Make what root wrote the person's - folders with all they hold, or
    `whole` False, only themselves. Only as the service on Linux; anywhere
    else it is theirs already."""
    if not session.running_as_root():     # never so on Windows
        return
    who = _person()
    if who is None:
        return
    uid, gid = who
    for top in paths:
        top = str(top)
        _chown(top, uid, gid)
        if whole and os.path.isdir(top) and not os.path.islink(top):
            for root, dirs, names in os.walk(top):
                for name in dirs + names:
                    _chown(os.path.join(root, name), uid, gid)


# ------------------------------------------------------------------ Linux
# The system calls that change the identity the kernel checks file access
# against, for ONE thread: the raw calls, by number. glibc's own wrappers
# for setgroups (and setuid and the rest) change every thread of the
# process at once, by POSIX; the service's other threads must stay root.
# By machine: setfsuid, setfsgid, setgroups.
_FS_CALLS = {"x86_64": (122, 123, 116), "aarch64": (151, 152, 159)}


def _person_identity():
    """(uid, gid, groups) of the person at the screen, or None."""
    s = session.active()
    if s is None:
        return None
    try:
        import pwd
        gid = pwd.getpwnam(s["user"]).pw_gid
        return s["uid"], gid, os.getgrouplist(s["user"], gid)
    except (KeyError, ImportError, OSError):
        return None


@contextlib.contextmanager
def _reading_as(uid: int, gid: int, groups):
    """This thread checks file access as uid/gid/groups until the end -
    and root's capabilities to read anything go with it: the kernel drops
    them while the file user is not root, and gives them back after."""
    import ctypes
    import platform
    calls = _FS_CALLS.get(platform.machine())
    if calls is None:
        raise OSError(f"cannot read files as the person on {platform.machine()}")
    fsuid, fsgid, setgroups = calls
    libc = ctypes.CDLL(None, use_errno=True)
    libc.syscall.restype = ctypes.c_long
    L, U = ctypes.c_long, ctypes.c_uint

    def call(number, *args):
        return libc.syscall(L(number), *args)

    def groups_to(ids):
        arr = (U * max(1, len(ids)))(*ids)
        if call(setgroups, L(len(ids)), arr) != 0:
            raise OSError(ctypes.get_errno(), "could not take on the person's groups")
    before = os.getgroups()
    groups_to(list(groups))
    try:
        call(fsgid, U(gid))
        call(fsuid, U(uid))
        # setfsuid says nothing of a failure: asked back - an id that is no
        # id changes nothing and gives the current one.
        if call(fsuid, U(0xFFFFFFFF)) != uid or call(fsgid, U(0xFFFFFFFF)) != gid:
            raise OSError("could not take on the person's identity")
        yield
    finally:
        call(fsuid, U(0))
        call(fsgid, U(0))
        groups_to(before)


def _person():
    """(uid, gid) of the person at the screen, or None."""
    s = session.active()
    if s is None:
        return None
    try:
        import pwd
        return s["uid"], pwd.getpwnam(s["user"]).pw_gid
    except (KeyError, ImportError):
        return None


def _home() -> str | None:
    if not session.running_as_root():
        return os.path.expanduser("~")
    s = session.active()
    if s is None:
        return None
    try:
        import pwd
        return pwd.getpwnam(s["user"]).pw_dir
    except (KeyError, ImportError):
        return None


def _linux_desktop() -> str | None:
    home = _home()
    if home is None:
        return None                   # the service, and nobody signed in
    try:
        r = session.run(["env", f"HOME={home}", "xdg-user-dir", "DESKTOP"],
                        capture_output=True, text=True, timeout=5)
        found = r.stdout.strip() if r.returncode == 0 else ""
    except (OSError, subprocess.SubprocessError, LookupError):
        found = ""
    return found if found.startswith("/") else posixpath.join(home, "Desktop")


def _chown(path: str, uid: int, gid: int) -> None:
    try:
        os.chown(path, uid, gid, follow_symlinks=False)
    except OSError:
        pass


# ---------------------------------------------------------------- Windows
# Known folders, by their FOLDERID.
_DESKTOP = "B4BFCC3A-DB2C-424C-B029-7FE99A87C641"
_LOCAL_APP_DATA = "F1B32785-6FBA-4FCF-9D55-7B8E7F157091"


class GUID(ctypes.Structure):
    # Made once, here: POINTER() keeps every type it is given for ever, so one
    # made at each call was never freed (bangla_gate.PROCESSENTRY32W).
    _fields_ = [("Data1", wintypes.DWORD), ("Data2", wintypes.WORD),
                ("Data3", wintypes.WORD), ("Data4", ctypes.c_ubyte * 8)]


def _windows_known_folder(folder_id: str) -> str | None:
    """A known folder of the person at the screen - their Desktop, their
    LocalAppData - wherever it has been moved to (OneDrive, say)."""
    import uuid

    wanted = GUID()
    ctypes.memmove(ctypes.byref(wanted), uuid.UUID(folder_id).bytes_le, 16)
    shell32 = ctypes.WinDLL("shell32")
    ole32 = ctypes.WinDLL("ole32")
    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    wtsapi32 = ctypes.WinDLL("wtsapi32", use_last_error=True)
    shell32.SHGetKnownFolderPath.argtypes = [ctypes.POINTER(GUID), wintypes.DWORD,
                                             wintypes.HANDLE, ctypes.POINTER(ctypes.c_wchar_p)]
    shell32.SHGetKnownFolderPath.restype = ctypes.c_long
    wtsapi32.WTSQueryUserToken.argtypes = [wintypes.ULONG, ctypes.POINTER(wintypes.HANDLE)]
    wtsapi32.WTSQueryUserToken.restype = wintypes.BOOL
    kernel32.WTSGetActiveConsoleSessionId.restype = wintypes.DWORD
    ole32.CoTaskMemFree.argtypes = [ctypes.c_void_p]

    # Only SYSTEM may have another user's token. Anyone else is told so, and
    # then their own Desktop is the right one.
    token = wintypes.HANDLE()
    if not wtsapi32.WTSQueryUserToken(kernel32.WTSGetActiveConsoleSessionId(),
                                      ctypes.byref(token)):
        if ctypes.get_last_error() != ERROR_PRIVILEGE_NOT_HELD:
            return None               # the service, and nobody signed in at the screen
        token = wintypes.HANDLE()
    path = ctypes.c_wchar_p()
    try:
        if shell32.SHGetKnownFolderPath(ctypes.byref(wanted), 0, token,
                                        ctypes.byref(path)) != 0:
            return None
        return path.value
    finally:
        if path:
            ole32.CoTaskMemFree(path)
        if token:
            kernel32.CloseHandle(token)
