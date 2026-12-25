/* SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
   SPDX-License-Identifier: AGPL-3.0-or-later */
// The calculator: a line to type in, keys for those who do not want to type, and everything worked out before.

import { t } from '../../kit/i18n.js';
import { evaluate, write, writeFraction } from './evaluate.js';
import { bits, fraction, isExact, MathProblem } from './exact.js';
import { parse, translate } from './parse.js';

/** @typedef {import('./exact.js').Num} Num */

/** What stays in the server: a fraction, or an ordinary number. @param {Num} value */
const keep = value => (!isExact(value) ? String(value) : bits(value.n) + bits(value.d) < 600 ? `${value.n}/${value.d}` : '');
/** @param {string} text @returns {Num | null} */
function recall(text) {
  if (!text) return null;
  if (!text.includes('/')) return Number(text);
  const [top, bottom] = text.split('/').map(BigInt);
  return fraction(top, bottom);
}

/** The keys: what they write, and how they are read aloud. @type {[string, string, string?][]} */
const KEYS = [
  ['7', '7'], ['8', '8'], ['9', '9'], ['÷', t('Divide')], ['(', t('Open bracket')], [')', t('Close bracket')],
  ['4', '4'], ['5', '5'], ['6', '6'], ['×', t('Times')], ['^', t('To the power of')], ['√(', t('Square root'), '√'],
  ['1', '1'], ['2', '2'], ['3', '3'], ['-', t('Minus'), '−'], ['%', t('Percent')], ['ans', t('Last result'), 'Ans'],
  ['0', '0'], ['.', t('Decimal sign')], ['=', t('Equals')], ['+', t('Plus')], [';', t('Next value of a function')], ['back', t('Delete the last sign')],
];
/** @type {[string, string, string?][]} */
const MORE = [
  ['sin(', t('Sine'), 'sin'], ['cos(', t('Cosine'), 'cos'], ['tan(', t('Tangent'), 'tan'], ['ln(', t('Natural logarithm'), 'ln'], ['log(', t('Logarithm'), 'log'], ['π', 'Pi'],
  ['asin(', t('Arc sine'), 'asin'], ['acos(', t('Arc cosine'), 'acos'], ['atan(', t('Arc tangent'), 'atan'], ['exp(', t('E to the power of'), 'exp'], ['cbrt(', t('Cube root'), '³√'], ['e', 'E, 2.718…'],
  ['!', t('Factorial')], [' mod ', t('Rest of a division'), 'mod'], ['abs(', t('Without the sign'), 'abs'], ['round(', t('Round a number'), 'round'], ['ncr(', t('Combinations'), 'nCr'], ['npr(', t('Permutations'), 'nPr'],
];

