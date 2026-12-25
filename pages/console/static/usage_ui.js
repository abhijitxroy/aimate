/* Account-scoped Usage & billing. The server remains the source of all totals and permissions. */
(function registerUsagePanel() {
  const dialog = document.getElementById("usageDialog");
  if (!dialog) return;

  const find = id => dialog.querySelector(`#${id}`);
  const period = find("usageDays");
  const metric = find("usageMetric");
  const data = find("usageData");
  const toggle = find("toggleUsageView");
  const details = find("usageDetails");
  const expandEnabled = window.AiMateFeatures?.usageExpandedView !== false;
  const number = new Intl.NumberFormat();
  const money = new Intl.NumberFormat(undefined, { style: "currency", currency: "USD", maximumFractionDigits: 4 });
  const shortDate = new Intl.DateTimeFormat(undefined, { month: "short", day: "numeric", timeZone: "UTC" });
  const monthName = new Intl.DateTimeFormat(undefined, { month: "long", year: "numeric", timeZone: "UTC" });
  const tokenFields = ["input_tokens", "output_tokens", "cache_read_input_tokens", "cache_creation_input_tokens"];
  const tokenTotal = row => tokenFields.reduce((sum, key) => sum + row[key], 0);
  const formatDate = key => shortDate.format(new Date(`${key}T00:00:00Z`));
  let report = null;
  let loadVersion = 0;
  const weeklyMoney = new Intl.NumberFormat("en-US", {style: "currency", currency: "USD"});
  const weeklyLimit = new Intl.NumberFormat("en-US", {style: "currency", currency: "USD", maximumFractionDigits: 0});
  const weeklyBadge = element("a", "weekly-usage-badge", "— · week");
  weeklyBadge.href = "#usage";
  weeklyBadge.target = "_blank";
  weeklyBadge.rel = "noopener noreferrer";
  weeklyBadge.hidden = true;
  document.getElementById("openAppearance").after(weeklyBadge);
  let weeklyRequest = 0;
  function renderWeekly(value) {
    const spend = value == null ? "—" : weeklyMoney.format(value.spent_usd);
    const limit = value?.unlimited ? "No limit" : value == null ? null : weeklyLimit.format(value.limit_usd);
    const amount = element("span", "weekly-usage-spend", spend);
    if (value?.limit_usd > 0 && !value.unlimited) {
      const ratio = value.spent_usd / value.limit_usd;
      amount.dataset.band = ratio <= .6 ? "low" : ratio < .8 ? "medium" : "high";
    }
    weeklyBadge.replaceChildren(amount);
    if (limit) {
      weeklyBadge.append(" / ", element("span", value.unlimited ? "" : "weekly-usage-limit", limit));
    }
    weeklyBadge.append(" · week");
    weeklyBadge.title = value == null ? "Weekly account spend unavailable · Sample data"
      : `${spend} / ${limit} · sample account spend this week`;
    weeklyBadge.setAttribute("aria-label", `${weeklyBadge.title} (opens in a new tab)`);
  }
  async function refreshWeekly() {
    if (weeklyBadge.hidden || document.hidden) return;
    const request = ++weeklyRequest;
    const value = await api("/api/usage/weekly").catch(() => null);
    if (request === weeklyRequest && !weeklyBadge.hidden) renderWeekly(value);
  }
  renderWeekly(null);
  document.addEventListener("visibilitychange", refreshWeekly);
  setInterval(refreshWeekly, 60_000);
  window.AiMateWeeklyUsage = Object.freeze({refresh: refreshWeekly, configure(state) {
    const wasHidden = weeklyBadge.hidden;
    weeklyBadge.hidden = !(state && !state.demo && !state.public_showcase && !state.workspace?.personal && !window.AiMatePagesPreview &&
      window.AiMateFeatures?.weeklyUsage !== false);
    if (weeklyBadge.hidden) {
      ++weeklyRequest;
      renderWeekly(null);
    } else if (wasHidden) void refreshWeekly();
  }});

  function message(id, text) {
    const target = find(id);
    target.textContent = text;
    target.hidden = !text;
  }

  function setExpanded(expanded) {
    dialog.classList.toggle("usage-maximized", expanded);
    details.hidden = expandEnabled && !expanded;
    toggle.setAttribute("aria-expanded", String(expanded));
    toggle.title = expanded ? "Restore normal view" : "Maximize usage view";
    toggle.querySelector("span").textContent = expanded ? "Restore" : "Maximize";
    toggle.querySelector(".usage-expand-icon").hidden = expanded;
    toggle.querySelector(".usage-restore-icon").hidden = !expanded;
  }

  function costLabel(row) {
    if (!row.requests) return "No recorded usage";
    return row.requests === row.unpriced_requests ? "Unavailable" : money.format(row.estimated_usd);
  }

  function renderMetrics(totals) {
    const missing = totals.unpriced_requests + (totals.missing_usage_calls ?? 0);
    const costHint = missing || totals.partial_requests
      ? [`${number.format(missing)} ${missing === 1 ? "entry has" : "entries have"} no estimate`,
        totals.partial_requests && `${number.format(totals.partial_requests)} partially priced`].filter(Boolean).join(" · ")
      : totals.requests ? "Provider catalog or saved rates" : "Estimates appear after reported usage";
    const metrics = [
      ["Estimated spend", totals.requests ? ledgerCost(totals) : missing ? "Unavailable" : "—", costHint],
      ["Reported tokens", totals.requests ? number.format(tokenTotal(totals)) : missing ? "Unavailable" : "—",
        "Input, output and cached tokens"],
      ["Model calls", number.format(totals.requests + (totals.missing_usage_calls ?? 0)), "Includes calls with missing usage"],
      ["Average cost per call", totals.average_usd == null ? "—" : money.format(totals.average_usd),
        "Available when all recorded calls have a full estimate"],
    ];
    find("usageSummary").replaceChildren(...metrics.map(([label, value, hint]) => {
      const card = element("div", "usage-metric");
      card.append(element("span", "usage-metric-label", label), element("strong", "", value), element("span", "usage-help", hint));
      return card;
    }));
  }

  function renderBudget(monthly) {
    const summary = find("usageBudgetSummary");
    const limit = monthly.budget.monthly_usd;
    summary.replaceChildren(element("p", "usage-help", `${monthName.format(new Date(`${monthly.month}-01T00:00:00Z`))} · UTC`),
      element("strong", "usage-budget-value", monthly.has_estimate === false && monthly.unpriced_requests
        ? "Unavailable" : money.format(monthly.estimated_usd)),
      element("p", "usage-help", limit ? `Estimated toward ${money.format(limit)}` : "Estimated spend · No budget set"));
    if (limit) {
      const progress = element("progress");
      progress.max = limit;
      progress.value = Math.min(limit, monthly.estimated_usd);
      progress.setAttribute("aria-label", "Estimated spend toward monthly budget");
      progress.className = monthly.exceeded ? "usage-budget-reached" : "";
      summary.append(progress, element("p", monthly.exceeded ? "usage-budget-warning" : "usage-help", monthly.exceeded
        ? monthly.budget.mode === "stop" ? "Budget reached · New model requests paused" : "Budget reached · Warning only"
        : `${money.format(limit - monthly.estimated_usd)} remaining on this estimate`));
    }
    if (monthly.unpriced_requests) summary.append(element("p", "usage-help",
      `${number.format(monthly.unpriced_requests)} ${monthly.unpriced_requests === 1 ? "entry has" : "entries have"} no estimate this month.`));
    if (monthly.partial_requests) summary.append(element("p", "usage-help", "This month includes partial cost estimates."));
    find("usageBudget").value = limit;
    find("usageBudgetMode").value = monthly.budget.mode;
    find("invoiceMonth").value ||= monthly.month;
  }

  function chartRows() {
    const daily = new Map(report.daily.map(row => [row.date, row]));
    const today = new Date();
    const width = report.days <= 30 ? 1 : report.days <= 90 ? 7 : 30;
    const buckets = [];
    for (let i = report.days - 1; i >= 0; i--) {
      const date = new Date(today.getFullYear(), today.getMonth(), today.getDate() - i, 12);
      const key = `${date.getFullYear()}-${String(date.getMonth() + 1).padStart(2, "0")}-${String(date.getDate()).padStart(2, "0")}`;
      if ((report.days - 1 - i) % width === 0) buckets.push({ first: key, tokens: 0, entries: 0, cost: 0, missing: 0, partial: 0 });
      const bucket = buckets.at(-1);
      bucket.last = key;
      const record = daily.get(key);
      if (!record) continue;
      bucket.tokens += tokenTotal(record);
      bucket.entries += record.requests;
      bucket.cost += record.estimated_usd;
      bucket.missing += record.unpriced_requests;
      bucket.partial += record.partial_requests ?? 0;
    }
    return buckets;
  }

  function renderChart() {
    const chart = find("usageChart");
    chart.replaceChildren();
    const totals = report.totals;
    const selected = metric.value;
    if (!totals.requests || (selected === "cost" && totals.requests === totals.unpriced_requests)) {
      chart.append(element("p", "usage-empty usage-chart-empty", totals.requests
        ? "Cost estimates are unavailable for this period." : "No model usage was reported for this period."));
      return;
    }
    const rows = chartRows();
    const max = Math.max(...rows.map(row => row[selected]), 1e-8);
    const readout = element("p", "usage-chart-readout");
    const bars = element("div", "usage-bars");
    bars.setAttribute("role", "group");
    bars.setAttribute("aria-label", "Activity chart. Use arrow keys to explore dates.");
    const axis = element("div", "usage-chart-axis");
    const buttons = rows.map(row => {
      const value = row[selected];
      const day = row.first === row.last ? formatDate(row.first) : `${formatDate(row.first)} – ${formatDate(row.last)}`;
      let label = selected === "cost" ? money.format(value) : `${number.format(value)} ${selected === "tokens" ? "tokens" : "usage entries"}`;
      if (selected === "cost" && row.missing) label = row.entries === row.missing ? "Estimate unavailable" : `${label} estimated so far`;
      else if (selected === "cost" && row.partial) label += " · Partial estimate";
      const button = element("button", "usage-bar");
      button.type = "button";
      button.title = `${day} · ${label}`;
      button.setAttribute("aria-label", button.title);
      const fill = element("span");
      fill.style.height = value ? `${Math.max(4, value / max * 100)}%` : "2px";
      if (!value) fill.className = "usage-zero-bar";
      button.append(fill);
      return button;
    });
    function select(index) {
      buttons.forEach((button, i) => {
        button.tabIndex = i === index ? 0 : -1;
        button.classList.toggle("usage-bar-selected", i === index);
      });
      readout.textContent = buttons[index].title;
    }
    buttons.forEach((button, index) => {
      for (const type of ["pointerenter", "focus", "click"]) button.addEventListener(type, () => select(index));
      button.addEventListener("keydown", event => {
        const next = { ArrowLeft: index - 1, ArrowRight: index + 1, Home: 0, End: buttons.length - 1 }[event.key];
        if (next === undefined) return;
        event.preventDefault();
        buttons[Math.max(0, Math.min(buttons.length - 1, next))].focus();
      });
    });
    bars.append(...buttons);
    select(Math.max(0, rows.findLastIndex(row => row.entries)));
    axis.append(element("span", "", formatDate(rows[0].first)), element("span", "", formatDate(rows.at(-1).last)));
    chart.append(readout, bars, axis);
  }

  function table(id, headers, rows, empty, label) {
    const target = find(id);
    if (!rows.length) { target.replaceChildren(element("p", "usage-empty", empty)); return; }
    const grid = element("table");
    grid.setAttribute("aria-label", label);
    const head = grid.createTHead().insertRow();
    for (const name of headers) {
      const header = element("th", "", name);
      header.scope = "col";
      head.append(header);
    }
    const body = grid.createTBody();
    for (const values of rows) {
      const row = body.insertRow();
      for (const value of values) {
        const cell = row.insertCell();
        if (typeof value === "string") cell.textContent = value;
        else cell.append(value);
      }
    }
    target.replaceChildren(grid);
  }

  function ledgerCost(row) {
    const label = costLabel(row);
    const partial = row.partial_requests || row.missing_usage_calls || row.unpriced_requests;
    return partial && row.unpriced_requests < row.requests ? `${label} · Partial` : label;
  }

  function ledgerCells(row) {
    return [number.format(row.requests), ...tokenFields.map(field => number.format(row[field])), ledgerCost(row)];
  }

  function openSettings(id, field) {
    setExpanded(expandEnabled);
    find(id).open = true;
    find(field).focus();
  }

  function renderDetails() {
    const columns = ["Entries", "Input", "Output", "Cache read", "Cache write", "Estimated USD"];
    table("usageModels", ["Model", ...columns], report.models.map(row => {
      const button = element("button", "usage-model-link", row.display_name || row.model);
      button.type = "button";
      button.title = `Edit rates for ${row.model}`;
      button.addEventListener("click", () => {
        find("rateModel").value = row.model;
        setRateFields();
        openSettings("usageRateSettings", "rateModel");
      });
      const model = element("div");
      const sources = {verified: "Provider catalog", manual: "Saved rate", unmapped: "Unmapped model", subscription: "Subscription", local: "Local"};
      model.append(button);
      if (row.provider) model.append(element("div", "usage-help", [row.provider, sources[row.pricing_status]].filter(Boolean).join(" · ")));
      return [model, ...ledgerCells(row)];
    }), "No usage was reported by model for this period.", "Usage by model");
    table("usageDaily", ["Date", ...columns], [...report.daily].reverse().map(row => [row.date, ...ledgerCells(row)]),
      "No daily activity to show.", "Daily usage");
    const statuses = { reported: "Usage reported", "failed / usage unavailable": "Failed · Usage unavailable", incomplete: "Incomplete" };
    table("usageCalls", ["Source", "Outcome", "Calls"], report.calls.map(row => [row.origin, statuses[row.status] || row.status, number.format(row.count)]),
      "No call outcomes were logged for this period.", "Call outcomes");
    table("usageSources", ["Activity", ...columns], (report.origins ?? []).map(row => [row.origin, ...ledgerCells(row)]),
      "No provider usage was reported for this period.", "Usage by activity");
    table("usageInvoices", ["Month · Model", "Billed", "Estimated", "Difference"], report.bill_comparisons.map(row => [
      `${row.month} · ${row.model}`, money.format(row.amount), row.estimated_usd == null ? "Unavailable" : money.format(row.estimated_usd),
      row.difference_usd == null ? "—" : money.format(row.difference_usd),
    ]), "No bill comparisons saved yet.", "Saved bill comparisons");
    const models = new Set([...report.models.map(row => row.model), ...report.rates.map(row => row.model),
      ...(report.catalog ?? []).map(row => row.model), config.ai?.model, config.ai?.analysis_model].filter(Boolean));
    find("usageModelOptions").replaceChildren(...[...models].map(model => {
      const option = element("option");
      option.value = model;
      return option;
    }));
    find("exportUsage").disabled = !report.daily.length;
    find("exportUsageModels").disabled = !report.models.length;
    find("usageCoverage").textContent = report.coverage || "AiMate uses provider-reported tokens. Some calls have no usage or cost data.";
  }

  async function loadUsage({ preserve = false } = {}) {
    const version = ++loadVersion;
    message("usageError", "");
    if (!preserve) {
      report = null;
      data.hidden = true;
      message("usageNotice", "Loading usage…");
    }
    try {
      const result = await api(`/api/usage?days=${period.value}&offset=${-new Date().getTimezoneOffset()}`);
      if (version !== loadVersion) return;
      report = result;
      renderMetrics(report.totals);
      renderBudget(report.monthly);
      renderChart();
      renderDetails();
      data.hidden = false;
    } catch (error) {
      if (version !== loadVersion) return;
      message("usageError", `Couldn’t load usage. ${error.message}`);
    } finally {
      if (version === loadVersion) message("usageNotice", "");
    }
  }

  function setRateFields() {
    const model = find("rateModel").value;
    const rate = report?.rates.find(row => row.model === model) ??
      report?.catalog?.find(row => row.aliases.some(([, id]) => id === model));
    for (const [id, field] of [["rateInput", "input"], ["rateOutput", "output"], ["rateRead", "cache_read"], ["rateWrite", "cache_write"]]) {
      find(id).value = rate?.[field] ?? "";
    }
  }

  function saveForm(id, endpoint, body, successText) {
    const form = find(id);
    const status = element("p", "usage-form-status");
    status.setAttribute("role", "status");
    status.hidden = true;
    form.append(status);
    form.addEventListener("submit", async event => {
      event.preventDefault();
      const submit = form.querySelector("button[type=submit]");
      if (submit.disabled) return;
      submit.disabled = true;
      status.hidden = false;
      status.classList.remove("error");
      status.textContent = "Saving…";
      try {
        await api(endpoint, { method: "POST", body: JSON.stringify(body()) });
        status.textContent = successText;
        await loadUsage({ preserve: true });
      } catch (error) {
        status.classList.add("error");
        status.textContent = error.message;
      } finally {
        submit.disabled = false;
      }
    });
  }

  function exportRows(field, title, filename) {
    const byModel = field === "models";
    const csvText = value => `"${value.replace(/^[=+@\-\t\r\n]/, "'$&").replaceAll('"', '""')}"`;
    const headers = [title, ...(byModel ? ["Provider"] : []), "Input tokens", "Output tokens", "Cache read tokens",
      "Cache write tokens", "Usage entries", "Estimated USD", "Unpriced entries", "Partial entries"];
    const rows = report[field].map(row => {
      const keys = byModel ? [csvText(row.model), csvText(row.provider ?? "")] : [row.date];
      return [...keys, ...tokenFields.map(token => row[token]), row.requests,
        row.requests === row.unpriced_requests ? "" : row.estimated_usd, row.unpriced_requests, row.partial_requests ?? 0];
    });
    downloadFile([headers, ...rows].map(row => row.join(",")).join("\r\n"), filename, "text/csv;charset=utf-8");
  }

  toggle.hidden = !expandEnabled;
  toggle.addEventListener("click", () => setExpanded(details.hidden));
  document.getElementById("openUsage").addEventListener("click", () => {
    setExpanded(false);
    dialog.querySelector(".usage-body").scrollTop = 0;
    dialog.querySelectorAll(".usage-form-status").forEach(status => { status.hidden = true; });
    dialog.showModal();
    void loadUsage();
  });
  period.addEventListener("change", () => void loadUsage());
  metric.addEventListener("change", () => { if (report) renderChart(); });
  find("openUsageBudget").addEventListener("click", () => openSettings("usageBudgetSettings", "usageBudget"));
  find("rateModel").addEventListener("input", setRateFields);
  find("exportUsage").addEventListener("click", () => exportRows("daily", "Day", "AiMate-usage.csv"));
  find("exportUsageModels").addEventListener("click", () => exportRows("models", "Model", "AiMate-usage-models.csv"));
  saveForm("usageBudgetForm", "/api/usage/budget", () => ({ monthly_usd: Number(find("usageBudget").value), mode: find("usageBudgetMode").value }), "Budget saved.");
  saveForm("usageInvoiceForm", "/api/usage/invoice", () => ({ month: find("invoiceMonth").value, model: find("invoiceModel").value, amount: Number(find("invoiceAmount").value) }), "Bill comparison saved.");
  saveForm("usageRateForm", "/api/usage/rates", () => ({ model: find("rateModel").value, input: Number(find("rateInput").value),
    output: Number(find("rateOutput").value), cache_read: find("rateRead").valueAsNumber,
    cache_write: find("rateWrite").valueAsNumber }), "Model rates saved.");
})();
