package require Tk 8.6-

# Nishro Link: an image element with -border draws its picture's edges and
# middle by tiling them, one piece at a time, at every redraw - and in Tk 8.6
# each piece goes through alpha blending. This theme's pictures are small (a
# button's is 20 x 20 with a 12 px middle; `empty`, the flat button's, 10 x 10
# with a 2 px one), so a 200 x 32 button was drawn in 72 pieces and a flat one
# in about 1,400: 5-240 ms a redraw on a Windows laptop, against 0.5-1.6 ms in
# Windows' own theme (2026-12-23). sv_tiled does that tiling once, at load:
# the picture repeated the way ttk repeats it, into one at least w x h whose
# middle is a whole number of the original's, so the pattern carries on where
# a control is larger still. A control up to that size is then drawn in nine
# pieces, a larger one in a few more. The elements that use one give the
# original's size (sv_size) - ttk would take the tiled picture's - so nothing
# looks or measures differently (link/tests/test_ui_theme.py checks both,
# pixel for pixel).
proc sv_tiled {img border w h} {
  lassign $border l t r b
  if {$t eq ""} {set t $l}
  if {$r eq ""} {set r $l}
  if {$b eq ""} {set b $t}
  set iw [image width $img]
  set ih [image height $img]
  set mw [expr {$iw - $l - $r}]
  set mh [expr {$ih - $t - $b}]
  if {$mw > 0} {set w [expr {$l + $r + $mw * max(1, ($w - $l - $r + $mw - 1) / $mw)}]} else {set w $iw}
  if {$mh > 0} {set h [expr {$t + $b + $mh * max(1, ($h - $t - $b + $mh - 1) / $mh)}]} else {set h $ih}
  set out [image create photo -width $w -height $h]
  foreach {sx0 sx1 dx0 dx1} [list 0 $l 0 $l  $l [expr {$iw - $r}] $l [expr {$w - $r}] \
                                 [expr {$iw - $r}] $iw [expr {$w - $r}] $w] {
    foreach {sy0 sy1 dy0 dy1} [list 0 $t 0 $t  $t [expr {$ih - $b}] $t [expr {$h - $b}] \
                                   [expr {$ih - $b}] $ih [expr {$h - $b}] $h] {
      if {$sx1 > $sx0 && $sy1 > $sy0} {
        # -to with a larger region repeats the source, from its top left
        $out copy $img -from $sx0 $sy0 $sx1 $sy1 -to $dx0 $dy0 $dx1 $dy1 \
          -compositingrule set
      }
    }
  }
  return $out
}

proc sv_size {img} {
  list -width [image width $img] -height [image height $img]
}

source [file join [file dirname [info script]] light.tcl]
source [file join [file dirname [info script]] dark.tcl]


if {[tk windowingsystem] == "win32"} {
  set static ""
} else {
  set static " static"
}

font create SunValleyCaptionFont -family "Segoe UI Variable$static Small" -size -12
font create SunValleyBodyFont -family "Segoe UI Variable$static Text" -size -14
font create SunValleyBodyStrongFont -family "Segoe UI Variable$static Text Semibold" -size -14
font create SunValleyBodyLargeFont -family "Segoe UI Variable$static Text" -size -18
font create SunValleySubtitleFont -family "Segoe UI Variable$static Display Semibold" -size -20
font create SunValleyTitleFont -family "Segoe UI Variable$static Display Semibold" -size -28
font create SunValleyTitleLargeFont -family "Segoe UI Variable$static Display Semibold" -size -40
font create SunValleyDisplayFont -family "Segoe UI Variable$static Display Semibold" -size -68


proc config_entry_font {w} {
  set font_config [$w config -font]
  if {[lindex $font_config 3] != [lindex $font_config 4]} {
    return
  }
  if {[ttk::style theme use] in {"sun-valley-dark" "sun-valley-light"}} {
    $w configure -font SunValleyBodyFont
  }
}


