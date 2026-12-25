/* Preview and download local document drafts. No HTML in a draft is executed. */
(() => {
  if (window.AiMateFeatures?.documentExports === false) return;
  const formats = {
    docx: {label: "Word", ext: "docx", source: "Markdown headings, paragraphs and tables", native: true},
    xlsx: {label: "Excel", ext: "xlsx", source: "Comma-separated rows with a header row", native: true, grid: true},
    pptx: {label: "PowerPoint", ext: "pptx", source: "One Markdown heading per slide, followed by short bullets", native: true},
    pdf: {label: "PDF", ext: "pdf", source: "Markdown headings, paragraphs and tables", native: true},
    markdown: {label: "Markdown", ext: "md", mime: "text/markdown"},
    json: {label: "JSON", ext: "json", mime: "application/json", code: "json"},
    yaml: {label: "YAML", ext: "yml", mime: "application/yaml", code: "yaml"},
    wiki: {label: "Confluence Wiki", ext: "wiki", mime: "text/plain", source: "Confluence wiki markup"},
    csv: {label: "CSV", ext: "csv", mime: "text/csv", source: "Comma-separated rows", grid: true},
    tsv: {label: "TSV", ext: "tsv", mime: "text/tab-separated-values", source: "Tab-separated rows", grid: true},
    txt: {label: "Plain text", ext: "txt", mime: "text/plain", source: "Plain text", code: "text"},
    webpage: {label: "HTML document", ext: "html", mime: "text/html", source: "Markdown for a standalone HTML document"},
  };
  const aliases = {md: "markdown", yml: "yaml", confluence: "wiki"};
  const svgNS = "http://www.w3.org/2000/svg";
  let previewId = 0;
  const icons = {
    hide: "m3 3 18 18M10 6c5-1 9 2 12 6a19 19 0 0 1-3 3M6 7a22 22 0 0 0-4 5c3 5 8 7 12 6",
    show: "M2 12s3.5-6 10-6 10 6 10 6-3.5 6-10 6-10-6-10-6Zm13 0a3 3 0 1 1-6 0 3 3 0 0 1 6 0Z",
    copy: "M8 8h12v12H8zM16 4H4v12",
    download: "M12 3v12m-4-4 4 4 4-4M4 15v5h16v-5",
    expand: "M9 4H4v5m11-5h5v5M4 15v5h5m11-5v5h-5",
    restore: "M4 9h5V4m11 5h-5V4M4 15h5v5m11-5h-5v5",
  };

  function formatFor(language) {
    const name = Object.hasOwn(aliases, language) ? aliases[language] : language;
    return Object.hasOwn(formats, name) ? formats[name] : null;
  }

  function iconButton(label, name, button = element("button", "diagram-icon")) {
    const svg = document.createElementNS(svgNS, "svg"), path = document.createElementNS(svgNS, "path");
    for (const [key, value] of Object.entries({width: 17, height: 17, viewBox: "0 0 24 24", fill: "none",
      stroke: "currentColor", "stroke-width": 1.85, "stroke-linecap": "round", "stroke-linejoin": "round", "aria-hidden": true})) {
      svg.setAttribute(key, value);
    }
    path.setAttribute("d", icons[name]);
    svg.append(path);
    button.type = "button";
    button.title = label;
    button.setAttribute("aria-label", label);
    button.replaceChildren(svg);
    return button;
  }

  function delimitedRows(source, separator) {
    const rows = [];
    let row = [];
    const fields = new RegExp(`(?:"((?:[^"]|"")*)"|([^"${separator}\\r\\n]*))(${separator}|\\r\\n?|\\n|$)`, "gy");
    while (fields.lastIndex < source.length) {
      const match = fields.exec(source);
      if (!match || !match[0].length) throw new Error("Check the quoting and separators in these rows.");
      row.push(match[1] === undefined ? match[2] : match[1].replaceAll('""', '"'));
      if (match[3] === separator && fields.lastIndex === source.length) row.push("");
      if (match[3] !== separator || fields.lastIndex === source.length) {
        rows.push(row);
        row = [];
      }
      if (rows.length > 2000 || row.length > 80 || (rows.at(-1)?.length || 0) > 80) {
        throw new Error("Use up to 2,000 rows and 80 columns.");
      }
    }
    return rows;
  }

  function gridView(rows, body) {
    const scroll = element("div", "answer-table answer-table-modern");
    scroll.tabIndex = 0;
    scroll.setAttribute("aria-label", "Document data preview");
    const table = element("table");
    const head = table.createTHead().insertRow(), tbody = table.createTBody();
    rows.slice(0, 40).forEach((values, index) => {
      const row = index ? tbody.insertRow() : head;
      for (const value of values.slice(0, 16)) row.append(element(index ? "td" : "th", "", value));
    });
    if (rows.length > 40 || rows.some(row => row.length > 16)) {
      body.append(element("p", "hint", "Preview shows up to 40 rows and 16 columns. The download includes all data."));
    }
    scroll.append(table);
    body.append(scroll);
  }

  function wikiMarkdown(source) {
    const lines = source.split(/\r?\n/);
    return lines.map(line => {
      if (line.startsWith("||") && line.endsWith("||")) {
        const headings = line.slice(2, -2).split("||");
        return `|${headings.join("|")}|\n|${headings.map(() => "---").join("|")}|`;
      }
      return line.replace(/^# /, "1. ")
        .replace(/^h([1-6])\.\s+/i, (_, rank) => `${"#".repeat(Number(rank))} `);
    }).join("\n");
  }

  function groupSlides(body) {
    let slide;
    for (const child of [...body.children]) {
      if (!slide || child.matches("h1, h2")) {
        slide = element("section", "document-preview-slide");
        body.append(slide);
      }
      slide.append(child);
    }
  }

  function create(language, source) {
    const format = formatFor(language);
    if (!format || !source.trim() || source.length > 30000) return null;
    const figure = element("figure", "answer-diagram answer-document");
    const body = element("div", "body document-preview");
    const feedback = element("p", "document-preview-status hint");
    feedback.setAttribute("role", "status");
    feedback.hidden = true;
    function report(message) {
      feedback.textContent = message;
      feedback.hidden = !message;
    }
    const toolbar = element("div", "code-toolbar");
    const actions = element("div", "answer-diagram-actions");
    const toggle = iconButton("Hide preview", "hide");
    body.id = `document-preview-${++previewId}`;
    toggle.setAttribute("aria-controls", body.id);
    toggle.setAttribute("aria-expanded", "true");
    function show(visible) {
      body.hidden = !visible;
      toggle.setAttribute("aria-expanded", String(visible));
      iconButton(visible ? "Hide preview" : "Show preview", visible ? "hide" : "show", toggle);
    }
    toggle.onclick = () => show(body.hidden);

    let rows;
    try {
      if (format.grid) {
        rows = delimitedRows(source, format.ext === "tsv" ? "\t" : ",");
        gridView(rows, body);
      } else if (format.code) {
        const pre = element("pre"), code = element("code", "", source);
        highlightCodeElement(code, format.code);
        pre.append(code);
        body.append(pre);
      } else {
        renderAnswer(body, format.ext === "wiki" ? wikiMarkdown(source) : source);
        if (format.ext === "pptx") groupSlides(body);
      }
    } catch (error) {
      body.replaceChildren(element("pre", "", source));
      report(error.message);
    }
    const copy = iconButton("Copy source", "copy");
    copy.onclick = async () => {
      try { await navigator.clipboard.writeText(source); report("Copied source."); }
      catch { report("Could not copy source."); }
    };
    const download = iconButton(`Download ${format.label} (.${format.ext})`, "download");
    download.classList.add("diagram-download");
    download.onclick = async () => {
      download.disabled = true;
      report("");
      try {
        const filename = `AiMate-document.${format.ext}`;
        if (format.native) {
          const response = await api("/api/document-format", {stream: true, method: "POST",
            body: JSON.stringify({export: format.ext, source})});
          downloadFile(await response.blob(), filename, response.headers.get("Content-Type"));
        } else {
          if (format.ext === "json") JSON.parse(source);
          if (format.grid && !rows) throw new Error("Check the formatting of these rows.");
          if (rows?.some(row => row.some(value => /^[\s\uFEFF]*[=+@-]/.test(value) && !/^-\d+(?:\.\d+)?$/.test(value)))) {
            throw new Error("This file contains spreadsheet expressions. Use Excel export to keep those cells as text.");
          }
          const content = format.ext === "html" ? '<!doctype html><meta charset="utf-8"><title>AiMate document</title>' + answerMarkdown.render(source) : source;
          downloadFile(content, filename, `${format.mime};charset=utf-8`);
        }
      } catch (error) { report(`Download failed. ${error.message}`); }
      finally { download.disabled = false; }
    };

    const maximize = iconButton("Maximize preview", "expand");
    maximize.setAttribute("aria-haspopup", "dialog");
    maximize.onclick = () => {
      const current = figure.closest("dialog.document-preview-viewer");
      if (current) { current.close(); return; }
      const placeholder = element("div");
      placeholder.setAttribute("aria-hidden", "true");
      placeholder.style.height = `${figure.offsetHeight}px`;
      figure.before(placeholder);
      const viewer = element("dialog", "diagram-viewer document-preview-viewer");
      viewer.setAttribute("aria-label", `Expanded ${format.label} preview`);
      show(true);
      iconButton("Restore preview", "restore", maximize);
      maximize.removeAttribute("aria-haspopup");
      viewer.append(figure);
      document.body.append(viewer);
      viewer.addEventListener("close", () => {
        iconButton("Maximize preview", "expand", maximize);
        maximize.setAttribute("aria-haspopup", "dialog");
        if (placeholder.isConnected) placeholder.replaceWith(figure);
        viewer.remove();
        maximize.focus({preventScroll: true});
      }, {once: true});
      viewer.showModal();
      maximize.focus({preventScroll: true});
    };
    actions.append(toggle, copy, download, maximize);
    toolbar.append(element("span", "", `${format.label} · .${format.ext}`), actions);
    figure.append(toolbar, body, feedback);
    return figure;
  }

  let checkWikiDestination = null;

  function configureWikiDestination(check) {
    checkWikiDestination = check;
  }

  function destinationCheck() {
    const details = element("details");
    const form = element("form");
    const label = element("label", "", "Wiki page ID");
    const ident = element("input");
    ident.inputMode = "numeric";
    ident.required = true;
    ident.pattern = "[1-9][0-9]{0,19}";
    ident.maxLength = 20;
    label.append(ident);
    const submit = element("button", "", "Check page");
    submit.type = "submit";
    const result = element("p", "hint");
    result.setAttribute("role", "status");
    ident.oninput = () => { result.textContent = ""; };
    form.onsubmit = async (event) => {
      event.preventDefault();
      if (submit.disabled || !checkWikiDestination) return;
      const pageId = ident.value;
      submit.disabled = true;
      result.textContent = "Checking Wiki page…";
      try {
        const page = await checkWikiDestination(pageId);
        if (ident.value === pageId) result.textContent = `${page.title} · ${page.space} · Read access verified`;
      } catch (error) {
        if (ident.value === pageId) result.textContent = error.message;
      } finally {
        submit.disabled = false;
      }
    };
    form.append(label, submit, result);
    details.append(element("summary", "", "Check Wiki destination"), form);
    return details;
  }

  function periodNote(period) {
    if (!period) return null;
    return element("p", "hint msr-report-period",
      `Reporting month ${period.reporting_month} · As of ${period.as_of_date} · Evidence through ${period.effective_cutoff} (${period.time_zone})`);
  }

  function reportAction(message, style, conversation, period) {
    if (window.AiMateFeatures?.statusReportPreview === false ||
        !["weekly-status", "monthly-status"].includes(style) ||
        !message.text.trim() || message.root.querySelector(".wiki-report-preview")) return;
    const trigger = element("button", "message-action wiki-report-preview", "Preview Wiki draft");
    const dateNote = periodNote(period);
    if (dateNote) message.body.before(dateNote);
    trigger.type = "button";
    trigger.setAttribute("aria-haspopup", "dialog");
    trigger.onclick = () => {
      const title = style === "weekly-status" ? "Weekly Wiki draft" : "Monthly Wiki draft";
      const dialog = element("dialog", "document-preview-viewer");
      dialog.setAttribute("aria-label", title);
      const header = element("div", "dialog-head");
      const close = element("button", "close", "×");
      close.type = "button";
      close.setAttribute("aria-label", "Close preview");
      close.onclick = () => dialog.close();
      header.append(element("h2", "", title), close);
      const body = element("div", "body document-preview");
      renderAnswer(body, message.text);
      if (period) body.prepend(periodNote(period));
      const copy = element("button", "", "Copy Wiki Markdown");
      copy.type = "button";
      const status = element("p", "hint");
      status.setAttribute("role", "status");
      copy.onclick = async () => {
        try {
          await navigator.clipboard.writeText(message.text);
          status.textContent = "Wiki draft copied.";
        } catch {
          status.textContent = "Could not copy the draft.";
        }
      };
      const download = element("button", "", "Download Wiki Markdown");
      download.type = "button";
      download.onclick = () => downloadFile(message.text, "AiMate-status-report.md", "text/markdown;charset=utf-8");
      const actions = element("div", "action-buttons");
      actions.append(copy, download);
      dialog.append(header, body, actions, status);
      if (checkWikiDestination) dialog.append(destinationCheck());
      const publishing = window.AiMateWikiReportPublish?.build(message, style, conversation);
      if (publishing) dialog.append(publishing);
      document.body.append(dialog);
      dialog.addEventListener("close", () => {
        dialog.remove();
        if (trigger.isConnected) trigger.focus({preventScroll: true});
      }, {once: true});
      dialog.showModal();
    };
    message.root.querySelector(".message-actions")?.append(trigger);
  }
  window.AiMateDocumentExports = Object.freeze({create, formats, formatFor, reportAction, periodNote, configureWikiDestination});
})();
