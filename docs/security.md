# Security

Nishro Link carries every key you press, including passwords typed on another
computer and at the login screen. This page says what protects that, and just
as plainly what does not. To report a vulnerability, see
[SECURITY.md](../SECURITY.md).

> **Not audited.** The design is in [DESIGN.md](../link/DESIGN.md#8-security) and
> the code is open. Review is welcome.

## What protects the link

**Pairing by password.** Every device generates its own password: four words
from the EFF short word list, about 41 bits. It is read off one screen and
typed on another; it is never sent over the network. Each side proves it knows
the password with HMAC-SHA256 over a slow key made from it (PBKDF2-SHA256,
2^19 iterations, salted with the hub's device ID). Both sides prove it, and
nothing is accepted from a device before it has.

**Encryption**, with standard primitives from the
[`cryptography`](https://cryptography.io/) library - the ones WireGuard and
TLS 1.3 use:

| | |
|---|---|
| Key exchange | ephemeral **X25519**, new on every connection, bound into both password proofs |
| Keys | **HKDF-SHA256** over the exchange *and* the password key; one per direction |
| Every frame | **ChaCha20-Poly1305**, numbered: a dropped, replayed, reordered or altered frame ends the connection |

This covers everything after the handshake: key presses, pointer movement,
the clipboard, the arrangement, device management, and the group's password
when it is handed to a new device or changed (which is also sealed a second
time under the receiving device's own password).

**Moved windows and copied files** travel on connections of their own, made
and proved exactly like the link - the same handshake, keys of their own,
every frame sealed - so a window's pictures, what is typed into it, and the
files of a copy are protected the same way. A window moves only with the
switch on at both computers; files cross only when they were copied and the
pointer has gone to the other computer.

**Forward secrecy.** The X25519 keys are thrown away with each connection.
Traffic recorded today stays unreadable even if the password is learned later.

**Nobody in the middle.** An attacker who relays the connection cannot
substitute its own keys without the password: the proofs cover both sides'
public keys.

**Your machine stays yours.** Each device has *Can be controlled*; off, no
other device's input is accepted at all. Input is injected only from the
device that holds control, only while the link is up, and every held key is
released when anything is in doubt.

## What an attacker on your network can still do

- **See that Nishro Link is running,** and each device's **name**, device ID
  and group, from the discovery messages that let devices find each other by
  name. These are not encrypted.
- **See traffic timing and sizes.** The content is encrypted, but when you type
  on a controlled computer, the rhythm of packets follows the rhythm of your
  keys. This is true of every remote-input tool that sends input as it happens.
- **Try to guess the password offline** from a recorded handshake. With a
  generated password, searching all of it costs about 2^60 hash operations -
  years of work for a high-end GPU, but not beyond a determined, well-equipped
  attacker. If you think a handshake was recorded by someone who would do
  that, **change the group's password** (Settings → Security, on the hub).
  Even a cracked password does not decrypt recorded traffic (forward secrecy);
  it would let the attacker connect as a group member from then on.
- **Stop it working**, by flooding or blocking the network. Nothing on a local
  network prevents that.

A password you choose yourself (at least 8 characters) instead of the
generated one may be much weaker than 41 bits. Prefer the generated one.

## Who is trusted

**Every device in a group is trusted with everything.** Any member can control
the others (unless they turned *Can be controlled* off), rename and remove
devices, change rights, and read the group's password. Add only computers you
control. Removing a device locks it out by its device ID: the hub refuses it
until it is added again on purpose. It still knows the group's password,
though - if you no longer trust whoever has it, **change the group's
password** as well.

**People with an account on the same computer**, depending on the system:

| | |
|---|---|
| **Windows** | The window reaches the background service through `C:\ProgramData\NishroLink\api.json`, which only SYSTEM, the Administrators and **the account signed in at the computer's screen** can read - it follows whoever signs in, out or switches user. Anyone using that account, or an Administrator, can use Nishro Link's controls - including reading the group's password, changing the arrangement and moving windows. Another account on the same computer cannot. The settings file itself is readable by SYSTEM and Administrators only. |
| **Linux (.deb)** | The same handle, `/run/nishro-link/api.json`, is readable by root and the `input` group only - people who can read every keyboard on the computer already. The settings are readable by root only. |

The control API listens on 127.0.0.1 (this computer only) and needs the token
from that file.

The helpers the service starts in the session of the person at the screen -
the paste helper, a moved window's part, the list of windows - reach it over
127.0.0.1 too, and prove themselves with a random token it gives them. On
Linux the token goes on the helper's standard input, not its command line:
any account on a Linux computer can read every process's command line. (On
Windows only the same account and the Administrators can.)

**Stopping and starting the service** - what **Quit** does, and opening Nishro
Link again - is allowed without a password to anyone signed in on Windows (the
installer grants interactive users the right to start and stop this one
service, and nothing more), and on Linux to someone at the desktop who is in
the `input` group (a polkit rule; older polkit asks for the password). Stopping
it takes sharing away from that computer until it is opened again or
restarted; it gives no one anything.

## What is stored, and where

| | Windows | Linux (.deb) |
|---|---|---|
| An image crossing the clipboard, for the moment it passes between the service and its helper (deleted once read) | `C:\ProgramData\NishroLink\private\clip-in.png`, `clip-out.png` - SYSTEM and Administrators | - (not written to disk) |
| Settings, including the group's password, in plain text | `C:\ProgramData\NishroLink\private\config.json` - SYSTEM and Administrators | `/var/lib/nishro-link/config.json` - root, mode 600 |
| Files copied from another computer | the Desktop of the account signed in at the screen, in `Nishro Link Files` | the same, owned by that person |
| Handle for the window (port and token) | `C:\ProgramData\NishroLink\api.json` - SYSTEM, Administrators and the account signed in at the screen | `/run/nishro-link/api.json` - root and `input`, mode 640 |
| Log (names, addresses, events - not passwords or what is typed) | `C:\ProgramData\NishroLink\link.log` | `/var/log/nishro-link/link.log` |

The password is stored in plain text because the service must prove it on
every connection, unattended, from boot. File permissions are what protect it.

## What it does not do

- It makes **no connection to the internet**: no update check, no telemetry,
  no account, no cloud relay. It talks only to devices on the local network.
- It does not run code sent by other devices. Messages are data, parsed with
  size limits.
- It does not work across the internet or between networks, by design.

## Releases

Release files are built by GitHub Actions from the tagged source
([release.yml](../.github/workflows/release.yml)), and their SHA-256 hashes are
published beside them in `SHA256SUMS`. The bootloader at the front of the
Windows program (PyInstaller's) is compiled from source in that same run. The
Windows installer is not code-signed yet: signing is applied for
([code signing policy](../README.md#code-signing-policy)).
