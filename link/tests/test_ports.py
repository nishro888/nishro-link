"""The tests' own ports (ports.py): one is given out only if nothing holds it,
on loopback - where the tests' nodes listen (conftest.py) - or on every
network. On Windows a port held at one of the two can still be bound at the
other, so each is asked."""
import socket

import pytest

import ports
from link import runtime


@pytest.mark.parametrize("kind", [socket.SOCK_STREAM, socket.SOCK_DGRAM])
def test_a_port_held_on_loopback_is_not_given_out(kind):
    """Held as a test's node holds it, for its use alone. Asked only on
    0.0.0.0, Windows said such a port was free - and an earlier test's hub
    still held the one the next test was given."""
    held = socket.socket(socket.AF_INET, kind)
    runtime.exclusive(held)
    held.bind(("127.0.0.1", 0))
    try:
        assert ports._free(held.getsockname()[1]) is False
    finally:
        held.close()


def test_a_port_held_on_every_network_is_not_given_out():
    """By a program that asked for nothing more (only bound: it does not
    listen). Windows lets 127.0.0.1 be bound alongside it."""
    held = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    held.bind(("0.0.0.0", 0))
    try:
        assert ports._free(held.getsockname()[1]) is False
    finally:
        held.close()


def test_a_port_given_out_is_free_and_below_the_systems_own():
    port = ports.free_port()
    assert port in ports.TEST_PORTS and ports._free(port)
