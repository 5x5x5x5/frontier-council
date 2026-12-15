"""board-submit: what it accepts and what it refuses."""

from __future__ import annotations

import pytest
from conftest import IMPL, PROPOSAL, World


def test_refuses_work_the_phase_does_not_expect(world: World) -> None:
    task = world.new_task("choose a design", decision=True)
    world.tick()
    assert world.submit("claude", "critique", task, text="## Preference\n\nx\n") == 3
    assert world.submit("claude", "impl", task, text=IMPL) == 3
    assert world.submit("claude", "proposal", "T999-missing", text=PROPOSAL) == 3


def test_refuses_missing_or_empty_sections(
    world: World, capsys: pytest.CaptureFixture[str]
) -> None:
    task = world.new_task("choose a design", decision=True)
    world.tick()
    text = "## Approach\n\nA\n\n## Evidence\n\n## Risks\n\nR\n"
    assert world.submit("claude", "proposal", task, text=text) == 4
    assert "`## Evidence`" in capsys.readouterr().err
    assert world.submit("claude", "proposal", task, text="---\nkind: x\n---\n" + PROPOSAL) == 4


def test_a_proposal_can_be_replaced_until_the_round_closes(world: World) -> None:
    task = world.new_task("choose a design", decision=True)
    world.tick()
    assert world.submit("claude", "proposal", task, text=PROPOSAL) == 0
    assert world.submit("claude", "proposal", task, text=PROPOSAL.replace("queue", "stack")) == 0
    staged = world.board.staged("claude", task, "proposal.md").read_text()
    assert "stack" in staged and "agent: claude" in staged


def test_impl_requires_committed_work_on_the_task_branch(world: World) -> None:
    task = world.new_task("add a file")
    world.tick()
    assert world.submit("claude", "impl", task, text=IMPL) == 5, "no commits yet"
    (world.worktree("claude") / "work.txt").write_text("uncommitted\n")
    assert world.submit("claude", "impl", task, text=IMPL) == 5, "uncommitted changes"
    assert world.submit("codex", "impl", task, text=IMPL) == 3, "not the implementer"
    world.commit("claude")
    assert world.submit("claude", "impl", task, text=IMPL) == 0


def test_brief_tells_the_agent_what_to_do(world: World, capsys: pytest.CaptureFixture[str]) -> None:
    task = world.new_task("choose a design", decision=True)
    world.tick()
    capsys.readouterr()
    assert world.submit("claude", "brief") == 0
    text = capsys.readouterr().out
    assert f"TASK {task}: write a proposal" in text
    assert f"board-submit proposal {task} --file <draft>" in text
    assert "## Evidence" in text

    assert world.submit("claude", "proposal", task, text=PROPOSAL) == 0
    capsys.readouterr()
    assert world.submit("claude", "brief") == 0
    assert "Nothing is assigned" in capsys.readouterr().out


def test_blocked_alerts_the_human(world: World) -> None:
    task = world.new_task("add a file")
    world.tick()
    assert world.submit("claude", "blocked", task, "--reason", "the spec is unclear") == 0
    assert not [path for path in world.board.alerts() if "blocked" in path.name]
    world.tick(3)
    (alert,) = [path for path in world.board.alerts() if "blocked-claude" in path.name]
    assert "the spec is unclear" in alert.read_text()


def test_needs_the_environment(world: World, monkeypatch: pytest.MonkeyPatch) -> None:
    from frontier_council import submit

    monkeypatch.delenv("BOARD_AGENT", raising=False)
    assert submit.main(["brief"]) == 3
    monkeypatch.setenv("BOARD_AGENT", "nobody")
    assert submit.main(["brief"]) == 3


def test_brief_leaves_a_stamp_the_launch_script_can_wait_for(world: World) -> None:
    stamp = world.board.staging_dir / "claude" / "seen"
    assert not stamp.exists()
    assert world.submit("claude", "brief") == 0
    assert stamp.read_text().strip()
