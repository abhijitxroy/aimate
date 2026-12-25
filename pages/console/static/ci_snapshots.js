/* User-selected CI inventories stay in the signed-in workspace. */
(() => {
  const path = "/api/ci-snapshots";
  const launcher = document.createElement("button");
  launcher.type = "button";
  launcher.className = "utility-tool";
  launcher.hidden = true;
  launcher.innerHTML = `<span class="utility-mark" aria-hidden="true">≡</span>
    <span class="utility-copy"><strong>CI Snapshots</strong><small>Import and compare saved build inventories.</small></span>
    <span class="utility-arrow" aria-hidden="true">›</span>`;

  const dialog = document.createElement("dialog");
  dialog.setAttribute("aria-labelledby", "ciSnapshotsTitle");
  dialog.innerHTML = `
    <div class="dialog-head"><h2 id="ciSnapshotsTitle">CI Snapshots</h2><button class="close" type="button" aria-label="Close CI Snapshots">×</button></div>
    <p class="hint">Saved in your encrypted workspace until you delete them.</p>
    <form>
      <label>Snapshot file<input name="snapshot" type="file" accept=".json,application/json" required></label>
      <button type="submit">Import snapshot</button>
    </form>
    <div class="grid">
      <label>Baseline<select name="baseline"></select></label>
      <label>Candidate<select name="candidate"></select></label>
    </div>
    <div class="action-row">
      <button type="button" data-ci-action="compare">Compare</button>
      <button type="button" data-ci-action="remove">Delete baseline…</button>
      <button type="button" data-ci-action="more" hidden>Load more snapshots</button>
    </div>
    <div data-ci-confirm hidden>
      <p></p>
      <button type="button" data-ci-action="cancel">Cancel</button>
      <button type="button" data-ci-action="delete">Delete snapshot</button>
    </div>
    <p class="hint" role="status"></p>
    <section aria-label="Comparison results"></section>`;
  document.body.append(dialog);
  const get = selector => dialog.querySelector(selector);
  const button = action => get(`[data-ci-action="${action}"]`);
  const baseline = get('[name="baseline"]');
  const candidate = get('[name="candidate"]');
  const form = get("form");
  const file = form.elements.snapshot;
  const output = get("section");
  const status = get('[role="status"]');
  const confirm = get("[data-ci-confirm]");
  let api, requests, next, pendingDelete;

  function updateControls() {
    button("compare").disabled = !baseline.value || !candidate.value || baseline.value === candidate.value;
    button("remove").disabled = !baseline.value;
  }

  function selectionChanged() {
    updateControls();
    output.replaceChildren();
    confirm.hidden = true;
  }

  async function load(append = false) {
    const {snapshots, next: cursor} = await api(path + (append ? `?before=${next}` : ""), {signal: requests.signal});
    for (const select of [baseline, candidate]) {
      const selected = select.value;
      if (!append) select.replaceChildren(new Option("Choose a snapshot", ""));
      for (const row of snapshots) {
        select.add(new Option(`${row.name} · ${row.start.slice(0, 10)} to ${row.end.slice(0, 10)} · ${
          row.complete ? "complete" : "partial"} · ${row.digest.slice(0, 8)}`, row.digest));
      }
      select.value = [...select.options].some(option => option.value === selected) ? selected : "";
    }
    next = cursor;
    button("more").hidden = !cursor;
    selectionChanged();
    if (!baseline.options[1]) status.textContent = "Import a CI inventory snapshot to get started.";
  }

  function add(parent, tag, text) {
    const item = document.createElement(tag);
    item.textContent = text;
    parent.append(item);
    return item;
  }

  function details(title, items, describe) {
    if (!items.length) return;
    const box = document.createElement("details");
    add(box, "summary", `${title} (${items.length})`);
    const list = document.createElement("ul");
    const more = add(box, "button", "Show more");
    more.type = "button";
    box.insertBefore(list, more);
    let offset = 0;
    function show() {
      for (const item of items.slice(offset, offset + 50)) add(list, "li", describe(item));
      offset += 50;
      more.hidden = offset >= items.length;
    }
    box.addEventListener("toggle", () => { if (box.open && !offset) show(); });
    more.addEventListener("click", show);
    output.append(box);
  }

  const category = value => value.replaceAll("_", " ");
  function render(result) {
    output.replaceChildren();
    add(output, "h3", "Comparison");
    add(output, "p", `${result.shared_builds} shared builds. ${
      result.population_count_delta ? "Both imported inventories declare complete coverage." :
        "Population totals are unavailable because at least one inventory is partial."}`);
    for (const side of ["baseline", "candidate"]) {
      const snapshot = result[side];
      details(`${side === "baseline" ? "Baseline" : "Candidate"} source versions`,
        Object.entries(snapshot.sources), ([source, version]) => `${source} · ${version}`);
    }
    details("Population count changes", Object.entries(result.population_count_delta ?? {}),
      ([key, count]) => `${category(key)} · ${count > 0 ? "+" : ""}${count}`);
    details("Changed outcomes", result.category_changes, change => {
      const cite = row => Object.entries(row.evidence).map(([field, sources]) => `${field}: ${sources.join(", ")}`).join("; ");
      return `${change.build} · ${category(change.baseline.category)} → ${category(change.candidate.category)}` +
        ` · Baseline sources: ${cite(change.baseline) || "none"} · Candidate sources: ${cite(change.candidate) || "none"}`;
    });
    details("Only in baseline", result.enumerated_only_in_baseline, value => value);
    details("Only in candidate", result.enumerated_only_in_candidate, value => value);
  }

  async function run(control, operation) {
    const current = requests;
    if (!current || dialog.hasAttribute("aria-busy")) return;
    dialog.setAttribute("aria-busy", "true");
    control.disabled = true;
    status.textContent = "";
    try {
      await operation(current.signal);
    } catch (error) {
      if (!current.signal.aborted) status.textContent = error.message;
    } finally {
      if (current === requests) {
        control.disabled = false;
        updateControls();
        dialog.removeAttribute("aria-busy");
      }
    }
  }

  launcher.addEventListener("click", () => {
    if (!api) return;
    launcher.closest("dialog")?.close();
    requests = new AbortController();
    dialog.showModal();
    run(button("more"), () => load());
  });
  get(".close").addEventListener("click", () => dialog.close());
  dialog.addEventListener("close", () => {
    requests?.abort();
    requests = null;
    dialog.removeAttribute("aria-busy");
    form.reset();
    for (const select of [baseline, candidate]) select.replaceChildren();
    for (const action of ["more", "cancel", "delete"]) button(action).disabled = false;
    form.querySelector("button").disabled = false;
    selectionChanged();
  });
  for (const select of [baseline, candidate]) select.addEventListener("change", selectionChanged);
  form.addEventListener("submit", event => {
    event.preventDefault();
    const selected = file.files[0];
    if (!selected) return;
    run(form.querySelector("button"), async signal => {
      if (selected.size > 2 * 1024 * 1024) throw new Error("Choose a JSON snapshot of 2 MiB or less.");
      const result = await api(path, {method: "POST",
        headers: {"X-Snapshot-Name": encodeURIComponent(selected.name)}, body: selected, signal});
      await load();
      file.value = "";
      status.textContent = result.created ? "Snapshot saved." : "This snapshot is already saved.";
    });
  });
  button("more").addEventListener("click", () => run(button("more"), () => load(true)));
  button("compare").addEventListener("click", () => run(button("compare"), async signal => {
    const left = baseline.value, right = candidate.value;
    const result = await api(`${path}/compare?baseline=${left}&candidate=${right}`, {signal});
    if (baseline.value === left && candidate.value === right) render(result);
  }));
  button("remove").addEventListener("click", () => {
    pendingDelete = baseline.value;
    confirm.querySelector("p").textContent = `Delete the saved snapshot ${baseline.selectedOptions[0].textContent}?`;
    confirm.hidden = false;
    button("cancel").focus();
  });
  button("cancel").addEventListener("click", () => {
    confirm.hidden = true;
    button("remove").focus();
  });
  button("delete").addEventListener("click", () => run(button("delete"), async signal => {
    await api(`${path}/${pendingDelete}`, {method: "DELETE", signal});
    await load();
    status.textContent = "Snapshot deleted.";
  }));
  selectionChanged();
  window.AiMateCiSnapshots = {
    launcher,
    configure(enabled, fetchApi) {
      api = enabled && window.AiMateFeatures?.ciSnapshots !== false ? fetchApi : null;
      launcher.hidden = !api;
      if (!api && dialog.open) dialog.close();
    },
  };
})();
