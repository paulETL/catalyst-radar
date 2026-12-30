"use strict";
const API = window.CATALYST_API_BASE || "";
const app = document.getElementById("app");
const statusLine = document.getElementById("status-line");
const esc = (s) => String(s ?? "").replace(/[&<>"']/g, (c) => ({"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;","'":"&#39;"}[c]));
const ago = (iso) => {
  const mins = Math.max(0, (Date.now() - new Date(iso)) / 60000);
  if (mins < 60) return `${Math.round(mins)}m ago`;
  if (mins < 1440) return `${Math.round(mins / 60)}h ago`;
  return `${Math.round(mins / 1440)}d ago`;
};

// Labelled demo fallback so the page is never blank if the API is unreachable.
const DEMO = [
  {id:"demo1",title:"Demo: Oil terminal disruption reported in Libya",category:"energy",country:"Libya",occurred_at:new Date().toISOString(),severity:8,nigeria_impact:7.4,confidence:0.45,confidence_label:"low",source_count:1,why_it_matters:"Could affect crude supply, Brent price, Nigerian fuel import cost and FX pressure.",watch_next:"Brent price and pump price over 24-72h.",affected_sectors:["fuel_energy","fx_currency"],is_demo:true,summary:"Demo fallback — API unreachable.",sources:[],timeline:[]},
  {id:"demo2",title:"Demo: Flooding reported in Lokoja after heavy rain",category:"disaster",country:"Nigeria",occurred_at:new Date().toISOString(),severity:7,nigeria_impact:8.5,confidence:0.5,confidence_label:"medium",source_count:2,why_it_matters:"Direct impact on homes, roads and food movement.",watch_next:"River levels and aid response.",affected_sectors:["weather_flooding","food_prices"],is_demo:true,summary:"Demo fallback — API unreachable.",sources:[],timeline:[]},
];

async function api(path, opts) {
  const r = await fetch(API + path, opts);
  if (!r.ok) throw new Error(`API ${r.status}`);
  return r.json();
}

function card(e) {
  return `<article class="card">
    <span class="tag">${esc(e.category)}</span>${e.is_demo ? '<span class="demo">DEMO</span>' : ""}
    <h3><a href="#/event/${esc(e.id)}">${esc(e.title)}</a></h3>
    <p class="meta">${esc(e.country || e.region || "Global")} · ${ago(e.occurred_at)} · ${e.source_count} source(s)</p>
    <div class="scores">
      <span class="pill">Severity <b>${e.severity}/10</b></span>
      <span class="pill">Nigeria impact <b>${e.nigeria_impact}/10</b></span>
      <span class="pill">Confidence <b>${esc(e.confidence_label)}</b></span>
    </div>
    <p>${esc(e.why_it_matters)}</p>
  </article>`;
}

async function viewFeed() {
  const q = document.getElementById("search-input").value.trim();
  const cat = document.getElementById("category-filter").value;
  const hours = document.getElementById("hours-filter").value;
  const params = new URLSearchParams({hours, limit: 60});
  if (q) params.set("q", q);
  if (cat) params.set("category", cat);
  try {
    const data = await api(`/api/feed?${params}`);
    statusLine.textContent = `${data.count} events ranked by severity + Nigeria impact (not just recency).`;
    app.innerHTML = data.events.length
      ? `<div class="grid">${data.events.map(card).join("")}</div>`
      : `<p class="muted">No events match yet. Ingestion runs every 15 minutes; try a wider window.</p>`;
  } catch {
    statusLine.textContent = "Live API unreachable — showing labelled demo events.";
    app.innerHTML = `<div class="grid">${DEMO.map(card).join("")}</div>`;
  }
}

async function viewEvent(id) {
  let e = DEMO.find((d) => d.id === id);
  if (!e) {
    try { e = await api(`/api/events/${encodeURIComponent(id)}`); }
    catch { app.innerHTML = `<p>Event not found. Not-found does not mean it did not happen.</p>`; return; }
  }
  statusLine.textContent = "";
  app.innerHTML = `<article class="card">
    <span class="tag">${esc(e.category)}</span>${e.is_demo ? '<span class="demo">DEMO</span>' : ""}
    <h2>${esc(e.title)}</h2>
    <p class="meta">${esc(e.country || "Global")} · ${new Date(e.occurred_at).toUTCString()} · ${e.source_count} source(s)</p>
    <div class="scores">
      <span class="pill">Severity <b>${e.severity}/10</b></span>
      <span class="pill">Nigeria impact <b>${e.nigeria_impact}/10</b></span>
      <span class="pill">Confidence <b>${esc(e.confidence_label)} (${e.confidence})</b></span>
    </div>
    <h3>What happened</h3><p>${esc(e.summary || "Developing signal; details are still being corroborated.")}</p>
    <h3>Why it matters to Nigeria</h3><p>${esc(e.why_it_matters)}</p>
    <h3>Affected sectors</h3><p>${(e.affected_sectors || []).map((s) => `<span class="tag">${esc(s.replaceAll("_", " "))}</span>`).join("") || "—"}</p>
    <h3>What to watch next</h3><p>${esc(e.watch_next)}</p>
    <h3>Timeline</h3><ul>${(e.timeline || []).map((t) => `<li>${esc(t.at)} — ${esc(t.note)}</li>`).join("") || "<li>First detection</li>"}</ul>
    <h3>Sources</h3><ul>${(e.sources || []).map((s) => `<li>${s.url ? `<a href="${esc(s.url)}" rel="noopener" target="_blank">${esc(s.name)}</a>` : esc(s.name)}</li>`).join("") || "<li>Demo seed</li>"}</ul>
    ${(e.related || []).length ? `<h3>Related events</h3><div class="grid">${e.related.map(card).join("")}</div>` : ""}
  </article>`;
}

async function viewImpact() {
  try {
    const d = await api("/api/nigeria-impact?hours=168");
    statusLine.textContent = "Nigeria exposure by sector, last 7 days.";
    app.innerHTML = `<h2>Nigeria Impact</h2>
      <div class="grid">${d.sectors.map((s) => `<article class="card">
        <h3>${esc(s.sector.replaceAll("_", " "))}</h3>
        <p class="status-${esc(s.status)}"><b>${esc(s.status.toUpperCase())}</b></p>
        <p class="meta">${s.events} events · max impact ${s.max_impact}/10 · avg severity ${s.avg_severity}/10</p>
      </article>`).join("") || '<p class="muted">No sector signals yet.</p>'}</div>
      <h2>Top Nigeria-impact events</h2>
      <div class="grid">${d.top_events.map(card).join("")}</div>`;
  } catch { app.innerHTML = `<p class="muted">API unreachable.</p>`; }
}

async function viewMap() {
  statusLine.textContent = "Event map — marker size = severity, colour = Nigeria impact. No paid tiles.";
  app.innerHTML = `<h2>Map</h2><canvas id="map" width="1000" height="500"></canvas>
    <p class="muted">Equirectangular plot. Click a feed card for detail; markers are approximate event locations.</p>
    <div id="map-list"></div>`;
  let points = [];
  try { points = (await api("/api/map?hours=168")).points; } catch { points = []; }
  const ctx = document.getElementById("map").getContext("2d");
  ctx.strokeStyle = "#24314d";
  for (let lon = -180; lon <= 180; lon += 30) { const x = (lon + 180) / 360 * 1000; ctx.beginPath(); ctx.moveTo(x, 0); ctx.lineTo(x, 500); ctx.stroke(); }
  for (let lat = -90; lat <= 90; lat += 30) { const y = (90 - lat) / 180 * 500; ctx.beginPath(); ctx.moveTo(0, y); ctx.lineTo(1000, y); ctx.stroke(); }
  // Nigeria marker for orientation (~9N, 8E)
  ctx.fillStyle = "#3ecf8e"; ctx.beginPath(); ctx.arc((8 + 180) / 360 * 1000, (90 - 9) / 180 * 500, 5, 0, 7); ctx.fill();
  ctx.fillText("Nigeria", (8 + 180) / 360 * 1000 + 8, (90 - 9) / 180 * 500);
  for (const p of points) {
    const x = (p.longitude + 180) / 360 * 1000, y = (90 - p.latitude) / 180 * 500;
    ctx.fillStyle = p.nigeria_impact >= 7 ? "#ff6b6b" : p.nigeria_impact >= 4 ? "#f5b942" : "#7aa2f7";
    ctx.beginPath(); ctx.arc(x, y, 2 + p.severity, 0, 7); ctx.fill();
  }
  document.getElementById("map-list").innerHTML =
    `<p class="muted">${points.length} mapped events.</p>` +
    points.slice(0, 20).map((p) => `<p><a href="#/event/${esc(p.id)}">${esc(p.title)}</a> <span class="meta">impact ${p.nigeria_impact}/10</span></p>`).join("");
}

async function viewWatchlists() {
  statusLine.textContent = "Follow keywords, categories or countries. Digest preview updates from live events.";
  app.innerHTML = `<h2>Watchlists</h2>
    <form id="wl-form" class="card wl-form">
      <label>Name</label><input name="name" required placeholder="Fuel and FX watch">
      <label>Email for digest (optional for now)</label><input name="email" type="email" placeholder="you@example.com">
      <label>Keywords (comma separated)</label><input name="keywords" placeholder="oil, naira, flood">
      <label>Categories (comma separated)</label><input name="categories" placeholder="energy, economy">
      <label>Countries (comma separated)</label><input name="countries" placeholder="Nigeria, Libya">
      <label>Minimum Nigeria impact</label><input name="min_impact" type="number" min="0" max="10" step="0.5" value="6">
      <p><button type="submit">Create watchlist</button></p>
    </form><div id="wl-list"></div>`;
  const render = async () => {
    try {
      const d = await api("/api/watchlists");
      document.getElementById("wl-list").innerHTML = d.watchlists.map((w) => `<article class="card">
        <h3>${esc(w.name)}</h3>
        <p class="meta">Keywords: ${esc(w.keywords.join(", ") || "any")} · Categories: ${esc(w.categories.join(", ") || "any")} · Min impact ${w.min_impact}</p>
        <p>${w.matching_events.length} matching events now.</p>
        <div class="grid">${w.matching_events.slice(0, 6).map(card).join("")}</div>
        <button data-del="${w.id}">Delete</button></article>`).join("") || '<p class="muted">No watchlists yet.</p>';
      document.querySelectorAll("[data-del]").forEach((b) => b.onclick = async () => {
        await api(`/api/watchlists/${b.dataset.del}`, {method: "DELETE"}); render();
      });
    } catch { document.getElementById("wl-list").innerHTML = '<p class="muted">API unreachable — watchlists need the backend.</p>'; }
  };
  document.getElementById("wl-form").onsubmit = async (ev) => {
    ev.preventDefault();
    const f = new FormData(ev.target);
    const split = (k) => String(f.get(k) || "").split(",").map((s) => s.trim()).filter(Boolean);
    await api("/api/watchlists", {method: "POST", headers: {"Content-Type": "application/json"},
      body: JSON.stringify({name: f.get("name"), email: f.get("email"), keywords: split("keywords"),
        categories: split("categories"), countries: split("countries"),
        min_impact: Number(f.get("min_impact"))})});
    ev.target.reset(); render();
  };
  render();
}

async function viewMethodology() {
  statusLine.textContent = "";
  try {
    const d = await api("/api/methodology");
    app.innerHTML = `<h2>Methodology</h2><article class="card">
      ${Object.entries(d.scores).filter(([k]) => k !== "limits").map(([k, v]) => `<h3>${esc(k.replaceAll("_", " "))}</h3><p>${esc(v)}</p>`).join("")}
      <h3>Sources</h3><ul>${d.sources.map((s) => `<li><b>${esc(s.name)}</b> — ${esc(s.type)} (${esc(s.cost)})</li>`).join("")}</ul>
      <h3>Storage</h3><p>${esc(d.storage)}</p>
      <h3>Limits</h3><ul>${d.scores.limits.map((l) => `<li>${esc(l)}</li>`).join("")}</ul>
    </article>`;
  } catch { app.innerHTML = `<p class="muted">API unreachable.</p>`; }
}

async function viewHealth() {
  statusLine.textContent = "";
  try {
    const d = await api("/api/data-health");
    app.innerHTML = `<h2>Data Health</h2><article class="card">
      <p><b>${d.events_total}</b> events stored (${d.demo_events} demo).</p>
      <h3>Last successful ingestion by source</h3>
      <ul>${Object.entries(d.last_success_by_source).map(([k, v]) => `<li>${esc(k)} — ${esc(v)}</li>`).join("") || "<li>None yet</li>"}</ul>
      <h3>Recent runs</h3>
      <table><tr><th>Source</th><th>Status</th><th>Fetched</th><th>New</th><th>Finished</th><th>Error</th></tr>
      ${d.recent_runs.map((r) => `<tr><td>${esc(r.source)}</td><td>${esc(r.status)}</td><td>${r.fetched}</td><td>${r.stored}</td><td>${esc(r.finished_at || "")}</td><td>${esc(r.error || "")}</td></tr>`).join("")}
      </table></article>`;
  } catch { app.innerHTML = `<p class="muted">API unreachable.</p>`; }
}

function route() {
  const hash = location.hash || "#/";
  const [, page, arg] = hash.split("/");
  if (page === "event") return viewEvent(arg);
  if (page === "impact") return viewImpact();
  if (page === "map") return viewMap();
  if (page === "watchlists") return viewWatchlists();
  if (page === "methodology") return viewMethodology();
  if (page === "health") return viewHealth();
  return viewFeed();
}
document.getElementById("search-form").addEventListener("submit", (e) => {
  e.preventDefault();
  if ((location.hash || "#/") !== "#/") location.hash = "#/"; else viewFeed();
});
window.addEventListener("hashchange", route);
route();
