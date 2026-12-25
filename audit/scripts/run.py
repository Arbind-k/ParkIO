"""Reproduce measurements from a delivered ParkIO tree without changing its evidence."""

import argparse
import csv
import hashlib
import json
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

here = Path(__file__).resolve().parent
audit = here.parent
repo = audit.parent


def read(path):
    with path.open(encoding="utf-8", newline="") as f:
        return list(csv.DictReader(f))


def restore(where):
    # Only replace changed files in the disposable baseline, never in the working tree.
    for row in read(audit / "evidence/before/inventory.csv"):
        rel = Path(row["path"])
        if rel.name == ".DS_Store":
            continue
        if rel.is_absolute() or ".." in rel.parts:
            raise ValueError(rel)
        src = audit / "baseline" / (str(rel) + ".orig")
        if not src.is_file():
            src = repo / rel
        if hashlib.sha256(src.read_bytes()).hexdigest() != row["sha256"]:
            raise ValueError(f"Cannot reproduce input {rel} from modified sources")
        dest = where / rel
        dest.parent.mkdir(exist_ok=True, parents=True)
        shutil.copyfile(src, dest)


def run(work, out, baseline, args):
    env = dict(
        os.environ, PYTHONDONTWRITEBYTECODE="1", COVERAGE_FILE=str(out / ".covdb")
    )

    def launch(*parts, log=None, allow_failure=False):
        full = [sys.executable, *map(str, parts)]
        print("Running", *full, flush=True)

        def call(stream):
            p = subprocess.run(
                full, env=env, cwd=work, stdout=stream, stderr=subprocess.STDOUT
            )
            if p.returncode and not allow_failure:
                raise RuntimeError(f"Command failed. See {log or parts[0]}")

        if log:
            with (out / log).open("w") as f:
                call(f)
        else:
            call(None)

    launch(here / "smoke.py", out)
    if args.benchmark:
        launch(here / "benchmark.py", out)
    launch("-m", "unittest", "discover", "-s", "backend/tests", "-v", log="tests.log")
    if baseline:
        launch(
            "-m",
            "unittest",
            "discover",
            "-s",
            repo / "backend/tests",
            "-p",
            "test_audit.py",
            "-v",
            log="regressions.log",
            allow_failure=True,
        )
    launch(
        "-m",
        "coverage",
        "run",
        "--branch",
        "--source=backend",
        "-m",
        "unittest",
        "discover",
        "-s",
        "backend/tests",
        log="coverage.log",
    )
    launch("-m", "coverage", "json", "-o", out / "coverage.json")
    for script in ["inventory", "prices", "target_turns", "rank", "spatial"]:
        launch(here / (script + ".py"), out)
    if args.browser:
        launch(here / "browser.py", out, allow_failure=baseline)
        browser = json.loads((out / "browser.json").read_text())
        if browser["errors"] or len(browser["checks"]) < 17:
            raise RuntimeError("Browser exercise incomplete")
    geo = json.loads((out / "spatial.json").read_text())
    data = json.loads((out / "data.json").read_text())
    fail = {
        n: sum(r["status"] != "PASS" for r in read(out / (n + ".csv")))
        for n in ("PRICING_VALIDATION", "ranking", "turn_routes")
    }
    print(
        "Exceptions",
        fail,
        "snap errors",
        geo["snap_failures"],
        "unmatched turns",
        geo["turn_discrepancies"],
    )
    if not baseline:
        if (
            any(fail.values())
            or geo["snap_failures"]
            or geo["turn_discrepancies"]
            or geo["results"].get("pass") != geo["pairs"]
            or geo["shorter_than_chord_by_2cm"]
            or geo["five_or_more"] < 50
            or geo["unique_od"] < 1000
        ):
            raise RuntimeError("Review validation exceptions")
        if (
            data["point_in_polygon_mismatches"]
            or data["sqlite_csv_differences"]
            or data["zone_mismatch"]
        ):
            raise RuntimeError("Data or time validation failed")
    if args.benchmark:
        print(
            "HTTP failures by concurrency",
            [
                (s["users"], s["errors"])
                for s in json.loads((out / "performance.json").read_text())["bench"]
            ],
        )
    print("Results saved to", out)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "output",
        type=Path,
        help="New empty output path, preferably outside the project",
    )
    parser.add_argument(
        "--before",
        action="store_true",
        help="Recreate baseline in a temporary directory. Known failures are recorded.",
    )
    parser.add_argument("--benchmark", action="store_true")
    parser.add_argument("--browser", action="store_true")
    args = parser.parse_args()
    out = args.output.resolve()
    if (
        out.is_relative_to(audit)
        or out.is_relative_to(repo / "ParkIO_Cleaned_Data")
        or out.is_relative_to(repo / "backend")
        or out.is_relative_to(repo / "data")
    ):
        parser.error("Choose a new output folder outside application and audit inputs")
    out.mkdir(parents=True, exist_ok=False)
    if args.before:
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder)
            restore(path)
            run(path, out, True, args)
    else:
        run(repo, out, False, args)
