"""Allow launching OpenTunnel via `python -m opentunnel`."""

from __future__ import annotations

from opentunnel.main import main

if __name__ == "__main__":
    raise SystemExit(main())
