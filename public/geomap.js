// Zero-dependency Interactive Web Mercator Map Engine (Google-Maps-style pan, zoom, tiles + air-gapped offline vector layer)

const TILE_SIZE = 256;

const esc = (v) =>
  String(v ?? "")
    .replace(/&/g, "&amp;")
    .replace(/</g, "&lt;")
    .replace(/>/g, "&gt;")
    .replace(/"/g, "&quot;");

// High-detail schematic offline India + neighbors + key Maharashtra corridor & highways
const INDIA_COAST = [
  [35.4, 76.2], [33.8, 78.6], [31.9, 78.8], [30.2, 81.0], [28.7, 84.5], [27.9, 88.2],
  [27.4, 92.2], [28.1, 96.4], [26.6, 95.8], [24.8, 94.4], [22.1, 92.7], [22.6, 91.2],
  [23.9, 89.4], [22.0, 88.6], [21.3, 86.9], [19.8, 85.9], [17.7, 83.3], [16.3, 81.6],
  [14.9, 80.1], [13.1, 80.3], [11.4, 79.8], [10.1, 79.3], [8.8, 78.1], [8.08, 77.55],
  [9.3, 76.4], [10.9, 75.8], [12.9, 74.8], [14.8, 74.1], [15.8, 73.7], [17.3, 73.2],
  [18.2, 72.92], [18.64, 72.86], [18.88, 72.93], [18.96, 72.83], [19.08, 72.82],
  [19.24, 72.79], [19.75, 72.72], [20.7, 72.82], [21.65, 72.55], [21.75, 71.9],
  [20.75, 70.95], [22.15, 69.1], [22.8, 69.7], [23.6, 68.5], [24.6, 70.9],
  [26.8, 69.8], [29.6, 73.4], [31.9, 74.5], [34.2, 73.8],
];

const SRI_LANKA = [
  [9.8, 80.0], [8.7, 81.2], [7.2, 81.9], [5.95, 80.5], [6.9, 79.8], [8.6, 79.8],
];

const MAJOR_HIGHWAYS = [
  { name: "Mumbai–Pune Expressway", color: "#fbbf24", pts: [[19.076, 72.8777], [19.033, 73.0297], [18.9894, 73.1175], [18.7546, 73.4062], [18.5913, 73.7389], [18.5204, 73.8567]] },
  { name: "NH48 (Mumbai–Delhi)", color: "#64748b", pts: [[19.076, 72.8777], [19.2183, 72.9781], [21.1702, 72.8311], [22.3072, 73.1812], [23.0225, 72.5714], [26.9124, 75.7873], [28.4595, 77.0266], [28.6139, 77.209]] },
  { name: "NH48 (Pune–Bengaluru–Chennai)", color: "#64748b", pts: [[18.5204, 73.8567], [16.705, 74.2433], [12.9716, 77.5946], [13.0827, 80.2707]] },
  { name: "NH65 (Pune–Hyderabad)", color: "#64748b", pts: [[18.5204, 73.8567], [17.6599, 75.9064], [17.385, 78.4867]] },
  { name: "NH66 (Konkan Coastal)", color: "#64748b", pts: [[18.9894, 73.1175], [18.6414, 72.8722], [16.9902, 73.312], [15.4909, 73.8278], [12.9141, 74.856], [9.9312, 76.2673]] },
];

const REFERENCE_CITIES = [
  { name: "Delhi", lat: 28.6139, lon: 77.209 },
  { name: "Jaipur", lat: 26.9124, lon: 75.7873 },
  { name: "Ahmedabad", lat: 23.0225, lon: 72.5714 },
  { name: "Surat", lat: 21.1702, lon: 72.8311 },
  { name: "Nagpur", lat: 21.1458, lon: 79.0882 },
  { name: "Nashik", lat: 19.9975, lon: 73.7898 },
  { name: "Hyderabad", lat: 17.385, lon: 78.4867 },
  { name: "Kolkata", lat: 22.5726, lon: 88.3639 },
  { name: "Bengaluru", lat: 12.9716, lon: 77.5946 },
  { name: "Chennai", lat: 13.0827, lon: 80.2707 },
  { name: "Kochi", lat: 9.9312, lon: 76.2673 },
  { name: "Goa", lat: 15.4909, lon: 73.8278 },
  { name: "Lonavala", lat: 18.7546, lon: 73.4062, minZoom: 8.5 },
  { name: "Alibaug", lat: 18.6414, lon: 72.8722, minZoom: 8.5 },
  { name: "Panvel", lat: 18.9894, lon: 73.1175, minZoom: 9.0 },
  { name: "Vashi", lat: 19.0771, lon: 72.9986, minZoom: 9.5 },
];

const TILE_URLS = {
  street: (z, x, y) => `https://tile.openstreetmap.org/${z}/${x}/${y}.png`,
  satellite: (z, x, y) => `https://server.arcgisonline.com/ArcGIS/rest/services/World_Imagery/MapServer/tile/${z}/${y}/${x}`,
};

function latLonToWorld(lat, lon, zoom) {
  const clamped = Math.max(-85.0511, Math.min(85.0511, lat));
  const scale = TILE_SIZE * Math.pow(2, zoom);
  const x = ((lon + 180) / 360) * scale;
  const sinLat = Math.sin((clamped * Math.PI) / 180);
  const y = (0.5 - Math.log((1 + sinLat) / (1 - sinLat)) / (4 * Math.PI)) * scale;
  return [x, y];
}

function worldToLatLon(wx, wy, zoom) {
  const scale = TILE_SIZE * Math.pow(2, zoom);
  const lon = (wx / scale) * 360 - 180;
  const n = Math.PI - (2 * Math.PI * wy) / scale;
  const lat = (180 / Math.PI) * Math.atan(0.5 * (Math.exp(n) - Math.exp(-n)));
  return [lat, lon];
}

function metersPerPixel(lat, zoom) {
  return (156543.03392 * Math.cos((lat * Math.PI) / 180)) / Math.pow(2, zoom);
}

function formatScaleBar(mpp) {
  const targets = [500000, 200000, 100000, 50000, 20000, 10000, 5000, 2000, 1000, 500, 200];
  for (const m of targets) {
    const px = m / mpp;
    if (px >= 52 && px <= 130) {
      return { px: Math.round(px), label: m >= 1000 ? `${m / 1000} km` : `${m} m` };
    }
  }
  const fallbackM = mpp * 80;
  return { px: 80, label: fallbackM >= 1000 ? `${Math.round(fallbackM / 1000)} km` : `${Math.round(fallbackM)} m` };
}

export function mountInteractiveMap(container, opts) {
  const {
    locations = [],
    conflicts = [],
    events = [],
    selectedLoc = "",
    showTrack = true,
    viewState,
    onSelectLocation,
    onViewChange,
  } = opts;

  // Persistent map viewport across re-renders
  const vp = viewState || { lat: 18.88, lon: 73.32, zoom: 9.2, layer: "offline", paused: false };
  const clampZoom = (z) => Math.max(4, Math.min(15, z));

  container.innerHTML = `
    <div class="gmap-root" tabindex="0" aria-label="Interactive evidence map">
      <div class="gmap-tiles"></div>
      <svg class="gmap-svg"></svg>

      <!-- Floating Top-Left Layer & Preset Bar -->
      <div class="gmap-float-tl">
        <div class="gmap-seg">
          <button type="button" data-layer="offline" class="${vp.layer === "offline" ? "active" : ""}" title="100% air-gapped built-in vector map">Offline</button>
          <button type="button" data-layer="street" class="${vp.layer === "street" ? "active" : ""}" title="OpenStreetMap street tiles (requires internet)">Street</button>
          <button type="button" data-layer="satellite" class="${vp.layer === "satellite" ? "active" : ""}" title="Esri satellite imagery (requires internet)">Satellite</button>
        </div>
        <div class="gmap-seg">
          <button type="button" data-preset="corridor">Mumbai–Pune</button>
          <button type="button" data-preset="india">All India</button>
          <button type="button" data-preset="fit">Fit Pins</button>
        </div>
      </div>

      <!-- Floating Right Zoom Controls (Google Maps style) -->
      <div class="gmap-float-br">
        <button type="button" data-act="zoomin" title="Zoom in (+)">+</button>
        <button type="button" data-act="zoomout" title="Zoom out (−)">−</button>
        <button type="button" data-act="reset" title="Recenter map">⌖</button>
      </div>

      <!-- Floating Bottom-Left Telemetry: Scale bar + Live cursor coordinates -->
      <div class="gmap-float-bl">
        <div class="gmap-scale"><span class="gmap-scale-bar"></span><span class="gmap-scale-lbl"></span></div>
        <span class="gmap-coords mono"></span>
      </div>

      <div class="gmap-tile-note hidden">Offline mode active — showing built-in vector basemap</div>
      <div class="gmap-tooltip hidden"></div>
    </div>
  `;

  const root = container.querySelector(".gmap-root");
  const tilesLayer = container.querySelector(".gmap-tiles");
  const svg = container.querySelector(".gmap-svg");
  const tooltip = container.querySelector(".gmap-tooltip");
  const scaleBar = container.querySelector(".gmap-scale-bar");
  const scaleLbl = container.querySelector(".gmap-scale-lbl");
  const coordsEl = container.querySelector(".gmap-coords");
  const tileNote = container.querySelector(".gmap-tile-note");

  let W = root.clientWidth || 760;
  let H = root.clientHeight || 440;
  let tileFailed = false;

  const project = (lat, lon) => {
    const [cx, cy] = latLonToWorld(vp.lat, vp.lon, vp.zoom);
    const [wx, wy] = latLonToWorld(lat, lon, vp.zoom);
    return [W / 2 + (wx - cx), H / 2 + (wy - cy)];
  };

  function fitBounds(pts) {
    if (!pts.length) return;
    if (pts.length === 1) {
      vp.lat = pts[0][0];
      vp.lon = pts[0][1];
      vp.zoom = 10;
      return;
    }
    const lats = pts.map((p) => p[0]);
    const lons = pts.map((p) => p[1]);
    const minLat = Math.min(...lats), maxLat = Math.max(...lats);
    const minLon = Math.min(...lons), maxLon = Math.max(...lons);
    vp.lat = (minLat + maxLat) / 2;
    vp.lon = (minLon + maxLon) / 2;
    for (let z = 12; z >= 4; z -= 0.2) {
      const [x1, y1] = latLonToWorld(maxLat, minLon, z);
      const [x2, y2] = latLonToWorld(minLat, maxLon, z);
      if (Math.abs(x2 - x1) < W * 0.72 && Math.abs(y2 - y1) < H * 0.72) {
        vp.zoom = Math.round(z * 10) / 10;
        break;
      }
    }
  }

  function renderTiles() {
    if (vp.layer === "offline") {
      tilesLayer.innerHTML = "";
      tileNote.classList.add("hidden");
      return;
    }
    const tz = Math.max(3, Math.min(15, Math.round(vp.zoom)));
    const scaleFactor = Math.pow(2, vp.zoom - tz);
    const drawSize = TILE_SIZE * scaleFactor;
    const [cx, cy] = latLonToWorld(vp.lat, vp.lon, tz);
    const halfW = W / 2 / scaleFactor;
    const halfH = H / 2 / scaleFactor;
    const minTX = Math.floor((cx - halfW) / TILE_SIZE);
    const maxTX = Math.floor((cx + halfW) / TILE_SIZE);
    const minTY = Math.max(0, Math.floor((cy - halfH) / TILE_SIZE));
    const maxTY = Math.min(Math.pow(2, tz) - 1, Math.floor((cy + halfH) / TILE_SIZE));
    const nTiles = Math.pow(2, tz);
    const urlFn = TILE_URLS[vp.layer];

    const imgs = [];
    for (let ty = minTY; ty <= maxTY; ty++) {
      for (let tx = minTX; tx <= maxTX; tx++) {
        const wrapX = ((tx % nTiles) + nTiles) % nTiles;
        const left = W / 2 + (tx * TILE_SIZE - cx) * scaleFactor;
        const top = H / 2 + (ty * TILE_SIZE - cy) * scaleFactor;
        imgs.push(
          `<img src="${urlFn(tz, wrapX, ty)}" alt="" draggable="false" style="left:${left.toFixed(1)}px;top:${top.toFixed(1)}px;width:${(drawSize + 0.6).toFixed(1)}px;height:${(drawSize + 0.6).toFixed(1)}px;" />`
        );
      }
    }
    tilesLayer.innerHTML = imgs.join("");
    tileFailed = false;
    tileNote.classList.add("hidden");
    tilesLayer.querySelectorAll("img").forEach((img) => {
      img.addEventListener("error", () => {
        img.style.display = "none";
        if (!tileFailed) {
          tileFailed = true;
          tileNote.classList.remove("hidden");
        }
      });
    });
  }

  function render() {
    W = root.clientWidth || 760;
    H = root.clientHeight || 440;
    svg.setAttribute("viewBox", `0 0 ${W} ${H}`);
    svg.setAttribute("width", W);
    svg.setAttribute("height", H);

    renderTiles();
    const isRaster = vp.layer !== "offline" && !tileFailed;

    // Update scale bar & center coordinates
    const mpp = metersPerPixel(vp.lat, vp.zoom);
    const sc = formatScaleBar(mpp);
    scaleBar.style.width = `${sc.px}px`;
    scaleLbl.textContent = sc.label;
    coordsEl.textContent = `${vp.lat.toFixed(4)}°N, ${vp.lon.toFixed(4)}°E · z${vp.zoom.toFixed(1)}`;

    // Offline vector basemap (ocean + India landmass + subtle lat/lon grid + highways + reference cities)
    let baseSvg = "";
    if (!isRaster) {
      const indiaPts = INDIA_COAST.map(([la, lo]) => project(la, lo).map((n) => n.toFixed(1)).join(",")).join(" ");
      const slPts = SRI_LANKA.map(([la, lo]) => project(la, lo).map((n) => n.toFixed(1)).join(",")).join(" ");
      const stepDeg = vp.zoom >= 9 ? 0.5 : vp.zoom >= 6.5 ? 2 : 5;
      const [topLat, leftLon] = worldToLatLon(latLonToWorld(vp.lat, vp.lon, vp.zoom)[0] - W / 2, latLonToWorld(vp.lat, vp.lon, vp.zoom)[1] - H / 2, vp.zoom);
      const [botLat, rightLon] = worldToLatLon(latLonToWorld(vp.lat, vp.lon, vp.zoom)[0] + W / 2, latLonToWorld(vp.lat, vp.lon, vp.zoom)[1] + H / 2, vp.zoom);

      let grid = "";
      for (let la = Math.floor(botLat / stepDeg) * stepDeg; la <= maxSafe(topLat); la += stepDeg) {
        const [, y] = project(la, vp.lon);
        grid += `<line x1="0" y1="${y.toFixed(1)}" x2="${W}" y2="${y.toFixed(1)}" stroke="#dce7f5" stroke-width="0.8"/>`;
      }
      for (let lo = Math.floor(leftLon / stepDeg) * stepDeg; lo <= rightLon; lo += stepDeg) {
        const [x] = project(vp.lat, lo);
        grid += `<line x1="${x.toFixed(1)}" y1="0" x2="${x.toFixed(1)}" y2="${H}" stroke="#dce7f5" stroke-width="0.8"/>`;
      }

      const hwSvg = MAJOR_HIGHWAYS.map((hw) => {
        const pts = hw.pts.map(([la, lo]) => project(la, lo).map((n) => n.toFixed(1)).join(",")).join(" ");
        return `<polyline points="${pts}" fill="none" stroke="${hw.color}" stroke-width="${hw.name.includes("Expressway") ? 2.4 : 1.5}" stroke-linecap="round" stroke-linejoin="round" opacity="${hw.name.includes("Expressway") ? 0.85 : 0.45}"/>`;
      }).join("");

      const cityLabels = REFERENCE_CITIES.filter((c) => !c.minZoom || vp.zoom >= c.minZoom)
        .filter((c) => !locations.some((l) => l.location.toLowerCase().includes(c.name.toLowerCase())))
        .map((c) => {
          const [x, y] = project(c.lat, c.lon);
          if (x < -40 || x > W + 40 || y < -20 || y > H + 20) return "";
          return `<circle cx="${x.toFixed(1)}" cy="${y.toFixed(1)}" r="2.5" fill="#94a3b8"/>
                  <text x="${(x + 6).toFixed(1)}" y="${(y + 3.5).toFixed(1)}" fill="#64748b" font-size="10.5" font-weight="500">${esc(c.name)}</text>`;
        }).join("");

      const [seaX, seaY] = project(18.1, 70.5);
      const [bobX, bobY] = project(16.0, 86.0);
      baseSvg = `
        <rect width="${W}" height="${H}" fill="#cfe4fa"/>
        ${grid}
        <polygon points="${indiaPts}" fill="#f8faf5" stroke="#93b4d8" stroke-width="1.6"/>
        <polygon points="${slPts}" fill="#eef3ea" stroke="#93b4d8" stroke-width="1.2"/>
        ${hwSvg}
        ${cityLabels}
        <text x="${seaX.toFixed(1)}" y="${seaY.toFixed(1)}" fill="#5c88b8" font-size="12" font-style="italic" opacity="0.8">Arabian Sea</text>
        <text x="${bobX.toFixed(1)}" y="${bobY.toFixed(1)}" fill="#5c88b8" font-size="12" font-style="italic" opacity="0.8">Bay of Bengal</text>
      `;
    }

    // Recent event chronological track
    let trackSvg = "";
    if (showTrack && events.length >= 2) {
      const dated = events.filter((e) => e.timestamp_utc && e.lat != null && e.lon != null);
      const pts = dated.slice(-16).map((e) => project(e.lat, e.lon).map((n) => n.toFixed(1)).join(",")).join(" ");
      if (pts) {
        trackSvg = `<polyline points="${pts}" fill="none" stroke="#2563eb" stroke-width="2" stroke-dasharray="4 4" opacity="0.65"/>`;
      }
    }

    // Impossible travel conflict arc (Pune <-> Nhava Sheva)
    let conflictSvg = "";
    if (conflicts.length > 0) {
      const [x1, y1] = project(18.5308, 73.8475);
      const [x2, y2] = project(18.9499, 72.9512);
      const distPx = Math.hypot(x2 - x1, y2 - y1);
      const qx = (x1 + x2) / 2;
      const qy = Math.min(y1, y2) - Math.max(24, Math.min(72, distPx * 0.28));
      conflictSvg = `
        <path d="M ${x1.toFixed(1)} ${y1.toFixed(1)} Q ${qx.toFixed(1)} ${qy.toFixed(1)} ${x2.toFixed(1)} ${y2.toFixed(1)}" fill="none" stroke="#dc2626" stroke-width="2.6" stroke-dasharray="7 5"/>
        ${distPx > 60 ? `<rect x="${(qx - 76).toFixed(1)}" y="${(qy - 12).toFixed(1)}" width="152" height="22" rx="11" fill="#b91c1c" stroke="#ffffff" stroke-width="1.5"/>
        <text x="${qx.toFixed(1)}" y="${(qy + 2.5).toFixed(1)}" text-anchor="middle" fill="#ffffff" font-size="10.5" font-weight="700">104.7 km in 22 min (!)</text>` : ""}
      `;
    }

    // Interactive Case Pins
    const pinsSvg = locations.map((loc) => {
      const [x, y] = project(loc.lat, loc.lon);
      if (x < -50 || x > W + 50 || y < -50 || y > H + 50) return "";
      const isConflict = /pune|nhava sheva|jnpt/i.test(loc.location);
      const hasMedia = (loc.records || []).some((r) => ["Image", "Voice Note", "Document", "Video"].includes(r.source_type));
      const isSel = selectedLoc === loc.location;
      const fill = isConflict ? "#dc2626" : hasMedia ? "#7c3aed" : "#2563eb";
      const r = isSel ? 15 : Math.min(14, 9 + Math.sqrt(loc.count) * 1.4);
      const showLbl = vp.zoom >= 7.5 || isSel || isConflict || locations.length <= 6;
      return `
        <g class="gmap-pin" data-loc="${esc(loc.location)}" style="cursor:pointer;">
          ${isConflict && !vp.paused ? `<circle cx="${x.toFixed(1)}" cy="${y.toFixed(1)}" r="${r + 4}" fill="none" stroke="#dc2626" stroke-width="2"><animate attributeName="r" values="${r + 2};${r + 18};${r + 2}" dur="2.2s" repeatCount="indefinite"/><animate attributeName="opacity" values="0.7;0.05;0.7" dur="2.2s" repeatCount="indefinite"/></circle>` : ""}
          ${isSel ? `<circle cx="${x.toFixed(1)}" cy="${y.toFixed(1)}" r="${r + 5}" fill="${fill}" opacity="0.22"/>` : ""}
          <circle cx="${x.toFixed(1)}" cy="${y.toFixed(1)}" r="${r}" fill="${fill}" stroke="#ffffff" stroke-width="${isSel ? 3 : 2}"/>
          <text x="${x.toFixed(1)}" y="${(y + 3.8).toFixed(1)}" text-anchor="middle" fill="#ffffff" font-size="${r > 12 ? 10.5 : 9.5}" font-weight="700">${loc.count}</text>
          ${showLbl ? `<rect x="${(x - (loc.location.length * 3.5 + 8)).toFixed(1)}" y="${(y + r + 4).toFixed(1)}" width="${(loc.location.length * 7 + 16).toFixed(1)}" height="18" rx="9" fill="${isSel ? "#0c1f42" : "rgba(255,255,255,0.92)"}" stroke="${isSel ? "#0c1f42" : "#cbd5e1"}" stroke-width="1"/>
          <text x="${x.toFixed(1)}" y="${(y + r + 16.5).toFixed(1)}" text-anchor="middle" fill="${isSel ? "#ffffff" : "#0b1e40"}" font-size="10.2" font-weight="600">${esc(loc.location)}</text>` : ""}
        </g>
      `;
    }).join("");

    svg.innerHTML = `${baseSvg}${trackSvg}${conflictSvg}${pinsSvg}`;

    svg.querySelectorAll(".gmap-pin").forEach((pin) => {
      pin.addEventListener("click", (e) => {
        e.stopPropagation();
        const locName = pin.dataset.loc;
        onSelectLocation?.(locName);
      });
      pin.addEventListener("mouseenter", (e) => {
        const loc = locations.find((l) => l.location === pin.dataset.loc);
        if (!loc) return;
        const srcTypes = [...new Set((loc.records || []).map((r) => r.source_type))].join(", ");
        tooltip.innerHTML = `<strong>${esc(loc.location)}</strong><br/><span>${loc.count} event(s) · ${esc(srcTypes)}</span><br/><span class="mono" style="opacity:0.75">${loc.lat.toFixed(4)}°N, ${loc.lon.toFixed(4)}°E</span>`;
        tooltip.classList.remove("hidden");
      });
      pin.addEventListener("mousemove", (e) => {
        const rect = root.getBoundingClientRect();
        tooltip.style.left = `${Math.min(W - 210, e.clientX - rect.left + 14)}px`;
        tooltip.style.top = `${Math.max(10, e.clientY - rect.top - 12)}px`;
      });
      pin.addEventListener("mouseleave", () => tooltip.classList.add("hidden"));
    });
  }

  function maxSafe(v) { return Math.min(84, v); }

  // Drag-to-pan (Google Maps feel)
  let dragging = false, moved = false, startX = 0, startY = 0, startWX = 0, startWY = 0;
  root.addEventListener("pointerdown", (e) => {
    if (e.target.closest("button") || e.target.closest(".gmap-pin")) return;
    dragging = true;
    moved = false;
    startX = e.clientX;
    startY = e.clientY;
    [startWX, startWY] = latLonToWorld(vp.lat, vp.lon, vp.zoom);
    root.classList.add("dragging");
    root.setPointerCapture?.(e.pointerId);
  });
  root.addEventListener("pointermove", (e) => {
    const rect = root.getBoundingClientRect();
    const [cx, cy] = latLonToWorld(vp.lat, vp.lon, vp.zoom);
    const [hovLat, hovLon] = worldToLatLon(cx + (e.clientX - rect.left - W / 2), cy + (e.clientY - rect.top - H / 2), vp.zoom);
    coordsEl.textContent = `${hovLat.toFixed(4)}°N, ${hovLon.toFixed(4)}°E · z${vp.zoom.toFixed(1)}`;
    if (!dragging) return;
    const dx = e.clientX - startX;
    const dy = e.clientY - startY;
    if (Math.hypot(dx, dy) > 3) moved = true;
    const [nLat, nLon] = worldToLatLon(startWX - dx, startWY - dy, vp.zoom);
    vp.lat = Math.max(-60, Math.min(70, nLat));
    vp.lon = Math.max(-180, Math.min(180, nLon));
    render();
  });
  const endDrag = () => {
    if (!dragging) return;
    dragging = false;
    root.classList.remove("dragging");
    if (moved) onViewChange?.(vp);
  };
  root.addEventListener("pointerup", endDrag);
  root.addEventListener("pointercancel", endDrag);

  // Smooth mouse-wheel / trackpad pinch zoom toward cursor
  root.addEventListener("wheel", (e) => {
    e.preventDefault();
    const delta = e.deltaY < 0 ? 0.55 : -0.55;
    const newZ = clampZoom(+(vp.zoom + delta).toFixed(2));
    if (newZ === vp.zoom) return;
    const rect = root.getBoundingClientRect();
    const mx = e.clientX - rect.left - W / 2;
    const my = e.clientY - rect.top - H / 2;
    const [cx, cy] = latLonToWorld(vp.lat, vp.lon, vp.zoom);
    const [anchorLat, anchorLon] = worldToLatLon(cx + mx, cy + my, vp.zoom);
    vp.zoom = newZ;
    const [ax, ay] = latLonToWorld(anchorLat, anchorLon, vp.zoom);
    const [nLat, nLon] = worldToLatLon(ax - mx, ay - my, vp.zoom);
    vp.lat = nLat;
    vp.lon = nLon;
    render();
    onViewChange?.(vp);
  }, { passive: false });

  // Double-click to zoom in
  root.addEventListener("dblclick", (e) => {
    if (e.target.closest("button")) return;
    const rect = root.getBoundingClientRect();
    const [cx, cy] = latLonToWorld(vp.lat, vp.lon, vp.zoom);
    const [lat, lon] = worldToLatLon(cx + (e.clientX - rect.left - W / 2), cy + (e.clientY - rect.top - H / 2), vp.zoom);
    vp.lat = lat;
    vp.lon = lon;
    vp.zoom = clampZoom(vp.zoom + 1.2);
    render();
    onViewChange?.(vp);
  });

  // Wire buttons
  root.querySelectorAll("[data-layer]").forEach((btn) =>
    btn.addEventListener("click", () => {
      vp.layer = btn.dataset.layer;
      root.querySelectorAll("[data-layer]").forEach((b) => b.classList.toggle("active", b === btn));
      render();
      onViewChange?.(vp);
    })
  );
  root.querySelectorAll("[data-preset]").forEach((btn) =>
    btn.addEventListener("click", () => {
      if (btn.dataset.preset === "corridor") {
        vp.lat = 18.88; vp.lon = 73.32; vp.zoom = 9.2;
      } else if (btn.dataset.preset === "india") {
        vp.lat = 21.6; vp.lon = 79.0; vp.zoom = 4.6;
      } else {
        fitBounds(locations.map((l) => [l.lat, l.lon]));
      }
      render();
      onViewChange?.(vp);
    })
  );
  root.querySelectorAll("[data-act]").forEach((btn) =>
    btn.addEventListener("click", () => {
      if (btn.dataset.act === "zoomin") vp.zoom = clampZoom(vp.zoom + 0.8);
      if (btn.dataset.act === "zoomout") vp.zoom = clampZoom(vp.zoom - 0.8);
      if (btn.dataset.act === "reset") { vp.lat = 18.88; vp.lon = 73.32; vp.zoom = 9.2; }
      render();
      onViewChange?.(vp);
    })
  );

  render();
  return { render, vp };
}
