"""`board`: the human's commands.

These commands never write `state.json`. They write files the waker looks for
(DECISION.md, merged.json, rejections/, requests/), and the waker changes the phase.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import subprocess
import sys
from importlib import resources
from pathlib import Path

from . import delivery, records
from . import gitops as git
from .briefs import brief
from .model import AGENT_PHASES, Phase, iso, parse_iso, utcnow
from .protocol import outstanding, owed_kind
from .store import Board, atomic_write, with_front_matter

CONFIG_TEMPLATE = """\
repo = "{repo}"
main_branch = "{main}"
# Shell command `board merge` runs in the repo before it commits a merge. Empty skips it.
test_command = ""
tick_seconds = 20
# Consecutive ticks an agent must look idle before the waker nudges it.
idle_debounce_ticks = 2
# Automatic trips back to the implementer after a review asks for changes.
max_fix_loops = 1
# Optional command run for each new alert. The alert text is appended as one argument.
notify_command = ""

[timeouts_minutes]
proposals = 20
critiques = 20
implementing = 90
reviewing = 30
"""


class CliError(Exception):
    pass


def _board(args: argparse.Namespace) -> Board:
    root = args.board or os.environ.get("BOARD_ROOT")
    if not root:
        raise CliError("Pass --board <path> or set BOARD_ROOT.")
    board = Board(Path(root))
    if not board.config_path.is_file():
        raise CliError(f"No board at {board.root}. Run: board init --repo <path>")
    return board


def _text(args: argparse.Namespace, default: str | None = None) -> str:
    if getattr(args, "file", None):
        return Path(args.file).read_text()
    if not sys.stdin.isatty():
        text = sys.stdin.read()
        if text.strip() or default is None:
            return text
    if default is not None:
        return default
    raise CliError("Give the text with --file <path> or on standard input.")


def _slug(title: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", title.lower()).strip("-")[:40] or "task"


# ---- commands ----


def cmd_init(args: argparse.Namespace) -> None:
    repo = Path(args.repo).resolve()
    try:
        main = args.main or git.current_branch(repo)
    except git.GitError as error:
        raise CliError(f"{repo} is not a git repository: {error}") from error
    if not main:
        raise CliError(f"{repo} has a detached HEAD. Pass --main <branch>.")
    board = Board(Path(args.board) if args.board else repo.parent / ".board")
    worktrees = Path(args.worktrees).resolve() if args.worktrees else repo.parent / "wt"
    agents = [name.strip() for name in args.agents.split(",") if name.strip()]
    board.ensure_layout(agents)
    if not board.config_path.exists():
        text = CONFIG_TEMPLATE.format(repo=repo, main=main)
        for name in agents:
            text += f'\n[agents.{name}]\nworktree = "{worktrees / name}"\nherdr_name = "{name}"\n'
        atomic_write(board.config_path, text)
    for name, agent in board.cfg.agents.items():
        if not agent.worktree.exists():
            subprocess.run(
                ["git", "-C", str(repo), "worktree", "add", "--detach", str(agent.worktree), main],
                check=True,
                capture_output=True,
            )
        print(f"{name}: export BOARD_ROOT={board.root} BOARD_AGENT={name}  # in its pane")
    print(f"Board ready at {board.root}. Config: {board.config_path}")


def cmd_new(args: argparse.Namespace) -> None:
    board = _board(args)
    numbers = [0]
    for folder in (board.open_dir, board.active_dir, board.done_dir):
        if not folder.is_dir():
            continue
        for path in folder.iterdir():
            match = re.match(r"T(\d+)", path.name)
            if match:
                numbers.append(int(match.group(1)))
    task = f"T{max(numbers) + 1:03d}-{_slug(args.title)}"
    meta = {"title": args.title, "kind": "decision" if args.decision else "direct"}
    if args.assignee:
        if args.assignee not in board.cfg.agents:
            raise CliError(f"Unknown agent: {args.assignee}")
        meta["assignee"] = args.assignee
    body = _text(
        args, default="## Goal\n\n(write the goal)\n\n## Acceptance\n\n(how to tell it is done)\n"
    )
    body = records.intake(args, meta, body)
    path = board.open_dir / f"{task}.md"
    atomic_write(path, with_front_matter(meta, body))
    print(f"{task} created: {path}")


def cmd_status(args: argparse.Namespace) -> None:
    board = _board(args)
    cfg = board.cfg
    now = utcnow()
    print("ACTIVE")
    for task in board.active_tasks():
        state = board.load_state(task)
        age = int((now - parse_iso(state.phase_started)).total_seconds() // 60)
        if state.phase in AGENT_PHASES:
            waiting = ", ".join(outstanding(board, cfg, state)) or "the waker"
        elif state.phase is Phase.AWAITING_DECISION:
            waiting = f"you: board decide {task} --implementer <agent>"
        elif state.phase is Phase.AWAITING_MERGE:
            waiting = f"you: board merge {task}"
        elif state.phase is Phase.HELD:
            waiting = f"you: {state.held_reason}"
        else:
            waiting = "the waker"
        product = board.task_meta(task).get("product")
        if (product == "decision" and state.phase is Phase.AWAITING_DECISION) or (
            product == "document" and state.phase is Phase.AWAITING_MERGE
        ):
            waiting = f"you: board accept {task} " + (
                f"--sha {state.impl_sha}" if state.impl_sha else "--file <decision>"
            )
        owner = f" [{state.implementer}]" if state.implementer else ""
        print(f"  {task}  {state.kind}  {state.phase} r{state.rev}{owner}  {age}m  -> {waiting}")
        for agent in cfg.agents:
            if owed_kind(cfg, state, agent):
                marker = board.nudge_path(task, state.phase, state.rev, agent)
                sent = json.loads(marker.read_text())["state"] if marker.exists() else "none"
                staged = agent not in outstanding(board, cfg, state)
                print(
                    f"    {agent} send={sent} brief={delivery.retrieved(board, state, agent)}"
                    f" staged={staged}"
                )
        objections = records.disputed(board.task_dir(task))
        if objections:
            print("    Open objections", *objections)
    print("OPEN")
    for task in board.open_tasks():
        print(f"  {task}  {board.task_meta(task).get('kind', 'direct')}")
    alerts = board.alerts()
    print(f"ALERTS ({len(alerts)})")
    for path in alerts:
        print(f"  {path.stem}\n    {path.read_text().strip()}")


def cmd_decide(args: argparse.Namespace) -> None:
    board = _board(args)
    state = board.load_state(args.task)
    if board.task_meta(args.task).get("product") == "decision":
        raise CliError("Use board accept --file for a decision-only task")
    reopening = state.phase is Phase.HELD and state.held_from is Phase.IMPLEMENTING
    if state.phase is not Phase.AWAITING_DECISION and not reopening:
        raise CliError(f"{args.task} is in {state.phase}. It is not waiting for a decision.")
    if args.implementer not in board.cfg.agents:
        raise CliError(f"Unknown agent: {args.implementer}")
    if reopening and args.implementer != state.implementer:
        raise CliError(
            f"{state.implementer} already has the task branch. To change implementer, "
            f"cancel {args.task} and create a new task."
        )
    path = board.task_dir(args.task) / "DECISION.md"
    if path.exists():
        count = len(list(path.parent.glob("DECISION.v*.md"))) + 1
        os.replace(path, path.parent / f"DECISION.v{count}.md")
    atomic_write(path, with_front_matter({"implementer": args.implementer}, _text(args)))
    print(f"Decision recorded for {args.task}.")
    if reopening:
        print(f"Now run: board resume {args.task}")


def _write_merged(board: Board, task: str) -> None:
    cfg = board.cfg
    record = {"sha": git.tip(cfg.repo, cfg.main_branch), "at": iso(utcnow())}
    atomic_write(board.task_dir(task) / "merged.json", json.dumps(record) + "\n")
    print(f"{task} merged. The waker will archive it and sync the worktrees.")


def _mergeable(board: Board, task: str) -> str:
    state = board.load_state(task)
    if board.task_meta(task).get("product"):
        raise CliError("Use board accept for non-code products")
    if state.phase not in (Phase.AWAITING_MERGE, Phase.HELD) or not state.impl_sha:
        raise CliError(f"{task} is in {state.phase}. There is no implementation to merge.")
    return state.impl_sha


def cmd_merge(args: argparse.Namespace) -> None:
    board = _board(args)
    cfg = board.cfg
    sha = _mergeable(board, args.task)
    if git.is_ancestor(cfg.repo, sha, cfg.main_branch):
        _write_merged(board, args.task)
        return
    if git.current_branch(cfg.repo) != cfg.main_branch or git.tracked_changes(cfg.repo):
        raise CliError(f"{cfg.repo} must be on {cfg.main_branch} with no uncommitted changes.")
    if not git.merge_no_commit(cfg.repo, sha):
        raise CliError(
            f"Git could not merge cleanly. The merge was aborted. Either run "
            f"`board reject {args.task}` with a note asking for a rebase onto "
            f"{cfg.main_branch}, or merge by hand and run `board done {args.task}`."
        )
    if cfg.test_command:
        result = subprocess.run(cfg.test_command, shell=True, cwd=cfg.repo, check=False)
        if result.returncode != 0:
            git.abort_merge(cfg.repo)
            raise CliError(
                f"`{cfg.test_command}` failed on the merged tree. The merge was aborted. "
                f"Run `board reject {args.task}` with the failure."
            )
    if git.merge_in_progress(cfg.repo):
        title = board.task_meta(args.task).get("title", "")
        git.commit_merge(cfg.repo, f"Merge {args.task}: {title}".rstrip(": "))
    _write_merged(board, args.task)


def cmd_done(args: argparse.Namespace) -> None:
    board = _board(args)
    cfg = board.cfg
    sha = _mergeable(board, args.task)
    if not args.force and not git.is_ancestor(cfg.repo, sha, cfg.main_branch):
        raise CliError(
            f"{sha[:10]} is not in {cfg.main_branch}. Merge it first, or pass --force if "
            f"you merged it another way (for example a squash)."
        )
    _write_merged(board, args.task)


def cmd_reject(args: argparse.Namespace) -> None:
    board = _board(args)
    state = board.load_state(args.task)
    if state.phase is not Phase.AWAITING_MERGE:
        raise CliError(
            f"{args.task} is in {state.phase}. Only a task awaiting merge can be rejected."
        )
    atomic_write(board.task_dir(args.task) / "rejections" / f"r{state.rev}.md", _text(args))
    board.request(args.task, "reject")
    print(f"{args.task} goes back to {state.implementer} on the waker's next tick.")


def cmd_request(args: argparse.Namespace) -> None:
    board = _board(args)
    board.load_state(args.task)
    payload = {"agent": args.agent} if getattr(args, "agent", None) else {}
    if args.command == "cancel" and args.abandon:
        payload["reason"] = args.abandon
    if args.command == "retry" and args.agent and args.agent not in board.cfg.agents:
        raise CliError("Unknown retry seat")
    board.request(args.task, args.command, payload)
    print(f"{args.command} requested for {args.task}. It applies on the waker's next tick.")
    if args.command == "cancel":
        print("A cancelled task keeps its branch. Delete it with `git branch -D` if unwanted.")


def cmd_ack(args: argparse.Namespace) -> None:
    board = _board(args)
    if not args.key and not args.all:
        raise CliError("Name an alert key or pass --all.")
    print(f"Acknowledged {board.ack(None if args.all else args.key)} alert(s).")


def cmd_brief(args: argparse.Namespace) -> None:
    board = _board(args)
    print(brief(board, board.cfg, args.agent), end="")


def cmd_protocol(_: argparse.Namespace) -> None:
    text = resources.files("frontier_council").joinpath("templates/AGENTS.board.md").read_text()
    print(text, end="")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="board", description="Run the peer agent board.")
    parser.add_argument("--board", help="board directory (default: $BOARD_ROOT)")
    commands = parser.add_subparsers(dest="command", required=True)

    sub = commands.add_parser("init", help="create the board, its config and the worktrees")
    sub.add_argument("--repo", required=True)
    sub.add_argument("--agents", default="claude,codex,agy")
    sub.add_argument("--worktrees")
    sub.add_argument("--main")
    sub.set_defaults(run=cmd_init)

    sub = commands.add_parser("new", help="add a task to the open queue")
    sub.add_argument("title")
    sub.add_argument("--decision", action="store_true", help="run proposals and critiques first")
    sub.add_argument("--assignee")
    sub.add_argument("--file")
    products = sub.add_mutually_exclusive_group()
    products.add_argument("--decision-only", action="store_true")
    products.add_argument("--document")
    sub.add_argument("--mandate")
    sub.add_argument("--evidence", action="append", default=[])
    sub.add_argument("--inspected", action="store_true")
    sub.set_defaults(run=cmd_new)

    sub = commands.add_parser("journal", help="record operator observations")
    sub.add_argument("task")
    sub.add_argument("category", choices=["incident", "usage"])
    sub.add_argument("--file", required=True)
    commands.add_parser("history", help="print archive index as JSON lines")
    sub = commands.add_parser("accept", help="archive a document or decision")
    sub.add_argument("task")
    for name in ("by", "recorder", "verification"):
        sub.add_argument("--" + name, required=True)
    sub.add_argument("--with-dissent", action="store_true")
    item = sub.add_mutually_exclusive_group(required=True)
    item.add_argument("--sha")
    item.add_argument("--file")
    for action in ("objection", "resolve"):
        sub = commands.add_parser(action)
        sub.add_argument("task")
        sub.add_argument("id")
        if action == "objection":
            for name in ("source", "quote", "test"):
                sub.add_argument("--" + name, required=True)
        else:
            sub.add_argument("--outcome", required=True)
            sub.add_argument(
                "--position", choices=["resolved", "could-accept", "disputed"], required=True
            )

    commands.add_parser("status", help="show tasks, who each waits on, and alerts").set_defaults(
        run=cmd_status
    )

    sub = commands.add_parser("decide", help="record your decision and name the implementer")
    sub.add_argument("task")
    sub.add_argument("--implementer", required=True)
    sub.add_argument("--file")
    sub.set_defaults(run=cmd_decide)

    sub = commands.add_parser("merge", help="merge into main, run the tests, mark done")
    sub.add_argument("task")
    sub.set_defaults(run=cmd_merge)

    sub = commands.add_parser("done", help="mark done after you merged by hand")
    sub.add_argument("task")
    sub.add_argument("--force", action="store_true")
    sub.set_defaults(run=cmd_done)

    sub = commands.add_parser("reject", help="send a task awaiting merge back with notes")
    sub.add_argument("task")
    sub.add_argument("--file")
    sub.set_defaults(run=cmd_reject)

    sub = commands.add_parser("retry", help="let the waker nudge again for the current phase")
    sub.add_argument("task")
    sub.add_argument("agent", nargs="?")
    sub.set_defaults(run=cmd_request)

    for name, text in (("resume", "continue a held task"), ("cancel", "stop a task")):
        sub = commands.add_parser(name, help=text)
        sub.add_argument("task")
        if name == "cancel":
            sub.add_argument("--abandon", metavar="REASON")
        sub.set_defaults(run=cmd_request)

    sub = commands.add_parser("ack", help="acknowledge alerts")
    sub.add_argument("key", nargs="?")
    sub.add_argument("--all", action="store_true")
    sub.set_defaults(run=cmd_ack)

    sub = commands.add_parser("brief", help="show what an agent would see")
    sub.add_argument("agent")
    sub.set_defaults(run=cmd_brief)

    commands.add_parser("protocol", help="print the rules to add to AGENTS.md").set_defaults(
        run=cmd_protocol
    )

    args = parser.parse_args(argv)
    try:
        if args.command == "journal":
            records.journal(_board(args), args)
            return 0
        if args.command == "history":
            records.history(_board(args))
        elif args.command in (
            "accept",
            "objection",
            "resolve",
            "cancel",
            "retry",
            "resume",
            "reject",
            "decide",
        ):
            board = _board(args)
            with board.transaction():
                if args.command == "accept":
                    records.accept(board, args)
                elif args.command in ("objection", "resolve"):
                    records.record(board, args)
                elif (board.task_dir(args.task) / "accepted.json").exists():
                    raise CliError("Acceptance already recorded")
                else:
                    args.run(args)
        else:
            args.run(args)
    except (CliError, git.GitError, OSError, ValueError) as error:
        print(f"board: {error}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
