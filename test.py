#!/usr/bin/env python3
"""
Cocotb test runner.

Discovers every test under ``sim/cocotb/<test_name>/``, lets you list them,
pick one (or several), or run them all, and stores the output of each run in
``sim/results/<test_name>/``.

Usage
-----
    python test.py                      # interactive menu
    python test.py --list               # show all available tests
    python test.py --list -v            # ... including the testcases inside
    python test.py dino_controller      # run one test
    python test.py dino_controller lcg_rand
    python test.py --all                # run everything
    python test.py --all --sim verilator
    python test.py dino_controller -k test_jump   # single testcase
    python test.py --all --waves        # dump waveforms
    python test.py --clean              # wipe build/results dirs

The simulator is resolved in this order:
    --sim argument  >  SIM env var  >  SIM entry in .env  >  DEFAULT_SIM
"""

from __future__ import annotations

import argparse
import json
import os
import re
import shutil
import subprocess
import sys
import time
import xml.etree.ElementTree as ET
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

# --------------------------------------------------------------------------- #
# Project layout
# --------------------------------------------------------------------------- #

ROOT = Path(__file__).resolve().parent
RTL_DIR = ROOT / "rtl"
PKG_DIR = RTL_DIR / "pkgs"
TESTS_DIR = ROOT / "sim" / "cocotb"
BUILD_ROOT = ROOT / "sim" / "build"
RESULTS_ROOT = ROOT / "sim" / "results"
ENV_FILE = ROOT / ".env"

DEFAULT_SIM = "icarus"
DEFAULT_TOPLEVEL = "dut"
DEFAULT_TIMESCALE = ("1ns", "1ps")

# Packages must be compiled before anything else, in dependency order.
PKG_ORDER = [
    "dino_pkg.sv",  # single consolidated package
]

# Per-simulator extra flags. Merged with whatever the test's test.json adds.
SIM_DEFAULTS: dict[str, dict[str, list[str]]] = {
    "icarus": {"build_args": ["-g2012"], "test_args": []},
    "verilator": {
        "build_args": ["--timing", "-Wno-WIDTHEXPAND", "-Wno-WIDTHTRUNC", "-Wno-UNOPTFLAT"],
        "test_args": [],
    },
    "questa": {"build_args": [], "test_args": ["-t", "ps"]},
    "modelsim": {"build_args": [], "test_args": ["-t", "ps"]},
    "xcelium": {"build_args": [], "test_args": []},
    "vcs": {"build_args": ["-sverilog"], "test_args": []},
    "ghdl": {"build_args": [], "test_args": []},
}

# --------------------------------------------------------------------------- #
# Small helpers
# --------------------------------------------------------------------------- #

_COLOR = sys.stdout.isatty() and os.name != "nt"


def c(text: str, code: str) -> str:
    return f"\033[{code}m{text}\033[0m" if _COLOR else text


def green(t: str) -> str:
    return c(t, "32")


def red(t: str) -> str:
    return c(t, "31")


def yellow(t: str) -> str:
    return c(t, "33")


def bold(t: str) -> str:
    return c(t, "1")


def load_dotenv(path: Path) -> dict[str, str]:
    """Minimal .env parser (no dependency on python-dotenv)."""
    values: dict[str, str] = {}
    if not path.is_file():
        return values
    for line in path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, _, val = line.partition("=")
        val = val.strip().strip('"').strip("'")
        values[key.strip()] = val
    return values


DOTENV = load_dotenv(ENV_FILE)


def env(key: str, default: str | None = None) -> str | None:
    return os.environ.get(key) or DOTENV.get(key) or default


# --------------------------------------------------------------------------- #
# Test discovery
# --------------------------------------------------------------------------- #


