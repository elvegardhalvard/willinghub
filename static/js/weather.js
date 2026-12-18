const symbols = {
    clearsky: ["☀️", "Klart"], fair: ["🌤️", "Lettskyet"],
    partlycloudy: ["⛅", "Delvis skyet"], cloudy: ["☁️", "Overskyet"],
    fog: ["🌫️", "Tåke"],
};

function weatherSymbol(code) {
    if (!code) return ["–", "Ikke tilgjengelig"];
    const key = code.replace(/_(day|night|polartwilight)$/, "");
    if (key === "clearsky" && code.endsWith("_night")) return ["🌙", "Klart"];
    if (symbols[key]) return symbols[key];
    if (key.includes("thunder")) return ["⛈️", "Torden"];
    if (key.includes("sleet")) return ["🌨️", "Sludd"];
    if (key.includes("snow")) return ["❄️", key.includes("showers") ? "Snøbyger" : "Snø"];
    if (key.includes("rain")) return ["🌧️", key.includes("showers") ? "Regnbyger" : "Regn"];
    return ["–", "Ikke tilgjengelig"];
}

const number = (value, unit, digits = 1) =>
    typeof value === "number" && Number.isFinite(value)
        ? value.toLocaleString("nb-NO", { maximumFractionDigits: digits }) + " " + unit
        : "–";

function windText(row) {
    const direction = typeof row.direction === "number" && Number.isFinite(row.direction)
        ? ["N", "NØ", "Ø", "SØ", "S", "SV", "V", "NV"][((Math.round(row.direction / 45) % 8) + 8) % 8]
        : "";
    return [direction, number(row.wind, "m/s")].filter(Boolean).join(" ");
}

const timeFormat = new Intl.DateTimeFormat("nb-NO", {
    timeZone: "Europe/Oslo", hour: "2-digit", minute: "2-digit",
});
const dateFormat = new Intl.DateTimeFormat("nb-NO", {
    timeZone: "Europe/Oslo", day: "numeric", month: "short", hour: "2-digit", minute: "2-digit",
});

export function initWeather() {
    const card = document.querySelector(".status-weather");
    if (!card) return;
    const el = id => document.getElementById(id);
    let pending = false;
    let lastData = null;

    function show(data) {
        const location = data.location;
        const rows = (data.forecast || []).filter(row => Date.parse(row.time) + 3600000 > Date.now());
        el("weatherLocation").textContent = location.source === "gps"
            ? "GPS · " + location.latitude.toFixed(4) + "°, " + location.longitude.toFixed(4) + "°"
            : location.name + " · reserveposisjon (uten GPS)";
        el("weatherNow").hidden = !rows.length;
        el("weatherHourly").hidden = !rows.length;
        const status = el("weatherStatus");
        const messages = [];
        if (data.forecast_location_mismatch) messages.push("Posisjonen har endret seg; varselet gjelder tidligere posisjon.");
        if (data.error) messages.push(data.error + (rows.length ? " – viser sist hentede varsel." : "."));
        else if (data.stale && !data.forecast_location_mismatch) messages.push("Varselet er ikke oppdatert.");
        if (!rows.length) messages.push("Ingen gyldige timer tilgjengelig.");
        if (data.updated) messages.push("Prognose oppdatert " + dateFormat.format(new Date(data.updated)));
        status.textContent = messages.join(" · ");
        status.dataset.stale = String(Boolean(data.stale || !rows.length));
        const tbody = el("weatherRows");
        tbody.replaceChildren();
        if (!rows.length) return;
        const first = rows[0];
        const [icon, description] = weatherSymbol(first.symbol);
        el("weatherIcon").textContent = icon;
        el("weatherTemp").textContent = number(first.temperature, "°C");
        el("weatherDescription").textContent = description + " · kl. " + timeFormat.format(new Date(first.time));
        el("weatherWind").textContent = windText(first);
        el("weatherGust").textContent = number(first.gust, "m/s");
        el("weatherRain").textContent = number(first.precipitation, "mm");
        for (const row of rows) {
            const tr = document.createElement("tr");
            const [glyph, label] = weatherSymbol(row.symbol);
            for (const value of [
                dateFormat.format(new Date(row.time)), glyph + " " + label,
                number(row.temperature, "°C"), windText(row), number(row.gust, "m/s"),
                number(row.precipitation, "mm"),
            ]) {
                const td = document.createElement("td");
                td.textContent = value;
                tr.append(td);
            }
            tbody.append(tr);
        }
    }

    async function refresh() {
        if (pending) return;
        pending = true;
        el("weatherRefresh").disabled = true;
        const controller = new AbortController();
        const timeout = setTimeout(() => controller.abort(), 15000);
        try {
            const response = await fetch("/api/weather", { cache: "no-store", signal: controller.signal });
            if (!response.ok) throw new Error("weather");
            const data = await response.json();
            show(data);
            lastData = data;
        } catch {
            if (lastData) show({ ...lastData, stale: true, error: "Ingen kontakt med værmodulen" });
            else {
                el("weatherLocation").textContent = "Posisjon utilgjengelig";
                el("weatherStatus").textContent = "Kunne ikke hente værmelding.";
                el("weatherStatus").dataset.stale = "true";
            }
        } finally {
            clearTimeout(timeout);
            pending = false;
            el("weatherRefresh").disabled = false;
        }
    }

    el("weatherRefresh").addEventListener("click", refresh);
    const visible = () => !document.hidden && document.getElementById("status-view").classList.contains("active");
    // Only request forecasts while the status view is actually in use.
    const observer = new MutationObserver(() => { if (visible()) refresh(); });
    observer.observe(document.getElementById("status-view"), { attributes: true, attributeFilter: ["class"] });
    document.addEventListener("visibilitychange", () => { if (visible()) refresh(); });
    if (visible()) refresh();
    setInterval(() => { if (visible()) refresh(); }, 60000);
}
