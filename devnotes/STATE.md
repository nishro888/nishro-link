# State

**Last updated:** 2027-01-01

## Now - finishing: production ready

The maintainer (2026-12-30): "I want to finish the development on
nishro link as soon as possible, production ready version." What that
takes, his choice: 1.3.0 published (done, below); then only what would
hurt people using it - the `.deb` taken away cleanly (CI, done), the
laptop's sleep (done: TESTLOG), the memory over some days of use - and
**code signing**
(Next - to publish 1.2.0, item 3: his application to SignPath
Foundation first). No new features: the Linux touchpad, dragging over
the edge, the GNOME extension and the rest stay ideas.

**Reported 2027-01-01:** on the AIO, nothing copied there reached the
laptop for 14 minutes after files from the laptop had been put on its
clipboard, until its service was restarted (TESTLOG 2026-12-31). The fix:
the clipboard itself is asked whether the promise is still there
(`clip.marked`, DESIGN.md section 6) - merged as #102. And his ask, "a
feature to reset connection with connected devices for both devices" -
his choices: one press on either computer reconnects both and starts
their paste helpers fresh; in the tray menu and on Home, under Status
(beside Release input it would have stacked Home's cards on a smaller
screen). Built: **Reconnect** (`Node.reconnect`, the `reconnect`
message, DESIGN.md section 7), with the manual's pictures of Home and the
tray taken again. Next: its pull request; then both fixes built by hand,
installed on both computers and tried there (TESTLOG), before a release
on his yes - a feature, so 1.4.0.

## Published just before - 1.3.0

