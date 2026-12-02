from flask import Flask, render_template, jsonify, request
from victron import victron, history
import subprocess
import json
import threading
import time
SMARTSHUNT_ADDRESS = "6EE6F6E6-DC4D-1C1B-F5A6-B8EF6C7BC612"
SMARTSHUNT_KEY = "77e3e67bd18e346624e76f714e85f919"
SMARTSOLAR_ADDRESS = "782A7408-123D-9189-82FB-62E2C854CD6A"
SMARTSOLAR_KEY = "4d73871187f5874ba00a7d69cd25be52"

app = Flask(__name__)


def victron_ble_worker(address, key, update_function):

    process = subprocess.Popen(
        [
            "victron-ble",
            "read",
            f"{address}@{key}"
        ],
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True
    )

    for line in process.stdout:

        try:
            message = json.loads(line)

            payload = message["payload"]

            update_function(payload)

        except (
            json.JSONDecodeError,
            KeyError,
            TypeError
        ):
            pass


def history_worker():

    last_average_time = time.time()

    while True:

        data = victron.to_dict()

        history.add_sample(data)

        current_time = time.time()

        if current_time - last_average_time >= 30:

            history.create_average_point()

            last_average_time = current_time

        time.sleep(1)


@app.route("/")
def index():

    return render_template(
        "index.html"
    )


@app.route("/api/victron")
def victron_data():

    return jsonify(
        victron.to_dict()
    )


@app.route("/api/history")
def victron_history():

    range_name = request.args.get(
        "range",
        "minute"
    )

    return jsonify(
        history.to_list(range_name)
    )


if __name__ == "__main__":

    shunt_worker = threading.Thread(
        target=victron_ble_worker,
        args=(
            SMARTSHUNT_ADDRESS,
            SMARTSHUNT_KEY,
            victron.update_battery_from_payload
        ),
        daemon=True
    )

    solar_worker = threading.Thread(
        target=victron_ble_worker,
        args=(
            SMARTSOLAR_ADDRESS,
            SMARTSOLAR_KEY,
            victron.update_solar_from_payload
        ),
        daemon=True
    )

    history_thread = threading.Thread(
        target=history_worker,
        daemon=True
    )

    shunt_worker.start()
    solar_worker.start()
    history_thread.start()

    app.run(
        host="127.0.0.1",
        port=5000,
        debug=False,
        use_reloader=False
    )