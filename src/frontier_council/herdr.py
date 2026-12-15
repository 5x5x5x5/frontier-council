"""Adapter for the Herdr TUI CLI.

The adapter targets the Herdr 0.9.5 command format. The engine
depends only on the `Herdr` protocol below, so fixes stay inside this file.

- `herdr agent get <name>` prints `{"result": {"agent": {"agent_status": "<state>", ...}}}`.
- `herdr agent prompt NAME "text"` returns in about 0.3 s with exit 0. Its JSON carries the
  state from before the prompt. Exit 0 does not prove the agent took the text: a start-up
  banner in the pane can swallow it.
- A prompt to a blocked agent exits 1 with `agent_blocked` on stderr and sends nothing.
- An agent whose process has exited is `agent_not_found`, exit 1.
- States are working, blocked, done, idle and unknown. Both idle and done mean ready for input.
"""

from __future__ import annotations

import json
import subprocess
from typing import Any, Protocol

STATES = frozenset({"working", "blocked", "done", "idle", "unknown"})
READY = frozenset({"idle", "done"})


class HerdrError(RuntimeError):
    """The prompt may or may not have been delivered."""


class HerdrBlocked(HerdrError):
    """Herdr refused the prompt because the agent is blocked. Nothing was sent."""


class Herdr(Protocol):
    def state(self, name: str) -> str: ...

    def prompt(self, name: str, text: str) -> None: ...


def _find_state(value: Any) -> str | None:
    try:
        state = value["result"]["agent"]["agent_status"]
    except (KeyError, TypeError):
        return None
    return state if state in STATES else None


class HerdrCli:
    def __init__(self, binary: str = "herdr", timeout_s: float = 15.0) -> None:
        self.binary = binary
        self.timeout_s = timeout_s

    def _run(self, *args: str) -> subprocess.CompletedProcess[str]:
        return subprocess.run(
            [self.binary, *args],
            capture_output=True,
            text=True,
            check=False,
            timeout=self.timeout_s,
        )

    def state(self, name: str) -> str:
        try:
            result = self._run("agent", "get", name)
            if result.returncode != 0:
                return "unknown"
            return _find_state(json.loads(result.stdout)) or "unknown"
        except (OSError, subprocess.TimeoutExpired, json.JSONDecodeError):
            return "unknown"

    def prompt(self, name: str, text: str) -> None:
        try:
            result = self._run("agent", "prompt", name, text)
        except (OSError, subprocess.TimeoutExpired) as error:
            raise HerdrError(str(error)) from error
        if result.returncode == 0:
            return
        if "agent_blocked" in result.stderr:
            raise HerdrBlocked(result.stderr.strip())
        raise HerdrError(result.stderr.strip() or f"herdr exited {result.returncode}")
