// static/js/victron.js


import {
    setText
} from "./utils.js";


import {
    selectedRanges
} from "./state.js";


import {
    updateBatteryCharts,
    updateSolarChart
} from "./charts.js";


// ============================================================
// LIVE DATA
// ============================================================


const statusNumber = new Intl.NumberFormat("nb-NO", { maximumFractionDigits: 1 });

function updateBatteryAlert(soc) {
    const hasReading = Number.isFinite(soc) && soc >= 0 && soc <= 100;
    const critical = hasReading && soc < 15;
    const warning = hasReading && soc >= 15 && soc < 30;
    document.getElementById("statusBatteryCritical").hidden = !critical;
    document.getElementById("statusBatteryWarning").hidden = !warning;
    const empty = document.getElementById("statusAlertEmpty");
    empty.hidden = critical || warning;
    const message = hasReading ? "Ingen aktive batterivarsler." : "Venter på batteridata.";
    if (empty.textContent !== message) empty.textContent = message;
}

function updateStatusBattery(battery) {
    const ready = battery?.fresh && battery.voltage > 0;
    updateBatteryAlert(ready ? battery.soc : null);
    const age = battery?.age_seconds;
    setText(["configBle"], Number.isFinite(age)
        ? age < 60 ? `${age} sek siden` : `${Math.floor(age / 60)} min siden`
        : "Ingen måling");
    const power = document.getElementById("statusBatteryPower");
    const watts = ready && Number.isFinite(battery.power) ? Math.round(battery.power) : null;
    const flow = watts > 0 ? "in" : watts < 0 ? "out" : "idle";
    power.dataset.flow = flow;
    power.textContent = watts === null ? "– W" : `${watts > 0 ? "+" : ""}${statusNumber.format(watts)} W`;
    setText(["statusBatterySoc"], ready && Number.isFinite(battery.soc) ? `${statusNumber.format(battery.soc)} %` : "– %");
    setText(["statusBatteryNote"], watts === null ? "Venter på SmartShunt"
        : flow === "in" ? "Lades" : flow === "out" ? "Tappes" : "Ingen netto effekt");
}

const energyNumber = new Intl.NumberFormat("nb-NO", { maximumFractionDigits: 3 });

function updateBlueSmart(charger, energy) {
    for (const [id, value, formatter] of [
        ["chargerVoltage", charger?.voltage, energyNumber],
        ["chargerCurrent", charger?.current, statusNumber],
        ["chargerPower", charger?.power, statusNumber],
        ["chargerEnergyDay", energy?.day, energyNumber],
        ["chargerEnergyWeek", energy?.week, energyNumber],
        ["chargerEnergyTotal", energy?.total, energyNumber],
    ]) {
        setText([id], Number.isFinite(value) ? formatter.format(value) : "–");
    }
    const state = charger?.state;
    setText(["chargerStage"], state
        ? state.replaceAll("_", " ").replace(/^./, letter => letter.toUpperCase())
        : "–");
}

export async function updateLiveData() {

    try {

        const response =
            await fetch(
                "/api/victron"
            );


        if (!response.ok) {

            throw new Error(
                `HTTP ${response.status}`
            );

        }


        const data =
            await response.json();


        updateStatusBattery(data.battery);
        updateBlueSmart(data.charger, data.charger_energy);

        setText(
            ["soc"],
            data.battery.soc
        );


        setText(
            [
                "battery-voltage",
                "batteryVoltage"
            ],
            data.battery.voltage
        );


        setText(
            [
                "battery-current",
                "batteryCurrent"
            ],
            data.battery.current
        );


        setText(
            [
                "solar-power",
                "solarPower"
            ],
            data.solar.power
        );


        setText(
            [
                "solar-voltage",
                "solarVoltage"
            ],
            data.solar.voltage ?? "–"
        );


        if (
            data.solar.current !== undefined
        ) {

            setText(
                [
                    "solar-current",
                    "solarCurrent"
                ],
                data.solar.current
            );

        }


        setText(
            ["charger-state"],
            data.solar.state
        );


    }

    catch (error) {
        updateStatusBattery();
        updateBlueSmart();

        console.error(
            "Klarte ikke hente Victron-data:",
            error
        );

    }

}


// ============================================================
// HISTORIKK
// ============================================================


async function fetchHistory(url) {

    const response =
        await fetch(
            url
        );


    if (!response.ok) {

        throw new Error(
            `HTTP ${response.status}`
        );

    }


    return await response.json();

}


// ============================================================
// BATTERIHISTORIKK
// ============================================================


export async function updateBatteryHistory(
    range = selectedRanges.battery
) {

    try {

        const data =
            await fetchHistory(
                `/api/history?range=${{ hour: "minute", day: "hour", week: "day" }[range]}`
            );


        if (range !== selectedRanges.battery) return;

        updateBatteryCharts(
            data,
            range
        );

    }

    catch (error) {

        console.error(
            "Klarte ikke hente batterihistorikk:",
            error
        );

    }

}


// ============================================================
// SOLCELLEHISTORIKK
// ============================================================


export async function updateSolarHistory(
    range = selectedRanges.solar
) {

    try {

        const data =
            await fetchHistory(
                `/api/history?range=solar-${range}`
            );


        if (range === selectedRanges.solar) updateSolarChart(data);

    }

    catch (error) {

        console.error(
            "Klarte ikke hente solcellehistorikk:",
            error
        );

    }

}


// ============================================================
// START AUTOMATISKE OPPDATERINGER
// ============================================================


export function startVictronUpdates() {
    import("./battery-forecast.js")
        .then(({ initBatteryForecast }) => initBatteryForecast())
        .catch(error => console.error("Kunne ikke starte batteriprognosen:", error));

    // Liveverdier hvert sekund
    setInterval(
        updateLiveData,
        1000
    );


    // Historikk hvert 10. sekund
    setInterval(
        () => {

            updateBatteryHistory();

            updateSolarHistory();

        },
        10000
    );


    // Første henting
    updateLiveData();

    updateBatteryHistory();

    updateSolarHistory();

}
