/* Display the bounded, sanitized diagnostics returned for administrators/developers. */
(() => {
  const open = $("#openDiagnostics");
  if (window.AiMateFeatures?.visualDiagnostics === false) {
    open.onclick = async () => {
      try {
        const result = await api("/api/diagnostics");
        $("#auditDialog h2").textContent = "Diagnostics";
        $("#auditContent").textContent = JSON.stringify(result, null, 2);
        $("#auditDialog").showModal();
      } catch (error) { $("#settingsStatus").textContent = error.message; }
    };
    return;
  }

  const dialog = element("dialog");
  dialog.id = "diagnosticsDialog";
  dialog.setAttribute("aria-labelledby", "diagnosticsTitle");
  dialog.innerHTML = `
    <div class="dialog-head">
      <h2 id="diagnosticsTitle">Diagnostics</h2>
      <div class="record-head-actions"><button type="button" id="refreshDiagnostics">Refresh</button><button type="button" class="close" aria-label="Close diagnostics">×</button></div>
    </div>
    <div class="workspace-dialog-body">
      <p class="hint">Up to 100 recent HTTP requests from this AiMate instance. Timings include streamed responses.</p>
      <p class="error" id="diagnosticsError" role="alert"></p>
      <div class="diagnostic-metrics" id="diagnosticsMetrics" role="group" aria-label="Request metrics" hidden></div>
      <section class="diagnostic-requests" hidden>
        <h3>HTTP responses</h3>
        <div id="diagnosticsBar" aria-hidden="true"></div><div id="diagnosticsLegend"></div>
        <div class="diagnostic-toolbar">
          <h3>Recent requests</h3>
          <input type="search" id="diagnosticsSearch" placeholder="Find a route or request ID…" aria-label="Search requests">
          <select id="diagnosticsFilter" aria-label="Filter requests by status">
            <option value="">All statuses</option><option value="2xx">Success (2xx)</option><option value="3xx">Redirects (3xx)</option>
            <option value="4xx">Client errors (4xx)</option><option value="5xx">Server errors (5xx)</option>
            <option value="incomplete">Incomplete responses</option>
          </select>
        </div>
        <p id="diagnosticsCount" class="hint" role="status"></p>
        <div class="diagnostic-table-wrap" tabindex="0" role="region" aria-label="Request table">
          <table role="table"><thead role="rowgroup"><tr role="row"><th scope="col">Time</th><th scope="col">Method / route</th><th scope="col">Status</th><th scope="col">Latency</th><th scope="col">Request ID</th></tr></thead>
          <tbody id="diagnosticsRows" role="rowgroup"></tbody></table>
        </div>
      </section>
      <details class="diagnostic-raw" hidden><summary>Raw diagnostics</summary><pre id="diagnosticsRaw"></pre></details>
      <p class="hint" id="diagnosticsNotice"></p>
    </div>`;
  document.body.append(dialog);

  const find = id => dialog.querySelector(`#${id}`);
  const filter = find("diagnosticsFilter"), search = find("diagnosticsSearch"), refresh = find("refreshDiagnostics");
  const date = new Intl.DateTimeFormat(undefined, {month: "short", day: "numeric", hour: "numeric", minute: "2-digit", second: "2-digit"});
  const number = new Intl.NumberFormat(undefined, {maximumFractionDigits: 2});
  const latency = value => Number.isFinite(value) ? `${number.format(value)} ms` : "—";
  const families = [["2xx", "Success"], ["3xx", "Redirect"], ["4xx", "Client error"], ["5xx", "Server error"], ["other", "Other"]];
  const family = row => row.status >= 200 && row.status < 600 ? `${Math.trunc(row.status / 100)}xx` : "other";
  const content = dialog.querySelectorAll(".diagnostic-metrics, .diagnostic-requests, .diagnostic-raw");
  let report = null, loadVersion = 0;

  function renderRows() {
    const rows = report?.recent_requests || [];
    const query = search.value.trim().toLowerCase();
    const matches = rows.filter(row =>
      (!filter.value || (filter.value === "incomplete" ? row.complete === false : family(row) === filter.value)) &&
      `${row.method} ${row.route} ${row.id}`.toLowerCase().includes(query));
    find("diagnosticsCount").textContent = `${matches.length} of ${rows.length} requests`;
    find("diagnosticsRows").replaceChildren(...[...matches].reverse().map(row => {
      const tr = element("tr");
      const route = element("td", "diagnostic-route");
      route.append(element("strong", "", row.method), element("code", "", row.route));
      const status = element("td");
      const badge = element("span", "diagnostic-pill", String(row.status ?? "Unknown"));
      badge.dataset.family = family(row);
      status.append(badge);
      if (row.complete === false) status.append(element("small", "", "Incomplete"));
      tr.append(element("td", "", Number.isFinite(row.created) ? date.format(row.created * 1000) : "—"),
        route, status, element("td", "", latency(row.duration_ms)), element("td", "diagnostic-id", row.id));
      tr.setAttribute("role", "row");
      for (const cell of tr.cells) cell.setAttribute("role", "cell");
      return tr;
    }));
  }

  function render() {
    const rows = report?.recent_requests || [];
    const counts = families.map(([key]) => rows.filter(row => family(row) === key).length);
    const bar = find("diagnosticsBar"), legend = find("diagnosticsLegend");
    bar.replaceChildren();
    legend.replaceChildren();
    families.forEach(([key, name], index) => {
      if (!counts[index]) return;
      const segment = element("span");
      segment.dataset.family = key;
      segment.style.flexGrow = counts[index];
      bar.append(segment);
      const label = element("span", "diagnostic-pill", `${counts[index]} ${name.toLowerCase()}`);
      label.dataset.family = key;
      legend.append(label);
    });
    bar.hidden = !rows.length;
    if (!rows.length) legend.append(element("span", "hint", "No recent requests to display."));
    find("diagnosticsMetrics").replaceChildren(...[
      ["Recent requests", number.format(rows.length)],
      ["HTTP errors", number.format(counts[2] + counts[3])],
      ["Median response", latency(report?.p50_ms)],
      ["95th percentile", latency(report?.p95_ms)],
    ].map(([label, value]) => {
      const card = element("div", "diagnostic-metric");
      card.append(element("span", "", label), element("strong", "", value));
      return card;
    }));
    find("diagnosticsRaw").textContent = JSON.stringify(report, null, 2);
    find("diagnosticsNotice").textContent = `${number.format(report.saved_conversations)} saved conversations in this workspace. ${report.notice}`;
    content.forEach(section => { section.hidden = false; });
    renderRows();
  }

  async function load() {
    const version = ++loadVersion;
    refresh.disabled = true;
    refresh.textContent = "Refreshing…";
    find("diagnosticsError").textContent = "";
    try {
      const result = await api("/api/diagnostics");
      if (version === loadVersion && dialog.open) { report = result; render(); }
    } catch {
      if (version === loadVersion) find("diagnosticsError").textContent = report ? "Refresh failed. Showing the last loaded data." : "Diagnostics couldn’t be loaded. Try refreshing.";
    } finally {
      if (version === loadVersion) { refresh.disabled = false; refresh.textContent = "Refresh"; }
    }
  }
  refresh.onclick = load;
  search.oninput = filter.onchange = renderRows;
  dialog.querySelector(".close").onclick = () => dialog.close();
  open.onclick = () => {
    report = null;
    content.forEach(section => { section.hidden = true; });
    dialog.querySelector(".diagnostic-raw").open = false;
    find("diagnosticsNotice").textContent = "";
    dialog.showModal();
    void load();
  };
})();
