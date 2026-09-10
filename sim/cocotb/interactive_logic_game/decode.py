"""Decode dino_pkg packed words into plain Python values.

Constants are read out of the RTL at import time (see sv_pkg.py) rather than
copied by hand, because hand-copied tables drift: the obstacle sprite sizes here
were silently wrong for a while after obsticle_generator.sv changed.

Sources consulted, all optional -- each falls back to a built-in default if it
cannot be found or parsed, and PKG_ORIGIN records what actually happened:

  rtl/**/dino_pkg.sv            widths, screen size, speeds, texture_t,
                                game_state_t, dino dimensions
  rtl/**/obsticle_generator.sv  obstacle width/height/y/texture case tables
  rtl/**/dino_controller.sv     dino_state_t

Set DINO_RTL_ROOT to point at rtl/ when running from outside the repository.
"""

import sv_pkg
from sv_pkg import PkgError, to_signed

# --------------------------------------------------------------------------- #
# Fallbacks, used only when the RTL cannot be read. Values as of dino_pkg.sv
# with NO_RENDER_X_BORDERS = 60.
# --------------------------------------------------------------------------- #
_FALLBACK = {
    "FRACTIONAL_PART_WIDTH": 6,
    "COLOR_DEPTH": 2,
    "TEXTURE_WIDTH": 5,
    "SPEED_WIDTH": 12,
    "COORD_WIDTH": 16,
    "RENDER_WIDTH": 37,
    "COLLIDER_WIDTH": 64,
    "OBSTICLE_COUNT": 5,
    "NO_RENDER_X_BORDERS": 60,
    "SCREEN_WIDTH": 316,
    "SCREEN_HEIGH": 128,
    "DINO_X_POS": 70,
    "SPEED_DROP_COEFFICIENT": 192,
    "INITIAL_SPEED": 32,
    "ACCELERATION": 0,
    "MAX_SPEED": 832,
    "INTIAL_JUMP_VELOCITY": 512,
    "DROP_VELOCITY": 170,
    "GRAVITY": -39,
    "MIN_JUMP_HEIGHT": 1066,
    "MAX_JUMP_HEIGHT": 4778,
    "DIM_DINO_STANDING": {"width": 20, "height": 21},
    "DIM_DINO_DUCK": {"width": 20, "height": 10},
}

_FALLBACK_TEXTURES = {
    "TEX_DINO_IDLE1": 0, "TEX_DINO_RUN": 1, "TEX_DINO_IDLE": 2,
    "TEX_DINO_DUCK": 3, "TEX_CACTUS_LARGE_1": 4, "TEX_CACTUS_LARGE_2": 5,
    "TEX_CACTUS_LARGE_3": 6, "TEX_CACTUS_SMALL_1": 7, "TEX_CACTUS_SMALL_2": 8,
    "TEX_PTERODACTYL": 9,
}
_FALLBACK_STATES = {
    "GAME_IDLE": 0, "GAME_RUNNING": 1, "GAME_GAMEOVER": 2, "GAME_PAUSED": 3,
}
_FALLBACK_DINO_STATES = {
    "DINO_RUN": 0, "DINO_JUMP": 1, "DINO_DUCK": 2, "DINO_DROP": 3,
}
_FALLBACK_OBS = {
    "width": {0: 12, 1: 28, 2: 20, 3: 41, 4: 67, None: 40},
    "height": {0: 35, 1: 35, 2: 40, 3: 40, 4: 40, None: 40},
    "y": {5: 40, 6: 20, 7: 10, None: 0},
    "texture": {0: "TEX_CACTUS_SMALL_1", 1: "TEX_CACTUS_SMALL_2",
                2: "TEX_CACTUS_LARGE_1", 3: "TEX_CACTUS_LARGE_2",
                4: "TEX_CACTUS_LARGE_3", None: "TEX_PTERODACTYL"},
}

NUM_OBS_TYPES = 8


# --------------------------------------------------------------------------- #
# Load
# --------------------------------------------------------------------------- #

