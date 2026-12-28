/* SuryaWatch web app: Plan + Watch, in English or Hindi. No build step. */
(function () {
  "use strict";

  const $ = (id) => document.getElementById(id);
  const DELHI = [28.6139, 77.209];
  const SQFT_PER_M2 = 10.7639;

  // Server address: built in (config.js on the website), or pasted once inside the app (the APK) and remembered.
  const API_KEY = "suryawatch.api";
  const APP_SHELL = !/^https?:$/.test(location.protocol);     // opened as a file or inside an Android app
  const cleanUrl = (u) => String(u || "").trim().replace(/\/+$/, "");
  const storedApi = (() => { try { return localStorage.getItem(API_KEY) || ""; } catch (_) { return ""; } })();
  const API = cleanUrl(storedApi || window.SURYAWATCH_API);
  // Public web address for links shared on WhatsApp (a file:// or app address means nothing to others)
  let WEB = cleanUrl(window.SURYAWATCH_WEB) || (APP_SHELL ? "" : location.origin + location.pathname.replace(/\/[^/]*$/, ""));
  if (!WEB && /\/api$/.test(API)) WEB = API.replace(/\/api$/, "");          // the laptop test server

  // ------------------------------------------------------------------ language (English | हिंदी)
  // Every visible string is written in English and passed through t(); i18n.js holds the Hindi.
  const LANG_KEY = "suryawatch.lang";
  const HI = window.SW_HI || {};
  let LANG = (() => { try { return localStorage.getItem(LANG_KEY) === "hi" ? "hi" : "en"; } catch (_) { return "en"; } })();
  function t(s, vars) {
    let out = (LANG === "hi" && HI[s]) || s;
    if (vars) out = out.replace(/\{(\w+)\}/g, (m, k) => (k in vars ? vars[k] : m));
    return out;
  }
  const LOCALE = () => (LANG === "hi" ? "hi-IN" : "en-IN");
  const niceDate = (date, opts) => new Date(date.slice(0, 10) + "T12:00").toLocaleDateString(LOCALE(), opts);
  const SAID = new Set();
  function say(el, key, vars) {          // set a message that follows the language switch
    el._say = [key, vars];
    SAID.add(el);
    el.textContent = key ? t(key, vars) : "";
  }

  // ------------------------------------------------------------------ formatting
  const inr = (x) => "₹" + Math.round(x).toLocaleString("en-IN");
  const lakh = (x) => (Math.abs(x) >= 100000 ? "₹" + (x / 100000).toFixed(2).replace(/\.?0+$/, "") + " " + t("lakh") : inr(x));
  const n0 = (x) => Math.round(x).toLocaleString("en-IN");
  const esc = (s) => String(s).replace(/[&<>"]/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" }[c]));

  async function api(path, opts) {
    if (!API) throw new Error(t("The app is not connected to its server yet."));
    const res = await fetch(API + path, opts);
    let body = {};
    try { body = await res.json(); } catch (_) { /* empty body */ }
    if (!res.ok) throw new Error(body.error ? t(body.error) : t("Server error ({status}). Please try again.", { status: res.status }));
    return body;
  }

  // ------------------------------------------------------------------ tabs
  const TABS = ["plan", "subsidy", "watch", "pool", "impact"], VIEWS = TABS.concat("report");
  const tabFromHash = () => (VIEWS.includes(location.hash.slice(1)) ? location.hash.slice(1) : "plan");
  function showTab(name) {
    VIEWS.forEach((x) => { $("view-" + x).hidden = x !== name; });
    TABS.forEach((x) => $("tab-" + x).setAttribute("aria-selected", String(x === name || (name === "report" && x === "watch"))));
    if (name === "plan" && map) setTimeout(() => map.invalidateSize(), 50);
    if (name === "impact") loadImpact();
    if (name === "subsidy") loadGuide();
    if (name === "report") { window.scrollTo(0, 0); loadReport(); }
  }
  TABS.forEach((x) => { $("tab-" + x).onclick = () => { location.hash = x; }; });
  window.addEventListener("hashchange", () => showTab(tabFromHash()));

  // ------------------------------------------------------------------ map
  let map = null, marker = null, roof = null, drawing = false, vertices = [];
  const loc = { lat: null, lon: null };

  function initMap() {
    if (typeof L === "undefined") { $("map").textContent = t("Map could not load. You can still type your roof area."); return; }
    map = L.map("map", { zoomControl: true }).setView(DELHI, 11);
    L.tileLayer("https://server.arcgisonline.com/ArcGIS/rest/services/World_Imagery/MapServer/tile/{z}/{y}/{x}", {
      maxZoom: 20, maxNativeZoom: 19, attribution: "Imagery © Esri, Maxar, Earthstar Geographics",
    }).addTo(map);
    L.tileLayer("https://server.arcgisonline.com/ArcGIS/rest/services/Reference/World_Boundaries_and_Places/MapServer/tile/{z}/{y}/{x}", {
      maxZoom: 20, maxNativeZoom: 19, opacity: 0.85,
    }).addTo(map);
    map.on("click", (e) => (drawing ? addVertex(e.latlng) : setLocation(e.latlng.lat, e.latlng.lng)));
    map.on("dblclick", () => { if (drawing) finishDrawing(); });
  }

  function setLocation(lat, lon, zoom) {
    loc.lat = lat; loc.lon = lon; loc.area = null;
    if ($("lat-in")) { $("lat-in").value = lat.toFixed(5); $("lon-in").value = lon.toFixed(5); }
    detectState(lat, lon, (key, name, area) => {
      if (loc.lat === lat && loc.lon === lon) loc.area = area;
      if (stateTouched) return;
      $("state").value = key;
      onStateChange(name);
    });
    if (!map) return;
    if (marker) marker.setLatLng([lat, lon]);
    else marker = L.circleMarker([lat, lon], { radius: 7, color: "#fff", weight: 2, fillColor: "#c98a00", fillOpacity: 1 }).addTo(map);
    if (zoom) map.setView([lat, lon], zoom);
    say($("map-hint"), "Home placed. Now draw the roof outline, or type the area below.");
  }

  function polygonAreaM2(pts) {
    if (pts.length < 3) return 0;
    const R = 6371008.8, rad = Math.PI / 180;
    const lat0 = (pts.reduce((s, p) => s + p.lat, 0) / pts.length) * rad;
    const xy = pts.map((p) => [R * p.lng * rad * Math.cos(lat0), R * p.lat * rad]);
    let a = 0;
    for (let i = 0; i < xy.length; i++) {
      const [x1, y1] = xy[i], [x2, y2] = xy[(i + 1) % xy.length];
      a += x1 * y2 - x2 * y1;
    }
    return Math.abs(a) / 2;
  }

  function addVertex(latlng) {
    vertices.push(latlng);
    if (roof) roof.setLatLngs(vertices);
    else roof = L.polygon(vertices, { color: "#f2c14e", weight: 2, fillColor: "#f2c14e", fillOpacity: 0.25 }).addTo(map);
    updateAreaFromRoof();
  }

  function updateAreaFromRoof() {
    const m2 = polygonAreaM2(vertices);
    if (m2 > 0) {
      const unit = $("area-unit").value;
      $("area").value = Math.round(unit === "sqft" ? m2 * SQFT_PER_M2 : m2);
      if (m2 > 3000) say($("map-hint"), "That outline is {m2} m², bigger than most homes. Zoom in to your own roof and draw again.", { m2: n0(m2) });
      else say($("map-hint"), "Roof outline: {m2} m² ({sqft} sq ft).", { m2: n0(m2), sqft: n0(m2 * SQFT_PER_M2) });
    }
  }

  const drawLabel = () => { $("draw-btn").textContent = t(drawing ? "Finish outline" : "Draw roof outline"); };
  function finishDrawing() {
    drawing = false;
    map.doubleClickZoom.enable();
    drawLabel();
    $("draw-btn").setAttribute("aria-pressed", "false");
    if (vertices.length >= 3) {
      const c = roof.getBounds().getCenter();
      setLocation(c.lat, c.lng);
      updateAreaFromRoof();
    }
  }

  $("draw-btn").onclick = () => {
    if (!map) return;
    if (drawing) { finishDrawing(); return; }
    drawing = true;
    vertices = [];
    if (roof) { map.removeLayer(roof); roof = null; }
    map.doubleClickZoom.disable();
    drawLabel();
    $("draw-btn").setAttribute("aria-pressed", "true");
    say($("map-hint"), "Click each corner of the roof. Double-click or press Finish when done.");
    if (map.getZoom() < 17) {
      map.setView(loc.lat !== null ? [loc.lat, loc.lon] : map.getCenter(), 19);
      say($("map-hint"), "Zoomed in. Find your roof, then click each of its corners. Double-click or press Finish when done.");
    }
  };
  $("clear-btn").onclick = () => {
    if (roof) { map.removeLayer(roof); roof = null; }
    vertices = []; drawing = false;
    if (map) map.doubleClickZoom.enable();
    drawLabel();
    $("draw-btn").setAttribute("aria-pressed", "false");
    say($("map-hint"), "Outline cleared.");
  };
  $("area-unit").onchange = () => {
    const v = parseFloat($("area").value);
    if (!v) return;
    $("area").value = Math.round($("area-unit").value === "sqft" ? v * SQFT_PER_M2 : v / SQFT_PER_M2);
  };

  // ------------------------------------------------------------------ search: a place, typed coordinates or a map link
  // Two free geocoders (OpenStreetMap's Nominatim, then Photon), up to 5 matches each; shorter versions of the query
  // are tried if the full address isn't found (house and block numbers often aren't on the map).
  function parseCoords(text) {
    const s = String(text || "").trim();
    const m = s.match(/@(-?\d{1,2}\.\d+),\s*(-?\d{1,3}\.\d+)/)
      || s.match(/[?&](?:q|query|ll|center|destination)=(-?\d{1,2}(?:\.\d+)?)(?:,|%2C)\s*(-?\d{1,3}(?:\.\d+)?)/i)
      || s.match(/^(-?\d{1,2}(?:\.\d+)?)\s*°?\s*[NS]?\s*[,;\s]\s*(-?\d{1,3}(?:\.\d+)?)\s*°?\s*[EW]?$/i);
    if (!m) return null;
    const lat = parseFloat(m[1]), lon = parseFloat(m[2]);
    return Math.abs(lat) <= 90 && Math.abs(lon) <= 180 ? { lat, lon } : null;
  }
  const inIndia = (p) => p.lat >= 6 && p.lat <= 37.5 && p.lon >= 68 && p.lon <= 97.5;
  const uniqJoin = (xs) => xs.filter((x, i, a) => x && a.indexOf(x) === i).join(", ");
  async function geoNominatim(q) {
    const res = await fetch("https://nominatim.openstreetmap.org/search?format=jsonv2&limit=5&countrycodes=in&q=" + encodeURIComponent(q),
      { headers: { "Accept-Language": "en" } });
    if (!res.ok) throw new Error("search " + res.status);
    return (await res.json()).map((h) => ({ lat: parseFloat(h.lat), lon: parseFloat(h.lon), label: h.display_name }));
  }
  async function geoPhoton(q) {
    const near = loc.lat !== null ? `&lat=${loc.lat}&lon=${loc.lon}` : "&lat=28.61&lon=77.21";
    const res = await fetch(`https://photon.komoot.io/api/?limit=5&bbox=68,6,97.5,37.5${near}&q=` + encodeURIComponent(q));
    if (!res.ok) throw new Error("search " + res.status);
    return ((await res.json()).features || []).filter((f) => String(f.properties.countrycode || "").toUpperCase() === "IN")
      .map((f) => { const p = f.properties;
        return { lat: f.geometry.coordinates[1], lon: f.geometry.coordinates[0],
                 label: uniqJoin([p.name, p.street, p.locality, p.district, p.city, p.county, p.state]) }; });
  }
  function hideResults() { const box = $("search-results"); box.hidden = true; box.innerHTML = ""; }
  function pickPlace(h) {
    setLocation(h.lat, h.lon, 17);
    say($("map-hint"), "Found: {place}. Click your exact roof, then draw its outline, or type the area below.",
      { place: String(h.label || "").split(",").slice(0, 3).join(",") });
  }
  function showResults(hits) {
    const box = $("search-results");
    box.innerHTML = `<div class="sr-head">${esc(t("Not the right place? Pick another match:"))}</div>` +
      hits.map((h, i) => `<button type="button" data-i="${i}">${esc(h.label)}</button>`).join("");
    box.querySelectorAll("button").forEach((b) => (b.onclick = () => { pickPlace(hits[+b.dataset.i]); hideResults(); }));
    box.hidden = false;
  }
  function goToCoords(lat, lon) {
    hideResults();
    if (!(Math.abs(lat) <= 90) || !(Math.abs(lon) <= 180)) {
      say($("map-hint"), "Latitude is between -90 and 90 and longitude between -180 and 180, for example 28.7041 and 77.1025.");
      return;
    }
    setLocation(lat, lon, 18);
    if (!inIndia({ lat, lon })) say($("map-hint"), "That point is outside India; SuryaWatch's rules cover Indian states. Check the numbers.");
  }
  async function search() {
    const q = $("search").value.trim();
    hideResults();
    if (!q) return;
    const c = parseCoords(q);
    if (c) { goToCoords(c.lat, c.lon); return; }
    say($("map-hint"), "Searching...");
    const parts = q.split(",").map((x) => x.trim()).filter(Boolean);
    // the full query, then without the house or block number, then just the area or city
    const tries = [q].concat(parts.slice(1).map((_, i) => parts.slice(i + 1).join(", ")))
      .filter((x, i, a) => x && a.indexOf(x) === i).slice(0, 3);
    let hits = [], errors = 0;
    search: for (const qq of tries) {
      for (const geo of [geoNominatim, geoPhoton]) {
        try { hits = await geo(qq); } catch (_) { errors++; hits = []; }
        if (hits.length) break search;
      }
    }
    if (!hits.length) {
      say($("map-hint"), errors >= tries.length * 2
        ? "Search is unavailable right now. Type the latitude and longitude below, or click your home on the map."
        : "No match. Try a nearby landmark or locality, or type the latitude and longitude below.");
      return;
    }
    pickPlace(hits[0]);
    if (hits.length > 1) showResults(hits.slice(1));
  }
  const coordGo = () => {
    const both = parseCoords($("lat-in").value);              // a pasted "28.70, 77.10" in the first box works too
    const lat = both ? both.lat : parseFloat(String($("lat-in").value).replace(",", "."));
    const lon = both ? both.lon : parseFloat(String($("lon-in").value).replace(",", "."));
    goToCoords(lat, lon);
  };
  $("coord-btn").onclick = coordGo;
  ["lat-in", "lon-in"].forEach((id) => $(id).addEventListener("keydown", (e) => { if (e.key === "Enter") { e.preventDefault(); coordGo(); } }));
  $("search-btn").onclick = search;
  $("search").addEventListener("keydown", (e) => { if (e.key === "Enter") { e.preventDefault(); search(); } });
  $("locate-btn").onclick = () => {
    if (!navigator.geolocation) return;
    say($("map-hint"), "Finding you...");
    navigator.geolocation.getCurrentPosition(
      (p) => setLocation(p.coords.latitude, p.coords.longitude, 19),
      () => { say($("map-hint"), "Location permission denied. Search or click the map instead."); },
      { enableHighAccuracy: true, timeout: 10000 });
  };

  // ------------------------------------------------------------------ state rules: picked from the map, explained in a card
  const STATE_KEYS = { "delhi": "delhi", "nct of delhi": "delhi", "national capital territory of delhi": "delhi",
    "uttar pradesh": "up", "haryana": "haryana", "punjab": "punjab" };
  let stateTouched = false;
  const stateTimers = {};
  // OpenStreetMap's reverse lookup gives the state's name for a point; unknown states become "other"
  const areaCache = {};
  function reverseLookup(lat, lon) {
    const k = `${lat.toFixed(4)},${lon.toFixed(4)}`;
    if (!areaCache[k]) {
      areaCache[k] = fetch(`https://nominatim.openstreetmap.org/reverse?format=jsonv2&zoom=14&lat=${lat}&lon=${lon}`,
        { headers: { "Accept-Language": "en" } }).then((r) => r.json()).then((j) => j.address || null)
        .catch(() => { delete areaCache[k]; return null; });
    }
    return areaCache[k];
  }
  // the district and locality the map gives, which name the electricity company (discoms.py)
  const areaOf = (a) => (a ? { district: a.state_district || a.county || a.city_district || "",
    place: uniqJoin([a.suburb, a.neighbourhood, a.quarter, a.city_district, a.city, a.town, a.village]) } : null);
  const within = (p, ms) => Promise.race([p, new Promise((r) => setTimeout(() => r(null), ms))]);
  function detectState(lat, lon, apply, slot = "plan") {
    clearTimeout(stateTimers[slot]);
    stateTimers[slot] = setTimeout(async () => {
      const a = await reverseLookup(lat, lon);
      if (!a) return;                       // offline or blocked: the person picks the state
      const name = a.state || a.region || "";
      if (a.country_code && a.country_code !== "in") return;
      if (name) apply(STATE_KEYS[name.toLowerCase()] || "other", name, areaOf(a));
    }, 500);
  }

  const stateCache = {};
  async function stateRules(key) {
    const k = `${key}|${LANG}`;
    if (!stateCache[k]) stateCache[k] = api(`/states/${key}?lang=${LANG}`).catch(() => { delete stateCache[k]; return null; });
    return stateCache[k];
  }

  // fromMap: the state's name as the map gave it (only when it was detected)
  let stateHintOn = false, lastFromMap = null;
  async function onStateChange(fromMap) {
    stateHintOn = true; lastFromMap = fromMap;
    const key = $("state").value;
    $("income-field").hidden = key !== "haryana";
    const hint = $("state-hint");
    const rules = await stateRules(key);
    if (key !== $("state").value) return;
    const lead = fromMap
      ? (key === "other" ? t("From the map: {state}.", { state: fromMap }) : t("From the map: {state}. Change it if it's wrong.", { state: rules ? rules.name : fromMap }))
      : "";
    hint.textContent = [lead, rules ? rules.subsidy : ""].filter(Boolean).join(" ");
  }
  $("state").addEventListener("change", () => { stateTouched = true; onStateChange(null); });

  function companyHtml(x, d) {
    const row = (label, html) => `<div class="company"><dt>${t(label)}</dt><dd>${html}</dd></div>`;
    if (!d) return x.discoms ? row("Electricity companies", esc(x.discoms)) : "";
    const others = d.others && d.others.length ? `<br><span class="src">${esc(t(d.name ? "Others in {state}: {list}" : "Companies in {state}: {list}",
      { state: x.name, list: d.others.join(", ") }))}</span>` : "";
    if (!d.name) return d.others && d.others.length ? row("Your electricity company", `${esc(d.note)}${others}`) : "";
    const site = d.site ? ` · <a href="${esc(d.site)}" target="_blank" rel="noopener">${esc(hostOf(d.site))}</a>` : "";
    return row("Your electricity company", `<b>${esc(d.name)}</b>${site}<br><span class="src">${esc(d.note)}</span>${others}`);
  }
  function rulesHtml(x, discom) {
    if (!x) return "";
    const row = (label, text) => (text ? `<div><dt>${t(label)}</dt><dd>${esc(text)}</dd></div>` : "");
    const laws = x.laws.map((l) => `<li><b>${esc(l.title)}.</b> ${esc(l.text)} <span class="src">${l.url
      ? `<a href="${esc(l.url)}" target="_blank" rel="noopener">${esc(l.source)}</a>` : esc(l.source)}</span></li>`).join("");
    const title = t("Rules in {state}", { state: x.name });
    return `<section class="rules" aria-label="${esc(title)}">
      <h3>${esc(title)}</h3>
      <dl>
        ${companyHtml(x, discom)}
        ${row("State subsidy", x.subsidy)}
        ${row("Free electricity", x.free)}
        ${row("Generation incentive", x.gbi)}
        ${row("Electricity rates", x.tariff)}
        ${row("Net metering", x.metering)}
        ${row("How to apply", x.apply)}
      </dl>
      <details><summary>${esc(t("Laws and schemes ({n})", { n: x.laws.length }))}</summary><ul class="laws">${laws}</ul></details>
      <p class="hint">${esc(t("Checked {date}. Rules change, so confirm with your electricity company before you pay. This is not legal advice.", { date: x.checked }))}</p>
    </section>`;
  }

  // ------------------------------------------------------------------ chart (hand-rolled SVG, single series)
  const tip = $("tip");
  function showTip(html, ev) {
    tip.innerHTML = html; tip.hidden = false;
    const x = Math.min(ev.clientX + 14, window.innerWidth - tip.offsetWidth - 8);
    tip.style.left = x + "px"; tip.style.top = (ev.clientY - tip.offsetHeight - 12) + "px";
  }
  const hideTip = () => { tip.hidden = true; };

  function niceStep(max, target) {
    const raw = max / target, pow = Math.pow(10, Math.floor(Math.log10(raw)));
    return [1, 2, 2.5, 5, 10].map((m) => m * pow).find((s) => raw <= s) || pow * 10;
  }

  function barChart(el, data, o) {
    const W = Math.round(Math.max(300, el.clientWidth || 560)), H = 230, ml = 40, mr = 8, mt = 26, mb = 28;
    const iw = W - ml - mr, ih = H - mt - mb;
    const peak = Math.max(...data.map((d) => d.value), o.ref || 0, 0.001);
    const step = niceStep(peak, 4), ymax = Math.ceil(peak / step) * step;
    const y = (v) => mt + ih - (v / ymax) * ih;
    const band = iw / data.length, bw = Math.min(24, band * 0.62);
    const every = o.labelEvery || (band < 30 ? 2 : 1);
    let svg = `<svg viewBox="0 0 ${W} ${H}" role="img" aria-label="${esc(o.title)}">`;
    for (let v = 0; v <= ymax + 1e-9; v += step) {
      svg += `<line class="gridline" x1="${ml}" x2="${W - mr}" y1="${y(v)}" y2="${y(v)}"/>`;
      svg += `<text class="axis-text" x="${ml - 8}" y="${y(v) + 4}" text-anchor="end">${o.fmtTick ? o.fmtTick(v) : n0(v)}</text>`;
    }
    data.forEach((d, i) => {
      const cx = ml + band * i + band / 2, x0 = cx - bw / 2, top = y(d.value), base = y(0);
      const h = base - top, r = Math.min(4, h / 2, bw / 2);
      if (h > 0.5) {
        svg += `<path class="bar" data-i="${i}" d="M${x0},${base} V${top + r} Q${x0},${top} ${x0 + r},${top} H${x0 + bw - r} Q${x0 + bw},${top} ${x0 + bw},${top + r} V${base} Z"/>`;
      }
      if (i % every === 0) {
        svg += `<text class="axis-text" x="${cx}" y="${H - 8}" text-anchor="middle">${esc(d.label)}</text>`;
      }
      svg += `<rect class="hit" data-i="${i}" x="${ml + band * i}" y="${mt}" width="${band}" height="${ih}"/>`;
    });
    if (o.ref) {
      svg += `<line class="ref" x1="${ml}" x2="${W - mr}" y1="${y(o.ref)}" y2="${y(o.ref)}"/>`;
      svg += `<text class="ref-text" x="${W - mr}" y="${y(o.ref) - 6}" text-anchor="end">${esc(o.refLabel)}</text>`;
    }
    svg += "</svg>";
    el.innerHTML = `<p class="chart-title">${esc(o.title)}</p>${o.sub ? `<p class="chart-sub">${esc(o.sub)}</p>` : ""}<div class="chart">${svg}</div>`;
    el.querySelectorAll(".hit").forEach((hit) => {
      const i = +hit.dataset.i, bar = el.querySelector(`.bar[data-i="${i}"]`);
      const move = (ev) => { showTip(o.tip(data[i]), ev); if (bar) bar.classList.add("hl"); };
      hit.addEventListener("mousemove", move);
      hit.addEventListener("click", move);
      hit.addEventListener("mouseleave", () => { hideTip(); if (bar) bar.classList.remove("hl"); });
    });
  }

  // ------------------------------------------------------------------ sharing (WhatsApp)
  const appLink = (q) => `${WEB}/${q || ""}`;
  function shareWhatsApp(text) {
    window.open("https://wa.me/?text=" + encodeURIComponent(text), "_blank", "noopener");
  }

  // ------------------------------------------------------------------ plan
  const PORTAL_STEPS = [
    "Register on pmsuryaghar.gov.in with your state, electricity company and consumer number.",
    "Log in with your consumer number and mobile number.",
    "Apply for rooftop solar using the online form.",
    "Wait for approval from your electricity company (DISCOM).",
    "Get the system installed by a registered vendor (vendor ratings are on the portal).",
    "Submit the plant details and apply for a net meter.",
    "The DISCOM installs the net meter, inspects, and issues a commissioning certificate.",
    "Submit your bank details and a cancelled cheque on the portal.",
    "Receive the central subsidy in your bank account (the scheme targets about 30 days).",
  ];

  const monthName = (i) => new Date(2026, i, 1).toLocaleDateString(LOCALE(), { month: "short" });

  // a dated notice about the central scheme (backend/scheme.py); the text comes in the right language
  const schemeHtml = (n) => (n ? `<div class="scheme-notice" role="note"><b>${esc(n.title)}</b><p>${esc(n.text)}</p>${n.no_subsidy ? `<p>${esc(n.no_subsidy.text)}</p>` : ""}
    <a href="${esc(n.url)}" target="_blank" rel="noopener">pmsuryaghar.gov.in</a></div>` : "");

  let lastPlan = null;
  function renderPlan(r) {
    lastPlan = r;
    const months = r.months.map((m, i) => ({ label: monthName(i), value: m.generation_kwh }));
    const subsidy = r.central_subsidy + r.state_subsidy;
    const payback = r.payback_years == null ? t("Over 25 years") : t("{n} years", { n: r.payback_years });
    const notes = r.notes.map((x) => `<p class="note">${esc(x)}</p>`).join("");
    $("plan-result").innerHTML = `
      <div class="hero">
        <div class="label">${t("Recommended system")}</div>
        <div class="big num">${r.system_kw} kW</div>
        <div class="sub">${esc(t(r.limited_by === "roof"
          ? "About {panels} panels of 550 W, making {units} units a year. Sized by your roof space."
          : "About {panels} panels of 550 W, making {units} units a year. Sized by your electricity use.",
          { panels: r.panels_approx, units: n0(r.yearly_generation_kwh) }))}</div>
      </div>
      <div class="stats">
        <div class="stat"><div class="label">${t("You pay after subsidy")}</div><div class="value num">${lakh(r.net_cost)}</div></div>
        <div class="stat"><div class="label">${t("Benefit per month")}</div><div class="value good num">${inr(r.monthly_benefit_avg)}</div></div>
        <div class="stat"><div class="label">${t("Pays back in")}</div><div class="value num">${payback}</div></div>
        <div class="stat"><div class="label">${t("25-year benefit")}</div><div class="value num">${lakh(r.lifetime_benefit_25y)}</div></div>
        <div class="stat"><div class="label">${t("CO₂ avoided")}</div><div class="value num">${t("{n} t/yr", { n: r.co2_tonnes_per_year })}</div></div>
        <div class="stat"><div class="label">${t("Subsidy total")}</div><div class="value good num">${lakh(subsidy)}</div></div>
      </div>
      ${schemeHtml(r.scheme)}
      ${notes}
      <table class="breakdown">
        <tr><td>${t("System cost ({kw} kW × {cost})", { kw: r.system_kw, cost: inr(r.inputs.cost_per_kw) })}</td><td>${inr(r.gross_cost)}</td></tr>
        <tr><td>${t("PM Surya Ghar subsidy")}</td><td class="minus">− ${inr(r.central_subsidy)}</td></tr>
        ${r.state_subsidy ? `<tr><td>${esc(t("{state} state subsidy", { state: r.state_name || "" }))}</td><td class="minus">− ${inr(r.state_subsidy)}</td></tr>` : ""}
        <tr class="total"><td>${t("You pay")}</td><td>${inr(r.net_cost)}</td></tr>
      </table>
      <div id="plan-chart"></div>
      ${rulesHtml(r.rules, r.discom)}
      <details><summary>${t("Where the yearly benefit comes from")}</summary><ul>
        <li>${t("Lower electricity bills: {rs} a year", { rs: inr(r.yearly_bill_saving) })}</li>
        ${r.yearly_gbi_first5 ? `<li>${t("Delhi generation incentive: {rs} a year for the first 5 years", { rs: inr(r.yearly_gbi_first5) })}</li>` : ""}
        <li>${esc(t("Sunlight data: {src} ({n} units per kW per year)", { src: t(r.sunlight_source), n: n0(r.yield_kwh_per_kwp) }))}</li>
      </ul></details>
      ${moneyHtml(r.money)}
      <details><summary>${t("Assumptions")}</summary><ul>${r.assumptions.map((a) => `<li>${esc(a)}</li>`).join("")}</ul></details>
      <div class="g-cta">
        <div><b>${esc(t("Get your subsidy: {rs} for this plan", { rs: inr(subsidy) }))}</b>
          <span>${esc(t("Every step of the paperwork for {state}, who does it, and the documents to keep ready.", { state: r.state_name || t("your state") }))}</span></div>
        <button type="button" id="plan-guide" class="btn small">${t("Open my subsidy checklist")}</button>
      </div>
      <div class="share-row">
        <button type="button" id="plan-watch" class="btn small">${t("We installed this: start watching it")}</button>
        <button type="button" id="plan-share" class="btn small ghost wa">${t("Share this plan on WhatsApp")}</button>
      </div>
      <p id="plan-watch-msg" class="hint" hidden></p>
      <div id="plan-ask"></div>`;
    $("plan-watch").onclick = async () => {
      const msg = $("plan-watch-msg");
      const yearly = r.yearly_bill_saving + r.yearly_gbi_first5;
      const unit = Math.min(30, Math.max(1, r.yearly_generation_kwh ? yearly / r.yearly_generation_kwh : 6));
      try {
        const s = await api("/systems", { method: "POST", headers: { "content-type": "application/json" }, body: JSON.stringify({
          name: t("Our rooftop"), lat: r.inputs.lat, lon: r.inputs.lon, kwp: r.system_kw, tilt: 20, facing: 180,
          unit_value: Math.round(unit * 10) / 10, promise_kwh_year: r.yearly_generation_kwh,
          promise_source: "plan", plan_id: r.plan_id }) });
        safeSet(STORE_KEY, s.system_id);
        location.hash = "watch";
        await openSystem(s.system_id);
      } catch (ex) { say(msg, ex.message); msg.hidden = false; }
    };
    $("plan-guide").onclick = () => openGuideFor({ state: r.inputs.state, kw: r.system_kw, units: r.inputs.monthly_units,
      income: (lastPlanBody && lastPlanBody.income) || "" });
    $("plan-share").onclick = () => shareWhatsApp([
      t("SuryaWatch solar plan"),
      t("{kw} kW rooftop system (about {panels} panels), {units} units a year", { kw: r.system_kw, panels: r.panels_approx, units: n0(r.yearly_generation_kwh) }),
      t("Cost after subsidy: {cost} (subsidy {subsidy})", { cost: inr(r.net_cost), subsidy: inr(r.central_subsidy + r.state_subsidy) }),
      t("Benefit: about {rs} a month", { rs: inr(r.monthly_benefit_avg) }) + "; " +
        (r.payback_years == null ? t("payback over 25 years") : t("pays back in {n} years", { n: r.payback_years })),
      ...(r.scheme ? [`${r.scheme.title}: ${r.scheme.text}`] : []),
      t("Plan your own roof: {link}", { link: appLink("#plan") }),
    ].join("\n"));
    helperBox($("plan-ask"), "plan", () => ({ system_kw: r.system_kw, yearly_units: r.yearly_generation_kwh, net_cost: r.net_cost,
      central_subsidy: r.central_subsidy, state_subsidy: r.state_subsidy, monthly_benefit: r.monthly_benefit_avg,
      payback_years: r.payback_years, monthly_units: r.inputs.monthly_units, state: r.inputs.state, roof_m2: r.inputs.roof_area_m2,
      limited_by: r.limited_by, notes: r.notes }));
    barChart($("plan-chart"), months, {
      title: t("Units your panels make each month"),
      sub: t("Dashed line: your monthly use"),
      ref: r.inputs.monthly_units, refLabel: t("Your use: {n} units", { n: n0(r.inputs.monthly_units) }),
      tip: (d) => `<b>${esc(d.label)}</b><br>${t("{n} units made", { n: n0(d.value) })}<br>${t("{n} units used", { n: n0(r.inputs.monthly_units) })}`,
    });
  }

  // read units, DISCOM and sanctioned load from a bill photo (Amazon Bedrock; the photo is not stored)
  $("bill-file").onchange = async (e) => {
    const file = (e.target.files || [])[0];
    e.target.value = "";
    if (!file) return;
    const msg = $("bill-msg");
    say(msg, "Reading your bill...");
    try {
      const r = await api("/bill", { method: "POST", headers: { "content-type": "application/json" },
        body: JSON.stringify({ image_base64: await shrink(file) }) });
      if (!r.ai_available) { say(msg, r.message); return; }
      const units = r.average_monthly_units || r.monthly_units;
      if (units) {
        document.querySelector('input[name="usage-kind"][value="units"]').checked = true;
        $("usage").value = Math.round(units);
      }
      if (r.state) { $("state").value = r.state; stateTouched = true; onStateChange(null); }
      if (r.sanctioned_load_kw) $("sload").value = r.sanctioned_load_kw;
      const parts = [];
      if (r.monthly_units) parts.push(t("{n} units a month on this bill", { n: n0(r.monthly_units) }));
      if (r.average_monthly_units) parts.push(t("{m}-month average {n} units (used above)", { m: r.history.length, n: n0(r.average_monthly_units) }));
      if (r.discom) parts.push(r.discom);
      if (r.sanctioned_load_kw) parts.push(t("sanctioned load {n} kW", { n: r.sanctioned_load_kw }));
      if (units) say(msg, "Read from your bill ({conf} confidence): {parts}. Please check the numbers.", { conf: t(r.confidence || "medium"), parts: parts.join(" · ") });
      else say(msg, "Could not find the units on this bill. Please type them in.");
      if (units && r.notes) msg.textContent += " " + r.notes;
    } catch (ex) {
      say(msg, ex.name === "InvalidStateError" ? "This photo format can't be opened. Please use a JPG." : ex.message);
    }
  };

  $("plan-form").addEventListener("submit", async (e) => {
    e.preventDefault();
    const err = $("plan-error");
    err.hidden = true;
    const areaRaw = parseFloat($("area").value);
    const usage = parseFloat($("usage").value);
    const kind = document.querySelector('input[name="usage-kind"]:checked').value;
    const problems = [];
    if (loc.lat === null) problems.push(t("place your home on the map"));
    if (!(areaRaw > 0)) problems.push(t("enter the roof area"));
    if (!(usage > 0)) problems.push(t(kind === "units" ? "enter your monthly units" : "enter your monthly bill"));
    if (problems.length) { say(err, "Please {list}.", { list: problems.join(", ") }); err.hidden = false; return; }
    const m2 = $("area-unit").value === "sqft" ? areaRaw / SQFT_PER_M2 : areaRaw;
    const body = {
      lat: loc.lat, lon: loc.lon, roof_area_m2: m2,
      usable_fraction: (parseFloat($("usable").value) || 70) / 100,
      state: $("state").value, cost_per_kw: parseFloat($("cost").value) || 60000,
      income: $("state").value === "haryana" ? ($("income").value || null) : null,
      sanctioned_load_kw: parseFloat($("sload").value) || null,
    };
    body[kind === "units" ? "monthly_units" : "monthly_bill"] = usage;
    const btn = $("plan-btn");
    btn.disabled = true; btn.textContent = t("Working out your plan...");
    const area = loc.area || areaOf(await within(reverseLookup(loc.lat, loc.lon), 3000));
    if (area) Object.assign(body, area);
    try {
      await runPlan(body);
      if (window.innerWidth < 900) $("plan-result").scrollIntoView({ behavior: "smooth" });
    } catch (ex) {
      say(err, ex.message); err.hidden = false;
    } finally {
      btn.disabled = false; btn.textContent = t("Plan my solar");
    }
  });
  // upkeep, a new inverter, a loan and a cautious case (backend/finance.py)
  function moneyHtml(m) {
    if (!m) return "";
    const a = m.assumptions, yrs = (y) => (y == null ? t("Over 25 years") : t("{n} years", { n: y }));
    const row = (label, get) => `<tr><td>${t(label)}</td><td class="num">${get(m.expected)}</td><td class="num">${get(m.cautious)}</td></tr>`;
    return `<details id="plan-money"><summary>${t("Full costs over 25 years, and paying with a loan")}</summary>
      <div class="table-wrap"><table class="rtable"><thead><tr><th></th><th>${t("Expected")}</th><th>${esc(t("If it saves {n}% less", { n: a.cautious_pct }))}</th></tr></thead><tbody>
        ${row("Pays back in, with upkeep", (c) => yrs(c.payback_years))}
        ${row("Net gain over 25 years", (c) => inr(c.net_gain_25y))}
        ${row("Worth in today's money", (c) => inr(c.value_today))}
        ${row("Return a year", (c) => (c.yearly_return_pct == null ? "–" : `${c.yearly_return_pct}%`))}
      </tbody></table></div>
      ${m.loan ? `<p>${esc(t("With a loan of {loan} for {n} years at {rate}%, the EMI is {emi} a month, and {interest} interest in all.",
        { loan: inr(m.loan.amount), n: a.loan_years, rate: a.loan_rate_pct, emi: inr(m.loan.emi), interest: inr(m.loan.interest) }))}</p>` : ""}
      <p class="hint">${esc(t("Assumes {upkeep} a year for upkeep, a new inverter for {inverter} in year {year}, {rate}% a year as the value of money, and electricity prices that stay the same. Loan rates were checked in December 2026 and change. Ask your vendor and bank for real figures.",
        { upkeep: inr(a.upkeep_year), inverter: inr(a.inverter), year: a.inverter_year, rate: a.discount_pct }))}</p></details>`;
  }

  let lastPlanBody = null;
  async function runPlan(body) {
    const r = await api("/plan", { method: "POST", headers: { "content-type": "application/json" }, body: JSON.stringify({ ...body, lang: LANG }) });
    lastPlanBody = body;
    renderPlan(r);
  }

  // ------------------------------------------------------------------ subsidy: the paperwork checklist
  // Steps come from the server (paperwork.py) for the chosen state; ticks are kept on this phone only.
  const GUIDE_KEY = "suryawatch.subsidy";
  let guideData = null;
  const guideStore = () => { try { return JSON.parse(localStorage.getItem(GUIDE_KEY) || "{}") || {}; } catch (_) { return {}; } };
  const guideKeep = (o) => { try { localStorage.setItem(GUIDE_KEY, JSON.stringify(o)); } catch (_) { /* private mode */ } };
  const WHO_CLS = { you: "who-you", vendor: "who-vendor", discom: "who-discom", govt: "who-govt" };

  function guideForm() {
    return { state: $("g-state").value, kw: $("g-kw").value, units: $("g-units").value,
             income: $("g-state").value === "haryana" ? $("g-income").value : "" };
  }
  function openGuideFor(o) {
    $("g-state").value = ["delhi", "up", "haryana", "punjab"].includes(o.state) ? o.state : "other";
    $("g-kw").value = o.kw || ""; $("g-units").value = o.units ? Math.round(o.units) : ""; $("g-income").value = o.income || "";
    if (location.hash === "#subsidy") loadGuide(); else location.hash = "subsidy";
  }
  async function loadGuide() {
    const f = guideForm();
    $("g-income-field").hidden = f.state !== "haryana";
    guideKeep({ ...guideStore(), form: f });
    const q = new URLSearchParams({ state: f.state, lang: LANG });
    if (parseFloat(f.kw) > 0) q.set("kw", f.kw);
    if (parseFloat(f.units) > 0) q.set("units", f.units);
    if (f.income) q.set("income", f.income);
    const box = $("guide-body");
    if (!guideData) box.innerHTML = `<p class="hint">${t("Loading...")}</p>`;
    try {
      guideData = await api("/paperwork?" + q.toString());
      renderGuide(guideData);
    } catch (ex) { box.innerHTML = `<p class="error">${esc(ex.message)}</p>`; }
  }
  function ticks(kind, state) { return new Set(((guideStore()[kind] || {})[state]) || []); }
  function setTick(kind, state, id, on) {
    const o = guideStore(); o[kind] = o[kind] || {};
    const set = new Set(o[kind][state] || []);
    if (on) set.add(id); else set.delete(id);
    o[kind][state] = [...set]; guideKeep(o);
  }
  const hostOf = (u) => { try { return new URL(u).host.replace(/^www\./, ""); } catch (_) { return u; } };

  function renderGuide(g) {
    const done = ticks("done", g.state), have = ticks("docs", g.state);
    const todo = g.steps.filter((s) => !s.skip);
    const n = todo.filter((s) => done.has(s.id)).length;
    const next = todo.find((s) => !done.has(s.id));
    const co = lastPlan && lastPlan.discom && lastPlan.discom.name && lastPlan.inputs.state === g.state
      ? `<p class="hint g-company">${esc(t("Your electricity company: {name}", { name: lastPlan.discom.name }))} · ${esc(lastPlan.discom.note)}</p>` : "";
    const money = g.money ? `${co}<div class="g-money">
        <div class="label">${esc(t("Subsidy for a {kw} kW system in {state}", { kw: g.money.kw, state: g.state_name }))}</div>
        <div class="big num">${inr(g.money.total)}</div>
        <div class="sub">${esc(t("PM Surya Ghar {c}", { c: inr(g.money.central) }))}${g.money.state ? " + " + esc(t("{state} {s}", { state: g.state_name, s: inr(g.money.state) })) : ""}</div>
      </div>` : "";
    const routes = g.routes.map((r) => `<div class="g-route${r.fits ? "" : " muted"}">
        <h3>${esc(r.title)}</h3><p>${esc(r.text)}</p>
        ${r.link ? `<a href="${esc(r.link)}" target="_blank" rel="noopener">${esc(hostOf(r.link))}</a>` : ""}
        ${r.tab ? `<a href="#${esc(r.tab)}">${esc(t("Open the {tab} tab", { tab: t(r.tab === "pool" ? "Pool" : "Watch") }))}</a>` : ""}
      </div>`).join("");
    let k = 0;
    const steps = g.steps.map((s) => {
      const num = s.skip ? "–" : ++k;
      const isNext = next && s.id === next.id;
      return `<li class="g-step${done.has(s.id) ? " done" : ""}${isNext ? " next" : ""}${s.skip ? " skip" : ""}">
        <label class="g-check">${s.skip ? "" : `<input type="checkbox" data-step="${esc(s.id)}"${done.has(s.id) ? " checked" : ""} aria-label="${esc(t("Done: {step}", { step: s.title }))}">`}
          <span class="g-num">${num}</span></label>
        <div class="g-body">
          <div class="g-head"><b>${esc(s.title)}</b>
            <span class="g-who ${WHO_CLS[s.who] || ""}">${esc(s.who_label)}</span>
            ${s.time ? `<span class="g-time">${esc(t("about {time}", { time: s.time }))}</span>` : ""}
            ${isNext ? `<span class="g-next">${t("Next")}</span>` : ""}</div>
          <p>${esc(s.text)}</p>
          ${s.docs.length ? `<p class="g-docs-line">${esc(t("Keep ready: {docs}", { docs: s.docs.join("; ") }))}</p>` : ""}
          ${s.link ? `<a class="g-link" href="${esc(s.link)}" target="_blank" rel="noopener">${esc(t("Open {site}", { site: hostOf(s.link) }))}</a>` : ""}
          ${s.tab ? `<a class="g-link" href="#${esc(s.tab)}">${esc(t("Open the {tab} tab", { tab: t("Watch") }))}</a>` : ""}
        </div></li>`;
    }).join("");
    const docs = g.documents.map((d) => `<li><label><input type="checkbox" data-doc="${esc(d.id)}"${have.has(d.id) ? " checked" : ""}>
        <span><b>${esc(d.title)}</b><br><span class="hint">${esc(d.why)}</span></span></label></li>`).join("");
    $("guide-body").innerHTML = `
      ${schemeHtml(g.scheme)}
      ${money}
      ${g.state_note ? `<p class="note">${esc(g.state_note)}</p>` : ""}
      <h2 class="g-h g-routes-h">${t("Ways to go solar")}</h2>
      <div class="g-routes">${routes}</div>
      <div class="card g-card">
        <div class="g-progress-row">
          <h2 class="g-h">${esc(t("Your steps in {state}", { state: g.state_name }))}</h2>
          <span class="g-count">${esc(t("{n} of {total} done", { n, total: todo.length }))}</span>
        </div>
        <div class="g-bar" role="progressbar" aria-valuemin="0" aria-valuemax="${todo.length}" aria-valuenow="${n}"><span style="width:${todo.length ? Math.round((n / todo.length) * 100) : 0}%"></span></div>
        ${next ? "" : `<p class="note">${t("All done. Your subsidy should be on its way: keep the commissioning certificate safe.")}</p>`}
        <ol class="g-steps">${steps}</ol>
      </div>
      <div class="g-two">
        <div class="card g-card"><h2 class="g-h">${t("Documents to keep ready")}</h2><ul class="g-doclist">${docs}</ul></div>
        <div class="card g-card"><h2 class="g-h">${t("Why applications get stuck")}</h2><ul class="g-pit">${g.pitfalls.map((p) => `<li>${esc(p)}</li>`).join("")}</ul>
          <p class="g-help">${esc(g.help)}</p></div>
      </div>
      <div class="share-row no-print">
        <button type="button" id="g-print" class="btn small">${t("Print this checklist")}</button>
        <button type="button" id="g-wa" class="btn small ghost wa">${t("Share on WhatsApp")}</button>
        <button type="button" id="g-reset" class="btn small ghost">${t("Clear my ticks")}</button>
      </div>
      <details class="g-src"><summary>${esc(t("Sources (checked {date})", { date: g.checked }))}</summary><ul>${g.sources.map((x) =>
        `<li><a href="${esc(x.url)}" target="_blank" rel="noopener">${esc(x.title)}</a></li>`).join("")}</ul></details>
      <p class="hint">${t("Rules change, so confirm each step with your electricity company. This is not legal advice.")}</p>`;
    $("guide-body").querySelectorAll("input[data-step]").forEach((c) => (c.onchange = () => {
      setTick("done", g.state, c.dataset.step, c.checked); renderGuide(g); }));
    $("guide-body").querySelectorAll("input[data-doc]").forEach((c) => (c.onchange = () => setTick("docs", g.state, c.dataset.doc, c.checked)));
    $("g-print").onclick = () => window.print();
    $("g-reset").onclick = () => { const o = guideStore(); ["done", "docs"].forEach((kd) => { if (o[kd]) delete o[kd][g.state]; }); guideKeep(o); renderGuide(g); };
    $("g-wa").onclick = () => shareWhatsApp([
      t("SuryaWatch: my solar subsidy checklist ({state})", { state: g.state_name }),
      ...(g.money ? [t("Subsidy for {kw} kW: {rs}", { kw: g.money.kw, rs: inr(g.money.total) })] : []),
      ...todo.map((s, i) => `${done.has(s.id) ? "✓" : "☐"} ${i + 1}. ${s.title} (${s.who_label})`),
      t("Make your own: {link}", { link: appLink("#subsidy") }),
    ].join("\n"));
  }
  function initGuide() {
    const f = guideStore().form;
    if (f) { $("g-state").value = f.state || "delhi"; $("g-kw").value = f.kw || ""; $("g-units").value = f.units || ""; $("g-income").value = f.income || ""; }
    ["g-state", "g-income"].forEach((id) => $(id).addEventListener("change", loadGuide));
    ["g-kw", "g-units"].forEach((id) => $(id).addEventListener("change", loadGuide));
    $("g-form").addEventListener("submit", (e) => { e.preventDefault(); loadGuide(); });
  }

  // ------------------------------------------------------------------ watch mode
  const STORE_KEY = "suryawatch.system";
  const safeGet = (k) => { try { return localStorage.getItem(k); } catch (_) { return null; } };
  const safeSet = (k, v) => { try { v == null ? localStorage.removeItem(k) : localStorage.setItem(k, v); } catch (_) { /* private mode */ } };
  const pad = (n) => String(n).padStart(2, "0");
  const localStamp = (d) => `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())}T${pad(d.getHours())}:${pad(d.getMinutes())}`;
  const todayStr = () => localStamp(new Date()).slice(0, 10);
  const clock = (ts) => { const h = +ts.slice(11, 13), m = ts.slice(14, 16); return `${h % 12 || 12}:${m} ${h < 12 ? "AM" : "PM"}`; };
  const pct = (x) => (x == null ? "–" : Math.round(x * 100) + "%");
  const hourLabel = (h) => (h === 12 ? "12 PM" : h < 12 ? `${h} AM` : `${h - 12} PM`);

  let sys = null;          // current system meta
  let sysReady = null;     // the first openSystem() call, so the report view can wait for it
  let viewDate = todayStr();
  let review = [];         // readings waiting to be saved

  const STATUS = {        // labels go through t() when shown
    healthy: { label: "Working well", cls: "good", icon: "M5 12l4 4 10-10" },
    smog: { label: "Smog day", cls: "warn", icon: "M3 9h13M5 13h15M3 17h11" },
    dust: { label: "Clean panels", cls: "serious", icon: "M12 3v12M7 10l5 5 5-5M5 20h14" },
    fault: { label: "Possible fault", cls: "critical", icon: "M12 4v9M12 17v.5" },
    check: { label: "Check system", cls: "warn", icon: "M12 4v9M12 17v.5" },
    no_data: { label: "No reading yet", cls: "none", icon: "M5 12h14" },
    too_early: { label: "Too early", cls: "none", icon: "M12 6v6l4 2" },
    area: { label: "Area-wide dip", cls: "warn", icon: "M3 20v-8l4-3 4 3v8M13 20v-6l4-3 4 3v6M2 20h20" },
  };

  // ---- setup
  function parseLoc(text) {
    const m = String(text).match(/(-?\d+(?:\.\d+)?)\s*[, ]\s*(-?\d+(?:\.\d+)?)/);
    return m ? { lat: parseFloat(m[1]), lon: parseFloat(m[2]) } : null;
  }
  $("s-from-plan").onclick = () => {
    if (loc.lat === null) { say($("s-error"), "Place your home on the Plan tab's map first."); $("s-error").hidden = false; return; }
    $("s-loc").value = `${loc.lat.toFixed(5)}, ${loc.lon.toFixed(5)}`;
  };
  $("s-my").onclick = () => navigator.geolocation && navigator.geolocation.getCurrentPosition(
    (p) => { $("s-loc").value = `${p.coords.latitude.toFixed(5)}, ${p.coords.longitude.toFixed(5)}`; },
    () => { say($("s-error"), "Location permission denied. Paste the numbers instead."); $("s-error").hidden = false; });

  $("s-save").onclick = async () => {
    const err = $("s-error");
    err.hidden = true;
    const where = parseLoc($("s-loc").value);
    const kwp = parseFloat($("s-kwp").value);
    if (!where) { say(err, "Enter the location as two numbers, like 28.7041, 77.1025."); err.hidden = false; return; }
    if (!(kwp > 0)) { say(err, "Enter the system size in kW (it is on the inverter label or the installer's bill)."); err.hidden = false; return; }
    const btn = $("s-save");
    btn.disabled = true;
    try {
      const r = await api("/systems", { method: "POST", headers: { "content-type": "application/json" }, body: JSON.stringify({
        name: $("s-name").value, lat: where.lat, lon: where.lon, kwp, tilt: $("s-tilt").value, facing: $("s-facing").value,
        unit_value: $("s-unit").value, promise_kwh_year: $("s-promise").value || null }) });
      safeSet(STORE_KEY, r.system_id);
      await openSystem(r.system_id);
    } catch (ex) { say(err, ex.message); err.hidden = false; } finally { btn.disabled = false; }
  };

  $("s-open").onclick = () => {
    const raw = $("s-open-id").value.trim();
    const m = raw.match(/system=([a-z0-9]+)/i) || raw.match(/^([a-z0-9]{6,20})$/i);
    if (!m) { say($("s-error"), "Paste the full link or the 10-character system ID."); $("s-error").hidden = false; return; }
    $("s-error").hidden = true;
    safeSet(STORE_KEY, m[1].toLowerCase());
    openSystem(m[1].toLowerCase());
  };

  // ---- dashboard
  async function openSystem(id) {
    try {
      sys = await api("/systems/" + encodeURIComponent(id));
    } catch (ex) {
      safeSet(STORE_KEY, null);
      $("w-setup").hidden = false; $("w-dash").hidden = true;
      say($("s-error"), ex.message); $("s-error").hidden = false;
      return;
    }
    $("w-setup").hidden = true; $("w-dash").hidden = false;
    renderHead();
    $("d-date").max = todayStr();
    loadOutlook();
    loadDust();
    await loadDay(viewDate);
  }

  const FACING = { 180: "south", 135: "south-east", 225: "south-west", 90: "east", 270: "west", 0: "north" };
  const sysName = (s) => (s.name === "Our rooftop" ? t(s.name) : s.name);
  function renderHead() {
    $("d-name").textContent = sysName(sys);
    const facing = FACING[Math.round(sys.facing)];
    $("d-meta").textContent = t("{kw} kW · panels face {facing}, {tilt}° tilt · {lat}, {lon}", {
      kw: sys.kwp, facing: facing ? t(facing) : `${sys.facing}°`, tilt: sys.tilt, lat: sys.lat.toFixed(3), lon: sys.lon.toFixed(3) });
  }

  async function loadDay(date) {
    viewDate = date;
    $("d-date").value = date;
    $("d-next").disabled = date >= todayStr();
    $("d-verdict").innerHTML = `<p class="hint">${t("Checking the sunlight and air for this day...")}</p>`;
    try {
      const d = await api(`/systems/${sys.system_id}/day?date=${date}&lang=${LANG}`);
      renderVerdict(d);
      renderCharts(d);
      renderReadings(d);
      refreshSummary();
    } catch (ex) {
      $("d-verdict").innerHTML = `<p class="error">${esc(ex.message)}</p>`;
    }
  }

  function renderVerdict(d) {
    const v = d.verdict, st = STATUS[v.code] || STATUS.no_data;
    const badge = `<span class="badge ${st.cls}"><svg viewBox="0 0 24 24" aria-hidden="true"><path d="${st.icon}"/></svg>${t(st.label)}</span>`;
    let stats = "";
    if (v.actual_kwh != null) {
      // shares of what the sunlight allowed: performance + generation shortfall = 100%,
      // and the shortfall splits into the haze and the rest (this roof's panels)
      // whole percentages chosen so they add up exactly after rounding
      const early = v.performance == null;             // too early to judge: no percentages yet
      const perfPct = Math.round(Math.min(1, v.performance || 0) * 100), shortPct = 100 - perfPct;
      const panelShare = v.panel_share != null ? v.panel_share : Math.max(0, 1 - (v.performance || 0) - (v.haze_loss || 0));
      const panelPct = Math.min(shortPct, Math.round(panelShare * 100)), hazePct = shortPct - panelPct;
      const split = v.code === "area" ? t("all from the sky: haze and the area-wide dip")
        : shortPct === 0 ? "" : t("haze {h} · your panels {p}", { h: hazePct + "%", p: panelPct + "%" });
      const sub = (x) => (x ? `<div class="stat-sub">${esc(x)}</div>` : "");
      stats = `<div class="stats">
        <div class="stat"><div class="label">${t(v.final ? "Made" : "Made so far")}</div><div class="value num">${v.actual_kwh} kWh</div></div>
        <div class="stat"><div class="label">${t("Sunlight allowed")}</div><div class="value num">${v.expected_kwh} kWh</div></div>
        <div class="stat"><div class="label">${t("Performance")}</div><div class="value num">${early ? "–" : perfPct + "%"}</div>${sub(v.performance > 1.005 ? t("made a little more than the estimate") : "")}</div>
        <div class="stat"><div class="label">${t("Generation shortfall")}</div><div class="value num">${early ? "–" : shortPct + "%"}</div>${sub(early ? "" : split)}</div>
        <div class="stat"><div class="label">${t("Lost per week")}</div><div class="value num">${v.code === "area" || early ? "–" : inr(v.rupees_lost_per_week || 0)}</div>${sub(v.code === "area" || early ? "" : t("from your panels' share"))}</div>
        <div class="stat"><div class="label">${t(d.is_today ? "Air today" : "Air that day")}</div><div class="value num">${v.pm25 != null ? `PM2.5 ${Math.round(v.pm25)}` : "–"}</div>${sub(v.aod != null ? t("aerosol depth {aod}", { aod: v.aod }) : "")}</div>
      </div>`;
    }
    const total = d.curve.length ? d.curve[d.curve.length - 1].expected_cum_kwh : null;
    const air = v.pm25 != null && v.actual_kwh == null ? t("Air: PM2.5 {pm} µg/m³, aerosol depth {aod}.", { pm: Math.round(v.pm25), aod: v.aod }) : "";
    const sky = v.sky && v.sky.sky_factor != null ? " " + t("Sunlight {n}% of a clear day.", { n: Math.round(v.sky.sky_factor * 100) }) : "";
    const should = t(d.is_today ? "Today a {kw} kW system here should make about {kwh} kWh in total." : "That day a {kw} kW system here should make about {kwh} kWh in total.",
      { kw: sys.kwp, kwh: "\u0000" }).split("\u0000");
    $("d-verdict").innerHTML = `
      ${badge}
      <h3 class="verdict-title">${esc(v.title)}</h3>
      <p>${esc(v.message)}</p>
      ${stats}
      <p class="hint">${esc(should[0])}<b>${total != null ? total.toFixed(1) : "–"}</b>${esc(should[1] || "")}${esc(sky)} ${esc(air)}</p>
      ${neighbourBlock(d.neighbours)}
      <div class="share-row"><button type="button" id="v-share" class="btn small ghost wa">${t("Share on WhatsApp")}</button></div>
      <div id="watch-ask"></div>`;
    if ($("nb-invite")) $("nb-invite").onclick = () => shareWhatsApp(t("I check my rooftop solar with SuryaWatch. It tells me whether a low day is smog, dust or a fault. Add your roof so we can compare our neighbourhood: {link}", { link: appLink("#watch") }));
    $("v-share").onclick = () => {
      const nice = niceDate(d.date, { weekday: "short", day: "numeric", month: "short" });
      const lines = [`SuryaWatch: ${sys.name}, ${nice}`, v.title, v.message];
      if (v.actual_kwh != null) lines.push(t("Made {made} kWh; the sunlight allowed about {kwh} kWh.", { made: v.actual_kwh, kwh: v.expected_kwh }));
      lines.push(appLink(`?system=${sys.system_id}&date=${d.date}#watch`));
      shareWhatsApp(lines.join("\n"));
    };
    helperBox($("watch-ask"), "watch", () => ({ date: d.date, system_kw: sys.kwp, result: v.title, explanation: v.message,
      made_kwh: v.actual_kwh, sunlight_allowed_kwh: v.expected_kwh, haze_loss: v.haze_loss, generation_shortfall: v.shortfall, shortfall_from_panels: v.panel_share,
      rupees_lost_per_week: v.rupees_lost_per_week, pm25: v.pm25, aerosol_optical_depth: v.aod }));
  }

  // ---- neighbourhood check: a count and a middle value from rooftops nearby, never one roof's figure
  const NB_TEXT = {
    area_wide: "Rooftops nearby were low too ({n} roofs within {km} km, middle value {median}). This dip is probably the sky (smog, dust or cloud), not your panels.",
    only_you: "Rooftops nearby did fine ({n} roofs within {km} km, middle value {median}) but yours did not. That points to your own panels: dust, new shade or a fault.",
    you_ok_area_low: "Your roof did better than its neighbours ({n} roofs within {km} km, middle value {median}).",
    all_ok: "Your roof did about as well as its neighbours ({n} roofs within {km} km, middle value {median}).",
    area_low: "Rooftops nearby were low on this day ({n} roofs within {km} km, middle value {median}).",
    area_ok: "Rooftops nearby did well on this day ({n} roofs within {km} km, middle value {median}).",
  };
  const HOUSES = "M3 20v-8l4-3 4 3v8M13 20v-6l4-3 4 3v6M2 20h20";
  function neighbourBlock(nb) {
    if (!nb) return "";
    const km = nb.radius_km;
    let text;
    if (nb.code === "too_few") {
      text = nb.nearby
        ? t("{n} SuryaWatch rooftop(s) within {km} km, but not enough evening readings from them for this day yet.", { n: nb.nearby, km })
        : t("No other SuryaWatch rooftops within {km} km yet. Invite your neighbours so you can compare.", { km });
    } else {
      text = t(NB_TEXT[nb.code] || NB_TEXT.all_ok, { n: nb.reporting, km, median: pct(nb.median) });
    }
    const cls = nb.code === "area_wide" ? " area" : nb.code === "only_you" ? " you" : "";
    return `<div class="nb-box${cls}">
      <div class="nb-head"><svg viewBox="0 0 24 24" aria-hidden="true"><path d="${HOUSES}"/></svg>${t("Neighbourhood check")}</div>
      <p>${esc(text)}</p>
      ${nb.code === "too_few" ? `<button type="button" id="nb-invite" class="btn small ghost wa">${t("Invite neighbours on WhatsApp")}</button>` : ""}
      <p class="nb-privacy">${t("Only a count and a middle value are shared, never names, places or one roof's figure.")}</p></div>`;
  }

  // two-series chart: expected line (with wash) + measured dots, one y-axis
  function lineDotChart(el, o) {
    const W = Math.round(Math.max(300, el.clientWidth || 560)), H = 220, ml = 44, mr = 10, mt = 14, mb = 28;
    const iw = W - ml - mr, ih = H - mt - mb, x0 = 5, x1 = 20;
    const peak = Math.max(0.1, ...o.expected.map((p) => p.y), ...o.actual.map((p) => p.y));
    const step = niceStep(peak, 4), ymax = Math.ceil(peak / step) * step;
    const X = (h) => ml + ((h - x0) / (x1 - x0)) * iw, Y = (v) => mt + ih - (v / ymax) * ih;
    let svg = `<svg viewBox="0 0 ${W} ${H}" role="img" aria-label="${esc(o.title)}">`;
    for (let v = 0; v <= ymax + 1e-9; v += step) {
      svg += `<line class="gridline" x1="${ml}" x2="${W - mr}" y1="${Y(v)}" y2="${Y(v)}"/><text class="axis-text" x="${ml - 8}" y="${Y(v) + 4}" text-anchor="end">${o.fmt(v)}</text>`;
    }
    for (let h = 6; h <= 20; h += 2) svg += `<text class="axis-text" x="${X(h)}" y="${H - 8}" text-anchor="middle">${hourLabel(h)}</text>`;
    const pts = o.expected.filter((p) => p.x >= x0 && p.x <= x1);
    if (pts.length > 1) {
      const line = pts.map((p, i) => `${i ? "L" : "M"}${X(p.x).toFixed(1)},${Y(p.y).toFixed(1)}`).join(" ");
      svg += `<path class="wash" d="${line} L${X(pts[pts.length - 1].x)},${Y(0)} L${X(pts[0].x)},${Y(0)} Z"/><path class="exp-line" d="${line}"/>`;
    }
    o.actual.forEach((p, i) => { svg += `<circle class="dot" data-i="${i}" cx="${X(p.x)}" cy="${Y(p.y)}" r="5"/>`; });
    svg += `<line class="cross" x1="0" x2="0" y1="${mt}" y2="${mt + ih}" visibility="hidden"/><rect class="hit" x="${ml}" y="${mt}" width="${iw}" height="${ih}"/></svg>`;
    el.innerHTML = `<p class="chart-title">${esc(o.title)}</p>
      <div class="legend"><span><i class="key-line"></i>${esc(o.expectedLabel)}</span><span><i class="key-dot"></i>${esc(o.actualLabel)}</span></div>
      <div class="chart">${svg}</div>`;
    const svgEl = el.querySelector("svg"), cross = el.querySelector(".cross"), hit = el.querySelector(".hit");
    const expAt = (h) => {
      for (let i = 1; i < pts.length; i++) if (pts[i].x >= h) { const a = pts[i - 1], b = pts[i]; return a.y + ((h - a.x) / (b.x - a.x)) * (b.y - a.y); }
      return null;
    };
    hit.addEventListener("mousemove", (ev) => {
      const r = svgEl.getBoundingClientRect(), px = ((ev.clientX - r.left) / r.width) * W;
      const h = x0 + ((px - ml) / iw) * (x1 - x0);
      cross.setAttribute("x1", px); cross.setAttribute("x2", px); cross.setAttribute("visibility", "visible");
      const near = o.actual.map((p, i) => ({ p, i, d: Math.abs(p.x - h) })).sort((a, b) => a.d - b.d)[0];
      const e = expAt(h);
      let html = `<b>${clock(localStamp(new Date(2000, 0, 1, Math.floor(h), Math.round((h % 1) * 60))))}</b>`;
      if (e != null) html += `<br>${esc(o.expectedLabel)}: ${o.fmt(e)} ${o.unit}`;
      if (near && near.d < 0.35) html += `<br>${esc(t("{what} at {time}", { what: o.actualLabel, time: clock(near.p.t) }))}: ${o.fmt(near.p.y)} ${o.unit}`;
      showTip(html, ev);
    });
    hit.addEventListener("mouseleave", () => { hideTip(); cross.setAttribute("visibility", "hidden"); });
  }

  function renderCharts(d) {
    const hrs = (t) => +t.slice(11, 13) + +t.slice(14, 16) / 60;
    const energy = d.readings.filter((r) => r.e_today_kwh != null).map((r) => ({ x: hrs(r.time), y: r.e_today_kwh, t: r.time }));
    const power = d.readings.filter((r) => r.power_kw != null).map((r) => ({ x: hrs(r.time), y: r.power_kw, t: r.time }));
    $("d-charts").innerHTML = '<div id="c-energy"></div><div id="c-power" style="margin-top:18px"></div>';
    lineDotChart($("c-energy"), {
      title: t("Energy made so far in the day (kWh)"), unit: "kWh", fmt: (v) => v.toFixed(1),
      expectedLabel: t("What the sunlight allowed"), actualLabel: t("Your E-Today readings"),
      expected: [{ x: 5, y: 0 }].concat(d.curve.map((c) => ({ x: hrs(c.time) || 24, y: c.expected_cum_kwh }))), actual: energy,
    });
    if (power.length) {
      lineDotChart($("c-power"), {
        title: t("Power at each reading (kW)"), unit: "kW", fmt: (v) => v.toFixed(2),
        expectedLabel: t("Expected power"), actualLabel: t("Your power readings"),
        expected: d.curve.map((c) => ({ x: hrs(c.time) - 0.5, y: c.expected_kw })), actual: power,
      });
    } else {
      $("c-power").innerHTML = `<p class="hint">${t('Add a photo of the "power now" screen to compare power through the day.')}</p>`;
    }
  }

  function renderReadings(d) {
    const box = $("d-readings");
    if (!d.readings.length) {
      box.innerHTML = `<p class="hint">${t("No readings for this day yet.")}</p>`;
    } else {
      const val = (x, u) => (x == null ? "–" : `${x} ${u}`);
      box.innerHTML = `<div class="table-wrap"><table class="rtable"><thead><tr><th>${t("Time")}</th><th>${t("Power")}</th><th>${t("Today")}</th><th>${t("Total")}</th><th>${t("State")}</th><th>${t("From")}</th><th></th></tr></thead><tbody>
        ${d.readings.map((r) => `<tr><td>${clock(r.time)}</td><td class="num">${val(r.power_kw, "kW")}</td><td class="num">${val(r.e_today_kwh, "kWh")}</td>
          <td class="num">${val(r.e_total_kwh, "kWh")}</td><td>${esc(r.state || "–")}</td><td>${t(r.source === "photo" ? "Photo" : "Typed")}</td>
          <td><button type="button" class="link-btn" data-del="${esc(r.time)}" aria-label="${esc(t("Delete reading at {time}", { time: clock(r.time) }))}">${t("Remove")}</button></td></tr>`).join("")}
      </tbody></table></div>`;
      box.querySelectorAll("[data-del]").forEach((b) => (b.onclick = async () => {
        await api(`/systems/${sys.system_id}/readings/delete`, { method: "POST", headers: { "content-type": "application/json" }, body: JSON.stringify({ time: b.dataset.del }) });
        loadDay(viewDate);
      }));
    }
    $("cut-error").hidden = true;
    $("cut-list").innerHTML = (d.power_cuts || []).map((c) => `<p class="hint">${esc(t("Power cut from {time}, {n} h", { time: clock(c.time), n: c.hours }))}
      <button type="button" class="link-btn" data-cut="${esc(c.time)}">${t("Remove")}</button></p>`).join("");
    $("cut-list").querySelectorAll("[data-cut]").forEach((b) => (b.onclick = () => saveCut(b.dataset.cut, 0)));
    const cleaned = d.events.filter((e) => e.type === "cleaned").map((e) => e.time);
    const last = cleaned[cleaned.length - 1];
    say($("d-events"), last ? "Last cleaned: {date} at {time}" : "", last && { date: niceDate(last, { day: "numeric", month: "short" }), time: clock(last) });
  }

  // ---- adding readings (photos are read by Amazon Bedrock on the server)
  async function exifTime(file) {
    try {
      const v = new DataView(await file.slice(0, 196608).arrayBuffer());
      if (v.getUint16(0) !== 0xffd8) return null;
      let off = 2;
      while (off < v.byteLength - 10) {
        const marker = v.getUint16(off), size = v.getUint16(off + 2);
        if (marker === 0xffe1 && v.getUint32(off + 4) === 0x45786966) {
          const tiff = off + 10, le = v.getUint16(tiff) === 0x4949;
          const u16 = (o) => v.getUint16(o, le), u32 = (o) => v.getUint32(o, le);
          const str = (o, n) => { let s = ""; for (let i = 0; i < n - 1; i++) s += String.fromCharCode(v.getUint8(o + i)); return s; };
          const ifd = (start) => { const t = {}, n = u16(start); for (let i = 0; i < n; i++) { const e = start + 2 + i * 12; t[u16(e)] = { count: u32(e + 4), at: e + 8 }; } return t; };
          const ifd0 = ifd(tiff + u32(tiff + 4));
          let dt = null;
          if (ifd0[0x8769]) { const sub = ifd(tiff + u32(ifd0[0x8769].at)); const t = sub[0x9003] || sub[0x9004]; if (t) dt = str(tiff + u32(t.at), t.count); }
          if (!dt && ifd0[0x0132]) dt = str(tiff + u32(ifd0[0x0132].at), ifd0[0x0132].count);
          const m = dt && dt.match(/(\d{4}):(\d{2}):(\d{2}) (\d{2}):(\d{2})/);
          return m ? `${m[1]}-${m[2]}-${m[3]}T${m[4]}:${m[5]}` : null;
        }
        if ((marker & 0xff00) !== 0xff00) break;
        off += 2 + size;
      }
    } catch (_) { /* unreadable EXIF: fall back */ }
    return null;
  }

  async function shrink(file) {
    const bmp = await createImageBitmap(file);
    const k = Math.min(1, 1600 / Math.max(bmp.width, bmp.height));
    const c = document.createElement("canvas");
    c.width = Math.round(bmp.width * k); c.height = Math.round(bmp.height * k);
    c.getContext("2d").drawImage(bmp, 0, 0, c.width, c.height);
    return c.toDataURL("image/jpeg", 0.85);
  }

  function renderReview() {
    const box = $("r-review");
    $("r-save").hidden = !review.length;
    $("r-save").textContent = review.length === 1 ? t("Save 1 reading") : t("Save {n} readings", { n: review.length });
    const note = (r) => (r.note || []).map((p) => (Array.isArray(p) ? t(p[0], p[1]) : t(p))).join(" ");
    box.innerHTML = review.map((r, i) => `
      <div class="rrow" data-i="${i}">
        ${r.thumb ? `<img src="${r.thumb}" alt="${esc(t("Inverter photo {n}", { n: i + 1 }))}">` : `<div class="nothumb">${t("Typed")}</div>`}
        <div class="rfields">
          <label>${t("Time")}<input type="datetime-local" data-k="time" value="${esc(r.time || "")}"></label>
          <label>${t("Power now (kW)")}<input type="number" step="0.01" min="0" data-k="power_kw" value="${r.power_kw ?? ""}" inputmode="decimal"></label>
          <label>${t("Today (kWh)")}<input type="number" step="0.1" min="0" data-k="e_today_kwh" value="${r.e_today_kwh ?? ""}" inputmode="decimal"></label>
          <label>${t("Total (kWh)")}<input type="number" step="1" min="0" data-k="e_total_kwh" value="${r.e_total_kwh ?? ""}" inputmode="decimal"></label>
          <label>${t("Inverter state")}<input type="text" maxlength="40" data-k="state" value="${esc(r.state ?? "")}" placeholder="Normal"></label>
          <p class="rnote ${r.status === "error" ? "error" : ""}">${esc(note(r))}</p>
        </div>
        <button type="button" class="link-btn" data-drop="${i}">${t("Discard")}</button>
      </div>`).join("");
    box.querySelectorAll("input[data-k]").forEach((inp) => (inp.oninput = () => {
      const i = +inp.closest(".rrow").dataset.i, k = inp.dataset.k;
      review[i][k] = k === "time" || k === "state" ? (inp.value || null) : inp.value === "" ? null : parseFloat(inp.value);
    }));
    box.querySelectorAll("[data-drop]").forEach((b) => (b.onclick = () => { review.splice(+b.dataset.drop, 1); renderReview(); }));
  }

  $("r-manual").onclick = () => {
    const time = viewDate === todayStr() ? localStamp(new Date()) : `${viewDate}T18:30`;
    review.push({ time, source: "manual", note: ["Type the numbers shown on the display."] });
    renderReview();
  };

  async function handleFiles(e) {
    const files = Array.from(e.target.files || []);
    e.target.value = "";
    $("r-error").hidden = true;
    for (const file of files) {
      const row = { source: "photo", note: ["Reading the display..."], status: "busy" };
      review.push(row);
      renderReview();
      try {
        const [time, dataUrl] = await Promise.all([exifTime(file), shrink(file)]);
        row.thumb = dataUrl;
        row.time = time || localStamp(new Date(file.lastModified || Date.now()));
        const timeNote = time ? [] : ["Photo time not found (WhatsApp copies lose it), so check the time."];
        renderReview();
        const r = await api(`/systems/${sys.system_id}/photo`, { method: "POST", headers: { "content-type": "application/json" }, body: JSON.stringify({ image_base64: dataUrl }) });
        row.photo_key = r.photo_key;
        if (r.ai_available) {
          Object.assign(row, { power_kw: r.power_kw, e_today_kwh: r.e_today_kwh, e_total_kwh: r.e_total_kwh, state: r.state });
          row.note = [["Read by AI ({conf} confidence). Check the numbers before saving.", { conf: t(r.confidence || "medium") }]]
            .concat(r.notes ? [r.notes] : [], timeNote);
        } else {
          row.note = [r.message || "AI reading is not available here. Type the numbers."].concat(timeNote);
        }
        row.status = "ok";
      } catch (ex) {
        row.status = "error";
        row.note = [ex.message.includes("decode") || ex.name === "InvalidStateError"
          ? "This photo format can't be opened. Use JPG (set the phone camera to 'Most compatible')."
          : ex.message];
      }
      renderReview();
    }
  }
  $("r-files").onchange = handleFiles;
  $("r-camera").onchange = handleFiles;

  $("r-save").onclick = async () => {
    const err = $("r-error");
    err.hidden = true;
    const items = review.map((r) => ({ time: r.time, power_kw: r.power_kw ?? null, e_today_kwh: r.e_today_kwh ?? null,
      e_total_kwh: r.e_total_kwh ?? null, state: r.state || null, source: r.source, photo_key: r.photo_key }));
    const bad = items.find((r) => !/^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}$/.test(r.time || "") || (r.power_kw == null && r.e_today_kwh == null && r.e_total_kwh == null && !r.state));
    if (bad) { say(err, "Every reading needs a time and at least one value."); err.hidden = false; return; }
    $("r-save").disabled = true;
    try {
      await api(`/systems/${sys.system_id}/readings`, { method: "POST", headers: { "content-type": "application/json" }, body: JSON.stringify({ readings: items }) });
      const day = items.map((r) => r.time.slice(0, 10)).sort().pop();
      review = []; renderReview();
      await loadDay(day);
      loadDust();
    } catch (ex) { say(err, ex.message); err.hidden = false; } finally { $("r-save").disabled = false; }
  };

  $("d-cleaned").onclick = async () => {
    const time = viewDate === todayStr() ? localStamp(new Date()) : `${viewDate}T08:00`;
    await api(`/systems/${sys.system_id}/events`, { method: "POST", headers: { "content-type": "application/json" }, body: JSON.stringify({ type: "cleaned", time }) });
    loadDay(viewDate);
    loadDust();
  };

  async function saveCut(time, hours) {        // 0 hours removes it
    try {
      await api(`/systems/${sys.system_id}/events`, { method: "POST", headers: { "content-type": "application/json" }, body: JSON.stringify({ type: "power_cut", time, hours }) });
      loadDay(viewDate);
    } catch (ex) { say($("cut-error"), ex.message); $("cut-error").hidden = false; }
  }
  $("cut-add").onclick = () => { if ($("cut-time").value) saveCut(`${viewDate}T${$("cut-time").value}`, +$("cut-hours").value); };

  const shiftDay = (n) => { const d = new Date(viewDate + "T12:00"); d.setDate(d.getDate() + n); return localStamp(d).slice(0, 10); };
  $("d-prev").onclick = () => loadDay(shiftDay(-1));
  $("d-next").onclick = () => { if (viewDate < todayStr()) loadDay(shiftDay(1)); };
  $("d-date").onchange = () => { if ($("d-date").value) loadDay($("d-date").value); };
  $("d-share").onclick = async () => {
    const link = appLink(`?system=${sys.system_id}#watch`);
    try { await navigator.clipboard.writeText(link); $("d-share").textContent = t("Link copied"); } catch (_) { prompt(t("Copy this link"), link); }
    setTimeout(() => { $("d-share").textContent = t("Copy link"); }, 2000);
  };
  $("d-switch").onclick = () => { safeSet(STORE_KEY, null); sys = null; $("w-dash").hidden = true; $("w-setup").hidden = false; };

  // ------------------------------------------------------------------ "Ask Surya about this" boxes (English or Hindi)
  const CHIPS = {
    plan: { en: ["What documents do I need?", "What is my next paperwork step?", "How does net metering work?"],
            hi: ["कौन से कागज़ चाहिए?", "कागज़ी कार्रवाई का अगला कदम क्या है?", "नेट मीटरिंग क्या है?"] },
    watch: { en: ["Why is my output low today?", "How do I clean panels safely?", "What does this result mean?"],
             hi: ["आज बिजली कम क्यों बनी?", "पैनल सुरक्षित तरीके से कैसे साफ़ करें?", "इस नतीजे का मतलब क्या है?"] },
  };
  function helperBox(el, kind) {         // "Ask Surya about this": questions that open Surya with this page's context
    el.innerHTML = `<div class="ask">
      <div class="ask-head"><h3>${t(kind === "plan" ? "Ask Surya about this plan" : "Ask Surya about this day")}</h3>
        <button type="button" class="btn small ghost ask-open">${t("Open Surya")}</button></div>
      <div class="chips">${CHIPS[kind][LANG].map((q) => `<button type="button" class="chip">${esc(q)}</button>`).join("")}</div></div>`;
    el.querySelectorAll(".chip").forEach((c) => (c.onclick = () => openSurya(c.textContent)));
    el.querySelector(".ask-open").onclick = () => openSurya();
  }
  // ------------------------------------------------------------------ history heatmap (sequential green) + cleaning effect
  const HEAT = [
    { max: 0.7, color: "#d5eadb", label: "under 70%" },
    { max: 0.8, color: "#a6d1b3", label: "70–80%" },
    { max: 0.9, color: "#6db488", label: "80–90%" },
    { max: 1.0, color: "#3a8b5c", label: "90–100%" },
    { max: Infinity, color: "#1f5c39", label: "100%+" },
  ];
  const heatColor = (p) => HEAT.find((h) => p < h.max).color;
  const DOW = ["Mon", "", "Wed", "", "Fri", "", "Sun"];      // through t() when drawn

  function renderHistory(summary) {
    const byDate = {};
    (summary.verdicts || []).forEach((v) => { byDate[v.date] = v; });
    const today = new Date(todayStr() + "T12:00");
    const start = new Date(today); start.setDate(start.getDate() - 34);
    start.setDate(start.getDate() - ((start.getDay() + 6) % 7));        // back to Monday
    let cells = "";
    for (let d = new Date(start); d <= today || (d.getDay() + 6) % 7 !== 0; d.setDate(d.getDate() + 1)) {
      const key = localStamp(d).slice(0, 10);
      if (d > today) { cells += '<span class="cell future"></span>'; continue; }
      const v = byDate[key];
      const nice = d.toLocaleDateString(LOCALE(), { weekday: "short", day: "numeric", month: "short" });
      if (!v || v.performance_after_haze == null) {
        const none = `${nice}: ${t("no reading")}`;
        cells += `<button type="button" class="cell empty${key === viewDate ? " sel" : ""}" data-day="${key}" data-tip="${esc(none)}" aria-label="${esc(none)}"></button>`;
      } else {
        const label = t((STATUS[v.code] || STATUS.no_data).label);
        const tipText = `${nice}: ${t("{pct} of possible output", { pct: pct(v.performance_after_haze) })} · ${label}${v.final ? "" : " " + t("(part day)")}`;
        cells += `<button type="button" class="cell${v.code === "fault" ? " fault" : ""}${key === viewDate ? " sel" : ""}" style="background:${heatColor(v.performance_after_haze)}" data-day="${key}" data-tip="${esc(tipText)}" aria-label="${esc(tipText)}"></button>`;
      }
    }
    $("d-heat").innerHTML = `<div class="heat-wrap"><div class="heat-days">${DOW.map((d) => `<span>${d ? t(d) : ""}</span>`).join("")}</div><div class="heat">${cells}</div></div>
      <div class="heat-legend">${HEAT.map((h) => `<span><i style="background:${h.color}"></i>${t(h.label)}</span>`).join("")}<span><i style="box-shadow:inset 0 0 0 1px #c9cfc5"></i>${t("no reading")}</span></div>`;
    $("d-heat").querySelectorAll(".cell[data-day]").forEach((c) => {
      c.onmousemove = (ev) => showTip(esc(c.dataset.tip), ev);
      c.onmouseleave = hideTip;
      c.onclick = () => { hideTip(); loadDay(c.dataset.day); };
    });

    const c = summary.cleaning;
    const box = $("d-clean");
    if (!c) { box.innerHTML = `<p class="hint">${t('After you clean the panels, press "We cleaned the panels today" below. SuryaWatch will compare the days before and after.')}</p>`; return; }
    const when = t("{date} at {time}", { date: niceDate(c.cleaned_at, { day: "numeric", month: "short" }), time: clock(c.cleaned_at) });
    if (!c.ready) {
      box.innerHTML = `<div class="clean-box"><b>${esc(t("Cleaned on {when}.", { when }))}</b><p class="hint" style="margin-top:4px">${t("Waiting for full days of readings: {before} before and {after} after the cleaning so far. Add the evening reading on each day.", { before: c.days_before, after: c.days_after })}</p></div>`;
      return;
    }
    const w = (x) => Math.max(4, Math.min(100, x * 100));
    box.innerHTML = `<div class="clean-box">
      <div>${esc(t("Cleaning on {when} changed output by", { when }))}</div>
      <div class="big2 num">${c.gain_pct > 0 ? "+" : ""}${c.gain_pct}%</div>
      <div class="hint" style="margin-top:0">${t("about {kwh} kWh a day, worth {rs} a week", { kwh: c.kwh_per_day, rs: inr(c.rupees_per_week) })}</div>
      <div class="clean-bars">
        <span>${t("Before")}</span><div class="track"><div class="fill before" style="width:${w(c.before)}%"></div></div><span class="num">${pct(c.before)}</span>
        <span>${t("After")}</span><div class="track"><div class="fill" style="width:${w(c.after)}%"></div></div><span class="num">${pct(c.after)}</span>
      </div>
      <p class="hint">${t("Share of possible output after allowing for haze. Average of {before} day(s) before and {after} after.", { before: c.days_before, after: c.days_after })}</p></div>`;
  }

  const OUTLOOK = {
    clear: { label: "Clear sky", cls: "good", icon: "M12 5v2M12 17v2M5 12h2M17 12h2M7.8 7.8l1.4 1.4M14.8 14.8l1.4 1.4M7.8 16.2l1.4-1.4M14.8 9.2l1.4-1.4M12 9.5a2.5 2.5 0 1 0 0 5a2.5 2.5 0 1 0 0-5" },
    haze: { label: "Hazy", cls: "warn", icon: "M3 9h13M5 13h15M3 17h11" },
    smog_heavy: { label: "Heavy smog", cls: "serious", icon: "M3 8h16M5 12h15M3 16h16M6 20h10" },
    cloudy: { label: "Cloudy", cls: "none", icon: "M7 17h10a3.5 3.5 0 0 0 0-7a5 5 0 0 0-9.6 1.4A3 3 0 0 0 7 17z" },
    rain: { label: "Rain", cls: "none", icon: "M7 14h10a3.5 3.5 0 0 0 0-7a5 5 0 0 0-9.6 1.4A3 3 0 0 0 7 14zM9 17l-1 3M13 17l-1 3M17 17l-1 3" },
  };

  async function loadOutlook() {
    const box = $("d-outlook");
    try {
      const o = await api(`/systems/${sys.system_id}/outlook?lang=${LANG}`);
      box.hidden = false;
      box.innerHTML = `<h2>${t("Next two days")}</h2><p class="hint">${t("From the sunlight, cloud, rain and air-quality forecast for this roof.")}</p>
        <div class="outlook">${o.days.map((d, i) => {
          const st = OUTLOOK[d.code] || OUTLOOK.clear;
          const nice = niceDate(d.date, { weekday: "long", day: "numeric", month: "short" });
          const facts = [];
          if (d.sky_factor != null) facts.push(t("sunlight {n}% of a clear day", { n: Math.round(d.sky_factor * 100) }));
          if (d.haze_loss >= 0.02) facts.push(t("haze about {n}%", { n: Math.round(d.haze_loss * 100) }));
          if (d.pm25 != null) facts.push(`PM2.5 ${Math.round(d.pm25)}`);
          if ((d.rain_mm || 0) >= 0.5) facts.push(t("rain {mm} mm", { mm: Math.round(d.rain_mm) }) + (d.rain_prob_pct != null ? " " + t("({n}% chance)", { n: d.rain_prob_pct }) : ""));
          return `<div class="day">
            <div class="day-name">${t(i === 0 ? "Tomorrow" : "Day after")} · ${esc(nice)}</div>
            <span class="badge ${st.cls}"><svg viewBox="0 0 24 24" aria-hidden="true"><path d="${st.icon}"/></svg>${t(st.label)}</span>
            <div class="day-kwh num">${d.likely_kwh} kWh</div>
            <div class="hint" style="margin-top:0">${t("expected from your {kw} kW system", { kw: sys.kwp })}</div>
            <p class="day-msg"><b>${esc(d.title)}${LANG === "hi" ? "।" : "."}</b> ${esc(d.message)}</p>
            <p class="hint">${esc(facts.join(" · "))}</p></div>`;
        }).join("")}</div>`;
    } catch (ex) {
      box.hidden = false;
      box.innerHTML = `<h2>${t("Next two days")}</h2><p class="hint">${esc(t("The forecast is not available right now ({why}).", { why: ex.message }))}</p>`;
    }
  }

  // ---- dust build-up and the best day to clean
  let dustData = null;
  const CAL_ICON = "M5 7h14v12H5zM5 11h14M9 4v4M15 4v4";
  const DUST_ADVICE = {
    clean_now: { cls: "serious", icon: STATUS.dust.icon, title: "Clean today or tomorrow morning",
                 msg: "Dust now costs more than a cleaning. Clean early in the morning or in the evening with plain water and a soft cloth." },
    clean_on: { cls: "good", icon: CAL_ICON, title: "Best day to clean: {date}", msg: "Until then, dust costs you less than a cleaning would." },
    wait_rain: { cls: "none", icon: OUTLOOK.rain.icon, title: "Wait for the rain on {date}",
                 msg: "About {mm} mm of rain is forecast. It will wash the panels for free, so save the water and the cost." },
    no_buildup: { cls: "good", icon: STATUS.healthy.icon, title: "No dust build-up seen yet",
                  msg: "Your panels are keeping their output between washes. Keep adding evening readings." },
    unknown_wash: { cls: "none", icon: CAL_ICON, title: "When were the panels last washed?",
                    msg: "Press \"We cleaned the panels today\" after the next cleaning to start the count. Rain is counted by itself." },
  };

  async function loadDust() {
    if (!sys) return;
    const box = $("d-dust");
    try {
      dustData = await api(`/systems/${sys.system_id}/dust`);
      renderDust(dustData);
    } catch (ex) {
      box.hidden = false;
      box.innerHTML = `<h2>${t("Dust and the best day to clean")}</h2><p class="hint">${esc(ex.message)}</p>`;
    }
  }

  function renderDust(d) {
    const box = $("d-dust"), a = d.advice, adv = DUST_ADVICE[a.code] || DUST_ADVICE.unknown_wash;
    const dayName = (x) => niceDate(x, { weekday: "long", day: "numeric", month: "short" });
    const vars = { date: a.date ? dayName(a.date) : "", mm: a.rain_mm };
    const stat = (label, value, sub) => `<div class="stat"><div class="label">${t(label)}</div><div class="value num">${value}</div>${sub ? `<div class="stat-sub">${esc(sub)}</div>` : ""}</div>`;
    const rateSub = d.rate_source === "learned"
      ? t(d.learned.confidence === "good" ? "learned from {n} days on your roof" : "rough estimate from {n} days on your roof", { n: d.learned.n })
      : t("typical value, until {n} more evening readings", { n: Math.max(1, d.points_needed) });
    const last = d.last_wash;
    box.hidden = false;
    box.innerHTML = `
      <h2>${t("Dust and the best day to clean")}</h2>
      <div class="dust-advice">
        <span class="badge ${adv.cls}"><svg viewBox="0 0 24 24" aria-hidden="true"><path d="${adv.icon}"/></svg>${esc(t(adv.title, vars))}</span>
        <p>${esc(t(adv.msg, vars))}${a.code === "wait_rain" && a.rain_prob != null ? " " + esc(t("({n}% chance)", { n: a.rain_prob })) : ""}</p>
      </div>
      <div class="stats four">
        ${stat("Dust build-up", t("{n}% a day", { n: (d.rate * 100).toFixed(1) }), rateSub)}
        ${stat("Since the last wash", d.days_since != null ? t("{n} days", { n: d.days_since }) : "–",
          last ? t(last.kind === "rain" ? "rain, from {date}" : "cleaned, from {date}", { date: niceDate(last.date, { day: "numeric", month: "short" }) }) : t("not known yet"))}
        ${stat("Dust is costing you", d.rupees_day_now != null ? t("{rs} a day", { rs: inr(d.rupees_day_now) }) : "–",
          d.loss_now != null ? t("about {pct} of output", { pct: pct(d.loss_now) }) : "")}
        ${stat("Clean about every", d.best_interval_days ? t("{n} days", { n: d.best_interval_days }) : "–",
          t("when one cleaning costs {rs}", { rs: inr(d.clean_cost) }))}
      </div>
      <div id="dust-chart"></div>
      <div class="dust-cost">
        <label class="field" for="dust-cost">${t("Cost of one cleaning (₹)")}</label>
        <div class="search-row">
          <input id="dust-cost" type="number" min="0" max="5000" step="10" inputmode="numeric" value="${Math.round(d.clean_cost)}">
          <button type="button" id="dust-save" class="btn ghost">${t("Save")}</button>
        </div>
        <p class="hint" id="dust-msg">${t("A paid cleaner, or your own water and time. SuryaWatch weighs this against what dust costs you.")}</p>
      </div>
      <p class="hint">${esc(d.rate_source === "learned"
        ? t("Learned from {n} evening readings in {k} clean spell(s). A cleaning, or a day with 2 mm of rain or more, counts as a wash.", { n: d.learned.n, k: d.learned.spells })
        : t("Typical rate: 0.4% of output lost a day, measured on an IIT Bombay rooftop in the dry season. SuryaWatch switches to your roof's own rate once it has enough evening readings after a wash."))}</p>`;
    dustChart($("dust-chart"), d);
    $("dust-save").onclick = async () => {
      try {
        await api(`/systems/${sys.system_id}/settings`, { method: "POST", headers: { "content-type": "application/json" },
          body: JSON.stringify({ clean_cost: $("dust-cost").value }) });
        await loadDust();
        say($("dust-msg"), "Saved.");
      } catch (ex) { say($("dust-msg"), ex.message); }
    };
  }

  // performance after haze against days since a wash: your readings (dots) and the fitted dust trend (line)
  function dustChart(el, d) {
    if (!d.points.length || !d.line) { el.innerHTML = ""; return; }
    const W = Math.round(Math.max(300, el.clientWidth || 560)), H = 210, ml = 44, mr = 12, mt = 12, mb = 32;
    const iw = W - ml - mr, ih = H - mt - mb;
    const xmax = Math.max(7, d.line.x_max, ...d.points.map((p) => p.x)) + 1;     // a day of room on the right
    const lineY = (x) => d.line.y0 - d.line.rate * x;
    const ys = d.points.map((p) => p.y).concat(lineY(0), lineY(xmax));
    const lo = Math.max(0, Math.floor((Math.min(...ys) - 0.03) * 20) / 20), hi = Math.ceil((Math.max(...ys) + 0.02) * 20) / 20;
    const X = (x) => ml + (x / xmax) * iw, Y = (v) => mt + ih - ((v - lo) / (hi - lo)) * ih;
    const step = niceStep((hi - lo) * 100, 4) / 100;
    let svg = `<svg viewBox="0 0 ${W} ${H}" role="img" aria-label="${esc(t("Output after haze against days since a wash"))}">`;
    for (let v = Math.ceil(lo / step) * step; v <= hi + 1e-9; v += step) {
      svg += `<line class="gridline" x1="${ml}" x2="${W - mr}" y1="${Y(v)}" y2="${Y(v)}"/><text class="axis-text" x="${ml - 8}" y="${Y(v) + 4}" text-anchor="end">${Math.round(v * 100)}%</text>`;
    }
    const xs = niceStep(xmax, 6);
    for (let x = 0; x <= xmax + 1e-9; x += xs) svg += `<text class="axis-text" x="${X(x)}" y="${H - 12}" text-anchor="middle">${x}</text>`;
    svg += `<path class="exp-line" d="M${X(0)},${Y(lineY(0))} L${X(xmax)},${Y(lineY(xmax))}"/>`;
    d.points.forEach((p, i) => { svg += `<circle class="dot" data-i="${i}" cx="${X(p.x)}" cy="${Y(p.y)}" r="5"/>`; });
    svg += "</svg>";
    el.innerHTML = `<p class="chart-title">${t("Output after haze against days since a wash")}</p>
      <div class="legend"><span><i class="key-line"></i>${t("Your roof's dust trend")}</span><span><i class="key-dot"></i>${t("Each evening reading")}</span></div>
      <div class="chart">${svg}</div><p class="axis-note">${t("Days since the panels were washed")}</p>`;
    el.querySelectorAll(".dot").forEach((c) => {
      const p = d.points[+c.dataset.i];
      const html = `<b>${esc(niceDate(p.date, { weekday: "short", day: "numeric", month: "short" }))}</b><br>${esc(t("{n} days after a wash: {pct} of possible output", { n: p.x, pct: pct(p.y) }))}`;
      c.addEventListener("mousemove", (ev) => showTip(html, ev));
      c.addEventListener("click", (ev) => showTip(html, ev));
      c.addEventListener("mouseleave", hideTip);
    });
  }

  function renderPromise(p) {
    const box = $("d-promise");
    if (!p) { box.hidden = true; return; }
    box.hidden = false;
    const units = n0(p.promise_kwh_year);
    const src = p.source === "installer" ? t("your installer's promise of {n} units a year", { n: units })
      : p.source === "plan" ? t("your SuryaWatch plan: {n} units a year", { n: units })
      : t("SuryaWatch's estimate for this roof: {n} units a year", { n: units });
    let html = `<h2>${t("Promised vs got")}</h2><p class="hint">${esc(t("Checked against {src}.", { src }))}</p>`;
    if (!p.ready) {
      box.innerHTML = html + `<p class="hint">${t("Add two photos of the Total (E-Total) screen taken a day or more apart, and SuryaWatch will compare what you got with what was promised.")}</p>`;
      return;
    }
    const nice = (ts) => niceDate(ts, { day: "numeric", month: "short" });
    const block = (title, q) => {
      const top = Math.max(q.promised_kwh, q.actual_kwh, 0.1);
      const pctv = Math.round(q.ratio * 100);
      const verdict = q.ratio >= 1.05 ? t("Ahead of the promise: {pct}%.", { pct: pctv })
        : q.ratio >= 0.95 ? t("On track: {pct}% of the promise.", { pct: pctv })
        : t("Behind by {n} units (about {rs}): {pct}% of the promise.", { n: n0(q.gap_kwh), rs: inr(q.gap_rupees), pct: pctv });
      return `<div class="promise-block"><div class="promise-title">${esc(t(title))} <span class="hint">(${esc(t("{from} to {to}", { from: nice(q.first_day || q.from), to: nice(q.to) }))})</span></div>
        <div class="clean-bars">
          <span>${t("Promised")}</span><div class="track"><div class="fill before" style="width:${(q.promised_kwh / top) * 100}%"></div></div><span class="num">${n0(q.promised_kwh)}</span>
          <span>${t("Got")}</span><div class="track"><div class="fill" style="width:${(q.actual_kwh / top) * 100}%"></div></div><span class="num">${n0(q.actual_kwh)}</span>
        </div><p class="promise-verdict ${q.ratio < 0.95 ? "behind" : ""}">${esc(verdict)}</p></div>`;
    };
    if (p.month) html += block("This month so far", p.month);
    if (p.all && (!p.month || p.all.from !== p.month.from)) html += block(p.method === "daily" ? "Days with a final reading" : "Since tracking began", p.all);
    html += `<p class="hint">${t(p.method === "e_total" ? "Uses the inverter's Total counter, so days without a photo still count." : "Add Total (E-Total) photos for a more complete count.")} ${t("Units are kWh.")}</p>`;
    box.innerHTML = html;
  }

  async function refreshSummary() {
    if (!sys) return;
    try {
      const s = await api("/systems/" + sys.system_id);
      sys = { ...sys, ...s };
      renderHistory(s);
      renderPromise(s.promise);
      if (s.alert_emails && !$("a-msg").textContent) say($("a-msg"), "{n} email address(es) get alerts for this system.", { n: s.alert_emails });
    } catch (_) { /* history is optional */ }
  }

  // ------------------------------------------------------------------ alerts (Amazon SNS)
  $("a-save").onclick = async () => {
    const msg = $("a-msg");
    try {
      const r = await api(`/systems/${sys.system_id}/alerts`, { method: "POST", headers: { "content-type": "application/json" },
        body: JSON.stringify({ email: $("a-email").value }) });
      say(msg, r.message);
    } catch (ex) { say(msg, ex.message); }
  };
  $("a-test").onclick = async () => {
    const msg = $("a-msg");
    say(msg, "Running today's check...");
    try {
      const r = await api(`/systems/${sys.system_id}/alerts/test`, { method: "POST", headers: { "content-type": "application/json" }, body: "{}" });
      if (r.sent) say(msg, "Today's check ({what}) was {how}.", { what: t((STATUS[r.code] || {}).label || r.code), how: t(r.sent) });
      else say(msg, "Nothing to report today.");
    } catch (ex) { say(msg, ex.message); }
  };

  function initWatch() {
    const qs = new URLSearchParams(location.search);
    const fromUrl = qs.get("system");
    const day = qs.get("date");
    if (day && /^\d{4}-\d{2}-\d{2}$/.test(day) && day <= todayStr()) viewDate = day;
    if (fromUrl) safeSet(STORE_KEY, fromUrl);
    const id = fromUrl || safeGet(STORE_KEY);
    if (id && API) sysReady = openSystem(id);
    else $("w-setup").hidden = false;
  }

  // ------------------------------------------------------------------ public impact page
  let impactData = null;
  let impactDemo = new URLSearchParams(location.search).get("demo") === "1";
  const co2Text = (kg) => (kg >= 1000 ? t("{n} t", { n: (kg / 1000).toFixed(1) }) : t("{n} kg", { n: n0(kg) }));
  const units1 = (x) => (x >= 100 ? n0(x) : (Math.round(x * 10) / 10).toLocaleString("en-IN"));

  async function loadImpact() {
    const box = $("impact-body");
    if (!impactData) box.innerHTML = `<p class="hint">${t("Loading...")}</p>`;
    try {
      impactData = await api("/impact" + (impactDemo ? "?demo=1" : ""));
      renderImpact(impactData);
    } catch (ex) {
      box.innerHTML = `<p class="error">${esc(ex.message)}</p>`;
    }
  }

  function tile(label, value, cls) {
    return `<div class="stat"><div class="label">${t(label)}</div><div class="value num${cls ? " " + cls : ""}">${value}</div></div>`;
  }

  function renderImpact(d) {
    const w = d.watch, p = d.plan;
    const finding = (code, n, text) => {            // text: [plural, singular]
      const st = STATUS[code];
      return `<li class="finding"><span class="badge ${st.cls}"><svg viewBox="0 0 24 24" aria-hidden="true"><path d="${st.icon}"/></svg>${t(st.label)}</span>
        <span class="finding-n num">${n0(n)}</span><span class="finding-text">${esc(t(text[n === 1 ? 1 : 0]))}</span></li>`;
    };
    const demoRow = d.demo_systems ? `<label class="demo-toggle"><input type="checkbox" id="imp-demo"${impactDemo ? " checked" : ""}> ${t("Include the sample rooftop (made-up readings)")}</label>` : "";
    const demoNote = d.includes_demo ? `<p class="note warn-note">${t("These totals include the sample rooftop. Its readings are made up for the demo, not measured.")}</p>` : "";
    const nothing = !w.rooftops && !p.roofs;
    const updated = new Date(d.updated).toLocaleString(LOCALE(), { day: "numeric", month: "short", hour: "numeric", minute: "2-digit" });

    $("impact-body").innerHTML = `
      ${demoNote}
      ${nothing ? `<div class="card"><p>${t("No rooftops yet. Plan a roof or start watching one, and the totals appear here.")}</p></div>` : ""}
      <section class="card">
        <h2>${t("Rooftops SuryaWatch watches")}</h2>
        <div class="stats">
          ${tile("Rooftops watched", n0(w.rooftops))}
          ${tile("Solar capacity", `${units1(w.kw)} kW`)}
          ${tile("Units made while watched", `${units1(w.units)} kWh`, "good")}
          ${tile("CO₂ avoided", co2Text(w.co2_kg), "good")}
          ${tile("Worth to the owners", inr(w.rupees))}
          ${tile("Days checked", n0(w.days_checked))}
        </div>
        <p class="hint">${t("Units are counted from inverter photos. CO₂ uses {f} kg per unit, India's grid average (CEA).", { f: d.co2_kg_per_kwh })}</p>
      </section>

      <div class="dash-grid">
        <section class="card">
          <h2>${t("What the daily checks found")}</h2>
          <ul class="findings">
            ${finding("smog", w.smog_days, ["days when low output was smog, not dirty panels, so nobody washed them for nothing",
                                             "day when low output was smog, not dirty panels, so nobody washed them for nothing"])}
            ${finding("dust", w.dust_days, ["days the panels needed cleaning", "day the panels needed cleaning"])}
            ${w.area_days ? finding("area", w.area_days, ["days when every roof nearby dipped together, so nobody blamed their own panels",
                                                        "day when every roof nearby dipped together, so nobody blamed their own panels"]) : ""}
            ${finding("fault", w.fault_days, ["days with a sudden drop or an inverter error", "day with a sudden drop or an inverter error"])}
            ${finding("healthy", w.healthy_days, ["days the panels made what the sunlight allowed", "day the panels made what the sunlight allowed"])}
          </ul>
          <p class="hint">${esc(t(w.recovered_kwh_day > 0
            ? "Cleanings logged: {n}. The latest ones brought back about {kwh} kWh a day."
            : "Cleanings logged: {n}.", { n: n0(w.cleanings), kwh: w.recovered_kwh_day }))}
            ${esc(t("Rooftops with evening email alerts: {n}.", { n: n0(w.with_alerts) }))}</p>
        </section>
        <section class="card">
          <h2>${t("Every rooftop, day by day")}</h2>
          <p class="hint">${t("Each square is one day: the average share of possible output, after allowing for haze, across the rooftops checked that day.")}</p>
          <div id="imp-heat"></div>
        </section>
      </div>

      <section class="card" id="imp-units"></section>

      <section class="card">
        <h2>${t("Roofs planned")}</h2>
        <div class="stats">
          ${tile("Roofs planned", n0(p.roofs))}
          ${tile("Solar they could fit", `${units1(p.kw)} kW`)}
          ${tile("Units a year", n0(p.units_year), "good")}
          ${tile("CO₂ they could avoid", t("{n} t/yr", { n: p.co2_tonnes_year }), "good")}
          ${tile("Subsidy they qualify for", lakh(p.subsidy))}
        </div>
        <p class="hint">${t("Each roof counts once, however many times it was planned.")}</p>
      </section>

      <details class="card how"><summary>${t("How we count")}</summary><ul>
        <li>${t("Units made: the rise of the inverter's Total counter between the first and last photo, or the sum of each evening's E-Today reading, whichever is larger.")}</li>
        <li>${t("Worth: each owner's value of one unit (bill saving plus incentive).")}</li>
        <li>${t("Smog, dust and fault days come from the evening check: expected output from the sun's position, forecast sunlight and the haze in the air, compared with what the panels made.")}</li>
        <li>${t("Demo data is left out unless you include it. Totals refresh about once a minute.")}</li>
      </ul></details>

      <div class="share-row impact-foot">
        <button type="button" id="imp-share" class="btn small ghost wa">${t("Share on WhatsApp")}</button>
        ${demoRow}
        <span class="hint">${esc(t("Updated {when}", { when: updated }))}</span>
      </div>`;

    const firstMonday = d.calendar.findIndex((c) => new Date(c.date + "T12:00").getDay() === 1);
    const cal = d.calendar.slice(Math.max(0, firstMonday));     // whole weeks, so the grid starts on Monday
    renderImpactHeat(cal);
    const days = cal.map((c) => ({ label: niceDate(c.date, { day: "numeric", month: "short" }), value: c.units, c }));
    if (days.some((x) => x.value > 0)) {
      barChart($("imp-units"), days, {
        title: t("Units made each day, all rooftops (kWh)"), labelEvery: 7,
        tip: (x) => `<b>${esc(x.label)}</b><br>${t("{n} kWh from {r} rooftop(s)", { n: x.value, r: x.c.rooftops })}`,
      });
    } else {
      $("imp-units").innerHTML = `<p class="chart-title">${t("Units made each day, all rooftops (kWh)")}</p><p class="hint">${t("No finished days in the last few weeks yet.")}</p>`;
    }
    if ($("imp-demo")) $("imp-demo").onchange = (e) => { impactDemo = e.target.checked; loadImpact(); };
    $("imp-share").onclick = () => shareWhatsApp([
      t("SuryaWatch so far"),
      t("{n} rooftops ({kw} kW) watched: {units} units tracked, {co2} of CO₂ avoided", { n: w.rooftops, kw: units1(w.kw), units: units1(w.units), co2: co2Text(w.co2_kg) }),
      t("{smog} smog days explained, {dust} dust warnings, {fault} possible faults caught", { smog: w.smog_days, dust: w.dust_days, fault: w.fault_days }),
      t("{n} roofs planned: {kw} kW that could make {units} units a year", { n: p.roofs, kw: units1(p.kw), units: n0(p.units_year) }),
      d.includes_demo ? t("(includes made-up sample data)") : "",
      t("See it live: {link}", { link: appLink("#impact") }),
    ].filter(Boolean).join("\n"));
  }

  function renderImpactHeat(cal) {
    const first = new Date(cal[0].date + "T12:00");
    const lead = (first.getDay() + 6) % 7;                     // empty slots before the first day (week starts Monday)
    let cells = '<span class="cell future"></span>'.repeat(lead);
    cal.forEach((c) => {
      const nice = niceDate(c.date, { weekday: "short", day: "numeric", month: "short" });
      if (c.performance == null) {
        const none = `${nice}: ${t("no reading")}`;
        cells += `<span class="cell empty static" role="img" tabindex="0" data-tip="${esc(none)}" aria-label="${esc(none)}"></span>`;
        return;
      }
      let tipText = `${nice}: ${t("{pct} of possible output on average", { pct: pct(c.performance) })} · ${t("{n} kWh from {r} rooftop(s)", { n: c.units, r: c.rooftops })}`;
      if (c.smog) tipText += ` · ${t("smog at {n} rooftop(s)", { n: c.smog })}`;
      cells += `<span class="cell static" role="img" tabindex="0" style="background:${heatColor(c.performance)}" data-tip="${esc(tipText)}" aria-label="${esc(tipText)}"></span>`;
    });
    $("imp-heat").innerHTML = `<div class="heat-wrap"><div class="heat-days">${DOW.map((x) => `<span>${x ? t(x) : ""}</span>`).join("")}</div><div class="heat">${cells}</div></div>
      <div class="heat-legend">${HEAT.map((h) => `<span><i style="background:${h.color}"></i>${t(h.label)}</span>`).join("")}<span><i style="box-shadow:inset 0 0 0 1px #c9cfc5"></i>${t("no reading")}</span></div>`;
    $("imp-heat").querySelectorAll(".cell[data-tip]").forEach((c) => {
      c.onmousemove = (ev) => showTip(esc(c.dataset.tip), ev);
      c.onclick = (ev) => showTip(esc(c.dataset.tip), ev);
      c.onmouseleave = hideTip;
      c.onblur = hideTip;
    });
  }

  // ------------------------------------------------------------------ installer report (print or save as PDF)
  let reportData = null;
  const DATE_OK = (x) => /^\d{4}-\d{2}-\d{2}$/.test(x || "");
  const ymd = (d) => localStamp(d).slice(0, 10);
  const longDate = (x) => niceDate(x, { day: "numeric", month: "short", year: "numeric" });

  function presetRange(p) {
    const now = new Date(todayStr() + "T12:00");
    if (p === "7" || p === "30") { const f = new Date(now); f.setDate(f.getDate() - (+p - 1)); return [ymd(f), ymd(now)]; }
    if (p === "month") return [todayStr().slice(0, 8) + "01", todayStr()];
    if (p === "prev") return [ymd(new Date(now.getFullYear(), now.getMonth() - 1, 1, 12)), ymd(new Date(now.getFullYear(), now.getMonth(), 0, 12))];
    return [$("rep-from").value, $("rep-to").value];
  }
  function initReportPeriod() {
    const qs = new URLSearchParams(location.search);
    const [a, b] = DATE_OK(qs.get("from")) && DATE_OK(qs.get("to")) ? [qs.get("from"), qs.get("to")] : presetRange("30");
    if (qs.get("from")) $("rep-preset").value = "custom";
    $("rep-from").value = a; $("rep-to").value = b;
    $("rep-from").max = $("rep-to").max = todayStr();
  }
  $("rep-preset").onchange = () => {
    if ($("rep-preset").value === "custom") return;
    const [a, b] = presetRange($("rep-preset").value);
    $("rep-from").value = a; $("rep-to").value = b;
    loadReport();
  };
  $("rep-from").onchange = $("rep-to").onchange = () => { $("rep-preset").value = "custom"; loadReport(); };
  $("rep-back").onclick = () => { location.hash = "watch"; };
  $("d-report").onclick = () => { location.hash = "report"; };
  // phones' in-app web views cannot print, so the app opens the same report in the browser to print it there
  $("rep-print").onclick = () => (APP_SHELL && reportData && WEB ? window.open(reportLink(reportData), "_blank") : window.print());
  const reportLink = (r) => appLink(`?system=${r.system.system_id}&from=${r.from}&to=${r.to}#report`);
  $("rep-share").onclick = () => {
    if (!reportData) return;
    const r = reportData, m = r.summary;
    shareWhatsApp([
      t("SuryaWatch report: {name}, {from} to {to}", { name: sysName(r.system), from: longDate(r.from), to: longDate(r.to) }),
      m.performance_after_haze != null ? t("Performance after haze: {pct}. Units made: {kwh} kWh.", { pct: pct(m.performance_after_haze), kwh: m.made_kwh }) : "",
      r.actions.map((a) => "• " + actionText(a)).join("\n"),
      t("Full report: {link}", { link: reportLink(r) }),
    ].filter(Boolean).join("\n"));
  };

  const ACTIONS = {
    fault: "The inverter showed an error, or output dropped suddenly, on {n} day(s). Please inspect the inverter and the messages listed below.",
    check: "Output was low on {n} day(s) although the panels had been cleaned or rained on. Please check for new shade, loose DC connectors or a failed string.",
    behind: "Since tracking began the system has made {pct}% of the promised units ({units} units short). Please explain the gap or inspect the system.",
    low_after_clean: "Even with cleaning, the panels gave only {pct}% of possible output in this period. Please check the panels and wiring.",
    dust: "Dust cut output on {n} day(s). Cleaning is the owner's job; no visit is needed for this.",
    ok: "No problems found. The system made what the sunlight allowed.",
  };
  const actionText = (a) => t(ACTIONS[a.code] || a.code, a);

  async function loadReport() {
    const doc = $("report-doc");
    if (!sys && sysReady) await sysReady;
    if (!sys) { doc.innerHTML = `<p class="hint">${t("Open your rooftop on the Watch tab first, then come back to make its report.")}</p>`; return; }
    const from = $("rep-from").value, to = $("rep-to").value;
    if (!DATE_OK(from) || !DATE_OK(to)) return;
    doc.innerHTML = `<p class="hint">${t("Preparing the report...")}</p>`;
    try {
      reportData = await api(`/systems/${sys.system_id}/report?from=${from}&to=${to}&lang=${LANG}`);
      renderReport(reportData);
    } catch (ex) {
      doc.innerHTML = `<p class="error">${esc(ex.message)}</p>`;
    }
  }

  function renderReport(r) {
    const s = r.system, m = r.summary, kwh = (x) => (x == null ? "–" : (+x).toFixed(1));
    const facing = FACING[Math.round(s.facing)];
    const result = (d) => (d.code ? t((STATUS[d.code] || STATUS.no_data).label) + (d.final === false && d.code !== "fault" ? " " + t("(part day)") : "") : t("Not checked"));
    const promiseText = s.promise_kwh_year
      ? t(s.promise_source === "plan" ? "SuryaWatch plan: {n} units a year" : "Installer: {n} units a year", { n: n0(s.promise_kwh_year) })
      : t("None given (SuryaWatch's estimate is used)");
    const p = r.promise;
    const promiseRows = p && p.ready ? [["This month so far", p.month], [p.method === "daily" ? "Days with a final reading" : "Since tracking began", p.all]]
      .filter(([, q]) => q).map(([label, q]) => `<tr><td>${esc(t(label))} <span class="hint">(${esc(t("{from} to {to}", { from: niceDate(q.first_day || q.from, { day: "numeric", month: "short" }), to: niceDate(q.to, { day: "numeric", month: "short" }) }))})</span></td>
        <td class="num">${n0(q.promised_kwh)}</td><td class="num">${n0(q.actual_kwh)}</td><td class="num">${q.ratio != null ? Math.round(q.ratio * 100) + "%" : "–"}</td></tr>`).join("") : "";
    const c = r.counter;
    const eff = r.cleaning_effect;
    const effText = eff && eff.ready
      ? t("Cleaning on {when} changed output from {before} to {after} of possible ({gain}).", { when: longDate(eff.cleaned_at), before: pct(eff.before), after: pct(eff.after), gain: `${eff.gain_pct > 0 ? "+" : ""}${eff.gain_pct}%` })
      : "";

    $("report-doc").innerHTML = `
      <header class="rep-head">
        <div>
          <p class="rep-brand">SuryaWatch</p>
          <h1>${t("Rooftop solar report")}</h1>
          <p class="rep-sub">${esc(sysName(s))} · ${esc(t("{from} to {to}", { from: longDate(r.from), to: longDate(r.to) }))}</p>
        </div>
        <div class="rep-meta">${esc(t("Made on {date}", { date: longDate(r.made_on) }))}<br>${esc(t("System ID {id}", { id: s.system_id }))}</div>
      </header>

      <section class="rep-sec">
        <h2>${t("The system")}</h2>
        <table class="rep-kv">
          <tr><th>${t("Size")}</th><td>${s.kwp} kW</td><th>${t("Panels face")}</th><td>${esc(t("{facing}, {tilt}° tilt", { facing: facing ? t(facing) : `${s.facing}°`, tilt: s.tilt }))}</td></tr>
          <tr><th>${t("Location")}</th><td>${(+s.lat).toFixed(4)}, ${(+s.lon).toFixed(4)}</td><th>${t("Watched since")}</th><td>${s.created ? longDate(s.created) : "–"}</td></tr>
          <tr><th>${t("Promise")}</th><td>${esc(promiseText)}</td><th>${t("Value of one unit")}</th><td>₹${s.unit_value}</td></tr>
        </table>
      </section>

      <section class="rep-sec">
        <h2>${t("Summary")}</h2>
        <div class="stats rep-stats">
          ${tile("Days with readings", t("{n} ({full} full days)", { n: m.days_with_readings, full: m.full_days }))}
          ${tile("Units made", `${kwh(m.made_kwh)} kWh`)}
          ${tile("Sunlight allowed, after haze", `${kwh(m.allowed_after_haze_kwh)} kWh`)}
          ${tile("Performance after haze", pct(m.performance_after_haze))}
          ${tile("Lost to dust or faults", `${kwh(m.lost_kwh)} kWh · ${inr(m.lost_rupees)}`)}
          ${tile("Lost to the sky (smog, haze, area-wide dips)", `${kwh(m.haze_kwh)} kWh`)}
        </div>
        <p class="hint">${t("A healthy system gives {pct} or more of the output the sunlight allows, after haze.", { pct: pct(r.healthy_at) })}
          ${m.unchecked_days ? esc(t("{n} day(s) could not be checked because a weather service did not answer. Open the report again later.", { n: m.unchecked_days })) : ""}</p>
      </section>

      <section class="rep-sec">
        <h2>${t("What needs attention")}</h2>
        ${r.actions.length ? `<ol class="rep-actions">${r.actions.map((a) => `<li>${esc(actionText(a))}</li>`).join("")}</ol>` : `<p class="hint">${t("No full days in this period yet.")}</p>`}
      </section>

      <section class="rep-sec rep-two">
        <div>
          <h3>${t("Promised vs got")}</h3>
          ${promiseRows ? `<table class="rep-table"><thead><tr><th>${t("Period")}</th><th class="num">${t("Promised")}</th><th class="num">${t("Got")}</th><th class="num">${t("Share")}</th></tr></thead><tbody>${promiseRows}</tbody></table>
            <p class="hint">${t("Units are kWh.")}</p>` : `<p class="hint">${t("Not enough readings yet. Photos of the Total (E-Total) screen taken a day or more apart are needed.")}</p>`}
        </div>
        <div>
          <h3>${t("Inverter Total counter")}</h3>
          ${c ? `<p>${esc(t("{a} kWh on {d1} to {b} kWh on {d2}: {units} kWh in between.", { a: n0(c.from_kwh), d1: `${niceDate(c.from_time, { day: "numeric", month: "short" })}, ${clock(c.from_time)}`, b: n0(c.to_kwh), d2: `${niceDate(c.to_time, { day: "numeric", month: "short" })}, ${clock(c.to_time)}`, units: c.units }))}</p>`
            : `<p class="hint">${t("Needs two photos of the Total (E-Total) screen in this period.")}</p>`}
        </div>
      </section>

      <section class="rep-sec">
        <h2>${t("Inverter faults and messages")}</h2>
        ${r.faults.length ? `<table class="rep-table"><thead><tr><th>${t("When")}</th><th>${t("The display showed")}</th></tr></thead><tbody>
          ${r.faults.map((f) => `<tr><td>${esc(niceDate(f.time, { weekday: "short", day: "numeric", month: "short" }))}, ${clock(f.time)}</td><td><b>${esc(f.state)}</b></td></tr>`).join("")}</tbody></table>`
          : `<p class="hint">${t("No fault messages on the photos in this period.")}</p>`}
      </section>

      <section class="rep-sec">
        <h2>${t("Cleanings")}</h2>
        ${r.cleanings.length ? `<p>${esc(r.cleanings.map((x) => `${longDate(x)}, ${clock(x)}`).join(" · "))}</p>` : `<p class="hint">${t("No cleanings logged in this period.")}</p>`}
        ${effText ? `<p>${esc(effText)}</p>` : ""}
      </section>

      <section class="rep-sec rep-days">
        <h2>${t("Day by day")}</h2>
        <div id="rep-chart"></div>
        ${r.days.length ? `<table class="rep-table"><thead><tr><th>${t("Date")}</th><th class="num">${t("Made (kWh)")}</th><th class="num">${t("Sunlight allowed (kWh)")}</th>
          <th class="num">${t("Haze")}</th><th class="num">${t("Performance after haze")}</th><th>${t("Result")}</th></tr></thead><tbody>
          ${r.days.map((d) => `<tr><td>${esc(niceDate(d.date, { weekday: "short", day: "numeric", month: "short" }))}</td><td class="num">${kwh(d.actual_kwh)}</td>
            <td class="num">${kwh(d.expected_kwh)}</td><td class="num">${pct(d.haze_loss)}</td><td class="num">${pct(d.performance_after_haze)}</td><td>${esc(result(d))}</td></tr>`).join("")}
          </tbody></table>` : `<p class="hint">${t("No readings in this period.")}</p>`}
      </section>

      <section class="rep-sec rep-method">
        <h2>${t("How this report was made")}</h2>
        <ul>
          <li>${t("Readings come from photos of the inverter display, read by AI and checked by the owner, or typed in.")}</li>
          <li>${t("Expected output uses the sun's position over this roof, measured sunlight from Open-Meteo, and the system's size, tilt and direction.")}</li>
          <li>${t("Haze comes from the air-quality data (aerosol optical depth). Output lost to haze is not counted against the panels.")}</li>
          <li>${t("Each day is judged on its evening E-Today reading; a part day had no evening reading.")}</li>
          <li>${t("These are estimates to guide a check-up. A site visit is the final word.")}</li>
        </ul>
      </section>
      <footer class="rep-foot">${esc(t("Made with SuryaWatch. Open this report online: {link}", { link: reportLink(r) }))}</footer>`;

    const full = r.days.filter((d) => d.final && d.performance_after_haze != null);
    if (full.length) {
      barChart($("rep-chart"), full.map((d) => ({ label: niceDate(d.date, { day: "numeric", month: "short" }), value: Math.round(d.performance_after_haze * 100), d })), {
        title: t("Share of possible output each full day, after haze (%)"),
        ref: Math.round(r.healthy_at * 100), refLabel: t("Healthy: {pct}", { pct: pct(r.healthy_at) }),
        fmtTick: (v) => `${v}%`, labelEvery: Math.max(1, Math.ceil(full.length / 10)),
        tip: (x) => `<b>${esc(x.label)}</b><br>${x.value}% · ${esc(result(x.d))}`,
      });
    }
  }

  // ------------------------------------------------------------------ solar pooling (one roof, several families)
  const POOL_KEY = "suryawatch.pool";
  const POOL_COLORS = ["#2e7d4f", "#c98a00", "#4f7fa8", "#9a5aa0", "#c25a12", "#6f7c73"];
  const FLOOR_HINTS = ["e.g. Ground floor", "e.g. First floor", "e.g. Second floor", "e.g. Top floor"];
  const SPLIT_HINT = {
    best: "SuryaWatch tries every split and picks the one that saves the group the most money. Each family pays for exactly its share.",
    usage: "Each family's share follows its monthly units.",
    money: "Each family's share follows the money it puts in.",
    equal: "Every family gets the same share and pays the same.",
  };
  const POOL_STEPS = [
    "Collect each family's electricity account (CA) number from its bill, and check its sanctioned load.",
    "Get the roof owner's written consent, and the RWA's if the roof is shared.",
    "Agree the shares and sign the sharing agreement (print it from this page and have a lawyer check it).",
    "Get two or three quotes from vendors registered on the PM Surya Ghar portal.",
    "Apply to your electricity company (BSES Rajdhani, BSES Yamuna, Tata Power-DDL or NDMC) for virtual net metering, listing every family's connection and its share.",
    "Ask in writing whether any subsidy applies to a shared system, before you pay.",
    "After installation, the electricity company fits a net meter and inspects the system.",
    "Check that each family's next bill shows its solar units, then watch the system on SuryaWatch.",
  ];
  const REC_KINDS = {
    payment: "Payment towards the system",
    expense: "Shared cost (cleaning, repair, insurance)",
    cleaning: "Cleaning done",
    share_change: "Change of shares",
    note: "Note",
  };
  let poolMembers = [0, 1, 2].map(() => ({ name: "", monthly_units: "", money: "" }));
  let roofOwner = 0;
  let poolPlan = null, lastPoolBody = null;     // the planner's last result
  let poolView = null;                          // an opened, saved pool

  const poolSplit = () => document.querySelector('input[name="p-split"]:checked').value;
  const memberName = (i) => (poolMembers[i].name || "").trim() || t("Family {n}", { n: i + 1 });
  const paybackText = (m) => (m.share === 0 ? "–" : m.payback_years == null ? t("Over 25 years") : t("{n} years", { n: m.payback_years }));
  const sharePct = (x) => `${x}%`;

  function renderMembers() {
    const money = poolSplit() === "money";
    $("p-members").innerHTML = poolMembers.map((m, i) => `
      <div class="p-row${money ? "" : " no-money"}" data-i="${i}">
        <label class="p-name">${t("Family")}<input data-k="name" value="${esc(m.name)}" maxlength="40" placeholder="${esc(t(FLOOR_HINTS[i] || "Family {n}", { n: i + 1 }))}"></label>
        <label>${t("Units a month")}<input data-k="monthly_units" type="number" min="1" step="1" inputmode="numeric" placeholder="${esc(t("e.g. 400"))}" value="${esc(m.monthly_units)}"></label>
        ${money ? `<label>${t("Puts in (₹)")}<input data-k="money" type="number" min="0" step="1000" inputmode="numeric" value="${esc(m.money)}"></label>` : ""}
        <label class="p-owner"><input type="radio" name="p-owner" value="${i}"${i === roofOwner ? " checked" : ""}> ${t("Our roof")}</label>
        <button type="button" class="btn small ghost p-del" aria-label="${esc(t("Remove this family"))}"${poolMembers.length <= 2 ? " disabled" : ""}>×</button>
      </div>`).join("");
    $("p-members").querySelectorAll("input[data-k]").forEach((inp) => {
      inp.oninput = () => { poolMembers[+inp.closest(".p-row").dataset.i][inp.dataset.k] = inp.value; };
    });
    $("p-members").querySelectorAll('input[name="p-owner"]').forEach((r) => { r.onchange = () => { roofOwner = +r.value; }; });
    $("p-members").querySelectorAll(".p-del").forEach((b) => {
      b.onclick = () => {
        const i = +b.closest(".p-row").dataset.i;
        poolMembers.splice(i, 1);
        if (roofOwner === i || roofOwner >= poolMembers.length) roofOwner = 0;
        else if (roofOwner > i) roofOwner -= 1;
        renderMembers();
      };
    });
    $("p-add").disabled = poolMembers.length >= 6;
    say($("p-split-hint"), SPLIT_HINT[poolSplit()]);
  }
  $("p-add").onclick = () => { if (poolMembers.length < 6) { poolMembers.push({ name: "", monthly_units: "", money: "" }); renderMembers(); } };
  document.querySelectorAll('input[name="p-split"]').forEach((r) => { r.onchange = renderMembers; });

  $("p-from-plan").onclick = () => {
    const err = $("p-error");
    err.hidden = true;
    if (loc.lat === null) { say(err, "Place the roof on the Plan map first, or type the location here."); err.hidden = false; return; }
    $("p-loc").value = `${loc.lat.toFixed(5)}, ${loc.lon.toFixed(5)}`;
    if ($("area").value) { $("p-area").value = $("area").value; $("p-area-unit").value = $("area-unit").value; }
    $("p-state").value = $("state").value;
    poolStateTouched = true;
  };
  let poolStateTouched = false;
  $("p-state").addEventListener("change", () => { poolStateTouched = true; });
  $("p-loc").addEventListener("change", () => {
    const where = parseLoc($("p-loc").value);
    if (!where || poolStateTouched) return;
    detectState(where.lat, where.lon, (key) => { if (!poolStateTouched) $("p-state").value = key; }, "pool");
  });
  $("p-my").onclick = () => navigator.geolocation && navigator.geolocation.getCurrentPosition(
    (p) => {
      $("p-loc").value = `${p.coords.latitude.toFixed(5)}, ${p.coords.longitude.toFixed(5)}`;
      $("p-loc").dispatchEvent(new Event("change"));
    },
    () => { say($("p-error"), "Location permission denied. Paste the numbers instead."); $("p-error").hidden = false; });

  function poolBody() {
    const where = parseLoc($("p-loc").value);
    const areaRaw = parseFloat($("p-area").value);
    const problems = [];
    if (!where) problems.push(t("enter the roof's location"));
    if (!(areaRaw > 0)) problems.push(t("enter the roof area"));
    if (poolMembers.some((m) => !(parseFloat(m.monthly_units) > 0))) problems.push(t("enter every family's monthly units"));
    if (poolSplit() === "money" && !poolMembers.some((m) => parseFloat(m.money) > 0)) problems.push(t("enter the money each family puts in"));
    if (problems.length) throw new Error(t("Please {list}.", { list: problems.join(", ") }));
    return {
      name: $("p-name").value.trim() || t("Our solar pool"),
      lat: where.lat, lon: where.lon,
      roof_area_m2: $("p-area-unit").value === "sqft" ? areaRaw / SQFT_PER_M2 : areaRaw,
      usable_fraction: (parseFloat($("p-usable").value) || 70) / 100,
      state: $("p-state").value, cost_per_kw: parseFloat($("p-cost").value) || 60000,
      subsidy: parseFloat($("p-subsidy").value) || 0, split: poolSplit(), roof_owner: roofOwner,
      members: poolMembers.map((m, i) => ({ name: memberName(i), monthly_units: parseFloat(m.monthly_units), money: parseFloat(m.money) || 0 })),
    };
  }

  $("pool-form").addEventListener("submit", async (e) => {
    e.preventDefault();
    const err = $("p-error"), btn = $("p-btn");
    err.hidden = true;
    let body;
    try { body = poolBody(); } catch (ex) { err.textContent = ex.message; err.hidden = false; return; }
    btn.disabled = true; btn.textContent = t("Working out the pool...");
    const area = areaOf(await within(reverseLookup(body.lat, body.lon), 3000));
    if (area) Object.assign(body, area);
    try {
      await runPoolPlan(body);
      if (window.innerWidth < 900) $("pool-result").scrollIntoView({ behavior: "smooth" });
    } catch (ex) {
      say(err, ex.message); err.hidden = false;
    } finally {
      btn.disabled = false; btn.textContent = t("Plan the pool");
    }
  });
  async function runPoolPlan(body) {
    poolPlan = await api("/pools/plan", { method: "POST", headers: { "content-type": "application/json" }, body: JSON.stringify({ ...body, lang: LANG }) });
    lastPoolBody = body;
    $("pool-result").innerHTML = poolPlanHtml(poolPlan, false);
    wirePoolPlan(poolPlan, false);
  }

  function shareBar(rows) {
    return `<div class="share-bar" role="img" aria-label="${esc(rows.map((m) => `${m.name} ${m.share_pct}%`).join(", "))}">${
      rows.map((m, i) => (m.share_pct ? `<span style="width:${m.share_pct}%;background:${POOL_COLORS[i % POOL_COLORS.length]}"></span>` : "")).join("")}</div>
      <div class="share-key">${rows.map((m, i) => `<span><i style="background:${POOL_COLORS[i % POOL_COLORS.length]}"></i>${esc(m.name)} ${sharePct(m.share_pct)}</span>`).join("")}</div>`;
  }

  function poolPlanHtml(r, saved) {
    const owner = r.members.find((m) => m.roof_owner) || r.members[0];
    const w = r.what_if;
    const payback = r.payback_years == null ? t("Over 25 years") : t("{n} years", { n: r.payback_years });
    const wPayback = w.payback_years == null ? t("over 25 years") : t("{n} years", { n: w.payback_years });
    const rows = r.members.map((m, i) => `<div class="fam">
        <div class="fam-h"><span><i class="dot" style="background:${POOL_COLORS[i % POOL_COLORS.length]}"></i>${esc(m.name)}${m.roof_owner ? ` <span class="owner">${t("roof")}</span>` : ""}</span>
          <b class="num">${sharePct(m.share_pct)}</b></div>
        <div class="fam-g">
          <div><span>${t("Pays")}</span><b class="num">${inr(m.pays)}</b></div>
          <div><span>${t("Units a month")}</span><b class="num">${n0(m.credited_units_month)}</b></div>
          <div><span>${t("Bill now → with solar")}</span><b class="num">${inr(m.bill_before_month)} → ${inr(m.bill_after_month)}</b></div>
          <div><span>${t("Saves a month")}</span><b class="num good">${inr(m.saving_month)}</b></div>
          <div><span>${t("Pays back in")}</span><b class="num">${paybackText(m)}</b></div>
        </div></div>`).join("");
    const wRows = r.members.map((m, i) => `<tr><td>${esc(m.name)}</td>
        <td class="num">${inr(m.pays)}<br><span class="hint">${paybackText(m)}</span></td>
        <td class="num">${inr(w.members[i].pays)}<br><span class="hint">${paybackText({ share: m.share, payback_years: w.members[i].payback_years })}</span></td></tr>`).join("");
    const gain = r.extra_kw > 0
      ? `<p class="note">${esc(t("Pooling puts {extra} kW more on {owner}'s roof than they would need alone, and brings solar to {n} more families.", { extra: r.extra_kw, owner: owner.name, n: r.families_added }))}</p>` : "";
    return `
      <div class="hero">
        <div class="label">${t("Shared system")}</div>
        <div class="big num">${r.system_kw} kW</div>
        <div class="sub">${esc(t("{panels} panels of 550 W, making {units} units a year for {n} families.", { panels: r.panels, units: n0(r.yearly_generation_kwh), n: r.families }))}</div>
      </div>
      <div class="stats">
        <div class="stat"><div class="label">${t("The group pays")}</div><div class="value num">${lakh(r.net_cost)}</div></div>
        <div class="stat"><div class="label">${t("Group saves a month")}</div><div class="value good num">${inr(r.yearly_saving / 12)}</div></div>
        <div class="stat"><div class="label">${t("Pays back in")}</div><div class="value num">${payback}</div></div>
        <div class="stat"><div class="label">${t("Units a year")}</div><div class="value num">${n0(r.yearly_generation_kwh)}</div></div>
        <div class="stat"><div class="label">${t("CO₂ avoided")}</div><div class="value num">${t("{n} t/yr", { n: r.co2_tonnes_per_year })}</div></div>
        <div class="stat"><div class="label">${t("Families")}</div><div class="value num">${r.families}</div></div>
      </div>
      ${gain}
      <h3 class="chart-title">${t("Each family's share")}</h3>
      ${shareBar(r.members)}
      <div class="fams">${rows}</div>
      ${r.notes.map((x) => `<p class="note">${esc(x)}</p>`).join("")}
      <div class="whatif">
        <h3>${t("What support would change")}</h3>
        <p>${esc(t(w.state_rate
          ? "Shared systems get no subsidy here, because the rules for them are not settled. With the support housing societies get ({central} per kW from PM Surya Ghar plus {srate} per kW from {state}), the group would pay {net} instead of {now}, and its money would come back in {wpb} instead of {pb}."
          : w.gbi_year
          ? "Shared systems get no subsidy here, because the rules for them are not settled. With the PM Surya Ghar rate for housing societies ({rate} per kW) and Delhi's generation incentive, the group would pay {net} instead of {now}, and its money would come back in {wpb} instead of {pb}."
          : "Shared systems get no subsidy here, because the rules for them are not settled. With the PM Surya Ghar rate for housing societies ({rate} per kW), the group would pay {net} instead of {now}, and its money would come back in {wpb} instead of {pb}.",
          { rate: inr(w.rate_per_kw), central: inr(w.central_rate || 18000), srate: inr(w.state_rate || 0), state: r.state_name || "",
            net: lakh(w.net_cost), now: lakh(r.net_cost), wpb: wPayback, pb: payback.toLowerCase() }))}</p>
        <div class="pool-scroll"><table class="pool-table">
          <tr><th>${t("Family")}</th><th class="num">${t("Today: pays, and pays back in")}</th><th class="num">${t("With support")}</th></tr>
          ${wRows}
        </table></div>
        <p class="hint">${t("A what-if that shows the case for equal support. It is not a promise of any subsidy.")}</p>
      </div>
      <details><summary>${t("Assumptions")}</summary><ul>${r.assumptions.map((a) => `<li>${esc(a)}</li>`).join("")}</ul></details>
      ${r.inputs.state === "delhi" ? `<details><summary>${t("How to set up a shared system in Delhi")}</summary>
        <ol class="steps-list">${POOL_STEPS.map((x) => `<li>${esc(t(x))}</li>`).join("")}</ol>
        <p class="hint">${t("Rules change, so confirm each step with your electricity company. Delhi's rules: DERC (Group Net Metering and Virtual Net Metering for Renewable Energy) Guidelines, 2019, as amended.")}</p>
      </details>` : ""}
      ${r.rules ? `<details class="rules-wrap"><summary>${esc(t("Rules in {state}", { state: r.rules.name }))}</summary>${rulesHtml(r.rules, r.discom)}</details>` : ""}
      <div class="share-row">
        ${saved ? "" : `<button type="button" id="pool-save" class="btn small">${t("Save this pool and get its link")}</button>`}
        <button type="button" id="${saved ? "pp-print2" : "pool-print"}" class="btn small ghost">${t("Print the sharing agreement")}</button>
        ${saved ? "" : `<button type="button" id="pool-wa" class="btn small ghost wa">${t("Share on WhatsApp")}</button>`}
      </div>
      <p id="pool-save-msg" class="hint" hidden></p>`;
  }

  function poolWhatsApp(r, name, link) {
    return [
      t("SuryaWatch solar pool: {name}", { name }),
      t("{kw} kW shared by {n} families, {units} units a year", { kw: r.system_kw, n: r.families, units: n0(r.yearly_generation_kwh) }),
      ...r.members.map((m) => t("{name}: {pct} share, pays {pays}, saves about {save} a month", { name: m.name, pct: sharePct(m.share_pct), pays: inr(m.pays), save: inr(m.saving_month) })),
      link,
    ].join("\n");
  }

  function wirePoolPlan(r, saved) {
    if (!saved) {
      $("pool-save").onclick = async () => {
        const msg = $("pool-save-msg");
        try {
          const v = await api("/pools", { method: "POST", headers: { "content-type": "application/json" }, body: JSON.stringify({ ...lastPoolBody, lang: LANG }) });
          safeSet(POOL_KEY, v.pool_id);
          history.replaceState(null, "", `?pool=${v.pool_id}#pool`);
          showPoolPage(v);
        } catch (ex) { say(msg, ex.message); msg.hidden = false; }
      };
      $("pool-wa").onclick = () => shareWhatsApp(poolWhatsApp(r, lastPoolBody.name, t("Plan your own pool: {link}", { link: appLink("#pool") })));
      $("pool-print").onclick = () => printAgreement(r, lastPoolBody.name);
    } else {
      $("pp-print2").onclick = () => printAgreement(r, poolView.name);
    }
  }

  // ---- the agreement (a draft to print, fill in and have checked)
  function agreementHtml(r, name) {
    const owner = (r.members.find((m) => m.roof_owner) || r.members[0]).name;
    const today = niceDate(todayStr(), { day: "numeric", month: "long", year: "numeric" });
    const rows = r.members.map((m) => `<tr><td>${esc(m.name)}</td><td></td><td>${sharePct(m.share_pct)}</td><td>${inr(m.pays)}</td></tr>`).join("");
    const signs = r.members.map((m) => `<tr><td>${esc(m.name)}</td><td></td><td></td><td></td></tr>`).join("");
    const clauses = [
      ["The system", t("{kw} kW of solar panels ({panels} panels) on the roof of {owner}. The families named below own it together, in the shares below.", { kw: r.system_kw, panels: r.panels, owner })],
      ["Shares and money", t("Each family pays its share of the cost and receives the same share of the units, credited on its own electricity bill through virtual net metering.")],
      ["Running costs", t("Cleaning, repairs and insurance are shared in the same proportions. The families clean the panels by turn and keep a record of turns and costs (SuryaWatch keeps one).")],
      ["The roof", t("{owner} lets the pool use the roof, with access for cleaning and repairs, for the life of the system (about 25 years).", { owner })],
      ["Changing shares, joining or leaving", t("Shares change only with every family's written agreement and the electricity company's approval, which may limit how often. A family that leaves is paid the agreed value of its share by the others or by a new family: what it paid, less an agreed amount for each year since installation.")],
      ["Disagreements", t("The families first talk it through, then ask a neutral person (for example the RWA) to help them agree.")],
    ];
    return `
      <h1>${t("Solar sharing agreement (draft)")}</h1>
      <p>${esc(t("Pool: {name} · Prepared on {date} with SuryaWatch", { name, date: today }))}</p>
      ${clauses.map(([h, p], i) => `<h2>${i + 1}. ${t(h)}</h2><p>${esc(p)}</p>${i === 1 ? `<table><tr><th>${t("Family")}</th><th>${t("Electricity account (CA) number")}</th><th>${t("Share")}</th><th>${t("Pays")}</th></tr>${rows}</table>` : ""}`).join("")}
      <h2>${clauses.length + 1}. ${t("This is a draft")}</h2>
      <p>${t("Have a lawyer check this draft before signing, and attach the electricity company's approval of the shares.")}</p>
      <table class="sign"><tr><th>${t("Family")}</th><th>${t("Name of the person signing")}</th><th>${t("Signature")}</th><th>${t("Date")}</th></tr>${signs}</table>`;
  }
  function printAgreement(r, name) {
    const box = $("pool-agreement");
    box.innerHTML = agreementHtml(r, name);
    box.hidden = false;
    document.body.classList.add("print-agreement");
    const done = () => { document.body.classList.remove("print-agreement"); box.hidden = true; window.removeEventListener("afterprint", done); };
    window.addEventListener("afterprint", done);
    window.print();
    setTimeout(done, 1500);
  }

  // ---- a saved pool: shares, money, cleaning turns, this month's units and the record
  async function openPool(id) {
    try {
      const v = await api(`/pools/${encodeURIComponent(id)}?lang=${LANG}`);
      safeSet(POOL_KEY, v.pool_id);
      showPoolPage(v);
    } catch (ex) {
      safeSet(POOL_KEY, null);
      showPlanner();
      say($("p-error"), ex.message); $("p-error").hidden = false;
    }
  }
  function showPlanner() {
    poolView = null;
    $("pool-planner").hidden = false;
    $("pool-page").hidden = true;
  }
  function showPoolPage(v) {
    poolView = v;
    $("pool-planner").hidden = true;
    $("pool-page").hidden = false;
    renderPoolPage(v);
  }

  function recText(e, names) {
    const who = e.member != null ? names[e.member] : "";
    if (e.kind === "payment") return t("{name} paid {amt} towards the system", { name: who, amt: inr(e.amount) });
    if (e.kind === "expense") return t("{name} paid {amt} for a shared cost", { name: who, amt: inr(e.amount) });
    if (e.kind === "cleaning") return t("{name} cleaned the panels", { name: who });
    if (e.kind === "share_change") return t("Shares changed to {list}", { list: e.shares.map((s, i) => `${names[i]} ${Math.round(s * 100)}%`).join(", ") });
    return t("Note");
  }

  function renderPoolPage(v) {
    const r = v.plan, book = v.ledger;
    const names = r.members.map((m) => m.name);
    const started = niceDate(v.created.slice(0, 10), { day: "numeric", month: "short", year: "numeric" });
    const money = book.members.map((m, i) => `<tr>
        <td><i class="dot" style="background:${POOL_COLORS[i % POOL_COLORS.length]}"></i>${esc(m.name)}</td>
        <td class="num">${sharePct(book.share_pcts[i])}</td><td class="num">${inr(m.paid)}</td><td class="num">${inr(m.cost_due)}</td>
        <td class="num ${m.expense_balance > 0 ? "pos" : m.expense_balance < 0 ? "neg" : ""}">${m.expense_balance > 0 ? "+" : m.expense_balance < 0 ? "−" : ""}${inr(Math.abs(m.expense_balance))}</td></tr>`).join("");
    const turns = book.members.map((m) => `<tr><td>${esc(m.name)}</td><td class="num">${m.cleanings}</td>
        <td class="num">${m.last_cleaned ? niceDate(m.last_cleaned, { day: "numeric", month: "short" }) : "–"}</td></tr>`).join("");
    const nowShares = book.members.map((m, i) => ({ name: m.name, share_pct: book.share_pcts[i] }));
    const month = v.month
      ? `<p>${esc(t("{units} units made so far this month ({days} days with readings), credited by share:", { units: units1(v.month.units), days: v.month.days }))}</p>
         <div class="pool-scroll"><table class="pool-table"><tr><th>${t("Family")}</th><th class="num">${t("Share")}</th><th class="num">${t("Units this month")}</th></tr>
         ${v.month.per_member.map((u, i) => `<tr><td>${esc(names[i])}</td><td class="num">${sharePct(book.share_pcts[i])}</td><td class="num">${units1(u)}</td></tr>`).join("")}</table></div>
         <p class="hint"><a href="${esc(appLink(`?system=${v.system_id}#watch`))}">${t("Open the pool's rooftop in Watch")}</a></p>`
      : `<p class="hint">${t("Link the pool's rooftop from Watch to see each family's units every month.")}</p>
         <div class="search-row"><input id="pp-sys" type="text" placeholder="${esc(t("Watch link or system ID"))}" autocomplete="off">
         <button type="button" id="pp-link" class="btn ghost">${t("Link")}</button></div><p id="pp-link-msg" class="error" hidden></p>`;
    const events = v.events.slice().reverse().map((e) => `<li><span class="when">${niceDate(e.date, { day: "numeric", month: "short" })}</span>
        <span>${esc(recText(e, names))}${e.note ? ` · <span class="hint">${esc(e.note)}</span>` : ""}</span>
        </li>`).join("");
    const famOptions = names.map((n, i) => `<option value="${i}">${esc(n)}</option>`).join("");
    $("pool-page").innerHTML = `
      <div class="card pool-head">
        <div class="dash-title"><h2>${esc(v.name)}</h2>
          <p class="hint">${esc(t("{kw} kW · {n} families · started {date}", { kw: r.system_kw, n: r.families, date: started }))}</p></div>
        <div class="dash-actions">
          <button type="button" id="pp-copy" class="btn small ghost">${t("Copy link")}</button>
          <button type="button" id="pp-wa" class="btn small ghost wa">${t("Send on WhatsApp")}</button>
          <button type="button" id="pp-print" class="btn small ghost">${t("Print the sharing agreement")}</button>
          <button type="button" id="pp-new" class="btn small ghost">${t("Plan another pool")}</button>
        </div>
      </div>
      ${v.warnings.map((x) => `<p class="note">${esc(x)}</p>`).join("")}
      <div class="dash-grid">
        <section class="card"><h2>${t("Who has paid what")}</h2>
          ${shareBar(nowShares)}
          <div class="pool-scroll"><table class="pool-table">
            <tr><th>${t("Family")}</th><th class="num">${t("Share")}</th><th class="num">${t("Paid")}</th><th class="num">${t("Still to pay")}</th><th class="num">${t("Shared costs")}</th></tr>
            ${money}</table></div>
          <p class="hint">${t("Shared costs: + means the others owe this family, − means this family owes the others.")}</p>
        </section>
        <section class="card"><h2>${t("Whose turn to clean")}</h2>
          <p class="turn"><svg viewBox="0 0 24 24" aria-hidden="true"><path d="M12 3v12M7 10l5 5 5-5M5 20h14"/></svg>
            ${esc(t("Next to clean: {name}", { name: names[book.next_cleaner] }))}</p>
          <button type="button" id="pp-cleaned" class="btn small">${esc(t("{name} cleaned today", { name: names[book.next_cleaner] }))}</button>
          <div class="pool-scroll"><table class="pool-table" style="margin-top:12px">
            <tr><th>${t("Family")}</th><th class="num">${t("Cleanings")}</th><th class="num">${t("Last time")}</th></tr>${turns}</table></div>
        </section>
      </div>
      <section class="card"><h2>${t("This month's units")}</h2>${month}</section>
      <section class="card rec-form"><h2>${t("Add to the record")}</h2>
        <div class="field-row">
          <label class="field">${t("What")}<select id="rec-kind">${Object.entries(REC_KINDS).map(([k, l]) => `<option value="${k}">${t(l)}</option>`).join("")}</select></label>
          <label class="field" id="rec-fam-box">${t("Family")}<select id="rec-fam">${famOptions}</select></label>
        </div>
        <div class="field-row">
          <label class="field" id="rec-amt-box">${t("Amount (₹)")}<input id="rec-amt" type="number" min="1" step="1" inputmode="numeric"></label>
          <label class="field">${t("Date")}<input id="rec-date" type="date" value="${todayStr()}" max="${todayStr()}"></label>
        </div>
        <div id="rec-shares-box" hidden><p class="hint">${t("New shares in % (they must add up to 100):")}</p>
          <div class="rec-shares">${names.map((n, i) => `<label class="field">${esc(n)}<input type="number" min="0" max="100" step="1" data-share="${i}" value="${book.share_pcts[i]}"></label>`).join("")}</div></div>
        <label class="field">${t("Note (optional)")}<input id="rec-note" maxlength="200"></label>
        <p id="rec-error" class="error" role="alert" hidden></p>
        <button type="button" id="rec-save" class="btn primary" style="margin-top:12px">${t("Add to the record")}</button>
      </section>
      <section class="card"><h2>${t("The record")}</h2>
        ${events ? `<ul class="rec-list">${events}</ul>` : `<p class="hint">${t("Nothing recorded yet. Add payments, shared costs and cleanings here, so every family sees the same numbers.")}</p>`}
      </section>
      <section class="card result"><h2>${t("The pool plan")}</h2>${poolPlanHtml(r, true)}</section>`;

    const link = appLink(`?pool=${v.pool_id}#pool`);
    $("pp-copy").onclick = async () => {
      try { await navigator.clipboard.writeText(link); $("pp-copy").textContent = t("Link copied"); } catch (_) { prompt(t("Copy this link"), link); }
      setTimeout(() => { $("pp-copy").textContent = t("Copy link"); }, 2000);
    };
    $("pp-wa").onclick = () => shareWhatsApp(poolWhatsApp(r, v.name, t("Our pool's page: {link}", { link })));
    $("pp-print").onclick = () => printAgreement(r, v.name);
    $("pp-new").onclick = () => { safeSet(POOL_KEY, null); history.replaceState(null, "", location.pathname + "#pool"); showPlanner(); };
    $("pp-cleaned").onclick = () => addRecord({ kind: "cleaning", member: book.next_cleaner });
    if ($("pp-link")) {
      $("pp-link").onclick = async () => {
        const msg = $("pp-link-msg");
        msg.hidden = true;
        try {
          showPoolPage(await api(`/pools/${v.pool_id}/link`, { method: "POST", headers: { "content-type": "application/json" },
            body: JSON.stringify({ system_id: $("pp-sys").value, lang: LANG }) }));
        } catch (ex) { say(msg, ex.message); msg.hidden = false; }
      };
    }
    const kindSel = $("rec-kind");
    const syncKind = () => {
      const k = kindSel.value;
      $("rec-fam-box").hidden = !["payment", "expense", "cleaning"].includes(k);
      $("rec-amt-box").hidden = !["payment", "expense"].includes(k);
      $("rec-shares-box").hidden = k !== "share_change";
    };
    kindSel.onchange = syncKind;
    syncKind();
    $("rec-save").onclick = () => {
      const k = kindSel.value;
      const body = { kind: k, date: $("rec-date").value || todayStr(), note: $("rec-note").value };
      if (["payment", "expense", "cleaning"].includes(k)) body.member = +$("rec-fam").value;
      if (["payment", "expense"].includes(k)) body.amount = parseFloat($("rec-amt").value);
      if (k === "share_change") body.shares = [...document.querySelectorAll("[data-share]")].map((x) => parseFloat(x.value) || 0);
      addRecord(body);
    };
    wirePoolPlan(r, true);
  }

  async function addRecord(body) {
    const err = $("rec-error");
    if (err) err.hidden = true;
    try {
      showPoolPage(await api(`/pools/${poolView.pool_id}/events`, { method: "POST", headers: { "content-type": "application/json" },
        body: JSON.stringify({ ...body, lang: LANG }) }));
    } catch (ex) { if (err) { say(err, ex.message); err.hidden = false; } }
  }

  $("p-open").onclick = () => {
    const raw = $("p-open-id").value.trim();
    const m = raw.match(/pool=([a-f0-9]{6,20})/) || raw.match(/^([a-f0-9]{6,20})$/);
    if (!m) { say($("p-error"), "Paste the pool's link or its ID."); $("p-error").hidden = false; return; }
    openPool(m[1]);
  };

  function initPool() {
    renderMembers();
    const fromUrl = new URLSearchParams(location.search).get("pool");
    const id = fromUrl || safeGet(POOL_KEY);
    if (id && API) openPool(id);
  }

  // ------------------------------------------------------------------ English | हिंदी switch
  const ORIG_TEXT = new WeakMap(), ORIG_ATTR = new WeakMap(), ATTRS = ["placeholder", "aria-label", "title"];
  const REV = Object.fromEntries(Object.entries(HI).filter(([k]) => !k.includes("{")).map(([k, v]) => [v, k]));
  function applyStatic() {           // fixed page text: translate text nodes and labels in place
    document.documentElement.lang = LANG;
    const walk = document.createTreeWalker(document.body, NodeFilter.SHOW_TEXT, {
      acceptNode: (n) => (n.parentElement.closest("[data-dyn],script,style") ? NodeFilter.FILTER_REJECT : NodeFilter.FILTER_ACCEPT) });
    for (let n = walk.nextNode(); n; n = walk.nextNode()) {
      if (!ORIG_TEXT.has(n)) {
        const k = n.nodeValue.trim();
        if (k in HI) ORIG_TEXT.set(n, n.nodeValue);
        else if (k in REV) ORIG_TEXT.set(n, n.nodeValue.replace(k, REV[k]));     // text set in Hindi by the app
        else continue;
      }
      const en = ORIG_TEXT.get(n), key = en.trim();
      n.nodeValue = en.replace(key, t(key));
    }
    document.querySelectorAll(ATTRS.map((a) => `[${a}]`).join(",")).forEach((el) => {
      if (el.closest("[data-dyn]")) return;
      if (!ORIG_ATTR.has(el)) {
        const o = {};
        ATTRS.forEach((a) => { const v = el.getAttribute(a); if (v && v in HI) o[a] = v; });
        ORIG_ATTR.set(el, o);
      }
      Object.entries(ORIG_ATTR.get(el)).forEach(([a, en]) => el.setAttribute(a, t(en)));
    });
    const nm = $("s-name");
    if (nm.value === "Our rooftop" || nm.value === HI["Our rooftop"]) nm.value = t("Our rooftop");
    const btn = $("lang-btn");
    btn.textContent = LANG === "hi" ? "English" : "हिंदी";
    btn.lang = LANG === "hi" ? "en" : "hi";
    btn.setAttribute("aria-label", LANG === "hi" ? "Switch to English" : "हिंदी में देखें");
  }

  // ------------------------------------------------------------------ Surya, the helper (all tabs)
  // The conversation lives on this page only. The server (surya.py) answers from SuryaWatch's own rules and tools, so
  // every number in an answer comes from the same code as the app.
  const SURYA_CHIPS = {
    en: ["How much subsidy will I get?", "What is my next paperwork step?", "Which documents do I need?",
         "Is solar worth it for 450 units in Delhi?", "Why did my output drop today?", "Can I get free solar in Delhi?"],
    hi: ["मुझे कितनी सब्सिडी मिलेगी?", "कागज़ी कार्रवाई का अगला कदम क्या है?", "कौन से कागज़ चाहिए?",
         "दिल्ली में 450 यूनिट पर सोलर फ़ायदेमंद है?", "आज बिजली कम क्यों बनी?", "क्या दिल्ली में मुफ़्त सोलर मिल सकता है?"],
  };
  const surya = { msgs: [], busy: false };
  function suryaContext() {
    const g = guideStore(), f = g.form || {};
    const st = (lastPlan && lastPlan.inputs.state) || f.state || $("state").value || "delhi";
    const plan = lastPlan ? { state: lastPlan.inputs.state, system_kw: lastPlan.system_kw, monthly_units: lastPlan.inputs.monthly_units,
      net_cost: lastPlan.net_cost, central_subsidy: lastPlan.central_subsidy, state_subsidy: lastPlan.state_subsidy,
      payback_years: lastPlan.payback_years, lat: lastPlan.inputs.lat, lon: lastPlan.inputs.lon, roof_m2: lastPlan.inputs.roof_area_m2,
      income: lastPlan.inputs.income, discom: lastPlan.discom && lastPlan.discom.name } : {};
    return { tab: tabFromHash(), state: st, income: (lastPlan && lastPlan.inputs.income) || f.income || null, plan,
             system_id: sys ? sys.system_id : null, done_steps: ((g.done || {})[st]) || [] };
  }
  function suryaDraw() {
    const log = $("surya-log");
    const bot = (inner, cls = "") => `<div class="s-row${cls}"><span class="surya-face s-ava" aria-hidden="true"></span><div class="s-msg s-bot">${inner}</div></div>`;
    const hello = bot(`<p>${esc(t("Namaste! I'm Surya. Ask me about your subsidy, the paperwork, your plan or your rooftop's day, in English or Hindi."))}</p>`, " s-hello");
    log.innerHTML = hello + surya.msgs.map((m, i) => m.role === "user"
      ? `<div class="s-msg s-user"><p>${esc(m.text)}</p></div>`
      : `<div class="s-row"><span class="surya-face s-ava" aria-hidden="true"></span><div class="s-msg s-bot">${m.note ? `<p class="s-note">${esc(m.note)}</p>` : ""}<p>${esc(m.text).replace(/\n/g, "<br>")}</p>
          <div class="s-acts">${(m.actions || []).map((a) => `<button type="button" class="btn small ghost" data-tab="${esc(a.tab)}">${esc(a.label)}</button>`).join("")}
          ${window.speechSynthesis ? `<button type="button" class="link-btn" data-say="${i}">${t("Listen")}</button>` : ""}</div>
          <span class="s-by">${esc(t("Surya · answers from SuryaWatch's own rules"))}</span></div></div>`).join("")
      + (surya.busy ? bot(`<p class="hint">${t("Surya is thinking...")}</p>`, " s-busy") : "");
    log.scrollTop = log.scrollHeight;
    log.querySelectorAll("[data-tab]").forEach((b) => (b.onclick = () => {
      if (b.dataset.tab === "subsidy") { const c = suryaContext(); openGuideFor({ state: c.state, kw: c.plan.system_kw, units: c.plan.monthly_units, income: c.income || "" }); }
      else location.hash = b.dataset.tab;
      if (window.innerWidth < 700) closeSurya();
    }));
    log.querySelectorAll("[data-say]").forEach((b) => (b.onclick = () => {
      const m = surya.msgs[+b.dataset.say];
      const u = new SpeechSynthesisUtterance(m.text);
      u.lang = m.lang === "hi" ? "hi-IN" : "en-IN";
      speechSynthesis.cancel(); speechSynthesis.speak(u);
    }));
    const last = surya.msgs[surya.msgs.length - 1];
    $("surya-chips").innerHTML = surya.msgs.length && !(last && last.menu) ? "" : SURYA_CHIPS[LANG].map((q) => `<button type="button" class="chip">${esc(q)}</button>`).join("");
    $("surya-chips").querySelectorAll(".chip").forEach((c) => (c.onclick = () => suryaSend(c.textContent)));
  }
  async function suryaSend(text) {
    text = String(text || "").trim();
    if (text.length < 2 || surya.busy) return;
    surya.msgs.push({ role: "user", text });
    surya.busy = true; suryaDraw();
    const stop = new AbortController(), timer = setTimeout(() => stop.abort(), 28000);
    try {
      const r = await api("/surya", { method: "POST", headers: { "content-type": "application/json" }, signal: stop.signal,
        body: JSON.stringify({ messages: surya.msgs.slice(-12).map((m) => ({ role: m.role, text: m.text })), context: suryaContext(), lang: LANG }) });
      surya.msgs.push({ role: "assistant", text: r.reply, actions: r.actions, mode: r.mode, note: r.note, lang: r.lang, menu: r.menu });
    } catch (ex) {
      surya.msgs.push({ role: "assistant", text: t("Surya couldn't answer just now. Please ask again in a moment."), mode: "error" });
    } finally { clearTimeout(timer); surya.busy = false; suryaDraw(); }
  }
  function openSurya(question) {
    $("surya-panel").hidden = false;
    $("surya-fab").setAttribute("aria-expanded", "true");
    document.body.classList.add("surya-open");
    suryaDraw();
    if (question) suryaSend(question); else $("surya-q").focus();
  }
  function closeSurya() {
    $("surya-panel").hidden = true;
    $("surya-fab").setAttribute("aria-expanded", "false");
    document.body.classList.remove("surya-open");
    $("surya-fab").focus();                 // back to the launcher, for keyboard users
  }
  function initSurya() {
    // on phones the launcher hides while a form field has focus, so it never covers what is being typed
    const isField = (el) => el && el.matches && el.matches("input, select, textarea") && !el.closest("#surya-panel");
    document.addEventListener("focusin", (e) => { if (isField(e.target)) document.body.classList.add("typing"); });
    document.addEventListener("focusout", (e) => { if (isField(e.target)) document.body.classList.remove("typing"); });
    $("surya-fab").onclick = () => ($("surya-panel").hidden ? openSurya() : closeSurya());
    $("surya-close").onclick = closeSurya;
    $("surya-new").onclick = () => { surya.msgs = []; suryaDraw(); };
    document.addEventListener("keydown", (e) => { if (e.key === "Escape" && !$("surya-panel").hidden) closeSurya(); });
    $("surya-form").addEventListener("submit", (e) => { e.preventDefault(); const q = $("surya-q"); suryaSend(q.value); q.value = ""; });
    const SR = window.SpeechRecognition || window.webkitSpeechRecognition;
    if (!SR) return;                       // e.g. inside the Android app's WebView: typing still works
    const mic = $("surya-mic");
    mic.hidden = false;
    let rec = null;
    mic.onclick = () => {
      if (rec) { rec.stop(); return; }
      rec = new SR();
      rec.lang = LANG === "hi" ? "hi-IN" : "en-IN";
      rec.interimResults = true;
      mic.classList.add("on");
      rec.onresult = (ev) => {
        const txt = Array.from(ev.results).map((x) => x[0].transcript).join(" ");
        $("surya-q").value = txt;
        if (ev.results[ev.results.length - 1].isFinal) { suryaSend(txt); $("surya-q").value = ""; }
      };
      rec.onerror = rec.onend = () => { mic.classList.remove("on"); rec = null; };
      rec.start();
    };
  }

  function setLang(lang) {
    LANG = lang;
    try { localStorage.setItem(LANG_KEY, lang); } catch (_) { /* private mode */ }
    applyStatic();
    drawLabel();
    SAID.forEach((el) => { if (el.isConnected && el._say) el.textContent = el._say[0] ? t(el._say[0], el._say[1]) : ""; });
    if (lastPlanBody) runPlan(lastPlanBody).catch(() => { /* keep the old result */ });
    if (sys && !$("w-dash").hidden) { renderHead(); loadOutlook(); loadDay(viewDate); if (dustData) renderDust(dustData); }
    if (impactData) renderImpact(impactData);
    if (!$("view-subsidy").hidden) loadGuide();
    if (!$("surya-panel").hidden) suryaDraw();
    if (reportData && !$("view-report").hidden) renderReport(reportData);
    renderReview();
    renderMembers();
    if (stateHintOn) onStateChange(lastFromMap);
    if (poolView) openPool(poolView.pool_id);
    else if (lastPoolBody) runPoolPlan(lastPoolBody).catch(() => { /* keep the old result */ });
  }
  $("lang-btn").onclick = () => setLang(LANG === "hi" ? "en" : "hi");

  // ------------------------------------------------------------------ server address (set once inside the app)
  function showServerBox(prefill) {
    $("api-banner").hidden = false;
    $("api-url").value = prefill || "";
    $("api-url").focus();
  }
  $("api-form").addEventListener("submit", async (e) => {
    e.preventDefault();
    const url = cleanUrl($("api-url").value);
    const msg = $("api-msg");
    if (!/^https?:\/\/\S+$/.test(url)) { say(msg, "Paste the full address, starting with https://"); return; }
    say(msg, "Checking the server...");
    try {
      const res = await fetch(url + "/health");
      const h = await res.json();
      if (!res.ok || !h.ok) throw new Error("bad");
      try { localStorage.setItem(API_KEY, url); } catch (_) { /* private mode: works until the app closes */ }
      location.reload();
    } catch (_) {
      say(msg, "Could not reach SuryaWatch at that address. Check it and your internet connection.");
    }
  });
  if (!API) showServerBox("");
  if (APP_SHELL) {
    $("server-line").hidden = false;
    $("server-url").textContent = API || "–";
    $("server-change").onclick = () => showServerBox(API);
  }
  if (API && !WEB) {      // inside the app: ask the server for the public web address to put in shared links
    api("/health").then((h) => { if (h.app_url) WEB = cleanUrl(h.app_url); }).catch(() => { /* links fall back to the app */ });
  }

  // ------------------------------------------------------------------ boot
  applyStatic();
  initReportPeriod();
  initMap();
  initWatch();
  initPool();
  initGuide();
  initSurya();
  showTab(tabFromHash());
})();
