# Test log

Newest first. What was run, on what, and what came out - so a result is not
re-earned, and a failure is not repeated. Machines: "the laptop" (Windows 10,
the hub) and "the AIO" (Ubuntu 26.04, GNOME, Wayland).

## 2026-12-31 - on the AIO, copies stopped going over (reported 2027-01-01)

The maintainer: "copy fron aio and paste here didn't work, so i had to
manually restart the aio nishro link". Both computers on 1.3.0. From the
laptop's log and the AIO's journal (read-only, through the bridge):
- 23:05:52 the AIO's last copy that arrived (text, 42 bytes), pasted on
  the laptop at 23:05:57.
- 23:06:22 the laptop copied a file (9 KB); the pointer went to the AIO
  at 23:06:51, and 0.4 s later the AIO's service said "the files laptop
  copied are ready to paste here": the promise on its clipboard.
- Then, for 13.7 minutes, not one clipboard line on either computer - no
  error, warning, Traceback, helper start or stop - while the pointer
  crossed back and forth many times. The file was never pasted.
- 23:20:36 his restart (a clean systemd stop and start); linked 23:20:42,
  and at once the AIO's clipboard went over, and was pasted at 23:20:55.
- The paste helper writes no log of its own, so whether it lost the
  "released", or the service never read it, the logs cannot tell. Either
  way the service read nothing of its own clipboard while it took the
  promise to be there (`PasteBroker.owned`), and a link dropped and made
  again does not change that: only the helper's end does.

## 2026-12-30 - the cross-version check as a tool (`tools/crossversion/`)

The harness that checked 1.3.0 against 1.2.2 before the release, moved
into the repository: `python tools/crossversion/run.py <release>` takes the
release out of git (`git archive`, into a temporary folder it removes) and
links it with the working tree, in five mixes - each version as the hub,
Windows' paste helper and Linux's, and Linux with stand-ins.
- Against `v1.2.2`: 30 of 30 ok, 30 s. Against `v1.3.0` (the same
  version as the tree): 30 of 30 ok.
- `v1.0.0` (no paste broker) and a revision git does not know: refused,
  exit code 1, no temporary folder left behind.
- When it was first written, it failed every hub -> member transfer: the
  fake helper never said "released" after a paste, so the next copy went
  unseen. The real helpers do say it; `node.py` now does too.

## 2026-12-30 - the laptop asleep while the AIO's mouse drives it (1.3.0)

The dead-link fix (`6906f09`, 2026-10-10), on the real computers at last.
The maintainer moved the pointer onto the laptop with the AIO's mouse and
put the laptop to sleep from its Start menu; it slept twice (about 6 and
4 minutes; it went back to sleep right after the first wake).
- **The AIO's own mouse and keyboard came back:** held from the crossing
  until 3 s after the laptop went to sleep, then free; 8 s of silence
  later the AIO dropped the link ("no word from <laptop> for 8 s - the
  link is dead"), local input restored, the pointer home. The
  maintainer: "within about 10 seconds".
- **After each wake:** the laptop closed its dead end of the link (its
  log: "no word from aio for 354 s", then 226 s) and the two linked
  again - 5 s after the first wake and 16 s after the second -
  and the pointer crossed again. In the second sleep the AIO's input was
  never held, and it dropped the link 8.8 s after it went silent.
- No error or warning on the AIO, NRestarts 0. The laptop's log has
  "[WinError 10038] An operation was attempted on something that is not
  a socket" as each dead link closes: the reader finding its socket
  already closed - harmless, and only said there.

## 2026-12-30 - 1.3.0 built, installed, published

- **The build, from `main` (`1900cb7`, #98):** the Release workflow by
  hand, published nowhere. The setup 1.3.0 scanned clean (Defender,
  signatures 1.469.37.0), not code-signed, no mark of the web; the
  `.deb`'s 69 program `.py` files `main`'s byte for byte, every entry
  root's.
- **Installed over 7dd4dfe's builds**, with the maintainer's click and
  password: the laptop's setup, `/SILENT`, exit 0 in 16 s, the AIO
  connected again 13 s after it dropped; on the AIO an upgrade from
  1.2.2 to 1.3.0 that touched no other package, exactly three files
  changed (`link/__init__.py`, the metainfo, the Debian changelog),
  `dpkg --verify` silent, NRestarts 0, the tray, paste helper and drag
  picture each a new process, connected again 10 s after the stop, no
  errors.
- **Looked at by the maintainer** on both: the window opens from the
  Start Menu and from the app menu, and the tray icon is there.
- **The tag `v1.3.0`** on `1900cb7`, on his yes. Published: "Latest",
  the setup, the `.deb` and `SHA256SUMS`, which both match; the setup
  scans clean, not signed; the `.deb` holds the same files as the
  AIO's but for the build's time in its Debian changelog. The release
  notes are the CHANGELOG's 1.3.0, with the usual footer.

## 2026-12-30 - the .deb taken away, in CI (`chore/deb-remove-test`)

- **On all five systems the `.deb` installs on** (Ubuntu 20.04, 22.04,
  24.04; Debian 11, 12), after the install checks: `apt-get remove`
  took every file the package listed and `/usr/lib/nishro-link` with
  them (the bytecode postinst compiled included), and kept the
  service's settings; `apt-get purge` took the settings and the log,
  and dpkg knew the package no more. Before, only read in prerm and
  postrm (STATE, Open).

## 2026-12-30 - 1.2.2 and 1.3.0 linked, on the laptop (`release/1.3.0`)

- **How:** 1.2.2 (its tag, checked out apart) and this branch's code, each
  one node in a process of its own on the laptop, linked over loopback
  with the group password; fake mouse, keyboard and clipboards, each
  version's paste helper played by its own test helper (a script outside
  the repository). Text, a PNG image and files (a folder of two files,
  and a file beside it) copied on each and pasted on the other.
- **Five mixes:** a 1.3.0 hub with Windows' helper (text, images and
  files) and a 1.2.2 member; a 1.2.2 hub with a 1.3.0 member - Windows'
  helper, Linux's (files only), and Linux's with stand-ins; a 1.3.0 hub
  with Linux's helper and a 1.2.2 member. **All 30 came whole.** Where
  1.3.0's helper holds a kind, it was promised and brought at the paste;
  on 1.2.2, and with Linux's helper, text and images went on the
  clipboard at once, as before; files from 1.2.2 to stand-ins came as a
  promise brought at the paste, as from any computer that sends no list
  of them.
- **The script's first run** failed every copy made on the computer that
  had just pasted: its helper never said it had lost the clipboard, as
  the real ones do when a new copy takes it. Fixed in the script.
- **The manual's settings picture** made again (`shot_manual.py`):
  Developer options now shows **Keyboard sign**, off. The other pictures
  differed only in the log's dates, a hover and a pixel's shift: kept.
- **The whole suite:** 3144 passed, 17 skipped; `ruff check .` clean.

## 2026-12-30 - main 7dd4dfe on both computers: a paste's window, Explorer's Cancel

- **Builds:** the Release workflow by hand, published nowhere. The setup
  scanned clean (Defender, signatures 1.469.37.0), not code-signed, no
  mark of the web; the `.deb`'s 69 program `.py` files main's byte for
  byte, every entry root's.
- **Installed**, with the maintainer's click and password: the laptop's
  setup, `/SILENT`, exit 0 in 17 s, the AIO connected again 15 s after
  it dropped; the
  AIO's `apt-get install --reinstall` touched no other package, `dpkg
  --verify` silent, NRestarts 0, the tray, paste helper and drag picture
  each a new process, connected again 10 s after the stop, no errors.
- **Laptop -> AIO, a 930 MB file pasted in Files** (the maintainer): the
  window came, and Cancel stopped the paste (the laptop's log: "files:
  aio: the paste was cancelled"). Files then said "Error while copying
  ... Error opening file <the stand-in>: Operation not permitted", as the
  manual says it does - kept so, the maintainer's choice
  (design-decisions).
- **AIO -> laptop, the same file pasted in Explorer, Cancel in Explorer's
  window** (the maintainer), twice: the helper said `cancel` ("the paste
  was cancelled here"), the copy was promised again at once, the AIO
  stopped sending, and a paste after it worked.

## 2026-12-30 - Explorer's Cancel stops the copy (`feat/explorer-cancel`)

- **Each part taken out, its test failing** (test_paste_stream, no
  clipboard): no cut on an early let-go (2), a new stream or GetData not
  clearing it (1 each), streams still read or a copy over ignored (1 each),
  said more than once (1), how far read not kept (2), nothing said (1), no
  wait for the next file (1). The service with a `cancel` from Windows'
  helper (STREAMS): stopped at the next piece, the sender told, promised
  again, pasted whole after. The helper's timer calling it is for the hand
  check: it needs the real clipboard.
- **The whole suite** (on the laptop, the real-clipboard and real-pointer
  files left out): 3144 passed, 17 skipped.

## 2026-12-30 - a paste's window, with Cancel (`feat/paste-window`)

- **Each part taken out, its test failing** (on the laptop): no `cancel`
  handled (2 tests), no stop at the next piece (1 - only once `spair` was
  made Linux's, LESSONS), not promised again (1), no progress at the start
  (1), a sign for a Cancel (1), no progress between (3); in the window: no
  wait before it shows, close button not Cancel, Cancel not said, 100%
  shown, a window kept after done, two windows on one spot, the speed
  averaged over all of it - each failed its test. In the helper
  (`paste_tk.read`, `ToTheWindow`, no Tk): never looked at, a window's
  error let through (the tick would die, the clipboard with it), said
  more than once, the end of a paste not passed on, how far it has come
  not passed on or passed to the promise too - each failed its test. Not
  covered: that `run()`'s tick calls `ToTheWindow.tick` (the hand check
  on the AIO shows it).
- **CI, first push:** both Linux jobs on GitHub's Python (3.10, 3.14)
  aborted Python ("Fatal Python error: Aborted") at about 65%: the two
  helper tests then ran `paste_tk.run` with a Tk of their own (LESSONS).
  Every other job passed. Rewritten without Tk; test_paste_tk,
  test_progress_tk, test_paste, test_start: 147 passed.
- **The window seen on the laptop** (a screenshot, light and dark): Nishro
  Link's own look, 420 by 198.
- **The whole suite:** 3135 passed, 17 skipped (the helper's two tests,
  written while it ran, on their own: test_paste_tk 20 passed).

## 2026-12-30 - the keyboard sign off by default (`feat/keyboard-sign-off`)

- **The AIO on main 9ae2498** (the sign says how far): reinstalled, the
  maintainer's password; four files changed as expected, `dpkg --verify`
  silent, linked again at once. His look: a big file from the laptop into
  Files said "Pasting from ... n%" - and he asked for a proper window
  with Cancel instead, the sign removed, and the keyboard sign off by
  default (STATE).
- **The keyboard sign off until switched on:** the changed tests failed
  first (8, without the change), then passed. The whole suite: 3122
  passed, 17 skipped.

## 2026-12-29 - the progress bar by hand, main 4a35500 on both computers

- **Builds:** the Release workflow run by hand, publishing nothing; the
  setup scanned clean by Defender and installed on the laptop (its UAC,
  19 s); the `.deb`'s 68 `.py` files main's byte for byte, reinstalled on
  the AIO (the maintainer's password; `dpkg --verify` silent; linked again
  in 6 s).
- **AIO -> laptop, one big file, Explorer:** its bar moved as the file came.
- **Laptop -> AIO, a folder, Files:** "Copied 55 files", the count moving
  file by file - but behind Files' round progress button, its bar shown
  only on a click (Files 50 shows every copy so).
- **Laptop -> AIO, one file, Files:** no progress at all - as the probe
  said it would be. So the sign by the pointer says how far
  (`feat/pasting-sign`).
- **The sign, on the laptop** (`feat/pasting-sign`): a slow paste waited
  on says "Pasting from ..." at least twice, its share rising, then
  "Pasted from"; one nothing waits for, and a quick one, only "Pasted
  from"; each test failed with its part taken out. The whole suite:
  3121 passed, 17 skipped.

## 2026-12-29 - pre-content events (`FAN_PRE_ACCESS`), probed on the AIO

- **A probe, run once as root** (the maintainer's password), on Ubuntu
  26.04, kernel 7.0, its own files on ext4: a 16 MB stand-in, opened
  at once, each read held until its part was in, the bytes put in 1 MB
  every 0.1 s. `gio copy` (what Files uses): one event for the whole
  file, copy right. Reads of 128 KiB: 129 events, each let go as its part
  came, copy right. A memory map of it: one event for the whole file,
  copy right. `cp`: no event at all, and a copy of zeros - it skipped the
  file's holes without reading. A read refused with `FAN_DENY_ERRNO(EIO)`
  failed with EIO. So piece 4 was dropped (STATE).

## 2026-12-29 - a folder's stand-in gets its tree (`feat/paste-progress-linux`)

- **The tests, on the laptop** (FakeFan for the kernel): a folder's open is
  held until the list has come, then let through with its tree in it, each
  file a stand-in of its size, watched; a file of the tree is held until it
  has come, asked for first, and not asked for again once in; a top-level
  file opened before the list came is asked for once it has; a file that
  will not come is refused while the rest wait on, and the copy failing
  refuses them all; a tree of too many files is held whole; a tree that
  cannot be made leaves nothing of it; a copy dropped lets go of its
  tree; once its files have come the folder's fetch goes. Two real nodes:
  the folder is let through before any file lands, the file Files opens
  lands first, the tree arrives whole, nothing is left beside - failed
  without the broker's half.
- **The whole suite, on the laptop:** 3115 passed, 17 skipped.
- **CI, first run:** one of the new tests failed in one Linux job - a
  race in the test, not the code (LESSONS, `held_open`); made to fail
  every time with a slow reader, then fixed.
- A real-kernel test of the tree, as root, waits for the AIO (the
  maintainer's password there).

## 2026-12-29 - Explorer reads a file as it comes (`feat/paste-progress-win`)

- **The stream, on the laptop** (`test_paste_stream.py`, through its own
  table of methods, no clipboard): what has come is read at once and the
  rest waited for; the last byte comes only once the file has landed, read
  on through the rename; a file skipped, failed or over fails its read and
  never ends early; Stat, Seek, Write refused; CopyTo into an HGLOBAL
  stream gives it all; it holds its paste until its last holder lets go.
- **The service, two real nodes:** the helper is told how far a file has
  come, from its first piece, less often than each piece, never after it
  landed - and only where the helper streams. What is counted is on disk:
  without the flush, a short last piece was counted while in a buffer
  (failed).
- Through the real clipboard (`test_paste_win`): a file still coming is
  handed over as a stream and read whole once it lands - CI's Windows
  runner only.

## 2026-12-29 - the file a paste waits on comes first (`feat/paste-progress`)

- **The tests, on the laptop:** a file asked for after the first piece
  comes next, the rest on from it, the one put aside goes on from where it
  was and arrives whole, and the receiver has one file open at a time; an
  ask for a folder, no file, or the file being sent changes nothing; the
  sender takes an ask during the copy and one after its end, and still
  stops for anything else; a receiver asks only a sender whose list says it
  takes asks. Two real nodes, pulled and pushed: the file the helper says a
  paste waits on lands first. Each failed without its half of the change.
  The helper's side through the real clipboard (`test_paste_win`) is left
  to CI's Windows runner: not run on the laptop, whose clipboard is the
  maintainer's.

## 2026-12-29 - signs after a quick move (`fix/sign-timing`)

- **The tests, on the laptop** (Windows 10, Python 3.11): where a look at
  the clipboard runs a program, a copy is signed within 0.1 s of its key
  (failed with the first look at 0.25 s); a copy's and a paste's sign due
  once the pointer has gone are each said in the log, with where it went,
  and the keyboard sign is not (failed with nothing said); the looks come
  at their times only, three at most. Two real nodes: files pasted on the
  hub while the member's mouse drives it are signed on the hub - passed
  before the change as well, so not the cause of what was seen there.
  Each of the first two failed with its half of the change taken out.
- **The paste helper kept while linked:** two real nodes in Lite, with
  brokers whose helper holds text: kept up on both once linked, let go of on
  both once the member switched linking off (failed before the change:
  never kept); with a helper that holds only files, linking keeps nothing
  up. The real broker says what its helper holds before it is up and as it
  says once up. The `pair` fixture now has helpers that hold only files
  from the start on every system, as on Linux: on Windows three drag tests
  saw a helper kept for the link and took it for one started for a pad.

## 2026-12-29 - `main` (17fe34c) on both computers, checked by hand

- **The build:** the Release workflow by hand on `main`, published
  nothing. The setup and the `.deb` both scanned clean (Defender,
  signatures 1.469.17.0); the setup 1.2.2, not code-signed, no mark of
  the web; the `.deb`'s 69 `.py` files `main`'s byte for byte, every
  entry root's.
- **Installed over 1.2.2**, with the maintainer's click and password: the
  laptop's setup, `/SILENT`, 27 s, the AIO connected again 8 s after the
  new service started; the AIO's `apt-get install --reinstall`, `dpkg
  --verify` silent, NRestarts 0, the tray, paste helper and drag picture
  each a new process, one "Nishro Link Virtual Input" device and no
  joystick, connected again 5 s after the stop.
- **By hand, with the maintainer:** the keyboard sign on both computers;
  text both ways, and the AIO's copy not in Win+V; pictures both ways
  (a snip into LibreOffice, a GNOME screenshot into Paint); files both
  ways, a file and a folder to Ubuntu's Files, a file to Explorer; game
  mode both ways, with a page that takes the pointer (pointer lock) and
  shows the mouse's movements: the view turned, the pointer stayed. All
  worked.
- **Seen:** files copied on the AIO and pasted on the laptop showed no
  *Copied* on the AIO and no *Pasted from aio* on the laptop; a slow
  repeat showed all three. The AIO's journal (`-o short-precise`, its
  runuser lines one per look) showed why on the AIO's side: two copies
  were seen only once the pointer had left, by a look 0.25 s after the
  key - the sign was then left out, as it is for a screen nobody looks
  at. A look there is two runs of xclip, 8 to 18 ms each. Fixed above.
  On the laptop's side, the pointer stayed 5 s or more after each paste
  and nothing was logged: not found; the log now says when a sign is left
  out.
- **Seen too:** on the laptop the paste helper stops 10 s after the last
  thing that needed it, and a copy from the AIO then waited about 1 s for
  it to start; a paste in that second gives what the clipboard held
  before. The maintainer's choice: keep it up while another computer is
  connected.

## 2026-12-29 - the keyboard sign, by the pointer

- **The tests, on the laptop** (Windows 10, Python 3.11; two real nodes,
  the drawing played by the test): the pointer crossing to the AIO says
  "Keyboard -> aio" there and nothing on the laptop, coming back says
  "Keyboard -> laptop" at home, once each; moving about on one computer and
  connecting say nothing; a link that drops brings it home and says so;
  its switch off says nothing, and leaves Copied and Pasted on; a drawing
  that takes a second never holds up the pointer (under 0.1 s); on in
  Full, in Lite on Windows only, and the paste helper kept up for it on
  Linux. Each key test failed with its line taken out. Full suite (no
  real-device tests): 3,041 passed, 10 skipped, exit 0. Ruff clean.

## 2026-12-29 - names that only look like a drive

- **The tests, on the laptop** (Windows 10, Python 3.11): "a:b.txt",
  "C:evil" and "Q:notes/a.txt" are received as "a_b.txt", "C_evil" and
  "Q_notes/a.txt" (all three were refused before, failing the whole copy);
  "C:/Windows/evil.dll", "c:\\evil.dll", "x:/y.txt" and "C:" are still
  refused. Found writing the stand-ins' tests.

## 2026-12-29 - the join gap

- **The tests, on the laptop** (Windows 10, Python 3.11; two real nodes):
  game mode switched on the member in the very moment it counts the hub
  online (inside `peer_online`, on the dialling thread) reaches the hub,
  and both stay on; a hello that fails after that point - a layout it
  cannot use - leaves the hub not online and no link. Both failed before
  the fix (the log: "game mode on", then "game mode off"). node_live,
  multi_live, groups_live, names_live, game, caps_lock, node: 272 passed,
  exit 0.

## 2026-12-29 - files on Ubuntu as stand-ins (step 3)

- **The tests, on the laptop** (Windows 10, Python 3.11; the kernel's side
  played by a fake fanotify, the stand-ins real files): stand-ins have the
  names and sizes said and nothing in them; names cleaned as a fresh fetch
  cleans them (checked against `Receive`); an open by another program is
  held and starts the paste once, one by this process is let through; a
  file put in place is read through the open that waited (its own inode);
  a folder's content moved in; a file put where a stand-in was is left
  alone and the content goes into the stand-in itself (on Linux only - CI
  caught a check by inode number letting it through); an item
  that cannot come, or a fetch that has not moved for idle_s, refuses its
  opens; stopping, or the reader failing, lets every held open go. Two
  real nodes: the helper is handed stand-ins and nothing is fetched by
  looking; opening one brings the copy into them; a copy without `tops`
  (an older 1.x), or with an item named as the fetch's folder, is promised
  as before; stand-ins being made are not swept by a paste starting
  meanwhile. Each key test failed with its fix taken out.
- **On the AIO** (Ubuntu 26.04, kernel 7.0.0-56, the source of 5ce4d98,
  nothing installed): the six suites as the person, 341 passed, 9 skipped
  (the 4 root-only tests, Tk with no display, Windows' clipboard), exit 0;
  the 4 real fanotify tests as root, through pkexec with the maintainer's
  password - a file and a folder held until their content is in, a real
  open starting the paste and waiting for it, this process's own opens let
  through and stopping letting the rest go: 4 passed in 2.35 s, exit 0, no
  file left owned by root. CI's containers have no CAP_SYS_ADMIN, so this
  is the only place they run. Still to see with both computers on 1.3: a
  real paste in Files.

## 2026-12-29 - a copy waits for the paste helper (step 2)

- **The tests, on the laptop** (Windows 10, Python 3.11): a copy offered
  with no helper up returns at once (under 0.1 s, ten times) and starts
  one helper, not one a tick; failed starts come further apart (0, 0.2,
  0.6, 1.4 s); a helper without the token is never taken, the copy goes
  on waiting; files with a helper that cannot start are not fetched, said
  once, and promised once one can (two real nodes); text waits and is
  promised at the third try, a newer copy - from over there or made here
  - takes its place, and with a helper that holds files only it is asked
  for then, of the computer that copied it; a kind the helper cannot hold
  starts no helper. Each of the nine failed with step 1's code. The
  older tests that took the first offer to start a helper now offer as
  the clipboard does, until it is up.
- paste, clip, paste_tk, signs, features: 285 passed, exit 0. paste and
  clip again with the Linux helper's kinds: all passed but the check of
  Windows' own (as it should).

## 2026-12-29 - game mode, phase 2b: Linux, held by hand

- **The tests, on the laptop** (Windows 10, Python 3.11; the Linux side
  with stand-ins for evdev and uinput): in game mode a Linux screen holds
  the pointer at once, and says so again each second; one the pointer
  comes to is held at the next tick (0.2 s); game mode off lets go, from
  where the hold began; a computer that can tell a game (Windows) holds
  nothing by itself; both ends together - the laptop's mouse sends its
  counts, however far, and stays on the AIO's screen until game mode goes
  off, then crosses again; the node takes the flag from its injector. Each
  failed without the change. The game mouse (relative only) is made once,
  in the background, and the capture refuses it (P6). game, inject,
  capture_linux, node, node_live, multi_live, signs, protocol: 414 passed,
  exit 0. Ruff clean.
- **A race in phase 1's three-computer test**, found running fifteen
  files at once with the clipboard change on top: the member's switch,
  made as it joined, before its link was up, never reached the hub. The
  test waits for the member's link now: 64 of 64 run eight at once (15 of
  32 failed before). The gap itself - a member counts the hub online a
  moment before its link can carry anything, so a switch or a Caps Lock
  made then is lost - is older than game mode; left for its own fix.
- **Not yet:** a real game on the AIO - it needs the build installed.

## 2026-12-29 - text and images at the paste, step 1, on the laptop

- **The real clipboard** (`test_paste_win.py`, Windows 10, the helper in a
  process of its own as it runs for real): a promise of text offers
  CF_UNICODETEXT and nothing of files or images - no Paste in a folder -
  and the history's three formats, DWORD 0. Read with `GetClipboardData`,
  as any program reads, it was asked for once and came - Bengali and an
  emoji whole - and read again it came without asking. An image promised
  came as its PNG, byte for byte, and as a 2 by 2 CF_DIB. A paste that
  failed gave nothing in under 5 s. 16 of 16.
- **Tk, read by itself** (`test_paste_tk.py`, on Windows' Tk): a promise
  of text lists UTF8_STRING and STRING and no file types; listing asked for
  nothing; a read asked once; turned to files, the text types went.
- **Seen on the laptop:** Nishro Link 1.2.2 installed and linked reads
  every copy at once - its read brings a promise as a paste would. The
  real test allows for that only when NishroLink.exe runs (LESSONS).
- **Found reading the change, before any push:** in a group of three, two
  computers' copies share a number (each counts its own from 1), and the
  second reused the first's promise - a paste could have got the wrong
  computer's text. Three tests, which failed (`assert 1 != 1`; handed to
  desktop-1, not the AIO; two answers' pieces mixed), pass now: a promise
  is known by who copied it and its number, an answer by its sender.
- The related suites (clip, paste, paste_win, paste_tk, signs, node,
  node_live, multi_live, agent, clip_win_files, service): 472 passed,
  exit 0. Ruff clean.
- **The laptop's whole suite** (Windows 10, Python 3.11): 3,101 passed,
  9 skipped, 1 failed - the new paste watchdog was not in
  `features.LOOPS`, which every loop that looks again must be. Listed;
  `test_features.py` 28 passed. Again on the pushed `cd36ec2`: 3,102
  passed, 9 skipped, exit 0, 12 min. CI 15 of 15.
- **No notice for files a paste brought:** four tests failed first (the
  tray said "Copying files", "Files are here", "Files did not arrive";
  `files_last` had no `paste`), then a fifth for files that could not
  come, which are still said. tray, paste, files_live, control_api, node:
  all passed. Ruff clean. CI 15 of 15.
- **Read again, one more found:** an answer was matched by its number
  alone whenever one paste waited with that number - so the AIO's image,
  come the old way (a helper that cannot hold images), went to the paste
  waiting for desktop-1's text of the same number. The test failed so;
  now an answer that says who sent it goes only to that computer's
  promise. clip, paste, signs, node, node_live, multi_live: 370 passed.
  The whole suite on `293a535`: 3,104 passed, 9 skipped, exit 0. CI 15 of
  15.
- **Not on Linux, from mutter's source:** GNOME's clipboard manager reads
  every copy as it is made (`owner_changed_cb`, text/plain and image/*),
  so a text promise there is brought at the copy. The Linux helper now
  offers files only; two tests fail with it as first pushed. paste_tk,
  paste, clip, signs, features: 276 passed. To be seen on the AIO: a probe
  that counts GNOME's reads of a copy (asked, not yet answered).
- **The AIO's memory with 1.2.2** (up 1 day 3 h, no restart): the
  service's whole unit 19.4 MiB (on 2026-12-25, 71.2 MiB at 16 h 42 min);
  the service 17.6 MB, the paste helper 8.3, the drag picture 11.4, the
  tray 13.9. The laptop at 6 h: service 25.7 MB, desk agent 15.5, tray
  18.6, paste helper 14.4 - as on 2026-12-01.
- **The whole suite on `b61debb`** (the laptop, Windows 10): 3,104
  passed, 9 skipped, 1 failed - `test_inject_win`'s real-pointer test,
  run while the laptop was in use, with a second screen just added
  (the pointer landed elsewhere; again alone, the same). Not this
  change's code; to run again with nobody at the laptop. CI 15 of 15.
- **On game mode** (moved onto it before the merge; only the notes
  clashed, both kept): the fifteen files the two touch - clip, paste,
  paste_tk, signs, node, node_live, multi_live, tray, features, game,
  files_live, control_api, inject, capture_linux, protocol - 847 passed,
  1 skipped, exit 0. Ruff clean.

## 2026-12-29 - game mode, phase 1, on the laptop

- **What a game reads** (`test_game_win_real.py`, the real Windows 10,
  with Nishro Link 1.2.2 running as installed): a hidden window registered
  for raw mouse input, as a game's is. The injector's movement for a game
  (`move_rel`) reached it exactly: (7,-3), (5,4), (-2,0), (0,-9), relative,
  carrying the test's mark. A placed pointer (`move_abs`, how another
  computer's mouse has always moved this one) reached it as no movement at
  all - one absolute event, from keeping the arrow drawn: why a game saw
  nothing. With `move_rel` put back to placing the pointer, the test fails
  (only `(23155, 56251)`, absolute). Positions while a game holds the
  pointer became (6,0), (4,0), (-3,0). The pointer shut in the primary
  screen less a pixel (`ClipCursor`) is seen as held. The pointer was put
  back after each.
- **For phase 2:** a low-level mouse hook that swallows a movement does
  not keep it from raw input - (7,-3), (5,4), (-2,0) all arrived, and the
  pointer did not move. The hook saw them after Windows' pointer speed:
  7 counts came as 6 pixels. (Injected movement; a real mouse's is to
  check by hand.)
- **Phase 2a, the capture against the real Windows** (no hook set: only
  its thread, its hidden window and raw input): asked for raw input, it
  had it, and sent exactly (7,-3), (5,4), (-2,0), (0,-9) for the test's
  movements; asked to stop, its thread ended with raw input given back.
  That test found `MSG.hWnd` written `hwnd`, which no stand-in could. The
  stand-in test fails without the change: the hook's (23,13) went along
  with the counts. Its whole suite: 3,133 passed, 10 skipped, exit 0,
  10 min 22 s. Phase 1's pull request: CI 15 of 15.
- **The laptop's whole suite** (`feat/game-mode`, before the real-Windows
  file was added): 3,120 passed, 10 skipped, exit 0, 12 min 24 s. Ruff
  clean.
- **Read again before the merge:** five bugs, each fixed with a test that
  failed first. Watching afresh after the pointer left was logged as a
  switch (a second sign could show). Game mode off mid-game: the computer
  with the game dropped the hold before saying where the pointer was, and
  the driving computer, forgetting it at once, sent positions from where
  the hold began. A computer that joined was told game mode only when on
  (a live three-computer test). On Linux a thread started in game mode
  kept its priority after. Then the whole suite: 3,132 passed, 10 skipped,
  exit 0.

## 2026-12-28 - 1.2.2 built, installed, published

- **The tests, on `release/1.2.2` (`fc74495`, #78):** the two new tests
  failed without their fixes (`'1.2.1 \n' != '1.2.1\n'` from the
  workflow's own title line; `file_list_text` with `as_uri` taken away).
  The laptop's whole suite (Windows 10, Python 3.11): 3,075 passed,
  9 skipped, exit 0, 12 min. The AIO, from a source copy of the same
  commit, no display (Python 3.14.4): 2,644 passed, 358 skipped, exit 0;
  the warnings went from 5 to 1, the `as_uri` ones gone (PyGObject's
  `GLib.unix_signal_add_full` left); `test_clip.py` with
  `-W error::DeprecationWarning`: 84 passed, 4 skipped (Windows' own).
  Against the installed 1.2.1 only `link/__init__.py` and `link/clip.py`
  differed. CI 15 of 15.
- **The build, from `main` (`7390cdf`, the same tree):** the Release
  workflow by hand, published nowhere. Both scanned clean, the setup
  version 1.2.2 with no mark of the web. The `.deb`: 147 entries, all
  root's, its 67 `.py` files `main`'s byte for byte; on the AIO (read
  only) the same paths as the installed 1.2.1 and exactly four files
  differ: `link/__init__.py`, `link/clip.py`, the Debian changelog and
  the metainfo.
- **Installed over 1.2.1**, with the maintainer's click and password:
  the laptop's setup, `/SILENT`, 22 s, the AIO connected again 7 s after
  the new service started; the AIO's `pkexec apt-get install` once,
  `dpkg --verify` silent, version 1.2.2, the laptop connected a second
  after the service started, one helper of each kind, nothing at warning
  or worse, `/var/crash` unchanged.
- **The tag `v1.2.2`** on `7390cdf`, on the maintainer's yes after the
  installs. Published: "Latest", the setup, the `.deb` and `SHA256SUMS`,
  which both match; both scan clean; the setup not signed. The `.deb`
  holds the same files as the AIO's, but for the build's time in its
  Debian changelog. **The title came out "Nishro Link 1.2.2"**, with no
  trailing space: the fix's first real run.

## 2026-12-27 (late night) - 1.2.1 built, installed, published

- **The build, from `main` (`59fbe6e`, #76):** the Release workflow by
  hand, published nowhere. Both scanned clean, the setup version 1.2.1
  with no mark of the web. The `.deb`: 147 entries, all root's, its 67
  `.py` files `main`'s byte for byte; on the AIO (read only) the same,
  and against the installed 1.2.0 exactly three files differ
  (`link/__init__.py`, `paste.py`, `window_host.py`), the diff as meant.
- **Installed over 1.2.0**, with the maintainer's click and password:
  - the laptop: the setup, `/SILENT`, 15 s; the service new, the AIO
    connected again a second later. (A first try timed out: the UAC
    prompt waited 2 minutes on the laptop's screen while the pointer was
    on the AIO, and the setup ended with code 2, nothing changed.)
  - the AIO: `pkexec apt-get install` once; `dpkg --verify` silent,
    version 1.2.1, the service new and never restarted, the tray again
    as the person, one paste helper and one picture process, the laptop
    connected in the second the service started, nothing at warning or
    worse.
- **The fix on the AIO, as the person:** `launch.py --paste-helper` with a
  port nothing listened on: one line, "the service that started this is
  not there any more ([Errno 111] Connection refused)", exit 1;
  `--list-windows` the same way: nothing printed, exit 2. `/var/crash`
  unchanged, no crash box (the maintainer, at the screen).
- **The tag `v1.2.1`** on `59fbe6e`, the maintainer's yes given before
  ("tag after installs"). Published: "Latest", the setup, the `.deb` and
  `SHA256SUMS`, which both match; both scan clean; the setup not signed.
  The `.deb` holds the same files as the AIO's, but for the build's time
  in its Debian changelog. The title came out with the trailing space
  again ("Nishro Link 1.2.1 ") and was put right by hand.

## 2026-12-27 (late) - a crash box on the AIO, read from its logs

- **Seen:** Ubuntu's box "The application Nishro Link has closed
  unexpectedly", with a traceback: the paste helper's
  `socket.create_connection` to loopback -> `ConnectionRefusedError`.
- **Read only, by the AIO's assistant, in three rounds:** the service had
  run unchanged since the 1.2.0 install (one PID, no restart, nothing in
  its journal). The helper had a port nobody listened on. It ran inside
  update-notifier-crash's own unit, the child of an `sh` left there:
  apport's **Relaunch** (`sh -c` + the report's command line), when a box
  was closed with it ticked. The box before was for a report from 11:23,
  when a paste helper on a build before 1.2.0 found no display at a
  logout (fixed in 1.2.0); it was never shown then, as the session was
  ending. Another program's crash, at 19:32, brought up the boxes. Its
  service had gone at 18:58, so the relaunched helper found nothing - a
  new crash, and the box the maintainer saw. The live helper and its
  `runuser` are in `nishro-link.service`'s cgroup: a service restart
  takes its helpers with it, so it cannot leave one dialling a dead port.
- **Fix (1.2.1):** `paste.helper_main` and `window_host._dial` end with one
  line when the service does not answer; their tests fail on 1.2.0 with
  the same `ConnectionRefusedError` (LESSONS, Linux at run time).

## 2026-12-27 (night) - 1.2.0 published

- **The final builds, from `main` (`5052b0e`):** the Release workflow
  by hand, published nowhere. Both scanned clean, the setup with no mark
  of the web. The `.deb`: 147 entries, all root's, its 67 `.py` files
  `main`'s byte for byte; on the AIO (read only) the same, and its
  metainfo dated 2026-12-27.
- **Installed on both**, with the maintainer's click and password:
  - the laptop: the setup at 18:56:51-18:57:00; the service waited out
    and new at 18:57:00, the AIO connected again at 18:57:05;
  - the AIO: `pkexec apt-get install --reinstall` once, 18:58:39-18:59:01;
    `dpkg --verify` silent, the service new and never restarted, the tray
    again as the person, one paste helper and one picture process, the
    laptop connected 1 s after the start, nothing at warning or worse.
- **The tag `v1.2.0`** on `5052b0e`, the maintainer's yes given before
  ("once both are installed and connected"). The Release workflow built
  from it and published: "Latest", not a pre-release, the setup, the
  `.deb` and `SHA256SUMS`; the notes are the CHANGELOG's entry. The
  title came out as "Nishro Link 1.2.0 " (the workflow's `print` of the
  version and an empty stage) and was put right by hand.
- **The published files:** both match `SHA256SUMS` and scan clean; the
  setup is not signed yet (no SignPath). The `.deb` holds the same files
  as the one the AIO installed, but for one line: the build's time in its
  Debian changelog. The setup, from the same commit, was installed on the
  laptop over the one before (19:08:12-19:08:30), the AIO connected
  again at 19:08:31. The AIO kept its install (the maintainer's choice).
- **The branches** of #47-#74 deleted on GitHub: `main` alone is left.

## 2026-12-27 (evening) - the last checks, by scripts; the stack merged

The maintainer's choice (2026-12-27): no more checks by hand. What was
left is checked by the test suites and by scripts, and the rest
(clicks, drags, file pastes, Lite mode, Win+L) was checked on the
earlier builds of 1.2.0. A script clicking on a signed-in desktop could
hit anything in the apps there.
- **No joystick (F8)**, on the AIO with #73's build (read only): one
  *Nishro Link Virtual Input*, `Handlers=sysrq kbd mouse1 event12 leds`,
  no `js`; no `/dev/input/js*`; udev: `ID_INPUT_MOUSE`, `ID_INPUT_KEY`,
  `ID_INPUT_KEYBOARD`, no joystick, touchscreen or tablet. The laptop's
  touchpad drove the AIO's pointer, clicks and keys that morning (F1),
  on a build with #65.
- **The whole suite, on both computers.** On the laptop (Windows 10,
  Python 3.11, with the real keyboard, pointer and clipboard; nobody
  using them): 3,065 passed, 9 skipped, 10 min. On the AIO, from a
  source copy of `982e105` (#73's head, the tree merged), with no
  display: 2,634 passed, 358 skipped (237 for no display, the rest
  Windows' or root's), 4 min. Five warnings, none ours to fail on:
  PyGObject's own `GLib.unix_signal_add_full`, and `clip.py`'s
  `PurePosixPath.as_uri()`, deprecated in Python 3.14 and to go in 3.19.
- **Caps Lock is one (F9), by two scripts on a shared schedule**, the
  pointer on the AIO, the AIO's mouse holding the baton:
  - the laptop: `keybd_event` (another program's press, which the desk
    agent reads by `GetKeyState`) at +5 s, +10 s, and twice 80 ms apart at
    +20 s; its own `GetKeyState` read every 25 ms;
  - the AIO: one more uinput device, named so that the service leaves
    it alone (another program's press there too), at +30 s, +35 s, and
    twice at +45 s; every Caps Lock light read every 25 ms.
  - **Both ways, every press followed**: the AIO's three lights (the
    real keyboard's, the service's device's, the check device's) together
    after the laptop's presses, and the laptop's state after the AIO's.
    The two clocks were within a second of each other, so each way is
    not timed alone: the two together, there and back, took 0.22 s and
    0.26 s.
  - **Pressed twice quickly**: from the laptop, no change on the AIO;
    from the AIO, the laptop on for 0.2 s, then off. Both ended as they
    began, and as they were before the run.
  - The AIO's journal for the run: nothing but runuser's lines.
  - Not seen: the AIO keyboard's own lamp while its keys go to the
    laptop (the pointer was on the AIO).
- **The stack merged**, with the maintainer's yes ("You merge them"):
  #69-#73 first squashed into one commit each, the same trees, CI 15 of
  15 on each. Then #73 down to #48 merged into their bases from the top
  with Rebase and merge, each checked first (its head the top's tree,
  its commits in order), and #47 into `main` after one green run. 27
  commits, one per feature.

## 2026-12-27 (afternoon) - F3-F7 on #73's build; a helper gone at once

With the laptop on the fifth build (`6406db8`) and the AIO on #73's
(`4fdefec`, installed with `--reinstall` over `6c87278`'s: `dpkg --verify`
clean; on the AIO's Python 3.14, `test_paste.py` and
`test_pointer_start.py` 101 passed, and with `6c87278`'s `paste.py` and
`node.py` the eight new tests named fail). The maintainer by eye, the
AIO's assistant reading its journal (read only).
- **A logout and a login again (F3): the sign at the pointer after a copy.**
  - The journal: the session logged out at 11:23:22; the new desktop's
    socket at 11:23:53.39, and a new helper started in the same second -
    by the desktop's start (the try then waiting was 30 s away); its
    sign's GTK process 5 s later. One of each; the old ones gone; the
    service the same, not restarted.
  - No pointer put this time, and the maintainer saw no jump: as the
    desktop started, the cursor was over on the laptop (the laptop's log:
    there from 11:23:50 to 11:24:13), and coming back puts it in place -
    as designed (`_pointer_in_step`).
  - **Found:** the try 2 s after the old helper went started one in the
    ending session. It said hello, then could not open its display
    (`couldn't connect to display ":0"`), and its traceback put twenty
    lines in the journal. Then, at the login screen, "the paste helper
    did not start", once. Its hello had set the wait back to 2 s: a
    helper that can never open its window would be started every few
    seconds, a traceback each time.
