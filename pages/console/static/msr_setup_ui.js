/* Save the inputs and presentation for future monthly report drafts. */
window.AiMateMsrSetup = (() => {
  const path = "/api/settings/msr-setup";
  const launcher = document.createElement("button");
  launcher.type = "button";
  launcher.className = "utility-action";
  launcher.textContent = "MSR setup";
  launcher.hidden = true;
  const dialog = document.createElement("dialog");
  dialog.id = "msrSetupDialog";
  dialog.setAttribute("aria-labelledby", "msrSetupTitle");
  dialog.innerHTML = `
    <div class="dialog-head">
      <h2 id="msrSetupTitle">Monthly status report setup</h2>
      <button class="close" type="button" aria-label="Close MSR setup">×</button>
    </div>
    <form>
      <label>Report type
        <select name="mode"><option value="individual">Individual</option><option value="team">Team</option></select>
      </label>
      <label>Report scope
        <input name="scope" maxlength="500" required placeholder="Person or team and the work covered">
      </label>
      <fieldset hidden>
        <legend>Team inputs</legend>
        <label>Team members
          <textarea name="members" rows="3" placeholder="One member per line"></textarea>
        </label>
        <label>Shared contributions
          <textarea name="shared_contributions" rows="2" maxlength="1000" placeholder="How should joint work be grouped?"></textarea>
        </label>
      </fieldset>
      <label>Work areas
        <textarea name="work_areas" rows="3" placeholder="One project or work area per line"></textarea>
      </label>
      <fieldset>
        <legend>Previous MSR reference</legend>
        <label>PDF or screenshot
          <input name="reference" type="file" accept=".pdf,.png,.jpg,.jpeg,.webp,.gif">
        </label>
        <p class="hint">Analyze with your configured AI to suggest headings, layout and style. This sends the reference to the model and may incur usage. Only guidance you approve and save is reused.</p>
        <button type="button" data-reference-analyze disabled>Analyze with AI</button>
        <div class="msr-reference-review" hidden>
          <label>Review extracted guidance
            <textarea name="guidance" rows="7" maxlength="5000"></textarea>
          </label>
          <p class="hint">Keep formatting instructions only. Remove any names, Jira details, figures, or past work added while editing.</p>
          <div class="msr-setup-footer">
            <button type="button" data-reference-discard>Discard guidance</button>
            <button type="button" data-reference-approve>Approve and use guidance</button>
          </div>
        </div>
      </fieldset>
      <label>Report template
        <textarea name="template" rows="7" maxlength="5000" required></textarea>
      </label>
      <p class="hint">Save headings and formatting guidance for future drafts. Enter reporting dates and current work separately when drafting.</p>
      <fieldset data-msr-calendar hidden>
        <legend>Working calendar</legend>
        <label>Reporting time zone
          <input name="time_zone" maxlength="100" placeholder="Asia/Kolkata">
        </label>
        <div class="msr-weekdays" role="group" aria-label="Working weekdays">
          ${["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"].map((day, index) =>
            `<label><input type="checkbox" name="weekday" value="${index}"> ${day}</label>`).join("")}
        </div>
        <label>End-of-working-day cutoff <input name="end_of_day" type="time"></label>
        <label>Holiday dates (optional)
          <textarea name="holidays" rows="2" placeholder="One YYYY-MM-DD date per line"></textarea>
        </label>
        <label class="msr-calendar-confirm"><input type="checkbox" name="confirm_calendar"> Confirm this working calendar</label>
        <p class="hint" data-calendar-cutoff></p>
      </fieldset>
      <div class="msr-setup-footer">
        <span role="status"></span><button type="submit" disabled>Save setup</button>
      </div>
    </form>`;
  document.body.append(dialog);
  const form = dialog.querySelector("form");
  const fields = form.elements;
  const team = form.querySelector("fieldset");
  const save = form.querySelector('[type="submit"]');
  const status = form.querySelector('[role="status"]');
  const review = form.querySelector(".msr-reference-review");
  const analyze = form.querySelector("[data-reference-analyze]");
  const approve = form.querySelector("[data-reference-approve]");
  const calendarFields = form.querySelector("[data-msr-calendar]");
  const calendarCutoff = form.querySelector("[data-calendar-cutoff]");
  const weekdays = [...calendarFields.querySelectorAll('[name="weekday"]')];
  const defaults = "## Summary\n\n## Work areas and Jira activity\n\n## Plans and upcoming work\n\n## Quick Summary";
  let api, revision, documentBytes, upload, generation = 0, datesEnabled;

  function mode() {
    team.hidden = fields.mode.value !== "team";
    fields.members.required = !team.hidden;
  }
  fields.mode.addEventListener("change", mode);
  dialog.querySelector(".close").addEventListener("click", () => dialog.close());
  dialog.addEventListener("close", () => {
    upload?.abort();
    upload = null;
    fields.reference.value = "";
    fields.guidance.value = "";
  });
  function calendarValue() {
    return {time_zone: fields.time_zone.value.trim(),
      weekdays: weekdays.filter(input => input.checked).map(input => Number(input.value)),
      end_of_day: fields.end_of_day.value,
      holidays: fields.holidays.value.split(/\r?\n/).map(line => line.trim()).filter(Boolean)};
  }
  let originalCalendar;
  calendarFields.addEventListener("input", event => {
    if (event.target === fields.confirm_calendar) return;
    fields.confirm_calendar.checked = false;
    calendarCutoff.textContent = "Calendar edits take effect after confirmation and save.";
  });
  async function showCutoff(request) {
    if (!datesEnabled) return;
    try {
      const data = await api(`${path}/dates`);
      if (generation !== request || !dialog.open || JSON.stringify(calendarValue()) !== originalCalendar) return;
      calendarCutoff.textContent = data.calendar_required ? "Confirm a working calendar to calculate reporting dates."
        : data.effective_cutoff ? `Suggested cutoff for ${data.reporting_month} · ${data.effective_cutoff} (${data.time_zone})`
          : `${data.time_zone} · ${data.warning}`;
    } catch (error) {
      if (generation === request && dialog.open) calendarCutoff.textContent = error.message;
    }
  }
  async function open() {
    if (!api) return;
    launcher.closest("dialog")?.close();
    const request = ++generation;
    form.reset();
    calendarFields.hidden = !datesEnabled;
    calendarCutoff.textContent = "";
    review.hidden = true;
    analyze.disabled = true;
    mode();
    form.inert = true;
    status.textContent = "Loading setup…";
    dialog.showModal();
    try {
      const data = await api(path);
      if (generation !== request || !dialog.open) return;
      const setup = data.setup;
      revision = data.revision;
      fields.mode.value = setup?.mode ?? "individual";
      fields.scope.value = setup?.scope ?? "";
      fields.members.value = setup?.members.join("\n") ?? "";
      fields.work_areas.value = setup?.work_areas.join("\n") ?? "";
      fields.shared_contributions.value = setup?.shared_contributions ?? "";
      fields.template.value = setup?.template ?? defaults;
      const calendar = setup?.calendar;
      fields.time_zone.value = calendar?.time_zone ?? Intl.DateTimeFormat().resolvedOptions().timeZone ?? "";
      fields.end_of_day.value = calendar?.end_of_day ?? "";
      fields.holidays.value = calendar?.holidays.join("\n") ?? "";
      weekdays.forEach(input => { input.checked = calendar?.weekdays.includes(Number(input.value)) ?? false; });
      originalCalendar = JSON.stringify(calendarValue());
      void showCutoff(request);
      mode();
      status.textContent = "";
      form.inert = false;
      save.disabled = false;
    } catch (error) {
      if (generation === request && dialog.open) {
        status.textContent = error.message;
        form.inert = false;
        save.disabled = true;
      }
    }
  }
  launcher.addEventListener("click", open);
  fields.reference.addEventListener("change", () => { analyze.disabled = !fields.reference.files.length; });
  fields.guidance.addEventListener("input", () => { approve.disabled = !fields.guidance.value.trim(); });
  analyze.addEventListener("click", async () => {
    const file = fields.reference.files[0];
    if (!api || !file || upload) return;
    const limit = file.name.toLowerCase().endsWith(".pdf") ? documentBytes : 4 * 1024 * 1024;
    if (file.size > limit) {
      status.textContent = `Use a reference up to ${limit / (1024 * 1024)} MB.`;
      return;
    }
    const request = generation;
    const controller = new AbortController();
    upload = controller;
    fields.reference.value = "";
    analyze.disabled = true;
    review.hidden = true;
    fields.guidance.value = "";
    save.disabled = true;
    status.textContent = "Extracting format guidance…";
    try {
      const url = await fileDataUrl(file, {signal: controller.signal});
      const result = await api(`${path}/reference`, {
        method: "POST", signal: controller.signal,
        body: JSON.stringify({file: {name: file.name, data: url.split(",")[1]}, analyze: true})
      });
      if (request !== generation || !dialog.open) return;
      fields.guidance.value = result.guidance;
      approve.disabled = !fields.guidance.value.trim();
      review.hidden = false;
      status.textContent = "Review and edit the guidance before approving it.";
      fields.guidance.focus();
    } catch (error) {
      if (request === generation && dialog.open) status.textContent = error.message;
    } finally {
      if (upload === controller) upload = null;
      if (request === generation && dialog.open) {
        analyze.disabled = !fields.reference.files.length;
        save.disabled = !review.hidden;
      }
    }
  });
  function discard() {
    fields.guidance.value = "";
    review.hidden = true;
    save.disabled = false;
  }
  form.querySelector("[data-reference-discard]").addEventListener("click", () => {
    discard();
    status.textContent = "Extracted guidance discarded.";
  });
  approve.addEventListener("click", () => {
    if (!fields.guidance.value.trim()) return;
    fields.template.value = fields.guidance.value.trim();
    discard();
    status.textContent = "Guidance added to the template. Save setup to reuse it.";
    fields.template.focus();
  });
  form.addEventListener("submit", async event => {
    event.preventDefault();
    if (save.disabled || !api) return;
    const request = generation;
    save.disabled = true;
    const setup = {
      mode: fields.mode.value, scope: fields.scope.value, template: fields.template.value,
      members: fields.members.value.split(/\r?\n/).map(value => value.trim()).filter(Boolean),
      work_areas: fields.work_areas.value.split(/\r?\n/).map(value => value.trim()).filter(Boolean),
      shared_contributions: fields.shared_contributions.value
    };
    if (datesEnabled) {
      const calendar = calendarValue();
      if (fields.confirm_calendar.checked) setup.calendar = calendar;
      else if (JSON.stringify(calendar) !== originalCalendar) {
        status.textContent = "Confirm your calendar changes before saving.";
        save.disabled = false;
        return;
      }
    }
    try {
      const data = await api(path, {method: "PUT", body: JSON.stringify({revision, setup})});
      if (generation !== request || !dialog.open) return;
      revision = data.revision;
      originalCalendar = JSON.stringify(calendarValue());
      fields.confirm_calendar.checked = false;
      void showCutoff(request);
      status.textContent = "Setup saved for future MSR drafts.";
    } catch (error) {
      if (generation === request && dialog.open) status.textContent = error.message;
    } finally {
      if (generation === request && dialog.open) save.disabled = false;
    }
  });
  const dateDialog = document.createElement("dialog");
  dateDialog.id = "msrDatesDialog";
  dateDialog.setAttribute("aria-labelledby", "msrDatesTitle");
  dateDialog.innerHTML = `
    <div class="dialog-head">
      <h2 id="msrDatesTitle">Confirm monthly report dates</h2>
      <button class="close" type="button" aria-label="Cancel report dates">×</button>
    </div>
    <form>
      <label>Reporting month <input name="month" type="month" required></label>
      <label>As-of date <input name="as_of" type="date" required></label>
      <p class="hint" role="status"></p>
      <fieldset data-msr-jira hidden>
        <legend>Jira sources</legend>
        <div data-edit-jira>
          <label>Required Jira project keys
            <textarea name="projects" rows="2" placeholder="One project key per line"></textarea>
          </label>
          <button type="button" data-discover-jira>Find projects</button>
          <div data-jira-projects></div>
          <label>Additional JQL (optional)
            <textarea name="jira_filter" rows="2" maxlength="2000" placeholder='key IN (PROJ-1, PROJ-2) AND created >= "YYYY-MM-DD"'></textarea>
          </label>
          <p class="hint">The confirmed dates and project scope always apply. Account and status filters can exclude historical activity and are unavailable here.</p>
        </div>
        <button type="button" data-check-jira>Check Jira and preview filters</button>
        <p class="hint" data-jira-status role="status"></p>
        <ul data-jira-results></ul>
        <label data-effective-jira hidden>Effective JQL <textarea readonly rows="3"></textarea></label>
        <label class="msr-calendar-confirm" data-confirm-identity hidden>
          <input type="checkbox" name="accept_identity"> Continue using my verified Jira identity with this connected token
        </label>
        <label class="msr-calendar-confirm" data-confirm-partial hidden>
          <input type="checkbox" name="accept_partial"> Generate a Partial MSR with accessible projects
        </label>
        <button type="button" data-decline-partial hidden>Do not generate</button>
      </fieldset>
      <details data-msr-tasks hidden>
        <summary>Project To-dos for upcoming work (optional)</summary>
        <p class="hint">Only the task titles and planning details you select go into the draft. Reminders stay unchanged.</p>
        <label>Local project <select name="planning_project"><option value="">Choose a project</option></select></label>
        <label>Find open tasks <input name="planning_search" maxlength="120"></label>
        <button type="button" data-load-planning>Find tasks</button>
        <p role="status" data-planning-status></p>
        <div data-planning-choices></div>
        <p data-planning-count></p>
      </details>
      <div class="msr-setup-footer">
        <button type="button" data-open-calendar hidden>Set up working calendar</button>
        <button type="submit" disabled>Confirm dates and generate</button>
      </div>
    </form>`;
  document.body.append(dateDialog);
  const dateForm = dateDialog.querySelector("form");
  const dateStatus = dateForm.querySelector('[role="status"]');
  const confirm = dateForm.querySelector('[type="submit"]');
  const linkCalendar = dateForm.querySelector("[data-open-calendar]");
  const jiraFields = dateForm.querySelector("[data-msr-jira]");
  const editJira = jiraFields.querySelector("[data-edit-jira]");
  const checkJira = jiraFields.querySelector("[data-check-jira]");
  const discoverJira = jiraFields.querySelector("[data-discover-jira]");
  const projectChoices = jiraFields.querySelector("[data-jira-projects]");
  const jiraStatus = jiraFields.querySelector("[data-jira-status]");
  const jiraResults = jiraFields.querySelector("[data-jira-results]");
  const effectiveJql = jiraFields.querySelector("[data-effective-jira]");
  const identityConfirm = jiraFields.querySelector("[data-confirm-identity]");
  const partialConfirm = jiraFields.querySelector("[data-confirm-partial]");
  const declinePartial = jiraFields.querySelector("[data-decline-partial]");
  const dateFields = dateForm.elements;
  const planning = dateForm.querySelector("[data-msr-tasks]");
  const planningChoices = planning.querySelector("[data-planning-choices]");
  const planningStatus = planning.querySelector("[data-planning-status]");
  const planningCount = planning.querySelector("[data-planning-count]");
  const selectedTasks = new Map();
  let planningEnabled, planningRequest = 0, planningLimit = 20;
  function updatePlanningCount() {
    planningCount.textContent = `${selectedTasks.size} selected across projects`;
  }
  function showPlanningChoices(tasks) {
    planningChoices.replaceChildren();
    for (const task of tasks) {
      const entry = document.createElement("div");
      const label = document.createElement("label");
      const choose = document.createElement("input");
      const details = document.createElement("div");
      const kind = document.createElement("select");
      const target = document.createElement("input");
      choose.type = "checkbox";
      label.append(choose, document.createTextNode(task.title));
      target.type = "date";
      target.setAttribute("aria-label", `Target date for ${task.title}`);
      kind.setAttribute("aria-label", `Category for ${task.title}`);
      for (const [value, text] of [["planned", "Planned work"], ["milestone", "Milestone"], ["blocker", "Blocker"]]) {
        kind.add(new Option(text, value));
      }
      const current = selectedTasks.get(task.id);
      choose.checked = Boolean(current);
      details.hidden = !current;
      kind.value = current?.kind || "planned";
      target.value = current?.target_date || "";
      details.append(kind, target);
      if (task.overdue_since || task.reminder_at) {
        const time = document.createElement("p");
        time.className = "hint";
        const label = task.overdue_since ? "Overdue reminder" : "Reminder scheduled";
        time.textContent = `${label} · ${new Date(task.overdue_since || task.reminder_at).toLocaleString()}`;
        details.append(time);
      }
      function selectTask() {
        if (choose.checked && !selectedTasks.has(task.id) && selectedTasks.size >= planningLimit) {
          choose.checked = false;
          planningStatus.textContent = `Select up to ${planningLimit} tasks.`;
        }
        details.hidden = !choose.checked;
        if (choose.checked) {
          selectedTasks.set(task.id, {id:task.id, project:task.project_id, preview:task.preview,
            kind:kind.value, target_date:target.value});
        } else selectedTasks.delete(task.id);
        updatePlanningCount();
      }
      choose.onchange = kind.onchange = target.onchange = selectTask;
      if (current && current.preview !== task.preview) {
        choose.checked = false;
        selectTask();
      }
      entry.append(label, details);
      planningChoices.append(entry);
    }
  }
  async function loadPlanning() {
    const request = ++planningRequest;
    const project = dateFields.planning_project.value;
    planningChoices.replaceChildren();
    if (!project) {
      planningStatus.textContent = "Choose a local project.";
      return;
    }
    planningStatus.textContent = "Loading project To-dos…";
    const query = new URLSearchParams({project, search:dateFields.planning_search.value});
    try {
      const data = await api(`${path}/tasks?${query}`);
      if (request !== planningRequest || !dateDialog.open) return;
      showPlanningChoices(data.tasks);
      planningStatus.textContent = data.more ? "Showing the first 100 tasks. Search to narrow your selection."
        : data.tasks.length ? "" : "No matching open tasks in this project.";
    } catch (error) {
      if (request === planningRequest && dateDialog.open) planningStatus.textContent = error.message;
    }
  }
  planning.querySelector("[data-load-planning]").onclick = loadPlanning;
  dateFields.planning_project.onchange = loadPlanning;
  dateFields.planning_search.onkeydown = event => {
    if (event.key === "Enter") {
      event.preventDefault();
      void loadPlanning();
    }
  };
  planning.ontoggle = async () => {
    if (!planning.open || planning.hidden || !dateDialog.open || dateFields.planning_project.length > 1) return;
    const request = ++planningRequest;
    try {
      const data = await api(`${path}/tasks`);
      if (request !== planningRequest || !dateDialog.open) return;
      planningLimit = data.limit;
      const known = new Map(data.projects.map(item => [item.id, item]));
      for (const project of data.projects) {
        const names = [project.name];
        for (let parent = known.get(project.parent); parent && names.length < 8; parent = known.get(parent.parent)) {
          names.unshift(parent.name);
        }
        dateFields.planning_project.add(new Option(names.join(" / "), project.id));
      }
      if (!data.projects.length) planningStatus.textContent = "No local projects are available.";
    } catch (error) {
      if (request === planningRequest && dateDialog.open) planningStatus.textContent = error.message;
    }
  };
  const reasons = {ready:"Accessible", outside_scope:"Outside your configured Jira scope", browse_denied:"Browse permission denied",
    permission_unverified:"Browse permission could not be verified", search_unverified:"Report search could not be verified",
    token_expired:"Jira token expired"};
  let resolveDates, proposed, dateRequest = 0, jiraEnabled, jiraRequest = 0, jiraReview, regenTarget, discoveryStart;
  function updateConfirm() {
    checkJira.disabled = !proposed && !regenTarget;
    confirm.disabled = (!proposed && !regenTarget) || (jiraEnabled && (!jiraReview?.receipt ||
      (!identityConfirm.hidden && !dateFields.accept_identity.checked) ||
      (!partialConfirm.hidden && !dateFields.accept_partial.checked)));
    confirm.textContent = !partialConfirm.hidden ? "Generate Partial MSR" : regenTarget ? "Regenerate draft"
      : jiraEnabled ? "Confirm filters and generate" : "Confirm dates and generate";
  }
  function resetJira() {
    ++jiraRequest;
    jiraReview = null;
    jiraStatus.textContent = "";
    jiraResults.replaceChildren();
    effectiveJql.hidden = identityConfirm.hidden = partialConfirm.hidden = declinePartial.hidden = true;
    dateFields.accept_identity.checked = dateFields.accept_partial.checked = false;
    updateConfirm();
  }
  function selectedProjects() {
    return dateFields.projects.value.toUpperCase().split(/[\s,]+/).filter(Boolean);
  }
  discoverJira.onclick = async () => {
    const generation = dateRequest;
    discoverJira.disabled = true;
    try {
      const data = await api(`${path}/jira/projects?start_at=${discoveryStart}`);
      if (!dateDialog.open || regenTarget || generation !== dateRequest) return;
      if (!discoveryStart) projectChoices.replaceChildren();
      data.keys.forEach(key => {
        const button = document.createElement("button");
        button.type = "button";
        button.textContent = key;
        button.onclick = () => {
          dateFields.projects.value = [...new Set([...selectedProjects(), key])].join("\n");
          resetJira();
        };
        projectChoices.append(button);
      });
      discoveryStart = data.next_start ?? 0;
      discoverJira.textContent = discoveryStart ? "Find more projects" : "Find projects";
      if (!projectChoices.childElementCount) jiraStatus.textContent = "No Jira projects are visible in this connection.";
    } catch (error) {
      if (dateDialog.open && generation === dateRequest) jiraStatus.textContent = error.message;
    } finally {
      discoverJira.disabled = false;
    }
  };
  checkJira.onclick = async () => {
    resetJira();
    const request = jiraRequest;
    checkJira.disabled = true;
    jiraStatus.textContent = "Checking Jira identity and each required project…";
    const selection = regenTarget ? {regeneration: regenTarget} :
      {...proposed, projects: selectedProjects(), filter: dateFields.jira_filter.value};
    try {
      const result = await api(`${path}/jira/preflight`, {method: "POST", body: JSON.stringify(selection)});
      if (request !== jiraRequest || !dateDialog.open) return;
      jiraReview = {...result, selection};
      result.projects.forEach(row => {
        const line = document.createElement("li");
        line.textContent = `${row.project} · ${reasons[row.status] ?? "Access could not be verified"}`;
        jiraResults.append(line);
      });
      effectiveJql.hidden = !result.effective_jql;
      effectiveJql.querySelector("textarea").value = result.effective_jql ?? "";
      identityConfirm.hidden = !result.identity?.token_mismatch;
      partialConfirm.hidden = declinePartial.hidden = !result.partial;
      jiraStatus.textContent = [
        result.identity && `Verified Jira identity ${result.identity.account}.${result.identity.token_mismatch ? " The connected token belongs to a different Jira account." : ""}`,
        result.warning, result.partial ? "Excluded project activity is unavailable." :
          !result.receipt ? "No required Jira project is accessible." : ""
      ].filter(Boolean).join(" ");
    } catch (error) {
      if (request === jiraRequest && dateDialog.open) jiraStatus.textContent = error.message;
    } finally {
      if (request === jiraRequest && dateDialog.open) updateConfirm();
    }
  };
  dateFields.projects.oninput = dateFields.jira_filter.oninput = resetJira;
  dateFields.accept_identity.onchange = dateFields.accept_partial.onchange = updateConfirm;
  declinePartial.onclick = () => {
    dateFields.accept_partial.checked = false;
    jiraStatus.textContent = "Draft cancelled. The Jira access results are still available below.";
    updateConfirm();
  };
  async function preview(month, asOf) {
    const request = ++dateRequest;
    proposed = null;
    resetJira();
    linkCalendar.hidden = true;
    dateStatus.textContent = "Checking the reporting cutoff…";
    const query = new URLSearchParams();
    if (month) query.set("month", month);
    if (asOf) query.set("as_of", asOf);
    try {
      const result = await api(`${path}/dates?${query}`);
      if (request !== dateRequest || !dateDialog.open) return;
      if (result.calendar_required) {
        linkCalendar.hidden = false;
        dateStatus.textContent = "Confirm your working calendar in MSR setup, then try again.";
        return;
      }
      dateForm.elements.month.value = result.reporting_month;
      dateForm.elements.as_of.value = result.as_of_date ?? "";
      dateStatus.textContent = result.effective_cutoff
        ? `Evidence through ${result.effective_cutoff} (${result.time_zone}). ${result.warning || ""}`.trim()
        : result.warning;
      if (result.as_of_date) {
        const {reporting_month, as_of_date, revision} = result;
        proposed = {reporting_month, as_of_date, revision};
        updateConfirm();
      }
    } catch (error) {
      if (request === dateRequest && dateDialog.open) {
        dateStatus.textContent = error.message;
        linkCalendar.hidden = false;
      }
    }
  }
  dateDialog.querySelector(".close").onclick = () => dateDialog.close();
  linkCalendar.onclick = () => { dateDialog.close(); void open(); };
  function finishDates(selection) {
    ++dateRequest;
    ++jiraRequest;
    ++planningRequest;
    regenTarget = null;
    resolveDates?.(selection);
    resolveDates = null;
  }
  dateDialog.addEventListener("close", () => {
    if (!dateDialog.open) finishDates(null);
  });
  function incompleteDates() {
    ++dateRequest;
    proposed = null;
    resetJira();
    dateStatus.textContent = "Enter a reporting month and as-of date.";
  }
  dateForm.elements.month.oninput = () => {
    dateForm.elements.as_of.value = "";
    if (dateForm.elements.month.value) void preview(dateForm.elements.month.value);
    else incompleteDates();
  };
  dateForm.elements.as_of.oninput = () => {
    const {month, as_of} = dateForm.elements;
    if (month.value && as_of.value) void preview(month.value, as_of.value);
    else incompleteDates();
  };
  dateForm.onsubmit = event => {
    event.preventDefault();
    if (confirm.disabled) return;
    const approval = jiraReview && {receipt: jiraReview.receipt, accept_identity: dateFields.accept_identity.checked,
      accept_partial: dateFields.accept_partial.checked};
    const selection = approval ? {...jiraReview.selection, approval} : proposed;
    finishDates(regenTarget ? approval :
      selectedTasks.size ? {...selection, planning_tasks:[...selectedTasks.values()]} : selection);
    dateDialog.close();
  };
  function needsDates(question, style) {
    if (!datesEnabled || !api) return false;
    if (style !== "auto") return style === "monthly-status";
    const request = question.split("\n\n", 1)[0].split("```", 1)[0].split("~~~", 1)[0]
      .split(/\r?\n/).filter(line => !line.trimStart().startsWith(">")).join(" ");
    if (/\bweekly status report\b|\b(?:draft|write|create|prepare|generate)\s+(?:(?:a|the|my)\s+)?WSR\b/i.test(request)) return false;
    return /\bmonthly status report\b|\b(?:draft|write|create|prepare|generate)\s+(?:(?:a|the|my)\s+)?MSR\b/i.test(request);
  }
  function chooseDates(regeneration = null, originalPeriod = null) {
    if (dateDialog.open) return Promise.resolve(null);
    if (resolveDates) finishDates(null);
    dateForm.reset();
    ++planningRequest;
    planning.hidden = !planningEnabled || !!regeneration;
    planning.open = false;
    planningStatus.textContent = "";
    planningChoices.replaceChildren();
    dateFields.planning_project.length = 1;
    selectedTasks.clear();
    updatePlanningCount();
    regenTarget = regeneration;
    proposed = null;
    jiraFields.hidden = !jiraEnabled;
    editJira.hidden = !!regeneration;
    dateFields.month.readOnly = dateFields.as_of.readOnly = !!regeneration;
    discoveryStart = 0;
    discoverJira.textContent = "Find projects";
    projectChoices.replaceChildren();
    resetJira();
    dateDialog.showModal();
    if (regeneration) {
      dateFields.month.value = originalPeriod.reporting_month;
      dateFields.as_of.value = originalPeriod.as_of_date;
      linkCalendar.hidden = true;
      dateStatus.textContent = `Original cutoff · ${originalPeriod.effective_cutoff} (${originalPeriod.time_zone})`;
      void checkJira.onclick();
    } else {
      void preview();
      const generation = dateRequest;
      if (jiraEnabled) {
        api(path).then(data => {
          if (dateDialog.open && generation === dateRequest && !dateFields.projects.value && !dateFields.jira_filter.value) {
            dateFields.projects.value = data.setup?.jira_filters?.projects.join("\n") ?? "";
            dateFields.jira_filter.value = data.setup?.jira_filters?.filter ?? "";
            resetJira();
          }
        }).catch(() => { /* The date and preflight requests display setup errors. */ });
      }
    }
    return new Promise(resolve => { resolveDates = resolve; });
  }
  return Object.freeze({launcher, needsDates, chooseDates, configure(request, maxBytes, dates = false, jira = false, taskPlanning = false) {
    api = request;
    datesEnabled = dates;
    jiraEnabled = jira;
    planningEnabled = taskPlanning;
    documentBytes = maxBytes || 4 * 1024 * 1024;
    launcher.hidden = !api;
    if (!api) {
      if (dialog.open) dialog.close();
      if (dateDialog.open) dateDialog.close();
      form.reset();
    }
  }});
})();
