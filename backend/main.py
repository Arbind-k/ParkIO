"""Run from the ParkIO repository root with python3 -m backend."""

import argparse
import errno
from pathlib import Path
from zoneinfo import ZoneInfoNotFoundError

from . import BASE

try:
    from . import events
    from .search import Engine
    from .server import make_server
except ZoneInfoNotFoundError:
    raise SystemExit(
        "ParkIO needs the Vancouver time zone. Install it with python3 -m pip install tzdata."
    ) from None


def main():
    parser = argparse.ArgumentParser(description="ParkIO local parking search")
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", default=8000, type=int, help="Local port (0 picks an available port)")
    parser.add_argument(
        "--data-root",
        type=Path,
        default=BASE,
        help="Folder containing the parking CSVs or the original cleaned export",
    )
    parser.add_argument("--events", type=Path, help="Optional local, sourced event JSON")
    parser.add_argument("--sign-ocr", action="store_true", help="Enable optional loopback Tesseract OCR")
    args = parser.parse_args()
    if not 0 <= args.port <= 65535:
        parser.error("Choose a port between 0 and 65535.")
    if args.sign_ocr and args.host not in ("localhost", "127.0.0.1"):
        parser.error("Sign OCR requires the default loopback host.")
    if not args.data_root.is_dir():
        parser.error(
            f"Missing data folder {args.data_root}. Extract the entire ZIP or use --data-root."
        )
    try:
        engine = Engine(args.data_root)
        if args.events:
            try:
                engine.calendar = events.load(args.events, engine)
            except (OSError, ValueError, TypeError, KeyError, OverflowError, RecursionError) as exc:
                print(f"Calendar unavailable ({type(exc).__name__}). Manual event mode remains available.")
        with make_server(engine, args.host, args.port, sign_ocr=args.sign_ocr) as server:
            print(
                f"ParkIO is ready at http://{args.host}:{server.server_port}   (Ctrl+C to stop)",
                flush=True,
            )
            server.serve_forever()
    except OSError as exc:
        if exc.errno == errno.EADDRINUSE:
            parser.error(f"Port {args.port} is busy. Try python3 -m backend --port 0.")
        parser.error(str(exc))
    except (ValueError, KeyError) as e:
        parser.error(str(e))
    except KeyboardInterrupt:
        print("ParkIO stopped.")


if __name__ == "__main__":
    main()
