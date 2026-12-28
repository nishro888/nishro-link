<p align="center">
  <img src="link/packaging/assets/nishro-link-128.png" width="96" height="96" alt="">
</p>

<h1 align="center">Nishro Link</h1>

<p align="center">
  <b>One mouse and keyboard across your Windows and Linux computers.</b><br>
  Push the pointer off one screen and it carries on onto the next computer.
</p>

<p align="center">
  <a href="https://github.com/nishro888/nishro-link/actions/workflows/ci.yml"><img src="https://github.com/nishro888/nishro-link/actions/workflows/ci.yml/badge.svg" alt="CI"></a>
  <a href="https://github.com/nishro888/nishro-link/releases"><img src="https://img.shields.io/github/v/release/nishro888/nishro-link?include_prereleases&label=release" alt="Release"></a>
  <img src="https://img.shields.io/badge/platform-Windows%2010%2B%20%7C%20Linux-informational" alt="Windows 10+ and Linux">
  <a href="LICENSE"><img src="https://img.shields.io/github/license/nishro888/nishro-link" alt="MIT License"></a>
</p>

<p align="center">
  <a href="https://github.com/nishro888/nishro-link/releases/latest"><b>Download</b></a> ·
  <a href="docs/manual.md">Manual</a> ·
  <a href="docs/requirements.md">Requirements</a> ·
  <a href="docs/faq.md">FAQ</a> ·
  <a href="docs/security.md">Security</a>
</p>

<p align="center">
  <img src="docs/screenshots/overview.png" width="820" alt="Nishro Link's Home page, in the dark theme">
</p>

A software KVM: type and point on several computers with one set of hands.
The keyboard follows the pointer, text copied on one computer pastes on
another, and **whichever mouse you touch takes control** - there is no fixed
"server" with the keyboard.

