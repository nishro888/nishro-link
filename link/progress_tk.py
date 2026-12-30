"""A paste's progress in a window, with Cancel (Linux: the paste helper's).

Asked for (2026-12-30), after a sign by the pointer had said how far a paste
had come: "a proper window with proper view there, and can be cancelled
there by choosing close button or close it" - and "there should be way to
cancel the copy". The sign was taken out ("it's very bad"). GNOME's Files
reads a whole file in one call, so its own bar cannot move within one
(docs/design-decisions.md, "Not each read held"), and for a single file it
shows none. On Windows, Explorer's own window shows a paste, with its own
Cancel (paste_win): nothing here runs there.

The service tells the helper how far a paste of stand-ins has come
(paste.PROGRESS_S); the helper (paste_tk) hands that here, on its Tk thread
(Windows.told), and looks every tick (Windows.tick). A window comes once a
paste has gone on for SHOW_S - a quick one shows none - and goes when the
paste is done, has failed, or is cancelled. Cancel, Esc, or the window's
own close button is said to the service (paste.PasteBroker._cancel): the
paste stops there, and what finished stays.

In the look of Nishro Link's own window (ui_theme, ui_kit), loaded at the
first window and not before: most helpers never show one. What a window
says is worked out by Shown, which needs no Tk.
"""
from __future__ import annotations

import time
from collections import deque

from .files import _size as size

SHOW_S = 1.0                # a paste quicker than this shows no window
RATE_S = 5.0                # the speed: from what came in about the last this long
RATE_MIN_S = 1.5            # and the time left not said before it has been seen this long
WIDTH = 420                 # the window's width, at 96 dots an inch
NAME_MOST = 48              # characters of what is pasted shown; a longer name is cut
OVER_S = 1.5                # how long a new window is kept over the others
# The main window's class as X has it (ui_tk.WM_CLASS, which Tk capitalises),
# and nishro-link.desktop's StartupWMClass: the dock shows Nishro Link's name
# and icon for it.
WM_CLASS = "Nishro-link"


def time_left(s: float) -> str:
    if s < 10:
        return "a few seconds left"
    if s < 55:
        return f"about {int(5 * round(s / 5))} s left"
    m = max(1, int(s / 60 + 0.5))
    if m < 60:
        return f"about {m} min left"
    h, m = divmod(m, 60)
    return f"about {h} h {m} min left" if m else f"about {h} h left"


def short(name: str, most: int = NAME_MOST) -> str:
    """A long name cut in the middle, so its start and its extension show."""
    if len(name) <= most:
        return name
    head = (most - 1) * 2 // 3
    return name[:head] + "\u2026" + name[len(name) - (most - 1 - head):]


