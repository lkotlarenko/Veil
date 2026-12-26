/* SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
   SPDX-License-Identifier: AGPL-3.0-or-later */
// One document: writing, saving, versions, paper and files.

import { LOCALE, many, t } from '../../kit/i18n.js';
import * as model from './model.js';
import { askFolder, createMaking } from './making.js';
import { createSaver } from './saver.js';
import { createSheets } from './sheets.js';
import { createSurface } from './surface.js';
import { createTools } from './tools.js';

/** @typedef {import('./model.js').Block} Block @typedef {import('./sheets.js').Look} Look */
/** @typedef {{ id: number, title: string, blocks: Block[], look: Look, folder: string, pinned: boolean, version: number, created: number, changed: number, pictures: Record<string, { w: number, h: number }> }} Document */

const LARGEST = 64 * 1024 ** 2;
const MOST_PICTURES = 20;
/** @type {Look} */
const USUAL = { paper: 'a4', margin: 'normal', face: 'sans', size: 11, numbers: false };
/** @returns {Document} */
const fresh = () => ({ id: 0, title: '', blocks: [{ t: 'p', r: [] }], look: { ...USUAL }, folder: '', pinned: false, version: 0, created: 0, changed: 0, pictures: {} });

/**
 * @param {import('../../../web/static/shell/host.js').Host} host @param {Awaited<ReturnType<import('../../../web/static/shell/host.js').Host['richText']>>} text
 * @param {{ leave: () => void, folders: () => string[] }} options
 */
