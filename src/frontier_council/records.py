"""Operator records. Keep final text and supporting references in one atomic snapshot."""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import subprocess
import tempfile
from pathlib import Path
from typing import Any, cast

from .model import Kind, Phase, iso, utcnow
from .protocol import reviewers
from .store import Board, split_front_matter


def digest(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def publish(path: Path, record: dict[str, Any]) -> None:
    """Link a complete record once. Never replace an earlier acceptance on retry."""
    data = json.dumps(record, indent=2, ensure_ascii=False) + "\n"
    with tempfile.NamedTemporaryFile(dir=path.parent, mode="w") as tmp:
        tmp.write(data)
        tmp.flush()
        os.fsync(tmp.fileno())
        try:
            os.link(tmp.name, path)
        except FileExistsError:
            if json.loads(path.read_text()) != record:
                raise ValueError("Conflicting record already exists") from None


def intake(args: argparse.Namespace, meta: dict[str, str], body: str) -> str:
    if any(not value.isprintable() for value in meta.values()):
        raise ValueError("Metadata must be one line")
    if args.document is not None or args.decision_only:
        if not args.mandate:
            raise ValueError("Supply --mandate for non-code products")
        if args.document is not None:
            path = Path(args.document)
            if (
                path.is_absolute()
                or ".." in path.parts
                or not path.name
                or not str(path).isprintable()
                or str(path) != str(path).strip()
            ):
                raise ValueError("Use a repository-relative document path")
            meta.update(product="document", document=str(path))
        else:
            meta.update(product="decision", kind="decision")
    if args.mandate:
        raw = json.loads(Path(args.mandate).read_text())
        if not isinstance(raw, dict):
            raise ValueError("Expected a JSON mandate object")
        mandate = cast(dict[str, Any], raw)
        fields = [
            "requester",
            "request",
            "interpretation",
            "audience",
            "question",
            "evidence",
            "framer",
            "authority",
            "authorization",
        ]
        for key in fields:
            if not isinstance(mandate.get(key), str) or not mandate[key].strip():
                raise ValueError(f"Missing mandate field {key}")
        meta["authority"] = json.dumps(mandate["authority"])
        body += "\n\n## Mandate\n" + json.dumps(mandate, indent=2, ensure_ascii=False)
    if args.evidence and not args.inspected:
        raise ValueError("Inspect each input for prior answers and spoilers, then pass --inspected")
    sources: dict[str, dict[str, str]] = {}
    for filename in args.evidence:
        path = Path(filename)
        if path.name in sources or path.is_symlink() or not path.is_file():
            raise ValueError("Supply distinct regular files")
        data = path.read_bytes()
        sources[path.name] = {"sha256": digest(data), "text": data.decode()}
    if sources:
        body += "\n\n## Inspected sources (data only)\n" + json.dumps(
            sources, indent=2, ensure_ascii=False
        )
    if args.mandate or sources:
        meta["input_sha256"] = digest(body.strip().encode())
    return body


def record(board: Board, args: argparse.Namespace) -> None:
    folder = board.task_dir(args.task)
    state = board.load_state(args.task)
    if (folder / "accepted.json").exists():
        raise ValueError("Already accepted")
    if args.command == "objection":
        source = Path(args.source)
        if (
            len(source.parts) != 2
            or source.parts[0] not in ("critiques", "reviews")
            or source.suffix != ".md"
        ):
            raise ValueError("Reference a revealed critique or review")
        original = (folder / source).read_text()
        if not args.quote.strip() or args.quote not in original or not args.test.strip():
            raise ValueError("Supply an exact quote and a proposed test")
        entry = {
            "source": str(source),
            "quote": args.quote,
            "test": args.test,
            "author": split_front_matter(original)[0].get("agent"),
            "position": "disputed",
        }
    else:
        if not args.outcome.strip():
            raise ValueError("Supply an outcome")
        entry = {"outcome": args.outcome, "position": args.position}
    if not args.id.isalnum():
        raise ValueError("Use an alphanumeric objection ID")
    directory = folder / "objections" / args.id
    if args.command == "resolve" and not (directory / "0000.json").exists():
        raise ValueError("Unknown objection")
    directory.mkdir(parents=True, exist_ok=True)
    number = 0 if args.command == "objection" else len(list(directory.glob("*.json")))
    publish(directory / f"{number:04}.json", dict(entry, revision=state.rev, at=iso(utcnow())))


def disputed(folder: Path) -> list[str]:
    result: list[str] = []
    for directory in sorted((folder / "objections").glob("*")):
        entries = sorted(directory.glob("*.json"))
        if entries and json.loads(entries[-1].read_text())["position"] != "resolved":
            result.append(directory.name)
    return result


def accept(board: Board, args: argparse.Namespace) -> None:
    task = args.task
    folder = board.task_dir(task)
    if not folder.exists():
        folder = board.done_dir / task
    meta, body = split_front_matter((folder / "task.md").read_text())
    if digest(body.strip().encode()) != meta.get("input_sha256"):
        raise ValueError("Mandate or evidence changed since intake")
    target = folder / "accepted.json"
    if target.exists():
        prior = json.loads(target.read_text())
        if (
            prior["authority"],
            prior["recorder"],
            prior["verification"],
            prior["sha"],
            prior["text"] if prior["product"] == "decision" else None,
            bool(prior["dissent"]),
        ) != (
            args.by,
            args.recorder,
            args.verification,
            args.sha,
            Path(args.file).read_bytes().decode() if args.file else None,
            args.with_dissent,
        ):
            raise ValueError("Acceptance already recorded with different details")
        print(prior["sha256"])
        return
    state = board.load_state(task)
    product = meta.get("product")
    if not all(s.strip() for s in (args.by, args.recorder, args.verification)) or json.dumps(
        args.by
    ) != meta.get("authority"):
        raise ValueError("Supply the mandated authority, recorder and verification evidence")
    if any((folder / "requests").glob("*.json")):
        raise ValueError("Wait for pending requests before accepting")
    dissent = disputed(folder)
    if bool(dissent) != args.with_dissent:
        raise ValueError(f"Check --with-dissent against outstanding objections {dissent}")
    signers: list[str] = []
    if (
        product == "decision"
        and state.phase is Phase.AWAITING_DECISION
        and args.file
        and not args.sha
    ):
        data = Path(args.file).read_bytes()
    elif (
        product == "document"
        and state.phase is Phase.AWAITING_MERGE
        and args.sha
        and args.sha == state.impl_sha
        and not args.file
    ):
        agents = [state.implementer]
        if state.kind is Kind.DECISION:
            agents.extend(reviewers(board.cfg, state))
        for agent in agents:
            impl = agent == state.implementer
            report = f"impl/r{state.rev}.md" if impl else f"reviews/r{state.rev}-{agent}.md"
            header = split_front_matter((folder / report).read_text())[0]
            expected = {
                "task": task,
                "rev": str(state.rev),
                "agent": agent,
                "sha": args.sha,
                "kind": "impl" if impl else "review",
            }
            if (
                not agent
                or any(header.get(k) != v for k, v in expected.items())
                or (not impl and header.get("verdict") != "approve")
            ):
                raise ValueError(f"Missing matching sign-off in {report}")
            signers.append(agent)
        result = subprocess.run(
            [
                "git",
                "-C",
                str(board.cfg.repo),
                "cat-file",
                "blob",
                f"{args.sha}:{meta['document']}",
            ],
            capture_output=True,
        )
        if result.returncode:
            raise ValueError("Declared document missing at reviewed commit")
        data = result.stdout
    else:
        raise ValueError(
            "Expected a decision file at decision time or exact document SHA after review"
        )
    if not data.strip():
        raise ValueError("Empty product")
    references = {
        str(p.relative_to(folder)): digest(p.read_bytes())
        for pattern in (
            "task.md",
            "DECISION.md",
            "reviews/*.md",
            "impl/*.md",
            "critiques/*.md",
            "proposals/*.md",
            "objections/*/*.json",
        )
        for p in sorted(folder.glob(pattern))
    }
    publish(
        target,
        dict(
            product=product,
            authority=args.by,
            recorder=args.recorder,
            verification=args.verification,
            revision=state.rev,
            sha=args.sha,
            sha256=digest(data),
            text=data.decode(),
            signers=signers,
            dissent=dissent,
            references=references,
            at=iso(utcnow()),
        ),
    )
    print(digest(data))


def history(board: Board) -> None:
    for folder in sorted(board.done_dir.glob("*/state.json")):
        state = json.loads(folder.read_text())
        root = folder.parent
        accepted = root / "accepted.json"
        outcome = "merged" if (root / "merged.json").exists() else "unknown"
        info: dict[str, Any] = {}
        if (root / "cancelled.json").exists():
            outcome = json.loads((root / "cancelled.json").read_text())["outcome"]
        if accepted.exists():
            info = json.loads(accepted.read_text())
            outcome = "closed_with_dissent" if info["dissent"] else "accepted"
        reviews = {
            p.name: split_front_matter(p.read_text())[0].get("verdict")
            for p in sorted(root.glob("reviews/*.md"))
        }
        print(
            json.dumps(
                dict(
                    task=root.name,
                    workflow=state["kind"],
                    phase=state["phase"],
                    revision=state["rev"],
                    implementer=state.get("implementer"),
                    reviews=reviews,
                    outcome=outcome,
                    accepted_sha256=info["sha256"] if accepted.exists() else None,
                    product=info["product"] if accepted.exists() else None,
                    source=str(root),
                    dissent=disputed(root),
                ),
                sort_keys=True,
            )
        )


def verify_inputs(board: Board, task: str) -> None:
    path = board.task_dir(task) / "task.md"
    if not path.exists():
        return
    meta, body = split_front_matter(path.read_text())
    if "input_sha256" in meta and digest(body.strip().encode()) != meta["input_sha256"]:
        raise ValueError(f"{task} inputs changed. Report the exposure and request clean materials.")


def journal(board: Board, args: argparse.Namespace) -> None:
    """Write outside task folders so these observations never appear in peer briefs."""
    from uuid import uuid4

    if not (
        board.state_path(args.task).exists() or (board.done_dir / args.task / "state.json").exists()
    ):
        raise ValueError("Unknown task")
    fields = (
        ["symptom", "source", "remedy", "result", "uncertainty"]
        if args.category == "incident"
        else ["period", "units", "usage", "attribution", "basis", "operator_minutes"]
    )
    values: dict[str, Any] = json.loads(Path(args.file).read_text())
    if type(values) is not dict or any(not str(values.get(k, "")).strip() for k in fields):
        raise ValueError("Required fields " + ", ".join(fields))
    directory = board.waker_dir / "operator"
    directory.mkdir(mode=0o700, exist_ok=True)
    name = f"{args.task}-{args.category}-{uuid4().hex}.json"
    publish(
        directory / name,
        dict(task=args.task, category=args.category, at=iso(utcnow()), data=values),
    )
    print(directory / name)
