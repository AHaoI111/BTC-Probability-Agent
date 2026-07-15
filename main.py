"""Convenient project entry point.

Running ``python main.py`` starts the event monitor and Web dashboard. Any
existing CLI subcommand can still be passed, for example ``python main.py
history --limit 20``.
"""

from __future__ import annotations

import sys

from btc_agent import cli


def run() -> None:
    if len(sys.argv) == 1:
        sys.argv.append("web")
    cli.main()


if __name__ == "__main__":
    run()
