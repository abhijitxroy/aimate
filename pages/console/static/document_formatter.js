/* Local formatting preserves JSON tokens and checks Markdown rendering for changes. */
(() => {
  if (window.AiMateFeatures?.documentFormatter === false) return;
  const dialog = document.getElementById("documentFormatter");
  const open = document.getElementById("openDocumentFormatter");
  if (!dialog || !open) return;
  const form = dialog.querySelector("form");
  const input = form.elements.source;
  const output = form.elements.result;
  const message = dialog.querySelector("[role=status]");
  const copy = document.getElementById("copyDocumentFormat");
  const format = form.elements.language;
  const mermaid = format.querySelector('option[value="mermaid"]');
  const preview = document.getElementById("documentFormatterDiagram");
  const textResult = document.getElementById("documentFormatterTextResult");
  const submit = form.querySelector('[type="submit"]');
  const layout = window.AiMateAnswerLayout;
  const documents = window.AiMateDocumentExports;
  function addFormat(value) {
    if ([...format.options].some(option => option.value === value)) return;
    const item = documents?.formatFor(value);
    if (!item) return;
    const option = document.createElement("option");
    option.value = value;
    option.textContent = `${item.label} (.${item.ext})`;
    format.append(option);
  }
  if (documents) {
    for (const [value, item] of Object.entries(documents.formats)) if (!item.native) addFormat(value);
  }
  if (mermaid && layout) mermaid.hidden = false;
  const isDiagram = () => format.value === "mermaid" && !!layout;
  const isNativeDocument = () => !!documents?.formatFor(format.value)?.native;
  function showDocument(language, source) {
    const card = documents?.create(language, source);
    if (!card) return false;
    preview.replaceChildren(card);
    preview.hidden = false;
    return true;
  }

  function formatJson(source) {
    JSON.parse(source);
    // Format the original tokens so large integers, escapes, and repeated keys survive.
    const tokens = source.match(/"(?:\\.|[^"\\])*"|[{}[\]:,]|[^\s{}[\]:,]+/g);
    let depth = 0;
    let result = "";
    const newline = () => "\n" + "  ".repeat(depth);
    for (const [index, token] of tokens.entries()) {
      const previous = tokens[index - 1], next = tokens[index + 1];
      if (token === "{" || token === "[") {
        depth++;
        if (depth > 80) throw new Error("Nesting exceeds 80 levels.");
        result += token + (next === "}" || next === "]" ? "" : newline());
      } else if (token === "}" || token === "]") {
        depth--;
        result += (previous === "{" || previous === "[" ? "" : newline()) + token;
      } else if (token === ",") result += token + newline();
      else if (token === ":") result += ": ";
      else result += token;
      if (result.length > 250000) throw new Error("Formatted text exceeds 250,000 characters.");
    }
    return result;
  }

  function formatMarkdown(source) {
    const normalized = source.replace(/\r\n?/g, "\n");
    const cleaned = normalized.replace(/^(?:[ \t]*\n)+/, "").replace(/\n(?:[ \t]*\n){2,}/g, "\n\n");
    const renderer = window.markdownit("commonmark", {html: false});
    return renderer.render(source) === renderer.render(cleaned) ? cleaned : normalized;
  }

  function resetOutput() {
    output.value = "";
    copy.disabled = true;
    message.textContent = "";
    preview?.replaceChildren();
    if (preview) preview.hidden = true;
    if (textResult) textResult.hidden = isDiagram() || isNativeDocument();
    copy.hidden = isDiagram() || isNativeDocument();
    submit.textContent = isDiagram() ? "Preview workflow" : isNativeDocument() ? "Preview document" : "Format";
    input.placeholder = documents?.formatFor(format.value)?.source || "";
  }
  open.hidden = false;
  const mobile = document.querySelector('[data-menu-action="openDocumentFormatter"]');
  if (mobile) mobile.hidden = false;
  const serverFormats = new Set();
  open.onclick = () => {
    dialog.showModal(); input.focus();
    void api("/api/document-format").then(result => {
      for (const value of result.exports || []) addFormat(value);
      for (const option of format.options) {
        if (["yaml", "python"].includes(option.value) && result.formats.includes(option.value)) {
          serverFormats.add(option.value);
          option.hidden = false;
        }
      }
    }).catch(() => {});
  };
  form.addEventListener("input", resetOutput);
  form.onsubmit = async event => {
    event.preventDefault();
    resetOutput();
    if (!input.value.trim()) {
      message.textContent = "Paste some text to format.";
      return;
    }
    if (isDiagram()) {
      const source = input.value.trim();
      const fenced = source.match(/^(`{3,}|~{3,})mermaid[ \t]*\r?\n([\s\S]*?)\r?\n\1$/i);
      const diagram = layout.diagram(fenced?.[2] || source);
      if (!diagram) {
        message.textContent = "This workflow could not be drawn. Use a Mermaid flowchart or graph with supported nodes and arrows.";
        return;
      }
      preview.replaceChildren(diagram);
      preview.hidden = false;
      message.textContent = "Workflow ready.";
      return;
    }
    const source = input.value, language = format.value;
    if (isNativeDocument()) {
      message.textContent = showDocument(language, source) ? "Document preview ready." : "Enter a shorter document draft.";
      return;
    }
    try {
      if (serverFormats.has(language)) {
        submit.disabled = true;
        let response;
        try {
          response = await api("/api/document-format", {method: "POST", body: JSON.stringify({format: language, source})});
        } finally {
          submit.disabled = false;
        }
        if (!dialog.open || input.value !== source || format.value !== language) return;
        output.value = response.result;
      } else {
        output.value = language === "json" ? formatJson(source) : language === "markdown" ? formatMarkdown(source) : source;
      }
      copy.disabled = false;
      showDocument(language, output.value);
      message.textContent = output.value === source ? "No safe formatting changes needed." : "Formatted.";
    } catch (error) {
      if (dialog.open && input.value === source && format.value === language) {
        message.textContent = `Could not format this input. ${error.message}`;
      }
    }
  };
  copy.onclick = async () => {
    try {
      await navigator.clipboard.writeText(output.value);
      message.textContent = "Copied.";
    } catch {
      output.focus(); output.select();
      message.textContent = "Use your keyboard to copy the selected result.";
    }
  };
})();
