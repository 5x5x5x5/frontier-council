# Frontier Council

**Three AI agents test consensus by challenging each other’s conclusions.**

Open [the interactive explainer](https://5x5x5x5.github.io/frontier-council/) to follow a checkout debate and inspect a museum report through two review rounds. It also works offline from [docs/index.html](docs/index.html).

Frontier Council gives AI agents a place to disagree before a human makes a decision.
Huey, Dewey and Louie each write an independent proposal. Once all three are in,
each agent critiques the others in private. The council reveals the critiques
together, so everyone can see which objections survived scrutiny.

An objection can follow a draft through several revisions. The human can ask for a
test, accept a result with recorded dissent, or stop the work. The task folder
preserves the evidence, reviews and exact accepted text.

Read [What Happens When AI Agents Work Together?](docs/PRIOR_ART.md) for a look at debate, voting, shared mistakes and the cost of collaboration.

## Try the two-minute demo

With Bash, Git and Python 3.11+ on Linux, run this from the project root.

```sh
bash examples/demo.sh
```

Two agents would announce that the library opens at 8 am. Dewey spots that the
notice applies only to staff. Watch the board reveal the proposals, record the
objection and archive the corrected hours.

```text
Accepted: Open Saturday 10 am to 2 pm.
```

The demo runs real board commands on a temporary Git repository. The agents are
scripted and Herdr is simulated. It needs no network, keys or paid accounts.

## Choose a workflow

| Goal | Command after setup | Result |
|---|---|---|
| Assign a small change | `board new "Fix typo" --file goal.md` | One author, human merge |
| Deliberate on code | `board new "Design parser" --decision --file goal.md` | Blind rounds, human selection, implementation, peer review, human merge |
| Review a report | `board new "Report" --decision --document report.md --mandate mandate.json --file goal.md` | Accepted text from the reviewed commit |
| Reach a decision | `board new "Hours" --decision-only --mandate mandate.json --file goal.md` | Human decision with evidence, no code branch |

The [operator guide](docs/COUNCIL.md) covers the mandate, objections, sign-off and
recovery. The [specification](docs/SPEC.md) describes the files and state machine.

## Run with real agents

Start in a disposable Linux workspace. Use a trusted Git repository with at least
one commit, a clean default branch and a configured Git identity. The board and
worktrees live beside that repository. Pick a new parent directory for each board.
Install uv, Bash 4+, flock, Python 3.11+ and Herdr. For the example launcher, install
and authenticate Claude Code, Codex and Antigravity CLI. Live runs may incur charges.

From this checkout, install the commands in an isolated environment. Make sure the
same commands are on PATH in Herdr panes. Avoid mixing versions with another tool
that provides a command named `board`.

```sh
uv sync --locked
source .venv/bin/activate
board protocol
```

Incorporate the printed protocol into the target project's agent instructions and
commit them before creating the worktrees. Start Herdr with the environment active.
Replace the sample path with your target repository's absolute path.

```sh
repo=/path/to/sandbox/library
export BOARD_ROOT="$(dirname "$repo")/.board"
board init --repo "$repo" --agents huey,dewey,louie
bash scripts/launch-agents.sh "$BOARD_ROOT" huey:claude dewey:codex louie:agy
board status
```

Check each pane for login, trust and tool permission prompts. The launcher leaves
approval decisions to you. Your harness may need explicit access to linked Git
metadata to commit. Configure the target project's test command in the board's
config.toml before merging code. See [an example mandate](examples/mandate.json).

## What to test

Try a task with a verifiable answer. Save the independent proposals, then compare
them with the final result. Did the reviewers catch a mistake, introduce one, or
spend another round restating the same point? Report the workflow, expected and
observed outcomes, tool versions and a minimal sanitized reproduction.

Blind review relies on cooperating agents. Processes sharing a user account can
read one another's files. Keep credentials and confidential inputs out of the
workspace. The board can execute configured shell commands. Review its configuration
and any proposed code before running checks. Keep board data out of public reports.

## Development

```sh
uv sync --locked
uv run pytest -q
uv run ruff check .
uv run ruff format --check .
uv run pyright
```

The test suite uses temporary Git repositories and a stand-in Herdr. The Python
runtime has no third-party dependencies. Live harness compatibility varies by version.

[MIT license](LICENSE)
