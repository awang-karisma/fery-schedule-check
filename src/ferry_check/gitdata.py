"""Keep the scraped data on its own orphan branch, checked out as a git worktree.

In GitHub Actions, ``actions/checkout`` leaves the token in the repo's git config, and
the worktree shares that config, so plain ``git push`` works with ``contents: write``.
"""

from __future__ import annotations

import logging
import subprocess
from pathlib import Path

log = logging.getLogger(__name__)

BOT_NAME = "github-actions[bot]"
BOT_EMAIL = "41898282+github-actions[bot]@users.noreply.github.com"


class GitError(RuntimeError):
    pass


def git(*args: str, cwd: Path, check: bool = True) -> subprocess.CompletedProcess:
    proc = subprocess.run(["git", *args], cwd=cwd, text=True, capture_output=True)
    if check and proc.returncode != 0:
        raise GitError(f"git {' '.join(args)} failed: {proc.stderr.strip() or proc.stdout.strip()}")
    return proc


class DataBranch:
    def __init__(self, repo: Path, path: Path, branch: str = "data", remote: str = "origin"):
        self.repo = Path(repo).resolve()
        self.path = Path(path).resolve()
        self.branch = branch
        self.remote = remote

    def remote_exists(self) -> bool:
        proc = git("ls-remote", "--exit-code", "--heads", self.remote, self.branch, cwd=self.repo, check=False)
        return proc.returncode == 0

    def checkout(self) -> None:
        """Check out the data branch at ``path``; create it as an orphan branch if it is new."""
        if (self.path / ".git").exists():
            log.info("Data worktree already at %s", self.path)
            if self.remote_exists():
                git("pull", "--ff-only", self.remote, self.branch, cwd=self.path)
            return
        if self.remote_exists():
            git("fetch", "--depth=1", self.remote, f"+refs/heads/{self.branch}:refs/remotes/{self.remote}/{self.branch}",
                cwd=self.repo)
            git("worktree", "add", "-B", self.branch, str(self.path), f"{self.remote}/{self.branch}", cwd=self.repo)
        else:
            log.info("Creating orphan branch %s", self.branch)
            git("worktree", "add", "--orphan", "-b", self.branch, str(self.path), cwd=self.repo)

    def commit_and_push(self, message: str, push: bool = True) -> bool:
        """Commit everything in the worktree. Returns True if a commit was made."""
        git("add", "-A", cwd=self.path)
        if git("diff", "--cached", "--quiet", cwd=self.path, check=False).returncode == 0:
            return False
        git("-c", f"user.name={BOT_NAME}", "-c", f"user.email={BOT_EMAIL}", "commit", "-q", "-m", message,
            cwd=self.path)
        if push:
            git("push", self.remote, f"HEAD:refs/heads/{self.branch}", cwd=self.path)
        return True
