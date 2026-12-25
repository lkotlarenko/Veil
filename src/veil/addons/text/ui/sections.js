/* SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
   SPDX-License-Identifier: AGPL-3.0-or-later */
// The sections next to the text.

import { LOCALE, many, sentences, t } from '../../kit/i18n.js';
import { MAX_PATTERN } from './find.js';
import { GROUPS, OPTIONAL } from './hidden.js';

/**
 * @typedef {import('../../../web/static/shell/host.js').Host} Host
 * @typedef {import('./hidden.js').Found} Found
 * @typedef {import('./hidden.js').Group} Group
 * @typedef {import('./find.js').Search} Search
 * @typedef {{ element: HTMLElement, update: (groups: Found[]) => void }} Section
 */

const PAUSE = 300;
const MAX_CODES = 6;

/** @param {number} count @param {string} one @param {string} many */
export const some = (count, one, many) => `${count.toLocaleString(LOCALE)} ${count === 1 ? one : many}`;

/** Buttons under a heading. @param {Host} host @param {string} title @param {[string, string][]} list @param {(id: string, name: string) => void} run */
const buttons = (host, title, list, run) => host.h('section', { class: 'stack stack-tight fill' }, host.h('h3', {}, title),
  host.h('div', { class: 'tx-pairs' }, list.map(([id, label]) => host.button({ label, onClick: () => run(id, label) }))));

/** @param {Host} host @param {{ clean: (keep: Group[]) => void, reveal: () => void }} actions @returns {Section} */
export function hiddenSection(host, { clean, reveal }) {
  const { h, fill } = host;
  /** What the user wants to keep. @type {Set<Group>} */
  const keep = new Set(OPTIONAL);
  const status = h('p', {}, t('Paste or open a text first.'));
  const list = h('div', { class: 'stack fill' });
  const go = host.button({ label: t('Clean the text'), icon: 'eraser', kind: 'primary', disabled: true, onClick: () => clean([...keep]) });
  const look = host.button({ label: t('Show them in the text'), icon: 'eye', onClick: reveal });
  let shown = '';
  /** @type {Found[]} */
  let found = [];
  const count = () => {
    const sum = found.filter(({ id }) => !keep.has(id)).reduce((all, group) => all + group.count, 0);
    go.disabled = !sum;
  };
  return {
    element: h('div', { class: 'stack fill' }, status, h('div', { class: 'tx-pairs' }, go, look), list,
      h('p', { class: 'soft small' }, t('Emoji, accents, line breaks and punctuation stay as they are. Hidden characters that a script such as Arabic or Hindi needs stay too.'))),
    update: groups => {
      found = groups;
      const all = groups.reduce((sum, group) => sum + group.count, 0);
      fill(status, all ? t`${many(all, '{n} hidden or unusual character', '{n} hidden or unusual characters')} found.` : t('Nothing is hidden in this text.'));
      look.disabled = !all;
      count();
      const now = JSON.stringify(groups);
      if (now === shown) return; // The focus stays on its switch.
      shown = now;
      fill(list, groups.map(({ id, name, count: many, codes }) => {
        const rest = codes.length - MAX_CODES;
        return host.switchField({ label: `${name} (${many.toLocaleString(LOCALE)})`, checked: !keep.has(id),
          help: `${GROUPS[id][1]}: ${codes.slice(0, MAX_CODES).map(item => `${item.name} ${id === 'accent' ? '' : item.code} ×${item.count.toLocaleString(LOCALE)}`).join(', ')}${rest > 0 ? ` ${t`and ${rest.toLocaleString(LOCALE)} more`}` : ''}`,
          onChange: on => { if (on) keep.delete(id); else keep.add(id); count(); } }).element;
      }));
    },
  };
}

/** @param {Host} host @param {(id: string, name: string) => void} change @returns {Section} */
export function formatSection(host, change) {
  return {
    element: host.h('div', { class: 'stack fill' },
      buttons(host, t('Spaces and lines'), [['trim', t('Trim every line')], ['spaces', t('Single spaces')], ['empty', t('Remove empty lines')], ['twice', t('Remove repeated lines')]], change),
      buttons(host, t('Sort the lines'), [['a-z', t('A to Z')], ['z-a', t('Z to A')], ['natural', t('By number')], ['length', t('By length')]], change),
      buttons(host, t('Quotes and code'), [['curly', t('Curly quotes “ ”')], ['straight', t('Straight quotes " "')], ['tags', t('Remove HTML')]], change),
      host.h('p', { class: 'soft small' }, t('Different line breaks become the same as soon as a text is here. You choose the kind when you save a file.'))),
    update: () => {},
  };
}

/** @param {Host} host @param {(id: string, name: string) => void} change @returns {Section} */
export function lettersSection(host, change) {
  return {
    element: host.h('div', { class: 'stack fill' },
      buttons(host, t('Capital letters'), [['lower', t('all small')], ['upper', t('ALL CAPITALS')], ['sentence', t('Like in a sentence')], ['title', t('Every Word Capital')]], change),
      buttons(host, t('Names for files, links and code'), [['camel', 'camelCase'], ['snake', 'snake_case'], ['kebab', 'kebab-case'], ['slug', 'web-address']], change),
      host.h('p', { class: 'soft small' }, t('Every line becomes a name of its own.'))),
    update: () => {},
  };
}

/**
 * @param {Host} host
 * @param {{ look: (search: Search) => Promise<ReturnType<typeof import('./find.js').look>>, replace: (search: Search) => void, jump: (at: number, length: number) => void }} actions
 * @returns {Section & { stop: () => void }}
 */
