#!/usr/bin/env python3
"""Convert PNG sprite frames into SystemVerilog texture modules.

Single image  -> one texture module.
Several images -> the unchanging pixels become one static part, each changing
region becomes its own animated part, and a top module recombines them with an
`i_frame` select input.

Usage:
    python3 sprite_gen.py dino.png -o out -n dino
    python3 sprite_gen.py run0.png run1.png run2.png -o out -n dino
    python3 sprite_gen.py run*.png -o out -n dino --rects out/dino_rects.json
    python3 sprite_gen.py run*.png -o out -n dino --flip-y

Only opacity matters (the texture controller paints every opaque texel in the
module's TARGET_COLOR), so a pixel is either transparent or opaque.
"""

import argparse
import json
import os
from collections import deque
from dataclasses import dataclass, asdict

import numpy as np
from PIL import Image, ImageDraw

# Pixel classes
TRANSPARENT = 0
OPAQUE = 1


@dataclass
class Rect:
    x: int
    y: int
    w: int
    h: int

    def slice(self) -> tuple[slice, slice]:
        return slice(self.y, self.y + self.h), slice(self.x, self.x + self.w)

    def overlaps(self, other: "Rect", pad: int = 0) -> bool:
        return not (
            self.x + self.w + pad <= other.x
            or other.x + other.w + pad <= self.x
            or self.y + self.h + pad <= other.y
            or other.y + other.h + pad <= self.y
        )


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


# ------------------------------------------------------------ region analysis

def change_mask(frames: np.ndarray) -> np.ndarray:
    """(H, W) bool: True where any frame differs from frame 0."""
    return (frames != frames[0]).any(axis=0)


def find_boxes(mask: np.ndarray) -> list[Rect]:
    """Bounding box of each 8-connected blob of True pixels."""
    h, w = mask.shape
    seen = np.zeros_like(mask)
    boxes: list[Rect] = []
    for sy in range(h):
        for sx in range(w):
            if not mask[sy, sx] or seen[sy, sx]:
                continue
            seen[sy, sx] = True
            q = deque([(sy, sx)])
            y0 = y1 = sy
            x0 = x1 = sx
            while q:
                y, x = q.popleft()
                y0, y1 = min(y0, y), max(y1, y)
                x0, x1 = min(x0, x), max(x1, x)
                for dy in (-1, 0, 1):
                    for dx in (-1, 0, 1):
                        ny, nx = y + dy, x + dx
                        if 0 <= ny < h and 0 <= nx < w and mask[ny, nx] and not seen[ny, nx]:
                            seen[ny, nx] = True
                            q.append((ny, nx))
            boxes.append(Rect(x0, y0, x1 - x0 + 1, y1 - y0 + 1))
    return boxes


def merge_boxes(boxes: list[Rect], pad: int) -> list[Rect]:
    """Repeatedly fuse boxes that touch or overlap once grown by `pad`."""
    boxes = list(boxes)
    changed = True
    while changed:
        changed = False
        for i in range(len(boxes)):
            for j in range(i + 1, len(boxes)):
                a, b = boxes[i], boxes[j]
                if not a.overlaps(b, pad):
                    continue
                x0, y0 = min(a.x, b.x), min(a.y, b.y)
                x1 = max(a.x + a.w, b.x + b.w)
                y1 = max(a.y + a.h, b.y + b.h)
                boxes[i] = Rect(x0, y0, x1 - x0, y1 - y0)
                boxes.pop(j)
                changed = True
                break
            if changed:
                break
    return boxes


def static_box(frames: np.ndarray, dynamic: list[Rect]) -> Rect | None:
    """Bounding box of the opaque pixels left over outside the dynamic rects."""
    keep = frames[0] != TRANSPARENT
    for r in dynamic:
        keep[r.slice()] = False
    ys, xs = np.nonzero(keep)
    if len(ys) == 0:
        return None
    return Rect(int(xs.min()), int(ys.min()),
                int(xs.max() - xs.min() + 1), int(ys.max() - ys.min() + 1))


# ------------------------------------------------------------------- preview

def write_preview(frames: np.ndarray, dynamic: list[Rect], static: Rect | None,
                  path: str, flip_y: bool, scale: int = 8) -> None:
    """Frame 0 with the part rectangles, always drawn the way the PNG looks
    (rects are in LUT space, so they are un-flipped for display)."""
    h, w = frames[0].shape
    shown = frames[0][::-1] if flip_y else frames[0]
    img = Image.new("RGB", (w, h), (235, 235, 235))
    px = img.load()
    for y in range(h):
        for x in range(w):
            if shown[y, x] != TRANSPARENT:
                px[x, y] = (30, 30, 30)
    img = img.resize((w * scale, h * scale), Image.NEAREST)
    d = ImageDraw.Draw(img)

    def top(r: Rect) -> int:
        return (h - (r.y + r.h)) if flip_y else r.y

    if static is not None:
        d.rectangle([static.x * scale, top(static) * scale,
                     (static.x + static.w) * scale - 1,
                     (top(static) + static.h) * scale - 1], outline=(0, 140, 0), width=2)
    for i, r in enumerate(dynamic):
        d.rectangle([r.x * scale, top(r) * scale,
                     (r.x + r.w) * scale - 1, (top(r) + r.h) * scale - 1],
                    outline=(200, 0, 0), width=2)
        d.text((r.x * scale + 2, top(r) * scale + 2), str(i), fill=(200, 0, 0))
    img.save(path)


