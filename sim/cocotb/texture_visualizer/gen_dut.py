#!/usr/bin/env python3
"""Scan rtl/renderer/textures for tex_* modules and emit dut.sv + modules.json
+ test.json for this test. Run before every simulation (run.py does this for
you) -- the RTL is the source of truth, nothing about the texture set is
hardcoded here.

    python3 gen_dut.py [-v|-q]
"""

from __future__ import annotations

import argparse
import json
import logging
import os
import re
from pathlib import Path

log = logging.getLogger("gen_dut")

HERE = Path(__file__).parent          # sim/cocotb/texture_visualizer/
ROOT = HERE.parents[2]                # project root
RTL = ROOT / "rtl"
PKG_DIR = RTL / "pkgs"
TEXDIR = RTL / "renderer" / "textures"
CANARY_DIR = HERE / "canary"

DEFAULT_SIZE = 64  # fallback when a module's extent cannot be determined

# A texture must expose the full sampler interface, or dut.sv cannot drive it.
REQUIRED_PORTS = ("i_clk", "i_rst", "i_valid", "i_px", "i_py", "i_tx", "i_ty",
                  "o_valid", "o_color", "o_trnsp")

INST_START_RE = re.compile(r"(\w+)\s*#\(\.TARGET_COLOR\(TARGET_COLOR\)\)\s*u_\d+\s*\(")
OFFSET_RE = re.compile(r"i_t([xy])\s*\(\s*i_t\1\s*\+\s*COORD_WIDTH'\((\d+)\s*<<")


def scan_file(path: Path) -> tuple[str, str] | None:
    """Return (module_name, source_text), or None if the file holds no
    texture module (logging why)."""
    rel = path.relative_to(ROOT)
    src = path.read_text()

    names = re.findall(r"^\s*module\s+(\w+)", src, re.M)
    if not names:
        log.debug("  skip %s: no module declaration", rel)
        return None
    if len(names) > 1:
        log.warning("  %s declares %d modules %s, using the first",
                    rel, len(names), names)
    name = names[0]
    if not name.startswith("tex_"):
        log.debug("  skip %s: module '%s' does not start with tex_", rel, name)
        return None

    missing = [p for p in REQUIRED_PORTS if not re.search(rf"\b{p}\b", src)]
    if missing:
        log.warning("  skip %s: module '%s' is missing %s -- not a texture",
                    rel, name, ", ".join(missing))
        return None
    return name, src


def frame_bits(src: str) -> int:
    m = re.search(r"input\s+wire\s*\[\s*(\d+)\s*:\s*0\s*\]\s*i_frame\b", src)
    return int(m.group(1)) + 1 if m else 0


def leaf_size(src: str) -> tuple[int, int] | None:
    """Width/height for a module that declares its own IMAGE_WIDTH/HEIGHT."""
    w = re.search(r"localparam\s+int\s+IMAGE_WIDTH\s*=\s*(\d+)\s*;", src)
    h = re.search(r"localparam\s+int\s+IMAGE_HEIGHT\s*=\s*(\d+)\s*;", src)
    if w and h:
        return int(w.group(1)), int(h.group(1))
    return None


def composite_size(src: str, sizes: dict[str, tuple[int, int]]) -> tuple[int, int] | None:
    """Bounding box of a combiner module, from its part instantiations'
    (offset, part-size), e.g. `.i_tx (i_tx + COORD_WIDTH'(14 << ...))`.

    Parts are matched by scanning between consecutive instantiation headers
    rather than balancing parens, since offsets nest a cast inside the port
    connection inside the instantiation -- three levels deep.
    """
    starts = list(INST_START_RE.finditer(src))
    max_w = max_h = 0
    found = False
    for i, m in enumerate(starts):
        part_name = m.group(1)
        if part_name not in sizes:
            continue
        end = starts[i + 1].start() if i + 1 < len(starts) else len(src)
        block = src[m.end():end]
        pw, ph = sizes[part_name]
        ox = oy = 0
        for axis, off in OFFSET_RE.findall(block):
            if axis == "x":
                ox = int(off)
            else:
                oy = int(off)
        max_w = max(max_w, ox + pw)
        max_h = max(max_h, oy + ph)
        found = True
    return (max_w, max_h) if found else None


