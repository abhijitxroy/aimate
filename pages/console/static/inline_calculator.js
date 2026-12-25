/* Optional local arithmetic for the Askbar and edited messages. */
(() => {
  "use strict";
  if (window.AiMateFeatures?.inlineCalculator === false) return;
  const help = document.querySelector("#inlineCalculatorHelp");
  if (help) help.hidden = false;

  function calculate(expression) {
    const normalized = expression.replaceAll("×", "*").replaceAll("÷", "/").replaceAll("−", "-");
    const tokens = normalized.match(/\d+(?:\.\d*)?|\.\d+|[()+*/-]/g) || [];
    if (tokens.join("") !== normalized.replace(/[ \t]/g, "")) return;
    let position = 0;
    let operationCount = 0;

    function factor() {
      const token = tokens[position++];
      if (token === "(") {
        const value = sum();
        return tokens[position++] === ")" ? value : NaN;
      }
      if (token === "-") return -factor();
      if (token === "+") return factor();
      return Number(token);
    }

    function product() {
      let value = factor();
      while (tokens[position] === "*" || tokens[position] === "/") {
        const operator = tokens[position++];
        const right = factor();
        value = operator === "*" ? value * right : value / right;
        operationCount++;
      }
      return value;
    }

    function sum() {
      let value = product();
      while (tokens[position] === "+" || tokens[position] === "-") {
        const operator = tokens[position++];
        const right = product();
        value = operator === "+" ? value + right : value - right;
        operationCount++;
      }
      return value;
    }

    const value = sum();
    if (operationCount && position === tokens.length && Number.isFinite(value)) {
      return String(Number(value.toPrecision(15)));
    }
  }

  function preview(value, end) {
    if (end < 2 || value[end - 1] !== "=") return;
    const line = value.slice(value.lastIndexOf("\n", end - 1) + 1, end - 1);
    const match = line.match(/[0-9.+\-−*/×÷() \t]+$/);
    if (!match) return;
    const prefix = line.slice(0, match.index);
    if (prefix && !prefix.endsWith("=") &&
        (/[%^]$/.test(prefix) || (!/^[ \t]/.test(match[0]) && !prefix.endsWith(":")))) return;
    const expression = match[0].trim();
    if (expression.length > 120) return;
    return calculate(expression);
  }

  window.AiMateCalculator = Object.freeze({ calculate, preview });
  const selector = "#question, .message-editor > textarea";
  const ghost = document.createElement("span");
  ghost.className = "inline-calculator-preview";
  ghost.setAttribute("aria-hidden", "true");
  ghost.hidden = true;
  document.body.append(ghost);

  function current(field) {
    if (!field?.matches?.(selector) || field.selectionStart !== field.selectionEnd) return;
    const result = preview(field.value, field.selectionEnd);
    if (result !== undefined && (!field.maxLength || field.maxLength < 0 ||
        field.value.length + result.length <= field.maxLength)) return result;
  }

  function textareaCaret(field) {
    const bounds = field.getBoundingClientRect();
    const style = getComputedStyle(field);
    const mirror = document.createElement("div");
    for (const property of ["font", "lineHeight", "letterSpacing", "padding", "border", "boxSizing",
      "tabSize", "wordBreak", "overflowWrap", "textIndent", "direction", "textAlign"]) {
      mirror.style[property] = style[property];
    }
    Object.assign(mirror.style, {position:"fixed",visibility:"hidden",left:`${bounds.left}px`,
      top:`${bounds.top}px`,width:`${field.clientWidth + parseFloat(style.borderLeftWidth) + parseFloat(style.borderRightWidth)}px`,
      whiteSpace:field.wrap === "off" ? "pre" : "pre-wrap"});
    mirror.textContent = field.value.slice(0, field.selectionEnd);
    const marker = document.createElement("span");
    marker.textContent = "\u200b";
    mirror.append(marker);
    document.body.append(mirror);
    const rect = marker.getBoundingClientRect();
    mirror.remove();
    return {right:rect.left - field.scrollLeft, top:rect.top - field.scrollTop};
  }

  function render() {
    const field = document.activeElement;
    const result = current(field);
    ghost.hidden = true;
    if (result === undefined) return;
    const bounds = field.getBoundingClientRect();
    const caret = field instanceof HTMLTextAreaElement ? textareaCaret(field) :
      window.AiMateRichComposer?.caretRect(field.selectionEnd);
    if (!caret || caret.top < bounds.top - 2 || caret.top >= bounds.bottom) return;
    ghost.textContent = result;
    ghost.style.font = getComputedStyle(field).font;
    ghost.style.top = `${caret.top}px`;
    ghost.style.left = `${caret.right}px`;
    ghost.hidden = false;
    if (ghost.getBoundingClientRect().right > bounds.right) {
      ghost.style.left = `${bounds.left + 4}px`;
      ghost.style.top = `${Math.min(bounds.bottom - ghost.offsetHeight, caret.top + ghost.offsetHeight)}px`;
    }
  }

  function insert(field, text) {
    const end = field.selectionEnd;
    if (field.maxLength > 0 && field.value.length + text.length > field.maxLength) return false;
    const native = field instanceof HTMLTextAreaElement;
    if (native && document.execCommand("insertText", false, text)) return true;
    field.setRangeText(text, end, end, "end");
    if (native) field.dispatchEvent(new Event("input", {bubbles:true}));
    return true;
  }

  document.addEventListener("keydown", event => {
    if (event.isComposing || event.defaultPrevented || event.ctrlKey || event.metaKey || event.altKey) return;
    const result = current(event.target);
    if (result === undefined) return;
    const commit = event.key === "Enter" && !event.shiftKey;
    const chain = /^[+*\/−×÷-]$/.test(event.key);
    if (!commit && !chain) return;
    event.preventDefault();
    event.stopImmediatePropagation();
    insert(event.target, result + (chain ? event.key : ""));
    render();
  }, true);

  document.addEventListener("beforeinput", event => {
    if (!event.cancelable || event.isComposing || event.inputType !== "insertText" || event.data !== " ") return;
    const result = current(event.target);
    if (result !== undefined && insert(event.target, ` ${result} `)) event.preventDefault();
  }, true);

  let frame;
  function schedule() {
    if (!frame) frame = requestAnimationFrame(() => { frame = null; render(); });
  }
  for (const event of ["input", "selectionchange", "select", "focusin", "focusout", "scroll"])
    document.addEventListener(event, schedule, true);
  window.addEventListener("resize", schedule);
})();
