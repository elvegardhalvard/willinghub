const dialog = document.getElementById("batteryForecastDialog");
const button = document.getElementById("batteryForecastButton");
const form = document.getElementById("batteryForecastOptions");
const limit = form?.elements.limit;
const scenario = form?.elements.scenario;
const result = document.getElementById("batteryForecastResult");
const basis = document.getElementById("batteryForecastBasis");
const number = new Intl.NumberFormat("nb-NO", { maximumFractionDigits: 1 });
const wholeNumber = new Intl.NumberFormat("nb-NO", { maximumFractionDigits: 0 });
let forecast;
let fetching = false;

function formatTime(hours) {
    if (hours < 1) return `${Math.max(1, Math.round(hours * 60))} min`;
    if (hours < 48) return `${number.format(hours)} t`;
    return `${number.format(hours / 24)} døgn`;
}

function renderForecast() {
    if (!forecast || !form.checkValidity()) return;
    const minimum = limit.valueAsNumber;
    const sample = forecast[scenario.value];
    const label = scenario.value === "net" ? "som siste døgn" : "uten sol";
    let summary = "Venter på batteridata";
    if (forecast.soc !== null) {
        if (forecast.soc <= minimum) {
            summary = `Batteriet er på eller under ${minimum} %`;
        } else if (sample.daily_wh === null) {
            summary = "For lite historikk til prognose";
        } else if (sample.daily_wh <= 0) {
            summary = "Batteriet tappes ikke i dette scenarioet";
        } else {
            const availableWh = (forecast.soc - minimum) / 100 * forecast.capacity_wh;
            summary = `Ca. ${formatTime(availableWh / sample.daily_wh * 24)} til ${minimum} % ${label}`;
        }
    }

    const notes = [`${wholeNumber.format(Math.floor(sample.coverage * 100))} % måledekning siste 24 timer. Prognosen krever minst 90 %.`];
    if (sample.daily_wh !== null) {
        const flow = sample.daily_wh < 0 ? "netto lading" : "nettoforbruk";
        notes.push(`${wholeNumber.format(Math.abs(sample.daily_wh))} Wh/døgn i ${flow}. Beregnet med en batteribank på 200 Ah ved 12,8 V.`);
    }
    if (forecast.charger_wh > 0) {
        notes.push(`Blue Smart leverte ${wholeNumber.format(forecast.charger_wh)} Wh siste døgn. Ladingen inngår i prognosen, også i scenarioet uten sol.`);
    }
    if (forecast.uses_legacy) {
        notes.push("Eldre målinger mangler informasjon om hvor ferske avlesningene var.");
    }
    if (scenario.value === "without_solar") {
        notes.push("Uten sol er et anslag der målt solproduksjon trekkes fra energibalansen.");
    }

    button.textContent = summary;
    result.textContent = summary;
    basis.textContent = notes.join(" ");
}

async function refreshForecast() {
    if (fetching) return;
    fetching = true;
    try {
        const response = await fetch("/api/battery-forecast", { cache: "no-store" });
        if (!response.ok) throw new Error(`HTTP ${response.status}`);
        forecast = await response.json();
        renderForecast();
    } catch {
        forecast = undefined;
        button.textContent = "Kunne ikke hente batteriprognosen";
        result.textContent = button.textContent;
        basis.textContent = "";
    } finally {
        fetching = false;
    }
}

export function initBatteryForecast() {
    if (!dialog || !button || !limit || !scenario || !result || !basis) return;

    try {
        const settings = JSON.parse(localStorage.getItem("willinghub.batteryForecast"));
        if (Number.isInteger(settings?.limit) && settings.limit >= 0 && settings.limit <= 100) {
            limit.value = settings.limit;
        }
        if (settings?.scenario === "without_solar") scenario.value = settings.scenario;
    } catch {
        // Forecast works when browser storage is unavailable.
    }

    form.addEventListener("submit", event => event.preventDefault());
    form.addEventListener("input", () => {
        if (!form.checkValidity()) return;
        renderForecast();
        try {
            localStorage.setItem("willinghub.batteryForecast", JSON.stringify({
                limit: limit.valueAsNumber,
                scenario: scenario.value,
            }));
        } catch {
            // Keep the selection for this page even without browser storage.
        }
    });

    button.addEventListener("click", event => {
        event.stopPropagation();
        dialog.showModal();
        refreshForecast();
    });
    dialog.querySelector("button").addEventListener("click", () => dialog.close());
    refreshForecast();
    setInterval(refreshForecast, 60_000);
}
