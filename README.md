# mayordomo

Control de calefacción y agua caliente sanitaria (ACS) en una Raspberry Pi.

- Backend: `backend/` (Python). Entrada en `backend/mayordomo_controller.py` (Flask, puerto 8080), lógica en
  `backend/mayordomo_service.py`. Nginx expone la API bajo `/api`.
- Frontend: `frontend/` (React + Vite), servido por nginx desde `frontend/dist`.
- Servicio systemd: `mayordomo.service`, con la venv `/opt/virtualenvs/mayordomo`.

## Historial y dashboard

El servicio guarda en SQLite (`data/mayordomo.db`, configurable con `MAYORDOMO_DB`):

- `temperatures`: una lectura del sensor de ACS por minuto.
- `events`: cada cambio de estado de cada dispositivo, de dos tipos:
  - `request`: lo pedido (app, botón, programación).
  - `relay`: lo que hace realmente el relé según el algoritmo.

La pestaña **Historial** de la app muestra temperaturas por horas, por días y por meses, la cronología de encendidos
y la tabla de activaciones. Los datos salen de `GET /history?view=day|month|year&date=YYYY-MM-DD`.

Para importar los encendidos pedidos que quedaron en el journal antes de existir la base de datos (es idempotente):

```
sudo journalctl -u mayordomo -o short-unix --no-pager | /opt/virtualenvs/mayordomo/bin/python3 backend/import_journal.py
```

## Desarrollo

```
/opt/virtualenvs/mayordomo/bin/pip install -r backend/requirements-dev.txt
/opt/virtualenvs/mayordomo/bin/python3 -m pytest backend/tests -q
cd frontend && npm run build
```
