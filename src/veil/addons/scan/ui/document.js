/* SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
   SPDX-License-Identifier: AGPL-3.0-or-later */
// One document: photos come in, become pages one after another, and leave as a PDF.

import { bare, many, t } from '../../kit/i18n.js';
import { openPhoto, pack, pixels } from './engine.js';
import { WHOLE } from './find.js';
import { blackSheet, jpegSheet, makePdf, paperSize } from './pdf-file.js';
import { textLayer } from './text-layer.js';
import { createText } from './text.js';

/**
 * @typedef {import('./flatten.js').Recipe} Recipe
 * @typedef {{ id: number, document: number, place: number, version: number, size: number, recipe: Recipe | null, addresses: { photo: string, page: string, small: string }, text?: '' | 'old' | 'ready', read?: number }} Page
 * ``text`` says whether the text of a page was read, and whether the page was changed since then.
 * @typedef {{ id: number, name: string, created: number, changed: number }} Document
 * @typedef {{ document: Document, pages: Page[] }} State
 */

export const EDGE = 2800; // The longer side of a finished page. A sheet of A4 has 240 dots for each inch then.

/** Make a page out of its photo. @param {import('../../../web/static/shell/host.js').Host} host @param {Page} page @param {import('./flatten.js').Look} look @returns {Promise<boolean>} whether paper was found */
async function finishPage(host, page, look) {
  const photo = await openPhoto(page.addresses.photo);
  try {
    const corners = await photo.find();
    const recipe = { corners: corners || WHOLE, look: corners ? look : 'photo', turn: 0 };
    await sendResult(host, page, recipe, await pack(await photo.make(/** @type {Recipe} */ (recipe), EDGE)));
    return !!corners;
  } finally { photo.close(); }
}

/** @param {import('../../../web/static/shell/host.js').Host} host @param {Page} page @param {Recipe} recipe @param {Blob} result */
export const sendResult = (host, page, recipe, result) => host.upload('result', { page: String(page.id), version: String(page.version), recipe: JSON.stringify(recipe) }, result, () => {}, new AbortController().signal);