# -------------------------------------------------------- SystemVerilog emit

def rows_of(region: np.ndarray) -> list[str]:
    """Encode a (H, W) region as transparency row literals (1 = transparent).

    Leftmost pixel is the MSB, matching texture_controller's indexing.
    """
    return ["".join("1" if c == TRANSPARENT else "0" for c in row) for row in region]


def lut_body(planes: list[list[str]], w: int) -> str:
    """Emit an assignment pattern for a descending-range packed LUT, highest
    index first (the order SystemVerilog fills a descending packed range).

    Nothing is padded: texture_controller only ever hands out rows
    0..IMAGE_HEIGHT-1, and the module guards the frame index itself.
    """
    def rows(bits: list[str], ind: str) -> str:
        order = list(reversed(list(enumerate(bits))))
        return "\n".join(
            f"{ind}{w}'b{b}{',' if k < len(order) - 1 else ' '}  // row {i}"
            for k, (i, b) in enumerate(order))

    if len(planes) == 1:
        return rows(planes[0], "        ")
    return ",\n".join(
        f"        '{{  // frame {i}\n{rows(p, '            ')}\n        }}"
        for i, p in reversed(list(enumerate(planes))))


def emit_part(name: str, region_frames: list[np.ndarray], paths: list[str]) -> str:
    """Generate one texture module. >1 frame adds an i_frame select input."""
    h, w = region_frames[0].shape
    nf = len(region_frames)
    planes = [rows_of(reg) for reg in region_frames]

    fw = max(1, (nf - 1).bit_length())
    dims = f"[{nf - 1}:0]" if nf > 1 else ""
    frame_port = f"    input  wire [{fw - 1}:0]{' ' * 18}i_frame,\n" if nf > 1 else ""
    nframes_decl = f"    localparam int NFRAMES      = {nf};\n" if nf > 1 else ""
    if nf == 1:
        lookup = "TRNSP_LUT[uy]"
    elif nf == 1 << fw:
        lookup = "TRNSP_LUT[i_frame][uy]"          # every i_frame value is a frame
    else:
        lookup = "(i_frame < NFRAMES) ? TRNSP_LUT[i_frame][uy] : '1"  # past the end: blank

    return f"""import dino_pkg::*;
// =============================================================================
// Generated by sprite_gen.py -- do not edit.
// Represents texture: {name}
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
    localparam int UY_W         = (IMAGE_HEIGHT > 1) ? $clog2(IMAGE_HEIGHT) : 1;
{nframes_decl}
    // 1 = transparent. Row 0 is the bottom row (y grows upward).
    localparam logic {dims}[IMAGE_HEIGHT-1:0][IMAGE_WIDTH-1:0] TRNSP_LUT = '{{
{lut_body(planes, w)}
    }};

    logic [IMAGE_WIDTH-1:0] hline_trnsp;
    logic [UY_W-1:0]        uy;

    always_comb begin
        hline_trnsp = {lookup};
    end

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


def emit_top(name: str, parts: list[tuple[str, Rect, bool]], nframes: int, paths: list[str]) -> str:
    """Recombine the parts. Each part is offset by its rect origin."""
    fw = max(1, (nframes - 1).bit_length())
    frame_port = f"    input  wire [{fw - 1}:0]                  i_frame,\n" if nframes > 1 else ""

    insts = []
    for i, (mod, r, animated) in enumerate(parts):
        fconn = "        .i_frame     (i_frame),\n" if animated else ""
        tx = f"i_tx + COORD_WIDTH'({r.x} << FRACTIONAL_PART_WIDTH)" if r.x else "i_tx"
        ty = f"i_ty + COORD_WIDTH'({r.y} << FRACTIONAL_PART_WIDTH)" if r.y else "i_ty"
        insts.append(f"""    {mod} #(.TARGET_COLOR(TARGET_COLOR)) u_{i} (
        .i_clk       (i_clk),
        .i_rst       (i_rst),
        .i_valid     (i_valid),
        .i_px        (i_px),
        .i_py        (i_py),
        .i_tx        ({tx}),
        .i_ty        ({ty}),
{fconn}        .o_valid     (p_valid[{i}]),
        .o_color     (p_color[{i}]),
        .o_trnsp     (p_trnsp[{i}])
    );""")

    return f"""import dino_pkg::*;

// =============================================================================
// Generated by sprite_gen.py -- do not edit.
// Recombines {len(parts)} sub-texture(s) into one sprite.
// Texture name: {name}
// Frame count: {nframes}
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

    localparam int NPARTS = {len(parts)};

    logic        p_valid [NPARTS];
    screen_color p_color [NPARTS];
    logic        p_trnsp [NPARTS];

