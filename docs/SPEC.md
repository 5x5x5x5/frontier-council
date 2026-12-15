# Frontier Council specification

This is the source of truth for behaviour. The code in `src/frontier_council` implements it and
the tests in `tests/` check it. If the code and this file disagree, treat it as a bug and
ask the human which one is right.

## 1. Parts

| Part | What it is | Who writes to it |
|---|---|---|
| Agents | Coding agents in Herdr TUI panes, one git worktree each | n/a |
| Board | A directory of files outside every worktree | Waker, `board`, and `board-submit` (staging only) |
| Waker | `board-waker`, a Python loop with no model in it | n/a |
| Human | Writes tasks, decides, merges, handles alerts | n/a |

```mermaid
flowchart TD
    you[You] -->|board new, decide, merge| board[(Board directory)]
    board <-->|reads files, writes state| waker[Waker]
    waker -->|one-line nudge when idle| herdr[Herdr TUI panes]
    waker -.->|git status checks| wt[Agent worktrees]
    herdr -->|board-submit| board
    herdr -->|commits, implementer only| wt
```

## 2. Directory layout

```
<workspace>/
  repo/                        main checkout, on the main branch. You merge here.
  wt/<agent>/                  one linked worktree per agent
  .board/                      the board. BOARD_ROOT points here.
    config.toml
    open/<task>.md             tasks waiting to start
    active/<task>/
      task.md
      state.json               phase and revision. Only the waker writes it.
      proposals/<agent>.md     revealed together
      critiques/<agent>.md     revealed together
      DECISION.md              yours. Earlier versions become DECISION.v<n>.md.
      impl/r<rev>.md           implementation report
      diff-r<rev>.patch        waker's snapshot of main...<implementation commit>
      reviews/r<rev>-<agent>.md
      rejections/r<rev>.md     your notes from `board reject`
      reopen-r<rev>.md         implementer's request to change the decision
      merged.json              written by `board merge` or `board done`
      requests/<name>.json     retry, resume, cancel, reject. The waker consumes them.
    done/<task>/               finished and cancelled task directories
    staging/<agent>/
      drafts/                  the agent's scratch space
      seen                     time of the agent's last `board-submit brief`
      <task>/<artifact>.md     submitted, not yet revealed
    alerts/<key>.md            moved to alerts/acked/ by `board ack`
    waker/
      lock  log.jsonl  idle.json  guard.json  rotation.json
      launch-specs  harness-versions      written by the launch script
      nudges/<task>.<phase>.r<rev>.<agent>.json
```

A task id is the task file's name without `.md`, for example `T003-add-retry`.
`board new` picks the next number.

A task file starts with a flat header:

```
---
title: Add retry to the uploader
kind: decision
assignee: codex
---
```

`kind` is `direct` (the default) or `decision`. `assignee` is optional and applies to
direct tasks only.

## 3. Phases

A direct task goes straight to an implementer. A decision task first collects a blind
proposal and a blind critique from every agent, then waits for your decision.

```mermaid
stateDiagram-v2
    [*] --> proposals: decision task starts
    [*] --> implementing: direct task starts
    proposals --> critiques: every proposal staged
    critiques --> awaiting_decision: every critique staged
    awaiting_decision --> implementing: DECISION.md names an implementer
    implementing --> reviewing: report staged (decision task)
    implementing --> awaiting_merge: report staged (direct task)
    implementing --> held: reopen staged
    reviewing --> awaiting_merge: every review approves
    reviewing --> implementing: changes asked, fix loop left
    reviewing --> held: changes asked, no fix loop left
    awaiting_merge --> implementing: board reject
    awaiting_merge --> done: merged.json
    held --> implementing: board resume
    held --> done: merged.json
    done --> [*]
```

`board cancel` moves a task from any phase to `cancelled`. Tasks in `done` and
`cancelled` are archived to `done/<task>/` on the same tick.

| Phase | Waits on | Ends when |
|---|---|---|
| proposals | every agent | every agent has staged a proposal |
| critiques | every agent | every agent has staged a critique |
| awaiting_decision | you | `DECISION.md` exists with a valid `implementer:` |
| implementing | the implementer | it stages a report or a reopen request |
| reviewing | every other agent | each has staged a review for this revision |
| awaiting_merge | you | `merged.json` exists, or you reject |
| held | you | you resume, cancel, or merge |

Revisions: `rev` starts at 1 and rises by one each time work returns to the
implementer (a fix loop, `board reject`, or resuming after a second rejection).
Reports, diffs and reviews carry the revision in their file names, so a review of
revision 1 can never count for revision 2.

