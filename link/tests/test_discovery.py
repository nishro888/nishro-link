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


def test_a_tests_responder_listens_on_loopback_only(aio):
    """conftest.py: nothing in the suite listens on the real network."""
    assert aio._sock.getsockname()[0] == "127.0.0.1"


class Bound:
    """A UDP socket that keeps where it is bound and the interfaces it joins
    the group on, and gets nothing: the receiving thread ends at once."""

    type = socket.SOCK_DGRAM            # runtime.exclusive asks, on Linux

    def __init__(self, *args):
        self.at, self.joined = None, []

    def setsockopt(self, level, option, value):
        if option == socket.IP_ADD_MEMBERSHIP:
            self.joined.append(socket.inet_ntoa(value[4:8]))

    def bind(self, at):
        self.at = at

    def settimeout(self, seconds):
        pass

    def recvfrom(self, size):
        raise OSError("closed")

    def close(self):
        pass


@pytest.mark.parametrize("listen_on, joined", [("", ["0.0.0.0", "192.168.1.20"]),
                                               ("127.0.0.1", [])])
def test_the_group_is_joined_only_listening_on_every_network(monkeypatch, listen_on,
                                                             joined):
    """Bound to one address - loopback, in the tests - a socket gets nothing
    sent to the group, and joining it would tell the network all the same."""
    monkeypatch.setattr(discovery.Responder, "LISTEN_ON", listen_on)
    monkeypatch.setattr(discovery, "local_ipv4s", lambda: ["192.168.1.20"])
    made = []
    r = discovery.Responder(8770, lambda: {})
    assert r.start(make=lambda *a: made.append(Bound()) or made[-1])
    r.stop()
    assert (made[0].at, made[0].joined) == ((listen_on, 8770), joined)


def test_local_addresses_exclude_loopback_and_link_local():
    for a in discovery.local_ipv4s():
        assert not a.startswith(("127.", "169.254.", "0."))


# ------------------------------------------------- this computer's addresses
def addresses(monkeypatch, route=None, interfaces=(), name=(), virtual=()):
    """This computer's addresses as each place they are asked of gives them:
    the default route, the network interfaces (Linux: a network card's, and
    the others' - `virtual`), the computer's name."""
    monkeypatch.setattr(discovery, "_route_address", lambda: route)
    monkeypatch.setattr(discovery, "_interfaces", raising=False,
                        value=lambda: (list(interfaces), list(virtual)))
    monkeypatch.setattr(discovery, "_name_addresses", lambda: list(name))


def interfaces_here(monkeypatch, tmp_path, have, cards, route=None, name=("127.0.1.1",),
                    lower=None):
    """A Linux computer as the kernel describes it: `have`, each interface in
    the system's order with its IPv4 address (None: none); `cards`, those with
    a device behind them in sysfs; `lower`, what each is made from (sysfs:
    lower_<name>); the route's address and the name's."""
    monkeypatch.setattr(sys, "platform", "linux")
    monkeypatch.setattr(socket, "if_nameindex", raising=False,
                        value=lambda: list(enumerate(have, 1)))

    def address_of(interface):
        if have[interface] is None:
            raise OSError(99, "Cannot assign requested address")
        return have[interface]

    monkeypatch.setattr(discovery, "_address_of", address_of)
    for interface in have:
        (tmp_path / interface).mkdir()
        if interface in cards:
            (tmp_path / interface / "device").mkdir()   # sysfs: a link to it
        for made_of in (lower or {}).get(interface, ()):
            (tmp_path / interface / f"lower_{made_of}").mkdir()   # a link too
    monkeypatch.setattr(discovery, "SYS_NET", str(tmp_path), raising=False)
    monkeypatch.setattr(discovery, "_route_address", lambda: route)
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
    addresses(monkeypatch, route=None, interfaces=["10.0.0.1"], virtual=["127.0.0.1"],
              name=["127.0.1.1"])
    assert discovery.local_ipv4s() == ["10.0.0.1"]


def test_every_network_this_computer_is_on_is_listed_the_routes_first(monkeypatch):
    """A cable to the other computer beside the home network: the route's
    address first, then the cable's - as Windows lists every adapter's."""
    addresses(monkeypatch, route="192.168.1.20",             # the cable's listed first
              interfaces=["10.0.0.1", "192.168.1.20"], virtual=["127.0.0.1"],
              name=["127.0.1.1"])
    assert discovery.local_ipv4s() == ["192.168.1.20", "10.0.0.1"]


