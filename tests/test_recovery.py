"""Crashes and restarts must not repeat or lose work."""

from __future__ import annotations

import json
from collections import Counter

import pytest
from conftest import AGENTS, IMPL, PROPOSAL, REVIEW_OK, World, critique

from frontier_council.engine import Engine
from frontier_council.model import Phase
from frontier_council.store import Board


class Crash(BaseException):
    """Stands in for the waker process dying at a chosen point."""


def test_a_crash_while_nudging_never_sends_twice(world: World) -> None:
    task = world.new_task("add a file")
    world.herdr.fail = Crash()
    with pytest.raises(Crash):
        world.tick(3)
    marker = world.board.nudge_path(task, Phase.IMPLEMENTING, 1, "claude")
    assert json.loads(marker.read_text())["state"] == "pending"

    world.restart()
    world.tick(5)
    assert world.nudges() == [], "delivery is unknown, so the waker must not guess"
    assert json.loads(marker.read_text())["state"] == "unknown"
    assert f"{task}-implementing-r1-claude-nudge-unknown" in world.alert_keys()

    assert world.human("retry", task, "claude") == 0
    world.tick(3)
    assert len(world.nudges("claude")) == 1


def test_a_crash_between_reveal_and_state_write_recovers(
    world: World, monkeypatch: pytest.MonkeyPatch
) -> None:
    task = world.new_task("choose a design", decision=True)
    world.tick(3)
    for agent in AGENTS:
        assert world.submit(agent, "proposal", task, text=PROPOSAL) == 0

    def crash(self: Board, state: object) -> None:
        raise Crash()

    with monkeypatch.context() as patch:
        patch.setattr(Board, "save_state", crash)
        with pytest.raises(Crash):
            world.tick()
    assert (world.board.task_dir(task) / "proposals" / "agy.md").is_file()
    assert world.state(task).phase is Phase.PROPOSALS

    world.restart()
    world.tick(3)
    assert world.state(task).phase is Phase.CRITIQUES
    assert len(world.nudges()) == 6


@pytest.mark.parametrize("crash_point", ["before_state_write", "before_task_file_move"])
def test_a_crash_during_activation_recovers(
    world: World, monkeypatch: pytest.MonkeyPatch, crash_point: str
) -> None:
    task = world.new_task("add a file")

    def crash(*args: object) -> None:
        raise Crash()

    with monkeypatch.context() as patch:
        if crash_point == "before_state_write":
            patch.setattr(Board, "save_state", crash)
        else:
            patch.setattr(Engine, "_repair", crash)
        with pytest.raises(Crash):
            world.tick()
    assert (world.board.open_dir / f"{task}.md").is_file()
    if crash_point == "before_task_file_move":
        assert world.board.open_tasks() == [], "an activated task is not offered twice"

    world.restart()
    world.tick(3)
    assert (world.board.task_dir(task) / "task.md").is_file()
    assert not (world.board.open_dir / f"{task}.md").exists()
    assert world.board.open_tasks() == []
    state = world.state(task)
    assert state.phase is Phase.IMPLEMENTING
    assert world.nudges() == [
        (state.implementer, f"[board] {task}: your impl is due. Run: board-submit brief")
    ], "exactly one agent holds the task and it was nudged once"


def test_restarting_before_every_tick_still_nudges_once_per_step(world: World) -> None:
    """Run a whole decision task with a waker that restarts constantly."""
    task = world.new_task("choose a design", decision=True)

    def run(ticks: int = 5) -> None:
        for _ in range(ticks):
            world.restart()
            world.tick()

    run()
    for agent in AGENTS:
        assert world.submit(agent, "proposal", task, text=PROPOSAL) == 0
    run()
    for agent in AGENTS:
        assert world.submit(agent, "critique", task, text=critique(agent)) == 0
    run()
    assert world.human("decide", task, "--implementer", "agy", text="Do A.\n") == 0
    run()
    world.commit("agy")
    assert world.submit("agy", "impl", task, text=IMPL) == 0
    run()
    for agent in ("claude", "codex"):
        assert world.submit(agent, "review", task, "--verdict", "approve", text=REVIEW_OK) == 0
    run()
    assert world.human("merge", task) == 0
    run()

    assert task not in world.board.active_tasks()
    assert Counter(agent for agent, _ in world.nudges()) == {"claude": 3, "codex": 3, "agy": 3}
    assert world.alert_keys() == [], "alerts you acted on are acknowledged for you"
    assert sorted(path.stem for path in world.board.acked_dir.iterdir()) == [
        f"{task}-ready-for-decision",
        f"{task}-ready-to-merge-r1",
    ], "and nothing else was ever raised"


def test_state_is_rebuilt_from_disk_alone(world: World) -> None:
    task = world.new_task("choose a design", decision=True)
    world.to_awaiting_decision(task)
    before = world.board.state_path(task).read_text()

    world.restart()
    world.tick(5)
    assert world.board.state_path(task).read_text() == before
    assert len(world.nudges()) == 6


def test_an_owing_agent_herdr_cannot_see_raises_one_alert(world: World) -> None:
    task = world.new_task("add a file", assignee="claude")
    world.herdr.states["claude"] = "unknown"
    world.tick(2)
    assert world.alert_keys() == [], "one bad reading is not an outage"
    world.tick(4)
    missing = [key for key in world.alert_keys() if "-missing-" in key]
    assert len(missing) == 1 and missing[0].startswith(f"{task}-implementing-r1-claude")
    assert world.nudges() == []

    world.herdr.states["claude"] = "idle"
    world.tick(3)
    assert len(world.nudges("claude")) == 1
