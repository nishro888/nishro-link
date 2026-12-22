"""A ctypes type made inside a function is made again at every call - and
ctypes.POINTER() and WINFUNCTYPE() keep every type they are given, for ever.
(Measured on Python 3.11, which the Windows build uses.)

Reported (2026-11-29): Nishro Link at 700-999 MB. The Windows service looked
for Avro Keyboard every 3 seconds, each look made its own PROCESSENTRY32W and
passed it to POINTER(), and five days of that came to 1 GB.
"""
import ast
import ctypes
import gc
import sys
from pathlib import Path

import pytest

from link import bangla_gate, userdirs

LINK = Path(bangla_gate.__file__).parent
KEEPERS = {"POINTER", "WINFUNCTYPE", "CFUNCTYPE"}

windows_only = pytest.mark.skipif(sys.platform != "win32", reason="Windows' own calls")


def alive(module) -> int:
    """How many ctypes structures made by `module` exist now."""
    gc.collect()
    return sum(c.__module__ == module.__name__ for c in ctypes.Structure.__subclasses__())


@windows_only
def test_looking_for_avro_again_and_again_keeps_nothing():
    assert bangla_gate.running_programs(), "the real lookup"
    before = alive(bangla_gate)
    for _ in range(10):
        bangla_gate.running_programs()
    assert alive(bangla_gate) == before, "a type left behind at every look"


@windows_only
def test_finding_the_desktop_again_and_again_keeps_nothing():
    userdirs.desktop()
    before = alive(userdirs)
    for _ in range(10):
        userdirs.desktop()
    assert alive(userdirs) == before, "a type left behind at every call"


def _name(node) -> str:
    return node.attr if isinstance(node, ast.Attribute) else getattr(node, "id", "")


def kept_for_ever(source: str) -> list:
    """(function, type) for each ctypes type made inside a function and given
    there to something that keeps it."""
    found = []
    for fn in ast.walk(ast.parse(source)):
        if not isinstance(fn, (ast.FunctionDef, ast.AsyncFunctionDef)):
            continue
        made = {c.name for c in ast.walk(fn) if isinstance(c, ast.ClassDef)
                and {_name(b) for b in c.bases} & {"Structure", "Union"}}
        for call in ast.walk(fn):
            if isinstance(call, ast.Call) and _name(call.func) in KEEPERS:
                found += [(fn.name, _name(a)) for a in call.args if _name(a) in made]
    return sorted(set(found))


def test_the_scan_sees_the_mistake():
    bad = ("def look():\n"
           "    class E(ctypes.Structure):\n"
           "        pass\n"
           "    k.F.argtypes = [ctypes.POINTER(E)]\n")
    assert kept_for_ever(bad) == [("look", "E")]
    good = bad.replace("def look():\n    class E(ctypes.Structure):\n        pass\n",
                       "class E(ctypes.Structure):\n    pass\n\n\ndef look():\n")
    assert kept_for_ever(good) == []


def test_no_function_makes_a_type_that_is_kept_for_ever():
    """On every system, for code that only runs on one of them. Make the type
    once, at the top of the module."""
    found = {p.name: kept_for_ever(p.read_text(encoding="utf-8"))
             for p in sorted(LINK.glob("*.py"))}
    assert {n: f for n, f in found.items() if f} == {}
