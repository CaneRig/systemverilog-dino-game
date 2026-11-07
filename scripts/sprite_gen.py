#!/usr/bin/env python3
"""Convert PNG sprite frames into a SystemVerilog texture module.

Every image is one frame. The whole frame is stored as a static image (no
splitting into parts). The module holds ONE synchronous ROM with one entry per
line, `{frame, row}` addressed and initialised in place; with several frames the
module gets an `i_frame` select input.

Usage:
    python3 sprite_gen.py dino.png -o out -n dino
    python3 sprite_gen.py run0.png run1.png run2.png -o out -n dino
    python3 sprite_gen.py run*.png -o out -n dino --flip-y

Only opacity matters (the texture controller paints every opaque texel in the
module's TARGET_COLOR), so a pixel is either transparent or opaque.
"""

import argparse
import os

import numpy as np
from PIL import Image

# Pixel classes
TRANSPARENT = 0
OPAQUE = 1


# ---------------------------------------------------------------- image input

def classify(path: str, alpha_thr: int) -> np.ndarray:
    """Load an image and reduce it to a (H, W) array of TRANSPARENT / OPAQUE."""
    img = Image.open(path).convert("RGBA")
    alpha = np.asarray(img, dtype=np.int32)[:, :, 3]
    return np.where(alpha < alpha_thr, TRANSPARENT, OPAQUE).astype(np.uint8)


def load_frames(paths: list[str], alpha_thr: int, flip_y: bool) -> np.ndarray:
    """Return a (F, H, W) stack. All frames must share one size. With flip_y
    row 0 is the bottom row of the image."""
    frames = [classify(p, alpha_thr) for p in paths]
    shapes = {f.shape for f in frames}
    if len(shapes) != 1:
        raise SystemExit(f"frames have different sizes: {shapes}")
    stack = np.stack(frames)
    return np.ascontiguousarray(stack[:, ::-1, :]) if flip_y else stack


# ------------------------------------------------------------------- preview

def write_preview(frames: np.ndarray, path: str, flip_y: bool, scale: int = 8) -> None:
    """All frames side by side, always drawn the way the PNGs look."""
    nf, h, w = frames.shape
    gap = 1
    img = Image.new("RGB", (nf * w + (nf - 1) * gap, h), (235, 235, 235))
    px = img.load()
    for f in range(nf):
        shown = frames[f][::-1] if flip_y else frames[f]
        for y in range(h):
            for x in range(w):
                if shown[y, x] != TRANSPARENT:
                    px[f * (w + gap) + x, y] = (30, 30, 30)
    img.resize((img.width * scale, img.height * scale), Image.NEAREST).save(path)


# -------------------------------------------------------- SystemVerilog emit

def rows_of(frame: np.ndarray) -> list[str]:
    """Encode a (H, W) frame as transparency row literals (1 = transparent).

    Leftmost pixel is the MSB, matching texture_controller's indexing.
    """
    return ["".join("1" if c == TRANSPARENT else "0" for c in row) for row in frame]


def rom_body(planes: list[list[str]], w: int, rows_per_frame: int | None) -> str:
    """Entries of the ROM, lowest address first (the order of an unpacked [DEPTH] range).

    With several frames every frame owns `rows_per_frame` (a power of two) entries so
    that the address is simply `{frame, row}`; the rows past the image are padding
    (1 = transparent, never addressed by texture_controller).
    """
    lines = []
    for f, bits in enumerate(planes):
        for r in range(rows_per_frame or len(bits)):
            real = r < len(bits)
            lines.append((f"{w}'b{bits[r] if real else '1' * w}",
                          f"frame {f} row {r}" if rows_per_frame else f"row {r}" if real else "pad"))
    out = []
    for i, (lit, note) in enumerate(lines):
        out.append(f"        {lit}{',' if i < len(lines) - 1 else ' '}  // {note}")
    return "\n".join(out)


