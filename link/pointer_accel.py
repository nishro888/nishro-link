"""The pointer as the desktop moves it for a mouse: libinput's acceleration.

Linux tells Nishro Link only how far a mouse moved, in the mouse's own
counts, and Wayland gives no program a way to ask where the pointer is. The
desktop moves the pointer by more than the counts on a quick flick and by
less on a slow crawl - libinput's "adaptive" profile, GNOME's default - so a
position kept by adding up the counts drifts away from the pointer the
person sees. Reported 2026-12-24, on the AIO: the "Copied" sign showed far
from the pointer. Where the pointer crosses to the next computer, and where
a drag's picture is drawn, came from the same sum.

So this does libinput's arithmetic on the same events, with the same
settings, and the position lands where the desktop puts the pointer. The
order of every operation is libinput's own, so the numbers agree with it.

Ported from libinput 1.31.1 (src/filter-mouse.c, src/filter-low-dpi.c,
src/filter-flat.c, src/filter.c, src/util-prop-parsers.c), whose files carry
this notice:

    Copyright © 2006-2009 Simon Thum
    Copyright © 2012 Jonas Ådahl
    Copyright © 2014-2015 Red Hat, Inc.
    Copyright © 2013-2019 Red Hat, Inc. (src/util-prop-parsers.c)

    Permission is hereby granted, free of charge, to any person obtaining a
    copy of this software and associated documentation files (the
    "Software"), to deal in the Software without restriction, including
    without limitation the rights to use, copy, modify, merge, publish,
    distribute, sublicense, and/or sell copies of the Software, and to
    permit persons to whom the Software is furnished to do so, subject to
    the following conditions:

    The above copyright notice and this permission notice (including the
    next paragraph) shall be included in all copies or substantial portions
    of the Software.

    THE SOFTWARE IS PROVIDED "AS IS", WITHOUT WARRANTY OF ANY KIND, EXPRESS
    OR IMPLIED, INCLUDING BUT NOT LIMITED TO THE WARRANTIES OF
    MERCHANTABILITY, FITNESS FOR A PARTICULAR PURPOSE AND NONINFRINGEMENT.
    IN NO EVENT SHALL THE AUTHORS OR COPYRIGHT HOLDERS BE LIABLE FOR ANY
    CLAIM, DAMAGES OR OTHER LIABILITY, WHETHER IN AN ACTION OF CONTRACT,
    TORT OR OTHERWISE, ARISING FROM, OUT OF OR IN CONNECTION WITH THE
    SOFTWARE OR THE USE OR OTHER DEALINGS IN THE SOFTWARE.

What is ported: the mouse filters, which is what libinput uses for every
mouse. It keeps two "trackers" per mouse - sixteen, with direction, only for
a device a quirk gives velocity averaging, and none of 1.31's quirk files
does. Not ported, and so left as the counts, as before: trackpoints (a curve
of their own), and libinput's "custom" profile, which GNOME offers no way to
choose. Touchpads report positions, not counts, and are not read for this at
all.
"""
from __future__ import annotations

import math
import re

DEFAULT_DPI = 1000          # DEFAULT_MOUSE_DPI: a mouse udev knows nothing about
TIMEOUT_US = 1000000        # MOTION_TIMEOUT: a pause this long starts afresh

# GNOME's names for the profiles (org.gnome.desktop.peripherals.mouse
# accel-profile). "default" is the device's own default, which libinput makes
# adaptive for every device ("No device has a flat profile as default").
PROFILES = {"default": "adaptive", "adaptive": "adaptive", "flat": "flat"}


