# State

**Last updated:** 2026-12-23

## Versions

- **Published:** v1.0.1, "Latest" (2026-09-29).
- **1.1.0 was built, checked by the tooling and dated, but never released.**
  The maintainer's choice (2026-10-21): one release, 1.2.0, carries it. The
  CHANGELOG has its entries under the coming version.
- **1.2.0 - in preparation, nothing published.**
  - On `main`: moving windows (#6).
  - **Everything else is in pull requests, stacked in merge order
    (2026-12-23):** #14 `release/1.2.0-features` - the older pull requests
    #5 and #7-#13 merged in order with their conflicts resolved, and the
    work done between them (the three-device join fix, test ports, the
    control API for the signed-in account only, file-copy progress, the
    licences, docs), one commit per feature, 20 in all. On it, one squashed
    commit each: #15 files copied on Windows, #16 Win+L from another
    keyboard, #17 files read as the person on Linux, #18 files pasted on
    demand and dragged over the edge, #19 a busy clipboard looked at again,
    #20 a key ends where it began, #21 `--setup` runs again, #22 the Avro
    look's leak, #23 Lite mode and Developer options, #24 every key and
    button goes across (Ubuntu's own keyboard while driven, the number pad,
    side buttons), #25 the sign by the pointer, #26 the handle test without
    PowerShell, #27 helper tokens on standard input on Linux (one commit:
    its fix for CI squashed in, the maintainer's choice); and, added the
    next morning, #28 a test's stand-in helper cut off part-way (the
    suite's only warning) and #29 these notes with RELEASING's new checks;
    and at midday #30, a moved window's channel sent on by several threads
    at once - one lock, so each frame goes out whole and in order; and in
    the afternoon #31, a promise of files the clipboard refused for a moment
    - tried again at the helper's next looks, not dropped; and in the
    evening #32, four window tests that never closed their windows, which
    slowed every window after them (behind two failures in a full run),
    and the tests' waits for another thread, by the clock; and at night
    #33, two windows that blinked (reported): *Add a device* while it
    connects, and a box under the pointer crossing its example text; and
    #34, an open window's cost while nothing changes - only what changed is
    set now, 9-24% of a core down to under 1%; and late at night #35, the
    theme's buttons, boxes and scrollbars drawn in a fraction of the time -
    their pictures repeated once at load, not at every redraw; and #36, a
    device coming online or going offline changes its card in place instead
    of building every card again; and #37, two limits on a device card
    parted by a dot again - a dot saved encoded twice in 1.0.x - with a test
    that looks through every text file for text encoded twice.
  - **How to merge** (#14 says it): `main` must be up to date before a
    merge, so the stack is collapsed from the top - **Rebase and merge** #37
    into its base, then #36, #35, and so on to #15 into #14 - and #14 is then
    merged into `main` once, after one green run. #5 and #7-#13 are then
    closed as included, and the branches deleted at the very end.
  - **Known CI failures, all understood:** lint on #14-#20 (ruff F823, the
    `--setup` bug #21 fixes) and one Windows test on #14-#25 (the handle
    check #26 makes without PowerShell). **#26 and #27 green, 15 of 15**
    (#27 before its squash, which changed no file); after the squash, #27
    and #28 one red each, the race #30 fixes; **#29 green, 15 of 15**
    (TESTLOG 2026-12-23, midday); #30 one red, a paste test on Windows
    3.11, the refused promise #31 fixes (TESTLOG 2026-12-23, afternoon);
    **#31-#36 green, 15 of 15** (#35 after a fix for the old systems' CI
    jobs, squashed in). Once in #27's first run, Windows 3.11
    timed out in a paste test, not reproduced (TESTLOG 2026-12-23); if it
    comes back, run the job again and keep the paste broker's log in that
    test.
  - The local branches as they were before squashing: `backup/<name>`.
  - Lite mode, measured on the laptop: 69 MB in Full, 56 MB in Lite; no CPU
    saving shown. Still to see: a day's memory (one step of 1 MB in the
    service is unexplained) and a computer with 8 GB. The manual's pictures
    (settings, tray) are older than it.

## The test machines

- **The Windows laptop** (Windows 10 22H2, the hub) and **the Ubuntu AIO**
  (Ubuntu 26.04, GNOME on Wayland, 2.4 GHz Wi-Fi with Ubuntu's default power
  saving).
- The laptop runs a development install of `fe891c7` (Lite mode,
  2026-12-01); the AIO, `b6a5689` (2026-11-21). Neither has the work since:
  the laptop's install needs an administrator's yes, the AIO's the
  maintainer's password. The AIO ran the tests from a source copy of
  `2bd7936` (the sign), all passing (TESTLOG 2026-12-23). The maintainer's
  paste laptop -> Files on the AIO worked (2026-11-02); dragging works both
  ways with the AIO's mouse; a drag that went back and forth stuck - fixed
  in `204553a`, to try.
- Checks on the AIO are made there by the maintainer, or by an assistant
  the maintainer coordinates outside this repository.

## Next - to publish 1.2.0

1. **The checks by hand, with tonight's builds installed on both:** the
   AIO's own keyboard while the laptop's mouse drives it; the number pad
   both ways, with Num Lock on and off on each side; back and forward
   both ways; the sign after a copy, a cut and a paste - of text, an image
   and files - on either screen, from either keyboard, and none after
   Ctrl+C in a terminal; files pasted on the AIO (its paste helper now gets
   its token on standard input). Then the older ones, below.
   **Finish files** (`feat/files-paste-on-demand`, now #18): dragging from the AIO
   works (the maintainer, 2026-11-02); a drag that went back and forth
   stuck, and the design was gone over: a drag ends with its button
   (TESTLOG 2026-11-03), built, on both machines, not yet tried there.
   And a paste now gets the files as they are when it is made - a copied
   file deleted or held open since is left out and named, the rest
   arrive (TESTLOG 2026-11-03, later; the maintainer's choice): built,
   on both machines since 07:44 (2026-11-03). To try there,
   both ways and with either mouse: plain; over, home and over again; let
   go at home; Esc; a flick at the edge; clicks over there raising no pad.
   The picture on the AIO: under the pointer, or drifting? (The AIO's own
   mouse moves it from a position Nishro tracks from raw movement, without
   GNOME's acceleration.) Pastes: copied files with one deleted, a folder
   with one deleted, AIO -> laptop in Explorer. On Ubuntu, Files reads the
   clipboard on every change, so a copy comes when the pointer arrives:
   kept for 1.2.0 and said in the manual (the maintainer's choice,
   2026-11-03). Then Win+L by hand, and the rest of the manual test:
   RELEASING.md section 3, plus the points under "Open" below.
   **A game that reads raw mouse movement** (reported 2026-11-03: a
   browser game saw no movement from the AIO's mouse; a mouse plugged into
   the laptop worked). Cause: the laptop places its pointer for the other
   computer's mouse (SetCursorPos), which is no mouse input - programs
   reading raw input (games, a browser's pointer lock) see nothing. To
   build on its own branch: real relative movement while a program holds
   the pointer, the pointer kept on that computer meanwhile. The
   maintainer's choice (2026-11-03): after 1.2.0, as 1.2.1.
2. **Then the merges** (above; #14 has the steps). Nothing is merged
   without the maintainer.
3. **Code signing:** the maintainer applies to SignPath Foundation (2FA on
   GitHub first); then the SignPath project, the secret
   `SIGNPATH_API_TOKEN`, the variable `SIGNPATH_ORGANIZATION_ID`, and the
   "not code-signed yet" lines go. Until then the setup is unsigned. At the
   first signing, watch Inno's name and version strings, which it pads with
   spaces. `link/packaging/signpath/README.md` has the steps.
4. **Release** (RELEASING.md): `__stage__` empty, CHANGELOG `[1.2.0]` dated,
   the metainfo `<release>`, the file names in the docs; tag `v1.2.0-rc1`,
   install the published files on both, section 3 in full; then `v1.2.0`.
5. **Only after 1.2.0 is out**, in the maintainer's order, one at a time:
   - **1.2.1: raw mouse movement for games** (Next 1, above) - the
     maintainer's choice.
   - **Files on Ubuntu only at the paste**: a staging folder that fetches a
     file when it is opened (FUSE), so Files' look at the clipboard no
     longer brings the copy. And the Linux paste helper waits inside a
     paste while a big copy comes, answering nothing else meanwhile - a
     second paste at that moment could fail.
   - **The keyboard sign** - done, on the local branch `feat/keyboard-sign`
     (TESTLOG 2026-10-23); still to see on the AIO.
   - **Windows.Graphics.Capture** - built and measured on
     `feat/window-capture`, left off: Windows will not capture a window
     hidden the way a moved one is (moving-windows.md section 10, "Tried").
     The maintainer chooses.
   - **Drag and drop across the edge** - what it would take, on
     `feat/drag-and-drop` (docs/drag-and-drop.md). Dragging to the other
     computer's folder from Windows is now part of 1.2.0 (above).
   - **A GNOME Shell extension** to hide a window sent from Linux (it now
     stays on both screens) - the maintainer's choice, after 1.2.0.
   - **Ctrl+Alt+Del from another keyboard** - Windows takes it from no
     program; needs the SendSAS policy. After 1.2.0.
   - Then: sending a window on to a third device, monitor changes on Linux
     without a restart, *Find the pointer* on KDE, a PAKE.

## Test notes

- **Live tests timing out on CI**: two causes found and fixed - Tk garbage
  freed on network threads (conftest; LESSONS), and test ports taken by
  outgoing connections (`link/tests/ports.py`). The three-device join race
  is fixed too.
- **With Caps Lock on, two `test_window_win` tests fail** (Shift, Caps
  Lock: capitals where none were typed). Turn it off before judging. The
  Ctrl one failed once in a full run (2026-12-01), never again in 15 tries:
  unexplained.
- **`test_inject_win`'s exact-pointer test** fails while Nishro Link itself
  runs on the same laptop with the pointer on the other computer: it holds
  the pointer - or while someone uses the mouse. Not a fault in the code;
  run it with the laptop idle.
- **A menu test failed one run in three with the laptop in use** (a menu
  closes itself when the program loses the focus): fixed 2026-10-23 - the
  menu tests no longer depend on who has the focus.
- One full run reported 7 failures whose names were not captured; three
  runs of the same code since were clean. Run the suite with `-rf`.

## Open

- **Memory over days:** the fixed service was level over 3 hours of light
  use (TESTLOG 2026-11-29). To read again after some days of normal use,
  with moved windows and files sent: the service was 25.5 MB, the other
  three 21-23 MB each, at 01:03 on 2026-11-30. With `fe891c7` on the laptop
  since 06:34 on 2026-12-01, compare with its own figures instead (06:56, in
  Full: service 25.2 MB, tray 17.0, paste helper 14.4, desk agent 13.9).
- **The AIO once refused a window** (2026-10-15), cause unknown. Refusals
  now carry their reason - watch for it.
- **A device coming online or going offline costs the Overview about
  50 ms** after #36 (the cards changed in place; TESTLOG 2026-12-23, late
  night): the rest of the look - the page's other labels, and Tk drawing
  them (measured with the cards left out). Small enough to leave.
- **A moved window's own loopback socket keeps its 15-second connect
  timeout** as a read timeout (`window_host.one_window`; TESTLOG
  2026-12-23, midday). Harmless while a still window sends its whole
  picture every 10 s, and it is what ends a session whose service has
  hung - so a design question, not a quick fix: write that down in the
  code, or give the loopback a liveness of its own.
- **Windows programs that will not hide** this way (their own per-pixel
  transparency, some Store apps): to try on Chrome, Explorer and Office in
  the manual test (moving-windows.md section 8).
- **GNOME:** resizing the frame does not resize the window, and the dialog
  asks every time - both by Wayland's rules, both in the manual.
- **GNOME Files' clipboard types**: covered by the tests, not yet seen on the
  AIO.
- GNOME's Locate Pointer ripple has never been seen working on the AIO.
- The `.deb`'s remove path is tested by code review only.
- The real-machine sleep test of the dead-link fix (`6906f09`) is pending.
- Seen once (0.15.x): control flapping between machines ~3 times a second;
  not seen again.
- The social preview image must be uploaded by hand (repository Settings).
- Ideas: a Linux Wi-Fi power-save banner with a fix (like the Windows
  public-network one); a per-user handle so the tray works for source
  installs; a demo GIF for the README.
