// static/js/autopilot.js


import {
    getElement,
    setText
} from "./utils.js";


// ============================================================
// AUTOPILOT STATE
// ============================================================


const autopilot = {

    mode: "STANDBY",

    heading: 184,

    course: 184

};


// ============================================================
// HJELPEFUNKSJONER
// ============================================================


function normalizeHeading(value) {

    value =
        value % 360;


    if (value < 0) {

        value += 360;

    }


    return value;

}


// ============================================================
// DISPLAY
// ============================================================


function updateAutopilotDisplay() {

    setText(
        [
            "autopilot-mode"
        ],
        autopilot.mode
    );


    setText(
        [
            "autopilot-heading",
            "heading"
        ],
        autopilot.heading
    );


    setText(
        [
            "autopilot-course",
            "setCourse"
        ],
        autopilot.course
    );


    setText(
        [
            "course-display"
        ],
        `${autopilot.course}°`
    );


    document
        .querySelectorAll(
            ".mode-button"
        )
        .forEach(button => {

            button
                .classList
                .remove("active");

        });


    if (
        autopilot.mode === "STANDBY"
    ) {

        const button =
            getElement(
                "standby-button",
                "standbyButton"
            );


        if (button) {

            button
                .classList
                .add("active");

        }

    }


    if (
        autopilot.mode === "AUTO"
    ) {

        const button =
            getElement(
                "auto-button",
                "autoButton"
            );


        if (button) {

            button
                .classList
                .add("active");

        }

    }


    if (
        autopilot.mode === "TRACK"
    ) {

        const button =
            getElement(
                "track-button",
                "trackButton"
            );


        if (button) {

            button
                .classList
                .add("active");

        }

    }

}


// ============================================================
// KURSENDRING
// ============================================================


function changeCourse(amount) {

    if (
        autopilot.mode === "STANDBY"
    ) {

        console.log(
            "Kan ikke endre kurs i STANDBY"
        );


        return;

    }


    autopilot.course =
        normalizeHeading(
            autopilot.course +
            amount
        );


    updateAutopilotDisplay();


    console.log(
        `Ny kurs: ${autopilot.course}°`
    );

}


// ============================================================
// INITIALISERING
// ============================================================


export function initAutopilot() {

    // ----------------------------------------
    // Kursknapper med data-change
    // ----------------------------------------

    document
        .querySelectorAll(
            ".course-button"
        )
        .forEach(button => {

            button.addEventListener(
                "click",
                () => {

                    const change =
                        Number(
                            button.dataset.change
                        );


                    changeCourse(
                        change
                    );

                }
            );

        });


    // ----------------------------------------
    // Nye kursknapper
    // ----------------------------------------

    const directCourseButtons = [

        ["minus1", -1],

        ["minus10", -10],

        ["plus1", 1],

        ["plus10", 10]

    ];


    for (
        const [
            id,
            amount
        ]
        of directCourseButtons
    ) {

        const button =
            document.getElementById(
                id
            );


        if (
            button &&
            !button.classList.contains(
                "course-button"
            )
        ) {

            button.addEventListener(
                "click",
                () => {

                    changeCourse(
                        amount
                    );

                }
            );

        }

    }


    // ----------------------------------------
    // STANDBY
    // ----------------------------------------

    const standbyButton =
        getElement(
            "standby-button",
            "standbyButton"
        );


    if (standbyButton) {

        standbyButton.addEventListener(
            "click",
            () => {

                autopilot.mode =
                    "STANDBY";


                updateAutopilotDisplay();

            }
        );

    }


    // ----------------------------------------
    // AUTO
    // ----------------------------------------

    const autoButton =
        getElement(
            "auto-button",
            "autoButton"
        );


    if (autoButton) {

        autoButton.addEventListener(
            "click",
            () => {

                autopilot.mode =
                    "AUTO";


                autopilot.course =
                    autopilot.heading;


                updateAutopilotDisplay();

            }
        );

    }


    // ----------------------------------------
    // TRACK
    // ----------------------------------------

    const trackButton =
        getElement(
            "track-button",
            "trackButton"
        );


    if (trackButton) {

        trackButton.addEventListener(
            "click",
            () => {

                autopilot.mode =
                    "TRACK";


                updateAutopilotDisplay();

            }
        );

    }


    // Første visning
    updateAutopilotDisplay();

}