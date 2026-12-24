"""libinput's mouse acceleration, ported (link/pointer_accel.py).

Each number here is worked out by hand from libinput 1.31.1's own formulas
(src/filter-mouse.c and its neighbours), not by running the port.
"""
import pytest

from link.pointer_accel import (DEFAULT_DPI, TIMEOUT_US, MouseAccel, mouse_dpi,
                                parse_mouse_settings)

T0 = 10 ** 12          # microseconds: a clock that has been running a while
MS = 1000


def per_ms(units):
    """A speed given in units a millisecond, as libinput's comments give it,
    in the units a microsecond it computes in."""
    return units / 1000.0


# ------------------------------------------------------------------ the curve
@pytest.mark.parametrize("speed, factor", [
    (0.0, 0.3),          # still: 0.3 of the hand, the floor
    (0.05, 0.8),         # a crawl: 10 x 0.05 + 0.3
    (0.2, 1.0),          # between 0.07 and the threshold (0.4): one to one
    (1.0, 1.66),         # past it: 1.1 x (1.0 - 0.4) + 1
    (5.0, 2.0),          # a flick: 6.06, held to the ceiling
])
def test_the_curve_at_gnomes_default_speed(speed, factor):
    assert MouseAccel()._profile(per_ms(speed)) == pytest.approx(factor)


def test_a_faster_speed_starts_sooner_climbs_faster_and_goes_higher():
    a = MouseAccel(speed=1.0)
    # threshold 0.4 - 0.25 = 0.15, held at the minimum 0.2; incline 1.85;
    # ceiling 3.5
    assert a._profile(per_ms(1.0)) == pytest.approx(1.85 * 0.8 + 1)
    assert a._profile(per_ms(5.0)) == pytest.approx(3.5)


def test_the_slowest_speed_never_goes_past_half():
    a = MouseAccel(speed=-1.0)
    # ceiling 2.0 - 1.5 = 0.5, threshold 0.65
    assert a._profile(per_ms(0.0)) == pytest.approx(0.3)
    assert a._profile(per_ms(0.5)) == pytest.approx(0.5)
    assert a._profile(per_ms(50.0)) == pytest.approx(0.5)


def test_a_speed_outside_gnomes_range_is_held_to_it():
    assert MouseAccel(speed=7).speed == 1.0
    assert MouseAccel(speed=-7).speed == -1.0


# ------------------------------------------------------------ the speed, measured
def test_the_first_frame_counts_as_after_a_pause():
    """libinput's trackers start at time 0: the first frame is measured
    over the second-long timeout, and averaged (Simpson's rule) with a
    last speed of 0. 10 counts: 10 / 1000001 per us is 0.01 a ms, a
    factor of 0.4; the speed between, 0.35; the last, 0.3."""
    ax, ay = MouseAccel().move(10, 0, T0)
    assert (ax, ay) == pytest.approx((10 * (0.4 + 0.3 + 4 * 0.35) / 6, 0), abs=1e-6)


def test_the_speed_is_the_frames_distance_over_the_time_since_the_one_before():
    a = MouseAccel()
    a.move(10, 0, T0)
    a.move(3, 4, T0 + 2 * MS)
    assert a._last_v == pytest.approx(5 / (2 * MS + 1))     # 5 counts in 2.001 ms


def test_simpsons_rule_between_this_frames_speed_and_the_last():
    a = MouseAccel()
    a.move(10, 0, T0)                       # 0.01 a ms: 0.4
    ax, _ = a.move(10, 0, T0 + MS)          # 9.99 a ms: the ceiling, 2.0
    # between them, 5.0 a ms: the ceiling too
    assert ax == pytest.approx(10 * (2.0 + 0.4 + 4 * 2.0) / 6, abs=1e-5)
    ax, _ = a.move(10, 0, T0 + 2 * MS)
    assert ax == pytest.approx(20.0)


def test_after_a_pause_of_more_than_a_second_it_is_measured_over_the_second():
    a = MouseAccel()
    a.move(10, 0, T0)
    a.move(10, 0, T0 + 3 * 10 ** 6)
    assert a._last_v == pytest.approx(10 / (TIMEOUT_US + 1))


def test_time_running_backwards_is_no_speed_at_all():
    a = MouseAccel()
    a.move(10, 0, T0)
    a.move(10, 0, T0 - MS)
    assert a._last_v == 0.0


# ------------------------------------------------------------------ the profiles
@pytest.mark.parametrize("speed, factor", [(0.0, 1.0), (0.5, 1.5), (-0.5, 0.5),
                                           (-1.0, 0.005)])
