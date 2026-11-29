"""Which exscriptor is running, and may it write to production?

A clone installed with ``pip install -e`` is the runtime of every job that
imports it, and its skills are linked from it too. When that clone sits on a
branch, carries an uncommitted edit, or lags ``origin/main``, every job runs
code nobody merged, or misses the screens that were merged, and nothing says
so. ``submit`` and ``upload_scans`` therefore refuse to run from such a clone,
and ``preflight`` stamps its report with the code that wrote it, so a report
from older code no longer lets a batch through.

An install that is not a clone (``pip install git+…@<commit>``, as the cloud
worker does) is immutable and pinned on purpose; its pin is the release
lock's job, so it passes.
"""
from __future__ import annotations

import json
import subprocess
from importlib import metadata
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]


def _git(root: Path, *args: str, timeout: float = 20) -> str:
    return subprocess.run(["git", "-C", str(root), *args], capture_output=True, text=True,
                          check=True, timeout=timeout).stdout.strip()


def _is_clone(root: Path) -> bool:
    return (root / ".git").exists()


def identity(root: Path = ROOT) -> str | None:
    """The running code: its commit, ``+dirty`` when the clone has changes; None when unknown."""
    if _is_clone(root):
        head = _git(root, "rev-parse", "HEAD")
        return head + ("+dirty" if _git(root, "status", "--porcelain") else "")
    try:
        url = json.loads(metadata.distribution("exscriptor").read_text("direct_url.json") or "{}")
    except (metadata.PackageNotFoundError, json.JSONDecodeError):
        return None
    return (url.get("vcs_info") or {}).get("commit_id")


def problems(root: Path = ROOT) -> list[str]:
    """Why this code may not write to production; empty when it may."""
    if not _is_clone(root):
        return []
    fix = f"the clone at {root} runs every job that imports it"
    if changes := _git(root, "status", "--porcelain"):
        return [f"exscriptor has uncommitted changes ({len(changes.splitlines())} file(s)); {fix}, so "
                f"move them to a branch in your own worktree and open a pull request"]
    branch = subprocess.run(["git", "-C", str(root), "symbolic-ref", "--short", "-q", "HEAD"],
                            capture_output=True, text=True).stdout.strip()
    if branch != "main":
        return [f"exscriptor is on {branch or 'a detached HEAD'}, not main; {fix}: "
                f"git -C {root} switch main && git -C {root} pull --ff-only"]
    try:
        remote = _git(root, "ls-remote", "origin", "refs/heads/main").split()[:1]
    except (subprocess.SubprocessError, OSError) as e:
        return [f"could not read origin's main to check exscriptor is current ({e})"]
    head = _git(root, "rev-parse", "HEAD")
    if remote != [head]:
        return [f"exscriptor's main is {head[:8]}, origin's is {remote[0][:8] if remote else 'missing'}; "
                f"{fix}: git -C {root} pull --ff-only (commits of your own go on a branch and a pull request)"]
    return []
