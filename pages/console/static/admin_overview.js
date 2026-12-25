/* Admin summary uses the existing authenticated workspace endpoints. */
(() => {
  if (window.AiMateFeatures?.adminOverview === false) return;
  const dialog = document.getElementById("settingsDialog");
  const panel = document.getElementById("settings-changes");
  const tools = panel?.querySelector(".settings-admin-tools");
  if (!dialog || !tools) return;

  const overview = element("section", "admin-overview");
  const cards = element("div", "admin-overview-cards");
  const heading = element("h3", "", "Workspace overview");
  overview.setAttribute("aria-label", "Workspace overview");
  overview.append(heading, cards);
  panel.querySelector("legend").after(overview);

  const groups = [["Access & security", ["openAccess", "openVault"]],
    ["Activity", ["openAudit", "openFeedbackLog"]],
    ["Maintenance", ["openDiagnostics", "openPerformance", "openMaintenance", "openLocalEvidence"]]];
  for (const [label, ids] of groups) {
    const group = element("section", "admin-tool-group");
    group.append(element("h3", "", label));
    for (const id of ids) {
      const button = tools.querySelector(`#${id}`);
      if (button) group.append(button);
    }
    if (group.children.length > 1) tools.append(group);
  }

  function card(label, value, hint, tone) {
    const box = element("div", "admin-overview-card");
    box.dataset.tone = tone;
    box.append(element("span", "admin-card-label", label), element("strong", "", value), element("small", "", hint));
    return box;
  }

  let generation = 0;
  function visible() { return dialog.open && !panel.hidden && !demo && access.audit; }

  async function refresh() {
    const current = ++generation;
    if (!visible()) { cards.replaceChildren(); return; }
    const services = [...dialog.querySelectorAll("[data-connection-dot]")].filter(dot => !dot.closest("button")?.hidden);
    const statuses = services.map(dot => dot.dataset.state);
    const healthy = statuses.filter(status => status === "passed").length;
    const attention = statuses.filter(status => status === "failed" || status === "partial").length;
    const health = card("Verified connections", `${healthy} of ${services.length}`,
      attention ? `${attention} ${attention === 1 ? "needs" : "need"} attention` : "Latest saved connection checks", "teal");
    const writes = card("Change proposals", access.write ? "Enabled" : "Read mode",
      access.write ? "Every write requires confirmation" : "External changes disabled for this workspace or role", "violet");
    const activity = card("Completed changes", "…", "Latest 100 audit events", "blue");
    const invitations = access.configure ? card("Active access grants", "…", "Includes unexpired invitations", "amber") : null;
    cards.replaceChildren(health, writes, activity, ...(invitations ? [invitations] : []));
    const requests = [api("/api/audit"), invitations ? api("/api/access/grants") : Promise.resolve(null)];
    const [audit, grants] = await Promise.allSettled(requests);
    if (current !== generation || !visible()) return;
    const count = audit.status === "fulfilled"
      ? new Set(audit.value.entries.filter(row => row.status === "completed").map(row => row.action)).size : "Unavailable";
    activity.querySelector("strong").textContent = count;
    if (invitations) {
      const active = grants.status === "fulfilled"
        ? grants.value.grants.filter(row => !row.revoked && row.expires * 1000 > Date.now()).length : "Unavailable";
      invitations.querySelector("strong").textContent = active;
    }
  }

  const observer = new MutationObserver(refresh);
  observer.observe(dialog, {attributes: true, attributeFilter: ["open"]});
  observer.observe(panel, {attributes: true, attributeFilter: ["hidden"]});
  document.addEventListener("aimate:state", refresh);
})();
