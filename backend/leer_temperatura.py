#!/usr/bin/env python3
"""
Lee la temperatura del sensor DS18B20 (1-Wire) cada 3 segundos y la muestra por pantalla.

Uso:
    python3 leer_temperatura.py                 # autodetecta el sensor 28-*
    python3 leer_temperatura.py 28-0000056719cd # sensor concreto
Salir: Ctrl+C
"""
import glob
import os
import sys
import time
from datetime import datetime

W1_DIR = "/sys/bus/w1/devices"
INTERVALO = 3  # segundos


def encontrar_sensor(id_forzado=None):
    if id_forzado:
        ruta = os.path.join(W1_DIR, id_forzado, "w1_slave")
        if not os.path.exists(ruta):
            sys.exit(f"Sensor {id_forzado} no encontrado en {W1_DIR}")
        return ruta
    sensores = sorted(glob.glob(os.path.join(W1_DIR, "28-*", "w1_slave")))
    if not sensores:
        sys.exit("No se encontró ningún sensor DS18B20 (28-*). ¿Está conectado y activado el 1-Wire?")
    return sensores[0]


def leer_temperatura(ruta):
    """Devuelve la temperatura en °C, o None si la lectura no es válida."""
    try:
        with open(ruta, "r") as f:
            lineas = f.read().splitlines()
    except OSError:
        return None
    # Primera línea termina en "YES" si el CRC es correcto
    if len(lineas) < 2 or not lineas[0].strip().endswith("YES"):
        return None
    pos = lineas[1].find("t=")
    if pos == -1:
        return None
    try:
        return int(lineas[1][pos + 2:]) / 1000.0
    except ValueError:
        return None


def main():
    id_sensor = sys.argv[1] if len(sys.argv) > 1 else None
    ruta = encontrar_sensor(id_sensor)
    print(f"Sensor: {os.path.basename(os.path.dirname(ruta))} | Intervalo: {INTERVALO} s | Ctrl+C para salir")

    siguiente = time.monotonic()
    try:
        while True:
            temp = leer_temperatura(ruta)
            ahora = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
            if temp is None:
                print(f"[{ahora}] Lectura no válida (CRC o error de bus)")
            else:
                print(f"[{ahora}] {temp:.1f} °C")

            # Programa la siguiente lectura cada INTERVALO segundos sin derivar
            siguiente += INTERVALO
            espera = siguiente - time.monotonic()
            if espera < 0:
                siguiente = time.monotonic()
                espera = 0
            time.sleep(espera)
    except KeyboardInterrupt:
        print("\nDetenido.")


if __name__ == "__main__":
    main()