export function findSection(host, { look, replace, jump }) {
  const { h, fill } = host;
  let timer = 0;
  let request = 0;
  const refresh = () => { clearTimeout(timer); timer = window.setTimeout(() => { void run(); }, PAUSE); };
  const find = host.textField({ label: t('Find'), maxLength: MAX_PATTERN, on: { input: refresh } });
  find.input.dataset.search = '';
  const instead = host.textField({ label: t('Replace with'), maxLength: MAX_PATTERN });
  const exact = host.switchField({ label: t('Same capital letters'), checked: false, onChange: refresh });
  const words = host.switchField({ label: t('Whole words only'), checked: false, onChange: refresh });
  const pattern = host.switchField({ label: t('Pattern'), help: t('A regular expression, for people who know them. $1 puts in the first group, and \\n a new line.'), checked: false, onChange: refresh });
  const status = h('p', { role: 'status' });
  const list = h('div', { class: 'folder-list short' });
  /** @returns {Search} */
  const search = () => ({ find: find.input.value, replace: instead.input.value, pattern: pattern.input.checked, exact: exact.input.checked, words: words.input.checked });
  const go = host.button({ label: t('Replace all'), icon: 'replace', kind: 'primary', disabled: true, onClick: () => replace(search()) });
  const run = async () => {
    const mine = request += 1;
    try {
      const { count, shown } = await look(search());
      if (mine !== request) return;
      go.disabled = !count;
      status.className = '';
      fill(status, !find.input.value ? '' : count ? sentences(many(count, 'Found once.', 'Found {n} times.'), count > shown.length && t`The first ${shown.length} are listed.`) : t('Not found.'));
      fill(list, shown.map(({ at, line, before, match, after }) => h('button', { type: 'button', class: 'folder', on: { click: () => jump(at, match.length) } },
        h('span', { class: 'soft small' }, line.toLocaleString(LOCALE)), h('span', { class: 'grow tx-hit' }, before, h('mark', {}, match), after))));
    } catch (error) {
      if (mine !== request || (error instanceof Error && !error.message)) return;
      go.disabled = true;
      fill(list);
      status.className = 'problem';
      fill(status, host.explain(error));
    }
  };
  return {
    element: h('div', { class: 'stack fill' }, find.element, instead.element, exact.element, words.element, pattern.element, h('div', {}, go), status, list),
    update: refresh,
    stop: () => { clearTimeout(timer); request += 1; },
  };
}

/**
 * @param {Host} host
 * @param {{ open: () => Promise<string | null>, paste: () => Promise<string | null>, now: () => string, compare: (other: string, loose: boolean) => void }} actions
 * @returns {Section}
 */
export function compareSection(host, { open, paste, now, compare }) {
  const { h, button } = host;
  const other = host.textField({ label: t('The other text'), multiline: true, rows: 6 });
  other.input.classList.add('tx-other');
  /** @param {() => Promise<string | null> | string} get */
  const take = async get => { const text = await get(); if (text !== null) other.input.value = text; };
  const loose = host.switchField({ label: t('Ignore spaces and capital letters'), checked: false });
  return {
    element: h('div', { class: 'stack fill' }, h('p', { class: 'soft small' }, t('Compares your text with another one, such as an earlier version.')), other.element,
      h('div', { class: 'tx-pairs' }, button({ label: t('Paste it'), icon: 'clipboard-paste', onClick: () => { void take(paste); } }), button({ label: t('Open it'), icon: 'folder-open', onClick: () => { void take(open); } }), button({ label: t('Take your text'), icon: 'copy', onClick: () => { void take(now); } })),
      loose.element, h('div', {}, button({ label: t('Compare'), icon: 'columns-2', kind: 'primary', onClick: () => compare(other.input.value, loose.input.checked) }))),
    update: () => {},
  };
}

/** @param {Host} host @param {{ convert: (id: string, name: string) => void, characters: (show: (all: ReturnType<typeof import('./count.js').characters>) => void) => void }} actions @returns {Section} */
export function convertSection(host, { convert, characters }) {
  const { h, fill } = host;
  const list = h('div', { class: 'tx-chars' });
  const look = host.button({ label: t('Show every character'), icon: 'scan-text', onClick: () => characters(all => {
    fill(list, all.length ? h('table', {}, h('thead', {}, h('tr', {}, [t('Sign'), t('Code'), t('Kind'), t('Bytes')].map(name => h('th', { scope: 'col' }, name)))),
      h('tbody', {}, all.map(({ char, code, kind, bytes }) => h('tr', {}, h('td', {}, char), h('td', {}, code), h('td', {}, kind), h('td', {}, bytes))))) : h('p', { class: 'soft' }, t('There is no text yet.')));
  }) });
  return {
    element: h('div', { class: 'stack fill' },
      buttons(host, t('Base64'), [['base64', t('Text to Base64')], ['from-base64', t('Base64 to text')]], convert),
      buttons(host, t('Web addresses'), [['address', t('Encode')], ['from-address', t('Decode')]], convert),
      buttons(host, t('HTML signs'), [['html', t('Write as HTML')], ['from-html', t('Read from HTML')]], convert),
      buttons(host, 'JSON', [['json', t('Check and tidy up')], ['json-short', t('Check and shorten')]], convert),
      h('section', { class: 'stack stack-tight fill' }, h('h3', {}, t('Single characters')), h('p', { class: 'soft small' }, t('Shows the first 200 characters of the text, or of the part that you marked.')), h('div', {}, look), list)),
    update: () => {},
  };
}
