"""Windows plumbing for the service: its entry point, the agent it starts in
the console session, and which desktop is showing.

All through ctypes, the same calls Input Leap and Mouse Without Borders make:

  StartServiceCtrlDispatcherW   run as a real service, stopped cleanly by the
                                Service Control Manager
  WTSGetActiveConsoleSessionId  the session in front of the screen
  DuplicateTokenEx +            our own SYSTEM token, moved into that session
  SetTokenInformation           (needs SE_TCB_NAME, which LocalSystem holds)
  CreateProcessAsUserW          the agent, on "winsta0\\<desktop>" - Default,
                                or Winlogon for the lock and login screens
  OpenInputDesktop              the desktop that is showing now
"""
from __future__ import annotations

import ctypes
import sys
import threading
from ctypes import wintypes

SERVICE_NAME = "NishroLink"

if sys.platform == "win32":
    advapi32 = ctypes.WinDLL("advapi32", use_last_error=True)
    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    user32 = ctypes.WinDLL("user32", use_last_error=True)

# ------------------------------------------------------------------ service
SERVICE_WIN32_OWN_PROCESS = 0x10
SERVICE_STOPPED, SERVICE_START_PENDING, SERVICE_STOP_PENDING, SERVICE_RUNNING = 1, 2, 3, 4
SERVICE_ACCEPT_STOP, SERVICE_ACCEPT_SHUTDOWN = 0x1, 0x4
SERVICE_CONTROL_STOP, SERVICE_CONTROL_INTERROGATE, SERVICE_CONTROL_SHUTDOWN = 1, 4, 5
ERROR_FAILED_SERVICE_CONTROLLER_CONNECT = 1063
ERROR_CALL_NOT_IMPLEMENTED = 120


class SERVICE_STATUS(ctypes.Structure):
    _fields_ = [("dwServiceType", wintypes.DWORD),
                ("dwCurrentState", wintypes.DWORD),
                ("dwControlsAccepted", wintypes.DWORD),
                ("dwWin32ExitCode", wintypes.DWORD),
                ("dwServiceSpecificExitCode", wintypes.DWORD),
                ("dwCheckPoint", wintypes.DWORD),
                ("dwWaitHint", wintypes.DWORD)]


if sys.platform == "win32":
    _MAIN = ctypes.WINFUNCTYPE(None, wintypes.DWORD,
                               ctypes.POINTER(wintypes.LPWSTR))
    _HANDLER = ctypes.WINFUNCTYPE(wintypes.DWORD, wintypes.DWORD, wintypes.DWORD,
                                  wintypes.LPVOID, wintypes.LPVOID)

    class SERVICE_TABLE_ENTRYW(ctypes.Structure):
        _fields_ = [("lpServiceName", wintypes.LPWSTR), ("lpServiceProc", _MAIN)]


