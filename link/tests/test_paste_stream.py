"""A file of a paste handed to Explorer while it is still coming (paste_win.
Stream): read as it comes, the last byte only once it is checked whole, and
never ended early. Called through its own table of methods, as OLE calls it;
no clipboard and no program pasting - the clipboard's own test is
test_paste_win.py. Skipped off Windows.

Asked for (the maintainer, 2026-12-29): the computer receiving a paste shows
its progress in its own file manager - Explorer's bar moving within a big
file, not only from file to file.
"""
import ctypes
import os
import sys
import threading
import time
import types
from ctypes import wintypes as W

import pytest

if sys.platform != "win32":
    pytest.skip("Windows only", allow_module_level=True)

from link import paste_win                                         # noqa: E402
from link.paste_win import STATSTG, Stream                         # noqa: E402

HRESULT = ctypes.c_long


def promise():
    return types.SimpleNamespace(landed={}, growing={}, skipped=set(), error=None,
                                 over=False, cond=threading.Condition(), refs=1)


def tell(p, **what):
    with p.cond:
        for k, v in what.items():
            getattr(p, k).update(v) if isinstance(getattr(p, k), (dict, set)) \
                else setattr(p, k, v)
        p.cond.notify_all()


def read(stream, n):
    """(HRESULT, the bytes) - through the stream's own Read, as OLE calls it."""
    buf, got = ctypes.create_string_buffer(max(1, n)), W.ULONG()
    hr = stream._vtbl.Read(stream.ptr, ctypes.addressof(buf), n, ctypes.byref(got))
    return hr, buf.raw[:got.value]


def later(after, fn):
    t = threading.Timer(after, fn)
    t.start()
    return t


@pytest.fixture
def coming(tmp_path):
    """A file of 300 bytes being written: its first 100 there."""
    body = os.urandom(300)
    part = tmp_path / ("photo.bin" + ".nishro-part")
    part.write_bytes(body[:100])
    return body, part, tmp_path / "photo.bin"


def test_a_file_still_coming_is_read_as_it_comes(coming):
    body, part, final = coming
    p = promise()
    tell(p, growing={0: (str(part), 100)})
    s = Stream(p, 0, 300, "photo.bin")
    hr, got = read(s, 64)
    assert hr == 0 and got == body[:64], "what has come is read at once"

    def more():
        with open(part, "ab") as f:
            f.write(body[100:200])
        tell(p, growing={0: (str(part), 200)})
    later(0.2, more)
    start = time.monotonic()
    hr, got = read(s, 100)
    assert hr == 0 and got == body[64:164]
    assert time.monotonic() - start >= 0.15, "waited for it to come"
    s._vtbl.Release(s.ptr)


def test_the_last_byte_comes_only_once_the_file_is_checked_whole(coming):
    body, part, final = coming
    part.write_bytes(body)
    p = promise()
    tell(p, growing={0: (str(part), 300)})
    s = Stream(p, 0, 300, "photo.bin")
    hr, got = read(s, 299)
    assert hr == 0 and got == body[:299]

    def landed():
        os.replace(str(part), str(final))     # the service, the file checked
        tell(p, landed={0: str(final)})
    later(0.3, landed)
    start = time.monotonic()
    hr, got = read(s, 4096)
    assert time.monotonic() - start >= 0.25, "the end given before the file was checked"
    assert hr == 0 and got == body[299:], "read on through the rename"
    hr, got = read(s, 4096)
    assert hr == 0 and got == b"", "then the end"
    s._vtbl.Release(s.ptr)


@pytest.mark.parametrize("how", ["skipped", "failed", "over"])
def test_a_file_that_will_not_come_fails_its_read_and_never_ends_early(coming, how):
    body, part, final = coming
    p = promise()
    tell(p, growing={0: (str(part), 100)})
    s = Stream(p, 0, 300, "photo.bin")
    assert read(s, 100)[0] == 0
    later(0.2, lambda: tell(p, **{"skipped": {"skipped": {0}}, "failed": {"error": "damaged"},
                                  "over": {"over": True}}[how]))
    hr, got = read(s, 100)
    assert hr == paste_win.STG_E_READFAULT and got == b""
    s._vtbl.Release(s.ptr)


def test_it_says_its_size_and_name_and_seeks(coming):
    body, part, final = coming
    p = promise()
    tell(p, growing={0: (str(part), 100)})
    s = Stream(p, 0, 300, "photo.bin")
    st = STATSTG()
    assert s._vtbl.Stat(s.ptr, ctypes.byref(st), 0) == 0
    assert st.cbSize == 300 and st.type == paste_win.STGTY_STREAM
    assert ctypes.wstring_at(st.pwcsName) == "photo.bin"
    ctypes.WinDLL("ole32").CoTaskMemFree(ctypes.c_void_p(st.pwcsName))
    where = ctypes.c_uint64()
    assert s._vtbl.Seek(s.ptr, -10, 2, ctypes.byref(where)) == 0 and where.value == 290
    assert s._vtbl.Seek(s.ptr, 20, 0, ctypes.byref(where)) == 0 and where.value == 20
    assert read(s, 10) == (0, body[20:30])
    assert s._vtbl.Seek(s.ptr, -100, 0, None) == paste_win.STG_E_INVALIDFUNCTION
    assert s._vtbl.Write(s.ptr, None, 1, None) == paste_win.STG_E_ACCESSDENIED
    s._vtbl.Release(s.ptr)


def test_copied_into_another_stream_it_is_all_there(coming):
    body, part, final = coming
    part.write_bytes(body)
    os.replace(str(part), str(final))
    p = promise()
    tell(p, landed={0: str(final)})
    s = Stream(p, 0, 300, "photo.bin")
    ole32 = ctypes.WinDLL("ole32")
    ole32.CreateStreamOnHGlobal.argtypes = [ctypes.c_void_p, W.BOOL,
                                            ctypes.POINTER(ctypes.c_void_p)]
    ole32.CreateStreamOnHGlobal.restype = HRESULT
    other = ctypes.c_void_p()
    assert ole32.CreateStreamOnHGlobal(None, True, ctypes.byref(other)) == 0
    vt = ctypes.cast(other, ctypes.POINTER(ctypes.POINTER(paste_win._StreamVtbl))
                     ).contents.contents
    done, wrote = ctypes.c_uint64(), ctypes.c_uint64()
    assert s._vtbl.CopyTo(s.ptr, other, 1000, ctypes.byref(done), ctypes.byref(wrote)) == 0
    assert done.value == wrote.value == 300
    assert vt.Seek(other, 0, 0, None) == 0
    buf, got = ctypes.create_string_buffer(400), W.ULONG()
    assert vt.Read(other, ctypes.addressof(buf), 400, ctypes.byref(got)) == 0
    assert buf.raw[:got.value] == body
    vt.Release(other)
    s._vtbl.Release(s.ptr)


def test_while_it_is_read_it_holds_the_paste(coming):
    """The program pasting lets the promise go once it has its streams: the
    promise must not go - and with it the fetch - while one is still read."""
    body, part, final = coming
    p = promise()
    tell(p, growing={0: (str(part), 100)})
    s = Stream(p, 0, 300, "photo.bin")
    assert p.refs == 2
    s._vtbl.AddRef(s.ptr)
    s._vtbl.Release(s.ptr)
    assert p.refs == 2, "still held"
    s._vtbl.Release(s.ptr)
    assert p.refs == 1 and s.fd is None, "let go of with the last holder"
