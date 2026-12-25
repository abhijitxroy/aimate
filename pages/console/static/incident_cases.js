/* Manual, workspace-scoped historical incident records. */
(() => {
  const path = "/api/incident-cases";
  const fields = [
    ["title", "Title", 160, true], ["signature", "Failure signature", 240, true],
    ["symptom", "Symptom", 1200, true], ["conditions", "Conditions", 1200],
    ["environment", "Environment", 600], ["affected_versions", "Affected versions", 600],
    ["diagnosis", "Diagnosis", 1600], ["resolution", "Resolution", 1600],
    ["outcome", "Observed outcome", 1600], ["reviewer", "Reviewer", 160],
  ];
  const launcher = document.createElement("button");
  launcher.type = "button";
  launcher.className = "utility-tool";
  launcher.hidden = true;
  launcher.innerHTML = `<span class="utility-mark" aria-hidden="true">≡</span>
    <span class="utility-copy"><strong>Case library</strong><small>Save and review historical incidents.</small></span>
    <span class="utility-arrow" aria-hidden="true">›</span>`;
  const dialog = document.createElement("dialog");
  dialog.setAttribute("aria-labelledby", "caseLibraryTitle");
  const fieldMarkup = ([name, label, size, required]) => `<label>${label}${
    size > 240 ? `<textarea name="${name}" maxlength="${size}" rows="2"${required ? " required" : ""}></textarea>`
      : `<input name="${name}" maxlength="${size}"${required ? " required" : ""}>`}</label>`;
  dialog.innerHTML = `
    <div class="dialog-head"><h2 id="caseLibraryTitle">Case library</h2><button class="close" type="button" aria-label="Close Case library">×</button></div>
    <p class="hint">Private and candidate cases stay in your workspace. Saved evidence is historical and requires a current check before confirming recurrence.</p>
    <div class="grid"><label>Saved cases<select name="cases"></select></label>
      <div><button type="button" data-case="new">New case</button> <button type="button" data-case="more" hidden>Load more cases</button></div>
    </div>
    <p role="status" class="hint"></p>
    <label data-case="revisions" hidden>Revision history<select name="revisions"></select></label>
    <button type="button" data-case="more-history" hidden>Load older revisions</button>
    <form>
      <fieldset>
        <legend data-case="legend">New case</legend>
        <label>Visibility<select name="visibility"><option value="private">Private</option><option value="candidate">Candidate</option></select></label>
        <div class="grid">${fields.slice(0, 2).map(fieldMarkup).join("")}</div>
        ${fieldMarkup(fields[2])}
        <details data-case="details"><summary>Conditions, diagnosis and outcome</summary>
          <div class="grid">${fields.slice(3).map(fieldMarkup).join("")}</div></details>
        <details data-case="sources"><summary>Historical evidence</summary>
          <div data-case="references"></div><button type="button" data-case="add-reference">Add evidence reference</button></details>
        <label data-case="note" hidden>Revision note<input name="note" maxlength="400"></label>
        <button type="submit">Save case</button>
      </fieldset>
    </form>
    <details data-case="retirement" hidden><summary>Retire case</summary>
      <form><label>Retirement reason<input name="reason" maxlength="400" required></label>
        <button type="submit">Confirm retirement</button></form></details>`;
  document.body.append(dialog);
  const get = selector => dialog.querySelector(selector);
  const part = name => get(`[data-case="${name}"]`);
  const form = get("form");
  const choices = get('[name="cases"]');
  const revisions = get('[name="revisions"]');
  const status = get('[role="status"]');
  const retirement = part("retirement");
  let api, request, next, older, current;
  const history = new Map();

  function sourceRow(reference = {}) {
    const row = document.createElement("div");
    row.className = "grid";
    row.innerHTML = `<label>Evidence locator<input name="locator" maxlength="1200" required></label>
      <label>Source version<input name="version" maxlength="240" required></label>
      <button type="button">Remove reference</button>`;
    row.querySelector('[name="locator"]').value = reference.locator || "";
    row.querySelector('[name="version"]').value = reference.version || "";
    row.querySelector("button").onclick = () => {
      row.remove();
      part("add-reference").disabled = false;
    };
    part("references").append(row);
    part("add-reference").disabled = part("references").childElementCount >= 12;
  }

  function show(record) {
    form.reset();
    part("references").replaceChildren();
    part("add-reference").disabled = false;
    const past = Boolean(record && record.revision !== current?.revision);
    form.elements.visibility.value = record?.visibility || "private";
    for (const [name] of fields) form.elements[name].value = record?.content[name] || "";
    for (const reference of record?.content.evidence || []) sourceRow(reference);
    form.elements.note.value = past || record?.status === "retired" ? record.note : "";
    form.elements.note.required = Boolean(record);
    part("note").hidden = !record;
    part("legend").textContent = record ? `Revision ${record.revision} · ${record.status}` : "New case";
    form.querySelector("fieldset").disabled = past || record?.status === "retired";
    retirement.hidden = !record || past || record.status === "retired";
    retirement.open = false;
    retirement.querySelector("form").reset();
  }

  function addHistory(records) {
    for (const record of records) {
      history.set(record.revision, record);
      revisions.add(new Option(`Revision ${record.revision} · ${record.status}`, record.revision));
    }
  }

  function newCase() {
    current = null;
    history.clear();
    revisions.replaceChildren();
    choices.value = "";
    part("revisions").hidden = true;
    part("more-history").hidden = true;
    show(null);
  }

  async function loadCases(signal, append = false) {
    const result = await api(path + (append ? `?after=${next}` : ""), {signal});
    if (signal.aborted) return;
    const selected = choices.value;
    if (!append) choices.replaceChildren(new Option("Choose a case", ""));
    for (const record of result.cases) {
      choices.add(new Option(`${record.content.title} · ${record.visibility} · ${record.status}`, record.case_id));
    }
    if ([...choices.options].some(option => option.value === selected)) choices.value = selected;
    next = result.next;
    part("more").hidden = !next;
  }

  async function openCase(id, signal) {
    const result = await api(`${path}/${id}`, {signal});
    if (signal.aborted) return;
    current = result.current;
    history.clear();
    revisions.replaceChildren();
    addHistory(result.history);
    older = result.next;
    part("more-history").hidden = !older;
    part("revisions").hidden = false;
    show(current);
  }

  async function run(operation) {
    if (!request || dialog.hasAttribute("aria-busy")) return;
    const {signal} = request;
    dialog.setAttribute("aria-busy", "true");
    status.textContent = "";
    try { await operation(signal); }
    catch (error) { if (!signal.aborted) status.textContent = error.message; }
    finally { if (!signal.aborted) dialog.removeAttribute("aria-busy"); }
  }

  launcher.onclick = () => {
    if (!api) return;
    launcher.closest("dialog")?.close();
    request = new AbortController();
    newCase();
    dialog.showModal();
    run(loadCases);
  };
  get(".close").onclick = () => dialog.close();
  dialog.addEventListener("close", () => {
    request?.abort();
    request = null;
    dialog.removeAttribute("aria-busy");
    choices.replaceChildren();
    newCase();
  });
  part("new").onclick = () => { if (!dialog.hasAttribute("aria-busy")) newCase(); };
  part("more").onclick = () => run(signal => loadCases(signal, true));
  choices.onchange = () => {
    if (dialog.hasAttribute("aria-busy")) {
      choices.value = current?.case_id || "";
      return;
    }
    if (!choices.value) newCase();
    else run(async signal => {
      try { await openCase(choices.value, signal); }
      catch (error) {
        if (!signal.aborted) choices.value = current?.case_id || "";
        throw error;
      }
    });
  };
  revisions.onchange = () => show(history.get(Number(revisions.value)));
  part("more-history").onclick = () => run(async signal => {
    const result = await api(`${path}/${current.case_id}?before=${older}`, {signal});
    if (signal.aborted) return;
    addHistory(result.history);
    older = result.next;
    part("more-history").hidden = !older;
  });
  part("add-reference").onclick = () => sourceRow();
  form.onsubmit = event => {
    event.preventDefault();
    run(async signal => {
      const content = Object.fromEntries(fields.map(([name]) => [name, form.elements[name].value]));
      content.evidence = [...part("references").children].map(row => ({
        locator: row.querySelector('[name="locator"]').value, version: row.querySelector('[name="version"]').value,
      }));
      const body = {content, visibility: form.elements.visibility.value};
      if (current) Object.assign(body, {revision: current.revision, note: form.elements.note.value});
      const saved = await api(current ? `${path}/${current.case_id}` : path,
        {method: current ? "PUT" : "POST", body: JSON.stringify(body), signal});
      await loadCases(signal);
      if (signal.aborted) return;
      if (![...choices.options].some(option => option.value === saved.case_id)) {
        choices.add(new Option(`${saved.content.title} · ${saved.visibility} · ${saved.status}`, saved.case_id));
      }
      choices.value = saved.case_id;
      await openCase(saved.case_id, signal);
      if (!signal.aborted) status.textContent = "Case saved.";
    });
  };
  retirement.querySelector("form").onsubmit = event => {
    event.preventDefault();
    run(async signal => {
      const id = current.case_id;
      await api(`${path}/${id}/retire`, {method: "POST", signal, body: JSON.stringify({
        revision: current.revision, note: event.target.elements.reason.value,
      })});
      await openCase(id, signal);
      if (!signal.aborted) {
        choices.selectedOptions[0].textContent = `${current.content.title} · ${current.visibility} · retired`;
        status.textContent = "Case retired. Its history is still available.";
      }
    });
  };
  window.AiMateIncidentCases = {
    launcher,
    configure(enabled, fetchApi) {
      api = enabled && window.AiMateFeatures?.incidentCases !== false ? fetchApi : null;
      launcher.hidden = !api;
      if (!api && dialog.open) dialog.close();
    },
  };
})();
