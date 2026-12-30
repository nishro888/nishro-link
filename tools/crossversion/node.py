"""One Nishro Link node, of the version in <repo>, in a process of its own -
for run.py, which links two of different versions. Its mouse, keyboard and
clipboard are the tests' fakes, and its paste helper is played by that
version's own test helper (test_paste.FakeHelper): nothing real is touched,
so it runs on a computer in use. Commands come as JSON lines on stdin; each
answer is one JSON line on stdout.

    python node.py <repo> <hub|member> <port> <folder> <windows|linux|linux-standins>

The last argument says whose paste helper it plays: Windows' holds text,
images and files; Linux's holds files only, and takes text and images onto
the clipboard at once (GNOME reads every copy); with stand-ins, files from
a computer that lists them are stand-ins until a paste opens them. A version
older than these choices ignores them.
"""
import base64
import inspect
import json
import os
import sys
import threading
import time

repo, role, port, folder, kinds = sys.argv[1:6]
port = int(port)
sys.path.insert(0, repo)
sys.path.insert(0, os.path.join(repo, "link", "tests"))
os.chdir(repo)

import link  # noqa: E402
from link import clip, files, paste  # noqa: E402
from link.clip import ClipboardSync  # noqa: E402
from link.desk import simple  # noqa: E402
from link.node import Node, NodeCore  # noqa: E402
from test_node_live import FakeBoard, FakeCapture, FakeInjector  # noqa: E402
import test_paste  # noqa: E402

name = "laptop" if role == "hub" else "aio"
logs = []
if hasattr(paste, "HELPER_KINDS"):
    if kinds == "windows":
        paste.HELPER_KINDS = ("files", "text", "image")
        test_paste.FakeHelper.KINDS = ["files", "text", "image"]
    else:
        paste.HELPER_KINDS = ("files",)
if kinds.startswith("linux") and hasattr(paste, "STREAMS"):
    paste.STREAMS = False               # Files is not handed a file as it comes

cap, inj = FakeCapture(), FakeInjector()
if role == "hub":
    core = NodeCore("laptop", simple("laptop", (1366, 768), "aio", (1920, 1080), "left"),
                    {}, is_hub=True)
    node = Node(core, cap, inj, port=port, pin=test_paste.PASSWORD, on_log=logs.append)
else:
    core = NodeCore("aio", simple("aio", (1920, 1080), "laptop", (1366, 768), "right"),
                    {}, is_hub=False)
    node = Node(core, cap, inj, port=port, pin=test_paste.PASSWORD, peer_addr="127.0.0.1",
                on_log=logs.append)
board = FakeBoard()
node.clip = ClipboardSync(name, read=board.read, write=board.write, seq_fn=board.sequence)
node.files_dest = lambda: os.path.join(folder, name, files.FOLDER)
helpers = {}
released = set()


def launch(helper_port, token):
    return test_paste.FakeHelper(helper_port, token,
                                 listed=lambda h: helpers.update({name: h}))


kw = {"log": lambda m: logs.append("paste: " + m)}
if "standins" in inspect.signature(paste.PasteBroker).parameters:
    kw["standins"] = None
    if kinds == "linux-standins":
        from link import standins
        from test_standins import FakeFan
        kw["standins"] = standins.StandIns(FakeFan(), log=lambda m: logs.append("standins: " + m))
node.paste = paste.PasteBroker(node, launch, lambda: os.path.join(folder, name, "staging"), **kw)
threading.Thread(target=node.run, daemon=True).start()


def plain(value):
    """A clipboard value as JSON can carry it."""
    if isinstance(value, tuple) and len(value) == 2 and value[0] == clip.FILES:
        return ["files", list(value[1])]
    if isinstance(value, tuple) and len(value) == 2 and isinstance(value[1], (bytes, bytearray)):
        return ["image", value[0], base64.b64encode(bytes(value[1])).decode()]
    return value


def do(cmd):
    c = cmd["c"]
    if c == "hello":
        return {"version": link.__version__, "name": name}
    if c == "connected":
        return node.ch is not None
    if c == "copy":
        # A copy takes the clipboard from whatever held it. The real helpers
        # say so when it was their promise (paste_win, paste_tk), and only
        # then does the node read the clipboard again - without this, every
        # copy on a computer that had just pasted went unseen.
        h = helpers.get(name)
        if h is not None:
            for m in list(h.got):
                if m["t"] == "offer" and m["seq"] not in released:
                    released.add(m["seq"])
                    h.ch.send({"t": "released", "seq": m["seq"]})
                    time.sleep(0.3)
        value = cmd["v"]
        if isinstance(value, list) and value[0] == "files":
            value = (clip.FILES, value[1])
        elif isinstance(value, list) and value[0] == "image":
            value = (value[1], base64.b64decode(value[2]))
        board.copy(value)
        return True
    if c == "over":
        cap.sink.on_pointer(0, 384, -5, 0)      # the hub's pointer onto the member
        return True
    if c == "screen":
        return node.core.cursor.screen
    if c == "board":
        return plain(board.text)
    if c == "helper":
        h = helpers.get(name)
        return None if h is None else h.got
    if c == "paste":
        helpers[name].paste(cmd["seq"])
        return True
    if c == "logs":
        return logs[-40:]
    if c == "quit":
        node.paste.stop()
        node.stop()
        return True
    return {"error": "unknown command " + c}


for line in sys.stdin:
    cmd = json.loads(line)
    try:
        out = do(cmd)
    except Exception as e:                      # said, and on to the next command
        out = {"error": repr(e)}
    sys.stdout.write(json.dumps(out) + "\n")
    sys.stdout.flush()
    if cmd["c"] == "quit":
        break
