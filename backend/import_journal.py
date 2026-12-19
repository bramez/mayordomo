"""Importa al historial los encendidos/apagados pedidos que quedaron en el
journal de systemd antes de que existiera la base de datos.

Uso:
    sudo journalctl -u mayordomo -o short-unix --no-pager \
        | /opt/virtualenvs/mayordomo/bin/python3 backend/import_journal.py

Solo se importan eventos de tipo 'request' (estado pedido), con
source='journal': el estado real de los relés no se registraba antes.
Es idempotente: borra lo importado previamente y no importa nada posterior
al primer evento registrado en directo por el servicio.
"""
import re
import sys

from devices import DEVICES
from history import REQUEST, HistoryStore

DEVICE_RE = re.compile(r"^(\d+\.\d+) .*INFO Device (\w+) (?:turned (on|off)|toggled to (True|False))")
START_RE = re.compile(r"^(\d+\.\d+) .*systemd\[1\]: Started mayordomo service")
NAMES = [d["name"] for d in DEVICES]


def parse(lines):
    """Genera (ts, device, state). Al arrancar el servicio todo queda apagado."""
    for line in lines:
        if m := START_RE.match(line):
            for name in NAMES:
                yield float(m.group(1)), name, False
        elif m := DEVICE_RE.match(line):
            ts, name, on_off, toggled = m.groups()
            yield float(ts), name, (on_off == "on") if on_off else (toggled == "True")


def main():
    store = HistoryStore()
    conn = store._conn
    with store._lock:
        conn.execute("DELETE FROM events WHERE source = 'journal'")
        first_live = conn.execute("SELECT MIN(ts) FROM events").fetchone()[0]
        conn.commit()

    state = {name: False for name in NAMES}
    rows = []
    for ts, name, new_state in parse(sys.stdin):
        if first_live is not None and ts >= first_live:
            break
        if state.get(name) != new_state:
            state[name] = new_state
            rows.append((ts, name, REQUEST, int(new_state), "journal"))

    with store._lock:
        conn.executemany("INSERT INTO events (ts, device, kind, state, source) VALUES (?, ?, ?, ?, ?)", rows)
        conn.commit()
    print(f"Importados {len(rows)} cambios de estado desde el journal")


if __name__ == "__main__":
    main()