> **1.1.** Every 1.x works with every other 1.x. Nishro Link is developed and
> used daily on a Windows laptop and an Ubuntu desktop, with an automated suite
> of about 1,340 tests on Windows and Linux; it has not been independently
> audited. Read the [limitations](#limitations).

## Why Nishro Link

- **Any machine drives.** Move any computer's mouse and it takes over; the
  others follow. No server and client roles to choose.
- **Pair by name and a password.** Each device shows four plain words
  (`tiger-lemon-coral-radio`). Pick the device, type its words, done. No IP
  addresses - if the router moves a device, it is found again by name.
- **Wayland without prompts.** On Linux it works at the kernel's input layer,
  so it behaves the same on Wayland and X11 - and at the **login and lock
  screens**, on Windows too.
- **An arrangement editor that means it.** Every monitor drawn as it is,
  placed freely. Resize a box to put a border exactly where you want it -
  without ever changing the pointer's speed. Add a **copy** of a machine for
  wrap-around.
- **Encrypted with standard cryptography.** X25519, HKDF-SHA256 and
  ChaCha20-Poly1305 - the primitives WireGuard uses - with the password never
  sent. No cloud, no account, no telemetry.
- **It gives your machine back.** If a link drops or anything is in doubt,
  input returns to each computer at once. **Both Ctrl keys** always free the
  machine you are at.

## Features

| | |
|---|---|
| **Groups of devices** | as many as you have, managed from any of them: rename, remove, set who may control whom |
| **Arrangement** | drag, snap, resize; bright lines show where the pointer crosses; changes apply everywhere at once, Ctrl+Z undoes |
| **Wrap-around** | place a copy of a machine: right off the last screen comes back in on the first |
| **Find the pointer** | shake the mouse: every screen darkens but a circle round the pointer, on whichever computer it is |
| **Game mode** | games and browser games see the other computer's mouse as their own; the screen's edges wait while a game holds the pointer (Ctrl+Alt+G, the window or the tray) |
| **Tray icon** | sharing on and off, release input and the devices, from the notification area or the top bar; the state in the icon; a notification when a device connects or drops; the same controls in the Linux dock's right-click menu |
| **Monitors** | several per computer; plugged in or out, noticed within seconds |
| **Clipboard** | text, images and files, both ways - copy files or folders on one computer, paste them in a folder on the other |
| **Move a window** | a program's window shown and used on the other computer while the program stays home; off until switched on |
| **Bangla from either keyboard** | with Avro Keyboard on one computer, the other computer's keyboard types Bangla too (F12 switches) |
| **Quick on Wi-Fi** | both computers keep their radios awake while the pointer is across; bursts of movement are sent together |
| **From boot** | runs as a system service on both systems, so it works before anyone signs in |
| **A proper program** | light and dark themes, Windows 11-style controls, keyboard shortcuts, a setup wizard and a Debian package with an App Center page |

<table>
  <tr>
    <td><img src="docs/screenshots/arrange.png" alt="The arrangement editor, with a wrap-around copy"></td>
    <td><img src="docs/screenshots/devices.png" alt="The Devices page"></td>
  </tr>
  <tr>
    <td align="center"><sub>Arrangement: a laptop with two monitors, two desktops, and a copy of the laptop for wrap-around</sub></td>
    <td align="center"><sub>Devices: this device's password, the group, and devices nearby</sub></td>
  </tr>
  <tr>
    <td><img src="docs/screenshots/add.png" alt="Adding a device"></td>
    <td><img src="docs/screenshots/settings.png" alt="Settings"></td>
  </tr>
  <tr>
    <td align="center"><sub>Adding a device</sub></td>
    <td align="center"><sub>Settings</sub></td>
  </tr>
</table>

## Install

Every computer needs Nishro Link **1.x** (any 1.x works with any other), on the
**same local network**. Downloads are on the [releases page](https://github.com/nishro888/nishro-link/releases/latest).

| | Download | Needs |
|---|---|---|
| **Windows** | `NishroLink-Setup-1.2.2.exe` | Windows 10 or 11, 64-bit; administrator rights to install |
| **Ubuntu, Debian, Mint, Pop!_OS...** | `nishro-link_1.2.2_all.deb` | Ubuntu 20.04+ or Debian 11+ (or derivatives); Wayland or X11 |
| **Other Linux** | Source code | Python 3.8+, Tk, evdev, cryptography 2.5+ - [instructions](docs/install-linux.md#other-distributions) |

**Windows:** run the setup and approve the one permission prompt. The
installer is not code-signed yet ([code signing policy](#code-signing-policy)):
if SmartScreen warns, choose **More info → Run anyway**.
[Details](docs/install-windows.md).

**Ubuntu and Debian:** open the `.deb` (the App Center installs it), or

```bash
sudo apt install ./nishro-link_1.2.2_all.deb
```

then log out and back in once. [Details](docs/install-linux.md).

Full [requirements](docs/requirements.md): what is tested, what is supported,
and what each library is for. Every release file is built by GitHub Actions
from the tagged source and listed in `SHA256SUMS`.

## Quick start

1. Open Nishro Link on both computers. Each shows its **name** and
   **password** on the **Devices** page.
2. On either one: **Add a device**, pick the other, and type the password it
   shows. The dialog follows each step until it says **connected**, or says
   why not.
3. Open **Arrangement** and drag the screens to match your desk.

Push the pointer across a bright line to cross. Move any computer's mouse to
take control from there. The [manual](docs/manual.md) covers everything, step
by step with pictures.

## Limitations

- **Windows and Linux only.** No macOS.
- **Local network only** - not across the internet.
- **Files over the clipboard** go to and from the hub in a group of three or
  more, not yet between two other devices; up to 2 GB a copy.
- **Moving a window** is off by default; from a Linux computer the window shows
  on both screens (GNOME lets no program hide another's), and GNOME asks which
  window each time. Not for games or smooth video.
- **Game mode** works for games on Windows for now; a game on Linux sees only
  that computer's own mouse.
- **Linux:** after a monitor is plugged in or out, restart Nishro Link on that
  computer for the pointer to use the new size (the arrangement updates on its
  own). *Find the pointer* works on GNOME only, for now.
- **Tested** on Windows 10 22H2 and Ubuntu 26.04 (GNOME, Wayland) as physical
  machines; groups of three in automated tests only. CI runs the tests on
  Ubuntu 20.04 and Debian 11 with their own Python (3.8, 3.9) and libraries,
  and test-installs the `.deb` on Ubuntu 20.04, 22.04, 24.04 and Debian 11, 12.
- **Windows:** the account signed in at the screen, and the Administrators,
  can use Nishro Link's controls; other accounts cannot
  ([security](docs/security.md#who-is-trusted)).
- The Windows installer is **not code-signed** yet, and the code has **not been
  independently audited**.

## Roadmap

Ideas, in no fixed order - not promises:

- moving a window from a Linux computer (hidden there, as from Windows), and
  dragging one across the edge
- files between any two devices of a group, not only to and from the hub
- monitor changes on Linux picked up without a restart
- *Find the pointer* on KDE Plasma and other desktops
- a code-signed Windows installer, and winget
- an RPM package for Fedora

Suggestions and votes are welcome in
[Discussions](https://github.com/nishro888/nishro-link/discussions).

## How it works

One device in a group is the **hub**: the others connect to it, and it decides
who holds control, so two computers can never both think they are driving.
That is an administrative role only - any computer's mouse can drive.

The arrangement is a plane of rectangles, compiled into doorways; the pointer
moves in each computer's own pixels and crosses only through them, so the size
a box is drawn at never changes its speed. Input is captured with low-level
hooks on Windows and evdev on Linux, and played back with `SendInput` and
uinput.

[DESIGN.md](link/DESIGN.md) is the full design: the safety properties (the
mouse never freezes, you always get your machine back, no key stays down), the
wire protocol, reconnection, discovery and security.
[Design decisions](docs/design-decisions.md) explains *why* each choice was
made - the architecture, the encryption, the protocol - with diagrams.

## Contributing

Bug reports, ideas and pull requests are welcome - see
[CONTRIBUTING.md](CONTRIBUTING.md). Please report security issues privately:
[SECURITY.md](SECURITY.md).

```bash
git clone https://github.com/nishro888/nishro-link && cd nishro-link
pip install -e ".[dev]"            # cryptography, pytest, ruff (and evdev on Linux)
python -m link.nishro_link         # run from source
python -m pytest                   # the tests - no network, no real input
```

The tests never touch the real network or input: discovery is confined to
loopback, and multi-machine tests run real nodes over local sockets with the
mouse, keyboard and screen faked.

## Code signing policy

Free code signing provided by [SignPath.io](https://about.signpath.io),
certificate by [SignPath Foundation](https://signpath.org) - **applied for**.
Until it is granted, the Windows setup is not signed.

- Only what GitHub Actions builds from this repository is signed
  ([release.yml](.github/workflows/release.yml)): the Windows program and its
  setup, with PyInstaller's bootloader compiled from source in the same run.
  Nothing built on a personal computer is signed.
- Every signing request is approved by hand.
- Committers and reviewers: [nishro888](https://github.com/nishro888)
- Approvers: [nishro888](https://github.com/nishro888)

**Privacy.** This program will not transfer any information to other
networked systems unless specifically requested by the user or the person
installing or operating it. On your local network it asks which computers run
Nishro Link, and answers that question with its name; it connects only to the
computers you pair it with, and what you type, point at and copy goes to them
alone, encrypted. It makes no connection to the internet - no update check, no
telemetry, no account ([security](docs/security.md#what-it-does-not-do)).

## License

[MIT](LICENSE). Generated passwords use the EFF's
[short word list 1](https://www.eff.org/dice) (CC BY 3.0 US). The controls are
drawn with rdbende's [Sun Valley ttk theme](https://github.com/rdbende/Sun-Valley-ttk-theme)
(MIT). See [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md).
