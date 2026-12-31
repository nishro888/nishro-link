"""Clipboard sharing: lazy, chunked, loop-free. See DESIGN.md section 6."""
import base64
import sys

import pytest

from link import clip, protocol
from link.clip import ClipboardSync


class FakeBoard:
    """A clipboard we can drive, standing in for PowerShell / wl-paste."""

    def __init__(self, text=""):
        self.text = text
        self.seq = 1
        self.reads = 0
        self.writes = 0

    def read(self):
        self.reads += 1
        return self.text

    def write(self, text):
        self.text = text
        self.seq += 1
        self.writes += 1
        return True

    def sequence(self):
        return self.seq

    def copy(self, text):
        """The user pressed Ctrl+C."""
        self.text = text
        self.seq += 1


def sync(node="aio", board=None, native=True, **kw):
    b = board or FakeBoard()
    return ClipboardSync(node, read=b.read, write=b.write,
                         seq_fn=(b.sequence if native else lambda: None), **kw), b


def only(msgs, t):
    return [m for m in msgs if m["t"] == t]


# ------------------------------------------------------------- announcing
def test_a_local_copy_is_announced():
    s, b = sync()
    b.copy("hello")
    m = only(s.poll(), "clipmeta")
    assert m[0]["origin"] == "aio"
    assert m[0]["formats"] == ["text"]


def test_nothing_is_announced_when_nothing_changed():
    s, b = sync()
    b.copy("hello")
    s.poll()
    assert s.poll() == []
    assert s.poll() == []


def test_the_announcement_carries_the_byte_length_not_the_text():
    """Lazy: copying 20 MB must not stall a screen switch."""
    s, b = sync()
    b.copy("x" * 5000)
    m = only(s.poll(), "clipmeta")[0]
    assert m["bytes"] == 5000
    assert "v" not in m


def test_byte_length_is_utf8_not_characters():
    s, b = sync()
    b.copy("সালাম")
    assert only(s.poll(), "clipmeta")[0]["bytes"] == len("সালাম".encode("utf-8"))


def test_each_copy_gets_a_new_sequence_number():
    s, b = sync()
    seqs = []
    for text in ("one", "two", "three"):
        b.copy(text)
        seqs.append(only(s.poll(), "clipmeta")[0]["seq"])
    assert seqs == sorted(set(seqs)) and len(seqs) == 3


def test_an_empty_clipboard_is_not_announced():
    s, b = sync()
    b.copy("")
    assert s.poll() == []


# ------------------------------------------- the cheap "did it change" check
def test_the_native_counter_avoids_the_expensive_read():
    """Windows gives a sequence number for the price of a function call. Without
    using it we would spawn PowerShell twice a second, forever, on a laptop that
    cannot spare it."""
    s, b = sync()
    b.copy("hello")
    s.poll()
    before = b.reads
    for _ in range(20):
        s.poll()
    assert b.reads == before          # twenty polls, not one shell-out


def test_without_a_native_counter_it_falls_back_to_reading():
    """Linux has no equivalent, so it must still work - just less cheaply."""
    s, b = sync(native=False)
    b.copy("hello")
    assert only(s.poll(), "clipmeta") != []
    assert b.reads > 0


# ---------------------------------------------------------------- fetching
def test_an_announcement_is_answered_with_a_request():
    s, _ = sync("aio")
    out = s.on_message(protocol.clipmeta("laptop", 4, ["text"], 12))
    assert only(out, "clipget")[0]["seq"] == 4


def test_our_own_announcement_is_not_answered():
    """Any machine may originate a change, so an echo is a real possibility."""
    s, _ = sync("aio")
    assert s.on_message(protocol.clipmeta("aio", 4, ["text"], 12)) == []


def test_something_too_large_is_left_alone():
    s, _ = sync("aio", max_bytes=1000)
    assert s.on_message(protocol.clipmeta("laptop", 4, ["text"], 999_999)) == []


def test_a_request_is_answered_with_the_data():
    s, b = sync("aio")
    b.copy("hello")
    seq = only(s.poll(), "clipmeta")[0]["seq"]
    data = only(s.on_message(protocol.clipget(seq)), "clipdata")
    assert len(data) == 1
    assert data[0]["v"] == "hello"


def test_a_request_for_something_we_no_longer_hold_is_ignored():
    s, b = sync("aio")
    b.copy("hello")
    s.poll()
    assert s.on_message(protocol.clipget(999)) == []


# ---------------------------------------------------------------- chunking
def test_a_large_clipboard_is_split_into_chunks():
    s, b = sync("aio")
    big = "abcd" * protocol.CLIP_CHUNK          # 4 chunks' worth
    b.copy(big)
    seq = only(s.poll(), "clipmeta")[0]["seq"]
    data = only(s.on_message(protocol.clipget(seq)), "clipdata")
    assert len(data) == 4
    assert [d["i"] for d in data] == [0, 1, 2, 3]
    assert all(d["n"] == 4 for d in data)


def test_every_chunk_fits_a_frame():
    """The cap exists because JSON escaping can inflate a character twelvefold."""
    s, b = sync("aio")
    b.copy("\U0001F600" * (protocol.CLIP_CHUNK * 3))
    seq = only(s.poll(), "clipmeta")[0]["seq"]
    for d in s.on_message(protocol.clipget(seq)):
        assert len(protocol.encode(d)) <= protocol.MAX_LINE


def test_chunks_are_reassembled_in_order():
    s, b = sync("aio")
    parts = ["first-", "second-", "third"]
    for i, part in enumerate(parts):
        s.on_message(protocol.clipdata(7, "text", i, len(parts), part))
    assert b.text == "first-second-third"


def test_chunks_arriving_out_of_order_still_reassemble():
    s, b = sync("aio")
    parts = ["first-", "second-", "third"]
    for i in (2, 0, 1):
        s.on_message(protocol.clipdata(7, "text", i, len(parts), parts[i]))
    assert b.text == "first-second-third"


def test_nothing_is_written_until_every_chunk_has_arrived():
    s, b = sync("aio")
    s.on_message(protocol.clipdata(7, "text", 0, 3, "a"))
    s.on_message(protocol.clipdata(7, "text", 1, 3, "b"))
    assert b.writes == 0


# ------------------------------------------------- the loop that must not happen
def test_receiving_a_clipboard_does_not_bounce_it_back():
    """Writing a remote update looks exactly like a fresh local copy. If we did
    not remember what we just wrote, the two machines would announce the same
    text at each other forever."""
    s, b = sync("aio")
    s.on_message(protocol.clipdata(7, "text", 0, 1, "from the laptop"))
    assert b.text == "from the laptop"
    assert s.poll() == []
    assert s.poll() == []


