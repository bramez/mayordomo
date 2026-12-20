"""Lógica de control de calefacción y agua caliente sanitaria (ACS).

Cada TIME_INTERVAL segundos el servicio:
  1. Ejecuta las tareas programadas (prioridad ACS, encendido de calefacción, apagado nocturno).
  2. Lee el sensor de temperatura del depósito de ACS.
  3. Recalcula el estado de cada relé (``dispatch``) y lo aplica.

Relés: los de ACS y de cada calefacción solo mueven su bomba de circulación;
el de la caldera es el único que enciende el quemador. La caldera se enciende
siempre que alguna bomba esté funcionando.

Con alguna calefacción funcionando, la bomba de ACS también se enciende
(por debajo de 52 °C, hasta 60 °C), aunque el ACS esté desactivado.

Cada dispositivo tiene dos estados:
  - ``soft_status``: lo que ha pedido el usuario (app o botón físico).
  - ``calculated_status``: lo que decide el algoritmo y se aplica al relé.
"""
import logging
import threading
import time
from dataclasses import dataclass
from datetime import datetime, timedelta

import schedule

from devices import ACS, CALDERA, DEVICES, JORDI, NURI, PAPA
from history import RELAY, REQUEST, HistoryStore
from mayordomo_device import MyDevice
from mayordomo_display import MayordomoDisplay

logger = logging.getLogger("mayordomo")

try:
    from w1thermsensor import W1ThermSensor
except Exception as e:  # Sin la librería (p. ej. fuera de la Raspberry) se usa el mock
    logger.error(e)
    W1ThermSensor = None


# Bucle de control
TIME_INTERVAL = 2  # segundos entre iteraciones

# Seguridad del sensor
SAFE_MIN_TEMP = 5.0
SAFE_MAX_TEMP = 85.0  # El DS18B20 devuelve 85.0 tras un reset: también se descarta
MAX_CONSECUTIVE_SENSOR_FAILURES = 10

# Programación horaria
ACS_PRIORITY_TIME = "17:00:00"
HEATING_ON_TIME = "18:15:00"
NIGHT_OFF_TIME = "23:00:00"

HEATING_DEVICES = (JORDI, NURI, PAPA)

# Historial
# Segundos entre muestras guardadas. Se guarda una por franja de reloj
# (:00 y :30), así que salen ~120 por hora: aunque se pierda alguna lectura
# del sensor, la gráfica por horas sigue teniendo más de 60 por hora.
TEMPERATURE_SAMPLE_INTERVAL = 30


@dataclass(frozen=True)
class TemperatureThresholds:
    min_acs_for_heating: float = 42  # Por debajo, el ACS (si está activado) bloquea la calefacción
    acs_on: float = 45               # Por debajo, se enciende la bomba de ACS (y la caldera)
    acs_on_with_heating: float = 52  # Igual, pero mientras funciona alguna calefacción
    acs_off: float = 60              # Al alcanzarla, se apaga la bomba de ACS


def _last_occurrence(hhmmss, now=None):
    """Último instante (hora local) en que el reloj marcó hhmmss."""
    now = now or datetime.now()
    h, m, sec = (int(x) for x in hhmmss.split(":"))
    at = now.replace(hour=h, minute=m, second=sec, microsecond=0)
    return at if at <= now else at - timedelta(days=1)


class SensorReadError(Exception):
    pass


class W1ThermSensorMock:
    def __init__(self, temperature=45.0):
        self._temperature = temperature
        logger.info("Using Mock for temperature sensor")

    def get_temperature(self):
        return self._temperature

    def set_temperature(self, temperature):
        self._temperature = temperature