def _load():
    """Return (constants, textures, states, dino_states, obs_tables, notes)."""
    notes = []
    consts = dict(_FALLBACK)
    textures = dict(_FALLBACK_TEXTURES)
    states = dict(_FALLBACK_STATES)
    dino_states = dict(_FALLBACK_DINO_STATES)
    obs = {k: dict(v) for k, v in _FALLBACK_OBS.items()}

    try:
        root = sv_pkg.find_rtl_root()
    except PkgError as exc:
        notes.append(f"built-in defaults ({exc})")
        return consts, textures, states, dino_states, obs, notes

    # -- dino_pkg.sv --------------------------------------------------------
    try:
        text = sv_pkg.read_source("dino_pkg.sv", root)
        parsed = sv_pkg.parse_localparams(text)
        missing = [k for k in _FALLBACK if k not in parsed]
        consts.update({k: v for k, v in parsed.items() if k in _FALLBACK})
        notes.append("dino_pkg.sv"
                     + (f" (missing {', '.join(missing)})" if missing else ""))

        try:
            textures.clear()
            textures.update(sv_pkg.parse_enum(text, "texture_t"))
        except PkgError as exc:
            textures.update(_FALLBACK_TEXTURES)
            notes.append(f"texture_t default ({exc})")

        try:
            states.clear()
            states.update(sv_pkg.parse_enum(text, "game_state_t"))
        except PkgError as exc:
            states.update(_FALLBACK_STATES)
            notes.append(f"game_state_t default ({exc})")
    except PkgError as exc:
        notes.append(f"dino_pkg.sv default ({exc})")

    # -- obsticle_generator.sv ----------------------------------------------
    try:
        text = sv_pkg.read_source("obsticle_generator.sv", root)
        for func, key in (("obs_width", "width"), ("obs_height", "height"),
                          ("obs_y", "y"), ("obs_texture", "texture")):
            obs[key] = sv_pkg.parse_case_function(text, func)
        notes.append("obsticle_generator.sv")
    except PkgError as exc:
        notes.append(f"obstacle tables default ({exc})")

    # -- dino_controller.sv --------------------------------------------------
    try:
        text = sv_pkg.read_source("dino_controller.sv", root)
        dino_states.clear()
        dino_states.update(sv_pkg.parse_enum(text, "dino_state_t"))
        notes.append("dino_controller.sv")
    except PkgError as exc:
        dino_states.update(_FALLBACK_DINO_STATES)
        notes.append(f"dino_state_t default ({exc})")

    return consts, textures, states, dino_states, obs, notes


_C, _TEX, _STATES, _DINO_STATES, _OBS, _NOTES = _load()

PKG_ORIGIN = " + ".join(_NOTES)

# --------------------------------------------------------------------------- #
# Constants, promoted to module globals so callers read them as plain names
# --------------------------------------------------------------------------- #
globals().update({k: v for k, v in _C.items() if not isinstance(v, dict)})

FRACTIONAL_PART_WIDTH = _C["FRACTIONAL_PART_WIDTH"]
MANTISSA = 1 << FRACTIONAL_PART_WIDTH
COORD_WIDTH = _C["COORD_WIDTH"]
TEXTURE_WIDTH = _C["TEXTURE_WIDTH"]
RENDER_WIDTH = _C["RENDER_WIDTH"]
COLLIDER_WIDTH = _C["COLLIDER_WIDTH"]
OBSTICLE_COUNT = _C["OBSTICLE_COUNT"]
SCREEN_WIDTH = _C["SCREEN_WIDTH"]
SCREEN_HEIGH = _C["SCREEN_HEIGH"]
NO_RENDER_X_BORDERS = _C["NO_RENDER_X_BORDERS"]
DINO_X_POS = _C["DINO_X_POS"]

DIM_DINO_STANDING = _C["DIM_DINO_STANDING"]
DIM_DINO_DUCK = _C["DIM_DINO_DUCK"]

