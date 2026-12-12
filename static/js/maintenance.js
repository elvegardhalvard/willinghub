const content = document.getElementById("maintenanceContent");
const status = document.getElementById("maintenanceStatus");
let busy = false;

function updateCategory(form) {
    const periodic = form.elements.category.value === "periodic";
    form.querySelector("[data-periodic]").hidden = !periodic;
    form.elements.interval_months.disabled = !periodic;
    form.querySelector("[data-next-date]").firstChild.textContent =
        periodic ? "Neste gang " : "Vurderes byttet ";
}

async function refresh(form) {
    if (busy) return;
    busy = true;
    const button = form?.querySelector('button[type="submit"]');
    if (button) button.disabled = true;
    status.textContent = form ? "Lagrer…" : "Henter vedlikeholdsloggen…";

    try {
        const response = await fetch("/maintenance", form ? {
            method: "POST",
            headers: { "X-Willing-Hub": "maintenance" },
            body: new FormData(form),
        } : undefined);
        if (response.status === 400) throw new Error(await response.text());
        if (!response.ok) throw new Error("Kunne ikke åpne vedlikeholdsloggen.");
        content.innerHTML = await response.text();
        content.querySelectorAll('form:has([name="category"])').forEach(updateCategory);
        status.textContent = form ? "Lagret." : "";
        if (form) status.focus();
    } catch (error) {
        status.textContent = form ? `Kunne ikke lagre. ${error.message}` : "Kunne ikke hente loggen.";
        if (!form) {
            const retry = document.createElement("button");
            retry.type = "button";
            retry.className = "mode-button";
            retry.textContent = "Prøv igjen";
            retry.addEventListener("click", () => showMaintenance());
            content.replaceChildren(retry);
        }
    } finally {
        if (button) button.disabled = false;
        busy = false;
    }
}

content.addEventListener("change", event => {
    if (event.target.name === "category") updateCategory(event.target.form);
});

content.addEventListener("submit", event => {
    event.preventDefault();
    refresh(event.target);
});

export function showMaintenance() {
    refresh();
}
