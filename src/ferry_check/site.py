"""Assemble the GitHub Pages site: the static front end plus the current data files."""

from __future__ import annotations

import shutil
from pathlib import Path

from ferry_check.store import CHANGES, SCHEDULES

DATA_FILES = (SCHEDULES, CHANGES)


def build_site(web_dir: Path, data_dir: Path, out_dir: Path) -> Path:
    web_dir, data_dir, out_dir = Path(web_dir), Path(data_dir), Path(out_dir)
    if out_dir.exists():
        shutil.rmtree(out_dir)
    shutil.copytree(web_dir, out_dir)
    for name in DATA_FILES:
        src = data_dir / name
        if src.exists():
            shutil.copy2(src, out_dir / name)
    (out_dir / ".nojekyll").touch()
    return out_dir
