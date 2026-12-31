# Lessons - what failed, and what works instead

Read the section for the task before starting. Add to it the moment something
fails or misleads. Each entry: **what was tried or seen** - why - **what works**.

## Building and releasing

- **`main` must be up to date before a merge, so a stack waits for each
  run.** With "Require branches to be up to date" on, fourteen stacked pull
  requests merged one at a time into `main` mean fourteen CI runs, one
  after the other, each after a rebase (2026-12-23). **Works:** collapse the
  stack from the top with Rebase and merge - each one into its base, which
  is not protected - then merge the bottom one into `main` once, after one
  green run. Never Squash while collapsing: it would fold two features into
  one commit. Delete the branches only at the very end.

- **`build-windows.ps1` could not install PyInstaller itself under Windows
  PowerShell 5.1.** Its check `python -c "import PyInstaller" 2>$null`
  ran with `$ErrorActionPreference = "Stop"`; when the module was missing,
  5.1 turned the traceback on stderr into a terminating error, even sent
  to `$null`, before the script reached its `pip install` (2026-11-18, a
  freshly reset laptop). It only ever worked with PyInstaller already
  there, as in the release build, which installs it first. **Works:** the
  script's `Test-Import` (1.2.0, #62): the import itself, under the
  function's own `"Continue"` - a preference set in a function is that
  function's alone. Not `importlib.util.find_spec`, planned first: for a
  dotted name it imports the parents, and raises as well when they are
  missing; and a module that is there but fails to import would pass it.
  `test_release_build.py` runs `Test-Import` in 5.1, under "Stop".
- **The local dev install has a tool:** `tools/dev-install-windows.ps1`
  (elevated), then `NishroLink.exe --tray` as the person. A copy of it
  written in a session's scratch folder is lost with the folder.
- **`build-deb.py` has no options: its one argument is where the package
  goes.** `python link/packaging/build-deb.py --help`, run to see its
  usage, built a whole package named `--help` in the repository's top
  folder (2026-12-25; moved to the Recycle Bin). **Works:** read `main()`
  at the bottom of the script; run it with no argument (`dist/`) or with
  the path of the `.deb` to write.
- **A setup compiled on the developer's laptop is blocked by Windows Defender**
  ("Trojan:Win32/Bearfoos.A!ml", a machine-learning false positive). Not the
  code: a dummy payload with the same name was blocked, the real program under
  another name was not - it is this product's identity, learned from runtime
  detections of local test setups. The CI-built setup and the published 1.0.1
  scan clean. **Do not** rebuild locally hoping for a pass, and **never** rename
  or disguise anything to get past it. **Works:** build the program folder and
  install it with `tools/dev-install-windows.ps1`; for real setups, a
  build-only run of the Release workflow, scanned with
  `MpCmdRun.exe -Scan -ScanType 3 -File <setup> -DisableRemediation` and
  installed before tagging; if a published one is ever flagged, report it to
  Microsoft (microsoft.com/wdsi/filesubmission).
- **One-file PyInstaller build** unpacks itself into %TEMP% at every start, and
  a copy it starts (the tray, from the window) reuses that folder - which the
  first copy deletes on exit (1,002 files down to 19: the tray could no longer
  open a window). **Works:** `--onedir`; `tray.spawn` also sets
  `PYINSTALLER_RESET_ENVIRONMENT=1`.
- **Inno Setup runs `[Run]` entries before `ssPostInstall`.** The tray started
  there was killed when `--install-service` stopped every other NishroLink.exe.
  **Works:** start it at the end of `CurStepChanged(ssPostInstall)` with
  `ExecAsOriginalUser`.
