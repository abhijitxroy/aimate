/* Optional larger draft view. Keep the original editor and its state intact. */
(() => {
  "use strict";
  if (window.AiMateFeatures?.composerExpand === false) return;
  const form = document.querySelector("#chatForm");
  const field = document.querySelector("#question");
  if (!form || !field) return;
  const wrap = form.parentElement;
  const button = document.createElement("button");
  button.type = "button";
  button.id = "composerExpand";
  button.className = "composer-expand-toggle";
  button.setAttribute("aria-controls", "chatForm");
  form.prepend(button);
  form.classList.add("composer-expand-ready");
  const backdrop = document.createElement("div");
  backdrop.className = "composer-expand-backdrop";
  backdrop.setAttribute("aria-hidden", "true");
  document.body.append(backdrop);
  const reducedMotion = matchMedia("(prefers-reduced-motion: reduce)");
  let animation;
  let closing = false;
  let expanded = false;
  let previousFocus;
  let scrollTop = 0;
  const inertStates = new Map();
  const paths = {
    expand: "M8 3H3v5m0-5 6 6m7 12h5v-5m0 5-6-6",
    restore: "M3 9h6V3m0 6L3 3m18 12h-6v6m0-6 6 6",
  };
  function alignExpanded() {
    // The normal Askbar fills the wrapper's content box in both width modes.
    const bounds = wrap.getBoundingClientRect();
    const style = getComputedStyle(wrap);
    const leftInset = parseFloat(style.paddingLeft) + parseFloat(style.borderLeftWidth);
    const rightInset = parseFloat(style.paddingRight) + parseFloat(style.borderRightWidth);
    form.style.setProperty("--expanded-composer-left", `${bounds.left + leftInset}px`);
    form.style.setProperty("--expanded-composer-width", `${bounds.width - leftInset - rightInset}px`);
  }
  const wrapObserver = new ResizeObserver(alignExpanded);
  function render() {
    const label = expanded ? "Restore editor" : "Expand editor";
    button.title = label;
    button.setAttribute("aria-label", label);
    button.setAttribute("aria-expanded", String(expanded));
    button.innerHTML = `<svg width="18" height="18" viewBox="0 0 24 24" fill="none"
      stroke="currentColor" stroke-width="1.6" stroke-linecap="round"
      stroke-linejoin="round" aria-hidden="true"><path d="${paths[expanded ? "restore" : "expand"]}"/></svg>`;
  }
  function applyExpanded(value) {
    const scroller = form.querySelector(".cm-scroller") || field;
    const currentScroll = scroller.scrollTop;
    if (value) {
      alignExpanded();
      wrapObserver.observe(wrap);
      previousFocus = document.activeElement;
      scrollTop = currentScroll;
      // Disable only siblings along the form's ancestor path, never the editor.
      for (let node = form; node.parentElement && node !== document.body; node = node.parentElement) {
        for (const sibling of node.parentElement.children) {
          if (sibling === node || ["SCRIPT", "LINK", "STYLE", "DIALOG"].includes(sibling.tagName)) continue;
          inertStates.set(sibling, sibling.inert);
          sibling.inert = true;
        }
      }
      form.setAttribute("role", "dialog");
      form.setAttribute("aria-modal", "true");
      form.setAttribute("aria-label", "Expanded message editor");
    } else {
      wrapObserver.disconnect();
      for (const [node, wasInert] of inertStates) node.inert = wasInert;
      inertStates.clear();
      form.removeAttribute("role");
      form.removeAttribute("aria-modal");
      form.removeAttribute("aria-label");
    }
    expanded = value;
    form.classList.toggle("composer-expanded", value);
    document.body.classList.toggle("composer-is-expanded", value);
    render();
    scroller.scrollTop = value ? currentScroll : scrollTop;
    if (!value) (previousFocus?.isConnected ? previousFocus : button).focus({preventScroll: true});
    window.dispatchEvent(new Event("resize"));
  }
  function clipTo(compact, full) {
    const top = Math.max(0, compact.top - full.top);
    const bottom = Math.max(0, full.bottom - compact.bottom);
    return `inset(${top}px 0 ${bottom}px 0 round 18px)`;
  }
  function setExpanded(value) {
    if (value === expanded || closing) return;
    if (reducedMotion.matches || window.AiMateFeatures?.uiMotion === false || !form.animate) {
      animation?.cancel();
      applyExpanded(value);
      return;
    }
    if (value) {
      const compact = form.getBoundingClientRect();
      applyExpanded(true);
      const fullClip = `inset(0px round ${getComputedStyle(form).borderTopLeftRadius})`;
      // Reveal the expanded editor without scaling its text or changing its width.
      animation = form.animate(
        [{clipPath: clipTo(compact, form.getBoundingClientRect())}, {clipPath: fullClip}],
        {duration: 340, easing: "cubic-bezier(.22, .75, .24, 1)"},
      );
      return;
    }
    closing = true;
    const style = getComputedStyle(form);
    const initialClip = style.clipPath === "none"
      ? `inset(0px round ${style.borderTopLeftRadius})` : style.clipPath;
    const full = form.getBoundingClientRect();
    // Measure the compact position at the current viewport size without painting it.
    form.classList.remove("composer-expanded");
    const compact = form.getBoundingClientRect();
    form.classList.add("composer-expanded");
    animation?.cancel();
    document.body.classList.add("composer-is-closing");
    animation = form.animate(
      [{clipPath: initialClip}, {clipPath: clipTo(compact, full)}],
      {duration: 275, easing: "cubic-bezier(.22, .75, .24, 1)", fill: "forwards"},
    );
    void animation.finished.then(() => {
      applyExpanded(false);
      animation.cancel();
      animation = undefined;
      closing = false;
      document.body.classList.remove("composer-is-closing");
    });
  }
  reducedMotion.addEventListener("change", () => {
    if (reducedMotion.matches && animation?.playState === "running") animation.finish();
  });
  button.addEventListener("click", () => setExpanded(!expanded));
  document.addEventListener("keydown", event => {
    if (!expanded || event.isComposing || document.querySelector("dialog[open]")) return;
    if (event.key === "Escape") {
      event.preventDefault();
      setExpanded(false);
    } else if (event.key === "Tab") {
      const controls = Array.from(form.querySelectorAll(
        "button:not(:disabled),select:not(:disabled),input:not(:disabled),textarea:not(:disabled),[tabindex='0'],[contenteditable='true']",
      )).filter(node => !node.hidden && node.getClientRects().length);
      const first = controls[0], last = controls[controls.length - 1];
      if (event.shiftKey && document.activeElement === first) {
        event.preventDefault(); last?.focus();
      } else if (!event.shiftKey && document.activeElement === last) {
        event.preventDefault(); first?.focus();
      }
    }
  });
  render();
})();
