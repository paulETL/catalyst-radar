"use strict";
/* Catalyst Radar globe: dependency-free orthographic canvas globe with
   deep location zoom. Country boundaries are vendored Natural Earth data
   (world-data.js). Admin-1 boundaries + populated places live in
   deep-map-data.js and load lazily only when the user zooms past country
   level or focuses an event, keeping first paint lean. No tiles, no key. */
(function () {
  const D2R = Math.PI / 180;
  const MIN_ZOOM = 0.82;
  const MAX_ZOOM = 420; // ~30 km across: community scale
  const clamp = (v, a, b) => Math.max(a, Math.min(b, v));
  const wrapLon = (lon) => ((lon + 540) % 360) - 180;
  const lonDiff = (a, b) => wrapLon(a - b);

  function unit(lon, lat) {
    const lo = lon * D2R, la = lat * D2R;
    return [Math.cos(la) * Math.sin(lo), Math.sin(la), Math.cos(la) * Math.cos(lo)];
  }

  /* Zoom is a radius multiplier. Level names describe what fills the view. */
  function levelForZoom(zoom) {
    if (zoom < 1.7) return "Globe";
    if (zoom < 3.4) return "Continent";
    if (zoom < 9) return "Country";
    if (zoom < 30) return "State / region";
    if (zoom < 110) return "City";
    return "Community";
  }

  /* Honest focus depth: never zoom closer than the reporting supports. */
  function zoomForPrecision(precision) {
    if (precision === "reported coordinates") return 210;
    if (precision === "named place") return 75;
    if (precision === "country") return 4.2;
    return 16;
  }

  function precisionText(point) {
    const p = point && point.location_precision;
    if (p === "reported coordinates") return "Reported coordinates";
    if (p === "named place") return "Named place in reporting";
    if (p === "country") return "Country-level location only";
    return "Approximate location";
  }

  let LAND = null;
  function land() {
    if (LAND) return LAND;
    const raw = (typeof window !== "undefined" && window.CATALYST_WORLD) || [];
    LAND = raw.map(([name, rings]) => {
      let minLon = 999, minLat = 999, maxLon = -999, maxLat = -999;
      const unitRings = rings.map((ring) => ring.map(([lon, lat]) => {
        minLon = Math.min(minLon, lon); maxLon = Math.max(maxLon, lon);
        minLat = Math.min(minLat, lat); maxLat = Math.max(maxLat, lat);
        return unit(lon, lat);
      }));
      return { name, rings: unitRings, bbox: [minLon, minLat, maxLon, maxLat] };
    });
    return LAND;
  }

  /* ---- Lazy deep-zoom data (admin-1 + populated places) ---- */
  let deepState = "idle"; // idle | loading | ready | failed
  let deepData = null;
  let deepWaiters = [];
  function decodeDeep(raw) {
    const countries = raw.countries || [], regions = raw.regions || [];
    const admin1 = (raw.admin1 || []).map(([name, country, lon, lat, bbox, rings]) => ({
      name, country: countries[country] || "", lon, lat, bbox, rings,
    }));
    const places = (raw.places || []).map(([name, country, region, lon, lat, rank, pop, capital]) => ({
      name, country: countries[country] || "", region: regions[region] || "",
      lon, lat, rank, pop, capital: !!capital,
    }));
    return { admin1, places };
  }
  function loadDeep() {
    if (deepState === "ready") return Promise.resolve(deepData);
    if (deepState === "failed") return Promise.resolve(null);
    if (deepState === "loading") return new Promise((res) => deepWaiters.push(res));
    deepState = "loading";
    return new Promise((resolve) => {
      deepWaiters.push(resolve);
      const done = (value) => {
        const waiters = deepWaiters; deepWaiters = [];
        waiters.forEach((fn) => fn(value));
      };
      if (window.CATALYST_DEEP_MAP) {
        deepData = decodeDeep(window.CATALYST_DEEP_MAP);
        deepState = "ready"; done(deepData); return;
      }
      const script = document.createElement("script");
      script.src = "deep-map-data.js";
      script.async = true;
      script.onload = () => {
        if (window.CATALYST_DEEP_MAP) {
          deepData = decodeDeep(window.CATALYST_DEEP_MAP);
          deepState = "ready"; done(deepData);
        } else { deepState = "failed"; done(null); }
      };
      script.onerror = () => { deepState = "failed"; done(null); };
      document.head.appendChild(script);
    });
  }

  function isLightTheme() {
    return typeof document !== "undefined" &&
      document.documentElement.dataset.theme === "light";
  }
  function heatColor(point, alpha, light) {
    const impact = Number(point.nigeria_impact || 0);
    const heat = Number(point.heat || point.severity || 0);
    if (light) {
      if (impact >= 7 || heat >= 7.5) return `rgba(185,28,28,${alpha})`;
      if (impact >= 4.5 || heat >= 5.5) return `rgba(194,65,12,${alpha})`;
      if (heat >= 4) return `rgba(180,83,9,${alpha})`;
      return `rgba(3,105,161,${alpha})`;
    }
    if (impact >= 7 || heat >= 7.5) return `rgba(255,72,48,${alpha})`;
    if (impact >= 4.5 || heat >= 5.5) return `rgba(255,166,0,${alpha})`;
    if (heat >= 4) return `rgba(255,214,64,${alpha})`;
    return `rgba(64,196,255,${alpha})`;
  }
  /* Canvas palette per theme: daylight globe in light mode, not an invert. */
  function palette(light) {
    return light ? {
      bgDeep:"#cfe3f5", bgMid:"#e8f1fa", bgEdge:"#f7fafc",
      star:"rgba(3,105,161,0.35)", halo:"3,105,161",
      ocean:["#bcd9f2","#93c2e6","#6fa8d8","#4f8fc4"],
      graticule:"rgba(11,60,96,0.16)",
      land:"rgba(248,250,252,0.97)", landStroke:"rgba(51,102,140,0.55)",
      nigeria:"rgba(21,128,61,0.92)", nigeriaStroke:"rgba(146,64,14,0.95)",
      admin:"rgba(219,234,254,0.55)", adminNigeria:"rgba(187,247,208,0.55)",
      adminSelected:"rgba(34,197,94,0.45)",
      adminStroke:"rgba(51,102,140,0.5)", adminNigeriaStroke:"rgba(21,128,61,0.6)",
      selectedStroke:"rgba(146,64,14,0.95)",
      labelSelected:"#7c2d12", label:"rgba(11,34,57,0.94)",
      placeCapital:"#0b2239", place:"rgba(20,55,84,0.92)",
      dotCapital:"#b45309", dot:"rgba(3,105,161,0.9)",
      labelBg:"rgba(255,255,255,0.78)",
      ring:"rgba(146,64,14,0.4)", crosshair:"rgba(146,64,14,0.8)",
      markerCore:"#ffffff", markerOutline:"rgba(11,34,57,0.9)",
      shadeLight:"rgba(255,255,255,", shadeDark:"rgba(30,64,100,",
      limb:"rgba(51,102,140,0.7)",
      homeLabel:"rgba(124,45,18,0.97)", homeLine:"rgba(146,64,14,0.8)",
      calloutBg:"rgba(255,255,255,0.95)", calloutStroke:"rgba(146,64,14,0.7)",
      calloutTitle:"#0b2239", calloutSub:"#92400e",
    } : {
      bgDeep:"#0a2238", bgMid:"#050b16", bgEdge:"#02040a",
      star:"#cfe8ff", halo:"64,196,255",
      ocean:["#1d4e6e","#0e2c47","#071a2e","#04101f"],
      graticule:"rgba(125,211,252,0.13)",
      land:"rgba(18,52,74,0.96)", landStroke:"rgba(125,211,252,0.38)",
      nigeria:"rgba(22,101,52,0.96)", nigeriaStroke:"rgba(250,204,21,0.95)",
      admin:"rgba(24,68,96,0.42)", adminNigeria:"rgba(22,101,52,0.42)",
      adminSelected:"rgba(34,120,72,0.55)",
      adminStroke:"rgba(125,211,252,0.42)", adminNigeriaStroke:"rgba(134,239,172,0.55)",
      selectedStroke:"rgba(250,204,21,0.95)",
      labelSelected:"#fde68a", label:"rgba(196,216,234,0.92)",
      placeCapital:"#ffffff", place:"rgba(234,246,255,0.9)",
      dotCapital:"#facc15", dot:"rgba(125,211,252,0.9)",
      labelBg:"rgba(3,10,20,0.62)",
      ring:"rgba(250,204,21,0.34)", crosshair:"rgba(250,204,21,0.75)",
      markerCore:"#ffffff", markerOutline:"rgba(255,255,255,0.95)",
      shadeLight:"rgba(255,255,255,", shadeDark:"rgba(0,0,0,",
      limb:"rgba(125,211,252,0.65)",
      homeLabel:"rgba(250,204,21,0.95)", homeLine:"rgba(250,204,21,0.7)",
      calloutBg:"rgba(4,12,22,0.92)", calloutStroke:"rgba(250,204,21,0.65)",
      calloutTitle:"#ffffff", calloutSub:"#facc15",
    };
  }

  function mount(container, points, options = {}) {
    const countries = land();
    if (!container || !countries.length) return null;
    container.innerHTML = "";
    const canvas = document.createElement("canvas");
    canvas.className = "globe-canvas";
    canvas.setAttribute("role", "img");
    canvas.setAttribute("aria-label",
      `Interactive globe showing ${points.length} reported developments worldwide. ` +
      "Drag to move, scroll or pinch to zoom from globe to community. " +
      "Use the signal list beside the globe to open a story without the canvas.");
    canvas.tabIndex = 0;
    container.appendChild(canvas);
    const tooltip = document.createElement("div");
    tooltip.className = "globe-tooltip";
    tooltip.hidden = true;
    container.appendChild(tooltip);
    const hud = document.createElement("div");
    hud.className = "globe-hud";
    hud.setAttribute("aria-live", "polite");
    container.appendChild(hud);
    const ctx = canvas.getContext("2d");
    if (!ctx) return null;

    const reduced = window.matchMedia("(prefers-reduced-motion: reduce)").matches;
    const state = {
      lon: options.lon ?? 12, lat: options.lat ?? 14, zoom: 1,
      velLon: reduced ? 0 : 0.045, velLat: 0,
      dragging: false, auto: !reduced,
      selectedId: options.selectedId || (points[0] && points[0].id) || null,
      hoverId: null, raf: 0, last: performance.now(),
      projected: [], destroyed: false,
      pointers: new Map(), pinchDistance: 0,
      anim: null, hudLevel: "",
    };
    const selectedPoint = () => points.find((p) => p.id === state.selectedId) || null;

    const stars = Array.from({ length: 170 }, (_, i) => {
      const x = Math.sin(i * 127.1) * 43758.5453;
      const y = Math.sin(i * 311.7) * 12543.123;
      return { x: x - Math.floor(x), y: y - Math.floor(y), r: 0.4 + ((i * 37) % 10) / 9, a: 0.25 + ((i * 53) % 10) / 14 };
    });

    function resize() {
      const rect = container.getBoundingClientRect();
      const dpr = Math.min(window.devicePixelRatio || 1, 1.75);
      canvas.width = Math.max(320, Math.round(rect.width * dpr));
      canvas.height = Math.max(320, Math.round(rect.height * dpr));
      canvas.style.width = rect.width + "px";
      canvas.style.height = rect.height + "px";
      draw(performance.now());
    }

    function rotate(v) {
      const lo = -state.lon * D2R, la = state.lat * D2R;
      const x1 = v[0] * Math.cos(lo) + v[2] * Math.sin(lo);
      const z1 = -v[0] * Math.sin(lo) + v[2] * Math.cos(lo);
      const y2 = v[1] * Math.cos(la) - z1 * Math.sin(la);
      const z2 = v[1] * Math.sin(la) + z1 * Math.cos(la);
      return [x1, y2, z2];
    }

    function clipHemisphere(ring) {
      const rotated = ring.map(rotate);
      const out = [];
      for (let i = 0; i < rotated.length; i++) {
        const cur = rotated[i];
        const prev = rotated[(i + rotated.length - 1) % rotated.length];
        const curIn = cur[2] >= -0.015, prevIn = prev[2] >= -0.015;
        if (curIn !== prevIn) {
          const t = (prev[2] + 0.015) / (prev[2] - cur[2] || 1e-9);
          out.push([prev[0] + (cur[0] - prev[0]) * t,
                    prev[1] + (cur[1] - prev[1]) * t, -0.015]);
        }
        if (curIn) out.push(cur);
      }
      return out;
    }

    function viewBounds() {
      // Approximate lon/lat window currently on screen.
      const rect = canvas.getBoundingClientRect();
      const radiusCss = Math.min(rect.width, rect.height) * 0.465 * state.zoom;
      const halfWidthDeg = (rect.width / 2 / radiusCss) / D2R;
      const halfHeightDeg = (rect.height / 2 / radiusCss) / D2R;
      const cosLat = Math.max(0.18, Math.cos(state.lat * D2R));
      return {
        lonSpan: Math.min(190, halfWidthDeg / cosLat),
        latSpan: Math.min(95, halfHeightDeg),
        widthKm: 6371 * (rect.width / radiusCss),
      };
    }

    function inView(lon, lat, padDeg = 0) {
      const b = viewBounds();
      return Math.abs(lonDiff(lon, state.lon)) <= b.lonSpan + padDeg &&
             Math.abs(lat - state.lat) <= b.latSpan + padDeg;
    }

    function bboxInView(bbox) {
      const b = viewBounds();
      if (bbox[3] < state.lat - b.latSpan || bbox[1] > state.lat + b.latSpan) return false;
      // Longitude overlap allowing for the antimeridian.
      const centre = (bbox[0] + bbox[2]) / 2;
      const half = (bbox[2] - bbox[0]) / 2;
      return Math.abs(lonDiff(centre, state.lon)) <= b.lonSpan + half;
    }

    function updateHud() {
      const level = levelForZoom(state.zoom);
      const b = viewBounds();
      const width = b.widthKm >= 1000
        ? `${Math.round(b.widthKm / 100) * 100} km across`
        : `${Math.max(1, Math.round(b.widthKm))} km across`;
      let extra = "";
      if (state.zoom >= 2.4 && deepState === "loading") extra = " · loading boundaries…";
      if (state.zoom >= 2.4 && deepState === "failed") extra = " · boundaries unavailable";
      const text = `${level} · ${width}${extra}`;
      if (text !== state.hudLevel) { state.hudLevel = text; hud.textContent = text; }
    }

    function maybeLoadDeep() {
      if (state.zoom >= 2.2 && deepState === "idle") {
        loadDeep().then(() => draw(performance.now()));
      }
    }

    function drawLabels(candidates, w, h, pal) {
      // Greedy collision avoidance, most important first.
      const placed = [];
      ctx.textBaseline = "middle";
      for (const item of candidates) {
        if (placed.length >= 26) break;
        ctx.font = item.font;
        const width = ctx.measureText(item.text).width;
        const box = [item.x - 3, item.y - 9, item.x + width + 5, item.y + 9];
        if (box[0] < 2 || box[2] > w - 2 || box[1] < 2 || box[3] > h - 2) continue;
        if (placed.some((p) => box[0] < p[2] && box[2] > p[0] && box[1] < p[3] && box[3] > p[1])) continue;
        placed.push(box);
        if (item.dot) {
          ctx.fillStyle = item.dot;
          ctx.beginPath(); ctx.arc(item.x - 7, item.y, 2.4, 0, 7); ctx.fill();
        }
        ctx.fillStyle = pal.labelBg;
        ctx.fillRect(box[0], box[1], box[2] - box[0], box[3] - box[1]);
        ctx.fillStyle = item.color;
        ctx.fillText(item.text, item.x, item.y);
      }
    }

    function draw(now) {
      if (state.destroyed) return;
      const w = canvas.width, h = canvas.height;
      if (!w || !h) return;
      const dpr = w / Math.max(1, canvas.getBoundingClientRect().width);
      const cx = w / 2, cy = h / 2;
      const radius = Math.min(w, h) * 0.465 * state.zoom;
      const deep = state.zoom >= 2.4;
      const light = isLightTheme();
      const pal = palette(light);
      const globeFade = clamp(1 - (state.zoom - 1.6) / 1.1, 0, 1);
      ctx.clearRect(0, 0, w, h);

      const bg = ctx.createRadialGradient(cx, cy, Math.min(w, h) * 0.1, cx, cy, Math.max(w, h) * 0.75);
      bg.addColorStop(0, deep ? pal.bgDeep : (light ? pal.bgMid : "#0a1626"));
      bg.addColorStop(0.55, pal.bgMid);
      bg.addColorStop(1, pal.bgEdge);
      ctx.fillStyle = bg;
      ctx.fillRect(0, 0, w, h);
      if (globeFade > 0) {
        for (const s of stars) {
          ctx.globalAlpha = s.a * globeFade;
          ctx.fillStyle = pal.star;
          ctx.beginPath(); ctx.arc(s.x * w, s.y * h, s.r * dpr, 0, 7); ctx.fill();
        }
        ctx.globalAlpha = 1;
        const halo = ctx.createRadialGradient(cx, cy, radius * 0.96, cx, cy, radius * 1.22);
        halo.addColorStop(0, `rgba(${pal.halo},${0.34 * globeFade})`);
        halo.addColorStop(0.55, `rgba(${pal.halo},${0.12 * globeFade})`);
        halo.addColorStop(1, `rgba(${pal.halo},0)`);
        ctx.fillStyle = halo;
        ctx.beginPath(); ctx.arc(cx, cy, radius * 1.22, 0, 7); ctx.fill();
        const ocean = ctx.createRadialGradient(
          cx - radius * 0.42, cy - radius * 0.46, radius * 0.1, cx, cy, radius * 1.05);
        ocean.addColorStop(0, pal.ocean[0]);
        ocean.addColorStop(0.45, pal.ocean[1]);
        ocean.addColorStop(0.82, pal.ocean[2]);
        ocean.addColorStop(1, pal.ocean[3]);
        ctx.fillStyle = ocean;
        ctx.beginPath(); ctx.arc(cx, cy, radius, 0, 7); ctx.fill();
      }

      ctx.save();
      if (state.zoom < 2.6) {
        ctx.beginPath(); ctx.arc(cx, cy, radius, 0, 7); ctx.clip();
      }
      const project = (v) => [cx + v[0] * radius, cy - v[1] * radius, v[2]];
      const projectLonLat = (lon, lat) => project(rotate(unit(lon, lat)));

      // Graticule, spacing tightens as you descend.
      const spacing = state.zoom < 3 ? 20 : state.zoom < 10 ? 5
        : state.zoom < 40 ? 1 : state.zoom < 140 ? 0.25 : 0.1;
      ctx.lineWidth = Math.max(0.6, dpr * 0.6);
      ctx.strokeStyle = pal.graticule;
      const b = viewBounds();
      const lonStart = Math.floor((state.lon - b.lonSpan) / spacing) * spacing;
      for (let lon = lonStart; lon <= state.lon + b.lonSpan; lon += spacing) {
        ctx.beginPath();
        let started = false;
        const latFrom = Math.max(-85, state.lat - b.latSpan - spacing);
        const latTo = Math.min(85, state.lat + b.latSpan + spacing);
        const step = Math.max(spacing / 2, (latTo - latFrom) / 60);
        for (let lat = latFrom; lat <= latTo; lat += step) {
          const v = rotate(unit(wrapLon(lon), lat));
          if (v[2] < 0) { started = false; continue; }
          const [x, y] = project(v);
          if (!started) { ctx.moveTo(x, y); started = true; } else ctx.lineTo(x, y);
        }
        ctx.stroke();
      }
      const latStart = Math.floor((state.lat - b.latSpan) / spacing) * spacing;
      for (let lat = latStart; lat <= state.lat + b.latSpan; lat += spacing) {
        if (lat < -85 || lat > 85) continue;
        ctx.beginPath();
        let started = false;
        const step = Math.max(spacing / 2, (b.lonSpan * 2) / 80);
        for (let dLon = -b.lonSpan - spacing; dLon <= b.lonSpan + spacing; dLon += step) {
          const v = rotate(unit(wrapLon(state.lon + dLon), lat));
          if (v[2] < 0) { started = false; continue; }
          const [x, y] = project(v);
          if (!started) { ctx.moveTo(x, y); started = true; } else ctx.lineTo(x, y);
        }
        ctx.stroke();
      }

      // Countries (base landmass at every depth).
      for (const country of countries) {
        if (deep && !bboxInView(country.bbox)) continue;
        const isNigeria = country.name === "Nigeria";
        for (const ring of country.rings) {
          const clipped = clipHemisphere(ring);
          if (clipped.length < 3) continue;
          ctx.beginPath();
          clipped.forEach((v, i) => {
            const [x, y] = project(v);
            if (i === 0) ctx.moveTo(x, y); else ctx.lineTo(x, y);
          });
          ctx.closePath();
          ctx.fillStyle = isNigeria ? pal.nigeria : pal.land;
          ctx.fill();
          ctx.strokeStyle = isNigeria ? pal.nigeriaStroke : pal.landStroke;
          ctx.lineWidth = (isNigeria ? 1.4 : 0.7) * dpr;
          ctx.stroke();
        }
      }

      // Admin-1 boundaries + labels at deep zoom.
      const labelCandidates = [];
      if (deep && deepState === "ready" && deepData) {
        const sel = selectedPoint();
        for (const feature of deepData.admin1) {
          if (!bboxInView(feature.bbox)) continue;
          const isNigeria = feature.country === "Nigeria";
          const containsSelected = sel && sel.latitude != null &&
            sel.longitude >= feature.bbox[0] && sel.longitude <= feature.bbox[2] &&
            sel.latitude >= feature.bbox[1] && sel.latitude <= feature.bbox[3];
          for (const flat of feature.rings) {
            ctx.beginPath();
            let lonI = 0, latI = 0, started = false;
            for (let i = 0; i < flat.length; i += 2) {
              lonI += flat[i]; latI += flat[i + 1];
              const [x, y, z] = projectLonLat(lonI / 1000, latI / 1000);
              if (z < -0.02) { started = false; continue; }
              if (!started) { ctx.moveTo(x, y); started = true; } else ctx.lineTo(x, y);
            }
            ctx.closePath();
            ctx.fillStyle = containsSelected ? pal.adminSelected
              : isNigeria ? pal.adminNigeria : pal.admin;
            ctx.fill();
            ctx.strokeStyle = containsSelected ? pal.selectedStroke
              : isNigeria ? pal.adminNigeriaStroke : pal.adminStroke;
            ctx.lineWidth = (containsSelected ? 1.8 : 0.9) * dpr;
            ctx.stroke();
          }
          if (state.zoom >= 4.5 && inView(feature.lon, feature.lat)) {
            const [x, y, z] = projectLonLat(feature.lon, feature.lat);
            if (z > 0) {
              const spanDeg = Math.max(feature.bbox[2] - feature.bbox[0],
                                       feature.bbox[3] - feature.bbox[1]);
              const screenSpan = spanDeg * D2R * radius;
              if (screenSpan > 64 * dpr || containsSelected) {
                labelCandidates.push({
                  text: feature.name, x: x - 20 * dpr, y,
                  font: `600 ${clamp(11 * dpr + state.zoom / 14, 11, 17) * dpr}px ${"Inter, sans-serif"}`,
                  color: containsSelected ? pal.labelSelected : pal.label,
                  priority: containsSelected ? -1 : 10 - Math.min(9, screenSpan / (90 * dpr)),
                });
              }
            }
          }
        }
        // Populated places: nearby city/community context.
        if (state.zoom >= 9) {
          const maxRank = state.zoom < 25 ? 4 : state.zoom < 70 ? 7 : state.zoom < 160 ? 9 : 10;
          const visiblePlaces = deepData.places
            .filter((p) => p.rank <= maxRank && inView(p.lon, p.lat))
            .sort((a, b2) => a.rank - b2.rank || b2.pop - a.pop)
            .slice(0, 90);
          for (const place of visiblePlaces) {
            const [x, y, z] = projectLonLat(place.lon, place.lat);
            if (z <= 0) continue;
            labelCandidates.push({
              text: place.name, x: x + 9 * dpr, y,
              font: `${place.capital ? "700" : "550"} ${clamp(10.5 * dpr + state.zoom / 22, 10.5, 15) * dpr}px Inter, sans-serif`,
              color: place.capital ? pal.placeCapital : pal.place,
              dot: place.capital ? pal.dotCapital : pal.dot,
              priority: place.rank,
            });
          }
        }
      }

      // Heat layer (screen-capped glow so deep zoom stays readable).
      ctx.globalCompositeOperation = light ? "source-over" : "lighter";
      const projected = [];
      for (const point of points) {
        if (point.latitude == null || point.longitude == null) continue;
        const v = rotate(unit(Number(point.longitude), Number(point.latitude)));
        if (v[2] < 0.02) continue;
        const [x, y] = project(v);
        if (x < -120 || x > w + 120 || y < -120 || y > h + 120) continue;
        const heat = clamp(Number(point.heat || point.severity || 4), 1, 10);
        const glowR = clamp((26 + heat * 7) * dpr * (0.55 + v[2] * 0.45), 18 * dpr, 96 * dpr);
        const grad = ctx.createRadialGradient(x, y, 0, x, y, glowR);
        grad.addColorStop(0, heatColor(point, light ? 0.38 : 0.50, light));
        grad.addColorStop(0.45, heatColor(point, light ? 0.18 : 0.22, light));
        grad.addColorStop(1, heatColor(point, 0, light));
        ctx.fillStyle = grad;
        ctx.beginPath(); ctx.arc(x, y, glowR, 0, 7); ctx.fill();
        projected.push({ point, x, y, z: v[2], heat });
      }
      ctx.globalCompositeOperation = "source-over";

      // Markers + pulse rings; selected gets fixed target rings at depth.
      const pulse = reduced ? 0.5 : (now % 2200) / 2200;
      for (const item of projected) {
        const selected = item.point.id === state.selectedId;
        const hovered = item.point.id === state.hoverId;
        const core = clamp((3 + item.heat * 0.55) * dpr, 3 * dpr, 8.5 * dpr);
        ctx.strokeStyle = heatColor(item.point, selected || hovered ? 0.95 : 0.55, light);
        ctx.lineWidth = (selected ? 2 : 1.1) * dpr;
        ctx.beginPath();
        ctx.arc(item.x, item.y, core + (4 + pulse * (selected ? 15 : 9)) * dpr, 0, 7);
        ctx.stroke();
        if (selected && state.zoom >= 3) {
          for (const ringR of [24, 42, 62]) {
            ctx.strokeStyle = pal.ring;
            ctx.lineWidth = 1.1 * dpr;
            ctx.beginPath(); ctx.arc(item.x, item.y, ringR * dpr, 0, 7); ctx.stroke();
          }
          ctx.strokeStyle = pal.crosshair;
          ctx.beginPath();
          ctx.moveTo(item.x - 74 * dpr, item.y); ctx.lineTo(item.x - 30 * dpr, item.y);
          ctx.moveTo(item.x + 30 * dpr, item.y); ctx.lineTo(item.x + 74 * dpr, item.y);
          ctx.moveTo(item.x, item.y - 74 * dpr); ctx.lineTo(item.x, item.y - 30 * dpr);
          ctx.moveTo(item.x, item.y + 30 * dpr); ctx.lineTo(item.x, item.y + 74 * dpr);
          ctx.stroke();
        }
        ctx.fillStyle = selected ? pal.markerCore : heatColor(item.point, 0.98, light);
        ctx.beginPath(); ctx.arc(item.x, item.y, selected ? core + 1.4 * dpr : core, 0, 7); ctx.fill();
        if (selected) {
          ctx.strokeStyle = pal.markerOutline;
          ctx.lineWidth = 1.6 * dpr;
          ctx.beginPath(); ctx.arc(item.x, item.y, core + 5.5 * dpr, 0, 7); ctx.stroke();
        }
      }
      state.projected = projected;

      labelCandidates.sort((a, b2) => a.priority - b2.priority);
      drawLabels(labelCandidates, w, h, pal);

      if (globeFade > 0) {
        const shade = ctx.createRadialGradient(
          cx - radius * 0.55, cy - radius * 0.55, radius * 0.25, cx, cy, radius * 1.12);
        shade.addColorStop(0, `${pal.shadeLight}${0.10 * globeFade})`);
        shade.addColorStop(0.5, `${pal.shadeLight}0)`);
        shade.addColorStop(1, `${pal.shadeDark}${(light ? 0.18 : 0.46) * globeFade})`);
        ctx.fillStyle = shade;
        ctx.fillRect(cx - radius, cy - radius, radius * 2, radius * 2);
      }
      ctx.restore();

      if (state.zoom < 2.6) {
        ctx.strokeStyle = pal.limb;
        ctx.lineWidth = Math.max(1, dpr);
        ctx.beginPath(); ctx.arc(cx, cy, radius, 0, 7); ctx.stroke();
      }

      // Nigeria home-base label at globe/continent depth.
      if (state.zoom < 4) {
        const ng = rotate(unit(8.68, 9.08));
        if (ng[2] > 0.25) {
          const [x, y] = [cx + ng[0] * radius, cy - ng[1] * radius];
          ctx.fillStyle = pal.homeLabel;
          ctx.font = `600 ${clamp(radius / 26, 10, 15)}px ui-monospace, monospace`;
          ctx.fillText("NIGERIA · HOME BASE", x + 10, y - 8);
          ctx.strokeStyle = pal.homeLine;
          ctx.beginPath(); ctx.moveTo(x, y); ctx.lineTo(x + 8, y - 6); ctx.stroke();
        }
      }

      // Selected location callout: place + honest precision.
      const sel = selectedPoint();
      const selItem = projected.find((item) => item.point.id === state.selectedId);
      if (sel && selItem && state.zoom >= 2.4) {
        const label = sel.location_label || sel.location || sel.country_label || "Reported location";
        const sub = precisionText(sel);
        ctx.font = `700 ${13 * dpr}px Inter, sans-serif`;
        const width = Math.max(ctx.measureText(label).width,
                               ctx.measureText(sub).width) + 22 * dpr;
        const boxX = clamp(selItem.x + 18 * dpr, 8, w - width - 8);
        const boxY = clamp(selItem.y - 58 * dpr, 8, h - 62 * dpr);
        ctx.fillStyle = pal.calloutBg;
        ctx.strokeStyle = pal.calloutStroke;
        ctx.lineWidth = dpr;
        ctx.beginPath();
        ctx.roundRect(boxX, boxY, width, 50 * dpr, 10 * dpr);
        ctx.fill(); ctx.stroke();
        ctx.fillStyle = pal.calloutTitle;
        ctx.fillText(label, boxX + 11 * dpr, boxY + 19 * dpr);
        ctx.font = `600 ${10.5 * dpr}px ui-monospace, monospace`;
        ctx.fillStyle = pal.calloutSub;
        ctx.fillText(sub.toUpperCase(), boxX + 11 * dpr, boxY + 38 * dpr);
      }
      updateHud();
    }

    function animateTo(target, duration = 1500) {
      const from = { lon: state.lon, lat: state.lat, zoom: state.zoom };
      const to = {
        lon: from.lon + lonDiff(target.lon, from.lon),
        lat: clamp(target.lat, -82, 82),
        zoom: clamp(target.zoom, MIN_ZOOM, MAX_ZOOM),
      };
      state.auto = false;
      state.velLon = 0; state.velLat = 0;
      maybeLoadDeep();
      if (reduced || duration <= 0) {
        state.lon = wrapLon(to.lon); state.lat = to.lat; state.zoom = to.zoom;
        state.anim = null; draw(performance.now()); return;
      }
      state.anim = { from, to, start: performance.now(), duration };
    }

    function frame(now) {
      if (state.destroyed) return;
      const dt = clamp((now - state.last) / 16.7, 0.2, 3);
      state.last = now;
      if (state.anim) {
        const t = clamp((now - state.anim.start) / state.anim.duration, 0, 1);
        const ease = t < 0.5 ? 4 * t * t * t : 1 - Math.pow(-2 * t + 2, 3) / 2;
        const { from, to } = state.anim;
        state.lon = wrapLon(from.lon + (to.lon - from.lon) * ease);
        state.lat = from.lat + (to.lat - from.lat) * ease;
        state.zoom = Math.exp(Math.log(from.zoom) + (Math.log(to.zoom) - Math.log(from.zoom)) * ease);
        if (t >= 1) state.anim = null;
        maybeLoadDeep();
      } else if (!state.dragging) {
        if (state.auto && state.zoom < 1.7) {
          state.lon += state.velLon * dt;
        } else {
          state.lon += state.velLon * dt;
          state.lat = clamp(state.lat + state.velLat * dt, -82, 82);
          state.velLon *= 0.94;
          state.velLat *= 0.94;
        }
      }
      state.lon = wrapLon(state.lon);
      // At depth, 20fps is plenty for the pulse and saves phone battery;
      // animation/dragging always draw at full rate.
      const idleDeep = !state.anim && !state.dragging && state.zoom >= 1.7;
      if (!idleDeep || now - (state.lastDraw || 0) >= 50) {
        state.lastDraw = now;
        draw(now);
      }
      state.raf = requestAnimationFrame(frame);
    }

    function nearest(clientX, clientY) {
      const rect = canvas.getBoundingClientRect();
      const scaleX = canvas.width / rect.width, scaleY = canvas.height / rect.height;
      const x = (clientX - rect.left) * scaleX, y = (clientY - rect.top) * scaleY;
      let best = null, bestDist = 30 * scaleX;
      for (const item of state.projected) {
        const d = Math.hypot(item.x - x, item.y - y);
        if (d < bestDist) { best = item; bestDist = d; }
      }
      return best;
    }

    function select(point, open = false) {
      if (!point) return;
      state.selectedId = point.id;
      if (typeof options.onSelect === "function") options.onSelect(point, open);
      draw(performance.now());
    }

    function focusPoint(point) {
      if (!point || point.latitude == null || point.longitude == null) return;
      select(point, false);
      let zoom = zoomForPrecision(point.location_precision);
      animateTo({ lon: Number(point.longitude), lat: Number(point.latitude), zoom }, 1700);
      // If the named place is actually a state/region, fit its boundary
      // instead of pretending community precision.
      if (point.location_precision === "named place") {
        loadDeep().then((data) => {
          if (!data || state.destroyed || state.selectedId !== point.id) return;
          const label = String(point.location_label || point.location || "").toLowerCase();
          const bare = (name) => name.toLowerCase()
            .replace(/\s+(state|province|region|department|county)$/, "");
          const feature = data.admin1.find((f) =>
            (label.startsWith(f.name.toLowerCase()) || label.startsWith(bare(f.name))) &&
            (!point.country_label || f.country === point.country_label));
          if (feature) {
            const span = Math.max(feature.bbox[2] - feature.bbox[0],
                                  feature.bbox[3] - feature.bbox[1], 0.4);
            zoom = clamp(52 / span, 5, 60);
            animateTo({ lon: feature.lon, lat: feature.lat, zoom }, 900);
          }
          draw(performance.now());
        });
      } else {
        loadDeep().then(() => draw(performance.now()));
      }
    }

    let dragStart = null;
    canvas.addEventListener("pointerdown", (event) => {
      canvas.setPointerCapture(event.pointerId);
      state.pointers.set(event.pointerId, { x: event.clientX, y: event.clientY });
      if (state.pointers.size === 2) {
        const [a, b] = [...state.pointers.values()];
        state.pinchDistance = Math.hypot(a.x - b.x, a.y - b.y);
      }
      dragStart = { x: event.clientX, y: event.clientY, lon: state.lon, lat: state.lat, moved: false, t: performance.now() };
      state.dragging = true;
      state.auto = false;
      state.anim = null;
      canvas.classList.add("dragging");
    });
    canvas.addEventListener("pointermove", (event) => {
      if (state.pointers.has(event.pointerId)) {
        state.pointers.set(event.pointerId, { x: event.clientX, y: event.clientY });
      }
      if (state.pointers.size === 2) {
        const [a, b] = [...state.pointers.values()];
        const dist = Math.hypot(a.x - b.x, a.y - b.y);
        if (state.pinchDistance) {
          state.zoom = clamp(state.zoom * (dist / state.pinchDistance), MIN_ZOOM, MAX_ZOOM);
          maybeLoadDeep();
        }
        state.pinchDistance = dist;
        if (dragStart) dragStart.moved = true;
        return;
      }
      if (state.dragging && dragStart) {
        const rect = canvas.getBoundingClientRect();
        const radiusCss = Math.min(rect.width, rect.height) * 0.465 * state.zoom;
        const degPerPx = 1 / (radiusCss * D2R);
        const dx = event.clientX - dragStart.x, dy = event.clientY - dragStart.y;
        if (Math.hypot(dx, dy) > 4) dragStart.moved = true;
        const cosLat = Math.max(0.2, Math.cos(state.lat * D2R));
        state.lon = wrapLon(dragStart.lon - dx * degPerPx / cosLat);
        state.lat = clamp(dragStart.lat + dy * degPerPx, -82, 82);
        state.velLon = -dx * degPerPx * 0.02;
        state.velLat = dy * degPerPx * 0.012;
        tooltip.hidden = true;
        return;
      }
      const hit = nearest(event.clientX, event.clientY);
      state.hoverId = hit ? hit.point.id : null;
      canvas.style.cursor = hit ? "pointer" : "grab";
      if (hit) {
        const rect = container.getBoundingClientRect();
        tooltip.hidden = false;
        tooltip.style.left = clamp(event.clientX - rect.left + 14, 8, rect.width - 250) + "px";
        tooltip.style.top = clamp(event.clientY - rect.top + 14, 8, rect.height - 90) + "px";
        tooltip.innerHTML = "";
        const title = document.createElement("strong");
        title.textContent = hit.point.headline || hit.point.title || "Development";
        const meta = document.createElement("span");
        meta.textContent = `${hit.point.location_label || hit.point.country_label || ""} · ${precisionText(hit.point)} · Heat ${Number(hit.point.heat || 0).toFixed(1)}/10`;
        tooltip.append(title, meta);
      } else {
        tooltip.hidden = true;
      }
    });
    function endPointer(event) {
      state.pointers.delete(event.pointerId);
      canvas.classList.remove("dragging");
      if (dragStart && !dragStart.moved && performance.now() - dragStart.t < 450) {
        const hit = nearest(event.clientX, event.clientY);
        if (hit) focusPoint(hit.point);
      }
      dragStart = null;
      state.dragging = state.pointers.size > 0;
    }
    canvas.addEventListener("pointerup", endPointer);
    canvas.addEventListener("pointercancel", endPointer);
    canvas.addEventListener("pointerleave", () => { tooltip.hidden = true; state.hoverId = null; });
    canvas.addEventListener("wheel", (event) => {
      event.preventDefault();
      state.anim = null;
      state.auto = false;
      state.zoom = clamp(state.zoom * Math.exp(-event.deltaY * 0.0016), MIN_ZOOM, MAX_ZOOM);
      maybeLoadDeep();
    }, { passive: false });
    canvas.addEventListener("dblclick", (event) => {
      const hit = nearest(event.clientX, event.clientY);
      if (hit) select(hit.point, true);
      else animateTo({ lon: state.lon, lat: state.lat, zoom: state.zoom * 2.4 }, 650);
    });
    canvas.addEventListener("keydown", (event) => {
      const b = viewBounds();
      const stepLon = Math.max(0.02, b.lonSpan / 4);
      const stepLat = Math.max(0.02, b.latSpan / 4);
      if (event.key === "ArrowLeft") state.lon = wrapLon(state.lon - stepLon);
      else if (event.key === "ArrowRight") state.lon = wrapLon(state.lon + stepLon);
      else if (event.key === "ArrowUp") state.lat = clamp(state.lat + stepLat, -82, 82);
      else if (event.key === "ArrowDown") state.lat = clamp(state.lat - stepLat, -82, 82);
      else if (event.key === "+" || event.key === "=") animateTo({ lon: state.lon, lat: state.lat, zoom: state.zoom * 1.65 }, 450);
      else if (event.key === "-") animateTo({ lon: state.lon, lat: state.lat, zoom: state.zoom / 1.65 }, 450);
      else if (event.key === "0") animateTo({ lon: 12, lat: 14, zoom: 1 }, 900);
      else if (event.key.toLowerCase() === "n") animateTo({ lon: 8.68, lat: 9.08, zoom: 4.2 }, 1100);
      else return;
      event.preventDefault();
      state.auto = false;
      state.velLon = 0; state.velLat = 0;
      maybeLoadDeep();
    });

    const onThemeChange = () => draw(performance.now());
    window.addEventListener("catalyst-theme-change", onThemeChange);
    const observer = new ResizeObserver(resize);
    observer.observe(container);
    resize();
    state.raf = requestAnimationFrame(frame);

    return {
      select,
      focusPoint,
      focusLocation(lon, lat, zoom) { animateTo({ lon, lat, zoom }, 1400); },
      reset() {
        animateTo({ lon: 12, lat: 14, zoom: 1 }, 1100);
        state.auto = !reduced;
        state.velLon = reduced ? 0 : 0.045;
      },
      focusNigeria() { animateTo({ lon: 8.68, lat: 9.08, zoom: 4.2 }, 1300); },
      toggleAuto() {
        if (state.zoom >= 1.7) animateTo({ lon: state.lon, lat: state.lat, zoom: 1 }, 900);
        state.auto = !state.auto;
        if (state.auto) state.velLon = 0.045;
        return state.auto;
      },
      zoomBy(factor) {
        animateTo({ lon: state.lon, lat: state.lat, zoom: state.zoom * factor }, 550);
      },
      getState() {
        return { lon: state.lon, lat: state.lat, zoom: state.zoom,
                 level: levelForZoom(state.zoom), deepState,
                 selectedId: state.selectedId };
      },
      destroy() {
        state.destroyed = true;
        cancelAnimationFrame(state.raf);
        observer.disconnect();
        window.removeEventListener("catalyst-theme-change", onThemeChange);
      },
    };
  }

  const api = { mount, heatColor, palette, isLightTheme, levelForZoom, zoomForPrecision, precisionText, MIN_ZOOM, MAX_ZOOM };
  if (typeof window !== "undefined") window.CatalystGlobe = api;
  if (typeof module !== "undefined" && module.exports) module.exports = api;
})();
