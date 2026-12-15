"""Direct tasks: assign, implement, you merge."""

from __future__ import annotations

from conftest import IMPL, World, git

from frontier_council import gitops
from frontier_council.briefs import brief
from frontier_council.model import Phase


def test_direct_task_runs_to_done(world: World) -> None:
    task = world.new_task("add a file")
    world.tick(3)

    state = world.state(task)
    assert state.phase is Phase.IMPLEMENTING
    assert state.implementer == "claude"
    assert git(world.worktree("claude"), "symbolic-ref", "--short", "HEAD") == f"task/{task}"
    assert world.nudges() == [
        ("claude", f"[board] {task}: your impl is due. Run: board-submit brief")
    ]

    world.commit("claude")
    assert world.submit("claude", "impl", task, text=IMPL) == 0
    world.tick()

    assert world.state(task).phase is Phase.AWAITING_MERGE
    assert (world.board.task_dir(task) / "diff-r1.patch").read_text().count("work.txt") > 0
    assert f"{task}-ready-to-merge-r1" in world.alert_keys()

    assert world.human("merge", task) == 0
    world.tick()

    assert task not in world.board.active_tasks()
    assert (world.board.done_dir / task / "state.json").is_file()
    tip = git(world.repo, "rev-parse", "main")
    assert (world.repo / "work.txt").is_file()
    for agent in ("claude", "codex", "agy"):
        worktree = world.worktree(agent)
        assert git(worktree, "rev-parse", "HEAD") == tip
        assert git(worktree, "status", "--porcelain") == ""
    assert len(world.nudges()) == 1


def test_nudge_waits_for_idle_and_is_sent_once(world: World) -> None:
    world.herdr.states["claude"] = "working"
    task = world.new_task("wait for idle")
    world.tick(4)
    assert world.nudges() == []

    world.herdr.states["claude"] = "idle"
    world.tick()
    assert world.nudges() == [], "one idle tick is below the debounce of two"
    world.tick()
    assert len(world.nudges("claude")) == 1
    world.tick(10)
    assert len(world.nudges("claude")) == 1
    assert world.state(task).phase is Phase.IMPLEMENTING


def test_direct_tasks_run_in_parallel_and_honour_assignee(world: World) -> None:
    first = world.new_task("first")
    second = world.new_task("second", assignee="agy")
    third = world.new_task("third")
    fourth = world.new_task("fourth")
    world.tick(3)

    assert world.state(first).implementer == "claude"
    assert world.state(second).implementer == "agy"
    assert world.state(third).implementer == "codex"
    assert fourth in world.board.open_tasks(), "no free agent, so it stays open"
    assert {agent for agent, _ in world.nudges()} == {"claude", "codex", "agy"}


def test_reject_sends_the_task_back_with_notes(world: World) -> None:
    task = world.new_task("needs rework")
    world.tick(3)
    world.commit("claude")
    assert world.submit("claude", "impl", task, text=IMPL) == 0
    world.tick()

    assert world.human("reject", task, text="Rebase onto main.\n") == 0
    world.tick(3)

    state = world.state(task)
    assert (state.phase, state.rev) == (Phase.IMPLEMENTING, 2)
    assert (
        world.board.task_dir(task) / "rejections" / "r1.md"
    ).read_text() == "Rebase onto main.\n"
    assert len(world.nudges("claude")) == 2
    told = brief(world.board, world.board.cfg, "claude")
    assert "Rebase onto main only when a rejection note asks" in told
    assert "merge, rebase or push" not in told

    assert world.submit("claude", "impl", task, text=IMPL) == 5, "no new commit yet"
    world.commit("claude", "fix.txt")
    assert world.submit("claude", "impl", task, text=IMPL) == 0
    world.tick()
    assert world.state(task).phase is Phase.AWAITING_MERGE


def test_cancel_archives_and_releases_a_clean_worktree(world: World) -> None:
    task = world.new_task("to cancel")
    world.tick(3)
    world.commit("claude")

    assert world.human("cancel", task) == 0
    world.tick()

    assert task not in world.board.active_tasks()
    assert '"cancelled"' in (world.board.done_dir / task / "state.json").read_text()
    assert gitops.current_branch(world.worktree("claude")) is None, "worktree is released"
    assert git(world.repo, "branch", "--list", f"task/{task}") != "", "unmerged branch is kept"
