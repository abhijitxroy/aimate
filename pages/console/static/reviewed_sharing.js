window.AiMateReviewedSharing = (() => {
  const dialog = document.getElementById("reviewedSharingDialog");
  const draft = document.getElementById("reviewedSharingText");
  const confirm = document.getElementById("reviewedSharingConfirmed");
  const status = document.getElementById("reviewedSharingStatus");
  const copy = document.getElementById("reviewedSharingCopy");
  const download = document.getElementById("reviewedSharingDownload");
  let enabled = false, review = null, pending = false;

  function update() {
    draft.readOnly = pending || !review?.revision;
    confirm.disabled = draft.readOnly || !draft.value.trim();
    copy.disabled = download.disabled = confirm.disabled || !confirm.checked;
  }

  function clear() {
    review = null;
    pending = false;
    draft.value = "";
    confirm.checked = false;
    status.textContent = "";
    update();
  }

  async function open(selection) {
    if (!enabled || dialog.open) return;
    clear();
    const current = review = {selection};
    status.textContent = "Preparing selected text…";
    dialog.showModal();
    try {
      const result = await api("/api/reviewed-sharing", {method:"POST", body:JSON.stringify({selection})});
      if (review !== current) return;
      current.revision = result.revision;
      draft.value = result.text;
      status.textContent = result.redacted ? "Recognized credentials were redacted. Review the full text." : "";
    } catch (error) {
      if (review === current) status.textContent = error.message;
    } finally {
      if (review === current) update();
    }
  }

  async function finish(saveFile) {
    if (!review?.revision || copy.disabled) return;
    const current = review;
    const {selection, revision} = current;
    pending = true;
    status.textContent = "";
    update();
    try {
      const result = await api("/api/reviewed-sharing", {method:"POST", body:JSON.stringify({
        selection, revision, text:draft.value, confirmed:true
      })});
      if (review !== current || !dialog.open) return;
      if (result.redacted) {
        draft.value = result.text;
        confirm.checked = false;
        status.textContent = "Recognized credentials were redacted. Review and confirm the updated text.";
        return;
      }
      if (saveFile) downloadFile(result.text, "AiMate-reviewed-text.txt", "text/plain;charset=utf-8");
      else await navigator.clipboard.writeText(result.text);
      if (review === current) status.textContent = saveFile ? "Downloaded reviewed text." : "Copied reviewed text.";
    } catch (error) {
      if (review === current) status.textContent = error.message;
    } finally {
      if (review === current) { pending = false; update(); }
    }
  }

  draft.oninput = () => { confirm.checked = false; status.textContent = ""; update(); };
  confirm.onchange = update;
  copy.onclick = () => finish(false);
  download.onclick = () => finish(true);
  dialog.addEventListener("close", () => { if (!dialog.open) clear(); });

  function button(selection, className = "") {
    const action = element("button", className, "Review to share");
    action.type = "button";
    action.onclick = () => open(selection());
    return action;
  }

  return {
    configure(available) {
      enabled = available && window.AiMateFeatures?.reviewedSharing !== false;
      if (!enabled && dialog.open) dialog.close();
    },
    enabled: () => enabled,
    button,
    reset() { if (dialog.open) dialog.close(); clear(); }
  };
})();
