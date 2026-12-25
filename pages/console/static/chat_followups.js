(() => {
  if (window.AiMateFeatures?.chatFollowups === false) return;
  const drafts = new Map();
  const dock = element("div", "followup-dock");
  const count = element("span", "running-count");
  count.setAttribute("role", "status");
  const meters = element("span", "running-meters");
  meters.setAttribute("aria-hidden", "true");
  const countLabel = element("span");
  count.append(meters, countLabel);
  const note = element("span", "followup-note");
  note.setAttribute("role", "status");
  const submit = element("button", "followup-control");
  submit.type = "button";
  const cancel = element("button", "followup-control", "Cancel queued prompt");
  cancel.type = "button";
  cancel.onclick = () => { drafts.delete(cid); render(); };
  submit.onclick = () => {
    if (chatRuns.get(cid)) queue($("#question").value);
    else send(cid);
  };
  dock.append(count, note, submit, cancel);
  $("#chatForm").before(dock);

  function render() {
    const running = chatRuns.get(cid);
    const queued = drafts.get(cid);
    const active = chatRuns.size();
    const limit = chatRuns.limit();
    if (meters.children.length !== Math.max(active, limit)) {
      meters.replaceChildren(...Array.from({length: Math.max(active, limit)}, () => element("i")));
    }
    dock.hidden = !active && !queued;
    count.hidden = !active;
    count.title = `${active} running in this tab. Workspace limit ${limit}.`;
    countLabel.textContent = `${active}/${limit} running`;
    [...meters.children].forEach((marker, index) => marker.classList.toggle("active", index < active));
    submit.hidden = Boolean(running && queued) || (!running && !queued);
    submit.disabled = Boolean(window.AiMateImportProgress?.busy()) || (!running && active >= limit);
    submit.textContent = running ? "Queue follow-up" : "Send follow-up";
    cancel.hidden = !queued;
    note.textContent = queued ? (running ? "Follow-up queued" : "Follow-up ready") : "";
    note.title = queued?.question || "";
  }
  function queue(question) {
    if (!chatRuns.get(cid) || drafts.has(cid) || window.AiMateImportProgress?.busy()) return;
    if (!question.trim() && !pendingAttachments.length) {
      $("#question").focus();
      return;
    }
    drafts.set(cid, {question, attachments: [...pendingAttachments]});
    $("#question").value = "";
    pendingAttachments = [];
    renderPendingAttachments();
    render();
  }
  function send(id) {
    const draft = drafts.get(id);
    if (!draft || cid !== id || busy || chatRuns.size() >= chatRuns.limit() || window.AiMateImportProgress?.busy()) return;
    drafts.delete(id);
    render();
    void ask(draft.question, draft.attachments);
  }
  function finished(run) {
    if (run?.completed && !run.controller.signal.aborted && !openingChat) send(run.cid);
  }
  window.AiMateFollowups = Object.freeze({queue, render, finished, clear: () => { drafts.clear(); render(); }});
  render();
})();
