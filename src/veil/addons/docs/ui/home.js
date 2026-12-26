/* SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
   SPDX-License-Identifier: AGPL-3.0-or-later */
// All documents and PDFs, with a search, folders and what begins something new.

import { LOCALE, many, t } from '../../kit/i18n.js';

/** @typedef {{ type: 'document' | 'paper', id: number, title: string, excerpt: string, folder: string, pinned: boolean, changed: number, version: number }} Row */

const PAUSE = 200;

/** @param {import('../../../web/static/shell/host.js').Host} host @param {{ open: (kinds: string[]) => void }} options */
export function createHome(host, { open }) {
  const { h, fill, icon, button } = host;
  let search = '';
  let folder = '';
  let shown = 1;
  /** @type {number | undefined} */
  let timer;
  const field = h('input', { class: 'input', type: 'search', placeholder: t('Search in all documents'), 'aria-label': t('Search in all documents'), autocomplete: 'off', data: { search: '' }, on: { input: () => {
    clearTimeout(timer);
    timer = setTimeout(() => { search = field.value.trim(); shown = 1; void live.reload(); }, PAUSE);
  } } });
  const filter = h('div', { class: 'row' });
  const list = h('ul', { class: 'list docs-list' });
  const status = h('p', { class: 'soft', role: 'status' });
  const more = button({ label: t('Show more'), onClick: () => { shown += 1; void live.reload(); } });
  const start = h('div', { class: 'docs-start' },
    [['plus', t('New document'), t('Write with headings, lists, tables and pictures'), () => host.go('document/new')], ['signature', t('Edit a PDF'), t('Add texts, pictures and signatures, or fill in a form'), () => open(['book'])], ['folder-open', t('Open a file'), t('Word, OpenDocument, web pages, Markdown and plain text'), () => open(['document', 'text', 'book'])]]
      .map(([sign, label, note, run]) => h('button', { type: 'button', class: 'card docs-begin', on: { click: /** @type {() => void} */ (run) } }, icon(String(sign)), h('strong', {}, String(label)), h('span', { class: 'soft small' }, String(note)))));

  /** @param {Row} row */
  const actions = async row => {
    const name = row.title || row.excerpt || t('Document');
    const paper = row.type === 'paper';
    const chosen = await host.choose(name, [{ value: 'pin', label: row.pinned ? t('Do not pin any more') : t('Pin to the top'), icon: row.pinned ? 'pin-off' : 'pin' }, ...(paper ? [] : [{ value: 'copy', label: t('Make a copy'), icon: 'copy' }]), ...(host.canShare && !paper ? [{ value: 'share', label: t('Share with somebody'), icon: 'share-2' }] : []), { value: 'remove', label: t('Delete'), icon: 'trash', danger: true }]);
    if (chosen === 'share') { await host.share('document', row.id, name); return; }
    if (chosen === 'remove' && !(await host.ask({ title: t`Delete “${name}”?`, text: paper ? t('This cannot be undone. The PDF from which you made it stays where it is.') : t('This cannot be undone.'), confirm: t('Delete') }))) return;
    await host.attempt(async () => {
      if (chosen === 'pin') await host.api(paper ? 'paper/save' : 'save', { id: row.id, version: row.version, pinned: !row.pinned });
      if (chosen === 'copy') await host.api('copy', { id: row.id });
      if (chosen === 'remove') await host.api('remove', { [paper ? 'papers' : 'documents']: [row.id] });
      await live.reload();
    });
  };
  /** @param {Row} item */
  const row = item => h('li', { class: 'docs-row' }, h('a', { class: 'docs-link', href: `#/docs/${item.type}/${item.id}`, data: { item: `${item.type}/${item.id}` } },
    icon(item.type === 'paper' ? 'file-stack' : 'file-pen-line'), h('span', { class: 'docs-words' },
      h('span', { class: 'row docs-name' }, item.pinned && icon('pin'), h('strong', { class: 'cut' }, item.title || item.excerpt || t('Document'))), item.title && item.excerpt && h('span', { class: 'soft cut' }, item.excerpt),
      h('span', { class: 'soft small' }, [item.type === 'paper' && 'PDF', new Date(item.changed * 1000).toLocaleDateString(LOCALE, { dateStyle: 'medium' }), item.folder].filter(Boolean).join(' · ')))),
  button({ label: t('More'), about: item.title || item.excerpt || t('Document'), icon: 'ellipsis', iconOnly: true, kind: 'quiet', onClick: () => { void actions(item); } }));

  const live = host.live(async () => {
    /** @param {number} from @returns {Promise<{ items: Row[], total: number, folders: { name: string, count: number }[] }>} */
    const part = from => host.api(`list?${new URLSearchParams({ search, folder, start: String(from) })}`);
    const found = await part(0);
    for (let count = 1; count < shown && found.items.length < found.total; count += 1) found.items.push(...(await part(found.items.length)).items);
    return found;
  }, ({ items, total, folders }) => {
    const focused = document.activeElement instanceof HTMLElement ? document.activeElement.dataset.item : undefined;
    fill(filter, (folders.length > 0 || folder) && button({ label: `${t('Folder')}: ${folder || t('all')}`, icon: 'folder', pressed: !!folder, onClick: async () => {
      const chosen = await host.choose(t('Folder'), [{ value: '', label: t('All') }, ...folders.map(({ name, count }) => ({ value: name, label: name, note: many(count, '{n} document', '{n} documents') }))], folder);
      if (chosen !== undefined) { folder = chosen; shown = 1; await live.reload(); }
      host.focusElement(filter.querySelector('button') || field);
    } }));
    fill(list, items.map(row));
    more.hidden = items.length >= total;
    fill(status, total ? many(total, '{n} document', '{n} documents') : search || folder ? t('Nothing matches.') : t('Nothing here yet. Begin a document, or open a file.'));
    if (focused) /** @type {HTMLElement | null} */ (list.querySelector(`[data-item="${focused}"]`))?.focus();
  });
  return {
    element: h('div', { class: 'stack fill' }, h('div', { class: 'stack stack-tight' }, h('h1', { tabIndex: -1 }, host.addon.name), h('p', { class: 'soft' }, host.addon.description)), start,
      h('section', { class: 'card stack fill' }, h('h2', {}, t('Your documents')), h('div', { class: 'search' }, icon('search'), field), filter, status, list, h('div', {}, more))),
    reload: () => live.reload(),
    folders: () => (live.value()?.folders || []).map(({ name }) => name),
  };
}
