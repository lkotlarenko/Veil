/* SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
   SPDX-License-Identifier: AGPL-3.0-or-later */
// Builds, explains and tries a regular expression. Blocks and the written pattern are always the same.

import { LOCALE, many, t } from '../../kit/i18n.js';
import { fold } from './desk.js';
import { MAX_PATTERN } from './find.js';
import { createBlocks } from './pattern-blocks.js';
import { choosePattern, keepPattern } from './pattern-library.js';
import { QUICK } from './quick.js';
import { explain, parse, risky, write } from './regex.js';

const PAUSE = 300;
const COLOURS = 7;
/** Every group has a colour of its own, until there are too many. @param {number} group */
const colour = group => (group ? `tx-group-${(group - 1) % COLOURS + 1}` : '');

/** @param {import('./desk.js').Desk} desk @returns {import('./catalog.js').Tool} */
export function patternTool(desk) {
  const { host } = desk;
  const { h, fill, button } = host;
  let timer = 0;
  let request = 0;
  let groups = 0;
  let group = '0';
  const later = () => { clearTimeout(timer); timer = window.setTimeout(() => { void run(); }, PAUSE); };
  const find = host.textField({ label: t('Pattern'), help: t('A regular expression, such as \\d+ for numbers. Brackets make groups.'), maxLength: MAX_PATTERN, on: { input: () => { read(); later(); } } });
  find.input.classList.add('tx-other');
  const instead = host.textField({ label: t('Replace with'), help: t('$1 puts in the first group, and \\n a new line.'), maxLength: MAX_PATTERN, on: { input: later } });
  instead.input.classList.add('tx-other');
  const exact = host.switchField({ label: t('Same capital letters'), checked: false, onChange: later });
  const dot = host.switchField({ label: t('A dot also finds new lines'), checked: false, onChange: later });
  const once = host.switchField({ label: t('Remove duplicates'), checked: true });
  const quick = h('div', { class: 'row' }, QUICK.map(({ name, find: pattern }) => button({ label: name, kind: 'tx-chip', onClick: () => { take(pattern); } })));
  // --- Blocks and words ---

  const blocks = createBlocks(host, pieces => { find.input.value = write(pieces); explained(pieces); later(); });
  const closed = h('p', { class: 'soft small' }, t('This pattern cannot be shown as blocks. Perhaps a bracket is missing.'));
  const steps = h('div', { class: 'stack fill' });
  /** @param {import('./regex.js').Step[]} list @returns {HTMLElement} */
  const numbered = list => h('ol', { class: 'tx-steps' }, list.map(({ text, inside }) => h('li', {}, text, inside && inside.length > 0 && numbered(inside))));
  /** @param {import('./regex.js').Piece[] | null} pieces */
  const explained = pieces => {
    blocks.element.hidden = !pieces;
    closed.hidden = !!pieces;
    fill(steps, pieces?.length ? numbered(explain(pieces)) : h('p', { class: 'soft small' }, pieces ? t('There is no pattern yet.') : t('Veil can explain it as soon as it is complete.')),
      pieces && risky(pieces) && h('p', { class: 'tx-verdict open' }, host.icon('triangle-exclamation-point'), h('span', {}, t('Something without a limit is inside of something without a limit. With some texts, that takes forever. Veil then stops it, but other programs may not.'))));
  };
  const read = () => { const pieces = parse(find.input.value); if (pieces) blocks.set(pieces); explained(pieces); };
  /** @param {string} pattern */
  const take = pattern => { find.input.value = pattern; read(); void run(); };
  const keep = button({ label: t('Save this pattern'), icon: 'save', onClick: async () => {
    if (!find.input.value) { desk.say(t('There is no pattern yet.')); find.input.focus(); return; }
    if (await keepPattern(host, { pattern: find.input.value, instead: instead.input.value, exact: exact.input.checked, dot: dot.input.checked })) desk.say(t('Saved. You find it in “My patterns”.'));
  } });
  const mine = button({ label: t('My patterns'), icon: 'book-open', onClick: async () => {
    try {
      const kept = await choosePattern(host);
      if (!kept) return;
      instead.input.value = kept.instead;
      exact.input.checked = kept.exact;
      dot.input.checked = kept.dot;
      take(kept.pattern);
    } catch (error) { desk.tell(error); }
  } });
  const copy = button({ label: t('Copy the pattern'), icon: 'copy', onClick: () => { if (find.input.value) void host.copyText(find.input.value); } });

  // --- What it finds ---

  const status = h('p', { role: 'status' });
  const seen = h('pre', { class: 'tx-seen', tabIndex: 0, role: 'region', 'aria-label': t('The beginning of your text with everything that was found') });
  const after = h('pre', { class: 'tx-seen', tabIndex: 0, role: 'region', 'aria-label': t('How it would be after replacing') });
  const list = h('ol', { class: 'tx-matches' });
  const which = h('div', { class: 'fill' });
  /** @returns {import('./find.js').Search} */
  const search = () => ({ find: find.input.value, replace: instead.input.value, pattern: true, exact: exact.input.checked, words: false, dot: dot.input.checked });
  const replace = button({ label: t('Replace all'), icon: 'replace', disabled: true, onClick: () => { void desk.change(part => desk.patterns.run('replace', part, search()), t('Done: Replaced.'), true); } });
  const extract = button({ label: t('List what was found'), icon: 'list', kind: 'primary', disabled: true, onClick: () => { void desk.change(part => desk.patterns.run('extract', part, search(), { group: Number(group), once: once.input.checked }), t('Your text is now the list. Undo brings it back.'), true); } });
  const result = h('div', { class: 'stack fill', hidden: true }, h('h3', {}, t('Your text')), seen, h('div', { class: 'tx-pairs' }, extract, replace), fold(host, t('Every match and its groups'), list), fold(host, t('How the list is made'), which, once.element), fold(host, t('How it would be after replacing'), after));

  const drawGroups = () => {
    if (Number(group) > groups) group = '0';
    fill(which, groups > 0 ? host.choiceField({ label: t('What goes into the list'), options: [['0', t('Everything found')], ...Array.from({ length: groups }, (_, index) => /** @type {[string, string]} */ ([String(index + 1), t`Group ${index + 1}`]))], value: group, onChange: value => { group = value; } }) : h('p', { class: 'soft small' }, t('Brackets in a pattern make groups. Then you can also list only one of them.')));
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
      fill(status, !desk.text() ? t('Write or paste a text, and this shows what the pattern finds in it.') : found.count ? t`Found ${many(found.count, '{n} time', '{n} times')}.` : t('Not found.'));
      extract.disabled = replace.disabled = !found.count;
      let from = 0;
      /** @type {import('../../../web/static/kit/dom.js').Child[]} */
      const parts = [];
      for (const [start, end, inside, number] of found.marks) { parts.push(found.seen.slice(from, start), h('mark', { class: `${colour(inside)} ${number % 2 ? 'tx-second' : ''}`, title: inside ? t`Group ${inside}` : null }, found.seen.slice(start, end) || '\u200b')); from = end; }
      fill(seen, parts, found.seen.slice(from), found.more && h('span', { class: 'soft' }, ' \u2026'));
      fill(after, found.after);
      fill(list, found.shown.map(({ at, line, match, groups: inside }) => h('li', {}, h('button', { type: 'button', class: 'folder', on: { click: () => desk.jump(at, match.length) } }, h('span', { class: 'soft small' }, t`Line ${line.toLocaleString(LOCALE)}`), h('span', { class: 'grow tx-hit' }, match || t('Nothing, only a place'))),
        inside.length > 0 && h('dl', { class: 'tx-groups' }, inside.map(({ name, text }, place) => h('div', {}, h('dt', {}, h('span', { class: `tx-group ${colour(place + 1)}` }, name)), h('dd', { class: text === null ? 'soft' : '' }, text ?? t('not there'))))))), found.count > found.shown.length && h('li', { class: 'soft small' }, t`These are the first ${found.shown.length}.`));
      if (found.groups !== groups) { groups = found.groups; drawGroups(); }
    } catch (error) {
      if (mine !== request || (error instanceof Error && !error.message)) return;
      result.hidden = true;
      status.className = 'problem';
      fill(status, host.explain(error));
    }
  };
  drawGroups();
  read();
  return {
    element: h('div', { class: 'stack fill' }, h('div', { class: 'tx-pairs' }, mine, keep), h('h3', {}, t('Blocks')), blocks.element, closed, find.element, h('div', {}, copy), fold(host, t('Ready-made patterns'), quick), h('h3', {}, t('Step by step')), steps, fold(host, t('Options'), exact.element, dot.element), instead.element, status, result),
    update: later, stop: () => { clearTimeout(timer); request += 1; },
  };
}
