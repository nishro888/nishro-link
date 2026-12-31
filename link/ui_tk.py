"""The application window.

Tkinter, because this has to run on a low-spec laptop and pack into the same
single-file exe: it is in the standard library and adds nothing to install on
Linux either. The look comes from ui_theme (colours, fonts) and ui_kit (buttons,
cards, pills, switches) - this file only lays pages out and says what they show.

It calls ControlAPI's status()/command() in-process, NOT over HTTP: this window
and the web page drive exactly the same code.

LAYOUT. One navigation pane, as in Windows' own Settings: the pages at the top
- Home, Devices, Arrangement, Activity - and Settings and Help at its foot,
with what must always be in reach below them: the state, Release input, Find
the pointer. A header says the one thing worth knowing: whether sharing is
on, and how many machines are here. (A menu bar above the pane offered most
of this twice over, and read as clutter; it went.) The sidebar folds down to icons on a narrow
window; every page scrolls when it has to; text wraps to the window. The minimum
fits a netbook, and the opening size is clamped to the actual display - the
first version asked for 780 pixels of height on a 768-pixel laptop.

THREADS. Everything here runs on the Tk main thread; the link runs on its own.
Nothing here blocks - state is polled with after(), never waited for, and the
two slow actions (the firewall prompt, the network search) run on threads.
"""
from __future__ import annotations

import os
import sys
import threading
import time
import tkinter as tk
from tkinter import messagebox

from . import (autostart, features, ui_arrange, ui_device, ui_help, ui_menu, ui_pair,
               ui_theme)
from .ui_kit import (Button, Card, Dot, Kit, Metric, Monitors, Pill, Scroll,
                     Segmented, Toggle, Tooltip, ago, field, info, keys, label,
                     put)

POLL_MS = 700
WM_CLASS = "nishro-link"      # Tk shows the class as "Nishro-link"
MIN_W, MIN_H = 560, 440            # small enough for a netbook
WANT_W, WANT_H = 1040, 700         # clamped to the display before use
NARROW = 820                       # below this the sidebar folds to icons
# The Overview's Status values: a column this many characters wide (of its
# font's "0"), and they wrap in it. 26 holds the usual ones on one line -
# "Connecting to workstation…". Beside Control the card is never more than
# half the row, and narrower its values wrap sooner: with wide fonts - Linux's
# DejaVu Sans is a quarter wider than Segoe UI - it would leave Control too
# little on the window most people open.
STATUS_CHARS = 26
SIDE_BY_SIDE = 780        # Control and Status side by side from this wide (the page)
CARD_GAP = 12             # between them, either way
PILL_GAP, BUTTON_GAP = 12, 8          # in Control: around its pill, between its buttons
DOT_GAP, TIP_GAP = 12, 8              # in Status: after a light, before an (i)

THEMES = (("system", "System"), ("light", "Light"), ("dark", "Dark"))

PAGES = (("overview", "Home", "⌂"),
         ("devices", "Devices", "▣"),
         ("arrange", "Arrangement", "⊞"),
         ("activity", "Activity", "≡"),
         ("settings", "Settings", "⚙"),
         ("help", "Help", "?"))
FOOT_PAGES = ("settings", "help")      # at the foot of the pane

# Windows' own icons (Segoe MDL2 Assets / Fluent Icons), where the font is.
ICONS = {"overview": "\uE80F", "devices": "\uE772", "arrange": "\uE7F4",
         "activity": "\uE81C", "settings": "\uE713", "help": "\uE897",
         "quit": "\uE7E8"}


