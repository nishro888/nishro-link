"""Pasting files from another computer on Windows (paste_win.py), through the
real clipboard and OLE: the helper runs in a process of its own, as it does
for real, and this test is both the service that feeds it and the program
that pastes - asking the clipboard for the list and each file's contents
exactly as Explorer does (FileGroupDescriptorW, FileContents as a stream).
The person's clipboard is put back however the test ends. Skipped off
Windows.
"""
import contextlib
import ctypes
import os
import secrets
import socket
import struct
import subprocess
import sys
import threading
import time
from ctypes import wintypes as W

import pytest

if sys.platform != "win32":
    pytest.skip("Windows only", allow_module_level=True)

from link import clip, protocol                                  # noqa: E402
from link.paste_win import FORMATETC, STGMEDIUM, FILEDESCRIPTORW  # noqa: E402

REPO = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
HRESULT = ctypes.c_long
TYMED_HGLOBAL, TYMED_ISTREAM = 1, 4

ole32, user32, kernel32 = ctypes.WinDLL("ole32"), ctypes.WinDLL("user32"), ctypes.WinDLL("kernel32")
ole32.OleInitialize.argtypes = [ctypes.c_void_p]
ole32.OleGetClipboard.argtypes = [ctypes.POINTER(ctypes.c_void_p)]
ole32.ReleaseStgMedium.argtypes = [ctypes.POINTER(STGMEDIUM)]
user32.RegisterClipboardFormatW.argtypes = [W.LPCWSTR]
user32.RegisterClipboardFormatW.restype = W.UINT
user32.IsClipboardFormatAvailable.argtypes = [W.UINT]
kernel32.GlobalLock.argtypes = [W.HGLOBAL]
kernel32.GlobalLock.restype = ctypes.c_void_p
kernel32.GlobalSize.argtypes = [W.HGLOBAL]
kernel32.GlobalSize.restype = ctypes.c_size_t
kernel32.GlobalUnlock.argtypes = [W.HGLOBAL]
CF_DESCRIPTOR = user32.RegisterClipboardFormatW("FileGroupDescriptorW")
CF_CONTENTS = user32.RegisterClipboardFormatW("FileContents")
CF_EFFECT = user32.RegisterClipboardFormatW("Preferred DropEffect")


def call(obj, index, *args, types=()):
    vtbl = ctypes.cast(obj, ctypes.POINTER(ctypes.POINTER(ctypes.c_void_p)))[0]
    return ctypes.WINFUNCTYPE(HRESULT, ctypes.c_void_p, *types)(vtbl[index])(obj, *args)


def release(obj):
    vtbl = ctypes.cast(obj, ctypes.POINTER(ctypes.POINTER(ctypes.c_void_p)))[0]
    ctypes.WINFUNCTYPE(W.ULONG, ctypes.c_void_p)(vtbl[2])(obj)


def get_data(dataobj, cf, tymed, lindex=-1):
    fe = FORMATETC(cf, None, 1, lindex, tymed)
    med = STGMEDIUM()
    hr = call(dataobj, 3, ctypes.byref(fe), ctypes.byref(med),
              types=(ctypes.POINTER(FORMATETC), ctypes.POINTER(STGMEDIUM)))
    return hr, med


def hglobal_bytes(med) -> bytes:
    p = kernel32.GlobalLock(med.u)
    try:
        return ctypes.string_at(p, kernel32.GlobalSize(med.u))
    finally:
        kernel32.GlobalUnlock(med.u)
        ole32.ReleaseStgMedium(ctypes.byref(med))


def stream_bytes(med) -> bytes:
    out, buf, got = bytearray(), ctypes.create_string_buffer(65536), W.ULONG()
    while True:
        hr = call(med.u, 3, buf, len(buf), ctypes.byref(got),
                  types=(ctypes.c_void_p, W.ULONG, ctypes.POINTER(W.ULONG)))
        if hr < 0:
            raise OSError(f"Read failed 0x{hr & 0xFFFFFFFF:08X}")
        out.extend(buf.raw[:got.value])
        if got.value == 0 or hr == 1:
            break
    ole32.ReleaseStgMedium(ctypes.byref(med))
    return bytes(out)


