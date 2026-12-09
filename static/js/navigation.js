import { showAnchorAlarm } from "./anchor-alarm.js";

const HOME_VIEW = "home-view";
const STATUS_VIEW = "status-view";
const MAIN_VIEWS = [STATUS_VIEW, HOME_VIEW];

function showView(viewId, updateHash = true) {
    const resolvedView = viewId === "gps-view" ? "navigation-view" : viewId;
    const target = document.getElementById(resolvedView) || document.getElementById(STATUS_VIEW);

    const previous = document.querySelector(".app-view.active");
    const from = MAIN_VIEWS.indexOf(previous?.id);
    const to = MAIN_VIEWS.indexOf(target.id);
    if (from >= 0 && to >= 0 && from !== to) {
        target.dataset.slideFrom = to > from ? "right" : "left";
    } else {
        delete target.dataset.slideFrom;
    }

    document.querySelectorAll(".app-view").forEach(view => {
        view.classList.toggle("active", view === target);
    });

    if (target.id === "navigation-view") {
        const map = document.getElementById("gpsMap");
        if (!map.hasAttribute("src")) map.src = map.dataset.src;
    }

    if (target.id === "anchor-view") showAnchorAlarm();

    const isMainPage = to >= 0;
    document.body.classList.toggle("is-main-page", isMainPage);
    const mainPages = document.getElementById("mainPages");
    mainPages.hidden = !isMainPage;
    for (const link of mainPages.querySelectorAll("a")) {
        if (link.hash === `#${target.id}`) link.setAttribute("aria-current", "page");
        else link.removeAttribute("aria-current");
    }
    const backButton = document.getElementById("backButton");

    backButton.hidden = isMainPage;
    document.title = `${target.dataset.title} · Willing Hub`;

    if (updateHash) {
        history.pushState({ view: target.id }, "", `#${target.id}`);
    }

    window.scrollTo({ top: 0, behavior: isMainPage ? "instant" : "smooth" });
}

export function initNavigation() {
    initHomeMenu();
    initMainPages();

    document.getElementById("backButton").addEventListener("click", () => showView(HOME_VIEW));

    window.addEventListener("popstate", () => {
        showView(location.hash.slice(1) || STATUS_VIEW, false);
    });

    showView(location.hash.slice(1) || STATUS_VIEW, false);
}

function initMainPages() {
    for (const link of document.querySelectorAll("#mainPages a")) {
        link.addEventListener("click", event => {
            if (event.metaKey || event.ctrlKey || event.shiftKey || event.altKey) return;
            event.preventDefault();
            if (!link.hasAttribute("aria-current")) showView(link.hash.slice(1));
        });
    }

    let start;
    document.addEventListener("touchstart", event => {
        const view = document.querySelector(".app-view.active")?.id;
        const touch = event.touches[0];
        start = MAIN_VIEWS.includes(view) && event.touches.length === 1 && !document.querySelector(".modal.active, dialog[open]")
            ? { x: touch.clientX, y: touch.clientY, view }
            : null;
    }, { passive: true });
    document.addEventListener("touchcancel", () => { start = null; });
    document.addEventListener("touchend", event => {
        const gesture = start;
        start = null;
        if (!gesture || event.touches.length || document.querySelector(".app-view.active")?.id !== gesture.view) return;
        const end = event.changedTouches[0];
        const dx = end.clientX - gesture.x;
        const dy = end.clientY - gesture.y;
        if (Math.abs(dx) < 65 || Math.abs(dx) < 1.5 * Math.abs(dy)) return;
        if (gesture.view === STATUS_VIEW && dx < 0) showView(HOME_VIEW);
        if (gesture.view === HOME_VIEW && dx > 0) showView(STATUS_VIEW);
    }, { passive: true });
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
