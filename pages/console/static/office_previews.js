(function () {
  if (window.AiMateFeatures?.officePreviews === false) return;
  const labels = {word: 'Section', sheet: 'Sheet', slides: 'Slide'};
  const make = (tag, text = '') => {
    const node = document.createElement(tag);
    node.textContent = text;
    return node;
  };

  function table(block) {
    const wrap = make('div');
    wrap.className = 'office-preview-grid';
    wrap.tabIndex = 0;
    wrap.setAttribute('role', 'region');
    wrap.setAttribute('aria-label', 'Attachment table');
    const grid = make('table');
    if (block.columns?.length) {
      const row = grid.createTHead().insertRow();
      for (const value of block.columns) {
        const cell = make('th', value);
        cell.scope = 'col';
        row.append(cell);
      }
    }
    const rows = grid.createTBody();
    for (const cells of block.rows) {
      const row = rows.insertRow();
      cells.forEach((value, i) => {
        const heading = i === 0 && block.columns?.length;
        const cell = make(heading ? 'th' : 'td', value);
        if (heading) cell.scope = 'row';
        row.append(cell);
      });
    }
    wrap.append(grid);
    return wrap;
  }

  function open(file, trigger) {
    const {kind, pages, partial} = file.office_preview;
    const unit = labels[kind];
    const cards = trigger.parentElement?.parentElement;
    const dialog = make('dialog');
    dialog.className = 'office-upload-preview';
    dialog.setAttribute('aria-label', `Preview ${file.name}`);
    const header = make('header');
    const close = make('button', '×');
    close.type = 'button';
    close.setAttribute('aria-label', 'Close preview');
    close.title = 'Close preview';
    close.onclick = () => dialog.close();
    header.append(make('h2', file.name), close);
    dialog.append(header);
    if (file.officeOriginal instanceof File) {
      const download = make('button', 'Download original');
      download.type = 'button';
      download.onclick = () => {
        const url = URL.createObjectURL(file.officeOriginal);
        const link = make('a');
        link.href = url;
        link.download = file.name;
        link.click();
        setTimeout(() => URL.revokeObjectURL(url), 1000);
      };
      dialog.append(download);
    }
    if (partial) {
      const note = make('p', 'Partial preview. Some content exceeded preview limits or could not be displayed.');
      note.className = 'hint';
      dialog.append(note);
    }
    const nav = make('label', unit);
    const select = make('select');
    nav.append(select);
    const body = make('section');
    body.className = 'office-preview-content';
    pages.forEach((page, index) => {
      const option = make('option', page.title || `${unit} ${index + 1}`);
      option.value = index;
      select.append(option);
    });
    function render() {
      body.replaceChildren();
      const page = pages[Number(select.value)];
      if (!page?.blocks.length) {
        body.append(make('p', 'No visible content to preview.'));
        return;
      }
      body.append(make('h3', page.title));
      for (const block of page.blocks) {
        if (block.role === 'table') body.append(table(block));
        else body.append(make(block.role === 'heading' ? 'h4' : 'p', block.text));
      }
    }
    select.addEventListener('change', render);
    if (pages.length > 1) dialog.append(nav);
    dialog.append(body);
    render();
    dialog.addEventListener('close', () => {
      dialog.remove();
      const target = trigger.isConnected ? trigger : [...(cards?.querySelectorAll('[data-office-preview]') || [])]
        .find(button => button.dataset.officePreview === trigger.dataset.officePreview);
      target?.focus({preventScroll: true});
    }, {once: true});
    document.body.append(dialog);
    dialog.showModal();
    close.focus();
  }

  window.AiMateOfficePreviews = Object.freeze({
    button(file) {
      if (!Object.hasOwn(labels, file.office_preview?.kind || '') || !Array.isArray(file.office_preview.pages)) return null;
      const trigger = make('button', 'Preview');
      trigger.type = 'button';
      trigger.dataset.officePreview = file.id || file.name;
      trigger.setAttribute('aria-label', `Preview ${file.name}`);
      trigger.onclick = () => open(file, trigger);
      return trigger;
    }
  });
})();
