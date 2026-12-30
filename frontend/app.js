"use strict";
const API = window.CATALYST_API_BASE || "";
const app = document.getElementById("app");
const statusLine = document.getElementById("status-line");
const esc = (s) => String(s ?? "").replace(/[&<>"']/g, (c) => ({"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;","'":"&#39;"}[c]));

const searchState = {q:"", category:"", hours:"168"};
let globeInstance = null;
function destroyGlobe(){ if(globeInstance){ globeInstance.destroy(); globeInstance=null; } }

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
function watTime(iso) {
  const d = new Date(iso); if (Number.isNaN(d)) return "";
  return new Intl.DateTimeFormat("en-NG", {hour:"2-digit", minute:"2-digit", hour12:false, timeZone:"Africa/Lagos"}).format(d) + " WAT";
}
function freshnessText(f) {
  if (!f || !f.last_ingestion_at) return "Update time unknown";
  const mins = f.minutes_ago == null ? Math.max(0, Math.round((Date.now()-new Date(f.last_ingestion_at))/60000)) : f.minutes_ago;
  const when = mins < 2 ? "just now" : mins < 60 ? `${mins} min ago` : ago(f.last_ingestion_at);
  return f.status === "delayed" ? `Delayed · last updated ${watTime(f.last_ingestion_at)} (${when})`
    : `Live · updated ${watTime(f.last_ingestion_at)} (${when})`;
}
function showFreshness(f) {
  const el = document.getElementById("freshness-line");
  if (el && f) { el.textContent = freshnessText(f); el.classList.toggle("delayed", f.status === "delayed"); }
}
async function refreshFreshness() {
  try { const d = await api("/api/data-health"); showFreshness(d.freshness); } catch (e) {}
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
    timestampAt: e.timestamp_at || e.latest_at || e.published_at || e.updated_at || e.occurred_at,
    timestampLabel: e.timestamp_label || (e.updated_at && e.updated_at > (e.published_at || "") ? "Updated" : e.published_at ? "Published" : "Recorded"),
    impactLabel: e.impact_label || scoreLabel(Number(e.nigeria_impact || 0)),
    severityLabel: e.severity_label || scoreLabel(Number(e.severity || 0)),
    confidenceText: e.confidence_label_plain || confidenceLabel(Number(e.confidence || 0)),
    sectors: e.affected_sector_labels || (e.affected_sectors || []).map((s) => SECTOR_LABELS[s] || s.replaceAll("_", " ")),
    heat: Number(e.heat || Math.max(Number(e.severity||0), Number(e.nigeria_impact||0))),
    continent: e.continent || "World",
    publisher: e.source_label || (e.sources && e.sources[0] && (e.sources[0].publisher || e.sources[0].name)) || "Source",
    imageUrl: e.image_url || "",
    imageAlt: e.image_alt || headline,
    imageCaption: e.image_caption || (e.image_source ? `Image: ${e.image_source}` : ""),
    imageCredit: e.image_source || "",
    imageWidth: Number(e.image_width || 0),
    imageHeight: Number(e.image_height || 0),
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
/* Reader intent: aggregate labels only (section/continent/category).
   No email, IP, cookie or reader id is sent or stored. */
function trackIntent(event_type, section = "", continent = "", category = "") {
  try {
    const body = JSON.stringify({event_type, section, continent, category});
    if (navigator.sendBeacon) {
      navigator.sendBeacon(API + "/api/intent",
        new Blob([body], {type: "application/json"}));
    } else {
      fetch(API + "/api/intent", {method: "POST", keepalive: true,
        headers: {"Content-Type": "application/json"}, body}).catch(() => {});
    }
  } catch (e) { /* intent tracking must never break reading */ }
}
document.addEventListener("click", (event) => {
  const link = event.target.closest('a[href^="#/event/"]');
  if (!link) return;
  const holder = link.closest("[data-continent]");
  const sectionEl = link.closest("[data-intent-section]");
  trackIntent("signal_open",
    sectionEl ? sectionEl.dataset.intentSection : "briefing",
    holder ? holder.dataset.continent : "",
    holder ? (holder.dataset.category || "") : "");
});
/* Card See more: headline + short preview by default; full brief inline
   on demand, so the page stays short until the reader asks. */
document.addEventListener("click", (event) => {
  const btn = event.target.closest("[data-card-toggle]");
  if (!btn) return;
  const panel = document.getElementById(btn.getAttribute("aria-controls"));
  if (!panel) return;
  const opening = panel.hidden;
  panel.hidden = !opening;
  btn.setAttribute("aria-expanded", String(opening));
  btn.textContent = opening ? "Show less" : "See more";
  trackIntent(opening ? "see_more" : "show_less",
    btn.dataset.intentSection || "briefing",
    btn.dataset.continent || "", btn.dataset.category || "");
});
/* See more sections: long lists render one batch at a time, so the page
   stays short and each expansion tells us what readers want to see. */
const SEE_MORE_BATCH = 6;
const seeMoreRegistry = new Map();
let seeMoreSeq = 0;
function seeMoreList({items, renderItem, initial = 6, batch = SEE_MORE_BATCH,
                      listTag = "ol", listClass = "ranked", label = "signals",
                      section = "", continent = "", category = ""}) {
  const id = `see-more-${++seeMoreSeq}`;
  const shown = Math.min(initial, items.length);
  seeMoreRegistry.set(id, {items, renderItem, initial, batch, shown,
                           section, continent, category, label});
  const controls = items.length > initial ? `
    <div class="see-more-bar">
      <span class="see-more-count" id="${id}-count">Showing ${shown} of ${items.length}</span>
      <button type="button" class="button-quiet see-more-button" data-see-more-button
        aria-expanded="false" aria-controls="${id}-list">See more ${esc(label)} (${items.length - shown} more)</button>
      <button type="button" class="button-quiet see-more-less" data-see-less-button
        aria-expanded="true" aria-controls="${id}-list" hidden>Show less</button>
    </div>` : "";
  return `<div class="see-more" data-see-more="${id}" data-intent-section="${esc(section)}">
    <${listTag} class="${listClass}" id="${id}-list">${items.slice(0, shown).map((e, i) => renderItem(e, i)).join("")}</${listTag}>
    ${controls}</div>`;
}
function bindSeeMore(root = document) {
  root.querySelectorAll("[data-see-more]").forEach((wrap) => {
    if (wrap.dataset.bound) return;
    wrap.dataset.bound = "1";
    const state = seeMoreRegistry.get(wrap.dataset.seeMore);
    if (!state) return;
    const list = wrap.querySelector('[id$="-list"]');
    const moreBtn = wrap.querySelector("[data-see-more-button]");
    const lessBtn = wrap.querySelector("[data-see-less-button]");
    const count = wrap.querySelector(".see-more-count");
    if (!list || !moreBtn) return;
    const refresh = () => {
      const remaining = state.items.length - state.shown;
      if (count) count.textContent = `Showing ${state.shown} of ${state.items.length}`;
      moreBtn.hidden = remaining <= 0;
      moreBtn.textContent = `See more ${state.label} (${remaining} more)`;
      moreBtn.setAttribute("aria-expanded", String(state.shown > state.initial));
      if (lessBtn) lessBtn.hidden = state.shown <= state.initial;
    };
    moreBtn.onclick = () => {
      const next = state.items.slice(state.shown, state.shown + state.batch);
      list.insertAdjacentHTML("beforeend",
        next.map((e, i) => state.renderItem(e, state.shown + i)).join(""));
      state.shown += next.length;
      bindSignalButtons(list);
      refresh();
      trackIntent("see_more", state.section, state.continent, state.category);
    };
    if (lessBtn) lessBtn.onclick = () => {
      while (list.children.length > state.initial) list.lastElementChild.remove();
      state.shown = state.initial;
      refresh();
      trackIntent("show_less", state.section, state.continent, state.category);
    };
    refresh();
  });
}
/* Dark/light theme: saved choice wins, else system preference (set pre-paint
   in index.html). Toggle persists and notifies the globe. */
(function initTheme(){
  const KEY="catalyst-radar-theme";
  const button=document.getElementById("theme-toggle");
  const root=document.documentElement;
  const meta=document.querySelector('meta[name="theme-color"]');
  const stored=()=>{ try{ const v=localStorage.getItem(KEY);
    return (v==="light"||v==="dark")?v:null; }catch(e){ return null; } };
  function apply(theme, save){
    root.dataset.theme=theme;
    const dark=theme==="dark";
    if(button){
      button.setAttribute("aria-pressed", String(dark));
      const label=dark?"Switch to light mode":"Switch to dark mode";
      button.setAttribute("aria-label", label);
      button.title=label;
      const text=button.querySelector(".theme-toggle-label");
      if(text) text.textContent=dark?"Light":"Dark";
    }
    if(meta) meta.setAttribute("content", dark?"#04070d":"#f4f7fb");
    if(save){ try{ localStorage.setItem(KEY, theme); }catch(e){} }
    window.dispatchEvent(new CustomEvent("catalyst-theme-change",{detail:{theme}}));
  }
  apply(root.dataset.theme==="light"?"light":"dark", false);
  if(button) button.addEventListener("click",()=>{
    apply(root.dataset.theme==="dark"?"light":"dark", true);
  });
  const media=window.matchMedia("(prefers-color-scheme: light)");
  const onSystem=(e)=>{ if(!stored()) apply(e.matches?"light":"dark", false); };
  if(media.addEventListener) media.addEventListener("change", onSystem);
})();
/* Header dropdown: all menu items live behind one clean button. */
(function initMenu(){
  const button=document.getElementById("menu-button");
  const menu=document.getElementById("main-menu");
  if(!button||!menu) return;
  const close=(focus=false)=>{ menu.hidden=true; button.setAttribute("aria-expanded","false");
    if(focus) button.focus(); };
  const open=()=>{ menu.hidden=false; button.setAttribute("aria-expanded","true"); };
  button.addEventListener("click",()=>{
    if(menu.hidden) open(); else close();
  });
  menu.addEventListener("click",(e)=>{ if(e.target.closest("a")) close(); });
  document.addEventListener("click",(e)=>{
    if(!menu.hidden && !e.target.closest(".menu-wrap")) close();
  });
  document.addEventListener("keydown",(e)=>{
    if(e.key==="Escape" && !menu.hidden) close(true);
    if(e.key==="ArrowDown" && document.activeElement===button){
      e.preventDefault(); open();
      const first=menu.querySelector("a"); if(first) first.focus();
    }
  });
})();
function setNav(page) {
  document.querySelectorAll("[data-nav]").forEach((a) => {
    if (a.dataset.nav === page) a.setAttribute("aria-current", "page");
    else a.removeAttribute("aria-current");
  });
}
function loading(title, text) {
  seeMoreRegistry.clear();
  app.innerHTML = `<section class="loading" aria-busy="true">
    <img class="loading-logo" src="logo.webp" alt="" width="72" height="72">
    <h2>${esc(title)}</h2><p>${esc(text)}</p>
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
  return `<p class="story-meta"><span class="subject">${esc(e.categoryLabel)}</span> · ${esc(e.location)} · ${esc(e.timestampLabel)} ${ago(e.timestampAt)} · ${esc(e.publisher)}</p>`;
}
function reportingLine(e) {
  const names = e.publisherNames.length ? e.publisherNames.join(", ") : e.publisher;
  return `<p class="byline reporting-line"><strong>${esc(e.status)}:</strong> ${esc(names)}</p>`;
}
/* Short preview only: 1-2 lines of the news paragraph by default. */
function previewText(text, limit = 165) {
  const clean = String(text || "").replace(/\s+/g, " ").trim();
  if (clean.length <= limit) return clean;
  const cut = clean.slice(0, limit);
  const stop = Math.max(cut.lastIndexOf(". "), cut.lastIndexOf(" "));
  return (stop > limit * 0.55 ? cut.slice(0, stop) : cut).trimEnd() + "…";
}
let cardBriefSeq = 0;
function cardBrief(e, section = "briefing") {
  const id = `card-brief-${++cardBriefSeq}`;
  return `<button type="button" class="button-quiet card-toggle" data-card-toggle
      aria-expanded="false" aria-controls="${id}"
      data-intent-section="${esc(section)}" data-continent="${esc(e.continent)}"
      data-category="${esc(e.category || "")}">See more</button>
    <div class="card-brief" id="${id}" hidden>
      <p>${esc(e.summary)}</p>
      <p class="why"><strong>Why Nigeria should care:</strong> ${esc(e.why)}</p>
      <p><strong>Watch next:</strong> ${esc(e.watch)}</p>
      ${reportingLine(e)}
      ${e.location_precision ? `<p class="precision-line">${esc(precisionLine(e))}</p>` : ""}
      <div class="signal-metrics" aria-label="Story assessment">
        <span>Nigeria impact <b>${Number(e.nigeria_impact).toFixed(1)}/10 · ${esc(e.impactLabel)}</b></span>
        <span>Seriousness <b>${Number(e.severity).toFixed(1)}/10 · ${esc(e.severityLabel)}</b></span>
        <span>Support <b>${esc(e.confidenceText)}</b></span>
      </div>
      <p class="card-read"><a href="#/event/${esc(e.id)}"><strong>Read full report</strong></a></p>
    </div>`;
}
function imageFigure(e, variant = "card", eager = false) {
  const label = `${e.categoryLabel} · ${e.location}`;
  const fallback = `<div class="report-image-fallback" aria-hidden="true">
      <img src="logo.webp" alt="" width="54" height="54">
      <span class="fallback-kicker">Catalyst Radar signal</span>
      <strong>${esc(label)}</strong>
      <span class="fallback-rings"></span>
    </div>`;
  if (!e.imageUrl) {
    return `<figure class="report-image report-image-${variant} image-failed">${fallback}</figure>`;
  }
  const dims = e.imageWidth && e.imageHeight
    ? ` width="${e.imageWidth}" height="${e.imageHeight}"` : "";
  return `<figure class="report-image report-image-${variant}">
    <img src="${esc(e.imageUrl)}" alt="${esc(e.imageAlt)}"${dims}
      loading="${eager ? "eager" : "lazy"}" decoding="async"
      ${eager ? 'fetchpriority="high"' : ""} referrerpolicy="no-referrer"
      onerror="this.closest('.report-image').classList.add('image-failed');this.remove()">
    ${fallback}
    ${e.imageCaption ? `<figcaption>${esc(e.imageCaption)}</figcaption>` : ""}
  </figure>`;
}
function leadStory(e) {
  return `<article class="lead" data-continent="${esc(e.continent)}" data-category="${esc(e.category || "")}">
    <p class="kicker">Lead signal</p>
    ${imageFigure(e, "lead", true)}
    ${metaLine(e)}
    <h2><a href="#/event/${esc(e.id)}">${esc(e.headline)}</a></h2>
    <p class="standfirst card-preview">${esc(previewText(e.summary, 260))}</p>
    <p class="why card-why-line"><strong>Why it matters:</strong> ${esc(previewText(e.why, 130))}</p>
    ${cardBrief(e, "briefing")}
  </article>`;
}
function rankedStory(e, index, section = "briefing") {
  return `<li data-continent="${esc(e.continent)}" data-category="${esc(e.category || "")}">
    <div class="rank" aria-hidden="true">${index}</div>
    <article class="ranked-body">
      ${imageFigure(e, "thumb")}
      <div class="ranked-copy">${metaLine(e)}
      <h3><a href="#/event/${esc(e.id)}">${esc(e.headline)}</a></h3>
      <p class="card-preview">${esc(previewText(e.summary))}</p>
      ${cardBrief(e, section)}</div>
    </article>
  </li>`;
}
function storyBlock(e, section = "briefing") {
  return `<article class="story" data-continent="${esc(e.continent)}" data-category="${esc(e.category || "")}">
    ${imageFigure(e, "card")}
    ${metaLine(e)}
    <h3><a href="#/event/${esc(e.id)}">${esc(e.headline)}</a></h3>
    <p class="card-preview">${esc(previewText(e.summary))}</p>
    ${cardBrief(e, section)}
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
  let text = `The story to read first is <strong>${esc(first.headline)}</strong>. ${esc(previewText(first.why, 140))}`;
  if (second) text += ` Also in the briefing: <strong>${esc(second.headline)}</strong>.`;
  if (third) text += ` And <strong>${esc(third.headline)}</strong>.`;
  return text;
}

function heatBand(e){
  if(e.heat>=7.5 || e.nigeria_impact>=7) return "Critical heat";
  if(e.heat>=5.5 || e.nigeria_impact>=4.5) return "Elevated heat";
  if(e.heat>=4) return "Watch heat";
  return "Monitored";
}
function precisionLine(e){
  const p=e.location_precision;
  if(p==="reported coordinates") return "Location precision: reported coordinates. Zoom goes to community scale.";
  if(p==="named place") return "Location precision: named place in reporting. Zoom goes to that place or state boundary.";
  if(p==="country") return "Location precision: country only. The globe will not pretend to know the town.";
  return "Location precision: approximate, from the reporting available.";
}
function selectedPanel(e){
  if(!e) return `<div class="selected-signal"><p class="kicker">Selected signal</p>
    <h2>No mapped signal selected</h2><p>Choose a glowing point or a signal from the list.</p></div>`;
  return `<div class="selected-signal" data-intent-section="selected_signal" data-continent="${esc(e.continent)}" data-category="${esc(e.category || "")}">
    <p class="kicker">${esc(heatBand(e))} · ${esc(e.continent)}</p>
    <h2><a href="#/event/${esc(e.id)}">${esc(e.headline)}</a></h2>
    <p class="selected-meta">${esc(e.categoryLabel)} · ${esc(e.location)} · ${esc(e.timestampLabel)} ${ago(e.timestampAt)} · ${esc(e.publisher)}</p>
    ${imageFigure(e, "signal")}
    <p class="card-preview">${esc(previewText(e.summary))}</p>
    ${cardBrief(e, "selected_signal")}
    <button type="button" class="button-primary signal-open" data-focus-signal="${esc(e.id)}">Zoom to reported location</button>
    <a class="button-quiet signal-open" href="#/event/${esc(e.id)}">Open full briefing</a>
  </div>`;
}
function signalListItem(e, i) {
  return `<li><button type="button" data-signal="${esc(e.id)}"
      data-continent="${esc(e.continent)}" data-category="${esc(e.category || "")}">
    <span class="signal-rank">${String(i+1).padStart(2,"0")}</span>
    <span><strong>${esc(e.headline)}</strong><small>${esc(e.location)} · ${esc(e.continent)} · Heat ${e.heat.toFixed(1)}/10</small></span>
  </button></li>`;
}
function globeHero(points, continents, heading = "The world, live. Nigeria in focus.", freshness = null) {
  const counts = Object.entries(continents || {}).sort((a,b)=>b[1]-a[1]);
  const top = [...points].sort((a,b)=>b.heat-a.heat);
  return `<section class="globe-hero" aria-label="Worldwide event globe">
    <div class="globe-stage" id="globe-stage"></div>
    <div class="globe-overlay globe-copy">
      <p class="kicker hero-brand"><img src="logo.webp" alt="" width="34" height="34">
        <span>Catalyst Radar</span></p>
      <h1>${esc(heading)}</h1>
      <p class="globe-dek">Every glow is a grouped development. Heat blends how serious it is, how much it could matter to Nigeria, and how strongly it is reported.</p>
      <div class="globe-stats" aria-label="Globe coverage">
        <a class="recent-chip" href="#/recent" data-recent-chip><span class="recent-dot" aria-hidden="true"></span><b>Recent</b>${freshness ? ` · ${freshness.recent_count} in last ${freshness.recent_window_hours}h · ${esc(freshnessText(freshness))}` : " · latest worldwide"}</a>
        <span><b>${points.length}</b> mapped signals</span>
        <span><b>${counts.length}</b> regions</span>
        <span><b>${points.filter(e=>e.briefing_scope==="main").length}</b> Nigeria briefing</span>
        <span><b>${points.filter(e=>e.briefing_scope!=="main").length}</b> world watch</span>
      </div>
      <div class="continent-strip" aria-label="Signals by continent">
        ${counts.map(([name,count])=>`<span>${esc(name)} <b>${count}</b></span>`).join("")}
      </div>
    </div>
    <aside class="globe-overlay globe-panel" aria-label="Selected event and top signals">
      <div id="selected-signal">${selectedPanel(top[0])}</div>
      <div class="globe-controls" aria-label="Globe controls">
        <button type="button" id="globe-pause">Pause rotation</button>
        <button type="button" id="globe-nigeria">Nigeria</button>
        <button type="button" id="globe-reset">Globe</button>
        <button type="button" id="globe-zoom-in" aria-label="Zoom in">+</button>
        <button type="button" id="globe-zoom-out" aria-label="Zoom out">−</button>
      </div>
      <div class="heat-legend" aria-label="Heat legend">
        <span><i class="heat-critical"></i>Critical / high Nigeria impact</span>
        <span><i class="heat-elevated"></i>Elevated</span>
        <span><i class="heat-watch"></i>Watch</span>
        <span><i class="heat-monitored"></i>Monitored world signal</span>
      </div>
      <h2 class="signal-list-title">Hottest signals</h2>
      ${seeMoreList({items: top, renderItem: signalListItem, initial: 6,
                     listClass: "signal-list", label: "hottest signals",
                     section: "hottest_signals"})}
      <p class="globe-help">Click a signal to fly to its reported location · Drag to move · Scroll or pinch to zoom to community level · Double-click a glow to open</p>
    </aside>
    <div class="globe-fallback" id="globe-fallback" hidden>
      <h2>Globe unavailable in this browser</h2>
      <p>The ranked signal list still works. Open any story from the list or briefing below.</p>
    </div>
  </section>`;
}
let globeContext = null;
function bindSignalButtons(root = document){
  if(!globeContext) return;
  root.querySelectorAll("[data-signal]").forEach(btn=>{
    if(btn.dataset.signalBound) return;
    btn.dataset.signalBound="1";
    btn.onclick=()=>{
      const e=globeContext.byId.get(btn.dataset.signal);
      if(!e) return;
      globeContext.update(e,false);
      trackIntent("signal_select","hottest_signals",e.continent,e.category || "");
      if(globeInstance) globeInstance.focusPoint(e);
    };
  });
}
function mountGlobe(points){
  destroyGlobe();
  const stage=document.getElementById("globe-stage");
  const selected=document.getElementById("selected-signal");
  if(!stage) return;
  const byId=new Map(points.map(e=>[e.id,e]));
  const update=(point,open=false)=>{
    const e=byId.get(point.id) || normalise(point);
    if(selected) selected.innerHTML=selectedPanel(e);
    document.querySelectorAll("[data-signal]").forEach(btn=>
      btn.classList.toggle("active",btn.dataset.signal===e.id));
    if(open) location.hash=`#/event/${e.id}`;
  };
  globeInstance = window.CatalystGlobe ? window.CatalystGlobe.mount(stage, points, {onSelect:update}) : null;
  if(!globeInstance){
    const fb=document.getElementById("globe-fallback");
    if(fb) fb.hidden=false;
    stage.innerHTML=`<div class="globe-no-canvas"><strong>Worldwide signals</strong><span>${points.length} mapped developments across ${new Set(points.map(e=>e.continent)).size} regions.</span></div>`;
  }
  globeContext={byId, update};
  bindSignalButtons();
  bindSeeMore();
  const pause=document.getElementById("globe-pause");
  if(pause) pause.onclick=()=>{
    if(!globeInstance) return;
    pause.textContent=globeInstance.toggleAuto() ? "Pause rotation" : "Resume rotation";
  };
  const reset=document.getElementById("globe-reset");
  if(reset) reset.onclick=()=>{ if(globeInstance) globeInstance.reset(); if(pause) pause.textContent="Pause rotation"; };
  const nigeria=document.getElementById("globe-nigeria");
  if(nigeria) nigeria.onclick=()=>globeInstance && globeInstance.focusNigeria();
  const zin=document.getElementById("globe-zoom-in");
  if(zin) zin.onclick=()=>globeInstance && globeInstance.zoomBy(1.65);
  const zout=document.getElementById("globe-zoom-out");
  if(zout) zout.onclick=()=>globeInstance && globeInstance.zoomBy(1/1.65);
  if(selected) selected.onclick=(event)=>{
    const btn=event.target.closest("[data-focus-signal]");
    if(!btn||!globeInstance) return;
    const e=byId.get(btn.dataset.focusSignal);
    if(e) globeInstance.focusPoint(e);
  };
}
function searchDesk(){
  return `<section class="search-desk" aria-label="Search and filter the briefing">
    <form id="search-form">
      <div class="field field-search"><label for="search-input">Search the briefing</label>
        <input id="search-input" type="search" value="${esc(searchState.q)}" placeholder="Try oil, naira, flood, Kaduna, shipping…" autocomplete="off"></div>
      <div class="field"><label for="category-filter">Subject</label>
        <select id="category-filter">
          ${[["","All subjects"],["energy","Energy and fuel"],["economy","Money and economy"],["conflict","Security"],["disaster","Disaster and weather"],["health","Health"],["politics","Politics and government"],["transport","Transport and trade routes"],["food","Food and farming"],["technology","Technology"],["world","World"]]
            .map(([v,l])=>`<option value="${v}" ${searchState.category===v?"selected":""}>${l}</option>`).join("")}
        </select></div>
      <div class="field"><label for="hours-filter">Time covered</label>
        <select id="hours-filter">
          ${[["24","Past 24 hours"],["168","Past 7 days"],["720","Past 30 days"]]
            .map(([v,l])=>`<option value="${v}" ${searchState.hours===v?"selected":""}>${l}</option>`).join("")}
        </select></div>
      <button class="button-primary" type="submit">Search</button>
      <button class="button-quiet" type="button" id="clear-search">Clear</button>
    </form>
  </section>`;
}
function bindSearch(){
  const form=document.getElementById("search-form");
  if(!form) return;
  form.onsubmit=(e)=>{
    e.preventDefault();
    searchState.q=document.getElementById("search-input").value.trim();
    searchState.category=document.getElementById("category-filter").value;
    searchState.hours=document.getElementById("hours-filter").value;
    viewFeed();
  };
  document.getElementById("clear-search").onclick=clearSearch;
}


async function viewFeed() {
  setNav("feed");
  const q = searchState.q, cat = searchState.category, hours = searchState.hours;
  const params = new URLSearchParams({hours, limit: 60});
  if (q) params.set("q", q);
  if (cat) params.set("category", cat);
  loading("Opening the worldwide radar", "Loading the globe, grouping duplicate reports and ranking Nigeria consequence.");
  statusLine.textContent = "Checking worldwide reporting…";
  try {
    const [data, impact, mapData] = await Promise.all([
      api(`/api/feed?${params}`),
      api(`/api/nigeria-impact?hours=${hours}`).catch(() => ({sectors: []})),
      api(`/api/map?hours=${hours}`).catch(() => ({points: [], continents: {}})),
    ]);
    const events = data.events.map(normalise);
    const worldWatch = (data.world_watch || []).map(normalise);
    const points = (mapData.points || []).map(normalise);
    const filtered = q || cat;
    const briefingCount = filtered ? events.length : Math.min(events.length, 10);
    showFreshness(data.freshness || mapData.freshness);
    statusLine.textContent = points.length
      ? `${points.length} mapped signals worldwide · Top ${briefingCount} Nigeria briefing from ${events.length} tracked main stories.`
      : "Worldwide globe loaded; no mapped signals in this window yet.";
    if (!events.length) {
      app.innerHTML = globeHero(points, mapData.continents, undefined, data.freshness || mapData.freshness) + searchDesk() + `<section class="empty"><h2>Nothing matches yet</h2>
        <p>That does not mean nothing happened. Try a wider time period, a different subject, or a simpler search word.</p>
        <p><button class="button-quiet" id="empty-clear">Clear search and filters</button></p></section>`;
      mountGlobe(points); bindSearch();
      document.getElementById("empty-clear").onclick = clearSearch;
      return;
    }
    const [lead, ...rest] = events;
    const ranked = rest.slice(0, filtered ? 11 : 9);
    const more = rest.slice(filtered ? 11 : 9);
    app.innerHTML = globeHero(points, mapData.continents, undefined, data.freshness || mapData.freshness) + searchDesk() + `
      <section class="briefing-head" id="briefing">
        <p class="kicker">${filtered ? "Search results" : "Nigeria briefing"}</p>
        <h2 class="page-title">${filtered ? "What we found" : "What Nigeria should know now"}</h2>
        <p class="briefing-summary">${briefingSummary(events)}</p>
        <p class="byline">The globe is worldwide. This briefing below is stricter: only developments with a concrete Nigeria consequence enter it.</p>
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
        <div class="section-head"><h2>More developments</h2><p>${more.length} tracked, lower immediate importance</p></div>
        ${seeMoreList({items: more, renderItem: (e) => storyBlock(e, "more_developments"), initial: 6,
                       listTag: "div", listClass: "more-grid",
                       label: "developments", section: "more_developments"})}
      </section>` : ""}
      ${worldWatch.length && !filtered ? `<section class="world-watch">
        <div class="section-head"><h2>World Watch</h2><p>Major abroad, kept out of the main Nigeria briefing</p></div>
        <p class="dek">These signals appear on the globe because coverage is worldwide. They stay out of the Nigeria briefing until a direct consequence is established.</p>
        ${seeMoreList({items: worldWatch, renderItem: (e) => storyBlock(e, "world_watch"), initial: 6,
                       listTag: "div", listClass: "more-grid",
                       label: "World Watch signals", section: "world_watch"})}
      </section>` : ""}`;
    mountGlobe(points);
    bindSeeMore();
    bindSearch();
  } catch {
    statusLine.textContent = "Live reporting could not be loaded. Showing clearly labelled examples only.";
    app.innerHTML = `<section class="error-box"><h2>Live briefing unavailable</h2>
      <p>We could not reach the Catalyst Radar data service. The examples below show the layout only; they are not live news.</p></section>
      <div class="more-grid">${DEMO.map((e) => storyBlock(e)).join("")}</div>`;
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
    ${imageFigure(e, "article", true)}
    <p class="byline">Location: ${esc(e.location)} · ${esc(e.timestampLabel)}: ${fullDate(e.timestampAt)}${e.published_at ? ` · Published ${fullDate(e.published_at)}` : ""}${e.updated_at ? ` · Updated ${fullDate(e.updated_at)}` : ""} · First seen ${fullDate(e.first_seen_at || e.occurred_at)}</p>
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
      ${seeMoreList({items: related, renderItem: (e) => storyBlock(e, "related"),
                     initial: 3, listTag: "div", listClass: "more-grid",
                     label: "related developments", section: "related"})}</section>` : ""}
  </article>`;
  bindSeeMore();
}

async function viewRecent() {
  setNav("recent");
  loading("Loading the latest worldwide", "Newest published and updated stories first.");
  statusLine.textContent = "Recent · latest worldwide, newest first.";
  try {
    const d = await api("/api/recent?hours=6&limit=60");
    const events = (d.events || []).map(normalise);
    showFreshness(d.freshness);
    app.innerHTML = `
      <section class="briefing-head" id="recent">
        <p class="kicker">Recent · Current</p>
        <h1 class="page-title">Latest worldwide</h1>
        <p class="dek">${d.count} ${d.count === 1 ? "story" : "stories"} published or updated in the last ${d.window_hours} hours, newest first across the Nigeria briefing and World Watch. ${esc(freshnessText(d.freshness))}. Sources are checked every 5 minutes.</p>
      </section>
      ${events.length ? seeMoreList({items: events, renderItem: (e, i) => rankedStory(e, i + 1, "recent"),
          initial: 8, label: "recent stories", section: "recent"})
        : `<section class="empty"><h2>Nothing new in the last ${d.window_hours} hours</h2><p>Fresh reporting is checked every 5 minutes. The main briefing still holds the most important current stories.</p><p><a href="#/">Open the briefing</a></p></section>`}`;
    bindSeeMore();
  } catch {
    statusLine.textContent = "Recent stories could not be loaded.";
    app.innerHTML = errorBox("Recent unavailable", "We could not load the latest worldwide stories.");
  }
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
        ${events.length ? seeMoreList({items: events, renderItem: (e, i) => rankedStory(e, i + 1, "impact"),
            initial: 6, label: "stories", section: "impact"})
          : "<p>No stories are available yet.</p>"}
      </section>`;
    bindSeeMore();
  } catch {
    statusLine.textContent = "Nigeria exposure could not be loaded.";
    app.innerHTML = errorBox("Exposure page unavailable", "We could not reach the data service. Please try again shortly.");
  }
}

async function viewMap() {
  setNav("map");
  loading("Opening the worldwide globe", "Loading mapped signals from every continent.");
  statusLine.textContent = "Worldwide globe · Nigeria marked as home base.";
  try {
    const data = await api("/api/map?hours=168");
    const points = (data.points || []).map(normalise);
    showFreshness(data.freshness);
    const byContinent = {};
    for (const e of points) (byContinent[e.continent] ||= []).push(e);
    app.innerHTML = globeHero(points, data.continents, "Every continent. Every major signal.", data.freshness) + `
      <section class="briefing-head">
        <p class="kicker">World map</p>
        <h2 class="page-title">Where developments were reported</h2>
        <p class="dek">Country borders and continents are drawn on the globe. Heat shows where serious, Nigeria-relevant or strongly corroborated developments are concentrated. Nigeria is highlighted as home base, not as the boundary of coverage.</p>
      </section>
      ${Object.entries(byContinent).sort((a,b)=>b[1].length-a[1].length).map(([continent, items]) => `
        <section>
          <div class="section-head"><h2>${esc(continent)}</h2><p>${items.length} mapped ${items.length===1?"signal":"signals"} · hottest first</p></div>
          ${seeMoreList({items: [...items].sort((a,b)=>b.heat-a.heat),
                         renderItem: (e, i) => rankedStory(e, i + 1, "map_continent"), initial: 4,
                         label: `${continent} signals`, section: "map_continent",
                         continent})}
        </section>`).join("")}
      ${points.length ? "" : `<section class="empty"><h2>No mapped signals yet</h2><p>Stories without a reliable location stay in the briefing but off the globe.</p></section>`}`;
    mountGlobe(points);
    bindSeeMore();
  } catch {
    statusLine.textContent = "Globe data could not be loaded.";
    app.innerHTML = errorBox("Globe unavailable", "We could not load worldwide event locations.");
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
          ${matches.length ? seeMoreList({items: matches,
              renderItem: (e) => storyBlock(e, "watchlist"), initial: 3,
              listTag: "div", listClass: "more-grid",
              label: "matching stories", section: "watchlist"})
            : "<p>Nothing matches right now. That can change as new reporting arrives.</p>"}
          <p><button class="button-quiet" data-del="${w.id}">Delete this watchlist</button></p>
        </section>`;
      }).join("");
      bindSeeMore(list);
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
        <thead><tr><th>Source</th><th>Last successful check</th><th>Freshness</th><th>Newest story</th><th>Source lag</th></tr></thead>
        <tbody>${Object.entries(d.last_success_by_source).map(([k, v]) => `<tr>
          <td>${esc(sourceLabel(k))}</td><td>${fullDate(v)}</td><td>${ago(v)}${(d.source_freshness?.[k]?.stale) ? " · stale" : ""}</td><td>${d.source_freshness?.[k]?.newest_source_at ? ago(d.source_freshness[k].newest_source_at) : "—"}</td><td>${d.source_freshness?.[k]?.source_lag_minutes != null ? d.source_freshness[k].source_lag_minutes + " min" + (d.source_freshness[k].lag_warning ? " · lagging" : "") : "—"}</td></tr>`).join("")}</tbody></table>`
        : `<section class="empty"><h2>No successful update yet</h2><p>The first ingestion has not completed.</p></section>`}
      <h2>Recent checks</h2>
      <table class="health-table">
        <thead><tr><th>Source</th><th>Result</th><th>Stories found</th><th>New stories</th><th>Finished</th></tr></thead>
        <tbody>${(d.recent_runs || []).map((r) => `<tr>
          <td>${esc(sourceLabel(r.source))}</td>
          <td class="${r.status === "ok" ? "ok" : "failed"}">${r.status === "ok" ? "Worked" : "Failed"}</td>
          <td>${r.fetched}</td><td>${r.stored}</td><td>${r.finished_at ? fullDate(r.finished_at) : "Still running"}</td>
        </tr>`).join("")}</tbody></table>
      <p class="byline">One source failing does not stop the others. Duplicate reports from the same article are grouped before they reach the briefing.</p>
      ${d.intent && d.intent.total ? `<h2>What readers ask to see</h2>
      <p class="byline">Aggregate See more and signal-open counts only. No reader is identified.</p>
      <table class="health-table"><thead><tr><th>Section</th><th>Requests</th></tr></thead>
      <tbody>${Object.entries(d.intent.by_section || {}).map(([k, v]) =>
        `<tr><td>${esc(k.replaceAll("_", " "))}</td><td>${v}</td></tr>`).join("")}</tbody></table>
      ${Object.keys(d.intent.by_continent || {}).length ? `<table class="health-table">
      <thead><tr><th>Continent</th><th>Requests</th></tr></thead>
      <tbody>${Object.entries(d.intent.by_continent).map(([k, v]) =>
        `<tr><td>${esc(k)}</td><td>${v}</td></tr>`).join("")}</tbody></table>` : ""}` : ""}`;
  } catch {
    app.innerHTML = errorBox("Data health unavailable", "We could not reach the data service to check freshness.");
  }
}

function clearSearch() {
  searchState.q = ""; searchState.category = ""; searchState.hours = "168";
  if ((location.hash || "#/") !== "#/") location.hash = "#/"; else viewFeed();
}
function route() {
  destroyGlobe();
  const hash = location.hash || "#/";
  const [, page, arg] = hash.split("/");
  if (page === "event") return viewEvent(arg);
  if (page === "recent") return viewRecent();
  if (page === "impact") return viewImpact();
  if (page === "map") return viewMap();
  if (page === "watchlists") return viewWatchlists();
  if (page === "methodology") return viewMethodology();
  if (page === "health") return viewHealth();
  return viewFeed();
}


/* ---- Footer: copyright year, contact form, tailored newsletter ---- */
function footerStatus(id, message, ok) {
  const el = document.getElementById(id);
  if (el) { el.textContent = message; el.className = "form-status " + (ok ? "ok" : "failed"); }
}
async function postJson(path, payload) {
  const res = await fetch(API + path, {method: "POST",
    headers: {"Content-Type": "application/json"}, body: JSON.stringify(payload)});
  const data = await res.json().catch(() => ({}));
  if (!res.ok) {
    const detail = Array.isArray(data.detail)
      ? data.detail.map((d) => d.msg).join(". ") : data.detail;
    throw new Error(detail || "Something went wrong. Please try again.");
  }
  return data;
}
function initFooter() {
  const year = document.getElementById("copyright-year");
  if (year) year.textContent = new Date().getFullYear();
  const mail = (window.CATALYST_CONTACT_EMAIL || "").trim();
  if (mail) {
    const wrap = document.getElementById("footer-mail");
    const link = document.getElementById("footer-mail-link");
    if (wrap && link) { link.href = "mailto:" + mail; link.textContent = mail; wrap.hidden = false; }
  }
  const newsletter = document.getElementById("newsletter-form");
  if (newsletter) newsletter.addEventListener("submit", async (e) => {
    e.preventDefault();
    const fd = new FormData(newsletter);
    const email = String(fd.get("email") || "").trim();
    if (!/^[^@\s]+@[^@\s]+\.[^@\s]{2,}$/.test(email))
      return footerStatus("newsletter-status", "Enter a valid email address.", false);
    const interests = fd.getAll("interest").map(String);
    const countries = String(fd.get("countries") || "").split(",")
      .map((c) => c.trim()).filter(Boolean).slice(0, 10);
    const button = newsletter.querySelector("button[type=submit]");
    button.disabled = true;
    try {
      const data = await postJson("/api/newsletter",
        {email, interests, countries, frequency: String(fd.get("frequency") || "daily")});
      footerStatus("newsletter-status", data.status === "updated"
        ? "You were already subscribed. Your preferences have been updated."
        : "You are in. Your tailored briefing preferences are saved.", true);
      newsletter.reset();
    } catch (err) {
      footerStatus("newsletter-status", err.message, false);
    } finally { button.disabled = false; }
  });
  const contact = document.getElementById("contact-form");
  if (contact) contact.addEventListener("submit", async (e) => {
    e.preventDefault();
    const fd = new FormData(contact);
    const payload = {name: String(fd.get("name") || "").trim(),
      email: String(fd.get("email") || "").trim(),
      topic: String(fd.get("topic") || "general"),
      message: String(fd.get("message") || "").trim()};
    if (!payload.name) return footerStatus("contact-status", "Tell us your name.", false);
    if (!/^[^@\s]+@[^@\s]+\.[^@\s]{2,}$/.test(payload.email))
      return footerStatus("contact-status", "Enter a valid email address.", false);
    if (payload.message.length < 10)
      return footerStatus("contact-status", "Your message needs a little more detail.", false);
    const button = contact.querySelector("button[type=submit]");
    button.disabled = true;
    try {
      await postJson("/api/contact", payload);
      footerStatus("contact-status", "Message received. Thank you for helping us get it right.", true);
      contact.reset();
    } catch (err) {
      footerStatus("contact-status", err.message, false);
    } finally { button.disabled = false; }
  });
}
initFooter();

window.addEventListener("hashchange", route);
route();
refreshFreshness();
setInterval(refreshFreshness, 60000);
