(() => {
  if (window.AiMateFeatures?.chatCompletion === false || window.AiMateFeatures?.chatCompletionAlerts === false) return;
  const unread = new Set(), running = new Set();
  const foreground = () => !document.hidden && document.hasFocus();
  const preferenceKey = "aimate.answerSound";
  let soundPreference = true;
  try { soundPreference = localStorage.getItem(preferenceKey) !== "off"; } catch {}
  const soundEnabled = () => soundPreference && window.AiMateFeatures?.chatCompletionSound !== false;
  let audio, nextChime = 0;

  const preferences = document.querySelector("#appearanceDialog .appearance-preferences");
  if (preferences && window.AiMateFeatures?.chatCompletionSound !== false) {
    const label = document.createElement("label");
    label.className = "check";
    const setting = document.createElement("input");
    setting.type = "checkbox";
    setting.checked = soundPreference;
    setting.addEventListener("change", event => {
      soundPreference = setting.checked;
      try { localStorage.setItem(preferenceKey, soundPreference ? "on" : "off"); } catch {}
      unlockSound(event);
    });
    label.append(setting, "Play a sound when an answer is ready");
    preferences.append(label);
  }

  function unlockSound(event) {
    if (!event.isTrusted || !soundEnabled() || audio?.state === "running") return;
    const Audio = window.AudioContext || window.webkitAudioContext;
    if (!Audio) return;
    try {
      audio ??= new Audio();
      if (audio.state === "suspended") void audio.resume().catch(() => {});
    } catch { /* Audio is optional. */ }
  }
  document.addEventListener("pointerdown", unlockSound, true);
  document.addEventListener("keydown", unlockSound, true);
  document.addEventListener("click", unlockSound, true);

  function chime() {
    if (!soundEnabled() || audio?.state !== "running") return;
    try {
      const start = Math.max(audio.currentTime, nextChime);
      for (const [frequency, offset] of [[660, 0], [880, .095]]) {
        const time = start + offset;
        const tone = audio.createOscillator(), volume = audio.createGain();
        tone.type = "sine";
        tone.frequency.value = frequency;
        volume.gain.setValueAtTime(.0001, time);
        volume.gain.exponentialRampToValueAtTime(.065, time + .02);
        volume.gain.exponentialRampToValueAtTime(.0001, time + .14);
        tone.connect(volume).connect(audio.destination);
        tone.onended = () => { tone.disconnect(); volume.disconnect(); };
        tone.start(time);
        tone.stop(time + .15);
      }
      nextChime = start + .28;
    } catch { /* Visual completion still works if audio fails. */ }
  }

  function paint(button) {
    const id = button.dataset.completionChat;
    const indicator = button.querySelector(".conversation-completion");
    const state = running.has(id) ? "loading" : unread.has(id) ? "complete" : "";
    const label = state === "loading" ? "AiMate is working" : state === "complete" ? "New completed reply" : "";
    indicator.dataset.state = state;
    indicator.hidden = !state;
    indicator.title = label;
    if (label) button.setAttribute("aria-description", label);
    else button.removeAttribute("aria-description");
  }

  function update(id) {
    for (const button of document.querySelectorAll("[data-completion-chat]")) {
      if (!id || button.dataset.completionChat === id) paint(button);
    }
  }

  window.AiMateChatCompletion = Object.freeze({
    attach(button, id) {
      button.dataset.completionChat = id;
      const dot = document.createElement("span");
      dot.className = "conversation-completion";
      dot.setAttribute("aria-hidden", "true");
      button.prepend(dot);
      paint(button);
    },
    start(id) {
      unread.delete(id);
      running.add(id);
      update(id);
    },
    stop(id) {
      if (running.delete(id)) update(id);
    },
    finish(id) {
      if (!running.delete(id)) return;
      unread.add(id);
      chime();
      update(id);
    },
    syncForeground() {
      document.documentElement.toggleAttribute("data-completion-foreground", foreground());
    },
    view(id) {
      if (foreground() && unread.delete(id)) update(id);
    },
    has: id => running.has(id) || unread.has(id),
    clear() {
      unread.clear();
      running.clear();
      update();
    },
  });
})();
