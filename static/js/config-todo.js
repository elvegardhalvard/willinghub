const checklist = document.getElementById("configTodo");

if (checklist) {
    const storageKey = "willinghub.configTodo";
    const tasks = [...checklist.querySelectorAll('input[type="checkbox"]')];
    try {
        const saved = JSON.parse(localStorage.getItem(storageKey));
        if (Array.isArray(saved)) {
            const completed = new Set(saved);
            for (const task of tasks) task.checked = completed.has(task.value);
        }
    } catch {
        // The checklist is still usable without browser storage.
    }

    checklist.addEventListener("change", () => {
        try {
            const completed = tasks.filter(task => task.checked).map(task => task.value);
            localStorage.setItem(storageKey, JSON.stringify(completed));
        } catch {
            checklist.querySelector(".system-note").textContent =
                "Nettleseren kunne ikke lagre avkrysningene.";
        }
    });
}
