"""Local inference only; no equipment control or network calls."""
import json
import math
import re
import threading
from pathlib import Path

ROOT = Path(__file__).resolve().parent / "models"
LOCK = threading.Lock()
_models = None

def models():
    global _models
    with LOCK:
        if _models is None:
            import onnxruntime as ort
            opts = ort.SessionOptions()
            opts.intra_op_num_threads = 1
            opts.inter_op_num_threads = 1
            opts.execution_mode = ort.ExecutionMode.ORT_SEQUENTIAL
            _models = tuple((json.loads((ROOT / (name + ".json")).read_text()),
                ort.InferenceSession(str(ROOT / (name + ".onnx")), opts,
                                     providers=["CPUExecutionProvider"]))
                for name in ("encoder_v1", "decoder_v2"))
        return _models

def run(meta, session, ids):
    import numpy as np
    n = meta["input_length"]
    if not 0 < len(ids) <= n:
        raise ValueError("Invalid token length")
    x = np.full((1, n), meta["config"]["pad_id"], dtype=np.int64)
    x[0, :len(ids)] = ids
    return session.run(["logits"], {"tokens": x})[0]

def predict(text):
    import numpy as np
    (m, s), _ = models()
    c, v = m["config"], m["vocab"]
    ids = [v.get(t, c["unk_id"]) for t in re.findall(r"\w+", text.lower())]
    logits = run(m, s, ids[:m["input_length"]] or [c["unk_id"]])[0]
    probs = np.exp(logits - logits.max())
    probs /= probs.sum()
    i = int(probs.argmax())
    return m["classes"][i], float(probs[i])

def generate(prompt):
    _, (m, s) = models()
    c, v = m["config"], m["vocab"]
    inverse = {i: t for t, i in v.items()}
    ids = [c["bos_id"]] + [v.get(t, c["unk_id"]) for t in
        re.findall(r"<VALUE>|[\s\S]", prompt)] + [c["sep_id"]]
    result = []
    for _ in range(min(80, m["input_length"] - len(ids))):
        logits = run(m, s, ids)[0, len(ids)-1].copy()
        logits[[c[k] for k in ("pad_id", "bos_id", "sep_id", "unk_id")]] = -float("inf")
        token = int(logits.argmax())
        if token == c["eos_id"]:
            return "".join(result)
        ids.append(token)
        result.append(inverse[token])
    return ""

def safe_response(prompt, intent):
    values = re.findall(r"-?\d+(?:[.,]\d+)?", prompt)
    if len(values) != 1:
        return prompt
    masked = re.sub(r"-?\d+(?:[.,]\d+)?", "<VALUE>", prompt)
    response = generate(masked)
    # Accept only known semantic templates from decoder training.
    allowed = {
        "battery_status": ["Du har <VALUE> % batteri igjen.", "Batterinivået er på <VALUE> %.", "Batteriene er ladet til <VALUE> prosent.", "Det er <VALUE> prosent batteri igjen."],
        "solar_status": ["Solcellene produserer <VALUE> watt.", "Solcellepanelet leverer <VALUE> W.", "Du får <VALUE> watt fra solcellene."],
        "charger_status": ["Batteriladeren leverer <VALUE> ampere.", "Ladestrømmen er på <VALUE> A.", "Laderen gir <VALUE> ampere."],
        "battery_prediction": ["Batteriene holder i omtrent <VALUE> timer.", "Du har omtrent <VALUE> timer igjen.", "Med dagens forbruk holder batteriene i <VALUE> timer."]
    }
    if response not in allowed.get(intent, []):
        return prompt
    return response.replace("<VALUE>", values[0].replace(".", ","))

def finite(v):
    return isinstance(v, (int, float)) and not isinstance(v, bool) and math.isfinite(v)

CLIMATE_ROOMS = {"forepeak": "Forpigg", "saloon": "Salong"}
CLIMATE_INTENTS = ("temperature_status", "humidity_status", "climate_status")
ROOM_PATTERNS = {
    "forepeak": r"\b(?:forpigg(?:en)?|forlugar(?:en)?)\b",
    "saloon": r"\bsalong(?:en)?\b",
}
UNSUPPORTED_LOCATION = re.compile(
    r"\b(?:ute|utendørs|ute(?:temperatur)\w*|sjøen|sjø(?:temperatur)\w*|"
    r"motor(?:en|rommet|temperatur\w*)?|kjølevann\w*|batteri(?:et|ene)?)\b",
    re.I,
)


def climate_rooms(question):
    return [room for room, pattern in ROOM_PATTERNS.items()
            if re.search(pattern, question, re.I)]


def climate_intent(question):
    """Explicit cabin climate requests, including humidity absent from encoder v1."""
    temp = bool(re.search(r"\b(?:temperatur\w*|temp|varmt|kaldt|frost)\b",
                          question, re.I))
    humidity = bool(re.search(r"\b(?:luftfukt\w*|fuktighet\w*|fuktig\w*|fukt)\b",
                              question, re.I))
    if climate_rooms(question) and re.search(r"\bgrader\b", question, re.I):
        temp = True
    if temp and humidity:
        return "climate_status"
    if temp:
        return "temperature_status"
    if humidity:
        return "humidity_status"
    return None


