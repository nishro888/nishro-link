# State

**Last updated:** 2026-12-01

## Versions

- **Published:** v1.0.1, "Latest" (2026-09-29).
- **1.1.0 was built, checked by the tooling and dated, but never released.**
  The maintainer's choice (2026-10-21): one release, 1.2.0, carries it. The
  CHANGELOG has its entries under the coming version.
- **1.2.0 - in preparation, nothing published.**
  - On `main`: moving windows (#6).
  - Pull requests, one commit each: #5 how work gets done, #7 Bangla from
    the other keyboard, #8 JPEG for busy windows, #9 a covered window keeps
    drawing, #10 a window from GNOME (stage 5), #11 design version 2, #12
    send one window back, #13 files over the clipboard.
  - Committed locally, not pushed yet (the maintainer pushes after his
    manual test): the three-device join fix, the test port fix, the
    Windows control API for the signed-in account only, file-copy
    progress, the licences, this docs pass, and personal details taken out
    of the test log.
  - All of it together, in the order it is to be merged, on the local
    branch `release/1.2.0` - a rehearsal of the merges. Conflicts in the
    notes files, and three in code (window_host.py, where the JPEG encoder,
    Bangla typing and GNOME's `open_window` meet in one call), all
    resolved. Full suite there: 2361 passed, 2 skipped - and one failure,
    see "Test notes".
  - **After the maintainer's manual test (2026-10-31)**, more for 1.2.0, as
    local branches stacked on `release/1.2.0`, in merge order:
    `fix/keys-windows-reserves` (Win+L from another keyboard locks the
    computer), `fix/files-read-as-person-linux`, and
    `feat/files-paste-on-demand` - files come only when something pastes
    them, and files dragged from Windows over the edge go to the other
    computer's folder, pictured following the pointer over there. Work in
    progress: see "Next" 1.
  - **Lite mode and Developer options (2026-12-01), for 1.2.0** (the
    maintainer's choice): `fix/lighter-helpers` (4cb2266) then
    `feat/lite-mode` (fe891c7), on top of `fix/avro-check-leak`, last in the
    merge order. They add the switch for moving windows, which the window
    never had. On the laptop, measured: 69 MB in Full, 56 MB in Lite. Not
    tried by hand. Next: the AIO, the Lite checks in RELEASING.md section 3,
    a day's memory (one step of 1 MB in the service is unexplained), and a
    computer with 8 GB. The manual's pictures (settings, tray) are older
    than it. TESTLOG 2026-12-01.

## The test machines

- **The Windows laptop** (Windows 10 22H2, the hub) and **the Ubuntu AIO**
  (Ubuntu 26.04, GNOME on Wayland, 2.4 GHz Wi-Fi with Ubuntu's default power
  saving).
- The laptop runs a development install of `feat/lite-mode` at `fe891c7`
  (2026-12-01, 06:34), in Full; the AIO, `b6a5689` (2026-11-21), to be
  updated to it next. Local branches stacked in merge order:
  `feat/files-paste-on-demand` <- `fix/clipboard-busy-read` <-
  `fix/keys-release-where-pressed` <- `fix/setup-name-clash` <-
  `fix/avro-check-leak` <- `fix/lighter-helpers` <- `feat/lite-mode`. The
  leak came with the Bangla pull request (#7),
  so its fix must be in 1.2.0. Watched for 3 hours after the install: the
  service no longer grows (TESTLOG 2026-11-29). The maintainer's paste
  laptop -> Files on the AIO worked (2026-11-02); dragging works both ways
  with the AIO's mouse, but a drag that went back and forth stuck - fixed
  in `204553a`, to try.
- Checks on the AIO are made there by the maintainer, or by an assistant
  the maintainer coordinates outside this repository.

## Next - to publish 1.2.0

1. **Finish files** (`feat/files-paste-on-demand`): dragging from the AIO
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
2. **Then, with his OK:** the local branches pushed as pull requests and
   merged in order - #5, #8, #9, #7, #10, #11, the fixes, #12, #13, file
   progress, licences, docs - with Squash and merge, each branch deleted
   after. A stacked branch is pointed at `main` BEFORE its base is deleted:
   deleting the base first closes it (it happened, 2026-10-20).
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
