from gpiozero import DigitalOutputDevice, LED, Button
import logging

logger = logging.getLogger("mayordomo")

class MyDevice:
    def __init__(self, name, rele_gpio, led_gpio=None, button_gpio=None):
        self.name = name
        self.rele = DigitalOutputDevice(rele_gpio)
        self.led = LED(led_gpio) if led_gpio else None
        self.button = None
        if button_gpio:
            self.button = Button(button_gpio, hold_time=0.2, bounce_time=0.01)
            self.button.when_activated = self.toggle

        self.controller = None
        self.soft_status = False
        self.calculated_status = False
        self.temperature = None
        # Origen de la última orden: 'app', 'boton', 'programado'...
        self.last_source = None

    def toggle(self, source="boton"):
        self.last_source = source
        self.soft_status = not self.soft_status
        if self.led:
            self.led.value = self.soft_status
        if self.controller:
            logger.info("Device %s toggled to %s", self.name, self.soft_status)
            self.controller.dispatch()
        else:
            self.rele.toggle()

    def on(self, source="app"):
        self.last_source = source
        self.soft_status = True
        if self.led:
            self.led.value = True
        if self.controller:
            logger.info("Device %s turned on", self.name)
            self.controller.dispatch()
        else:
            self.force_on()

    def off(self, source="app"):
        self.last_source = source
        self.soft_status = False
        if self.led:
            self.led.value = False
        if self.controller:
            logger.info("Device %s turned off", self.name)
            self.controller.dispatch()
        else:
            self.force_off()

    def register(self, controller):
        self.controller = controller

    def force_on(self):
        self.rele.on()

    def force_off(self):
        self.rele.off()

    def rele_status(self):
        return bool(self.rele.value)

    def serialize(self):
        return self.name, {
            "rele_status": self.rele_status(),
            "soft_status": self.soft_status,
            "temperature": self.temperature,
            "led": self.led.value if self.led else None,
        }

    def apply(self):
        if self.calculated_status:
            self.force_on()
        else:
            self.force_off()