{chr(10).join(insts)}

    // Parts cover disjoint rectangles, so at most one is opaque per pixel.
    always_comb begin
        o_color = SCREEN_COLOR_NONE;
        o_trnsp = 1'b1;
        for (int i = 0; i < NPARTS; i++) begin
            if (!p_trnsp[i]) begin
                o_color = p_color[i];
                o_trnsp = 1'b0;
            end
        end
    end

    assign o_valid = p_valid[0];

endmodule
"""


# ----------------------------------------------------------------------- main

def build(paths: list[str], outdir: str, name: str, pad: int,
          alpha_thr: int, flip_y: bool, rects_in: str | None, export_data: bool) -> None:
    frames = load_frames(paths, alpha_thr, flip_y)
    nf, h, w = frames.shape
    subdir = os.path.join(outdir, f"{name}_parts")
    os.makedirs(subdir, exist_ok=True)

    from pathlib import Path
    root_directory = Path(__file__).absolute().parent.parent # root/scripts/sprite_gen.py
    debug_image_parts = [Path(p).relative_to(root_directory).as_posix() for p in paths]

    if nf == 1:
        dynamic: list[Rect] = []
    elif rects_in:
        dynamic = [Rect(**d) for d in json.load(open(rects_in))]
        print(f"loaded {len(dynamic)} rect(s) from {rects_in}")
    else:
        dynamic = merge_boxes(find_boxes(change_mask(frames)), pad)

    static = static_box(frames, dynamic)

    if export_data:
        rects_path = os.path.join(outdir, f"{name}_rects.json")
        json.dump([asdict(r) for r in dynamic], open(rects_path, "w"), indent=2)
        write_preview(frames, dynamic, static, os.path.join(outdir, f"{name}_preview.png"), flip_y)

    print(f"{nf} frame(s), {w}x{h}")
    if static:
        print(f"  static  {static.x:3d},{static.y:3d}  {static.w}x{static.h}")
    for i, r in enumerate(dynamic):
        print(f"  part {i}  {r.x:3d},{r.y:3d}  {r.w}x{r.h}")
    
    if export_data:
        print(f"\npreview -> {name}_preview.png")
        print(f"rects   -> {rects_path}   (edit it, then re-run with --rects)")

    parts: list[tuple[str, Rect, bool]] = []

    if static is not None:
        reg = frames[0][static.slice()].copy()
        for r in dynamic:
            # Punch the *intersection* of the dynamic rect with the static
            # box out of the static layer -- not the dynamic rect's own
            # (r.y, r.w/r.h), which over-punches whenever the dynamic rect
            # starts above/left of the static box (its start clips to the
            # box edge but its full height/width doesn't, eating rows/cols
            # the dynamic part never covers). That was leaving a hole full
            # of wrongly-punched-out pixels in e.g. tex_ptero_static.
            iy0 = max(static.y, r.y) - static.y
            ix0 = max(static.x, r.x) - static.x
            iy1 = min(static.y + static.h, r.y + r.h) - static.y
            ix1 = min(static.x + static.w, r.x + r.w) - static.x
            if iy1 > iy0 and ix1 > ix0:
                reg[iy0:iy1, ix0:ix1] = TRANSPARENT
        if (reg == TRANSPARENT).all():
            # Correct punching can leave nothing behind (the dynamic parts
            # fully cover the static footprint) -- skip a dead, all-blank module.
            print("  static region is fully covered by the dynamic part(s) -- skipping")
            static = None
        else:
            mod = f"{name}_static"
            open(os.path.join(subdir, f"{mod}.sv"), "w").write(emit_part(mod, [reg], debug_image_parts))
            parts.append((mod, static, False))

    for i, r in enumerate(dynamic):
        regs = [frames[f][r.slice()] for f in range(nf)]
        mod = f"{name}_p{i}"
        open(os.path.join(subdir, f"{mod}.sv"), "w").write(emit_part(mod, regs, debug_image_parts))
        parts.append((mod, r, nf > 1))

    open(os.path.join(outdir, f"{name}.sv"), "w").write(emit_top(name, parts, nf, debug_image_parts))
    print(f"\nwrote {len(parts)} part(s) -> {subdir}/")
    print(f"wrote top module    -> {os.path.join(outdir, name + '.sv')}")


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("images", nargs="+")
    ap.add_argument("-m", "--moduleonly", action="store_false", help="disable export of image preview and json rects")
    ap.add_argument("-o", "--outdir", default="out")
    ap.add_argument("-n", "--name", default="sprite")
    ap.add_argument("--pad", type=int, default=1,
                    help="merge change-blobs within this many pixels")
    ap.add_argument("--alpha", type=int, default=128, help="alpha below this is transparent")
    ap.add_argument("--flip-y", action="store_true",
                    help="flip the image upside down: LUT row 0 = the bottom row of the PNG")
    ap.add_argument("--rects", help="use hand-edited rects JSON instead of detecting")
    a = ap.parse_args()
    os.makedirs(a.outdir, exist_ok=True)
    build(a.images, a.outdir, a.name, a.pad, a.alpha, a.flip_y, a.rects, a.moduleonly)


if __name__ == "__main__":
    main()
