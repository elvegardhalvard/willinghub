"""Backup engine, stage one. Run only from a trusted root-owned installation."""
import datetime as dt
import fcntl
import hashlib
import os
import re
import json
import urllib.request
from zoneinfo import ZoneInfo
from pathlib import Path
import sqlite3
import socket
import sys
import pwd
import shutil
import subprocess
import tarfile
import tempfile

DB = Path("/home/pi/willinghub/data/willing.db")
STATE = Path("/var/lib/willinghub-backup")
CONFIG = "/etc/willinghub-backup/rclone.conf"
REMOTE = "gdrive-crypt:"
LIMIT = 100_000_000
MONTH_LIMIT = 500_000_000
BANDWIDTH = 256
def load_settings():
    path = Path("/etc/willinghub-backup/settings.json")
    data = json.loads(path.read_text()) if path.exists() else {}
    values = [data.get(k, d) for k,d in (("upload_mb",100),("monthly_mb",500),("bandwidth_kbs",256))]
    if any(type(v) is not int or not 1 <= v <= 10000 for v in values):
        raise ValueError("Invalid backup settings")
    return values[0]*1000000, values[1]*1000000, values[2]
FILES = (
    "/etc/willinghub-victron.env",
    "/etc/willinghub-admin.env",
    "/etc/willinghub-discord.json",
    "/etc/willinghub-healthchecks.conf",
)

def rclone(*args, **kwargs):
    return subprocess.run(
        ["/usr/bin/rclone", "--config", CONFIG, "--bwlimit", str(BANDWIDTH * 1000),
         "--retries", "1", "--low-level-retries", "1",
         "--contimeout", "15s", "--timeout", "60s", *args],
        check=True, timeout=1800, **kwargs)

def snapshot(target):
    with sqlite3.connect(DB.as_uri() + "?mode=ro", uri=True) as src:
        with sqlite3.connect(target) as dst:
            src.backup(dst, pages=128, sleep=0.1)
            if dst.execute("PRAGMA integrity_check").fetchall() != [("ok",)]:
                raise RuntimeError("SQLite integrity check failed")

def digest(path):
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(65536), b""):
            h.update(chunk)
    return h.digest()

def retention(names, now, counts=False):
    """Only consider our own successfully verified archive names."""
    weeks, months = {}, {}
    current_month = now.year * 12 + now.month
    for name in sorted(names, reverse=True):
        if not re.fullmatch(r"willinghub-\d{8}T\d{12}Z\.tar\.gz", name):
            continue
        stamp = dt.datetime.strptime(name, "willinghub-%Y%m%dT%H%M%S%fZ.tar.gz")
        stamp = stamp.replace(tzinfo=dt.timezone.utc).astimezone(ZoneInfo("Europe/Oslo"))
        if stamp > now:
            continue
        week = stamp.isocalendar()[:2]
        weeks.setdefault(week, name)
        age = current_month - (stamp.year * 12 + stamp.month)
        if 0 <= age < 6:
            months.setdefault((stamp.year, stamp.month), name)
    keep = set(list(weeks.values())[:4]) | set(months.values())
    if counts:
        return len(list(weeks.values())[:4]), len(months)
    return keep

def rotate(now):
    # Only prune archives recorded as verified locally. Unknown remote files are untouched.
    index = STATE / "verified.json"
    names = json.loads(index.read_text())
    keep = retention(names, now)
    for name in list(names):
        if name not in keep and re.fullmatch(r"willinghub-\d{8}T\d{12}Z\.tar\.gz", name):
            rclone("deletefile", REMOTE + name)
            names.remove(name)
            save_json(index, names)

def save_json(path, value):
    tmp = path.with_suffix(".tmp")
    with tmp.open("w") as f:
        json.dump(value, f)
        f.flush()
        os.fsync(f.fileno())
    os.replace(tmp, path)

class Offline(Exception):
    pass

