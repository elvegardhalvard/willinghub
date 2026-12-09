export function initLights() {
    const zones = document.querySelectorAll("[data-light-zone]");
    const totalPower = document.getElementById("lightPowerTotal");
    zones.forEach(zone => {
        const tile = zone.querySelector(".light-tile");
        const slider = zone.querySelector(".light-slider");
        const status = zone.querySelector(".light-tile-status");
        const power = zone.querySelector(".light-power");
        const glow = document.getElementById(zone.dataset.lightZone + "-glow");
        const modelButton = document.querySelector(`[data-boat-light="${zone.dataset.lightZone}"]`);
        const paletteButton = zone.querySelector(".light-palette-button");
        const palette = zone.querySelector(".light-palette");
        const color = zone.querySelector(".light-color");
        const white = zone.querySelector(".light-white");
        const whiteValue = zone.querySelector(".light-white-value");
        let lastLevel = 70;
        let gesture;
        let dragged = false;

        function render() {
            const level = Number(slider.value);
            const tone = color
                ? `color-mix(in srgb, #ffd28e ${white.value}%, ${color.value})`
                : "#ffd28e";
            tile.setAttribute("aria-pressed", String(level > 0));
            modelButton.setAttribute("aria-pressed", String(level > 0));
            tile.style.setProperty("--level", `${level}%`);
            tile.style.setProperty("--light-fill", `color-mix(in srgb, ${tone} 46%, #142f40)`);
            glow.style.setProperty("--light-color", tone);
            glow.style.setProperty("--glow", level / 100);
            status.textContent = level ? `${level}%` : "Av";
            power.textContent = level ? "– W" : "0 W";
            const anyLightOn = Array.from(zones).some(item => Number(item.querySelector(".light-slider").value) > 0);
            totalPower.textContent = anyLightOn ? "– W" : "0 W";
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

        function toggleLight() {
            setLevel(Number(slider.value) ? 0 : lastLevel);
        }

        modelButton.addEventListener("click", toggleLight);
        tile.addEventListener("click", event => {
            if (dragged && event.detail !== 0) return;
            toggleLight();
        });

        slider.addEventListener("input", () => setLevel(Number(slider.value)));
        if (palette) {
            function updateColor() {
                whiteValue.value = `${white.value}%`;
                render();
            }

            paletteButton.addEventListener("click", () => {
                palette.hidden = !palette.hidden;
                paletteButton.setAttribute("aria-expanded", String(!palette.hidden));
            });
            zone.addEventListener("keydown", event => {
                if (event.key !== "Escape" || palette.hidden) return;
                palette.hidden = true;
                paletteButton.setAttribute("aria-expanded", "false");
                paletteButton.focus();
            });
            color.addEventListener("input", () => {
                white.value = 0;
                updateColor();
            });
            white.addEventListener("input", updateColor);
            palette.querySelectorAll(".light-preset").forEach(preset => {
                preset.addEventListener("click", () => {
                    color.value = preset.dataset.color;
                    white.value = preset.dataset.white;
                    updateColor();
                });
            });
        }
        render();
    });
}
