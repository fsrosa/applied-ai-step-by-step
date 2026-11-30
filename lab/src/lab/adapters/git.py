"""Lab commit and dirty-tree detection via the `git` CLI."""

from __future__ import annotations

import subprocess
from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path

LEDGER = "lab/spend.jsonl"


class GitCli:
    def __init__(
        self,
        repo: Path,
        paths: Sequence[str] = ("lab/", "contract/"),
        exclude: Sequence[str] = (LEDGER,),
    ) -> None:
        self.repo = repo
        self.paths = paths
        self.exclude = exclude

    def _git(self, *args: str) -> str | None:
        try:
            out = subprocess.run(
                ["git", "-C", str(self.repo), *args],
                check=True,
                capture_output=True,
                text=True,
            )
        except (OSError, subprocess.CalledProcessError):
            return None
        return out.stdout

    def head_commit(self) -> str | None:
        out = self._git("rev-parse", "HEAD")
        return out.strip() if out else None

    def is_dirty(self) -> bool:
        """Uncommitted or untracked changes under lab/ or contract/. The spend ledger is
        excluded: every run appends to it. Unknown (no git) counts as dirty."""
        pathspec = [*self.paths, *(f":(exclude){p}" for p in self.exclude)]
        out = self._git("status", "--porcelain", "--untracked-files=normal", "--", *pathspec)
        if out is None:
            return True
        return bool(out.strip())


@dataclass
class StaticGit:
    commit: str | None = "0" * 40
    dirty: bool = False

    def head_commit(self) -> str | None:
        return self.commit

    def is_dirty(self) -> bool:
        return self.dirty
