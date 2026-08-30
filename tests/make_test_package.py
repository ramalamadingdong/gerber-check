#!/usr/bin/env python3
"""Write a synthetic fab package with KNOWN defects, for checking the
parser end to end — then (with --check) run validate_gerbers.py against it
and assert every planted defect is caught and every clean rule passes.

Planted defects:
  1. a VBUS power trace at 0.20 mm (rule says >= 0.30)  -> power/width FAIL
  2. a signal trace on In1_Cu, a declared plane layer   -> planes FAIL
  3. one silkscreen point past the board outline        -> silk FAIL
  4. copper inside the declared keepout rectangle       -> keepouts FAIL
Clean by construction:
  outline/drill sanity, [frame] match, 4x 3.2 mm mounting holes,
  3 non-collinear X2-tagged fiducials, thermal vias >= 4 in the zone.

Usage:
    python3 tests/make_test_package.py [outdir]      # write package + board.toml
    python3 tests/make_test_package.py --check       # write to a temp dir and verify
"""

from __future__ import annotations

import subprocess
import sys
import tempfile
from pathlib import Path

# Board: 50 x 40 mm, origin bottom-left (gerber Y-up). 4.6 format, mm.
HEAD = "%FSLAX46Y46*%\n%MOMM*%\n"


def units(mm: float) -> int:
    return round(mm * 10**6)


def xy(x: float, y: float) -> str:
    return f"X{units(x)}Y{units(y)}"


def gerber(body: list[str]) -> str:
    return HEAD + "\n".join(body) + "\nM02*\n"


def edge_cuts() -> str:
    b = ["%ADD10C,0.05*%", "D10*"]
    pts = [(0, 0), (50, 0), (50, 40), (0, 40), (0, 0)]
    b.append(xy(*pts[0]) + "D02*")
    for p in pts[1:]:
        b.append(xy(*p) + "D01*")
    return gerber(b)


def f_cu() -> str:
    b = [
        "%ADD11C,0.20*%",   # the thin one
        "%ADD12C,0.50*%",
        "%TA.AperFunction,FiducialPad,Global*%",
        "%ADD13C,1.0*%",
        "%TD*%",
    ]
    # defect 1: VBUS at 0.20 mm, a 6 mm run (too long to be a stub)
    b += ["%TO.N,VBUS*%", "D11*", xy(5, 5) + "D02*", xy(11, 5) + "D01*", "%TD*%"]
    # healthy VBUS at 0.50 mm elsewhere so the net is seen at width too
    b += ["%TO.N,VBUS*%", "D12*", xy(5, 8) + "D02*", xy(15, 8) + "D01*", "%TD*%"]
    # defect 4: SIG1 copper crossing the keepout rect (35..45, 30..38)
    b += ["%TO.N,SIG1*%", "D12*", xy(30, 34) + "D02*", xy(48, 34) + "D01*", "%TD*%"]
    # three fiducials, X2-tagged, non-collinear
    b += ["D13*", xy(4, 4) + "D03*", xy(46, 4) + "D03*", xy(25, 36) + "D03*"]
    return gerber(b)


def in1_cu() -> str:
    # defect 2: a routed signal on the plane layer
    b = ["%ADD11C,0.25*%", "%TO.N,SIG2*%", "D11*",
         xy(10, 10) + "D02*", xy(30, 10) + "D01*", "%TD*%"]
    return gerber(b)


def b_cu() -> str:
    b = ["%ADD11C,0.30*%", "%TO.N,GND*%", "D11*",
         xy(10, 20) + "D02*", xy(20, 20) + "D01*", "%TD*%"]
    return gerber(b)


def f_silk() -> str:
    # defect 3: one stroke wandering past the outline (x = 53 > 50)
    b = ["%ADD20C,0.15*%", "D20*",
         xy(40, 20) + "D02*", xy(53, 20) + "D01*"]
    return gerber(b)


