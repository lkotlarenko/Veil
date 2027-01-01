/* SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
   SPDX-License-Identifier: AGPL-3.0-or-later */
// How the computer and Veil are doing. Only the owner gets here, and it only measures while somebody looks.

import { sizeText } from '../components/job-card.js';
import { api } from '../kit/api.js';
import { barList, liveLine, tableOf } from '../kit/chart.js';
import { toast } from '../kit/dialog.js';
import { button, explain, fill, h, icon } from '../kit/dom.js';
import { LOCALE, many, t, together } from '../kit/i18n.js';
import { faultsSection } from './faults.js';
import { percentText, processorShare } from './measure.js';
import { attempt, section } from './settings-parts.js';
import { facts } from './statistics-tool.js';

/** @typedef {import('./measure.js').Now} Now */
/** @typedef {{ id: string, name: string, icon: string, state: 'cold' | 'warm' | 'resting', pinned: boolean, wakes: number, weight: number, rests_in: number | null }} Tool */
/** @typedef {{ id: string, name: string, state: 'cold' | 'warm' | 'resting', rests_in: number | null }} Person */
/** @typedef {{ addons: Tool[], people: Person[], freed: { before: number, after: number } | null, devices: { id: string, name: string, count: number }[] }} Computer */

const PAUSE = 2000;
const MUCH = 1e6; // Less than that says nothing about a tool.
const POINTS = 45;
const EVERY = 5; // So many measurements until the table is asked again.
/** @type {Record<Tool['state'], [string, string]>} */
const STATES = { cold: [t('Cold'), 'circle'], warm: [t('Awake'), 'zap'], resting: [t('Hibernated'), 'moon'] };
/** @type {Record<string, string>} */
const REASONS = { processor: t('other programs use most of the processor'), graphics: t('the graphics card is busy'), memory: t('little memory is free'), screen: t('something fills the whole screen'), program: t('a program that you chose is running') };

