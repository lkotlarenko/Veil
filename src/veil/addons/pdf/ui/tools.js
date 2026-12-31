/* SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
   SPDX-License-Identifier: AGPL-3.0-or-later */
// The smaller tools: shrink, take out hidden details, and turn pages into pictures.

import { LOCALE, many, t } from '../../kit/i18n.js';
import { readParts } from './pages.js';

/**
 * @typedef {import('../../../web/static/shell/host.js').Host} Host
 * @typedef {import('./arrange.js').OpenFile & { details?: Record<string, string>, form?: boolean, protected?: boolean }} OpenFile
 * @typedef {{ start: (path: string, data: Record<string, unknown>) => Promise<void> }} Options
 */

const LEVELS = [
  { id: 'good', name: t('Good quality'), help: t('For printing. Pictures stay sharp.') },
  { id: 'small', name: t('Small'), help: t('For reading on a screen and for e-mails.') },
  { id: 'smallest', name: t('Smallest'), help: t('Text stays sharp, pictures become coarse.') },
];
/** @type {Record<string, string>} */
const FACTS = { Title: t('Title'), Author: t('Author'), Subject: t('Subject'), Keywords: t('Keywords'), Creator: t('Written with'), Producer: t('Made with'), CreationDate: t('Made on'), ModDate: t('Changed on') };
/** @type {Record<string, (count: number) => string>} */
const HIDDEN = {
  authors: count => many(count, '{n} comment with the name of its author', '{n} comments with the name of their author'),
  pictures: count => many(count, '{n} picture with details, such as the camera or the place', '{n} pictures with details, such as the camera or the place'),
  notes: count => many(count, '{n} note by a program', '{n} notes by programs'), scripts: count => many(count, '{n} script', '{n} scripts'), attachments: count => many(count, '{n} attached file', '{n} attached files'),
};

/** A date of a PDF looks like ``D:20260131120000``. @param {string} text */
function dateText(text) {
  const found = /^D:(\d{4})(\d{2})?(\d{2})?/.exec(text);
  if (!found) return text;
  return new Date(Number(found[1]), Number(found[2] || 1) - 1, Number(found[3] || 1)).toLocaleDateString(LOCALE);
}

/** A button that needs files. @param {Host} host @param {string} label @param {() => Promise<void>} run */
function starter({ h, button, fill }, label, run) {
  const hint = h('p', { class: 'soft', role: 'status' });
  const go = button({ label, kind: 'primary', disabled: true, onClick: async () => { go.disabled = true; try { await run(); } finally { go.disabled = false; } } });
  /** @param {string} problem */
  const set = problem => { go.disabled = !!problem; fill(hint, problem); };
  return { element: h('div', { class: 'stack fill' }, hint, h('div', {}, go)), set };
}

/** @param {Host} host @param {Options} options */
export function shrinkSection(host, { start }) {
  const { h } = host;
  let level = 'small';
  /** @type {OpenFile[]} */
  let files = [];
  const go = starter(host, t('Make smaller'), () => start('shrink', { files: files.map(file => file.ref), level }));
  return {
    element: h('section', { class: 'card stack fill' }, h('h2', {}, t('Make smaller')), host.presetCards({ label: t('Compression'), presets: LEVELS, value: level, onChange: id => { level = id; } }), go.element,
      h('p', { class: 'soft small' }, t('Hidden details are taken out as well. Your original files stay as they are.'))),
    /** @param {OpenFile[]} next */
    use: next => { files = next; go.set(next.length ? '' : t('Choose a PDF first.')); },
  };
}

