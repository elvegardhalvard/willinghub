export function initLights() {
    document.querySelectorAll("[data-light-zone]").forEach(zone => {
        const power = zone.querySelector(".power-button");

        power.addEventListener("click", () => {
            const enabled = power.getAttribute("aria-pressed") !== "true";
            power.setAttribute("aria-pressed", String(enabled));
            power.classList.toggle("active", enabled);
            power.textContent = enabled ? "PÅ" : "AV";
        });

        zone.querySelectorAll(".slider-row").forEach(row => {
            const slider = row.querySelector("input");
            const output = row.querySelector("output");
            slider.addEventListener("input", () => {
                output.value = `${slider.value}%`;
            });
        });
    });
}
