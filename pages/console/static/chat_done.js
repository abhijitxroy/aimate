(() => {
  const button = document.querySelector("#toggleChatDone");
  const badge = document.querySelector("#chatDoneBadge");
  let enabled, canManage, active;
  const pending = new Set();

  function canUpdate(thread) {
    return Boolean(enabled && canManage && thread && !thread.private && !pending.has(thread.id));
  }

  function configure(available, manage, thread) {
    enabled = available;
    canManage = manage;
    active = thread;
    button.hidden = !enabled || !canManage || !active;
    button.disabled = !canUpdate(active);
    button.textContent = active?.done ? "Reopen chat" : "Mark as done";
    badge.hidden = !enabled || !active?.done;
  }

  function appendBadge(container, thread) {
    if (!thread.done) return false;
    const status = document.createElement("span");
    status.className = "chat-done-badge";
    status.textContent = "Done";
    container.append(status);
    return true;
  }

  async function update(api, thread, refresh) {
    if (!canUpdate(thread)) return;
    pending.add(thread.id);
    configure(enabled, canManage, active);
    try {
      await api(`/api/conversations/${encodeURIComponent(thread.id)}/done`, {
        method: "PATCH", body: JSON.stringify({done: !thread.done}),
      });
      await refresh();
    } finally {
      pending.delete(thread.id);
      configure(enabled, canManage, active);
    }
  }

  window.AiMateChatDone = {configure, appendBadge, canUpdate, update};
})();
