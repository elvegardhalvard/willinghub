export function initShorePower() {
    const view = document.getElementById("shore-power-view");
    if (!view) return;
    const number = new Intl.NumberFormat("nb-NO", {maximumFractionDigits: 3});
    const watts = new Intl.NumberFormat("nb-NO", {maximumFractionDigits: 1});
    const controllers = Array.from(view.querySelectorAll("[data-shore-slot]")).map(card => {
        const slot = card.dataset.shoreSlot;
        const get = key => card.querySelector(`[data-shore-${key}]`);
        const name = get("name"), note = get("status"), power = get("power"),
            reset = get("reset"), form = get("form"), edit = get("edit");
        const input = form.elements.name;
        let state = null, busy = false, refreshing = false, epoch = 0;

        function render(data) {
            state = data;
            if (typeof data.name === "string") name.textContent = data.name;
            power.textContent = data.online ? data.output ? "PÅ" : "AV" : "–";
            power.classList.toggle("active", data.online && data.output === true);
            power.setAttribute("aria-pressed", String(data.online && data.output === true));
            power.disabled = busy || !data.online || typeof data.output !== "boolean";
            reset.disabled = busy || !data.online || !Number.isFinite(data.energy_kwh);
            note.textContent = data.error || (data.online ? "Tilkoblet" : "Utilgjengelig");
            if (!data.configured) note.textContent = "Ikke konfigurert";
            get("energy").textContent = Number.isFinite(data.consumption_kwh) ? number.format(data.consumption_kwh) : "–";
            get("watts").textContent = data.online && Number.isFinite(data.power_w) ? watts.format(data.power_w) : "–";
            get("meter-note").textContent = !data.online && Number.isFinite(data.consumption_kwh)
                ? "Siste registrerte verdi" : data.reset_at ? "Siden nullstilling" : "";
        }
        async function api(action, payload) {
            const options = {cache: "no-store"};
            if (action) {
                options.method = "POST";
                options.headers = {"Content-Type": "application/json"};
                options.body = JSON.stringify(payload);
            }
            const reply = await fetch(`/api/shore-power/${slot}${action ? "/" + action : ""}`, options);
            const data = await reply.json();
            if (!reply.ok) throw new Error(data.error || "Kunne ikke utføre handlingen");
            return data;
        }
        async function refresh() {
            if (busy || refreshing) return;
            refreshing = true;
            const currentEpoch = epoch;
            try {
                const data = await api();
                if (currentEpoch === epoch && !busy) render(data);
            } catch {
                if (currentEpoch === epoch && !busy) {
                    render({...state, configured: state?.configured ?? true, online: false, output: null, error: "Kunne ikke hente status"});
                }
            } finally { refreshing = false; }
        }
        async function act(action, payload) {
            if (busy) return;
            busy = true;
            epoch++;
            power.disabled = reset.disabled = true;
            note.textContent = action === "name" ? "Lagrer…" : "Venter på bekreftelse…";
            try {
                const result = await api(action, payload);
                if (action === "name") {
                    name.textContent = result.name;
                    form.hidden = true;
                    edit.hidden = false;
                    if (state) state.name = result.name;
                } else render(result);
            } catch (error) {
                note.textContent = error.message;
                if (action !== "name" && state) {
                    state = {...state, online: false, output: null, error: error.message};
                    render(state);
                }
            } finally {
                busy = false;
                power.disabled = !state?.online || typeof state.output !== "boolean";
                reset.disabled = !state?.online || !Number.isFinite(state.energy_kwh);
            }
        }

        power.addEventListener("click", () => {
            if (state?.online && typeof state.output === "boolean") act("power", {on: !state.output});
        });
        reset.addEventListener("click", () => {
            if (state?.online && window.confirm(`Nullstille forbruket for ${name.textContent}?`)) act("reset", {});
        });
        edit.addEventListener("click", () => {
            input.value = name.textContent;
            form.hidden = false;
            edit.hidden = true;
            input.focus();
            input.select();
        });
        get("cancel").addEventListener("click", () => { form.hidden = true; edit.hidden = false; });
        form.addEventListener("submit", event => {
            event.preventDefault();
            const value = input.value.trim();
            if (value) act("name", {name: value});
        });
        return refresh;
    });
    const refreshVisible = () => {
        if (view.classList.contains("active")) controllers.forEach(refresh => refresh());
    };
    new MutationObserver(refreshVisible).observe(view, {attributes: true, attributeFilter: ["class"]});
    refreshVisible();
    setInterval(refreshVisible, 5000);
}
