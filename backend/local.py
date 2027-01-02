"""Shared paths for the local ParkIO server."""

from pathlib import Path

HERE = Path(__file__).resolve().parent
BASE = HERE.parent / "data"
