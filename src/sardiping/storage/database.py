"""SQLite storage in ``%LOCALAPPDATA%\\BlueShrimp\\SardiPing``: settings, events, outages, speed tests, aggregates.

* migrations: ``PRAGMA user_version`` against ``MIGRATIONS``; a base written by a newer version is left untouched;
* a damaged file is never deleted: it is renamed ``*.corrupt-<date>`` and a fresh base is created;
* WAL journal: a hard stop leaves a consistent base, and ``recover()`` closes the outages the crash left open;
* individual probes are never stored: one record per minute (``aggregates``), folded into hourly records after
  ``detail_days`` and purged after ``history_days``.
"""

from __future__ import annotations

import csv
import io
import json
import sqlite3
import threading
from datetime import datetime
from pathlib import Path
from typing import Any

from ..models.records import Aggregate, Event, Outage, SpeedResult

MIGRATIONS: list[str] = [
    """
    CREATE TABLE kv (key TEXT PRIMARY KEY, value TEXT NOT NULL);
    CREATE TABLE events (id INTEGER PRIMARY KEY AUTOINCREMENT, ts REAL NOT NULL, kind TEXT NOT NULL,
        severity TEXT NOT NULL, title TEXT NOT NULL, detail TEXT NOT NULL DEFAULT '', data TEXT NOT NULL DEFAULT '{}');
    CREATE INDEX events_ts ON events(ts);
    CREATE TABLE outages (id INTEGER PRIMARY KEY AUTOINCREMENT, start REAL NOT NULL, end REAL, kind TEXT NOT NULL,
        reason TEXT NOT NULL DEFAULT '', truncated INTEGER NOT NULL DEFAULT 0);
    CREATE INDEX outages_start ON outages(start);
    CREATE TABLE speedtests (id INTEGER PRIMARY KEY AUTOINCREMENT, ts REAL NOT NULL, kind TEXT NOT NULL,
        status TEXT NOT NULL, provider TEXT NOT NULL DEFAULT '', server TEXT NOT NULL DEFAULT '', down_bps REAL,
        up_bps REAL, ping_ms REAL, jitter_ms REAL, peak_bps REAL, bytes_down INTEGER NOT NULL DEFAULT 0,
        bytes_up INTEGER NOT NULL DEFAULT 0, duration_s REAL NOT NULL DEFAULT 0, method TEXT NOT NULL DEFAULT '',
        warnings TEXT NOT NULL DEFAULT '[]', error TEXT NOT NULL DEFAULT '');
    CREATE INDEX speedtests_ts ON speedtests(ts);
    CREATE TABLE aggregates (bucket TEXT NOT NULL, ts REAL NOT NULL, covered_s REAL NOT NULL, samples INTEGER NOT NULL,
        lost INTEGER NOT NULL, lat_avg REAL, lat_max REAL, lat_min REAL, jitter REAL, rx_avg REAL, tx_avg REAL,
        rx_max REAL, tx_max REAL, PRIMARY KEY (bucket, ts));
    """,
]
SCHEMA_VERSION = len(MIGRATIONS)
EVENT_COLS = "id, ts, kind, severity, title, detail, data"
OUTAGE_COLS = "id, start, end, kind, reason, truncated"
SPEED_COLS = ("id, ts, kind, status, provider, server, down_bps, up_bps, ping_ms, jitter_ms, peak_bps, bytes_down, "
              "bytes_up, duration_s, method, warnings, error")  # fmt: skip
AGG_COLS = "ts, covered_s, samples, lost, lat_avg, lat_max, lat_min, jitter, rx_avg, tx_avg, rx_max, tx_max"


class StorageError(RuntimeError):
    """The database cannot be used (written by a newer version, locked, unreadable folder)."""


def _wavg(pairs: list[tuple[float | None, float]]) -> float | None:
    total = sum(w for v, w in pairs if v is not None)
    return None if total <= 0 else sum(v * w for v, w in pairs if v is not None) / total


