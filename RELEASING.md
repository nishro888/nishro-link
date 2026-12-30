# Releasing

How a version goes out. **Nothing is tagged until the checks below pass on a
real Windows computer and a real Linux desktop**, with the builds a user would
install. Automated tests do not open an app menu, look at a dock or type on a
keyboard, and 1.0.0 shipped a window that did not open from Ubuntu's app menu.

Every 1.x must work with every other 1.x
([CHANGELOG](CHANGELOG.md), top). A release that cannot do that is 2.0.

## 1. Prepare

- [ ] `link/__init__.py`: `__version__`; `__stage__` empty for a release.
- [ ] `CHANGELOG.md`: the new version's entry, dated.
- [ ] `link/packaging/deb/io.github.nishro888.nishro-link.metainfo.xml`: a
      `<release>` entry (the App Center shows it).
- [ ] The file names in `README.md`, `docs/manual.md`,
      `docs/install-windows.md` and `docs/install-linux.md`; and the
      manual's **Version** line (a test holds it to `__version__`).
- [ ] If the look changed, the pictures: `python link/packaging/make-icons.py`
      for the icons, and the manual's and README's screenshots.
- [ ] `python -m ruff check .` and `python -m pytest`: clean.
- [ ] `python tools/crossversion/run.py v<previous>`: the previous release
      and this code, linked on this computer, copy and paste text, an image
      and files both ways (exit code 0). Section 3 still checks it on the
      real computers.
- [ ] Push to `main`; CI green on every job.

## 2. Build what users install

- **Windows:** `link/packaging/build-windows.ps1` → `dist/NishroLink-Setup-<v>.exe`
  (or the *Release* workflow run by hand, which builds and publishes nothing).
  A build on a computer has PyInstaller's prebuilt bootloader and no
  signature, and Defender may flag it; the workflow's build is what is
  published.
- **Linux:** `python link/packaging/build-deb.py` → `dist/nishro-link_<v>_all.deb`.

## 3. Check on both computers

Install over the previous version, as a user would.

**Windows**

- [ ] The setup runs; at the end, **Open Nishro Link** opens the window.
- [ ] Right after the setup, without signing out, the **tray icon** is there
      (a silent install too: `/VERYSILENT`).
- [ ] The icon is right in the Start Menu, the taskbar and the title bar.
- [ ] Every page opens: Home, Devices, Arrangement, Activity, Settings, Help.
- [ ] **Devices → Details** of another device: no flicker; Rename works.
- [ ] **+ Add a device** lists the other computer.
- [ ] The **tray icon** is there; its menu opens; untick **Sharing** → the icon
      goes grey; tick it again; clicking the icon opens
      the window; **Hide this icon**, then open the window → the icon returns.
- [ ] `NishroLink.exe --sharing toggle` twice, from a command prompt.
- [ ] **Quit** from the tray: no prompt; the service stops (Task Manager: no
      NishroLink.exe left in the session), the tray and window close. Open it
      from the Start Menu: the service starts again, the tray comes back.

**Linux** (the `.deb`, on the desktop session, not over SSH)

- [ ] `sudo apt install ./nishro-link_<v>_all.deb` completes; the service is
      running (`systemctl status nishro-link`). Over a build of the same
      version (a second build before the tag), add `--reinstall`.
- [ ] A tray that was running before the upgrade is running again after it
      (a new process, as the same person).
- [ ] **Open from the app menu**: the window opens, and its icon shows in the
      dock.
- [ ] Every page opens; **Details** does not flicker.
- [ ] The **tray icon** is in the top bar; its menu works; the icon goes grey
      with sharing off.
- [ ] **Right-click in the dock**: Release input, Pause and
      Resume sharing all work.
- [ ] Open it again from a terminal inside VS Code (a snap): it still starts.
- [ ] **No joystick:** in `/proc/bus/input/devices`, the *Nishro Link Virtual
      Input* entry's `Handlers=` line has no `js`, and
      `udevadm info /dev/input/eventN` (its `eventN`) says `ID_INPUT_MOUSE`,
      `ID_INPUT_KEY` and `ID_INPUT_KEYBOARD`, not `ID_INPUT_JOYSTICK` or
      `ID_INPUT_TOUCHSCREEN`.
- [ ] **Quit** from the tray, then open it from the app menu: the service stops
      and starts again (no password on 24.04+), and the tray comes back.
- [ ] **The pointer's start:** with Nishro Link quit on the other computer,
      restart the service here: about two seconds later the pointer jumps
      once, to where GNOME starts it (nine tenths of the way across and
      down the main monitor). Open Nishro Link on the other computer
      again; once connected, without crossing first, a copy's sign is at
      the pointer (no sign while nothing is connected). With the other
      computer connected, restart the
      service here again: nothing jumps, once it is connected again within
      those two seconds (the usual case) - the other computer has taken the
      pointer back meanwhile. Bring the pointer back with this computer's
      own mouse (it comes in the middle of the screen) or by crossing over:
      a copy's sign is at the pointer at once. Log out and in: nothing visibly
      moves, and a copy's sign is at the pointer at once.