class Shown:
    """What one paste's window says, from what the service tells of it."""

    def __init__(self, seq, now: float):
        self.seq, self.began = seq, now
        self.who, self.what = "another device", ""
        self.n = self.of = 0
        self._seen = deque()            # (when, bytes come), over about the last RATE_S

    def told(self, msg: dict, now: float) -> None:
        self.who = str(msg.get("who") or self.who)[:40]
        self.what = str(msg.get("name") or self.what)
        self.n = max(0, int(msg.get("n") or 0))
        self.of = max(0, int(msg.get("of") or 0))
        self._seen.append((now, self.n))
        while len(self._seen) > 2 and now - self._seen[1][0] >= RATE_S:
            self._seen.popleft()

    def share(self) -> int:
        """Never 100: at 100 the paste is done and its window gone."""
        if self.of <= 0:
            return 0
        return max(0, min(99, self.n * 100 // self.of))

    def heading(self) -> str:
        return f"Pasting from {self.who}"

    def detail(self, now: float) -> str:
        said = f"{size(min(self.n, self.of))} of {size(self.of)}"
        left = self.left(now)
        return f"{said}  \u00b7  {left}" if left else said

    def left(self, now: float) -> str:
        if len(self._seen) < 2 or now - self.began < RATE_MIN_S:
            return ""
        (t0, n0), (t1, n1) = self._seen[0], self._seen[-1]
        if t1 - t0 < RATE_MIN_S or n1 <= n0:
            return ""
        return time_left(max(0, self.of - self.n) / ((n1 - n0) / (t1 - t0)))


def _set(widget, text: str) -> None:
    if str(widget.cget("text")) != text:
        widget.configure(text=text)


class Window:
    """One paste's window, on the helper's Tk thread."""

    def __init__(self, root, shown: Shown, cancel, look, offset: int = 0):
        import tkinter as tk
        from tkinter import ttk

        from . import ui_kit
        kit, icons = look
        C = kit.C
        self.shown, self._cancel = shown, cancel
        self._over = None                   # the timer that makes it an ordinary window
        self.top = top = tk.Toplevel(root, class_=WM_CLASS, bg=C["bg"])
        try:
            top.withdraw()
            top.title("Nishro Link")
            top.resizable(False, False)
            if icons:
                top.iconphoto(False, *icons)
            top.protocol("WM_DELETE_WINDOW", self.cancel)   # its close button: Cancel
            top.bind("<Escape>", lambda _e: self.cancel())
            body = tk.Frame(top, bg=C["bg"])
            body.pack(fill="both", expand=True, padx=24, pady=(20, 18))
            self.heading = ui_kit.label(body, kit, role="h3")
            self.heading.pack(fill="x")
            self.what = ui_kit.label(body, kit, tone="dim")
            self.what.pack(fill="x", pady=(2, 14))
            row = tk.Frame(body, bg=C["bg"])
            row.pack(fill="x")
            self.bar = ttk.Progressbar(row, maximum=100, mode="determinate")
            self.bar.pack(side="left", fill="x", expand=True)
            self.share = ui_kit.label(row, kit, role="h3")
            self.share.configure(anchor="e", width=4)
            self.share.pack(side="left", padx=(12, 0))
            self.detail = ui_kit.label(body, kit, role="small", tone="dim")
            self.detail.pack(fill="x", pady=(6, 18))
            foot = tk.Frame(body, bg=C["bg"])
            foot.pack(fill="x")
            self.button = ui_kit.Button(foot, kit, "Cancel", self.cancel, width=10)
            self.button.pack(side="right")
            self.update(shown.began)
            self._place(offset)
            top.deiconify()
            # Over Files, whose paste it is, as it comes - then an ordinary
            # window, which another can go over.
            top.attributes("-topmost", True)
            self._over = top.after(int(OVER_S * 1000), self._ordinary)
        except Exception:
            self.close()
            raise

    def _place(self, offset: int) -> None:
        top = self.top
        top.update_idletasks()
        try:
            scale = float(top.tk.call("tk", "scaling")) / (96 / 72)
        except Exception:
            scale = 1.0
        w = max(top.winfo_reqwidth(), int(WIDTH * scale))
        h = top.winfo_reqheight()
        x = (top.winfo_screenwidth() - w) // 2 + offset
        y = (top.winfo_screenheight() - h) // 3 + offset
        top.geometry(f"{w}x{h}+{max(0, x)}+{max(0, y)}")

    def _ordinary(self) -> None:
        self._over = None
        try:
            self.top.attributes("-topmost", False)
        except Exception:
            pass                            # gone meanwhile

    def update(self, now: float) -> None:
        s = self.shown
        _set(self.heading, s.heading())
        _set(self.what, short(s.what))
        share = s.share()
        if int(float(self.bar.cget("value"))) != share:
            self.bar.configure(value=share)
        _set(self.share, f"{share}%")
        _set(self.detail, s.detail(now))

    def cancel(self) -> None:
        cancel, self._cancel = self._cancel, None
        if cancel is not None:
            cancel(self.shown.seq)
        self.close()

    def close(self) -> None:
        self._cancel = None
        over, self._over = self._over, None
        try:
            if over is not None:
                self.top.after_cancel(over)
            self.top.destroy()
        except Exception:
            pass


class Windows:
    """Every paste's window, on the helper's Tk thread: told what the
    service says of each paste (told), and looked at each tick (tick).
    `say` takes a message for the service; `log` a line for its log."""

    def __init__(self, root, say, log=lambda text: None, clock=time.monotonic):
        self.root, self.say, self.log, self.clock = root, say, log, clock
        self.shown = {}                     # seq -> Shown: a paste under way
        self.open = {}                      # seq -> its Window, once shown (None: could not be)
        self._look = None

    def told(self, msg: dict) -> None:
        t, seq = msg.get("t"), msg.get("seq")
        if t == "progress":
            now = self.clock()
            shown = self.shown.get(seq)
            if shown is None:
                shown = self.shown[seq] = Shown(seq, now)
            shown.told(msg, now)
        elif t in ("done", "failed"):
            self.shown.pop(seq, None)
            window = self.open.pop(seq, None)
            if window is not None:
                window.close()

    def tick(self) -> None:
        now = self.clock()
        for seq, shown in list(self.shown.items()):
            if seq not in self.open:
                if now - shown.began < SHOW_S:
                    continue
                self.open[seq] = self._make(shown)
            window = self.open.get(seq)
            if window is not None:
                try:
                    window.update(now)
                except Exception as e:      # gone under it: the paste goes on
                    self.open[seq] = None
                    window.close()
                    self.log(f"the paste's window went ({e!r})")

    def _make(self, shown: Shown):
        try:
            offset = 28 * sum(1 for w in self.open.values() if w is not None)
            return Window(self.root, shown, self._cancel, self.look(), offset)
        except Exception as e:
            self.log(f"the paste's window could not be shown ({e!r})")
            return None                     # not tried again: the paste goes on

    def _cancel(self, seq) -> None:
        self.shown.pop(seq, None)
        self.open.pop(seq, None)
        self.say({"t": "cancel", "seq": seq})

    def look(self):
        """(ui_kit.Kit, the icons) - the theme put in force on this Tk, once."""
        if self._look is None:
            import tkinter as tk

            from . import ui_kit, ui_theme
            ui_theme.apply(self.root, ui_theme.load_pref())
            kit = ui_kit.Kit(ui_theme.palette(self.root), ui_theme.fonts(self.root))
            icons = []
            try:
                from . import icon
                icons = sorted((tk.PhotoImage(master=self.root, data=d) for d in icon.SIZES),
                               key=lambda i: -i.width())
            except Exception:
                icons = []                  # Tk's own, then
            self._look = (kit, icons)
        return self._look

    def close(self) -> None:
        for window in self.open.values():
            if window is not None:
                window.close()
        self.open.clear()
        self.shown.clear()
