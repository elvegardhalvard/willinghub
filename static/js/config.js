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
            message.textContent = "Administrasjon er låst opp for denne siden.";
        } catch {
            actions.hidden = true;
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
