import { weatherSymbol, number } from "./weather.js";

const hour = 3600000;
const fmt = new Intl.DateTimeFormat("nb-NO", { timeZone: "Europe/Oslo", day: "numeric", month: "short", hour: "2-digit", minute: "2-digit" });
const clock = new Intl.DateTimeFormat("nb-NO", { timeZone: "Europe/Oslo", hour: "2-digit", minute: "2-digit" });
const finite = v => typeof v === "number" && Number.isFinite(v);
const knots = v => number(finite(v) ? v * 1.943844 : null, "kn");
const direction = v => finite(v) ? ["N", "NØ", "Ø", "SØ", "S", "SV", "V", "NV"][((Math.round(v / 45) % 8) + 8) % 8] + " " + number(v, "°", 0) : "–";
const upcoming = (rows, hours = 24, grace = hour) => (rows || []).filter(r => {
    const t = Date.parse(r.time);
    return t >= Date.now() - grace && t <= Date.now() + hours * hour;
});
const nearest = rows => rows.reduce((best, row) => !best || Math.abs(Date.parse(row.time) - Date.now()) < Math.abs(Date.parse(best.time) - Date.now()) ? row : best, null);
const timestamp = value => value && Number.isFinite(Date.parse(value)) ? fmt.format(new Date(value)) : "–";
const el = id => document.getElementById(id);
const set = (id, value) => { el(id).textContent = value; };

function metrics(id, entries) {
    const list = el(id);
    list.replaceChildren();
    for (const [label, value] of entries) {
        const div = document.createElement("div"), dt = document.createElement("dt"), dd = document.createElement("dd");
        dt.textContent = label;
        dd.textContent = value;
        div.append(dt, dd);
        list.append(div);
    }
}

function status(id, result, extra = "") {
    const parts = [];
    if (result.error) parts.push(result.error);
    if (result.location_mismatch) parts.push("Gjelder tidligere posisjon");
    if (result.stale) parts.push("Ikke oppdatert – kontroller kilden");
    if (result.checked_at) parts.push("Hentet " + fmt.format(new Date(result.checked_at * 1000)));
    if (result.location) {
        const loc = result.location;
        parts.push(loc[3] === "gps" ? "GPS " + loc[0] + "°, " + loc[1] + "°" : loc[3] === "gps_last" ? "Siste GPS-posisjon " + loc[0] + "°, " + loc[1] + "°" : loc[2] + " (reserveposisjon)");
    }
    if (extra) parts.push(extra);
    set(id, parts.join(" · ") || "Ingen data tilgjengelig");
    el(id).dataset.stale = String(Boolean(result.stale || result.error || result.location_mismatch));
}

async function get(url) {
    const controller = new AbortController();
    const timeout = setTimeout(() => controller.abort(), 25000);
    try {
        const response = await fetch(url, { signal: controller.signal, cache: "no-store" });
        if (!response.ok) throw new Error("HTTP " + response.status);
        return await response.json();
    } finally { clearTimeout(timeout); }
}