def emit_module(name: str, frames: np.ndarray, paths: list[str], romstyle: str = "") -> str:
    """Generate the texture module. >1 frame adds an i_frame select input."""
    nf, h, w = frames.shape
    planes = [rows_of(f) for f in frames]

    fw = max(1, (nf - 1).bit_length())
    uy_w = max(1, (h - 1).bit_length())                 # = UY_W of the module
    pow2_frames = nf == 1 << fw
    frame_port = f"    input  wire [{fw - 1}:0]{' ' * 18}i_frame,\n" if nf > 1 else ""

    rows_per_frame = (1 << uy_w) if nf > 1 else None
    depth = (nf << uy_w) if nf > 1 else h

    if nf == 1:
        geometry = ""
        address = ("    logic [UY_W-1:0] rom_addr;\n\n"
                   "    assign rom_addr = uy;\n")
        mask = "    assign hline_trnsp = rom_q;\n"
    else:
        geometry = ("    localparam int NFRAMES      = {nf};\n"
                    "    localparam int ROM_ROWS     = 1 << UY_W;   // rows of one frame in the ROM (padded)\n").format(nf=nf)
        if pow2_frames:
            address = ("    logic [FRAME_W+UY_W-1:0] rom_addr;\n\n"
                       "    assign rom_addr = {i_frame, uy};\n")
            mask = "    assign hline_trnsp = rom_q;\n"
        else:
            # frames past the last one: address 0 (never out of the ROM) and a blank row
            address = ("    logic                    frame_ok, frame_ok_q;\n"
                       "    logic [FRAME_W+UY_W-1:0] rom_addr;\n\n"
                       "    assign frame_ok = (i_frame < NFRAMES);\n"
                       "    assign rom_addr = frame_ok ? {i_frame, uy} : '0;\n\n"
                       "    always_ff @(posedge i_clk) begin\n"
                       "        frame_ok_q <= frame_ok;\n"
                       "    end\n")
            mask = "    assign hline_trnsp = frame_ok_q ? rom_q : '1;   // past the last frame: blank\n"
        geometry += f"    localparam int FRAME_W      = {fw};\n"

    attr = f'    (* romstyle = "{romstyle}" *)\n' if romstyle else ""
    layout = ("one entry per row, address = {frame, row}" if nf > 1 else "one entry per row, address = row")

    return f"""import dino_pkg::*;
// =============================================================================
// Generated by sprite_gen.py -- do not edit.
// Represents texture: {name}
// Frame count: {nf}
// Image source(s): {paths}
// =============================================================================


module {name} #(
    parameter screen_color TARGET_COLOR = SCREEN_COLOR_FG
) (
    input  wire                          i_clk,
    input  wire                          i_rst,
    input  wire                          i_valid,

    input  wire [SCREEN_COORD_WIDTH-1:0] i_px,
    input  wire [SCREEN_COORD_WIDTH-1:0] i_py,

    input  wire [COORD_WIDTH-1:0]        i_tx,
    input  wire [COORD_WIDTH-1:0]        i_ty,
{frame_port}
    output logic                         o_valid,
    output screen_color                  o_color,
    output logic                         o_trnsp
);

    localparam int IMAGE_WIDTH  = {w};
    localparam int IMAGE_HEIGHT = {h};
    localparam int UY_W         = {uy_w};
{geometry}
    // ROM, initialised in place: 1 = transparent, {layout}.
    // Row 0 is the bottom row (y grows upward).
{attr}    logic [IMAGE_WIDTH-1:0] rom [{depth}] = '{{
{rom_body(planes, w, rows_per_frame)}
    }};

    logic [UY_W-1:0]        uy;          // row asked by the controller (combinational)
    logic [IMAGE_WIDTH-1:0] rom_q;       // the row, one clock later
    logic [IMAGE_WIDTH-1:0] hline_trnsp;

{address}
    // Synchronous read: the row asked now is back next clock, together with the controller's
    // second stage. `i_frame` has to come with `i_px` / `i_tx`.
    always_ff @(posedge i_clk) begin
        rom_q <= rom[rom_addr];
    end

{mask}
    texture_controller #(
        .IMAGE_WIDTH  (IMAGE_WIDTH),
        .IMAGE_HEIGHT (IMAGE_HEIGHT),
        .TARGET_COLOR (TARGET_COLOR)
    ) u_ctrl (
        .i_clk       (i_clk),
        .i_rst       (i_rst),
        .i_valid     (i_valid),
        .i_px        (i_px),
        .i_py        (i_py),
        .i_tx        (i_tx),
        .i_ty        (i_ty),
        .hline_trnsp (hline_trnsp),
        .uy          (uy),
        .o_valid     (o_valid),
        .o_color     (o_color),
        .o_trnsp     (o_trnsp)
    );

endmodule
"""


# ----------------------------------------------------------------------- main

def build(paths: list[str], outdir: str, name: str,
          alpha_thr: int, flip_y: bool, export_data: bool, romstyle: str = "") -> None:
    frames = load_frames(paths, alpha_thr, flip_y)
    nf, h, w = frames.shape
    os.makedirs(outdir, exist_ok=True)

    from pathlib import Path
    root_directory = Path(__file__).absolute().parent.parent # root/scripts/sprite_gen.py
    def source_name(p: str) -> str:
        try:
            return Path(p).absolute().relative_to(root_directory).as_posix()
        except ValueError:                       # image lives outside the repo
            return Path(p).as_posix()
    debug_image_parts = [source_name(p) for p in paths]

    print(f"{nf} frame(s), {w}x{h}")

    if export_data:
        preview_path = os.path.join(outdir, f"{name}_preview.png")
        write_preview(frames, preview_path, flip_y)
        print(f"preview -> {name}_preview.png")

    top_path = os.path.join(outdir, f"{name}.sv")
    with open(top_path, "w") as f:
        f.write(emit_module(name, frames, debug_image_parts, romstyle))
    print(f"wrote module -> {top_path}")


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("images", nargs="+")
    ap.add_argument("-m", "--moduleonly", action="store_false", help="disable export of image preview")
    ap.add_argument("-o", "--outdir", default="out")
    ap.add_argument("-n", "--name", default="sprite")
    ap.add_argument("--pad", type=int, default=1,
                    help="unused (kept for CLI compatibility; frames are no longer split into parts)")
    ap.add_argument("--alpha", type=int, default=128, help="alpha below this is transparent")
    ap.add_argument("--flip-y", action="store_true",
                    help="flip the image upside down: LUT row 0 = the bottom row of the PNG")
    ap.add_argument("--rects", help="unused (kept for CLI compatibility)")
    ap.add_argument("--romstyle", default="", choices=["", "M9K", "M10K", "MLAB", "logic"],
                    help="Quartus `romstyle` attribute of the ROM; empty = let the tool choose")
    a = ap.parse_args()
    os.makedirs(a.outdir, exist_ok=True)
    build(a.images, a.outdir, a.name, a.alpha, a.flip_y, a.moduleonly, a.romstyle)


if __name__ == "__main__":
    main()
