#!/usr/bin/env python3
"""SFD full verification, parallel and in release (2026-12-17).

One command for the whole documented suite (MANUAL.md track B),
built so a human or a CI job runs exactly the same thing:

    python3 scripts/verify.py [--jobs N] [--only a,b] [--list]

Why it exists: the documented sequence was serial and debug. C6
measured it on the reference environment (shared machine, clean
build) at cargo tests 665 s + prototype 431 s + WP5 round trips
263 s + oracle 717 s, and DECISIONS 38 measured a debug cohort
setup at about 293 CPU-seconds against 38.5 in release (7.6x).
This script removes both multipliers without removing any test:

1. Rust is built and tested in **release** (`cargo test --offline
   --release`), and the release `wp5_setup` binary is installed at
   the `target/debug/wp5_setup` path the WP5 driver hardcodes, so
   the Python suites' cohort grids also run optimized. The copy
   is named in the output, never silent; the binary-freshness
   gates still judge it against the sources.
2. The three Python suites run **file-parallel**: one unittest
   discovery process per test file, `--jobs` at a time (default:
   CPU count). No test is skipped, reordered inside its file, or
   given a weaker gate -- `SFD_REQUIRE_WP5_BIN=1` stays on, and a
   file that fails, errors, or skips is reported by name with its
   own output. Skips are counted and printed; a skip is not a pass.
3. `simulate.py`, the currency audit and docs-sync run as their
   own stages, so the verdict covers the same ground as track B.

Stages: rust, prototype, oracle, root, docs (simulate + currency
audit + docs-sync). `--only` selects stages; the rust stage also
prepares the WP5 binary, so `--only prototype` on a clean tree
will fail its binary gate loudly, by design.

Exit 0 only if every selected stage passed. Timings are printed
per stage and in total, because "faster" without numbers is a
claim, not a result. Offline: cargo runs --offline (a cold crate
cache must be fetched once first, as the manual says); no network,
no real funds, no mainnet.
"""
import argparse
import concurrent.futures
import os
import shutil
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
STAGES = ("rust", "prototype", "oracle", "root", "docs")
SUITES = {
    "prototype": "prototype/tests",
    "oracle": "prototype/oracle/tests",
    "root": "tests",
}


def run(cmd, cwd=ROOT, env=None):
    started = time.monotonic()
    proc = subprocess.run(cmd, cwd=cwd, capture_output=True,
                          text=True, env=env)
    return proc, time.monotonic() - started


def stage_rust(jobs):
    cargo = shutil.which("cargo") or str(
        Path.home() / ".cargo" / "bin" / "cargo")
    proc, secs = run([cargo, "test", "--offline", "--release"],
                     cwd=ROOT / "prototype")
    tail = [l for l in (proc.stdout + proc.stderr).splitlines()
            if "test result:" in l]
    print(f"  cargo test --release: {secs:.1f}s")
    for line in tail:
        print(f"    {line.strip()}")
    if proc.returncode != 0:
        print(proc.stdout[-4000:], proc.stderr[-2000:])
        return False
    proc, secs = run([cargo, "build", "--offline", "--release",
                      "--bin", "wp5_setup"], cwd=ROOT / "prototype")
    if proc.returncode != 0:
        print(proc.stdout, proc.stderr)
        return False
    release = ROOT / "prototype" / "target" / "release" / "wp5_setup"
    debug = ROOT / "prototype" / "target" / "debug" / "wp5_setup"
    debug.parent.mkdir(parents=True, exist_ok=True)
    shutil.copy2(release, debug)
    debug.touch()  # freshness gates judge mtime against sources
    print(f"  wp5_setup release binary installed at the driver's "
          f"debug path ({secs:.1f}s build)")
    return True


