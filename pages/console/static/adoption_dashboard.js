/* Server-scoped admin analytics. DOM text only. */
(() => {
  const settings = document.getElementById("settings-changes");
  if (!settings) return;
  const node = (tag, text, className) => {
    const el = document.createElement(tag);
    if (text != null) el.textContent = text;
    if (className) el.className = className;
    return el;
  };
  const button = (text, fn) => {
    const el = node("button", text);
    el.type = "button";
    el.onclick = fn;
    return el;
  };
  const select = (options, initial) => {
    const el = node("select");
    options.forEach(([value, label]) => el.add(new Option(label, value)));
    el.value = initial;
    return el;
  };
  function field(label, control) {
    const el = node("label", label);
    el.append(control);
    return el;
  }
  const fmt = new Intl.NumberFormat();
  const usd = new Intl.NumberFormat("en-US", {style: "currency", currency: "USD", maximumFractionDigits: 4});
  const pct = (value, total) => value != null && total ? `${(100 * value / total).toFixed(1)}%` : "—";
  const number = value => value == null ? "Unavailable" : fmt.format(value);
  const statusNames = {
    online: "Online now", today: "Active today, offline", week: "Active within 7 days",
    month: "Active within 30 days", inactive: "Inactive 30+ days", never: "Never used",
  };
  const engagementNames = {
    power: "Power · 12+ days", regular: "Regular · 4–11 days", occasional: "Occasional · 1–3 days",
    dormant: "Dormant · 0 days", never: "Never used",
  };
  const colors = ["#4dcba3", "#529ef5", "#ad91f0", "#ebac56", "#e287a1", "#8c97a6"];
  const trendFields = [["active", "Active users"], ["registrations", "Registrations"],
    ["interactions", "Interactions"], ["returning", "Returning users"]];
  const title = node("h2", "Adoption & usage analytics");
  title.id = "adoptionTitle";
  const dialog = node("dialog", null, "adoption-dashboard");
  dialog.setAttribute("aria-labelledby", title.id);
  const head = node("div", null, "dialog-head");
  const status = node("p", null, "adoption-status");
  status.setAttribute("role", "status");
  const content = node("div", null, "adoption-content");
  const filter = node("form", null, "adoption-filters");
  const range = select([["1", "Today"], ["7", "Last 7 days"], ["30", "Last 30 days"],
    ["90", "Last 90 days"], ["custom", "Custom"]], "30");
  const from = node("input"), to = node("input"), search = node("input");
  from.type = to.type = "date";
  search.type = "search";
  search.maxLength = 80;
  const dateFields = [field("From (UTC)", from), field("Through (UTC)", to)];
  const feature = select([["", "All features"]], "");
  const category = select([["", "All statuses"], ...Object.entries(statusNames)], "");
  const metric = select(trendFields, "active");
  const bucket = select([["day", "Daily"], ["week", "Weekly"], ["month", "Monthly"]], "day");
  const cohort = select([["activation", "First use"], ["registration", "Registration"]], "activation");
  const sort = select([["requests", "Most requests"], ["least", "Fewest requests"], ["days", "Most active days"],
    ["last", "Last active"], ["registered", "Newest"], ["name", "Name"]], "requests");
  const overview = button("Adoption", () => setTab("overview"));
  const resource = button("AI consumption", () => setTab("cost"));
  const tabs = node("nav", null, "adoption-tabs");
  tabs.setAttribute("aria-label", "Analytics sections");
  tabs.append(overview, resource);
  const detailFilter = node("span", null, "adoption-user-filter");
  const clearUser = button("All users", () => { user = null; page = 1; void refresh(); });
  const launch = button("Adoption & usage analytics", () => { dialog.showModal(); void refresh(); });
  launch.hidden = true;
  const close = button("×", () => dialog.close());
  close.className = "close";
  close.setAttribute("aria-label", "Close adoption dashboard");
  head.append(title, close);
  filter.append(field("Date range", range), ...dateFields, field("Feature", feature),
    field("Account status", category), detailFilter, clearUser, button("Refresh", () => void refresh()));
  dialog.append(head, tabs, filter, status, content);
  document.body.append(dialog);
  (settings.querySelector("legend") || settings.firstElementChild).after(launch);
  let api, presence = false, user = null, tab = "overview", page = 1, report = null, version = 0;

  const svg = (tag, attributes = {}) => {
    const el = document.createElementNS("http://www.w3.org/2000/svg", tag);
    Object.entries(attributes).forEach(([key, value]) => el.setAttribute(key, value));
    return el;
  };
  function tip(target, text) {
    const label = svg("title");
    label.textContent = text;
    target.append(label);
  }
  function section(label, note) {
    const item = node("section", null, "adoption-section");
    item.append(node("h3", label));
    if (note) item.append(node("p", note, "hint"));
    return item;
  }
  function table(headers, values) {
    const wrapper = node("div", null, "adoption-table");
    const grid = node("table");
    const head = grid.createTHead().insertRow();
    headers.forEach(label => {
      const cell = node("th", label);
      cell.scope = "col";
      head.append(cell);
    });
    const body = grid.createTBody();
    values.forEach(row => {
      const target = body.insertRow();
      row.forEach(value => {
        const cell = target.insertCell();
        if (value instanceof Node) cell.append(value);
        else cell.textContent = value;
      });
    });
    if (!values.length) {
      const cell = body.insertRow().insertCell();
      cell.colSpan = headers.length;
      cell.textContent = "No data in this view.";
    }
    wrapper.append(grid);
    return wrapper;
  }
  function chart(rows, key, label, kind = "line", formatter = number) {
    const width = 640, height = 128, base = 104;
    const plot = svg("svg", {viewBox: `0 0 ${width} ${height}`, role: "img", "aria-label": label});
    plot.classList.add("adoption-chart");
    const max = Math.max(1, ...rows.map(row => row[key] ?? 0));
    for (const y of [8, 40, 72, base]) plot.append(svg("path", {d: `M0 ${y}H640`, class: "chart-grid"}));
    const step = width / Math.max(rows.length, 1);
    const points = rows.map((row, index) => [step * (index + .5), base - row[key] / max * (base - 8)]);
    if (kind === "line") {
      let run = [];
      rows.forEach((row, index) => {
        if (row[key] == null) {
          if (run.length > 1) plot.append(svg("polyline", {points: run.join(" "), class: "chart-line"}));
          run = [];
        } else run.push(points[index].join(","));
      });
      if (run.length > 1) plot.append(svg("polyline", {points: run.join(" "), class: "chart-line"}));
    }
    rows.forEach((row, index) => {
      if (row[key] == null) return;
      const [x, y] = points[index];
      const mark = kind === "bar" ? svg("rect", {x: x - step * .31, y, width: step * .62, height: base - y, rx: 2})
        : svg("circle", {cx: x, cy: y, r: rows.length > 90 ? 2 : 3});
      mark.classList.add("chart-mark");
      tip(mark, `${row.day} · ${formatter(row[key])} ${kind === "bar" || key !== "usd" ? label.toLowerCase() : ""}`);
      plot.append(mark);
    });
    const labels = node("div", null, "adoption-chart-labels");
    labels.append(node("span", rows[0]?.day || "No recorded data"), node("span", rows.at(-1)?.day || ""));
    const group = node("div");
    group.append(plot, labels);
    return group;
  }
  function donut(rows, total) {
    const radius = 46, length = 2 * Math.PI * radius;
    const drawing = svg("svg", {viewBox: "0 0 120 120", role: "img", "aria-label": "Registered account status"});
    drawing.classList.add("adoption-donut");
    drawing.append(svg("circle", {cx: 60, cy: 60, r: radius, class: "chart-ring"}));
    let offset = 0;
    const legend = node("ul", null, "adoption-legend");
    Object.entries(statusNames).forEach(([key, label], index) => {
      const count = rows.find(row => row.key === key)?.count || 0;
      const size = total ? count / total * length : 0;
      if (size) {
        const ring = svg("circle", {cx: 60, cy: 60, r: radius, fill: "none", stroke: colors[index], "stroke-width": 13,
          "stroke-dasharray": `${size} ${length - size}`, "stroke-dashoffset": -offset, transform: "rotate(-90 60 60)"});
        tip(ring, `${label} · ${number(count)} (${pct(count, total)})`);
        drawing.append(ring);
        offset += size;
      }
      const item = node("li");
      const dot = svg("svg", {viewBox: "0 0 10 10", width: 10, height: 10, "aria-hidden": "true"});
      dot.append(svg("circle", {cx: 5, cy: 5, r: 4, fill: colors[index]}));
      item.append(dot, node("span", label), node("strong", `${number(count)} · ${pct(count, total)}`));
      legend.append(item);
    });
    const body = node("div", null, "adoption-distribution");
    body.append(drawing, legend);
    return body;
  }
  function bars(rows, max) {
    const list = node("div", null, "adoption-bars");
    rows.forEach(([label, value, subtitle]) => {
      const line = node("div", null, "adoption-bar");
      const meter = node("progress");
      meter.max = Math.max(1, max);
      if (value == null) meter.hidden = true;
      else meter.value = value;
      meter.setAttribute("aria-label", label);
      line.append(node("span", label), node("strong", subtitle), meter);
      list.append(line);
    });
    return list;
  }
  function cards(data) {
    const t = data.totals;
    function rolling(key, note) {
      const previous = data.rolling_previous[key];
      if (data.rolling_partial?.[key]) return `${note} · Partial coverage`;
      if (previous == null) return note;
      const change = t[key] - previous;
      return `${note} · ${change > 0 ? "+" : ""}${number(change)} vs. prior${previous ? ` (${pct(change, previous)})` : ""}`;
    }
    const labels = [
      ["Registered", number(t.registered), "Eligible accounts with an observed sign-in"],
      ["Online now", `${number(t.online)} · ${pct(t.online, t.registered)}`, "Visible browser seen in the last 150 seconds"],
      ["Active today", `${number(t.dau)} · ${pct(t.dau, t.registered)}`, rolling("dau", "Unique users today, UTC")],
      ["Adoption", pct(t.activated, t.registered), `${number(t.activated)} accounts have ever used AiMate`],
      ["Active in 7 days", `${number(t.wau)} · ${pct(t.wau, t.registered)}`, rolling("wau", "Unique users, including today")],
      ["Active in 30 days", `${number(t.mau)} · ${pct(t.mau, t.registered)}`, rolling("mau", "Unique users, including today")],
      ["Inactive", `${number(t.inactive)} · ${pct(t.inactive, t.registered)}`, "Used before, with no activity in 30 days"],
      ["Never used", `${number(t.never_used)} · ${pct(t.never_used, t.registered)}`, "No recorded qualifying activity"],
    ];
    const grid = node("div", null, "adoption-cards");
    labels.forEach(([name, value, note]) => {
      const card = node("div", null, "adoption-kpi");
      card.append(node("span", name), node("strong", value), node("small", note));
      grid.append(card);
    });
    return grid;
  }
  function dayRows(data) {
    const fill = new Map(data.daily.map(row => [row.day, row]));
    const unobserved = new Set(data.unobserved_days || []);
    const rows = [];
    const start = data.start > data.since ? data.start : data.since;
    for (const day = new Date(start); day <= new Date(data.end); day.setUTCDate(day.getUTCDate() + 1)) {
      const key = day.toISOString().slice(0, 10);
      rows.push(unobserved.has(key) ? {day: key, unavailable: true}
        : fill.get(key) || {day: key, active: 0, interactions: 0, registrations: 0, returning: 0});
    }
    return rows;
  }
  function bucketRows(rows, data, scale) {
    if (scale === "day") return rows;
    const lookup = new Map(data.periods[scale].map(row => [row.day, row]));
    const grouped = new Map();
    for (const row of rows) {
      const day = new Date(row.day);
      day.setUTCDate(day.getUTCDate() - (day.getUTCDay() + 6) % 7);
      const key = scale === "month" ? row.day.slice(0, 7) : day.toISOString().slice(0, 10);
      if (!grouped.has(key)) grouped.set(key, {day: key, active: 0, interactions: 0, returning: 0, ...lookup.get(key), registrations: 0});
      const group = grouped.get(key);
      if (row.unavailable) Object.assign(group, {unavailable: true, active: null, interactions: null, returning: null, registrations: null});
      if (!group.unavailable) group.registrations += row.registrations;
    }
    return [...grouped.values()];
  }
  function delta(current, before, label) {
    if (before == null) return `${label} ${number(current)} · previous period unavailable`;
    const diff = current - before;
    const signed = `${diff > 0 ? "+" : ""}${number(diff)}`;
    return `${label} ${number(current)} (${signed}${before ? `, ${pct(diff, before)}` : ""})`;
  }
  function overviewSections(data) {
    const t = data.totals, days = dayRows(data);
    const distribution = section("Account activity", "One status per account. Online presence takes precedence.");
    distribution.append(donut(data.status, t.registered));
    if (!days.length) return [cards(data), distribution, usersSection(data)];
    const activity = section("Activity over time",
      [delta(t.active, data.previous?.active, "Active users"), delta(t.interactions, data.previous?.interactions, "Interactions"),
       delta(days.some(day => day.unavailable) ? null : days.reduce((sum, day) => sum + day.registrations, 0),
         data.previous?.registrations, "Registrations")].join(" · "));
    const controls = node("div", null, "adoption-filters");
    controls.append(field("Measure", metric), field("Interval", bucket));
    const rows = bucketRows(days, data, bucket.value);
    const name = trendFields.find(([key]) => key === metric.value)[1];
    activity.append(controls, chart(rows, metric.value, name, metric.value === "interactions" || metric.value === "registrations" ? "bar" : "line"));
    const exact = node("details");
    exact.append(node("summary", "View chart values"), table(["UTC period", "Active", "Registrations", "Interactions", "Returning"],
      rows.map(row => [row.day, ...["active", "registrations", "interactions", "returning"].map(key => number(row[key]))])));
    activity.append(exact);
    const features = section("Feature adoption", "Unique accounts and requests in the selected date range.");
    const hasGaps = days.some(day => day.unavailable);
    const featureRows = Object.entries(data.feature_labels).filter(([id]) => (!feature.value || id === feature.value)
      && (!hasGaps || data.features.some(row => row.feature === id)))
      .map(([id, name]) => ({id, name, requests: 0, users: 0, ...data.features.find(row => row.feature === id)}))
      .sort((a, b) => b.requests - a.requests || a.name.localeCompare(b.name));
    features.append(bars(featureRows.map(row => [
      button(row.name, () => { feature.value = row.id; page = 1; void refresh(); }),
      row.requests, `${number(row.requests)} requests · ${number(row.users)} users · ${pct(row.users, t.registered)} of registered · ${pct(row.users, t.active_all_features)} of all active`,
    ]), featureRows[0]?.requests || 0));
    if (feature.value) {
      const counts = new Map(data.feature_daily.map(row => [row.day, row.requests]));
      features.append(chart(days.map(row => ({day: row.day, count: row.unavailable ? null : counts.get(row.day) || 0})), "count", "Feature requests", "bar"));
    }
    const funnel = section("Activation funnel", "Percentages use all registered accounts in scope. Activation means first qualifying use.");
    const stages = [["Registered", t.registered], ["Ever used", t.activated], ["Active in period", t.active],
      ["Returning in period", t.returning], ["Regularly engaged and returning", t.engaged]];
    funnel.append(bars(stages.map(([label, count]) => [label, count, `${number(count)} · ${pct(count, t.registered)}`]), t.registered));
    funnel.append(node("p", `Returning rate among active users ${pct(t.returning, t.active)} · Average signup to activation ${t.activation_days == null ? "—" : `${t.activation_days.toFixed(1)} calendar days`}`, "hint"));
    const engagement = section("Engagement", "Thresholds are based on distinct active days in the selected period.");
    engagement.append(bars(Object.entries(engagementNames).map(([key, name]) => {
      const count = data.engagement.find(row => row.key === key)?.count || 0;
      return [name, count, `${number(count)} · ${pct(count, t.registered)}`];
    }), t.registered));
    const retention = section("Cohort retention", "Weekly cohorts start Monday UTC. Retention is activity in the follow-up week divided by the original cohort. A dash means the cohort or follow-up week is incomplete.");
    if (feature.value) retention.append(node("p", "Clear the feature filter to see all-product retention."));
    else retention.append(field("Group accounts by", cohort), table(["Cohort week", "Accounts", "Week 1", "Week 2", "Week 4", "Week 8"],
      data.cohorts[cohort.value].map(row => [row.week, `${number(row.size)}${row.partial ? " · Partial cohort" : ""}`, ...[1, 2, 4, 8].map(week => {
        const value = row[`w${week}`];
        return value == null ? "—" : `${number(value)} · ${pct(value, row.size)}`;
      })])));
    const main = node("div", null, "adoption-grid");
    main.append(activity, distribution, features, funnel, engagement, retention);
    return [cards(data), main, usersSection(data)];
  }
  function usersSection(data) {
    const sectionNode = section(user ? `Account activity · ${user.name}` : "Users", "Registration means the first observed sign-in. Last active is the most recent qualifying use.");
    if (user) {
      sectionNode.append(chart(dayRows(data), "interactions", "Interactions", "bar"));
    }
    const controls = node("form", null, "adoption-filters");
    controls.onsubmit = event => { event.preventDefault(); page = 1; void refresh(); };
    const find = node("button", "Search");
    find.type = "submit";
    controls.append(field("Find by name", search), field("Sort users", sort), find);
    sectionNode.append(controls, table(["Name", "Registered", "Last active", "Status", "Requests", "Active days", "Top feature"],
      data.users.map(row => [
        button(row.name, () => { user = row; search.value = ""; page = 1; void refresh(); }),
        row.registered, row.last_day || "—", statusNames[row.category],
        row.requests == null ? "—" : number(row.requests), row.days == null ? "—" : number(row.days),
        data.feature_labels[row.top_feature] || "—",
      ])));
    const count = Math.max(1, Math.ceil(data.user_count / data.page_size));
    const pager = node("div", null, "adoption-pager");
    const prev = button("Previous", () => { page--; void refresh(); });
    const next = button("Next", () => { page++; void refresh(); });
    prev.disabled = page <= 1;
    next.disabled = page >= count;
    pager.append(prev, node("span", `Page ${page} of ${count} · ${number(data.user_count)} accounts`), next);
    sectionNode.append(pager);
    return sectionNode;
  }
  function price(row, coverageGap = false) {
    return row.usd != null && row.calls > row.missing + row.unpriced
      ? `${coverageGap || row.missing || row.unpriced || row.partial ? "Partial est." : "Est."} ${usd.format(row.usd)}` : "Unavailable";
  }
  function tokenCount(row, key) {
    if (!row.calls) return "—";
    if (row[key] == null) return "Unavailable";
    const reports = row[key === "cached" ? "cache_reports" : `${key}_reports`];
    return `${number(row[key])}${reports < row.calls ? " · Partial" : ""}`;
  }
  function costSections(data) {
    const {cost, totals, feature_labels: labels} = data;
    const t = cost.total;
    const coverageGap = data.unobserved_days?.length > 0;
    const sectionNode = section("AI consumption", "Provider-reported usage from tracked chats. Model calls include routing and retries. USD uses catalog or workspace rates at measurement time. Invoices remain in Usage & billing.");
    if (!t) return [sectionNode];
    sectionNode.append(table(["Model calls", "Input", "Output", "Cached", "USD", "Avg. per model call", "Avg. per active user"],
      [[number(t.calls || (coverageGap ? null : 0)), ...["input", "output", "cached"].map(key => tokenCount(t, key)), price(t, coverageGap),
        t.usd != null && !coverageGap && !(t.missing || t.unpriced || t.partial) ? usd.format(t.usd / t.calls) : "—",
        t.usd != null && totals.active && !coverageGap && !(t.missing || t.unpriced || t.partial) ? usd.format(t.usd / totals.active) : "—"]]));
    sectionNode.append(node("p", `${number(t.missing)} calls missing token usage · ${number(t.unpriced)} calls without prices · ${number(t.partial)} partially priced`, "hint"));
    if (t.tracked) sectionNode.append(node("p", `${number(t.failed)} failed · ${number(t.interrupted)} interrupted · ${number(t.limited)} incomplete responses · ${number(t.tracked - t.finished)} without a recorded outcome`, "hint"));
    const trend = section("Estimated cost by day", "Bars show priced subtotals, including partial estimates. Days with no priced calls have no bar.");
    const dailyCost = new Map(cost.daily.map(row => [row.day, row]));
    trend.append(chart(dayRows(data).map(({day, unavailable}) => {
      const row = dailyCost.get(day);
      return {day, usd: unavailable ? null : row?.usd ?? null};
    }), "usd", "Estimated USD", "bar", usd.format));
    const groups = [["models", "Models", row => `${row.model} · ${row.provider}`],
      ["providers", "Providers", row => row.provider], ["features", "Features", row => labels[row.feature]],
      ["users", "Top 25 accounts by model calls", row => row.name]];
    const grid = node("div", null, "adoption-grid");
    for (const [key, title, label] of groups) {
      const item = section(title);
      item.append(table(["Name", "Calls", "Input", "Output", "Cached", "USD"],
        cost[key].map(row => [label(row), number(row.calls), ...["input", "output", "cached"].map(key => tokenCount(row, key)), price(row, coverageGap)])));
      grid.append(item);
    }
    return [sectionNode, trend, grid];
  }
  function render() {
    overview.setAttribute("aria-pressed", String(tab === "overview"));
    resource.setAttribute("aria-pressed", String(tab === "cost"));
    if (!report) return;
    content.replaceChildren(...(tab === "overview" ? overviewSections(report) : costSections(report)));
  }
  function setTab(value) { tab = value; render(); }
  function rangeChanged() {
    for (const item of dateFields) item.hidden = range.value !== "custom";
    page = 1;
    if (range.value !== "custom" || (from.value && to.value)) void refresh();
  }
  async function refresh() {
    if (!api || !dialog.open) return;
    if (range.value === "custom" && (!from.value || !to.value)) {
      status.textContent = "Choose both UTC dates.";
      return;
    }
    const id = ++version;
    const params = new URLSearchParams({feature: feature.value, category: category.value, page, sort: sort.value, search: search.value});
    if (user) params.set("user", user.account);
    if (range.value === "custom") {
      params.set("start", from.value);
      params.set("end", to.value);
    } else {
      const end = new Date();
      const start = new Date(end);
      start.setUTCDate(start.getUTCDate() - Number(range.value) + 1);
      params.set("start", start.toISOString().slice(0, 10));
    }
    status.textContent = "Loading analytics…";
    detailFilter.textContent = user ? user.name : "";
    clearUser.hidden = !user;
    try {
      const data = await api(`/api/adoption?${params}`);
      if (id !== version || !dialog.open) return;
      report = data;
      if (feature.options.length === 1) {
        Object.entries(data.feature_labels).forEach(([id, label]) => feature.add(new Option(label, id)));
      }
      if (range.value !== "custom") { from.value = data.start; to.value = data.end; }
      const todayNote = data.end === data.today ? "Today is in progress. " : "";
      const historyNote = data.end < data.since ? "Activity is unavailable for this range. "
        : data.start < data.since ? `Partial range. Activity before ${data.since} is unavailable. ` : "";
      const gapNote = data.unobserved_days?.length ? `${data.unobserved_days.length} UTC days have incomplete coverage. Totals reflect observed events. ` : "";
      status.textContent = `UTC · activity ${data.start} to ${data.end} · measurement began ${data.since}. ${historyNote}${gapNote}${todayNote}Account status and rolling KPIs are current.`;
      render();
    } catch (error) {
      if (id !== version) return;
      content.replaceChildren();
      status.textContent = error.message;
    }
  }
  async function heartbeat() {
    if (!presence || !api || document.hidden) return;
    try { await api("/api/adoption/presence", {method: "POST"}); } catch { /* Presence expires naturally. */ }
  }
  dialog.addEventListener("close", () => { version++; report = null; content.replaceChildren(); });
  range.onchange = rangeChanged;
  for (const input of [from, to, feature, category, sort]) input.onchange = () => { page = 1; void refresh(); };
  metric.onchange = bucket.onchange = cohort.onchange = render;
  filter.onsubmit = event => event.preventDefault();
  rangeChanged();
  document.addEventListener("visibilitychange", heartbeat);
  window.addEventListener("focus", heartbeat);
  setInterval(() => { void heartbeat(); if (dialog.open && !document.hidden) void refresh(); }, 60_000);
  window.AiMateAdoption = {
    configure(state, request) {
      const visible = Boolean(state?.adoption_dashboard);
      if (!visible && dialog.open) dialog.close();
      launch.hidden = !visible;
      api = request;
      const wasPresent = presence;
      presence = Boolean(state?.adoption_presence);
      if (presence && !wasPresent) void heartbeat();
    },
  };
})();
