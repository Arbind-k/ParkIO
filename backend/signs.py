"""Optional local sign OCR. Accept bounded raw luminance only, with no photo metadata."""
from __future__ import annotations

import csv
import io
import shutil
import subprocess
import threading
from .geo import SearchError

LIMIT = 1280
_worker = threading.BoundedSemaphore(1)


def available():
    return bool(shutil.which("tesseract"))


def extract(pixels: bytes, width: int, height: int):
    if not (100 <= width <= LIMIT and 100 <= height <= LIMIT) or len(pixels) != width*height:
        raise SearchError("Invalid image size. Try a closer view.")
    if not _worker.acquire(blocking=False):
        raise SearchError("Another sign is being read. Retry in a moment.", 429)
    try:
        # Generating the PGM header here avoids accepting arbitrary file formats.
        image = f"P5\n{width} {height}\n255\n".encode() + pixels
        run = subprocess.run(["tesseract", "stdin", "stdout", "-l", "eng", "--psm", "6", "tsv"],
                             input=image, capture_output=True, check=True, timeout=10)
        lines = {}
        confidence = []
        for word in csv.DictReader(io.StringIO(run.stdout.decode()), delimiter="\t", quoting=csv.QUOTE_NONE):
            if word["level"] == "5" and word["text"]:
                key = tuple(word[k] for k in ("block_num","par_num","line_num"))
                lines.setdefault(key, []).append(word["text"])
                score = float(word["conf"])
                if not 0 <= score <= 100:
                    raise ValueError("Invalid OCR confidence")
                confidence.append(score)
        if len(confidence)<2 or sum(confidence)/len(confidence)<65:
            raise SearchError("Text unclear. Try a sharper, straight-on photo or type the sign.",422)
        return {"text":"\n".join(" ".join(words) for words in lines.values())[:2000]}
    except SearchError:
        raise
    except (subprocess.SubprocessError, OSError, ValueError, KeyError, TypeError, csv.Error):
        raise SearchError("Local OCR failed. Check Tesseract and its English data, or type the sign.",503) from None
    finally:
        _worker.release()
