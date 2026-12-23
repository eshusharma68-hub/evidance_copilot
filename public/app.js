import { ICONS } from "/icons.js";
import { renderGeoMap, renderLinkGraph, renderStackedBarChart } from "/charts.js";

const NAV_ITEMS = [
  { id: "dashboard", label: "Dashboard", icon: "dashboard" },
  { id: "cases", label: "Case Workspace", icon: "cases" },
  { id: "vault", label: "Evidence Vault", icon: "vault" },
  { id: "search", label: "Intelligence Search", icon: "search" },
  { id: "patterns", label: "Pattern Lab", icon: "patterns" },
  { id: "timeline", label: "Timeline", icon: "timeline" },
  { id: "links", label: "Link Analysis", icon: "links" },
  { id: "leads", label: "Leads", icon: "leads" },
  { id: "geo", label: "Geo Intelligence", icon: "geo" },
  { id: "brief", label: "Case Brief", icon: "brief" },
  { id: "audit", label: "Audit & Integrity", icon: "audit" },
  { id: "settings", label: "Settings", icon: "settings" },
];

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
  timeline: { only_conflicts: false, only_missing_tz: false, source_type: "", q: "" },
  linkTypeFilter: "All",
  geoShowTrack: true,
  patternMinHits: 2,
  importQueue: [],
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
          <span class="field-label" style="color:#ddd6fe;">Image Exhibit Preview (Original Preserved)</span>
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
          <span class="field-label" style="color:#ddd6fe;">Voice Note Player &amp; Acoustic Waveform</span>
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
          <span class="field-label" style="color:#ddd6fe;">Video Exhibit Preview</span>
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
          <span class="field-label" style="color:#ddd6fe;">PDF Document Exhibit</span>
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
            <p style="margin-top:4px;font-size:13px;line-height:1.65;color:#f1f5f9;white-space:pre-wrap;">${esc(rec.content)}</p>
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
              <p class="mono text-[11px]" style="word-break:break-all;margin-top:3px;color:#cbd5e1;">${esc(f.sha256)}</p>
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
                <p style="color:#e2e8f0;font-size:12px;">${esc(r.content)}</p>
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
  nav.innerHTML = NAV_ITEMS.map(
    (item) => `
      <button type="button" class="nav-item ${state.view === item.id ? "active" : ""}" data-view="${item.id}">
        ${ICONS[item.icon]}
        <span class="truncate">${esc(item.label)}</span>
      </button>
    `
  ).join("");
  nav.querySelectorAll(".nav-item").forEach((btn) => {
    btn.addEventListener("click", () => {
      navigate(btn.dataset.view);
      closeMobileSidebar();
    });
  });

  const activeItem = NAV_ITEMS.find((x) => x.id === state.view);
  $("#crumb-case").textContent = state.caseId;
  $("#crumb-view").textContent = activeItem ? activeItem.label : "Dashboard";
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

  main.innerHTML = `
    <div class="space-y-6">
      <div class="page-header">
        <div class="min-w-0">
          <div class="page-meta">
            <span class="mono" style="color:#e2e8f0">${esc(c.id)}</span>
            <span aria-hidden="true">·</span>
            <span>${esc(c.unit)}</span>
            <span aria-hidden="true">·</span>
            <span class="text-amber" style="font-weight:500">${esc(c.classification)}</span>
          </div>
          <h1 class="page-title">${esc(c.title)}</h1>
          <p class="page-desc">${esc(c.description)}</p>
        </div>
        <button type="button" class="btn btn-primary" data-nav="brief">
          <span>Open Case Brief</span>
          ${ICONS.arrowRight}
        </button>
      </div>

      <div class="kpi-grid">
        <button type="button" class="kpi-card" data-nav="vault">
          <p class="kpi-label">Preserved Evidence Files</p>
          <p class="kpi-value">${kpis.evidence_files}</p>
          <p class="kpi-foot">SHA-256 hashed originals</p>
        </button>
        <button type="button" class="kpi-card" data-nav="search">
          <p class="kpi-label">Indexed Source Records</p>
          <p class="kpi-value">${kpis.indexed_records}</p>
          <p class="kpi-foot">FTS5 English · Hindi · Hinglish</p>
        </button>
        <button type="button" class="kpi-card" data-nav="patterns">
          <p class="kpi-label">Detected Pattern Clusters</p>
          <p class="kpi-value">${kpis.pattern_clusters}</p>
          <p class="kpi-foot">${kpis.cross_source_matches} cross-source matches</p>
        </button>
        <button type="button" class="kpi-card" data-nav="timeline">
          <p class="kpi-label">Timestamp Conflicts</p>
          <p class="kpi-value">${kpis.timestamp_conflicts}</p>
          <p class="kpi-foot">${kpis.missing_tz_records} records missing TZ</p>
        </button>
        <button type="button" class="kpi-card" data-nav="leads">
          <p class="kpi-label">Leads Awaiting Review</p>
          <p class="kpi-value">${kpis.leads_pending}</p>
          <p class="kpi-foot">${kpis.leads_total} total explainable leads</p>
        </button>
      </div>

      <div class="grid-12">
        <div class="card card-pad col-span-8">
          <div class="flex-between" style="margin-bottom:14px;">
            <div>
              <h2 class="card-title">Multi-Source Record Distribution</h2>
              <p class="card-subtitle">Normalized monthly counts across chat exports, SMS logs, emails, and financial ledgers</p>
            </div>
            <span class="status-inline text-emerald">${ICONS.checkCircle} Verified Fact</span>
          </div>
          <div id="dash-bar-chart" class="chart-container"></div>
        </div>

        <div class="card card-pad col-span-4" style="display:flex;flex-direction:column;justify-content:space-between;gap:20px;">
          <div class="space-y-4">
            <div>
              <h2 class="card-title">Language Coverage</h2>
              <p class="card-subtitle">Script &amp; code-mix detection across case records</p>
            </div>
            <div class="space-y-3">
              ${
                language_coverage.length
                  ? language_coverage
                      .map(
                        (l) => `
                  <div>
                    <div class="flex-between text-xs">
                      <span style="color:#e2e8f0">${esc(l.language)}</span>
                      <span class="mono muted">${l.count} (${l.percent}%)</span>
                    </div>
                    <div class="bar-track"><div class="bar-fill" style="width:${Math.max(2, l.percent)}%"></div></div>
                  </div>`
                      )
                      .join("")
                  : `<p class="text-xs muted">No indexed records yet.</p>`
              }
            </div>
          </div>
          <div class="flex-between" style="padding-top:14px;border-top:1px solid var(--border);">
            <span class="status-inline ${audit_chain.intact ? "text-emerald" : "text-red"}">
              ${audit_chain.intact ? ICONS.checkCircle : ICONS.alertTriangle}
              ${audit_chain.intact ? "Audit Chain Intact" : "Audit Chain Alert"}
            </span>
            <button type="button" class="link-btn" data-nav="audit">Inspect →</button>
          </div>
        </div>
      </div>

      <div class="grid-12">
        <div class="card col-span-7" style="overflow:hidden;">
          <div class="card-header">
            <h2 class="card-title">Prioritized Leads for Human Review</h2>
            <button type="button" class="link-btn" data-nav="leads">View all →</button>
          </div>
          <div class="list-divide">
            ${
              prioritized_leads.length
                ? prioritized_leads
                    .map(
                      (l) => `
                <button type="button" class="list-row-btn" data-nav="leads">
                  <div class="flex-between text-xs muted">
                    <span class="mono">${esc(l.id)} · <span class="${priorityColorClass(l.priority)}">${esc(l.priority)}</span> · ${esc(l.status)}</span>
                    <span class="status-inline text-amber">${ICONS.alertTriangle} ${esc(l.epistemic_label)}</span>
                  </div>
                  <p style="margin-top:5px;font-size:13px;font-weight:500;color:#f1f5f9;">${esc(l.title)}</p>
                </button>`
                    )
                    .join("")
                : `<div class="card-pad text-xs muted">No leads generated for this case yet.</div>`
            }
          </div>
        </div>

        <div class="card col-span-5" style="overflow:hidden;">
          <div class="card-header">
            <h2 class="card-title">Recent Audit Entries</h2>
            <button type="button" class="link-btn" data-nav="audit">Verify chain →</button>
          </div>
          <div class="list-divide">
            ${
              recent_audit.length
                ? recent_audit
                    .map(
                      (a) => `
                <div class="audit-mini-row">
                  <div class="min-w-0">
                    <p style="font-weight:500;color:#e2e8f0" class="truncate">${esc(a.action)}</p>
                    <p class="text-[11px] muted-2 truncate" style="margin-top:2px;">${esc(a.actor)} · ${esc(a.timestamp_utc)}</p>
                  </div>
                  <span class="mono text-[11px] muted-2 shrink-0">${esc(a.entry_hash.slice(0, 8))}…</span>
                </div>`
                    )
                    .join("")
                : `<div class="card-pad text-xs muted">No audit entries yet.</div>`
            }
          </div>
        </div>
      </div>
    </div>
  `;

  renderStackedBarChart($("#dash-bar-chart"), monthly_distribution);
  main.querySelectorAll("[data-nav]").forEach((el) => el.addEventListener("click", () => navigate(el.dataset.nav)));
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
                  <span class="mono" style="font-weight:600;color:#f1f5f9;">${esc(c.id)}</span>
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
// 3. EVIDENCE VAULT
// =========================================================
async function renderVault(main) {
  const data = await api(`/api/evidence?case_id=${encodeURIComponent(state.caseId)}`);
  main.innerHTML = `
    <div class="space-y-5">
      <div class="page-header">
        <div>
          <h1 class="page-title">Evidence Vault</h1>
          <p class="page-desc">Immutable preserved originals with SHA-256 cryptographic digests. Evidence records cannot be silently edited or deleted.</p>
        </div>
        <div class="flex-gap">
          <button type="button" id="btn-verify-all-vault" class="btn btn-secondary">Verify All SHA-256</button>
          <button type="button" id="btn-vault-import" class="btn btn-primary">Import Evidence</button>
        </div>
      </div>

      <div id="vault-verify-banner"></div>

      <div class="card" style="overflow:hidden;">
        <div class="table-wrap">
          <table class="data-table">
            <thead>
              <tr>
                <th>File ID</th>
                <th>Filename</th>
                <th>Source</th>
                <th>Records</th>
                <th>Size</th>
                <th>SHA-256 Digest</th>
                <th>Imported</th>
                <th></th>
              </tr>
            </thead>
            <tbody>
              ${
                data.files.length
                  ? data.files
                      .map(
                        (f) => `
                  <tr>
                    <td class="mono text-blue">${esc(f.id)}</td>
                    <td style="font-weight:500;color:#f1f5f9;">${esc(f.filename)}</td>
                    <td><span class="badge ${sourceBadgeClass(f.source_type)}">${esc(f.source_type)}</span></td>
                    <td class="mono">${f.record_count}</td>
                    <td class="mono muted">${fmtBytes(f.size_bytes)}</td>
                    <td class="mono text-[11px] muted" title="${esc(f.sha256)}">${esc(f.sha256.slice(0, 18))}…</td>
                    <td class="mono text-[11px] muted-2">${esc(f.imported_at)}</td>
                    <td style="white-space:nowrap;">
                      <button type="button" class="link-btn" data-inspect-file="${esc(f.id)}">Inspect →</button>
                    </td>
                  </tr>`
                      )
                      .join("")
                  : `<tr><td colspan="8" style="text-align:center;padding:32px;" class="muted">No evidence files imported for ${esc(state.caseId)} yet. Click "Import Evidence" to add .txt, .csv, .json, or .eml files.</td></tr>`
              }
            </tbody>
          </table>
        </div>
      </div>
    </div>
  `;

  $("#btn-vault-import").addEventListener("click", openImportModal);
  $("#btn-verify-all-vault").addEventListener("click", async () => {
    try {
      const res = await api("/api/evidence/verify-all", { method: "POST", body: { case_id: state.caseId } });
      $("#vault-verify-banner").innerHTML = res.all_verified
        ? `<div class="alert alert-emerald">All ${res.total_files} preserved evidence files match their recorded SHA-256 hashes (verified ${esc(res.verified_at)}).</div>`
        : `<div class="alert alert-danger">Integrity mismatch detected! One or more preserved files failed SHA-256 verification.</div>`;
    } catch (err) {
      toast(err.message, "error");
    }
  });
  main.querySelectorAll("[data-inspect-file]").forEach((btn) =>
    btn.addEventListener("click", () => openFileRecordsDrawer(btn.dataset.inspectFile))
  );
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
            <span><strong style="color:#f1f5f9;">${res.count}</strong> matching records</span>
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
                <p style="margin-top:6px;font-size:13px;color:#e2e8f0;line-height:1.55;">${highlightTerms(r.content, res.expanded_terms)}</p>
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
                        <strong style="color:#f1f5f9;">${esc(cw.term)}</strong>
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
              <p class="text-xs" style="color:#cbd5e1;line-height:1.6;">${esc(c.summary)}</p>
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
// 6. TIMELINE (Month-Grouped + Filterable + Multimodal)
// =========================================================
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

  const missingCount = events.filter((e) => e.missing_tz).length;
  const mediaCount = events.filter((e) => ["Image", "Voice Note", "Document", "Video"].includes(e.source_type)).length;
  const inrCount = events.filter((e) => e.amount_inr != null).length;

  // Group events by month_key
  const groups = [];
  let lastKey = null;
  events.forEach((ev) => {
    const mk = ev.month_key || "Undated";
    if (mk !== lastKey) {
      groups.push({ month_key: mk, items: [] });
      lastKey = mk;
    }
    groups[groups.length - 1].items.push(ev);
  });

  main.innerHTML = `
    <div class="space-y-5">
      <div class="page-header">
        <div>
          <h1 class="page-title">Normalized Timeline</h1>
          <p class="page-desc">Chronological reconstruction across chats, CDRs, ledgers, emails, photos, voice notes, and PDFs (${esc(state.settings.display_timezone)} display). Missing timezone offsets are flagged with amber markers (*).</p>
        </div>
      </div>

      <div class="stat-strip">
        <div class="stat-mini"><p class="stat-mini-label">Events Shown</p><p class="stat-mini-val">${events.length}</p></div>
        <div class="stat-mini"><p class="stat-mini-label">Conflicts Flagged</p><p class="stat-mini-val text-red">${data.conflicts.length}</p></div>
        <div class="stat-mini"><p class="stat-mini-label">Missing TZ Offset</p><p class="stat-mini-val text-amber">${missingCount}</p></div>
        <div class="stat-mini"><p class="stat-mini-label">Media / INR Refs</p><p class="stat-mini-val" style="color:#c4b5fd">${mediaCount} <span class="muted-2" style="font-size:13px">/ ${inrCount}</span></p></div>
      </div>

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

      ${data.conflicts
        .map(
          (c) => `
        <div class="alert alert-danger">
          <strong>${ICONS.alertTriangle} ${esc(c.title)}:</strong> ${esc(c.description)}
          <div style="margin-top:4px;opacity:0.9;"><em>Alternative explanation:</em> ${esc(c.alternative_explanation)}</div>
        </div>`
        )
        .join("")}

      <div class="card" style="overflow:hidden;">
        ${
          groups.length
            ? groups
                .map(
                  (grp) => `
              <div class="timeline-month-hdr">
                <span>${esc(grp.month_key)}</span>
                <span class="mono">${grp.items.length} event(s)</span>
              </div>
              ${grp.items
                .map((ev) => {
                  const isMedia = ["Image", "Voice Note", "Document", "Video"].includes(ev.source_type);
                  return `
                <div class="timeline-item ${ev.in_conflict ? "is-conflict" : ""}">
                  <div>
                    <p class="mono text-xs" style="color:${ev.in_conflict ? "#fca5a5" : "#e2e8f0"}">${esc(fmtTimestamp(ev.timestamp_utc, ev.timestamp_raw, ev.missing_tz))}</p>
                    <p class="text-[11px] muted-2" style="margin-top:2px;">${esc(ev.source_type)} · ${esc(ev.record_ref)}</p>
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
                        <span class="text-xs" style="font-weight:500;color:#cbd5e1;">${esc(ev.sender || "—")}</span>
                        ${ev.location ? `<span class="text-[11px] muted">${esc(ev.location)}</span>` : ""}
                      </div>
                      <div class="flex-gap" style="flex-wrap:wrap;">
                        ${ev.amount_inr ? `<span class="badge badge-emerald mono">₹${Number(ev.amount_inr).toLocaleString("en-IN")}</span>` : ""}
                        ${ev.in_conflict ? `<span class="badge badge-red">Conflict</span>` : ""}
                        ${ev.missing_tz ? `<span class="badge badge-amber">Missing TZ</span>` : ""}
                      </div>
                    </div>
                    <p class="text-xs" style="color:#e2e8f0;line-height:1.55;">${esc(ev.content)}</p>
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
    btn.addEventListener("click", () => showRecordDrawer(recMap[btn.dataset.tlRec]))
  );
  $("#tl-q").addEventListener("keydown", (e) => {
    if (e.key === "Enter") {
      state.timeline.q = e.target.value;
      renderCurrentView();
    }
  });
  $("#tl-q").addEventListener("input", (e) => {
    state.timeline.q = e.target.value;
    clearTimeout(window.__tlTimer);
    window.__tlTimer = setTimeout(renderCurrentView, 260);
  });
  $("#tl-conflicts").addEventListener("change", (e) => {
    state.timeline.only_conflicts = e.target.checked;
    renderCurrentView();
  });
  $("#tl-tz").addEventListener("change", (e) => {
    state.timeline.only_missing_tz = e.target.checked;
    renderCurrentView();
  });
  $("#tl-src").addEventListener("change", (e) => {
    state.timeline.source_type = e.target.value;
    renderCurrentView();
  });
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
                  <button type="button" class="card card-pad" style="width:100%;text-align:left;padding:10px 12px;background:#0d1424;" data-link-rec="${esc(r.id)}">
                    <div class="flex-between text-[11px] mono">
                      <span class="text-blue">${esc(r.id)}</span>
                      <span class="badge ${sourceBadgeClass(r.source_type)}">${esc(r.source_type)}</span>
                    </div>
                    <p class="text-xs" style="margin-top:4px;color:#e2e8f0;">${esc(r.content)}</p>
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
                <h2 style="font-size:15px;font-weight:600;color:#f1f5f9;">${esc(l.title)}</h2>
                <p class="text-xs muted" style="margin-top:5px;line-height:1.6;">${esc(l.rationale)}</p>
              </div>

              <div class="grid-2">
                <div style="padding:12px;border-radius:6px;background:#0d1424;border:1px solid var(--border);">
                  <p class="field-label text-amber">Supporting Evidence (${(l.supporting_records || []).length})</p>
                  <div class="flex-gap" style="flex-wrap:wrap;margin-top:8px;">
                    ${(l.supporting_record_ids || [])
                      .map((rid) => `<button type="button" class="rec-chip" data-lead-rec="${esc(rid)}">${esc(rid)}</button>`)
                      .join("") || `<span class="text-[11px] muted-2">None attached</span>`}
                  </div>
                </div>
                <div style="padding:12px;border-radius:6px;background:#0d1424;border:1px solid var(--border);">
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
// 9. GEO INTELLIGENCE (Corridor Track + EXIF GPS Pins)
// =========================================================
async function renderGeo(main) {
  const data = await api(`/api/geo?case_id=${encodeURIComponent(state.caseId)}`);
  if (!data.locations.some((l) => l.location === state.selectedGeoLoc) && data.locations.length) {
    state.selectedGeoLoc = data.locations[0].location;
  }
  const activeLoc = data.locations.find((l) => l.location === state.selectedGeoLoc);

  main.innerHTML = `
    <div class="space-y-5">
      <div class="page-header">
        <div>
          <h1 class="page-title">Geo Intelligence</h1>
          <p class="page-desc">Offline schematic plot combining CDR tower pings, chat mentions, PDF locations, and embedded <strong>EXIF GPS</strong> coordinates from imported photos &amp; voice notes.</p>
        </div>
        <label class="toggle-chip ${state.geoShowTrack ? "checked" : ""}">
          <input id="geo-track-toggle" type="checkbox" ${state.geoShowTrack ? "checked" : ""} />
          Show Recent Event Track
        </label>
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
          <div style="margin-top:4px;opacity:0.9;"><em>Alternative explanation:</em> ${esc(c.alternative_explanation)}</div>
        </div>`
        )
        .join("")}

      <div class="grid-12">
        <div class="card card-pad col-span-8">
          <div id="geo-map-container"></div>
        </div>
        <div class="card card-pad col-span-4 space-y-4">
          ${
            activeLoc
              ? `
            <div>
              <h2 class="card-title">${esc(activeLoc.location)}</h2>
              <p class="mono text-[11px] muted">${activeLoc.lat.toFixed(4)}°N, ${activeLoc.lon.toFixed(4)}°E · ${activeLoc.count} events</p>
            </div>
            <div class="space-y-3" style="max-height:360px;overflow-y:auto;">
              ${activeLoc.records
                .map(
                  (r) => `
                <button type="button" class="card card-pad" style="width:100%;text-align:left;padding:10px 12px;background:#0d1424;" data-geo-rec="${esc(r.id)}">
                  <div class="flex-between text-[11px] mono">
                    <span class="badge ${sourceBadgeClass(r.source_type)}">${esc(r.source_type)}</span>
                    <span class="muted-2">${esc(fmtTimestamp(r.timestamp_utc, r.timestamp_raw, r.missing_tz))}</span>
                  </div>
                  <p class="text-xs" style="margin-top:5px;color:#e2e8f0;">${esc(r.content)}</p>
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

  renderGeoMap(
    $("#geo-map-container"),
    data.locations,
    data.conflicts,
    (loc) => {
      state.selectedGeoLoc = loc;
      renderGeo(main);
    },
    state.selectedGeoLoc,
    state.geoShowTrack,
    data.events
  );

  $("#geo-track-toggle").addEventListener("change", (e) => {
    state.geoShowTrack = e.target.checked;
    renderGeo(main);
  });
  main.querySelectorAll("[data-geo-pill]").forEach((btn) =>
    btn.addEventListener("click", () => {
      state.selectedGeoLoc = btn.dataset.geoPill;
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
            (cf) => `<div style="font-size:12px;color:#e2e8f0;"><strong>${esc(cf.id)} — ${esc(cf.title)}:</strong> ${esc(cf.description)} <span class="muted"><em>(Alt: ${esc(cf.alternative_explanation)})</em></span></div>`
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
              <p class="text-xs" style="margin-top:4px;color:#cbd5e1;"><strong>Next action:</strong> ${esc(l.recommended_action)}</p>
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
                  <td style="font-weight:500;color:#f1f5f9;white-space:nowrap;">${esc(a.action)}</td>
                  <td style="white-space:nowrap;">${esc(a.actor)}</td>
                  <td class="mono text-[11px] muted" style="white-space:nowrap;">${esc(a.timestamp_utc)}</td>
                  <td class="mono text-[11px] muted" style="max-width:260px;overflow-wrap:anywhere;">${esc(JSON.stringify(a.details || {}))}</td>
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
    if (e.key === "Escape") {
      closeImportModal();
      closeDrawer();
      closeMobileSidebar();
    }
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
      }

      state.importQueue = [];
      renderFileQueue();
      closeImportModal();
      e.target.reset();
      toast(
        `Imported ${totalFiles} file(s), indexed ${totalRecs} record(s) into FTS5.${dupHits ? ` ⚠ ${dupHits} near-duplicate image(s) flagged via dHash.` : ""}`,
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