def test_discovery_asks_on_the_cable_with_no_route_too(monkeypatch):
    """With no default route, a broadcast to 255.255.255.255 has nowhere to
    go on Linux; the network's own broadcast address does."""
    addresses(monkeypatch, route=None, interfaces=["10.0.0.1"], virtual=["127.0.0.1"])
    monkeypatch.setattr(discovery, "NETWORK", True)    # only listed: nothing is sent
    assert ("10.0.0.255", 8770) in discovery._targets(8770, [], True)


def test_a_bridge_for_containers_or_virtual_machines_is_not_an_address(monkeypatch,
                                                                       tmp_path):
    """Seen on the AIO (2026-12-25), with libvirt and Docker installed: after
    its own address came 192.168.122.1 (virbr0) and 172.17.0.1 (docker0) -
    in Details, and as networks to ask on. No other computer can reach
    either: each is a bridge for this computer's own virtual machines or
    containers, with no network card behind it."""
    interfaces_here(monkeypatch, tmp_path, cards=["wlo1"], route="192.168.1.20",
                    have={"lo": "127.0.0.1", "wlo1": "192.168.1.20",
                          "virbr0": "192.168.122.1", "docker0": "172.17.0.1"})
    assert discovery.local_ipv4s() == ["192.168.1.20"]


def test_with_no_route_each_network_card_is_listed_and_no_bridge(monkeypatch, tmp_path):
    """One cable to the other computer, Wi-Fi beside it, Docker installed:
    the cable's and the Wi-Fi's, in the system's order."""
    interfaces_here(monkeypatch, tmp_path, cards=["enp3s0", "wlo1"],
                    have={"lo": "127.0.0.1", "enp3s0": "10.0.0.1",
                          "wlo1": "192.168.1.20", "docker0": "172.17.0.1",
                          "veth1a2b3c": None})
    assert discovery.local_ipv4s() == ["10.0.0.1", "192.168.1.20"]


def test_a_names_address_on_a_bridge_is_left_out_too(monkeypatch, tmp_path):
    """Where the computer's name gives every interface's address (systemd's
    nss-myhostname, as on Fedora and Arch), a bridge's comes with it."""
    interfaces_here(monkeypatch, tmp_path, cards=["wlo1"], route="192.168.1.20",
                    have={"lo": "127.0.0.1", "wlo1": "192.168.1.20",
                          "virbr0": "192.168.122.1"},
                    name=["192.168.1.20", "192.168.122.1"])
    assert discovery.local_ipv4s() == ["192.168.1.20"]


def test_a_vpns_address_comes_after_the_networks_own(monkeypatch, tmp_path):
    """Everything sent through a VPN: the route's address is the tunnel's,
    which no computer beside this one can reach. The network card's comes
    first - setup prints it to type on the other computer - then the
    tunnel's."""
    interfaces_here(monkeypatch, tmp_path, cards=["wlo1"], route="10.8.0.2",
                    have={"lo": "127.0.0.1", "wlo1": "192.168.1.20", "tun0": "10.8.0.2"})
    assert discovery.local_ipv4s() == ["192.168.1.20", "10.8.0.2"]


def test_a_network_on_a_bridge_keeps_its_address(monkeypatch, tmp_path):
    """A network card joined to a bridge (br0) for virtual machines: the
    computer's address, and its route, are the bridge's."""
    interfaces_here(monkeypatch, tmp_path, cards=["enp3s0"], route="192.168.1.20",
                    have={"lo": "127.0.0.1", "enp3s0": None, "br0": "192.168.1.20"},
                    lower={"br0": ["enp3s0"]})
    assert discovery.local_ipv4s() == ["192.168.1.20"]


def test_a_vlan_on_a_card_is_a_network_of_its_own(monkeypatch, tmp_path):
    """A VLAN has no device of its own in sysfs - it is made from one
    (lower_eth0). Noted in the AIO's check of the network cards' rule: a
    second network on one was left out. A macvlan is made the same way."""
    interfaces_here(monkeypatch, tmp_path, cards=["eth0", "wlo1"], route="192.168.1.20",
                    have={"lo": "127.0.0.1", "eth0": None, "wlo1": "192.168.1.20",
                          "eth0.100": "10.0.100.5"},
                    lower={"eth0.100": ["eth0"]})
    assert discovery.local_ipv4s() == ["192.168.1.20", "10.0.100.5"]


def test_a_bond_of_cards_is_a_network(monkeypatch, tmp_path):
    """Two cables as one (bond0): made from both cards."""
    interfaces_here(monkeypatch, tmp_path, cards=["eth0", "eth1"],
                    have={"lo": "127.0.0.1", "eth0": None, "eth1": None,
                          "bond0": "10.0.0.1"},
                    lower={"bond0": ["eth0", "eth1"]})
    assert discovery.local_ipv4s() == ["10.0.0.1"]


