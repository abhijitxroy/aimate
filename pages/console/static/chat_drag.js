(() => {
  if (window.AiMateFeatures?.chatDrag === false) return;
  const dragType = "application/x-aimate-chat";
  let source = null, highlighted = null;

  function highlight(target) {
    highlighted?.classList.remove("chat-drop-active");
    highlighted = target;
    highlighted?.classList.add("chat-drop-active");
  }

  function clear() {
    source = null;
    highlight(null);
    document.documentElement.removeAttribute("data-chat-dragging");
  }

  function attachChat(button, thread, canMove) {
    button.draggable = true;
    button.addEventListener("dragstart", event => {
      clear();
      if (!event.dataTransfer || !canMove(thread.id)) {
        event.preventDefault();
        return;
      }
      source = {id: thread.id, group: thread.group_id || null};
      event.dataTransfer.setData(dragType, thread.id);
      event.dataTransfer.effectAllowed = "move";
      document.documentElement.setAttribute("data-chat-dragging", source.group ? "project" : "standalone");
    });
    button.addEventListener("dragend", clear);
  }

  function attachTarget(target, group, move) {
    target.classList.add("chat-drop-target");
    target.addEventListener("dragover", event => {
      if (!source || source.group === group || !event.dataTransfer?.types.includes(dragType)) return;
      event.preventDefault();
      event.dataTransfer.dropEffect = "move";
      if (target !== highlighted) highlight(target);
    });
    target.addEventListener("dragleave", event => {
      if (highlighted === target && !target.contains(event.relatedTarget)) highlight(null);
    });
    target.addEventListener("drop", event => {
      if (!source || source.group === group || event.dataTransfer?.getData(dragType) !== source.id) return;
      event.preventDefault();
      const id = source.id;
      clear();
      void move(id, group);
    });
  }

  window.AiMateChatDrag = Object.freeze({attachChat, attachTarget});
})();
