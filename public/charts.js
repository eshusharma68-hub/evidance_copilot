// Interactive offline SVG visualizations: Stacked Bar Chart, Link Analysis Graph, Geo Corridor Map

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
    { key: "Messages", label: "Messages", color: "#3b82f6" },
    { key: "SMS / Tower", label: "SMS / Tower", color: "#64748b" },
    { key: "Ledger", label: "Ledger", color: "#34d399" },
    { key: "Email", label: "Email", color: "#fbbf24" },
    { key: "Media", label: "Image / Audio / PDF", color: "#a78bfa" },
  ];

  const activeSeries = series.filter((s) => s.key !== "Media" || data.some((d) => (d.Media || 0) > 0));

  const width = 760;
  const height = 228;
  const padL = 38;
  const padR = 16;
  const padT = 14;
  const padB = 28;
  const chartW = width - padL - padR;
  const chartH = height - padT - padB;

  const totals = data.map((d) => activeSeries.reduce((acc, s) => acc + (d[s.key] || 0), 0));
  const rawMax = Math.max(4, ...totals);
  const maxVal = Math.ceil(rawMax / 4) * 4;
  const steps = 4;

  const bandW = chartW / data.length;
  const barW = Math.min(82, bandW * 0.68);

  let gridSvg = "";
  for (let i = 0; i <= steps; i++) {
    const val = (maxVal / steps) * i;
    const y = padT + chartH - (val / maxVal) * chartH;
    gridSvg += `<line x1="${padL}" y1="${y}" x2="${width - padR}" y2="${y}" stroke="rgba(148,163,184,0.12)" stroke-dasharray="${i === 0 ? "0" : "3 3"}" />`;
    gridSvg += `<text x="${padL - 8}" y="${y + 4}" text-anchor="end" fill="#64748b" font-size="11" font-family="ui-monospace,monospace">${Math.round(val)}</text>`;
  }

  let barsSvg = "";
  data.forEach((d, idx) => {
    const cx = padL + bandW * idx + bandW / 2;
    const x = cx - barW / 2;
    let yCursor = padT + chartH;
    const nonZeroKeys = activeSeries.filter((s) => (d[s.key] || 0) > 0);
    nonZeroKeys.forEach((s, si) => {
      const val = d[s.key] || 0;
      const h = (val / maxVal) * chartH;
      yCursor -= h;
      const isTop = si === nonZeroKeys.length - 1;
      const r = isTop ? 3 : 0;
      barsSvg += `<rect x="${x}" y="${yCursor}" width="${barW}" height="${Math.max(1, h)}" rx="${r}" fill="${s.color}" opacity="0.95" />`;
    });
    barsSvg += `<rect class="chart-col-hit" data-idx="${idx}" x="${padL + bandW * idx}" y="${padT}" width="${bandW}" height="${chartH}" fill="transparent" style="cursor:pointer;" />`;
    barsSvg += `<text x="${cx}" y="${height - 8}" text-anchor="middle" fill="#64748b" font-size="11" font-family="ui-monospace,monospace">${escapeAttr(d.label)}</text>`;
  });

  const legendHtml = `
    <div class="chart-legend">
      ${activeSeries
        .slice()
        .reverse()
        .map((s) => `<span><span class="legend-dot" style="background:${s.color}"></span><span style="color:${s.color}">${s.label}</span></span>`)
        .join("")}
    </div>
  `;

  container.innerHTML = `
    <svg viewBox="0 0 ${width} ${height}" style="width:100%;height:auto;display:block;" role="img" aria-label="Multi-source record distribution bar chart">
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
      const total = activeSeries.reduce((a, s) => a + (d[s.key] || 0), 0);
      tooltip.innerHTML = `
        <div style="font-weight:600;margin-bottom:4px;color:#f1f5f9">${escapeAttr(d.label)} <span style="color:#64748b;font-weight:400">(${total} records)</span></div>
        ${activeSeries
          .map((s) => `<div style="display:flex;justify-content:space-between;gap:14px;font-size:11px"><span style="color:${s.color}">${s.label}</span><span class="mono">${d[s.key] || 0}</span></div>`)
          .join("")}
      `;
      tooltip.classList.remove("hidden");
    });
    el.addEventListener("mousemove", (ev) => {
      const rect = container.getBoundingClientRect();
      let left = ev.clientX - rect.left + 14;
      if (left + 185 > rect.width) left = ev.clientX - rect.left - 185;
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
    Person: "#3b82f6",
    Phrase: "#fbbf24",
    Location: "#34d399",
    Device: "#f87171",
    Account: "#60a5fa",
    Media: "#a78bfa",
  };

  // Place dynamically imported Media nodes neatly around the top/right perimeter
  const pos = {};
  const dynamicNodes = visibleEnts.filter((e) => !presets[e.id]);
  const dynSlots = [
    [775, 110], [790, 315], [755, 415], [470, 62], [115, 210], [450, 418],
    [130, 66], [260, 62], [585, 420], [790, 215],
  ];
  let dynIdx = 0;
  visibleEnts.forEach((ent) => {
    if (presets[ent.id]) {
      pos[ent.id] = presets[ent.id];
    } else if (dynIdx < dynSlots.length) {
      pos[ent.id] = dynSlots[dynIdx++];
    } else {
      const ang = (dynIdx++ / Math.max(1, dynamicNodes.length)) * Math.PI * 2;
      pos[ent.id] = [width / 2 + Math.cos(ang) * 310, height / 2 + Math.sin(ang) * 185];
    }
  });

  // Compute adjacency for hover/selection focus highlighting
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
      const stroke = isConflict ? "#f87171" : touchesSel ? "rgba(148,163,184,0.52)" : "rgba(148,163,184,0.14)";
      const dash = isConflict ? "5 4" : "";
      const lbl = escapeAttr(String(edg.relation).slice(0, 18));
      const boxW = Math.max(54, lbl.length * 6.2 + 12);
      return `
        <g opacity="${touchesSel ? 1 : 0.35}" class="graph-edge" data-src="${escapeAttr(edg.source_id)}" data-dst="${escapeAttr(edg.target_id)}">
          <line x1="${a[0]}" y1="${a[1]}" x2="${b[0]}" y2="${b[1]}" stroke="${stroke}" stroke-width="${Math.max(1.2, Math.min(3.5, edg.weight * 0.72))}" stroke-dasharray="${dash}" />
          ${touchesSel ? `<rect x="${mx - boxW / 2}" y="${my - 8.5}" width="${boxW}" height="16" rx="4" fill="#0d1424" stroke="${isConflict ? "#991b1b" : "#1e293b"}" />
          <text x="${mx}" y="${my + 3}" text-anchor="middle" fill="${isConflict ? "#fca5a5" : "#94a3b8"}" font-size="9.2" font-family="ui-monospace,monospace">${lbl}</text>` : ""}
        </g>
      `;
    })
    .join("");

  const nodeSvg = visibleEnts
    .map((ent) => {
      const [x, y] = pos[ent.id];
      const col = colorByType[ent.entity_type] || "#60a5fa";
      const isSel = selectedId === ent.id;
      const isDim = selectedId && visSet.has(selectedId) && !neighborIds.has(ent.id);
      const deg = ent.degree || 0;
      const r = Math.min(24, 17 + Math.min(7, deg));
      return `
        <g class="graph-node" data-id="${escapeAttr(ent.id)}" opacity="${isDim ? 0.32 : 1}" style="cursor:pointer;transition:opacity 0.15s;">
          ${isSel ? `<circle cx="${x}" cy="${y}" r="${r + 8}" fill="none" stroke="${col}" stroke-width="2" opacity="0.6" stroke-dasharray="4 3" />` : ""}
          <circle cx="${x}" cy="${y}" r="${r}" fill="#101828" stroke="${col}" stroke-width="${isSel ? 2.8 : 2}" />
          <text x="${x}" y="${y + 3.5}" text-anchor="middle" fill="${col}" font-size="9.2" font-weight="600" font-family="ui-monospace,monospace">${escapeAttr(ent.entity_type.slice(0, 3).toUpperCase())}</text>
          ${deg > 0 ? `<circle cx="${x + r - 3}" cy="${y - r + 3}" r="7.5" fill="#1e293b" stroke="${col}" stroke-width="1" />
          <text x="${x + r - 3}" y="${y - r + 6}" text-anchor="middle" fill="#f1f5f9" font-size="8.5" font-family="ui-monospace,monospace">${deg}</text>` : ""}
          <text x="${x}" y="${y + r + 14}" text-anchor="middle" fill="#e2e8f0" font-size="10.8" font-weight="500">${escapeAttr(ent.label.slice(0, 26))}</text>
        </g>
      `;
    })
    .join("");

  container.innerHTML = `
    <svg viewBox="0 0 ${width} ${height}" style="width:100%;height:auto;display:block;background:#0a101e;border-radius:6px;border:1px solid #1e293b;" role="img" aria-label="Entity relationship link analysis graph">
      <defs>
        <pattern id="netgrid" width="32" height="32" patternUnits="userSpaceOnUse">
          <path d="M 32 0 L 0 0 0 32" fill="none" stroke="rgba(148,163,184,0.045)" stroke-width="1"/>
        </pattern>
      </defs>
      <rect width="${width}" height="${height}" fill="url(#netgrid)" />
      ${edgeSvg}
      ${nodeSvg}
    </svg>
    <div class="chart-legend" style="margin-top:12px;">
      ${Object.entries(colorByType)
        .map(([k, v]) => `<span><span class="legend-dot" style="background:${v};border-radius:99px"></span>${k}</span>`)
        .join("")}
      <span><span class="legend-dot" style="background:#f87171;height:2px;vertical-align:middle"></span>Conflict Edge</span>
    </div>
  `;

  container.querySelectorAll(".graph-node").forEach((node) => {
    node.addEventListener("click", () => onSelectEntity(node.dataset.id));
  });
}

export function renderGeoMap(container, locations, conflicts, onSelectLocation, selectedLoc = "", showTrack = false, events = []) {
  const width = 760;
  const height = 415;
  const lonMin = 72.65, lonMax = 74.10;
  const latMin = 18.40, latMax = 19.35;
  const project = (lat, lon) => [
    48 + ((lon - lonMin) / (lonMax - lonMin)) * (width - 96),
    height - 42 - ((lat - latMin) / (latMax - latMin)) * (height - 84),
  ];

  const coastPts = [
    [19.35, 72.78], [19.22, 72.79], [19.07, 72.82], [18.95, 72.83],
    [18.92, 72.92], [18.78, 72.88], [18.64, 72.86], [18.48, 72.89], [18.40, 72.92],
  ];
  const seaPoly = [
    [0, 0],
    ...coastPts.map(([la, lo]) => project(la, lo)),
    [0, height],
  ].map(([x, y]) => `${x.toFixed(1)},${y.toFixed(1)}`).join(" ");

  const highwayPts = [
    [19.076, 72.877], [19.033, 73.030], [18.989, 73.118],
    [18.755, 73.406], [18.591, 73.739], [18.520, 73.857],
  ].map(([la, lo]) => project(la, lo).map((n) => n.toFixed(1)).join(",")).join(" ");

  // Optional chronological track polyline
  let trackSvg = "";
  if (showTrack && events.length >= 2) {
    const dated = events.filter((e) => e.timestamp_utc && e.lat != null && e.lon != null);
    const pts = dated.slice(-14).map((e) => project(e.lat, e.lon).map((n) => n.toFixed(1)).join(",")).join(" ");
    if (pts) {
      trackSvg = `<polyline points="${pts}" fill="none" stroke="rgba(96, 165, 250, 0.55)" stroke-width="1.8" stroke-dasharray="2 3" />`;
    }
  }

  let conflictSvg = "";
  if (conflicts.length > 0) {
    const [x1, y1] = project(18.5308, 73.8475);
    const [x2, y2] = project(18.9499, 72.9512);
    const qx = (x1 + x2) / 2;
    const qy = Math.min(y1, y2) - 52;
    conflictSvg = `
      <path d="M ${x1} ${y1} Q ${qx} ${qy} ${x2} ${y2}" fill="none" stroke="#f87171" stroke-width="2.4" stroke-dasharray="7 5" />
      <rect x="${qx - 78}" y="${qy + 2}" width="156" height="23" rx="4" fill="#2a1217" stroke="#f87171" stroke-width="1.1" />
      <text x="${qx}" y="${qy + 17}" text-anchor="middle" fill="#fca5a5" font-size="10.5" font-family="ui-monospace,monospace">104.7 km in 22 min (!)</text>
    `;
  }

  const pinsSvg = locations
    .map((loc) => {
      const [x, y] = project(loc.lat, loc.lon);
      const isConflict = /pune|nhava sheva|jnpt/i.test(loc.location);
      const hasMedia = (loc.records || []).some((r) => ["Image", "Voice Note", "Document", "Video"].includes(r.source_type));
      const isSel = selectedLoc === loc.location;
      const r = Math.min(20, 7 + Math.sqrt(loc.count) * 3.1);
      const col = isConflict ? "#f87171" : hasMedia ? "#a78bfa" : "#3b82f6";
      const labelDy = /vashi|navi mumbai/i.test(loc.location) ? -r - 7 : r + 14;
      return `
        <g class="geo-pin" data-loc="${escapeAttr(loc.location)}" style="cursor:pointer;">
          <circle cx="${x}" cy="${y}" r="${r + (isSel ? 8 : 4)}" fill="${col}" opacity="${isSel ? 0.28 : 0.14}" />
          ${hasMedia ? `<circle cx="${x}" cy="${y}" r="${r + 3.5}" fill="none" stroke="#a78bfa" stroke-width="1.4" stroke-dasharray="3 2" />` : ""}
          <circle cx="${x}" cy="${y}" r="${r}" fill="#101828" stroke="${col}" stroke-width="${isSel ? 3 : 2}" />
          <text x="${x}" y="${y + 3.5}" text-anchor="middle" fill="#f1f5f9" font-size="10" font-weight="600" font-family="ui-monospace,monospace">${loc.count}</text>
          <text x="${x}" y="${y + labelDy}" text-anchor="middle" fill="${isSel ? "#f8fafc" : "#cbd5e1"}" font-size="11" font-weight="${isSel ? 700 : 500}">${escapeAttr(loc.location)}</text>
        </g>
      `;
    })
    .join("");

  container.innerHTML = `
    <svg viewBox="0 0 ${width} ${height}" style="width:100%;height:auto;display:block;background:#0e1729;border-radius:6px;border:1px solid #1e293b;" role="img" aria-label="Offline schematic Maharashtra corridor geo map">
      <defs>
        <pattern id="geogrid" width="44" height="44" patternUnits="userSpaceOnUse">
          <path d="M 44 0 L 0 0 0 44" fill="none" stroke="rgba(148,163,184,0.06)" stroke-width="1"/>
        </pattern>
      </defs>
      <rect width="${width}" height="${height}" fill="url(#geogrid)" />
      <polygon points="${seaPoly}" fill="rgba(14, 116, 144, 0.16)" stroke="rgba(56, 189, 248, 0.28)" stroke-width="1.5" />
      <text x="58" y="346" fill="rgba(125, 211, 252, 0.55)" font-size="11" font-style="italic">Arabian Sea</text>
      <polyline points="${highwayPts}" fill="none" stroke="rgba(148,163,184,0.22)" stroke-width="2" stroke-dasharray="3 3" />
      <text x="488" y="302" fill="#64748b" font-size="9.5" font-family="ui-monospace,monospace" transform="rotate(24 488 302)">Mumbai–Pune Expressway</text>
      <text x="${width - 14}" y="22" text-anchor="end" fill="#64748b" font-size="10" font-family="ui-monospace,monospace">OFFLINE SCHEMATIC CORRIDOR (EXIF GPS + CDR)</text>
      ${trackSvg}
      ${conflictSvg}
      ${pinsSvg}
    </svg>
    <div class="chart-legend" style="margin-top:10px;">
      <span><span class="legend-dot" style="background:#f87171;border-radius:99px"></span>Conflict Corridor</span>
      <span><span class="legend-dot" style="background:#a78bfa;border-radius:99px"></span>EXIF/Media Evidence</span>
      <span><span class="legend-dot" style="background:#3b82f6;border-radius:99px"></span>Tower / Log Location</span>
      ${showTrack ? `<span><span class="legend-dot" style="background:#60a5fa;height:2px;vertical-align:middle"></span>Recent Event Sequence</span>` : ""}
    </div>
  `;

  container.querySelectorAll(".geo-pin").forEach((pin) => {
    pin.addEventListener("click", () => onSelectLocation(pin.dataset.loc));
  });
}
