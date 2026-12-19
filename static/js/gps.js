const labels = {
    connected: "Tilkoblet",
    delayed: "Forsinket",
    lost: "GPS-signal mistet",
    searching: "Søker etter satellitter",
    unavailable: "Ikke tilgjengelig",
};
const finite = value => typeof value === "number" && Number.isFinite(value);
const metric = (value, digits, unit = "") => finite(value)
    ? value.toLocaleString("nb-NO", { minimumFractionDigits: digits, maximumFractionDigits: digits }) + unit : "—";
function degrees(value, latitude) {
    if (!finite(value)) return "—";
    const total = Math.round(Math.abs(value) * 60000);
    const deg = Math.floor(total / 60000);
    const min = (total % 60000) / 1000;
    const hemi = latitude ? (value < 0 ? "S" : "N") : (value < 0 ? "W" : "E");
    return deg + "° " + metric(min, 3) + "′ " + hemi;
}
function ageText(age) {
    if (!finite(age)) return "Ingen posisjon mottatt";
    if (age < 5) return "Sist målt for " + Math.round(age) + " s siden";
    if (age < 60) return "Sist målt for " + Math.floor(age) + " s siden";
    if (age < 3600) return "Sist målt for " + Math.floor(age / 60) + " min siden";
    return "Sist målt for " + Math.floor(age / 3600) + " t siden";
}
export function initGPS() {
    const el = id => document.getElementById(id);
    let last = null;
    let mapStamp = null;
    let pending = false;
    const visible = () => !document.hidden && (
        el("status-view").classList.contains("active") || el("navigation-view").classList.contains("active")
    );
    const set = (id, value) => { el(id).textContent = value; };
    function render(data, apiError = false) {
        const state = apiError ? "unavailable" : data.status;
        const label = apiError ? "Willing Hub utilgjengelig" : labels[state] || labels.unavailable;
        el("gpsStatus").dataset.gpsState = state;
        el("statusGpsNote").dataset.gpsState = state;
        set("gpsStatus", label);
        const hasPosition = finite(data.lat) && finite(data.lon);
        const lat = degrees(data.lat, true), lon = degrees(data.lon, false);
        set("statusGpsCoordinates", hasPosition ? lat + " · " + lon : "—");
        set("gpsLat", lat);
        set("gpsLon", lon);
        const note = hasPosition ? (data.fresh && !apiError ? "" : "Siste kjente posisjon · ") + (apiError ? "Oppdateringstid ukjent" : ageText(data.age_seconds))
            : "Ingen posisjon mottatt";
        set("statusGpsNote", label + " · " + note);
        set("gpsNote", note + (data.fresh && data.course == null ? " · Kurs vises først ved fart over ca. 0,5 kn." : ""));
        const fresh = data.fresh && !apiError;
        set("gpsSpeed", fresh ? metric(data.speed_knots, 1, " kn") : "—");
        set("gpsCourse", fresh ? metric(data.course, 1, "°") : "—");
        set("gpsFix", fresh ? (data.mode === 3 ? "3D" : "2D") : "—");
        set("gpsSatellites", fresh ? metric(data.satellites_used, 0) + " / " + metric(data.satellites_visible, 0) : "—");
        set("gpsHdop", fresh ? metric(data.hdop, 2) : "—");
        set("gpsError", fresh ? metric(data.horizontal_error_m, 1, " m") : "—");
        el("gpsMapRefresh").disabled = !hasPosition || apiError;
        if (mapStamp) {
            set("gpsMapNote", "Kartmarkør fra " + new Date(mapStamp).toLocaleString("nb-NO") +
                " · " + (fresh ? "Trykk Vis posisjon for å oppdatere." : "GPS ikke fersk – viser tidligere posisjon."));
        }
    }
    async function refresh() {
        if (pending || !visible()) return;
        pending = true;
        const controller = new AbortController();
        const timeout = setTimeout(() => controller.abort(), 4000);
        try {
            const response = await fetch("/api/gps", { cache: "no-store", signal: controller.signal });
            if (!response.ok) throw new Error("GPS");
            last = await response.json();
            render(last);
        } catch {
            // Do not keep a green/live display if our own backend is unreachable.
            render({ ...(last || {}), age_seconds: null, fresh: false }, true);
        } finally {
            clearTimeout(timeout);
            pending = false;
        }
    }
    el("gpsMapRefresh").addEventListener("click", () => {
        if (!last || !finite(last.lat) || !finite(last.lon)) return;
        const {lat, lon} = last;
        const dlat = .012;
        const dlon = Math.min(.08, dlat / Math.max(.15, Math.cos(lat * Math.PI / 180)));
        const bounds = [Math.max(-180,lon-dlon), Math.max(-85,lat-dlat), Math.min(180,lon+dlon), Math.min(85,lat+dlat)];
        const url = new URL("https://www.openstreetmap.org/export/embed.html");
        url.search = new URLSearchParams({ bbox: bounds.join(","), layer: "mapnik", marker: lat + "," + lon });
        const map = el("gpsMap");
        map.src = url.href;
        map.hidden = false;
        mapStamp = last.time;
        render(last);
    });
    // Only poll while a GPS card is on screen, with no overlapping requests.
    setInterval(refresh, 3000);
    document.addEventListener("visibilitychange", refresh);
    window.addEventListener("hashchange", refresh);
    refresh();
}
