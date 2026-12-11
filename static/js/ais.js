const RANGE_NM = 3;
const OWN_SHIP = { east: 0, north: 0, course: 30, speed: 5 };
const TARGETS = [
    { name: "Demofergen", callSign: "DEMO1", type: "Passasjerfartøy", east: 1.05, north: 1.25, course: 242, speed: 9 },
    { name: "Demo Seil", callSign: "DEMO2", type: "Seilbåt", east: -1.3, north: 0.6, course: 95, speed: 4.5 },
    { name: "Demo Last", callSign: "DEMO3", type: "Lasteskip", east: 0.6, north: -1.65, course: 165, speed: 11 },
    { name: "Demo Los", callSign: "DEMO4", type: "Losbåt", east: -0.8, north: -1.15, course: 55, speed: 7 }
];

function velocity({ course, speed }) {
    const radians = course * Math.PI / 180;
    return { east: speed * Math.sin(radians), north: speed * Math.cos(radians) };
}

function advance(position, speed, hours) {
    return { east: position.east + speed.east * hours, north: position.north + speed.north * hours };
}

export function closestApproach(own, target) {
    const ownSpeed = velocity(own);
    const targetSpeed = velocity(target);
    const east = target.east - own.east;
    const north = target.north - own.north;
    const vEast = targetSpeed.east - ownSpeed.east;
    const vNorth = targetSpeed.north - ownSpeed.north;
    const speedSquared = vEast ** 2 + vNorth ** 2;
    const hours = speedSquared > 1e-8 ? -(east * vEast + north * vNorth) / speedSquared : 0;
    if (hours <= 0) return null;

    const ownPoint = advance(own, ownSpeed, hours);
    const targetPoint = advance(target, targetSpeed, hours);
    const distance = Math.hypot(targetPoint.east - ownPoint.east, targetPoint.north - ownPoint.north);
    return { ownPoint, targetPoint, distance, minutes: hours * 60 };
}

function radarPoint({ east, north }) {
    return { x: 50 + east * 50 / RANGE_NM, y: 50 - north * 50 / RANGE_NM };
}

function place(element, { x, y }) {
    element.style.left = `${x}%`;
    element.style.top = `${y}%`;
}

function line(tracks, from, to, className) {
    const a = radarPoint(from);
    const b = radarPoint(to);
    const segment = document.createElement("span");
    segment.className = `ais-track ${className}`;
    place(segment, a);
    segment.style.width = `${Math.hypot(b.x - a.x, b.y - a.y)}%`;
    segment.style.transform = `rotate(${Math.atan2(b.y - a.y, b.x - a.x)}rad)`;
    tracks.append(segment);
}

const decimal = new Intl.NumberFormat("nb-NO", { maximumFractionDigits: 2 });
const degrees = angle => `${String(Math.round(angle) % 360).padStart(3, "0")}°`;

export function initAis() {
    const targets = document.getElementById("aisTargets");
    const tracks = document.getElementById("aisTracks");
    const set = (id, value) => { document.getElementById(id).textContent = value; };

    function clearSelection() {
        for (const button of targets.children) {
            button.setAttribute("aria-pressed", "false");
        }
        tracks.replaceChildren();
        document.getElementById("aisPrompt").hidden = false;
        document.getElementById("aisDetails").hidden = true;
    }

    document.getElementById("ais-view").addEventListener("click", event => {
        if (!event.target.closest(".ais-target, .ais-details")) clearSelection();
    });

    function select(target, selected) {
        for (const button of targets.children) {
            button.setAttribute("aria-pressed", String(button === selected));
        }
        tracks.replaceChildren();
        document.getElementById("aisPrompt").hidden = true;
        document.getElementById("aisDetails").hidden = false;
        const cpa = closestApproach(OWN_SHIP, target);
        document.getElementById("aisLegend").hidden = !cpa;
        set("aisName", target.name);
        set("aisType", target.type);
        set("aisCallSign", target.callSign || "–");
        set("aisRange", `${decimal.format(Math.hypot(target.east, target.north))} nm`);
        set("aisBearing", degrees((Math.atan2(target.east, target.north) * 180 / Math.PI + 360) % 360));
        set("aisCourse", degrees(target.course));
        set("aisSpeed", `${decimal.format(target.speed)} kn`);
        set("aisCpa", cpa ? `${decimal.format(cpa.distance)} nm` : "Ingen framover");
        set("aisTcpa", cpa ? `${decimal.format(cpa.minutes)} min` : "–");
        if (!cpa) return;

        line(tracks, OWN_SHIP, cpa.ownPoint, "is-own");
        line(tracks, target, cpa.targetPoint, "is-target");
        line(tracks, cpa.ownPoint, cpa.targetPoint, "is-separation");
        for (const point of [cpa.ownPoint, cpa.targetPoint]) {
            const marker = document.createElement("span");
            marker.className = "ais-cpa-point";
            place(marker, radarPoint(point));
            tracks.append(marker);
        }
    }

    for (const target of TARGETS) {
        const button = document.createElement("button");
        button.type = "button";
        button.className = "ais-target";
        button.setAttribute("aria-label", target.name);
        button.setAttribute("aria-pressed", "false");
        place(button, radarPoint(target));
        button.addEventListener("click", () => select(target, button));
        targets.append(button);
    }
}
