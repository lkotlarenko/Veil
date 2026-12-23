/* SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
   SPDX-License-Identifier: AGPL-3.0-or-later */
// What all tools share: how numbers are read and written, fields for them, and the card with the result.

import { calculate, write } from './evaluate.js';
import { MathProblem } from './exact.js';

/**
 * @typedef {import('../../../web/static/shell/host.js').Host} Host
 * @typedef {import('./exact.js').Num} Num
 * @typedef {{ decimal: 'auto' | '.' | ',', degrees: boolean, pinned: string[], hidden: string[], order: string[] }} Prefs
 * @typedef {{ id: number, text: string, value: string, name: string }} Line a calculation of the past, always with a decimal point
 * @typedef {{ prefs: Prefs, history: Line[], names: Record<string, string> }} State
 * @typedef {{ lines: [string, string][], steps?: string[], note?: string, table?: { head: string[], rows: string[][] } }} Answer the first line is the result, and the others are smaller
 * @typedef {{ element: HTMLElement, show?: () => void, changed?: () => void }} Tool
 * @typedef {ReturnType<typeof createDesk>} Desk
 */

/** The decimal sign that people use where this browser is at home. @returns {'.' | ','} */
export const usualDecimal = () => (new Intl.NumberFormat(navigator.language).formatToParts(1.5).find(part => part.type === 'decimal')?.value === ',' ? ',' : '.');

/** @param {Host} host @param {State} state */
export function createDesk(host, state) {
  const { h, button, fill } = host;
  /** @returns {'.' | ','} */
  const decimal = () => (state.prefs.decimal === 'auto' ? usualDecimal() : state.prefs.decimal);
  /** @type {import('./proportion.js').Tell} */
  const tell = {
    n: (value, places) => write(value, { decimal: decimal(), places }).text,
    is: (value, places) => { const { text, exact } = write(value, { decimal: decimal(), places }); return `${exact ? '=' : '≈'} ${text}`; },
  };

  /** @param {string} text */
  const copy = async text => {
    // Other programs expect ordinary signs.
    const plain = text.replaceAll(/[\u202f\u00a0]/g, '').replaceAll('−', '-');
    try { await navigator.clipboard.writeText(plain); host.toast('Copied.'); } catch { host.toast('This browser does not let Veil copy. Select the text to copy it.', { problem: true }); }
  };

  /** The card with the result. It is read aloud when it changes. */
  const answerCard = () => {
    const element = h('section', { class: 'card stack fill mt-answer', 'aria-label': 'Result' });
    const spoken = h('p', { class: 'hidden-label', role: 'status' });
    let last = '';
    let open = false;
    return {
      element: h('div', { class: 'mt-answer-place' }, element, spoken),
      /** @param {Answer} answer */
      show: ({ lines, steps = [], note, table }) => {
        const [[label, text], ...others] = lines;
        const said = `${label}: ${text}`;
        if (said !== last) { last = said; fill(spoken, said); }
        element.classList.remove('waiting');
        const details = steps.length > 0 && h('details', { open, on: { toggle: () => { open = /** @type {HTMLDetailsElement} */ (details).open; } } }, h('summary', {}, 'Step by step'), h('ol', { class: 'mt-steps' }, steps.map(step => h('li', {}, step))));
        fill(element,
          h('div', { class: 'row row-apart mt-main' }, h('div', { class: 'grow' }, h('p', { class: 'soft small' }, label), h('p', { class: 'mt-result' }, text)), button({ label: 'Copy the result', icon: 'copy', iconOnly: true, kind: 'quiet', onClick: () => { void copy(text); } })),
          others.length > 0 && h('dl', { class: 'mt-lines' }, others.map(([name, value]) => h('div', {}, h('dt', {}, name), h('dd', {}, value)))),
          note && h('p', { class: 'soft small' }, note),
          details,
          table && h('details', {}, h('summary', {}, 'Table'), h('div', { class: 'mt-scroll', tabIndex: 0, role: 'region', 'aria-label': 'Table' }, h('table', { class: 'mt-table' }, h('thead', {}, h('tr', {}, table.head.map(name => h('th', { scope: 'col' }, name)))), h('tbody', {}, table.rows.map(row => h('tr', {}, row.map(cell => h('td', {}, cell)))))))));
      },
      /** Nothing to show yet, or something to correct. @param {string} text @param {boolean} [problem] */
      wait: (text, problem = false) => {
        element.classList.add('waiting');
        if (last) { last = ''; fill(spoken, ''); }
        if (problem) fill(spoken, text);
        fill(element, h('p', { class: problem ? 'problem' : 'soft' }, text));
      },
    };
  };

  /**
   * A field for a number. It also takes a small calculation, such as 3/4 or 12*5.
   * @param {{ label: string, value?: string, help?: string, first?: boolean, changed: () => void } & Record<string, any>} options
   */
  const numberField = ({ label, changed, ...options }) => {
    const { input, element } = host.textField({ label, inputMode: 'text', maxLength: 200, enterKeyHint: 'done', ...options, on: { input: () => { check(false); changed(); }, change: () => { check(true); } } });
    const problem = h('span', { class: 'problem small' });
    element.append(problem);
    /** @returns {Num | null} */
    const read = () => (input.value.trim() ? calculate(input.value, { decimal: decimal(), degrees: state.prefs.degrees }) : null);
    /** A problem is only shown after somebody has finished typing, and goes away at once. @param {boolean} finished */
    const check = finished => {
      let text = '';
      try { read(); } catch (error) { text = host.explain(error); }
      if (!text || finished) fill(problem, text);
      if (text && finished) input.setAttribute('aria-invalid', 'true'); else if (!text) input.removeAttribute('aria-invalid');
    };
    return { input, element: /** @type {HTMLElement} */ (element), read };
  };

  let asked = 0;
  let used = 0;
  /** Take over an answer, unless one to a later question was faster. @param {Promise<any>} answer */
  const use = async answer => {
    const mine = asked += 1;
    const next = await answer;
    if (mine > used) { used = mine; Object.assign(state, next); }
  };
  const desk = {
    host, state, tell, decimal, copy, answerCard, numberField,
    /** @param {Partial<Prefs>} prefs */
    prefer: async prefs => { Object.assign(state.prefs, prefs); await desk.send('prefs', { prefs }); },
    /** Change something on the server and take over what it knows. @param {string} path @param {Record<string, unknown>} data */
    send: (path, data) => use(host.api(path, data)),
    reload: () => use(host.api('state')),
    /** Work something out and show it, or say what is missing. @param {ReturnType<typeof answerCard>} card @param {() => Answer | null} work @param {string} waiting */
    present: (card, work, waiting) => {
      try {
        const answer = work();
        if (answer) card.show(answer); else card.wait(waiting);
      } catch (error) {
        if (!(error instanceof MathProblem)) throw error;
        card.wait(error.message, true);
      }
    },
  };
  return desk;
}