@dataclass
class TestCase:
    name: str
    path: Path
    config: dict[str, Any] = field(default_factory=dict)

    # ---- config accessors ------------------------------------------------ #
    @property
    def description(self) -> str:
        return self.config.get("description", "")

    @property
    def toplevel(self) -> str:
        return self.config.get("toplevel", DEFAULT_TOPLEVEL)

    @property
    def test_module(self) -> str:
        return self.config.get("test_module", "testbench")

    @property
    def parameters(self) -> dict[str, Any]:
        return self.config.get("parameters", {})

    @property
    def defines(self) -> dict[str, Any]:
        return self.config.get("defines", {})

    @property
    def timescale(self) -> tuple[str, str]:
        ts = self.config.get("timescale")
        return (ts[0], ts[1]) if ts else DEFAULT_TIMESCALE

    def sources(self) -> list[Path]:
        """Explicit list from test.json, otherwise every RTL file + dut.sv."""
        explicit = self.config.get("sources")
        if explicit:
            files = [(ROOT / s).resolve() for s in explicit]
        else:
            files = collect_all_rtl()
        dut = self.path / "dut.sv"
        if dut.is_file() and dut not in files:
            files.append(dut)
        missing = [f for f in files if not f.is_file()]
        if missing:
            raise FileNotFoundError(
                "missing source file(s): " + ", ".join(str(m) for m in missing)
            )
        return files

    def testcases(self) -> list[str]:
        """Names of the @cocotb.test() coroutines inside the testbench."""
        tb = self.path / f"{self.test_module}.py"
        if not tb.is_file():
            return []
        text = tb.read_text(encoding="utf-8")
        return re.findall(
            r"@cocotb\.test\([^)]*\)\s*(?:#[^\n]*\n\s*)*async\s+def\s+(\w+)", text
        )

    # ---- output locations ------------------------------------------------ #
    @property
    def build_dir(self) -> Path:
        return BUILD_ROOT / self.name

    @property
    def results_dir(self) -> Path:
        return RESULTS_ROOT / self.name

    @property
    def results_xml(self) -> Path:
        return self.results_dir / "results.xml"

    @property
    def log_file(self) -> Path:
        return self.results_dir / "run.log"


def collect_all_rtl() -> list[Path]:
    """Packages first (in PKG_ORDER), then the rest of rtl/, sorted."""
    ordered: list[Path] = []
    for pkg in PKG_ORDER:
        f = PKG_DIR / pkg
        if f.is_file():
            ordered.append(f)
    for f in sorted(PKG_DIR.rglob("*.sv")) if PKG_DIR.is_dir() else []:
        if f not in ordered:
            ordered.append(f)
    for f in sorted(RTL_DIR.rglob("*.sv")):
        if PKG_DIR in f.parents or f in ordered:
            continue
        ordered.append(f)
    return ordered


def discover_tests() -> dict[str, TestCase]:
    tests: dict[str, TestCase] = {}
    if not TESTS_DIR.is_dir():
        return tests
    for d in sorted(p for p in TESTS_DIR.iterdir() if p.is_dir()):
        if d.name.startswith((".", "_")):
            continue
        cfg_file = d / "test.json"
        config: dict[str, Any] = {}
        if cfg_file.is_file():
            try:
                config = json.loads(cfg_file.read_text(encoding="utf-8"))
            except json.JSONDecodeError as exc:
                print(yellow(f"[warn] {cfg_file}: invalid JSON ({exc})"))
        module = config.get("test_module", "testbench")
        if not (d / f"{module}.py").is_file():
            continue
        tests[d.name] = TestCase(name=d.name, path=d, config=config)
    return tests


# --------------------------------------------------------------------------- #
# Running one test (executed inside a child process)
# --------------------------------------------------------------------------- #


def _get_runner(sim: str):
    try:
        from cocotb_tools.runner import get_runner  # cocotb >= 2.0
    except ImportError:  # pragma: no cover
        from cocotb.runner import get_runner  # type: ignore  # cocotb 1.x
    return get_runner(sim)


