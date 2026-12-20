"""Allow running as `python -m synth_diff`."""

from .cli import main

if __name__ == "__main__":
    raise SystemExit(main())
