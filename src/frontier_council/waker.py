"""`board-waker`: run the engine on a timer. One waker per board.

POSIX only: the single-instance lock uses `fcntl`.
"""

from __future__ import annotations

import argparse
import fcntl
import hashlib
import os
import sys
import time
import traceback
from pathlib import Path

from .engine import Engine
from .herdr import HerdrCli
from .store import Board


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="board-waker", description="Advance the board.")
    parser.add_argument("--board", help="board directory (default: $BOARD_ROOT)")
    parser.add_argument("--once", action="store_true", help="run one tick and exit")
    parser.add_argument("--herdr-bin", default="herdr")
    args = parser.parse_args(argv)

    root = args.board or os.environ.get("BOARD_ROOT")
    if not root:
        print("board-waker: pass --board <path> or set BOARD_ROOT.", file=sys.stderr)
        return 2
    board = Board(Path(root))
    board.echo = True
    board.waker_dir.mkdir(parents=True, exist_ok=True)

    with (board.waker_dir / "lock").open("w") as lock:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            print("board-waker: another waker holds the lock for this board.", file=sys.stderr)
            return 1
        engine = Engine(board, HerdrCli(args.herdr_bin))
        print(f"board-waker: watching {board.root} every {board.cfg.tick_seconds}s", flush=True)
        while True:
            try:
                engine.tick()
            except KeyboardInterrupt:
                return 0
            except Exception as error:  # noqa: BLE001 - the loop must survive a bad tick
                detail = traceback.format_exc()
                digest = hashlib.sha1(detail.encode()).hexdigest()[:10]
                print(detail, file=sys.stderr, flush=True)
                board.alert(
                    f"waker-error-{digest}",
                    f"A waker tick failed: {error!r}. The waker keeps running. "
                    f"See its pane for the traceback.",
                )
            if args.once:
                return 0
            try:
                time.sleep(board.cfg.tick_seconds)
            except KeyboardInterrupt:
                return 0


if __name__ == "__main__":
    raise SystemExit(main())
