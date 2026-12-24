/* SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
   SPDX-License-Identifier: AGPL-3.0-or-later */
// Tries a regular expression while somebody writes it.

import { fold } from './desk.js';
import { MAX_PATTERN } from './find.js';
import { QUICK } from './patterns.js';
import { some } from './sections.js';

const PAUSE = 300;

/** @param {import('./desk.js').Desk} desk @returns {import('./catalog.js').Tool} */
export function patternTool(desk) {
  const { host } = desk;
  const { h, fill, button } = host;
  let timer = 0;
  let request = 0;
  let groups = 0;
  let group = '0';
  const later = () => { clearTimeout(timer); timer = window.setTimeout(() => { void run(); }, PAUSE); };
  const find = host.textField({ label: 'Pattern', help: 'A regular expression, such as \\d+ for numbers. Brackets make groups.', maxLength: MAX_PATTERN, on: { input: later } });
  find.input.classList.add('tx-other');
  const instead = host.textField({ label: 'Replace with', help: '$1 puts in the first group, and \\n a new line.', maxLength: MAX_PATTERN, on: { input: later } });
  instead.input.classList.add('tx-other');
  const exact = host.switchField({ label: 'Same capital letters', checked: false, onChange: later });
  const dot = host.switchField({ label: 'A dot also finds new lines', checked: false, onChange: later });
  const once = host.switchField({ label: 'Everything only once', checked: true });
  const quick = h('div', { class: 'row' }, QUICK.map(({ name, find: pattern }) => button({ label: name, kind: 'tx-chip', onClick: () => { find.input.value = pattern; void run(); } })));
  const status = h('p', { role: 'status' });
  const seen = h('pre', { class: 'tx-seen', tabIndex: 0, role: 'region', 'aria-label': 'The beginning of your text with everything that was found' });
  const after = h('pre', { class: 'tx-seen', tabIndex: 0, role: 'region', 'aria-label': 'How it would be after replacing' });
  const list = h('ol', { class: 'tx-matches' });
  const which = h('div', { class: 'fill' });
  /** @returns {import('./find.js').Search} */
  const search = () => ({ find: find.input.value, replace: instead.input.value, pattern: true, exact: exact.input.checked, words: false, dot: dot.input.checked });
  const replace = button({ label: 'Replace all', icon: 'replace', disabled: true, onClick: () => { void desk.change(part => desk.patterns.run('replace', part, search()), 'Done: Replaced.', true); } });
  const extract = button({ label: 'List what was found', icon: 'list', kind: 'primary', disabled: true, onClick: () => { void desk.change(part => desk.patterns.run('extract', part, search(), { group: Number(group), once: once.input.checked }), 'Your text is now the list. Undo brings it back.', true); } });
  const result = h('div', { class: 'stack fill', hidden: true }, h('h3', {}, 'Your text'), seen, h('div', { class: 'tx-pairs' }, extract, replace), fold(host, 'Every match and its groups', list), fold(host, 'How the list is made', which, once.element), fold(host, 'How it would be after replacing', after));

  const drawGroups = () => {
    if (Number(group) > groups) group = '0';
    fill(which, groups > 0 ? host.choiceField({ label: 'What goes into the list', options: [['0', 'Everything found'], ...Array.from({ length: groups }, (_, index) => /** @type {[string, string]} */ ([String(index + 1), `Group ${index + 1}`]))], value: group, onChange: value => { group = value; } }) : h('p', { class: 'soft small' }, 'Brackets in a pattern make groups. Then you can also list only one of them.'));
  };
  const run = async () => {
    clearTimeout(timer);
    const mine = request += 1;
    if (!find.input.value) { result.hidden = true; status.className = ''; fill(status); return; }
    try {
      if (desk.patterns.busy()) desk.patterns.stop();
      const found = await desk.patterns.run('test', desk.text(), search());
      if (mine !== request) return;
      result.hidden = false;
      status.className = '';
      fill(status, !desk.text() ? 'Write or paste a text, and this shows what the pattern finds in it.' : found.count ? `Found ${some(found.count, 'time', 'times')}.` : 'Not found.');
      extract.disabled = replace.disabled = !found.count;
      let from = 0;
      /** @type {import('../../../web/static/kit/dom.js').Child[]} */
      const parts = [];
      for (const [start, end] of found.marks) { parts.push(found.seen.slice(from, start), h('mark', {}, found.seen.slice(start, end) || '\u200b')); from = end; }
      fill(seen, parts, found.seen.slice(from), found.more && h('span', { class: 'soft' }, ' \u2026'));
      fill(after, found.after);
      fill(list, found.shown.map(({ at, line, match, groups: inside }) => h('li', {}, h('button', { type: 'button', class: 'folder', on: { click: () => desk.jump(at, match.length) } }, h('span', { class: 'soft small' }, `Line ${line.toLocaleString()}`), h('span', { class: 'grow tx-hit' }, match || 'Nothing, only a place')),
        inside.length > 0 && h('dl', { class: 'tx-groups' }, inside.map(({ name, text }) => h('div', {}, h('dt', {}, name), h('dd', { class: text === null ? 'soft' : '' }, text ?? 'not there')))))), found.count > found.shown.length && h('li', { class: 'soft small' }, `These are the first ${found.shown.length}.`));
      if (found.groups !== groups) { groups = found.groups; drawGroups(); }
    } catch (error) {
      if (mine !== request || (error instanceof Error && !error.message)) return;
      result.hidden = true;
      status.className = 'problem';
      fill(status, host.explain(error));
    }
  };
  drawGroups();
  return {
    element: h('div', { class: 'stack fill' }, find.element, quick, instead.element, exact.element, dot.element, status, result),
    update: later, stop: () => { clearTimeout(timer); request += 1; },
  };
}