def main():
    global LIMIT, MONTH_LIMIT, BANDWIDTH
    LIMIT, MONTH_LIMIT, BANDWIDTH = load_settings()
    os.umask(0o077)
    STATE.mkdir(mode=0o700, parents=True, exist_ok=True)
    with (STATE / "lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        for leftover in STATE.glob("snapshot-*"):
            if leftover.is_dir() and not leftover.is_symlink():
                shutil.rmtree(leftover)
        try:
            with socket.create_connection(("www.googleapis.com", 443), timeout=10):
                pass
        except OSError:
            raise Offline()
        rclone("lsf", REMOTE, "--max-depth", "1", stdout=subprocess.DEVNULL)
        now = dt.datetime.now(dt.timezone.utc)
        name = now.strftime("willinghub-%Y%m%dT%H%M%S%fZ.tar.gz")
        ledger = STATE / now.strftime("usage-%Y-%m")
        used = int(ledger.read_text()) if ledger.exists() else 0
        with tempfile.TemporaryDirectory(prefix="snapshot-", dir=STATE) as tmp:
            work = Path(tmp)
            # Child reads the live database with ordinary pi permissions.
            account = pwd.getpwnam("pi")
            with tempfile.TemporaryDirectory(prefix="willinghub-db-") as scratch:
                os.chown(scratch, account.pw_uid, account.pw_gid)
                subprocess.run([sys.executable, "-I", __file__, "--snapshot-stdout"],
                               user=account.pw_uid, group=account.pw_gid, extra_groups=[],
                               cwd=scratch, stdout=(work / "willing.db").open("wb"),
                               check=True, timeout=300)
            with sqlite3.connect(work / "willing.db") as checked:
                if checked.execute("PRAGMA integrity_check").fetchall() != [("ok",)]:
                    raise RuntimeError("Snapshot integrity check failed")
            archive = work / name
            with tarfile.open(archive, "w:gz") as tar:
                tar.add(work / "willing.db", arcname="data/willing.db")
                for item in FILES:
                    path = Path(item)
                    if path.is_file() and not path.is_symlink():
                        tar.add(path, arcname=item.lstrip("/"))
            # Reserve conservatively for upload and full readback, including failed attempts.
            size = archive.stat().st_size
            reserve = 2 * (size + 65536)
            if size + 65536 > LIMIT or used + reserve > MONTH_LIMIT:
                raise RuntimeError("Backup data budget exceeded")
            pending = ledger.with_suffix(".tmp")
            with pending.open("w") as f:
                f.write(str(used + reserve))
                f.flush()
                os.fsync(f.fileno())
            os.replace(pending, ledger)
            remote = REMOTE + name
            try:
                rclone("copyto", str(archive), remote, "--immutable",
                       "--max-transfer", str(LIMIT), "--cutoff-mode", "hard")
                received = work / "verified.tar.gz"
                rclone("copyto", remote, str(received), "--max-transfer",
                       str(LIMIT), "--cutoff-mode", "hard")
                if digest(archive) != digest(received):
                    raise RuntimeError("Remote verification failed")
            except Exception:
                try:
                    rclone("deletefile", remote)
                except Exception:
                    pass
                raise
            index = STATE / "verified.json"
            names = json.loads(index.read_text()) if index.exists() else []
            names.append(name)
            save_json(index, names)
            save_json(STATE / "last-success.json", {"name": name, "bytes": size, "timestamp": now.isoformat()})
            rotate(now.astimezone(ZoneInfo("Europe/Oslo")))
            publish_status("success")
            print("Verified backup:", name, size, "bytes")

def publish_status(outcome):
    now = dt.datetime.now(dt.timezone.utc)
    month = now.strftime("%Y-%m")
    def read(name, default):
        path = STATE / name
        return json.loads(path.read_text()) if path.exists() else default
    data = read("last-success.json", {})
    data.update(names=read("verified.json", []), usage_month=month,
                usage=read("usage-" + month, 0), outcome=outcome,
                monthly_mb=MONTH_LIMIT / 1000000, upload_mb=LIMIT / 1000000, bandwidth_kbs=BANDWIDTH)
    data["weekly_count"], data["monthly_count"] = retention(data["names"], now.astimezone(ZoneInfo("Europe/Oslo")), counts=True)
    public = Path("/var/lib/willinghub-backup-public/status.json")
    save_json(public, data)
    public.chmod(0o644)

def notify_failure():
    try:
        settings = json.loads(Path("/etc/willinghub-discord.json").read_text())
        url = settings["discord_webhook"]
        if not re.fullmatch(r"https://discord\.com/api/webhooks/[0-9]+/[A-Za-z0-9_-]+", url):
            return
        request = urllib.request.Request(url, data=json.dumps({
            "content": "Willing Hub: Sikkerhetskopiering mislyktes. Sjekk Config eller systemloggen."
        }).encode(), headers={"Content-Type": "application/json", "User-Agent": "WillingHub/1.0"})
        with urllib.request.urlopen(request, timeout=10):
            pass
    except Exception:
        pass

if __name__ == "__main__":
    if sys.argv[1:] == ["--snapshot-stdout"]:
        snapshot(Path.cwd() / "snapshot.db")
        with open("snapshot.db", "rb") as source:
            shutil.copyfileobj(source, sys.stdout.buffer)
        sys.exit(0)
    try:
        main()
    except Offline:
        publish_status("offline")
        print("Backup skipped: Google API network unavailable")
    except BlockingIOError:
        print("Backup already running")
    except Exception:
        try:
            publish_status("failed")
        except Exception:
            pass
        notify_failure()
        raise SystemExit("Backup failed; previous verified backups retained where possible")