def test_a_genuine_copy_after_receiving_one_is_still_announced():
    """The echo guard must not swallow real changes that follow."""
    s, b = sync("aio")
    s.on_message(protocol.clipdata(7, "text", 0, 1, "from the laptop"))
    assert s.poll() == []
    b.copy("something I typed myself")
    assert only(s.poll(), "clipmeta") != []


def test_a_full_round_trip_between_two_machines():
    laptop, lb = sync("laptop")
    aio, ab = sync("aio")

    lb.copy("copied on the laptop")
    for m in laptop.poll():                      # laptop announces
        for reply in aio.on_message(m):          # AIO asks for it
            for data in laptop.on_message(reply):   # laptop sends it
                aio.on_message(data)             # AIO writes it

    assert ab.text == "copied on the laptop"
    assert aio.poll() == []                      # and does not echo it back
    assert laptop.poll() == []


@pytest.mark.parametrize("text", [
    "plain", "সালাম বাংলা", "emoji \U0001F600 here", "tabs\tand\nnewlines",
    'quotes "and" \\backslashes\\', "   separators",
])
def test_awkward_text_survives_the_round_trip(text):
    laptop, lb = sync("laptop")
    aio, ab = sync("aio")
    lb.copy(text)
    for m in laptop.poll():
        for reply in aio.on_message(m):
            for data in laptop.on_message(reply):
                protocol.encode(data)            # must be a legal frame, too
                aio.on_message(data)
    assert ab.text == text


# ------------------------------------------- Linux: no flicker, no polling
# Reported: while linked, the Ubuntu dock's Trash icon "jumps down and up
# repeatedly". wl-paste, run every 400ms, opens a tiny window on GNOME each time.

def test_gnome_on_wayland_reads_through_xwayland_first():
    env = {"WAYLAND_DISPLAY": "wayland-0", "DISPLAY": ":0",
           "XDG_CURRENT_DESKTOP": "ubuntu:GNOME"}
    assert clip.order(env) == ["xclip", "xsel", "wl"]


def test_other_wayland_desktops_use_wl_clipboard_first():
    env = {"WAYLAND_DISPLAY": "wayland-0", "DISPLAY": ":0",
           "XDG_CURRENT_DESKTOP": "KDE"}
    assert clip.order(env) == ["wl", "xclip", "xsel"]


def test_x11_uses_the_x11_tools_only():
    assert clip.order({"DISPLAY": ":0", "XDG_CURRENT_DESKTOP": "GNOME"}) == \
        ["xclip", "xsel"]
    assert clip.order({}) == []


def test_writing_does_not_wait_for_the_tool_that_stays_behind(monkeypatch):
    """wl-copy and xclip keep running to hold the clipboard; a captured pipe
    made every write wait out its whole timeout."""
    import subprocess
    calls = []

    def run(cmd, **kw):
        calls.append((cmd, kw))
        return subprocess.CompletedProcess(cmd, 0)
    monkeypatch.setattr(clip.sys, "platform", "linux")
    monkeypatch.setattr(clip, "_tools", lambda: ("xclip",))
    monkeypatch.setattr(clip.subprocess, "run", run)
    # As a user. As root - the service, or a CI container - the write goes
    # through the logged-in session instead, and a container has none.
    from link import session
    monkeypatch.setattr(session, "running_as_root", lambda: False)
    assert clip.set("hello") is True
    cmd, kw = calls[0]
    assert cmd == clip.WRITE["xclip"]
    assert kw["stdout"] is subprocess.DEVNULL and "capture_output" not in kw


def test_a_counter_makes_looking_cheap_and_its_absence_does_not():
    b = FakeBoard()
    assert ClipboardSync("a", read=b.read, write=b.write, seq_fn=b.sequence).cheap()
    assert not ClipboardSync("a", read=b.read, write=b.write,
                             seq_fn=lambda: None).cheap()


def test_without_a_counter_it_looks_only_when_the_pointer_leaves():
    from link.desk import simple
    from link.node import Node, NodeCore
    from test_node_live import FakeCapture, FakeInjector
    b = FakeBoard()
    reads = []

    def read():
        reads.append(1)
        return b.read()
    core = NodeCore("aio", simple("aio", (1920, 1080), "laptop", (1366, 768),
                                  "right"), {})
    n = Node(core, FakeCapture(), FakeInjector())
    n.clip = ClipboardSync("aio", read=read, write=b.write, seq_fn=lambda: None)
    where = {"remote": False}
    core.cursor_is_remote = lambda: where["remote"]
    for _ in range(10):
        n._clip_look()                    # the pointer is here: no look at all
    assert reads == []
    where["remote"] = True
    n._clip_look()
    assert reads == [1], "it just left: one look"
    for _ in range(10):
        n._clip_look()
    assert reads == [1], "still away: no more"
    where["remote"] = False
    n._clip_look()
    where["remote"] = True
    n._clip_look()
    assert reads == [1, 1], "left again: one more"


# ------------------------------------------------------------------ images
PNG = b"\x89PNG\r\n\x1a\n" + bytes(range(256)) * 40          # 10 KB, any bytes


def _pair(a_value, b_value=""):
    from link.clip import ClipboardSync
    boards = {"a": {"v": a_value, "n": 1}, "b": {"v": b_value, "n": 1}}
    made = {}
    for name in ("a", "b"):
        bd = boards[name]
        made[name] = ClipboardSync(
            name, read=lambda bd=bd: bd["v"],
            write=lambda v, bd=bd: bd.update(v=v, n=bd["n"] + 1) or True,
            seq_fn=lambda bd=bd: bd["n"])
    return made["a"], made["b"], boards


def _deliver(src, dst, msgs):
    """Play messages to the other side until nothing more comes back."""
    while msgs:
        nxt = []
        for m in msgs:
            nxt += dst.on_message(m)
        msgs, src, dst = nxt, dst, src


def test_an_image_copied_on_one_machine_pastes_on_the_other():
    """Asked for: photos, not only text."""
    a, b, boards = _pair(("image/png", PNG))
    meta = a.poll()
    assert meta[0]["formats"] == ["image/png"] and meta[0]["bytes"] == len(PNG)
    _deliver(a, b, meta)
    assert boards["b"]["v"] == ("image/png", PNG)


def test_a_received_image_is_not_announced_back():
    a, b, boards = _pair(("image/png", PNG))
    _deliver(a, b, a.poll())
    assert b.poll() == [], "it came from a: no echo"


def test_text_wins_when_both_are_offered():
    from link.clip import ClipboardSync
    b = ClipboardSync("b", read=lambda: "", write=lambda v: True)
    got = b.on_message({"t": "clipmeta", "origin": "a", "seq": 3,
                        "formats": ["text", "image/png"], "bytes": 10})
    assert got[0]["format"] == "text"


