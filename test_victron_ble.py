import subprocess
import json

ADDRESS = "6EE6F6E6-DC4D-1C1B-F5A6-B8EF6C7BC612"
KEY = "77e3e67bd18e346624e76f714e85f919"

process = subprocess.Popen(
    [
        "victron-ble",
        "read",
        f"{ADDRESS}@{KEY}"
    ],
    stdout=subprocess.PIPE,
    stderr=subprocess.PIPE,
    text=True
)

print("Lytter etter SmartShunt-data...")

for line in process.stdout:

    try:
        message = json.loads(line)

        payload = message["payload"]

        voltage = payload.get("voltage")
        current = payload.get("current")
        soc = payload.get("soc")
        consumed_ah = payload.get("consumed_ah")

        # SmartShunt sender ikke power direkte,
        # så vi beregner den.
        power = voltage * current

        print(
            f"{voltage:.2f} V | "
            f"{current:.2f} A | "
            f"{power:.1f} W | "
            f"{soc:.1f}% | "
            f"{consumed_ah:.1f} Ah"
        )

    except (json.JSONDecodeError, KeyError, TypeError):
        pass