"""Run from the ParkIO repository root with python3 -m backend."""

import argparse
from pathlib import Path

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
    args = parser.parse_args()
    if not (args.data_root / "01_Cleaned_Data").is_dir():
        parser.error(
            "Place backend next to ParkIO_Cleaned_Data, or specify --data-root /path/to/ParkIO_Cleaned_Data."
        )
    try:
        engine = Engine(args.data_root)
        with make_server(engine, args.host, args.port) as server:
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
