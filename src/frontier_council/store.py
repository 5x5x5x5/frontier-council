"""The board directory: layout, atomic writes, state files, alerts and nudge markers."""

from __future__ import annotations

import fcntl
import json
import os
import re
import shlex
import subprocess
import sys
import tempfile
from collections.abc import Generator
from contextlib import contextmanager
from functools import cached_property
from pathlib import Path
from typing import Any

from .model import Config, Phase, TaskState, iso, utcnow

TASK_ID = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_-]*$")


def atomic_write(path: Path, text: str) -> None:
    """Write a file so readers see the old content or the new content, never a part."""
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=path.parent, prefix=f".{path.name}.", suffix=".tmp")
    try:
        with os.fdopen(fd, "w") as handle:
            handle.write(text)
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(tmp, path)
    except BaseException:
        Path(tmp).unlink(missing_ok=True)
        raise


def split_front_matter(text: str) -> tuple[dict[str, str], str]:
    """Parse a flat `key: value` block between `---` lines. Not YAML."""
    if not text.startswith("---\n"):
        return {}, text
    end = text.find("\n---\n", 3)
    if end == -1:
        return {}, text
    meta: dict[str, str] = {}
    for line in text[4:end].splitlines():
        if ":" in line:
            key, value = line.split(":", 1)
            meta[key.strip()] = value.strip()
    return meta, text[end + 5 :].lstrip("\n")


def with_front_matter(meta: dict[str, str], body: str) -> str:
    head = "".join(f"{key}: {value}\n" for key, value in meta.items())
    return f"---\n{head}---\n\n{body.strip()}\n"


class Board:
    def __init__(self, root: Path) -> None:
        self.root = root.resolve()
        self.open_dir = self.root / "open"
        self.active_dir = self.root / "active"
        self.done_dir = self.root / "done"
        self.staging_dir = self.root / "staging"
        self.alerts_dir = self.root / "alerts"
        self.acked_dir = self.alerts_dir / "acked"
        self.waker_dir = self.root / "waker"
        self.nudges_dir = self.waker_dir / "nudges"
        self.config_path = self.root / "config.toml"
        self.echo = False

    @cached_property
    def cfg(self) -> Config:
        return Config.load(self.config_path)

    def ensure_layout(self, agents: list[str]) -> None:
        for path in (
            self.open_dir,
            self.active_dir,
            self.done_dir,
            self.acked_dir,
            self.nudges_dir,
        ):
            path.mkdir(parents=True, exist_ok=True)
        for agent in agents:
            self.drafts_dir(agent).mkdir(parents=True, exist_ok=True)

    # ---- tasks ----

    @contextmanager
    def transaction(self) -> Generator[None]:
        """Serialize operator decisions with waker requests and archival."""
        with (self.waker_dir / "transitions.lock").open("a") as lock:
            fcntl.flock(lock, fcntl.LOCK_EX)
            yield

    def task_dir(self, task: str) -> Path:
        return self.active_dir / task

    def state_path(self, task: str) -> Path:
        return self.task_dir(task) / "state.json"

    def active_tasks(self) -> list[str]:
        if not self.active_dir.is_dir():
            return []
        return sorted(p.name for p in self.active_dir.iterdir() if (p / "state.json").is_file())

    def open_tasks(self) -> list[str]:
        """Tasks waiting to start, oldest id first. Skips any the waker has begun to activate."""
        if not self.open_dir.is_dir():
            return []
        ids = sorted(p.stem for p in self.open_dir.glob("*.md"))
        return [t for t in ids if TASK_ID.match(t) and not self.state_path(t).is_file()]

    def load_state(self, task: str) -> TaskState:
        return TaskState.from_json(json.loads(self.state_path(task).read_text()))

    def save_state(self, state: TaskState) -> None:
        atomic_write(self.state_path(state.task), json.dumps(state.to_json(), indent=2) + "\n")

    def task_meta(self, task: str) -> dict[str, str]:
        for path in (self.task_dir(task) / "task.md", self.open_dir / f"{task}.md"):
            if path.is_file():
                return split_front_matter(path.read_text())[0]
        return {}

    # ---- staging ----

    def staged(self, agent: str, task: str, name: str) -> Path:
        return self.staging_dir / agent / task / name

    def drafts_dir(self, agent: str) -> Path:
        return self.staging_dir / agent / "drafts"

    def reveal(self, source: Path, target: Path) -> None:
        """Copy a staged artifact into the task directory. Safe to repeat."""
        atomic_write(target, source.read_text())

    # ---- alerts ----

    def alert(self, key: str, text: str) -> bool:
        """Raise an alert once per key. Returns False if this key was raised before."""
        name = f"{key}.md"
        if (self.alerts_dir / name).exists() or (self.acked_dir / name).exists():
            return False
        atomic_write(self.alerts_dir / name, f"{iso(utcnow())}  {text.strip()}\n")
        self.log("alert", key=key)
        command = self.cfg.notify_command if self.config_path.is_file() else ""
        if command:
            subprocess.run([*shlex.split(command), f"{key}: {text.strip()}"], check=False)
        return True

    def alerts(self) -> list[Path]:
        if not self.alerts_dir.is_dir():
            return []
        return sorted(p for p in self.alerts_dir.glob("*.md"))

    def ack(self, key: str | None) -> int:
        self.acked_dir.mkdir(parents=True, exist_ok=True)
        paths = self.alerts() if key is None else [self.alerts_dir / f"{key}.md"]
        count = 0
        for path in paths:
            if path.is_file():
                os.replace(path, self.acked_dir / path.name)
                count += 1
        return count

    # ---- nudge markers ----

    def nudge_path(self, task: str, phase: Phase, rev: int, agent: str) -> Path:
        return self.nudges_dir / f"{task}.{phase}.r{rev}.{agent}.json"

    def clear_nudges(self, task: str, phase: Phase, rev: int, agent: str | None) -> None:
        pattern = f"{task}.{phase}.r{rev}.{agent or '*'}.json"
        for path in self.nudges_dir.glob(pattern):
            path.unlink(missing_ok=True)

    # ---- requests from the human CLI ----

    def request(self, task: str, name: str, payload: dict[str, Any] | None = None) -> None:
        atomic_write(
            self.task_dir(task) / "requests" / f"{name}.json", json.dumps(payload or {}) + "\n"
        )

    # ---- log ----

    def log(self, event: str, **fields: Any) -> None:
        self.waker_dir.mkdir(parents=True, exist_ok=True)
        record = {"ts": iso(utcnow()), "event": event, **fields}
        with (self.waker_dir / "log.jsonl").open("a") as handle:
            handle.write(json.dumps(record) + "\n")
        if self.echo:
            detail = " ".join(f"{key}={value}" for key, value in fields.items())
            print(f"{record['ts']} {event} {detail}", file=sys.stdout, flush=True)

    def archive(self, task: str) -> None:
        """Move a finished task directory from active/ to done/."""
        self.done_dir.mkdir(parents=True, exist_ok=True)
        target = self.done_dir / task
        if target.exists():
            target = self.done_dir / f"{task}.{utcnow().strftime('%Y%m%dT%H%M%S')}"
        os.replace(self.task_dir(task), target)
