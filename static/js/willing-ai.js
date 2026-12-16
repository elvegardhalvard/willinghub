const byId = id => document.getElementById(id);
async function api(path, body) {
    const response = await fetch('/api/ai/' + path, body === undefined ? {cache:'no-store'} : {
        method:'POST', headers:{'Content-Type':'application/json'}, body:JSON.stringify(body)
    });
    const data = await response.json();
    if (!response.ok) throw new Error(data.error || 'Kunne ikke hente data');
    return data;
}
function element(tag, text, cls) {
    const node = document.createElement(tag);
    node.textContent = text;
    if (cls) node.className = cls;
    return node;
}
async function stats() {
    try {
        const s = await api('status');
        byId('aiStats').textContent = s.total + ' delsvar · ' + s.rated + ' vurdert · ' + s.good + ' riktige · ' + s.bad + ' feil';
        byId('aiModels').textContent = s.encoder + ' / ' + s.decoder + (s.elapsed_ms === null ? '' : ' · ' + Math.round(s.elapsed_ms) + ' ms i snitt');
    } catch(e) { byId('aiStats').textContent = e.message; }
}
function showPart(part) {
    const item = element('article', '', 'card ai-answer');
    item.append(element('p', part.response));
    const controls = element('div', '', 'ai-controls');
    const correction = document.createElement('textarea');
    correction.placeholder = 'Hva burde AI-en ha svart?';
    correction.maxLength = 2000;
    correction.hidden = true;
    const status = element('p', '', 'system-note');
    status.setAttribute('role','status');
    const good = element('button','👍','mode-button');
    const bad = element('button','👎','mode-button');
    const save = element('button','Lagre korrigering','mode-button');
    save.hidden = true;
    for (const b of [good,bad,save]) b.type='button';
    good.setAttribute('aria-label','Riktig svar');
    bad.setAttribute('aria-label','Feil svar');
    async function rate(rating) {
        for (const b of [good,bad,save]) b.disabled=true;
        try {
            await api('feedback',{id:part.id,rating,correction:rating===-1?correction.value:''});
            status.textContent='Vurdering lagret.';
            good.setAttribute('aria-pressed',String(rating===1));
            bad.setAttribute('aria-pressed',String(rating===-1));
            stats();
        } catch(e) {status.textContent=e.message;}
        finally {for(const b of [good,bad,save]) b.disabled=false;}
    }
    good.onclick=()=>{correction.hidden=true;save.hidden=true;rate(1);};
    bad.onclick=()=>{correction.hidden=false;save.hidden=false;rate(-1);};
    save.onclick=()=>rate(-1);
    controls.append(good,bad);
    item.append(controls,correction,save,status);
    byId('aiMessages').append(item);
}
byId('aiForm').addEventListener('submit',async event=>{
    event.preventDefault();
    const input=byId('aiQuestion'), button=byId('aiSend'), q=input.value.trim();
    if(!q || button.disabled)return;
    byId('aiMessages').append(element('p',q,'ai-user'));
    input.value='';button.disabled=true;
    byId('aiWait').textContent='Tenker…';
    try {
        const data=await api('chat',{question:q});
        data.parts.forEach(showPart);
        byId('aiWait').textContent=data.elapsed_ms+' ms';
        stats();
    } catch(e){byId('aiWait').textContent=e.message;}
    finally{button.disabled=false;input.focus();}
});
byId('aiRefresh').onclick=stats;
stats();