- **Two finds in a row (F4):** Locate Pointer `false`, before and after;
  the maintainer saw two ripples. The journal: four "find the pointer:
  showing it here" in 6 s (11:26:16, :18, :21, :22), no "could not be
  used here".
- **A second monitor (F5):** skipped - none to plug in.
- **The AIO's own address (F6):** Details shows its one address, nothing
  beside it.
- **A quiet journal (F7):** runuser's "session opened", per 5 minutes,
  read for 11:20-16:25: 10 in every idle window from 11:35 on (lowest 10,
  median 10); 12-24 while the computers were used; 56 in the window of the
  install and the login. The maintainer's five idle minutes (13:57 to
  14:02:30): 13. Before #52, about 100. At idle the service's journal has
  20 lines per 5 minutes: those openings and their closings.
- **The fix:** a helper that said hello and went within `UP_S` (60 s)
  counts as one that failed - its tries go on growing, and a failure is
  said once; one up longer had worked, and the next try is soon again.
  And a helper with no display says so in one line, not a traceback.
- **Tests, written first:** three. On `4fdefec` two fail: the tries after
  a helper gone at once came every 0.16 s (0.2, then 0.4, wanted), and
  the missing display raised. The third (a helper up a while is tried
  again soon) passes on both; with the reset taken out of the fix, it
  fails. With the fix: the subset of 2026-12-27 (morning) and the
  helper's own tests, 451 passed, 2 skipped. Ruff clean.

## 2026-12-27 (morning) - hand checks F1-F3 on the AIO; no sign after a logout

With the laptop on the fifth build (`6406db8`) and the AIO on #72's
(`6c87278`); the maintainer by eye, the AIO's assistant reading its
journal (read only).
- **The sign at the pointer (F1):** at the arrow's tail after the AIO's
  own mouse moved fast and slow all over the screen without crossing, and
  with the laptop's touchpad and keyboard driving it.
- **The pointer's start (F2):**
  - The laptop's Nishro Link quit, the AIO's quit and opened again: the
    journal's `the pointer put at 1728,972` 3 s after the service started
    (twice); the maintainer saw the jump once watching for it, to near the
    bottom right. No sign after a copy while nothing was connected - as
    the manual says (section 9); the check expected one, and RELEASING
    section 3 now opens the other computer's Nishro Link first. Once it was
    connected, a copy without crossing: the sign at the tail.
  - Both connected, the AIO's restarted: nothing jumped; the AIO's own
    mouse brought the pointer back in the middle of the screen, and a copy's
    sign was at the tail; crossing over from the laptop instead, the same.
- **A logout and a login (F3): no sign at all afterwards** - after a copy
  with the AIO's own mouse, and after coming over from the laptop.
  - The AIO's journal and processes: the service the same (same PID,
    not restarted), no `--paste-helper` or `--drag-picture` process since
    the logout, and no line about the helper going or starting. Texts
    were still copied both ways.
  - **The cause** (the code): the paste helper, which draws the sign on
    Linux, was started when signs or drags were set on, and again only for
    a drag's pad or files pasted from over there. It went with the old
    session, and nothing started another. The same after a boot, from the
    code: the service starts before anyone has logged in, the helper
    cannot, and nothing tried again.
  - Also seen: the pointer put 4 s after the new desktop's socket, where
    the check expected about half a second. The monitors are asked first
    (xrandr in the new desktop). Measured before (2026-12-24,
    afternoon), GNOME's shell was ready 4.3 s after its socket, so the put
    still came before the desktop was drawn. To watch at the next login.
- **The fix:** a helper kept up that goes is started again - after
  `REVIVE_S` (2 s), and while none can start each wait twice the last, up
  to `REVIVE_MAX_S` (5 min), a failure said once. When a person's desktop
  starts (the moment the pointer is put in step) the node tells the broker,
  which starts one at once, replacing a try waiting minutes away. A helper
  let go of because nothing needs it, or a broker stopped, starts nothing.
- **Tests, written first:** nine. On `4eb08d9` eight fail, each on what
  it checks or on the missing call (the ninth, that a desktop already
  there or ending asks nothing, passes on both). Each part of the fix
  taken out once, eight in all, every one caught. With the fix:
  `test_paste.py` and `test_pointer_start.py` 101 passed; with the capture,
  pointer, monitor, Caps Lock, live-node, package, feature, sign and GTK
  tests, 439 passed, 2 skipped. Ruff clean.

## 2026-12-26 (night) - the devices given back at once

- **The maintainer's choice:** fix the ~50 ms after a return (below,
  "Found on the way").
- **On the AIO** (read only, from sysfs): the devices are opened, and
  let go, in the order of their names. Four of them came before the
  mouse: the keyboard, its media keys, its second keyboard and its own
  mouse. Each let-go waits out two RCU grace periods after handing its
  device back.
- **Read in python-evdev 1.9.3's source** (input.c, `ioctl_EVIOCGRAB`):
  the call keeps Python's lock while the kernel waits. Threads making
  that call would still go one at a time, and every other thread with
  them.
- **The fix:** each let-go on its own thread, so that their waits
  overlap. The call goes through `fcntl.ioctl(fd, EVIOCGRAB, 0)`, which
  lets go of the lock, with python-evdev's call where that fails. The
  reading thread waits for the longest one, at most 0.5 s (P1). Each
  device is still timed at the start of its own call.
- **Tests, written first, each failed on the code as it was:**
  - three let-gos that each wait until all have begun: none came back;
  - a let-go stuck in the kernel held the reading thread 2.25 s;
  - the call made through fcntl: there was no such call.
  With the fix: `test_capture_linux.py` 71 passed; with the pointer,
  sign, Caps Lock, monitor, live-node, feature and package tests, 365
  passed, 1 skipped. Ruff clean.
- **CI** 15 of 15 on `6c87278`. Its builds made by the Release workflow
  by hand, published nowhere; the `.deb` checked here (its 67 `.py`
  files the branch's, byte for byte; 147 entries, all root's) and
  scanned clean.