/** @param {import('../../../web/static/shell/host.js').Host} host */
export function createDocument(host) {
  const { h, fill, button } = host;
  let open = 0;
  let working = false;

  /** Buttons for new photos. Phones open their camera at once. @param {(photos: File[]) => unknown} use */
  const buttons = use => {
    const input = (/** @type {boolean} */ camera) => {
      const field = h('input', { type: 'file', accept: 'image/*', multiple: !camera, hidden: true, 'aria-label': camera ? t('Photo') : t('Photos'), on: { change: () => { const photos = [...field.files || []]; field.value = ''; void use(photos); } } });
      if (camera) field.setAttribute('capture', 'environment');
      return field;
    };
    const [camera, photos] = [input(true), input(false)];
    const touch = matchMedia('(pointer: coarse)').matches;
    const take = touch && button({ label: t('Take a photo'), icon: 'camera', kind: 'primary', first: true, onClick: () => camera.click() });
    return h('div', { class: 'row' }, take, button({ label: t('Choose photos'), icon: 'images', kind: touch ? '' : 'primary', first: !touch, onClick: () => { void host.openFiles(photos); } }), camera, photos);
  };

  const title = h('h1', { tabIndex: -1 });
  const status = h('p', { class: 'soft', role: 'status' });
  const progress = h('div', { class: 'stack stack-tight fill', role: 'status' });
  const finish = button({ label: t('Finish the photos'), icon: 'wand-sparkles', onClick: () => finishAll(open) });
  const pdf = button({ label: t('Make a PDF'), icon: 'file-stack', kind: 'primary', onClick: () => makeFile(false) });
  const read = button({ label: t('Extract text'), icon: 'scan-text', onClick: () => text.open() });
  const pictures = button({ label: t('Use the pictures'), icon: 'send', onClick: async () => {
    const state = live.value();
    if (state) await host.sendTo(state.pages.map((page, at) => ({ id: page.id, name: bare(t`${state.document.name}, page ${at + 1}.jpg`), kind: 'image', size: page.size, thumb: page.addresses.small })));
  } });
  const rename = button({ label: t('Rename'), icon: 'pencil', iconOnly: true, onClick: () => host.askText({ title: t('Rename the document'), label: t('Name'), value: live.value()?.document.name || '', confirm: t('Rename'), maxLength: 120 }, async name => { await host.api('rename', { id: open, name }); await live.reload(); }) });
  const remove = button({ label: t('Delete the document'), icon: 'trash', iconOnly: true, kind: 'danger', onClick: async () => {
    const state = live.value();
    if (!state || !await host.ask({ title: t`Delete “${state.document.name}”?`, text: t('All its pages and photos are deleted. This cannot be undone.'), confirm: t('Delete') })) return;
    const id = open;
    open = 0; // The news about it are not news here.
    if (await host.attempt(() => host.api('remove', { ids: [id] }))) host.go(''); else open = id;
  } });
  /** @param {Page} page @param {number} at */
  const row = (page, at) => [
    h('a', { class: 'scan-page', href: `#/scan/page/${page.id}`, 'aria-label': t`Page ${at + 1}, change` },
      h('span', { class: 'scan-sheet' }, h('img', { class: 'private', src: page.addresses.small, alt: '', loading: 'lazy' })),
      h('span', { class: 'stack stack-none' }, h('strong', {}, t`Page ${at + 1}`), h('span', { class: 'soft small' }, page.version ? t('Touch to change') : t('Photo only so far')))),
    button({ label: t`Delete page ${at + 1}`, icon: 'trash', iconOnly: true, kind: 'quiet', onClick: async () => {
      if (await host.ask({ title: t`Delete page ${at + 1}?`, text: t('The page and its photo are deleted.'), confirm: t('Delete') })) await host.attempt(async () => { await host.api('remove-page', { id: page.id }); await live.reload(); });
      host.focusElement(title);
    } })];
  /** @type {ReturnType<typeof host.createOrder<Page>>} */
  const order = host.createOrder({ label: t('Pages'), name: page => t`page ${(live.value()?.pages.findIndex(item => item.id === page.id) ?? 0) + 1}`, row, changed: async pages => {
    await host.attempt(async () => { await host.api('order', { id: open, pages: pages.map(page => page.id) }); await live.reload(); });
  } });
  order.element.classList.add('scan-pages');
  const fileName = (/** @type {string} */ ending) => `${(live.value()?.document.name || '').replace(/[\\/:*?"<>|\s]+/g, ' ').trim() || t('Scan')}.${ending}`;
  const text = createText(host, { state: () => (live.value()?.document.id === open ? live.value() : null), searchable: () => makeFile(true), fileName });
  const element = h('div', { class: 'stack fill' },
    h('div', {}, button({ label: t('All documents'), icon: 'arrow-left', kind: 'quiet', onClick: () => host.go('') })),
    h('div', { class: 'row' }, title, rename, remove),
    h('section', { class: 'card stack fill' }, h('h2', {}, t('Add pages')), buttons(photos => add(open, photos)), progress),
    h('section', { class: 'card stack fill' }, h('div', { class: 'row row-apart' }, h('h2', {}, t('Pages')), status), order.element, h('div', { class: 'row' }, pdf, read, pictures, finish)),
    text.element);

  const live = host.live(async () => (open ? /** @type {State} */ (await host.api(`document?id=${open}`)) : null), state => {
    if (!state || state.document.id !== open) return;
    fill(title, state.document.name);
    fill(status, state.pages.length ? many(state.pages.length, '{n} page', '{n} pages') : t('No pages yet.'));
    order.set(state.pages);
    pdf.hidden = pictures.hidden = read.hidden = !state.pages.length;
    pictures.disabled = !host.canSend(['image']);
    finish.hidden = working || state.pages.every(page => page.version);
    void host.attempt(() => text.show(state));
  });

  /**
   * Work on things one after another and say how far it is.
   * @template T @param {string} what @param {T[]} items @param {(item: T) => Promise<unknown>} work
   */
  const each = async (what, items, work) => {
    if (working) { host.toast(t('Please wait until the other photos are done.')); return; }
    working = true;
    finish.hidden = true;
    let stopped = false;
    const bar = h('progress', { class: 'progress', max: items.length, value: 0, 'aria-label': what });
    const text = h('p', { class: 'grow' });
    fill(progress, h('div', { class: 'row row-apart' }, text, button({ label: t('Stop'), icon: 'x', onClick: () => { stopped = true; } })), bar);
    for (const [at, item] of items.entries()) {
      if (stopped) break;
      fill(text, items.length > 1 ? t`${what} ${at + 1} of ${items.length} …` : `${what} …`);
      await host.attempt(() => work(item));
      bar.value = at + 1;
    }
    working = false;
    fill(progress);
    await live.reload();
  };
  /** @param {Page} page */
  const one = async page => {
    const looks = live.value()?.pages.flatMap(({ recipe }) => (recipe && recipe.look !== 'photo' ? [recipe.look] : [])) || [];
    if (!await finishPage(host, page, looks.at(-1) || 'colour')) host.toast(t('No paper was found in a photo, so the whole photo is shown. Open the page to set the corners.'));
  };
  /** Recognise the text of new pages, if somebody wants that. @param {number} id @param {boolean} [wanted] */
  const readNew = async (id, wanted) => { if (id === open && (wanted || host.addon.values.read_text)) await host.attempt(() => text.readNew(!!wanted)); };
  /** @param {number} id @param {File[]} photos @param {boolean} [wanted] */
  const add = async (id, photos, wanted) => {
    if (!photos.length) return;
    await each(t('Making page'), photos, async photo => {
      const { page } = await host.upload('photo', { document: String(id) }, photo, () => {}, new AbortController().signal);
      await one(page);
    });
    await readNew(id, wanted);
  };
  /** @param {number} id */
  const finishAll = async id => {
    const { pages } = /** @type {State} */ (await host.api(`document?id=${id}`));
    await each(t('Making page'), pages.filter(page => !page.version), one);
    await readNew(id);
  };

  /** With ``searchable``, the words lie invisibly on the pages. @param {boolean} searchable */
  const makeFile = async searchable => {
    const state = live.value();
    if (!state) return;
    pdf.disabled = true;
    await host.attempt(async () => {
      const sheets = [];
      const texts = [];
      for (const [at, page] of state.pages.entries()) {
        fill(progress, h('p', {}, t`Writing page ${at + 1} of ${state.pages.length} …`));
        const small = page.recipe?.look === 'black' && 'CompressionStream' in window;
        const sheet = small ? await blackSheet(await pixels(page.addresses.page)) : jpegSheet(new Uint8Array(await host.bytes(`picture/${page.id}`, { what: 'page', v: String(page.version) })));
        sheets.push(sheet);
        texts.push({ paper: paperSize(sheet.width, sheet.height), words: searchable && page.text === 'ready' ? await host.api(`words?page=${page.id}`) : null });
      }
      fill(progress);
      const without = searchable ? state.pages.filter(page => page.text !== 'ready').length : 0;
      if (without) host.toast(t`${many(without, '{n} page has', '{n} pages have')} no text yet and can only be looked at.`);
      await host.shareFile({ name: fileName('pdf'), kind: 'book', content: makePdf(state.document.name, sheets, searchable ? await textLayer(texts) : null) });
    });
    fill(progress);
    pdf.disabled = false;
  };

  return {
    element, buttons, add, finish: finishAll,
    open: () => open,
    /** @param {number} id */
    show: id => { if (id !== open) { fill(title, ''); order.set([]); text.leave(); } open = id; return live.reload(); },
    leave: () => { open = 0; text.leave(); },
  };
}