def find(with_canary: bool = False) -> list[dict]:
    log.info("scanning %s", TEXDIR)
    if not TEXDIR.is_dir():
        raise SystemExit(f"texture directory not found: {TEXDIR}")

    files = sorted(TEXDIR.rglob("*.sv"))
    log.info("%d .sv file(s) found under the texture tree", len(files))
    for f in files:
        log.info("  file %s", f.relative_to(ROOT))

    canary_names: set[str] = set()
    if with_canary:
        canary_files = sorted(CANARY_DIR.glob("*.sv"))
        log.info("--with-canary: also scanning %s (%d file(s))",
                 CANARY_DIR, len(canary_files))
        for f in canary_files:
            log.info("  file %s", f.relative_to(ROOT))
        canary_names = {scan_file(f)[0] for f in canary_files if scan_file(f)}
        files = files + canary_files

    scanned: dict[str, tuple[Path, str]] = {}
    for f in files:
        r = scan_file(f)
        if r:
            name, src = r
            if name in scanned:
                raise SystemExit(f"duplicate texture module name: {name}")
            scanned[name] = (f, src)

    # Leaves first (own IMAGE_WIDTH/HEIGHT), then composites can size from them.
    sizes: dict[str, tuple[int, int]] = {}
    for name, (_, src) in scanned.items():
        sz = leaf_size(src)
        if sz:
            sizes[name] = sz

    mods = []
    for name, (path, src) in scanned.items():
        size = sizes.get(name) or composite_size(src, sizes)
        if not size:
            log.warning("  %s: could not determine extent, using default %dx%d",
                        name, DEFAULT_SIZE, DEFAULT_SIZE)
            size = (DEFAULT_SIZE, DEFAULT_SIZE)
        bits = frame_bits(src)
        mod = {
            "name": name,
            "path": str(path.relative_to(ROOT)).replace("\\", "/"),
            "width": size[0],
            "height": size[1],
            "frame_bits": bits,
        }
        if name in canary_names:
            mod["canary"] = True
        log.info("  found %-20s %4dx%-4d %-10s  %s%s", name, size[0], size[1],
                 f"{1 << bits} frames" if bits else "still", mod["path"],
                 "  [CANARY]" if name in canary_names else "")
        mods.append(mod)

    if not mods:
        raise SystemExit(f"no tex_* modules under {TEXDIR}")
    log.info("%d texture(s) accepted, %d file(s) skipped",
             len(mods), len(files) - len(mods))
    return sorted(mods, key=lambda d: d["name"])


def sources(with_canary: bool = False) -> list[str]:
    """dino_pkg, the shared sampler, and every file under the texture tree.

    Narrowed on purpose: the rest of rtl/ (game logic, other packages) isn't
    needed to elaborate a texture and some of it doesn't even build clean, so
    pulling it in via collect_all_rtl() would break this test for reasons
    that have nothing to do with textures.
    """
    files = [PKG_DIR / "dino_pkg.sv", RTL / "renderer" / "texture_controller.sv"]
    files += sorted(TEXDIR.rglob("*.sv"))
    if with_canary:
        files += sorted(CANARY_DIR.glob("*.sv"))
    return [str(f.relative_to(ROOT)).replace("\\", "/") for f in files]


def emit_dut(mods: list[dict]) -> str:
    sel_w = max(1, (len(mods) - 1).bit_length())
    frame_w = max(1, max(m["frame_bits"] for m in mods))
    log.info("building dut.sv: sel is %d bit(s), i_frame is %d bit(s), %d module(s)",
             sel_w, frame_w, len(mods))
    insts, arms = [], []
    for i, m in enumerate(mods):
        bits = m["frame_bits"]
        fc = f"        .i_frame  (i_frame[{bits - 1}:0]),\n" if bits else ""
        log.info("  instantiate sel=%-3d %-20s as u_%d %s", i, m["name"], i,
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

    return f"""// Generated by gen_dut.py -- do not edit.
import dino_pkg::*;

module dut (
    input  logic                          clk,
    input  logic                          rst,
    input  logic                          i_valid,

    input  logic [SCREEN_COORD_WIDTH-1:0] i_px,
    input  logic [SCREEN_COORD_WIDTH-1:0] i_py,

    input  logic [COORD_WIDTH-1:0]        i_tx,
    input  logic [COORD_WIDTH-1:0]        i_ty,

    input  logic [{frame_w - 1}:0]                        i_frame,
    input  logic [{sel_w - 1}:0]                        sel,

    output logic                          o_valid,
    output logic [$bits(screen_color)-1:0] o_color,
    output logic                          o_trnsp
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


def emit_test_json(mods: list[dict], with_canary: bool = False) -> str:
    cfg = {
        "description": f"Viewer and regression for {len(mods)} tex_* texture module(s)",
        "sources": sources(with_canary),
        "timescale": ["1ns", "1ps"],
    }
    return json.dumps(cfg, indent=2) + "\n"


def main() -> None:
    ap = argparse.ArgumentParser(description="Generate dut.sv from the texture RTL")
    ap.add_argument("-v", "--verbose", action="store_true", help="log every file, incl. skipped")
    ap.add_argument("-q", "--quiet", action="store_true", help="warnings and errors only")
    ap.add_argument("--with-canary", action="store_true",
                    help="also include canary/tex_canary_bad_bounds.sv, a deliberately "
                    "broken texture used to prove the checks catch a real bug "
                    "(see test_canary_catches_bad_bounds)")
    a = ap.parse_args()
    with_canary = a.with_canary or os.environ.get("TEX_CANARY") == "1"
    logging.basicConfig(
        level=logging.DEBUG if a.verbose else logging.WARNING if a.quiet else logging.INFO,
        format="[gen_dut] %(message)s",
    )

    log.info("project root %s", ROOT)
    mods = find(with_canary)

    for path, text in (("dut.sv", emit_dut(mods)),
                       ("modules.json", json.dumps(mods, indent=2) + "\n"),
                       ("test.json", emit_test_json(mods, with_canary))):
        (HERE / path).write_text(text)
        log.info("wrote %s (%d bytes)", path, len(text))

    log.info("done: %d texture(s) instantiated in dut.sv", len(mods))


if __name__ == "__main__":
    main()
