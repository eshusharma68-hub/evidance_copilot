import { ICONS } from "/icons.js";
import { renderLinkGraph, renderStackedBarChart } from "/charts.js";
import { mountInteractiveMap } from "/geomap.js";

const NAV_PRIMARY = [
  { id: "dashboard", label: "Overview", icon: "dashboard" },
  { id: "search", label: "Find Evidence", icon: "search" },
  { id: "timeline", label: "Timeline", icon: "timeline" },
  { id: "vault", label: "Evidence Vault", icon: "vault" },
  { id: "patterns", label: "Pattern Lab", icon: "patterns" },
];
const NAV_MORE = [
  { id: "cases", label: "Case Workspace", icon: "cases" },
  { id: "links", label: "Link Analysis", icon: "links" },
  { id: "leads", label: "Leads", icon: "leads" },
  { id: "geo", label: "Geo Intelligence", icon: "geo" },
  { id: "brief", label: "Case Brief", icon: "brief" },
  { id: "audit", label: "Audit & Integrity", icon: "audit" },
  { id: "settings", label: "Settings", icon: "settings" },
];
const NAV_ITEMS = [...NAV_PRIMARY, ...NAV_MORE];

const state = {
  view: "dashboard",
  caseId: "EC-2026-001",
  settings: {
    reviewer_name: "Insp. A. Deshmukh (Demo)",
    reviewer_badge: "SYNTH-001 · demo reviewer",
    display_timezone: "UTC",
    expand_synonyms_default: true,
    synonym_groups: [],
  },
  search: { q: "neeli file", source_type: "", language: "", missing_tz: false, has_amount: false, has_gps: false, expand: true },
  timeline: { only_conflicts: false, only_missing_tz: false, source_type: "", q: "", stepIdx: 0, expandedId: "", playing: false },
  vault: { selectedFolder: "Messages", tab: "contents", query: "" },
  linkTypeFilter: "All",
  geoShowTrack: true,
  geoView: { lat: 18.88, lon: 73.32, zoom: 9.2, layer: "offline", paused: false },
  patternMinHits: 2,
  importQueue: [],
  lastImportImpact: null,
  selectedEntityId: "ENT-SIM",
  selectedGeoLoc: "Nhava Sheva / JNPT",
  auditActionFilter: "",
  leadStatusFilter: "",
};

const $ = (sel, root = document) => root.querySelector(sel);