class FakeService:
    """The service's side of the helper's channel (paste.py), played by the
    test: it starts the helper, and answers its paste from a folder."""

    def __init__(self, staging, items, paths, fails=None, hold=False, code=None, skips=None,
                 value=None):
        self.staging, self.items, self.paths, self.fails = staging, items, paths, fails
        self.value = value              # text, or base64 of an image: what a paste gets
        self.skips = skips or {}        # index -> why: files that will not come
        self.hold = hold                # the files come only when land() is called
        self.held = []
        self.got = []
        self.token = secrets.token_hex(8)
        self.srv = socket.socket()
        self.srv.bind(("127.0.0.1", 0))
        self.srv.listen(1)
        self.proc = subprocess.Popen(
            [sys.executable, "-c", code or ("import sys; from link import paste; "
                                            "sys.exit(paste.helper_main(int(sys.argv[1]), "
                                            "sys.argv[2]))"),
             str(self.srv.getsockname()[1]), self.token], cwd=REPO)
        self.srv.settimeout(20)
        sock, _ = self.srv.accept()
        sock.settimeout(None)
        self.ch = protocol.LineChannel(sock)
        hello = self.ch.recv()
        assert hello and hello.get("token") == self.token
        threading.Thread(target=self._read, daemon=True).start()

    def _read(self):
        while True:
            try:
                msg = self.ch.recv()
            except OSError:
                return                          # stopped
            if msg is None:
                return
            self.got.append(msg)
            if msg.get("t") == "paste" and self.fails:
                self.ch.send({"t": "failed", "seq": msg["seq"], "why": self.fails})
            elif msg.get("t") == "paste" and self.value is not None:
                v, n = self.value, 3            # in pieces, as the service sends it
                step = -(-len(v) // n) or 1
                for i in range(n):
                    self.ch.send({"t": "value", "seq": msg["seq"], "i": i, "n": n,
                                  "v": v[i * step:(i + 1) * step]})
            elif msg.get("t") == "paste":
                seq = msg["seq"]
                self.ch.send({"t": "listed", "seq": seq, "items": self.items})
                for i, why in self.skips.items():   # known at once: no landing awaited
                    self.ch.send({"t": "skipped", "seq": seq, "i": i, "why": why})
                if self.hold:
                    self.held.append(seq)
                    continue
                self._land(seq)

    def _land(self, seq):
        for i, path in self.paths.items():
            time.sleep(0.05)                    # files arrive one after another
            self.ch.send({"t": "landed", "seq": seq, "i": i, "path": path})
        self.ch.send({"t": "done", "seq": seq, "tops": []})

    def land(self):
        held, self.held = self.held, []
        for seq in held:
            self._land(seq)

    def offer(self, seq, kind=None):
        msg = {"t": "offer", "seq": seq, "who": "aio", "bytes": 1}
        if kind is not None:
            msg["kind"] = kind
        self.ch.send(msg)

    def stop(self):
        self.ch.close()
        try:
            self.proc.wait(10)
        except subprocess.TimeoutExpired:
            self.proc.kill()


def wait(cond, what, timeout=10.0):
    end = time.monotonic() + timeout
    while time.monotonic() < end:
        if cond():
            return
        time.sleep(0.05)
    pytest.fail(f"timed out waiting for {what}")


@pytest.fixture
def borrowed_clipboard():
    """The person's clipboard, put back afterwards whatever happens."""
    saved = clip.get()
    try:
        yield
    finally:
        try:
            clip.set(saved if saved else "")
        except Exception:
            pass


@pytest.fixture
def copy(tmp_path):
    top = tmp_path / "staging"
    (top / "Album" / "inner").mkdir(parents=True)
    photo = top / "Album" / "inner" / "photo.bin"
    photo.write_bytes(os.urandom(300_000))
    letter = top / "letter.txt"
    letter.write_bytes(b"dear aio")
    items = [{"p": "Album", "s": 0, "d": True}, {"p": "Album/inner", "s": 0, "d": True},
             {"p": "Album/inner/photo.bin", "s": 300_000, "d": False},
             {"p": "letter.txt", "s": 8, "d": False}]
    return top, items, {2: str(photo), 3: str(letter)}


def test_a_paste_gets_the_list_then_every_file_as_explorer_asks(borrowed_clipboard, copy):
    top, items, paths = copy
    service = FakeService(top, items, paths)
    try:
        service.offer(7)
        wait(lambda: user32.IsClipboardFormatAvailable(CF_DESCRIPTOR),
             "the promise on the clipboard")
        assert user32.IsClipboardFormatAvailable(CF_CONTENTS)
        assert not any(m.get("t") == "paste" for m in service.got), \
            "nothing is asked for until something pastes"
        ole32.OleInitialize(None)
        dataobj = ctypes.c_void_p()
        assert ole32.OleGetClipboard(ctypes.byref(dataobj)) == 0
        try:
            hr, med = get_data(dataobj, CF_EFFECT, TYMED_HGLOBAL)
            assert hr == 0 and struct.unpack("<I", hglobal_bytes(med)[:4])[0] == 1, \
                "a paste copies, never moves"
            hr, med = get_data(dataobj, CF_DESCRIPTOR, TYMED_HGLOBAL)
            assert hr == 0
            raw = hglobal_bytes(med)
            n = struct.unpack("<I", raw[:4])[0]
            fds = [FILEDESCRIPTORW.from_buffer_copy(raw, 4 + i * 592) for i in range(n)]
            assert [fd.cFileName for fd in fds] == ["Album", "Album\\inner",
                                                     "Album\\inner\\photo.bin", "letter.txt"]
            assert [bool(fd.dwFileAttributes & 0x10) for fd in fds] == [True, True, False, False]
            assert fds[2].nFileSizeLow == 300_000
            assert [m["t"] for m in service.got].count("paste") == 1
            for i, path in paths.items():
                hr, med = get_data(dataobj, CF_CONTENTS, TYMED_ISTREAM, lindex=i)
                assert hr == 0, f"contents of {i}: 0x{hr & 0xFFFFFFFF:08X}"
                assert stream_bytes(med) == open(path, "rb").read()
        finally:
            release(dataobj)
        clip.set("something else, copied here")     # the promise goes
        wait(lambda: told(service, "released", 7), "the service to hear it left the clipboard")
        wait(lambda: told(service, "gone", 7), "and that nothing holds it any more")
    finally:
        service.stop()
        ole32.OleUninitialize()


def told(service, kind, seq):
    return any(m.get("t") == kind and m.get("seq") == seq for m in service.got)


def test_a_paste_still_running_when_something_else_is_copied_finishes(borrowed_clipboard,
                                                                      copy):
    """Something copied while a paste is still taking the files takes the
    clipboard - but the paste, which holds the promise, goes on to the last
    file, and the service hears that nothing holds it only once it is done:
    before that, its staging folder must stay. The files land only after
    the clipboard has moved on, so they must reach a promise no longer on it."""
    top, items, paths = copy
    service = FakeService(top, items, paths, hold=True)
    try:
        service.offer(9)
        wait(lambda: user32.IsClipboardFormatAvailable(CF_DESCRIPTOR), "the promise")
        ole32.OleInitialize(None)
        dataobj = ctypes.c_void_p()
        assert ole32.OleGetClipboard(ctypes.byref(dataobj)) == 0
        # A paste waiting for a file that never reaches it would wait for
        # hours; stopping the helper makes it fail instead.
        guard = threading.Timer(20.0, service.proc.kill)
        try:
            hr, med = get_data(dataobj, CF_DESCRIPTOR, TYMED_HGLOBAL)
            assert hr == 0
            hglobal_bytes(med)
            clip.set("copied while the paste ran")
            wait(lambda: told(service, "released", 9), "the promise to leave the clipboard")
            time.sleep(1.0)                         # three of the helper's looks
            assert not told(service, "gone", 9), "the paste still holds it"
            service.land()
            guard.start()
            for i, path in paths.items():
                hr, med = get_data(dataobj, CF_CONTENTS, TYMED_ISTREAM, lindex=i)
                assert hr == 0, f"contents of {i}: 0x{hr & 0xFFFFFFFF:08X}"
                assert stream_bytes(med) == open(path, "rb").read()
        finally:
            guard.cancel()
            release(dataobj)
        wait(lambda: told(service, "gone", 9), "the service to hear the paste let go")
    finally:
        service.stop()
        ole32.OleUninitialize()


def test_the_file_a_paste_waits_on_is_asked_for_first(borrowed_clipboard, copy):
    """Explorer asks for one file at a time: the one it waits on is said, and
    the other computer sends it next (files.Offer.pieces)."""
    top, items, paths = copy
    service = FakeService(top, items, paths, hold=True)
    try:
        service.offer(11)
        wait(lambda: user32.IsClipboardFormatAvailable(CF_DESCRIPTOR), "the promise")
        ole32.OleInitialize(None)
        dataobj = ctypes.c_void_p()
        assert ole32.OleGetClipboard(ctypes.byref(dataobj)) == 0
        guard = threading.Timer(20.0, service.proc.kill)
        seen = {}

        def asked():
            return [m for m in service.got if m.get("t") == "want"]

        def land_once_asked():          # landed anyway after a while: never a hang
            end = time.monotonic() + 10
            while time.monotonic() < end and not asked():
                time.sleep(0.05)
            seen["asked"] = asked()
            service.land()
        try:
            hr, med = get_data(dataobj, CF_DESCRIPTOR, TYMED_HGLOBAL)
            assert hr == 0
            hglobal_bytes(med)
            threading.Thread(target=land_once_asked, daemon=True).start()
            guard.start()
            hr, med = get_data(dataobj, CF_CONTENTS, TYMED_ISTREAM, lindex=3)
            assert hr == 0, f"contents of 3: 0x{hr & 0xFFFFFFFF:08X}"
            assert stream_bytes(med) == open(paths[3], "rb").read()
        finally:
            guard.cancel()
            release(dataobj)
        assert seen.get("asked") == [{"t": "want", "seq": 11, "i": 3}], \
            "the file waited on, said before it came"
    finally:
        service.stop()
        ole32.OleUninitialize()


def test_a_file_still_coming_is_handed_over_as_a_stream_read_as_it_comes(
        borrowed_clipboard, copy):
    """Explorer gets a file before it is whole - its bar moves within it -
    and reads all of it, the end once the service says it landed."""
    top, items, paths = copy
    body = open(paths[2], "rb").read()
    part = top / "Album" / "inner" / "photo.bin.nishro-part"
    part.write_bytes(body[:150_000])
    service = FakeService(top, items, paths, hold=True)
    try:
        service.offer(12)
        wait(lambda: user32.IsClipboardFormatAvailable(CF_DESCRIPTOR), "the promise")
        ole32.OleInitialize(None)
        dataobj = ctypes.c_void_p()
        assert ole32.OleGetClipboard(ctypes.byref(dataobj)) == 0
        guard = threading.Timer(20.0, service.proc.kill)

        def the_rest():                 # the service, writing on, then checking it
            time.sleep(0.5)
            with open(part, "ab") as f:
                f.write(body[150_000:])
            os.replace(str(part), paths[2])
            service.land()
        try:
            hr, med = get_data(dataobj, CF_DESCRIPTOR, TYMED_HGLOBAL)
            assert hr == 0
            hglobal_bytes(med)
            wait(lambda: told(service, "paste", 12), "the paste asked for")
            service.ch.send({"t": "growing", "seq": 12, "i": 2, "path": str(part),
                             "n": 150_000})
            guard.start()
            hr, med = get_data(dataobj, CF_CONTENTS, TYMED_ISTREAM, lindex=2)
            assert hr == 0, f"contents of 2: 0x{hr & 0xFFFFFFFF:08X}"
            assert service.held == [12], "handed over before it landed"
            threading.Thread(target=the_rest, daemon=True).start()
            assert stream_bytes(med) == body
        finally:
            guard.cancel()
            release(dataobj)
    finally:
        service.stop()
        ole32.OleUninitialize()


def test_a_copy_that_fails_is_a_failed_paste_not_a_hang(borrowed_clipboard, copy):
    top, items, paths = copy
    service = FakeService(top, items, paths, fails="the other computer went away")
    try:
        service.offer(8)
        wait(lambda: user32.IsClipboardFormatAvailable(CF_DESCRIPTOR), "the promise")
        ole32.OleInitialize(None)
        dataobj = ctypes.c_void_p()
        assert ole32.OleGetClipboard(ctypes.byref(dataobj)) == 0
        try:
            t0 = time.monotonic()
            hr, _ = get_data(dataobj, CF_DESCRIPTOR, TYMED_HGLOBAL)
            assert hr < 0 and time.monotonic() - t0 < 10
        finally:
            release(dataobj)
    finally:
        service.stop()
        ole32.OleUninitialize()


@contextlib.contextmanager
def pasting(service, seq):
    """A paste of the promise `seq`, the list first, as Explorer does; yields
    ask(index) -> (HRESULT, seconds it took, the file's bytes if it came)."""
    service.offer(seq)
    wait(lambda: user32.IsClipboardFormatAvailable(CF_DESCRIPTOR), "the promise")
    ole32.OleInitialize(None)
    dataobj = ctypes.c_void_p()
    assert ole32.OleGetClipboard(ctypes.byref(dataobj)) == 0

    def ask(index):
        # A paste waiting for a file that never reaches it would wait for
        # hours; stopping the helper makes it fail instead.
        guard = threading.Timer(20.0, service.proc.kill)
        guard.start()
        t0 = time.monotonic()
        try:
            hr, med = get_data(dataobj, CF_CONTENTS, TYMED_ISTREAM, lindex=index)
        finally:
            guard.cancel()
        return hr, time.monotonic() - t0, (stream_bytes(med) if hr == 0 else None)
    try:
        hr, med = get_data(dataobj, CF_DESCRIPTOR, TYMED_HGLOBAL)
        assert hr == 0
        hglobal_bytes(med)
        yield ask
    finally:
        release(dataobj)


def test_a_file_that_will_not_come_fails_at_once_and_the_rest_still_come(borrowed_clipboard,
                                                                          copy):
    """Gone from the other computer since the list was made: Explorer's ask
    for it fails at once - it offers to skip it - while the copy goes on;
    not a wait of hours for a file that never lands."""
    top, items, paths = copy
    service = FakeService(top, items, {3: paths[3]}, skips={2: "gone"}, hold=True)
    try:
        with pasting(service, 11) as ask:
            hr, took, _ = ask(2)                  # nothing has landed, nor is done
            assert hr < 0 and took < 10, f"0x{hr & 0xFFFFFFFF:08X} after {took:.1f} s"
            service.land()
            hr, _, got = ask(3)
            assert hr == 0 and got == open(paths[3], "rb").read()
    finally:
        service.stop()
        ole32.OleUninitialize()


def test_a_copy_done_without_a_file_does_not_leave_explorer_waiting(borrowed_clipboard, copy):
    """An older 1.x never says a file is skipped: once the copy is done, a
    file that has not landed will not."""
    top, items, paths = copy
    service = FakeService(top, items, {3: paths[3]})
    try:
        with pasting(service, 13) as ask:
            hr, _, got = ask(3)
            assert hr == 0 and got == open(paths[3], "rb").read()
            hr, took, _ = ask(2)
            assert hr < 0 and took < 10, f"0x{hr & 0xFFFFFFFF:08X} after {took:.1f} s"
    finally:
        service.stop()
        ole32.OleUninitialize()


# ===================================== a clipboard another program has open
# Windows lets one program at a time open the clipboard, and refuses everyone
# else meanwhile: a clipboard manager reading the last copy, or this
# computer's own agent looking at it. The test plays that program.
user32.OpenClipboard.argtypes = [W.HWND]
user32.SetClipboardData.argtypes = [W.UINT, W.HANDLE]
user32.SetClipboardData.restype = W.HANDLE
user32.CreateWindowExW.argtypes = [W.DWORD, W.LPCWSTR, W.LPCWSTR, W.DWORD, ctypes.c_int,
                                   ctypes.c_int, ctypes.c_int, ctypes.c_int, W.HWND, W.HMENU,
                                   W.HINSTANCE, W.LPVOID]
user32.CreateWindowExW.restype = W.HWND
user32.DestroyWindow.argtypes = [W.HWND]
kernel32.GlobalAlloc.argtypes = [W.UINT, ctypes.c_size_t]
kernel32.GlobalAlloc.restype = W.HGLOBAL


@contextlib.contextmanager
def clipboard_kept_open():
    """The clipboard opened by this test, as another program opens it: while
    this lasts, nothing else can be put on it. Yields copy(text), a copy
    made meanwhile by the program that has it open."""
    owner = user32.CreateWindowExW(0, "STATIC", None, 0, 0, 0, 0, 0, None, None, None, None)
    end = time.monotonic() + 2.0
    while not user32.OpenClipboard(owner):
        if time.monotonic() > end:
            user32.DestroyWindow(owner)
            pytest.fail("the clipboard could not be opened for the test")
        time.sleep(0.01)

    def copy(text):
        data = text.encode("utf-16-le") + b"\0\0"
        h = kernel32.GlobalAlloc(0x0002, len(data))         # GMEM_MOVEABLE
        ctypes.memmove(kernel32.GlobalLock(h), data, len(data))
        kernel32.GlobalUnlock(h)
        user32.EmptyClipboard()
        assert user32.SetClipboardData(13, h)               # CF_UNICODETEXT: it owns h now
    try:
        yield copy
    finally:
        user32.CloseClipboard()
        user32.DestroyWindow(owner)


def logged(service):
    return [m.get("msg") for m in service.got if m.get("t") == "log"]


def test_an_offer_the_clipboard_refused_for_a_moment_goes_on_once_it_is_free(
        borrowed_clipboard, copy):
    """Another program had the clipboard open just as the offer came, and
    Windows refused the promise (CLIPBRD_E_CANT_OPEN). It used to be dropped
    at that one refusal: the service heard "released", and a paste gave what
    was there before. Seen in CI once in about fifty runs, as "timed out
    waiting for the promise". Tried again at the helper's next looks, it
    goes on as soon as the clipboard is free - and a paste gets it."""
    top, items, paths = copy
    service = FakeService(top, items, paths)
    try:
        with clipboard_kept_open():
            service.offer(15)
            time.sleep(1.0)                     # three of the helper's looks, all refused
            assert not told(service, "released", 15), "dropped at the first refusal"
            assert not user32.IsClipboardFormatAvailable(CF_DESCRIPTOR)
        wait(lambda: user32.IsClipboardFormatAvailable(CF_DESCRIPTOR),
             "the promise, once the clipboard is free")
        assert not told(service, "released", 15)
        assert logged(service) == [], "nothing went wrong, so nothing to say"
        ole32.OleInitialize(None)
        try:
            dataobj = ctypes.c_void_p()
            assert ole32.OleGetClipboard(ctypes.byref(dataobj)) == 0
            try:
                hr, med = get_data(dataobj, CF_DESCRIPTOR, TYMED_HGLOBAL)
                assert hr == 0, f"the list: 0x{hr & 0xFFFFFFFF:08X}"
                hglobal_bytes(med)
            finally:
                release(dataobj)
        finally:
            ole32.OleUninitialize()
    finally:
        service.stop()


def test_something_copied_while_the_offer_waited_is_not_put_over(borrowed_clipboard, copy):
    """The program that had the clipboard open was copying: that copy is
    newer than the offer, and it is what a paste must give. So the offer
    gives way - at the next look, not once the clipboard is free, when it
    would be put over that copy - and the service's log says why: the
    helper has no output of its own to say it in."""
    top, items, paths = copy
    service = FakeService(top, items, paths)
    try:
        with clipboard_kept_open() as copied:
            service.offer(17)
            time.sleep(0.5)                     # refused at least once
            copied("copied here while the offer waited")
            wait(lambda: told(service, "released", 17), "the offer to give way", timeout=2.0)
        time.sleep(1.0)                         # three more looks: nothing put over it
        assert not user32.IsClipboardFormatAvailable(CF_DESCRIPTOR)
        assert clip.get() == "copied here while the offer waited"
        said = logged(service)
        assert len(said) == 1 and "something was copied here" in said[0], said
    finally:
        service.stop()


# The helper with a shorter wait for a clipboard kept open, so that a test
# need not keep the person's clipboard for the whole of it.
SHORT_WAIT = ("import sys; from link import paste, paste_win; paste_win.PUT_S = 0.6; "
              "sys.exit(paste.helper_main(int(sys.argv[1]), sys.argv[2]))")


def test_an_offer_refused_for_too_long_is_let_go_of_and_says_why(borrowed_clipboard, copy):
    """A clipboard kept open for longer than a moment - a program hung with
    it open - and the offer is not tried for ever: the service hears it was
    let go of, its log says what Windows said, and it stays let go of once
    the clipboard is free."""
    top, items, paths = copy
    service = FakeService(top, items, paths, code=SHORT_WAIT)
    try:
        with clipboard_kept_open():
            service.offer(19)
            time.sleep(0.3)
            assert not told(service, "released", 19), "let go of at the first refusal"
            wait(lambda: told(service, "released", 19), "the offer to be let go of",
                 timeout=3.0)
        time.sleep(1.0)                         # free now: three looks, and it stays off
        assert not user32.IsClipboardFormatAvailable(CF_DESCRIPTOR)
        said = logged(service)
        assert len(said) == 1 and "another program" in said[0] and "0x800401D0" in said[0], \
            said
    finally:
        service.stop()


# ============================================ the drop pad (drag over the edge)
def hdrop_object(paths):
    """An IDataObject holding a file list (CF_HDROP), as Explorer's drag has."""
    from link.paste_win import (_Vtbl, _Object, _QI, _REF, _GETDATA, _QUERY, _CANON,
                                _SETDATA, _ENUM, _DADVISE, _DUNADVISE, _ENUMADVISE,
                                IID_UNKNOWN, IID_DATAOBJECT, _hglobal)
    head = struct.pack("<IiiII", 20, 0, 0, 0, 1)
    body = ("\0".join(paths) + "\0\0").encode("utf-16-le")

    def qi(this, riid, ppv):
        if bytes(riid.contents) in (IID_UNKNOWN, IID_DATAOBJECT):
            ppv[0] = this
            return 0
        ppv[0] = None
        return ctypes.c_long(0x80004002).value

    def get(this, pfe, pmed):
        if pfe.contents.cfFormat != 15:
            return ctypes.c_long(0x80040064).value
        pmed.contents.tymed, pmed.contents.u = TYMED_HGLOBAL, _hglobal(head + body)
        pmed.contents.pUnkForRelease = None
        return 0

    def query(this, pfe):
        return 0 if pfe.contents.cfFormat == 15 else ctypes.c_long(0x80040064).value

    def enum(this, direction, ppenum):
        shell32 = ctypes.WinDLL("shell32")
        shell32.SHCreateStdEnumFmtEtc.argtypes = [W.UINT, ctypes.POINTER(FORMATETC),
                                                  ctypes.POINTER(ctypes.c_void_p)]
        one = (FORMATETC * 1)(FORMATETC(15, None, 1, -1, TYMED_HGLOBAL))
        return shell32.SHCreateStdEnumFmtEtc(1, one, ppenum)

    notimpl = ctypes.c_long(0x80004001).value
    vt = _Vtbl(_QI(qi), _REF(lambda this: 1), _REF(lambda this: 1), _GETDATA(get),
               _GETDATA(lambda this, a, b: notimpl), _QUERY(query),
               _CANON(lambda this, a, b: notimpl),
               _SETDATA(lambda this, a, b, c: notimpl), _ENUM(enum),
               _DADVISE(lambda this, a, b, c, d: notimpl),
               _DUNADVISE(lambda this, a: notimpl), _ENUMADVISE(lambda this, a: notimpl))
    return _Object(ctypes.pointer(vt)), vt


def test_files_dragged_onto_the_pad_are_told_and_dropped_as_a_copy(copy):
    """The pad's drop target, called through its own COM table as Windows'
    drag loop calls it: it learns what is dragged, says so, and takes the
    drop as a copy - so nothing is taken away here. (Not by a real drag on
    this desktop: Windows' drag loop holds the mouse while it runs, and a
    test must never take the person's mouse. Windows finding the pad under
    the parked pointer is for the real machines.)"""
    from link import paste_win
    top, _, _ = copy
    dragged = [str(top / "letter.txt"), str(top / "Album")]
    news = []
    ole32.OleInitialize(None)
    pad = paste_win.Pad(lambda kind, paths: news.append((kind, list(paths))))
    try:
        data, _keep = hdrop_object(dragged)
        vt = pad._vtbl
        effect = W.DWORD(99)
        assert vt.DragEnter(pad.ptr, ctypes.addressof(data), 1, 0, ctypes.byref(effect)) == 0
        assert effect.value == 1 and news == [("dragging", dragged)]
        effect.value = 99
        assert vt.DragOver(pad.ptr, 1, 0, ctypes.byref(effect)) == 0 and effect.value == 1
        effect.value = 99
        assert vt.Drop(pad.ptr, ctypes.addressof(data), 0, 0, ctypes.byref(effect)) == 0
        assert effect.value == 1, "a copy, never a move"
        assert news[-1] == ("dropped", dragged)
    finally:
        pad.close()
        ole32.OleUninitialize()


def test_text_dragged_onto_the_pad_is_left_alone():
    from link import paste_win
    news = []
    ole32.OleInitialize(None)
    pad = paste_win.Pad(lambda kind, paths: news.append(kind))
    try:
        effect = W.DWORD(99)
        assert pad._vtbl.DragEnter(pad.ptr, None, 1, 0, ctypes.byref(effect)) == 0
        assert effect.value == 0 and news == []
        assert pad._vtbl.DragLeave(pad.ptr) == 0 and news == []
    finally:
        pad.close()
        ole32.OleUninitialize()


def test_the_pad_goes_where_the_pointer_is_parked_or_was_left():
    """Where the pad would go - read, never shown: showing it moves the
    pointer, and a test must never take the person's mouse. Parked: the
    middle of the main screen, where capture_win parks it. Left by the
    other computer's mouse: round the pointer, the whole pad on its screen."""
    from link import paste_win
    api = paste_win._api()
    u = api["user32"]
    ole32.OleInitialize(None)
    pad = paste_win.Pad(lambda kind, paths: None)
    try:
        assert pad.spot("parked") == (u.GetSystemMetrics(0) // 2, u.GetSystemMetrics(1) // 2)
        pt = W.POINT()
        assert u.GetCursorPos(ctypes.byref(pt))
        x, y = pad.spot("pointer")
        half = paste_win.PAD_PX // 2
        assert abs(x - pt.x) <= half and abs(y - pt.y) <= half, "the pointer on the pad"
        info = paste_win._MONITORINFO()
        info.cbSize = ctypes.sizeof(info)
        mon = u.MonitorFromPoint(pt, paste_win.MONITOR_DEFAULTTONEAREST)
        assert u.GetMonitorInfoW(mon, ctypes.byref(info))
        r = info.rcMonitor
        assert r.left <= x - half and x + half <= r.right
        assert r.top <= y - half and y + half <= r.bottom
    finally:
        pad.close()
        ole32.OleUninitialize()


def test_a_pad_made_after_another_was_freed_has_a_live_window():
    """Windows keeps a window class's procedure: a second pad in a process
    must not be given one that died with the first. (It did, and a later
    test's window crashed the whole test run.) Closed, a pad's window goes."""
    import gc
    from link import paste_win
    user32.SendMessageW.argtypes = [W.HWND, W.UINT, W.WPARAM, W.LPARAM]
    user32.SendMessageW.restype = ctypes.c_ssize_t
    user32.IsWindow.argtypes = [W.HWND]
    ole32.OleInitialize(None)
    try:
        first = paste_win.Pad(lambda kind, paths: None)
        first.close()
        del first
        gc.collect()
        second = paste_win.Pad(lambda kind, paths: None)
        hwnd = second.hwnd
        try:
            assert user32.SendMessageW(hwnd, 0x0000, 0, 0) == 0     # WM_NULL, through it
            assert user32.IsWindow(hwnd)
        finally:
            second.close()
        assert not user32.IsWindow(hwnd)
    finally:
        ole32.OleUninitialize()


# The helper with the pad's showing stood in for: a real one moves the
# person's pointer onto it, and a test must never take the person's mouse.
QUIET_PAD = ("import sys; from link import paste, paste_win; "
             "paste_win.Pad.show = lambda self, on, at='parked': setattr(self, 'shown', bool(on)); "
             "sys.exit(paste.helper_main(int(sys.argv[1]), sys.argv[2]))")


def test_the_pad_says_it_is_up_once_settled_for_its_showing(tmp_path):
    """"Up" comes PAD_SETTLE_MS after the pad is shown, with the number of
    its showing - a release waits for that word before it is played onto
    the pad. Hidden at once before then, it never says it; lingering, it
    still does."""
    service = FakeService(tmp_path, [], {}, code=QUIET_PAD)

    def ups():
        return [m["gen"] for m in service.got if m.get("t") == "pad_up"]
    try:
        service.ch.send({"t": "pad", "on": True, "at": "parked", "gen": 5})
        wait(lambda: ups(), "the pad's word")
        assert ups() == [5]
        service.ch.send({"t": "pad", "on": True, "at": "pointer", "gen": 6})
        service.ch.send({"t": "pad", "on": False, "linger": False, "gen": 6})
        time.sleep(0.5)
        assert ups() == [5], "hidden at once: never up"
        service.ch.send({"t": "pad", "on": True, "at": "parked", "gen": 7})
        service.ch.send({"t": "pad", "on": False, "linger": True, "gen": 7})
        wait(lambda: 7 in ups(), "up while it lingers, for the release still to come")
    finally:
        service.stop()


# =========================================== text and images, at a paste
# "if I copy a text and go to another PC and on the file explorer click the
# right click it should not show the paste option" (2026-12-29): only the
# kind copied is offered, and nothing is brought until a program reads it.
CF_UNICODETEXT, CF_TEXT, CF_DIB = 13, 1, 8
CF_PNG = user32.RegisterClipboardFormatW("PNG")
CF_HISTORY = user32.RegisterClipboardFormatW("CanIncludeInClipboardHistory")
CF_CLOUD = user32.RegisterClipboardFormatW("CanUploadToCloudClipboard")
CF_NO_MONITOR = user32.RegisterClipboardFormatW("ExcludeClipboardContentFromMonitorProcessing")


def tiny_png() -> bytes:
    """A real PNG, two pixels by two, red green blue white - made here."""
    import zlib

    def chunk(kind, data):
        return (struct.pack(">I", len(data)) + kind + data
                + struct.pack(">I", zlib.crc32(kind + data) & 0xFFFFFFFF))
    rows = b"\0\xff\0\0\0\xff\0" + b"\0\0\0\xff\xff\xff\xff"
    return (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", 2, 2, 8, 2, 0, 0, 0))
            + chunk(b"IDAT", zlib.compress(rows)) + chunk(b"IEND", b""))


def pastes(service):
    return [m for m in service.got if m.get("t") == "paste"]


def another_reader() -> bool:
    """Nishro Link installed and running here reads every copy the moment
    it is made (when it is linked), as any clipboard watcher may - and its
    read brings the copy, as a paste would. Seen on the laptop
    (2026-12-29). Then "nothing is brought before a read" cannot be told
    from its read; in CI, where none runs, it is checked."""
    out = subprocess.run(["tasklist", "/FI", "IMAGENAME eq NishroLink.exe", "/NH"],
                         capture_output=True, text=True, creationflags=0x08000000)
    return "NishroLink.exe" in out.stdout


def history_says(cf):
    from link import clip_win
    assert clip_win._open()
    try:
        data = clip_win._read(cf)
    finally:
        user32.CloseClipboard()
    return struct.unpack("<I", data[:4])[0] if data else None


def test_text_from_over_there_is_offered_as_text_only_and_brought_at_a_paste(
        borrowed_clipboard, tmp_path):
    from link import clip_win
    text = "from the aio - সালাম \U0001F600"
    service = FakeService(tmp_path, [], {}, value=text)
    try:
        service.offer(8, kind="text")
        # Its own marker: the clipboard may have held text already.
        wait(lambda: user32.IsClipboardFormatAvailable(CF_NO_MONITOR), "the text promised")
        assert user32.IsClipboardFormatAvailable(CF_UNICODETEXT)
        for cf in (15, CF_DESCRIPTOR, CF_DIB, CF_PNG):     # no files, no image: no Paste
            assert not user32.IsClipboardFormatAvailable(cf), cf     # in a folder
        assert not pastes(service) or another_reader(), \
            "nothing is brought until a program reads it"
        # Kept out of Windows' clipboard history (Win+V), which reads each
        # copy at once - and would bring it at the copy.
        assert history_says(CF_HISTORY) == 0 and history_says(CF_CLOUD) == 0
        assert not pastes(service) or another_reader(), "asking about history brought it"
        assert clip_win.get_text() == text
        assert len(pastes(service)) == 1
        assert clip_win.get_text() == text, "pasted again"
        assert clip.get() == text
        assert len(pastes(service)) == 1, "brought once"
        clip.set("something else, copied here")
        wait(lambda: told(service, "released", 8), "the service told it left the clipboard")
    finally:
        service.stop()


def test_an_image_from_over_there_is_offered_as_png_and_a_bitmap(borrowed_clipboard, tmp_path):
    import base64
    from link import clip_win
    png = tiny_png()
    service = FakeService(tmp_path, [], {}, value=base64.b64encode(png).decode("ascii"))
    try:
        service.offer(9, kind="image")
        wait(lambda: user32.IsClipboardFormatAvailable(CF_NO_MONITOR), "the image promised")
        assert user32.IsClipboardFormatAvailable(CF_PNG)
        assert user32.IsClipboardFormatAvailable(CF_DIB)
        for cf in (15, CF_DESCRIPTOR, CF_UNICODETEXT):
            assert not user32.IsClipboardFormatAvailable(cf), cf
        assert not pastes(service) or another_reader()
        assert clip_win.get_image() == png
        assert clip_win._open()
        try:
            dib = clip_win._read(CF_DIB)             # what Paint and most programs take
        finally:
            user32.CloseClipboard()
        assert dib, "no bitmap"
        width, height = struct.unpack("<iii", dib[:12])[1:]
        assert (width, abs(height)) == (2, 2)
        assert len(pastes(service)) == 1
    finally:
        service.stop()


def test_a_text_paste_that_fails_gives_nothing_and_never_hangs(borrowed_clipboard, tmp_path):
    from link import clip_win
    service = FakeService(tmp_path, [], {}, fails="the aio did not send it")
    try:
        service.offer(10, kind="text")
        wait(lambda: user32.IsClipboardFormatAvailable(CF_NO_MONITOR), "the text promised")
        start = time.monotonic()
        assert not clip_win.get_text()
        assert time.monotonic() - start < 5
        assert len(pastes(service)) == 1
    finally:
        service.stop()

