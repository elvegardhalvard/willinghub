import { initConfig } from "./js/config.js";
import { initAis } from "./js/ais.js";
import { startVictronUpdates } from "./js/victron.js";
import { initModals } from "./js/modals.js";
import { initAutopilot } from "./js/autopilot.js";
import { initNavigation } from "./js/navigation.js";
import { initClimate } from "./js/climate.js";
import { initHvac } from "./js/hvac.js";
import { initLights } from "./js/lights.js";
import { initSailing } from "./js/sailing.js";

initNavigation();
startVictronUpdates();
initModals();
initAutopilot();
initHvac();
initClimate();
initLights();
initSailing();

const chargerPlugPower = document.getElementById("chargerPlugPower");
chargerPlugPower.addEventListener("click", () => {
    const enabled = chargerPlugPower.getAttribute("aria-pressed") !== "true";
    chargerPlugPower.setAttribute("aria-pressed", String(enabled));
    chargerPlugPower.classList.toggle("active", enabled);
    chargerPlugPower.textContent = enabled ? "PÅ" : "AV";
});

initAis();

initConfig();
