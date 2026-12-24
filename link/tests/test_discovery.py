"""Finding devices by name. See discovery.py.

Driven over loopback with broadcast off, so a test run never sprays the real
network - the laptop and the AIO are on it, and a stray answer from a real
device would make these tests depend on what else is switched on.
"""
import socket
import sys
import time

import pytest

from link import discovery


def free_udp_port():
    s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    s.bind(("127.0.0.1", 0))
    port = s.getsockname()[1]
    s.close()
    return port


@pytest.fixture
def aio():
    """A device called "aio", waiting for a connection, answering on loopback."""
    me = {"name": "aio", "id": "a1a1a1a1", "port": 8770, "waiting": True}
    r = discovery.Responder(free_udp_port(), lambda: me)
    assert r.start()
    r.me = me
    yield r
    r.stop()


def ask(r, q, my_id="laptop-id"):
    return discovery.find(q, r.port, my_id=my_id, timeout=0.6,
                          hints=["127.0.0.1"], broadcast=False)


# ------------------------------------------------------------- messages
def test_a_question_and_an_answer_round_trip():
    q = discovery.parse(discovery.question("aio", "x1"))
    assert (q["t"], q["q"], q["from"]) == ("who", "aio", "x1")
    a = discovery.parse(discovery.answer("aio", "a1", 8770, True))
    assert (a["t"], a["name"], a["id"], a["port"], a["waiting"]) == \
        ("here", "aio", "a1", 8770, True)


@pytest.mark.parametrize("junk", [b"", b"hello", b"\xff\xfe", b"[1,2]",
                                  b'{"t":"who","q":"aio"}',          # not ours
                                  b"x" * 5000])
def test_anything_else_on_the_port_is_ignored(junk):
    assert discovery.parse(junk) is None


@pytest.mark.parametrize("q,ok", [("aio", True), ("AIO", True), (" aio ", True),
                                  ("a1a1", True), ("*", True), ("laptop", False),
                                  ("", False), ("ai", False)])
def test_matching_by_name_id_or_everyone(q, ok):
    assert discovery.matches(q, "aio", "a1a1") is ok


# ------------------------------------------------------------ over UDP
def test_a_device_is_found_by_its_name(aio):
    found = ask(aio, "aio")
    assert [(f.name, f.id, f.addr, f.waiting) for f in found] == \
        [("aio", "a1a1a1a1", "127.0.0.1", True)]


def test_the_name_is_not_case_sensitive(aio):
    assert [f.name for f in ask(aio, "AIO")] == ["aio"]


def test_a_device_is_found_by_its_id(aio):
    """How a paired peer is looked up: the ID survives a rename."""
    assert [f.name for f in ask(aio, "a1a1a1a1")] == ["aio"]


def test_a_different_name_gets_no_answer(aio):
    assert ask(aio, "laptop") == []


def test_everyone_answers_a_star(aio):
    assert [f.name for f in ask(aio, "*")] == ["aio"]


def test_a_device_does_not_answer_its_own_question(aio):
    """Its own broadcast comes back to it; answering would list itself."""
    assert ask(aio, "*", my_id="a1a1a1a1") == []


def test_a_rename_is_answered_at_once(aio):
    aio.me["name"] = "kitchen-pc"
    assert [f.name for f in ask(aio, "kitchen-pc")] == ["kitchen-pc"]
    assert ask(aio, "aio") == []


def test_it_says_whether_it_is_waiting_for_a_connection(aio):
    aio.me["waiting"] = False
    assert [f.waiting for f in ask(aio, "aio")] == [False]


def test_one_dead_address_does_not_stop_the_search(aio):
    """Windows reports an ICMP 'port unreachable' from one send on the NEXT
    receive. A hint pointing at nothing must not end the search early."""
    dead = free_udp_port()
    found = discovery.find("aio", aio.port, my_id="x", timeout=0.6,
                           hints=["127.0.0.1"], broadcast=False)
    s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    s.sendto(b"nothing here", ("127.0.0.1", dead))   # provoke the ICMP
    s.close()
    assert [f.name for f in found] == ["aio"]
    assert [f.name for f in ask(aio, "aio")] == ["aio"]   # and it still answers


def test_the_responder_survives_garbage(aio):
    s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    for junk in (b"", b"\x00" * 900, b"{", b'{"app":"nishro-link","t":"who"}'):
        s.sendto(junk, ("127.0.0.1", aio.port))
    s.close()
    time.sleep(0.1)
    assert [f.name for f in ask(aio, "aio")] == ["aio"]


