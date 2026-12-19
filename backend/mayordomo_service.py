"""Lógica de control de calefacción y agua caliente sanitaria (ACS).

Cada TIME_INTERVAL segundos el servicio:
  1. Ejecuta las tareas programadas (prioridad ACS, apagado nocturno).
  2. Lee el sensor de temperatura del depósito de ACS.
  3. Recalcula el estado de cada relé (``dispatch``) y lo aplica.

Cada dispositivo tiene dos estados:
  - ``soft_status``: lo que ha pedido el usuario (app o botón físico).
  - ``calculated_status``: lo que decide el algoritmo y se aplica al relé.
"""
import logging
import threading
import time
from dataclasses import dataclass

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
ACS_PRIORITY_TIME = "17:30:00"
NIGHT_OFF_TIME = "23:00:00"

HEATING_DEVICES = (JORDI, NURI, PAPA)

# Historial
TEMPERATURE_SAMPLE_INTERVAL = 60  # segundos entre muestras guardadas


@dataclass(frozen=True)
class TemperatureThresholds:
    min_acs_for_heating: float = 38  # Por debajo, el ACS (si está activado) bloquea la calefacción
    acs_on: float = 45               # Por debajo, se enciende el quemador de ACS
    acs_off: float = 60              # Al alcanzarla, se apaga el quemador de ACS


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
        self._last_temperature_sample = 0.0

        self.load_devices()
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
        for device in self.devices.values():
            schedule.every().day.at(NIGHT_OFF_TIME).do(self._scheduled_off, device)

    # ------------------------------------------------------------------
    # Acciones programadas y modo manual
    # ------------------------------------------------------------------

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
        if now - self._last_temperature_sample < TEMPERATURE_SAMPLE_INTERVAL:
            return
        self._last_temperature_sample = now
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
                self._update_acs()
                self._update_heating()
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

    def _follow_soft_status(self):
        for device in self.devices.values():
            device.calculated_status = device.soft_status

    def _emergency_stop(self):
        logger.critical("EMERGENCY STOP: Sensor Error")
        for device in self.devices.values():
            device.calculated_status = False

    def _update_acs(self):
        """Histéresis del quemador de ACS entre acs_on y acs_off.
        En la zona intermedia se mantiene el estado anterior."""
        acs = self.devices[ACS]
        if not acs.soft_status:
            acs.calculated_status = False
        elif acs.temperature >= self.thresholds.acs_off:
            acs.calculated_status = False
        elif acs.temperature <= self.thresholds.acs_on:
            acs.calculated_status = True

    def _acs_blocks_heating(self):
        """El ACS, solo si está activado, tiene prioridad: bloquea la
        calefacción mientras no alcance min_acs_for_heating, esté o no el
        quemador encendido en este instante."""
        acs = self.devices[ACS]
        return acs.soft_status and acs.temperature < self.thresholds.min_acs_for_heating

    def _update_heating(self):
        blocked = self._acs_blocks_heating()
        for name in HEATING_DEVICES:
            device = self.devices[name]
            device.calculated_status = device.soft_status and not blocked

    def _update_boiler(self):
        """La caldera se enciende si la pide el ACS o alguna calefacción."""
        self.devices[CALDERA].calculated_status = any(
            self.devices[name].calculated_status for name in (ACS, *HEATING_DEVICES)
        )

    def _apply_all(self):
        for device in self.devices.values():
            device.apply()
