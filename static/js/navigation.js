const HOME_VIEW = "home-view";

function showView(viewId, updateHash = true) {
    const target = document.getElementById(viewId) || document.getElementById(HOME_VIEW);

    document.querySelectorAll(".app-view").forEach(view => {
        view.classList.toggle("active", view === target);
    });

    const isHome = target.id === HOME_VIEW;
    const backButton = document.getElementById("backButton");
    const pageTitle = document.getElementById("pageTitle");

    backButton.hidden = isHome;
    pageTitle.textContent = target.dataset.title || "Willing Hub";
    document.title = isHome ? "Willing Hub" : `${target.dataset.title} · Willing Hub`;

    if (updateHash) {
        history.pushState({ view: target.id }, "", isHome ? location.pathname : `#${target.id}`);
    }

    window.scrollTo({ top: 0, behavior: "smooth" });
}

export function initNavigation() {
    document.querySelectorAll("[data-view]").forEach(button => {
        button.addEventListener("click", () => showView(button.dataset.view));
    });

    document.getElementById("backButton").addEventListener("click", () => showView(HOME_VIEW));

    window.addEventListener("popstate", () => {
        showView(location.hash.slice(1) || HOME_VIEW, false);
    });

    showView(location.hash.slice(1) || HOME_VIEW, false);
}