def _types() -> None:
    """Every call's exact types. Without them ctypes passes a Python int as a
    32-bit C int, and handles are 64-bit: the service's status handle was cut
    in half, SetServiceStatus failed, and Windows waited for a start that had
    in fact happened ("StartPending" for ever)."""
    H, D, B = wintypes.HANDLE, wintypes.DWORD, wintypes.BOOL
    advapi32.RegisterServiceCtrlHandlerExW.argtypes = [wintypes.LPCWSTR, _HANDLER,
                                                       wintypes.LPVOID]
    advapi32.RegisterServiceCtrlHandlerExW.restype = H
    advapi32.SetServiceStatus.argtypes = [H, ctypes.POINTER(SERVICE_STATUS)]
    advapi32.SetServiceStatus.restype = B
    advapi32.StartServiceCtrlDispatcherW.argtypes = [ctypes.POINTER(SERVICE_TABLE_ENTRYW)]
    advapi32.StartServiceCtrlDispatcherW.restype = B
    advapi32.OpenProcessToken.argtypes = [H, D, ctypes.POINTER(H)]
    advapi32.OpenProcessToken.restype = B
    advapi32.DuplicateTokenEx.argtypes = [H, D, wintypes.LPVOID, ctypes.c_int,
                                          ctypes.c_int, ctypes.POINTER(H)]
    advapi32.DuplicateTokenEx.restype = B
    advapi32.SetTokenInformation.argtypes = [H, ctypes.c_int, wintypes.LPVOID, D]
    advapi32.SetTokenInformation.restype = B
    advapi32.CreateProcessAsUserW.argtypes = [
        H, wintypes.LPCWSTR, wintypes.LPWSTR, wintypes.LPVOID, wintypes.LPVOID, B,
        D, wintypes.LPVOID, wintypes.LPCWSTR, ctypes.POINTER(STARTUPINFOW),
        ctypes.POINTER(PROCESS_INFORMATION)]
    advapi32.CreateProcessAsUserW.restype = B
    kernel32.GetCurrentProcess.restype = H
    kernel32.GetCurrentThreadId.restype = D
    kernel32.WTSGetActiveConsoleSessionId.restype = D
    kernel32.CloseHandle.argtypes = [H]
    kernel32.WaitForSingleObject.argtypes = [H, D]
    kernel32.WaitForSingleObject.restype = D
    kernel32.TerminateProcess.argtypes = [H, wintypes.UINT]
    user32.GetThreadDesktop.argtypes = [D]
    user32.GetThreadDesktop.restype = H
    user32.OpenInputDesktop.argtypes = [D, B, D]
    user32.OpenInputDesktop.restype = H
    user32.CloseDesktop.argtypes = [H]
    user32.GetUserObjectInformationW.argtypes = [H, ctypes.c_int, wintypes.LPVOID,
                                                 D, ctypes.POINTER(D)]
    user32.GetUserObjectInformationW.restype = B


def _trace(what: str) -> None:
    """A service has no console: what went wrong goes to a file next to its
    log, where someone can find it."""
    import os
    import traceback
    try:
        base = os.path.join(os.environ.get("PROGRAMDATA") or r"C:\ProgramData",
                            "NishroLink")
        os.makedirs(base, exist_ok=True)
        with open(os.path.join(base, "service-error.log"), "a",
                  encoding="utf-8") as f:
            f.write(f"--- {what}\n{traceback.format_exc()}\n")
    except OSError:
        pass


def run_as_service(body, name: str = SERVICE_NAME) -> bool:
    """Hand this process to the Service Control Manager, which calls `body(stop)`
    on its own thread; `stop` is set when Windows asks the service to stop.
    False if this process was not started as a service (started by hand)."""
    stop = threading.Event()
    keep = {}                                  # callbacks must outlive the call

    def report(state, wait_ms=0):
        st = SERVICE_STATUS(SERVICE_WIN32_OWN_PROCESS, state,
                            0 if state == SERVICE_START_PENDING else
                            SERVICE_ACCEPT_STOP | SERVICE_ACCEPT_SHUTDOWN,
                            0, 0, keep.setdefault("check", 0) + 1, wait_ms)
        keep["check"] += 1
        if not advapi32.SetServiceStatus(keep["handle"], ctypes.byref(st)):
            raise ctypes.WinError(ctypes.get_last_error())

    def handler(control, _type, _data, _ctx):
        if control in (SERVICE_CONTROL_STOP, SERVICE_CONTROL_SHUTDOWN):
            report(SERVICE_STOP_PENDING, 5000)
            stop.set()
            return 0
        if control == SERVICE_CONTROL_INTERROGATE:
            return 0
        return ERROR_CALL_NOT_IMPLEMENTED

    def service_main(_argc, _argv):
        try:
            keep["handler"] = _HANDLER(handler)
            keep["handle"] = advapi32.RegisterServiceCtrlHandlerExW(
                name, keep["handler"], None)
            if not keep["handle"]:
                raise ctypes.WinError(ctypes.get_last_error())
            report(SERVICE_START_PENDING, 10000)
            report(SERVICE_RUNNING)
        except Exception:
            _trace("starting the service")
            return
        try:
            body(stop)
        except Exception:
            _trace("the service stopped with an error")
        finally:
            report(SERVICE_STOPPED)

    _types()
    keep["main"] = _MAIN(service_main)
    table = (SERVICE_TABLE_ENTRYW * 2)(SERVICE_TABLE_ENTRYW(name, keep["main"]),
                                        SERVICE_TABLE_ENTRYW(None, _MAIN()))
    if advapi32.StartServiceCtrlDispatcherW(table):
        return True
    if ctypes.get_last_error() == ERROR_FAILED_SERVICE_CONTROLLER_CONNECT:
        return False
    raise ctypes.WinError(ctypes.get_last_error())


