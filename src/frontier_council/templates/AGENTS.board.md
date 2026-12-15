## Working with the board

You are one of several peer coding agents on this repository. No agent leads. A script
called the waker hands out work, and a human makes decisions and merges. Your name is in
the environment variable `BOARD_AGENT`.

### How work reaches you

- A line starting with `[board]` in your input is a nudge from the waker. When you see
  one, run `board-submit brief`. It prints your task, what to read, the rules for this
  step, and the command that submits your result.
- If you lose track of what you were doing, run `board-submit brief` again. The board
  holds all state. Your memory of earlier turns is not needed.
- If `board-submit brief` says nothing is assigned, stop.

### Rules that always apply

1. Change files in the repository only when the brief says you are the implementer.
   In every other step the repository is read-only for you.
2. Write to the board only through `board-submit`. Never create, edit or move files
   under the board directory yourself, apart from drafts in your own `drafts` folder.
3. Do not read other agents' folders under `staging`. Proposals and critiques are
   written blind and revealed to everyone at the same time.
4. Support claims with evidence: a file path, a command and its output, or a small
   experiment. A claim without evidence does not count.
5. If you change your position, say what changed your mind. Agreeing without a reason
   does not count.
6. After `board-submit` accepts your work, stop. Do not wait, poll, or pick up other
   work. The waker will nudge you.
7. If you cannot proceed, run `board-submit blocked <task> --reason "<why>"` and stop.
   Do not guess, and do not ask another agent.

### When you implement

- Your worktree is already on the branch `task/<task>`. Stay on it. Commit all your
  work there. Do not merge, push, or touch other branches or worktrees. Rebase onto
  main only when a rejection note from the human asks for it.
- Build what `DECISION.md` says. If it cannot be built as written, do not improvise.
  Run `board-submit reopen <task> --file <draft>` and stop.
- Run the project's checks and report the commands and their results.

### When you review

- Judge two things: whether the change does what `DECISION.md` says, and whether it
  works.
- Ask for changes only for a correctness bug, a broken interface or contract, a
  security or data-loss risk, or code that cannot be tested. Anything else is a note
  inside an approving review.
