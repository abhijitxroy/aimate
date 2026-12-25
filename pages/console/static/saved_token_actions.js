(() => {
  if (window.AiMateFeatures?.savedTokenActions === false) return;
  const form = document.querySelector("#settingsForm");
  if (!form) return;
  const controls = new Map();

  for (const flag of form.querySelectorAll('input[name$=".clear_token"]:not([name="ai.clear_token"])')) {
    const service = flag.name.split(".")[0];
    const token = form.elements[`${service}.token`];
    const original = flag.closest("details") || flag.closest("label");
    if (!token || !original) continue;
    let saved = false;

    const control = document.createElement("div");
    control.className = "saved-token-action";
    const state = document.createElement("span");
    state.className = "saved-token-state";
    state.setAttribute("role", "status");
    const button = document.createElement("button");
    button.type = "button";
    button.innerHTML = '<svg aria-hidden="true" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M4 7h16M9 7V4h6v3m3 0-1 13H7L6 7m4 4v5m4-5v5"/></svg>';
    const label = document.createElement("span");
    button.append(label);
    control.append(state, button);
    original.before(control);
    original.hidden = true;

    function render(configured = saved) {
      saved = configured;
      const pending = flag.checked;
      const replacing = Boolean(token.value.trim());
      control.hidden = !saved && !pending;
      control.toggleAttribute("data-pending", pending);
      button.disabled = flag.disabled || (!pending && replacing);
      button.title = replacing ? "Clear the replacement to remove the saved token." : "";
      label.textContent = pending ? "Undo removal" : "Remove token";
      state.textContent = pending ? "Token will be removed when you save." : "Token saved";
    }

    button.addEventListener("click", () => {
      flag.checked = !flag.checked;
      flag.dispatchEvent(new Event("change", {bubbles: true}));
      render();
    });
    token.addEventListener("input", () => {
      if (token.value.trim()) flag.checked = false;
      render();
    });
    controls.set(service, render);
    render();
  }

  window.AiMateSavedTokenActions = {render(service, configured) {
    controls.get(service)?.(Boolean(configured));
  }};
})();