/** @param {import('./parts.js').Desk} desk @returns {import('./parts.js').Tool} */
export function createCalculator(desk) {
  const { host, state } = desk;
  const { h, button, fill } = host;
  /** The last result, also on other devices. @type {Num | null} */
  let last = recall(state.history[0]?.value || '');
  const fine = matchMedia('(pointer: fine)').matches;
  const { input: line, element: field } = host.textField({ label: t('Calculation'), maxLength: 1000, first: fine, placeholder: t('Such as 3 * (4 + 5)'), enterKeyHint: 'go', class: 'input mt-line', on: { input: () => { preview(); } } });
  const input = /** @type {HTMLInputElement} */ (line);
  const shown = h('p', { class: 'mt-result' });
  const note = h('p', { class: 'small soft' });
  const said = h('p', { class: 'hidden-label', role: 'status' });

  /** @returns {Record<string, Num>} */
  const names = () => {
    /** @type {Record<string, Num>} */
    const known = {};
    for (const [name, text] of Object.entries(state.names)) { const value = recall(text); if (value !== null) known[name] = value; }
    if (last !== null) known.ans = last;
    return known;
  };
  const solve = () => {
    const { name, tree } = parse(input.value, desk.decimal());
    return { name, value: evaluate(tree, { names: names(), degrees: state.prefs.degrees }) };
  };
  /** @param {Num} value */
  const sayValue = value => { const { text, exact } = write(value, { decimal: desk.decimal() }); fill(shown, `${exact ? '=' : '≈'} ${text}`); const part = writeFraction(value); fill(note, part && !input.value.includes(part.replace('−', '-')) ? `= ${part}` : ''); };
  /** While somebody types, a problem is not one yet. */
  const preview = () => {
    note.classList.remove('problem');
    if (!input.value.trim()) { fill(shown, last === null ? '0' : desk.tell.n(last)); fill(note, last === null || !state.history.length ? '' : t`${translate(state.history[0].text, '.', desk.decimal())} – use this result as Ans`); return; }
    try { sayValue(solve().value); } catch (error) { if (!(error instanceof MathProblem)) throw error; fill(shown, '…'); fill(note, ''); }
  };
  const finish = async () => {
    if (!input.value.trim()) return;
    try {
      const { name, value } = solve();
      fill(said, t`Result: ${desk.tell.n(value)}`);
      const text = translate(input.value, desk.decimal(), '.').trim();
      last = value;
      input.value = '';
      state.history = [{ id: 0, text, value: keep(value), name }, ...state.history];
      preview();
      if (keep(value) || !name) await host.attempt(() => desk.send('calculated', { text, value: keep(value), name }));
      else host.toast(t('This number is too long to be kept under a name.'), { problem: true });
      drawLists();
    } catch (error) {
      if (!(error instanceof MathProblem)) throw error;
      note.classList.add('problem');
      fill(note, error.message);
      fill(said, error.message);
    }
  };
  /** Write at the cursor. @param {string} text */
  const type = text => {
    const [start, end] = [input.selectionStart ?? input.value.length, input.selectionEnd ?? input.value.length];
    // After a result, a sign goes on with it.
    const chain = !input.value && last !== null && ['+', '-', '×', '÷', '^', '%', '!'].includes(text) ? 'ans ' : '';
    if (text === 'back') { if (start === end) { const name = /[a-z]+\($/.exec(input.value.slice(0, start)); input.setRangeText('', Math.max(0, start - (name ? name[0].length : 1)), end, 'end'); } else input.setRangeText('', start, end, 'end'); } else if (input.value.length + text.length < 1000) input.setRangeText(chain + (text === '.' ? desk.decimal() : text), start, end, 'end');
    preview();
  };
  /** @param {[string, string, string?][]} keys */
  const pad = keys => keys.map(([text, label, face]) => h('button', { type: 'button', class: `mt-key${/^[\d.]$/.test(text) ? ' digit' : ''}${text === '=' ? ' equals' : ''}${(face || text).trim().length > 2 && text !== 'back' ? ' word' : ''}`, 'aria-label': text === '.' ? t('Decimal sign') : label, on: { click: () => { if (text === '=') void finish(); else type(text); } } },
    text === 'back' ? host.icon('delete') : text === '.' ? h('span', { class: 'mt-decimal' }, desk.decimal()) : face || text));

  const history = h('ul', { class: 'mt-history' });
  const kept = h('div', { class: 'chips' });
  const keptPart = h('section', { class: 'stack stack-tight fill' }, h('h2', {}, t('Names')), kept);
  const forget = button({ label: t('Clear history'), icon: 'trash', kind: 'quiet', onClick: async () => {
    if (!await host.ask({ title: t('Clear the history?'), text: t('All calculations in this list are deleted on every device. Names stay.'), confirm: t('Clear') })) return;
    if (await host.attempt(() => desk.send('forget', { what: 'history' }))) { last = null; preview(); drawLists(); input.focus(); }
  } });
  const drawLists = () => {
    const known = Object.entries(state.names);
    keptPart.hidden = !known.length;
    fill(kept, known.map(([name, text]) => {
      const value = recall(text);
      return h('button', { type: 'button', class: 'chip', on: { click: async () => {
        const what = await host.choose(name, [{ value: 'use', label: t('Use it'), icon: 'corner-down-left' }, { value: 'forget', label: t('Delete this name'), icon: 'trash', danger: true }]);
        if (what === 'use') type(name);
        if (what === 'forget' && await host.attempt(() => desk.send('forget', { what: 'name', name }))) { drawLists(); preview(); }
      } } }, `${name} = ${value === null ? '' : desk.tell.n(value)}`);
    }));
    forget.hidden = !state.history.length;
    fill(history, state.history.length ? state.history.map(item => {
      const value = recall(item.value);
      const text = `${item.name ? `${item.name} = ` : ''}${translate(item.text.replace(/^[a-z0-9_]+\s*=/i, '').trim(), '.', desk.decimal())}`;
      return h('li', {}, h('button', { type: 'button', class: 'mt-past', on: { click: () => { input.value = translate(item.text, '.', desk.decimal()); preview(); input.focus(); } } }, h('span', { class: 'soft' }, text), h('strong', {}, value === null ? t('A very long number') : desk.tell.n(value))));
    }) : h('li', { class: 'soft' }, t('Your calculations appear here, on all your devices.')));
  };

  const angle = host.choiceField({ label: t('Angles'), options: [['degrees', t('Degrees')], ['radians', t('Radians')]], value: state.prefs.degrees ? 'degrees' : 'radians', onChange: next => { void host.attempt(() => desk.prefer({ degrees: next === 'degrees' })); preview(); } });
  const more = h('details', {}, h('summary', {}, t('More keys')), h('div', { class: 'mt-keys' }, pad(MORE)), angle);
  const board = h('form', { class: 'stack fill mt-board', noValidate: true, on: { submit: (/** @type {Event} */ event) => { event.preventDefault(); void finish(); } } },
    field, h('div', { class: 'mt-screen' }, shown, note, said), h('div', { class: 'mt-keys', role: 'group', 'aria-label': t('Keys') }, pad(KEYS)), more);
  host.showPrompts(board, [[['south'], t('Select or type')], [['west'], t('Delete')], [['north'], t('Equals')], [['east'], t('Back')]]);
  host.onAction(board, ({ action }) => {
    if (action === 'extra') type('back'); else if (action === 'search') void finish(); else return false;
    return true;
  });
  const element = h('div', { class: 'mt-work' }, board, h('div', { class: 'stack fill' }, h('section', { class: 'stack stack-tight fill' }, h('div', { class: 'row row-apart' }, h('h2', {}, t('History')), forget), history), keptPart,
    h('p', { class: 'soft small' }, t('Give a result a name with “=”, such as rent = 850, and use the name in other calculations.'))));
  preview();
  drawLists();
  return { element, changed: () => {
    last = recall(state.history[0]?.value || '') ?? last;
    element.querySelectorAll('.mt-decimal').forEach(key => { key.textContent = desk.decimal(); });
    preview();
    drawLists();
  } };
}
