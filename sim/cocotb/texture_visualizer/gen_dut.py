#!/usr/bin/env python3
"""Scan rtl/renderer/textures for tex_* modules and emit dut.sv + modules.json.

cocotb elaborates one toplevel, so every discovered texture is instantiated in
dut.sv and its outputs are selected by the SEL input. Re-run this whenever a
texture is added or removed.

    python3 gen_dut.py
"""

from __future__ import annotations

import argparse
import json
import logging
import re
from pathlib import Path

log = logging.getLogger("gen_dut")

HERE = Path(__file__).parent          # sim/cocotb/<test_name>/
ROOT = HERE.parents[2]                # project root, whatever the test is called
RTL = ROOT / "rtl"
TEXDIR = RTL / "renderer" / "textures"

DEFAULT_W = 32
DEFAULT_H = 32

# A texture must expose the full sampler interface, or dut.sv cannot drive it.
REQUIRED_PORTS = ("i_clk", "i_rst", "i_valid", "i_px", "i_py", "i_tx", "i_ty",
                  "o_valid", "o_color", "o_trnsp")


def scan(path: Path) -> dict | None:
    """Pull the module name, size and frame-select width out of one file.

    Returns None (and logs why) for files that hold no usable texture.
    """
    rel = path.relative_to(ROOT)
    src = path.read_text()

    names = re.findall(r"^module\s+(\w+)", src, re.M)
    if not names:
        log.debug("  skip %s: no module declaration", rel)
        return None
    if len(names) > 1:
        log.warning("  %s declares %d modules %s, using the first",
                    rel, len(names), names)
    name = names[0]
    if not name.startswith("tex_"):
        log.debug("  skip %s: module '%s' is not a tex_* texture", rel, name)
        return None
    if name == "tex_controller":
        log.debug("  skip %s: tex_controller is the shared sampler", rel)
        return None

    # A tex_* name alone is not enough -- helper modules would be instantiated
    # with ports they do not have and break elaboration.
    missing = [p for p in REQUIRED_PORTS if not re.search(rf"\b{p}\b", src)]
    if missing:
        log.warning("  skip %s: module '%s' has no %s -- not a texture",
                    rel, name, ", ".join(missing))
        return None

    def param(pname: str, default: int) -> int:
        p = re.search(rf"localparam\s+int\s+{pname}\s*=\s*(\d+)\s*;", src)
        if p:
            return int(p.group(1))
        log.warning("  %s: no %s localparam, assuming %d", name, pname, default)
        return default

    fm = re.search(r"input\s+wire\s*\[\s*(\d+)\s*:\s*0\s*\]\s*i_frame", src)
    bits = int(fm.group(1)) + 1 if fm else 0
    mod = {
        "name": name,
        "path": str(rel).replace("\\", "/"),
        "width": param("IMAGE_WIDTH", DEFAULT_W),
        "height": param("IMAGE_HEIGHT", DEFAULT_H),
        "frame_bits": bits,
    }
    log.info("  found %-20s %3dx%-3d %-10s  %s", mod["name"], mod["width"],
             mod["height"],
             f"{1 << bits} frames" if bits else "still",
             mod["path"])
    return mod


def find() -> list[dict]:
    log.info("scanning %s", TEXDIR)
    if not TEXDIR.is_dir():
        raise SystemExit(f"texture directory not found: {TEXDIR}")

    files = sorted(TEXDIR.rglob("*.sv"))
    log.info("%d .sv file(s) under the texture tree", len(files))
    for f in files:
        log.debug("  file %s", f.relative_to(ROOT))

    mods = [m for p in files if (m := scan(p))]
    if not mods:
        raise SystemExit(f"no tex_* modules under {TEXDIR}")

    dupes = {m["name"] for m in mods if [x["name"] for x in mods].count(m["name"]) > 1}
    if dupes:
        raise SystemExit(f"duplicate texture module name(s): {sorted(dupes)}")

    log.info("%d texture(s) accepted, %d file(s) skipped",
             len(mods), len(files) - len(mods))
    return sorted(mods, key=lambda d: d["name"])


def sources() -> list[str]:
    """Every .sv under rtl/, packages first so they elaborate before use."""
    files = sorted(RTL.rglob("*.sv"))
    log.info("collecting sources from %s: %d .sv file(s)", RTL, len(files))
    pkgs, rest = [], []
    for f in files:
        if re.search(r"^\s*package\s+\w+", f.read_text(), re.M):
            log.info("  package  %s", f.relative_to(ROOT))
            pkgs.append(f)
        else:
            log.debug("  source   %s", f.relative_to(ROOT))
            rest.append(f)
    if not pkgs:
        log.warning("no package declarations found under %s -- if dino_pkg lives "
                    "outside rtl/, compile order may be wrong", RTL)
    return [str(f.relative_to(ROOT)).replace("\\", "/") for f in pkgs + rest]


