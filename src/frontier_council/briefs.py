"""The text an agent reads when it runs `board-submit brief`.

A nudge is one short line. The brief carries everything else, built from the board, so an
agent with a cleared or compacted session can pick up its work from this output alone.
"""

from __future__ import annotations

from .delivery import acknowledge
from .model import Config, Kind, TaskState
from .protocol import outstanding, required_sections
from .records import verify_inputs
from .store import Board

NOTHING = "Nothing is assigned to you. Stop and wait for the next nudge.\n"

CHANGES_RULE = (
    "- Use the verdict `changes` only for a correctness bug, a broken interface or "
    "contract, a security or data-loss risk, or code that cannot be tested. Put anything "
    "else in the review as a note and use the verdict `approve`."
)
READ_ONLY_RULE = (
    "- Do not change any file in the repository. Reading files and running read-only "
    "commands is fine."
)


def brief(board: Board, cfg: Config, agent: str, *, receipt: bool = False) -> str:
    parts: list[str] = []
    for task in board.active_tasks():
        state = board.load_state(task)
        kind = outstanding(board, cfg, state).get(agent)
        if kind:
            verify_inputs(board, task)
            parts.append(_one(board, cfg, state, agent, kind))
            if receipt:
                acknowledge(board, state, agent)
    return "\n\n".join(parts) if parts else NOTHING


def _sections(names: list[str]) -> str:
    return "\n".join(f"## {name}" for name in names)


def _one(board: Board, cfg: Config, state: TaskState, agent: str, kind: str) -> str:
    task = state.task
    folder = board.task_dir(task)
    peers = [name for name in cfg.agents if name != agent]
    submit = f"board-submit {kind} {task} --file <draft>"
    if kind == "proposal":
        title = "write a proposal"
        read = [f"{folder}/task.md"]
        rules = [
            "- Work alone. The other agents are writing their own proposals. Do not look for them.",
            READ_ONLY_RULE + " Run experiments in a scratch directory outside the repository.",
            "- Support each claim with evidence: a file path, a command and its output, or "
            "a small experiment.",
        ]
        sections = required_sections("proposal")
    elif kind == "critique":
        title = "critique the other proposals"
        read = [f"{folder}/task.md", f"{folder}/proposals/ (every file, yours included)"]
        rules = [
            READ_ONLY_RULE,
            "- For each other agent, give your strongest objection to its proposal and say "
            "what evidence would change your mind.",
            "- Under Preference, name the proposal you now prefer. If it is not your own, "
            "say what changed your mind. Agreement without a reason does not count.",
        ]
        sections = required_sections("critique", peers=peers)
    elif kind == "impl":
        worktree = cfg.agents[agent].worktree
        read = [f"{folder}/task.md"]
        rules = [
            f"- Work in {worktree}, which is on branch {state.branch}. Commit all your work "
            "there. Do not switch branches, merge or push. Rebase onto main only when a "
            "rejection note asks for it.",
            "- Run the project's checks. Record each command and its result.",
        ]
        if state.kind is Kind.DECISION:
            title = "implement the decision"
            read.append(f"{folder}/DECISION.md")
            rules.insert(
                1,
                "- Build what DECISION.md says. If it cannot be built as written, do not "
                f"improvise. Run `board-submit reopen {task} --file <draft>` with the "
                "sections `## Problem` and `## Evidence`.",
            )
        else:
            title = "do the task"
        if state.rev > 1:
            title += f" (revision {state.rev}: changes were requested)"
            previous = state.rev - 1
            read.append(f"{folder}/reviews/r{previous}-*.md (if present)")
            read.append(f"{folder}/rejections/r{previous}.md (if present)")
            rules.append("- Address each required change with new commits on the same branch.")
        sections = required_sections("impl")
    elif kind == "review":
        title = f"review the implementation (revision {state.rev})"
        scratch = board.drafts_dir(agent) / f"review-{task}-r{state.rev}"
        read = [
            f"{folder}/task.md",
            f"{folder}/DECISION.md",
            f"{folder}/impl/r{state.rev}.md",
            f"{folder}/diff-r{state.rev}.patch (commit {state.impl_sha})",
        ]
        rules = [
            READ_ONLY_RULE,
            "- To run the code, export that commit into a scratch folder: "
            f"`mkdir -p {scratch} && git -C {cfg.repo} archive {state.impl_sha} | "
            f"tar -x -C {scratch}`. Run the checks there.",
            "- Compliance: does the change do what DECISION.md says?",
            "- Correctness: does it work? Run the checks yourself.",
            CHANGES_RULE,
        ]
        rules.append(
            "- With the verdict `changes`, add a section `## Required changes` that lists each one."
        )
        sections = required_sections("review")
        submit = f"board-submit review {task} --verdict approve|changes --file <draft>"
    else:
        raise ValueError(kind)
    if kind in ("proposal", "critique"):
        rules.append("- Report exposed answers or spoilers with board-submit blocked.")
    if board.task_meta(task).get("product") == "document":
        rules.append("- Check the document against the mandate. What would change your mind?")
        if kind == "review":
            rules.remove(CHANGES_RULE)
            rules.append(
                "- Request changes for unsupported claims or unmet requirements. Cite checks."
            )
    if kind in ("impl", "review") and (folder / "objections").exists():
        read.append(f"{folder}/objections/ (address each test and any unresolved disagreement)")
    lines = [
        f"TASK {task}: {title}",
        "",
        "Read:",
        *[f"- {item}" for item in read],
        "",
        "Rules for this step:",
        *rules,
        "",
        "Your file needs these sections, each with content:",
        _sections(sections),
        "",
        f"Write your draft under {board.drafts_dir(agent)}, never inside the repository.",
        f"Submit with: {submit}",
        "If the command reports a problem, fix the draft and submit again.",
        "After it succeeds, stop. Do not wait, poll or start other work.",
        f'If you cannot proceed, run: board-submit blocked {task} --reason "<why>"',
    ]
    return "\n".join(lines) + "\n"