# ------------------------------------------------------------------ desktops
UOI_NAME = 2
DESKTOP_READOBJECTS = 0x0001
DESKTOP_SWITCHDESKTOP = 0x0100


def _name(handle) -> str:
    buf = ctypes.create_unicode_buffer(256)
    need = wintypes.DWORD()
    if not user32.GetUserObjectInformationW(handle, UOI_NAME, buf,
                                            ctypes.sizeof(buf), ctypes.byref(need)):
        return ""
    return buf.value


def own_desktop() -> str:
    """The desktop this process was started on."""
    _types()
    return _name(user32.GetThreadDesktop(kernel32.GetCurrentThreadId())) or "Default"


def showing_desktop() -> str:
    """The desktop receiving input now: Default, Winlogon (lock, login, UAC),
    Screen-saver. "" if it cannot be opened."""
    _types()
    h = user32.OpenInputDesktop(0, False, DESKTOP_READOBJECTS)
    if not h:
        return ""
    try:
        return _name(h)
    finally:
        user32.CloseDesktop(h)


# ----------------------------------------------------------- the agent
TOKEN_ALL_ACCESS = 0xF01FF
MAXIMUM_ALLOWED = 0x02000000
SecurityImpersonation, TokenPrimary, TokenSessionId = 2, 1, 12
CREATE_NO_WINDOW, CREATE_UNICODE_ENVIRONMENT = 0x08000000, 0x00000400
STARTF_USESHOWWINDOW, SW_HIDE = 0x1, 0
WAIT_TIMEOUT = 0x102
NO_SESSION = 0xFFFFFFFF


class STARTUPINFOW(ctypes.Structure):
    _fields_ = [("cb", wintypes.DWORD), ("lpReserved", wintypes.LPWSTR),
                ("lpDesktop", wintypes.LPWSTR), ("lpTitle", wintypes.LPWSTR),
                ("dwX", wintypes.DWORD), ("dwY", wintypes.DWORD),
                ("dwXSize", wintypes.DWORD), ("dwYSize", wintypes.DWORD),
                ("dwXCountChars", wintypes.DWORD), ("dwYCountChars", wintypes.DWORD),
                ("dwFillAttribute", wintypes.DWORD), ("dwFlags", wintypes.DWORD),
                ("wShowWindow", wintypes.WORD), ("cbReserved2", wintypes.WORD),
                ("lpReserved2", ctypes.c_void_p), ("hStdInput", wintypes.HANDLE),
                ("hStdOutput", wintypes.HANDLE), ("hStdError", wintypes.HANDLE)]


class PROCESS_INFORMATION(ctypes.Structure):
    _fields_ = [("hProcess", wintypes.HANDLE), ("hThread", wintypes.HANDLE),
                ("dwProcessId", wintypes.DWORD), ("dwThreadId", wintypes.DWORD)]


class Proc:
    def __init__(self, handle, pid):
        self.handle, self.pid = handle, pid

    def alive(self) -> bool:
        return kernel32.WaitForSingleObject(self.handle, 0) == WAIT_TIMEOUT

    def kill(self) -> None:
        if self.handle:
            kernel32.TerminateProcess(self.handle, 1)
            kernel32.CloseHandle(self.handle)
            self.handle = None


def console_session() -> int:
    return kernel32.WTSGetActiveConsoleSessionId()


ERROR_PRIVILEGE_NOT_HELD = 1314