def test_an_older_machine_asking_for_text_gets_no_image():
    """1.0 asks for text whatever is offered: it must not be sent base64 PNG."""
    a, _b, _ = _pair(("image/png", PNG))
    seq = a.poll()[0]["seq"]
    assert a.on_message({"t": "clipget", "seq": seq, "format": "text"}) == []
    assert a.on_message({"t": "clipget", "seq": seq}) == []


def test_an_image_too_big_is_not_offered():
    from link.clip import ClipboardSync
    a = ClipboardSync("a", read=lambda: ("image/png", PNG), write=lambda v: True,
                      seq_fn=lambda: 1, max_image_bytes=1000)
    assert a.poll() == []


def test_every_image_chunk_fits_a_frame():
    from link import protocol
    a, _b, _ = _pair(("image/png", PNG * 20))
    seq = a.poll()[0]["seq"]
    for m in a.on_message({"t": "clipget", "seq": seq, "format": "image/png"}):
        assert len(m["v"]) <= protocol.CLIP_CHUNK


def test_a_clipboard_held_by_another_program_is_looked_at_again():
    from link.clip import ClipboardSync
    reads = [None, "hello"]
    a = ClipboardSync("a", read=lambda: reads.pop(0), write=lambda v: True,
                      seq_fn=lambda: 7)
    assert a.poll() == []                 # busy: nothing read, but not forgotten
    assert a.poll()[0]["t"] == "clipmeta", "the same change, read the next time"


def test_images_cross_between_the_service_and_its_agent_as_a_file(tmp_path):
    from link import clip
    spool = tmp_path / "clip-out.png"
    wire = clip.to_wire(("image/png", PNG), lambda: spool)
    assert wire == {"fmt": "image/png", "file": str(spool)}
    assert clip.from_wire(wire) == ("image/png", PNG)
    assert not spool.exists(), "not left on disk once read"
    assert clip.to_wire("text", lambda: 1 / 0) == "text", "no file for text"
    assert clip.from_wire("text") == "text"


def test_linux_reads_an_image_when_no_text_is_offered(monkeypatch):
    import subprocess
    from link import clip
    monkeypatch.setattr(clip.sys, "platform", "linux")
    monkeypatch.setattr(clip, "_tools", lambda: ("xclip",))
    offered = {"targets": "TARGETS\nimage/png\n"}

    def run(cmd, **kw):
        if "TARGETS" in cmd:
            return subprocess.CompletedProcess(cmd, 0, stdout=offered["targets"])
        if "image/png" in cmd:
            return subprocess.CompletedProcess(cmd, 0, stdout=PNG)
        return subprocess.CompletedProcess(cmd, 0, stdout="some text")
    monkeypatch.setattr(clip, "_run", run)
    assert clip.get() == ("image/png", PNG)
    offered["targets"] = "TARGETS\nUTF8_STRING\nimage/png\n"
    assert clip.get() == "some text", "text wins"


def test_linux_writes_an_image_as_png(monkeypatch):
    import subprocess
    from link import clip
    monkeypatch.setattr(clip.sys, "platform", "linux")
    monkeypatch.setattr(clip, "_tools", lambda: ("xclip",))
    seen = []
    monkeypatch.setattr(clip, "_run", lambda cmd, **kw: seen.append((cmd, kw.get("input")))
                        or subprocess.CompletedProcess(cmd, 0))
    assert clip.set(("image/png", PNG)) is True
    assert seen == [(clip.WRITE_IMAGE["xclip"], PNG)]


@pytest.mark.skipif(sys.platform != "win32", reason="the Windows clipboard")
def test_the_windows_clipboard_is_used_by_one_thread_at_a_time():
    """Several threads reading and writing at once crashed the process (heap
    corruption): opening the clipboard keeps other programs out, not other
    threads. Every operation takes one lock."""
    import threading
    import time
    from link import clip_win
    inside, worst = [0], [0]
    real = clip_win._open

    def counting(*a, **kw):
        inside[0] += 1
        worst[0] = max(worst[0], inside[0])
        time.sleep(0.005)
        inside[0] -= 1
        return False                      # never really open it: just count
    clip_win._open = counting
    try:
        ts = [threading.Thread(target=f) for f in
              [clip_win.get_text, clip_win.get_image] * 8]
        for t in ts:
            t.start()
        for t in ts:
            t.join()
    finally:
        clip_win._open = real
    assert worst[0] == 1


def test_a_stuck_change_counter_does_not_keep_a_copy_back():
    """A change counter that does not move must not keep a copy back:
    leaving the computer - when a copy can next be pasted elsewhere - forces
    a real look."""
    value = {"v": "first"}
    a = ClipboardSync("a", read=lambda: value["v"], write=lambda v: True,
                      seq_fn=lambda: 0)
    assert a.poll()[0]["t"] == "clipmeta"          # at start
    value["v"] = "copied later"
    assert a.poll() == [], "the counter says nothing changed"
    out = a.poll(force=True)                       # the pointer just left
    assert out and out[0]["t"] == "clipmeta"
    assert a.poll(force=True) == [], "nothing new: nothing offered twice"


@pytest.mark.skipif(sys.platform != "win32", reason="the Windows clipboard")
def test_an_image_survives_the_trip_through_a_dib():
    """Images are read as CF_DIB - plain memory - not a bitmap handle, which
    could not be converted when another program made it (every screenshot),
    nor read as "PNG" by the service's desk agent. The conversions both ways
    keep every pixel."""
    import io
    import struct
    from PIL import Image
    from link import clip_win
    im = Image.new("RGB", (64, 40))
    px = im.load()
    for x in range(64):
        for y in range(40):
            px[x, y] = (x * 4, y * 6, 150)
    b = io.BytesIO()
    im.save(b, "PNG")
    dib = clip_win._png_to_dib(b.getvalue())
    assert struct.unpack_from("<IiiHH", dib) == (40, 64, 40, 1, 32)
    back = Image.open(io.BytesIO(clip_win._dib_to_png(dib))).convert("RGB")
    assert back.tobytes() == im.tobytes()
    # The same pixels described with colour masks (BI_BITFIELDS), as a
    # screenshot often is: 12 more bytes before the pixels.
    head = bytearray(dib[:40])
    struct.pack_into("<I", head, 16, 3)
    masks = struct.pack("<III", 0x00FF0000, 0x0000FF00, 0x000000FF)
    back = Image.open(io.BytesIO(clip_win._dib_to_png(bytes(head) + masks + dib[40:])))
    assert back.convert("RGB").tobytes() == im.tobytes()


