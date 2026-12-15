"""Launch-scoped receipts kept separate from delivery attempts."""

import json
import os
from pathlib import Path

from .model import TaskState, iso, utcnow
from .store import Board, atomic_write


def launch(board: Board, agent: str) -> str:
    path = board.staging_dir / agent / "generation"
    return path.read_text().strip() if path.exists() else "legacy"


def receipt(board: Board, state: TaskState, agent: str) -> Path:
    return board.staging_dir / agent / state.task / f"brief-{state.phase}-r{state.rev}.json"


def acknowledge(board: Board, state: TaskState, agent: str) -> None:
    atomic_write(
        receipt(board, state, agent),
        json.dumps(
            dict(
                task=state.task,
                agent=agent,
                phase=state.phase,
                revision=state.rev,
                generation=os.getenv("BOARD_GENERATION", "legacy"),
                at=iso(utcnow()),
            )
        ),
    )


def retrieved(board: Board, state: TaskState, agent: str) -> str:
    path = receipt(board, state, agent)
    if not path.exists():
        return "unconfirmed"
    data = json.loads(path.read_text())
    if data["generation"] != launch(board, agent):
        return "stale"
    return data["at"]
