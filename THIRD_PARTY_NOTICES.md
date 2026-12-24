# Third-party notices

Nishro Link is released under the [MIT License](LICENSE). It includes or uses:

## Sun Valley ttk theme
`link/theme/` - the look of the window's controls.
Copyright (c) rdbende. MIT License - see [link/theme/LICENSE](link/theme/LICENSE).
<https://github.com/rdbende/Sun-Valley-ttk-theme>
Changed here: the pictures that buttons, boxes and scrollbars repeat to fill
themselves are repeated once, when the theme loads, instead of at every
redraw (`sv_tiled` in `sv.tcl`, used in `dark.tcl` and `light.tcl`). The
look is the same, pixel for pixel.

## EFF short word list 1
`link/words.py` - the words of generated passwords (a few left out).
Copyright 2016 Electronic Frontier Foundation (Joseph Bonneau).
[Creative Commons Attribution 3.0 United States](https://creativecommons.org/licenses/by/3.0/us/).
<https://www.eff.org/dice>

## Avro Phonetic
`link/avro_phonetic.py` - Bangla typed from the other computer's keyboard, by
Avro's own rules - and its test cases, `link/tests/avro_phonetic_cases.py`.
A Python port of [jsAvroPhonetic](https://github.com/torifat/jsAvroPhonetic)'s
`avro-lib.js`. Copyright (C) OmicronLab; Initial Developer Rifat Nabi.
**Mozilla Public License 1.1** - see [licenses/MPL-1.1.txt](licenses/MPL-1.1.txt).
A file-level licence: those two files keep it, with their notices and a note
of what was changed, and the rest of Nishro Link is unaffected
([licenses/README.md](licenses/README.md)). Their source, as built into the
programs, is in this repository.

## libinput
`link/pointer_accel.py` - on Linux, how far the desktop moves the pointer for
a mouse's movement, so that Nishro Link knows where the pointer is. A Python
port of the mouse acceleration of
[libinput](https://gitlab.freedesktop.org/libinput/libinput) 1.31.1
(`src/filter-mouse.c`, `filter-low-dpi.c`, `filter-flat.c`, `filter.c`, and
the MOUSE_DPI reader in `util-prop-parsers.c`).
Copyright © 2006-2009 Simon Thum, © 2012 Jonas Ådahl,
© 2013-2019 Red Hat, Inc. MIT License - the notice is at the top of the
file.

## Libraries used at run time
Not included in the source; installed with the program or by the system.

| Library | Used for | License |
|---|---|---|
| [cryptography](https://github.com/pyca/cryptography) | the link's encryption | Apache 2.0 or BSD |
| [python-evdev](https://github.com/gvalkov/python-evdev) (Linux) | reading and making input | BSD 3-Clause |
| Python and Tcl/Tk | the program and its window | PSF / Tcl license |
| [PyGObject](https://pygobject.gnome.org/) (Linux) | the tray, and talking to GNOME's portal | LGPL 2.1 or later |
| [GStreamer](https://gstreamer.freedesktop.org/) (Linux) | a window's pictures, from GNOME | LGPL 2.1 or later |

The Windows program is built with [PyInstaller](https://pyinstaller.org/)
(GPL 2.0 with an exception that permits distributing the built program under
any license) and its installer with [Inno Setup](https://jrsoftware.org/isinfo.php).
