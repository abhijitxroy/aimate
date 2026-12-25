(() => {
  if (window.AiMateFeatures?.activityFlow === false) return;
  const status = document.getElementById("activity");
  const toggle = document.getElementById("liveActivityToggle");
  if (!status) return;

  if (toggle) {
    let activePanel;
    function sync(panel) {
      activePanel = panel;
      status.toggleAttribute("data-live", Boolean(panel));
      toggle.hidden = !panel;
      const label = panel?.open ? "Hide activity details" : "Show activity details";
      toggle.setAttribute("aria-expanded", String(Boolean(panel?.open)));
      toggle.setAttribute("aria-label", label);
      toggle.title = label;
      if (panel) toggle.setAttribute("aria-controls", panel.id);
      else toggle.removeAttribute("aria-controls");
      update();
    }
    toggle.addEventListener("click", () => {
      if (!activePanel) return;
      activePanel.open = !activePanel.open;
      sync(activePanel);
      if (activePanel.open) activePanel.scrollIntoView({block: "nearest"});
    });
    window.AiMateLiveActivity = Object.freeze({
      start(panel, conversation) {
        panel.id = "live-activity-" + conversation;
        panel.classList.add("evidence-live");
        const waiting = document.createElement("p");
        waiting.className = "live-activity-waiting";
        waiting.textContent = "No tool steps or sources yet.";
        panel.append(waiting);
        return panel;
      },
      sync,
      finish(panel) {
        if (!panel) return;
        panel.querySelector(".live-activity-waiting").remove();
        panel.classList.remove("evidence-live");
        panel.removeAttribute("id");
        if (panel.children.length === 1) panel.remove();
        if (panel === activePanel && document.activeElement === toggle) {
          (panel.isConnected ? panel.querySelector("summary") : document.getElementById("send")).focus({preventScroll: true});
        }
      },
    });
  }

  const icons = {
    terminal: `<g class="activity-terminal"><rect x="4" y="4" width="18" height="18" rx="4"/>
      <path d="m8 9 4 4-4 4m7 0h3"/></g>`,
    reading: `<g class="activity-vessel"><g transform="rotate(15 13 14)">
      <path class="activity-glass" d="M9 6v13a4 4 0 0 0 8 0V6M7.5 6h11"/>
      <path class="activity-liquid" d="M10 14q3-2 6 0v5a3 3 0 0 1-6 0Z"/>
      <path class="activity-face" d="M11.5 16.1h.01m3 0h.01m-2.3 2.3q.8.7 1.6 0"/>
      <circle class="activity-bubble" cx="12" cy="13" r="1"/>
      <circle class="activity-bubble" cx="14.5" cy="10" r=".8"/>
    </g></g>`,
    searching: `<g class="activity-vessel">
      <path class="activity-glass" d="M8 5h7m-5 0v5l-5 8.5A2.8 2.8 0 0 0 7.5 23h9A2.8 2.8 0 0 0 19 18.5l-6-8.5V5"/>
      <path class="activity-liquid" d="M9 15.5q3 1.5 6 0l3 4.5q.3 2-1.5 2h-9q-1.8 0-1.5-2Z"/>
      <path class="activity-face" d="M10 18h.01m4 0h.01m-2.8 2.2q.8.7 1.6 0"/>
      <circle class="activity-bubble" cx="11" cy="13.5" r="1"/>
      <circle class="activity-bubble" cx="12" cy="9.5" r=".8"/>
    </g><g class="activity-gesture"><circle cx="20" cy="8" r="3"/><path d="m22.2 10.2 2.4 2.4"/></g>`,
    thinking: `<g class="activity-vessel">
      <path class="activity-glass" d="M8 5h9m-7.5 0v5a7 7 0 1 0 6 0V5"/>
      <path class="activity-liquid" d="M6.2 15.5q3-2 6.8 0t6 0a6.6 6.6 0 1 1-12.8 0Z"/>
      <path class="activity-face" d="M9 17q1 1.2 2 0m3 0q1 1.2 2 0m-4.3 3h1.6"/>
      <circle class="activity-bubble" cx="12" cy="13" r="1"/>
      <circle class="activity-bubble" cx="13" cy="9" r=".8"/>
    </g><g class="activity-gesture"><circle cx="20" cy="7" r=".8"/><circle cx="23" cy="3.5" r="1.3"/></g>`,
    answering: `<g class="activity-vessel">
      <path class="activity-glass" d="M6.5 5h10M8 5v4l-2 3v8a3 3 0 0 0 3 3h5a3 3 0 0 0 3-3v-8l-2-3V5"/>
      <path class="activity-liquid" d="M7 14q4.5 2 9 0v6a2 2 0 0 1-2 2H9a2 2 0 0 1-2-2Z"/>
      <path class="activity-face" d="M9.5 17h.01m4 0h.01m-3.1 2q1.1 1.4 2.2 0"/>
      <circle class="activity-bubble" cx="10" cy="12.5" r="1"/>
      <circle class="activity-bubble" cx="12" cy="9.5" r=".8"/>
    </g><path class="activity-gesture" d="M21 7v6m-3-3h6M22 3h.01"/>`,
    preparing: `<g class="activity-vessel">
      <path class="activity-glass" d="M8 7h10m-8 0v12a3 3 0 0 0 6 0V7"/>
      <path class="activity-liquid" d="M11 14q2 1.6 4 0v5a2 2 0 0 1-4 0Z"/>
      <path class="activity-face" d="M12 16.5h.01m2 0h.01m-1.7 2.3q.7.6 1.4 0"/>
      <circle class="activity-bubble" cx="13.5" cy="12.5" r=".9"/>
      <circle class="activity-bubble" cx="12.5" cy="10" r=".7"/>
    </g><path class="activity-gesture" d="m6 10-3 2 3 1-3 3m17-7 3 2-3 1 3 3M13 2v2"/>`,
  };
  const lab = document.createElementNS("http://www.w3.org/2000/svg", "svg");
  lab.setAttribute("class", "activity-lab");
  lab.setAttribute("viewBox", "0 0 26 26");
  lab.setAttribute("aria-hidden", "true");
  const label = document.createElement("span");
  label.className = "activity-label";

  function phaseFor(text) {
    if (/^Thinking…$/.test(text)) return "thinking";
    if (/^Answering…$/.test(text)) return "answering";
    if (/^Preparing a change for review…$/.test(text)) return "preparing";
    if (!/^Reading\s/.test(text)) return "";
    const operation = text === "Reading your question…" ? "" : status.dataset.toolOperation || text.slice(8).split(":")[0];
    return /(?:^|[_\s])(?:search|find|lookup|query|list)(?=[_\s…]|$)/i.test(operation) ? "searching" : "reading";
  }

  function update() {
    const text = status.textContent.trim();
    const phase = phaseFor(text) || (status.hasAttribute("data-live") && text !== "Answer complete" && text ? "thinking" : "");
    const icon = phase && (status.hasAttribute("data-live") ? "terminal" : phase);
    if (text === "Answer complete") status.dataset.flowState = "complete";
    else if (phase) status.dataset.flowState = "working";
    else delete status.dataset.flowState;
    if (phase) status.dataset.flowPhase = phase;
    else delete status.dataset.flowPhase;
    if (icon && lab.dataset.icon !== icon) {
      lab.dataset.icon = icon;
      lab.innerHTML = icons[icon];
    }
    if (phase && !label.isConnected) {
      label.textContent = text;
      status.replaceChildren(lab, label);
    }
    if (!phase && label.isConnected) status.textContent = text;
  }

  new MutationObserver(update).observe(status, {childList: true, characterData: true, subtree: true});
  update();
})();
