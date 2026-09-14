export function initLights() {
    const power = document.getElementById("lightsPower");

    power.addEventListener("click", () => {
        const enabled = power.getAttribute("aria-pressed") !== "true";
        power.setAttribute("aria-pressed", String(enabled));
        power.classList.toggle("active", enabled);
        power.textContent = enabled ? "PÅ" : "AV";
    });

    const sliders = [
        ["brightnessSlider", "brightnessOutput"],
        ["whiteSlider", "whiteOutput"]
    ];

    sliders.forEach(([sliderId, outputId]) => {
        const slider = document.getElementById(sliderId);
        const output = document.getElementById(outputId);
        slider.addEventListener("input", () => { output.textContent = `${slider.value}%`; });
    });

    document.querySelectorAll("#sceneGrid .scene-button").forEach(button => {
        button.addEventListener("click", () => {
            document.querySelectorAll("#sceneGrid .scene-button").forEach(item => item.classList.remove("active"));
            button.classList.add("active");
        });
    });
}
