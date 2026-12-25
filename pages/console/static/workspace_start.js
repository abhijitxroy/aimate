/* First-use setup and an optional daily summary of saved work. */
(() => {
  "use strict";
  const flags = window.AiMateFeatures;
  const welcomeEnabled = flags?.workspaceWelcome !== false;
  const morningEnabled = flags?.morningBriefing !== false;
  if (!welcomeEnabled && !morningEnabled) return;

  const greetings = {
    ar:"أهلاً وسهلاً", bn:"স্বাগতম", de:"Willkommen", es:"Bienvenido", fr:"Bienvenue",
    gu:"સ્વાગત છે", hi:"स्वागत है", id:"Selamat datang", it:"Benvenuto", ja:"ようこそ",
    kn:"ಸ್ವಾಗತ", ko:"환영합니다", ml:"സ്വാഗതം", mr:"स्वागत आहे", nl:"Welkom", pl:"Witaj",
    pt:"Boas-vindas", ru:"Добро пожаловать", ta:"வரவேற்கிறோம்", te:"స్వాగతం",
    tr:"Hoş geldiniz", uk:"Вітаємо", vi:"Chào mừng", zh:"欢迎使用"
  };
  const regions = {IN:"hi", BR:"pt", JP:"ja", KR:"ko", CN:"zh", TW:"zh", DE:"de", FR:"fr",
    ES:"es", IT:"it", NL:"nl", PL:"pl", PT:"pt", RU:"ru", TR:"tr", UA:"uk", VN:"vi", ID:"id"};
  const services = {ai:"AI model", github:"GitHub", jira:"Jira", organization_wiki:"Wiki",
    artifactory:"Artifactory", jenkins:"Jenkins"};
  const sections = {complete: "To complete", progress: "In progress", pending: "Pending"};
  const briefingSources = {github: "GitHub PRs", jira: "Jira", jenkins: "Jenkins"};
  const defaultStart = "05:00";
  let workspace, briefing, welcomeCard, utility, suspended = false;

  function node(tag, text, className) {
    const el = document.createElement(tag);
    if (text) el.textContent = text;
    if (className) el.className = className;
    return el;
  }

  function localGreeting() {
    const languages = navigator.languages?.length ? navigator.languages : [navigator.language];
    for (const language of languages) {
      const greeting = greetings[language.toLowerCase().split("-")[0]];
      if (greeting) return greeting;
    }
    try {
      const locale = new Intl.Locale(languages[0]);
      return greetings[regions[locale.region]] || "";
    } catch { return ""; }
  }

  function key(name) { return `aimate.workspaceStart.${workspace.id}.${name}`; }
  function read(name) {
    try { return localStorage.getItem(key(name)); } catch { return null; }
  }
  function write(name, value) {
    try { localStorage.setItem(key(name), value); } catch { /* Optional browser preferences. */ }
  }

  function welcome(state) {
    const target = document.querySelector("#welcome");
    if (!welcomeEnabled || !target) return;
    if (!state.conversations?.length && read("welcomed") !== "yes") {
      if (!welcomeCard) {
        welcomeCard = node("section", null, "workspace-welcome-card");
        target.querySelector("h1")?.after(welcomeCard);
      }
      const greeting = localGreeting();
      const connections = node("div", null, "workspace-start-actions");
      if (state.access?.configure_connections ?? state.access?.configure) {
        for (const [service, label] of Object.entries(services)) {
          const tab = document.querySelector(`[data-settings-tab="${service}"]`);
          if (!tab || tab.hidden) continue;
          const report = state.connection_checks?.[service];
          const connected = tab.querySelector("[data-connection-dot]")?.dataset.state === "passed";
          const button = node("button", connected ? `${label} ✓` : label);
          button.type = "button";
          button.title = connected ? `${label} connected` : `Open ${label} setup`;
          if (report?.status === "passed" || connected) button.classList.add("workspace-connected");
          button.onclick = () => { document.querySelector("#openSettings")?.click(); tab.click(); };
          connections.append(button);
        }
      }
      const done = node("button", "Start chatting", "primary");
      done.type = "button";
      done.onclick = () => {
        write("welcomed", "yes");
        welcomeCard.remove();
        welcomeCard = null;
        document.querySelector("#question")?.focus();
      };
      welcomeCard.replaceChildren(node("h2", greeting ? `Welcome · ${greeting}` : "Welcome"),
        node("p", "A true friend of your workplace"));
      if (connections.childElementCount) welcomeCard.append(
        node("p", "Connect any tools you use. You can do this later in Settings.", "muted"), connections);
      welcomeCard.append(done);
    } else {
      if (state.conversations?.length) write("welcomed", "yes");
      welcomeCard?.remove();
      welcomeCard = null;
    }
  }

  function settings() {
    const start = read("briefingStart");
    const zone = read("briefingZone") || "";
    let clock = null;
    if (zone) {
      try {
        clock = new Intl.DateTimeFormat("en-US", {timeZone: zone, year: "numeric", month: "numeric",
          day: "numeric", hour: "2-digit", minute: "2-digit", hourCycle: "h23"});
      } catch { /* Use the device time zone if a saved zone is unavailable. */ }
    }
    return {start: /^(?:0\d|1[01]):[0-5]\d$/.test(start || "") ? start : defaultStart,
      zone: clock ? zone : "", clock,
      sections: Object.keys(sections).filter(id => read(`briefingSection.${id}`) !== "off")};
  }

  function briefingClock(date, formatter) {
    if (formatter) {
      const parts = Object.fromEntries(formatter.formatToParts(date).map(({type, value}) => [type, value]));
      return {today: `${parts.year}-${parts.month}-${parts.day}`, time: Number(parts.hour) * 60 + Number(parts.minute)};
    }
    return {today: `${date.getFullYear()}-${date.getMonth() + 1}-${date.getDate()}`,
      time: date.getHours() * 60 + date.getMinutes()};
  }

  function items(tasks, now) {
    return tasks.filter(task => !task.completed).map(task => {
      const match = task.title.match(/\n\n\[To-do status\] (progress|pending|validation|blocked)\b/);
      const status = match?.[1] || "pending";
      const days = Number.isFinite(task.created) && task.created > 0 ?
        Math.max(0, Math.floor((now.getTime() / 1000 - task.created) / 86400)) : null;
      return {title:task.title.split("\n", 1)[0], status, days, priority:task.priority || "P2"};
    }).sort((a,b) => a.priority.localeCompare(b.priority) || (b.days ?? -1) - (a.days ?? -1));
  }

  function briefingSourceControls(target, panel) {
    const details = node("details", null, "briefing-source-checks");
    details.append(node("summary", "Check connected sources"));
    for (const [id, label] of Object.entries(briefingSources)) {
      const section = node("section");
      const watch = node("textarea");
      watch.maxLength = 500;
      watch.rows = 2;
      watch.value = read(`briefingWatch.${id}`) || "";
      watch.setAttribute("aria-label", `${label} accounts to track`);
      watch.placeholder = "One account ID per line";
      watch.oninput = () => write(`briefingWatch.${id}`, watch.value);
      const controls = node("div", null, "workspace-start-actions");
      const check = node("button", `Check ${label}`);
      const previous = node("button", "Previous");
      const next = node("button", "Next");
      const result = node("div");
      result.setAttribute("aria-live", "polite");
      const pageControls = node("span");
      pageControls.hidden = true;
      pageControls.append(previous, next);
      controls.append(check, pageControls);
      let currentPage = 1;

      async function load(page) {
        check.disabled = previous.disabled = next.disabled = true;
        result.replaceChildren(node("p", "Checking…"));
        try {
          const query = new URLSearchParams({page: String(page)});
          if (id !== "github") {
            const accounts = watch.value.split(/\r?\n/).map(value => value.trim()).filter(Boolean);
            if (accounts.length) query.set("watch", accounts.join(","));
          }
          const data = await target.api(`/api/briefing/${id}?${query}`);
          if (workspace !== target || briefing !== panel) return;
          const list = node("ul");
          for (const row of data.items) {
            const item = node("li");
            let title = node("strong", row.title);
            try {
              const url = new URL(row.url);
              if (url.protocol === "https:" && !url.username && !url.password) {
                title = node("a", row.title);
                title.href = url.href;
                title.rel = "noopener noreferrer";
                title.target = "_blank";
              }
            } catch { /* Rows without a usable URL still display the source label. */ }
            item.append(title, node("small", row.detail));
            list.append(item);
          }
          result.replaceChildren(node("p", data.note),
            list.childElementCount ? list : node("p", "No matching items from this check."));
          if (data.failed_targets) result.append(node("p", "Some source checks failed. Results are incomplete."));
          currentPage = page;
          pageControls.hidden = id !== "github" || (page === 1 && !data.has_next);
          previous.disabled = page <= 1;
          next.disabled = !data.has_next;
        } catch (error) {
          result.replaceChildren(node("p", error.message || "Could not check this source."));
          pageControls.hidden = true;
        } finally {
          check.disabled = false;
        }
      }

      check.onclick = () => load(1);
      previous.onclick = () => load(currentPage - 1);
      next.onclick = () => load(currentPage + 1);
      section.append(node("h3", label));
      if (id !== "github") section.append(watch);
      section.append(controls, result);
      details.append(section);
    }
    return details;
  }

  async function showBriefing(manual = false) {
    if (!morningEnabled || !workspace || suspended || document.querySelector("#workspace")?.hidden) return;
    const date = new Date();
    const config = settings();
    const {today, time} = briefingClock(date, config.clock);
    const [startHour, startMinute] = config.start.split(":").map(Number);
    if (!manual && (document.hidden || !config.sections.length || time < startHour * 60 + startMinute || time >= 720 ||
        read("morning") !== "on" || read("lastBriefing") === today || document.querySelector("dialog[open]"))) return;
    if (briefing) return;
    const target = workspace;
    const panel = node("section", null, "workspace-briefing");
    panel.setAttribute("aria-label", "Work briefing");
    panel.setAttribute("aria-live", "polite");
    const close = node("button", "×");
    const heading = node("div", null, "workspace-briefing-head");
    const title = time < 720 ? "Good morning" : "Your work briefing";
    close.type = "button";
    close.setAttribute("aria-label", "Dismiss briefing");
    close.onclick = () => { panel.remove(); if (briefing === panel) briefing = null; };
    heading.append(node("h2", title), close);
    const content = node("div");
    content.append(node("p", "Loading your To-do…"));
    panel.append(heading, content);
    briefing = panel;
    document.querySelector("#workspace").append(panel);
    try {
      const {tasks} = config.sections.length ? await target.api("/api/todos") : {tasks: []};
      if (workspace !== target || briefing !== panel) return;
      if (!manual && (read("morning") !== "on" || read("lastBriefing") === today)) {
        close.click();
        return;
      }
      const open = items(tasks, date);
      const grouped = {complete: [], progress: [], pending: []};
      for (const task of open) {
        const group = ["progress", "validation"].includes(task.status) ? "progress" :
          task.status === "pending" && ["P0", "P1"].includes(task.priority) ? "complete" : "pending";
        grouped[group].push(task);
      }
      content.replaceChildren();
      if (!config.sections.length) content.append(node("p", "Choose which To-do sections to show in Briefing settings."));
      else if (!config.sections.some(id => grouped[id].length)) {
        content.append(node("p", "There are no open To-dos in the selected sections."));
      } else for (const id of config.sections) {
        const group = grouped[id];
        const section = node("section");
        const list = node("ul");
        section.append(node("h3", `${sections[id]} · ${group.length}`));
        for (const task of group.slice(0, 3)) {
          const line = node("li");
          line.append(node("span", task.title), node("small", [task.status === "blocked" ? "Blocked" :
            task.status === "validation" ? "Needs verification" : "", task.days === null ? "" :
            task.days ? `${task.days}d open` : "Open today"].filter(Boolean).join(" · ")));
          list.append(line);
        }
        if (list.childElementCount) section.append(list);
        content.append(section);
      }
      const actions = node("div", null, "workspace-start-actions");
      const openTodos = node("button", "Open To-do");
      openTodos.type = "button";
      openTodos.onclick = () => { close.click(); document.querySelector("#openTodos")?.click(); };
      const settings = node("button", "Briefing settings");
      settings.type = "button";
      settings.onclick = () => { close.click(); document.querySelector("#openUtilities")?.click(); };
      actions.append(openTodos, settings);
      content.append(actions);
      if (target.briefingSources) content.append(briefingSourceControls(target, panel));
      if (!manual) write("lastBriefing", today);
    } catch {
      if (briefing === panel) content.replaceChildren(node("p", "Your To-do could not be loaded. Try again from Utilities."));
    }
  }

  function briefingPreferences() {
    const panel = node("fieldset", null, "utility-briefing-preferences");
    const availableZones = new Set(["UTC", ...(Intl.supportedValuesOf?.("timeZone") || [])]);
    const time = node("input");
    time.type = "time";
    time.min = "00:00";
    time.max = "11:59";
    time.required = true;
    const zone = node("select");
    zone.append(new Option("Device time zone", ""));
    for (const name of availableZones) zone.append(new Option(name, name));
    const timeLabel = node("label", "Show from");
    const zoneLabel = node("label", "Time zone");
    timeLabel.append(time);
    zoneLabel.append(zone);
    panel.append(node("legend", "Schedule and sections"), timeLabel, zoneLabel);
    const sectionInputs = {};
    const closeBriefing = () => briefing?.querySelector("button")?.click();
    for (const [id, title] of Object.entries(sections)) {
      const label = node("label", null, "utility-preference");
      const input = node("input");
      input.type = "checkbox";
      input.onchange = () => {
        if (!workspace || suspended) return;
        write(`briefingSection.${id}`, input.checked ? "on" : "off");
        closeBriefing();
      };
      label.append(input, node("span", title));
      panel.append(label);
      sectionInputs[id] = input;
    }
    time.onchange = () => {
      if (!workspace || suspended) return;
      if (!time.checkValidity()) {
        time.value = settings().start;
        return;
      }
      write("briefingStart", time.value);
      closeBriefing();
    };
    zone.onchange = () => {
      if (!workspace || suspended) return;
      write("briefingZone", zone.value);
      closeBriefing();
    };
    function sync() {
      const config = settings();
      time.value = config.start;
      if (config.zone && !availableZones.has(config.zone)) {
        availableZones.add(config.zone);
        zone.append(new Option(config.zone, config.zone));
      }
      zone.value = config.zone;
      for (const [id, input] of Object.entries(sectionInputs)) input.checked = config.sections.includes(id);
    }
    return {panel, sync};
  }

  function installUtility() {
    const tools = document.querySelector("#utilitiesDialog .utility-tools");
    if (!morningEnabled || utility || !tools) return;
    utility = node("section", null, "utility-tool workspace-briefing-settings");
    const label = node("label", null, "utility-preference");
    const toggle = node("input");
    toggle.type = "checkbox";
    label.append(toggle, node("span", "Show each morning"));
    const preview = node("button", "Show briefing now", "utility-action");
    preview.type = "button";
    preview.onclick = () => { tools.closest("dialog").close(); void showBriefing(true); };
    toggle.onchange = () => {
      if (!workspace) return;
      write("morning", toggle.checked ? "on" : "off");
      if (!toggle.checked) briefing?.querySelector("button")?.click();
    };
    const icon = node("span", "☀", "utility-mark");
    icon.setAttribute("aria-hidden", "true");
    const copy = node("div", null, "utility-copy");
    const controls = node("div", null, "utility-briefing-controls");
    controls.append(label, preview);
    const preferences = briefingPreferences();
    copy.append(node("h3", "Morning briefing"), node("small", "See open work once each morning before noon."),
      controls, preferences.panel);
    utility.append(icon, copy);
    tools.append(utility);
    toggle.checked = read("morning") === "on";
    utility.syncPreferences = preferences.sync;
    utility.syncPreferences();
  }

  window.AiMateWorkspaceStart = Object.freeze({configure(state, api) {
    const id = state.workspace?.preference_key || (!state.workspace?.personal ? "owner" : "");
    if (!id || state.demo || state.public_showcase) {
      suspended = true;
      briefing?.querySelector("button")?.click();
      welcomeCard?.remove();
      welcomeCard = null;
      if (utility) utility.hidden = true;
      return;
    }
    suspended = false;
    if (!workspace || workspace.id !== id) {
      briefing?.querySelector("button")?.click();
      welcomeCard?.remove();
      welcomeCard = null;
      workspace = {id, api, briefingSources: state.briefing_sources === true};
    }
    welcome(state);
    installUtility();
    if (utility) {
      utility.hidden = false;
      utility.querySelector("input").checked = read("morning") === "on";
      utility.syncPreferences();
    }
    void showBriefing();
  }, signOut() {
    suspended = true;
    briefing?.querySelector("button")?.click();
    welcomeCard?.remove();
    welcomeCard = null;
    workspace = null;
  }});
  document.addEventListener("DOMContentLoaded", () => { if (workspace && !suspended) installUtility(); });
  window.addEventListener("focus", () => void showBriefing());
  document.addEventListener("visibilitychange", () => void showBriefing());
  if (morningEnabled) window.setInterval(() => void showBriefing(), 60_000);
})();
