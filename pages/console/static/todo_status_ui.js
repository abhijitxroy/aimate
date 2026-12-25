/* Structured To-do details travel with existing task records and exports. */
(() => {
  "use strict";
  if (window.AiMateFeatures?.todoStatus === false) return;
  const dialog = document.getElementById("todoDialog");
  const form = document.getElementById("todoForm");
  const list = document.getElementById("todoList");
  const toolbar = document.getElementById("todoToolbar");
  const count = document.getElementById("todoCount");
  const labels = {pending:"Pending", progress:"In progress", validation:"Needs verification", blocked:"Blocked", completed:"Completed"};
  const footer = /\n\n\[To-do status\] (pending|progress|validation|blocked|completed)(?: ([0-9]{1,2})%)?(?:\n([\s\S]*))?$/;

  function read(task) {
    const match = task.title.match(footer);
    const status = task.completed ? "completed" : match?.[1] && match[1] !== "completed" ? match[1] : "pending";
    const percent = task.completed ? "100" : match?.[2] || "";
    return {title: match ? task.title.slice(0, match.index) : task.title, status, percent, remark: match?.[3] || ""};
  }
  function write(title, status, remark, percent = "") {
    const text = title.trim(), note = remark.trim();
    const completed = status === "completed";
    const progress = !completed && percent !== "" ? ` ${Number(percent)}%` : "";
    const suffix = note || progress || (status !== "pending" && !completed)
      ? `\n\n[To-do status] ${status}${progress}\n${note}`.trimEnd() : "";
    return {title: text ? text + suffix : "", completed};
  }
  function select(label, all) {
    const node = document.createElement("select");
    node.setAttribute("aria-label", label);
    if (all) node.add(new Option("All statuses", ""));
    for (const [value, text] of Object.entries(labels)) node.add(new Option(text, value));
    return node;
  }

  const status = select("Completion status", false);
  const filter = select("Filter completion status", true);
  const percent = document.createElement("input");
  percent.type = "number";
  percent.min = "0";
  percent.max = "99";
  percent.placeholder = "%";
  percent.setAttribute("aria-label", "Completion percentage");
  const remark = document.createElement("textarea");
  remark.rows = 2;
  remark.maxLength = 650;
  remark.placeholder = "What remains, what is blocked, or what was verified?";
  remark.setAttribute("aria-label", "Pending reason or completion evidence");
  function updateFields() {
    const completed = status.value === "completed";
    percent.max = completed ? "100" : "99";
    percent.readOnly = completed || status.disabled;
    if (completed) percent.value = "100";
    else if (percent.value === "100") percent.value = "";
    remark.placeholder = completed ? "What was completed or verified?" : "What is this task waiting for?";
  }
  status.onchange = updateFields;
  const fields = document.createElement("div");
  fields.className = "todo-status-fields";
  fields.append(status, percent, remark);
  const advanced = document.createElement("details");
  advanced.className = "todo-advanced-fields";
  const disclosure = document.createElement("summary");
  disclosure.textContent = "Status, progress & notes";
  advanced.append(disclosure, fields);
  fields.addEventListener("invalid", () => { advanced.open = true; }, true);
  form.insertBefore(advanced, document.getElementById("saveTodo"));
  toolbar.insertBefore(filter, count);
  const search = document.createElement("input");
  search.id = "todoSearch";
  search.type = "search";
  search.placeholder = "Find tasks…";
  search.setAttribute("aria-label", "Find tasks");
  toolbar.insertBefore(search, count);
  const header = document.createElement("div");
  header.className = "todo-status-header";
  for (const text of ["Task", "Completion status", "Complete %", "Pending reason / Completion evidence", "Actions"]) {
    const cell = document.createElement("span");
    cell.textContent = text;
    header.append(cell);
  }
  list.before(header);
  dialog.classList.add("todo-status-enabled");
  window.AiMateTodoStatus = Object.freeze({read,
    matches(task) {
      const details = read(task);
      const query = search.value.trim().toLocaleLowerCase();
      return (!filter.value || details.status === filter.value) &&
        (!query || `${details.title} ${details.remark}`.toLocaleLowerCase().includes(query));
    },
    connect: render => { filter.onchange = render; search.oninput = render; },
    reset() {
      advanced.open = false;
      status.value = "pending";
      status.options[4].disabled = true;
      percent.value = remark.value = "";
      status.disabled = remark.readOnly = false;
      updateFields();
    },
    edit(task) {
      advanced.open = true;
      const details = read(task);
      status.options[4].disabled = false;
      status.value = details.status;
      percent.value = details.percent;
      remark.value = details.remark;
      updateFields();
    },
    lock(locked) { status.disabled = remark.readOnly = locked; updateFields(); },
    payload: title => write(title, status.value, remark.value, percent.value),
    summary: (completed, total) => total ? ` · ${(100 * completed / total).toFixed(1)}% complete` : "",
    checkbox(task, checked) {
      const details = read(task);
      if (details.title === task.title) return {completed: checked};
      return write(details.title, checked ? "completed" : "pending", details.remark);
    },
    cells(task) {
      const details = read(task);
      const badge = document.createElement("span");
      badge.className = "todo-status-badge";
      badge.dataset.status = details.status;
      badge.textContent = labels[details.status];
      const progress = document.createElement("span");
      progress.className = "todo-status-percent";
      progress.textContent = details.percent === "" ? "—" : `${details.percent}%`;
      if (details.percent !== "") {
        const meter = document.createElement("progress");
        meter.max = 100;
        meter.value = Number(details.percent);
        meter.setAttribute("aria-hidden", "true");
        progress.prepend(meter);
      }
      progress.title = details.percent === "" ? "Completion percentage not measured" : "Completion percentage";
      const note = document.createElement("span");
      note.className = "todo-status-remark";
      note.textContent = details.remark || (task.completed ? "—" : "Reason not recorded");
      note.title = task.completed ? "Completion evidence" : "Pending reason";
      return [badge, progress, note];
    }
  });
})();
