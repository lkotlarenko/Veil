/* SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
   SPDX-License-Identifier: AGPL-3.0-or-later */
// The page of Scan: all documents, one document, or one page of it.

import { LOCALE, many, t } from '../../kit/i18n.js';
import { createDocument } from './document.js';
import { createEditor } from './editor.js';

/** @typedef {{ id: number, name: string, created: number, changed: number, pages: number, size: number, cover: string }} Listed */

const MANY = 8; // Documents after which a search helps.

/** @type {import('../../../web/static/shell/host.js').StartPage} */
export default function start(host) {
  const { h, fill, icon } = host;
  let search = '';
  const document_ = createDocument(host);
  const editor = createEditor(host);

  /** Photos without a document start a new one. @param {File[]} photos @param {boolean} [read] also recognise their text */
  const begin = async (photos, read) => {
    if (!photos.length) return;
    await host.attempt(async () => {
      const { document } = await host.api('create', { name: '' });
      host.go(`document/${document.id}`);
      await document_.add(document.id, photos, read);
    });
  };
  /** Photos of which only the words count. */
  const askForText = () => {
    const dialog = host.openDialog({ title: t('Extract text from a photo'), content: [
      h('p', { class: 'soft' }, t('Photograph a letter, a receipt or a page of a book, or choose photos that you have. Veil reads their text on this computer.')),
      document_.buttons(photos => { dialog.close(); return begin(photos, true); })] });
  };
  const extract = host.button({ label: t('Extract text from a photo'), icon: 'scan-text', onClick: askForText });
  const always = host.switchField({ label: t('Recognise text in new scans (OCR)'), help: t('In many languages, and only on this computer.'), checked: !!host.addon.values.read_text, onChange: checked => {
    void host.attempt(() => host.saveSettings({ read_text: checked })).then(done => { if (!done) always.input.checked = !checked; });
  } });
  const field = h('input', { class: 'input', type: 'search', placeholder: t('Search by name'), 'aria-label': t('Search by name'), autocomplete: 'off', data: { search: '' }, on: { input: () => { search = field.value.trim().toLowerCase(); draw(live.value() || []); } } });
  const finder = h('div', { class: 'search', hidden: true }, icon('search'), field);
  const list = h('ul', { class: 'scan-grid' });
  const status = h('p', { class: 'soft', role: 'status' });
  const all = h('div', { class: 'stack fill' },
    h('div', { class: 'stack stack-tight' }, h('h1', { tabIndex: -1 }, host.addon.name), h('p', { class: 'soft' }, host.addon.description)),
    h('section', { class: 'card stack fill' }, h('h2', {}, t('New document')),
      h('p', { class: 'soft' }, t('Put the paper on a table and photograph it. Veil finds its edges, makes it straight and takes the shadows out. The photos stay on your computer.')),
      document_.buttons(begin), h('div', { class: 'row' }, extract), always.element),
    h('section', { class: 'card stack fill' }, h('h2', {}, t('Your documents')), finder, status, list));
  const single = h('div', { class: 'stack fill', hidden: true });

  /** @param {Listed[]} documents */
  const draw = documents => {
    const shown = documents.filter(({ name }) => search.split(/\s+/).every(word => name.toLowerCase().includes(word)));
    finder.hidden = documents.length <= MANY && !search;
    fill(status, !documents.length ? [t('No documents yet.'), ' ', t('Photograph a page. Then copy its text, search for its words, or make a PDF of it.')] : shown.length ? many(shown.length, '{n} document', '{n} documents') : t('No matches.'));
    const focused = document.activeElement instanceof HTMLElement ? document.activeElement.dataset.document : undefined;
    fill(list, shown.map(item => h('li', {}, h('a', { class: 'scan-tile', href: `#/scan/document/${item.id}`, data: { document: item.id } },
      h('span', { class: 'scan-sheet' }, item.cover ? h('img', { class: 'private', src: item.cover, alt: '', loading: 'lazy' }) : icon('file-text')),
      h('strong', { class: 'cut' }, item.name),
      h('span', { class: 'soft small' }, `${many(item.pages, '{n} page', '{n} pages')} · ${new Date(item.changed * 1000).toLocaleDateString(LOCALE, { dateStyle: 'medium' })}`)))));
    if (focused) /** @type {HTMLElement | null} */ (list.querySelector(`[data-document="${focused}"]`))?.focus();
  };
  /** @type {import('../../../web/static/kit/live.js').Live<Listed[]>} */
  const live = host.live(async () => (all.hidden ? live.value() || [] : /** @type {Listed[]} */ ((await host.api('documents')).documents)), draw);

  const root = h('div', { class: 'tool scan', on: {
    dragover: (/** @type {DragEvent} */ event) => { if (event.dataTransfer?.types.includes('Files')) event.preventDefault(); },
    drop: (/** @type {DragEvent} */ event) => {
      if (!event.dataTransfer?.files.length) return;
      event.preventDefault();
      const photos = [...event.dataTransfer.files];
      const open = document_.open();
      if (open) void document_.add(open, photos); else void begin(photos);
    },
  } }, all, single);
  fill(host.root, root);

  return {
    show: async path => {
      const [, kind, id] = /^(document|page)\/(\d{1,15})(?:\/\d{1,15})?$/.exec(path) || [];
      editor.leave();
      document_.leave();
      all.hidden = !!id;
      single.hidden = !id;
      if (kind === 'document') { fill(single, document_.element); return document_.show(Number(id)); }
      if (kind === 'page') { fill(single, editor.element); return editor.show(Number(id)); }
      always.input.checked = !!host.addon.values.read_text;
      await live.reload();
      if (path === 'text') { host.focusElement(extract); askForText(); }
    },
    canClose: () => true,
    hide: () => { editor.leave(); document_.leave(); },
    receive: async files => {
      await host.attempt(async () => {
        const { document } = await host.api('create', { name: files.length === 1 ? files[0].name.replace(/\.[^.]+$/, '') : '' });
        await host.api('bring', { document: document.id, files: files.map(file => file.ref) });
        host.go(`document/${document.id}`);
        await document_.finish(document.id);
      });
    },
  };
}
