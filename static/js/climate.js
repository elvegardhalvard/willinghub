const rooms = {forepeak: "Forpigg", saloon: "Salong"};
const number = new Intl.NumberFormat("nb-NO", {maximumFractionDigits: 1});
const chartColors = ["#67d9c2", "#f3ae65"];
let charts = {};
let historyRequest = 0;
let lastHistory = 0;
let busy = false;

function render(data, failed = false) {
    const alerts = document.getElementById("climateAlerts");
    const messages = [];
    for (const [room, name] of Object.entries(rooms)) {
        const reading = data?.[room];
        document.querySelectorAll(`[data-climate="${room}"]`).forEach(list => {
            for (const [key, unit] of [["temperature_c", "°C"], ["humidity_pct", "%"], ["battery_pct", "%"]]) {
                const value = reading?.[key];
                list.querySelector(`[data-reading="${key}"]`).textContent =
                    Number.isFinite(value) ? `${number.format(value)} ${unit}` : `– ${unit}`;
            }
            const note = list.parentElement.querySelector("[data-climate-note]");
            note.textContent = failed ? "Klimadata utilgjengelig" :
                !reading?.configured ? "Sensor ikke konfigurert" :
                reading.fresh ? "Sensor aktiv" :
                Number.isFinite(reading.age_seconds) ? `Utdatert · sist sett for ${Math.floor(reading.age_seconds / 60)} min siden` :
                "Venter på Shelly-sensor";
        });
        if (reading?.fresh && Number.isFinite(reading.temperature_c) && reading.temperature_c <= 5) {
            messages.push([reading.temperature_c <= 0 ? "critical" : "warning",
                `${name}: Lav temperatur (${number.format(reading.temperature_c)} °C).`]);
        } else if (reading?.configured && !reading.fresh && reading.age_seconds !== null) {
            messages.push(["warning", `${name}: Ingen ferske sensormålinger.`]);
        }
    }
    const key = JSON.stringify(messages);
    if (alerts.dataset.messages !== key) {
        alerts.dataset.messages = key;
        alerts.replaceChildren(...messages.map(([level, message]) => {
            const p = document.createElement("p");
            p.className = "status-alert";
            p.dataset.level = level;
            p.textContent = message;
            return p;
        }));
    }
}

async function refresh() {
    if (busy) return;
    busy = true;
    try {
        const response = await fetch("/api/climate", {cache: "no-store"});
        if (!response.ok) throw new Error("Climate API");
        render(await response.json());
    } catch {
        render(null, true);
    } finally {
        busy = false;
    }
}

async function refreshHistory() {
    if (!document.getElementById("hvac-view").classList.contains("active")) return;
    const seq = ++historyRequest;
    lastHistory = Date.now();
    const hours = document.getElementById("climateHistoryHours").value;
    const note = document.getElementById("climateHistoryNote");
    try {
        const readings = await Promise.all(Object.keys(rooms).map(async room => {
            const response = await fetch(`/api/climate/${room}/history?hours=${hours}`);
            if (!response.ok) throw new Error("Climate history");
            return response.json();
        }));
        if (seq !== historyRequest) return;
        if (typeof Chart === "undefined") {
            note.textContent = "Grafbiblioteket er ikke tilgjengelig.";
            return;
        }
        for (const [field, id] of [["temperature_c", "climateTemperatureChart"], ["humidity_pct", "climateHumidityChart"]]) {
            const datasets = Object.keys(rooms).map((room, i) => ({
                label: rooms[room], data: readings[i].map(point => ({x: point.timestamp * 1000, y: point[field]})),
                borderColor: chartColors[i], backgroundColor: chartColors[i], pointRadius: 1,
                spanGaps: 900000, parsing: false
            }));
            charts[id]?.destroy();
            charts[id] = new Chart(document.getElementById(id), {
                type: "line", data: {datasets},
                options: {responsive: true, maintainAspectRatio: false, animation: false,
                    scales: {x: {type: "linear", min: Date.now() - Number(hours) * 3600000, max: Date.now(),
                        ticks: {maxTicksLimit: 5, callback: value => new Date(value).toLocaleString("nb-NO", {day: "numeric", month: "numeric", hour: "2-digit", minute: "2-digit"})}},
                        y: field === "humidity_pct" ? {min: 0, max: 100} : {}},
                    plugins: {tooltip: {callbacks: {title: items => new Date(items[0].parsed.x).toLocaleString("nb-NO")}}}}
            });
        }
        note.textContent = readings.some(items => items.length) ? "Målinger lagres omtrent hvert femte minutt." : "Ingen målinger lagret ennå.";
    } catch {
        if (seq === historyRequest) note.textContent = "Kunne ikke hente klimahistorikk.";
    }
}

export function initClimate() {
    refresh();
    document.getElementById("climateHistoryHours").addEventListener("change", refreshHistory);
    const observer = new MutationObserver(() => {
        if (document.getElementById("hvac-view").classList.contains("active")) refreshHistory();
    });
    observer.observe(document.getElementById("hvac-view"), {attributes: true, attributeFilter: ["class"]});
    refreshHistory();
    setInterval(() => {
        refresh();
        if (Date.now() - lastHistory > 60000) refreshHistory();
    }, 10000);
}