def drill() -> str:
    lines = ["M48", "METRIC", "T01C3.200", "T02C0.300", "%", "G90", "T01"]
    for x, y in ((3, 3), (47, 3), (3, 37), (47, 37)):
        lines.append(f"X{x:.2f}Y{y:.2f}")
    lines.append("T02")  # thermal vias inside the zone (20..24, 16..20)
    for x, y in ((21, 17), (23, 17), (21, 19), (23, 19)):
        lines.append(f"X{x:.2f}Y{y:.2f}")
    lines.append("M30")
    return "\n".join(lines) + "\n"


BOARD_TOML = """\
[board]
name = "gerber-check-selftest"

[frame]
outline_bbox = [0.0, 0.0, 50.0, 40.0]
tolerance_mm = 0.5

[layers]
planes = ["In1_Cu"]

[nets.power]
patterns = ["VBUS", "GND"]
min_width_mm = 0.30

[silkscreen]
margin_mm = 0.0

[mounting_holes]
count = 4
diameter_mm = 3.2
tolerance_mm = 0.05

[fiducials]
count = 3
min_collinear_deviation_mm = 1.0

[[keepouts]]
name = "test_zone"
x1 = 35.0
y1 = 30.0
x2 = 45.0
y2 = 38.0
layers = ["F_Cu"]

[[thermal_vias]]
name = "pad_zone"
x1 = 20.0
y1 = 16.0
x2 = 24.0
y2 = 20.0
min_count = 4
"""

EXPECT_FAIL = ["power/width", "planes/In1_Cu", "silk/F_Silkscreen", "keepouts/test_zone"]
EXPECT_PASS = ["frame/origin", "drill/mounting-holes", "fiducials/count",
               "fiducials/collinear", "thermal-vias/pad_zone", "planes/... (none)"]


def write_package(root: Path) -> Path:
    fab = root / "fab"
    fab.mkdir(parents=True, exist_ok=True)
    (fab / "test-Edge_Cuts.gbr").write_text(edge_cuts())
    (fab / "test-F_Cu.gbr").write_text(f_cu())
    (fab / "test-In1_Cu.gbr").write_text(in1_cu())
    (fab / "test-B_Cu.gbr").write_text(b_cu())
    (fab / "test-F_Silkscreen.gbr").write_text(f_silk())
    (fab / "test-PTH.drl").write_text(drill())
    (root / "board.toml").write_text(BOARD_TOML)
    return fab


def check(root: Path) -> int:
    checker = Path(__file__).resolve().parent.parent / "validate_gerbers.py"
    p = subprocess.run(
        [sys.executable, str(checker), str(root / "fab"),
         "-c", str(root / "board.toml"), "--no-color"],
        capture_output=True, text=True,
    )
    out = p.stdout
    print(out)
    ok = True
    for name in EXPECT_FAIL:
        if not any(ln.startswith("FAIL") and name in ln for ln in out.splitlines()):
            print(f"MISSED DEFECT: expected FAIL {name}")
            ok = False
    for name in ("frame/origin", "drill/mounting-holes", "fiducials/count",
                 "thermal-vias/pad_zone"):
        if not any(ln.startswith("PASS") and name in ln for ln in out.splitlines()):
            print(f"FALSE ALARM: expected PASS {name}")
            ok = False
    if p.returncode == 0:
        print("checker exited 0 on a package with planted defects")
        ok = False
    print("SELF-TEST " + ("OK" if ok else "FAILED"))
    return 0 if ok else 1


def main() -> int:
    if "--check" in sys.argv:
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            write_package(root)
            return check(root)
    out = Path(sys.argv[1]) if len(sys.argv) > 1 else Path("test-package")
    fab = write_package(out)
    print(f"wrote {fab} and {out / 'board.toml'}")
    print("run:  python3 validate_gerbers.py "
          f"{fab} -c {out / 'board.toml'}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