def test_waiting_devices_are_listed_first():
    ports = []
    rs = []
    for name, waiting in (("zeta", True), ("alpha", False), ("mid", True)):
        me = {"name": name, "id": name + "-id", "port": 8770, "waiting": waiting}
        r = discovery.Responder(free_udp_port(), lambda me=me: me)
        assert r.start()
        rs.append(r)
        ports.append(r.port)
    try:
        found = []
        for p in ports:
            found += discovery.find("*", p, my_id="x", timeout=0.4,
                                    hints=["127.0.0.1"], broadcast=False)
        order = sorted(found, key=lambda f: (not f.waiting, f.name.casefold()))
        assert [f.name for f in order] == ["mid", "zeta", "alpha"]
    finally:
        for r in rs:
            r.stop()


def test_a_second_responder_cannot_take_the_port(aio):
    """Two copies answering on one port would give two answers for one
    device - or, on Windows, the answer from whichever the kernel picked."""
    other = discovery.Responder(aio.port, lambda: aio.me)
    assert other.start() is False


def test_local_addresses_exclude_loopback_and_link_local():
    for a in discovery.local_ipv4s():
        assert not a.startswith(("127.", "169.254.", "0."))


# ------------------------------------------------- this computer's addresses
def addresses(monkeypatch, route=None, interfaces=(), name=()):
    """This computer's addresses as each place they are asked of gives them:
    the default route, the network interfaces (Linux), the computer's name."""
    monkeypatch.setattr(discovery, "_route_address", lambda: route)
    monkeypatch.setattr(discovery, "_interface_addresses", lambda: list(interfaces),
                        raising=False)
    monkeypatch.setattr(discovery, "_name_addresses", lambda: list(name))


def test_the_address_others_reach_comes_first_and_the_names_after(monkeypatch):
    """The address this computer sends from to the rest of the network - the
    default route's - is the one another computer can reach: first, then
    any other its name has (on Windows, a virtual adapter's too)."""
    addresses(monkeypatch, route="192.168.1.20",
              name=["192.168.56.1", "192.168.1.20", "127.0.0.1"])
    assert discovery.local_ipv4s() == ["192.168.1.20", "192.168.56.1"]


def test_a_name_on_127_0_1_1_still_gives_the_address_others_reach(monkeypatch):
    """Debian and Ubuntu give the computer's name 127.0.1.1 (/etc/hosts), so
    the name's addresses are that one only."""
    addresses(monkeypatch, route="192.168.1.20", name=["127.0.1.1"])
    assert discovery.local_ipv4s() == ["192.168.1.20"]


def test_no_route_and_nothing_for_the_name_is_no_address(monkeypatch):
    addresses(monkeypatch, route=None, name=["127.0.1.1"])
    assert discovery.local_ipv4s() == []


def test_with_no_default_route_the_interfaces_give_the_address(monkeypatch):
    """Two computers on one cable, or a network with no gateway: there is no
    default route to ask, and on Debian and Ubuntu the name is 127.0.1.1 -
    so Details showed no address, and discovery had no network of its own
    to ask on. Each interface's own address is that."""
    addresses(monkeypatch, route=None, interfaces=["127.0.0.1", "10.0.0.1"],
              name=["127.0.1.1"])
    assert discovery.local_ipv4s() == ["10.0.0.1"]


def test_every_network_this_computer_is_on_is_listed_the_routes_first(monkeypatch):
    """A cable to the other computer beside the home network: the route's
    address first, then the cable's - as Windows lists every adapter's."""
    addresses(monkeypatch, route="192.168.1.20",             # the cable's listed first
              interfaces=["127.0.0.1", "10.0.0.1", "192.168.1.20"], name=["127.0.1.1"])
    assert discovery.local_ipv4s() == ["192.168.1.20", "10.0.0.1"]


def test_discovery_asks_on_the_cable_with_no_route_too(monkeypatch):
    """With no default route, a broadcast to 255.255.255.255 has nowhere to
    go on Linux; the network's own broadcast address does."""
    addresses(monkeypatch, route=None, interfaces=["127.0.0.1", "10.0.0.1"])
    monkeypatch.setattr(discovery, "NETWORK", True)    # only listed: nothing is sent
    assert ("10.0.0.255", 8770) in discovery._targets(8770, [], True)


def test_the_interfaces_are_asked_on_linux_only(monkeypatch):
    """Windows gives every adapter's address for the computer's name."""
    def listed():
        raise AssertionError("asked")

    monkeypatch.setattr(sys, "platform", "win32")
    monkeypatch.setattr(socket, "if_nameindex", listed, raising=False)
    assert discovery._interface_addresses() == []


