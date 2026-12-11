import argparse

from taskmanager.web.server import run_web_app


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Run the Python Task Manager (CPU utilization & auto-termination)."
    )
    parser.add_argument("--port", type=int, default=8765, help="Local port to listen on.")
    parser.add_argument(
        "--no-browser",
        action="store_true",
        help="Start the server without opening a browser tab automatically.",
    )
    args = parser.parse_args()
    run_web_app(open_browser=not args.no_browser, port=args.port)


if __name__ == "__main__":
    main()
