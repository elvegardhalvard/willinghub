// static/app.js


import {
    startVictronUpdates
} from "./js/victron.js";


import {
    initModals
} from "./js/modals.js";


import {
    initAutopilot
} from "./js/autopilot.js";


// ============================================================
// START APPLIKASJON
// ============================================================


startVictronUpdates();

initModals();

initAutopilot();