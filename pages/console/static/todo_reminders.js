/* Signed-in To-do reminder controls and app-open delivery. */
(() => {
  const byId = id => document.getElementById(id);
  const node = (tag, text) => Object.assign(document.createElement(tag), {textContent:text});
  const path = "/api/todos/reminders";
  const interval = 15_000;
  const deviceZone = Intl.DateTimeFormat().resolvedOptions().timeZone || "UTC";
  const notices = new Map();
  const dialog = byId("todoReminderDialog");
  const todo = byId("todoDialog");
  const form = byId("todoReminderForm");
  const preference = byId("todoBrowserAlerts");
  let context, currentTask, currentSchedule, lastPoll, pollOwner, refreshId = 0;
  let schedules = new Map(), snapshot = "", catchUp = false;

  const panel = node("section", "");
  panel.className = "todo-reminder-alert";
  panel.setAttribute("aria-label", "Task reminder alerts");
  panel.hidden = true;
  const bar = node("header", "");
  const headline = node("strong", "");
  headline.setAttribute("role", "status");
  const close = node("button", "Dismiss alert");
  close.type = "button";
  const items = node("ul", "");
  bar.append(headline, close);
  panel.append(bar, items);
  close.onclick = () => { notices.clear(); catchUp = false; renderAlert(); };

  const zoneOptions = new Set([deviceZone, "UTC", ...(Intl.supportedValuesOf?.("timeZone") || [])]);
  for (const zone of zoneOptions) byId("todoReminderZones").append(new Option(zone));

  function placeAlert() {
    const parent = todo.open ? todo : byId("workspace");
    panel.classList.toggle("in-todo", todo.open);
    if (panel.parentElement !== parent) parent.prepend(panel);
  }
  todo.addEventListener("close", placeAlert);

  function renderAlert() {
    placeAlert();
    panel.hidden = !notices.size;
    headline.textContent = `${catchUp ? "Missed reminders" : "Task reminders"} · ${notices.size}`;
    items.replaceChildren(...[...notices.values()].map(item => {
      const li = node("li", ""), link = node("button", item.title.split("\n", 1)[0]);
      link.type = "button";
      link.onclick = () => context?.openTask(item.task_id);
      li.append(link);
      return li;
    }));
  }

  function optedIn() {
    try { return Boolean(context && localStorage.getItem(context.preferenceKey) === "1"); }
    catch { return Boolean(context?.browserEnabled); }
  }

  function notificationState() {
    if (!("Notification" in window)) return "unsupported";
    if (!optedIn()) return "off";
    return Notification.permission === "granted" ? "requested" : "blocked";
  }

  function renderPreference(message) {
    byId("todoReminderPreferences").hidden = !context;
    const enabled = optedIn();
    preference.setAttribute("aria-pressed", String(enabled));
    preference.textContent = enabled ? "Disable browser reminders" : "Enable browser reminders";
    preference.disabled = !("Notification" in window);
    byId("todoBrowserStatus").textContent = message || (notificationState() === "unsupported"
      ? "This browser does not support notifications. In-app reminders are available."
      : enabled && Notification.permission !== "granted"
        ? "Browser permission is blocked. In-app reminders are available."
        : "In-app reminders are available while AiMate is open.");
  }

  preference.onclick = async () => {
    const settings = context;
    if (!settings) return;
    let enabled = false, message;
    if (!optedIn()) {
      try { enabled = await Notification.requestPermission() === "granted"; }
      catch { /* In-app alerts still work. */ }
      if (!enabled) message = "Browser permission was not granted. In-app reminders are available.";
    }
    if (context !== settings) return;
    settings.browserEnabled = enabled;
    try { localStorage.setItem(settings.preferenceKey, enabled ? "1" : "0"); }
    catch { /* Keep the preference in this page if browser storage is unavailable. */ }
    renderPreference(message);
  };

  async function refresh() {
    if (!context) return;
    const state = context, request = ++refreshId;
    try {
      const response = await state.api(path);
      if (state === context && request === refreshId) {
        const next = JSON.stringify(response.reminders);
        if (next === snapshot) return false;
        snapshot = next;
        schedules = new Map(response.reminders.map(schedule => [schedule.task_id, schedule]));
        return true;
      }
    } catch { /* To-do remains usable when reminders are unavailable. */ }
  }

  function notifyBrowser(count, claim) {
    const result = notificationState();
    if (result !== "requested") return result;
    try {
      const notification = new Notification("AiMate task reminders", {
        body:`${count} ${count === 1 ? "task needs" : "tasks need"} attention in AiMate.`, tag:claim
      });
      notification.onclick = () => { window.focus(); notification.close(); };
      return "requested";
    } catch { return "failed"; }
  }

  async function poll() {
    const state = context;
    if (!state || (document.hidden && notificationState() !== "requested")) return;
    if (pollOwner === state) {
      state.pollAgain = true;
      return;
    }
    pollOwner = state;
    try {
      const response = await state.api(`${path}/claim`, {method:"POST"});
      if (state !== context) return;
      const since = lastPoll ?? Infinity;
      lastPoll = response.server_time;
      if (!response.items.length) return;
      for (const item of response.items) {
        if (Date.parse(item.occurrence_at) < since * 1_000) catchUp = true;
        notices.set(item.task_id, item);
      }
      renderAlert();
      const browser = notifyBrowser(response.items.length, response.claim);
      await state.api(`${path}/receipt`, {method:"POST", body:JSON.stringify({claim:response.claim, browser})});
    } catch { lastPoll = null; /* A failed attempt remains overdue. Unclaimed work can recover on the next poll. */ }
    finally {
      if (state === context && todo.open) {
        const changed = await refresh();
        if (changed && state === context) state.render();
      }
      if (pollOwner === state) pollOwner = null;
      if (state === context && state.pollAgain) {
        state.pollAgain = false;
        void poll();
      }
    }
  }

  function date(iso, timeZone) {
    try { return new Intl.DateTimeFormat(undefined, {dateStyle:"medium", timeStyle:"short", timeZone}).format(new Date(iso)); }
    catch { return iso; }
  }

  function status(schedule) {
    if (!schedule) return "Choose when to be reminded about this task.";
    if (schedule.task_completed) return "Paused while the task is completed.";
    if (schedule.paused) return "Reminder paused.";
    if (schedule.overdue_at) {
      const snoozed = schedule.snoozed_until ? ` · Snoozed until ${date(schedule.snoozed_until, schedule.zone)}` : "";
      const next = schedule.due_at && schedule.due_at > schedule.overdue_at
        ? ` · Next scheduled reminder ${date(schedule.due_at, schedule.zone)}` : "";
      return `Overdue since ${date(schedule.overdue_at, schedule.zone)}${snoozed}${next}`;
    }
    if (schedule.due_at) return `Next reminder ${date(schedule.due_at, schedule.zone)}`;
    return "One-time reminder acknowledged.";
  }

  const delivery = {
    unconfirmed:"Alert attempt is unconfirmed.", off:"Shown in AiMate. Browser notifications are off.",
    unsupported:"Shown in AiMate. Browser notifications are unavailable.", blocked:"Shown in AiMate. Browser permission is blocked.",
    requested:"Shown in AiMate. Browser notification requested.", failed:"Shown in AiMate. Browser notification failed."
  };

  function edit(task) {
    currentTask = task;
    currentSchedule = schedules.get(task.id);
    byId("todoReminderTask").textContent = task.title.slice(0, 160);
    byId("todoReminderWall").value = currentSchedule?.wall || "";
    byId("todoReminderZone").value = currentSchedule?.zone || deviceZone;
    byId("todoReminderRepeat").value = currentSchedule?.repeat || "once";
    byId("todoReminderState").textContent = [status(currentSchedule), delivery[currentSchedule?.delivery]].filter(Boolean).join(" ");
    byId("todoReminderPause").hidden = byId("todoReminderDelete").hidden = !currentSchedule;
    byId("todoReminderPause").textContent = currentSchedule?.paused ? "Enable reminder" : "Pause reminder";
    byId("todoReminderAcknowledge").hidden = !currentSchedule?.overdue_at || Boolean(task.completed);
    byId("todoReminderSnooze").hidden = byId("todoReminderAcknowledge").hidden || currentSchedule.paused;
    byId("todoReminderSnoozeDelay").value = "5";
    byId("todoReminderSnoozeCustom").hidden = true;
    byId("todoReminderSnoozeWall").value = "";
    byId("todoReminderError").textContent = "";
    dialog.showModal();
  }

  function control(task, locked) {
    if (!context) return null;
    const schedule = schedules.get(task.id), group = node("span", "");
    group.className = "todo-reminder-control";
    const button = node("button", schedule ? "Reminder" : "Add reminder");
    button.type = "button";
    button.disabled = locked;
    button.onclick = () => edit(task);
    group.append(button);
    if (schedule) {
      const overdue = schedule.overdue_at && !schedule.paused && !task.completed;
      const label = node("span", task.completed || schedule.paused ? "Paused" : schedule.snoozed_until
        ? "Overdue · Snoozed" : overdue ? "Overdue" : schedule.due_at ? "Scheduled" : "Acknowledged");
      label.className = overdue ? "todo-reminder-overdue" : "hint";
      label.title = status(schedule);
      group.append(label);
    }
    return group;
  }

  async function save(method, fields) {
    if (!context || !currentTask) return;
    const state = context, id = currentTask.id;
    const buttons = [...form.querySelectorAll("button"), byId("todoReminderSnoozeApply")];
    buttons.forEach(button => { button.disabled = true; });
    byId("todoReminderError").textContent = "";
    try {
      await state.api(`/api/todos/${encodeURIComponent(id)}/reminder`, {
        method, body:JSON.stringify({revision:currentSchedule?.revision || null, ...fields})
      });
      if (context !== state) return;
      if (method !== "PATCH" || fields.acknowledge || fields.paused || fields.snooze_minutes || fields.snooze_wall) {
        notices.delete(id);
        if (!notices.size) catchUp = false;
        renderAlert();
      }
      dialog.close();
      await refresh();
      if (context === state) { state.render(); void poll(); }
    } catch (error) {
      if (context === state) byId("todoReminderError").textContent = error.message;
    } finally { buttons.forEach(button => { button.disabled = false; }); }
  }

  form.onsubmit = event => {
    event.preventDefault();
    void save("PUT", {wall:byId("todoReminderWall").value, zone:byId("todoReminderZone").value.trim(),
      repeat:byId("todoReminderRepeat").value});
  };
  byId("todoReminderPause").onclick = () => save("PATCH", {paused:!currentSchedule?.paused});
  byId("todoReminderDelete").onclick = () => save("DELETE", {});
  byId("todoReminderAcknowledge").onclick = () => save("PATCH", {acknowledge:true});
  byId("todoReminderSnoozeDelay").onchange = event => {
    byId("todoReminderSnoozeCustom").hidden = event.target.value !== "custom";
  };
  byId("todoReminderSnoozeApply").onclick = () => {
    const delay = byId("todoReminderSnoozeDelay").value;
    const wall = byId("todoReminderSnoozeWall").value;
    if (delay === "custom" && !wall) {
      byId("todoReminderError").textContent = "Choose a custom snooze date and time.";
      byId("todoReminderSnoozeWall").focus();
      return;
    }
    void save("PATCH", delay === "custom" ? {snooze_wall:wall} : {snooze_minutes:Number(delay)});
  };

  function reset() {
    if (context) clearInterval(context.timer);
    context = currentTask = currentSchedule = lastPoll = null;
    schedules.clear();
    snapshot = "";
    notices.clear();
    catchUp = false;
    if (dialog.open) dialog.close();
    renderAlert();
    renderPreference();
  }

  function configure(workspace, api, openTask, render) {
    if (!workspace) { reset(); return; }
    const key = `aimate-todo-browser-reminders:${workspace}`;
    if (context?.preferenceKey === key) return;
    reset();
    context = {preferenceKey:key, api, openTask, render, timer:setInterval(poll, interval)};
    renderPreference();
    void poll();
  }
  function syncTasks(tasks) {
    if (!context) return;
    if (notices.size) {
      const active = new Set(tasks.filter(task => !task.completed).map(task => task.id));
      for (const id of notices.keys()) if (!active.has(id)) notices.delete(id);
      if (!notices.size) catchUp = false;
      renderAlert();
    }
    void poll();
  }
  document.addEventListener("visibilitychange", () => {
    if (document.hidden) return;
    if (lastPoll && Date.now() - lastPoll * 1_000 > interval * 2) lastPoll = null;
    void poll();
  });
  window.addEventListener("online", () => { lastPoll = null; void poll(); });
  window.AiMateTodoReminders = {configure, reset, refresh, control, placeAlert, syncTasks};
})();
