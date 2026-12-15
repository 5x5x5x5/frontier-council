"""The waker entry point and the Herdr CLI adapter, against a stand-in `herdr` binary."""

from __future__ import annotations

import fcntl
from pathlib import Path

import pytest
from conftest import World

from frontier_council import waker
from frontier_council.herdr import HerdrBlocked, HerdrCli, HerdrError

FAKE = str(Path(__file__).parent / "fake_herdr.py")


@pytest.fixture
def herdr_home(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    home = tmp_path / "fake-herdr"
    home.mkdir()
    monkeypatch.setenv("FAKE_HERDR_DIR", str(home))
    return home


def test_adapter_reads_state_and_sends_prompts(herdr_home: Path) -> None:
    herdr = HerdrCli(FAKE)
    assert herdr.state("claude") == "idle"
    (herdr_home / "state-claude").write_text("working\n")
    assert herdr.state("claude") == "working"

    herdr.prompt("codex", "[board] hello")
    assert (herdr_home / "prompts.log").read_text() == "codex\t[board] hello\n"

    (herdr_home / "state-agy").write_text("blocked\n")
    with pytest.raises(HerdrBlocked):
        herdr.prompt("agy", "[board] hello")


def test_adapter_treats_an_exited_agent_as_unknown(herdr_home: Path) -> None:
    (herdr_home / "state-claude").write_text("gone\n")
    herdr = HerdrCli(FAKE)
    assert herdr.state("claude") == "unknown"
    with pytest.raises(HerdrError) as raised:
        herdr.prompt("claude", "[board] hello")
    assert not isinstance(raised.value, HerdrBlocked)


def test_adapter_reports_unknown_when_herdr_is_missing() -> None:
    assert HerdrCli("/nonexistent/herdr").state("claude") == "unknown"


def test_waker_runs_ticks_end_to_end(world: World, herdr_home: Path) -> None:
    task = world.new_task("add a file")
    for _ in range(4):
        assert waker.main(["--once", "--herdr-bin", FAKE]) == 0
    lines = (herdr_home / "prompts.log").read_text().splitlines()
    assert lines == [f"claude\t[board] {task}: your impl is due. Run: board-submit brief"]


def test_only_one_waker_per_board(world: World, herdr_home: Path) -> None:
    world.board.waker_dir.mkdir(parents=True, exist_ok=True)
    with (world.board.waker_dir / "lock").open("w") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        assert waker.main(["--once", "--herdr-bin", FAKE]) == 1