def test_each_interface_is_asked_for_its_address(monkeypatch):
    """In the system's order; one with no IPv4 address (down, or IPv6 only)
    is left out."""
    have = {"lo": "127.0.0.1", "eth0": "10.0.0.1", "wlan0": "192.168.1.20"}

    def address_of(name):
        if name not in have:
            raise OSError(99, "Cannot assign requested address")
        return have[name]

    monkeypatch.setattr(sys, "platform", "linux")
    monkeypatch.setattr(socket, "if_nameindex", raising=False,
                        value=lambda: [(1, "lo"), (2, "eth0"), (3, "tun0"), (4, "wlan0")])
    monkeypatch.setattr(discovery, "_address_of", address_of)
    assert discovery._interface_addresses() == ["127.0.0.1", "10.0.0.1", "192.168.1.20"]


def test_no_list_of_interfaces_is_no_address(monkeypatch):
    def listed():
        raise OSError("no interfaces")

    monkeypatch.setattr(sys, "platform", "linux")
    monkeypatch.setattr(socket, "if_nameindex", listed, raising=False)
    assert discovery._interface_addresses() == []


def test_an_interfaces_address_is_read_where_the_kernel_puts_it():
    """struct ifreq: the name in 16 bytes, then a sockaddr_in - its family,
    its port, then the address, at byte 20."""
    asked = []

    def ioctl(fd, request, ifreq):
        asked.append((request, ifreq[:16]))
        return (ifreq[:16] + b"\x02\x00" + b"\x00\x00" + socket.inet_aton("10.0.0.1")
                + bytes(len(ifreq) - 24))

    assert discovery._address_of("eth0", ioctl=ioctl) == "10.0.0.1"
    # SIOCGIFADDR, from linux/sockios.h: one more, 0x8916, SETS the address.
    assert asked == [(0x8915, b"eth0" + bytes(12))]


@pytest.mark.skipif(not sys.platform.startswith("linux"), reason="the Linux kernel's")
def test_an_interfaces_address_is_read_from_the_kernel_here():
    assert discovery._address_of("lo") == "127.0.0.1"
    assert "127.0.0.1" in discovery._interface_addresses()


class Probe:
    """A UDP socket as the OS has it: no address of its own until connect()
    has the OS pick the interface it would send from - Windows refuses to
    say, Linux says 0.0.0.0. connect() sends nothing."""

    def __init__(self, *args):
        self.to = None

    def connect(self, to):
        self.to = to

    def getsockname(self):
        if self.to is None:
            raise OSError("not connected")
        return ("192.168.1.20", 50000)

    def close(self):
        pass


def test_the_route_is_asked_without_sending_anything():
    assert discovery._route_address(make=Probe) == "192.168.1.20"


def test_the_route_here_is_a_real_address_or_none():
    got = discovery._route_address()
    assert got is None or (got.count(".") == 3 and not got.startswith("0."))


# ------------------------------------------- asking from the responder's port
def test_asking_from_the_responders_own_port_gets_the_answer_there(aio):
    """Why questions are sent from 8770: the answer is addressed to wherever the
    question came from, and ufw drops an answer to a random port because Linux
    cannot match it to a question that went to a broadcast address. Asking from
    the responder means the answer lands on the responder's port - here, the
    only place it can be collected."""
    me = {"name": "laptop", "id": "l1", "port": 8770, "waiting": True}
    asker = discovery.Responder(free_udp_port(), lambda: me)
    assert asker.start()
    try:
        found = asker.ask("aio", aio.port, "l1", timeout=0.6,
                          hints=["127.0.0.1"], broadcast=False)
        assert [(f.name, f.addr) for f in found] == [("aio", "127.0.0.1")]
    finally:
        asker.stop()


def test_a_responder_still_answers_while_it_is_asking(aio):
    """Asking and answering share one socket; neither may starve the other."""
    me = {"name": "laptop", "id": "l1", "port": 8770, "waiting": True}
    asker = discovery.Responder(free_udp_port(), lambda: me)
    assert asker.start()
    try:
        import threading
        t = threading.Thread(target=lambda: asker.ask(
            "nobody", aio.port, "l1", timeout=0.8, hints=["127.0.0.1"],
            broadcast=False))
        t.start()
        time.sleep(0.1)
        got = discovery.find("laptop", asker.port, my_id="x", timeout=0.4,
                             hints=["127.0.0.1"], broadcast=False)
        t.join()
        assert [f.name for f in got] == ["laptop"]
    finally:
        asker.stop()


def test_a_stopped_responder_falls_back_to_a_plain_search(aio):
    me = {"name": "laptop", "id": "l1", "port": 8770, "waiting": True}
    asker = discovery.Responder(free_udp_port(), lambda: me)
    found = asker.ask("aio", aio.port, "l1", timeout=0.6, hints=["127.0.0.1"],
                      broadcast=False)                 # never started
    assert [f.name for f in found] == ["aio"]
