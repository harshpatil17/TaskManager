(() => {
  "use strict";

  const STORAGE_KEY = "taskmanager_gh_pages_v1";
  const MIN_COOLDOWN_MS = 10000;

  const BASE_APPS = [
    { pid: 2104, process_name: "com.render.craftgame", display_name: "RenderCraft 3D", baseCpu: 20, amp: 28, mem: 412, importance: "Background", is_protected: false, phase: 0.0 },
    { pid: 1842, process_name: "com.video.streambox", display_name: "StreamBox HD", baseCpu: 13, amp: 25, mem: 268, importance: "Service", is_protected: false, phase: 1.3 },
    { pid: 1620, process_name: "com.social.feedapp", display_name: "SocialFeed", baseCpu: 8, amp: 16, mem: 196, importance: "Background", is_protected: false, phase: 2.2 },
    { pid: 1490, process_name: "com.maps.navigator", display_name: "MapPulse GPS", baseCpu: 10, amp: 18, mem: 174, importance: "Service", is_protected: false, phase: 3.0 },
    { pid: 1312, process_name: "com.browser.webtabs", display_name: "WebTabs Browser", baseCpu: 7, amp: 15, mem: 232, importance: "Cached", is_protected: false, phase: 4.1 },
    { pid: 1198, process_name: "com.music.offlinetunes", display_name: "OfflineTunes", baseCpu: 4, amp: 4.5, mem: 92, importance: "Service", is_protected: false, phase: 5.0 },
    { pid: 840, process_name: "com.android.systemui", display_name: "System UI", baseCpu: 4.5, amp: 3.5, mem: 148, importance: "System", is_protected: true, phase: 0.6 },
  ];

  function loadPersisted() {
    try {
      const raw = JSON.parse(localStorage.getItem(STORAGE_KEY) || "null");
      if (raw && typeof raw === "object") {
        return {
          darkTheme: raw.darkTheme !== false,
          autoActive: raw.autoActive !== false,
          showProtected: Boolean(raw.showProtected),
          rules: Array.isArray(raw.rules) ? raw.rules : [],
          logs: Array.isArray(raw.logs) ? raw.logs : [],
        };
      }
    } catch {}
    return {
      darkTheme: true,
      autoActive: true,
      showProtected: false,
      rules: [],
      logs: [],
    };
  }

  const persisted = loadPersisted();

  const state = {
    activeTab: "processes",
    tick: 0,
    searchQuery: "",
    sortOption: "CPU_DESC",
    selectedCond: "CPU_THRESHOLD",
    selectedInterval: 5,
    pendingKill: null,
    cpuHistory: [],
    terminatedUntil: {},
    stressWorkers: [],
    processes: [],
    totalCpu: 0,
    usedRam: 2100,
    totalRam: 8192,
    ...persisted,
  };

  function persist() {
    try {
      localStorage.setItem(
        STORAGE_KEY,
        JSON.stringify({
          darkTheme: state.darkTheme,
          autoActive: state.autoActive,
          showProtected: state.showProtected,
          rules: state.rules,
          logs: state.logs.slice(0, 150),
        })
      );
    } catch {}
  }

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

  function sampleProcesses() {
    state.tick += 1;
    const now = Date.now();
    const t = state.tick * 0.65;
    const next = [];

    for (const app of BASE_APPS) {
      const until = state.terminatedUntil[app.process_name];
      if (until && now < until) continue;
      if (until && now >= until) delete state.terminatedUntil[app.process_name];

      const wave = (Math.sin(t + app.phase) + 1) / 2;
      const cpu = Number(Math.max(0.5, Math.min(95, app.baseCpu + app.amp * wave)).toFixed(1));
      const mem = Number(Math.max(24, app.mem + Math.sin(t * 0.4 + app.phase) * 8).toFixed(1));
      next.push({
        pid: app.pid,
        process_name: app.process_name,
        display_name: app.display_name,
        cpu_percent: cpu,
        memory_mb: mem,
        importance_label: app.importance,
        is_protected: app.is_protected,
        thread_count: 8,
        source_tag: "Browser Demo",
      });
    }

    for (const worker of state.stressWorkers) {
      const cpu = Number((38 + 18 * ((Math.sin(t + worker.phase) + 1) / 2)).toFixed(1));
      next.push({
        pid: worker.pid,
        process_name: "com.test.stressworker",
        display_name: `CPU Test Worker (#${worker.pid})`,
        cpu_percent: cpu,
        memory_mb: 164.0,
        importance_label: "Background",
        is_protected: false,
        thread_count: 4,
        source_tag: "Test Worker",
      });
    }

    state.processes = next;
    evaluateAutoRules(now);
    state.totalCpu = Number(Math.min(100, state.processes.reduce((s, p) => s + p.cpu_percent, 0)).toFixed(1));
    state.usedRam = Math.round(state.processes.reduce((s, p) => s + p.memory_mb, 0) + 2100);
    state.cpuHistory = [...state.cpuHistory, state.totalCpu].slice(-30);
    render();
  }

  function evaluateAutoRules(now) {
    if (!state.autoActive || !state.rules.length || !state.processes.length) return;
    let changed = false;

    for (const rule of state.rules) {
      if (!rule.enabled) continue;
      if (rule.last_triggered_at_millis && now - rule.last_triggered_at_millis < MIN_COOLDOWN_MS) continue;

      const targetKey = rule.target_process.trim().toLowerCase();
      const candidates = state.processes
        .filter((p) => !p.is_protected && p.process_name.toLowerCase() === targetKey)
        .sort((a, b) => b.cpu_percent - a.cpu_percent);

      if (!candidates.length) continue;
      const proc = candidates[0];
      let reason = null;

      if (rule.condition_type === "CPU_THRESHOLD" && proc.cpu_percent >= rule.cpu_threshold_percent) {
        reason = `CPU ${proc.cpu_percent.toFixed(1)}% exceeded limit (${rule.cpu_threshold_percent.toFixed(1)}%)`;
      } else if (rule.condition_type === "SCHEDULED_INTERVAL") {
        const intervalMs = Math.max(1, rule.interval_minutes) * 60000;
        if (!rule.last_triggered_at_millis || now - rule.last_triggered_at_millis >= intervalMs) {
          reason = `Scheduled ${rule.interval_minutes}m auto-terminate`;
        }
      } else if (
        rule.condition_type === "BACKGROUND_IDLE" &&
        (proc.importance_label === "Background" || proc.importance_label === "Cached")
      ) {
        reason = `Running in ${proc.importance_label.toLowerCase()} state`;
      }

      if (reason) {
        terminateProcessInternal(proc, reason, true, now);
        rule.last_triggered_at_millis = now;
        rule.kill_count = (rule.kill_count || 0) + 1;
        changed = true;
      }
    }
    if (changed) persist();
  }

  function terminateProcessInternal(proc, reason, isAutomatic, timestamp) {
    if (proc.is_protected) return;
    if (proc.process_name === "com.test.stressworker") {
      state.stressWorkers = state.stressWorkers.filter((w) => w.pid !== proc.pid);
    } else {
      state.terminatedUntil[proc.process_name] = timestamp + 35000;
    }
    state.processes = state.processes.filter((p) => p.pid !== proc.pid);
    state.logs.unshift({
      id: `${timestamp}-${proc.pid}`,
      process_name: proc.process_name,
      display_name: proc.display_name,
      pid: proc.pid,
      reason,
      cpu_at_termination: proc.cpu_percent,
      succeeded: true,
      detail: `Terminated ${proc.display_name} (PID ${proc.pid})`,
      is_automatic: isAutomatic,
      timestamp_millis: timestamp,
    });
    persist();
    showToast(`${isAutomatic ? "Auto-terminated" : "Terminated"} ${proc.display_name}: ${reason}`);
  }

  function buildSparklineSvg(points, totalCpu) {
    const arr = points.length >= 2 ? points : [totalCpu, totalCpu];
    const w = 600;
    const h = 76;
    const step = w / Math.max(1, arr.length - 1);
    const coords = arr.map((v, i) => {
      const x = (i * step).toFixed(1);
      const clamped = Math.max(0, Math.min(100, v));
      const y = (h - 6 - (clamped / 100) * (h - 12)).toFixed(1);
      return `${x},${y}`;
    });
    return `
      <svg class="sparkline-svg" viewBox="0 0 ${w} ${h}" preserveAspectRatio="none" aria-hidden="true">
        <line x1="0" y1="${h / 2}" x2="${w}" y2="${h / 2}" stroke="var(--border)" stroke-dasharray="4 4"></line>
        <polyline fill="none" stroke="${cpuColorVar(totalCpu)}" stroke-width="3" stroke-linecap="round" stroke-linejoin="round" points="${coords.join(" ")}"></polyline>
      </svg>`;
  }

  function render() {
    document.documentElement.setAttribute("data-theme", state.darkTheme ? "DARK" : "LIGHT");
    els.themeToggleBtn.textContent = state.darkTheme ? "Light Mode" : "Dark Mode";

    const titles = { processes: "Task Manager", rules: "Auto-Terminate Rules", logs: "Termination Activity" };
    els.topTitle.textContent = titles[state.activeTab];
    els.navItems.forEach((b) => b.classList.toggle("active", b.getAttribute("data-tab") === state.activeTab));

    if (state.activeTab === "processes") renderProcessesTab();
    else if (state.activeTab === "rules") renderRulesTab();
    else renderLogsTab();
  }

  function getVisibleProcesses() {
    const q = state.searchQuery.trim().toLowerCase();
    const list = state.processes.filter(
      (p) =>
        (state.showProtected || !p.is_protected) &&
        (!q || p.display_name.toLowerCase().includes(q) || p.process_name.toLowerCase().includes(q) || String(p.pid).includes(q))
    );
    if (state.sortOption === "MEMORY_DESC") return list.sort((a, b) => b.memory_mb - a.memory_mb || b.cpu_percent - a.cpu_percent);
    if (state.sortOption === "NAME_ASC") return list.sort((a, b) => a.display_name.localeCompare(b.display_name));
    return list.sort((a, b) => b.cpu_percent - a.cpu_percent || b.memory_mb - a.memory_mb);
  }

  function renderProcessesTab() {
    const procs = getVisibleProcesses();
    const activeTargets = new Set(state.rules.filter((r) => r.enabled).map((r) => r.target_process.toLowerCase()));
    const ramPct = Math.min(100, (state.usedRam / state.totalRam) * 100);

    const existingSearch = document.getElementById("proc-search-input");
    const hadFocus = document.activeElement === existingSearch;

    els.mainContent.innerHTML = `
      <section class="summary-card">
        <div class="summary-top">
          <div>
            <div class="muted small">System CPU Utilization</div>
            <div class="cpu-big ${cpuClass(state.totalCpu)}">${state.totalCpu.toFixed(1)}%</div>
            <div class="muted small">8 cores • ${state.processes.length} active processes</div>
          </div>
          <span class="pill pill-primary">GitHub Pages Live Demo</span>
        </div>
        ${buildSparklineSvg(state.cpuHistory, state.totalCpu)}
        <div class="ram-row">
          <span class="muted">Memory Usage</span>
          <strong>${state.usedRam} / ${state.totalRam} MB</strong>
        </div>
        <div class="bar-track"><div class="bar-fill" style="width:${ramPct.toFixed(1)}%;background:var(--primary)"></div></div>
        <p class="status-note">Running browser-side Android simulation &amp; auto-rule engine. Clone the repo and run <code>python main.py</code> locally for real Windows Win32 &amp; ADB telemetry.</p>
      </section>

      <section class="controls-panel">
        <div class="search-row">
          <div class="search-box">
            <input id="proc-search-input" type="text" value="${escapeHtml(state.searchQuery)}" placeholder="Search app, package, or PID..." />
            ${state.searchQuery ? `<button id="proc-search-clear" class="btn btn-tonal btn-sm" type="button">Clear</button>` : ""}
          </div>
          <button id="spawn-worker-btn" class="btn btn-tonal" type="button">Spawn CPU Test Process</button>
        </div>
        <div class="chip-group">
          ${[
            ["CPU_DESC", "Sort: CPU %"],
            ["MEMORY_DESC", "Sort: Memory"],
            ["NAME_ASC", "Sort: Name"],
          ]
            .map(([opt, label]) => `<button type="button" class="chip ${state.sortOption === opt ? "selected" : ""}" data-sort="${opt}">${label}</button>`)
            .join("")}
          <button id="toggle-protected-btn" type="button" class="chip ${state.showProtected ? "selected" : ""}">Show Protected / System</button>
        </div>
      </section>

      <section class="list-stack">
        ${
          procs.length
            ? procs
                .map((p) => {
                  const hasRule = activeTargets.has(p.process_name.toLowerCase());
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
                    <div class="bar-track"><div class="bar-fill" style="width:${Math.min(100, p.cpu_percent).toFixed(1)}%;background:${cpuColorVar(p.cpu_percent)}"></div></div>
                    <div class="proc-footer">
                      <div class="pill-row">
                        <span class="pill">${escapeHtml(p.importance_label)}</span>
                        <span class="pill">${escapeHtml(p.source_tag)}</span>
                        ${hasRule ? `<span class="pill pill-primary">Auto-rule active</span>` : ""}
                        ${p.is_protected ? `<span class="pill">Protected</span>` : ""}
                      </div>
                      ${
                        p.is_protected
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
      renderProcessesTab();
    });
    document.getElementById("proc-search-clear")?.addEventListener("click", () => {
      state.searchQuery = "";
      renderProcessesTab();
    });
    document.querySelectorAll("[data-sort]").forEach((b) => {
      b.addEventListener("click", () => {
        state.sortOption = b.getAttribute("data-sort");
        renderProcessesTab();
      });
    });
    document.getElementById("toggle-protected-btn")?.addEventListener("click", () => {
      state.showProtected = !state.showProtected;
      persist();
      renderProcessesTab();
    });
    document.getElementById("spawn-worker-btn")?.addEventListener("click", () => {
      const pid = 3100 + state.stressWorkers.length;
      state.stressWorkers.push({ pid, phase: Math.random() * 4 });
      showToast(`Spawned com.test.stressworker (PID ${pid})`);
      sampleProcesses();
    });

    const procMap = new Map(procs.map((p) => [p.pid, p]));
    document.querySelectorAll("[data-kill-pid]").forEach((b) => {
      b.addEventListener("click", () => {
        const proc = procMap.get(Number(b.getAttribute("data-kill-pid")));
        if (proc) openKillConfirm(proc);
      });
    });
    document.querySelectorAll("[data-rule-proc]").forEach((b) => {
      b.addEventListener("click", () => openRuleModal(b.getAttribute("data-rule-proc"), b.getAttribute("data-rule-label")));
    });
  }

  function renderRulesTab() {
    els.mainContent.innerHTML = `
      <section class="summary-card">
        <div class="summary-top" style="margin-bottom:0">
          <div>
            <h3 style="margin:0 0 4px">Automatic Process Termination Engine</h3>
            <p class="muted small" style="margin:0">${
              state.autoActive ? "Actively monitoring CPU utilization &amp; terminating matching processes automatically." : "Paused."
            }</p>
          </div>
          <label class="switch">
            <input id="auto-engine-toggle" type="checkbox" ${state.autoActive ? "checked" : ""} />
            <span class="slider"></span>
          </label>
        </div>
      </section>

      <section class="list-stack">
        ${
          state.rules.length
            ? state.rules
                .map((r) => {
                  const triggerText =
                    r.condition_type === "CPU_THRESHOLD"
                      ? `Terminate when CPU >= ${r.cpu_threshold_percent}%`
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
                      <span class="pill">Triggered ${r.kill_count || 0} time(s)${escapeHtml(lastText)}</span>
                    </div>
                  </article>`;
                })
                .join("")
            : `
            <div class="empty-box">
              <h3>No auto-terminate rules yet</h3>
              <p class="muted">Create a rule for <code>com.test.stressworker</code> or <code>com.render.craftgame</code> to watch automatic termination in action.</p>
              <button id="empty-create-rule" class="btn btn-primary" type="button">+ Create Auto-Rule</button>
            </div>`
        }
      </section>`;

    document.getElementById("auto-engine-toggle")?.addEventListener("change", (e) => {
      state.autoActive = e.target.checked;
      persist();
      renderRulesTab();
    });
    document.getElementById("empty-create-rule")?.addEventListener("click", () => openRuleModal("", ""));
    document.querySelectorAll("[data-rule-toggle]").forEach((cb) => {
      cb.addEventListener("change", () => {
        const rule = state.rules.find((r) => r.id === cb.getAttribute("data-rule-toggle"));
        if (rule) {
          rule.enabled = cb.checked;
          persist();
          renderRulesTab();
        }
      });
    });
    document.querySelectorAll("[data-rule-delete]").forEach((btn) => {
      btn.addEventListener("click", () => {
        const id = btn.getAttribute("data-rule-delete");
        state.rules = state.rules.filter((r) => r.id !== id);
        persist();
        renderRulesTab();
      });
    });
  }

  function renderLogsTab() {
    els.mainContent.innerHTML = `
      <div style="display:flex;justify-content:space-between;align-items:center;margin-bottom:12px">
        <strong>Termination History (${state.logs.length})</strong>
        ${state.logs.length ? `<button id="clear-logs-btn" class="btn btn-tonal btn-sm" type="button">Clear Logs</button>` : ""}
      </div>
      <section class="list-stack">
        ${
          state.logs.length
            ? state.logs
                .map(
                  (entry) => `
                  <article class="log-card">
                    <div class="proc-head" style="margin-bottom:6px">
                      <div>
                        <h3 class="proc-name">${escapeHtml(entry.display_name)}</h3>
                        <div class="proc-meta">${escapeHtml(entry.reason)} • ${entry.cpu_at_termination.toFixed(1)}% CPU • PID ${entry.pid}</div>
                      </div>
                      <span class="pill pill-low">${entry.is_automatic ? "Auto-Terminated" : "Terminated"}</span>
                    </div>
                    <div class="proc-meta">${escapeHtml(entry.detail)} • ${new Date(entry.timestamp_millis).toLocaleString()}</div>
                  </article>`
                )
                .join("")
            : `<div class="empty-box muted">No terminations recorded yet.</div>`
        }
      </section>`;

    document.getElementById("clear-logs-btn")?.addEventListener("click", () => {
      state.logs = [];
      persist();
      renderLogsTab();
    });
  }

  function openRuleModal(target, label) {
    els.ruleTargetInput.value = target || "";
    els.ruleLabelInput.value = label || "";
    els.ruleTargetError.textContent = "";
    state.selectedCond = "CPU_THRESHOLD";
    state.selectedInterval = 5;
    els.ruleCpuSlider.value = "35";
    els.ruleCpuValue.textContent = "35%";
    syncRuleChips();
    els.ruleModal.classList.remove("hidden");
    els.ruleTargetInput.focus();
  }

  function syncRuleChips() {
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
    state.darkTheme = !state.darkTheme;
    persist();
    render();
  });

  els.refreshBtn.addEventListener("click", sampleProcesses);
  els.newRuleBtn.addEventListener("click", () => openRuleModal("", ""));
  els.ruleClose.addEventListener("click", () => els.ruleModal.classList.add("hidden"));
  els.ruleCancel.addEventListener("click", () => els.ruleModal.classList.add("hidden"));

  document.querySelectorAll("#condition-chips .chip").forEach((b) => {
    b.addEventListener("click", () => {
      state.selectedCond = b.getAttribute("data-cond");
      syncRuleChips();
    });
  });
  document.querySelectorAll("#interval-chips .chip").forEach((b) => {
    b.addEventListener("click", () => {
      state.selectedInterval = Number(b.getAttribute("data-interval"));
      syncRuleChips();
    });
  });
  els.ruleCpuSlider.addEventListener("input", () => {
    els.ruleCpuValue.textContent = `${els.ruleCpuSlider.value}%`;
  });

  els.ruleForm.addEventListener("submit", (e) => {
    e.preventDefault();
    const target = els.ruleTargetInput.value.trim();
    if (!target) {
      els.ruleTargetError.textContent = "Please enter or choose a target process name.";
      return;
    }
    const label = els.ruleLabelInput.value.trim() || target;
    state.rules.unshift({
      id: `rule-${Date.now()}`,
      target_process: target,
      display_name: label,
      condition_type: state.selectedCond,
      cpu_threshold_percent: Number(els.ruleCpuSlider.value),
      interval_minutes: state.selectedInterval,
      enabled: true,
      last_triggered_at_millis: null,
      kill_count: 0,
    });
    persist();
    els.ruleModal.classList.add("hidden");
    showToast(`Saved auto-terminate rule for ${label}`);
    sampleProcesses();
  });

  els.killCancel.addEventListener("click", () => {
    state.pendingKill = null;
    els.killModal.classList.add("hidden");
  });

  els.killConfirm.addEventListener("click", () => {
    const proc = state.pendingKill;
    state.pendingKill = null;
    els.killModal.classList.add("hidden");
    if (!proc) return;
    terminateProcessInternal(proc, "Manual termination", false, Date.now());
    render();
  });

  sampleProcesses();
  setInterval(sampleProcesses, 2000);
})();
