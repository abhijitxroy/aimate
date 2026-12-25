(() => {
  if (window.AiMateFeatures?.githubRepoPills === false) return;
  const field = document.querySelector('textarea[name="github.repos"]');
  if (!field) return;
  const form = field.form;
  const original = field.closest("label");
  const block = element("section", "github-repo-pills");
  const heading = element("div", "github-repo-heading");
  const title = element("h3", "", "Repositories");
  title.id = "githubRepoHeading";
  block.setAttribute("aria-labelledby", title.id);
  const list = element("ul", "github-repo-list");
  const editor = element("div", "github-repo-editor");
  const input = element("input");
  input.placeholder = "owner/repository or GitHub link";
  input.setAttribute("aria-label", "Repository name or link");
  const status = element("p", "hint github-repo-message");
  status.setAttribute("role", "status");
  let editing = null, report = {}, checking = null;
  const icons = {
    edit: '<path d="m14 6 4 4M4 20l4.5-1 12-12a2.8 2.8 0 0 0-4-4l-12 12L4 20Z"/>',
    remove: '<path d="M4 7h16M9 7V4h6v3m3 0-1 13H7L6 7m4 4v5m4-5v5"/>',
    connect: '<path d="M10 13a4 4 0 0 0 6 .5l3.5-3.5a4 4 0 0 0-5.7-5.7l-2 2m2.2 4.7a4 4 0 0 0-6-.5L4.5 14a4 4 0 1 0 5.7 5.7l2-2"/>'
  };

  function action(text, handler, icon) {
    const button = element("button", "", text);
    button.type = "button";
    button.addEventListener("click", handler);
    if (icon) {
      button.title = text;
      button.setAttribute("aria-label", text);
      button.innerHTML = `<svg aria-hidden="true" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round">${icons[icon]}</svg>`;
    }
    return button;
  }
  const add = action("Add repository", () => openEditor());
  const save = action("Save changes", () => runConnectionCheck("github", {check: false}));
  const apply = action("Add", commit);
  const cancel = action("Cancel", () => closeEditor());
  heading.append(title, add, save);
  editor.append(input, apply, cancel);
  editor.hidden = true;
  block.append(heading, list, editor, status);
  original.after(block);
  original.hidden = true;

  function entries() {
    return field.value.split(/\r?\n/).map(value => value.trim()).filter(Boolean);
  }
  function canonical(value) {
    if (value.startsWith("https://github.com/")) {
      const parts = new URL(value).pathname.split("/").filter(Boolean);
      if (parts.length >= 2) return parts.slice(0, 2).join("/").replace(/\.git$/, "");
    }
    if (!value.includes("/")) {
      const base = form.elements["github.url"].value.trim();
      const owner = base.match(/^https:\/\/github\.com\/([\w.-]+)(?:\/|$)/)?.[1];
      if (owner) return `${owner}/${value}`;
    }
    return value;
  }
  function change(values) {
    field.value = values.join("\n");
    field.dispatchEvent(new Event("change", {bubbles: true}));
  }
  function openEditor(repo = null) {
    editing = repo;
    status.textContent = "";
    input.value = repo || "";
    apply.textContent = repo ? "Apply" : "Add";
    editor.hidden = false;
    input.focus();
    input.select();
  }
  function closeEditor(restoreFocus = true) {
    editor.hidden = true;
    editing = null;
    input.value = "";
    status.textContent = "";
    if (restoreFocus) add.focus();
  }
  function commit() {
    const repo = canonical(input.value.trim());
    const valid = /^[A-Za-z0-9_.-]+\/[A-Za-z0-9_.-]+$/.test(repo) &&
      !repo.split("/").some(part => part === "." || part === "..");
    const values = entries();
    if (!valid) status.textContent = "Enter owner/repository or a GitHub repository link.";
    else if (values.some(entry => entry !== editing && entry.toLowerCase() === repo.toLowerCase())) {
      status.textContent = "This repository is already listed.";
    } else if (!editing && values.length >= 20) {
      status.textContent = "You can add up to 20 repositories.";
    } else {
      change(editing ? values.map(entry => entry === editing ? repo : entry) : [...values, repo]);
      closeEditor();
    }
  }
  input.addEventListener("keydown", event => {
    if (event.key === "Enter") { event.preventDefault(); commit(); }
    if (event.key === "Escape") { event.preventDefault(); event.stopPropagation(); closeEditor(); }
  });
  for (const type of ["input", "change"]) editor.addEventListener(type, event => event.stopPropagation());
  document.querySelector("#settingsDialog").addEventListener("close", () => closeEditor(false));

  async function connect(repo) {
    checking = repo;
    render();
    await runConnectionCheck("github", {target: canonical(repo)});
    checking = null;
    render();
    [...list.querySelectorAll("button")].find(button => button.title === `Connect ${repo}`)?.focus();
  }
  function render(nextReport = report) {
    report = nextReport;
    const canEdit = !field.disabled && !checkingConnection && !checking;
    const values = entries();
    add.disabled = !canEdit;
    save.hidden = !dirtyConnections.has("github");
    save.disabled = !canEdit;
    input.disabled = apply.disabled = !canEdit;
    const targets = new Map((report.targets || []).map(target => [target.target, target]));
    list.replaceChildren();
    if (!values.length) list.append(element("li", "hint", "No repositories added"));
    for (const repo of values) {
      const target = targets.get(canonical(repo));
      const connected = target?.ok || target?.status === "partial";
      const pill = element("li", "github-repo-pill source-chip");
      pill.dataset.state = checking === repo ? "checking" : connected ? "connected" : "disconnected";
      const details = checking === repo ? "Checking access" : connected ?
        (target.ok ? "Connected" : "Connected with limited access") : target ? "Connection failed" : "Not verified";
      const name = element("span", "github-repo-name", repo);
      name.title = `${repo} — ${details}${target ? ` · ${target.message}` : ""}`;
      name.setAttribute("aria-label", `${repo}, ${details}`);
      const actions = [action(`Edit ${repo}`, () => openEditor(repo), "edit"),
        action(`Delete ${repo}`, () => { change(entries().filter(entry => entry !== repo)); closeEditor(); }, "remove"),
        action(`Connect ${repo}`, () => connect(repo), "connect")];
      for (const button of actions) button.disabled = !canEdit;
      const dot = element("i", "connection-dot");
      dot.setAttribute("aria-hidden", "true");
      pill.append(dot, name, ...actions);
      list.append(pill);
    }
  }
  window.AiMateGithubRepos = Object.freeze({render});
})();
