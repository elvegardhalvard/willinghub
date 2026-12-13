import sqlite3
from uuid import uuid4
from flask import jsonify, request

SEED = [["garmin","Garmin-integrasjon"],["ais","AIS"],["offline-maps","Offlinekart"],["anchor-alarm","Ankeralarm"],["autopilot","Autopilotintegrasjon og feilsøking"],["wind","Trådløs vindmåler og vindberegning"],["crossing","Optimal kryssvinkel"],["motion","Krengnings- og bevegelsesmåler"],["logbook","Automatisk loggbok og seilingsstatistikk"],["engine-data","Motorovervåkning og motorinstrumenter"],["fuel","Dieselnivåmåler"],["solar","Solcelletracker"],["charger","Smart landstrømlading"],["start-battery","Overvåkning av startbatteri"],["energy","Forbruksmåling og energisparemodus"],["alternator","Dynamo og DC-DC-lading"],["lights","Smartlys og lysprofiler"],["underwater","Smarte undervannslys"],["fan","ESP32-vifte"],["climate","Klimasensorer og automatisk varme- og avfukterstyring"],["boat-network","Teltonika-ruter og nettverkspanel"],["starlink","Starlink"],["camera","Trådløst overvåkingskamera"],["bilge","Lekkasjesensorer og lensepumpeovervåkning"],["speaker","Høyttaler og talebeskjeder"],["alerts","Flere automatiseringer og pushvarsler"],["panels","Fysiske ESP32-kontrollpaneler"],["touch","Touchskjerm og digitalt instrumentpanel"],["pi","Systemovervåkning av Pi"],["halyards","Dyneema-fall"],["backstay","Dyneema-akterstag"],["furler","Reparasjon av Profurl"],["rig","Inspeksjon av stående rigg"],["st2000","3D-printet kontakt til ST2000+"],["cover","Vinterpresenning"],["booster","Undervannsbooster"],["drone","Drone eller RC-fly til filming"]]

def init_improvements(app, db_path):
    with sqlite3.connect(db_path) as db:
        db.execute("CREATE TABLE IF NOT EXISTS improvements (id TEXT PRIMARY KEY, title TEXT NOT NULL, done INTEGER NOT NULL DEFAULT 0)")
        db.execute("CREATE TABLE IF NOT EXISTS improvements_meta (key TEXT PRIMARY KEY)")
        if db.execute("INSERT OR IGNORE INTO improvements_meta VALUES ('seed_v1')").rowcount:
            db.executemany("INSERT OR IGNORE INTO improvements (id, title) VALUES (?, ?)", SEED)

    @app.route("/api/improvements", methods=["GET", "POST"])
    def improvements():
        with sqlite3.connect(db_path) as db:
            if request.method == "POST":
                data = request.get_json(silent=True)
                title = data.get("title") if isinstance(data, dict) else None
                if not isinstance(title, str) or not 1 <= len(title.strip()) <= 200:
                    return jsonify(error="Skriv inn 1–200 tegn."), 400
                db.execute("INSERT INTO improvements (id, title) VALUES (?, ?)", (uuid4().hex, title.strip()))
            rows = db.execute("SELECT id, title, done FROM improvements ORDER BY rowid").fetchall()
        return jsonify([dict(id=i, title=t, done=bool(d)) for i,t,d in rows])

    @app.route("/api/improvements/<item_id>", methods=["PATCH", "DELETE"])
    def improvement(item_id):
        with sqlite3.connect(db_path) as db:
            if request.method == "DELETE":
                changed = db.execute("DELETE FROM improvements WHERE id = ?", (item_id,)).rowcount
            else:
                data = request.get_json(silent=True)
                if not isinstance(data, dict) or type(data.get("done")) is not bool:
                    return jsonify(error="Ugyldig status."), 400
                changed = db.execute("UPDATE improvements SET done = ? WHERE id = ?", (int(data["done"]), item_id)).rowcount
            if not changed:
                return jsonify(error="Fant ikke forbedringen."), 404
        return jsonify(ok=True)
