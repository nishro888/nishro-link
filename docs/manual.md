# Nishro Link user manual

**Version 1.3** · for Windows 10/11 and Linux (Ubuntu, Debian and others)

Nishro Link lets one mouse and keyboard work several computers. Push the pointer
off the edge of one screen and it appears on the next computer's; type, and the
keys go to whichever screen the pointer is on; copy text on one computer and
paste it on another.

This manual covers every part of the program, step by step. The pictures show
the dark theme; the light theme has the same layout. The numbered amber circles
in the pictures match the numbered notes under them.

---

## Contents

1. [How it works, in one page](#1-how-it-works-in-one-page)
2. [What you need](#2-what-you-need)
3. [Installing on Windows](#3-installing-on-windows)
4. [Installing on Linux](#4-installing-on-linux)
5. [The window at a glance](#5-the-window-at-a-glance)
6. [Connecting your computers](#6-connecting-your-computers)
7. [Arranging your screens](#7-arranging-your-screens)
8. [Wrap-around: copies of a computer](#8-wrap-around-copies-of-a-computer)
9. [Everyday use](#9-everyday-use)
10. [The tray icon and the dock](#10-the-tray-icon-and-the-dock)
11. [Finding the pointer](#11-finding-the-pointer)
12. [Moving a window to the other computer](#12-moving-a-window-to-the-other-computer)
13. [Getting your computer back](#13-getting-your-computer-back)
14. [Managing devices](#14-managing-devices)
15. [Settings](#15-settings)
16. [Activity and logs](#16-activity-and-logs)
17. [Help and About](#17-help-and-about)
18. [Keyboard shortcuts](#18-keyboard-shortcuts)
19. [Updating and uninstalling](#19-updating-and-uninstalling)
20. [When something is wrong](#20-when-something-is-wrong)
21. [Glossary](#21-glossary)

---

## 1. How it works, in one page

**Every computer runs Nishro Link.** Computers that work together form a
**group**. You build a group by adding one computer to another, using a
four-word password that each computer shows, such as `tiger-lemon-coral-radio`.

**One computer is the hub.** The others connect to it, and it decides which
computer is in control at any moment, so two can never fight over the pointer.
That is all it does: the hub's mouse is no more important than any other.

**Whichever mouse you move takes control.** You never have to "switch" to a
computer: pick up its mouse and it drives. The others follow.

**The keyboard follows the pointer.** Keys always go to the computer whose
screen the pointer is on.

**Where the screens are is up to you.** On the Arrangement page you place the
computers' screens the way they stand on your desk. The pointer crosses from one
screen to the next wherever two screens touch.

```mermaid
flowchart LR
    subgraph desk [Your desk]
        L[Laptop<br/>the hub] <-- network --> D1[Desktop]
        L <-- network --> D2[Second desktop]
    end
```

Everything travels over your own local network, encrypted. Nothing goes to the
internet.

---

## 2. What you need

| | |
|---|---|
| **Windows** | Windows 10 or 11, 64-bit. Administrator rights, once, to install. |
| **Linux** | Ubuntu 20.04 or later, Debian 11 or later, or a distribution based on them (the `.deb` package). Other distributions: from source, with Python 3.8 or later. Wayland and X11 both work. |
| **Network** | All computers on the same local network. TCP and UDP port **8770** allowed. |
| **Versions** | The same **major version** on every computer: any 1.x works with any other 1.x. |

The full list, with what has been tested, is in [requirements](requirements.md).

---

## 3. Installing on Windows

1. Download **`NishroLink-Setup-1.3.0.exe`** from the
   [releases page](https://github.com/nishro888/nishro-link/releases/latest).
2. Run it. Windows asks once for permission to make changes; choose **Yes**.

   > **"Windows protected your PC"?** The installer is not code-signed yet, so
   > SmartScreen may warn about it. Choose **More info**, then **Run anyway**.

3. **Accept the licence** (it is the MIT licence: free to use, copy and change)
   and choose **Next**.

   ![The licence page](manual/setup-1-license.png)

4. **Choose where to install.** The usual place is right for almost everyone.

   ![Choosing the folder](manual/setup-2-folder.png)

5. **Choose whether to add a desktop shortcut.** Nishro Link is in the Start
   Menu either way.

   ![The desktop shortcut option](manual/setup-3-tasks.png)

6. **Choose Install.**

   ![Ready to install](manual/setup-4-ready.png)

7. At the end, leave **Open Nishro Link** ticked and choose **Finish**.

**What the setup did:**

- installed the program to `C:\Program Files\Nishro Link`;
- set up a **background service** that starts with Windows. This is what lets
  another computer's mouse and keyboard work at the lock and sign-in screens;
- allowed Nishro Link through **Windows Firewall** on private and domain networks;
- added the **tray icon** by the clock, which starts whenever anyone signs in
  ([§10](#10-the-tray-icon-and-the-dock));
- added Nishro Link to the Start Menu, and to **Settings → Apps** for
  uninstalling.

The window is only a window onto the background service. **Closing it does not
stop sharing**; open it again from the Start Menu whenever you need it.

More detail: [install-windows.md](install-windows.md).

---

## 4. Installing on Linux

### Ubuntu, Debian, Linux Mint, Pop!_OS and others

1. Download **`nishro-link_1.3.0_all.deb`** from the
   [releases page](https://github.com/nishro888/nishro-link/releases/latest).
2. Install it. Either double-click it (Ubuntu's App Center opens and installs
   it), or in a terminal:

   ```bash
   sudo apt install ./nishro-link_1.3.0_all.deb
   ```

3. **Log out and back in once.** Nishro Link reads the keyboard and mouse
   directly, so your account has just been added to the `input` group, and that
   takes effect at your next login.
4. Open **Nishro Link** from the app menu. Its icon also appears in the top
   bar ([§10](#10-the-tray-icon-and-the-dock)).

**If you installed from the App Center**, the package cannot tell who you are,
so the window asks instead:

![Keyboard and mouse access needed](manual/setup-banner.png)

1. Choose **Grant access**. Ubuntu asks for your password; type it in its
   dialog.

Then the banner says what is left:

![Log out and back in once](manual/setup-relogin.png)

Log out and back in once, and the banner goes away.

**If a firewall is on** (Ubuntu's `ufw` is off unless you turned it on):

```bash
sudo ufw allow 8770
```

### Other distributions

Fedora, Arch and others install from source, for your own user. See
[install-linux.md → Other distributions](install-linux.md#other-distributions).

---

## 5. The window at a glance

![The Home page](manual/home.png)

1. **Navigation.** The pages: **Home**, **Devices**, **Arrangement** and
   **Activity** at the top; **Settings** and **Help** at the foot, and under
   them **Quit** ([below](#quitting)).
2. **Where you are.** The page's name, and a line saying which computer this
   is, its role in the group, and how many devices are online.
3. **The status badge.** One word for the state of things:

   | Badge | Meaning |
   |---|---|
   | **Connected** | Linked to the group. |
   | **Ready** | On its own, waiting for a device to be added. |
   | **Waiting** | A hub whose devices are not connected yet. |
   | **Connecting** | Looking for its hub, or connecting to it. |
   | **Not connected** | Could not connect; the Devices page says why. |
   | **Paused** | Sharing is off on this computer. |
   | **Setup needed** | Linux: keyboard and mouse access is missing ([§4](#4-installing-on-linux)). |

4. **Sharing on / off.** Pauses everything on this computer without leaving
   the group ([§9](#9-everyday-use)).
5. **Control.** Which computer is in control right now: *You* when it is this
   one, and which screen the pointer is on. A name too long for the card ends
   in "…"; **Status** shows it whole.
6. **Find the pointer** and **Release input** ([§11](#11-finding-the-pointer),
   [§13](#13-getting-your-computer-back)), and under them **Game mode**
   ([§9](#games-game-mode)).
7. **Status.** Sharing, connection, encryption and control, each with a
   coloured dot. Hover over **ⓘ** for more. Under them, **Reconnect**, for
   when copy and paste or something else between the computers seems stuck
   ([§20](#20-when-something-is-wrong)).
8. **At a glance:** devices online; the **round trip** (how long a message takes
   to reach the other computer and back; a few milliseconds is normal); and
   where *your* mouse and keyboard are going.
9. **Arrangement preview.** A small copy of the arrangement. **Open →** goes to
   the Arrangement page.

**On a narrow window** the navigation folds to icons and **Status** moves under
**Control**; everything else stays reachable:

![A narrow window](manual/narrow.png)

**Closing the window** (✕) never stops sharing when Nishro Link runs as a
service, which is how the installers set it up. When it runs without the service
(from source), closing asks whether to stop sharing and quit.

With the window closed, the **tray icon** keeps the everyday controls to hand
([§10](#10-the-tray-icon-and-the-dock)).

### Quitting

**Quit**, at the foot of the navigation or in the tray icon's menu, stops
Nishro Link completely: sharing stops on this computer, also at the sign-in
screen, and the tray icon and the window close. Open Nishro Link to start it
all again; restarting the computer does too. (To stop sharing for a while
without quitting, turn **Sharing** off instead: [§9](#9-everyday-use).)

On Windows no permission is asked. On Linux, recent systems (Ubuntu 24.04,
Debian 12 and later) don't ask either; older ones ask for your password to stop
and to start it.

---

## 6. Connecting your computers

Every computer starts in a **group of one**. To put two computers together, you
add one to the other, from **either** computer.

### Step 1: find the other computer's password

On the computer you want to add, open **Devices**. Under **This device** you see
its name and its **password**:

![This device's name and password](manual/devices.png)

The password (callout **1**) is what you will type on the other computer. It is
four plain words, made up by Nishro Link. **Copy** (**2**) puts it on the
clipboard.

### Step 2: add it

On the **other** computer, open **Devices** and choose **+ Add a device**
(callout **5** above), or press **Ctrl+N**. The **Add a device** window lists
the computers it finds on your network:

![Devices found on the network](manual/add-list.png)

1. A computer found on the network, and what it is doing: **On its own** means
   it can be added.
2. **Add** starts adding it. A computer already in your group says **In this
   group** and has no button.
3. **Search again** looks once more, for example after starting Nishro Link on
   the other computer.
4. **Not listed?** Type the computer's name and choose **Next**. Turn on
   **Advanced** to type its network address as well, if searching is blocked on
   your network.
5. **Pair from the other device.** This computer's own name and password, for
   doing it the other way round.

### Step 3: type the password

![Typing the password](manual/add-password.png)

1. Type the password **shown on the other computer**. Capitals, spaces and
   dashes don't matter.
2. The steps it will go through.
3. Choose **Add** (or press **Enter**).

The window follows each step as it happens:

![Checking the password](manual/add-progress.png)

### Step 4: done

![Connected](manual/add-done.png)

1. **Arrange →** takes you straight to the Arrangement page ([§7](#7-arranging-your-screens)).
   **Done** closes the window.

To add a third computer, do the same from **any** computer already in the group.

### If it doesn't work

The window says what went wrong and what to do. For example:

![Wrong password](manual/add-wrong.png)

1. What happened, and what to do about it. Correct the password and choose
   **Try again**.

| Message | What to do |
|---|---|
| **Wrong password** | Type the password shown on the *other* computer's Devices page. |
| ***name* not found** | Open Nishro Link on it. If it is open, its firewall may block UDP 8770. |
| **Can't reach *name*** | Its firewall may be blocking TCP 8770. |
| ***name* has its own group** | It is the hub of other devices. Add this computer to *its* group instead: the window offers **Join its group**. |
| **Sharing is off on *name*** | Turn sharing on there, then **Try again**. |
| **Version mismatch** | Install the same major version on both. |
| **Name already in use** | Rename one of the two computers ([§14](#14-managing-devices)). |

### Joining a group instead

If the computer you found already belongs to a group, the list offers
**Join its group** or **Join that group** instead of **Add**. Joining moves
*this* computer into that group; type the password shown on the computer you
chose. A computer that has devices of its own cannot join another group, because
its devices would be left behind.

---

## 7. Arranging your screens

Open **Arrangement**. Every computer is drawn as its real monitors; this
computer's are blue, the others' green, and computers that are offline grey.

![The Arrangement page](manual/arrange.png)

1. **In a row** / **In a column** lay everything out tidily at once.
2. **Add copy**, **Aspect ratio**, **Actual size**: act on the selected screen
   ([§7 Resizing](#resizing-where-the-borders-meet) and
   [§8](#8-wrap-around-copies-of-a-computer)). Each is lit only when it applies.
3. **Undo** takes back the last change (also **Ctrl+Z**).
4. **The selected screen**, with its eight handles.
5. **A bright line: the pointer crosses here.** Wherever two computers' screens
   touch, the pointer can go from one to the other.
6. **A copy** of a computer (dotted), for wrap-around ([§8](#8-wrap-around-copies-of-a-computer)).
7. **In words:** the selected screen, and where the pointer crosses from it.
8. The key to the picture, and what the mouse and keys do here.

### Moving a screen

- **Drag** a computer's screens to where they are on your desk. It snaps to its
  neighbours' edges and corners.
- Or select it and use the **arrow keys**; hold **Shift** for bigger steps.

**A change applies on every computer the moment you let go.** There is no Save.
If you didn't mean it, **Undo**.

### Resizing: where the borders meet

A screen's box can be resized by its handles:

![A selected screen and its handles](manual/arrange-resize.png)

1. Drag a **corner** or **edge** handle.

Resizing changes **only where the borders meet**, never how far or how fast the
pointer moves on each screen. Use it, for example, so a small laptop screen
meets a large monitor along its whole edge.

- **Aspect ratio** puts a resized box back to the computer's own proportions.
- **Actual size** puts it back to its real size.

### Right-click for everything

![The menu on a screen](manual/arrange-menu.png)

1. Right-click a screen: add a copy of it, remove a copy, go back to the aspect
   ratio or the actual size.

### When something is wrong, it says so

![A screen that touches nothing](manual/arrange-problem.png)

1. A screen that touches no other screen: the pointer could never reach it.
2. The problem, in words. Drag it against another screen and the message goes.

### Monitors plugged in or out

Noticed within seconds; the arrangement updates on every computer, and the
pointer uses the new size at once. On Linux, Nishro Link watches for a
monitor plugged in, unplugged, turned on or off, and for a change saved in
GNOME's Settings. A change made some other way - a command, or another
desktop's settings - can take up to half a minute to be noticed (a minute
in Lite).

---

## 8. Wrap-around: copies of a computer

A **copy** is a second box for the same computer. When the pointer enters the
copy, it arrives on the computer itself, as if through that edge.

**Example:** laptop and desktop side by side. You want to go right off the
desktop and come back onto the laptop's left side:

1. On **Arrangement**, select the **laptop**.
2. Choose **Add copy** (or right-click → **Add a copy of laptop**). The copy
   appears, dotted, clear of everything.
3. Drag the copy against the **right** edge of the desktop. A bright line shows
   the new crossing.

Now pushing right off the desktop brings the pointer back in on the laptop's
left edge. In the picture in [§7](#7-arranging-your-screens), callout **6** is
exactly this.

- A copy is always the whole computer, all its monitors.
- Copies can be moved and resized like any box, up to eight per computer.
- To remove one, select it and press **Delete**, or right-click → **Remove this
  copy**.

---

## 9. Everyday use

**Moving across.** Push the pointer off the edge of a screen across a bright
line, and it appears on the next computer. On a Linux laptop this takes a
mouse: Nishro Link does not read a touchpad there yet, so the touchpad moves
the laptop's own pointer only ([requirements](requirements.md#linux)).

**Buttons.** The left, right and middle buttons, the wheel, and a mouse's
back and forward side buttons all act on the computer the pointer is on.

**Taking control.** Just move the other computer's mouse. With **Settings →
What takes control → A click** it takes a click instead; useful if a mouse gets
bumped ([§15](#15-settings)). On a Linux laptop, moving on the touchpad does
not take control; its mouse does, or pressing the touchpad down to click.

**Typing.** Keys go to the computer whose screen the pointer is on. Letters
follow that computer's keyboard layout, as if the keyboard were plugged into it.
So do the volume, mute and media keys, a keyboard's volume dial, and
brightness: they act on the computer the pointer is on. Power, sleep and wake
keys always act on the computer the keyboard is plugged into. (On Windows, brightness
changes the built-in screen only; a laptop's own Fn brightness keys are
handled by its hardware and always act on the laptop.) Win+L locks the
computer the pointer is on, and every combination of Win, Ctrl, Shift and
Alt with another key works there as on its own keyboard. A key you are
holding when the pointer crosses - Ctrl, say - stays with the computer you
pressed it on until you let it go; press it again on the other one. On
Ubuntu, that keyboard follows the pointer once you let go of the keys held
there. The keyboard of a computer that another computer's mouse is driving
still types on its own screen.

**The number pad** types what its own keyboard's **Num Lock** says, on
whichever computer the pointer is: with that keyboard's Num Lock on, digits;
off, Home, End and the arrows. The other computer's Num Lock makes no
difference, and **Num Lock itself stays with its keyboard**: pressed with the
pointer on another computer, it switches the Num Lock of the computer the
keyboard is plugged into, the one its light shows. Print Screen, Pause, the
Menu key and F13-F24 go across like every other key.

**Caps Lock is one for all the computers.** Switch it on or off on one -
with its own keyboard, or with another's while the pointer is there - and it
switches on every computer connected, so letters come out the same wherever
the pointer goes. A computer that joins takes the others' Caps Lock; one
switched while its connection was down tells the others when it is back. A
computer with **Can be controlled** switched off keeps its own, and one with
**Can control other devices** switched off changes only its own
([§14](#details)). Every computer needs 1.2.0 for this; an older one keeps
its own Caps Lock. Where Caps Lock has been made another key in the keyboard
settings (Ctrl or Escape, say), Nishro Link's first press there acts as that
key; it sees that Caps Lock did not change, and presses it there no more.

**Copy and paste.** Copy text or an image (a screenshot, a photo, an image
from a web page) on one computer, move to another, paste. Images up to 16 MB.

Nothing travels until you paste. When you copy, the other computers only
learn that there is something to paste, and of what kind; the paste brings
it from the computer you copied on. So the other computers offer to paste
only what you copied, as one computer does: copy text, and a folder there
offers no **Paste**. A copy from another computer is not kept in Windows'
clipboard history (**Win+V**), which would otherwise bring each copy at
once. The computer you copied on has to be connected when you paste.

On Ubuntu, text and images still come as soon as they are copied, as they
always have. GNOME itself reads every copy the moment it is made, so that
it can still be pasted after the program it was copied in has closed.
Nishro Link cannot change that without stopping your programs from
pasting.

Files and folders too: copy them in Explorer or Files, move to the other
computer, and paste them where you want them - in a folder, or in a program
that takes pasted files. On Windows nothing travels until you paste: the
paste fetches them from the other computer, and Explorer shows its usual
progress while they come. On Ubuntu too: until you paste, Files shows
what was copied without anything coming, and the paste waits while they
come, as for a slow disk. Paste again somewhere else and
they come at once, from the first paste. No notification says they have
come: the paste shows it, and so does the sign by the pointer. Up to 2 GB a
copy. In a group of three or more, files go to and from the hub, not yet
between two other devices.

What a paste gets is the files as they are when you paste, as in Explorer
and Files: change a file after copying it, and the paste brings the
changed one; delete one from a copied folder, and the folder comes
without it. A file you copied that is gone by then, or one another
program holds open and will not share (a mail program's data file, say),
is left out, and the rest still come; the tray icon names what was left
out and why.

**How far a paste has come.** On Windows, Explorer shows it in its own
window, and its **Cancel** stops the paste on both computers: the other one
stops sending. On Ubuntu, a paste from another computer that takes more than a
second opens a small Nishro Link window: what is coming and from which
computer, a bar, how much of how much, and the time left. **Cancel** - or
the window's close button, or Esc - stops the paste: the other computer
stops sending, the file that was half-pasted is removed, and the files that
had finished stay where you pasted them. Files then says it could not copy
the file; close its message with **Cancel**. To start again, paste again.
(Files' own progress - the round button at the bottom left of its window -
moves file by file through a folder, but not within one file, which it
copies in one go.)

**Signs by the pointer.** A small sign by the arrow says that a copy, a cut
or a paste has worked, for about a second:

- **Copied** or **Cut**, a moment after **Ctrl+C** or **Ctrl+X** (and
  **Ctrl+Insert**, **Shift+Delete**), once the clipboard has really changed.
  Nothing changed, no sign: Ctrl+C in a terminal stops a program and copies
  nothing.
- **Pasted from aio**, at **Ctrl+V** or **Shift+Insert**, when what you paste
  was copied on that computer. A paste of something copied on the same
  computer has no sign.
- Files from another computer say **Pasted from aio** once they have all
  arrived, or **Not pasted** if they could not come. A paste you cancel
  has no sign.

It shows on the screen the pointer is on, whichever keyboard you typed on,
and only while the computers are connected. On Linux it goes where Nishro
Link has worked out the pointer to be, from the mouse: after the pointer was
moved with a touchpad or a pen, it can show away from it until the pointer
next goes to another computer or against an edge of the screen. To start
from where the pointer really is, Nishro Link puts it near the bottom right
of the main screen - where Ubuntu puts it when you log in - a moment after
it starts and each time someone logs in; after an update, you see it jump
there once. It follows the keys: a copy
from a menu has no sign. On Ubuntu, copying exactly the same thing again
has none either - nothing there says it was copied again. Switch it off in
**Settings → Developer options**.

**Where the keyboard went.** With **Settings → Developer options →
Keyboard sign** switched on (it is off as it comes), each time the pointer
comes to another computer - over an edge, by that computer's own mouse, or
brought home when a connection drops - a sign by the arrow there says
**Keyboard → aio** for about a second: what you type now goes to that
computer. Moving about on one computer says nothing. Its switch is its
own: Copied and Pasted stay either way.

**Dragging files across.** Drag files or folders out of Explorer or Files,
over the edge of the screen onto the other computer, and let go anywhere
there: they are copied into **Desktop → Nishro Link Files** on that
computer. It works with either computer's mouse. While you drag, that
computer shows the files following its pointer, as its own drags look:
their icons, how many, and where they will go. The picture goes the moment
you let go. Nothing is taken away from where you dragged them. Dragging
from Ubuntu, the pointer stops at the edge for a moment before it crosses,
while Nishro Link gets ready to catch the drop over there.

Changed your mind? Bring the files back to their own screen and drop them
there, or press **Esc** on either keyboard while you still hold the
button: the drag stops, and nothing is copied. If a drag ever stays stuck to
the pointer, press **Esc** too.

Dragging can be switched off, and is in Lite mode
([§15](#15-settings)). The pointer then stays on that computer while you
hold the left button - selecting text or moving a window as well, since
nothing can tell those from a drag of files. Let go, and it crosses as usual.
Files dragged **to** that computer still arrive, without the picture, and
copying and pasting files works as always.

The tray icon says when files have arrived, or why they did not; a copy of
20 MB or more also says when it starts, and the icon's tooltip shows how far
it has got.

**At the lock and sign-in screens.** Because Nishro Link runs as a service from
boot, you can use another computer's mouse and keyboard to sign in.

**Pausing.** Turn the **Sharing** switch off, top right, or untick **Sharing**
in the tray icon's menu. Everything stops on this computer, and the others
treat it as away. Turn it back on to carry on; the group is kept.

![Sharing is off](manual/sharing-off.png)

### Games: game mode

A game that turns its view with the mouse - and a game in a web browser that
takes over the pointer - reads the mouse's own movements, not where the
arrow is on the screen. Another computer's mouse only places the arrow, so
on its own such a game sees nothing from it. **Game mode** fixes that:

- **Switch it on** with **Game mode** on Home, **Game mode** in the tray
  icon's menu, or **Ctrl+Alt+G** (the left Alt) on any keyboard. A sign by
  the pointer says **Game mode on** or **Game mode off** for a moment.
- **While a game holds the pointer**, the mouse's movements go to it as
  movements, and the edges of the screen stop leading to the next computer,
  so turning round in a game never takes the pointer away. When the game
  lets go - its menu, or **Esc** in a browser - the pointer is where the
  game left it, and the edges work again.
- **One switch for all the computers connected**, like Caps Lock. It is off
  each time Nishro Link starts. Switched on, Nishro Link also runs ahead of
  other programs, so the mouse and keyboard are not kept waiting, and
  shaking the mouse does not look for the pointer.
- **On Linux, the switch decides.** Linux does not let Nishro Link see
  when a game takes the pointer, so in game mode a Linux screen holds the
  pointer the whole time it is there: the mouse's movements go as
  movements, and the edges wait until you switch game mode off. Then the
  pointer comes back to where it was when the hold began. Both Ctrl keys
  together still give each computer its own mouse and keyboard back.
- The computer with the game and the one whose mouse you use both need
  1.3.0; with an older one, the mouse works as before.

---

## 10. The tray icon and the dock

The everyday controls, without opening the window. Nishro Link keeps an icon in
the **notification area** on Windows (by the clock, or under its **^** arrow)
and in the **top bar** on Ubuntu. It starts whenever you sign in. (It comes
with the Windows setup and the `.deb`. Run from source, the window has the same
controls.)

![The tray menu](manual/tray-menu.png)

1. **The state**, in words: connected and how many devices are online, sharing
   off, waiting for the other devices, or setup needed.
2. **Sharing.** Untick to pause sharing, tick to carry on: the same as the
   switch on Home ([§9](#9-everyday-use)).
3. **Release input** ([§13](#13-getting-your-computer-back)). Under it,
   **Reconnect** ([§20](#20-when-something-is-wrong)).
4. **Lite mode:** tick it for Lite, untick it for Full ([§15](#15-settings)).
   Under it, **Game mode**: tick it for games ([§9](#games-game-mode)).
5. **Devices:** every device in the group, and whether it is online
   (● online, ○ offline). **Add a device…** opens the window at adding one
   ([§6](#6-connecting-your-computers)).
6. **Open Nishro Link** opens the window.
7. **Hide this icon** removes the icon until you next sign in or open the
   window. Sharing carries on.
8. **Quit Nishro Link** stops it completely ([§5](#quitting)).

**The icon shows the state** at a glance:

![The icon's three states](manual/tray-states.png)

- **Blue:** connected, or ready for a device to be added.
- **Grey:** sharing is off on this computer.
- **An amber dot:** something needs you: not connected to the others, setup
  needed (Linux), or the background service is not running. Hover over the
  icon, or open its menu, to see which.

**Notifications.** When a device connects or drops out, a notification says
so. Turn them off with **Settings → Notify when a device connects or drops**
([§15](#15-settings)).

**On Windows**, click the icon to open the window, and right-click it for the
menu. To keep it in view, drag it from under the **^** arrow on to the taskbar.

**On Linux**, click the icon for the menu. Ubuntu and KDE Plasma show tray
icons as they come, as do most other desktops. Plain GNOME (Debian, Fedora)
needs the **AppIndicator and KStatusNotifierItem Support** extension, from the
`gnome-shell-extension-appindicator` package.

### The dock's right-click menu (Linux)

Right-click **Nishro Link** in the dock or the app grid:

| Choice | Does |
|---|---|
| **Release input** | Gives every computer back its own mouse and keyboard. |
| **Pause sharing** / **Resume sharing** | Turns sharing off or on. |

These work with or without a tray icon.

---

## 11. Finding the pointer

Lost the pointer among several screens?

**Shake the mouse**: a few quick movements left and right. Every screen darkens
except a circle round the pointer, **on whichever computer it is**:

![Find the pointer](manual/spotlight.png)

- **Find the pointer**, on Home, does the same.
- **On Ubuntu and other GNOME desktops**, GNOME's own ripple round the pointer
  is shown instead of the circle. Other Linux desktops don't show anything yet.
- Don't want it? Turn off **Settings → Shake the mouse to find the pointer**.

---

## 12. Moving a window to the other computer

**New, and off until you switch it on.** A program keeps running on its own
computer; its window appears on the other one, live, and the mouse and
keyboard you use over there drive it. It is the window that moves, not the
program - which is why a Windows program can appear on a Linux screen at all.

### Switching it on

**Settings → Developer options → Move windows between computers**, on *both*
computers. Until both have it on, nothing moves. It is off to begin with
because a moved window's pictures, and everything you type into it, travel to
the other computer - encrypted, like everything else on the link, but it
should still be your choice. Full and Lite mode each have this switch
([§15](#15-settings)); in Lite, one window moves at a time, and its picture
updates up to 10 times a second.

### Moving one

- **The tray icon → Move the current window to**, then the computer. The
  menu names the window it means just above - *"In front: report.txt -
  Notepad"* - so there is no doubt which one is about to go.
- Or **Win+Shift+Left/Right**, the same keys Windows uses to throw a window
  at the next monitor - carried on past the last one, onto the next computer.

The window disappears from the computer it belongs to and appears on the
other, with that computer's own title bar, saying where it came from:
**"Notepad - from laptop"**. Move it, resize it, maximize it, type in it, as
you would any window there.

### Bringing it back

- **The window in front: the tray icon → Send back to laptop.** Click the
  window first, then the tray; the menu names it - *"In front: Notepad -
  from laptop"* - and back always means to the computer it belongs to.
- **Any one of them, by name: the tray icon → Bring one back**, on either
  computer - the windows shown here, and your own shown somewhere else.
- **All of them: the tray icon → Bring windows home**.
- Or **Win+Shift+** the arrow back towards its own computer.
- It comes back on top of your other windows, where you can see it.

- It also comes back by itself if anything goes wrong: the network drops,
  either computer's Nishro Link stops or restarts, the other computer locks,
  or you switch the feature off. **A window is never left invisible** - even
  if Nishro Link is killed outright, it puts the window back the next time it
  starts.

**The window's close button (×) closes the program's window**, exactly as that
button would on its own computer - so the program may ask whether to save
first. To get the window *back* without closing anything, use one of the ways
above.

### If it does not go

Nishro Link waits to see the window appear on the other computer before it
says anything, so **"report.txt is now on aio" means it really is there**.
If it could not go you are told that instead, with the other computer's own
reason where it gave one - *"nobody is signed in on aio, so there is no
screen"* is the common one. The **Activity** page on either computer has
more.

### What to expect

- **Up to four windows** away at once.
- **Typing and clicking feel immediate.** Smooth video does not: the window
  updates up to twenty-five times a second, a busy one such as a video
  included, and less for a very large window on a slower computer or
  network.
- **Most programs work**, browsers and editors included. A **game**, or
  anything that reads the mouse and keyboard straight from the hardware, will
  not respond in a moved window.
- **Some windows cannot move**, and Nishro Link says which and why: a
  minimized one (it stops drawing altogether), a toolbar or panel, anything
  belonging to Windows itself, and Nishro Link's own windows.

### From a Linux computer

On Ubuntu, GNOME does not let one program see which window is in front, or
hide another's window, so it works a little differently:

1. **The tray icon → Show a window on**, then the computer.
2. **GNOME asks which window**, in a dialog of its own: choose the window,
   and allow it to be used from the other computer. Cancel, and nothing is
   shared - the tray says so. It asks every time: on GNOME that dialog is
   the only way any program may be given another program's window.
3. The window appears on the other computer - **and stays on its own screen
   as well**.

Over there you use it as you would at home, with three differences that come
from GNOME's rules:

- **Clicks are real clicks on the Ubuntu screen**, so they reach the window
  only where nothing covers it there.
- **Keys go to whichever window has the focus on the Ubuntu screen** - click
  into the window first.
- **It keeps its own size**, and closing it over there stops showing it - it
  does not close the program.

To stop showing it: close it on the other computer, or **the tray icon →
Bring windows home**.

---

## 13. Getting your computer back

Nishro Link gives every computer back its own mouse and keyboard whenever
anything is in doubt: when a connection drops, a device leaves, or the program
stops. You can also do it yourself at any time:

- press **both Ctrl keys** together, on any computer; or
- choose **Release input**, on Home or in the tray icon's menu.

---

## 14. Managing devices

Everything about the group is on **Devices**:

![The Devices page](manual/devices.png)

1. **This device's name and password**, what another computer types to add it.
2. **Copy** the password.
3. **New password** (on the hub): makes a new password for the whole group.
   Devices connected now receive it automatically; any that are switched off
   ask for it when they return.
4. **Rename** or see **Details** of this device.
5. **+ Add a device** ([§6](#6-connecting-your-computers)).
6. **The devices in the group**, each with **Details**, **Rename** and
   **Remove**. Online ones show their round trip and network address; offline
   ones when they were last seen.
7. **Nearby:** computers found on the network that are not in the group, with
   what can be done (**Add**, **Join its group**). **Refresh** searches again.

**Right-click** a device for the same actions:

![The menu on a device](manual/device-menu.png)

1. **Details…**, **Rename…**, **Control rights…**, **Remove from the group…**.
   An action that isn't possible right now is greyed out: control rights need
   the device to be online, for example.

### Details

![A device's details](manual/details.png)

1. The device, and whether it is online (with its round trip) or when it was
   last seen.
2. **Rename** it.
3. Its displays, network address, version, when it joined, and its device ID.
4. **Control rights:**
   - **Can control other devices:** off, and its mouse and keyboard stay its
     own.
   - **Can be controlled:** off, and no other computer's input reaches it. It
     becomes a wall the pointer stops at.
5. **Remove from the group** (asks first).

### Renaming

![Renaming a device](manual/details-rename.png)

1. Type the new name and press **Enter**. It applies at once on every computer,
   without restarting. A device that is off takes its new name when it next
   connects.

### Removing and leaving

- **Remove from the group** makes the device a group of one again, with a new
  password of its own. The hub then refuses it until it is added again on
  purpose. It still knows the group's password, though: if you no longer trust
  whoever has it, also make a **New password**.
- A member can **Leave this group** from its own Devices page.

### When this device's password stopped working

If the hub's password was changed while this computer was off, its Devices page
says the hub rejected its password, with an **Update password** button. Choose
it and type the group's new password.

---

## 15. Settings

![Settings, top](manual/settings-top.png)

1. **This device:**
   - **Device name:** how the other computers see it.
   - **Port:** 8770 unless something else on the computer uses it. If you
     change it, change it on every computer in the group.
2. **Control:**
   - **What takes control:** **Moving the mouse** (a small deliberate movement)
     or **A click**.
   - **Can control other devices** / **Can be controlled:** this computer's
     rights ([§14](#details)).
   - **Shake the mouse to find the pointer** ([§11](#11-finding-the-pointer)).
   - **Notify when a device connects or drops:** the tray icon's
     notifications ([§10](#10-the-tray-icon-and-the-dock)).
   - **Type Bangla from other keyboards (Avro, F12):** where Avro Keyboard
     runs, F12 on another computer's keyboard switches Bangla on and off
     ([§20](#20-when-something-is-wrong)).

![Settings, middle](manual/settings-middle.png)

1. **Performance: Full or Lite.** Lite is for computers with little memory,
   8 GB or less. Each computer has its own mode, and they work together
   whichever each one is in. It changes at once, stays after a restart or an
   update, and never changes by itself. Going to Lite, windows on another
   screen come home, and a drag you are making ends first.
2. **Startup.** Installed with the setup or the `.deb`, Nishro Link **starts
   with the computer**, before anyone signs in, and this card says so. Run from
   source, it offers **Start at login** instead.
3. **Appearance:** **System** follows the computer's own light or dark setting;
   **Light** and **Dark** choose one.

![Settings, bottom](manual/settings-bottom.png)

1. **Security:** the **group password**, on the hub. Leave it empty to keep the
   current one. On other devices this is set by the hub.
2. **Developer options:** see below.
3. **Save** applies the name, port, password and control choices. Everything
   else applies as soon as you change it.

**Developer options** has a switch for each feature that costs something.
**Each mode has its own**: the card says whose you are changing, and what you
change in one stays out of the other.

| | Full | Lite | What it costs |
|---|---|---|---|
| **Move windows between computers** ([§12](#12-moving-a-window-to-the-other-computer)) | off | off | The most, while a window is moved. |
| **Drag files to another computer** ([§9](#9-everyday-use)) | on | off | Keeps a small helper running all the time. On Windows it runs anyway while another computer is connected, to hold what was copied there. |
| **Copy images** | on | on | About 60 MB for a moment, for a 4K screenshot. |
| **Signs by the pointer** ([§9](#9-everyday-use)) | on | on (Windows), off (Linux) | Nothing worth counting on Windows; on Linux it keeps the small helper running. |
| **Keyboard sign** ([§9](#9-everyday-use)) | off | off | The same as the signs by the pointer. |

Those are the switches as they come. Always on, in both modes: the mouse and
keyboard, and copying and pasting text and files. With **Copy images** off,
images copied on this computer are not sent, and images copied on the others
are not fetched. On Linux, Lite asks for the monitors less often: every 15
seconds instead of every 3 while they are changing, and once a minute
instead of twice otherwise.

---

## 16. Activity and logs

![The Activity page](manual/activity.png)

Everything Nishro Link has done recently, newest last: devices connecting and
leaving (green), connections lost (amber), refusals such as a wrong password
(red), and every change of control.

1. **Open the log folder** shows the full log file.

| | Log file |
|---|---|
| **Windows** | `C:\ProgramData\NishroLink\link.log` |
| **Linux** | `/var/log/nishro-link/link.log` (or `journalctl -u nishro-link`) |

The log records device names, addresses and events. It never records passwords
or what you type.

---

## 17. Help and About

![Help](manual/help.png)

- **About:** the version, this device's name and ID, how it runs (**Background
  service** or **App**), the group and each device's version, the system and
  the protocol.
- **Copy details** (**1**) copies all of that in one go, which is exactly what a
  bug report needs. It holds no passwords.

![Help, lower down](manual/help-lower.png)

- **Get started:** the four steps, and a reminder that both Ctrl keys give you
  your mouse back.
- **Keyboard shortcuts** ([§18](#18-keyboard-shortcuts)).
- **Support:** the documentation, reporting a problem, downloads, and the log
  folder.

---

## 18. Keyboard shortcuts

| Keys | Does |
|---|---|
| **Both Ctrl keys** | Release input, on every computer |
| **Shake the mouse** | Find the pointer |
| **Ctrl+Alt+G** (the left Alt) | Game mode on or off, on every computer ([§9](#games-game-mode)) |
| **Ctrl+1 … Ctrl+6** | Go to a page (Home, Devices, Arrangement, Activity, Settings, Help) |
| **Ctrl+N** | Add a device |
| **Arrow keys** | Move the selected screen (hold **Shift** for more) |
| **Delete** | Remove the selected copy |
| **Ctrl+Z** | Undo an arrangement change |
| **F1** | Help |
| **Ctrl+Q** | Close the window |

**From a command line, or a shortcut of your own**, the everyday controls:

| Command | Does |
|---|---|
| `nishro-link --sharing off` | Pauses sharing (`on` carries on; `toggle` switches) |
| `nishro-link --find-pointer` | Find the pointer |
| `nishro-link --release-input` | Release input |

On Windows the program is `C:\Program Files\Nishro Link\NishroLink.exe`. To
put one on a key, add it as a custom shortcut in your desktop's keyboard
settings.

---

## 19. Updating and uninstalling

**Updating.** Install the new version the same way as the first time: run the new
setup on Windows, install the new `.deb` on Linux. Your devices and arrangement
are kept. Every 1.x version works with every other 1.x, so the computers don't
all have to be updated at once.

On Windows the setup puts back its own firewall rule, which is for private
networks. If you had let Nishro Link through on a public network in
Windows' own *allow access* question, that goes: on such a network the
window then shows the public network banner ([§20](#20-when-something-is-wrong)).

**Uninstalling on Windows.** **Settings → Apps → Nishro Link → Uninstall.** It
asks whether to remove your settings and pairing too: **No** keeps them for a
later reinstall.

**Uninstalling on Linux.**

```bash
sudo apt remove nishro-link     # keeps the settings
sudo apt purge nishro-link      # removes the settings and the log too
```

---

## 20. When something is wrong

**The window shows a red banner: "Windows Firewall is blocking Nishro Link".**
Windows added a rule blocking it, usually after its own "allow access" question
was dismissed.

![The firewall banner](manual/firewall-banner.png)

1. Choose **Allow**, then **Yes** in Windows' permission prompt.

**The window shows a red banner: "… is a public network".** Windows calls
the network this computer is on Public, and its firewall then keeps every
other device out. Nishro Link is allowed on private networks only: a café's
Wi-Fi is exactly where a computer should not answer strangers. It happens
when a laptop joins a network it has never seen before - even the same
router's other band (2.4 GHz rather than 5 GHz) - and after an update on a
network where Windows' own question had let Nishro Link through
([§19](#19-updating-and-uninstalling)).

![The public network banner](manual/network-banner.png)

1. If it is your own home or work network, choose **Make it private**, then
   **Yes** in Windows' permission prompt. If it isn't, use a network that is.

**Devices do not find each other.** Check, in order:

1. Both are on the same network.
2. Sharing is on on both.
3. Windows: the network is set to **Private**: the window says so if it
   isn't (above).
4. Linux with a firewall: `sudo ufw allow 8770`.
5. The network lets devices see each other. Guest Wi-Fi, "client isolation" and
   some VPNs don't.

**The pointer lags.** Almost always Wi-Fi: its power saving, or a weak signal.
Nishro Link keeps both computers' radios awake while the pointer is across, but
it cannot do everything. Use 5 GHz Wi-Fi or a cable if you can; on a computer
that is always plugged in, turn its Wi-Fi power saving off. The round trip on
Home shows how quick the link is: a few milliseconds is good.

**A key seems stuck.** Press both Ctrl keys.

**Copy and paste between the computers stopped working, or something else
seems stuck.** Choose **Reconnect**: on Home, under **Status**, or in the tray
icon's menu, on either computer. Both computers drop their link and connect
again within a few seconds, and both start their clipboard fresh, as if
Nishro Link had been restarted on each - but nothing else stops, and the
arrangement and the settings stay as they are. Then copy and paste again.
A computer with an older version (1.3 or before) only sees its link drop,
and connects again; its own clipboard is not started fresh.

**There is no tray icon.** On Windows, look under the **^** arrow by the
clock; if it isn't there, open Nishro Link once and the icon comes back. On
plain GNOME, add the AppIndicator extension
([§10](#10-the-tray-icon-and-the-dock)); meanwhile the dock's right-click menu
has the same controls.

**A keyboard or mouse plugged in later doesn't work across (Linux).** It is
picked up within two seconds. If not, restart Nishro Link on that computer.

**Typing Bangla from the other computer's keyboard (Avro Keyboard).** Where
Avro Keyboard is running, **F12 on the other computer's keyboard switches
Bangla on and off**, and the letters come out exactly as Avro would type
them - *"ami banglay gan gai"* becomes আমি বাংলায় গান গাই. Nothing pops up
when you switch; while Bangla is on, the tray icon's tooltip says so.

Avro itself cannot do this, and it is worth knowing why. It works by
watching every key, swallowing it, and typing Bangla in its place - so it
ignores any key that did not come from real hardware, or it would read its
own output back. Every key Nishro Link sends is marked as coming from a
program, and Windows offers no way not to. So for keys from another
computer, Nishro Link does Avro's job itself: it uses Avro's own rules, and
types the result as characters, which nothing can ignore.

Good to know:

- **It is only for the other computer's keyboard.** This computer's own
  keyboard is Avro's, as always, and its own F12 switches Avro's own
  language. The two are separate switches - which is what a person at
  either keyboard reaches for.
- **It works in moved windows too.** A window from this computer, shown on
  the other one, takes Bangla the same way; F12 typed into that window
  switches its typing. Each moved window starts in English.
- **It starts in English**, like Avro, each time Nishro Link starts.
- **Nothing changes where Avro Keyboard is not running** - F12 reaches your
  programs as usual.
- **To turn it off**, switch off *Type Bangla from other keyboards* in
  **Settings**.
- Avro's suggestion list (the dictionary window) is not shown for the other
  keyboard: it is the plain phonetic typing.

Everything else: [troubleshooting](troubleshooting.md). Still stuck?
[Report a problem](https://github.com/nishro888/nishro-link/issues/new/choose),
with **Help → Copy details** from each computer.

---

## 21. Glossary

| Word | Meaning |
|---|---|
| **Group** | The computers that work together. Every computer is in exactly one; a new install is a group of one. |
| **Hub** | The computer the others connect to. It decides who is in control and keeps the arrangement. Any computer can be the hub; its mouse is no different from the others'. |
| **Member** | Any computer in a group that is not the hub. |
| **Control** | Which computer's mouse is driving right now. |
| **Pointer on…** | Which screen the pointer is on. The keyboard goes there. |
| **Password** | Four words each computer makes up for itself. Typed on another computer to add it; never sent over the network. |
| **Arrangement** | Where every computer's screens are, relative to each other. |
| **Copy** | A second box for a computer, so the pointer can wrap around to it. |
| **Round trip** | How long a message takes to reach another computer and come back. |
| **Sharing** | Whether this computer takes part right now. Off pauses it without leaving the group. |
| **Tray icon** | Nishro Link's icon by the clock (Windows) or in the top bar (Linux), with the everyday controls in its menu. |
| **Service** | The part of Nishro Link that runs in the background from boot. The window only shows it and changes its settings. |

---

*Nishro Link is free software under the [MIT License](../LICENSE). More
documentation: [docs](README.md).*