COORD_MASK = (1 << COORD_WIDTH) - 1
TEX_NONE = (1 << TEXTURE_WIDTH) - 1            # any code outside texture_t

# enum members become module-level names: TEX_DINO_RUN, GAME_RUNNING, DINO_JUMP
globals().update(_TEX)
globals().update(_STATES)
globals().update(_DINO_STATES)

TEXTURE_NAMES = {v: k.replace("TEX_", "") for k, v in _TEX.items()}
TEXTURE_NAMES[TEX_NONE] = "NONE"
STATE_NAMES = {v: k.replace("GAME_", "") for k, v in _STATES.items()}
DINO_STATE_NAMES = {v: k.replace("DINO_", "") for k, v in _DINO_STATES.items()}


def _build_texture_size():
    """texture code -> (width, height) in whole pixels.

    A renderer_t word carries only texture + x + y, so the sprite extent has to
    be looked up. Obstacle sizes come from obsticle_generator's case tables,
    keyed by type id, mapped through obs_texture to texture codes.
    """
    sizes = {}
    for type_id in range(NUM_OBS_TYPES):
        name = sv_pkg.lookup(_OBS["texture"], type_id)
        code = _TEX.get(name)
        if code is None:
            continue
        sizes.setdefault(code, (sv_pkg.lookup(_OBS["width"], type_id),
                                sv_pkg.lookup(_OBS["height"], type_id)))

    stand = (DIM_DINO_STANDING["width"] // MANTISSA, DIM_DINO_STANDING["height"] // MANTISSA)
    duck = (DIM_DINO_DUCK["width"] // MANTISSA, DIM_DINO_DUCK["height"] // MANTISSA)
    for name in ("TEX_DINO_RUN", "TEX_DINO_IDLE", "TEX_DINO_IDLE1"):
        if name in _TEX:
            sizes[_TEX[name]] = stand
    if "TEX_DINO_DUCK" in _TEX:
        sizes[_TEX["TEX_DINO_DUCK"]] = duck
    return sizes


TEXTURE_SIZE = _build_texture_size()

# obstacle type id -> ground offset in px, for reference in the debug panel
OBS_Y_BY_TYPE = {i: sv_pkg.lookup(_OBS["y"], i) for i in range(NUM_OBS_TYPES)}


# --------------------------------------------------------------------------- #
# Helpers
# --------------------------------------------------------------------------- #

def fx_to_px(value: int) -> float:
    """Fixed point (FRACTIONAL_PART_WIDTH fractional bits) -> pixels."""
    return value / MANTISSA


def sig(handle, name: str) -> int:
    """int(handle.value) with the signal name attached to X/Z failures."""
    try:
        return int(handle.value)
    except ValueError as exc:
        raise ValueError(f"{name} is not 0/1 (raw {handle.value!r}): {exc}") from exc


def has_x(handle) -> bool:
    """True when the signal contains any X or Z bits."""
    try:
        int(handle.value)
    except ValueError:
        return True
    return False


class Renderer:
    """One decoded renderer_t word: {texture, x, y}, x/y fixed point."""

    __slots__ = ("texture", "x_fx", "y_fx")

    def __init__(self, word: int):
        self.y_fx = word & COORD_MASK
        self.x_fx = (word >> COORD_WIDTH) & COORD_MASK
        self.texture = (word >> (2 * COORD_WIDTH)) & ((1 << TEXTURE_WIDTH) - 1)

    @property
    def visible(self) -> bool:
        return self.texture in TEXTURE_SIZE

    @property
    def name(self) -> str:
        return TEXTURE_NAMES.get(self.texture, f"?{self.texture}")

    @property
    def size(self) -> tuple:
        return TEXTURE_SIZE.get(self.texture, (0, 0))

    @property
    def x_px(self) -> float:
        return fx_to_px(self.x_fx)

    @property
    def y_px(self) -> float:
        return fx_to_px(self.y_fx)

    def __repr__(self):
        return f"<{self.name} x={self.x_px:.1f} y={self.y_px:.1f}>"


class Rect:
    """One decoded rect_t word: {min_x, max_x, min_y, max_y}, all fixed point."""

    __slots__ = ("min_x", "max_x", "min_y", "max_y")

    def __init__(self, word: int):
        self.max_y = word & COORD_MASK
        self.min_y = (word >> COORD_WIDTH) & COORD_MASK
        self.max_x = (word >> (2 * COORD_WIDTH)) & COORD_MASK
        self.min_x = (word >> (3 * COORD_WIDTH)) & COORD_MASK

    def as_px(self) -> tuple:
        return (
            fx_to_px(self.min_x),
            fx_to_px(self.min_y),
            fx_to_px(self.max_x) - fx_to_px(self.min_x),
            fx_to_px(self.max_y) - fx_to_px(self.min_y),
        )

    def overlaps(self, other: "Rect") -> bool:
        return (
            self.min_x < other.max_x
            and other.min_x < self.max_x
            and self.min_y < other.max_y
            and other.min_y < self.max_y
        )

    def __repr__(self):
        x, y, w, h = self.as_px()
        return f"<rect x={x:.1f} y={y:.1f} w={w:.1f} h={h:.1f}>"


def unpack_array(word: int, count: int, width: int) -> list:
    """Split a packed array word into `count` little-endian slices."""
    mask = (1 << width) - 1
    return [(word >> (width * i)) & mask for i in range(count)]


def raw_snapshot(dut) -> dict:
    """Sample every debug signal into plain ints. Never raises on X.

    JSON-serialisable on purpose: this is what crosses the pipe to the GUI
    process. Decoding into Renderer/Rect objects happens on the other side.
    """

    def safe(handle, default=0):
        try:
            return int(handle.value)
        except ValueError:
            return default

    return {
        "game_state": safe(dut.o_game_state),
        "tick": safe(dut.dbg_tick),
        "paused": safe(dut.dbg_paused),
        "session_rst": safe(dut.dbg_session_rst),
        "collided": safe(dut.dbg_collided),
        "dino_render": safe(dut.o_dino_render),
        "dino_y": to_signed(safe(dut.dbg_dino_y), COORD_WIDTH),
        "dino_v": to_signed(safe(dut.dbg_dino_v), COORD_WIDTH),
        "dino_speed": safe(dut.dbg_dino_speed),
        "dino_state": safe(dut.dbg_dino_state),
        "dino_ducking": safe(dut.dbg_dino_ducking),
        "dino_reached_min": safe(dut.dbg_dino_reached_min),
        "dino_collider": safe(dut.dbg_dino_collider),
        "obs_valid": safe(dut.dbg_obs_valid),
        "obs_renderers": unpack_array(
            safe(dut.o_obsticles), OBSTICLE_COUNT, RENDER_WIDTH
        ),
        "obs_colliders": unpack_array(
            safe(dut.dbg_obs_colliders), OBSTICLE_COUNT, COLLIDER_WIDTH
        ),
    }


def decode_snapshot(raw: dict) -> dict:
    """Turn a raw_snapshot dict into the object form the renderer wants."""
    out = dict(raw)
    out["dino"] = Renderer(raw["dino_render"])
    out["dino_collider"] = Rect(raw["dino_collider"])
    out["obstacles"] = [Renderer(w) for w in raw["obs_renderers"]]
    out["obs_colliders"] = [Rect(w) for w in raw["obs_colliders"]]
    return out


def snapshot(dut) -> dict:
    """raw_snapshot + decode_snapshot, for in-process use."""
    return decode_snapshot(raw_snapshot(dut))


if __name__ == "__main__":
    print(f"constants from: {PKG_ORIGIN}\n")
    for key in sorted(_C):
        print(f"  {key:24} {_C[key]}")
    print("\n  texture sizes (px):")
    for code in sorted(TEXTURE_SIZE):
        w, h = TEXTURE_SIZE[code]
        print(f"    {TEXTURE_NAMES.get(code, code):<14} {w:>3} x {h:<3}")
