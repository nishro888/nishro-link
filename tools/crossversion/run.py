"""An earlier release and the code in this working tree, linked: text, an
image and files copied on each computer and pasted on the other, with each
version as the hub in turn, and each playing Windows or Linux. This is
RELEASING.md's "one computer on the previous 1.x release" check, done in
two processes on one computer - no mouse, keyboard or clipboard of its own
is touched (node.py). It does not replace the check on real computers.

    python tools/crossversion/run.py v1.3.0

The release is any git revision from 1.2.0 on (the first with the paste
broker). It is taken out of git into a temporary folder and removed after;
the working tree is used as it is, changes not yet committed included.
Exit code 1 if anything failed.
"""
import base64
import io
import json
import os
import shutil
import socket
import subprocess
import sys
import tarfile
import tempfile
import time

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.dirname(os.path.dirname(HERE))
PNG = b"\x89PNG\r\n\x1a\n" + os.urandom(40000)


def take_out(rev, into):
    """The tree of `rev`, written to `into` - git archive, so neither the
    working tree nor git's own records change."""
    tar = subprocess.run(["git", "-C", REPO, "archive", "--format=tar", rev],
                         stdout=subprocess.PIPE, stderr=subprocess.PIPE)
    if tar.returncode:
        sys.exit("no such release in git: %s (%s)" % (rev, tar.stderr.decode().strip()))
    with tarfile.open(fileobj=io.BytesIO(tar.stdout)) as t:
        if hasattr(tarfile, "data_filter"):     # 3.12+: say so, or it warns
            t.extractall(into, filter="data")
        else:
            t.extractall(into)
    if not os.path.exists(os.path.join(into, "link", "paste.py")):
        sys.exit("%s has no paste broker: this check starts at 1.2.0" % rev)


class Proc:
    """One node (node.py) in a process of its own, asked one command at a time."""

    def __init__(self, repo, role, port, folder, kinds):
        self.label = role + " (" + kinds + ")"
        self.err = open(os.path.join(folder, role + ".err"), "w")
        self.p = subprocess.Popen(
            [sys.executable, "-I", os.path.join(HERE, "node.py"),
             repo, role, str(port), folder, kinds],
            stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=self.err,
            universal_newlines=True, bufsize=1)

    def __call__(self, c, **kw):
        kw["c"] = c
        self.p.stdin.write(json.dumps(kw) + "\n")
        self.p.stdin.flush()
        while True:
            line = self.p.stdout.readline()
            if not line:
                raise RuntimeError(self.label + " ended; see " + self.err.name)
            try:
                return json.loads(line)
            except ValueError:
                continue                        # something the node printed, not an answer

    def close(self):
        try:
            self("quit")
        except Exception:
            pass                                # it ended already; it is waited for below
        try:
            self.p.wait(timeout=10)
        except subprocess.TimeoutExpired:
            self.p.kill()
            self.p.wait()
        self.err.close()


def free_port():
    s = socket.socket()
    s.bind(("127.0.0.1", 0))
    port = s.getsockname()[1]
    s.close()
    return port


def wait(fn, timeout, what):
    end = time.monotonic() + timeout
    while time.monotonic() < end:
        if fn():
            return
        time.sleep(0.1)
    raise TimeoutError(what)


def tree(top):
    """{path below top's folder: bytes} for a file or a folder."""
    if os.path.isfile(top):
        with open(top, "rb") as f:
            return {os.path.basename(top): f.read()}
    out = {}
    for d, _, names in os.walk(top):
        for n in names:
            p = os.path.join(d, n)
            with open(p, "rb") as f:
                out[os.path.relpath(p, os.path.dirname(top)).replace("\\", "/")] = f.read()
    return out