- [ ] **Two monitors**, if a second can be plugged in: restart the computer
      and log in. The pointer reaches the second monitor's far edge,
      crosses there if the arrangement puts the other computer on that
      side, and a copy's sign is at the pointer, all without restarting
      Nishro Link. Unplug it: the pointer keeps to the monitor left, and
      the other computer's arrangement shows the change.
- [ ] **Quiet while nothing changes:** leave the pointer on this computer,
      copy nothing and plug nothing in or out for five minutes. Then
      `journalctl --since "5 min ago" | grep -c "runuser:session): session opened"`
      says about 10 (the monitors asked twice a minute; about 5 in Lite),
      not about 100.

**Together**

- [ ] The pointer crosses both ways, at every edge the arrangement has.
- [ ] Typing goes where the pointer is, **on both computers' keyboards** -
      each computer's own keyboard too while the other computer's mouse
      drives it.
- [ ] **Keys:** the number pad both ways, with Num Lock on and then off on
      the keyboard typed on (on: digits; off: Home, arrows, PgUp...), the
      other computer's Num Lock light unchanged; Print Screen; Win+L from
      the Linux keyboard locks Windows; Ctrl held while the pointer crosses
      is let go where it was pressed (no zooming after).
- [ ] **Caps Lock is one:** press it on each keyboard, with the pointer on
      each computer in turn: within a moment every computer's follows, and
      letters typed on each come out in the same case. The lamps on both
      keyboards agree - the Linux keyboard's too while its keys go to
      Windows. Pressed twice quickly, all are as they were before. (On
      Windows it is read by the desk agent, not the program typed in:
      DESIGN.md section 10.)
- [ ] **Back and forward** mouse buttons act on the computer the pointer is
      on (a browser's history).
- [ ] Copy text on each, paste on the other.
- [ ] Shake the mouse: the pointer is found, on whichever computer it is.
      Twice within two seconds: it is found twice. On Linux, GNOME's
      *Locate Pointer* setting is afterwards as it was before.
- [ ] Both Ctrl keys give each computer back its own input.
- [ ] Unplug the network or stop one side: input returns at once; plug back
      in: it reconnects, and the other computer's tray says so.
- [ ] One computer on the previous 1.x release, the other on this one: they
      connect and work.
- [ ] **Files**: a file, several, and a folder copied on each computer and
      pasted in a folder on the other; a big one says it started, shows its
      progress and says when it is here.
- [ ] **Dragging files over the edge** (both in Full), both ways, with each
      computer's mouse: the picture follows the pointer over there; let go,
      the files are in that computer's Nishro Link Files; Esc stops a drag.
- [ ] **The sign by the pointer:** *Copied* and *Cut* after Ctrl+C and
      Ctrl+X, *Pasted from <name>* at a paste of what came from the other
      computer - text, an image, files - on the screen the pointer is on,
      from either keyboard; none after Ctrl+C in a terminal with nothing
      selected; none on Linux in Lite. On Linux the sign is at the pointer's
      tail after its own mouse moved fast and slow all over the screen,
      after a trip to the other computer and back, and after the other
      computer's mouse drove it.
- [ ] **Moving windows** (switched on at both): a window from Windows to
      Linux and back with *Send back*; one from GNOME to Windows through
      GNOME's dialog; *Bring windows home*.
- [ ] **Lite mode**, on each in turn, from the tray: the paste helper stops
      within 15 seconds; text, an image and files copy and paste both ways;
      with the left button held, the pointer stays there with either mouse,
      and crosses once let go; files dragged to it arrive. A window on another
      screen comes home when Lite goes on. Back to Full: dragging works again.
      After a restart the mode is the same. Then with the other computer on
      the previous 1.x release.
- [ ] **Bangla**: with Avro Keyboard on Windows, F12 on the Linux keyboard,
      then typing - Bangla arrives, F12 again for English.

## 4. Publish

Only when section 3 is all ticked:

```bash
git tag -a v<version> -m "Nishro Link <version>"
git push origin v<version>
```

The *Release* workflow builds everything from the tag, attaches the setup, the
`.deb` and `SHA256SUMS`, and publishes. A tag with a `-` (`v1.3.0-rc1`) is a
pre-release.

Once signing is set up ([signpath/README.md](link/packaging/signpath/README.md)),
the run stops twice: approve **Sign the program**, then **Sign the setup**, on
SignPath. It waits up to an hour for each.

Then:

- [ ] The release page has the three files, and the notes match the changelog.
- [ ] Once signing is set up: the setup's **Properties → Digital Signatures**
      shows SignPath Foundation, and so does the installed `NishroLink.exe`'s.
- [ ] Install the published builds on both computers (not the local ones), and
      repeat **Open from the app menu** and the tray.
