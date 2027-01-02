// The ESP32 is the source of truth. No local simulated heading or mode.
const errors = {
    not_configured: "ESP32 er ikke konfigurert på Willing Hub.",
    bridge_unavailable: "Ingen kontakt med ESP32.",
    bridge_auth_failed: "ESP32 avviste API-nøkkelen.",
    incompatible_bridge: "Ukjent firmware eller benkmodus.",
    stale_status: "Ingen ferske SeaTalk-data.",
    movement_locked: "Motorstyring er sperret.",
    command_pending: "En kommando behandles allerede.",
    rate_limited: "Vent litt før neste kommando.",
    command_outcome_unknown: "Ukjent resultat. Ikke send på nytt uten å kontrollere autopiloten.",
    forbidden: "Betjening krever godkjent Tailscale-innlogging.",
    bridge_rejected: "ESP32 avviste forespørselen."
};
const modes = { standby: "STANDBY", auto: "AUTO", wind: "WIND", track: "TRACK", other: "ANNET" };
const outcomes = {
    queued: "I kø på ESP32", sending: "Sender på SeaTalk",
    echo_ok: "SeaTalk-ekko mottatt – ikke bekreftet av autopiloten",
    bus_busy: "SeaTalk-bussen var opptatt",
    signal_error: "Signalfeil ved sending",
    expired: "Kommando utløpt"
};
const names = { standby: "STANDBY", lamp0: "Lys av", lamp1: "Lys 1", lamp2: "Lys 2", lamp3: "Lys 3" };
const degree = value => Number.isFinite(value) ? `${value}°` : "—";

export function initAutopilot() {
    const view = document.getElementById("navigation-view");
    const card = view?.querySelector(".autopilot-card");
    if (!card) return;
    const el = id => card.querySelector("#" + id);
    const standby = el("standbyButton");
    const auto = el("autoButton");
    const lamps = [...card.querySelectorAll("[data-autopilot-command]")];
    const controls = [standby, ...lamps];
    let status = null, checkedAt = 0, busy = false, pending = null;
    let generation = 0, poll = null, timer = null;
    let visible = false;

    const isVisible = () => !document.hidden && view.classList.contains("active");
    function render() {
        const fresh = visible && status?.online === true && status.fresh === true
            && Math.max(status.heading_age_ms, status.mode_age_ms) + performance.now() - checkedAt <= 3500;
        const canControl = fresh && status.control_allowed === true
            && status.bench_mode === true && status.movement_enabled === false
            && !busy && !pending && status.last_command
            && !["queued", "sending"].includes(status.last_command.state);
        for (const control of controls) control.disabled = !canControl;
        el("heading").textContent = degree(fresh ? status.heading_deg : null);
        el("setCourse").textContent = degree(fresh ? status.target_heading_deg : null);
        el("autopilot-mode").textContent = fresh ? (modes[status.mode] || "UKJENT") : "UKJENT";
        standby.classList.toggle("active", fresh && status.mode === "standby");
        auto.classList.toggle("active", fresh && status.mode === "auto");
        let message = "Venter på ESP32.";
        if (status?.online) {
            message = fresh ? "SeaTalk tilkoblet · firmware " + status.firmware : "ESP32 tilkoblet · venter på ferske SeaTalk-data.";
            if (fresh && !status.control_allowed) message += " · Kun avlesning (Tailscale-tilgang kreves for betjening).";
            if (fresh && !status.last_command) message += " · Kommandostatus ukjent.";
        } else if (status) message = errors[status.error] || "Ingen kontakt med ESP32.";
        el("autopilot-status").textContent = message;
    }
    function message(text) { el("autopilot-command-status").textContent = text; }

    function observeCommand() {
        if (!pending) return;
        const last = status?.last_command;
        if (last?.id === pending.id && last.name === pending.name && outcomes[last.state]) {
            message(`${names[pending.name]}: ${outcomes[last.state]}.`);
            if (!["queued", "sending"].includes(last.state)) pending = null;
        }
        if (pending && performance.now() - pending.at > 8000) {
            message("Ukjent resultat. Kontroller autopiloten fysisk før eventuell ny kommando.");
            pending = null;
        }
    }
    async function refresh() {
        if (!visible || poll) return;
        const current = generation;
        const controller = new AbortController();
        poll = controller;
        const timeout = setTimeout(() => controller.abort(), 2600);
        try {
            const response = await fetch("/api/autopilot", {cache: "no-store", signal: controller.signal});
            if (!response.ok) throw new Error("status");
            const data = await response.json();
            if (current !== generation) return;
            status = data;
            checkedAt = performance.now();
            observeCommand();
        } catch {
            if (current !== generation) return;
            status = {online: false, error: "bridge_unavailable"};
            observeCommand();
        } finally {
            clearTimeout(timeout);
            if (poll === controller) poll = null;
            if (current === generation) {
                render();
                timer = setTimeout(refresh, 1500);
            }
        }
    }
    function visibilityChanged() {
        const next = isVisible();
        if (next === visible) return;
        visible = next;
        generation++;
        clearTimeout(timer);
        poll?.abort();
        poll = null;
        status = null;
        render();
        if (visible) refresh();
    }
    async function send(name) {
        render();
        if (busy || pending || !visible || !isVisible() || !status?.control_allowed
            || controls.every(control => control.disabled)) return;
        if (name === "standby" && !window.confirm("Send STANDBY? Autopiloten kan koble ut automatisk styring. Vær ved den fysiske autopiloten.")) return;
        if (!isVisible()) return;
        busy = true;
        render();
        message(`${names[name]}: sender forespørsel…`);
        const controller = new AbortController();
        const timeout = setTimeout(() => controller.abort(), 4500);
        try {
            const response = await fetch("/api/autopilot/command", {
                method: "POST", headers: {"Content-Type": "application/json"},
                body: JSON.stringify({command: name}), cache: "no-store", signal: controller.signal
            });
            const data = await response.json();
            if (response.status !== 202) {
                message(errors[data.error] || "Kommando ikke bekreftet. Kontroller autopiloten fysisk.");
            } else if (data.state === "queued" && Number.isInteger(data.id)) {
                pending = {id: data.id, name, at: performance.now()};
                message(`${names[name]}: i kø på ESP32 – ikke bekreftet av autopiloten.`);
            } else {
                throw new Error("unknown");
            }
        } catch {
            message("Ukjent resultat. Ikke send på nytt uten å kontrollere autopiloten.");
        } finally {
            clearTimeout(timeout);
            busy = false;
            status = null;
            render();
            if (visible && !poll) {
                clearTimeout(timer);
                refresh();
            }
        }
    }
    standby.addEventListener("click", () => send("standby"));
    for (const button of lamps) button.addEventListener("click", () => send(button.dataset.autopilotCommand));
    new MutationObserver(visibilityChanged).observe(view, {attributes: true, attributeFilter: ["class"]});
    document.addEventListener("visibilitychange", visibilityChanged);
    // Expire old values even while an HTTP request is outstanding.
    setInterval(() => { if (visible) render(); }, 500);
    visibilityChanged();
}
