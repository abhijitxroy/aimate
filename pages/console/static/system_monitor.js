/* Appearance tool for live, local-only hardware readings. */
(() => {
  const appearance = document.querySelector("#appearanceDialog");
  const appearanceButton = document.querySelector("#openAppearance");
  const workspace = document.querySelector("#workspace");
  const panel = document.createElement("section");
  if (!appearance || !appearanceButton || !workspace) return;
  const header = appearanceButton.closest("header");
  const usageLink = () => header.querySelector(".weekly-usage-badge");
  const key = "aimate.system-monitor";
  const interval = 2000, historyWindow = 60_000;
  const preference = document.createElement("section");
  preference.className = "system-monitor-setting";
  preference.hidden = true;
  preference.innerHTML = `<div><strong id="systemMonitorSettingTitle">Quick System Monitor</strong>
    <small>Show sample system and AiMate usage in a floating panel.</small></div>
    <input type="checkbox" role="switch" aria-labelledby="systemMonitorSettingTitle" aria-controls="systemMonitor">`;
  appearance.querySelector(".dialog-head").after(preference);
  const enabled = preference.querySelector("input");
  enabled.checked = true;
  try { enabled.checked = localStorage.getItem(key) !== "false"; } catch {}

  panel.id = "systemMonitor";
  panel.hidden = true;
  panel.setAttribute("aria-labelledby", "systemMonitorTitle");
  panel.innerHTML = `<header>
    <div><h2 id="systemMonitorTitle">System Monitor</h2><span class="monitor-status" role="status"></span></div>
    <button class="monitor-expand" type="button" aria-controls="systemMonitorDetails" aria-expanded="false">
      <svg viewBox="0 0 20 20" width="14" height="14" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">
        <path d="m5 8 5 5 5-5"/>
      </svg>
    </button>
  </header>
  <p class="monitor-message">Waiting for a reading…</p>
  <ul class="monitor-summary" aria-label="Performance summary" hidden></ul>
  <div id="systemMonitorDetails" hidden>
    <div class="monitor-modes" role="group" aria-label="Monitor view">
      <button type="button" data-mode="overview" aria-pressed="true">Overview</button>
      <button type="button" data-mode="graph" aria-pressed="false">Graph</button>
    </div>
    <p class="monitor-graph-note" hidden>Last 60 seconds · 0–100%</p>
    <div class="monitor-readings" hidden>
      <section aria-label="System"><h3>System</h3><div class="monitor-system"></div></section>
      <section aria-label="AiMate"><h3>AiMate <small>Backend only</small></h3><div class="monitor-app"></div></section>
      <section aria-label="Storage"><h3>Storage</h3><div class="monitor-disks"></div>
        <details hidden><summary></summary><div class="monitor-more-disks"></div></details>
      </section>
    </div>
  </div>`;
  document.body.append(panel);
  const select = selector => panel.querySelector(selector);
  const status = select(".monitor-status");
  const message = select(".monitor-message");
  const summary = select(".monitor-summary");
  const details = select("#systemMonitorDetails");
  const expand = select(".monitor-expand");
  const readings = select(".monitor-readings");
  const extraDisks = select("details");
  let mode = "overview", samples = [], latest = null, timer = null, request = null;

  function setExpanded(expanded) {
    panel.classList.toggle("monitor-expanded", expanded);
    details.hidden = !expanded;
    summary.hidden = expanded || !latest;
    expand.setAttribute("aria-expanded", String(expanded));
    const label = expanded ? "Restore summary view" : "Maximize System Monitor";
    expand.setAttribute("aria-label", label);
    expand.title = label;
    render();
  }

  function positionPanel() {
    if (panel.hidden) return;
    const link = usageLink();
    const anchor = link?.getClientRects().length ? link : appearanceButton;
    const {bottom, right} = anchor.getBoundingClientRect();
    panel.style.setProperty("--monitor-top", `${bottom + 4}px`);
    panel.style.setProperty("--monitor-right", `${Math.max(10, document.documentElement.clientWidth - right)}px`);
  }

  function syncPreference() {
    preference.hidden = workspace.hidden || !access.system_monitor;
    const visible = !preference.hidden && enabled.checked;
    if (visible === !panel.hidden) {
      positionPanel();
      return;
    }
    panel.hidden = !visible;
    if (!visible) {
      pause();
      return;
    }
    positionPanel();
    latest = null;
    samples = [];
    readings.hidden = true;
    setExpanded(false);
    showStatus("Starting", "Waiting for a reading…");
    void refresh();
  }

  function canRead() {
    return !panel.hidden && !document.hidden;
  }

  function bytes(value) {
    if (!Number.isFinite(value)) return "Unavailable";
    const units = [[1e12, "TB"], [1e9, "GB"], [1e6, "MB"], [1e3, "KB"]];
    const [size, unit] = units.find(([size]) => value >= size) || [1, "B"];
    return `${(value / size).toLocaleString(undefined, {maximumFractionDigits: 1})} ${unit}`;
  }

  function percent(value) {
    return Number.isFinite(value) ? `${Math.round(value * 10) / 10}%` : "Unavailable";
  }

  function metric(label, value, {used = null, detail = "", tone = "", history = null} = {}) {
    const row = document.createElement("div");
    row.className = "monitor-metric";
    row.dataset.tone = tone;
    const name = document.createElement("span");
    name.className = "monitor-label";
    name.textContent = label;
    const reading = document.createElement("strong");
    reading.textContent = value;
    row.append(name, reading);
    if (detail) {
      const caption = document.createElement("small");
      caption.textContent = detail;
      row.append(caption);
    }
    if (mode === "graph" && history) {
      row.append(chart(label, history, tone));
    } else if (Number.isFinite(used)) {
      const bar = document.createElement("progress");
      bar.setAttribute("aria-label", `${label} utilization`);
      bar.max = 100;
      bar.value = Math.max(0, Math.min(100, used));
      bar.dataset.tone = used >= 90 ? "danger" : used >= 75 ? "warning" : tone;
      row.append(bar);
    }
    return row;
  }

  function chart(label, read, tone) {
    const namespace = "http://www.w3.org/2000/svg";
    const graph = document.createElementNS(namespace, "svg");
    const width = 280;
    graph.setAttribute("viewBox", `0 0 ${width} 30`);
    graph.setAttribute("preserveAspectRatio", "none");
    graph.setAttribute("role", "img");
    graph.setAttribute("aria-label", `${label} over the last 60 seconds, scaled from 0 to 100 percent`);
    graph.dataset.tone = tone;
    const line = document.createElementNS(namespace, "path");
    const end = samples.at(-1)?.at || Date.now();
    let drawing = false, path = "";
    for (const {at, data} of samples) {
      const value = read(data);
      if (!Number.isFinite(value)) {
        drawing = false;
        continue;
      }
      const x = 1 + (at - end + historyWindow) * (width - 2) / historyWindow;
      const y = 28 - Math.max(0, Math.min(100, value)) * 26 / 100;
      path += `${drawing ? "L" : "M"}${x.toFixed(1)},${y.toFixed(1)}${drawing ? "" : "l0,0"}`;
      drawing = true;
    }
    line.setAttribute("d", path);
    line.setAttribute("vector-effect", "non-scaling-stroke");
    graph.append(line);
    return graph;
  }

  function summaryMetric(label, value, tone) {
    const row = document.createElement("li");
    const dot = document.createElement("span");
    dot.className = "monitor-summary-dot";
    dot.dataset.tone = tone;
    dot.setAttribute("aria-hidden", "true");
    const text = document.createElement("div");
    const name = document.createElement("strong");
    name.textContent = label;
    const reading = document.createElement("small");
    reading.textContent = value;
    text.append(name, reading);
    row.append(dot, text);
    return row;
  }

  function wifiStatus(wifi) {
    if (!wifi) return "Unavailable";
    if (!wifi.connected) return "Disconnected";
    if (!Number.isFinite(wifi.sent) || !Number.isFinite(wifi.received)) return "Connected";
    const rate = value => value < 125000
      ? `${(value * .008).toFixed(1)} Kbps` : `${(value * .000008).toFixed(1)} Mbps`;
    return `↑ ${rate(wifi.sent)} · ↓ ${rate(wifi.received)}`;
  }

  function renderSummary({cpu, ram, drives, gpus, app, wifi}) {
    const drive = drives[0];
    const driveLabel = drive?.type === "NVMe" ? "SSD" : drive?.type || "Disk";
    const graphics = gpus.length
      ? gpus.map((device, index) => summaryMetric(gpus.length > 1 ? `GPU ${index}` : "GPU",
        percent(device.percent), "gpu"))
      : [summaryMetric("GPU", "Unavailable", "gpu")];
    summary.replaceChildren(
      summaryMetric("CPU", percent(cpu), "cpu"),
      summaryMetric("RAM", ram ? `${bytes(ram.used)} / ${bytes(ram.total)} · ${percent(ram.percent)}` : "Unavailable", "ram"),
      summaryMetric(driveLabel, drive ? `${percent(drive.percent)} capacity used` : "Unavailable", "storage"),
      summaryMetric("Wi-Fi", wifiStatus(wifi), wifi?.connected === false ? "danger" : "wifi"),
      ...graphics,
      summaryMetric("AiMate", `${percent(app.cpu)} CPU · ${bytes(app.ram)} RAM`, "app"),
    );
    summary.hidden = false;
  }

  function render() {
    if (!latest) return;
    if (details.hidden) {
      renderSummary(latest);
      return;
    }
    const {cpu, threads, ram, gpus, drives, app} = latest;
    const system = [
      metric("CPU", percent(cpu), {used: cpu, tone: "cpu", history: data => data.cpu,
        detail: threads ? `${threads} logical processors` : ""}),
      metric("RAM", percent(ram?.percent), {used: ram?.percent, tone: "ram", history: data => data.ram?.percent,
        detail: ram ? `${bytes(ram.used)} used / ${bytes(ram.total)} · ${bytes(ram.available)} available` : ""}),
    ];
    if (!gpus.length) system.push(metric("GPU", "Unavailable", {tone: "gpu"}));
    for (const [index, device] of gpus.entries()) {
      const detail = Number.isFinite(device.used) || Number.isFinite(device.total)
        ? `Dedicated memory · ${bytes(device.used)} used / ${bytes(device.total)}` : "GPU memory unavailable";
      system.push(metric(device.name, percent(device.percent), {used: device.percent, detail, tone: "gpu",
        history: data => data.gpus[index]?.percent}));
    }
    select(".monitor-system").replaceChildren(...system);
    const appMemory = data => data.ram?.total && Number.isFinite(data.app.ram) ? 100 * data.app.ram / data.ram.total : null;
    select(".monitor-app").replaceChildren(
      metric("CPU", percent(app.cpu), {used: app.cpu, tone: "app", history: data => data.app.cpu}),
      metric("RAM", bytes(app.ram), {used: appMemory(latest), tone: "ram", history: appMemory}),
      metric("GPU", percent(app.gpu), {tone: "gpu"}),
    );
    const volumes = drives.map(drive => metric(drive.type ? `${drive.type} · ${drive.name}` : drive.name,
      percent(drive.percent), {used: drive.percent, tone: "storage",
        detail: `${bytes(drive.used)} used / ${bytes(drive.total)} · ${bytes(drive.free)} free`}));
    select(".monitor-disks").replaceChildren(...(volumes.length ? volumes.slice(0, 2) : [metric("Drives", "Unavailable")]));
    const more = volumes.slice(2);
    extraDisks.hidden = !more.length;
    extraDisks.querySelector("summary").textContent = `${more.length} more ${more.length === 1 ? "drive" : "drives"}`;
    select(".monitor-more-disks").replaceChildren(...more);
    readings.hidden = false;
  }

  function showStatus(text, note = "") {
    if (status.textContent !== text) status.textContent = text;
    status.dataset.live = String(text === "Live");
    message.textContent = note;
    message.hidden = !note;
  }

  function pause() {
    clearTimeout(timer);
    request?.abort();
    request = null;
  }

  async function refresh() {
    if (!canRead() || request) return;
    const current = new AbortController();
    request = current;
    let delay = interval;
    try {
      const data = await api("/api/system-monitor", {signal: current.signal});
      if (request !== current) return;
      const at = Date.now();
      latest = data;
      samples = samples.filter(sample => at - sample.at <= historyWindow);
      samples.push({at, data});
      render();
      showStatus("Sample");
    } catch {
      if (request !== current) return;
      delay = 8000;
      showStatus("Paused", latest ? "Could not refresh. Showing the last reading." : "System readings are unavailable.");
    } finally {
      if (request === current) {
        request = null;
        if (canRead()) timer = setTimeout(refresh, delay);
      }
    }
  }

  for (const button of panel.querySelectorAll("[data-mode]")) {
    button.addEventListener("click", () => {
      mode = button.dataset.mode;
      select(".monitor-graph-note").hidden = mode !== "graph";
      for (const option of panel.querySelectorAll("[data-mode]"))
        option.setAttribute("aria-pressed", String(option === button));
      render();
    });
  }
  enabled.addEventListener("change", () => {
    try { localStorage.setItem(key, String(enabled.checked)); } catch {}
    syncPreference();
  });
  expand.addEventListener("click", () => setExpanded(details.hidden));
  setExpanded(false);
  document.addEventListener("visibilitychange", () => {
    if (canRead()) {
      showStatus("Refreshing");
      void refresh();
    } else {
      pause();
      if (!panel.hidden) showStatus("Paused");
    }
  });
  document.addEventListener("aimate:state", syncPreference);
  window.addEventListener("resize", positionPanel);
  const observer = new ResizeObserver(positionPanel);
  observer.observe(header);
  if (usageLink()) observer.observe(usageLink());
  syncPreference();
})();
