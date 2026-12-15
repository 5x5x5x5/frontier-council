"""Thin wrappers over the git CLI. Every call names its repository or worktree."""

from __future__ import annotations

import subprocess
from pathlib import Path


class GitError(RuntimeError):
    pass


def _git(cwd: Path, *args: str, check: bool = True) -> subprocess.CompletedProcess[str]:
    result = subprocess.run(
        ["git", "-C", str(cwd), *args], capture_output=True, text=True, check=False
    )
    if check and result.returncode != 0:
        raise GitError(f"git {' '.join(args)} in {cwd}: {result.stderr.strip()}")
    return result


def tip(cwd: Path, ref: str) -> str:
    return _git(cwd, "rev-parse", "--verify", f"{ref}^{{commit}}").stdout.strip()


def head(worktree: Path) -> str:
    return tip(worktree, "HEAD")


def current_branch(worktree: Path) -> str | None:
    """The checked-out branch, or None when HEAD is detached."""
    result = _git(worktree, "symbolic-ref", "-q", "--short", "HEAD", check=False)
    return result.stdout.strip() or None


def status(worktree: Path) -> str:
    """Porcelain status. An empty string means a clean worktree."""
    return _git(worktree, "status", "--porcelain").stdout.strip()


def tracked_changes(worktree: Path) -> str:
    """Porcelain status of tracked files only. Untracked files are ignored."""
    return _git(worktree, "status", "--porcelain", "--untracked-files=no").stdout.strip()


def is_ancestor(cwd: Path, older: str, newer: str) -> bool:
    return _git(cwd, "merge-base", "--is-ancestor", older, newer, check=False).returncode == 0


def branch_exists(cwd: Path, branch: str) -> bool:
    ref = f"refs/heads/{branch}"
    return _git(cwd, "show-ref", "--verify", "-q", ref, check=False).returncode == 0


def start_branch(worktree: Path, branch: str, base: str) -> None:
    """Check out `branch` in the worktree, creating it from `base` if needed. Safe to repeat."""
    if current_branch(worktree) == branch:
        return
    if branch_exists(worktree, branch):
        _git(worktree, "switch", branch)
    else:
        _git(worktree, "switch", "-c", branch, base)


def detach(worktree: Path, ref: str) -> None:
    _git(worktree, "switch", "--detach", ref)


def diff(cwd: Path, base: str, sha: str) -> str:
    return _git(cwd, "diff", f"{base}...{sha}").stdout


def ahead_count(cwd: Path, base: str, sha: str) -> int:
    return int(_git(cwd, "rev-list", "--count", f"{base}..{sha}").stdout.strip())


def delete_merged_branch(cwd: Path, branch: str) -> None:
    _git(cwd, "branch", "-d", branch, check=False)


def merge_no_commit(repo: Path, sha: str) -> bool:
    """Start a merge without committing. Returns False and aborts on conflict."""
    result = _git(repo, "merge", "--no-commit", "--no-ff", sha, check=False)
    if result.returncode != 0:
        _git(repo, "merge", "--abort", check=False)
        return False
    return True


def merge_in_progress(repo: Path) -> bool:
    return _git(repo, "rev-parse", "-q", "--verify", "MERGE_HEAD", check=False).returncode == 0


def commit_merge(repo: Path, message: str) -> None:
    _git(repo, "commit", "-m", message)


def abort_merge(repo: Path) -> None:
    _git(repo, "merge", "--abort", check=False)
