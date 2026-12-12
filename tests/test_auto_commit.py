import importlib.util
import subprocess
from pathlib import Path

HOOK = Path(__file__).resolve().parents[1] / ".claude" / "hooks" / "auto_commit.py"
spec = importlib.util.spec_from_file_location("auto_commit", HOOK)
auto_commit = importlib.util.module_from_spec(spec)
spec.loader.exec_module(auto_commit)


def git(repo: Path, *args: str) -> str:
    return subprocess.run(["git", "-C", str(repo), *args], capture_output=True, text=True,
                          encoding="utf-8", check=True).stdout.strip()


def clone(remote: Path, path: Path) -> Path:
    subprocess.run(["git", "clone", "-q", str(remote), str(path)], check=True)
    git(path, "config", "user.email", "test@example.com")
    git(path, "config", "user.name", "test")
    return path


def commit(repo: Path, name: str, text: str) -> None:
    (repo / name).write_text(text, encoding="utf-8")
    git(repo, "add", name)
    git(repo, "commit", "-q", "-m", f"add {name}")


def setup(tmp_path: Path) -> tuple[Path, Path, Path]:
    remote = tmp_path / "remote.git"
    subprocess.run(["git", "init", "-q", "--bare", "-b", "main", str(remote)], check=True)
    seed = clone(remote, tmp_path / "seed")
    git(seed, "checkout", "-q", "-b", "main")
    commit(seed, "README", "seed")
    git(seed, "push", "-q", "-u", "origin", "main")
    return remote, clone(remote, tmp_path / "a"), clone(remote, tmp_path / "b")


def test_push_rebases_when_remote_moved(tmp_path):
    remote, a, b = setup(tmp_path)
    commit(b, "other.md", "from cloud")
    git(b, "push", "-q")
    commit(a, "rule.md", "local edit")

    assert auto_commit.push_with_retry(str(a)) is True
    log = git(remote, "log", "--format=%s", "main")
    assert "add rule.md" in log and "add other.md" in log


def test_push_gives_up_on_conflict_and_leaves_clean_tree(tmp_path):
    remote, a, b = setup(tmp_path)
    commit(b, "same.md", "cloud version")
    git(b, "push", "-q")
    commit(a, "same.md", "local version")

    assert auto_commit.push_with_retry(str(a)) is False
    assert git(a, "status", "--porcelain") == ""
    assert not (a / ".git" / "rebase-merge").exists()
    assert "add same.md" in git(a, "log", "--format=%s", "-1")