Fix loops: after a review asks for changes, the task returns to the implementer
automatically up to `max_fix_loops` times (default 1). After that it is held for you.

## 4. Scheduling

The waker starts open tasks in id order.

- A decision task runs alone. It starts only when no task is active, and while it waits
  at the head of the queue no task behind it starts.
- Direct tasks run in parallel, at most one per agent. The waker picks the agent named
  in `assignee`, or else the next free agent in rotation.
- An agent's worktree must be clean, detached and not ahead of main before the waker
  gives it work. A decision task needs this of every worktree.

## 5. Artifacts

Agents submit with `board-submit <kind> <task> --file <draft>`. The command accepts an
artifact only if the current phase expects that kind from that agent.

| Kind | From | Required sections | Header fields added |
|---|---|---|---|
| proposal | every agent | Approach, Evidence, Risks | task, agent, kind, rev |
| critique | every agent | `On <peer>` for each other agent, Preference | task, agent, kind, rev |
| impl | implementer | Summary, Checks run, Deviations | the above, sha, branch |
| review | each other agent | Compliance, Correctness, and Required changes when the verdict is `changes` | the above, verdict, sha |
| reopen | implementer, decision tasks | Problem, Evidence | task, agent, kind, rev |

A required section is a `## Heading` line followed by at least one line of content.

`impl` is refused unless the agent's worktree is on `task/<task>`, has no uncommitted
changes, and has at least one commit beyond main. For revision 2 and later it also
needs a new commit since the last report.

An implementer rebases its branch onto main only when your rejection note asks for it,
which is how you resolve a `board merge` conflict without merging by hand.

A submission lands in `staging/<agent>/<task>/`. An agent may replace its own submission
until the round closes. The waker copies staged files into the task directory only when
the whole round is in, so no agent sees a peer's proposal or critique early.

`board-submit blocked <task> --reason "..."` writes a note in staging. The waker turns
it into an alert for you on its next tick.

`board-submit` writes only under `staging/$BOARD_AGENT/`. Exit codes: 0 accepted,
2 usage, 3 not expected now, 4 content rejected, 5 git state wrong.

## 6. The waker tick

Each tick does these steps in order:

1. For each active task: finish any interrupted activation, apply requests from the
   `board` CLI, then advance the phase while the files allow it.
2. Move clean, detached worktrees that are behind main up to main.
3. Start open tasks (section 4), then advance again so new tasks get their branch.
4. Ask Herdr for the state of each agent that owes something.
5. For each active task: relay blocked notes, send due nudges, check the timeout.
6. Check every worktree against the rules in section 8.

### Nudges

A nudge is one line: `[board] <task>: your <kind> is due. Run: board-submit brief`.
The instructions live in the output of `board-submit brief`, which is built from the
board each time.

For each (task, phase, revision, agent) that owes an artifact:

1. If the artifact is staged, do nothing.
2. Observe permission blocks even after delivery. Alert once per observed episode.
   A missing state keeps the episode open. If a marker exists, suppress resending. A marker left as `pending` means the waker
   stopped mid-send. Mark it `unknown` and alert you.
3. Suppress delivery while blocked or when a retrieval receipt exists. Alert on stale launches.
4. If the agent has looked `idle` or `done` for `idle_debounce_ticks` ticks in a row,
   write the marker as `pending`, send the prompt, then write it as `sent`.
5. If Herdr refuses because the agent is blocked, remove the marker and alert you.
   On any other Herdr error, mark it `unknown` and alert you.

`board retry <task> [agent]` clears delivery markers and outstanding retrieval receipts for the current phase and restarts its
timeout clock.

The waker never resends by itself. If Herdr shows no state for an owing agent for three
ticks in a row, because the agent exited or Herdr is down, the waker raises a `missing`
alert. Relaunch missing agents, inspect the pane and check status before targeted retry.
`board resume <task>` does the same for the phase the task returns to, so after a reopen
the implementer is nudged again at the same revision.

## 7. Rules the waker keeps

1. `state.json` is the only record of a task's phase. Only the waker writes it, always
   by writing a temporary file and renaming it.
2. A phase ends on files, never on an agent looking idle.
3. Each step is safe to repeat. The waker does side effects first and writes state
   last, so a crash leads to the same step running again with the same result.
4. At most one nudge per (task, phase, revision, agent) unless you ask for a retry.
   When delivery is uncertain the waker alerts you and does not resend.
5. Each alert key is raised once, including after it is acknowledged. The waker
   acknowledges `ready-for-decision`, `ready-to-merge` and `held` alerts itself once you
   have acted on them, including by `board cancel`.
