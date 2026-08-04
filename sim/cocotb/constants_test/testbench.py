"""Tests for dino_pkg: verify declared constants match the Python reference model."""

import os
from dataclasses import dataclass
from typing import Optional

import cocotb
from cocotb.triggers import Timer
from fxpmath import Fxp

# Import the reference model
# Note: Ensure model.py does not execute game_loop() on import.
from model import (
    SPEED_DROP_COEFFICIENT,
    INITIAL_SPEED,
    MAX_SPEED,
    ACCELERATION,
    GRAVITY,
    MIN_JUMP_HEIGHT,
    MAX_JUMP_HEIGHT,
    DROP_VELOCITY,
    INITIAL_JUMP_VELOCITY,
    DRAW_DINO_RESOLUTION,
    DRAW_DINO_RESOLUTION_DUCK,
    DINO_X,
)

SEED = int(os.environ.get("SEED", 0))


# =========================================================================== #
# Fixed-point helpers
# =========================================================================== #

@dataclass(frozen=True)
class FxpSpec:
    """Specification of a fixed-point field declared in the DUT."""
    n_word: int          # total bit-width
    n_frac: int          # fractional bit-width
    signed: bool

    def raw_min(self) -> int:
        return -(1 << (self.n_word - 1)) if self.signed else 0

    def raw_max(self) -> int:
        return (1 << (self.n_word - 1)) - 1 if self.signed else (1 << self.n_word) - 1

    def fits(self, raw_unsigned: int) -> bool:
        """Return *True* if *raw_unsigned* is representable in this field."""
        if self.signed:
            raw_signed = raw_unsigned - (1 << self.n_word) if raw_unsigned >= (1 << (self.n_word - 1)) else raw_unsigned
            return self.raw_min() <= raw_signed <= self.raw_max()
        return 0 <= raw_unsigned <= self.raw_max()

    def to_real(self, raw_unsigned: int) -> float:
        """Convert a raw fixed-point integer to its real-valued float using fxpmath."""
        return float(self.to_fxp(raw_unsigned))
    
    def to_fxp(self,  raw_unsigned: int) -> Fxp:
        """Convert a raw fixed-point integer to fxpmath.Fxp."""
        return Fxp(bin(raw_unsigned), signed=self.signed, n_word=self.n_word, n_frac=self.n_frac, raw=True)


# =========================================================================== #
# Constant specification table
# =========================================================================== #

@dataclass
class ConstantSpec:
    """Describes one gameplay constant and how to check it."""
    name: str                          # human-readable name (matches SV localparam)
    port: str                          # cocotb port name on dut
    model_val: float                   # reference value from model.py
    fxp: Optional[FxpSpec] = None      # None ⇒ plain integer (no fxp decode)


def build_spec_table(fpw: int, sw: int, cw: int) -> list[ConstantSpec]:
    """Build the constant spec table."""
    speed_fxp   = FxpSpec(n_word=sw, n_frac=fpw, signed=False)
    coord_u_fxp = FxpSpec(n_word=cw, n_frac=fpw, signed=False)
    coord_s_fxp = FxpSpec(n_word=cw, n_frac=fpw, signed=True)

    return [
        ConstantSpec("DINO_X_POS",              "dino_x_pos", float(DINO_X)),

        ConstantSpec("SPEED_DROP_COEFFICIENT",  "speed_drop_coefficient", float(SPEED_DROP_COEFFICIENT), fxp=speed_fxp),
        ConstantSpec("INITIAL_SPEED",           "initial_speed", float(INITIAL_SPEED), fxp=speed_fxp),
        ConstantSpec("ACCELERATION",            "acceleration", float(ACCELERATION), fxp=speed_fxp),
        ConstantSpec("MAX_SPEED",               "max_speed", float(MAX_SPEED), fxp=speed_fxp),

        ConstantSpec("INTIAL_JUMP_VELOCITY",    "initial_jump_velocity", float(INITIAL_JUMP_VELOCITY), fxp=coord_u_fxp),
        ConstantSpec("DROP_VELOCITY",           "drop_velocity", float(DROP_VELOCITY), fxp=coord_u_fxp),
        ConstantSpec("GRAVITY",                 "gravity", float(GRAVITY), fxp=coord_s_fxp),
        ConstantSpec("MIN_JUMP_HEIGHT",         "min_jump_height", float(MIN_JUMP_HEIGHT), fxp=coord_u_fxp),
        ConstantSpec("MAX_JUMP_HEIGHT",         "max_jump_height", float(MAX_JUMP_HEIGHT), fxp=coord_u_fxp),

        ConstantSpec("DIM_DINO_STANDING.W",     "dim_dino_standing_width", float(DRAW_DINO_RESOLUTION[0])),
        ConstantSpec("DIM_DINO_STANDING.H",     "dim_dino_standing_height", float(DRAW_DINO_RESOLUTION[1])),
        ConstantSpec("DIM_DINO_DUCK.W",         "dim_dino_duck_width", float(DRAW_DINO_RESOLUTION_DUCK[0])),
        ConstantSpec("DIM_DINO_DUCK.H",         "dim_dino_duck_height", float(DRAW_DINO_RESOLUTION_DUCK[1])),
    ]


# =========================================================================== #
# DUT port readers
# =========================================================================== #

