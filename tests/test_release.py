"""Production writes run only from a clean clone at origin's main."""
import subprocess

import pytest

from exscriptor import release


def git(root, *args):
    return subprocess.run(["git", "-C", str(root), *args], check=True, capture_output=True, text=True).stdout.strip()


def commit(root, name):
    (root / name).write_text(name)
    git(root, "add", name)
    git(root, "-c", "user.name=t", "-c", "user.email=t@t", "commit", "-qm", name)


@pytest.fixture
def clone(tmp_path):
    """A clone of a local origin, both at one commit on main."""
    seed = tmp_path / "seed"
    seed.mkdir()
    git(seed, "init", "-q", "-b", "main")
    commit(seed, "a")
    git(tmp_path, "clone", "-q", "--bare", str(seed), "origin.git")
    git(tmp_path, "clone", "-q", str(tmp_path / "origin.git"), "clone")
    return tmp_path / "clone", seed


def test_a_clean_clone_at_origins_main_may_write(clone):
    root, _ = clone
    assert release.problems(root) == []
    assert release.identity(root) == git(root, "rev-parse", "HEAD")


def test_an_uncommitted_edit_is_refused_and_marks_the_identity(clone):
    root, _ = clone
    (root / "a").write_text("edited")
    assert "uncommitted" in release.problems(root)[0]
    assert release.identity(root).endswith("+dirty")


def test_the_refusal_names_each_changed_path_and_the_pinned_route(clone):
    root, _ = clone
    (root / "a").write_text("edited")
    (root / "new_file.py").write_text("x")
    problem = release.problems(root)[0]
    assert "uncommitted changes: a, new_file.py." in problem
    assert "worktree add -q --detach $PIN origin/main" in problem
    assert "PYTHONPATH=$PIN/src" in problem


def test_a_branch_is_refused(clone):
    root, _ = clone
    git(root, "switch", "-qc", "fix/x")
    commit(root, "b")
    problem = release.problems(root)[0]
    assert "runs fix/x" in problem and "not origin's main" in problem
    assert "PYTHONPATH=$PIN/src" in problem


def test_a_detached_checkout_at_origins_main_may_write(clone):
    root, _ = clone
    git(root, "switch", "-q", "--detach", "origin/main")
    assert release.problems(root) == []


def test_a_pinned_worktree_may_write_while_the_shared_clone_is_busy(clone, tmp_path):
    root, _ = clone
    pin = tmp_path / "pin"
    git(root, "worktree", "add", "-q", "--detach", str(pin), "origin/main")
    git(root, "switch", "-qc", "fix/x")
    commit(root, "b")
    (root / "a").write_text("edited")
    assert release.problems(root)
    assert release.problems(pin) == []
    assert release.identity(pin) == git(pin, "rev-parse", "HEAD")


def test_a_clone_behind_origin_is_refused(clone, tmp_path):
    root, seed = clone
    commit(seed, "b")
    git(seed, "push", "-q", str(tmp_path / "origin.git"), "main")
    assert "pull --ff-only" in release.problems(root)[0]


def test_a_clone_ahead_of_origin_is_refused(clone):
    root, _ = clone
    commit(root, "b")
    assert "origin's is" in release.problems(root)[0]


def test_an_installed_release_is_not_a_clone_and_passes(tmp_path):
    assert release.problems(tmp_path) == []
