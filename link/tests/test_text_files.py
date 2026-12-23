"""Every text file here is UTF-8, and encoded once.

Seen (2026-12-23): a device card whose device may neither take control nor
be controlled showed its two limits parted by an A with a circumflex and
the dot. The dot had been saved encoded twice - its UTF-8 bytes taken for
Windows-1252 and encoded again - in ui_tk.py, since 2026-09-27. Nothing
failed: Python reads such text without complaint, and it shows only where
it is drawn. So the whole tree is looked through for it.
"""
import os
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
SKIP = {".git", "build", "dist", "__pycache__", ".pytest_cache", ".ruff_cache",
        ".venv", "venv"}

# A lead byte of UTF-8 (0xC2-0xF4), then continuation bytes (0x80-0xBF), as
# Windows-1252 shows them - or Latin-1, where Windows-1252 has no character.
_CONT = ("\u0080-\u00bf\u20ac\u201a\u0192\u201e\u2026\u2020\u2021\u02c6\u2030"
         "\u0160\u2039\u0152\u017d\u2018\u2019\u201c\u201d\u2022\u2013\u2014"
         "\u02dc\u2122\u0161\u203a\u0153\u017e\u0178")
_RUN = re.compile(f"[\u00c2-\u00f4][{_CONT}]{{1,3}}")


def encoded_twice(text):
    """Each run in `text` that is the UTF-8 of one character, read as
    Windows-1252 or Latin-1 - with the character it was."""
    out = []
    for m in _RUN.finditer(text):
        s = m.group()
        for k in range(len(s), 1, -1):          # the longest that is one
            was = None
            for codec in ("cp1252", "latin-1"):
                try:
                    was = s[:k].encode(codec).decode("utf-8")
                except UnicodeError:
                    continue
                break
            if was is not None and len(was) == 1:
                out.append((s[:k], was))
                break
    return out


def test_text_encoded_twice_is_recognised():
    assert encoded_twice("a  \u00c2\u00b7  b") == [("\u00c2\u00b7", "\u00b7")]
    assert encoded_twice("1920\u00c3\u20141080") == [("\u00c3\u2014", "\u00d7")]
    assert encoded_twice("\u00e2\u20ac\u201d") == [("\u00e2\u20ac\u201d", "\u2014")]
    # What this program writes, encoded once: a dot, a times sign, its
    # status lights, Bangla.
    assert encoded_twice("a \u00b7 b, 1920\u00d71080, \u25cf on \u25cb off, "
                         "\u0986\u09ae\u09bf") == []


def _text_files():
    for top, dirs, names in os.walk(ROOT):
        dirs[:] = sorted(d for d in dirs
                         if d not in SKIP and not d.endswith(".egg-info"))
        for name in sorted(names):
            path = Path(top) / name
            try:
                yield path, path.read_text(encoding="utf-8")
            except (UnicodeDecodeError, OSError):
                continue                        # a picture, an icon: not text


def test_no_text_file_holds_text_encoded_twice():
    found = [f"{path.relative_to(ROOT)}:{n}: {bad!a} was {was!a}"   # ascii: any console
             for path, text in _text_files()
             for n, line in enumerate(text.splitlines(), 1)
             for bad, was in encoded_twice(line)]
    assert found == [], "\n".join(found)
