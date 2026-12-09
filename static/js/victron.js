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
            data.solar.voltage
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