class MouseAccel:
    """One mouse's acceleration, as libinput keeps it for each device."""

    def __init__(self, profile: str = "adaptive", speed: float = 0.0,
                 dpi: int = DEFAULT_DPI):
        self.dpi = dpi if dpi and dpi > 0 else DEFAULT_DPI
        self.profile = None
        self.configure(profile, speed)

    def configure(self, profile: str, speed: float) -> None:
        """GNOME's two settings. A new profile is a new filter in libinput,
        so it starts afresh; a new speed keeps what was measured."""
        profile = PROFILES.get(profile, "adaptive")
        if profile != self.profile:
            self.profile = profile
            self._last_v = 0.0          # units/us
            # When the frame before came, in microseconds. 0: never, so the
            # first frame counts as coming after a pause - libinput's
            # trackers start at time 0 too.
            self._prev_t = 0
        self.set_speed(speed)

    def set_speed(self, speed: float) -> None:
        """libinput's accelerator_set_speed and accelerator_set_speed_flat:
        "nothing but trial-and-error magic", in libinput's own words."""
        s = min(1.0, max(-1.0, float(speed)))
        self.speed = s
        self._flat = max(0.005, 1 + s)
        self._threshold = 0.4 / 1000.0 - (0.25 / 1000.0) * s   # units/us
        if self._threshold < 0.2 / 1000.0:
            self._threshold = 0.2 / 1000.0
        self._max = 2.0 + s * 1.5
        self._incline = 1.1 + s * 0.75

    @property
    def settings(self) -> tuple:
        return (self.profile, self.speed)

    def move(self, dx: int, dy: int, t_us: int) -> tuple:
        """How far the desktop moves the pointer, in pixels, for one frame
        of the mouse's counts - everything between two SYN_REPORTs - that
        came at t_us, in microseconds."""
        if self.profile == "flat":
            # No DPI here: "you want flat acceleration, you get flat
            # acceleration for the device".
            return self._flat * dx, self._flat * dy
        if self.dpi < DEFAULT_DPI:
            ux, uy = float(dx), float(dy)               # the device's own units
        else:
            ux = dx * DEFAULT_DPI / self.dpi            # 1000-dpi units
            uy = dy * DEFAULT_DPI / self.dpi
        v = self._velocity(ux, uy, t_us)
        factor = self._profile(v)                       # Simpson's rule, between
        factor += self._profile(self._last_v)           # this frame's speed and
        factor += 4.0 * self._profile((self._last_v + v) / 2)   # the last one's
        factor = factor / 6.0
        self._last_v = v
        return ux * factor, uy * factor

    def _velocity(self, ux: float, uy: float, t_us: int) -> float:
        """trackers_feed and trackers_velocity with two trackers: this
        frame's distance over the time since the frame before, plus a
        microsecond; after a pause of more than a second, over the second."""
        prev, self._prev_t = self._prev_t, t_us
        if prev > t_us:
            return 0.0                  # time ran backwards
        dt = t_us - prev
        if dt > TIMEOUT_US:
            dt = TIMEOUT_US
        return math.hypot(ux, uy) / (dt + 1)

    def _profile(self, v: float) -> float:
        """pointer_accel_profile_linear (and its low-dpi twin): slower than
        the hand below 0.07 units/ms, one to one up to the threshold, then a
        straight climb to the maximum."""
        top, threshold = self._max, self._threshold
        if self.dpi < DEFAULT_DPI:
            # Accelerates sooner and further, so a low-dpi mouse still
            # crosses the screen.
            k = self.dpi / float(DEFAULT_DPI)
            top /= k
            threshold *= k
        if v * 1000.0 < 0.07:
            factor = 10 * (v * 1000.0) + 0.3
        elif v < threshold:
            factor = 1.0
        else:
            factor = self._incline * ((v - threshold) * 1000.0) + 1
        return top if top < factor else factor


_DPI_ENTRY = re.compile(r"\*?(\d+)(?:@(\d+))?")


def mouse_dpi(prop) -> int:
    """udev's MOUSE_DPI as libinput reads it (parse_mouse_dpi_property):
    "400@125 *800@125 1600@125" is 800, the entry marked as the one in use;
    with none marked, the last. 0 if it cannot be read - and then libinput
    uses DEFAULT_DPI, as for a mouse with no entry at all."""
    dpi = 0
    for entry in (prop or "").split(" "):
        if not entry:
            continue
        m = _DPI_ENTRY.fullmatch(entry)
        if not m or int(m.group(1)) <= 0 or (m.group(2) is not None
                                              and int(m.group(2)) <= 0):
            return 0
        dpi = int(m.group(1))
        if entry.startswith("*"):
            return dpi
    return dpi


def parse_mouse_settings(text: str):
    """(profile, speed) from `gsettings list-recursively
    org.gnome.desktop.peripherals.mouse`, or None if neither is there."""
    profile = speed = None
    for line in (text or "").splitlines():
        parts = line.split(None, 2)
        if len(parts) != 3 or parts[0] != "org.gnome.desktop.peripherals.mouse":
            continue
        key, value = parts[1], parts[2].strip()
        if key == "accel-profile":
            profile = value.strip("'")
        elif key == "speed":
            try:
                speed = float(value)
            except ValueError:
                continue
            if not math.isfinite(speed):
                speed = None
    if profile is None and speed is None:
        return None
    return (PROFILES.get(profile or "default", "adaptive"),
            min(1.0, max(-1.0, speed if speed is not None else 0.0)))