def run_single(test: TestCase, sim: str, waves: bool, testcases: list[str] | None) -> int:
    """Build + simulate. Runs in a child process so its stdout can be teed."""
    runner = _get_runner(sim)
    defaults = SIM_DEFAULTS.get(sim, {"build_args": [], "test_args": []})
    build_args = defaults["build_args"] + test.config.get("build_args", [])
    test_args = defaults["test_args"] + test.config.get("test_args", [])

    test.build_dir.mkdir(parents=True, exist_ok=True)
    test.results_dir.mkdir(parents=True, exist_ok=True)

    sources = test.sources()
    print(bold(f"--- sources ({len(sources)}) ---"), flush=True)
    for s in sources:
        print(f"    {s.relative_to(ROOT)}", flush=True)

    build_kwargs: dict[str, Any] = dict(
        hdl_toplevel=test.toplevel,
        build_dir=test.build_dir,
        always=True,
        clean=False,
        waves=waves,
        build_args=build_args,
        defines=test.defines,
        parameters=test.parameters,
        timescale=test.timescale,
    )
    try:
        try:
            runner.build(sources=sources, **build_kwargs)
        except TypeError:  # older cocotb keyword
            runner.build(verilog_sources=sources, **build_kwargs)
    except subprocess.CalledProcessError as exc:
        print(red(f"[build failed] {exc.cmd[0]} exited with {exc.returncode}"))
        print(red("compilation errors above; narrow 'sources' in test.json "
                  "if unrelated RTL is breaking the build"))
        return exc.returncode or 1

    # cocotb's runner overwrites PYTHONPATH with os.pathsep.join(sys.path)
    # *after* applying extra_env, so the testbench directory has to be on this
    # process's sys.path or the simulator cannot import the test module.
    for p in (str(ROOT), str(test.path)):
        if p in sys.path:
            sys.path.remove(p)
        sys.path.insert(0, p)

    pythonpath = os.pathsep.join(
        [str(test.path), str(ROOT), os.environ.get("PYTHONPATH", "")]
    ).strip(os.pathsep)

    extra_env = {
        **test.config.get("env", {}),
        "PYTHONPATH": pythonpath,
        "COCOTB_ANSI_OUTPUT": "1",
    }

    try:
        runner.test(
            hdl_toplevel=test.toplevel,
            test_module=test.test_module,
            # must be the build dir: simulators resolve their work library
            # (e.g. Questa's "top.dut") relative to the working directory.
            # The testbench is found via PYTHONPATH (set above), not test_dir.
            test_dir=test.build_dir,
            build_dir=test.build_dir,
            results_xml=str(test.results_xml),
            testcase=testcases or None,
            test_args=test_args,
            plusargs=test.config.get("plusargs", []),
            extra_env=extra_env,
            waves=waves,
        )
    except SystemExit as exc:  # cocotb raises on failing testcases
        return int(exc.code or 1)
    except Exception as exc:  # noqa: BLE001
        print(red(f"[error] {type(exc).__name__}: {exc}"))
        return 1

    # Move waveform dumps next to the results, if any were produced.
    for pattern in ("*.vcd", "*.fst", "*.ghw", "*.wlf"):
        for wave in test.build_dir.glob(pattern):
            shutil.copy2(wave, test.results_dir / wave.name)

    return 0


# --------------------------------------------------------------------------- #
# Result parsing / reporting
# --------------------------------------------------------------------------- #


@dataclass
class Result:
    name: str
    passed: int = 0
    failed: int = 0
    skipped: int = 0
    duration: float = 0.0
    returncode: int = 0
    cases: list[tuple[str, str]] = field(default_factory=list)  # (case, status)

    @property
    def ok(self) -> bool:
        return self.returncode == 0 and self.failed == 0 and self.passed > 0

    @property
    def total(self) -> int:
        return self.passed + self.failed + self.skipped


def parse_results_xml(path: Path, result: Result) -> Result:
    if not path.is_file():
        return result
    try:
        tree = ET.parse(path)
    except ET.ParseError:
        return result
    for tc in tree.getroot().iter("testcase"):
        name = tc.get("name", "?")
        if tc.find("failure") is not None or tc.find("error") is not None:
            result.failed += 1
            status = "FAIL"
        elif tc.find("skipped") is not None:
            result.skipped += 1
            status = "SKIP"
        else:
            result.passed += 1
            status = "PASS"
        result.cases.append((name, status))
    return result


