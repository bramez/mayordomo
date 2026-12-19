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
    prioridad (38C), la calefaccion debe permanecer bloqueada."""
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
    assert service.devices[ACS].calculated_status is False
    assert service.devices[CALDERA].calculated_status is True


def test_calefaccion_allowed_once_acs_reaches_priority_threshold(service):
    """Bug 3: una vez el ACS alcanza el umbral de prioridad (42C), la
    calefaccion deja de estar bloqueada aunque el quemador de ACS siga
    encendido por la zona muerta de histeresis."""
    service.devices[ACS].temperature = 45.0
    service.devices[ACS].soft_status = True
    service.devices[ACS].calculated_status = True  # sigue encendido por deadband
    service.devices[JORDI].soft_status = True

    service.dispatch()

    assert service.devices[JORDI].calculated_status is True
