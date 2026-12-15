"""The waker's logic. One call to `Engine.tick()` reads the board and does what is due.

Rules this module keeps:
- `state.json` is the only record of a task's phase, and only this module writes it.
- A phase ends when the required files exist. An idle pane never ends a phase.
- Every step is safe to repeat. A crash between a side effect and the state write leads
  to the same step running again after restart, with the same result.
- Each (task, phase, revision, agent) gets at most one nudge unless the human asks for a
  retry.
- The waker reports worktree problems. It never resets or deletes an agent's work.
"""

from __future__ import annotations

import json
import os
from collections.abc import Callable
from datetime import datetime, timedelta
from pathlib import Path

from . import delivery
from . import gitops as git
from .herdr import READY, Herdr, HerdrBlocked, HerdrError
from .model import (
    AGENT_PHASES,
    TERMINAL_PHASES,
    Kind,
    Phase,
    TaskState,
    iso,
    parse_iso,
    utcnow,
)
from .protocol import outstanding, reviewers, staged_name
from .store import Board, atomic_write, split_front_matter

MAX_STEPS_PER_TICK = 8
# Consecutive ticks without a state from Herdr before the waker says an agent is missing.
MISSING_TICKS = 3


class Engine:
    def __init__(self, board: Board, herdr: Herdr, now: Callable[[], datetime] = utcnow) -> None:
        self.board = board
        self.cfg = board.cfg
        self.herdr = herdr
        self.now = now
        # Consecutive ticks each owing agent has looked idle. Kept on disk so that a
        # restarted waker, or one run with --once, still reaches the debounce count.
        self._idle_path = board.waker_dir / "idle.json"
        self.idle_ticks: dict[str, int] = (
            json.loads(self._idle_path.read_text()) if self._idle_path.is_file() else {}
        )
        # Consecutive ticks Herdr showed no state for each owing agent, and when that began.
        # shortcut: in memory only, so a restarted waker counts again from zero. Save it
        # beside idle.json if the waker is ever run with --once on a schedule.
        self.missing: dict[str, tuple[int, str]] = {}

    # ---- one tick ----

    def tick(self) -> None:
        self._advance_all()
        self._sync_idle_worktrees()
        self._schedule()
        self._advance_all()
        states = [self.board.load_state(task) for task in self.board.active_tasks()]
        ready = self._poll_agents(states)
        for state in states:
            self._relay_blocked_notes(state)
            self._nudge(state, ready)
            self._check_timeout(state)
        self._guard_worktrees()

    def _advance_all(self) -> None:
        with self.board.transaction():
            self._advance_locked()

    def _advance_locked(self) -> None:
        for task in self.board.active_tasks():
            state = self.board.load_state(task)
            self._repair(state)
            if (self._dir(state) / "accepted.json").exists() and state.phase in (
                Phase.AWAITING_MERGE,
                Phase.AWAITING_DECISION,
            ):
                self.board.ack(f"{task}-ready-for-decision")
                self.board.ack(self._merge_key(state))
                self._enter(state, Phase.DONE)
            else:
                self._apply_requests(state)
            for _ in range(MAX_STEPS_PER_TICK):
                before = (state.phase, state.rev, state.prepared)
                if not self._step(state):
                    break
                if (state.phase, state.rev, state.prepared) == before:
                    break

    # ---- helpers ----

    def _main_tip(self) -> str:
        return git.tip(self.cfg.repo, self.cfg.main_branch)

    def _dir(self, state: TaskState) -> Path:
        return self.board.task_dir(state.task)

    def _enter(self, state: TaskState, phase: Phase) -> None:
        state.phase = phase
        state.phase_started = iso(self.now())
        self.board.save_state(state)
        self.board.log("phase", task=state.task, phase=phase, rev=state.rev)

    def _hold(self, state: TaskState, reason: str) -> None:
        state.held_from = state.phase
        state.held_reason = reason
        self._enter(state, Phase.HELD)

    def _merge_key(self, state: TaskState) -> str:
        return f"{state.task}-ready-to-merge-r{state.rev}"

    def _held_key(self, state: TaskState) -> str:
        stamp = parse_iso(state.phase_started).strftime("%Y%m%dT%H%M%S")
        return f"{state.task}-held-r{state.rev}-{state.held_from}-{stamp}"

    def _held_text(self, state: TaskState) -> str:
        task, folder = state.task, self._dir(state)
        head = f"{task} is held: {state.held_reason}."
        if state.held_from is Phase.REVIEWING:
            return (
                f"{head} Read {folder}/reviews/. `board resume {task}` gives the "
                f"implementer one more round. `board merge {task}` accepts the work as it "
                f"is. `board cancel {task}` stops it."
            )
        return (
            f"{head} Read {folder}/reopen-r{state.rev}.md. Revise the decision with "
            f"`board decide {task} --implementer {state.implementer}`, then run "
            f"`board resume {task}`. Or run `board cancel {task}`."
        )

    def _repair(self, state: TaskState) -> None:
        """Finish an activation that a crash cut short: move the task file into place."""
        source = self.board.open_dir / f"{state.task}.md"
        target = self._dir(state) / "task.md"
        if source.is_file() and not target.exists():
            os.replace(source, target)

    def _implementing(self) -> dict[str, TaskState]:
        """Agents whose worktree is checked out on a task branch, mapped to that task."""
        result: dict[str, TaskState] = {}
        for task in self.board.active_tasks():
            state = self.board.load_state(task)
            if state.implementer and state.prepared and state.phase not in TERMINAL_PHASES:
                result[state.implementer] = state
        return result

    def _idle_problem(self, worktree: Path) -> str | None:
        """Why a worktree that should be untouched is not, or None if it is fine."""
        try:
            if git.status(worktree):
                return "dirty"
            if git.current_branch(worktree) is not None:
                return "on-a-branch"
            if not git.is_ancestor(worktree, git.head(worktree), self._main_tip()):
                return "diverged-from-main"
        except git.GitError:
            return "git-error"
        return None

    # ---- requests written by the human CLI ----

    def _apply_requests(self, state: TaskState) -> None:
        folder = self._dir(state) / "requests"
        if not folder.is_dir():
            return
        for path in sorted(folder.glob("*.json")):
            payload = json.loads(path.read_text() or "{}")
            name = path.stem
            if name == "cancel" and state.phase not in TERMINAL_PHASES:
                self.board.ack(f"{state.task}-ready-for-decision")
                self.board.ack(self._merge_key(state))
                if state.phase is Phase.HELD:
                    self.board.ack(self._held_key(state))
                atomic_write(
                    self._dir(state) / "cancelled.json",
                    json.dumps(
                        {
                            "outcome": "abandoned" if payload.get("reason") else "cancelled",
                            "reason": payload.get("reason"),
                            "at": iso(self.now()),
                        }
                    ),
                )
                self._enter(state, Phase.CANCELLED)
            elif name == "resume" and state.phase is Phase.HELD:
                self._resume(state)
            elif name == "reject" and state.phase is Phase.AWAITING_MERGE:
                self.board.ack(self._merge_key(state))
                state.rev += 1
                self._enter(state, Phase.IMPLEMENTING)
            elif name == "retry" and state.phase in AGENT_PHASES:
                for seat in outstanding(self.board, self.cfg, state):
                    if payload.get("agent") in (None, seat):
                        delivery.receipt(self.board, state, seat).unlink(missing_ok=True)
                self.board.clear_nudges(state.task, state.phase, state.rev, payload.get("agent"))
                state.phase_started = iso(self.now())
                self.board.save_state(state)
                self.board.log("retry", task=state.task, agent=payload.get("agent"))
            path.unlink(missing_ok=True)

    def _resume(self, state: TaskState) -> None:
        self.board.ack(self._held_key(state))
        origin = state.held_from or Phase.IMPLEMENTING
        for agent in self.cfg.agents:
            self.board.staged(agent, state.task, staged_name("reopen", state.rev)).unlink(
                missing_ok=True
            )
        if origin is Phase.REVIEWING:
            state.rev += 1
            origin = Phase.IMPLEMENTING
        state.held_from = None
        state.held_reason = None
        self.board.clear_nudges(state.task, origin, state.rev, None)
        self._enter(state, origin)
        for seat in outstanding(self.board, self.cfg, state):
            delivery.receipt(self.board, state, seat).unlink(missing_ok=True)

    # ---- phase steps ----

    def _step(self, state: TaskState) -> bool:
        """Do what the current phase allows. Returns False once the task has been archived."""
        match state.phase:
            case Phase.PROPOSALS:
                self._collect(state, "proposal", "proposals", Phase.CRITIQUES)
            case Phase.CRITIQUES:
                self._collect(state, "critique", "critiques", Phase.AWAITING_DECISION)
            case Phase.AWAITING_DECISION:
                self._step_awaiting_decision(state)
            case Phase.IMPLEMENTING:
                self._step_implementing(state)
            case Phase.REVIEWING:
                self._step_reviewing(state)
            case Phase.AWAITING_MERGE:
                if self.board.task_meta(state.task).get("product") == "document":
                    self.board.alert(
                        self._merge_key(state),
                        f"Run board accept {state.task} --sha {state.impl_sha} ...",
                    )
                    return True
                self.board.alert(
                    self._merge_key(state),
                    f"{state.task} is ready for you to verify and merge. "
                    f"Run: board merge {state.task}",
                )
                self._step_merged(state)
            case Phase.HELD:
                self.board.alert(self._held_key(state), self._held_text(state))
                self._step_merged(state)
            case Phase.DONE | Phase.CANCELLED:
                self._finalize(state)
                return False
        return True

    def _collect(self, state: TaskState, kind: str, folder: str, next_phase: Phase) -> None:
        """Reveal a blind round once every agent has submitted, then move on."""
        name = staged_name(kind, state.rev)
        staged = {agent: self.board.staged(agent, state.task, name) for agent in self.cfg.agents}
        if not all(path.is_file() for path in staged.values()):
            return
        for agent, path in staged.items():
            self.board.reveal(path, self._dir(state) / folder / f"{agent}.md")
        self._enter(state, next_phase)

    def _step_awaiting_decision(self, state: TaskState) -> None:
        if self.board.task_meta(state.task).get("product") == "decision":
            self.board.alert(
                f"{state.task}-ready-for-decision",
                f"Read critiques and run board accept {state.task} --file <decision> ...",
            )
            return
        self.board.alert(
            f"{state.task}-ready-for-decision",
            f"{state.task} has proposals and critiques from every agent. "
            f"Read them in {self._dir(state)}, then run: "
            f"board decide {state.task} --implementer <agent>",
        )
        decision = self._dir(state) / "DECISION.md"
        if not decision.is_file():
            return
        implementer = split_front_matter(decision.read_text())[0].get("implementer", "")
        if implementer not in self.cfg.agents:
            self.board.alert(
                f"{state.task}-decision-invalid",
                f"{decision} needs an `implementer:` header naming one of: "
                f"{', '.join(self.cfg.agents)}",
            )
            return
        self.board.ack(f"{state.task}-ready-for-decision")
        state.implementer = implementer
        state.prepared = False
        state.rev = 1
        self._enter(state, Phase.IMPLEMENTING)

    def _prepare(self, state: TaskState) -> bool:
        """Put the implementer's worktree on the task branch. Safe to repeat."""
        assert state.implementer is not None
        worktree = self.cfg.agents[state.implementer].worktree
        try:
            if git.current_branch(worktree) != state.branch:
                problem = self._idle_problem(worktree)
                if problem:
                    raise git.GitError(f"worktree is {problem}")
                git.start_branch(worktree, state.branch, self.cfg.main_branch)
            state.base_sha = self._main_tip()
        except git.GitError as error:
            self.board.alert(
                f"{state.task}-cannot-prepare-r{state.rev}",
                f"Could not start {state.branch} in {worktree}: {error}. "
                f"Fix the worktree. The waker tries again on its next tick.",
            )
            return False
        state.prepared = True
        self.board.save_state(state)
        self.board.log("prepared", task=state.task, agent=state.implementer)
        return True

    def _step_implementing(self, state: TaskState) -> None:
        if not state.prepared and not self._prepare(state):
            return
        assert state.implementer is not None
        task_dir = self._dir(state)
        reopen = self.board.staged(state.implementer, state.task, staged_name("reopen", state.rev))
        if reopen.is_file():
            self.board.reveal(reopen, task_dir / f"reopen-r{state.rev}.md")
            self._hold(state, "the implementer says the decision cannot be built as written")
            return
        report = self.board.staged(state.implementer, state.task, staged_name("impl", state.rev))
        if not report.is_file():
            return
        sha = split_front_matter(report.read_text())[0].get("sha", "")
        try:
            patch = git.diff(self.cfg.repo, self.cfg.main_branch, git.tip(self.cfg.repo, sha))
        except git.GitError as error:
            self.board.alert(
                f"{state.task}-bad-impl-r{state.rev}",
                f"The implementation report for {state.task} names a commit git cannot "
                f"read: {error}",
            )
            return
        atomic_write(task_dir / f"diff-r{state.rev}.patch", patch)
        self.board.reveal(report, task_dir / "impl" / f"r{state.rev}.md")
        state.impl_sha = sha
        if state.kind is Kind.DECISION and reviewers(self.cfg, state):
            self._enter(state, Phase.REVIEWING)
        else:
            self._enter(state, Phase.AWAITING_MERGE)

    def _step_reviewing(self, state: TaskState) -> None:
        name = staged_name("review", state.rev)
        staged = {
            agent: self.board.staged(agent, state.task, name)
            for agent in reviewers(self.cfg, state)
        }
        if not all(path.is_file() for path in staged.values()):
            return
        verdicts: list[str] = []
        for agent, path in staged.items():
            self.board.reveal(path, self._dir(state) / "reviews" / f"r{state.rev}-{agent}.md")
            verdicts.append(split_front_matter(path.read_text())[0].get("verdict", ""))
        if all(verdict == "approve" for verdict in verdicts):
            self._enter(state, Phase.AWAITING_MERGE)
        elif state.fix_loops < self.cfg.max_fix_loops:
            state.fix_loops += 1
            state.rev += 1
            self._enter(state, Phase.IMPLEMENTING)
        else:
            self._hold(state, "reviewers asked for changes again after the allowed fix loop")

    def _step_merged(self, state: TaskState) -> None:
        if (self._dir(state) / "merged.json").is_file():
            self.board.ack(self._merge_key(state))
            if state.phase is Phase.HELD:
                self.board.ack(self._held_key(state))
            self._enter(state, Phase.DONE)

    def _finalize(self, state: TaskState) -> None:
        """Release the implementer's worktree if it is clean, then archive the task."""
        if state.implementer and state.prepared:
            worktree = self.cfg.agents[state.implementer].worktree
            try:
                if git.current_branch(worktree) == state.branch:
                    if git.status(worktree):
                        self.board.alert(
                            f"{state.task}-cleanup",
                            f"{state.task} is {state.phase} but {worktree} has uncommitted "
                            f"changes on {state.branch}. Nothing was changed. Clean it up, "
                            f"then run: git -C {worktree} switch --detach "
                            f"{self.cfg.main_branch}",
                        )
                    else:
                        git.detach(worktree, self.cfg.main_branch)
                        if (
                            state.phase is Phase.DONE
                            and not (self._dir(state) / "accepted.json").exists()
                        ):
                            git.delete_merged_branch(self.cfg.repo, state.branch)
            except git.GitError as error:
                self.board.alert(f"{state.task}-cleanup", f"{worktree}: {error}")
        self.board.log("archived", task=state.task, phase=state.phase)
        self.board.archive(state.task)

    # ---- scheduling ----

    def _schedule(self) -> None:
        """Start open tasks in id order.

        A decision task runs alone. It starts only when nothing else is active, and it
        blocks every task behind it. Direct tasks run in parallel, one per agent.
        """
        active = [self.board.load_state(task) for task in self.board.active_tasks()]
        if any(state.kind is Kind.DECISION for state in active):
            return
        busy: set[str] = {state.implementer for state in active if state.implementer}
        started = False
        for task in self.board.open_tasks():
            meta = self.board.task_meta(task)
            try:
                kind = Kind(meta.get("kind", "direct"))
            except ValueError:
                self.board.alert(f"{task}-invalid", f"{task}: kind must be direct or decision")
                continue
            if kind is Kind.DECISION:
                if not active and not started:
                    self._start_decision(task)
                return
            agent = self._pick_agent(task, meta.get("assignee", ""), busy)
            if agent is None:
                continue
            self._activate(task, Kind.DIRECT, Phase.IMPLEMENTING, agent)
            busy.add(agent)
            started = True

    def _pick_agent(self, task: str, wanted: str, busy: set[str]) -> str | None:
        if wanted and wanted not in self.cfg.agents:
            self.board.alert(f"{task}-invalid", f"{task}: unknown assignee {wanted}")
            return None
        names = list(self.cfg.agents)
        rotation = self.board.waker_dir / "rotation.json"
        last = json.loads(rotation.read_text()).get("last") if rotation.is_file() else None
        if last in names:
            split = names.index(last) + 1
            names = names[split:] + names[:split]
        for name in [wanted] if wanted else names:
            if name in busy:
                continue
            if self._idle_problem(self.cfg.agents[name].worktree) is None:
                if not wanted:
                    atomic_write(rotation, json.dumps({"last": name}) + "\n")
                return name
        return None

    def _start_decision(self, task: str) -> None:
        problems = {
            name: self._idle_problem(agent.worktree) for name, agent in self.cfg.agents.items()
        }
        bad = {name: problem for name, problem in problems.items() if problem}
        if bad:
            detail = ", ".join(f"{name} is {problem}" for name, problem in bad.items())
            self.board.alert(
                f"{task}-cannot-start",
                f"{task} needs every worktree clean and on main before it starts: {detail}",
            )
            return
        self._activate(task, Kind.DECISION, Phase.PROPOSALS, None)

    def _activate(self, task: str, kind: Kind, phase: Phase, agent: str | None) -> None:
        self.board.task_dir(task).mkdir(parents=True, exist_ok=True)
        state = TaskState(
            task=task,
            kind=kind,
            phase=phase,
            phase_started=iso(self.now()),
            implementer=agent,
            base_sha=self._main_tip(),
        )
        self.board.save_state(state)
        self._repair(state)
        self.board.log("activated", task=task, kind=kind, agent=agent)

    # ---- worktrees ----

    def _sync_idle_worktrees(self) -> None:
        """Move clean, detached worktrees that are behind main up to main."""
        implementing = self._implementing()
        tip = self._main_tip()
        for name, agent in self.cfg.agents.items():
            if name in implementing or self._idle_problem(agent.worktree) is not None:
                continue
            if git.head(agent.worktree) != tip:
                git.detach(agent.worktree, self.cfg.main_branch)
                self.board.log("synced", agent=name, sha=tip)

    def _guard_worktrees(self) -> None:
        """Alert once per episode when a worktree is in a state the protocol forbids."""
        record_path = self.board.waker_dir / "guard.json"
        record: dict[str, dict[str, object]] = (
            json.loads(record_path.read_text()) if record_path.is_file() else {}
        )
        implementing = self._implementing()
        changed = False
        for name, agent in self.cfg.agents.items():
            state = implementing.get(name)
            problem = (
                self._implementer_problem(state, agent.worktree)
                if state
                else self._idle_problem(agent.worktree)
            )
            previous = record.get(name, {"problem": None, "episode": 0})
            if problem == previous["problem"]:
                continue
            episode = int(str(previous["episode"])) + (1 if problem else 0)
            if problem:
                context = f"{state.task} ({state.phase})" if state else "no task of its own"
                self.board.alert(
                    f"guard-{name}-{problem}-{episode}",
                    f"Worktree {agent.worktree} is {problem} while {name} has {context}. "
                    f"The waker changed nothing. Inspect with: git -C {agent.worktree} status",
                )
            record[name] = {"problem": problem, "episode": episode}
            changed = True
        if changed:
            atomic_write(record_path, json.dumps(record, indent=2) + "\n")

    def _implementer_problem(self, state: TaskState, worktree: Path) -> str | None:
        try:
            if git.current_branch(worktree) != state.branch:
                return "off-its-task-branch"
            if state.phase in (Phase.REVIEWING, Phase.AWAITING_MERGE):
                if git.status(worktree):
                    return "dirty-during-review"
                if git.head(worktree) != state.impl_sha:
                    return "changed-after-submission"
        except git.GitError:
            return "git-error"
        return None

    # ---- nudges and timeouts ----

    def _poll_agents(self, states: list[TaskState]) -> dict[str, str]:
        """Ask Herdr for the state of each agent that owes something. Count idle ticks."""
        owing: set[str] = set()
        for state in states:
            owing.update(outstanding(self.board, self.cfg, state))
        result: dict[str, str] = {}
        before = dict(self.idle_ticks)
        for name in self.cfg.agents:
            if name not in owing:
                self.idle_ticks.pop(name, None)
                self.missing.pop(name, None)
                continue
            result[name] = self.herdr.state(self.cfg.agents[name].herdr_name)
            if result[name] == "unknown":
                count, since = self.missing.get(name, (0, self.now().strftime("%Y%m%dT%H%M%S")))
                self.missing[name] = (count + 1, since)
            else:
                self.missing.pop(name, None)
            if result[name] in READY:
                self.idle_ticks[name] = self.idle_ticks.get(name, 0) + 1
            else:
                self.idle_ticks[name] = 0
        if self.idle_ticks != before:
            self._save_idle()
        return result

    def _save_idle(self) -> None:
        atomic_write(self._idle_path, json.dumps(self.idle_ticks) + "\n")

    def _nudge(self, state: TaskState, agent_states: dict[str, str]) -> None:
        for agent, kind in outstanding(self.board, self.cfg, state).items():
            where = f"{state.task}-{state.phase}-r{state.rev}-{agent}"
            marker = self.board.nudge_path(state.task, state.phase, state.rev, agent)
            count, since = self.missing.get(agent, (0, ""))
            if count >= MISSING_TICKS:
                self.board.alert(
                    f"{where}-missing-{since}",
                    f"{agent} owes work on {state.task} but Herdr has shown no state for it "
                    f"for {count} ticks: its process exited, or Herdr is down. Run the "
                    f"launch script again (README, 'After a restart or an update'). It "
                    f"restarts missing agents. Check the pane before targeted retry.",
                )
            episode = marker.with_suffix(".blocked")
            blocked = agent_states.get(agent) == "blocked"
            if blocked:
                self._alert_blocked(where, agent, state)
            elif agent_states.get(agent) not in (None, "unknown") and episode.exists():
                episode.unlink()
            seen = delivery.retrieved(self.board, state, agent)
            if seen == "stale":
                self.board.alert(
                    f"{where}-stale-brief",
                    f"Earlier launch retrieved {state.task}. Check {agent} before targeted retry.",
                )
            if marker.is_file():
                sent = json.loads(marker.read_text())
                if (
                    sent.get("generation", "legacy") != delivery.launch(self.board, agent)
                    and seen == "unconfirmed"
                ):
                    self.board.alert(
                        f"{where}-launch-changed",
                        f"Check pane first: board retry {state.task} {agent}",
                    )
                if sent.get("state") == "pending":
                    self._mark(marker, "unknown")
                    self.board.alert(
                        f"{where}-nudge-unknown",
                        f"The waker stopped while nudging {agent} for {state.task}. The nudge "
                        f"may or may not have arrived. Check the pane, then if needed run: "
                        f"board retry {state.task} {agent}",
                    )
                continue
            if blocked or seen != "unconfirmed":
                continue
            if self.idle_ticks.get(agent, 0) < self.cfg.idle_debounce_ticks:
                continue
            generation = delivery.launch(self.board, agent)
            self._mark(marker, "pending", generation)
            text = f"[board] {state.task}: your {kind} is due. Run: board-submit brief"
            try:
                self.herdr.prompt(self.cfg.agents[agent].herdr_name, text)
            except HerdrBlocked:
                marker.unlink(missing_ok=True)
                self._alert_blocked(where, agent, state)
                continue
            except HerdrError as error:
                self._mark(marker, "unknown")
                self.board.alert(
                    f"{where}-nudge-unknown",
                    f"Herdr reported an error while nudging {agent} for {state.task}: {error}. "
                    f"Check the pane, then if needed run: board retry {state.task} {agent}",
                )
                continue
            self._mark(marker, "sent", generation)
            self.idle_ticks[agent] = 0
            self._save_idle()
            self.board.log("nudged", task=state.task, phase=state.phase, agent=agent)

    def _mark(self, marker: Path, value: str, generation: str = "legacy") -> None:
        atomic_write(
            marker,
            json.dumps({"state": value, "at": iso(self.now()), "generation": generation}) + "\n",
        )

    def _alert_blocked(self, where: str, agent: str, state: TaskState) -> None:
        episode = self.board.nudge_path(state.task, state.phase, state.rev, agent).with_suffix(
            ".blocked"
        )
        if not episode.exists():
            key = f"{where}-blocked"
            if (self.board.acked_dir / f"{key}.md").exists():
                key += f"-{self.now().timestamp()}"
            atomic_write(episode, key)
        self.board.alert(
            episode.read_text(),
            f"{agent} owes work on {state.task} but its pane is waiting on a prompt or "
            f"question. Answer it in Herdr.",
        )

    def _relay_blocked_notes(self, state: TaskState) -> None:
        """Raise an alert for each `board-submit blocked` note. Keys make this repeatable."""
        for agent in self.cfg.agents:
            folder = self.board.staged(agent, state.task, "x").parent
            for note in sorted(folder.glob("blocked-*.md")):
                stamp = note.stem.removeprefix("blocked-")
                self.board.alert(f"{state.task}-blocked-{agent}-{stamp}", note.read_text())

    def _check_timeout(self, state: TaskState) -> None:
        if state.phase not in AGENT_PHASES:
            return
        late = outstanding(self.board, self.cfg, state)
        if not late:
            return
        limit = timedelta(minutes=self.cfg.timeouts[state.phase])
        started = parse_iso(state.phase_started)
        if self.now() - started <= limit:
            return
        stamp = started.strftime("%Y%m%dT%H%M%S")
        self.board.alert(
            f"{state.task}-{state.phase}-r{state.rev}-timeout-{stamp}",
            f"{state.task} has waited more than {self.cfg.timeouts[state.phase]} minutes in "
            f"{state.phase} for: {', '.join(late)}. Check their panes, then run: "
            f"board retry {state.task}",
        )
