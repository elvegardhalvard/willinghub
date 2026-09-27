const rows = document.getElementById("sailing-measurements");
const error = document.getElementById("sailing-error");

function addRow(angle = "", speed = "") {
    const row = document.createElement("div");
    row.className = "sailing-row";
    row.innerHTML = `<label><input class="sailing-input-angle" type="number" min="0" max="90" step="0.1" inputmode="decimal" aria-label="Sann vindvinkel i grader" placeholder="f.eks. 45"><span>°</span></label>
        <label><input class="sailing-input-speed" type="number" min="0" step="0.1" inputmode="decimal" aria-label="Fart gjennom vannet i knop" placeholder="f.eks. 4,5"><span>kn</span></label>
        <button class="sailing-remove" type="button" aria-label="Fjern måling">×</button>`;
    row.querySelector(".sailing-input-angle").value = angle;
    row.querySelector(".sailing-input-speed").value = speed;
    row.querySelector(".sailing-remove").addEventListener("click", () => {
        row.remove();
        calculate();
    });
    row.addEventListener("input", calculate);
    rows.appendChild(row);
}

function readNumber(input) {
    const raw = input.value.trim().replace(",", ".");
    return raw === "" ? NaN : Number(raw);
}

function calculate() {
    const measurements = [];
    let invalid = false;
    rows.querySelectorAll(".sailing-row").forEach(row => {
        const angleInput = row.querySelector(".sailing-input-angle");
        const speedInput = row.querySelector(".sailing-input-speed");
        const angle = readNumber(angleInput);
        const speed = readNumber(speedInput);
        const empty = angleInput.value.trim() === "" && speedInput.value.trim() === "";
        if (empty) return;
        if (!Number.isFinite(angle) || angle <= 0 || angle >= 90 ||
            !Number.isFinite(speed) || speed <= 0) {
            invalid = true;
            return;
        }
        measurements.push({ angle, speed, vmg: speed * Math.cos(angle * Math.PI / 180) });
    });
    error.textContent = invalid ? "Bruk vinkler over 0° og under 90°, og positiv fart i knop. Ufullstendige rader tas ikke med." : "";
    const best = measurements.reduce((top, point) => !top || point.vmg > top.vmg ? point : top, null);
    document.getElementById("sailing-best-angle").textContent = best ? best.angle.toLocaleString("nb-NO") : "–";
    document.getElementById("sailing-best-vmg").textContent = best ? best.vmg.toLocaleString("nb-NO", { maximumFractionDigits: 2 }) : "–";
    document.getElementById("sailing-best-speed").textContent = best ? best.speed.toLocaleString("nb-NO", { maximumFractionDigits: 1 }) : "–";
    document.getElementById("sailing-summary").textContent = best
        ? `Av de ${measurements.length} gyldige målingene gir ${best.angle.toLocaleString("nb-NO")}° høyest fart mot vinden. Dette er et estimat for de målte forholdene.`
        : "Legg inn minst én måling for å beregne fremdrift mot vinden.";

    const bars = document.getElementById("sailing-bars");
    bars.replaceChildren();
    measurements.sort((a, b) => a.angle - b.angle).forEach(point => {
        const line = document.createElement("div");
        line.className = "sailing-bar-row" + (point === best ? " best" : "");
        const label = document.createElement("span");
        label.textContent = point.angle.toLocaleString("nb-NO") + "°";
        const track = document.createElement("div");
        track.className = "sailing-bar-track";
        const fill = document.createElement("div");
        fill.className = "sailing-bar-fill";
        fill.style.width = (point.vmg / best.vmg * 100) + "%";
        track.appendChild(fill);
        const value = document.createElement("strong");
        value.textContent = point.vmg.toLocaleString("nb-NO", { maximumFractionDigits: 2 }) + " kn";
        line.append(label, track, value);
        bars.appendChild(line);
    });
}

export function initSailing() {
    document.getElementById("add-sailing-measurement").addEventListener("click", () => {
        addRow();
        rows.lastElementChild.querySelector("input").focus();
    });
    addRow(35);
    addRow(40);
    addRow(45);
    addRow(50);
    calculate();
}
