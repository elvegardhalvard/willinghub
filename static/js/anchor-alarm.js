const LEAFLET_URL = "https://unpkg.com/leaflet@1.9.4/dist/";
const DEMO_POSITION = [59.9003, 10.6809];
let map;
let loading;

function loadLeaflet() {
    const stylesheet = document.createElement("link");
    stylesheet.rel = "stylesheet";
    stylesheet.href = LEAFLET_URL + "leaflet.css";
    document.head.append(stylesheet);

    return new Promise((resolve, reject) => {
        const script = document.createElement("script");
        script.src = LEAFLET_URL + "leaflet.js";
        script.onload = () => resolve(window.L);
        script.onerror = () => {
            script.remove();
            stylesheet.remove();
            reject(new Error("Kartbiblioteket kunne ikke lastes"));
        };
        document.head.append(script);
    });
}

export function showAnchorAlarm() {
    if (map) {
        map.invalidateSize();
        return;
    }
    if (loading) return;
    const status = document.getElementById("anchorStatus");
    status.textContent = "Laster kart …";
    loading = loadLeaflet()
        .then(initAnchorMap)
        .catch(() => {
            status.textContent = "Kunne ikke laste kartet. Sjekk internett og åpne siden på nytt.";
        })
        .finally(() => { loading = null; });
}

function initAnchorMap(L) {
    const setButton = document.getElementById("anchorSet");
    const options = document.getElementById("anchorOptions");
    const dialog = document.getElementById("anchorOptionsDialog");
    const radiusRow = document.getElementById("anchorRadiusRow");
    const homeCard = document.getElementById("anchorHomeCard");
    const homeStatus = document.getElementById("anchorHomeStatus");
    const clear = document.getElementById("anchorClear");
    const pin = document.getElementById("anchorPin");
    const radius = document.getElementById("anchorRadius");
    const radiusValue = document.getElementById("anchorRadiusValue");
    const status = document.getElementById("anchorStatus");
    const sound = document.getElementById("anchorAudio");

    map = L.map("anchorMap").setView(DEMO_POSITION, 17);
    L.tileLayer("https://tile.openstreetmap.org/{z}/{x}/{y}.png", {
        maxZoom: 19,
        attribution: '&copy; <a href="https://www.openstreetmap.org/copyright">OpenStreetMap</a>'
    }).addTo(map);
    const boat = L.circleMarker(DEMO_POSITION, { radius: 7, color: "#fff", fillColor: "#168be5", fillOpacity: 1 })
        .addTo(map).bindTooltip("Simulert båtposisjon");
    let circle;
    let choosing = false;
    let outside = false;
    let preview;
    let confirmedRadius = Number(radius.value);
    let audio;

    function unlockAudio() {
        if (!sound.checked || !window.AudioContext) return;
        audio ??= new AudioContext();
        return audio.resume().catch(() => {});
    }

    function playAlarm() {
        if (!sound.checked || audio?.state !== "running") return;
        const start = audio.currentTime;
        for (const offset of [0, 0.35, 0.70]) {
            const tone = audio.createOscillator();
            const gain = audio.createGain();
            tone.frequency.value = 880;
            gain.gain.setValueAtTime(0.10, start + offset);
            gain.gain.exponentialRampToValueAtTime(0.001, start + offset + 0.22);
            tone.connect(gain).connect(audio.destination);
            tone.start(start + offset);
            tone.stop(start + offset + 0.23);
        }
    }

    function updateAlarm() {
        const distance = circle ? map.distance(circle.getLatLng(), boat.getLatLng()) : 0;
        const alarm = Boolean(circle && distance > Number(radius.value));
        if (alarm && !outside) playAlarm();
        outside = alarm;
        status.classList.toggle("is-outside", alarm);
        circle?.setStyle({ color: alarm ? "#e65b45" : "#1a9cd9" });
        homeCard.classList.toggle("is-monitoring", Boolean(circle));
        homeStatus.hidden = !circle;
        status.textContent = choosing ? "Dra kartet til pekeren ligger over ankeret, og trykk Sett."
            : alarm ? `Utenfor radius · ${Math.round(distance)} m fra ankeret (simulert posisjon)`
            : circle ? `Innenfor radius · ${Math.round(distance)} m fra ankeret (simulert posisjon)`
            : "Sett ankerposisjonen for å prøve alarmen.";
    }

    function setChoosing(active) {
        choosing = active;
        pin.hidden = !active;
        radiusRow.hidden = !active;
        options.textContent = active ? "Avbryt" : "Velg varsling";
        if (active) options.removeAttribute("aria-haspopup");
        else options.setAttribute("aria-haspopup", "dialog");
        clear.hidden = active || !circle;
        if (active) {
            preview = L.circle(map.getCenter(), {
                radius: Number(radius.value), color: "#72d2ad", dashArray: "6 6",
                fillOpacity: 0.1, interactive: false
            }).addTo(map);
        } else if (preview) {
            preview.remove();
            preview = null;
        }
        setButton.textContent = active ? "Sett" : "Sett posisjon";
        setButton.classList.toggle("is-setting", active);
    }

    map.on("move", () => preview?.setLatLng(map.getCenter()));

    setButton.addEventListener("click", async () => {
        if (!choosing) {
            map.setView(boat.getLatLng(), Math.max(map.getZoom(), 17), { animate: false });
            setChoosing(true);
        } else {
            const center = map.getCenter();
            confirmedRadius = Number(radius.value);
            if (circle) circle.setLatLng(center).setRadius(confirmedRadius);
            else circle = L.circle(center, { radius: confirmedRadius, fillOpacity: 0.15 }).addTo(map);
            outside = false;
            setChoosing(false);
            await unlockAudio();
        }
        updateAlarm();
    });
    options.addEventListener("click", () => {
        if (!choosing) {
            dialog.showModal();
            return;
        }
        radius.value = circle?.getRadius() ?? confirmedRadius;
        radiusValue.value = `${radius.value} m`;
        setChoosing(false);
        updateAlarm();
    });
    clear.addEventListener("click", () => {
        circle.remove();
        circle = null;
        setChoosing(false);
        updateAlarm();
        setButton.focus();
    });
    radius.addEventListener("input", () => {
        radiusValue.value = `${radius.value} m`;
        preview?.setRadius(Number(radius.value));
    });
    sound.addEventListener("change", async () => {
        await unlockAudio();
        if (outside) playAlarm();
    });
    setButton.disabled = false;
    updateAlarm();
}