export function createDocument(host, text, { leave, folders }) {
  const { h, fill, button } = host;
  const making = createMaking(host);
  let saved = fresh();
  let look = saved.look;
  let folder = '';
  let title = '';
  let active = false;
  let paged = host.memory.getItem('docs-paged') === 'true';
  /** What the text was when it was saved last. @type {Block[]} */
  let clean = [];
  let visit = 0;
  /** @type {number | undefined} */
  let counting;

  const name = () => title.trim() || model.leavesOf(surface.blocks()).map(({ block }) => model.textOf(block).trim()).find(Boolean)?.slice(0, 60) || t('Document');
  const dirty = () => {
    const blocks = surface.blocks();
    const other = blocks !== clean && (blocks.length !== clean.length || blocks.some((block, at) => block !== clean[at]));
    const written = other || title.trim() !== saved.title || folder !== saved.folder || JSON.stringify(look) !== JSON.stringify(saved.look);
    return written && (saved.id > 0 || !!title.trim() || blocks.length > 1 || model.size(blocks[0]) > 0);
  };
  const saver = createSaver(host, {
    dirty,
    send: async () => {
      const blocks = surface.blocks();
      const now = visit;
      const { document: next } = await host.api('save', { ...(saved.id && { id: saved.id, version: saved.version }), title, folder, look, blocks });
      if (now !== visit) return;
      if (!saved.id && active) history.replaceState(null, '', `#/docs/document/${next.id}`);
      saved = next;
      title = title.trim() === next.title ? title : next.title;
      clean = blocks;
    },
    conflict: async () => {
      const other = (await host.api(`document?id=${saved.id}`)).document;
      const choice = await host.choose(t('This document was changed on another device'), [
        { value: 'both', label: t('Keep both'), note: t('Your text becomes a document of its own') }, { value: 'mine', label: t('Keep the text of this device'), note: t('The other text becomes an older version') }, { value: 'other', label: t('Keep the text of the other device') }]);
      if (choice === 'other') { take(other); return true; }
      if (choice === 'mine') {
        const kept = await host.attempt(() => host.api('versions/keep', { id: other.id, name: t('Text of the other device') }));
        if (kept) { saved = { ...other, title: saved.title, folder: saved.folder }; clean = []; return true; }
      }
      saved = fresh(); // Without an answer, nothing is lost either.
      clean = [];
      title = t`${name()} (copy)`;
      heading.value = title;
      return true;
    },
    gone: async () => { saved = fresh(); clean = []; host.toast(t('This document was deleted on another device. Your text becomes a new one.')); return true; },
  });

  // --- Writing ---

  const picture = (/** @type {string} */ key) => (/^[0-9a-f]{32}$/.test(key) ? host.url(`picture/${key}`) : '');
  const surface = createSurface(host, {
    text, picture,
    changed: () => { saver.changed(); sheets.plan(); count(); tools.update(); },
    moved: () => { tools.update(); count(); },
    pasted: data => {
      const files = [...data.files].filter(file => host.kindOf(file.name) === 'image' || file.type.startsWith('image/'));
      const own = data.getData('application/x-veil-docs');
      const html = data.getData('text/html');
      if (own) { try { bring(JSON.parse(own)); return true; } catch { /* It is not from here. The text is there, too. */ } }
      if (html && (!files.length || data.getData('text/plain'))) { void pasteHtml(html, data.getData('text/plain')); return true; }
      if (files.length) { void sendPictures(files); return true; }
      return false;
    },
  });
  /** @param {Block[]} blocks */
  const bring = blocks => surface.run((all, marked) => model.insert(all, marked, blocks));
  /** Veil reads what a web page or another program put into the clipboard, and only its form stays. @param {string} html @param {string} plain */
  const pasteHtml = async (html, plain) => {
    const now = visit;
    const marked = surface.marked();
    try {
      const { blocks } = await host.api('paste', { html });
      if (now !== visit) return;
      surface.mark(marked);
      if (blocks.length) bring(blocks); else surface.pasteText(plain);
    } catch { if (now === visit) { surface.mark(marked); surface.pasteText(plain); } }
  };
  /** @param {{ id: string, w: number, h: number }[]} pictures */
  const putPictures = pictures => { if (pictures.length) bring(pictures.map(({ id, w, h: high }) => ({ t: 'img', src: id, w, h: high }))); surface.focus(); };
  /** @param {File[]} files */
  const sendPictures = async files => {
    const now = visit;
    const fits = files.slice(0, MOST_PICTURES).filter(file => file.size <= LARGEST);
    if (fits.length < files.length) host.toast(t('Some pictures were left out, because they are too many or too large.'), { problem: true });
    host.toast(many(fits.length, 'Adding the picture…', 'Adding {n} pictures…'));
    await host.attempt(async () => {
      const found = [];
      for (const file of fits) found.push((await host.upload('picture', {}, file, () => {}, host.signal)).picture);
      if (now === visit) putPictures(found);
    });
  };
  const choosePictures = async () => {
    const marked = surface.marked();
    /** @type {import('../../../web/static/components/send-to.js').InputFile[]} */
    let files = [];
    const go = button({ label: t('Insert'), kind: 'primary', disabled: true, onClick: () => { files = field.files(); dialog.close(); } });
    const field = host.fileField({ kinds: ['image'], changed: chosen => { go.disabled = !chosen.length || field.busy(); } });
    const dialog = host.openDialog({ title: t('Pictures'), content: [field.element, h('div', { class: 'dialog-actions' }, go)] });
    dialog.body.classList.add('fill');
    void field.load();
    await dialog.closed;
    surface.mark(marked);
    if (files.length) await host.attempt(async () => { putPictures((await host.api('pictures', { files: files.map(({ ref }) => ref) })).pictures); });
  };

  // --- The buttons around the text ---

  const heading = h('input', { class: 'input docs-title', type: 'text', maxLength: 200, 'aria-label': t('Title'), placeholder: t('Title'), autocomplete: 'off', autocapitalize: 'sentences', spellcheck: true, on: { input: () => { title = heading.value; saver.changed(); }, keydown: (/** @type {KeyboardEvent} */ event) => { if (event.key === 'Enter' && !event.isComposing) { event.preventDefault(); surface.focus(); } } } });
  const paper = button({ label: t('Show pages'), icon: 'file-text', iconOnly: true, kind: 'quiet', pressed: paged, onClick: () => { paged = !paged; host.memory.setItem('docs-paged', String(paged)); draw(); } });
  const tools = createTools(host, surface, { pictures: () => { void choosePictures(); }, more: [paper] });
  const sheets = createSheets(host, surface.element, () => count());
  const counted = h('button', { type: 'button', class: 'docs-count', on: { click: () => { void numbers(); } } });
  const count = () => {
    clearTimeout(counting);
    counting = setTimeout(countNow, 250);
  };
  const countNow = () => {
    const { words } = model.count(surface.blocks());
    fill(counted, [many(words, '{n} word', '{n} words'), paged ? many(sheets.pages(), '{n} page', '{n} pages') : many(sheets.pages(), 'about {n} page', 'about {n} pages')].join(' · '));
  };
  const numbers = async () => {
    const all = model.count(surface.blocks());
    const marked = surface.marked();
    const part = model.isCaret(marked) ? null : model.count(model.copied(surface.blocks(), marked));
    const row = (/** @type {string} */ label, /** @type {number} */ value, /** @type {number | undefined} */ some) => h('li', { class: 'row row-apart' }, h('span', {}, label), h('strong', {}, some === undefined ? value.toLocaleString(LOCALE) : t`${some.toLocaleString(LOCALE)} of ${value.toLocaleString(LOCALE)}`));
    const dialog = host.openDialog({ title: t('Length'), content: [h('ul', { class: 'list' }, row(t('Words'), all.words, part?.words), row(t('Characters'), all.letters, part?.letters), row(t('Pages'), sheets.pages(), undefined)), h('p', { class: 'soft small' }, part ? t('The first number is the marked part.') : t('Mark a part of the text to count only that.'))] });
    await dialog.closed;
  };
  const draw = () => { paper.setAttribute('aria-pressed', String(paged)); sheets.use(look, paged); count(); };

  const paperDialog = async () => {
    let next = { ...look };
    const change = (/** @type {Partial<Look>} */ values) => { next = { ...next, ...values }; look = next; draw(); saver.changed(); };
    const dialog = host.openDialog({ title: t('Paper and letters'), content: [
      host.choiceField({ label: t('Paper'), value: next.paper, options: [['a4', 'A4'], ['a5', 'A5'], ['letter', t('Letter')]], onChange: value => change({ paper: value }) }),
      host.choiceField({ label: t('Edge'), value: next.margin, options: [['narrow', t('Narrow')], ['normal', t('Normal')], ['wide', t('Wide')]], onChange: value => change({ margin: value }) }),
      host.choiceField({ label: t('Letters'), value: next.face, options: [['sans', t('Plain')], ['serif', t('With serifs')], ['mono', t('Typewriter')]], onChange: value => change({ face: value }) }),
      host.choiceField({ label: t('Size of the letters'), value: String(next.size), options: ['9', '10', '11', '12', '14', '16'].map(size => /** @type {[string, string]} */ ([size, size])), onChange: value => change({ size: Number(value) }) }),
      host.switchField({ label: t('Page numbers'), checked: next.numbers, onChange: on => change({ numbers: on }) }).element,
    ] });
    dialog.body.classList.add('fill');
    await dialog.closed;
  };

  // --- Versions ---

  const versions = async () => {
    if (!(await saver.flush()) || !saved.id) { host.toast(t('Write something first.')); return; }
    const list = h('ul', { class: 'list' });
    const when = (/** @type {number} */ time) => new Date(time * 1000).toLocaleString(LOCALE, { dateStyle: 'medium', timeStyle: 'short' });
    /** @param {{ id: number, name: string, created: number }[]} found */
    const show = found => fill(list, found.length ? found.map(item => h('li', { class: 'row row-apart' }, h('div', { class: 'grow' }, h('p', { class: 'any-name' }, item.name || t('Kept by Veil')), h('p', { class: 'soft small' }, when(item.created))),
      h('div', { class: 'row' }, button({ label: t('Look at it'), about: item.name || when(item.created), onClick: () => { void open(item); } }), button({ label: t('Delete'), about: item.name || when(item.created), icon: 'trash', iconOnly: true, kind: 'quiet', onClick: () => host.attempt(async () => {
        if (await host.ask({ title: t('Delete this version?'), text: t('This cannot be undone. The document itself stays.'), confirm: t('Delete') })) show((await host.api('versions/remove', { id: item.id })).versions);
      }) })))) : h('li', { class: 'soft' }, t('There is no older version yet. Veil keeps one from time to time while you write.')));
    /** @param {{ id: number, name: string, created: number }} item */
    const open = item => host.attempt(async () => {
      const { version } = await host.api(`version?id=${item.id}`);
      const inner = host.openDialog({ title: item.name || when(item.created), className: 'wide', content: [h('div', { class: 'rt docs-old' }, text.richText(version.blocks, { picture })), h('div', { class: 'dialog-actions' }, button({ label: t('Take this version'), icon: 'rotate-ccw-clock', kind: 'primary', first: true, onClick: () => host.attempt(async () => {
        await saver.flush();
        take((await host.api('versions/take', { id: item.id, version: saved.version })).document);
        inner.close();
        dialog.close();
        host.toast(t('The older version is back. The text from before is a version now.'));
      }) }))] });
      inner.body.classList.add('fill');
      await inner.closed;
    });
    const keep = button({ label: t('Keep this version'), icon: 'bookmark', kind: 'primary', onClick: async () => {
      await host.askText({ title: t('Keep this version'), label: t('Name'), confirm: t('Keep'), maxLength: 80 }, async words => { show((await host.api('versions/keep', { id: saved.id, name: words })).versions); });
    } });
    const dialog = host.openDialog({ title: t('Versions'), content: [h('p', { class: 'soft' }, t('Go back to an earlier text at any time. Nothing is lost by that.')), h('div', {}, keep), list] });
    dialog.body.classList.add('fill');
    await host.attempt(async () => { show((await host.api(`versions?id=${saved.id}`)).versions); });
    await dialog.closed;
  };

  /** @param {() => unknown} run what needs a document that is saved */
  const withSaved = async run => { if ((await saver.flush()) && saved.id) await run(); else if (!saved.id) host.toast(t('Write something first.')); };
  const move = async () => { const next = await askFolder(host, folders(), folder); if (next !== undefined) { folder = next; saver.changed(); } };
  const remove = async () => {
    if (!(await host.ask({ title: t`Delete “${name()}”?`, text: t('This cannot be undone.'), confirm: t('Delete') }))) return;
    saver.use(false);
    active = false;
    if (await host.attempt(async () => { if (saved.id) await host.api('remove', { documents: [saved.id] }); })) leave(); else { active = true; saver.use(true); }
  };
  const menu = async () => {
    const chosen = await host.choose(name(), [
      { value: 'paper', label: t('Paper and letters'), icon: 'file-text' }, { value: 'versions', label: t('Versions'), icon: 'rotate-ccw-clock' }, { value: 'folder', label: t('Folder'), note: folder || t('No folder'), icon: 'folder' },
      { value: 'copy', label: t('Make a copy'), icon: 'copy' }, ...(host.canShare ? [{ value: 'share', label: t('Share with somebody'), icon: 'share-2' }] : []), { value: 'remove', label: t('Delete'), icon: 'trash', danger: true }]);
    if (chosen === 'paper') await paperDialog();
    else if (chosen === 'versions') await versions();
    else if (chosen === 'folder') await move();
    else if (chosen === 'copy') await withSaved(() => host.attempt(async () => { host.go(`document/${(await host.api('copy', { id: saved.id })).document.id}`); }));
    else if (chosen === 'share') await withSaved(() => host.share('document', saved.id, name()));
    else if (chosen === 'remove') await remove();
  };
  const file = button({ label: t('Save as a file'), icon: 'download', onClick: () => { void withSaved(() => making.make({ id: saved.id })); } });
  const head = h('div', { class: 'docs-head' }, button({ label: t('All documents'), icon: 'arrow-left', iconOnly: true, kind: 'quiet', onClick: leave }), heading, h('div', { class: 'row docs-actions' }, file, button({ label: t('More'), icon: 'ellipsis', iconOnly: true, onClick: () => { void menu(); } })));
  const element = h('div', { class: 'docs-document stack fill' }, h('h1', { class: 'hidden-label' }, t('Document')), head, tools.element, h('div', { class: 'docs-page card' }, sheets.element, surface.field), h('div', { class: 'row row-apart docs-foot' }, counted, saver.status));
  host.onAction(surface.element, ({ action }) => {
    if (action !== 'extra' && action !== 'back') return false;
    host.focusElement(tools.element.querySelector('button:not(:disabled)') || heading);
    return true;
  });

  /** @param {Document} next */
  const take = next => {
    visit += 1;
    saved = next;
    ({ look, folder, title } = next);
    heading.value = title;
    surface.set(next.blocks, { keep: false });
    clean = surface.blocks();
    draw();
    countNow();
    tools.update();
  };
  host.onChange(async () => {
    if (!active || !saved.id || saver.busy() || dirty()) return;
    const { id, version } = saved;
    try {
      const next = (await host.api(`document?id=${id}`)).document;
      if (active && saved.id === id && next.version > saved.version && next.version > version && !saver.busy() && !dirty()) take(next);
    } catch (error) { if (/** @type {{ code?: string }} */ (error).code === 'gone' && active && saved.id === id && !dirty()) { active = false; host.toast(t('This document was deleted on another device.')); leave(); } }
  });

  return {
    element,
    active: () => active,
    /** @param {number} id 0 is a new one @param {Block[]} [first] */
    open: async (id, first) => {
      if (active && id && id === saved.id) return;
      element.hidden = true; // Until it is there, nobody can write something that would be forgotten.
      const next = id ? (await host.api(`document?id=${id}`)).document : { ...fresh(), ...(first && { blocks: first }) };
      element.hidden = false;
      active = true;
      saver.use(true);
      take(next);
      if (first) { clean = []; saver.changed(); }
      if (id) surface.element.focus({ preventScroll: true }); else host.focusElement(heading);
    },
    leave: async () => {
      if (!active) return;
      await saver.flush();
      active = false;
      saver.use(false);
    },
  };
}
