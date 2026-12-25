/* Animate measured list changes without delaying their actual state. */
(() => {
  if (window.AiMateFeatures?.uiMotion === false) return;
  const reducedMotion = matchMedia("(prefers-reduced-motion: reduce)");
  const active = new Map();
  reducedMotion.addEventListener("change", () => {
    if (reducedMotion.matches) active.forEach(animation => animation.cancel());
  });

  function resize(node, update, target = () => node) {
    if (!node?.animate || reducedMotion.matches || !node.getClientRects().length) {
      update();
      return;
    }
    const before = node.getBoundingClientRect().height;
    active.get(node)?.cancel();
    update();
    const next = target();
    if (!next) return;
    const after = next.getBoundingClientRect().height;
    if (Math.abs(after - before) < 1) return;
    const animation = next.animate(
      [{height: `${before}px`, overflow: "clip"}, {height: `${after}px`, overflow: "clip"}],
      {duration: 300, easing: "cubic-bezier(.22,.75,.24,1)"},
    );
    active.set(next, animation);
    const clean = () => { if (active.get(next) === animation) active.delete(next); };
    animation.addEventListener("finish", clean, {once: true});
    animation.addEventListener("cancel", clean, {once: true});
  }
  window.AiMateUiMotion = Object.freeze({resize});
})();
