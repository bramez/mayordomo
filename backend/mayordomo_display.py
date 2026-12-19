import logging

try:
    import board
    import busio
    from adafruit_ht16k33 import segments
except Exception:
    board = None
    busio = None
    segments = None

logger = logging.getLogger("mayordomo")

class MayordomoDisplay:
    def __init__(self):
        self.display = None
        if board and busio and segments:
            try:
                i2c = busio.I2C(board.SCL, board.SDA)
                self.display = segments.Seg7x4(i2c)
                self.display.brightness = 0.3
                self.display.print("----")
            except Exception as exc:
                logger.warning("Display initialization failed: %s", exc)

    def write(self, message):
        if not self.display:
            return
        try:
            self.display.print(str(message))
        except Exception as exc:
            logger.warning("Display write failed: %s", exc)
