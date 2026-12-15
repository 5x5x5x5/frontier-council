"""Types shared by the waker, board-submit and the human CLI."""

from __future__ import annotations

import tomllib
from dataclasses import asdict, dataclass
from datetime import UTC, datetime
from enum import StrEnum
from pathlib import Path
from typing import Any


class Kind(StrEnum):
    DIRECT = "direct"
    DECISION = "decision"


class Phase(StrEnum):
    PROPOSALS = "proposals"
    CRITIQUES = "critiques"
    AWAITING_DECISION = "awaiting_decision"
    IMPLEMENTING = "implementing"
    REVIEWING = "reviewing"
    AWAITING_MERGE = "awaiting_merge"
    HELD = "held"
    DONE = "done"
    CANCELLED = "cancelled"


# Phases in which the board waits on agents. In every other phase it waits on the human.
AGENT_PHASES = frozenset({Phase.PROPOSALS, Phase.CRITIQUES, Phase.IMPLEMENTING, Phase.REVIEWING})
TERMINAL_PHASES = frozenset({Phase.DONE, Phase.CANCELLED})


def utcnow() -> datetime:
    return datetime.now(UTC)


def iso(ts: datetime) -> str:
    return ts.astimezone(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")


def parse_iso(text: str) -> datetime:
    return datetime.strptime(text, "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=UTC)


@dataclass(frozen=True)
class AgentCfg:
    name: str
    worktree: Path
    herdr_name: str


@dataclass(frozen=True)
class Config:
    repo: Path
    main_branch: str
    test_command: str
    tick_seconds: int
    idle_debounce_ticks: int
    max_fix_loops: int
    notify_command: str
    agents: dict[str, AgentCfg]
    timeouts: dict[str, int]

    @classmethod
    def load(cls, path: Path) -> Config:
        raw = tomllib.loads(path.read_text())
        agents = {
            name: AgentCfg(
                name=name,
                worktree=Path(spec["worktree"]),
                herdr_name=spec.get("herdr_name", name),
            )
            for name, spec in raw.get("agents", {}).items()
        }
        if not agents:
            raise ValueError(f"{path}: no [agents.<name>] tables")
        timeouts = {
            "proposals": 20,
            "critiques": 20,
            "implementing": 90,
            "reviewing": 30,
        } | raw.get("timeouts_minutes", {})
        return cls(
            repo=Path(raw["repo"]),
            main_branch=raw.get("main_branch", "main"),
            test_command=raw.get("test_command", ""),
            tick_seconds=int(raw.get("tick_seconds", 20)),
            idle_debounce_ticks=int(raw.get("idle_debounce_ticks", 2)),
            max_fix_loops=int(raw.get("max_fix_loops", 1)),
            notify_command=raw.get("notify_command", ""),
            agents=agents,
            timeouts=timeouts,
        )


@dataclass
class TaskState:
    """The canonical state of one active task. Only the waker writes it."""

    task: str
    kind: Kind
    phase: Phase
    phase_started: str
    rev: int = 1
    implementer: str | None = None
    prepared: bool = False
    base_sha: str | None = None
    impl_sha: str | None = None
    fix_loops: int = 0
    held_from: Phase | None = None
    held_reason: str | None = None

    def to_json(self) -> dict[str, Any]:
        return asdict(self)

    @classmethod
    def from_json(cls, raw: dict[str, Any]) -> TaskState:
        return cls(
            task=raw["task"],
            kind=Kind(raw["kind"]),
            phase=Phase(raw["phase"]),
            phase_started=raw["phase_started"],
            rev=raw.get("rev", 1),
            implementer=raw.get("implementer"),
            prepared=raw.get("prepared", False),
            base_sha=raw.get("base_sha"),
            impl_sha=raw.get("impl_sha"),
            fix_loops=raw.get("fix_loops", 0),
            held_from=Phase(raw["held_from"]) if raw.get("held_from") else None,
            held_reason=raw.get("held_reason"),
        )

    @property
    def branch(self) -> str:
        return f"task/{self.task}"
