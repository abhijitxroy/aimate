(() => {
  const panel = document.getElementById("wikiDigest");
  if (!panel) return;
  const form = document.getElementById("wikiDigestForm");
  const enabled = document.getElementById("wikiDigestEnabled");
  const time = document.getElementById("wikiDigestTime");
  const run = document.getElementById("wikiDigestRun");
  const status = document.getElementById("wikiDigestStatus");
  const historyPanel = document.getElementById("wikiDigestHistory");
  const history = document.getElementById("wikiDigestRuns");
  const endpoint = "/api/wiki-digest";
  let api;
  let busy = false;

  function node(tag, text) {
    const item = document.createElement(tag);
    if (text) item.textContent = text;
    return item;
  }

  function section(container, label, items, makeItem) {
    if (!items.length) return;
    const list = node("ul");
    items.forEach(item => list.append(makeItem(item)));
    container.append(node("p", label), list);
  }

  function display(data) {
    enabled.checked = data.enabled;
    time.value = data.local_time;
    const schedule = data.enabled ? `Daily at ${data.local_time} local time.` : "Daily check is off.";
    status.textContent = data.runs.length ? schedule : `${schedule} No checks yet.`;
    historyPanel.hidden = !data.runs.length;
    history.replaceChildren(...data.runs.map((record, index) => {
      const details = node("details");
      details.open = index === 0;
      const label = {complete: "Checked", partial: "Partial check", running: "Checking",
        failed: "Check failed"}[record.status];
      details.append(node("summary", `${record.day} · ${label}`));
      if (!record.report) return details;
      const {candidates, leads, limited_branches: limited, error} = record.report;
      if (error) {
        details.append(node("p", error));
        return details;
      }
      if (limited.length) {
        details.append(node("p", `History coverage is incomplete for ${limited.join(", ")}. The next check will retry this window.`));
      }
      if (!candidates.length && !leads.length) {
        details.append(node("p", limited.length ? "No Wiki candidates in the scanned history." : "No Wiki candidates found."));
      }
      section(details, "Public commit candidates to verify for the Wiki", candidates, candidate => {
        const item = node("li");
        const link = node("a", candidate.title);
        link.href = candidate.url;
        link.target = "_blank";
        link.rel = "noopener noreferrer";
        item.append(link, ` · ${candidate.branch}`);
        return item;
      });
      section(details, "Completed To-dos to verify against the installed app", leads,
        lead => node("li", `${lead.title} · ${lead.kind}`));
      return details;
    }));
  }

  async function request(path, options, message) {
    if (!api || busy) return;
    busy = true;
    for (const input of form.elements) input.disabled = true;
    status.textContent = message;
    try {
      display(await api(path, options));
    } catch (error) {
      status.textContent = error.message;
    } finally {
      for (const input of form.elements) input.disabled = false;
      busy = false;
    }
  }

  panel.addEventListener("toggle", () => {
    if (panel.open && !panel.hidden) request(endpoint, undefined, "Loading the schedule…");
  });
  form.addEventListener("submit", event => {
    event.preventDefault();
    request(endpoint, {method: "PUT", body: JSON.stringify({enabled: enabled.checked, local_time: time.value})},
      "Saving the schedule…");
  });
  run.addEventListener("click", () => {
    request(`${endpoint}/run`, {method: "POST"}, "Checking for Wiki candidates…");
  });
  window.AiMateWikiDigest = {
    configure(available, requestApi) {
      panel.hidden = !available;
      panel.open = false;
      api = available ? requestApi : null;
      historyPanel.hidden = true;
      history.replaceChildren();
    }
  };
})();