def climate_answer(intent, snapshot, question=""):
    if UNSUPPORTED_LOCATION.search(question):
        return None, "Jeg har bare temperatur- og luftfuktighetsdata fra salongen og forpiggen."
    climate = snapshot.get("climate") or {}
    rooms = climate_rooms(question) or list(CLIMATE_ROOMS)
    metrics = []
    if intent in ("temperature_status", "climate_status"):
        metrics.append(("temperature_c", "temperatur", "°C", -50, 100))
    if intent in ("humidity_status", "climate_status"):
        metrics.append(("humidity_pct", "luftfuktighet", "%", 0, 100))

    answers = []
    for room in rooms:
        label = CLIMATE_ROOMS[room]
        reading = climate.get(room) or {}
        if not reading.get("configured"):
            answers.append(f"{label}: sensoren er ikke konfigurert.")
            continue
        if reading.get("fresh") is not True:
            answers.append(f"{label}: ingen ferske klimadata.")
            continue
        values = []
        for field, metric, unit, lower, upper in metrics:
            value = reading.get(field)
            if finite(value) and lower <= value <= upper:
                formatted = f"{value:.1f}".replace(".", ",")
                values.append(f"{metric} {formatted} {unit}")
            else:
                values.append(f"ingen gyldig {metric}småling" if metric == "luftfuktighet"
                              else "ingen gyldig temperaturmåling")
        answers.append(f"{label}: " + ", ".join(values) + ".")
    return " ".join(answers), None


def split_questions(text):
    parts = [q.strip() for q in re.split(r",?\s+og\s+|\s+samt\s+|[?;]+", text,
                                        flags=re.I) if q.strip()]
    # Preserve the scope in e.g. "temperatur og luftfuktighet i salongen"
    # or "temperatur i salongen og forpiggen". Keep independent questions apart.
    combined = []
    for part in parts:
        if combined and climate_intent(combined[-1]):
            room_only = bool(climate_rooms(part)) and all(
                token in ("i", "på", "både", "forpiggen", "forpigg", "forlugaren", "forlugar",
                          "salong", "salongen") for token in re.findall(r"\w+", part.lower())
            )
            earlier_rooms = climate_rooms(combined[-1])
            later_rooms = climate_rooms(part)
            same_scope = (not earlier_rooms or not later_rooms or earlier_rooms == later_rooms)
            if not UNSUPPORTED_LOCATION.search(combined[-1] + " " + part) and (
                    room_only or (climate_intent(part) and same_scope)):
                combined[-1] += " og " + part
                continue
        combined.append(part)
    return combined


def answer_intent(intent, snapshot, forecast, question=""):
    if intent in CLIMATE_INTENTS:
        return climate_answer(intent, snapshot, question)
    b, s, c = snapshot["battery"], snapshot["solar"], snapshot.get("charger")
    if intent == "battery_status":
        v = b.get("soc")
        if b.get("fresh") and finite(v) and 0 <= v <= 100 and finite(b.get("voltage")) and b["voltage"] > 0:
            return f"Batteri: {v} %", None
        return None, "Jeg har ingen ferske batteridata."
    if intent == "solar_status":
        v = s.get("power")
        if s.get("fresh") and finite(v) and v >= 0:
            return f"Solcelle: {v} W", None
        return None, "Jeg har ingen ferske solcelledata."
    if intent == "charger_status":
        v = c.get("current") if c else None
        if finite(v) and v >= 0:
            return f"Lader: {v} A", None
        return None, "Jeg har ingen ferske laderdata."
    if intent == "battery_prediction":
        f = forecast()
        soc, daily = f.get("soc"), f["net"].get("daily_wh")
        if finite(soc) and finite(daily) and daily > 0:
            hours = f["capacity_wh"] * soc / 100 / daily * 24
            return f"Batteriprognose: {hours:.1f} timer", None
        return None, "Jeg har ikke tilstrekkelige data eller netto utlading til å beregne batteritid."
    return None, "Denne funksjonen er ikke implementert ennå."

def chat(text, snapshot, forecast):
    status = any(k in text.lower() for k in ("status på båten", "båtstatus", "statusrapport", "hvordan står det til på båten"))
    questions = [(text, i) for i in ("battery_status", "battery_prediction", "solar_status", "charger_status", "climate_status")] if status else [(q, None) for q in split_questions(text)]
    parts = []
    for q, forced in questions[:8]:
        rule = climate_intent(q) if not forced else None
        if forced:
            intent, confidence, routing = forced, None, "status"
        elif rule:
            intent, confidence, routing = rule, None, "climate_rule"
        else:
            intent, confidence = predict(q)
            routing = "encoder"
        prompt = None
        if routing == "encoder" and (confidence < .7 or intent == "unknown"):
            response = "Jeg er usikker på hva du mener."
        else:
            prompt, error = answer_intent(intent, snapshot, forecast, "" if forced else q)
            # Climate values come directly from the sensor snapshot. The old
            # decoder was not trained to render climate/room combinations.
            response = error if error else (prompt if intent in CLIMATE_INTENTS
                                            else safe_response(prompt, intent))
        parts.append(dict(question=q, intent=intent, confidence=confidence, prompt=prompt,
                          response=response, routing=routing))
    return parts
