# gerber-check

Checks a KiCad fab package against what you meant to build. It reads the
exported gerbers and drill files — not the KiCad project — because the gerbers
are what the factory builds.

One file. No dependencies. No install. Doesn't need KiCad running.

Why this check is the one that pays, and the failures that motivated each
rule, are written up at
[mouro.ai/blog/pcb-design-with-ai](https://mouro.ai/blog/pcb-design-with-ai/).
It came out of [pcb-agent](https://github.com/ramalamadingdong/pcb-agent),
which designs the whole board an agent hands you; this is just the last
gate, useful on any fab package from any tool.

## Setup

```bash
curl -O https://raw.githubusercontent.com/ramalamadingdong/gerber-check/master/validate_gerbers.py
python3 validate_gerbers.py --init      # writes board.toml
python3 validate_gerbers.py ./fab/
```

That's it. Python 3.11 or newer, which every current distro and macOS `brew
install python` already has.

Exit code is non-zero if anything fails, so it drops straight into a Makefile,
a CI job, or a pre-order gate.

## What it catches

Things that pass ERC, pass DRC, pass every fab export, and still ship a
broken board:

| Check | Why nothing else sees it |
| --- | --- |
| A net in pieces, or two nets that touch | DRC judged the board before it was plotted. A pour nobody filled, a layer nobody wrote and a hole that is not in the drill file come after that. This follows the copper from pad to pad, through every layer and hole. |
| Holes beside their pads, missing or of another size | The drill file is a file of its own, with an origin of its own. |
| Pads the solder mask covers, or a mask or stencil that lies beside its pads | They are plotted by margins and rules that DRC has no opinion on. |
| Parts that get no solder paste, one opening of the stencil over two nets | The same. |
| Pours that are not there | The net still hangs together, on the router's thin tracks. |
| An outline that is not closed, a line across the board that nobody announced | A fab guesses, or cuts there. |
| A zip with other files in it than the ones you looked at | The zip is what you upload. |
| Signal traces on a layer you declared a plane | DRC doesn't know it's a plane. Breaks the reference for anything routed over it. |
| Power nets at default trace width | Generated netclass patterns (`VCC*`, `VDD*`, `+*V`) match none of the usual net names. Nothing errors, the traces just come out thin. |
| Missing mounting holes | Not netlist objects. Nothing emits them unless you write the pass, nothing checks unless you write this. |
| Silkscreen past the board outline | The fab clips it. Boards print bare. |
| Fiducials missing, collinear, or inside a keepout | Keepout rules ban pours, tracks and vias — not pads. |
| Too few thermal vias under an exposed pad | No rule covers "enough". |
| Keepout not actually clear, on any layer | You checked the layer you were looking at. |
| RF trace over length budget | Nothing measures it. |
| Vias in solder pads | Cheap assembly does not plug them, and the solder drains through. |
| The package's netlist against your own | Give it an IPC-D-356 file and a `netlist.csv`: every pin is compared. |
| A package older than the board | With `--board` and the exporter's `source.json`, a board changed since export fails. |
| Missing copper layer | The export's job file says how many there are. |

Gerbers are recognised by name (`-In1_Cu`), by the X2 attribute that says
which layer they are, and by extension (`.gtl`, `.g1`, `.gbl`), in that order.

## The frame assertion

Every rectangle in `board.toml` is in absolute board coordinates. If your
export lands the board somewhere else, those rectangles point at empty space,
find no copper, and would otherwise report PASS — a keepout that passes
because the checker looked in the wrong place.

So set the outline you expect:

```toml
[frame]
outline_bbox = [0.0, 0.0, 68.58, 53.34]
tolerance_mm = 0.5
```

Without it, coordinate-based checks report SKIP instead of PASS.

## board.toml

The config is the point. Every rule you add is one you never have to remember
again, and anything you find by hand becomes a line in here.

```toml
[layers]
planes = ["In1_Cu", "In2_Cu"]

[nets.power]
patterns = ["VBUS", "VSYS", "+3V3", "GND", "VDD*"]
min_width_mm = 0.30

[mounting_holes]
count = 4
diameter_mm = 3.2

[[keepouts]]
name = "antenna"
x1 = 100.0
y1 = 80.0
x2 = 112.0
y2 = 88.0
```

`--init` writes a commented starter with all of it.

Rules you don't configure report `SKIP`, not `PASS`. A check you haven't
written isn't a check that passed.

## Exporting from KiCad

Turn on X2 attributes when you export. Net names and fiducial tags ride in
those, and without them the net-aware checks have nothing to read.

```bash
kicad-cli pcb export gerbers --output fab/ board.kicad_pcb
kicad-cli pcb export drill --output fab/ --format excellon board.kicad_pcb
```

## Tests

`tests/make_test_package.py` writes a synthetic fab package with known defects
— a thin power trace, a signal on a plane layer, silkscreen off the board
edge, copper in a keepout — and with `--check` runs the checker against it
and asserts every planted defect is caught.

`tests/test_validate_gerbers.py` holds the cases where a check once passed
something it should have failed. `tests/test_fab_package.py` damages a package
one thing at a time, and asks for each whether it is found.

## Where changes are made

`validate_gerbers.py` is the same file as `scripts/validate_gerbers.py` in
[pcb-agent](https://github.com/ramalamadingdong/pcb-agent), copied here so it
can be used alone. Two of its checks need the rest of that repo and stay
skipped without it: `assembly` (`[fab.jlc]`) and `critical/nets`
(`[[route.critical]]`).

## Scope

Runs on fab output. It says nothing about whether the board works —
done and clean and fabricated isn't the same as working. It replaces the
review pass you keep forgetting, not bring-up.

MIT.