- **On the AIO** (2026-12-27, morning): the `.deb` checked there, read
  only - only `capture_linux.py` and the package's changelog differ from
  the build installed before (`d8ab1bf`). From the source: 71 passed;
  with `d8ab1bf`'s `capture_linux.py`, exactly the three new tests
  failed. Installed with the maintainer's yes (`apt-get install
  --reinstall`): exit 0, `dpkg --verify` clean, the service up again at
  once and connected to the laptop, no error in the journal.
- **The probe again**, with the maintainer making six copies after six
  returns through the AIO's right edge:
  - **every sign at its place, (+0, +0), six of six** - y too. With
    `b69c9fc`'s build, the day before: 20 to 140 px to the right.
  - **the first move of the pointer 5 to 7 ms after each put** (6, 6, 7,
    5, 7, 5 ms) - one frame. Before: 52 and 55 ms.
  - The maintainer, by eye: the sign in its right place.
  - The mouse's own record (libinput) was not made: after the AIO's
    restart its devices had other numbers, and the one read was not the
    mouse. Not needed: a sign at (+0, +0) is the count and the desktop
    agreeing.

## 2026-12-26 (evening) - the Linux pointer still off after a return

- **Reported** with the build of the fix below (b69c9fc) installed on the
  AIO: the sign after a copy further right of the pointer than before.
- **Measured** on the AIO, read only: the probe again, and the mouse's
  own frames as libinput reads them (`libinput record`, the mouse alone,
  with the maintainer's yes), 1,525 frames over 34 s.
  - The desktop moves the pointer exactly as libinput says: from rest to
    rest within 1 px in 16 bursts of 19.
  - `pointer_accel.py` replayed on libinput's own counts follows libinput
    within 2.0 px over the whole recording, the worst frame 0.65 px. The
    acceleration is not the cause.
  - The shift is made at each return and stays the same until the next:
    +125 px (and -8 down) in one stay, about +24 after the next return.
    The pointer left the AIO's right edge while the real pointer was
    still 122 px, then 24 px, short of it - the count was at the edge.
  - After each return, libinput saw no frame for 52 and 55 ms after the
    pointer was put, while the mouse was moving fast the whole time.
- **The cause** (the code and the kernel): Node puts the pointer and lets
  the devices go one by one, in the order of their names. Letting go
  (EVIOCGRAB with 0) hands the device back first and then waits out two
  RCU grace periods before the call returns. The waits of the devices
  let go before the mouse are the likely reason the desktop got it about
  50 ms after the put (the order was not read on the AIO). The let-go was
  timed after the mouse's own call, so the frames made during its wait -
  the desktop's, which moved the pointer by them - were taken for ours
  and not counted. About +22 px for one frame after the first return,
  which fits the 24.
- **The fix:** a let-go is timed just before its call. A grab is left as
  it was: it does not wait, and takes effect at the end of its call.
- **Test, written first:** a let-go whose call takes 20 ms, and frames
  made in it - failed on the code as it was (the count stayed at 1900
  where it should be 1860), passes with the fix.
  `test_capture_linux.py`, `test_pointer_accel.py` and
  `test_node_live.py`: 158 passed.
- **Found on the way** (fixed the same night, above): the ~50 ms after a
  return while the other devices are let go. The mouse is still taken
  then, so its movement goes nowhere (the pointer stands still), and a
  key pressed then is lost (the cursor is home, so it is not sent on, and
  the keyboard is not yet the desktop's). Letting the mouse go first would
  have shortened the first and lengthened the second.

## 2026-12-26 (afternoon) - the Linux pointer 103 px off after a return

- **Reported** by the maintainer's hand checks: on the AIO the sign after
  a copy stood under the pointer, or past it - on the laptop, at the
  arrow's tail.
- **Measured** with a probe on the AIO (`nl_sign_probe.py`, not
  committed): a full-screen Tk window of words, where Xwayland knows
  the real pointer exactly; at each sign it read the sign window
  (xwininfo) and the pointer. Five copies, made with the AIO's own mouse
  over 17 s and more than 1,000 px of travel, 3 s after the pointer
  came back from the laptop: every sign off its place (pointer + 14,
  20) by (+103, 0), (+103, 0), (+103, 0), (+103, 0), (+102, 0). A fixed
  shift, not a drift: made once, at the return.
- **The cause** (the code): the count that brings the pointer home is
  read while the mouse is grabbed. On that same thread Node puts the
  pointer where it came in (`note_injected`) and lets the mouse go - in
  the middle of the frame. The frame's end, and the frames queued behind
  it, all made while grabbed and so never the desktop's, were then
  counted as the desktop's. The replay of 2026-12-24 put the pointer
  before the first frame after it, as the journal suggested, and so
  never met this.
- **The fix:** each grab and let-go timed on the clock the kernel stamps
  a reader's events with (the wall clock, evdev's default); a frame
  belongs to whoever had the device when it was made, by its
  SYN_REPORT's time. Stamped more than a second before a change - longer
  than anything can wait unread, or another clock - it goes by the
  device as it is now, as before.
- **Tests, written first:** three failed on the old code - the frame
  that brings the pointer home moved it 40 px past where it was put;
  ten frames made before the let-go and read after moved it 200; frames
  the desktop saw before a grab were kept from the acceleration (17.33
  px where libinput moves 20). Each of the two timings taken out once:
  its test fails. A fourth for another clock: fails with the rule
  unbounded. `test_capture_linux.py` 66 passed; with the pointer, sign,
  Caps Lock, monitor, live-node, feature and package tests, 360 passed,
  1 skipped.
- **On the AIO** (read only, headless): neither the installed
  python3-evdev 1.9.3 nor Nishro Link asks for another clock
  (EVIOCSCLOCKID: no line in either), so our events come on the
  kernel's default, the wall clock. `test_capture_linux.py` 66 passed
  and `test_pointer_accel.py` 42 passed on its Python 3.14; with the old
  `capture_linux.py` put back, the three failed.
- **From the AIO's review:** only each device's last change was kept, so
  after a bounce - over the edge and back twice in a second - a frame
  read after the last change was judged by it alone. Now the last four
  are kept, and a frame goes by the one it was made under: a new test
  of a bounce failed with only the last kept, and passes. 109 passed
  with `test_pointer_accel.py`.

## 2026-12-26 (afternoon) - GTK's tests on Python 3.14

- **On the AIO** (Python 3.14, PyGObject 3.56, a private Xvfb, plain
  pytest): every test of `test_dragpic_gtk.py` failed as it was. Its
  filter made each "is deprecated" warning an error, and PyGObject's
  own event glue (`gi.events`) touches asyncio calls deprecated in 3.14
  at every `Gtk.main_iteration_do`.
- **The filter now covers this file and `link`** alone, where the calls
  it is for are made. On the AIO: 8 passed; the warnings left, 240, all
  from `gi` (`gi.events` twice over, and `GLib.unix_signal_add_full` at
  collection), none from `link` or the test.
- **The gate still shuts:** `Sign._opacity` put back to the deprecated
  `self.window.set_opacity(value)` fails
  `test_the_sign_stands_at_the_arrows_tail_comes_in_and_goes` with
  `DeprecationWarning: Gtk.Window.set_opacity is deprecated`. GTK warns
  of a call once a process, so in a whole-file run only the first test
  to make it fails; each of the four sign tests run alone fails the same
  way.
- On the laptop, the filter's regex against warnings raised from
  stand-in modules: `link`, `link.dragpic_gtk` and the test file fail,
  `gi`, `gi.events`, `asyncio` and `linkage` do not; another message
  does not.

## 2026-12-26 (afternoon) - on Linux, every sign as long as the longest

- **Reported** by the maintainer from the AIO's hand checks: *Copied*
  near the arrow's tail, "but not that near". The AIO's assistant read
  the sign window (xwininfo) at each copy: 258x26 every time, since the
  long *Pasted from* sign the evening before - where *Copied* alone is
  88 wide.
- **Measured** by the AIO's assistant, the installed `dragpic_gtk.py` in
  a private Xvfb (GTK 3.24): Copied 84, Pasted from ... 239, then
  Copied 239 and Cut 239 - the window and its dark box keep the biggest
  size, while `signs.place()` was given the word's own width. A GTK
  window grows to what it holds but never shrinks back.
- **The fix:** `Sign.show` resizes the window to the size it was placed
  by. The new test, in the same private Xvfb: fails without the one
  line, `(321, 27) == (84, 27)`, and passes with it; the file's other
  seven pass.
- **Seen beside it:** on the AIO's Python 3.14 with PyGObject 3.56 all
  of `test_dragpic_gtk.py` fails as it is: GTK's event glue (`gi.events`)
  touches asyncio calls deprecated in 3.14, and the file turns every
  "is deprecated" warning into an error. CI's older Pythons do not meet
  it. The run above went through a wrapper that let only that glue's
  warnings pass.

## 2026-12-25 (evening) - a paste test's race (#68)

- **#67's CI: 14 of 15** on 6e001cf, notes only. In the Windows, Python
  3.11 job, `test_the_sign_goes_to_the_helper_when_it_is_up_and_never_waits_for_one`
  raised `IndexError`: its list of stand-in helpers was still empty
  after `broker.ready()`. The stand-in says hello inside its
  constructor, and the tests' `launch()` listed it only after the
  constructor had returned; the broker can hear the hello in between.
- **Made certain:** with the stand-in held 0.3 s after its hello (a
  pytest plugin, not committed), three tests failed every time - that
  one, `test_a_helper_kept_up_stays_and_one_not_kept_goes` and
  `test_the_pad_starts_a_helper_that_could_not_start_before`. The file's
  other 61 passed: they start the helper and wait for it in one call.
- **Fixed in the tests alone:** `FakeHelper(..., listed=...)` puts it in
  its test's list before it connects, and every `launch()` uses it. 64
  of 64 with the stand-in held, and 64 of 64 as normal; Ruff clean;
  Python 3.8 parses it.
- The program is unchanged: its broker uses only the channel it heard
  the hello on, and `_proc` only to see that `launch()` gave one.

## 2026-12-25 (evening) - the fifth builds installed on both

- **The laptop**, with the maintainer at the screen: the setup of
  6406db8 (the sha256 as built, no mark of the web; the Wi-Fi a Private
  network) over the build of 5c8596a. The prompt answered in 15 s, the
  wizard through, 17:05-17:06.
  - The old service stopped at 17:06:14 and let the AIO go; the new one,
    the desk agent and the tray started at 17:06:31.
  - The AIO connected again at 17:06:37, the password checked both ways.
  - Windows lists 1.2.0, installed 2026-12-25. `install.log`: all 0 but
    the old firewall rule's removal (1: none to remove), as before.
- **The AIO**, with the maintainer's yes and password there: `pkexec
  apt-get install --reinstall` of the checked `.deb`, once,
  17:11:18-17:11:38.
  - `dpkg --verify` silent. The service new, never restarted, nothing
    at warning or worse in its journal; the tray again, a new process, as
    the person; the X.Org file in its new folder.
  - **No joystick** (RELEASING section 3): the device's handlers are
    `sysrq kbd mouse2 event13 leds` - `leds` for the lights it declares,
    no `js` - and `/dev/input/js0` is gone. udev: `ID_INPUT_MOUSE`,
    `_KEY` and `_KEYBOARD` only.
  - **Its lights** (#66): Caps Lock and Num Lock both off, as the
    desktop's and the keyboard's.
  - The laptop connected again one second after the new service started.
  - **The session's short `runuser` logins** (#52): about 20 a minute
    with the build before; now one every 30 s once started, as RELEASING
    section 3 expects (about 10 in five minutes).
  - Memory 16 s after the start: the unit 68.3 MB; resident, the service
    43.9 MB, the tray 61.2, the paste helper 33.0, the drag picture's
    helper 57.1. The old unit ended with 50 min 57 s of CPU in 18 h 29
    min, and a 75.5 MB peak.

## 2026-12-25 (late afternoon) - #66 on the AIO: the desktop sets the virtual device's lights

- **From a source copy of 6406db8** (#66), with the build of 5c8596a
  installed and running there, untouched throughout.
- **Read-only first.** The tests of Caps Lock, the capture, the injector,
  Bangla typing, the protocol, the node, the live links and the agent,
  headless: 392 passed, 7 skipped (Windows only). Among them: the Linux
  device's lights and press, and three computers keeping one Caps Lock
  over real links. The desktop has one input source and no XKB options,
  so Caps Lock is Caps Lock. Of the input devices only the physical
  keyboard has lights; the installed build's device declares none, as
  before #66.
- **Live, once, with the maintainer's yes there** (`aio_caps_check.py`,
  16:51:04-16:51:07, as the person, no root). It waited for the pointer
  on the AIO's screen, the keyboard not held and no input for 10 s. It
  made a second device with #66's `LinuxInjector`, relative, and named so
  that the service leaves it alone.
  - It declares Num Lock and Caps Lock, and the kernel gives it both
    lights. None lit: the desktop's were both off.
  - One press through the keeper: it reads "cannot tell" at once (the
    press on its way). Its own light is on within about 5 ms (the check
    looks every 5 ms); then it reads on, and the physical keyboard's
    light is on too.
  - And back the same way: off within about 5 ms, both lights off.
  - After: the check device gone, Caps Lock off, the service the same
    process, never restarted.
- **So GNOME's compositor sets a virtual device's lights**, and every
  keyboard's, from a press made through it: the reading #66 counts on,
  far inside the keeper's half second (`SETTLE_S`).
- **Not seen:** a device made while a light is on (both were off).
  Mutter's source sets a device's lights as it takes it
  (`meta_seat_impl_take_device` calls the same sync), so the reading is
  right from the start. Nor a held keyboard's lamps (`show_lights`): by
  hand, with the build installed (RELEASING section 3).
- The pointer crossed between the screens around the run. The AIO held
  the baton throughout, so its own mouse drove (one epoch in the laptop's
  log). Both presses landed before its keyboard was held: the physical
  keyboard's light followed both.

## 2026-12-25 (late afternoon) - the fifth `.deb` checked on the AIO

- **Read-only, nothing installed**, against the build installed there (of
  5c8596a) and a source copy of 6406db8:
  - Fetched into a new folder: 569,232 bytes, the sha256 as built.
  - Control: the same but Installed-Size, 1599 -> 1646.
  - 147 entries against 144: the X.Org file and its two folders added,
    nothing gone. All root:root, 101 files and 46 folders, no links or
    special files.
  - Every md5sum right. The maintainer scripts byte for byte the
    installed ones. 20 md5sums lines differ, exactly those expected: 18
    `link/*.py`, the changelog and the X.Org file.
  - Its 66 `link/*.py`, `launch.py` and the X.Org file byte for byte the
    source copy's.
- **Seen there:** `/usr/share/X11/xorg.conf.d/` does not exist on the AIO
  (no X.Org server), so the install makes it, the package's own.

## 2026-12-25 (late afternoon) - #65 live on the AIO: no joystick

- **From a source copy of 9467d8e** (#65), with the maintainer's yes there
  (15:23:58-15:24:06): one absolute device made with that code's
  `LinuxInjector`, read by `libinput debug-events` while the tool held it.
  The script plays nothing unless a grab of its own is refused, so nothing
  reached the desktop.
  - **The new device:** handlers `sysrq kbd mouse3 event14` - no `js`.
    udev: `ID_INPUT`, `_MOUSE`, `_KEY` and `_KEYBOARD`, and no `_JOYSTICK`,
    `_TOUCHPAD`, `_TABLET` or `_TOUCHSCREEN`. Its key mask has one word
    more than the installed device's: `BTN_TOUCH`.
  - **libinput:** `cap:kp left scroll-nat calib`, the installed device's
    line. Absolute moves 0/0 (twice: the one-step nudge), 50/50,
    99.95/99.91 and 25/25 per cent; left, right, middle, back and forward
    pressed and released; the wheel -120, +120, then across +120; `KEY_A`;
    Ctrl, a left click, Ctrl let go - in that order. No touch event.
  - After: the device gone, the service's alone left; the service
    untouched.
- **The installed device** (the build of 5c8596a): `js0` among its
  handlers, as before #65 - until the package is updated.
- **No X.Org input driver on the AIO** (neither `xserver-xorg-input-evdev`
  nor `-libinput`): GNOME on Wayland, so #65's X.Org file is unused there.
- **Tests from that source there:** `test_inject.py`, `test_build_deb.py`,
  `test_ports.py` and `test_ci.py`, 71 passed, 4 skipped (Windows only).
- **Memory, the installed service at 16 h 42 min:** the unit 71.2 MiB
  (MemoryCurrent), peak 75.6 MiB, no swap. Resident: the service 43.1 MB,
  the tray 61.1 MB, the paste helper 32.7 MB, flat since the first hours.
  The drag picture's helper stepped once in the night, 56.6 -> 70.2 MB
  (24.7 MB of it its own, the rest shared libraries), flat since; it used
  no CPU second in the 16 h. The old units at 14 h had up to 50 MB in
  swap.

## 2026-12-25 (afternoon, later) - 1.2.0's builds made a fifth time, of the stack's top

- **The Release workflow by hand** on `feat/caps-lock-everywhere` at
  6406db8 (#47-#66 on 5c8596a; run 51746943921, 13:24 BST): windows and
  linux built, publish skipped - no tag, nothing published.
  - `NishroLink-Setup-1.2.0.exe`: 14,306,332 bytes, sha256
    `fdf4f4842a07423b5046c0e5620c71fc3a83c0575d816fa89757411bd63d3f54`,
    version 1.2.0, not code-signed.
  - `nishro-link_1.2.0_all.deb`: 569,232 bytes, sha256
    `f9452fb26258193327846e3f5bfc4ab716f7d16af58d8aafe93f9ab3500fda46`.
  - Windows Defender (signatures 1.467.162.0): no threats in either.
  - The `.deb`, read on the laptop: its 67 Python files (`link/*.py` and
    `launch.py`) byte for byte 6406db8's stored blobs; 147 entries, all
    root:root, files and folders only; `60-nishro-link.conf` in
    `/usr/share/X11/xorg.conf.d/` (#65). Against 94155ea's: agent, bangla,
    capture_linux, discovery, dragpic_gtk, inject, keymap, nishro_link,
    node, protocol, ui_kit, ui_tk, window_host, window_service and winmove
    changed, with the X.Org file, the changelog's build time and
    Installed-Size (1608 -> 1646).
- #66 was amended after, for DESIGN.md's wording alone (`b36e20b`: Windows'
  desk agent reads Caps Lock four times a second, not five), and neither
  build holds DESIGN.md: they are still the branch's code.
- Not installed yet: the AIO's checks of #65 and #66 come first, and a fix
  after them would mean new builds. The AIO is asked to check this `.deb`
  too, read-only, against the one installed there and the source.

## 2026-12-25 (afternoon) - Caps Lock one for every computer (#66)

- **What Linux does with the lights**, from each one's code: Mutter sets
  Caps Lock and Num Lock on every keyboard it takes, a new one too
  (`meta_seat_impl_take_device` -> `meta_seat_impl_sync_leds_in_impl`), so
  a virtual device that declares `EV_LED` has the desktop's own lights,
  read with `EVIOCGLED` (python-evdev's `leds()`; its UInput declares
  them with `UI_SET_LEDBIT`). While a device is held (`EVIOCGRAB`), the
  kernel takes lights only from the holder (`input_inject_event`), so a
  keyboard held for another computer kept what it showed when taken. The
  kernel names a keyboard's lights `inputN::capslock` (`input-leds.c`),
  the fallback when the device cannot be read. udev's `input_id` and
  X.Org's old evdev driver use no lights.
- **A trap found on paper, writing the design notes:** a press made to
  match is not seen for a moment, and the keeper made no second press on
  top of it. Caps Lock pressed on the laptop by mistake and at once again,
  the hub's two words reaching the AIO together (Wi-Fi power saving
  bunches them): the AIO pressed once, ended on, and its reading then told
  everyone - every computer on. And a press landing between two words was
  read as the AIO's own change, two words more. Now the presses on their
  way are counted, an ask that undoes one is a second press, and the
  reading is "cannot tell" until they land. The four tests for it fail on
  the code before (with the heartbeat reading the raw state, as it did):
  every computer on, two `capsnow` too many, no second press.
- **And Bangla typing** counted Caps Lock presses itself, which no longer
  sees them all: it is told each reading (`Composer.caps_is`).
- **Tests:** `test_caps_lock.py`, 45 - the group on paper (with real
  keepers where presses land late), the keeper, each system's reading and
  press, the desk agent, three live nodes, the lamps of a held keyboard;
  one more each in `test_bangla.py` and `test_capture_linux.py`, and
  `test_protocol.py`'s baton test holds that `toggles` is gone. Broken one
  at a time on purpose, on the final code, each caught: 17
  in the group's rules, the readings and the device; 13 in the keeper's
  count, its reading, both injectors' wiring and Bangla; 7 in the lamps.
- **On the laptop:** 18 suites (the Caps Lock, agent, node, live, inject,
  protocol, Linux fakes, capture, Bangla and arrangement tests) - 599
  passed, 1 skipped (Linux's light names: a colon in a file name);
  `test_build_deb` 26 passed; Ruff clean; the 16 changed files parse as
  Python 3.8. No window or clipboard test: the laptop was in use.
- **CI:** 15 of 15 on 6406db8, and again on b36e20b - the same commit with
  DESIGN.md's wording amended (Windows' desk agent reads Caps Lock four
  times a second, not five).
- **Still to see:** on the laptop, that `GetKeyState` in the desk agent
  follows a Caps Lock pressed in another program (RELEASING's Caps Lock
  item); on the AIO, the virtual device's lights
  (`/sys/class/leds/inputN::capslock` for it) and a press made there -
  asked of the AIO's assistant - and a held keyboard's lamps, in
  RELEASING's Caps Lock check.

## 2026-12-25 (noon) - #65: the Linux virtual pointer no joystick

- **What Linux makes of the device**, from each reader's code: the
  kernel's joystick driver (`joydev_match`) gave the absolute device a
  joystick node - it has an X axis, and more than a plain absolute
  mouse's three buttons; udev (`input_id`) calls it a mouse, a keyboard
  and keys; X.Org's old evdev driver (`EvdevProbe`) a touchscreen, put
  where it is sent. With `BTN_TOUCH` declared: no joystick node; udev's
  names the same, a mouse button coming before touch in its rules;
  libinput, Mutter, SDL and the kernel's mouse driver read it as before;
  X.Org's old evdev driver a touchpad, moved by distances unless told
  `"Mode" "Absolute"` ("The default value for touchpads is relative",
  its manual).
- **The change:** `BTN_TOUCH` declared in absolute mode, never sent. The
  `.deb` ships `/usr/share/X11/xorg.conf.d/60-nishro-link.conf`, `"Mode"
  "Absolute"` for this device alone; from source, `docs/install-linux.md`
  says how to add it. RELEASING's Linux checks gain one: no `js` in the
  device's handlers, and udev's names.
- **Tests:** the three readings modelled in `test_inject.py`, checked on
  six devices whose readings are known (QEMU's tablet, a gamepad, a
  touchscreen, a touchpad, a mouse, a keyboard); the device, absolute
  and relative, has no joystick node and udev's names as before; X.Org's
  old evdev driver takes it for a touchpad; the package ships the setting
  for exactly the device's name, naming no driver. The three new ones
  fail on the code before. Two other tests' fakes of evdev gained
  `BTN_TOUCH`.
- **On the laptop:** `test_inject`, `test_build_deb`, the Linux tests on
  fakes (moves count, monitors, driven repeats, capture) and
  `test_release_build` - 194 passed; Ruff clean. CI, and the AIO's check
  of the device itself, to come.
- **CI:** 15 of 15 on `9467d8e`, as on #64's head below it (`414fa9f`).
  The AIO's check: asked, no answer yet.

## 2026-12-25 (late morning) - #64 again: the page's scroll bar

- **#64 on CI (bcfd7d5):** 10 of 15 again; all five Linux test jobs
  failed, on `test_the_status_card_is_one_width_whatever_it_says`: the
  card 388 px with short values, 382 with values long enough to wrap.
- **Why:** the cards took their widths from their row, and the row loses
  the scroll bar's width when the page grows past the window - here,
  with what Status said. On DejaVu Sans the card is held to what the row
  gives it, so it narrowed with the row. The laptop could not show it:
  at its default window the page has its bar whatever Status says (page
  540 px, canvas 534). Reproduced here with the values' column as wide as
  DejaVu makes it, side by side at 1040 px: 388 and 382, CI's numbers -
  the theme's bar is 12 px, and Status had half of it.
- **The change:** the cards are laid out for the page's width with the
  bar, shown or not (`Scroll.steady_width`), fitted as the page changes
  size rather than the row. Without the bar, Control has its width to
  spare. On the laptop's default window nothing changes: the bar is
  always there.
- **Tests:** new, a page made taller brings the bar and the cards stay
  the same, side by side and one above the other - it fails on the code
  before (216 against 210 px). The half-row test no longer needs its
  20 px of slack (the bar's doing), and it and the side-by-side test take
  half the row as the code does.
- **Breaks:** the code before (the row's width, fitted on the row's
  `<Configure>`) is caught by the new test; the row's width fitted on the
  page's `<Configure>` - the row not yet resized when the page is - by
  four tests.
- **On the laptop:** the window tests - `test_ui_tk` and the device,
  help, pairing and theme pages' - 196 passed (11 min 18 s); Ruff clean.
- **The pictures,** made again with the laptop idle 3.8 h: the manual's
  Home ones and the README's overview came out byte for byte as they
  were; the rest differed by the usual time, hover or caret, and were left.

## 2026-12-25 (morning) - #64 on Linux's fonts: the cards' widths from the window

- **#64 on CI (a3d0166):** 10 of 15. Windows, lint, the package and the
  five install jobs passed; all five Linux test jobs failed, on one test:
  `test_control_and_status_both_fit_on_the_narrowest_window_that_has_them`,
  "at 980 px: Control 387 of 387, Status 329 of 446". CI's Linux font is
  DejaVu Sans, a quarter wider than Segoe UI: the Status card, one width
  since #64, needs 446 px there (354 on the laptop), and side by side came
  from a fixed 780 px of page, so the card packed second was cut off at
  its edge - by 57 px on the window most people open (1040 px).
- **The change:** both cards take their widths from the window alone
  (`_fit_overview`, on the row's own `<Configure>`). Side by side from
  780 px as before, and only while Control has room for its buttons and
  Status for half its values' column. Status packed first, at its full
  width up to half the row - narrower, its values wrap sooner, in a
  column still of one width. Control the rest: its name and the line
  under it one line each, cut short with "…" (`_cut`) where the card is
  narrower - wrapped, they made it taller as the pointer moved. Each (i)
  back just after its value, in room kept for it in the values' column:
  in a column of its own at the card's edge it stood far from a short
  value ("Encrypted", then 140 px of nothing). The fixed parts come from
  the labels' and buttons' own sizes - a frame's is 1 until it is laid
  out (measured).
- **On Windows' fonts the look is as before:** Status 354 px, Control the
  rest; the half-the-row limit starts below 720 px of row. Measured with
  the laptop idle and its screen off - everything about 2.5 times slower
  than in the early morning, alike for each version: a device coming or
  going 130.9 ms before #64, 37.9 with its first version, 38.0 now; the
  pointer moving 21.1 / 17.6 / 16.8 ms.
- **Tests:** at every width from 1400 to 560 px, a 32-character name
  driving, neither card cut off, and side by side Control never the
  narrower; with a values' column as much wider than half the row as
  DejaVu makes it, Status takes half and keeps one width whatever it
  says; side by side only while each has its least; Control's lines fit
  at three sizes, one line each, a short name never cut, the card's
  height the same; `_cut` keeps the most that fits. One test changed: the
  line under Control's name no longer wraps to the window - it is cut to
  fit - so the window's other wrapped labels are checked in its place.
- **Breaks** (the laptop, Windows' fonts, real windows): 15 of 16 caught -
  values sized to their words, no room for a value's border, no room
  kept for a hint, wrapped past the column, a hint never taken away or
  never shown again, Control's lines never cut, Status not held to half
  the row, side by side from a fixed width only, the pill or either
  card's padding not counted, values not wrapped narrower, the values'
  column not narrowed, a cut measured without the label's edge. Missed:
  Status packed second - with Control's lines fitted, the order changes
  nothing that can be measured; it guards the moment before a fit. A
  first run had missed four, all needing wider fonts than the laptop's;
  the half-the-row test, made for them, catches three.
- **On the laptop:** the window tests - `test_ui_tk` and the device,
  help, pairing and theme pages' - 195 passed (9 min 54 s); Ruff clean.
- **The pictures,** with the laptop idle 2.6-3 h (the maintainer's
  rule): the manual's Home ones made again - home, spotlight, narrow,
  sharing off, the four banners - and the README's overview. The
  others differed only by a time, a pointer's hover, a caret or a
  spinner, and were left as they were.

## 2026-12-25 (early morning) - the Home page steady as the status changes (#64)

- **#63 on CI:** 15 of 15 (fe6b7bd).
- **Measured on the laptop**, idle (Tk's `update()` after `_render`, the
  window 1040 x 648, the median of 16-20 changes): the 50 ms a device
  coming online cost the open Home page were not the arrangement's two
  canvases drawn afresh (2 ms, where counting the calls a look made had
  pointed), nor the root's `<Configure>` handler, run for every widget
  (13 calls a change, 0.7 ms). One Status value changed cost 40 ms, even
  to words of as many letters, and its (i) taken away 38: the card was as
  wide as its widest value, and its width moved the Control card and
  every widget in both - 0.65 of 0.67 s inside Tk, by the profiler. The
  Control row cost 3 ms only because Connection was the wider. In a card
  of one width a value changes in 0.2 ms.
- **The change:** the rows a grid; the values a column 26 of their font's
  "0" wide (182 px), wrapped in it, the column sized in pixels with the
  label's own edge; the hints a column kept for them (`grid_remove`). The
  first version gave the labels a width in characters, and Tk counts a
  character of that font as 8 px where its "0" measures 7: a 380 px card
  where 354 was meant, found measuring it in a window never shown.
- **Before -> after:** a device coming or going 53.3 -> 13.6 ms; the
  pointer moving to the other computer 8.7 -> 5.6; a member losing its
  hub 66.6 -> 28.4; a member refused, its value on two lines, 122.4 ->
  95.0 - the card taller, so what is under it moves, once as that state
  starts and once as it ends. The card 354 px (288 in the same state
  before); at the narrowest window that sets the cards side by side,
  Control keeps its 349 px for a 17-character name, with 13 to spare.
- **Tests:** the card one width whatever it says - empty to three lines,
  a 32-character name filling the column, every (i) shown or none, each
  only with a hint; through the real status - a device online, the
  pointer away, sharing off, a member refused, a hub with a long name not
  letting it in - neither card moves on a wide window; and at the
  narrowest window that has them side by side, both get the width they
  ask for. The first two fail on the code before (the card 252-386 px,
  Control 350-484).
- **Breaks:** the first version's, 6 of 6 caught by the window tests -
  among them a card too wide for Control (40 characters), by the last
  test. This version's, with the laptop in use by then, in a window never
  shown, by the first test's own steps: 6 of 6 - the values sized to
  their words, no room for a value's edge, no column kept for the hints,
  wrapped past the column, a hint never taken away, a hint never shown
  again.
- **On the laptop:** the first version's new tests and their neighbours,
  5 passed; Ruff clean. The whole of `test_ui_tk` is CI's to run.
- **Still to do:** the manual's Home pictures and the README's, made
  again with the tools (they show the card narrower).

## 2026-12-25 (night) - a moved window's quiet limit, on purpose (#63)

- **#60-#62 on CI:** #60 15 of 15 after its second fix (4a3bbe3), #61
  15 of 15 (e2f4273), #62 15 of 15 (3888aa1). #62's two Linux jobs with
  their own Python had no warnings at all - the four GTK ones gone - and
  its GTK tests ran: 2811 passed, 99 skipped, the one more skip than
  before the Windows-only PowerShell test.
- **Found reading:** a moved window's own channel to its service kept
  the 15 s it was connected with, and it is the only thing that brings a
  window home from a computer gone silent - a dropped link closes no
  window channel, and the one between the computers waits as long as it
  takes. It also cut the frame's 20 s to open (`READY_S`) to 15: home
  hears nothing while the frame opens, and a slower one ended "dropped".
- **The change:** `winmove.QUIET_S` (15 s), set by each session on that
  channel alone (`PlainChannel.patience`): home none while the frame
  opens, then 15 s from "ready"; away 15 s from the start. A quiet read
  now says "nothing came for 15 s".
- **Tests:** home gives up on an away that falls silent after one
  acknowledgement, in 0.4-3 s with `QUIET_S` at 0.5; away the same; home
  waits 1 s for a frame with `QUIET_S` at 0.3 and 0.3 s left on its
  socket; a channel between computers is left with no limit; `QUIET_S`
  at least a keyframe and 5 s; and through `one_window`, a lent window
  hidden, shown again after the silence, and the helper's log saying
  why.
- **The first version** had `patience` on every window channel. The
  window-link tests run sessions straight on the channel between two
  computers, and there it reset the timeout their quiet-spell test looks
  for: with the dial timeout put back, that test passed (run, not
  reasoned). Hence `PlainChannel`, and the test above.
- **Breaks:** 11 of 11 caught - home's opening left to the socket, no
  limit once ready, away with none, `_patience` doing nothing, the
  channel's doing nothing, a quiet read not said as such, `patience` on
  a channel between computers, the limit no longer than a keyframe, the
  program as it was; and the dial timeout left on, by the quiet-spell
  test and by the direct one, each on its own.
- **Faster:** the quiet-spell test 7.1 s -> 1.6 s, its dial timeout half
  a second there (`Node.WINDOW_DIAL_S`).
- **On the laptop:** the moved-window files, 233 passed, 2 skipped,
  thread exceptions as errors. Ruff clean.

## 2026-12-25 (night) - small tidies (#62)

- **`give_secret` twice:** a new test gives a started helper a second
  token. Before the fix, an `AttributeError` from inside the start of a
  helper (its standard input already gone); now passed over, the first
  token alone given.
- **GTK 3's deprecated calls:** the pad's size from the monitors' areas
  (`dragpic_gtk.desktop`), the sign's opacity through `Gtk.Widget`.
  `test_dragpad.py`, with stand-in monitors: one, two side by side at
  different heights, one away from the corner, none - 16 passed.
  `test_dragpic_gtk.py` (Linux CI) now fails on any "is deprecated"
  warning; the filter checked on the laptop: a GTK-style warning, or a
  subclass of one, fails a test, another warning does not.
- **`build-windows.ps1`'s `Test-Import`, in Windows PowerShell 5.1** (the
  laptop): under "Stop", a missing module False, a present one True, a
  dotted one True, and the script's own preference still "Stop" after;
  the old check, missing, stopped the script (a `RemoteException`).
  `test_release_build.py`: the script asks Python for a module only
  through `Test-Import`, and `Test-Import` run in 5.1 answers as above -
  12 passed.
- **Breaks:** 10 of 10 caught (`give_secret` unguarded; the pad over
  the first monitor only, at 0, 0 always, its width or height counted
  from 0, no monitor not handled; `Test-Import` under the script's
  "Stop", its answer turned round, a bare check again; the script as it
  was).
- Ruff clean.

## 2026-12-25 (night) - a link dropped after a stall, ended whole (#61)

- **Found by #60's count of threads:** 3 senders left after
  `test_protocol.py`, all in its full-queue tests, each closed in a
  `finally`. `LineChannel.close()` put its word to stop with
  `put_nowait`, and into a full queue that raised `queue.Full`, which
  was passed over.
- **New tests, failing on the old code:** a channel whose socket is
  stuck (a stalled link), its queue full of keys, closed with and
  without a flush - the sender still alive 5 s later, both times. With
  the fix it ends, and nothing more is sent. A third test holds the
  race: full when `close()` looks, emptied by the sender, now waiting,
  before the word goes in - the word wakes it.
- **Breaks:** 4 of 4 caught (nothing done when full, the queued frames
  kept, no word, no wake).
- **On the laptop:** `test_protocol.py` 54 passed, three runs, thread
  exceptions as errors; its count of senders left, 3 before and 0
  after. Ruff clean.

## 2026-12-25 (night) - the tests' own flakes (#60)

- **#58 and #59 on CI:** 15 of 15 each (46b9a27, 5a02704).
- **A window test with collection left on:** a new test in
  `test_ui_pair.py` frees an object, held in a cycle, while a thread
  named as a dialog's worker allocates. Without the fix the worker freed
  it; with automatic collection off during window tests, it did not.
  #57's run had shown it: 7.19 s and "main thread is not in main loop" in
  one `test_ui_pair` test, Ubuntu 20.04's job only.
- **A program another thread starts, during `test_helper_tokens`:** a
  new test starts one from a second thread. On the old stand-ins it was
  counted as the test's, handed to the list-of-windows helper, and that
  helper raised in its thread (the AIO's warning); now it runs for real.
- **The tests' hubs and discovery on loopback** (`Node.LISTEN_ON`,
  `Responder.LISTEN_ON`; the program's own unchanged, and held by a
  test). The first run of the network files on the laptop failed once:
  a test's hub could not listen, and its peer reached a hub named
  "laptop" at epoch 3 - an earlier test's, still running on the port
  this test had been given. Measured on the laptop: a port held on
  127.0.0.1 can still be bound on 0.0.0.0, the only place
  `free_port()` asked, and one held plainly on 0.0.0.0 can still be
  bound on 127.0.0.1; now it asks at both (`test_ports.py`).
- **Channels left open:** a short plugin listing the live sender
  threads after each test, over the 52 files that touch no real
  clipboard, window or input: 2141 passed, 7 skipped, 3 senders left
  (`test_protocol.py`'s full-queue tests - a bug in the program, the
  next pull request). `test_paste.py` alone: 74 senders left, as many
  as a full run had left before; 0 with its stand-in helpers closed.
  Its pair's broker now logs into the nodes' logs, which a timeout
  prints.
- **Breaks:** 15 of 15 caught - the two stand-ins, collection in window
  tests, ten of the loopback listening (the defaults, the binds, the
  suite's setting, the group joined or not, `free_port()`'s addresses
  and kinds), and the frame not waiting for a drag to settle (below).
- **On the laptop:** the 19 network files, 617 passed, 3 skipped, thread
  exceptions as errors; `test_paste.py`, 64 passed. Ruff clean.
  `test_ui_tk`'s two 2-second waits were already 10 s by the clock
  (c9cb3af, #32).
- **CI, first run:** the Windows jobs passed and all five Linux jobs
  failed, on two of the new tests alone - a stand-in socket without the
  `type` that `runtime.exclusive` reads on Linux (all five), and a test
  that asked for the hub's own responder, when the two nodes of a pair
  share one port and on Linux the other's had it (two of five). Both
  fixed in the same commit. In that run Ubuntu 20.04's job no longer had
  "main thread is not in main loop", nor the 7.19 s `test_ui_pair` test
  among its ten slowest; its four warnings are `dragpic_gtk`'s GTK 3
  calls, which a later pull request in this stack replaces.
- **CI, second run** (3c90356): 14 of 15. Windows, Python 3.8:
  `test_window_frame.py::test_resizing_is_sent_once_it_has_settled`
  "sent 2 sizes" (250 and 290). Its steps were sent from the test's
  thread every 50 ms, and two came further apart than the frame waits
  (250 ms); #61's run of the same commit passed it. Reproduced on the
  laptop: the old test with its steps 300 ms apart sent 6 sizes. Now the
  drag is made on Tk's own thread, each step's events handled there with
  timers held back: it passes with Tk's thread held 300 ms between
  steps, and fails, 6 sizes, when the frame does not wait. The test
  counts the canvas's events - its first version, with
  `update_idletasks()`, made none on Windows, and would have passed
  without the wait it is there for.

## 2026-12-25 (after midnight) - 41 s of waiting for nothing (#59)

- **#57's first report** (its own CI run, ecf916a): the same three at the
  top of all eight test jobs - `test_paste.py::test_a_helper_without_the_token_is_not_listened_to`
  15.0 s, and in `test_tray.py`
  `test_a_window_that_never_turns_up_is_not_announced_as_arrived` and
  `test_the_other_computers_reason_is_passed_on_if_it_gave_one` 12.0 s
  each; then `test_window_link.py::test_a_moved_window_is_not_given_up_on_while_nothing_happens`
  7.1 s (a quiet spell on purpose, longer than the old 5 s timeout: for
  the moved window's timeouts, STATE), and at 3.0 s
  `test_groups_live.py::test_naming_a_member_finds_its_hub` among
  waits meant as such (a prompt answered after a while, an idle link).
- **Why:** a helper that never says hello is given `paste.HELLO_S`, 15 s;
  a window that never arrives `tray.WINDOW_WAIT_S`, 12 s; and the join's
  stand-in search found the hub at 10.0.0.5:8770, dialled for real - no
  answer for 3 s, and a packet onto the network the test ran on.
- **Now:** the three timeouts short in their tests (0.5 s; 0.3 s with a
  0.05 s poll); the join's hub a socket on loopback that hangs up at once,
  and the test also checks that it was the one dialled. On the laptop:
  0.52 s, 0.35 s, 0.35 s and 0.04 s (3 runs of the last, each passing).
  `test_tray.py` and `test_groups_live.py`: 111 passed, thread
  exceptions as errors. `test_paste.py` was left to CI here, thought to
  use the real clipboard; it does not (its pair's clipboards are
  stand-ins), and #60 ran it on the laptop.

## 2026-12-25 (after midnight) - a network made on a card: a VLAN, a bond, a bridge (#58)

- **The AIO's check of #56**, from a source copy of 88c8e17 (the commit
  read from the tar's header, LF): `_interfaces()` gave its Wi-Fi's
  address alone as a card's, and the loopback's, virbr0's and docker0's
  as the others'; `local_ipv4s()` the Wi-Fi's alone; the search's
  targets no longer 192.168.122.255 or 172.17.0.255. Its sysfs agreed:
  `device` behind the Wi-Fi and the Ethernet card (which had no address),
  none behind lo, virbr0 and docker0 (`/sys/devices/virtual/net/...`).
  The three changed files: 180 passed; the live discovery tests (groups,
  names, reconnect): 62 passed.
- **Its note:** a VLAN (`eth0.100`), a bond and a macvlan have no
  `device` link of their own either, so a second network on one would be
  left out.
- **The fix:** `discovery._on_a_card` - a device behind the interface, or
  behind what it is made from, which sysfs links as `lower_<name>`,
  followed down (a VLAN on a bond on two cards), with an end to a loop.
  A bridge with a card among its members counts; Docker's (veths) and
  libvirt's (taps) do not, being made from nothing.
- **Tests:** six new. A VLAN beside the Wi-Fi, a bond, a VLAN on a bond
  and a bridge holding a card with no route each fail without the fix
  (left out); an interface gone from sysfs asks the new function itself;
  a loop of two passes either way. The bridge-on-a-card test of #56 now
  has its link to the card, as sysfs has it. The three files: 185 passed,
  1 skipped. Eight changes to the fix, each
  caught (what it is made from not asked, all instead of any, one step
  down only, the upper links instead, the link's own name, no end to a
  loop, an unreadable folder failing it all, the device not asked first).

## 2026-12-25 (after midnight) - CI names its slowest tests (#57)

- `--durations=10` on CI's three test runs (Windows, Linux, the old
  systems): each log ends with its ten slowest tests, so one like #54's,
  75 s waiting for nothing, shows without a run timed by hand.
- `test_ci.py` reads `ci.yml`: three test runs, each with the flag. It
  fails on the workflow before (`python -m pytest`), and passes after.

## 2026-12-25 (after midnight) - network cards only: no bridge for virtual machines (#56)

- **Seen on the AIO** (its check of #53, below): `local_ipv4s()` gave its
  Wi-Fi's address, then 192.168.122.1 (`virbr0`, libvirt's) and 172.17.0.1
  (`docker0`) - the same twice, 5 s apart. Details would have shown all
  three, and the search for devices joined the group and broadcast on
  both bridges. No other computer can reach either.
- **The fix:** `discovery._interfaces` sorts the interfaces' addresses into
  a network card's - a device behind it, `/sys/class/net/<name>/device` -
  and the others'. `local_ipv4s` lists the cards' after the route's, and
  leaves out the others' and a name's address on one, unless the route
  uses it: then after the cards' (a VPN: the card's address is the one to
  type), or alone (a card joined to a bridge, `br0`).
- **Tests:** 14 fail without the fix - the bridges listed, the VPN's
  address first: six of the seven new ones (a computer as the kernel
  describes it - interfaces, addresses, a sysfs folder - its addresses,
  the search's broadcast and group, setup through a VPN), and eight
  changed for the interfaces' new answer, two lists. The seventh new one,
  a bridge holding the network, passes either way. The three files:
  179 passed, 1 skipped (the kernel's own, Linux only: the loopback has no
  device behind it). Ten changes to the fix, each caught (every interface
  a card, none, the two swapped, the folder instead of its device, the
  name's bridge kept, the VPN's address first or dropped, the cards always
  first, asked on Windows, the list ended at an interface with no
  address).

## 2026-12-25 (after midnight) - the AIO's check of #47-#54, from a source copy of 94155ea

- **The copy:** its sha256 matched; only plain files and folders. Its
  `.py` files came with CRLF again (LESSONS): no matter to the tests.
- **Its tests**, from that copy: the seven changed files 255 passed; the
  kernel's own pass there (an interface's address, the route, the
  signs), and `test_it_listens_on_loopback_only` now runs - it finds an
  address. The whole suite without a display: 2,526 passed, 343 skipped,
  none failed, in 281 s (70 s less than the copy before #52); with xvfb:
  2,777 passed, 98 skipped, none failed, in 344 s (76 s less: #54).
- **A warning, once:** in the first xvfb run only, an exception in a
  thread - the stand-in helper of `test_helper_tokens.py`'s
  windows-list test was handed a program run without `--list-windows`.
  No test failed, and a second run, which logged that thread, saw it
  started by the test's own call. Read as another thread's program started
  while that test had the launch replaced: for the tests' own fixes
  (STATE).
- **What #52 reads there:** every connector's `status` and `enabled` (one
  connected, two not), and no `monitors.xml` for the one session - nothing
  saved in GNOME's Settings yet, so that sign starts with the first saved
  change. `desktop.signs()` 0.41 ms a call, twice a second; `local_ipv4s()`
  0.29 ms. Its addresses: above (#56).
- **The journal before #52,** with the builds of 5c8596a installed: 101
  `runuser` sessions opened in 5 minutes, one every 3.0 s - the "about
  100" the check by hand compares with.
- **Memory**, the service of 5c8596a's `.deb` after 1 h 51 min: 68.1 MB in
  its unit, 71.8 MB at most, no swap; since 13 s after its start, the
  service's own +280 kB and the tray's +108 kB, the paste helper, the drag
  picture and `runuser` unchanged; 25 minutes later, +8 kB. A morning
  reading follows.

## 2026-12-25 (after midnight) - the touchpad and an update on a public network, in the docs (#55)

- What the docs now say, read from the code: a Linux touchpad has
  `BTN_LEFT`, so `should_capture` takes it as a mouse, but its movement is
  `ABS_*`, which the capture never reads. While the pointer is away it is
  grabbed with the mice: moving does nothing anywhere, pressing it down is
  a left click over there. With this computer driven from another, a press
  takes control (`ClaimDetector.button`), moving does not. Its touches
  (`BTN_TOUCH`, `BTN_TOOL_*`) go over as keys: `linux_keys()` declares none
  of codes 320-335 and `evdev_to_vk` has none, so both systems drop them.
- The firewall: `wininstall._firewall` removes every rule named
  "Nishro Link", "Nishro Link (service)" or "Nishro Link (program)" and
  adds one for Private and Domain - the same in v1.0.1. That is what took
  the Public rule Windows' dialog had made on the laptop (2026-11-18).
- Every link to a heading in the changed files resolves (a script over
  `manual.md`, `requirements.md` and `CHANGELOG.md`).

## 2026-12-25 (after midnight) - 1.2.0's builds made a fourth time, of the stack's top

- **The Release workflow by hand** on `test/window-token-wait` at 94155ea
  (#47-#54 on 5c8596a; run 51644836091, 00:34 BST): windows and linux
  built, publish skipped - no tag, nothing published.
  - `NishroLink-Setup-1.2.0.exe`: 14,287,612 bytes, sha256
    `a9dc56833710cf498c29792a3ec39dbbcea590a8d2d0b2080f8c0264a8fe2ada`,
    version 1.2.0, not code-signed.
  - `nishro-link_1.2.0_all.deb`: 556,754 bytes, sha256
    `beb58c68320959aa88389a3ef4dd084b5a20b74da4e153b8f77fe610ba491734`.
  - Windows Defender (signatures 1.467.149.0): no threats in either.
  - The `.deb`, read on the laptop: its 66 Python files under `link/` are
    byte for byte the branch's (compared with a tree written with
    `core.autocrlf=input` - LESSONS). Against the builds of 5c8596a:
    `control_api.py`, `desktop.py`, `discovery.py`, `features.py`,
    `nishro_link.py` and `node.py` changed (#49, #51-#53), with the
    changelog's build time and the control's Installed-Size
    (1599 -> 1608); 144 entries in each, all root:root, no links.
- Not for installing: the fixes the maintainer asked for that night
  follow (STATE), and the builds will be made again from the top.

## 2026-12-25 (after midnight) - a test that waited 75 s for nothing (#54)

- `test_each_window_gets_a_token_of_its_own` took 75.0 s on the laptop:
  its three helpers never turn up, and each `attach` waited the whole
  `ACCEPT_TIMEOUT` (25 s) for them - for tokens read at the launch. The
  other tests with such a helper set it to 0.5-1 s; this one now 0.2 s:
  0.62 s, five runs out of five passing. With every token made the same,
  it still fails ("a token was used twice").

## 2026-12-25 (after midnight) - Linux with no default route (#53)

- **#52's CI:** 15 of 15 on 98d8039.
- **The bug** (#51's limit, found reading it; the maintainer's rule):
  with no default route - two computers on one cable, a network with no
  gateway - the route gives no address, and Debian and Ubuntu give the
  name 127.0.1.1, so `local_ipv4s()` was empty: Details showed none,
  setup printed none to type, and discovery sent only to
  255.255.255.255, which has no route there on Linux, and the group.
  Since 0.9. Windows lists every adapter's address for its name.
- **The fix:** `discovery._interface_addresses` - on Linux, each name
  `socket.if_nameindex()` lists, asked for its address with
  `SIOCGIFADDR` (0x8915; an interface with none is left out) - between
  the route's and the name's. On a computer with a default route it adds
  the addresses of its other networks, a cable's too, as Windows does.
- **Tests, written first:** 8 new in `test_discovery.py` (no route; two
  networks, the route's first; discovery's targets on the cable; Linux
  only; an interface with no address; no list; the ioctl's answer read at
  byte 20, the request pinned to 0x8915; and on Linux the kernel's own
  answer for `lo`), 1 in `test_control_api.py`, 1 in `test_cli.py`; the
  tests that stub the route and the name now stub the interfaces too, so
  a Linux runner's own interfaces stay out of them. On 98d8039, 9 of the
  10 fail (the tenth is Linux-only) and the other 163 pass. Eight changes
  to the fix, each caught - one, the request changed to 0x8916
  (SIOCSIFADDR, which sets an address), only once the test pinned the
  value (LESSONS, Testing).
- `test_discovery.py`, `test_control_api.py`, `test_cli.py`,
  `test_start.py` and `test_service.py` on the laptop: 231 passed, 1
  skipped (the kernel's, Linux only). Ruff clean.

## 2026-12-24 (night, late) - the monitors asked when they may have changed (#52)

- **#51's CI:** 15 of 15 on 9875ec2.
- **The cost** (the AIO's journal, 2026-12-24, morning; the maintainer's
  rule: what is raised is fixed in 1.2.0): on Linux each look at the
  monitors runs `xrandr` as the person, through `runuser`, which opens a
  login session and writes two lines to the journal - every 3 s in Full,
  15 s in Lite: about 2,400 lines an hour, and a program started each
  time. Before 1.2.0 too. The only such timer: the clipboard is read only
  when the pointer leaves or after a copy's keys, the mouse settings only
  when dconf's file changes.
- **The change:** `desktop.signs` reads small files every half second,
  beside the check for a desktop starting that was already there: each
  connector's `status` and `enabled` in `/sys/class/drm` - a value the
  kernel keeps; reading it has not probed the monitor since 2015
  ("drm: Lighten sysfs connector 'status'"; `status_show` is
  `READ_ONCE(connector->status)`) - and the time of each logged-in
  person's `~/.config/monitors.xml` (the people from `/run/user`, the
  login screen's left out; each home asked of the system once).
  `Node._watch_displays` asks the monitors when one changes, never sooner
  after the last look than the mode's pace (3 s, 15 s in Lite); at that
  pace for ten seconds after a sign, a desktop starting or a change a
  look found; otherwise every `displays_quiet_s`, 30 s in Full and 60 s
  in Lite. Windows sets no signs and keeps its 3 s; the first look keeps
  its two seconds.
- **Found while writing it:** a sign before the first look must still
  count - the desktop may not have the new arrangement by then - and so
  must a desktop starting, as GNOME sets the person's own arrangement up
  then and no file shows it. Each has its test.
- **Tests, written first:** `test_monitor_looks.py`, 18 - the looks'
  times on a clock of their own, for no sign, a monitor plugged in, signs
  that keep coming, a sign before the first look, a change only a look
  finds, a desktop starting, no signs (Windows), Lite, a failing sign,
  signs without the session module; `desktop.signs` on a made-up `/sys`
  and `/run/user`, and on this computer. On 9875ec2, 16 fail; the 2 that
  pass are guards (Windows' pace; signs that keep coming ask no more often
  than before). 21 changes to the fix, each caught.
- 35 test files on the laptop - the node, its live links, the monitors,
  the pointer, discovery, the service, files - leaving out those that use
  the real keyboard, pointer, clipboard or windows: 1,473 passed, 3
  skipped. Ruff clean.
- **To see on the AIO, with the builds:** RELEASING.md's new check - the
  journal over five quiet minutes, about 10 sessions opened by `runuser`,
  not about 100.

## 2026-12-24 (night, late) - Ubuntu's own address (#51)

- **#49's CI:** 15 of 15 on c9a0884. **#50's:** 15 of 15 on 16d565a.
- **The bug** (seen on the AIO; the maintainer's rule: what is raised is
  fixed in 1.2.0): its Details said "Address: —", and `--setup` on a
  listening computer printed "this machine's IP" where an address to type
  belongs. Both asked the computer's name for its addresses, and Debian
  and Ubuntu give the name 127.0.1.1 (`/etc/hosts`); the search for
  devices (`discovery.local_ipv4s`) asked the route first and had them
  right. Since 0.9.
- **Shown on the laptop, with the old code** and the name made to resolve
  to 127.0.1.1 only, as there: the window's and setup's functions found
  no address, discovery's found one.
- **The fix:** one function, `discovery.local_ipv4s` - the route's address
  first (a UDP socket connected to 192.0.2.1, which sends nothing), then
  the name's - for the window's status (`control_api.my_addresses` is now
  that function under its old name, so the docs' screenshots still show
  a made-up address) and for setup. On Windows the route's address now
  comes first too.
- **Tests, written first:** 7 new - the order; a name on 127.0.1.1; no
  route; the socket connected before it is read (a stand-in that has no
  address until then: Windows refuses to say, Linux says 0.0.0.0); the
  route here a real address or none; Details' addresses; setup's
  printout. On 16d565a those 7 fail and the other 156 in their files
  pass. Seven changes to the fix, each caught: the route not asked; the
  name's first; 127.x kept; no route not allowed for; the socket not
  connected (caught only once the stand-in was written - on Windows the
  refusal had hidden it); Details asking the name only; setup asking the
  name only.
- `test_discovery.py`, `test_cli.py`, `test_control_api.py`,
  `test_start.py` and `test_service.py` on the laptop: 222 passed. Ruff
  clean.

## 2026-12-24 (night, late) - the pointer's start with another computer connected (#50)

- **What the AIO's install showed** (below, #49's section): no "the
  pointer put at" line after the restart. The laptop had the cursor at
  the two-second mark - it took the cursor back while the AIO was away -
  and then nothing is put, as the code intends
  (`NodeCore.pointer_to_start`, None while the cursor is elsewhere). The
  CHANGELOG ("After an update the pointer jumps there once") and RELEASING
  section 3's check said it always jumps; DESIGN.md and design-decisions
  named the exception, but not that it is the usual case.
- **The docs put right:** the CHANGELOG's entry; the check by hand, now
  in two parts - with Nishro Link quit on the other computer, the jump;
  connected, none, and the pointer put in place as it comes back;
  design-decisions, in both places; DESIGN.md. No code changes.
- **A test holds it** (`test_pointer_start.py`), both ways back - this
  computer's own mouse (the grant, the screen's middle) and a crossing
  (where it crosses): nothing moves at the two-second mark, the pointer is
  put in place as it comes back and the capture counts from there, and it
  does not jump to the start later. It passes on the code as it is. Three
  changes to the code, in a copy of the tree, each caught: the start made
  with the cursor elsewhere; a skipped start tried again later; the
  capture not told of a put.
- `test_pointer_start.py`, `test_driven_repeats.py` and
  `test_monitors_linux.py` on the laptop: 68 passed. Ruff clean.

## 2026-12-24 (night, late) - the same position again is not put again (#49)

- **#48's CI:** 15 of 15 on d4dd30a (its notes, over 3094d9d).
- **The AIO ran #46's tests** from a source copy of a30e608 (#46's commit;
  its `link/` is 5c8596a's), read-only: the seven files asked for, 208
  passed, 5 skipped (Windows only); the whole suite 2,475 passed, 344
  skipped without a display (22:24-22:30) and 2,726 passed, 99 skipped
  with one (`xvfb-run`, 22:30-22:37), none failing - 11 more than the copy
  before in both, the new file's, and the same skips.
- **#46 live on the AIO**, with the maintainer's yes there (22:45:29-37,
  the evening's script, which drives `LinuxInjector` itself, the pointer
  away from the AIO for 90 s first): **15 of 15 spots in the pixel asked**,
  0,0 among them - the spot that saw no motion before. The other 14 lines
  are the evening's, character for character.
- **The `.deb` of 5c8596a installed on the AIO**, with the maintainer's yes,
  over that of 3afa871 (`apt-get install --reinstall`): exit 0, `dpkg
  --verify` clean; the new service from 22:42:23, connected 1.1 s later
  (password verified both ways), no error in its journal. "the pointer put
  at" did not come, as the code says it should not: at the two-second mark
  the laptop had the cursor, and then the pointer is put in place as it
  comes back (`NodeCore.pointer_to_start`). So the jump "about two seconds
  after the service starts" in the docs shows only when no other computer
  has the cursor then - to be put right next. Memory 3 minutes after the
  start: the unit 68 MB (MemoryCurrent), the service 43.7 MB and the tray
  61 MB resident - not yet to compare with the old processes at 14 hours,
  which had up to 50 MB in swap.
- **What the AIO noted reading #46:** a move to exactly the values last
  sent now cost two frames where it cost none, "so a stream of identical
  positions would send twice the events". There is such a stream: while
  the driving mouse pushes against an edge with nothing beyond, the
  driving computer sends the same position at every report of that mouse
  (`NodeCore._advance`, the cursor held at the edge). Before #46 the kernel
  dropped each; since, each was two frames for the desktop.
- **The fix:** the node marks that stream's moves (`DRIVEN`). One that is
  where the pointer was last put is left out while this computer's own
  mice have not moved it since - the capture reports each of their frames
  (`on_pointer`, `on_motion`: a flag set on the hook thread, P1) - and put
  all the same once `REPUT_AFTER_S` (1 s) has gone by, for what moves the
  pointer unseen. The flag is cleared before each move is put, so a frame
  arriving meanwhile counts. A handover, a lost link, the drop pad: always
  put.
- **Tests, written first:** 11 in `test_driven_repeats.py`, among them the
  frames counted end to end, with #46's stand-in for the kernel and a real
  `LinuxInjector` (20 reports at the edge, no frame). On d4dd30a 8 fail -
  "40 frames for 20 reports at the edge" - and the other 3, guards, pass
  either way. Eleven changes to the fix, in a copy of the tree, each
  caught: no skip; every move skipped; either flag not set; the flag
  cleared after the move, or never; no time limit; `<=` for `<`; the put's
  time not kept; any position taken for the same; the stream not marked.
- **On the laptop:** those 11 pass; with `test_node`,
  `test_linux_moves_count`, `test_pointer_start`, `test_monitors_linux`
  and `test_doors`, 455 passed; 28 files around the node (the node, the
  links run live, files, paste, windows moved, and the capture's and the
  injector's tests that keep off the desktop), 1,326 passed, 2 skipped.
  Ruff clean. The rest of the suite drives the laptop's own pointer and
  clipboard, so with the maintainer at work there it is left to CI.

## 2026-12-24 (night, later) - the setup waits for the service to stop (#48)

- **#47's CI:** 15 of 15 on 1d7c9e9.
- **The builds of 5c8596a installed on the laptop**, with the maintainer's
  yes, over those of 9b1ddc1: the setup 21:43:37-21:43:57, every step of
  its log done; the service started 21:43:51, then the desk agent and the
  tray, and the window from the last page; the AIO connected 21:43:53
  (password verified both ways). Windows lists 1.2.0.
- **What it showed - a service killed while stopping, in every install that
  day.** The System log, 21:43:43.179, event 7031: "The Nishro Link service
  terminated unexpectedly ... The following corrective action will be taken
  in 2000 milliseconds: Restart the service." The setup's `PrepareToInstall`
  ran `sc stop`, which only asks, and `taskkill /F` straight after, so the
  service was killed still stopping. Its recovery (restart after 2, 5 and
  10 s, set by `--install-service`) started it at 21:43:45, while the
  program's files were being written (21:43:44.0-47.1); the setup's own
  service step stopped it at 21:43:47 and set the service up anew (event
  7045, 21:43:51). The same 7031 at 16:57:24.653 - the service that ran
  for two seconds, under "evening, later" - and at 08:40:51.399. That
  morning the service started again never got going: events 7000 and 7009
  at 08:41:07, "failed to start", "A timeout was reached ... while waiting
  for the Nishro Link service to connect"; the service's log has no line
  of it. On a slower computer it could hold a file the setup must replace.
  Since 1.0.0. The maintainer's choice: fixed in 1.2.0.
- **The fix:** `PrepareToInstall` waits until `sc query` says STOPPED, up
  to 10 s - as `wininstall._stop_everything` always did - and only then
  closes what is left the hard way. A service that does not stop has its
  recovery cleared first; `--install-service` sets it again after the
  copy.
- **Tests, written first:** two in `test_install_windows.py`; on 1d7c9e9
  both fail (no wait; no `ServiceStopped`). Eight changes to the fix, in a
  copy of the tree, each caught: no wait; a wait for ever; no pause in
  it; the recovery not cleared; "stopped" not the default; STOP taken for
  STOPPED; another service asked; the close before the wait. They check
  the script's shape only - nothing here runs Inno Setup - so the check
  that counts is the setup itself, built by the Release workflow from this
  branch and installed on the laptop (below).
- **#48's CI:** 15 of 15 on 3094d9d.
- **The Release workflow by hand on this branch** (run 51619278147, on
  3094d9d): windows and linux built, publish skipped - nothing published.
  - `NishroLink-Setup-1.2.0.exe`: 14,282,924 bytes, sha256
    `6f9ce8548b6231fa8dc34f65017c28b81a53a7b927c13faadf95f1e23ec4165f`,
    version 1.2.0, not code-signed.
  - `nishro-link_1.2.0_all.deb`: 552,786 bytes, sha256
    `6f940b2c30435855e0009288e503c3c5deaaac3cda736bfc41717d3eeb69a8ae`.
    Against 5c8596a's, only the changelog's build time differs, and that
    file's line in `md5sums`.
  - Each artifact's zip, fetched as GitHub keeps it, has the hash the run
    logged when it uploaded it. Windows Defender (signatures 1.467.149.0):
    no threats in either.
- **Its setup installed on the laptop**, with the maintainer's yes, over
  the builds of 5c8596a. The first try ended with nothing changed: its UAC
  prompt, not answered, closed by itself after two minutes (LESSONS). The
  second, the wizard through:
  - the service asked to stop at 22:24:19 (its log: "stopping - asked by
    Windows"), the copy begun at 22:24:21.6 - the stop, the wait and the
    close took about 2.5 s;
  - **no event 7031**: the one Service Control Manager event in the
    install's minutes is 7045 (22:24:32.130), the setup's own service step;
  - **no service in between**: after the old one's last line (22:24:19),
    the next is the new service's first (22:24:32);
  - the copy 22:24:21.7-26.9, "Installation process succeeded", no restart
    needed; nothing in use, nothing retried. The recovery is set again
    (reset after 60 s; restart after 2, 5 and 10 s);
  - the service, the desk agent and the tray from 22:24:32, the window
    from the last page at 22:24:44; the AIO connected 22:24:42 (password
    verified both ways). Windows lists 1.2.0; NishroLink.exe has the
    Windows job's build time (15:56:58 by the runner's clock, UTC).
- **The AIO checked the `.deb` of 5c8596a** - which #48 does not change -
  read-only, nothing installed. Size and sha256 as built. The control's
  fields the same as the installed package's; against the `.deb` of
  9b1ddc1, one line differs, Installed-Size (1598 -> 1599). The same 144
  entries: every one root:root, no links, no special files, no set-id
  bits, nothing world-writable. Between the two, only `link/inject.py`,
  the changelog's date, the control and `md5sums` differ; every md5 is
  right; the maintainer scripts are byte for byte the installed ones; its
  66 Python files are byte for byte a copy there of #46's code (a30e608,
  whose `link/` is main's). Not checked there: that it installs and works.
  The install waits for the maintainer at the AIO.

## 2026-12-24 (night) - #45 and #46 merged; 1.2.0's builds made a third time

- **#46's CI:** 15 of 15 on 3a6b122.
- **The merges**, with the maintainer's yes (GitHub still showed both
  open): #46 into #45's branch with Rebase and merge, checked against its
  exact commit - the branch's new head, 34fd832, has the tree that was
  tested; #45's CI 15 of 15 on it; #45 into `main` with Rebase and merge,
  checked the same way: `5c8596a`, the same tree, two commits. Both
  branches deleted, a lease each. Main's CI: 15 of 15.
- **The Release workflow by hand** on 5c8596a (run 51595781371): windows
  and linux built, publish skipped - no tag, nothing published.
  - `NishroLink-Setup-1.2.0.exe`: 14,282,828 bytes, sha256
    `ccff98ea5d693a2f38b7ab253bba8b5ba63af18b700749d95a48c3712b052910`,
    version 1.2.0, not code-signed.
  - `nishro-link_1.2.0_all.deb`: 552,790 bytes, sha256
    `5c7984adc2553701b93e07e65f697d4301aa755102f1b67ec60dcde6459ec8a0`.
  - Windows Defender (signatures 1.467.149.0): no threats in either.
  - The `.deb`, read on the laptop: its 66 Python files under `link/` are
    byte for byte main's. Against the builds of 9b1ddc1 only
    `link/inject.py` changed, with the changelog's build time and the
    control's Installed-Size (1598 -> 1599); every entry root:root, no
    links.
- **The AIO:** the `.deb` offered to it to check, not to install, and its
  run of #46's tests from a source copy asked before - neither reported
  yet: its assistant waits for the maintainer. Its install of the builds
  of 9b1ddc1 was withdrawn for these.

## 2026-12-24 (evening, later) - every move of the Linux pointer counts (#46)

- **#45's CI:** 15 of 15 on 7b086e8.
- **The builds of 9b1ddc1 installed on the laptop**, with the
  maintainer's yes, as a user would: the setup over the 1.2.0 of 3afa871
  (his UAC; the first prompt closed without a yes, the second was taken),
  the wizard through, ended 16:57:45. Windows lists 1.2.0; the program is
  the Release run's (written 09:54:28 UTC, its runner's clock).
  The service started again 16:57:34, then the desk agent, the tray and the
  window; the install log's steps all 0; the AIO connected 3 s after the
  start (password verified both ways). Seen, not a failure: three seconds
  after the old service stopped, the service ran again for two seconds
  (16:57:27-29), before the setup's own service step stopped, made and
  started it as always. Not seen in the morning's install; not looked into
  further.
- **The cause** (the first spot of the AIO's live check of #44; then the
  code read): the kernel drops an absolute value an axis already has, so a
  move to the values the virtual pointer last sent is no movement. A new
  device's first move, to 0,0, did nothing. And the pointer coming onto
  the computer at the pixel it was last put on, after the computer's own
  mouse had moved it, stayed where that mouse had left it: until the next
  move when another computer drove it, until an edge when the computer's
  own mouse took over again. In every version. The places that had to
  count already sent a pixel off first (the start, the drop pad); the
  crossings, a grant, a lost link and coming home did not. The
  maintainer's choice: fixed in 1.2.0.
- **The fix:** `LinuxInjector.move_abs` keeps what it last sent (0,0 for a
  new device), and a move to the same values changes one axis by one value
  first, then goes where it was asked. One value is under 0.03 px on any
  real desktop, in the same pixel. With one axis changed, nothing more is
  sent.
- **Tests, written first:** `test_linux_moves_count.py`, 11, with a fake
  of the kernel that drops unchanged values and a desktop the computer's
  own mouse moves. On 7b086e8, 10 fail (left where the own mouse had put
  it; 0,0 never reached); the other checks that a stream of moves sends
  nothing more. Each part taken out or bent once, in a copy of the tree,
  9 in all, every one caught: no step; a step before every move; only x
  compared; only y compared; what was sent not kept; a new device's axes
  not taken as 0; one up past the axis at its end; a pixel off, not one
  value; the step sent where the move is. One equivalent change lived, as
  it should: the step in the same frame as the move (two changes, and the
  desktop is given the last).
- **The laptop's whole suite, with the fix** (16:52-17:08; ruff clean):
  2,859 passed, 7 skipped, **35 failed - every one in `test_inject_win.py`**,
  which the change does not touch (only `LinuxInjector` changed). Nothing
  those tests played was seen, and the pointer stayed where it was. By the
  times of the temporary folders of the tests either side, they ran
  16:54:13-16:55:58, while the setup's wizard - running as administrator,
  through UAC - was open (16:43:38-16:57:45). Windows drops input played
  into a window at a higher integrity level, and nothing says so (UIPI): a
  lesson now. They passed in the afternoon's whole run.
  `test_inject_win.py` again on its own, with no elevated window open:
  all 41 passed, in 27 s (18:50-18:51, the maintainer's hands off): the
  35 were the elevated window, not the code.

## 2026-12-24 (evening) - #39-#44 merged; 1.2.0's builds made again

- **#44's CI:** 15 of 15 on 2c1e630.
- **The new axes, live on the AIO** (#44; GNOME 50.1, Wayland, one
  1920x1080 monitor), with the maintainer's yes there: a fullscreen window
  read where the pointer landed for 15 spots, each sent through
  `LinuxInjector`. 14 landed in the pixel asked, 0.000 to 0.027 px into it
  and never before it (a value overshoots by at most 1920/65536 = 0.029 px
  across, 1080/65536 = 0.016 px down). That includes the last pixels
  (1919,1079; 1919,0; 0,1079) and 1728,972, where the pointer is put at a
  login. Each was within 0.002 px of what libinput's arithmetic gives
  (GNOME's positions are on a 1/256 px grid). The first spot, 0,0, moved
  nothing. A new device's axes start at 0, and the kernel drops a value an
  axis already has (LESSONS, Linux at run time). 0 itself landed right on
  each axis later in the list. Nothing was installed or changed there.
- **The stack collapsed from the top**, #44 into #43 down to #40 into #39,
  with Rebase and merge, in 83 s. Each merge came only once that pull
  request's head held the stack top's tree (`a5475cc`) and the commits
  expected, in order, and used `--match-head-commit`. The four runs that
  the next merge made pointless were cancelled.
- **CI on #39 with all seven commits (b905616):** 14 of 15 at first.
  Debian 11's install job stopped at `apt-get`: `deb.debian.org` reset the
  connection in the middle of a package, before the `.deb` was unpacked
  (LESSONS, Testing). That job, run again, passed: 15 of 15. Merged into
  `main` with Rebase and merge (`9b1ddc1`, the same tree). Then the six
  branches were deleted, each only while it still pointed where it had at
  its merge.
- **CI on `main` (9b1ddc1):** 15 of 15.
- **The Release workflow, run by hand on `main` (9b1ddc1):** the Windows
  and Linux jobs built, the publish job skipped - no tag, nothing
  published. `NishroLink-Setup-1.2.0.exe`, 14,283,416 bytes, product and
  file version 1.2.0, not code-signed; `nishro-link_1.2.0_all.deb`,
  552,370 bytes. sha256:
  `907a6a9af79363448903dda4c1d8afd46784dbba307a331d97ad3f96c601f7c9`
  (setup), `ed17b00fedd29c815192d729c832be00e571475ce8655e7a6e1e7f600e4883ba`
  (.deb).
- **Windows Defender** (signatures 1.467.149.0), both files: no threats.
- **RELEASING.md section 3** now has the checks for #40-#44: the sign at
  the pointer's tail on Linux, the pointer's start and a login, two finds
  in a row, and two monitors.
- **The AIO:** the `.deb` downloaded and checked there, not installed.
  Size and sha256 as above; the same control fields as the installed
  1.2.0 of `3afa871`, its Installed-Size apart (1,598 KB against 1,561).
  One new file, `link/pointer_accel.py` (#40), and eight changed: the six
  modules (capture_linux, desktop, features, inject, node, session), the
  copyright file (a stanza for the port) and the Debian changelog (its
  date only). Every entry owned by root, no links or special files, every
  md5sum right; its maintainer scripts byte for byte the installed ones.
  Its Python the code both of the day's suites ran on (`4ed7592`), file
  for file, once that copy's line ends were LF again (LESSONS, the
  tools). `apt-get install --simulate --reinstall` would put it over the
  installed 1.2.0 and touch no other package.
- **Next:** both installed as a user would (the AIO's with `--reinstall`,
  as the 1.2.0 installed there has the same version), then the checks by
  hand (RELEASING.md section 3), then the tag `v1.2.0`.

## 2026-12-24 (late afternoon) - two or more monitors on Linux (#44); #43's CI

- **#43's CI:** 15 of 15 on 90192fd.
- **The cause** (found reading the code for #41): the service starts at
  boot, before anyone logs in, and the monitors are asked inside the
  person's session (xrandr). At boot there is nobody to ask, and the
  kernel's first monitor came back as a desktop like any other: the
  capture and the virtual pointer were made on its size and kept it until
  the program restarted. With two monitors the pointer stopped in the
  middle of the desktop, was placed too far when driven (the device's
  axes were 0..width-1, and the desktop spreads them over its whole
  width), and crossed in the wrong place. And a peer kept its own new size
  only when the hub answered, so a change made while the hub was away was
  lost. One monitor, like the AIO's, is the same size either way.
- **The fix:** the capture and the virtual pointer take each new size
  (`set_screen`); the virtual pointer's axes are 0..65535 whatever the
  size, each pixel sent as the smallest value that lands in it under
  libinput's scaling (`absinfo_scale_axis`, value x width / 65536, as
  Mutter 50.1 asks for it), so the device is made once. The kernel's guess
  says it is one, and how many monitors it lists (`Desktop.guessed`). At a
  login the monitors are looked at first and the pointer put in step on
  them; with more than one listed and not seen, they are asked every
  second for up to ten seconds, and never seen, the pointer is left alone
  and the log says why. A guess does not replace monitors seen while the
  kernel lists as many (xrandr failing once; the login screen). A peer
  keeps its own new size at once and tells the hub; the handshake then
  carries it.
- **Tests, written first:** `test_monitors_linux.py`, 29 (13 of them every
  pixel of a size, 1 to 65,536 across). On 90192fd with only the new
  field added, 27 fail - the other two check that one monitor is still
  put in step at once, and that xrandr's answer is no guess. One #41 test
  changed: a desktop started during a look is now seen by the step right
  after that look, so it checks the same thing with logind's cached answer
  still the login screen's. Each part taken out once, in a copy of the
  tree, 22 in all, every one caught: the capture's new size not kept; the
  count not taken inside a smaller desktop; a frame on the old size; the
  value floored; the value rounded; off the desktop not its edge; the
  axes one value short; moves on the old size; the size not told to the
  capture and the pointer; a peer waiting for the hub; the pointer before
  the monitors; no quicker asking while waited for; no wait; a wait for
  one monitor too; a wait without end; the pointer put in step on the
  guess after the wait; given up on at every look; one wait for every
  session; every guess taken; no guess ever taken; the guess not counted;
  the guess not marked.
- **On the laptop:** the whole suite 2,883 passed, 7 skipped, in 15
  minutes; ruff clean; scan 0; 13 files, LF.
- **On the AIO** (read-only, from a source copy of 4ed7592, Python
  3.14.4): the six touched test files 216 passed, 5 skipped (Windows
  only); the whole suite headless 2,464 passed, 344 skipped, and with
  xvfb-run 2,715 passed, 99 skipped - none failed, 39 more than for
  c65fc18 in both. The kernel lists one monitor there (eDP-1 1920x1080;
  DP-1 and HDMI-A-1 empty), so its guess is 1 and equals xrandr's
  desktop: at a login nothing waits, as before. A live check of the new
  axes on its desktop (a fullscreen window reading where the pointer
  lands, 15 spots) waits for the maintainer's yes on the AIO.
- **Not checked:** two monitors on a real machine (none here - the AIO has
  an empty HDMI and DP out); Xorg.

## 2026-12-24 (afternoon, later) - the manual's version (#43); #42's CI

- **#42's CI:** 15 of 15 on 7d521fb.
- **The manual's header said "Version 1.1"** while 1.2.0 was being built;
  nothing checked it (found reading the docs for #41). The test first
  (`test_build_deb.py`, beside the App Center's release check): fails on
  7d521fb, `'1.1' == '1.2'`; passes with the header at 1.2. RELEASING.md
  section 1 names the line too.

## 2026-12-24 (afternoon) - a second *find the pointer* shown too (#42)

- **The cause, in the AIO's journal** (late morning, and again in the live
  run at midday): a second shake 1.5 s after the first - as soon as the
  shake lets the next one come - found `locate_gnome` still holding its
  lock, since GNOME's Locate Pointer setting, turned on for the first
  ripple, is put back 1.6 s after it. The second was dropped, and logged
  as "not GNOME, or no one logged in", which it was not.
- **The fix:** one asked for while another shows is a Ctrl again once the
  setting is on - before that, the first's ripple, about to come, shows
  it - and the setting stays on until the last ripple asked for has had
  its 1.6 s. Putting the setting back and ending the showing are one step
  under the lock, so one asked for after that starts afresh; and the
  setting is put back also when a step fails half-way (the virtual
  keyboard gone, gsettings out of time). When nothing could be shown, the
  log gives the reason as it is: gsettings' own words, "nobody is logged
  in", the device's error, or a timeout - not the timed-out command's
  line, which holds the session's environment. A second whose Ctrl fails
  is told too, not raised in its thread.
- **Tests, written first:** `test_find.py`, 9 new; on c65fc18 (#41,
  without this) 7 fail - the other two check that a find after the
  setting is back off starts afresh, and that the spotlight asks GNOME
  off its caller's thread. `test_find.py` whole, 15 runs over: none
  failed. Each guard taken out once, in a copy of the tree, 16 in all,
  every one caught: a second dropped; no Ctrl for the second; the
  deadline not extended; a Ctrl before the setting is on; a second's
  failure raised; not put back after a failure; marked turned on only
  once it is; the showing never over; the end not one step; the person's
  own setting turned off; no wait for the ripple; gsettings' own reason
  lost; a failure not told; a timed-out command told whole; not the
  service's log; the spotlight on its caller's thread.
- **Caught on the way:** the first draft let go of the lock between
  putting the setting back and ending the showing, so a find in between
  could press Ctrl into a setting already off and show nothing, and the
  end could clear a newer showing's state. Seen reading it, before it
  was applied: the end is one step now, and a test holds a find that
  waits on it (LESSONS). The loop scan (`test_features`) found the wait
  for the last ripple: listed as one that runs briefly, ending by itself.
  And on the old code one failing check left its first find running, which
  held the next tests' finds and failed them too: each threaded test now
  joins its finds at the end, failing or not (`alongside`).
- **#41's CI:** 15 of 15 on c65fc18.
- **#41 on the AIO** (its assistant, read-only, 12:13-12:27, from a source
  copy of c65fc18): the order at this boot's login, from the journal and
  logind - the session listed; 1.747 s later "Running GNOME Shell", just
  before the backend places the pointer; at 2.510 s `wayland-0` (XWayland's
  X socket 0.6 ms before it); "GNOME Shell started" at 6.814 s. So the
  half-second watch finds the socket 2.5-3.0 s after the session and
  3.8-4.3 s before the shell is ready. The session is the active one by
  then: GDM 50 starts a Wayland user session in its NEW_VT mode, switching
  to the session's VT (`VT_ACTIVATE`, then `VT_WAITACTIVE`) before it starts
  the session's programs, and logind's active session follows the VT
  (v259, `seat_read_active_vt`). xrandr: one monitor, marked "+*". The new
  functions on its real data: the main monitor found; with one monitor,
  the first display, (1728, 972); the session's id; one socket. Tests on
  its Python 3.14.4: the new file, 26 passed; the whole suite, headless
  2,425 passed, 344 skipped, and with xvfb-run 2,676 passed, 99 skipped, no
  failure - 26 more than c6fba32's runs, the skips unchanged.
- **The laptop:** ruff clean; `test_find.py` 44 passed. The full suite:
  2,853 passed, 7 skipped, in 14 minutes.
- **Not yet on the AIO:** two shakes within 2 s, two ripples - with the
  next builds, a check by hand.

## 2026-12-24 (midday) - the pointer put in step at a start and a login (#41); #40 live on the AIO

- **#40 live on the AIO** (its assistant, with the maintainer's yes and
  hand, 11:25-11:26): the probe sent in the morning had a slip that ended
  its reader at the first frame (its sink wired to itself; LESSONS); the
  assistant found it, fixed the one word in a copy of its own and fed it
  fake frames before the run. Then the capture from c6fba32 against the
  real pointer (a full-screen Tk window): a 1,546 px move between pauses,
  0.06 px apart at the end; 7,300 px of travel in 3.3 s with no hand-over
  and no edge, within 0.31 px of where it started (median; 90% 0.56, 0.75
  at worst). The probe's own "67 px" is a move with two hand-overs inside
  it, which the probe does not hear of - the service's capture does
  (`note_injected`): the replay's finding, seen live. Its capture started
  at the screen's centre, (914, 423) from the pointer: what #41 is for. A
  second *find the pointer* 1.5 s after the first was dropped again (#42).
- **#41, where:** Mutter's source, read at each version (GNOME/mutter on
  GitHub, by tag): a new desktop's pointer starts nine tenths of the way
  across and down the primary monitor - in 3.36, 3.38, 42, 43 and 44
  (`reset_pointer_position`, a warp) and in 45, 46, 50.0 and 50.1
  (`init_pointer_position`); under X11 too (46: the X11 seat's
  `init_pointer_position` is an XIWarpPointer; 42: the warp). Not the
  middle, as first assumed (LESSONS). The primary: under Wayland, Mutter
  sets XWayland's RandR primary to its own primary monitor
  (`meta_xwayland_set_primary_output`, at start and on every change), so
  xrandr's "*" is that one.
- **#41, when:** Mutter 50.1's `meta_context_setup` makes the backend, and
  its initialisation (`meta_backend_initable_init`) places the pointer;
  `meta_context_start` then makes the Wayland compositor - XWayland's X
  socket (`meta_xwayland_init`), then `wayland-0` - and the display after
  it. logind's session is made before any of it (PAM). So the step waits
  for the session's `wayland-0`, watched every 0.5 s between the
  displays' looks, with logind asked again then (its answer is cached for
  3 s).
- **Tests, written first:** `test_pointer_start.py`, 26; on f8e4e57 (#40,
  without this) 25 fail - the 26th checks that a logout triggers nothing.
  Each guard taken out once, in a copy of the tree (the real files never
  written), 21 in all, every one caught: the drag; the driver; once per
  session; the pixel-off move; GNOME's spot; the first look at 2 s; the
  remote cursor; the wait for the desktop; the watch between looks; a
  start never seen; logind asked again; the baseline across a look; a
  logout taken for a start; the wait cut short; the main display; the
  newest desktop kept; the main monitor not compared; the login screen's
  socket; `forget`; xrandr's "*"; the box's coordinates.
- **Caught on the way:** the new attribute was first named `sessions`,
  which the hub's link sessions already are, set later in `__init__`
  (LESSONS). And the loop scan (`test_features`) finds a loop by its
  sleep: the displays' loop keeps its own, in half-second slices on Linux,
  with a check (`_desktop_started`) rather than a loop inside it.
- **The laptop:** ruff clean; the related files (node, live, signs, multi,
  features, clipboard, capture, find, reconnect, arrangement, service, cli,
  agent): 552 passed, 1 skipped. The full suite:
  2,844 passed, 7 skipped, in 16 minutes.
- **Not yet on the AIO:** the step itself, with the next builds - after an
  update made while working, one jump and then the sign at the pointer; at
  a login, nothing visibly moving and the sign at the pointer.

## 2026-12-24 (late morning) - the sign far from the pointer on the AIO: cause, fix, measured

- **Reported** by the maintainer after the morning's installs: on the AIO,
  *Copied* showed far from the pointer.
- **The cause** (the code, and the AIO's answers): the AIO's own mouse moves
  the pointer, and Nishro Link reads only its counts; the capture added them
  up, while GNOME moves the pointer by libinput's acceleration. There: GNOME
  50.1 on Wayland, one 1920x1080 monitor at scale 1, accel-profile
  `default` (adaptive) at speed 0, neither mouse with a MOUSE_DPI (so 1000),
  libinput 1.31.1. Driven from the laptop, the AIO's pointer is put in place
  exactly (absolute moves): only its own mouse drifted.
- **Measured there** by its assistant, the maintainer's hand on the mouse
  for 29 s: every frame of the mouse (evdev), libinput's own numbers for
  each (`libinput debug-events`, at GNOME's profile and speed) and the
  pointer (a full-screen Tk window). The counts added up ended 594 px from
  the pointer, 993 px at most.
- **The fix** (`fix/linux-pointer-acceleration`): `link/pointer_accel.py`,
  libinput 1.31.1's mouse filters ported (the filter files are the same in
  1.33.1, by diff); `capture_linux` gives it whole frames at their kernel
  times, only the frames the desktop saw, with GNOME's settings and udev's
  MOUSE_DPI.
- **The port against libinput itself:** the recording's 2,185 frames that
  libinput saw (it started 10 frames late; the assistant found it and lined
  the two up) replayed through the port. Every frame matched libinput's
  numbers within its two-decimal printing (largest difference 0.006 px);
  summed over the run, (-0.01, +0.07) px.
- **The probe's 351 px, explained:** libinput's own numbers added up ended
  351 px from Tk's pointer. The service's journal (read by the AIO's
  assistant) has control going to the laptop and back 9 times in the 29 s,
  and at each return the service put the pointer where the cursor came in:
  an absolute move, which no mouse frame reports. The probe's sum never
  heard of those; the capture does (`note_injected`). The service puts the
  pointer there 30-45 ms before it lets go of the mouse, so no frame comes
  between the two.
- **The whole recording through the capture itself** (a replay here): every
  frame into `LinuxCapture._handle` as evdev events at its kernel time, and
  at each return the place the service put the pointer, just before the
  first frame after it. Against Tk's 1,668 positions while the cursor was on
  the AIO: median 0.8 px, 99% 1.3 px (Tk times a position when its handler
  runs, never early; the nearest moment in the 0.1 s before each, 1.4 px at
  worst). Where the mouse rested: 1.0 px at worst. At the end (926.1, 639.4)
  where the pointer was at (926, 639): Tk gives whole pixels. Without the
  returns, the same replay gives the probe's 351 px. So the 351 px came from
  the probe, not from the port or the capture.
- **Seen in the same journal, not part of this fix:** a second *find the
  pointer* 1.8 s after the first showed nothing, and the log gave the wrong
  reason ("not GNOME, or no one logged in"): the first was still holding
  `locate_gnome`'s lock, which it keeps until GNOME's setting is put back
  (1.6 s after the ripple starts). That putting back is also what wrote the
  person's dconf file inside the recording.
- **Tests, written first:** 7 of the 9 new capture tests failed on the old
  code - a quick flick 700 where the desktop puts 880, a crawl 530 for 523,
  a frame as two moves, the edge's last move without its x, a 1600-dpi mouse
  820 for 880 - and pass with the fix; 2 more and 6 on GNOME's settings
  after. Each guard taken out once, to see a test fail: grabbed frames fed
  to the acceleration; settings not reaching a mouse already moving; the
  position moved while the mouse is left with the desktop; a replaced mouse
  keeping the old one's dpi. 42 tests of the port's numbers, worked out by
  hand from libinput's formulas.
- **The laptop's full suite:** 2,816 passed, 7 skipped, 2 failed.
  `test_features` caught the new loop that reads GNOME's settings, not yet in
  `features.LOOPS`: it is listed now (`ALWAYS`: the pointer's place decides
  the edges in Lite too), and the feature, capture, port and package tests
  pass (155). The other was `test_inject_win`'s exact-pointer test, which
  fails while the service runs on the laptop: the pointer landed off the
  desktop at (-124, 741). Ruff clean.
- **CI on #40 (c6fba32):** 15 of 15.
- **The AIO, from a source copy of c6fba32** (Python 3.14, nothing
  installed, its service untouched): the fix's four test files, 155 passed.
  The whole suite headless: 2,399 passed, 344 skipped. With `xvfb-run`:
  2,650 passed, 99 skipped. None failed in either. That is 61 more passed
  than 3eec416's runs, exactly the new tests, with the skips unchanged.
  Then the fix's own code was run as the person on the real machine: udev's
  entries for both mice (no MOUSE_DPI, not a trackpoint), and GNOME's
  settings read as ('adaptive', 0.0), not read again when nothing changed.
- **Found while checking, now in the limits:** the place starts at the
  screen's centre when the service starts, so after an update made while
  someone works, the sign can show away from the pointer until it next
  crosses or meets an edge. In every version.

## 2026-12-24 (morning) - 1.2.0 installed on both, as a user would

- **The laptop:** the Release run's setup (sha256 below), run over the
  1.0.1 setup's install, which held a development build (`fe891c7`): one
  UAC prompt, the wizard through, 37 s. Windows lists 1.2.0. The service
  started again, then the desk agent, the tray (started by the setup, as
  the person, without signing out) and the window (*Open Nishro Link* at
  the end). The install log: every step 0 but the removal of the old
  firewall rules by name, which ends with 1 when a name has no rule, as at
  every install; the new rule's step 0. The AIO, still on its development
  build then, connected 3 s after the service started (password verified
  both ways).
- **The AIO:** the `.deb` with `apt-get install` through `pkexec`, the
  maintainer typing the password: "Unpacking nishro-link (1.2.0) over
  (1.2.0~dev)", 19 s, exit 0. `dpkg --verify`: every file as packaged. The
  service started again (a new process), the tray again as the same person
  (a new process, the same second), the paste helper and the drag picture
  started (Full); connected to the laptop 1 s after the service started.
  No error in the journal.
- **Seen there, none a failure:**
  - At the connect the pointer was on the laptop, so for under a second the
    AIO's own keyboard and mouse went there, until its own mouse moved and
    took the pointer back (claim: motion) - typing goes where the pointer
    is.
  - The journal has a `runuser` session opened and closed every 3 s, before
    the upgrade and after it: the look at the monitors (`xrandr` as the
    person; every 3 s in Full, 15 s in Lite) - about 2,400 lines an hour,
    and a program started each time. Not new in 1.2.0 (STATE, Open).
  - Memory, 1.5 minutes after the start: the service's unit 66 MB (the
    service and its two helpers; RSS: service 42, paste helper 32 + 5,
    drag picture 55), the tray 59 MB RSS. The old service over 3.5 days:
    a peak of 37.5 MB, with no helper running at the upgrade; CPU 3 h 42 min,
    about 4.4 % of one core on average. A snapshot against a peak: to read
    again after some hours.
- **Next:** the checks by hand (RELEASING.md section 3).

## 2026-12-24 (before dawn) - 1.2.0's builds, made and checked

- **CI on `main` with the stack (f980e9a):** 15 of 15.
- **CI on #38, the release's preparation (7ac18e2):** 15 of 15. Merged
  (3afa871). Then the 25 branches of the merged pull requests deleted,
  each only while it still pointed where it had at its merge; the eight
  of #5 and #7-#13, closed without a merge, kept.
- **The Release workflow, run by hand on `main` (3afa871):** the Windows
  and Linux jobs built, the publish job skipped - no tag, nothing
  published. `NishroLink-Setup-1.2.0.exe`, 14,260,192 bytes, product and
  file version 1.2.0, not code-signed; `nishro-link_1.2.0_all.deb`,
  540,402 bytes. sha256:
  `a8801d9ba26afa628acf3745289bf54f531142615b2659817917a57f96c8ef1b`
  (setup), `3cdc77aca6906aeb2e90d0f826435eac1929ad22d76c6b8b96b0237152b2e64f`
  (.deb).
- **Windows Defender** (signatures 1.467.135.0), both files: no threats.
- **The AIO:** the `.deb` downloaded and checked there, not installed.
  Size and sha256 as above; version 1.2.0, with the same dependencies as
  the 1.2.0~dev build installed there (apt needs nothing new), and an
  upgrade from it; the same 99 files and 44 folders as the 1.2.0-dev
  `.deb` of 2026-12-23, all owned by root, no links or special files,
  every md5sum right; its maintainer scripts byte for byte the installed
  ones; its Python the code the whole suite ran on (3eec416), with
  `__stage__` "" the one difference.
- **Next:** the maintainer installs both, as a user would, and makes the
  checks by hand (RELEASING.md section 3); then the tag `v1.2.0`.

## 2026-12-24 (after midnight) - the stack merged; 1.2.0 prepared

- **CI on #37 (3eec416):** 15 of 15.
- **The laptop's real pointer and clipboard**, with the maintainer's yes
  for the night: `test_inject_win` and the six paste and clip files at
  3eec416, the installed Nishro Link running - 220 passed in 95 s.
- **The AIO, the whole suite from a source copy of 3eec416** (Python 3.14,
  nothing installed): headless, 2338 passed and 344 skipped (245 for no
  display, 96 Windows only, 3 needing root or a LAN address), none failed;
  with a display - `xvfb-run`, kept off the real screen, clipboard and
  session bus - 2589 passed and 99 skipped (the Windows ones and the same
  3), none failed. Its service untouched.
- **Seen there, not a failure:** `test_it_listens_on_loopback_only` skips
  on the AIO. Its name resolves only to 127.0.1.1, the usual Debian and
  Ubuntu setting, so `my_addresses()` finds no address (STATE, Open).
- **The stack collapsed from the top**, #37 into #36 down to #15 into #14,
  with Rebase and merge, in six minutes: each merge only once that pull
  request's head had exactly the stack top's tree (`b8280a0`), and with
  `--match-head-commit`. Each merge started a run on the pull request
  below; the 21 that the next merge made pointless were cancelled. #14
  then held the same 44 commits, in the same order, with the same tree.
- **CI on #14 with all 44 commits (0657319):** 15 of 15. Merged into
  `main` with Rebase and merge (f980e9a, the same tree). #5 and #7-#13
  closed as included - GitHub closed #5 itself, as #14's text says
  "Close #5", a closing keyword.
- **The release's pictures**, their tools run again. Kept where the window
  changed: Settings, now three pictures (two more cards, Performance and
  Developer options, and a switch for Bangla); the tray menu (Lite mode
  in, *Find the pointer* gone); Help (1.2.0, no "Dev"); and the README's
  Settings and Help. The 16 others differed only in noise - the info
  icons' anti-aliasing, a caret, the log's times, a hover - and were kept
  as they were. `make-icons.py` changed nothing.
- **shot_tray.py had stopped working** (`KeyError: 'find'`): *Find the
  pointer* left the tray menu on 2026-10-22 and the tool still looked for
  it. Fixed; its numbers follow the manual's list (LESSONS).
- **A test for the release's names:** when `__stage__` is empty, the App
  Center's newest `<release>` is this version, with CHANGELOG's date for
  it. It failed first (the newest was 1.1.0, never released) and passes.
- **The whole suite on the laptop**, with this preparation and
  `test_inject_win` included: 2758 passed, 7 skipped, in 12 minutes. The
  slowest test (75 s), `test_each_window_gets_a_token_of_its_own`, waits
  out the helper's 25-second accept three times, as it has since October:
  a shorter wait in that test alone would save it.

## 2026-12-23 (late night) - two limits' dot, encoded once (#37)

- **Found by chance**, reading the cards' code for #36: `_limits` in
  ui_tk.py joined two limits with a "·" whose UTF-8 had been encoded a
  second time (bytes c3 82 c2 b7), since 95c65f7 (2026-09-27; v1.0.0 and
  v1.0.1 have it). A card whose device may neither take control nor be
  controlled read: cannot take control, an "Â", the dot, cannot be
  controlled. Every tracked text file looked through: that line, nothing
  else.
- **The tests first:** the card with both limits shows them parted by the
  dot (before: its text was `cannot take control  \xc2\xb7  cannot be
  controlled`); and `test_text_files` looks through every text file in the
  tree for a run that, encoded back to Windows-1252 or Latin-1, is the
  UTF-8 of one character (before: `link/ui_tk.py:2139`). Its detector has
  a test of its own: it finds a dot, a times sign and a dash encoded twice,
  and not this program's own dot, times sign, status lights or Bangla.
  Both failed before the fix; all pass with it. Ruff clean.
- **CI on #36 (f60edb8):** 15 of 15.

## 2026-12-23 (late night) - a device's card changed in place (#36)

- **CI on #35, squashed into one commit (5c12995):** 15 of 15.
- **Seen:** what #35 left of a device coming or going was the device cards
  built again - every one, as the cards' "built from" check included each
  device's `online`. A card is a dozen widgets (the test counted 12, where
  #35's entry first said about 20), each a window of its own on Windows.
- **Tried in scratch first** (the flipped card's picture and state line
  set in place, monkeypatched): Devices 487-1252 -> 18-49 ms, the Overview
  about 60% less; with the cards left out entirely, the Overview's look
  still took 45-52 ms - its other labels.
- **The tests first** (test_ui_tk): a device flipped online, offline and
  online makes and destroys no widget, and its card then equals the same
  card built afresh - kind, text, colours and the picture's shapes of every
  widget in it; a device's two displays moved from side by side to one
  under the other (sizes the same) redraw its picture, in place. Before the
  change: 12 widgets destroyed and 12 made at each flip, and the picture unchanged after the displays moved.
  Run on a checkout of #35: both fail; on #36: both pass.
- **Measured, #35 against #36, back to back:** a device online or offline,
  the Overview 135-323 ms -> 47-49 ms, Devices 261-276 ms -> 32-42 ms. A
  second pair, with the laptop busier, rose on both sides (136-308 and
  266-609 ms against 49-159 and 67-84).
- **The six window test files:** 215 passed in 8 min 44 s; the displays
  test, written while that ran, passed on its own. Ruff clean.

## 2026-12-23 (late night) - the theme's buttons, drawn faster (#35)

- **CI on #34:** 15 of 15.
- **Followed up from #34's "seen on the way":** after a look where a device
  came online or went offline, Tk worked 0.9-1.1 s on the Overview and
  2.1-2.4 s on the Devices page - real CPU in the window's thread (719 ms
  of CPU for 727 ms of clock), not waiting. Python's profiler: everything
  inside `update()`. Taken apart: the device cards' rebuild; on the Devices
  page even a 1-px frame added to the list cost 640 ms (a whole-page
  repaint, no scrollbar flip-flop: one scroll update, five Configure
  events). Each widget's repaint timed on its own (`RedrawWindow`, then
  `update()`): ttk buttons 62-125 ms each, labels, frames and canvases
  under the 16 ms the timer sees.
- **Why:** Sun Valley's button picture is 20 x 20 with a 4 px border, and
  ttk repeats its edges and middle to fill the button, one
  `Tk_RedrawImage` per piece, at every redraw; the flat button's rest
  picture, `empty`, is 10 x 10 with a 2 px middle. Measured with one
  button, the old theme (CPU per redraw): a button 5 ms at 100 x 32 to
  32 ms at 800 x 32, a flat one 27-238 ms; Windows' own theme 0.5-1.6 ms
  at any size.
- **Tried in scratch first**, the pictures repeated once at load: the same
  sizes asked for, 36 screen grabs pixel-identical, a button 1-5 ms.
- **The tests first** (`test_ui_theme`), from what the theme hands ttk -
  recorded while `sv.tcl` loads, in a Tk of its own: at the sizes the
  windows use, a control takes at most 9 pieces, the widest box 30 (before:
  a 150 x 32 button 56, a flat one 1,022, a 200 px box 105, the scrollbar
  65-112); each tiled picture is its sprite repeated the way ttk repeats
  it, every pixel; each element asks for its original picture's size. All
  three failed on the old theme, and pass on the new.
- **The look, end to end:** every themed control the windows use, in up to
  six states, both modes, drawn with the old theme and the new and grabbed
  from the screen (1180 x 700): no pixel differs. One grab differed in an
  empty corner - a grab of the new theme against itself showed the same, so
  something on the screen; two fresh pairs, identical.
- **Measured, old theme against new, back to back** (the laptop quieter
  than earlier in the evening, when the same build took 4.2-6.8 s):
  - a button's redraw 5.2-31.8 ms -> 1.6-7.3 ms, 2-8 times less at the
    same size (the 5.7-7.3 ms at sizes beyond the tiled picture's, 800 px
    wide or 64-128 px tall, which the windows have none of); a flat one
    26.6-237.5 ms -> 2.6-3.6 ms, 7-77 times less;
  - a device online or offline: Overview 391-418 ms -> 120-125 ms; Devices
    721-1164 ms -> 227-244 ms - the rest is the cards' rebuild: a dozen
    widgets a card, destroyed and made again, each a window of its own
    ("about 20" was written here first; #36's test counted 12);
  - a whole page's repaint: Devices 562-703 ms -> 62-94 ms;
  - the window built: 1.85-1.89 s -> 1.49-1.54 s;
  - memory, the window shown: private 38.1-38.4 MB -> 39.7-39.9 MB. The
    first tiled sizes (buttons 200 px, boxes 410 px) cost 2.3 MB; fitted to
    the sizes the controls usually are (152 and 210), 1.5 MB.
- **The six window test files** (test_ui_tk, _help, _pair, _device,
  _arrange, _theme): 214 passed in 8 min 54 s (13 min 3 s for #34's 211,
  with the laptop busier). Ruff clean.
- **CI, first run: 13 of 15.** The two jobs with the systems' own Python
  and libraries (Ubuntu 20.04, Debian 11) have no Pillow, and the three new
  tests imported it; the 2582 others passed there, as on #34. Now the
  sizes come from Tk, the pixel test skips without Pillow, and those two
  jobs install their systems' own (`python3-pil`). Checked with Pillow
  hidden: two pass and one skips on the new theme, all three fail on the
  old. **Second run: 15 of 15**, both old systems 2585 passed (python3-pil
  7.0.0 on 20.04, 8.1.2 on Debian 11: the pixel test ran there). Squashed
  into one commit (the maintainer's choice).

## 2026-12-23 (night) - an open window's cost while nothing changes (#34)

- **CI on #33:** 15 of 15.
- **Seen while finding #32's cause:** the main window, open and untouched,
  kept the Tk thread at about a fifth of a core. Split three ways on the
  laptop, 10 s each: a bare Tk window 0.0%; this window with its status
  refresh stopped, 0.0%; as it runs, 9-24% (the laptop's load varies). The
  refresh itself took about 6 ms; the rest was Tk drawing what it set.
- **Why:** each 0.7 s look set every label, status light and figure again,
  and Tk redraws at every set, the same value or not. Measured with a
  small window: a label given its own text 0.53 ms with the redraw, a ttk
  button its own state 1.1 ms, a canvas item its own colour 0.45 ms -
  against under 0.01 ms to read each.
- **The test first:** after a look, a second look at the same status - plain,
  with something in every part of the window, and as a refused member; on
  the Overview and the Devices page - records every change it asks of Tk.
  Before the fix: 34 on the plainest (every label, light and figure, three
  settings, the arrangement's buttons). After: none. A variant with each
  case in its own window showed the same, and was folded into one window
  (7 s to build each).
- **Idle CPU, the window as it runs:** before 23.7%, 10.6% (10 s) and 20.7%
  (30 s); after 0.3%, 0.2%, 0.8% (10 s) and 0.5% (30 s) - the 30 s pair
  back to back, the same minute.
- **Results:** all six window test files, 211 passed in 13 min 3 s. Ruff
  clean.
- **Seen on the way, not changed here:** building the window took 6.8 s,
  and after a look where something did change (a device online, a setup
  box shown), Tk then worked 1.4-1.9 s before the window was idle again.

## 2026-12-23 (night) - windows that blinked (#33)

- **CI on #32:** 15 of 15 - the new check that no window outlives its test
  passed on every system, so no other test leaves one open.
- **Reported by the maintainer:** in some windows, "like connecting popup
  or password entering", the window "goes and comes very quickly". Two
  causes found in the code, each shown by a test before the fix:
  - *Add a device*, while it connects, looks at the attempt every 150 ms
    and built its list of steps anew each time - every label a window of
    its own on Windows, torn down and made again. The test follows an
    attempt for 0.6 s: the rows were new ones after it (`!frame5` had
    become `!frame17`: three rebuilds).
  - A box with grey example text (the password, a name, an address): the
    text is a label laid over the box. Simulated with the crossing events
    Windows' Tk sends, no pointer moved: on the text, the box's `hover`
    state was gone - ttk acts on the Leave "for a child" that bindings
    never see - while the label stayed lit. Crossing the text, the box
    blinked between its two looks.
- **The fix:** the steps are made once and changed in place
  (`ui_kit.put`: configure only what differs); the example's Enter sets
  the box's hover state before anything is drawn.
- **Results:** both new tests failed before the fix and pass with it;
  `test_ui_pair`, and the field tests: 39 passed. All six window test
  files: 210 passed in 14 min 20 s. Ruff clean.

## 2026-12-23 (evening) - the window tests: four windows never closed

- **CI on #31:** 15 of 15 - the three Windows jobs ran its clipboard tests.
- **The two window tests that failed** in the afternoon's full run
  (`test_ui_tk`: *a declined permission prompt*, *a network Windows still
  calls Public*) were first put down to their wait: `_until`, 100 rounds
  of 20 ms, for an answer that comes from another thread. It waits by the
  clock now (below), and that was not the cause: with 10 s, two runs of
  `test_ui_tk` and `test_ui_help` each failed one of the network tests,
  and three runs never finished - an `update()` in the fixture ran for
  minutes. The tracebacks showed only `update()` itself.
- **The cause, found by a probe** (a pytest plugin, not committed, that
  timed every `update()` and counted the Tk callbacks in it): no
  `update()` over 3 s in the first 67 tests. Then four Quit tests each
  replaced the window's `close()`, to see that Quit calls it - and the
  fixture's teardown called the replacement, so those windows were never
  closed. They stayed on screen, each refreshing every 0.7 s, for the rest
  of the run. The next window's first `update()` took 4.5 s with one of
  them open, 7-8 s with two, 10-14 s with three, 48 s with four. In a
  12 s `update()` the window's message is shown and cleared again by its
  8 s timer before the test can look - at any length of wait. The leak is
  from 1.1.0 (October); the night's full run, with it, took 18 minutes.
- **Shown first:** a check in `conftest.py` that every window a test opens
  is closed when it ends. Without the fix it failed exactly those four
  tests ("windows still open after the test: ['.!toplevel']"; the Quit and
  network tests around them: 7 passed, 4 errors).
- **The fix (#32):** the fixture closes the window with the class's own
  `close()`, which no test replaces; the check stays.
- **And the waits, by the clock** (the change first asked for; kept for
  what it shows): `_until` waits 10 s by the clock, as the other test
  files' waits do; a wait that holds ends at once. A new test, the person
  answering Windows' prompt after 3 s, failed on the old wait in 4 runs of
  5 - the fifth passed in 3.36 s, its 100 rounds stretched past 3 s - and
  3 of 3 with the deadline set to the old 2 s by the clock. Two more waits
  for another thread failed when that thread was made late on purpose (a
  scratch test, not committed): `test_control_api`'s removal test, 100
  rounds of 10 ms for a channel closed 1.5 s late; `test_inject`'s
  brightness test, 50 ms of sleep for "PowerShell is running", with the
  worker started 0.3 s late - one run where two were due. Both now wait
  by the clock, the second for an Event its fake PowerShell sets; both
  pass made late.
- **Results:** with the fix, all six window test files in one run, under
  the probe: 208 passed in 11 min 55 s, and no window was left over after
  any test. Three `update()`s took 3.1-4.6 s, each with 0.1 s of it in
  Python callbacks - Tk itself, on a busy laptop. Before the fix,
  `test_ui_tk` and `test_ui_help` alone never finished in 30 minutes,
  three runs of three. `test_ui_theme`, `test_control_api` and
  `test_inject`: 160 passed. The new test: 3 of 3. Ruff clean.
- **Seen on the way, not changed here:** one window, open and idle, keeps
  Tk busy - 21% of a core on the laptop over 30 s, while its status
  refreshes took 6 ms each (42 of them). Four left open come near a whole
  core: enough to stall a busy laptop, not an idle one. Looked at next,
  as its own change.

## 2026-12-23 (afternoon) - a paste test on #30, and a clipboard another program has open

- **CI on #30** (the lock): 14 of 15. The red, Windows 3.11:
  `test_paste_win.py::test_a_copy_done_without_a_file_does_not_leave_explorer_waiting`,
  "timed out waiting for the promise". Not #30's: nothing of the paste uses
  the window channel. The first time in about fifty Windows jobs since #18
  added it. (Not the paste test #27's first run timed out in: that one is
  the service's side, with no clipboard, and still unexplained.)
- **The cause, shown here.** The helper puts a promise on the clipboard
  with one call (OleSetClipboard), and Windows refuses it while another
  program has the clipboard open (CLIPBRD_E_CANT_OPEN): a clipboard manager
  reading the last copy, the desk agent looking at it, in CI whatever had
  it just then. At that one refusal the promise was dropped - the service
  heard "released", a paste gave what was there before, and nothing said
  so. With the test holding the clipboard open as the offer came, the
  helper said "released" at once. Not proven that CI met exactly this; it
  is the one way the code had of losing an offer.
- **Measured first:** does the clipboard's change count
  (GetClipboardSequenceNumber) move when a program fills in, on being
  asked, a copy it made earlier (delayed rendering)? No: 868 before the
  read, 868 after. Emptying and setting moved it by one each, and closing
  by three more (most likely the text forms Windows adds itself). So a
  count that moves while a promise waits means something was copied here.
- **The fix (#31):** refused, the promise waits and is tried again at each
  of the helper's looks (300 ms), never with a wait in between, for at most
  3 s (`PUT_S`); it gives way at once if something is copied here
  meanwhile, which is newer and what a paste must give. Given way or given
  up, the service's log says so: on Windows the helper's own output goes
  nowhere, so it sends a line for the log (`log {msg}`, which an older
  service ignores).
- **Tests:** three with the real helper and clipboard, the test holding the
  clipboard open - the promise goes on once it is free, and a paste gets
  the list; a copy made meanwhile is not put over; refused for too long,
  let go of, with 0x800401D0 in the log - and one for the broker: one line,
  at most 400 characters. All four failed without the fix, the first as
  "dropped at the first refusal", the others for want of the log line. With
  only the change-count check taken out of the fix, the second still fails
  ("timed out waiting for the offer to give way"): it guards the overwrite,
  not just the log. Both paste test files: 77 passed.
- **Full suite** (`test_inject_win` left out: the laptop was in use):
  2,700 passed, 7 skipped, 4 failed, in 2 h 9 min (the night's took 18;
  the laptop was busy, its processor at 79% as the run ended). None of the
  four reaches the paste, and each passed when run again. Two are
  `test_window_win`'s Shift and Caps Lock tests, "HIJ" for "HIj" and "AB"
  for "Ab": the pair LESSONS records for Caps Lock on. It was off when
  looked at after the run, and the four Ctrl, Shift, Caps Lock and Alt
  tests then passed twice. Two are `test_ui_tk`'s *a declined permission
  prompt* and *a network Windows still calls Public*: the window's answer
  did not come within the test's 2 s. The window waits for it with no
  deadline, and nothing was found that could write over it; alone, the
  five network tests passed three times of three. A longer wait in those
  two tests would be a change of its own, not made here. Ruff clean.
- The tests' borrowed clipboard puts an image back too: the laptop's held
  one all through, and it was there after each run.

## 2026-12-23 (midday) - a test failing now and then, and the window channel's senders

- **CI on #27-#29**, the runs after the morning's push: #29 green, 15 of
  15. #27 and #28 one red each, the same test on two systems, Linux 3.14
  and Windows 3.12:
  `test_winmove_live.py::test_a_frame_already_open_is_taken_away_when_a_message_will_not_read`,
  `assert 'dropped' == 'failed'`. #29 holds the code of both and passed,
  and #27's code had passed the night before; the test failed in none of
  the night's other runs - 2 hits in about 140 test jobs.
- **The cause, proven.** The test sends its bad frame from its own thread
  while the session is sending a picture on the same channel, and
  `BinChannel` said one thread sends. A frame numbered first can then be
  written second, and the far end refuses it as out of order - so away
  ended "dropped" (the channel broke), not "failed" (the peer sent
  nonsense). Left to chance it never failed here in 300 runs (the window
  is microseconds wide); with home paused just after numbering its first
  picture, 20 of 20 ended "dropped", away's log saying "a frame that was
  altered, replayed or out of order". With the fix, 20 of 20 "failed", as
  the test expects.
- **Where the program itself had it.** On the network each window channel
  has one sender: the relay passes each direction on a thread of its own,
  and other threads only ever close it. But the loopback channel in a
  moved window's own process has several. A line for the log goes out from
  whichever thread logs - the look for Avro Keyboard, made at the first key
  typed into a moved window, always logs once; hiding the window logs from
  a thread of its own just as the first, whole picture goes - and away
  acknowledges pictures from its receiving loop while what the person does
  goes from another thread. That socket writes a big picture in pieces
  whenever its buffer is full, so another thread's frame could land
  between the pieces, and the service would have read garbage as a length
  and sent the window home. Never seen on the real machines.
- **The fix (#30):** one lock, held from a frame's number to its last byte
  written. Two tests, each failing without it - "a frame that was altered,
  replayed or out of order", and a log line lost inside a picture
  (`['pic'] == ['pic', 'host_log']`) - and passing with it. The laptop's
  full suite: 2,740 passed, 7 skipped, 1 failed - `test_inject_win`'s
  exact-pointer test, which fails while the laptop is in use (STATE, test
  notes): the pointer landed off the desktop at (-973, 300), moved by
  something else meanwhile. Ruff clean.
- **Not changed:** that loopback socket keeps the 15-second timeout it was
  connected with, a cousin of 2026-10-14's five seconds. Harmless today,
  because a still window sends its whole picture every 10 s, and it is
  also what ends a session whose service has hung. For after 1.2.0.

## 2026-12-23 - Ubuntu's keyboard, the number pad, side buttons, the sign; the pull requests

- **Asked by the maintainer**, for overnight: the AIO's keyboard typing
  nothing while the laptop's mouse drives it; the laptop's number pad on the
  AIO; then the whole of 1.2.0 gone over - accuracy, reliability,
  connectivity, resources, security - and pull requests opened so CI runs.
  Added before he went: a mouse's back and forward buttons, and "a signal
  at the arrow's tail" when a copy, cut or paste has worked, both in 1.2.0.
- **The AIO's keyboard** (`aadd00f`): Linux took every device whenever
  either stream was swallowed. The AIO's own look at its devices while the
  laptop drives: both mice taken, all five devices of its keyboard left
  typing. 7 tests; 8 deliberate breaks, each caught.
- **The number pad** (`fe4d728`) - and Print Screen, Pause, Menu, F13-F24,
  in no table before. 23 tests; 17 breaks caught. **Side buttons**
  (`45ff54a`, `7d32ed1`): 7 tests; 6 breaks caught.
- **The sign by the pointer** (`2bd7936`): 31 breaks caught; drawn for real
  on the laptop - four signs, 60-146 px wide, 27 high. The laptop's full
  suite: 2,684 passed, 5 skipped, 1 failed - a test's list of the switches
  without the new one, corrected, its tests then passing (18 min, Caps Lock
  off).
- **The AIO, from a source copy of `2bd7936`**, nothing installed: 578
  passed, 28 skipped; the slow set 129 passed; `test_dragpic_gtk` with its
  display, 7 passed - the GTK sign's three among them. The copy before had
  three failures: a test helper without `import ctypes.wintypes`, which
  Linux does not import by itself - fixed.
- **Built from `2bd7936`**, locally, nothing published: the `.deb` (523 KB,
  1.2.0~dev, its own checks passed) and the Windows program folder (35.3
  MB; its smoke test passed: it starts, its control page answers, Tk is
  in it). The new modules are in both.
- **The review**, for security: copied files read and written as the
  person, the control API, text from another computer drawn as text and
  never as markup, the password's design (as written: PBKDF2, a PAKE
  next). Found: on Linux the helpers' tokens were on their command lines -
  fixed in #27.
- **Pull requests #14-#27** (STATE). The first CI runs: lint fails on
  #14-#20 (ruff F823, the `--setup` bug that #21 fixes); every Windows job
  on #14-#25 fails one test, the handle's, whose PowerShell printed nothing
  there - #26 asks Windows instead. Everything else passed on each run read:
  Linux 3.10, 3.12 and 3.14, Ubuntu 20.04 and Debian 11 with their own
  Python, the `.deb` and its installs, Windows 3.8 to 3.12 but for that one
  test.
- **#27, helper tokens on standard input**: 13 tests, 13 breaks caught; the
  files it touches, 169 passed. Not yet tried by the AIO's installed
  service: a paste of files there will.
- **The AIO, from a source copy of `b0f5f70`**, nothing installed: the
  files #27 touches, 111 passed, 9 skipped (Windows only); the real
  process test ran there and passed. The `.deb` built from it fetched and
  taken apart, not installed: its checksum as sent, its root scripts, unit,
  udev rule and polkit files byte for byte those installed, its Python byte
  for byte the source's. And it confirmed the finding: after the November
  install, `ps` had listed `--paste-helper <port> <token>` in the open.
- **CI, every pull request read** (03:00-03:35): #14-#25 only the two
  failures above; **#26 green, 15 of 15**. #27's first run failed on every
  Linux Python older than 3.14 - 3.10, 3.12, and Ubuntu 20.04's and Debian
  11's own: the real process test finished its helper with
  `communicate()`, which before 3.14 flushes standard input and raises on
  the pipe the token was given on and closed ("flush of closed file").
  3.14 passed, on CI and on the AIO, which is why no test machine showed
  it. Nothing in the program calls `communicate()` on a helper; `197bc78`
  leaves the process with no standard input, as one started without a
  pipe, so nothing can trip on it, and adds the first real test of the
  installed service's own way: as root, through runuser, as another
  account. It ran in CI's containers, which test as root - the token came
  through runuser, the helper ran as that account, and runuser's command
  line, read by that account from /proc, did not hold it (2,575 passed, the
  98 skips unchanged). 14 breaks caught. **#27 then green, 15 of 15.**
- **Windows 3.11 in #27's first run timed out once** in
  `test_paste.py::test_a_paste_on_the_member_fetches_the_hubs_copy_file_by_file`:
  no "done" within its 5 s; here it takes 0.9 s. Not #27's: that test gives
  the broker its own launcher. Not reproduced: 40 runs of it alone and 3 of
  its file passed here. The test throws the paste broker's log away, so the
  failure could not say where it stopped. Nor was it threads left over by
  earlier tests: counted before each test up to and with `test_paste.py`
  (1,831 passed, 6 skipped), at most 142 at once and 63 at that test,
  every one of them waiting - send loops of channels never closed, the
  hub's 30-second timers - none busy.
- **The suite's one warning, fixed** (#28): a stand-in helper's
  thread raised when the service hung up on it - by design - and pytest
  named the test after it. Before: with warnings as errors, 1 failed every
  time; after, 5 of 5 passed, and test_window_service plus the token tests,
  38 passed, with warnings as errors. Both breaks caught. CI's containers,
  which have GTK and Tk, show five more warnings, none a fault: GTK 3
  calls GTK itself marks deprecated (the drag pad's whole-screen size, the
  sign's window opacity, and that test's) and a Tk variable collected off
  the main thread in a window test (Debian 11 only, when the collector
  runs). For after 1.2.0.
- **The final code, built and checked** (03:36-03:42): the `.deb` (1.2.0~dev,
  537 KB, its own checks passed) and the Windows program folder (35.3 MB,
  smoke test passed), from `197bc78`'s code. The AIO, from a source copy
  of that code, nothing installed, thread exceptions as errors: the files
  #27 touches, 111 passed, 10 skipped (Windows only, and the runuser test,
  which needs root), no warnings. The `.deb` taken apart: against the one
  built from `b0f5f70`, only `window_service.py` differs, and the build
  time in its changelog; its root scripts and the files root runs, byte
  for byte those installed. On the laptop, the test files up to and with
  `test_paste.py` at this code: 1,831 passed, 6 skipped.
- **Commit ids above are the night's.** The next morning #27's two
  commits (`b0f5f70`, `197bc78`) were squashed into one, the
  maintainer's choice, and #28 and #29 moved onto it - no file changed,
  the trees compared.

## 2026-12-01 - lighter helpers, Lite mode, Developer options

- **Asked by the maintainer:** Nishro Link light enough for computers with
  8 GB, the heavy and rarely used features off, and all of it controllable;
  then "focus on building lite mode, and features on/off developer options".
- **Before, on the laptop** (`eee3ce8` installed, one 60 s reading, the AIO
  connected): service 25.4 MB, tray 23.1, paste helper 20.8, desk agent
  20.5 - 89.8 MB private; 1.4% of one core in all.
- **`fix/lighter-helpers` (4cb2266).** Every helper loaded the whole
  program. From source, imports only, before -> after: desk agent 20.0 ->
  12.9 MB, tray 20.3 -> 13.4, paste helper 20.0 -> 11.4, a moved window's
  process 20.1 -> 9.7. A copied 4K image's conversion peaks at 64.4 MB, not
  96.5 (a needless copy of its pixels). Avro is looked for only while
  another computer drives (6 ms every 3 s before).
- **The built program's paste helper**, beside a stand-in for the service:
  14.4-14.5 MB (three runs; 20.8 running now), ready in 0.16-0.29 s, gone at
  once when let go. So the packaged saving is smaller than from source:
  6.4 MB, not 8.6. **The other processes are not measured built, and the
  total in Lite is not measured at all** until it is installed (expected:
  about 55-60 MB).
- **`feat/lite-mode` (fe891c7).** Full and Lite, each with its own switches.
  Dragging off keeps the pointer on that computer while the left button is
  held, with either mouse. The plan had been to play Esc and the release
  for the other computer's mouse; that is right for files, but after a
  selection or a scroll bar Esc can close a dialog, so the driving computer
  keeps the pointer instead. Esc stays for drivers too old to know.
- **Found on the way:**
  - The window never had the switch for moving windows that the manual and
    the changelog describe - not on `main` either; only the control API had
    it. Developer options has it now. **1.2.0 cannot turn the feature on
    from the window without it.**
  - A window refused by a Lite computer lost its reason, 3 times of 3: its
    connection was closed with the sender's first frame unread, which on
    Windows resets it and drops what is on its way. `winmove.refuse`
    reads until the other end has gone, for 2 s at most: 3 of 3 arrive.
  - A switch changed during a drag was first taken up before that drag's
    pad and picture came down; found by reading, now a test.
- **Tests:** each step 1 test failed on the old code, or had nothing to
  run. Then 40 deliberate breaks, one at a time: 37 caught; three more tests
  (dragging on again before the helper goes; a copy as the helper goes; a
  Lite computer's own window), and all 40 are.
- **Full suite on fe891c7: 2574 passed, 5 skipped, 3 failed**
  (`test_inject_win` left out: the laptop was in use). Two, Shift and Caps
  Lock in a moved window, were because **Caps Lock was on**: they fail the
  same way, 3 of 3, on the code before all this (8f85bb2). The third, Ctrl
  in a moved window, failed in that run only; it passed in 3 runs of its
  file and 12 of its own on the new code, and in 3 on the old. Neither the
  test nor `window_win.py` has changed. **Unexplained.** Run these again
  with Caps Lock off.
- **Built:** the program folder (its smoke test passed) and the `.deb` (its
  checks passed; both new modules are in it). The settings page was drawn
  off the screen and looked at: dark, both modes; light, the end of the
  page in Lite.
- **With Caps Lock off** (06:32), all 48 tests of `test_window_win.py`
  passed, Ctrl's included. Why that one failed once is still not known.
- **On the laptop** 06:34 (dev install of `fe891c7`, the installed program's
  checksum that of the build). The AIO, still on its older build
  (`b6a5689`), reconnected by itself 3 s after the service started.
- **Measured there, 10 minutes in each mode** (21 readings each), then put
  back to Full. Private memory:

  | | eee3ce8, nearly 3 h old | Full, new | Lite, new |
  |---|---|---|---|
  | service | 25.4 MB | 24.0 | 25.1 |
  | tray | 23.1 | 17.1 | 17.0 |
  | desk agent | 20.5 | 13.9 | 13.9 |
  | paste helper | 20.8 | 14.0 | not running |
  | **together** | **89.8** | **69.0** | **56.0** |

  The new one was minutes old. **Lite is under its 60 MB.** The paste helper
  went about 12 s after going to Lite, and was back on going to Full. Level
  over each 10 minutes, but for one step of about 1 MB in the service at
  06:52 (in Lite; nothing in the log; level before and after it):
  **unexplained**, and to be looked at over a day.
- **CPU: no saving shown.** 3.27% of one core in Full and 4.03% in Lite,
  against 1.4% in the one reading before - but that had the pointer on the
  AIO, and this time the AIO's mouse drove the laptop nearly all the time.
  By 30 s readings the service went from 0.9% (quiet) to 4.5% (busy), so
  the modes differ by how much the mouse moved. Too few quiet readings to
  compare them (about 1.2% in Full, 1.0% in Lite). And the look for Avro
  runs while another computer drives, so it saves nothing in that use.
- **Not done:** the hand checks (L, M, J, P), the AIO's install and
  measurements, and a computer with 8 GB. The maintainer has put all of it
  in 1.2.0.

## 2026-11-29 - the Windows service grew to 1 GB

- **Reported by the maintainer:** Nishro Link at 700-999 MB of RAM "on a
  fresh start". The service held 1,031 MB private (84 MB of it in its
  working set); the tray 24 MB and the desk agent 21 MB, both about 7 hours
  old. Not a fresh start for it: Fast Startup was on, that day's start was
  boot type 0x1, and the service had run since the last full start five
  days before.
- **Cause, measured:** `bangla_gate.running_programs`, every 3 s, makes a
  ctypes type inside the function and passes it to `ctypes.POINTER()`,
  which keeps it for ever (Python 3.11's `_pointer_type_cache`). Alone in a
  test process, 1,500 looks: +10,756 KB (6.7-8.5 KB a look over the run)
  and 1,501 types kept, a full collection before each reading - so not the
  collector's raised thresholds. The type and library made once: 0 KB,
  0 types. Awake 113.7 h since the full start (QueryUnbiasedInterruptTime)
  is about 136,000 looks: 890-1,140 MB, against 1,031 MB held. A second,
  smaller leak is not ruled out; watch the service after the fix.
- **Where:** Windows only (elsewhere the function returns at once). Not in
  1.0.1 or on `main`; in the Bangla pull request (#7), so it would have
  shipped in 1.2.0. A moved window's own process runs the same gate.
- **The same pattern, found by a scan of the source, then measured:**
  `userdirs._windows_known_folder` leaked too (600 calls: +4,508 KB, 600
  types), but only when files are copied, pasted or dropped. `jpeg.py`'s
  encoder does **not**: its type is only in an array, which is freed (600
  times: none kept), and the program makes that object once. Left alone.
- **Fixed** (`fix/avro-check-leak`): both types made once, at the top of
  their modules. The real code again: 1,500 looks 0 KB, 0 types; the folder
  +68 KB in the first 1,000 calls, then 0 KB through 6,000. Tests
  (`test_ctypes_types.py`): both calls again and again, counting the types
  left alive, and a scan of the source on every system; all three failed
  before the fix, and the scan itself is tested. Full suite: 2487 passed,
  5 skipped (`test_inject_win` left out: the laptop was in use).
- **On the laptop** 22:02 (dev install of `eee3ce8`, the installed program's
  checksum that of the build): the service 1,035 MB before, 23.6 MB just
  after; the AIO reconnected by itself 9 s after the service started. A
  fresh start proves nothing, so its memory was then recorded.
- **Watched for 3 hours** (22:03 to 01:03, 37 readings, awake throughout,
  the same process): about 3,600 looks, which the old code would have
  turned into 24-31 MB. The service went 24,128 -> 26,076 KB: +1,368 in the
  first 5 minutes (starting up), +580 in the rest, +32 in the last 1.6
  hours. Handles 328-333 (2 more from 23:28, then level), threads 23-26. **The leak is
  gone, and the service shows no second one** - in light use: the pointer
  crossing now and then, and text and images copied. Not covered: moved
  windows, drags, files sent, days of running.
- **The other three processes together** 65,828 -> 67,752 KB, in two steps
  with level readings between: +944 at 23:13 (nothing in the log then;
  cause not known), and +1,400 left after two images of 2 MB were copied
  (00:38, 00:39). The images' conversion does not leak: `_dib_to_png`
  alone, on a made-up picture that makes a 2.1 MB PNG, 120 times: +88 KB,
  none of it after the 40th. Reading the clipboard and handing the image to
  the service were not in that test. Look at these processes again after
  some days.

## 2026-11-21 - a key stuck down, and a copy that did not go

- **Reported by the maintainer, from use:** Ctrl sometimes stays pressed
  without being held - scrolling zooms the page - until Ctrl is pressed
  once (not every time; perhaps after long use; which computer not known);
  and a copied text, very rarely, does not go over.
- **The key, by reading:** each key event went where the pointer was at
  that moment, so a key held across a crossing had its release sent to the
  other computer - on Windows swallowed by the hook, on Linux behind a
  grab taken while it was held - and the computer that saw it go down
  never saw it come up; the other way round, the other computer kept it.
  And a stall of a few seconds filled the send queue, which shed its oldest
  frame, a release as readily as a position (the laptop's log: the link
  dropped about ten times in three days).
- **The copy, by reading:** the desk agent's "busy - look again" (another
  program holding the clipboard, as a browser does a moment after Ctrl+C)
  crossed to the service as None, the relay's "no answer", and was taken
  for an empty clipboard: the copy was marked as seen. "the desk agent did
  not answer a read" three times in the laptop's log.
- **Built** (`fix/clipboard-busy-read`, then `fix/keys-release-where-pressed`
  on it): busy and no answer mean look again, said once a run; a key
  belongs where it was pressed until let go (the maintainer's choice) - in
  the core, the Windows hook, and on Linux a keyboard taken once the keys
  held there are let go, the kernel's record settling a lost release; the
  queue sheds only positions. Tests: 3 relay, 3 core, 3 Windows hook,
  4 Linux capture, 1 queue - each fails on the old code; ten parts taken
  out in turn, every one caught. Full suite on the keys branch: 2482
  passed, 5 skipped (`test_inject_win` left out: the laptop was in use).
- **Found on the way:** the newer ruff flags `nishro_link.py`'s `setup` -
  `--setup` could not run (the name was a local of `_engine` from a later
  line), on `main` since 2026-09-26; CI installs ruff unpinned, so it
  failed. Fixed on `fix/setup-name-clash` (a test that raised
  UnboundLocalError first); `ruff check .` clean.
- **On the laptop** 11:04 (dev install of `b6a5689`, all three); the AIO
  reconnected by itself 12 s later. The AIO's build sent (bridge #366),
  with checks M1-M4 for the two reports. **Not yet tried by hand.**

## 2026-11-18 - the laptop reset, and the development build back on it

- **The laptop was reset** (Windows reinstalled, the files kept). The
  maintainer installed the published 1.0.1 from GitHub and paired it with
  the AIO, still on the 11-03 development build: they connected, and the
  log shows the pointer crossing and clipboard text going over - 1.0.1
  with 1.2.0, so far as it went.
- **Rebuilt** `feat/files-paste-on-demand` at `c205d52` (the code of
  `581e606`, as on both machines since 11-03) with Python 3.11.9,
  PyInstaller 6.19.0 and cryptography 50.0.2 - the build script could not
  install PyInstaller itself (LESSONS). Smoke test passed; dev-installed
  over 1.0.1; reports 1.2.0.
- **The AIO did not reconnect** until the home Wi-Fi, Public after the
  reset, was made Private: the install had replaced the rule Windows made
  for 1.0.1 on public networks (LESSONS). Then it connected at once.
- The checks of 11-03 - eight drags, three pastes - have still not run.

## 2026-11-03 (later) - a paste gets the files as they are then

- **Found in the laptop's log** (11-02, 20:15): a folder of about 1 GB
  copied on the laptop at 20:12 failed whole when the AIO fetched it three
  minutes later - one file in it had been deleted in between. The AIO was
  told only that the connection dropped. By reading, the same for any file
  rewritten (shorter or longer) or held open by another program between
  Ctrl+C and the paste; a receiver whose disk failed left half-written
  files and never told the sender, which read the rest of the copy for
  nothing; a name of about 85 Bangla letters or more could not be saved on
  Linux (255 bytes); and of two top-level files only case apart (from Linux) the paste
  was handed the first twice.
- **The maintainer's choice:** "copy what's there" - as Explorer and Files.
  **Built** (`feat/files-paste-on-demand`; docs/design-decisions.md, "A
  paste gets the files as they are then"): the copy listed again at the
  paste; a file gone, held or shorter by its turn left out ("fskip") and
  named on both computers, the rest arriving; one that grew sent as long as
  listed; every stop said to the other side, which stops at once; names cut
  to what the receiving system holds.
- **Tests:** `test_files.py` (13: read at the paste, gone, held, failing
  half-way, shorter, longer, a top-level file left out, pieces refused once
  left out, case apart, names on both systems, a file the listing may not
  look at), `test_files_live.py` (4, two real nodes: changed before the
  paste, gone during it, gone altogether - the reason, not "dropped" - and
  a receiver that stops: the sender hears why and reads 3,072 pieces no
  more), `test_paste.py` (the helper told of a skip), `test_paste_win.py`
  (2, the real helper and OLE: a skipped file fails at once while the rest
  still come; a copy done without a file does not leave Explorer waiting -
  both waited until the test's 20 s guard on the old helper, six hours for
  real). Twenty-two parts taken out in turn: every one fails a test.
- **Two things that did not work as thought:** the helper's "file not
  found" for Explorer arrives as "invalid FORMATETC" through OLE's clipboard
  (LESSONS) - taken out; and closing without reading on did not lose the
  reason over loopback, so the lingering close has no failing test.

## 2026-11-03 - a drag ends with its button

- **The maintainer's drags AIO -> laptop (11-02, 23:46-23:47): three
  dropped**, each crossing once. One just before stuck: over to the laptop,
  home, over again, let go on the laptop - nothing dropped, and the laptop
  showed the drag until Nishro Link was restarted there. The AIO's log: the
  pad up and the pointer held on it at every crossing, no drop, no error,
  the file untouched; and the AIO's pad raised by every click its mouse
  made on the laptop.
- **What was wrong** - the design more than one line: the picture over
  there lived as long as the pad's word, not the button, and a pad taken
  down when the pointer came home never said the drag was over, so it was
  pictured again on every crossing, after the release too; a press sent to
  the other computer counted as a drag here; the second crossing put up a
  second pad window, which GNOME seems never to have handed the drag to.
  Found by reading, not yet seen: a release before the pad was up was lost
  (Linux: the drag stuck until a click) or played onto whatever was under
  the pointer (Windows, and the other computer's mouse on both - a folder
  there would have had the file moved into it); a handover took the pad
  down under the release it played; a late word from the pad could bring a
  finished drag back.
- **Built** (`feat/files-paste-on-demand`; docs/design-decisions.md, "A
  drag ends with its button"). Tests anywhere: the core (3: a crossing held
  at the edge and said, never on the way home; a handover's releases are
  forced); two real nodes (`test_paste.py`, 32 drag tests: the picture gone
  with the button and with the pointer, the reported back-and-forth, let go
  at home leaves nothing, a click over there raises no pad, releases wait
  for the pad and land on it, Esc first without one, the gate on Linux and
  its time limit, handovers land nowhere, Esc on either keyboard, the drop
  where the button came up, older showings and late drops ignored, the mice
  opened before anything is taken); the Linux pad with GTK stood in for
  (`test_dragpad.py`, 13: one window hidden and shown, numbered words);
  the Windows helper's "up" (`test_paste_win.py`, the real helper process
  with only the pad's showing stood in for - showing it moves the person's
  pointer). Twenty parts each taken out in turn: eighteen fail a test alone;
  the other two are double guards, and fail one together. **Not yet tried
  on the machines.**
- The full suite was first run as `pytest -q`, which with the project's own
  `-q` prints no result line (LESSONS); its second half showed no failure
  and the first half was run again on its own.

## 2026-11-02 - a paste on the AIO, files written as the person, the drag's picture

- **Drag laptop -> AIO with the AIO's mouse: works** (the maintainer,
  evening; three drops in the laptop's log at 20:25-20:26). **AIO ->
  laptop: not yet** - then built (`77f7712`): the drop pad on Linux, the
  mouse left with the desktop once the pad is up, the pointer held on the
  pad. Tests anywhere: the capture's keyboards-taken / mice-open split
  (fakes, 2); two real nodes with the member as on Linux (3: dropped on
  the hub; let go before the pad was up - mice stay taken; come home -
  pad down at once, pointer no longer held), each guard but one taken
  out in turn fails its test (the one left - the release seen before the
  pad said it was up - is also covered by the pad going down first); the
  pad's handling of a drag with GTK played by stand-ins (`test_dragpad.py`,
  7); the helper passing the pad's words on (2). The real window: in CI's
  containers under xvfb (needs a push). **Not yet tried on the AIO.**
- **The maintainer's first real drag, 17:40:** a file dragged in Explorer
  on the laptop to the AIO did nothing there, letting go did nothing, and
  the laptop still held the drag when the pointer came back; the same the
  other way. The laptop's log: `baton=aio` throughout - the AIO's mouse
  was driving, and the drag had been built only for the dragging
  computer's own mouse. Fixed: a button goes up where it went down
  (`NodeCore.local_button`); the pad comes up for a button held here for
  the driver, round where the pointer was left, and moves the pointer onto
  itself so Windows' drag sees it; it goes 0.8 s after being told to, so
  the release still lands on it; the picture follows the AIO's own mouse.
  Tests: the core (5), two real nodes with the AIO's mouse dragging on the
  laptop (`test_paste.py`; fails at its own step with each of the three
  parts taken out), where the pad goes (`test_paste_win.py`, read only -
  showing it moves the pointer). **Dragging from the AIO is not built**:
  when the pointer leaves, the AIO's mouse is grabbed away from GNOME,
  which then never sees the button come up - the drag the maintainer saw
  stuck on the AIO. A drag probe on the AIO
  decides how.
- **The maintainer's paste, laptop -> Files on the AIO:** worked. The copy
  waiting for it was root's - folder and file, in the person's own
  `~/.cache` - readable by Files but not the person's to remove. Fixed:
  what arrives on Linux is written as the person (`writing_as_person`, the
  same per-thread file identity as reading), and the staging and drop
  folders are given to them every time. Tests: both receives and the
  staging folder inside it (each fails with the old code); as root in CI's
  containers, a stand-in person owns what is written and is refused a
  root-only folder. **Not yet run on the AIO.**
- **Files reads the clipboard early** (GNOME/nautilus source,
  `nautilus-files-view.c`): every clipboard change and every folder load
  reads `x-special/gnome-copied-files` to dim cut files; `text/uri-list`
  is read only by a paste. So with Files open the copy is fetched when the
  pointer arrives. Files 42 (Ubuntu 22.04) pastes only the GNOME list;
  3.36 (20.04) only its own text form.
- **The drag's picture** (`test_paste.py`, `test_dragpic_win.py`,
  `test_dragpic_gtk.py`, `test_paste_tk.py`): two real nodes - the hub's
  drag pictured on the member, told where the pointer is, gone when it
  comes home and on the drop; the member's on the hub, never told; an
  older drag's end leaves a newer picture. Windows: the picture drawn (one
  icon see-through, a count for several, the tip solid) and its window -
  never a click or the focus, following a made-up pointer far off every
  screen. Linux's: in CI's containers under xvfb (needs a push). **Not yet
  seen on either real desktop.**
- A run of the paste tests failed once at `test_paste_win` and passed when
  run again: the test borrows the real clipboard, and this laptop's
  running Nishro Link writes the AIO's clipboard into it.
- The AIO's drag probe ran clean the third time (two faults were the
  probe's: Gdk imported unpinned, and a terminal inside a snap whose GTK
  variables crash GTK 3) and saw no drag at all; nobody remembers whether
  a file was dragged. Again, with the maintainer ready, with a look at a
  picture following the pointer.

## 2026-10-24 to 11-01 - files from Windows, Win+L, and files only when pasted

- **Why a copy on the laptop never reached the AIO:** a probe run as SYSTEM
  in the person's session saw `IsClipboardFormatAvailable(CF_HDROP)` false
  for a file list Explorer had copied, while text and images read. Fixed by
  asking a program run as the person, and reading the files as the person
  (`test_as_person.py`, 5). The maintainer's test: a file copied on the
  laptop arrived on the AIO.
- **Win+L from another keyboard** (`test_inject_win.py`, the watcher window
  sees what Windows receives): Win+L and Right-Win+L lock instead of typing,
  with the masking key so Start does not open; a held L locks once; L alone
  or with other modifiers is L; Win with D, E, R, Tab, Left and 1, and
  eight modifier combinations, arrive exactly as pressed. The lock is a
  recorder in the tests - this laptop was never locked by one. **Not yet
  tried by hand.** The full suite of 11-01 found two faults in the tests:
  four that build the injector without `__init__` lacked its new key state;
  and seven failed on keys the maintainer typed on the AIO's keyboard,
  played here by Nishro Link and so injected like the test's own. The
  tests now mark their own keys; 66 pass with typing going on.
- **Paste on Windows** (`test_paste_win.py`, 6; the real clipboard and OLE,
  the helper in a process of its own, this test pasting as Explorer does):
  the list, then each file's bytes exactly, the service asked once; a
  failed fetch is a failed paste, not a hang; the drop pad takes a file
  list as a copy and leaves text alone. The paste (before the 11-01 fix)
  also through the frozen program.
- **A paste still running when something else is copied** (added 11-01):
  the promise leaves the clipboard, the files that land afterwards still
  reach it, and the service hears "gone" only after the paste lets go.
  With the old code put back the test fails (`contents of 2: 0x80040064`).
- **The broker, two real nodes and a stand-in helper** (`test_paste.py`,
  17): promised, not fetched, until a paste; pastes on the member and on
  the hub; a second paste from what is staged; staging kept after
  "released" and gone after "gone"; a new copy leaves the last one's paste
  alone; a fetch nothing wants is stopped and its folder goes; folders left
  behind are swept; no helper -> the folder, as before; the watchdog; a
  wrong token; the pad follows the held button; a helper that could not
  start with the service (nobody signed in yet) is started by the next
  drag (tried at most every 30 s); drops each way.
- **The Linux helper's rules** (`test_paste_tk.py`, 4): GNOME's
  `copy` + file:// addresses; asked once; staged files kept ten minutes
  after the last paste. **The Tk clipboard itself not yet run on the AIO.**
- **The full suite crashed** (access violation in `test_ui_arrange`): the
  pad tests' window class kept a freed procedure (LESSONS). Fixed.
- **Reading as the person on Linux, as root** (11-01, on the AIO through
  pkexec: `userdirs.reading_as_person()` driven by a test script): inside
  it the reading thread's file identity was the person's (fsuid and fsgid
  1000, the person's groups; real and effective ids stayed 0). It read the
  person's 0600 file and was refused a root-only file, a root-group file
  and `/etc/shadow`. Another thread stayed root throughout and read the
  root-only file; after the block the reader could read it again.
- Installed on the laptop 11-01: the build from 7b66dc9 (paste, drag and
  the fixes). **Not yet tried by hand in Explorer.** Waiting on the AIO's
  agent: the paste build, and whether GNOME hands a drag from Files to an
  X11 window.

## 2026-10-19 - files over the clipboard (step 4.4), on this laptop

- Windows clipboard (`test_clip_win_files.py`, 5, the real clipboard): a
  file list written and read back exactly; Preferred DropEffect is COPY;
  Windows' own reader (`Get-Clipboard -Format FileDropList`) sees our list
  and we read the list `Set-Clipboard -Path` writes; a Bangla file name;
  text is not taken for files.
- GNOME's types (`test_clip.py`, 6): `x-special/gnome-copied-files` and
  `text/uri-list` read, other hosts' URIs left out, ours written as "copy"
  + file:// URIs; through get, set and the agent's wire. **Not yet against
  GNOME Files on the AIO.**
- The sync (`test_clip.py`): a copied file list announced with its size;
  files never asked for on the link; fetched only when the pointer comes,
  once; a newer copy (here or there) drops them; files landing after a newer
  copy leave the clipboard alone; arrived files are not sent back.
- Two real nodes (`test_files_live.py`): a file copied on the member is on
  the hub's clipboard, its bytes equal; a folder copied on the hub waits
  (1 s, nothing fetched) and comes when the pointer crosses; no echo; a
  third device's copy is not taken from the hub. **First run failed**: a
  replaced clipboard (as the service and the tests make) had no way to carry
  files -> the node now wires whichever clipboard it is given.
- The person's Desktop (`test_userdirs.py`): Windows, as the signed-in user,
  equals the shell's Desktop; the service's Linux side with stand-ins (root,
  a person's session: `xdg-user-dir` asked with their HOME, files and the
  folders made given to them). **SYSTEM's path (WTSQueryUserToken) untested** - it
  needs the installed service.
- 10 deliberate breaks of the new code, each caught by a test.

## 2026-10-19 (later) - one window back on its own (steps 2.1 and 2.2)

Asked for: with several windows on the AIO, *Bring windows home* brought
them all; one should come back on its own, "the same exact method" as it
went - the window in front, the tray, and no list of devices, since back
means to the computer the window belongs to.

* A frame says when it has the keyboard, over its loopback connection; its
  service keeps it (the relay passes it on to nobody) and the status names
  the frame in front - still counted for five seconds after it lost the
  keyboard, because a click on the tray takes it first.
* The relay also notes each window's title as its size and title pass, so
  both trays can name the windows.
* The tray: *In front: Notepad - from laptop*, *Send back to laptop*; and
  *Bring one back*, every window away by name, on either computer.
* `bring_window_home(id)` closes that one window's channel and says nothing
  to the other computer about the rest.

Tests: 15 new (relay, away session, node, tray), one for the frame's focus
(Tk), and two real nodes sending two windows and one back - the other
stayed. The channel's close taken out on purpose: that test failed.

Not yet on the real machines - in the next test build.

## 2026-10-19 - capturing a window on Windows: four ways, measured

For section 10 of `docs/moving-windows.md`. On the laptop, a 1000x700
window whose whole picture changes every frame - a Tk canvas (GDI) and a
page in Edge (GPU; a throwaway profile, closed after) - each captured 40
times, then again "away" (layered, alpha 1, click-through):

| | Tk | Edge | Edge away |
|---|---|---|---|
| `PrintWindow(PW_RENDERFULLCONTENT)` | 15.0 ms (p90 18.5) | 16.1 ms (p90 27.0) | 15.3 ms |
| screen `BitBlt` | 15.3 ms | 15.6 ms | 16.1 ms - the desktop behind |
| window DC `BitBlt` | 4.9 ms | 4.6 ms, 1 distinct picture in 40 | 5.1 ms, 1 in 40 |

**Windows.Graphics.Capture**, from `ctypes` only (RoGetActivationFactory,
`IGraphicsCaptureItemInterop::CreateForWindow`, a free-threaded frame pool
on a Direct3D 11 device, `TryGetNextFrame`, a staging texture, `Map`), on
the Edge page for 4 s: **59.5-60.0 pictures a second**, every one different,
none black; from the GPU into readable memory **4.4-4.5 ms** (p90 5.0-5.3).
The same with the window away. `IGraphicsCaptureSession3` (the border
switch) is not there on Windows 10 22H2. Pixels read from the screen at the
window's outline found no yellow during capture - not taken as proof.

A screen grab around the test window also caught whatever was open behind
it: for the border, look with eyes; never grab the screen for a test.

## 2026-10-19 - the maintainer's first use: keys, tabs, and windows moved twice

He used a build of last night's branches on both machines. What he found,
and what each turned out to be:

**Ctrl+A in a moved Notepad typed "a"; Shift gave no capitals.** Keys reach
a moved window as posted messages, which change nothing in a program's
keyboard state - and shortcuts (GetKeyState) and capitals (TranslateMessage)
both read that state. Measured on a hidden Notepad of the probe's own:

| | Shift, then a | Ctrl, then a |
|---|---|---|
| posted, as before | "a" | "a" typed |
| the character itself (WM_CHAR) | "A" | 0x01 selects all - Notepad's Edit only |
| state set, then let go (AttachThreadInput) | "a" - the state does not outlive the sharing | - |
| state set, WaitForInputIdle, let go | - | "a" typed: no fence for posted messages |
| **state held for as long as the key is held over there, let go 40 ms after its release** | **"HI", then "j" once let go** | **all selected, nothing typed** |

Built as the last row. Through `window_win.Window` alone, on a real
Notepad: Ctrl+A selected all 11 characters, Shift h i then j gave "HIj",
Caps Lock a b then off c gave "ABc", Ctrl+Shift+Left selected one word.

**Clicking another tab in a moved browser did nothing.** The click on Edge's
tab strip was aimed at its "Intermediate D3D Window", a drawing-only child
over the strip (extended style 0x280024: click-through, layered) that takes
no input; posted to Edge's own window at the same place, the tab changed.
The aim now passes click-through children, as Windows' own does: on a real
Edge with two tabs, each chosen in turn.

**Found while looking, not reported:** the tray's "window in front" could
be a window ALREADY moved - hidden, it is still visible to Windows, at the
top of the stack. Moved again, its hidden look would have been written down
as the one to put back: home, invisible, for good. Refused now in three
places (why_not, hide, the node). And with a frame in front, the tray
offered the window under it; the real window in front is used now, and a
frame - another computer's window - is never moved on from here (its
window property says what it is).

Tests: 2 for the window moved twice, 1 for the node; 4 for frames and the
window in front; 6 for Ctrl, Shift, Caps, Alt, nothing held at home, and a
click past a click-through child (the test window has one on request); 1
for the frame letting go of keys when it loses the keyboard. Each check
broken on purpose was caught.

## 2026-10-18 - windows from the AIO (stage 5): built, checked short of the dialog

`window_gnome.py`: one RemoteDesktop portal session with a ScreenCast WINDOW
source, pictures from PipeWire through GStreamer, input through the same
session. Read first, in the sources:

- GNOME's portal (`xdg-desktop-portal-gnome`, screencast.c) accepts a WINDOW
  source on a remote-desktop session - no monitor-only rule - so one dialog
  covers the window and its use, without the Shell extension.
- mutter (meta-remote-desktop-session.c): a positive discrete scroll step is
  DOWN (or right), so the frame's "up is positive" is turned over; buttons
  are evdev codes; keycodes go straight to its virtual keyboard; absolute
  motion goes through the stream's own transform, which window streams have.

**On the AIO, everything short of GNOME's dialog** (bridge id 306,
read-only, no session opened): the module loads and says it can
(`why_not("pick")` empty: the portal offers WINDOW sources, keyboard and
pointer, and pipewiresrc, videoconvert and appsink are there); every D-Bus
value it sends builds; `Buffer.extract_dup` gives bytes; a real
`Gst.Sample` comes out as the right picture; the PipeWire pipeline parses,
with `fd` and `path`; the appsink's `try-pull-sample` works without the
GstApp bindings, which the AIO lacks; and the real `Stream.newest()`, fed
GStreamer's own test pattern at an odd width (322x241), gave whole pictures
that changed. GStreamer 1.28.2. One thing it showed: the portal's signal
loop was not yet running the instant after it started, so a close in that
moment would have been lost - it now waits for the loop.

Laptop: 24 tests with a fake portal and stream (size and picture agree
across a resize, logical coordinates on a scaled screen, the wheel the
right way up, evdev buttons and keys, nothing left held down, a "no" in the
dialog in words); 3 for the helper (the window is opened before it says it
is ready, so the refusal reaches the service; Windows' handles still become
numbers); 5 for the tray; status and package dependencies. Three deliberate
breaks - the wheel not turned over, a new size slipping in, the window
opened after "ready" - each caught.

Not yet tried: GNOME's dialog itself, with nothing to parent it; pictures
from a real window, covered or not; where a click lands; typing - all with
the maintainer at the AIO.

## 2026-10-18 - a moved browser froze when a window covered it at home

Found while measuring busy windows: the first run read 0 frames a second,
because the frame showing the window sat on top of the hidden browser.
Chromium stops drawing a window it works out is covered (its native window
occlusion tracking) - hidden at alpha 1 or not - so a moved Chrome, Edge,
VS Code or Teams window froze on the other computer the moment the person
put a window over it at home. The 2026-10-13 check missed it: its cover was
a borderless always-on-top Tk window, a tool window, which Chromium does not
count as covering anything.

Every check below on the laptop: an Edge page of moving colour (a throwaway
profile), a Notepad maximized over it, four captures a second apart -
"3/3" is drawing, "0/3" frozen. Each case in a process of its own, and each
says what is in front and which window is above which (see "artifacts").

| | covered | then |
|---|---|---|
| shown, never hidden | 0/3 | Notepad minimized: 3/3 |
| hidden (as before), then covered | 0/3 | |
| hidden **and topmost**, then covered (the fix) | **3/3**, Notepad in front and below it | home again: not topmost |
| covered first, then hidden + topmost | 0/3, topmost refused | uncovered: 3/3, still refused; covered again: 0/3 |

**Topmost is refused by Chromium, not Windows**, and only in one case:

- Made topmost with the browser in front, or uncovered with a Notepad in
  front beside it (as after the tray's menu), from this process or a fresh
  one: topmost, every time.
- A Notepad covered by a maximized Notepad: topmost.
- A Chromium window covered since it was last in front: SetWindowPos says 1,
  no error, and nothing changes - read every 5 ms for half a second, the bit
  never comes on, so it is turned down rather than taken back. Uncovering it
  does not help (moved aside or minimized, the cover); bringing the browser
  to the front does, and then it becomes topmost at once.

Nudges tried on a covered, hidden, topmost-refused browser, none of which
woke it: a 1x1 window of our own shown and destroyed (Chromium ignores
popups' events), the window moved a pixel and back, hidden and shown with
SetWindowPos or ShowWindow, disabled and enabled, a non-popup window of our
own changing state, the foreground moved to another window.

So `window_win.Window.hide()` now makes the window topmost once it is
invisible, `show()` takes it out of the band before it shows (unless it was
topmost before it left; the extended style in the record says), and
`capture()` asks again once a second for one that is not. The one case left
- a browser covered since it was last in front when it is moved - freezes
when covered and is logged; the window moved is nearly always the one in
front. Seven new tests on a real window of the tests' own; three deliberate
breaks of the fix each caught.

**Artifacts, found and thrown out on the way:**

- After its first Notepad, a script's later Notepads did not come to the
  front (the foreground lock), so in one process every case after the first
  read "covered 3/3" with nothing covering it - including the first "the
  topmost fix works" result, which had to be measured again properly.
- One run read "covered, asked, topmost True" with the Notepad not in front
  at all.

## 2026-10-18 - busy windows as JPEG, measured on both machines

Asked for: moved windows "lag free". The 2026-10-14 entry found where the
time goes - a busy window's PNG, 71 ms and 300 KB a picture - and named a
lossy codec for pictures that are not text as the one thing that would make
moving colour smooth. Built (`jpeg.py`, `picture.choose`), with each
system's own codec: GDI+ on Windows, GdkPixbuf on Linux.

**Where the line between text and busy goes.** zlib level 1 on a 64 KB
sample from the middle of real captured windows, BGRA as the encoder sees
it, four captures each:

| | ratio |
|---|---|
| a web page of text (Edge) | 0.010 |
| Notepad full of text | 0.052 |
| moving colour (Edge) | 0.243-0.256 |

The line is at 0.12, well clear of both. Below 128x128 a rectangle stays PNG
whatever it looks like - a small square is cheap either way.

**One busy 1000x700 picture, the laptop:**

| | PNG (as before) | JPEG, quality 75 (GDI+) |
|---|---|---|
| encode | 63 ms | 5.8-8.0 ms |
| bytes | 299 KB | 52 KB |
| decode, away | Tk reads it: 18.2-21.8 ms | GDI+ 8.1-9.3 ms, then Tk draws it 3.5-4.0 ms |

**The same picture on the AIO** (bridge id 304; it decodes, the laptop
encodes): PNG 258 KB, Tk 34.9 ms; JPEG 52 KB, GdkPixbuf 14.0 ms then Tk
21.9 ms. The totals tie - but the decode runs on the channel's thread and
Tk's thread only draws, so the two overlap and Tk's thread is busy 22 ms a
picture instead of 35. The AIO's gain is mostly the bytes: a fifth of them,
on its 2.4 GHz Wi-Fi.

**Frames actually shown, end to end.** Everything real but the network: a
browser of moving colour, captured by `window_win.Window`, sent by
`winmove.HomeSession` with the real chooser over a socket pair, drawn by a
real `window_frame.Frame`, counted as acknowledgements over 8 seconds after
the frame was up:

| | run 1 | run 2 |
|---|---|---|
| PNG only (as before) | 15.2 fps, 3.0 MB/s | 16.6-17.0 fps, 3.3-3.4 MB/s |
| JPEG where busy | 24.1-24.8 fps, 1.0 MB/s | 23.6-24.2 fps, 1.0 MB/s |

JPEG reaches the cap (`MAX_FPS = 25`) on a third of the bytes. Overlapping
capture with encode (the other idea of 2026-10-14) is not worth building
now: at the cap nothing is waiting on it.

Two things learned on the way:

- The first fps run read **0.0 frames a second**. Not the codec: the frame
  showing the window was on top of the hidden browser, and Chromium stops
  drawing a window it works out is covered. That is a real fault in moving
  windows, with its own entry and fix.
- The first AIO numbers (JPEG 80 ms, 264 KB) came from a synthetic picture
  of random noise, which JPEG cannot compress - not a fair test. Measured
  again on a real captured frame, sent over as files: the numbers above.

Not yet tried: the real link, laptop to AIO over the Wi-Fi - it needs this
build installed on the AIO.

## 2026-10-14 - a window really moves between the two machines

**It works.** A window of a test script's own was moved from the laptop to
the AIO and stayed there, on screen, for a full minute - the AIO polled
`wmctrl -l` every half second and saw it at every sample, 53+ seconds with
no gap, titled "NL handover check - from laptop" - then came home by itself
the moment the program behind it ended, with the reason "gone". Four real
faults had to be found first, and none of them could have been found by the
tests:

1. **The Linux helper never started at all.** `self_command()` used
   `python3 -m link.nishro_link`, which needs the current directory or
   PYTHONPATH, and `runuser -u <user> -- env <session vars>` gives neither:
   "No module named 'link'", every few seconds, visible only in journalctl.
   It now runs `launch.py` beside the installed program by full path - which
   is exactly why that file exists (1.0.1, the window that would not open
   from Ubuntu's app menu). The AIO's agent found this.
2. **Every moved window came home after exactly five seconds.**
   `_window_channel` copied the files channel's
   `socket.create_connection(addr, timeout=5)` and left out the line that
   clears the timeout afterwards. Those five seconds are also a READ
   timeout, and a window nobody is touching sends nothing for far longer, so
   the dialling side gave up every time - and from the far end that looks
   exactly like the other computer letting go. Found by making the relay say
   which direction stopped first (it was always the side the other computer
   talks on) rather than swallowing the error.
3. **A log line was read as the readiness answer.** The helper says what it
   is starting before it looks at the window; `attach` read one frame and
   took that log frame as the answer, which has no "ok" in it - so every
   move failed with "that window cannot be moved". It now skips log frames.
4. **A helper holding a hidden window was still killed at once** on the
   service's own path: the wait added for this only understood
   `subprocess.Popen`, and what the Windows service starts in a session
   (`winsvc.Proc`) has `alive()` and `kill()` and no `wait()` at all, so the
   wait raised, was swallowed, and the helper was killed - the one thing
   that leaves a window invisible.

Diagnosis needed three things that are now permanent: the helper sends its
log over the channel (its own output goes nowhere the service can read),
writes it to a file as well (the channel's last and most interesting lines
cannot be sent when the channel is what broke), and the relay says which way
stopped and why. Each helper line is logged once, not twice - the AIO's
agent noticed it arriving both ways.

Also proved on the way: the installed exe works as the helper when driven
directly (meta, a 1848-byte picture, and home on request), and the AIO's
showing half works under the exact `runuser` mechanism the service uses,
with XAUTHORITY present and live pointer input reaching the frame.

## 2026-10-14 (earlier) - moving windows: built, and on both machines

- **The whole Windows path, with the real helper, against a real window**
  (test_window_host.py, 6 tests): offered, hidden only once the frame is up,
  still drawing while hidden, driven, and home again - including home after
  the connection breaks. Three real bugs came out of it, each of which would
  have mattered:
  - the helper was **killed** the instant the connection broke, so it never
    put the window back: a dropped network would have left someone's window
    invisible. It is now given 8 s to finish first;
  - the undo record was written to the service's folder, which is locked to
    SYSTEM and Administrators, so the helper (running as the person) failed -
    **silently, inside the thread that hides the window**, leaving the window
    unhidden with nothing in the log. It goes in the person's own folder now;
  - whether a window can move can only be decided where the windows are, so
    the helper says, and the person gets the reason.
- **The frozen build was checked for the new paths** (all imported lazily, so
  PyInstaller could have dropped them): the exe lists movable windows and
  puts hidden ones back. A windowed build writes nothing to a console, so a
  console test of it looks empty and means nothing - down a pipe it works,
  which is how the service asks.
- **Two things were dead on arrival and only found by using them:**
  - the service, in session 0, listed **0 windows** - it has no desktop. It
    now asks the session over loopback with a one-use token, the same way a
    moved window is handed over; printing does not work because on Windows
    the helper must be started on the person's desktop.
  - the tray's window entries were drawn but **their actions were never
    wired**, so clicking them did nothing at all. Wired, and tested (6 tests).
    The entry moves the window in front, as first specified, rather than
    opening a chooser a tray cannot show.
- **Installed on both machines**, 1.2.0~dev:
  - the laptop: `dev-install-windows.ps1` (elevated). An elevated process
    starts in system32, so the first attempt ran nothing at all with a
    relative script path - absolute paths for anything run elevated.
    Service running, the AIO reconnected 5 s later, the switch on.
  - the AIO: the `.deb` (c62a2aba4fb6f53c), service restarted, tray back as
    the same user, reconnected within a second, and the switch on - set
    through the control API, which logged "settings changed from the control
    UI: move_windows".
- Full suite 1,652 before the last two fixes; ruff clean throughout.

## 2026-10-13 (later) - moving windows: pictures and input, both measured

- **Pictures need no library at all.** PNG written here with `zlib`
  (`picture.py`): a real 916x639 window of text is 12.5 ms and 63 KB at zlib
  level 1 (22.7 ms and 36 KB at level 6); a 64x64 changed square, which is
  what nearly every picture is made of, 0.18 ms and 895 bytes. PNG's row
  filters were tried and **rejected**: byte-by-byte against the row above is
  254 ms in Python for one window, 20x the cost for 10% less data. Tk reads
  these bytes directly (checked: blue stays blue) and copies a square into
  the frame in 0.01 ms, so the away computer decodes nothing.
- **Working out what changed, made 4x faster by measuring, not guessing.**
  Typing in a 916x639 window: 11.45 ms -> 2.74 ms, and a still window now
  costs nothing. Three wins: compare the whole picture first; then a band of
  rows at a time; and **plain `bytes` slices instead of `memoryview`** -
  `bytes.__eq__` is a memcmp while two memoryviews go a slower way round
  (a 234 KB band: 0.27 ms against 1.05 ms). Whole path for typing: 2.74 ms
  diff + 0.7 ms encode, 662 bytes on the wire, ~10 KB/s at 15 pictures/s.
- **Input into a hidden window, without taking the focus - the design
  changed because of this.** The plan was `SetForegroundWindow` +
  `SendInput`, which would take the focus from whatever the person is doing
  on the laptop. Posted window messages instead, aimed at the deepest child
  at the point (`ChildWindowFromPointEx`) and at the focused control
  (`GetGUIThreadInfo`):
  - a hidden Tk window: typing arrived in its entry box;
  - hidden Notepad: text arrived in the editor;
  - **hidden Edge**: both the typed text and a click arrived in the web page,
    at the right coordinates - the hardest case, since Chromium draws its own
    interface with no window per control.
  The foreground window never changed in any of them. Not reached this way:
  programs that read the hardware directly (games) - to be refused with a
  reason rather than half working.
- The rescue record (R6, never lose a hidden window): 8 tests - written
  before hiding, forgotten after, survives a crash, a damaged file does not
  stop windows moving for ever, no file left when nothing is hidden.
- 61 tests in test_winmove.py, 23 in test_picture.py, 34 live. ruff clean.

## 2026-10-13 - moving windows: feasibility, and the channel transport

- **Laptop (section 3):** `tools/win-window-spike.py`, test windows of its
  own (animated Tk, Notepad, Edge). A window made layered at alpha 1 and
  click-through is gone from the screen (Edge: 98% of the screen matched the
  window shown, 15% - chance - hidden) yet still draws (6 distinct captures of
  6), and a hidden Notepad took every typed character through SendInput.
  Off-screen and minimized windows freeze (1 of 6). `PrintWindow`
  (PW_RENDERFULLCONTENT) 15-35 ms; GDI+ JPEG of 800x480 ~5 ms, 18 KB.
- **AIO** (GNOME Shell 50.1, Wayland, through the bridge): the frame side
  works - JPEG decode ~7 ms (GdkPixbuf), Tk shows 800x480 in ~20 ms, 1600x960
  in ~75 ms (Tk is the limit for a big window; ~13 pictures a second). The
  ScreenCast/RemoteDesktop portal **could not open its dialog**: `Start`
  returned nothing, journald logged "Failed to associate portal window with
  parent window", no dialog ever rendered. GNOME 50.1 needs a `parent_window`
  the terminal script had no toplevel to give - a stage-5 note (the helper
  there is a real window); stage 3 shows only the frame on the AIO. A Tk
  window landed ~37 px below where it asked (XWayland decoration).
- **The channel transport** (`041e2cb`): `winmove.BinChannel`, 12 tests. Five
  deliberate breaks of its guards each caught - a length over the cap (caught
  as the hang it would be, which is the DoS the cap stops), a too-short frame,
  a tampered or reordered frame (the seal), the payload length ignored, frames
  sent unsealed. A 2 MB frame deadlocked a single-threaded send test (the
  socket buffer is far smaller) - fixed by sending from a thread, which is how
  the sessions will always work; a lesson in LESSONS.
- Full winmove suite 12 pass; secure, protocol, files-live and node-live
  suites still pass with the shared-code changes. ruff clean.

## 2026-10-11 - Windows builds antivirus programs trust (local, not pushed)

- `test_release_build.py`, 10 tests on the release build as written: the
  bootloader compiled, never the prebuilt one; the program signed before the
  setup packs it; signing skipped until SignPath is set up; each signature
  checked; only the finished files published; the code signing policy; the
  setup naming the firewall rule. Written first: the 9 run then all failed.
  8 deliberate breaks, each caught by its own test.
- `check-signature.ps1`: the unsigned `NishroLink.exe` -> "not signed";
  Microsoft-signed `powershell.exe` -> "signed by CN=Microsoft Windows...,
  not SignPath Foundation". A wildcard matching nothing **first passed**
  (exit 0) -> fixed: "no file to check". The signer pattern takes
  `CN=`/`O=SignPath Foundation`, not "SignPath Foundation Fans". No
  SignPath-signed file on this laptop (985 programs looked at): the passing
  case waits for the first signed release.
- `pyinstaller-from-source.ps1`, in a throwaway environment on this laptop
  (no Microsoft compiler): Windows' `tar` failed on three symbolic links ->
  `tarfile`; waf then set up a 32-bit build with an old MinGW gcc (failed in
  zlib) -> `--check-c-compiler=msvc`: now "msvc: not found", it stops,
  nothing installed, no temporary folder left. **The compile itself is
  untested** - it needs a Release run on GitHub.
- `build-windows.ps1 -Step smoke` (the earlier build) and `-Step app` (a fresh
  one, 36.9 MB): pass; its Properties say "Nishro Link", "1.1.0" exactly. An
  unknown step is refused. `-Step setup` not run here (local Inno builds are
  what Defender flags - LESSONS).
- `release.yml` parsed (PyYAML): 16 Windows steps, the 6 for signing
  conditional; publish downloads `windows` and `linux` by name.
- The files connection, re-checked: "a files connection becomes a link" was
  **missed** (on 10-10 only the then-racy impostor test failed on it) -> new
  live test, the hub hangs up once the copy is dealt with: 15/15 runs; all 5
  breaks of the files connection caught.
- Full suite: **1,442 passed**, 2 skipped. ruff clean.
- Pushed (`1aa2322`). **Release run by hand** (38130664282, builds only):
  green. The bootloader compiled by Microsoft's compiler (Visual Studio 18,
  MSVC 14.51), none of the four the prebuilt ones (`runw.exe`
  `F7667A64...`); the program started before and after the signing slot;
  the setup 13.2 MB, sha256 `F16B216C...`: **Defender found no threats**
  (`MpCmdRun -Scan -ScanType 3`), nor on download.
- **CI on `1aa2322`: 13/15** -
  - Windows, Python 3.8: the big-copy test timed out - its 0.4 ms pause at
    each of 3,072 pieces, and before Python 3.11 a Windows sleep lasts at
    least a timer tick. Fixed (`6b81041`): 4 ms every 16th piece; 1.2 s
    here, 3.9 s with full-tick pauses, still caught without pacing.
  - Debian 11: `test_the_laptop_drives_across_both_aios_in_turn` - aio1
    stayed at epoch 2 while the hub and aio2 went to 3, so aio1 dropped all
    the hub's input as stale. **A real race in the hub**: two members joining
    at once each find nobody else registered yet, and each starts a fresh
    epoch; the first keeps the older one. Here, 40 runs each: 0 failures
    before the push (`2fab8cb`), 0 at `6906f09`, 3 at `5c9be8b` and at
    `1aa2322`; alternating 50 each: 1 at `6906f09`, 4 at `5c9be8b` - older
    than the files work, which makes it more likely. A test with the hub
    slow to register makes it fail every time (5/5). The maintainer: not
    now - the fix and the test wait (STATE, loose ends); `6b81041` is not
    pushed either, so CI on `main` stays red until then.
- **The Release run's builds installed on both machines** (the maintainer
  asked), for the final check before publishing:
  - the laptop: the setup (`F16B216C...`) silently, over the 10-04 build -
    installed in 10 s; the service restarted, the tray came back, the AIO
    reconnected 2 s after the service started. Defender, the installed
    folder (1,009 files): no threats; no detection at all since 10-04.
  - the AIO: the `.deb` (`744900b7...`, checked), `apt-get install
    --reinstall` (the same version number); the service restarted, the tray
    came back as the same user, reconnected to the laptop within 1 s.

## 2026-10-10 - dead links, and files over the clipboard (local, not pushed)

- A link gone silent (`6906f09`): 3 live tests - a hub gone silent is dropped
  and dialled again, a member gone silent is dropped by the hub, a quiet but
  healthy link is kept (`LINK_DEAD_S` 1 s in them). **The real-machine sleep
  test is pending.**
- The files core (`86c73b1`): `test_files.py`, 33 tests (the symlink one
  skipped on Windows). Breaks caught: more data than announced, a damaged
  file kept, a copy over the limit.
- The files connection (`5c9be8b`): 7 live tests. The impostor-hub test failed
  9 of 15 runs - it asserted before its thread had finished; it joins it now:
  20/20. Removing the pacing went unnoticed until the 6 MB test got a slow
  receiver and 2 KB pieces.

## 2026-10-07 - the AIO keyboard's volume dial follows the pointer

- CI on `2fab8cb` (the dial work): **15/15 green** - three jobs only after a
  re-run: Ubuntu's package servers did not answer plain HTTP for a while,
  so they failed or hung at `apt-get` before any test ran.
- On the AIO (1.1.0 as installed): the keyboard shows up as five devices. The
  dial fires KEY_VOLUMEUP / KEY_VOLUMEDOWN on its "... Consumer Control"
  device only - which also lists KEY_POWER and KEY_SLEEP, so Nishro Link did
  not read it ("reads it: False"). The keyboard's other devices list the
  volume keys too but never send them. Each click sends 2-5 quick presses
  (the dial bounces); the AIO's own volume follows them.
- 4 of the 7 new tests failed before the fix (`cc99afc`); full suite 1,387
  pass.
- **Verified on the real machines:** the AIO took the build (`ef6ec409...`),
  reconnected at 16:39:01; its pointer was on the laptop from 16:39:02, and
  the laptop's master volume, sampled every 0.2 s, went 24% -> 48% in four
  steps, down to 20% in three, then back to 30% (16:39:05-08) - the dial's
  clicks, a few presses each.
- The maintainer confirmed: with the pointer on the laptop only the laptop's
  volume changed; with the pointer on the AIO the dial works there as before.
  Asked for one click = one step: a run of the same volume key with under
  150 ms between presses now counts as one, for keys sent on (`731b12a`;
  5 tests, 2 failed first; full suite 1,392 pass; the engine on the real
  clock: one press per click).
- That build on the AIO (`2355738341155edd`): a temporary virtual
  "... Consumer Control" device listing power and sleep pressed volume-up
  three times, a second apart, with the pointer on the laptop - the laptop
  went 32% -> 34% -> 36% -> 38%, one step each, in time. Forwarded keys are
  not logged, by design.
- **The maintainer then found a fast spin did not register** (slow clicks
  did): that build merged any run of presses under 150 ms apart, so a whole
  spin was one step. Now a step at most every 230 ms (the dial's bounce lasts
  up to 187 ms; 200 ms left too little room). A test reproduced the report
  first (a 1 s spin: 1 step), and gives 5 now; full suite passes.
- That build on the AIO (`22f1a3b8e610225a`), a temporary device replaying
  the real dial's bounce timings, pointer on the laptop - the laptop's
  volume: 3 slow clicks up 36 -> 42% (one step each), a 1 s fast spin up to
  52% (5 steps), the spin down to 42% (5), 3 slow clicks down to 36%.
- **Wrong, and taken out:** the maintainer: "if i rotate it one click ... no
  problem, but when i am rotating multiple clicks at a time, then only 2-4
  volume is increased". Measured on the AIO, rolled continuously, the dial
  sends ONE press per click, evenly 7-57 ms apart (16 up in 0.29 s, 19 down
  in 0.39 s). The first trace's "bursts of 2-5 presses per click" were
  quick turns of several clicks, misread as bounce - so the grouping (both
  versions) threw real clicks away. Removed: every press is sent, as the
  keyboard sends it (`node.py` is back to `cc99afc`). A test of a real roll
  (16 presses, 7-43 ms apart, all sent) failed before. See LESSONS.
- **Confirmed by the maintainer** with that build on the AIO (`d4fcc628...`,
  installed 23:49, paced test of single clicks and 5-click rolls, pointer on
  the laptop): "now it's okay" - every click counts, slow or rolled.

## 2026-10-06 - tests for what 1.1.0 left untested

- Coverage of the lines 1.1.0 added (Windows): 62% run by tests. 41 tests
  added where it mattered; now **70%**: `service.py` 37% -> 95% (start and
  stop under Quit and Open, with a pretend `sc.exe` and `systemctl`), the
  launcher 54% -> 93%, the window 76% -> 94% (Make it private's outcomes,
  Cancel on Quit, the Notifications switch), the tray 69% -> 89% (its menu when
  things go wrong, starting it), pairing 100%.
- Each new test was checked against a deliberate break of the code it guards:
  24 breaks, all caught.
- Full suite: **1,380 pass**, 1 skipped (6 min, Windows, Python 3.11); ruff
  clean. CI on `f153064`: **15/15 green** - the new tests pass on Linux and
  Python 3.8 too.
- Not covered by tests, checked on the real machines instead: the platform
  shells (`tray_win.py`, `clip_win.py`, and `tray_linux.py`, which cannot run
  on Windows) and the desk agent's error paths.

## 2026-10-06 - notes pushed

- CI on `8087ffa` (`CLAUDE.md`, `tools/`, `devnotes/` on top of `f106a6b`):
  **15/15 green**.

## 2026-10-05 - 1.1.0 release candidate

- The laptop's 2.4 GHz network was still saved as Public (category 0)
  since 09-30; set to Private (1) in its saved profile, with the
  maintainer's OK. Firewall: no block rules for Nishro Link; six allow
  rules for old development builds (harmless).
- Unit tests: **1,340 pass** (Windows, Python 3.11); ruff clean.
- CI on `f106a6b`: **15/15 green** - lint; Windows 3.8, 3.11, 3.12; Linux
  3.10, 3.12, 3.14; Ubuntu 20.04 and Debian 11 with their own Python and
  libraries; the `.deb` installed on Ubuntu 20.04, 22.04, 24.04, Debian 11, 12.
- Release workflow, build only (run 37223652812): Windows and Linux built,
  publish skipped. Setup sha256 `E299F599BA1EF8A1...`, 13.8 MB: Defender scan
  **clean**; installed silently on the laptop: **no detection**, 1,009 files,
  service and tray up at once, the AIO reconnected within a second, the
  clipboard synced.
- Tools moved to `tools/`: `shot_tray.py` and `social_preview.py` re-run from
  there, same output.

## 2026-10-04 - clipboard images, Defender, folder build

- **Images laptop -> AIO: FAILED** on the real service while every test
  passed: the agent read "nothing". Diagnosed with temporary logging in the
  agent (format list, PNG id, which step fails) - see LESSONS.md. **Fixed**
  (CF_DIB) and **verified**: the AIO logged "an image from laptop (2 KB) is on
  this computer's clipboard"; `xclip` gave a valid 480x270 PNG.
- Images AIO -> laptop: **verified** (a 3 KB icon crossed).
- Text both ways through the agent: **verified** (30 chars read and sent).
- Cross-process clipboard on Windows: image written by one process, read by
  another, pixels identical, both through PNG and through CF_DIB only.
- Defender blocked three local setup builds (setup at run time twice, at
  compile once) - see LESSONS.md. Program folder and old setups: clean.
- Folder (onedir) build: installs, service and tray single processes; closing
  the window leaves the tray's files intact (1,002 before and after).
- AIO `xclip` image round trip as the person: byte-for-byte.

## 2026-10-03/04 - lag and media keys

- Lag: laptop -> router 2-3 ms; laptop -> AIO 5-143 ms (avg 18); AIO ->
  router 2-3 ms at 0.2 s; AIO Wi-Fi power save on; AIO on 2.4 GHz.
- Keep-awake on the driving machine: new test fails without the fix ("only 0
  in 0.4 s"), passes with it (3/3 runs).
- Round-trip clock: new test fails with `monotonic`, passes 5/5 with
  `perf_counter`.
- Volume keys injected on the laptop: master volume 42% -> 44% -> 42%.
- WMI brightness on the laptop's panel: read 50%, set +0 succeeded.
- Media-key device selection (AIO's keyboard): Consumer Control read; System
  Control, Power Button and Video Bus left alone.
- **Not yet verified by hand:** volume keys AIO -> laptop; the resting-mouse
  feel after the fix.

## 2026-09-30 - tray, Quit, public network

- Tray on the AIO: registered (StatusNotifierWatcher), icon follows the state
  (ok -> paused -> ok with sharing off/on, checked by D-Bus property).
- **Windows tray vanished after install: FAILED** -> fixed (Inno order),
  verified: tray running right after a silent install.
- **Linux tray vanished after upgrade: FAILED** -> fixed (postinst), verified
  on the AIO: new pid, same user, clean session variables, no temp dir left.
- Quit and Open: laptop - no prompt, service stopped, no NishroLink.exe left,
  reopened with the window and the tray; AIO - polkit 127, no password either
  way, tray re-registered, reconnected to the laptop.
- Sharing off on the laptop (12:47:47-12:48:05): the AIO's redial was refused
  ("sharing is off on laptop") and reconnected the second it came back on.
- Public network: the laptop's Wi-Fi moved to the 2.4 GHz network (Public);
  the AIO failed 728 dials over 5 h. Detection: `[]` on the Private network,
  0.5 s per check.

## 2026-10-14 - Avro Keyboard acts on no injected key (settled)

Reported twice: F12 from the AIO's keyboard does not switch Avro between
Bangla and English, and with Bangla on, the AIO's keyboard still types
English, while the laptop's own keyboard is fine.

First suspicion was the scan code, and it was a real bug - we sent zero.
Fixed and verified live (`test_inject_win.py` watches a real low-level hook:
A carries 30, F12 carries 88, arrows and right Ctrl carry the extended flag).
Confirmed on the installed build the maintainer was using: NishroLink.exe
1.2.0, sha256 E78BBFD7990F374C, service RUNNING, Avro Keyboard.exe running
(pid 14004). Still broken. So the scan code was not the cause here.

The deciding test (`avro_probe2.py`, a Notepad of its own, nothing of the
maintainer's touched). Avro's mode is not readable - its windows are
`TAvroMainForm1`, `TTopBar`, `TfrmPrevW`, seven `TPUtilWindow`, `MSCTFIME UI`,
`IME`, and no title says Bangla or English - so the test was built not to
need it: type by injection, press F12 by injection, type, press F12, type.
Whatever mode Avro starts in, if an injected F12 switched it at all then one
of the three had to come out Bangla.

    as Avro is now               -> 'amar'   Bangla: False
    after one injected F12       -> 'amar'   Bangla: False
    after a second injected F12  -> 'amar'   Bangla: False

**Conclusion: Avro acts on nothing we send.** It must ignore injected input -
it injects its own Bangla characters, so otherwise it would read its own
output back. There is no user-mode fix: `SendInput` cannot clear the injected
mark, and Windows offers no way to. Only a virtual-HID keyboard driver (a
signed kernel driver) would look like real hardware. Said plainly in the
manual (section 20) rather than left as something to retry.

**A way round, measured and working:** `SendInput` with `KEYEVENTF_UNICODE`
carries a CHARACTER, not a key, and asks no layout and no input method for
anything - so nothing can refuse it. Injected U+0986 U+09AE U+09BE U+09B0 and
read back exactly those four from Notepad (`unicode_probe.py`). So Nishro
Link could do the Bangla itself - transliterate on the home side and send
characters - which would work whatever Avro does. That is a feature of real
size (a phonetic engine); proposed, not built.

## 2026-10-14 - where a moved window's refresh rate actually goes

Asked for: "the communication should be optimized more to share window with
a great refresh rate without laggy". Measured before changing anything, on
the laptop, on a 1000x700 window - the size someone really moves.

Per frame, the three things home does:

| | a Notepad being typed in | a browser of moving colour |
|---|---|---|
| capture (PrintWindow) | 19.2 ms | 21.4 ms |
| diff (which squares changed) | 2.5 ms | 2.7 ms |
| encode (PNG) | 1.2 ms | 71.0 ms |
| **all three** | **22.8 ms (44 fps)** | **95.2 ms (10.5 fps)** |
| bytes a frame | 3 KB | 303 KB |

So `MAX_FPS = 25` is not what holds an ordinary window back, and for the
common case - a document, code, a terminal - only a few small squares change
and the whole thing costs well under a millisecond to encode. **The laggy
case is a window whose whole picture changes**, and there the cost is the
encoder and the bytes, not our pacing.

### zlib's level: measured on real frames, not guessed

picture.py compresses a whole window at level 6, "worth the extra 10 ms to
halve what goes over the air" - measured on text, where it holds. On real
captured frames (12 of each):

| | level 1 | level 6 | level 6 costs | and saves |
|---|---|---|---|---|
| browser, colour | 20.4 ms, 484 KB | 51.5 ms, 302 KB | +31.2 ms | 37.6% of the bytes |
| Notepad, text | 5.2 ms, 33 KB | 12.5 ms, 16 KB | +7.3 ms | 50.0% of the bytes |

A 64 KB sample compressed at level 1 tells the two apart cheaply (0.3-0.8 ms;
text 0.020 of its size, colour 0.271 - a clean line at 0.14), so the level
COULD be chosen per picture rather than by size.

**But it should not be changed.** At level 1 a colour window would need
484 KB x 22 fps = 85 Mbit/s, and at level 6 302 KB x 13 fps = 31 Mbit/s -
both beyond this Wi-Fi. Compressing less only moves the queue from the
encoder to the network, where the pacer (AHEAD = 2) throttles it anyway and
the window gets no fresher. Level 6 stands; written down so it is not
re-litigated.

### What would actually make a busy window smoother

1. **Overlap capture with encode.** They run one after the other, 21 ms then
   71 ms; on two threads a frame costs max(21, 71) rather than 21 + 71 -
   about a fifth off, and a third off for a text window. No new dependency,
   no protocol change. The biggest safe win.
2. **A lossy codec for pictures that are not text.** JPEG would turn 302 KB
   into roughly 40 KB and encode faster - about 7x less to send, which is
   the only thing that would make moving colour feel smooth. It needs an
   encoder AND a decoder, and Tk cannot show JPEG, so it means either a
   dependency (Pillow) or each system's own codecs (WIC on Windows,
   GdkPixbuf on Linux) - a real piece of work, and `winmove.CODECS` already
   leaves room for it.
3. Not worth doing: raising `MAX_FPS` (nothing is waiting on it), or
   raising `AHEAD` (it would queue older pictures, which is exactly what the
   design refuses).

## 2026-10-14 - the AIO updated, and a threshold nobody could reach

### The AIO (reported by the agent there, bridge id 295)

Package `nishro-link_1.2.0-dev_all.deb`, sha256 `8022c788e05e5166` -
checked on arrival before installing. Installed with
`pkexec apt-get install -y --allow-downgrades`, the maintainer typing the password.
Exit 0, clean unpack and setup, all three dpkg triggers normal. Afterwards:
service active (restarted by the install), tray back by itself (new pid
80284), connected to the laptop (port 33586 at the AIO's end, 8770 at the laptop's),
journalctl clean - a tidy stop, a start, and a reconnection within the same
second. No window had been shown yet, so the frame's `--window-home-side`
and the drag-home log line could not be checked there; that waits on the maintainer.

**A trap this exposed:** the AIO already had a `1.2.0~dev` installed from
the previous session, and the new package has the SAME version string with
different contents. `dpkg -l` therefore cannot tell which build is running.
A dev version string needs a build id in it.

### Windows cuts a drag at the edge of the desktop

The live drag test kept failing under load and I kept assuming the test was
at fault. It was not. Stepping a real drag 20 px at a time:

    step 17: pointer x 1066 -> the window at local x 2926
    step 18: pointer x 1086 -> the window at local x 2946
    step 19: pointer x 1106 -> the window at local x 2966
    step 20: pointer x 1126 -> the window at local x 2586   <- snapped back
    ...                        and it stayed there

The window tracks the pointer exactly, then Windows **cuts the drag** and
returns the window to where it was picked up. How far it gets first:

| window width | furthest overhang | as a fraction of itself |
|---|---|---|
| 300 px | 115 px | 38% |
| 500 px | 180 px | 36% |

Both short of the 40% the gesture asked for. On a single-screen machine the
border to the other computer IS the desktop's outer edge, so **the threshold
could not be reached at all** - the window would have snapped back and
nothing would have been sent, with no word why. A real defect in the
gesture, found only because a live test failed.

Fixed: `winmove.far_enough` - 40% of the window or 80 px, whichever comes
first. 80 sits well under both measured limits and is still a deliberate
shove, because the drag has to begin inside the border
(`windrag.START_INSIDE`). Both directions use the same rule.

**Both machines were installed BEFORE this fix** (`CE90E293DA5BC8AF` on the
laptop, `8022c788e05e5166` on the AIO), so both need rebuilding before the
gesture can be tested by hand.

## 2026-10-18 - Bangla from the other keyboard, typed for real

The maintainer, again after the 2026-10-14 finding: F12 on the AIO's
keyboard does not switch Avro, and that keyboard types English. Avro ignores
every injected key, so Nishro Link now does Avro's job for keys from another
computer: `bangla.Composer`, Avro's own rules in `avro_phonetic.py`, the
characters typed with `WindowsInjector.text` (KEYEVENTF_UNICODE).

**The rules are Avro's own, checked.** jsAvroPhonetic (OmicronLab, MPL 1.1)
ported to Python; all **412** of its own test cases pass, from single
letters to "ami banglay gan gai". avro.py (MIT) was rejected: its rules
derive from pyAvroPhonetic, GPL-3.0.

**Backspace deletes one code point in both of Windows' text engines** - the
composer depends on it, because it re-renders a word by rubbing out what
changed, counting code points. Typed U+0995 U+09BE (ka + aa-kar, two code
points drawn as one letter), then one Backspace:

| program | left |
|---|---|
| Notepad (Edit control) | U+0995 |
| Edge, a `<textarea>` (Chromium) | U+0995 |

So the approach works in both.

**End to end on the laptop, with Avro Keyboard running.** The composer
driving the real `WindowsInjector`, fed the key stream the other computer
sends: F12, "ami banglay gan gai ", then "khk" and a Backspace (a
correction), F12. Read back:

| program | result |
|---|---|
| Notepad | exactly Avro Phonetic's output, 20 code points |
| Edge `<textarea>` | exactly the same |

Still to see on the real pair: the AIO's keyboard driving the laptop, after
the new build is installed on both (needs the maintainer's UAC and pkexec).

## Before 1.1.0 (from the history)

- v1.0.1 (2026-09-29): fixed the window not opening from Ubuntu's app menu
  (`python3 -m` and a stale `~/link`). CI launches from a folder holding a
  stale copy since.
- v1.0.0 (2026-09-29): first stable release.
- v0.15.2 (2026-09-28): a keyboard plugged in after start did not type
  across; now rescanned every 2 s. Verified: 64 keys counted on the laptop.
- v0.15.1 (2026-09-28): Python 3.8 support; CI found a real 3.8 bug
  (`dict | dict`). Debian 11's security archive 404s: CI drops it.
- v0.15.0 (2026-09-28): first public release; the first Linux CI run found
  three real bugs (UDP `SO_REUSEADDR` port sharing, a port not freed on
  release, a handshake error escaping the dial loop).
