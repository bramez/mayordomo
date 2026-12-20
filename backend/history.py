"""Historial persistente en SQLite: temperaturas y cambios de estado.

Tablas:
  - temperatures(ts, sensor, value): una muestra cada 30 s del sensor de ACS.
  - events(ts, device, kind, state, source): cada cambio de estado.
      kind = 'request' -> lo que pide el usuario (soft_status)
      kind = 'relay'   -> lo que hace realmente el relé (calculated_status)
      source = 'app' | 'boton' | 'programado' | 'automatico' | 'manual'
               | 'emergencia' | 'journal' (importado de logs antiguos)

Las marcas de tiempo se guardan en segundos Unix (UTC). Las agregaciones
por hora/día/mes se hacen en hora local (Europe/Madrid), respetando los
cambios de horario.
"""
import logging
import os
import sqlite3
import threading
import time
from datetime import date, datetime, timedelta

try:
    from zoneinfo import ZoneInfo
    LOCAL_TZ = ZoneInfo(os.environ.get("MAYORDOMO_TZ", "Europe/Madrid"))
except Exception:  # pragma: no cover - sin base de datos de zonas horarias
    LOCAL_TZ = None

logger = logging.getLogger("mayordomo")

# data/ vive en la raíz del proyecto (junto a backend/ y frontend/), no dentro de backend/
PROJECT_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DEFAULT_DB_PATH = os.path.join(PROJECT_ROOT, "data", "mayordomo.db")

REQUEST = "request"
RELAY = "relay"

VIEWS = ("day", "month", "year")
MAX_EVENTS_RETURNED = 500

SCHEMA = """
CREATE TABLE IF NOT EXISTS temperatures (
    ts     INTEGER NOT NULL,
    sensor TEXT    NOT NULL,
    value  REAL    NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_temperatures_sensor_ts ON temperatures (sensor, ts);

CREATE TABLE IF NOT EXISTS events (
    id     INTEGER PRIMARY KEY AUTOINCREMENT,
    ts     REAL    NOT NULL,
    device TEXT    NOT NULL,
    kind   TEXT    NOT NULL CHECK (kind IN ('request', 'relay')),
    state  INTEGER NOT NULL,
    source TEXT    NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_events_ts ON events (ts);
CREATE INDEX IF NOT EXISTS idx_events_device_kind_ts ON events (device, kind, ts);
"""


def _local(dt_naive):
    return dt_naive.replace(tzinfo=LOCAL_TZ) if LOCAL_TZ else dt_naive


def _ts(dt):
    return dt.timestamp()


