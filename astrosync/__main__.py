"""Allow running the studio server via `python3 -m astrosync`."""

from astrosync.cli import main

if __name__ == "__main__":
    raise SystemExit(main())