def read_unsigned(dut, port: str) -> int:
    sig = getattr(dut, port)
    try:
        # Always parse as an unsigned base-2 integer to avoid cocotb
        # returning a negative Python int for 'signed' SV ports.
        return int(str(sig.value), 2)
    except ValueError as exc:
        raise ValueError(
            f"Port '{port}' is X/Z ({sig.value!s}); "
            f"the DUT may not have been elaborated correctly"
        ) from exc


# =========================================================================== #
# Tests
# =========================================================================== #

@cocotb.test()
async def test_meta_parameters(dut):
    """Meta-parameter identities: MANTISSA = 2^FPW, SPEED_WIDTH = 5+FPW, COORD_WIDTH = 8+FPW."""
    await Timer(1, unit="ns")

    fpw      = read_unsigned(dut, "fractional_part_width")
    mantissa = read_unsigned(dut, "mantissa")
    sw       = read_unsigned(dut, "speed_width")
    cw       = read_unsigned(dut, "coord_width")

    assert mantissa == (1 << fpw), (
        f"MANTISSA={mantissa} != 2^FRACTIONAL_PART_WIDTH "
        f"(2^{fpw} = {1 << fpw})"
    )
    assert sw == 5 + fpw, (
        f"SPEED_WIDTH={sw} != 5 + FRACTIONAL_PART_WIDTH ({5 + fpw})"
    )
    assert cw == 8 + fpw, (
        f"COORD_WIDTH={cw} != 8 + FRACTIONAL_PART_WIDTH ({8 + fpw})"
    )
    dut._log.info(
        f"Meta OK — FPW={fpw}, MANTISSA={mantissa}, "
        f"SPEED_WIDTH={sw}, COORD_WIDTH={cw}"
    )


@cocotb.test()
async def test_no_overflow(dut):
    """Every fixed-point constant fits within its declared bit-width."""
    await Timer(1, unit="ns")

    fpw = read_unsigned(dut, "fractional_part_width")
    sw  = read_unsigned(dut, "speed_width")
    cw  = read_unsigned(dut, "coord_width")

    specs = build_spec_table(fpw, sw, cw)
    failures: list[str] = []

    for spec in specs:
        if spec.fxp is None:
            continue

        raw = read_unsigned(dut, spec.port)
        tag = f"{'S' if spec.fxp.signed else 'U'}{spec.fxp.n_word}.{spec.fxp.n_frac}"
        
        if spec.fxp.fits(raw):
            dut._log.info(f"  {spec.name:<28} raw={raw:>6}  fits [{tag}]")
        else:
            rmin, rmax = spec.fxp.raw_min(), spec.fxp.raw_max()
            failures.append(
                f"{spec.name}: raw={raw} outside [{tag}] range [{rmin}, {rmax}]"
            )

    assert not failures, (
        f"{len(failures)} overflow(s) detected:\n  "
        + "\n  ".join(failures)
    )


@cocotb.test()
async def test_against_model(dut):
    """Each gameplay constant matches the reference model within one ULP epsilon."""
    await Timer(1, unit="ns")

    fpw      = read_unsigned(dut, "fractional_part_width")
    mantissa = read_unsigned(dut, "mantissa")
    sw       = read_unsigned(dut, "speed_width")
    cw       = read_unsigned(dut, "coord_width")

    eps  = 1.0 / mantissa
    specs = build_spec_table(fpw, sw, cw)

    rows: list[tuple[str, float, float, str, float, float, str]] = []
    failures: list[str] = []

    for spec in specs:
        raw = read_unsigned(dut, spec.port)

        if spec.fxp is None:
            real_val = float(raw)
            overflowed = False
            real_raw = '-'
        else:
            overflowed = not spec.fxp.fits(raw)
            real_val = spec.fxp.to_real(raw)
            real_raw = spec.fxp.to_fxp(raw).bin()

        m_val = spec.model_val
        abs_diff = abs(real_val - m_val)
        denom    = abs(m_val) if m_val != 0 else 1.0
        pct      = 100.0 * abs_diff / denom

        tol   = 0.0 if spec.fxp is None else eps
        ok    = (not overflowed) and abs_diff <= max(tol, 1e-9)
        status = "OK"

        if overflowed:
            status = "OVF"
            failures.append(
                f"{spec.name} mismatched: raw={raw} overflows its declared width"
            )
        elif not ok:
            status = "FAIL"
            failures.append(
                f"{spec.name} mismatched: real={real_val:.6f}, model={m_val:.6f}, "
                f"abs_diff={abs_diff:.6f}, error={pct:.4f}%"
            )

        rows.append((spec.name, real_val, m_val, real_raw, abs_diff, pct, status))

    # Pretty-print table explicitly requested by the task
    header = f"{'Constant':<28} {'Real Value':>14} {'Real Value Raw': >18} {'Model Value':>14} {'Abs Diff':>14} {'Error %':>10} {'Status':>6}"
    dut._log.info("-" * len(header))
    dut._log.info(header)
    dut._log.info("-" * len(header))
    for name, rv, mv, rr, d, p, s in rows:
        dut._log.info(f"{name:<28} {rv:>14.6f} {rr: >18} {mv:>14.6f} {d:>14.6f} {p:>9.4f}% {s:>6}")
    dut._log.info("-" * len(header))

    assert not failures, (
        f"{len(failures)} constant(s) failed:\n  "
        + "\n  ".join(failures)
    )