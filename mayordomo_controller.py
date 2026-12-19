import logging
import os
from datetime import date

from flask import Flask, jsonify, make_response, request, send_from_directory

from allow_decorator import crossdomain
from devices import ACS, CALDERA, JORDI, NURI, PAPA
from mayordomo_service import MayordomoService

HISTORY_DEVICES = [JORDI, NURI, PAPA, ACS, CALDERA]

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
logger = logging.getLogger("mayordomo")

app = Flask(__name__)
mayordomo = MayordomoService()
mayordomo.start()

@app.route("/devices", methods=["GET"])
@crossdomain()
def get_devices():
    return jsonify(mayordomo.get_serialized_devices())


@app.route("/devices", methods=["POST"])
@crossdomain()
def post_devices():
    mayordomo.switch_on_all_devices()
    return make_response("All devices turned on", 201)


@app.route("/devices", methods=["DELETE"])
@crossdomain()
def delete_devices():
    mayordomo.switch_off_all_devices()
    return make_response("All devices turned off", 200)


@app.route("/devices/<name>/rele", methods=["PUT", "OPTIONS"])
@crossdomain()
def update_rele(name):
    name = name.lower()
    payload = request.get_json(silent=True) or {}
    if "soft_status" not in payload:
        return make_response("JSON payload must contain soft_status", 400)

    if payload["soft_status"]:
        mayordomo.switch_on_rele(name)
    else:
        mayordomo.switch_off_rele(name)

    return make_response(f"Device {name} updated", 200)


@app.route("/history", methods=["GET"])
@crossdomain()
def get_history():
    """Historial para el dashboard.
    ?view=day|month|year  &date=YYYY-MM-DD (cualquier día dentro del periodo)"""
    view = request.args.get("view", "day")
    try:
        anchor = date.fromisoformat(request.args["date"]) if "date" in request.args else date.today()
        data = mayordomo.history.summary(view, anchor, HISTORY_DEVICES, ACS)
    except ValueError as e:
        return make_response(str(e), 400)
    return jsonify(data)


@app.route("/servicio", methods=["GET"])
def servicio_page():
    return send_from_directory(os.path.join(app.root_path, "static"), "servicio_tecnico.html")


@app.route("/servicio/estado", methods=["GET"])
@crossdomain()
def servicio_estado():
    return jsonify({
        "manual_mode": mayordomo.manual_mode,
        "temperature": mayordomo.devices[ACS].temperature,
        "devices": mayordomo.get_serialized_devices(),
    })


@app.route("/servicio/manual", methods=["PUT", "OPTIONS"])
@crossdomain()
def servicio_manual():
    payload = request.get_json(silent=True) or {}
    if "enabled" not in payload:
        return make_response("JSON payload must contain enabled", 400)
    mayordomo.set_manual_mode(payload["enabled"])
    return make_response(f"Manual mode {'enabled' if mayordomo.manual_mode else 'disabled'}", 200)


if __name__ == "__main__":
    app.run(host="0.0.0.0", port=8080)
