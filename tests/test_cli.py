"""The human's commands."""

from __future__ import annotations

import pytest
from conftest import IMPL, World

from frontier_council import cli


def test_status_shows_who_each_task_waits_on(
    world: World, capsys: pytest.CaptureFixture[str]
) -> None:
    direct = world.new_task("add a file")
    queued = world.new_task("choose a design", decision=True)
    world.tick(3)
    capsys.readouterr()
    assert world.human("status") == 0
    text = capsys.readouterr().out
    assert f"{direct}  direct  implementing r1 [claude]" in text and "-> claude" in text
    assert f"{queued}  decision" in text

    world.commit("claude")
    assert world.submit("claude", "impl", direct, text=IMPL) == 0
    world.tick()
    capsys.readouterr()
    assert world.human("status") == 0
    text = capsys.readouterr().out
    assert f"you: board merge {direct}" in text
    assert "ALERTS (1)" in text


def test_task_numbers_keep_rising_after_tasks_finish(world: World) -> None:
    first = world.new_task("one")
    world.tick(3)
    assert world.human("cancel", first) == 0
    world.tick()
    assert world.new_task("two").startswith("T002-")


def test_init_keeps_an_existing_config(world: World) -> None:
    config = world.board.config_path
    config.write_text(config.read_text().replace("tick_seconds = 20", "tick_seconds = 7"))
    assert cli.main(["init", "--repo", str(world.repo)]) == 0
    assert "tick_seconds = 7" in config.read_text()


def test_protocol_prints_the_agent_rules(capsys: pytest.CaptureFixture[str]) -> None:
    assert cli.main(["protocol"]) == 0
    assert "board-submit brief" in capsys.readouterr().out


def test_commands_refuse_the_wrong_phase(world: World) -> None:
    task = world.new_task("add a file")
    world.tick(3)
    assert world.human("merge", task) == 1
    assert world.human("reject", task, text="no\n") == 1
    assert world.human("decide", task, "--implementer", "codex", text="x\n") == 1