function esc(v) {
  return String(v ?? "")
    .replace(/&/g, "&amp;")
    .replace(/</g, "&lt;")
    .replace(/>/g, "&gt;")
    .replace(/"/g, "&quot;")
    .replace(/'/g, "&#39;");
}

function fmtBytes(n) {
  if (n < 1024) return `${n} B`;
  if (n < 1024 * 1024) return `${(n / 1024).toFixed(1)} KB`;
  return `${(n / (1024 * 1024)).toFixed(2)} MB`;
}

function fmtTimestamp(tsUtc, tsRaw, missingTz) {
  if (!tsUtc) return tsRaw || "Undated";
  if (state.settings.display_timezone === "IST") {
    const m = tsUtc.match(/^(\d{4})-(\d{2})-(\d{2}) (\d{2}):(\d{2}):(\d{2})/);
    if (m) {
      const dt = new Date(Date.UTC(+m[1], +m[2] - 1, +m[3], +m[4], +m[5], +m[6]));
      dt.setUTCMinutes(dt.getUTCMinutes() + 330);
      const pad = (x) => String(x).padStart(2, "0");
      return `${dt.getUTCFullYear()}-${pad(dt.getUTCMonth() + 1)}-${pad(dt.getUTCDate())} ${pad(dt.getUTCHours())}:${pad(dt.getUTCMinutes())}:${pad(dt.getUTCSeconds())} IST${missingTz ? " *" : ""}`;
    }
  }
  return `${tsUtc}${missingTz ? " *" : ""}`;
}

function highlightTerms(text, terms) {
  let html = esc(text);
  const uniq = [...new Set((terms || []).filter((t) => t && t.trim().length >= 2))].sort((a, b) => b.length - a.length);
  for (const t of uniq) {
    const safe = t.replace(/[.*+?^${}()|[\]\\]/g, "\\$&");
    try {
      html = html.replace(new RegExp(`(${safe})`, "gi"), `<mark class="hit">$1</mark>`);
    } catch {
      // Ignore regex errors on exotic user input
    }
  }
  return html;
}

function priorityColorClass(p) {
  if (p === "High") return "text-amber";
  if (p === "Medium") return "text-blue";
  return "text-blue";
}

function severityBadge(s) {
  const cls = s === "High" ? "badge-amber" : s === "Medium" ? "badge-blue" : "badge-slate";
  return `<span class="badge ${cls}">${esc(s)}</span>`;
}

function toast(msg, kind = "info") {
  const el = document.createElement("div");
  el.className = `toast ${kind}`;
  el.textContent = msg;
  $("#toast-container").appendChild(el);
  setTimeout(() => el.remove(), 3800);
}

async function api(url, opts = {}) {
  const headers = { ...(opts.headers || {}) };
  if (opts.body && typeof opts.body === "object") {
    headers["Content-Type"] = "application/json";
    opts.body = JSON.stringify(opts.body);
  }
  const res = await fetch(url, { ...opts, headers });
  const text = await res.text();
  let data = null;
  try {
    data = text ? JSON.parse(text) : {};
  } catch {
    data = { raw: text };
  }
  if (!res.ok) {
    throw new Error(data?.error || `Request failed (${res.status})`);
  }
  return data;
}

function openDrawer(kicker, title, html) {
  $("#drawer-kicker").textContent = kicker;
  $("#drawer-title").textContent = title;
  $("#drawer-body").innerHTML = html;
  $("#drawer-overlay").classList.remove("hidden");
  $("#detail-drawer").classList.remove("hidden");
}

function closeDrawer() {
  $("#drawer-overlay").classList.add("hidden");
  $("#detail-drawer").classList.add("hidden");
}

function sourceBadgeClass(st) {
  if (["Image", "Voice Note", "Document", "Video"].includes(st)) return "badge-purple";
  if (st === "Ledger") return "badge-emerald";
  if (st === "Email") return "badge-amber";
  if (st === "SMS / Tower") return "badge-slate";
  return "badge-blue";
}

function renderMediaPreviewHtml(fileId, sourceType, mediaMeta) {
  const mm = mediaMeta || {};
  if (!fileId) return "";
  const rawUrl = `/api/evidence/${encodeURIComponent(fileId)}/raw`;
  if (sourceType === "Image" || mm.kind === "image") {
    const flags = Array.isArray(mm.forensic_flags) ? mm.forensic_flags : [];
    return `
      <div class="card card-pad space-y-3">
        <div class="flex-between">
          <span class="field-label" style="color:var(--purple);">Image Exhibit Preview (Original Preserved)</span>
          ${mm.width && mm.height ? `<span class="mono text-[11px] muted">${mm.width}×${mm.height} · ${esc(mm.format || "IMG")}</span>` : ""}
        </div>
        <div class="media-preview-frame">
          <img src="${rawUrl}" alt="${esc(mm.filename || "Evidence image")}" loading="lazy" />
        </div>
        <div class="grid-2 text-[11px]">
          <div><span class="muted-2">Camera:</span> <span class="mono">${esc(mm.camera || "None / Stripped")}</span></div>
          <div><span class="muted-2">Perceptual dHash:</span> <span class="mono text-blue">${esc(mm.dhash || "—")}</span></div>
          <div><span class="muted-2">Software:</span> <span class="mono">${esc(mm.software || "—")}</span></div>
          <div><span class="muted-2">EXIF GPS:</span> <span class="mono ${mm.gps ? "text-emerald" : "muted"}">${mm.gps ? `${mm.gps.lat}°N, ${mm.gps.lon}°E` : "None"}</span></div>
        </div>
        ${flags.length ? `<div class="alert alert-amber" style="font-size:11px;padding:7px 10px;">${flags.map((fl) => esc(fl)).join("<br/>")}</div>` : ""}
      </div>
    `;
  }
  if (sourceType === "Voice Note" || mm.kind === "audio") {
    const peaks = Array.isArray(mm.waveform) && mm.waveform.length ? mm.waveform : [];
    const barsHtml = peaks.length
      ? `<div class="waveform-bars" aria-label="Audio acoustic waveform">${peaks
          .map((p) => `<div class="wf-bar" style="height:${Math.max(8, Math.round(p * 100))}%"></div>`)
          .join("")}</div>`
      : "";
    const activePct = mm.silence_ratio != null ? Math.round((1 - mm.silence_ratio) * 100) : null;
    return `
      <div class="card card-pad space-y-3">
        <div class="flex-between">
          <span class="field-label" style="color:var(--purple);">Voice Note Player &amp; Acoustic Waveform</span>
          <span class="mono text-[11px] muted">${mm.duration_sec ? `${mm.duration_sec}s` : ""} ${mm.sample_rate ? `· ${mm.sample_rate} Hz` : ""} ${activePct != null ? `· ~${activePct}% active` : ""}</span>
        </div>
        <div class="waveform-box">
          ${barsHtml}
          <audio controls preload="metadata" src="${rawUrl}" style="width:100%;height:36px;"></audio>
        </div>
        <div class="flex-gap" style="flex-wrap:wrap;">
          <span class="badge badge-slate">Transcript: ${esc(mm.transcript_engine || "none")}</span>
          ${mm.codec ? `<span class="badge badge-slate">Codec: ${esc(mm.codec)}</span>` : ""}
          ${mm.gps ? `<span class="badge badge-emerald">GPS: ${mm.gps.lat}°N, ${mm.gps.lon}°E</span>` : ""}
        </div>
      </div>
    `;
  }
  if (sourceType === "Video" || mm.kind === "video") {
    return `
      <div class="card card-pad space-y-3">
        <div class="flex-between">
          <span class="field-label" style="color:var(--purple);">Video Exhibit Preview</span>
          <span class="mono text-[11px] muted">${mm.duration_sec || "?"}s · ${mm.width || "?"}×${mm.height || "?"}</span>
        </div>
        <div class="media-preview-frame">
          <video controls preload="metadata" src="${rawUrl}"></video>
        </div>
      </div>
    `;
  }
  if (sourceType === "Document" || mm.kind === "pdf") {
    return `
      <div class="card card-pad flex-between">
        <div>
          <span class="field-label" style="color:var(--purple);">PDF Document Exhibit</span>
          <p class="text-xs muted" style="margin-top:2px;">${mm.pages || 1} page(s)${mm.author ? ` · Author: ${esc(mm.author)}` : ""}${mm.title ? ` · ${esc(mm.title)}` : ""}</p>
        </div>
        <a class="btn btn-secondary btn-sm" href="${rawUrl}" target="_blank" rel="noopener">Open Original PDF</a>
      </div>
    `;
  }
  return "";
}

function showRecordDrawer(rec) {
  const flags = Array.isArray(rec.flags) ? rec.flags : [];
  const mm = rec.media_meta || {};
  openDrawer(
    `${rec.id} · ${rec.source_type}`,
    rec.record_ref,
    `
      <div class="space-y-4">
        <div class="flex-gap" style="flex-wrap:wrap;">
          <span class="badge ${sourceBadgeClass(rec.source_type)}">${esc(rec.source_type)}</span>
          <span class="badge badge-slate">${esc(rec.language)}</span>
          ${rec.missing_tz ? `<span class="badge badge-amber">Missing TZ Offset</span>` : `<span class="badge badge-emerald">Explicit TZ</span>`}
          ${rec.in_conflict || flags.includes("conflict_pair") ? `<span class="badge badge-red">Conflict Pair</span>` : ""}
          ${flags.includes("exif_gps") ? `<span class="badge badge-emerald">EXIF GPS</span>` : ""}
        </div>

        ${renderMediaPreviewHtml(rec.evidence_file_id, rec.source_type, mm)}

        <div class="card card-pad space-y-3">
          <div>
            <p class="field-label">Indexed Content / Transcript (Preserved)</p>
            <p style="margin-top:4px;font-size:13px;line-height:1.65;color:var(--ink);white-space:pre-wrap;">${esc(rec.content)}</p>
          </div>
          ${rec.amount_inr ? `<div><p class="field-label">Extracted Amount</p><p class="mono text-emerald" style="margin-top:2px;">INR ${Number(rec.amount_inr).toLocaleString("en-IN")}</p></div>` : ""}
        </div>

        <div class="card card-pad">
          <table class="data-table">
            <tbody>
              <tr><th style="width:140px;">Timestamp (Normalized)</th><td class="mono">${esc(fmtTimestamp(rec.timestamp_utc, rec.timestamp_raw, rec.missing_tz))}</td></tr>
              <tr><th>Raw Timestamp</th><td class="mono">${esc(rec.timestamp_raw || "—")}</td></tr>
              <tr><th>Sender / Author</th><td>${esc(rec.sender || "—")}</td></tr>
              <tr><th>Receiver</th><td>${esc(rec.receiver || "—")}</td></tr>
              <tr><th>Location</th><td>${esc(rec.location || "—")}${rec.lat != null ? ` <span class="mono muted-2">(${rec.lat}, ${rec.lon})</span>` : ""}</td></tr>
              <tr><th>Evidence File ID</th><td class="mono">${esc(rec.evidence_file_id)}</td></tr>
              <tr><th>Record SHA-256</th><td class="mono text-[11px]" style="word-break:break-all;">${esc(rec.record_hash)}</td></tr>
            </tbody>
          </table>
        </div>
        <p class="text-[11px] muted-2">* When raw timezone offset is missing, sorting assumes UTC while preserving the original raw timestamp and flagging ambiguity.</p>
      </div>
    `
  );
}

async function openFileRecordsDrawer(fileId) {
  try {
    const data = await api(`/api/evidence/${encodeURIComponent(fileId)}/records`);
    const f = data.file;
    const firstMedia = (data.records.find((r) => r.media_meta && Object.keys(r.media_meta).length) || {}).media_meta || {};
    openDrawer(
      `${f.id} · ${f.source_type} · ${f.record_count} records`,
      f.filename,
      `
        <div class="space-y-4">
          <div class="card card-pad space-y-3">
            <div class="flex-between">
              <span class="badge badge-emerald">${ICONS.checkCircle} Preserved Original</span>
              <span class="mono text-[11px] muted">${fmtBytes(f.size_bytes)}</span>
            </div>
            <div>
              <p class="field-label">SHA-256 Digest</p>
              <p class="mono text-[11px]" style="word-break:break-all;margin-top:3px;color:var(--ink-2);">${esc(f.sha256)}</p>
            </div>
            <p class="text-xs muted">${esc(f.notes || "No custody notes recorded.")}</p>
            <div class="flex-gap" style="flex-wrap:wrap;">
              <button type="button" class="btn btn-secondary btn-sm" id="btn-drawer-verify-file">Re-Verify SHA-256</button>
              <a class="btn btn-ghost btn-sm" href="/api/evidence/${encodeURIComponent(f.id)}/raw" download="${esc(f.filename)}">${ICONS.download} Download Original</a>
            </div>
          </div>

          ${renderMediaPreviewHtml(f.id, f.source_type, firstMedia)}

          <h3 class="card-title">Extracted Source Records (${data.records.length})</h3>
          <div class="card list-divide">
            ${data.records
              .map(
                (r) => `
              <div class="audit-mini-row" style="flex-direction:column;gap:5px;">
                <div class="flex-between" style="width:100%;">
                  <span class="mono text-[11px] text-blue">${esc(r.id)} · ${esc(r.record_ref)}</span>
                  <span class="mono text-[11px] muted-2">${esc(fmtTimestamp(r.timestamp_utc, r.timestamp_raw, r.missing_tz))}</span>
                </div>
                <p style="color:var(--ink-2);font-size:12px;">${esc(r.content)}</p>
                <span class="text-[11px] muted">${esc(r.sender || "—")} ${r.location ? `· ${esc(r.location)}` : ""} · ${esc(r.language)}</span>
              </div>`
              )
              .join("")}
          </div>
        </div>
      `
    );
    $("#btn-drawer-verify-file")?.addEventListener("click", async () => {
      const res = await api(`/api/evidence/${encodeURIComponent(f.id)}/verify`, { method: "POST" });
      if (res.file_verification?.verified) {
        toast(`SHA-256 verified for ${f.filename}`, "success");
      } else {
        toast(`Integrity check FAILED for ${f.filename}!`, "error");
      }
    });
  } catch (err) {
    toast(err.message, "error");
  }
}

function renderSidebar() {
  const nav = $("#primary-nav");
  const renderItems = (items) =>
    items
      .map(
        (item) => `
      <button type="button" class="nav-item ${state.view === item.id ? "active" : ""}" data-view="${item.id}">
        ${ICONS[item.icon]}
        <span class="truncate">${esc(item.label)}</span>
      </button>`
      )
      .join("");
  nav.innerHTML = `${renderItems(NAV_PRIMARY)}<div class="nav-group">More</div>${renderItems(NAV_MORE)}`;
  nav.querySelectorAll(".nav-item").forEach((btn) => {
    btn.addEventListener("click", () => {
      if (window.__tlPlayTimer) { clearInterval(window.__tlPlayTimer); window.__tlPlayTimer = null; state.timeline.playing = false; }
      navigate(btn.dataset.view);
      closeMobileSidebar();
    });
  });

  const activeItem = NAV_ITEMS.find((x) => x.id === state.view);
  $("#crumb-case").textContent = state.caseId;
  $("#crumb-view").textContent = activeItem ? activeItem.label : "Overview";
  $("#banner-text").textContent = `Demonstration Mode: ${state.caseId} contains entirely fictional synthetic records. Findings are not real-world intelligence or determinations of guilt.`;
  $("#officer-name").textContent = state.settings.reviewer_name;
  $("#officer-badge").textContent = state.settings.reviewer_badge;
}

function closeMobileSidebar() {
  $("#sidebar").classList.remove("open");
  $("#sidebar-backdrop").classList.add("hidden");
}

function navigate(viewId) {
  state.view = viewId;
  renderSidebar();
  renderCurrentView();
}

async function renderCurrentView() {
  const main = $("#main-content");
  main.innerHTML = `<div class="loading-state">Loading ${esc(state.view)}…</div>`;
  try {
    switch (state.view) {
      case "dashboard":
        await renderDashboard(main);
        break;
      case "cases":
        await renderCases(main);
        break;
      case "vault":
        await renderVault(main);
        break;
      case "search":
        await renderSearch(main);
        break;
      case "patterns":
        await renderPatterns(main);
        break;
      case "timeline":
        await renderTimeline(main);
        break;
      case "links":
        await renderLinks(main);
        break;
      case "leads":
        await renderLeads(main);
        break;
      case "geo":
        await renderGeo(main);
        break;
      case "brief":
        await renderBrief(main);
        break;
      case "audit":
        await renderAudit(main);
        break;
      case "settings":
        await renderSettings(main);
        break;
      default:
        await renderDashboard(main);
    }
  } catch (err) {
    main.innerHTML = `
      <div class="alert alert-danger space-y-3">
        <p><strong>Unable to load view:</strong> ${esc(err.message)}</p>
        <button type="button" class="btn btn-secondary btn-sm" id="btn-retry-view">Retry</button>
      </div>
    `;
    $("#btn-retry-view")?.addEventListener("click", renderCurrentView);
  }
}

// =========================================================
// 1. DASHBOARD
// =========================================================
async function renderDashboard(main) {
  const data = await api(`/api/dashboard?case_id=${encodeURIComponent(state.caseId)}`);
  const { case: c, kpis, monthly_distribution, language_coverage, audit_chain, prioritized_leads, recent_audit } = data;
  const imp = state.lastImportImpact;
  const impactHtml = imp
    ? `
      <div class="impact-banner">
        <div>
          <strong>Live Evidence Propagated (${esc(imp.files)} file(s), +${imp.records} records):</strong>
          +${imp.newEntities} ontology objects · +${imp.newEdges} edges · +${imp.newClusters} patterns · +${imp.newLeads} leads${imp.newConflicts ? ` · +${imp.newConflicts} conflicts` : ""}
        </div>
        <div class="impact-links">
          <button type="button" class="btn btn-secondary btn-sm" data-nav="patterns">Pattern Lab</button>
          <button type="button" class="btn btn-secondary btn-sm" data-nav="links">Link Graph</button>
          <button type="button" class="btn btn-secondary btn-sm" data-nav="leads">Leads</button>
          <button type="button" class="btn btn-secondary btn-sm" data-nav="geo">Geo Map</button>
          <button type="button" class="btn btn-ghost btn-sm" id="btn-dismiss-impact">✕</button>
        </div>
      </div>`
    : "";

  main.innerHTML = `
    <div class="space-y-4">
      ${impactHtml}
      <div class="page-header">
        <div class="min-w-0">
          <h1 class="page-title">Overview</h1>
          <p class="page-desc"><span class="mono" style="font-weight:600;color:var(--ink)">${esc(c.id)}</span> · ${esc(c.title)} (${kpis.ontology_entities || 0} objects · ${kpis.ontology_edges || 0} edges)</p>
        </div>
        <div class="flex-gap">
          <button type="button" class="btn btn-secondary" data-nav="links">Explore Graph</button>
          <button type="button" class="btn btn-primary" data-nav="brief">Open Case Brief</button>
        </div>
      </div>

      <div class="kpi-grid">
        <button type="button" class="kpi-card" data-nav="vault">
          <p class="kpi-label">Evidence files</p>
          <p class="kpi-value">${kpis.evidence_files}</p>
          <p class="kpi-foot">SHA-256 hashed originals</p>
        </button>
        <button type="button" class="kpi-card" data-nav="search">
          <p class="kpi-label">Indexed records</p>
          <p class="kpi-value">${kpis.indexed_records}</p>
          <p class="kpi-foot">English · Hindi · Hinglish</p>
        </button>
        <button type="button" class="kpi-card" data-nav="patterns">
          <p class="kpi-label">Pattern clusters</p>
          <p class="kpi-value">${kpis.pattern_clusters}</p>
          <p class="kpi-foot">${kpis.cross_source_matches} cross-source matches</p>
        </button>
        <button type="button" class="kpi-card tone-red" data-nav="timeline">
          <p class="kpi-label">Timestamp conflicts</p>
          <p class="kpi-value">${kpis.timestamp_conflicts}</p>
          <p class="kpi-foot">${kpis.missing_tz_records} records missing TZ</p>
        </button>
        <button type="button" class="kpi-card tone-yellow" data-nav="leads">
          <p class="kpi-label">Leads to review</p>
          <p class="kpi-value">${kpis.leads_pending}</p>
          <p class="kpi-foot">${kpis.leads_total} total explainable leads</p>
        </button>
      </div>

      <div class="grid-12">
        <section class="card highlight card-pad col-span-8">
          <div class="flex-between">
            <div>
              <h2 class="card-title">★ Priority Evidence</h2>
              <p class="card-subtitle">Flagged leads and conflicts requiring human review</p>
            </div>
            <button type="button" class="link-btn" data-nav="leads">View all →</button>
          </div>
          <div style="margin-top:8px;">
            ${
              prioritized_leads.length
                ? prioritized_leads
                    .slice(0, 4)
                    .map((l) => {
                      const tone = l.priority === "High" ? "red" : l.priority === "Medium" ? "yellow" : "blue";
                      const ic = l.priority === "High" ? ICONS.alertTriangle : l.priority === "Medium" ? ICONS.clock : ICONS.chat;
                      return `
                <button type="button" class="priority-item tone-bg-${tone}" data-nav="leads">
                  ${ic}
                  <div class="body">
                    <span class="title">${esc(l.id)} &nbsp; ${esc(l.title)}</span>
                    <span class="detail">${esc(l.status)} · ${esc(l.epistemic_label)} · ${(l.supporting_record_ids || []).length} supporting record(s)</span>
                  </div>
                  <span class="priority-flag">${esc(l.priority === "High" ? "Review" : l.priority === "Medium" ? "Check KYC" : "Linked")}</span>
                </button>`;
                    })
                    .join("")
                : `<p class="text-xs muted" style="padding:16px 0;">No leads awaiting review.</p>`
            }
          </div>
        </section>

        <section class="card card-pad col-span-4">
          <div class="flex-between">
            <div>
              <h2 class="card-title">Recently Opened</h2>
              <p class="card-subtitle">Latest audit &amp; case activity</p>
            </div>
            <button type="button" class="link-btn" data-nav="audit">Audit →</button>
          </div>
          <div style="margin-top:10px;">
            ${
              recent_audit.length
                ? recent_audit
                    .slice(0, 5)
                    .map((a) => {
                      const ic = /IMPORT/i.test(a.action) ? ICONS.vault : /SEARCH/i.test(a.action) ? ICONS.search : /LEAD/i.test(a.action) ? ICONS.leads : ICONS.audit;
                      return `
                <button type="button" class="recent-row" data-nav="audit">
                  <span class="icon-tile" style="width:38px;height:38px;">${ic}</span>
                  <span class="min-w-0">
                    <b class="truncate">${esc(a.action)}</b>
                    <span class="text-xs muted truncate">${esc(a.actor)} · ${esc(a.timestamp_utc.slice(11, 19))} UTC</span>
                  </span>
                </button>`;
                    })
                    .join("")
                : `<p class="text-xs muted">No recent activity.</p>`
            }
          </div>
        </section>
      </div>

      <div class="grid-12">
        <section class="card card-pad col-span-8">
          <div class="flex-between" style="margin-bottom:10px;">
            <div>
              <h2 class="card-title">Records by month</h2>
              <p class="card-subtitle">Chats, SMS, email, ledger and media</p>
            </div>
            <span class="status-inline text-emerald">${ICONS.checkCircle} Verified Fact</span>
          </div>
          <div id="dash-bar-chart" class="chart-container"></div>
        </section>

        <section class="card card-pad col-span-4" style="display:flex;flex-direction:column;justify-content:space-between;gap:16px;">
          <div class="space-y-4">
            <div>
              <h2 class="card-title">Language Coverage</h2>
              <p class="card-subtitle">Script and code-mix detection</p>
            </div>
            <div class="space-y-3">
              ${
                language_coverage.length
                  ? language_coverage
                      .map(
                        (l) => `
                  <div>
                    <div class="flex-between text-xs">
                      <span style="color:var(--ink);font-weight:500;">${esc(l.language)}</span>
                      <span class="muted mono">${l.count} (${l.percent}%)</span>
                    </div>
                    <div class="bar-track"><div class="bar-fill" style="width:${Math.max(2, l.percent)}%"></div></div>
                  </div>`
                      )
                      .join("")
                  : `<p class="text-xs muted">No indexed records yet.</p>`
              }
            </div>
          </div>
          <div class="flex-between" style="padding-top:12px;border-top:1px solid var(--line-soft);">
            <span class="status-inline ${audit_chain.intact ? "text-emerald" : "text-red"}">
              ${audit_chain.intact ? "✓ Audit chain intact" : "▲ Audit chain check failed"}
            </span>
            <button type="button" class="link-btn" data-nav="audit">Inspect →</button>
          </div>
        </section>
      </div>
    </div>
  `;

  renderStackedBarChart($("#dash-bar-chart"), monthly_distribution);
  main.querySelectorAll("[data-nav]").forEach((el) => el.addEventListener("click", () => navigate(el.dataset.nav)));
  $("#btn-dismiss-impact")?.addEventListener("click", () => {
    state.lastImportImpact = null;
    renderCurrentView();
  });
}

// =========================================================
// 2. CASE WORKSPACE
// =========================================================
async function renderCases(main) {
  const data = await api("/api/cases");
  main.innerHTML = `
    <div class="space-y-6">
      <div class="page-header">
        <div>
          <h1 class="page-title">Case Workspace</h1>
          <p class="page-desc">Manage isolated forensic cases. Switching cases updates all views, search indexes, audit chains, and exports.</p>
        </div>
      </div>

      <div class="grid-12">
        <div class="col-span-7 space-y-3">
          ${data.cases
            .map(
              (c) => `
            <div class="card card-pad" style="${c.id === state.caseId ? "border-color:#3b82f6;" : ""}">
              <div class="flex-between">
                <div class="flex-gap">
                  <span class="mono" style="font-weight:600;color:var(--ink);">${esc(c.id)}</span>
                  <span class="badge ${c.id === state.caseId ? "badge-blue" : "badge-slate"}">${c.id === state.caseId ? "Active" : esc(c.status)}</span>
                </div>
                ${
                  c.id === state.caseId
                    ? `<button type="button" class="btn btn-primary btn-sm" data-open-dash="${esc(c.id)}">Open Dashboard</button>`
                    : `<button type="button" class="btn btn-secondary btn-sm" data-switch-case="${esc(c.id)}">Switch Case</button>`
                }
              </div>
              <h3 style="margin-top:8px;font-size:15px;font-weight:600;">${esc(c.title)}</h3>
              <p class="text-xs muted" style="margin-top:2px;">${esc(c.unit)}</p>
              <p class="text-xs muted" style="margin-top:8px;line-height:1.55;">${esc(c.description)}</p>
              <div class="flex-gap text-[11px] mono muted-2" style="margin-top:12px;">
                <span>${c.evidence_count} files</span>·<span>${c.record_count} records</span>·<span>${c.lead_count} leads</span>
              </div>
            </div>`
            )
            .join("")}
        </div>

        <div class="col-span-5">
          <form id="new-case-form" class="card card-pad space-y-4">
            <div>
              <h2 class="card-title">Create New Case</h2>
              <p class="card-subtitle">Creates an isolated synthetic workspace with its own audit trail.</p>
            </div>
            <label class="field">
              <span class="field-label">Case ID (Optional)</span>
              <input name="id" class="input mono" placeholder="e.g. EC-2026-002" />
            </label>
            <label class="field">
              <span class="field-label">Case Title *</span>
              <input name="title" class="input" required placeholder="e.g. Synthetic Telecom Exercise 002" />
            </label>
            <label class="field">
              <span class="field-label">Investigating Unit</span>
              <input name="unit" class="input" placeholder="Cyber & Digital Forensics Cell (Demo)" />
            </label>
            <label class="field">
              <span class="field-label">Scope &amp; Summary</span>
              <textarea name="description" rows="3" class="input" placeholder="Describe synthetic scope and objectives…"></textarea>
            </label>
            <button type="submit" class="btn btn-primary">Create Case Workspace</button>
          </form>
        </div>
      </div>
    </div>
  `;

  main.querySelectorAll("[data-switch-case]").forEach((btn) =>
    btn.addEventListener("click", () => {
      state.caseId = btn.dataset.switchCase;
      toast(`Switched to ${state.caseId}`, "success");
      navigate("dashboard");
    })
  );
  main.querySelectorAll("[data-open-dash]").forEach((btn) => btn.addEventListener("click", () => navigate("dashboard")));

  $("#new-case-form").addEventListener("submit", async (e) => {
    e.preventDefault();
    const fd = new FormData(e.target);
    try {
      const res = await api("/api/cases", {
        method: "POST",
        body: {
          id: fd.get("id"),
          title: fd.get("title"),
          unit: fd.get("unit"),
          description: fd.get("description"),
        },
      });
      state.caseId = res.case.id;
      toast(`Created case ${res.case.id}`, "success");
      renderSidebar();
      renderCurrentView();
    } catch (err) {
      toast(err.message, "error");
    }
  });
}

// =========================================================
// 3. EVIDENCE VAULT (Folder Grid + Detail Panel matching screenshot)
// =========================================================
async function renderVault(main) {
  const data = await api(`/api/evidence?case_id=${encodeURIComponent(state.caseId)}`);
  const files = data.files || [];
  const totalBytes = files.reduce((a, f) => a + (f.size_bytes || 0), 0);
  const totalRecs = files.reduce((a, f) => a + (f.record_count || 0), 0);

  const folderDefs = [
    { id: "Messages", name: "WhatsApp / Chats", desc: "Chats, threads, exports and backups from messaging apps.", icon: "chat" },
    { id: "Email", name: "Email", desc: "Email communications, attachments and account exports.", icon: "mail" },
    { id: "SMS / Tower", name: "CDR / SMS Tower", desc: "Cell tower registrations, SMS alerts and gateway CSV logs.", icon: "phone" },
    { id: "Ledger", name: "Financial Ledgers", desc: "Bank statements, INR disbursement logs and vouchers.", icon: "card" },
    { id: "Document", name: "Documents", desc: "PDF invoices, reports and supporting documentary exhibits.", icon: "brief" },
    { id: "Image", name: "Images", desc: "Photographs, gate passes, screenshots and EXIF GPS exhibits.", icon: "image" },
    { id: "Voice Note", name: "Audio & Voice", desc: "Call recordings, voice notes with acoustic waveforms.", icon: "mic" },
    { id: "Video", name: "CCTV / Video", desc: "Video clips and DVR/NVR surveillance evidence.", icon: "video" },
  ];

  const qLow = (state.vault.query || "").trim().toLowerCase();
  const folders = folderDefs.map((fd) => {
    const fList = files.filter((f) => f.source_type === fd.id);
    const items = fList.reduce((a, f) => a + (f.record_count || 0), 0);
    const bytes = fList.reduce((a, f) => a + (f.size_bytes || 0), 0);
    return { ...fd, files: fList, items, bytes, verified: fList.length === 0 ? true : fList.every((f) => Boolean(f.sha256)) };
  }).filter((fd) => !qLow || fd.name.toLowerCase().includes(qLow) || fd.desc.toLowerCase().includes(qLow) || fd.files.some((f) => f.filename.toLowerCase().includes(qLow)));

  if (!folders.some((f) => f.id === state.vault.selectedFolder) && folders.length) {
    state.vault.selectedFolder = folders[0].id;
  }
  const active = folders.find((f) => f.id === state.vault.selectedFolder) || folders[0];
  const verifiedCount = files.filter((f) => Boolean(f.sha256)).length;
  const pct = files.length ? Math.round((verifiedCount / files.length) * 100) : 100;
  const alertCount = files.length - verifiedCount;

  main.innerHTML = `
    <div class="space-y-4">
      <div class="page-header">
        <div>
          <h1 class="page-title">Evidence Vault</h1>
          <p class="page-desc">${esc(state.caseId)} · Preserved evidence with verifiable integrity (SHA-256)</p>
        </div>
        <div class="flex-gap">
          <button type="button" id="btn-verify-all-vault" class="btn btn-secondary">Verify All SHA-256</button>
          <button type="button" id="btn-vault-import" class="btn btn-primary">Import Evidence</button>
        </div>
      </div>

      <div class="vstats">
        <div class="vstat"><span class="icon-tile">${ICONS.vault}</span><div><div class="vstat-label">Total Folders</div><div class="vstat-val">${folderDefs.length}</div></div></div>
        <div class="vstat"><span class="icon-tile">${ICONS.patterns}</span><div><div class="vstat-label">Total Evidence Items</div><div class="vstat-val">${files.length} <span class="text-xs muted" style="font-weight:500;">(${totalRecs} recs)</span></div></div></div>
        <div class="vstat"><span class="icon-tile">${ICONS.audit}</span><div><div class="vstat-label">SHA-256 Verified</div><div class="vstat-val">${verifiedCount} (${pct}%)</div></div></div>
        <div class="vstat ${alertCount > 0 ? "red" : ""}"><span class="icon-tile">${ICONS.bell}</span><div><div class="vstat-label">${alertCount > 0 ? "▲ Integrity Alerts" : "Total Vault Size"}</div><div class="vstat-val">${alertCount > 0 ? alertCount : fmtBytes(totalBytes)}</div></div></div>
      </div>

      <div id="vault-verify-banner">
        <div class="custody-banner">
          ${ICONS.audit}
          <b>Chain of Custody &amp; Integrity</b>
          <span>Evidence is preserved in a tamper-evident repository with SHA-256 verification and full chain-of-custody logging.</span>
          <button type="button" class="btn btn-secondary btn-sm" id="btn-vault-audit">View Audit Trail</button>
        </div>
      </div>

      <div class="flex-between">
        <h2 class="card-title">Evidence Folders</h2>
        <div style="width:min(380px,100%);">
          <input id="vault-search" type="search" class="input" value="${esc(state.vault.query)}" placeholder="Search folders, evidence, or file names…" />
        </div>
      </div>

      <div class="folders-grid">
        ${folders
          .map(
            (fd) => `
          <button type="button" class="folder-card ${active && fd.id === active.id ? "selected" : ""}" data-folder-id="${esc(fd.id)}">
            <div class="folder-top">
              <span class="icon-tile" style="width:36px;height:36px;">${ICONS[fd.icon] || ICONS.vault}</span>
              <b class="truncate">${esc(fd.name)}</b>
              <span class="badge ${fd.verified ? "badge-emerald" : "badge-amber"}">${fd.verified ? "✓ Verified" : "● Review"}</span>
            </div>
            <p>${esc(fd.desc)}</p>
            <div class="folder-meta">
              <span>${fd.files.length} file(s) · ${fd.items} rec</span>
              <span>${fmtBytes(fd.bytes)}</span>
              <span>›</span>
            </div>
          </button>`
          )
          .join("")}
      </div>

      ${
        active
          ? `
        <section class="card highlight card-pad">
          <div class="flex-between">
            <div class="flex-gap">
              <span class="icon-tile">${ICONS[active.icon] || ICONS.vault}</span>
              <div>
                <div class="flex-gap">
                  <h2 class="card-title">${esc(active.name)}</h2>
                  <span class="badge ${active.verified ? "badge-emerald" : "badge-amber"}">${active.verified ? "✓ Verified" : "● Needs Review"}</span>
                </div>
                <p class="card-subtitle">${esc(active.desc)}</p>
              </div>
            </div>
            <span class="text-sm muted mono">${active.files.length} file(s) · ${active.items} items · ${fmtBytes(active.bytes)}</span>
          </div>

          <div class="tabs-bar">
            <button type="button" class="tab-btn ${state.vault.tab === "contents" ? "active" : ""}" data-vtab="contents">${ICONS.vault} Contents</button>
            <button type="button" class="tab-btn ${state.vault.tab === "recent" ? "active" : ""}" data-vtab="recent">${ICONS.timeline} Recent Files</button>
            <button type="button" class="tab-btn ${state.vault.tab === "integrity" ? "active" : ""}" data-vtab="integrity">${ICONS.audit} Details &amp; Integrity</button>
          </div>

          ${
            state.vault.tab === "integrity"
              ? `
            <div class="table-wrap">
              <table class="data-table">
                <thead><tr><th>ID</th><th>Filename</th><th>Size</th><th>SHA-256 Digest</th><th>Imported</th><th></th></tr></thead>
                <tbody>
                  ${active.files.length ? active.files.map((f) => `
                    <tr>
                      <td class="mono text-blue">${esc(f.id)}</td>
                      <td style="font-weight:600;">${esc(f.filename)}</td>
                      <td class="mono">${fmtBytes(f.size_bytes)}</td>
                      <td class="mono text-[11px] muted" style="word-break:break-all;">${esc(f.sha256)}</td>
                      <td class="mono text-[11px] muted">${esc(f.imported_at)}</td>
                      <td><button type="button" class="link-btn" data-inspect-file="${esc(f.id)}">Inspect →</button></td>
                    </tr>`).join("") : `<tr><td colspan="6" class="muted" style="text-align:center;padding:20px;">No files in this folder yet.</td></tr>`}
                </tbody>
              </table>
            </div>`
              : `
            <div class="grid-2">
              <div>
                <b style="font-size:13px;">Category Summary</b>
                <div class="subs-grid">
                  <div class="sub-card">${ICONS.vault}<b>Preserved</b><span>${active.files.length} originals</span></div>
                  <div class="sub-card">${ICONS.patterns}<b>Indexed</b><span>${active.items} records</span></div>
                  <div class="sub-card">${ICONS.audit}<b>Size</b><span>${fmtBytes(active.bytes)}</span></div>
                </div>
              </div>
              <div>
                <div class="flex-between"><b style="font-size:13px;">${state.vault.tab === "recent" ? "Recently Imported" : "Files in Folder"}</b><button type="button" class="link-btn" data-nav="search">Search All →</button></div>
                ${active.files.length
                  ? active.files.map((f) => `
                    <button type="button" class="file-row-card" data-inspect-file="${esc(f.id)}">
                      <span class="icon-tile" style="width:38px;height:38px;">${ICONS[active.icon] || ICONS.brief}</span>
                      <div class="body">
                        <b>${esc(f.filename)}</b>
                        <span class="text-xs muted">${esc(f.id)} · ${f.record_count} rec · ${fmtBytes(f.size_bytes)}</span>
                      </div>
                      <span class="badge badge-emerald">✓ Verified</span>
                    </button>`).join("")
                  : `<p class="text-xs muted" style="margin-top:12px;">No files imported into ${esc(active.name)} yet. Click <strong>Import Evidence</strong> to add exhibits.</p>`}
              </div>
            </div>`
          }
        </section>`
          : ""
      }
    </div>
  `;

  $("#btn-vault-import").addEventListener("click", openImportModal);
  $("#btn-vault-audit")?.addEventListener("click", () => navigate("audit"));
  $("#vault-search").addEventListener("input", (e) => {
    state.vault.query = e.target.value;
    clearTimeout(window.__vsTimer);
    window.__vsTimer = setTimeout(() => renderVault(main), 180);
  });
  $("#btn-verify-all-vault").addEventListener("click", async () => {
    try {
      const res = await api("/api/evidence/verify-all", { method: "POST", body: { case_id: state.caseId } });
      $("#vault-verify-banner").innerHTML = res.all_verified
        ? `<div class="alert alert-emerald">✓ All ${res.total_files} preserved evidence files match their recorded SHA-256 hashes (verified ${esc(res.verified_at)}).</div>`
        : `<div class="alert alert-danger">▲ Integrity mismatch detected! One or more preserved files failed SHA-256 verification.</div>`;
    } catch (err) {
      toast(err.message, "error");
    }
  });
  main.querySelectorAll("[data-folder-id]").forEach((btn) =>
    btn.addEventListener("click", () => {
      state.vault.selectedFolder = btn.dataset.folderId;
      renderVault(main);
    })
  );
  main.querySelectorAll("[data-vtab]").forEach((btn) =>
    btn.addEventListener("click", () => {
      state.vault.tab = btn.dataset.vtab;
      renderVault(main);
    })
  );
  main.querySelectorAll("[data-inspect-file]").forEach((btn) =>
    btn.addEventListener("click", () => openFileRecordsDrawer(btn.dataset.inspectFile))
  );
  main.querySelectorAll("[data-nav]").forEach((el) => el.addEventListener("click", () => navigate(el.dataset.nav)));
}

// =========================================================
// 4. INTELLIGENCE SEARCH (SQLite FTS5 + Multimodal Facets)
// =========================================================
async function renderSearch(main) {
  const s = state.search;
  main.innerHTML = `
    <div class="space-y-5">
      <div class="page-header">
        <div>
          <h1 class="page-title">Intelligence Search</h1>
          <p class="page-desc">SQLite FTS5 unicode61 full-text search across chats, ledgers, CDRs, emails, PDFs, image EXIF/OCR text, and voice-note transcripts. Every query is audit-logged.</p>
        </div>
      </div>

      <form id="search-form" class="card card-pad space-y-3">
        <div class="filter-bar">
          <input id="search-q" type="text" class="input search-input" value="${esc(s.q)}" placeholder='Try "neeli file", "नीली फाइल", "mithai", "TXN-99201", or "Nhava Sheva"…' />
          <select id="search-src" class="input">
            <option value="">All Sources</option>
            <option value="Messages" ${s.source_type === "Messages" ? "selected" : ""}>Messages</option>
            <option value="SMS / Tower" ${s.source_type === "SMS / Tower" ? "selected" : ""}>SMS / Tower</option>
            <option value="Ledger" ${s.source_type === "Ledger" ? "selected" : ""}>Ledger</option>
            <option value="Email" ${s.source_type === "Email" ? "selected" : ""}>Email</option>
            <option value="Media" ${s.source_type === "Media" ? "selected" : ""}>All Media (IMG/AUD/PDF)</option>
            <option value="Image" ${s.source_type === "Image" ? "selected" : ""}>Image (EXIF/OCR)</option>
            <option value="Voice Note" ${s.source_type === "Voice Note" ? "selected" : ""}>Voice Note (Transcript)</option>
            <option value="Document" ${s.source_type === "Document" ? "selected" : ""}>Document (PDF)</option>
          </select>
          <select id="search-lang" class="input">
            <option value="">All Languages</option>
            <option value="English" ${s.language === "English" ? "selected" : ""}>English</option>
            <option value="Hinglish (Code-Mixed)" ${s.language === "Hinglish (Code-Mixed)" ? "selected" : ""}>Hinglish (Code-Mixed)</option>
            <option value="Hindi (Devanagari)" ${s.language === "Hindi (Devanagari)" ? "selected" : ""}>Hindi (Devanagari)</option>
          </select>
          <button type="submit" class="btn btn-primary">Search FTS5</button>
        </div>

        <div class="flex-between">
          <div class="flex-gap" style="flex-wrap:wrap;">
            <label class="toggle-chip ${s.expand ? "checked" : ""}">
              <input id="search-expand" type="checkbox" ${s.expand ? "checked" : ""} />
              Expand Multilingual Synonyms
            </label>
            <label class="toggle-chip ${s.missing_tz ? "checked" : ""}">
              <input id="search-missing-tz" type="checkbox" ${s.missing_tz ? "checked" : ""} />
              Missing TZ Only
            </label>
            <label class="toggle-chip ${s.has_amount ? "checked" : ""}">
              <input id="search-amt" type="checkbox" ${s.has_amount ? "checked" : ""} />
              Has INR ₹
            </label>
            <label class="toggle-chip ${s.has_gps ? "checked" : ""}">
              <input id="search-gps" type="checkbox" ${s.has_gps ? "checked" : ""} />
              Geolocated Only
            </label>
          </div>
          <div class="flex-gap" style="flex-wrap:wrap;">
            <span class="text-[11px] muted-2">Quick:</span>
            ${["neeli file", "नीली फाइल", "mithai", "TXN-88421", "Nhava Sheva"]
              .map((q) => `<button type="button" class="rec-chip" data-quick-q="${esc(q)}">${esc(q)}</button>`)
              .join("")}
          </div>
        </div>
      </form>

      <div id="search-results-area"></div>
    </div>
  `;

  async function runQuery(logSearch = true) {
    const params = new URLSearchParams({
      case_id: state.caseId,
      q: state.search.q,
      source_type: state.search.source_type,
      language: state.search.language,
      missing_tz: state.search.missing_tz ? "1" : "0",
      has_amount: state.search.has_amount ? "1" : "0",
      has_gps: state.search.has_gps ? "1" : "0",
      expand: state.search.expand ? "true" : "false",
      log: logSearch ? "true" : "false",
    });
    const area = $("#search-results-area");
    area.innerHTML = `<div class="loading-state">Searching SQLite FTS5 index…</div>`;
    const res = await api(`/api/search?${params.toString()}`);
    const bySrc = {};
    res.results.forEach((r) => { bySrc[r.source_type] = (bySrc[r.source_type] || 0) + 1; });

    area.innerHTML = `
      <div class="space-y-3">
        <div class="flex-between text-xs muted">
          <div class="flex-gap" style="flex-wrap:wrap;">
            <span><strong style="color:var(--ink);">${res.count}</strong> matching records</span>
            ${Object.entries(bySrc).map(([k, v]) => `<span class="badge ${sourceBadgeClass(k)}">${esc(k)}: ${v}</span>`).join("")}
          </div>
          ${
            res.expanded_terms.length > 1
              ? `<span>Expanded: ${res.expanded_terms.map((t) => `<span class="rec-chip">${esc(t)}</span>`).join(" ")}</span>`
              : ""
          }
        </div>
        <div class="card list-divide">
          ${
            res.results.length
              ? res.results
                  .map(
                    (r) => `
              <button type="button" class="list-row-btn" data-rec-idx="${esc(r.id)}">
                <div class="flex-between text-xs">
                  <div class="flex-gap" style="flex-wrap:wrap;">
                    <span class="mono text-blue">${esc(r.id)}</span>
                    <span class="badge ${sourceBadgeClass(r.source_type)}">${esc(r.source_type)}</span>
                    <span class="badge badge-slate">${esc(r.language)}</span>
                    ${r.amount_inr ? `<span class="badge badge-emerald mono">₹${Number(r.amount_inr).toLocaleString("en-IN")}</span>` : ""}
                    ${r.missing_tz ? `<span class="badge badge-amber">Missing TZ</span>` : ""}
                  </div>
                  <span class="mono text-[11px] muted-2">${esc(fmtTimestamp(r.timestamp_utc, r.timestamp_raw, r.missing_tz))}</span>
                </div>
                <p style="margin-top:6px;font-size:13px;color:var(--ink-2);line-height:1.55;">${highlightTerms(r.content, res.expanded_terms)}</p>
                <p class="text-[11px] muted-2" style="margin-top:5px;">${esc(r.sender || "—")}${r.receiver ? ` → ${esc(r.receiver)}` : ""}${r.location ? ` · ${esc(r.location)}` : ""} · ${esc(r.evidence_filename)}</p>
              </button>`
                  )
                  .join("")
              : `<div class="card-pad text-sm muted">No matching records found. Try enabling multilingual synonym expansion or clearing filters.</div>`
          }
        </div>
      </div>
    `;
    const recMap = Object.fromEntries(res.results.map((r) => [r.id, r]));
    area.querySelectorAll("[data-rec-idx]").forEach((btn) =>
      btn.addEventListener("click", () => showRecordDrawer(recMap[btn.dataset.recIdx]))
    );
  }

  function syncSearchState() {
    state.search.q = $("#search-q").value.trim();
    state.search.source_type = $("#search-src").value;
    state.search.language = $("#search-lang").value;
    state.search.expand = $("#search-expand").checked;
    state.search.missing_tz = $("#search-missing-tz").checked;
    state.search.has_amount = $("#search-amt").checked;
    state.search.has_gps = $("#search-gps").checked;
  }

  $("#search-form").addEventListener("submit", (e) => {
    e.preventDefault();
    syncSearchState();
    runQuery(true);
  });
  ["#search-src", "#search-lang", "#search-expand", "#search-missing-tz", "#search-amt", "#search-gps"].forEach((id) =>
    $(id).addEventListener("change", () => {
      syncSearchState();
      $(id).closest(".toggle-chip")?.classList.toggle("checked", $(id).checked);
      runQuery(false);
    })
  );
  main.querySelectorAll("[data-quick-q]").forEach((btn) =>
    btn.addEventListener("click", () => {
      state.search.q = btn.dataset.quickQ;
      $("#search-q").value = btn.dataset.quickQ;
      runQuery(true);
    })
  );

  await runQuery(false);
}

// =========================================================
// 5. PATTERN LAB
// =========================================================
async function renderPatterns(main) {
  const [data, cwData] = await Promise.all([
    api(`/api/patterns?case_id=${encodeURIComponent(state.caseId)}`),
    api(`/api/patterns/codewords?case_id=${encodeURIComponent(state.caseId)}&min_hits=${state.patternMinHits}`),
  ]);
  const highCands = cwData.candidates.filter((x) => x.risk_band === "High").length;
  const newCands = cwData.candidates.filter((x) => !x.already_tracked).length;

  main.innerHTML = `
    <div class="space-y-6">
      <div class="page-header">
        <div>
          <h1 class="page-title">Pattern Lab</h1>
          <p class="page-desc">Cross-source clusters plus an offline <strong>Statistical Code-Word Radar</strong> scanning chats, ledgers, PDFs, image captions, and voice-note transcripts—zero hardcoded code words.</p>
        </div>
        <div class="flex-gap">
          <select id="pat-min-hits" class="input" style="width:auto;" aria-label="Minimum occurrences">
            <option value="2" ${state.patternMinHits === 2 ? "selected" : ""}>Min 2 hits</option>
            <option value="3" ${state.patternMinHits === 3 ? "selected" : ""}>Min 3 hits</option>
            <option value="4" ${state.patternMinHits === 4 ? "selected" : ""}>Min 4 hits</option>
          </select>
          <button type="button" id="btn-run-analysis" class="btn btn-primary">${ICONS.refresh} Re-Run Analyzer</button>
        </div>
      </div>

      <div class="stat-strip">
        <div class="stat-mini"><p class="stat-mini-label">Records Scanned</p><p class="stat-mini-val">${cwData.total_records_scanned}</p></div>
        <div class="stat-mini"><p class="stat-mini-label">High-Risk Candidates</p><p class="stat-mini-val text-red">${highCands}</p></div>
        <div class="stat-mini"><p class="stat-mini-label">Untracked Discoveries</p><p class="stat-mini-val text-amber">${newCands}</p></div>
        <div class="stat-mini"><p class="stat-mini-label">Pattern Clusters</p><p class="stat-mini-val text-blue">${data.clusters.length}</p></div>
      </div>

      <!-- Offline Statistical Code-Word Candidate Radar -->
      <div class="card" style="overflow:hidden;">
        <div class="card-header">
          <div>
            <h2 class="card-title">Candidate Code-Word Radar (Unsupervised Offline Scoring)</h2>
            <p class="card-subtitle">Scanned ${cwData.total_records_scanned} records · Baseline: ${cwData.baseline_inr_rate}% near INR/ledger, ${cwData.baseline_late_rate}% late-night (21:00–04:59)</p>
          </div>
          <span class="status-inline text-amber">${ICONS.alertTriangle} Statistical Candidates Only</span>
        </div>
        <div class="table-wrap">
          <table class="data-table">
            <thead>
              <tr>
                <th>Candidate Term</th>
                <th>Anomaly Score</th>
                <th>Hits / Sources</th>
                <th>±24h INR Lift</th>
                <th>Late-Night</th>
                <th>Cues</th>
                <th>Evidence &amp; Actions</th>
              </tr>
            </thead>
            <tbody>
              ${
                cwData.candidates.length
                  ? cwData.candidates
                      .map((cw) => {
                        const barColor = cw.risk_band === "High" ? "#f87171" : cw.risk_band === "Medium" ? "#fbbf24" : "#3b82f6";
                        const bd = cw.score_breakdown;
                        const tip = `Financial: ${bd.financial_proximity} | Sources: ${bd.source_spread} | Late-night: ${bd.late_night_ratio} | Cues: ${bd.cue_cooccurrence} | Group: ${bd.group_concentration}`;
                        return `
                  <tr>
                    <td>
                      <div class="flex-gap" style="flex-wrap:wrap;">
                        <strong style="color:var(--ink);">${esc(cw.term)}</strong>
                        ${cw.already_tracked ? `<span class="badge badge-blue">Tracked</span>` : `<span class="badge badge-amber">New</span>`}
                      </div>
                      <p class="text-[11px] muted-2" style="margin-top:3px;max-width:260px;">${esc(cw.rationale)}</p>
                    </td>
                    <td style="min-width:130px;" title="${esc(tip)}">
                      <div class="flex-between text-xs"><span class="mono" style="font-weight:600;color:${barColor}">${cw.score}</span><span class="text-[11px] muted">${esc(cw.risk_band)}</span></div>
                      <div class="bar-track"><div class="bar-fill" style="width:${cw.score}%;background:${barColor}"></div></div>
                    </td>
                    <td class="mono text-xs">${cw.hits} <span class="muted-2">/ ${cw.source_spread} src</span></td>
                    <td class="mono text-xs">${cw.inr_proximity_hits}/${cw.hits} <span class="muted-2">(${cw.inr_lift}×)</span></td>
                    <td class="mono text-xs">${cw.late_night_hits}/${cw.hits}</td>
                    <td class="mono text-xs">${cw.cue_hits}</td>
                    <td>
                      <div class="flex-gap" style="flex-wrap:wrap;margin-bottom:6px;">
                        ${cw.record_ids
                          .slice(0, 4)
                          .map((rid) => `<button type="button" class="rec-chip" data-pat-rec="${esc(rid)}">${esc(rid)}</button>`)
                          .join("")}
                      </div>
                      <div class="flex-gap" style="flex-wrap:wrap;">
                        <button type="button" class="btn btn-ghost btn-sm" data-cw-search="${esc(cw.term)}">Search FTS5</button>
                        <button type="button" class="btn btn-secondary btn-sm" data-cw-promote="${esc(cw.term)}">Promote to Lead</button>
                      </div>
                    </td>
                  </tr>`;
                      })
                      .join("")
                  : `<tr><td colspan="7" style="text-align:center;padding:24px;" class="muted">No recurring anomalous candidates detected yet. Import more chat/ledger records to scan.</td></tr>`
              }
            </tbody>
          </table>
        </div>
        <div style="padding:10px 18px;border-top:1px solid var(--border);font-size:11px;color:#94a3b8;">
          <strong>Important:</strong> High anomaly scores never prove guilt or covert intent. Every candidate requires human review of full context and benign explanations.
        </div>
      </div>

      <div class="grid-2">
        ${
          data.clusters.length
            ? data.clusters
                .map(
                  (c) => `
            <div class="card card-pad space-y-3">
              <div class="flex-between">
                <div class="flex-gap">
                  <span class="mono text-[11px] muted">${esc(c.id)}</span>
                  ${severityBadge(c.severity)}
                  <span class="badge ${c.status === "Verified Fact" ? "badge-emerald" : "badge-amber"}">${esc(c.status)}</span>
                </div>
                <span class="mono text-[11px] muted-2">${c.cross_source_matches} cross-source</span>
              </div>
              <h2 class="card-title">${esc(c.title)}</h2>
              <p class="text-xs" style="color:var(--ink-2);line-height:1.6;">${esc(c.summary)}</p>
              <div class="alert alert-amber" style="padding:8px 11px;font-size:11px;"><strong>Caveat:</strong> ${esc(c.rationale)}</div>
              <div class="flex-gap" style="flex-wrap:wrap;">
                ${(c.records || [])
                  .slice(0, 8)
                  .map((r) => `<button type="button" class="rec-chip" data-pat-rec="${esc(r.id)}">${esc(r.id)}</button>`)
                  .join("")}
                ${(c.records || []).length > 8 ? `<span class="text-[11px] muted-2">+${c.records.length - 8} more</span>` : ""}
              </div>
            </div>`
                )
                .join("")
            : `<div class="card card-pad text-sm muted">No pattern clusters detected for ${esc(state.caseId)} yet.</div>`
        }
      </div>
    </div>
  `;

  const recMap = {};
  data.clusters.forEach((c) => (c.records || []).forEach((r) => (recMap[r.id] = r)));
  cwData.candidates.forEach((cw) => (cw.records || []).forEach((r) => (recMap[r.id] = r)));
  const cwMap = Object.fromEntries(cwData.candidates.map((cw) => [cw.term, cw]));

  main.querySelectorAll("[data-pat-rec]").forEach((btn) =>
    btn.addEventListener("click", () => {
      const r = recMap[btn.dataset.patRec];
      if (r) showRecordDrawer(r);
    })
  );
  main.querySelectorAll("[data-cw-search]").forEach((btn) =>
    btn.addEventListener("click", () => {
      state.search.q = btn.dataset.cwSearch;
      navigate("search");
    })
  );
  main.querySelectorAll("[data-cw-promote]").forEach((btn) =>
    btn.addEventListener("click", async () => {
      const cw = cwMap[btn.dataset.cwPromote];
      if (!cw) return;
      try {
        const res = await api("/api/leads", {
          method: "POST",
          body: {
            case_id: state.caseId,
            title: `Review candidate phrase "${cw.term}" (anomaly score ${cw.score}/100)`,
            priority: cw.risk_band,
            rationale: `Unsupervised offline radar flagged "${cw.term}": ${cw.rationale}.`,
            recommended_action: `Inspect all ${cw.hits} linked records in full conversation context and check for alternative operational meanings.`,
            supporting_record_ids: cw.record_ids,
            alternative_explanation: cw.alternative_explanation,
          },
        });
        toast(`Promoted "${cw.term}" to ${res.lead.id} (audit-logged)`, "success");
      } catch (err) {
        toast(err.message, "error");
      }
    })
  );

  $("#pat-min-hits").addEventListener("change", (e) => {
    state.patternMinHits = Number(e.target.value) || 2;
    renderCurrentView();
  });

  $("#btn-run-analysis").addEventListener("click", async () => {
    try {
      const res = await api("/api/patterns/analyze", { method: "POST", body: { case_id: state.caseId } });
      toast(`Analysis complete: ${res.total_clusters} clusters, ${res.total_conflicts} conflicts (${res.new_conflicts_detected} new).`, "success");
      renderCurrentView();
    } catch (err) {
      toast(err.message, "error");
    }
  });
}

// =========================================================
// 6. TIMELINE (Interactive Scrubber + Expand + Month Groups)
// =========================================================
function _haversineKmJs(lat1, lon1, lat2, lon2) {
  const R = 6371, r = (d) => d * Math.PI / 180;
  const p1 = r(lat1), p2 = r(lat2), dp = r(lat2 - lat1), dl = r(lon2 - lon1);
  const a = Math.sin(dp / 2) ** 2 + Math.cos(p1) * Math.cos(p2) * Math.sin(dl / 2) ** 2;
  return R * 2 * Math.atan2(Math.sqrt(a), Math.sqrt(1 - a));
}

function _parseUtcMs(ts) {
  if (!ts) return null;
  const m = String(ts).match(/^(\d{4})-(\d{2})-(\d{2}) (\d{2}):(\d{2}):(\d{2})/);
  if (!m) return null;
  return Date.UTC(+m[1], +m[2] - 1, +m[3], +m[4], +m[5], +m[6]);
}

async function renderTimeline(main) {
  const t = state.timeline;
  const params = new URLSearchParams({
    case_id: state.caseId,
    only_conflicts: t.only_conflicts ? "1" : "0",
    only_missing_tz: t.only_missing_tz ? "1" : "0",
    source_type: t.source_type === "Media" ? "" : t.source_type,
  });
  const data = await api(`/api/timeline?${params.toString()}`);

  let events = data.events;
  if (t.source_type === "Media") {
    events = events.filter((e) => ["Image", "Voice Note", "Document", "Video"].includes(e.source_type));
  }
  if (t.q && t.q.trim()) {
    const ql = t.q.trim().toLowerCase();
    events = events.filter((e) =>
      `${e.content} ${e.sender} ${e.location} ${e.record_ref} ${e.source_type}`.toLowerCase().includes(ql)
    );
  }

  if (t.stepIdx >= events.length) t.stepIdx = Math.max(0, events.length - 1);
  const activeEv = events[t.stepIdx] || null;
  const prevEv = t.stepIdx > 0 ? events[t.stepIdx - 1] : null;
  let deltaText = "Start of timeline";
  if (activeEv && prevEv) {
    const msA = _parseUtcMs(prevEv.timestamp_utc), msB = _parseUtcMs(activeEv.timestamp_utc);
    const parts = [];
    if (msA != null && msB != null) {
      const mins = Math.round((msB - msA) / 60000);
      parts.push(mins >= 1440 ? `+${(mins / 1440).toFixed(1)}d` : mins >= 60 ? `+${(mins / 60).toFixed(1)}h` : `+${mins}m`);
    }
    if (prevEv.lat != null && activeEv.lat != null) {
      const km = _haversineKmJs(prevEv.lat, prevEv.lon, activeEv.lat, activeEv.lon);
      if (km >= 1) parts.push(`${km.toFixed(1)} km jump`);
    }
    deltaText = parts.length ? parts.join(" · ") : "Same location/window";
  }

  const missingCount = events.filter((e) => e.missing_tz).length;
  const mediaCount = events.filter((e) => ["Image", "Voice Note", "Document", "Video"].includes(e.source_type)).length;
  const inrCount = events.filter((e) => e.amount_inr != null).length;

  const groups = [];
  let lastKey = null;
  events.forEach((ev, idx) => {
    const mk = ev.month_key || "Undated";
    if (mk !== lastKey) {
      groups.push({ month_key: mk, items: [] });
      lastKey = mk;
    }
    groups[groups.length - 1].items.push({ ev, idx });
  });

  main.innerHTML = `
    <div class="space-y-4">
      <div class="page-header">
        <div>
          <h1 class="page-title">Timeline</h1>
          <p class="page-desc">Interactive chronological reconstruction across all sources (${esc(state.settings.display_timezone)}). Scrub, play step-by-step, or click any row to inspect inline.</p>
        </div>
      </div>

      <div class="stat-strip">
        <div class="stat-mini"><p class="stat-mini-label">Events Shown</p><p class="stat-mini-val">${events.length}</p></div>
        <div class="stat-mini"><p class="stat-mini-label">Conflicts Flagged</p><p class="stat-mini-val text-red">${data.conflicts.length}</p></div>
        <div class="stat-mini"><p class="stat-mini-label">Missing TZ Offset</p><p class="stat-mini-val text-amber">${missingCount}</p></div>
        <div class="stat-mini"><p class="stat-mini-label">Media / INR Refs</p><p class="stat-mini-val" style="color:var(--purple)">${mediaCount} <span class="muted-2" style="font-size:13px">/ ${inrCount}</span></p></div>
      </div>

      ${events.length ? `
      <section class="tl-player">
        <div class="tl-player-top">
          <button type="button" id="tl-prev" class="btn btn-secondary btn-sm">◀ Prev</button>
          <button type="button" id="tl-play" class="btn btn-primary btn-sm">${t.playing ? `${ICONS.pause} Pause` : `${ICONS.play} Play`}</button>
          <button type="button" id="tl-next" class="btn btn-secondary btn-sm">Next ▶</button>
          <input id="tl-scrubber" type="range" class="tl-slider" min="0" max="${Math.max(0, events.length - 1)}" value="${t.stepIdx}" aria-label="Scrub timeline event" />
          <span class="mono text-xs muted">${t.stepIdx + 1} / ${events.length}</span>
        </div>
        ${activeEv ? `
        <div class="tl-spotlight">
          <div class="min-w-0">
            <span class="mono" style="font-weight:700;color:var(--blue);">${esc(activeEv.id)}</span> ·
            <span class="mono text-xs">${esc(fmtTimestamp(activeEv.timestamp_utc, activeEv.timestamp_raw, activeEv.missing_tz))}</span> ·
            <strong>${esc(activeEv.sender || "—")}</strong>${activeEv.location ? ` (${esc(activeEv.location)})` : ""}
            <span class="badge ${sourceBadgeClass(activeEv.source_type)}" style="margin-left:6px;">${esc(deltaText)}</span>
          </div>
          <div class="flex-gap">
            <button type="button" class="btn btn-secondary btn-sm" id="tl-spot-inspect">Inspect Exhibit</button>
            ${activeEv.location ? `<button type="button" class="btn btn-ghost btn-sm" id="tl-spot-geo">Show on Geo</button>` : ""}
          </div>
        </div>` : ""}
      </section>` : ""}

      <div class="card card-pad filter-bar">
        <input id="tl-q" type="text" class="input search-input" value="${esc(t.q)}" placeholder="Filter timeline by keyword, sender, city, or file…" />
        <label class="toggle-chip ${t.only_conflicts ? "checked" : ""}">
          <input id="tl-conflicts" type="checkbox" ${t.only_conflicts ? "checked" : ""} />
          Conflicts Only
        </label>
        <label class="toggle-chip ${t.only_missing_tz ? "checked" : ""}">
          <input id="tl-tz" type="checkbox" ${t.only_missing_tz ? "checked" : ""} />
          Missing TZ
        </label>
        <select id="tl-src" class="input" style="width:auto;">
          <option value="">All Sources</option>
          <option value="Messages" ${t.source_type === "Messages" ? "selected" : ""}>Messages</option>
          <option value="SMS / Tower" ${t.source_type === "SMS / Tower" ? "selected" : ""}>SMS / Tower</option>
          <option value="Ledger" ${t.source_type === "Ledger" ? "selected" : ""}>Ledger</option>
          <option value="Email" ${t.source_type === "Email" ? "selected" : ""}>Email</option>
          <option value="Media" ${t.source_type === "Media" ? "selected" : ""}>Media (IMG/AUD/PDF)</option>
        </select>
      </div>

      ${groups.length > 1 ? `
      <div class="pill-bar">
        <span class="text-xs muted" style="font-weight:600;">Jump to month:</span>
        ${groups.map((g) => `<button type="button" class="filter-pill" data-tl-month="${esc(g.month_key)}">${esc(g.month_key)} (${g.items.length})</button>`).join("")}
      </div>` : ""}

      ${data.conflicts
        .map(
          (c) => `
        <div class="alert alert-danger flex-between">
          <div>
            <strong>${ICONS.alertTriangle} ${esc(c.title)}:</strong> ${esc(c.description)}
            <div style="margin-top:4px;opacity:0.9;"><em>Alternative explanation:</em> ${esc(c.alternative_explanation)}</div>
          </div>
          <button type="button" class="btn btn-danger btn-sm" id="tl-focus-conflict">Spotlight Pair</button>
        </div>`
        )
        .join("")}

      <div class="card" style="overflow:hidden;">
        ${
          groups.length
            ? groups
                .map(
                  (grp) => `
              <div id="tl-grp-${esc(grp.month_key)}" class="timeline-month-hdr">
                <span>${esc(grp.month_key)}</span>
                <span class="mono">${grp.items.length} event(s)</span>
              </div>
              ${grp.items
                .map(({ ev, idx }) => {
                  const isMedia = ["Image", "Voice Note", "Document", "Video"].includes(ev.source_type);
                  const isStep = idx === t.stepIdx;
                  const isExp = t.expandedId === ev.id;
                  return `
                <div class="timeline-item ${ev.in_conflict ? "is-conflict" : ""} ${isStep ? "is-active-step" : ""}" data-tl-row="${idx}" data-tl-id="${esc(ev.id)}">
                  <div>
                    <p class="mono text-xs" style="font-weight:600;color:${ev.in_conflict ? "var(--red)" : "var(--ink)"}">${esc(fmtTimestamp(ev.timestamp_utc, ev.timestamp_raw, ev.missing_tz))}</p>
                    <p class="text-[11px] muted" style="margin-top:2px;">${esc(ev.source_type)} · ${esc(ev.record_ref)}</p>
                  </div>
                  <div class="timeline-dot-col">
                    <div class="timeline-dot ${ev.in_conflict ? "conflict" : isMedia ? "media" : ev.missing_tz ? "missing" : ""}"></div>
                    <div class="timeline-line"></div>
                  </div>
                  <div class="min-w-0">
                    <div class="flex-between" style="margin-bottom:4px;">
                      <div class="flex-gap" style="flex-wrap:wrap;">
                        <button type="button" class="rec-chip ${ev.in_conflict ? "conflict" : ""}" data-tl-rec="${esc(ev.id)}">${esc(ev.id)}</button>
                        <span class="badge ${sourceBadgeClass(ev.source_type)}">${esc(ev.source_type)}</span>
                        <span class="text-xs" style="font-weight:600;color:var(--ink);">${esc(ev.sender || "—")}</span>
                        ${ev.location ? `<span class="text-[11px] muted">${esc(ev.location)}</span>` : ""}
                      </div>
                      <div class="flex-gap" style="flex-wrap:wrap;">
                        ${ev.amount_inr ? `<span class="badge badge-emerald mono">₹${Number(ev.amount_inr).toLocaleString("en-IN")}</span>` : ""}
                        ${ev.in_conflict ? `<span class="badge badge-red">Conflict</span>` : ""}
                        ${ev.missing_tz ? `<span class="badge badge-amber">Missing TZ</span>` : ""}
                      </div>
                    </div>
                    <p class="text-xs" style="color:var(--ink-2);line-height:1.55;">${esc(ev.content)}</p>
                    ${isExp ? `
                      <div class="tl-expand-body">
                        <span class="mono">Hash: ${esc((ev.record_hash || "").slice(0, 18))}… · File: ${esc(ev.evidence_file_id)} · Lang: ${esc(ev.language)}</span>
                        <div class="flex-gap">
                          <button type="button" class="btn btn-secondary btn-sm" data-tl-rec="${esc(ev.id)}">Open Full Drawer</button>
                          ${ev.location ? `<button type="button" class="btn btn-ghost btn-sm" data-tl-geo="${esc(ev.location)}">Geo Pin →</button>` : ""}
                          <button type="button" class="btn btn-ghost btn-sm" data-tl-search="${esc(ev.sender || ev.location || "")}">Find Related</button>
                        </div>
                      </div>` : ""}
                  </div>
                </div>`;
                })
                .join("")}`
                )
                .join("")
            : `<div class="card-pad text-sm muted">No timeline events match the selected filter.</div>`
        }
      </div>
    </div>
  `;

  const recMap = Object.fromEntries(events.map((e) => [e.id, e]));
  main.querySelectorAll("[data-tl-rec]").forEach((btn) =>
    btn.addEventListener("click", (e) => {
      e.stopPropagation();
      showRecordDrawer(recMap[btn.dataset.tlRec]);
    })
  );
  main.querySelectorAll("[data-tl-geo]").forEach((btn) =>
    btn.addEventListener("click", (e) => {
      e.stopPropagation();
      state.selectedGeoLoc = btn.dataset.tlGeo;
      navigate("geo");
    })
  );
  main.querySelectorAll("[data-tl-search]").forEach((btn) =>
    btn.addEventListener("click", (e) => {
      e.stopPropagation();
      state.search.q = btn.dataset.tlSearch;
      navigate("search");
    })
  );
  main.querySelectorAll("[data-tl-row]").forEach((row) =>
    row.addEventListener("click", () => {
      const idx = Number(row.dataset.tlRow);
      const id = row.dataset.tlId;
      t.stepIdx = idx;
      t.expandedId = t.expandedId === id ? "" : id;
      renderTimeline(main);
    })
  );
  main.querySelectorAll("[data-tl-month]").forEach((btn) =>
    btn.addEventListener("click", () => {
      const el = document.getElementById(`tl-grp-${btn.dataset.tlMonth}`);
      el?.scrollIntoView({ behavior: "smooth", block: "start" });
    })
  );

  $("#tl-prev")?.addEventListener("click", () => {
    t.stepIdx = Math.max(0, t.stepIdx - 1);
    t.expandedId = events[t.stepIdx]?.id || "";
    renderTimeline(main);
  });
  $("#tl-next")?.addEventListener("click", () => {
    t.stepIdx = Math.min(events.length - 1, t.stepIdx + 1);
    t.expandedId = events[t.stepIdx]?.id || "";
    renderTimeline(main);
  });
  $("#tl-scrubber")?.addEventListener("input", (e) => {
    t.stepIdx = Number(e.target.value);
    t.expandedId = events[t.stepIdx]?.id || "";
    renderTimeline(main);
  });
  $("#tl-play")?.addEventListener("click", () => {
    t.playing = !t.playing;
    if (window.__tlPlayTimer) { clearInterval(window.__tlPlayTimer); window.__tlPlayTimer = null; }
    if (t.playing && events.length > 1) {
      window.__tlPlayTimer = setInterval(() => {
        if (state.view !== "timeline") { clearInterval(window.__tlPlayTimer); window.__tlPlayTimer = null; t.playing = false; return; }
        t.stepIdx = (t.stepIdx + 1) % events.length;
        t.expandedId = events[t.stepIdx]?.id || "";
        renderTimeline(main);
      }, 1400);
    }
    renderTimeline(main);
  });
  $("#tl-spot-inspect")?.addEventListener("click", () => activeEv && showRecordDrawer(activeEv));
  $("#tl-spot-geo")?.addEventListener("click", () => {
    if (activeEv?.location) { state.selectedGeoLoc = activeEv.location; navigate("geo"); }
  });
  $("#tl-focus-conflict")?.addEventListener("click", () => {
    t.only_conflicts = true;
    t.stepIdx = 0;
    renderCurrentView();
  });
  $("#tl-q").addEventListener("input", (e) => {
    t.q = e.target.value;
    clearTimeout(window.__tlTimer);
    window.__tlTimer = setTimeout(renderCurrentView, 260);
  });
  $("#tl-conflicts").addEventListener("change", (e) => { t.only_conflicts = e.target.checked; renderCurrentView(); });
  $("#tl-tz").addEventListener("change", (e) => { t.only_missing_tz = e.target.checked; renderCurrentView(); });
  $("#tl-src").addEventListener("change", (e) => { t.source_type = e.target.value; renderCurrentView(); });
}

// =========================================================
// 7. LINK ANALYSIS (Dynamic Media Nodes + Focus Highlight)
// =========================================================
async function renderLinks(main) {
  const data = await api(`/api/links?case_id=${encodeURIComponent(state.caseId)}`);
  const types = ["All", ...new Set(data.entities.map((e) => e.entity_type))];
  if (!types.includes(state.linkTypeFilter)) state.linkTypeFilter = "All";
  if (!data.entities.some((e) => e.id === state.selectedEntityId) && data.entities.length) {
    state.selectedEntityId = data.entities[0].id;
  }
  const selected = data.entities.find((e) => e.id === state.selectedEntityId);
  const connectedEdges = selected
    ? data.edges.filter((ed) => ed.source_id === selected.id || ed.target_id === selected.id)
    : [];

  main.innerHTML = `
    <div class="space-y-5">
      <div class="page-header">
        <div>
          <h1 class="page-title">Link Analysis</h1>
          <p class="page-desc">Interactive entity network across persons, phrases (including auto-discovered candidates), media exhibits, SIMs, accounts, and locations. Click any node to spotlight connections.</p>
        </div>
        <div class="pill-bar">
          ${types
            .map(
              (ty) => `<button type="button" class="filter-pill ${state.linkTypeFilter === ty ? "active" : ""}" data-link-type="${esc(ty)}">${esc(ty)}</button>`
            )
            .join("")}
        </div>
      </div>

      <div class="grid-12">
        <div class="card card-pad col-span-8">
          <div id="link-graph-container"></div>
        </div>
        <div class="card card-pad col-span-4 space-y-4">
          ${
            selected
              ? `
            <div>
              <div class="flex-between">
                <span class="badge badge-blue">${esc(selected.entity_type)}</span>
                <span class="mono text-[11px] muted">${connectedEdges.length} connection(s)</span>
              </div>
              <h2 class="card-title" style="margin-top:8px;">${esc(selected.label)}</h2>
              <p class="text-xs muted">${esc(selected.role)}</p>
            </div>
            <div>
              <p class="field-label" style="margin-bottom:6px;">Linked Evidence (${(selected.records || []).length})</p>
              <div class="space-y-3" style="max-height:340px;overflow-y:auto;">
                ${(selected.records || [])
                  .map(
                    (r) => `
                  <button type="button" class="card card-pad" style="width:100%;text-align:left;padding:10px 12px;background:#f8fbff;" data-link-rec="${esc(r.id)}">
                    <div class="flex-between text-[11px] mono">
                      <span class="text-blue">${esc(r.id)}</span>
                      <span class="badge ${sourceBadgeClass(r.source_type)}">${esc(r.source_type)}</span>
                    </div>
                    <p class="text-xs" style="margin-top:4px;color:var(--ink-2);">${esc(r.content)}</p>
                  </button>`
                  )
                  .join("")}
              </div>
            </div>`
              : `<p class="text-sm muted">Select a node in the graph to inspect linked evidence.</p>`
          }
        </div>
      </div>
    </div>
  `;

  renderLinkGraph(
    $("#link-graph-container"),
    data.entities,
    data.edges,
    (id) => {
      state.selectedEntityId = id;
      renderLinks(main);
    },
    state.selectedEntityId,
    state.linkTypeFilter
  );

  main.querySelectorAll("[data-link-type]").forEach((btn) =>
    btn.addEventListener("click", () => {
      state.linkTypeFilter = btn.dataset.linkType;
      renderLinks(main);
    })
  );
  if (selected) {
    const recMap = Object.fromEntries((selected.records || []).map((r) => [r.id, r]));
    main.querySelectorAll("[data-link-rec]").forEach((btn) =>
      btn.addEventListener("click", () => showRecordDrawer(recMap[btn.dataset.linkRec]))
    );
  }
}

// =========================================================
// 8. LEADS (Explainable Human-in-the-Loop)
// =========================================================
async function renderLeads(main) {
  const qs = new URLSearchParams({ case_id: state.caseId });
  if (state.leadStatusFilter) qs.set("status", state.leadStatusFilter);
  const data = await api(`/api/leads?${qs.toString()}`);

  const allRecMap = {};
  data.leads.forEach((l) => {
    (l.supporting_records || []).forEach((r) => (allRecMap[r.id] = r));
    (l.contradictory_records || []).forEach((r) => (allRecMap[r.id] = r));
  });

  main.innerHTML = `
    <div class="space-y-5">
      <div class="page-header">
        <div>
          <h1 class="page-title">Explainable Leads</h1>
          <p class="page-desc">Every lead pairs supporting evidence with contradictory/qualifying evidence and alternative explanations for human review. Status updates are audit-logged.</p>
        </div>
        <select id="lead-filter" class="input" style="width:auto;">
          <option value="">All Statuses</option>
          <option value="Pending Review" ${state.leadStatusFilter === "Pending Review" ? "selected" : ""}>Pending Review</option>
          <option value="Accepted for Follow-Up" ${state.leadStatusFilter === "Accepted for Follow-Up" ? "selected" : ""}>Accepted for Follow-Up</option>
          <option value="Needs Verification" ${state.leadStatusFilter === "Needs Verification" ? "selected" : ""}>Needs Verification</option>
          <option value="Dismissed" ${state.leadStatusFilter === "Dismissed" ? "selected" : ""}>Dismissed</option>
        </select>
      </div>

      <div class="space-y-4">
        ${
          data.leads.length
            ? data.leads
                .map(
                  (l) => `
            <div class="card card-pad space-y-4">
              <div class="flex-between">
                <div class="flex-gap" style="flex-wrap:wrap;">
                  <span class="mono text-xs muted">${esc(l.id)}</span>
                  ${severityBadge(l.priority)}
                  <span class="badge badge-slate">${esc(l.status)}</span>
                  <span class="status-inline text-amber">${ICONS.alertTriangle} ${esc(l.epistemic_label)}</span>
                </div>
                ${l.reviewed_by ? `<span class="text-[11px] muted-2">Reviewed by ${esc(l.reviewed_by)} · ${esc(l.reviewed_at)}</span>` : ""}
              </div>

              <div>
                <h2 style="font-size:15px;font-weight:600;color:var(--ink);">${esc(l.title)}</h2>
                <p class="text-xs muted" style="margin-top:5px;line-height:1.6;">${esc(l.rationale)}</p>
              </div>

              <div class="grid-2">
                <div style="padding:12px;border-radius:6px;background:#f8fbff;border:1px solid var(--border);">
                  <p class="field-label text-amber">Supporting Evidence (${(l.supporting_records || []).length})</p>
                  <div class="flex-gap" style="flex-wrap:wrap;margin-top:8px;">
                    ${(l.supporting_record_ids || [])
                      .map((rid) => `<button type="button" class="rec-chip" data-lead-rec="${esc(rid)}">${esc(rid)}</button>`)
                      .join("") || `<span class="text-[11px] muted-2">None attached</span>`}
                  </div>
                </div>
                <div style="padding:12px;border-radius:6px;background:#f8fbff;border:1px solid var(--border);">
                  <p class="field-label text-emerald">Contradictory / Qualifying (${(l.contradictory_records || []).length})</p>
                  <div class="flex-gap" style="flex-wrap:wrap;margin-top:8px;">
                    ${(l.contradictory_record_ids || [])
                      .map((rid) => `<button type="button" class="rec-chip contra" data-lead-rec="${esc(rid)}">${esc(rid)}</button>`)
                      .join("") || `<span class="text-[11px] muted-2">None attached</span>`}
                  </div>
                </div>
              </div>

              <div class="alert alert-amber" style="font-size:12px;">
                <strong>Alternative Explanation:</strong> ${esc(l.alternative_explanation)}<br/>
                <strong>Recommended Next Step:</strong> ${esc(l.recommended_action)}
              </div>

              <form class="lead-review-form flex-gap" data-lead-id="${esc(l.id)}" style="flex-wrap:wrap;align-items:flex-end;">
                <label class="field" style="min-width:200px;">
                  <span class="field-label">Human Review Decision</span>
                  <select name="status" class="input">
                    ${["Pending Review", "Accepted for Follow-Up", "Needs Verification", "Dismissed"]
                      .map((st) => `<option value="${st}" ${l.status === st ? "selected" : ""}>${st}</option>`)
                      .join("")}
                  </select>
                </label>
                <label class="field" style="flex:1;min-width:220px;">
                  <span class="field-label">Reviewer Notes</span>
                  <input name="reviewer_notes" class="input" value="${esc(l.reviewer_notes || "")}" placeholder="Record human reasoning, verification step, or caveat…" />
                </label>
                <button type="submit" class="btn btn-primary">Save Review</button>
              </form>
            </div>`
                )
                .join("")
            : `<div class="card card-pad text-sm muted">No leads match the selected status filter.</div>`
        }
      </div>
    </div>
  `;

  $("#lead-filter").addEventListener("change", (e) => {
    state.leadStatusFilter = e.target.value;
    renderCurrentView();
  });
  main.querySelectorAll("[data-lead-rec]").forEach((btn) =>
    btn.addEventListener("click", () => {
      const r = allRecMap[btn.dataset.leadRec];
      if (r) showRecordDrawer(r);
    })
  );
  main.querySelectorAll(".lead-review-form").forEach((form) =>
    form.addEventListener("submit", async (e) => {
      e.preventDefault();
      const lid = form.dataset.leadId;
      const fd = new FormData(form);
      try {
        await api(`/api/leads/${encodeURIComponent(lid)}`, {
          method: "PATCH",
          body: { status: fd.get("status"), reviewer_notes: fd.get("reviewer_notes") },
        });
        toast(`Saved review for ${lid} (audit-logged)`, "success");
        renderCurrentView();
      } catch (err) {
        toast(err.message, "error");
      }
    })
  );
}

// =========================================================
// 9. GEO INTELLIGENCE (Interactive Google-Maps-Style Map)
// =========================================================
async function renderGeo(main) {
  const data = await api(`/api/geo?case_id=${encodeURIComponent(state.caseId)}`);
  if (!data.locations.some((l) => l.location === state.selectedGeoLoc) && data.locations.length) {
    state.selectedGeoLoc = data.locations[0].location;
  }
  const activeLoc = data.locations.find((l) => l.location === state.selectedGeoLoc);

  main.innerHTML = `
    <div class="space-y-4">
      <div class="page-header">
        <div>
          <h1 class="page-title">Geo Intelligence</h1>
          <p class="page-desc">${esc(state.caseId)} · Drag to pan, scroll/pinch to zoom, double-click to zoom in. Switch between air-gapped <strong>Offline Vector</strong>, <strong>Street (OSM)</strong>, and <strong>Satellite</strong>.</p>
        </div>
        <div class="flex-gap" style="flex-wrap:wrap;">
          <label class="toggle-chip ${state.geoShowTrack ? "checked" : ""}">
            <input id="geo-track-toggle" type="checkbox" ${state.geoShowTrack ? "checked" : ""} />
            Recent event track
          </label>
          <button type="button" id="geo-pulse-btn" class="btn btn-secondary btn-sm">${state.geoView.paused ? "Resume Pulse" : "Pause Pulse"}</button>
        </div>
      </div>

      <div class="pill-bar">
        ${data.locations
          .map(
            (l) => `<button type="button" class="filter-pill ${l.location === state.selectedGeoLoc ? "active" : ""}" data-geo-pill="${esc(l.location)}">${esc(l.location)} (${l.count})</button>`
          )
          .join("")}
      </div>

      ${data.conflicts
        .map(
          (c) => `
        <div class="alert alert-danger">
          <strong>${ICONS.alertTriangle} ${esc(c.title)}:</strong> ${esc(c.description)}
          <div style="margin-top:3px;"><em>Alternative explanation:</em> ${esc(c.alternative_explanation)}</div>
        </div>`
        )
        .join("")}

      <div class="grid-12">
        <div class="col-span-8">
          <div id="geo-map-container"></div>
          <div class="flex-between text-xs muted" style="margin-top:8px;padding:0 4px;">
            <span><span style="display:inline-block;width:9px;height:9px;border-radius:50%;background:#dc2626;margin-right:4px"></span>Conflict &nbsp; <span style="display:inline-block;width:9px;height:9px;border-radius:50%;background:#2563eb;margin-right:4px"></span>CDR / Log &nbsp; <span style="display:inline-block;width:9px;height:9px;border-radius:50%;background:#7c3aed;margin-right:4px"></span>EXIF / Media</span>
            <span class="mono">Offline-first · optional online tiles</span>
          </div>
        </div>

        <div class="card card-pad col-span-4 space-y-3" style="max-height:515px;display:flex;flex-direction:column;">
          ${
            activeLoc
              ? `
            <div style="flex-shrink:0;">
              <div class="flex-between">
                <h2 class="card-title">${esc(activeLoc.location)}</h2>
                <button type="button" class="link-btn" id="geo-fly-btn">Center →</button>
              </div>
              <p class="mono text-[11px] muted">${activeLoc.lat.toFixed(4)}°N, ${activeLoc.lon.toFixed(4)}°E · ${activeLoc.count} event(s)</p>
              ${/pune|nhava sheva|jnpt/i.test(activeLoc.location) ? `<span class="badge badge-red" style="margin-top:6px;">INCIDENT</span>` : ""}
            </div>
            <div class="space-y-3" style="overflow-y:auto;flex:1;padding-right:2px;">
              ${activeLoc.records
                .map(
                  (r) => `
                <button type="button" class="card card-pad" style="width:100%;text-align:left;padding:11px 13px;background:#f8fbff;" data-geo-rec="${esc(r.id)}">
                  <div class="flex-between text-[11px] mono">
                    <span class="badge ${sourceBadgeClass(r.source_type)}">${esc(r.source_type)}</span>
                    <span class="muted">${esc(fmtTimestamp(r.timestamp_utc, r.timestamp_raw, r.missing_tz))}</span>
                  </div>
                  <p class="text-xs" style="margin-top:6px;color:var(--ink);line-height:1.5;">${esc(r.content)}</p>
                </button>`
                )
                .join("")}
            </div>`
              : `<p class="text-sm muted">No geolocated records in this case.</p>`
          }
        </div>
      </div>
    </div>
  `;

  mountInteractiveMap($("#geo-map-container"), {
    locations: data.locations,
    conflicts: data.conflicts,
    events: data.events,
    selectedLoc: state.selectedGeoLoc,
    showTrack: state.geoShowTrack,
    viewState: state.geoView,
    onSelectLocation: (loc) => {
      state.selectedGeoLoc = loc;
      const found = data.locations.find((l) => l.location === loc);
      if (found) { state.geoView.lat = found.lat; state.geoView.lon = found.lon; }
      renderGeo(main);
    },
    onViewChange: (vp) => { state.geoView = vp; },
  });

  $("#geo-track-toggle").addEventListener("change", (e) => { state.geoShowTrack = e.target.checked; renderGeo(main); });
  $("#geo-pulse-btn").addEventListener("click", () => { state.geoView.paused = !state.geoView.paused; renderGeo(main); });
  $("#geo-fly-btn")?.addEventListener("click", () => {
    if (activeLoc) {
      state.geoView.lat = activeLoc.lat;
      state.geoView.lon = activeLoc.lon;
      state.geoView.zoom = Math.max(state.geoView.zoom, 10.5);
      renderGeo(main);
    }
  });
  main.querySelectorAll("[data-geo-pill]").forEach((btn) =>
    btn.addEventListener("click", () => {
      const locName = btn.dataset.geoPill;
      state.selectedGeoLoc = locName;
      const found = data.locations.find((l) => l.location === locName);
      if (found) {
        state.geoView.lat = found.lat;
        state.geoView.lon = found.lon;
        if (state.geoView.zoom < 7.5) state.geoView.zoom = 9.2;
      }
      renderGeo(main);
    })
  );
  if (activeLoc) {
    const recMap = Object.fromEntries(activeLoc.records.map((r) => [r.id, r]));
    main.querySelectorAll("[data-geo-rec]").forEach((btn) =>
      btn.addEventListener("click", () => showRecordDrawer(recMap[btn.dataset.geoRec]))
    );
  }
}

// =========================================================
// 10. CASE BRIEF
// =========================================================
async function renderBrief(main) {
  const data = await api(`/api/brief?case_id=${encodeURIComponent(state.caseId)}`);
  const { dashboard: dash, evidence_files, patterns, conflicts, leads } = data;
  const c = dash.case;

  main.innerHTML = `
    <div class="space-y-5">
      <div class="page-header">
        <div>
          <div class="page-meta">
            <span class="mono">${esc(c.id)}</span>·<span>${esc(c.classification)}</span>·<span>Generated ${esc(data.generated_at)}</span>
          </div>
          <h1 class="page-title">Investigative Case Brief — ${esc(c.title)}</h1>
          <p class="page-desc">Structured summary separating Verified Facts (hashes, counts, raw logs) from Hypotheses (pattern clusters and leads awaiting human review).</p>
        </div>
        <div class="flex-gap no-print" style="flex-wrap:wrap;">
          <button type="button" id="btn-brief-print" class="btn btn-secondary">${ICONS.printer} Print / PDF</button>
          <a class="btn btn-secondary" href="/api/export/brief.md?case_id=${encodeURIComponent(state.caseId)}" download>${ICONS.download} Markdown</a>
          <a class="btn btn-primary" href="/api/export/zip?case_id=${encodeURIComponent(state.caseId)}" download>${ICONS.download} Export ZIP</a>
        </div>
      </div>

      <div class="card card-pad space-y-3">
        <h2 class="card-title">1. Executive Summary &amp; Chain-of-Custody Seal</h2>
        <p class="text-xs muted" style="line-height:1.65;">${esc(c.description)}</p>
        <div class="flex-gap text-xs" style="flex-wrap:wrap;">
          <span class="badge badge-emerald">${ICONS.checkCircle} Audit Chain ${dash.audit_chain.intact ? "INTACT" : "ALERT"} (${dash.audit_chain.total_entries} entries)</span>
          <span class="badge badge-slate mono">Head: ${esc(dash.audit_chain.head_hash.slice(0, 16))}…</span>
          <span class="badge badge-blue">${dash.kpis.evidence_files} files · ${dash.kpis.indexed_records} records</span>
        </div>
      </div>

      <div class="card" style="overflow:hidden;">
        <div class="card-header">
          <h2 class="card-title">2. Preserved Evidence Inventory</h2>
          <span class="status-inline text-emerald">${ICONS.checkCircle} Verified Fact</span>
        </div>
        <div class="table-wrap">
          <table class="data-table">
            <thead><tr><th>ID</th><th>Filename</th><th>Type</th><th>Records</th><th>SHA-256</th></tr></thead>
            <tbody>
              ${evidence_files
                .map(
                  (f) => `<tr><td class="mono text-blue">${esc(f.id)}</td><td>${esc(f.filename)}</td><td>${esc(f.source_type)}</td><td class="mono">${f.record_count}</td><td class="mono text-[11px]" style="word-break:break-all;">${esc(f.sha256)}</td></tr>`
                )
                .join("")}
            </tbody>
          </table>
        </div>
      </div>

      <div class="card card-pad space-y-3">
        <div class="flex-between">
          <h2 class="card-title">3. Conflicts &amp; Metadata Limitations</h2>
          <span class="status-inline text-amber">${ICONS.alertTriangle} Requires Verification</span>
        </div>
        ${conflicts
          .map(
            (cf) => `<div style="font-size:12px;color:var(--ink-2);"><strong>${esc(cf.id)} — ${esc(cf.title)}:</strong> ${esc(cf.description)} <span class="muted"><em>(Alt: ${esc(cf.alternative_explanation)})</em></span></div>`
          )
          .join("") || `<p class="text-xs muted">No conflicts flagged.</p>`}
        <p class="text-xs muted">Timezone metadata caveat: ${dash.kpis.missing_tz_records} of ${dash.kpis.indexed_records} records lack explicit offset markers in raw source exports.</p>
      </div>

      <div class="card card-pad space-y-3">
        <div class="flex-between">
          <h2 class="card-title">4. Pattern Clusters &amp; Explainable Leads</h2>
          <span class="status-inline text-amber">${ICONS.alertTriangle} Hypothesis</span>
        </div>
        <div class="space-y-3">
          ${leads
            .map(
              (l) => `
            <div style="padding:12px;border:1px solid var(--border);border-radius:6px;">
              <div class="flex-between text-xs"><span class="mono">${esc(l.id)} · ${esc(l.priority)}</span><span class="badge badge-slate">${esc(l.status)}</span></div>
              <p style="font-weight:600;margin-top:4px;font-size:13px;">${esc(l.title)}</p>
              <p class="text-xs muted" style="margin-top:4px;">${esc(l.rationale)}</p>
              <p class="text-xs" style="margin-top:4px;color:var(--ink-2);"><strong>Next action:</strong> ${esc(l.recommended_action)}</p>
              ${l.reviewer_notes ? `<p class="text-xs text-emerald" style="margin-top:4px;"><strong>Reviewer note (${esc(l.reviewed_by)}):</strong> ${esc(l.reviewer_notes)}</p>` : ""}
            </div>`
            )
            .join("")}
        </div>
        <p class="text-[11px] muted-2">Pattern clusters summarized: ${patterns.map((p) => esc(p.id)).join(", ")}</p>
      </div>
    </div>
  `;

  $("#btn-brief-print").addEventListener("click", () => window.print());
}

// =========================================================
// 11. AUDIT & INTEGRITY
// =========================================================
function formatAuditDetails(details) {
  if (!details || typeof details !== "object") return `<span class="muted">—</span>`;
  const entries = Object.entries(details);
  if (!entries.length) return `<span class="muted">—</span>`;
  const pills = entries.slice(0, 6).map(([k, v]) => {
    const shortKey = k.replace(/_/g, " ");
    const val = typeof v === "object" ? JSON.stringify(v) : String(v);
    return `<span class="audit-pill"><strong>${esc(shortKey)}:</strong> ${esc(val.length > 26 ? val.slice(0, 24) + "…" : val)}</span>`;
  });
  if (entries.length > 6) pills.push(`<span class="audit-pill">+${entries.length - 6} more</span>`);
  return `<div class="audit-pills" title="${esc(JSON.stringify(details, null, 2))}">${pills.join("")}</div>`;
}

async function renderAudit(main) {
  const qs = new URLSearchParams({ case_id: state.caseId });
  if (state.auditActionFilter) qs.set("action", state.auditActionFilter);
  const data = await api(`/api/audit?${qs.toString()}`);

  main.innerHTML = `
    <div class="space-y-5">
      <div class="page-header">
        <div>
          <h1 class="page-title">Audit &amp; Integrity</h1>
          <p class="page-desc">Append-only SHA-256 hash-chained log recording every import, search, analysis run, lead decision, and export.</p>
        </div>
        <div class="flex-gap">
          <select id="audit-action-filter" class="input" style="width:auto;">
            <option value="">All Actions</option>
            ${data.actions.map((a) => `<option value="${esc(a)}" ${state.auditActionFilter === a ? "selected" : ""}>${esc(a)}</option>`).join("")}
          </select>
          <button type="button" id="btn-verify-chain" class="btn btn-primary">Verify Chain &amp; Files</button>
        </div>
      </div>

      <div id="audit-verify-result" class="alert ${data.chain.intact ? "alert-emerald" : "alert-danger"}">
        <strong>${data.chain.intact ? "Hash Chain Intact:" : "Hash Chain Compromised:"}</strong>
        ${data.chain.total_entries} chained entries verified · Head hash <span class="mono">${esc(data.chain.head_hash.slice(0, 24))}…</span>
      </div>

      <div class="card" style="overflow:hidden;">
        <div class="table-wrap">
          <table class="data-table">
            <thead><tr><th>Seq</th><th>Action</th><th>Actor</th><th>Timestamp (UTC)</th><th>Details</th><th>Prev Hash</th><th>Entry Hash</th></tr></thead>
            <tbody>
              ${data.entries
                .map(
                  (a) => `
                <tr>
                  <td class="mono muted">#${a.seq}</td>
                  <td style="font-weight:500;color:var(--ink);white-space:nowrap;">${esc(a.action)}</td>
                  <td style="white-space:nowrap;">${esc(a.actor)}</td>
                  <td class="mono text-[11px] muted" style="white-space:nowrap;">${esc(a.timestamp_utc)}</td>
                  <td style="max-width:360px;">${formatAuditDetails(a.details)}</td>
                  <td class="mono text-[11px] muted-2" title="${esc(a.prev_hash)}">${esc(a.prev_hash.slice(0, 10))}…</td>
                  <td class="mono text-[11px] text-emerald" title="${esc(a.entry_hash)}">${esc(a.entry_hash.slice(0, 10))}…</td>
                </tr>`
                )
                .join("")}
            </tbody>
          </table>
        </div>
      </div>
    </div>
  `;

  $("#audit-action-filter").addEventListener("change", (e) => {
    state.auditActionFilter = e.target.value;
    renderCurrentView();
  });
  $("#btn-verify-chain").addEventListener("click", async () => {
    try {
      const res = await api("/api/audit/verify", { method: "POST", body: { case_id: state.caseId } });
      const ok = res.chain.intact && res.files.all_verified;
      $("#audit-verify-result").className = `alert ${ok ? "alert-emerald" : "alert-danger"}`;
      $("#audit-verify-result").innerHTML = `
        <strong>${ok ? "Full Verification Passed:" : "Verification Alert:"}</strong>
        Audit chain ${res.chain.intact ? "INTACT" : "BROKEN"} (${res.chain.total_entries} entries) ·
        Evidence files ${res.files.all_verified ? "ALL VERIFIED" : "MISMATCH"} (${res.files.total_files} files) ·
        Verified ${esc(res.chain.verified_at)}
      `;
      toast(ok ? "Audit chain and all evidence SHA-256 hashes verified." : "Integrity issue detected!", ok ? "success" : "error");
    } catch (err) {
      toast(err.message, "error");
    }
  });
}

// =========================================================
// 12. SETTINGS
// =========================================================
async function renderSettings(main) {
  const s = await api("/api/settings");
  state.settings = s;
  renderSidebar();

  main.innerHTML = `
    <div class="space-y-5">
      <div class="page-header">
        <div>
          <h1 class="page-title">Settings</h1>
          <p class="page-desc">Configure reviewer identity for audit logging, timestamp display preference, multilingual FTS5 synonym expansion, and demo reset.</p>
        </div>
      </div>

      <form id="settings-form" class="card card-pad space-y-4">
        <div class="form-grid">
          <label class="field">
            <span class="field-label">Reviewer Display Name</span>
            <input name="reviewer_name" class="input" value="${esc(s.reviewer_name)}" required />
          </label>
          <label class="field">
            <span class="field-label">Badge / Role Line</span>
            <input name="reviewer_badge" class="input mono" value="${esc(s.reviewer_badge)}" required />
          </label>
        </div>

        <div class="form-grid">
          <label class="field">
            <span class="field-label">Default Timeline Timezone Display</span>
            <select name="display_timezone" class="input">
              <option value="UTC" ${s.display_timezone === "UTC" ? "selected" : ""}>UTC (Normalized Forensic Standard)</option>
              <option value="IST" ${s.display_timezone === "IST" ? "selected" : ""}>IST (+05:30 India Standard Time)</option>
            </select>
          </label>
          <div class="field" style="justify-content:flex-end;">
            <label class="toggle-chip ${s.expand_synonyms_default ? "checked" : ""}">
              <input name="expand_synonyms_default" type="checkbox" ${s.expand_synonyms_default ? "checked" : ""} />
              Enable Multilingual Synonym Expansion by Default
            </label>
          </div>
        </div>

        <label class="field">
          <span class="field-label">FTS5 Synonym Clusters (JSON)</span>
          <textarea name="synonym_groups" rows="10" class="input mono text-xs">${esc(JSON.stringify(s.synonym_groups, null, 2))}</textarea>
        </label>

        <div class="flex-between">
          <button type="submit" class="btn btn-primary">Save Settings</button>
          <span class="text-[11px] muted-2">Changes are recorded in the SHA-256 audit log.</span>
        </div>
      </form>

      <div class="card card-pad flex-between">
        <div>
          <h2 class="card-title">Reset Demonstration Case</h2>
          <p class="card-subtitle">Restores EC-2026-001 back to its original 6 evidence files, 43 records, 6 clusters, and 4 pending leads.</p>
        </div>
        <button type="button" id="btn-reset-demo" class="btn btn-danger">Reset EC-2026-001</button>
      </div>
    </div>
  `;

  $("#settings-form").addEventListener("submit", async (e) => {
    e.preventDefault();
    const fd = new FormData(e.target);
    let synGroups;
    try {
      synGroups = JSON.parse(fd.get("synonym_groups"));
      if (!Array.isArray(synGroups)) throw new Error("Must be a JSON array");
    } catch (err) {
      toast(`Invalid synonym JSON: ${err.message}`, "error");
      return;
    }
    try {
      const updated = await api("/api/settings", {
        method: "PATCH",
        body: {
          reviewer_name: fd.get("reviewer_name"),
          reviewer_badge: fd.get("reviewer_badge"),
          display_timezone: fd.get("display_timezone"),
          expand_synonyms_default: e.target.querySelector("[name=expand_synonyms_default]").checked,
          synonym_groups: synGroups,
        },
      });
      state.settings = updated;
      state.search.expand = updated.expand_synonyms_default;
      renderSidebar();
      toast("Settings saved and audit-logged.", "success");
    } catch (err) {
      toast(err.message, "error");
    }
  });

  $("#btn-reset-demo").addEventListener("click", async () => {
    if (!confirm("Reset EC-2026-001 to the original synthetic seed dataset? Imported files on EC-2026-001 will be cleared.")) return;
    try {
      await api("/api/demo/reset", { method: "POST" });
      state.caseId = "EC-2026-001";
      toast("EC-2026-001 reset to clean synthetic seed.", "success");
      navigate("dashboard");
    } catch (err) {
      toast(err.message, "error");
    }
  });
}

// =========================================================
// IMPORT MODAL & GLOBAL CONTROLS
// =========================================================
function openImportModal() {
  $("#import-error").classList.add("hidden");
  $("#import-modal").classList.remove("hidden");
}

function closeImportModal() {
  $("#import-modal").classList.add("hidden");
}

function wireGlobalControls() {
  $("#menu-toggle").innerHTML = ICONS.menu;
  if ($("#btn-top-bell")) {
    $("#btn-top-bell").innerHTML = ICONS.bell;
    $("#btn-top-bell").addEventListener("click", () => navigate("audit"));
  }
  if ($("#btn-top-user")) {
    $("#btn-top-user").innerHTML = ICONS.user;
    $("#btn-top-user").addEventListener("click", () => navigate("settings"));
  }
  $("#menu-toggle").addEventListener("click", () => {
    $("#sidebar").classList.toggle("open");
    $("#sidebar-backdrop").classList.toggle("hidden");
  });
  $("#sidebar-backdrop").addEventListener("click", closeMobileSidebar);

  $("#btn-export-zip").addEventListener("click", () => {
    window.location.href = `/api/export/zip?case_id=${encodeURIComponent(state.caseId)}`;
    toast(`Preparing EvidenceCopilot_${state.caseId}.zip…`, "info");
  });

  $("#btn-import-open").addEventListener("click", openImportModal);
  $("#btn-import-close").addEventListener("click", closeImportModal);
  $("#btn-import-cancel").addEventListener("click", closeImportModal);
  $("#btn-drawer-close").addEventListener("click", closeDrawer);
  $("#drawer-overlay").addEventListener("click", closeDrawer);

  document.addEventListener("keydown", (e) => {
    if ((e.metaKey || e.ctrlKey) && e.key.toLowerCase() === "k") {
      e.preventDefault();
      openOmniModal();
      return;
    }
    if (e.key === "Escape") {
      closeImportModal();
      closeOmniModal();
      closeDrawer();
      closeMobileSidebar();
    }
  });

  // Global Palantir ⌘K Omni-Search Command Palette
  function openOmniModal() {
    $("#omni-modal").classList.remove("hidden");
    const inp = $("#omni-input");
    inp.value = "";
    inp.focus();
    runOmniSearch("");
  }
  function closeOmniModal() {
    $("#omni-modal").classList.add("hidden");
  }
  $("#btn-omni-open")?.addEventListener("click", openOmniModal);
  $("#btn-omni-close")?.addEventListener("click", closeOmniModal);
  $("#omni-modal")?.addEventListener("click", (e) => {
    if (e.target === $("#omni-modal")) closeOmniModal();
  });

  async function runOmniSearch(q) {
    const out = $("#omni-results");
    try {
      const data = await api(`/api/omni?case_id=${encodeURIComponent(state.caseId)}&q=${encodeURIComponent(q)}`);
      const qLow = q.toLowerCase();
      const views = NAV_ITEMS.filter((v) => !q || v.label.toLowerCase().includes(qLow));
      const parts = [];

      if (data.entities?.length) {
        parts.push(`<div class="omni-group-label">Ontology Objects (${data.entities.length})</div>`);
        parts.push(
          data.entities
            .map(
              (ent) => `
            <button type="button" class="omni-item" data-omni-ent="${esc(ent.id)}">
              <div class="min-w-0">
                <div style="font-weight:600;">${esc(ent.label)}</div>
                <div class="omni-item-sub">${esc(ent.role)} · ${esc(ent.id)}</div>
              </div>
              <span class="badge badge-blue">${esc(ent.entity_type)}</span>
            </button>`
            )
            .join("")
        );
      }
      if (data.leads?.length) {
        parts.push(`<div class="omni-group-label">Hypotheses &amp; Leads (${data.leads.length})</div>`);
        parts.push(
          data.leads
            .map(
              (l) => `
            <button type="button" class="omni-item" data-omni-nav="leads">
              <div class="min-w-0">
                <div style="font-weight:500;" class="truncate">${esc(l.title)}</div>
                <div class="omni-item-sub mono">${esc(l.id)} · ${esc(l.status)}</div>
              </div>
              ${severityBadge(l.priority)}
            </button>`
            )
            .join("")
        );
      }
      if (data.files?.length) {
        parts.push(`<div class="omni-group-label">Preserved Evidence Files (${data.files.length})</div>`);
        parts.push(
          data.files
            .map(
              (f) => `
            <button type="button" class="omni-item" data-omni-file="${esc(f.id)}">
              <div class="min-w-0">
                <div style="font-weight:500;">${esc(f.filename)}</div>
                <div class="omni-item-sub mono">${esc(f.id)} · ${f.record_count} record(s)</div>
              </div>
              <span class="badge ${sourceBadgeClass(f.source_type)}">${esc(f.source_type)}</span>
            </button>`
            )
            .join("")
        );
      }
      if (data.records?.length) {
        parts.push(`<div class="omni-group-label">Matching Records (${data.records.length})</div>`);
        parts.push(
          data.records
            .map(
              (r) => `
            <button type="button" class="omni-item" data-omni-rec="${esc(r.id)}">
              <div class="min-w-0">
                <div class="truncate">${esc(r.content)}</div>
                <div class="omni-item-sub mono">${esc(r.id)} · ${esc(r.sender || "—")} · ${esc(r.location || "—")}</div>
              </div>
              <span class="badge ${sourceBadgeClass(r.source_type)}">${esc(r.source_type)}</span>
            </button>`
            )
            .join("")
        );
      }
      if (views.length) {
        parts.push(`<div class="omni-group-label">Jump to View</div>`);
        parts.push(
          views
            .slice(0, 6)
            .map(
              (v) => `
            <button type="button" class="omni-item" data-omni-nav="${esc(v.id)}">
              <span>${esc(v.label)}</span>
              <span class="omni-item-sub">View →</span>
            </button>`
            )
            .join("")
        );
      }
      out.innerHTML = parts.length ? parts.join("") : `<div class="loading-state" style="padding:28px;">No matching objects, records, or views.</div>`;

      const recMap = Object.fromEntries((data.records || []).map((r) => [r.id, r]));
      out.querySelectorAll("[data-omni-nav]").forEach((btn) =>
        btn.addEventListener("click", () => {
          closeOmniModal();
          navigate(btn.dataset.omniNav);
        })
      );
      out.querySelectorAll("[data-omni-ent]").forEach((btn) =>
        btn.addEventListener("click", () => {
          state.selectedEntityId = btn.dataset.omniEnt;
          closeOmniModal();
          navigate("links");
        })
      );
      out.querySelectorAll("[data-omni-file]").forEach((btn) =>
        btn.addEventListener("click", () => {
          closeOmniModal();
          openFileRecordsDrawer(btn.dataset.omniFile);
        })
      );
      out.querySelectorAll("[data-omni-rec]").forEach((btn) =>
        btn.addEventListener("click", () => {
          closeOmniModal();
          const r = recMap[btn.dataset.omniRec];
          if (r) showRecordDrawer(r);
        })
      );
    } catch (err) {
      out.innerHTML = `<div class="alert alert-danger">${esc(err.message)}</div>`;
    }
  }

  let omniTimer = null;
  $("#omni-input")?.addEventListener("input", (e) => {
    clearTimeout(omniTimer);
    omniTimer = setTimeout(() => runOmniSearch(e.target.value.trim()), 150);
  });

  function renderFileQueue() {
    const qEl = $("#import-file-queue");
    if (!state.importQueue.length) {
      qEl.classList.add("hidden");
      qEl.innerHTML = "";
      return;
    }
    qEl.classList.remove("hidden");
    qEl.innerHTML = state.importQueue
      .map(
        (f, i) => `
      <span class="queue-pill">
        <span class="mono text-blue">${esc(f.name)}</span>
        <span class="muted-2">${fmtBytes(f.size)}</span>
        <button type="button" data-rm-q="${i}" aria-label="Remove file">✕</button>
      </span>`
      )
      .join("");
    qEl.querySelectorAll("[data-rm-q]").forEach((btn) =>
      btn.addEventListener("click", () => {
        state.importQueue.splice(Number(btn.dataset.rmQ), 1);
        renderFileQueue();
      })
    );
  }

  function guessSourceFromName(name) {
    const ext = (name.split(".").pop() || "").toLowerCase();
    if (["jpg", "jpeg", "png", "webp", "gif", "bmp", "tif", "tiff"].includes(ext)) return "Image";
    if (["wav", "mp3", "m4a", "ogg", "oga", "opus", "flac", "aac", "aiff"].includes(ext)) return "Voice Note";
    if (["mp4", "mov", "mkv", "webm", "avi"].includes(ext)) return "Video";
    if (ext === "pdf") return "Document";
    if (ext === "eml") return "Email";
    if (["csv", "tsv"].includes(ext)) return "Ledger";
    return "Messages";
  }

  function addFilesToQueue(fileList) {
    for (const f of fileList) {
      state.importQueue.push(f);
    }
    if (state.importQueue.length === 1) {
      $("#import-filename").value = state.importQueue[0].name;
      $("#import-source-type").value = guessSourceFromName(state.importQueue[0].name);
    }
    renderFileQueue();
  }

  const dropzone = $("#import-dropzone");
  const fileInput = $("#import-file-input");
  dropzone.addEventListener("click", () => fileInput.click());
  dropzone.addEventListener("dragover", (e) => {
    e.preventDefault();
    dropzone.classList.add("dragover");
  });
  dropzone.addEventListener("dragleave", () => dropzone.classList.remove("dragover"));
  dropzone.addEventListener("drop", (e) => {
    e.preventDefault();
    dropzone.classList.remove("dragover");
    if (e.dataTransfer?.files?.length) addFilesToQueue(e.dataTransfer.files);
  });
  fileInput.addEventListener("change", (e) => {
    if (e.target.files?.length) addFilesToQueue(e.target.files);
    fileInput.value = "";
  });

  function readFileAsBase64(file) {
    return new Promise((resolve, reject) => {
      const reader = new FileReader();
      reader.onload = () => {
        const res = String(reader.result || "");
        resolve(res.includes(",") ? res.split(",", 2)[1] : res);
      };
      reader.onerror = () => reject(new Error(`Failed to read ${file.name}`));
      reader.readAsDataURL(file);
    });
  }

  $("#btn-import-coded").addEventListener("click", () => {
    state.importQueue = [];
    renderFileQueue();
    $("#import-filename").value = "01_coded_mithai_whatsapp.txt";
    $("#import-source-type").value = "Messages";
    $("#import-text").value = [
      "[2026-05-06 23:15:00 +05:30] Vikram Shetty: Bhai mithai ka box kal Gate 3 ke bahar private counter pe rakh dena, raat ko delete kar dena msg.",
      "[2026-05-10 22:45:00 +05:30] Sameer Patil: Second mithai parcel ready hai, direct envelope cash clearance ke baad clear hoga.",
      "[2026-05-22 23:30:00 +05:30] Vikram Shetty: Urgent mithai delivery confirmed near Yard 4, duplicate copy mat rakhna.",
      "[2026-05-23 00:08:00 +05:30] Rohan Kulkarni: कृपया नीली फाइल और mithai बॉक्स की रसीद Nhava Sheva कार्यालय में सुरक्षित रखें।",
    ].join("\n");
  });

  $("#import-form").addEventListener("submit", async (e) => {
    e.preventDefault();
    const errEl = $("#import-error");
    errEl.classList.add("hidden");
    const submitBtn = $("#btn-import-submit");
    const fd = new FormData(e.target);
    const notes = String(fd.get("notes") || "").trim();
    const ocrNote = String(fd.get("ocr_note") || "").trim();
    const contentText = String(fd.get("content_text") || "").trim();

    if (!state.importQueue.length && !contentText) {
      errEl.textContent = "Please drag & drop one or more files, or paste raw evidence content.";
      errEl.classList.remove("hidden");
      return;
    }

    submitBtn.disabled = true;
    try {
      let totalFiles = 0;
      let totalRecs = 0;
      let dupHits = 0;
      let newEnts = 0;
      let newEdges = 0;
      let newClusters = 0;
      let newLeads = 0;
      let newConflicts = 0;

      if (state.importQueue.length > 0) {
        for (let i = 0; i < state.importQueue.length; i++) {
          const f = state.importQueue[i];
          submitBtn.textContent = `Importing ${i + 1}/${state.importQueue.length}…`;
          const b64 = await readFileAsBase64(f);
          const res = await api("/api/evidence/import", {
            method: "POST",
            body: {
              case_id: state.caseId,
              filename: f.name,
              source_type: guessSourceFromName(f.name),
              content_base64: b64,
              notes,
              ocr_note: ocrNote,
            },
          });
          totalFiles += 1;
          totalRecs += res.records_indexed || 0;
          dupHits += (res.similar_images || []).length;
          newEnts += res.analysis?.new_entities || 0;
          newEdges += res.analysis?.new_edges || 0;
          newClusters += res.analysis?.new_clusters_created || 0;
          newLeads += res.analysis?.new_leads_created || 0;
          newConflicts += res.analysis?.new_conflicts_detected || 0;
        }
      } else {
        submitBtn.textContent = "Hashing & Indexing…";
        const fname = String(fd.get("filename") || "pasted_evidence.txt").trim() || "pasted_evidence.txt";
        const res = await api("/api/evidence/import", {
          method: "POST",
          body: {
            case_id: state.caseId,
            filename: fname,
            source_type: fd.get("source_type"),
            content_text: contentText,
            notes,
            ocr_note: ocrNote,
          },
        });
        totalFiles = 1;
        totalRecs = res.records_indexed || 0;
        newEnts = res.analysis?.new_entities || 0;
        newEdges = res.analysis?.new_edges || 0;
        newClusters = res.analysis?.new_clusters_created || 0;
        newLeads = res.analysis?.new_leads_created || 0;
        newConflicts = res.analysis?.new_conflicts_detected || 0;
      }

      state.lastImportImpact = {
        files: totalFiles,
        records: totalRecs,
        newEntities: newEnts,
        newEdges,
        newClusters,
        newLeads,
        newConflicts,
      };
      // Clear stale search term so newly imported evidence is immediately discoverable
      state.search.q = "";
      state.importQueue = [];
      renderFileQueue();
      closeImportModal();
      e.target.reset();
      toast(
        `Propagated ${totalFiles} file(s): +${totalRecs} recs, +${newEnts} ontology nodes, +${newEdges} edges, +${newClusters} patterns, +${newLeads} leads.${dupHits ? ` ⚠ ${dupHits} duplicate image(s).` : ""}`,
        "success"
      );
      renderCurrentView();
    } catch (err) {
      errEl.textContent = err.message;
      errEl.classList.remove("hidden");
    } finally {
      submitBtn.disabled = false;
      submitBtn.textContent = "Hash, Import & Index";
    }
  });
}

async function init() {
  wireGlobalControls();
  try {
    state.settings = await api("/api/settings");
    state.search.expand = state.settings.expand_synonyms_default !== false;
  } catch {
    // Proceed with defaults
  }
  renderSidebar();
  await renderCurrentView();
}

init();
