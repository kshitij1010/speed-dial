"""Compat entrypoint — delegates to speed-dial replay."""

from __future__ import annotations

import sys

from speed_dial.replay import main as replay_main


def main(argv: list[str] | None = None) -> int:
    args = list(sys.argv[1:] if argv is None else argv)
    if not any(a.startswith("--traces") for a in args) and "--traces" not in args:
        # Default to traces/, then fixtures/traces via replay fallback.
        args = ["--traces", "traces", *args]
    return replay_main(args)


if __name__ == "__main__":
    raise SystemExit(main())
