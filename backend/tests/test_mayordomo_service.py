import threading
import time

import pytest

import mayordomo_service as mayordomo_service_module
from mayordomo_service import MayordomoService
from mayordomo_device import MyDevice
from devices import ACS, JORDI, CALDERA


class SequenceSensor:
    """Sensor de prueba: devuelve/lanza los valores indicados, uno por lectura."""

    def __init__(self, readings):
        self._readings = list(readings)

    def get_temperature(self):
        value = self._readings.pop(0)
        if isinstance(value, Exception):
            raise value
        return value


@pytest.fixture
def service():
    return MayordomoService()


def test_tick_keeps_last_known_temperature_during_transient_sensor_failures(service):
    """Un fallo de sensor aislado (ruido en la lectura) no debe disparar el
    apagado de emergencia: se mantiene la ultima temperatura valida mientras
    no se acumulen MAX_CONSECUTIVE_SENSOR_FAILURES fallos consecutivos."""
    max_failures = mayordomo_service_module.MAX_CONSECUTIVE_SENSOR_FAILURES
    readings = [45.0] + [Exception("sensor disconnected")] * (max_failures - 1)
    service.sensor = SequenceSensor(readings)
    service.devices[JORDI].soft_status = True
    service.devices[ACS].soft_status = True

    service.tick()
    assert service.devices[ACS].temperature == 45.0

    for _ in range(max_failures - 1):
        service.tick()
        assert service.devices[ACS].temperature == 45.0


def test_tick_stops_everything_after_max_consecutive_sensor_failures(service):
    """Bug 1: tras MAX_CONSECUTIVE_SENSOR_FAILURES lecturas malas consecutivas
    se invalida la temperatura y se dispara el apagado de emergencia."""
    max_failures = mayordomo_service_module.MAX_CONSECUTIVE_SENSOR_FAILURES
    readings = [45.0] + [Exception("sensor disconnected")] * max_failures
    service.sensor = SequenceSensor(readings)
    service.devices[JORDI].soft_status = True
    service.devices[ACS].soft_status = True

    for _ in range(len(readings)):
        service.tick()

    assert service.devices[ACS].temperature is None
    for device in service.devices.values():
        assert device.calculated_status is False
        assert device.rele_status() is False


def test_tick_resets_failure_counter_after_a_good_read(service):
    """Una lectura valida entre fallos reinicia el contador de fallos
    consecutivos, evitando que fallos intermitentes se vayan acumulando."""
    max_failures = mayordomo_service_module.MAX_CONSECUTIVE_SENSOR_FAILURES
    readings = (
        [45.0]
        + [Exception("sensor disconnected")] * (max_failures - 1)
        + [46.0]
        + [Exception("sensor disconnected")] * (max_failures - 1)
    )
    service.sensor = SequenceSensor(readings)

    for _ in range(len(readings)):
        service.tick()

    assert service.devices[ACS].temperature == 46.0


def test_worker_sleeps_for_configured_time_interval(monkeypatch, service):
    """Bug 4: worker() debe dormir TIME_INTERVAL segundos, no un valor hardcodeado."""
    monkeypatch.setattr(service, "tick", lambda: None)
    sleep_calls = []

    def fake_sleep(seconds):
        sleep_calls.append(seconds)
        raise StopIteration

    monkeypatch.setattr(mayordomo_service_module.time, "sleep", fake_sleep)

    with pytest.raises(StopIteration):
        service.worker()

    assert sleep_calls
    assert all(s == mayordomo_service_module.TIME_INTERVAL for s in sleep_calls)


def test_configure_acs_sensor_accepts_exact_zero_reading(monkeypatch, service):
    """Bug 5: una lectura real de 0.0 grados es valida y no debe descartarse
    por ser 'falsy' en Python."""

    class ZeroSensor:
        def get_temperature(self):
            return 0.0

    monkeypatch.setattr(mayordomo_service_module, "W1ThermSensor", ZeroSensor, raising=False)
    service.devices[ACS].temperature = None

    service.configure_acs_sensor()

    assert service.devices[ACS].temperature == 0.0


