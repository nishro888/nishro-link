"""A port for a test to listen on, that nothing else will take first.

A test picks a port, lets go of it, and a node binds it a moment later. A
port picked by asking the system for any free one (binding port 0) comes
from the range the system also hands out as the source port of outgoing
connections - and in a full run, with dozens of nodes connecting, one of
those took it in between. Seen on CI: the hub's "[Errno 98] Address already
in use" a dozen times over, and a test that timed out waiting for a
connection that could never come.

So ports come from below every system's ephemeral range - Linux's starts at
32768, Windows' at 49152 - and must be free for both TCP and UDP, since a
node binds both on the one port (the link, and discovery).
"""
import random
import socket

TEST_PORTS = range(20000, 30000)
_pick = random.SystemRandom()       # a test that seeds `random` changes nothing here


def free_port() -> int:
    for _ in range(200):
        port = _pick.choice(TEST_PORTS)
        tcp = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        udp = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        try:
            tcp.bind(("0.0.0.0", port))
            udp.bind(("0.0.0.0", port))
            return port
        except OSError:
            continue
        finally:
            tcp.close()
            udp.close()
    raise RuntimeError("no free port between 20000 and 30000 for a test")
