import json
import sqlite3
import time
import uuid
from contextlib import closing
from pathlib import Path
from flask import jsonify, request, Response
from .runtime import chat

def init_ai(app, snapshot, forecast, db_path):
    path = Path(db_path).with_name("ai_feedback.db")
    def connect():
        db = sqlite3.connect(path)
        db.row_factory = sqlite3.Row
        db.execute("""CREATE TABLE IF NOT EXISTS feedback (
            id TEXT PRIMARY KEY, created REAL, question TEXT, detail TEXT,
            elapsed_ms REAL, rating INTEGER, correction TEXT)""")
        return db

    @app.post("/api/ai/chat")
    def ai_chat():
        data = request.get_json(silent=True)
        q = data.get("question") if isinstance(data, dict) else None
        if not isinstance(q, str) or not q.strip() or len(q) > 500:
            return jsonify(error="Skriv et spørsmål på maks 500 tegn."), 400
        start = time.monotonic()
        try:
            sensor_data = snapshot()
            forecast_data = None
            def get_forecast():
                nonlocal forecast_data
                if forecast_data is None:
                    forecast_data = forecast()
                return forecast_data
            parts = chat(q.strip(), sensor_data, get_forecast)
            elapsed = round((time.monotonic()-start)*1000)
            with closing(connect()) as db, db:
                for part in parts:
                    part["id"] = uuid.uuid4().hex
                    part["encoder"] = "encoder_v1"
                    part["decoder"] = "decoder_v2"
                    part["sensor_snapshot"] = sensor_data
                    if part["intent"] == "battery_prediction":
                        part["forecast"] = forecast_data
                    db.execute("INSERT INTO feedback VALUES (?, ?, ?, ?, ?, NULL, NULL)",
                        (part["id"], time.time(), q, json.dumps(part, ensure_ascii=False), elapsed))
            return jsonify(parts=parts, elapsed_ms=elapsed)
        except Exception:
            app.logger.exception("Willing AI failed")
            return jsonify(error="Willing AI er midlertidig utilgjengelig."), 503

    @app.post("/api/ai/feedback")
    def ai_feedback():
        data = request.get_json(silent=True)
        if not isinstance(data, dict):
            return jsonify(error="Ugyldig feedback"), 400
        rating, correction, ident = data.get("rating"), data.get("correction", ""), data.get("id")
        if type(rating) is not int or rating not in (-1, 1) or not isinstance(correction, str) or len(correction)>2000 or not isinstance(ident, str):
            return jsonify(error="Ugyldig feedback"), 400
        with closing(connect()) as db, db:
            changed = db.execute("UPDATE feedback SET rating=?, correction=? WHERE id=?",
                                 (rating, correction, ident)).rowcount
        return (jsonify(ok=True) if changed else (jsonify(error="Svar ikke funnet"), 404))

    @app.get("/api/ai/status")
    def ai_status():
        with closing(connect()) as db:
            row = db.execute("SELECT COUNT(*), COUNT(rating), COALESCE(SUM(rating=1),0), COALESCE(SUM(rating=-1),0), AVG(elapsed_ms) FROM feedback").fetchone()
        return jsonify(total=row[0], rated=row[1], good=row[2], bad=row[3], elapsed_ms=row[4], encoder="encoder_v1", decoder="decoder_v2")

    @app.get("/api/ai/export")
    def ai_export():
        with closing(connect()) as db:
            rows = [dict(row) for row in db.execute("SELECT * FROM feedback WHERE rating IS NOT NULL ORDER BY created")]
        for row in rows:
            row["detail"] = json.loads(row["detail"])
            row["encoder"] = row["detail"].get("encoder", "encoder_v1")
            row["decoder"] = row["detail"].get("decoder", "decoder_v2")
        return Response(json.dumps(rows, ensure_ascii=False, indent=2), mimetype="application/json",
                        headers={"Content-Disposition": "attachment; filename=willing-ai-feedback.json", "Cache-Control": "no-store"})
