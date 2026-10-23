# State

**Last updated:** 2026-10-23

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

## The test machines

- **The Windows laptop** (Windows 10 22H2, the hub) and **the Ubuntu AIO**
  (Ubuntu 26.04, GNOME on Wayland, 2.4 GHz Wi-Fi with Ubuntu's default power
  saving).
- Both run the test build of 2026-10-19 - before send back, files and the
  fixes above.
- Checks on the AIO are made there by the maintainer, or by an assistant
  the maintainer coordinates outside this repository.

## Next - to publish 1.2.0

1. **The maintainer's manual test** on both machines, on a build of
   `release/1.2.0`: RELEASING.md section 3, which now has files, moving
   windows and Bangla, plus the points under "Open" below.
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
   - **The keyboard sign** - done, on the local branch `feat/keyboard-sign`
     (TESTLOG 2026-10-23); still to see on the AIO.
   - **Windows.Graphics.Capture** - built and measured on
     `feat/window-capture`, left off: Windows will not capture a window
     hidden the way a moved one is (moving-windows.md section 10, "Tried").
     The maintainer chooses.
   - **Drag and drop across the edge** - what it would take, on
     `feat/drag-and-drop` (docs/drag-and-drop.md); an experiment on the AIO
     first.
   - Then: sending a window on to a third device, the GNOME extension,
     monitor changes on Linux without a restart, *Find the pointer* on KDE,
     a PAKE.

## Test notes

- **Live tests timing out on CI**: two causes found and fixed - Tk garbage
  freed on network threads (conftest; LESSONS), and test ports taken by
  outgoing connections (`link/tests/ports.py`). The three-device join race
  is fixed too.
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