class Database:
    def __init__(self, path: Path) -> None:
        self.path = path
        self.recovered_from: Path | None = None
        self._lock = threading.RLock()
        path.parent.mkdir(parents=True, exist_ok=True)
        try:
            self._conn = self._open()
        except sqlite3.OperationalError as exc:
            raise StorageError(f"Impossible d'ouvrir la base de données ({exc}). Elle n'a pas été modifiée.") from exc
        except sqlite3.DatabaseError:
            self._conn = self._quarantine_and_reopen()

    # --- opening -------------------------------------------------------------------------------------------------
    def _open(self) -> sqlite3.Connection:
        conn = sqlite3.connect(self.path, isolation_level=None, check_same_thread=False)
        try:
            if conn.execute("PRAGMA quick_check").fetchone()[0] != "ok":
                raise sqlite3.DatabaseError("integrity check failed")
            version = conn.execute("PRAGMA user_version").fetchone()[0]
            if version > SCHEMA_VERSION:
                conn.close()
                raise StorageError(f"Les données de {self.path} viennent d'une version plus récente de SardiPing.")
            conn.execute("PRAGMA journal_mode=WAL")
            conn.execute("PRAGMA synchronous=NORMAL")
            for number in range(version, SCHEMA_VERSION):  # each migration is atomic with its version bump
                conn.executescript(f"BEGIN;{MIGRATIONS[number]}PRAGMA user_version = {number + 1};COMMIT;")
        except (sqlite3.DatabaseError, StorageError):
            conn.close()
            raise
        return conn

    def _quarantine_and_reopen(self) -> sqlite3.Connection:
        stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
        target = self.path.with_name(f"{self.path.name}.corrupt-{stamp}")
        self.path.replace(target)
        self.recovered_from = target
        return self._open()

    def close(self) -> None:
        with self._lock:
            self._conn.close()

    def _all(self, sql: str, params: tuple[Any, ...] = ()) -> list[tuple[Any, ...]]:
        with self._lock:
            return self._conn.execute(sql, params).fetchall()

    def _run(self, sql: str, params: tuple[Any, ...] = ()) -> int:
        with self._lock:
            return int(self._conn.execute(sql, params).lastrowid or 0)

    # --- key / value ---------------------------------------------------------------------------------------------
    def kv_get(self, key: str, default: Any = None) -> Any:
        rows = self._all("SELECT value FROM kv WHERE key = ?", (key,))
        if not rows:
            return default
        try:
            return json.loads(rows[0][0])
        except json.JSONDecodeError:
            return default  # an unreadable value is a missing one

    def kv_set(self, key: str, value: Any) -> None:
        self._run(
            "INSERT INTO kv(key, value) VALUES(?, ?) ON CONFLICT(key) DO UPDATE SET value = excluded.value",
            (key, json.dumps(value, ensure_ascii=False)),
        )

    # --- events --------------------------------------------------------------------------------------------------
    def add_event(self, event: Event) -> int:
        event.id = self._run(
            "INSERT INTO events(ts, kind, severity, title, detail, data) VALUES(?, ?, ?, ?, ?, ?)",
            (
                event.ts,
                event.kind,
                event.severity,
                event.title,
                event.detail,
                json.dumps(event.data, ensure_ascii=False),
            ),
        )
        return event.id

    def events(
        self, since: float = 0, until: float = 1e12, kinds: tuple[str, ...] = (), limit: int = 500
    ) -> list[Event]:
        where: str = "ts >= ? AND ts <= ?"
        params: list[Any] = [since, until]
        if kinds:
            where += f" AND kind IN ({','.join('?' * len(kinds))})"  # only "?" placeholders are formatted in
            params += kinds
        rows = self._all(
            f"SELECT {EVENT_COLS} FROM events WHERE {where} ORDER BY ts DESC, id DESC LIMIT ?",  # nosec B608
            (*params, limit),
        )
        return [Event(r[1], r[2], r[3], r[4], r[5], json.loads(r[6] or "{}"), r[0]) for r in rows]

    # --- outages -------------------------------------------------------------------------------------------------
    def add_outage(self, outage: Outage) -> int:
        outage.id = self._run(
            "INSERT INTO outages(start, end, kind, reason, truncated) VALUES(?, ?, ?, ?, ?)",
            (outage.start, outage.end, outage.kind, outage.reason, int(outage.truncated)),
        )
        return outage.id

    def update_outage(self, outage: Outage) -> None:
        self._run(
            "UPDATE outages SET end = ?, kind = ?, reason = ?, truncated = ? WHERE id = ?",
            (outage.end, outage.kind, outage.reason, int(outage.truncated), outage.id),
        )

    def outages(self, since: float = 0, until: float = 1e12, limit: int = 500) -> list[Outage]:
        """Outages that overlap ``[since, until]``, newest first."""
        rows = self._all(
            f"SELECT {OUTAGE_COLS} FROM outages WHERE start <= ? AND COALESCE(end, ?) >= ? ORDER BY start DESC LIMIT ?",  # nosec B608
            (until, until, since, limit),
        )
        return [Outage(r[1], r[2], r[3], r[4], bool(r[5]), r[0]) for r in rows]

    def last_outage(self) -> Outage | None:
        found = self.outages(limit=1)
        return found[0] if found else None

    def recover(self, now: float) -> int:
        """After a hard stop: outages left open are closed at the last heartbeat, flagged as truncated.

        Returns how many were closed. The time the application was not running is never counted as an outage.
        """
        alive = float(self.kv_get("heartbeat", now) or now)
        rows = self._all("SELECT id, start FROM outages WHERE end IS NULL")
        for outage_id, start in rows:
            self._run(
                "UPDATE outages SET end = ?, truncated = 1 WHERE id = ?", (max(start, min(alive, now)), outage_id)
            )
        return len(rows)

    # --- speed tests ---------------------------------------------------------------------------------------------
    def add_speed(self, r: SpeedResult) -> int:
        r.id = self._run(
            f"INSERT INTO speedtests({SPEED_COLS.replace('id, ', '', 1)}) VALUES({','.join('?' * 16)})",  # nosec B608
            (r.ts, r.kind, r.status, r.provider, r.server, r.down_bps, r.up_bps, r.ping_ms, r.jitter_ms, r.peak_bps,
             r.bytes_down, r.bytes_up, r.duration_s, r.method, json.dumps(r.warnings, ensure_ascii=False), r.error),
        )  # fmt: skip
        return r.id

    def speeds(self, since: float = 0, until: float = 1e12, kind: str = "", limit: int = 200) -> list[SpeedResult]:
        where: str = "ts >= ? AND ts <= ?"
        params: list[Any] = [since, until]
        if kind:
            where, params = where + " AND kind = ?", [*params, kind]
        rows = self._all(
            f"SELECT {SPEED_COLS} FROM speedtests WHERE {where} ORDER BY ts DESC, id DESC LIMIT ?",  # nosec B608
            (*params, limit),
        )
        return [
            SpeedResult(
                r[1],
                r[2],
                r[3],
                r[4],
                r[5],
                r[6],
                r[7],
                r[8],
                r[9],
                r[10],
                r[11],
                r[12],
                r[13],
                r[14],
                json.loads(r[15] or "[]"),
                r[16],
                r[0],
            )  # fmt: skip
            for r in rows
        ]

    def bytes_used_since(self, since: float) -> int:
        """Bytes moved by active tests since ``since`` (the daily budget counts them all)."""
        rows = self._all("SELECT COALESCE(SUM(bytes_down + bytes_up), 0) FROM speedtests WHERE ts >= ?", (since,))
        return int(rows[0][0])

    # --- aggregates ----------------------------------------------------------------------------------------------
    def add_aggregate(self, a: Aggregate, bucket: str = "m") -> None:
        self._run(
            f"INSERT OR REPLACE INTO aggregates(bucket, {AGG_COLS}) VALUES(?, {','.join('?' * 12)})",  # nosec B608
            (bucket, a.ts, a.covered_s, a.samples, a.lost, a.lat_avg, a.lat_max, a.lat_min, a.jitter, a.rx_avg, a.tx_avg,
             a.rx_max, a.tx_max),
        )  # fmt: skip

    def aggregates(self, since: float = 0, until: float = 1e12, bucket: str = "m") -> list[Aggregate]:
        rows = self._all(
            f"SELECT {AGG_COLS} FROM aggregates WHERE bucket = ? AND ts >= ? AND ts <= ? ORDER BY ts",  # nosec B608
            (bucket, since, until),
        )
        return [Aggregate(*r) for r in rows]

    def fold_and_purge(self, now: float, detail_days: int, history_days: int) -> None:
        """Minute records older than ``detail_days`` become hourly records; everything older than ``history_days`` goes."""
        cutoff = int((now - detail_days * 86400) // 3600) * 3600  # whole hours only
        minutes = self.aggregates(0, cutoff - 1, "m")
        hours: dict[float, list[Aggregate]] = {}
        for a in minutes:
            hours.setdefault(a.ts // 3600 * 3600, []).append(a)
        with self._lock:
            self._conn.execute("BEGIN")
            try:
                for hour, group in hours.items():
                    answered = [(a.lat_avg, float(a.samples - a.lost)) for a in group]
                    covered = [(a.rx_avg, a.covered_s) for a in group]
                    covered_tx = [(a.tx_avg, a.covered_s) for a in group]

                    def best(values: list[float | None], fn: Any) -> float | None:
                        real = [v for v in values if v is not None]
                        return fn(real) if real else None

                    self.add_aggregate(
                        Aggregate(hour, sum(a.covered_s for a in group), sum(a.samples for a in group), sum(a.lost for a in group),
                                  _wavg(answered), best([a.lat_max for a in group], max), best([a.lat_min for a in group], min),
                                  _wavg([(a.jitter, float(a.samples)) for a in group]), _wavg(covered), _wavg(covered_tx),
                                  best([a.rx_max for a in group], max), best([a.tx_max for a in group], max)),
                        "h",
                    )  # fmt: skip
                self._conn.execute("DELETE FROM aggregates WHERE bucket = 'm' AND ts < ?", (cutoff,))
                horizon = now - history_days * 86400
                for sql in ("DELETE FROM aggregates WHERE ts < ?", "DELETE FROM events WHERE ts < ?",
                            "DELETE FROM speedtests WHERE ts < ?", "DELETE FROM outages WHERE end IS NOT NULL AND end < ?"):  # fmt: skip
                    self._conn.execute(sql, (horizon,))
                self._conn.execute("COMMIT")
            except BaseException:
                self._conn.execute("ROLLBACK")
                raise

    # --- statistics over a period -----------------------------------------------------------------------------------
    def period_stats(self, since: float, until: float) -> dict[str, Any]:
        """Availability and averages over ``[since, until]`` from the recorded aggregates, outages and tests."""
        merged = self.aggregates(since, until, "m") + self.aggregates(
            since, until, "h"
        )  # folding is by whole hours: no overlap
        covered = sum(a.covered_s for a in merged)
        outages = self.outages(since, until)
        outage_s = sum(
            max(0.0, min(o.end if o.end is not None else until, until) - max(o.start, since)) for o in outages
        )
        samples = sum(a.samples for a in merged)
        return {
            "since": since, "until": until, "monitored_s": covered, "outage_s": outage_s, "outages": len(outages),
            "availability_pct": None if covered <= 0 else round(100.0 * max(0.0, 1 - outage_s / covered), 3),
            "loss_pct": None if samples == 0 else round(100.0 * sum(a.lost for a in merged) / samples, 3),
            "latency_avg_ms": _wavg([(a.lat_avg, float(a.samples - a.lost)) for a in merged]),
            "latency_max_ms": max((a.lat_max for a in merged if a.lat_max is not None), default=None),
            "rx_avg_bps": _wavg([(a.rx_avg, a.covered_s) for a in merged]),
            "tx_avg_bps": _wavg([(a.tx_avg, a.covered_s) for a in merged]),
            "speedtests": len(self.speeds(since, until, limit=10_000)),
        }  # fmt: skip

    # --- export --------------------------------------------------------------------------------------------------
    def export(self, what: str, since: float, until: float, fmt: str) -> str:
        """``what``: events | outages | speedtests | aggregates; ``fmt``: csv | json. Returns the text."""
        if what == "events":
            records = [
                e.to_dict() | {"data": json.dumps(e.data, ensure_ascii=False)}
                for e in self.events(since, until, limit=100_000)
            ]
        elif what == "outages":
            records = [o.to_dict() for o in self.outages(since, until, limit=100_000)]
        elif what == "speedtests":
            records = [
                s.to_dict() | {"warnings": "; ".join(s.warnings)} for s in self.speeds(since, until, limit=100_000)
            ]
        elif what == "aggregates":
            records = [a.to_dict() for a in self.aggregates(since, until, "m") + self.aggregates(since, until, "h")]
        else:
            raise ValueError(f"unknown export: {what}")
        if fmt == "json":
            return json.dumps(records, ensure_ascii=False, indent=2)
        if fmt != "csv":
            raise ValueError(f"unknown format: {fmt}")
        out = io.StringIO()
        if records:
            writer = csv.DictWriter(out, fieldnames=list(records[0]), lineterminator="\n")
            writer.writeheader()
            for record in records:
                writer.writerow({k: _csv_safe(v) for k, v in record.items()})
        return out.getvalue()


def _csv_safe(value: Any) -> Any:
    """A text starting with ``=``, ``+``, ``-`` or ``@`` would run as a formula in a spreadsheet: neutralise it."""
    return "'" + value if isinstance(value, str) and value[:1] in ("=", "+", "-", "@") else value
