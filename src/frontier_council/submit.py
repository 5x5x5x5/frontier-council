"""`board-submit`: the only way an agent writes to the board.

It checks that the artifact is expected from this agent in the current phase, checks its
content, and writes it atomically to the agent's private staging directory. The waker
reveals staged files to the other agents once the whole round is in.

It writes nowhere else. An agent's sandbox needs write access to
`$BOARD_ROOT/staging/$BOARD_AGENT/` and read access to the rest of the board.

Exit codes: 0 accepted, 2 usage error, 3 not expected now, 4 content rejected,
5 the worktree is not in the required git state.
"""

from __future__ import annotations

import argparse
import os
import sys
from pathlib import Path

from . import gitops as git
from .briefs import brief
from .delivery import launch
from .model import Config, TaskState, iso, utcnow
from .protocol import (
    allows_reopen,
    missing_sections,
    owed_kind,
    required_sections,
    staged_name,
)
from .records import verify_inputs
from .store import Board, atomic_write, with_front_matter

STOP = "Stop here. The board will nudge you when there is more to do."


class SubmitError(Exception):
    def __init__(self, code: int, message: str) -> None:
        super().__init__(message)
        self.code = code


def _body(args: argparse.Namespace) -> str:
    if args.file and args.file != "-":
        path = Path(args.file)
        if not path.is_file():
            raise SubmitError(2, f"No such file: {path}")
        text = path.read_text()
    elif not sys.stdin.isatty():
        text = sys.stdin.read()
    else:
        raise SubmitError(2, "Give the content with --file <path> or on standard input.")
    if not text.strip():
        raise SubmitError(4, "The file is empty.")
    if text.startswith("---\n"):
        raise SubmitError(4, "Remove the front matter. board-submit adds its own header.")
    return text


def _state(board: Board, task: str) -> TaskState:
    if not board.state_path(task).is_file():
        raise SubmitError(3, f"{task} is not an active task. Run: board-submit brief")
    return board.load_state(task)


def _impl_header(cfg: Config, state: TaskState, agent: str) -> dict[str, str]:
    worktree = cfg.agents[agent].worktree
    try:
        branch = git.current_branch(worktree)
        if branch != state.branch:
            raise SubmitError(
                5, f"{worktree} is on {branch or 'a detached HEAD'}, not {state.branch}."
            )
        dirty = git.status(worktree)
        if dirty:
            raise SubmitError(5, f"Commit your work first. Uncommitted changes:\n{dirty}")
        sha = git.head(worktree)
        if git.ahead_count(worktree, cfg.main_branch, sha) < 1:
            raise SubmitError(
                5,
                f"{state.branch} has no commits beyond {cfg.main_branch}. If the task needs "
                f'no change, run: board-submit blocked {state.task} --reason "<why>"',
            )
        if state.rev > 1 and sha == state.impl_sha:
            raise SubmitError(
                5, "No new commit since the last revision. Address the requested changes."
            )
    except git.GitError as error:
        raise SubmitError(5, str(error)) from error
    return {"sha": sha, "branch": state.branch}


def _submit(board: Board, agent: str, args: argparse.Namespace) -> str:
    cfg = board.cfg
    kind: str = args.command
    state = _state(board, args.task)
    verify_inputs(board, state.task)
    expected = owed_kind(cfg, state, agent)
    reopening = kind == "reopen" and expected == "impl" and allows_reopen(state)
    if kind != expected and not reopening:
        raise SubmitError(
            3,
            f"{state.task} is in phase {state.phase}. It does not expect a {kind} from "
            f"{agent} now. Run: board-submit brief",
        )
    text = _body(args)
    verdict = getattr(args, "verdict", None)
    peers = [name for name in cfg.agents if name != agent]
    missing = missing_sections(text, required_sections(kind, peers=peers, verdict=verdict))
    if missing:
        wanted = ", ".join(f"`## {name}`" for name in missing)
        raise SubmitError(4, f"Missing or empty sections: {wanted}. Fix the file and resubmit.")
    header = {"task": state.task, "agent": agent, "kind": kind, "rev": str(state.rev)}
    if kind == "impl":
        header |= _impl_header(cfg, state, agent)
    if kind == "review":
        header |= {"verdict": str(verdict), "sha": state.impl_sha or ""}
    target = board.staged(agent, state.task, staged_name(kind, state.rev))
    atomic_write(target, with_front_matter(header, text))
    return f"Accepted: {kind} for {state.task}. {STOP}"


def _blocked(board: Board, agent: str, args: argparse.Namespace) -> str:
    state = _state(board, args.task)
    stamp = utcnow().strftime("%Y%m%dT%H%M%S")
    target = board.staged(agent, state.task, f"blocked-{stamp}.md")
    atomic_write(target, f"{agent} cannot proceed on {state.task} ({state.phase}): {args.reason}\n")
    return f"Recorded. The human will be alerted. {STOP}"


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="board-submit", description="Submit work to the board. Run `brief` first."
    )
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("brief", help="show what the board expects from you now")
    for kind in ("proposal", "critique", "impl", "reopen"):
        sub = commands.add_parser(kind)
        sub.add_argument("task")
        sub.add_argument("--file")
    review = commands.add_parser("review")
    review.add_argument("task")
    review.add_argument("--verdict", choices=("approve", "changes"), required=True)
    review.add_argument("--file")
    blocked = commands.add_parser("blocked", help="tell the human you cannot proceed")
    blocked.add_argument("task")
    blocked.add_argument("--reason", required=True)
    args = parser.parse_args(argv)

    root = os.environ.get("BOARD_ROOT")
    agent = os.environ.get("BOARD_AGENT")
    try:
        if not root or not agent:
            raise SubmitError(3, "BOARD_ROOT and BOARD_AGENT must be set in this shell.")
        board = Board(Path(root))
        if agent not in board.cfg.agents:
            raise SubmitError(3, f"BOARD_AGENT={agent} is not an agent in {board.config_path}.")
        if os.getenv("BOARD_GENERATION", "legacy") != launch(board, agent):
            raise SubmitError(3, "Stale launch. Check the active pane before retrying.")
        if args.command == "brief":
            print(brief(board, board.cfg, agent, receipt=True), end="")
            # Proof for the launch script that this agent can run board-submit and write
            # to its staging folder without a permission dialog.
            atomic_write(board.staging_dir / agent / "seen", iso(utcnow()) + "\n")
        elif args.command == "blocked":
            print(_blocked(board, agent, args))
        else:
            print(_submit(board, agent, args))
    except ValueError as error:
        print(f"board-submit: {error}", file=sys.stderr)
        return 3
    except SubmitError as error:
        print(f"board-submit: {error}", file=sys.stderr)
        return error.code
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
