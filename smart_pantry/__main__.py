"""Module entrypoint for running the development server: `python -m smart_pantry`."""

from __future__ import annotations

import os

from smart_pantry.app import create_app


def main() -> None:
    application = create_app()
    host = os.getenv("FLASK_RUN_HOST", "127.0.0.1")
    port = int(os.getenv("FLASK_RUN_PORT", "5000"))
    application.run(host=host, port=port, debug=application.config["DEBUG"])


if __name__ == "__main__":
    main()