// Lightweight native canvas time series, no external chart dependency.
const plots = new Map();
function plot(id, series, unit, minZero = false) {
    plots.set(id, {series, unit, minZero});
    renderPlot(id);
}
function renderPlot(id) {
    const settings = plots.get(id);
    const canvas = el(id);
    if (!settings || !canvas || !canvas.clientWidth) return;
    const ratio = Math.min(window.devicePixelRatio || 1, 2);
    const w = canvas.clientWidth, h = canvas.clientHeight || 185;
    canvas.width = w * ratio; canvas.height = h * ratio;
    const ctx = canvas.getContext("2d");
    ctx.scale(ratio, ratio);
    const { series, unit, minZero } = settings;
    const values = series.flatMap(s => s.rows.map(r => r.value)).filter(finite);
    const times = series.flatMap(s => s.rows.map(r => Date.parse(r.time))).filter(Number.isFinite);
    ctx.font = "11px system-ui";
    ctx.fillStyle = "#9fb5c6";
    if (!values.length || !times.length) {
        ctx.fillText("Ingen prognosedata", 10, h / 2);
        return;
    }
    let low = minZero ? Math.min(0, ...values) : Math.min(...values);
    let high = Math.max(...values);
    if (high === low) { low -= minZero ? 0 : 1; high += 1; }
    const step = Math.max((high - low) / 4, 0.01);
    low = Math.floor(low / step) * step;
    high = Math.ceil(high / step) * step;
    const from = Math.min(...times), to = Math.max(...times);
    const left = 48, right = w - 12, top = 23, bottom = h - 28;
    const x = t => left + (Date.parse(t) - from) / Math.max(to-from,1) * (right-left);
    const y = n => bottom - (n-low) / Math.max(high-low,0.01) * (bottom-top);
    ctx.lineWidth = 1;
    for (let i=0;i<=4;i++) {
        const n = low+(high-low)*i/4, yy=y(n);
        ctx.strokeStyle="#27465a"; ctx.beginPath(); ctx.moveTo(left,yy); ctx.lineTo(right,yy); ctx.stroke();
        ctx.fillStyle="#9fb5c6"; ctx.fillText(n.toLocaleString("nb-NO",{maximumFractionDigits:1}), 2, yy+4);
    }
    ctx.fillText(unit,2,12);
    for (let i=0;i<=3;i++) {
        const t=from+(to-from)*i/3;
        ctx.textAlign=i===0?"left":i===3?"right":"center";
        ctx.fillText(clock.format(new Date(t)),left+(right-left)*i/3,bottom+15);
    }
    ctx.textAlign="left";
    let legendX=left;
    for (const s of series) {
        ctx.strokeStyle=s.color; ctx.fillStyle=s.color; ctx.lineWidth=2;
        ctx.beginPath();
        let open=false, count=0;
        for (const r of s.rows) {
            if (!finite(r.value) || !Number.isFinite(Date.parse(r.time))) { open=false; continue; }
            if (open) ctx.lineTo(x(r.time),y(r.value)); else ctx.moveTo(x(r.time),y(r.value));
            open=true; count++;
        }
        ctx.stroke();
        if (count===1) {
            const r=s.rows.find(r=>finite(r.value)&&Number.isFinite(Date.parse(r.time)));
            ctx.beginPath(); ctx.arc(x(r.time),y(r.value),3,0,Math.PI*2); ctx.fill();
        }
        ctx.fillText(s.label,legendX,12); legendX+=ctx.measureText(s.label).width+14;
    }
}
const line = (rows, key, label, color, conversion=1) => ({label,color,rows:rows.map(r=>({time:r.time,value:finite(r[key])?r[key]*conversion:null}))});

