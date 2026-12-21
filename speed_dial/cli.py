"""speed-dial CLI: default = PreToolUse hook; `replay` = labeled-trace eval."""

from __future__ import annotations

import sys


def main(argv: list[str] | None = None) -> int:
    args = list(sys.argv[1:] if argv is None else argv)
    if args and args[0] in {"replay", "eval"}:
        from speed_dial.replay import main as replay_main

        return replay_main(args[1:])

    if args and args[0] in {"bench", "benchmark"}:
        from speed_dial.benchmark import main as bench_main

        return bench_main(args[1:])

    if args and args[0] in {"-h", "--help", "help"}:
        print(
            "Usage:\n"
            "  speed-dial              PreToolUse hook (JSON on stdin)\n"
            "  speed-dial replay ...   Replay labeled traces\n"
            "  speed-dial bench ...    Isolated 3-arm benchmark + policy lab\n"
            "  python -m speed_dial    Same as speed-dial\n"
        )
        return 0

    from speed_dial.hook import main as hook_main

    return hook_main(args)


if __name__ == "__main__":
    raise SystemExit(main())
