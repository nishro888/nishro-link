# Changelog

All notable changes. The format follows [Keep a Changelog](https://keepachangelog.com/),
and versions follow [Semantic Versioning](https://semver.org/).

**Compatibility.** From 1.0, **every 1.x works with every other 1.x**: a 1.x
release may add things, but never anything an older 1.x cannot speak. A change
that breaks that would be 2.0. Before 1.0, in the betas, a minor version could
change the protocol, and a group had to run the same minor version.

## [Unreleased]

### Added
- **Reconnect**, on Home under **Status** and in the tray icon's menu. When
  copy and paste or anything else between the computers seems stuck, one
  press on either computer makes both drop their link and connect again, in
  a few seconds, each with its clipboard started fresh - what a restart of
  Nishro Link on both did, without the restart. A computer on 1.3 or before
  takes no notice of the request: it only sees its link drop, and connects
  again.

### Fixed
- **On Linux, copies stopped going to the other computer** after files
  copied there had been put on its clipboard, until Nishro Link was
  restarted. It waited for its paste helper to say that something else had
  been copied, and that word could be lost. Now, when the pointer leaves
  the computer or a copy key is pressed, it asks the clipboard itself - and
  starts the helper again if the helper does not answer.

## [1.3.0] - 2026-12-30

Works with every 1.x.

### Added
- **Game mode, for games played with another computer's mouse.** A game
  that turns its view with the mouse - and a browser game that takes over
  the pointer - reads the mouse's own movements, so it saw nothing from a
  mouse on another computer. Switch on **Game mode** on Home, in the tray
  icon's menu, or with **Ctrl+Alt+G** (the left Alt): while a game holds the
  pointer, the mouse's movements go to it as movements, and the edges of the
  screen wait, so turning round never takes the pointer to the next
  computer. A sign by the pointer says when it goes on or off. One switch for
  every computer connected, off at each start. In game mode Nishro Link
  runs ahead of other programs, and shaking the mouse does not find the
  pointer. On Linux, which does not tell when a game takes the pointer, a
  Linux screen holds it the whole time game mode is on, and the edges wait
  until it is switched off. The computer with the game and the one with the
  mouse both need this version.

- **The keyboard sign.** Each time the pointer comes to another computer,
  a sign by the arrow there says **Keyboard → aio** for a second, so you
  know where your typing goes. Moving about on one computer says nothing.
  It is off until you switch it on in **Settings → Developer options →
  Keyboard sign**. Only the computer the pointer comes to needs this
  version.

### Changed
- **Text and images come only when you paste them.** A copy on one computer
  now only tells the others that there is something to paste, and what
  kind; the paste brings it. So a computer offers to paste only what was
  copied - text copied over there, and a folder offers no Paste - and
  nothing crosses the network for a copy nobody pastes. On Windows a copy
  from another computer stays out of the clipboard history (Win+V), which
  would bring every copy at once. On Ubuntu, text and images still come
  at the copy: GNOME itself reads every copy as it is made, to keep it.
- **On Ubuntu, files come only when you paste them too.** Files looks at
  the clipboard whenever it changes, and that used to bring copied files
  over as soon as the pointer arrived. Now it is shown what was copied
  without anything coming, and the paste brings them, waiting while they
  come. The computer you copied on needs this version too; from an older
  one, files come as before.
- **A copy waits for the paste helper.** While the small program that
  offers a paste is not running yet - just after signing in, or if it
  fails - files, text and images copied on another computer wait for it,
  instead of being brought at once (files into **Nishro Link Files**).
- **On Windows, the paste helper stays up while another computer is
  connected**, in Full and in Lite. It holds what was copied there until
  you paste it. In Lite it used to stop 10 seconds after the last copy, and
  the next copy from over there waited for it to start again - a paste in
  that moment found the copy not there yet.
- **A paste of many files gets the file it is waiting on first.** Explorer
  and Files copy one file at a time, in their own order; the computer the
  files come from now sends the one they are waiting on next, instead of
  going through its list in order. Both computers need this version; with
  an older one, the files come in the list's order, as before.
- **On Windows, Explorer's progress moves within a big file.** A file from
  another computer is handed to Explorer while it is still coming, and read
  as it comes; before, Explorer got it only once it was whole, and its bar
  stood still through it. A file that arrives damaged still fails, and
  Explorer says so.
- **On Ubuntu, Files' progress moves file by file through a folder.** A
  folder pasted from another computer shows what is in it at once, and
  Files copies it file by file, each one as soon as it has come - the one
  Files is copying sent first. Before, Files waited for the whole folder,
  then copied it all at once.
- **On Ubuntu, a paste's progress in a window, with Cancel.** A paste from
  another computer that takes more than a second opens a small Nishro Link
  window: what is coming and from which computer, a bar, how much of how
  much, and the time left. **Cancel** - or closing the window, or Esc -
  stops the paste: the other computer stops sending, the file half-pasted
  is removed, and the files that had finished stay. Files then says it
  could not copy the file; paste again to start over. Files' own bar cannot
  move within one file: it copies a whole file in one go. On Windows,
  Explorer's own window shows a paste.
- **On Windows, Explorer's Cancel stops the copy on the other computer
  too.** Before, Explorer stopped pasting but the files went on coming in
  the background. Now the other computer stops sending, and a paste after
  it starts over. Seen when Explorer lets go of a file still coming; one
  that had already come whole is read from its own copy, which says
  nothing.
- **No notification for pasted files.** The paste shows them coming, and the
  sign by the pointer says "Pasted from ..." or "Not pasted". The tray still
  says when some of them could not come, and which.

### Fixed
- **A switch pressed just as a computer connected is no longer lost.**
  Game mode switched on that computer in the moment it joined went
  nowhere, and the hub's own setting then switched it back; Caps Lock had
  the same gap. A failed connection could also leave the other computer
  counted as connected, with nothing to carry anything to it.
- **Copied files whose name begins with a letter and a colon** ("a:b.txt",
  a name Linux allows) no longer make the whole copy fail as if one were a
  path on a Windows drive. They arrive with the colon made "_", as other
  characters Windows cannot hold are.
- **On Ubuntu, *Copied* comes as quickly as on Windows.** A copy made with
  Ctrl+C, the pointer then taken straight to another computer, had no
  sign: the clipboard was looked at a quarter of a second after the key,
  and by then the pointer had gone. It is looked at almost at once now. A
  sign left out because the pointer had gone is said in the log.

## [1.2.2] - 2026-12-28

Works with every 1.x.

### Fixed
- **Linux: copying files keeps working on newer Pythons.** The address of a
  copied file, which GNOME Files reads at a paste, was made by a Python
  function that Python 3.14 marks as outdated and Python 3.19 removes.
  Nishro Link now writes the address itself, exactly as before.
- **The release page's title** no longer ends in a space.

## [1.2.1] - 2026-12-27

Works with every 1.x.

### Fixed
- **Linux: a box saying Nishro Link had closed unexpectedly.** A helper that
  could not reach the background service - the one that shows the sign by
  the pointer, or one that moves a window - ended with a Python error, which
  Ubuntu reports as a crash. The box offers to relaunch the program, and the
  relaunched helper failed the same way, so a second box came up. Such a
  helper now notes it in one line, in Nishro Link's log, and ends.

## [1.2.0] - 2026-12-27

Works with every 1.x.

1.1.0 was built and dated but never released; everything it held comes with this
version, below.

**Updating on Windows, on a network Windows calls Public:** the setup puts
back its own firewall rule, for private networks, in place of every rule
named for Nishro Link - including one that Windows' own *allow access*
question made for public networks. Afterwards the window says that the
network is public: choose **Make it private** if it is your own (the
manual's section 20). 1.0.1's setup did the same.

### Added
- **Lite mode, for computers with little memory** (8 GB or less). *Settings ->
  Performance*, or *Lite mode* in the tray's menu: at once, with no restart,
  and kept after one. The mouse, the keyboard, copying and pasting text,
  images and files, finding the pointer and Bangla typing all work as
  before. Moving windows and dragging files are off, and the helper that
  waits for drags is no longer kept running: it is started when files copied
  on the other computer can be pasted here, and stops after them. On Linux, a
  monitor plugged in or out may take up to 15 seconds to be noticed. Each
  computer has its own mode, and a Lite one works with any other. Nothing
  switches it but you, and an update keeps the mode you had.
- **A sign by the pointer when a copy, a cut or a paste has worked**:
  *Copied*, *Cut*, *Pasted from aio*, for about a second, on the screen the
  pointer is on, whichever keyboard typed the shortcut. Only for what
  happened: a copy that changed nothing (Ctrl+C in a terminal) has no sign,
  and neither has a paste of something copied on the same computer. Files
  from another computer are signed when they have all arrived, or *Not
  pasted* when they cannot come. A switch in *Developer options*; in Lite it
  is on on Windows, where it costs nothing, and off on Linux, where it keeps
  the paste helper running.
- **Developer options** (*Settings*): a switch for each feature that costs
  something - moving windows, dragging files, copying images. Each mode keeps
  its own switches, so changing one in Lite changes nothing in Full. Moving
  windows switched on in Lite means one window at a time and up to 10
  pictures a second, instead of four and 25; a computer sending a window to
  a Lite one keeps to that too, whatever its version.
- **Where dragging files is off, the pointer stays** on that computer while
  the left button is held, whichever computer's mouse it is. Nothing could
  catch files dragged off it, and a drag let go of elsewhere would stay
  stuck. Files dragged *to* it still arrive. (Driven from an older version,
  which lets the pointer leave, the drag is stopped with Esc instead.)
- **Caps Lock is one for all the computers.** Switched on or off on one -
  with its own keyboard, or with another's while the pointer is there - it
  switches on every computer connected, so letters come out the same wherever
  the pointer goes. A computer that joins takes the group's; one switched
  while its connection was down tells the others when it is back. One that
  may not be controlled keeps its own, and one that may not control the
  others changes only its own. Where Caps Lock has been made another key (a
  Ctrl or an Escape), the first press there acts as that key, and none is
  made there after. Needs 1.2.0 on each computer; an older one keeps its own.
  On Ubuntu, a keyboard whose keys are going to another computer now shows
  its own computer's Caps Lock and Num Lock on its lights, which the desktop
  cannot set while Nishro Link holds it.
- **Type Bangla from the other computer's keyboard.** Where Avro Keyboard is
  running, F12 on the other computer's keyboard now switches Bangla on and
  off, and the letters come out exactly as Avro would type them. Avro cannot
  do this itself - it ignores any key that did not come from real hardware,
  and every key Nishro Link sends is marked as coming from a program - so
  Nishro Link uses Avro's own rules and types the result as characters.
  Nothing changes where Avro is not running; *Settings -> Type Bangla from
  other keyboards* turns it off.
- **Move a window to the other computer.** A program keeps running where it
  is; its window appears on the other computer, live, and the mouse and
  keyboard used over there drive it. It is the window that moves, not the
  program, which is why a Windows program's window can appear on a Linux
  screen. **Off until you switch it on**, on both computers
  (Settings -> Developer options -> *Move windows between computers*), because a moved window's
  pictures and what you type into it travel to the other computer - sealed
  like everything else on the link, with keys of their own, on a connection
  of their own so a window never holds up the pointer. The other computers
  know at once when one switches it on or off, without reconnecting.
  - From the tray: *Move the current window to*, then the computer - with
    the window it means **named above it**, so there is never a doubt about
    which one is about to go. Or Win+Shift+Left/Right,
    the keys that throw a window at the next monitor - carried on past the
    last one. The same keys bring it back; so does the tray - *Send back*
    for the window in front, *Bring one back* for any one by name, *Bring
    windows home* for all of them.
  - Away it is an ordinary window, saying where it came from
    ("Notepad - from laptop"): move it, resize it, maximize it, type in it.
    Its close button closes the program's window, as that button would at
    home, so the program can still ask whether to save.
  - **A window is never left invisible.** It comes home if the network drops,
    if either computer's Nishro Link stops, restarts or is killed outright,
    if the other computer locks, or if the switch goes off. What is needed to
    put it back is written down before it is hidden, and anything still
    hidden is restored the next time Nishro Link starts.
  - Up to four windows at once. Typing and clicking feel immediate; the
    picture updates up to twenty-five times a second - a busy one, a video
    or a photo, travels as JPEG, a fifth of the bytes, while text stays
    sharp - so smooth video it is not. Browsers and editors work; a game, or anything reading the mouse
    and keyboard straight from the hardware, will not respond. Windows that
    cannot move say which and why.
  - **From Ubuntu**, the tray's *Show a window on* opens GNOME's own dialog,
    where you choose the window and allow it to be used from the other
    computer. GNOME does not let one program hide another's window, so it
    shows on both screens; over there, clicks reach it where nothing covers
    it on the Ubuntu screen, and keys go to whichever window has the focus
    there. Moving one **to** Ubuntu works fully.
- **Files over the clipboard.** Copy files or folders (Ctrl+C) in Explorer
  or Files, move to the other computer and paste them where you want them
  (Ctrl+V) - in a folder, or in a program that takes pasted files. Nothing
  travels until something pastes: the paste fetches them, and Explorer
  shows its usual progress while they come. (On Ubuntu, Files looks at the
  clipboard whenever it changes, which fetches them as soon as the pointer
  arrives.) Pasted again, they come at once,
  from the first paste. They travel on a connection of their own, proved
  and sealed like the link, so a big copy never holds up the pointer. Up to
  2 GB a copy; a newer copy on either computer takes their place. In a
  group of three or more, files go to and from the hub; between two other
  devices, not yet. An older 1.x neither offers nor fetches them. The tray
  says when files have arrived, or why not, and how far a big copy has got.
  A paste gets the files as they are when it is made, as Explorer and Files
  do: a copied file deleted since, or one held open by another program, is
  left out and named, and the rest still come. A copy that stops says why
  on both computers, stops at once on both, and leaves nothing half-written.
  Names too long for the other computer (Linux counts 255 bytes, three to a
  Bangla letter) are shortened, keeping their extension.
- **Drag files to the other computer.** Drag files or folders out of
  Explorer or Files, over the edge onto the other computer's screen, and
  let go: they are copied into **Desktop > Nishro Link Files** there, on
  the Desktop of the person signed in at that screen. Either computer's
  mouse can drag. While you drag, that computer shows the files following
  its pointer, the way its own drags look, until the moment you let go.
  **Esc** on either keyboard stops a drag and copies nothing; so does
  bringing it back and dropping it on its own screen. Dragging from
  Ubuntu, the pointer waits a moment at the edge while the drop is made
  ready over there.
- **A tray icon**: Nishro Link's everyday controls without opening the window -
  in the notification area on Windows, in the top bar on Linux. Its menu:
  what is happening ("Connected · 2 of 2 online"), **Sharing** on and off,
  **Release input**, **Devices** (each online or
  offline, and Add a device…), Open Nishro Link, Hide this icon and Quit. The icon
  itself shows the state: as it is when connected, grey when sharing is off,
  with an amber dot when not connected. Both installers start it at sign-in;
  opening the window brings it back if it was hidden. The tray, the dock menu
  and the command-line controls below talk to the background service, so
  they come with the installers; run from source, the window has them.
- **Notifications** when another device connects or drops out, from the tray.
  Settings → Control → *Notify when a device connects or drops*.
- **Linux: the dock's right-click menu** offers Release
  input, Pause sharing and Resume sharing - the same as the command line's
  new `--release-input` and `--sharing on|off|toggle`; and `--find-pointer`,
  to give finding the pointer a keyboard shortcut.
- **Quit Nishro Link**, at the foot of the window's navigation and in the
  tray menu: the background service stops - sharing too, here and at the
  sign-in screen - and the tray and the window close. Opening Nishro Link
  starts it all again, as does restarting the computer. No prompt on Windows
  (the installer lets signed-in users start and stop this one service) or on
  current Linux (a polkit rule lets the person at the desktop do it; older
  polkit, as on Ubuntu 22.04 and Debian 11, asks for the password).
- **Windows: a warning when this computer is on a network Windows calls
  Public.** Its firewall then keeps every other device out, and Nishro Link
  is allowed on private networks only - by design, as a café's Wi-Fi is
  exactly where a computer should not answer strangers. Found when a
  laptop's Wi-Fi fell back from the router's 5 GHz network to its 2.4 GHz
  one, which Windows had never seen and so made Public: five hours of "not
  connected", with nothing on screen to say why. Now a banner names the
  network and offers **Make it private** (through Windows' own permission
  prompt), the tray icon turns amber and says so, and adding a device says
  so instead of "check that sharing is on there". Checked every minute while
  a device is missing.
- **Images on the clipboard**, both ways: copy a screenshot, a photo or an
  image from a web page on one computer, paste it on the other. Up to 16 MB.
  (On Windows they are read as plain bitmap memory: the "PNG" form is hidden
  from the background service's helper, and a bitmap handle made by another
  program cannot be converted - both found only on the real machines.)
  They travel as PNG, in paced chunks, so the pointer and the keys never wait
  behind them; text still wins when both are copied. A computer on an older
  1.x keeps sharing text and simply never asks for images.
- Adding a device writes each step, and how it ended, to the log.
- `--add` opens the window at *Add a device*.

### Changed
- **A new logo**: two screens side by side and the lit seam between them -
  the edge the pointer crosses, drawn the way the Arrangement page draws it.
  The old one had a pointer arrow between two screens, which in a dock or a
  tray looked like the real pointer. Every size is drawn for itself, so the
  seam stays a clear line even at 16 pixels.
- **Windows: the bootloader is compiled from source.** The small program at
  the front of `NishroLink.exe` that starts Python comes from PyInstaller,
  which publishes it prebuilt - the same bytes at the front of every program
  built with it, malware included, so antivirus programs' machine-learning
  checks have learned to distrust them. The release build now compiles it
  from PyInstaller's source. The setup's first page also says that it adds a
  Windows Firewall rule (home and work networks, not public ones).
- **Lighter in memory.** Nishro Link is a service and a few small programs
  beside it - the tray, the desk agent on Windows, the paste helper, one for
  each moved window. Each loaded all of Nishro Link before doing its one
  job; now each loads only what it needs. Installed on a Windows laptop,
  the tray, the desk agent and the paste helper use about 19 MB less
  together. Measured from source: about 10 MB less for a moved window's,
  and 32 MB less for a moment while a copied 4K image is converted. Avro Keyboard
  is now looked for only while another computer controls this one, instead
  of every 3 seconds all day.
- **An open window costs almost nothing while nothing changes.** The window
  looks at the service every 0.7 s, and each time it set every label, status
  light and figure again - which Tk redraws even when it is what it already
  shows. Left open with nothing happening, it used 9-24% of one processor
  core on a Windows laptop; now under 1%, because only what changed is set.
  Nothing on screen looks different.
- **On Linux, the monitors are asked only when they may have changed.** To
  notice one plugged in or out, Nishro Link asked the desktop for its
  monitors every 3 seconds (15 in Lite): a program started as the person
  each time, and two lines in the system's journal - about 2,400 lines an
  hour. Now it reads a few small files twice a second instead, what the
  kernel says of each monitor's connector and the settings GNOME keeps, and
  asks when one of them changes or a desktop starts: every 3 seconds (15
  in Lite) while the new arrangement is set up, and otherwise twice a
  minute (once in Lite), for a change no file shows. A monitor plugged in
  is noticed as soon as before, or sooner. Windows, where asking costs
  nothing, still asks every 3 seconds.
- **Buttons, boxes and scrollbars draw in a fraction of the time.** The theme draws
  each from a small picture repeated to fill the control - and repeated it
  afresh, piece by piece, every time the control was drawn: 72 pieces for a
  200 px button, about 1,400 for a flat one. On a Windows laptop a button took
  5-32 ms to draw and a flat one 27-238 ms, so pointing at a button,
  changing pages and a device coming or going (0.4-1.2 s) all kept the
  window busy. The pictures are now repeated once, when the theme loads: a
  button takes 2-7 ms, a flat one 3-4 ms, a device coming or going
  0.12-0.24 s, and the window opens about a fifth sooner. It looks exactly
  as before, pixel for pixel, for about 1.5 MB more memory.
- **A device coming online or going offline no longer rebuilds every card.**
  The window built all the device cards again for it - a dozen widgets a
  card, each a window of its own on Windows - and was busy 0.14-0.32 s on a
  Windows laptop. Now only that card's picture and its state line change:
  0.03-0.05 s. The picture also follows the device's displays when they are
  moved; before, it showed them where they had been.
- **The Home page no longer shifts as the status changes.** The Status card
  was as wide as its words, so when its widest value changed - a device
  coming online, the pointer moving to another computer, an error and back -
  it grew or shrank, moved the Control card beside it, and the window laid
  out and drew both cards again: about 40 ms on a Windows laptop. Now both
  cards take their widths from the window alone. Status's values have a
  column of their own and wrap in it, and each (i) a place kept for it;
  Control's name and the line under it stay on one line each, cut short
  with "…" where the card is narrower. A device coming or going costs the
  Home page 14 ms instead of 54. The two stand side by side only when both
  fit, and Status takes at most half the row, so with Linux's wider fonts
  neither is cut off at its edge.

### Fixed
- **Ubuntu: after the pointer came back from another computer, the sign
  after a copy stood off to one side of it** - 20 to 140 px after a quick
  move back, until the pointer next went over. The mouse's last movements
  before it was given back to the desktop were counted as the desktop's,
  which never had them, and the ones made while it was being given back
  were not counted, though the desktop had them. Each now counts by when
  it was made, and the mouse is the desktop's from the moment it is given
  back. Reported, and measured on the AIO.
- **Ubuntu: when the pointer came back from another computer, it stood
  still for a moment, and a key pressed then was lost** - about 50 ms, while
  the keyboard's devices were given back to the desktop one after another
  and the mouse last. They now go back all at once. Measured on the AIO.
- **Ubuntu: after logging out and in again, no sign came by the pointer**
  until Nishro Link was restarted or files were dragged across. The small
  program in the person's session that draws it had ended with the old
  session, and nothing started another - nor after the computer started,
  when Nishro Link starts before anyone has logged in. It is now started
  again: at once when a desktop starts, and otherwise tried again, less
  often while nobody is logged in. Seen on the AIO.
- **Ubuntu: after a sign with a long text, every later sign was as long**:
  *Copied* after *Pasted from* a long name was a dark bar three times the
  word, reaching away from the pointer. Each sign now has its own size.
  Reported.
- **Ubuntu: the sign after a copy showed far from the pointer**, and a
  drag's picture drifted away from it. Wayland tells no program where the
  pointer is, so Nishro Link works it out from the mouse - and it added up
  the mouse's movement, where the desktop moves the pointer further than
  that on a quick move and less on a slow one. It now works each move out
  as the desktop does (libinput's acceleration, with GNOME's mouse speed
  and acceleration settings and the mouse's resolution), so the sign comes
  by the pointer, and the pointer crosses to the next computer as it
  reaches the edge, at the height it really is. Reported.
- **Ubuntu: after an update or a login, the sign could still show away from
  the pointer**, and the pointer cross to the next computer early or late,
  until it first went over or met an edge: Nishro Link had nowhere to read
  where the pointer started. It now puts the pointer at its start - near
  the bottom right of the main screen, where Ubuntu puts it at a login -
  two seconds after it starts and each time someone logs in; at a login
  nothing visibly moves. After an update the pointer jumps there once,
  unless another computer has it at that moment - usually so, as that
  one takes the pointer back while this one restarts - and then it is
  put in place as it comes back, as at any handover.
- **Ubuntu: a second *find the pointer* soon after the first showed
  nothing**, and the log said GNOME's Locate Pointer could not be used: the
  first was still keeping GNOME's setting on for its ripple. A second shake
  now shows a second ripple; a find that fails half-way puts GNOME's
  setting back all the same; and when nothing can be shown, the log says
  why.
- **Linux with two or more monitors: after every boot the pointer was
  worked out on one monitor's size**, until Nishro Link was restarted.
  Started before anyone logged in, it could not ask for the monitors, took
  the first one and kept its size: the pointer stopped in the middle of the
  desktop, was placed too far when driven from another computer, and
  crossed in the wrong place. It now follows the desktop's size at a login
  and whenever a monitor is plugged in or out - a restart is no longer
  needed for a new monitor - and a computer whose monitors changed while
  its hub was away says so when it connects.
- **Linux: a move to where Nishro Link last put the pointer did nothing.**
  The kernel drops a position the virtual pointer already has. So when the
  pointer came onto a Linux computer at the very spot it had last been put
  there, after that computer's own mouse had moved it, it stayed where the
  mouse had left it: until the next move when another computer drove it,
  and until it met an edge when the computer's own mouse took over again -
  meanwhile the sign after a copy could show away from it. Such a move now
  changes by a fraction of a pixel first, so it always counts; nothing
  visibly moves. In every version before. And a position sent again and
  again - as while the other computer's mouse pushes against an edge with
  nothing beyond - is put once, not at every report of that mouse, unless
  something may have moved the pointer meanwhile.
- **Linux: the virtual pointer counted as a joystick.** The kernel gave it a
  joystick device (`/dev/input/js0`), so a game or program that reads
  joysticks there saw a second controller, its stick wherever the pointer
  was. It now also declares a touch button, never pressed, and the kernel's
  joystick driver leaves such a device alone; desktops still take it for a
  mouse and a keyboard. X.Org's old evdev driver would take it for a
  touchpad and move it by distances, so the package tells that driver, for
  this device alone, to put it where it is sent
  (`/usr/share/X11/xorg.conf.d/60-nishro-link.conf`). In every version
  before.
- **Ubuntu: a device's Details showed no network address, and setup on
  the listening computer printed none to type on the other.** Both asked
  the computer's name for its addresses, and Debian and Ubuntu give the
  name 127.0.1.1. They now ask as the search for devices always did: the
  address this computer sends from to the rest of the network first, then
  the name's. On Windows that one now comes first too. Since 0.9.
- **Linux with no default route: no address of its own, and devices not
  found by name.** Two computers on one cable, or a network with no
  gateway: there was no route to ask, and the name gave 127.0.1.1 - so
  Details showed none, setup printed none, and the search for devices had
  no network of its own to ask on. Each network card's address is now
  listed too, after the route's, and so is a network made on a card (a
  VLAN, a bond, a bridge the card is joined to); a computer on two
  networks shows both, as Windows always did. A bridge for this computer's
  own virtual machines or containers (libvirt's, Docker's) is not listed
  or searched on: no other computer can reach it. Through a VPN, the
  network card's address comes before the tunnel's - the one setup prints
  to type. Since 0.9.
- **Windows: an update could have the service started again in the middle
  of the copy.** The setup asked the service to stop, then closed every
  NishroLink.exe straight away - the service too, still stopping.
  Windows took that for a crash and, as the service's recovery says,
  started it again 2 seconds later, while the program's files were being
  replaced; on a slower computer it could hold the very file the setup
  had to replace. The setup now waits for the stop, up to 10 seconds, as
  the program's own service install does; a service that does not stop
  is still closed, with that recovery cleared first, and set up anew
  after the copy. Since 1.0.0.
- **Windows that blinked.** *Add a device* rebuilt its list of steps about
  seven times a second while it connected, and the list blinked for as long
  as that lasted; now only the marks that move change. And a box with grey
  example text in it - the password, a device's name, an address - lost its
  lit look while the pointer was over the example, so moving across it made
  the box blink. Reported.
- **Two limits on a device card are parted by a dot again.** A device that
  may neither take control nor be controlled had both on its card, with an
  "Â" before the dot between them: the dot had been saved encoded twice
  (in 1.0.0 and 1.0.1 too). A test now looks through every text file for
  text encoded twice.
- **Linux: a helper's token no longer goes on its command line.** The helpers
  Nishro Link starts in the session of the person at the screen - the paste
  helper, a moved window's part, the list of windows - prove themselves to
  the service with a token, and on Linux any account on the computer can
  read every process's command line. Whoever read the paste helper's could
  take its place: see the names of files copied on the other computer, and
  stop pastes working. Found reading the code, never seen. The token now
  goes on the helper's standard input.
- **On Windows, one thing the desk agent could not do no longer stops it
  playing the input after it.** Found reading the code, never seen: an error
  in any one call ended its reader, and the keyboard and mouse driven from
  the other computer went dead with the agent still connected.
- **Ubuntu: its own keyboard typed nothing while another computer's mouse
  drove it.** With the laptop's mouse on the Ubuntu computer, its keyboard
  was taken along with its mouse, and its keys went nowhere; the laptop's
  keyboard worked. A keyboard is now taken only while its keys go to
  another computer. So in every version since 0.9.
- **The number pad typed nothing on the other computer**, either way: its
  keys were in no table and were dropped - as were Print Screen, Pause, the
  Menu key and F13-F24. They all go across now. A number-pad key types what
  its own keyboard's Num Lock says - digits, or Home, End and the arrows -
  whatever the other computer's Num Lock is, and Num Lock stays with its own
  keyboard: pressed with the pointer elsewhere, it no longer switches the
  other computer's.
- **A mouse's back and forward buttons did nothing on the other computer**,
  in every version: only the left, right and middle buttons went across.
  They act on the computer the pointer is on now, as in a browser.
- **`nishro-link --setup` stopped at once** with an error instead of asking
  its questions - a name clash inside the program. It runs again.
- **A key held while the pointer crossed could stay pressed** - Ctrl most
  noticeably: scrolling then zoomed the page until Ctrl was pressed again.
  Its release went to the computer the pointer had moved to. A key now
  belongs to the computer it was pressed on until it is let go; on Ubuntu,
  that keyboard follows the pointer once the keys held there are let go. A
  network stalled for a few seconds no longer loses a key's or a button's
  release either - only pointer positions, which the next one replaces.
- **A text copied on Windows sometimes never reached the other computer.**
  The program that copies it - a browser, say - can hold the clipboard for a
  moment after Ctrl+C; Nishro Link's look then came back "busy", which was
  taken for an empty clipboard, and the copy for one already dealt with. It
  is looked at again until it can be read.
- **Win+L from another computer's keyboard locks Windows.** Windows takes
  Win+L from no program - played, it did nothing - so Nishro Link now locks
  the screen the way Windows offers instead. It is the one combination on
  that list; every other one, Win, Ctrl, Shift and Alt with any key, is
  played exactly as pressed, and tests check that each arrives that way.
- **Groups of three or more: two devices joining at the same moment** - as
  when all of them reconnect after the hub restarts - could leave one
  ignoring the pointer until control changed hands, or the pointer unable to
  enter one device's screen until someone joined or left. Both come from
  how the hub took in two joins at once, and both are gone.
- **A moved browser no longer freezes when a window here covers it.** Chrome,
  Edge and the programs built on them (VS Code, Teams, Discord) stop drawing a
  window they work out is covered - hidden or not - so the window on the
  other computer froze the moment something was put over it at home. While
  it is away, a moved window is now kept above the others - invisible and
  click-through, so it is in nobody's way - and it comes home on top.
- **"The window is now on the other computer" is no longer said before it
  is.** The tray announced success the instant it was clicked, because
  asking is not arriving - on a hub the request has only asked the other
  computer to dial in. It now waits for the service to say the window
  really is over there, and says plainly when it is not.
- **The other computer's reason for refusing a window now reaches you.** It
  used to close the channel without a word, so all this computer could say
  was "[WinError 10038] An operation was attempted on something that is not
  a socket" - where the truth was something as simple as nobody being
  signed in over there. The reason crosses the link and reaches the
  notification and the log.
- **The pointer arrow is drawn as soon as the other computer's mouse moves
  it.** After a restart the pointer moved and clicked perfectly but no arrow
  was drawn until this computer's own mouse or touchpad was touched: Windows
  draws the arrow only once it has seen mouse input, and moving the pointer
  outright is not that. Nishro Link now gives the system real mouse input
  whenever driving begins, and puts the pointer back on the exact pixel.
- **The mouse wheel scrolls in a moved window.** It had only ever been
  proved against a window that logs the message, not one that acts on it: a
  hidden window is click-through, so the wheel went past it to whatever was
  behind.
- **A menu no longer complains if a key arrives just as it closes.** A menu
  dismisses itself when the focus leaves it - another window appearing is
  enough - and a key already on its way then landed on a menu that had gone.
- **Keys carry their scan code.** A program that reads the scan code to know
  which physical key was struck got zero from Nishro Link and could not
  tell. (Not enough for Avro Keyboard, which acts on no injected key at all
  - see the manual.)
- **After one computer slept, the other could stay disconnected for many
  minutes.** The two ping each other all the time, but nothing checked that
  the pings were answered: while a laptop slept, Windows kept the connection
  answering though Nishro Link itself was frozen, and the other computer
  noticed only when its system gave up on the connection - 16 minutes after
  the laptop woke, when it was seen. A link that carries nothing for 8
  seconds is now dropped and dialled again.
- **A link dropped after a stall left part of itself behind.** While a
  link stalls with the mouse moving - Wi-Fi gone, the other computer
  asleep - what waits to be sent fills its queue. The link dropped after
  that kept its sending thread, and everything queued, for as long as
  Nishro Link ran: one more each time. Dropping a link now ends it
  whole. Found by counting the threads the tests leave behind.
- **Windows: a console window flashed up on every Ctrl+C** (and on every paste
  that arrived). The clipboard was read by running PowerShell, from the
  background service's helper, which has no console of its own - so Windows
  gave it one, for a moment, each time. The clipboard is now read and written
  through Windows' own functions: no window, and microseconds instead of a
  fifth of a second.
- **Volume, mute, media and brightness keys** now follow the pointer like
  every other key. On Linux they come on a device of their own ("Consumer
  Control"), which was never read, so a keyboard's volume keys always acted on
  its own computer; and the Windows side knew no media keys at all, so a
  Windows keyboard's were lost while the pointer was elsewhere. A keyboard's
  volume dial follows the pointer too, every click of it. Power, sleep and
  wake keys always act on the computer they were pressed on, and the
  computer's own power-button devices are never taken. Windows has no
  brightness key to send, so there the built-in screen's brightness is set
  directly (external monitors don't take it).
- **The pointer was slow to start moving after a rest** when one computer's
  mouse drove another's screen over Wi-Fi. Only the computer being driven
  kept its Wi-Fi radio awake; the one driving dozed while its mouse was
  still, and its first movements waited for it to wake. Both ends keep it
  awake now, while the pointer is across (about 2.5 KB/s, only then).
- **The round trip shown on Windows** could only read 0 or 16 ms (or 31...),
  and 0 showed as no reading: it was timed with a clock that ticks every
  15.6 ms there. It is timed to the microsecond now.
- **Opening Nishro Link while its background service was stopped** ran a
  second engine in the window's own process, with this person's settings
  from before the service was installed. It now starts the service.
- **Sharing switched off on the hub could leave a device connected.** A
  device dials straight back when its link drops, and one that arrived
  while the hub was already accepting a connection was let in, linked to
  a computer whose sharing was off. The hub now refuses it ("sharing is
  off"), and it tries again later, as after any refusal - older 1.x
  devices included.
- **Linux: started from a terminal inside a snap** (Visual Studio Code
  installed as a snap, for one), Nishro Link could fail at once with a
  `symbol lookup error`: the snap's library and module paths leaked into it,
  and GTK loaded the snap's copies. The launcher now clears them first.
- **A moved window whose frame took more than 15 seconds to open came
  straight back**, as if its connection had dropped: the 20 seconds the
  frame is given were cut short by a timeout left over from connecting.
  That timeout was also what brought a window home from a computer that
  went to sleep or off the network - and it still does, now on purpose: 15
  seconds of nothing at all, and the log says so.
- **Building on Windows from source stopped before it could install
  PyInstaller** or `cryptography`, under Windows PowerShell 5.1 - the one
  Windows comes with. The script asked Python whether each was there, and
  the answer for a missing one, an error message, stopped the script.
  `build-windows.ps1` now installs what is missing, as it meant to.

### Security
- **On Windows, only the account signed in at the screen can use Nishro
  Link's controls** (and the Administrators). The handle the window finds
  the background service through was readable by every local account, and
  its token opens everything - the group's password included. It is now
  locked to SYSTEM, the Administrators and the signed-in account, and
  follows whoever signs in, out or switches user. Another account opening
  the window is told whose it is.

## [1.0.1] - 2026-09-29

### Fixed
- **Linux: the window did not open from the app menu** on a computer that
  had an old unpacked copy of the source in the home folder (`~/link`). The
  launcher ran `python3 -m`, which imports from the current directory first -
  and the app menu starts programs in the home folder - so the old copy ran
  instead, found the background service's lock taken, and exited with nothing
  on screen. It also explains a missing dock icon: that old copy did not name
  its window for the dock. The launcher now runs a script that sits beside the
  installed program, so only the installed program can run. CI checks it on
  every system, from a folder holding a stale `link`.
- The launcher never starts a second engine beside a running background
  service any more: if the service does not answer, it waits a few seconds,
  then says so, with what to do - instead of exiting silently.

## [1.0.0] - 2026-09-29

The first stable release. It speaks the same protocol as 0.15.x, so it also
works with those.

### Changed
- A simpler window: the navigation pane holds only the pages - Home, Devices,
  Arrangement, Activity, and Settings and Help at its foot. The status line,
  the version and the Hide and Quit buttons that were stacked under them said
  again what the page already says, and looked like the pages. **Find the
  pointer** and **Release input** are now on Home, in the Control card.

### Added
- A **user manual** with pictures of every screen and every step
  ([docs/manual.md](docs/manual.md)).
- **Design decisions**: why Nishro Link is built the way it is
  ([docs/design-decisions.md](docs/design-decisions.md)).

### Fixed
- A device's **Details** window flickered: it rebuilt itself about once a
  second, because an online device's round trip and "last seen" change all the
  time. Now it is built once, and only that line changes.

## [0.15.2] - 2026-09-28

Works with 0.15.0 and 0.15.1: the same protocol.

### Fixed
- Linux: a keyboard or mouse that appeared after Nishro Link started - a
  wireless one waking up, a Bluetooth one connecting after login, one plugged
  back in - was never read, so typing on it while the pointer was on another
  computer typed on this one instead. New devices are now picked up within two
  seconds.

## [0.15.1] - 2026-09-28

Works with 0.15.0: the same protocol.

### Changed
- Runs on **Python 3.8** and later (was 3.10), and with **cryptography 2.5**
  and later (was 3.4): the `.deb` now installs on **Ubuntu 20.04** and
  **Debian 11**. CI runs the whole test suite on both, with their own Python
  and libraries, and on Python 3.8 on Windows.

### Fixed
- On Python 3.8, a device renamed while it was switched off could never
  connect again: the hub's reply used a Python 3.9 feature and failed.
- Reconnecting to a hub that had just started could time out again and again
  on a slow or busy computer: it was given two seconds for a handshake in
  which the hub first works out its password key. Now eight, as when adding
  a device.

## [0.15.0] - 2026-09-28

The first public release.

### Security
- The link's encryption is now built on standard primitives from the
  `cryptography` library: an ephemeral **X25519** key exchange, keys from
  **HKDF-SHA256**, and **ChaCha20-Poly1305** for every frame - the ones
  WireGuard and TLS 1.3 use. It replaces a construction built from hash
  functions. Protocol version 8.
- Adding a device runs over the same encrypted exchange as every link, so the
  invitation - the group's hub, address and password - is never readable on
  the network. The password inside it is also sealed under the new device's
  own password, now with ChaCha20-Poly1305 too.

### Added
- Continuous integration: tests on Windows and Linux, lint, and a test that the
  `.deb` installs on Ubuntu 22.04, Ubuntu 24.04 and Debian 12.
- Releases are built by GitHub Actions from the tag, with `SHA256SUMS`.
- Documentation: installation, requirements, user guide, troubleshooting,
  security, FAQ.

### Removed
- *What takes control → A hotkey*. No hotkey was ever bound to it, so a
  computer set to it could not take control back with its own mouse. A saved
  setting reads as *A click*.

### Fixed
- *Open log folder* and the Activity page pointed at the wrong file when the
  window was attached to the background service.
- A connection reset in the middle of connecting (the other computer
  restarting, for instance) was logged as "link loop stopped" and retried at
  once, over and over, instead of waiting between attempts.
- Linux: a second copy could bind the discovery port beside the first, and
  both answered; and releasing the single-instance lock did not free its port
  while it was being watched.

## [0.14.0] - 2026-09-28
### Changed
- One navigation pane, as in Windows' own Settings: Home, Devices, Arrangement,
  Activity at the top; Settings and Help at its foot; Windows' own icons. The
  menu bar is gone - it offered most things twice.
- Help is a page: About (with *Copy details*), Get started, Keyboard shortcuts,
  Support.

## [0.13.1] - 2026-09-28
### Fixed
- Dialogs and menus open cleanly - no white flash, no empty frame, no jump.
- Menus open four times faster, and no longer take the focus from the window.

## [0.13.0] - 2026-09-28
### Added
- **Find the pointer**: shake the mouse and every screen darkens except a circle
  round the pointer, on whichever computer it is (GNOME's own ripple on
  Ubuntu). Also a button; can be turned off.
### Changed
- Much less lag on Wi-Fi: a computer being controlled keeps its radio awake,
  and mouse reports are batched.
### Fixed
- Control could jump back to a computer nobody had touched, right after a
  handover.

## [0.12.0] - 2026-09-27
### Added
- **Resizable screen boxes**: borders can be placed exactly; a box's size
  never changes the pointer's speed.
- **Copies of a machine**, for wrap-around: right off the last screen comes back
  in on the first.
- A new icon, drawn for every size.

## [0.11.1] - 2026-09-27
### Fixed
- The Windows setup no longer reports that the service did not start when it did.
- Ubuntu's dark theme is followed.

## [0.11.0] - 2026-09-27
### Added
- Light and dark themes that follow the computer's setting, and Windows
  11-style controls.
- A menu bar with Help and About (replaced in 0.14.0).

## [0.10.0] - 2026-09-27
### Added
- Encryption for every link (replaced by standard primitives in 0.15.0).
- Groups: add a device from either side, by name and a four-word password;
  rename, remove and set control rights of any device from any device.
- Runs as a system service on Windows and Linux: works at the login and lock
  screens.
- A setup wizard for Windows; a Debian package with an App Center page.

## [0.9.1] and [0.9.0] - 2026-09-26
Private betas.

[1.3.0]: https://github.com/nishro888/nishro-link/releases/tag/v1.3.0
[1.2.2]: https://github.com/nishro888/nishro-link/releases/tag/v1.2.2
[1.2.1]: https://github.com/nishro888/nishro-link/releases/tag/v1.2.1
[1.2.0]: https://github.com/nishro888/nishro-link/releases/tag/v1.2.0
[1.0.1]: https://github.com/nishro888/nishro-link/releases/tag/v1.0.1
[1.0.0]: https://github.com/nishro888/nishro-link/releases/tag/v1.0.0
[0.15.2]: https://github.com/nishro888/nishro-link/releases/tag/v0.15.2-beta
[0.15.1]: https://github.com/nishro888/nishro-link/releases/tag/v0.15.1-beta
[0.15.0]: https://github.com/nishro888/nishro-link/releases/tag/v0.15.0-beta
