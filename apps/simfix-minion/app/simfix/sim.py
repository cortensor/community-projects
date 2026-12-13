"""Icarus Verilog runner and a compact summary of what the testbench printed."""
from __future__ import annotations

import os
import shutil
import subprocess
import time
from dataclasses import dataclass, field, asdict
from pathlib import Path


def find_tool(name: str) -> str | None:
    extra = os.environ.get("SIMFIX_IVERILOG_DIR")
    if extra:
        for cand in (Path(extra) / name, Path(extra) / f"{name}.exe"):
            if cand.is_file():
                return str(cand)
    return shutil.which(name)


@dataclass
class SimResult:
    status: str  # pass | fail | compile_error | timeout | no_result | tool_missing
    result_line: str = ""
    mismatches: list[str] = field(default_factory=list)
    mismatch_lines_total: int = 0
    compile_log: str = ""
    seconds: float = 0.0

    def to_dict(self) -> dict:
        return asdict(self)

    def summary(self) -> str:
        if self.status == "tool_missing":
            return "iverilog/vvp not found on PATH (set SIMFIX_IVERILOG_DIR)."
        if self.status == "compile_error":
            return "COMPILE ERROR:\n" + self.compile_log[:1500]
        if self.status == "timeout":
            return "Simulation timed out."
        head = self.result_line or "(testbench printed no RESULT line)"
        if not self.mismatches:
            return head
        more = self.mismatch_lines_total - len(self.mismatches)
        tail = f"\n... {more} more MISMATCH lines" if more > 0 else ""
        return head + "\nFirst mismatches:\n" + "\n".join(self.mismatches) + tail


def run_sim(workdir: Path, sources: list[str] | None = None, timeout: float = 20.0,
            max_mismatches: int = 5) -> SimResult:
    """Compile sources (default dut.v + tb.v) with iverilog -g2012 and run vvp."""
    iverilog, vvp = find_tool("iverilog"), find_tool("vvp")
    if not iverilog or not vvp:
        return SimResult("tool_missing")
    workdir = Path(workdir).resolve()
    sources = sources or ["dut.v", "tb.v"]
    t0 = time.perf_counter()
    out_bin = workdir / "sim.out"
    try:
        comp = subprocess.run([iverilog, "-g2012", "-o", str(out_bin), *sources],
                              cwd=workdir, capture_output=True, text=True, timeout=timeout)
    except subprocess.TimeoutExpired:
        return SimResult("timeout", seconds=time.perf_counter() - t0)
    clog = (comp.stdout + comp.stderr).strip()
    if comp.returncode != 0:
        return SimResult("compile_error", compile_log=clog, seconds=time.perf_counter() - t0)
    try:
        run = subprocess.run([vvp, "-n", str(out_bin)], cwd=workdir,
                             capture_output=True, text=True, timeout=timeout)
    except subprocess.TimeoutExpired:
        return SimResult("timeout", compile_log=clog, seconds=time.perf_counter() - t0)
    finally:
        try:
            out_bin.unlink()
        except OSError:
            pass
    out = run.stdout + (("\n" + run.stderr) if run.stderr.strip() else "")
    lines = out.splitlines()
    results = [l for l in lines if l.startswith("RESULT:")]
    mism = [l for l in lines if "MISMATCH" in l]
    if not results:
        status = "no_result"
    else:
        status = "pass" if results[-1].startswith("RESULT: PASS") else "fail"
    return SimResult(status, results[-1] if results else "", mism[:max_mismatches], len(mism),
                     clog, time.perf_counter() - t0)