def console_user_sid():
    """The SID ("S-1-5-21-...") of the account signed in at the screen; None
    when nobody is. Only SYSTEM may have another account's token
    (WTSQueryUserToken); anyone else is told so, and is then the person at
    the screen themselves - run as an app rather than as the service."""
    wtsapi32 = ctypes.WinDLL("wtsapi32", use_last_error=True)
    adv = ctypes.WinDLL("advapi32", use_last_error=True)
    k32 = ctypes.WinDLL("kernel32", use_last_error=True)
    H, D = wintypes.HANDLE, wintypes.DWORD
    wtsapi32.WTSQueryUserToken.argtypes = [wintypes.ULONG, ctypes.POINTER(H)]
    wtsapi32.WTSQueryUserToken.restype = wintypes.BOOL
    adv.OpenProcessToken.argtypes = [H, D, ctypes.POINTER(H)]
    adv.OpenProcessToken.restype = wintypes.BOOL
    adv.GetTokenInformation.argtypes = [H, ctypes.c_int, ctypes.c_void_p, D, ctypes.POINTER(D)]
    adv.GetTokenInformation.restype = wintypes.BOOL
    adv.ConvertSidToStringSidW.argtypes = [ctypes.c_void_p, ctypes.POINTER(wintypes.LPWSTR)]
    adv.ConvertSidToStringSidW.restype = wintypes.BOOL
    k32.GetCurrentProcess.restype = H
    k32.CloseHandle.argtypes = [H]
    k32.LocalFree.argtypes = [ctypes.c_void_p]

    token = H()
    if not wtsapi32.WTSQueryUserToken(k32.WTSGetActiveConsoleSessionId(), ctypes.byref(token)):
        if ctypes.get_last_error() != ERROR_PRIVILEGE_NOT_HELD:
            return None                      # the service, and nobody at the screen
        if not adv.OpenProcessToken(k32.GetCurrentProcess(), 0x0008,      # TOKEN_QUERY
                                    ctypes.byref(token)):
            return None
    try:
        need = D()
        adv.GetTokenInformation(token, 1, None, 0, ctypes.byref(need))  # TokenUser
        buf = ctypes.create_string_buffer(need.value or 64)
        if not adv.GetTokenInformation(token, 1, buf, len(buf), ctypes.byref(need)):
            return None
        psid = ctypes.c_void_p.from_buffer(buf).value      # TOKEN_USER.User.Sid
        text = wintypes.LPWSTR()
        if not adv.ConvertSidToStringSidW(psid, ctypes.byref(text)):
            return None
        try:
            return text.value
        finally:
            k32.LocalFree(text)
    finally:
        k32.CloseHandle(token)


class _SECURITY_ATTRIBUTES(ctypes.Structure):
    _fields_ = [("nLength", wintypes.DWORD), ("lpSecurityDescriptor", wintypes.LPVOID),
                ("bInheritHandle", wintypes.BOOL)]


