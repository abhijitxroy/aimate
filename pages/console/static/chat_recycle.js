window.AiMateChatRecycle = (() => {
  let enabled = false;

  function configure(state) {
    enabled = state.chat_recycle === true;
    const hidden = !enabled && !state.has_recycled_chats;
    $("#openChatRecycle").hidden = hidden;
    $('[data-menu-action="openChatRecycle"]').hidden = hidden;
  }

  function confirmation(thread, title) {
    const recoverable = enabled && !thread?.private;
    $("#conversationDialogTitle").textContent = `Delete “${title}”?`;
    $("#conversationDeleteHint").textContent = recoverable
      ? "You can restore this chat from the Recycle bin for 24 hours."
      : "This permanently deletes the chat and its messages.";
    $("#conversationKeepFavoritesLabel").hidden = !recoverable || window.AiMateFeatures?.messageFavorites === false;
    $("#conversationKeepFavorites").checked = true;
  }

  function confirmProject(name) {
    const recovery = enabled ? " You can restore it for 24 hours." : " This is permanent.";
    return window.confirm(`Delete project “${name}”? Its To-do tasks and Diary records will move to Standalone.${recovery}`);
  }

  function deleteOptions(title) {
    return {method: "DELETE", body: JSON.stringify({title, keep_favorites: $("#conversationKeepFavorites").checked})};
  }

  async function open() {
    const dialog = $("#chatRecycleDialog");
    const list = $("#chatRecycleList");
    const errorOutput = $("#chatRecycleError");
    list.replaceChildren(element("p", "hint", "Loading deleted items…"));
    errorOutput.textContent = "";
    dialog.showModal();
    try {
      const {entries} = await api("/api/conversations/recycle");
      list.replaceChildren();
      if (!entries.length) list.append(element("p", "hint", "No deleted chats or projects to restore."));
      for (const entry of entries) {
        const card = element("article", "knowledge-card");
        const expires = new Date(entry.expires * 1000).toLocaleString();
        const isProject = entry.kind === "project";
        const noun = isProject ? "project" : "chat";
        const resource = isProject ? "groups" : "conversations";
        const restore = element("button", "", `Restore ${noun}`);
        restore.type = "button";
        restore.onclick = async () => {
          restore.disabled = true;
          errorOutput.textContent = "";
          try {
            await api(`/api/${resource}/${encodeURIComponent(entry.id)}/restore`, {method: "POST"});
            card.remove();
            if (!list.children.length) list.append(element("p", "hint", "No deleted chats or projects to restore."));
            $("#activity").textContent = isProject ? "Project restored." : "Chat restored.";
            await refreshState();
          } catch (error) {
            errorOutput.textContent = error.message;
            restore.disabled = false;
          }
        };
        card.append(element("h3", "", entry.title), element("p", "hint", `Available until ${expires}`), restore);
        list.append(card);
      }
    } catch (error) {
      list.replaceChildren();
      errorOutput.textContent = error.message;
    }
  }

  document.addEventListener("DOMContentLoaded", () => {
    $("#openChatRecycle").addEventListener("click", open);
  });
  return Object.freeze({configure, confirmation, confirmProject, deleteOptions});
})();