/** @param {Host} host @param {Options} options */
export function cleanSection(host, { start }) {
  const { h, fill } = host;
  /** @type {OpenFile[]} */
  let files = [];
  /** @type {Map<string, Record<string, number> | string>} */
  const found = new Map();
  let busy = false;
  const list = h('ul', { class: 'list pdf-facts' });
  const comments = host.switchField({ label: t('Leave out comments and markings'), help: t('Without this, they stay, but no longer say who wrote them.'), checked: false });
  const go = starter(host, t('Make clean copies'), () => start('clean', { files: files.map(file => file.ref), comments: !comments.input.checked }));

  /** @param {OpenFile} file */
  const facts = file => {
    const inside = found.get(file.ref);
    const about = Object.entries(file.details || {}).filter(([name]) => FACTS[name]).map(([name, text]) => `${FACTS[name]}: ${name.endsWith('Date') ? dateText(text) : text}`);
    const hidden = typeof inside === 'object' ? Object.entries(HIDDEN).filter(([name]) => inside[name]).map(([name, words]) => words(inside[name])) : [];
    const lines = [...about, ...hidden];
    return h('li', {}, h('div', { class: 'grow stack stack-tight' }, h('p', { class: 'cut' }, h('strong', {}, file.name)),
      lines.length > 0 && h('ul', { class: 'soft small' }, lines.map(line => h('li', { class: 'any-name' }, line))),
      inside === undefined ? h('p', { class: 'soft small' }, t('Looking for hidden details…')) : typeof inside === 'string' ? h('p', { class: 'problem small' }, inside) : !lines.length && h('p', { class: 'soft small' }, t('No hidden details found.'))));
  };
  const draw = () => fill(list, files.map(facts));
  return {
    element: h('section', { class: 'card stack fill' }, h('h2', {}, t('Hidden details')), h('p', { class: 'soft' }, t('A PDF often tells more than its pages show. Look at it here, and make a copy without that before you share it.')), list, comments.element, go.element),
    /** @param {OpenFile[]} next */
    use: next => { files = next; draw(); go.set(next.length ? '' : t('Choose a PDF first.')); },
    /** Look into the files, one after another. */
    look: async () => {
      if (busy) return;
      busy = true;
      try {
        for (let file; (file = files.find(item => !found.has(item.ref)));) {
          try { found.set(file.ref, (await host.api('inspect', { file: file.ref })).found); } catch (error) { found.set(file.ref, host.explain(error)); }
          draw();
        }
      } finally { busy = false; }
    },
  };
}

/** @param {Host} host @param {Options} options */
export function picturesSection(host, { start }) {
  const { h, fill, button } = host;
  /** @type {OpenFile[]} */
  let files = [];
  /** @type {OpenFile | undefined} */
  let file;
  let format = 'jpg';
  let sharpness = '150';
  const folder = host.folderField({ inside: 'PDF' });
  const which = h('div', { class: 'row' });
  const pages = host.textField({ label: t('Pages'), help: t('Leave this empty for all pages, or write some, such as 1-3, 5.'), maxLength: 500, autocomplete: 'off', on: { input: () => update() } });
  /** @returns {number[] | null | string} */
  const chosen = () => {
    if (!file || !pages.input.value.trim()) return null;
    const parts = readParts(pages.input.value, file.pages);
    return typeof parts === 'string' ? parts : parts.flat();
  };
  const go = starter(host, t('Make pictures'), () => start('pictures', { file: file?.ref, pages: chosen(), format, sharpness: Number(sharpness), folder: folder.value()?.id || '' }));
  const update = () => {
    const wish = chosen();
    go.set(!file ? t('Choose a PDF first.') : typeof wish === 'string' ? wish : '');
    fill(which, file && h('p', { class: 'grow cut' }, `${file.name}, ${many(file.pages, '{n} page', '{n} pages')}`), files.length > 1 && button({ label: t('Another file'), onClick: async () => {
      const next = await host.choose(t('Which PDF?'), files.map(item => ({ value: item, label: item.name, note: many(item.pages, '{n} page', '{n} pages') })), file);
      if (next) { file = next; update(); }
      host.focusElement(/** @type {HTMLElement} */ (which.querySelector('button')));
    } }));
  };
  return {
    element: h('section', { class: 'card stack fill' }, h('h2', {}, t('To pictures')), which, pages.element,
      host.choiceField({ label: t('Format'), value: format, options: [['jpg', 'JPG'], ['png', 'PNG']], onChange: value => { format = value; } }),
      host.choiceField({ label: t('Sharpness'), value: sharpness, options: [['100', t('Screen')], ['150', t('Normal')], ['200', t('Very sharp')], ['300', t('Print')]], onChange: value => { sharpness = value; } }),
      h('h3', {}, t('Where the pictures go')), folder.element, go.element),
    /** @param {OpenFile[]} next */
    use: next => { files = next; if (!file || !next.includes(file)) file = next[0]; update(); },
    load: folder.load, owner: folder.owner,
  };
}