export function initMaritimeWeather() {
    const view = el("weather-view");
    if (!view) return;
    let days=1, forecast=null, refreshing=false;
    const products = {};
    const visible = () => view.classList.contains("active") && !document.hidden;
    const statusIds = {ocean:"marineOceanStatus",waves:"marineWavesStatus",nowcast:"marineRainStatus",alerts:"marineAlertStatus",tide:"marineTideStatus",sun:"marineSunStatus"};

    function showForecast(data) {
        forecast = data;
        const loc=data.location;
        set("marineLocation",loc.source==="gps" ? "GPS · "+loc.latitude+"°, "+loc.longitude+"°" : loc.source==="gps_last" ? "Siste GPS-posisjon · "+loc.latitude+"°, "+loc.longitude+"°" : loc.name+" · reserveposisjon");
        const all=upcoming(data.forecast,168);
        const rows24=upcoming(data.forecast,24);
        const now=nearest(rows24)||{};
        const [icon, description]=weatherSymbol(now.symbol||now.period_symbol);
        set("marineWeatherIcon",icon);
        set("marineTemp",number(now.temperature,"°C"));
        set("marineWeatherText",description+" · "+timestamp(now.time));
        metrics("marineAir",[["Skydekke",number(now.cloud,"%")],["Tåkedekning",number(now.fog,"%")],["Luftfuktighet",number(now.humidity,"%")],["Nedbørsannsynlighet",number(now.precipitation_probability,"%")]]);
        set("marineWind",knots(now.wind));
        set("marineWindFrom","Fra "+direction(now.direction));
        el("marineWindArrow").style.transform=finite(now.direction)?"rotate("+(now.direction+180)+"deg)":"none";
        el("marineWindArrow").style.visibility=finite(now.direction)?"visible":"hidden";
        metrics("marineWindMetrics",[["Vindstyrke",number(now.wind,"m/s")],["Vindkast",knots(now.gust)],["Vindkast",number(now.gust,"m/s")]]);
        plot("marineWindChart",[line(rows24,"wind","Vind","#76dbff",1.943844),line(rows24,"gust","Kast","#ffdc87",1.943844)],"kn",true);
        set("marinePressure",number(now.pressure,"hPa"));
        const next=rows24.find(r=>Date.parse(r.time)===Date.parse(now.time)+3*hour);
        const change=finite(now.pressure)&&finite(next?.pressure)?next.pressure-now.pressure:null;
        set("marinePressureTrend","Varslet endring neste 3 t: "+(finite(change)&&change>0?"+":"")+number(change,"hPa"));
        plot("marinePressureChart",[line(rows24,"pressure","Trykk","#76dbff")],"hPa");
        const body=el("marineForecast"); body.replaceChildren();
        let rows=all.filter(r=>Date.parse(r.time)<Date.now()+days*24*hour);
        if(days>1) rows=rows.filter(r=>new Date(r.time).getUTCHours()%6===0 || r===rows[0]);
        for(const row of rows){
            const [glyph,label]=weatherSymbol(row.symbol||row.period_symbol);
            const values=[timestamp(row.time),glyph+" "+label,number(row.temperature,"°C"),direction(row.direction)+" · "+knots(row.wind),knots(row.gust),finite(row.period_precipitation)?number(row.period_precipitation,"mm")+" / "+row.period_hours+" t":"–"];
            const tr=document.createElement("tr");
            for(const v of values){const td=document.createElement("td");td.textContent=v;tr.append(td);}
            body.append(tr);
        }
        if(!rows.length){const tr=document.createElement("tr"),td=document.createElement("td");td.colSpan=6;td.textContent="Ingen gyldige timer tilgjengelig";tr.append(td);body.append(tr);}
        const forecastResult={...data,location:null,location_mismatch:data.forecast_location_mismatch};
        const detail=data.updated?"MET-prognose oppdatert "+timestamp(data.updated):"";
        for(const id of ["marineForecastStatus","marineWindStatus","marinePressureStatus"])status(id,forecastResult,detail);
    }

    function showProduct(name,result){
        products[name]=result;
        const data=result.data||{};
        const rows=upcoming(data.rows,24);
        const now=nearest(rows)||{};
        if(name==="ocean"){
            metrics("marineOcean",[["Signifikant bølgehøyde",number(now.height,"m")],["Bølger fra",direction(now.wave_from)],["Strømstyrke",knots(now.current)],["Strøm mot",direction(now.current_to)],["Sjøtemperatur",number(now.sea_temp,"°C")]]);
            plot("marineWaveChart",[line(rows,"height","Bølger","#76dbff")],"m",true);
            status(statusIds[name],result,"MET Oceanforecast · lokal dekning kan mangle");
        }else if(name==="waves"){
            metrics("marineWaves",[["Bølgeperiode",number(now.wave_period,"s")],["Bølgehøyde",number(now.wave_height,"m")],["Bølger fra",direction(now.wave_direction)],["Dønning",number(now.swell_wave_height,"m")],["Dønningsperiode",number(now.swell_wave_period,"s")],["Dønning fra",direction(now.swell_wave_direction)]]);
            status(statusIds[name],result,"Open-Meteo · kan avvike fra MET, særlig i fjord og havn");
        }else if(name==="nowcast"){
            const rain=upcoming(data.rows,2,0).filter(r=>finite(r.rain_rate));
            const onset=rain.find(r=>r.rain_rate>=0.1);
            set("marineRainText",!rain.length?"Ingen nedbørdata tilgjengelig":onset?"Varslet nedbør fra kl. "+clock.format(new Date(onset.time))+" · "+number(onset.rain_rate,"mm/t"):"Ingen nedbør ≥ 0,1 mm/t i de tilgjengelige prognosetidene.");
            plot("marineRainChart",[line(upcoming(data.rows,2,0),"rain_rate","Nedbør","#76dbff")],"mm/t",true);
            status(statusIds[name],result,data.updated?"MET Nowcast · "+timestamp(data.updated):"MET Nowcast");
        }else if(name==="tide"){
            const recent=(data.rows||[]).filter(r=>r.kind==="observation"&&Date.parse(r.time)<=Date.now()&&Date.parse(r.time)>=Date.now()-3*hour).at(-1);
            const next=upcoming(data.rows,48,0).filter(r=>r.kind==="forecast");
            const tide=upcoming(data.rows,48,0).filter(r=>r.kind==="prediction");
            const future=next.length?next:tide;
            const horizon=future.filter(r=>Date.parse(r.time)<=Date.now()+24*hour);
            const max=horizon.reduce((a,b)=>!a||b.cm>a.cm?b:a,null),min=horizon.reduce((a,b)=>!a||b.cm<a.cm?b:a,null);
            metrics("marineTide",[[recent?.flag==="pre"?"Estimert vannstand":"Vannstand (målt/estimert)",number(recent?.cm,"cm")],[next.length?"Neste vannstandsvarsel":"Neste astronomiske tidevann",number(future[0]?.cm,"cm")],["Høyeste time neste døgn",number(max?.cm,"cm")+" · "+(max?clock.format(new Date(max.time)):"–")],["Laveste time neste døgn",number(min?.cm,"cm")+" · "+(min?clock.format(new Date(min.time)):"–")]]);
            plot("marineTideChart",[line(next.filter(r=>Date.parse(r.time)<=Date.now()+24*hour),"cm","Vannstand","#76dbff"),line(tide.filter(r=>Date.parse(r.time)<=Date.now()+24*hour),"cm","Astr. tidevann","#ffdc87")],"cm");
            status(statusIds[name],result,(data.station?"Stasjon "+data.station+" · ":"")+(next.length?"Kartverket · vannstandsvarsel":"Kartverket · astronomisk tidevann, uten væreffekt"));
        }else if(name==="alerts"){
            const list=el("marineAlerts"); list.replaceChildren();
            const alerts=Array.isArray(data.alerts)?data.alerts:null;
            if(!alerts||!alerts.length){list.textContent=result.stale||result.error||!alerts?"Farevarsler kunne ikke bekreftes – sjekk MET.":"Ingen aktive farevarsler for denne posisjonen i METs liste.";}
            else for(const item of alerts){
                const article=document.createElement("article"),title=document.createElement("strong"),desc=document.createElement("p");
                title.textContent=item.title;desc.textContent=item.description;
                article.append(title,desc);list.append(article);
            }
            status(statusIds[name],result,"MET · punktbasert, ikke langs ruten");
        }else if(name==="sun"){
            metrics("marineSun",[["Soloppgang",timestamp(data.sunrise)],["Solnedgang",timestamp(data.sunset)],["Solmiddag",timestamp(data.solarnoon)]]);
            status(statusIds[name],result,"MET Sunrise · manglende tider kan skyldes polardag/-natt");
        }
    }

    async function refresh(){
        if(refreshing||!visible())return;
        refreshing=true;el("marineRefresh").disabled=true;
        const jobs=[get("/api/weather?days=7").then(showForecast).catch(()=>{
            if(forecast) showForecast({...forecast,stale:true,error:"Ingen kontakt med værmodulen"});
            else for(const id of ["marineForecastStatus","marineWindStatus","marinePressureStatus"])set(id,"Kunne ikke hente værmelding");
        }),...Object.keys(statusIds).map(name=>get("/api/marine/"+name).then(data=>showProduct(name,data)).catch(()=>showProduct(name,{...(products[name]||{}),stale:true,error:"Ingen kontakt med værmodulen"})))];
        await Promise.allSettled(jobs);
        refreshing=false;el("marineRefresh").disabled=false;
    }

    let radarMode="image",radarOpened=false,radarBusy=false,mapBusy=false;
    const urls={};
    async function loadImage(kind,area){
        const isRadar=kind!=="pressure",id=isRadar?"marineRadar":"marineMap",statusId=id+"Status";
        const img=el(id);
        set(statusId,"Henter kart…");
        const controller=new AbortController(), timer=setTimeout(()=>controller.abort(),25000);
        try {
            const path="/api/marine/chart/"+kind+(area && area!=="auto" ? "?area="+encodeURIComponent(area):"");
            const response=await fetch(path,{signal:controller.signal,cache:"no-store"});
            if(!response.ok)throw new Error("Kart utilgjengelig");
            const blob=await response.blob();
            if(!["image/png","image/gif"].includes(blob.type))throw new Error("Ugyldig bilde");
            const next=URL.createObjectURL(blob);
            if(urls[id])URL.revokeObjectURL(urls[id]);
            urls[id]=next;img.src=next;img.hidden=false;
            el(isRadar?"marineRadarFull":"marineMapFull").disabled=false;
            const checked=Number(response.headers.get("X-Weather-Checked"));
            const stale=response.headers.get("X-Weather-Stale")==="1";
            set(statusId,(stale?"Ikke oppdatert · ":"")+(checked? "Hentet "+fmt.format(new Date(checked*1000))+" · ":"")+(isRadar?"MET · "+(kind==="animation"?"Siste tre timer":"Siste tilgjengelige bilde"):"NOAA OPC · se kartets gyldighetstid"));
            el(statusId).dataset.stale=String(stale);
            return true;
        } catch {
            set(statusId,"Kart utilgjengelig"+(!img.hidden?" – forrige bilde vises (kan være et annet område).":"."));
            el(statusId).dataset.stale="true";
            return false;
        } finally {clearTimeout(timer);}
    }
    async function radar(mode=radarMode){
        if(radarBusy)return;
        radarBusy=true;
        for(const id of ["marineRadarLoad","marineRadarPlay","marineRadarArea"])el(id).disabled=true;
        try{
            if(await loadImage(mode,el("marineRadarArea").value)){
                radarOpened=true;radarMode=mode;
                el("marineRadarPlay").textContent=mode==="animation"?"Stopp – vis siste bilde":"Spill siste 3 t";
                el("marineRadarPlay").setAttribute("aria-pressed",String(mode==="animation"));
            }
        }finally{radarBusy=false;for(const id of ["marineRadarLoad","marineRadarPlay","marineRadarArea"])el(id).disabled=false;}
    }
    el("marineRadarLoad").addEventListener("click",()=>radar("image"));
    el("marineRadarPlay").addEventListener("click",()=>radar(radarMode==="animation"?"image":"animation"));
    el("marineRadarArea").addEventListener("change",()=>{if(radarOpened)radar();});
    el("marineMapLoad").addEventListener("click",async()=>{
        if(mapBusy)return;mapBusy=true;el("marineMapLoad").disabled=true;
        try{await loadImage("pressure");}finally{mapBusy=false;el("marineMapLoad").disabled=false;}
    });
    for(const [button,id] of [["marineRadarFull","marineRadar"],["marineMapFull","marineMap"]]){
        el(button).addEventListener("click",()=>{
            const img=el(id);
            if(img.requestFullscreen)img.requestFullscreen().catch(()=>window.open(img.src,"_blank","noopener"));
            else window.open(img.src,"_blank","noopener");
        });
    }
    el("marineRange").addEventListener("click",event=>{
        const btn=event.target.closest("button[data-days]");if(!btn)return;
        days=Number(btn.dataset.days);
        for(const b of el("marineRange").querySelectorAll("button")){b.classList.toggle("active",b===btn);b.setAttribute("aria-pressed",String(b===btn));}
        if(forecast)showForecast(forecast);
    });
    el("marineRefresh").addEventListener("click",refresh);
    const observer=new MutationObserver(()=>{if(visible()){refresh();for(const id of plots.keys())renderPlot(id);}});
    observer.observe(view,{attributes:true,attributeFilter:["class"]});
    document.addEventListener("visibilitychange",()=>{if(visible())refresh();});
    window.addEventListener("resize",()=>{if(visible())for(const id of plots.keys())renderPlot(id);});
    setInterval(()=>{if(visible()){refresh();if(radarOpened)radar();}},300000);
    if(visible())refresh();
}
