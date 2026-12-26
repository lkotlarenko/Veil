/* SPDX-FileCopyrightText: 2026 Elly (lkotlarenko) and Veil contributors
   SPDX-License-Identifier: AGPL-3.0-or-later */
// How the computer and Veil are doing. Only the owner gets here, and it only measures while somebody looks.

import { sizeText } from '../components/job-card.js';
import { api } from '../kit/api.js';
import { liveLine, tableOf } from '../kit/chart.js';
import { toast } from '../kit/dialog.js';
import { button, explain, fill, h, icon } from '../kit/dom.js';
import { LOCALE, many, t } from '../kit/i18n.js';
import { attempt, section } from './settings-parts.js';
import { facts } from './statistics-tool.js';

/** @typedef {{ at: number, processor: [number, number] | null, veil: number, cores: number, memory: { veil: number | null, free: number | null }, disk: { free: number, total: number, floor: number },
 *   jobs: { running: number, waiting: number }, room: { busy: boolean, why: string, holds: boolean }, uptime: number }} Now */
/** @typedef {{ id: string, name: string, icon: string, state: 'cold' | 'warm' | 'resting', pinned: boolean, wakes: number, rests_in: number | null }} Tool */
/** @typedef {{ id: string, name: string, state: 'cold' | 'warm' | 'resting', rests_in: number | null }} Person */
/** @typedef {{ addons: Tool[], people: Person[], freed: { before: number, after: number } | null, devices: { id: string, name: string, count: number }[] }} Computer */

const PAUSE = 2000;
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
/** @param {number} value */
const percent = value => `${value.toLocaleString(LOCALE, { maximumFractionDigits: value < 10 ? 1 : 0 })} %`;

export function healthPage() {
  const lines = {
    computer: liveLine({ label: t('Processor of this computer'), most: 100, points: POINTS }), veil: liveLine({ label: t('Processor used by Veil'), points: POINTS }),
    memory: liveLine({ label: t('Memory of Veil'), points: POINTS }), disk: liveLine({ label: t('Free on the disk'), points: POINTS }),
  };
  const state = h('div', { class: 'stack fill', role: 'status' });
  const numbers = h('div', { class: 'fill' });
  const table = h('div', { class: 'fill' });
  const problem = h('p', { class: 'problem', role: 'alert', hidden: true });
  const tools = h('ul', { class: 'list' });
  const people = h('div', { class: 'stack fill' });
  const programs = h('div', { class: 'stack fill' }, h('p', { class: 'soft' }, t('One moment…')));
  /** @type {Now | null} */
  let before = null;
  /** @type {Computer | null} */
  let computer = null;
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
      const all = before.processor && now.processor ? now.processor[1] - before.processor[1] : 0;
      lines.computer.push(mark(before.processor && now.processor && all > 0 ? (100 * (now.processor[0] - before.processor[0])) / all : null, percent), t('with all programs together'));
      lines.veil.push(mark(Math.max(0, (100 * (now.veil - before.veil)) / (now.at - before.at) / now.cores), percent), t('of the whole computer, with this page open'));
    }
    before = now;
    const freed = computer?.freed;
    lines.memory.push(mark(now.memory.veil, sizeText), freed ? t`At the last rest: ${sizeText(freed.before)}, then ${sizeText(freed.after)}` : now.memory.free === null ? '' : t`${sizeText(now.memory.free)} are free on this computer`);
    lines.disk.push(mark(now.disk.free, sizeText), t`of ${sizeText(now.disk.total)}. Veil always leaves ${sizeText(now.disk.floor)} free`);
    const text = now.room.busy ? t`The computer is busy. Veil slows down, because ${REASONS[now.room.why] || t('other programs need the computer')}` : t('Normal');
    if (text !== said) {
      said = text;
      fill(state, h('p', { class: 'row' }, icon(now.room.busy ? 'gauge' : 'circle-check'), h('strong', {}, text)), h('p', { class: 'soft small' }, now.room.busy ? t('Veil steps back. Work that nobody waits for starts later, and everything else runs one after the other.') : t('This computer has time, so Veil works as usual.')));
    }
    fill(numbers, facts([[t('Veil has been running for'), timeText(now.uptime)], [t('Running tasks'), now.jobs.running.toLocaleString(LOCALE)], [t('Waiting tasks'), now.jobs.waiting.toLocaleString(LOCALE)]]));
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
    computer = next;
    const active = document.activeElement instanceof HTMLElement && (tools.contains(document.activeElement) || people.contains(document.activeElement)) ? document.activeElement.getAttribute('aria-label') : '';
    fill(tools, next.addons.map(tool => h('li', { class: 'rest-row' }, icon(tool.icon), h('span', { class: 'grow stack stack-tight' }, h('strong', {}, tool.name), h('span', { class: 'row' }, stateText(tool))),
      h('span', { class: 'rest-buttons' }, button({ label: t('Hibernate now'), about: tool.name, disabled: tool.state !== 'warm', onClick: () => { void change('rest', { addon: tool.id }); } }),
      button({ label: t('Keep awake'), about: tool.name, icon: 'pin', pressed: tool.pinned, onClick: () => { void change('pin', { addon: tool.id, pinned: !tool.pinned }); } })))));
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
  const all = button({ label: t('Hibernate unused now'), icon: 'moon', onClick: () => { void change('rest', {}, t('Everything that nobody uses is hibernated now.')); } });
  const element = h('div', { class: 'settings-part' }, problem,
    section(t('Right now'), 'heart-pulse', state, h('div', { class: 'live-lines' }, Object.values(lines).map(line => line.element)), numbers,
      h('div', {}, button({ label: t('Show the measurements as tables'), icon: 'table', onClick: showTable })), table,
      h('p', { class: 'soft small' }, t('Veil only measures while this page is open, and keeps nothing.'))),
    section(t('Tools'), 'blocks', h('p', { class: 'soft' }, t('A tool is cold until you use it. When you have not needed it for a while, it hibernates: it closes and keeps nothing open. A pinned tool stays awake once you have opened it.')), h('div', {}, all), tools),
    section(t('People and devices'), 'users', h('p', { class: 'soft' }, t('The space of a person who is not there is closed, with all of its data. It opens again when that person comes back.')), people),
    section(t('Helper programs'), 'wrench', programs));

  void attempt(async () => {
    const found = (await api('/api/programs')).programs.filter((/** @type {any} */ program) => program.state !== 'missing' && !program.part_of);
    fill(programs, found.length ? h('ul', { class: 'list' }, found.map((/** @type {any} */ program) => h('li', {}, h('span', { class: 'grow' }, program.name), h('span', { class: 'soft' }, program.state === 'own' ? t`Version ${program.version}` : t('From this computer'))))) : h('p', { class: 'soft' }, t('No helper programs are set up.')));
  });
  const seen = () => { if (!document.hidden) { before = null; void measure(); } else clearTimeout(timer); };
  document.addEventListener('visibilitychange', seen);
  void measure();
  return { element, stop: () => { over = true; clearTimeout(timer); document.removeEventListener('visibilitychange', seen); } };
}