class HistoryStore:
    def __init__(self, path=None):
        self.path = path or os.environ.get("MAYORDOMO_DB", DEFAULT_DB_PATH)
        os.makedirs(os.path.dirname(os.path.abspath(self.path)), exist_ok=True)
        self._lock = threading.Lock()
        self._conn = sqlite3.connect(self.path, check_same_thread=False)
        self._conn.row_factory = sqlite3.Row
        with self._lock:
            self._conn.execute("PRAGMA journal_mode=WAL")
            self._conn.execute("PRAGMA synchronous=NORMAL")
            self._conn.executescript(SCHEMA)
            self._conn.commit()

    # ------------------------------------------------------------------
    # Escritura
    # ------------------------------------------------------------------

    def record_temperature(self, sensor, value, ts=None):
        self._write(
            "INSERT INTO temperatures (ts, sensor, value) VALUES (?, ?, ?)",
            (int(ts if ts is not None else time.time()), sensor, float(value)),
        )

    def record_event(self, device, kind, state, source, ts=None):
        self._write(
            "INSERT INTO events (ts, device, kind, state, source) VALUES (?, ?, ?, ?, ?)",
            (ts if ts is not None else time.time(), device, kind, int(bool(state)), source),
        )

    def _write(self, sql, params):
        with self._lock:
            self._conn.execute(sql, params)
            self._conn.commit()

    def last_states(self):
        """Último estado registrado de cada (device, kind)."""
        with self._lock:
            rows = self._conn.execute(
                """SELECT e.device, e.kind, e.state FROM events e
                   JOIN (SELECT device, kind, MAX(id) AS id FROM events GROUP BY device, kind) last
                   ON e.id = last.id"""
            ).fetchall()
        return {(r["device"], r["kind"]): bool(r["state"]) for r in rows}

    def last_requests(self):
        """Última petición (soft_status) de cada dispositivo: {device: (estado, ts)}."""
        with self._lock:
            rows = self._conn.execute(
                """SELECT e.device, e.state, e.ts FROM events e
                   JOIN (SELECT device, MAX(id) AS id FROM events WHERE kind = ? GROUP BY device) last
                   ON e.id = last.id""",
                (REQUEST,),
            ).fetchall()
        return {r["device"]: (bool(r["state"]), r["ts"]) for r in rows}

    # ------------------------------------------------------------------
    # Lectura
    # ------------------------------------------------------------------

    def summary(self, view, anchor, devices, sensor, now=None):
        """Todo lo que necesita el dashboard para un periodo.

        view: 'day' (cubetas por hora), 'month' (por día) o 'year' (por mes).
        anchor: date dentro del periodo.
        """
        if view not in VIEWS:
            raise ValueError(f"view must be one of {VIEWS}")
        now = time.time() if now is None else now
        buckets = _buckets(view, anchor)
        start, end = buckets[0][1], buckets[-1][2]

        with self._lock:
            temperature = [
                self._temperature_bucket(sensor, key, label, b_start, b_end)
                for key, b_start, b_end, label in buckets
            ]
            relay = {d: self._intervals(d, RELAY, start, end, now) for d in devices}
            request = {d: self._intervals(d, REQUEST, start, end, now) for d in devices}
            events, events_total = self._events(start, end)
            # En la vista de día se envían también las lecturas una a una
            # (unas 2880) para la gráfica detallada con zoom.
            samples = self._temperature_samples(sensor, start, end) if view == "day" else None

        on_time = [
            {
                "key": key,
                "label": label,
                "start": b_start,
                "end": b_end,
                "seconds": {d: _overlap(relay[d], b_start, b_end) for d in devices},
                "request_seconds": {d: _overlap(request[d], b_start, b_end) for d in devices},
            }
            for key, b_start, b_end, label in buckets
        ]
        totals = {
            d: {
                "on_seconds": round(sum(e - s for s, e in relay[d])),
                "activations": sum(1 for s, _ in relay[d] if s > start),
                "request_seconds": round(sum(e - s for s, e in request[d])),
                "requests": sum(1 for s, _ in request[d] if s > start),
            }
            for d in devices
        }
        values = [b for b in temperature if b["count"]]
        return {
            "view": view,
            "anchor": anchor.isoformat(),
            "start": start,
            "end": end,
            "now": now,
            "temperature": temperature,
            "temperature_stats": {
                "min": min((b["min"] for b in values), default=None),
                "max": max((b["max"] for b in values), default=None),
                "avg": (sum(b["avg"] * b["count"] for b in values) / sum(b["count"] for b in values))
                if values else None,
            },
            "temperature_samples": samples,
            "on_time": on_time,
            "relay_periods": relay,
            "request_periods": request,
            "totals": totals,
            "events": events,
            "events_total": events_total,
        }

    def _temperature_bucket(self, sensor, key, label, start, end):
        row = self._conn.execute(
            "SELECT MIN(value), AVG(value), MAX(value), COUNT(*) FROM temperatures "
            "WHERE sensor = ? AND ts >= ? AND ts < ?",
            (sensor, start, end),
        ).fetchone()
        mn, avg, mx, count = row
        return {
            "key": key,
            "label": label,
            "start": start,
            "end": end,
            "min": mn,
            "avg": round(avg, 2) if avg is not None else None,
            "max": mx,
            "count": count,
        }

    def _temperature_samples(self, sensor, start, end):
        rows = self._conn.execute(
            "SELECT ts, value FROM temperatures WHERE sensor = ? AND ts >= ? AND ts < ? ORDER BY ts",
            (sensor, start, end),
        ).fetchall()
        return [[ts, value] for ts, value in rows]

    def _intervals(self, device, kind, start, end, now):
        """Intervalos [inicio, fin) en los que el estado estuvo a ON,
        recortados al periodo y sin pasar de 'now'."""
        end = min(end, now)
        if end <= start:
            return []
        prev = self._conn.execute(
            "SELECT state FROM events WHERE device = ? AND kind = ? AND ts < ? "
            "ORDER BY ts DESC, id DESC LIMIT 1",
            (device, kind, start),
        ).fetchone()
        rows = self._conn.execute(
            "SELECT ts, state FROM events WHERE device = ? AND kind = ? AND ts >= ? AND ts < ? "
            "ORDER BY ts, id",
            (device, kind, start, end),
        ).fetchall()

        intervals = []
        on_since = start if prev and prev["state"] else None
        for ts, state in rows:
            if state and on_since is None:
                on_since = ts
            elif not state and on_since is not None:
                if ts > on_since:
                    intervals.append([on_since, ts])
                on_since = None
        if on_since is not None and end > on_since:
            intervals.append([on_since, end])
        return intervals

    def _events(self, start, end):
        total = self._conn.execute(
            "SELECT COUNT(*) FROM events WHERE ts >= ? AND ts < ?", (start, end)
        ).fetchone()[0]
        rows = self._conn.execute(
            "SELECT ts, device, kind, state, source FROM events WHERE ts >= ? AND ts < ? "
            "ORDER BY ts DESC, id DESC LIMIT ?",
            (start, end, MAX_EVENTS_RETURNED),
        ).fetchall()
        return [
            {"ts": r["ts"], "device": r["device"], "kind": r["kind"],
             "state": bool(r["state"]), "source": r["source"]}
            for r in rows
        ], total


def _overlap(intervals, start, end):
    return round(sum(max(0, min(e, end) - max(s, start)) for s, e in intervals))


MONTHS_ES = ["ene", "feb", "mar", "abr", "may", "jun", "jul", "ago", "sep", "oct", "nov", "dic"]


def _buckets(view, anchor):
    """Lista de (key, inicio_ts, fin_ts, etiqueta) en hora local."""
    buckets = []
    if view == "day":
        day = datetime(anchor.year, anchor.month, anchor.day)
        for h in range(24):
            b_start = _local(day + timedelta(hours=h))
            b_end = _local(day + timedelta(hours=h + 1))
            buckets.append((b_start.strftime("%Y-%m-%dT%H"), _ts(b_start), _ts(b_end), f"{h:02d}h"))
    elif view == "month":
        d = date(anchor.year, anchor.month, 1)
        while d.month == anchor.month:
            nxt = d + timedelta(days=1)
            buckets.append((
                d.isoformat(),
                _ts(_local(datetime(d.year, d.month, d.day))),
                _ts(_local(datetime(nxt.year, nxt.month, nxt.day))),
                str(d.day),
            ))
            d = nxt
    else:
        for m in range(1, 13):
            nxt_year, nxt_month = (anchor.year + 1, 1) if m == 12 else (anchor.year, m + 1)
            buckets.append((
                f"{anchor.year}-{m:02d}",
                _ts(_local(datetime(anchor.year, m, 1))),
                _ts(_local(datetime(nxt_year, nxt_month, 1))),
                MONTHS_ES[m - 1],
            ))
    return buckets
