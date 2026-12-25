/* Command result cards enhance escaped Markdown in assistant messages. */
window.AiMateCommandResults = Object.freeze({
  render(body) {
    if (body.dataset.answerRole !== "assistant" || window.AiMateFeatures?.commandResults === false) return;
    for (const quote of body.querySelectorAll("blockquote")) {
      const title = quote.firstElementChild;
      const first = title?.firstChild;
      const status = title?.lastElementChild;
      const marker = first?.nodeType === 3 && first.textContent.match(/^\[!RESULT\]\s*/);
      if (!marker || title.tagName !== "P" || !status?.matches(
        ".answer-tone-success,.answer-tone-info,.answer-tone-warning,.answer-tone-danger"
      )) continue;
      if (status !== title.lastChild || !status.textContent.trim() ||
          title.textContent.slice(marker[0].length, -status.textContent.length).trim() === "") continue;
      first.textContent = first.textContent.slice(marker[0].length);
      const card = document.createElement("section");
      card.className = "answer-command-result";
      const heading = document.createElement("h4");
      const header = document.createElement("header");
      status.remove();
      status.classList.add("answer-progress-status");
      heading.append(...title.childNodes);
      card.setAttribute("aria-label", heading.textContent.trim());
      header.append(heading, status);
      title.remove();
      card.append(header, ...quote.childNodes);
      quote.replaceWith(card);
    }
    for (const code of body.querySelectorAll(".answer-code .syntax-code")) {
      if (["powershell", "bash", "shell", "cmd", "bat", "zsh", "fish"].includes(code.dataset.language)) {
        code.closest(".answer-code").classList.add("answer-shell-code");
      }
    }
  }
});