/** @param {number} seconds */
function timeText(seconds) {
  if (seconds < 90) return t('about a minute');
  const minutes = Math.round(seconds / 60);
  if (minutes < 90) return t`${minutes} minutes`;
  const hours = Math.round(minutes / 60);
  return hours < 48 ? t`${hours} hours` : t`${Math.round(hours / 24)} days`;
}
export function healthPage() {
  const lines = {
    computer: liveLine({ label: t('Processor of this computer'), most: 100, points: POINTS }), veil: liveLine({ label: t('Processor used by Veil'), points: POINTS }),
    memory: liveLine({ label: t('Memory of Veil'), points: POINTS }),
  };
  const state = h('div', { class: 'health-state', role: 'status' });
  const disk = h('figure', { class: 'chart live' });
  const tasks = h('div', { class: 'fill' });
  const numbers = h('div', { class: 'fill' });
  const table = h('div', { class: 'fill' });
  const problem = h('p', { class: 'problem', role: 'alert', hidden: true });
  const tools = h('div', { class: 'stack fill' });
  const people = h('div', { class: 'stack fill' });
  const programs = h('div', { class: 'stack fill' }, h('p', { class: 'soft' }, t('One moment…')));
  /** @type {Now | null} */
  let before = null;
  let over = false;
  let count = 0;
  let said = '';
  /** @type {number | undefined} */
  let timer;
  let measuring = false;

  /** @param {Now} now */
  const draw = now => {
    const clock = new Date().toLocaleTimeString(LOCALE);
    const mark = (/** @type {number | null} */ value, /** @type {(value: number) => string} */ write) => ({ name: clock, value, text: value === null ? '' : write(value) });
    if (before && now.at > before.at) {
      lines.computer.push(mark(processorShare(before, now), percentText), t('with all programs together'));
      lines.veil.push(mark(Math.max(0, (100 * (now.veil - before.veil)) / (now.at - before.at) / now.cores), percentText), t('of the whole computer, with this page open'));
    }
    before = now;
    lines.memory.push(mark(now.memory.veil, sizeText), now.memory.free === null ? '' : t`${sizeText(now.memory.free)} are free on this computer`);
    drawDisk(now.disk);
    const text = now.room.busy ? t`The computer is busy. Veil slows down, because ${REASONS[now.room.why] || t('other programs need the computer')}` : t('Normal');
    if (text !== said) {
      said = text;
      state.toggleAttribute('data-busy', now.room.busy);
      fill(state, icon(now.room.busy ? 'gauge' : 'circle-check'), h('div', { class: 'grow' }, h('strong', {}, text), h('p', { class: 'soft small' }, now.room.busy ? t('Veil is giving way. Background work starts later, and other tasks run one at a time.') : t('This computer has capacity to spare, so Veil works as usual.'))));
    }
    fill(numbers, facts([[t('Veil has been running for'), timeText(now.uptime)], [t('Running tasks'), now.jobs.running.toLocaleString(LOCALE)], [t('Waiting tasks'), now.jobs.waiting.toLocaleString(LOCALE)], [t('Logged-in devices'), now.sessions.toLocaleString(LOCALE)]]));
    fill(tasks, now.tasks.length > 0 && barList({ label: t('Running tasks'), rows: now.tasks.map(task => ({ name: task.title, text: task.part === null ? '' : percentText(task.part * 100), part: task.part ?? 0, note: task.addon })) }));
  };
  /** How full the disk is, with a mark for what always stays free. @param {Now['disk']} now */
  const drawDisk = ({ free, total, floor }) => {
    const bar = h('span', { class: 'bars-track', 'aria-hidden': 'true' }, h('span', {}));
    bar.classList.toggle('over', free < 2 * floor);
    bar.style.setProperty('--part', String(total ? 1 - free / total : 0));
    fill(disk, h('figcaption', {}, h('span', { class: 'small' }, t('Free on the disk')), h('strong', { class: 'chart-now' }, sizeText(free)), h('span', { class: 'soft small' }, t`of ${sizeText(total)}. Veil always leaves ${sizeText(floor)} free`)), bar);
  };
  const measure = async () => {
    if (over || measuring || document.hidden) return;
    measuring = true;
    clearTimeout(timer);
    try {
      const now = await api('/api/computer/now');
      if (over) return;
      if (count % EVERY === 0) { const next = await api('/api/computer'); if (over) return; drawTable(next); }
      count += 1;
      draw(now);
      problem.hidden = true;
    } catch (error) { if (!over) { problem.hidden = false; fill(problem, explain(error)); } } finally { measuring = false; }
    if (!over) timer = window.setTimeout(() => { void measure(); }, PAUSE);
  };

  /** @param {string} path @param {Record<string, unknown>} data @param {string} [done] */
  const change = (path, data, done) => attempt(async () => { drawTable(await api(`/api/computer/${path}`, data)); if (done) toast(done); });
  /** @param {Tool | Person} item */
  const stateText = item => { const [name, sign] = STATES[item.state]; return [h('span', { class: 'rest-state' }, icon(sign), 'pinned' in item && item.pinned ? t`${name}, pinned` : name), item.state === 'warm' && item.rests_in !== null && h('span', { class: 'soft small' }, t`hibernates in ${timeText(item.rests_in)} without use`)]; };
  /** @param {Computer} next */
  function drawTable(next) {
    const active = document.activeElement instanceof HTMLElement && (tools.contains(document.activeElement) || people.contains(document.activeElement)) ? document.activeElement.getAttribute('aria-label') : '';
    /** @param {Tool} tool */
    const row = tool => h('li', { class: 'rest-row' }, icon(tool.icon), h('span', { class: 'grow stack stack-tight' }, h('strong', {}, tool.name), h('span', { class: 'row' }, stateText(tool), tool.weight >= MUCH && h('span', { class: 'soft small' }, t`about ${sizeText(tool.weight)}`))),
      h('span', { class: 'rest-buttons' }, button({ label: t('Hibernate now'), about: tool.name, disabled: tool.state !== 'warm', onClick: () => { void change('rest', { addon: tool.id }); } }),
        button({ label: t('Keep awake'), about: tool.name, icon: 'pin', pressed: tool.pinned, onClick: () => { void change('pin', { addon: tool.id, pinned: !tool.pinned }); } })));
    const used = next.addons.filter(tool => tool.state !== 'cold' || tool.pinned).sort((a, b) => Number(b.state === 'warm') - Number(a.state === 'warm') || b.weight - a.weight);
    const cold = next.addons.filter(tool => !used.includes(tool));
    const saved = next.addons.filter(tool => tool.state === 'resting').reduce((sum, tool) => sum + tool.weight, 0);
    const wasOpen = !!tools.querySelector('details')?.open;
    const how = (/** @type {Tool['state']} */ name) => next.addons.filter(tool => tool.state === name).length.toLocaleString(LOCALE);
    fill(tools, facts([[t('Awake'), how('warm')], [t('Hibernated'), how('resting')], [t('Not used yet'), how('cold')], ...(saved >= MUCH ? [/** @type {[string, string]} */ ([t('Saved by hibernating'), t`about ${sizeText(saved)}`])] : [])]),
      next.freed && h('p', { class: 'soft small' }, t`At the last rest, the memory of Veil went from ${sizeText(next.freed.before)} to ${sizeText(next.freed.after)}.`),
      used.length > 0 && h('ul', { class: 'list' }, used.map(row)),
      cold.length > 0 && h('details', { open: wasOpen || !used.length }, h('summary', {}, t`Not used since Veil started (${cold.length})`), h('ul', { class: 'list' }, cold.map(row))));
    /** @param {string} id */
    const devices = id => { const found = next.devices.find(item => item.id === id)?.count || 0; return many(found, '{n} device is logged in', '{n} devices are logged in'); };
    const owner = next.devices.find(item => !next.people.some(person => person.id === item.id));
    fill(people, h('ul', { class: 'list' }, owner && h('li', { class: 'rest-row' }, icon('user'), h('span', { class: 'grow stack stack-tight' }, h('strong', {}, owner.name), h('span', { class: 'soft small' }, devices(owner.id))), h('span', { class: 'rest-state' }, t('Always open'))),
      next.people.map(person => h('li', { class: 'rest-row' }, icon('user'), h('span', { class: 'grow stack stack-tight' }, h('strong', {}, person.name), h('span', { class: 'row' }, stateText(person)), h('span', { class: 'soft small' }, devices(person.id))),
        button({ label: t('Hibernate now'), about: person.name, disabled: person.state !== 'warm', onClick: () => { void change('rest', { profile: person.id }); } })))));
    if (active) {
      const same = /** @type {HTMLButtonElement | undefined} */ ([.../** @type {NodeListOf<HTMLButtonElement>} */ (element.querySelectorAll('.rest-row button'))].find(item => item.getAttribute('aria-label') === active));
      (same?.disabled ? /** @type {HTMLElement | null} */ (same.parentElement?.querySelector('button:not(:disabled)')) : same)?.focus({ preventScroll: true });
    }
  }
  const showTable = () => fill(table, h('div', { class: 'stack fill' }, Object.values(lines).map(line => h('div', {}, h('h3', {}, line.label), tableOf(t('Time'), line.label, line.marks())))));
  const all = button({ label: t('Hibernate unused now'), icon: 'moon', onClick: () => { void change('rest', {}, t('All unused tools are hibernating now.')); } });
  const element = h('div', { class: 'settings-part' }, problem,
    section(t('Right now'), 'heart-pulse', state, h('div', { class: 'live-lines' }, Object.values(lines).map(line => line.element), disk), numbers, tasks,
      h('div', {}, button({ label: t('Show the measurements as tables'), icon: 'table', onClick: showTable })), table,
      h('p', { class: 'soft small' }, t('Veil only measures while this page is open, and keeps nothing.'))),
    faultsSection(),
    section(t('Tools'), 'blocks', h('p', { class: 'soft' }, t('A tool is cold until you use it. When you have not needed it for a while, it hibernates: it closes and keeps nothing open. A pinned tool stays awake once you have opened it. How much memory a tool needs is measured when it opens, and only a rough number.')), h('div', {}, all), tools),
    section(t('People and devices'), 'users', h('p', { class: 'soft' }, t('The space of a person who is not there is closed, with all of its data. It opens again when that person comes back.')), people),
    section(t('Helper programs'), 'wrench', programs));

  void attempt(async () => {
    /** @type {any[]} */
    const all = (await api('/api/programs')).programs.filter((/** @type {any} */ program) => !program.part_of);
    const found = all.filter(program => program.state !== 'missing');
    const missing = all.filter(program => program.state === 'missing' && program.offered && program.needed_by.length);
    fill(programs, found.length ? h('ul', { class: 'list' }, found.map(program => h('li', {}, icon(program.outdated ? 'refresh-cw' : 'circle-check'), h('span', { class: 'grow stack stack-tight' }, h('strong', {}, program.name), h('span', { class: 'soft small' }, program.needed_by.join(', '))),
      h('span', { class: 'soft' }, program.outdated ? t`Version ${program.version}, an update is ready` : program.state === 'own' ? t`Version ${program.version}` : t('From this computer'))))) : h('p', { class: 'soft' }, t('No helper programs are set up.')),
      missing.length > 0 && h('p', { class: 'soft small' }, t`Not set up: ${together(missing.map(program => program.name))}. Tools offer them when they need them.`),
      h('div', {}, h('a', { class: 'button', href: '#/settings/advanced/helper-programs' }, icon('wrench'), t('Manage helper programs'))));
  });
  const seen = () => { if (!document.hidden) { before = null; void measure(); } else clearTimeout(timer); };
  document.addEventListener('visibilitychange', seen);
  void measure();
  return { element, stop: () => { over = true; clearTimeout(timer); document.removeEventListener('visibilitychange', seen); } };
}