def test_a_vlan_on_a_bond_is_made_from_its_cards(monkeypatch, tmp_path):
    """Two steps down: bond0.100 is made from bond0, bond0 from the cards."""
    interfaces_here(monkeypatch, tmp_path, cards=["eth0", "eth1"],
                    have={"lo": "127.0.0.1", "eth0": None, "eth1": None,
                          "bond0": None, "bond0.100": "10.0.100.5"},
                    lower={"bond0": ["eth0", "eth1"], "bond0.100": ["bond0"]})
    assert discovery.local_ipv4s() == ["10.0.100.5"]


def test_a_bridge_a_card_is_joined_to_is_a_network_with_no_route_too(monkeypatch,
                                                                    tmp_path):
    """br0 holds the card and a virtual machine's tap; docker0 only its
    containers' veths, which are made from nothing - so the one is the
    network, the other this computer's own."""
    interfaces_here(monkeypatch, tmp_path, cards=["enp3s0"],
                    have={"lo": "127.0.0.1", "enp3s0": None, "br0": "192.168.1.20",
                          "vnet0": None, "docker0": "172.17.0.1", "veth1a2b3c": None},
                    lower={"br0": ["enp3s0", "vnet0"], "docker0": ["veth1a2b3c"]})
    assert discovery.local_ipv4s() == ["192.168.1.20"]


def test_an_interface_gone_from_sysfs_is_no_card(monkeypatch, tmp_path):
    """Listed, then unplugged before its folder was read: no card, and the
    rest are still listed."""
    monkeypatch.setattr(discovery, "SYS_NET", str(tmp_path), raising=False)
    assert discovery._on_a_card("usb0") is False


def test_made_from_each_other_is_made_from_no_card(monkeypatch, tmp_path):
    """sysfs has no such loop; if it ever had, the walk still ends."""
    interfaces_here(monkeypatch, tmp_path, cards=[], route=None,
                    have={"a": "10.0.0.1", "b": "10.0.0.2"},
                    lower={"a": ["b"], "b": ["a"]})
    assert discovery.local_ipv4s() == []


def test_discovery_asks_on_no_bridge(monkeypatch, tmp_path):
    """Neither its broadcast nor its multicast: the question went to
    192.168.122.255 and 172.17.0.255 too."""
    interfaces_here(monkeypatch, tmp_path, cards=["wlo1"], route="192.168.1.20",
                    have={"lo": "127.0.0.1", "wlo1": "192.168.1.20",
                          "virbr0": "192.168.122.1", "docker0": "172.17.0.1"})
    monkeypatch.setattr(discovery, "NETWORK", True)    # only listed: nothing is sent
    asked = [a for a, _ in discovery._targets(8770, [], True)]
    assert "192.168.1.255" in asked
    assert "192.168.122.255" not in asked and "172.17.0.255" not in asked

    class Joins:
        """A socket that keeps the interfaces it is asked to join the group on."""
        on = []

        def setsockopt(self, level, option, value):
            self.on.append(socket.inet_ntoa(value[4:8]))

    discovery._join_group(Joins())
    assert Joins.on == ["0.0.0.0", "192.168.1.20"]


def test_the_interfaces_are_asked_on_linux_only(monkeypatch):
    """Windows gives every adapter's address for the computer's name."""
    def listed():
        raise AssertionError("asked")

    monkeypatch.setattr(sys, "platform", "win32")
    monkeypatch.setattr(socket, "if_nameindex", listed, raising=False)
    assert discovery._interfaces() == ([], [])


def test_each_interface_is_asked_for_its_address(monkeypatch, tmp_path):
    """In the system's order, a network card's apart from the others'; one
    with no IPv4 address (down, or IPv6 only) is left out."""
    interfaces_here(monkeypatch, tmp_path, cards=["eth0", "wlan0"],
                    have={"lo": "127.0.0.1", "eth0": "10.0.0.1", "tun0": None,
                          "wlan0": "192.168.1.20"})
    assert discovery._interfaces() == (["10.0.0.1", "192.168.1.20"], ["127.0.0.1"])


def test_no_list_of_interfaces_is_no_address(monkeypatch):
    def listed():
        raise OSError("no interfaces")

    monkeypatch.setattr(sys, "platform", "linux")
    monkeypatch.setattr(socket, "if_nameindex", listed, raising=False)
    assert discovery._interfaces() == ([], [])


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
    """And the loopback is no network card: nothing behind it in sysfs."""
    assert discovery._address_of("lo") == "127.0.0.1"
    cards, others = discovery._interfaces()
    assert "127.0.0.1" in others and "127.0.0.1" not in cards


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