The maintainer's choice (2026-12-30): "Prepare 1.3.0" - everything on
`main` since 1.2.2 (game mode, the clipboard at the paste, the keyboard
sign, a paste's progress and Cancel), with only what changed since 1.2.2
checked again. Version 1.3.0, CHANGELOG and metainfo dated 2026-12-30,
the file names in the docs, the manual's settings picture. Checked:
every change by hand on both computers as it came (TESTLOG 2026-12-29
and 2026-12-30), and 1.2.2 with 1.3.0 linked, on the laptop (TESTLOG).
Merged as #98; built by hand, installed on both, the window and the
tray looked at on each; tagged `v1.3.0` on `1900cb7` on his yes and
published (TESTLOG 2026-12-30).

## Merged just before - a paste's progress in a window, with Cancel

The maintainer's look at the sign that says how far (item 5 below, on
the AIO, 2026-12-30): it works, but he wants "a proper window with proper
view" that "can be cancelled there by choosing close button or close it",
and "there should be way to cancel the copy". His choices: the window on
the computer receiving - Ubuntu gets one of Nishro Link's own, Windows
keeps Explorer's, whose Cancel must then stop the copy over the link
too; the sign by the pointer that says how far removed ("it's very
bad"); Cancel keeps the files that finished. And the keyboard sign "no
needed, you can keep it but can be enabled/disabled, by default
disabled". One pull request each, in order:

1. **The keyboard sign off until switched on** (`feat/keyboard-sign-off`):
   the switch in Settings -> Developer options stays, off in both modes.
   Merged as #95 (03438fb).
2. **Ubuntu: the window, and Cancel** (`feat/paste-window`) - the sign that
   says how far goes (`signs.pasting`, `Node.pasting`, `StandIns.waiting`
   removed). The service tells the helper how far a paste of stand-ins has
   come (`progress`: at the start, once listed, every `PROGRESS_S`); the
   helper shows `progress_tk.Windows` once it has gone on `SHOW_S`. Cancel,
   the close button or Esc says `cancel`: `PasteBroker._cancel` fails the
   paste (Files refused), the fetch stops at its next piece
   (`_StandInTarget.moving` -> `_wanted`, `ferr` to the sender), and the
   copy is promised again as new (`_again`) if still on the clipboard.
3. **Windows: Explorer's Cancel stops the copy** (`feat/explorer-cancel`). A `Stream` let go of before its end sets `Promise.cut`;
   a new Stream, or GetData for a file, clears it; `Promise.stopped` -
   `STOPPED_S` after, no Stream still read, the copy not over - and
   `cancel_stopped` in the helper's timer say `cancel`. A file already
   whole goes through `SHCreateStreamOnFileEx` and is not seen.

All three checked by hand on both computers, with main 7dd4dfe's builds
(TESTLOG 2026-12-30). Files' message after a Cancel kept, the
maintainer's choice.

## Before - a paste's progress in the receiver's own file manager (`feat/paste-progress`)

Asked for by the maintainer after the hand checks (2026-12-29): "receiver
device will show the progress, as the receiver device's explorer progress
bar, if possible"; of the ways offered he took "both, smooth". Four pull
requests, in order:

1. **The file a paste waits on comes first** (#91): the receiver
   says which (`fwant`), a sender that said it can (`"first"` in its list)
   sends it next and the rest on from it (`files.Offer.pieces`). The
   Windows helper says it for each file Explorer asks for.
2. **Windows** (#92): Explorer gets a
   stream of our own (`paste_win.Stream`), read as the file comes, so its
   bar moves within a big file; the last byte only once the file is
   checked. The service says how far each file has come (`growing`).
3. **Ubuntu** (#93): a folder's
   stand-in gets its tree once the list has come (`StandIns.grow`), each
   file a stand-in held only until it has come (`ready_file`) - Files' bar
   moves file by file, on any kernel with fanotify - and the file opened is
   asked for first (`on_want`). More than 4096 files: held whole.
4. ~~**Ubuntu, kernel 6.14+:** each read held only until its part has
   come (`FAN_PRE_ACCESS`).~~ Dropped, the maintainer's choice after a
   probe on the AIO (TESTLOG, design-decisions "Not each read held"):
   Files reads a file in one call, so it would gain nothing, and `cp`
   copied a stand-in let open early as zeros.
5. **The sign says how far** (`feat/pasting-sign`, after the hand check of
   1-3): on Ubuntu, while Files waits on a stand-in, the sign by the
   pointer says "Pasting from laptop… 45%" every half second
   (`signs.pasting`, `_StandInTarget._pasting`, `StandIns.waiting`,
   `Node.pasting`); then "Pasted from". The maintainer's choice: a single
   file showed no progress in Files at all.

## Merged just before - signs after a quick move (#90)

`main` (17fe34c) was installed on both computers and checked by hand with
the maintainer (TESTLOG 2026-12-29): all worked, but files copied on the
AIO and pasted on the laptop showed no signs in a quick first round. The
maintainer's choice, "faster on Ubuntu + log": a copy shortcut on Linux
looks at the clipboard first after 0.05 s, not 0.25 s
(`signs.LOOKS_S`), and a copy's or paste's sign left out because the
pointer had gone is said in the log (`Node._show_sign`). His choice too:
the Windows paste helper stays up while another computer is connected,
in Full and in Lite (`Node._keep_helper`) - its own commit on this
branch. Merged as #90 (2e4a534). After the progress bar: the
released-but-untested items.

## Merged just before - window capture: the findings, not the code

The maintainer's plan (2026-12-29), item 4, his choice A: keep
`PrintWindow`. October's Windows.Graphics.Capture branch (da68f79) was
built and measured; what it found - Windows will not capture a window
hidden as a moved one is, half the work not a third, pictures that say
nothing about a change - is now in docs/moving-windows.md section 10, with
why it was not taken. Docs only; the code stays off the repository.
Next: the released-but-untested items (item 5).

## Merged just before - the keyboard sign (#88)

The maintainer's plan (2026-12-29), item 3, his choice "By the pointer,
always": `feat/keyboard-sign-by-pointer`. "Keyboard -> aio" by the arrow,
on the computer the pointer comes to (Node._keyboard_moved, in
Node._apply: one comparison; drawn on a thread of its own), each time it
comes from another computer's screen. Its own switch, "Keyboard sign",
in Developer options beside "Signs by the pointer" - drawn the same way,
so the same cost and the same Lite rule. October's `feat/keyboard-sign`
(ad9150c, its own top-of-screen bar) was the reference only. Not yet
seen on the real machines: how it looks there.

## Merged just before - the clipboard at the paste, steps 1 to 3

The maintainer's plan (2026-12-29), item 2: "Ubuntu or Windows or anyone
shouldn't start copying unless user [does] it". Branch
`feat/clipboard-at-paste`, from `main`:

- **Done:** text and images copied on another computer are promised on
  Windows, as that kind only, and brought at the paste. Kept out of
  Windows' clipboard history. Not on Linux: GNOME's clipboard manager
  reads every copy as it is made (mutter's source), so there they come at
  the copy, as before - the Tk code for text is kept, not offered
  (`paste_tk.KINDS`). DESIGN section 6, design-decisions section 16.
- **Checked** on the laptop's real clipboard (TESTLOG 2026-12-29). Asked
  of the AIO (a probe that counts GNOME's reads of a copy; no answer yet):
  what mutter's source says, seen.
- **No notification for files a paste brought** (`files_last["paste"]`,
  tray.file_changes): the sign says how it went; only what could not come
  is still said. A failed paste: the sign only - question 3's
  recommendation, one line to turn.
- **The maintainer's answers** (2026-12-29): a helper that cannot start -
  wait for it; files on Ubuntu as stand-ins, held until their content
  comes; Win+V left out and a failed paste shows the sign only (both
  built).
- **Step 2, `feat/clipboard-helper-wait`** (on step 1): a copy waits for
  the paste helper - files, text and images - and nothing is fetched
  meanwhile. `PasteBroker.offer` never waits for a start (it was asked on
  the clipboard's thread, and waited up to HELLO_S); it says LATER, the
  clipboard offers again each tick (`ClipboardSync.waiting`,
  `pointer_here`), and the helper starts in the background, one start at
  a time, failed ones further apart. A kind the system's helper cannot
  hold (`paste.HELPER_KINDS`: text on Linux) is asked for at once, as
  before.
- **Step 3, `feat/linux-paste-standins`** (steps 1 and 2 merged): files
  on Ubuntu as stand-ins (`standins.py`). The copy says its top-level
  items (`clipmeta` `tops`, optional); the helper is handed an empty file
  of each size, or an empty folder, which Files' looks read without
  anything moving; fanotify holds the first open by another program, the
  copy comes beside them, and each item is put into its stand-in before
  that open goes on. The real fanotify tests passed on the AIO as root
  (TESTLOG); still to see with both computers on 1.3: a real paste in
  Files. Merged, then the join gap (a switch pressed as a computer joins
  reached no link) and names that only look like a drive (#87).

## Merged just before - game mode

Asked for by the maintainer (2026-12-29): "raw mouse for games, also for
browser games, and ... a game mode so mouse and keyboard inputs gets
prioritized properly", switched in the window, the tray's menu and with a
shortcut that shows the new state for a moment; while a game holds the
pointer, the edges wait (his choice). One development at a time: this
first, then the clipboard fetched only at a paste, the keyboard sign and
window capture.

- **Phase 1, `feat/game-mode`:** the switch (Home, tray, Ctrl + left Alt +
  G; one for the group, decided by the hub as Caps Lock is), a Windows
  computer seeing a game hold its pointer and saying so, the driving
  computer sending its mouse's counts (`r`) with the edges paused, the
  program's priority raised, the signs. Real raw input on the laptop gets
  exactly the counts sent (TESTLOG 2026-12-29).
- **Phase 2a, `feat/game-mode-raw`** (on phase 1): a Windows mouse's own
  counts, read as raw input while a game holds the pointer it drives, in
  place of the hook's movement after Windows' pointer speed. Checked on
  the real Windows (TESTLOG 2026-12-29).
- **Phase 2b, `feat/game-mode-linux`** (on phase 2a): a game on Linux.
  The maintainer's choice (2026-12-29): "only switchable mode" - in game
  mode a Linux screen holds the pointer from when it comes until game
  mode goes off; the movement on a second, relative-only virtual device
  (the first has no relative axes: `REL=140`, the wheels only, on the
  AIO), which the capture refuses (P6).
- **Not yet:** a real game on either computer - it needs the build
  installed on both.

## Versions

- **1.3.0 - published 2026-12-30**: the tag `v1.3.0` on `1900cb7`
  (#98), the maintainer's "Yes, publish 1.3.0" after both computers
  ran its builds. Game mode, the clipboard at the paste, the keyboard
  sign, a paste's progress with Cancel (CHANGELOG).
- **Published:** v1.3.0, "Latest" (2026-12-30); before it v1.2.2
  (2026-12-28), v1.2.1 and
  v1.2.0 (2026-12-27) and v1.0.1 (2026-09-29).
- **1.2.1 - published 2026-12-27**: the tag `v1.2.1` on `59fbe6e` (#76),
  the maintainer's "1.2.1 now" (TESTLOG 2026-12-27, late night). One fix. On the AIO, Ubuntu's box said Nishro Link had closed
  unexpectedly: a paste helper started again by the box's Relaunch
  dialled a service long gone (TESTLOG 2026-12-27, late). The paste
  helper and the two window helpers now end with one line when the
  service does not answer. Only that (his choice): no wider guard
  around every helper.
- **1.2.2 - published 2026-12-28**: the tag `v1.2.2` on `7390cdf` (#78),
  the maintainer's "yes, start 1.2.2" (TESTLOG 2026-12-28). The two small
  ones of item 5 below, each with a test that failed without it: the
  release title's space, and `clip.py`'s file addresses written without
  `as_uri`. Its title came out right with no hand fix. The maintainer's
  standing word (2026-12-27): publish as soon as a change is ready and
  checked on both computers; the tag still waits for his yes.
- **1.1.0 was built, checked by the tooling and dated, but never released.**
  The maintainer's choice (2026-10-21): one release, 1.2.0, carries it. The
  CHANGELOG has its entries under the coming version.
- **1.2.0 - published 2026-12-27**: the tag `v1.2.0` on `5052b0e`, built
  and published by the Release workflow (TESTLOG 2026-12-27, night). Its
  story:
  - The stack, merged with the maintainer's yes on the night of
    2026-12-23: #15-#37 collapsed from the top into #14 with Rebase and
    merge, then #14 into `main` after one green run - 44 commits, one per
    feature: the older pull requests #5 and #7-#13 (closed as included)
    and the work between them, files over the clipboard and across the
    edge, Lite mode and Developer options, the keys and buttons that did
    not go across, the sign by the pointer, helper tokens on standard
    input on Linux, and the fixes and speed-ups of the last days
    (CHANGELOG; TESTLOG 2026-12-23 and 2026-12-24).
  - Then the release's preparation, #38, merged (3afa871).
  - **Its first builds** (of `3afa871`): the Release workflow, run by hand
    on `main`, made the setup and the `.deb` and published nothing; both
    scanned clean, the `.deb` checked on the AIO (TESTLOG 2026-12-24,
    before dawn); in the morning installed on both, as a user would, and
    connected (TESTLOG 2026-12-24, morning). Then the fixes below, so the
    builds were made again.
  - **A fix after those builds** (2026-12-24, the maintainer's report that
    morning): on the AIO the sign after a copy showed far from the
    pointer. The Linux capture added up the mouse's counts; GNOME moves the
    pointer by libinput's acceleration. Fixed on
    `fix/linux-pointer-acceleration` (#40), a pull request on
    `docs/release-builds` (#39): the same acceleration, ported from libinput 1.31.1
    (`pointer_accel.py`), with GNOME's settings. The AIO's recording
    replayed through the capture follows the real pointer within 1.4 px,
    hand-overs included (TESTLOG 2026-12-24, late morning); and live on the
    AIO, 0.3 px over 7,300 px of travel (TESTLOG 2026-12-24, midday).
  - **Then the pointer's start** (found checking that fix; the maintainer's
    choice, 2026-12-24): `fix/linux-pointer-start` (#41), a pull request on
    #40. On Linux the pointer is put where GNOME starts it - nine tenths of
    the way across and down the main monitor - two seconds after the
    service starts, and in each new session as soon as its desktop has
    started (its Wayland socket, watched for every half second), so the
    capture counts from where the pointer is (TESTLOG 2026-12-24, midday).
  - **And a second *find the pointer*** soon after the first, dropped on
    Linux while the first kept GNOME's setting on (the AIO's journal,
    TESTLOG 2026-12-24, late morning and midday; the maintainer's choice:
    in 1.2.0): `fix/find-pointer-twice` (#42), a pull request on #41 - a
    Ctrl again, the setting kept on until that ripple is done too, and the
    log's reason the true one when nothing is shown (TESTLOG 2026-12-24,
    afternoon).
  - **And the manual's header**, which said "Version 1.1" (the maintainer's
    choice: in 1.2.0): `docs/manual-version` (#43), a pull request on #42,
    with a test holding it to the version (TESTLOG 2026-12-24, afternoon,
    later).
  - **And two or more monitors on Linux** (found checking #41; the
    maintainer's choice: in 1.2.0): `fix/linux-monitors-at-login` (#44), a
    pull request on #43. Started at boot, before anyone logs in, the
    service took the kernel's first monitor and kept its size until it
    restarted. Now the capture and the virtual pointer follow each new size
    (its axes 0..65535, made once), the pointer is put in step at a login
    once the session's monitors are seen, and a peer keeps its own size at
    once - so a monitor plugged in needs no restart either (TESTLOG
    2026-12-24, late afternoon). Checked with one monitor only: none with
    two here.
  - **#39-#44 merged** (2026-12-24, evening, with the maintainer's yes,
    after the AIO's live check of #44's axes): the stack collapsed from the
    top into #39, then #39 into `main` (`9b1ddc1`). **The builds made again
    from it:** the Release workflow by hand, published nowhere; both
    scanned clean (TESTLOG 2026-12-24, evening). Installed on the laptop
    that evening; replaced by the builds of `5c8596a` (below).
  - **And every move of the Linux pointer counts** (found in the AIO's
    live check of #44; the maintainer's choice: in 1.2.0):
    `fix/linux-unchanged-move` (#46), a pull request on #45. The kernel
    drops an absolute value an axis already has, so a move back to where
    the virtual pointer last put the pointer did nothing once the
    computer's own mouse had moved it; such a move is now sent as a change,
    one value off first (TESTLOG 2026-12-24, evening, later). The
    laptop's whole suite with it: only `test_inject_win.py` failed, run
    while the setup's wizard was open as administrator, and it passed on
    its own afterwards. CI 15 of 15. The AIO's run of its tests from a
    source copy: none failing; and live there, every spot in the pixel
    asked, 0,0 too (TESTLOG 2026-12-24, night, late).
  - **#45 and #46 merged** (2026-12-24, night, with the maintainer's
    yes): #46 into #45's branch, then #45 into `main` (`5c8596a`), both
    with Rebase and merge, the tree tested. **The builds made a third
    time** from it: the Release workflow by hand, published nowhere;
    both scanned clean (TESTLOG 2026-12-24, night). The checks by hand
    are made with those of the stack's top instead ("Next", item 1),
    which hold the pull requests below. The AIO has checked
    their `.deb`, read-only: as built (TESTLOG 2026-12-24, night, later);
    then installed it, with the maintainer's yes (night, late).
  - **And the setup waits for the service to stop** (seen in each of
    the laptop's three installs that day; the maintainer's choice: in
    1.2.0): `fix/setup-waits-for-service` (#48), a pull request on #47.
    The setup killed the service while it was still stopping, and
    Windows' recovery started it again in the middle of the copy; now
    the stop is waited for, up to 10 s, and a service that will not stop
    has its recovery cleared before it is closed. Its setup, built by the
    Release workflow from the branch and installed on the laptop: no
    service killed, none started during the copy (TESTLOG 2026-12-24,
    night, later). The `.deb` does not change.
  - **And the same position again is not put again** (noted in the AIO's
    check of #46; the maintainer's rule: what is raised is fixed in
    1.2.0): `perf/driven-repeats` (#49), a pull request on #48. Since
    #46, a move to the values last sent cost the Linux desktop two
    frames, and while the driving mouse pushes against an edge with
    nothing beyond, the same position comes at every report of it. Now
    the node puts such a repeat only if its own mice have moved the
    pointer since, or a second has gone by (TESTLOG 2026-12-24, night,
    late). Both builds change.
  - **And the docs on the pointer's start** (seen in the AIO's install):
    `docs/pointer-start-with-a-peer` (#50), a pull request on #49. After
    an update the pointer jumps to its start only if no other computer
    has the cursor at the two-second mark; with one connected - the usual
    case - it is put in place as it comes back. The CHANGELOG and the
    check by hand said it always jumps. A test holds it; no code changes
    (TESTLOG 2026-12-24, night, late).
  - **And Ubuntu's own address** (seen on the AIO; the maintainer's
    rule): `fix/linux-own-address` (#51), a pull request on #50. Details
    said "Address: —" for the AIO, and setup on a listening computer
    printed none to type: both asked the computer's name, which Debian
    and Ubuntu give 127.0.1.1. Now one function, discovery's, asks the
    route first (TESTLOG 2026-12-24, night, late). Both builds change.
  - **And the look at the monitors on Linux** (the AIO's journal; the
    maintainer's rule): `perf/linux-monitor-looks` (#52), a pull request
    on #51. Each look ran `xrandr` through `runuser`, every 3 s: a login
    session opened and closed each time, about 2,400 lines an hour in
    the journal. Now small files are read every half second - the
    kernel's connectors, GNOME's `monitors.xml` - and the monitors are
    asked when one changes or a desktop starts, at the usual pace for
    ten seconds after, and twice a minute otherwise (TESTLOG 2026-12-24,
    night, late). Both builds change; Windows behaves as before.
  - **And Linux with no default route** (#51's limit, found reading it;
    the maintainer's rule): `fix/linux-address-without-route` (#53), a
    pull request on #52. Two computers on one cable, or a network with no
    gateway: no route to ask, and the name 127.0.1.1 - so Details and
    setup showed no address, and discovery had no network of its own to
    ask on (255.255.255.255 has no route there). Now each interface's
    address is listed after the route's (`SIOCGIFADDR`); a computer on two
    networks shows both, as on Windows (TESTLOG 2026-12-25, after
    midnight). Both builds change; Windows behaves as before.
  - **And a test 75 s faster:** `test/window-token-wait` (#54), a pull
    request on #53 - a test whose helpers never come waited 25 s for
    each (TESTLOG 2026-12-25, after midnight). Tests only.
  - **The builds made a fourth time**, of the stack's top (`94155ea`:
    #47-#54 on `5c8596a`): the Release workflow by hand, published
    nowhere; both scanned clean, and the `.deb` holds the branch's code
    (TESTLOG 2026-12-25, after midnight). The fixes below follow, so they
    will be made again.
  - **And two things the docs did not say** (the maintainer's choices,
    2026-12-25): `docs/touchpad-and-public-upgrade` (#55), a pull request
    on #54. A Linux laptop's touchpad is not read yet, so the pointer goes
    across with a mouse there (requirements; manual section 9). And an
    update on Windows puts back the setup's own firewall rule, for private
    networks, so an allowance Windows' own question gave on a public
    network goes (CHANGELOG; manual sections 19 and 20). Docs only.
  - **And network cards only** (the AIO's check of #53, which it ran from
    a source copy of `94155ea`: none failing): `fix/linux-virtual-interfaces`
    (#56), a pull request on #55. With libvirt and Docker installed, the
    AIO listed its own address and then 192.168.122.1 and 172.17.0.1 -
    bridges no other computer can reach - in Details and as networks to
    search on. Now only an interface with a device behind it (sysfs) is
    listed, the route's always, and a VPN's after the cards' (TESTLOG
    2026-12-25, after midnight). Both builds change; Windows behaves as
    before.
  - **And CI names its slowest tests** (the maintainer's choice,
    2026-12-25): `chore/ci-durations` (#57), a pull request on #56 -
    each of CI's three test runs ends with its ten slowest
    (`--durations=10`), and `test_ci.py` holds it (TESTLOG 2026-12-25,
    after midnight). Nothing built changes.
  - **And a network made on a card** (the AIO's check of #56: on its
    hardware the cards' rule gave exactly its Wi-Fi's address; and its
    note): `fix/linux-interfaces-on-a-card` (#58), a pull request on #57.
    A VLAN, a bond or a macvlan has no device of its own in sysfs, so a
    second network on one was left out; now what an interface is made
    from (`lower_<name>`) is asked too, and a bridge a card is joined to
    counts while Docker's and libvirt's do not (TESTLOG 2026-12-25, after
    midnight). Both builds change; Windows behaves as before.
  - **And 41 s of waiting for nothing** (#57's first report, the same in
    every job): `test/waits-for-nothing` (#59), a pull request on #58 -
    a paste helper that never says hello waited `HELLO_S`, 15 s; a window
    that never arrives `WINDOW_WAIT_S`, 12 s, in two tests; and a join
    dialled a made-up hub at 10.0.0.5, 3 s and a packet onto the network.
    Now short in those tests, and the join's hub a socket on loopback
    (TESTLOG 2026-12-25, after midnight). Tests only.
  - **And the tests' own flakes** (the maintainer's "fix all"):
    `test/tidy-test-runs` (#60), a pull request on #59. No collection by
    itself during a window test (a Tk variable freed on a dialog's
    worker: 7 s, CI's Ubuntu 20.04); `test_helper_tokens`' stand-ins for
    the test's own thread only (the AIO's warning); the tests' hubs and
    discovery on loopback only (the AIO's note) - which needed
    `free_port()` to ask at 127.0.0.1 too, as Windows hides one from the
    other; `test_paste.py`'s 74 channels closed, and its pair's broker
    log kept; the frame's resize test made on Tk's thread, not paced by
    sleeps (a CI flake). `test_ui_tk`'s 2-second waits were already 10 s
    by the clock (c9cb3af, in `main`). The program behaves as before
    (TESTLOG 2026-12-25).
  - **And a link dropped after a stall, ended whole** (found by #60's
    count of threads): `fix/channel-closed-when-full` (#61), a pull
    request on #60. `LineChannel.close()` put its word to stop on the
    queue without waiting, and a stalled link's queue is full: the
    sender then waited on it for as long as the program ran, with every
    frame it held - one more per link dropped after a stall. Now room is
    made for the word (TESTLOG 2026-12-25). Both builds change.
  - **And the small tidies:** `chore/small-tidies` (#62), a pull request
    on #61. `give_secret` given twice passes over the second (it raised);
    the drop pad covers every monitor's area as GTK gives them, and the
    sign fades through the widget's opacity - the screen's size and the
    window's opacity are deprecated in GTK 3, CI's four warnings, and its
    GTK tests now fail on any; `build-windows.ps1` asks Python for a
    module through `Test-Import`, so a missing one no longer stops it
    under Windows PowerShell 5.1 (TESTLOG 2026-12-25). Nothing changes
    for someone using the program; both builds do, a line or two.
  - **And a moved window's quiet limit, on purpose:**
    `fix/moved-window-liveness` (#63), a pull request on #62. The 15 s
    left on a moved window's own channel from connecting was the only
    thing that brought a window home from a computer gone silent (a
    dropped link closes no window channel), and it cut the frame's 20 s
    to open down to 15. Now `winmove.QUIET_S`, set by the session: none
    while the frame opens (`READY_S` decides), 15 s from "ready"; only on
    that channel (`PlainChannel.patience`), as the one between computers
    waits as long as it takes. The window-link quiet test 7 s -> 1.6 s
    (`Node.WINDOW_DIAL_S`). Both builds change (TESTLOG 2026-12-25).
  - **And the Home page steady as the status changes:**
    `perf/steady-status-card` (#64), a pull request on #63. The 50 ms a
    device coming online cost the open Home page were not its drawing:
    the Status card was as wide as its words, so a change of its widest
    value moved the Control card beside it, and Tk laid out and painted
    every widget in both. Now its values have a column of 26 of their
    font's "0" (182 px, wrapped in it) and its hints a place kept for
    them: 54 -> 14 ms a device coming or going, 9 -> 6 ms the pointer
    moving to another computer. The card is 354 px at 100 % (288 in the
    same state before), and a value wraps past 182 px instead of 230.
    CI's Linux jobs then showed the card cut off beside Control: DejaVu
    Sans is a quarter wider than Segoe UI, and side by side came from a
    fixed width. So both cards take their widths from the window alone
    (`_fit_overview`): Status packed first, at most half the row; Control
    the rest, its name and the line under it one line each, cut short with
    "…" where it is narrower; side by side only while each has the least
    it needs; each (i) just after its value. On Windows' fonts the widths
    are the first version's. The manual's Home pictures and the README's
    overview made again, the laptop idle (TESTLOG 2026-12-25, morning).
    CI's Linux then showed the card 6 px narrower with values long enough
    to bring the page's scroll bar: the widths are now the page's with the
    bar, shown or not (`Scroll.steady_width`). Both builds change.
  - **And the Linux virtual pointer no joystick:** `fix/linux-no-joystick`
    (#65), a pull request on #64 - the last of the maintainer's "fix all"
    (2026-12-25). The kernel's joystick driver gave the absolute device
    `/dev/input/js0`; it now declares `BTN_TOUCH`, never sent, which that
    driver leaves alone, and udev still calls it a mouse and a keyboard -
    one device still (the maintainer's choice: two would lose the order of
    Ctrl and a click). X.Org's old evdev driver would take it for a
    touchpad and move it by distances, so the `.deb` ships
    `60-nishro-link.conf`, `"Mode" "Absolute"` for this device alone (by
    hand from source). **Seen on the AIO** from a source copy (2026-12-25,
    the maintainer's yes there): no `js` in its handlers, the same udev
    names and libinput line, and every move, button, key and Ctrl+click as
    before (TESTLOG, late afternoon). Still to see with the build
    installed: RELEASING section 3's "No joystick".
  - **And Caps Lock one for every computer** (the maintainer's choice,
    2026-12-25: "caps lock change should affect all connected device, and
    states should be same everywhere"; in 1.2.0 under his "fix all"):
    `feat/caps-lock-everywhere` (#66), a pull request on #65. The key
    still goes where the pointer is. Each computer reads its own -
    Windows' `GetKeyState` in the desk agent, four times a second; Linux's
    virtual device's own light (it now declares lights), five - a member's
    change goes to the hub (`capsnow`), the hub decides in the order they
    come and tells everyone (`caps`), and the others press Caps Lock
    where theirs differs (`inject.CapsKeeper`). Its presses on their way
    are counted and the computer reads "cannot tell" until they land: on
    paper, a Caps Lock pressed by mistake and at once again, its two words
    together over Wi-Fi, had left every computer on. Where Caps Lock is
    another key, one press and no more. On Linux a held keyboard's lamps
    are set from the virtual device's; Bangla typing takes the reading;
    the baton's never-sent `toggles` is gone. **Seen on the AIO** from a
    source copy (2026-12-25, the maintainer's yes there): the desktop sets
    the virtual device's lights, and every keyboard's, within about 5 ms
    of a press through it, and the tests pass there (TESTLOG, late
    afternoon). Still to check by hand, with the builds installed:
    RELEASING section 3's Caps Lock item - on the laptop that also shows
    whether `GetKeyState` follows in the agent, which the design counts
    on. Both builds change. CI 15 of 15, on `6406db8` and on `b36e20b`
    (DESIGN.md's wording amended).
  - **The builds made a fifth time**, of the stack's top (`6406db8`:
    #47-#66 on `5c8596a`): the Release workflow by hand, published
    nowhere; both scanned clean, and the `.deb` holds the branch's code
    and the X.Org file (TESTLOG 2026-12-25, afternoon, later). #66 was
    amended after, for DESIGN.md's wording alone (`b36e20b`), so they are
    still its code. The `.deb` checked on the AIO, read-only: as built,
    and only the files expected changed (TESTLOG, late afternoon). **Installed
    on both** that evening, with the maintainer's yes, after the AIO's
    checks of #65 and #66 had passed: the AIO's device has no joystick and
    has its lights, and the two connected again at once (TESTLOG
    2026-12-25, evening). Next, RELEASING section 3 by hand.
  - **And a paste test's race** (#67's CI, 2026-12-25):
    `fix/paste-stand-in-listed-first` (#68), a pull request on #67, in
    the tests alone. `test_paste.py`'s stand-in helper said hello inside
    its constructor and was listed after it, so a test that waited for
    the broker to hear it could find its list empty - once, on CI's
    Windows runner. Now it is listed first. With the window held open,
    three tests failed every time before and none after (TESTLOG
    2026-12-25, evening). The builds are unchanged: tests are not in
    them.
  - **And the sign by the pointer on the AIO, from the maintainer's hand
    checks** (2026-12-26): four pull requests, each on the one before,
    the first on #68:
    - #69 `fix/linux-sign-own-size`: on Linux each sign has its own
      size, not that of the longest (TESTLOG 2026-12-26, afternoon).
    - #70 `test/gtk-deprecations-ours-only`: GTK's deprecated calls fail
      a test only where they are ours (Python 3.14's GTK).
    - #71 `fix/linux-pointer-home-frames`: the Linux pointer was 103 px,
      then 20-140 px, off after a return. A mouse's counts are the
      desktop's by when they were made, and from the start of a let-go
      (TESTLOG 2026-12-26, afternoon and evening).
    - #72 `fix/linux-let-go-at-once`: after a return the pointer stood
      still ~50 ms and a key pressed then was lost, while the devices
      were let go one by one; now all at once (TESTLOG 2026-12-26,
      night).
    CI 15 of 15 on each. The `.deb` of #72's branch (`6c87278`, the
    Release workflow by hand, published nowhere) checked on the AIO and
    installed there, with the maintainer's yes: every sign at its place,
    six of six, and the pointer moving 5-7 ms after a return, where it
    was 52-55 ms (TESTLOG 2026-12-26, night). The laptop's build is
    still the fifth (`6406db8`): #69-#72 change only Linux code, tests
    and notes.
  - **And the sign's helper after a logout** (the maintainer's hand
    check, 2026-12-27): #73 `fix/sign-helper-back-after-login`, on #72.
    The helper that draws the sign on Linux went with the session and
    nothing started another; now it is started again when it goes, at
    once when a desktop starts, and counts as working only once it has
    stayed up a minute (TESTLOG 2026-12-27). On the AIO with its build:
    the sign after a logout and a login.
  - **#47-#73 merged** (2026-12-27, evening, with the maintainer's yes):
    #69-#73 first squashed into one commit each, the same trees; the stack
    collapsed from the top into #47, then #47 into `main` - 27 commits,
    one per feature. The last checks by the two suites and by scripts,
    the maintainer's choice: no more by hand (TESTLOG 2026-12-27,
    evening). Then the dates moved to the tag's day, here.
  - The local branches as they were before squashing were kept as
    `backup/<name>`. On 2026-12-28 they went with the other old local
    branches (108 in all), after one bundle of all of them was saved on
    the laptop; kept: `feat/keyboard-sign`, `feat/window-capture`,
    `feat/drag-and-drop`.
  - Lite mode, measured on the laptop: 69 MB in Full, 56 MB in Lite; no CPU
    saving shown. Still to see: a day's memory (one step of 1 MB in the
    service is unexplained) and a computer with 8 GB.

## The test machines

- **The Windows laptop** (Windows 10 22H2, the hub) and **the Ubuntu AIO**
  (Ubuntu 26.04, GNOME on Wayland, 2.4 GHz Wi-Fi with Ubuntu's default power
  saving).
- Both run 1.2.2 (TESTLOG 2026-12-28): the Release workflow's build of
  `7390cdf` made by hand before the tag, installed over 1.2.1 - the
  laptop's setup, the AIO's `.deb`. The published `.deb`
  holds the same files but one line, the build's time in its Debian
  changelog; the published setup is from the same commit.
- Before them, 1.2.0 as published (TESTLOG 2026-12-27, night). The
  laptop: the published setup. The AIO: the Release workflow's `.deb` of
  `5052b0e`. They replaced the builds of the stack's branches (`6406db8`
  on the laptop, from 2026-12-25; on the AIO those of #72's and #73's
  heads, 2026-12-27).
- Before them, installed on 2026-12-24. The laptop: the setup from #48's
  branch (`3094d9d`, the code of `5c8596a`), installed at night over
  those of `5c8596a`, which went over those of `9b1ddc1` an hour
  earlier. The AIO: the
  `.deb` of `5c8596a`, checked there and installed at night over that of
  `3afa871` (the install of `9b1ddc1`'s was withdrawn for it).
  In the morning: the laptop's setup over the 1.0.1 setup's
  install (which held a development build of `fe891c7`), the AIO's `.deb`
  over its development build of `b6a5689`. The AIO ran the whole suite from a source copy
  of `3eec416` (the stack's top), with a display and without, none
  failing (TESTLOG 2026-12-24). The maintainer's
  paste laptop -> Files on the AIO worked (2026-11-02); dragging works both
  ways with the AIO's mouse; a drag that went back and forth stuck - fixed
  in `204553a`, to try.
- Checks on the AIO are made there by the maintainer, or by an assistant
  the maintainer coordinates outside this repository.

## Next - to publish 1.2.0

1. **The checks: done (2026-12-27).** By hand on the AIO, F1-F8 of the
   stack's list with #72's and #73's builds; then, the maintainer's choice,
   the rest by the two suites and by scripts (TESTLOG 2026-12-27). What
   follows was the plan before. **The checks by hand, with builds of the
   stack's top (#47 and the pull requests on it): the Release workflow by hand on its branch (its
   tree is what `main` will have), published nowhere, installed on both**
   (the
   AIO's with `--reinstall`: the same version as installed; RELEASING.md
   section 3 now has the checks for #40-#44): the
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
   mouse moves it from a position Nishro works out; since 2026-12-24 with
   GNOME's acceleration - and the sign after a copy, made with the AIO's
   own mouse after quick and slow moves, should come by the pointer's
   tail.) Pastes: copied files with one deleted, a folder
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
   maintainer's choice (2026-11-03): after 1.2.0, as 1.2.1 - a number
   that went to a fix on 2026-12-27; it comes in the next release.
2. **The merges: done** (2026-12-24: the night's stack, then #39-#44 in
   the evening; 2026-12-27: #47-#73; each with the maintainer's yes;
   TESTLOG).
3. **Code signing:** the maintainer applies to SignPath Foundation (2FA on
   GitHub first); then the SignPath project, the secret
   `SIGNPATH_API_TOKEN`, the variable `SIGNPATH_ORGANIZATION_ID`, and the
   "not code-signed yet" lines go. Until then the setup is unsigned. At the
   first signing, watch Inno's name and version strings, which it pads with
   spaces. `link/packaging/signpath/README.md` has the steps.
4. **Release: done (2026-12-27).** As planned (RELEASING.md):
   prepared on `main` (2026-12-24) -
   `__stage__` empty; CHANGELOG's `[1.2.0]` and the App Center's
   `<release>` dated 2026-12-27 (moved from 2026-12-24 with the last notes); the file names in the docs; the manual's
   and README's pictures where the window changed. After item 1, the
   maintainer's tag `v1.2.0` publishes it - no `-rc1` first, the
   maintainer's choice (2026-12-24). If the tag's day is not 2026-12-27, both dates move to it
   first: a test holds them equal. Then section 4's checks with the
   published files.
5. **Only after 1.2.0 is out**, in the maintainer's order, one at a time:
   - **Two small ones found at the release** (the maintainer: after
     1.2.0) - **done, in 1.2.2** (Versions, above): the Release workflow names the release "Nishro Link 1.2.0 ",
     as `print(__version__, __stage__)` leaves a space when the stage is
     empty (the title was put right by hand, and again for 1.2.1); and `clip.py` gives Files
     its addresses by `PurePosixPath.as_uri()`, deprecated in Python 3.14
     and to go in 3.19 (seen in the AIO's suite).
   - **The next release: raw mouse movement for games** (Next 1,
     above) - the maintainer's choice.
   - **A Linux laptop's touchpad**, read as libinput reads it (Open,
     below) - the maintainer's choice (2026-12-25).
   - **Files on Ubuntu only at the paste**: a staging folder that fetches a
     file when it is opened (FUSE), so Files' look at the clipboard no
     longer brings the copy. (Text and images: Now, above.) And the Linux paste helper waits inside a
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
   - Then: sending a window on to a third device, *Find the pointer* on
     KDE, a PAKE.

## Test notes

- **Live tests timing out on CI**: two causes found and fixed - Tk garbage
  freed on network threads (conftest; LESSONS), and test ports taken by
  outgoing connections (`link/tests/ports.py`). The three-device join race
  is fixed too.
- **With Caps Lock on, two `test_window_win` tests fail** (Shift, Caps
  Lock: capitals where none were typed). Turn it off before judging - and
  since #66 a Nishro Link running there turns it on with the other
  computer's. The Ctrl one failed once in a full run (2026-12-01), never
  again in 15 tries: unexplained.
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

- **A Linux laptop's touchpad moves nothing Nishro Link sees** (found
  reading the code, 2026-12-24): a touchpad reports positions, which the
  capture does not read, so on such a laptop the pointer crosses to another
  computer only with a mouse, and the sign shows where the mouse last left
  the pointer. In every version; the AIO has no touchpad. A fix reads the
  touchpad as libinput does (its own acceleration too): after 1.2.0, the
  maintainer's choice (2026-12-25), and the requirements and the manual
  say so (#55). What it does meanwhile, from the code: taken with the
  mouse while the pointer is away, so moving on it does nothing there and
  pressing it down is a left click there; with this computer driven from
  another, pressing it down takes control back, moving does not. A touch
  goes over as a key (`BTN_TOUCH`, `BTN_TOOL_*`) that neither system acts
  on - the Linux virtual device does not declare it, and Windows has no
  key for it: harmless, and for that fix to stop.
- **Memory over days:** the fixed service was level over 3 hours of light
  use (TESTLOG 2026-11-29). To read again after some days of normal use,
  with moved windows and files sent: the service was 25.5 MB, the other
  three 21-23 MB each, at 01:03 on 2026-11-30. With `fe891c7` on the laptop
  since 06:34 on 2026-12-01, compare with its own figures instead (06:56, in
  Full: service 25.2 MB, tray 17.0, paste helper 14.4, desk agent 13.9).
  The AIO, with the build of 5c8596a: 71.2 MiB for the whole unit at
  16 h 42 min, no swap, flat but for one step of the drag picture's helper
  in the night (56.6 -> 70.2 MB, no CPU used; TESTLOG 2026-12-25, late
  afternoon) - unexplained; to read again with 1.2.0 installed.
- **The AIO once refused a window** (2026-10-15), cause unknown. Refusals
  now carry their reason - watch for it.
- **Windows programs that will not hide** this way (their own per-pixel
  transparency, some Store apps): to try on Chrome, Explorer and Office in
  the manual test (moving-windows.md section 8).
- **GNOME:** resizing the frame does not resize the window, and the dialog
  asks every time - both by Wayland's rules, both in the manual.
- **GNOME Files' clipboard types**: covered by the tests, not yet seen on the
  AIO.
- GNOME's Locate Pointer ripple: seen on the AIO at last (2026-12-27,
  F4: two finds in a row, two ripples - TESTLOG 2026-12-27).
- Seen once (0.15.x): control flapping between machines ~3 times a second;
  not seen again.
- The social preview image must be uploaded by hand (repository Settings).
- Ideas: a Linux Wi-Fi power-save banner with a fix (like the Windows
  public-network one); a per-user handle so the tray works for source
  installs; a demo GIF for the README.