class App:
    def __init__(self, api, on_quit=None, root=None, remote=False):
        self.api = api
        self.on_quit = on_quit
        # A window onto the system service: closing it stops nothing.
        self.remote = remote
        self._born = time.time()             # a Quit after this closes this window
        try:
            self._service = bool(api.status().get("service"))
        except Exception:
            self._service = remote
        self.touched: set = set()
        self._last = None
        self._alive = True
        self._poll_id = None
        self._msg_id = None
        self._wrapped = []            # labels whose wraplength follows the window
        self._dev_sig = None          # what the device cards were built from
        self._dev_rows = {}           # name -> widgets updated in place
        self.page = None
        self._seen_event = None       # notices up to here have been shown
        self._toasts = []
        self._undo = []               # arrangements to go back to, newest last
        self._in_force = None         # the arrangement the program is using
        self._pending = None          # (boxes, when): applied, not yet echoed
        self._apply_id = None
        self._pw_at = 0.0
        self._nearby = None           # the last search's devices, or None
        self._nearby_busy = False
        self._nearby_at = 0.0
        self._nearby_sig = None
        self._renaming = False
        self._dialogs = []            # Add a device, device details: open ones
        # How to look for devices nearby. Tests swap it for a canned answer.
        self._nearby_search = lambda: self.api.command("/api/discover", {})

        # `root` lets the tests hand in a Toplevel: a fresh Tk() per test is a
        # fresh Tcl interpreter, and on Windows starting those one after another
        # fails now and then ("couldn't read file init.tcl: No error").
        #
        # The class names the window to the desktop: GNOME's dock matches it to
        # nishro-link.desktop and shows the app's name and icon. Tk's default
        # class is "Tk", which the dock shows as an unknown program.
        self.root = root if root is not None else tk.Tk(className=WM_CLASS)
        self.root.withdraw()          # built hidden, shown once: ui_theme.reveal
        self.root.title("Nishro Link")
        try:
            # Its own icon in the title bar and the taskbar, not Tk's feather:
            # every size drawn for it, so Windows picks 16 for the title bar
            # and 24-48 for the taskbar rather than shrinking one picture.
            from . import icon
            icons = [tk.PhotoImage(master=self.root, data=d) for d in icon.SIZES]
            self._icon_by_px = {int(i.width()): i for i in icons}
            self._icon = self._icon_by_px.get(64)
            self.root.iconphoto(True, *sorted(icons, key=lambda i: -i.width()))
        except (ImportError, tk.TclError, AttributeError):
            self._icon_by_px = {}
        self.root.protocol("WM_DELETE_WINDOW", self._quit)
        self.root.minsize(MIN_W, MIN_H)
        self._size_to_fit()

        # System, Light or Dark: the person's own choice, kept per person.
        self.theme_pref = ui_theme.load_pref()
        ui_theme.apply(self.root, self.theme_pref)
        self.C = ui_theme.palette(self.root)
        self.F = ui_theme.fonts(self.root)
        self.kit = Kit(self.C, self.F)
        self.root.configure(bg=self.C["bg"])

        self._page_var = tk.StringVar(master=self.root, value="overview")
        self._theme_var = tk.StringVar(master=self.root, value=self.theme_pref)
        self._build()
        self.show_page("overview")
        self.root.bind("<Configure>", self._reflow)
        for i, (name, _, _) in enumerate(PAGES, start=1):
            self.root.bind(f"<Control-Key-{i}>", lambda _e, n=name: self.show_page(n))
        self.root.bind("<Control-z>", lambda _e: self.page == "arrange" and self._undo_arrangement())
        self.root.bind("<Control-n>", lambda _e: self._add_device())
        self.root.bind("<Control-q>", lambda _e: self._quit())
        self.root.bind("<F1>", lambda _e: self.show_page("help"))
        self._reflow()
        ui_theme.reveal(self.root)
        self._poll()

    def _size_to_fit(self) -> None:
        sw, sh = self.root.winfo_screenwidth(), self.root.winfo_screenheight()
        w = max(MIN_W, min(WANT_W, sw - 80))
        h = max(MIN_H, min(WANT_H, sh - 120))
        self.root.geometry(f"{w}x{h}+{max(0, (sw - w) // 2)}+{max(0, (sh - h) // 3)}")

    def _wrap(self, lb):
        self._wrapped.append(lb)
        return lb

    # ================================================================ frame
    def _build(self) -> None:
        C, F, kit = self.C, self.F, self.kit
        # ---- the navigation pane
        self.sidebar = tk.Frame(self.root, bg=C["sidebar"], width=200)
        self.sidebar.pack(side="left", fill="y")
        self.sidebar.pack_propagate(False)
        brand = tk.Frame(self.sidebar, bg=C["sidebar"])
        brand.pack(fill="x", padx=16, pady=(16, 18))
        icon = getattr(self, "_icon_by_px", {}).get(24)
        if icon is not None:
            tk.Label(brand, image=icon, bg=C["sidebar"]).pack(side="left")
        self.brand_text = tk.Label(brand, text="Nishro Link", font=F["h2"],
                                   bg=C["sidebar"], fg=C["ink"])
        self.brand_text.pack(side="left", padx=(8, 0))

        self.nav = {}                        # the pages; self.actions: the rest
        self.actions = {}
        for name, text, glyph in PAGES:
            if name not in FOOT_PAGES:
                self.nav[name] = self._nav_item(name, text, glyph)

        # Navigation only, as in Windows' own Settings: Settings and Help at
        # the foot, nothing under them. Reported: a status line, two action
        # buttons, Hide, Quit and the version stacked there all looked alike,
        # and said again what the page already says - the subtitle and the
        # badge give the status, Help the version, the X quits. Find the pointer
        # and Release input are on Home, with what they act on.
        tk.Frame(self.sidebar, bg=C["sidebar"], height=10).pack(side="bottom")
        # ...and under them Quit: an action, not a page. Asked for after
        # processes had to be closed by hand in Task Manager.
        self.actions = {"quit": self._nav_item("quit", "Quit", "\u2715",
                                               side="bottom", command=self._quit_all)}
        for name, text, glyph in reversed([p for p in PAGES if p[0] in FOOT_PAGES]):
            self.nav[name] = self._nav_item(name, text, glyph, side="bottom")
        tk.Frame(self.sidebar, bg=C["line"], height=1).pack(
            side="bottom", fill="x", padx=16, pady=(0, 6))

        # ---- main
        self.main = tk.Frame(self.root, bg=C["panel"])
        self.main.pack(side="left", fill="both", expand=True)
        head = tk.Frame(self.main, bg=C["panel"])
        head.pack(fill="x", padx=26, pady=(20, 6))
        left = tk.Frame(head, bg=C["panel"])
        left.pack(side="left", fill="x", expand=True)
        self.title = tk.Label(left, text="", font=F["h1"], bg=C["panel"],
                              fg=C["ink"], anchor="w")
        self.title.pack(anchor="w")
        self.subtitle = tk.Label(left, text="starting…", font=F["small"],
                                 bg=C["panel"], fg=C["dim"], anchor="w")
        self.subtitle.pack(anchor="w", pady=(2, 0))
        self.chip = Pill(head, kit, "…")
        self.chip.pack(side="left", padx=(8, 14))
        # Sharing is a SWITCH. It was a button labelled with the opposite of the
        # state ("Stop linking" while on), which reads the state backwards; the
        # switch shows the state and its label says it in words.
        sw = tk.Frame(head, bg=C["card"], highlightthickness=1,
                      highlightbackground=C["line"], cursor="hand2")
        sw.pack(side="left")
        inner = tk.Frame(sw, bg=C["card"], padx=12, pady=8)
        inner.pack()
        self.sharing = tk.BooleanVar(value=True)
        self.sharing_switch = Toggle(inner, kit, self.sharing, command=self._toggle)
        self.sharing_switch.pack(side="left")
        self.sharing_label = tk.Label(inner, text="Sharing on", font=F["h3"],
                                      bg=C["card"], fg=C["ink"], cursor="hand2",
                                      width=11, anchor="w")
        self.sharing_label.pack(side="left", padx=(10, 0))
        for w in (sw, inner, self.sharing_label):
            w.bind("<Button-1>", lambda _e: self.sharing_switch._flip())

        # the message line, and the firewall banner - on every page
        self.msg = self._wrap(tk.Label(self.main, text="", font=F["small"],
                                       bg=C["panel"], fg=C["dim"], anchor="w",
                                       justify="left"))
        self.msg.pack(fill="x", padx=26)
        self.fw_box = tk.Frame(self.main, bg=C["bad_bg"], highlightthickness=1,
                               highlightbackground=C["bad"])
        self.fw_text = tk.Label(
            self.fw_box, bg=C["bad_bg"], fg=C["ink"], font=F["h3"], anchor="w",
            text="Windows Firewall is blocking Nishro Link")
        self.fw_text.pack(side="left", padx=(12, 6), pady=10)
        info(self.fw_box, kit, "Other devices can't find or reach this one. It "
                               "happens when a Windows Security prompt is "
                               "dismissed.").pack(side="left")
        self.fw_btn = Button(self.fw_box, kit, "Allow", self._fix_firewall,
                             kind="danger", small=True)
        self.fw_btn.pack(side="right", padx=12)

        # Windows: on a network it calls Public, its firewall keeps every
        # other device out - seen when a laptop's Wi-Fi changed band.
        self.net_box = tk.Frame(self.main, bg=C["bad_bg"], highlightthickness=1,
                                highlightbackground=C["bad"])
        self.net_text = tk.Label(self.net_box, bg=C["bad_bg"], fg=C["ink"],
                                 font=F["h3"], anchor="w", text="")
        self.net_text.pack(side="left", padx=(12, 6), pady=10)
        self.net_info = info(self.net_box, kit, "")
        self.net_info.pack(side="left")
        self.net_btn = Button(self.net_box, kit, "Make it private", self._fix_network,
                              kind="danger", small=True)
        self.net_btn.pack(side="right", padx=12)

        # Linux, first run: the keyboard and mouse are not ours to use yet.
        self.setup_box = tk.Frame(self.main, bg=C["warn_bg"], highlightthickness=1,
                                  highlightbackground=C["warn"])
        self.setup_text = tk.Label(
            self.setup_box, bg=C["warn_bg"], fg=C["ink"], font=F["h3"],
            anchor="w", text="")
        self.setup_text.pack(side="left", padx=(12, 6), pady=10)
        self.setup_info = info(self.setup_box, kit, "")
        self.setup_info.pack(side="left")
        self.setup_btn = Button(self.setup_box, kit, "Grant access",
                                self._fix_setup, kind="primary", small=True)
        self.setup_btn.pack(side="right", padx=12)

        self.stack = tk.Frame(self.main, bg=C["panel"])
        self.stack.pack(fill="both", expand=True, pady=(6, 0))
        self.pages = {"overview": self._overview(), "devices": self._devices(),
                      "arrange": self._arrange(), "activity": self._activity(),
                      "settings": self._settings(), "help": self._help()}
        # Notices float over the bottom right of every page.
        self.toasts = tk.Frame(self.main, bg=C["panel"])

    def _nav_item(self, name, text, glyph, side="top", command=None):
        """One page in the pane: its icon and its name. The page showing has a
        filled row and a short accent pill at its left edge - Windows 11's
        own mark for it."""
        C, F = self.C, self.F
        row = tk.Frame(self.sidebar, bg=C["sidebar"], cursor="hand2")
        row.pack(side=side, fill="x", padx=8, pady=1)
        icon_font = F.get("icon")
        g = tk.Label(row, text=ICONS[name] if icon_font else glyph,
                     font=icon_font or F["h2"], bg=C["sidebar"], fg=C["dim"],
                     width=2)
        g.pack(side="left", padx=(12, 6), pady=8)
        t = tk.Label(row, text=text, font=F["nav"], bg=C["sidebar"], fg=C["dim"],
                     anchor="w")
        t.pack(side="left", fill="x", expand=True)
        bar = tk.Frame(row, bg=C["accent"], width=3, height=16)
        for w in (row, g, t):
            w.bind("<Button-1>", (lambda _e: command()) if command else
                   (lambda _e, n=name: self.show_page(n)))
            w.bind("<Enter>", lambda _e, n=name: self._nav_hover(n, True))
            w.bind("<Leave>", lambda _e, n=name: self._nav_hover(n, False))
        return {"row": row, "bar": bar, "glyph": g, "text": t}

    def _nav_hover(self, name, on):
        if name == self.page:
            return
        bg = self.C["card"] if on else self.C["sidebar"]
        item = self.nav.get(name) or self.actions[name]
        for k in ("row", "glyph", "text"):
            item[k].configure(bg=bg)

    def show_page(self, name) -> None:
        if name == self.page:
            return
        if self.page:
            self.pages[self.page].pack_forget()
        self.page = name
        self._page_var.set(name)
        self.pages[name].pack(fill="both", expand=True)
        C = self.C
        for n, item in self.nav.items():
            on = n == name
            bg = C["card_hi"] if on else C["sidebar"]
            for k in ("row", "glyph", "text"):
                item[k].configure(bg=bg)
            if on:
                item["bar"].place(x=0, rely=0.5, anchor="w")
            else:
                item["bar"].place_forget()
            item["glyph"].configure(fg=C["accent"] if on else C["dim"])
            item["text"].configure(fg=C["ink"] if on else C["dim"])
        self.title.configure(text=dict((n, t) for n, t, _ in PAGES)[name])

    def _reflow(self, _e=None) -> None:
        """Fold the sidebar on a narrow window, and wrap text to the space."""
        w = self.root.winfo_width()
        narrow = 1 < w < NARROW
        self.sidebar.configure(width=64 if narrow else 200)
        for item in self.nav.values():
            if narrow:
                item["text"].pack_forget()
            elif not item["text"].winfo_manager():
                item["text"].pack(side="left", fill="x", expand=True)
        if narrow:
            self.brand_text.pack_forget()
        elif not self.brand_text.winfo_manager():
            self.brand_text.pack(side="left")
        width = max(200, self.main.winfo_width() - 90)
        for lb in self._wrapped:
            try:
                current = int(lb.cget("wraplength"))
            except (TypeError, ValueError, tk.TclError):
                current = -1
            if current != width:
                try:
                    lb.configure(wraplength=width)
                except tk.TclError:
                    pass
        cols = 2 if self.main.winfo_width() >= 760 else 1
        if getattr(self, "_dev_cols", None) != cols:
            self._dev_cols = cols
            self._dev_sig = None          # rebuild the grid at the new width

    def _fit_overview(self, _e=None) -> None:
        """Control and Status side by side when the row has room for both, one
        above the other when not - each at a width from the window alone.

        Side by side, Status has its full width up to half the row and Control
        the rest. What they say fits what they are given - Status's values
        wrap, Control's lines are cut short - so it moves nothing. Status is
        packed first all the same: the card packed second gets only what is
        left, and Control's lines are fitted to a width just after it.
        Seen on Linux (CI, DejaVu Sans): side by side from a fixed width, the
        Status card got 329 of the 446 pixels it needs, cut off at its edge.

        The row is taken as it is with the page's scroll bar, shown or not:
        the bar comes and goes with the page's height, and the height with
        what Status says. Taken as it was, a card held to its share of the
        row narrowed when long values brought the bar - seen on CI's Linux,
        382 px against 388 - and the window's width alone did not set it."""
        room = self._ov_page.steady_width()
        if room <= 1:
            return                                  # not laid out yet
        half = (room - CARD_GAP) // 2
        fixed, edge = self._stat_fixed, self._value_edge
        wide = (self.main.winfo_width() >= SIDE_BY_SIDE
                and half >= self._control_min
                and half >= fixed + self._value_full // 2 + edge)
        value = max(1, min(self._value_full, (half if wide else room) - fixed - edge))
        if value != self._value_w:
            self._value_w = value
            self._stat_table.columnconfigure(2, minsize=value + edge + self._tip_w)
            for _dot, lb, _tip in self.status_rows.values():
                lb.configure(wraplength=value)
        if wide != self._ov_wide:
            self._ov_wide = wide
            self.hero_card.pack_forget()
            self.stat_card.pack_forget()
            if wide:
                self.stat_card.pack(side="right", fill="y", padx=(CARD_GAP, 0))
                self.hero_card.pack(side="left", fill="both", expand=True)
            else:
                self.hero_card.pack(fill="x")
                self.stat_card.pack(fill="x", pady=(CARD_GAP, 0))
        hero = room - CARD_GAP - (fixed + value + edge) if wide else room
        self._hero_room = hero - self.hero_card.edge
        self._fit_hero()

    def _fit_hero(self) -> None:
        """Control's name and the line under it: as they are, or cut short with
        an ellipsis where the card is narrower - each on one line."""
        name, sub = self._hero_words
        room = self._hero_room
        pill = self.hero_pill.winfo_reqwidth() + 2 * PILL_GAP
        key = (name, sub, room, pill)
        if key == self._hero_fitted:
            return                      # each look at the status, as a rule
        self._hero_fitted = key
        if room:
            name = _cut(self.hero_name, name, room - pill)
            sub = _cut(self.hero_sub, sub, room)
        put(self.hero_name, text=name)
        put(self.hero_sub, text=sub)

    def _page(self):
        s = Scroll(self.stack, self.kit)
        s.inner.configure(padx=26, pady=10)
        return s, s.inner

    # ============================================================= Overview
    def _overview(self):
        C, F, kit = self.C, self.F, self.kit
        page, box = self._page()

        # First thing on the first run: what to do. Gone once in a group.
        self.start_card = tk.Frame(box, bg=C["card"], highlightthickness=1,
                                   highlightbackground=C["accent"])
        inner = tk.Frame(self.start_card, bg=C["card"], padx=18, pady=16)
        inner.pack(fill="x")
        words = tk.Frame(inner, bg=C["card"])
        words.pack(side="left", fill="x", expand=True)
        tk.Label(words, text="Add your first device", font=F["h2"],
                 bg=C["card"], fg=C["ink"], anchor="w").pack(anchor="w")
        hint = label(words, kit, "Share one mouse and keyboard across your "
                                 "computers.", "body", "dim")
        hint.configure(bg=C["card"], justify="left")
        hint.pack(anchor="w", fill="x", pady=(4, 0))
        words.bind("<Configure>", lambda e: hint.configure(
            wraplength=max(160, e.width - 8)))
        Button(inner, kit, "+  Add a device", self._add_device,
               kind="primary").pack(side="right", padx=(14, 0))
        self.overview_box = box

        # Control and Status: beside each other on a wide window, one above
        # the other on a narrow one - at widths from the window alone
        # (_fit_overview), so what they say never moves them. Fitted as the
        # page changes size, not the row: the row's width comes and goes
        # with the scroll bar, which _fit_overview leaves out.
        self.top_row = tk.Frame(box, bg=C["panel"])
        self.top_row.pack(fill="x")
        self._ov_page = page
        page.bind("<Configure>", self._fit_overview, add="+")
        hero = Card(self.top_row, kit, "Control")
        self.hero_card = hero
        top = tk.Frame(hero.body, bg=C["card"])
        top.pack(fill="x")
        # Its name and the line under it are one line each, cut short to the
        # card where they are longer (_fit_hero): wrapped, they made the card
        # taller, and moved all that is under it.
        self.hero_name = tk.Label(top, text="—", font=F["hero"], bg=C["card"],
                                  fg=C["accent"], anchor="w")
        self.hero_name.pack(side="left")
        self.hero_pill = Pill(top, kit, "")
        self.hero_pill.pack(side="left", padx=PILL_GAP)
        self.hero_sub = label(hero.body, kit, "", "body", "dim")
        self.hero_sub.configure(bg=C["card"])
        self.hero_sub.pack(anchor="w", pady=(4, 0))
        self._hero_words = ("—", "")       # as they would be, uncut
        self._hero_room = None             # the card's inside width; None: not known yet
        self._hero_fitted = None
        acts = tk.Frame(hero.body, bg=C["card"])
        acts.pack(anchor="w", pady=(14, 0))
        self.btn_find = Button(acts, kit, "Find the pointer", self._find_pointer,
                               kind="secondary", small=True)
        self.btn_find.pack(side="left")
        Tooltip(self.btn_find, kit, "Show where the pointer is - or shake the mouse")
        self.btn_release = Button(acts, kit, "Release input", self._release,
                                  kind="secondary", small=True)
        self.btn_release.pack(side="left", padx=(BUTTON_GAP, 0))
        Tooltip(self.btn_release, kit, "Give this computer back its own mouse "
                                       "and keyboard - or press both Ctrl keys")
        # Game mode (game.py), for every computer at once: here, with what
        # must always be in reach - it is switched before a game and after.
        row = tk.Frame(hero.body, bg=C["card"], cursor="hand2")
        row.pack(anchor="w", pady=(12, 0))
        self.game = tk.BooleanVar(value=False)
        self.game_switch = Toggle(row, kit, self.game, command=self._toggle_game)
        self.game_switch.pack(side="left")
        self.game_label = tk.Label(row, text="Game mode", font=F["body"], bg=C["card"],
                                   fg=C["ink"], cursor="hand2", anchor="w")
        self.game_label.pack(side="left", padx=(10, 0))
        for w in (row, self.game_label):
            w.bind("<Button-1>", lambda _e: self.game_switch._flip())
        Tooltip(self.game_label, kit, "For games - or press Ctrl+Alt+G")
        # The least it may be: its buttons, which are never cut.
        self._control_min = (self.btn_find.winfo_reqwidth() + BUTTON_GAP
                             + self.btn_release.winfo_reqwidth() + hero.edge)

        grid = tk.Frame(box, bg=C["panel"])
        self._metrics = grid
        self.m_online = Metric(grid, kit, "devices online")
        self.m_rtt = Metric(grid, kit, "round trip")
        self.m_mouse = Metric(grid, kit, "your mouse")
        self.m_kbd = Metric(grid, kit, "your keyboard")
        for i, m in enumerate((self.m_online, self.m_rtt, self.m_mouse, self.m_kbd)):
            m.grid(row=0, column=i, sticky="nsew", padx=(0 if i == 0 else 10, 0))
            grid.columnconfigure(i, weight=1, uniform="m")

        prev = Card(box, kit, "Arrangement")
        self._prev_card = prev
        Button(prev.head, kit, "Open  →", lambda: self.show_page("arrange"),
               kind="ghost", small=True).pack(side="right")
        self.preview = ui_arrange.Arranger(prev.body, [], "?", palette=C,
                                           height=150, readonly=True)

        # Status as a few labelled values - the reasons are one hover away.
        # One width whatever it says: the values have a column of one width
        # and wrap in it, with room kept in it for a hint's (i), shown or not,
        # just after its value. Sized to its words, the card grew and shrank
        # as they changed - a
        # device coming online, an error and back - and each time moved the
        # Control card beside it, and every widget in both: a device coming
        # online cost the open window 54 ms on the laptop (2026-12-25), 14 with
        # the card at one width.
        stat = Card(self.top_row, kit, "Status")
        self.stat_card = stat
        self._ov_wide = None
        self.status_rows = {}
        table = tk.Frame(stat.body, bg=C["card"])
        table.pack(fill="x")
        self._stat_table = table
        wrap = STATUS_CHARS * int(self.root.tk.call("font", "measure", F["h3"], "0"))
        for i, (key, name) in enumerate((("sharing", "Sharing"),
                                         ("connection", "Connection"),
                                         ("security", "Security"),
                                         ("control", "Control"))):
            dot = Dot(table, kit, size=8)
            dot.grid(row=i, column=0, padx=(0, DOT_GAP), pady=4)
            title = tk.Label(table, text=name, font=F["body"], bg=C["card"],
                             fg=C["dim"], width=12, anchor="w")
            title.grid(row=i, column=1, sticky="w", pady=4)
            cell = tk.Frame(table, bg=C["card"])
            cell.grid(row=i, column=2, sticky="w", pady=4)
            value = tk.Label(cell, text="", font=F["h3"], bg=C["card"], fg=C["ink"],
                             wraplength=wrap, anchor="w", justify="left")
            value.pack(side="left")
            tip = info(cell, kit, "")
            tip.pack(side="left", padx=(TIP_GAP, 0))
            self.status_rows[key] = (dot, value, tip)
        # In pixels: a value is never wider than it wraps, with its padding and
        # border. Not the label's own width in characters - on Windows Tk
        # counts a character of this font as 8 pixels where its "0" measures 7.
        edge = _edge(value)
        self._tip_w = tip.winfo_reqwidth() + TIP_GAP
        table.columnconfigure(2, minsize=wrap + edge + self._tip_w)
        self._value_full, self._value_edge, self._value_w = wrap, edge, wrap
        # All of the card but its values - the same on every row. From the
        # widgets' own sizes, which a label knows at once; a frame's only once
        # it is laid out, which _fit_overview may be in the middle of.
        self._stat_fixed = (dot.winfo_reqwidth() + DOT_GAP + title.winfo_reqwidth()
                            + self._tip_w + stat.edge)
        # Reconnect (Node.reconnect), under what it acts on - not beside
        # Release input, where a third button made the Control card too wide
        # to stand beside this one in Linux's font (the maintainer's choice,
        # 2027-01-01).
        self.btn_reconnect = Button(stat.body, kit, "Reconnect", self._reconnect,
                                    kind="secondary", small=True)
        self.btn_reconnect.pack(anchor="w", pady=(12, 0))
        Tooltip(self.btn_reconnect, kit, "Connect to the other computers again, "
                                         "fresh - here and there")
        self._metrics.pack(fill="x", pady=12)
        self._prev_card.pack(fill="x")
        return page

    # ============================================================== Devices
    def _devices(self):
        C, F, kit = self.C, self.F, self.kit
        page, box = self._page()

        # ---- this device: all another device needs to add it
        me = Card(box, kit, "This device")
        me.pack(fill="x")
        top = tk.Frame(me.body, bg=C["card"])
        top.pack(fill="x")
        self.me_pic = Monitors(top, kit)
        self.me_pic.configure(bg=C["card"])
        self.me_pic.pack(side="left", padx=(0, 16))
        words = tk.Frame(top, bg=C["card"])
        words.pack(side="left", fill="x", expand=True)
        row = tk.Frame(words, bg=C["card"])
        row.pack(fill="x")
        self.me_name_row = row
        self.me_name = tk.Label(row, text="", font=F["h1"], bg=C["card"],
                                fg=C["ink"], anchor="w")
        self.me_name.pack(side="left")
        self.me_pill = Pill(row, kit, "")
        self.me_pill.pack(side="left", padx=10)
        self.btn_me_details = Button(row, kit, "Details", self._me_details,
                                     kind="ghost", small=True)
        self.btn_me_details.pack(side="right")
        self.btn_rename_me = Button(row, kit, "Rename", self._rename_me,
                                    kind="ghost", small=True)
        self.btn_rename_me.pack(side="right")
        self.me_role = label(words, kit, "", "body", "dim")
        self.me_role.configure(bg=C["card"])
        self.me_role.pack(anchor="w", pady=(4, 0))

        cred = tk.Frame(me.body, bg=C["surface"], highlightthickness=1,
                        highlightbackground=C["line"])
        cred.pack(fill="x", pady=(14, 0))
        g = tk.Frame(cred, bg=C["surface"], padx=16, pady=12)
        g.pack(fill="x")
        tk.Label(g, text="Name", font=F["small"], bg=C["surface"], fg=C["faint"]
                 ).grid(row=0, column=0, sticky="w")
        pw_head = tk.Frame(g, bg=C["surface"])
        pw_head.grid(row=0, column=1, sticky="w", padx=(32, 0))
        tk.Label(pw_head, text="Password", font=F["small"], bg=C["surface"],
                 fg=C["faint"]).pack(side="left")
        self.me_hint = info(pw_head, kit, "")
        self.me_hint.pack(side="left", padx=(6, 0))
        self.me_cred_name = tk.Label(g, text="", font=F["h2"], bg=C["surface"],
                                     fg=C["ink"])
        self.me_cred_name.grid(row=1, column=0, sticky="w")
        # Words read better in a plain face than in a monospaced one.
        self.me_password = tk.Label(g, text="", font=F["h1"],
                                    bg=C["surface"], fg=C["accent"])
        self.me_password.grid(row=1, column=1, sticky="w", padx=(32, 0))
        tools = tk.Frame(g, bg=C["surface"])
        tools.grid(row=0, column=2, rowspan=2, sticky="e")
        Button(tools, kit, "Copy", self._copy_password, small=True).pack(side="left")
        self.btn_new_pw = Button(tools, kit, "New password", self._new_password,
                                 kind="ghost", small=True)
        self.btn_new_pw.pack(side="left", padx=(6, 0))
        self.new_pw_tip = Tooltip(self.btn_new_pw, kit, "")
        g.columnconfigure(2, weight=1)

        # What is wrong with this device's connection, and the way out.
        self.me_problem = tk.Frame(me.body, bg=C["bad_bg"], highlightthickness=1,
                                   highlightbackground=C["bad"])
        self.me_problem_text = tk.Label(
            self.me_problem, text="", font=F["h3"], bg=C["bad_bg"], fg=C["ink"],
            anchor="w")
        self.me_problem_text.pack(side="left", padx=(12, 6), pady=9)
        self.me_problem_info = info(self.me_problem, kit, "")
        self.me_problem_info.pack(side="left")
        self.me_problem_btn = Button(self.me_problem, kit, "Update password",
                                     self._repair, kind="primary", small=True)
        self.me_problem_btn.pack(side="right", padx=12)

        self.me_actions = tk.Frame(me.body, bg=C["card"])
        self.me_actions.pack(fill="x", pady=(12, 0))
        self.btn_leave = Button(self.me_actions, kit, "Leave group",
                                self._leave, kind="danger", small=True)

        # ---- the others
        bar = tk.Frame(box, bg=C["panel"])
        bar.pack(fill="x", pady=(22, 10))
        self._devices_box = box
        self.dev_head = tk.Label(bar, text="Devices", font=F["h3"],
                                 bg=C["panel"], fg=C["ink"])
        self.dev_head.pack(side="left", anchor="s")
        self.dev_count = Pill(bar, kit, "")
        self.dev_count.pack(side="left", anchor="s", padx=(8, 0))
        self.btn_add = Button(bar, kit, "+  Add a device", self._add_device,
                              kind="primary")
        self.btn_add.pack(side="right")
        self.dev_list = tk.Frame(box, bg=C["panel"])
        self.dev_list.pack(fill="x")

        # ---- nearby: on the network, not in this group - one click to add
        nb = tk.Frame(box, bg=C["panel"])
        nb.pack(fill="x", pady=(22, 10))
        tk.Label(nb, text="Nearby", font=F["h3"],
                 bg=C["panel"], fg=C["ink"]).pack(side="left", anchor="s")
        info(nb, kit, "Computers on this network running Nishro Link that are "
                      "not in this group.").pack(side="left", anchor="s",
                                                 padx=(6, 0))
        self.btn_nearby = Button(nb, kit, "Refresh",
                                 lambda: self._search_nearby(force=True),
                                 kind="ghost", small=True)
        self.btn_nearby.pack(side="right")
        self.nearby_list = tk.Frame(box, bg=C["card"], highlightthickness=1,
                                    highlightbackground=C["line"])
        self.nearby_list.pack(fill="x")
        tk.Label(self.nearby_list, text="  Searching…",
                 font=F["body"], bg=C["card"], fg=C["dim"]).pack(anchor="w",
                                                                 pady=10)
        return page

    def _device_cards(self, s) -> None:
        """Built again only when what the cards are made of changes: who is
        there, a name, the displays, the rights, the columns. What changes
        while a card stands - a device coming online or going offline, its
        round trip, 'last seen' - is set in place (_card_shows). Every card
        built again for that kept the window busy 0.12-0.24 s on the laptop
        (2026-12-23): a dozen widgets a card, each a window of its own on
        Windows. Nor does the page flicker at every look."""
        devs = [d for d in s.get("devices") or [] if not d["me"]]
        sig = tuple((d["name"], d["hub"], d.get("may_drive"),
                     d.get("may_be_driven"), d.get("rename_to"),
                     tuple(map(tuple, d["displays"]))) for d in devs) + \
            (s.get("role"), s.get("group"), s.get("can_manage"),
             getattr(self, "_dev_cols", 2))
        if sig != self._dev_sig:
            self._dev_sig = sig
            for w in self.dev_list.winfo_children():
                w.destroy()
            self._dev_rows = {}
            if not devs:
                self._empty_group(s)
                return
            cols = getattr(self, "_dev_cols", 2)
            for c in range(cols):
                self.dev_list.columnconfigure(c, weight=1, uniform="dev")
            for i, d in enumerate(devs):
                card = self._device_card(d, s)
                card.grid(row=i // cols, column=i % cols, sticky="nsew",
                          padx=(0 if i % cols == 0 else 12, 0), pady=(0, 12))
        for d in devs:
            row = self._dev_rows.get(d["name"])
            if row:
                self._card_shows(row, d)

    def _card_shows(self, row, d) -> None:
        """The part of a device's card that changes while it stands: its
        picture's colours and its state line - online or not, the round trip,
        when it was last seen. A new card gets it from here too, so a card
        changed in place shows just what one built afresh shows. Set only
        where it differs (Monitors.draw, put)."""
        C = self.C
        on = d["online"]
        row["pic"].draw(_parts(d), C["theirs"] if on else C["offline"],
                        C["theirs_fill"] if on else C["offline_fill"])
        put(row["state"], text=_device_state(d), fg=C["ok"] if on else C["faint"])

    def _empty_group(self, s) -> None:
        """No other devices yet: one line, one button."""
        C, F, kit = self.C, self.F, self.kit
        for c in range(3):
            self.dev_list.columnconfigure(c, weight=0, uniform="")
        card = tk.Frame(self.dev_list, bg=C["card"], highlightthickness=1,
                        highlightbackground=C["line"])
        card.grid(row=0, column=0, sticky="ew")
        self.dev_list.columnconfigure(0, weight=1)
        inner = tk.Frame(card, bg=C["card"], padx=18, pady=16)
        inner.pack(fill="x")
        words = tk.Frame(inner, bg=C["card"])
        words.pack(side="left", fill="x", expand=True)
        tk.Label(words, text="No other devices yet", font=F["h2"], bg=C["card"],
                 fg=C["ink"], anchor="w").pack(anchor="w")
        tk.Label(words, text="Add a computer to share this mouse and keyboard.",
                 font=F["body"], bg=C["card"], fg=C["dim"], anchor="w"
                 ).pack(anchor="w", pady=(3, 0))
        Button(inner, kit, "+  Add a device", self._add_device,
               kind="secondary").pack(side="right")

    def _device_card(self, d, s):
        C, F, kit = self.C, self.F, self.kit
        card = tk.Frame(self.dev_list, bg=C["card"], highlightthickness=1,
                        highlightbackground=C["line"])
        inner = tk.Frame(card, bg=C["card"])
        inner.pack(fill="both", expand=True, padx=14, pady=12)
        pic = Monitors(inner, kit)              # drawn by _card_shows, below
        pic.configure(bg=C["card"])
        pic.pack(side="left", padx=(0, 14))
        text = tk.Frame(inner, bg=C["card"])
        text.pack(side="left", fill="both", expand=True)
        top = tk.Frame(text, bg=C["card"])
        top.pack(fill="x")
        tk.Label(top, text=d["name"], font=F["h2"], bg=C["card"], fg=C["ink"],
                 anchor="w").pack(side="left")
        if d["hub"]:
            Pill(top, kit, "HUB", "accent2").pack(side="left", padx=(8, 0))
        n = len(d["displays"])
        sizes = ", ".join(f"{w}×{h}" for w, h in d["displays"])
        tk.Label(text, text=f"{n} display{'s' if n != 1 else ''}  ·  {sizes}",
                 font=F["small"], bg=C["card"], fg=C["dim"],
                 anchor="w").pack(fill="x", pady=(3, 0))
        state = tk.Label(text, font=F["small"], bg=C["card"], anchor="w")
        state.pack(fill="x")
        limits = _limits(d)
        if limits:
            tk.Label(text, text=limits, font=F["small"], bg=C["card"], fg=C["warn"],
                     anchor="w").pack(fill="x")
        if d.get("rename_to"):
            tk.Label(text, text="renamed · applies when online",
                     font=F["small"], bg=C["card"], fg=C["faint"],
                     anchor="w").pack(fill="x")
        self._dev_rows[d["name"]] = row = {"state": state, "pic": pic}
        self._card_shows(row, d)
        acts = tk.Frame(text, bg=C["card"])
        acts.pack(anchor="w", pady=(6, 0))
        Button(acts, kit, "Details", lambda n=d["name"]: self._details(n),
               kind="secondary", small=True).pack(side="left")
        manage = bool(s.get("can_manage"))
        if manage:
            Button(acts, kit, "Rename", lambda n=d["name"]: self._details(n, rename=True),
                   kind="ghost", small=True).pack(side="left", padx=(6, 0))
            if not (s.get("role") == "member" and d["hub"]):
                Button(acts, kit, "Remove", lambda n=d["name"]: self._remove_device(n),
                       kind="ghost", small=True).pack(side="left")
        # The whole card is one thing to click: it lights up under the pointer,
        # opens the details on a click, and offers everything on a right-click.
        parts = (card, inner, text, top, pic)
        for w in parts:
            w.bind("<Button-1>", lambda _e, n=d["name"]: self._details(n))
            w.bind("<Button-3>", lambda e, n=d["name"]: self._card_menu(e, n))
            w.bind("<Enter>", lambda _e, c=card: c.configure(
                highlightbackground=C["accent"]))
            w.bind("<Leave>", lambda e, c=card: self._card_leave(e, c))
            w.configure(cursor="hand2")
        return card

    def _card_leave(self, e, card) -> None:
        """Only when the pointer leaves the card itself, not one of its parts."""
        try:
            x, y = card.winfo_pointerxy()
            inside = card.winfo_containing(x, y)
        except (tk.TclError, KeyError):
            inside = None
        w = inside
        while w is not None and w is not card:
            w = getattr(w, "master", None)
        if w is not card:
            card.configure(highlightbackground=self.C["line"])

    def _card_menu(self, e, name) -> None:
        s = self._last or {}
        d = next((x for x in s.get("devices") or [] if x["name"] == name), {})
        manage = bool(s.get("can_manage"))

        def fill(m):
            m.add_command(label="Details…", command=lambda: self._details(name))
            m.add_command(label="Rename…",
                          command=lambda: self._details(name, rename=True),
                          state="normal" if manage else "disabled")
            m.add_command(label="Control rights…",
                          command=lambda: self._details(name),
                          state="normal" if manage and d.get("online") else "disabled")
            m.add_separator()
            can_remove = manage and not (s.get("role") == "member" and d.get("hub"))
            m.add_command(label="Remove from the group…",
                          command=lambda: self._remove_device(name),
                          state="normal" if can_remove else "disabled")
        self._menu = ui_menu.popup(self.root, self.kit, fill, e.x_root, e.y_root)

    # ========================================================== Arrangement
    def _arrange(self):
        C, F, kit = self.C, self.F, self.kit
        page = tk.Frame(self.stack, bg=C["panel"])
        box = tk.Frame(page, bg=C["panel"])
        box.pack(fill="both", expand=True, padx=26, pady=10)
        bar = tk.Frame(box, bg=C["panel"])
        bar.pack(fill="x", pady=(0, 10))
        Button(bar, kit, "In a row", lambda: self.arranger.tidy(),
               small=True).pack(side="left")
        Button(bar, kit, "In a column", lambda: self.arranger.stack(),
               small=True).pack(side="left", padx=6)
        # What can be done to the selected box: lit only when it applies.
        tk.Frame(bar, bg=C["line"], width=1, height=22).pack(side="left", padx=8)
        self.arr_btns = {}
        for what, text, tip in (
                ("copy", "Add copy", "Place this machine again - a doorway "
                                     "back to it, for wrapping round"),
                ("aspect", "Aspect ratio", "Back to the machine's own "
                                           "proportions"),
                ("actual", "Actual size", "One unit per pixel again")):
            b = Button(bar, kit, text, lambda w=what: self._arr_do(w), small=True)
            b.pack(side="left", padx=(0, 6))
            b.set_enabled(False)
            Tooltip(b, kit, tip)
            self.arr_btns[what] = b
        # No Apply: a change is in force - on every device - the moment the box
        # is let go. Reported: "changing arrangement in one device instantly
        # isn't synced with peers". Undo makes that safe to do.
        self.btn_undo = Button(bar, kit, "Undo", self._undo_arrangement, small=True)
        self.btn_undo.pack(side="right")
        self.btn_undo.set_enabled(False)
        self.arr_saved = tk.Label(bar, text="", font=F["small"], bg=C["panel"],
                                  fg=C["dim"])
        self.arr_saved.pack(side="right", padx=12)
        holder = tk.Frame(box, bg=C["surface"], highlightthickness=1,
                          highlightbackground=C["line"])
        holder.pack(fill="both", expand=True)
        self.arranger = ui_arrange.Arranger(holder, [], "?", palette=C, height=320,
                                            on_change=self._arranged,
                                            on_select=lambda _n: self._arr_text(),
                                            on_menu=self._arr_menu)
        info = tk.Frame(box, bg=C["panel"])
        info.pack(fill="x", pady=(10, 0))
        self.arr_info = self._wrap(label(info, kit, "", "body", "ink"))
        self.arr_info.configure(bg=C["panel"])
        self.arr_info.pack(anchor="w", fill="x")
        self.arr_problems = self._wrap(label(info, kit, "", "small", "bad"))
        self.arr_problems.configure(bg=C["panel"])
        self.arr_problems.pack(anchor="w", fill="x", pady=(4, 0))
        for w in info.winfo_children():
            w.configure(bg=C["panel"])
        hints = keys(info, kit, (("Drag", "move"), ("Handles", "resize"),
                                 ("← ↑ → ↓", "nudge"), ("Right-click", "more"),
                                 ("Ctrl+Z", "undo")))
        hints.pack(side="left", pady=(10, 0))
        legend = tk.Frame(info, bg=C["panel"])
        legend.pack(side="right", pady=(10, 0))
        line = tk.Canvas(legend, width=22, height=8, bg=C["panel"],
                         highlightthickness=0)
        line.create_line(2, 4, 20, 4, fill=C["cross"], width=3)
        line.pack(side="left")
        tk.Label(legend, text="pointer crosses here", font=F["small"],
                 bg=C["panel"], fg=C["dim"]).pack(side="left", padx=(6, 0))
        return page

    # ============================================================= Activity
    def _activity(self):
        C, F, kit = self.C, self.F, self.kit
        page = tk.Frame(self.stack, bg=C["panel"])
        box = tk.Frame(page, bg=C["panel"])
        box.pack(fill="both", expand=True, padx=26, pady=10)
        wrap = tk.Frame(box, bg=C["surface"], highlightthickness=1,
                        highlightbackground=C["line"])
        wrap.pack(fill="both", expand=True)
        self.log = tk.Text(wrap, wrap="word", font=F["mono"], relief="flat",
                           borderwidth=0, bg=C["surface"], fg=C["dim"],
                           insertbackground=C["ink"], padx=12, pady=10,
                           state="disabled", height=6,
                           selectbackground=C["line_hi"])
        bar = tk.Scrollbar(wrap, orient="vertical", command=self.log.yview,
                           bg=C["card"], troughcolor=C["surface"], relief="flat",
                           borderwidth=0, width=10)
        self.log.configure(yscrollcommand=bar.set)
        bar.pack(side="right", fill="y")
        self.log.pack(side="left", fill="both", expand=True)
        for tag, colour in (("bad", C["bad"]), ("warn", C["warn"]),
                            ("ok", C["ok"]), ("ts", C["faint"])):
            self.log.tag_configure(tag, foreground=colour)
        foot = tk.Frame(box, bg=C["panel"])
        foot.pack(fill="x", pady=(10, 0))
        self.logpath = self._wrap(label(foot, kit, "", "small", "faint"))
        self.logpath.configure(bg=C["panel"])
        self.logpath.pack(side="left", fill="x", expand=True)
        Button(foot, kit, "Open the log folder", self._open_log,
               small=True).pack(side="right")
        return page

    # ============================================================= Settings
    def _settings(self):
        C, F, kit = self.C, self.F, self.kit
        page, box = self._page()

        me = Card(box, kit, "This device")
        me.pack(fill="x")
        g = tk.Frame(me.body, bg=C["card"])
        g.pack(fill="x")
        self.node_name = self._row_field(g, "Device name", 0, "node")
        self.port = self._row_field(g, "Port", 1, "port")
        g.columnconfigure(1, weight=1)

        ctl = Card(box, kit, "Control")
        ctl.pack(fill="x", pady=(12, 0))
        tk.Label(ctl.body, text="What takes control", font=F["h3"], bg=C["card"],
                 fg=C["ink"]).pack(anchor="w")
        self.claim = tk.StringVar(value="motion")
        Segmented(ctl.body, kit, (("motion", "Moving the mouse"),
                                  ("click", "A click")),
                  self.claim, command=lambda: self.touched.add("claim")
                  ).pack(anchor="w", pady=(6, 12))
        self.may_drive = tk.BooleanVar(value=True)
        self.may_be_driven = tk.BooleanVar(value=True)
        for var, text, key in (
                (self.may_drive, "Can control other devices", "may_drive"),
                (self.may_be_driven, "Can be controlled", "may_be_driven")):
            row = tk.Frame(ctl.body, bg=C["card"])
            row.pack(fill="x", pady=3)
            Toggle(row, kit, var, command=lambda k=key: self.touched.add(k)
                   ).pack(side="left")
            tk.Label(row, text=text, font=F["body"], bg=C["card"],
                     fg=C["ink"]).pack(side="left", padx=10)
        # In force the moment it is flipped, like Start at login: it changes
        # nothing anyone could want to take back with a Save they forgot.
        self.find_shake = tk.BooleanVar(value=True)
        row = tk.Frame(ctl.body, bg=C["card"])
        row.pack(fill="x", pady=3)
        Toggle(row, kit, self.find_shake, command=self._set_find_shake
               ).pack(side="left")
        tk.Label(row, text="Shake the mouse to find the pointer", font=F["body"],
                 bg=C["card"], fg=C["ink"]).pack(side="left", padx=10)
        info(row, kit, "A quick shake darkens every screen but a circle round "
                       "the pointer - on whichever computer it is.").pack(side="left")
        self.notify = tk.BooleanVar(value=True)
        row = tk.Frame(ctl.body, bg=C["card"])
        row.pack(fill="x", pady=3)
        Toggle(row, kit, self.notify, command=self._set_notify).pack(side="left")
        tk.Label(row, text="Notify when a device connects or drops", font=F["body"],
                 bg=C["card"], fg=C["ink"]).pack(side="left", padx=10)
        info(row, kit, "The tray icon shows a notification when another device "
                       "connects or drops out.").pack(side="left")
        self.bangla = tk.BooleanVar(value=True)
        row = tk.Frame(ctl.body, bg=C["card"])
        row.pack(fill="x", pady=3)
        Toggle(row, kit, self.bangla, command=self._set_bangla).pack(side="left")
        tk.Label(row, text="Type Bangla from other keyboards (Avro, F12)",
                 font=F["body"], bg=C["card"], fg=C["ink"]).pack(side="left",
                                                                 padx=10)
        info(row, kit, "Where Avro Keyboard runs on this computer, F12 on another "
                       "computer's keyboard switches Bangla here, and the letters "
                       "come out as Avro types them. Avro cannot do this itself: "
                       "it ignores keys that arrive from another computer.").pack(
            side="left")

        # Full or Lite (features.py): in force the moment it is picked, and
        # the tray's "Lite mode" is the same switch.
        perf = Card(box, kit, "Performance")
        perf.pack(fill="x", pady=(12, 0))
        self.run_mode = tk.StringVar(value=features.FULL)
        row = tk.Frame(perf.body, bg=C["card"])
        row.pack(fill="x")
        Segmented(row, kit, ((features.FULL, "Full"), (features.LITE, "Lite")),
                  self.run_mode, command=self._set_run_mode).pack(side="left")
        info(row, kit, "Lite is for computers with little memory, 8 GB or less: "
                       "the heavier features are off. The mouse, the keyboard, "
                       "and copying text, images and files work as before. What "
                       "each mode turns on is under Developer options.").pack(
            side="left", padx=(8, 0))

        # Applied as soon as it is flipped, not by Save: it changes nothing in
        # the running program, and a switch that waits for a button reads as
        # broken.
        self.autostart = self.autostart_note = None
        if self._service:
            st = Card(box, kit, "Startup")
            st.pack(fill="x", pady=(12, 0))
            row = tk.Frame(st.body, bg=C["card"])
            row.pack(fill="x", pady=3)
            Dot(row, kit, size=8, colour=C["ok"]).pack(side="left", padx=(2, 10))
            tk.Label(row, text="Starts with the computer", font=F["body"],
                     bg=C["card"], fg=C["ink"]).pack(side="left")
            info(row, kit, "Nishro Link runs as a system service: before anyone "
                           "logs in, on the lock screen, and with this window "
                           "closed.").pack(side="left", padx=(8, 0))
        elif autostart.available():
            st = Card(box, kit, "Startup")
            st.pack(fill="x", pady=(12, 0))
            row = tk.Frame(st.body, bg=C["card"])
            row.pack(fill="x", pady=3)
            self.autostart = tk.BooleanVar(value=False)
            Toggle(row, kit, self.autostart, command=self._set_autostart
                   ).pack(side="left")
            tk.Label(row, text="Start at login", font=F["body"],
                     bg=C["card"], fg=C["ink"]).pack(side="left", padx=10)
            self.autostart_note = label(row, kit, "", "small", "dim")
            self.autostart_note.configure(bg=C["card"])
            self.autostart_note.pack(side="left", padx=(8, 0))

        look = Card(box, kit, "Appearance")
        look.pack(fill="x", pady=(12, 0))
        row = tk.Frame(look.body, bg=C["card"])
        row.pack(fill="x")
        tk.Label(row, text="Theme", font=F["body"], bg=C["card"],
                 fg=C["ink"]).pack(side="left", padx=(0, 14))
        Segmented(row, kit, THEMES, self._theme_var,
                  command=lambda: self.set_theme(self._theme_var.get())
                  ).pack(side="left")

        sec = Card(box, kit, "Security")
        sec.pack(fill="x", pady=(12, 0))
        g = tk.Frame(sec.body, bg=C["card"])
        g.pack(fill="x")
        self.password = self._row_field(g, "Group password", 0, "pin", show="•")
        g.columnconfigure(1, weight=1)
        info(g, kit, "Shared by every device in the group, and never sent over "
                     "the network - each side proves it knows it. Leave empty to "
                     "keep the current one.").grid(row=0, column=2, padx=(8, 0))
        for w in sec.body.winfo_children():
            if isinstance(w, tk.Label):
                w.configure(bg=C["card"])

        # A switch for each feature that costs something (features.py) - the
        # ones of the mode in force, which the heading names: each mode keeps
        # its own.
        dev = Card(box, kit, "Developer options")
        dev.pack(fill="x", pady=(12, 0))
        self.features_of = label(dev.body, kit, "", "small", "dim")
        self.features_of.pack(anchor="w", pady=(0, 4))
        self.feature_vars = {}
        for f in features.FEATURES:
            var = self.feature_vars[f.key] = tk.BooleanVar(value=f.full)
            row = tk.Frame(dev.body, bg=C["card"])
            row.pack(fill="x", pady=3)
            Toggle(row, kit, var, command=lambda k=f.key: self._set_feature(k)
                   ).pack(side="left")
            tk.Label(row, text=f.label, font=F["body"], bg=C["card"],
                     fg=C["ink"]).pack(side="left", padx=10)
            info(row, kit, f.about).pack(side="left")

        bar = tk.Frame(box, bg=C["panel"])
        bar.pack(fill="x", pady=14)
        Button(bar, kit, "Save", self._save, kind="primary").pack(side="left")
        return page

    def _row_field(self, parent, text, row, key, show=None):
        C, F = self.C, self.F
        tk.Label(parent, text=text, font=F["body"], bg=C["card"],
                 fg=C["dim"]).grid(row=row, column=0, sticky="w", pady=5,
                                   padx=(0, 14))
        e = field(parent, self.kit, show=show)
        e.grid(row=row, column=1, sticky="ew", pady=5, ipady=4)
        e.bind("<KeyRelease>", lambda _e, k=key: self.touched.add(k))
        return e

    # ================================================================ state
    def _poll(self) -> None:
        # after() keeps firing once rescheduled, and a callback that lands after
        # the window is gone prints 'invalid command name ..._poll' from inside
        # Tcl - noise that looks like a crash and is not one.
        if not self._alive:
            return
        if self.remote:
            from . import service
            if service.quit_asked_since(self._born):     # Quit, from the tray
                self.close()
                return
        try:
            self._render(self.api.status())
        except Exception as e:
            try:
                put(self.subtitle, text=f"cannot read status: {e!r}")
            except tk.TclError:
                return
        self._poll_id = self.root.after(POLL_MS, self._poll)

    def _render(self, s: dict) -> None:
        # It looks again every POLL_MS, and Tk redraws a widget at every
        # configure, even to what it already shows: here only what changed is
        # set (ui_kit.put), or a window nobody touches costs a tenth to a
        # quarter of a core (seen on the laptop, 2026-12-23).
        C = self.C
        self._last = s
        self.help_page.show(s)
        devs = s.get("devices") or []
        online = sum(1 for d in devs if d["online"])
        put(self.subtitle, text=f"{s['node']}  ·  {_role_words(s)}  ·  "
                                f"{online} of {len(devs)} online")
        text, tone = _chip(s)
        self.chip.set(text, tone)
        on = bool(s["enabled"])
        if self.sharing.get() != on:
            self.sharing.set(on)
        put(self.sharing_label, text="Sharing on" if on else "Sharing off",
            fg=C["ink"] if on else C["dim"])
        game = bool(s.get("game"))
        if self.game.get() != game:
            self.game.set(game)
        self._notices(s)

        setup = s.get("setup")
        shown = self.setup_box.winfo_manager() == "pack"
        if setup and not shown:
            self.setup_box.pack(fill="x", padx=26, pady=(6, 0), before=self.stack)
        elif not setup and shown:
            self.setup_box.pack_forget()
        if setup:
            put(self.setup_text, text=(
                "Almost ready - log out and back in once" if setup.get("relogin")
                else "Keyboard and mouse access needed"))
            self.setup_info.tip.set(" ".join(setup["problems"]))
            if setup.get("fixable"):
                if not self.setup_btn.winfo_manager():
                    self.setup_btn.pack(side="right", padx=12)
            elif self.setup_btn.winfo_manager():
                self.setup_btn.pack_forget()

        blocked = bool(s.get("firewall_blocked"))
        shown = self.fw_box.winfo_manager() == "pack"
        if blocked and not shown:
            self.fw_box.pack(fill="x", padx=26, pady=(6, 0), before=self.stack)
        elif not blocked and shown:
            self.fw_box.pack_forget()
        public = s.get("network_public") or []
        shown = self.net_box.winfo_manager() == "pack"
        if public:
            names = ", ".join(public)
            put(self.net_text, text=f"{names} is a public network - Windows "
                                    f"keeps other devices out")
            self.net_info.tip.set(
                f"Windows calls {names} a public network, and Nishro Link is "
                f"allowed only on private ones, so other devices cannot connect "
                f"to this one. If it is your own home or work network, make it "
                f"private.")
            if not shown:
                self.net_box.pack(fill="x", padx=26, pady=(6, 0), before=self.stack)
        elif shown:
            self.net_box.pack_forget()

        # ---- overview
        put(self.hero_name, fg=C["accent"] if s["holder"] else C["faint"])
        self.hero_pill.set("YOU" if s["holds"] else
                           ("DRIVING" if s["holder"] else "IDLE"),
                           "accent" if s["holds"] else "dim")
        cur = s["cursor"]
        self._hero_words = (s["node"] if s["holds"] else (s["holder"] or "nobody"),
                            f"Pointer on {cur['screen']}"
                            + ("  ·  keyboard follows it" if cur["remote"] else ""))
        self._fit_hero()                # after the pill: the name has what it leaves
        self.m_online.set(f"{online} / {len(devs)}",
                          "ok" if online > 1 else "dim")
        rtts = [p["rtt_ms"] for p in s.get("peers") or [] if p.get("rtt_ms")]
        self.m_rtt.set(f"{min(rtts):.1f} ms" if rtts else "—")
        self.m_mouse.set("forwarded" if s["suppress"]["mouse"] else "local",
                         "accent" if s["suppress"]["mouse"] else "ink")
        self.m_kbd.set("forwarded" if s["suppress"]["keyboard"] else "local",
                       "accent" if s["suppress"]["keyboard"] else "ink")
        for key, (value, tone, tip) in _status(s).items():
            dot, lb, tipw = self.status_rows[key]
            dot.set(C.get(tone, C["dim"]) if tone != "dim" else C["faint"])
            put(lb, text=value)
            tipw.tip.set(tip or "")
            if tip and not tipw.winfo_manager():
                tipw.pack(side="left", padx=(TIP_GAP, 0))   # in the room kept for it
            elif not tip and tipw.winfo_manager():
                tipw.pack_forget()
        live = [d["name"] for d in devs if d["online"]] or [s["node"]]
        placement = s.get("placement") or []
        if self._pending is not None:
            # Applied from here: keep what was dragged on screen until the
            # program echoes it back, or it would flick to the old one between.
            boxes, when = self._pending
            if _same_boxes(placement, boxes) or time.monotonic() - when > 3:
                self._pending = None
                self.arranger.dirty = False
        if self._pending is None:
            self._in_force = placement
        for arr in (self.preview, self.arranger):
            arr.node = s["node"]
            arr.set_boxes(placement)
            arr.set_online(live)
        self._arr_text()

        alone = s.get("role") == "alone"
        shown = self.start_card.winfo_manager() == "pack"
        if alone and not shown:
            self.start_card.pack(fill="x", pady=(0, 12), before=self.top_row)
        elif not alone and shown:
            self.start_card.pack_forget()

        # ---- devices
        self._me_card(s, devs)
        self._device_cards(s)
        if self.page == "devices":
            self._search_nearby()

        # ---- settings
        claim = s["policy"].get("claim", "motion")
        if "claim" not in self.touched and self.claim.get() != claim:
            self.claim.set(claim)       # a set runs its traces, same value or not
        if "node" not in self.touched:
            self._replace(self.node_name, s["node"])
        if "port" not in self.touched:
            self._replace(self.port, str(s["port"]))
        for key in ("may_drive", "may_be_driven"):
            var, value = getattr(self, key), bool(s["policy"].get(key, True))
            if key not in self.touched and var.get() != value:
                var.set(value)
        if "find_on_shake" in s and self.find_shake.get() != s["find_on_shake"]:
            self.find_shake.set(bool(s["find_on_shake"]))
        if "notify" in s and self.notify.get() != s["notify"]:
            self.notify.set(bool(s["notify"]))
        if "bangla_phonetic" in s and self.bangla.get() != s["bangla_phonetic"]:
            self.bangla.set(bool(s["bangla_phonetic"]))
        if "features" in s:
            lite = s.get("mode") == features.LITE
            if self.run_mode.get() != s.get("mode"):
                self.run_mode.set(features.LITE if lite else features.FULL)
            of = "In Lite mode" if lite else "In Full mode"
            if self.features_of.cget("text") != of:
                self.features_of.configure(text=of)
            for key, var in self.feature_vars.items():
                on = bool(s["features"].get(key))
                if var.get() != on:
                    var.set(on)
        if self.autostart is not None:
            a = s.get("autostart") or {}
            if self.autostart.get() != bool(a.get("on")):
                self.autostart.set(bool(a.get("on")))
            note = _autostart_note(a)
            if self.autostart_note.cget("text") != note:
                self.autostart_note.configure(text=note)

        # ---- activity
        lines = s.get("log", [])
        body = "\n".join(lines)
        if body != self.log.get("1.0", "end-1c"):
            at_end = self.log.yview()[1] > 0.99
            self.log.configure(state="normal")
            self.log.delete("1.0", "end")
            for i, line in enumerate(lines):
                if i:
                    self.log.insert("end", "\n")
                self.log.insert("end", line, _tone(line))
            self.log.configure(state="disabled")
            if at_end:
                self.log.see("end")
        put(self.logpath, text=f"Also written to {_log_path(self._service)}")

    @staticmethod
    def _replace(entry, value):
        if entry.get() != value:
            entry.delete(0, "end")
            entry.insert(0, value)

    # ================================================================= help
    def _help(self):
        page, box = self._page()
        self.help_page = ui_help.HelpPage(
            box, self.kit, icon=getattr(self, "_icon_by_px", {}).get(64),
            add=self._add_device, copy=self._copy_text, browse=self._browse,
            log=self._open_log)
        return page

    def _copy_text(self, text) -> None:
        try:
            self.root.clipboard_clear()
            self.root.clipboard_append(text)
            self._toast("Details copied.", "ok")
        except tk.TclError:
            pass

    def _browse(self, url) -> None:
        import webbrowser
        try:
            webbrowser.open(url)
        except Exception as e:
            self._say(f"Could not open {url}: {e}", self.C["bad"])

    # ============================================================== actions
    def _toggle(self) -> None:
        on = bool(self.sharing.get())
        self.api.command("/api/enable" if on else "/api/disable", {})
        self._poll_now()

    def _toggle_game(self) -> None:
        self.api.command("/api/game", {"on": bool(self.game.get())})
        self._poll_now()

    def _confirm(self, title, text) -> bool:
        """A yes/no question. One place, so the tests can answer it."""
        return messagebox.askokcancel(title, text, parent=self.root)

    # ------------------------------------------------------------ this device
    def _me_card(self, s, devs) -> None:
        C = self.C
        role, group = s.get("role"), s.get("group")
        if not self._renaming:
            put(self.me_name, text=s["node"])
        put(self.me_cred_name, text=s["node"])
        me = next((d for d in devs if d["me"]), None)
        if me:
            sig = tuple(map(tuple, _parts(me)))
            if getattr(self, "_me_sig", None) != sig:
                self._me_sig = sig
                self.me_pic.draw(_parts(me), C["mine"], C["mine_fill"])
        others = [d for d in devs if not d["me"]]
        if role == "alone":
            self.me_pill.set("ON ITS OWN", "dim")
            meta = "Not in a group yet"
        elif role == "hub":
            self.me_pill.set("HUB", "accent2")
            meta = f"Hub  ·  {len(others) + 1} devices"
        else:
            self.me_pill.set("MEMBER", "accent")
            meta = (f"In {group}'s group  ·  "
                    + ("connected" if s["connected"] else "not connected"))
        put(self.me_role, text=meta)
        if self.page == "devices" or not self.me_password.cget("text") or \
                time.monotonic() - self._pw_at > 5:
            self._pw_at = time.monotonic()
            pw = (self.api.command("/api/password", {}) or {}).get("pin", "")
            if self.me_password.cget("text") != pw:
                self.me_password.configure(text=pw)
        self.btn_new_pw.set_enabled(role != "member")
        self.me_hint.tip.set("Enter this name and password on the other device to "
                             "pair. Case, spaces and dashes are ignored.")
        self.new_pw_tip.set(
            f"Only {group}, the hub, can change the group's password."
            if role == "member" else
            "Make a new password. Connected devices receive it automatically.")
        if role == "member":
            if not self.btn_leave.winfo_manager():
                self.btn_leave.pack(side="left")
        elif self.btn_leave.winfo_manager():
            self.btn_leave.pack_forget()
        n = len(others)
        self.dev_count.set(str(n) if n else "", "dim")

        headline, detail, fix = _connection_problem(s)
        shown = self.me_problem.winfo_manager() == "pack"
        if headline and not shown:
            self.me_problem.pack(fill="x", pady=(12, 0), before=self.me_actions)
        elif not headline and shown:
            self.me_problem.pack_forget()
        if headline:
            put(self.me_problem_text, text=headline)
            self.me_problem_info.tip.set(detail or "")
            if fix and not self.me_problem_btn.winfo_manager():
                self.me_problem_btn.pack(side="right", padx=12)
            elif not fix and self.me_problem_btn.winfo_manager():
                self.me_problem_btn.pack_forget()

    # ---------------------------------------------------------- editing
    def _details(self, name, rename=False) -> None:
        d = ui_device.DeviceDetails(self.root, self.api, self.C, name,
                                    confirm=self._confirm,
                                    on_change=self._devices_changed)
        self._dialogs.append(d)
        if rename:
            d._start_rename()
        return d

    def _me_details(self) -> None:
        self._details((self._last or {}).get("node") or self.me_name.cget("text"))

    def _devices_changed(self) -> None:
        self._dev_sig = None
        self._poll_now()

    def _rename_me(self) -> None:
        """This device's name, edited where it is shown."""
        kit = self.kit
        if self._renaming:
            return
        self._renaming = True
        self.me_name.pack_forget()
        self.me_pill.pack_forget()
        self.btn_rename_me.pack_forget()
        self.btn_me_details.pack_forget()
        self.f_me_name = field(self.me_name_row, kit, width=20)
        self.f_me_name.configure(font=self.F["h2"])
        self.f_me_name.insert(0, self.me_name.cget("text"))
        self.f_me_name.select_range(0, "end")
        self.f_me_name.pack(side="left", ipady=3)
        self.f_me_name.focus_set()
        self._me_save = Button(self.me_name_row, kit, "Save", self._rename_me_save,
                               kind="primary", small=True)
        self._me_save.pack(side="left", padx=(8, 0))
        self._me_cancel = Button(self.me_name_row, kit, "Cancel",
                                 self._rename_me_done, kind="ghost", small=True)
        self._me_cancel.pack(side="left", padx=(4, 0))
        self.f_me_name.bind("<Return>", lambda _e: self._rename_me_save())
        self.f_me_name.bind("<Escape>", lambda _e: self._rename_me_done())

    def _rename_me_save(self) -> None:
        r = self.api.command("/api/rename", {"new": self.f_me_name.get()}) or {}
        if r.get("error"):
            self._toast(r["error"][:1].upper() + r["error"][1:], "bad")
            self.f_me_name.focus_set()
            return
        self._rename_me_done()
        self._toast(f"This device is called {self.me_name.cget('text')} now.", "ok")

    def _rename_me_done(self) -> None:
        for w in (self.f_me_name, self._me_save, self._me_cancel):
            w.destroy()
        self._renaming = False
        self.me_name.pack(side="left")
        self.me_pill.pack(side="left", padx=10)
        self.btn_me_details.pack(side="right")
        self.btn_rename_me.pack(side="right")
        self._poll_now()

    # ----------------------------------------------------------- nearby
    def _search_nearby(self, force=False) -> None:
        """Look for devices on the network every few seconds while the Devices
        page is open - off the Tk thread, a search takes about a second."""
        if self._nearby_busy or (not force and
                                 time.monotonic() - self._nearby_at < 8):
            return
        self._nearby_busy = True
        self._nearby_at = time.monotonic()
        self.btn_nearby.set_enabled(False)
        box = []
        threading.Thread(target=lambda: box.append(self._safe_search()),
                         daemon=True).start()

        def wait():
            if not self._alive:
                return
            if not box:
                self.root.after(150, wait)
                return
            self._nearby_busy = False
            self._nearby_at = time.monotonic()
            try:
                self.btn_nearby.set_enabled(True)
            except tk.TclError:
                return
            self._nearby = box[0]
            self._show_nearby()
        wait()

    def _safe_search(self):
        try:
            return list((self._nearby_search() or {}).get("devices") or [])
        except Exception:
            return []

    def _show_nearby(self) -> None:
        C, F, kit = self.C, self.F, self.kit
        s = self._last or {}
        me = {"role": s.get("role"), "group": s.get("group"),
              "members": s.get("members") or [], "connected": s.get("connected")}
        rows = []
        for f in self._nearby or []:
            what, tone, action, mode, target = ui_pair.row_action(f, me)
            if what == "In this group":
                continue
            rows.append((f, what, tone, action, mode, target))
        sig = repr(rows)
        if sig == self._nearby_sig:
            return
        self._nearby_sig = sig
        for w in self.nearby_list.winfo_children():
            w.destroy()
        if not rows:
            tk.Label(self.nearby_list, text="  No devices found nearby",
                     font=F["body"], bg=C["card"], fg=C["dim"]).pack(anchor="w",
                                                                     pady=10)
            return
        for i, (f, what, tone, action, mode, target) in enumerate(rows):
            if i:
                tk.Frame(self.nearby_list, bg=C["line"], height=1).pack(fill="x")
            row = tk.Frame(self.nearby_list, bg=C["card"], padx=12, pady=9)
            row.pack(fill="x")
            dot = tk.Canvas(row, width=10, height=10, highlightthickness=0,
                            bg=C["card"])
            dot.create_oval(1, 1, 9, 9, outline="",
                            fill=C["ok"] if f.get("waiting") else C["faint"])
            dot.pack(side="left", padx=(0, 10))
            tk.Label(row, text=f.get("name"), font=F["h3"], bg=C["card"],
                     fg=C["ink"]).pack(side="left")
            tk.Label(row, text="  " + what, font=F["small"], bg=C["card"],
                     fg=C.get(tone, C["dim"])).pack(side="left")
            if action:
                Button(row, kit, action,
                       lambda m=mode, t=target: self._add_device(start=(m, t)),
                       kind="primary" if mode == "invite" else "secondary",
                       small=True).pack(side="right")
        if me["role"] == "hub" and any(r[3] is None and r[1] != "Sharing is off"
                                       for r in rows):
            tk.Label(self.nearby_list,
                     text="  A hub can add devices, but can't join another group.",
                     font=F["small"], bg=C["card"], fg=C["faint"]
                     ).pack(anchor="w", pady=(0, 8))

    def _copy_password(self) -> None:
        pw = self.me_password.cget("text")
        try:
            self.root.clipboard_clear()
            self.root.clipboard_append(pw)
            self._toast("Password copied.", "ok")
        except tk.TclError:
            pass

    def _new_password(self) -> None:
        if not self._confirm(
                "New password",
                "Make a new password for this group?\n\nThe devices connected now "
                "get it automatically. Any that are switched off will ask for it "
                "when they come back."):
            return
        r = self.api.command("/api/password", {"new": True}) or {}
        if r.get("error"):
            return self._toast(r["error"], "bad")
        self.me_password.configure(text=r.get("pin", ""))
        self._toast("New password made and given to the connected devices.", "ok")
        self._poll_now()

    def _repair(self) -> None:
        """This device's password stopped working: type the group's new one."""
        s = self._last or {}
        self._dialogs.append(ui_pair.AddDevice(
            self.root, self.api, self.C, on_done=lambda r: self._poll_now(),
            on_arrange=lambda: self.show_page("arrange"),
            start=("join", s.get("group") or s.get("peer"))))

    def _set_autostart(self) -> None:
        r = self.api.command("/api/autostart", {"on": bool(self.autostart.get())})
        if not r.get("ok"):
            self._say(f"Could not change starting at login: {r.get('error')}",
                      self.C["bad"])
        self._poll_now()

    def _fix_firewall(self) -> None:
        """Hand over to Windows' own elevation prompt, off the Tk thread - it
        waits for a person to answer, and the window must not freeze meanwhile."""
        self.fw_btn.set_enabled(False)
        self._say("Windows will ask for permission - answer Yes to allow "
                  "Nishro Link on private networks.", self.C["warn"])
        done = []
        threading.Thread(target=lambda: done.append(
            self.api.command("/api/firewall", {}) or {}), daemon=True).start()

        def wait():
            if not self._alive:
                return
            if not done:
                self.root.after(200, wait)
                return
            r = done[0]
            try:
                self.fw_btn.set_enabled(True)
            except tk.TclError:
                return
            if r.get("ok"):
                self._say("Allowed. Other devices can find and reach this one now.",
                          self.C["ok"])
            elif r.get("declined"):
                self._say("Nothing was changed - the permission prompt was declined.",
                          self.C["dim"])
            else:
                self._say("Windows still reports a block: "
                          + "; ".join(r.get("blocked") or []), self.C["bad"])
            self._poll_now()
        wait()

    def _fix_network(self) -> None:
        """Windows' own elevation prompt, run by this window - never by the
        service, which could change the network without anyone being asked -
        and off the Tk thread, which must not freeze while a person answers."""
        from . import runtime
        names = list((self._last or {}).get("network_public") or [])
        if not names:
            return
        self.net_btn.set_enabled(False)
        self._say(f"Windows will ask for permission - answer Yes to make "
                  f"{', '.join(names)} a private network.", self.C["warn"])
        done = []

        def work():
            ok = runtime.make_private(names)
            done.append((ok, self.api.command("/api/network", {}) or {}))
        threading.Thread(target=work, daemon=True).start()

        def wait():
            if not self._alive:
                return
            if not done:
                self.root.after(200, wait)
                return
            ok, r = done[0]
            try:
                self.net_btn.set_enabled(True)
            except tk.TclError:
                return
            if not r.get("network_public"):
                self._say("Done. Other devices can connect to this one now.",
                          self.C["ok"])
            elif not ok:
                self._say("Nothing was changed - the permission prompt was declined.",
                          self.C["dim"])
            else:
                self._say("Windows still calls it a public network.", self.C["bad"])
            self._poll_now()
        wait()

    def _fix_setup(self) -> None:
        """The desktop's password prompt, off the Tk thread - it waits for a
        person, and the window must not freeze meanwhile."""
        self.setup_btn.set_enabled(False)
        self._say("Your computer will ask for your password.", self.C["warn"])
        done = []
        threading.Thread(target=lambda: done.append(
            self.api.command("/api/setup", {}) or {}), daemon=True).start()

        def wait():
            if not self._alive:
                return
            if not done:
                self.root.after(200, wait)
                return
            r = done[0]
            try:
                self.setup_btn.set_enabled(True)
            except tk.TclError:
                return
            if r.get("ok"):
                self._say("Done. Log out and back in once, then open Nishro Link "
                          "again.", self.C["ok"])
            elif r.get("declined"):
                self._say("Nothing was changed - the password prompt was closed.",
                          self.C["dim"])
            else:
                self._say(f"Setup did not finish: {r.get('error', 'unknown error')}",
                          self.C["bad"])
            self._poll_now()
        wait()

    def _find_pointer(self) -> None:
        self.api.command("/api/find", {})

    def _set_find_shake(self) -> None:
        r = self.api.command("/api/config",
                             {"find_on_shake": bool(self.find_shake.get())}) or {}
        if r.get("error"):
            self._say(r["error"], self.C["bad"])
        self._poll_now()

    def _set_notify(self) -> None:
        r = self.api.command("/api/config", {"notify": bool(self.notify.get())}) or {}
        if r.get("error"):
            self._say(r["error"], self.C["bad"])
        self._poll_now()

    def _set_bangla(self) -> None:
        r = self.api.command("/api/config",
                             {"bangla_phonetic": bool(self.bangla.get())}) or {}
        if r.get("error"):
            self._say(r["error"], self.C["bad"])
        self._poll_now()

    def _set_run_mode(self) -> None:
        self._set_now({"mode": self.run_mode.get()})

    def _set_feature(self, key: str) -> None:
        self._set_now({"features": {key: bool(self.feature_vars[key].get())}})

    def _set_now(self, body: dict) -> None:
        r = self.api.command("/api/config", body) or {}
        if r.get("error"):
            self._say(r["error"], self.C["bad"])
        self._poll_now()

    def _release(self) -> None:
        self.api.command("/api/release", {})
        self._say("Released - this machine's mouse and keyboard are yours again.",
                  self.C["ok"])
        self._poll_now()

    def _reconnect(self) -> None:
        r = self.api.command("/api/reconnect", {}) or {}
        if r.get("error"):
            self._say(r["error"], self.C["bad"])
        elif r.get("links"):
            self._say("Reconnecting…", self.C["ok"])
        else:
            self._say("Not connected to another computer - the clipboard starts fresh.",
                      self.C["ok"])
        self._poll_now()

    def _add_device(self, start=None) -> None:
        d = ui_pair.AddDevice(self.root, self.api, self.C,
                              on_done=lambda r: self._devices_changed(),
                              on_arrange=lambda: self.show_page("arrange"),
                              start=start)
        self._dialogs.append(d)
        return d

    # ---------------------------------------------------------------- theme
    def set_theme(self, mode) -> None:
        """System, Light or Dark: kept for next time, and in force at once."""
        if mode not in ui_theme.MODES:
            return
        ui_theme.save_pref(mode)
        self.theme_pref = mode
        if self._theme_var.get() != mode:
            self._theme_var.set(mode)
        if ui_theme.resolve(mode) != ui_theme.current():
            self._rebuild()

    def _rebuild(self) -> None:
        """Draw the whole window again in the theme now chosen. Everything on
        it comes from the status poll, so nothing is lost but open dialogs."""
        page = self.page or "overview"
        for d in self._dialogs:
            try:
                d.close()
            except Exception:
                pass
        self._dialogs = []
        if sys.platform == "win32":
            # Out of sight while it is redrawn: not a window being torn down
            # and put back piece by piece, but one theme, then the other.
            self.root.attributes("-alpha", 0.0)
        ui_theme.apply(self.root, self.theme_pref)
        self.C = ui_theme.palette(self.root)
        self.kit = Kit(self.C, self.F)
        for w in list(self.root.winfo_children()):
            w.destroy()
        self._wrapped, self._dev_rows, self._toasts = [], {}, []
        self._dev_sig = self._me_sig = self._nearby_sig = None
        self.__dict__.pop("_dev_cols", None)
        self._renaming = False
        self.page = None
        self.root.configure(bg=self.C["bg"])
        self._build()
        self.show_page(page)
        self._reflow()
        if self._last:
            self._render(self._last)
        ui_theme.title_bar(self.root, repaint=False)
        if sys.platform == "win32":
            ui_theme.paint(self.root)           # the new theme painted, unseen
            self.root.attributes("-alpha", 1.0)

    def _leave(self) -> None:
        group = (self._last or {}).get("group") or "the"
        if not self._confirm(
                "Leave the group",
                f"Leave {group}'s group?\n\nThis device stops sharing with the "
                f"others and gets a password of its own. To come back, add it "
                f"again."):
            return
        r = self.api.command("/api/leave", {}) or {}
        if r.get("error"):
            self._toast(r["error"], "bad")
        self._dev_sig = None
        self._poll_now()

    def _remove_device(self, name) -> None:
        online = any(d["name"] == name and d["online"]
                     for d in (self._last or {}).get("devices") or [])
        if not self._confirm(
                "Remove device",
                f"Remove {name} from the group?\n\n"
                + (f"{name} is disconnected now and forgets this group."
                   if online else
                   f"{name} is switched off; it is told when it comes back.")
                + " To add it again, you will need the password it shows."):
            return
        r = self.api.command("/api/remove", {"name": name}) or {}
        self._toast(r.get("error") or f"{name} removed from the group.",
                    "bad" if r.get("error") else "dim")
        self._dev_sig = None
        self._poll_now()

    def _arranged(self, boxes) -> None:
        """A box was dropped or nudged: in force at once, on every device. A
        short wait first, so a run of arrow-key nudges is one change."""
        self._arr_text()
        if self._apply_id is not None:
            try:
                self.root.after_cancel(self._apply_id)
            except tk.TclError:
                pass
        self._apply_id = self.root.after(250, self._apply_arrangement)

    def _arr_text(self) -> None:
        """What the arrangement means, in words: the selected machine, and
        anything wrong - so nobody has to work it out from the picture."""
        put(self.arr_info, text=self.arranger.describe())
        problems = self.arranger.problems()
        put(self.arr_problems, text="\n".join("⚠  " + p for p in problems))
        for what, b in self.arr_btns.items():
            b.set_enabled(self.arranger.can(what))

    def _arr_do(self, what) -> None:
        a = self.arranger
        {"copy": a.add_copy, "remove_copy": a.remove_copy,
         "aspect": a.keep_aspect, "actual": a.actual_size}[what]()
        self._arr_text()

    def _arr_menu(self, e) -> None:
        """Right-click on a box: everything that can be done to it."""
        a = self.arranger
        if a.selected is None:
            return
        name = a.selected if isinstance(a.selected, str) else a.selected[0]
        state = lambda w: "normal" if a.can(w) else "disabled"   # noqa: E731

        def fill(m):
            m.add_command(label=f"Add a copy of {name}", state=state("copy"),
                          command=lambda: self._arr_do("copy"))
            m.add_command(label="Remove this copy", accelerator="Delete",
                          state=state("remove_copy"),
                          command=lambda: self._arr_do("remove_copy"))
            m.add_separator()
            m.add_command(label="Back to aspect ratio", state=state("aspect"),
                          command=lambda: self._arr_do("aspect"))
            m.add_command(label="Actual size", state=state("actual"),
                          command=lambda: self._arr_do("actual"))
        self._menu = ui_menu.popup(self.root, self.kit, fill, e.x_root, e.y_root)

    def _apply_arrangement(self, boxes=None, undoing=False) -> None:
        self._apply_id = None
        boxes = boxes or self.arranger.boxes
        before = self._in_force
        r = self.api.command("/api/placement", {"boxes": boxes}) or {}
        C = self.C
        if r.get("error"):
            self.arr_saved.configure(text=r["error"][:1].upper() + r["error"][1:],
                                     fg=C["bad"])
            self.arranger.dirty = False       # back to what is in force
            self._pending = None
            self._poll_now()
            return
        if before and not undoing and not _same_boxes(before, boxes):
            self._undo.append(before)
            del self._undo[:-30]
        self._pending = (boxes, time.monotonic())
        self._in_force = boxes
        self.btn_undo.set_enabled(bool(self._undo))
        s = self._last or {}
        if s.get("role") == "member":
            text = f"Sent to {s.get('group')}, which applies it on every device."
        elif s.get("connected"):
            text = "Applied on every connected device."
        else:
            text = "Applied. The others get it when they connect."
        self.arr_saved.configure(text=("Undone. " if undoing else "") + text,
                                 fg=C["ok"])

    def _undo_arrangement(self) -> None:
        if not self._undo:
            return
        boxes = self._undo.pop()
        self.arranger.dirty = True
        self.arranger.desk = ui_arrange._desk.place(self.arranger.node,
                                                    [dict(b) for b in boxes])
        self.arranger.redraw()
        self._apply_arrangement(boxes, undoing=True)
        self.btn_undo.set_enabled(bool(self._undo))

    def _save(self) -> None:
        body = {"claim": self.claim.get(),
                "node": self.node_name.get(), "port": self.port.get(),
                "may_drive": self.may_drive.get(),
                "may_be_driven": self.may_be_driven.get()}
        if self.password.get():
            body["pin"] = self.password.get()
        r = self.api.command("/api/config", body) or {}
        if r.get("error"):
            return self._say(r["error"], self.C["bad"])
        self.touched.clear()
        self.password.delete(0, "end")
        pending = r.get("needs_reconnect") or []
        if pending:
            self._say("Saved. Still to take effect: " + ", ".join(pending),
                      self.C["warn"])
        else:
            self._say("Saved and applied.", self.C["ok"])
        self._poll_now()

    def _open_log(self) -> None:
        folder = os.path.dirname(_log_path(self._service))
        try:
            if sys.platform == "win32":
                os.startfile(folder)               # noqa: S606 - a folder we own
            else:
                import subprocess
                subprocess.Popen(["xdg-open", folder])
        except Exception as e:
            self._say(f"Could not open {folder}: {e}", self.C["bad"])

    def hide(self) -> None:
        """Keep linking, put the window away. Launching it again brings it back.

        Explicit rather than hijacking the X button: someone who closes a window
        expects the program to stop, and a thing that silently keeps capturing
        your keyboard after you closed it would be worse than a button that says
        what it does."""
        self.root.withdraw()

    def show(self) -> None:
        """Called when a second launch signals us. Safe from any thread."""
        self.root.after(0, self._raise)

    def _raise(self) -> None:
        self.root.deiconify()
        self.root.lift()
        try:
            self.root.focus_force()
        except tk.TclError:
            pass

    def _quit(self) -> None:
        if self.remote:
            self.close()              # the service goes on; so does sharing
            return
        if not messagebox.askokcancel(
                "Quit Nishro Link",
                "Stop sharing and quit?\n\n"
                "Every machine goes back to its own mouse and keyboard."):
            return
        self.close()

    def _quit_all(self) -> None:
        """Quit Nishro Link, fully: the service stops - sharing too, and its
        use at the sign-in screen - and this person's tray and windows close.
        Opening Nishro Link starts it all again; so does a restart."""
        if not self.remote:
            self._quit()                  # this window's process is the engine
            return
        if not messagebox.askokcancel(
                "Quit Nishro Link",
                "Quit Nishro Link?\n\nSharing stops on this computer - also at "
                "the sign-in screen - until you open Nishro Link again or "
                "restart the computer.", parent=self.root):
            return
        self._say("Stopping Nishro Link…", self.C["dim"])
        from . import service
        done = []
        threading.Thread(target=lambda: done.append(service.quit_everything()),
                         daemon=True).start()

        def wait():
            if not self._alive:
                return
            if not done:
                self.root.after(200, wait)
                return
            if done[0].get("ok"):
                self.close()
            else:
                self._say(f"Could not quit: {done[0].get('error')}", self.C["bad"])
        wait()

    def close(self) -> None:
        """Stop polling, then tear the window down - in that order."""
        self._alive = False
        for attr in ("_poll_id", "_msg_id"):
            after = getattr(self, attr)
            if after is not None:
                try:
                    self.root.after_cancel(after)
                except tk.TclError:
                    pass
                setattr(self, attr, None)
        if self.on_quit:
            self.on_quit()
        try:
            self.root.destroy()
        except tk.TclError:
            pass

    def _notices(self, s) -> None:
        """Show what has happened since the last look, once each."""
        evs = s.get("events") or []
        if self._seen_event is None:
            # Not what happened before the window opened: that is old news.
            self._seen_event = max((e["id"] for e in evs), default=0)
            return
        for e in evs:
            if e["id"] > self._seen_event:
                self._seen_event = e["id"]
                self._toast(e["text"], e.get("tone", "dim"))

    def _toast(self, text, tone="dim") -> None:
        C, F = self.C, self.F
        t = tk.Frame(self.toasts, bg=C["card_hi"], highlightthickness=1,
                     highlightbackground=C["line_hi"])
        tk.Frame(t, bg=C.get(tone, C["dim"]) if tone != "dim" else C["accent"],
                 width=4).pack(side="left", fill="y")
        tk.Label(t, text=text, font=F["small"], bg=C["card_hi"], fg=C["ink"],
                 wraplength=300, justify="left", anchor="w", padx=12,
                 pady=10).pack(side="left")
        x = tk.Label(t, text="×", font=F["body"], bg=C["card_hi"], fg=C["dim"],
                     cursor="hand2", padx=8)
        x.pack(side="right", anchor="n")
        x.bind("<Button-1>", lambda _e: self._drop_toast(t))
        t.pack(side="top", anchor="e", pady=(6, 0))
        self._toasts.append(t)
        while len(self._toasts) > 3:
            self._drop_toast(self._toasts[0])
        self.toasts.place(relx=1.0, rely=1.0, anchor="se", x=-18, y=-18)
        self.toasts.lift()
        self.root.after(7000, lambda: self._drop_toast(t))

    def _drop_toast(self, t) -> None:
        if t in self._toasts:
            self._toasts.remove(t)
        try:
            t.destroy()
        except tk.TclError:
            pass
        if not self._toasts:
            try:
                self.toasts.place_forget()
            except tk.TclError:
                pass

    def _say(self, text, colour=None) -> None:
        self.msg.configure(text=text, fg=colour or self.C["dim"])
        if self._msg_id is not None:
            try:
                self.root.after_cancel(self._msg_id)
            except tk.TclError:
                pass
        self._msg_id = self.root.after(8000, self._clear_msg)

    def _clear_msg(self) -> None:
        self._msg_id = None
        if self._alive:
            self.msg.configure(text="")

    def _poll_now(self) -> None:
        try:
            self._render(self.api.status())
        except Exception:
            pass

    def run(self) -> None:
        self.root.mainloop()


# ------------------------------------------------------------------ helpers
def _log_path(service: bool = False) -> str:
    """Where the log is - the service's own when this window is one onto the
    service: it runs as SYSTEM or root and writes there, not in this person's
    folder, which showed an old log from before it was installed."""
    if service:
        from . import service as _service
        if sys.platform == "win32":
            return str(_service.STATE / "link.log")
        return str(_service.STATE / "nishro-link" / "link.log")
    from .runtime import log_path
    return str(log_path())


def _tone(line: str) -> str:
    low = line.lower()
    if "disconnected" in low:             # contains "connected" - check it first
        return "warn"
    if any(w in low for w in ("rejected", "error", "failed", "lost", "blocking",
                              "refused", "cannot")):
        return "bad"
    if any(w in low for w in ("warning", "retrying", "timed out", "disabled")):
        return "warn"
    if any(w in low for w in ("connected", "verified", "found", "allowed",
                              "enabled")):
        return "ok"
    return ""


def _autostart_note(a: dict) -> str:
    if not a.get("on"):
        return ""
    if not a.get("current"):
        return "points to an older copy - switch off and on to update"
    return "starts hidden"


def _parts(d) -> list:
    parts = [tuple(r) for r in d.get("rects") or []]
    if not parts:                     # an older status without positions
        x = 0
        for w, h in d["displays"]:
            parts.append((x, 0, w, h))
            x += w
    return parts


def _same_boxes(a, b) -> bool:
    """The same arrangement - machines, copies, positions and sizes - in any
    order. Displays inside a machine are its own business, so not compared."""
    import json

    def key(boxes):
        return sorted(json.dumps({k: v for k, v in x.items() if k != "parts"},
                                 sort_keys=True) for x in boxes or [])
    return key(a) == key(b)


def _role_words(s: dict) -> str:
    role = s.get("role")
    if role == "alone":
        return "on its own"
    if role == "hub":
        return "the hub of this group"
    return f"in {s.get('group')}'s group"


def _chip(s: dict):
    """The one word in the header: (text, tone)."""
    if s.get("setup"):
        return "SETUP NEEDED", "warn"
    if not s["enabled"]:
        return "PAUSED", "bad"
    role = s.get("role")
    if role == "alone":
        return "READY", "accent"
    if role == "hub":
        return ("CONNECTED", "ok") if s["connected"] else ("WAITING", "warn")
    phase = (s.get("dial") or {}).get("phase")
    if s["connected"] or phase == "connected":
        return "CONNECTED", "ok"
    if phase == "failed":
        return "NOT CONNECTED", "bad"
    return "CONNECTING", "warn"


def _connection_problem(s: dict):
    """(headline, detail, whether a new password fixes it) for a member that
    cannot get in - or (None, None, False)."""
    if s.get("role") != "member" or s["connected"] or not s["enabled"]:
        return None, None, False
    d = s.get("dial") or {}
    g = s.get("group") or "the hub"
    reason, phase = d.get("reason"), d.get("phase")
    if reason == "wrong_password":
        return (f"{g} rejected this device's password",
                "It has probably been changed there.", True)
    if reason == "name_taken":
        return (f"Name already used in {g}'s group",
                "Rename this device, then it reconnects.", False)
    if phase == "retrying" and (d.get("attempts") or 0) >= 3:
        if reason == "not_waiting":
            return (f"{g} isn't accepting connections",
                    "Sharing may be switched off there.", False)
        if reason == "unreachable":
            return (f"Can't reach {g}",
                    "Its firewall may be blocking Nishro Link (port 8770).", False)
        return (f"{g} isn't responding",
                "Is it switched on, with Nishro Link open? Still trying.", False)
    return None, None, False


def _edge(lb) -> int:
    """What a label adds to the width of its text: padding, border, focus ring."""
    return 2 * sum(lb.winfo_pixels(lb.cget(o))
                   for o in ("padx", "borderwidth", "highlightthickness"))


def _cut(lb, text: str, width: int) -> str:
    """text, or as much of it as label lb can show in width pixels, ending
    in an ellipsis."""
    width -= _edge(lb)
    font = lb.cget("font")

    def px(t):
        return int(lb.tk.call("font", "measure", font, t))

    if px(text) <= width:
        return text
    lo, hi = 0, len(text) - 1               # the most characters kept that fit
    while lo < hi:
        mid = (lo + hi + 1) // 2
        if px(text[:mid].rstrip() + "…") <= width:
            lo = mid
        else:
            hi = mid - 1
    return text[:lo].rstrip() + "…"


def _status(s: dict) -> dict:
    """The Overview's status rows: key -> (value, tone, hover detail)."""
    devs = s.get("devices") or []
    live = [d["name"] for d in devs if d["online"] and not d["me"]]
    role, group = s.get("role"), s.get("group")
    out = {"sharing": ("On", "ok", None) if s["enabled"] else
           ("Off", "bad", "Every computer uses its own mouse and keyboard.")}
    if not s["enabled"]:
        conn = ("Paused", "dim", None)
    elif role == "alone":
        conn = ("Not in a group", "dim", "Add a device on the Devices page.")
    elif role == "hub":
        conn = ((f"{len(live)} device{'s' if len(live) != 1 else ''} connected",
                 "ok", None) if live else
                ("Waiting for devices", "warn",
                 "If a device can't reach this one, check the firewall."))
    elif s["connected"]:
        conn = (f"Connected to {group}", "ok", None)
    else:
        head, detail, _ = _connection_problem(s)
        conn = (head, "bad", detail) if head else (f"Connecting to {group}…",
                                                   "warn", None)
    out["connection"] = conn
    note = ("Encrypted with a fresh key every connection. Devices prove the "
            "password to each other without ever sending it.")
    if not s["pin_set"]:
        out["security"] = ("No password", "bad",
                           "Anything on this network could connect.")
    elif s["connected"]:
        out["security"] = ("Encrypted", "ok", note)
    else:
        out["security"] = ("Password set", "dim", note)
    holder = s.get("holder")
    tip = ("Move any computer's mouse to take control. Press both Ctrl keys to "
           "release everything.")
    out["control"] = (("This device", "accent", tip) if s.get("holds") else
                      (holder, "accent", tip) if holder else ("Idle", "dim", tip))
    return out


def _limits(d) -> str:
    """What a device may not do, in words - or nothing."""
    out = []
    if d.get("may_drive") is False:
        out.append("cannot take control")
    if d.get("may_be_driven") is False:
        out.append("cannot be controlled")
    return "  ·  ".join(out)


def _device_state(d) -> str:
    if d["me"]:
        return "this device"
    if d["online"]:
        rtt = d.get("rtt_ms")
        where = f"  ·  {d['addr']}" if d.get("addr") else ""
        return f"● online{f'  ·  {rtt:.1f} ms' if rtt else ''}{where}"
    return f"○ offline  ·  last seen {ago(d.get('last_seen'))}"


def available() -> bool:
    """Is there a display and a working Tk? On a headless box there is not, and
    the answer must be False rather than an exception at startup."""
    try:
        r = tk.Tk()
        r.destroy()
        return True
    except Exception:
        return False
