// static/js/modals.js


import {
    selectedRanges
} from "./state.js";


import {
    updateBatteryHistory,
    updateSolarHistory
} from "./victron.js";


import {
    resizeBatteryCharts,
    resizeSolarChart
} from "./charts.js";


// ============================================================
// ÅPNE / LUKKE MODALER
// ============================================================


export function initModals() {

    const batteryCard =
        document.getElementById(
            "batteryCard"
        );


    const solarCard =
        document.getElementById(
            "solarCard"
        );


    const batteryModal =
        document.getElementById(
            "batteryModal"
        );


    const solarModal =
        document.getElementById(
            "solarModal"
        );


    // ----------------------------------------
    // Batteri
    // ----------------------------------------

    if (
        batteryCard &&
        batteryModal
    ) {

        batteryCard.addEventListener(
            "click",
            () => {

                batteryModal
                    .classList
                    .add("open");


                updateBatteryHistory(
                    selectedRanges.battery
                );


                resizeBatteryCharts();

            }
        );

    }


    // ----------------------------------------
    // Solcelle
    // ----------------------------------------

    if (
        solarCard &&
        solarModal
    ) {

        solarCard.addEventListener(
            "click",
            () => {

                solarModal
                    .classList
                    .add("open");


                updateSolarHistory(
                    selectedRanges.solar
                );


                resizeSolarChart();

            }
        );

    }


    // ----------------------------------------
    // X-knapper
    // ----------------------------------------

    document
        .querySelectorAll(
            ".modal-close"
        )
        .forEach(button => {

            button.addEventListener(
                "click",
                event => {

                    event.stopPropagation();


                    const modalId =
                        button.dataset.close;


                    const modal =
                        document.getElementById(
                            modalId
                        );


                    if (modal) {

                        modal
                            .classList
                            .remove("open");

                    }

                }
            );

        });


    // ----------------------------------------
    // Klikk utenfor
    // ----------------------------------------

    document
        .querySelectorAll(
            ".modal"
        )
        .forEach(modal => {

            modal.addEventListener(
                "click",
                event => {

                    if (
                        event.target === modal
                    ) {

                        modal
                            .classList
                            .remove("open");

                    }

                }
            );

        });


    // ----------------------------------------
    // Escape
    // ----------------------------------------

    document.addEventListener(
        "keydown",
        event => {

            if (
                event.key === "Escape"
            ) {

                document
                    .querySelectorAll(
                        ".modal.open"
                    )
                    .forEach(modal => {

                        modal
                            .classList
                            .remove("open");

                    });

            }

        }
    );


    initTimeSelectors();

}


// ============================================================
// MINUTT / TIME / DAG
// ============================================================


function initTimeSelectors() {

    document
        .querySelectorAll(
            ".time-selector button"
        )
        .forEach(button => {

            button.addEventListener(
                "click",
                event => {

                    event.stopPropagation();


                    const selector =
                        button.closest(
                            ".time-selector"
                        );


                    if (!selector) {
                        return;
                    }


                    selector
                        .querySelectorAll(
                            "button"
                        )
                        .forEach(
                            otherButton => {

                                otherButton
                                    .classList
                                    .remove(
                                        "active"
                                    );

                            }
                        );


                    button
                        .classList
                        .add("active");


                    const range =
                        button.dataset.range;


                    const target =
                        selector.dataset.target;


                    changeChartRange(
                        target,
                        range
                    );

                }
            );

        });

}


// ============================================================
// BYTT TIDSOMRÅDE
// ============================================================


function changeChartRange(
    target,
    range
) {

    selectedRanges[target] =
        range;


    if (target === "battery") {

        updateBatteryHistory(
            range
        );

    }


    if (target === "solar") {

        updateSolarHistory(
            range
        );

    }

}