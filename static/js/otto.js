export function initOtto() {
    const byId = id => document.getElementById(id);
    const view = byId("hvac-view");
    const card = byId("ottoCard");
    if (!card) return;
    const note = byId("ottoStatus");
    let state = null, busy = false, refreshing = false, epoch = 0;

    function render(data) {
        state = data;
        const active = !busy && data.online;
        const target = data.target_humidity;
        for (const [id, field] of [["ottoPower", "power"], ["ottoSwing", "swing"], ["ottoLock", "child_lock"]]) {
            const button = byId(id);
            const value = data[field];
            button.textContent = typeof value !== "boolean" ? "–" : value ? "PÅ" : "AV";
            button.classList.toggle("active", value === true);
            button.setAttribute("aria-pressed", String(value === true));
            button.disabled = !active || typeof value !== "boolean" ||
                (field === "power" && value === false && Number.isInteger(data.fault) && data.fault !== 0);
        }
        byId("ottoTarget").textContent = Number.isInteger(target) ? target : "–";
        byId("ottoGaugeFill").setAttribute("stroke-dasharray",
            Number.isInteger(target) ? `${Math.max(0, Math.min(100, (target - 25) / 55 * 100))} 100` : "0 100");
        byId("ottoMinus").disabled = !active || !Number.isInteger(target) || target <= 25;
        byId("ottoPlus").disabled = !active || !Number.isInteger(target) || target >= 80;
        byId("ottoHumidity").textContent = Number.isInteger(data.humidity) ? data.humidity : "–";
        byId("ottoMode").textContent = data.mode === "Manual" ? "Manuell" : data.mode || "–";
        byId("ottoTimer").value = data.timer || "";
        byId("ottoTimer").disabled = !active || !data.timer;
        const fault = byId("ottoFault");
        fault.hidden = !Number.isInteger(data.fault) || data.fault === 0;
        fault.textContent = fault.hidden ? "" : `Otto melder feil (${data.fault}). Kontroller apparatet.`;
        note.textContent = data.error || (data.online ? "Tilkoblet lokalt" : "Otto utilgjengelig");
    }

    async function api(payload) {
        const options = {cache: "no-store"};
        if (payload) {
            options.method = "POST";
            options.headers = {"Content-Type": "application/json"};
            options.body = JSON.stringify(payload);
        }
        const response = await fetch("/api/otto", options);
        const data = await response.json();
        if (!response.ok && !data.error) throw new Error("Otto svarer ikke");
        return data;
    }

    async function refresh() {
        if (!view.classList.contains("active") || busy || refreshing) return;
        refreshing = true;
        const currentEpoch = epoch;
        try {
            const data = await api();
            if (currentEpoch === epoch && !busy) render(data);
        } catch {
            if (currentEpoch === epoch && !busy) render({online: false, error: "Kunne ikke hente Otto-status"});
        } finally {
            refreshing = false;
        }
    }

    async function set(field, value) {
        if (!state?.online || busy) return;
        busy = true;
        epoch++;
        render(state);
        note.textContent = "Venter på bekreftelse…";
        try {
            state = await api({[field]: value});
        } catch {
            state = {online: false, error: "Kommando ikke bekreftet"};
        } finally {
            busy = false;
            render(state);
        }
    }
    for (const [id, field] of [["ottoPower", "power"], ["ottoSwing", "swing"], ["ottoLock", "child_lock"]]) {
        byId(id).addEventListener("click", () => {
            if (typeof state?.[field] === "boolean") set(field, !state[field]);
        });
    }
    byId("ottoMinus").addEventListener("click", () => set("target_humidity", state.target_humidity - 5));
    byId("ottoPlus").addEventListener("click", () => set("target_humidity", state.target_humidity + 5));
    byId("ottoTimer").addEventListener("change", event => set("timer", event.target.value));
    new MutationObserver(refresh).observe(view, {attributes: true, attributeFilter: ["class"]});
    refresh();
    setInterval(refresh, 5000);
}
