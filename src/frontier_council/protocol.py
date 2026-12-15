"""Who owes which artifact in each phase, and what a valid artifact contains.

The waker, board-submit and the briefs all read these rules from here.
"""

from __future__ import annotations

import re

from .model import Config, Kind, Phase, TaskState
from .store import Board

ARTIFACT_KINDS = ("proposal", "critique", "impl", "review", "reopen")

_HEADING = re.compile(r"^##[ \t]+(.+?)[ \t]*$", re.MULTILINE)


def reviewers(cfg: Config, state: TaskState) -> list[str]:
    return [name for name in cfg.agents if name != state.implementer]


def owed_kind(cfg: Config, state: TaskState, agent: str) -> str | None:
    """The artifact kind this phase expects from this agent, submitted or not."""
    if agent not in cfg.agents:
        return None
    if state.phase is Phase.PROPOSALS:
        return "proposal"
    if state.phase is Phase.CRITIQUES:
        return "critique"
    if state.phase is Phase.IMPLEMENTING and state.prepared and agent == state.implementer:
        return "impl"
    if state.phase is Phase.REVIEWING and agent in reviewers(cfg, state):
        return "review"
    return None


def staged_name(kind: str, rev: int) -> str:
    if kind in ("proposal", "critique"):
        return f"{kind}.md"
    return f"{kind}-r{rev}.md"


def outstanding(board: Board, cfg: Config, state: TaskState) -> dict[str, str]:
    """Agents that still owe an artifact for the current phase, mapped to its kind."""
    result: dict[str, str] = {}
    for agent in cfg.agents:
        kind = owed_kind(cfg, state, agent)
        if kind is None:
            continue
        if board.staged(agent, state.task, staged_name(kind, state.rev)).is_file():
            continue
        if (
            kind == "impl"
            and board.staged(agent, state.task, staged_name("reopen", state.rev)).is_file()
        ):
            continue
        result[agent] = kind
    return result


def required_sections(
    kind: str, *, peers: list[str] | None = None, verdict: str | None = None
) -> list[str]:
    if kind == "proposal":
        return ["Approach", "Evidence", "Risks"]
    if kind == "critique":
        return [f"On {peer}" for peer in peers or []] + ["Preference"]
    if kind == "impl":
        return ["Summary", "Checks run", "Deviations"]
    if kind == "review":
        base = ["Compliance", "Correctness"]
        return base + ["Required changes"] if verdict == "changes" else base
    if kind == "reopen":
        return ["Problem", "Evidence"]
    raise ValueError(f"unknown artifact kind: {kind}")


def missing_sections(text: str, required: list[str]) -> list[str]:
    """Required `## Heading` sections that are absent or have no content."""
    found: dict[str, str] = {}
    matches = list(_HEADING.finditer(text))
    for index, match in enumerate(matches):
        end = matches[index + 1].start() if index + 1 < len(matches) else len(text)
        found[match.group(1).lower()] = text[match.end() : end].strip()
    return [name for name in required if not found.get(name.lower())]


def allows_reopen(state: TaskState) -> bool:
    return state.kind is Kind.DECISION
