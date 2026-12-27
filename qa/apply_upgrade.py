"""Validate an extracted upgrade against a clean Git clone and copy only its delta."""
from __future__ import annotations

import argparse
from hashlib import sha256
import json
from pathlib import Path
import shutil
import subprocess

ROOT = Path(__file__).resolve().parent.parent
MANIFEST = "qa/upgrade_files.json"
BRANCH = "feature/parkio-intelligence-upgrade"


def digest(path: Path) -> str:
    return sha256(path.read_bytes()).hexdigest()


def checked(root: Path, name: str) -> Path:
    relative = Path(name)
    if not relative.parts or relative.is_absolute() or any(n in ("..", ".git") for n in relative.parts):
        raise ValueError(f"Bad path {name}")
    p = root
    for segment in relative.parts:
        p = p / segment
        if p.is_symlink() or (p.exists() and p != root / relative and not p.is_dir()):
            raise ValueError(f"Unexpected path {name}")
    return p


def git(target: Path, *args: str) -> str:
    return subprocess.check_output(["git", "-C", str(target), *args], text=True).strip()


def plan(target: Path) -> list[str]:
    if ROOT.is_relative_to(target) or target.is_relative_to(ROOT):
        raise ValueError("Use a separate target outside the extracted package")
    if Path(git(target, "rev-parse", "--show-toplevel")).resolve() != target:
        raise ValueError("Target must be the root of a clone")
    if git(target, "branch", "--show-current") != BRANCH:
        raise ValueError("Switch the review clone to " + BRANCH)
    if git(target, "status", "--porcelain", "--untracked-files=all"):
        raise ValueError("Review clone has local changes. Use a clean clone.")
    data = json.loads((ROOT / MANIFEST).read_text(encoding="utf-8"))
    original, changed = data["original"], data["changed"]
    errors = []
    for name, checksum in original.items():
        site = checked(target, name)
        if not site.is_file() or digest(site) != checksum:
            errors.append("Different baseline file " + name)
    for name, checksum in changed.items():
        source = checked(ROOT, name)
        if not source.is_file() or digest(source) != checksum:
            errors.append("Package changed " + name)
    for name in [*changed, MANIFEST]:
        dest = checked(target, name)
        if name not in original and dest.exists():
            errors.append("New path already exists " + name)
        if Path(name).parts[0] in {"data", "ParkIO_Cleaned_Data", "audit"} or name.startswith("backend/assets/"):
            errors.append("Protected data path " + name)
    if errors:
        raise ValueError("\n".join(errors))
    return [*changed, MANIFEST]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("clone", type=Path)
    parser.add_argument("--apply", action="store_true", help="Copy the reviewed files after validation")
    args = parser.parse_args()
    target = args.clone.resolve(strict=True)
    try:
        names = plan(target)
        print("\n".join(names))
        if not args.apply:
            print(f"Checked {len(names)} files. Dry run only.")
            return
        for name in names:
            dest = target / name
            dest.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(ROOT / name, dest)
            if digest(dest) != digest(ROOT / name):
                raise OSError(f"Could not verify {name}")
        print(f"Copied {len(names)} files. Changes remain unstaged. Review git status.")
    except (OSError, subprocess.CalledProcessError, ValueError, KeyError) as error:
        parser.exit(1, f"Stopped. {error}\n")


if __name__ == "__main__":
    main()