def receive(rx, kind, expect, before, timeout=30):
    """What `rx` makes of a copy on the other computer: on its clipboard at
    once (text before 1.3.0, and text and images on Linux), or offered and
    brought at a paste - which this pastes, and compares."""
    end = time.monotonic() + timeout
    pasted = None
    while time.monotonic() < end:
        board = rx("board")
        if kind == "text" and board == expect:
            return "on the clipboard at once"
        if kind == "image" and isinstance(board, list) and board[:1] == ["image"] \
                and base64.b64decode(board[2]) == expect:
            return "on the clipboard at once"
        got = (rx("helper") or [])[before:]
        offers = [m for m in got if m["t"] == "offer" and (m.get("kind") or "files") == kind]
        if offers and pasted is None:
            pasted = offers[-1]["seq"]
            rx("paste", seq=pasted)
        if pasted is not None:
            mine = [m for m in got if m.get("seq") == pasted]
            failed = [m for m in mine if m["t"] == "failed"]
            if failed:
                raise AssertionError("the paste failed: %s" % failed)
            if kind in ("text", "image"):
                parts = [m for m in mine if m["t"] == "value"]
                if parts and len(parts) >= parts[0]["n"]:
                    v = "".join(m["v"] for m in sorted(parts, key=lambda m: m["i"]))
                    same = v == expect if kind == "text" else base64.b64decode(v) == expect
                    if not same:
                        raise AssertionError(kind + " arrived different")
                    return "offered, brought at the paste"
            else:
                done = [m for m in mine if m["t"] == "done"]
                if done:
                    have = {}
                    for top in done[0]["tops"]:
                        have.update(tree(top))
                    if have != expect:
                        raise AssertionError("files arrived different: %s, not %s"
                                             % (sorted(have), sorted(expect)))
                    return "offered, brought at the paste"
        time.sleep(0.1)
    raise TimeoutError("%s never arrived on the %s; its log ends: %s"
                       % (kind, rx.label, rx("logs")[-8:]))


def mix(hub_repo, hub_kinds, member_repo, member_kinds, folder):
    """The two linked; each kind copied on each side and pasted on the other."""
    src = os.path.join(folder, "src")
    os.makedirs(os.path.join(src, "Album", "inner"))
    with open(os.path.join(src, "Album", "inner", "photo.jpg"), "wb") as f:
        f.write(os.urandom(300000))
    with open(os.path.join(src, "Album", "list.txt"), "w") as f:
        f.write("one\ntwo")
    with open(os.path.join(src, "letter.docx"), "wb") as f:
        f.write(os.urandom(5000))
    want = {}
    for top in ("Album", "letter.docx"):
        want.update(tree(os.path.join(src, top)))
    port = free_port()
    hub = Proc(hub_repo, "hub", port, folder, hub_kinds)
    member = Proc(member_repo, "member", port, folder, member_kinds)
    title, rows = "?", []
    try:
        vh, vm = hub("hello"), member("hello")
        title = "hub %s (%s) + member %s (%s)" % (vh["version"], hub_kinds,
                                                vm["version"], member_kinds)
        wait(lambda: hub("connected") and member("connected"), 15, "the two to connect")
        rows.append("connected")
        for tx, rx, way in ((member, hub, "member -> hub"), (hub, member, "hub -> member")):
            if tx is hub:                       # the hub copies once its pointer is over there
                hub("over")
                wait(lambda: member("screen") == "aio", 5, "the pointer on the member")
            for kind, value, expect in (
                    ("text", "copied, " + way, "copied, " + way),
                    ("image", ["image", "image/png", base64.b64encode(PNG).decode()], PNG),
                    ("files", ["files", [os.path.join(src, "Album"),
                                         os.path.join(src, "letter.docx")]], want)):
                before = len(rx("helper") or [])
                tx("copy", v=value)
                try:
                    rows.append("%s, %s: ok - %s" % (way, kind, receive(rx, kind, expect, before)))
                except Exception as e:
                    rows.append("%s, %s: FAILED - %s" % (way, kind, e))
    except Exception as e:
        rows.append("FAILED - %r" % e)
    finally:
        hub.close()
        member.close()
    return title, rows


def main():
    if len(sys.argv) != 2:
        sys.exit(__doc__)
    work = tempfile.mkdtemp(prefix="nishro-crossversion-")
    try:
        old = os.path.join(work, "release")
        take_out(sys.argv[1], old)
        bad = 0
        mixes = ((REPO, "windows", old, "windows"), (old, "windows", REPO, "windows"),
                 (old, "windows", REPO, "linux"), (REPO, "linux", old, "windows"),
                 (old, "windows", REPO, "linux-standins"))
        for n, (hub_repo, hub_kinds, member_repo, member_kinds) in enumerate(mixes):
            folder = os.path.join(work, "mix%d" % n)
            os.makedirs(folder)
            title, rows = mix(hub_repo, hub_kinds, member_repo, member_kinds, folder)
            print(title)
            for r in rows:
                print("   ", r)
                bad += "FAILED" in r
            sys.stdout.flush()
        print("failed: %d" % bad)
        return 1 if bad else 0
    finally:
        shutil.rmtree(work, ignore_errors=True)


if __name__ == "__main__":
    sys.exit(main())
