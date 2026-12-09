// static/js/charts.js


import {
    formatTimeLabel
} from "./utils.js";


// ============================================================
// DATA
// ============================================================


const batteryHistory = {

    labels: [],

    soc: [],

    voltage: [],

    current: []

};


const solarHistory = {

    labels: [],

    solar: []

};


// ============================================================
// OPPRETT GRAF
// ============================================================


function createChart(
    canvasId,
    label,
    labels,
    dataArray,
    unit,
    type = "line"
) {

    const canvas =
        document.getElementById(
            canvasId
        );


    if (!canvas) {
        return null;
    }


    return new Chart(
        canvas,
        {

            type,


            data: {

                labels: labels,

                datasets: [
                    {

                        label:
                            `${label} (${unit})`,

                        data:
                            dataArray,

                        tension:
                            0.2,

                        pointRadius:
                            0,

                        borderWidth:
                            2,
                        backgroundColor: type === "bar" ? "#38c6d9" : undefined

                    }
                ]

            },


            options: {

                animation:
                    false,

                responsive:
                    true,

                maintainAspectRatio:
                    false,


                interaction: {

                    mode:
                        "index",

                    intersect:
                        false

                },


                scales: {

                    x: {

                        title: {

                            display:
                                true,

                            text:
                                "Tid"

                        }

                    },


                    y: {

                        title: {

                            display:
                                true,

                            text:
                                unit

                        },

                        beginAtZero: type === "bar",
                        grace:
                            "10%"

                    }

                },


                plugins: {

                    legend: {

                        display:
                            false

                    }

                }

            }

        }
    );

}


// ============================================================
// BATTERIGRAFER
// ============================================================


export const socChart =
    createChart(
        "socChart",
        "Batterinivå",
        batteryHistory.labels,
        batteryHistory.soc,
        "%"
    );


export const voltageChart =
    createChart(
        "voltageChart",
        "Batterispenning",
        batteryHistory.labels,
        batteryHistory.voltage,
        "V"
    );


export const currentChart =
    createChart(
        "currentChart",
        "Batteristrøm",
        batteryHistory.labels,
        batteryHistory.current,
        "A"
    );


// ============================================================
// SOLCELLEGRAF
// ============================================================


export const solarChart =
    createChart(
        "solarChart",
        "Solproduksjon",
        solarHistory.labels,
        solarHistory.solar,
        "kWh",
        "bar"
    );


// ============================================================
// OPPDATER BATTERIGRAFER
// ============================================================


export function updateBatteryCharts(
    data,
    range
) {

    batteryHistory.labels.length = 0;

    batteryHistory.soc.length = 0;

    batteryHistory.voltage.length = 0;

    batteryHistory.current.length = 0;


    for (const point of data) {

        batteryHistory.labels.push(
            formatTimeLabel(
                point.timestamp,
                range === "week" ? "day" : "hour"
            )
        );


        batteryHistory.soc.push(
            point.soc
        );


        batteryHistory.voltage.push(
            point.voltage
        );


        batteryHistory.current.push(
            point.current
        );

    }


    if (socChart) {
        socChart.update();
    }


    if (voltageChart) {
        voltageChart.update();
    }


    if (currentChart) {
        currentChart.update();
    }

}


// ============================================================
// OPPDATER SOLCELLEGRAF
// ============================================================


export function updateSolarChart(data) {
    solarHistory.labels.length = 0;
    solarHistory.solar.length = 0;

    for (const point of data) {
        solarHistory.labels.push(point.label);
        solarHistory.solar.push(point.energy_kwh);
    }

    solarChart?.update();
}


// ============================================================
// RESIZE
// ============================================================


export function resizeBatteryCharts() {

    requestAnimationFrame(
        () => {

            if (socChart) {
                socChart.resize();
            }


            if (voltageChart) {
                voltageChart.resize();
            }


            if (currentChart) {
                currentChart.resize();
            }

        }
    );

}


export function resizeSolarChart() {

    requestAnimationFrame(
        () => {

            if (solarChart) {
                solarChart.resize();
            }

        }
    );

}