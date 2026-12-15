import json

from conftest import IMPL, REVIEW_CHANGES, REVIEW_OK, World

from frontier_council import delivery
from frontier_council.model import Phase


def product(world: World, *args: str) -> str:
    mandate = dict.fromkeys(
        [
            "requester",
            "request",
            "interpretation",
            "audience",
            "question",
            "evidence",
            "framer",
            "authority",
            "authorization",
        ],
        "editor",
    )
    assert (
        world.human(
            "new", "report", *args, "--mandate", world._file(json.dumps(mandate)), text="goal"
        )
        == 0
    )
    return world.board.open_tasks()[0]


AUTH = ["--by", "editor", "--recorder", "operator", "--verification", "checked source"]


def test_direct_document(world: World):
    task = product(world, "--document", "work.txt")
    world.tick(3)
    sha = world.commit("claude")
    assert world.submit("claude", "impl", task, text=IMPL) == 0
    world.tick()
    assert world.human("merge", task) == 1
    assert world.human("done", task, "--force") == 1
    assert world.human("accept", task, *AUTH, "--sha", "wrong") == 1
    args = ["accept", task, *AUTH, "--sha", sha]
    assert world.human(*args) == world.human(*args) == 0
    world.tick(2)
    assert world.human(*args) == 0
    record = json.loads((world.board.done_dir / task / "accepted.json").read_text())
    assert record["text"] == "work\n"
    assert record["signers"] == ["claude"]
    assert not (world.repo / "work.txt").exists()


def test_review_must_match_version(world: World):
    task = product(world, "--decision", "--document", "work.txt")
    world.to_awaiting_decision(task)
    world.human("decide", task, "--implementer", "codex", text="write it")
    world.tick(3)
    sha = world.commit("codex")
    world.submit("codex", "impl", task, text=IMPL)
    world.tick(2)
    for seat in ["claude", "agy"]:
        world.submit(seat, "review", task, "--verdict", "approve", text=REVIEW_OK)
    world.tick()
    assert world.state(task).phase is Phase.AWAITING_MERGE
    path = world.board.task_dir(task) / "reviews/r1-agy.md"
    original = path.read_text()
    path.write_text(original.replace(sha, "other"))
    assert world.human("accept", task, *AUTH, "--sha", sha) == 1
    path.write_text(original)
    assert world.human("accept", task, *AUTH, "--sha", sha) == 0


def test_decision_dissent(world: World, capsys):
    task = product(world, "--decision-only")
    world.to_awaiting_decision(task)
    assert world.human("decide", task, "--implementer", "codex", text="no") == 1
    assert (
        world.human(
            "objection",
            task,
            "O1",
            "--source",
            "critiques/agy.md",
            "--quote",
            "Preference",
            "--test",
            "check source",
        )
        == 0
    )
    assert (
        world.human("resolve", task, "O1", "--outcome", "ambiguous", "--position", "could-accept")
        == 0
    )
    assert world.human("accept", task, *AUTH, text="A") == 1
    args = ["accept", task, *AUTH, "--with-dissent"]
    assert world.human(*args, text="A") == 0
    assert world.human(*args, text="B") == 1
    world.tick(2)
    capsys.readouterr()
    world.human("history")
    assert json.loads(capsys.readouterr().out)["outcome"] == "closed_with_dissent"


def test_inspection(world: World):
    source = world._file("original")
    assert world.human("new", "test", "--evidence", source, text="goal") == 1
    task = product(world, "--decision-only", "--evidence", source, "--inspected")
    assert "original" in (world.board.open_dir / f"{task}.md").read_text()


def test_permission_after_send(world: World):
    task = world.new_task("prompt")
    world.tick(3)
    assert len(world.nudges()) == 1
    world.herdr.states["claude"] = "blocked"
    world.tick()
    assert any(key.endswith("blocked") for key in world.alert_keys())
    world.human("ack", "--all")
    world.tick(2)
    assert not world.alert_keys()
    world.herdr.states["claude"] = "working"
    world.tick()
    world.herdr.states["claude"] = "blocked"
    world.tick()
    assert len(world.alert_keys()) == len(world.nudges()) == 1
    assert world.state(task).phase is Phase.IMPLEMENTING


def test_launch_receipts(world: World):
    task = world.new_task("receipt")
    world.tick(3)
    state = world.state(task)
    world.human("brief", "claude")
    assert delivery.retrieved(world.board, state, "claude") == "unconfirmed"
    assert world.submit("claude", "brief") == 0
    assert delivery.retrieved(world.board, state, "claude") != "unconfirmed"
    (world.board.staging_dir / "claude/generation").write_text("new")
    assert delivery.retrieved(world.board, state, "claude") == "stale"
    assert world.submit("claude", "brief") == 3
    world.tick(3)
    assert len(world.nudges()) == 1
    world.human("retry", task, "claude")
    world.tick(2)
    assert len(world.nudges()) == 2


def test_abandon_and_operator_notes(world: World, capsys):
    task = world.new_task("retired")
    world.tick(3)
    assert world.human("cancel", task, "--abandon", "superseded") == 0
    world.tick()
    note = dict.fromkeys(["symptom", "source", "remedy", "result", "uncertainty"], "observed")
    assert world.human("journal", task, "incident", text=json.dumps(note)) == 0
    assert world.human("journal", task, "usage", text=json.dumps(note)) == 1
    capsys.readouterr()
    world.human("history")
    row = json.loads(capsys.readouterr().out)
    assert row["outcome"] == "abandoned"
    assert "observed" not in str(row)


def test_changed_inputs_stop_brief(world: World):
    task = product(world, "--decision-only")
    world.tick(3)
    path = world.board.task_dir(task) / "task.md"
    path.write_text(path.read_text() + "spoiler")
    assert world.submit("claude", "brief") == 3
    assert delivery.retrieved(world.board, world.state(task), "claude") == "unconfirmed"


def test_document_after_hold(world: World):
    task = product(world, "--decision", "--document", "work.txt")
    world.to_reviewing(task)
    for revision in (1, 2, 3):
        if revision > 1:
            world.commit("codex", content=f"draft {revision}\n")
            assert world.submit("codex", "impl", task, text=IMPL) == 0
            world.tick(2)
        for seat in ("agy", "claude"):
            verdict = "changes" if revision < 3 else "approve"
            review = REVIEW_CHANGES if revision < 3 else REVIEW_OK
            assert world.submit(seat, "review", task, "--verdict", verdict, text=review) == 0
        world.tick(2)
        if revision == 2:
            assert world.state(task).phase is Phase.HELD
            assert (
                world.human(
                    "objection",
                    task,
                    "A",
                    "--source",
                    "reviews/r2-agy.md",
                    "--quote",
                    "Required changes",
                    "--test",
                    "read source",
                )
                == 0
            )
            assert world.human("resume", task) == 0
            world.tick(2)
    assert world.state(task).rev == 3
    args = ["accept", task, *AUTH, "--sha", world.state(task).impl_sha]
    assert world.human(*args) == 1
    assert (
        world.human("resolve", task, "A", "--outcome", "source checked", "--position", "resolved")
        == 0
    )
    assert world.human(*args) == 0
    assert world.human("cancel", task) == 1
    world.tick()
    record = json.loads((world.board.done_dir / task / "accepted.json").read_text())
    assert record["text"] == "draft 3\n" and len(record["signers"]) == 3
    assert "objections/A/0000.json" in record["references"]
