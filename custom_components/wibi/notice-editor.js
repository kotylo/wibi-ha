/** Plain-text school notice editor. Tokens are atomic, non-editable inline elements. */
const tokens = /\{(?:child_name|arrival_time|pickup_time|day|header|footer|name)\}/g;

export class NoticeEditor {
  constructor(input, palette, changed) {
    this.input = input;
    this.palette = palette;
    this.changed = changed;
    this.value = "";
    // Keep the DOM selection in the editor while pressing an insertion/removal button.
    for (const element of [palette, input]) {
      element.addEventListener("mousedown", event => {
        if (event.target.closest("button")) event.preventDefault();
      });
    }
    palette.onclick = event => {
      const button = event.target.closest("button");
      if (button && !button.disabled) this.insert(button.textContent);
    };
    input.onclick = event => {
      if (!input.isContentEditable) return;
      const remove = event.target.closest("button");
      const chip = remove?.parentElement;
      if (!chip) return;
      const range = document.createRange();
      range.selectNode(chip);
      if (remove) this.replace(range, "");
    };
    input.onbeforeinput = event => {
      if (["insertParagraph", "insertLineBreak"].includes(event.inputType)) {
        event.preventDefault();
        this.insert("\n");
      } else if (event.inputType.startsWith("format")) {
        event.preventDefault();
      } else if (this.removeAdjacent(event.inputType)) {
        event.preventDefault();
      } else if (!event.isComposing && (event.inputType.startsWith("delete") || event.inputType === "insertText")) {
        // Browsers often leave non-editable placeholders at the edges of a selection,
        // so replace a selected span ourselves, placeholders included.
        const range = this.range();
        if (!range || range.collapsed) return;
        event.preventDefault();
        this.replace(range, event.inputType === "insertText" ? event.data ?? "" : "", { whole: true });
      }
    };
    input.onpaste = event => {
      event.preventDefault();
      this.insert(event.clipboardData.getData("text/plain").replace(/\r\n?/g, "\n"));
    };
    input.ondrop = event => event.preventDefault();
    // Keep the value current during IME composition (Android keyboards, voice typing) so an action
    // taken before the composition ends does not read stale text; only re-render once it ends.
    input.oninput = event => this.read(event.isComposing);
    input.oncompositionend = () => this.read();
    input.onfocus = input.onblur = () => this.refresh();
    input.onkeyup = input.onpointerup = () => {
      this.select();
      this.refresh();
    };
  }

  selection() {
    return this.input.getRootNode().getSelection?.() ?? window.getSelection();
  }

  range() {
    const selection = this.selection();
    if (!selection?.rangeCount) return null;
    const range = selection.getRangeAt(0);
    if (this.input.contains(range.commonAncestorContainer)) return this.snap(range);
    // Some browsers re-scope getRangeAt() to the shadow host.
    const composed = selection.getComposedRanges?.({ shadowRoots: [this.input.getRootNode()] })[0];
    if (!composed || !this.input.contains(composed.startContainer) || !this.input.contains(composed.endContainer)) return null;
    const inner = document.createRange();
    inner.setStart(composed.startContainer, composed.startOffset);
    inner.setEnd(composed.endContainer, composed.endOffset);
    return this.snap(inner);
  }

  /** Show a selection that touches a placeholder as covering all of it, so it can be deleted or replaced. */
  select() {
    const selection = this.selection();
    const raw = selection?.rangeCount ? selection.getRangeAt(0) : null;
    const range = this.range();
    if (!raw || !range || (raw.startContainer === range.startContainer && raw.startOffset === range.startOffset &&
      raw.endContainer === range.endContainer && raw.endOffset === range.endOffset)) return;
    selection.removeAllRanges();
    selection.addRange(range);
  }

  /** Widen a range that starts or ends inside a placeholder so the whole placeholder is covered. */
  snap(range) {
    const chip = node => (node.nodeType === Node.ELEMENT_NODE ? node : node.parentElement)?.closest(".chip");
    const start = chip(range.startContainer), end = chip(range.endContainer);
    if (!start && !end) return range;
    const wide = range.cloneRange();
    if (start && this.input.contains(start)) wide.setStartBefore(start);
    if (end && this.input.contains(end)) wide.setEndAfter(end);
    return wide;
  }