proc config_menus {w} {
  if {[tk windowingsystem] == "aqua" || [tk windowingsystem] == "win32"} {
    return
  }

  set theme [ttk::style theme use]
  if {$theme == "sun-valley-dark"} {
    $w configure \
      -relief solid \
      -borderwidth 1 \
      -activeborderwidth 0 \
      -background "#292929" \
      -activebackground $ttk::theme::sv_dark::colors(-selbg) \
      -activeforeground $ttk::theme::sv_dark::colors(-selfg) \
      -selectcolor $ttk::theme::sv_dark::colors(-selfg)
  } elseif {$theme == "sun-valley-light"} {
    $w configure \
      -relief solid \
      -borderwidth 1 \
      -activeborderwidth 0 \
      -background "#e7e7e7" \
      -activebackground $ttk::theme::sv_light::colors(-selbg) \
      -activeforeground $ttk::theme::sv_light::colors(-selfg) \
      -selectcolor $ttk::theme::sv_light::colors(-selfg)
  }

  if {[[winfo toplevel $w] cget -menu] != $w} {
    if {$theme == "sun-valley-dark"} {
      $w configure -borderwidth 0 -background $ttk::theme::sv_dark::colors(-bg)
    } elseif {$theme == "sun-valley-light"} {
      $w configure -borderwidth 0 -background $ttk::theme::sv_light::colors(-bg)
    }
  }
}


proc configure_colors {} {
  set theme [ttk::style theme use]
  if {$theme == "sun-valley-dark"} {
    ttk::style configure . \
      -background $ttk::theme::sv_dark::colors(-bg) \
      -foreground $ttk::theme::sv_dark::colors(-fg) \
      -troughcolor $ttk::theme::sv_dark::colors(-bg) \
      -focuscolor $ttk::theme::sv_dark::colors(-selbg) \
      -selectbackground $ttk::theme::sv_dark::colors(-selbg) \
      -selectforeground $ttk::theme::sv_dark::colors(-selfg) \
      -insertwidth 1 \
      -insertcolor $ttk::theme::sv_dark::colors(-fg) \
      -fieldbackground $ttk::theme::sv_dark::colors(-bg) \
      -font SunValleyBodyFont \
      -borderwidth 0 \
      -relief flat

    tk_setPalette \
      background $ttk::theme::sv_dark::colors(-bg) \
      foreground $ttk::theme::sv_dark::colors(-fg) \
      highlightColor $ttk::theme::sv_dark::colors(-selbg) \
      selectBackground $ttk::theme::sv_dark::colors(-selbg) \
      selectForeground $ttk::theme::sv_dark::colors(-selfg) \
      activeBackground $ttk::theme::sv_dark::colors(-selbg) \
      activeForeground $ttk::theme::sv_dark::colors(-selfg)

    ttk::style map . -foreground [list disabled $ttk::theme::sv_dark::colors(-disfg)]
  } elseif {$theme == "sun-valley-light"} {
    ttk::style configure . \
      -background $ttk::theme::sv_light::colors(-bg) \
      -foreground $ttk::theme::sv_light::colors(-fg) \
      -troughcolor $ttk::theme::sv_light::colors(-bg) \
      -focuscolor $ttk::theme::sv_light::colors(-selbg) \
      -selectbackground $ttk::theme::sv_light::colors(-selbg) \
      -selectforeground $ttk::theme::sv_light::colors(-selfg) \
      -insertwidth 1 \
      -insertcolor $ttk::theme::sv_light::colors(-fg) \
      -fieldbackground $ttk::theme::sv_light::colors(-bg) \
      -font SunValleyBodyFont \
      -borderwidth 0 \
      -relief flat

    tk_setPalette \
      background $ttk::theme::sv_light::colors(-bg) \
      foreground $ttk::theme::sv_light::colors(-fg) \
      highlightColor $ttk::theme::sv_light::colors(-selbg) \
      selectBackground $ttk::theme::sv_light::colors(-selbg) \
      selectForeground $ttk::theme::sv_light::colors(-selfg) \
      activeBackground $ttk::theme::sv_light::colors(-selbg) \
      activeForeground $ttk::theme::sv_light::colors(-selfg)

    ttk::style map . -foreground [list disabled $ttk::theme::sv_light::colors(-disfg)]
  }
}


bind [winfo class .] <<ThemeChanged>> {+configure_colors}
bind TEntry <<ThemeChanged>> {+config_entry_font %W}
bind TCombobox <<ThemeChanged>> {+config_entry_font %W}
bind TSpinbox <<ThemeChanged>> {+config_entry_font %W}
bind Menu <<ThemeChanged>> {+config_menus %W}
