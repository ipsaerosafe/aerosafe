/* AeroSafe front end: vanilla JS, Leaflet (map) and Chart.js (charts). */
"use strict";

const state = {
  token: null,
  role: null,
  username: null,
  registering: false,
  aircraft: [],
  selected: null,
  map: null,
  markers: new Map(),
  trackLayer: null,
  view: "2d",
  traj: null,
  charts: {},
};

const $ = (sel) => document.querySelector(sel);
const $$ = (sel) => Array.from(document.querySelectorAll(sel));
const isSup = () => state.role === "superviseur";

const SEV_LABEL = { medium: "Moyenne", high: "Haute", critical: "Critique" };
const STATUS_LABEL = { open: "Ouverte", acknowledged: "Acquittée" };
const SEV_COLOR = { medium: "#8b93a1", high: "#ffc107", critical: "#ff5a4f" };
const FEATURE_LABEL = {
  d_altitude: "variation d'altitude",
  d_speed: "variation de vitesse",
  d_heading: "changement de cap",
  contact_age: "délai de contact",
  position_age: "ancienneté de position",
};

/* ---------- helpers ---------- */
function esc(value) {
  return String(value ?? "").replace(/[&<>"']/g, (c) => (
    { "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]
  ));
}
function storeGet(key) { try { return localStorage.getItem(key); } catch { return null; } }
function storeSet(key, value) {
  try { value === null ? localStorage.removeItem(key) : localStorage.setItem(key, value); } catch { /* ignore */ }
}
const nf = new Intl.NumberFormat("fr-FR", { maximumFractionDigits: 1 });
const num = (v, unit = "") => (v === null || v === undefined ? "n/d" : `${nf.format(v)}${unit ? " " + unit : ""}`);
function fmtTime(iso) {
  if (!iso) return "n/d";
  return iso.replace("T", " ").slice(0, 19);
}
function fmtDuration(s) {
  if (!s) return "0 s";
  const m = Math.floor(s / 60);
  return m ? `${m} min ${Math.round(s % 60)} s` : `${Math.round(s)} s`;
}

let toastTimer;
function toast(message, isError = false) {
  const el = $("#toast");
  el.textContent = message;
  el.classList.toggle("err", isError);
  el.hidden = false;
  clearTimeout(toastTimer);
  toastTimer = setTimeout(() => { el.hidden = true; }, isError ? 7000 : 3500);
}

async function api(path, { method = "GET", body, form } = {}) {
  const headers = {};
  if (state.token) headers.Authorization = `Bearer ${state.token}`;
  let payload;
  if (form) {
    payload = new URLSearchParams(form);
  } else if (body !== undefined) {
    headers["Content-Type"] = "application/json";
    payload = JSON.stringify(body);
  }
  const resp = await fetch(`/api${path}`, { method, headers, body: payload });
  if (resp.status === 401 && state.token) {
    logout();
    throw new Error("Session expirée, veuillez vous reconnecter.");
  }
  const data = await resp.json().catch(() => ({}));
  if (!resp.ok) {
    let detail = data.detail;
    if (Array.isArray(detail)) detail = detail.map((d) => d.msg).join(" ; ");
    throw new Error(detail || `Erreur ${resp.status}`);
  }
  return data;
}

/* ---------- authentication ---------- */
function setAuthMode(registering) {
  state.registering = registering;
  $("#auth-title").textContent = registering ? "Créer un compte" : "Connexion";
  $("#auth-submit").textContent = registering ? "Créer mon compte" : "Se connecter";
  $("#auth-toggle").textContent = registering ? "Déjà un compte ? Se connecter" : "Pas de compte ? Créer un compte";
  $("#auth-hint").hidden = registering;
  $("#auth-password").autocomplete = registering ? "new-password" : "current-password";
  $("#auth-error").hidden = true;
}

async function onAuthSubmit(event) {
  event.preventDefault();
  const username = $("#auth-username").value.trim();
  const password = $("#auth-password").value;
  const errorBox = $("#auth-error");
  errorBox.hidden = true;
  try {
    if (state.registering) {
      await api("/auth/register", { method: "POST", body: { username, password } });
    }
    const data = await api("/auth/login", { method: "POST", form: { username, password } });
    state.token = data.access_token;
    state.role = data.role;
    state.username = data.username;
    storeSet("aerosafe.token", state.token);
    enterApp();
  } catch (err) {
    errorBox.textContent = err.message;
    errorBox.hidden = false;
  }
}

function logout() {
  state.token = state.role = state.username = null;
  storeSet("aerosafe.token", null);
  $("#app").hidden = true;
  $("#auth-screen").hidden = false;
  $("#auth-password").value = "";
}

function enterApp() {
  $("#auth-screen").hidden = true;
  $("#app").hidden = false;
  $("#user-badge").textContent = `${state.username} · ${isSup() ? "Superviseur" : "Utilisateur"}`;
  $$(".sup-only").forEach((el) => { el.hidden = !isSup(); });
  showTab("map");
}

/* ---------- tabs ---------- */
function showTab(name) {
  if ((name === "dashboard" || name === "rules") && !isSup()) name = "map";
  $$(".tab").forEach((t) => t.classList.toggle("active", t.dataset.tab === name));
  $$(".tabpanel").forEach((p) => { p.hidden = p.id !== `tab-${name}`; });
  if (name === "map") {
    initMap();
    loadAircraft();
    setTimeout(() => state.map.invalidateSize(), 50);
    if (!state.viewChosen) { state.viewChosen = true; setView("3d"); } // globe is the default view
  }
  if (name === "alerts") loadAlerts();
  if (name === "dashboard") loadDashboard();
  if (name === "rules") loadRules();
}

/* ---------- map & search ---------- */
function initMap() {
  if (state.map) return;
  state.map = L.map("map", { zoomControl: true }).setView([46.6, 2.5], 6);
  L.tileLayer("https://{s}.tile.openstreetmap.org/{z}/{x}/{y}.png", {
    maxZoom: 18,
    attribution: "&copy; contributeurs OpenStreetMap",
  }).addTo(state.map);
  state.trackLayer = L.layerGroup().addTo(state.map);
}

const ALT_RAMP = [[0, [255, 212, 0]], [1500, [155, 224, 0]], [3500, [31, 209, 107]], [6000, [20, 200, 200]], [9000, [47, 123, 255]], [12000, [138, 77, 255]]];
function altCss(m) {
  const v = Math.max(0, m || 0);
  for (let i = 1; i < ALT_RAMP.length; i++) {
    if (v <= ALT_RAMP[i][0]) {
      const [a, ca] = ALT_RAMP[i - 1], [b, cb] = ALT_RAMP[i], t = (v - a) / (b - a);
      return `rgb(${ca.map((c, k) => Math.round(c + (cb[k] - c) * t)).join(",")})`;
    }
  }
  return "rgb(138,77,255)";
}

function planeIcon(heading, selected, altitude, alerts) {
  const color = selected ? "#fff" : alerts ? "#ff5a4f" : altCss(altitude);
  const svg = `<svg width="22" height="22" viewBox="0 0 24 24" style="color:${color};transform:rotate(${Number(heading) || 0}deg)">
    <path fill="currentColor" stroke="#0e1116" stroke-width="1" d="M12 1.5c.9 0 1.5.8 1.5 1.8V9l8 5v2l-8-2.3V19l2 1.5V22L12 21l-3.5 1v-1.5l2-1.5v-5.3l-8 2.3v-2l8-5V3.3c0-1 .6-1.8 1.5-1.8z"/></svg>`;
  return L.divIcon({
    html: svg,
    className: `plane${selected ? " sel" : ""}`,
    iconSize: [22, 22],
    iconAnchor: [11, 11],
  });
}

async function loadAircraft(q = "") {
  try {
    const params = new URLSearchParams({ limit: "2000" });
    if (q) params.set("q", q);
    state.aircraft = await api(`/aircraft?${params}`);
  } catch (err) { toast(err.message, true); return; }
  renderResults();
  renderMarkers();
  syncGlobe();
}

function renderResults() {
  const list = $("#results");
  $("#results-count").textContent = `${state.aircraft.length} aéronef(s)`;
  if (!state.aircraft.length) {
    list.innerHTML = `<li class="muted">Aucun aéronef. ${isSup() ? "Utilisez l'onglet Dashboard pour simuler du trafic." : "Demandez à un superviseur d'ingérer des données."}</li>`;
    return;
  }
  list.innerHTML = state.aircraft.map((a) => `
    <li data-icao="${esc(a.icao24)}" class="${a.icao24 === state.selected ? "sel" : ""}">
      <span><span class="cs">${esc(a.callsign || "—")}</span><br><span class="muted small">${esc(a.icao24)} · ${esc(a.origin_country || "?")}</span></span>
      <span class="count ${a.alert_count ? "hot" : ""}" title="${a.alert_count} alerte(s)">${a.alert_count || ""}</span>
    </li>`).join("");
}

function renderMarkers({ keepView = false } = {}) {
  state.markers.forEach((m) => m.remove());
  state.markers.clear();
  const bounds = [];
  for (const a of state.aircraft) {
    const o = a.last_observation;
    if (!o || o.latitude === null || o.longitude === null) continue;
    const marker = L.marker([o.latitude, o.longitude], {
      icon: planeIcon(o.heading, a.icao24 === state.selected, o.baro_altitude, a.alert_count),
      title: a.callsign || a.icao24,
    }).addTo(state.map);
    marker.on("click", () => selectAircraft(a.icao24));
    state.markers.set(a.icao24, marker);
    bounds.push([o.latitude, o.longitude]);
  }
  if (bounds.length && !state.selected && !keepView && state.view === "2d") state.map.fitBounds(bounds, { padding: [40, 40], maxZoom: 9 });
}

function syncGlobe() {
  if (state.view !== "3d" || !Globe.ready) return;
  Globe.setAircraft(state.aircraft, state.selected);
  if (state.traj) Globe.drawTrack(state.traj.points, { fit: false });
}

async function setView(view) {
  if (view === state.view) return;
  if (view === "3d") {
    try {
      await Globe.ensure((icao) => selectAircraft(icao));
    } catch (err) { toast(err.message, true); return; }
  }
  state.view = view;
  $("#view-2d").classList.toggle("on", view === "2d");
  $("#view-3d").classList.toggle("on", view === "3d");
  $("#map").classList.toggle("off", view === "3d");
  $("#globe").classList.toggle("off", view === "2d");
  if (view === "3d") {
    Globe.setActive(true);
    syncGlobe();
    if (state.selected) Globe.select(state.selected);
  } else {
    Globe.setActive(false);
    state.map.invalidateSize();
  }
}

async function loadPhoto(icao24) {
  try {
    const p = await api(`/aircraft/${icao24}/photo`);
    const box = $("#photo");
    if (!p.available || !box || state.selected !== icao24) return;
    const credit = `Photo : ${esc(p.photographer || "inconnu")} · Planespotters.net`;
    box.innerHTML = `<img src="${esc(p.src)}" alt="Photo de l'aéronef ${esc(icao24)}" referrerpolicy="no-referrer">
      <figcaption>${p.link ? `<a href="${esc(p.link)}" target="_blank" rel="noopener noreferrer">${credit}</a>` : credit}</figcaption>`;
    box.hidden = false;
  } catch { /* photo is optional */ }
}

let liveTimer = null;
function startLive() {
  clearInterval(liveTimer);
  liveTimer = setInterval(async () => {
    if (document.hidden || $("#tab-map")?.hidden) return;
    const q = $("#search-q").value.trim();
    try {
      const params = new URLSearchParams({ limit: "2000" });
      if (q) params.set("q", q);
      state.aircraft = await api(`/aircraft?${params}`);
    } catch { return; }
    renderResults();
    renderMarkers({ keepView: true });
    syncGlobe();
    $("#live-stamp").textContent = `Mis à jour ${new Date().toISOString().slice(11, 19)} UTC`;
  }, 10000);
}

async function selectAircraft(icao24) {
  state.selected = icao24;
  $$("#results li").forEach((li) => li.classList.toggle("sel", li.dataset.icao === icao24));
  state.aircraft.forEach((a) => {
    const m = state.markers.get(a.icao24);
    if (m && a.last_observation) m.setIcon(planeIcon(a.last_observation.heading, a.icao24 === icao24, a.last_observation.baro_altitude, a.alert_count));
  });
  if (state.view === "3d") Globe.select(icao24);
  const detail = $("#detail");
  detail.innerHTML = `<div class="muted">Chargement…</div>`;
  try {
    const [info, traj, anomaly, alerts] = await Promise.all([
      api(`/aircraft/${icao24}`),
      api(`/aircraft/${icao24}/trajectory`),
      api(`/aircraft/${icao24}/anomaly`),
      api(`/alerts?icao24=${icao24}&limit=100`),
    ]);
    state.traj = traj;
    drawTrajectory(traj);
    if (state.view === "3d") Globe.drawTrack(traj.points);
    renderDetail(info, traj, anomaly, alerts);
    loadPhoto(icao24);
  } catch (err) {
    detail.innerHTML = `<div class="error">${esc(err.message)}</div>`;
  }
}

function drawTrajectory(traj) {
  state.trackLayer.clearLayers();
  const pts = traj.points;
  if (!pts.length) return;
  const latlngs = pts.map((p) => [p.lat, p.lon]);
  L.polyline(latlngs, { color: "#ffc107", weight: 2, opacity: 1 }).addTo(state.trackLayer);
  L.circleMarker(latlngs[0], { radius: 5, color: "#4cc38a", fillColor: "#4cc38a", fillOpacity: 1 })
    .bindTooltip("Départ").addTo(state.trackLayer);
  for (const p of pts.filter((q) => q.alert)) {
    L.circleMarker([p.lat, p.lon], { radius: 7, color: "#fff", weight: 1, fillColor: "#ff5a4f", fillOpacity: 1 })
      .bindTooltip(`Alerte · ${fmtTime(p.t)} UTC`).addTo(state.trackLayer);
  }
  state.map.fitBounds(L.latLngBounds(latlngs), { padding: [50, 50], maxZoom: 10 });
}

function renderDetail(info, traj, anomaly, alerts) {
  const o = info.last_observation || {};
  const s = traj.stats;
  const maxScore = anomaly.max_score;
  const alertsHtml = alerts.length
    ? `<ul class="alist">${alerts.map((a) => `
        <li class="${esc(a.severity)}"><b>${esc(a.rule_code)}</b> · ${esc(fmtTime(a.event_time))} ·
        <span class="sev ${esc(a.severity)}">${esc(SEV_LABEL[a.severity])}</span><br>${esc(a.message)}</li>`).join("")}</ul>`
    : `<div class="muted">Aucune alerte pour cet aéronef.</div>`;
  const worst = anomaly.scores.reduce((m, x) => (x.score > (m?.score ?? -1) ? x : m), null);
  $("#detail").innerHTML = `
    <figure id="photo" class="photo" hidden></figure>
    <div class="head"><h2>${esc(info.callsign || info.icao24)}</h2><span class="muted">${esc(info.icao24)}</span></div>
    <div class="muted small">${esc(info.origin_country || "Pays inconnu")} · vu de ${esc(fmtTime(info.first_seen))} à ${esc(fmtTime(info.last_seen))} UTC</div>
    <h3>Paramètres de vol (dernière observation)</h3>
    <dl class="kv">
      <div><dt>Altitude baro.</dt><dd>${num(o.baro_altitude, "m")}</dd></div>
      <div><dt>Vitesse</dt><dd>${num(o.velocity, "m/s")}</dd></div>
      <div><dt>Cap</dt><dd>${num(o.heading, "°")}</dd></div>
      <div><dt>Vitesse verticale</dt><dd>${num(o.vertical_rate, "m/s")}</dd></div>
      <div><dt>Latitude</dt><dd>${num(o.latitude)}</dd></div>
      <div><dt>Longitude</dt><dd>${num(o.longitude)}</dd></div>
    </dl>
    <h3>Statistiques de vol</h3>
    <dl class="kv">
      <div><dt>Points</dt><dd>${s.points}</dd></div>
      <div><dt>Durée</dt><dd>${fmtDuration(s.duration_s)}</dd></div>
      <div><dt>Distance</dt><dd>${num(s.distance_km, "km")}</dd></div>
      <div><dt>Alt. min / moy / max</dt><dd>${num(s.altitude_min)} / ${num(s.altitude_avg)} / ${num(s.altitude_max)}</dd></div>
      <div><dt>Vitesse moy.</dt><dd>${num(s.speed_avg, "m/s")}</dd></div>
      <div><dt>Vitesse max</dt><dd>${num(s.speed_max, "m/s")}</dd></div>
    </dl>
    <h3>Altitude et vitesse</h3>
    <div class="chartbox"><canvas id="chart-flight"></canvas></div>
    <h3>Score d'anomalie (IA)</h3>
    <div class="score">
      <b>${nf.format(maxScore)}</b>
      <div class="meter"><span class="${maxScore >= anomaly.threshold ? "hot" : ""}" style="width:${Math.round(maxScore * 100)}%"></span></div>
      <span class="muted small">${anomaly.anomalies} anomalie(s)</span>
    </div>
    ${worst && worst.main_feature ? `<div class="muted small">Pic : ${esc(FEATURE_LABEL[worst.main_feature] || worst.main_feature)} (${esc(fmtTime(worst.t))} UTC)</div>` : ""}
    <h3>Alertes de l'aéronef (${alerts.length})</h3>
    ${alertsHtml}`;
  drawFlightChart(traj.points);
}

function themeColors() {
  return { grid: "rgba(139,147,161,.16)", tick: "#8b93a1", text: "#e8eaee" };
}

function drawFlightChart(points) {
  state.charts.flight?.destroy();
  const c = themeColors();
  const labels = points.map((p) => fmtTime(p.t).slice(11, 16));
  state.charts.flight = new Chart($("#chart-flight"), {
    type: "line",
    data: {
      labels,
      datasets: [
        { label: "Altitude (m)", data: points.map((p) => p.altitude), borderColor: "#ffc107", yAxisID: "y", pointRadius: points.map((p) => (p.alert ? 5 : 0)), pointBackgroundColor: "#ff5a4f", tension: 0.2 },
        { label: "Vitesse (m/s)", data: points.map((p) => p.speed), borderColor: "#c9d1de", yAxisID: "y1", pointRadius: points.map((p) => (p.alert ? 5 : 0)), pointBackgroundColor: "#ff5a4f", tension: 0.2 },
      ],
    },
    options: {
      responsive: true, maintainAspectRatio: false, animation: false,
      interaction: { mode: "index", intersect: false },
      plugins: { legend: { labels: { color: c.text } } },
      scales: {
        x: { ticks: { color: c.tick, maxTicksLimit: 5, maxRotation: 0 }, grid: { color: c.grid } },
        y: { position: "left", ticks: { color: "#ffc107" }, grid: { color: c.grid } },
        y1: { position: "right", ticks: { color: "#c9d1de" }, grid: { drawOnChart: false } },
      },
    },
  });
}

/* ---------- alerts ---------- */
async function loadAlerts() {
  const params = new URLSearchParams({ limit: "2000" });
  const filters = { icao24: $("#f-icao").value.trim(), rule: $("#f-rule").value, severity: $("#f-severity").value, status: $("#f-status").value };
  Object.entries(filters).forEach(([k, v]) => v && params.set(k, v));
  let alerts;
  try { alerts = await api(`/alerts?${params}`); } catch (err) { toast(err.message, true); return; }
  $("#alerts-count").textContent = `${alerts.length} alerte(s)`;
  const body = $("#alerts-table tbody");
  if (!alerts.length) {
    body.innerHTML = `<tr><td colspan="8" class="muted">Aucune alerte.</td></tr>`;
    return;
  }
  body.innerHTML = alerts.map((a) => `
    <tr class="sev-${esc(a.severity)} ${a.status === "acknowledged" ? "ack" : ""}">
      <td class="nowrap">${esc(fmtTime(a.event_time).slice(11))}<br><span class="muted small">${esc(fmtTime(a.event_time).slice(0, 10))}</span></td>
      <td>${esc(a.callsign || "—")}<br><span class="muted small mono">${esc(a.icao24)}</span></td>
      <td class="mono">${esc(a.rule_code)}</td>
      <td class="sev ${esc(a.severity)}">${esc(SEV_LABEL[a.severity])}</td>
      <td class="nowrap"><b>${num(a.observed_value)}</b><br><span class="muted small">seuil ${num(a.threshold)}</span></td>
      <td class="msg muted">${esc(a.message)}</td>
      <td class="nowrap">${a.status === "acknowledged" ? "Acquittée" : "Ouverte"}</td>
      ${isSup() ? `<td><button class="linkbtn" data-ack="${a.id}" data-status="${a.status === "open" ? "acknowledged" : "open"}">${a.status === "open" ? "Acquitter" : "Rouvrir"}</button></td>` : ""}
    </tr>`).join("");
}

async function onAckClick(event) {
  const btn = event.target.closest("[data-ack]");
  if (!btn) return;
  try {
    await api(`/alerts/${btn.dataset.ack}`, { method: "PATCH", body: { status: btn.dataset.status } });
    await loadAlerts();
  } catch (err) { toast(err.message, true); }
}

/* ---------- dashboard ---------- */
function upsertChart(key, canvasId, config) {
  state.charts[key]?.destroy();
  state.charts[key] = new Chart($(canvasId), config);
}

async function loadDashboard() {
  let summary, ai;
  try {
    [summary, ai] = await Promise.all([api("/dashboard/summary"), api("/dashboard/ai-comparison")]);
  } catch (err) { toast(err.message, true); return; }
  const t = summary.totals;
  $("#kpi-aircraft").textContent = nf.format(t.aircraft);
  $("#kpi-observations").textContent = nf.format(t.observations);
  $("#kpi-alerts").textContent = nf.format(t.alerts);
  $("#kpi-open").textContent = nf.format(t.open_alerts);

  const c = themeColors();
  const codes = ["R1", "R2", "R3", "R4", "R5"];
  upsertChart("rules", "#chart-rules", {
    type: "bar",
    data: { labels: codes, datasets: [{ label: "Alertes", data: codes.map((k) => summary.by_rule[k] || 0), backgroundColor: "#ffc107", borderRadius: 0 }] },
    options: { responsive: true, maintainAspectRatio: false, animation: false, plugins: { legend: { display: false } },
      scales: { x: { ticks: { color: c.tick }, grid: { display: false } }, y: { beginAtZero: true, ticks: { color: c.tick, precision: 0 }, grid: { color: c.grid } } } },
  });
  upsertChart("timeline", "#chart-timeline", {
    type: "line",
    data: { labels: summary.timeline.map((b) => fmtTime(b.bucket).slice(11, 16)), datasets: [{ label: "Alertes", data: summary.timeline.map((b) => b.count), borderColor: "#ff5a4f", fill: false, tension: 0.25 }] },
    options: { responsive: true, maintainAspectRatio: false, animation: false, plugins: { legend: { display: false } },
      scales: { x: { ticks: { color: c.tick }, grid: { color: c.grid } }, y: { beginAtZero: true, ticks: { color: c.tick, precision: 0 }, grid: { color: c.grid } } } },
  });

  $("#top-table tbody").innerHTML = summary.top_aircraft.length
    ? summary.top_aircraft.map((a) => `<tr><td>${esc(a.icao24)}</td><td>${esc(a.callsign || "—")}</td><td><b>${a.alerts}</b></td></tr>`).join("")
    : `<tr><td colspan="3" class="muted">Aucune donnée</td></tr>`;

  const maxSev = Math.max(1, ...Object.values(summary.by_severity));
  $("#severity-bars").innerHTML = ["critical", "high", "medium"].map((k) => {
    const n = summary.by_severity[k] || 0;
    return `<div class="bar-row"><span>${SEV_LABEL[k]}</span><div class="bar"><span style="width:${(n / maxSev) * 100}%;background:${SEV_COLOR[k]}"></span></div><b>${n}</b></div>`;
  }).join("");

  $("#latest-table tbody").innerHTML = summary.latest_alerts.length
    ? summary.latest_alerts.map((a) => `<tr><td>${esc(fmtTime(a.event_time))}</td><td>${esc(a.callsign || a.icao24)}</td><td><b>${esc(a.rule_code)}</b></td><td><span class="sev ${esc(a.severity)}">${esc(SEV_LABEL[a.severity])}</span></td><td class="msg">${esc(a.message)}</td></tr>`).join("")
    : `<tr><td colspan="5" class="muted">Aucune alerte</td></tr>`;

  const labels = { both: "Règles + IA", rules_only: "Règles seules", ai_only: "IA seule", neither: "Aucun" };
  $("#ai-grid").innerHTML = Object.entries(labels).map(([k, label]) =>
    `<div class="ai-cell"><span class="muted small">${label}</span><b>${nf.format(ai.counts[k])}</b></div>`).join("");
}

async function runAction(button, label, path, body) {
  const status = $("#action-status");
  $$(".actions .btn").forEach((b) => { b.disabled = true; });
  status.textContent = `${label}…`;
  try {
    const r = await api(path, { method: "POST", body });
    status.textContent = `${label} : ${r.observations} observations, ${r.aircraft} nouveaux aéronefs, ${r.alerts} alertes.`;
    toast(status.textContent);
    await loadDashboard();
  } catch (err) {
    status.textContent = "";
    toast(err.message, true);
  } finally {
    $$(".actions .btn").forEach((b) => { b.disabled = false; });
  }
}

/* ---------- rules ---------- */
async function loadRules() {
  let rules;
  try { rules = await api("/rules"); } catch (err) { toast(err.message, true); return; }
  $("#rules-table tbody").innerHTML = rules.map((r) => `
    <tr data-code="${esc(r.code)}">
      <td><b>${esc(r.code)}</b></td><td>${esc(r.name)}</td><td class="muted">${esc(r.description)}</td>
      <td><input type="number" min="0.1" step="any" value="${r.threshold}" class="r-threshold" aria-label="Seuil ${esc(r.code)}" style="width:100px"></td>
      <td>${esc(r.unit)}</td>
      <td><input type="checkbox" class="r-enabled" ${r.enabled ? "checked" : ""} aria-label="Active ${esc(r.code)}"></td>
      <td><button class="btn small primary r-save">Enregistrer</button></td>
    </tr>`).join("");
}

async function onRuleSave(event) {
  const btn = event.target.closest(".r-save");
  if (!btn) return;
  const row = btn.closest("tr");
  try {
    await api(`/rules/${row.dataset.code}`, {
      method: "PUT",
      body: { threshold: Number(row.querySelector(".r-threshold").value), enabled: row.querySelector(".r-enabled").checked },
    });
    toast(`Règle ${row.dataset.code} enregistrée.`);
  } catch (err) { toast(err.message, true); }
}

/* ---------- init ---------- */
async function init() {
  $("#auth-form").addEventListener("submit", onAuthSubmit);
  $("#auth-toggle").addEventListener("click", () => setAuthMode(!state.registering));
  $("#logout").addEventListener("click", logout);
  $$(".tab").forEach((t) => t.addEventListener("click", () => showTab(t.dataset.tab)));
  $("#search-form").addEventListener("submit", (e) => { e.preventDefault(); state.selected = null; loadAircraft($("#search-q").value.trim()); });
  $("#results").addEventListener("click", (e) => { const li = e.target.closest("li[data-icao]"); if (li) selectAircraft(li.dataset.icao); });
  $("#alert-filters").addEventListener("submit", (e) => { e.preventDefault(); loadAlerts(); });
  $("#f-reset").addEventListener("click", () => { $("#alert-filters").reset(); loadAlerts(); });
  $("#view-2d").addEventListener("click", () => setView("2d"));
  $("#view-3d").addEventListener("click", () => setView("3d"));
  $("#alerts-table").addEventListener("click", onAckClick);
  $("#rules-table").addEventListener("click", onRuleSave);
  $("#btn-simulate").addEventListener("click", (e) => runAction(e.target, "Simulation", "/ingest/simulate", {}));
  $("#btn-opensky").addEventListener("click", (e) => runAction(e.target, "Ingestion OpenSky", "/ingest/opensky", {}));
  $("#btn-dataset").addEventListener("click", (e) => runAction(e.target, "Chargement du jeu de données", "/ingest/dataset", { max_rows: 200000 }));
  $("#btn-refresh").addEventListener("click", loadDashboard);

  startLive();
  const saved = storeGet("aerosafe.token");
  if (saved) {
    state.token = saved;
    try {
      const me = await api("/auth/me");
      state.role = me.role;
      state.username = me.username;
      enterApp();
      return;
    } catch { /* fall through to login */ }
  }
  setAuthMode(false);
  $("#auth-screen").hidden = false;
}

init();