def test_concurrent_dispatch_calls_do_not_interleave(monkeypatch, service):
    """Bug 2: sin lock, dos hilos podrian solaparse mutando el mismo estado
    de dispositivos / aplicando reles a la vez."""
    service.devices[ACS].temperature = 45.0

    intervals = []
    intervals_lock = threading.Lock()
    original_apply = MyDevice.apply

    def slow_apply(self):
        start = time.monotonic()
        time.sleep(0.05)
        original_apply(self)
        end = time.monotonic()
        with intervals_lock:
            intervals.append((start, end))

    monkeypatch.setattr(MyDevice, "apply", slow_apply)

    threads = [threading.Thread(target=service.dispatch) for _ in range(2)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()

    # Cada dispatch() aplica varios dispositivos; agrupamos por llamada de
    # dispatch (bloques contiguos) comprobando que ningun intervalo de un
    # hilo se solape con uno del otro hilo.
    assert len(intervals) == 2 * len(service.devices)
    for i in range(len(intervals)):
        for j in range(i + 1, len(intervals)):
            start_a, end_a = intervals[i]
            start_b, end_b = intervals[j]
            overlap = start_a < end_b and start_b < end_a
            assert not overlap, "dispatch() no esta serializando el acceso a los dispositivos"


def test_calefaccion_blocked_while_acs_below_priority_threshold(service):
    """Bug 3: mientras el ACS este activado y por debajo del umbral de
    prioridad (42C), la calefaccion debe permanecer bloqueada."""
    service.devices[ACS].temperature = 35.0
    service.devices[ACS].soft_status = True
    service.devices[JORDI].soft_status = True

    service.dispatch()

    assert service.devices[JORDI].calculated_status is False


def test_calefaccion_not_blocked_when_acs_disabled(service):
    """Con el ACS desactivado no hay prioridad: la calefaccion funciona
    aunque el agua del deposito este por debajo del umbral."""
    service.devices[ACS].temperature = 20.0
    service.devices[ACS].soft_status = False
    service.devices[JORDI].soft_status = True

    service.dispatch()

    assert service.devices[JORDI].calculated_status is True
    # La bomba de ACS acompaña a la calefacción aunque el ACS esté desactivado
    assert service.devices[ACS].calculated_status is True
    assert service.devices[CALDERA].calculated_status is True


def test_calefaccion_allowed_once_acs_reaches_priority_threshold(service):
    """Bug 3: una vez el ACS alcanza el umbral de prioridad (42C), la
    calefaccion deja de estar bloqueada aunque la bomba de ACS siga
    encendido por la zona muerta de histeresis."""
    service.devices[ACS].temperature = 45.0
    service.devices[ACS].soft_status = True
    service._acs_demand = True  # sigue encendido por deadband
    service.devices[JORDI].soft_status = True

    service.dispatch()

    assert service.devices[JORDI].calculated_status is True


def test_schedule_acs_at_17_and_heating_at_1815(service):
    import schedule
    from devices import NURI, PAPA
    jobs = {(str(j.at_time), j.job_func.func.__name__, getattr(j.job_func.args[0], 'name', None) if j.job_func.args else None)
            for j in schedule.get_jobs()}
    assert ("17:00:00", "enable_acs_priority", None) in jobs
    for name in (JORDI, NURI, PAPA):
        assert ("18:15:00", "_scheduled_on", name) in jobs


def test_scheduled_on_respects_manual_mode(service):
    device = service.devices[JORDI]
    service.manual_mode = True
    service._scheduled_on(device)
    assert not device.soft_status
    service.manual_mode = False
    service._scheduled_on(device)
    assert device.soft_status


def test_temperature_recorded_once_per_30s_slot(service, monkeypatch):
    recorded = []
    monkeypatch.setattr(service.history, "record_temperature", lambda s, v, ts: recorded.append(ts))
    for now in (1000.0, 1010.0, 1019.9, 1020.0, 1048.0, 1050.5, 1079.0, 1080.0):
        monkeypatch.setattr(mayordomo_service_module.time, "time", lambda now=now: now)
        service._record_temperature(45.0)
    # Franjas: [990,1020) [1020,1050) [1050,1080) [1080,...)
    assert recorded == [1000.0, 1020.0, 1050.5, 1080.0]


def test_restart_restores_requested_states(tmp_path):
    """Tras un reinicio, cada dispositivo recupera lo que había pedido el
    usuario y no se registran cambios falsos en el historial."""
    from datetime import datetime
    from devices import NURI
    from history import HistoryStore, REQUEST

    path = str(tmp_path / "restore.db")
    first = MayordomoService(history=HistoryStore(path))
    first.devices[ACS].temperature = 55.0
    first.devices[JORDI].on()
    first.devices[ACS].on()
    events_before = len(first.history.summary("day", datetime.now().date(), [JORDI, NURI, ACS], ACS)["events"])
    from gpiozero import Device
    Device.pin_factory.reset()  # libera los pines simulados para el "reinicio"

    second = MayordomoService(history=HistoryStore(path))
    assert second.devices[JORDI].soft_status is True
    assert second.devices[ACS].soft_status is True
    assert second.devices[NURI].soft_status is False
    assert second.devices[JORDI].led.value

    second.devices[ACS].temperature = 55.0
    second.dispatch()
    assert second.devices[JORDI].calculated_status is True
    events_after = second.history.summary("day", datetime.now().date(), [JORDI, NURI, ACS], ACS)["events"]
    assert len(events_after) == events_before
    assert not [e for e in events_after if e["kind"] == REQUEST and not e["state"]]


def test_restart_after_missed_night_off_starts_off(tmp_path):
    """Si el servicio estaba parado a la hora del apagado nocturno, lo que
    estaba encendido antes no se restaura."""
    from history import HistoryStore, REQUEST
    night_off = mayordomo_service_module._last_occurrence(mayordomo_service_module.NIGHT_OFF_TIME)

    path = str(tmp_path / "night.db")
    store = HistoryStore(path)
    store.record_event(JORDI, REQUEST, True, "app", ts=night_off.timestamp() - 60)
    store.record_event(ACS, REQUEST, True, "app", ts=night_off.timestamp() + 1)

    service = MayordomoService(history=HistoryStore(path))
    assert service.devices[JORDI].soft_status is False
    assert service.devices[ACS].soft_status is True


def test_last_occurrence_of_clock_time():
    from datetime import datetime
    f = mayordomo_service_module._last_occurrence
    assert f("23:00:00", now=datetime(2026, 12, 20, 23, 30)) == datetime(2026, 12, 20, 23, 0)
    assert f("23:00:00", now=datetime(2026, 12, 20, 3, 0)) == datetime(2026, 12, 19, 23, 0)


def _run(service, temperature, jordi, acs=True):
    service.devices[ACS].temperature = temperature
    service.devices[ACS].soft_status = acs
    service.devices[JORDI].soft_status = jordi
    service.dispatch()
    return service.devices[ACS].calculated_status


def test_acs_pump_follows_heating_between_52_and_60(service):
    assert _run(service, 55.0, jordi=True) is False   # zona intermedia, venía apagada
    assert _run(service, 52.0, jordi=True) is True    # arranca a 52 con calefacción
    assert _run(service, 58.0, jordi=True) is True    # se mantiene en la zona intermedia
    assert _run(service, 60.0, jordi=True) is False   # para a 60
    assert _run(service, 55.0, jordi=True) is False   # no rearranca hasta bajar de 52


def test_acs_pump_stops_with_heating(service):
    assert _run(service, 50.0, jordi=True) is True
    # Se apaga la calefacción: a 50 la histéresis normal (45) no la pide
    assert _run(service, 50.0, jordi=False) is False


def test_acs_pump_keeps_normal_hysteresis_after_heating_stops(service):
    assert _run(service, 44.0, jordi=True) is True    # la pide también el ACS (<=45)
    assert _run(service, 50.0, jordi=False) is True   # sin calefacción sigue hasta 60
    assert _run(service, 60.0, jordi=False) is False


def test_acs_pump_follows_heating_even_with_acs_disabled(service):
    assert _run(service, 50.0, jordi=True, acs=False) is True
    assert service.devices[CALDERA].calculated_status is True
    assert _run(service, 50.0, jordi=False, acs=False) is False
    assert service.devices[CALDERA].calculated_status is False


def test_acs_pump_without_heating_uses_normal_threshold(service):
    assert _run(service, 50.0, jordi=False) is False  # sin calefacción, 52 no aplica
    assert _run(service, 45.0, jordi=False) is True
