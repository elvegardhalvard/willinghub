import { startVictronUpdates } from "./js/victron.js";
import { initModals } from "./js/modals.js";
import { initAutopilot } from "./js/autopilot.js";
import { initNavigation } from "./js/navigation.js";
import { initHvac } from "./js/hvac.js";
import { initLights } from "./js/lights.js";
import { initSailing } from "./js/sailing.js";

initNavigation();
startVictronUpdates();
initModals();
initAutopilot();
initHvac();
initLights();
initSailing();
