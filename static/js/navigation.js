const HOME_VIEW = "home-view";

function showView(viewId, updateHash = true) {
    const target = document.getElementById(viewId) || document.getElementById(HOME_VIEW);

    document.querySelectorAll(".app-view").forEach(view => {
        view.classList.toggle("active", view === target);
    });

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
    initMenuOrder();

    document.querySelectorAll("[data-view]").forEach(button => {
        button.addEventListener("click", () => showView(button.dataset.view));
    });

    document.getElementById("backButton").addEventListener("click", () => showView(HOME_VIEW));

    window.addEventListener("popstate", () => {
        showView(location.hash.slice(1) || HOME_VIEW, false);
    });

    showView(location.hash.slice(1) || HOME_VIEW, false);
}

const MENU_ORDER_KEY = "willinghub.menuOrder";

function initMenuOrder() {
    const menu = document.querySelector(".menu-grid");
    const tiles = () => Array.from(menu.children);
    const tileAt = (x, y) => document.elementFromPoint(x, y)?.closest(".menu-tile");

    try {
        const savedOrder = JSON.parse(localStorage.getItem(MENU_ORDER_KEY));
        if (Array.isArray(savedOrder)) {
            const byView = new Map(tiles().map(tile => [tile.dataset.view, tile]));
            const ordered = new Set(savedOrder.map(view => byView.get(view)).filter(Boolean));
            menu.append(...new Set([...ordered, ...tiles()]));
        }
    } catch {
        // The menu remains usable when storage is blocked or invalid.
    }

    let gesture;
    let suppressClick = false;

    function reorder(tile, target) {
        const order = tiles();
        const reference = order.indexOf(tile) < order.indexOf(target)
            ? target.nextElementSibling
            : target;
        menu.insertBefore(tile, reference);
        try {
            localStorage.setItem(MENU_ORDER_KEY, JSON.stringify(tiles().map(item => item.dataset.view)));
        } catch {
            // Keep the new order for the current page.
        }
    }

    function start(event, point) {
        const tile = event.target.closest(".menu-tile");
        if (!tile || gesture) return;
        suppressClick = false;
        gesture = { tile, x: point.clientX, y: point.clientY, active: false, target: null };
        gesture.timer = window.setTimeout(() => {
            gesture.active = true;
            tile.classList.add("is-dragging");
        }, 350);
    }

    function move(event, point) {
        if (!gesture) return;
        if (!gesture.active) {
            if (Math.hypot(point.clientX - gesture.x, point.clientY - gesture.y) > 10) finish(false);
            return;
        }
        if (event.cancelable) event.preventDefault();
        gesture.target?.classList.remove("is-drop-target");
        const target = tileAt(point.clientX, point.clientY);
        gesture.target = target && target !== gesture.tile ? target : null;
        gesture.target?.classList.add("is-drop-target");
    }

    function finish(drop) {
        if (!gesture) return;
        const { tile, target, active, timer } = gesture;
        gesture = null;
        window.clearTimeout(timer);
        tile.classList.remove("is-dragging");
        target?.classList.remove("is-drop-target");
        suppressClick = active;
        if (drop && target) reorder(tile, target);
    }

    menu.addEventListener("pointerdown", event => {
        if (event.pointerType !== "touch" && event.button === 0) start(event, event);
    });
    window.addEventListener("pointermove", event => {
        if (event.pointerType !== "touch") move(event, event);
    });
    window.addEventListener("pointerup", event => {
        if (event.pointerType !== "touch") finish(true);
    });
    window.addEventListener("pointercancel", event => {
        if (event.pointerType !== "touch") finish(false);
    });

    menu.addEventListener("touchstart", event => {
        if (event.touches.length === 1) start(event, event.touches[0]);
        else finish(false);
    }, { passive: true });
    menu.addEventListener("touchmove", event => move(event, event.touches[0]), { passive: false });
    menu.addEventListener("touchend", () => finish(true));
    menu.addEventListener("touchcancel", () => finish(false));
    menu.addEventListener("contextmenu", event => {
        if (gesture) event.preventDefault();
    });
    window.addEventListener("blur", () => finish(false));

    menu.addEventListener("click", event => {
        if (!suppressClick || event.detail === 0) return;
        suppressClick = false;
        event.preventDefault();
        event.stopPropagation();
    }, true);

    menu.addEventListener("keydown", event => {
        const tile = event.target.closest(".menu-tile");
        const offsets = { ArrowLeft: -1, ArrowRight: 1, ArrowUp: -2, ArrowDown: 2 };
        if (!tile || !event.altKey || !Object.hasOwn(offsets, event.key)) return;
        const order = tiles();
        const target = order[order.indexOf(tile) + offsets[event.key]];
        if (!target) return;
        event.preventDefault();
        reorder(tile, target);
        tile.focus();
    });
}
