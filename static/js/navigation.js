import { showAnchorAlarm } from "./anchor-alarm.js";

import { showMaintenance } from "./maintenance.js";

const HOME_VIEW = "home-view";
const STATUS_VIEW = "status-view";
const MAIN_VIEWS = [STATUS_VIEW, HOME_VIEW, "weather-view", "config-view"];

export function showView(viewId, updateHash = true) {
    const resolvedView = viewId === "gps-view" ? "navigation-view" : viewId;
    const target = document.getElementById(resolvedView) || document.getElementById(STATUS_VIEW);

    const to = MAIN_VIEWS.indexOf(target.id);

    document.querySelectorAll(".app-view").forEach(view => {
        view.classList.toggle("active", view === target);
    });

    if (target.id === "navigation-view") {
        const map = document.getElementById("gpsMap");
        if (!map.hasAttribute("src")) map.src = map.dataset.src;
    }

    if (target.id === "anchor-view") showAnchorAlarm();
    if (target.id === "maintenance-view") showMaintenance();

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
    document.getElementById("weatherDetails")?.addEventListener("click", () => showView("weather-view"));
    initMainPages();

    document.getElementById("backButton").addEventListener("click", () => showView(HOME_VIEW));

    window.addEventListener("popstate", () => {
        showView(location.hash.slice(1) || STATUS_VIEW, false);
    });

    showView(location.hash.slice(1) || STATUS_VIEW, false);
}

function initMainPages() {
    const viewport = document.getElementById("mainPageViewport");
    const activeView = () => viewport.querySelector(".app-view.active");
    const reducedMotion = window.matchMedia("(prefers-reduced-motion: reduce)");
    let gesture;
    let slide;
    const refreshHint = document.getElementById("pullRefreshHint");

    function renderSlide(offset) {
        slide.offset = offset;
        slide.from.style.transform = `translateX(${offset}px)`;
        slide.to.style.transform = `translateX(${slide.entry + offset}px)`;
    }

    function beginSlide(from, to) {
        const width = viewport.clientWidth;
        const entry = MAIN_VIEWS.indexOf(to.id) > MAIN_VIEWS.indexOf(from.id) ? width : -width;
        slide = { from, to, entry, offset: 0 };
        viewport.classList.add("is-sliding");
        to.inert = true;
        to.classList.add("is-preview");
        renderSlide(0);
    }

    function settle(commit) {
        const moving = slide;
        if (!moving || moving.settling) return;
        moving.settling = true;
        const end = commit ? -moving.entry : 0;
        const finish = () => {
            const stillCurrent = activeView() === moving.from;
            renderSlide(end);
            moving.from.style.transform = "";
            moving.to.style.transform = "";
            moving.to.classList.remove("is-preview");
            moving.to.inert = false;
            viewport.classList.remove("is-sliding");
            slide = null;
            if (commit && stillCurrent) showView(moving.to.id);
        };
        if (reducedMotion.matches || !moving.from.animate || moving.offset === end) {
            finish();
            return;
        }
        const options = { duration: 260, easing: "cubic-bezier(.22,.72,.2,1)", fill: "forwards" };
        const animations = [[moving.from, 0], [moving.to, moving.entry]].map(([page, base]) =>
            page.animate([
                { transform: `translateX(${base + moving.offset}px)` },
                { transform: `translateX(${base + end}px)` }
            ], options)
        );
        Promise.all(animations.map(animation => animation.finished)).then(() => {
            animations.forEach(animation => animation.cancel());
            finish();
        });
    }

    for (const link of document.querySelectorAll("#mainPages a")) {
        link.addEventListener("click", event => {
            if (event.metaKey || event.ctrlKey || event.shiftKey || event.altKey) return;
            event.preventDefault();
            const from = activeView();
            const to = document.getElementById(link.hash.slice(1));
            if (!from || !to || from === to || slide) return;
            beginSlide(from, to);
            settle(true);
        });
    }

    document.addEventListener("touchstart", event => {
        if (event.touches.length !== 1) {
            gesture = null;
            refreshHint.hidden = true;
            settle(false);
            return;
        }
        // Horizontal forecast tables and form controls must keep their native gestures.
        if (event.target.closest?.(".weather-scroll, select, input, textarea")) { gesture = null; return; }
        const from = activeView();
        if (!from || slide || document.querySelector(".modal.active, dialog[open]")) return;
        const touch = event.touches[0];
        gesture = { from, x: touch.clientX, y: touch.clientY, time: event.timeStamp, atTop: window.scrollY <= 0 };
    }, { passive: true });

    document.addEventListener("touchmove", event => {
        if (!gesture || event.touches.length !== 1) return;
        const touch = event.touches[0];
        const dx = touch.clientX - gesture.x;
        const dy = touch.clientY - gesture.y;
        if (!slide) {
            if (gesture.refreshing || (gesture.atTop && dy > 12 && dy > 1.35 * Math.abs(dx))) {
                gesture.refreshing = true;
                if (event.cancelable) event.preventDefault();
                refreshHint.hidden = false;
                refreshHint.textContent = dy >= 80 ? "Slipp for å oppdatere" : "Dra ned for å oppdatere";
                return;
            }
            if (Math.abs(dy) > 10 && Math.abs(dy) >= Math.abs(dx)) {
                gesture = null;
                return;
            }
            const toId = MAIN_VIEWS[MAIN_VIEWS.indexOf(gesture.from.id) - Math.sign(dx)];
            if (Math.abs(dx) < 10 || Math.abs(dx) < 1.35 * Math.abs(dy) || !toId) return;
            beginSlide(gesture.from, document.getElementById(toId));
        }
        if (event.cancelable) event.preventDefault();
        const distance = Math.max(0, Math.min(Math.abs(slide.entry), -Math.sign(slide.entry) * dx));
        renderSlide(reducedMotion.matches ? 0 : -Math.sign(slide.entry) * distance);
    }, { passive: false });

    document.addEventListener("touchcancel", () => {
        gesture = null;
        refreshHint.hidden = true;
        settle(false);
    });
    document.addEventListener("touchend", event => {
        const start = gesture;
        gesture = null;
        const end = event.changedTouches[0];
        refreshHint.hidden = true;
        if (start?.refreshing && event.touches.length === 0 && end.clientY - start.y >= 80) {
            location.reload();
            return;
        }
        if (!start || !slide) return;
        const dx = event.changedTouches[0].clientX - start.x;
        const distance = -Math.sign(slide.entry) * dx;
        const fastSwipe = distance > 45 && event.timeStamp - start.time < 300;
        settle(distance > Math.abs(slide.entry) * 0.23 || fastSwipe);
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

