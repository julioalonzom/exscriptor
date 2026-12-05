"""Which exscriptor is running, and may it write to production?

A clone installed with ``pip install -e`` is the runtime of every job that
imports it, and its skills are linked from it too. When that clone sits on a
branch, carries an uncommitted edit, or lags ``origin/main``, every job runs
code nobody merged, or misses the screens that were merged, and nothing says
so. ``submit`` and ``upload_scans`` therefore refuse to run from such a clone,
and ``preflight`` stamps its report with the code that wrote it, so a report
from older code no longer lets a batch through.

Merged code is what counts, not the clone's branch: a checkout whose HEAD is
origin's main may write, however it got there. So when the shared clone is
another session's (dirty, or on its branch), stage from a pinned checkout of
origin's main by putting its ``src`` first on ``PYTHONPATH`` for both
preflight and submit; the refusal prints the commands.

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


def _pinned(root: Path) -> str:
    """How to stage from merged code without touching the checkout at ``root``."""
    pin = "~/code/exscriptor-wt/main-$(date +%Y%m%d%H%M)"
    return (f"if {root} is another session's, leave it and stage from a pinned checkout of origin's "
            f"main: PIN={pin}; git -C {root} fetch -q origin && "
            f"git -C {root} worktree add -q --detach $PIN origin/main; then run preflight and submit "
            f"with PYTHONPATH=$PIN/src")


def problems(root: Path = ROOT) -> list[str]:
    """Why this code may not write to production; empty when it may."""
    if not _is_clone(root):
        return []
    if changes := _git(root, "status", "--porcelain").splitlines():
        paths = [line.split(maxsplit=1)[1] for line in changes]  # _git strips the first line's lead
        named = ", ".join(paths[:8]) + (f" (+{len(paths) - 8} more)" if len(paths) > 8 else "")
        return [f"exscriptor at {root} has uncommitted changes: {named}. If they are yours, move them "
                f"to a branch in your own worktree and open a pull request; {_pinned(root)}"]
    try:
        remote = _git(root, "ls-remote", "origin", "refs/heads/main").split()[:1]
    except (subprocess.SubprocessError, OSError) as e:
        return [f"could not read origin's main to check exscriptor is current ({e})"]
    head = _git(root, "rev-parse", "HEAD")
    if remote == [head]:
        return []
    branch = subprocess.run(["git", "-C", str(root), "symbolic-ref", "--short", "-q", "HEAD"],
                            capture_output=True, text=True).stdout.strip()
    origin = remote[0][:8] if remote else "missing"
    if branch == "main":
        return [f"exscriptor's main at {root} is {head[:8]}, origin's is {origin}: "
                f"git -C {root} pull --ff-only (commits of your own go on a branch and a pull request)"]
    return [f"exscriptor at {root} runs {branch or 'a detached HEAD'} ({head[:8]}), not origin's main "
            f"({origin}); {_pinned(root)}"]
