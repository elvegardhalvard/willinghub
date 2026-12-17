export function initChargerPlug() {
    const button = document.getElementById("chargerPlugPower");
    const note = document.getElementById("chargerPlugStatus");
    let busy = false;
    let confirmed = null;
    const format = new Intl.NumberFormat("nb-NO", {maximumFractionDigits: 2});

    function render(data) {
        confirmed = data?.online && typeof data.output === "boolean" ? data.output : null;
        button.textContent = confirmed === null ? "–" : confirmed ? "PÅ" : "AV";
        button.setAttribute("aria-pressed", String(confirmed === true));
        button.classList.toggle("active", confirmed === true);
        button.disabled = busy || confirmed === null;
        note.textContent = data?.error || (confirmed === null ? "Smartplugg utilgjengelig" : "Online");
        for (const [id, key] of [["plugPower", "power_w"], ["plugVoltage", "voltage_v"],
            ["plugCurrent", "current_a"], ["plugEnergy", "energy_kwh"]]) {
            const value = data?.online ? data[key] : null;
            document.getElementById(id).textContent = Number.isFinite(value) ? format.format(value) : "–";
        }
    }

    async function call(on) {
        const options = {cache: "no-store"};
        if (typeof on === "boolean") {
            options.method = "POST";
            options.headers = {"Content-Type": "application/json"};
            options.body = JSON.stringify({on});
        }
        const response = await fetch("/api/charger-plug", options);
        const data = await response.json();
        if (!response.ok && !data.error) throw new Error("Smartpluggen svarer ikke");
        return data;
    }

    async function refresh() {
        if (busy) return;
        busy = true;
        try {
            render(await call());
        } catch {
            render({error: "Smartpluggen svarer ikke"});
        } finally {
            busy = false;
            button.disabled = confirmed === null;
        }
    }

    button.addEventListener("click", async () => {
        if (busy || confirmed === null) return;
        const desired = !confirmed;
        busy = true;
        button.disabled = true;
        note.textContent = "Sender kommando…";
        try {
            render(await call(desired));
        } catch {
            render({error: "Kommando ikke bekreftet. Venter på ny status."});
        } finally {
            busy = false;
            button.disabled = confirmed === null;
        }
    });

    refresh();
    setInterval(refresh, 5000);
}