def rtl_has_timescale() -> bool:
    """True if any RTL file carries a `timescale directive.

    Verilator's TIMESCALEMOD fires when only *some* modules declare one, so
    dut.sv has to match whatever the RTL does.
    """
    return any(re.search(r"^\s*`timescale", f.read_text(), re.M)
               for f in RTL.rglob("*.sv"))


def emit_test_json(mods: list[dict]) -> str:
    cfg = {
        "description": f"Viewer and regression for {len(mods)} tex_* texture modules",
        "sources": sources(),
    }
    if not rtl_has_timescale():
        # no directives anywhere, so give the simulator a global default instead
        cfg["timescale"] = ["1ns", "1ps"]
    return json.dumps(cfg, indent=2) + "\n"


def emit(mods: list[dict]) -> str:
    sel_w = max(1, (len(mods) - 1).bit_length())
    frame_w = max(1, max(m["frame_bits"] for m in mods))
    log.info("building dut.sv: sel is %d bit(s), i_frame is %d bit(s)", sel_w, frame_w)
    insts, arms = [], []
    for i, m in enumerate(mods):
        fc = "        .i_frame  (i_frame),\n" if m["frame_bits"] else ""
        log.info("  sel=%d  instantiate %-20s as u_%-2d %s", i, m["name"], i,
                 "(i_frame wired)" if m["frame_bits"] else "(no i_frame)")
        insts.append(f"""    {m['name']} #(.TARGET_COLOR(SCREEN_COLOR_FG)) u_{i} (
        .i_clk    (clk),
        .i_rst    (rst),
        .i_valid  (i_valid),
        .i_px     (i_px),
        .i_py     (i_py),
        .i_tx     (i_tx),
        .i_ty     (i_ty),
{fc}        .o_valid  (m_valid[{i}]),
        .o_color  (m_color[{i}]),
        .o_trnsp  (m_trnsp[{i}])
    );""")
        arms.append(f"            {sel_w}'d{i}: begin o_valid = m_valid[{i}];"
                    f" o_color = m_color[{i}]; o_trnsp = m_trnsp[{i}]; end")

    ts = "`timescale 1ns / 1ps\n" if rtl_has_timescale() else ""
    return f"""// Generated by gen_dut.py -- do not edit.
{ts}
import dino_pkg::*;

module dut (
    input  logic                         clk,
    input  logic                         rst,
    input  logic                         i_valid,

    input  logic [SCREEN_COORD_WIDTH-1:0] i_px,
    input  logic [SCREEN_COORD_WIDTH-1:0] i_py,

    input  logic [COORD_WIDTH-1:0]        i_tx,
    input  logic [COORD_WIDTH-1:0]        i_ty,

    input  logic [{frame_w - 1}:0]                        i_frame,
    input  logic [{sel_w - 1}:0]                        sel,

    output logic                         o_valid,
    output logic [$bits(screen_color)-1:0] o_color,
    output logic                         o_trnsp
);

    localparam int NMODS = {len(mods)};

    logic        m_valid [NMODS];
    screen_color m_color [NMODS];
    logic        m_trnsp [NMODS];

{chr(10).join(insts)}

    always_comb begin
        case (sel)
{chr(10).join(arms)}
            default: begin o_valid = 1'b0; o_color = '0; o_trnsp = 1'b1; end
        endcase
    end

endmodule
"""


def main() -> None:
    ap = argparse.ArgumentParser(description="Generate dut.sv from the texture RTL")
    ap.add_argument("-v", "--verbose", action="store_true",
                    help="log every file examined, including skipped ones")
    ap.add_argument("-q", "--quiet", action="store_true", help="warnings and errors only")
    a = ap.parse_args()
    logging.basicConfig(
        level=logging.DEBUG if a.verbose else logging.WARNING if a.quiet else logging.INFO,
        format="[gen_dut] %(levelname)s %(message)s" if a.verbose else "[gen_dut] %(message)s",
    )

    log.info("project root %s", ROOT)
    mods = find()

    for path, text in (("dut.sv", emit(mods)),
                       ("modules.json", json.dumps(mods, indent=2)),
                       ("test.json", emit_test_json(mods))):
        (HERE / path).write_text(text)
        log.info("wrote %s (%d bytes)", path, len(text))

    log.info("done: %d texture(s) instantiated in dut.sv", len(mods))


if __name__ == "__main__":
    main()