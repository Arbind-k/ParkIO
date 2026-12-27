"""Run from the ParkIO repository root with python3 -m backend."""

import argparse
from pathlib import Path

from . import events
from .search import BASE, Engine
from .server import make_server


def main():
    parser = argparse.ArgumentParser(description="ParkIO local parking search")
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", default=8000, type=int)
    parser.add_argument(
        "--data-root",
        type=Path,
        default=BASE,
        help="Path to the full ParkIO_Cleaned_Data directory",
    )
    parser.add_argument("--events", type=Path, help="Optional local, sourced event JSON")
    parser.add_argument("--sign-ocr", action="store_true", help="Enable optional loopback Tesseract OCR")
    args = parser.parse_args()
    if args.sign_ocr and args.host not in ("localhost","127.0.0.1"):
        parser.error("Sign OCR requires the default loopback host.")
    if not (args.data_root / "01_Cleaned_Data").is_dir():
        parser.error(
            "Place backend next to ParkIO_Cleaned_Data, or specify --data-root /path/to/ParkIO_Cleaned_Data."
        )
    try:
        engine = Engine(args.data_root)
        if args.events:
            try:
                engine.calendar = events.load(args.events, engine)
            except (OSError, ValueError, TypeError, KeyError, OverflowError) as exc:
                print(f"Calendar unavailable ({type(exc).__name__}). Manual event mode remains available.")
        with make_server(engine, args.host, args.port, sign_ocr=args.sign_ocr) as server:
            print(
                f"ParkIO is ready at http://{args.host}:{server.server_port}   (Ctrl+C to stop)",
                flush=True,
            )
            server.serve_forever()
    except (OSError, ValueError, KeyError) as e:
        parser.error(str(e))
    except KeyboardInterrupt:
        print("ParkIO stopped.")


if __name__ == "__main__":
    main()
