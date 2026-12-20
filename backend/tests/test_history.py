from datetime import date, datetime

import pytest

from devices import ACS, CALDERA, JORDI
from history import LOCAL_TZ, RELAY, REQUEST, HistoryStore
from mayordomo_service import MayordomoService


def ts(y, m, d, h=0, mi=0):
    return datetime(y, m, d, h, mi, tzinfo=LOCAL_TZ).timestamp()


@pytest.fixture
def store(tmp_path):
    return HistoryStore(str(tmp_path / "h.db"))


def test_day_view_has_24_hourly_buckets_with_temperature_stats(store):
    store.record_temperature(ACS, 40.0, ts=ts(2026, 12, 19, 10, 5))
    store.record_temperature(ACS, 50.0, ts=ts(2026, 12, 19, 10, 40))
    store.record_temperature(ACS, 55.0, ts=ts(2026, 12, 19, 11, 0))

    data = store.summary("day", date(2026, 12, 19), [JORDI], ACS, now=ts(2026, 12, 20))

    assert len(data["temperature"]) == 24
    h10 = data["temperature"][10]
    assert (h10["label"], h10["min"], h10["avg"], h10["max"], h10["count"]) == ("10h", 40.0, 45.0, 50.0, 2)
    assert data["temperature"][11]["count"] == 1
    assert data["temperature"][9]["avg"] is None
    assert data["temperature_stats"] == {"min": 40.0, "max": 55.0, "avg": pytest.approx(48.33, abs=0.01)}
    assert data["temperature_samples"] == [
        [ts(2026, 12, 19, 10, 5), 40.0],
        [ts(2026, 12, 19, 10, 40), 50.0],
        [ts(2026, 12, 19, 11, 0), 55.0],
    ]


def test_month_and_year_views_bucket_by_day_and_month(store):
    month = store.summary("month", date(2026, 2, 10), [], ACS)
    assert len(month["temperature"]) == 28
    assert month["temperature_samples"] is None
    year = store.summary("year", date(2026, 6, 1), [], ACS)["temperature"]
    assert [b["label"] for b in year][:3] == ["ene", "feb", "mar"] and len(year) == 12


def test_relay_on_time_is_split_across_buckets_and_counts_activations(store):
    # Encendido 9:30 -> 11:15 y 22:00 -> sigue encendido (now = 23:00)
    store.record_event(JORDI, RELAY, True, "automatico", ts=ts(2026, 12, 19, 9, 30))
    store.record_event(JORDI, RELAY, False, "automatico", ts=ts(2026, 12, 19, 11, 15))
    store.record_event(JORDI, RELAY, True, "automatico", ts=ts(2026, 12, 19, 22, 0))

    data = store.summary("day", date(2026, 12, 19), [JORDI], ACS, now=ts(2026, 12, 19, 23, 0))
    seconds = [b["seconds"][JORDI] for b in data["on_time"]]

    assert seconds[9] == 1800 and seconds[10] == 3600 and seconds[11] == 900
    assert seconds[22] == 3600 and seconds[23] == 0  # no se cuenta el futuro
    assert data["totals"][JORDI] == {
        "on_seconds": 1800 + 3600 + 900 + 3600, "activations": 2,
        "request_seconds": 0, "requests": 0,
    }
    assert data["on_time"][10]["request_seconds"][JORDI] == 0
    assert len(data["relay_periods"][JORDI]) == 2


def test_state_carried_over_from_previous_period(store):
    store.record_event(JORDI, RELAY, True, "automatico", ts=ts(2026, 12, 18, 23, 0))
    store.record_event(JORDI, RELAY, False, "automatico", ts=ts(2026, 12, 19, 1, 0))

    data = store.summary("day", date(2026, 12, 19), [JORDI], ACS, now=ts(2026, 12, 20))

    assert data["relay_periods"][JORDI] == [[ts(2026, 12, 19), ts(2026, 12, 19, 1)]]
    assert data["totals"][JORDI]["activations"] == 0  # ya venía encendido


def test_invalid_view_raises(store):
    with pytest.raises(ValueError):
        store.summary("week", date.today(), [], ACS)


def test_dispatch_records_request_and_relay_changes_once(tmp_path):
    service = MayordomoService(history=HistoryStore(str(tmp_path / "s.db")))
    service.devices[ACS].temperature = 55.0  # >52: la bomba de ACS no acompaña

    service.devices[JORDI].on()      # dispatch: petición + relé de Jordi y caldera
    service.dispatch()               # sin cambios: no debe duplicar eventos
    service.devices[JORDI].off(source="programado")

    events = service.history.summary("day", date.today(), [JORDI, CALDERA], ACS)["events"]
    got = sorted((e["device"], e["kind"], e["state"], e["source"]) for e in events)
    assert got == sorted([
        (JORDI, REQUEST, True, "app"),
        (JORDI, RELAY, True, "automatico"),
        (CALDERA, RELAY, True, "automatico"),
        (JORDI, REQUEST, False, "programado"),
        (JORDI, RELAY, False, "automatico"),
        (CALDERA, RELAY, False, "automatico"),
    ])


def test_physical_button_is_recorded_as_boton(tmp_path):
    service = MayordomoService(history=HistoryStore(str(tmp_path / "b.db")))
    service.devices[ACS].temperature = 50.0
    pin = service.devices[JORDI].button.pin

    pin.drive_low()   # pulsación (pull-up: activo a nivel bajo)
    pin.drive_high()

    events = service.history.summary("day", date.today(), [JORDI], ACS)["events"]
    assert (JORDI, REQUEST, True, "boton") in [(e["device"], e["kind"], e["state"], e["source"]) for e in events]


def test_history_restores_last_state_after_restart(tmp_path):
    path = str(tmp_path / "r.db")
    first = HistoryStore(path)
    first.record_event(JORDI, RELAY, True, "automatico")
    assert HistoryStore(path).last_states() == {(JORDI, RELAY): True}
