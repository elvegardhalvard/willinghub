import json
import os
import sys
import tempfile
from pathlib import Path

def main():
    data = json.loads(sys.stdin.read(1024))
    keys = {"upload_mb", "monthly_mb", "bandwidth_kbs"}
    if not isinstance(data, dict) or set(data) != keys or any(
        type(v) is not int or not 1 <= v <= 10000 for v in data.values()
    ):
        raise ValueError("Invalid settings")
    for folder, mode in [("/etc/willinghub-backup", 0o600),
                         ("/var/lib/willinghub-backup-public", 0o644)]:
        with tempfile.NamedTemporaryFile(mode="w", dir=folder, delete=False) as f:
            json.dump(data, f)
            f.flush()
            os.fsync(f.fileno())
            os.fchmod(f.fileno(), mode)
        os.replace(f.name, Path(folder)/"settings.json")

if __name__ == "__main__":
    main()