class MayordomoService:
    def __init__(self, history=None):
        self.display = MayordomoDisplay()
        self.devices = {}
        self.sensor = None
        self.thresholds = TemperatureThresholds()
        self._lock = threading.RLock()
        self._consecutive_sensor_failures = 0
        # Modo manual (servicio técnico): cada relé sigue su soft_status sin lógica automática
        self.manual_mode = False

        self.history = history if history is not None else HistoryStore()
        self._recorded_states = self.history.last_states()
        self._last_temperature_slot = None
        # Memoria de las dos histéresis de la bomba de ACS (ver _update_acs)
        self._acs_demand = False
        self._acs_with_heating = False

        self.load_devices()
        self.restore_requests()
        self.schedule_actions()
        self.configure_acs_sensor()

    # ------------------------------------------------------------------
    # Inicialización
    # ------------------------------------------------------------------

    def load_devices(self):
        for config in DEVICES:
            device = MyDevice(
                config['name'],
                config['rele_gpio'],
                config.get('led_gpio'),
                config.get('button_gpio'),
            )
            device.register(self)
            self.devices[device.name] = device

    def restore_requests(self):
        """Recupera tras un reinicio lo que había pedido el usuario
        (soft_status), según el historial. Si desde la última petición ha
        pasado un apagado nocturno, el dispositivo arranca apagado: es lo que
        habría hecho la programación de estar el servicio en marcha."""
        try:
            requests = self.history.last_requests()
        except Exception:
            logger.exception("Could not restore states from history")
            return
        night_off = _last_occurrence(NIGHT_OFF_TIME).timestamp()
        for name, (state, ts) in requests.items():
            device = self.devices.get(name)
            if device is None:
                continue
            if state and ts < night_off:
                state = False
            device.soft_status = state
            if device.led:
                device.led.value = state
            logger.info("Restored %s request: %s", name, "ON" if state else "OFF")

    def configure_acs_sensor(self):
        logger.info("Configuring ACS sensor")
        try:
            self.sensor = W1ThermSensor()
            temp = self.sensor.get_temperature()
            if temp is not None:
                self.devices[ACS].temperature = round(temp, 1)
        except Exception as e:
            logger.error("No sensor found error. Please, check temperature sensor.")
            logger.error(str(e))
            self.sensor = W1ThermSensorMock(temperature=25)

    def schedule_actions(self):
        schedule.every().day.at(ACS_PRIORITY_TIME).do(self.enable_acs_priority)
        for name in HEATING_DEVICES:
            schedule.every().day.at(HEATING_ON_TIME).do(self._scheduled_on, self.devices[name])
        for device in self.devices.values():
            schedule.every().day.at(NIGHT_OFF_TIME).do(self._scheduled_off, device)

    # ------------------------------------------------------------------
    # Acciones programadas y modo manual
    # ------------------------------------------------------------------

    def _scheduled_on(self, device):
        # En modo manual no se tocan los relés por horario
        if not self.manual_mode:
            device.on(source="programado")

    def _scheduled_off(self, device):
        # En modo manual no se tocan los relés por horario
        if not self.manual_mode:
            device.off(source="programado")

    def enable_acs_priority(self):
        """Enciende el ACS y apaga las calefacciones por completo
        (soft_status=False), para que no vuelvan a encenderse solas mientras
        el ACS se calienta."""
        if self.manual_mode:
            return
        for name in HEATING_DEVICES:
            self.devices[name].off(source="programado")
        self.devices[ACS].on(source="programado")

    def set_manual_mode(self, enabled):
        """Activa/desactiva el modo manual. En manual, cada relé queda en su
        soft_status y se ignoran prioridades, histéresis y programación."""
        with self._lock:
            self.manual_mode = bool(enabled)
            logger.info("Manual mode %s", "ENABLED" if self.manual_mode else "disabled")
        self.dispatch()

    # ------------------------------------------------------------------
    # API usada por el controlador web
    # ------------------------------------------------------------------

    def get_serialized_devices(self):
        return dict(device.serialize() for device in self.devices.values())

    def switch_on_rele(self, name):
        if name in self.devices:
            self.devices[name].on()

    def switch_off_rele(self, name):
        if name in self.devices:
            self.devices[name].off()

    def switch_on_all_devices(self):
        for device in self.devices.values():
            device.on()

    def switch_off_all_devices(self):
        for device in self.devices.values():
            device.off()

    # ------------------------------------------------------------------
    # Bucle de control
    # ------------------------------------------------------------------

    def start(self):
        threading.Thread(target=self.worker, name='Daemon', daemon=True).start()

    def worker(self):
        while True:
            try:
                self.tick()
            except Exception:
                logger.exception("Worker loop error")
            time.sleep(TIME_INTERVAL)

    def tick(self):
        """Una iteración de control: tareas programadas, lectura del sensor
        y recálculo de los relés."""
        schedule.run_pending()
        self.update_acs_temperature()
        self.dispatch()

    def update_acs_temperature(self):
        """Lee el sensor. Un fallo puntual (ruido) conserva la última
        temperatura válida; solo tras MAX_CONSECUTIVE_SENSOR_FAILURES fallos
        seguidos se invalida (None), lo que provoca el apagado de emergencia."""
        try:
            temperature = self.read_acs_sensor()
        except Exception as e:
            self._consecutive_sensor_failures += 1
            logger.error(
                "SENSOR FAILSAFE: error reading ACS sensor (%d/%d): %s",
                self._consecutive_sensor_failures, MAX_CONSECUTIVE_SENSOR_FAILURES, e,
            )
            if self._consecutive_sensor_failures >= MAX_CONSECUTIVE_SENSOR_FAILURES:
                logger.critical("SENSOR FAILSAFE: too many consecutive failures, invalidating temperature")
                self.devices[ACS].temperature = None
            return

        self._consecutive_sensor_failures = 0
        self.devices[ACS].temperature = temperature
        self.write_temperature_in_display()
        self._record_temperature(temperature)

    def _record_temperature(self, temperature):
        now = time.time()
        slot = int(now // TEMPERATURE_SAMPLE_INTERVAL)
        if slot == self._last_temperature_slot:
            return
        self._last_temperature_slot = slot
        try:
            self.history.record_temperature(ACS, temperature, ts=now)
        except Exception:
            logger.exception("Could not store temperature in history")

    def read_acs_sensor(self):
        """Devuelve la temperatura validada o lanza SensorReadError."""
        temp = self.sensor.get_temperature()
        if temp is None or not (SAFE_MIN_TEMP <= temp < SAFE_MAX_TEMP):
            raise SensorReadError(f"invalid read: {temp}°C")
        return round(temp, 1)

    def write_temperature_in_display(self):
        self.display.write(self.devices[ACS].temperature)

    # ------------------------------------------------------------------
    # Algoritmo de control de relés
    # ------------------------------------------------------------------

    def dispatch(self):
        """Recalcula el estado de todos los relés y lo aplica."""
        with self._lock:
            if self.manual_mode:
                self._follow_soft_status()
                relay_source = "manual"
            elif self.devices[ACS].temperature is None:
                self._emergency_stop()
                relay_source = "emergencia"
            else:
                self._update_heating()
                self._update_acs()
                self._update_boiler()
                relay_source = "automatico"
            self._apply_all()
            self._record_state_changes(relay_source)

    def _record_state_changes(self, relay_source):
        """Guarda en el historial los cambios de estado pedido (soft_status)
        y real (relé) respecto a lo último registrado. Un fallo de la base
        de datos nunca debe afectar al control de los relés."""
        now = time.time()
        try:
            for device in self.devices.values():
                changes = (
                    (REQUEST, device.soft_status, device.last_source or "app"),
                    (RELAY, bool(device.calculated_status), relay_source),
                )
                for kind, state, source in changes:
                    key = (device.name, kind)
                    if self._recorded_states.get(key, False) != state:
                        self.history.record_event(device.name, kind, state, source, ts=now)
                        self._recorded_states[key] = state
        except Exception:
            logger.exception("Could not store state change in history")

    def _reset_acs_hysteresis(self):
        self._acs_demand = False
        self._acs_with_heating = False

    def _follow_soft_status(self):
        self._reset_acs_hysteresis()
        for device in self.devices.values():
            device.calculated_status = device.soft_status

    def _emergency_stop(self):
        logger.critical("EMERGENCY STOP: Sensor Error")
        self._reset_acs_hysteresis()
        for device in self.devices.values():
            device.calculated_status = False

    def _update_acs(self):
        """La bomba de ACS funciona si lo pide cualquiera de dos histéresis,
        cada una con su memoria (en la zona intermedia mantiene su estado):
          - ACS activado: entre acs_on y acs_off.
          - Alguna calefacción funcionando (esté o no activado el ACS):
            entre acs_on_with_heating y acs_off, para aprovechar que la
            caldera ya está encendida. Al pararse las calefacciones deja de
            pedirla en el acto.
        Debe llamarse después de _update_heating."""
        acs = self.devices[ACS]
        t = acs.temperature
        th = self.thresholds
        heating_running = any(self.devices[name].calculated_status for name in HEATING_DEVICES)

        if not acs.soft_status or t >= th.acs_off:
            self._acs_demand = False
        elif t <= th.acs_on:
            self._acs_demand = True

        if not heating_running or t >= th.acs_off:
            self._acs_with_heating = False
        elif t <= th.acs_on_with_heating:
            self._acs_with_heating = True

        acs.calculated_status = self._acs_demand or self._acs_with_heating

    def _acs_blocks_heating(self):
        """El ACS, solo si está activado, tiene prioridad: bloquea la
        calefacción mientras no alcance min_acs_for_heating, esté o no la
        bomba de ACS funcionando en este instante."""
        acs = self.devices[ACS]
        return acs.soft_status and acs.temperature < self.thresholds.min_acs_for_heating

    def _update_heating(self):
        blocked = self._acs_blocks_heating()
        for name in HEATING_DEVICES:
            device = self.devices[name]
            device.calculated_status = device.soft_status and not blocked

    def _update_boiler(self):
        """El quemador (relé de la caldera) se enciende si funciona la bomba
        de ACS o la de alguna calefacción."""
        self.devices[CALDERA].calculated_status = any(
            self.devices[name].calculated_status for name in (ACS, *HEATING_DEVICES)
        )

    def _apply_all(self):
        for device in self.devices.values():
            device.apply()