@pytest.mark.skipif(sys.platform != "win32", reason="Windows' image conversion")
def test_a_copied_image_is_not_copied_again_to_be_converted(monkeypatch):
    """A 4K screenshot is 32 MB of pixels: a second copy of them, only to
    give GDI+ their address, was a third of the 88 MB its copy took for a
    moment (measured 2026-12-01)."""
    import struct

    from link import clip_win
    w, h = 64, 32
    dib = struct.pack("<IiiHHIIiiII", 40, w, h, 1, 32, 0, w * h * 4, 0, 0, 0, 0) \
        + bytes(range(256)) * (w * h * 4 // 256)
    before = clip_win._dib_to_png(dib)
    made = []
    real = clip_win.ctypes.create_string_buffer
    monkeypatch.setattr(clip_win.ctypes, "create_string_buffer",
                        lambda *a: made.append(a) or real(*a))
    assert clip_win._dib_to_png(dib) == before
    assert before.startswith(b"\x89PNG")
    assert not made, "the pixels were copied"


# ------------------------------------------------- files (STATE, item 4.4)
def _linux_tools(monkeypatch, answers):
    """xclip as the only tool, answering each command from `answers`:
    (a word that must be in the command, its stdout) - first match wins."""
    import subprocess
    calls = []

    def run(cmd, **kw):
        calls.append((cmd, kw))
        for word, out in answers:
            if word in cmd:
                return subprocess.CompletedProcess(cmd, 0, stdout=out)
        return subprocess.CompletedProcess(cmd, 0, stdout="")
    monkeypatch.setattr(clip.sys, "platform", "linux")
    monkeypatch.setattr(clip, "_tools", lambda: ("xclip",))
    monkeypatch.setattr(clip.subprocess, "run", run)
    from link import session
    monkeypatch.setattr(session, "running_as_root", lambda: False)
    return calls


def test_a_gnome_files_copy_is_read_as_files_not_as_its_text(monkeypatch):
    """Files offers the paths as text too; pasting text is not what copying
    a file was for."""
    _linux_tools(monkeypatch, [
        ("TARGETS", "x-special/gnome-copied-files\nUTF8_STRING\ntext/plain\n"),
        (clip.GNOME_FILES, "copy\nfile:///home/u/a%20b.txt\nfile:///home/u/c"),
        ("-o", "/home/u/a b.txt\n/home/u/c")])
    assert clip.get() == (clip.FILES, ["/home/u/a b.txt", "/home/u/c"])


def test_another_file_managers_uri_list_is_read_too(monkeypatch):
    _linux_tools(monkeypatch, [
        ("TARGETS", "text/uri-list\ntext/plain\n"),
        ("text/uri-list", "# from a file manager\r\nfile:///home/u/x.png\r\n")])
    assert clip.get() == (clip.FILES, ["/home/u/x.png"])


def test_files_go_on_the_clipboard_as_gnome_files_takes_them(monkeypatch):
    calls = _linux_tools(monkeypatch, [])
    assert clip.set((clip.FILES, ["/home/u/a b.txt", "/home/u/c"])) is True
    cmd, kw = calls[0]
    assert cmd == clip.WRITE_FILES["xclip"]
    assert kw["input"] == "copy\nfile:///home/u/a%20b.txt\nfile:///home/u/c"


def test_files_cross_the_agents_channel_as_their_paths():
    spooled = []
    wire = clip.to_wire((clip.FILES, [r"C:\a.txt", r"C:\b"]), lambda: spooled.append(1))
    assert wire == {"fmt": "files", "paths": [r"C:\a.txt", r"C:\b"]}
    assert not spooled, "nothing to write to disk for a list of paths"
    assert clip.from_wire(wire) == (clip.FILES, [r"C:\a.txt", r"C:\b"])


def test_a_file_list_is_read_whatever_its_names():
    text = clip.file_list_text(["/home/u/a b.txt", "/home/u/\u09a8\u09a5\u09bf.txt"])
    assert text.startswith("copy\nfile:///home/u/a%20b.txt\n")
    assert clip.parse_file_list(text) == ["/home/u/a b.txt",
                                          "/home/u/\u09a8\u09a5\u09bf.txt"]


def test_a_file_list_is_made_without_as_uri(monkeypatch):
    """PurePath.as_uri() is deprecated in Python 3.14 and goes in 3.19 (its
    warning was seen in the AIO's suite), so the addresses are made without
    it."""
    import pathlib

    def gone(self):
        raise AttributeError("as_uri is gone")
    monkeypatch.setattr(pathlib.PurePath, "as_uri", gone)
    monkeypatch.setattr(pathlib.PurePosixPath, "as_uri", gone, raising=False)
    assert clip.file_list_text(["/home/u/a b.txt"]) == "copy\nfile:///home/u/a%20b.txt"


@pytest.mark.parametrize("path", [
    "/home/u/a b.txt",
    "/home/u/\u09a8\u09a5\u09bf.txt",
    "/t/100% #1?;=&+,'@!$~_-.()[]",
    "/a//b/./c/",
    "/",
])
def test_a_file_address_is_the_one_as_uri_gave(path):
    """The same bytes as before, so Files reads them as it always did."""
    import pathlib
    import warnings
    if not hasattr(pathlib.PurePosixPath, "as_uri"):
        pytest.skip("this Python has no PurePath.as_uri to compare with")
    with warnings.catch_warnings():
        warnings.simplefilter("ignore", DeprecationWarning)
        want = pathlib.PurePosixPath(path).as_uri()
    assert clip.file_list_text([path]) == "copy\n" + want


def test_a_relative_path_has_no_file_address():
    with pytest.raises(ValueError):
        clip.file_list_text(["a.txt"])


def test_a_cut_is_read_as_files_and_another_hosts_are_left_out():
    """Nothing is ever moved: a cut over there is a copy here."""
    got = clip.parse_file_list("cut\nfile:///home/u/a\nfile://elsewhere/b\n")
    assert got == ["/home/u/a"]


# --------------------------------------------- files: the sync's part
FILES_HERE = ["/home/u/report.pdf", "/home/u/Album"]


def test_files_copied_here_are_announced_with_their_size():
    s, b = sync()
    offered = []
    s.offer_files = lambda seq, paths: offered.append((seq, paths)) or 4321
    b.copy((clip.FILES, FILES_HERE))
    meta = only(s.poll(), "clipmeta")
    assert meta and meta[0]["formats"] == [clip.FILES] and meta[0]["bytes"] == 4321
    assert offered == [(meta[0]["seq"], FILES_HERE)]


def test_files_copied_here_say_their_top_level_items_when_there_are_any():
    """For a computer that holds them as stand-ins (standins.py); a copy
    that cannot say them is announced as before."""
    s, b = sync()
    s.offer_files = lambda seq, paths: 10
    tops = [{"n": "report.pdf", "d": False, "s": 9}, {"n": "Album", "d": True, "s": 1}]
    s.files_tops = lambda seq: tops
    b.copy((clip.FILES, FILES_HERE))
    assert only(s.poll(), "clipmeta")[0]["tops"] == tops

    def broken(seq):
        raise KeyError(seq)
    s.files_tops = broken
    b.copy((clip.FILES, FILES_HERE[:1]))
    meta = only(s.poll(), "clipmeta")
    assert meta and "tops" not in meta[0]


def test_with_nothing_to_carry_them_files_are_not_announced():
    s, b = sync()
    b.copy((clip.FILES, FILES_HERE))
    assert s.poll() == []


def test_files_that_cannot_be_offered_are_said_so_not_announced():
    s, b = sync()
    said = []
    s.log = said.append

    def too_big(seq, paths):
        raise ValueError("3 GB is more than one copy can carry")
    s.offer_files = too_big
    b.copy((clip.FILES, FILES_HERE))
    assert s.poll() == []
    assert any("cannot be offered" in m for m in said), said


def test_files_copied_over_there_wait_for_the_pointer():
    """Fetched when the pointer comes here - most copies are pasted where
    they were made - and on a files connection of their own, never asked
    for in pieces on the link the pointer uses."""
    s, _ = sync("laptop")
    asked = []
    s.fetch_files = asked.append
    msg = protocol.clipmeta("aio", 7, [clip.FILES], 1000)
    assert s.on_message(msg) == []
    assert asked == []
    s.pointer_here()
    assert asked == [msg]
    s.pointer_here()
    assert asked == [msg], "the same copy was fetched twice"


def test_a_newer_copy_over_there_means_the_files_are_not_fetched():
    s, _ = sync("laptop")
    asked = []
    s.fetch_files = asked.append
    s.on_message(protocol.clipmeta("aio", 7, [clip.FILES], 1000))
    s.on_message(protocol.clipmeta("aio", 8, ["text"], 5))
    s.pointer_here()
    assert asked == []


def test_a_newer_copy_here_means_the_files_are_not_fetched():
    s, b = sync("laptop")
    asked = []
    s.fetch_files = asked.append
    s.on_message(protocol.clipmeta("aio", 7, [clip.FILES], 1000))
    b.copy("copied here afterwards")
    s.poll()
    s.pointer_here()
    assert asked == []


def test_files_that_cannot_be_fetched_are_said_so():
    s, _ = sync("laptop")
    said = []
    s.log = said.append

    def refused(msg):
        raise ValueError("not connected")
    s.fetch_files = refused
    s.on_message(protocol.clipmeta("aio", 7, [clip.FILES], 1000))
    s.pointer_here()
    assert any("could not be fetched" in m for m in said), said


def test_files_that_land_after_a_newer_copy_leave_the_clipboard_alone():
    s, b = sync("laptop")
    s.fetch_files = lambda msg: None
    s.on_message(protocol.clipmeta("aio", 7, [clip.FILES], 1000))
    s.pointer_here()
    b.copy("copied while they were on their way")
    s.poll()
    assert not s.files_arrived(["C:/Users/u/Desktop/Nishro Link Files/a.txt"], "aio")
    assert b.text == "copied while they were on their way"


def test_without_a_way_to_fetch_them_files_are_left_alone():
    """As an older 1.x does: nothing asked, nothing broken."""
    s, _ = sync("laptop")
    assert s.on_message(protocol.clipmeta("aio", 7, [clip.FILES], 1000)) == []
    s.pointer_here()


def test_files_that_arrive_go_on_the_clipboard_and_are_not_sent_back():
    s, b = sync()
    s.offer_files = lambda seq, paths: 1
    assert s.files_arrived(["C:/Users/u/Desktop/Nishro Link Files/a.txt"], "aio")
    assert b.text == (clip.FILES, ["C:/Users/u/Desktop/Nishro Link Files/a.txt"])
    assert s.poll(force=True) == [], "the files it just received went straight back"


# ============================================== copying images switched off
class Pictures:
    """A clipboard that says whether its image was read."""

    def __init__(self, value):
        self.value, self.seq, self.read_whole = value, 1, 0

    def read(self, images=True):
        if isinstance(self.value, tuple) and self.value[0] == clip.IMAGE and not images:
            return clip.IMAGE_LEFT
        self.read_whole += 1
        return self.value

    def sequence(self):
        return self.seq


def without_images(value):
    b = Pictures(value)
    s = ClipboardSync("aio", read=b.read, write=lambda v: True, seq_fn=b.sequence)
    on = {"images": False}
    s.images = lambda: on["images"]
    return s, b, on


def test_with_images_off_one_copied_here_is_neither_read_nor_announced():
    s, b, on = without_images((clip.IMAGE, b"\x89PNG" + b"x" * 100))
    assert s.poll() == [] and s.poll(force=True) == []
    assert b.read_whole == 0, "the image was read: what it costs is the reading"
    on["images"] = True                          # on again, and the pointer leaves
    assert only(s.poll(force=True), "clipmeta")[0]["formats"] == [clip.IMAGE]


def test_text_still_goes_with_images_off():
    s, b, _ = without_images("hello")
    assert only(s.poll(), "clipmeta")[0]["formats"] == ["text"]


def test_an_image_left_here_still_takes_the_place_of_files_waiting_there():
    """It is the newest copy made, sent or not: files copied over there
    before it must not come and take its place on this clipboard."""
    s, b, _ = without_images("")
    came = []
    s.fetch_files = came.append
    meta = protocol.clipmeta("laptop", 4, [clip.FILES], 10)
    s.poll()
    s.on_message(dict(meta))
    b.value, b.seq = (clip.IMAGE, b"\x89PNG"), 2
    s.poll()
    s.pointer_here()
    assert came == []
    s.on_message(dict(meta, seq=5))              # files copied after it do come
    s.poll(force=True)                           # the same image, looked at again
    s.pointer_here()
    assert len(came) == 1, "the same image was taken for a newer copy"


def test_with_images_off_one_copied_over_there_is_not_asked_for():
    s, _, on = without_images("")
    said = []
    s.log = said.append
    meta = protocol.clipmeta("laptop", 4, [clip.IMAGE], 10)
    assert s.on_message(dict(meta)) == []
    assert "copying images is off here" in said[-1]
    on["images"] = True
    assert only(s.on_message(dict(meta, seq=5)), "clipget")


def test_an_image_offered_is_let_go_of_when_images_go_off():
    s, b, on = without_images((clip.IMAGE, b"\x89PNG" + b"x" * 100))
    on["images"] = True
    seq = only(s.poll(), "clipmeta")[0]["seq"]
    assert s.on_message(protocol.clipget(seq, clip.IMAGE))
    on["images"] = False
    s.forget_image()
    assert s.on_message(protocol.clipget(seq, clip.IMAGE)) == [] and s._offer is None
    s2, b2, _ = without_images("some text")
    seq = only(s2.poll(), "clipmeta")[0]["seq"]
    s2.forget_image()
    assert s2.on_message(protocol.clipget(seq, "text")), "text is not an image"


@pytest.mark.skipif(sys.platform != "win32", reason="Windows' clipboard")
def test_windows_says_there_is_an_image_without_reading_it(monkeypatch):
    from link import clip_win
    monkeypatch.setattr(clip_win, "get_files", lambda: [])
    monkeypatch.setattr(clip_win, "get_text", lambda: "")
    monkeypatch.setattr(clip_win, "get_image", lambda: pytest.fail("the image was read"))
    for there, want in ((True, clip.IMAGE_LEFT), (False, "")):
        monkeypatch.setattr(clip_win, "has_image", lambda there=there: there)
        assert clip.get(images=False) == want


def test_linux_says_there_is_an_image_without_reading_it(monkeypatch):
    calls = _linux_tools(monkeypatch, [("TARGETS", "image/png\nTARGETS\n")])
    assert clip.get(images=False) == clip.IMAGE_LEFT
    assert len(calls) == 1, calls


def test_an_image_left_crosses_to_the_service_as_that_not_as_a_file():
    wire = clip.to_wire(clip.IMAGE_LEFT, lambda: pytest.fail("a file was asked for"))
    assert clip.from_wire(wire) == clip.IMAGE_LEFT


# -------------------------------------- for the sign by the pointer (signs.py)
def _arrives(s, text="from the laptop", origin="laptop", via="laptop", seq=9):
    get = s.on_message({"t": "clipmeta", "origin": origin, "seq": seq,
                        "formats": ["text"], "bytes": len(text), "from": via})
    assert get
    s.on_message({"t": "clipdata", "seq": seq, "format": "text", "i": 0, "n": 1,
                  "v": text, "from": via})


def test_a_copy_made_here_is_noted_when_it_is_seen():
    s, b = sync()
    s.poll()
    assert s.changed_at is None
    b.copy("hello")
    s.poll()
    assert s.changed_at is not None


def test_the_same_thing_copied_again_is_noted_where_there_is_a_counter():
    s, b = sync()
    b.copy("hello")
    s.poll()
    s.changed_at = None
    b.copy("hello")
    assert s.poll() == [], "nothing new to announce"
    assert s.changed_at is not None, "but it was copied"


def test_without_a_counter_only_something_new_is_noted():
    s, b = sync(native=False)
    b.copy("hello")
    s.poll()
    first = s.changed_at
    b.copy("hello")
    s.poll(force=True)
    assert s.changed_at == first, "the same text again cannot be told from no copy"


def test_what_arrives_from_another_computer_is_not_a_copy_made_here():
    s, b = sync()
    s.poll()
    _arrives(s)
    s.poll()
    s.poll(force=True)
    assert s.changed_at is None


def test_what_arrived_is_theirs_until_something_is_copied():
    s, b = sync()
    s.poll()
    assert s.theirs() is None
    _arrives(s)
    s.poll()
    assert s.theirs() == "laptop"
    b.copy("mine")
    s.poll()
    assert s.theirs() is None


def test_what_arrived_is_not_theirs_once_another_copy_is_announced():
    s, b = sync()
    _arrives(s)
    s.on_message({"t": "clipmeta", "origin": "desktop-1", "seq": 3,
                  "formats": ["text"], "bytes": 4, "from": "desktop-1"})
    assert s.theirs() is None, "a paste now still gives the old one"


def test_whose_it_is_is_who_copied_it_not_the_hub_that_passed_it_on():
    s, b = sync()
    _arrives(s, origin="desktop-1", via="laptop")
    assert s.theirs() == "desktop-1"


def test_what_could_not_be_written_is_nobodys():
    s, b = sync()
    b.write = lambda value: False
    s._write = b.write
    _arrives(s)
    assert s.theirs() is None


def test_files_put_on_the_clipboard_are_theirs():
    s, b = sync()
    assert s.files_arrived(["/tmp/a.txt"], who="aio") is True
    assert s.theirs() == "aio"


def test_what_arrived_copied_again_here_is_this_computers_own():
    """The counter says it was put there again, here: by the person, from
    this computer - the same text, but no longer what came."""
    s, b = sync()
    _arrives(s, text="the same")
    s.poll()
    assert s.theirs() == "laptop"
    b.copy("the same")
    s.poll()
    assert s.theirs() is None


# ============================================ brought only at a paste
# Asked for (2026-12-29): "Ubuntu or Windows or anyone shouldn't start
# copying unless user [does] it ... if only user pastes it there, then it
# will paste only. Otherwise, the file or data will not be copied. Just the
# information will be copied that something like a photo or something is on
# clipboard." Text and images copied over there go on this clipboard as a
# promise held by the paste helper (paste.py), and are asked for when a
# program reads it.
def promising(node="laptop", **kw):
    """A clipboard with a paste helper that takes every promise; what it was
    offered and what was handed to it, written down."""
    s, b = sync(node, **kw)
    s.offered, s.handed = [], []
    s.offer_paste = lambda msg: s.offered.append(msg) or True
    s.deliver = lambda seq, fmt, value, who: s.handed.append((seq, fmt, value, who))
    return s, b


def asked(s, meta):
    """What a paste of that copy makes this clipboard send (Node.clip_ask)."""
    return s.on_message({"t": "_clipask", "seq": meta["seq"],
                         "origin": meta.get("origin"), "from": meta.get("from")})


def test_text_copied_over_there_is_promised_not_fetched():
    s, b = promising()
    meta = protocol.clipmeta("aio", 4, ["text"], 5)
    assert s.on_message(meta) == [], "nothing is asked for at the copy"
    assert [(m["seq"], m["formats"]) for m in s.offered] == [(4, ["text"])]
    assert b.writes == 0


def test_an_image_copied_over_there_is_promised_as_an_image_only():
    """Only what was copied is offered - text wins, as when it is fetched -
    so a paste in a folder is offered only for files."""
    s, b = promising()
    s.on_message(protocol.clipmeta("aio", 5, ["image/png"], len(PNG)))
    s.on_message(protocol.clipmeta("aio", 6, ["text", "image/png"], 9))
    assert [m["formats"] for m in s.offered] == [["image/png"], ["text"]]


def test_a_paste_asks_for_the_copy_and_it_goes_to_the_paste_not_the_clipboard():
    a, ab = sync("aio")
    s, b = promising()
    ab.copy("copied on the aio")
    meta = only(a.poll(), "clipmeta")[0]
    s.on_message(meta)
    get = asked(s, meta)
    assert [(m["t"], m["seq"], m["format"]) for m in get] == [("clipget", meta["seq"], "text")]
    for data in a.on_message(get[0]):
        assert s.on_message(data) == []
    assert s.handed == [(meta["seq"], "text", "copied on the aio", "aio")]
    assert b.writes == 0, "the clipboard holds the promise; the paste has the text"
    assert s.theirs() == "aio"                   # for the sign by the pointer
    assert a.poll() == [] and s.poll() == []     # and nothing comes back


def test_an_image_comes_whole_to_the_paste():
    a, ab = sync("aio")
    s, b = promising()
    ab.copy(("image/png", PNG))
    meta = only(a.poll(), "clipmeta")[0]
    s.on_message(meta)
    _deliver(s, a, asked(s, meta))
    assert s.handed == [(meta["seq"], "image/png", ("image/png", PNG), "aio")]
    assert b.writes == 0


def test_without_a_helper_to_hold_it_a_copy_is_fetched_as_before():
    """The helper cannot hold that kind, or offering failed: the copy is
    brought at once, as it was - pasting still works. (A helper not up yet
    is waited for: the tests below.)"""
    for refuse in (lambda msg: False, lambda msg: 1 / 0):
        s, b = sync("laptop")
        s.offer_paste = refuse
        out = s.on_message(protocol.clipmeta("aio", 4, ["text"], 5))
        assert [m["t"] for m in out] == ["clipget"]


def later_then(s, *answers):
    """offer_paste says LATER - no helper up yet - then each of `answers`."""
    said = list(answers)
    s.logged = []
    s.log = s.logged.append

    def offer(msg):
        s.offered.append(msg)
        return said.pop(0) if said else clip.LATER
    s.offer_paste = offer


def test_a_copy_waits_for_the_paste_helper_and_is_promised_once_it_is_up():
    """Nothing is asked for while the helper starts - "shouldn't start
    copying unless user [does] it" - and the copy is offered again each tick
    (Node._clip_look) until a helper takes it."""
    s, b = promising()
    later_then(s, clip.LATER, clip.LATER, True)
    assert s.on_message(protocol.clipmeta("aio", 4, ["text"], 5)) == []
    assert s.waiting() == [] and s.waiting() == []
    assert len(s.offered) == 3 and s._later is None, "taken at the third try"
    assert s.waiting() == [] and len(s.offered) == 3, "and offered no more"
    get = asked(s, protocol.clipmeta("aio", 4, ["text"], 5))
    assert [m["t"] for m in get] == ["clipget"], "a paste then asks, as for any promise"
    assert b.writes == 0
    assert sum("waits for the paste helper" in m for m in s.logged) == 1, "said once"


def test_a_newer_copy_takes_the_place_of_one_waiting_for_the_helper():
    s, b = promising()
    later_then(s)
    s.on_message(protocol.clipmeta("aio", 4, ["text"], 5))
    s.on_message(protocol.clipmeta("aio", 5, ["text"], 5))
    s.waiting()
    assert [m["seq"] for m in s.offered] == [4, 5, 5], "the older is not offered again"
    b.copy("copied here")                        # and one made here
    s.poll(force=True)
    n = len(s.offered)
    s.waiting()
    assert len(s.offered) == n, "nothing from over there waits any more"


def test_once_up_a_helper_that_cannot_hold_text_has_it_asked_for_then():
    """Linux: its helper holds files only (GNOME reads every copy at once).
    A text that waited for it is asked for when it says so - of the
    computer that copied it: a tick answers no message, so the request
    must name it."""
    s, b = promising()
    later_then(s, clip.LATER, clip.LATER, False)
    assert s.on_message(protocol.clipmeta("aio", 4, ["text"], 5)) == []
    assert s.waiting() == []
    out = s.waiting()
    assert [(m["t"], m["seq"], m.get("to")) for m in out] == [("clipget", 4, "aio")]
    assert s.waiting() == []


def test_files_wait_for_the_helper_too_and_are_never_fetched_meanwhile():
    s, b = promising()
    fetched = []
    s.fetch_files = fetched.append
    later_then(s, clip.LATER, clip.LATER, True)
    s.on_message(protocol.clipmeta("aio", 7, [clip.FILES], 5000))
    s.pointer_here()
    s.pointer_here()
    assert fetched == [] and s._files_waiting is not None
    s.pointer_here()
    assert fetched == [] and s._files_waiting is None, "promised at the third try"


def test_the_clipboard_and_the_broker_mean_the_same_by_later():
    from link import paste
    assert clip.LATER == paste.LATER


def test_what_is_too_big_or_switched_off_is_not_promised():
    s, b = promising(max_bytes=10)
    s.images = lambda: False
    assert s.on_message(protocol.clipmeta("aio", 4, ["text"], 11)) == []
    assert s.on_message(protocol.clipmeta("aio", 5, ["image/png"], 11)) == []
    assert s.offered == []


def test_an_older_promises_data_never_goes_on_the_clipboard():
    """A paste of the last copy still under way when a newer one comes:
    its data goes to that paste - and the clipboard, holding the newer
    promise, is left alone."""
    s, b = promising()
    old = protocol.clipmeta("aio", 4, ["text"], 3)
    s.on_message(old)
    asked(s, old)
    s.on_message(protocol.clipmeta("aio", 5, ["text"], 3))
    s.on_message(protocol.clipdata(4, "text", 0, 1, "old"))
    assert s.handed == [(4, "text", "old", "aio")]
    assert b.writes == 0
    assert s.theirs() is None, "what the clipboard holds now has not come yet"


def test_a_paste_of_a_copy_not_promised_asks_nothing():
    s, b = promising()
    assert s.on_message({"t": "_clipask", "seq": 99, "origin": "aio"}) == []


def test_whose_promise_it_is_is_who_copied_it_not_the_hub_that_passed_it_on():
    s, b = promising("aio1")
    meta = dict(protocol.clipmeta("aio2", 4, ["text"], 2), **{"from": "laptop"})
    s.on_message(meta)
    asked(s, meta)
    s.on_message(protocol.clipdata(4, "text", 0, 1, "hi"))
    assert s.handed[0][3] == "aio2"


def test_a_copy_here_of_what_a_paste_brought_is_still_announced():
    """Pasted here, then something newer promised from over there, then
    the first text copied again here: that is the newest copy, and must
    go - the clipboard never held what was pasted, only promises."""
    s, b = promising()
    s.on_message(protocol.clipmeta("aio", 4, ["text"], 1))
    s.on_message({"t": "_clipask", "seq": 4, "origin": "aio"})
    s.on_message(protocol.clipdata(4, "text", 0, 1, "X"))
    s.on_message(protocol.clipmeta("aio", 5, ["text"], 1))
    b.copy("X")
    assert only(s.poll(), "clipmeta"), "the copy made here was kept back"


def test_two_computers_first_copies_are_two_promises():
    """Every computer numbers its own copies, from 1: in a group of three,
    the AIO's first copy and desktop-1's share a number - and each paste
    must bring its own."""
    s, b = promising("laptop")
    s.on_message(protocol.clipmeta("aio", 1, ["text"], 1))
    s.on_message(protocol.clipmeta("desktop-1", 1, ["text"], 1))
    get = s.on_message({"t": "_clipask", "seq": 1, "origin": "aio"})
    assert [m["t"] for m in get] == ["clipget"], "the AIO's copy was forgotten"
    s.on_message(protocol.clipdata(1, "text", 0, 1, "from the aio"))
    assert s.handed == [(1, "text", "from the aio", "aio")]


def test_two_answers_of_the_same_number_each_reach_their_own_paste():
    """Both pastes asked, and the two answers come in pieces at the same
    time: each says who sent it, and nothing of one goes into the other."""
    s, b = promising("laptop")
    s.on_message(protocol.clipmeta("aio", 1, ["text"], 1))
    s.on_message(protocol.clipmeta("desktop-1", 1, ["text"], 1))
    s.on_message({"t": "_clipask", "seq": 1, "origin": "aio"})
    s.on_message({"t": "_clipask", "seq": 1, "origin": "desktop-1"})

    def piece(who, i, v):
        return dict(protocol.clipdata(1, "text", i, 2, v), **{"from": who})
    s.on_message(piece("desktop-1", 0, "from "))
    s.on_message(piece("aio", 0, "from "))
    s.on_message(piece("desktop-1", 1, "desktop-1"))
    s.on_message(piece("aio", 1, "the aio"))
    assert s.handed == [(1, "text", "from desktop-1", "desktop-1"),
                        (1, "text", "from the aio", "aio")]
    assert b.text == "", "a promised answer went onto the clipboard"


def test_an_answer_from_another_computer_never_goes_to_a_paste_waiting_here():
    """A paste waits for desktop-1's text number 2; the AIO's image number 2
    comes the old way, at its copy (a helper that cannot hold images). It
    says who sent it: onto the clipboard, not to that paste."""
    s, b = promising("laptop")
    s.offer_paste = lambda msg: "text" in msg["formats"]
    s.on_message(protocol.clipmeta("desktop-1", 2, ["text"], 1))
    s.on_message({"t": "_clipask", "seq": 2, "origin": "desktop-1"})
    got = s.on_message(protocol.clipmeta("aio", 2, [clip.IMAGE], 4))
    assert [m["t"] for m in got] == ["clipget"], "the image is asked for at once"
    png = base64.b64encode(b"\x89PNG").decode()
    s.on_message(dict(protocol.clipdata(2, clip.IMAGE, 0, 1, png), **{"from": "aio"}))
    assert s.handed == [], "the AIO's image went to desktop-1's paste"
    assert b.text == (clip.IMAGE, b"\x89PNG")


# =============================== a promise gone without a word (2026-12-31)
# Seen on the AIO: its helper held the laptop's files, and for 14 minutes
# nothing copied on the AIO went over - the helper never said the promise
# had left the clipboard. At a look that matters, the clipboard is asked.
def holding(answer):
    """A clipboard holding our promise, as far as the node knows, until it
    is let go of (Node._clip_unsaid); the clipboard's own answer (marked)
    is `answer`; what the node was told, in `s.told`."""
    s, b = sync(native=False, marked=lambda: answer)
    s.told, held = [], {"on": True}
    s.ours = lambda: held["on"]

    def unsaid(on):
        s.told.append(on)
        if on is False:
            held["on"] = False
            return True
        return False                    # stuck, but busy with a paste: kept
    s.unsaid = unsaid
    return s, b


def test_a_promise_gone_unsaid_is_found_when_the_pointer_leaves():
    s, b = holding(False)
    b.copy("copied on the aio")
    assert s.poll() == [] and b.reads == 0, "a tick reads nothing while it is held"
    assert s.told == [], "nor asks the clipboard: only a look that matters does"
    m = only(s.poll(force=True), "clipmeta")
    assert s.told == [False]
    assert m and m[0]["formats"] == ["text"], "and what was copied goes over"


@pytest.mark.parametrize("answer", [True, None])
def test_while_the_promise_is_there_or_cannot_be_asked_about_it_is_not_read(answer):
    """Reading it would fetch the copy, and send it back where it came from."""
    s, b = holding(answer)
    b.copy("x")
    assert s.poll(force=True) == [] and b.reads == 0
    assert s.told == []


def test_a_holder_that_does_not_answer_is_told_and_its_promise_kept_while_busy():
    s, b = holding(clip.NO_ANSWER)
    b.copy("x")
    assert s.poll(force=True) == [] and b.reads == 0
    assert s.told == [clip.NO_ANSWER]


def test_a_clipboard_read_through_another_program_never_asks_the_real_one(monkeypatch):
    monkeypatch.setattr(clip, "marked", lambda: pytest.fail("the real clipboard was asked"))
    s, b = sync()
    assert s._marked() is None
    assert ClipboardSync("aio")._marked is clip.marked, "this computer's own is"


def test_the_mark_among_the_clipboards_types_says_the_promise_is_there(monkeypatch):
    _linux_tools(monkeypatch, [("TARGETS", "TARGETS\nx-special/gnome-copied-files\n"
                                           + clip.PROMISE_MARK + "\n")])
    assert clip.marked() is True


def test_without_the_mark_the_promise_is_not_there(monkeypatch):
    calls = _linux_tools(monkeypatch, [("TARGETS", "TARGETS\nUTF8_STRING\ntext/plain\n")])
    assert clip.marked() is False
    assert [cmd for cmd, _ in calls] == [clip.TYPES["xclip"]], "the list only: nothing read"


def test_a_holder_that_does_not_answer_is_said(monkeypatch):
    import subprocess
    _linux_tools(monkeypatch, [])

    def stuck(cmd, **kw):
        raise subprocess.TimeoutExpired(cmd, kw.get("timeout"))
    monkeypatch.setattr(clip.subprocess, "run", stuck)
    assert clip.marked() == clip.NO_ANSWER


def test_a_list_that_failed_tells_nothing(monkeypatch):
    import subprocess
    _linux_tools(monkeypatch, [])
    monkeypatch.setattr(clip.subprocess, "run",
                        lambda cmd, **kw: subprocess.CompletedProcess(cmd, 1, stdout=""))
    assert clip.marked() is None


def test_only_the_x11_clipboard_is_asked(monkeypatch):
    _linux_tools(monkeypatch, [])
    monkeypatch.setattr(clip, "_tools", lambda: ("wl",))
    assert clip.marked() is None
    monkeypatch.setattr(clip.sys, "platform", "win32")
    assert clip.marked() is None
