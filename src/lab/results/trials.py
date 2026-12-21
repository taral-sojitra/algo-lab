"""The trial register: every run is recorded, so a 'winner' is judged against how many tries it took."""
from __future__ import annotations

import hashlib
import json
import sqlite3
import subprocess
from collections.abc import Mapping
from dataclasses import dataclass
from datetime import date, datetime
from pathlib import Path


def _canonical(params: Mapping) -> str:
    return json.dumps(dict(params), sort_keys=True)


def _params_hash(params: Mapping) -> str:
    return hashlib.sha256(_canonical(params).encode()).hexdigest()


def variant_key(strategy: str, params: Mapping) -> str:
    return f"{strategy}:{_params_hash(params)[:12]}"


def code_version(repo_root: Path) -> str:
    def git(*args: str) -> str:
        return subprocess.run(["git", "-C", str(repo_root), *args], capture_output=True, text=True,
                              check=True, timeout=10).stdout.strip()
    try:
        head = git("rev-parse", "--short", "HEAD")
        dirty = git("status", "--porcelain")
    except (subprocess.CalledProcessError, FileNotFoundError, subprocess.TimeoutExpired):
        return "unknown"
    return f"{head}-dirty" if dirty else head


def new_run_id(now: datetime, strategy: str, params: Mapping, runs_root: Path) -> str:
    base = f"{now:%Y%m%d-%H%M%S}-{strategy}-{_params_hash(params)[:6]}"
    candidate, n = base, 2
    while (Path(runs_root) / candidate).exists():
        candidate, n = f"{base}-{n}", n + 1
    return candidate


@dataclass(frozen=True)
class TrialRecord:
    run_id: str
    created_at: datetime
    strategy: str
    params: dict
    symbol: str
    data_source: str
    data_start: date
    data_end: date
    code_version: str
    holdout_unlocked: bool
    unlock_reason: str | None
    config_sha256: str
    metrics: dict
    report_path: str


@dataclass(frozen=True)
class TrialRow(TrialRecord):
    variant_key: str = ""


_COLUMNS = ("run_id", "created_at", "strategy", "params_json", "variant_key", "symbol", "data_source",
            "data_start", "data_end", "code_version", "holdout_unlocked", "unlock_reason", "config_sha256",
            "metrics_json", "report_path")


class TrialRegister:
    def __init__(self, db_path: Path):
        self.db_path = Path(db_path)
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        with self._connect() as con:
            con.execute(
                "CREATE TABLE IF NOT EXISTS runs (run_id TEXT PRIMARY KEY, created_at TEXT NOT NULL, "
                "strategy TEXT NOT NULL, params_json TEXT NOT NULL, variant_key TEXT NOT NULL, "
                "symbol TEXT NOT NULL, data_source TEXT NOT NULL, data_start TEXT NOT NULL, "
                "data_end TEXT NOT NULL, code_version TEXT NOT NULL, holdout_unlocked INTEGER NOT NULL, "
                "unlock_reason TEXT, config_sha256 TEXT NOT NULL, metrics_json TEXT NOT NULL, "
                "report_path TEXT NOT NULL)")
            con.execute("CREATE TABLE IF NOT EXISTS meta (key TEXT PRIMARY KEY, value TEXT NOT NULL)")

    def _connect(self) -> sqlite3.Connection:
        return sqlite3.connect(self.db_path)

    def record(self, rec: TrialRecord) -> None:
        values = (rec.run_id, rec.created_at.isoformat(), rec.strategy, _canonical(rec.params),
                  variant_key(rec.strategy, rec.params), rec.symbol, rec.data_source,
                  rec.data_start.isoformat(), rec.data_end.isoformat(), rec.code_version,
                  int(rec.holdout_unlocked), rec.unlock_reason, rec.config_sha256,
                  json.dumps(rec.metrics, sort_keys=True), rec.report_path)
        with self._connect() as con:
            con.execute(f"INSERT INTO runs ({', '.join(_COLUMNS)}) VALUES ({', '.join('?' * len(_COLUMNS))})", values)

    def pin_holdout(self, holdout_start: date) -> date:
        """The first hold-out start ever used is stored; later config edits cannot move it."""
        with self._connect() as con:
            con.execute("INSERT OR IGNORE INTO meta (key, value) VALUES ('holdout_start', ?)",
                        (holdout_start.isoformat(),))
            return date.fromisoformat(con.execute("SELECT value FROM meta WHERE key = 'holdout_start'").fetchone()[0])

    def _count(self, sql: str, *args) -> int:
        with self._connect() as con:
            return int(con.execute(sql, args).fetchone()[0])

    def count_variants(self, strategy: str, data_source: str) -> int:
        return self._count("SELECT COUNT(DISTINCT variant_key) FROM runs WHERE strategy = ? AND data_source = ?",
                           strategy, data_source)

    def count_all_variants(self, data_source: str) -> int:
        """Distinct settings of every strategy ever tried on this data: the lab-wide count of tries."""
        return self._count("SELECT COUNT(DISTINCT variant_key) FROM runs WHERE data_source = ?", data_source)

    def count_runs(self, strategy: str, data_source: str) -> int:
        return self._count("SELECT COUNT(*) FROM runs WHERE strategy = ? AND data_source = ?", strategy, data_source)

    def count_unlocks(self, data_source: str) -> int:
        """Hold-out openings by any strategy: a peek with one strategy informs all the others."""
        return self._count("SELECT COUNT(*) FROM runs WHERE data_source = ? AND holdout_unlocked = 1", data_source)

    def list_runs(self, strategy: str | None = None, limit: int = 50) -> list[TrialRow]:
        sql = f"SELECT {', '.join(_COLUMNS)} FROM runs"
        args: tuple = ()
        if strategy:
            sql += " WHERE strategy = ?"
            args = (strategy,)
        sql += " ORDER BY created_at DESC, rowid DESC LIMIT ?"
        with self._connect() as con:
            rows = con.execute(sql, (*args, limit)).fetchall()
        out = []
        for r in rows:
            d = dict(zip(_COLUMNS, r))
            out.append(TrialRow(
                run_id=d["run_id"], created_at=datetime.fromisoformat(d["created_at"]), strategy=d["strategy"],
                params=json.loads(d["params_json"]), symbol=d["symbol"], data_source=d["data_source"],
                data_start=date.fromisoformat(d["data_start"]), data_end=date.fromisoformat(d["data_end"]),
                code_version=d["code_version"], holdout_unlocked=bool(d["holdout_unlocked"]),
                unlock_reason=d["unlock_reason"], config_sha256=d["config_sha256"],
                metrics=json.loads(d["metrics_json"]), report_path=d["report_path"],
                variant_key=d["variant_key"]))
        return out
