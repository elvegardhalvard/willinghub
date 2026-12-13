const LEAFLET_URL = "https://unpkg.com/leaflet@1.9.4/dist/";
let initialized = false;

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
    if (initialized) return;
    initialized = true;
    const set = document.getElementById("anchorSet");
    const test = document.getElementById("anchorTest");
    const radius = document.getElementById("anchorRadius");
    const radiusValue = document.getElementById("anchorRadiusValue");
    const status = document.getElementById("anchorStatus");
    const feedback = document.getElementById("anchorFeedback");
    const home = document.getElementById("anchorHomeCard");
    const homeStatus = document.getElementById("anchorHomeStatus");
    const frame = document.getElementById("anchorMap").parentElement;
    const pin = document.getElementById("anchorPin");
    let state;
    let busy = false;
    let revision = 0;
    let choosing = false;
    let map, L, boat, circle, preview, cancel;

    function render() {
        const anchor = state?.anchor;
        const position = state?.position;
        set.disabled = busy || !(anchor || position);
        set.textContent = anchor ? "Stans overvåking" : choosing ? "Sett" : "Sett posisjon";
        test.disabled = busy;
        radius.disabled = Boolean(anchor) || busy;
        if (anchor) radius.value = anchor[2];
        radiusValue.value = radius.value + " m";
        home.classList.toggle("is-monitoring", Boolean(anchor));
        homeStatus.hidden = !anchor;
        homeStatus.textContent = state?.alarm ? "Alarm" : "Aktiv";
        status.classList.toggle("is-outside", Boolean(state?.alarm));
        status.textContent = state?.alarm === "outside" ? "Alarm: Båten har vært utenfor radiusen."
            : state?.alarm === "gps_lost" ? "Alarm: GPS-posisjonen er tapt."
            : anchor ? (state.distance == null ? "Venter på GPS-posisjon." : Math.round(state.distance) + " m fra ankeret")
            : choosing ? "Flytt kartet til ankerposisjonen og trykk Sett."
            : position ? "GPS-posisjon mottatt." : "Venter på GPS fra Pi-en.";
        if (state?.audio_error) status.textContent += " Pi-en kunne ikke spille av lyd.";
        if (!map) return;
        frame.hidden = !(position || anchor);
        if (!frame.hidden) map.invalidateSize();
        if (position && !boat) {
            map.setView(anchor || position, 17);
            boat = L.circleMarker(position, { radius: 7 }).bindTooltip("Båtposisjon");
        }
        if (position) boat.setLatLng(position).addTo(map);
        else boat?.remove();
        if (anchor) {
            circle ??= L.circle(anchor, { fillOpacity: 0.15 }).addTo(map);
            circle.setLatLng(anchor).setRadius(anchor[2])
                .setStyle({ color: state.alarm ? "#e65b45" : "#1a9cd9" });
        } else {
            circle?.remove();
            circle = null;
        }
    }

    async function refresh() {
        const current = revision;
        try {
            const response = await fetch("/api/anchor-alarm", { cache: "no-store" });
            if (!response.ok) throw new Error();
            const next = await response.json();
            if (current === revision && !busy) {
                state = next;
                render();
            }
        } catch {
            if (current === revision && !busy) {
                set.disabled = test.disabled = true;
                status.textContent = "Mistet kontakten med Pi-en.";
            }
        }
    }

    async function action(payload) {
        busy = true;
        revision++;
        feedback.textContent = "";
        render();
        try {
            const response = await fetch("/api/anchor-alarm", {
                method: "POST",
                headers: { "Content-Type": "application/json" },
                body: JSON.stringify(payload)
            });
            const result = await response.json();
            if (!response.ok) throw new Error(result.error || "Kunne ikke oppdatere ankeralarmen.");
            state = result;
            if (payload.action === "test") feedback.textContent = "Lydtest startet på Pi-en.";
            return true;
        } catch (error) {
            feedback.textContent = error.message;
            return false;
        } finally {
            busy = false;
            render();
        }
    }

    function stopChoosing() {
        choosing = false;
        pin.hidden = true;
        cancel.hidden = true;
        preview?.remove();
        preview = null;
        render();
    }

    set.addEventListener("click", async () => {
        if (state?.anchor) {
            await action({ action: "stop" });
            return;
        }
        if (!state?.position) return;
        if (map && !choosing) {
            choosing = true;
            pin.hidden = false;
            cancel.hidden = false;
            map.setView(state.position, 17);
            preview = L.circle(map.getCenter(), {
                radius: Number(radius.value), dashArray: "6 6", interactive: false
            }).addTo(map);
            render();
            return;
        }
        const point = choosing ? map.getCenter() : { lat: state.position[0], lng: state.position[1] };
        if (await action({ action: "arm", lat: point.lat, lon: point.lng, radius: Number(radius.value) })) {
            stopChoosing();
        }
    });
    test.addEventListener("click", () => action({ action: "test" }));
    radius.addEventListener("input", () => {
        radiusValue.value = radius.value + " m";
        preview?.setRadius(Number(radius.value));
    });
    cancel = document.getElementById("anchorCancel");
    cancel.addEventListener("click", stopChoosing);
    document.getElementById("anchor-view").addEventListener("transitionend", () => map?.invalidateSize());
    setInterval(refresh, 2000);
    refresh();

    loadLeaflet().then(leaflet => {
        L = leaflet;
        map = L.map("anchorMap").setView(state?.anchor || state?.position || [0, 0], 17);
        L.tileLayer("https://tile.openstreetmap.org/{z}/{x}/{y}.png", {
            maxZoom: 19,
            attribution: '&copy; <a href="https://www.openstreetmap.org/copyright">OpenStreetMap</a>'
        }).addTo(map);
        map.on("move", () => preview?.setLatLng(map.getCenter()));
        render();
    }).catch(() => {});
}
