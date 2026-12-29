(() => {
  "use strict";

  const state = {
    workspace: "demo",
    summary: null,
    activeProjectId: "",
    analytics: null,
    activeSection: "overview",
    authMode: "none",
  };

  const titles = {
    overview: "Overview",
    research: "Research",
    strategy: "Strategy",
    campaign: "Campaign Studio",
    approvals: "Approvals",
    analytics: "Analytics",
    reports: "Reports",
  };

  const $ = (id) => document.getElementById(id);

  function esc(val) {
    return String(val ?? "")
      .replace(/&/g, "&amp;")
      .replace(/</g, "&lt;")
      .replace(/>/g, "&gt;")
      .replace(/"/g, "&quot;");
  }

  function formatTs(raw) {
    if (!raw) return "";
    const d = new Date(raw);
    if (Number.isNaN(d.getTime())) return String(raw);
    return d.toISOString().replace("T", " ").slice(0, 16) + " UTC";
  }

  function inlineMd(s) {
    return esc(s)
      .replace(/`([^`]+)`/g, "<code>$1</code>")
      .replace(/\*\*([^*]+)\*\*/g, "<strong>$1</strong>")
      .replace(/_([^_]+)_/g, "<em>$1</em>");
  }

  function renderMarkdown(md) {
    if (!md) return "<p class='muted'>No content available.</p>";
    const lines = String(md).replace(/\r\n/g, "\n").split("\n");
    const out = [];
    let i = 0;
    while (i < lines.length) {
      const line = lines[i].trimEnd();
      if (!line.trim()) { i++; continue; }
      if (line.trim().startsWith("|") && i + 1 < lines.length && lines[i + 1].trim().startsWith("|")) {
        const tableLines = [];
        while (i < lines.length && lines[i].trim().startsWith("|")) {
          tableLines.push(lines[i].trim());
          i++;
        }
        const rows = tableLines
          .filter((r) => !/^\|[\s\-:|]+\|$/.test(r))
          .map((r) => r.replace(/^\||\|$/g, "").split("|").map((c) => c.trim()));
        if (rows.length) {
          const head = `<thead><tr>${rows[0].map((c) => `<th>${inlineMd(c)}</th>`).join("")}</tr></thead>`;
          const body = `<tbody>${rows.slice(1).map((r) => `<tr>${r.map((c) => `<td>${inlineMd(c)}</td>`).join("")}</tr>`).join("")}</tbody>`;
          out.push(`<div class="table-wrap"><table>${head}${body}</table></div>`);
        }
        continue;
      }
      if (line.startsWith("> ")) { out.push(`<blockquote>${inlineMd(line.slice(2))}</blockquote>`); i++; continue; }
      if (line.startsWith("### ")) { out.push(`<h3>${inlineMd(line.slice(4))}</h3>`); i++; continue; }
      if (line.startsWith("## ")) { out.push(`<h2>${inlineMd(line.slice(3))}</h2>`); i++; continue; }
      if (line.startsWith("# ")) { out.push(`<h1>${inlineMd(line.slice(2))}</h1>`); i++; continue; }
      if (/^\s*[-*]\s+/.test(line)) {
        const items = [];
        while (i < lines.length && /^\s*[-*]\s+/.test(lines[i])) {
          items.push(`<li>${inlineMd(lines[i].replace(/^\s*[-*]\s+/, ""))}</li>`);
          i++;
        }
        out.push(`<ul>${items.join("")}</ul>`);
        continue;
      }
      out.push(`<p>${inlineMd(line)}</p>`);
      i++;
    }
    return out.join("");
  }

  function renderVariantCard(ch, v) {
    if (typeof v === "string") {
      return `<div class="sub-card"><strong>${esc(ch)}</strong><p class="muted" style="margin:6px 0 0;">${inlineMd(v)}</p></div>`;
    }
    const rows = Object.entries(v || {})
      .map(([k, val]) => {
        const label = k.replace(/_/g, " ");
        const txt = Array.isArray(val) ? val.join(", ") : (typeof val === "object" && val !== null ? Object.values(val).join(" · ") : String(val ?? ""));
        return `<div class="variant-kv"><strong>${esc(label)}:</strong> ${inlineMd(txt)}</div>`;
      })
      .join("");
    return `<div class="sub-card"><strong style="text-transform:capitalize;">${esc(ch)}</strong><div style="margin-top:6px;">${rows}</div></div>`;
  }

  function showBanner(msg, type = "info") {
    const el = $("statusBanner");
    if (!msg) {
      el.hidden = true;
      return;
    }
    el.textContent = msg;
    el.className = `status-banner ${type}`;
    el.hidden = false;
  }

  function headers(extra = {}) {
    return {
      "X-Workspace-Id": ($("workspaceInput").value || "demo").trim(),
      ...extra,
    };
  }

  function fmtMoney(val, currency = "INR") {
    const num = Number(val);
    if (val === null || val === undefined || val === "" || !Number.isFinite(num)) return "N/A";
    const c = String(currency || "INR").toUpperCase();
    const prefix = c === "INR" ? "₹" : (c === "USD" ? "$" : `${c} `);
    const locale = c === "INR" ? "en-IN" : "en-US";
    return `${prefix}${num.toLocaleString(locale, { maximumFractionDigits: 2 })}`;
  }

  function fmtNum(val, suffix = "", digits = 2) {
    const num = Number(val);
    if (val === null || val === undefined || val === "" || !Number.isFinite(num)) return "N/A";
    return `${num.toFixed(digits)}${suffix}`;
  }

  async function apiFetch(path, opts = {}) {
    const res = await fetch(path, {
      ...opts,
      headers: headers(opts.headers || {}),
    });
    const contentType = res.headers.get("content-type") || "";
    if (!res.ok) {
      if (res.status === 401 && path !== "/auth/session" && state.authMode === "cookie") {
        window.location.href = "/login";
        throw new Error("Session expired. Redirecting to sign in…");
      }
      let detail = `HTTP ${res.status}`;
      if (contentType.includes("application/json")) {
        const data = await res.json().catch(() => ({}));
        detail = data.error || data.detail || detail;
      }
      throw new Error(detail);
    }
    return contentType.includes("application/json") ? res.json() : res.text();
  }

  function getActiveProject() {
    const projects = state.summary?.projects || [];
    return projects.find((p) => p.project_id === state.activeProjectId) || projects[0] || null;
  }

  function matchesProject(item, project) {
    if (!project || !item) return false;
    if (item.project_id && item.project_id === project.project_id) return true;
    const b1 = String(item.brand_name || "").trim().toLowerCase();
    const b2 = String(project.brand_name || "").trim().toLowerCase();
    return Boolean(b1 && b2 && b1 === b2);
  }

  function resetReportPreview() {
    const el = $("reportPreview");
    if (el) {
      el.innerHTML = '<p class="muted">Click "Preview Report" to load the combined Markdown report for the selected project.</p>';
    }
  }

  function renderAll() {
    const project = getActiveProject();
    renderOverview(project);
    renderResearch(project);
    renderStrategy(project);
    renderCampaign(project);
    renderApprovals(project);
    renderAnalytics();
  }

  function renderOverview(project) {
    const researchCount = (state.summary?.research || []).length;
    const strategyCount = (state.summary?.strategies || []).length;
    const campaignCount = (state.summary?.campaigns || []).length;
    const evals = state.summary?.evaluations || [];
    const evalMatch = evals.find((e) => matchesProject(e, project));
    const hasResearch = (state.summary?.research || []).some((r) => matchesProject(r, project));
    const hasStrategy = (state.summary?.strategies || []).some((s) => matchesProject(s, project));
    const hasCampaign = (state.summary?.campaigns || []).some((c) => matchesProject(c, project));
    const hasEval = Boolean(evalMatch);

    $("projectSectionPills").innerHTML = project
      ? [
          ["research", "Research", hasResearch],
          ["strategy", "Strategy", hasStrategy],
          ["campaign", "Campaign", hasCampaign],
          ["approvals", "Approvals", hasEval],
        ]
          .map(([sec, lbl, ok]) => `<button type="button" class="section-pill ${ok ? "available" : ""}" data-jump="${sec}">${ok ? "✓" : "○"} ${esc(lbl)}</button>`)
          .join("")
      : "";
    $("projectSectionPills").querySelectorAll("[data-jump]").forEach((b) => {
      b.addEventListener("click", () => switchSection(b.dataset.jump));
    });

    $("overviewKpis").innerHTML = [
      ["Projects", (state.summary?.projects || []).length, `workspace: ${esc(state.workspace)}`],
      ["Research Reports", researchCount, "Illustrative / local"],
      ["Strategies", strategyCount, "Evidence-linked drafts"],
      ["Campaign Packages", campaignCount, "ready_to_publish = false"],
      ["Approval State", evalMatch?.approval_state || "NONE", evalMatch ? `risk: ${evalMatch.risk_level}` : "No evaluation"],
    ]
      .map(([k, v, s]) => `<div class="kpi-card"><div class="kpi-label">${esc(k)}</div><div class="kpi-value">${esc(v)}</div><div class="kpi-sub">${esc(s)}</div></div>`)
      .join("");

    if (!project) {
      $("overviewBrief").innerHTML = "No projects found in this workspace. Run <code>python -m marketing_crew.demo_seed</code> to seed illustrative data.";
      $("overviewActivity").textContent = "No activity recorded yet.";
      return;
    }

    $("overviewBrief").innerHTML = `
      <div class="meta-row">
        <span class="badge badge-info">${esc(project.data_provenance || "workspace_record")}</span>
        <span>Project ID: <code>${esc(project.project_id)}</code></span>
        <span>Platforms: ${esc((project.platforms || []).join(", ") || "N/A")}</span>
      </div>
      <p><strong>${esc(project.brand_name)}</strong> — ${esc(project.brand_description)}</p>
      <p class="muted"><strong>Audience:</strong> ${esc(project.target_audience)} · <strong>Objective:</strong> ${esc(project.marketing_objective)}</p>
    `;

    const projectEvals = project ? evals.filter((e) => matchesProject(e, project)) : [];
    const events = [];
    projectEvals.forEach((e) => {
      (e.audit_events || e.review_history || []).forEach((ev) => events.push({ eval_id: e.evaluation_id, ...ev }));
    });
    if (!events.length) {
      $("overviewActivity").textContent = "No human review transitions recorded yet for this project.";
    } else {
      $("overviewActivity").innerHTML = events
        .slice(-5)
        .reverse()
        .map((ev) => `<div style="margin-bottom:6px"><code>${esc(formatTs(ev.timestamp || ""))}</code> <strong>${esc(ev.actor || ev.reviewer || "system")}</strong> → <code>${esc(ev.new_status || ev.decision || ev.event_type)}</code> ${esc(ev.reason || "")}</div>`)
        .join("");
    }
  }

  function renderResearch(project) {
    const item = (state.summary?.research || []).find((r) => matchesProject(r, project));
    if (!item) {
      $("researchStatusBadge").textContent = "NOT AVAILABLE";
      $("researchSummary").textContent = "No research record found for this project in the current workspace.";
      $("evidenceTableWrap").innerHTML = "";
      $("researchConflicts").textContent = "None recorded.";
      return;
    }
    $("researchStatusBadge").textContent = item.approved_by_human ? "APPROVED" : "ILLUSTRATIVE · NEEDS VERIFICATION";
    $("researchSummary").innerHTML = `
      <div class="meta-row">
        <span>ID: <code>${esc(item.research_id)}</code></span>
        <span>Provenance: <code>${esc(item.data_provenance || "workspace_record")}</code></span>
        <span>Partial: <code>${esc(item.is_partial)}</code></span>
        <span>Conflicts: <code>${esc((item.conflicting_evidence || []).length)}</code></span>
      </div>
      <p>${esc(item.market_overview || "No overview provided.")}</p>
    `;

    const evs = item.evidence_registry || [];
    $("evidenceTableWrap").innerHTML = evs.length
      ? `<table><thead><tr><th>ID</th><th>Classification</th><th>Claim</th><th>Source</th></tr></thead><tbody>${evs
          .map(
            (ev) => `<tr><td><code>${esc(ev.claim_id)}</code></td><td><span class="badge badge-info">${esc(ev.classification || "unknown")}</span></td><td>${esc(ev.claim_text)}</td><td>${esc(ev.source_title)}<br><small class="muted">${esc(ev.source_ref)}</small></td></tr>`
          )
          .join("")}</tbody></table>`
      : "<p class='muted'>No evidence records stored.</p>";

    const conflicts = item.conflicting_evidence || [];
    const lims = item.source_limitations || [];
    let html = conflicts.length
      ? conflicts.map((c) => `<div><strong>Conflict:</strong> ${esc(c.reason || JSON.stringify(c))}</div>`).join("")
      : "<div class='muted'>No conflicting evidence flagged.</div>";
    if (lims.length) {
      html += `<ul style="margin:8px 0 0; padding-left:18px;">${lims.map((l) => `<li>${esc(l)}</li>`).join("")}</ul>`;
    }
    $("researchConflicts").innerHTML = html;
  }

  function renderStrategy(project) {
    const item = (state.summary?.strategies || []).find((s) => matchesProject(s, project));
    if (!item) {
      $("strategyStatusBadge").textContent = "NOT AVAILABLE";
      $("strategyMeta").innerHTML = "";
      $("strategyBody").textContent = "No strategy record found for this project.";
      return;
    }
    $("strategyStatusBadge").textContent = item.approved_by_human ? "APPROVED" : "DRAFT — UNAPPROVED";
    const cited = item.evidence_ids_cited || [];
    $("strategyMeta").innerHTML = `
      <span>ID: <code>${esc(item.strategy_id)}</code></span>
      <span>Research: <code>${esc(item.research_id || "none")}</code></span>
      <span>Evidence Cited: ${cited.length ? cited.map((e) => `<code>${esc(e)}</code>`).join(", ") : "none"}</span>
      <span>Illustrative: <code>${esc(item.is_illustrative)}</code></span>
    `;
    $("strategyBody").innerHTML = renderMarkdown(item.strategy_md || "");
  }

  function renderCampaign(project) {
    const item = (state.summary?.campaigns || []).find((c) => matchesProject(c, project));
    if (!item) {
      $("campaignStatusBadge").textContent = "NOT AVAILABLE";
      $("campaignOverview").textContent = "No campaign package found for this project.";
      $("budgetChart").innerHTML = "";
      $("campaignCalendar").textContent = "No content calendar available.";
      $("campaignVariants").innerHTML = "";
      return;
    }
    $("campaignStatusBadge").textContent = item.ready_to_publish ? "READY" : "DRAFT — NOT READY TO PUBLISH";
    $("campaignOverview").innerHTML = `
      <div class="meta-row">
        <span>ID: <code>${esc(item.package_id)}</code></span>
        <span>Channels: ${esc((item.channels || []).join(", "))}</span>
        <span>Governance: <code>${esc(item.governance_status || "unknown")}</code></span>
        <span>Ready to Publish: <code>${esc(item.ready_to_publish)}</code></span>
      </div>
      <p class="muted">No external ad accounts or social publishing integrations are connected.</p>
    `;

    const split = item.budget_allocation?.even_split || {};
    const vals = Object.values(split).map((n) => Number(n) || 0);
    const maxVal = Math.max(...vals, 1);
    $("budgetChart").innerHTML = Object.entries(split).length
      ? Object.entries(split)
          .map(
            ([ch, amt]) => `<div class="bar-row"><span>${esc(ch)}</span><div class="bar-track"><div class="bar-fill" style="width:${Math.round((amt / maxVal) * 100)}%"></div></div><span>₹${esc(amt)}</span></div>`
          )
          .join("")
      : "<span class='muted'>No simulated budget split present.</span>";

    $("campaignCalendar").innerHTML = renderMarkdown(item.instagram_calendar_md || "");

    const variants = item.creative_variants || {};
    $("campaignVariants").innerHTML = Object.entries(variants).length
      ? Object.entries(variants).map(([ch, v]) => renderVariantCard(ch, v)).join("")
      : "<span class='muted'>No channel variants stored.</span>";
  }

  function renderApprovals(project) {
    const item = (state.summary?.evaluations || []).find((e) => matchesProject(e, project));
    const btn = $("submitTransitionBtn");
    if (!item) {
      $("approvalStateBadge").textContent = "NO EVALUATION";
      $("approvalSummary").textContent = "No governance evaluation found for this project.";
      $("auditHistoryWrap").innerHTML = "";
      btn.disabled = true;
      return;
    }
    btn.disabled = false;
    $("approvalStateBadge").textContent = item.approval_state || "UNKNOWN";
    const failed = item.failed_gates || [];
    $("approvalSummary").innerHTML = `
      <div class="meta-row">
        <span>Evaluation ID: <code>${esc(item.evaluation_id)}</code></span>
        <span>Risk: <code>${esc(item.risk_level)}</code></span>
        <span>Approval Eligible: <code>${esc(item.approval_eligible)}</code></span>
      </div>
      ${failed.length ? `<div style="margin-top:8px;"><strong>Failed Gates:</strong><ul>${failed.map((g) => `<li>${esc(g)}</li>`).join("")}</ul></div>` : "<div class='muted'>No failed gates reported.</div>"}
    `;

    const history = (item.audit_events && item.audit_events.length) ? item.audit_events : (item.review_history || []);
    $("auditHistoryWrap").innerHTML = history.length
      ? `<table><thead><tr><th>Timestamp</th><th>Actor</th><th>Status</th><th>Reason</th></tr></thead><tbody>${history
          .map((h) => `<tr><td><code>${esc(formatTs(h.timestamp || h.reviewed_at || ""))}</code></td><td>${esc(h.actor || h.reviewer || "")}</td><td><code>${esc(h.new_status || h.decision || h.event_type || "")}</code></td><td>${esc(h.reason || "")}</td></tr>`)
          .join("")}</tbody></table>`
      : "<p class='muted'>No human review transitions recorded yet.</p>";
  }

  function renderAnalytics() {
    const data = state.analytics;
    if (!data) {
      $("analyticsKpis").innerHTML = "";
      $("analyticsChannelChart").innerHTML = "<span class='muted'>Import analytics to view platform breakdown.</span>";
      $("analyticsIssues").textContent = "No analytics imported yet. Load the P1 sample CSV or upload your own.";
      $("analyticsTableWrap").innerHTML = "";
      return;
    }
    const allRows = data.rows || [];
    const filterMode = $("analyticsFilterSelect")?.value || "all";
    const activeProj = getActiveProject();
    const brandNeedle = String(activeProj?.brand_name || "").trim().toLowerCase();
    const rows = (filterMode === "project" && brandNeedle)
      ? allRows.filter((r) => String(r.campaign || "").toLowerCase().includes(brandNeedle))
      : allRows;
    const summary = data.summary || {};
    const currencies = Array.isArray(summary.currencies) ? summary.currencies : [];
    const currencyLabel = currencies.length > 1 ? "MIXED" : (currencies[0] || "INR");
    const moneyCur = currencies.length === 1 ? currencies[0] : "INR";

    $("analyticsKpis").innerHTML = [
      ["Rows", rows.length, data.duplicate_count ? `SAMPLE (${data.duplicate_count} dup skipped)` : "SAMPLE / SIMULATED"],
      ["Spend", fmtMoney(summary.spend, moneyCur), currencyLabel],
      ["Revenue", fmtMoney(summary.revenue, moneyCur), currencyLabel],
      ["Blended CTR", fmtNum(summary.ctr_pct, "%"), "clicks / impressions"],
      ["CPC", fmtMoney(summary.cpc, moneyCur), "spend / clicks"],
      ["CPM", fmtMoney(summary.cpm, moneyCur), "spend / 1k impressions"],
      ["CPA", fmtMoney(summary.cpa, moneyCur), "spend / conversions"],
      ["Blended ROAS / MER", fmtNum(summary.roas ?? summary.mer, "x"), "revenue / spend"],
    ]
      .map(([k, v, s]) => `<div class="kpi-card"><div class="kpi-label">${esc(k)}</div><div class="kpi-value">${esc(v)}</div><div class="kpi-sub">${esc(s)}</div></div>`)
      .join("");

    const byPlatform = {};
    rows.forEach((r) => {
      const k = r.platform || "Unknown";
      const sp = Number(r.spend);
      byPlatform[k] = (byPlatform[k] || 0) + (Number.isFinite(sp) ? sp : 0);
    });
    const maxPlat = Math.max(...Object.values(byPlatform), 1);
    $("analyticsChannelChart").innerHTML = Object.entries(byPlatform)
      .map(([p, amt]) => `<div class="bar-row"><span>${esc(p)}</span><div class="bar-track"><div class="bar-fill" style="width:${Math.round((amt / maxPlat) * 100)}%"></div></div><span>${esc(fmtMoney(amt, moneyCur))}</span></div>`)
      .join("");

    const issues = data.issues || [];
    $("analyticsIssues").innerHTML = issues.length
      ? `<ul>${issues.map((i) => `<li>${esc(i)}</li>`).join("")}</ul>`
      : "<span class='badge badge-ok'>No data-quality issues detected</span>";

    $("analyticsTableWrap").innerHTML = rows.length
      ? `<table><thead><tr><th>Date</th><th>Platform</th><th>Campaign</th><th>Spend</th><th>Clicks</th><th>CTR</th><th>Conv.</th><th>ROAS</th></tr></thead><tbody>${rows
          .map((r) => `<tr><td>${esc(r.date || "—")}</td><td>${esc(r.platform || "—")}</td><td>${esc(r.campaign || "—")}</td><td>${esc(fmtMoney(r.spend, r.currency || moneyCur))}</td><td>${esc(r.clicks ?? "N/A")}</td><td>${esc(fmtNum(r.ctr_pct, "%"))}</td><td>${esc(r.conversions ?? "N/A")}</td><td>${esc(fmtNum(r.roas, "x"))}</td></tr>`)
          .join("")}</tbody></table>`
      : (filterMode === "project" && allRows.length
          ? `<p class="muted">No imported analytics rows match "${esc(activeProj?.brand_name || "")}". Switch filter to "All workspace rows" to view the full dataset.</p>`
          : "");
  }

  async function loadHealthAndWorkspace() {
    showBanner("Loading workspace data…", "info");
    try {
      const session = await apiFetch("/auth/session");
      state.authMode = session.auth_mode || "none";
      if (session.auth_enabled && !session.authenticated) {
        window.location.href = "/login";
        return;
      }
      $("logoutBtn").hidden = session.auth_mode !== "cookie";
      if (session.workspace_scope) {
        $("workspaceInput").value = session.workspace_scope;
        $("workspaceInput").disabled = true;
      }
      $("authNote").textContent = session.auth_mode === "cookie"
        ? (session.workspace_scope ? `Signed in (locked to '${session.workspace_scope}').` : "Signed in via HttpOnly session.")
        : "Local dev mode: auth disabled.";

      state.workspace = ($("workspaceInput").value || "demo").trim();
      state.summary = await apiFetch("/v1/workspace/summary");
      if (state.summary && state.summary.analytics) {
        state.analytics = state.summary.analytics;
      } else {
        state.analytics = null;
      }

      const sel = $("projectSelect");
      const projects = state.summary.projects || [];
      if (!projects.length) {
        sel.innerHTML = '<option value="">No projects in workspace</option>';
        state.activeProjectId = "";
      } else {
        sel.innerHTML = projects
          .map((p) => `<option value="${esc(p.project_id)}">${esc(p.brand_name)} (${esc(p.project_id)})</option>`)
          .join("");
        if (!projects.some((p) => p.project_id === state.activeProjectId)) {
          state.activeProjectId = projects[0].project_id;
          resetReportPreview();
        }
        sel.value = state.activeProjectId;
      }
      renderAll();
      showBanner("", "info");
    } catch (err) {
      showBanner(`Error loading workspace: ${err.message}`, "error");
    }
  }

  function switchSection(name) {
    state.activeSection = name;
    $("pageTitle").textContent = titles[name] || name;
    document.querySelectorAll(".nav-item").forEach((b) => {
      const active = b.dataset.section === name;
      b.classList.toggle("active", active);
      b.setAttribute("aria-selected", String(active));
    });
    document.querySelectorAll(".panel").forEach((p) => {
      const active = p.dataset.section === name;
      p.classList.toggle("active", active);
      p.hidden = !active;
    });
    closeDrawer();
  }

  function closeDrawer() {
    $("sidebar").classList.remove("open");
    $("sidebarBackdrop").hidden = true;
    $("mobileToggle").setAttribute("aria-expanded", "false");
  }

  // Event wiring
  document.querySelectorAll(".nav-item").forEach((btn) => {
    btn.addEventListener("click", () => switchSection(btn.dataset.section));
  });

  $("mobileToggle").addEventListener("click", () => {
    const open = $("sidebar").classList.toggle("open");
    $("sidebarBackdrop").hidden = !open;
    $("mobileToggle").setAttribute("aria-expanded", String(open));
  });
  $("sidebarBackdrop").addEventListener("click", closeDrawer);
  document.addEventListener("keydown", (e) => {
    if (e.key === "Escape") closeDrawer();
  });

  $("projectSelect").addEventListener("change", (e) => {
    state.activeProjectId = e.target.value;
    resetReportPreview();
    renderAll();
  });

  $("refreshBtn").addEventListener("click", loadHealthAndWorkspace);

  $("logoutBtn").addEventListener("click", async () => {
    try {
      await fetch("/auth/logout", { method: "POST" });
    } finally {
      window.location.href = "/login";
    }
  });

  $("transitionForm").addEventListener("submit", async (e) => {
    e.preventDefault();
    const project = getActiveProject();
    const item = (state.summary?.evaluations || []).find((ev) => matchesProject(ev, project));
    if (!item) return;

    const actor = $("actorInput").value.trim();
    const new_status = $("statusSelect").value;
    const reason = $("reasonInput").value.trim();

    $("confirmText").textContent = `Transition evaluation ${item.evaluation_id} to ${new_status} as "${actor}"?`;
    const dialog = $("confirmDialog");
    dialog.showModal();
    const choice = await new Promise((resolve) => {
      dialog.addEventListener("close", () => resolve(dialog.returnValue), { once: true });
    });
    if (choice !== "confirm") return;

    try {
      await apiFetch(`/v1/evaluations/${encodeURIComponent(item.evaluation_id)}/transition`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ actor, new_status, reason }),
      });
      showBanner(`Transitioned ${item.evaluation_id} to ${new_status}.`, "success");
      await loadHealthAndWorkspace();
    } catch (err) {
      showBanner(`Transition rejected: ${err.message}`, "error");
    }
  });

  function projectBriefPayload(project) {
    return {
      project_id: project.project_id,
      brand_name: project.brand_name,
      brand_description: project.brand_description,
      product_category: project.product_category,
      target_audience: project.target_audience,
      marketing_objective: project.marketing_objective,
      brand_voice: project.brand_voice,
      content_pillars: project.content_pillars || ["Education"],
      platforms: project.platforms || ["Instagram"],
      campaign_duration: project.campaign_duration || "7-day pilot sprint",
      verified_info: project.verified_info || {},
    };
  }

  $("createProjectForm").addEventListener("submit", async (e) => {
    e.preventDefault();
    const platforms = $("newPlatforms").value.split(",").map((s) => s.trim()).filter(Boolean);
    const content_pillars = $("newPillars").value.split(",").map((s) => s.trim()).filter(Boolean);
    const brief = {
      brand_name: $("newBrandName").value.trim(),
      brand_description: $("newBrandDesc").value.trim(),
      product_category: $("newCategory").value.trim(),
      target_audience: $("newAudience").value.trim(),
      marketing_objective: $("newObjective").value.trim(),
      brand_voice: $("newVoice").value.trim(),
      platforms,
      content_pillars,
      campaign_duration: $("newDuration").value.trim(),
    };
    try {
      const res = await apiFetch("/v1/projects", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ brief }),
      });
      state.activeProjectId = res.project.project_id;
      resetReportPreview();
      $("createProjectForm").reset();
      showBanner(`Created project ${res.project.brand_name} (${res.project.project_id}).`, "success");
      await loadHealthAndWorkspace();
    } catch (err) {
      showBanner(`Project creation failed: ${err.message}`, "error");
    }
  });

  $("runResearchBtn").addEventListener("click", async () => {
    const project = getActiveProject();
    if (!project) { showBanner("Create or select a project first.", "error"); return; }
    try {
      const res = await apiFetch("/v1/research", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ brief: projectBriefPayload(project) }),
      });
      showBanner(`Research run completed (${res.report.research_id}).`, "success");
      await loadHealthAndWorkspace();
    } catch (err) {
      showBanner(`Research run failed: ${err.message}`, "error");
    }
  });

  $("generateStrategyBtn").addEventListener("click", async () => {
    const project = getActiveProject();
    if (!project) { showBanner("Create or select a project first.", "error"); return; }
    try {
      const res = await apiFetch("/v1/strategy", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ brief: projectBriefPayload(project) }),
      });
      showBanner(`Strategy generated (${res.strategy.strategy_id}).`, "success");
      await loadHealthAndWorkspace();
    } catch (err) {
      showBanner(`Strategy generation failed: ${err.message}`, "error");
    }
  });

  $("createCampaignBtn").addEventListener("click", async () => {
    const project = getActiveProject();
    if (!project) { showBanner("Create or select a project first.", "error"); return; }
    const strat = (state.summary?.strategies || []).find((s) => matchesProject(s, project));
    const resRec = (state.summary?.research || []).find((r) => matchesProject(r, project));
    const evalRec = (state.summary?.evaluations || []).find((ev) => matchesProject(ev, project));
    const strategy_md = strat?.strategy_md || `# Strategy Draft — ${project.brand_name}\n\n[VERIFY DETAILS]`;
    const pillars = (Array.isArray(project.content_pillars) && project.content_pillars.length)
      ? project.content_pillars
      : ["Education", "Utility", "Community"];
    const pAt = (i) => pillars[i % pillars.length];
    const instagram_calendar_md = [
      `# ${project.brand_name} 7-Day Content Calendar (Draft)`,
      "",
      `- Day 1: Awareness hook introducing ${pAt(0)} [VERIFY SPECS]`,
      `- Day 2: Problem-solution Reel on ${pAt(1)} [VERIFY DETAILS]`,
      `- Day 3: Educational carousel covering ${pAt(2)} [VERIFY SOURCES]`,
      `- Day 4: Behind-the-scenes or FAQ post for ${project.target_audience} [VERIFY CLAIMS]`,
      `- Day 5: Side-by-side buyer checklist under ${pAt(0)} [VERIFY PRICE]`,
      `- Day 6: Community prompt / poll aligned with ${project.brand_voice} voice [VERIFY OFFER]`,
      `- Day 7: Weekly recap with clear next-step CTA [VERIFY CTA LINK]`,
    ].join("\n");
    const supportedChannels = ["instagram", "facebook", "linkedin", "email", "blog", "ad_copy", "landing_page"];
    const channels = (Array.isArray(project.platforms) ? project.platforms : [])
      .map((p) => String(p || "").trim().toLowerCase())
      .filter((p) => supportedChannels.includes(p));
    if (!channels.length) {
      showBanner(
        `No supported Campaign Studio channels found for this project. Supported channels: ${supportedChannels.join(", ")}.`,
        "error"
      );
      return;
    }
    try {
      const res = await apiFetch("/v1/campaigns", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          brief: projectBriefPayload(project),
          strategy_md,
          instagram_calendar_md,
          channels,
          research_id: resRec?.research_id || null,
          eval_id: evalRec?.evaluation_id || null,
        }),
      });
      showBanner(`Campaign draft created (${res.campaign.package_id}).`, "success");
      await loadHealthAndWorkspace();
    } catch (err) {
      showBanner(`Campaign creation failed: ${err.message}`, "error");
    }
  });

  $("runEvaluationBtn").addEventListener("click", async () => {
    const project = getActiveProject();
    if (!project) { showBanner("Create or select a project first.", "error"); return; }
    const strat = (state.summary?.strategies || []).find((s) => matchesProject(s, project));
    const camp = (state.summary?.campaigns || []).find((c) => matchesProject(c, project));
    const resRec = (state.summary?.research || []).find((r) => matchesProject(r, project));
    const strategy_md = strat?.strategy_md || `# Strategy Draft — ${project.brand_name}\n\n[VERIFY DETAILS]`;
    const calendar_md = camp?.instagram_calendar_md || `# ${project.brand_name} Draft Calendar\n\n[VERIFY DETAILS]`;
    try {
      const res = await apiFetch("/v1/evaluations", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          brief: projectBriefPayload(project),
          strategy_md,
          calendar_md,
          research_id: resRec?.research_id || null,
        }),
      });
      showBanner(`Evaluation created (${res.evaluation.evaluation_id}, risk=${res.evaluation.risk_level}).`, "success");
      await loadHealthAndWorkspace();
    } catch (err) {
      showBanner(`Evaluation failed: ${err.message}`, "error");
    }
  });

  $("loadSampleCsvBtn").addEventListener("click", async () => {
    try {
      const csv = await apiFetch("/v1/demo/sample-csv");
      $("csvTextArea").value = csv;
      const res = await apiFetch("/v1/analytics/import", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ csv_text: csv, source_name: "p1_sample_fixture" }),
      });
      state.analytics = res.analytics;
      renderAnalytics();
      showBanner(`Loaded, analyzed & persisted ${res.analytics.rows.length} simulated rows.`, "success");
    } catch (err) {
      showBanner(`Failed to load/analyze sample CSV: ${err.message}`, "error");
    }
  });

  $("csvFileInput").addEventListener("change", async (e) => {
    const file = e.target.files?.[0];
    if (!file) return;
    $("csvTextArea").value = await file.text();
  });

  $("analyticsFilterSelect").addEventListener("change", renderAnalytics);

  $("importCsvBtn").addEventListener("click", async () => {
    const csv_text = $("csvTextArea").value.trim();
    if (!csv_text) {
      showBanner("Provide CSV text first.", "error");
      return;
    }
    try {
      const res = await apiFetch("/v1/analytics/import", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ csv_text, source_name: "local_demo_ui" }),
      });
      state.analytics = res.analytics;
      renderAnalytics();
      showBanner(`Imported & persisted ${res.analytics.rows.length} rows via /v1/analytics/import.`, "success");
    } catch (err) {
      showBanner(`Analytics import failed: ${err.message}`, "error");
    }
  });

  $("previewReportBtn").addEventListener("click", async () => {
    const project = getActiveProject();
    if (!project) {
      showBanner("Select a project first.", "error");
      return;
    }
    try {
      const md = await apiFetch(`/v1/export/${encodeURIComponent(project.project_id)}`);
      $("reportPreview").innerHTML = renderMarkdown(md);
      showBanner(`Loaded combined report for ${project.project_id}.`, "success");
    } catch (err) {
      showBanner(`Export failed: ${err.message}`, "error");
    }
  });

  $("downloadReportBtn").addEventListener("click", async () => {
    const project = getActiveProject();
    if (!project) {
      showBanner("Select a project first.", "error");
      return;
    }
    try {
      const md = await apiFetch(`/v1/export/${encodeURIComponent(project.project_id)}`);
      const blob = new Blob([md], { type: "text/markdown;charset=utf-8" });
      const url = URL.createObjectURL(blob);
      const a = document.createElement("a");
      a.href = url;
      a.download = `${project.project_id}-report.md`;
      a.click();
      URL.revokeObjectURL(url);
    } catch (err) {
      showBanner(`Download failed: ${err.message}`, "error");
    }
  });

  // Theme toggle (matches RankPulse data-theme="light" / default dark)
  function syncThemeButton() {
    const isLight = document.documentElement.getAttribute("data-theme") === "light";
    $("themeToggleBtn").textContent = isLight ? "Theme: Light" : "Theme: Dark";
  }
  try {
    if (localStorage.getItem("amc_theme") === "light") {
      document.documentElement.setAttribute("data-theme", "light");
    }
  } catch (_) {}
  syncThemeButton();
  $("themeToggleBtn").addEventListener("click", () => {
    const isLight = document.documentElement.getAttribute("data-theme") === "light";
    if (isLight) {
      document.documentElement.removeAttribute("data-theme");
      try { localStorage.setItem("amc_theme", "dark"); } catch (_) {}
    } else {
      document.documentElement.setAttribute("data-theme", "light");
      try { localStorage.setItem("amc_theme", "light"); } catch (_) {}
    }
    syncThemeButton();
  });

  loadHealthAndWorkspace();
})();