def write_summary(results: list[Result], sim: str) -> None:
    RESULTS_ROOT.mkdir(parents=True, exist_ok=True)
    payload = {
        "simulator": sim,
        "timestamp": time.strftime("%Y-%m-%d %H:%M:%S"),
        "tests": [
            {
                "name": r.name,
                "status": "PASS" if r.ok else "FAIL",
                "passed": r.passed,
                "failed": r.failed,
                "skipped": r.skipped,
                "duration_s": round(r.duration, 2),
                "cases": [{"name": n, "status": s} for n, s in r.cases],
            }
            for r in results
        ],
    }
    (RESULTS_ROOT / "summary.json").write_text(
        json.dumps(payload, indent=2), encoding="utf-8"
    )

    lines = [
        f"# Test summary ({payload['timestamp']}, simulator: `{sim}`)",
        "",
        "| Test | Status | Pass | Fail | Skip | Time |",
        "|------|--------|-----:|-----:|-----:|-----:|",
    ]
    for r in results:
        lines.append(
            f"| {r.name} | {'PASS' if r.ok else 'FAIL'} | {r.passed} | "
            f"{r.failed} | {r.skipped} | {r.duration:.2f}s |"
        )
    (RESULTS_ROOT / "summary.md").write_text("\n".join(lines) + "\n", encoding="utf-8")


def print_table(results: list[Result]) -> None:
    width = max([len(r.name) for r in results] + [6])
    print()
    print(bold("=" * (width + 40)))
    print(bold(f"{'TEST'.ljust(width)}  STATUS   PASS  FAIL  SKIP   TIME"))
    print(bold("=" * (width + 40)))
    for r in results:
        status = green("PASS  ") if r.ok else red("FAIL  ")
        print(
            f"{r.name.ljust(width)}  {status}  {r.passed:>4}  "
            f"{r.failed:>4}  {r.skipped:>4}  {r.duration:>6.2f}s"
        )
    print(bold("=" * (width + 40)))
    n_ok = sum(1 for r in results if r.ok)
    tail = f"{n_ok}/{len(results)} test benches passed"
    print(green(tail) if n_ok == len(results) else red(tail))
    print(f"details: {RESULTS_ROOT.relative_to(ROOT)}/summary.md")


# --------------------------------------------------------------------------- #
# Orchestration
# --------------------------------------------------------------------------- #


def run_test(test: TestCase, sim: str, waves: bool, testcases: list[str] | None) -> Result:
    """Spawn this script in --_worker mode and tee its output into a log file."""
    test.results_dir.mkdir(parents=True, exist_ok=True)
    cmd = [sys.executable, str(Path(__file__).resolve()), "--_worker", test.name, "--sim", sim]
    if waves:
        cmd.append("--waves")
    for tc in testcases or []:
        cmd += ["-k", tc]

    header = f"===== {test.name} | sim={sim} | {time.strftime('%Y-%m-%d %H:%M:%S')} ====="
    print(bold(f"\n{header}"))

    started = time.perf_counter()
    with test.log_file.open("w", encoding="utf-8", errors="replace") as log:
        log.write(header + "\n")
        proc = subprocess.Popen(
            cmd,
            cwd=ROOT,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            text=True,
            bufsize=1,
            errors="replace",
        )
        assert proc.stdout is not None
        for line in proc.stdout:
            sys.stdout.write(line)
            log.write(line)
        proc.wait()
    duration = time.perf_counter() - started

    result = Result(name=test.name, returncode=proc.returncode, duration=duration)
    parse_results_xml(test.results_xml, result)
    print(
        (green("PASSED") if result.ok else red("FAILED"))
        + f" {test.name} ({result.passed}/{result.total}) in {duration:.2f}s"
        + f"  -> {test.log_file.relative_to(ROOT)}"
    )
    return result


