"""Command line for the local showcase runtime."""

from __future__ import annotations

import argparse
from pathlib import Path

from contractiq.showcase.demo import print_demo, run_demo
from contractiq.showcase.paths import DEFAULT_DATA_DIR, ShowcasePathError
from contractiq.showcase.runtime import DEFAULT_PORT, ShowcaseRuntimeError, reset, start, stop


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(description="Run the local ContractIQ showcase.")
    sub = parser.add_subparsers(dest="command", required=True)
    start_parser = sub.add_parser("start", help="Start the API and worker.")
    start_parser.add_argument("--live", action="store_true", help="Use OpenRouter instead of the offline simulator.")
    start_parser.add_argument("--detach", action="store_true", help="Start in the background.")
    start_parser.add_argument("--port", type=int, default=DEFAULT_PORT)
    start_parser.add_argument("--data-dir", type=Path, default=DEFAULT_DATA_DIR)
    stop_parser = sub.add_parser("stop", help="Stop showcase processes.")
    stop_parser.add_argument("--data-dir", type=Path, default=DEFAULT_DATA_DIR)
    demo_parser = sub.add_parser("demo", help="Upload the fictional PDF and print evidence.")
    demo_parser.add_argument("--port", type=int, default=DEFAULT_PORT)
    demo_parser.add_argument("--data-dir", type=Path, default=DEFAULT_DATA_DIR)
    reset_parser = sub.add_parser("reset", help="Clear showcase documents after the runtime is stopped.")
    reset_parser.add_argument("--data-dir", type=Path, default=DEFAULT_DATA_DIR)
    args = parser.parse_args(argv)
    try:
        if args.command == "start":
            provider = "openrouter" if args.live else "offline"
            info = start(data_dir=args.data_dir, provider=provider, port=args.port, detach=args.detach)
            if args.detach:
                from contractiq.showcase.runtime import print_startup

                print_startup(info)
            return
        if args.command == "stop":
            stop(args.data_dir)
            print("ContractIQ showcase stopped.")
            return
        if args.command == "reset":
            reset(args.data_dir)
            print("Showcase workspace cleared. Start the application again to continue.")
            return
        report = run_demo(data_dir=args.data_dir, port=args.port)
        print_demo(report)
    except (ShowcaseRuntimeError, ShowcasePathError) as exc:
        raise SystemExit(str(exc)) from None
