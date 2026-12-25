/* Group workspace tools and provide a starting point for report drafts. */
(() => {
  if (window.AiMateFeatures?.utilities === false) return;
  const formatter = document.getElementById("openDocumentFormatter");
  const mobileFormatter = document.querySelector('[data-menu-action="openDocumentFormatter"]');
  const calculate = window.AiMateCalculator?.calculate;
  const hasFormatter = formatter && !formatter.hidden;

  const dialog = document.createElement("dialog");
  dialog.id = "utilitiesDialog";
  dialog.setAttribute("aria-labelledby", "utilitiesTitle");
  dialog.innerHTML = `
    <div class="dialog-head"><h2 id="utilitiesTitle">Utilities</h2><button class="close" type="button" aria-label="Close utilities">×</button></div>
    <div class="utility-tools">
      <button id="utilityFormatter" class="utility-tool" type="button">
        <span class="utility-mark" aria-hidden="true">{ }</span>
        <span class="utility-copy"><strong>Document formatter</strong><small>Format pasted text or preview a Mermaid workflow.</small></span>
        <span class="utility-arrow" aria-hidden="true">›</span>
      </button>
      <section id="utilityCalculator" class="utility-tool" aria-labelledby="utilityCalculatorTitle">
        <span class="utility-mark" aria-hidden="true">÷</span>
        <div class="utility-copy">
          <h3 id="utilityCalculatorTitle">Calculator</h3>
          <form><input id="utilityExpression" aria-label="Expression" maxlength="120" autocomplete="off" spellcheck="false" placeholder="(12 + 4) × 3" required><button class="utility-action" type="submit">Calculate</button></form>
          <output for="utilityExpression" aria-live="polite" hidden></output>
        </div>
      </section>
      <section id="utilityReports" class="utility-tool" aria-labelledby="utilityReportsTitle">
        <span class="utility-mark" aria-hidden="true"><svg width="19" height="19" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.7" stroke-linecap="round" stroke-linejoin="round"><path d="M14 3H6a1 1 0 0 0-1 1v16a1 1 0 0 0 1 1h12a1 1 0 0 0 1-1V8zM14 3v5h5M9 12h6m-6 4h6"/></svg></span>
        <div class="utility-copy">
          <h3 id="utilityReportsTitle">Reports</h3>
          <small>Draft a wiki-ready status report in your current chat.</small>
          <div class="utility-report-actions">
            <button class="utility-action" type="button" data-report-period="weekly">Weekly status report (WSR)</button>
            <button class="utility-action" type="button" data-report-period="monthly">Monthly status report (MSR)</button>
          </div>
          <small class="utility-report-status" role="status"></small>
        </div>
      </section>
    </div>`;
  document.body.append(dialog);
  if (window.AiMateMsrSetup) dialog.querySelector(".utility-report-actions").append(window.AiMateMsrSetup.launcher);
  if (window.AiMateCiSnapshots) dialog.querySelector(".utility-tools").append(window.AiMateCiSnapshots.launcher);
  if (window.AiMateIncidentCases) dialog.querySelector(".utility-tools").append(window.AiMateIncidentCases.launcher);
  const openFormatter = dialog.querySelector("#utilityFormatter");
  const calculator = dialog.querySelector("#utilityCalculator");
  openFormatter.hidden = !hasFormatter;
  calculator.hidden = !calculate;
  dialog.querySelector(".close").addEventListener("click", () => dialog.close());
  openFormatter.addEventListener("click", () => {
    dialog.close();
    formatter.click();
  });

  const reportStatus = dialog.querySelector(".utility-report-status");
  for (const button of dialog.querySelectorAll("[data-report-period]")) {
    button.addEventListener("click", () => {
      const field = document.getElementById("question");
      const style = document.getElementById("analysisStyle");
      const prompt = `Draft a ${button.dataset.reportPeriod} status report.`;
      const notes = field.value.replace(/^Draft a (?:weekly|monthly) status report\.(?:\n\n|$)/, "");
      const draft = notes ? `${prompt}\n\n${notes}` : prompt;
      if (draft.length > field.maxLength) {
        reportStatus.textContent = "Shorten the current draft to make room for the report prompt.";
        return;
      }
      field.value = draft;
      field.dispatchEvent(new Event("input", {bubbles: true}));
      style.value = "auto";
      dialog.close();
      field.focus({preventScroll: true});
      field.setSelectionRange(draft.length, draft.length);
    });
  }

  if (calculate) {
    const input = calculator.querySelector("input");
    const output = calculator.querySelector("output");
    input.addEventListener("input", () => { output.hidden = true; });
    calculator.querySelector("form").addEventListener("submit", event => {
      event.preventDefault();
      const result = calculate(input.value.trim().replace(/=$/, "").trim());
      output.textContent = result ?? "Enter a valid expression, such as (12 + 4) × 3.";
      output.classList.toggle("error", result === undefined);
      output.hidden = false;
    });
  }

  function addLauncher(original, id, mobile) {
    if (!original) return;
    const button = document.createElement("button");
    button.id = id;
    button.type = "button";
    const icon = original.querySelector("svg")?.cloneNode(true);
    if (icon) button.append(icon);
    const label = document.createElement("span");
    label.textContent = "Utilities";
    button.append(label);
    original.before(button);
    original.hidden = true;
    button.addEventListener("click", () => {
      if (mobile) document.getElementById("menuDialog")?.close();
      reportStatus.textContent = "";
      dialog.showModal();
    });
  }
  addLauncher(formatter, "openUtilities", false);
  addLauncher(mobileFormatter, "openMobileUtilities", true);
})();