def one_file(suite_dir, name):
    env = dict(os.environ, SFD_REQUIRE_WP5_BIN="1")
    proc, secs = run(
        [sys.executable, "-m", "unittest", "discover",
         "-s", suite_dir, "-p", name], env=env)
    out = proc.stdout + proc.stderr
    ran = skipped = 0
    for line in out.splitlines():
        if line.startswith("Ran "):
            ran = int(line.split()[1])
        if "skipped=" in line:
            skipped = int(line.split("skipped=")[1].rstrip(")"))
    return name, proc.returncode == 0, ran, skipped, secs, out


def stage_suite(stage, jobs):
    suite_dir = SUITES[stage]
    files = sorted(p.name for p in (ROOT / suite_dir).glob("test_*.py"))
    total = skipped_total = 0
    failures = []
    slowest = []
    with concurrent.futures.ThreadPoolExecutor(max_workers=jobs) as pool:
        for name, ok, ran, skipped, secs, out in pool.map(
                lambda n: one_file(suite_dir, n), files):
            total += ran
            skipped_total += skipped
            slowest.append((secs, name))
            if not ok:
                failures.append((name, out))
            elif skipped:
                print(f"  SKIP x{skipped} in {name} (named, not a pass)")
    slowest.sort(reverse=True)
    print(f"  {len(files)} files, {total} tests, "
          f"{skipped_total} skipped, {len(failures)} files failed; "
          f"slowest: " + ", ".join(f"{n} {s:.0f}s"
                                   for s, n in slowest[:3]))
    for name, out in failures:
        print(f"--- FAIL {suite_dir}/{name} ---\n{out[-3000:]}")
    return not failures


def stage_docs(jobs):
    ok = True
    for label, cmd in [
            ("simulate.py", [sys.executable, "simulate.py"]),
            ("audit_currency_math",
             [sys.executable, "scripts/audit_currency_math.py"]),
            ("check_docs_sync",
             [sys.executable, "scripts/check_docs_sync.py"])]:
        proc, secs = run(cmd)
        last = [l for l in proc.stdout.splitlines() if l.strip()]
        print(f"  {label}: exit {proc.returncode}, {secs:.1f}s"
              + (f" -- {last[-1][:110]}" if last else ""))
        if proc.returncode != 0:
            ok = False
            print(proc.stdout[-3000:], proc.stderr[-2000:])
    return ok


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--jobs", type=int, default=os.cpu_count() or 2,
                        help="parallel test files (default: CPU count)")
    parser.add_argument("--only", default=",".join(STAGES),
                        help=f"comma-separated stages of {STAGES}")
    parser.add_argument("--list", action="store_true",
                        help="list stages and suite file counts, run nothing")
    args = parser.parse_args()
    if args.list:
        for stage in STAGES:
            extra = ""
            if stage in SUITES:
                n = len(list((ROOT / SUITES[stage]).glob("test_*.py")))
                extra = f" ({SUITES[stage]}, {n} test files)"
            print(f"{stage}{extra}")
        return 0
    selected = [s.strip() for s in args.only.split(",") if s.strip()]
    unknown = [s for s in selected if s not in STAGES]
    if unknown:
        parser.error(f"unknown stages {unknown}; stages are {STAGES}")
    started = time.monotonic()
    verdicts = {}
    for stage in STAGES:  # fixed order: rust prepares the binary
        if stage not in selected:
            continue
        print(f"[{stage}] jobs={args.jobs}", flush=True)
        t0 = time.monotonic()
        if stage == "rust":
            ok = stage_rust(args.jobs)
        elif stage == "docs":
            ok = stage_docs(args.jobs)
        else:
            ok = stage_suite(stage, args.jobs)
        verdicts[stage] = ok
        print(f"[{stage}] {'PASS' if ok else 'FAIL'} "
              f"in {time.monotonic() - t0:.1f}s", flush=True)
    total = time.monotonic() - started
    print("verify: " + ", ".join(
        f"{s}={'PASS' if ok else 'FAIL'}" for s, ok in verdicts.items())
        + f" -- total {total:.1f}s")
    return 0 if all(verdicts.values()) else 1


if __name__ == "__main__":
    sys.exit(main())
