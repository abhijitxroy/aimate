/* Approval and status controls for saved Wiki drafts. */
(() => {
  let request = null;
  const endpoint = "/api/wiki-report";
  const labels = {
    awaiting_approval: "Needs approval", scheduled: "Scheduled", submitting: "Submitting or outcome uncertain",
    published: "Published", blocked: "Blocked", cancelled: "Cancelled",
  };

  function utcOffset(localTime) {
    const minutes = -new Date(localTime).getTimezoneOffset();
    const pad = value => String(value).padStart(2, "0");
    return `${minutes < 0 ? "-" : "+"}${pad(Math.floor(Math.abs(minutes) / 60))}:${pad(Math.abs(minutes) % 60)}`;
  }

  function build(message, style, conversation) {
    if (!request || !conversation) return null;
    const panel = element("details", "wiki-publication");
    const result = element("p", "hint");
    result.setAttribute("role", "status");
    const history = element("div");
    const refresh = element("button", "", "Refresh publishing status");
    refresh.type = "button";
    const form = element("form");
    form.hidden = true;

    function field(label, type) {
      const wrapper = element("label", "", label);
      const input = element("input");
      input.type = type;
      wrapper.append(input);
      form.append(wrapper);
      return input;
    }

    const parent = field("Parent Wiki page ID", "text");
    parent.required = true;
    parent.pattern = "[1-9][0-9]{0,19}";
    parent.inputMode = "numeric";
    const monthly = style === "monthly-status";
    const period = field(monthly ? "Reporting month" : "Reporting week ending", monthly ? "month" : "date");
    period.required = true;
    const scheduled = field("Schedule for later", "checkbox");
    const time = field("Publishing date and time", "datetime-local");
    const offset = field("UTC offset (for example +05:30)", "text");
    offset.pattern = "[+\\-][0-9]{2}:[0-9]{2}";
    const prepare = element("button", "", "Review publication");
    prepare.type = "submit";
    form.append(prepare);

    function scheduleFields() {
      for (const input of [time, offset]) {
        input.parentElement.hidden = !scheduled.checked;
        input.required = scheduled.checked;
      }
    }
    scheduled.onchange = scheduleFields;
    time.oninput = () => { if (time.value) offset.value = utcOffset(time.value); };
    scheduleFields();

    let busy = false;
    async function attempt(operation) {
      if (busy || !request) return;
      busy = true;
      panel.setAttribute("aria-busy", "true");
      result.textContent = "";
      try { await operation(); }
      catch (error) { result.textContent = error.message; }
      finally { busy = false; panel.removeAttribute("aria-busy"); }
    }

    const post = (route, body) => request(`${endpoint}/${route}`, {method: "POST", body: JSON.stringify(body)});

    function renderJob(job) {
      const item = element("section", "wiki-publication-job");
      item.append(element("strong", "", `${labels[job.state] || job.state} · ${job.title}`));
      const link = element("a", "", `${job.space} · ${job.parent_title || `parent ${job.parent}`}`);
      link.href = job.parent_url;
      item.append(link, element("p", "hint", job.scheduled ? job.scheduled.replace("T", " ") : "Publish as soon as approved"));
      if (job.state === "awaiting_approval") item.append(element("p", "hint",
        "Creates a child page using this draft. Embedded images and raw HTML are excluded from the Wiki formatting."));
      if (job.message) item.append(element("p", "hint", job.message));
      if (job.url) {
        const page = element("a", "", "Open published page");
        page.href = job.url;
        item.append(page);
      }
      function action(label, decision) {
        const button = element("button", "", label);
        button.type = "button";
        button.onclick = () => attempt(async () => {
          item.replaceWith(renderJob(await post(decision, {id: job.id})));
        });
        item.append(button);
      }
      if (job.state === "awaiting_approval") action(job.scheduled ? "Approve schedule" : "Approve and publish", "approve");
      if (job.state === "blocked") action("Retry checks and publish", "retry");
      if (job.state === "submitting") action("Check Wiki outcome", "retry");
      if (["awaiting_approval", "scheduled", "blocked"].includes(job.state)) action("Cancel publication", "cancel");
      return item;
    }

    async function load() {
      form.hidden = true;
      if (!message.turnId) {
        result.textContent = "Open the saved report to use publishing.";
        return;
      }
      const url = new URLSearchParams({conversation, turn: message.turnId});
      const state = await request(`${endpoint}/publishing?${url}`);
      result.textContent = state.message || "";
      form.hidden = !state.available;
      history.replaceChildren(...state.jobs.map(renderJob));
    }
    panel.ontoggle = () => { if (panel.open) void attempt(load); };
    refresh.onclick = () => attempt(load);
    form.onsubmit = event => {
      event.preventDefault();
      return attempt(async () => {
        const job = await post("prepare", {
          conversation, turn: message.turnId, parent_id: parent.value,
          period: monthly ? `${period.value}-01` : period.value,
          scheduled: scheduled.checked ? `${time.value}${offset.value}` : null,
        });
        const item = renderJob(job);
        history.prepend(item);
        item.querySelector("button")?.focus();
      });
    };
    panel.append(element("summary", "", "Wiki publishing"), result, form, refresh, history);
    return panel;
  }

  window.AiMateWikiReportPublish = Object.freeze({
    configure: api => { request = api; },
    build,
  });
})();