- **`sc stop` only asks.** The setup's `PrepareToInstall` ran `sc stop`,
  then `taskkill /F` at once: the service, still stopping, was killed,
  Windows counted a crash (System log, 7031: "terminated unexpectedly ...
  Restart the service") and started it again 2 s later, during the copy
  (2026-12-24: each of the day's three installs on the laptop. Twice the
  service's log showed it as a service that ran for 2 s; once the one
  started again never got going - events 7000 and 7009 - and the log
  showed nothing). **Works:** wait until `sc query` says
  STOPPED (bounded, as `wininstall._stop_everything` does); before
  killing one that will not stop, clear its recovery
  (`sc failure NishroLink reset= 0 actions= ""`) - `--install-service`
  sets it again after the copy. To see such a thing, read the System
  log's Service Control Manager events for the install's minute.
- **A development install leaves the person without the tray.** Installing
  the program folder by script stops every NishroLink.exe, the tray
  included, and the script runs elevated, so it must not start the tray
  itself (it would run as the administrator). After one install the laptop
  had no tray for an hour (2026-10-31). **Works:** after the install, start
  it from an ordinary shell: `NishroLink.exe --tray`.
- **A `.deb` upgrade killed the running trays** (postinst's pkill) and nothing
  restarted them. **Works:** postinst notes each tray's owner and session
  variables from `/proc/<pid>/environ`, restarts it with `runuser` + `setsid`
  after waiting for the old one to exit (one tray per person).
- **`sc sdset` with an `S:` (SACL) part** needs a privilege the installer may
  not have. **Works:** the DACL only (Windows' defaults, plus RP/WP for IU).
- **`powershell Start-Process -Wait` on a setup that starts the tray hangs**: it
  waits for the whole process tree. **Works:** start it, poll `HasExited`.
- **A UAC prompt no one answers closes by itself after about two minutes,**
  and the setup ends with nothing changed - the second time, with no log
  written either. Seen twice on the laptop (2026-12-24): both closed 2:01
  after they opened; the ones answered took 3 s. The service's log shows
  the prompt: "the Winlogon desktop is showing" when it opens, "the
  Default desktop is showing" when it closes. **Works:** start a setup only
  once the maintainer has said they are at the screen.
- **PyInstaller does find imports inside functions** (`from . import clip_win`
  was bundled). It was suspected once; it was not the cause.
- **PyInstaller's source archive carries the prebuilt bootloaders too.**
  `PYINSTALLER_COMPILE_BOOTLOADER` compiles over them, and a compile that
  writes something else leaves them in place unnoticed. **Works:** delete
  them before compiling, and compare the installed ones with them after
  (`pyinstaller-from-source.ps1`).
- **waf takes any C compiler it finds**: with no Microsoft compiler on the
  laptop, it set up a 32-bit build with an old MinGW gcc. GitHub's runners
  have MinGW too. **Works:** `--check-c-compiler=msvc` - it fails instead.
- **Windows' `tar` gave up on PyInstaller's source**: three entries are
  symbolic links (notes, tests), which an ordinary account cannot create.
  **Works:** Python's `tarfile`, which copies what a link points to.
- **Inno Setup pads the setup's version strings with spaces** ("Nishro Link",
  "1.1.0", then spaces, in Properties). The program's are exact. A check that
  compares them exactly - SignPath's? - may refuse the setup.
- **`download-artifact` with `merge-multiple` takes every artifact of the
  run**: once the unsigned copies handed to SignPath were artifacts too, the
  unsigned setup (same file name) could have replaced the signed one in the
  release. **Works:** download each finished set by name.

- **An elevated process starts in system32.** `Start-Process -Verb RunAs`
  with a relative script path runs nothing at all and exits 0xFFFD0000, with
  no log because the script never began. Pass an absolute path, and
  `-WorkingDirectory`.
- **A windowed build has no console**, so `--flag` output looks empty when
  run from one and works perfectly down a pipe. Judge such a thing by
  redirecting it to a file, never by eye in a terminal.
- **The service cannot see a desktop.** Anything that looks at windows has to
  be asked of the session - and on Windows it must be *started* there
  (`winsvc.launch_in_console`), where its output goes nowhere the service can
  read. Hand the answer back over loopback with a one-use token, as a moved
  window is handed over.
- **Never kill a helper that holds something of the person's.** The process
  that hides a window was killed as soon as its connection broke, so it never
  restored the window. Close its channel, let it finish, and only insist
  after that.
- **A menu item with no handler is drawn and does nothing.** Two tray entries
  shipped that way until they were clicked in a test. A new menu entry needs
  a test that calls `act()` with its action.

- **A connect timeout left on a socket is a read timeout too.**
  `socket.create_connection(addr, timeout=5)` keeps those five seconds for
  every later read. A long-lived channel that is quiet when nothing is
  happening dies on it - and from the far end that looks exactly like the
  other computer letting go, which sent the search in the wrong direction
  for an hour. Clear it (`settimeout(None)`) or set one that suits the
  channel, as files.py does. **And look before clearing one:** a moved
  window's own channel kept its 15 s, and that was the only thing that
  brought a window home from a computer gone to sleep - nothing else is
  closed then. It also cut the frame's 20 s to open down to 15 (found
  reading, 2026-12-25). Now a limit of its own, set by the session per
  phase (`winmove.QUIET_S`, `PlainChannel.patience`).
- **A test that runs code where the program never does can hide what it
  tests.** The window-link tests run the sessions straight on the window
  channel between two computers; a session setting its own read limit
  there reset the very timeout their quiet-spell test looks for - and it
  passed with that bug put back. **Works:** the limit only exists on the
  channel where the program sets it (`PlainChannel`), and a test that a
  channel between computers is left alone.
- **When two ends both report "the other end closed it", neither is the
  cause.** Say which direction stopped FIRST and why, rather than swallowing
  the error; that one log line found it.
- **A helper in the person's session cannot be heard.** Its output goes to
  the system log at best, and nowhere from a windowed build. Have it send
  its log back on the channel AND write a file: when the channel is what
  broke, the lines that matter most cannot be sent on it.
- **Reading one frame for an answer is a bug the moment anything else can
  arrive first.** A log line sent before the answer was read as the answer,
  and every move failed with a message about the window instead.
- **A picture tool breaks unseen when what it pictures changes.**
  `tools/docs/shot_tray.py` still looked for the tray's *Find the pointer*
  row two months after the row was taken out (2026-10-22); CI runs none of
  the picture tools, so it failed only when the release's pictures were
  made (2026-12-24). **Works:** after changing a menu or a page the manual
  shows, run its tool (tools/README.md) and look at the picture; the
  numbers on a picture are the manual's list under it.

## Testing

- **Something rightly not done, and not said, looks like a bug.** A sign
  left out because the pointer had already gone was dropped without a
  word; at the screen, in a real check, it was a sign that did not work,
  and an hour went on reading code that was right (2026-12-29). The
  AIO's journal with `-o short-precise` settled it: on Linux each look at
  the clipboard is a pair of runuser sessions in it, to the millisecond.
  **Works:** a log line whenever something asked for is left out, with
  why; and measure a step before taking it for slow - a look was 8 ms.
- **GNOME reads every copy the moment it is made.** mutter's clipboard
  manager (`owner_changed_cb`) transfers text/plain and image/* at each
  change of the clipboard's owner, to keep the copy should its program
  quit; KDE's Klipper does the same. So on Linux a clipboard owner that
  answers "only when asked" is asked at once: promising text there brings
  it at the copy. Read the desktop's own source before counting on lazy
  clipboard data (2026-12-29).
- **A test of the Linux paste helper with a real Tk ran on Windows too.**
  `test_tk_lists_only_the_kind_on_offer...` (2026-12-29) took the CLIPBOARD
  selection, which on Windows empties the real clipboard (further down) -
  in every run of the whole suite on the laptop. Found 2027-01-01, while
  adding to it. **Works:** a test that touches something real of the
  person's is skipped where the code it tests never runs; look in this file
  for the resource before writing one.
- **A real clipboard already holds something.** The first text test waited
  for CF_UNICODETEXT to be there - and the laptop's clipboard had text
  already, so it read that, before the promise was put (2026-12-29).
  **Works:** wait for a format only the thing under test offers (the
  promise's `ExcludeClipboardContentFromMonitorProcessing`).
- **Nishro Link installed and running reads the clipboard too.** Linked,
  it reads every copy the moment it is made - so on the laptop a promise
  was "pasted" by it before the test read anything, and what it read went
  to the AIO, as any copy there does. **Works:** a real-clipboard test of
  "nothing before a read" allows for it only while NishroLink.exe runs
  (`test_paste_win.another_reader`); CI checks it strictly.
- **A file's inode number is no proof it is the same file.** The
  stand-ins (`standins.py`) checked (st_dev, st_ino) before writing into
  one; a test removed it and made another under its name, and on CI's
  Linux the new file got the same number - the check passed, and the
  content went into the wrong file. Windows never showed it: there an
  open file cannot be removed (2026-12-29). **Works:** keep the file open
  from when it is made and write through that descriptor; a test that
  removes or renames an open file runs on Linux only.
- **A live test that joins two computers waits for both ends.** The
  three-computer game mode test waited for the hub to list the member,
  then switched on the member: under load the switch came while the
  member had the hub online but no link yet to tell it, and was lost -
  the hub's word then turned it off. 15 of 32 failed run eight at once,
  12 of 32 waiting for the member's `online` too; it failed once in a run
  of fifteen files (2026-12-29). **Works:** wait for the member's
  `connected()` as well: 64 of 64. To see a race, run the test eight at
  once (`&` and `wait`) rather than alone.
- **A fake whose presses land at once hides what a lag does.** The Caps
  Lock keeper's first tests pressed a fake that changed at once, or set it
  back by hand to look late, and one held "nor the other way on top of
  it" - the very fault: an ask that undid a press still on its way was not
  pressed, and every computer ended on (found on paper, 2026-12-25).
  **Works:** a fake whose presses land only when the test says
  (`test_caps_lock.Laggy`), and the group's model driven through the real
  keeper.
- **A catch-all fake records what is only asked.** `test_agent`'s
  FakeInjector writes down every method called through `__getattr__`, so
  the agent's new Caps Lock reading, four times a second, would have
  filled its record of what was played (2026-12-25). **Works:** give a
  fake its own method for a reading (`capslock_now`), so only what is
  done is recorded. Seen again (2026-12-29): the agent asking its
  injector whether a game holds the pointer (`holding`, `where`) was
  recorded as played, and a test waiting for three calls timed out.
  **Works** too: ask the injector's class (`type(injector)`), which only
  a real injector's answers.
- **An object made without its `__init__` fails in its threads.** A tray
  test built `Tray.__new__(Tray)` and set two fields; the tray's own
  threads then failed on a missing one (`born`) - in the background, so
  the test passed, and only `-W error::pytest.PytestUnhandledThreadExceptionWarning`
  showed it (2026-12-29). **Works:** the file's own `make()` and a fake
  API.
- **A stand-in Windows cannot catch a wrong name in a Windows structure.**
  The capture's message loop read `msg.hwnd`; `ctypes.wintypes.MSG` calls
  it `hWnd`. Every stand-in test passed; the first run against the real
  Windows ended the thread with an AttributeError (2026-12-29). **Works:**
  for new Windows calls, one test that runs them for real, holding nothing
  of the person's (no hook; a hidden window).
- **A test that paces its steps by sleeping measures the runner.** The
  frame's resize test sent a step every 50 ms from its own thread; on
  CI two came further apart than the frame's 250 ms wait, and it rightly
  sent a size in between (Windows, Python 3.8, 2026-12-25). **Works:**
  where a timer in the code decides, make the steps on the code's own
  thread with timers held back - Tk's
  `dooneevent(WINDOW_EVENTS | IDLE_EVENTS | DONT_WAIT)` until it returns
  0 - so no pause can come between them.
- **Count the events a test means to make.** With `update_idletasks()`
  after each step, Windows' Tk resized the frame's window but gave its
  canvas no `<Configure>` until the job was over, and then one: the test
  would have passed without the wait it is there for. **Works:** a
  binding of the test's own (`add="+"`) counting them, and an assertion
  on the count.
- **On Windows a port held at one address looks free from another.**
  Held on 127.0.0.1, even with `SO_EXCLUSIVEADDRUSE`, a port can still be
  bound on 0.0.0.0; held on 0.0.0.0 by a socket that asked for nothing,
  it can still be bound on 127.0.0.1. `free_port()` asked on 0.0.0.0
  only: once the tests' hubs listened on loopback, it gave out a port an
  earlier test's hub still held, and the next test's peer reached that
  hub (2026-12-25). **Works:** ask at both (`ports._free`, held by
  `test_ports.py`).
- **A stand-in for something the whole process shares catches every
  thread's calls.** `monkeypatch.setattr(subprocess, "Popen", ...)` stood
  in for a program another thread started, one an earlier test had left
  running, and the list-of-windows stand-in, handed it, raised in its
  thread (seen on the AIO, put down to `test_multi_live`). **Works:** the
  stand-in acts for the test's own thread and hands any other thread's
  call to the real one (`test_helper_tokens.popen`).
- **A channel's sender ends at `close()`, and only there.** The far end
  going ends the reading, not the sending thread. `test_paste.py`'s
  stand-in helper never closed its channel: 74 senders were left
  waiting after its 64 tests. **Works:** close every channel a test makes
  (`helpers_closed`). To find what leaves threads, list the live ones
  after each test by what they run: a short pytest plugin, loaded with
  `-p`.
- **A stand-in that connects in its constructor can be heard before the
  code that made it has kept it.** `test_paste.py`'s `launch()` listed
  its stand-in helper after `FakeHelper(...)` had returned, and the
  broker heard its hello inside: a test that waited for
  `broker.ready()` and then read its list found it empty, once on CI's
  Windows runner (2026-12-25). **Works:** list it first
  (`FakeHelper(..., listed=helpers.append)`). To see such a race every
  time, not now and then, hold the stand-in a moment after its hello -
  a short pytest plugin, loaded with `-p`.
- **`FakeFan.open` only queues the open: the stand-ins' reader takes it on
  a thread of its own.** A test that dropped the copy right after
  opening a file of its tree found the open let through, not refused -
  rightly, for a stand-in no longer watched - in one of CI's Linux jobs
  (2026-12-29); `time.sleep(0.2)` before acting hid the same race in
  another. **Works:** wait until the open is held (`held_open`) before
  doing what it should meet. To see it every time: a plugin, loaded with
  `-p`, that has `FakeFan.events` sleep 0.3 s after each open - both
  tests then failed without the wait.
- **The stand-in tests (`spair`) ran Windows' path too, on the laptop.**
  `paste.STREAMS` is true on Windows, so a paste there is also told each
  file as it comes (`_Target.growing`), and that checks for a Cancel at
  every piece. Taking out the check meant for Linux (`moving`) changed
  nothing on the laptop: the other one stopped the copy (2026-12-30). On
  CI's Linux the test would have caught it, on the laptop never.
  **Works:** `spair` sets `STREAMS` false, as on Linux, and a test that a
  change "fails without the fix" is run with the part taken out - on the
  laptop that is not proof for a Linux-only path unless the fixture is
  Linux's.
- **A test that ran the paste helper whole (`paste_tk.run`) started a Tk
  of its own: Python aborted on CI's Linux** ("Fatal Python error:
  Aborted", two jobs of #96, 2026-12-30), the collector running on a
  thread the test had left, with that Tk still about. On the laptop both
  tests passed. The suite has one interpreter (conftest) for this reason.
  **Works:** what is worth testing is taken out of `run()` - the reader
  (`read`) and the window's feed (`ToTheWindow`) - and tested with no Tk
  at all; a test never makes a `tk.Tk()` and never leaves a thread that
  holds Tk objects behind it.
- **A `Pair`'s two nodes share one port, so only one of them answers
  "who is ...?"** - the hub's on the laptop, the other's on CI's Linux, as
  their threads happen to start. A test that asked for the hub's own
  responder passed on Windows and timed out in two of CI's five Linux
  jobs (2026-12-25). **Works:** ask for whichever one is listening.
- **A stand-in socket needs what Linux asks of it:** `runtime.exclusive`
  reads `sock.type` there, and not on Windows. Passed on the laptop,
  `AttributeError` in all five Linux jobs. **Works:** give the stand-in
  the attributes the code asks for on every system (`type`), or run its
  test with `sys.platform` set to each.
- **The collector runs on whichever thread allocates.** Between window
  tests it is run on the main thread (`tk_garbage_collected_here`); during
  one, a dialog's worker thread set it off, and it freed Tk variables
  earlier tests had left: 7 s and "main thread is not in main loop", in
  `test_ui_pair` on CI's Ubuntu 20.04 (2026-12-25). **Works:** no
  automatic collection while a test that uses the interpreter runs
  (`tk_garbage_left_to_the_main_thread`); `gc.collect()` still works.
- **A stand-in that never answers makes the code wait its real timeout.**
  `test_each_window_gets_a_token_of_its_own` waited `ACCEPT_TIMEOUT`, 25 s,
  three times: 75 s, a fifth of the suite (2026-12-25). **Works:** with
  `FakeHelper(speak=False)`, or anything else that never comes, set the
  timeout short in the test, as its neighbours do. The next one shows in
  CI's log: every test run there ends with its ten slowest
  (`--durations=10`, held by `test_ci.py`). Its first report named three
  more, the same in all eight jobs: `paste.HELLO_S` (15 s) and
  `tray.WINDOW_WAIT_S` (12 s, twice) - 39 s a run (2026-12-25).
- **A made-up address in a test is dialled for real.** A stand-in
  search found the hub at 10.0.0.5:8770, and the join dialled it: a
  packet onto whatever network the test ran on, and 3 s waiting for no
  answer. **Works:** a socket on loopback that answers as the test needs
  (here one that hangs up at once), which also lets the test check what
  was dialled. Nothing listening is no quicker on Windows: it tries a
  refused port on loopback again, for about 2 s.
- **The tests switch discovery's network off** (`conftest.py`:
  `discovery.NETWORK = False`, and a hub's and a responder's
  `LISTEN_ON` set to loopback), so `discovery._targets` lists no
  broadcast address at all there. A test of those targets failed on the
  old code and the new alike, for that reason rather than the bug
  (2026-12-25). **Works:** a test that only lists targets, sending
  nothing, sets `NETWORK` back to True itself.
- **A constant checked against itself checks nothing.** A test that the
  ioctl asked was `discovery.SIOCGIFADDR` passed with the constant
  changed to 0x8916, which is SIOCSIFADDR - the request that *sets* an
  interface's address (2026-12-25). **Works:** pin the value from its
  header (`linux/sockios.h`) in the test.
- **`os.path.join` in code for Linux makes backslashes when its tests run
  on Windows.** A dconf path built with it was never among a test's fake
  files, so a change to that file went unseen (2026-12-24) - caught by the
  test, on the laptop. **Works:** join a Linux path with "/".
- **The journal's time is not when the service acted.** Lines are written
  from a queue, after the fact: a recording replayed with the pointer put
  in place at each "cursor=aio" line's time lost the first 10 ms of the
  move back and came out 164 px wrong (2026-12-24). The service puts the
  pointer there, then lets go of the mouse; the line comes after both.
  **Works:** place such an event by what the recording itself shows - here,
  just before the first mouse frame after the hand-over.

- **`Node` is a big class: a new attribute's name can already be taken.**
  `self.sessions` was the hub's resumable link sessions, set a few lines
  further down `__init__`, and the new one was silently overwritten
  (2026-12-24); a test asserting what the attribute holds caught it.
  **Works:** `grep -n "self\.<name>\b" link/node.py` before naming one.
- **A state shared by threads ends in one step with its last look.** The
  first draft of #42's find let go of the lock to leave its wait, then took
  it again in `finally` to end the showing: in between, a find asked for
  could act on the old state - press Ctrl into GNOME's setting already put
  back off - and the `finally` could clear a newer showing (2026-12-24,
  seen reading it, before it ran). **Works:** the last look, the clean-up
  and the state's end under one hold of the lock, by the one that began
  it; and a test that holds another thread at that moment.
- **A test's thread outlives its failing check.** On the old code, a check
  failed before `first.join()`, the first find kept GNOME's setting on in
  its thread, and the next tests' finds were dropped by it: one failure
  counted as several, a guard among them (2026-12-24). **Works:** start
  such a thread in a context manager that releases what it waits on and
  joins it in `finally` (`alongside` in `test_find.py`).

- **A test that fails now and then, in a way the code says cannot happen,
  is a report about the code.** `BinChannel` said "one thread sends, one
  receives"; a test sent a frame from its own thread while its session
  was sending too, and failed in 2 of about 140 CI jobs (2026-12-23):
  a frame numbered first, written second, refused as out of order.
  Looking for every thread that sends found the program doing the same -
  log lines and acknowledgements from other threads, on a channel where a
  big picture is written in pieces. **Works:** a rule written in a comment
  is enforced by nothing, so make the code hold it (a lock from a frame's
  number to its last byte); then force the race open for a test that
  fails every time (a pause just after the number is taken).
- **A test that fails without the fix for want of a detail has not yet
  shown that it guards the fix.** Two of #31's tests (2026-12-23) failed
  on the old code only because it wrote no line to the log; the one that
  matters, a copy made while the promise waited not put over, could have
  passed against a fix that put it over anyway. **Works:** take out the
  fix's one check (there, the clipboard's change count) and run the test
  again: it must still fail, and it did.
- **A fixture's teardown that calls a method the test may have replaced
  calls the replacement.** Four Quit tests replaced the window's `close()`
  to see that Quit calls it, and the `app` fixture's `a.close()` then ran
  theirs: monkeypatch undoes its changes only after the fixtures set up
  after it are gone. Four windows stayed open for the rest of the run,
  each refreshing every 0.7 s, and the next window's first `update()`
  took 12 s, then 48 - so tests far from the four failed, two runs hung,
  and a longer wait only moved the failure (2026-12-23). **Works:**
  teardown calls the class's own method (`ui_tk.App.close(a)`); and
  conftest checks that no window outlives its test, so a leak fails the
  test that made it. The tracebacks of a hung run showed only `update()`
  itself; a probe that timed each `update()` and counted the callbacks in
  it found the cause in one run.
- **A wait counted in rounds has no fixed length, and a sleep is no sign
  that another thread got anywhere.** The window tests' `_until` waited
  100 rounds of 20 ms, each round a Tk update: the same 100 rounds once
  lasted 3.4 s, so a test meant to outlast them passed against them. A
  removal test waited 100 rounds of 10 ms for a channel another thread
  closes; made 1.5 s late on purpose, it failed. And 50 ms stood for
  "PowerShell is running" in a brightness test: with the worker started
  0.3 s late, its three presses went as one (2026-12-23). **Works:** wait
  by the clock, as long as the other test files do (5-10 s) - a wait that
  holds ends at once, so only a real failure pays for it; and for "the
  other thread got there", an Event the fake sets, never a sleep.
- **Windows PowerShell started from CI's steps can answer nothing.**
  GitHub's Windows steps run in PowerShell 7; a test that ran `powershell
  -Command "(Get-Acl ...).AreAccessRulesProtected"` got an empty answer on
  every Windows job, while it passed on the laptop (2026-12-23) - most
  likely PowerShell 7's module path, handed down, kept Windows PowerShell
  from loading its own Get-Acl. **Works:** ask Windows itself through ctypes
  (`GetNamedSecurityInfoW`), so no shell is in the test; and keep a check's
  stderr, so an empty answer says why.
- **A name used in a function is local to all of it if it is assigned
  anywhere in it.** A result named `setup` in `nishro_link.py` broke
  `--setup` for two months (F823); on 2026-12-23 a new module function `token`, called inside
  `start.helper`, which already had `port, token = ...`, raised
  UnboundLocalError at once. **Works:** ruff before the tests (F823 names
  it), and a new function's name searched for in the functions that call it.
- **`communicate()` on a process whose input pipe was closed raises, before
  Python 3.14.** A helper's token goes on its standard input, which is then
  closed; a test that finished the helper with `communicate()` failed on CI
  with "ValueError: flush of closed file" on every Linux Python older than
  3.14 (2026-12-23) - and passed on 3.14, on CI and on the AIO, so the test
  machines could not have shown it. **Works:** after closing a `Popen`'s
  stdin yourself, set `proc.stdin = None`: it then behaves as a process
  started without a pipe, on every version. The AIO runs a newer Python
  than all but one of CI's; CI's older ones are where this kind shows.
- **An exception in a test's thread is reported against whichever test is
  running when pytest notices it.** The suite's only warning named
  `test_a_helper_line_is_logged_once_not_twice` for two months; the thread
  was the stand-in helper of the test before it, cut off part-way through
  its lines by design (2026-12-23). **Works:** a test waits for the threads
  it starts, so their faults are its own; to find any left, run with
  `-W error::pytest.PytestUnhandledThreadExceptionWarning`.
- **Caps Lock on fails tests that type into a real window**
  (`test_window_win`: "HIJ" for "HIj", "AB" for "Ab", 2026-12-01). It looks
  like a fault in the keys; the code was unchanged. **Works:** look first
  (`[Console]::CapsLock`), and run the same tests on the commit before.
- **A switch the manual describes may not be in the window.** *Move windows
  between computers* never was (found 2026-12-01): its tests used the
  control API, which had it. **Works:** a test of the window's own switch,
  and each switch the manual names looked for in the window.
- **A test that hopes to hit a narrow moment passes without the fix.** One
  that let go of the paste helper as a copy came, over and over, did not
  notice the fix taken out. **Works:** make the moment happen (call what
  the timer would call, at that point), and take the fix out to see it fail.
- **What a process needs is not what its imports measure.** The paste
  helper's imports took 11.4 MB from source; built and running, 14.4.
  **Works:** measure the built program before saying what it saves.
- **Walk every way a thing can end without finishing.** The drag's tests
  followed drags that went over and were let go of there; the one reported
  stuck went over, came home, went over again. Its picture waited for the
  drop pad's word that the drag was over - and a pad taken down first never
  gave it, so the picture outlived the button. List the ways out (let go
  here or there, come back, Esc, a handover, a lost link, a helper that
  never answers, a word that comes late) and give each its test; end a
  state with what really ends it (the button), never with another process's
  report of it.
- **A rule fixed for one kind of input is owed to its siblings.** "A
  button's release goes where its press went" was learned from the drag
  (2026-11-02) - and keys still went where the pointer was at each event,
  so Ctrl held across a crossing stayed pressed (reported 2026-11-21). When
  a release is routed by "now" instead of by its press, look at every kind
  of press: buttons, keys, and on each system's capture as well as the core.
- **A list made at one moment and read at another goes stale in between.**
  A copy listed its files at Ctrl+C and read them at the paste, and the
  tests always pasted files nobody touched in between. A 1 GB folder failed
  whole because one file in it was deleted before the paste; the other
  computer was told only "the connection dropped". When the work is listed
  in one place and done in another, test the world changing in the gap:
  gone, held open, shorter, longer, unreadable half-way.
- **A side that only sends never hears the other give up.** The sender of a
  copy read nothing until its last piece, so a receiver whose disk filled
  on piece ten made it read the other 3,000 for nothing, and the reason
  arrived last, if at all. Look for the other side's word between pieces;
  and the side that gives up reads on until the sender hangs up before it
  closes - closing on unread data sends a TCP reset, which may throw away
  the reason. (Loopback never showed the loss; it is the textbook lingering
  close.)
- **A test that needs the focus fails while the maintainer works in
  another program.** A menu closes itself once the program has lost the
  focus; run in the morning, with the laptop in use, one menu test failed
  one run in three - in the night, never. Windows may not give a new
  window the focus while someone types elsewhere. **Works:** the tests
  switch that closing off and test it on its own, driving `focus_get`.
- **Live window tests timed out on CI after the UI tests had run** - the
  window never came within 60 s, in a different test each time. Not the
  network: the UI tests leave hundreds of Tk variables and images in
  reference cycles, and whichever thread the garbage collector next runs in
  frees them. On any thread but the interpreter's, tkinter waits a second
  per object for a main loop that is not running ("main thread is not in
  main loop" in the warnings is the sign). One collection on another thread
  after two UI modules: 117 s. **Works:** collect at the end of every test
  module, on the main thread (conftest): 1.1 s, and no such warnings in a
  full run.
- **A socket round-trip of more than a buffer's worth deadlocks in one
  thread.** A 2 MB frame sent with `sendall` blocks once the send buffer
  (tens of KB) fills and nothing is draining the other end - the test just
  hangs. Send from a thread while the test reads, which is also how the real
  sessions work (one thread each way). (winmove's big-frame test.)
- **A test that reads what a background thread saw must join it first.** The
  impostor-hub test failed 9 times in 15: it checked before the fake hub's
  thread had noted the member hanging up. Run a new test 15-20 times before
  trusting it; join the thread, never sleep.
- **Hooks wired onto an object that others replace are lost with it.** The
  node gave its clipboard the way to carry files in its constructor; the
  service, and the live tests, then put another clipboard in its place, and
  files were silently neither offered nor fetched. Every unit test passed;
  the first end-to-end test failed. **Works:** wire in a property's setter
  (`Node.clip`), so whatever is assigned is wired.
- **A pacing test on one machine may never fill the queue**: loopback drains
  faster than the sender fills it, so removing the pacing passed. Make the
  receiver slower than the sender, then the break shows. And no tiny sleep at
  every step: before Python 3.11 a sleep on Windows lasts at least a timer
  tick (up to 15.6 ms) - 3,072 of them timed out on CI. Pause less often.
- **To tell which commit made a test flaky, alternate the runs.** Forty runs
  of one commit, then forty of the other, read 0 vs 3 failures - as if the
  later one brought the race; other work on the computer comes and goes.
  Alternating them in one loop showed it in both (1 vs 4): an older race
  that the change made likelier. Then force the window open (a sleep in the
  right place) for a test that fails every time.
- **A CI job stuck or failed at `apt-get` never ran a test.** Ubuntu's package
  servers once stopped answering plain HTTP (HTTPS still worked): the
  container jobs failed, the others hung - for up to GitHub's 6 hours.
  Check `curl -I http://archive.ubuntu.com/ubuntu/dists/focal/InRelease`,
  then cancel the run and `gh run rerun <id> --failed` (with the
  maintainer's OK). Seen again on Debian 11's install job (2026-12-24):
  `deb.debian.org` reset the connection in the middle of one package
  (`104: Connection reset by peer`), and apt stopped with exit 100 before
  the `.deb` was unpacked. The same tree had passed an hour before; the
  failed job, run again, passed.
- **Hundreds of Tk errors in one Windows job, and none elsewhere, is the
  runner's Python.** #102 (2027-01-01): 200 errors on Windows with Python
  3.12 only, each `Can't find a usable tk.tcl` -
  `ttk/sizegrip.tcl: no such file`. The runner image's own Python 3.12.10
  was missing a Tk file; the other 14 jobs passed. The failed job, run
  again (`gh run rerun <id> --failed`, with the maintainer's OK), passed.
- **The two old-system CI jobs have only what they install**: the systems'
  own Python and libraries (`test-old-distros` in ci.yml), and pytest from
  pip - not the `dev` extras. #35's theme tests imported Pillow, which
  Windows and the newest Ubuntu had, and failed on Ubuntu 20.04 and Debian
  11 (2026-12-23). **Works:** take what Tk can give from Tk (a picture's
  size); `pytest.importorskip` what a system may lack; and where a check
  matters on those systems, add the system's own package to that job
  (`python3-pil`).
- **Text saved encoded twice passes every check but a person's eye.** A dot
  in `ui_tk.py` was its UTF-8 bytes read as Windows-1252 and encoded again
  (c3 82 c2 b7): Python read it, ruff passed it, and the card's test looked
  for "cannot be controlled", which was there. It showed on device cards for
  three months (95c65f7, 2026-09-27, to 2026-12-23). How it got in is not
  known - the file's other dots were right, so one edit carried it.
  **Works:** `test_text_files` looks through every text file for it; and
  on Windows, an encoding given wherever text is read or written
  (PowerShell 5.1's `Get-Content` takes a file without a BOM for the ANSI
  code page).
- **`pytest -q` twice hides the summary line** (`-q` is already in the
  project's options), and **`... | tail` reports `tail`'s exit code**. Judge a
  run by pytest's own exit code, with the output saved to a file.
- **A test that only passes because of timing**: Windows' clock ticks every
  15.6 ms, so two `time.time()` values taken together can be equal. Sleep past
  a tick in tests that compare times.
- **Tests that read and write in one process miss the Windows service's
  process boundary.** Every Windows clipboard bug below passed the tests. Check
  on the real service before believing it.
- **A bug-fix test must fail without the fix.** Each new test here was checked
  by reverting the fix and running it.
- **Coverage shows what no test runs** (`pip install coverage`; `python -m
  coverage run --source=link -m pytest`, then compare with the lines a commit
  added). Of 1.1.0's new lines, 62% ran; the gaps were real behaviour - Quit
  and Open's start/stop, the tray's menu when things go wrong, the launcher.
  To check a new test, break the code it guards on purpose (one change at a
  time, restored from git after) and see that test fail.
- **A launcher test gone wrong reached the real service.** With a check
  broken on purpose, `attach()` went on to `service.find()`, which found the
  Nishro Link installed on the laptop and opened a real window onto it until
  the run was stopped. Tests through `attach()` block the real lookup, and
  `test_service.py` fails any test that would open a real window.
- **Before designing around what a device "does", measure it under control.**
  The volume dial's first trace was taken with a person told "3 clicks up"
  and showed bursts of 2-5 presses; they were read as one click's bounce,
  and two versions of grouping followed - each losing real clicks when the
  dial was rolled. One click at a time, slowly, with the presses timed,
  would have shown one press per click from the start. Ask for single,
  paced actions; let a script prompt and label them.
- **A script's windows stop coming to the front after its first one.**
  Windows' foreground lock: in one process, the first Notepad a probe opened
  came to the front and later ones did not, so every case after the first
  measured a browser that was never covered - and a fix looked like it
  worked. One case a process, and have the probe say what is in front and
  which window is above which (`GetForegroundWindow`, `GW_HWNDPREV`) instead
  of assuming it.
- **A cover in a test must be an ordinary window.** Chromium does not count
  a tool window (Tk's borderless `overrideredirect` is one) or a popup as
  covering anything, so the first check's always-on-top Tk cover read
  "Edge keeps drawing when covered" - wrong for any real window.
- **A fake that answers at once can hide a state.** "Make it private" turns
  its button off while Windows' prompt is open; a fake prompt that returned
  instantly had turned it back on before the test looked. Make the fake wait
  (an Event) like the real thing.
- **Keys Nishro Link plays for the other computer are injected too.** The
  keyboard tests took every injected key as their own: with the maintainer
  typing on the AIO, the pointer on the laptop, seven failed on keys they
  never sent, and their hook swallowed his typing while they ran
  (2026-11-01). **Works:** the test's injector puts a mark of its own in
  Windows' extra information (`WindowsInjector.MARK`, nought for the
  program); the tests count and swallow only that.
- **The tests that play real input fail all at once while a program running
  as administrator is in front.** In the laptop's whole run of 2026-12-24,
  35 of `test_inject_win.py` failed: nothing they played was seen, and the
  pointer stayed where it was. They ran while the setup's wizard - started
  through UAC, so running as administrator - was open; the same tests had
  passed in the afternoon's run, pass in CI, and all passed again when
  run on their own after the wizard had closed. That is what Windows does:
  input a program plays into a window at a higher integrity level is
  dropped, and nothing says so (UIPI). **Works:** run the suite with no
  elevated window open - not alongside a setup, an elevated terminal or
  Task Manager; when that one file fails all at once, run it again on its
  own before looking at the code.
- **A test must never start a real drag on the desktop.** `DoDragDrop`
  waits for the mouse buttons to change and holds the mouse while it
  waits: a test of the drop pad that started one hung, with the person's
  pointer caught, until it was killed (2026-10-31). **Works:** call the drop
  target's methods (`DragEnter`, `Drop`) straight through its COM table,
  with a data object the test made.
- **On Windows, Tk taking the CLIPBOARD selection empties the real
  clipboard** (`selection own -selection CLIPBOARD` claims it from Windows).
  A quick run of the Linux paste helper's loop on the laptop risked that,
  without first saving the person's clipboard (2026-11-01; the person's
  text was there afterwards, but nothing had made sure of it). **Works:**
  run `paste_tk.run` only on Linux, or with the clipboard saved and put
  back as any borrowing test does.
- **A test that borrows the clipboard on a computer running Nishro Link
  changes the other computer's clipboard too:** the service sends every
  change, so the test's text went to the AIO, and the restore sent the old
  text after it (the log: two "clipboard: sending text" lines in the same
  second, 2026-10-31). The person's clipboard over there is replaced.
  Expect it, or use a fake clipboard.
- **A root test run with Python from a folder the person owns leaves
  root-owned `__pycache__` there**, so removing the folder afterwards
  failed and needed pkexec a second time (2026-11-01). **Works:**
  `python3 -B` for anything run as root from a scratch folder.

## Windows at run time

- **A widget laid over a ttk control takes the control's hover away.** The
  grey example text in a box is a label of its own, over the box. Moving
  onto it, Tk sends the box a Leave "for a child of it"; Tk's bindings drop
  that one, so nothing in Python heard it - but ttk's own code does not, and
  drew the box as if no one pointed at it. The old code lit the label on
  its Enter, which made it worse: a lit label in an unlit box, and the box
  blinked as the pointer crossed the text (reported, 2026-12-23). **Works:**
  the label's Enter sets the control's `hover` state itself, before
  anything is drawn; to see it in a test, `event_generate` with
  `detail="NotifyInferior"`, the crossing Windows' Tk sends.
- **A dialog that looks again every fraction of a second must change in
  place.** *Add a device* rebuilt its list of steps on every 150 ms look,
  and on Windows every Tk widget is a window of its own: the list blinked
  for the whole attempt (reported, 2026-12-23). The Details window had
  been fixed for the same thing, and the lesson written down, in 1.0 - so
  look for the pattern, not just the one window: `destroy()` in anything a
  timer calls. **Works:** make the rows once; change text and colour only
  where they differ (`ui_kit.put`).
- **Setting a widget to what it already shows is not free.** Tk redraws a
  label at every `configure`, a ttk widget at every `state([...])` given,
  and a canvas item at every `itemconfigure` - the same value or not; a
  variable's `set` runs its traces either way. Measured on the laptop
  (2026-12-23): 0.45-1.1 ms each with the redraw, against under 0.01 ms to
  read the value. The main window set some 34 of them on every 0.7 s look,
  and left open with nothing happening it used 9-24% of a core; nothing on
  screen showed it. **Works:** compare, then set (`ui_kit.put`; `Pill`,
  `Dot`, `Metric` and `Button.set_enabled` do it themselves).
  `test_a_refresh_with_nothing_new_changes_no_widget` records every change
  a second look asks of Tk, and wants none.
- **A ttk theme's picture costs what its pieces cost, at every redraw.** An
  image element with `-border` repeats its picture's edges and middle to
  fill the control, one `Tk_RedrawImage` per piece, and Tk 8.6 alpha-blends
  each one. Sun Valley's pictures are 20 px (the flat button's `empty`, 10
  px with a 2 px middle): a 200 x 32 button took 72 pieces and a flat one
  about 1,400 - 5-240 ms a redraw on the laptop, where Windows' own theme
  takes 0.5-1.6 ms (2026-12-23). Python's profiler showed only `update()`;
  timing each widget's redraw (`RedrawWindow` on its window, then
  `update()`) found it. My first guess - the window's `<Configure>` handler,
  run for every widget - measured cheap: 431 calls, 0.06 s. **Works:** tile
  once at load (`sv_tiled`, `link/theme/sv.tcl`), and give the element
  `-width`/`-height` of the original picture - ttk sizes an element by its
  picture, and would make every button as big as the tiled one.
- **A widget sized to its words moves its neighbours, and on Windows that
  is most of what a change costs.** The Home page's Status card was as
  wide as its widest value, so a device coming online moved the Control
  card beside it, and Tk laid out and painted every widget in both, each
  a window of its own: 40 ms for one value changed, 0.2 ms with the card
  at one width (the laptop, 2026-12-25). Counting the calls a look made
  pointed elsewhere - the arrangement's two canvases, drawn afresh, 2 ms -
  and so did the root's `<Configure>` handler, run for every widget (13
  calls a change, 0.7 ms in all); the profiler put 0.65 of 0.67 s inside
  Tk. What found it: Tk's `update()` timed after each change made on its
  own. **Works:** a card beside another gets one width whatever it says
  (`STATUS_CHARS`); `test_the_status_card_is_one_width_whatever_it_says`.
- **A Tk label's width in characters is not its font's "0".** On Windows
  Tk counted a character of Segoe UI Semibold 10 as 8 pixels, where
  `font measure` gives its "0" 7 (the regular face: 7 both ways), so a
  column sized in characters came out 26 px wider than meant (2026-12-25).
  **Works:** size a column in pixels (`grid columnconfigure ... -minsize`):
  the wrap length, and the label's padding, border and highlight on both
  sides.
- **A layout rule in pixels is not a rule for fonts.** The Home page set
  Control and Status side by side from a fixed window width, chosen on
  Windows. With Linux's DejaVu Sans, a quarter wider than Segoe UI, the
  Status card - one width since #64 - got 329 of the 446 px it needed and
  was cut off at its edge, on all five Linux CI jobs (2026-12-25); the
  laptop's tests could not show it. **Works:** widths from the window
  alone, and words that fit them (Status's values wrap, Control's lines
  are cut short with "…"); side by side only while each card has the
  least it needs; the card that must not be cut packed first
  (`_fit_overview`). The width tests run on CI's fonts as well.
- **A frame knows the size it asks for only once it is laid out.** Before
  Tk's next idle pass a frame's `winfo_reqwidth()` is 1, or the size of
  what it held before; a label's, a canvas's and a ttk button's is right
  as soon as it is configured (measured, 2026-12-25). Tk delivers
  `<Configure>` while it is laying a window out, so a handler that reads a
  frame's size can read an old one. **Works:** work out a card's fixed
  parts once, from its labels' and buttons' own sizes (`_stat_fixed`,
  `_control_min`).
- **A scroll bar that comes when needed takes its width from the page.**
  The Home page's cards took their widths from their row, and the row
  loses the bar's width when the page grows past the window - with what
  Status says, too. On CI's Linux, values long enough to bring the bar
  narrowed the Status card, held to half the row, from 388 to 382 px, and
  the test that it is one width failed (2026-12-25). The laptop's page
  had its bar at the default size whatever it said, and the half-row test
  had been given a tall window and 20 px of slack because a bar coming
  changed its result: the bug, taken for the test's setup. **Works:** lay
  out for the page's width with the bar, shown or not
  (`Scroll.steady_width`), on the page's own `<Configure>`. When a test
  passes only with slack or a special window, find out what they hide.
- **A connection closed with something unread loses the last thing sent.**
  Windows resets it, and the other end throws away what it had not read
  yet. It took a refusal's reason (2026-12-01), as it once took the end of
  a file copy. **Works:** say the last thing, then read until the other end
  has gone, for a limited time (`winmove.refuse`, `files.py`'s `_drain`).
- **Never make a ctypes type inside a function that runs again and again.**
  `ctypes.POINTER()` keeps every type it is given for ever (measured on
  Python 3.11; `WINFUNCTYPE()` is treated the same), so one made per call
  is never freed, full collection or not. The look for Avro, every 3 s,
  left about 7 KB each time: 1 GB in five days (reported 2026-11-29). Make
  the type at the top of the module; `test_ctypes_types.py` scans for this.
  The pattern alone proves nothing - `jpeg.py` looked the same and did not
  leak. Measure it: private bytes after many calls and a `gc.collect()`,
  then many more, to tell a leak from a first-use cost.
- **Shut down is not a restart.** With Fast Startup on, Windows saves
  session 0 - every service - and brings it back at the next power-on. A
  service's "fresh start" may be days old: read its start time, and the
  boot type (event 27, Kernel-Boot: 0x1 is Fast Startup).
  `QueryUnbiasedInterruptTime` gives the time awake, to compare a leak's
  rate with.
- **"Look again" must survive every hop.** The clipboard read has three
  answers - something, nothing, and "busy, look again" (None) - and the
  poll handles all three. Between the service and its desk agent the busy
  answer arrived as None, which the relay also uses for "no answer", and
  turned into "" - nothing: the copy was marked as seen and never went over
  (reported 2026-11-21, "copy a text sometimes doesn't work"). When a
  result crosses a process, give each of its answers a value of its own.
- **An install resets Nishro Link's firewall rules by name** - and takes
  Windows' own with them. `--install-service` removes every inbound rule
  named "Nishro Link" (and the two older names) and adds one for Private
  and Domain networks only. Windows' "Allow access" dialog names its rule
  after the program too, so a rule the person made for a Public network
  went with the rest: after a reset left the home Wi-Fi Public, the other
  computer connected to 1.0.1 and not to the build installed over it
  (2026-11-18). By design - no rule for public networks - and the window
  says so (the Public-network notice and its button). **Works:** make the
  home network Private.
- **OLE's clipboard puts its own error in place of yours.** The paste
  helper answered a file that will not come with "file not found"
  (0x80070002), meaning Explorer to say so; a paste through
  `OleGetClipboard` - as Explorer's is - received "invalid FORMATETC"
  (0x80040064) for that and for every other failure. Do not shape a
  failure for Explorer through the clipboard; make it fail at once.
- **Windows ignores Win+L played by a program** (SendInput), on purpose:
  no program may lock the screen by typing - Ctrl+Alt+Del likewise. Win+L
  from the AIO's keyboard did nothing on the laptop (2026-10-31). **Works:**
  one table of what Windows reserves (`keymap.WINDOWS_RESERVED`), each done
  the way Windows offers - `LockWorkStation` - with a masking key played
  first, or letting go of Win alone opens Start.
- **What Windows calls back into must outlive Windows' hold on it.** A
  window class keeps its procedure: the drop pad's class was registered
  with the first pad's, and once that pad was freed the next pad's window,
  pumped by a later test's Tk, jumped into freed memory - an access
  violation in `test_ui_arrange`, far from the cause (2026-10-31). A data
  object on the clipboard likewise is still called by a paste after
  something else is copied. **Works:** one window procedure a process, in a
  module global; a `close()` that revokes the drop target and destroys the
  window; COM objects kept in a table until their count of holders falls to
  nought, and freed a tick later, never inside Windows' own call. When a
  test crashes, look first at what earlier tests left alive.
- **A file list copied in Explorer is hidden from SYSTEM,** even in the
  person's own session: `IsClipboardFormatAvailable(CF_HDROP)` is false
  there while text and images read fine, and SYSTEM may still *write* a
  file list (2026-10-24). **Works:** ask a helper run as the person
  (`winsvc.run_as_person`), and read the files themselves as the person
  (`userdirs.reading_as_person`), never as SYSTEM.
- **The service is SYSTEM in session 0; the desk agent (`agent.py`) is SYSTEM
  in the person's session** and does everything that touches the desktop. A
  console program it starts (PowerShell) flashes a window unless given
  `CREATE_NO_WINDOW` - which is what a Ctrl+C did, every time, until the
  clipboard became native (`clip_win.py`).
- **Reading the clipboard from the agent**: Windows lists the registered "PNG"
  format but calls it unavailable there; and a `CF_BITMAP` handle another
  process made cannot be converted by GDI+ in any other process (status 7) -
  every screenshot. **Works:** read `CF_DIB` (memory, like text) and convert
  it; write PNG + `CF_DIB`. Found only by having the agent log what it saw.
- **Not the cause, already checked:** the agent's clipboard change counter -
  it moves in step with everyone else's (`GetClipboardSequenceNumber`). Don't
  chase it again.
- **Several threads using the clipboard at once crashed the process** (heap
  corruption): opening it keeps other programs out, not other threads. One
  lock around every operation.
- **The agent's channel takes lines of 128 KB at most.** Images cross between
  the service and the agent as a file in the service's private folder,
  deleted once read.
- **`time.monotonic()` ticks every 15.6 ms on Windows**: the round trip read 0
  or 16 ms. Use `time.perf_counter()` for short intervals.
- **"Not connected" for hours with nothing on screen**: the laptop's Wi-Fi had
  moved to the 2.4 GHz network, which Windows had never seen and made Public;
  the firewall rule is Private/Domain only. The firewall check ran once and
  looked only for block rules. Now the network profile is checked every minute
  while a device is missing.
- **Turning sharing off left a member connected**: the accept loop checked the
  switch only between accepts. The handshake checks it too now.
- **Opening Nishro Link with the service stopped ran a second engine** with
  the person's old settings. Opening now starts the service.
- **Brightness keys**: Windows has no brightness key a program can send; WMI
  sets the built-in panel only (external monitors don't take it).
- **A posted key changes no program's keyboard state.** Shortcuts read it
  (GetKeyState) and so does TranslateMessage, which makes the capitals. A
  state set through AttachThreadInput is gone the moment the threads part,
  and WaitForInputIdle does not wait for posted messages - so the state is
  held for as long as the key is held, and let go a moment after.
- **Aim a click as Windows does**: it passes a child that is click-through
  (WS_EX_TRANSPARENT). Chromium lays one over its tab strip; a click aimed
  at it is lost.
- **A hidden window is still a visible window to Windows** - at the top of
  the stack, too. Anything that walks the windows ("the one in front")
  must skip the ones Nishro Link has hidden.


- **Chromium stops drawing a window it works out is covered** - Chrome, Edge,
  Electron programs - hidden or not (native window occlusion). A moved
  window is kept topmost for that reason.
- **SetWindowPos saying yes is not SetWindowPos having done it.** A Chromium
  window covered since it was last in front stays out of the topmost band
  with the call returning success. Read the state back
  (`GetWindowLongW(GWL_EXSTYLE) & WS_EX_TOPMOST`).

## Linux at run time

- **On Debian and Ubuntu the computer's name is 127.0.1.1** (`/etc/hosts`),
  so `getaddrinfo(gethostname())` gives no network address there - on
  Windows it gives every adapter's. The window's Details and `--setup`
  asked only that, and showed none on the AIO, while the search for
  devices had asked the route all along. **Works:** ask the route first -
  `connect()` a UDP socket to an address never routed (192.0.2.1) and read
  `getsockname()`, which sends nothing - and keep one function for it
  (`discovery.local_ipv4s`), used everywhere. With no default route (two
  computers on one cable) the route gives none either, and a broadcast to
  255.255.255.255 has nowhere to go; then each interface's own address
  is what there is: `SIOCGIFADDR` for each name `socket.if_nameindex()`
  lists, the standard library only. **But not every interface:** the AIO,
  with libvirt and Docker, listed `virbr0` (192.168.122.1) and `docker0`
  (172.17.0.1) after its address - bridges no other computer can reach -
  and the search asked on them too (2026-12-25). **Works:** a network
  card has a device behind it, `/sys/class/net/<name>/device`; a bridge,
  a VPN's tunnel and the loopback have none. Keep the route's address
  whatever it is on, after the cards' when it is on no card (a VPN). And
  a VLAN, a bond or a macvlan has no device of its own either (the AIO's
  note on that fix): follow `lower_<name>`, which sysfs links for what
  each is made from - a bridge too, whose members for containers (veth)
  and virtual machines (tap) are made from nothing.
- **A new virtual device's first move to 0,0 moves nothing.** Its axes start
  at 0, and the kernel drops an absolute value that an axis already has.
  The live check of the new axes saw no motion at its first spot, 0,0,
  while 0 landed right on each axis later in the list (the AIO,
  2026-12-24). The same drop left the pointer where the computer's own
  mouse had put it when it came back onto the computer at the pixel it was
  last put on. **Works:** `LinuxInjector.move_abs` keeps what it last
  sent, and sends a move to the same values as a change - one value off
  first, a fraction of a pixel - so every move counts, 0,0 on a new device
  too. A fake of the kernel in a test must drop unchanged values as well,
  or it hides this (`test_linux_moves_count.py`).
- **Making every repeat count made every repeat cost.** After that fix, a
  move to the values last sent became two frames, and while the driving
  mouse pushes against an edge with nothing beyond, the driving computer
  sends the same position at every report - two frames each on the AIO
  (its check of the fix, 2026-12-24). No test had counted the frames.
  **Works:** look for what sends repeats; in the node, a repeat of the
  stream is left out while the computer's own mice have not moved the
  pointer, and put each second all the same (`test_driven_repeats.py`
  counts the frames).
- **A code a device declares is read by everything that reads the device.**
  To keep the kernel's joystick driver off the virtual pointer, `BTN_TOUCH`
  was enough, and udev, libinput, SDL and the kernel's mouse driver read
  the device as before. But X.Org's old evdev driver reads `BTN_TOUCH` with
  mouse buttons as a touchpad, and moves a touchpad's pointer by distances:
  found in its source before the change went anywhere (2026-12-25).
  **Works:** list everything that reads what a device declares - the
  kernel's handlers, udev, libinput, X.Org's drivers, SDL - and read each
  one's code for the codes added (`test_inject.py` models three).
- **`close()` on a socket does not wake a thread blocked in `recv()` on
  Linux** (on Windows it does). A link closed because the far side went
  silent stayed blocked; `shutdown(SHUT_RDWR)` first wakes it. The link tests
  only passed before because the far side answered the close.
- **A connection can look alive for hours with nobody behind it.** A sleeping
  Windows laptop kept acknowledging packets while Nishro Link was frozen;
  Linux then needed ~16 minutes of unanswered retries to give up. Only the
  application can tell: no message for LINK_DEAD_S means dead.
- **`python3 -m link...` imports from the current directory**: the app menu
  starts programs in $HOME, where a stale `~/link` ran instead. Launch by path.
- **A terminal in VS Code installed as a snap** leaks the snap's library and
  module paths; GTK crashed (`symbol lookup error`). The launcher clears them.
- **A keyboard's media keys are a separate input device** ("... Consumer
  Control"), never read before. Read it now - but never a device that also has
  KEY_POWER/SLEEP/WAKEUP, and not the display's "Video Bus".
- **A keyboard that appears after start** (wireless waking, plugged in later)
  was never read. The capture rescans every 2 s.
- **polkit JS rules** (`/usr/share/polkit-1/rules.d`) need polkit 0.106 or
  later (Ubuntu 24.04, Debian 12 and later); older ones ask for the password.
- **Ubuntu turns Wi-Fi power saving on by default**
  (`/etc/NetworkManager/conf.d/default-wifi-powersave-on.conf`): latency spikes
  on the AIO's leg. Keep-awake on both ends helps; turning it off, or 5 GHz,
  fixes it.
- **Measured, to tell network from code**: laptop -> router 2-3 ms steady;
  laptop -> AIO 5-143 ms at 1 s intervals; AIO -> router 2-3 ms at 0.2 s.
  Ping the router from each side before touching code.
- **The desktop does not move the pointer by the mouse's counts**, and
  Wayland tells no program where it is. libinput accelerates the counts -
  GNOME's default, "adaptive": up to twice them on a quick move, down to a
  third on a crawl - a whole frame at a time (every count up to the
  SYN_REPORT, at that event's time), with one filter per mouse. A position
  added up from the counts drifted far from the pointer: the sign after a
  copy showed away from it (2026-12-24). **Works:** the same arithmetic on
  the same frames (`pointer_accel.py`), fed only with the frames the desktop
  saw (none while the mouse is grabbed), with GNOME's speed and profile and
  udev's MOUSE_DPI.
- **libinput keeps a mouse's last speed across a pause.** The first frame
  after a second's pause is measured over the second, then averaged by
  Simpson's rule with the frame before it: after a quick move, 1.733 of its
  counts, not the 0.35 a first move ever gets. A test's hand-worked number
  had it wrong, not the port (2026-12-24). **Works:** when a port and a
  hand-worked number disagree, work the number again from the source first.
- **GNOME starts a new desktop's pointer near the bottom right, not in the
  middle** - remembered wrong, and the first design would have moved the
  pointer at every login (2026-12-24). Mutter's source: nine tenths across
  and down the main monitor, from 3.36 to 50.1, on X11 and Wayland; and in
  50.1 it places the pointer, then makes the desktop's Wayland socket, then
  draws the desktop - while logind lists the session before any of
  it. **Works:** read the other program's source at the version installed
  (`gh api -H "Accept: application/vnd.github.raw"
  "repos/GNOME/mutter/contents/<path>?ref=50.1"`, into a folder of its own),
  and wait for the sign it gives (the socket), not for logind.
- **A fallback must say it is one.** At boot there is no session to ask for
  the monitors, and the kernel's first monitor came back as a desktop like
  any other: the capture and the virtual pointer were made on it and kept
  it, and on two monitors the pointer was worked out on one monitor's size
  after every boot (found 2026-12-24, reading the code for #41). **Works:**
  the guess marked as one (`Desktop.guessed`, with how many monitors the
  kernel lists), and code that waits for the real answer where the guess is
  known to be short - and never lets a guess replace what was seen.
- **A fact only this machine knows is kept here at once, then told.** A peer
  kept its own new size only when the hub sent the arrangement back: with
  the hub away the change was lost, and the next handshake told the hub the
  old size (2026-12-24). **Works:** a peer resizes its own box itself and
  tells the hub; the hub's arrangement, when it comes, still decides where
  everything sits.

- **A grabbed device's events stay the grabber's, read before or after.**
  Events a device sends while one program holds it (EVIOCGRAB) go to that
  program alone, and the ones it has not read yet are still only its own
  after it lets go. The Linux capture let the mouse go in the middle of
  the frame that brought the pointer home, and counted the rest as moved
  by the desktop: every sign 103 px off after a quick return
  (2026-12-26). A replay that put the pointer "before the first frame
  after it" could not show it. **Works:** time each grab and let-go on
  the events' own clock, and give each frame to whoever had the device
  when it was made; measure on the real desktop with something that
  knows where the pointer really is (an X window under Xwayland).
  **And time a let-go at the start of its call:** the kernel gives the
  device back first, then waits out two RCU grace periods before the call
  returns. Timed after the call, the frames made in the wait were taken
  for ours, and the count stood 24 to 136 px off the pointer after each
  return (2026-12-26, evening). A grab does not wait.

- **One let-go after another adds up, and python-evdev keeps the GIL.**
  Each EVIOCGRAB release waits out two RCU grace periods. At a return the
  AIO's five devices were let go in turn, the mouse last: the pointer stood
  still for 52-55 ms, and a key pressed then was lost (2026-12-26).
  python-evdev's `ungrab()` makes the call without letting go of Python's
  lock (evdev 1.9.3, input.c), so threads alone would still have gone one
  at a time. **Works:** one thread per device, with the call made through
  `fcntl.ioctl(fd, EVIOCGRAB, 0)`, which lets go of the lock; wait only
  for the longest, and give up after a bound.

- **A GTK window grows to what it holds but never shrinks back.** The sign
  by the pointer kept the size of its longest text: after *Pasted from* a
  long name, every *Copied* was a dark bar three times the word, and away
  from the arrow's tail, while its place was worked out for the word's own
  width (2026-12-26). **Works:** a window whose content changes is resized
  to the size it is placed by, each time it is shown.

- **"Kept up" has to mean started again, not started once.** The paste
  helper, which draws the sign on Linux, was "kept up while signs are
  on": started when that was set, and never again. A logout ended it with
  the session, and no sign came until Nishro Link was restarted (the
  maintainer's hand check, 2026-12-27); a boot, before anyone has logged
  in, never started it at all. **Works:** whatever is kept up is started
  again when it goes, and when what it needs appears (a desktop
  starting); tries that keep failing come less often and are said once.
- **"It started" is not "it works".** The same helper's tries were set
  back to the shortest wait by its hello. On the AIO (2026-12-27) one
  started as a session ended said hello, then found no display to open;
  one that can never open its window would have been started every few
  seconds, a traceback in the journal each time. **Works:** set the
  waits back only for one that stayed up a while (`UP_S`); one gone
  sooner counts as a failure.
- **A Python error a helper does not catch is a crash to Ubuntu, and its
  box can start the helper again.** Apport's hook writes a report for an
  uncaught exception in a packaged program; update-notifier shows a box
  saying it "has closed unexpectedly" - not always at once. A report
  written as a session ended (a helper finding no display at a logout,
  11:23) waited until another program's crash, eight hours later, brought
  up the boxes. The box's **Relaunch this application**, ticked by
  default, runs the report's command line again (`sh -c`), outside the
  service: the helper dialled the port it was first given, long dead, and
  crashed again - a second box (the AIO, 2026-12-27). A restart of the
  service cannot do this: its helpers are in its own cgroup and go with
  it. **Works:** every failure a helper can expect ends it with one line
  on standard error, which the service logs - no display
  (`paste_tk.run`), no service (`paste.helper_main`,
  `window_host._dial`). Its token comes on standard input, so a relaunch
  gets none and could do nothing even if the port answered.

## The tools used to do the work

- **`git archive` on the laptop writes CRLF**, and with `core.autocrlf`
  off too. `* text=auto` makes every file text, and git writes text with
  the native line end, CRLF on Windows, unless told otherwise. A source
  copy sent to the AIO had CRLF in every `.py`, so the `.deb`'s Python,
  LF, matched it in no file byte for byte, and in all 66 once the line
  ends were made LF (2026-12-24). Python and the tests do not mind; a
  byte-for-byte check does. **Works:** `git -c core.autocrlf=input archive`:
  every text file LF, as stored (only the pictures, and `.gitattributes`
  with the one CR stored in it, then hold a CR). For every copy: the next
  one went with CRLF again (2026-12-25). And the copy says which commit it
  is, though no file in it does: `git archive` of a commit writes its ID
  into the tar's first header (`comment=<id>`, read back with
  `git get-tar-commit-id`) - tell whoever checks it where to look.
- **GitHub cuts a commit's headline after 72 characters.** A merge script
  compared `gh pr view --json commits` (`messageHeadline`) with the
  subjects it expected. #44's subject has 75 characters and came back
  ending "...and a new m…", so the check stopped before any merge
  (2026-12-24). **Works:** take the subjects from git
  (`git log --reverse --format=%s <base>..<head>`), and only the count from
  GitHub.
- **`grep -c $'\r'` in Git Bash counts every line, CR or not**: a commit
  stored with LF only looked like CRLF throughout (2026-12-24). **Works:**
  count the bytes of the stored blob -
  `git cat-file blob <rev>:<path>` read in Python, `.count(b"\r")`.
- **A probe sent to the AIO is a program too: run it here first, on fake
  input.** One wired its sink to itself (`sink.cap, cap.sink = sink, sink`)
  and died at the first frame, which cost a run of the maintainer's hand
  (2026-12-24); the AIO's assistant found it by feeding five fake frames
  through it. **Works:** before sending, feed the probe a few fake events
  through the same code path, and check that it prints numbers.
- **In one Bash line, `&` takes the whole `&&` list before it.**
  `SP=... && cd "$SP" && (watch ...) & disown; cat "$SP/out"` set `SP` only
  in the background part: the `cat` read `/out` (2026-12-24). **Works:** set
  variables in their own statement first, or give the paths in full.

- **A shallow clone is the newest code, not the version installed.**
  `git clone --depth 1` of libinput gave its main, 1.33.1; the AIO runs
  1.31.1 (2026-12-24). **Works:** `git fetch --depth 1 origin tag 1.31.1`,
  then `git diff 1.31.1 HEAD -- <the files>` before porting from it - the
  filters were the same, `evdev.c` and `evdev-fallback.c` were not.
- **gitlab.freedesktop.org refuses scripted page reads** (an Anubis
  check, 2026-12-24). **Works:** clone the repository instead.
- **GitHub's raw files answer a run of fetches with 429** (too many
  requests), partway through reading the kernel's input sources
  (2026-12-25). **Works:** the same files from git.kernel.org.
- **A file's line ends can differ line by line.** `test_inject.py` has 617
  lines, 470 of them CRLF; a scripted edit that matched CRLF throughout
  missed an LF line, and its check said so (2026-12-25). **Works:** match
  each changed line's own end, or the Edit tool, which keeps them.

- **Git Bash rewrites a `revision:path` argument as Windows paths.**
  `git show origin/main:.github/workflows/release.yml` reached git as
  `origin\main;.github\workflows\release.yml` and failed (2026-12-24).
  The check it fed was chained with `&&`, so the step that depended on it
  did not run. **Works:** `MSYS_NO_PATHCONV=1 git show origin/main:<path>`.
- **A watcher that fails at every look still waits out its whole time.**
  A background job meant to wait for CI piped `gh` into `jq`, which this
  computer does not have: every look printed "jq: command not found", the
  loop read that as "still running", and it waited its full 90 minutes
  having read nothing (2026-12-23). **Works:** read a watcher's first
  lines the moment it starts; `gh ... --jq` has jq built in.
- **A long commit id typed from memory is a guess.** A force-push was
  given a lease made up from a short id; git refused it, so nothing was
  pushed - but a `;` let the next step run anyway (2026-12-23).
  **Works:** look ids up (`git rev-parse`), and chain whatever depends on
  a push with `&&`.
- **A check called the wrong way can pass by checking nothing.** The
  personal-details scan run before a push took the commit range as its
  first argument, which names the repository, found nothing to scan, and
  said "0 hits" (2026-12-23); run properly afterwards it scanned the commit
  and found nothing either. **Works:** a check says how much it looked at
  ("1 commits scanned") and that line is read before its verdict - a pass
  that does not say what it covered is not one.
- **`git rebase --update-refs` moves every branch that points into what
  it rebases - a backup made just before, too.** Two backup branches,
  made a minute before such a rebase to keep the old commits, came out of
  it pointing at the new ones (2026-12-23); put back by hand from the old
  ids. **Works:** make the backups after the rebase, from the old ids
  (`git branch backup/x <old-id>`), or as tags, which it leaves alone.
- **`-q` is already in pyproject's `addopts`: `pytest -q` is `-qq`, which
  prints no result line.** A full run piped through `tail` then showed dots,
  a warning and no "passed" - and the exit code was `tail`'s. Twenty-three
  minutes that proved nothing; half of it was run again. Run the suite
  without `-q`, to a file, and write `$?` after it.
- **Python's text mode turns CRLF into LF.** Files spliced by a script with
  `open().read()` and `write()` came back with LF line ends in this CRLF
  checkout (git: "LF will be replaced by CRLF"). Harmless to git, which
  normalises, but every later diff tool sees the whole file changed. Read
  and write bytes, or put the line ends back after.
- **A test that borrows the person's clipboard must give it back whatever
  happens.** One saved it through PowerShell's text output, which failed on a
  character the console codepage could not decode; the restore then crashed,
  leaving a test file list on the clipboard and the copied text lost. Save it
  as raw clipboard data (CF_UNICODETEXT through user32), restore in a
  `finally` that cannot raise - or test against a fake clipboard.
- **Inline Python in a shell heredoc lost backslashes** on the way, and a
  Windows path like `"...\NishroLink"` is a syntax error (`\N`). Write scripts to
  a file; use raw strings for paths. (It happened again with a patch whose
  strings held `\n`: make such edits with the editor's own tools, not a
  heredoc or `sed`. A third time, 2026-11-02: a `"\\n"` in a heredoc patch
  reached the file as a real line break - the shell tool itself halves
  doubled backslashes. Caught by ruff; `chr(92)` builds one safely. A
  fourth, the same day, in a test script made by a Python heredoc: caught
  by `py_compile`. **Rule:** any file with a backslash in it is written
  with the Write or Edit tool - never through the shell.)
- **A PowerShell wildcard that matches nothing is no error**: `Get-Item
  dist\NoSuch-*.exe` returns nothing, so a signature check looping over it
  passed with nothing checked. **Works:** count what was found, and fail on
  none.
- **`clip.py` defines its own `set`**, shadowing the built-in: inside it, use
  `frozenset`.
- **The assistant's PowerShell tool refused a command** with `Remove-Item` when
  the same line also named `C:\Program Files`. Keep deletions separate.
- **Long-running helpers started as an assistant's background jobs get
  stopped** after a while. Start them as their own process
  (`Start-Process ... -WindowStyle Hidden`).
- **A screenshot by screen rectangle** caught another program's tooltip once.
  Capture windows with PrintWindow (`tools/docs/shot_manual_grab.py`).
- **Defender's history** is the quickest way to see what was blocked and when:
  `Get-MpThreatDetection | Sort-Object InitialDetectionTime -Descending`.
- **`set -e` did not stop a script in the assistant's Bash tool**: the tool
  runs the command inside an `&&` list, where `set -e` is ignored. A failed
  step went on to commit the wrong tree. Put `|| exit 1` after each step that
  must not fail.
- **`git rm` refuses files that `cherry-pick -n` just staged** ("changes
  staged in the index"); `git rm -f` removes them.
- **`git -C <dir> archive -o <file>` writes `<file>` inside `<dir>`**, not in
  the current folder. A test package for the AIO was sent from the current
  folder, where an older package of the same name sat, and held the old code
  (2026-10-31). **Works:** an absolute path for `-o`, and a look inside the
  package (`tar tzf`, a grep for the change) before sending it.
- **A program that injects input ignores injected input.** Avro Keyboard
  swallows every key and puts Bangla characters of its own in its place, so
  it has to ignore anything marked injected or it would read its own output
  back - and `SendInput` cannot clear that mark. Scan codes made no
  difference. Before trying to fix such a program, ask whether it CAN act on
  us (see TESTLOG 2026-10-14). The way round is to send the character, not
  the key: `KEYEVENTF_UNICODE` asks no layout and no input method, so
  nothing can refuse it.
- **A test that does not know the state it is testing proves nothing.** The
  first Avro probe typed 'amar' and got 'amar', which says nothing when
  Avro's mode is unknown and unreadable. Rebuilt to press the switch between
  three attempts, so every mode was covered and the answer held whichever one
  it started in.
- **A low-level hook in a test must only swallow what the test injected.**
  Ours swallowed every key so nothing would be typed into a window; a run
  left hanging in the background then ate every keystroke on the machine and
  the maintainer could not type until he restarted. Pass real keys through,
  and unhook in the fixture rather than leaving it to the process exiting.
- **Windows says the pointer arrow is showing when it is not.**
  `GetCursorInfo` returned `CURSOR_SHOWING` while no arrow was being drawn,
  so a fix that asked first never fired. Do not ask: send real mouse input
  whenever driving begins, and put the pointer back on the exact pixel.
- **A WinEvent hook and its message pump must be on the SAME thread.**
  `WINEVENT_OUTOFCONTEXT` posts to the queue of the thread that called
  `SetWinEventHook`; installed on one thread and pumped on another, not one
  event arrives and it looks exactly like a hook that does not work. Cost one
  "the drag was not noticed" before it was spotted.
- **Windows' window coordinates are not the ones the rest of Nishro Link
  speaks.** `GetWindowRect` counts from the PRIMARY screen's corner, so with
  a monitor to the left every x is negative; local coordinates (the wire, the
  desk, `inject.py`) count from the corner of the whole desktop. Subtract
  `SM_XVIRTUALSCREEN`/`SM_YVIRTUALSCREEN`. Measured here: the desktop is
  3286x1080 starting at (-1920, -148), so getting this wrong puts a border
  out by the whole of a screen.
- **`WM_CANCELMODE` ends a window-manager drag cleanly** and puts the window
  back where it was picked up. Escape would do it too, but Escape is a key
  the program itself would also see.
- **A window manager's move loop follows real mouse input, not
  `SetCursorPos`.** A test that pressed a title bar and then put the cursor
  elsewhere saw the move loop BEGIN - the hook reported it - and the window
  then follow by 0 pixels. It passed run on its own and failed under the
  whole suite, the worst way for a test to be wrong. Drive a simulated drag
  with `SendInput` absolute moves on every step. `move_abs` is not enough
  either: since the arrow fix it sends real input only on the first movement
  of a spell and `SetCursorPos` for the rest.
- **When a live test fails, the message must carry the state.** "The drag was
  not noticed" cost two rounds of guessing; "the hook reported the drag and
  the window went from X to X" named the cause immediately.
- **Windows cuts a drag once a window hangs too far off the edge of the
  desktop**, snapping it back to where it was picked up. Measured, stepping a
  real drag 20 px at a time: a 500-wide window reached 180 px of overhang and
  a 300-wide one 115, then both jumped back. So a threshold set as a FRACTION
  of the window (40%) could not be reached at the desktop's outer edge, which
  is exactly where the border to the other computer is. Any gesture measured
  at the edge of the screen needs a pixel limit as well as a proportion - and
  a live test is what found it, after three rounds of blaming the test.
- **A line nobody can write is a line nobody can read.** The drag watcher
  runs in the TRAY, in the person's session, and logged beside the service's
  own files in `ProgramData` - which the service (SYSTEM) writes and a normal
  account can only READ. `write_log` swallowed the `PermissionError`, so when
  the hook failed to install there was nothing anywhere saying why and the
  gesture looked as though it simply did nothing. It now falls back to the
  person's own `LOCALAPPDATA` folder. Check that the account a log line comes
  from can write where it is going.
- **A windowed build has no stdout.** The tray is started with
  `log=print`, so every line it says is lost in the installed program.
  Anything worth knowing from the tray has to go to a file - and "has the
  hook been installed?" turned out to be exactly that sort of thing.
- **A test's size can be the thing being tested.** The big-copy test uses
  6 MB in 2 KB pieces, which looks absurd for `BACKLOG = 32`. Shrinking it
  to 1.5 MB was tried - and with the backlog wait DELETED the test still
  passed, because the connection's queue never filled. The size is what
  makes it overflow. Mutation-check before trimming a test that looks
  wasteful; the waste may be the point.
- **`time.sleep` on Windows before Python 3.11 lasts a timer tick** - up to
  15.6 ms, whatever you asked for. A poll loop of `sleep(0.002)` run a few
  thousand times therefore takes a minute on CI's Windows 3.8 runner and a
  second and a half on 3.11. That one difference is what made CI red.
- **A message that triggers the same handler on both sides will bounce for
  ever.** `bring_windows_home` sent `whome` to the other computer, and the
  handler for `whome` called `bring_windows_home` - which sent `whome` back.
  Measured: ONE "Bring windows home" became 28,451 messages in three
  seconds, and the flood closed the channel of every window moved
  afterwards. Any handler that acts on a request must act WITHOUT
  re-announcing it; pass a flag that says "this is the telling".
- **Tidying up by key deletes the next run's record.** The same window can
  be sent again as soon as it is home, so the run that is finishing and the
  run that is starting share a dictionary key - and the finishing one's
  `finally` removed the new one's entry. Give each run a mark of its own and
  forget the entry only when the mark still matches.
- **`git checkout -- <file>` cannot restore a file git has never seen.** A
  mutation loop "restored" a new, untracked module with it after each break;
  the checkout failed quietly, the mutations piled up in the file (failures
  rose 2, 3, 4), and nothing said so. Stage a new file before mutating it, or
  copy it aside and copy it back - and check the file afterwards, not the
  exit code.
- **Close a test window by what marks it as the test's, never by the PID
  started.** Edge hands its window to a different browser process, so killing
  the launched PID left a test page on the maintainer's screen. Match the
  throwaway profile (`--user-data-dir`) or the title instead. Windows 11's
  Notepad does the same hand-off.
- **`cmd | tail` hides cmd's exit code from `&&`.** `ruff check . | tail -2
  && git commit` committed with a lint error, because the pipeline's status
  is tail's, and tail succeeded. Run the check on its own (`ruff check . &&
  git commit`), or `set -o pipefail` first.
- **A scripted multi-edit can report success and leave an edit out.** Three
  replacements in one script, each asserted, printed "done" - and the third
  was not on disk. A test caught it. After a scripted edit, grep the file for
  each change before relying on it; the script's own word is not evidence.
- **Reason about a Windows message queue, then measure it - they disagree.**
  Posting a moved window "backspace, then a character" looked sure to go
  wrong (TranslateMessage posts its WM_CHAR behind what is queued), so the
  backspace was posted as WM_CHAR(8) instead. Measured: the KEY version was
  right and WM_CHAR(8) was ignored outright by Notepad.