def test_flat_is_the_counts_times_one_plus_the_speed(speed, factor):
    a = MouseAccel("flat", speed)
    for i in range(5):
        assert a.move(10, -4, T0 + i * MS) == pytest.approx((10 * factor, -4 * factor))


def test_flat_takes_no_account_of_the_dpi():
    assert MouseAccel("flat", 0.0, dpi=1600).move(16, 0, T0) == (16.0, 0.0)


@pytest.mark.parametrize("name", ["default", "adaptive", "something-new"])
def test_every_other_profile_is_adaptive(name):
    """GNOME's "default" is the device's own default, which libinput makes
    adaptive for every device."""
    assert MouseAccel(name).profile == "adaptive"


def test_a_new_speed_keeps_what_was_measured_a_new_profile_starts_afresh():
    """libinput keeps the filter for a new speed and makes a new one for a
    new profile."""
    a = MouseAccel()
    a.move(10, 0, T0)
    a.move(10, 0, T0 + MS)
    a.configure("adaptive", 0.5)
    assert a._last_v > 0 and a.speed == 0.5
    a.configure("flat", 0.5)
    a.configure("adaptive", 0.5)
    assert a._last_v == 0.0 and a._prev_t == 0


# ------------------------------------------------------------------------ dpi
def test_a_high_dpi_mouse_is_measured_in_1000_dpi_units():
    """16 counts of a 1600-dpi mouse are 10 units: the same pixels as 10
    counts of a 1000-dpi one."""
    hi, std = MouseAccel(dpi=1600), MouseAccel()
    for i in range(5):
        assert hi.move(16, 0, T0 + i * MS) == pytest.approx(std.move(10, 0, T0 + i * MS))


def test_a_low_dpi_mouse_accelerates_sooner_and_further():
    """Below 1000 dpi libinput works in the device's own counts, and moves
    the threshold down and the ceiling up by dpi/1000: a 400-dpi mouse's
    4 counts a millisecond reach 5.0 (2.0 / 0.4) - 20 pixels, what 10
    counts of a 1000-dpi mouse make."""
    a = MouseAccel(dpi=400)
    for i in range(5):
        ax, _ = a.move(4, 0, T0 + i * MS)
    assert ax == pytest.approx(20.0)
    assert a._profile(per_ms(0.2)) == pytest.approx(1.1 * (0.2 - 0.16) + 1)


def test_no_dpi_or_a_nonsense_one_is_libinputs_default():
    assert MouseAccel(dpi=0).dpi == DEFAULT_DPI
    assert MouseAccel(dpi=None).dpi == DEFAULT_DPI


@pytest.mark.parametrize("prop, dpi", [
    ("1000@125", 1000),
    ("*800@125 1600@125", 800),               # the one marked is in use
    ("400@125 *800@125 1600@125", 800),
    ("800@125 1600@125", 1600),               # none marked: the last
    ("  1200  ", 1200),
    ("*400", 400),
    ("", 0), (None, 0),
    ("*", 0), ("abc", 0), ("800@0", 0), ("0@125", 0), ("800@", 0),
    ("800@125 nonsense", 0),
])
def test_udevs_mouse_dpi_read_as_libinput_reads_it(prop, dpi):
    assert mouse_dpi(prop) == dpi


# ------------------------------------------------------------- GNOME's settings
GSETTINGS = """\
org.gnome.desktop.peripherals.mouse accel-profile 'default'
org.gnome.desktop.peripherals.mouse double-click 400
org.gnome.desktop.peripherals.mouse drag-threshold 8
org.gnome.desktop.peripherals.mouse left-handed false
org.gnome.desktop.peripherals.mouse middle-click-emulation false
org.gnome.desktop.peripherals.mouse natural-scroll false
org.gnome.desktop.peripherals.mouse speed 0.0
"""


def test_gnomes_settings_as_gsettings_lists_them():
    assert parse_mouse_settings(GSETTINGS) == ("adaptive", 0.0)
    changed = (GSETTINGS.replace("'default'", "'flat'")
               .replace("speed 0.0", "speed -0.33823529411764708"))
    assert parse_mouse_settings(changed) == ("flat", -0.33823529411764708)


def test_settings_that_are_not_there_are_none():
    assert parse_mouse_settings("") is None
    assert parse_mouse_settings("No such schema “org.gnome.desktop.peripherals.mouse”") is None


def test_a_speed_that_cannot_be_read_is_the_default():
    text = GSETTINGS.replace("speed 0.0", "speed nan")
    assert parse_mouse_settings(text) == ("adaptive", 0.0)
    text = GSETTINGS.replace("speed 0.0", "speed 4.0")
    assert parse_mouse_settings(text) == ("adaptive", 1.0)
