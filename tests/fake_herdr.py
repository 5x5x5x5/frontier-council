#!/usr/bin/env python3
"""A stand-in for the `herdr` binary, for tests of the CLI adapter.

The JSON fixtures follow the Herdr 0.9.5 command format.

Reads its behaviour from the directory named by FAKE_HERDR_DIR:
- state-<name>   holds the state to report (default: idle). `gone` means no such agent.
- prompts.log    receives one line per accepted prompt
"""

import json
import os
import sys
from pathlib import Path

home = Path(os.environ["FAKE_HERDR_DIR"])
args = sys.argv[1:]


def fail(code: str, message: str) -> None:
    error = {"error": {"code": code, "message": message}, "id": f"cli:agent:{args[1]}"}
    print(json.dumps(error), file=sys.stderr)
    sys.exit(1)


if args[:2] not in (["agent", "get"], ["agent", "prompt"]):
    sys.exit(2)
name = args[2]
state_file = home / f"state-{name}"
state = state_file.read_text().strip() if state_file.exists() else "idle"
if state == "gone":
    fail("agent_not_found", f"agent target {name} not found")
if args[1] == "prompt":
    if state == "blocked":
        fail("agent_blocked", f"agent {name} is blocked and requires interactive input")
    with (home / "prompts.log").open("a") as log:
        log.write(f"{name}\t{args[3]}\n")
# Real Herdr answers a prompt with the state from before the prompt, not `working`.
agent = {"agent": "claude", "agent_status": state, "name": name, "pane_id": "w1:p1"}
kind = "agent_info" if args[1] == "get" else "agent_prompted"
print(json.dumps({"id": f"cli:agent:{args[1]}", "result": {"agent": agent, "type": kind}}))
