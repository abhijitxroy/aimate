/* Browser-local Appearance settings, applied before the workspace renders. */
(() => {
  "use strict";
  if (window.AiMateFeatures?.fontPreferences === false) return;

  const root = document.documentElement;
  const key = "aimate.font-preferences";
  const families = ["default", "roboto", "rubik", "open-sans", "google-sans", "agrave-pro", "montserrat"];
  const minSize = 12;
  const maxSize = 22;
  const defaultSize = 16;
  let saved;
  try { saved = JSON.parse(localStorage.getItem(key)); } catch {}

  const family = families.includes(saved?.family) ? saved.family : "default";
  const size = saved?.size;
  const validSize = Number.isInteger(size) && size >= minSize && size <= maxSize;

  function apply(family, size) {
    root.dataset.uiFont = family;
    root.style.setProperty("--aimate-text-size", `${size}px`);
  }

  apply(family, validSize ? size : defaultSize);
  document.addEventListener("DOMContentLoaded", () => {
    const panel = document.querySelector("#fontPreferences");
    if (!panel) return;
    const font = panel.querySelector("#appearanceFont");
    const textSize = panel.querySelector("#appearanceFontSize");
    const localFontHint = panel.querySelector("#localFontHint");

    textSize.add(new Option(`Default (${defaultSize} px)`, ""));
    for (let pixels = minSize; pixels <= maxSize; pixels++) {
      textSize.add(new Option(`${pixels} px`, pixels));
    }
    font.value = family;
    textSize.value = validSize ? String(size) : "";
    localFontHint.hidden = family !== "agrave-pro";
    panel.hidden = false;

    panel.addEventListener("change", () => {
      const value = {family: font.value, size: textSize.value ? Number(textSize.value) : null};
      apply(value.family, value.size ?? defaultSize);
      localFontHint.hidden = value.family !== "agrave-pro";
      try { localStorage.setItem(key, JSON.stringify(value)); } catch {}
    });
  }, {once: true});
})();
