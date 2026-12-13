#!/usr/bin/env python3
"""May this pull request merge without the maintainer? CI's `guardrail` check.

    gh api repos/OWNER/REPO/pulls/N/files --paginate --jq '.[]' \
        | python3 scripts/guardrail.py [--approved]

It reads the pull request's files, one JSON object per line, as GitHub's
API lists them (filename, status, previous_filename, patch).

Everything else merges on its own once its checks are green: the tests, the
proof check (scripts/prove.py) and the sample job (tests/test_pipeline.py)
are the review. These paths are what those checks stand on, so a change to
them waits for the maintainer: CI and these scripts, the rules agents
follow (AGENTS.md, CONTRIBUTING.md, the review instructions), dependencies
and test configuration, the sample job's inputs, and the spelling list,
whose rows no test can judge. So does removing a test: deleting or renaming
a test file, or dropping a test function. The proof check sees a pull
request add tests, never take them away; a test made weaker in place is
the one gap left, and the sample job and preflight are what stand behind it.

So does a pull request opened from outside the project (a fork): whatever it
touches, it is the maintainer's to merge.

`--approved` means the pull request carries the `maintainer-approved` label,
which an agent adds only when the maintainer said yes in its conversation.
The workflow removes the label on every push, so a yes covers the head it
was given for. CI runs main's copy of this script (pull_request_target), so
a pull request cannot loosen the check that judges it.
"""
from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path

MAINTAINER = "julioalonzom"
APPROVAL_LABEL = "maintainer-approved"

GUARDRAILS = re.compile(
    r"^(\.github/|scripts/|AGENTS\.md$|CONTRIBUTING\.md$|docs/review\.md$"
    r"|pyproject\.toml$|uv\.lock$|(.*/)?(conftest\.py|pytest\.ini|tox\.ini|setup\.cfg)$"
    r"|tests/test_(prove|guardrail|pipeline|review|house|skills|app_token)\.py$|tests/fixtures/sample-work/"
    r"|src/exscriptor/spelling-map\.tsv$)")


TEST_FILE = re.compile(r"^tests/(.*/)?test_[^/]*\.py$")
TEST_DEF = re.compile(r"^([+-])\s*(?:async\s+)?def\s+(test_\w+)", re.M)


def touched(changed: list[str]) -> list[str]:
    return sorted(f for f in changed if GUARDRAILS.search(f))


def removed_tests(files: list[dict]) -> list[str]:
    """Test files deleted or renamed, and test functions dropped (a name on a
    removed diff line that no added line brings back)."""
    out = []
    for f in files:
        name = f["filename"]
        if f.get("status") in ("removed", "renamed") and TEST_FILE.match(f.get("previous_filename") or name):
            out.append(f"{f.get('previous_filename') or name} ({f['status']})")
        elif TEST_FILE.match(name):
            lines = TEST_DEF.findall(f.get("patch") or "")
            dropped = {n for s, n in lines if s == "-"} - {n for s, n in lines if s == "+"}
            out += [f"{name}::{n} (removed)" for n in sorted(dropped)]
    return out


def approved_by_maintainer(events: list[dict], maintainer: str = MAINTAINER) -> tuple[bool, str]:
    """Verify the latest `maintainer-approved` label event was performed by `maintainer` (#30)."""
    for ev in reversed(events):
        kind = ev.get("event")
        if kind not in ("labeled", "unlabeled"):
            continue
        if (ev.get("label") or {}).get("name") != APPROVAL_LABEL:
            continue
        if kind == "unlabeled":
            return False, f"label {APPROVAL_LABEL!r} was removed"
        actor = (ev.get("actor") or {}).get("login") or ""
        if actor == maintainer:
            return True, actor
        return False, f"label {APPROVAL_LABEL!r} was added by {actor!r}, not maintainer {maintainer!r}"
    return False, f"label {APPROVAL_LABEL!r} is not present"


def _load_events(path: Path) -> list[dict]:
    raw = path.read_text(encoding="utf-8").strip()
    if not raw:
        return []
    if raw.startswith("["):
        return json.loads(raw)
    return [json.loads(line) for line in raw.splitlines() if line.strip()]


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--approved", action="store_true", help="legacy flag: maintainer-approved label present")
    ap.add_argument("--events", type=Path, help="PR issue events JSON/JSONL to verify label actor (#30)")
    ap.add_argument("--maintainer", default=MAINTAINER, help="GitHub login allowed to approve guardrails")
    ap.add_argument("--head-repo", default="", help="the repository the pull request's branch lives in")
    ap.add_argument("--base-repo", default="", help="this repository")
    args = ap.parse_args()

    files = [json.loads(line) for line in sys.stdin if line.strip()]
    paths = [p for f in files for p in (f["filename"], f.get("previous_filename")) if p]
    hits = touched(paths) + removed_tests(files)
    if args.head_repo != args.base_repo:
        # the checks prove a change works, not that it is well meant, and this code holds the agent token
        hits.append(f"opened from {args.head_repo or 'a deleted fork'}, outside {args.base_repo}")
    if not hits:
        print("PASS: touches no guardrail; it merges when its checks are green.")
        return
    listing = "\n  ".join(hits)
    if args.events is not None:
        ok, detail = approved_by_maintainer(_load_events(args.events), args.maintainer)
        if ok:
            print(f"PASS: maintainer {detail!r} approved this head. Guardrails touched:\n  {listing}")
            return
        sys.exit(f"WAIT FOR THE MAINTAINER ({detail}): this pull request touches guardrails:\n  {listing}\n"
                 f"Only {args.maintainer!r} may add the {APPROVAL_LABEL!r} label.")
    if args.approved:
        print(f"PASS: the maintainer approved this head. Guardrails touched:\n  {listing}")
        return
    sys.exit(f"WAIT FOR THE MAINTAINER: this pull request touches guardrails:\n  {listing}\n"
             "Ask the maintainer; on their yes, add the label maintainer-approved.")


if __name__ == "__main__":
    main()
