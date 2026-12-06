"""Allow running GambitBench via ``python -m gambitbench``."""

from __future__ import annotations

from gambitbench.cli import main

if __name__ == "__main__":
    raise SystemExit(main())