  offsets(range) {
    const prefix = range.cloneRange();
    prefix.selectNodeContents(this.input);
    prefix.setEnd(range.startContainer, range.startOffset);
    const start = prefix.toString().length;
    return [start, start + range.toString().length];
  }

  caret(offset) {
    const range = document.createRange();
    range.selectNodeContents(this.input);
    range.collapse(false);
    for (const node of this.input.childNodes) {
      const length = node.textContent.length;
      if (offset <= length) {
        if (node.nodeType === Node.TEXT_NODE) range.setStart(node, offset);
        else if (offset === 0) range.setStartBefore(node);
        else range.setStartAfter(node);
        range.collapse(true);
        break;
      }
      offset -= length;
    }
    const selection = this.selection();
    selection.removeAllRanges();
    selection.addRange(range);
  }

  insert(text) {
    const range = this.range();
    if (range && this.input.isContentEditable) this.replace(range, text);
  }

  /** Backspace or Delete next to a placeholder removes the whole placeholder; mobile keyboards skip it otherwise. */
  removeAdjacent(inputType) {
    const backward = /^delete\w*Backward$/.test(inputType);
    if (!backward && !/^delete\w*Forward$/.test(inputType)) return false;
    const range = this.range();
    if (!range?.collapsed || !this.input.isContentEditable) return false;
    const [at] = this.offsets(range);
    const token = backward
      ? this.value.slice(0, at).match(/\{\w+\}$/)?.[0]
      : this.value.slice(at).match(/^\{\w+\}/)?.[0];
    if (!token?.match(tokens)) return false;
    this.splice(backward ? at - token.length : at, backward ? at : at + token.length, "");
    return true;
  }

  replace(range, text, { whole = false } = {}) {
    let [start, end] = this.offsets(range);
    // A selection of all the wording can stop short of placeholders at either end; take them too.
    const edge = part => !part.replace(tokens, "").trim();
    if (whole && edge(this.value.slice(0, start)) && edge(this.value.slice(end))) {
      [start, end] = [0, this.value.length];
    }
    this.splice(start, end, text);
  }

  splice(start, end, text) {
    const next = this.value.slice(0, start) + text + this.value.slice(end);
    const found = next.match(tokens) ?? [];
    if (new Set(found).size !== found.length) return;
    this.render(next);
    this.input.focus();
    this.caret(start + text.length);
    this.changed();
  }

  read(composing = false) {
    const text = this.input.textContent;
    if (composing) {
      this.value = text;
      this.changed();
      return;
    }
    const range = this.range();
    const offset = range ? this.offsets(range)[1] : text.length;
    const found = text.match(tokens) ?? [];
    if (new Set(found).size !== found.length) {
      this.render(this.value);
      this.caret(Math.min(offset, this.value.length));
    } else if (found.length !== this.input.querySelectorAll(".chip").length) {
      this.render(text);
      this.caret(offset);
    } else {
      this.value = text;
    }
    this.changed();
  }

  render(text) {
    this.value = text;
    const parts = [];
    let start = 0;
    for (const match of text.matchAll(tokens)) {
      const chip = document.createElement("span");
      chip.className = "chip";
      chip.contentEditable = "false";
      chip.textContent = match[0];
      const remove = document.createElement("button");
      remove.type = "button";
      remove.tabIndex = -1;
      remove.setAttribute("aria-label", "Remove " + match[0]);
      chip.append(remove);
      parts.push(text.slice(start, match.index), chip);
      start = match.index + match[0].length;
    }
    this.input.replaceChildren(...parts, text.slice(start));
    this.refresh();
  }

  setFields(fields) {
    this.palette.replaceChildren(...fields.map(field => {
      const button = document.createElement("button");
      button.type = "button";
      button.textContent = "{" + field + "}";
      return button;
    }));
    this.refresh();
  }

  refresh() {
    const editing = this.input.getRootNode().activeElement === this.input &&
      this.input.isContentEditable && this.range()?.collapsed;
    for (const button of this.palette.children) {
      button.disabled = !editing || this.value.includes(button.textContent);
    }
  }
}
