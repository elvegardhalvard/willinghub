export function initConfig() {
    const auth = document.getElementById("configAuth");
    const input = document.getElementById("configSecret");
    const actions = document.getElementById("configActions");
    const message = document.getElementById("configMessage");
    let password;

    document.getElementById("configReload").addEventListener("click", () => location.reload());

    async function request(path, body) {
        const response = await fetch("/admin/" + path, {
            method: "POST",
            headers: { "Content-Type": "application/json", "X-Willing-Admin": password },
            body: JSON.stringify(body),
            cache: "no-store",
            redirect: "error"
        });
        if (!response.ok || !response.headers.get("Content-Type")?.includes("application/json")) {
            throw new Error("Admin-tilgang eller tjeneste utilgjengelig.");
        }
        return response.json();
    }

    const backupCard = document.getElementById("backupCard");
    const el = id => document.getElementById(id);
    let paused = false;
    async function refreshBackup() {
        try {
            const response = await fetch("/api/backup-status", {cache: "no-store"});
            if (!response.ok) throw new Error("Status unavailable");
            const data = await response.json();
            paused = data.timer !== "enabled";
            el("backupStatus").textContent = data.running ? "Kjører" : paused ? "Pauset / ikke aktivert" : "Aktiv";
            el("backupPause").textContent = paused ? "Gjenoppta automatikk" : "Pause automatikk";
            el("backupNow").disabled = !!data.running;
            el("backupLock").hidden = !!password;
            el("backupMessage").textContent = ({failed: "Siste forsøk mislyktes.", offline: "Siste forsøk hoppet over: nett utilgjengelig.", success: "Siste backup verifisert."})[data.outcome] || "";
            el("backupLast").textContent = data.timestamp ? new Date(data.timestamp).toLocaleString("nb-NO") : "–";
            el("backupNext").textContent = paused ? "–" : data.next || "–";
            el("backupSize").textContent = data.bytes == null ? "–" : (data.bytes / 1e6).toFixed(2) + " MB";
            const usage = data.usage_month === new Date().toISOString().slice(0,7) ? (data.usage || 0) / 1e6 : 0;
            el("backupUsage").textContent = usage.toFixed(2) + " / " + (data.monthly_mb || 500) + " MB";
            el("backupCounts").textContent = "Ukentlige: " + (data.weekly_count || 0) + "/4 · Månedlige: " + (data.monthly_count || 0) + "/6";
            el("backupBandwidth").value = data.bandwidth_kbs || 256;
            el("backupLimit").value = data.upload_mb || 100;
            el("backupMonthly").value = data.monthly_mb || 500;
            el("backupProgress").max = data.monthly_mb || 500;
            el("backupProgress").value = usage;
            el("backupList").replaceChildren(...(data.names || []).map(name => {
                const li = document.createElement("li"); li.textContent = name; return li;
            }));
        } catch { el("backupMessage").textContent = "Kunne ikke hente backupstatus."; }
    }
    async function backupAction(action) {
        if (!password) { el("backupMessage").textContent = "Lås opp administrasjon først."; input.focus(); return; }
        try {
            await request("action", {action});
            el("backupMessage").textContent = "Kommando mottatt.";
            await refreshBackup();
        } catch { el("backupMessage").textContent = "Kommando ikke bekreftet."; }
    }
    el("backupSettings").addEventListener("submit", async event => {
        event.preventDefault();
        const feedback = el("backupSettingsMessage");
        if (!password) { feedback.textContent = "Lås opp administrasjon først."; input.focus(); return; }
        if (!el("backupSettings").checkValidity()) { feedback.textContent = "Alle verdier må være hele tall mellom 1 og 10000."; return; }
        feedback.textContent = "Lagrer …";
        try {
            await request("backup-settings", {bandwidth_kbs: Number(el("backupBandwidth").value),
                upload_mb: Number(el("backupLimit").value), monthly_mb: Number(el("backupMonthly").value)});
            await refreshBackup();
            feedback.textContent = "Innstillinger lagret for neste backup.";
        } catch { feedback.textContent = "Kunne ikke lagre innstillinger. Kontroller admin-tjenesten og sudo-rettighetene."; }
    });
    el("backupPause").addEventListener("click", () => backupAction(paused ? "backup-resume" : "backup-pause"));
    el("backupNow").addEventListener("click", () => backupAction("backup-now"));
    el("backupRefresh").addEventListener("click", refreshBackup);

    refreshBackup();
    auth.addEventListener("submit", async event => {
        event.preventDefault();
        password = input.value;
        input.value = "";
        try {
            const status = await request("status", {});
            if (!status.service || !status.version) throw new Error("Admin-tjeneste utilgjengelig.");
            document.getElementById("configService").textContent = status.service;
            document.getElementById("configVersion").textContent = status.version;
            actions.hidden = false;

            await refreshBackup();
            message.textContent = "Administrasjon er låst opp for denne siden.";
        } catch {
            actions.hidden = true;
            el("backupLock").hidden = false;
            password = undefined;
            message.textContent = "Kunne ikke låse opp. Sjekk passordet og privat Tailscale Serve-tilgang.";
        }
    });

    actions.addEventListener("click", async event => {
        const button = event.target.closest("[data-admin-action]");
        if (!button || !password || button.disabled) return;
        const action = button.dataset.adminAction;
        if (action !== "restart-hub" && !window.confirm(button.textContent + "? Tilkoblingen brytes.")) return;
        const buttons = actions.querySelectorAll("button");
        buttons.forEach(item => { item.disabled = true; });
        try {
            await request("action", { action });
            message.textContent = "Kommando mottatt. Tilkoblingen kan bli brutt.";
        } catch {
            message.textContent = "Ingen bekreftelse mottatt. Sjekk Pi-en før du prøver igjen.";
        } finally {
            buttons.forEach(item => { item.disabled = false; });
        }
    });
}