def list_tests(tests: dict[str, TestCase], verbose: bool) -> None:
    if not tests:
        print(yellow(f"No tests found under {TESTS_DIR.relative_to(ROOT)}/"))
        return
    print(bold(f"\nAvailable tests ({len(tests)}) in {TESTS_DIR.relative_to(ROOT)}/\n"))
    width = max(len(n) for n in tests)
    for i, (name, t) in enumerate(tests.items(), start=1):
        cases = t.testcases()
        desc = t.description or f"{len(cases)} testcase(s)"
        print(f"  {i:>2}. {name.ljust(width)}  {desc}")
        if verbose:
            for case in cases:
                print(f"      - {case}")
    print()


def interactive_pick(tests: dict[str, TestCase]) -> list[str]:
    names = list(tests)
    list_tests(tests, verbose=False)
    print("Enter numbers/names (comma separated), 'a' for all, 'q' to quit.")
    try:
        choice = input("> ").strip()
    except (EOFError, KeyboardInterrupt):
        return []
    if choice.lower() in {"q", "quit", "exit", ""}:
        return []
    if choice.lower() in {"a", "all", "*"}:
        return names
    picked: list[str] = []
    for tok in (t.strip() for t in choice.replace(" ", ",").split(",")):
        if not tok:
            continue
        if tok.isdigit() and 1 <= int(tok) <= len(names):
            picked.append(names[int(tok) - 1])
        elif tok in tests:
            picked.append(tok)
        else:
            print(yellow(f"[warn] unknown test: {tok}"))
    return picked


def clean() -> None:
    for d in (BUILD_ROOT, RESULTS_ROOT):
        if d.exists():
            shutil.rmtree(d)
            print(f"removed {d.relative_to(ROOT)}/")


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(
        description="Cocotb test runner",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog=__doc__,
    )
    p.add_argument("tests", nargs="*", help="test name(s) to run")
    p.add_argument("-l", "--list", action="store_true", help="list available tests")
    p.add_argument("-a", "--all", action="store_true", help="run every test")
    p.add_argument("-s", "--sim", help="simulator (icarus, verilator, questa, vcs, ...)")
    p.add_argument("-k", "--testcase", action="append", default=[],
                   help="run only this testcase (repeatable)")
    p.add_argument("-w", "--waves", action="store_true", help="dump waveforms")
    p.add_argument("-v", "--verbose", action="store_true", help="more detail in --list")
    p.add_argument("--clean", action="store_true", help="delete sim/build and sim/results")
    p.add_argument("--_worker", metavar="NAME", help=argparse.SUPPRESS)
    return p


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)

    sim = (args.sim or env("SIM") or DEFAULT_SIM).lower()
    waves = args.waves or env("WAVES", "").lower() in {"1", "true", "yes"}
    tests = discover_tests()

    # child process mode: actually run one test
    if args._worker:
        if args._worker not in tests:
            print(red(f"unknown test '{args._worker}'"))
            return 2
        return run_single(tests[args._worker], sim, waves, args.testcase)

    if args.clean:
        clean()
        if not (args.tests or args.all or args.list):
            return 0

    if args.list:
        list_tests(tests, args.verbose)
        return 0

    if not tests:
        print(red(f"No tests found under {TESTS_DIR.relative_to(ROOT)}/"))
        return 2

    if args.all:
        selected = list(tests)
    elif args.tests:
        selected = []
        for name in args.tests:
            if name in tests:
                selected.append(name)
            else:
                print(red(f"unknown test '{name}'"))
                list_tests(tests, verbose=False)
                return 2
    else:
        selected = interactive_pick(tests)

    if not selected:
        print("Nothing to run.")
        return 0

    if args.testcase and len(selected) > 1:
        print(yellow("[warn] -k applies to every selected test bench"))

    print(bold(f"\nSimulator: {sim}   Tests: {', '.join(selected)}"))

    results = [run_test(tests[n], sim, waves, args.testcase) for n in selected]
    write_summary(results, sim)
    print_table(results)
    return 0 if all(r.ok for r in results) else 1


if __name__ == "__main__":
    sys.path.append(str(Path('./model').absolute().resolve()))
    sys.exit(main())