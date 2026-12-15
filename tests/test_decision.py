"""Decision tasks: blind proposals, critiques, your decision, implementation, review."""

from __future__ import annotations

from conftest import AGENTS, IMPL, PROPOSAL, REOPEN, REVIEW_CHANGES, REVIEW_OK, World, critique

from frontier_council.model import Phase


def test_proposals_stay_hidden_until_every_agent_has_submitted(world: World) -> None:
    task = world.new_task("choose a design", decision=True)
    world.tick(3)
    assert world.state(task).phase is Phase.PROPOSALS
    assert {agent for agent, _ in world.nudges()} == set(AGENTS)

    revealed = world.board.task_dir(task) / "proposals"
    for agent in ("claude", "codex"):
        assert world.submit(agent, "proposal", task, text=PROPOSAL) == 0
        world.tick()
        assert not revealed.exists()
        assert world.state(task).phase is Phase.PROPOSALS

    assert world.submit("agy", "proposal", task, text=PROPOSAL) == 0
    world.tick()
    assert sorted(path.stem for path in revealed.iterdir()) == sorted(AGENTS)
    assert world.state(task).phase is Phase.CRITIQUES


def test_decision_task_happy_path(world: World) -> None:
    task = world.new_task("choose a design", decision=True)
    world.to_awaiting_decision(task)
    assert world.state(task).phase is Phase.AWAITING_DECISION
    assert f"{task}-ready-for-decision" in world.alert_keys()
    assert len(world.nudges()) == 6, "one proposal nudge and one critique nudge per agent"

    assert world.human("decide", task, "--implementer", "codex", text="Do A.\n") == 0
    world.tick(3)
    state = world.state(task)
    assert (state.phase, state.implementer, state.prepared) == (Phase.IMPLEMENTING, "codex", True)
    assert len(world.nudges("codex")) == 3

    sha = world.commit("codex")
    assert world.submit("codex", "impl", task, text=IMPL) == 0
    world.tick(3)
    state = world.state(task)
    assert (state.phase, state.impl_sha) == (Phase.REVIEWING, sha)
    assert len(world.nudges("claude")) == 3 and len(world.nudges("agy")) == 3

    assert world.submit("codex", "review", task, "--verdict", "approve", text=REVIEW_OK) == 3
    for agent in ("claude", "agy"):
        assert world.submit(agent, "review", task, "--verdict", "approve", text=REVIEW_OK) == 0
    world.tick()
    assert world.state(task).phase is Phase.AWAITING_MERGE

    assert world.human("merge", task) == 0
    world.tick()
    assert task not in world.board.active_tasks()
    assert (world.repo / "work.txt").is_file()


def test_review_changes_gets_one_fix_loop_then_holds(world: World) -> None:
    task = world.new_task("choose a design", decision=True)
    world.to_reviewing(task)

    assert world.submit("claude", "review", task, "--verdict", "approve", text=REVIEW_OK) == 0
    assert world.submit("agy", "review", task, "--verdict", "changes", text=REVIEW_CHANGES) == 0
    world.tick(3)
    state = world.state(task)
    assert (state.phase, state.rev, state.fix_loops) == (Phase.IMPLEMENTING, 2, 1)

    world.commit("codex", "fix.txt")
    assert world.submit("codex", "impl", task, text=IMPL) == 0
    world.tick(3)
    assert world.state(task).phase is Phase.REVIEWING
    assert (world.board.task_dir(task) / "diff-r2.patch").read_text().count("fix.txt") > 0

    for agent in ("claude", "agy"):
        assert world.submit(agent, "review", task, "--verdict", "changes", text=REVIEW_CHANGES) == 0
    world.tick()
    state = world.state(task)
    assert (state.phase, state.held_from) == (Phase.HELD, Phase.REVIEWING)
    assert any(key.startswith(f"{task}-held-r2") for key in world.alert_keys())

    assert world.human("resume", task) == 0
    world.tick(3)
    state = world.state(task)
    assert (state.phase, state.rev) == (Phase.IMPLEMENTING, 3)
    assert len(world.nudges("codex")) == 5, "proposal, critique, and one per revision"


def test_a_stale_review_does_not_count_for_a_new_revision(world: World) -> None:
    task = world.new_task("choose a design", decision=True)
    world.to_reviewing(task)
    assert world.submit("claude", "review", task, "--verdict", "changes", text=REVIEW_CHANGES) == 0
    assert world.submit("agy", "review", task, "--verdict", "approve", text=REVIEW_OK) == 0
    world.tick(3)
    world.commit("codex", "fix.txt")
    assert world.submit("codex", "impl", task, text=IMPL) == 0
    world.tick(3)

    assert world.state(task).phase is Phase.REVIEWING
    world.tick(3)
    assert world.state(task).phase is Phase.REVIEWING, "r1 approvals must not approve r2"


def test_a_decision_task_runs_alone(world: World) -> None:
    direct = world.new_task("small fix")
    decision = world.new_task("choose a design", decision=True)
    later = world.new_task("another fix")
    world.tick(3)

    assert world.board.active_tasks() == [direct]
    assert world.board.open_tasks() == [decision, later], "the decision task blocks the queue"

    world.commit("claude")
    assert world.submit("claude", "impl", direct, text=IMPL) == 0
    world.tick()
    assert world.human("merge", direct) == 0
    world.tick(2)

    assert world.board.active_tasks() == [decision]
    assert world.board.open_tasks() == [later]


def test_reopen_holds_until_you_revise_the_decision(world: World) -> None:
    task = world.new_task("choose a design", decision=True)
    world.to_awaiting_decision(task)
    assert world.human("decide", task, "--implementer", "codex", text="Do A.\n") == 0
    world.tick(3)

    assert world.submit("codex", "reopen", task, text=REOPEN) == 0
    world.tick()
    state = world.state(task)
    assert (state.phase, state.held_from) == (Phase.HELD, Phase.IMPLEMENTING)
    assert (world.board.task_dir(task) / "reopen-r1.md").is_file()

    assert world.human("decide", task, "--implementer", "claude", text="Do B.\n") == 1
    assert world.human("decide", task, "--implementer", "codex", text="Do B.\n") == 0
    assert world.human("resume", task) == 0
    world.tick(3)

    state = world.state(task)
    assert (state.phase, state.rev) == (Phase.IMPLEMENTING, 1)
    folder = world.board.task_dir(task)
    assert "Do B." in (folder / "DECISION.md").read_text()
    assert "Do A." in (folder / "DECISION.v1.md").read_text()
    assert len(world.nudges("codex")) == 4, "the implementer is nudged again after resume"


def test_critique_must_address_each_peer(world: World) -> None:
    task = world.new_task("choose a design", decision=True)
    world.tick(3)
    for agent in AGENTS:
        assert world.submit(agent, "proposal", task, text=PROPOSAL) == 0
    world.tick()

    partial = "## On codex\n\nObjection.\n\n## Preference\n\nMine.\n"
    assert world.submit("claude", "critique", task, text=partial) == 4
    assert world.submit("claude", "critique", task, text=critique("claude")) == 0


def test_cancel_clears_the_alerts_that_asked_you_to_act(world: World) -> None:
    task = world.new_task("choose a design", decision=True)
    world.to_awaiting_decision(task)
    assert f"{task}-ready-for-decision" in world.alert_keys()

    assert world.human("cancel", task) == 0
    world.tick()
    assert task not in world.board.active_tasks()
    assert world.alert_keys() == []