6. The waker never resets, cleans or deletes anything in a worktree that has
   uncommitted changes. It only moves a clean worktree between main and a task branch.
7. Only one waker runs per board (`waker/lock`).

## 8. Worktree rules

| Agent's situation | Its worktree must be |
|---|---|
| No task of its own | clean, detached, at or behind main |
| Implementing | on `task/<task>`. Uncommitted changes are fine. |
| Implementer during review or awaiting merge | on `task/<task>`, clean, at the submitted commit |

A breach raises one alert per episode. The waker changes nothing.

Branches: the waker creates `task/<task>` from main in the implementer's worktree. When
a task is done it detaches that worktree to main and deletes the branch if git agrees it
is merged. A cancelled task keeps its branch.

`board merge <task>` runs `git merge --no-commit --no-ff <reviewed commit>` in `repo/`,
runs `test_command`, then commits or aborts. It merges the commit named in the report,
not the branch tip, so commits made after submission are never merged unreviewed.

## 9. Alerts

Alerts are files in `alerts/`. `board status` lists them. If `notify_command` is set,
the waker runs it once per new alert with the text as the last argument.

| Key pattern | Meaning | What you do |
|---|---|---|
| `<task>-ready-for-decision` | Proposals and critiques are in | Read them, `board decide` |
| `<task>-ready-to-merge-r<rev>` | Implemented, and reviewed if a decision task | `board merge` or `board reject` |
| `<task>-held-...` | Reopen request, or a second rejection | `board decide` then `board resume`, or `board cancel` |
| `<task>-<phase>-r<rev>-timeout-...` | Agents are late | Look at the panes, `board retry` |
| `<task>-...-<agent>-blocked` | The pane waits on a prompt | Answer it in Herdr |
| `<task>-...-<agent>-missing-<time>` | Herdr shows no state for an agent that owes work | Run the launch script again |
| `<task>-...-<agent>-nudge-unknown` | A nudge may not have arrived | Look at the pane, `board retry` if needed |
| `<task>-blocked-<agent>-<time>` | The agent says it cannot proceed | Read the reason, answer in its pane |
| `<task>-cannot-start`, `-cannot-prepare-...` | A worktree is not clean | Fix the worktree |
| `<task>-decision-invalid`, `-invalid`, `-bad-impl-...` | A file is malformed | Fix the file |
| `<task>-cleanup` | Task ended with uncommitted changes | Clean up by hand |
| `guard-<agent>-<problem>-<n>` | A worktree breaks section 8 | Inspect with `git status` |
| `waker-error-<hash>` | A tick raised an exception | Read the waker pane |

## 10. Commands

Run any command with `--help` for its arguments.

- Agents: `board-submit brief | proposal | critique | impl | review | reopen | blocked`
- You: `board init | new | status | decide | merge | done | reject | retry | resume |
  cancel | ack | brief <agent> | protocol | history | accept | objection | resolve | journal`
- Waker: `board-waker [--once] [--herdr-bin PATH]`
- Launch and recovery: `scripts/launch-agents.sh <board> [--restart] [<agent>:<kind> ...]`.
  It can be run again at any time. See the README.

`board-submit brief` also writes `staging/$BOARD_AGENT/seen`. The launch script waits for
that file to confirm that an agent it started can run `board-submit` and write to staging.

`board` commands never write `state.json`. They write the files and requests the waker
looks for, so every phase change goes through the waker.

## 11. Configuration

`config.toml` is written by `board init`. The waker reads it once at start, so restart
the waker after editing it.

| Setting | Default | Meaning |
|---|---|---|
| `repo`, `main_branch` | from `init` | Main checkout and its branch |
| `test_command` | empty | Run by `board merge` on the merged tree |
| `tick_seconds` | 20 | Waker interval |
| `idle_debounce_ticks` | 2 | Idle ticks in a row before a nudge |
| `max_fix_loops` | 1 | Automatic returns to the implementer after a review |
| `notify_command` | empty | Run for each new alert |
| `[timeouts_minutes]` | 20, 20, 90, 30 | proposals, critiques, implementing, reviewing |
| `[agents.<name>]` | from `init` | `worktree` path and `herdr_name` |

## Council extensions

[Council workflows](COUNCIL.md) defines the additional product and recording rules.
Code remains the default. A decision-only product moves from awaiting decision to done.
A document moves from awaiting merge to done without merging. Both transitions consume a
complete accepted.json snapshot in the task folder. The waker alone advances state.
Operator requests and acceptance serialize with advancement using waker/transitions.lock.
An accepted result takes precedence on restart. A new cancellation stores cancelled.json.
The archive index reads these records without reclassifying historical cancellations.
