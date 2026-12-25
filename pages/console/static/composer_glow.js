/* Local appearance preference, driven by the current conversation's Ask button state. */
(() => {
  "use strict";
  if (window.AiMateFeatures?.composerGlow === false) return;
  const form = document.querySelector("#chatForm");
  const ask = document.querySelector("#send");
  const appearance = document.querySelector("#appearanceDialog");
  if (!form || !ask || !appearance) return;
  const key = "aimate.composer.glow";
  const colourKey = key + ".colour";
  const savedColour = () => {
    try {
      const value = localStorage.getItem(colourKey);
      return /^#[0-9a-f]{6}$/i.test(value || "") ? value : null;
    } catch { return null; }
  };
  let customColour = savedColour();
  let enabled = true;
  try { enabled = localStorage.getItem(key) !== "false"; } catch {}
  const label = document.createElement("label");
  label.className = "composer-glow-setting";
  const toggle = document.createElement("input");
  toggle.type = "checkbox";
  toggle.id = "composerGlowToggle";
  toggle.checked = enabled;
  const copy = document.createElement("span");
  const title = document.createElement("strong");
  title.textContent = "Reply border light";
  const hint = document.createElement("small");
  hint.textContent = "A heartbeat travels around the Askbar while AiMate prepares a reply.";
  copy.append(title, hint);
  label.append(toggle, copy);
  const colourRow = document.createElement("div");
  colourRow.className = "composer-glow-colour";
  const colourLabel = document.createElement("label");
  colourLabel.textContent = "Heartbeat colour";
  colourLabel.htmlFor = "composerGlowColour";
  const colour = document.createElement("input");
  colour.type = "color"; colour.id = "composerGlowColour";
  const reset = document.createElement("button");
  reset.type = "button"; reset.textContent = "Default";
  reset.title = "Restore the theme's default red";
  colourRow.append(colourLabel, colour, reset);
  const preferences = document.createElement("div");
  preferences.className = "composer-glow-preferences";
  preferences.append(label, colourRow);
  appearance.querySelector(":scope > .hint").before(preferences);
  const heartbeat = document.createElementNS("http://www.w3.org/2000/svg", "svg");
  heartbeat.classList.add("composer-heartbeat");
  heartbeat.setAttribute("preserveAspectRatio", "none");
  heartbeat.setAttribute("aria-hidden", "true");
  heartbeat.setAttribute("focusable", "false");
  const fade = document.createElementNS(heartbeat.namespaceURI, "linearGradient");
  fade.id = "composer-heartbeat-fade";
  fade.setAttribute("gradientUnits", "userSpaceOnUse");
  for (const [offset, opacity] of [[0, 0], [.21, .62], [.4, 1], [.6, 1], [.79, .62], [1, 0]]) {
    const stop = document.createElementNS(heartbeat.namespaceURI, "stop");
    stop.setAttribute("offset", offset);
    stop.setAttribute("stop-opacity", opacity);
    if (opacity === 1) stop.classList.add("heartbeat-highlight");
    fade.append(stop);
  }
  const defs = document.createElementNS(heartbeat.namespaceURI, "defs");
  defs.append(fade);
  heartbeat.append(defs);
  const trace = document.createElementNS(heartbeat.namespaceURI, "g");
  trace.classList.add("heartbeat-trace");
  const path = document.createElementNS(heartbeat.namespaceURI, "path");
  path.setAttribute("vector-effect", "non-scaling-stroke");
  path.setAttribute("stroke", `url(#${fade.id})`);
  trace.append(path); heartbeat.append(trace);
  form.append(heartbeat);
  form.classList.add("composer-glow-ready");

  const reducedMotion = matchMedia("(prefers-reduced-motion: reduce)");
  const guide = document.createElementNS(heartbeat.namespaceURI, "path");
  const profile = [[-30, 0], [-21, 0], [-17, 2.5], [-12, 0], [-6, -4],
    [0, 11], [6, -7], [12, 2], [17, 0], [22, 1.5], [27, 0], [30, 0]];
  const sampleCount = 60;
  const speed = 112;
  const beatDuration = 4400;
  const envelope = [[0, .22], [.14, 1], [.23, .34], [.31, .79], [.43, .22], [1, .22]];
  let perimeter = 0, topCentre = 0, frame = 0, startedAt;

  function interpolate(points, position) {
    const index = points.findIndex(([x]) => x >= position);
    if (index <= 0) return points[0][1];
    const [left, from] = points[index - 1], [right, to] = points[index];
    const t = (position - left) / (right - left);
    return from + (to - from) * t * t * (3 - 2 * t);
  }
  const profileOffsets = Array.from({length: sampleCount + 1}, (_, index) =>
    interpolate(profile, index - sampleCount / 2));

  function drawWave(centre, strength) {
    if (!perimeter) return;
    const points = Array.from({length: sampleCount + 3}, (_, index) => {
      const distance = centre + index - 1 - sampleCount / 2;
      return guide.getPointAtLength((distance % perimeter + perimeter) % perimeter);
    });
    // Bend the entire wave along the edge. Each sample uses its own local normal.
    const commands = profileOffsets.map((height, index) => {
      const {x, y} = points[index + 1];
      const dx = points[index + 2].x - points[index].x;
      const dy = points[index + 2].y - points[index].y;
      const amplitude = height * strength / (Math.hypot(dx, dy) || 1);
      return `${index ? "L" : "M"}${(x + dy * amplitude).toFixed(2)} ${(y - dx * amplitude).toFixed(2)}`;
    });
    const start = points[1], end = points[sampleCount + 1];
    fade.setAttribute("x1", start.x.toFixed(2));
    fade.setAttribute("y1", start.y.toFixed(2));
    fade.setAttribute("x2", end.x.toFixed(2));
    fade.setAttribute("y2", end.y.toFixed(2));
    path.setAttribute("d", commands.join(""));
  }

  function resizeWave() {
    const width = form.clientWidth, height = form.clientHeight;
    if (!width || !height) return;
    const style = getComputedStyle(form);
    const halfBorder = parseFloat(style.borderLeftWidth) / 2;
    const inset = 16 - halfBorder, right = width + 16 + halfBorder, bottom = height + 16 + halfBorder;
    const radius = Math.max(0, Math.min(parseFloat(style.borderTopLeftRadius) - halfBorder, width / 2, height / 2));
    const arc = `A${radius} ${radius} 0 0 1`;
    guide.setAttribute("d", `M${inset + radius} ${inset}H${right - radius}${arc} ${right} ${inset + radius}`
      + `V${bottom - radius}${arc} ${right - radius} ${bottom}`
      + `H${inset + radius}${arc} ${inset} ${bottom - radius}`
      + `V${inset + radius}${arc} ${inset + radius} ${inset}Z`);
    perimeter = guide.getTotalLength();
    topCentre = width / 2 - radius;
    heartbeat.setAttribute("viewBox", `0 0 ${width + 32} ${height + 32}`);
    if (!frame) drawWave(topCentre, .72);
  }

  function animateWave(timestamp) {
    startedAt ??= timestamp;
    const elapsed = timestamp - startedAt;
    drawWave(topCentre + elapsed * speed / 1000, interpolate(envelope, elapsed % beatDuration / beatDuration));
    frame = requestAnimationFrame(animateWave);
  }

  function updateMotion() {
    const active = form.classList.contains("composer-generating");
    if (active && !reducedMotion.matches) {
      if (!frame) frame = requestAnimationFrame(animateWave);
      return;
    }
    cancelAnimationFrame(frame);
    frame = 0;
    startedAt = undefined;
    if (active) drawWave(topCentre, .72);
  }
  reducedMotion.addEventListener("change", updateMotion);
  function refreshColour() {
    if (customColour) form.style.setProperty("--composer-activity-color", customColour);
    else form.style.removeProperty("--composer-activity-color");
    colour.value = getComputedStyle(form).getPropertyValue("--composer-activity-color").trim() || "#ff5874";
  }
  colour.addEventListener("input", () => {
    customColour = colour.value;
    try { localStorage.setItem(colourKey, customColour); } catch {}
    refreshColour();
  });
  reset.addEventListener("click", () => {
    customColour = null;
    try { localStorage.removeItem(colourKey); } catch {}
    refreshColour();
  });
  new ResizeObserver(resizeWave).observe(form);
  new MutationObserver(refreshColour).observe(document.documentElement,
    {attributes: true, attributeFilter: ["data-theme"]});
  resizeWave(); refreshColour();
  function refresh() {
    form.classList.toggle("composer-generating",
      enabled && ask.type === "button" && document.visibilityState !== "hidden");
    updateMotion();
  }
  toggle.addEventListener("change", () => {
    enabled = toggle.checked;
    try { localStorage.setItem(key, String(enabled)); } catch {}
    refresh();
  });
  new MutationObserver(refresh).observe(ask, {attributes: true, attributeFilter: ["type"]});
  document.addEventListener("visibilitychange", refresh);
  window.addEventListener("storage", event => {
    if (event.key !== key && event.key !== colourKey && event.key !== null) return;
    try { enabled = localStorage.getItem(key) !== "false"; } catch { return; }
    customColour = savedColour(); refreshColour();
    toggle.checked = enabled;
    refresh();
  });
  refresh();
})();
