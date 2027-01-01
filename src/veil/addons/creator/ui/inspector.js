/* SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
   SPDX-License-Identifier: AGPL-3.0-or-later */
// Below the preview: what the addon saves, and what it asks Veil for while somebody tries it. Nothing here runs by itself:
// the data is read again after the addon changed something, and only while somebody looks at it.

import { many, number, t } from '../../kit/i18n.js';

const MOST_EVENTS = 100;
const LONGEST = 300; // Letters of a value that are shown.
/** What an addon can ask for, in words. The start of its name says which one it is. @type {[string, string, string][]} */
const KINDS = [
  ['db', 'database', t('Database')], ['store', 'save', t('Saved values')], ['library', 'files', t('Files')], ['files', 'files', t('Files')], ['fetch', 'globe', t('Website')], ['models', 'brain', t('Language model')],
  ['notify', 'bell', t('Notification')], ['cards', 'layers', t('Cards for learning')], ['speech', 'mic', t('Voice Input')], ['link', 'external-link', t('Open a website')], ['share', 'share-2', t('Share a file')],
  ['run', 'terminal', t('Program')], ['task', 'list-checks', t('Task')], ['failed', 'triangle-exclamation-point', t('Could not start')],
];
/** Questions about the place of the page. They only tell that somebody moved. */
const QUIET = ['input', 'edge', 'leave', 'menu', 'tab', 'back', 'moved', 'go', 'pointer', 'search'];

/** @param {import('./desk.js').Desk} desk @param {() => any} addon the one in the preview, or nothing */
export function createInspector({ host, kit, project }, addon) {
  const { h, fill, button, icon } = host;
  /** @type {{ name: string, sign: string, text: string, problem: string, took: number, time: string }[]} */
  let events = [];
  let view = 'data';
  let timer = 0;
  let turn = 0;
  const open = new Set();
  const body = h('div', { class: 'mk-inspect' });
  const tabs = [['data', 'database', t('What it saved')], ['events', 'activity', t('What it asked for')]].map(([name, sign, label]) => button({ label, icon: sign, kind: 'quiet', pressed: name === view, onClick: () => { view = name; tabs.forEach((tab, at) => tab.setAttribute('aria-pressed', String((at === 0) === (view === 'data')))); draw(); } }));
  const element = /** @type {HTMLDetailsElement} */ (h('details', { class: 'card mk-inspector' }, h('summary', {}, icon('search'), ' ', t('Look inside')), h('div', { class: 'stack fill' }, h('div', { class: 'row', role: 'group', 'aria-label': t('Look inside') }, tabs), body)));
  element.addEventListener('toggle', () => { if (element.open) draw(); });

  const short = (/** @type {unknown} */ value) => { const text = value === null || value === undefined ? '–' : typeof value === 'object' ? JSON.stringify(value) : String(value); return text.length > LONGEST ? `${text.slice(0, LONGEST)}…` : text; };
  /** @param {string} label @param {string[]} columns @param {unknown[][]} rows */
  const grid = (label, columns, rows) => h('div', { class: 'mk-rows', tabIndex: 0, role: 'region', 'aria-label': label }, h('table', {}, h('thead', {}, h('tr', {}, columns.map(column => h('th', { scope: 'col' }, column)))), h('tbody', {}, rows.map(row => h('tr', {}, row.map(value => h('td', {}, short(value))))))));
  /** @param {string} name @param {string} label @param {string} count @param {HTMLElement | false} inside */
  const fold = (name, label, count, inside) => {
    const made = /** @type {HTMLDetailsElement} */ (h('details', { class: 'mk-action', open: open.has(name) }, h('summary', {}, h('strong', { class: 'any-name' }, label), ' ', h('span', { class: 'soft small' }, count)), inside));
    made.addEventListener('toggle', () => { if (made.open) open.add(name); else open.delete(name); });
    return made;
  };

  async function drawData() {
    const now = addon(), mine = turn += 1;
    if (!now) { fill(body, h('p', { class: 'soft' }, t('Start the preview first.'))); return; }
    try {
      const kept = await kit.kept(now, project().about.permissions || {});
      if (mine !== turn || view !== 'data') return;
      const labels = new Map((project().design?.tables || []).map(table => [table.id, table.label]));
      if (!open.size && kept.tables[0]) open.add(kept.tables[0].name);
      fill(body, kept.tables.map((/** @type {any} */ { name, count, columns, rows }) => fold(name, labels.get(name) ? `${labels.get(name)} (${name})` : name, many(count, '{n} row', '{n} rows'), rows.length > 0 && grid(name, columns, rows))),
        kept.values.length > 0 && fold(' values', t('Saved values'), number(kept.values.length), grid(t('Saved values'), [t('Name'), t('Value')], kept.values)),
        kept.files.length > 0 && fold(' files', t('Files'), number(kept.files.length), grid(t('Files'), [t('Name'), t('Size')], kept.files.map((/** @type {any} */ file) => [file.name, host.sizeText(file.size)]))),
        !kept.tables.length && !kept.values.length && !kept.files.length && h('p', { class: 'soft' }, t('It has not saved anything yet.')));
    } catch (error) { if (mine === turn) fill(body, h('p', { class: 'soft' }, host.explain(error))); }
  }
  function drawEvents() {
    fill(body, events.length ? h('ol', { class: 'mk-events', 'aria-label': t('What it asked for') }, events.map(({ name, sign, text, problem, took, time }) => h('li', {}, icon(sign), h('div', { class: 'grow' }, h('p', {}, h('strong', {}, name), ' ', h('span', { class: 'soft small' }, `${time} · ${number(Math.round(took))} ms`)),
      text && h('code', {}, text), problem && h('p', { class: 'problem small' }, problem))))) : h('p', { class: 'soft' }, t('It has not asked for anything yet. Use it, and each question shows up here.')),
    events.length > 0 && h('div', {}, button({ label: t('Empty this list'), icon: 'eraser', kind: 'quiet', onClick: () => { events = []; drawEvents(); } })));
  }
  function draw() { if (!element.open || !element.isConnected) return; if (view === 'data') void drawData(); else { turn += 1; drawEvents(); } }
  const soon = () => { clearTimeout(timer); timer = setTimeout(draw, 250); };

  /** What belongs to a question, short enough to read. @param {any} given */
  const aboutIt = given => {
    if (Array.isArray(given?.statements)) return given.statements.map((/** @type {any} */ [sql, values]) => short(sql) + (values?.length ? ` ← ${short(values)}` : '')).slice(0, 5).join('\n');
    try { return given && Object.keys(given).length ? short(JSON.stringify(given)) : ''; } catch { return ''; }
  };
  return {
    element,
    /** The preview began again. */
    fresh: soon,
    /** @param {import('../../../web/static/shell/workshop.js').Heard} event */
    heard: ({ ask, given, problem, took }) => {
      const what = ask === 'service' ? String(given?.service) : ask;
      if (QUIET.includes(what)) return;
      const [, sign, name] = KINDS.find(([start]) => what.split('.')[0] === start) || ['', 'circle-question-mark', what];
      events = [{ name, sign, text: aboutIt(ask === 'service' ? given?.given : given), problem, took, time: new Date().toLocaleTimeString() }, ...events].slice(0, MOST_EVENTS);
      if (view === 'events' || ['db', 'store', 'library', 'run', 'task'].includes(what.split('.')[0])) soon();
    },
  };
}
