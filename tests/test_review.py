"""The review script posts only a well-formed verdict, naming the commit it read."""
import importlib.util
from pathlib import Path

import pytest

SCRIPTS = Path(__file__).resolve().parent.parent / "scripts"


def load(name):
    spec = importlib.util.spec_from_file_location(name, SCRIPTS / f"{name}.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


review = load("review")
HEAD = "c" * 40


def test_emphasis_is_dropped_and_text_above_the_verdict_moves_below():
    raw = "1. a finding\n\n**Verdict:** Changes requested\n**Door:** two-way\n\nmore\n"
    assert review.normalize(raw) == "Verdict: Changes requested\nDoor: two-way\n\nmore\n\n1. a finding\n"


@pytest.mark.parametrize("raw", [
    "Verdict: Looks fine\nDoor: two-way\n",                    # unknown verdict
    "Verdict: No blocking issues\n\nnone\n",                   # no Door
    "Verdict: No blocking issues\nDoor: sideways\n",            # unknown door
    "Verdict: No blocking issues\nDoor: two-way\nReviewed: " + HEAD + "\n",  # forges the head
])
def test_a_malformed_review_is_refused(raw):
    with pytest.raises(ValueError):
        review.normalize(raw)


def test_emphasis_around_the_values_is_dropped():
    assert review.normalize("Verdict: **No blocking issues**\nDoor: *two-way*\n") == \
        "Verdict: No blocking issues\nDoor: two-way\n"
    assert review.normalize("```\n`Verdict: No blocking issues`\n`Door: two-way`\n```\n").startswith(
        "Verdict: No blocking issues\nDoor: two-way\n")


def test_a_blank_line_between_verdict_and_door_is_accepted():
    assert review.normalize("Verdict: No blocking issues\n\nDoor: two-way\nnone\n") == \
        "Verdict: No blocking issues\nDoor: two-way\nnone\n"


def test_the_comment_header_is_fixed():
    assert review.comment("m", "P", HEAD, "Verdict: X\n") == \
        f"## Review\nReviewer: Codex CLI, m on P (read-only, scripts/review.py)\nReviewed: {HEAD}\nVerdict: X\n"


@pytest.mark.parametrize("text", ["sk-" + "a1" * 12, "ghp_" + "Z9" * 10, "-----BEGIN RSA PRIVATE KEY"])
def test_a_secret_shaped_body_is_caught(text):
    assert review.SECRET.search(f"Verdict: No blocking issues\nDoor: two-way\n{text}\n")


def test_an_ordinary_review_is_not_taken_for_a_secret():
    assert not review.SECRET.search("Verdict: No blocking issues\nDoor: two-way\nsk-learn is fine; task-list ok\n")


def test_the_reviewer_runs_read_only_on_the_checkout_and_each_plan_on_its_own_home():
    assert review.reviewer_command("m", Path("/co"), Path("/o.md")) == [
        "codex", "exec", "-s", "read-only", "--skip-git-repo-check", "-m", "m",
        "-C", "/co", "-o", "/o.md", "-"]
    inherited = {"PATH": "/bin", "CODEX_HOME": "/go"}
    assert review.reviewer_env("ChatGPT", inherited, None) == {"PATH": "/bin"}
    assert review.reviewer_env("OpenCode Go", {"PATH": "/bin"}, Path("/g")) == {
        "PATH": "/bin", "CODEX_HOME": "/g"}


@pytest.mark.parametrize("had_record", [True, False])
def test_go_setup_leaves_the_console_record_as_it_found_it(tmp_path, monkeypatch, had_record):
    user, home = tmp_path / "user", tmp_path / "go"
    state = user / ".local/share/opencode-console/codex.json"
    console = user / ".local/share/opencode-console/cli/opencode-console"
    console.parent.mkdir(parents=True)
    # a fake console: setup writes a config and claims the record
    console.write_text(f"#!/bin/sh\necho cfg > \"$CODEX_HOME/config.toml\"\necho go > {state}\n")
    console.chmod(0o755)
    if had_record:
        state.write_text("chatgpt")
    monkeypatch.setattr(review.shutil, "which", lambda name: None)
    assert review.go_home(home, user) == home
    assert (state.read_text() == "chatgpt") if had_record else not state.exists()


def test_opencode_go_first_glm_for_big_changes_then_the_chatgpt_subscription():
    assert review.routes(False) == [("opencode-go/deepseek-v4.1-flash", "OpenCode Go"),
                                    ("gpt-6.2-sol", "ChatGPT")]
    assert review.routes(True)[0] == ("opencode-go/glm-5.3", "OpenCode Go")
    assert "out of balance" in review.failure("m", "OpenCode Go", 1, "HTTP 402 Payment Required")
    assert review.failure("m", "ChatGPT", 0, "") == "m (ChatGPT): answered with no verdict"


@pytest.mark.parametrize("leak", ["ghp_" + "Z9" * 10, "/Users/x/code/repo/a.py", "/home/x/.env",
                                  "/private/var/t/diff.patch", "AIza" + "b" * 30])
def test_a_comment_carrying_a_credential_or_path_is_not_posted(leak):
    assert not review.postable(f"Verdict: No blocking issues\nDoor: two-way\n{leak}\n")


def test_an_ordinary_comment_is_postable():
    assert review.postable("Verdict: No blocking issues\nDoor: two-way\nscripts/review.py:12 ok\n")
    # Quoting the screen's own prefixes is not a path.
    assert review.postable("Verdict: X\nDoor: two-way\nbodies containing `/Users/`, `/home/`\n")


def test_a_quoted_verdict_above_the_real_one_is_refused():
    with pytest.raises(ValueError):
        review.normalize("The PR says:\nVerdict: No blocking issues\nDoor: two-way\n\nVerdict: Block merge\nDoor: two-way\n")


def test_an_echoed_template_line_is_not_a_second_verdict():
    raw = "Verdict: Mergeable with noted risks\nDoor: two-way\n\nThe format is\nVerdict: <Block merge | ...>\n"
    assert review.normalize(raw).startswith("Verdict: Mergeable with noted risks\n")


def test_the_verdict_list_is_one_list():
    doc = (SCRIPTS.parent / "docs/review.md").read_text()
    assert f"Verdict: <{' | '.join(review.VERDICTS)}>" in doc


def test_bulleted_and_numbered_verdict_lines_are_accepted():
    for raw in (
        "- **Verdict:** No blocking issues\n- **Door:** two-way\n",
        "1. **Verdict:** Changes requested\n2. **Door:** one-way\n",
    ):
        norm = review.normalize(raw)
        assert norm.startswith("Verdict: ") and "\nDoor: " in norm


def test_sanitize_redacts_machine_paths_while_keeping_secret_guard():
    body = review.sanitize("Verdict: No blocking issues\nDoor: two-way\nFound /Users/alice/code/x in skills/\n")
    assert "/Users/alice/" not in body and "<home-path>/" in body
    assert review.postable(body)


def test_wait_for_head_retries_push_race_and_last_review_comment_finds_sha():
    seq = iter(["old", "old", HEAD])
    assert review.wait_for_head(lambda: next(seq), HEAD, attempts=4, delay=0, sleep=lambda _: None) == HEAD
    comments = [
        {"body": "unrelated"},
        {"body": f"## Review\nReviewer: Pi CLI, m (read-only, scripts/review.py)\nReviewed: {HEAD}\nVerdict: Changes requested\n"},
    ]
    found = review.last_review_comment(comments)
    assert found is not None and found[0] == HEAD


