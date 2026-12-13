"""scripts/guardrail.py: which changes wait for the maintainer."""
import importlib.util
import json
import subprocess
import sys
from pathlib import Path

SCRIPT = Path(__file__).parents[1] / "scripts" / "guardrail.py"
spec = importlib.util.spec_from_file_location("guardrail", SCRIPT)
guardrail = importlib.util.module_from_spec(spec)
spec.loader.exec_module(guardrail)


def test_what_the_checks_stand_on_is_a_guardrail():
    held = [".github/workflows/tests.yml", "scripts/prove.py", "scripts/review.py", "AGENTS.md",
            "CONTRIBUTING.md", "docs/review.md", "pyproject.toml", "tests/conftest.py",
            "tests/test_pipeline.py", "tests/test_prove.py", "tests/test_guardrail.py", "tests/test_house.py",
            "tests/test_skills.py",
            "tests/fixtures/sample-work/decisions.tsv", "src/exscriptor/spelling-map.tsv"]
    assert guardrail.touched(held) == sorted(held)


def test_ordinary_work_merges_on_its_checks():
    free = ["src/exscriptor/expand.py", "tests/test_expand.py", "skills/translation/SKILL.md", "README.md",
            "tests/fixtures/sample-expected/edition/pg-009.md", "docs/house-rules-and-prompts.md"]
    assert guardrail.touched(free) == []


def test_removing_a_test_waits_for_the_maintainer():
    files = [
        {"filename": "tests/test_alignment.py", "status": "removed"},
        {"filename": "tests/test_new.py", "previous_filename": "tests/test_expand.py", "status": "renamed"},
        {"filename": "tests/test_assemble.py", "status": "modified",
         "patch": "@@\n-def test_joins_a_hyphen():\n-    assert x\n+def test_space():\n"},
    ]
    assert guardrail.removed_tests(files) == [
        "tests/test_alignment.py (removed)", "tests/test_expand.py (renamed)",
        "tests/test_assemble.py::test_joins_a_hyphen (removed)"]


def test_adding_or_editing_a_test_is_not_removing_one():
    files = [
        {"filename": "tests/test_new.py", "status": "added", "patch": "+def test_a():\n+    pass\n"},
        {"filename": "tests/test_expand.py", "status": "modified",
         "patch": "@@\n-def test_b(x):\n+def test_b(x, y):\n+def test_c():\n"},
        {"filename": "tests/fixtures/x.json", "status": "removed"},
    ]
    assert guardrail.removed_tests(files) == []


def run(*args, files=()):
    stdin = "".join(json.dumps(f) + "\n" for f in files)
    return subprocess.run([sys.executable, str(SCRIPT), *args], input=stdin, capture_output=True, text=True)


def test_a_guardrail_waits_until_approved():
    src = {"filename": "src/exscriptor/expand.py", "status": "modified"}
    agents = {"filename": "AGENTS.md", "status": "modified"}
    assert run(files=[src]).returncode == 0
    held = run(files=[src, agents])
    assert held.returncode == 1 and "AGENTS.md" in held.stderr
    assert run("--approved", files=[agents]).returncode == 0
    gone = run(files=[{"filename": "tests/test_alignment.py", "status": "removed"}])
    assert gone.returncode == 1 and "tests/test_alignment.py (removed)" in gone.stderr


def test_guardrail_enforces_maintainer_actor_on_approval_label(tmp_path):
    """Issue #30: a bot adding maintainer-approved is rejected; only the maintainer passes."""
    agents = {"filename": "AGENTS.md", "status": "modified"}
    bot_events = tmp_path / "bot.jsonl"
    bot_events.write_text(json.dumps({
        "event": "labeled",
        "label": {"name": "maintainer-approved"},
        "actor": {"login": "exscriptor-agent[bot]"},
    }) + "\n")
    res_bot = run("--events", str(bot_events), "--maintainer", "julioalonzom", files=[agents])
    assert res_bot.returncode == 1 and "exscriptor-agent[bot]" in res_bot.stderr

    # Bot added it, then removed, then maintainer added it -> PASS.
    ok_events = tmp_path / "ok.jsonl"
    ok_events.write_text("\n".join(json.dumps(e) for e in [
        {"event": "labeled", "label": {"name": "maintainer-approved"}, "actor": {"login": "exscriptor-agent[bot]"}},
        {"event": "unlabeled", "label": {"name": "maintainer-approved"}, "actor": {"login": "julioalonzom"}},
        {"event": "labeled", "label": {"name": "maintainer-approved"}, "actor": {"login": "julioalonzom"}},
    ]) + "\n")
    res_ok = run("--events", str(ok_events), "--maintainer", "julioalonzom", files=[agents])
    assert res_ok.returncode == 0 and "julioalonzom" in res_ok.stdout

    # Maintainer removed it -> WAIT.
    removed = tmp_path / "removed.jsonl"
    removed.write_text("\n".join(json.dumps(e) for e in [
        {"event": "labeled", "label": {"name": "maintainer-approved"}, "actor": {"login": "julioalonzom"}},
        {"event": "unlabeled", "label": {"name": "maintainer-approved"}, "actor": {"login": "julioalonzom"}},
    ]) + "\n")
    res_rem = run("--events", str(removed), "--maintainer", "julioalonzom", files=[agents])
    assert res_rem.returncode == 1 and "was removed" in res_rem.stderr


def test_a_pull_request_from_outside_the_project_waits_for_the_maintainer():
    src = {"filename": "src/exscriptor/expand.py", "status": "modified"}
    ours = run("--head-repo", "julioalonzom/exscriptor", "--base-repo", "julioalonzom/exscriptor", files=[src])
    assert ours.returncode == 0
    fork = run("--head-repo", "someone/exscriptor", "--base-repo", "julioalonzom/exscriptor", files=[src])
    assert fork.returncode == 1 and "opened from someone/exscriptor" in fork.stderr
    gone = run("--head-repo", "", "--base-repo", "julioalonzom/exscriptor", files=[src])  # the fork was deleted
    assert gone.returncode == 1 and "outside julioalonzom/exscriptor" in gone.stderr
