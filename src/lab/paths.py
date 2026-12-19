"""Where the lab keeps its files, relative to the project folder."""
from __future__ import annotations

import os
from pathlib import Path
from typing import Literal


class ProjectPaths:
    def __init__(self, root: Path):
        self.root = Path(root)

    @property
    def config_file(self) -> Path:
        return self.root / "config" / "lab.toml"

    def candles_dir(self, source: Literal["kite", "synthetic"]) -> Path:
        return self.root / "data" / source

    @property
    def runs_dir(self) -> Path:
        return self.root / "runs"

    @property
    def trials_db(self) -> Path:
        return self.root / "runs" / "trials.sqlite"

    @property
    def session_file(self) -> Path:
        override = os.environ.get("LAB_SESSION_FILE")
        return Path(override) if override else Path.home() / ".lab" / "kite_session.json"