def run_as_person(args, timeout: float = 10.0):
    """What a short program prints, run as the person signed in at the
    screen, in their session - for what Windows shows them and not SYSTEM: a
    file list copied in Explorer is hidden from a SYSTEM process even in their
    session (TESTLOG 2026-10-24). None if nobody is signed in there, or it
    failed or took longer than `timeout`. Not the service - run as the person
    already - it simply runs it."""
    import subprocess
    wtsapi32 = ctypes.WinDLL("wtsapi32", use_last_error=True)
    userenv = ctypes.WinDLL("userenv", use_last_error=True)
    adv = ctypes.WinDLL("advapi32", use_last_error=True)
    k32 = ctypes.WinDLL("kernel32", use_last_error=True)
    H, D, B = wintypes.HANDLE, wintypes.DWORD, wintypes.BOOL
    wtsapi32.WTSQueryUserToken.argtypes = [wintypes.ULONG, ctypes.POINTER(H)]
    wtsapi32.WTSQueryUserToken.restype = B
    userenv.CreateEnvironmentBlock.argtypes = [ctypes.POINTER(wintypes.LPVOID), H, B]
    userenv.CreateEnvironmentBlock.restype = B
    userenv.DestroyEnvironmentBlock.argtypes = [wintypes.LPVOID]
    k32.CreatePipe.argtypes = [ctypes.POINTER(H), ctypes.POINTER(H),
                               ctypes.POINTER(_SECURITY_ATTRIBUTES), D]
    k32.CreatePipe.restype = B
    k32.SetHandleInformation.argtypes = [H, D, D]
    k32.ReadFile.argtypes = [H, wintypes.LPVOID, D, ctypes.POINTER(D), wintypes.LPVOID]
    k32.ReadFile.restype = B
    k32.CloseHandle.argtypes = [H]
    k32.WaitForSingleObject.argtypes = [H, D]
    k32.WaitForSingleObject.restype = D
    k32.TerminateProcess.argtypes = [H, wintypes.UINT]
    adv.CreateProcessAsUserW.argtypes = [
        H, wintypes.LPCWSTR, wintypes.LPWSTR, wintypes.LPVOID, wintypes.LPVOID, B,
        D, wintypes.LPVOID, wintypes.LPCWSTR, ctypes.POINTER(STARTUPINFOW),
        ctypes.POINTER(PROCESS_INFORMATION)]
    adv.CreateProcessAsUserW.restype = B

    token = H()
    if not wtsapi32.WTSQueryUserToken(console_session(), ctypes.byref(token)):
        if ctypes.get_last_error() != ERROR_PRIVILEGE_NOT_HELD:
            return None                      # the service, and nobody at the screen
        try:                                 # not SYSTEM: this is the person
            r = subprocess.run(list(args), capture_output=True, text=True,
                               timeout=timeout, creationflags=CREATE_NO_WINDOW)
        except (OSError, subprocess.SubprocessError):
            return None
        return r.stdout if r.returncode == 0 else None
    env, read, write = wintypes.LPVOID(), H(), H()
    pi = PROCESS_INFORMATION()
    try:
        if not userenv.CreateEnvironmentBlock(ctypes.byref(env), token, False):
            env = wintypes.LPVOID()
        sa = _SECURITY_ATTRIBUTES(ctypes.sizeof(_SECURITY_ATTRIBUTES), None, True)
        if not k32.CreatePipe(ctypes.byref(read), ctypes.byref(write), ctypes.byref(sa), 0):
            return None
        k32.SetHandleInformation(read, 1, 0)       # HANDLE_FLAG_INHERIT: only the write end
        si = STARTUPINFOW()
        si.cb = ctypes.sizeof(si)
        si.lpDesktop = "winsta0\\default"
        si.dwFlags = STARTF_USESHOWWINDOW | 0x100   # STARTF_USESTDHANDLES
        si.wShowWindow = SW_HIDE
        si.hStdOutput = si.hStdError = write
        cmd = ctypes.create_unicode_buffer(subprocess.list2cmdline(list(args)))
        if not adv.CreateProcessAsUserW(token, None, cmd, None, None, True,
                                        CREATE_NO_WINDOW | CREATE_UNICODE_ENVIRONMENT,
                                        env, None, ctypes.byref(si), ctypes.byref(pi)):
            return None
        k32.CloseHandle(write)
        write = H()                                # its end, now: EOF when it exits
        out = bytearray()

        def drain():
            buf, got = ctypes.create_string_buffer(65536), D()
            while k32.ReadFile(read, buf, len(buf), ctypes.byref(got), None) and got.value:
                out.extend(buf.raw[:got.value])
        reader = threading.Thread(target=drain, daemon=True)
        reader.start()
        if k32.WaitForSingleObject(pi.hProcess, int(timeout * 1000)) == WAIT_TIMEOUT:
            k32.TerminateProcess(pi.hProcess, 1)
            return None
        reader.join(2.0)
        return out.decode("utf-8", "replace")
    finally:
        for h in (pi.hProcess, pi.hThread, read, write, token):
            if h:
                k32.CloseHandle(h)
        if env:
            userenv.DestroyEnvironmentBlock(env)


