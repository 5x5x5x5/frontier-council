"""Worktree guard, timeouts, blocked agents, alerts."""

from __future__ import annotations

from conftest import IMPL, PROPOSAL, World, git

from frontier_council.herdr import HerdrBlocked, HerdrError
from frontier_council.model import Phase


def test_an_edit_during_proposals_raises_one_alert_and_changes_nothing(world: World) -> None:
    task = world.new_task("choose a design", decision=True)
    world.tick(3)
    stray = world.worktree("codex") / "stray.txt"
    stray.write_text("should not be here\n")

    world.tick(5)
    assert world.alert_keys() == ["guard-codex-dirty-1"]
    assert stray.read_text() == "should not be here\n"
    assert world.state(task).phase is Phase.PROPOSALS

    stray.unlink()
    world.tick(2)
    stray.write_text("again\n")
    world.tick(2)
    assert world.alert_keys() == ["guard-codex-dirty-1", "guard-codex-dirty-2"]


def test_a_dirty_worktree_stops_a_decision_task_from_starting(world: World) -> None:
    (world.worktree("agy") / "stray.txt").write_text("x\n")
    task = world.new_task("choose a design", decision=True)
    world.tick(3)
    assert world.board.open_tasks() == [task]
    assert f"{task}-cannot-start" in world.alert_keys()

    (world.worktree("agy") / "stray.txt").unlink()
    world.tick()
    assert world.board.active_tasks() == [task]


def test_a_commit_after_submission_is_flagged(world: World) -> None:
    task = world.new_task("add a file")
    world.tick(3)
    world.commit("claude")
    assert world.submit("claude", "impl", task, text=IMPL) == 0
    world.tick()
    world.commit("claude", "late.txt")
    world.tick(2)
    assert "guard-claude-changed-after-submission-1" in world.alert_keys()


def test_timeout_alerts_once_and_retry_allows_one_more_nudge(world: World) -> None:
    task = world.new_task("choose a design", decision=True)
    world.tick(3)
    assert world.submit("claude", "proposal", task, text=PROPOSAL) == 0
    world.clock.advance(21)
    world.tick(3)

    timeouts = [key for key in world.alert_keys() if "timeout" in key]
    assert len(timeouts) == 1
    text = (world.board.alerts_dir / f"{timeouts[0]}.md").read_text()
    assert "codex, agy" in text and "claude" not in text.split("for:")[1]

    assert world.human("retry", task) == 0
    world.tick(3)
    assert len(world.nudges("codex")) == 2 and len(world.nudges("agy")) == 2
    assert len(world.nudges("claude")) == 1, "claude already submitted"
    assert len([key for key in world.alert_keys() if "timeout" in key]) == 1

    world.clock.advance(21)
    world.tick()
    assert len([key for key in world.alert_keys() if "timeout" in key]) == 2


def test_a_blocked_agent_is_reported_not_nudged(world: World) -> None:
    world.herdr.states["claude"] = "blocked"
    task = world.new_task("add a file")
    world.tick(4)
    assert world.nudges() == []
    assert f"{task}-implementing-r1-claude-blocked" in world.alert_keys()

    world.herdr.states["claude"] = "idle"
    world.tick(2)
    assert len(world.nudges("claude")) == 1


def test_herdr_refusing_a_blocked_agent_leaves_the_nudge_unsent(world: World) -> None:
    task = world.new_task("add a file")
    world.herdr.fail = HerdrBlocked("agent_blocked")
    world.tick(2)
    assert world.nudges() == []
    assert not world.board.nudge_path(task, Phase.IMPLEMENTING, 1, "claude").exists()
    world.tick(2)
    assert len(world.nudges("claude")) == 1


def test_any_other_herdr_error_is_treated_as_unknown_delivery(world: World) -> None:
    task = world.new_task("add a file")
    world.herdr.fail = HerdrError("timeout")
    world.tick(6)
    assert world.nudges() == []
    assert f"{task}-implementing-r1-claude-nudge-unknown" in world.alert_keys()


def test_merge_runs_the_test_command_and_aborts_on_failure(world: World) -> None:
    config = world.board.config_path
    config.write_text(config.read_text().replace('test_command = ""', 'test_command = "false"'))
    task = world.new_task("add a file")
    world.tick(3)
    world.commit("claude")
    assert world.submit("claude", "impl", task, text=IMPL) == 0
    world.tick()

    tip = git(world.repo, "rev-parse", "main")
    assert world.human("merge", task) == 1
    assert git(world.repo, "rev-parse", "main") == tip
    assert git(world.repo, "status", "--porcelain") == ""
    assert world.state(task).phase is Phase.AWAITING_MERGE


def test_done_accepts_a_merge_made_by_hand(world: World) -> None:
    task = world.new_task("add a file")
    world.tick(3)
    sha = world.commit("claude")
    assert world.submit("claude", "impl", task, text=IMPL) == 0
    world.tick()

    assert world.human("done", task) == 1, "not merged yet"
    git(world.repo, "merge", "--no-ff", "-m", "by hand", sha)
    assert world.human("done", task) == 0
    world.tick()
    assert task not in world.board.active_tasks()


def test_ack_moves_alerts_and_they_do_not_come_back(world: World) -> None:
    task = world.new_task("add a file")
    world.tick(3)
    world.commit("claude")
    assert world.submit("claude", "impl", task, text=IMPL) == 0
    world.tick()
    assert world.alert_keys() == [f"{task}-ready-to-merge-r1"]
    assert world.human("ack", "--all") == 0
    world.tick(3)
    assert world.alert_keys() == []
