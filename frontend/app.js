"use strict";
const API = window.CATALYST_API_BASE || "";
const app = document.getElementById("app");
const statusLine = document.getElementById("status-line");
const esc = (s) => String(s ?? "").replace(/[&<>"']/g, (c) => ({"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;","'":"&#39;"}[c]));

document.getElementById("today-line").textContent =
  new Intl.DateTimeFormat("en-NG", {weekday:"long", day:"numeric", month:"long", year:"numeric", timeZone:"Africa/Lagos"})
    .format(new Date()) + " · Lagos briefing";

function ago(iso) {
  const mins = Math.max(0, (Date.now() - new Date(iso)) / 60000);
  if (mins < 2) return "just now";
  if (mins < 60) return `${Math.round(mins)} minutes ago`;
  if (mins < 1440) { const h = Math.round(mins / 60); return `${h} hour${h === 1 ? "" : "s"} ago`; }
  const d = Math.round(mins / 1440); return `${d} day${d === 1 ? "" : "s"} ago`;
}
function fullDate(iso) {
  const d = new Date(iso);
  if (Number.isNaN(d)) return "";
  return new Intl.DateTimeFormat("en-NG", {day:"numeric", month:"long", year:"numeric",
    hour:"numeric", minute:"2-digit", timeZone:"Africa/Lagos"}).format(d) + " WAT";
}
function scoreLabel(v) {
  if (v >= 8.5) return "very high"; if (v >= 7) return "high";
  if (v >= 5) return "moderate"; if (v >= 3) return "low"; return "very low";
}
function confidenceLabel(v) {
  if (v >= 0.75) return "well supported"; if (v >= 0.5) return "partly supported";
  return "early report";
}
const CATEGORY_LABELS = {energy:"Energy and fuel",economy:"Money and economy",conflict:"Security",
  disaster:"Disaster and weather",health:"Health",politics:"Politics and government",
  transport:"Transport and trade routes",food:"Food and farming",technology:"Technology",world:"World"};
const SECTOR_LABELS = {fuel_energy:"fuel and electricity",fx_currency:"the naira and prices",
  food_prices:"food prices",imports_shipping:"imports and shipping",security:"security",
  weather_flooding:"weather and flooding",policy_government:"government and policy",
  travel_diaspora:"travel and Nigerians abroad",health:"health and hospitals"};

/* Normalise both the new API and any older payload into plain English. */
function normalise(e) {
  const headline = e.headline || e.title || "Development reported";
  const location = e.location_label || e.region || e.country_label || e.country || "Location not specified";
  const status = e.status_label || e.reporting_label || (e.is_demo ? "Demo example" : "One outlet reports");
  return {
    ...e, headline, location,
    categoryLabel: e.category_label || CATEGORY_LABELS[e.category] || "World",
    summary: e.plain_summary || e.summary || "Details are still being gathered.",
    why: e.why_nigeria || e.why_it_matters || "Kept in World Watch because no direct Nigeria consequence has been established.",
    watch: e.watch_next_plain || e.watch_next || "Watch for stronger confirmation.",
    unconfirmed: e.what_is_unconfirmed || "Details may change as more reporting comes in.",
    status,
    statusClass: status.startsWith("Official") ? "status-official"
      : status.startsWith("Multiple") ? "status-wide" : "status-reported",
    publisherNames: e.publisher_names || [],
    publisherCount: e.publisher_count || (e.publisher_names || []).length || 1,
    scope: e.briefing_scope || "main",
    impactLabel: e.impact_label || scoreLabel(Number(e.nigeria_impact || 0)),
    severityLabel: e.severity_label || scoreLabel(Number(e.severity || 0)),
    confidenceText: e.confidence_label_plain || confidenceLabel(Number(e.confidence || 0)),
    sectors: e.affected_sector_labels || (e.affected_sectors || []).map((s) => SECTOR_LABELS[s] || s.replaceAll("_", " ")),
    publisher: e.source_label || (e.sources && e.sources[0] && (e.sources[0].publisher || e.sources[0].name)) || "Source",
  };
}

const DEMO = [
  normalise({id:"demo1",headline:"Oil terminal disruption reported in Libya",category:"energy",
    location_label:"Libya",occurred_at:new Date().toISOString(),severity:8,nigeria_impact:7.4,confidence:.45,
    source_count:1,is_demo:true,status_label:"Demo example",
    plain_summary:"Example story shown only because live reporting could not be loaded.",
    why_nigeria:"A real disruption like this could affect crude supply, fuel import costs and pressure on the naira.",
    watch_next_plain:"Watch fuel prices and any official Nigerian response.",
    what_is_unconfirmed:"This is not a live report.",sources:[],timeline:[],affected_sectors:["fuel_energy"]}),
  normalise({id:"demo2",headline:"Flooding reported in Lokoja after heavy rain",category:"disaster",
    location_label:"Lokoja, Nigeria",occurred_at:new Date().toISOString(),severity:7,nigeria_impact:8.5,confidence:.5,
    source_count:2,is_demo:true,status_label:"Demo example",
    plain_summary:"Example story shown only because live reporting could not be loaded.",
    why_nigeria:"Flooding there can affect homes, roads and food movement.",
    watch_next_plain:"Watch river levels, displaced families and aid efforts.",
    what_is_unconfirmed:"This is not a live report.",sources:[],timeline:[],affected_sectors:["weather_flooding"]}),
];

async function api(path, opts) {
  const r = await fetch(API + path, opts);
  if (!r.ok) throw new Error(`API ${r.status}`);
  return r.json();
}
function setNav(page) {
  document.querySelectorAll("[data-nav]").forEach((a) => {
    if (a.dataset.nav === page) a.setAttribute("aria-current", "page");
    else a.removeAttribute("aria-current");
  });
}
function loading(title, text) {
  app.innerHTML = `<section class="loading" aria-busy="true"><h2>${esc(title)}</h2><p>${esc(text)}</p>
    <div class="skeleton mid"></div><div class="skeleton"></div><div class="skeleton short"></div></section>`;
}
function errorBox(title, text) {
  return `<section class="error-box"><h2>${esc(title)}</h2><p>${esc(text)}</p>
    <p><a href="#/">Return to the briefing</a> or try again in a few minutes.</p></section>`;
}
function assessment(e, compact = false) {
  return `<dl class="assessment" aria-label="How Catalyst Radar judges this story">
    <div><dt>Importance for Nigeria</dt><dd><span class="score">${Number(e.nigeria_impact).toFixed(1)}/10</span>
      <span class="score-label">${esc(e.impactLabel)}</span>
      ${compact ? "" : `<span class="meaning">How much this could matter for people, prices, safety or services in Nigeria.</span>`}</dd></div>
    <div><dt>How serious</dt><dd><span class="score">${Number(e.severity).toFixed(1)}/10</span>
      <span class="score-label">${esc(e.severityLabel)}</span>
      ${compact ? "" : `<span class="meaning">How serious the event itself appears to be, wherever it happened.</span>`}</dd></div>
    <div><dt>How well supported</dt><dd><span class="score-label">${esc(e.confidenceText)}</span>
      ${compact ? "" : `<span class="meaning">How strong the reporting is so far. It is not a guarantee that every detail is correct.</span>`}</dd></div>
  </dl>`;
}
function metaLine(e) {
  return `<p class="story-meta"><span class="subject">${esc(e.categoryLabel)}</span> · ${esc(e.location)} · ${ago(e.occurred_at)}</p>`;
}
function reportingLine(e) {
  const names = e.publisherNames.length ? e.publisherNames.join(", ") : e.publisher;
  return `<p class="byline reporting-line"><strong>${esc(e.status)}:</strong> ${esc(names)}</p>`;
}
function leadStory(e) {
  return `<article class="lead">
    <p class="kicker">Lead signal</p>
    ${metaLine(e)}
    <h2><a href="#/event/${esc(e.id)}">${esc(e.headline)}</a></h2>
    <p class="standfirst">${esc(e.summary)}</p>
    ${reportingLine(e)}
    <p class="byline">First seen ${ago(e.first_seen_at || e.occurred_at)}</p>
    <div class="why-box"><h3>Why Nigeria should care</h3><p>${esc(e.why)}</p></div>
    ${assessment(e)}
    <p><a href="#/event/${esc(e.id)}"><strong>Read the full briefing on this story</strong></a></p>
  </article>`;
}
function rankedStory(e, index) {
  return `<li>
    <div class="rank" aria-hidden="true">${index}</div>
    <article>
      ${metaLine(e)}
      <h3><a href="#/event/${esc(e.id)}">${esc(e.headline)}</a></h3>
      <p>${esc(e.summary)}</p>
      <p class="why"><strong>Why it matters:</strong> ${esc(e.why)}</p>
      ${reportingLine(e)}
    </article>
    <aside class="mini-assessment" aria-label="Assessment">
      <p>Importance for Nigeria<br><b>${Number(e.nigeria_impact).toFixed(1)}/10 · ${esc(e.impactLabel)}</b></p>
      <p>How serious<br><b>${Number(e.severity).toFixed(1)}/10 · ${esc(e.severityLabel)}</b></p>
      <p>Support<br><b>${esc(e.confidenceText)}</b></p>
    </aside>
  </li>`;
}
function storyBlock(e) {
  return `<article class="story">
    ${metaLine(e)}
    <h3><a href="#/event/${esc(e.id)}">${esc(e.headline)}</a></h3>
    <p>${esc(e.summary)}</p>
    <p><strong>Why it matters:</strong> ${esc(e.why)}</p>
    ${reportingLine(e)}
    ${assessment(e, true)}
  </article>`;
}
function exposureRail(sectors) {
  if (!sectors || !sectors.length) {
    return `<aside class="rail"><h2>Nigeria exposure</h2>
      <p class="rail-intro">No clear sector pressure is showing in the current briefing.</p></aside>`;
  }
  const stateLabel = {critical:"Needs close attention",elevated:"Elevated",watch:"Watch",calm:"Calm"};
  return `<aside class="rail" aria-label="Nigeria exposure by area">
    <h2>Nigeria exposure</h2>
    <p class="rail-intro">Where current developments could be felt first. This is a reading guide, not a forecast.</p>
    <ul class="exposure">
      ${sectors.slice(0, 8).map((s) => `<li>
        <span class="sector">${esc(s.sector_label || SECTOR_LABELS[s.sector] || s.sector.replaceAll("_", " "))}
          <span class="detail">${s.events} ${s.events === 1 ? "story" : "stories"} · strongest importance ${Number(s.max_impact).toFixed(1)}/10 (${scoreLabel(s.max_impact)})</span></span>
        <span class="state state-${esc(s.status)}">${esc(s.status_label || stateLabel[s.status] || s.status)}</span>
      </li>`).join("")}
    </ul>
    <p class="rail-note"><a href="#/impact">See the full Nigeria exposure page</a></p>
  </aside>`;
}
function briefingSummary(events) {
  if (!events.length) return "";
  const [first, second, third] = events;
  let text = `The story to read first is <strong>${esc(first.headline)}</strong>. ${esc(first.why)}`;
  if (second) text += ` Also in the briefing: <strong>${esc(second.headline)}</strong>.`;
  if (third) text += ` And <strong>${esc(third.headline)}</strong>.`;
  return text;
}

async function viewFeed() {
  setNav("feed");
  const q = document.getElementById("search-input").value.trim();
  const cat = document.getElementById("category-filter").value;
  const hours = document.getElementById("hours-filter").value;
  const params = new URLSearchParams({hours, limit: 60});
  if (q) params.set("q", q);
  if (cat) params.set("category", cat);
  loading("Preparing your briefing", "Grouping duplicate reports and putting the most important developments first.");
  statusLine.textContent = "Checking the latest reporting…";
  try {
    const [data, impact] = await Promise.all([
      api(`/api/feed?${params}`),
      api(`/api/nigeria-impact?hours=${hours}`).catch(() => ({sectors: []})),
    ]);
    const events = data.events.map(normalise);
    const worldWatch = (data.world_watch || []).map(normalise);
    const filtered = q || cat;
    const briefingCount = filtered ? events.length : Math.min(events.length, 10);
    statusLine.textContent = events.length
      ? filtered
        ? `${events.length} matching ${events.length === 1 ? "story" : "stories"}, ordered by importance for Nigeria, seriousness and support.`
        : `Top ${briefingCount} briefing from ${events.length} tracked main ${events.length === 1 ? "story" : "stories"}, balanced across subjects so repetitive local incidents do not bury national stories.`
      : "No stories match this search yet.";
    if (!events.length) {
      app.innerHTML = `<section class="empty"><h2>Nothing matches yet</h2>
        <p>That does not mean nothing happened. Try a wider time period, a different subject, or a simpler search word.</p>
        <p><button class="button-quiet" id="empty-clear">Clear search and filters</button></p></section>`;
      document.getElementById("empty-clear").onclick = clearSearch;
      return;
    }
    const [lead, ...rest] = events;
    // First screen is a tight briefing: lead + nine ranked stories.
    // Everything else follows under More developments.
    const ranked = rest.slice(0, filtered ? 11 : 9);
    const more = rest.slice(filtered ? 11 : 9);
    app.innerHTML = `
      <section class="briefing-head">
        <p class="kicker">${filtered ? "Search results" : "Today's briefing"}</p>
        <h1 class="page-title">${filtered ? "What we found" : "What Nigeria should know now"}</h1>
        <p class="briefing-summary">${briefingSummary(events)}</p>
        <p class="byline">Only developments with a concrete Nigeria consequence enter this briefing. Publisher strength is shown on every story: official record, multiple outlets, one outlet, or developing.</p>
      </section>
      <div class="front-grid">
        <div>${leadStory(lead)}</div>
        ${exposureRail(impact.sectors)}
      </div>
      ${ranked.length ? `<section>
        <div class="section-head"><h2>Next in the briefing</h2><p>Ranked, not just newest first</p></div>
        <ol class="ranked">${ranked.map((e, i) => rankedStory(e, i + 2)).join("")}</ol>
      </section>` : ""}
      ${more.length ? `<section>
        <div class="section-head"><h2>More developments</h2><p>Still tracked, lower immediate importance</p></div>
        <div class="more-grid">${more.map(storyBlock).join("")}</div>
      </section>` : ""}
      ${worldWatch.length && !filtered ? `<section class="world-watch">
        <div class="section-head"><h2>World Watch</h2><p>Notable abroad, kept out of the main Nigeria briefing</p></div>
        <p class="dek">These items are tracked for escalation, but no direct Nigeria consequence has been established. Routine distant earthquakes and low-impact world stories do not lead this site.</p>
        <div class="more-grid">${worldWatch.map(storyBlock).join("")}</div>
      </section>` : ""}`;
  } catch {
    statusLine.textContent = "Live reporting could not be loaded. Showing clearly labelled examples only.";
    app.innerHTML = `<section class="error-box"><h2>Live briefing unavailable</h2>
      <p>We could not reach the Catalyst Radar data service. The examples below show the layout only; they are not live news.</p></section>
      <div class="more-grid">${DEMO.map(storyBlock).join("")}</div>`;
  }
}

async function viewEvent(id) {
  setNav("feed");
  loading("Opening the story", "Bringing together the reported facts, Nigeria consequence and publisher links.");
  let raw = DEMO.find((d) => d.id === id);
  if (!raw) {
    try { raw = await api(`/api/events/${encodeURIComponent(id)}`); }
    catch {
      statusLine.textContent = "That story could not be opened.";
      app.innerHTML = errorBox("Story not found", "The link may be old, or the story may have been grouped into a newer briefing item. Not finding it here does not mean it did not happen.");
      return;
    }
  }
  const e = normalise(raw);
  statusLine.textContent = `${e.status}: ${e.publisherNames.join(", ") || e.publisher}.`;
  const sources = (raw.sources || []).map((s) => {
    const name = s.publisher || s.name || "Source";
    return `<li>${s.url ? `<a href="${esc(s.url)}" rel="noopener" target="_blank">${esc(name)} — read the original report</a>` : esc(name)}
      ${s.seen_at ? `<br><span class="byline">Picked up ${fullDate(s.seen_at)}</span>` : ""}</li>`;
  }).join("");
  const timeline = (raw.timeline || []).map((t) =>
    `<li><time datetime="${esc(t.at)}">${fullDate(t.at)}</time><br>${esc(t.note)}</li>`).join("");
  const related = (raw.related || []).map(normalise);
  app.innerHTML = `<article class="article">
    <p class="kicker">${esc(e.categoryLabel)} briefing</p>
    ${metaLine(e)}
    <h1>${esc(e.headline)}</h1>
    <p class="standfirst">${esc(e.summary)}</p>
    <p class="byline">Location: ${esc(e.location)} · Time picked up: ${fullDate(e.occurred_at)}</p>
    ${reportingLine(e)}
    <p>${esc(raw.status_note || "Publisher strength is shown above; specific checks still needed are listed below.")}</p>
    ${assessment(e)}
    <div class="know-grid">
      <section class="know"><h2>What we know</h2><p>${esc(e.summary)}</p>
        <p><strong>Where:</strong> ${esc(e.location)}.</p>
        <p><strong>Areas that could feel it:</strong> ${esc(e.sectors.join(", ") || "not clear yet")}.</p></section>
      <section class="know dont-know"><h2>What still needs checking</h2><p>${esc(e.unconfirmed)}</p></section>
    </div>
    <h2>Why Nigeria should care</h2><p>${esc(e.why)}</p>
    <h2>What to watch next</h2><p>${esc(e.watch)}</p>
    <h2>How this story developed</h2>
    ${timeline ? `<ol class="timeline">${timeline}</ol>` : "<p>Only the first report has been picked up so far.</p>"}
    <h2>Sources</h2>
    ${sources ? `<ul class="source-list">${sources}</ul>` : "<p>No source link is available for this example.</p>"}
    <p class="byline">Reports of the same story from different publishers are grouped here, so corroboration strengthens one briefing item instead of repeating it.</p>
    ${related.length ? `<section class="related"><h2>Related developments</h2>
      <div class="more-grid">${related.map(storyBlock).join("")}</div></section>` : ""}
  </article>`;
}

async function viewImpact() {
  setNav("impact");
  loading("Checking Nigeria exposure", "Looking at where current developments could be felt first.");
  try {
    const d = await api("/api/nigeria-impact?hours=168");
    const events = (d.top_events || []).map(normalise);
    statusLine.textContent = "Nigeria exposure over the past 7 days.";
    const stateLabel = {critical:"Needs close attention",elevated:"Elevated",watch:"Watch",calm:"Calm"};
    const meaning = {critical:"A current story could matter a great deal here. Read it first.",
      elevated:"There is a clear reason to keep watching this area.",
      watch:"No immediate hit is clear, but the situation could change.",
      calm:"Nothing in the current briefing points to immediate pressure here."};
    app.innerHTML = `
      <section class="briefing-head">
        <p class="kicker">Nigeria exposure</p>
        <h1 class="page-title">Where pressure could be felt first</h1>
        <p class="dek">This page groups the past week’s stories by the part of Nigerian life they could affect: fuel, food, security, the naira, imports, health, weather, government and travel.</p>
      </section>
      ${d.sectors.length ? `<table class="exposure-table">
        <thead><tr><th>Area</th><th>Current reading</th><th>What it means</th><th>Stories</th></tr></thead>
        <tbody>${d.sectors.map((s) => `<tr>
          <td class="sector-name">${esc(s.sector_label || SECTOR_LABELS[s.sector] || s.sector.replaceAll("_", " "))}</td>
          <td><span class="state state-${esc(s.status)}">${esc(s.status_label || stateLabel[s.status])}</span><br>
            Strongest importance ${Number(s.max_impact).toFixed(1)}/10 (${scoreLabel(s.max_impact)})</td>
          <td>${esc(meaning[s.status] || "")}</td>
          <td>${s.events}</td></tr>`).join("")}</tbody></table>`
        : `<section class="empty"><h2>No clear exposure yet</h2><p>The current briefing does not point to pressure in a specific area.</p></section>`}
      <section>
        <div class="section-head"><h2>Stories driving this reading</h2><p>Highest importance for Nigeria first</p></div>
        ${events.length ? `<ol class="ranked">${events.slice(0, 12).map((e, i) => rankedStory(e, i + 1)).join("")}</ol>`
          : "<p>No stories are available yet.</p>"}
      </section>`;
  } catch {
    statusLine.textContent = "Nigeria exposure could not be loaded.";
    app.innerHTML = errorBox("Exposure page unavailable", "We could not reach the data service. Please try again shortly.");
  }
}

async function viewMap() {
  setNav("map");
  statusLine.textContent = "Map of the past 7 days. Nigeria is marked for orientation.";
  app.innerHTML = `
    <section class="briefing-head">
      <p class="kicker">Map</p>
      <h1 class="page-title">Where developments were reported</h1>
      <p class="dek">Each circle is one grouped story. Bigger circles are more serious. Red means high importance for Nigeria, amber means moderate, and blue means lower direct importance.</p>
    </section>
    <div class="map-wrap"><canvas id="map" width="1120" height="560" role="img"
      aria-label="World map showing reported event locations"></canvas></div>
    <div class="map-legend">
      <span><span class="legend-dot" style="background:#9e1b1b"></span>High importance for Nigeria</span>
      <span><span class="legend-dot" style="background:#c47b00"></span>Moderate importance</span>
      <span><span class="legend-dot" style="background:#1d4e6b"></span>Lower direct importance</span>
      <span><span class="legend-dot" style="background:#175c36"></span>Nigeria</span>
    </div>
    <div id="map-list"><p>Loading mapped stories…</p></div>`;
  let points = [];
  try { points = (await api("/api/map?hours=168")).points.map(normalise); }
  catch { document.getElementById("map-list").innerHTML = errorBox("Map data unavailable", "We could not load event locations."); }
  const canvas = document.getElementById("map");
  if (!canvas) return;
  const ctx = canvas.getContext("2d");
  ctx.fillStyle = "#efe8d6"; ctx.fillRect(0, 0, 1120, 560);
  ctx.strokeStyle = "#cfc3a6"; ctx.lineWidth = 1;
  ctx.fillStyle = "#6b6252"; ctx.font = "13px Georgia";
  for (let lon = -180; lon <= 180; lon += 30) {
    const x = (lon + 180) / 360 * 1120;
    ctx.beginPath(); ctx.moveTo(x, 0); ctx.lineTo(x, 560); ctx.stroke();
  }
  for (let lat = -60; lat <= 60; lat += 30) {
    const y = (90 - lat) / 180 * 560;
    ctx.beginPath(); ctx.moveTo(0, y); ctx.lineTo(1120, y); ctx.stroke();
  }
  ctx.strokeStyle = "#191510"; ctx.beginPath();
  ctx.moveTo(0, 280); ctx.lineTo(1120, 280); ctx.stroke();
  ctx.fillText("Equator", 12, 272);
  const nx = (8 + 180) / 360 * 1120, ny = (90 - 9) / 180 * 560;
  ctx.fillStyle = "#175c36"; ctx.beginPath(); ctx.arc(nx, ny, 7, 0, 7); ctx.fill();
  ctx.font = "bold 16px Georgia"; ctx.fillText("Nigeria", nx + 11, ny + 5);
  for (const p of points) {
    if (p.latitude == null || p.longitude == null) continue;
    const x = (Number(p.longitude) + 180) / 360 * 1120;
    const y = (90 - Number(p.latitude)) / 180 * 560;
    ctx.fillStyle = p.nigeria_impact >= 7 ? "#9e1b1b" : p.nigeria_impact >= 4.5 ? "#c47b00" : "#1d4e6b";
    ctx.globalAlpha = .82;
    ctx.beginPath(); ctx.arc(x, y, 4 + Number(p.severity || 0) * .75, 0, 7); ctx.fill();
    ctx.globalAlpha = 1;
  }
  const list = document.getElementById("map-list");
  if (list && points.length) {
    list.innerHTML = `<div class="section-head"><h2>Mapped stories</h2><p>${points.length} grouped ${points.length === 1 ? "story" : "stories"}</p></div>
      <ol class="ranked">${points.slice(0, 15).map((e, i) => rankedStory(e, i + 1)).join("")}</ol>`;
  } else if (list) {
    list.innerHTML = `<section class="empty"><h2>No mapped stories yet</h2><p>Stories without a reliable location are kept in the briefing but left off the map.</p></section>`;
  }
}

async function viewWatchlists() {
  setNav("watchlists");
  statusLine.textContent = "Watchlists show which current stories match what you care about.";
  app.innerHTML = `
    <section class="briefing-head">
      <p class="kicker">Watchlists</p>
      <h1 class="page-title">Follow what matters to you</h1>
      <p class="dek">Create a watch for subjects such as fuel, flooding, the naira or a place. Catalyst Radar will show matching stories from the current briefing.</p>
    </section>
    <form id="wl-form" class="form-panel">
      <h2>Create a watchlist</h2>
      <label for="wl-name">Name</label>
      <input id="wl-name" name="name" required placeholder="Fuel and naira watch">
      <label for="wl-email">Email for a future digest (optional)</label>
      <input id="wl-email" name="email" type="email" placeholder="you@example.com">
      <p class="form-help">Email delivery is not switched on yet. For now, matches appear on this page.</p>
      <label for="wl-keywords">Words to watch</label>
      <input id="wl-keywords" name="keywords" placeholder="oil, naira, flood">
      <p class="form-help">Separate words with commas.</p>
      <label for="wl-categories">Subjects</label>
      <input id="wl-categories" name="categories" placeholder="energy, economy, health">
      <label for="wl-countries">Places</label>
      <input id="wl-countries" name="countries" placeholder="Nigeria, Libya, Kaduna">
      <label for="wl-impact">Only show stories with Nigeria importance at least</label>
      <select id="wl-impact" name="min_impact">
        <option value="0">Any importance</option>
        <option value="4.5">Moderate or higher (4.5/10)</option>
        <option value="7" selected>High or higher (7/10)</option>
        <option value="8.5">Very high only (8.5/10)</option>
      </select>
      <p><button class="button-primary" type="submit">Create watchlist</button></p>
      <p id="wl-message" role="status"></p>
    </form>
    <div id="wl-list"><p>Loading your watchlists…</p></div>`;
  const render = async () => {
    const list = document.getElementById("wl-list");
    try {
      const d = await api("/api/watchlists");
      if (!d.watchlists.length) {
        list.innerHTML = `<section class="empty"><h2>No watchlists yet</h2><p>Create one above and matching stories will appear here.</p></section>`;
        return;
      }
      list.innerHTML = d.watchlists.map((w) => {
        const matches = (w.matching_events || []).map(normalise);
        return `<section class="watchlist">
          <h3>${esc(w.name)}</h3>
          <p class="byline">Watching: ${esc(w.keywords.join(", ") || "any words")} · Subjects: ${esc(w.categories.join(", ") || "any")} · Places: ${esc(w.countries.join(", ") || "anywhere")} · Nigeria importance at least ${w.min_impact}/10</p>
          <p><strong>${matches.length}</strong> matching ${matches.length === 1 ? "story" : "stories"} in the current briefing.</p>
          ${matches.length ? `<div class="more-grid">${matches.slice(0, 6).map(storyBlock).join("")}</div>`
            : "<p>Nothing matches right now. That can change as new reporting arrives.</p>"}
          <p><button class="button-quiet" data-del="${w.id}">Delete this watchlist</button></p>
        </section>`;
      }).join("");
      list.querySelectorAll("[data-del]").forEach((b) => b.onclick = async () => {
        await api(`/api/watchlists/${b.dataset.del}`, {method:"DELETE"}); render();
      });
    } catch {
      list.innerHTML = errorBox("Watchlists unavailable", "Watchlists need the Catalyst Radar data service, which could not be reached.");
    }
  };
  document.getElementById("wl-form").onsubmit = async (ev) => {
    ev.preventDefault();
    const f = new FormData(ev.target);
    const split = (k) => String(f.get(k) || "").split(",").map((s) => s.trim()).filter(Boolean);
    const message = document.getElementById("wl-message");
    try {
      await api("/api/watchlists", {method:"POST", headers:{"Content-Type":"application/json"},
        body: JSON.stringify({name:f.get("name"), email:f.get("email"), keywords:split("keywords"),
          categories:split("categories"), countries:split("countries"),
          min_impact:Number(f.get("min_impact"))})});
      ev.target.reset();
      message.textContent = "Watchlist created. Matching stories are below.";
      render();
    } catch { message.textContent = "The watchlist could not be created. Please try again."; }
  };
  render();
}

async function viewMethodology() {
  setNav("methodology");
  statusLine.textContent = "How Catalyst Radar decides what earns a place in the Nigeria briefing.";
  loading("How we judge", "Loading the plain-English explanation.");
  try {
    const d = await api("/api/methodology");
    const titles = {severity:"How serious is it?",confidence:"How well supported is it?",
      nigeria_impact:"How much could it matter to Nigeria?",ranking:"Why is this story first?",
      deduplication:"Why is the same story not repeated?"};
    app.innerHTML = `
      <section class="briefing-head">
        <p class="kicker">How we judge</p>
        <h1 class="page-title">No black box. No pretending.</h1>
        <p class="dek">Catalyst Radar admits only stories with a concrete Nigeria consequence to the main briefing, groups corroborating publishers, and names the specific details still to check.</p>
      </section>
      <div class="method-grid">
        ${Object.entries(d.scores).filter(([k]) => k !== "limits").map(([k, v]) => `
          <section class="method-item"><h3>${esc(titles[k] || k.replaceAll("_", " "))}</h3><p>${esc(v)}</p></section>`).join("")}
        <section class="method-item"><h3>Where stories come from</h3>
          <ul>${d.sources.map((s) => `<li><strong>${esc(s.name)}</strong> — ${esc(s.type)}</li>`).join("")}</ul>
          <p>Every story shows its reporting strength: official record, multiple outlets report, one outlet reports, or developing. Uncertainty is specific to the story, not a blanket warning on every card.</p></section>
      </div>
      <section class="note-box"><h3>Important limits</h3>
        <ul>${(d.scores.limits || []).map((l) => `<li>${esc(l)}</li>`).join("")}</ul>
        <p>${esc(d.storage || "")}</p></section>`;
  } catch {
    app.innerHTML = errorBox("Explanation unavailable", "We could not load the methodology from the data service.");
  }
}

async function viewHealth() {
  setNav("health");
  statusLine.textContent = "Checking whether the briefing data is fresh.";
  loading("Data health", "Checking the latest successful update from each source.");
  try {
    const d = await api("/api/data-health");
    const sourceNames = {"GDELT":"Global news signals","USGS":"USGS earthquake feed","NASA EONET":"NASA natural-events feed"};
    const sourceLabel = (name) => sourceNames[name] || String(name).replace(/^RSS:\s*/, "") + " RSS";
    app.innerHTML = `
      <section class="briefing-head">
        <p class="kicker">Data health</p>
        <h1 class="page-title">Is the briefing fresh?</h1>
        <p class="dek">${d.events_total} grouped stories are stored. ${d.demo_events ? `${d.demo_events} are demo examples.` : "No demo stories are in the live briefing."}</p>
      </section>
      <h2>Latest successful update</h2>
      ${Object.keys(d.last_success_by_source || {}).length ? `<table class="health-table">
        <thead><tr><th>Source</th><th>Last successful check</th><th>Freshness</th></tr></thead>
        <tbody>${Object.entries(d.last_success_by_source).map(([k, v]) => `<tr>
          <td>${esc(sourceLabel(k))}</td><td>${fullDate(v)}</td><td>${ago(v)}</td></tr>`).join("")}</tbody></table>`
        : `<section class="empty"><h2>No successful update yet</h2><p>The first ingestion has not completed.</p></section>`}
      <h2>Recent checks</h2>
      <table class="health-table">
        <thead><tr><th>Source</th><th>Result</th><th>Stories found</th><th>New stories</th><th>Finished</th></tr></thead>
        <tbody>${(d.recent_runs || []).map((r) => `<tr>
          <td>${esc(sourceLabel(r.source))}</td>
          <td class="${r.status === "ok" ? "ok" : "failed"}">${r.status === "ok" ? "Worked" : "Failed"}</td>
          <td>${r.fetched}</td><td>${r.stored}</td><td>${r.finished_at ? fullDate(r.finished_at) : "Still running"}</td>
        </tr>`).join("")}</tbody></table>
      <p class="byline">One source failing does not stop the others. Duplicate reports from the same article are grouped before they reach the briefing.</p>`;
  } catch {
    app.innerHTML = errorBox("Data health unavailable", "We could not reach the data service to check freshness.");
  }
}

function clearSearch() {
  document.getElementById("search-input").value = "";
  document.getElementById("category-filter").value = "";
  document.getElementById("hours-filter").value = "168";
  if ((location.hash || "#/") !== "#/") location.hash = "#/"; else viewFeed();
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
document.getElementById("clear-search").addEventListener("click", clearSearch);
window.addEventListener("hashchange", route);
route();
