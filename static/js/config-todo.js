const list = document.getElementById("improvementsList");
const form = document.getElementById("improvementsForm");
const input = document.getElementById("improvementTitle");
const status = document.getElementById("improvementsStatus");
async function api(path="", method="GET", data) {
    const response = await fetch("/api/improvements"+path, {
        method, cache:"no-store",
        ...(data === undefined ? {} : {headers:{"Content-Type":"application/json"},body:JSON.stringify(data)})
    });
    if (!response.ok) throw new Error("Kunne ikke lagre eller hente forbedringer.");
    return response.json();
}
function render(items) {
    list.replaceChildren();
    for (const item of items) {
        const li = document.createElement("li");
        const label = document.createElement("label");
        const check = document.createElement("input");
        check.type = "checkbox";
        check.checked = item.done;
        label.append(check, document.createTextNode(" "+item.title));
        const remove = document.createElement("button");
        remove.type = "button";
        remove.textContent = "×";
        remove.setAttribute("aria-label","Slett "+item.title);
        remove.style.marginLeft = "0.5rem";
        check.addEventListener("change", async () => {
            check.disabled = true;
            try { await api("/"+encodeURIComponent(item.id),"PATCH",{done:check.checked}); await load(); }
            catch(e) { check.checked = !check.checked; status.textContent=e.message; }
            finally { check.disabled=false; }
        });
        remove.addEventListener("click", async () => {
            if (!confirm("Slette "+item.title+"?")) return;
            remove.disabled=true;
            try { await api("/"+encodeURIComponent(item.id),"DELETE"); await load(); }
            catch(e) { status.textContent=e.message; remove.disabled=false; }
        });
        li.append(label,remove);
        list.append(li);
    }
    status.textContent = items.filter(i=>i.done).length+" av "+items.length+" fullført · Lagret på Pi";
}
async function load() {
    try { render(await api()); } catch(e) { status.textContent=e.message; }
}
form.addEventListener("submit",async e=>{
    e.preventDefault();
    const button=form.querySelector("button");
    button.disabled=true;
    try { render(await api("","POST",{title:input.value.trim()})); input.value=""; }
    catch(e) { status.textContent=e.message; }
    finally { button.disabled=false; }
});
load();
window.addEventListener("hashchange",()=>{if(location.hash==="#config-view") load();});
