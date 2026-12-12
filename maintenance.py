import sqlite3
from calendar import monthrange
from contextlib import contextmanager
from datetime import date, datetime
from zoneinfo import ZoneInfo

from flask import Blueprint, abort, current_app, render_template, request


maintenance = Blueprint("maintenance", __name__)
CATEGORIES = ("periodic", "replacement")


@contextmanager
def connect():
    db = sqlite3.connect(current_app.config["MAINTENANCE_DB_PATH"])
    db.row_factory = sqlite3.Row
    try:
        with db:
            yield db
    finally:
        db.close()


def init_maintenance(app, db_path):
    app.config["MAINTENANCE_DB_PATH"] = db_path
    app.register_blueprint(maintenance)
    with app.app_context(), connect() as db:
        db.executescript("""
            CREATE TABLE IF NOT EXISTS maintenance_items (
                id INTEGER PRIMARY KEY,
                category TEXT NOT NULL CHECK (category IN ('periodic', 'replacement')),
                title TEXT NOT NULL,
                notes TEXT NOT NULL,
                next_on TEXT,
                interval_months INTEGER
            );
            CREATE TABLE IF NOT EXISTS maintenance_log (
                id INTEGER PRIMARY KEY,
                item_id INTEGER NOT NULL REFERENCES maintenance_items(id),
                done_on TEXT NOT NULL,
                notes TEXT NOT NULL
            );
            CREATE INDEX IF NOT EXISTS maintenance_log_item_date
                ON maintenance_log (item_id, done_on DESC, id DESC);
        """)


def parse_date(field):
    value = request.form.get(field, "")
    return date.fromisoformat(value) if value else None


def add_months(day, months):
    year, month_index = divmod(day.year * 12 + day.month - 1 + months, 12)
    month = month_index + 1
    return date(year, month, min(day.day, monthrange(year, month)[1]))


def item_fields():
    category = request.form.get("category")
    title = request.form.get("title", "").strip()
    notes = request.form.get("notes", "").strip()
    interval = request.form.get("interval_months", "").strip()
    months = int(interval) if interval and category == "periodic" else None
    if category not in CATEGORIES or not title or len(title) > 120 or len(notes) > 2000:
        raise ValueError
    if months is not None and not 1 <= months <= 120:
        raise ValueError
    return category, title, notes, parse_date("next_on"), months


@maintenance.route("/maintenance", methods=["GET", "POST"])
def index():
    today = datetime.now(ZoneInfo("Europe/Oslo")).date()
    with connect() as db:
        if request.method == "POST":
            if request.headers.get("X-Willing-Hub") != "maintenance":
                abort(403)
            try:
                save(db, today)
            except (ValueError, OverflowError):
                return "Sjekk at navn, dato og eventuelt intervall er gyldige.", 400
        items = db.execute("""
            SELECT * FROM maintenance_items
            ORDER BY next_on IS NULL, next_on, title COLLATE NOCASE, id
        """).fetchall()
        history = {}
        for entry in db.execute("SELECT * FROM maintenance_log ORDER BY done_on DESC, id DESC"):
            history.setdefault(entry["item_id"], []).append(entry)
    return render_template("maintenance.html", items=items, history=history, today=today.isoformat())


def save(db, today):
    action = request.form.get("action")
    if action == "create":
        category, title, notes, next_on, months = item_fields()
        done_on = parse_date("done_on")
        if done_on and done_on > today:
            raise ValueError
        if next_on is None and done_on and months:
            next_on = add_months(done_on, months)
        cursor = db.execute("""
            INSERT INTO maintenance_items (category, title, notes, next_on, interval_months)
            VALUES (?, ?, ?, ?, ?)
        """, (category, title, notes, next_on, months))
        if done_on:
            db.execute("INSERT INTO maintenance_log (item_id, done_on, notes) VALUES (?, ?, '')",
                       (cursor.lastrowid, done_on))
        return

    db.execute("BEGIN IMMEDIATE")
    item_id = request.form.get("item_id", type=int)
    item = db.execute("SELECT * FROM maintenance_items WHERE id = ?", (item_id,)).fetchone()
    if item is None:
        abort(404)
    if action == "edit":
        db.execute("""
            UPDATE maintenance_items
            SET category = ?, title = ?, notes = ?, next_on = ?, interval_months = ?
            WHERE id = ?
        """, (*item_fields(), item_id))
    elif action == "log":
        done_on = parse_date("done_on")
        next_on = parse_date("next_on")
        notes = request.form.get("notes", "").strip()
        if not done_on or done_on > today or len(notes) > 2000:
            raise ValueError
        latest = db.execute("SELECT MAX(done_on) FROM maintenance_log WHERE item_id = ?",
                            (item_id,)).fetchone()[0]
        if latest is None or done_on.isoformat() >= latest:
            if next_on is None and item["interval_months"]:
                next_on = add_months(done_on, item["interval_months"])
            db.execute("UPDATE maintenance_items SET next_on = ? WHERE id = ?", (next_on, item_id))
        db.execute("INSERT INTO maintenance_log (item_id, done_on, notes) VALUES (?, ?, ?)",
                   (item_id, done_on, notes))
    else:
        raise ValueError
