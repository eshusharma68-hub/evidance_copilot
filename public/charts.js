// Interactive offline SVG visualizations: Bar Chart, Link Analysis Graph, Dark Orbital India Globe

const escapeAttr = (v) =>
  String(v ?? "")
    .replace(/&/g, "&amp;")
    .replace(/</g, "&lt;")
    .replace(/>/g, "&gt;")
    .replace(/"/g, "&quot;");

export function renderStackedBarChart(container, data) {
  if (!data || !data.length) {
    container.innerHTML = `<div class="loading-state">No dated records to chart yet.</div>`;
    return;
  }

  const series = [
    { key: "Messages", label: "Messages", color: "#2966e3" },
    { key: "SMS / Tower", label: "SMS / Tower", color: "#60a5fa" },
    { key: "Ledger", label: "Ledger", color: "#10b981" },
    { key: "Email", label: "Email", color: "#f59e0b" },
    { key: "Media", label: "Media (IMG/AUD/PDF)", color: "#7c3aed" },
  ];

  const activeSeries = series.filter((s) => s.key !== "Media" || data.some((d) => (d.Media || 0) > 0));
  const width = 740;
  const height = 224;
  const padL = 32;
  const padR = 16;
  const padT = 26;
  const padB = 30;
  const chartW = width - padL - padR;
  const chartH = height - padT - padB;

  const totals = data.map((d) => activeSeries.reduce((acc, s) => acc + (d[s.key] || 0), 0));
  const maxVal = Math.max(4, ...totals);

  const bandW = chartW / data.length;
  const barW = Math.min(52, bandW * 0.6);

  let gridSvg = "";
  for (let i = 0; i <= 4; i++) {
    const val = (maxVal / 4) * i;
    const y = padT + chartH - (val / maxVal) * chartH;
    gridSvg += `<line x1="${padL}" y1="${y}" x2="${width - padR}" y2="${y}" stroke="#e2ecfb" stroke-dasharray="${i === 0 ? "0" : "3 3"}" />`;
  }

  let barsSvg = "";
  data.forEach((d, idx) => {
    const total = totals[idx];
    const cx = padL + bandW * idx + bandW / 2;
    const x = cx - barW / 2;
    let yCursor = padT + chartH;
    const nonZeroKeys = activeSeries.filter((s) => (d[s.key] || 0) > 0);
    nonZeroKeys.forEach((s, si) => {
      const val = d[s.key] || 0;
      const h = (val / maxVal) * chartH;
      yCursor -= h;
      const r = si === nonZeroKeys.length - 1 ? 5 : 0;
      barsSvg += `<rect x="${x}" y="${yCursor}" width="${barW}" height="${Math.max(2, h)}" rx="${r}" fill="${s.color}" />`;
    });
    // Crisp count above bar matching Overview screenshot
    barsSvg += `<text x="${cx}" y="${Math.max(14, yCursor - 7)}" text-anchor="middle" fill="#0b1e40" font-size="12" font-weight="700">${total}</text>`;
    barsSvg += `<rect class="chart-col-hit" data-idx="${idx}" x="${padL + bandW * idx}" y="${padT}" width="${bandW}" height="${chartH}" fill="transparent" style="cursor:pointer;" />`;
    barsSvg += `<text x="${cx}" y="${height - 8}" text-anchor="middle" fill="#4e6690" font-size="11.5" font-weight="500">${escapeAttr(d.label.split(" ")[0])}</text>`;
  });

  const legendHtml = `
    <div class="chart-legend">
      ${activeSeries
        .map((s) => `<span><span class="legend-dot" style="background:${s.color}"></span>${s.label}</span>`)
        .join("")}
    </div>
  `;

  container.innerHTML = `
    <svg viewBox="0 0 ${width} ${height}" style="width:100%;height:auto;display:block;" role="img" aria-label="Records by month distribution bar chart">
      ${gridSvg}
      ${barsSvg}
    </svg>
    ${legendHtml}
    <div class="chart-tooltip hidden"></div>
  `;

  const tooltip = container.querySelector(".chart-tooltip");
  container.querySelectorAll(".chart-col-hit").forEach((el) => {
    el.addEventListener("mouseenter", () => {
      const idx = Number(el.dataset.idx);
      const d = data[idx];
      const total = totals[idx];
      tooltip.innerHTML = `
        <div style="font-weight:700;margin-bottom:4px;">${escapeAttr(d.label)} <span style="opacity:.7;font-weight:400">(${total} records)</span></div>
        ${activeSeries
          .map((s) => `<div style="display:flex;justify-content:space-between;gap:16px;font-size:11px"><span><span style="display:inline-block;width:7px;height:7px;border-radius:2px;background:${s.color};margin-right:5px"></span>${s.label}</span><span class="mono">${d[s.key] || 0}</span></div>`)
          .join("")}
      `;
      tooltip.classList.remove("hidden");
    });
    el.addEventListener("mousemove", (ev) => {
      const rect = container.getBoundingClientRect();
      let left = ev.clientX - rect.left + 14;
      if (left + 190 > rect.width) left = ev.clientX - rect.left - 190;
      tooltip.style.left = `${Math.max(8, left)}px`;
      tooltip.style.top = `${Math.max(4, ev.clientY - rect.top - 10)}px`;
    });
    el.addEventListener("mouseleave", () => tooltip.classList.add("hidden"));
  });
}

export function renderLinkGraph(container, entities, edges, onSelectEntity, selectedId, typeFilter = "All") {
  const width = 860;
  const height = 470;
  if (!entities.length) {
    container.innerHTML = `<div class="loading-state">No entities extracted for this case yet.</div>`;
    return;
  }

  const visibleEnts = typeFilter === "All" ? entities : entities.filter((e) => e.entity_type === typeFilter);
  const visSet = new Set(visibleEnts.map((e) => e.id));
  const visibleEdges = edges.filter((ed) => visSet.has(ed.source_id) && visSet.has(ed.target_id));

  const presets = {
    "ENT-ROHAN": [355, 210],
    "ENT-VIKRAM": [535, 165],
    "ENT-MEERA": [195, 128],
    "ENT-SAMEER": [695, 225],
    "ENT-BLUEFILE": [475, 315],
    "ENT-SIM": [195, 285],
    "ENT-PUNE": [95, 375],
    "ENT-JNPT": [285, 390],
    "ENT-TXN": [355, 76],
    "ENT-DELTA": [650, 368],
    "ENT-MITHAI": [625, 86],
  };

  const colorByType = {
    Person: "#2966e3",
    Phrase: "#d97706",
    Location: "#059669",
    Device: "#dc2626",
    Account: "#0284c7",
    Media: "#7c3aed",
  };

  const pos = {};
  const dynamicNodes = visibleEnts.filter((e) => !presets[e.id]);
  visibleEnts.forEach((ent) => {
    if (presets[ent.id]) pos[ent.id] = presets[ent.id];
  });
  dynamicNodes.forEach((ent, i) => {
    const count = Math.max(1, dynamicNodes.length);
    const ang = -Math.PI / 2 + (i / count) * Math.PI * 2;
    const rx = count > 8 ? 375 : 350;
    const ry = count > 8 ? 196 : 185;
    pos[ent.id] = [Math.round(width / 2 + Math.cos(ang) * rx), Math.round(height / 2 + Math.sin(ang) * ry)];
  });

  const neighborIds = new Set();
  if (selectedId && visSet.has(selectedId)) {
    neighborIds.add(selectedId);
    visibleEdges.forEach((ed) => {
      if (ed.source_id === selectedId) neighborIds.add(ed.target_id);
      if (ed.target_id === selectedId) neighborIds.add(ed.source_id);
    });
  }

  const edgeSvg = visibleEdges
    .map((edg) => {
      const a = pos[edg.source_id];
      const b = pos[edg.target_id];
      if (!a || !b) return "";
      const isConflict = String(edg.relation).toUpperCase().includes("CONFLICT");
      const touchesSel = !selectedId || !visSet.has(selectedId) || edg.source_id === selectedId || edg.target_id === selectedId;
      const mx = (a[0] + b[0]) / 2;
      const my = (a[1] + b[1]) / 2;
      const stroke = isConflict ? "#dc2626" : touchesSel ? "#60a5fa" : "#cbd5e1";
      const dash = isConflict ? "5 4" : "";
      const lbl = escapeAttr(String(edg.relation).slice(0, 18));
      const boxW = Math.max(54, lbl.length * 6.2 + 12);
      return `
        <g opacity="${touchesSel ? 1 : 0.3}">
          <line x1="${a[0]}" y1="${a[1]}" x2="${b[0]}" y2="${b[1]}" stroke="${stroke}" stroke-width="${Math.max(1.4, Math.min(3.5, edg.weight * 0.72))}" stroke-dasharray="${dash}" />
          ${touchesSel ? `<rect x="${mx - boxW / 2}" y="${my - 8.5}" width="${boxW}" height="16" rx="4" fill="#ffffff" stroke="${isConflict ? "#fecaca" : "#bfdbfe"}" />
          <text x="${mx}" y="${my + 3}" text-anchor="middle" fill="${isConflict ? "#b91c1c" : "#1e3a5f"}" font-size="9.2" font-family="ui-monospace,monospace">${lbl}</text>` : ""}
        </g>
      `;
    })
    .join("");

  const nodeSvg = visibleEnts
    .map((ent) => {
      const [x, y] = pos[ent.id];
      const col = colorByType[ent.entity_type] || "#2966e3";
      const isSel = selectedId === ent.id;
      const isDim = selectedId && visSet.has(selectedId) && !neighborIds.has(ent.id);
      const deg = ent.degree || 0;
      const r = Math.min(24, 17 + Math.min(7, deg));
      return `
        <g class="graph-node" data-id="${escapeAttr(ent.id)}" opacity="${isDim ? 0.28 : 1}" style="cursor:pointer;">
          ${isSel ? `<circle cx="${x}" cy="${y}" r="${r + 8}" fill="${col}" opacity="0.12" stroke="${col}" stroke-width="1.8" stroke-dasharray="4 3" />` : ""}
          <circle cx="${x}" cy="${y}" r="${r}" fill="#ffffff" stroke="${col}" stroke-width="${isSel ? 3 : 2.2}" />
          <text x="${x}" y="${y + 3.5}" text-anchor="middle" fill="${col}" font-size="9.2" font-weight="700" font-family="ui-monospace,monospace">${escapeAttr(ent.entity_type.slice(0, 3).toUpperCase())}</text>
          ${deg > 0 ? `<circle cx="${x + r - 3}" cy="${y - r + 3}" r="8" fill="${col}" />
          <text x="${x + r - 3}" y="${y - r + 6}" text-anchor="middle" fill="#ffffff" font-size="8.5" font-weight="700" font-family="ui-monospace,monospace">${deg}</text>` : ""}
          <text x="${x}" y="${y + r + 14}" text-anchor="middle" fill="#0b1e40" font-size="11" font-weight="600">${escapeAttr(ent.label.slice(0, 26))}</text>
        </g>
      `;
    })
    .join("");

  container.innerHTML = `
    <svg viewBox="0 0 ${width} ${height}" style="width:100%;height:auto;display:block;background:#f8fbff;border-radius:10px;border:1px solid #bfdbfe;" role="img" aria-label="Entity relationship link analysis graph">
      <defs>
        <pattern id="netgrid" width="32" height="32" patternUnits="userSpaceOnUse">
          <path d="M 32 0 L 0 0 0 32" fill="none" stroke="#dbeafe" stroke-width="0.9"/>
        </pattern>
      </defs>
      <rect width="${width}" height="${height}" fill="url(#netgrid)" />
      ${edgeSvg}
      ${nodeSvg}
    </svg>
    <div class="chart-legend">
      ${Object.entries(colorByType)
        .map(([k, v]) => `<span><span class="legend-dot" style="background:${v};border-radius:99px"></span>${k}</span>`)
        .join("")}
      <span><span class="legend-dot" style="background:#dc2626;height:2px;vertical-align:middle"></span>Conflict Edge</span>
    </div>
  `;

  container.querySelectorAll(".graph-node").forEach((node) => {
    node.addEventListener("click", () => onSelectEntity(node.dataset.id));
  });
}

// Offline schematic India outline polygon (lat, lon) for authentic globe silhouette
const INDIA_POLY = [
  [35.5, 76.2], [33.0, 79.0], [30.2, 81.0], [28.0, 88.2], [27.5, 92.5], [27.9, 96.8],
  [25.6, 95.1], [23.8, 93.2], [22.0, 92.6], [24.2, 89.2], [22.2, 88.8], [20.5, 86.7],
  [17.7, 83.3], [15.5, 80.2], [13.1, 80.3], [10.3, 79.9], [8.1, 77.5], [9.9, 76.3],
  [12.9, 74.8], [15.4, 73.8], [19.0, 72.8], [21.2, 72.7], [22.3, 69.1], [23.6, 68.5],
  [24.6, 70.9], [27.0, 69.8], [29.8, 73.8], [32.3, 74.5], [34.2, 73.8],
];

export function renderGeoMap(
  container,
  locations,
  conflicts,
  onSelectLocation,
  selectedLoc = "",
  showTrack = false,
  events = [],
  opts = {}
) {
  const mode = opts.mode || "india"; // 'india' | 'corridor'
  const zoom = opts.zoom || 1;
  const paused = Boolean(opts.paused);
  const width = 760;
  const height = 430;
  const cx = width / 2;
  const cy = height / 2;

  let svgBody = "";

  if (mode === "corridor") {
    const lonMin = 72.65, lonMax = 74.12, latMin = 18.42, latMax = 19.34;
    const project = (lat, lon) => [
      54 + ((lon - lonMin) / (lonMax - lonMin)) * (width - 108),
      height - 46 - ((lat - latMin) / (latMax - latMin)) * (height - 92),
    ];
    const coastPts = [
      [19.35, 72.78], [19.22, 72.79], [19.07, 72.82], [18.95, 72.83],
      [18.92, 72.92], [18.78, 72.88], [18.64, 72.86], [18.48, 72.89], [18.40, 72.92],
    ];
    const seaPoly = [[0, 0], ...coastPts.map(([la, lo]) => project(la, lo)), [0, height]]
      .map(([x, y]) => `${x.toFixed(1)},${y.toFixed(1)}`).join(" ");
    const hwPts = [
      [19.076, 72.877], [19.033, 73.030], [18.989, 73.118],
      [18.755, 73.406], [18.591, 73.739], [18.520, 73.857],
    ].map(([la, lo]) => project(la, lo).map((n) => n.toFixed(1)).join(",")).join(" ");

    let trackSvg = "";
    if (showTrack && events.length >= 2) {
      const pts = events.filter((e) => e.timestamp_utc && e.lat != null && e.lon != null)
        .slice(-14).map((e) => project(e.lat, e.lon).map((n) => n.toFixed(1)).join(",")).join(" ");
      if (pts) trackSvg = `<polyline points="${pts}" fill="none" stroke="#60a5fa" stroke-width="1.8" stroke-dasharray="3 3" opacity="0.65"/>`;
    }

    let conflictSvg = "";
    if (conflicts.length > 0) {
      const [x1, y1] = project(18.5308, 73.8475);
      const [x2, y2] = project(18.9499, 72.9512);
      const qx = (x1 + x2) / 2, qy = Math.min(y1, y2) - 52;
      conflictSvg = `
        <path d="M ${x1} ${y1} Q ${qx} ${qy} ${x2} ${y2}" fill="none" stroke="#f87171" stroke-width="2.5" stroke-dasharray="7 5" />
        <rect x="${qx - 76}" y="${qy + 2}" width="152" height="22" rx="4" fill="#3a1218" stroke="#f87171" />
        <text x="${qx}" y="${qy + 16}" text-anchor="middle" fill="#fecaca" font-size="10.5" font-family="ui-monospace,monospace">104.7 km in 22 min (!)</text>
      `;
    }

    const pinsSvg = locations
      .filter((l) => l.lat >= 18.2 && l.lat <= 19.6 && l.lon >= 72.4 && l.lon <= 74.3)
      .map((loc) => {
        const [x, y] = project(loc.lat, loc.lon);
        const isConflict = /pune|nhava sheva|jnpt/i.test(loc.location);
        const isSel = selectedLoc === loc.location;
        const r = Math.min(20, 7 + Math.sqrt(loc.count) * 3.1);
        const col = isConflict ? "#f87171" : "#3b82f6";
        const dy = /vashi|navi mumbai/i.test(loc.location) ? -r - 7 : r + 14;
        return `
          <g class="geo-pin" data-loc="${escapeAttr(loc.location)}" style="cursor:pointer;">
            <circle cx="${x}" cy="${y}" r="${r + (isSel ? 8 : 4)}" fill="${col}" opacity="${isSel ? 0.3 : 0.14}" />
            <circle cx="${x}" cy="${y}" r="${r}" fill="#0c1f42" stroke="${col}" stroke-width="${isSel ? 3 : 2}" />
            <text x="${x}" y="${y + 3.5}" text-anchor="middle" fill="#fff" font-size="10" font-weight="700">${loc.count}</text>
            <text x="${x}" y="${y + dy}" text-anchor="middle" fill="${isSel ? "#ffffff" : "#cbd5e1"}" font-size="11" font-weight="${isSel ? 700 : 500}">${escapeAttr(loc.location)}</text>
          </g>`;
      }).join("");

    svgBody = `
      <polygon points="${seaPoly}" fill="rgba(29, 78, 216, 0.2)" stroke="rgba(96, 165, 250, 0.32)" stroke-width="1.5" />
      <text x="48" y="360" fill="rgba(147, 197, 253, 0.6)" font-size="11" font-style="italic">Arabian Sea</text>
      <polyline points="${hwPts}" fill="none" stroke="rgba(148,163,184,0.28)" stroke-width="2" stroke-dasharray="3 3" />
      <text x="470" y="300" fill="#94a3b8" font-size="9.5" font-family="ui-monospace,monospace" transform="rotate(24 470 300)">Mumbai–Pune Expressway</text>
      ${trackSvg}${conflictSvg}${pinsSvg}
    `;
  } else {
    // Dark orbital Earth / India Globe View matching screenshot #2
    const R = 192 * Math.min(1.45, Math.max(0.85, zoom));
    const lat0 = 20.5 * Math.PI / 180;
    const lon0 = 78.5 * Math.PI / 180;
    const ortho = (latDeg, lonDeg) => {
      const la = latDeg * Math.PI / 180;
      const lo = lonDeg * Math.PI / 180;
      const x = cx + R * Math.cos(la) * Math.sin(lo - lon0);
      const y = cy - R * (Math.cos(lat0) * Math.sin(la) - Math.sin(lat0) * Math.cos(la) * Math.cos(lo - lon0));
      return [x, y];
    };

    // Subtle longitude/latitude graticule lines across globe
    let grat = "";
    for (let lo = 30; lo <= 130; lo += 20) {
      const pts = [];
      for (let la = -30; la <= 60; la += 6) pts.push(ortho(la, lo).map((n) => n.toFixed(1)).join(","));
      grat += `<polyline points="${pts.join(" ")}" fill="none" stroke="rgba(96,165,250,0.12)" stroke-width="0.9"/>`;
    }
    for (let la = -20; la <= 55; la += 15) {
      const pts = [];
      for (let lo = 25; lo <= 135; lo += 6) pts.push(ortho(la, lo).map((n) => n.toFixed(1)).join(","));
      grat += `<polyline points="${pts.join(" ")}" fill="none" stroke="rgba(96,165,250,0.12)" stroke-width="0.9"/>`;
    }

    // Surrounding schematic landmasses for realistic Earth feel
    const eurasia = [[42,40],[48,60],[52,95],[40,120],[22,115],[12,102],[22,88],[24,68],[22,52],[31,35]]
      .map(([la,lo]) => ortho(la,lo).map((n)=>n.toFixed(1)).join(",")).join(" ");
    const africa = [[30,32],[20,38],[5,42],[-15,38],[-22,28],[0,20],[18,22]]
      .map(([la,lo]) => ortho(la,lo).map((n)=>n.toFixed(1)).join(",")).join(" ");
    const indiaPts = INDIA_POLY.map(([la,lo]) => ortho(la,lo).map((n)=>n.toFixed(1)).join(",")).join(" ");

    // Demo national link arcs (Delhi, Kolkata, Bengaluru, Chennai -> Mumbai–Pune hub)
    const demoHubs = [[28.6139, 77.209], [22.5726, 88.3639], [12.9716, 77.5946], [13.0827, 80.2707]];
    const mhHub = ortho(18.95, 73.1);
    const arcsSvg = demoHubs.map(([la, lo]) => {
      const [hx, hy] = ortho(la, lo);
      return `<line x1="${mhHub[0]}" y1="${mhHub[1]}" x2="${hx}" y2="${hy}" stroke="#38bdf8" stroke-width="1.2" stroke-dasharray="3 3" opacity="0.55"/>
              <circle cx="${hx}" cy="${hy}" r="3.2" fill="#38bdf8" opacity="0.85"/>`;
    }).join("");

    // Group pins cleanly so Maharashtra cluster reads crisply
    const mhCount = locations.filter((l) => l.lat >= 18.2 && l.lat <= 19.6 && l.lon >= 72.4 && l.lon <= 74.3)
      .reduce((a, b) => a + b.count, 0);
    const outPins = locations.filter((l) => !(l.lat >= 18.2 && l.lat <= 19.6 && l.lon >= 72.4 && l.lon <= 74.3));

    const pulseAnim = paused ? "" : `<animate attributeName="r" values="18;32;18" dur="2.6s" repeatCount="indefinite"/><animate attributeName="opacity" values="0.6;0.08;0.6" dur="2.6s" repeatCount="indefinite"/>`;
    const pinsSvg = `
      <g class="geo-pin" data-loc="Nhava Sheva / JNPT" style="cursor:pointer;">
        <circle cx="${mhHub[0]}" cy="${mhHub[1]}" r="22" fill="none" stroke="#f87171" stroke-width="1.6">${pulseAnim}</circle>
        <circle cx="${mhHub[0]}" cy="${mhHub[1]}" r="13" fill="#0b1e40" stroke="#f87171" stroke-width="2.2"/>
        <text x="${mhHub[0]}" y="${mhHub[1] + 4}" text-anchor="middle" fill="#fff" font-size="10.5" font-weight="700">${mhCount || 1}</text>
        <text x="${mhHub[0]}" y="${mhHub[1] + 27}" text-anchor="middle" fill="#f8fafc" font-size="11" font-weight="600">Mumbai–Pune corridor</text>
      </g>
      ${outPins.map((loc) => {
        const [px, py] = ortho(loc.lat, loc.lon);
        return `<g class="geo-pin" data-loc="${escapeAttr(loc.location)}" style="cursor:pointer;">
          <circle cx="${px}" cy="${py}" r="8" fill="#0b1e40" stroke="#38bdf8" stroke-width="2"/>
          <text x="${px}" y="${py + 3}" text-anchor="middle" fill="#fff" font-size="8.5" font-weight="700">${loc.count}</text>
          <text x="${px}" y="${py - 11}" text-anchor="middle" fill="#e2e8f0" font-size="10">${escapeAttr(loc.location)}</text>
        </g>`;
      }).join("")}
    `;

    svgBody = `
      <defs>
        <clipPath id="globeClip"><circle cx="${cx}" cy="${cy}" r="${R}"/></clipPath>
        <radialGradient id="oceanGrad" cx="42%" cy="38%" r="68%">
          <stop offset="0%" stop-color="#1b437a"/>
          <stop offset="60%" stop-color="#0d2549"/>
          <stop offset="100%" stop-color="#071327"/>
        </radialGradient>
      </defs>
      <circle cx="${cx}" cy="${cy}" r="${R}" fill="url(#oceanGrad)" stroke="#2563eb" stroke-width="1.3" opacity="0.96"/>
      <g clip-path="url(#globeClip)">
        ${grat}
        <polygon points="${eurasia}" fill="#1a3357" stroke="#284c7e" stroke-width="0.8"/>
        <polygon points="${africa}" fill="#172e4f" stroke="#254675" stroke-width="0.8"/>
        <polygon points="${indiaPts}" fill="#2b5fa8" stroke="#93c5fd" stroke-width="1.5"/>
        ${arcsSvg}
      </g>
      ${pinsSvg}
    `;
  }

  container.innerHTML = `
    <svg viewBox="0 0 ${width} ${height}" style="width:100%;height:auto;display:block;" role="img" aria-label="Offline orbital geo intelligence globe">
      ${svgBody}
    </svg>
  `;

  container.querySelectorAll(".geo-pin").forEach((pin) => {
    pin.addEventListener("click", () => onSelectLocation(pin.dataset.loc));
  });
}
