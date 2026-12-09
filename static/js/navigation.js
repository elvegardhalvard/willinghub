import { showAnchorAlarm } from "./anchor-alarm.js";

const HOME_VIEW = "home-view";

function showView(viewId, updateHash = true) {
    const resolvedView = viewId === "gps-view" ? "navigation-view" : viewId;
    const target = document.getElementById(resolvedView) || document.getElementById(HOME_VIEW);

    document.querySelectorAll(".app-view").forEach(view => {
        view.classList.toggle("active", view === target);
    });

    if (target.id === "navigation-view") {
        const map = document.getElementById("gpsMap");
        if (!map.hasAttribute("src")) map.src = map.dataset.src;
    }

    if (target.id === "anchor-view") showAnchorAlarm();

    const isHome = target.id === HOME_VIEW;
    const backButton = document.getElementById("backButton");

    backButton.hidden = isHome;
    document.title = isHome ? "Willing Hub" : `${target.dataset.title} · Willing Hub`;

    if (updateHash) {
        history.pushState({ view: target.id }, "", isHome ? location.pathname : `#${target.id}`);
    }

    window.scrollTo({ top: 0, behavior: "smooth" });
}

export function initNavigation() {
    initHomeMenu();

    document.getElementById("backButton").addEventListener("click", () => showView(HOME_VIEW));

    window.addEventListener("popstate", () => {
        showView(location.hash.slice(1) || HOME_VIEW, false);
    });

    showView(location.hash.slice(1) || HOME_VIEW, false);
}

const MENU_ORDER_KEY = "willinghub.menuOrder";

function initHomeMenu() {
    const menu = document.getElementById("homeMenu");
    const button = document.getElementById("menuOrderButton");
    const status = document.getElementById("menuOrderStatus");
    const tiles = () => Array.from(menu.children);
    const instructions = "Trykk på to kort for å bytte plass.";
    let editing = false;
    let selected = null;

    try {
        const saved = JSON.parse(localStorage.getItem(MENU_ORDER_KEY));
        if (Array.isArray(saved)) {
            const byView = new Map(tiles().map(tile => [tile.dataset.view, tile]));
            const ordered = saved.map(view => byView.get(view)).filter(Boolean);
            menu.append(...new Set([...ordered, ...tiles()]));
        }
    } catch {
        // The menu stays usable without local storage.
    }

    button.addEventListener("click", () => {
        editing = !editing;
        selected = null;
        menu.classList.toggle("is-editing", editing);
        button.setAttribute("aria-pressed", String(editing));
        button.textContent = editing ? "Ferdig" : "Endre rekkefølge";
        for (const tile of tiles()) {
            if (editing) tile.setAttribute("aria-pressed", "false");
            else tile.removeAttribute("aria-pressed");
        }

        status.textContent = editing ? instructions : "";
        if (editing) return;

        try {
            localStorage.setItem(MENU_ORDER_KEY, JSON.stringify(tiles().map(tile => tile.dataset.view)));
        } catch {
            status.textContent = "Den nye rekkefølgen gjelder til du laster inn siden på nytt.";
        }
    });

    menu.addEventListener("click", event => {
        const tile = event.target.closest(".menu-tile");
        if (!tile) return;
        if (!editing) {
            showView(tile.dataset.view);
            return;
        }

        if (selected === tile) {
            selected.setAttribute("aria-pressed", "false");
            selected = null;
            status.textContent = instructions;
            return;
        }

        if (!selected) {
            selected = tile;
            tile.setAttribute("aria-pressed", "true");
            status.textContent = "Trykk på kortet du vil bytte plass med.";
            return;
        }

        const order = tiles();
        const first = order.indexOf(selected);
        const second = order.indexOf(tile);
        [order[first], order[second]] = [order[second], order[first]];
        menu.append(...order);
        tile.focus({ preventScroll: true });
        selected.setAttribute("aria-pressed", "false");
        selected = null;
        status.textContent = "Kortene har byttet plass. Velg to til eller trykk Ferdig.";
    });
}
