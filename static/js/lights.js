export function initLights() {
    const color = document.getElementById("saloon-color");
    const white = document.getElementById("saloon-white");
    const whiteValue = document.getElementById("saloon-white-value");

    document.querySelectorAll("[data-light-zone]").forEach(zone => {
        const tile = zone.querySelector(".light-tile");
        const slider = zone.querySelector(".light-slider");
        const status = zone.querySelector(".light-tile-status");
        const glow = document.getElementById(zone.dataset.lightZone + "-glow");
        const isSaloon = zone.dataset.lightZone === "saloon";
        let lastLevel = 70;
        let gesture;
        let dragged = false;

        function render() {
            const level = Number(slider.value);
            const tone = isSaloon
                ? `color-mix(in srgb, #ffd28e ${white.value}%, ${color.value})`
                : "#ffd28e";
            tile.setAttribute("aria-pressed", String(level > 0));
            tile.style.setProperty("--level", `${level}%`);
            tile.style.setProperty("--light-fill", `color-mix(in srgb, ${tone} 46%, #142f40)`);
            glow.style.setProperty("--light-color", tone);
            glow.style.setProperty("--glow", level / 100);
            status.textContent = level ? `${level}%` : "Av";
        }

        function setLevel(level) {
            slider.value = level;
            if (Number(slider.value) > 0) lastLevel = Number(slider.value);
            render();
        }

        tile.addEventListener("pointerdown", event => {
            if (event.button !== 0 || !event.isPrimary) return;
            gesture = { id: event.pointerId, x: event.clientX };
            dragged = false;
            tile.setPointerCapture(event.pointerId);
        });

        tile.addEventListener("pointermove", event => {
            if (gesture?.id !== event.pointerId) return;
            if (!dragged && Math.abs(event.clientX - gesture.x) < 7) return;
            dragged = true;
            const bounds = tile.getBoundingClientRect();
            const level = Math.round(100 * (event.clientX - bounds.left) / bounds.width);
            setLevel(Math.max(0, Math.min(100, level)));
        });

        tile.addEventListener("lostpointercapture", () => { gesture = null; });

        tile.addEventListener("click", event => {
            if (dragged && event.detail !== 0) return;
            setLevel(Number(slider.value) ? 0 : lastLevel);
        });

        slider.addEventListener("input", () => setLevel(Number(slider.value)));
        if (isSaloon) {
            color.addEventListener("input", render);
            white.addEventListener("input", () => {
                whiteValue.value = `${white.value}%`;
                render();
            });
        }
        render();
    });
}
