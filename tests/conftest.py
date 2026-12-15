"""Test world: a real git repo with three worktrees, a real board, and a fake Herdr.

The helpers on `World` play the parts of the agents and the human.
"""

from __future__ import annotations

import subprocess
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest

from frontier_council import cli, submit
from frontier_council.engine import Engine
from frontier_council.model import TaskState
from frontier_council.store import Board

AGENTS = ("claude", "codex", "agy")

PROPOSAL = (
    "## Approach\n\nUse a queue.\n\n## Evidence\n\nsrc/app.py line 10\n\n## Risks\n\nNone seen.\n"
)
IMPL = "## Summary\n\nDid it.\n\n## Checks run\n\npytest: 3 passed\n\n## Deviations\n\nNone\n"
REVIEW_OK = "## Compliance\n\nMatches the decision.\n\n## Correctness\n\nTests pass.\n"
REVIEW_CHANGES = REVIEW_OK + "\n## Required changes\n\nHandle the empty list.\n"
REOPEN = "## Problem\n\nThe API does not exist.\n\n## Evidence\n\ngrep found nothing.\n"


def critique(agent: str) -> str:
    parts = [
        f"## On {peer}\n\nObjection and what would change my mind.\n"
        for peer in AGENTS
        if peer != agent
    ]
    return "\n".join(parts) + "\n## Preference\n\nMine, because of the evidence.\n"


def git(cwd: Path, *args: str) -> str:
    result = subprocess.run(
        ["git", "-C", str(cwd), *args], check=True, capture_output=True, text=True
    )
    return result.stdout.strip()


class FakeHerdr:
    def __init__(self) -> None:
        self.states: dict[str, str] = {}
        self.prompts: list[tuple[str, str]] = []
        self.fail: BaseException | None = None

    def state(self, name: str) -> str:
        return self.states.get(name, "idle")

    def prompt(self, name: str, text: str) -> None:
        if self.fail is not None:
            error, self.fail = self.fail, None
            raise error
        self.prompts.append((name, text))


class Clock:
    def __init__(self) -> None:
        self.t = datetime(2026, 1, 1, tzinfo=UTC)

    def __call__(self) -> datetime:
        return self.t

    def advance(self, minutes: int) -> None:
        self.t += timedelta(minutes=minutes)


class World:
    def __init__(self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
        self.tmp = tmp_path
        self.monkeypatch = monkeypatch
        self.repo = tmp_path / "repo"
        self.repo.mkdir()
        git(self.repo, "init", "-b", "main")
        git(self.repo, "config", "user.email", "test@example.com")
        git(self.repo, "config", "user.name", "Test")
        (self.repo / "README.md").write_text("hello\n")
        git(self.repo, "add", ".")
        git(self.repo, "commit", "-m", "init")
        assert cli.main(["init", "--repo", str(self.repo), "--agents", ",".join(AGENTS)]) == 0
        self.board = Board(tmp_path / ".board")
        monkeypatch.setenv("BOARD_ROOT", str(self.board.root))
        self.herdr = FakeHerdr()
        self.clock = Clock()
        self.engine = self.new_engine()
        self._files = 0

    # ---- the waker ----

    def new_engine(self) -> Engine:
        return Engine(Board(self.board.root), self.herdr, self.clock)

    def restart(self) -> None:
        """Simulate a waker restart: all in-memory state is lost."""
        self.engine = self.new_engine()

    def tick(self, times: int = 1) -> None:
        for _ in range(times):
            self.engine.tick()

    # ---- the human ----

    def _file(self, text: str) -> str:
        self._files += 1
        path = self.tmp / f"input-{self._files}.md"
        path.write_text(text)
        return str(path)

    def human(self, *args: str, text: str | None = None) -> int:
        argv = list(args)
        if text is not None:
            argv += ["--file", self._file(text)]
        return cli.main(argv)

    def new_task(self, title: str, *, decision: bool = False, assignee: str | None = None) -> str:
        before = set(self.board.open_tasks())
        argv = ["new", title]
        if decision:
            argv.append("--decision")
        if assignee:
            argv += ["--assignee", assignee]
        assert self.human(*argv, text="## Goal\n\nDo it.\n") == 0
        (task,) = set(self.board.open_tasks()) - before
        return task

    # ---- the agents ----

    def submit(self, agent: str, *args: str, text: str | None = None) -> int:
        self.monkeypatch.setenv("BOARD_AGENT", agent)
        argv = list(args)
        if text is not None:
            argv += ["--file", self._file(text)]
        return submit.main(argv)

    def worktree(self, agent: str) -> Path:
        return self.board.cfg.agents[agent].worktree

    def commit(self, agent: str, name: str = "work.txt", content: str = "work\n") -> str:
        worktree = self.worktree(agent)
        (worktree / name).write_text(content)
        git(worktree, "add", ".")
        git(worktree, "-c", "user.email=a@example.com", "-c", "user.name=A", "commit", "-m", name)
        return git(worktree, "rev-parse", "HEAD")

    # ---- reading ----

    def state(self, task: str) -> TaskState:
        return self.board.load_state(task)

    def nudges(self, agent: str | None = None) -> list[tuple[str, str]]:
        return [p for p in self.herdr.prompts if agent is None or p[0] == agent]

    def alert_keys(self) -> list[str]:
        return [path.stem for path in self.board.alerts()]

    # ---- whole phases, for tests that start later in the flow ----

    def to_awaiting_decision(self, task: str) -> None:
        self.tick(3)
        for agent in AGENTS:
            assert self.submit(agent, "proposal", task, text=PROPOSAL) == 0
        self.tick(3)
        for agent in AGENTS:
            assert self.submit(agent, "critique", task, text=critique(agent)) == 0
        self.tick(3)

    def to_reviewing(self, task: str, implementer: str = "codex") -> None:
        self.to_awaiting_decision(task)
        assert self.human("decide", task, "--implementer", implementer, text="Do A.\n") == 0
        self.tick(3)
        self.commit(implementer)
        assert self.submit(implementer, "impl", task, text=IMPL) == 0
        self.tick(3)


@pytest.fixture
def world(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> World:
    return World(tmp_path, monkeypatch)
