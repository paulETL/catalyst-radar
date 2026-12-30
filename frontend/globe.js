"use strict";
/* Catalyst Radar globe: dependency-free orthographic canvas globe.
   Country boundaries are vendored Natural Earth data (world-data.js).
   No tiles, no API key, no CDN. If canvas/data fail, the caller renders
   an accessible ranked list instead. */
(function () {
  const D2R = Math.PI / 180;
  const clamp = (v, a, b) => Math.max(a, Math.min(b, v));

  function unit(lon, lat) {
    const lo = lon * D2R, la = lat * D2R;
    return [Math.cos(la) * Math.sin(lo), Math.sin(la), Math.cos(la) * Math.cos(lo)];
  }

  // Precompute unit vectors once; 177 countries / ~286 rings at 110m.
  let LAND = null;
  function land() {
    if (LAND) return LAND;
    const raw = window.CATALYST_WORLD || [];
    LAND = raw.map(([name, rings]) => ({
      name,
      rings: rings.map((ring) => ring.map(([lon, lat]) => unit(lon, lat))),
    }));
    return LAND;
  }

  function heatColor(point, alpha) {
    const impact = Number(point.nigeria_impact || 0);
    const heat = Number(point.heat || point.severity || 0);
    if (impact >= 7 || heat >= 7.5) return `rgba(255,72,48,${alpha})`;
    if (impact >= 4.5 || heat >= 5.5) return `rgba(255,166,0,${alpha})`;
    if (heat >= 4) return `rgba(255,214,64,${alpha})`;
    return `rgba(64,196,255,${alpha})`;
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
      "Drag to rotate. Use the signal list beside the globe to open a story without the canvas.");
    canvas.tabIndex = 0;
    container.appendChild(canvas);
    const tooltip = document.createElement("div");
    tooltip.className = "globe-tooltip";
    tooltip.hidden = true;
    container.appendChild(tooltip);
    const ctx = canvas.getContext("2d");
    if (!ctx) return null;

    const reduced = window.matchMedia("(prefers-reduced-motion: reduce)").matches;
    const state = {
      lon: options.lon ?? 12,          // start facing Africa/Europe, Nigeria visible
      lat: options.lat ?? 14,
      zoom: 1,
      velLon: reduced ? 0 : 0.045,     // degrees per frame at 60fps-ish
      velLat: 0,
      dragging: false,
      auto: !reduced,
      selectedId: options.selectedId || (points[0] && points[0].id) || null,
      hoverId: null,
      raf: 0,
      last: performance.now(),
      projected: [],
      destroyed: false,
      pointers: new Map(),
      pinchDistance: 0,
    };

    // Deterministic starfield.
    const stars = Array.from({ length: 170 }, (_, i) => {
      const x = Math.sin(i * 127.1) * 43758.5453;
      const y = Math.sin(i * 311.7) * 12543.123;
      return { x: x - Math.floor(x), y: y - Math.floor(y), r: 0.4 + ((i * 37) % 10) / 9, a: 0.25 + ((i * 53) % 10) / 14 };
    });

    function resize() {
      const rect = container.getBoundingClientRect();
      const dpr = Math.min(window.devicePixelRatio || 1, 2);
      canvas.width = Math.max(320, Math.round(rect.width * dpr));
      canvas.height = Math.max(320, Math.round(rect.height * dpr));
      canvas.style.width = rect.width + "px";
      canvas.style.height = rect.height + "px";
      draw(performance.now());
    }

    function rotate(v) {
      // Rotate so centre lon/lat faces viewer; viewer z is out of screen.
      const lo = -state.lon * D2R, la = state.lat * D2R;
      const x1 = v[0] * Math.cos(lo) + v[2] * Math.sin(lo);
      const z1 = -v[0] * Math.sin(lo) + v[2] * Math.cos(lo);
      const y2 = v[1] * Math.cos(la) - z1 * Math.sin(la);
      const z2 = v[1] * Math.sin(la) + z1 * Math.cos(la);
      return [x1, y2, z2];
    }

    function clipHemisphere(ring) {
      // Sutherland–Hodgman against z >= -0.015 in rotated space, so land
      // is cut cleanly at the limb instead of chorded across the disc.
      const rotated = ring.map(rotate);
      const out = [];
      for (let i = 0; i < rotated.length; i++) {
        const cur = rotated[i];
        const prev = rotated[(i + rotated.length - 1) % rotated.length];
        const curIn = cur[2] >= -0.015, prevIn = prev[2] >= -0.015;
        if (curIn !== prevIn) {
          const t = (prev[2] + 0.015) / (prev[2] - cur[2] || 1e-9);
          out.push([
            prev[0] + (cur[0] - prev[0]) * t,
            prev[1] + (cur[1] - prev[1]) * t,
            -0.015,
          ]);
        }
        if (curIn) out.push(cur);
      }
      return out;
    }

    function draw(now) {
      if (state.destroyed) return;
      const w = canvas.width, h = canvas.height;
      if (!w || !h) return;
      const cx = w / 2, cy = h / 2;
      const radius = Math.min(w, h) * 0.465 * state.zoom;
      ctx.clearRect(0, 0, w, h);

      // Deep-space backdrop + stars.
      const bg = ctx.createRadialGradient(cx, cy, radius * 0.2, cx, cy, Math.max(w, h) * 0.75);
      bg.addColorStop(0, "#0a1626");
      bg.addColorStop(0.55, "#050b16");
      bg.addColorStop(1, "#02040a");
      ctx.fillStyle = bg;
      ctx.fillRect(0, 0, w, h);
      for (const s of stars) {
        ctx.globalAlpha = s.a;
        ctx.fillStyle = "#cfe8ff";
        ctx.beginPath(); ctx.arc(s.x * w, s.y * h, s.r, 0, 7); ctx.fill();
      }
      ctx.globalAlpha = 1;

      // Atmosphere halo.
      const halo = ctx.createRadialGradient(cx, cy, radius * 0.96, cx, cy, radius * 1.22);
      halo.addColorStop(0, "rgba(64,196,255,0.34)");
      halo.addColorStop(0.55, "rgba(64,196,255,0.12)");
      halo.addColorStop(1, "rgba(64,196,255,0)");
      ctx.fillStyle = halo;
      ctx.beginPath(); ctx.arc(cx, cy, radius * 1.22, 0, 7); ctx.fill();

      // Ocean sphere with light from upper left.
      const ocean = ctx.createRadialGradient(
        cx - radius * 0.42, cy - radius * 0.46, radius * 0.1, cx, cy, radius * 1.05);
      ocean.addColorStop(0, "#1d4e6e");
      ocean.addColorStop(0.45, "#0e2c47");
      ocean.addColorStop(0.82, "#071a2e");
      ocean.addColorStop(1, "#04101f");
      ctx.fillStyle = ocean;
      ctx.beginPath(); ctx.arc(cx, cy, radius, 0, 7); ctx.fill();

      ctx.save();
      ctx.beginPath(); ctx.arc(cx, cy, radius, 0, 7); ctx.clip();

      const project = (v) => [cx + v[0] * radius, cy - v[1] * radius, v[2]];

      // Graticule every 20 degrees.
      ctx.lineWidth = Math.max(0.6, radius / 520);
      for (let lon = -180; lon < 180; lon += 20) {
        ctx.strokeStyle = lon === 0 ? "rgba(125,211,252,0.30)" : "rgba(125,211,252,0.13)";
        ctx.beginPath();
        let started = false;
        for (let lat = -85; lat <= 85; lat += 3) {
          const v = rotate(unit(lon, lat));
          if (v[2] < 0) { started = false; continue; }
          const [x, y] = project(v);
          if (!started) { ctx.moveTo(x, y); started = true; } else ctx.lineTo(x, y);
        }
        ctx.stroke();
      }
      for (let lat = -60; lat <= 60; lat += 20) {
        ctx.strokeStyle = lat === 0 ? "rgba(125,211,252,0.30)" : "rgba(125,211,252,0.13)";
        ctx.beginPath();
        let started = false;
        for (let lon = -180; lon <= 180; lon += 3) {
          const v = rotate(unit(lon, lat));
          if (v[2] < 0) { started = false; continue; }
          const [x, y] = project(v);
          if (!started) { ctx.moveTo(x, y); started = true; } else ctx.lineTo(x, y);
        }
        ctx.stroke();
      }

      // Land + country borders. Nigeria is the home base: warm fill,
      // gold border, still one country among worldwide coverage.
      for (const country of countries) {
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
          ctx.fillStyle = isNigeria ? "rgba(22,101,52,0.96)" : "rgba(18,52,74,0.96)";
          ctx.fill();
          ctx.strokeStyle = isNigeria ? "rgba(250,204,21,0.95)" : "rgba(125,211,252,0.38)";
          ctx.lineWidth = isNigeria ? Math.max(1.2, radius / 300) : Math.max(0.55, radius / 620);
          ctx.stroke();
        }
      }

      // Heat layer: additive radial glow, sized by heat and clustered
      // naturally where events concentrate.
      ctx.globalCompositeOperation = "lighter";
      const projected = [];
      for (const point of points) {
        if (point.latitude == null || point.longitude == null) continue;
        const v = rotate(unit(Number(point.longitude), Number(point.latitude)));
        if (v[2] < 0.02) continue;
        const [x, y] = project(v);
        const heat = clamp(Number(point.heat || point.severity || 4), 1, 10);
        const glowR = radius * (0.035 + heat * 0.011) * (0.55 + v[2] * 0.45);
        const grad = ctx.createRadialGradient(x, y, 0, x, y, glowR);
        grad.addColorStop(0, heatColor(point, 0.50));
        grad.addColorStop(0.45, heatColor(point, 0.22));
        grad.addColorStop(1, heatColor(point, 0));
        ctx.fillStyle = grad;
        ctx.beginPath(); ctx.arc(x, y, glowR, 0, 7); ctx.fill();
        projected.push({ point, x, y, z: v[2], heat });
      }
      ctx.globalCompositeOperation = "source-over";

      // Markers + pulse rings.
      const pulse = reduced ? 0.5 : (now % 2200) / 2200;
      for (const item of projected) {
        const selected = item.point.id === state.selectedId;
        const hovered = item.point.id === state.hoverId;
        const core = clamp(radius * 0.006 + item.heat * radius * 0.0009, 2.2, 7.5);
        ctx.strokeStyle = heatColor(item.point, selected || hovered ? 0.95 : 0.55);
        ctx.lineWidth = selected ? 2 : 1;
        ctx.beginPath();
        ctx.arc(item.x, item.y, core + 3 + pulse * (selected ? 13 : 8), 0, 7);
        ctx.stroke();
        ctx.fillStyle = selected ? "#ffffff" : heatColor(item.point, 0.98);
        ctx.beginPath(); ctx.arc(item.x, item.y, selected ? core + 1.2 : core, 0, 7); ctx.fill();
        if (selected) {
          ctx.strokeStyle = "rgba(255,255,255,0.9)";
          ctx.beginPath(); ctx.arc(item.x, item.y, core + 5, 0, 7); ctx.stroke();
        }
      }
      state.projected = projected;

      // Terminator shading + specular sheen.
      const shade = ctx.createRadialGradient(
        cx - radius * 0.55, cy - radius * 0.55, radius * 0.25, cx, cy, radius * 1.12);
      shade.addColorStop(0, "rgba(255,255,255,0.10)");
      shade.addColorStop(0.5, "rgba(255,255,255,0)");
      shade.addColorStop(1, "rgba(0,0,0,0.46)");
      ctx.fillStyle = shade;
      ctx.fillRect(cx - radius, cy - radius, radius * 2, radius * 2);
      ctx.restore();

      // Limb.
      ctx.strokeStyle = "rgba(125,211,252,0.65)";
      ctx.lineWidth = Math.max(1, radius / 420);
      ctx.beginPath(); ctx.arc(cx, cy, radius, 0, 7); ctx.stroke();

      // Nigeria home-base label when visible.
      const ng = rotate(unit(8.68, 9.08));
      if (ng[2] > 0.25) {
        const [x, y] = [cx + ng[0] * radius, cy - ng[1] * radius];
        ctx.fillStyle = "rgba(250,204,21,0.95)";
        ctx.font = `600 ${clamp(radius / 26, 10, 15)}px ui-monospace, monospace`;
        ctx.fillText("NIGERIA · HOME BASE", x + 10, y - 8);
        ctx.strokeStyle = "rgba(250,204,21,0.7)";
        ctx.beginPath(); ctx.moveTo(x, y); ctx.lineTo(x + 8, y - 6); ctx.stroke();
      }
    }

    function frame(now) {
      if (state.destroyed) return;
      const dt = clamp((now - state.last) / 16.7, 0.2, 3);
      state.last = now;
      if (!state.dragging) {
        if (state.auto) state.lon += state.velLon * dt;
        else {
          state.lon += state.velLon * dt;
          state.lat = clamp(state.lat + state.velLat * dt, -62, 62);
          state.velLon *= 0.94;
          state.velLat *= 0.94;
        }
      }
      state.lon = ((state.lon + 540) % 360) - 180;
      draw(now);
      state.raf = requestAnimationFrame(frame);
    }

    function nearest(clientX, clientY) {
      const rect = canvas.getBoundingClientRect();
      const scaleX = canvas.width / rect.width, scaleY = canvas.height / rect.height;
      const x = (clientX - rect.left) * scaleX, y = (clientY - rect.top) * scaleY;
      let best = null, bestDist = 24 * scaleX;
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
          state.zoom = clamp(state.zoom * (dist / state.pinchDistance), 0.82, 1.85);
        }
        state.pinchDistance = dist;
        if (dragStart) dragStart.moved = true;
        return;
      }
      if (state.dragging && dragStart) {
        const rect = canvas.getBoundingClientRect();
        const dx = event.clientX - dragStart.x, dy = event.clientY - dragStart.y;
        if (Math.hypot(dx, dy) > 4) dragStart.moved = true;
        state.lon = dragStart.lon - dx / rect.width * 190 / state.zoom;
        state.lat = clamp(dragStart.lat + dy / rect.height * 130 / state.zoom, -62, 62);
        state.velLon = -dx * 0.004;
        state.velLat = dy * 0.002;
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
        meta.textContent = `${hit.point.location_label || hit.point.country_label || ""} · Heat ${Number(hit.point.heat || 0).toFixed(1)}/10`;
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
        if (hit) select(hit.point, false);
      }
      dragStart = null;
      state.dragging = state.pointers.size > 0;
    }
    canvas.addEventListener("pointerup", endPointer);
    canvas.addEventListener("pointercancel", endPointer);
    canvas.addEventListener("pointerleave", () => { tooltip.hidden = true; state.hoverId = null; });
    canvas.addEventListener("wheel", (event) => {
      event.preventDefault();
      state.zoom = clamp(state.zoom * (event.deltaY < 0 ? 1.09 : 0.92), 0.82, 1.85);
    }, { passive: false });
    canvas.addEventListener("dblclick", (event) => {
      const hit = nearest(event.clientX, event.clientY);
      if (hit) select(hit.point, true);
    });
    canvas.addEventListener("keydown", (event) => {
      const step = event.shiftKey ? 14 : 6;
      if (event.key === "ArrowLeft") state.lon -= step;
      else if (event.key === "ArrowRight") state.lon += step;
      else if (event.key === "ArrowUp") state.lat = clamp(state.lat + step, -62, 62);
      else if (event.key === "ArrowDown") state.lat = clamp(state.lat - step, -62, 62);
      else if (event.key === "+" || event.key === "=") state.zoom = clamp(state.zoom * 1.12, 0.82, 1.85);
      else if (event.key === "-") state.zoom = clamp(state.zoom * 0.9, 0.82, 1.85);
      else return;
      event.preventDefault();
      state.auto = false;
    });

    const observer = new ResizeObserver(resize);
    observer.observe(container);
    resize();
    state.raf = requestAnimationFrame(frame);

    return {
      select,
      focusPoint(point) {
        if (!point || point.latitude == null) return;
        state.lon = Number(point.longitude);
        state.lat = clamp(Number(point.latitude), -55, 55);
        state.auto = false;
        select(point, false);
      },
      reset() {
        state.lon = 12; state.lat = 14; state.zoom = 1;
        state.auto = !reduced; state.velLon = reduced ? 0 : 0.045;
      },
      toggleAuto() {
        state.auto = !state.auto;
        if (state.auto) state.velLon = 0.045;
        return state.auto;
      },
      zoomBy(factor) { state.zoom = clamp(state.zoom * factor, 0.82, 1.85); },
      destroy() {
        state.destroyed = true;
        cancelAnimationFrame(state.raf);
        observer.disconnect();
      },
    };
  }

  window.CatalystGlobe = { mount, heatColor };
})();
