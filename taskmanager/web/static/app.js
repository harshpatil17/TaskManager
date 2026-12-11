(() => {
  "use strict";

  const state = {
    activeTab: "processes",
    data: null,
    searchQuery: "",
    sortOption: "CPU_DESC",
    selectedCond: "CPU_THRESHOLD",
    selectedInterval: 5,
    pendingKill: null,
  };

  const els = {
    topTitle: document.getElementById("top-title"),
    mainContent: document.getElementById("main-content"),
    navItems: document.querySelectorAll(".nav-item"),
    themeToggleBtn: document.getElementById("theme-toggle-btn"),
    refreshBtn: document.getElementById("refresh-btn"),
    newRuleBtn: document.getElementById("new-rule-btn"),
    toastBanner: document.getElementById("toast-banner"),

    ruleModal: document.getElementById("rule-modal-backdrop"),
    ruleClose: document.getElementById("rule-modal-close"),
    ruleCancel: document.getElementById("rule-cancel-btn"),
    ruleForm: document.getElementById("rule-form"),
    ruleTargetInput: document.getElementById("rule-target-input"),
    ruleTargetError: document.getElementById("rule-target-error"),
    ruleLabelInput: document.getElementById("rule-label-input"),
    ruleCpuSlider: document.getElementById("rule-cpu-slider"),
    ruleCpuValue: document.getElementById("rule-cpu-value"),
    cpuLimitGroup: document.getElementById("cpu-limit-group"),
    intervalGroup: document.getElementById("interval-group"),
    idleNote: document.getElementById("idle-note"),

    killModal: document.getElementById("kill-modal-backdrop"),
    killDesc: document.getElementById("kill-modal-desc"),
    killCancel: document.getElementById("kill-cancel-btn"),
    killConfirm: document.getElementById("kill-confirm-btn"),
  };

  function escapeHtml(val) {
    return String(val)
      .replaceAll("&", "&amp;")
      .replaceAll("<", "&lt;")
      .replaceAll(">", "&gt;")
      .replaceAll('"', "&quot;")
      .replaceAll("'", "&#39;");
  }

  function cpuClass(cpu) {
    if (cpu >= 40) return "cpu-high";
    if (cpu >= 15) return "cpu-med";
    return "cpu-low";
  }

  function cpuColorVar(cpu) {
    if (cpu >= 40) return "var(--cpu-high)";
    if (cpu >= 15) return "var(--cpu-med)";
    return "var(--cpu-low)";
  }

  function showToast(msg) {
    els.toastBanner.textContent = msg;
    els.toastBanner.classList.remove("hidden");
    setTimeout(() => els.toastBanner.classList.add("hidden"), 4000);
  }

  function buildQuery() {
    const p = new URLSearchParams();
    if (state.searchQuery) p.set("query", state.searchQuery);
    p.set("sort", state.sortOption);
    return p.toString();
  }

  async function fetchState(refreshNow = false) {
    const endpoint = refreshNow ? "/api/refresh" : "/api/state";
    try {
      const res = await fetch(`${endpoint}?${buildQuery()}`);
      if (!res.ok) return;
      applyState(await res.json());
    } catch {
      // Keep UI intact during transient disconnects
    }
  }

  function applyState(payload) {
    state.data = payload;
    const isDark = payload.preferences.dark_theme;
    document.documentElement.setAttribute("data-theme", isDark ? "DARK" : "LIGHT");
    els.themeToggleBtn.textContent = isDark ? "Light Mode" : "Dark Mode";
    render();
  }

  function buildSparklineSvg(points, totalCpu) {
    const arr = points && points.length >= 2 ? points : [totalCpu, totalCpu];
    const w = 600;
    const h = 76;
    const step = w / Math.max(1, arr.length - 1);
    const coords = arr.map((v, i) => {
      const x = (i * step).toFixed(1);
      const clamped = Math.max(0, Math.min(100, v));
      const y = (h - 6 - (clamped / 100) * (h - 12)).toFixed(1);
      return `${x},${y}`;
    });
    const stroke = cpuColorVar(totalCpu);
    return `
      <svg class="sparkline-svg" viewBox="0 0 ${w} ${h}" preserveAspectRatio="none" aria-hidden="true">
        <line x1="0" y1="${h / 2}" x2="${w}" y2="${h / 2}" stroke="var(--border)" stroke-dasharray="4 4"></line>
        <polyline fill="none" stroke="${stroke}" stroke-width="3" stroke-linecap="round" stroke-linejoin="round" points="${coords.join(" ")}"></polyline>
      </svg>`;
  }

  function render() {
    if (!state.data) return;
    const titles = {
      processes: "Task Manager",
      rules: "Auto-Terminate Rules",
      logs: "Termination Activity",
    };
    els.topTitle.textContent = titles[state.activeTab];
    els.navItems.forEach((b) => {
      b.classList.toggle("active", b.getAttribute("data-tab") === state.activeTab);
    });

    if (state.activeTab === "processes") renderProcessesTab();
    else if (state.activeTab === "rules") renderRulesTab();
    else renderLogsTab();
  }

  function renderProcessesTab() {
    const sys = state.data.system;
    const prefs = state.data.preferences;
    const procs = state.data.processes;
    const activeRuleTargets = new Set(
      state.data.rules.filter((r) => r.enabled).map((r) => r.target_process.toLowerCase())
    );
    const ramPct = sys.total_ram_mb > 0 ? Math.min(100, (sys.used_ram_mb / sys.total_ram_mb) * 100) : 0;

    // Preserve search input focus if already rendered
    const existingSearch = document.getElementById("proc-search-input");
    const hadFocus = document.activeElement === existingSearch;

    els.mainContent.innerHTML = `
      <section class="summary-card">
        <div class="summary-top">
          <div>
            <div class="muted small">System CPU Utilization</div>
            <div class="cpu-big ${cpuClass(sys.total_cpu_percent)}">${sys.total_cpu_percent.toFixed(1)}%</div>
            <div class="muted small">${sys.core_count} cores • ${sys.total_process_count} running processes</div>
          </div>
          <div class="mode-switch">
            ${[
              ["WINDOWS_LIVE", "Live PC"],
              ["ANDROID_DEMO", "Android Demo"],
              ["ADB_ANDROID", "Android (ADB)"],
            ]
              .map(
                ([val, label]) =>
                  `<button type="button" class="chip ${prefs.source_mode === val ? "selected" : ""}" data-source-mode="${val}">${label}</button>`
              )
              .join("")}
          </div>
        </div>
        ${buildSparklineSvg(sys.cpu_history, sys.total_cpu_percent)}
        <div class="ram-row">
          <span class="muted">Memory Usage</span>
          <strong>${sys.used_ram_mb} / ${sys.total_ram_mb} MB</strong>
        </div>
        <div class="bar-track">
          <div class="bar-fill" style="width:${ramPct.toFixed(1)}%;background:var(--primary)"></div>
        </div>
        <p class="status-note">${escapeHtml(sys.status_note)}</p>
      </section>

      <section class="controls-panel">
        <div class="search-row">
          <div class="search-box">
            <input id="proc-search-input" type="text" value="${escapeHtml(state.searchQuery)}" placeholder="Search process, package, or PID..." />
            ${state.searchQuery ? `<button id="proc-search-clear" class="btn btn-tonal btn-sm" type="button">Clear</button>` : ""}
          </div>
          ${
            prefs.source_mode === "WINDOWS_LIVE"
              ? `<button id="spawn-worker-btn" class="btn btn-tonal" type="button">Spawn CPU Test Worker</button>`
              : ""
          }
          ${
            sys.active_test_worker_pids.length
              ? `<button id="stop-worker-btn" class="btn btn-danger" type="button">Stop Test Workers (${sys.active_test_worker_pids.length})</button>`
              : ""
          }
        </div>
        <div class="chip-group">
          ${[
            ["CPU_DESC", "Sort: CPU %"],
            ["MEMORY_DESC", "Sort: Memory"],
            ["NAME_ASC", "Sort: Name"],
          ]
            .map(
              ([opt, label]) =>
                `<button type="button" class="chip ${state.sortOption === opt ? "selected" : ""}" data-sort="${opt}">${label}</button>`
            )
            .join("")}
          <button id="toggle-protected-btn" type="button" class="chip ${prefs.show_protected_processes ? "selected" : ""}">
            Show Protected / System
          </button>
        </div>
      </section>

      <section class="list-stack" id="proc-list">
        ${
          procs.length
            ? procs
                .map((p) => {
                  const hasRule = activeRuleTargets.has(p.process_name.toLowerCase());
                  return `
                  <article class="proc-card">
                    <div class="proc-head">
                      <div>
                        <h3 class="proc-name">${escapeHtml(p.display_name)}</h3>
                        <div class="proc-meta">${escapeHtml(p.process_name)} • PID ${p.pid} • ${p.thread_count} threads</div>
                      </div>
                      <div class="proc-metrics">
                        <div class="proc-cpu ${cpuClass(p.cpu_percent)}">${p.cpu_percent.toFixed(1)}% CPU</div>
                        <div class="proc-mem">${p.memory_mb.toFixed(1)} MB</div>
                      </div>
                    </div>
                    <div class="bar-track">
                      <div class="bar-fill" style="width:${Math.min(100, p.cpu_percent).toFixed(1)}%;background:${cpuColorVar(p.cpu_percent)}"></div>
                    </div>
                    <div class="proc-footer">
                      <div class="pill-row">
                        <span class="pill">${escapeHtml(p.importance_label)}</span>
                        <span class="pill">${escapeHtml(p.source_tag)}</span>
                        ${hasRule ? `<span class="pill pill-primary">Auto-rule active</span>` : ""}
                        ${p.is_protected ? `<span class="pill">Protected</span>` : ""}
                      </div>
                      ${
                        p.is_self || p.is_protected
                          ? ""
                          : `
                        <div class="proc-actions">
                          <button type="button" class="btn btn-tonal btn-sm" data-rule-proc="${escapeHtml(p.process_name)}" data-rule-label="${escapeHtml(p.display_name)}">Auto-Terminate</button>
                          <button type="button" class="btn btn-danger btn-sm" data-kill-pid="${p.pid}">End Task</button>
                        </div>`
                      }
                    </div>
                  </article>`;
                })
                .join("")
            : `<div class="empty-box muted">No processes matched your filter.</div>`
        }
      </section>`;

    const searchInput = document.getElementById("proc-search-input");
    if (hadFocus && searchInput) {
      searchInput.focus();
      searchInput.setSelectionRange(searchInput.value.length, searchInput.value.length);
    }

    searchInput?.addEventListener("input", () => {
      state.searchQuery = searchInput.value;
      fetchState(false);
    });
    document.getElementById("proc-search-clear")?.addEventListener("click", () => {
      state.searchQuery = "";
      fetchState(false);
    });
    document.querySelectorAll("[data-source-mode]").forEach((b) => {
      b.addEventListener("click", () =>
        updatePreferences({ source_mode: b.getAttribute("data-source-mode") })
      );
    });
    document.querySelectorAll("[data-sort]").forEach((b) => {
      b.addEventListener("click", () => {
        state.sortOption = b.getAttribute("data-sort");
        fetchState(false);
      });
    });
    document.getElementById("toggle-protected-btn")?.addEventListener("click", () => {
      updatePreferences({ show_protected_processes: !prefs.show_protected_processes });
    });
    document.getElementById("spawn-worker-btn")?.addEventListener("click", async () => {
      const res = await fetch(`/api/test-worker/spawn?${buildQuery()}`, { method: "POST" });
      if (res.ok) {
        const payload = await res.json();
        showToast(`Spawned CPU test worker (python.exe PID ${payload.pid})`);
        applyState(payload.state);
      }
    });
    document.getElementById("stop-worker-btn")?.addEventListener("click", async () => {
      const res = await fetch(`/api/test-worker/stop?${buildQuery()}`, { method: "POST" });
      if (res.ok) {
        applyState((await res.json()).state);
      }
    });

    const procMap = new Map(procs.map((p) => [p.pid, p]));
    document.querySelectorAll("[data-kill-pid]").forEach((b) => {
      b.addEventListener("click", () => {
        const proc = procMap.get(Number(b.getAttribute("data-kill-pid")));
        if (proc) openKillConfirm(proc);
      });
    });
    document.querySelectorAll("[data-rule-proc]").forEach((b) => {
      b.addEventListener("click", () => {
        openRuleModal(b.getAttribute("data-rule-proc"), b.getAttribute("data-rule-label"));
      });
    });
  }

  function renderRulesTab() {
    const prefs = state.data.preferences;
    const rules = state.data.rules;

    els.mainContent.innerHTML = `
      <section class="summary-card">
        <div class="summary-top" style="margin-bottom:0">
          <div>
            <h3 style="margin:0 0 4px">Automatic Process Termination Engine</h3>
            <p class="muted small" style="margin:0">
              ${
                prefs.auto_termination_active
                  ? "Actively monitoring CPU utilization &amp; terminating matching processes automatically."
                  : "Paused. Enable to let rules terminate matching processes automatically."
              }
            </p>
          </div>
          <label class="switch">
            <input id="auto-engine-toggle" type="checkbox" ${prefs.auto_termination_active ? "checked" : ""} />
            <span class="slider"></span>
          </label>
        </div>
      </section>

      <section class="list-stack">
        ${
          rules.length
            ? rules
                .map((r) => {
                  const triggerText =
                    r.condition_type === "CPU_THRESHOLD"
                      ? `Terminate when CPU >= ${r.cpu_threshold_percent.toFixed(0)}%`
                      : r.condition_type === "SCHEDULED_INTERVAL"
                      ? `Terminate every ${r.interval_minutes} minute(s)`
                      : "Terminate whenever in background";
                  const lastText = r.last_triggered_at_millis
                    ? ` • Last triggered ${new Date(r.last_triggered_at_millis).toLocaleTimeString()}`
                    : "";
                  return `
                  <article class="rule-card">
                    <div class="proc-head" style="margin-bottom:4px">
                      <div>
                        <h3 class="proc-name">${escapeHtml(r.display_name)}</h3>
                        <div class="proc-meta">${escapeHtml(r.target_process)}</div>
                      </div>
                      <div class="proc-actions" style="align-items:center">
                        <label class="switch">
                          <input type="checkbox" data-rule-toggle="${escapeHtml(r.id)}" ${r.enabled ? "checked" : ""} />
                          <span class="slider"></span>
                        </label>
                        <button type="button" class="btn btn-danger btn-sm" data-rule-delete="${escapeHtml(r.id)}">Delete</button>
                      </div>
                    </div>
                    <div class="pill-row">
                      <span class="pill pill-primary">${escapeHtml(triggerText)}</span>
                      <span class="pill">Triggered ${r.kill_count} time(s)${escapeHtml(lastText)}</span>
                    </div>
                  </article>`;
                })
                .join("")
            : `
            <div class="empty-box">
              <h3>No auto-terminate rules yet</h3>
              <p class="muted">Create a rule for any process (for example, <code>python.exe</code> or <code>com.video.streambox</code>) to terminate it automatically when CPU exceeds a threshold.</p>
              <button id="empty-create-rule" class="btn btn-primary" type="button">+ Create Auto-Rule</button>
            </div>`
        }
      </section>`;

    document.getElementById("auto-engine-toggle")?.addEventListener("change", (e) => {
      updatePreferences({ auto_termination_active: e.target.checked });
    });
    document.getElementById("empty-create-rule")?.addEventListener("click", () => openRuleModal("", ""));

    document.querySelectorAll("[data-rule-toggle]").forEach((cb) => {
      cb.addEventListener("change", async () => {
        const id = cb.getAttribute("data-rule-toggle");
        const res = await fetch(`/api/rules/${encodeURIComponent(id)}/toggle?${buildQuery()}`, {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ enabled: cb.checked }),
        });
        if (res.ok) applyState((await res.json()).state);
      });
    });

    document.querySelectorAll("[data-rule-delete]").forEach((btn) => {
      btn.addEventListener("click", async () => {
        const id = btn.getAttribute("data-rule-delete");
        const res = await fetch(`/api/rules/${encodeURIComponent(id)}?${buildQuery()}`, {
          method: "DELETE",
        });
        if (res.ok) applyState((await res.json()).state);
      });
    });
  }

  function renderLogsTab() {
    const logs = state.data.logs;
    els.mainContent.innerHTML = `
      <div style="display:flex;justify-content:space-between;align-items:center;margin-bottom:12px">
        <strong>Termination History (${logs.length})</strong>
        ${logs.length ? `<button id="clear-logs-btn" class="btn btn-tonal btn-sm" type="button">Clear Logs</button>` : ""}
      </div>
      <section class="list-stack">
        ${
          logs.length
            ? logs
                .map(
                  (entry) => `
                  <article class="log-card">
                    <div class="proc-head" style="margin-bottom:6px">
                      <div>
                        <h3 class="proc-name">${escapeHtml(entry.display_name)}</h3>
                        <div class="proc-meta">${escapeHtml(entry.reason)} • ${entry.cpu_at_termination.toFixed(1)}% CPU • PID ${entry.pid}</div>
                      </div>
                      <span class="pill ${entry.succeeded ? "pill-low" : "pill-high"}">
                        ${entry.succeeded ? (entry.is_automatic ? "Auto-Terminated" : "Terminated") : "Blocked / Failed"}
                      </span>
                    </div>
                    <div class="proc-meta">${escapeHtml(entry.detail)} • ${new Date(entry.timestamp_millis).toLocaleString()}</div>
                  </article>`
                )
                .join("")
            : `<div class="empty-box muted">No terminations recorded yet.</div>`
        }
      </section>`;

    document.getElementById("clear-logs-btn")?.addEventListener("click", async () => {
      const res = await fetch(`/api/logs/clear?${buildQuery()}`, { method: "POST" });
      if (res.ok) applyState((await res.json()).state);
    });
  }

  async function updatePreferences(patch) {
    const res = await fetch(`/api/preferences?${buildQuery()}`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(patch),
    });
    if (res.ok) applyState((await res.json()).state);
  }

  function openRuleModal(targetProcess, displayName) {
    els.ruleTargetInput.value = targetProcess || "";
    els.ruleLabelInput.value = displayName || "";
    els.ruleTargetError.textContent = "";
    state.selectedCond = "CPU_THRESHOLD";
    state.selectedInterval = 5;
    els.ruleCpuSlider.value = "35";
    els.ruleCpuValue.textContent = "35%";
    syncRuleModalChips();
    els.ruleModal.classList.remove("hidden");
    els.ruleTargetInput.focus();
  }

  function syncRuleModalChips() {
    document.querySelectorAll("#condition-chips .chip").forEach((b) => {
      b.classList.toggle("selected", b.getAttribute("data-cond") === state.selectedCond);
    });
    document.querySelectorAll("#interval-chips .chip").forEach((b) => {
      b.classList.toggle("selected", Number(b.getAttribute("data-interval")) === state.selectedInterval);
    });
    els.cpuLimitGroup.classList.toggle("hidden", state.selectedCond !== "CPU_THRESHOLD");
    els.intervalGroup.classList.toggle("hidden", state.selectedCond !== "SCHEDULED_INTERVAL");
    els.idleNote.classList.toggle("hidden", state.selectedCond !== "BACKGROUND_IDLE");
  }

  function openKillConfirm(proc) {
    state.pendingKill = proc;
    els.killDesc.textContent = `Terminate ${proc.display_name} (PID ${proc.pid}, ${proc.cpu_percent.toFixed(1)}% CPU)?`;
    els.killModal.classList.remove("hidden");
  }

  els.navItems.forEach((btn) => {
    btn.addEventListener("click", () => {
      state.activeTab = btn.getAttribute("data-tab");
      render();
    });
  });

  els.themeToggleBtn.addEventListener("click", () => {
    const isDark = state.data?.preferences.dark_theme ?? true;
    updatePreferences({ dark_theme: !isDark });
  });

  els.refreshBtn.addEventListener("click", () => fetchState(true));
  els.newRuleBtn.addEventListener("click", () => openRuleModal("", ""));
  els.ruleClose.addEventListener("click", () => els.ruleModal.classList.add("hidden"));
  els.ruleCancel.addEventListener("click", () => els.ruleModal.classList.add("hidden"));

  document.querySelectorAll("#condition-chips .chip").forEach((b) => {
    b.addEventListener("click", () => {
      state.selectedCond = b.getAttribute("data-cond");
      syncRuleModalChips();
    });
  });
  document.querySelectorAll("#interval-chips .chip").forEach((b) => {
    b.addEventListener("click", () => {
      state.selectedInterval = Number(b.getAttribute("data-interval"));
      syncRuleModalChips();
    });
  });
  els.ruleCpuSlider.addEventListener("input", () => {
    els.ruleCpuValue.textContent = `${els.ruleCpuSlider.value}%`;
  });

  els.ruleForm.addEventListener("submit", async (e) => {
    e.preventDefault();
    els.ruleTargetError.textContent = "";
    const res = await fetch(`/api/rules?${buildQuery()}`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        target_process: els.ruleTargetInput.value,
        display_name: els.ruleLabelInput.value,
        condition_type: state.selectedCond,
        cpu_threshold_percent: Number(els.ruleCpuSlider.value),
        interval_minutes: state.selectedInterval,
      }),
    });
    const payload = await res.json();
    if (!res.ok) {
      els.ruleTargetError.textContent = payload.error || "Invalid rule.";
      return;
    }
    els.ruleModal.classList.add("hidden");
    showToast(`Saved auto-terminate rule for ${payload.rule.display_name}`);
    applyState(payload.state);
  });

  els.killCancel.addEventListener("click", () => {
    state.pendingKill = null;
    els.killModal.classList.add("hidden");
  });

  els.killConfirm.addEventListener("click", async () => {
    const proc = state.pendingKill;
    state.pendingKill = null;
    els.killModal.classList.add("hidden");
    if (!proc) return;
    const res = await fetch(`/api/processes/${proc.pid}/terminate?${buildQuery()}`, {
      method: "POST",
    });
    if (res.ok) {
      const payload = await res.json();
      showToast(payload.result.message);
      applyState(payload.state);
    }
  });

  fetchState(true);
  setInterval(() => fetchState(false), 2000);
})();