def start_as_person(args):
    """Start a program as the person signed in at the screen, in their
    session, and let it run: a Proc, or None when nobody is signed in there.
    For what must be theirs - the holder of files on their clipboard, which
    Explorer calls back into (paste.py)."""
    import subprocess
    _types()
    wtsapi32 = ctypes.WinDLL("wtsapi32", use_last_error=True)
    userenv = ctypes.WinDLL("userenv", use_last_error=True)
    H, B = wintypes.HANDLE, wintypes.BOOL
    wtsapi32.WTSQueryUserToken.argtypes = [wintypes.ULONG, ctypes.POINTER(H)]
    wtsapi32.WTSQueryUserToken.restype = B
    userenv.CreateEnvironmentBlock.argtypes = [ctypes.POINTER(wintypes.LPVOID), H, B]
    userenv.CreateEnvironmentBlock.restype = B
    userenv.DestroyEnvironmentBlock.argtypes = [wintypes.LPVOID]
    token, env = H(), wintypes.LPVOID()
    if not wtsapi32.WTSQueryUserToken(console_session(), ctypes.byref(token)):
        return None
    try:
        if not userenv.CreateEnvironmentBlock(ctypes.byref(env), token, False):
            env = wintypes.LPVOID()
        si = STARTUPINFOW()
        si.cb = ctypes.sizeof(si)
        si.lpDesktop = "winsta0\\default"
        si.dwFlags = STARTF_USESHOWWINDOW
        si.wShowWindow = SW_HIDE
        pi = PROCESS_INFORMATION()
        cmd = ctypes.create_unicode_buffer(subprocess.list2cmdline(list(args)))
        if not advapi32.CreateProcessAsUserW(token, None, cmd, None, None, False,
                                             CREATE_NO_WINDOW | CREATE_UNICODE_ENVIRONMENT,
                                             env, None, ctypes.byref(si), ctypes.byref(pi)):
            raise ctypes.WinError(ctypes.get_last_error())
        kernel32.CloseHandle(pi.hThread)
        return Proc(pi.hProcess, pi.dwProcessId)
    finally:
        kernel32.CloseHandle(token)
        if env:
            userenv.DestroyEnvironmentBlock(env)


def launch_in_console(cmdline: str, desktop: str = "Default") -> Proc:
    """Start `cmdline` as SYSTEM in the console session, on winsta0\\desktop."""
    _types()
    session = console_session()
    if session == NO_SESSION:
        raise OSError("no console session yet")
    tok, dup = wintypes.HANDLE(), wintypes.HANDLE()
    if not advapi32.OpenProcessToken(kernel32.GetCurrentProcess(), TOKEN_ALL_ACCESS,
                                     ctypes.byref(tok)):
        raise ctypes.WinError(ctypes.get_last_error())
    try:
        if not advapi32.DuplicateTokenEx(tok, MAXIMUM_ALLOWED, None,
                                         SecurityImpersonation, TokenPrimary,
                                         ctypes.byref(dup)):
            raise ctypes.WinError(ctypes.get_last_error())
        sid = wintypes.DWORD(session)
        if not advapi32.SetTokenInformation(dup, TokenSessionId, ctypes.byref(sid),
                                            ctypes.sizeof(sid)):
            raise ctypes.WinError(ctypes.get_last_error())
        si = STARTUPINFOW()
        si.cb = ctypes.sizeof(si)
        si.lpDesktop = f"winsta0\\{desktop}"
        si.dwFlags = STARTF_USESHOWWINDOW
        si.wShowWindow = SW_HIDE
        pi = PROCESS_INFORMATION()
        buf = ctypes.create_unicode_buffer(cmdline)
        if not advapi32.CreateProcessAsUserW(dup, None, buf, None, None, False,
                                             CREATE_NO_WINDOW, None, None,
                                             ctypes.byref(si), ctypes.byref(pi)):
            raise ctypes.WinError(ctypes.get_last_error())
        kernel32.CloseHandle(pi.hThread)
        return Proc(pi.hProcess, pi.dwProcessId)
    finally:
        for h in (tok, dup):
            if h:
                kernel32.CloseHandle(h)
