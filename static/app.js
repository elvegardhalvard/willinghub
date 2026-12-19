import { initConfig } from "./js/config.js";
import { initAis } from "./js/ais.js";
import { startVictronUpdates } from "./js/victron.js";
import { initModals } from "./js/modals.js";
import { initAutopilot } from "./js/autopilot.js";
import { initNavigation } from "./js/navigation.js";
import { initShorePower } from "./js/shore-power.js";
import { initChargerPlug } from "./js/shelly-charger.js";
import { initClimate } from "./js/climate.js";
import { initMaritimeWeather } from "./js/maritime-weather.js";
import { initWeather } from "./js/weather.js";
import { initGPS } from "./js/gps.js";
import { initOtto } from "./js/otto.js";
import { initHvac } from "./js/hvac.js";
import { initLights } from "./js/lights.js";
import { initSailing } from "./js/sailing.js";

initNavigation();
initGPS();
initWeather();
initMaritimeWeather();
startVictronUpdates();
initModals();
initAutopilot();
initHvac();
initOtto();
initClimate();
initLights();
initSailing();

initChargerPlug();
initShorePower();

initAis();

initConfig();
