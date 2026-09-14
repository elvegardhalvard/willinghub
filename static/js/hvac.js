export function initHvac() {
    const power = document.getElementById("heaterPower");
    const temperature = document.getElementById("heaterTemperature");
    const status = document.getElementById("heaterStatus");
    let targetTemperature = Number(temperature.textContent);

    power.addEventListener("click", () => {
        const enabled = power.getAttribute("aria-pressed") !== "true";
        power.setAttribute("aria-pressed", String(enabled));
        power.classList.toggle("active", enabled);
        power.textContent = enabled ? "PÅ" : "AV";
        status.textContent = enabled ? "Forhåndsvisning: varmeren er slått på" : "Varmeren er ikke koblet til ennå";
    });

    function changeTemperature(amount) {
        targetTemperature = Math.min(30, Math.max(5, targetTemperature + amount));
        temperature.textContent = targetTemperature;
    }

    document.getElementById("temperatureDown").addEventListener("click", () => changeTemperature(-1));
    document.getElementById("temperatureUp").addEventListener("click", () => changeTemperature(1));

    document.querySelectorAll("#fanControl button").forEach(button => {
        button.addEventListener("click", () => {
            document.querySelectorAll("#fanControl button").forEach(item => item.classList.remove("active"));
            button.classList.add("active");
        });
    });
}
