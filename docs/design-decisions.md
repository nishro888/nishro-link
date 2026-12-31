# Design decisions

**Why Nishro Link is built the way it is.** Every major choice in the project:
what was chosen, what else was considered, why, and what it costs. Each section
ends with **In one sentence**, the short answer to "why did you do it that way?".

[DESIGN.md](../link/DESIGN.md) is the full technical specification; this page
is the reasoning behind it. The last two sections are
[bugs that taught something](#23-bugs-that-taught-something) and
[quick answers](#25-quick-answers) for the questions people ask most.

---

## Contents

1. [The problem and its constraints](#1-the-problem-and-its-constraints)
2. [The architecture in one picture](#2-the-architecture-in-one-picture)
3. [Peers with a hub, not a server and clients](#3-peers-with-a-hub-not-a-server-and-clients)
4. [The baton and epochs](#4-the-baton-and-epochs)
5. [The keyboard follows the pointer, not control](#5-the-keyboard-follows-the-pointer-not-control)
6. [Safety properties before features](#6-safety-properties-before-features)
7. [The wire protocol: JSON lines over TCP](#7-the-wire-protocol-json-lines-over-tcp)
8. [Finding devices by name](#8-finding-devices-by-name)
9. [Passwords: generated words, a slow key](#9-passwords-generated-words-a-slow-key)
10. [Encryption: X25519, HKDF, ChaCha20-Poly1305](#10-encryption-x25519-hkdf-chacha20-poly1305)
11. [Adding a device: the group password, sealed twice](#11-adding-a-device-the-group-password-sealed-twice)
12. [Capturing and playing input on each system](#12-capturing-and-playing-input-on-each-system)
13. [A system service, and on Windows a desk agent](#13-a-system-service-and-on-windows-a-desk-agent)
14. [The window is only a client](#14-the-window-is-only-a-client)
15. [The arrangement: rectangles compiled into doors](#15-the-arrangement-rectangles-compiled-into-doors)
16. [The clipboard: announce, then fetch](#16-the-clipboard-announce-then-fetch)
17. [Finding the pointer: what counts as a shake](#17-finding-the-pointer-what-counts-as-a-shake)
18. [Latency: where it really came from](#18-latency-where-it-really-came-from)
19. [Why Python, and why Tk](#19-why-python-and-why-tk)
20. [Packaging and releases](#20-packaging-and-releases)
21. [Testing](#21-testing)
22. [Versions and compatibility](#22-versions-and-compatibility)
23. [Bugs that taught something](#23-bugs-that-taught-something)
24. [Known limits, and what would come next](#24-known-limits-and-what-would-come-next)
25. [Quick answers](#25-quick-answers)

---

## 1. The problem and its constraints

A desk with a Windows laptop and an Ubuntu desktop, each with its own keyboard
and mouse. The goal: **one set of hands for both**, the way a hardware KVM
switch or Synergy works, with these constraints:

| Constraint | Consequence |
|---|---|
| **Windows and Linux**, including **Wayland** | Wayland forbids one program reading or moving another's input, so the X11 tricks older tools use are out. |
| **Whichever mouse is in reach drives** | No fixed "server" computer: every computer must be able to capture *and* inject. |
| **Works at the login and lock screens** | Must run before anyone logs in: a system service, not a user app. |
| **Local network only, no accounts, no cloud** | Devices find and trust each other on the network by themselves. |
| **Carries passwords typed on another computer** | Encryption and authentication are not optional. |
| **Runs on a low-power Celeron all-in-one** | Light on CPU and memory; no heavy runtime. |
| **Never leaves a computer unusable** | Every failure must end with each computer having its own mouse and keyboard back. |

**In one sentence:** a software KVM for mixed Windows and Wayland desks, where
any computer's mouse can drive, that works from boot and fails safe.

---

## 2. The architecture in one picture

Every computer runs the same program. Inside it, the logic that decides things
is kept apart from everything that touches the operating system:

```mermaid
flowchart LR
    subgraph Computer["One computer - the same program everywhere"]
        CAP["Capture<br/>hooks / evdev"] --> CORE
        CORE["NodeCore<br/>pure logic: baton, cursor,<br/>arrangement, routing"] --> INJ["Injector<br/>SendInput / uinput"]
        CORE <--> CH["LineChannel<br/>JSON lines, encrypted"]
        API["Control API<br/>127.0.0.1, token"] <--> CORE
    end
    WIN["The window<br/>Tk"] <--> API
    CH <--> NET(("LAN<br/>TCP/UDP 8770"))
    NET <--> HUB["The hub<br/>another computer"]
```

- **NodeCore** is pure: input events and messages go in, *actions* come out
  (send this, inject that). It never touches a socket or a device, so all of its
  behaviour is testable on any machine.
- **Node** is the shell around it: sockets, threads, the capture and the
  injector.
- The **window** is a separate client over a local HTTP API ([§14](#14-the-window-is-only-a-client)).

**In one sentence:** a pure decision core wrapped in a thin OS shell, the same
program on every computer, with the window as a separate client.

---

## 3. Peers with a hub, not a server and clients

**Decision.** Every computer is an equal *node*. One of them is the **hub**:
the others connect to it, it relays between them, and it alone decides who is
in control. That is an administrative role only; the hub's mouse has no
privilege.

| Option | Why not |
|---|---|
| **Server and clients** (Synergy, Barrier, Input Leap) | Only the server's keyboard and mouse are shared. Here, whichever mouse is in reach must drive. |
| **Full mesh, every pair connected** | *n²* connections and *n²* things to keep in sync, with no one to settle a tie. |
| **Distributed agreement** (a consensus protocol) | Correct, but vastly more complex than a few computers on one desk need. |
| **One arbiter: the hub** ✔ | Every claim goes to one place, so two computers can never both believe they are driving. |

**The cost:** if the hub is off, nobody can drive. That is made safe, not
hidden: with no hub, every computer simply keeps its own mouse and keyboard,
like a normal PC. Any computer can be the hub; a group of one is its own hub.

**In one sentence:** a single arbiter makes "two computers both driving"
impossible rather than unlikely, and the only cost, a hub that is off, fails
back to normal PCs.

### 3.1 Later: data may travel member to member

**Direction for later (2026-10-19, the maintainer; [moving-windows.md](moving-windows.md),
section 9).** The hub stays the one arbiter. In time, a moved window's
pictures - and files - need not pass through it: the hub could introduce
two members to each other for one data channel, and relay the data itself
only when the two cannot reach each other directly. **For now the hub
carries everything between members** - the fewest changes now, and traffic
optimization later, with a topology and connection architecture designed
for it first.

This is not the full mesh turned down above. Nothing is kept in step
between members, and no member decides anything: a data channel carries one
window between two devices the hub has introduced, proved with the group
password and sealed like every other channel, and it closes when the window
does.

**In one sentence:** decisions still have one place to go; only the bytes
take the shortest road.

---

## 4. The baton and epochs

**Decision.** Control is a **baton**. A computer whose mouse moves asks the hub
for it; the hub grants it and tells everyone. Every grant has an **epoch**, a
number that goes up by one each time, and every input message carries the epoch
it was sent under.

```mermaid
sequenceDiagram
    participant A as AIO (mouse moved)
    participant H as Laptop (hub)
    participant B as Other members
    A->>H: claim
    H->>H: arbiter grants: holder = AIO, epoch = 7
    H-->>A: baton (holder AIO, epoch 7)
    H-->>B: baton (holder AIO, epoch 7)
    A->>H: pointer moves, keys (epoch 7)
    Note over H: input stamped with an older epoch is dropped
```

**Why epochs:** after a handover, messages from the previous holder may still
be in flight. Without an epoch, a late "pointer moved" from the old holder would
yank the pointer back. With one, anything stamped with an old epoch is simply
discarded. It is the same idea as a fencing token in distributed locks.

**Why a claim needs a *deliberate* movement** (8 pixels within 300 ms, or a
click if you choose): a desk gets bumped. A twitch must not steal control.

**The watchdog:** suppressing a computer's own mouse is only allowed while the
baton is *live*: heard from within 1.5 s, with keep-alives every 0.4 s. A
silent holder, such as a crashed program or a dead link, means every computer
takes its own input back.

**In one sentence:** one hub-granted baton with a rising epoch, so stale input
from a previous holder can never move the pointer, and a watchdog so a silent
holder can never freeze anyone.

---

## 5. The keyboard follows the pointer, not control

**Decision.** Keys go to the computer whose **screen the pointer is on**, not to
the computer whose mouse is driving.

Driving from the AIO with the pointer on the laptop's screen, you are
*looking* at the laptop. Your keys must go there. This is also what makes a
keyboard on one computer useful with the pointer on another, whichever mouse
moved it.

**In one sentence:** you type where you are looking, and you are looking where
the pointer is.

---

## 6. Safety properties before features

A program that grabs every keyboard and mouse can lock someone out of their own
computer. So the design starts from promises, not features
([DESIGN.md §4](../link/DESIGN.md#4-safety-properties)):

| | Promise | How |
|---|---|---|
| **P1** | The physical mouse never freezes. | Nothing on the input-hook thread may block. Hooks only queue; everything else happens on other threads. On Windows a slow low-level hook freezes the pointer for the *whole* computer. |
| **P2** | Suppression requires a live baton. | The watchdog above. |
| **P2b** | You always get your machine back. | **Both Ctrl keys** release everything, on every computer, handled at the capture layer where nothing else can intercept it. |
| **P3** | No key stays down. | Every key and button pressed on a computer's behalf is tracked and released on any handover, disconnect or doubt. |
| **P4** | Fail open. | An error while handling an event passes the event through rather than swallowing it. |
| **P5** | Nothing is injected from an unauthenticated peer. | Input is played only after both sides have proved the password. |
| **P6** | Injected input is never mistaken for local input. | Windows marks injected events with a flag; on Linux our own virtual device is skipped by name. Otherwise two computers would ping-pong control forever at wire speed. |

**In one sentence:** the failure modes of an input-grabbing program are severe,
so safety properties came first and every feature has to keep them.

---

## 7. The wire protocol: JSON lines over TCP

**Decision.** One JSON object per line, over one TCP connection per peer.

| Option | Why not |
|---|---|
| **A binary format** (Protocol Buffers, MessagePack) | Input is tiny, about 1 KB/s while moving. A dependency and an unreadable wire buy nothing measurable. |
| **UDP for the pointer** | Loss and reordering would need their own handling, and keys must *never* be lost or reordered. On a LAN, TCP's latency is not the bottleneck ([§18](#18-latency-where-it-really-came-from)). |
| **JSON lines on TCP** ✔ | In the standard library; readable in a debugger or `nc` at 2 a.m.; TCP gives order and reliability for free. |

**What makes TCP quick enough:**

- **TCP_NODELAY**: no waiting to fill packets.
- **Batching:** whatever is queued goes out in one write, one packet.
- **Collapsing:** a pointer position superseded by a newer one before it was
  sent is dropped, since positions are absolute and only the newest matters.
  Nothing else is merged or reordered.
- **A bounded queue** that keeps the *newest* events, so a slow link shows up
  as a skipped frame, never as a pointer trailing seconds behind.

**Guard rails:** a line longer than 128 KiB closes the connection, because a
peer that never sends a newline must not grow memory forever. The protocol
version is checked on the first message, so a mismatch is a clear refusal
instead of a confusing failure three messages later.

**In one sentence:** readable JSON lines over TCP, made fast with no-delay,
batching and collapsing of superseded pointer positions, because the traffic is
tiny and correctness of key order matters more than bytes.

---

## 8. Finding devices by name

**Decision.** No IP addresses anywhere. A device is found by **name** with a
small UDP question broadcast on the LAN (and to a multicast group,
`239.255.87.70`), on the **same port** as the link, 8770.

| Option | Why not |
|---|---|
| **Type an IP address** | Addresses change with DHCP, and people should not need to know them. |
| **mDNS / Bonjour / Avahi** | Another dependency and service; Windows support is uneven; another firewall rule. |
| **ARP or ping sweeps** | They say a machine exists, not what it is called or whether it runs Nishro Link. |
| **A tiny broadcast "who is *name*?"** ✔ | Standard library only; one port, so one firewall rule covers everything. |

**Details that matter:**

- A pairing remembers the peer's permanent **device ID** and its last address.
  Dialling tries the remembered address first; if it fails, or reaches a
  *different* device (the address went to another machine), it searches again.
- **Answers are not trusted.** Anything on the network can claim to be "aio".
  That is fine: the handshake still demands the password, and a fake gets
  nothing it can use ([§9](#9-passwords-generated-words-a-slow-key)).
- Questions are sent **from port 8770** so the answer comes back to 8770. A
  Linux firewall drops an answer to a random port because it cannot match it to
  a question sent to a broadcast address.

**In one sentence:** a one-packet "who is *name*?" on the link's own port:
no dependencies, one firewall rule, and the answer is only a hint because
authentication happens afterwards.

---

## 9. Passwords: generated words, a slow key

**Decision.** Every device **generates** its password: four words from the
EFF short word list (1,239 words), such as `tiger-lemon-coral-radio`, about
41 bits. What devices prove to each other is not the password but a **slow key**
made from it: **PBKDF2-SHA256, 2¹⁹ rounds**, salted with the hub's device ID.

Why each piece:

- **Generated, not chosen:** people choose weak passwords, and this one matters
  (it guards keystrokes).
- **Words, not random characters:** it is read off one screen and typed on
  another. Words are easy to read, say and type. Capitals, spaces and dashes are
  ignored.
- **A slow key:** anyone who records a handshake can try guesses offline. Each
  guess costs 2¹⁹ hashes, so 41 bits of password become about **60 bits of
  work**, more than the 12 random characters it replaced. It costs half a second,
  once per password, on the slowest machine, and is then cached.
- **Salted with the hub's device ID:** a table precomputed for one group is
  useless against another.
- **PBKDF2 rather than scrypt or Argon2:** it is in Python's standard library
  everywhere, back to Python 3.8, with nothing to compile.

**The honest limit:** a **PAKE** (a password-authenticated key exchange such as
SPAKE2 or OPAQUE) would stop offline guessing entirely: a recorded handshake
would reveal nothing to guess against. None is available in a vetted, widely
packaged Python library, and a home-made one is exactly what not to ship. It is
the first thing on the security wish-list.

**In one sentence:** generated four-word passwords, readable across a desk,
stretched with 2¹⁹ rounds of PBKDF2 to about 60 bits of work per offline
guess; a PAKE would be better and is the next step.

---

## 10. Encryption: X25519, HKDF, ChaCha20-Poly1305

**Decision.** Every connection runs an **ephemeral X25519** key exchange inside
the password handshake. Session keys come from **HKDF-SHA256** over the X25519
secret *and* the password key. Every frame after the handshake is sealed with
**ChaCha20-Poly1305**. All three come from the **`cryptography`** library, the
same primitives WireGuard and TLS 1.3 use.

```mermaid
sequenceDiagram
    participant D as Dialler (member)
    participant H as Hub
    H->>D: auth: nonce Nh, device ID, X25519 public key Ph
    D->>D: slow key K from the password (PBKDF2)
    D->>H: hello: nonce Nd, public key Pd,<br/>proof = HMAC(K, Nh, names, Ph, Pd)
    H->>H: check the proof (it covers both public keys)
    H->>D: welcome: the hub's own proof over Nd, Ph, Pd
    Note over D,H: both: secret = X25519(own private, other public)<br/>keys = HKDF(secret + K, salt = Nh and Nd), one per direction
    D-->>H: ChaCha20-Poly1305 frames, numbered
    H-->>D: ChaCha20-Poly1305 frames, numbered
```

**Why each primitive:**

| Choice | Why |
|---|---|
| **X25519** | Fast, constant-time, no invalid-curve pitfalls. **Ephemeral** keys, thrown away with the connection, give **forward secrecy**: traffic recorded today stays secret even if the password leaks tomorrow. Keys that would make an all-zero secret are refused. |
| **Binding both public keys into the password proofs** | A machine in the middle cannot swap in its own keys without remaking a proof, which needs the password. This is what turns a plain Diffie-Hellman into an *authenticated* one. |
| **HKDF over the X25519 secret *and* the password key** | The session keys need *both*: an attacker has to break the exchange *and* know the password. |
| **ChaCha20-Poly1305** | An authenticated cipher: confidentiality and tamper detection in one. Fast in software on every CPU, including low-power ones, with no timing side channels. It is WireGuard's cipher. |
| **Frame numbers as nonces, never sent** | TCP delivers in order, so both ends count. A dropped, replayed, reordered or altered frame fails authentication and ends the connection. |
| **One key per direction** | A frame can never be reflected back to its sender as if it were the other side's. |

**Why not TLS?** Python's own TLS cannot key a connection from a shared password
before Python 3.13, and the alternative, certificates, means either a certificate
authority or "trust this fingerprint?" prompts. Pairing by name and password is
the whole user experience, so the handshake is password-authenticated from the
start.

**Why not the Noise framework?** The handshake is essentially a Noise-style
pattern with a pre-shared key, but there is no widely packaged, maintained
Python Noise library; composing the same standard primitives from
`cryptography` directly is smaller and easier to audit.

**A lesson built in.** An earlier version sealed frames with a keystream built
from BLAKE2 hashes: standard pieces, assembled at home. It was replaced before
the first public release, because anyone reviewing a program that carries
keystrokes should find standard constructions from a vetted library.

**In one sentence:** an ephemeral X25519 exchange bound into mutual password
proofs, keys from HKDF over both the exchange and the password, and
ChaCha20-Poly1305 on every numbered frame, which gives authentication, forward
secrecy, and replay and tamper detection, all from a vetted library.

---

## 11. Adding a device: the group password, sealed twice

When a computer adds another, it has to hand over the **group's** hub and
password. That happens inside a connection authenticated with the **new
device's** own password (which the person just typed), encrypted like every
other link. Inside it, the group password is **sealed a second time** under the
new device's password key (ChaCha20-Poly1305, key from HKDF over that key and
two fresh nonces).

- The group password **never** crosses the network in the clear, not even
  inside an otherwise encrypted link.
- A computer that already has devices of its own **cannot join** another group:
  its devices would be stranded. It can only add.
- Removing a device gives it a group of its own with a **new** password; the
  hub refuses its ID until it is deliberately added again.

**In one sentence:** the group password travels only inside a connection
authenticated by the new device's own password, and is sealed again inside it.

---

## 12. Capturing and playing input on each system

| | Windows | Linux |
|---|---|---|
| **Reading input** | Low-level hooks (`WH_MOUSE_LL`, `WH_KEYBOARD_LL`) | **evdev**: reading `/dev/input/*` directly |
| **Swallowing input** (while it goes elsewhere) | The hook returns "handled" | `EVIOCGRAB`: an exclusive grab of the device |
| **Playing input** | `SendInput` / `keybd_event` | **uinput**: a virtual keyboard and mouse the kernel treats as real |
| **Telling our own input apart** (P6) | The `INJECTED` flag Windows sets | Our virtual device's name |

**Why hooks on Windows, not Raw Input:** Raw Input can *read* but not *stop*
input. When the pointer is on another computer, the local mouse must not also
move the local pointer.

**Why evdev and uinput on Linux, not X11 or portals:**

| Option | Why not |
|---|---|
| **X11 (XTest, XInput)** | Does not exist on Wayland, and Wayland is the default on Ubuntu. |
| **Desktop portals and libei** | The modern, sandbox-friendly way, but: a permission prompt, desktop-specific support that arrived only in recent releases, and **nothing at the login screen**. |
| **evdev + uinput** ✔ | Works identically on Wayland, X11, GNOME, KDE, the login screen and the lock screen, back to old distributions. |

**The cost, stated plainly:** reading every input device needs membership of
the `input` group, whose members can read every keyboard. It is the same power
any tool of this kind needs; the package adds only the person installing it,
and the security page says so.

One more detail learned the hard way: devices are **re-scanned every two
seconds**, so a keyboard that connects after start-up (a wireless one waking,
a Bluetooth one after login) is picked up ([§23](#23-bugs-that-taught-something)).

**A key ends where it began.** A key held while the pointer crosses belongs
to the computer it was pressed on until it is let go: its repeats and its
release go there, as a mouse button's release already did (the maintainer's
choice, 2026-11-21). Before, each key event went where the pointer was at
that moment, so Ctrl held across a crossing had its release swallowed for
the other computer - Windows saw it go down and never come up, and scrolling
zoomed the page until Ctrl was pressed again. On Windows the hook decides
each key alone. Linux grabs a whole device or none of it, so a keyboard
with a key held there is taken once that key is let go - meanwhile it still
types there - and the kernel's own record of held keys settles a release
that never came. The send queue, full in a stall, now sheds only pointer
positions, never a key's or a button's release.

**A keyboard is taken with the keys, a mouse with the mouse.** Driven from
another computer with the pointer here, only the mouse is swallowed: its
moves ask for control back, and the keyboard types here as it is. Linux
takes a whole device, and every device used to be taken whenever either was
swallowed - so the keyboard went with the mouse, its keys reached NodeCore,
which plays nothing for the computer the pointer is on, and they were lost
(reported 2026-12-23: the AIO's keyboard dead under the laptop's mouse; so
since 0.9). A device that points and cannot type is taken with the mouse;
everything else - a keyboard, its media keys, a keyboard with a touchpad -
with the keys.

**A number-pad key goes as its own keyboard means it.** What the number pad
types depends on Num Lock, and each computer has its own. The maintainer's
choice (2026-12-23): the keyboard a key is typed on decides. So the sender
resolves it - Windows has already (a digit is `VK_NUMPAD7`, Home is
`VK_HOME`); Linux asks its keyboards' Num Lock light and sends Home for a
number-pad 7 with it off - and on the wire a number-pad digit always means
the digit. Windows types `VK_NUMPAD7` as 7 whatever its own Num Lock is
(measured). Linux would read it as Home with its own off, so it then types
the same digit from the main rows. Each is decided at the press, so the key
that goes down is the key that comes up. And Num Lock itself became local,
like power and sleep: the number pad in your hand follows the light on that
keyboard. Before, its keys were in no table at all, and were dropped.

**Caps Lock is one for the group.** Caps Lock goes where the pointer is, as
every key does, so each computer's changed only while the pointer was on
it, and one keyboard typed in two cases. The maintainer's choice
(2026-12-25): "caps lock change should affect all connected device, and
states should be same everywhere". So the key still goes where the pointer
is - the next letter there must come out right at once - and then each
computer's Caps Lock is read, and a change not made to match becomes the
group's: the hub decides, in the order the changes reach it, as it does for
the baton, and the others press Caps Lock where theirs differs. What is
compared is the state, never a count of presses: a press can be lost with a
link, a program can change Caps Lock with no key, and where Caps Lock is
made Ctrl or Escape a press is not Caps Lock at all - there one press made
to match shows that nothing changed, and no more are made, as each would be
a stray Escape in the person's program. A member's own change waits for the
hub's answer, so a decision that crossed it on the way is not followed and
the person's press is never undone. One trap was found on paper, writing
the design notes: a press on its way is not seen for a moment, so an ask
that undid it - Caps Lock pressed by mistake and at once again, the two
words arriving together over Wi-Fi - made no second press; that computer
ended on, and told everyone so. Now the presses on their way are counted,
and the computer reads "cannot tell" until they have landed. Bangla typing
had counted Caps Lock presses itself, which no longer sees them all; it is
given the reading. And on Linux a keyboard held for another computer hears
nothing from the desktop - the kernel passes lights only from the holder -
so the capture sets its lamps from the virtual device's, which the desktop
keeps.

**On Linux the pointer is worked out - and put where the count starts.**
Wayland tells no program where the pointer is, so the capture follows it
from the mouse with the desktop's own acceleration (`pointer_accel.py`, a
port of libinput's). That needs a start, and there is nowhere to read one:
GNOME Shell's Eval is shut, and a screencast's cursor comes only with a
portal's permission and PipeWire. Started apart, the two stayed apart until
the pointer crossed or met an edge - the sign after a copy away from it, a
crossing early or late (seen on the AIO, 2026-12-24). So the pointer is put
at the start, and the start is where GNOME puts it in a new desktop: nine
tenths of the way across and down the main display, out of the way of the
login screen's list of people (Mutter's `init_pointer_position`; the same
spot from GNOME 3.36 to 50, X11 and Wayland). The main display is the one
xrandr marks - under Wayland, Mutter marks XWayland's as its own - or, not
known, the first: always one display, as a spot worked out from a desktop
of displays of different sizes can be on none of them.

When: two seconds after the service starts, for the desktop to have seen
the new virtual device; and once in each new session (logind's id), as
soon as its desktop has started. logind lists a session before
that, and GNOME starts its pointer afresh as its desktop sets itself up:
the mouse moved in between would be counted here and lost there. Mutter
puts its pointer, then makes the desktop's Wayland socket, and only later
draws the desktop (50.1: `meta_context_setup`, then
`meta_context_start`). So the socket is the sign. Watched for every half
second between the displays' looks (a directory read), with logind asked
again when one appears, it puts the pointer in step before the person has
the desktop in front of them, and nothing visibly moves; a look every
three seconds (fifteen in Lite) would often come after they had moved it,
and it would jump back. After an update made while someone works, the
pointer jumps there once (the maintainer's choice, 2026-12-24). Not while
the cursor is on another computer, which puts it in place as it comes
back, or another computer drives this one; during a drag, at the next
look. With another computer connected, the first is the usual case: it
took the cursor back while this one restarted, and has it at the
two-second mark (seen on the AIO, 2026-12-24) - so the pointer is put in
place at the next handover instead, and not at the start later. An X11
session has no such sign: there it is put in step at the first look.

**The pointer follows the desktop's size, and is put in step on the
monitors seen.** The monitors are asked inside the person's session
(xrandr), and the service starts at boot, before anyone logs in: it took the
kernel's first monitor, and the capture and the virtual pointer kept that
size until the program restarted. On two monitors the pointer was then
worked out on one monitor's size after every boot - stopped in the middle
of the desktop, placed too far when driven, crossing in the wrong place
(found 2026-12-24; the maintainer's choice: fixed in 1.2.0). Now both take
each new size as it comes (`set_screen`), a login's as a monitor plugged
in. The virtual pointer's absolute axes are 0..65535 whatever the size, and
the desktop spreads them over the whole of it (Mutter 50.1 asks libinput
for the position on the stage's width, and libinput scales the value by
width / 65536): each pixel is sent as the smallest value that lands in it,
a fraction of a pixel in, for any desktop up to 65,536 pixels across. So
there is no new device, which would be a moment the desktop does not have
it, and a key held through the old one let go. At a login the monitors are
looked at first, then the pointer put in step on them. The kernel's guess
says how many monitors it lists (`Desktop.guessed`): one, and its size is
the desktop's; more, and the session's are asked every second for up to
ten seconds - never seen, the pointer is left as it is, and the log says
why. A guess does not replace monitors seen while the kernel lists as many
as were seen, so xrandr failing once, or the login screen, does not shrink
the desktop and tell the group twice. And a peer keeps its new size at
once, not when the hub answers: the pointer is worked out and crosses on
the same size, and a change made while the hub was away reaches it at the
next handshake, which tells the hub this computer's size from the
arrangement.

**On Linux, the monitors are asked when something says they may have
changed.** A look runs xrandr as the person, through runuser, which opens a
login session and writes two lines to the journal: every 3 seconds, about
2,400 lines an hour, and a program started each time (seen in the AIO's
journal, 2026-12-24). Now small files are read every half second instead,
as for the mouse settings (`MouseSettings`, dconf's file): what the kernel
says of each connector in `/sys/class/drm` - a monitor in it, in use - a
value the kernel keeps, not a probe of the monitor (reading it has not
probed since 2015); and the time of each logged-in person's
`~/.config/monitors.xml`, where GNOME's Settings keeps a new size, scale or
arrangement, which the kernel does not see. When one changes, the monitors
are asked at once, though never sooner after the last look than the mode's
pace (3 s, 15 s in Lite), so signs that keep coming cost no more than
before. Then at that pace for ten seconds, while the desktop sets the new
arrangement up - and so too after a desktop starts, which sets its
person's own arrangement up, and after a change a look found. Otherwise
twice a minute (once in Lite), for what no file shows: a command, another
desktop's settings. Windows has no such cost and keeps its 3 seconds. Not
taken: hearing Mutter's own monitors-changed signal needs a program always
running in the session, which Lite does without; starting xrandr outside a
login session (setpriv) would change what the person's keyring and limits
are for it - too wide a change for a release.

**A move to where the pointer was is sent as a change.** The kernel drops
an absolute value that an axis already has (its input core does, for every
device), so a move to the very values the virtual pointer last sent is no
movement. Right while nothing else has moved the pointer; wrong once the
computer's own mouse has. Seen on the AIO (2026-12-24): a live check of the
new axes saw no motion at its first spot, 0,0, as a new device's axes start
at 0, while 0 landed right on each axis later in the run. Reading the code
showed the same for the pointer coming onto the computer at the pixel it
was last put on, after its own mouse moved it away: left where the mouse had
put it, until the next move, or until an edge when that mouse took over
again (the maintainer's choice: fixed in 1.2.0). The places that must count
already sent a pixel off first (the start, the drop pad); now the injector
does it for every move: it keeps what it last sent, and a move to the same
values changes one axis by one value first, then goes where it was asked.
One value is a fraction of a pixel on any real desktop, so nothing visibly
moves. A move with one axis changed needs nothing: the desktop is given
both, the unchanged one as last sent. Not a pixel-off step in the node at
each crossing: every path that moves the pointer would need one (a
crossing, a grant, a lost link, coming home), and only the injector knows
what the kernel already has.

**The same position again is put only when something may have moved the
pointer.** That step has a price, noted in the AIO's check of it
(2026-12-24): a move to exactly the values last sent cost two frames where
the kernel used to drop it. And such moves come in a stream: while the
mouse driving another computer pushes against an edge of it with nothing
beyond, the driving computer sends the same position at every mouse report
- it cannot know whether anything moved the pointer over there - so the
desktop got two frames for each. The node can know: the capture reports
every frame of the computer's own mice. So a position of that stream, the
same as the one last put, is left out while none of those mice has moved
the pointer since; and it is put all the same once a second has gone by,
for what moves the pointer unseen (a touchscreen, another program, the
desktop itself). Only the stream is thinned, in the node, where both the
stream and the computer's own mice are seen: a handover, a lost link, the
drop pad put the pointer whatever came before, and the injector still
makes every move it is given count. Not in the driving computer: a full
send queue lets a position go, since the next one replaces it (P1), and a
repeat left unsent there would leave such a loss standing.

**In one sentence:** low-level hooks and SendInput on Windows; evdev with a
grab and uinput on Linux, because that is the one mechanism that works the
same on Wayland, X11 and the login screen, at the price of the `input` group.

---

### Games read movement, not positions

Until 1.3, the far pointer was always placed: a position went across and was
put (`SetCursorPos`, an absolute uinput device). A game that turns with the
mouse reads the mouse itself - Raw Input, or Pointer Lock in a browser - and
a placed pointer is no movement there, so it saw nothing. Sending movement
all the time would have made the far pointer drift from where the driving
computer thinks it is (each system accelerates movement its own way) and
broken the edges, so movement goes only while a game holds the pointer, and
the edges wait meanwhile. Only the computer the pointer is on can tell that
a game holds it: the cursor shut in a rectangle (`ClipCursor`), or hidden
under a window that covers its monitor. That computer says so, every second
while it lasts, and where the pointer is when it ends. Considered and not
taken: game mode always sending movement (the edges); an automatic game
mode with no switch (a hidden pointer over a full-screen video looks the
same); a list of known games (never complete). The counts sent are the
mouse's own: Linux reads them from evdev, and Windows from raw input, asked
for only while a game holds the pointer - the hooks see movement after
Windows' pointer speed, which would make a game's aim depend on how fast
the hand moved.

On Linux nothing can tell: under Wayland only the desktop knows that a
window has locked the pointer. A GNOME extension could have said so, on
GNOME only and after a log-out. The maintainer chose the switch alone
(2026-12-29: "only switchable mode"): in game mode a Linux screen holds
the pointer from when it comes until game mode goes off
(`Injector.GAME_BY_HAND`, `NodeCore._by_hand`). Let go, the driving
computer carries on from where the hold began, since nobody can read
where a game left the pointer there. The movement is played on a second
virtual device, relative only, made when game mode first comes on: one
device cannot mix absolute and relative axes, and the capture refuses it
like the first (P6).

## 13. A system service, and on Windows a desk agent

**Decision.** Nishro Link runs as a **system service** on both systems, so it
works before anyone logs in. On Windows that needs a second, small process.

```mermaid
flowchart TB
    subgraph S0["Session 0: services, no screen"]
        SVC["NishroLink service (SYSTEM)<br/>network, group, password, NodeCore"]
    end
    subgraph S1["The console session: what is on the screen"]
        AG["Desk agent (SYSTEM)<br/>hooks, SendInput, clipboard"]
        D1["Default desktop:<br/>your apps"]
        D2["Winlogon desktop:<br/>lock and sign-in screens, UAC"]
    end
    SVC <-- "loopback + token" --> AG
    AG --- D1
    AG -. "relaunched when the<br/>showing desktop changes" .- D2
```

**Why:** on Windows a service lives in session 0, which has no screen, and the
lock and sign-in screens are on a separate, protected desktop that ordinary
programs cannot touch. The service therefore starts a tiny **desk agent**, as
SYSTEM, in the console session, **on whichever desktop is showing**. When that
changes (you lock the screen, a UAC prompt appears), the agent reports it and
exits; the service starts a new one there. The network link never drops.

On **Linux** the service runs as root and reads and plays input at the device
level, which works at the login screen as it is. Only the clipboard needs the
user's session; it is reached by running `wl-copy`/`xclip` *as that user*,
with their session's environment.

**Each process loads only its own part.** The tray, the desk agent, the paste
helper and a moved window's process are the same program, started with
different options. The program used to load all of itself before it looked
at which - the network, the encryption, the control API - so each took about
20 MB. `start.py` looks for a helper's option first and loads that helper
alone: 10-13 MB each (2026-12-01, imports only, measured from source), and
14-17 MB for the three that were measured installed and running. The
rule that keeps it so: what only some processes use is imported where it is
used, not at the top of a module they share. `test_start.py` starts every
helper and fails if it loaded the rest.

**Full and Lite: one place says what is on.** Lite is for computers with
little memory. A mode asked about wherever it matters is, sooner or later,
wrong in one of those places, so only `features.py` knows the modes: each
one's switches, which are its own, and its limits. `Node.set_features` is
the only way a change takes effect, and everything else asks whether one
feature is on, or what its limit is. `features.py` also lists every helper
and every loop that keeps looking at something, with when it runs.
`test_features.py` finds both in the source and fails on one that is not
listed - so nothing new starts running in Lite without being decided.

Moved windows have a limit on pictures a second. The viewing computer says
its own in `ready`, and the sending one keeps to the lower of the two. An
older one does not know the word, but it waits for each picture to be
acknowledged, so the viewing computer also spaces its acknowledgements.

**In one sentence:** a system service so it works before login; on Windows it
drives a small agent that follows whichever desktop is showing, because the
lock screen lives on a desktop a service cannot reach directly.

---

## 14. The window is only a client

**Decision.** The window (Tk) talks to the service over **HTTP on 127.0.0.1**,
with a random **token** the service writes to a small file (`api.json`).

- Closing or crashing the window changes nothing: sharing goes on.
- The same API serves the window, a web page and the tests.
- Only processes that can read the token file can use it. On Linux that is
  root and the `input` group; on Windows it is every local account (a known
  limitation, documented in [security](security.md#who-is-trusted)).

### The tray, the dock and the command line: more clients

1.1 added the everyday controls outside the window. Each is one more client of
the same API, so none of them added anything to the engine.

| Choice | Why |
|---|---|
| **The tray is its own small process** (`--tray`), started at sign-in | The window comes and goes; the tray lives for the whole session. A thread of the window would die with it. |
| **Notifications come from the tray**, not the service | The service runs as SYSTEM or root, in nobody's session: it has no desktop to show a notification on. The tray runs in the person's session. |
| **What to show is decided as plain data** (`tray.state`, `menu`, `changes`) | One place decides the icon, the words and the menu for both systems, and it is tested anywhere. The Windows and Linux parts only draw it and report clicks. |
| **Windows: `Shell_NotifyIcon` through ctypes** | No new dependency and no bigger installer. A hidden top-level window owns the menu: a popup menu closes when its owner loses the foreground, and a message-only window cannot own one. |
| **Linux: an AppIndicator** (StatusNotifierItem) through the GTK bindings | What Ubuntu's top bar and KDE show. The libraries are distribution packages, so the `.deb` depends on them, and nothing comes from pip. |
| **Not a library such as pystray** | Another dependency to vet and package on both systems, to save about 400 lines of drawing code. On GNOME it would sit on the same AppIndicator library anyway. |
| **It polls `/api/status` every 2 s** and redraws only on change | A push channel would be new code in the engine for a loopback call that costs almost nothing. What changes every poll, the round trip, is left out of the menu. |
| **One tray per person**: a named mutex on Windows, a file lock on Linux | The window starts a tray each time it opens, so a hidden one comes back. A second copy finds the first and exits. |
| **Quit stops the service**, not only the window | Asked for after processes had to be closed by hand in Task Manager - where the service, restarted by Windows' recovery, came straight back. Quit means everything stops until it is opened again or the computer restarts. Pausing is what the Sharing switch is for. |
| **...without a password**: Windows lets interactive users start and stop this one service; a polkit rule does the same on Linux for the person at the desktop in the `input` group | Stopping takes sharing away from that computer and gives nobody anything, and a password prompt on every Quit and Open would be a reason not to use them. Both rights are that narrow: start and stop, this service. |
| **The tray and windows learn of a Quit from a note** in the person's own folder (a time), not a signal | Cross-platform, no process IDs that could be reused, and a tray started afterwards knows the note is older than itself. |
| **Opening starts a stopped service** | Before, opening with the service stopped ran a second engine in the window's own process, with the person's old settings. |
| **The dock's right-click menu and `--sharing` / `--find-pointer` / `--release-input`** | Each is a one-shot client: find the service, send one command, exit. They work where there is no tray, and they can be bound to a key. |
| **Reconnect**, in the window and the tray: on both computers, the link dropped and made again, and the paste helper started fresh | Asked for after copies from the AIO stuck until its service was restarted by hand (2027-01-01). A dropped link alone would not have helped: what stuck was in the paste helper, which outlives every link. One press, on either computer, does what restarting both did, and nothing else stops. It sits under **Status**, what it acts on: a third button beside Release input would have pushed Home's cards into one column on a smaller screen. |

**In one sentence:** the engine is a service and the window a replaceable
client over a token-protected local API, so the UI can never take the link
down with it. The tray, the dock and the command line are three more clients
of the same API.

---

## 15. The arrangement: rectangles compiled into doors

**Decision.** The arrangement is **rectangles on a plane**, one group of
rectangles per computer (its monitors), the way operating systems lay out
their own monitors. Whenever it changes, it is **compiled** into a list of
**doors**: every stretch of edge where one screen touches another.

```
   ┌──────────────┐┌──────────────┐
   │   laptop     ││   desktop    │      the shared edge is a door:
   │              ║║              │      leaving the laptop's right edge at
   │              ║║              │      height t arrives on the desktop's
   └──────────────┘└──────────────┘      left edge at the matching height
```

- The pointer moves in each computer's **own pixels** and changes computer
  **only through a door**. So the size a box is *drawn* at never changes how fast
  the pointer moves; resizing a box only changes where its borders meet.
- Positions along a door map with **integer arithmetic**
  (`c + ((2(t−a)+1)(d−c)) // (2(b−a))`): no floating-point drift, and every
  pixel on one side lands on a pixel on the other.
- **Copies** of a computer are just more rectangles whose doors lead back to
  it: that is all wrap-around is.
- A placement that is impossible (overlapping screens, a door leading to two
  places, an absurd size) is **refused as a whole**, and the editor says why
  in words.

**In one sentence:** screens are rectangles, the arrangement compiles to doors
where they touch, and the pointer moves in native pixels through doors with
integer maths, which is why resizing never changes speed and wrap-around is
just another door.

---

## 16. The clipboard: announce, then fetch

**Decision.** Copying announces *that* something was copied, and in what form
(a small message); the other computers then ask for it, and it comes in
chunks: text up to 1 MiB, an image up to 16 MB, as PNG.

- What a computer cannot use, it does not ask for: a 1.0 computer never asks
  for an image, and one announced too big is left alone.
- On Windows a clipboard *sequence number* makes "has it changed?" a function
  call, and the clipboard is read through user32 itself - first through
  PowerShell, which flashed a console window on every Ctrl+C and took a fifth
  of a second. Images go through GDI+, Windows' own: no new dependency.
- On Linux it works through `xclip` or `wl-copy`/`wl-paste`, in the logged-in
  user's session.
- **The chunks are paced.** They share the link with the pointer and the keys:
  sent at once they filled its queue - which, full, drops its oldest frame,
  possibly a key - and then the network's buffer, with the pointer behind
  them. Each chunk waits for the queue to be nearly empty, and they go no
  faster than about 3 MB/s.

**Files come only when something pastes them.** They are announced like the
rest, but the receiving clipboard holds a *promise*, and nothing travels
until a paste asks for it.

- On Windows the promise is an OLE data object offering *virtual files*
  (`FileGroupDescriptorW` and `FileContents`): Explorer asks for each file's
  contents in turn and shows its own progress. On Linux a small Tk program
  owns the selection and answers `x-special/gnome-copied-files` and
  `text/uri-list` only when asked.
- The promise is held by a **helper running as the person** signed in,
  started by the service: the clipboard's owner must live in the person's
  session, and a service cannot. The helper asks the service, over a
  loopback connection that proves itself with a token; the service fetches
  into a staging folder and tells the helper as each file lands, so a paste
  can start on the first file while the rest come. A second paste takes the
  staged copy. The staging folder goes once nothing holds the promise: the
  clipboard has moved on and no paste is still taking from it - on Linux,
  where Files does not say when it has finished, ten minutes after the
  last paste. A fetch nothing wants any more is stopped.
- The first design fetched as soon as the pointer arrived, into a folder.
  That moved every copy, pasted or not, and put files somewhere nobody had
  chosen. It was kept as the fallback when the helper could not start,
  until 1.3: such a copy now waits for the helper (below).
- **On Ubuntu the files used to come when the pointer arrived.** Files
  reads the clipboard at every change and every folder load, to dim cut
  files, and asks for the same list a paste asks for - so the look and a
  paste cannot be told apart, and the look fetched. Kept for 1.2, and said
  in the manual (the maintainer's choice, 2026-11-03). From 1.3 the list is
  of **stand-ins** (`standins.py`): an empty file of the right size, or an
  empty folder, for each top-level item, watched with fanotify permission
  events. Reading the list moves nothing; the first open of a stand-in by
  another program is the paste, held while the copy comes and each item is
  put into its stand-in. A file's bytes are written into the stand-in's own
  inode, not renamed over it: the open that waited is on that inode, and
  would read the empty one. FUSE, the other way to fetch at the open, was
  set aside: it needs a mount in the person's session and a library or a
  protocol of its own, and every read of a FUSE folder goes through a
  process that can hang. fanotify is in the kernel, and needs only the root
  the service has. A paste never waits for ever: an item that cannot come,
  or a fetch that has not moved for a minute, refuses the open - Files says
  so - and the service stopping lets every held open go. Without fanotify
  (a kernel built without permission events), or from an older 1.x, files
  come at the first look, as before.
- **A folder's stand-in gets its tree.** Held whole, a folder pasted in
  Files showed no progress until all of it had come, then jumped to the
  end. Now, once the copy's list has come - a moment after Files' first
  open, which starts the paste - its stand-in gets its tree: each folder in
  it made, each file a stand-in of its own, of its size and watched; then
  the folder's open goes on. Files sees what is in it and copies it file by
  file, each file's open held only until that file has come - and asked for
  first, so the one Files waits on is the one coming. Its bar moves file by
  file. Each stand-in is kept open, as a top-level one is, so its content
  goes into the very file made; a tree of more than 4096 files is held
  whole, as before, rather than run the service out of open files (its
  limit is raised for them where it may be).
- **Not each read held, though the kernel can.** Linux 6.14 brought
  pre-content events (`FAN_PRE_ACCESS`): each read of a watched file held
  until its part is in. With them a stand-in's open could go at once, and
  Files' bar move within a big file. A probe on the AIO (kernel 7.0, ext4;
  the bytes put in 1 MB at a time, 2026-12-29) showed why not. GIO's copy,
  which Files uses, reads a whole file in one call (`copy_file_range`: one
  event for all 16 MB), so its bar would move no sooner. A memory map was
  held whole too, and reads of 128 KiB came each as its part did. But
  `cp`, let open the file while it was still all holes, copied the holes
  without reading at all - no event - and made a file of zeros. So a
  stand-in's open stays held until its file has come, and nothing can copy
  it early; the maintainer chose to leave it so.
- **So a window says how far it has come, with Cancel.** Checked by hand
  with a single file, Files showed no progress at all; a folder showed its
  count, behind Files' round progress button. A sign by the pointer said
  it first, "Pasting from laptop… 45%" every half second (2026-12-29); the
  maintainer, having seen it, asked for "a proper window with proper view
  there, and can be cancelled there by choosing close button or close it"
  and the sign taken out - "it's very bad" (2026-12-30). The service tells
  the paste helper how far a paste of stand-ins has come - at its start,
  once the list is in, and every quarter second between (`progress`) -
  and the helper, in the person's session, shows a window in Nishro Link's
  own look once the paste has gone on a second (progress_tk): what is
  coming, from whom, a bar, how much of how much, the time left from the
  last few seconds' speed. Never 100%: then the window is gone. Not on
  Windows, where Explorer's own window shows a paste.
- **Cancel stops it where it is, and the copy can be pasted again.**
  Cancel, the window's close button or Esc says `cancel` to the service:
  the fetch stops at its next piece, which tells the computer sending with
  the stop the protocol always had (`ferr`) - nothing new between
  computers, so every 1.x is stopped the same way - and removes what was
  half-written. What finished stays (the maintainer's choice). Files, held
  on a stand-in, is let go of refused, and says it could not copy the
  file: a stand-in let through would be a file of nothing. Then the copy
  is promised again as a new one - new stand-ins, a new number for the
  helper; the old ones are refused for good - so a paste after Cancel
  brings it again, as one after Explorer's own Cancel does. Not if
  something newer has been copied meanwhile: that is what the clipboard
  holds. No sign for a Cancel: it was the person's own doing. Seen by
  hand (2026-12-30): Files says "Error while copying ... Error opening
  file <the stand-in>: Operation not permitted". Every error a newer
  kernel lets a refusal carry (`FAN_DENY_ERRNO`: EIO, EBUSY, EAGAIN and
  the like) reads as an error too, none as cancelled; kept so, the
  maintainer's choice.
- **Explorer's Cancel, seen from the data object.** Nothing tells a data
  object that a paste was cancelled: Explorer stops reading, and lets go.
  Before, the fetch went on to the end in the background. Now the Windows
  helper takes a file handed over as it came, let go of before its end,
  with nothing more of the paste asked for and nothing of it still read
  for two seconds - Explorer asks for the next file at once - as a Cancel,
  and says `cancel`; the service does what it does for the window's
  Cancel. A file let go of while the copy is over or has failed stops
  nothing. A file that had come whole is handed over on its staging copy
  as Windows' own stream (SHCreateStreamOnFileEx), which says nothing when
  let go of; a Cancel while Explorer reads one is not seen, and the fetch
  ends in the background, as before - kept so rather than put every file
  through Python's reads.
- **Text and images come only at a paste too** (2026-12-29: "Ubuntu or
  Windows or anyone shouldn't start copying unless user [does] it ... if I
  copy a text and go to another PC and on the file explorer click the right
  click it should not show the paste option"). They used to be asked for
  the moment they were announced: every copy crossed, pasted or not, and the
  other clipboard held real text - fine, but not what was asked. Now the
  same helper holds a promise of that one kind (Windows: CF_UNICODETEXT, or
  "PNG" and CF_DIB, from the same data object as files), and a read of it
  is the paste. The wire is as it was - only the
  `clipget` waits - so an older computer is asked as before.
- What comes goes **to the paste, never onto the clipboard**, which still
  holds the promise: written there, it would be a new copy here, announced
  back - and a late answer for an older promise would put old text over a
  newer copy. The paste gets it once; the helper keeps it for the next.
- The computer that copied gives only its newest copy, so a paste still
  waiting for the one before is failed at once when a newer copy from there
  arrives, and any paste is given up on after 15 s plus a second a MB: a
  paste never hangs on a computer that went away. That one has to be
  connected at the paste - the price of nothing crossing before it.
- **Kept out of Windows' clipboard history.** The history reads every copy
  as it is made; a promise read by it would be brought at the copy. Each
  promise says so in Windows' own formats (`CanIncludeInClipboardHistory`
  0, `CanUploadToCloudClipboard` 0, `ExcludeClipboardContentFromMonitorProcessing`).
  So a copy from another computer is not in Win+V.
- Where the helper does not hold the kind, it is fetched at once, as
  before - a paste must still work. What each system's helper holds is
  known before it starts (`paste.HELPER_KINDS`), and it says so again when
  it does (`kinds`).
- **A helper not up is waited for, not worked around** (2026-12-29: to
  "shouldn't start copying unless user [does] it", and for a helper that
  cannot start, "wait"). Until then a copy from over there with no helper
  up was fetched at once: files into Nishro Link Files, text onto the
  clipboard - every copy, pasted or not, whenever the helper was starting,
  nobody was signed in, or it failed. And the offer waited for a start, on
  the clipboard's thread, up to 15 s: with a helper that could not start,
  every copy from over there held that thread, and every other copy and
  paste with it. Now the offer says "later", the copy waits and is offered
  each tick, and the helper starts in the background, one start at a time,
  each failed one waiting twice as long as the last before the next. The
  price: with a helper that never starts, nothing copied over there can be
  pasted here until it does. The log says so, once a copy.
- **Not on Linux.** Promising text there was built, and worked in a test.
  Then mutter's own source showed that GNOME's clipboard manager reads
  every copy the moment it is made: `owner_changed_cb` transfers text/plain
  and image/* (up to 4 MB and 200 MB) at each change of the clipboard's
  owner, so that the copy outlives its program. No program is left out
  unless it offers neither, and then nothing could paste it. KDE's Klipper
  does the same by default. A promise of text would be brought at the copy
  all the same, and would only cost a helper kept running for it. So the
  Linux helper offers files only (`paste_tk.KINDS`). Its text code is kept
  for a desktop that reads no copy.
- **A promise is known by who copied it and its number**, and an answer by
  who sent it. Every computer numbers its own copies from 1, so in a group
  of three the AIO's first copy and desktop-1's share a number. Found by
  reading the change before it went anywhere: keyed by the number alone,
  the second copy took the first one's promise, and a paste could have got
  the wrong computer's text.
- **No notification for what a paste brought.** The paste shows it coming,
  and the sign by the pointer says how it went. Only files that could not
  come are still said, as nothing else tells it.
- **Reading copied files as the person.** Windows hides the list of copied
  files (`CF_HDROP`) from a process running as SYSTEM, even one in the
  person's session; text and images it does not hide. So the service asks a
  short-lived program started as the person for the list, and reads the
  files while impersonating the person, on one thread only - it reads
  nothing the person could not. Linux does the same with the thread's file
  identity (`setfsuid`/`setfsgid`, called directly: glibc's wrappers change
  every thread).
- **A paste gets the files as they are then.** Ctrl+C only lists them, and
  the paste may come hours later. The list made at the copy used to be sent
  and the files read at the paste, so one file deleted in between stopped a
  1 GB folder whole, and the other computer was told only that the
  connection dropped (2026-11-02). Now the copy is listed again when the
  paste starts, as Explorer and Files do; a file gone, held open by another
  program, or shorter than listed by its turn is left out and named, and the
  rest arrive; one that grew comes as long as it was listed. Whatever stops
  a copy is said to the other side, which stops too, at once - and a
  receiver that stops reads on until the sender hangs up before it closes,
  so a TCP reset cannot take the reason with it.
- **Dragging across.** A drag in Explorer is a loop inside Explorer that
  follows the real pointer - which Nishro Link parks at the centre of the
  main screen while the pointer is on another computer. So while the left
  button is held and the pointer is away, an invisible window, the *drop
  pad*, waits under the parked pointer. A drag that crosses rests on it; on
  release the release is played at home too, the drop lands on the pad, and
  the files go to the other computer's **Nishro Link Files**. The pad is
  shown at no other time, so it never catches a drag that stays on the
  screen. When the other computer's mouse is the one dragging here, nothing
  parks the pointer: the pad goes where it was left, and the release - let
  go of over there - is sent back here, because a button goes up where it
  went down.
- **Dragging across from Ubuntu.** There a drag belongs to the Wayland
  compositor, which also keeps the state of each mouse button per device:
  once Nishro Link has taken the mouse (the pointer went over), the
  compositor never sees that button come up, and a release from Nishro
  Link's own virtual mouse does not end a press made on the real one. So
  the pad - an X11 window through XWayland, the kind a program may place,
  laid over the whole screen less one pixel (all of it, and GNOME takes it
  for a full-screen window and hides its top bar) - is put up first; once
  it says it is up, the mouse alone is given back to the desktop and its
  pointer held on the pad, so the real release drops the files on it. Not
  before: a release seen with nothing to take it would drop the files
  wherever the pointer happened to be. Held, not left to wander: the
  desktop's own corners and dock are above any window. And so a drag from
  Ubuntu waits at the edge until its pad is up (a tenth of a second, about;
  two at most): let go of over there while the mouse was still taken, the
  release was lost and the drag stayed stuck here until the next click.
  The pad is one window for the helper's life, hidden and shown again,
  never a new one: a drag that went over, came home and went over again
  was never handed to a second window.
- **A drag ends with its button.** One drag is one press of the left
  button made where it can drag something: on this desktop by its own
  mouse (a press sent to another computer begins nothing here), or here
  for the computer driving this one. Everything about it follows that
  button, not the pad's word: the picture over there goes the moment the
  button comes up, the pad a moment later, for the drop that release
  makes, and the drop goes to the computer the pointer was on at the
  release - decided then, once. The picture once waited for the pad to say
  the drag was over; a pad gone first never said it, and the picture
  stayed after the button was let go. The computer showing the picture
  takes it down itself when the mouse driving it lets go, or the pointer
  leaves. Each showing of the pad is numbered, so an older one's late word
  is never taken for this one's. A release this desktop must be played -
  the driving computer's, or on Windows its own mouse's, which went over
  there - is played only onto the pad, waiting for it to be up; with no pad
  to be had, the drag is stopped with Esc first. Taken away by a handover
  or a lost link, nobody let go of anything: it lands nowhere. Esc on
  either keyboard stops a drag over there, as Esc stops any drag.
- **The drag's picture over there.** The computer the pointer is on shows
  the files following its pointer, as its own drags look (Explorer's icons,
  count and "+ Copy to" tip; on GNOME the icon theme's), while the drag
  itself stays at home. A real drag started over there would look the same
  but drop into whatever is under the pointer - a bigger feature, and one
  other software of this kind has never made reliable - while letting go
  anywhere means the folder, so a picture is the honest thing. Windows lets
  the picture ask where the pointer is; under Wayland nothing may, so the
  node tells it (at most 60 times a second, never from the input path), and
  it is a popup of the X11 kind, the one a program may place itself.

**Switched off, a drag is kept, not ignored.** Dragging can be off
(`features.py`; it is in Lite). Doing nothing at the edge would bring the
stuck drag back: the button is let go of on the other computer, and the
desktop the drag began on still waits for it. So with dragging off, the
pointer stays on that computer while the left button pressed there is held.
It is any use of the button, since a drag of files cannot be told from a
selection until a pad has caught it.

- With that computer's own mouse, its node keeps the pointer
  (`crossing_held`, with no time limit).
- With another's, the computer **driving** keeps it (`NodeCore._advance`),
  since only it knows where its mouse is going. Each computer says
  `dragging: false` in its hello or in a `can` message, and the hub passes it
  on in its list of devices, for members that only talk through it. The
  alternative was to let it go and play Esc and the release afterwards,
  which is right for files - but Esc after a selection or a scroll bar can
  close a dialog, or leave a full screen. It is kept for drivers too old to
  know, which is what they always got.
- The switch is taken up only **between** drags: one that began with a pad
  has to end on it.

Nothing starts the pad's helper either: `pad()` starts a missing one, too
late for the drag that asked. It is started by a copy that can be pasted
here, and let go of 10 seconds after nothing needs it - longer than a drop
may still take to come - by a timer set when something stops needing it, not
by looking again and again.

On Windows the helper holds text and images from over there as promises
too, so there something needs it whenever another computer is linked: it is
kept up then, in Full and in Lite ("Keep it while connected", the
maintainer, 2026-12-29). Let go of between copies, as it was in Lite, each
copy from over there waited for one to start, and a paste in that moment
found the copy not there yet. Where it holds only files (Linux), a link
coming or going changes nothing: it still comes for a copy. The node asks
again whenever a link comes or goes, under the links' lock, so two at once
never tell it in the wrong order (`Node._keep_helper`).

**The file a paste waits on comes first.** Explorer and Files copy a paste
one file at a time, in an order of their own - Files as its folder lists
them, which on ext4 is not the order they were made in. Sent in the list's
order, the file waited on could come last: the paste's progress stood still,
then jumped. Asked for by the maintainer (2026-12-29): the receiving
computer's own file manager shows the paste's progress, smoothly. So the
receiving side says which file it waits on (`fwant`), and the sender sends
that one next, then the rest on from it - a file begun is put aside and
goes on later from where it was. The receiver keeps only the file being
written open, however many wait; the sender reopens one put aside at its
place.

- An older sender takes anything said during a copy for a stop - so it is
  never asked: a sender that can be says so in its list (`"first": true`),
  which an older receiver ignores.
- An ask that arrives after the last piece (the paste asked as it came) is
  passed over, not taken for the receiver's reply.

**On Windows, Explorer reads each file as it comes.** It used to get a file
only once the file was whole, so its bar stood still through a big one, then
jumped. Now, for a file still coming, it gets a stream of our own
(`paste_win.Stream`) on the file the service is writing: the service tells
the helper how far each file has come (`growing`: when it begins, then every
256 KB or quarter of a second), and a read waits until what it asks for is
there - in full, because Explorer takes a short read for the end.

- The file is opened so that the service can go on writing it, and rename
  it once it is whole; the stream reads on through the rename.
- The last byte is given only once the file has landed - checked whole, as
  every file is (`files.Receive.end`). One that will not come, or arrives
  damaged, fails its read, and Explorer says so; it never ends the file
  early, so a half-sent file still never looks like a whole one.
- What the service counts is on disk: each piece is flushed as it is
  written. Without it, a short last piece waited in a buffer while the
  helper was told it was there.
- A stream holds its paste while it is read: the program pasting lets the
  promise go once it has its streams, and the promise going stops the fetch.

**In one sentence:** announce on copy, fetch in paced chunks, text or PNG, so
a large copy never holds up the pointer; files only when pasted, through a
helper that runs as the person.

### The sign by the pointer: only for what happened

Asked for: "on copy/cut/paste, mouse arrow's tail should have a signal or
something optimal animation as a sign of successfull copy/cut/paste". The
word that decided the design is *successful*: a sign for a copy that did
not happen is worse than none, because it teaches the person to stop
looking.

- **A shortcut is a question, the clipboard the answer.** Ctrl+C in a
  terminal stops a program; Shift+Delete in a file manager deletes. So a
  copy or cut shortcut that reached this computer's programs only starts a
  wait of 1.5 seconds, and the sign comes when a change made here is seen
  in it. Windows' change counter makes the looking a function call, so it
  is looked at every 50 ms meanwhile; on Linux a look runs a program, so it
  is made three times at most, at 0.05, 0.25 and 0.9 seconds. A look there
  is two runs of xclip, 8 to 18 ms each (measured on the AIO): looked at
  first after 0.25 s, a file copied with the pointer then taken straight
  to the laptop was seen only once the pointer had gone, and had no sign
  (checked on both computers, 2026-12-29). A change seen up to 0.2 s
  *before* the key counts: through the desk agent the program can copy
  before the key reaches the service.
- **A paste cannot be seen at all** for text and images - the program reads
  the clipboard and tells nobody. So the paste sign is about the part that
  is Nishro Link's: what this clipboard holds came from that computer, and
  nothing has been copied here since (looked at once more at the paste, for
  a copy from a menu). Files from over there are the exception: their
  promise (paste.py) is asked for by the paste itself, so they are signed
  when they have all arrived, or *Not pasted*.
- **Keys from both keyboards count**, as the programs see them: Ctrl held
  on one and C pressed on the other is a Ctrl+C here. A press counts where
  it went (local_key), and a release always, so a modifier is never thought
  held after it was let go of elsewhere.
- **Where it is drawn:** on the screen the pointer is on - shown later than
  the pointer left, it would be shown to nobody, so it is not, and the log
  says so and where the pointer went: a sign missed after a quick move
  looks, at the screen, like one that is broken. On Windows
  the desk agent draws it, which is there anyway (sign_win.py: a layered
  window, its round corners worked out once per sign). On Linux only the
  compositor may draw over everything, so it is a popup of the paste
  helper's GTK process, as the drag picture is - which therefore has to
  stay up while signs are on. Hence the one switch whose Lite default
  depends on the system: on in Lite on Windows, off on Linux.
- **It stays where it appeared** and fades: a sign that chased the pointer
  would be one more thing moving where the person looks, and on Linux it
  would cost a message for every movement.
- **The keyboard sign is the same sign** (2026-12-29, the maintainer's
  choice: "by the pointer, always"). *Keyboard → aio*, shown where the
  pointer arrives each time it comes to another computer's screen - over
  an edge, by that computer's own mouse, or brought home when a link
  drops. October's first version drew a bar of its own at the top of the
  screen (a Tk window, through XWayland on Linux, drawn by the tray); one
  sign for everything looks the same everywhere and is placed by code
  already checked on both systems. Decided by the computer the pointer
  comes to, which follows the shared pointer anyway: no message, and an
  older computer shows nothing. One comparison on the input's way
  (Node._apply), and the drawing on a thread of its own. Its own switch:
  a sign at every crossing is more than Copied, and someone may want one
  and not the other. **Off until switched on** (2026-12-30, the
  maintainer, after using it: "no needed, you can keep it but can be
  enabled/disabled, by default disabled") - a sign at every crossing is
  noticed at first and in the way after; whoever wants it switches it on.

---

## 17. Finding the pointer: what counts as a shake

Movement is gathered into 25 ms slices and judged over the last 800 ms. It
counts as a shake when **all** of these hold:

- it went **a long way**, at least 800 pixels in total;
- it **doubled back sharply** at least 4 times, the direction swinging round by
  more than 120° from one slice to the next;
- it went at least **3 times further than the size of the patch** it stayed in.

**Why not just speed?** A fast straight drag is fast; a fast circle turns
constantly. Neither is a shake. Sharp reversals separate a shake from a circle,
and "went far but got nowhere" separates it from a zig-zag across the screen.
Then nothing for 1.5 s, so one shake is one spotlight.

The spotlight shows on **whichever computer the pointer is on**: the computer
that saw the shake asks that one to show it. Windows draws a layered window;
GNOME's own *Locate Pointer* ripple is used on Linux. There a ripple keeps
GNOME's setting on for 1.6 s after it, if the person has it off - longer than
the 1.5 s a shake waits for the next - and a second shake in that time was
dropped, logged as "not GNOME" (seen on the AIO, 2026-12-24). It is now a Ctrl
again, with the setting kept on until its ripple is done as well; and when
nothing can be shown, the log gives the reason as it is.

**In one sentence:** a shake is long travel, repeated sharp reversals and
little net displacement, which is testable and not fooled by fast drags or
circles.

---

## 18. Latency: where it really came from

The pointer sometimes felt laggy on Wi-Fi. **Measured before optimising:** the
program's own handling of an event took about **0.3 ms**. The delay was the
**Wi-Fi radio of the computer being controlled going to sleep** between packets
(power saving), then taking tens of milliseconds to wake.

**Fixes, in order of effect:**

1. **Keep the radio awake:** while the pointer is across, each computer - the
   one driven and the one driving - sends a tiny message every **40 ms**, so
   its radio never dozes off. (At first only the driven one did. Reported
   later: the driving computer's radio dozed while its mouse rested, and the
   pointer was slow to start moving again.)
2. **Batch and collapse** in the sender ([§7](#7-the-wire-protocol-json-lines-over-tcp)).
3. A **shorter thread switch interval** in Python, so the reader thread runs
   promptly.

**In one sentence:** measurement showed the lag was Wi-Fi power saving, not
the code, so the fix was a 40 ms keep-awake while the pointer is across, plus batching,
not micro-optimising.

---

## 19. Why Python, and why Tk

| Choice | Why | Cost |
|---|---|---|
| **Python** | One readable codebase on both systems; standard library covers sockets, JSON, hashing, HTTP and the UI; fast to change and to test. | Performance: fine at these rates (a mouse reports up to 1,000 times a second; handling takes about 0.3 ms). Packaging: solved with PyInstaller on Windows and the system Python on Linux. |
| **Tkinter** | In the standard library on both systems, tiny, starts quickly on a low-power machine; the Sun Valley theme gives Windows 11-style controls. | Less capable than Qt; custom widgets (switches, menus drawn on a canvas) were written where needed. |
| **Minimum Python 3.8** | Covers Ubuntu 20.04 and Debian 11 with their own Python; CI tests on those systems' real libraries. | No newer syntax (no `match`, no `dict \| dict`). |

**Why not Rust, Go or C#?** They would all do the core well. The deciding
factors were one codebase for two systems with no extra runtime on Linux,
direct access to OS APIs through `ctypes` on Windows and evdev on Linux, and
speed of iteration. The measured hot path leaves no reason to change.

**In one sentence:** Python and Tk because both come with every target system,
the hot path is measured at a fraction of a millisecond, and one small readable
codebase beats marginal speed.

---

## 20. Packaging and releases

| | How | Why |
|---|---|---|
| **Windows** | PyInstaller, as a **folder** (not one exe), inside an **Inno Setup** wizard | No Python needed on the target. The wizard installs the service, the firewall rule and the Start Menu entry, and uninstalls cleanly. It was one self-extracting exe until Windows Defender's machine-learning check took the setup for a trojan: an installer carrying a program that unpacks a thousand files into %TEMP% at every start looks like a dropper. A folder starts faster too. |
| **Linux** | A **`.deb` built by a pure-Python script** | Builds anywhere (even on Windows), reproducibly, and checks itself: file modes, line endings, control fields. Dependencies come from the system via `apt`. |
| **No Flatpak or Snap** | | Their sandboxes exist to prevent exactly what this program must do: read all input, create a virtual device, run from boot. Packaged there, it would need so many holes that the sandbox would only look like protection. |
| **Releases** | Built by **GitHub Actions from a tag**, with `SHA256SUMS` | Nothing published is built on anyone's own computer, and every file can be verified. |

**The icon** is drawn by a script (`make-icons.py`) for each size rather than
shrunk from one picture. Up to 32 pixels every shape sits on whole pixels, so
the seam between the two screens stays a line of its own. The first icon had a
pointer arrow in it; in a dock or a tray it looked like the real pointer, which
is confusing in a program that moves the real pointer about.

**In one sentence:** a program folder in a real installer, a self-checking `.deb`,
no sandboxed formats because they cannot honestly host an input tool, and
releases built only by CI from tags.

---

## 21. Testing

About **1,340 tests**, run on every change by CI on Windows (Python 3.8, 3.11,
3.12), Linux (3.10, 3.12, 3.14), and inside real **Ubuntu 20.04** and
**Debian 11** with their own Python and libraries; plus the `.deb` installed on
five systems.

- **The pure core is tested directly:** events in, actions out. No devices, no
  sockets.
- **Live tests** run real nodes over loopback sockets, with the mouse, keyboard
  and screen faked: handshakes, handovers, groups of three, encryption on the
  wire (a tap in the middle checks that no key press is readable).
- **Fuzzing** of the arrangement engine against an older engine, plus junk input.
- **Filmed checks** during development: popups recorded frame by frame and
  measured, to find flicker (the Details window went from 60% of its area
  redrawn to none); the behaviour behind each fix is then pinned by a test.
- **The tests never touch the real network or real input.** They send it
  nothing, and listen on loopback alone (`conftest.py`): the program's hub
  and discovery listen on every network, and the tests' did too, until the
  AIO noticed its home network had a test hub on it while its tests ran.

Running on old systems and several Python versions paid for itself at once:
it found a Python 3.9-only line that broke reconnection on 3.8, and three
Linux-only bugs in the first Linux run ([§23](#23-bugs-that-taught-something)).

**In one sentence:** a pure core tested directly, real nodes over loopback,
fuzzing, filmed UI checks, and a CI matrix across systems and Python versions
that has already caught real bugs.

---

## 22. Versions and compatibility

**Rule:** **every 1.x works with every other 1.x.** A 1.x release may *add*
messages or fields (older versions ignore what they don't know), but never
change the meaning of existing ones. Anything else is 2.0.

The **protocol version** (8 in 1.x) is separate from the app version and
checked on the first message: a mismatch is refused with a clear message. The
0.x betas changed the protocol freely; 1.0 is where that stopped.

**In one sentence:** semantic versioning with a protocol that only grows within
a major version, so computers can be updated one at a time.

---

## 23. Bugs that taught something

Real bugs, each now covered by a test. Good material for "tell me about a hard
bug".

| Bug | Cause | Lesson |
|---|---|---|
| **Two computers took control from each other forever** | When one computer moved the pointer on the other's screen, nothing told the capture there. The next one-pixel twitch was measured from the old position, hundreds of pixels away, looked like a deliberate move, and claimed control. Two computers did it to each other endlessly. | Every position you set yourself must be fed back to whatever measures movement. |
| **Control jumped back to a computer nobody touched** | A claim sent just before a handover was granted just after it. | Claims and grants need a notion of time: the epoch. |
| **An idle holder looked like a dead link** | The watchdog was fed only by input, and keep-alives ran slower than its timeout. | A liveness signal must be faster than the timeout it feeds: 0.4 s against 1.5 s. |
| **On Linux, the sign by the pointer showed far from it** | Wayland tells no program where the pointer is, so the capture kept a position of its own by adding up the mouse's counts. The desktop moves the pointer by libinput's acceleration instead - twice the counts on a quick move at GNOME's default, a third of them on a slow crawl - so the two drifted apart with every move that did not end against a screen edge. Nothing showed it until a sign was drawn at that position. | A position worked out instead of read must be worked out the way the real one is: the same events (whole frames, with their times), the same arithmetic, the same settings - and checked against the real thing, here libinput's own numbers on the real machine. |
| **Typing on the Linux computer did nothing across** | Input devices were opened once, at start; the keyboard had re-appeared after. | Hardware comes and goes: rescan. |
| **On Python 3.8, a renamed device could never reconnect** | One line merged dicts with `\|`, a 3.9 feature; static checkers cannot see it. | Test on the oldest version you claim, with its real libraries. |
| **Two copies could both answer on the discovery port** | `SO_REUSEADDR` means "reuse after close" for TCP on Linux, but "share this port" for UDP. | The same socket option means different things per protocol and per OS. |
| **A restart said "another copy is running" when none was** | On Linux, closing a socket another thread is blocked in `accept()` on neither wakes it nor frees the port. | `shutdown()` before `close()`. |
| **Reconnecting timed out again and again on a slow machine** | 2 s for a handshake in which the hub first derives a deliberately slow key. | Deliberately slow crypto needs timeouts sized for the slowest hardware. |
| **The Details window flickered** | Its "has anything changed?" check included the round-trip time, which changes every poll. | Separate values that update in place from structure that needs a rebuild. |
| **Add a device blinked while it connected** | It looked at the attempt every 150 ms and built its list of steps anew each time - on Windows every Tk widget is a window of its own, torn down and made again. | The Details lesson, missed in a second window: make a list once, then change only what changed. |
| **A password box blinked under the pointer** | Its grey example text is a label of its own, laid over the box. Moving onto it, Tk tells the box the pointer has left, for a child of it: bindings never see that, but ttk does, and drew the box as if no one pointed at it. | A widget laid over a ttk control must keep the control's hover state itself. |
| **A flat button took a quarter of a second to draw** | The theme draws a button from a 20 px picture (a flat one from a 10 px one), and ttk repeats its edges and middle to fill the control, a piece at a time, at every redraw - each piece through Tk 8.6's alpha blending: 72 pieces for a 200 px button, about 1,400 for a flat one. Found by timing each widget's redraw; Python's profiler saw nothing, as all of it was inside Tk. | A theme runs at every redraw: measure what drawing costs, not only what the program does. Here the pictures are repeated once, at load (`sv_tiled` in `link/theme/sv.tcl`). |
| **A device coming online built every card again** | The cards' "has anything changed?" check included whether each device was online, which changes whenever one comes or goes - so every card was built again: a dozen widgets a card, each a window of its own on Windows, 0.14-0.32 s of the window's time on the laptop. Where a device's displays sit was in no check, so its picture went on showing them where they had been. | The Details window's lesson, a second time. What changes while a thing stands is set in place, by the same code that gives a new one its look - so the two cannot drift apart. |
| **An open window used a fifth of a core doing nothing** | Every 0.7 s it set each label, status light and figure again, and Tk redraws a widget at every configure, even to what it already shows: 9-24% of one core on the Windows laptop, under 1% once only what changed was set. Nothing on screen showed it. | The blinking lessons from the other side: setting a widget to what it shows is not free either. A test counts what a second look at the same status asks of Tk - nothing. |
| **A device coming online moved the Home page's cards** | The Status card was as wide as its words. When its widest value changed - a device coming online, the pointer going to another computer, an error and back - it grew or shrank, moved the Control card beside it, and Tk laid out and painted every widget in both, each a window of its own on Windows: 40 ms on the laptop for one value, where the same value changed in place costs 0.2. Counting what the window asked of Tk had pointed at the arrangement's two canvases, drawn afresh: 2 ms. The first fix set the cards side by side from a fixed window width, as before, and on Linux's fonts (DejaVu Sans, a quarter wider than Segoe UI) Status got 329 of the 446 pixels it then needed. The second took their widths from their row, which loses the scroll bar's width when the page grows past the window: values long enough to bring the bar narrowed Status, held to half the row, by 6 pixels. | Time Tk's update after each change on its own, not the calls that ask for it. Cards take their widths from the window, never from what they say, and their words fit what they are given: Status's values wrap in a column, Control's lines are cut short. A layout rule in pixels is checked against every system's fonts: side by side only when both fit. A width from the window is the page's with its scroll bar, shown or not. |
| **Linux: the virtual pointer was a joystick** | The kernel's joystick driver takes any device with an X axis for a joystick unless it is exactly a plain absolute mouse. Ours, with its keys and side buttons, was given `/dev/input/js0`: to a program reading joysticks there, a second controller with its stick wherever the pointer was. | One device that declares `BTN_TOUCH`, which joydev leaves alone and udev reads only after the mouse buttons. X.Org's old evdev driver, which reads the device itself and would take it for a touchpad, is told `"Mode" "Absolute"` by the package. Every reader of a declared code is checked, not only the one it was meant for. |
| **The window would not open from the Linux app menu** | The launcher ran `python3 -m link...`, which imports from the current directory first. The app menu starts programs in the home folder, where an old unpacked `~/link` ran instead. | Start an installed program by its path, never by a module name. CI now launches from a folder holding a stale copy. |
| **Linux: it crashed at once when started from VS Code's terminal** | VS Code installed as a snap leaks its library and module paths into its terminal, and GTK loaded the snap's copies: `symbol lookup error`. | A launcher inherits whatever environment it is started from. Clear what is not yours. |
| **The Linux tray menu closed under the person reading it** | Its labels held the round trip, which changes every poll, and a changed menu is rebuilt. | Again: keep what changes every second out of anything that rebuilds on change. |
| **Images copied on the Windows computer never left it** | Two things, both invisible in tests that read and write in one process: Windows lists the "PNG" clipboard form to the service's helper (SYSTEM) but calls it unavailable, and a bitmap handle another program made could not be converted (GDI+ status 7) - so the helper read "nothing". Images from the other computer still arrived, which hid it. | Test across the real process boundary, as the real user and the real service. Here: read CF_DIB, plain memory, like text. Found by logging what the helper saw, not by guessing. |
| **A console window flashed on every Ctrl+C** | The clipboard was read by running PowerShell from the service's desk agent, which has no console - so Windows made one for each run. | Read the clipboard through the OS's own functions; a helper program is never free. |
| **The process crashed reading the clipboard** (heap corruption) | Opening the Windows clipboard keeps other programs out, not other threads of the same one: one thread emptied it while another was still reading. | One lock around every clipboard operation in the process. |
| **A moved window could have come home by itself** | The window channel's comment said one thread sends, and nothing held anyone to it. In a moved window's own process several did - a line for the log goes from whichever thread logs - while a big picture was being written in pieces, so the far end could have read garbage as a length. Found from a test that failed in 2 of about 140 CI jobs, in a way that comment said could not happen. | A rule written in a comment is enforced by nothing: hold it in the code (one lock from a frame's number to its last byte), and test it with the race forced open. |
| **Files copied on the other computer could be lost to a busy clipboard** | Windows lets one program at a time open the clipboard and refuses everyone else meanwhile. Reading and writing text and images were tried again for a moment; putting the promise of files on it was not, and at that one refusal the copy was dropped: a paste gave what was there before, and nothing said so. Found from a test that failed once in about fifty CI jobs. | Where one call can be refused for a moment, every call like it needs the same care. And a call tried again must ask what changed meanwhile: something copied while the promise waited is newer, and wins. |
| **Sharing was off, yet a device stayed connected** | The hub's accept loop checked the switch only between accepts, each waiting up to half a second; the device, dropped by the switch, dialled straight back into that window. | A check made before a blocking call is stale when the call returns: check again where the decision takes effect. |
| **Five hours "not connected", and nothing on screen said why** | A laptop's Wi-Fi fell back from the router's 5 GHz network to its 2.4 GHz one, which Windows had never seen and made Public; the firewall rule, rightly, covers private networks only. The firewall check ran once, at startup, and looked only for block rules. | Check the conditions that decide reachability, not only the rules, and look again when the world can change - here, every minute while a device is missing. |
| **Closing the window broke the tray it had started** | The one-file Windows build unpacks to a temporary folder, and a copy it starts reuses that folder - which the first copy's launcher deletes when it exits: 1,002 files down to 19. | A process meant to outlive its parent must not share its parent's temporary files. `PYINSTALLER_RESET_ENVIRONMENT=1` makes it unpack for itself. |
| **The new tray icon vanished as soon as it was installed** | Windows: the setup started the tray, then installing the service stopped every other `NishroLink.exe` - Inno Setup runs `[Run]` entries *before* the post-install step. Linux: an upgrade stops everything of the old version, trays included, and nothing started them again. | Whatever an installer stops, it must start again, after the last step that stops things. Found by installing the real builds, not by the tests. |
| **Windows Defender called the setup a trojan** ("Bearfoos.A!ml") | A machine-learning guess, not a signature: an unsigned installer carrying a one-file program that unpacks itself into %TEMP% at every start, and stops and re-creates a service. It flagged some builds and not others. | Package the way the scanners expect a program to look: a folder, nothing unpacked at run time. A code signature is the lasting answer. |
| **The installer said the service failed when it hadn't** | Its clean-up killed the one-file exe's own launcher process. | Know your packaging's process tree. |
| **An update had the service started again in the middle of the copy** | The setup asked the service to stop and closed it at once, still stopping. Windows took that for a crash, and the service's recovery started it again 2 s later, while the files were being replaced. Seen in the service's own log (a service that ran for 2 s) and the System log ("terminated unexpectedly"). | `sc stop` only asks: wait until the service says it has stopped, as the program's own service install did all along. Before closing a service the hard way, clear what starts it again. |
| **Pushing against an edge cost the other computer two frames a report** | To make every move of the Linux pointer count, a move to the values last sent stepped one value off first - and while the driving mouse pushes against an edge with nothing beyond, the same position comes at every report. Noted in the computer's own check of that fix. | A fix that makes every repeat count makes every repeat cost: look for what sends repeats. Thin them where it can be known that nothing changed - here, where the computer's own mice are seen. |
| **Ubuntu showed no address for the computer** | Three places worked out this computer's addresses. The search for devices asked the route and the computer's name; the window and setup asked the name only - and Debian and Ubuntu give the name 127.0.1.1. Seen in the AIO's Details: "Address: —". | One fact, one function: copies drift apart, and the one that was right was not the one shown. |
| **No default route, no address, and no device found by name** | Two computers on one cable, or a network with no gateway: the route gives none, and on Debian and Ubuntu the name is 127.0.1.1 - so Details and setup showed none, and the search for devices had no network of its own to ask on. Found reading #51's fix. | Each place a fact can be asked of misses a case the others cover: ask every one, the best first - here the route, then each interface (SIOCGIFADDR), then the name. |
| **The look at the monitors filled the journal** | On Linux the monitors are asked inside the person's session - xrandr through runuser - and that was every 3 seconds, all day; each runuser is a login session opened and closed, two lines in the journal. Seen in the AIO's journal: about 2,400 lines an hour. | What runs on a timer costs at every tick. Find what can be read for nothing - a file the kernel or the desktop keeps - and start the program when it says something changed, with a slow look besides for what it cannot show. |
| **A link dropped after a stall kept its sending thread** | A channel's sender ends when it reads the word to stop, which `close()` put on its queue "best effort", without waiting. A stalled link's queue is full, so the word was dropped, and the sender, let go once the socket closed, waited on its queue for good: one thread and every queued frame per link dropped so. Found by counting the threads the tests leave behind. | A best-effort word to stop is lost exactly when it is needed: a full queue *is* the stall. Make room for it; what was queued cannot go anyway. |
| **Bridges for virtual machines listed as the computer's addresses** | Every interface's address was listed, to cover a computer with no default route - and on a computer with libvirt and Docker that brought 192.168.122.1 and 172.17.0.1, bridges for its own virtual machines and containers, into Details and into the networks the search asked on. No other computer can reach them. Seen in the AIO's check of that fix. | "Every one" is not "every one that matters": ask what each is. The kernel says - a network card has a device behind it in sysfs, a tunnel has none, and a VLAN, a bond or a bridge is made from others (`lower_*`), with a card among them or not. |
| **The only thing bringing a window home was a leftover** | A moved window's own channel to its service kept the 15 s it was connected with. Nothing else brings a window home from a computer gone to sleep or off the network: a dropped link closes no window channel, and the one between the computers waits as long as it takes. The same 15 s cut the frame's 20 s to open down to 15. Found reading the code, while deciding whether to clear it. | A timeout left over can be load-bearing: before clearing one, find what else would notice. Here it became a limit of its own, per phase, on that channel alone (`winmove.QUIET_S`) - and a test that brings a window home from silence. |
| **On Linux, the sign stood 103 px off the pointer after a return** | The count that brings the pointer home from another computer is read while the mouse is grabbed. Node puts the pointer where it came in and lets the mouse go, in the middle of that frame. The frame's end, and the frames queued behind it, were then counted as moved by the desktop, but a grabbed device's events go to the grabber alone, read before or after. A quick move back left the position tens of pixels ahead of the pointer, until the pointer next went over. Measured on the AIO: (+103, 0) five times running. With that fixed, a shift stayed, now 24 to 136 px: the let-go was timed after its call, but the kernel gives the device back at the start of it and then waits out two RCU grace periods, so the frames made in the wait went uncounted though the desktop had moved the pointer by them. | Whose an event is depends on when it was made, not when it was read. Time each grab and let-go on the events' own clock, and a let-go at the start of its call. A replay that puts the pointer "before the first frame after it" cannot show this; something that knows where the real pointer is can. |
| **On Linux, the pointer stood still for 50 ms after a return, and a key pressed then was lost** | At a return the devices were let go one after another, and each let-go waits out two RCU grace periods after handing its device back. On the AIO four of the keyboard's devices came before the mouse, so the desktop got it 52 and 55 ms after the pointer was put. Until then its movement went nowhere, and a key went nowhere too: the keyboard was still taken, and with the pointer home nothing sends keys on. Threads alone would not have helped: python-evdev's grab call keeps Python's lock while the kernel waits. | Give every device back at once, each on its own thread, so that their waits overlap. Make the call through `fcntl.ioctl`, which lets go of Python's lock, and wait only for the longest one, never longer than half a second. Look inside a library's C calls before counting on threads to overlap them. |
| **On Linux, no sign after a logout and a login** | The sign is drawn by the paste helper, a program in the person's session, kept up while signs are on. Kept up meant started once: a logout ended it with its session, and nothing started another - only a drag, files pasted from over there, or a restart of Nishro Link did. A boot was the same, the service starting before anyone had logged in. | Start it again when it goes - at once when a desktop starts (the moment the pointer is put in step), otherwise after a moment and then less and less often, saying a failure once. Something kept up needs a keeper, not only a start. |
| **A switch pressed as a computer joined was lost** | A computer dialling the hub counted it online a moment before it registered the link. Game mode switched in that moment was sent on no link; the hub never heard it, and its own setting, sent with the welcome, switched it back. Found only when a test of three computers was run fifteen files at once. A hello that failed after that moment also left the hub counted online with no link to it. | Two facts that must agree - "the hub is there" and "this is its link" - change together, in one step under one lock, and both are undone together when it fails. |
| **On Ubuntu, a quick copy had no sign** | A copy shortcut there looked at the clipboard first 0.25 s after the key. A file copied in Files with the pointer then taken straight to the laptop was seen once the pointer had gone, and a sign is shown only where the pointer is - so none, for two copies of three, while a slow repeat showed every sign. Nothing in either log said a sign had been left out, so it looked broken; the AIO's journal, to the millisecond, showed each look. | Measure what a step costs before spacing it out: a look was 8 ms, not the second it was taken for. And when something is rightly not done, say so in the log - or a real check cannot tell it from a bug. |
| **On Linux, nothing copied there reached the other computer for 14 minutes** | Files copied on the laptop were promised on the AIO's clipboard. The service reads nothing of a clipboard that holds its own promise - reading it would fetch the copy, and send it back - until the paste helper says something else was copied. That word never came; the AIO's copies went nowhere until its service was restarted, and nothing failed or was logged. Which part lost the word, the logs could not tell. | A state that waits on another program's word must be able to check for itself. Here the clipboard is asked, at the moments a copy matters: the promise carries a type of its own, and an owner that does not answer is a stuck helper, started over. |
| **On Linux, every sign after a long one was as long** | The sign is one GTK window shown again for each sign, and a GTK window grows to what it holds but never shrinks back. After *Pasted from* a long name, *Copied* was a dark bar three times the word, while its place was worked out for the word's own width. | A window whose content changes is given its size each time it is shown: the size it is placed by. |

---

## 24. Known limits, and what would come next

**Limits today** (all documented):

- Offline guessing of the password from a recorded handshake is possible, if
  expensive (about 2⁶⁰ work) → a **PAKE** would remove it.
- Files cross the clipboard to and from the hub only: in a group of three or
  more, two members' copies would have to be passed on by the hub → member to
  member, with a topology of its own.
- On Linux, before the first login after a boot, the monitors cannot be
  asked: with two or more, the login screen's pointer is worked out on the
  first one's size.
- On Linux, where the pointer is, is worked out, not read: from the mouse,
  with the desktop's acceleration (pointer_accel.py). Movement it does not
  follow - a touchpad's, a pen's, a trackpoint's own curve, another program
  moving the pointer, the speed set on a desktop other than GNOME - leaves
  it out of step until the pointer is next pushed against a screen's edge or
  put in place from another computer. And after an update made while
  someone works, the pointer jumps once: to where the count starts, or,
  when another computer has it then, to where it comes back from there
  ([§12](#12-capturing-and-playing-input-on-each-system)).
- The tray, the dock menu and the command-line controls find the background
  service, so a from-source install, which has no service, has only the
  window's controls → publish a per-user handle when running as an app.
- The Windows installer is not code-signed; the code is not independently
  audited.

**Next, roughly in order:** *Find the pointer* on KDE; a PAKE; a signed
installer. Capturing a moved window the way GNOME does
(Windows.Graphics.Capture) was tried and not taken: docs/moving-windows.md,
section 10, says why.

---

## 25. Quick answers

**What is it?** A software KVM: one keyboard and mouse across Windows and Linux
computers. Push the pointer off one screen onto the next; keys follow the
pointer; copy on one, paste on another.

**What's different from Synergy or Input Leap?** Any computer's mouse can drive,
not just a server's; it works on Wayland without prompts and at the login and
lock screens; you pair by name and a four-word password, with no IP addresses
or certificates; and the arrangement is free-form, with resizable borders and
wrap-around.

**How does it stop two computers fighting over the pointer?** One hub arbitrates
a baton; every grant has an epoch, and stale input is dropped.

**How is it secured?** Mutual password proofs over an ephemeral X25519 exchange,
with both public keys bound into the proofs; HKDF keys from the exchange and the
password; ChaCha20-Poly1305 on every numbered frame. The result is forward
secrecy and replay, reorder and tamper detection, all from the `cryptography`
library.

**Why not TLS?** Python's TLS can't do password-keyed connections before 3.13,
and certificates would mean a CA or trust prompts. The whole experience is
"type the password".

**What's the weakest point?** Offline guessing from a recorded handshake: about
2⁶⁰ work thanks to 2¹⁹ PBKDF2 rounds, but a PAKE would close it.

**How does it work on Wayland?** It works below the compositor: evdev to read,
uinput to play. It needs the `input` group.

**How does it work on the Windows lock screen?** A SYSTEM service plus a desk
agent that follows whichever desktop is showing, including the secure Winlogon
desktop.

**Why TCP and JSON?** The traffic is tiny, order and reliability matter for keys,
and readability matters for debugging. It is made fast with no-delay, batching and
dropping of superseded pointer positions.

**How does the tray work?** It is a separate small process per person, and
one more client of the same local API as the window: it polls the status every
two seconds and sends the same commands. The logic is plain data, tested on any
system; thin layers draw it with `Shell_NotifyIcon` on Windows and an
AppIndicator on Linux, with no new dependency on Windows.

**Why Python?** One codebase for both systems, everything in the standard library,
and a measured 0.3 ms per event.

**How do you know it's reliable?** Safety properties first (never freeze the
mouse, always give the machine back, no stuck keys), about 1,340 tests, and CI
across Windows, three Linux Python versions and old distributions with their
own libraries.

**What would you do differently?** Start with a PAKE; build the protocol's
extension points (optional fields, capability flags) in from day one; test the
oldest supported Python from the first commit.
