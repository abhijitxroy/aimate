(() => {
  const transparencyKey = "aimate.glassTransparency";
  const enabledKey = "aimate.glassEnabled";
  const reduced = matchMedia("(prefers-reduced-transparency: reduce), (forced-colors: active)");
  const root = document.documentElement;
  let transparency = 75;
  let preference = null;
  try {
    const savedAmount = localStorage.getItem(transparencyKey);
    if (savedAmount !== null && /^[0-9]+$/.test(savedAmount)) transparency = Math.min(100, Number(savedAmount));
    const savedToggle = localStorage.getItem(enabledKey);
    if (savedToggle === "true" || savedToggle === "false") preference = savedToggle === "true";
  } catch {}

  function updateGlass() {
    const available = window.AiMateFeatures?.glassSurfaces !== false;
    const matte = root.dataset.theme === "pure-black-glass";
    const enabled = available && !matte && (preference ?? (root.dataset.theme === "glass"));
    root.toggleAttribute("data-glass-surfaces", available && !matte && (enabled || preference !== null || reduced.matches));
    root.toggleAttribute("data-glass-solid", !enabled || reduced.matches || transparency === 0);
    root.style.setProperty("--glass-preference", `${transparency}%`);
    root.style.setProperty("--glass-preference-blur", `${transparency * 0.16}px`);
    return {available, enabled, matte};
  }

  document.addEventListener("DOMContentLoaded", () => {
    const settings = document.querySelector("#glassTransparencySettings");
    if (!settings) return;
    const toggle = settings.querySelector("#glassEnabled");
    const control = settings.querySelector("#glassTransparency");
    const amount = settings.querySelector("#glassTransparencyAmount");
    const systemHint = settings.querySelector("#glassTransparencySystem");
    function refresh() {
      const {available, enabled, matte} = updateGlass();
      settings.hidden = !available;
      toggle.checked = enabled;
      toggle.disabled = matte || reduced.matches;
      control.disabled = !enabled || reduced.matches;
      control.value = transparency;
      amount.textContent = `${transparency}%`;
      systemHint.textContent = matte ? "Matte Black uses solid surfaces."
        : "Your system is using solid surfaces for accessibility.";
      systemHint.hidden = !matte && !reduced.matches;
    }
    toggle.addEventListener("change", () => {
      preference = toggle.checked;
      try { localStorage.setItem(enabledKey, String(preference)); } catch {}
      refresh();
    });
    control.addEventListener("input", () => {
      transparency = control.valueAsNumber;
      try { localStorage.setItem(transparencyKey, String(transparency)); } catch {}
      refresh();
    });
    window.addEventListener("aimate-theme", refresh);
    reduced.addEventListener("change", refresh);
    refresh();
  });

  function apply(theme) {
    const extraThemes = window.AiMateThemes?.names() || [];
    if (theme === "custom" && !extraThemes.includes("custom") && extraThemes.includes("life")) theme = "life";
    theme = ["navy", "beige", "black-blue", ...extraThemes].includes(theme) ? theme : "navy";
    document.documentElement.dataset.theme = theme;
    window.AiMateThemes?.apply(theme);
    updateGlass();
    try { localStorage.setItem("aimate.theme", theme); } catch {}
    window.dispatchEvent(new CustomEvent("aimate-theme", {detail: theme}));
  }
  let saved = "navy";
  try { saved = localStorage.getItem("aimate.theme") || "navy"; } catch {}
  apply(saved);
  window.AiMateAppearance = {apply};
})();
